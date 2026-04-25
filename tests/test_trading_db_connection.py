"""Connection factory: WAL mode, pragmas, row_factory."""

import sqlite3
from pathlib import Path

from src.persistence.trading_db.connection import create_connection


def test_wal_mode_enabled(tmp_path: Path):
    conn = create_connection(tmp_path / "test.db")
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert mode.lower() == "wal"
    finally:
        conn.close()


def test_foreign_keys_on(tmp_path: Path):
    conn = create_connection(tmp_path / "test.db")
    try:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        conn.close()


def test_row_factory_is_row(tmp_path: Path):
    conn = create_connection(tmp_path / "test.db")
    try:
        assert conn.row_factory is sqlite3.Row
    finally:
        conn.close()


def test_busy_timeout_set(tmp_path: Path):
    conn = create_connection(tmp_path / "test.db")
    try:
        # busy_timeout pragma returns milliseconds
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    finally:
        conn.close()
