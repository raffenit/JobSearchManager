"""Property-based tests using Hypothesis for pure parsing and filtering logic."""

from hypothesis import given, strategies as st

from app.services.jobsources.htmltext import html_to_text
from app.services.jobsources.location import (
    _STATE_CODES,
    location_ok,
    parse_target_locations,
)
from app.services.jobsources.salary import extract_salary
from app.services.jobsources.seniority import LEVELS, parse_level

_VALID_LEVEL_KEYS = {lv.key for lv in LEVELS}
_ASCII_TEXT = st.text(alphabet=st.characters(min_codepoint=32, max_codepoint=126), max_size=80)
_US_STATE_CODE = st.sampled_from(sorted(_STATE_CODES.keys()))


class TestSalaryProperties:
    @given(st.text(max_size=300))
    def test_extract_salary_invariants_on_arbitrary_text(self, text: str) -> None:
        sal = extract_salary(text)
        if sal is not None:
            assert 0 < sal.min <= sal.max
            assert sal.period in {"annual", "hourly", "unknown"}
            assert len(sal.text) <= 160

    @given(
        a=st.integers(min_value=10_000, max_value=1_500_000),
        b=st.integers(min_value=10_000, max_value=1_500_000),
    )
    def test_annual_range_recovery_is_order_independent(self, a: int, b: int) -> None:
        sal = extract_salary(f"Salary range: ${a:,} - ${b:,}")
        assert sal is not None
        assert sal.min == min(a, b)
        assert sal.max == max(a, b)
        assert sal.period == "annual"

    @given(
        a=st.integers(min_value=15, max_value=250),
        b=st.integers(min_value=15, max_value=250),
    )
    def test_hourly_range_classification(self, a: int, b: int) -> None:
        sal = extract_salary(f"Hourly pay: ${a} - ${b}/hr")
        assert sal is not None
        assert sal.min == min(a, b)
        assert sal.max == max(a, b)
        assert sal.period == "hourly"


class TestSeniorityProperties:
    @given(st.text(max_size=120))
    def test_parse_level_valid_or_none(self, title: str) -> None:
        level = parse_level(title)
        if not title.strip():
            assert level is None
        else:
            assert level is not None
            assert level.key in _VALID_LEVEL_KEYS
            assert 0 <= level.rank <= 8

    @given(_ASCII_TEXT)
    def test_parse_level_is_case_insensitive(self, title: str) -> None:
        assert parse_level(title) == parse_level(title.upper()) == parse_level(title.lower())

    @given(
        high=st.sampled_from(["CEO", "VP", "Director", "Manager", "Staff"]),
        low=st.sampled_from(["Senior", "Junior", "Intern", "Engineer"]),
    )
    def test_higher_seniority_wins_precedence(self, high: str, low: str) -> None:
        combined = parse_level(f"{low} {high}")
        high_only = parse_level(high)
        assert combined is not None and high_only is not None
        assert combined.rank >= high_only.rank


class TestHtmlToTextProperties:
    @given(st.text(alphabet=st.characters(blacklist_characters="<>&"), max_size=200))
    def test_plain_text_is_idempotent(self, text: str) -> None:
        once = html_to_text(text)
        assert html_to_text(once) == once

    @given(st.text(max_size=200))
    def test_output_has_normalized_whitespace(self, html: str) -> None:
        out = html_to_text(html)
        assert out == out.strip()
        for line in out.splitlines():
            assert line != ""
            assert "  " not in line
            assert line == line.strip()

    @given(
        secret=st.text(
            alphabet=st.characters(min_codepoint=97, max_codepoint=122),
            min_size=6,
            max_size=20,
        ),
        tag=st.sampled_from(["script", "style"]),
    )
    def test_script_and_style_bodies_are_stripped(self, secret: str, tag: str) -> None:
        out = html_to_text(f"<p>visible</p><{tag}>{secret}</{tag}>")
        assert "visible" in out
        assert secret not in out


class TestLocationProperties:
    @given(target=st.text(max_size=120), location=st.text(max_size=120))
    def test_location_filter_never_crashes(self, target: str, location: str) -> None:
        geo = parse_target_locations(target)
        assert isinstance(location_ok(location, geo), bool)

    @given(
        target=st.text(max_size=120),
        ws=st.text(alphabet=" \t\n\r", max_size=10),
    )
    def test_blank_location_is_always_kept(self, target: str, ws: str) -> None:
        geo = parse_target_locations(target)
        assert location_ok(ws, geo) is True

    @given(state=_US_STATE_CODE)
    def test_us_wide_remote_accepts_every_state_remote(self, state: str) -> None:
        geo = parse_target_locations("Remote: US")
        assert location_ok(f"Remote - {state}", geo) is True

    @given(state=_US_STATE_CODE)
    def test_onsite_state_accepts_both_onsite_and_remote(self, state: str) -> None:
        geo = parse_target_locations(f"In-Person: {state}")
        assert location_ok(f"Springfield, {state}", geo) is True
        assert location_ok(f"Remote - {state}", geo) is True
