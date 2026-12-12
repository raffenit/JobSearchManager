"""Careers-URL discovery tests — fake HTTP, no network."""

from app.services.jobsources.discover import _canonicalize, discover_careers_url


class _Resp:
    def __init__(self, url: str, text: str = "", status: int = 200, ctype: str = "text/html"):
        self.url = url
        self.text = text
        self.status_code = status
        self.headers = {"content-type": ctype}


class _Client:
    """Routes seed URL -> _Resp; unmatched seeds 404."""

    def __init__(self, routes: dict[str, _Resp]):
        self.routes = routes

    def get(self, url, **kwargs):
        return self.routes.get(url, _Resp(url, status=404))

    def close(self):
        pass


class TestCanonicalize:
    def test_supported_platforms(self) -> None:
        cases = {
            "https://acme.wd5.myworkdayjobs.com/en-US/Careers": (
                "https://acme.wd5.myworkdayjobs.com/en-US/Careers",
                "workday",
            ),
            "https://boards.greenhouse.io/acme/jobs/1": (
                "https://boards.greenhouse.io/acme",
                "greenhouse",
            ),
            "https://jobs.lever.co/acme/abc": ("https://jobs.lever.co/acme", "lever"),
            "https://jobs.ashbyhq.com/acme/j1": ("https://jobs.ashbyhq.com/acme", "ashby"),
            "https://jobs.smartrecruiters.com/acme/1": (
                "https://jobs.smartrecruiters.com/acme",
                "smartrecruiters",
            ),
            "https://myjobs.adp.com/ecsfederal/cx/job-details?reqId=1": (
                "https://myjobs.adp.com/ecsfederal/cx/job-listing",
                "adp",
            ),
            "https://ats.rippling.com/acme/jobs/u1": (
                "https://ats.rippling.com/acme",
                "rippling",
            ),
        }
        for raw, expected in cases.items():
            assert _canonicalize(raw) == expected, raw

    def test_unsupported_platforms(self) -> None:
        assert _canonicalize("https://acme.taleo.net/careersection/x")[1] == "taleo"
        assert _canonicalize("https://acme.icims.com/jobs")[1] == "icims"

    def test_non_ats_urls_ignored(self) -> None:
        assert _canonicalize("https://acme.com/about") is None
        assert _canonicalize("https://linkedin.com/company/acme") is None


class TestDiscover:
    def test_finds_greenhouse_link_on_careers_page(self) -> None:
        client = _Client(
            {
                "https://acme.com/": _Resp("https://acme.com/", "<html>home</html>"),
                "https://acme.com/careers": _Resp(
                    "https://acme.com/careers",
                    '<a href="https://boards.greenhouse.io/acme">Jobs</a>',
                ),
            }
        )
        result = discover_careers_url("acme.com", client=client)
        assert result.careers_url == "https://boards.greenhouse.io/acme"
        assert result.adapter == "greenhouse"

    def test_finds_rippling_board_id(self) -> None:
        client = _Client(
            {
                "https://acme.com/": _Resp("https://acme.com/", "<html>home</html>"),
                "https://acme.com/careers": _Resp(
                    "https://acme.com/careers",
                    '<div data-job-board-id="acme-inc"></div>',
                ),
            }
        )
        result = discover_careers_url("acme.com", client=client)
        assert result.careers_url == "https://ats.rippling.com/acme-inc"
        assert result.adapter == "rippling"

    def test_redirect_onto_ats_counts(self) -> None:
        client = _Client(
            {
                "https://acme.com/": _Resp("https://acme.com/", "<html>home</html>"),
                "https://acme.com/careers": _Resp(
                    "https://acme.wd5.myworkdayjobs.com/en-US/Acme", "<html></html>"
                ),
            }
        )
        result = discover_careers_url("acme.com", client=client)
        assert result.careers_url == "https://acme.wd5.myworkdayjobs.com/en-US/Acme"
        assert result.adapter == "workday"

    def test_unsupported_platform_reported_without_url(self) -> None:
        client = _Client(
            {
                "https://acme.com/": _Resp("https://acme.com/", "<html>home</html>"),
                "https://acme.com/careers": _Resp(
                    "https://acme.com/careers",
                    '<a href="https://acme.taleo.net/careersection/x">Jobs</a>',
                ),
            }
        )
        result = discover_careers_url("acme.com", client=client)
        assert result.careers_url is None
        assert result.platform == "taleo"
        assert result.adapter is None

    def test_nothing_found(self) -> None:
        client = _Client({})
        result = discover_careers_url("acme.com", client=client)
        assert result.careers_url is None
        assert result.platform is None

    def test_blocks_private_redirect_target(self) -> None:
        client = _Client(
            {
                "https://acme.com/": _Resp("https://acme.com/", "<html>home</html>"),
                "https://acme.com/careers": _Resp(
                    "http://169.254.169.254/latest/meta-data", "<html></html>"
                ),
            }
        )
        result = discover_careers_url("acme.com", client=client)
        assert result.careers_url is None

    def test_blocks_ip_literal_domain(self) -> None:
        result = discover_careers_url("192.168.1.1", client=_Client({}))
        assert result.careers_url is None
