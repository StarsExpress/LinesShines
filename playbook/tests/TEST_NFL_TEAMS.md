# test_nfl_teams.py

> **Add tests here when:** changing `teams/nfl.py` (a team code, or a franchise that moves and changes its code).

- **Kind:** pure Python.
- **Needs:** nothing.
- **Covers:** `TEAMS` lists OAK and LV as two codes of the Raiders, and exactly 32 of the 33 codes are in use in any one season (2018, 2019, 2020, 2026); `is_active` says OAK through 2019 and LV from 2020.
- **Not here:** that the NFL metadata carries `team_eras` -> `TEST_API_ENDPOINTS.md`; that the Teams checklist shows one Raiders code per season and carries a tick across -> `TEST_JS_INVARIANTS.md` (`team_eras.test.mjs`); that a mid-season trade refuses OAK -> `TEST_MIDSEASON_TRADES.md`.
- **Known gaps:** none.
