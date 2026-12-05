"""Ingest preprocessed PFF Excel workbooks into database.

Reads `{league}/front_7_pass_rush/{season}.xlsx` and
`{league}/ol_pass_block/{season}.xlsx` files (under the data root) that
`preprocessing/front_7.py` and `preprocessing/offensive_line.py` already
produce, and bulk-inserts them into that league's tables: `nfl_pass_rush_stats` /
`nfl_pass_block_stats` or `ncaaf_pass_rush_stats` / `ncaaf_pass_block_stats`.
Without `--league` both leagues are loaded, NFL first and then NCAAF.

The college run (`--league ncaaf`) also rebuilds the Career page's member tables
(`database/career.py`) after loading, so the NFL ingestion must come first when both run.
The NFL run rebuilds the stored season medians behind the NFL TPS Proportion % baseline
(`database/nfl_baseline.py`) that the college charts draw.

Strict: a sheet that lacks any column the tables need, or a row without a
`Player Id`, stops the run with an error instead of loading NULLs.

Idempotent: rerunning for same season/position first deletes existing
rows for that slice, then bulk-inserts fresh ones — cleaner than
per-row upsert and dialect-agnostic (works on both SQLite and Postgres).

Usage:
1. Must always go from project root.
2. After running two preprocessing scripts.
3. python -m database.db_ingestion [--league nfl] [--remote]

By default it loads the local SQLite file. `--remote` loads Railway instead, using the
DATABASE_URL (the Postgres public URL) in the repo-root .env.
Point LINESHINES_REPO_ROOT at LinesShines project root so scripts can
locate xlsx files under $LINESHINES_REPO_ROOT/data/{nfl,ncaaf}/.
"""

from __future__ import annotations
import argparse
import os
from dataclasses import dataclass
from typing import Callable
import re
import sys
from datetime import date
from pathlib import Path
import pandas as pd
from sqlalchemy import delete
from sqlalchemy.orm import Session
from config import LEAGUE_DYNAMIC_THRESHOLDS, League
from database.career import rebuild_all_career_members
from database.nfl_baseline import rebuild_and_report
from database.columns import (
    NCAAF_PASS_RUSH_SNAP_COLUMNS,
    PASS_BLOCK_DATA_COLUMNS,
    PASS_RUSH_DATA_COLUMNS,
    required_excel_headers,
)
from database.db_models import (
    Base,
    NCAAFPassBlockCareerMember,
    NCAAFPassBlockStat,
    NCAAFPassRushCareerMember,
    NCAAFPassRushStat,
    NCAAFTeam,
    NFLPassBlockStat,
    NFLPassRushStat,
    NFLTeam,
    NFLTpsProportionMedian,
)
from database.session import SessionLocal, database_engine, use_database
from database.table_schema import drop_tables, mismatched_tables
from teams.ncaaf import SCHOOL_NAMES
from teams.nfl import TEAMS

FRONT_7_POSITIONS = ("DI", "ED", "LB")
OL_POSITIONS = ("T", "G", "C")

# The data root holds one folder per league (the League value): data/nfl/, data/ncaaf/.
SEASON_CATEGORY_DIRS = ("front_7_pass_rush", "ol_pass_block")

# Every table a league's ingestion writes, the team table first. A table here whose columns no longer
# match its model is dropped before the load (see `rebuild_changed_tables`).
LEAGUE_TABLES: dict[League, tuple[type, ...]] = {
    League.NFL: (
        NFLTeam,
        NFLPassRushStat,
        NFLPassBlockStat,
        NFLTpsProportionMedian,
    ),
    League.NCAAF: (
        NCAAFTeam,
        NCAAFPassRushStat,
        NCAAFPassBlockStat,
        NCAAFPassRushCareerMember,
        NCAAFPassBlockCareerMember,
    ),
}


def _find_project_root() -> Path:
    """Walk up from this file until we find a marker that identifies project root."""
    here = Path(__file__).resolve().parent
    for candidate in [here, *here.parents]:
        if (candidate / ".gitignore").exists():
            return candidate  # Root is found.

    raise RuntimeError("could not locate project root from " + str(here))


def _repo_root() -> Path:
    """The data root: the folder that holds `nfl/` and `ncaaf/`.

    Order of precedence:
      1. `--data-dir` CLI flag.
      2. `LINESHINES_DATA_DIR` env var.
      3. `LINESHINES_REPO_ROOT/data`.
      4. `../LinesShines/data` (sibling checkout convention).
    """
    env_data = os.environ.get("LINESHINES_DATA_DIR")
    if env_data:
        return Path(env_data)

    env_root = os.environ.get("LINESHINES_REPO_ROOT")
    if env_root:
        return Path(env_root) / "data"

    return _find_project_root() / "data"


