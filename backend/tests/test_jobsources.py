"""Job-source adapter + poller tests with a fake HTTP client — no network."""

import pytest
from sqlmodel import Session, select

from app.models import JobListing, TrackedOrg
from app.services.jobsources import poller
from app.services.jobsources.adp import ADAPTER as ADP
from app.services.jobsources.ashby import ADAPTER as ASHBY
from app.services.jobsources.greenhouse import ADAPTER as GREENHOUSE
from app.services.jobsources.lever import ADAPTER as LEVER
from app.services.jobsources.registry import detect_adapter
from app.services.jobsources.rippling import ADAPTER as RIPPLING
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
        assert (
            detect_adapter("https://myjobs.adp.com/ecsfederal/cx/job-listing") is ADP
        )
        assert detect_adapter("https://ats.rippling.com/acme") is RIPPLING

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
        assert p.url == (
            "https://acme.wd5.myworkdayjobs.com/en-US/Careers"
            "/job/Dallas-EEUU/Software-Engineer_R123"
        )

    def test_fetch_url_without_locale_defaults_en_us(self) -> None:
        client = FakeClient(
            {
                (
                    "POST",
                    "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/jobs",
                ): {
                    "jobPostings": [
                        {
                            "title": "SWE",
                            "externalPath": "/job/X/SWE_R1",
                        }
                    ]
                }
            }
        )
        postings = WORKDAY.fetch(
            "https://acme.wd5.myworkdayjobs.com/Careers", client=client
        )
        assert postings[0].url == (
            "https://acme.wd5.myworkdayjobs.com/en-US/Careers/job/X/SWE_R1"
        )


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


class TestAdpAdapter:
    _CAREER_SITE = (
        "GET",
        "https://myjobs.adp.com/public/staffing/v1/career-site/ecsfederal",
    )
    _SEARCH = (
        "GET",
        "https://my.adp.com/myadp_prefix/mycareer/public/staffing/v1/"
        "job-requisitions/apply-custom-filters",
    )

    def _client(self, jobs: list[dict]) -> FakeClient:
        return FakeClient(
            {
                self._CAREER_SITE: {"myJobsToken": "tok123", "orgoid": "ORG"},
                self._SEARCH: {"count": len(jobs), "jobRequisitions": jobs},
            }
        )

    def test_fetch_normalizes_postings(self) -> None:
        client = self._client(
            [
                {
                    "reqId": "5001",
                    "jobTitle": "Systems Engineer",
                    "publishedJobTitle": "Sr Systems Engineer",
                    "type": "Normal",
                    "workLevelCode": "Full-time",
                    "jobDescription": "<p>Build <b>systems</b>.</p>",
                    "jobQualifications": "<ul><li>5 yrs</li></ul>",
                    "requisitionLocations": [
                        {
                            "primaryIndicator": True,
                            "address": {
                                "cityName": "Fairfax",
                                "countrySubdivisionLevel1": {
                                    "longName": "Virginia"
                                },
                                "country": {"longName": "United States"},
                            },
                        }
                    ],
                }
            ]
        )
        postings = ADP.fetch(
            "https://myjobs.adp.com/ecsfederal/cx/job-listing?rb=CareerSite",
            client=client,
        )
        assert len(postings) == 1
        p = postings[0]
        assert p.external_id == "5001"
        assert p.title == "Sr Systems Engineer"
        assert p.url == (
            "https://myjobs.adp.com/ecsfederal/cx/job-details?reqId=5001"
        )
        assert p.location == "Fairfax, Virginia, United States"
        assert "Build systems." in p.description
        assert "5 yrs" in p.description

    def test_fetch_missing_token_raises(self) -> None:
        client = FakeClient(
            {self._CAREER_SITE: {"orgoid": "ORG"}, self._SEARCH: {"count": 0}}
        )
        with pytest.raises(RuntimeError, match="myJobsToken"):
            ADP.fetch("https://myjobs.adp.com/ecsfederal", client=client)

    @pytest.mark.parametrize(
        ("description", "expected"),
        [
            (
                "<p>Acme seeks an Analyst to work in a hybrid capacity "
                "(1-2 days per week onsite) for the client.</p>",
                "Fairfax, Virginia, United States (Hybrid)",
            ),
            (
                "<p>Acme is seeking a Developer to work in our "
                "Washington, DC office / remote.</p>",
                "Fairfax, Virginia, United States (Remote)",
            ),
            ("<p>Acme seeks a Developer for our Arlington office.</p>",
             "Fairfax, Virginia, United States"),
            # Boilerplate must not flip the badge.
            ("<p>Join a team that values remote and on-site collaboration. "
             "This role is based in our Fairfax office.</p>",
             "Fairfax, Virginia, United States"),
        ],
    )
    def test_work_mode_from_description(
        self, description: str, expected: str
    ) -> None:
        client = self._client(
            [
                {
                    "reqId": "5001",
                    "jobTitle": "Engineer",
                    "jobDescription": description,
                    "requisitionLocations": [
                        {
                            "primaryIndicator": True,
                            "address": {
                                "cityName": "Fairfax",
                                "countrySubdivisionLevel1": {
                                    "longName": "Virginia"
                                },
                                "country": {"longName": "United States"},
                            },
                        }
                    ],
                }
            ]
        )
        postings = ADP.fetch(
            "https://myjobs.adp.com/ecsfederal/cx/job-listing", client=client
        )
        assert postings[0].location == expected

    def test_match_rejects_non_site_paths(self) -> None:
        assert ADP.match("https://myjobs.adp.com/public/staffing/v1/x") is False
        assert ADP.match("https://example.com/ecsfederal/cx/job-listing") is False


