"""Migration runner: tracks applied versions, idempotent."""

import sqlite3
from pathlib import Path

from src.persistence.trading_db.migrations import apply_pending, get_current_version


def test_fresh_db_version_is_zero(tmp_path: Path):
    conn = sqlite3.connect(tmp_path / "test.db")
    try:
        assert get_current_version(conn) == 0
    finally:
        conn.close()


def test_apply_pending_installs_v1(tmp_path: Path):
    conn = sqlite3.connect(tmp_path / "test.db")
    try:
        apply_pending(conn)
        assert get_current_version(conn) == 1
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        assert {
            "positions",
            "trades",
            "snapshots",
            "decisions",
            "cash_events",
            "position_events",
            "signals",
            "breaker_events",
            "schema_migrations",
        }.issubset(tables)
    finally:
        conn.close()


def test_apply_pending_is_idempotent(tmp_path: Path):
    conn = sqlite3.connect(tmp_path / "test.db")
    try:
        apply_pending(conn)
        apply_pending(conn)  # second call is a no-op
        rows = conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()
        assert rows[0] == 1
    finally:
        conn.close()
