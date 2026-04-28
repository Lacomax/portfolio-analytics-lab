"""CashEventsRepo — append-only audit of cash mutations per portfolio.

Validation mirrors the rigor of signal_store.save_signal(): reject NaN,
infinity, and reasons outside the known enum. The class intentionally
omits any update() or delete() methods — append-only is enforced at both
Python and SQL (trigger) layers.
"""

from __future__ import annotations

import json
import math
import sqlite3  # noqa: TC003
from collections.abc import Callable  # noqa: TC003
from datetime import UTC, datetime
from typing import Any, Final

from src.persistence.trading_db.dtos import CashEvent

_VALID_REASONS: Final[frozenset[str]] = frozenset(
    {
        "INITIAL",  # first-time capital deposit
        "BOOTSTRAP",  # cutover delta representing pre-DB history
        "ENTRY_FILL",  # trade entry cash impact (negative for longs)
        "EXIT_FILL",  # trade exit cash impact
        "FEE",  # commission / overnight financing
        "RESET",  # portfolio reset (administrative)
        "MANUAL",  # operator-initiated adjustment
        "RECONCILE",  # save_state delta keeping snapshot.cash == sum(cash_events)
    }
)


class CashEventsRepo:
    """Append-only repo. Only :meth:`record`, :meth:`for_portfolio`,
    :meth:`sum_by_portfolio` are exposed.
    """

    def __init__(self, conn_factory: Callable[[], sqlite3.Connection]):
        self._conn = conn_factory

    def record(
        self,
        *,
        portfolio: str,
        delta_cash: float,
        reason: str,
        source_table: str | None = None,
        source_id: int | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> int:
        if not math.isfinite(delta_cash):
            raise ValueError(f"delta_cash must be finite, got {delta_cash!r}")
        if reason not in _VALID_REASONS:
            raise ValueError(f"reason {reason!r} not in {sorted(_VALID_REASONS)}")
        conn = self._conn()
        cursor = conn.execute(
            "INSERT INTO cash_events "
            "(ts, portfolio, delta_cash, reason, source_table, source_id, metadata) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                datetime.now(UTC).isoformat(),
                portfolio,
                delta_cash,
                reason,
                source_table,
                source_id,
                json.dumps(metadata) if metadata is not None else None,
            ),
        )
        conn.commit()
        return cursor.lastrowid or -1

    def for_portfolio(self, portfolio: str, limit: int = 100) -> list[CashEvent]:
        conn = self._conn()
        rows = conn.execute(
            "SELECT * FROM cash_events WHERE portfolio = ? ORDER BY ts DESC, id DESC LIMIT ?",
            (portfolio, limit),
        ).fetchall()
        return [CashEvent.from_row(r) for r in rows]

    def sum_by_portfolio(self) -> dict[str, float]:
        """Return ``{portfolio: SUM(delta_cash)}``. Foundation of the cash
        reconciliation invariant: ``sums[p] == snapshots_latest[p].cash``.
        """
        conn = self._conn()
        rows = conn.execute(
            "SELECT portfolio, SUM(delta_cash) AS total FROM cash_events GROUP BY portfolio"
        ).fetchall()
        return {r["portfolio"]: float(r["total"] or 0.0) for r in rows}
