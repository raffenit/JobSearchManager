"""Location filter for discovered listings.

A posting is kept when its location is remote-friendly or plausibly inside
the user's target geography, parsed from UserProfile.target_locations free
text (e.g. "Remote; Flower Mound TX + ~45 min radius (DFW metro: Dallas,
Fort Worth, Plano, Frisco, Irving...)").

Rules:
- "Remote"/"Remote - US"/"Remote - <target state>" → keep.
- "Remote - <other state>" → drop (state-restricted remote won't work).
- Non-remote → keep only when a target place phrase or allowed state
  appears in the location string.
- Empty/unknown location → keep (can't judge; user can dismiss).
"""

import re
from dataclasses import dataclass, field

# code -> name
_STATE_CODES = {
    "AL": "alabama", "AK": "alaska", "AZ": "arizona", "AR": "arkansas",
    "CA": "california", "CO": "colorado", "CT": "connecticut",
    "DE": "delaware", "DC": "district of columbia", "FL": "florida",
    "GA": "georgia", "HI": "hawaii", "ID": "idaho", "IL": "illinois",
    "IN": "indiana", "IA": "iowa", "KS": "kansas", "KY": "kentucky",
    "LA": "louisiana", "ME": "maine", "MD": "maryland",
    "MA": "massachusetts", "MI": "michigan", "MN": "minnesota",
    "MS": "mississippi", "MO": "missouri", "MT": "montana",
    "NE": "nebraska", "NV": "nevada", "NH": "new hampshire",
    "NJ": "new jersey", "NM": "new mexico", "NY": "new york",
    "NC": "north carolina", "ND": "north dakota", "OH": "ohio",
    "OK": "oklahoma", "OR": "oregon", "PA": "pennsylvania",
    "RI": "rhode island", "SC": "south carolina", "SD": "south dakota",
    "TN": "tennessee", "TX": "texas", "UT": "utah", "VT": "vermont",
    "VA": "virginia", "WA": "washington", "WV": "west virginia",
    "WI": "wisconsin", "WY": "wyoming",
}
_NAME_TO_CODE = {name: code for code, name in _STATE_CODES.items()}

# Countries whose remote jobs won't work for a US-based seeker. Checked
# only when no US state parses — "Remote - Canada" must not pass as
# unrestricted remote.
_NON_US_REMOTE_RE = re.compile(
    r"\b(canada|mexico|india|poland|romania|philippines|brazil|argentina|"
    r"united kingdom|\buk\b|ireland|germany|france|netherlands|spain|"
    r"portugal|australia|singapore|japan|china|ukraine|south africa|"
    r"pakistan|bangladesh|vietnam|thailand|malaysia|indonesia|"
    r"new zealand|israel|turkey|greece|italy|sweden|norway|denmark|"
    r"finland|belgium|switzerland|austria|hungary|czech(?:ia| republic))\b",
    re.I,
)

_REMOTE_RE = re.compile(r"\bremote\b", re.I)
# "Remote - US", "Remote, United States", "Remote - USA" → unrestricted.
_UNRESTRICTED_RE = re.compile(r"\b(remote|united states|usa|u\.s\.)\b", re.I)

# Tokens that never identify a place even when capitalized in the profile.
_PLACE_STOPWORDS = {
    "remote", "metro", "radius", "drive", "location", "locations", "hybrid",
    "onsite", "preferred", "region", "area", "within", "miles", "mile",
    "minute", "minutes", "hour", "hours", "approx", "approximately", "around",
    "only", "open", "to", "the", "and", "or", "a", "an", "in", "of", "for",
    "us", "usa", "united", "states", "state", "near", "greater", "north",
    "south", "east", "west", "central", "downtown", "city", "county",
}

# DFW metro cities — used when the target text references DFW/Dallas/Fort Worth
# so "~45 min drive radius" covers the suburbs users actually mean.
_DFW_PLACES = {
    "dallas", "fort worth", "dfw", "irving", "plano", "frisco", "arlington",
    "mckinney", "denton", "carrollton", "lewisville", "grapevine",
    "southlake", "keller", "colleyville", "bedford", "hurst", "north richland hills",
    "richardson", "garland", "mesquite", "grand prairie", "euless", "flower mound",
    "coppell", "highland village", "addison", "farmers branch", "allen",
    "prosper", "little elm", "the colony", "roanoke", "westlake",
}

