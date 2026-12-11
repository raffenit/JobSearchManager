"""Blocked senders: domains or full addresses the user marked as
always-junk. The classifier scores matching mail 0; watched orgs still win."""

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.db import get_session
from app.models import BlockedSender, BlockedSenderCreate, BlockedSenderRead
from app.services.gmail.client import extract_email_address
from app.services.gmail.rules import normalize_domain

router = APIRouter(prefix="/blocked-senders", tags=["blocked-senders"])


def _normalize(pattern: str) -> tuple[str, str]:
    """Return (kind, normalized pattern). '@' → full email, else domain."""
    raw = pattern.strip().lower()
    if not raw:
        raise HTTPException(status_code=422, detail="pattern is required")
    if "@" in raw:
        address = extract_email_address(raw).lower()
        if not address or "@" not in address:
            raise HTTPException(status_code=422, detail="invalid email address")
        return "email", address
    domain = normalize_domain(raw)
    if not domain or "." not in domain:
        raise HTTPException(status_code=422, detail="invalid domain")
    return "domain", domain


@router.get("", response_model=list[BlockedSenderRead])
def list_blocked(session: Session = Depends(get_session)) -> list[BlockedSender]:
    return list(session.exec(select(BlockedSender).order_by(BlockedSender.pattern)).all())


@router.post("", response_model=BlockedSenderRead, status_code=201)
def create_blocked(
    payload: BlockedSenderCreate, session: Session = Depends(get_session)
) -> BlockedSender:
    kind, pattern = _normalize(payload.pattern)
    if payload.kind and payload.kind != kind:
        raise HTTPException(
            status_code=422, detail=f"kind must be '{kind}' for this pattern"
        )
    existing = session.exec(
        select(BlockedSender).where(BlockedSender.pattern == pattern)
    ).first()
    if existing:
        return existing
    blocked = BlockedSender(pattern=pattern, kind=kind)
    session.add(blocked)
    session.commit()
    session.refresh(blocked)
    return blocked


@router.delete("/{blocked_id}", status_code=204)
def delete_blocked(blocked_id: int, session: Session = Depends(get_session)) -> None:
    blocked = session.get(BlockedSender, blocked_id)
    if blocked is None:
        raise HTTPException(status_code=404, detail="Blocked sender not found")
    session.delete(blocked)
    session.commit()
