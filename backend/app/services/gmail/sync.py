"""Gmail → SQLite sync orchestrator.

Incremental via history.list cursor (SyncState.source="gmail"); falls back to a
bounded bootstrap query on first run or when the cursor expires. Only
job-related threads are stored — personal mail never enters the inbox tables.
"""

import logging
from dataclasses import dataclass, field
from typing import Container

from sqlmodel import Session, select

from app.models import (
    Application,
    ApplicationKind,
    ApplicationStage,
    BlockedSender,
    JobSource,
    MailSource,
    Message,
    MessageDirection,
    SyncState,
    Thread,
    TrackedOrg,
    utcnow,
)
from app.services.gmail import tokens
from app.services.gmail.client import (
    GmailAPIError,
    GmailClient,
    HistoryExpiredError,
    parse_message,
)
from app.services.gmail.linking import (
    apply_stage_signal,
    ensure_application,
    match_staffing_org,
    message_text,
    org_sender_domains,
    suggest_application,
)
from app.services.gmail.rules import (
    JOB_SCORE_THRESHOLD,
    classify_mail_kind,
    classify_sender,
    job_score,
    risk_flags,
)

log = logging.getLogger(__name__)

GMAIL_SOURCE = "gmail"

# Bounded first-run / cursor-expiry query: recent mail that looks job-related.
BOOTSTRAP_QUERY = (
    "newer_than:180d {subject:application subject:applying subject:position "
    "subject:interview subject:offer from:indeed.com from:linkedin.com}"
)


@dataclass
class SyncStats:
    threads_new: int = 0
    threads_updated: int = 0
    messages_new: int = 0
    skipped_unrelated: int = 0
    linked: int = 0
    queued_for_review: int = 0
    backfilled_candidates: int = 0
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "threads_new": self.threads_new,
            "threads_updated": self.threads_updated,
            "messages_new": self.messages_new,
            "skipped_unrelated": self.skipped_unrelated,
            "linked": self.linked,
            "queued_for_review": self.queued_for_review,
            "backfilled_candidates": self.backfilled_candidates,
            "errors": self.errors,
        }


def _latest_message(thread_data: dict) -> dict | None:
    messages = thread_data.get("messages", [])
    if not messages:
        return None
    return max(messages, key=lambda m: int(m.get("internalDate", 0)))


def _collect_thread_ids(
    client: GmailClient,
    state: SyncState | None,
    stats: SyncStats,
    watched_domains: set[str],
    backfill: bool = False,
    only_domains: Container[str] | None = None,
) -> tuple[list[str], bool]:
    """Return (thread_ids, used_history).

    Incremental path: history.list gives message ids → resolve each to its
    thread (deltas are small). Query path (bootstrap or backfill):
    threads.list matches the query directly — one call per 100 threads
    instead of two calls per message — plus one query per watched org
    domain, since org mail may lack the job keywords the main query
    requires. `only_domains` restricts the per-domain queries (used when
    backfilling a newly tracked org) and skips the generic query.
    """
    if not backfill and state and state.cursor:
        try:
            message_ids = client.list_history_added(state.cursor)
        except HistoryExpiredError:
            log.warning("gmail sync: history cursor expired, falling back to bootstrap query")
        else:
            seen: set[str] = set()
            thread_ids: list[str] = []
            for msg_id in message_ids:
                try:
                    tid = client.get_message(msg_id).get("threadId")
                except GmailAPIError as exc:
                    stats.errors.append(f"message {msg_id}: {exc}")
                    continue
                if tid and tid not in seen:
                    seen.add(tid)
                    thread_ids.append(tid)
            return thread_ids, True

    if only_domains is None:
        thread_ids = client.list_thread_ids(BOOTSTRAP_QUERY)
    else:
        thread_ids = []
    seen_threads = set(thread_ids)
    domain_set = only_domains if only_domains is not None else watched_domains
    for domain in domain_set:
        for tid in client.list_thread_ids(f"from:{domain} newer_than:180d"):
            if tid not in seen_threads:
                seen_threads.add(tid)
                thread_ids.append(tid)
    return thread_ids, False


