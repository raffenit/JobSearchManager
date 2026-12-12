"""Gmail OAuth + sync endpoints."""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlmodel import Session

from app.db import get_session
from app.services.gmail import sync as gmail_sync
from app.services.gmail import tokens
from app.services.gmail.client import GmailAPIError

log = logging.getLogger(__name__)
router = APIRouter(prefix="/gmail", tags=["gmail"])


@router.get("/configured")
def gmail_configured() -> dict[str, bool]:
    return {"configured": tokens.is_configured()}


@router.get("/auth-url")
def gmail_auth_url(request: Request) -> dict[str, str]:
    if not tokens.is_configured():
        raise HTTPException(status_code=503, detail="Gmail OAuth is not configured")
    redirect = tokens.redirect_uri(str(request.base_url))
    state = tokens.create_auth_state(redirect)
    return {"url": tokens.build_auth_url(redirect, state)}


@router.get("/callback")
def gmail_callback(code: str, state: str) -> RedirectResponse:
    redirect = tokens.consume_auth_state(state)
    if redirect is None:
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state")
    try:
        tokens.complete_authorization(code, redirect)
    except tokens.OAuthError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return RedirectResponse(url="/", status_code=303)


@router.get("/status")
def gmail_status(session: Session = Depends(get_session)) -> dict:
    from app.models import SyncState

    state = session.get(SyncState, gmail_sync.GMAIL_SOURCE)
    return {
        "configured": tokens.is_configured(),
        "connected": tokens.is_connected(),
        "email": tokens.account_email(),
        "last_sync_at": state.updated_at.isoformat() if state and state.cursor else None,
    }


@router.post("/sync")
def gmail_sync_now(
    backfill: bool = False, session: Session = Depends(get_session)
) -> dict:
    """Sync now; `?backfill=true` forces the domain-query path and only
    fetches threads not already stored (for mail predating a watch)."""
    if not tokens.is_connected():
        raise HTTPException(status_code=409, detail="Gmail is not connected")
    try:
        stats = gmail_sync.run_sync(session, backfill=backfill)
    except tokens.OAuthError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except GmailAPIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return stats.as_dict()
