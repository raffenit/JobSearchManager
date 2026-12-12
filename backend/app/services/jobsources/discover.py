"""Discover a tracked org's careers URL from its domain.

Fetches the homepage plus common careers paths, follows redirects, and
fingerprints links to known ATS hosts. Only returns URLs that
``detect_adapter`` supports — unsupported platforms are reported with
``adapter=None`` so callers can say "found a board we can't read yet".
"""

import ipaddress
import logging
import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse, urlunparse

import httpx

from app.services.jobsources.base import REQUEST_TIMEOUT, USER_AGENT
from app.services.jobsources.registry import detect_adapter

log = logging.getLogger(__name__)

_CAREERS_PATHS = (
    "/careers",
    "/jobs",
    "/company/careers",
    "/about/careers",
    "/en/careers",
    "/career",
)
_MAX_HTML = 600_000
_MAX_PAGES = 6  # homepage + careers paths

_URL_RE = re.compile(r'https?://[^\s"\'<>`)]+')
_ATTR_RE = re.compile(
    r'(?:href|src|data-job-board-id|data-board-url|data-careers-url)=["\']([^"\']+)["\']',
    re.IGNORECASE,
)

# Ordered: first match wins when a page links several platforms.
_ATS_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"https?://[^\s\"'<>`]*myworkdayjobs\.com[^\s\"'<>`]*", re.I), "workday"),
    (re.compile(r"https?://(?:boards|job-boards|boards\.eu)\.greenhouse\.io/[^\s\"'<>`/]+", re.I), "greenhouse"),
    (re.compile(r"https?://jobs\.lever\.co/[^\s\"'<>`/]+", re.I), "lever"),
    (re.compile(r"https?://jobs\.ashbyhq\.com/[^\s\"'<>`/]+", re.I), "ashby"),
    (re.compile(r"https?://(?:jobs|careers)\.smartrecruiters\.com/[^\s\"'<>`/]+", re.I), "smartrecruiters"),
    (re.compile(r"https?://myjobs\.adp\.com/[^\s\"'<>`/]+", re.I), "adp"),
    (re.compile(r"https?://ats\.rippling\.com/[^\s\"'<>`/]+", re.I), "rippling"),
    (re.compile(r"https?://[^\s\"'<>`]*\.ultipro\.com[^\s\"'<>`]*", re.I), "ukg-ultipro"),
    (re.compile(r"https?://[^\s\"'<>`]*icims\.com[^\s\"'<>`]*", re.I), "icims"),
    (re.compile(r"https?://[^\s\"'<>`]*successfactors\.[^\s\"'<>`]*", re.I), "successfactors"),
    (re.compile(r"https?://[^\s\"'<>`]*eightfold\.ai[^\s\"'<>`]*", re.I), "eightfold"),
    (re.compile(r"https?://[^\s\"'<>`]*phenompeople\.com[^\s\"'<>`]*", re.I), "phenom"),
    (re.compile(r"https?://[^\s\"'<>`]*taleo\.net[^\s\"'<>`]*", re.I), "taleo"),
    (re.compile(r"https?://[^\s\"'<>`]*peopleadmin\.com[^\s\"'<>`]*", re.I), "peopleadmin"),
    (re.compile(r"https?://jobs\.[a-z0-9.-]+", re.I), "jobs-subdomain"),
)

_UNSUPPORTED = {"ukg-ultipro", "icims", "successfactors", "eightfold", "phenom", "taleo", "peopleadmin"}

_INTERNAL_TLDS = (".local", ".internal", ".lan", ".home", ".corp")


def _host_safe(url: str) -> bool:
    """Reject IP literals and internal-looking hosts (SSRF guard)."""
    host = urlparse(url).hostname or ""
    if not host or "." not in host:
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    return not host.endswith(_INTERNAL_TLDS)


@dataclass
class DiscoveryResult:
    careers_url: str | None
    platform: str | None
    adapter: str | None  # adapter.name when supported, else None
    checked: list[str]  # URLs fetched during discovery


def _clean_url(raw: str) -> str:
    """Trim trailing punctuation/junk from a scraped URL."""
    return raw.rstrip(".,;:!?)\"'")


