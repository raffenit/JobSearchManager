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

    def test_structured_remote_only_state(self) -> None:
        geo = parse_target_locations("Remote: New York")
        assert location_ok("Remote - New York", geo)
        assert location_ok("Remote - NY", geo)
        # Other states' remote jobs are out of scope.
        assert not location_ok("Remote - Texas", geo)
        assert not location_ok("Remote - California", geo)
        # And remote-only targeting doesn't open onsite roles.
        assert not location_ok("New York, NY", geo)

    def test_structured_remote_us_wide(self) -> None:
        geo = parse_target_locations("Remote: US")
        assert location_ok("Remote - California", geo)
        assert location_ok("Remote - Texas", geo)
        assert not location_ok("Remote - Ontario, Canada", geo)

    def test_structured_onsite_state_allows_its_remote(self) -> None:
        # Open to Texas onsite → remote-TX is a superset, still fine.
        geo = parse_target_locations("In-Person: Texas — Dallas, Plano")
        assert location_ok("Dallas, TX", geo)
        assert location_ok("Plano, TX", geo)
        assert location_ok("Remote - Texas", geo)
        assert not location_ok("Remote - California", geo)
        # Houston is in-state → kept via state match (onsite or remote).
        assert location_ok("Houston, TX", geo)
        assert location_ok("Houston, TX - Remote", geo)
        assert not location_ok("Denver, CO", geo)

    def test_structured_sections_isolate_modalities(self) -> None:
        geo = parse_target_locations(
            "Remote: New York\nHybrid: Texas — Dallas\nIn-Person: CA — San Francisco"
        )
        assert location_ok("Remote - New York", geo)
        # Hybrid TX implies remote-TX is fine too (state union).
        assert location_ok("Remote - Texas", geo)
        assert not location_ok("Remote - Colorado", geo)
        assert location_ok("Dallas, TX", geo)
        assert location_ok("San Francisco, CA", geo)
        # State-level targeting keeps the whole state, not just named cities.
        assert location_ok("Los Angeles, CA", geo)
        assert not location_ok("Portland, OR", geo)
        assert not location_ok("Boston, MA", geo)

    def test_structured_city_state_form(self) -> None:
        geo = parse_target_locations("Hybrid: Dallas, TX; Denver, CO")
        assert location_ok("Dallas, TX", geo)
        assert location_ok("Denver, CO", geo)
        # Onsite states imply their remote jobs too.
        assert location_ok("Remote - Texas", geo)
        assert location_ok("Remote - Colorado", geo)
        assert not location_ok("Remote - Arizona", geo)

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

    def test_place_match_rejects_other_states(self) -> None:
        # "Arlington" is a DFW place (TX) — a Virginia Arlington must not
        # pass on the city name alone.
        geo = parse_target_locations(
            "Remote: US\nHybrid: TX; DFW\nIn-Person: TX; DFW"
        )
        assert not location_ok("Arlington, Virginia, United States", geo)
        assert not location_ok("Arlington, VA (Hybrid)", geo)
        # Same city name in the targeted state still passes.
        assert location_ok("Arlington, TX", geo)
        # State-less locations can still match on place name.
        assert location_ok("Arlington", geo)

    def test_dc_not_washington_state(self) -> None:
        geo = parse_target_locations("In-Person: TX; DFW")
        # "Washington, DC" is the district, not Washington state.
        assert not location_ok("Washington, DC", geo)
        assert not location_ok("Washington, District of Columbia", geo)

    def test_work_from_home_counts_as_remote(self) -> None:
        # ADP requisition locations say "Work from home, <State>" — no
        # "remote" keyword, but it is remote.
        geo = parse_target_locations("Remote: US\nHybrid: TX; DFW")
        assert is_remote_location("Work from home, Virginia, United States")
        assert location_ok("Work from home, Virginia, United States", geo)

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
