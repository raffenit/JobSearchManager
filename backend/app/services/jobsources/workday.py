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

_PAGE_SIZE = 20


class WorkdayAdapter:
    name = "workday"

    def match(self, url: str) -> bool:
        host = urlparse(url).netloc.lower()
        return host == "myworkdayjobs.com" or host.endswith(".myworkdayjobs.com")

    @staticmethod
    def _tenant_and_site(url: str) -> tuple[str, str]:
        parsed = urlparse(url)
        host_parts = parsed.netloc.split(".")
        tenant = host_parts[0] if host_parts else ""
        segments = [s for s in parsed.path.split("/") if s]
        # Strip a leading locale segment like "en-US".
        if segments and len(segments[0]) == 5 and segments[0][2] == "-":
            segments = segments[1:]
        site = segments[0] if segments else "Careers"
        return tenant, site

    def fetch(self, careers_url: str, client: httpx.Client | None = None) -> list[JobPosting]:
        tenant, site = self._tenant_and_site(careers_url)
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
                            url=f"https://{host}{ext}",
                            location=job.get("locationsText") or None,
                        )
                    )
                if len(batch) < _PAGE_SIZE:
                    break
            return postings
        finally:
            if owns:
                client.close()


ADAPTER = WorkdayAdapter()
