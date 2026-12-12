"""Poll watched orgs' career sites → JobListing rows.

Each TrackedOrg with a careers_url is fetched through its detected adapter
and upserted by (source, external_id). Re-polls update title/location/URL
and last_seen_at but never reset user-managed fields (status, application
link).
"""

import logging
from dataclasses import dataclass, field

import httpx
from sqlmodel import Session, select

from app.models import JobListing, ListingStatus, TrackedOrg, UserProfile, utcnow
from app.services.jobsources.base import JobPosting, make_client
from app.services.jobsources.jobtext import core_text
from app.services.jobsources.location import (
    is_remote_location,
    location_ok,
    parse_target_locations,
)
from app.services.jobsources.location_llm import llm_location_filter
from app.services.jobsources.role import (
    is_excluded_title,
    parse_excluded_keywords,
    parse_role_keywords,
    role_match,
)
from app.services.jobsources.role_llm import llm_role_filter
from app.services.jobsources.registry import detect_adapter
from app.services.jobsources.salary import extract_salary
from app.services.jobsources.scoring import SCORE_VERSION, corpus_df, match_score

log = logging.getLogger(__name__)


@dataclass
class OrgPollStats:
    org: str
    source: str | None = None
    fetched: int = 0
    new: int = 0
    updated: int = 0
    filtered: int = 0
    error: str | None = None


@dataclass
class PollStats:
    orgs: int = 0
    fetched: int = 0
    new: int = 0
    updated: int = 0
    filtered: int = 0
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "orgs": self.orgs,
            "fetched": self.fetched,
            "new": self.new,
            "updated": self.updated,
            "filtered": self.filtered,
            "errors": self.errors,
        }


def _apply_salary(listing: JobListing, description: str | None) -> None:
    """Fill salary fields from description text once."""
    if not description or listing.salary_min is not None:
        return
    sal = extract_salary(description)
    if sal is not None:
        listing.salary_min = sal.min
        listing.salary_max = sal.max
        listing.salary_text = sal.text


def upsert_listing(
    session: Session, org: TrackedOrg, source: str, posting: JobPosting
) -> tuple[JobListing, bool]:
    """Insert or refresh a listing. Returns (listing, created)."""
    existing = session.exec(
        select(JobListing).where(
            JobListing.source == source,
            JobListing.external_id == posting.external_id,
        )
    ).first()
    now = utcnow()
    if existing is None:
        # Fallback dedupe on URL in case external_id formats drift.
        existing = session.exec(
            select(JobListing).where(JobListing.url == posting.url)
        ).first()
    if existing is None:
        listing = JobListing(
            source=source,
            external_id=posting.external_id,
            title=posting.title,
            company=org.name,
            url=posting.url,
            location=posting.location,
            description=(posting.description or None),
            tracked_org_id=org.id,
            status=ListingStatus.NEW,
            first_seen_at=now,
            last_seen_at=now,
        )
        if posting.description:
            _apply_salary(listing, posting.description)
        session.add(listing)
        return listing, True
    existing.title = posting.title
    existing.location = posting.location or existing.location
    if posting.description and not existing.description:
        existing.description = posting.description
    if posting.description:
        _apply_salary(existing, posting.description)
    # Canonical URLs can change when adapters fix their format; refresh unless
    # another listing already owns the new URL.
    if posting.url != existing.url:
        clash = session.exec(
            select(JobListing).where(
                JobListing.url == posting.url, JobListing.id != existing.id
            )
        ).first()
        if clash is None:
            existing.url = posting.url
    existing.last_seen_at = now
    return existing, False


# Per-org cap on detail fetches per poll — new listings always get one,
# plus a bounded backfill for older rows still missing a description.
MAX_DESCRIBE_PER_ORG = 20


def _maybe_describe(
    session: Session,
    org: TrackedOrg,
    adapter: object,
    posting: JobPosting,
    listing: JobListing,
    created: bool,
    budget: list[int],
    client: httpx.Client,
) -> None:
    """Fetch a posting's full description when the adapter supports it.

    New listings always qualify; existing rows only while they lack a
    description and the per-poll backfill budget lasts.
    """
    describe = getattr(adapter, "describe", None)
    if describe is None:
        return
    if not created and (listing.description or budget[0] <= 0):
        return
    try:
        text = describe(org.careers_url, posting, client=client)
    except Exception as exc:
        log.warning("describe failed for %s/%s: %s", org.name, posting.external_id, exc)
        return
    if not created:
        budget[0] -= 1
    if text:
        listing.description = text
        _apply_salary(listing, text)
        session.add(listing)


def _embed_or_none(text: str) -> list[float] | None:
    try:
        from app.services.ai.embeddings import embed_texts

        return embed_texts([text[:8000]])[0]
    except Exception:
        return None


