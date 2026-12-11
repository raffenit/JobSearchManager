"""Extract plain text from uploaded resume files.

Supported: .txt/.md (raw), .pdf (pypdf), .docx (zip + word/document.xml).
Returns stripped text; raises ValueError for unsupported types or
unreadable content so the API can return a clean 422.
"""

import io
import re
import zipfile
from html import unescape

_MAX_CHARS = 200_000


def extract_resume_text(filename: str, data: bytes) -> str:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext in ("txt", "md", "text"):
        text = data.decode("utf-8", errors="replace")
    elif ext == "pdf":
        text = _pdf_text(data)
    elif ext == "docx":
        text = _docx_text(data)
    else:
        raise ValueError(
            f"unsupported file type '.{ext or '?'}' — use .pdf, .docx, .txt, or .md"
        )
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        raise ValueError("could not extract any text from the file")
    return text[:_MAX_CHARS]


# Lines that carry zero job-requirement signal when comparing a resume to a
# posting — contact details, portfolio URLs, and boilerplate closers.
_CONTACT_LINE_RE = re.compile(
    r"^\s*(?:"
    r"[\w.+-]+@[\w-]+\.[\w.]+"  # email
    r"|(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}"  # phone
    r"|(?:https?://|www\.)\S+"  # URLs (linkedin, portfolio, github)
    r"|linkedin\.com/\S*"
    r"|[\w-]+\.(?:com|ee|io|dev|me|co|net|org|so)/\S*"  # bare domains: linktr.ee/x
    r")\s*$",
    re.IGNORECASE,
)
_CLOSER_RE = re.compile(
    r"references?\s+(?:are\s+)?available\s+upon\s+request|"
    r"references?\s*:",
    re.IGNORECASE,
)


_SEGMENT_SPLIT_RE = re.compile(r"\s*[|•·▪◦]\s*")
_BULLET_RE = re.compile(r"^\s*(?:[-*•·▪◦]|\d+[.)])\s")

# Employment/education date ranges — postings never contain the candidate's
# dates, so they're pure noise for similarity.
_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
_DATE_RANGE_RE = re.compile(
    rf"{_MONTH}\s+\d{{4}}\s*(?:[–—-]|to)\s*"
    rf"(?:{_MONTH}\s+\d{{4}}|present|current)",
    re.IGNORECASE,
)
_YEAR_RANGE_RE = re.compile(
    r"\b(?:19|20)\d{2}\s*[–—-]\s*(?:(?:19|20)\d{2}|present|current)\b",
    re.IGNORECASE,
)
_DATE_ONLY_RE = re.compile(
    rf"^\s*(?:{_MONTH}\s+\d{{4}}|(?:19|20)\d{{2}})\s*$", re.IGNORECASE
)

# "City, ST" location segments and standalone place lines.
_CITY_STATE_RE = re.compile(r"^[A-Z][A-Za-z .''-]{1,50},\s*[A-Z]{2}\s*$")
_PLACE_LINE_RE = re.compile(
    r"^\s*[A-Z][A-Za-z\s-]{2,40}"
    r"(?:Metroplex|Metro(?:politan)?\s+Area|Greater\s+\w+\s+Area|Area)\s*$"
)

# Section headers carry layout, not content.
_HEADER_WORDS = {
    "summary", "objective", "profile", "professional summary",
    "professional experience", "work experience", "experience", "employment",
    "education", "skills", "technical skills", "skills summary",
    "core competencies", "competencies", "expertise", "technical expertise",
    "certifications", "licenses", "awards", "honors", "publications",
    "research", "references", "leadership", "volunteer", "activities",
    "interests", "languages", "training", "projects", "selected projects",
}

# Org-ish markers — a *segment* containing one is an employer/institution,
# which never appears in a job posting's requirements text.
_ORG_RE = re.compile(
    r"\b(?:university|institute|inc\.?|llc|corp(?:oration)?|laborator(?:y|ies)|"
    r"hospital|clinic|health\s?care|biosciences?|therapeutics?|"
    r"diagnostics?|compan(?:y|ies)|co\.|group|partners|ventures|"
    r"center|centre|foundation|association|academy|school|college|"
    r"county|city\s+of|state\s+of|department|municipal|"
    r"tech\b|hoa\b|(?-i:\bUT\s+[A-Z]))\b"
    r"|@",
    re.IGNORECASE,
)


def _is_contact_segment(seg: str) -> bool:
    seg = seg.strip(" -–—:;,.|")
    return bool(seg) and bool(_CONTACT_LINE_RE.match(seg))


def _is_header_line(line: str) -> bool:
    stripped = line.strip().rstrip(":").strip().lower()
    if stripped in _HEADER_WORDS:
        return True
    letters = [c for c in line if c.isalpha()]
    return (
        4 <= len(letters)
        and sum(c.isupper() for c in letters) / len(letters) > 0.8
        and len(line.strip()) <= 60
    )


def _clean_meta_line(line: str) -> str | None:
    """Strip date/location/org segments from non-bullet meta lines.

    Resume meta lines look like "Org • Role • City, ST • dates". Job
    postings contain none of those, so only content-bearing segments
    (role titles, project names) survive.
    """
    line = _DATE_RANGE_RE.sub("", line)
    line = _YEAR_RANGE_RE.sub("", line)
    kept = []
    for seg in _SEGMENT_SPLIT_RE.split(line):
        seg = seg.strip(" -–—:;,.•|")
        if (
            not seg
            or _is_contact_segment(seg)
            or _DATE_ONLY_RE.match(seg)
            or _CITY_STATE_RE.match(seg)
            or _ORG_RE.search(seg)
        ):
            continue
        kept.append(seg)
    if not kept:
        return None
    return " • ".join(kept)


def clean_resume_text(text: str | None) -> str:
    """Strip non-signal text before resume↔job comparison.

    Removes contact details, section headers, employment dates, location
    tags, and employer/institution names — none of which appear in a job
    posting's requirements. Conservative: only *meta* lines (non-bullet)
    get segment-level stripping; bullet content is preserved verbatim
    aside from embedded date ranges.
    """
    if not text:
        return ""
    kept: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or _CLOSER_RE.search(line):
            continue
        if _BULLET_RE.match(line):
            cleaned = _YEAR_RANGE_RE.sub("", _DATE_RANGE_RE.sub("", line)).strip()
            if cleaned:
                kept.append(cleaned)
            continue
        if _is_header_line(line) or _PLACE_LINE_RE.match(line):
            continue
        cleaned = _clean_meta_line(line)
        if cleaned:
            kept.append(cleaned)
    return "\n".join(kept).strip()


def _pdf_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - dep is declared
        raise ValueError("PDF support unavailable (pypdf not installed)") from exc
    reader = PdfReader(io.BytesIO(data))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _docx_text(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            xml = zf.read("word/document.xml").decode("utf-8", errors="replace")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise ValueError("could not read .docx file") from exc
    # Paragraph boundaries → newlines, then drop all markup.
    xml = xml.replace("</w:p>", "\n").replace("<w:br/>", "\n")
    return unescape(re.sub(r"<[^>]+>", "", xml))
