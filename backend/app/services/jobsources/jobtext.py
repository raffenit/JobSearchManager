"""Extract the job-specific core of a posting description.

Full descriptions carry company boilerplate ("About us", EEO/legal tail)
that dominates embedding similarity — every Caris posting scores alike.
For scoring we want only the role content: responsibilities,
qualifications, requirements.

Heuristic, format-agnostic: cut everything before the first job-content
section header, and everything from a legal/benefits tail marker onward.
Falls back to the full text when no markers are found.
"""

import re

# Lines that typically START the actual job content.
_START_RE = re.compile(
    r"^\s*(?:"
    r"position summary|job summary|role summary|role overview|"
    r"about (?:the |this )?(?:role|position|opportunity|job|team)|"
    r"the (?:role|opportunity|position)|"
    r"what you(?:'| wi)?ll do|responsibilities|qualifications|"
    r"requirements|preferred qualifications|minimum qualifications|"
    r"job description|overview|summary|about the job|"
    r"who you are|what you'll do|your impact|the impact"
    r")\b",
    re.IGNORECASE | re.MULTILINE,
)

# Legal/EEO phrases that can appear mid-line ("Acme is an Equal Opportunity
# Employer") — matched unanchored, everything after is boilerplate.
_TAIL_PHRASE_RE = re.compile(
    r"equal opportunity|reasonable accommodation|affirmative action|"
    r"drug[- ]free workplace|background check requirements",
    re.IGNORECASE,
)

# Lines that typically START the legal/benefits tail — everything after is
# boilerplate that hurts similarity signal.
_END_RE = re.compile(
    r"^\s*(?:"
    r"eeo\b|benefits|perks|compensation (?:and|&)|salary range|"
    r"notice to applicants"
    r")",
    re.IGNORECASE | re.MULTILINE,
)


def core_text(description: str | None) -> str:
    """Job-content slice of a description for embedding/scoring.

    Returns the full text when no section markers are present.
    """
    if not description:
        return ""
    text = description.strip()
    start_match = _START_RE.search(text)
    if start_match:
        text = text[start_match.start():]
    for pattern in (_END_RE, _TAIL_PHRASE_RE):
        end_match = pattern.search(text)
        if end_match:
            text = text[: end_match.start()]
            break
    return text.strip() or description.strip()