def _upsert_thread(
    session: Session,
    thread_data: dict,
    applications: list[Application],
    own_email: str | None,
    watched_domains: set[str],
    blocked_domains: set[str],
    blocked_emails: set[str],
    staffing_orgs: list[TrackedOrg],
    tracked_orgs: list[TrackedOrg],
    stats: SyncStats,
) -> None:
    provider_thread_id = thread_data.get("id", "")
    if not provider_thread_id:
        return

    latest = _latest_message(thread_data)
    if latest is None:
        return
    parsed = parse_message(latest, own_email)

    score = job_score(
        parsed.sender, parsed.subject, parsed.snippet, watched_domains,
        parsed.is_bulk, blocked_domains, blocked_emails,
    )
    kind = classify_mail_kind(
        parsed.sender, parsed.subject, parsed.snippet or "",
        classify_sender(parsed.sender), watched_domains,
        blocked_domains, blocked_emails,
    )
    flags = risk_flags(parsed.sender, parsed.subject, parsed.snippet or "")
    # Borderline = unclassified sender with a weak-but-nonzero score. These
    # are stored flagged for human review rather than dropped — the verdicts
    # become the labeled set for tuning the classifier. Research mail is
    # stored in its own lane regardless of score — it never mixes with
    # job threads.
    borderline = (
        parsed.direction == "inbound"
        and 0 < score < JOB_SCORE_THRESHOLD
        and classify_sender(parsed.sender) == MailSource.OTHER
        and kind != "research"
    )

    thread = session.exec(
        select(Thread).where(Thread.provider_thread_id == provider_thread_id)
    ).first()

    # The score gate only applies to NEW threads — an already-stored thread
    # stays updatable even when its latest message scores low (short replies,
    # stage-change notices), and linked threads still get stage signals.
    if (
        thread is None
        and score < JOB_SCORE_THRESHOLD
        and not borderline
        and kind != "research"
    ):
        stats.skipped_unrelated += 1
        return

    if thread is None:
        thread = Thread(
            source=classify_sender(parsed.sender),
            subject=parsed.subject or "(no subject)",
            counterpart=parsed.sender,
            provider_thread_id=provider_thread_id,
            snippet=parsed.snippet or None,
            last_message_at=parsed.sent_at,
            match_score=score,
            needs_review=borderline,
            mail_kind=kind,
            risk_flags=flags or None,
        )
        session.add(thread)
        session.flush()
        stats.threads_new += 1
        if borderline:
            stats.queued_for_review += 1
    else:
        thread.subject = parsed.subject or thread.subject
        thread.counterpart = parsed.sender or thread.counterpart
        thread.snippet = parsed.snippet or thread.snippet
        if parsed.sent_at > thread.last_message_at:
            thread.last_message_at = parsed.sent_at
        thread.match_score = score
        thread.mail_kind = kind
        thread.risk_flags = flags or None
        # Promote borderline threads that now score clean; never resurface
        # threads the user already labeled.
        if borderline and thread.review_verdict is None and not thread.needs_review:
            thread.needs_review = True
            stats.queued_for_review += 1
        elif score >= JOB_SCORE_THRESHOLD or kind == "research":
            thread.needs_review = False
        stats.threads_updated += 1

    _upsert_messages(session, thread.id, thread_data.get("messages", []), own_email, stats)

    if thread.application_id is None:
        # Tracked staffing agencies stay on their staffing entry rather than
        # auto-creating regular DIRECT job applications on confirmation mail.
        staffing_org = match_staffing_org(parsed.sender, staffing_orgs)
        app = (
            None
            if staffing_org is not None
            else ensure_application(session, parsed, applications, tracked_orgs)
        )
        if app is not None:
            thread.application_id = app.id
            stats.linked += 1
        else:
            linked_id = suggest_application(
                parsed.sender, parsed.subject, parsed.snippet or "", applications
            )
            if linked_id is not None:
                thread.application_id = linked_id
                stats.linked += 1
            elif staffing_org is not None:
                thread.application_id = _ensure_staffing_application(
                    session, staffing_org
                )
                stats.linked += 1

    # Stage signals ("we are not moving forward", interview invites) apply
    # to any inbound mail on a linked thread — not just confirmations.
    if parsed.direction == "inbound" and thread.application_id is not None:
        linked_app = next(
            (a for a in applications if a.id == thread.application_id),
            None,
        )
        if linked_app is not None:
            apply_stage_signal(linked_app, message_text(parsed))


