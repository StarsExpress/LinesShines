# Backend, data pipeline, deploy and tests

> **Load when:** changing ingestion, DB schema/models, API routes, team codes, deploy, or tests.
> Split from the former CLAUDE.md "Architecture" section on 2026-10-17. The original text is kept, apart from a few small later edits and
> appended sections marked "carried over from the retired `BLUEPRINT.md`".
> Cross-references like "see X above/below" point to another file in this folder — look them up in `INDEX.md`.

**Pipeline: raw PFF export → preprocessing → xlsx → ingestion → DB → API → frontend.**

1. `data/nfl/front_7_pass_rush/{season}.csv` and `data/nfl/ol_pass_block/{season}.csv` are raw PFF exports
   (one row per player-season).

2. `preprocessing/preprocess.py [--league nfl] [--seasons {season ...}]` (without `--league` both leagues run, NFL first and then NCAAF, and `--seasons` applies to both; without `--seasons` every `{season}.csv` of the league is processed) calls
   `preprocessing/front_7.py` and `preprocessing/offensive_line.py`, which each read the season CSV,
   rename PFF's snake_case columns to display names via `utils/renamers.py`, compute derived rate
   metrics (Havoc Rate, Pressure Rate, and their TPS/"true pass set" variants) through the shared
   `percent_of()` helper in `preprocess.py`, split by position
   into separate sheets written by the shared `write_position_sheets()` helper, and write `data/nfl/{front_7_pass_rush,ol_pass_block}/{season}.xlsx` (`config.NFL_DATA_PATH`; the `League` enum in `config/leagues.py` picks the league's folder, `data/ncaaf/` for the college side, and `preprocessing/preprocess.py` also builds the paths and checks the required columns first).

3. `database/db_ingestion.py [--league {nfl,ncaaf}]` (without `--league` both leagues load through `ingest_league()`, NFL first because the college run rebuilds the Career members from the NFL tables too) reads those xlsx workbooks and upserts rows into that league's tables: `nfl_pass_rush_stats` /
   `nfl_pass_block_stats`, or `ncaaf_pass_rush_stats` / `ncaaf_pass_block_stats`. One `ingest_category()` body loads every category, driven by a `_Category`
   descriptor (`LEAGUE_CATEGORIES` lists each league's two); the required-column check and the row building read the one column declaration in
   `database/columns.py` (`ingest_pass_rush` / `ingest_pass_block` and the `ingest_ncaaf_*` pair remain as thin wrappers). The NFL team key is the `Team` code; the college key is the workbook's `Franchise Id` (into `team_code`), and each college row also carries the `Conference` attached at conversion. The league's team table is filled first (`LEAGUE_TEAM_UPSERTS`: `nfl_teams` from `teams/nfl.py`, `ncaaf_teams` from `teams/ncaaf.py`, colours unset). Every row carries PFF's `player_id` (NOT NULL; a null Player Id or a missing required column raises `ValueError`), and the unique key is `(season, position, player_id)`. It's idempotent by deleting all rows for a given `(season, position)` slice
   and bulk-reinserting — simpler and dialect-portable vs. per-row upsert. Must be run from the
   repo root; it locates the repo root by walking up for a `.gitignore` marker, and resolves the
   data directory via `--data-dir` / `LINESHINES_DATA_DIR` / `LINESHINES_REPO_ROOT` env vars, in
   that precedence order. `--seasons`' default is no longer a hardcoded list —
   `_discover_seasons()` scans both category subdirs of the league's folder for `{season}.xlsx` files (a clean 4-digit-year
   stem; `.csv` and any malformed filename are skipped, not erred on) and takes the **union** across
   `front_7_pass_rush`/`ol_pass_block`, since the two categories have no joint table and it's fine
   for one to get a season's file before the other. It runs after the arguments are parsed, so
   `--data-dir` is honoured; an explicit `--seasons` still overrides it.
   **Career members (college only).** The college run ends by rebuilding `ncaaf_pass_rush_career_members` and
   `ncaaf_pass_block_career_members` (`database/career.py`: `player_id` and a `CareerStatus`), whole, never
   incrementally. `NFL Alumni` = the `player_id` also in the NFL table of the same category; `Prospects` = a row in `MAX(season)` of the college table (read from the table, never from `--seasons`) and
   not NFL Alumni. The NFL run never rebuilds them, so run the NFL ingestion first when both run. The college
   pass-rush table also keeps four snap counts (`pass_rush_snaps`, `pass_play_snaps` and the TPS pair) that
   only the Career merge reads; they are not in `PASS_RUSH_DATA_COLUMNS` and never in the API payload.
   **Career API.** `build_career_router()` is mounted at `/api/ncaaf/career`: `/metadata` (statuses, per-category
   positions, metrics, `threshold_field`, one default threshold per status, teams, conference order, and
   `team_conferences` = `{franchise_id: [conferences its members last played in]}`; a school can list two, e.g. UCLA
   is Pac-12 for a member whose last year was 2023 and B1G for one whose last year was 2024) and `/pass_rush`, `/pass_block` (optional
   `position`, 400 if unknown). A record is a member's whole college career as one row
   (`database/career_merge.py`, `GROUP BY player_id`): counts summed, rates weighted by their own denominator,
   Pass Cov Percent rebuilt from the snap counts; the name, position, team and conference are those of the last
   season. Every member is sent; the thresholds are applied in the browser (INVARIANTS 5).

   **NFL TPS Proportion % baseline (college charts).** `database/nfl_baseline.py` takes, for each NFL season, each team's center (`C`) with the most `Non Spike PB Snaps` (a tie goes to the lower `player_id`; a center without snaps or a TPS count is not measured), the median of their TPS Proportion %, and stores it in `nfl_tps_proportion_medians` (`season`, `center_median`, `team_count`). The NFL run rebuilds that table whole at its end (every season in the stat table, whatever `--seasons` says) because the web process cannot see an ingestion the owner runs on his computer. `python -m database.nfl_baseline` rebuilds it alone: `create_all` makes the new table at deploy, but it stays empty until the NFL ingestion or this command runs, and until then the value is `null` and no line is drawn. `nfl_tps_proportion_baseline()` is the average of the stored medians to one decimal. Both college `/metadata` routes return it as `nfl_tps_proportion_baseline` (`/api/ncaaf` through `_LeagueApi.shows_nfl_baseline`, `/api/ncaaf/career` always); the NFL route never does. A mid-season trade changes a `team_code` between ingests, so the stored value can lag by up to a week. How the chart draws it: `CHART-RENDERING.md`.

4. `database/db_models.py` defines the SQLAlchemy schema (`NFLTeam`, `NFLPassRushStat`, `NFLPassBlockStat`; the `nfl_` prefix leaves room for NCAAF tables). The stat tables take their
   columns from mixins — `StatIdentityMixin` (id, season, position, player_id, player, abbr_name, games),
   `PassRushMetricsMixin` and `PassBlockMetricsMixin` — so the college tables can reuse them later; only the
   team foreign key and the table-level names stay per class. The metric attributes match the single column
   declaration in `database/columns.py` (a test asserts this), which also drives the
   `pass_rush_row_to_dict` / `pass_block_row_to_dict` serializers via `row_to_payload()`. The serializers
   intentionally reproduce PFF's original space-and-mixed-case column names (e.g. `"PR Opp"`, `"TPS Havoc Rate"`)
   in the API JSON payload — this keeps the frontend's key names stable across the CSV→xlsx→DB migration.

5. `main.py` is the FastAPI app. The three data endpoints are built by `build_api_router(league)`, a
   factory that takes a `_LeagueApi` (the league, its team model and key, its two `_CategoryApi` category
   configs) and returns an `APIRouter` with `/metadata`, `/pass_rush` and `/pass_block`. One router per
   league is mounted under its own prefix: `/api/nfl/...` and `/api/ncaaf/...` (the old unprefixed
   `/api/metadata` etc. no longer exist). Endpoints are season-filtered and DB-backed; `position` is an
   *optional* query param — omitted, it returns every position in the category in one response. The college
   metadata adds `conference_order` and `team_conferences` (`{season: {franchise_id: conference}}`, read from
   the loaded rows), and its `teams` are keyed by franchise id with no colour (the frontend falls back to a
   neutral grey). The NFL metadata adds `team_eras` (`teams/nfl.py`'s `TEAM_ERAS`: the Raiders' `OAK` is last used in 2019 and `LV` first in 2020, so `TEAMS` has 33 codes and 32 are live in a season; `upsert_nfl_teams` stores both). College thresholds are their own (`NCAAF_DEFAULT_THRESHOLDS` 220 / 300 and
   `NCAAF_DYNAMIC_THRESHOLDS` in `config/thresholds.py`). Measured on the real data (2025/2026): the biggest college
   response (pass rush) is about 500 KB raw against about 150 KB for the NFL (the app compresses every
   response of 1,000 bytes or more with `GZipMiddleware`, about 65 KB for that one). `/health` stays a plain route.
   The pages: `PAGES` lists each page (`/` NFL Season, `/ncaaf-season` NCAAF Season), its league, subtitle
   (eyebrow), the `byline` (the text under it: the NFL page keeps the "No Line No Shine." text, NCAAF Season and Career each have their own), tab title and navigation label; `render_page()` fills them into `index.html` together with the
   navigation and the `window.LEAGUE` object the frontend reads (see `FRONTEND-STRUCTURE.md`). It also mounts `frontend/` as static
   files (mounted *last* so `/api/*` routes take precedence) and `frontend/images/team_logos/`
   under `/logos/` (NFL logos at `/logos/nfl/{team code}.png`, NCAAF logos at `/logos/ncaaf/{franchise_id}.png`). `index.html` is served through `render_page()`, which replaces `{{VERSION}}`
   with the Railway commit SHA for cache-busting on deploy, plus the per-page placeholders above.

**Configuration** lives in the `config/` package (2026-10-31, split out of the former single `config.py` with no behaviour
change): `leagues.py` (the `League` and `CareerStatus` enums, the data paths), `metrics.py` (position names, rounding, the
metric notes) and `thresholds.py` (the default and dynamic thresholds and `resolve_default_threshold()`). `config/__init__.py`
re-exports every name, so code keeps writing `from config import League`. A test that patches a value must patch the
submodule that defines it (`config.leagues`), because the package-level name is only a re-export. The dynamic thresholds the
owner sets by hand each week are in `config/thresholds.py`.

**Team codes** follow PFF's spellings (e.g. `ARZ`, `BLT`, `CLV`, `HST`, not the more common
`ARI`/`BAL`/`CLE`/`HOU`), defined once in `teams/nfl.py` and used by both ingestion (team
upsert) and `/api/nfl/metadata` (colors, full names) — the frontend never hardcodes team data.

