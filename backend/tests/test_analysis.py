"""Match-analysis tests — LLM calls mocked, no network."""

import json

import pytest
from sqlmodel import Session, select

from app.models import Application, JobListing, UserProfile
from app.services.ai import analysis


def _app(session: Session, **kwargs) -> Application:
    fields = {"company": "Acme", "role": "SWE", "url": "https://x/jobs/1", **kwargs}
    app = Application(**fields)
    session.add(app)
    session.commit()
    session.refresh(app)
    return app


def _profile(session: Session, resume_text: str = "Python, FDA experience") -> None:
    session.add(UserProfile(email="a@b.c", resume_text=resume_text))
    session.commit()


class TestExtractJson:
    def test_plain(self) -> None:
        assert analysis._extract_json('{"a": 1}') == {"a": 1}

    def test_fenced(self) -> None:
        assert analysis._extract_json('```json\n{"a": 1}\n```') == {"a": 1}

    def test_trailing_garbage(self) -> None:
        assert analysis._extract_json('{"a": 1} hope this helps') == {"a": 1}

    def test_no_json(self) -> None:
        assert analysis._extract_json("no json here") is None


class TestAnalyzeApplication:
    def test_done_merges_verdicts(self, session: Session, monkeypatch) -> None:
        app = _app(session)
        _profile(session)
        session.add(
            JobListing(
                source="greenhouse",
                external_id="e1",
                title="SWE",
                company="Acme",
                url="https://x/jobs/1",
                application_id=app.id,
                description="Need Python and FDA quality systems.",
            )
        )
        session.commit()

        responses = iter(
            [
                json.dumps(
                    {
                        "requirements": [
                            {"text": "Python", "kind": "must_have", "category": "skill"},
                            {"text": "FDA", "kind": "must_have", "category": "domain"},
                        ]
                    }
                ),
                json.dumps(
                    {
                        "matches": [
                            {"index": 0, "verdict": "matched", "evidence": "Python"},
                            {"index": 1, "verdict": "partial", "evidence": "adjacent"},
                        ],
                        "resume_items": [{"text": "Python bullet", "verdict": "used"}],
                        "summary": "Decent fit.",
                    }
                ),
            ]
        )
        monkeypatch.setattr(analysis, "chat", lambda *a, **k: next(responses))

        analysis.analyze_application(app.id)

        session.expire_all()
        session.expire_all()
        result = session.get(Application, app.id).match_analysis
        assert result["status"] == "done"
        assert result["description_source"] == "listing"
        reqs = result["requirements"]
        assert reqs[0]["verdict"] == "matched"
        assert reqs[0]["evidence"] == "Python"
        assert reqs[1]["verdict"] == "partial"
        assert result["resume_items"][0]["verdict"] == "used"
        assert result["summary"] == "Decent fit."

    def test_fetches_description_when_no_listing(self, session: Session, monkeypatch) -> None:
        app = _app(session)
        _profile(session)
        monkeypatch.setattr(
            analysis, "fetch_posting_text", lambda url: "Fetched description body."
        )
        responses = iter(
            [
                json.dumps({"requirements": [{"text": "Go", "kind": "must_have", "category": "skill"}]}),
                json.dumps({"matches": [], "resume_items": [], "summary": "s"}),
            ]
        )
        monkeypatch.setattr(analysis, "chat", lambda *a, **k: next(responses))

        analysis.analyze_application(app.id)

        session.expire_all()
        result = session.get(Application, app.id).match_analysis
        assert result["status"] == "done"
        assert result["description_source"] == "fetch"

    def test_no_description_errors(self, session: Session, monkeypatch) -> None:
        app = _app(session, url=None)
        _profile(session)
        monkeypatch.setattr(analysis, "fetch_posting_text", lambda url: None)

        analysis.analyze_application(app.id)

        session.expire_all()
        result = session.get(Application, app.id).match_analysis
        assert result["status"] == "error"
        assert "no job description" in result["error"]

    def test_no_resume_errors(self, session: Session, monkeypatch) -> None:
        app = _app(session)
        _profile(session, resume_text="")
        session.add(
            JobListing(
                source="x", external_id="e", title="t", company="c",
                url="https://x/1", application_id=app.id, description="desc",
            )
        )
        session.commit()

        analysis.analyze_application(app.id)

        session.expire_all()
        result = session.get(Application, app.id).match_analysis
        assert result["status"] == "error"
        assert "resume" in result["error"]

    def test_llm_failure_sets_error_not_running(self, session: Session, monkeypatch) -> None:
        from app.services.ai import LLMError

        app = _app(session)
        _profile(session)
        session.add(
            JobListing(
                source="x", external_id="e", title="t", company="c",
                url="https://x/1", application_id=app.id, description="desc",
            )
        )
        session.commit()

        def boom(*a, **k):
            raise LLMError("all providers failed")

        monkeypatch.setattr(analysis, "chat", boom)
        analysis.analyze_application(app.id)

        session.expire_all()
        result = session.get(Application, app.id).match_analysis
        assert result["status"] == "error"

    def test_missing_verdict_defaults_to_missing(self, session: Session, monkeypatch) -> None:
        app = _app(session)
        _profile(session)
        session.add(
            JobListing(
                source="x", external_id="e", title="t", company="c",
                url="https://x/1", application_id=app.id, description="desc",
            )
        )
        session.commit()
        responses = iter(
            [
                json.dumps({"requirements": [{"text": "R", "kind": "must_have", "category": "skill"}]}),
                json.dumps({"matches": [], "resume_items": [], "summary": ""}),
            ]
        )
        monkeypatch.setattr(analysis, "chat", lambda *a, **k: next(responses))

        analysis.analyze_application(app.id)

        session.expire_all()
        result = session.get(Application, app.id).match_analysis
        assert result["requirements"][0]["verdict"] == "missing"