class TestRipplingAdapter:
    def test_fetch_normalizes_postings(self) -> None:
        client = FakeClient(
            {
                (
                    "GET",
                    "https://api.rippling.com/platform/api/ats/v1/board/acme/jobs",
                ): [
                    {
                        "uuid": "u1",
                        "name": "AI Engineer",
                        "url": "https://ats.rippling.com/acme/jobs/u1",
                        "workLocation": {"label": "Remote (United States)"},
                        "createdOn": "2026-09-19T10:12:44.161000-07:00",
                    }
                ]
            }
        )
        postings = RIPPLING.fetch("https://ats.rippling.com/acme", client=client)
        assert len(postings) == 1
        p = postings[0]
        assert p.external_id == "u1"
        assert p.title == "AI Engineer"
        assert p.location == "Remote (United States)"
        assert p.posted_at is not None

    def test_describe_joins_company_and_role(self) -> None:
        client = FakeClient(
            {
                (
                    "GET",
                    "https://api.rippling.com/platform/api/ats/v1/board/acme/jobs/u1",
                ): {
                    "description": {
                        "company": "<p>About us</p>",
                        "role": "<p>Do things</p>",
                    }
                }
            }
        )
        from app.services.jobsources.base import JobPosting

        text = RIPPLING.describe(
            "https://ats.rippling.com/acme",
            JobPosting(external_id="u1", title="T", url="https://x"),
            client=client,
        )
        assert "About us" in text and "Do things" in text


