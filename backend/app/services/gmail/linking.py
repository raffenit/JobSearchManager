"""Heuristic thread → application linking.

Precision over recall: a wrong link is worse than an unlinked thread, so a
match requires exactly one candidate. Matching signals, in order:

1. Sender domain label equals the normalized company name
   (`recruiter@acme.com` ↔ "Acme Corp").
2. Normalized company name appears in subject/snippet text.
"""

from app.models import Application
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
