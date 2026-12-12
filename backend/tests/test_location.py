"""Location filter tests — deterministic geo rules."""

from app.services.jobsources.location import (
    GeoFilter,
    is_remote_location,
    location_ok,
    parse_target_locations,
)

TARGET = (
    "Remote; Flower Mound TX + ~45 min drive radius "
    "(DFW metro: Dallas, Fort Worth, Plano, Frisco, Irving, Arlington)"
)


def _geo() -> GeoFilter:
    return parse_target_locations(TARGET)


class TestParse:
    def test_extracts_tx_and_places(self) -> None:
        geo = _geo()
        assert "TX" in geo.states
        assert "irving" in geo.places
        assert "fort worth" in geo.places
        # DFW trigger pulls in the metro suburb list.
        assert "frisco" in geo.places
        assert "denton" in geo.places

    def test_empty_target_matches_nothing(self) -> None:
        geo = parse_target_locations(None)
        assert geo.states == set() and geo.places == set()


class TestLocationOk:
    def test_generic_remote_kept(self) -> None:
        assert location_ok("Remote", _geo())
        assert location_ok("Remote - US", _geo())
        assert location_ok("United States - Remote", _geo())

    def test_remote_target_state_kept(self) -> None:
        assert location_ok("Remote - Texas", _geo())
        assert location_ok("Remote - TX", _geo())

    def test_remote_other_state_dropped(self) -> None:
        assert not location_ok("Remote - Arizona", _geo())
        assert not location_ok("Remote - California", _geo())

    def test_remote_any_state_when_no_states_targeted(self) -> None:
        # A target with no state restriction ("Remote - US" or empty) lets
        # state-named remote jobs through — full remote is fine anywhere.
        geo = parse_target_locations("Remote - US")
        assert location_ok("Remote - California", geo)
        assert location_ok("Remote - Arizona", geo)
        # But non-US remote is still rejected.
        assert not location_ok("Remote - Ontario, Canada", geo)

    def test_word_colliding_codes_not_states(self) -> None:
        # "or"/"in"/"me" inside ordinary text must not read as Oregon/etc.
        assert location_ok("Remote (Canada or US)", _geo())
        assert location_ok("Remote - US or Canada", _geo())
        # But a capitalized code still counts.
        assert not location_ok("Remote - OR", _geo())
        assert not location_ok("Bend, OR", _geo())
        assert not location_ok("Hiring in Oregon", _geo())

    def test_target_city_kept(self) -> None:
        assert location_ok("Irving, TX - 75039", _geo())
        assert location_ok("Dallas, TX", _geo())
        assert location_ok("Fort Worth, TX", _geo())
        assert location_ok("Frisco, TX", _geo())  # DFW suburb list

    def test_other_metro_dropped(self) -> None:
        assert not location_ok("Phoenix, AZ - 85040", _geo())
        assert not location_ok("Tempe, AZ - 85281", _geo())
        assert not location_ok("Montreal, QC", _geo())
        assert not location_ok("2 Locations", _geo())

    def test_unknown_location_kept(self) -> None:
        assert location_ok(None, _geo())
        assert location_ok("", _geo())

    def test_is_remote(self) -> None:
        assert is_remote_location("Remote - Texas")
        assert not is_remote_location("Phoenix, AZ")
        assert not is_remote_location(None)


class TestCoreText:
    def test_strips_company_and_legal_boilerplate(self) -> None:
        from app.services.jobsources.jobtext import core_text

        desc = (
            "About Acme: we are a great company.\n\n"
            "Position Summary\nDo the actual job things.\n\n"
            "Required Qualifications\n5 years Python.\n\n"
            "Acme is an Equal Opportunity Employer. Benefits include..."
        )
        core = core_text(desc)
        assert "great company" not in core
        assert "Equal Opportunity" not in core
        assert "Do the actual job things" in core
        assert "5 years Python" in core

    def test_no_markers_returns_full(self) -> None:
        from app.services.jobsources.jobtext import core_text

        assert core_text("plain description") == "plain description"
        assert core_text(None) == ""