class TestPoller:
    def test_upsert_dedupes_and_preserves_status(self, session: Session) -> None:
        from app.services.jobsources.base import JobPosting

        org = TrackedOrg(name="Acme", domain="acme.com", careers_url="https://x")
        session.add(org)
        session.commit()

        posting = JobPosting(
            external_id="e1", title="Eng", url="https://x/jobs/1", location="Dallas"
        )
        listing, created = poller.upsert_listing(session, org, "workday", posting)
        assert created is True
        session.commit()
        listing, created = poller.upsert_listing(session, org, "workday", posting)
        assert created is False
        session.commit()
        assert listing.id is not None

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

    def test_poll_org_describes_new_listings(self, session: Session, monkeypatch) -> None:
        from app.services.jobsources.base import JobPosting

        org = TrackedOrg(
            name="Acme",
            domain="acme.com",
            careers_url="https://boards.greenhouse.io/acme",
        )
        session.add(org)
        session.commit()

        class FakeAdapter:
            name = "greenhouse"

            def fetch(self, url, client=None):
                return [
                    JobPosting(
                        external_id="e1",
                        title="SWE",
                        url="https://boards.greenhouse.io/acme/jobs/e1",
                    )
                ]

            def describe(self, url, posting, client=None):
                return "We need Python and medical device experience."

        monkeypatch.setattr(poller, "detect_adapter", lambda url: FakeAdapter())
        stats = poller.poll_org(session, org)
        assert stats.new == 1
        row = session.exec(select(JobListing)).one()
        assert row.description == "We need Python and medical device experience."

    def test_poll_org_describe_failure_keeps_listing(self, session: Session, monkeypatch) -> None:
        from app.services.jobsources.base import JobPosting

        org = TrackedOrg(
            name="Acme",
            domain="acme.com",
            careers_url="https://boards.greenhouse.io/acme",
        )
        session.add(org)
        session.commit()

        class FakeAdapter:
            name = "greenhouse"

            def fetch(self, url, client=None):
                return [
                    JobPosting(
                        external_id="e1",
                        title="SWE",
                        url="https://boards.greenhouse.io/acme/jobs/e1",
                    )
                ]

            def describe(self, url, posting, client=None):
                raise RuntimeError("boom")

        monkeypatch.setattr(poller, "detect_adapter", lambda url: FakeAdapter())
        stats = poller.poll_org(session, org)
        assert stats.new == 1
        row = session.exec(select(JobListing)).one()
        assert row.description is None


class TestDescribeAdapters:
    def test_greenhouse_describe(self) -> None:
        client = FakeClient(
            {
                (
                    "GET",
                    "https://boards-api.greenhouse.io/v1/boards/acme/jobs/42",
                ): {"content": "<p>Build <b>things</b>.</p><script>x()</script>"}
            }
        )
        from app.services.jobsources.base import JobPosting

        text = GREENHOUSE.describe(
            "https://boards.greenhouse.io/acme",
            JobPosting(external_id="42", title="T", url="https://x"),
            client=client,
        )
        assert text == "Build things."

    def test_lever_describe_includes_lists(self) -> None:
        client = FakeClient(
            {
                ("GET", "https://api.lever.co/v0/postings/acme/abc"): {
                    "description": "<p>Main body</p>",
                    "lists": [{"text": "Requirements", "content": "<ul><li>Python</li></ul>"}],
                }
            }
        )
        from app.services.jobsources.base import JobPosting

        text = LEVER.describe(
            "https://jobs.lever.co/acme",
            JobPosting(external_id="abc", title="T", url="https://x"),
            client=client,
        )
        assert "Main body" in text
        assert "Python" in text

    def test_workday_describe(self) -> None:
        client = FakeClient(
            {
                (
                    "GET",
                    "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/job/Dallas/SWE_R1",
                ): {
                    "jobPostingInfo": {
                        "jobDescription": "<p>Workday body</p>",
                    }
                }
            }
        )
        from app.services.jobsources.base import JobPosting

        text = WORKDAY.describe(
            "https://acme.wd5.myworkdayjobs.com/en-US/Careers",
            JobPosting(
                external_id="/job/Dallas/SWE_R1", title="T", url="https://x"
            ),
            client=client,
        )
        assert text == "Workday body"

    def test_smartrecruiters_describe(self) -> None:
        client = FakeClient(
            {
                (
                    "GET",
                    "https://api.smartrecruiters.com/v1/companies/acme/postings/sr1",
                ): {
                    "jobAd": {
                        "sections": [
                            {"title": "About", "text": "<p>SR body</p>"},
                            {"title": "Reqs", "text": "<p>5 yrs</p>"},
                        ]
                    }
                }
            }
        )
        from app.services.jobsources.base import JobPosting

        text = SMARTRECRUITERS.describe(
            "https://jobs.smartrecruiters.com/acme",
            JobPosting(external_id="sr1", title="T", url="https://x"),
            client=client,
        )
        assert "SR body" in text and "5 yrs" in text


