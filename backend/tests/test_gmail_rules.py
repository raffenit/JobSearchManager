from app.models import MailSource
from app.services.gmail.rules import (
    classify_sender,
    is_job_related,
    normalize_company_name,
    sender_domain_labels,
)


class TestClassifySender:
    def test_known_board_domains(self) -> None:
        assert classify_sender("jobs@indeed.com") == MailSource.INDEED_ALERT
        assert classify_sender("messages-noreply@linkedin.com") == MailSource.LINKEDIN_ALERT

    def test_ats_domains_and_subdomains(self) -> None:
        assert classify_sender("no-reply@acme.greenhouse.io") == MailSource.ATS
        assert classify_sender("noreply@acme.wd5.myworkdayjobs.com") == MailSource.ATS

    def test_unknown_sender_is_other(self) -> None:
        assert classify_sender("friend@gmail.com") == MailSource.OTHER
        assert classify_sender("not-an-email") == MailSource.OTHER


class TestIsJobRelated:
    def test_board_domain_always_related(self) -> None:
        assert is_job_related("jobs@indeed.com", "Your weekly digest", "")

    def test_generic_sender_needs_keyword(self) -> None:
        assert is_job_related("recruiter@gmail.com", "Interview next Tuesday", "")
        assert is_job_related("hr@startup.io", "", "thanks for applying, moving forward")
        assert not is_job_related("mom@gmail.com", "dinner friday?", "see you at 7")


class TestNormalizeCompanyName:
    def test_strips_legal_suffixes_and_punctuation(self) -> None:
        assert normalize_company_name("Acme Corp., Inc.") == "acme"
        assert normalize_company_name("Beta LLC") == "beta"
        assert normalize_company_name("Gamma & Sons Ltd") == "gamma sons"


class TestSenderDomainLabels:
    def test_extracts_company_label(self) -> None:
        assert sender_domain_labels("recruiter@acme.com") == {"acme"}
        assert sender_domain_labels("noreply@mail.acme.co.uk") >= {"acme"}
        assert sender_domain_labels("friend@gmail.com") == {"gmail"}
