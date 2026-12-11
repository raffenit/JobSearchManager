"""LLM second opinion for role/domain filtering.

Deterministic keyword matching (role.py) handles clear hits; postings it
rejects get one batched chat call per poll to rescue titles the keywords
can't parse ("Research Engineer" at a medtech company, etc.). Returns
None when unavailable or unparseable — callers keep the rule verdict.
"""

import json
import logging
import re

from app.services.ai.client import chat, llm_available
from app.services.ai.prompts import render_prompt

log = logging.getLogger(__name__)

_MAX_ITEMS = 60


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
    return bools if len(bools) == expected else None


def llm_role_filter(
    items: list[tuple[str, str]],  # (title, company)
    role_domains: str,
) -> list[bool] | None:
    """keep/drop verdict per item, or None when unavailable/unparseable."""
    if not items or not role_domains or not llm_available():
        return None
    batch = items[:_MAX_ITEMS]
    listing_lines = "\n".join(
        f"{i}. {title} @ {company}" for i, (title, company) in enumerate(batch)
    )
    prompt = render_prompt(
        "role-filter",
        domains=role_domains,
        listings=listing_lines,
    )
    try:
        text = chat(
            [{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=8000,
            timeout=60.0,
        )
    except Exception as exc:
        log.warning("role-filter LLM call failed: %s", exc)
        return None
    verdicts = _extract_bool_array(text, len(batch))
    if verdicts is None:
        log.warning("role-filter returned unparseable output: %.200s", text)
        return None
    return verdicts + [False] * (len(items) - len(batch))
