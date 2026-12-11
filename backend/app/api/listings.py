"""Job listings API — read feed, status actions, manual poll/score."""

import threading

from fastapi import APIRouter, Depends, HTTPException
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
    UserProfile,
    utcnow,
)
from app.services.jobsources.fetch_page import fetch_posting_text
from app.services.jobsources.poller import PollStats, poll_all
from app.services.jobsources.scoring import match_score

router = APIRouter(prefix="/listings", tags=["listings"])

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
    statement = select(JobListing).order_by(JobListing.last_seen_at.desc())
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
def score_listings(session: Session = Depends(get_session)) -> dict:
    """(Re)compute keyword match scores for every listing with a description."""
    profile = session.exec(select(UserProfile)).first()
    resume_text = profile.resume_text if profile else None
    listings = session.exec(
        select(JobListing).where(JobListing.description.is_not(None))
    ).all()
    scored = 0
    for listing in listings:
        score = match_score(listing.description, resume_text)
        if score is not None and score != listing.match_score:
            listing.match_score = score
            session.add(listing)
            scored += 1
    session.commit()
    return {"scored": scored, "total": len(listings)}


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


def _enrich_worker() -> None:
    from app.db import engine

    try:
        with Session(engine) as session:
            profile = session.exec(select(UserProfile)).first()
            resume_text = profile.resume_text if profile else None
            listings = session.exec(
                select(JobListing).where(
                    JobListing.description.is_(None),
                    JobListing.url.is_not(None),
                )
            ).all()
            _enrich_state["total"] = len(listings)
            for listing in listings:
                try:
                    text = fetch_posting_text(listing.url)
                    if text:
                        listing.description = text[:20000]
                    if text and resume_text:
                        listing.match_score = match_score(text, resume_text)
                    session.add(listing)
                except Exception:
                    _enrich_state["errors"] += 1
                _enrich_state["done"] += 1
                if _enrich_state["done"] % 10 == 0:
                    session.commit()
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
