"""User profile — job-search targeting criteria tied to the Gmail account."""

import os
import re
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlmodel import Session, select

from app.db import get_session
from app.models import (
    JobListing,
    ListingStatus,
    LLMProviderEntry,
    LLMSettingsRead,
    LLMSettingsUpdate,
    ProfileRead,
    ProfileUpdate,
    ResumeRead,
    UserProfile,
    utcnow,
)
from app.services.gmail import tokens
from app.services.jobsources.role import is_excluded_title, parse_excluded_keywords
from app.services.resume import extract_resume_text

router = APIRouter(prefix="/profile", tags=["profile"])

_RESUME_DIR = Path(os.environ.get("DATA_DIR", "data")) / "resumes"
_MAX_RESUME_BYTES = 10 * 1024 * 1024
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _profile_or_404(session: Session) -> UserProfile:
    profile = session.exec(select(UserProfile).order_by(UserProfile.id)).first()
    if profile is None:
        raise HTTPException(status_code=404, detail="No profile yet")
    return profile


def _profile_for_write(session: Session) -> UserProfile:
    email = tokens.account_email()
    if not email:
        raise HTTPException(
            status_code=422, detail="Connect Gmail before saving personal info"
        )
    profile = session.exec(
        select(UserProfile).where(UserProfile.email == email)
    ).first()
    if profile is None:
        profile = UserProfile(email=email)
        session.add(profile)
        session.flush()
    return profile


@router.get("", response_model=ProfileRead | None)
def get_profile(session: Session = Depends(get_session)) -> UserProfile | None:
    return session.exec(select(UserProfile).order_by(UserProfile.id)).first()


@router.put("", response_model=ProfileRead)
def upsert_profile(
    payload: ProfileUpdate, session: Session = Depends(get_session)
) -> UserProfile:
    email = (payload.email or "").strip() or tokens.account_email() or ""
    if not email:
        raise HTTPException(status_code=422, detail="email is required")
    profile = session.exec(select(UserProfile).where(UserProfile.email == email)).first()
    if profile is None:
        profile = UserProfile(email=email)
        session.add(profile)
    data = payload.model_dump(exclude_unset=True, exclude={"email"})
    for field, value in data.items():
        setattr(profile, field, value)
    if "excluded_keywords" in data:
        excluded_kw = parse_excluded_keywords(profile.excluded_keywords)
        if excluded_kw:
            new_listings = session.exec(
                select(JobListing).where(JobListing.status == ListingStatus.NEW)
            ).all()
            for listing in new_listings:
                if is_excluded_title(listing.title, excluded_kw):
                    listing.status = ListingStatus.FILTERED
                    session.add(listing)
    profile.updated_at = utcnow()
    session.commit()
    session.refresh(profile)
    return profile


@router.post("/resume", response_model=ProfileRead)
async def upload_resume(
    file: UploadFile = File(...), session: Session = Depends(get_session)
) -> UserProfile:
    data = await file.read()
    if len(data) > _MAX_RESUME_BYTES:
        raise HTTPException(status_code=413, detail="Resume exceeds 10 MB limit")
    filename = file.filename or "resume"
    try:
        text = extract_resume_text(filename, data)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    profile = _profile_for_write(session)
    _RESUME_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = _SAFE_NAME_RE.sub("_", filename)[:120] or "resume"
    (_RESUME_DIR / safe_name).write_bytes(data)

    profile.resume_filename = filename
    profile.resume_text = text
    profile.resume_uploaded_at = utcnow()
    profile.updated_at = utcnow()
    session.add(profile)
    session.commit()
    session.refresh(profile)
    return profile


@router.get("/resume", response_model=ResumeRead)
def get_resume(session: Session = Depends(get_session)) -> ResumeRead:
    profile = _profile_or_404(session)
    return ResumeRead(
        filename=profile.resume_filename,
        uploaded_at=profile.resume_uploaded_at,
        text=profile.resume_text,
    )


def _mask_key(key: str) -> str:
    if not key:
        return ""
    return f"{key[:6]}…{key[-4:]}" if len(key) > 14 else "•••"


def _public_provider(p: dict) -> dict:
    key = str(p.get("api_key") or "")
    return {
        "name": p.get("name", ""),
        "base_url": p.get("base_url", ""),
        "model": p.get("model", ""),
        "embedding_model": p.get("embedding_model", ""),
        "embedding_batch": bool(p.get("embedding_batch") or False),
        "api_key": _mask_key(key),
        "key_set": bool(key),
    }


def _llm_settings(session: Session) -> LLMSettingsRead:
    profile = session.exec(select(UserProfile).order_by(UserProfile.id)).first()
    custom = (profile.llm_providers if profile else None) or []
    if custom:
        return LLMSettingsRead(
            source="custom", providers=[_public_provider(p) for p in custom]
        )
    from app.services.ai import llm_providers

    return LLMSettingsRead(
        source="env", providers=[_public_provider(vars(p)) for p in llm_providers()]
    )


@router.get("/llm", response_model=LLMSettingsRead)
def get_llm_settings(session: Session = Depends(get_session)) -> LLMSettingsRead:
    return _llm_settings(session)


@router.put("/llm", response_model=LLMSettingsRead)
def save_llm_settings(
    payload: LLMSettingsUpdate, session: Session = Depends(get_session)
) -> LLMSettingsRead:
    for entry in payload.providers:
        if not entry.name.strip() or not entry.base_url.strip() or not entry.model.strip():
            raise HTTPException(
                status_code=422,
                detail="each provider needs name, base_url, and model",
            )

    profile = session.exec(select(UserProfile).order_by(UserProfile.id)).first()
    if profile is None:
        profile = UserProfile(email=tokens.account_email() or "local")
        session.add(profile)

    # Inherit keys when the client echoes back the masked value or leaves
    # the field empty: stored custom key first, then same-named env
    # provider (covers the first save of an env-sourced chain).
    from app.services.ai.client import _providers_from_env

    stored = {
        str(p.get("name")): str(p.get("api_key") or "")
        for p in (profile.llm_providers or [])
        if isinstance(p, dict)
    }
    env_keys = {p.name: p.api_key for p in _providers_from_env()}
    providers = []
    for entry in payload.providers:
        key = entry.api_key.strip()
        stored_key = stored.get(entry.name.strip(), "")
        if not key or (stored_key and key == _mask_key(stored_key)):
            key = stored_key or env_keys.get(entry.name.strip(), "")
        providers.append(
            {
                "name": entry.name.strip(),
                "base_url": entry.base_url.strip().rstrip("/"),
                "api_key": key,
                "model": entry.model.strip(),
                "embedding_model": entry.embedding_model.strip(),
                "embedding_batch": entry.embedding_batch,
            }
        )

    # Empty list = clear override, fall back to env config.
    profile.llm_providers = providers or None
    profile.updated_at = utcnow()
    session.add(profile)
    session.commit()
    return _llm_settings(session)
