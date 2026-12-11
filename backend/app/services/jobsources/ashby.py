"""Ashby job boards — `jobs.ashbyhq.com/{org}`."""

from datetime import datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from app.services.jobsources.base import JobPosting, get_json, make_client
from app.services.jobsources.htmltext import html_to_text


class AshbyAdapter:
    name = "ashby"

    def match(self, url: str) -> bool:
        return urlparse(url).netloc.lower() == "jobs.ashbyhq.com"

    @staticmethod
    def _org(url: str) -> str:
        segments = [s for s in urlparse(url).path.split("/") if s]
        return segments[0] if segments else ""

    def fetch(self, careers_url: str, client: httpx.Client | None = None) -> list[JobPosting]:
        org = self._org(careers_url)
        endpoint = f"https://api.ashbyhq.com/posting-api/job-board/{org}"
        owns = client is None
        client = client or make_client()
        try:
            data = get_json(client, endpoint)
        finally:
            if owns:
                client.close()
        postings = []
        for job in data.get("jobs", []):
            if job.get("isListed") is False:
                continue
            job_id = job.get("id")
            url = job.get("jobUrl") or (
                f"https://jobs.ashbyhq.com/{org}/{job_id}" if job_id else None
            )
            if not url:
                continue
            postings.append(
                JobPosting(
                    external_id=str(job_id or url),
                    title=job.get("title", "(untitled)"),
                    url=url,
                    location=job.get("locationName") or job.get("location"),
                    posted_at=_parse_dt(job.get("publishedAt")),
                    description=_job_text(job),
                )
            )
        return postings


def _job_text(job: dict[str, Any]) -> str | None:
    """Ashby list payloads carry descriptionPlain / descriptionHtml."""
    plain = job.get("descriptionPlain")
    if isinstance(plain, str) and plain.strip():
        return plain.strip()
    return html_to_text(job.get("descriptionHtml")) or None


def _parse_dt(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


ADAPTER = AshbyAdapter()
