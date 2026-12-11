import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.services.resume import extract_resume_text


def _docx_bytes(text: str) -> bytes:
    xml = (
        '<?xml version="1.0"?><w:document xmlns:w="w"><w:body>'
        f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>Second line</w:t></w:r></w:p>"
        "</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", xml)
    return buf.getvalue()


class TestExtractResumeText:
    def test_plain_text_passthrough(self) -> None:
        assert extract_resume_text("resume.txt", b"Hello\nWorld") == "Hello\nWorld"

    def test_docx_extracts_text(self) -> None:
        text = extract_resume_text("resume.docx", _docx_bytes("Jane Doe"))
        assert "Jane Doe" in text
        assert "Second line" in text

    def test_unsupported_type_rejected(self) -> None:
        with pytest.raises(ValueError, match="unsupported"):
            extract_resume_text("resume.pages", b"whatever")

    def test_empty_extraction_rejected(self) -> None:
        with pytest.raises(ValueError, match="extract any text"):
            extract_resume_text("empty.txt", b"   \n  ")


class TestResumeEndpoints:
    def test_upload_requires_gmail(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "app.services.gmail.tokens.account_email", lambda: None
        )
        resp = client.post(
            "/api/profile/resume",
            files={"file": ("resume.txt", b"Jane Doe\nEngineer", "text/plain")},
        )
        assert resp.status_code == 422

    def test_upload_stores_text_and_serves_it(
        self,
        client: TestClient,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path,
    ) -> None:
        monkeypatch.setattr(
            "app.services.gmail.tokens.account_email", lambda: "me@test.com"
        )
        monkeypatch.setattr("app.api.profile._RESUME_DIR", tmp_path / "resumes")

        resp = client.post(
            "/api/profile/resume",
            files={"file": ("resume.txt", b"Jane Doe\nSenior Engineer", "text/plain")},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["resume_filename"] == "resume.txt"
        assert body["resume_uploaded_at"] is not None

        got = client.get("/api/profile/resume")
        assert got.status_code == 200
        assert got.json()["text"] == "Jane Doe\nSenior Engineer"

    def test_get_resume_404_without_profile(self, client: TestClient) -> None:
        assert client.get("/api/profile/resume").status_code == 404


class TestCleanResumeText:
    def test_strips_contact_and_closers(self) -> None:
        from app.services.resume import clean_resume_text

        raw = (
            "Jane Doe\n"
            "jane@example.com | 555-123-4567 | linkedin.com/in/jane\n"
            "Austin, TX\n\n"
            "Experience\n"
            "- Built Python pipelines at Acme\n\n"
            "References available upon request\n"
        )
        clean = clean_resume_text(raw)
        assert "jane@example.com" not in clean
        assert "555-123-4567" not in clean
        assert "linkedin.com" not in clean
        assert "References available" not in clean
        assert "Built Python pipelines" in clean
        assert "Jane Doe" in clean  # name line kept — too risky to detect

    def test_urls_inside_bullets_survive(self) -> None:
        from app.services.resume import clean_resume_text

        raw = "- Shipped https://github.com/me/project for internal tools\n"
        assert "github.com" in clean_resume_text(raw)

    def test_empty(self) -> None:
        from app.services.resume import clean_resume_text

        assert clean_resume_text(None) == ""
        assert clean_resume_text("") == ""


class TestResumeNoise:
    def test_dates_headers_orgs_removed(self) -> None:
        from app.services.resume import clean_resume_text

        raw = (
            "Jane Doe\n"
            "PROFESSIONAL EXPERIENCE\n"
            "Senior Engineer\n"
            "Acme Corporation • Jan 2020 – Present • Austin, TX\n"
            "• Built pipeline tooling in Python\n"
            "2019 – 2020\n"
        )
        clean = clean_resume_text(raw)
        assert "PROFESSIONAL EXPERIENCE" not in clean
        assert "Acme" not in clean
        assert "Austin, TX" not in clean
        assert "Jan 2020" not in clean
        assert "2019 – 2020" not in clean
        assert "Senior Engineer" in clean
        assert "Built pipeline tooling" in clean

    def test_meta_line_keeps_role_segment(self) -> None:
        from app.services.resume import clean_resume_text

        raw = "Graduate RA • Illinois Tech • Chicago, IL • Aug 2017 – May 2018\n"
        clean = clean_resume_text(raw)
        assert "Graduate RA" in clean
        assert "Illinois Tech" not in clean
        assert "Chicago" not in clean
        assert "Aug 2017" not in clean
