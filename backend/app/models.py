"""Core domain models.

`Application` is the spine of the tracker — every job posting, email thread,
and note hangs off it. `JobListing` holds scraped postings before/after they
are tracked; `Thread`/`Message` are the unified communications feed.
"""

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from sqlmodel import Field, Relationship, SQLModel
from sqlalchemy import JSON, Column


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ApplicationStage(str, Enum):
    SAVED = "saved"
    APPLIED = "applied"
    # Staffing-only stage: the agency relationship is engaged (they're
    # working roles for you) — "applied" doesn't describe it.
    ACTIVE = "active"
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


class ApplicationKind(str, Enum):
    """Job application vs staffing-agency engagement — different pipeline
    flow, same linking spine for threads."""

    JOB = "job"
    STAFFING = "staffing"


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
    FILTERED = "filtered"  # auto-filtered by target-location rules


class Application(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    company: str = Field(index=True)
    role: str
    source: JobSource = JobSource.OTHER
    stage: ApplicationStage = Field(default=ApplicationStage.SAVED, index=True)
    kind: ApplicationKind = Field(default=ApplicationKind.JOB, index=True)
    url: Optional[str] = None
    location: Optional[str] = None
    notes: Optional[str] = None
    # Resume-match analysis result (JSON): status running/done/error plus
    # requirements verdicts and resume-item relevance. Written by
    # services.ai.analysis as a background task.
    match_analysis: Optional[dict] = Field(
        default=None, sa_column=Column(JSON)
    )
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
    # Cached embedding of core_text(description) — avoids re-paying for
    # embeddings on unchanged text across rescoring/polls.
    embedding: Optional[str] = None
    embedding_hash: Optional[str] = None
    score_version: Optional[int] = None
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    salary_text: Optional[str] = None
    status: ListingStatus = Field(default=ListingStatus.NEW, index=True)
    application_id: Optional[int] = Field(default=None, foreign_key="application.id")
    tracked_org_id: Optional[int] = Field(
        default=None, foreign_key="trackedorg.id", index=True
    )
    first_seen_at: datetime = Field(default_factory=utcnow)
    last_seen_at: datetime = Field(default_factory=utcnow)

    @property
    def seniority(self) -> Optional[str]:
        from app.services.jobsources.seniority import parse_level

        level = parse_level(self.title)
        return level.key if level else None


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
    # Relevance scoring + human review loop. match_score is the classifier
    # score at ingest; needs_review marks borderline threads awaiting a
    # verdict; review_verdict records the label ("relevant"/"junk") — the
    # accumulated labels are the training set for tuning the rules.
    match_score: int = 0
    needs_review: bool = Field(default=False, index=True)
    review_verdict: Optional[str] = None
    # Why the user labeled it junk: "sender" | "topic" | "personal" |
    # "other" — structured training signal alongside the verdict.
    junk_reason: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    # Lane the thread belongs to: "outreach" (human-initiated contact),
    # "update" (automated notifications), "research" (paid studies —
    # quarantined from job mail). Computed at ingest by
    # rules.classify_mail_kind.
    mail_kind: str = Field(default="update", index=True)
    # Advisory sketch signals from rules.risk_flags — e.g.
    # ["payment_requested", "free_email_sender"]. Stored as JSON.
    risk_flags: Optional[list[str]] = Field(
        default=None, sa_column=Column(JSON)
    )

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


class TrackedOrg(SQLModel, table=True):
    """Organization whose people we always ingest mail from — staffing
    agencies, recruiters, universities — even when a message has no
    job-related keywords. `careers_url` optionally points at the org's own
    career site so the job-source poller can pull its openings."""

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    domain: str = Field(unique=True, index=True)
    # Extra sender domains (comma-separated) — agencies often mail from a
    # parent/career domain different from their site (myKelly recruits
    # from kellyservices.com). Counted as watched domains and used for
    # staffing-org sender matching.
    domain_aliases: Optional[str] = None
    careers_url: Optional[str] = None
    # Staffing agencies get threads auto-linked to a kind=staffing
    # Application (the Staffing tab pipeline) rather than a job app.
    is_staffing: bool = Field(default=False)
    created_at: datetime = Field(default_factory=utcnow)


class UserProfile(SQLModel, table=True):
    """Single-user job-search targeting profile, keyed by the connected
    Gmail address. Drives future matching/scoring and documents intent."""

    id: Optional[int] = Field(default=None, primary_key=True)
    email: str = Field(unique=True, index=True)
    target_locations: Optional[str] = None  # e.g. "DFW / North Texas"
    role_domains: Optional[str] = None  # e.g. "medical device, med informatics"
    excluded_keywords: Optional[str] = None  # comma-separated title blacklist
    company_size_pref: Optional[str] = None  # e.g. "small to medium"
    employment_types: Optional[str] = None  # e.g. "contract, part-time, full-time"
    notes: Optional[str] = None
    # Contact/identity fields — used by cover letters, resume headers, and
    # application forms later.
    full_name: Optional[str] = None
    phone: Optional[str] = None
    linkedin_url: Optional[str] = None
    portfolio_url: Optional[str] = None
    salary_expectation: Optional[str] = None
    work_authorization: Optional[str] = None
    # Master resume: raw file kept under DATA_DIR/resumes/, extracted text
    # here so the matcher/tailoring features can use it without re-parsing.
    resume_filename: Optional[str] = None
    resume_text: Optional[str] = None
    resume_uploaded_at: Optional[datetime] = None
    # UI-managed LLM provider chain (overrides LLM_PROVIDERS env when set).
    # Stored as JSON list of {name, base_url, api_key, model}.
    llm_providers: Optional[list] = Field(
        default=None, sa_column=Column(JSON)
    )
    updated_at: datetime = Field(default_factory=utcnow)


# --- API schemas (no table) ---


class ApplicationCreate(SQLModel):
    company: str
    role: str
    source: JobSource = JobSource.OTHER
    stage: ApplicationStage = ApplicationStage.SAVED
    kind: ApplicationKind = ApplicationKind.JOB
    url: Optional[str] = None
    location: Optional[str] = None
    notes: Optional[str] = None


class ApplicationUpdate(SQLModel):
    company: Optional[str] = None
    role: Optional[str] = None
    source: Optional[JobSource] = None
    stage: Optional[ApplicationStage] = None
    kind: Optional[ApplicationKind] = None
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
    match_score: int = 0
    needs_review: bool = False
    review_verdict: Optional[str] = None
    mail_kind: str = "update"
    risk_flags: Optional[list[str]] = None
    provider_thread_id: Optional[str] = None


class MessageRead(SQLModel):
    id: int
    direction: MessageDirection
    sender: str
    body_text: Optional[str]
    sent_at: datetime


class ThreadUpdate(SQLModel):
    application_id: Optional[int] = None
    review_verdict: Optional[str] = None  # "relevant" | "junk"
    junk_reason: Optional[str] = None  # "sender" | "topic" | "personal" | "other"


class BlockedSender(SQLModel, table=True):
    """Sender the user marked as always-junk — domain or full address.
    Checked by the classifier before scoring; watched orgs still win."""

    id: Optional[int] = Field(default=None, primary_key=True)
    pattern: str = Field(unique=True, index=True)  # lowercase domain or email
    kind: str = "domain"  # "domain" | "email"
    created_at: datetime = Field(default_factory=utcnow)


class BlockedSenderCreate(SQLModel):
    pattern: str
    kind: Optional[str] = None  # auto-detected from "@" when omitted


class BlockedSenderRead(SQLModel):
    id: int
    pattern: str
    kind: str
    created_at: datetime


class TrackedOrgCreate(SQLModel):
    name: str
    domain: str
    domain_aliases: Optional[str] = None
    careers_url: Optional[str] = None
    is_staffing: bool = False


class TrackedOrgUpdate(SQLModel):
    name: Optional[str] = None
    domain: Optional[str] = None
    domain_aliases: Optional[str] = None
    careers_url: Optional[str] = None
    is_staffing: Optional[bool] = None


class JobListingRead(SQLModel):
    id: int
    source: str
    external_id: Optional[str]
    title: str
    company: str
    url: str
    location: Optional[str]
    description: Optional[str]
    match_score: Optional[float]
    salary_min: Optional[float]
    salary_max: Optional[float]
    salary_text: Optional[str]
    seniority: Optional[str]
    status: ListingStatus
    tracked_org_id: Optional[int]
    first_seen_at: datetime
    last_seen_at: datetime


class ProfileRead(SQLModel):
    id: int
    email: str
    target_locations: Optional[str]
    role_domains: Optional[str]
    excluded_keywords: Optional[str]
    company_size_pref: Optional[str]
    employment_types: Optional[str]
    notes: Optional[str]
    full_name: Optional[str]
    phone: Optional[str]
    linkedin_url: Optional[str]
    portfolio_url: Optional[str]
    salary_expectation: Optional[str]
    work_authorization: Optional[str]
    resume_filename: Optional[str]
    resume_uploaded_at: Optional[datetime]
    updated_at: datetime


class ProfileUpdate(SQLModel):
    email: Optional[str] = None
    target_locations: Optional[str] = None
    role_domains: Optional[str] = None
    excluded_keywords: Optional[str] = None
    company_size_pref: Optional[str] = None
    employment_types: Optional[str] = None
    notes: Optional[str] = None
    full_name: Optional[str] = None
    phone: Optional[str] = None
    linkedin_url: Optional[str] = None
    portfolio_url: Optional[str] = None
    salary_expectation: Optional[str] = None
    work_authorization: Optional[str] = None


class ResumeRead(SQLModel):
    filename: Optional[str]
    uploaded_at: Optional[datetime]
    text: Optional[str]


class LLMProviderEntry(SQLModel):
    name: str
    base_url: str
    api_key: str = ""
    model: str
    embedding_model: str = ""
    embedding_batch: bool = False


class LLMSettingsUpdate(SQLModel):
    # Empty list clears the override → fall back to env config.
    providers: list[LLMProviderEntry] = []


class LLMSettingsRead(SQLModel):
    source: str  # "custom" (DB) | "env"
    providers: list[dict]


class TrackedOrgRead(SQLModel):
    id: int
    name: str
    domain: str
    domain_aliases: Optional[str] = None
    careers_url: Optional[str] = None
    is_staffing: bool = False
    created_at: datetime
