"""ADP MyJobs career sites — `myjobs.adp.com/{site}/cx/job-listing`.

The SynerG SPA bootstraps an anonymous session via
`GET /public/staffing/v1/career-site/{site}` (returns `myJobsToken`),
then pages jobs through the OData-style
`job-requisitions/apply-custom-filters` endpoint on `my.adp.com`.
"""

import logging
import re
from datetime import datetime, timezone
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

log = logging.getLogger(__name__)

_PAGE_SIZE = 50
_CAREER_SITE = "https://myjobs.adp.com/public/staffing/v1/career-site/{site}"
_SEARCH = (
    "https://my.adp.com/myadp_prefix/mycareer/public/staffing/v1/"
    "job-requisitions/apply-custom-filters"
)
_SELECT = (
    "reqId,jobTitle,publishedJobTitle,type,jobDescription,jobQualifications,"
    "workLocations,workLevelCode,clientRequisitionID,postingDate,"
    "requisitionLocations"
)


class AdpAdapter:
    name = "adp"

    def match(self, url: str) -> bool:
        parsed = urlparse(url)
        host = parsed.netloc.lower()
        if host != "myjobs.adp.com":
            return False
        segments = [s for s in parsed.path.split("/") if s]
        return bool(segments) and segments[0] != "public"

    @staticmethod
    def _site(url: str) -> str:
        segments = [s for s in urlparse(url).path.split("/") if s]
        return segments[0]

    def fetch(self, careers_url: str, client: httpx.Client | None = None) -> list[JobPosting]:
        site = self._site(careers_url)
        owns = client is None
        client = client or make_client()
        try:
            token = self._session_token(client, site)
            postings: list[JobPosting] = []
            skip = 0
            for _ in range(MAX_PAGES):
                data = get_json(
                    client,
                    _SEARCH,
                    params={
                        "$select": _SELECT,
                        "$top": _PAGE_SIZE,
                        "$skip": skip,
                        "$filter": "",
                        "tz": "America/Chicago",
                    },
                    headers={
                        "myJobsToken": token,
                        "rolecode": "manager",
                        "Referer": "https://myjobs.adp.com/",
                    },
                )
                batch = data.get("jobRequisitions") or []
                postings.extend(
                    p for p in (self._to_posting(site, job) for job in batch) if p
                )
                total = data.get("count") or 0
                skip += len(batch)
                if not batch or skip >= total:
                    break
            return postings
        finally:
            if owns:
                client.close()

    def _session_token(self, client: httpx.Client, site: str) -> str:
        data = get_json(client, _CAREER_SITE.format(site=site))
        token = data.get("myJobsToken")
        if not token:
            raise RuntimeError(f"ADP career site {site} returned no myJobsToken")
        return token

    def _to_posting(self, site: str, job: dict[str, Any]) -> JobPosting | None:
        req_id = job.get("reqId")
        if not req_id:
            return None
        title = job.get("publishedJobTitle") or job.get("jobTitle") or "(untitled)"
        description = self._description_text(job)
        location = _location(job.get("requisitionLocations"))
        mode = _work_mode(description)
        if location and mode:
            location = f"{location} ({mode})"
        return JobPosting(
            external_id=str(req_id),
            title=title,
            url=f"https://myjobs.adp.com/{site}/cx/job-details?reqId={req_id}",
            location=location,
            description=description or None,
            posted_at=_parse_dt(job.get("postingDate")),
        )

    @staticmethod
    def _description_text(job: dict[str, Any]) -> str:
        parts = [
            html_to_text(job.get("jobDescription")),
            html_to_text(job.get("jobQualifications")),
        ]
        return "\n\n".join(p for p in parts if p)


# ADP exposes no per-job work-mode field, but the opening paragraph states
# it ("...to work in a hybrid capacity...", "...office / remote"). Scan only
# the intro and require modality-adjacent phrasing so boilerplate like
# "remote and on-site collaboration" doesn't false-positive.
_INTRO_LEN = 800
_HYBRID_RE = re.compile(
    r"\bhybrid\b[^.]{0,60}\b(capacity|position|role|work|schedule|model|"
    r"arrangement|onsite|on-site|office|days?)\b|"
    r"\b(capacity|position|role|schedule|model|arrangement)\b[^.]{0,60}"
    r"\bhybrid\b|"
    r"\bhybrid\s*/\s*remote\b|\bremote\s*/\s*hybrid\b|\(hybrid\)",
    re.I,
)
_REMOTE_RE = re.compile(
    r"\(remote\)|\bfully remote\b|\b100%\s*remote\b|\bremote\s+position\b|"
    r"\bwork\s+remotely\b|\boffice\s*/\s*remote\b|\bremote-first\b|"
    r"\bremote\s+office\b",
    re.I,
)


def _work_mode(description: str) -> str | None:
    """'Hybrid'/'Remote' when the description intro states the work mode."""
    intro = description[:_INTRO_LEN]
    if _HYBRID_RE.search(intro):
        return "Hybrid"
    if _REMOTE_RE.search(intro):
        return "Remote"
    return None


def _location(locs: Any) -> str | None:
    """Primary requisition location → 'City, State, Country'."""
    if not isinstance(locs, list) or not locs:
        return None
    loc = next(
        (l for l in locs if isinstance(l, dict) and l.get("primaryIndicator")),
        locs[0],
    )
    if not isinstance(loc, dict):
        return None
    addr = loc.get("address") or {}
    parts = [
        addr.get("cityName"),
        (addr.get("countrySubdivisionLevel1") or {}).get("longName"),
        (addr.get("country") or {}).get("longName"),
    ]
    text = ", ".join(p for p in parts if p)
    return text or None


def _parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        # ADP returns epoch millis on some tenants.
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc)
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            pass
    return None


ADAPTER = AdpAdapter()
