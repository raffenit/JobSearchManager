"""Sync tests with a fake Gmail client — no network."""

import base64
from datetime import datetime, timezone

from sqlmodel import Session, select

from app.models import (
    Application,
    ApplicationKind,
    ApplicationStage,
    JobSource,
    MailSource,
    Message,
    SyncState,
    Thread,
    TrackedOrg,
)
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

    def __init__(
        self,
        message_ids: list[str],
        threads: dict[str, dict],
        query_thread_ids: dict[str, list[str]] | None = None,
    ):
        self._message_ids = message_ids
        self._threads = threads
        self._query_thread_ids = query_thread_ids
        self.closed = False

    def list_thread_ids(self, query: str, max_results: int = 100) -> list[str]:
        if self._query_thread_ids is not None:
            return self._query_thread_ids.get(query, [])
        return list(self._threads)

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


def test_sync_ingests_tracked_org_mail_without_keywords(session: Session) -> None:
    """A tracked org's mail is ingested even with no job keywords, via the
    per-domain bootstrap query."""
    session.add(TrackedOrg(name="Actalent", domain="actalent.com"))
    session.commit()

    org_thread = _thread(
        "t9",
        _gmail_message(
            "m9", "t9", "Jane Doe <jane.doe@actalent.com>", "Following up",
            "hope your week's going well",
        ),
    )
    # Main bootstrap query returns nothing; only the watched-domain query hits.
    client = FakeGmailClient(
        [],
        {"t9": org_thread},
        query_thread_ids={"from:actalent.com newer_than:180d": ["t9"]},
    )

    stats = run_sync(session, client=client)

    assert stats.threads_new == 1
    stored = session.exec(select(Thread)).one()
    assert stored.provider_thread_id == "t9"
    assert stored.counterpart == "Jane Doe <jane.doe@actalent.com>"


def test_sync_routes_borderline_to_review_and_drops_junk(session: Session) -> None:
    """Score band (0, threshold) from generic senders → needs_review; score 0
    and ATS-digest scores → dropped entirely."""
    borderline = _thread(
        "tb",
        _gmail_message(
            "mb", "tb", "talent@unknown-staffing.io", "Quick follow up",
            "circling back on our conversation",
        ),
    )
    junk = _thread(
        "tj",
        _gmail_message("mj", "tj", "mom@gmail.com", "dinner friday?", "see you at 7"),
    )
    digest = _thread(
        "td",
        _gmail_message(
            "md", "td", "jobs@linkedin.com", "This week on LinkedIn", "top posts"
        ),
    )
    client = FakeGmailClient(
        [],
        {"tb": borderline, "tj": junk, "td": digest},
        query_thread_ids={
            "from:actalent.com newer_than:180d": [],
        },
    )
    # Force the main bootstrap query to return all three thread ids.
    client._query_thread_ids = None

    stats = run_sync(session, client=client)

    assert stats.threads_new == 1
    assert stats.queued_for_review == 1
    assert stats.skipped_unrelated == 2

    stored = session.exec(select(Thread)).one()
    assert stored.provider_thread_id == "tb"
    assert stored.needs_review is True
    assert stored.match_score > 0


def test_sync_skips_low_score_outbound_mail(
    session: Session, monkeypatch
) -> None:
    """Outbound mail from the user is never borderline-review material —
    a low-scoring sent thread is skipped like other unrelated mail."""
    monkeypatch.setattr(
        "app.services.gmail.tokens.account_email", lambda: "me@example.com"
    )
    outbound = _gmail_message(
        "mo", "to", "me@example.com", "Hello", "just saying hi"
    )
    outbound["snippet"] = "me@example.com: following up on your application"
    thread = _thread("to", outbound)
    client = FakeGmailClient([], {"to": thread})

    stats = run_sync(session, client=client)

    assert stats.threads_new == 0
    assert stats.queued_for_review == 0
    assert stats.skipped_unrelated == 1
    assert session.exec(select(Thread)).all() == []


def test_review_verdict_via_api(client) -> None:
    """PATCH review_verdict labels a pending thread and hides it from the
    default inbox; junk verdicts stay hidden, relevant ones reappear."""
    from app.db import engine
    from sqlmodel import Session as _Session

    with _Session(engine) as s:
        pending = Thread(
            source=MailSource.OTHER,
            subject="maybe job?",
            counterpart="talent@unknown.io",
            provider_thread_id="tp",
            needs_review=True,
            match_score=2,
        )
        s.add(pending)
        s.commit()
        pending_id = pending.id

    pending_resp = client.get("/api/threads?review=pending")
    assert pending_resp.status_code == 200
    assert any(t["id"] == pending_id for t in pending_resp.json())
    # Default view hides pending threads.
    default_resp = client.get("/api/threads")
    assert all(t["id"] != pending_id for t in default_resp.json())

    rel = client.patch(
        f"/api/threads/{pending_id}", json={"review_verdict": "relevant"}
    )
    assert rel.status_code == 200
    assert rel.json()["needs_review"] is False
    assert rel.json()["review_verdict"] == "relevant"
    # Relevant verdict → back in the default inbox.
    assert any(t["id"] == pending_id for t in client.get("/api/threads").json())

    junk = client.patch(f"/api/threads/{pending_id}", json={"review_verdict": "junk"})
    assert junk.status_code == 200
    assert all(t["id"] != pending_id for t in client.get("/api/threads").json())


