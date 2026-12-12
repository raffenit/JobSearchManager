"""Property-based tests for Gmail job-mail classification, linking, and sync."""

from datetime import datetime, timezone

from hypothesis import given, settings, strategies as st
from sqlmodel import Session, SQLModel, create_engine, select

from app.models import Application, ApplicationKind, MailSource, Thread, TrackedOrg
from app.services.gmail.client import parse_message
from app.services.gmail.rules import JOB_SCORE_THRESHOLD, classify_sender, job_score
from app.services.gmail.sync import run_sync

_CONFIRMATION_SUBJECTS = st.sampled_from([
    "Application Received",
    "Application Confirmation",
    "Application Receipt",
    "Confirmation of Receipt of Your Application",
    "Thank you for your application",
    "Thank you for applying",
    "We received your application for Research Scientist",
    "Your Application has been Received",
])

_EMPLOYER_DOMAINS = st.sampled_from([
    "utdallas.edu",
    "utsouthwestern.edu",
    "acme-bio.com",
    "northstar.org",
    "example-hospital.org",
])

_LOCAL_PARTS = st.sampled_from([
    "noreply",
    "donotreply",
    "no-reply",
    "hr",
    "jobs",
    "careers",
    "talent",
    "notifications",
])

_ATS_DOMAINS = st.sampled_from([
    "greenhouse.io",
    "lever.co",
    "myworkdayjobs.com",
    "myworkday.com",
    "workday.com",
    "ashbyhq.com",
    "smartrecruiters.com",
    "icims.com",
    "jobvite.com",
    "bamboohr.com",
    "workable.com",
    "peopleadmin.com",
    "pageuppeople.com",
    "taleo.net",
    "oraclecloud.com",
    "ultipro.com",
    "dayforce.com",
    "interfolio.com",
    "neogov.com",
    "governmentjobs.com",
    "paylocity.com",
    "paycomonline.net",
    "brassring.com",
    "avature.net",
    "phenompeople.com",
    "eightfold.ai",
    "applytojob.com",
    "clearcompany.com",
    "isolvedhire.com",
])

_COMPANIES = st.sampled_from([
    "University of Texas at Dallas",
    "UT Southwestern",
    "Acme BioLabs",
    "Northstar Medical",
])

_ROLES = st.sampled_from([
    "Research Scientist",
    "Bioinformatics Analyst",
    "Clinical Data Manager",
    "Software Engineer",
    "Lab Operations Coordinator",
    "Product Manager",
])


class _FakeClient:
    def __init__(self, thread_id: str, thread_data: dict) -> None:
        self._thread_id = thread_id
        self._thread_data = thread_data

    def list_thread_ids(self, query: str) -> list[str]:
        return [self._thread_id]

    def get_thread(self, thread_id: str) -> dict:
        return self._thread_data

    def get_profile(self) -> dict:
        return {"historyId": "100"}


def _raw_message(
    msg_id: str,
    thread_id: str,
    sender: str,
    subject: str,
    snippet: str,
    extra_headers: list[dict[str, str]] | None = None,
) -> dict:
    headers = [
        {"name": "From", "value": sender},
        {"name": "Subject", "value": subject},
    ]
    if extra_headers:
        headers.extend(extra_headers)
    return {
        "id": msg_id,
        "threadId": thread_id,
        "internalDate": str(int(datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp() * 1000)),
        "snippet": snippet,
        "payload": {"headers": headers, "mimeType": "text/plain", "body": {}},
    }


class TestGmailRuleProperties:
    @given(
        local=_LOCAL_PARTS,
        domain=_EMPLOYER_DOMAINS,
        subject=_CONFIRMATION_SUBJECTS,
        is_bulk=st.booleans(),
        watched=st.booleans(),
    )
    def test_confirmation_mail_never_silently_dropped(
        self,
        local: str,
        domain: str,
        subject: str,
        is_bulk: bool,
        watched: bool,
    ) -> None:
        watched_domains = {domain} if watched else set()
        score = job_score(
            f"{local}@{domain}",
            subject,
            "Thank you for submitting your application.",
            watched_domains=watched_domains,
            is_bulk=is_bulk,
        )
        assert score >= JOB_SCORE_THRESHOLD

    @given(
        auto_value=st.sampled_from(["auto-generated", "auto-replied", "auto-notified"]),
        domain=_EMPLOYER_DOMAINS,
    )
    def test_auto_submitted_header_is_not_marketing_bulk(
        self, auto_value: str, domain: str
    ) -> None:
        raw = _raw_message(
            "m1",
            "t1",
            f"noreply@{domain}",
            "Application Received",
            "Thank you for applying.",
            extra_headers=[{"name": "Auto-Submitted", "value": auto_value}],
        )
        parsed = parse_message(raw, own_email="me@example.com")
        assert parsed.is_bulk is False

    @given(
        domain=_ATS_DOMAINS,
        sub=st.sampled_from(["", "utdallas.", "acme.wd5.", "jobs."]),
    )
    def test_known_ats_domains_classify_as_ats(self, domain: str, sub: str) -> None:
        assert classify_sender(f"noreply@{sub}{domain}") == MailSource.ATS


