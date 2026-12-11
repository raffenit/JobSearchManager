"""SmartRecruiters career sites — `jobs.smartrecruiters.com/{company}`,
`careers.smartrecruiters.com/{company}`."""

from datetime import datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from app.services.jobsources.base import JobPosting, get_json, make_client
from app.services.jobsources.htmltext import html_to_text

_PAGE_SIZE = 100


class SmartRecruitersAdapter:
    name = "smartrecruiters"

    def match(self, url: str) -> bool:
        host = urlparse(url).netloc.lower()
        return host in {"jobs.smartrecruiters.com", "careers.smartrecruiters.com"}

    @staticmethod
    def _company(url: str) -> str:
        segments = [s for s in urlparse(url).path.split("/") if s]
        return segments[0] if segments else ""

    def fetch(self, careers_url: str, client: httpx.Client | None = None) -> list[JobPosting]:
        company = self._company(careers_url)
        endpoint = f"https://api.smartrecruiters.com/v1/companies/{company}/postings"
        owns = client is None
        client = client or make_client()
        try:
            postings: list[JobPosting] = []
            offset = 0
            for _ in range(10):
                data = get_json(
                    client, endpoint, params={"limit": _PAGE_SIZE, "offset": offset}
                )
                batch = data.get("content", [])
                for job in batch:
                    posting = self._to_posting(company, job)
                    if posting:
                        postings.append(posting)
                total = data.get("totalFound", 0)
                offset += len(batch)
                if not batch or offset >= total:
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
        """Full posting body via the per-posting endpoint (`jobAd.sections`)."""
        company = self._company(careers_url)
        endpoint = (
            f"https://api.smartrecruiters.com/v1/companies/{company}/postings/"
            f"{posting.external_id}"
        )
        owns = client is None
        client = client or make_client()
        try:
            data = get_json(client, endpoint)
        finally:
            if owns:
                client.close()
        job_ad = data.get("jobAd") or {}
        parts = [
            html_to_text(section.get("text"))
            for section in job_ad.get("sections") or []
            if isinstance(section, dict)
        ]
        text = "\n\n".join(p for p in parts if p)
        return text or None

    @staticmethod
    def _to_posting(company: str, job: dict[str, Any]) -> JobPosting | None:
        job_id = job.get("id")
        if not job_id:
            return None
        location = job.get("location") or {}
        url = (
            job.get("applyUrl")
            or f"https://jobs.smartrecruiters.com/{company}/{job_id}"
        )
        loc = location.get("city") if isinstance(location, dict) else None
        country = location.get("country") if isinstance(location, dict) else None
        location_str = ", ".join(p for p in (loc, country) if p) or None
        return JobPosting(
            external_id=str(job_id),
            title=job.get("name", "(untitled)"),
            url=url,
            location=location_str,
            posted_at=_parse_dt(job.get("releasedDate")),
        )


def _parse_dt(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


ADAPTER = SmartRecruitersAdapter()
