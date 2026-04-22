"""Schema SQL exposed as a constant for the migration runner and tests.

The canonical source is ``migrations/001_initial_schema.sql``; this
module reads it at import time and validates it is non-empty. Keeping
the SQL file separate (rather than a multi-line Python string) makes
diffing, syntax highlighting, and tooling friendlier.
"""

from __future__ import annotations

from pathlib import Path

_MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_INITIAL_SQL_FILE = _MIGRATIONS_DIR / "001_initial_schema.sql"

INITIAL_SCHEMA_SQL: str = _INITIAL_SQL_FILE.read_text(encoding="utf-8")

if not INITIAL_SCHEMA_SQL.strip():
    raise RuntimeError(
        f"Empty schema SQL at {_INITIAL_SQL_FILE}. This likely indicates a packaging or path bug."
    )

INITIAL_SCHEMA_VERSION: int = 1