def _upsert_messages(
    session: Session,
    thread_id: int,
    raw_messages: list[dict],
    own_email: str | None,
    stats: SyncStats,
) -> None:
    existing = {
        m.external_id
        for m in session.exec(select(Message).where(Message.thread_id == thread_id)).all()
        if m.external_id
    }
    for raw in raw_messages:
        msg_id = raw.get("id")
        if not msg_id or msg_id in existing:
            continue
        parsed = parse_message(raw, own_email)
        session.add(
            Message(
                thread_id=thread_id,
                external_id=msg_id,
                direction=(
                    MessageDirection.OUTBOUND
                    if parsed.direction == "outbound"
                    else MessageDirection.INBOUND
                ),
                sender=parsed.sender,
                body_text=parsed.body_text or None,
                sent_at=parsed.sent_at,
            )
        )
        existing.add(msg_id)
        stats.messages_new += 1


def _ensure_staffing_application(session: Session, org: TrackedOrg) -> int:
    """Get-or-create the kind=staffing Application representing this
    agency relationship; returns its id for thread linking."""
    existing = session.exec(
        select(Application).where(
            Application.company == org.name,
            Application.kind == ApplicationKind.STAFFING,
        )
    ).first()
    if existing is not None:
        return existing.id
    app = Application(
        company=org.name,
        role="Staffing",
        source=JobSource.DIRECT,
        kind=ApplicationKind.STAFFING,
        # Inbound agency mail means the relationship is already engaged.
        stage=ApplicationStage.ACTIVE,
    )
    session.add(app)
    session.flush()
    return app.id


def _save_cursor(session: Session, history_id: str | None) -> None:
    if not history_id:
        return
    state = session.get(SyncState, GMAIL_SOURCE)
    if state is None:
        state = SyncState(source=GMAIL_SOURCE)
        session.add(state)
    state.cursor = history_id
    state.updated_at = utcnow()


def run_sync(
    session: Session,
    client: GmailClient | None = None,
    backfill: bool = False,
    only_domains: Container[str] | None = None,
) -> SyncStats:
    """Sync Gmail → DB. `client` is injectable for tests.

    `backfill=True` forces the query path (skipping the history cursor) and
    drops thread ids we already store, so it only fetches mail ingested
    before a domain became watched. `only_domains` limits the per-domain
    queries — used to backfill a single newly tracked org.
    """
    stats = SyncStats()
    own_email = tokens.account_email()

    owns_client = client is None
    if owns_client:
        client = GmailClient(tokens.get_access_token())
    try:
        state = session.get(SyncState, GMAIL_SOURCE)
        tracked_orgs = list(session.exec(select(TrackedOrg)).all())
        watched_domains = {
            d for o in tracked_orgs for d in org_sender_domains(o)
        }
        staffing_orgs = [o for o in tracked_orgs if o.is_staffing]
        blocked = session.exec(select(BlockedSender)).all()
        blocked_domains = {b.pattern for b in blocked if b.kind == "domain"}
        blocked_emails = {b.pattern for b in blocked if b.kind == "email"}
        thread_ids, _ = _collect_thread_ids(
            client, state, stats, watched_domains,
            backfill=backfill, only_domains=only_domains,
        )
        if backfill:
            known = set(
                session.exec(
                    select(Thread.provider_thread_id).where(
                        Thread.provider_thread_id.is_not(None)
                    )
                ).all()
            )
            thread_ids = [t for t in thread_ids if t not in known]
            stats.backfilled_candidates = len(thread_ids)

        applications = list(session.exec(select(Application)).all())

        for i, tid in enumerate(thread_ids):
            try:
                thread_data = client.get_thread(tid)
            except GmailAPIError as exc:
                stats.errors.append(f"thread {tid}: {exc}")
                continue
            _upsert_thread(
                session, thread_data, applications, own_email, watched_domains,
                blocked_domains, blocked_emails, staffing_orgs, tracked_orgs,
                stats,
            )
            # Commit in batches so a mid-sync failure doesn't roll back hours
            # of ingested threads (dedup makes re-processing cheap).
            if (i + 1) % 25 == 0:
                session.commit()

        profile = client.get_profile()
        _save_cursor(session, profile.get("historyId"))
        session.commit()
        log.info("gmail sync complete: %s", stats.as_dict())
        return stats
    finally:
        if owns_client:
            client.close()
