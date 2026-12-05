"""SQLAlchemy models for the Game of Trenches database.

Portable across SQLite (local dev) and PostgreSQL (Railway prod) —
the only dialect-specific concern is autoincrement, which SQLAlchemy
handles transparently for `Integer` primary keys.

Every NFL table, constraint and index carries an `nfl` prefix (`nfl_teams`,
`uq_nfl_pr_...`, `idx_nfl_pb_...`) so the college tables can sit beside them
in the same database as `ncaaf_...`. The stat tables are keyed by PFF's
`player_id` (one row per player per season and position), which is also the
id the college files use.

The identity and metric columns live in mixins (`StatIdentityMixin`,
`PassRushMetricsMixin`, `PassBlockMetricsMixin`) so the college tables can reuse
them in a later PR; only the team foreign key and the table-level names differ
per league. The metric attributes match `database/columns.py` (checked by a test),
which also drives the API serializers below.
"""

from __future__ import annotations

from sqlalchemy import (
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, relationship

from database.columns import (
    PASS_BLOCK_DATA_COLUMNS,
    PASS_RUSH_DATA_COLUMNS,
    row_to_payload,
    with_tps_proportion,
)


class Base(DeclarativeBase):
    pass


class StatIdentityMixin:
    """Columns every stat row carries, whatever the league or category.

    The team foreign key is left to each table, because it points at that
    league's team table (`nfl_teams` here, `ncaaf_teams` later).
    """

    id = Column(Integer, primary_key=True, autoincrement=True)
    season = Column(Integer, nullable=False)

    position = Column(String(4), nullable=False)  # DI / ED, or T / G / C.
    player_id = Column(Integer, nullable=False)  # PFF player id.
    player = Column(String, nullable=False)
    abbr_name = Column(String, nullable=False)

    games = Column(Integer)


class PassRushMetricsMixin:
    """The front-7 pass-rush metric columns (see `PASS_RUSH_DATA_COLUMNS`)."""

    pr_opp = Column(Integer)  # PR Opp.
    tps_pr_opp = Column(Integer)  # TPS PR Opp.

    # The counts behind Win Rate, Pressure Rate and Havoc Rate (shown as the Volume on the card).
    wins = Column(Integer)  # Wins.
    tps_wins = Column(Integer)  # TPS Wins.
    pressures = Column(Integer)  # Pressures = Sacks + Hits + Hurries.
    tps_pressures = Column(Integer)  # TPS Pressures.
    havoc = Column(Integer)  # Havoc = Sacks + Hits.
    tps_havoc = Column(Integer)  # TPS Havoc.

    # The passes a rusher knocked down at the line, and their rate per PR Opp.
    batted_passes = Column(Integer)  # Batted Passes.
    tps_batted_passes = Column(Integer)  # TPS Batted Passes.

    pass_cov_snaps = Column(Integer)  # Pass Cov Snaps = Pass Play Snaps - PR Snaps.
    tps_pass_cov_snaps = Column(Integer)  # TPS Pass Cov Snaps.

    pass_cov_percent = Column(Float)  # Pass Cov Percent = 100 - Pass Rush Percent.
    tps_pass_cov_percent = Column(Float)  # TPS Pass Cov Percent.

    win_rate = Column(Float)  # Win Rate.
    tps_win_rate = Column(Float)  # TPS Win Rate.

    pressure_rate = Column(Float)  # Pressure Rate.
    tps_pressure_rate = Column(Float)  # TPS Pressure Rate.

    havoc_rate = Column(Float)  # Havoc Rate.
    tps_havoc_rate = Column(Float)  # TPS Havoc Rate.

    prp = Column(Float)  # PRP.
    tps_prp = Column(Float)  # TPS PRP.

    batted_pass_rate = Column(Float)  # Batted Pass Rate.
    tps_batted_pass_rate = Column(Float)  # TPS Batted Pass Rate.


class PassBlockMetricsMixin:
    """The offensive-line pass-block metric columns (see `PASS_BLOCK_DATA_COLUMNS`)."""

    non_spike_pb_snaps = Column(Integer)  # Non Spike PB Snaps.
    tps_non_spike_pb_snaps = Column(Integer)  # TPS Non Spike PB Snaps.

    # The counts behind Allowed Pressure % and Allowed Havoc % (shown as the Volume on the card).
    pressures = Column(Integer)  # Pressures allowed.
    tps_pressures = Column(Integer)  # TPS Pressures allowed.
    havoc = Column(Integer)  # Havoc allowed = Sacks + Hits allowed.
    tps_havoc = Column(Integer)  # TPS Havoc allowed.
    penalties = Column(Integer)  # Penalties (PFF has no true-pass-set split of it).

    allowed_pressure_pct = Column(Float)  # Allowed Pressure %.
    tps_allowed_pressure_pct = Column(Float)  # TPS Allowed Pressure %.

    allowed_havoc_pct = Column(Float)  # Allowed Havoc %.
    tps_allowed_havoc_pct = Column(Float)  # TPS Allowed Havoc %.

    pbe = Column(Float)  # PBE.
    tps_pbe = Column(Float)  # TPS PBE.

    penalty_rate = Column(Float)  # Penalty Rate = Penalties / Non Spike PB Snaps.


class NFLTeam(Base):
    __tablename__ = "nfl_teams"

    code = Column(String(4), primary_key=True)
    full_name = Column(String, nullable=False)
    primary_color = Column(String(7))  # Hex like "#0085CA".

    pass_rush_stats = relationship("NFLPassRushStat", back_populates="team")
    pass_block_stats = relationship("NFLPassBlockStat", back_populates="team")


class NFLPassRushStat(StatIdentityMixin, PassRushMetricsMixin, Base):
    __tablename__ = "nfl_pass_rush_stats"

    team_code = Column(String(4), ForeignKey("nfl_teams.code"), nullable=False)

    team = relationship("NFLTeam", back_populates="pass_rush_stats")

    __table_args__ = (
        UniqueConstraint(
            "season",
            "position",
            "player_id",
            name="uq_nfl_pr_season_position_player_id",
        ),
        Index("idx_nfl_pr_filter", "season", "position"),
        Index("idx_nfl_pr_player_id", "player_id"),
    )


class NFLPassBlockStat(StatIdentityMixin, PassBlockMetricsMixin, Base):
    __tablename__ = "nfl_pass_block_stats"

    team_code = Column(String(4), ForeignKey("nfl_teams.code"), nullable=False)

    team = relationship("NFLTeam", back_populates="pass_block_stats")

    __table_args__ = (
        UniqueConstraint(
            "season",
            "position",
            "player_id",
            name="uq_nfl_pb_season_position_player_id",
        ),
        Index("idx_nfl_pb_filter", "season", "position"),
        Index("idx_nfl_pb_player_id", "player_id"),
    )


class NCAAFTeam(Base):
    __tablename__ = "ncaaf_teams"

    franchise_id = Column(Integer, primary_key=True)  # PFF's stable school id.
    full_name = Column(String, nullable=False)
    primary_color = Column(String(7))  # Hex like "#0085CA"; may be unset for now.

    pass_rush_stats = relationship("NCAAFPassRushStat", back_populates="team")
    pass_block_stats = relationship("NCAAFPassBlockStat", back_populates="team")


class NCAAFPassRushStat(StatIdentityMixin, PassRushMetricsMixin, Base):
    __tablename__ = "ncaaf_pass_rush_stats"

    # College team key is franchise_id, not a short code.
    team_code = Column(Integer, ForeignKey("ncaaf_teams.franchise_id"), nullable=False)
    conference = Column(String, nullable=False)  # Attached at conversion; in scope.

    # Behind Pass Cov Percent, for Career merge only; never in API payload.
    pass_rush_snaps = Column(Integer)  # PR Snaps.
    pass_play_snaps = Column(Integer)  # Snap Counts Pass Play.
    tps_pass_rush_snaps = Column(Integer)  # TPS PR Snaps.
    tps_pass_play_snaps = Column(Integer)  # TPS Snap Counts Pass Play.

    team = relationship("NCAAFTeam", back_populates="pass_rush_stats")

    __table_args__ = (
        UniqueConstraint(
            "season",
            "position",
            "player_id",
            name="uq_ncaaf_pr_season_position_player_id",
        ),
        Index("idx_ncaaf_pr_filter", "season", "position"),
        Index("idx_ncaaf_pr_player_id", "player_id"),
    )


class NCAAFPassBlockStat(StatIdentityMixin, PassBlockMetricsMixin, Base):
    __tablename__ = "ncaaf_pass_block_stats"

    team_code = Column(Integer, ForeignKey("ncaaf_teams.franchise_id"), nullable=False)
    conference = Column(String, nullable=False)

    team = relationship("NCAAFTeam", back_populates="pass_block_stats")

    __table_args__ = (
        UniqueConstraint(
            "season",
            "position",
            "player_id",
            name="uq_ncaaf_pb_season_position_player_id",
        ),
        Index("idx_ncaaf_pb_filter", "season", "position"),
        Index("idx_ncaaf_pb_player_id", "player_id"),
    )


class NCAAFPassRushCareerMember(Base):
    """Who is on the college Career page for the front 7 (see `database/career.py`)."""

    __tablename__ = "ncaaf_pass_rush_career_members"

    player_id = Column(Integer, primary_key=True, autoincrement=False)
    status = Column(String, nullable=False)  # A `CareerStatus` value.


class NCAAFPassBlockCareerMember(Base):
    """Who is on the college Career page for the OL (see `database/career.py`)."""

    __tablename__ = "ncaaf_pass_block_career_members"

    player_id = Column(Integer, primary_key=True, autoincrement=False)
    status = Column(String, nullable=False)  # A `CareerStatus` value.


class NFLTpsProportionMedian(Base):
    """One NFL season's median TPS Proportion % of the teams' busiest centers (see `database/nfl_baseline.py`)."""

    __tablename__ = "nfl_tps_proportion_medians"

    season = Column(Integer, primary_key=True, autoincrement=False)
    center_median = Column(Float, nullable=False)
    team_count = Column(Integer, nullable=False)  # Teams that had a center to measure.


# Serialization helpers used by main.py to keep API payload shape
# identical to what frontend already expects (space-and-mixed-case keys
# preserved so no client-side renaming is needed). Both read the one
# column declaration in database/columns.py.


def pass_rush_row_to_dict(row: NFLPassRushStat) -> dict:
    return row_to_payload(row, PASS_RUSH_DATA_COLUMNS)


def pass_block_row_to_dict(row: NFLPassBlockStat) -> dict:
    return with_tps_proportion(row_to_payload(row, PASS_BLOCK_DATA_COLUMNS))


def ncaaf_pass_rush_row_to_dict(row: NCAAFPassRushStat) -> dict:
    return {**row_to_payload(row, PASS_RUSH_DATA_COLUMNS), "conference": row.conference}


def ncaaf_pass_block_row_to_dict(row: NCAAFPassBlockStat) -> dict:
    return {
        **with_tps_proportion(row_to_payload(row, PASS_BLOCK_DATA_COLUMNS)),
        "conference": row.conference,
    }
