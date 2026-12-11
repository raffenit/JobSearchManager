"""Job listings API — read feed + manual poll trigger."""

from fastapi import APIRouter, Depends
from sqlmodel import Session, select

from app.db import get_session
from app.models import JobListing, JobListingRead, ListingStatus
from app.services.jobsources.poller import PollStats, poll_all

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