def _discover_seasons(data_dir: Path, league: League = League.NFL) -> list[int]:
    """Union of seasons with a `{season}.xlsx` file under either category
    subdir (`front_7_pass_rush`, `ol_pass_block`) of `data_dir/{league}`.

    Union, not intersection — OL and DL are independent categories with no
    joint table, so it's fine for one to have a season's file before the other does.

    Only `.xlsx` files with a clean 4-digit-year stem count.
    `.csv` (raw/intermediate) and any malformed filename are skipped rather than error raising.

    A missing category subdir just yields no matches.
    """
    seasons = set()

    for category_dir in SEASON_CATEGORY_DIRS:
        for path in (data_dir / league.value / category_dir).glob("*.xlsx"):
            if re.fullmatch(r"\d{4}", path.stem):
                seasons.add(int(path.stem))

    return list(seasons)


def _safe_int(value: float) -> int | None:
    return None if pd.isna(value) else int(value)


def _safe_float(value: float) -> float | None:
    return None if pd.isna(value) else float(value)


def _complement(value: float) -> float | None:
    """Pass Cov Percent = 100 - Pass Rush Percent (the source file holds the latter)."""
    return None if pd.isna(value) else round(100.0 - float(value), 10)


def _player_id(row: pd.Series, path: Path, sheet: str) -> int:
    raw_player_id = row.get("Player Id")
    if pd.isna(raw_player_id):
        raise ValueError(
            f"{path} sheet {sheet}: row for {row.get('Player')!r} has no Player Id"
        )

    return int(raw_player_id)


def _require_columns(
    sheet_df: pd.DataFrame, columns: tuple[str, ...], path: Path, sheet: str
) -> None:
    missing = [column for column in columns if column not in sheet_df.columns]
    if missing:
        raise ValueError(f"{path} sheet {sheet} is missing columns: {missing}")


def upsert_nfl_teams(sess: Session) -> None:
    existing = {team.code for team in sess.query(NFLTeam).all()}

    for code, (full_name, color) in TEAMS.items():
        if code in existing:
            row = sess.get(NFLTeam, code)
            row.full_name = full_name
            row.primary_color = color

        else:
            sess.add(NFLTeam(code=code, full_name=full_name, primary_color=color))

    sess.commit()


def upsert_ncaaf_teams(sess: Session) -> None:
    """One `ncaaf_teams` row per scoped school; colours are left as they are (unset)."""
    existing = {team.franchise_id for team in sess.query(NCAAFTeam).all()}

    for franchise_id, full_name in SCHOOL_NAMES.items():
        if franchise_id in existing:
            sess.get(NCAAFTeam, franchise_id).full_name = full_name

        else:
            sess.add(NCAAFTeam(franchise_id=franchise_id, full_name=full_name))

    sess.commit()


def _read_value(kind: str, value: float) -> int | float | None:
    """Read one Excel cell the way its column's kind says."""
    if kind == "int":
        return _safe_int(value)

    if kind == "float":
        return _safe_float(value)

    if kind == "complement":
        return _complement(value)

    raise ValueError(f"unknown column kind: {kind!r}")


@dataclass(frozen=True)
class _Category:
    """Everything the ingestion needs to load one category into its table."""

    league: League
    model: type
    folder: str
    positions: tuple[str, ...]
    data_columns: tuple
    snap_header: str  # The column a row must have a value in (dropna subset).
    skip_label: str  # Wording of the "file not found" line.
    row_label: str  # Wording of the per-position "N rows" line.
    team_header: str = "Team"  # The column that holds the team key.
    team_code_type: Callable = str  # The NFL key is a code, the college key an id.
    extra_columns: tuple[tuple[str, str], ...] = ()  # (model attribute, Excel header).
    hidden_columns: (
        tuple
    ) = ()  # Read like data columns, but not part of the API payload.


_PASS_RUSH = _Category(
    league=League.NFL,
    model=NFLPassRushStat,
    folder="front_7_pass_rush",
    positions=FRONT_7_POSITIONS,
    data_columns=PASS_RUSH_DATA_COLUMNS,
    snap_header="PR Opp",
    skip_label="pass rush",
    row_label="pass_rush",
)

_PASS_BLOCK = _Category(
    league=League.NFL,
    model=NFLPassBlockStat,
    folder="ol_pass_block",
    positions=OL_POSITIONS,
    data_columns=PASS_BLOCK_DATA_COLUMNS,
    snap_header="Non Spike PB Snaps",
    skip_label="pass block",
    row_label="pass_block",
)