def _canonicalize(raw: str) -> tuple[str, str] | None:
    """Map a scraped ATS URL to (canonical careers_url, platform) or None."""
    url = _clean_url(raw)
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    path = parsed.path

    if "myworkdayjobs.com" in host:
        return urlunparse(("https", host, path, "", "", "")), "workday"
    if "greenhouse.io" in host:
        segs = [s for s in path.split("/") if s]
        if segs:
            return f"https://{host}/{segs[0]}", "greenhouse"
        return None
    if host == "jobs.lever.co":
        segs = [s for s in path.split("/") if s]
        return (f"https://{host}/{segs[0]}", "lever") if segs else None
    if host == "jobs.ashbyhq.com":
        segs = [s for s in path.split("/") if s]
        return (f"https://{host}/{segs[0]}", "ashby") if segs else None
    if "smartrecruiters.com" in host:
        segs = [s for s in path.split("/") if s]
        return (f"https://{host}/{segs[0]}", "smartrecruiters") if segs else None
    if host == "myjobs.adp.com":
        segs = [s for s in path.split("/") if s]
        if segs and segs[0] != "public":
            return f"https://myjobs.adp.com/{segs[0]}/cx/job-listing", "adp"
        return None
    if host == "ats.rippling.com":
        segs = [s for s in path.split("/") if s]
        if segs:
            return f"https://ats.rippling.com/{segs[0]}", "rippling"
        return None

    for pattern, platform in _ATS_PATTERNS:
        if pattern.search(url):
            return url, platform
    return None


_BOARD_ID_RE = re.compile(
    r'data-job-board-id=["\']([a-zA-Z0-9_-]+)["\']', re.IGNORECASE
)


def _candidate_urls(html: str, base: str) -> list[str]:
    """Absolute + relative URLs worth fingerprinting from a page."""
    found: list[str] = []
    for match in _ATTR_RE.finditer(html):
        raw = match.group(1).strip()
        if raw.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        found.append(urljoin(base, raw))
    # Absolute URLs embedded in inline JS/JSON config.
    for match in _URL_RE.finditer(html):
        found.append(_clean_url(match.group(0)))
    # Rippling embeds carry the board slug in a data attribute, not a URL.
    for match in _BOARD_ID_RE.finditer(html):
        found.append(f"https://ats.rippling.com/{match.group(1)}")
    return found


def _slug_tokens(url: str) -> set[str]:
    """Alphanumeric tokens from a URL's host+path, for board-name matching."""
    parsed = urlparse(url)
    text = f"{parsed.netloc}{parsed.path}".lower()
    return {t for t in re.split(r"[^a-z0-9]+", text) if len(t) >= 3}


def _name_score(canonical: str, domain: str) -> int:
    """Heuristic: does the board slug resemble the org's domain/name?"""
    domain_tokens = {t for t in re.split(r"[^a-z0-9]+", domain.lower()) if len(t) >= 3}
    if not domain_tokens:
        return 0
    overlap = domain_tokens & _slug_tokens(canonical)
    # Ignore generic ATS/platform tokens that appear in every board URL.
    generic = {"myworkdayjobs", "com", "www", "jobs", "careers", "cx", "job", "listing"}
    return len(overlap - generic)


def discover_careers_url(domain: str, client: httpx.Client | None = None) -> DiscoveryResult:
    """Best-effort careers-URL discovery for an org domain."""
    domain = domain.strip().lower().removeprefix("www.")
    if not domain or "." not in domain or not _host_safe(f"https://{domain}/"):
        return DiscoveryResult(None, None, None, [])

    seeds = [f"https://{domain}/"] + [
        f"https://{domain}{p}" for p in _CAREERS_PATHS
    ]
    owns = client is None
    client = client or httpx.Client(
        headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
        timeout=REQUEST_TIMEOUT,
        follow_redirects=True,
        max_redirects=5,
    )
    checked: list[str] = []
    hits: list[tuple[str, str]] = []  # (canonical_url, platform)
    try:
        for seed in seeds[:_MAX_PAGES]:
            try:
                resp = client.get(seed)
            except httpx.HTTPError as exc:
                log.debug("discover fetch failed %s: %s", seed, exc)
                continue
            if resp.status_code >= 400:
                continue
            final = str(resp.url)
            # Redirect target must also be a public host (SSRF guard).
            if not _host_safe(final):
                log.warning("discover blocked unsafe redirect %s -> %s", seed, final)
                continue
            checked.append(final)
            ctype = resp.headers.get("content-type", "")
            if "html" not in ctype and ctype:
                continue
            # A redirect straight onto an ATS host is the strongest signal.
            for raw in [final, *_candidate_urls(resp.text[:_MAX_HTML], final)]:
                canon = _canonicalize(raw)
                if canon:
                    hits.append(canon)
            if hits:
                break  # first page with a hit is enough
    finally:
        if owns:
            client.close()

    # Prefer adapter-supported hits; among those, prefer a slug that
    # resembles the org (guards against linked third-party boards).
    def rank(entry: tuple[str, str]) -> tuple[int, int]:
        url, platform = entry
        adapter = detect_adapter(url)
        supported = 1 if adapter else 0
        return (supported, _name_score(url, domain))

    hits.sort(key=rank, reverse=True)
    for url, platform in hits:
        adapter = detect_adapter(url)
        if adapter:
            return DiscoveryResult(url, platform, adapter.name, checked)
    # Nothing supported — report the best unsupported platform if any.
    for url, platform in hits:
        if platform in _UNSUPPORTED:
            return DiscoveryResult(None, platform, None, checked)
    return DiscoveryResult(None, None, None, checked)
