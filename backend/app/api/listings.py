"""Job listings API — read feed, status actions, manual poll/score."""

import json
import logging
import threading

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm.exc import StaleDataError
from sqlmodel import Session, select

from app.db import get_session
from app.models import (
    Application,
    ApplicationKind,
    ApplicationStage,
    JobListing,
    JobListingRead,
    JobSource,
    ListingStatus,
    TrackedOrg,
    UserProfile,
    utcnow,
)
from app.services.ai.embeddings import similarity_scores
from app.services.jobsources.base import JobPosting, make_client
from app.services.jobsources.fetch_page import fetch_posting_text
from app.services.jobsources.jobtext import core_text
from app.services.jobsources.poller import PollStats, poll_all
from app.services.jobsources.registry import detect_adapter
from app.services.jobsources.salary import extract_salary
from app.services.jobsources.scoring import SCORE_VERSION, corpus_df, match_score

router = APIRouter(prefix="/listings", tags=["listings"])
log = logging.getLogger(__name__)


def _semantic_scores(
    session: Session, listings: list[JobListing], resume_text: str
) -> list[float] | None:
    """Cosine similarity of each listing's core text vs the resume.

    Reuses cached per-listing embeddings when the description is
    unchanged — paid embedding APIs bill per token, so rescoring must
    not re-embed identical text. Persists fresh vectors for changed
    descriptions. Returns None when embeddings are unavailable.
    """
    from app.services.ai.embeddings import (
        cosine,
        embed_texts,
        embed_texts_cached,
    )

    core_texts = [core_text(l.description) for l in listings]
    ref_vec = embed_texts([resume_text[:8000]])[0]
    vectors, refreshed, keys = embed_texts_cached(
        core_texts,
        [l.embedding_hash for l in listings],
        [l.embedding for l in listings],
    )
    for i in refreshed:
        listing = listings[i]
        listing.embedding = json.dumps(vectors[i])
        listing.embedding_hash = keys[i]
        session.add(listing)
    return [round(100 * cosine(ref_vec, v), 1) for v in vectors]

# In-memory state for the background description-enrichment job.
_enrich_state: dict = {"running": False, "done": 0, "total": 0, "errors": 0}
_enrich_lock = threading.Lock()


@router.get("", response_model=list[JobListingRead])
def list_listings(
    status: ListingStatus | None = None,
    source: str | None = None,
    q: str | None = None,
    session: Session = Depends(get_session),
) -> list[JobListing]:
    # Best match first; unscored listings sink to the bottom.
    statement = select(JobListing).order_by(
        JobListing.match_score.desc().nulls_last(),
        JobListing.last_seen_at.desc(),
    )
    if status is not None:
        statement = statement.where(JobListing.status == status)
    if source is not None:
        statement = statement.where(JobListing.source == source)
    if q:
        like = f"%{q}%"
        statement = statement.where(
            JobListing.title.ilike(like)
            | JobListing.company.ilike(like)
            | JobListing.location.ilike(like)
        )
    return list(session.exec(statement).all())


@router.post("/poll")
def poll_now(session: Session = Depends(get_session)) -> dict:
    """Poll all watched orgs' career sites immediately."""
    stats: PollStats = poll_all(session)
    return stats.as_dict()


@router.post("/score")
def score_listings(
    force: bool = False, session: Session = Depends(get_session)
) -> dict:
    """(Re)compute match scores for listings with a description.

    Default rescoring is stale-only: listings scored under an older
    SCORE_VERSION (or never scored) are recomputed; current-version rows
    are skipped — paid embedding APIs bill per token, so unchanged work
    must not re-spend. `force=true` rescores everything. Embedding
    vectors are cached per description, so even a forced rescore only
    pays for new/changed text.

    Retries once on StaleDataError: a listing deleted mid-run (e.g. a
    bulk cleanup in another session) must not 500 the whole rescore.
    """
    for attempt in range(2):
        try:
            return _score_listings(session, force=force)
        except StaleDataError:
            session.rollback()
            if attempt:
                raise
            # Expunged objects are stale; detach everything and reload.
            session.expunge_all()


def _score_listings(session: Session, *, force: bool) -> dict:
    profile = session.exec(select(UserProfile)).first()
    from app.services.resume import clean_resume_text

    resume_text = clean_resume_text(profile.resume_text) if profile else None
    # Score everything with a description — filtered rows keep correct
    # scores so a Restore shows the right number.
    listings = session.exec(
        select(JobListing).where(JobListing.description.is_not(None))
    ).all()
    stale = [
        l
        for l in listings
        if force or l.match_score is None or l.score_version != SCORE_VERSION
    ]
    if not stale:
        return {
            "scored": 0,
            "total": len(listings),
            "stale": 0,
            "method": "cached",
        }
    semantic = None
    if resume_text:
        try:
            semantic = _semantic_scores(session, stale, resume_text)
        except Exception as exc:
            log.warning("semantic scoring unavailable, using keyword: %s", exc)
            semantic = None
    df = corpus_df([l.description for l in stale])
    scored = 0
    for i, listing in enumerate(stale):
        score = (
            semantic[i]
            if semantic is not None
            else match_score(listing.description, resume_text, df, len(stale))
        )
        if score is not None and score != listing.match_score:
            listing.match_score = score
        if listing.score_version != SCORE_VERSION:
            listing.score_version = SCORE_VERSION
        session.add(listing)
        scored += 1
    session.commit()
    return {
        "scored": scored,
        "total": len(listings),
        "stale": len(stale),
        "method": "semantic" if semantic is not None else "keyword",
    }


