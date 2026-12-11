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
    r")\s*$",
    re.IGNORECASE,
)
_CLOSER_RE = re.compile(
    r"references?\s+(?:are\s+)?available\s+upon\s+request|"
    r"references?\s*:",
    re.IGNORECASE,
)


_SEGMENT_SPLIT_RE = re.compile(r"\s*[|•·▪◦]\s*|\s{2,}")


def _is_contact_segment(seg: str) -> bool:
    seg = seg.strip(" -–—:;,.")
    return bool(seg) and bool(_CONTACT_LINE_RE.match(seg))


def clean_resume_text(text: str | None) -> str:
    """Strip contact/boilerplate before resume↔job comparison.

    Conservative by design: contact headers often pack email | phone |
    LinkedIn onto one line, so lines are split on separators and only
    pure-contact segments are dropped — a bullet mentioning a URL stays.
    Name lines and summaries stay: a name is a handful of tokens in an
    ~8000-char doc, and over-stripping risks removing real content.
    """
    if not text:
        return ""
    kept: list[str] = []
    for line in text.splitlines():
        if not line.strip() or _CLOSER_RE.search(line):
            continue
        segments = [s for s in _SEGMENT_SPLIT_RE.split(line) if s.strip()]
        if segments and all(_is_contact_segment(s) for s in segments):
            continue  # pure contact line
        # Mixed line (e.g. "Name | email | phone"): drop contact segments.
        kept.append(
            " | ".join(s.strip() for s in segments if not _is_contact_segment(s)).strip(" |")
        )
    return "\n".join(s for s in kept if s).strip()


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