# The college rows key the team by franchise_id and carry the conference attached at conversion.
_NCAAF_PASS_RUSH = _Category(
    league=League.NCAAF,
    model=NCAAFPassRushStat,
    folder="front_7_pass_rush",
    positions=FRONT_7_POSITIONS,
    data_columns=PASS_RUSH_DATA_COLUMNS,
    snap_header="PR Opp",
    skip_label="ncaaf pass rush",
    row_label="ncaaf_pass_rush",
    team_header="Franchise Id",
    team_code_type=int,
    extra_columns=(("conference", "Conference"),),
    hidden_columns=NCAAF_PASS_RUSH_SNAP_COLUMNS,
)

_NCAAF_PASS_BLOCK = _Category(
    league=League.NCAAF,
    model=NCAAFPassBlockStat,
    folder="ol_pass_block",
    positions=OL_POSITIONS,
    data_columns=PASS_BLOCK_DATA_COLUMNS,
    snap_header="Non Spike PB Snaps",
    skip_label="ncaaf pass block",
    row_label="ncaaf_pass_block",
    team_header="Franchise Id",
    team_code_type=int,
    extra_columns=(("conference", "Conference"),),
)

LEAGUE_CATEGORIES: dict[League, tuple[_Category, ...]] = {
    League.NFL: (_PASS_RUSH, _PASS_BLOCK),
    League.NCAAF: (_NCAAF_PASS_RUSH, _NCAAF_PASS_BLOCK),
}

LEAGUE_TEAM_UPSERTS: dict[League, Callable[[Session], None]] = {
    League.NFL: upsert_nfl_teams,
    League.NCAAF: upsert_ncaaf_teams,
}


def _required_headers(category: _Category) -> tuple[str, ...]:
    """The Excel headers a sheet of this category must have."""
    return required_excel_headers(category.data_columns + category.hidden_columns) + (
        category.team_header,
        *(header for _, header in category.extra_columns),
    )


def _check_workbook_headers(data_dir: Path, league: League, seasons: list[int]) -> None:
    """Raise `ValueError` for the first sheet that lacks a required column, reading headers only."""
    for category in LEAGUE_CATEGORIES[league]:
        required = _required_headers(category)

        for season in seasons:
            path = data_dir / league.value / category.folder / f"{season}.xlsx"
            if not path.exists():
                continue

            for position, header_df in pd.read_excel(
                path, sheet_name=None, nrows=0
            ).items():
                if position in category.positions:
                    _require_columns(header_df, required, path, position)


def rebuild_changed_tables(
    league: League, data_dir: Path, requested_seasons: list[int] | None
) -> None:
    """Drop the league's tables whose columns differ from their models, so the load recreates them.

    A table that matches is left alone. A dropped table loses every season, so this refuses to
    drop when the run covers only some of the league's seasons, and it checks every workbook's
    columns first, so a bad file never costs a table.
    """
    engine = database_engine()
    models = LEAGUE_TABLES[league]
    changed = mismatched_tables(engine, [model.__table__ for model in models])
    if not changed:
        return

    # The stat tables point at the team table, so they go with it.
    if models[0].__table__ in changed:
        changed = [model.__table__ for model in models]

    names = ", ".join(table.name for table in changed)
    every_season = _discover_seasons(data_dir, league)
    left_out = sorted(set(every_season) - set(requested_seasons or every_season))
    if left_out:
        raise SystemExit(
            f"{names} no longer match the models, so they must be rebuilt, which empties every "
            f"season. Run without --seasons (this run leaves out {left_out})."
        )

    _check_workbook_headers(data_dir, league, every_season)

    print(f"Columns changed, dropping and rebuilding: {names}")
    drop_tables(engine, changed)


def ingest_category(
    sess: Session, data_dir: Path, seasons: list[int], category: _Category
) -> int:
    """Load one category's seasons into its table, replacing each slice first.

    The body is shared by the categories of both leagues; the column reads come
    from the declaration in `database/columns.py`.
    """
    required = _required_headers(category)
    total = 0

    for season in seasons:
        path = data_dir / category.league.value / category.folder / f"{season}.xlsx"

        if not path.exists():
            print(f"Skip {category.skip_label} {season}: {path} not found")
            continue

        sheets = pd.read_excel(path, sheet_name=None)
        for position in category.positions:
            position_df = sheets.get(position)
            if position_df is None or position_df.empty:
                continue

            _require_columns(position_df, required, path, position)
            position_df.dropna(subset=[category.snap_header], inplace=True)

            # Wipe slice before re-insertion.
            sess.execute(
                delete(category.model).where(
                    category.model.season == season,
                    category.model.position == position,
                )
            )

            rows = []
            for _, row in position_df.iterrows():
                values = {
                    "season": season,
                    "position": position,
                    "team_code": category.team_code_type(row[category.team_header]),
                    "player_id": _player_id(row, path, position),
                    "player": row["Player"],
                    "abbr_name": row["Abbr Name"],
                }
                for column in category.data_columns + category.hidden_columns:
                    values[column.attr] = _read_value(
                        column.kind, row.get(column.excel_header)
                    )

                for attr, header in category.extra_columns:
                    values[attr] = row[header]

                rows.append(category.model(**values))

            sess.add_all(rows)
            total += len(rows)
            print(f"  {category.row_label} {season} {position}: {len(rows)} rows")

    sess.commit()
    return total


