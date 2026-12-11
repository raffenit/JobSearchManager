"""User profile — job-search targeting criteria tied to the Gmail account."""

import os
import re
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlmodel import Session, select

from app.db import get_session
from app.models import (
    ProfileRead,
    ProfileUpdate,
    ResumeRead,
    UserProfile,
    utcnow,
)
from app.services.gmail import tokens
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
