"""Heuristic thread → application linking.

Precision over recall: a wrong link is worse than an unlinked thread, so a
match requires exactly one candidate. Matching signals, in order:

1. Sender domain label equals the normalized company name
   (`recruiter@acme.com` ↔ "Acme Corp").
2. Normalized company name appears in subject/snippet text.
"""

import re

from app.models import Application, TrackedOrg
from app.services.gmail.client import extract_email_address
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
