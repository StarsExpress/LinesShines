"""Tests for teams/nfl.py: the 33 codes, of which 32 are live in any one season (the Raiders moved)."""

from __future__ import annotations
import pytest
from teams.nfl import TEAMS, is_active


@pytest.mark.parametrize("season", [2018, 2019, 2020, 2026])
def test_thirty_two_codes_are_live_in_every_season(season):
    assert sum(is_active(code, season) for code in TEAMS) == 32


def test_the_raiders_change_code_between_2019_and_2020():
    assert [is_active("OAK", season) for season in (2019, 2020)] == [True, False]
    assert [is_active("LV", season) for season in (2019, 2020)] == [False, True]
    assert TEAMS["OAK"][0] == "Oakland Raiders"
    assert TEAMS["LV"][0] == "Las Vegas Raiders"
