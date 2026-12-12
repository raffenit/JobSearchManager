---
description: Property-based regression workflow with Hypothesis for filters, parsers, and linking
globs:
  - "backend/app/services/**"
  - "backend/tests/**"
alwaysApply: false
trigger: glob
---

# Property-based regression workflow (Hypothesis)

Use this workflow whenever fixing a bug or changing rules in heuristics, filters, parsers, scoring, or thread-linking (`services/gmail/`, `services/jobsources/`). Single-example tests only prove one phrasing; properties catch whole classes of silent drops and mis-links.

## Steps

1. **State the invariant first** — write down what must always hold before editing code (e.g. *"a confirmation email for a second role at an already-tracked company creates a second `Application`"* or *"explicit application confirmations never score `<= 0` even with bulk headers"*).
2. **Write the Hypothesis property** — add it to `backend/tests/test_properties.py` or `backend/tests/test_gmail_properties.py`, varying sender domains, headers, subject phrasings, and existing DB state.
3. **Run `pytest` and confirm it fails** — read Hypothesis's shrunk minimal counterexample to verify the root cause (and spot sibling edge cases).
4. **Fix the implementation, not the invariant** — keep the property intact and run the full `pytest` suite to confirm no precision/anti-noise regressions.
