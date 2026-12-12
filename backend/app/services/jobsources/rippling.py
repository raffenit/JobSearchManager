"""Rippling ATS career boards — `ats.rippling.com/{slug}`.

Public JSON API, no auth:
`api.rippling.com/platform/api/ats/v1/board/{slug}/jobs[/{uuid}]`.
"""

from datetime import datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from app.services.jobsources.base import (
    MAX_PAGES,
    JobPosting,
    get_json,
    make_client,
)
from app.services.jobsources.htmltext import html_to_text

_PAGE_SIZE = 100
_API = "https://api.rippling.com/platform/api/ats/v1/board/{slug}"


class RipplingAdapter:
    name = "rippling"

    def match(self, url: str) -> bool:
        host = urlparse(url).netloc.lower()
        return host == "ats.rippling.com"

    @staticmethod
    def _slug(url: str) -> str:
        segments = [s for s in urlparse(url).path.split("/") if s]
        return segments[0] if segments else ""

    def fetch(self, careers_url: str, client: httpx.Client | None = None) -> list[JobPosting]:
        slug = self._slug(careers_url)
        endpoint = f"{_API.format(slug=slug)}/jobs"
        owns = client is None
        client = client or make_client()
        try:
            data = get_json(client, endpoint)
            if not isinstance(data, list):
                return []
            return [
                p
                for p in (self._to_posting(job) for job in data[: MAX_PAGES * _PAGE_SIZE])
                if p
            ]
        finally:
            if owns:
                client.close()

    def describe(
        self,
        careers_url: str,
        posting: JobPosting,
        client: httpx.Client | None = None,
    ) -> str | None:
        """Full posting body — `description.company` + `description.role`."""
        slug = self._slug(careers_url)
        endpoint = f"{_API.format(slug=slug)}/jobs/{posting.external_id}"
        owns = client is None
        client = client or make_client()
        try:
            data = get_json(client, endpoint)
        finally:
            if owns:
                client.close()
        desc = data.get("description") or {}
        parts = [
            html_to_text(desc.get("company")),
            html_to_text(desc.get("role")),
        ]
        text = "\n\n".join(p for p in parts if p)
        return text or None

    @staticmethod
    def _to_posting(job: dict[str, Any]) -> JobPosting | None:
        job_id = job.get("uuid") or job.get("id")
        if not job_id:
            return None
        location = _location(job)
        return JobPosting(
            external_id=str(job_id),
            title=job.get("name") or "(untitled)",
            url=job.get("url")
            or f"https://ats.rippling.com/jobs/{job_id}",
            location=location,
            posted_at=_parse_dt(job.get("createdOn")),
        )


def _location(job: dict[str, Any]) -> str | None:
    wl = job.get("workLocation")
    if isinstance(wl, dict):
        return wl.get("label") or wl.get("name")
    if isinstance(wl, str):
        return wl
    locs = job.get("workLocations")
    if isinstance(locs, list) and locs:
        first = locs[0]
        return first if isinstance(first, str) else first.get("label")
    return None


def _parse_dt(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


ADAPTER = RipplingAdapter()
