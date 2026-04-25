"""Connection factory: returns a configured sqlite3.Connection.

Every callsite in V4-DB opens its connection through this function so
pragmas are consistent. The factory is cheap — SQLite open is microseconds
— and WAL mode makes open/close non-blocking for readers.
"""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

_BUSY_TIMEOUT_MS = 5000
_DB_API_TIMEOUT_S = 10.0


def create_connection(db_path: str | Path) -> sqlite3.Connection:
    """Open a new sqlite3 Connection with V4-DB pragmas applied.

    The caller owns the returned connection and must close it (or use a
    context manager). Do not cache Connection objects across threads —
    sqlite3 connections are not thread-safe by default.
    """
    conn = sqlite3.connect(str(db_path), timeout=_DB_API_TIMEOUT_S)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute(f"PRAGMA busy_timeout={_BUSY_TIMEOUT_MS}")
    conn.row_factory = sqlite3.Row
    return conn
