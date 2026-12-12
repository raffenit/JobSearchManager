"""Heuristic thread → application linking.

Precision over recall: a wrong link is worse than an unlinked thread, so a
match requires exactly one candidate. Matching signals, in order:

1. Sender domain label equals the normalized company name
   (`recruiter@acme.com` ↔ "Acme Corp").
2. Normalized company name appears in subject/snippet text.
"""

import re

from sqlmodel import Session

from app.models import (
    Application,
    ApplicationStage,
    JobSource,
    TrackedOrg,
)
from app.services.gmail.client import ParsedMessage, extract_email_address
from app.services.gmail.rules import normalize_company_name, sender_domain_labels


def suggest_application(
    from_header: str,
    subject: str,
    snippet: str,
    applications: list[Application],
) -> int | None:
    domain_labels = sender_domain_labels(from_header)
    text = f"{subject} {snippet}".lower()
    compact_text = "".join(ch for ch in text if ch.isalnum())

    matches: set[int] = set()
    for app in applications:
        normalized = normalize_company_name(app.company)
        if not normalized:
            continue
        compact_company = normalized.replace(" ", "")
        if (
            normalized in text
            or (len(compact_company) >= 4 and compact_company in compact_text)
            or set(normalized.split()) & domain_labels
        ):
            matches.add(app.id)

    return matches.pop() if len(matches) == 1 else None


# ---------------------------------------------------------------------------
# Application auto-creation from confirmation mail
# ---------------------------------------------------------------------------

# Strong "we received your application" signals — the only mail allowed to
# create pipeline entries. Deliberately narrower than _UPDATE_SUBJECT_RE:
# a wrong auto-created app is worse than an unlinked thread.
_CONFIRMATION_RE = re.compile(
    r"application (?:received|confirmation|has been received|was received)|"
    r"thank(?:s| you) for (?:your )?(?:application|interest|applying)|"
    r"taking the time to (?:apply|submit)|"
    r"(?:successfully )?received your application",
    re.IGNORECASE,
)

_REJECTION_RE = re.compile(
    r"unfortunately|not (?:be )?moving forward|other candidates|"
    r"will not be moving|regret to inform|not selected|"
    r"decided (?:not|to move)|no longer (?:be )?(?:considering|moving)",
    re.IGNORECASE,
)

_INTERVIEW_RE = re.compile(
    r"interview.{0,50}(?:invite|invitation|schedule|confirm)|"
    r"(?:invite|invitation|schedule|confirm).{0,50}interview",
    re.IGNORECASE,
)

# "interest in the X position", "applying for X at Y", "application for X at Y"
_ROLE_PATTERNS = (
    re.compile(r"interest in (?:the )?(.+?)\s+position\b", re.IGNORECASE),
    re.compile(
        r"applying for (?:the )?(.+?)(?:\s+position)?\s+at\b", re.IGNORECASE
    ),
    re.compile(
        r"application for (?:the )?(.+?)(?:\s+position)?(?:\s+at\b|[.,;])",
        re.IGNORECASE,
    ),
)

# "position at X", "role at X" — X ends at punctuation, "and", "for", a
# capitalized "in <place>", or end of text.
_COMPANY_PATTERNS = (
    re.compile(
        r"(?:position|role|job) at (?:the )?(.+?)"
        r"(?:[.,;]|\s+and\s+|\s+for\s+|\s+in\s+(?=[A-Z])|$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"applying for .+? at (?:the )?(.+?)(?:[.,;]|\s+and\s+|$)",
        re.IGNORECASE,
    ),
)

_GENERIC_SUBJECT_RE = re.compile(
    r"application|confirmation|received|thank|update|alert|"
    r"jobs?\b|next steps|status",
    re.IGNORECASE,
)

_COMPANY_STOPWORDS = {"our company", "the company", "a company", "your company"}

# Captures like "interest in this position" yield filler, not a title.
_ROLE_LEADING_STOPWORDS = {
    "this", "that", "these", "those", "the", "a", "an", "our", "your",
    "my", "its", "current", "new", "same", "role", "job", "position",
    "opportunity", "opening", "vacancy",
}


def _clean_field(value: str, limit: int = 120) -> str:
    value = re.sub(r"\s+", " ", value).strip(" \t\r\n,.;:|-–—")
    return value[:limit].strip()


def _usable_role(value: str) -> str | None:
    role = _clean_field(re.sub(r"^(?:the|a|an)\s+", "", value, flags=re.I))
    if len(role) < 3:
        return None
    first = role.lower().split()[0]
    if first in _ROLE_LEADING_STOPWORDS or role.lower() in _ROLE_LEADING_STOPWORDS:
        return None
    return role