class TestHtmlToText:
    def test_strips_markup_and_scripts(self) -> None:
        from app.services.jobsources.htmltext import html_to_text

        html = "<div><h2>Role</h2><p>Line one<br>line two</p><script>bad()</script></div>"
        text = html_to_text(html)
        assert "Role" in text
        assert "Line one" in text and "line two" in text
        assert "bad()" not in text
        assert "<" not in text

    def test_empty(self) -> None:
        from app.services.jobsources.htmltext import html_to_text

        assert html_to_text(None) == ""
        assert html_to_text("") == ""


class TestDiscoveryKeywordBlacklist:
    def test_poll_org_hard_drops_blacklisted_titles_before_llm(
        self, session: Session, monkeypatch
    ) -> None:
        from app.models import UserProfile
        from app.services.jobsources.base import JobPosting

        session.add(
            UserProfile(
                email="user@example.com",
                role_domains="data scientist, research scientist",
                excluded_keywords="intern, sales",
            )
        )
        org = TrackedOrg(
            name="Acme",
            domain="acme.com",
            careers_url="https://boards.greenhouse.io/acme",
        )
        session.add(org)
        session.commit()

        class FakeAdapter:
            name = "greenhouse"

            def fetch(self, url, client=None):
                return [
                    JobPosting(
                        external_id="1",
                        title="Data Scientist Intern",
                        url="https://boards.greenhouse.io/acme/jobs/1",
                    ),
                    JobPosting(
                        external_id="2",
                        title="Enterprise Sales Representative",
                        url="https://boards.greenhouse.io/acme/jobs/2",
                    ),
                    JobPosting(
                        external_id="3",
                        title="Senior Data Scientist",
                        url="https://boards.greenhouse.io/acme/jobs/3",
                    ),
                ]

        llm_calls: list[list[tuple[str, str]]] = []
        monkeypatch.setattr(poller, "detect_adapter", lambda url: FakeAdapter())
        monkeypatch.setattr(
            poller,
            "llm_role_filter",
            lambda items, domains: (llm_calls.append(items), [True] * len(items))[1],
        )

        stats = poller.poll_org(session, org)
        assert stats.fetched == 3
        assert stats.new == 1
        assert stats.filtered == 2
        assert llm_calls == []
        rows = session.exec(select(JobListing)).all()
        assert [r.title for r in rows] == ["Senior Data Scientist"]

    def test_profile_save_filters_existing_new_listings_only(
        self, session: Session
    ) -> None:
        from app.api.profile import upsert_profile
        from app.models import ListingStatus, ProfileUpdate

        new_intern = JobListing(
            source="greenhouse",
            external_id="a1",
            title="Bioinformatics Intern",
            company="Acme",
            url="https://example.com/1",
            status=ListingStatus.NEW,
        )
        saved_intern = JobListing(
            source="greenhouse",
            external_id="a2",
            title="Research Intern",
            company="Acme",
            url="https://example.com/2",
            status=ListingStatus.SAVED,
        )
        new_keep = JobListing(
            source="greenhouse",
            external_id="a3",
            title="Internal Systems Scientist",
            company="Acme",
            url="https://example.com/3",
            status=ListingStatus.NEW,
        )
        session.add_all([new_intern, saved_intern, new_keep])
        session.commit()

        upsert_profile(
            ProfileUpdate(email="user@example.com", excluded_keywords="intern"),
            session=session,
        )
        session.refresh(new_intern)
        session.refresh(saved_intern)
        session.refresh(new_keep)

        assert new_intern.status == ListingStatus.FILTERED
        assert saved_intern.status == ListingStatus.SAVED
        assert new_keep.status == ListingStatus.NEW
