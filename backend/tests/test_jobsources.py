"""Job-source adapter + poller tests with a fake HTTP client — no network."""

from sqlmodel import Session, select

from app.models import JobListing, TrackedOrg
from app.services.jobsources import poller
from app.services.jobsources.ashby import ADAPTER as ASHBY
from app.services.jobsources.greenhouse import ADAPTER as GREENHOUSE
from app.services.jobsources.lever import ADAPTER as LEVER
from app.services.jobsources.registry import detect_adapter
from app.services.jobsources.smartrecruiters import ADAPTER as SMARTRECRUITERS
from app.services.jobsources.workday import ADAPTER as WORKDAY


class _FakeResponse:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        return None

    def json(self):
        return self._data


class FakeClient:
    """Routes keyed by (method, url); params ignored — tests use single pages."""

    def __init__(self, routes: dict[tuple[str, str], object]):
        self.routes = routes
        self.calls: list[tuple[str, str]] = []

    def get(self, url, params=None, **kwargs):
        self.calls.append(("GET", url))
        return _FakeResponse(self.routes[("GET", url)])

    def post(self, url, json=None, **kwargs):
        self.calls.append(("POST", url))
        return _FakeResponse(self.routes[("POST", url)])


class TestDetectAdapter:
    def test_known_platforms(self) -> None:
        assert detect_adapter("https://acme.wd5.myworkdayjobs.com/en-US/Careers") is WORKDAY
        assert detect_adapter("https://boards.greenhouse.io/acme") is GREENHOUSE
        assert detect_adapter("https://jobs.lever.co/acme") is LEVER
        assert detect_adapter("https://jobs.ashbyhq.com/acme") is ASHBY
        assert detect_adapter("https://jobs.smartrecruiters.com/acme") is SMARTRECRUITERS

    def test_unknown_and_non_http(self) -> None:
        assert detect_adapter("https://acme.com/careers") is None
        assert detect_adapter("not a url") is None
        assert detect_adapter("ftp://x.com") is None


class TestWorkdayAdapter:
    def test_fetch_normalizes_postings(self) -> None:
        client = FakeClient(
            {
                (
                    "POST",
                    "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/jobs",
                ): {
                    "jobPostings": [
                        {
                            "title": "Software Engineer",
                            "externalPath": "/job/Dallas-EEUU/Software-Engineer_R123",
                            "locationsText": "Dallas, TX",
                        }
                    ]
                }
            }
        )
        postings = WORKDAY.fetch(
            "https://acme.wd5.myworkdayjobs.com/en-US/Careers", client=client
        )
        assert len(postings) == 1
        p = postings[0]
        assert p.title == "Software Engineer"
        assert p.location == "Dallas, TX"
        assert p.url.endswith("/job/Dallas-EEUU/Software-Engineer_R123")


class TestGreenhouseAdapter:
    def test_fetch(self) -> None:
        client = FakeClient(
            {
                (
                    "GET",
                    "https://boards-api.greenhouse.io/v1/boards/acme/jobs",
                ): {
                    "jobs": [
                        {
                            "id": 42,
                            "title": "PM",
                            "absolute_url": "https://boards.greenhouse.io/acme/jobs/42",
                            "location": {"name": "Remote"},
                        }
                    ]
                }
            }
        )
        postings = GREENHOUSE.fetch("https://boards.greenhouse.io/acme", client=client)
        assert postings[0].external_id == "42"
        assert postings[0].location == "Remote"


class TestLeverAdapter:
    def test_fetch(self) -> None:
        client = FakeClient(
            {
                ("GET", "https://api.lever.co/v0/postings/acme"): [
                    {
                        "id": "abc",
                        "text": "Designer",
                        "hostedUrl": "https://jobs.lever.co/acme/abc",
                        "categories": {"location": "NYC"},
                        "createdAt": 1730000000000,
                    }
                ]
            }
        )
        postings = LEVER.fetch("https://jobs.lever.co/acme", client=client)
        assert postings[0].title == "Designer"
        assert postings[0].location == "NYC"
        assert postings[0].posted_at is not None


class TestAshbyAndSmartRecruiters:
    def test_ashby(self) -> None:
        client = FakeClient(
            {
                ("GET", "https://api.ashbyhq.com/posting-api/job-board/acme"): {
                    "jobs": [
                        {
                            "id": "j1",
                            "title": "Analyst",
                            "jobUrl": "https://jobs.ashbyhq.com/acme/j1",
                            "locationName": "Austin",
                            "isListed": True,
                        },
                        {"id": "j2", "title": "Hidden", "isListed": False},
                    ]
                }
            }
        )
        postings = ASHBY.fetch("https://jobs.ashbyhq.com/acme", client=client)
        assert [p.title for p in postings] == ["Analyst"]

    def test_smartrecruiters(self) -> None:
        client = FakeClient(
            {
                (
                    "GET",
                    "https://api.smartrecruiters.com/v1/companies/acme/postings",
                ): {
                    "content": [
                        {
                            "id": "sr1",
                            "name": "Nurse",
                            "location": {"city": "Dallas", "country": "US"},
                        }
                    ],
                    "totalFound": 1,
                }
            }
        )
        postings = SMARTRECRUITERS.fetch(
            "https://jobs.smartrecruiters.com/acme", client=client
        )
        assert postings[0].title == "Nurse"
        assert postings[0].location == "Dallas, US"


class TestPoller:
    def test_upsert_dedupes_and_preserves_status(self, session: Session) -> None:
        from app.services.jobsources.base import JobPosting

        org = TrackedOrg(name="Acme", domain="acme.com", careers_url="https://x")
        session.add(org)
        session.commit()

        posting = JobPosting(
            external_id="e1", title="Eng", url="https://x/jobs/1", location="Dallas"
        )
        assert poller.upsert_listing(session, org, "workday", posting) is True
        session.commit()
        assert poller.upsert_listing(session, org, "workday", posting) is False
        session.commit()

        rows = session.exec(select(JobListing)).all()
        assert len(rows) == 1
        assert rows[0].company == "Acme"
        assert rows[0].tracked_org_id == org.id

    def test_poll_org_uses_detected_adapter(self, session: Session, monkeypatch) -> None:
        from app.services.jobsources.base import JobPosting

        org = TrackedOrg(
            name="Acme",
            domain="acme.com",
            careers_url="https://acme.wd5.myworkdayjobs.com/en-US/Careers",
        )
        session.add(org)
        session.commit()

        class FakeAdapter:
            name = "workday"

            def fetch(self, url, client=None):
                return [
                    JobPosting(
                        external_id="e9",
                        title="SWE",
                        url="https://acme.wd5.myworkdayjobs.com/job/1",
                    )
                ]

        monkeypatch.setattr(poller, "detect_adapter", lambda url: FakeAdapter())
        stats = poller.poll_org(session, org)
        assert stats.fetched == 1 and stats.new == 1
        row = session.exec(select(JobListing)).one()
        assert row.title == "SWE"
