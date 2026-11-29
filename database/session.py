"""Database engine and session factory, shared by the API and the ingestion.

Split out of `main.py` so `database/db_ingestion.py` can reach the engine
without importing `main` (which would pull in the whole FastAPI app). Both the
SQLite (local dev) and PostgreSQL (Railway) branches behave exactly as before.

The web app and the tests read `DATABASE_URL` from the environment when this module is
imported. The ingestion and the other database commands instead call `use_database(local)`,
which picks the database by that one flag: the local SQLite file, or the `DATABASE_URL` in the
repo-root `.env` (Railway), so no shell `export` or `unset` is ever needed.
"""

from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

LOCAL_DATABASE_URL = "sqlite:///./data/lines_shines.db"
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
DATABASE_URL_NAME = "DATABASE_URL"


def _normalize_database_url(url: str) -> str:
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]

    # Force SQLAlchemy to use psycopg3, which is installed as `psycopg[binary]`.
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]

    return url


def _resolve_database_url() -> str:
    return _normalize_database_url(
        os.environ.get(DATABASE_URL_NAME, LOCAL_DATABASE_URL)
    )


def _build_engine(url: str) -> Engine:
    engine_kwargs = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        # SQLite locally: relax the same-thread guard so uvicorn's threadpool
        # can serve requests off the main import thread.
        engine_kwargs["connect_args"] = {"check_same_thread": False}

    return create_engine(url, **engine_kwargs)


DATABASE_URL = _resolve_database_url()
engine = _build_engine(DATABASE_URL)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def _database_url_from_env_file() -> str:
    """Read `DATABASE_URL` from the repo-root `.env` without touching the process environment."""
    if not ENV_FILE.is_file():
        raise SystemExit(f"--remote needs {ENV_FILE}, which does not exist.")

    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        name, separator, value = line.strip().partition("=")
        if separator and name.strip() == DATABASE_URL_NAME:
            return value.strip().strip("'\"")

    raise SystemExit(f"--remote needs {DATABASE_URL_NAME} in {ENV_FILE}.")


def database_engine() -> Engine:
    """The engine `SessionLocal` is bound to right now, which `use_database` may have swapped."""
    return SessionLocal.kw["bind"]


def use_database(local: bool = True) -> None:
    """Point `SessionLocal` at the local SQLite file (`local`) or at the `.env` database (Railway).

    `local=True` ignores a `DATABASE_URL` exported in the shell on purpose, so a forgotten export
    can never send a default run to production. Prints where the run is writing, never a password.
    """
    global engine

    url = LOCAL_DATABASE_URL if local else _database_url_from_env_file()
    engine = _build_engine(_normalize_database_url(url))
    SessionLocal.configure(bind=engine)

    if local:
        print(f"Database: local ({LOCAL_DATABASE_URL})")

    else:
        print(f"Database: REMOTE host {engine.url.host} (from {ENV_FILE.name})")
