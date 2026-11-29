"""Point a traded player at his new team mid-season, between weekly ingests.

The NFL trade deadline is always in early November, so the season is simply the
current calendar year and needs no argument. Like `database/db_ingestion.py`,
this updates the local SQLite file by default, or Railway Postgres with `local=False`
(the `DATABASE_URL` in the repo-root `.env`).

Usage:
    python -c "from database.midseason_trades import update_traded_player_team as move; move('Jonathan Allen', 'MIN')"

Add `local=False` to either call to update Railway. Several at once, each an independent (player, team) pair:
    python -c "from database.midseason_trades import update_traded_players as moves; moves(('Jonathan Allen', 'MIN'), ('Za Darius Smith', 'PHI'))"
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import update

from database.db_models import NFLPassBlockStat, NFLPassRushStat
from database.session import SessionLocal, use_database
from teams.nfl import TEAMS, is_active

# A player sits in exactly one category, so updating both touches only his rows.
_STAT_MODELS = (NFLPassRushStat, NFLPassBlockStat)


def update_traded_player_team(
    player_name: str, new_team: str, local: bool = True
) -> None:
    """Set a player's team for the current season; print and change nothing if off.

    The season is the current calendar year. A wrong team code, a wrong player
    name, or a season not ingested yet all end the same way: a message is printed
    and no row is changed. `local=False` updates Railway instead of the local file.
    """
    use_database(local)
    _update_one(player_name, new_team)


def _update_one(player_name: str, new_team: str) -> None:
    """Apply one trade to the database `SessionLocal` is bound to."""
    season = date.today().year

    if new_team not in TEAMS or not is_active(new_team, season):
        print(f"{new_team!r} is not a team code; nothing updated.")
        return

    with SessionLocal() as sess:
        updated_rows = 0
        for model in _STAT_MODELS:
            result = sess.execute(
                update(model)
                .where(model.season == season, model.player == player_name)
                .values(team_code=new_team)
            )
            updated_rows += result.rowcount

        if updated_rows == 0:
            print(f"No {season} player named {player_name!r}; nothing updated.")
            return

        sess.commit()

    full_name = TEAMS[new_team][0]
    print(
        f"Moved {player_name!r} to {new_team} ({full_name}) for {season}: "
        f"{updated_rows} row(s) updated."
    )


def update_traded_players(*trades: tuple[str, str], local: bool = True) -> None:
    """Apply several trades in one call, each an independent (player, team) pair.

    A bad entry (unknown team, or no such player this season) is reported and
    skipped while the rest still run, the same continue-on-error habit as the
    preprocessing command line. `local=False` updates Railway instead of the local file.
    """
    use_database(local)

    for player_name, new_team in trades:
        _update_one(player_name, new_team)