@router.post("/enrich")
def enrich_listings() -> dict:
    """Fetch descriptions + scores for listings missing them, in background."""
    with _enrich_lock:
        if _enrich_state["running"]:
            return {"started": False, "reason": "already running", **_enrich_state}
        _enrich_state.update(running=True, done=0, total=0, errors=0)
    threading.Thread(target=_enrich_worker, daemon=True).start()
    return {"started": True}


@router.get("/enrich/status")
def enrich_status() -> dict:
    return dict(_enrich_state)


def _describe_listing(
    listing: JobListing, orgs: dict[int, TrackedOrg], client: httpx.Client
) -> str | None:
    """Prefer the source adapter's structured describe; fall back to page fetch."""
    org = orgs.get(listing.tracked_org_id) if listing.tracked_org_id else None
    careers_url = getattr(org, "careers_url", None)
    if careers_url and listing.external_id:
        adapter = detect_adapter(careers_url)
        describe = getattr(adapter, "describe", None)
        if describe is not None:
            posting = JobPosting(
                external_id=listing.external_id,
                title=listing.title,
                url=listing.url,
            )
            try:
                text = describe(careers_url, posting, client=client)
                if text:
                    return text
            except Exception:
                pass  # fall through to generic page fetch
    return fetch_posting_text(listing.url)


def _enrich_worker() -> None:
    from app.db import engine

    try:
        with Session(engine) as session:
            profile = session.exec(select(UserProfile)).first()
            from app.services.resume import clean_resume_text

            resume_text = clean_resume_text(profile.resume_text) if profile else None
            orgs = {o.id: o for o in session.exec(select(TrackedOrg)).all()}
            listings = session.exec(
                select(JobListing).where(
                    JobListing.description.is_(None),
                    JobListing.url.is_not(None),
                    JobListing.status != ListingStatus.FILTERED,
                )
            ).all()
            _enrich_state["total"] = len(listings)
            all_descriptions = session.exec(
                select(JobListing.description)
            ).all()
            df = corpus_df(list(all_descriptions))
            n_docs = len(all_descriptions)
            client = make_client()
            try:
                for listing in listings:
                    try:
                        text = _describe_listing(listing, orgs, client)
                        if text:
                            listing.description = text[:20000]
                            if listing.salary_min is None:
                                sal = extract_salary(text)
                                if sal is not None:
                                    listing.salary_min = sal.min
                                    listing.salary_max = sal.max
                                    listing.salary_text = sal.text
                        if text and resume_text:
                            listing.match_score = match_score(
                                text, resume_text, df, n_docs
                            )
                        listing.score_version = SCORE_VERSION
                        session.add(listing)
                    except Exception:
                        _enrich_state["errors"] += 1
                    _enrich_state["done"] += 1
                    if _enrich_state["done"] % 10 == 0:
                        session.commit()
            finally:
                client.close()
            # Upgrade keyword scores to embedding similarity where possible.
            if resume_text:
                described = [l for l in listings if l.description]
                try:
                    semantic = _semantic_scores(session, described, resume_text)
                except Exception as exc:
                    log.warning("enrich semantic upgrade failed: %s", exc)
                    semantic = None
                if semantic is not None:
                    for listing, score in zip(described, semantic):
                        listing.match_score = score
                        listing.score_version = SCORE_VERSION
                        session.add(listing)
            session.commit()
    finally:
        with _enrich_lock:
            _enrich_state["running"] = False


@router.post("/{listing_id}/save", response_model=Application, status_code=201)
def save_listing(
    listing_id: int, session: Session = Depends(get_session)
) -> Application:
    """Save a discovered listing into the Tracked pipeline."""
    listing = session.get(JobListing, listing_id)
    if listing is None:
        raise HTTPException(status_code=404, detail="Listing not found")
    if listing.application_id is not None:
        existing = session.get(Application, listing.application_id)
        if existing is not None:
            return existing
    application = Application(
        company=listing.company,
        role=listing.title,
        source=JobSource.DIRECT,
        kind=ApplicationKind.JOB,
        stage=ApplicationStage.SAVED,
        url=listing.url,
        location=listing.location,
    )
    session.add(application)
    session.flush()
    listing.application_id = application.id
    listing.status = ListingStatus.SAVED
    listing.last_seen_at = utcnow()
    session.add(listing)
    session.commit()
    session.refresh(application)
    return application


@router.post("/{listing_id}/restore", response_model=JobListingRead)
def restore_listing(
    listing_id: int, session: Session = Depends(get_session)
) -> JobListing:
    """Return a filtered/dismissed listing to the new pile."""
    listing = session.get(JobListing, listing_id)
    if listing is None:
        raise HTTPException(status_code=404, detail="Listing not found")
    if listing.status in (ListingStatus.FILTERED, ListingStatus.DISMISSED):
        listing.status = ListingStatus.NEW
        listing.last_seen_at = utcnow()
        session.add(listing)
        session.commit()
        session.refresh(listing)
    return listing


@router.post("/{listing_id}/dismiss", response_model=JobListingRead)
def dismiss_listing(
    listing_id: int, session: Session = Depends(get_session)
) -> JobListing:
    listing = session.get(JobListing, listing_id)
    if listing is None:
        raise HTTPException(status_code=404, detail="Listing not found")
    listing.status = ListingStatus.DISMISSED
    listing.last_seen_at = utcnow()
    session.add(listing)
    session.commit()
    session.refresh(listing)
    return listing
