"""Shared reference data for the 32 NFL teams.

Kept in one place so `database/db_ingestion.py` doesn't drift,
and so `main.py`'s /api/metadata payload can serve
these values to frontend (rather than frontend hard-coding them,
which was the case in earlier static-JSON version).
"""

# Team code → (full name, primary brand color hex).
# Codes match abbreviations used by LinesShines repo's PFF
# exports and /logos/nfl/ folder (e.g. ARZ, BLT, CLV, HST — PFF's spellings).
TEAMS: dict[str, tuple[str, str]] = {
    "ARZ": ("Arizona Cardinals", "#97233F"),
    "ATL": ("Atlanta Falcons", "#A71930"),
    "BLT": ("Baltimore Ravens", "#241773"),
    "BUF": ("Buffalo Bills", "#00338D"),
    "CAR": ("Carolina Panthers", "#0085CA"),
    "CHI": ("Chicago Bears", "#0B162A"),
    "CIN": ("Cincinnati Bengals", "#FB4F14"),
    "CLV": ("Cleveland Browns", "#FF3C00"),
    "DAL": ("Dallas Cowboys", "#041E42"),
    "DEN": ("Denver Broncos", "#FB4F14"),
    "DET": ("Detroit Lions", "#0076B6"),
    "GB": ("Green Bay Packers", "#203731"),
    "HST": ("Houston Texans", "#03202F"),
    "IND": ("Indianapolis Colts", "#002C5F"),
    "JAX": ("Jacksonville Jaguars", "#006778"),
    "KC": ("Kansas City Chiefs", "#E31837"),
    "LA": ("Los Angeles Rams", "#003594"),
    "LAC": ("Los Angeles Chargers", "#0080C6"),
    "LV": ("Las Vegas Raiders", "#A5ACAF"),
    "MIA": ("Miami Dolphins", "#008E97"),
    "MIN": ("Minnesota Vikings", "#4F2683"),
    "NE": ("New England Patriots", "#002244"),
    "NO": ("New Orleans Saints", "#D3BC8D"),
    "NYG": ("New York Giants", "#0B2265"),
    "NYJ": ("New York Jets", "#125740"),
    "OAK": ("Oakland Raiders", "#A5ACAF"),
    "PHI": ("Philadelphia Eagles", "#004C54"),
    "PIT": ("Pittsburgh Steelers", "#FFB612"),
    "SEA": ("Seattle Seahawks", "#69BE28"),
    "SF": ("San Francisco 49ers", "#AA0000"),
    "TB": ("Tampa Bay Buccaneers", "#D50A0A"),
    "TEN": ("Tennessee Titans", "#4B92DB"),
    "WAS": ("Washington Commanders", "#5A1414"),
}

# A franchise that moved and so changed its code: the first or last season each code was used.
# A code that is not listed was used in every season, so 32 codes are live in any one season
# (OAK until 2019, LV from 2020). The Teams checklist and the mid-season trade update read this.
# `twin` names the other code of the same franchise, so the checklist keeps a tick across the move.
TEAM_ERAS: dict[str, dict[str, int | str]] = {
    "OAK": {"last": 2019, "twin": "LV"},
    "LV": {"first": 2020, "twin": "OAK"},
}


def is_active(code: str, season: int) -> bool:
    """Whether a team code was in use in a season."""
    era = TEAM_ERAS.get(code, {})

    return era.get("first", season) <= season <= era.get("last", season)
