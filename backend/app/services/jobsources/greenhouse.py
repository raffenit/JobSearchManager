"""Greenhouse job boards — `boards.greenhouse.io/{token}`,
`job-boards.greenhouse.io/{token}`, `boards.eu.greenhouse.io/{token}`."""

from datetime import datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from app.services.jobsources.base import JobPosting, get_json, make_client
from app.services.jobsources.htmltext import html_to_text

_PAGE_SIZE = 100


class GreenhouseAdapter:
    name = "greenhouse"

    def match(self, url: str) -> bool:
        host = urlparse(url).netloc.lower()
        return host in {
            "boards.greenhouse.io",
            "job-boards.greenhouse.io",
            "boards.eu.greenhouse.io",
        }

    @staticmethod
    def _token(url: str) -> str:
        segments = [s for s in urlparse(url).path.split("/") if s]
        return segments[0] if segments else ""

    def fetch(self, careers_url: str, client: httpx.Client | None = None) -> list[JobPosting]:
        token = self._token(careers_url)
        endpoint = f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs"
        owns = client is None
        client = client or make_client()
        try:
            postings: list[JobPosting] = []
            for page in range(10):
                data = get_json(
                    client, endpoint, params={"content": "false", "per_page": _PAGE_SIZE, "page": page + 1}
                )
                batch = data.get("jobs", [])
                postings.extend(self._to_posting(job) for job in batch)
                if len(batch) < _PAGE_SIZE:
                    break
            return [p for p in postings if p is not None]
        finally:
            if owns:
                client.close()

    def describe(
        self,
        careers_url: str,
        posting: JobPosting,
        client: httpx.Client | None = None,
    ) -> str | None:
        """Full posting body via the per-job endpoint (`content` HTML)."""
        token = self._token(careers_url)
        endpoint = (
            f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs/{posting.external_id}"
        )
        owns = client is None
        client = client or make_client()
        try:
            data = get_json(client, endpoint)
        finally:
            if owns:
                client.close()
        return html_to_text(data.get("content")) or None

    @staticmethod
    def _to_posting(job: dict[str, Any]) -> JobPosting | None:
        url = job.get("absolute_url")
        if not url:
            return None
        location = job.get("location") or {}
        return JobPosting(
            external_id=str(job.get("id", url)),
            title=job.get("title", "(untitled)"),
            url=url,
            location=location.get("name") if isinstance(location, dict) else None,
            posted_at=_parse_dt(job.get("updated_at")),
        )


def _parse_dt(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


ADAPTER = GreenhouseAdapter()
