"""Job-mail classification heuristics.

Domain rules encode known ATS/board mail providers; subject/snippet keyword
rules catch recruiter mail on generic providers (e.g. a recruiter's Gmail).
Thresholds are named constants so tuning is one place, not scattered strings.
"""

import re

from app.models import MailSource
from app.services.gmail.client import extract_email_address

# Sender-domain suffix → mail source. Suffix match covers subdomains like
# `noreply@acme.wd5.myworkdayjobs.com`.
_DOMAIN_SOURCES: dict[str, MailSource] = {
    "indeed.com": MailSource.INDEED_ALERT,
    "linkedin.com": MailSource.LINKEDIN_ALERT,
    "greenhouse.io": MailSource.ATS,
    "lever.co": MailSource.ATS,
    "myworkdayjobs.com": MailSource.ATS,
    "workday.com": MailSource.ATS,
    "ashbyhq.com": MailSource.ATS,
    "smartrecruiters.com": MailSource.ATS,
    "icims.com": MailSource.ATS,
    "jobvite.com": MailSource.ATS,
    "bamboohr.com": MailSource.ATS,
    "workable.com": MailSource.ATS,
    "breezy.hr": MailSource.ATS,
    "recruitee.com": MailSource.ATS,
    "teamtailor.com": MailSource.ATS,
    "successfactors.com": MailSource.ATS,
    "gem.com": MailSource.ATS,
    "rippling.com": MailSource.ATS,
}

_JOB_KEYWORD_RE = re.compile(
    r"\b(application|applying|applied|interview|offer|position|role|job|opportunity|"
    r"candidate|recruiter|recruiting|hiring|resume|cv|vacancy|screening|"
    r"assessment|next steps|status update|your application)\b",
    re.IGNORECASE,
)

# Domain labels that never identify a company (mail host parts, TLD-ish parts).
_GENERIC_DOMAIN_LABELS = {
    "www", "mail", "email", "e", "noreply", "no", "reply", "jobs", "job",
    "careers", "career", "hr", "talent", "recruiting", "com", "net", "org",
    "io", "co", "us", "uk", "app", "go", "get", "try", "hello", "hi",
}

_COMPANY_SUFFIXES = {
    "inc", "llc", "corp", "corporation", "co", "ltd", "llp", "lp", "plc",
    "gmbh", "pty", "sa", "bv", "ag", "sas", "srl", "incorporated",
}


def _sender_domain(from_header: str) -> str:
    address = extract_email_address(from_header)
    if not address or "@" not in address:
        return ""
    return address.rsplit("@", 1)[1]


def classify_sender(from_header: str) -> MailSource:
    """Classify by sender domain only."""
    domain = _sender_domain(from_header)
    if not domain:
        return MailSource.OTHER
    for suffix, source in _DOMAIN_SOURCES.items():
        if domain == suffix or domain.endswith(f".{suffix}"):
            return source
    return MailSource.OTHER


def is_job_related(from_header: str, subject: str, snippet: str) -> bool:
    """True if the thread is plausibly job-search related.

    ATS/board domains always count; generic senders need a keyword hit in
    subject or snippet so personal mail doesn't flood the inbox.
    """
    if classify_sender(from_header) != MailSource.OTHER:
        return True
    return bool(_JOB_KEYWORD_RE.search(f"{subject} {snippet}"))


def sender_domain_labels(from_header: str) -> set[str]:
    """Plausible company-identifying labels from the sender domain.

    `jobs@acme.com` → {"acme"}; `noreply@mail.acme.co.uk` → {"acme", "co", "uk"}
    minus generic labels → {"acme"}.
    """
    domain = _sender_domain(from_header)
    if not domain:
        return set()
    return {
        label
        for label in re.split(r"[.-]", domain)
        if label and label not in _GENERIC_DOMAIN_LABELS and len(label) > 1
    }


def normalize_company_name(name: str) -> str:
    """'Acme Corp., Inc.' → 'acme'. Lowercase alnum tokens minus suffixes."""
    tokens = re.split(r"[^a-z0-9]+", name.lower())
    kept = [t for t in tokens if t and t not in _COMPANY_SUFFIXES]
    return " ".join(kept)
