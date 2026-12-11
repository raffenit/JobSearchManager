"""Sync tests with a fake Gmail client — no network."""

import base64
from datetime import datetime, timezone

from sqlmodel import Session, select

from app.models import Application, MailSource, Message, SyncState, Thread
from app.services.gmail.sync import run_sync


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def _gmail_message(
    msg_id: str,
    thread_id: str,
    sender: str,
    subject: str,
    body: str = "hello",
    internal_date_ms: int = 1730000000000,
) -> dict:
    return {
        "id": msg_id,
        "threadId": thread_id,
        "snippet": f"{sender}: {subject}",
        "internalDate": str(internal_date_ms),
        "payload": {
            "mimeType": "text/plain",
            "headers": [
                {"name": "From", "value": sender},
                {"name": "Subject", "value": subject},
            ],
            "body": {"data": _b64(body)},
        },
    }


class FakeGmailClient:
    """Implements the surface run_sync uses, without HTTP."""

    def __init__(self, message_ids: list[str], threads: dict[str, dict]):
        self._message_ids = message_ids
        self._threads = threads
        self.closed = False

    def list_message_ids(self, query: str, max_results: int = 100) -> list[str]:
        return self._message_ids

    def list_history_added(self, start_history_id: str) -> list[str]:
        return self._message_ids

    def get_message(self, message_id: str) -> dict:
        for tid, thread in self._threads.items():
            for m in thread["messages"]:
                if m["id"] == message_id:
                    return {"id": message_id, "threadId": tid}
        raise AssertionError(f"unknown message {message_id}")

    def get_thread(self, thread_id: str) -> dict:
        return self._threads[thread_id]

    def get_profile(self) -> dict:
        return {"historyId": "999", "emailAddress": "me@example.com"}

    def close(self) -> None:
        self.closed = True


def _thread(tid: str, *messages: dict) -> dict:
    return {"id": tid, "snippet": messages[-1]["snippet"], "messages": list(messages)}


def test_sync_bootstraps_and_links(session: Session) -> None:
    application = Application(company="Acme Corp", role="Engineer")
    session.add(application)
    session.commit()

    thread = _thread(
        "t1",
        _gmail_message(
            "m1", "t1", "recruiter@acme.com", "Your application to Acme Corp"
        ),
    )
    client = FakeGmailClient(["m1"], {"t1": thread})

    stats = run_sync(session, client=client)

    assert stats.threads_new == 1
    assert stats.messages_new == 1
    assert stats.linked == 1

    stored = session.exec(select(Thread)).one()
    assert stored.provider_thread_id == "t1"
    assert stored.source == MailSource.OTHER  # acme.com is not a known ATS domain
    assert stored.application_id == application.id

    message = session.exec(select(Message)).one()
    assert message.external_id == "m1"
    assert message.direction.value == "inbound"

    state = session.get(SyncState, "gmail")
    assert state is not None and state.cursor == "999"


def test_sync_skips_personal_mail_and_dedupes(session: Session) -> None:
    personal = _thread(
        "t2",
        _gmail_message("m2", "t2", "mom@gmail.com", "dinner friday?", "see you at 7"),
    )
    job = _thread(
        "t3",
        _gmail_message(
            "m3", "t3", "no-reply@acme.greenhouse.io", "Application update", "status"
        ),
    )
    client = FakeGmailClient(["m2", "m3"], {"t2": personal, "t3": job})

    stats = run_sync(session, client=client)

    assert stats.threads_new == 1
    assert stats.skipped_unrelated == 1
    stored = session.exec(select(Thread)).one()
    assert stored.source == MailSource.ATS

    # Re-run with same data → no duplicates.
    client2 = FakeGmailClient(["m2", "m3"], {"t2": personal, "t3": job})
    stats2 = run_sync(session, client=client2)
    assert stats2.threads_new == 0
    assert stats2.messages_new == 0
    assert len(session.exec(select(Thread)).all()) == 1
