"""Shared pytest fixtures.

Points DATABASE_URL at an ephemeral sqlite file *before* anything imports
`main`, since main.py resolves its engine at import time — setting the env
var inside a fixture would be too late for the first `from main import ...`.
"""

from __future__ import annotations
import os
import socket
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

_TEST_DB_DIR = tempfile.mkdtemp(prefix="lines_shines_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_TEST_DB_DIR) / 'test.db'}"

import pytest
import uvicorn
from fastapi.testclient import TestClient
from database.db_models import (
    Base,
    NCAAFPassBlockStat,
    NCAAFPassRushStat,
    NCAAFTeam,
    NFLPassBlockStat,
    NFLPassRushStat,
    NFLTeam,
)
from main import app, engine, SessionLocal

REPO_ROOT = Path(__file__).resolve().parent.parent

# A test that uses one of these fixtures drives a real browser; the Claude Code CI gate skips them.
BROWSER_FIXTURE_NAMES = {"page", "live_server_url", "chromium_browser", "open_page"}


def pytest_collection_modifyitems(items):
    """Mark every browser test, so `pytest -m "not browser"` skips them without editing each file."""
    for item in items:
        if BROWSER_FIXTURE_NAMES & set(item.fixturenames):
            item.add_marker(pytest.mark.browser)


@pytest.fixture(scope="session", autouse=True)
def _create_tables():
    Base.metadata.create_all(engine)
    yield


@pytest.fixture()
def client():
    return TestClient(app)


@pytest.fixture()
def seeded_db():
    """Wipe and load a small, deterministic dataset for API-level tests."""
    with SessionLocal() as sess:
        sess.query(NFLPassRushStat).delete()
        sess.query(NFLPassBlockStat).delete()
        sess.query(NFLTeam).delete()
        sess.commit()

        sess.add(
            NFLTeam(code="BUF", full_name="Buffalo Bills", primary_color="#00338D")
        )
        sess.add(
            NFLTeam(code="MIA", full_name="Miami Dolphins", primary_color="#008E97")
        )

        sess.add(
            NFLPassRushStat(
                season=2025,
                position="ED",
                team_code="BUF",
                player_id=1001,
                player="T. Test",
                abbr_name="T. Test",
                games=17,
                pr_opp=300,
                tps_pr_opp=120,
                wins=40,
                tps_wins=15,
                pressures=60,
                tps_pressures=24,
                havoc=24,
                tps_havoc=9,
                batted_passes=6,
                tps_batted_passes=2,
                pass_cov_percent=8.0,
                tps_pass_cov_percent=5.0,
                win_rate=15.0,
                tps_win_rate=18.0,
                pressure_rate=20.0,
                tps_pressure_rate=25.0,
                havoc_rate=8.0,
                tps_havoc_rate=10.0,
                prp=6.0,
                tps_prp=7.5,
                batted_pass_rate=2.0,
                tps_batted_pass_rate=1.667,
            )
        )

        # Second position within same season/category as ED row above,
        # so a no-position request has something real to aggregate.
        # See `test_pass_rush_no_position_returns_all_positions`.
        sess.add(
            NFLPassRushStat(
                season=2025,
                position="DI",
                team_code="BUF",
                player_id=1002,
                player="D. Test",
                abbr_name="D. Test",
                games=17,
                pr_opp=280,
                tps_pr_opp=110,
                pass_cov_percent=12.0,
                tps_pass_cov_percent=10.0,
                win_rate=12.0,
                tps_win_rate=14.0,
                pressure_rate=18.0,
                tps_pressure_rate=22.0,
                havoc_rate=7.0,
                tps_havoc_rate=9.0,
                prp=5.0,
                tps_prp=6.5,
            )
        )

        sess.add(
            NFLPassBlockStat(
                season=2025,
                position="T",
                team_code="MIA",
                player_id=2001,
                player="O. Line",
                abbr_name="O. Line",
                games=17,
                non_spike_pb_snaps=500,
                tps_non_spike_pb_snaps=200,
                pressures=40,
                tps_pressures=18,
                havoc=15,
                tps_havoc=5,
                allowed_pressure_pct=5.0,
                tps_allowed_pressure_pct=6.0,
                allowed_havoc_pct=2.0,
                tps_allowed_havoc_pct=3.0,
                pbe=95.0,
                tps_pbe=92.0,
                penalties=4,
                penalty_rate=0.8,
            )
        )

        # Second position, mirrors pass-rush DI row above.
        sess.add(
            NFLPassBlockStat(
                season=2025,
                position="G",
                team_code="MIA",
                player_id=2002,
                player="G. Uard",
                abbr_name="G. Uard",
                games=17,
                non_spike_pb_snaps=450,
                tps_non_spike_pb_snaps=180,
                allowed_pressure_pct=4.0,
                tps_allowed_pressure_pct=5.0,
                allowed_havoc_pct=1.5,
                tps_allowed_havoc_pct=2.5,
                pbe=96.0,
                tps_pbe=93.0,
            )
        )

        sess.commit()

    yield


@pytest.fixture()
def seeded_ncaaf_db():
    """Wipe and load a small college dataset: Akron (2024-2025) and Alabama (2025
    only) are the main pair; Ball State plays in 2024 only, so it is absent from
    2025, the latest season the page loads on -- a school the Teams checklist
    first sees on a switch to an earlier season."""
    with SessionLocal() as sess:
        sess.query(NCAAFPassRushStat).delete()
        sess.query(NCAAFPassBlockStat).delete()
        sess.query(NCAAFTeam).delete()
        sess.commit()

        sess.add(NCAAFTeam(franchise_id=102, full_name="Akron"))
        sess.add(NCAAFTeam(franchise_id=103, full_name="Alabama"))
        # Ball State plays in 2024 only, so it is absent from the latest season
        # (2025) the page loads on -- a school first seen only on a season switch.
        sess.add(NCAAFTeam(franchise_id=109, full_name="Ball State"))

        metric_values = dict(
            games=12,
            pr_opp=200,
            tps_pr_opp=80,
            pass_cov_percent=8.0,
            tps_pass_cov_percent=5.0,
            win_rate=15.0,
            tps_win_rate=18.0,
            pressure_rate=20.0,
            tps_pressure_rate=25.0,
            havoc_rate=8.0,
            tps_havoc_rate=10.0,
            prp=6.0,
            tps_prp=7.5,
        )
        for season, team_code, conference, player_id, player in (
            (2024, 102, "MAC", 5001, "A. Akron"),
            (2024, 109, "MAC", 5004, "D. Cardinal"),
            (2025, 102, "MAC", 5001, "A. Akron"),
            (2025, 103, "SEC", 5002, "B. Bama"),
        ):
            sess.add(
                NCAAFPassRushStat(
                    season=season,
                    position="ED",
                    team_code=team_code,
                    conference=conference,
                    player_id=player_id,
                    player=player,
                    abbr_name=player,
                    **metric_values,
                )
            )

        sess.add(
            NCAAFPassBlockStat(
                season=2025,
                position="T",
                team_code=103,
                conference="SEC",
                player_id=5003,
                player="C. Tackle",
                abbr_name="C. Tackle",
                games=12,
                non_spike_pb_snaps=400,
                tps_non_spike_pb_snaps=150,
                allowed_pressure_pct=5.0,
                tps_allowed_pressure_pct=6.0,
                allowed_havoc_pct=2.0,
                tps_allowed_havoc_pct=3.0,
                pbe=95.0,
                tps_pbe=92.0,
            )
        )
        sess.commit()

    yield


@pytest.fixture()
def live_server_url(seeded_db):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    )

    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    for _ in range(100):
        if server.started:
            break

        time.sleep(0.05)

    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


