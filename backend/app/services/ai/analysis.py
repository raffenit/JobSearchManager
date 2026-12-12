"""Resume ↔ job match analysis.

Runs as a background task (LLM calls take tens of seconds on local
models): extract structured requirements from the job description, then
verdict each against the user's resume and tag which resume items are
relevant. Results land in Application.match_analysis as JSON with a
status field the UI polls:

    {"status": "running"|"done"|"error", ...}
"""

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

from sqlmodel import Session, select

from app.db import engine
from app.models import Application, JobListing, UserProfile
from app.services.ai import LLMError, LLMNotConfigured, chat
from app.services.ai.prompts import render_prompt
from app.services.jobsources.fetch_page import fetch_posting_text

log = logging.getLogger(__name__)

_MAX_DESC_CHARS = 40_000
_MAX_RESUME_CHARS = 40_000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _extract_json(text: str) -> dict[str, Any] | None:
    """Lenient JSON extraction — models sometimes wrap output in fences."""
    cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    try:
        data = json.loads(cleaned)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    if start == -1:
        return None
    try:
        data, _ = json.JSONDecoder().raw_decode(cleaned[start:])
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        return None


def _job_description(session: Session, app: Application) -> tuple[str | None, str]:
    """Find the posting text: linked/adopted listing first, then live fetch."""
    listing = session.exec(
        select(JobListing)
        .where(JobListing.application_id == app.id)
        .where(JobListing.description.is_not(None))
    ).first()
    if listing is None and app.url:
        listing = session.exec(
            select(JobListing).where(JobListing.url == app.url)
        ).first()
    if listing is not None and listing.description:
        return listing.description[:_MAX_DESC_CHARS], "listing"
    # Email-created applications have no URL — borrow the description from
    # a discovered listing for the same role at the same company.
    listing = _fuzzy_match_listing(session, app)
    if listing is not None and listing.description:
        if not app.url and listing.url:
            app.url = listing.url
        return listing.description[:_MAX_DESC_CHARS], "listing-match"
    fetched = fetch_posting_text(app.url)
    if fetched:
        return fetched[:_MAX_DESC_CHARS], "fetch"
    return None, "none"


def _token_set(text: str | None) -> set[str]:
    return {
        t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) >= 4
    }


def _fuzzy_match_listing(session: Session, app: Application) -> JobListing | None:
    """Best JobListing for an application by company+role token overlap.

    Requires a company-token hit plus role-token overlap (all tokens for
    short roles, ≥2 otherwise) so a same-company different-role listing
    can't supply the wrong description.
    """
    company_tokens = _token_set(app.company)
    role_tokens = _token_set(app.role)
    if not company_tokens or not role_tokens:
        return None
    need = 1 if len(role_tokens) <= 2 else 2
    best: JobListing | None = None
    best_score = 0
    for listing in session.exec(
        select(JobListing).where(JobListing.description.is_not(None))
    ).all():
        if not _token_set(listing.company) & company_tokens:
            continue
        score = len(_token_set(listing.title) & role_tokens)
        if score > best_score:
            best, best_score = listing, score
    return best if best_score >= need else None


def _set_status(app: Application, payload: dict[str, Any]) -> None:
    app.match_analysis = payload


def analyze_application(app_id: int) -> None:
    """Background entrypoint — owns its session, never raises."""
    with Session(engine) as session:
        app = session.get(Application, app_id)
        if app is None:
            return
        try:
            _run_analysis(session, app)
        except (LLMNotConfigured, LLMError) as exc:
            log.warning("match analysis failed for app %s: %s", app_id, exc)
            _set_status(app, {"status": "error", "error": str(exc), "analyzed_at": _now()})
        except Exception as exc:  # never leave the UI stuck on "running"
            log.exception("match analysis crashed for app %s", app_id)
            _set_status(app, {"status": "error", "error": f"unexpected: {exc}", "analyzed_at": _now()})
        session.add(app)
        session.commit()


def _run_analysis(session: Session, app: Application) -> None:
    profile = session.exec(select(UserProfile)).first()
    from app.services.resume import clean_resume_text

    resume_text = clean_resume_text(profile.resume_text) if profile else ""
    description, desc_source = _job_description(session, app)

    if not description:
        _set_status(
            app,
            {
                "status": "error",
                "error": "no job description available (posting URL missing or unfetchable)",
                "analyzed_at": _now(),
            },
        )
        return
    if not resume_text:
        _set_status(
            app,
            {
                "status": "error",
                "error": "no resume uploaded — add one in Profile first",
                "analyzed_at": _now(),
            },
        )
        return

    requirements_text = chat(
        [
            {"role": "system", "content": "You output only valid JSON."},
            {
                "role": "user",
                "content": render_prompt("job-requirements", job_description=description),
            },
        ],
        temperature=0.1,
        timeout=300.0,
    )
    extracted = _extract_json(requirements_text)
    requirements = (extracted or {}).get("requirements") or []
    if not requirements:
        _set_status(
            app,
            {
                "status": "error",
                "error": "requirement extraction returned no requirements",
                "analyzed_at": _now(),
            },
        )
        return

    match_text = chat(
        [
            {"role": "system", "content": "You output only valid JSON."},
            {
                "role": "user",
                "content": render_prompt(
                    "resume-match",
                    resume_text=resume_text[:_MAX_RESUME_CHARS],
                    requirements_json=json.dumps(requirements),
                ),
            },
        ],
        temperature=0.1,
        timeout=300.0,
    )
    matched = _extract_json(match_text) or {}

    # Merge verdicts onto requirements by index; tolerate LLM index drift.
    verdicts = {m.get("index"): m for m in matched.get("matches") or [] if isinstance(m, dict)}
    for i, req in enumerate(requirements):
        verdict = verdicts.get(i) or {}
        req["verdict"] = verdict.get("verdict", "missing")
        req["evidence"] = verdict.get("evidence", "")

    _set_status(
        app,
        {
            "status": "done",
            "requirements": requirements,
            "resume_items": matched.get("resume_items") or [],
            "summary": matched.get("summary", ""),
            "description_source": desc_source,
            "analyzed_at": _now(),
        },
    )
