"""Load `{placeholder}` prompt templates from the repo-root prompts/ dir.

Path resolution covers both layouts: a source checkout (backend/app/… →
repo root) and the Docker image (/srv/app/… → /srv). PROMPTS_DIR env
overrides for anything else.
"""

import os
from pathlib import Path


def _prompts_dir() -> Path:
    env = os.environ.get("PROMPTS_DIR")
    if env:
        return Path(env)
    here = Path(__file__).resolve()
    for depth in (4, 3):  # repo checkout, then docker image layout
        candidate = here.parents[depth] / "prompts"
        if candidate.is_dir():
            return candidate
    return here.parents[3] / "prompts"  # last resort; load_prompt will 404 clearly


def load_prompt(name: str) -> str:
    """Raw template text for `name` (with or without .md)."""
    filename = name if name.endswith(".md") else f"{name}.md"
    path = _prompts_dir() / filename
    if not path.is_file():
        raise FileNotFoundError(f"prompt template not found: {path}")
    return path.read_text(encoding="utf-8")


def render_prompt(name: str, **fields: str) -> str:
    """Template with `{placeholder}` fields substituted."""
    text = load_prompt(name)
    for key, value in fields.items():
        text = text.replace("{" + key + "}", value)
    return text
