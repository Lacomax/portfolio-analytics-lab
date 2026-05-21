"""DecisionsRepo — append-only log of scanner and filter decisions.

Python-layer enum validation (no SQL CHECK): D8 in spec. Extending the
enum is a code-only change — no table recreation. ``'OTHER'`` exists as
an escape hatch so callers are never forced to bypass validation when a
new rejection reason appears before the enum is updated.
"""

from __future__ import annotations

import json
import sqlite3  # noqa: TC003
from collections.abc import Callable  # noqa: TC003
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from src.persistence.trading_db.dtos import DecisionRow

VALID_TYPES: Final[frozenset[str]] = frozenset(
    {
        "SCAN",
        "SKIP",
        "ENTRY",
        "EXIT",
        # First-class type (not an EXIT subtype) for parity with
        # position_events.event_type, which already treats PARTIAL_EXIT
        # as a distinct event.
        "PARTIAL_EXIT",
        "REJECTED",
    }
)

VALID_SUBTYPES: Final[frozenset[str]] = frozenset(
    {
        # rejection reasons (SKIP)
        "COOLDOWN",
        "MAX_POSITIONS",
        "MAX_STOCKS",
        "MAX_CRYPTO",
        "MAX_FUTURES",
        "CORR_FILTER",
        "NO_CASH",
        "RISK_HALT",
        "VIX_HIGH",
        "HEAT_HIGH",
        "MIN_SCORE_FAIL",
        "MIN_RR_FAIL",
        "MIN_PROFIT_FEE_RATIO",
        "MAX_RISK_AT_STOP",
        "EOD",
        "CALENDAR_BLOCKED",
        "SECTOR_REJECTED",
        "DUPLICATE_SIGNAL",
        "NAN_GUARD",
        "PAUSED",
        # neutral markers
        "NORMAL",
        "OTHER",
    }
)


class DecisionsRepo:
    def __init__(self, conn_factory: Callable[[], sqlite3.Connection]):
        self._conn = conn_factory

    def log(
        self,
        *,
        type: str,  # noqa: A002
        portfolio: str | None,
        symbol: str | None,
        reason: str | None = None,
        subtype: str | None = None,
        details: dict[str, Any] | None = None,
        signal_score: float | None = None,
        signal_quality: str | None = None,
        threshold_value: float | None = None,
        actual_value: float | None = None,
    ) -> int:
        if type not in VALID_TYPES:
            raise ValueError(f"type {type!r} not in {sorted(VALID_TYPES)}")
        if subtype is not None and subtype not in VALID_SUBTYPES:
            raise ValueError(
                f"subtype {subtype!r} not in {sorted(VALID_SUBTYPES)}. "
                "Use 'OTHER' if the reason is not yet enumerated."
            )
        conn = self._conn()
        cursor = conn.execute(
            "INSERT INTO decisions "
            "(ts, portfolio, symbol, type, subtype, reason, details, "
            " signal_score, signal_quality, threshold_value, actual_value) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                datetime.now(UTC).isoformat(),
                portfolio,
                symbol,
                type,
                subtype,
                reason,
                json.dumps(details) if details is not None else None,
                signal_score,
                signal_quality,
                threshold_value,
                actual_value,
            ),
        )
        conn.commit()
        return cursor.lastrowid or -1

    def recent(
        self,
        *,
        portfolio: str | None = None,
        symbol: str | None = None,
        limit: int = 100,
    ) -> list[DecisionRow]:
        sql = "SELECT * FROM decisions WHERE 1=1"
        params: list[Any] = []
        if portfolio is not None:
            sql += " AND portfolio = ?"
            params.append(portfolio)
        if symbol is not None:
            sql += " AND symbol = ?"
            params.append(symbol)
        sql += " ORDER BY ts DESC, id DESC LIMIT ?"
        params.append(limit)
        conn = self._conn()
        rows = conn.execute(sql, params).fetchall()
        return [DecisionRow.from_row(r) for r in rows]

    def count_by_subtype(self, hours: int = 24) -> dict[str, int]:
        cutoff = (datetime.now(UTC) - timedelta(hours=hours)).isoformat()
        conn = self._conn()
        rows = conn.execute(
            "SELECT subtype, COUNT(*) AS n FROM decisions "
            "WHERE subtype IS NOT NULL AND ts >= ? "
            "GROUP BY subtype",
            (cutoff,),
        ).fetchall()
        return {r["subtype"]: int(r["n"]) for r in rows}