def test_sync_routes_paid_research_to_own_lane(session: Session) -> None:
    """Research-study mail is stored with mail_kind='research' even when its
    score is borderline — it never lands in the job inbox or review queue."""
    research = _thread(
        "tr",
        _gmail_message(
            "mr", "tr", "dhairya.sharma@crossinghurdles.com",
            "Earn $85 | Software Developers: Interview on AI Assistant "
            "Integrations",
            "Share what you shipped in a 30-minute remote interview",
        ),
    )
    outreach = _thread(
        "to",
        _gmail_message(
            "mo", "to", "jane@talent-staffing.co",
            "I came across your profile — contract role",
            "would you be open to a conversation",
        ),
    )
    client = FakeGmailClient([], {"tr": research, "to": outreach})

    stats = run_sync(session, client=client)

    assert stats.threads_new == 2
    assert stats.queued_for_review == 0

    by_pid = {t.provider_thread_id: t for t in session.exec(select(Thread)).all()}
    assert by_pid["tr"].mail_kind == "research"
    assert by_pid["tr"].needs_review is False
    assert by_pid["to"].mail_kind == "outreach"


def test_sync_links_staffing_org_threads_to_staffing_pipeline(
    session: Session,
) -> None:
    """Mail from a staffing-flagged tracked org auto-creates a
    kind=staffing Application and links the thread — even when the sender
    domain differs from the org domain (myKelly → kellyservices.com)."""
    session.add(
        TrackedOrg(
            name="myKelly", domain="mykelly.com",
            domain_aliases="kellyservices.com", is_staffing=True,
        )
    )
    session.commit()

    thread = _thread(
        "ts",
        _gmail_message(
            "ms", "ts",
            '"myKelly.com" <noreply_mykelly@kellyservices.com>',
            "You've successfully submitted your credentials",
            "next steps",
        ),
    )
    # kellyservices.com is an alias → its per-domain bootstrap query hits.
    client = FakeGmailClient(
        [], {"ts": thread},
        query_thread_ids={"from:kellyservices.com newer_than:180d": ["ts"]},
    )

    stats = run_sync(session, client=client)

    assert stats.threads_new == 1
    assert stats.linked == 1
    stored = session.exec(select(Thread)).one()
    app = session.get(Application, stored.application_id)
    assert app is not None
    assert app.kind == ApplicationKind.STAFFING
    assert app.company == "myKelly"

    # Employer orgs never create staffing links.
    session.add(TrackedOrg(name="Acme", domain="acme.com"))
    session.commit()
    other = _thread(
        "te",
        _gmail_message("me", "te", "jane@acme.com", "Following up", "hello"),
    )
    # Second sync uses the history cursor → message-id path.
    client2 = FakeGmailClient(["me"], {"te": other})
    run_sync(session, client=client2)
    employer_thread = session.exec(
        select(Thread).where(Thread.provider_thread_id == "te")
    ).one()
    assert employer_thread.application_id is None


def test_sync_confirmation_email_creates_application(session: Session) -> None:
    """An application-confirmation email with no matching app creates a JOB
    pipeline entry and links the thread — applications started outside the
    tracker still get tracked."""
    thread = _thread(
        "tc",
        _gmail_message(
            "mc", "tc",
            "RADNTX HR <radntx.hr.dept@msg.clrco.com>",
            "Application received",
            "Dear Rachael, Thank you for your interest in the Innovations "
            "Engineer position at Radiology Associates of North Texas and "
            "for taking the time to submit your application. We have "
            "successfully received it.",
        ),
    )
    client = FakeGmailClient(["mc"], {"tc": thread})

    stats = run_sync(session, client=client)

    assert stats.threads_new == 1
    assert stats.linked == 1
    stored = session.exec(select(Thread)).one()
    app = session.get(Application, stored.application_id)
    assert app is not None
    assert app.kind == ApplicationKind.JOB
    assert app.stage.value == "applied"
    assert app.company == "Radiology Associates of North Texas"
    assert app.role == "Innovations Engineer"