def _norm_text(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def _role_match(existing: str, role: str) -> bool:
    a, b = _norm_text(existing), _norm_text(role)
    if not a or not b:
        return False
    if a == b:
        return True
    shorter, longer = sorted((a, b), key=len)
    return len(shorter) >= 10 and shorter in longer


def _extract_role(subject: str, snippet: str) -> str | None:
    text = f"{subject} {snippet}"
    for pattern in _ROLE_PATTERNS:
        for match in pattern.finditer(text):
            role = _usable_role(match.group(1))
            if role:
                return role
    # Subject fallback: "Innovations Engineer - Radiology Associates"
    # splits into role/company; a bare title subject works too, but generic
    # subjects ("Application Confirmation") are skipped.
    subj = _clean_field(re.sub(r"-\d+\s*$", "", subject))
    if not subj or _GENERIC_SUBJECT_RE.search(subj):
        return None
    for sep in (" - ", " – ", " | "):
        if sep in subj:
            left = subj.split(sep, 1)[0].strip()
            return left if len(left) >= 3 else None
    if len(subj.split()) >= 2:
        return subj
    return None


def _extract_company(text: str) -> str | None:
    for pattern in _COMPANY_PATTERNS:
        match = pattern.search(text)
        if match:
            company = _clean_field(match.group(1))
            if company.lower() not in _COMPANY_STOPWORDS and len(company) >= 3:
                return company
    return None


def _subject_company(subject: str) -> str | None:
    """Right side of a 'Role - Company' subject is a company candidate."""
    for sep in (" - ", " – ", " | "):
        if sep in subject:
            right = _clean_field(subject.split(sep, 1)[1])
            if (
                right
                and not _GENERIC_SUBJECT_RE.search(right)
                and len(right) >= 4
            ):
                return right
    return None


def _sender_tracked_org(
    from_header: str, tracked_orgs: list[TrackedOrg]
) -> TrackedOrg | None:
    address = extract_email_address(from_header)
    domain = address.rsplit("@", 1)[1] if "@" in address else ""
    if not domain:
        return None
    matches = [
        org
        for org in tracked_orgs
        if any(
            domain == d or domain.endswith(f".{d}")
            for d in org_sender_domains(org)
        )
    ]
    return matches[0] if len(matches) == 1 else None


def _company_candidates(company: str, applications: list[Application]) -> list[Application]:
    norm = normalize_company_name(company)
    if len(norm) < 4:
        return []
    return [
        app
        for app in applications
        if _norm_text(app.company)
        and (
            norm == _norm_text(app.company)
            or norm in _norm_text(app.company)
            or _norm_text(app.company) in norm
        )
    ]


def ensure_application(
    session: Session,
    parsed: ParsedMessage,
    applications: list[Application],
    tracked_orgs: list[TrackedOrg],
) -> Application | None:
    """Get-or-create a JOB Application from application-confirmation mail.

    Returns the linked/created Application, or None when the mail isn't a
    confirmation or the match is ambiguous. Caller links the thread.
    """
    if parsed.direction != "inbound":
        return None
    # Confirmation phrasing often lives only in the body ("Update on your
    # application" subjects) — search the head of it along with
    # subject+snippet for both detection and field extraction.
    extract_text = (
        f"{parsed.subject or ''} {parsed.snippet or ''} "
        f"{(parsed.body_text or '')[:3000]}"
    )
    if not _CONFIRMATION_RE.search(extract_text):
        return None

    role = _extract_role(parsed.subject or "", extract_text)
    org = _sender_tracked_org(parsed.sender, tracked_orgs)
    company = org.name if org else None
    if company is None:
        company = _extract_company(extract_text) or _subject_company(
            parsed.subject or ""
        )
    if company is None:
        return None  # no employer signal — don't create "Unknown" apps

    candidates = _company_candidates(company, applications)
    role_matches = [a for a in candidates if role and _role_match(a.role, role)]
    if len(role_matches) == 1:
        return role_matches[0]
    if role_matches:
        return None  # ambiguous duplicates — don't guess
    if candidates and role is None and len(candidates) == 1:
        return candidates[0]
    if candidates and role is None:
        return None

    if _REJECTION_RE.search(extract_text):
        stage = ApplicationStage.REJECTED
    elif _INTERVIEW_RE.search(extract_text):
        stage = ApplicationStage.INTERVIEW
    else:
        stage = ApplicationStage.APPLIED

    app = Application(
        company=company,
        role=role or "Application",
        source=JobSource.DIRECT,
        stage=stage,
    )
    session.add(app)
    session.flush()
    applications.append(app)
    return app


def org_sender_domains(org: TrackedOrg) -> set[str]:
    """Primary domain + comma-separated aliases, normalized."""
    domains = {org.domain}
    if org.domain_aliases:
        domains.update(
            d.strip().lower() for d in org.domain_aliases.split(",") if d.strip()
        )
    return domains


def match_staffing_org(
    from_header: str, staffing_orgs: list[TrackedOrg]
) -> TrackedOrg | None:
    """Which staffing org (if any) a sender belongs to.

    Matches on sender domain OR the org name appearing anywhere in the
    counterpart string — staffing mail often comes from a different domain
    than the agency's site (myKelly recruits from kellyservices.com,
    Medix from talent.medixteam.com). Name matches require ≥4 alnum chars
    to avoid short-name false positives. Returns None when two orgs
    plausibly match — precision over recall, same as suggest_application.
    """
    counterpart = from_header.lower()
    squashed_counterpart = re.sub(r"[^a-z0-9]", "", counterpart)
    address = extract_email_address(from_header)
    domain = address.rsplit("@", 1)[1] if "@" in address else ""
    matches = []
    for org in staffing_orgs:
        org_domains = org_sender_domains(org)
        domain_hit = domain and any(
            domain == d or domain.endswith(f".{d}") for d in org_domains
        )
        squashed_name = re.sub(r"[^a-z0-9]", "", org.name)
        name_hit = len(squashed_name) >= 4 and squashed_name in squashed_counterpart
        if domain_hit or name_hit:
            matches.append(org)
    return matches[0] if len(matches) == 1 else None
