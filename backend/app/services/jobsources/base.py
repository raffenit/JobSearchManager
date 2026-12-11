"""Shared types for job-source adapters."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

import httpx

USER_AGENT = (
    "JobSearchManager/1.0 (+https://github.com/raffenit/JobSearchManager; "
    "personal job-search tracker)"
)

REQUEST_TIMEOUT = 30.0
MAX_PAGES = 10  # hard cap on paginated fetches per org per poll


@dataclass
class JobPosting:
    external_id: str
    title: str
    url: str
    location: str | None = None
    description: str | None = None
    posted_at: datetime | None = None


class CareerAdapter(Protocol):
    """One career-platform family."""

    name: str

    def match(self, url: str) -> bool:
        """True if this adapter handles the given careers URL."""
        ...

    def fetch(self, careers_url: str, client: httpx.Client | None = None) -> list[JobPosting]:
        """All current openings at the org's careers site."""
        ...


def make_client() -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout=REQUEST_TIMEOUT,
        follow_redirects=True,
    )


def get_json(client: httpx.Client, url: str, **kwargs: Any) -> Any:
    response = client.get(url, **kwargs)
    response.raise_for_status()
    return response.json()


def post_json(client: httpx.Client, url: str, payload: dict[str, Any]) -> Any:
    response = client.post(url, json=payload)
    response.raise_for_status()
    return response.json()
