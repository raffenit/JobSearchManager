"""Seniority/level extraction from job titles.

Display + future level-fit signal: "VP" and "Senior Engineer" are very
different jobs even when the domain text matches. Levels are ordered for
comparison; parse returns the highest-confidence level found.
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Level:
    key: str
    label: str
    rank: int  # higher = more senior


LEVELS = [
    Level("intern", "Intern", 0),
    Level("junior", "Junior", 1),
    Level("mid", "Mid", 2),
    Level("senior", "Senior", 3),
    Level("staff", "Staff/Principal", 4),
    Level("manager", "Manager", 5),
    Level("director", "Director", 6),
    Level("vp", "VP", 7),
    Level("c_level", "C-Level", 8),
]
_BY_KEY = {lv.key: lv for lv in LEVELS}

# Checked in seniority order — first match wins so "Senior Director"
# resolves to director, "VP Engineering" to vp, etc.
_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("c_level", re.compile(r"\b(chief|ceo|cto|cfo|cio|cmo|coo|cpo|svp|evp)\b", re.I)),
    ("vp", re.compile(r"\b(vp|vice president|svp)\b", re.I)),
    ("director", re.compile(r"\b(director|head of|gm\b|general manager)\b", re.I)),
    ("manager", re.compile(r"\b(manager|mgr\.?|supervisor)\b", re.I)),
    ("staff", re.compile(r"\b(staff|principal|distinguished|fellow|architect)\b", re.I)),
    ("senior", re.compile(r"\b(senior|sr\.?|iii|iv|lead|principal engineer)\b", re.I)),
    ("junior", re.compile(r"\b(junior|jr\.?|associate|entry[- ]level|new grad)\b", re.I)),
    ("intern", re.compile(r"\b(intern|internship|co-?op|trainee|apprentice)\b", re.I)),
]


def parse_level(title: str | None) -> Level | None:
    """Highest-seniority level signaled by the title, or None if unclear."""
    if not title:
        return None
    for key, pattern in _PATTERNS:
        if pattern.search(title):
            return _BY_KEY[key]
    return _BY_KEY["mid"] if title.strip() else None
