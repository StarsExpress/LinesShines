"""The NFL TPS Proportion % baseline, drawn as a dashed line on the college charts.

Every NFL team has one starting center, so for each NFL season this takes each team's center with
the most Non Spike PB Snaps and the median of their TPS Proportion %. The baseline is the average
of those season medians: one constant, rounded like every TPS Proportion % on the site.

The season medians are stored in `nfl_tps_proportion_medians`, so the website never reads the stat
table for it. They are rebuilt whole (delete, then insert, every season of the table) at the end of
every NFL ingestion, and `python -m database.nfl_baseline [--remote]` rebuilds them alone, in the local file or in
Railway (`--remote`), which is how a table that was just created gets its first rows.
"""

from __future__ import annotations

import argparse
import statistics
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from database.columns import TPS_PROPORTION_DECIMALS, tps_proportion_pct
from database.db_models import Base, NFLPassBlockStat, NFLTpsProportionMedian
from database.session import SessionLocal, database_engine, use_database

CENTER_POSITION = "C"


@dataclass(frozen=True)
class CenterSeason:
    """One NFL center's season: the values the baseline reads, in the order of the query below."""

    season: int
    team_code: str
    player_id: int
    snaps: int | None
    tps_snaps: int | None


@dataclass(frozen=True)
class _BusiestCenter:
    """The center a team is measured by in one season."""

    snaps: int
    player_id: int
    proportion: float


def season_medians(centers: Iterable[CenterSeason]) -> dict[int, tuple[float, int]]:
    """Per season, the median TPS Proportion % of each team's busiest center and the team count."""
    busiest_by_team: dict[tuple[int, str], _BusiestCenter] = dict()

    for center in centers:
        proportion = tps_proportion_pct(center.tps_snaps, center.snaps)

        # A center with no snaps, or no TPS count, has no proportion to measure.
        if proportion is None:
            continue

        key = (center.season, center.team_code)
        current = busiest_by_team.get(key)

        # A tie goes to the lower player id, so the pick never depends on the row order.
        if (
            current is None
            or center.snaps > current.snaps
            or (center.snaps == current.snaps and center.player_id < current.player_id)
        ):
            busiest_by_team[key] = _BusiestCenter(
                center.snaps, center.player_id, proportion
            )

    proportions_by_season: dict[int, list[float]] = dict()

    for (season, _team_code), busiest in busiest_by_team.items():
        proportions_by_season.setdefault(season, []).append(busiest.proportion)

    return {
        season: (statistics.median(proportions), len(proportions))
        for season, proportions in proportions_by_season.items()
    }


def rebuild_nfl_tps_proportion_medians(sess: Session) -> dict[int, float]:
    """Replace the stored season medians from the NFL pass-block table and return them by season."""
    rows = sess.execute(
        select(
            NFLPassBlockStat.season,
            NFLPassBlockStat.team_code,
            NFLPassBlockStat.player_id,
            NFLPassBlockStat.non_spike_pb_snaps,
            NFLPassBlockStat.tps_non_spike_pb_snaps,
        ).where(NFLPassBlockStat.position == CENTER_POSITION)
    ).all()

    medians = season_medians(CenterSeason(*row) for row in rows)

    sess.execute(delete(NFLTpsProportionMedian))
    sess.add_all(
        [
            NFLTpsProportionMedian(
                season=season, center_median=median, team_count=team_count
            )
            for season, (median, team_count) in sorted(medians.items())
        ]
    )
    sess.commit()

    return {season: median for season, (median, _team_count) in sorted(medians.items())}


def nfl_tps_proportion_baseline(sess: Session) -> float | None:
    """The average of the stored season medians, or None while the table is empty."""
    stored_medians = sess.scalars(select(NFLTpsProportionMedian.center_median)).all()

    if not stored_medians:
        return None

    return round(statistics.mean(stored_medians), TPS_PROPORTION_DECIMALS)


def rebuild_and_report(sess: Session) -> None:
    """Rebuild the stored medians and print what the baseline is now."""
    medians = rebuild_nfl_tps_proportion_medians(sess)

    if not medians:
        print(
            "  Warning: the NFL pass-block table has no center to measure, so there is "
            "no NFL TPS Proportion % baseline. Run the NFL ingestion first."
        )

        return

    seasons = ", ".join(f"{season} {median:.1f}" for season, median in medians.items())
    baseline = nfl_tps_proportion_baseline(sess)

    print(f"  NFL TPS Proportion % baseline: {baseline} (season medians: {seasons})")


def main() -> None:
    """Rebuild the baseline alone, creating its table first if it is missing."""
    parser = argparse.ArgumentParser(
        description="Rebuild the NFL TPS Proportion % baseline."
    )
    parser.add_argument(
        "--remote",
        action="store_true",
        help="Use Railway (the DATABASE_URL in .env) instead of the local SQLite file.",
    )
    use_database(local=not parser.parse_args().remote)

    Base.metadata.create_all(database_engine())

    with SessionLocal() as sess:
        rebuild_and_report(sess)


if __name__ == "__main__":
    main()
