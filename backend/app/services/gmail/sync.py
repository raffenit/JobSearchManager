"""Gmail → SQLite sync orchestrator.

Incremental via history.list cursor (SyncState.source="gmail"); falls back to a
bounded bootstrap query on first run or when the cursor expires. Only
job-related threads are stored — personal mail never enters the inbox tables.
"""

import logging
from dataclasses import dataclass, field

from sqlmodel import Session, select

from app.models import (
    Application,
    Message,
    MessageDirection,
    SyncState,
    Thread,
    utcnow,
)
from app.services.gmail import tokens
from app.services.gmail.client import (
    GmailAPIError,
    GmailClient,
    HistoryExpiredError,
    parse_message,
)
from app.services.gmail.linking import suggest_application
from app.services.gmail.rules import classify_sender, is_job_related

log = logging.getLogger(__name__)

GMAIL_SOURCE = "gmail"

# Bounded first-run / cursor-expiry query: recent mail that looks job-related.
BOOTSTRAP_QUERY = (
    "newer_than:180d {subject:application subject:interview subject:offer "
    "from:indeed.com from:linkedin.com}"
)


@dataclass
class SyncStats:
    threads_new: int = 0
    threads_updated: int = 0
    messages_new: int = 0
    skipped_unrelated: int = 0
    linked: int = 0
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "threads_new": self.threads_new,
            "threads_updated": self.threads_updated,
            "messages_new": self.messages_new,
            "skipped_unrelated": self.skipped_unrelated,
            "linked": self.linked,
            "errors": self.errors,
        }


def _latest_message(thread_data: dict) -> dict | None:
    messages = thread_data.get("messages", [])
    if not messages:
        return None
    return max(messages, key=lambda m: int(m.get("internalDate", 0)))


def _collect_message_ids(client: GmailClient, state: SyncState | None) -> tuple[list[str], bool]:
    """Return (message_ids, used_history). Caller maps ids → thread ids."""
    if state and state.cursor:
        try:
            return client.list_history_added(state.cursor), True
        except HistoryExpiredError:
            log.warning("gmail sync: history cursor expired, falling back to bootstrap query")
    message_ids = client.list_message_ids(BOOTSTRAP_QUERY)
    return message_ids, False


def _upsert_thread(
    session: Session,
    thread_data: dict,
    applications: list[Application],
    own_email: str | None,
    stats: SyncStats,
) -> None:
    provider_thread_id = thread_data.get("id", "")
    if not provider_thread_id:
        return

    latest = _latest_message(thread_data)
    if latest is None:
        return
    parsed = parse_message(latest, own_email)

    if not is_job_related(parsed.sender, parsed.subject, parsed.snippet):
        stats.skipped_unrelated += 1
        return

    thread = session.exec(
        select(Thread).where(Thread.provider_thread_id == provider_thread_id)
    ).first()

    if thread is None:
        thread = Thread(
            source=classify_sender(parsed.sender),
            subject=parsed.subject or "(no subject)",
            counterpart=parsed.sender,
            provider_thread_id=provider_thread_id,
            snippet=parsed.snippet or None,
            last_message_at=parsed.sent_at,
        )
        session.add(thread)
        session.flush()
        stats.threads_new += 1
    else:
        thread.subject = parsed.subject or thread.subject
        thread.counterpart = parsed.sender or thread.counterpart
        thread.snippet = parsed.snippet or thread.snippet
        if parsed.sent_at > thread.last_message_at:
            thread.last_message_at = parsed.sent_at
        stats.threads_updated += 1

    _upsert_messages(session, thread.id, thread_data.get("messages", []), own_email, stats)

    if thread.application_id is None:
        linked_id = suggest_application(
            parsed.sender, parsed.subject, parsed.snippet or "", applications
        )
        if linked_id is not None:
            thread.application_id = linked_id
            stats.linked += 1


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


def _save_cursor(session: Session, history_id: str | None) -> None:
    if not history_id:
        return
    state = session.get(SyncState, GMAIL_SOURCE)
    if state is None:
        state = SyncState(source=GMAIL_SOURCE)
        session.add(state)
    state.cursor = history_id
    state.updated_at = utcnow()


def run_sync(session: Session, client: GmailClient | None = None) -> SyncStats:
    """Sync Gmail → DB. `client` is injectable for tests."""
    stats = SyncStats()
    own_email = tokens.account_email()

    owns_client = client is None
    if owns_client:
        client = GmailClient(tokens.get_access_token())
    try:
        state = session.get(SyncState, GMAIL_SOURCE)
        message_ids, _ = _collect_message_ids(client, state)

        # history.list / messages.list return message ids; resolve each unique
        # thread once via get_message → threadId → get_thread.
        applications = list(session.exec(select(Application)).all())

        seen_threads: set[str] = set()
        for msg_id in message_ids:
            try:
                msg = client.get_message(msg_id)
            except GmailAPIError as exc:
                stats.errors.append(f"message {msg_id}: {exc}")
                continue
            tid = msg.get("threadId")
            if not tid or tid in seen_threads:
                continue
            seen_threads.add(tid)
            try:
                thread_data = client.get_thread(tid)
            except GmailAPIError as exc:
                stats.errors.append(f"thread {tid}: {exc}")
                continue
            _upsert_thread(session, thread_data, applications, own_email, stats)

        profile = client.get_profile()
        _save_cursor(session, profile.get("historyId"))
        session.commit()
        log.info("gmail sync complete: %s", stats.as_dict())
        return stats
    finally:
        if owns_client:
            client.close()
