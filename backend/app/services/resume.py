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