# What every browser test file waited for before it drove the page: the app holds its metadata and
# its applied filters (and, for some files, a slice of records).
APP_READY_JS = "async () => { const d = await import('/data.js'); return !!(d.metadata && d.appliedFilters); }"
RECORDS_READY_JS = "async () => { const d = await import('/data.js'); return !!(d.metadata && d.appliedFilters && d.currentRecords.length); }"

WAIT_TIMEOUT_SECONDS = 30.0
WAIT_POLL_MILLISECONDS = 50


def wait_until(
    page, expression: str, arg=None, timeout_seconds: float = WAIT_TIMEOUT_SECONDS
) -> None:
    """Poll the expression in the page until it is truthy; unlike `page.wait_for_function`, it waits for an async one.

    Playwright treats the Promise an `async` function returns as truthy and returns at once,
    so a wait written that way never waited and only passed when the page happened to be ready.
    """
    sync_api = pytest.importorskip("playwright.sync_api")
    deadline = time.monotonic() + timeout_seconds
    last_error = None

    while True:
        try:
            if page.evaluate(expression, arg):
                return

        except sync_api.Error as exc:
            # The page is still loading its modules or navigating, so look again.
            last_error = exc

        if time.monotonic() > deadline:
            raise AssertionError(
                f"Timed out after {timeout_seconds} s waiting for: {expression} (last error: {last_error})"
            )

        page.wait_for_timeout(WAIT_POLL_MILLISECONDS)