_DFW_TRIGGERS = {"dfw", "dallas", "fort worth", "texas", "tx"}


@dataclass
class GeoFilter:
    states: set[str] = field(default_factory=set)  # allowed 2-letter codes
    places: set[str] = field(default_factory=set)  # lowercase place phrases


# State codes that are also common English words — lowercase matches are
# ambiguous ("Canada or US" must not read as Oregon). These only count when
# they appear capitalized as a standalone token.
_AMBIGUOUS_CODES = {
    "AL", "DE", "HI", "ID", "IL", "IN", "LA", "MA", "ME", "MO", "MS",
    "NE", "OH", "OK", "OR", "PA",
}


def _state_in(text: str) -> str | None:
    """Return the canonical state code found in text, or 'US'/'?'."""
    low = text.lower()
    # Unrestricted remote markers win over state names.
    if re.search(r"\b(united states|usa|u\.s\.a?\.?|remote\s*-?\s*us)\b", low):
        return "US"
    # Check full state names first (longest match wins for multi-word names).
    for name in sorted(_STATE_CODES.values(), key=len, reverse=True):
        if re.search(rf"\b{re.escape(name)}\b", low):
            return _NAME_TO_CODE[name]
    # Codes: unambiguous ones match case-insensitively; word-colliding codes
    # (or/in/me/…) require an uppercase standalone token in the original text.
    for code in _STATE_CODES:
        if code in _AMBIGUOUS_CODES:
            if re.search(rf"(?<![A-Za-z]){code}(?![A-Za-z])", text):
                return code
        elif re.search(rf"\b{code.lower()}\b", low):
            return code
    return None


def parse_target_locations(text: str | None) -> GeoFilter:
    """Extract allowed states + place phrases from free-text target locations."""
    geo = GeoFilter()
    if not text:
        return geo
    low = text.lower()

    # States explicitly named in the target text (names and codes).
    for code, name in _STATE_CODES.items():
        if re.search(rf"\b{re.escape(name)}\b", low) or re.search(
            rf"\b{code.lower()}\b", low
        ):
            geo.states.add(code)

    # Place phrases: comma/semicolon/paren-separated segments, plus words
    # following "in "/":" inside segments like "DFW metro: Dallas".
    segments = re.split(r"[,;()\n]+", text)
    for seg in segments:
        seg = seg.strip()
        if not seg:
            continue
        # "DFW metro: Dallas" → keep the part after the colon too.
        candidates = [seg]
        if ":" in seg:
            candidates.append(seg.split(":", 1)[1])
        for cand in candidates:
            cand = cand.strip(" -–—~+0123456789")
            words = [w for w in re.split(r"\s+", cand.lower()) if w]
            # Drop leading filler words ("in ", "within ", "near ").
            while words and words[0] in _PLACE_STOPWORDS:
                words.pop(0)
            phrase = " ".join(words).strip(" -–—")
            if phrase and phrase not in _PLACE_STOPWORDS and len(phrase) >= 3:
                geo.places.add(phrase)

    # DFW trigger → include the metro city list.
    if geo.places & _DFW_TRIGGERS or geo.states == {"TX"}:
        geo.places |= _DFW_PLACES
        geo.states.add("TX")
    return geo


def is_remote_location(location: str | None) -> bool:
    return bool(location and _REMOTE_RE.search(location))


def location_ok(location: str | None, geo: GeoFilter) -> bool:
    """True when the posting's location fits the target geography."""
    if not location or not location.strip():
        return True  # unknown — don't filter what we can't judge
    loc = location.lower()
    if _REMOTE_RE.search(loc):
        state = _state_in(location)
        # "US"/no state → unrestricted remote; a named state must be allowed.
        if state == "US":
            return True
        if state is None:
            # "Remote (Canada or US)" stays — US eligibility wins. But a
            # non-US country with no US marker ("Remote - Canada") is
            # restricted geography.
            us_eligible = re.search(
                r"\b(?:us|usa|u\.s\.a?\.?|united states|america)\b", loc
            )
            return not (_NON_US_REMOTE_RE.search(loc) and not us_eligible)
        # No targeted states → any US remote qualifies; otherwise the
        # remote job's state must be one of the targets.
        return not geo.states or state in geo.states
    for place in geo.places:
        if place in loc:
            return True
    state = _state_in(location)
    return state is not None and state in geo.states
