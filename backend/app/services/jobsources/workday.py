"""Workday career sites — `*.myworkdayjobs.com`.

The public careers SPA calls a JSON endpoint under `/wday/cxs/{tenant}/{site}/jobs`.
"""

from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import httpx

from app.services.jobsources.base import (
    JobPosting,
    make_client,
    post_json,
)
from app.services.jobsources.htmltext import html_to_text

_PAGE_SIZE = 20


class WorkdayAdapter:
    name = "workday"

    def match(self, url: str) -> bool:
        host = urlparse(url).netloc.lower()
        return host == "myworkdayjobs.com" or host.endswith(".myworkdayjobs.com")

    @staticmethod
    def _tenant_site_locale(url: str) -> tuple[str, str, str]:
        """Return (tenant, site, locale) parsed from a careers URL.

        e.g. https://acme.wd12.myworkdayjobs.com/en-US/CLS →
        ("acme", "CLS", "en-US"); missing locale defaults to "en-US".
        """
        parsed = urlparse(url)
        host_parts = parsed.netloc.split(".")
        tenant = host_parts[0] if host_parts else ""
        segments = [s for s in parsed.path.split("/") if s]
        locale = "en-US"
        # Strip a leading locale segment like "en-US".
        if segments and len(segments[0]) == 5 and segments[0][2] == "-":
            locale = segments.pop(0)
        site = segments[0] if segments else "Careers"
        return tenant, site, locale

    def fetch(self, careers_url: str, client: httpx.Client | None = None) -> list[JobPosting]:
        tenant, site, locale = self._tenant_site_locale(careers_url)
        host = urlparse(careers_url).netloc
        endpoint = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
        owns = client is None
        client = client or make_client()
        try:
            postings: list[JobPosting] = []
            for page in range(10):  # MAX_PAGES
                data = post_json(
                    client,
                    endpoint,
                    {
                        "appliedFacets": {},
                        "limit": _PAGE_SIZE,
                        "offset": page * _PAGE_SIZE,
                        "searchText": "",
                    },
                )
                batch = data.get("jobPostings", [])
                for job in batch:
                    ext = job.get("externalPath") or ""
                    if not ext:
                        continue
                    postings.append(
                        JobPosting(
                            external_id=ext,
                            title=job.get("title", "(untitled)"),
                            url=f"https://{host}/{locale}/{site}{ext}",
                            location=job.get("locationsText") or None,
                        )
                    )
                if len(batch) < _PAGE_SIZE:
                    break
            return postings
        finally:
            if owns:
                client.close()

    def describe(
        self,
        careers_url: str,
        posting: JobPosting,
        client: httpx.Client | None = None,
    ) -> str | None:
        """Full posting body via the per-posting CXS endpoint.

        `posting.external_id` is the externalPath (e.g.
        "/job/Dallas-EEUU/Software-Engineer_R123"); the detail endpoint is
        the same CXS base with that path appended.
        """
        tenant, site, _locale = self._tenant_site_locale(careers_url)
        host = urlparse(careers_url).netloc
        path = posting.external_id if posting.external_id.startswith("/") else f"/{posting.external_id}"
        endpoint = f"https://{host}/wday/cxs/{tenant}/{site}{path}"
        owns = client is None
        client = client or make_client()
        try:
            response = client.get(endpoint)
            response.raise_for_status()
            data = response.json()
        finally:
            if owns:
                client.close()
        info = (data.get("jobPostingInfo") or {})
        return html_to_text(info.get("jobDescription")) or None


ADAPTER = WorkdayAdapter()
