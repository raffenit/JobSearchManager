"""User profile — job-search targeting criteria tied to the Gmail account."""

from fastapi import APIRouter, Depends
from sqlmodel import Session, select

from app.db import get_session
from app.models import ProfileRead, ProfileUpdate, UserProfile, utcnow
from app.services.gmail import tokens

router = APIRouter(prefix="/profile", tags=["profile"])


@router.get("", response_model=ProfileRead | None)
def get_profile(session: Session = Depends(get_session)) -> UserProfile | None:
    return session.exec(select(UserProfile).order_by(UserProfile.id)).first()


@router.put("", response_model=ProfileRead)
def upsert_profile(
    payload: ProfileUpdate, session: Session = Depends(get_session)
) -> UserProfile:
    email = (payload.email or "").strip() or tokens.account_email() or ""
    if not email:
        from fastapi import HTTPException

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
