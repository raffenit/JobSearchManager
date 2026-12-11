from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.db import get_session
from app.models import (
    Application,
    MailSource,
    Message,
    MessageRead,
    Thread,
    ThreadRead,
    ThreadUpdate,
    utcnow,
)

router = APIRouter(prefix="/threads", tags=["threads"])

JUNK_REASONS = {"sender", "topic", "personal", "other"}


@router.get("", response_model=list[ThreadRead])
def list_threads(
    source: MailSource | None = None,
    application_id: int | None = None,
    unlinked_only: bool = False,
    review: str | None = None,
    session: Session = Depends(get_session),
) -> list[Thread]:
    statement = select(Thread).order_by(Thread.last_message_at.desc())
    if source is not None:
        statement = statement.where(Thread.source == source)
    if application_id is not None:
        statement = statement.where(Thread.application_id == application_id)
    if unlinked_only:
        statement = statement.where(Thread.application_id.is_(None))
    if review == "pending":
        # Review queue: borderline threads awaiting a verdict. The default
        # view hides pending items and anything labeled junk.
        statement = statement.where(Thread.needs_review.is_(True))
    else:
        statement = statement.where(
            Thread.needs_review.is_(False),
            (Thread.review_verdict.is_(None)) | (Thread.review_verdict == "relevant"),
        )
    return list(session.exec(statement).all())


@router.get("/{thread_id}", response_model=ThreadRead)
def get_thread(thread_id: int, session: Session = Depends(get_session)) -> Thread:
    thread = session.get(Thread, thread_id)
    if thread is None:
        raise HTTPException(status_code=404, detail="Thread not found")
    return thread


@router.patch("/{thread_id}", response_model=ThreadRead)
def update_thread(
    thread_id: int,
    payload: ThreadUpdate,
    session: Session = Depends(get_session),
) -> Thread:
    thread = session.get(Thread, thread_id)
    if thread is None:
        raise HTTPException(status_code=404, detail="Thread not found")
    data = payload.model_dump(exclude_unset=True)
    if "application_id" in data and data["application_id"] is not None:
        app = session.get(Application, data["application_id"])
        if app is None:
            raise HTTPException(status_code=404, detail="Application not found")
    if "review_verdict" in data:
        verdict = data["review_verdict"]
        if verdict is not None and verdict not in ("relevant", "junk"):
            raise HTTPException(
                status_code=422, detail="review_verdict must be 'relevant' or 'junk'"
            )
        thread.needs_review = False
        thread.reviewed_at = utcnow() if verdict is not None else None
    if (
        "junk_reason" in data
        and data["junk_reason"] is not None
        and data["junk_reason"] not in JUNK_REASONS
    ):
        raise HTTPException(
            status_code=422,
            detail="junk_reason must be one of: " + ", ".join(sorted(JUNK_REASONS)),
        )
    for field, value in data.items():
        setattr(thread, field, value)
    session.add(thread)
    session.commit()
    session.refresh(thread)
    return thread


@router.get("/{thread_id}/messages", response_model=list[MessageRead])
def list_messages(
    thread_id: int, session: Session = Depends(get_session)
) -> list[Message]:
    thread = session.get(Thread, thread_id)
    if thread is None:
        raise HTTPException(status_code=404, detail="Thread not found")
    statement = (
        select(Message).where(Message.thread_id == thread_id).order_by(Message.sent_at)
    )
    return list(session.exec(statement).all())
