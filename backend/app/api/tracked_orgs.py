"""Tracked-org watchlist: organizations (staffing agencies, recruiters,
career centers, target employers) whose people we always ingest mail from,
and whose own career sites we can poll for openings."""

import logging
import threading

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.db import engine, get_session
from app.models import TrackedOrg, TrackedOrgCreate, TrackedOrgRead, TrackedOrgUpdate
from app.services.gmail import sync as gmail_sync
from app.services.gmail import tokens
from app.services.gmail.linking import org_sender_domains
from app.services.gmail.rules import normalize_domain
from app.services.jobsources.discover import discover_careers_url
from app.services.jobsources.registry import detect_adapter

log = logging.getLogger(__name__)

router = APIRouter(prefix="/tracked-orgs", tags=["tracked-orgs"])


def _backfill_org_mail(domains: set[str]) -> None:
    """Pull the new org's existing Gmail threads — mail that arrived before
    the org was watched sits behind the sync cursor and would otherwise
    wait for history expiry (~a week) to surface."""
    try:
        if not tokens.is_connected():
            return
        with Session(engine) as session:
            stats = gmail_sync.run_sync(
                session, backfill=True, only_domains=domains
            )
        log.info("tracked-org mail backfill (%s): %s", ",".join(sorted(domains)), stats.as_dict())
    except Exception:
        log.exception("tracked-org mail backfill failed")


def _validate_careers_url(url: str | None) -> str | None:
    if url is None:
        return None
    url = url.strip()
    if not url:
        return None
    if detect_adapter(url) is None:
        raise HTTPException(
            status_code=422,
            detail=(
                "unsupported careers platform — supported: ADP MyJobs "
                "(myjobs.adp.com), Workday (*.myworkdayjobs.com), Greenhouse, "
                "Lever, Ashby, SmartRecruiters, Rippling (ats.rippling.com)"
            ),
        )
    return url


@router.get("", response_model=list[TrackedOrgRead])
def list_tracked_orgs(session: Session = Depends(get_session)) -> list[TrackedOrg]:
    return list(session.exec(select(TrackedOrg).order_by(TrackedOrg.name)).all())


@router.post("", response_model=TrackedOrgRead, status_code=201)
def create_tracked_org(
    payload: TrackedOrgCreate, session: Session = Depends(get_session)
) -> TrackedOrg:
    name = payload.name.strip()
    domain = normalize_domain(payload.domain)
    domain_aliases = payload.domain_aliases
    if domain_aliases:
        domain_aliases = ",".join(
            d for d in (normalize_domain(p) for p in domain_aliases.split(",")) if d
        ) or None
    careers_url = _validate_careers_url(payload.careers_url)
    if not name:
        raise HTTPException(status_code=422, detail="name is required")
    if "." not in domain or len(domain) < 4:
        raise HTTPException(status_code=422, detail=f"invalid domain: {payload.domain!r}")
    existing = session.exec(select(TrackedOrg).where(TrackedOrg.domain == domain)).first()
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"{domain} is already tracked")
    org = TrackedOrg(
        name=name, domain=domain, domain_aliases=domain_aliases,
        careers_url=careers_url, is_staffing=payload.is_staffing,
    )
    session.add(org)
    session.commit()
    session.refresh(org)
    threading.Thread(
        target=_backfill_org_mail,
        args=(org_sender_domains(org),),
        daemon=True,
    ).start()
    return org


@router.patch("/{org_id}", response_model=TrackedOrgRead)
def update_tracked_org(
    org_id: int,
    payload: TrackedOrgUpdate,
    session: Session = Depends(get_session),
) -> TrackedOrg:
    org = session.get(TrackedOrg, org_id)
    if org is None:
        raise HTTPException(status_code=404, detail="Tracked org not found")
    data = payload.model_dump(exclude_unset=True)
    if "domain" in data:
        if data["domain"] is None:
            raise HTTPException(status_code=422, detail="domain cannot be empty")
        domain = normalize_domain(data["domain"])
        if "." not in domain or len(domain) < 4:
            raise HTTPException(
                status_code=422, detail=f"invalid domain: {data['domain']!r}"
            )
        clash = session.exec(
            select(TrackedOrg).where(
                TrackedOrg.domain == domain, TrackedOrg.id != org_id
            )
        ).first()
        if clash is not None:
            raise HTTPException(status_code=409, detail=f"{domain} is already tracked")
        data["domain"] = domain
    if "careers_url" in data:
        data["careers_url"] = _validate_careers_url(data["careers_url"])
    if "domain_aliases" in data:
        raw_aliases = data["domain_aliases"]
        data["domain_aliases"] = (
            ",".join(
                d
                for d in (normalize_domain(p) for p in raw_aliases.split(","))
                if d
            )
            or None
            if raw_aliases
            else None
        )
    old_domains = org_sender_domains(org)
    for field, value in data.items():
        if field == "name":
            if not isinstance(value, str) or not value.strip():
                raise HTTPException(status_code=422, detail="name cannot be empty")
            value = value.strip()
        setattr(org, field, value)
    session.add(org)
    session.commit()
    session.refresh(org)
    added_domains = org_sender_domains(org) - old_domains
    if added_domains:
        threading.Thread(
            target=_backfill_org_mail,
            args=(added_domains,),
            daemon=True,
        ).start()
    return org


@router.post("/{org_id}/discover-careers")
def discover_org_careers(org_id: int, session: Session = Depends(get_session)) -> dict:
    """Fingerprint the org's website for a supported ATS board.

    Returns a suggestion only — the caller applies it via PATCH so a
    wrong guess never silently rewrites careers_url.
    """
    org = session.get(TrackedOrg, org_id)
    if org is None:
        raise HTTPException(status_code=404, detail="Tracked org not found")
    result = discover_careers_url(org.domain)
    return {
        "careers_url": result.careers_url,
        "platform": result.platform,
        "adapter": result.adapter,
        "pages_checked": len(result.checked),
    }


@router.delete("/{org_id}", status_code=204)
def delete_tracked_org(org_id: int, session: Session = Depends(get_session)) -> None:
    org = session.get(TrackedOrg, org_id)
    if org is None:
        raise HTTPException(status_code=404, detail="Tracked org not found")
    session.delete(org)
    session.commit()
