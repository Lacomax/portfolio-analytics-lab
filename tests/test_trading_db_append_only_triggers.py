"""SQL triggers prevent UPDATE/DELETE on append-only tables.

These tests bypass repositories and hit raw SQL — they verify the
second layer of defense (DB-level) that holds even if a repo method
were accidentally added.
"""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from src.persistence.trading_db.connection import create_connection
from src.persistence.trading_db.migrations import apply_pending


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    c = create_connection(tmp_path / "test.db")
    apply_pending(c)
    # seed one row per append-only table
    c.execute(
        "INSERT INTO cash_events (ts, portfolio, delta_cash, reason) "
        "VALUES ('t', 'H', 1.0, 'INITIAL')"
    )
    c.execute(
        "INSERT INTO position_events (ts, portfolio, symbol, event_type, delta_shares, price) "
        "VALUES ('t', 'H', 'A', 'ENTRY', 1.0, 100.0)"
    )
    c.execute(
        "INSERT INTO breaker_events (ts, portfolio, breaker_type, state, reason) "
        "VALUES ('t', 'H', 'DAILY_LOSS', 'TRIPPED', 'x')"
    )
    c.execute("INSERT INTO decisions (ts, type) VALUES ('t', 'SCAN')")
    c.commit()
    try:
        yield c
    finally:
        c.close()


@pytest.mark.parametrize(
    "table",
    ["cash_events", "position_events", "breaker_events", "decisions"],
)
def test_update_fails(conn: sqlite3.Connection, table: str) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute(f"UPDATE {table} SET ts = 'changed' WHERE id = 1")  # noqa: S608


@pytest.mark.parametrize(
    "table",
    ["cash_events", "position_events", "breaker_events", "decisions"],
)
def test_delete_fails(conn: sqlite3.Connection, table: str) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute(f"DELETE FROM {table} WHERE id = 1")  # noqa: S608