def ingest_pass_rush(sess: Session, data_dir: Path, seasons: list[int]) -> int:
    return ingest_category(sess, data_dir, seasons, _PASS_RUSH)


def ingest_pass_block(sess: Session, data_dir: Path, seasons: list[int]) -> int:
    return ingest_category(sess, data_dir, seasons, _PASS_BLOCK)


def ingest_ncaaf_pass_rush(sess: Session, data_dir: Path, seasons: list[int]) -> int:
    return ingest_category(sess, data_dir, seasons, _NCAAF_PASS_RUSH)


def ingest_ncaaf_pass_block(sess: Session, data_dir: Path, seasons: list[int]) -> int:
    return ingest_category(sess, data_dir, seasons, _NCAAF_PASS_BLOCK)


def ingest_league(
    league: League, data_dir: Path, requested_seasons: list[int] | None
) -> None:
    """Load one league's pass-rush and pass-block seasons, and the Career members after a college run."""
    seasons = requested_seasons or _discover_seasons(data_dir, league)
    print(f"Reading {league.value} xlsx from: {data_dir}")

    rebuild_changed_tables(league, data_dir, requested_seasons)
    Base.metadata.create_all(database_engine())
    with SessionLocal() as sess:
        LEAGUE_TEAM_UPSERTS[league](sess)
        pass_rush_category, pass_block_category = LEAGUE_CATEGORIES[league]
        pass_rush_rows = ingest_category(sess, data_dir, seasons, pass_rush_category)
        pass_block_rows = ingest_category(sess, data_dir, seasons, pass_block_category)

        # The Career members read both leagues' tables, so only the college run rebuilds them.
        if league is League.NCAAF:
            rebuild_all_career_members(sess)

        # The college charts draw a baseline made from the NFL centers, stored when the NFL data changes.
        # It follows every NFL ingestion by itself, so there is no second command to run.
        if league is League.NFL:
            rebuild_and_report(sess)

    print(
        f"\nBulk-inserted {pass_rush_rows} {league.value} pass-rush rows and "
        f"{pass_block_rows} pass-block rows."
    )

    # In-progress season's threshold is hand-eyeballed weekly, not
    # auto-computed (see config/thresholds.py's DYNAMIC_THRESHOLDS and NCAAF_DYNAMIC_THRESHOLDS).
    # Nudge rather than silently falling back if this week's ingestion covers
    # the current season and nobody's touched it yet.
    current_year = date.today().year
    if (
        current_year in seasons
        and current_year not in LEAGUE_DYNAMIC_THRESHOLDS[league]
    ):
        print(
            f"Reminder: {current_year} has no {league.value} entry in the dynamic thresholds "
            "of config/thresholds.py yet — falling back to the static default thresholds until you set one."
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])

    parser.add_argument("--league", choices=[league.value for league in League])

    parser.add_argument(
        "--seasons",
        type=int,
        nargs="+",
        default=None,
        help="Seasons to ingest (default: every season with an xlsx file for the league).",
    )

    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Override where to look for the *.xlsx files.",
    )

    parser.add_argument(
        "--remote",
        action="store_true",
        help="Load Railway (the DATABASE_URL in .env) instead of the local SQLite file.",
    )

    args = parser.parse_args()

    use_database(local=not args.remote)

    data_dir = args.data_dir or _repo_root()
    if not data_dir.exists():
        print(f"Data directory not found: {data_dir}", file=sys.stderr)
        print(
            "Set --data-dir or LINESHINES_DATA_DIR/LINESHINES_REPO_ROOT env var",
            file=sys.stderr,
        )
        sys.exit(1)

    # NFL goes first: the college run rebuilds the Career members from the NFL tables too.
    leagues = [League(args.league)] if args.league else [League.NFL, League.NCAAF]
    for league in leagues:
        ingest_league(league, data_dir, args.seasons)


if __name__ == "__main__":
    main()
