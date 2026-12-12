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
    MailSource,
    TrackedOrg,
)
from app.services.gmail.client import ParsedMessage, extract_email_address
from app.services.gmail.rules import (
    classify_sender,
    normalize_company_name,
    sender_domain_labels,
)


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
    r"application (?:received|confirmation|receipt|has been received|"
    r"was received|submitted)|"
    r"thank(?:s| you) for (?:your )?(?:application|interest|applying)|"
    r"taking the time to (?:apply|submit)|"
    r"(?:successfully )?(?:received|receipt of) your application",
    re.IGNORECASE,
)

_REJECTION_RE = re.compile(
    r"unfortunately|not (?:be )?moving forward|other candidates|"
    r"will not be moving|regret to inform|regrettably|not selected|"
    r"decided (?:not|to move)|no longer (?:be )?(?:considering|moving)|"
    r"no longer being considered|must inform you that your application|"
    r"application is no longer",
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
    # "applying for the role of X - R-2026-48912" — dash/req-id terminates.
    re.compile(
        r"applying for (?:the )?(?:role|position|job) of (.+?)"
        r"(?:\s*[-–—|]|[.,;\n]|$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"applying for (?:the )?(.+?)(?:\s+position)?\s+at\b", re.IGNORECASE
    ),
    re.compile(
        r"application for (?:the )?(.+?)(?:\s+position)?(?:\s+at\b|[.,;])",
        re.IGNORECASE,
    ),
)

# Subject-only role patterns — the combined subject+snippet text is too
# noisy for these, so they run against the bare subject.
_SUBJECT_ROLE_RES = (
    # "Application Received for Principal Engineer Device Design"
    re.compile(
        r"(?:application|confirmation)\s+(?:received|confirmation|receipt|submitted)\s+for\s+(.+)$",
        re.IGNORECASE,
    ),
)

