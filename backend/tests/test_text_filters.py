"""Property-based and regression tests for job-listing & resume text filters."""

from hypothesis import given, strategies as st

from app.services.jobsources.jobtext import core_text
from app.services.jobsources.scoring import match_score
from app.services.resume import clean_resume_text


_SECTIONS = [
    ("drop", "About Us\nWe are a fast-growing company with ping-pong tables."),
    (
        "drop",
        "Compensation & Benefits\nMedical, dental, vision, 401k match, unlimited PTO.",
    ),
    (
        "keep",
        "Responsibilities\nBuild clinical genomics pipelines in Python and SQL.",
    ),
    (
        "keep",
        "Required Qualifications\n5+ years bioinformatics, machine learning, and AWS.",
    ),
    (
        "drop",
        "Equal Employment Opportunity\nAcme is an Equal Opportunity Employer without regard to race.",
    ),
]


class TestCoreTextProperties:
    @given(order=st.permutations(range(len(_SECTIONS))))
    def test_section_filtering_is_order_independent(self, order: list[int]) -> None:
        """Permuting section order never drops job content or keeps boilerplate."""
        desc = "\n\n".join(_SECTIONS[i][1] for i in order)
        core = core_text(desc)
        assert "clinical genomics pipelines" in core
        assert "bioinformatics, machine learning" in core
        assert "ping-pong tables" not in core
        assert "401k match" not in core
        assert "Equal Opportunity Employer" not in core

    @given(text=st.text(min_size=0, max_size=300))
    def test_idempotent_and_non_empty_fallback(self, text: str) -> None:
        once = core_text(text)
        assert core_text(once) == once
        if text.strip():
            assert once != ""

    def test_inline_eeo_does_not_truncate_later_qualifications(self) -> None:
        desc = (
            "Senior Data Scientist\n"
            "Acme is an Equal Opportunity Employer.\n\n"
            "Required Qualifications\n"
            "- PhD or MS in Biostatistics\n"
            "- Python, R, survival analysis\n"
        )
        core = core_text(desc)
        assert "Equal Opportunity Employer" not in core
        assert "Senior Data Scientist" in core
        assert "Biostatistics" in core
        assert "survival analysis" in core

    def test_duty_sentences_and_short_role_headings_survive(self) -> None:
        desc = (
            "About Us\n"
            "We build great things.\n\n"
            "Overview\n"
            "Pay vendors and reconcile accounts weekly.\n"
            "Build financial reporting models in Python.\n\n"
            "About Role\n"
            "Partner with clinical ops.\n"
        )
        core = core_text(desc)
        assert "We build great things" not in core
        assert "Pay vendors and reconcile accounts weekly." in core
        assert "Build financial reporting models in Python." in core
        assert "Partner with clinical ops." in core

    def test_compound_headings_and_team_company_names(self) -> None:
        desc = (
            "About Team Rubicon\n"
            "We are a veteran-led humanitarian org.\n\n"
            "Responsibilities and Qualifications\n"
            "Build Python ETL pipelines and SQL dashboards.\n\n"
            "Benefits and Compensation\n"
            "Medical, dental, vision, 401k.\n"
        )
        core = core_text(desc)
        assert "humanitarian org" not in core
        assert "Medical, dental" not in core
        assert "Python ETL pipelines" in core

    def test_keyword_match_score_ignores_job_boilerplate(self) -> None:
        resume = "Senior data scientist skilled in python, genomics, bioinformatics, kubernetes."
        base_job = (
            "Responsibilities\n"
            "Build python genomics and bioinformatics workflows on kubernetes.\n"
        )
        padded_job = (
            "About Us\n"
            "We offer ergonomic chairs, catered lunches, commuter stipends, and retreats.\n\n"
            + base_job
            + "\nBenefits & Perks\n"
            "Comprehensive dental, vision, sabbatical, wellness stipends, parental leave.\n"
        )
        assert match_score(padded_job, resume) == match_score(base_job, resume)


class TestCleanResumeProperties:
    def test_preserves_domain_titles_skills_and_prose_summaries(self) -> None:
        raw = (
            "Jane Doe\n"
            "jane@example.com | 555-123-4567\n"
            "Senior Healthcare & Diagnostics Data Scientist\n"
            "Clinical Laboratory & Biosciences Analytics\n"
            "PYTHON, SQL, R, AWS, GCP\n"
            "SUMMARY\n"
            "Data scientist with 8 years partnering with university hospital clinics "
            "to deploy clinical diagnostics and therapeutics models in production.\n"
            "EXPERIENCE\n"
            "Lead Scientist • Acme Corp • Dallas, TX • Jan 2021 – Present\n"
            "- Built genomics ETL pipelines\n"
        )
        clean = clean_resume_text(raw)
        assert "Senior Healthcare & Diagnostics Data Scientist" in clean
        assert "Clinical Laboratory & Biosciences Analytics" in clean
        assert "PYTHON, SQL, R, AWS, GCP" in clean
        assert "clinical diagnostics and therapeutics models" in clean
        assert "Lead Scientist" in clean
        assert "Built genomics ETL pipelines" in clean
        assert "jane@example.com" not in clean
        assert "Acme Corp" not in clean
        assert "Dallas, TX" not in clean
        assert "Jan 2021" not in clean
        assert "EXPERIENCE" not in clean

    @given(text=st.text(min_size=0, max_size=300))
    def test_idempotent(self, text: str) -> None:
        once = clean_resume_text(text)
        assert clean_resume_text(once) == once
