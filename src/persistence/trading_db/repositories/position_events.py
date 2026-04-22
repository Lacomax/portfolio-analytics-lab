"""PositionEventsRepo — append-only audit of position mutations.

``should_log_trail`` is exposed so callers in Phase 2 can throttle
micro-trailing updates (spec D9): log only when the stop move is > 0.5%
of entry price. Entry, partial-exit, full-exit, breakeven events are
always logged unthrottled.
"""

from __future__ import annotations

import json
import math
import sqlite3  # noqa: TC003
from collections.abc import Callable  # noqa: TC003
from datetime import UTC, datetime
from typing import Any, Final

from src.persistence.trading_db.dtos import PositionEvent

_VALID_EVENT_TYPES: Final[frozenset[str]] = frozenset(
    {
        "ENTRY",
        "PARTIAL_EXIT",
        "FULL_EXIT",
        "TRAIL_UPDATE",
        "BREAKEVEN",
    }
)

_TRAIL_THROTTLE_FRAC: Final[float] = 0.005  # 0.5% of entry price


def should_log_trail(stop_before: float | None, stop_after: float, entry_price: float) -> bool:
    """Return True iff the trailing move is large enough to record.

    Phase 2 wiring consults this before calling ``record(...TRAIL_UPDATE...)``.
    Kept in the same module so the throttle constant lives next to the
    repo that owns the row type.
    """
    if stop_before is None:
        return True  # first trail = noteworthy
    if entry_price <= 0 or not math.isfinite(entry_price):
        return True  # defensive: don't silently drop events on bad input
    return abs(stop_after - stop_before) / entry_price > _TRAIL_THROTTLE_FRAC


class PositionEventsRepo:
    """Append-only repo. Only :meth:`record`, :meth:`for_position`,
    :meth:`sum_shares_by_position` are exposed.
    """

    def __init__(self, conn_factory: Callable[[], sqlite3.Connection]):
        self._conn = conn_factory

    def record(
        self,
        *,
        portfolio: str,
        symbol: str,
        event_type: str,
        delta_shares: float,
        price: float,
        stop_before: float | None = None,
        stop_after: float | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> int:
        if event_type not in _VALID_EVENT_TYPES:
            raise ValueError(f"event_type {event_type!r} not in {sorted(_VALID_EVENT_TYPES)}")
        if not math.isfinite(delta_shares):
            raise ValueError(f"delta_shares must be finite, got {delta_shares!r}")
        if not math.isfinite(price):
            raise ValueError(f"price must be finite, got {price!r}")
        conn = self._conn()
        cursor = conn.execute(
            "INSERT INTO position_events "
            "(ts, portfolio, symbol, event_type, delta_shares, price, "
            " stop_before, stop_after, metadata) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                datetime.now(UTC).isoformat(),
                portfolio,
                symbol,
                event_type,
                delta_shares,
                price,
                stop_before,
                stop_after,
                json.dumps(metadata) if metadata is not None else None,
            ),
        )
        conn.commit()
        return cursor.lastrowid or -1

    def for_position(self, portfolio: str, symbol: str, limit: int = 100) -> list[PositionEvent]:
        conn = self._conn()
        rows = conn.execute(
            "SELECT * FROM position_events WHERE portfolio = ? AND symbol = ? "
            "ORDER BY ts DESC, id DESC LIMIT ?",
            (portfolio, symbol, limit),
        ).fetchall()
        return [PositionEvent.from_row(r) for r in rows]

    def sum_shares_by_position(self) -> dict[tuple[str, str], float]:
        """Return ``{(portfolio, symbol): SUM(delta_shares)}`` — base for the
        position reconciliation invariant.
        """
        conn = self._conn()
        rows = conn.execute(
            "SELECT portfolio, symbol, SUM(delta_shares) AS total "
            "FROM position_events GROUP BY portfolio, symbol"
        ).fetchall()
        return {(r["portfolio"], r["symbol"]): float(r["total"] or 0.0) for r in rows}
