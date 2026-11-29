"""Tests for database/session.py's `use_database`: one flag picks the local file or the .env database."""

from __future__ import annotations
import pytest
from database import session
from database.session import SessionLocal, database_engine, use_database


@pytest.fixture(autouse=True)
def _restore_session_binding():
    original_engine = session.engine
    yield
    session.engine = original_engine
    SessionLocal.configure(bind=original_engine)


@pytest.fixture()
def env_file(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    monkeypatch.setattr(session, "ENV_FILE", path)
    return path


def test_local_is_the_default_and_ignores_an_exported_database_url(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./somewhere_else.db")

    use_database()

    assert str(database_engine().url) == session.LOCAL_DATABASE_URL


def test_not_local_reads_the_database_url_from_the_env_file(env_file, tmp_path):
    remote_file = tmp_path / "remote.db"
    env_file.write_text(
        f"NOVITA_API_KEY=abc\nDATABASE_URL='sqlite:///{remote_file}'\n",
        encoding="utf-8",
    )

    use_database(local=False)

    assert database_engine().url.database == str(remote_file)
    assert session.engine is database_engine()


def test_not_local_without_a_database_url_in_the_env_file_stops(env_file):
    env_file.write_text("NOVITA_API_KEY=abc\n", encoding="utf-8")

    with pytest.raises(SystemExit, match="DATABASE_URL"):
        use_database(local=False)


def test_not_local_without_an_env_file_stops(env_file):
    with pytest.raises(SystemExit, match="does not exist"):
        use_database(local=False)


def test_a_failed_switch_leaves_the_binding_alone(env_file):
    before = database_engine()

    with pytest.raises(SystemExit):
        use_database(local=False)

    assert database_engine() is before


@pytest.mark.parametrize(
    "given, expected",
    [
        ("postgres://u:p@h:1/db", "postgresql+psycopg://u:p@h:1/db"),
        ("postgresql://u:p@h:1/db", "postgresql+psycopg://u:p@h:1/db"),
        ("sqlite:///./x.db", "sqlite:///./x.db"),
    ],
)
def test_the_url_is_rewritten_for_psycopg3(given, expected):
    assert session._normalize_database_url(given) == expected
