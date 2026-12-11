"""Lever career sites — `jobs.lever.co/{company}`."""

from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import httpx

from app.services.jobsources.base import JobPosting, get_json, make_client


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
                )
            )
        return postings


ADAPTER = LeverAdapter()
