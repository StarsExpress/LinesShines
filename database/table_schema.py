"""Find the tables whose columns no longer match their models, and drop them.

`Base.metadata.create_all` only creates a table that is missing; it never adds a column to one
that already exists. So a new column on a model leaves the old table behind, and the next insert
fails. The ingestion compares each of its tables with the model and drops the ones that differ,
so `create_all` rebuilds them and the ingestion fills them again. Only column names are compared:
a changed type or a changed key is not noticed.
"""

from __future__ import annotations

from sqlalchemy import Engine, Table, inspect

from database.db_models import Base


def mismatched_tables(engine: Engine, tables: list[Table]) -> list[Table]:
    """The tables that exist with other columns than their model; a missing table is not one."""
    inspector = inspect(engine)
    mismatched = []

    for table in tables:
        if not inspector.has_table(table.name):
            continue

        stored_names = {column["name"] for column in inspector.get_columns(table.name)}
        model_names = {column.name for column in table.columns}
        if stored_names != model_names:
            mismatched.append(table)

    return mismatched


def drop_tables(engine: Engine, tables: list[Table]) -> None:
    """Drop the tables, the ones that reference another first."""
    Base.metadata.drop_all(engine, tables=tables)
