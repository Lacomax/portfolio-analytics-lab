"""BreakerEventsRepo — append-only audit of circuit breaker transitions."""

from __future__ import annotations

import json
import sqlite3  # noqa: TC003
from collections.abc import Callable  # noqa: TC003
from datetime import UTC, datetime
from typing import Any, Final

from src.persistence.trading_db.dtos import BreakerEvent

_VALID_STATES: Final[frozenset[str]] = frozenset({"TRIPPED", "RESET"})

_VALID_TYPES: Final[frozenset[str]] = frozenset(
    {
        "DAILY_LOSS",
        "WEEKLY_LOSS",
        "DRAWDOWN",
        "VIX",
        "HEAT",
        "COOLING",
    }
)


class BreakerEventsRepo:
    def __init__(self, conn_factory: Callable[[], sqlite3.Connection]):
        self._conn = conn_factory

    def record(
        self,
        *,
        portfolio: str,
        breaker_type: str,
        state: str,
        reason: str,
        metadata: dict[str, Any] | None = None,
    ) -> int:
        if state not in _VALID_STATES:
            raise ValueError(f"state {state!r} not in {sorted(_VALID_STATES)}")
        if breaker_type not in _VALID_TYPES:
            raise ValueError(f"breaker_type {breaker_type!r} not in {sorted(_VALID_TYPES)}")
        conn = self._conn()
        cursor = conn.execute(
            "INSERT INTO breaker_events "
            "(ts, portfolio, breaker_type, state, reason, metadata) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                datetime.now(UTC).isoformat(),
                portfolio,
                breaker_type,
                state,
                reason,
                json.dumps(metadata) if metadata is not None else None,
            ),
        )
        conn.commit()
        return cursor.lastrowid or -1

    def recent_for_portfolio(self, portfolio: str, limit: int = 20) -> list[BreakerEvent]:
        conn = self._conn()
        rows = conn.execute(
            "SELECT * FROM breaker_events WHERE portfolio = ? ORDER BY ts DESC, id DESC LIMIT ?",
            (portfolio, limit),
        ).fetchall()
        return [BreakerEvent.from_row(r) for r in rows]
