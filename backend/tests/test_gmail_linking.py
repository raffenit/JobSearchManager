from app.models import Application
from app.services.gmail.linking import suggest_application


def _app(app_id: int, company: str) -> Application:
    return Application(id=app_id, company=company, role="Engineer")


class TestSuggestApplication:
    def test_domain_label_matches_company(self) -> None:
        apps = [_app(1, "Acme Corp")]
        assert suggest_application("recruiter@acme.com", "Hello", "", apps) == 1

    def test_company_name_in_subject(self) -> None:
        apps = [_app(2, "Beta Inc")]
        assert suggest_application("recruiter@gmail.com", "Interview at Beta", "", apps) == 2

    def test_ambiguous_match_returns_none(self) -> None:
        apps = [_app(1, "Acme"), _app(2, "Acme Labs")]
        # Both companies share the "acme" domain label → ambiguous → no link.
        assert suggest_application("recruiter@acme.com", "Hello", "", apps) is None

    def test_no_match_returns_none(self) -> None:
        apps = [_app(1, "Acme Corp")]
        assert suggest_application("random@other.com", "Hello there", "", apps) is None