def test_sync_confirmation_rejection_sets_stage(session: Session) -> None:
    thread = _thread(
        "tr",
        _gmail_message(
            "mr", "tr", "talent@acme.example", "Update on your application",
            "Thank you for your interest in the Data Scientist position at "
            "Acme Labs. Unfortunately, we will not be moving forward with "
            "your application.",
        ),
    )
    client = FakeGmailClient(["mr"], {"tr": thread})
    run_sync(session, client=client)

    stored = session.exec(select(Thread)).one()
    app = session.get(Application, stored.application_id)
    assert app is not None
    assert app.stage.value == "rejected"
    assert app.company == "Acme Labs"


def test_sync_rejection_updates_existing_application(session: Session) -> None:
    """A rejection notice that arrives after the app exists must move the
    stage — confirmation mail links to the existing app but previously
    never re-evaluated stage."""
    app = Application(
        company="University of Texas Southwestern Medical Center",
        role="Research Scientist, Biomedical Optics, Levi Lab",
        source=JobSource.DIRECT,
        stage=ApplicationStage.APPLIED,
    )
    session.add(app)
    session.add(TrackedOrg(name="UT Southwestern", domain="utsouthwestern.edu"))
    session.commit()

    thread = _thread(
        "ts",
        _gmail_message(
            "ms", "ts",
            "UT Southwestern Talent Acquisition <TalentAcquisition@utsouthwestern.edu>",
            "Research Scientist, Biomedical Optics, Levi Lab",
            "Hello Rachael, Thank you for your interest in the Research "
            "Scientist, Biomedical Optics, Levi Lab position at UT "
            "Southwestern Medical Center and for taking the time to apply. "
            "After careful consideration, we are not moving forward with "
            "your candidacy.",
        ),
    )
    client = FakeGmailClient(["ms"], {"ts": thread})
    run_sync(session, client=client)

    session.refresh(app)
    assert app.stage == ApplicationStage.REJECTED


def test_sync_workday_ats_vendor_domain_creates_application(session: Session) -> None:
    """ATS mail from a shared vendor domain (alcon@myworkday.com) resolves
    the employer from the sender display name, extracts the role from
    'applying for the role of X', and a later rejection thread flips the
    stage to rejected."""
    confirm = _thread(
        "ta",
        _gmail_message(
            "ma", "ta", "Alcon Workday <alcon@myworkday.com>",
            "Application Received for Principal Engineer Device Design",
            "Dear Rachael Hudson, Thank you for applying for the role of "
            "Principal Engineer Device Design - R-2026-48912. We are "
            "currently processing your application and will be in contact "
            "with you in due course.",
        ),
    )
    reject = _thread(
        "tb",
        _gmail_message(
            "mb", "tb", "Alcon Workday <alcon@myworkday.com>",
            "Update on Your Job Application",
            "Dear Rachael, Thank you for your interest in the Principal "
            "Engineer Device Design position. Regrettably, we must inform "
            "you that your application is no longer being considered for "
            "this position.",
        ),
    )
    client = FakeGmailClient(["ma", "mb"], {"ta": confirm, "tb": reject})
    run_sync(session, client=client)

    apps = session.exec(select(Application)).all()
    assert len(apps) == 1
    app = apps[0]
    assert app.company == "Alcon"
    assert app.role == "Principal Engineer Device Design"
    assert app.stage == ApplicationStage.REJECTED
    threads = session.exec(select(Thread)).all()
    assert all(t.application_id == app.id for t in threads)


def test_sync_non_confirmation_does_not_create_application(session: Session) -> None:
    """Job-adjacent mail that isn't a confirmation stays unlinked."""
    thread = _thread(
        "tn",
        _gmail_message(
            "mn", "tn", "recruiter@gmail.com",
            "Software Engineer opportunity",
            "Saw your profile, would love to chat about a role.",
        ),
    )
    client = FakeGmailClient(["mn"], {"tn": thread})
    run_sync(session, client=client)

    stored = session.exec(select(Thread)).one()
    assert stored.application_id is None
    assert session.exec(select(Application)).all() == []


def test_sync_confirmation_dedupes_existing_application(session: Session) -> None:
    """A second confirmation for the same role links the existing app
    instead of creating a duplicate."""
    app = Application(
        company="Radiology Associates of North Texas",
        role="Innovations Engineer",
    )
    session.add(app)
    session.commit()

    thread = _thread(
        "td",
        _gmail_message(
            "md", "td", "hr@radntx.example", "Application received",
            "Thank you for applying for the Innovations Engineer position "
            "at Radiology Associates of North Texas.",
        ),
    )
    client = FakeGmailClient(["md"], {"td": thread})
    stats = run_sync(session, client=client)

    assert stats.linked == 1
    assert len(session.exec(select(Application)).all()) == 1
    stored = session.exec(select(Thread)).one()
    assert stored.application_id == app.id
