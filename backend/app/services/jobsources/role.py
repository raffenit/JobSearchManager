"""Role/domain keyword filter for discovered listings.

Keywords come from UserProfile.role_domains (comma-separated phrases like
"medical device development, data science"). A posting's title is kept
when:

- any keyword phrase fully matches (every keyword token prefix-matches a
  title token — handles scientist/science, engineer/engineering), or
- at least two distinct keyword tokens match the title.

Single generic token hits ("data" in "Data Analyst") fall through to the
LLM second opinion rather than auto-keeping or auto-dropping.
"""

import difflib
import re
from dataclasses import dataclass, field

_TOKEN_RE = re.compile(r"[a-z0-9]+")

# Tokens too generic to count as domain evidence on their own.
_GENERIC = {"and", "for", "the", "of", "in", "a", "an", "to", "with"}

# Title/seniority words carry no domain signal — "Senior Medical Director"
# must not keep just because "medical" + "director" each appear in the
# keyword list. Full-phrase hits are unaffected; this only narrows the
# two-token fallback.
_TITLE_WORDS = {
    "director", "manager", "engineer", "scientist", "specialist",
    "coordinator", "associate", "analyst", "developer", "administrator",
    "consultant", "representative", "officer", "executive", "assistant",
    "technician", "architect", "designer", "lead", "leader", "head",
    "chief", "principal", "staff", "senior", "junior", "president",
    "supervisor", "intern", "fellow", "vp",
}


@dataclass
class RoleFilter:
    # Each phrase is a tuple of tokens that must all match to count as a
    # full-phrase hit.
    phrases: list[tuple[str, ...]] = field(default_factory=list)
    # Flat set of significant tokens across all phrases.
    tokens: set[str] = field(default_factory=set)


def _tokens(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _GENERIC]


def parse_role_keywords(text: str | None) -> RoleFilter:
    rf = RoleFilter()
    if not text:
        return rf
    for phrase in re.split(r"[,;\n]+", text):
        toks = tuple(t for t in _tokens(phrase) if len(t) > 1)
        if toks:
            rf.phrases.append(toks)
            rf.tokens.update(toks)
    return rf


def _tok_match(keyword: str, title_token: str) -> bool:
    """Fuzzy token match.

    Layers: exact → prefix-tolerant (science~scientist, engineer~
    engineering) → edit-distance similarity for spelling variants and
    word forms (informatics~informatician, management~manager).
    """
    if keyword == title_token:
        return True
    shorter, longer = sorted((keyword, title_token), key=len)
    if len(shorter) >= 4 and longer.startswith(shorter):
        return True
    if min(len(keyword), len(title_token)) >= 5:
        return (
            difflib.SequenceMatcher(None, keyword, title_token).ratio() >= 0.82
        )
    return False


def role_match(title: str | None, rf: RoleFilter) -> bool | None:
    """True=keep, False=reject, None=filter not configured (keep all)."""
    if not rf.phrases:
        return None
    if not title:
        return False
    title_tokens = _tokens(title)
    if not title_tokens:
        return False
    for phrase in rf.phrases:
        if all(
            any(_tok_match(kt, tt) for tt in title_tokens) for kt in phrase
        ):
            return True  # full phrase hit
    # Count distinct *title* tokens that match any keyword token — prevents
    # two keyword spellings (science/scientist) inflating the count off a
    # single title word.
    matched_title_tokens = {
        tt
        for tt in title_tokens
        if tt not in _TITLE_WORDS
        and any(_tok_match(kt, tt) for kt in rf.tokens)
    }
    return len(matched_title_tokens) >= 2


_BLACKLIST_TOKEN_RE = re.compile(r"(?<![a-z0-9])[a-z][+#]+|[a-z0-9]+")


def parse_excluded_keywords(text: str | None) -> list[tuple[str, ...]]:
    """Parse comma/semicolon/newline-separated discovery blacklist phrases."""
    if not text:
        return []
    phrases: list[tuple[str, ...]] = []
    for raw in re.split(r"[,;\n]+", text):
        raw_toks = _BLACKLIST_TOKEN_RE.findall(raw.lower())
        toks = tuple(
            t
            for t in raw_toks
            if len(t) > 1 or len(raw_toks) > 1
        )
        if toks:
            phrases.append(toks)
    return phrases


def _blacklist_tok_match(keyword: str, title_token: str) -> bool:
    """Exact token match plus simple English inflections.

    Deliberately stricter than ``_tok_match``: arbitrary prefix matching would
    let a blacklist entry like "intern" drop "Internal Systems Engineer".
    """
    if keyword == title_token:
        return True
    if len(keyword) < 3 or any(ch in keyword for ch in "+#"):
        return False
    if title_token in (
        f"{keyword}s",
        f"{keyword}es",
        f"{keyword}ed",
        f"{keyword}ing",
    ):
        return True
    if keyword.endswith("y") and title_token == f"{keyword[:-1]}ies":
        return True
    return False


def is_excluded_title(
    title: str | None, excluded: list[tuple[str, ...]]
) -> bool:
    """True when ``title`` matches any blacklisted keyword or phrase."""
    if not excluded or not title:
        return False
    title_tokens = _BLACKLIST_TOKEN_RE.findall(title.lower())
    if not title_tokens:
        return False
    return any(
        all(
            any(_blacklist_tok_match(kt, tt) for tt in title_tokens)
            for kt in phrase
        )
        for phrase in excluded
    )
