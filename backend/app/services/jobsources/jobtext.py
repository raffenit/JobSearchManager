"""Extract the job-specific core of a posting description.

Full descriptions carry company boilerplate ("About us", benefits/perks,
EEO/legal tails) that dilutes similarity scoring. Rather than assuming
sections appear in a fixed order, this splits the posting by section
headings and drops boilerplate sections wherever they occur — so
"Qualifications" after "Compensation & Benefits" is preserved, and
"About Us" at the bottom is still removed.

Falls back to the full text when stripping would leave nothing.
"""

import re

# Headings that start actual job-requirement / role-duty content.
# Anchored to the full heading text so duty sentences ("Experience with...")
# are never mistaken for headings.
_KEEP_HEADING_RE = re.compile(
    r"^(?:#+\s*)?(?:"
    r"position summary|job summary|role summary|role overview|job description|"
    r"overview|summary|"
    r"about (?:the |this |our )?(?:role|position|opportunity|job|team)|"
    r"the (?:role|opportunity|position)|"
    r"what you(?:'| wi)?ll do|what you will do|your impact|the impact|"
    r"(?:key |primary |essential )?(?:responsibilities|duties|accountabilities)|"
    r"(?:required |minimum |basic |preferred |desired |additional )?qualifications|"
    r"(?:required |minimum |job |role )?requirements|"
    r"(?:required |preferred |technical )?skills(?:\s+(?:&|and)\s+\w+)?|"
    r"who you are|what you bring|what we(?:'| a)?re looking for|"
    r"experience(?:\s+(?:&|and)\s+education)?|education(?:\s+(?:&|and)\s+experience)?"
    r")\s*$",
    re.IGNORECASE,
)

# Headings that start non-role boilerplate (company pitch, benefits, legal).
# Anchored to the full heading text so duty lines like "Pay vendors..."
# are never mistaken for a compensation heading.
_DROP_HEADING_RE = re.compile(
    r"^(?:#+\s*)?(?:"
    r"about us|about\s+(?:the\s+)?company|company overview|company profile|"
    r"who we are|our company|our mission|our culture|our values|our story|"
    r"why join(?:\s+us)?|why\s+work\s+(?:with|for)\s+us|"
    r"benefits(?:\s*(?:&|and)\s*perks)?|perks(?:\s*(?:&|and)\s*benefits)?|"
    r"what we offer|total rewards|"
    r"compensation(?:\s*(?:&|and)\s*benefits)?|salary(?:\s+range)?|pay(?:\s+range)?|"
    r"eeo|equal (?:employment )?opportunity|diversity(?:\s*(?:&|and)\s*inclusion)?|"
    r"reasonable accommodations?|accommodations?|"
    r"notice to applicants|applicant privacy|privacy notice|"
    r"physical demands|work environment|how to apply|application process"
    r")\s*$",
    re.IGNORECASE,
)

# "About Acme" / "About Acme Corp:" company-intro heading (not "About the role").
_ABOUT_ORG_RE = re.compile(
    r"^(?:#+\s*)?(?i:about)\s+(?!(?i:(?:(?:the|this|our)\s+)?(?:role|position|opportunity|job|team)(?:\s*:|$)))"
    r"[A-Z][A-Za-z0-9 &.,'-]{1,40}(?:\s*:|$)",
)

# Legal/EEO sentences that may appear inline without their own heading.
_LEGAL_LINE_RE = re.compile(
    r"equal (?:employment )?opportunity|reasonable accommodation|"
    r"affirmative action|drug[- ]free workplace|background check requirements|"
    r"without regard to race|protected veteran|e-verify",
    re.IGNORECASE,
)

# Headings are short standalone lines (or "Heading: inline text").
_MAX_HEADING_LEN = 80


_COMPOUND_SPLIT_RE = re.compile(r"\s*(?:&|/|\band\b)\s*", re.IGNORECASE)


def _classify_heading(line: str) -> str | None:
    """Return 'keep', 'drop', or None when `line` is not a section heading."""
    s = line.strip()
    if not s:
        return None
    head = s.split(":", 1)[0].strip() if ":" in s else s
    if len(head) <= _MAX_HEADING_LEN:
        if _KEEP_HEADING_RE.match(head):
            return "keep"
        if _DROP_HEADING_RE.match(head):
            return "drop"
        parts = [p.strip() for p in _COMPOUND_SPLIT_RE.split(head) if p.strip()]
        if len(parts) >= 2:
            if all(_KEEP_HEADING_RE.match(p) for p in parts):
                return "keep"
            if all(_DROP_HEADING_RE.match(p) for p in parts):
                return "drop"
    # Check "About <Company>: ..." after keep headings so "About Role" stays kept.
    if _ABOUT_ORG_RE.match(s):
        return "drop"
    return None


def core_text(description: str | None) -> str:
    """Order-independent job-content slice of a description for scoring.

    Drops company-intro, benefits/compensation, and EEO/legal sections
    regardless of where they appear in the posting. Falls back to the
    full text if nothing survives.
    """
    if not description:
        return ""
    raw = description.strip()
    if not raw:
        return ""

    kept: list[str] = []
    mode = "keep"  # keep leading title/summary unless a drop heading appears

    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            if mode == "keep" and kept and kept[-1] != "":
                kept.append("")
            continue

        heading_kind = _classify_heading(stripped)
        if heading_kind is not None:
            mode = heading_kind
            if mode == "keep":
                kept.append(stripped)
            continue

        if mode == "drop":
            continue

        if _LEGAL_LINE_RE.search(stripped):
            continue

        kept.append(stripped)

    result = "\n".join(kept).strip()
    return result or raw
