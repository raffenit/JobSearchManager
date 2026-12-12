"""Role/domain keyword filter tests."""

from hypothesis import given, strategies as st

from app.services.jobsources.role import (
    is_excluded_title,
    parse_excluded_keywords,
    parse_role_keywords,
    role_match,
)

KEYWORDS = (
    "medical device development, medical informatics, medical image analysis, "
    "medical data management/analysis, data science, scientist"
)


def _rf():
    return parse_role_keywords(KEYWORDS)


class TestParse:
    def test_phrases_and_tokens(self) -> None:
        rf = _rf()
        assert rf.phrases
        assert "medical" in rf.tokens and "science" in rf.tokens

    def test_empty_config(self) -> None:
        rf = parse_role_keywords(None)
        assert role_match("Anything", rf) is None


class TestRoleMatch:
    def test_full_phrase_hits(self) -> None:
        rf = _rf()
        assert role_match("Senior Medical Device Engineer", rf) is True
        assert role_match("Data Scientist", rf) is True
        assert role_match("Staff Research Scientist", rf) is True

    def test_prefix_tolerant(self) -> None:
        rf = _rf()
        # "science" keyword token prefix-matches "scientist" in title.
        assert role_match("Principal Data Scientist - Oncology", rf) is True

    def test_two_token_hits(self) -> None:
        rf = _rf()
        # "medical" + "data" both appear — enough without a full phrase.
        assert role_match("Medical Data Analyst", rf) is True

    def test_single_token_is_borderline(self) -> None:
        rf = _rf()
        # Only "data" hits — not enough for deterministic keep.
        assert role_match("Data Analyst", rf) is False
        # "scientist" is a standalone keyword phrase — full-phrase hit.
        assert role_match("Research Scientist", rf) is True

    def test_fuzzy_variants(self) -> None:
        rf = _rf()
        # Word-form variants the exact word wouldn't catch.
        assert role_match("Senior Medical Informatician", rf) is True
        assert role_match("Image Analytics Engineer - Medical", rf) is True

    def test_unrelated_rejected(self) -> None:
        rf = _rf()
        assert role_match("Account Executive", rf) is False
        assert role_match("Software Engineer", rf) is False

    def test_no_title_rejected(self) -> None:
        rf = _rf()
        assert role_match(None, rf) is False
        assert role_match("", rf) is False


class TestTitleWordNoise:
    KEYWORDS = (
        "data science, data scientist, scientist, lab director, "
        "laboratory director, lab systems, project manager, medical writing"
    )

    def test_seniority_words_dont_inflate_fallback(self) -> None:
        rf = parse_role_keywords(self.KEYWORDS)
        # "medical" isn't even a keyword here, but "director" + a domain
        # token must not count — director is a title word.
        assert role_match("Senior Medical Director", rf) is False
        assert role_match("Director, Talent Management", rf) is False

    def test_domain_bigram_still_matches(self) -> None:
        rf = parse_role_keywords(self.KEYWORDS)
        assert role_match("Lab Systems Engineer", rf) is True
        assert role_match("Senior Project Manager, Diagnostic Products", rf) is True
        assert role_match("Sr. Laboratory Director, Early Detection", rf) is True


class TestExcludedKeywords:
    def test_exact_and_inflected_matches(self) -> None:
        excluded = parse_excluded_keywords("intern, sales, nurse, call center, rn")
        assert is_excluded_title("Software Engineering Intern", excluded) is True
        assert is_excluded_title("Summer Interns - Lab", excluded) is True
        assert is_excluded_title("Enterprise Sales Representative", excluded) is True
        assert is_excluded_title("Registered Nurses (RN)", excluded) is True
        assert is_excluded_title("Call Center Supervisor", excluded) is True

    def test_does_not_overmatch_unrelated_prefixes(self) -> None:
        excluded = parse_excluded_keywords("intern, rn, sale")
        assert is_excluded_title("Internal Systems Engineer", excluded) is False
        assert is_excluded_title("Machine Learning Scientist", excluded) is False
        assert is_excluded_title("Salesforce Developer", excluded) is False

    def test_symbol_and_short_language_tokens(self) -> None:
        excluded = parse_excluded_keywords("C++ Engineer, C#, Security+, sales")
        assert is_excluded_title("Senior C++ Engineer", excluded) is True
        assert is_excluded_title("Senior Software Engineer", excluded) is False
        assert is_excluded_title("Backend C# Developer", excluded) is True
        assert is_excluded_title("Backend Python Developer", excluded) is False
        assert is_excluded_title("Sales+Marketing Manager", excluded) is True
        assert is_excluded_title("CompTIA Security+ Analyst", excluded) is True
        assert is_excluded_title("Cloud Security Engineer", excluded) is False

    @given(title=st.text(min_size=0, max_size=80))
    def test_empty_blacklist_never_excludes(self, title: str) -> None:
        assert is_excluded_title(title, parse_excluded_keywords(None)) is False
        assert is_excluded_title(title, parse_excluded_keywords("  , ; \n ")) is False

    @given(
        kw=st.sampled_from(["intern", "sales", "nurse", "clearance", "technician", "pharmacist"]),
        prefix=st.sampled_from(["", "Senior ", "Lead ", "Staff "]),
        suffix=st.sampled_from(["", " - Remote", " (Dallas)", " II"]),
    )
    def test_blacklisted_word_in_title_always_excluded(
        self, kw: str, prefix: str, suffix: str
    ) -> None:
        excluded = parse_excluded_keywords(kw.upper())
        assert is_excluded_title(f"{prefix}{kw}{suffix}", excluded) is True

