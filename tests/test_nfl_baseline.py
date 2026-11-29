"""Tests for database/nfl_baseline.py: the NFL TPS Proportion % baseline drawn on the college charts.

Each team's center with the most Non Spike PB Snaps is measured, a season's value is the median of
those, and the baseline is the average of the season values. It is stored at the NFL ingestion and
served by both college metadata routes, never by the NFL one.
"""

from __future__ import annotations
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from database import nfl_baseline
from database.db_models import (
    Base,
    NFLPassBlockStat,
    NFLTeam,
    NFLTpsProportionMedian,
)
from database.nfl_baseline import CenterSeason, season_medians
from main import SessionLocal


def _center(season, team, player_id, snaps, tps_snaps):
    return CenterSeason(season, team, player_id, snaps, tps_snaps)


@pytest.fixture()
def sess():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with sessionmaker(engine)() as session:
        for code in ("BUF", "MIA", "NE"):
            session.add(NFLTeam(code=code, full_name=code))

        session.commit()

        yield session


def _block_row(season, team, player_id, position, snaps, tps_snaps):
    return NFLPassBlockStat(
        season=season,
        position=position,
        team_code=team,
        player_id=player_id,
        player=f"Player {player_id}",
        abbr_name=f"P. {player_id}",
        non_spike_pb_snaps=snaps,
        tps_non_spike_pb_snaps=tps_snaps,
    )


def test_a_team_is_measured_by_its_center_with_the_most_snaps():
    medians = season_medians(
        [
            _center(2025, "BUF", 1, 700, 350),
            _center(2025, "BUF", 2, 100, 10),
        ]
    )

    assert medians == {2025: (50.0, 1)}


def test_a_tie_in_snaps_goes_to_the_lower_player_id_whatever_the_row_order():
    rows = [_center(2025, "BUF", 9, 500, 100), _center(2025, "BUF", 4, 500, 300)]

    assert season_medians(rows) == {2025: (60.0, 1)}
    assert season_medians(reversed(rows)) == {2025: (60.0, 1)}


def test_a_season_is_the_median_of_its_teams_and_counts_them():
    medians = season_medians(
        [
            _center(2025, "BUF", 1, 100, 40),
            _center(2025, "MIA", 2, 100, 50),
            _center(2025, "NE", 3, 100, 90),
        ]
    )

    assert medians == {2025: (50.0, 3)}


def test_an_even_number_of_teams_averages_the_two_middle_ones():
    medians = season_medians(
        [_center(2025, "BUF", 1, 100, 40), _center(2025, "MIA", 2, 100, 50)]
    )

    assert medians == {2025: (45.0, 2)}


def test_seasons_are_measured_apart():
    medians = season_medians(
        [_center(2024, "BUF", 1, 100, 40), _center(2025, "BUF", 1, 100, 50)]
    )

    assert medians == {2024: (40.0, 1), 2025: (50.0, 1)}


def test_a_center_with_no_snaps_or_no_tps_count_has_nothing_to_measure():
    medians = season_medians(
        [
            _center(2025, "BUF", 1, 0, 0),
            _center(2025, "MIA", 2, None, None),
            _center(2025, "NE", 3, 300, None),
        ]
    )

    assert medians == {}


def test_a_busiest_center_without_a_tps_count_leaves_the_team_to_its_next_center():
    medians = season_medians(
        [_center(2025, "BUF", 1, 700, None), _center(2025, "BUF", 2, 300, 150)]
    )

    assert medians == {2025: (50.0, 1)}


def test_rebuild_reads_centers_only_and_stores_one_row_per_season(sess):
    sess.add_all(
        [
            _block_row(2024, "BUF", 1, "C", 500, 200),
            _block_row(2025, "BUF", 1, "C", 500, 250),
            _block_row(2025, "BUF", 2, "G", 600, 599),
            _block_row(2025, "MIA", 3, "T", 600, 1),
        ]
    )
    sess.commit()

    returned = nfl_baseline.rebuild_nfl_tps_proportion_medians(sess)
    stored = {
        row.season: (row.center_median, row.team_count)
        for row in sess.query(NFLTpsProportionMedian)
    }

    assert returned == {2024: 40.0, 2025: 50.0}
    assert stored == {2024: (40.0, 1), 2025: (50.0, 1)}


