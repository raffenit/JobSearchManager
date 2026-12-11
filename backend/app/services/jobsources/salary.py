"""Extract compensation ranges from job description text.

Postings express pay in many shapes — "$150,000 - $180,000",
"salary range of $125k to $165k", "Base: $90-110/hr". We look for
$-prefixed amounts on lines that also carry compensation context, or
clusters of 2+ amounts (an obvious min–max pair). Returns
(min, max, raw_text, period) or None.
"""

import re
from dataclasses import dataclass

_AMOUNT_RE = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)\s?([kK])?")
_CONTEXT_RE = re.compile(
    r"salary|compensation|pay range|base pay|base salary|\bOTE\b|"
    r"hourly|per hour|/hr|wage|remuneration|cash compensation",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SalaryRange:
    min: float
    max: float
    text: str  # raw matched snippet for display
    period: str  # "annual" | "hourly" | "unknown"


def _parse_amount(raw: str, k_suffix: str | None) -> float | None:
    try:
        value = float(raw.replace(",", ""))
    except ValueError:
        return None
    if k_suffix:
        value *= 1000
    return value


def _period_for(min_v: float, max_v: float, context: str) -> str:
    if re.search(r"hour|/hr|\bhr\b", context, re.IGNORECASE) or max_v < 500:
        return "hourly"
    if max_v >= 10000:
        return "annual"
    return "unknown"


def _amounts_in(segment: str) -> list[tuple[float, str]]:
    """All $ amounts in a segment as (value, raw_match)."""
    out = []
    for m in _AMOUNT_RE.finditer(segment):
        value = _parse_amount(m.group(1), m.group(2))
        if value is not None and value > 0:
            out.append((value, m.group(0)))
    return out


def extract_salary(text: str | None) -> SalaryRange | None:
    """Best-effort pay-range extraction; None when nothing plausible."""
    if not text:
        return None

    # Pass 1: lines carrying compensation context.
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or not _CONTEXT_RE.search(stripped):
            continue
        amounts = _amounts_in(stripped)
        # Amounts on the context line, plus the next line if it is pure
        # "$X - $Y" (common layout: label line, then the range).
        window = stripped
        if len(amounts) < 2:
            idx = text.find(stripped)
            if idx != -1:
                window += "\n" + text[idx + len(stripped): idx + len(stripped) + 200].split("\n\n")[0]
            amounts = _amounts_in(window)
        if len(amounts) >= 2:
            values = sorted(v for v, _ in amounts)
            return SalaryRange(
                min=values[0],
                max=values[-1],
                text=stripped[:160],
                period=_period_for(values[0], values[-1], stripped),
            )

    # Pass 2: any line with 2+ $ amounts forming a plausible range.
    for line in text.splitlines():
        stripped = line.strip()
        amounts = _amounts_in(stripped)
        if len(amounts) >= 2:
            values = sorted(v for v, _ in amounts)
            lo, hi = values[0], values[-1]
            # Plausible pay bounds — rejects things like "$5 copay, $20 fee".
            if 10000 <= lo <= hi <= 2_000_000:
                return SalaryRange(
                    min=lo,
                    max=hi,
                    text=stripped[:160],
                    period=_period_for(lo, hi, stripped),
                )
    return None