LOCAL_HOSTS = ("127.0.0.1", "localhost")


def _answer_local_requests_only(route) -> None:
    if urlparse(route.request.url).hostname in LOCAL_HOSTS:
        route.continue_()

    else:
        route.abort()


def _keep_requests_local(browser) -> None:
    """Makes every page of this browser fail any request to another host at once.

    index.html loads Google Fonts and Font Awesome from their CDNs, and the `load` event that
    `page.goto()` waits for waits for them too. A CDN that is slow or silent on the CI runner then
    failed a test in its setup with "Page.goto: Timeout 30000ms exceeded", whatever the test was
    about. The tests need only the app, so nothing outside the live server is fetched.
    """
    new_context = browser.new_context

    def local_context(*args, **kwargs):
        context = new_context(*args, **kwargs)
        context.route("**/*", _answer_local_requests_only)

        return context

    def local_page(**kwargs):
        return local_context(**kwargs).new_page()

    browser.new_context = local_context
    browser.new_page = local_page


@pytest.fixture()
def chromium_browser():
    """Headless Chromium that fetches nothing outside the live server.

    A missing browser skips the test, unless REQUIRE_CHROMIUM is set (CI does).
    """
    sync_api = pytest.importorskip("playwright.sync_api")

    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()

        except Exception as exc:  # Browser binary not installed.
            message = f"chromium unavailable: {exc}"

            if os.environ.get("REQUIRE_CHROMIUM"):
                pytest.fail(message)

            pytest.skip(message)

        _keep_requests_local(browser)

        yield browser
        browser.close()


@pytest.fixture()
def open_page(chromium_browser):
    """A function that opens a page at a URL, waits until the app is ready and returns it.

    `viewport` is {"width", "height"} or None for Playwright's default. `ready_js` is a
    JavaScript function the page must make truthy (None waits for nothing). `settle` waits for the
    network to go quiet and then checks `ready_js` again, for a page that redraws once its logos load.
    The page closes with the browser at the end of the test.
    """

    def _open(
        url: str,
        viewport: dict | None = None,
        ready_js: str | None = None,
        settle: bool = False,
    ):
        page = (
            chromium_browser.new_page(viewport=viewport)
            if viewport
            else chromium_browser.new_page()
        )
        page.goto(url)

        if ready_js:
            wait_until(page, ready_js)

        if settle:
            page.wait_for_load_state("networkidle")
            wait_until(page, ready_js)

        return page

    return _open
