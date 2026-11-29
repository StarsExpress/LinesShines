# test_database_target.py

> **Add tests here when:** changing `use_database` or the `.env` reading in `database/session.py`, or adding a command that writes to the database and so needs the same `local` flag.

- **Kind:** pure Python.
- **Needs:** nothing; each test writes its own temporary `.env` and an autouse fixture restores the session's binding afterwards.
- **Covers:** `local=True` is the default and uses the local SQLite file even when a `DATABASE_URL` is exported in the shell; `local=False` binds `SessionLocal` to the `DATABASE_URL` in the `.env` (quotes stripped, other keys ignored); a missing `.env` file or key stops with a clear message and leaves the old binding untouched; `postgres://` and `postgresql://` become the psycopg3 URL.
- **Not here:** that the three commands (`db_ingestion`, `nfl_baseline`, `midseason_trades`) pass the flag through -> `TEST_DB_INGESTION.md` and `TEST_MIDSEASON_TRADES.md`.
- **Known gaps:** a real Postgres connection is never opened.
