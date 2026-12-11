"""Core domain models.

`Application` is the spine of the tracker — every job posting, email thread,
and note hangs off it. `JobListing` holds scraped postings before/after they
are tracked; `Thread`/`Message` are the unified communications feed.
"""

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from sqlmodel import Field, Relationship, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ApplicationStage(str, Enum):
    SAVED = "saved"
    APPLIED = "applied"
    SCREEN = "screen"
    INTERVIEW = "interview"
    OFFER = "offer"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


class JobSource(str, Enum):
    INDEED = "indeed"
    LINKEDIN = "linkedin"
    DIRECT = "direct"
    OTHER = "other"


class MailSource(str, Enum):
    GMAIL = "gmail"
    INDEED_ALERT = "indeed-alert"
    LINKEDIN_ALERT = "linkedin-alert"
    ATS = "ats"
    OTHER = "other"


class MessageDirection(str, Enum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class ListingStatus(str, Enum):
    NEW = "new"
    SAVED = "saved"
    DISMISSED = "dismissed"
    APPLIED = "applied"


class Application(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    company: str = Field(index=True)
    role: str
    source: JobSource = JobSource.OTHER
    stage: ApplicationStage = Field(default=ApplicationStage.SAVED, index=True)
    url: Optional[str] = None
    location: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    threads: list["Thread"] = Relationship(back_populates="application")


class JobListing(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    source: str = Field(index=True)
    external_id: Optional[str] = Field(default=None, index=True)
    title: str
    company: str = Field(index=True)
    url: str = Field(unique=True)
    location: Optional[str] = None
    description: Optional[str] = None
    match_score: Optional[float] = None
    status: ListingStatus = Field(default=ListingStatus.NEW, index=True)
    application_id: Optional[int] = Field(default=None, foreign_key="application.id")
    first_seen_at: datetime = Field(default_factory=utcnow)
    last_seen_at: datetime = Field(default_factory=utcnow)


class Thread(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    source: MailSource = Field(index=True)
    subject: str
    counterpart: Optional[str] = None
    provider_thread_id: Optional[str] = Field(default=None, index=True)
    application_id: Optional[int] = Field(default=None, foreign_key="application.id", index=True)
    snippet: Optional[str] = None
    last_message_at: datetime = Field(default_factory=utcnow, index=True)
    created_at: datetime = Field(default_factory=utcnow)

    application: Optional[Application] = Relationship(back_populates="threads")
    messages: list["Message"] = Relationship(back_populates="thread")


class Message(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    thread_id: int = Field(foreign_key="thread.id", index=True)
    external_id: Optional[str] = Field(default=None, unique=True, index=True)
    direction: MessageDirection
    sender: str
    body_text: Optional[str] = None
    sent_at: datetime = Field(default_factory=utcnow)

    thread: Thread = Relationship(back_populates="messages")


class SyncState(SQLModel, table=True):
    """Per-source sync cursor (e.g. Gmail historyId)."""

    source: str = Field(primary_key=True)
    cursor: Optional[str] = None
    updated_at: datetime = Field(default_factory=utcnow)


# --- API schemas (no table) ---


class ApplicationCreate(SQLModel):
    company: str
    role: str
    source: JobSource = JobSource.OTHER
    stage: ApplicationStage = ApplicationStage.SAVED
    url: Optional[str] = None
    location: Optional[str] = None
    notes: Optional[str] = None


class ApplicationUpdate(SQLModel):
    company: Optional[str] = None
    role: Optional[str] = None
    source: Optional[JobSource] = None
    stage: Optional[ApplicationStage] = None
    url: Optional[str] = None
    location: Optional[str] = None
    notes: Optional[str] = None


class ThreadRead(SQLModel):
    id: int
    source: MailSource
    subject: str
    counterpart: Optional[str]
    application_id: Optional[int]
    snippet: Optional[str]
    last_message_at: datetime


class MessageRead(SQLModel):
    id: int
    direction: MessageDirection
    sender: str
    body_text: Optional[str]
    sent_at: datetime


class ThreadUpdate(SQLModel):
    application_id: Optional[int] = None