def test_rebuild_replaces_the_whole_table_so_a_season_that_left_the_data_leaves_it(
    sess,
):
    sess.add(_block_row(2024, "BUF", 1, "C", 500, 200))
    sess.commit()
    nfl_baseline.rebuild_nfl_tps_proportion_medians(sess)

    sess.query(NFLPassBlockStat).delete()
    sess.add(_block_row(2025, "BUF", 1, "C", 500, 250))
    sess.commit()
    nfl_baseline.rebuild_nfl_tps_proportion_medians(sess)

    assert [row.season for row in sess.query(NFLTpsProportionMedian)] == [2025]


def test_the_baseline_is_the_average_of_the_season_medians_to_one_decimal(sess):
    sess.add_all(
        [
            NFLTpsProportionMedian(season=2023, center_median=46.88, team_count=32),
            NFLTpsProportionMedian(season=2024, center_median=45.99, team_count=32),
            NFLTpsProportionMedian(season=2025, center_median=44.34, team_count=32),
        ]
    )
    sess.commit()

    assert nfl_baseline.nfl_tps_proportion_baseline(sess) == 45.7


def test_there_is_no_baseline_before_anything_is_stored(sess):
    assert nfl_baseline.nfl_tps_proportion_baseline(sess) is None


def test_the_report_names_the_baseline_and_warns_when_there_is_no_center(sess, capsys):
    nfl_baseline.rebuild_and_report(sess)

    assert "no center to measure" in capsys.readouterr().out

    sess.add(_block_row(2025, "BUF", 1, "C", 500, 250))
    sess.commit()
    nfl_baseline.rebuild_and_report(sess)

    assert "baseline: 50.0" in capsys.readouterr().out


@pytest.fixture()
def stored_medians():
    """Two stored season medians (average 46.0) in the app's own test database, removed afterwards."""
    with SessionLocal() as db:
        db.query(NFLTpsProportionMedian).delete()
        db.add(NFLTpsProportionMedian(season=2024, center_median=45.0, team_count=32))
        db.add(NFLTpsProportionMedian(season=2025, center_median=47.0, team_count=32))
        db.commit()

    yield

    with SessionLocal() as db:
        db.query(NFLTpsProportionMedian).delete()
        db.commit()


def test_both_college_metadata_routes_carry_the_baseline(
    client, seeded_ncaaf_db, stored_medians
):
    assert (
        client.get("/api/ncaaf/metadata").json()["nfl_tps_proportion_baseline"] == 46.0
    )
    assert (
        client.get("/api/ncaaf/career/metadata").json()["nfl_tps_proportion_baseline"]
        == 46.0
    )


def test_the_nfl_metadata_never_carries_the_baseline(client, seeded_db, stored_medians):
    assert "nfl_tps_proportion_baseline" not in client.get("/api/nfl/metadata").json()


def test_the_college_metadata_has_a_null_baseline_before_the_nfl_ingestion_stored_it(
    client, seeded_ncaaf_db
):
    with SessionLocal() as db:
        db.query(NFLTpsProportionMedian).delete()
        db.commit()

    assert (
        client.get("/api/ncaaf/metadata").json()["nfl_tps_proportion_baseline"] is None
    )
    assert (
        client.get("/api/ncaaf/career/metadata").json()["nfl_tps_proportion_baseline"]
        is None
    )


def test_the_command_is_local_unless_remote_is_given(monkeypatch):
    chosen = []
    monkeypatch.setattr(
        nfl_baseline, "use_database", lambda local: chosen.append(local)
    )
    monkeypatch.setattr(
        nfl_baseline, "database_engine", lambda: create_engine("sqlite://")
    )
    monkeypatch.setattr(nfl_baseline, "rebuild_and_report", lambda sess: None)
    monkeypatch.setattr(
        nfl_baseline, "SessionLocal", sessionmaker(create_engine("sqlite://"))
    )

    for extra_arguments in ([], ["--remote"]):
        monkeypatch.setattr("sys.argv", ["nfl_baseline", *extra_arguments])
        nfl_baseline.main()

    assert chosen == [True, False]
