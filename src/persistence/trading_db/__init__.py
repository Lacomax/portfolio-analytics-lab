"""V4-DB: SQLite persistent state + audit trail.

Public API: :class:`TradingDB`, :class:`TransactionContext`, exceptions.
See ``docs/superpowers/specs/2026-04-22-v4-db-design.md`` for the full
design rationale (decisions D1-D10).
"""

from src.persistence.trading_db._db import TradingDB, TransactionContext
from src.persistence.trading_db.exceptions import (
    AppendOnlyViolation,
    ReconciliationError,
    SchemaVersionError,
    TradingDBError,
    TradingDBWriteContention,
)

__all__ = [
    "AppendOnlyViolation",
    "ReconciliationError",
    "SchemaVersionError",
    "TradingDB",
    "TradingDBError",
    "TradingDBWriteContention",
    "TransactionContext",
]
