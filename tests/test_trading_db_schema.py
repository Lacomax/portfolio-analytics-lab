"""Schema DDL exposes migration SQL as a module-level constant."""

from pathlib import Path

from src.persistence.trading_db import schema


def test_sql_constant_is_non_empty_string():
    assert isinstance(schema.INITIAL_SCHEMA_SQL, str)
    assert len(schema.INITIAL_SCHEMA_SQL) > 1000


def test_sql_references_all_tables():
    sql = schema.INITIAL_SCHEMA_SQL
    for table in (
        "schema_migrations",
        "positions",
        "trades",
        "snapshots",
        "decisions",
        "cash_events",
        "position_events",
        "signals",
        "breaker_events",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in sql


def test_sql_has_append_only_triggers():
    sql = schema.INITIAL_SCHEMA_SQL
    for table in ("decisions", "cash_events", "position_events", "breaker_events"):
        assert f"tr_{table}_no_update" in sql
        assert f"tr_{table}_no_delete" in sql


def test_sql_file_exists():
    sql_file = (
        Path(__file__).parent.parent
        / "src"
        / "persistence"
        / "trading_db"
        / "migrations"
        / "001_initial_schema.sql"
    )
    assert sql_file.exists()
