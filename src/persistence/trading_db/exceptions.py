"""V4-DB exception hierarchy.

All application-visible errors inherit from :class:`TradingDBError` so
callers can catch a single base type. Specific subclasses preserve
semantics for error-handling policy (e.g. reconciliation halts daemon,
contention retries).
"""

from __future__ import annotations


class TradingDBError(Exception):
    """Base class for all V4-DB errors."""


class AppendOnlyViolation(TradingDBError):  # noqa: N818
    """Raised when code or SQL attempts UPDATE/DELETE on an append-only table.

    SQL triggers raise ``sqlite3.OperationalError`` which is translated to
    this class at the repository boundary. Should never occur in
    production code; indicates a bug.
    """


class ReconciliationError(TradingDBError):
    """Raised when an invariant check detects drift between snapshots
    and their source event logs (cash, positions, trade linkage).

    Policy: paper_trader_v4 treats this as fail-closed — blocks new
    entries and alerts via Telegram until operator investigates.
    """


class SchemaVersionError(TradingDBError):
    """Raised when the DB's ``schema_migrations`` MAX(version) does not
    match the code's expected schema version.

    Policy: halt daemon, require manual migration run.
    """


class TradingDBWriteContention(TradingDBError):  # noqa: N818
    """Raised when a write operation times out on SQLITE_BUSY despite
    ``busy_timeout`` retry.

    Should not occur under the single-writer design, but guarded against
    for robustness.
    """