# Trailing requisition/id noise stripped from extracted roles.
_REQ_ID_RE = re.compile(
    r"\s*[-–—|]\s*(?:req(?:uisition)?|r|job|requisition)[\s#:.~-]*[A-Z0-9][A-Z0-9-]*\s*$",
    re.IGNORECASE,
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


def message_text(parsed: ParsedMessage) -> str:
    """Subject + snippet + body head — confirmation phrasing often lives
    only in the body ("Update on your application" subjects)."""
    return (
        f"{parsed.subject or ''} {parsed.snippet or ''} "
        f"{(parsed.body_text or '')[:3000]}"
    )


def detect_stage_signal(text: str) -> ApplicationStage | None:
    """Stage implied by inbound mail content, or None."""
    if _REJECTION_RE.search(text):
        return ApplicationStage.REJECTED
    if _INTERVIEW_RE.search(text):
        return ApplicationStage.INTERVIEW
    return None


# Stages an interview invite may advance from — never move backwards or
# resurrect terminal stages.
_INTERVIEW_ADVANCE_FROM = {
    ApplicationStage.SAVED,
    ApplicationStage.APPLIED,
    ApplicationStage.ACTIVE,
    ApplicationStage.SCREEN,
}


def apply_stage_signal(app: Application, text: str) -> bool:
    """Advance ``app.stage`` when inbound mail carries a clear signal.

    Rejection is trusted from any non-terminal stage (including OFFER —
    rescinded offers happen). Interview invites only move forward from
    early stages. Returns True when the stage changed.
    """
    signal = detect_stage_signal(text)
    if signal == ApplicationStage.REJECTED:
        if app.stage in (ApplicationStage.REJECTED, ApplicationStage.WITHDRAWN):
            return False
        app.stage = ApplicationStage.REJECTED
        return True
    if signal == ApplicationStage.INTERVIEW and app.stage in _INTERVIEW_ADVANCE_FROM:
        app.stage = ApplicationStage.INTERVIEW
        return True
    return False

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
    role = _REQ_ID_RE.sub("", role).strip(" -–—|,.;:")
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
    # Subject-only patterns handle ATS subjects the body patterns miss.
    subj = _clean_field(re.sub(r"-\d+\s*$", "", subject))
    for pattern in _SUBJECT_ROLE_RES:
        match = pattern.search(subj)
        if match:
            role = _usable_role(match.group(1))
            if role:
                return role
    # Subject fallback: "Innovations Engineer - Radiology Associates"
    # splits into role/company; a bare title subject works too, but generic
    # subjects ("Application Confirmation") are skipped.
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


# ATS/vendor words stripped from sender display names — "Alcon Workday"
# and "Abbott Talent Acquisition" both reduce to the employer.
_ATS_NAME_RE = re.compile(
    r"\b(?:workday|talent\s+acquisition(?:\s+team)?|talent\s+team|"
    r"recruiting(?:\s+team)?|greenhouse|lever\b|ashby|smartrecruiters?|"
    r"icims|taleo|successfactors?|ultipro|dayforce|clearcompany|jobvite|"
    r"bamboohr|workable|recruitee|teamtailor|personio|avature|phenom|"
    r"eightfold|brassring|kenexa|adp\b|paylocity|paycom|isolved|hireright|"
    r"careers?|jobs?|hr\b|human resources|notifications?|alerts?|"
    r"no-?reply|donotreply|apply|hiring|staffing|via)\b",
    re.IGNORECASE,
)
_ATS_LEADING_RE = re.compile(
    r"^(?:careers?|jobs?|hiring|talent|recruiting|hr)\s+(?:at|@|from)\s+",
    re.IGNORECASE,
)
_DISPLAY_TRAILING_RE = re.compile(
    r"\b(?:inc|llc|ltd|corp(?:oration)?|company|co|group|holdings?|"
    r"partners|associates|services?|solutions?|systems?|technologies|"
    r"technology|labs?|laboratories|team|dept|department)\b\.?$",
    re.IGNORECASE,
)


def _display_company(from_header: str) -> str | None:
    """Employer name from the sender's display name.

    ATS mail often comes from a shared vendor domain (alcon@myworkday.com)
    where only the display name identifies the employer. Last-resort
    signal — text extraction is more precise when it works.
    """
    name = from_header.split("<", 1)[0].strip().strip('"').strip()
    if not name or "@" in name:
        return None
    name = _ATS_LEADING_RE.sub("", name)
    # Strip ATS/vendor tokens and trailing corporate suffixes, repeatedly.
    for _ in range(3):
        prev = name
        name = _ATS_NAME_RE.sub(" ", name)
        name = _DISPLAY_TRAILING_RE.sub("", name).strip(" -–—,.")
        if name == prev:
            break
    name = re.sub(r"\s+", " ", name).strip(" -–—,.")
    if len(name) < 3 or not re.search(r"[a-zA-Z]", name):
        return None
    if _ATS_NAME_RE.fullmatch(name):
        return None
    return name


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


# Tokens too generic to identify a company on their own — used for
# token-overlap matching so "UT Southwestern" still finds
# "University of Texas Southwestern Medical Center".
_COMPANY_GENERIC_TOKENS = {
    "of", "the", "and", "for", "inc", "llc", "ltd", "corp", "corporation",
    "company", "co", "group", "holdings", "partners", "associates",
    "services", "service", "solutions", "systems", "system", "technologies",
    "technology", "labs", "laboratories", "team", "careers", "jobs", "hr",
    "talent", "recruiting", "recruitment", "acquisition", "staffing",
    "global", "international", "north", "south", "east", "west", "new",
    "san", "los", "fort", "saint", "medical", "medicine", "health",
    "healthcare", "center", "centre", "university", "college", "institute",
}


def _company_tokens(name: str) -> set[str]:
    return {
        t
        for t in _norm_text(name).split()
        if len(t) >= 4 and t not in _COMPANY_GENERIC_TOKENS
    }


def _company_candidates(company: str, applications: list[Application]) -> list[Application]:
    norm = normalize_company_name(company)
    if len(norm) >= 4:
        exact = [
            app
            for app in applications
            if _norm_text(app.company)
            and (
                norm == _norm_text(app.company)
                or norm in _norm_text(app.company)
                or _norm_text(app.company) in norm
            )
        ]
        if exact:
            return exact
    # Token overlap catches abbreviations ("UT Southwestern" vs the full
    # university name) that substring matching misses.
    tokens = _company_tokens(company)
    if not tokens:
        return []
    return [
        app
        for app in applications
        if _company_tokens(app.company) & tokens
    ]


def _sender_domain_company(
    from_header: str, applications: list[Application]
) -> str | None:
    """Employer name from an existing application matching the sender domain.

    Shared ATS / job-board domains (workday.com, greenhouse.io, etc.) send on
    behalf of many employers and must not override display-name extraction.
    """
    if classify_sender(from_header) != MailSource.OTHER:
        return None
    domain_labels = sender_domain_labels(from_header)
    if not domain_labels:
        return None
    matched_by_norm: dict[str, str] = {}
    for app in applications:
        norm = normalize_company_name(app.company)
        if norm and (set(norm.split()) & domain_labels):
            matched_by_norm.setdefault(norm, app.company)
    return next(iter(matched_by_norm.values())) if len(matched_by_norm) == 1 else None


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
    extract_text = message_text(parsed)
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
        # Match an existing employer by sender domain before falling back to
        # the display name, so "Jane Doe <jane@acme.com>" doesn't create a
        # duplicate app under the recruiter's personal name.
        company = _sender_domain_company(parsed.sender, applications)
    if company is None:
        # ATS vendor domains (myworkday.com etc.) hide the employer — the
        # sender's display name ("Alcon Workday") is the remaining signal.
        company = _display_company(parsed.sender)
    if company is None:
        return None  # no employer signal — don't create "Unknown" apps

    candidates = _company_candidates(company, applications)
    role_matches = [a for a in candidates if role and _role_match(a.role, role)]
    if len(role_matches) == 1:
        apply_stage_signal(role_matches[0], extract_text)
        return role_matches[0]
    if role_matches:
        return None  # ambiguous duplicates — don't guess
    if candidates and role is None and len(candidates) == 1:
        apply_stage_signal(candidates[0], extract_text)
        return candidates[0]
    if candidates and role is None:
        return None

    app = Application(
        company=company,
        role=role or "Application",
        source=JobSource.DIRECT,
        stage=(
            detect_stage_signal(extract_text) or ApplicationStage.APPLIED
        ),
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
