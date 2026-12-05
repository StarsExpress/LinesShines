# test_table_schema.py

> **Add tests here when:** changing `database/table_schema.py`, or the part of `database/db_ingestion.py` that drops a league's tables whose columns changed (`rebuild_changed_tables`, `LEAGUE_TABLES`).

- **Kind:** pure Python.
- **Needs:** nothing beyond sqlalchemy and pandas; each test uses an in-memory sqlite database and a temporary data folder.
- **Covers:** a table with exactly the model's columns, and a table that does not exist yet, are not mismatched; a table lacking a column, or holding an extra one, is, and after a drop `create_all` brings it back with the full columns; a league whose tables all match loses nothing; only the changed table is dropped, with the others and their rows kept; a changed team table takes the stat tables with it (they point at it); a run that leaves some of the league's seasons out refuses to drop, so a partial run never empties the rest; a workbook that lacks a required column stops the run before any table is dropped.
- **Not here:** the headers a normal load requires -> `TEST_DB_INGESTION.md`; the table names and columns themselves -> `TEST_DB_MODELS.md`.
- **Known gaps:** only column names are compared, so a changed type or key is not noticed (and not tested); Postgres is not exercised.
