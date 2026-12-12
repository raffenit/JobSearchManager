"""Adapter registry — maps a careers URL to the adapter that handles it."""

from urllib.parse import urlparse

from app.services.jobsources.adp import ADAPTER as ADP
from app.services.jobsources.ashby import ADAPTER as ASHBY
from app.services.jobsources.base import CareerAdapter
from app.services.jobsources.greenhouse import ADAPTER as GREENHOUSE
from app.services.jobsources.lever import ADAPTER as LEVER
from app.services.jobsources.rippling import ADAPTER as RIPPLING
from app.services.jobsources.smartrecruiters import ADAPTER as SMARTRECRUITERS
from app.services.jobsources.workday import ADAPTER as WORKDAY

ADAPTERS: list[CareerAdapter] = [
    ADP,
    WORKDAY,
    GREENHOUSE,
    LEVER,
    ASHBY,
    SMARTRECRUITERS,
    RIPPLING,
]


def detect_adapter(url: str) -> CareerAdapter | None:
    """First adapter whose match() accepts the URL, else None."""
    if not urlparse(url).scheme.startswith("http"):
        return None
    for adapter in ADAPTERS:
        if adapter.match(url):
            return adapter
    return None
