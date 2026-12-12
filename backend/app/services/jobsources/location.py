"""Location filter for discovered listings.

A posting is kept when its location is remote-friendly or plausibly inside
the user's target geography, parsed from UserProfile.target_locations free
text (e.g. "Remote; Flower Mound TX + ~45 min radius (DFW metro: Dallas,
Fort Worth, Plano, Frisco, Irving...)").

Rules:
- "Remote"/"Remote - US" → keep.
- "Remote - <state>" → keep when that state is targeted (remote or onsite)
  or the profile allows remote anywhere in the US.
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

# "Work from home" is remote phrasing that lacks the word "remote" — ADP
# requisition locations use it verbatim ("Work from home, Virginia").
_REMOTE_RE = re.compile(r"\bremote\b|\bwork[- ]from[- ]home\b", re.I)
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
    states: set[str] = field(default_factory=set)  # onsite/hybrid states
    places: set[str] = field(default_factory=set)  # lowercase place phrases
    # State-restricted remote jobs ("Remote - NY") are governed by these:
    # remote_states from "Remote:" sections plus all onsite states (being
    # open to a state onsite implies its remote jobs are fine too).
    remote_states: set[str] = field(default_factory=set)
    # "Remote: US" — any US state-named remote posting qualifies.
    remote_any: bool = False


# State codes that are also common English words — lowercase matches are
# ambiguous ("Canada or US" must not read as Oregon). These only count when
# they appear capitalized as a standalone token.
_AMBIGUOUS_CODES = {
    "AL", "DE", "HI", "ID", "IL", "IN", "LA", "MA", "ME", "MO", "MS",
    "NE", "OH", "OK", "OR", "PA",
}


def _match_state(text: str) -> str | None:
    """State name/code match, ignoring country mentions."""
    low = text.lower()
    # DC before state names: "Washington, DC" must not read as Washington state.
    if re.search(r"\bd\.?c\.?\b|district of columbia", low):
        return "DC"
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


# Country phrases stripped before state-matching a job location —
# "Arlington, Virginia, United States" must yield VA, not "US".
_COUNTRY_RE = re.compile(
    r"\b(united states of america|united states|u\.s\.a?\.?|usa|america)\b",
    re.I,
)


def _location_state(location: str) -> str | None:
    """US state named in a job location, or None when unspecified."""
    return _match_state(_COUNTRY_RE.sub(" ", location))


def _state_in(text: str) -> str | None:
    """Return the canonical state code found in text, or 'US'/'?'."""
    low = text.lower()
    # Unrestricted remote markers win over state names.
    if re.search(r"\b(united states|usa|u\.s\.a?\.?|remote\s*-?\s*us)\b", low):
        return "US"
    return _match_state(text)


# Structured targeting sections emitted by the profile UI, e.g.
#   Remote: US; New York
#   Hybrid: TX — Dallas, Plano; Colorado — Denver
#   In-Person: CA — San Francisco
# Lines without a recognized header are parsed with the legacy rules.
_SECTION_RE = re.compile(
    r"^\s*(remote|hybrid|in[-\s]?person|onsite|on[-\s]?site)\s*[:：]\s*(.*)$",
    re.I,
)
# Item meaning "remote anywhere in the US" inside a Remote section.
_REMOTE_ANY_RE = re.compile(
    r"(?:remote\s*)?(?:[-–—:]?\s*)(?:us|usa|u\.s\.?a?\.?|united states|"
    r"nationwide|us[-\s]?wide|anywhere(?:\s+in\s+(?:the\s+)?(?:us|usa|united states))?)",
    re.I,
)
# Separators between a state/region and its city list inside an item.
_REGION_SEP_RE = re.compile(r"\s+[—–]\s+|\s+-\s+|\s*:\s*")


def _add_state(state: str | None, geo: GeoFilter, *, remote: bool) -> None:
    if not state or state == "US":
        return
    (geo.remote_states if remote else geo.states).add(state)


def _add_place(text: str, geo: GeoFilter) -> None:
    words = [w for w in re.split(r"\s+", text.lower()) if w]
    while words and words[0] in _PLACE_STOPWORDS:
        words.pop(0)
    phrase = " ".join(words).strip(" -–—")
    if phrase and phrase not in _PLACE_STOPWORDS and len(phrase) >= 3:
        geo.places.add(phrase)


def _strip_state(text: str, code: str) -> str:
    """Remove the state name/code mention, leaving place words."""
    out = re.sub(
        rf"\b{re.escape(_STATE_CODES[code])}\b", " ", text, flags=re.I
    )
    # Ambiguous codes (IN/OR/ME…) only strip as uppercase standalone tokens.
    flags = 0 if code in _AMBIGUOUS_CODES else re.I
    return re.sub(rf"(?<![A-Za-z]){code}(?![A-Za-z])", " ", out, flags=flags)


def _add_region(item: str, geo: GeoFilter, *, remote: bool) -> None:
    """Parse one entry inside a structured section.

    Forms: ``US`` (remote only), ``TX`` / ``Texas``, ``TX — Dallas, Plano``,
    ``Dallas, TX``, or a bare place phrase.
    """
    s = item.strip().strip(" \t-–—:：")
    if not s:
        return
    if remote and _REMOTE_ANY_RE.fullmatch(s):
        geo.remote_any = True
        return
    # "State — City, City" / "State: City" / "State - City"
    parts = _REGION_SEP_RE.split(s, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        head, tail = parts[0].strip(), parts[1].strip()
        state = _state_in(head)
        if state is None and "," not in tail:
            # Reversed form: "San Francisco — CA".
            tail_state = _state_in(tail)
            if tail_state not in (None, "US"):
                state, head, tail = tail_state, tail, head
        _add_state(state, geo, remote=remote)
        if state:
            _add_place(_strip_state(head, state), geo)
        else:
            _add_place(head, geo)
        for city in tail.split(","):
            _add_place(city, geo)
        return
    comps = [c.strip() for c in s.split(",") if c.strip()]
    if len(comps) > 1:
        tail_state = _state_in(comps[-1])
        heads_have_state = any(
            _state_in(c) not in (None, "US") for c in comps[:-1]
        )
        if tail_state not in (None, "US") and not heads_have_state:
            # "City, ST" or "City1, City2, ST"
            _add_state(tail_state, geo, remote=remote)
            for c in comps[:-1]:
                _add_place(c, geo)
            return
        # "TX, CA" or unrecognized mix — each component is its own entry.
        for c in comps:
            _add_region(c, geo, remote=remote)
        return
    state = _state_in(s)
    if state == "US":
        if remote:
            geo.remote_any = True
        return
    if state:
        _add_state(state, geo, remote=remote)
        leftover = _strip_state(s, state)
        if leftover.strip(" ,"):
            _add_place(leftover, geo)
    else:
        _add_place(s, geo)


def _parse_legacy(text: str, geo: GeoFilter) -> None:
    """Free-text fallback: states anywhere + place phrases per segment."""
    low = text.lower()
    for code, name in _STATE_CODES.items():
        if re.search(rf"\b{re.escape(name)}\b", low) or re.search(
            rf"\b{code.lower()}\b", low
        ):
            geo.states.add(code)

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


def parse_target_locations(text: str | None) -> GeoFilter:
    """Extract allowed states + place phrases from target locations.

    Structured ``Remote:`` / ``Hybrid:`` / ``In-Person:`` section lines feed
    remote_states vs onsite states separately; everything else uses the
    legacy free-text rules.
    """
    geo = GeoFilter()
    if not text:
        geo.remote_any = True  # no target → don't restrict remote
        return geo

    has_sections = False
    legacy_lines: list[str] = []
    for line in text.splitlines():
        m = _SECTION_RE.match(line)
        if m:
            has_sections = True
            kind = re.sub(r"[-\s]", "", m.group(1).lower())
            remote = kind == "remote"
            for item in re.split(r"[;\n]+", m.group(2)):
                _add_region(item, geo, remote=remote)
        else:
            legacy_lines.append(line)
    legacy_text = "\n".join(legacy_lines).strip()
    if legacy_text:
        _parse_legacy(legacy_text, geo)
        if _REMOTE_RE.search(legacy_text) and _UNRESTRICTED_RE.search(legacy_text):
            geo.remote_any = True

    if has_sections:
        # Only fall back to "any remote" when the user targeted nothing.
        if not (geo.states or geo.places or geo.remote_states):
            geo.remote_any = True
    else:
        # Legacy free text: states imply their remote jobs too, and an
        # empty state set meant unrestricted remote ("Remote - US").
        geo.remote_states |= geo.states
        geo.remote_any = not geo.states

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
        # State-named remote: passes when the state is targeted for remote
        # (or onsite — remote in a target state is a superset), or when the
        # profile allows remote anywhere in the US.
        return geo.remote_any or state in (geo.remote_states | geo.states)
    # A bare place substring only counts when the location doesn't name a
    # different US state — "Arlington, Virginia" must not match the DFW
    # place "Arlington" (TX). State-ambiguous locations still match freely.
    loc_state = _location_state(location)
    for place in geo.places:
        if place in loc and (loc_state is None or loc_state in geo.states):
            return True
    state = _state_in(location)
    return state is not None and state in geo.states
