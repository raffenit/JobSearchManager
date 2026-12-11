"""Lever career sites — `jobs.lever.co/{company}`."""

from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import httpx

from app.services.jobsources.base import JobPosting, get_json, make_client
from app.services.jobsources.htmltext import html_to_text


class LeverAdapter:
    name = "lever"

    def match(self, url: str) -> bool:
        return urlparse(url).netloc.lower() == "jobs.lever.co"

    @staticmethod
    def _company(url: str) -> str:
        segments = [s for s in urlparse(url).path.split("/") if s]
        return segments[0] if segments else ""

    def fetch(self, careers_url: str, client: httpx.Client | None = None) -> list[JobPosting]:
        company = self._company(careers_url)
        endpoint = f"https://api.lever.co/v0/postings/{company}"
        owns = client is None
        client = client or make_client()
        try:
            data = get_json(client, endpoint, params={"mode": "json"})
        finally:
            if owns:
                client.close()
        if not isinstance(data, list):
            return []
        postings = []
        for job in data:
            url = job.get("hostedUrl") or job.get("applyUrl")
            if not url:
                continue
            categories = job.get("categories") or {}
            created_ms = job.get("createdAt")
            postings.append(
                JobPosting(
                    external_id=str(job.get("id", url)),
                    title=job.get("text", "(untitled)"),
                    url=url,
                    location=categories.get("location"),
                    posted_at=(
                        datetime.fromtimestamp(created_ms / 1000, tz=timezone.utc)
                        if isinstance(created_ms, (int, float))
                        else None
                    ),
                    description=_posting_text(job),
                )
            )
        return postings

    def describe(
        self,
        careers_url: str,
        posting: JobPosting,
        client: httpx.Client | None = None,
    ) -> str | None:
        """Full posting body via the per-posting endpoint."""
        company = self._company(careers_url)
        endpoint = f"https://api.lever.co/v0/postings/{company}/{posting.external_id}"
        owns = client is None
        client = client or make_client()
        try:
            data = get_json(client, endpoint)
        finally:
            if owns:
                client.close()
        if not isinstance(data, dict):
            return None
        return _posting_text(data) or None


def _posting_text(job: dict[str, Any]) -> str | None:
    """Lever embeds `description` + `lists[].content` as HTML in list payloads."""
    parts = [html_to_text(job.get("description"))]
    for section in job.get("lists") or []:
        if isinstance(section, dict):
            parts.append(html_to_text(section.get("content")))
    text = "\n\n".join(p for p in parts if p)
    return text or None


ADAPTER = LeverAdapter()
