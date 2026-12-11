"""LLM second-opinion location filter for borderline postings.

The deterministic rules in location.py handle clear cases; this batches
the rejected non-remote locations through the chat provider chain once
per poll to rescue plausible matches the rules can't parse ("2 Locations",
odd metro names, etc.). Returns None when the LLM is unavailable or the
response can't be parsed — callers treat that as "keep the rule verdict".
"""

import json
import logging
import re
from typing import Any

from app.services.ai.client import chat, llm_available
from app.services.ai.prompts import render_prompt

log = logging.getLogger(__name__)

_MAX_LOCS = 60  # keep the prompt small; extras stay rejected


def _extract_bool_array(text: str, expected: int) -> list[bool] | None:
    cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    start = cleaned.find("[")
    if start == -1:
        return None
    try:
        data, _ = json.JSONDecoder().raw_decode(cleaned[start:])
    except json.JSONDecodeError:
        return None
    if not isinstance(data, list):
        return None
    bools = [bool(x) for x in data[:expected]]
    if len(bools) != expected:
        return None
    return bools


def llm_location_filter(
    locations: list[str], target_locations: str
) -> list[bool] | None:
    """keep/drop verdict per location, or None when unavailable/unparseable."""
    if not locations or not target_locations or not llm_available():
        return None
    batch = locations[:_MAX_LOCS]
    prompt = render_prompt(
        "location-filter",
        target=target_locations,
        locations=json.dumps(batch),
    )
    try:
        text = chat(
            [{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=8000,
            timeout=60.0,
        )
    except Exception as exc:
        log.warning("location-filter LLM call failed: %s", exc)
        return None
    verdicts = _extract_bool_array(text, len(batch))
    if verdicts is None:
        log.warning("location-filter returned unparseable output: %.200s", text)
        return None
    # Locations beyond the cap stay rejected.
    return verdicts + [False] * (len(locations) - len(batch))
