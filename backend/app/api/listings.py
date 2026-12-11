"""Job listings API — read feed, status actions, manual poll/score."""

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
from app.services.jobsources.poller import PollStats, poll_all
from app.services.jobsources.scoring import match_score

router = APIRouter(prefix="/listings", tags=["listings"])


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