def _maybe_score(
    session: Session,
    listing: JobListing,
    resume_text: str | None,
    df: dict[str, int],
    n_docs: int,
    resume_vec: list[float] | None,
) -> None:
    """Fill match_score once a description exists.

    Prefers embedding cosine vs the resume; falls back to IDF-weighted
    keyword coverage when embeddings are unavailable.
    """
    if not listing.description or listing.match_score is not None:
        return
    score = None
    if resume_vec is not None:
        try:
            import json

            from app.services.ai.embeddings import (
                cosine,
                embed_texts_cached,
            )

            core = core_text(listing.description)
            vectors, refreshed, keys = embed_texts_cached(
                [core], [listing.embedding_hash], [listing.embedding]
            )
            vec = vectors[0]
            if 0 in refreshed:
                listing.embedding = json.dumps(vec)
                listing.embedding_hash = keys[0]
            score = round(100 * cosine(resume_vec, vec), 1)
        except Exception:
            score = None
    if score is None:
        score = match_score(listing.description, resume_text, df, n_docs)
    if score is not None:
        listing.match_score = score
        listing.score_version = SCORE_VERSION
        session.add(listing)


def poll_org(session: Session, org: TrackedOrg, client: httpx.Client | None = None) -> OrgPollStats:
    stats = OrgPollStats(org=org.name)
    if not org.careers_url:
        return stats
    adapter = detect_adapter(org.careers_url)
    if adapter is None:
        stats.error = f"unsupported careers platform: {org.careers_url}"
        return stats
    stats.source = adapter.name
    owns = client is None
    client = client or make_client()
    try:
        postings = adapter.fetch(org.careers_url, client=client)
    except Exception as exc:  # network/parse failures shouldn't kill the poll
        stats.error = f"{adapter.name}: {exc}"
        log.warning("job-source poll failed for %s: %s", org.name, exc)
        return stats
    finally:
        if owns:
            client.close()
    stats.fetched = len(postings)
    budget = [MAX_DESCRIBE_PER_ORG]
    profile = session.exec(select(UserProfile)).first()
    from app.services.resume import clean_resume_text

    resume_text = clean_resume_text(profile.resume_text) if profile else None
    geo = parse_target_locations(profile.target_locations if profile else None)
    descriptions = session.exec(select(JobListing.description)).all()
    df = corpus_df(list(descriptions))
    resume_vec = _embed_or_none(resume_text) if resume_text else None

    # Deterministic blacklist + geo + role filters first; blacklisted titles
    # are hard-dropped and never sent to the LLM second opinion.
    excluded_kw = parse_excluded_keywords(
        profile.excluded_keywords if profile else None
    )
    role_kw = parse_role_keywords(profile.role_domains if profile else None)
    accepted: list[JobPosting] = []
    borderline_loc: list[JobPosting] = []
    borderline_role: list[JobPosting] = []
    for posting in postings:
        if is_excluded_title(posting.title, excluded_kw):
            continue
        if not location_ok(posting.location, geo):
            if posting.location and not is_remote_location(posting.location):
                borderline_loc.append(posting)
            continue
        if role_match(posting.title, role_kw) is False:
            borderline_role.append(posting)
        else:
            accepted.append(posting)

    if borderline_loc:
        verdicts = llm_location_filter(
            [p.location or "" for p in borderline_loc],
            profile.target_locations if profile else "",
        )
        if verdicts is not None:
            accepted.extend(p for p, keep in zip(borderline_loc, verdicts) if keep)

    if borderline_role:
        verdicts = llm_role_filter(
            [(p.title, org.name) for p in borderline_role],
            profile.role_domains if profile else "",
        )
        if verdicts is not None:
            accepted.extend(p for p, keep in zip(borderline_role, verdicts) if keep)

    stats.filtered = len(postings) - len(accepted)

    for posting in accepted:
        listing, created = upsert_listing(session, org, adapter.name, posting)
        _maybe_describe(session, org, adapter, posting, listing, created, budget, client)
        _maybe_score(session, listing, resume_text, df, len(descriptions), resume_vec)
        if created:
            stats.new += 1
        else:
            stats.updated += 1
    return stats


def poll_all(session: Session) -> PollStats:
    """Poll every tracked org that has a careers_url."""
    stats = PollStats()
    orgs = session.exec(
        select(TrackedOrg).where(TrackedOrg.careers_url.is_not(None))
    ).all()
    client = make_client()
    try:
        for org in orgs:
            stats.orgs += 1
            org_stats = poll_org(session, org, client=client)
            stats.fetched += org_stats.fetched
            stats.new += org_stats.new
            stats.updated += org_stats.updated
            stats.filtered += org_stats.filtered
            if org_stats.error:
                stats.errors.append(f"{org.name}: {org_stats.error}")
            session.commit()  # per-org commit so one failure doesn't roll back all
    finally:
        client.close()
    return stats
