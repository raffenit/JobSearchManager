"""Ashby job boards — `jobs.ashbyhq.com/{org}`."""

from datetime import datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from app.services.jobsources.base import JobPosting, get_json, make_client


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
                )
            )
        return postings


def _parse_dt(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


ADAPTER = AshbyAdapter()
