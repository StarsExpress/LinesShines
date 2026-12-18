"""Tests for database/table_schema.py and the ingestion's rebuild of tables whose columns changed."""

from __future__ import annotations
import pandas as pd
import pytest
from sqlalchemy import create_engine, inspect, text
from config import League
from database import db_ingestion
from database.db_models import Base, NFLPassBlockStat, NFLPassRushStat, NFLTeam
from database.table_schema import drop_tables, mismatched_tables


@pytest.fixture()
def engine(monkeypatch):
    engine = create_engine("sqlite://")
    monkeypatch.setattr(db_ingestion, "database_engine", lambda: engine)
    return engine


def _make_old_pass_block_table(engine):
    """A pass block table from before the model gained its other columns, with one row in it."""
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE nfl_pass_block_stats (id INTEGER PRIMARY KEY, season INTEGER)"
            )
        )
        connection.execute(
            text("INSERT INTO nfl_pass_block_stats (season) VALUES (2025)")
        )


def _stored_columns(engine, table_name):
    return {column["name"] for column in inspect(engine).get_columns(table_name)}


def test_a_table_with_the_models_columns_is_not_mismatched(engine):
    Base.metadata.create_all(engine)

    assert mismatched_tables(engine, [NFLPassBlockStat.__table__]) == []


def test_a_missing_table_is_not_mismatched(engine):
    assert mismatched_tables(engine, [NFLPassBlockStat.__table__]) == []


def test_a_table_lacking_a_column_is_mismatched_and_comes_back_whole_after_a_drop(
    engine,
):
    _make_old_pass_block_table(engine)
    table = NFLPassBlockStat.__table__

    assert mismatched_tables(engine, [table]) == [table]

    drop_tables(engine, [table])
    Base.metadata.create_all(engine)

    assert mismatched_tables(engine, [table]) == []
    assert "penalties" in _stored_columns(engine, "nfl_pass_block_stats")


def test_a_table_with_an_extra_column_is_mismatched(engine):
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(
            text("ALTER TABLE nfl_pass_block_stats ADD COLUMN leftover INTEGER")
        )

    assert mismatched_tables(engine, [NFLPassBlockStat.__table__]) == [
        NFLPassBlockStat.__table__
    ]


def test_a_matching_league_loses_no_table(engine, tmp_path):
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO nfl_teams (code, full_name) VALUES ('BUF', 'Buffalo Bills')"
            )
        )

    db_ingestion.rebuild_changed_tables(League.NFL, tmp_path, [2025])

    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM nfl_teams")).scalar() == 1


def test_a_changed_table_is_dropped_and_the_others_are_kept(engine, tmp_path):
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO nfl_teams (code, full_name) VALUES ('BUF', 'Buffalo Bills')"
            )
        )
        connection.execute(text("DROP TABLE nfl_pass_block_stats"))

    _make_old_pass_block_table(engine)

    db_ingestion.rebuild_changed_tables(League.NFL, tmp_path, None)

    assert not inspect(engine).has_table("nfl_pass_block_stats")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM nfl_teams")).scalar() == 1


def test_a_changed_team_table_takes_the_stat_tables_with_it(engine, tmp_path):
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE nfl_teams ADD COLUMN leftover INTEGER"))

    db_ingestion.rebuild_changed_tables(League.NFL, tmp_path, None)

    for table in (NFLTeam, NFLPassRushStat, NFLPassBlockStat):
        assert not inspect(engine).has_table(table.__tablename__)


def _write_workbook(path, columns):
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        pd.DataFrame({column: [1] for column in columns}).to_excel(
            writer, sheet_name="T", index=False
        )


def test_a_run_that_leaves_seasons_out_refuses_to_drop(engine, tmp_path):
    _make_old_pass_block_table(engine)
    for season in (2024, 2025):
        _write_workbook(
            tmp_path / "nfl" / "ol_pass_block" / f"{season}.xlsx", ["Player"]
        )

    with pytest.raises(SystemExit, match=r"leaves out \[2024\]"):
        db_ingestion.rebuild_changed_tables(League.NFL, tmp_path, [2025])

    assert inspect(engine).has_table("nfl_pass_block_stats")


def test_a_workbook_with_missing_columns_stops_before_any_drop(engine, tmp_path):
    _make_old_pass_block_table(engine)
    _write_workbook(tmp_path / "nfl" / "ol_pass_block" / "2025.xlsx", ["Player"])

    with pytest.raises(ValueError, match="missing columns"):
        db_ingestion.rebuild_changed_tables(League.NFL, tmp_path, None)

    assert inspect(engine).has_table("nfl_pass_block_stats")
