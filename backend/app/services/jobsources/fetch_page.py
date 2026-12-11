"""Fetch a job posting URL → plain text, for applications that didn't come
through a career-site adapter (LinkedIn saves, direct links, etc.).

LinkedIn's public pages are bot-walled, but the guest API serves posting
HTML without auth — handled specially. Everything else gets a plain GET
with a browser-ish UA; the result is best-effort (nav/footer noise is
trimmed by html_to_text's block handling and length caps downstream).
"""

import re

import httpx

from app.services.jobsources.base import REQUEST_TIMEOUT
from app.services.jobsources.htmltext import html_to_text

_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_MAX_CHARS = 80_000
_LINKEDIN_JOB_RE = re.compile(r"linkedin\.com/(?:jobs/view|jobs)/(\d+)")


def _client() -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": _UA, "Accept": "text/html,application/xhtml+xml"},
        timeout=REQUEST_TIMEOUT,
        follow_redirects=True,
    )


def _linkedin_guest_url(url: str) -> str | None:
    match = _LINKEDIN_JOB_RE.search(url)
    if not match:
        return None
    return f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{match.group(1)}"


def fetch_posting_text(url: str | None) -> str | None:
    """Best-effort plain-text extraction of a posting page. None on failure."""
    if not url:
        return None
    target = _linkedin_guest_url(url) or url
    try:
        with _client() as client:
            response = client.get(target)
            response.raise_for_status()
            text = html_to_text(response.text)
    except Exception:
        return None
    return text[:_MAX_CHARS] or None
