"""Migration runner: applies .sql migrations in version order, idempotent.

Each migration is a numbered file ``NNN_<name>.sql`` in this directory.
Applied versions are tracked in the ``schema_migrations`` table. Calling
:func:`apply_pending` repeatedly is safe — it's a no-op once current.
"""

from __future__ import annotations

import logging
import sqlite3  # noqa: TC003

from src.persistence.trading_db.schema import INITIAL_SCHEMA_SQL, INITIAL_SCHEMA_VERSION

logger = logging.getLogger(__name__)

# Registry: (version, description, sql). In this phase the SQL comes from
# schema.INITIAL_SCHEMA_SQL. Future migrations will append to this list.
_MIGRATIONS: list[tuple[int, str, str]] = [
    (INITIAL_SCHEMA_VERSION, "initial V4-DB schema (Phase 1)", INITIAL_SCHEMA_SQL),
]


def get_current_version(conn: sqlite3.Connection) -> int:
    """Return the highest applied migration version. Zero if none applied yet.

    The ``schema_migrations`` table may not exist on a fresh DB. We detect
    that via ``sqlite_master`` rather than catching the OperationalError,
    to distinguish missing-table from other transient SQL errors.
    """
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        ("schema_migrations",),
    ).fetchone()
    if row is None:
        return 0
    current = conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()
    return int(current[0])


def apply_pending(conn: sqlite3.Connection) -> list[int]:
    """Apply any migrations with version > ``get_current_version(conn)``.

    Returns the list of versions applied (empty if already current).
    Each migration runs in its own transaction; a failure aborts the
    run and leaves earlier migrations applied.
    """
    current = get_current_version(conn)
    applied: list[int] = []
    for version, description, sql in sorted(_MIGRATIONS, key=lambda m: m[0]):
        if version <= current:
            continue
        logger.info("Applying migration %d: %s", version, description)
        conn.executescript(sql)
        conn.execute(
            "INSERT INTO schema_migrations (version, description) VALUES (?, ?)",
            (version, description),
        )
        conn.commit()
        applied.append(version)
    return applied
