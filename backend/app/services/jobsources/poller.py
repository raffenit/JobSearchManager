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

from app.models import JobListing, ListingStatus, TrackedOrg, utcnow
from app.services.jobsources.base import JobPosting, make_client
from app.services.jobsources.registry import detect_adapter

log = logging.getLogger(__name__)


@dataclass
class OrgPollStats:
    org: str
    source: str | None = None
    fetched: int = 0
    new: int = 0
    updated: int = 0
    error: str | None = None


@dataclass
class PollStats:
    orgs: int = 0
    fetched: int = 0
    new: int = 0
    updated: int = 0
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "orgs": self.orgs,
            "fetched": self.fetched,
            "new": self.new,
            "updated": self.updated,
            "errors": self.errors,
        }


def upsert_listing(
    session: Session, org: TrackedOrg, source: str, posting: JobPosting
) -> bool:
    """Insert or refresh a listing. Returns True when newly created."""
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
        session.add(
            JobListing(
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
        )
        return True
    existing.title = posting.title
    existing.location = posting.location or existing.location
    existing.last_seen_at = now
    return False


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
    for posting in postings:
        if upsert_listing(session, org, adapter.name, posting):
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
            if org_stats.error:
                stats.errors.append(f"{org.name}: {org_stats.error}")
            session.commit()  # per-org commit so one failure doesn't roll back all
    finally:
        client.close()
    return stats