**College scope and conference.** The scope (SEC, B1G, ACC, Big 12, Pac-12, MAC, Notre Dame; 90 schools) is applied at conversion by `apply_league_scope()`, not at load, and a team is keyed by `franchise_id`. The conference comes from `teams/ncaaf.py`: a stint table per scoped `franchise_id` (`conference_of(franchise_id, season)`), because membership changes with realignment; the Pac-12 label follows each season's actual members (two schools in 2024 and 2025, eight in 2026). A school deliberately out of scope (FCS teams, Group of Five schools outside the MAC, Idaho with franchise id 185 in the 2014 to 2017 exports) returns `None` and its rows are dropped silently; a `franchise_id` the table does not know at all raises an error naming the school and season. Widening the scope means extending that file and converting again. Liberty and New Mexico State are absent from the 2022 files (both out of scope) and are not chased. Tests: `tests/test_teams_ncaaf.py`.

**Midseason trades.** `database/midseason_trades.py` moves a traded player to his new team between the weekly ingests (PFF's next-week CSV reflects the trade anyway). `update_traded_player_team(player_name, new_team, local=True)` updates the current season only (the season is the calendar year, since the trade deadline is early November, so there is no season argument), across both stat tables, with the same `local` flag as the ingestion (`local=False` updates Railway). `new_team` is a PFF team code; an unknown code, a wrong name or a season not ingested yet prints a message and changes nothing. `update_traded_players(*trades, local=True)` applies several `(player, team)` pairs and skips a bad entry while the rest run. Tests: `test_midseason_trades.py`. Command: `COMMANDS.md`.

**Deploy**: Railway, per `Procfile` (`uvicorn main:app`). `RAILWAY_GIT_COMMIT_SHA` env var drives
frontend cache-busting; `DATABASE_URL` (Postgres, `postgres://` scheme) is rewritten in
`database/session.py` (`_resolve_database_url`, which also holds the engine and `SessionLocal`) to
`postgresql+psycopg://` for the psycopg3 driver.

**Which database a command writes.** The web app and the tests read `DATABASE_URL` from the environment when `database/session.py` is imported. The database commands (ingestion, the baseline, the trade update) instead call `use_database(local)` from there, which rebinds `SessionLocal` (so they use `database_engine()`, never a name imported at the top): `local=True`, the default, is the local SQLite file whatever is exported in the shell; `local=False` (`--remote` on the command line) is the `DATABASE_URL` in the repo-root `.env`, read from the file without touching the environment. A missing file or key stops the run before anything is written, and every run prints which database it is on. Tests: `test_database_target.py`.

**Adding a column to `db_models.py`.** `Base.metadata.create_all(engine)` (see "Tests" below) only creates tables
that don't exist yet; it never alters a table already present. So before it runs, the ingestion
(`rebuild_changed_tables()` in `database/db_ingestion.py`, helpers in `database/table_schema.py`) compares the
columns of every table the league writes (`LEAGUE_TABLES`: the team table, the stat tables, and the Career members
or the baseline table) with their models, drops the ones that differ and lets `create_all` rebuild them; a table
that matches is never dropped. The check compares column names only (a changed type is not seen). A drop empties
every season, so it only happens when the run covers all of the league's seasons (no `--seasons`) and after every
workbook has passed its required-column check; a changed team table takes the stat tables with it, since they
point at it. Then ingest as usual (NFL first, since the college run rebuilds the Career members); `--remote` does
the same on Railway, with no `ALTER TABLE` by hand. Earlier columns (`prp`/`tps_prp`, the Volume counts, the
penalties) were added by a hand-run `ALTER TABLE` or `drop`. Tests:
`test_table_schema.py`.

**Tests** (`tests/`) use an ephemeral sqlite DB per session (`conftest.py`), a `seeded_db` fixture
with a couple of hand-built rows for API-level assertions, and FastAPI's `TestClient`. Real schema
migrations aren't set up yet — `Base.metadata.create_all(engine)` runs at app startup; the code
comments call out Alembic as the intended path once the schema needs to evolve. `conftest.py` also
provides `live_server_url` (uvicorn on a free port in a daemon thread, over the seeded test DB) for
the Playwright browser tests (`test_teams_info_popover.py`, `test_install_links.py`,
`test_popup_position.py`); pure frontend functions with no JS test runner in the repo are
unit-tested by importing the served module inside Chromium (`import('/popup-position.js')`). Headless
Chromium can't emulate `display-mode: standalone` or pinch-zoom, so those are covered by checking the
served CSS rule and by firing synthetic `visualViewport` events respectively.
