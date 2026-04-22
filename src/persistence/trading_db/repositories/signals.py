"""SignalsRepo — absorbs signal_store.signals table.

Validation is a direct port of ``SignalStore.save_signal`` rejection
logic: invalid rows return ``-1`` (same sentinel as legacy) and log a
warning rather than raising, matching existing callsite expectations
that will migrate in Phase 2.

``per_symbol_stats`` replaces the ``signal_stats`` table via JOIN
(spec D7). No write-side synchronization needed.
"""

from __future__ import annotations

import json
import logging
import math
import sqlite3  # noqa: TC003
from collections.abc import Callable  # noqa: TC003
from datetime import UTC, datetime, timedelta
from typing import Any, Final, Protocol

from src.persistence.trading_db.dtos import SignalRow

logger = logging.getLogger(__name__)

_VALID_DIRECTIONS: Final[frozenset[str]] = frozenset(
    {
        "STRONG_LONG",
        "LONG",
        "NEUTRAL",
        "SHORT",
        "STRONG_SHORT",
    }
)


class SignalLike(Protocol):
    """Protocol for objects compatible with SignalsRepo.save()."""

    symbol: str
    score: float
    direction: str
    price: float
    stop_loss: float
    target: float
    risk_reward: float
    timestamp: Any
    confidence: float
    entry_quality: str
    recommendation: str


def _coerce_finite(value: Any) -> float | None:
    """Convert value to float, returning None if NaN, inf, or not convertible."""
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f


class SignalsRepo:
    """Repository for signals table with validation ported from signal_store."""

    def __init__(self, conn_factory: Callable[[], sqlite3.Connection]):
        self._conn = conn_factory

    def save(
        self,
        signal: SignalLike,
        components: dict[str, float] | None = None,
    ) -> int:
        """Insert signal with validation; return ID on success, -1 on rejection.

        Validation logic ported from ``signal_store.save_signal()``:
        - Score must be finite and in [-100, 100]
        - Direction must be in VALID_DIRECTIONS
        - Price, stop_loss, target must be finite and positive
        - risk_reward must be finite
        - Cross-validation: LONG/STRONG_LONG requires stop < price < target
        - Cross-validation: SHORT/STRONG_SHORT requires stop > price > target

        Args:
            signal: object with SignalLike protocol
            components: optional dict of indicator scores

        Returns:
            ID if inserted successfully, -1 if validation rejected
        """
        sym = getattr(signal, "symbol", "UNKNOWN")

        # Validate score
        score = _coerce_finite(getattr(signal, "score", None))
        if score is None or not (-100 <= score <= 100):
            logger.warning("[STORE_REJECT] %s score=%r invalid", sym, score)
            return -1

        # Validate direction
        direction = getattr(signal, "direction", None)
        if direction not in _VALID_DIRECTIONS:
            logger.warning("[STORE_REJECT] %s direction=%r invalid", sym, direction)
            return -1

        # Validate price
        price = _coerce_finite(getattr(signal, "price", None))
        if price is None or price <= 0:
            logger.warning("[STORE_REJECT] %s price=%r invalid", sym, price)
            return -1

        # Validate stop_loss
        stop_loss = _coerce_finite(getattr(signal, "stop_loss", None))
        if stop_loss is None or stop_loss <= 0:
            logger.warning("[STORE_REJECT] %s stop_loss=%r invalid", sym, stop_loss)
            return -1

        # Validate target
        target = _coerce_finite(getattr(signal, "target", None))
        if target is None or target <= 0:
            logger.warning("[STORE_REJECT] %s target=%r invalid", sym, target)
            return -1

        # Validate risk_reward
        rr = _coerce_finite(getattr(signal, "risk_reward", None))
        if rr is None:
            logger.warning("[STORE_REJECT] %s risk_reward=%r invalid", sym, rr)
            return -1

        # Cross-validation: direction-specific stop/price/target ordering
        if direction in ("LONG", "STRONG_LONG"):
            if stop_loss >= price or target <= price:
                logger.warning(
                    "[STORE_REJECT] %s long but stop_loss=%.2f / price=%.2f / target=%.2f",
                    sym,
                    stop_loss,
                    price,
                    target,
                )
                return -1
        elif direction in ("SHORT", "STRONG_SHORT"):  # noqa: SIM102
            if stop_loss <= price or target >= price:
                logger.warning(
                    "[STORE_REJECT] %s short but stop_loss=%.2f / price=%.2f / target=%.2f",
                    sym,
                    stop_loss,
                    price,
                    target,
                )
                return -1

        # Coerce timestamp to ISO format
        ts = signal.timestamp
        ts_iso = ts.isoformat() if hasattr(ts, "isoformat") else str(ts)

        # Insert into database
        conn = self._conn()
        cursor = conn.execute(
            "INSERT INTO signals "
            "(symbol, timestamp, score, direction, confidence, entry_quality, "
            " price, stop_loss, target, risk_reward, recommendation, "
            " components, status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new')",
            (
                sym,
                ts_iso,
                score,
                direction,
                float(signal.confidence),
                signal.entry_quality,
                price,
                stop_loss,
                target,
                rr,
                signal.recommendation,
                json.dumps(components or {}),
            ),
        )
        conn.commit()
        return cursor.lastrowid or -1

    def get_recent(self, hours: int = 24, limit: int = 100) -> list[SignalRow]:
        """Retrieve recent signals within a time window.

        Args:
            hours: lookback window in hours (default 24)
            limit: max rows to return (default 100)

        Returns:
            List of SignalRow DTOs, most recent first
        """
        cutoff = (datetime.now(UTC) - timedelta(hours=hours)).isoformat()
        conn = self._conn()
        rows = conn.execute(
            "SELECT * FROM signals WHERE timestamp >= ? ORDER BY timestamp DESC LIMIT ?",
            (cutoff, limit),
        ).fetchall()
        return [SignalRow.from_row(r) for r in rows]

    def per_symbol_stats(self) -> dict[str, dict[str, Any]]:
        """Derive per-symbol stats via JOIN (spec D7).

        Replaces the legacy ``signal_stats`` table. Aggregates:
        - total_signals: count of all signals
        - traded_count: count of signals with status='traded'
        - win_count: count of linked trades with pnl_net > 0
        - total_pnl: sum of linked trade pnl_net
        - avg_score: mean signal score
        - last_signal: most recent timestamp

        Returns:
            ``{symbol: {total_signals, traded_count, win_count,
            total_pnl, avg_score, last_signal}}`` matching legacy shape
            for Phase 2 transparent migration
        """
        conn = self._conn()
        rows = conn.execute(
            "SELECT s.symbol, "
            "       COUNT(*) AS total_signals, "
            "       COUNT(CASE WHEN s.status = 'traded' THEN 1 END) AS traded_count, "
            "       COUNT(CASE WHEN t.pnl_net > 0 THEN 1 END) AS win_count, "
            "       COALESCE(SUM(t.pnl_net), 0.0) AS total_pnl, "
            "       AVG(s.score) AS avg_score, "
            "       MAX(s.timestamp) AS last_signal "
            "FROM signals s "
            "LEFT JOIN trades t ON t.signal_id = s.id "
            "GROUP BY s.symbol"
        ).fetchall()
        return {
            r["symbol"]: {
                "total_signals": int(r["total_signals"]),
                "traded_count": int(r["traded_count"]),
                "win_count": int(r["win_count"]),
                "total_pnl": float(r["total_pnl"] or 0.0),
                "avg_score": float(r["avg_score"] or 0.0),
                "last_signal": r["last_signal"],
            }
            for r in rows
        }