class TestGmailMultiApplicationProperties:
    @settings(max_examples=25)
    @given(
        company=_COMPANIES,
        roles=st.lists(_ROLES, min_size=2, max_size=2, unique=True),
    )
    def test_second_role_at_same_company_creates_second_application(
        self, company: str, roles: list[str]
    ) -> None:
        role_1, role_2 = roles
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
        SQLModel.metadata.create_all(engine)

        with Session(engine) as session:
            existing = Application(company=company, role=role_1)
            session.add(existing)
            session.commit()
            existing_id = existing.id

            msg = _raw_message(
                "m2",
                "t2",
                "Careers <noreply@utdallas.edu>",
                f"Application Received for {role_2}",
                f"Thank you for applying for the {role_2} position at {company}.",
            )
            client = _FakeClient("t2", {"id": "t2", "messages": [msg]})
            run_sync(session, client=client)

            apps = list(session.exec(select(Application)).all())
            thread = session.exec(select(Thread)).one()

            assert len(apps) == 2
            assert thread.application_id is not None
            assert thread.application_id != existing_id
            new_app = next(a for a in apps if a.id == thread.application_id)
            assert new_app.role == role_2

    @settings(max_examples=15)
    @given(company=_COMPANIES, role=_ROLES)
    def test_same_role_confirmation_dedupes_to_existing_application(
        self, company: str, role: str
    ) -> None:
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
        SQLModel.metadata.create_all(engine)

        with Session(engine) as session:
            existing = Application(company=company, role=role)
            session.add(existing)
            session.commit()
            existing_id = existing.id

            msg = _raw_message(
                "m2",
                "t2",
                "Careers <noreply@utdallas.edu>",
                f"Application Received for {role}",
                f"Thank you for applying for the {role} position at {company}.",
            )
            client = _FakeClient("t2", {"id": "t2", "messages": [msg]})
            run_sync(session, client=client)

            apps = list(session.exec(select(Application)).all())
            thread = session.exec(select(Thread)).one()

            assert len(apps) == 1
            assert thread.application_id == existing_id

    def test_staffing_confirmation_routes_to_staffing_entry(self) -> None:
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
        SQLModel.metadata.create_all(engine)

        with Session(engine) as session:
            session.add(
                TrackedOrg(
                    name="Kelly Services",
                    domain="kellyservices.com",
                    is_staffing=True,
                )
            )
            session.commit()

            msg = _raw_message(
                "m2",
                "t2",
                "Recruiter <recruiter@kellyservices.com>",
                "Application Received for Lab Technician",
                "Thank you for applying for the Lab Technician position.",
            )
            client = _FakeClient("t2", {"id": "t2", "messages": [msg]})
            run_sync(session, client=client)

            apps = list(session.exec(select(Application)).all())
            thread = session.exec(select(Thread)).one()

            assert len(apps) == 1
            assert apps[0].kind == ApplicationKind.STAFFING
            assert thread.application_id == apps[0].id

    def test_second_role_application_receipt_creates_second_application(self) -> None:
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
        SQLModel.metadata.create_all(engine)

        with Session(engine) as session:
            existing = Application(company="University of Texas at Dallas", role="Research Scientist")
            session.add(existing)
            session.commit()
            existing_id = existing.id

            msg = _raw_message(
                "m2",
                "t2",
                "Careers <noreply@utdallas.edu>",
                "Application Receipt for Bioinformatics Analyst",
                "Position at University of Texas at Dallas.",
            )
            client = _FakeClient("t2", {"id": "t2", "messages": [msg]})
            run_sync(session, client=client)

            apps = list(session.exec(select(Application)).all())
            thread = session.exec(select(Thread)).one()

            assert len(apps) == 2
            assert thread.application_id is not None
            assert thread.application_id != existing_id
            new_app = next(a for a in apps if a.id == thread.application_id)
            assert new_app.role == "Bioinformatics Analyst"

    def test_recruiter_confirmation_reuses_existing_app_by_domain(self) -> None:
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
        SQLModel.metadata.create_all(engine)

        with Session(engine) as session:
            existing = Application(company="Acme Corp", role="Research Scientist")
            session.add(existing)
            session.commit()
            existing_id = existing.id

            msg = _raw_message(
                "m2",
                "t2",
                "Jane Doe <jane@acme.com>",
                "Application Received for Research Scientist",
                "We received your application for Research Scientist.",
            )
            client = _FakeClient("t2", {"id": "t2", "messages": [msg]})
            run_sync(session, client=client)

            apps = list(session.exec(select(Application)).all())
            thread = session.exec(select(Thread)).one()

            assert len(apps) == 1
            assert thread.application_id == existing_id

    def test_shared_ats_domain_does_not_override_display_company(self) -> None:
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
        SQLModel.metadata.create_all(engine)

        with Session(engine) as session:
            workday_app = Application(company="Workday", role="Software Engineer")
            session.add(workday_app)
            session.commit()
            workday_id = workday_app.id

            msg = _raw_message(
                "m2",
                "t2",
                "Alcon Workday <alcon@workday.com>",
                "Application Received for Research Scientist",
                "We received your application for Research Scientist.",
            )
            client = _FakeClient("t2", {"id": "t2", "messages": [msg]})
            run_sync(session, client=client)

            apps = list(session.exec(select(Application)).all())
            thread = session.exec(select(Thread)).one()

            assert len(apps) == 2
            assert thread.application_id != workday_id
            new_app = next(a for a in apps if a.id == thread.application_id)
            assert new_app.company == "Alcon"
