"""TradesRepo — closed-trade history, filter queries, metrics aggregation.

``aggregate_counters`` derives ``total_trades / wins / losses / total_pnl_net /
total_fees`` from the trades table. Phase 2 /metrics should call this rather
than reading the bootstrap ``snapshots.total_trades`` field, which is only
accurate at the moment of cutover (advisor item 1 in the spec handoff).
"""

from __future__ import annotations

import json
import sqlite3  # noqa: TC003
from collections.abc import Callable  # noqa: TC003
from typing import Any

from src.persistence.trading_db.dtos import TradeRow


class TradesRepo:
    def __init__(self, conn_factory: Callable[[], sqlite3.Connection]):
        self._conn = conn_factory

    def insert(self, trade: TradeRow) -> int:
        conn = self._conn()
        cursor = conn.execute(
            "INSERT INTO trades "
            "(portfolio, symbol, direction, entry_ts, exit_ts, duration_hours, "
            " entry_price, exit_price, shares, pnl_gross, fees, pnl_net, "
            " exit_reason, mae, mfe, signal_score, signal_quality, multiplier, "
            " ib_execution, signal_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                trade.portfolio,
                trade.symbol,
                trade.direction,
                trade.entry_ts,
                trade.exit_ts,
                trade.duration_hours,
                trade.entry_price,
                trade.exit_price,
                trade.shares,
                trade.pnl_gross,
                trade.fees,
                trade.pnl_net,
                trade.exit_reason,
                trade.mae,
                trade.mfe,
                trade.signal_score,
                trade.signal_quality,
                trade.multiplier,
                json.dumps(trade.ib_execution) if trade.ib_execution is not None else None,
                trade.signal_id,
            ),
        )
        conn.commit()
        return cursor.lastrowid or -1

    def get_closed(
        self,
        *,
        portfolio: str | None = None,
        symbol: str | None = None,
        since: str | None = None,
        limit: int = 100,
    ) -> list[TradeRow]:
        sql = "SELECT * FROM trades WHERE 1=1"
        params: list[Any] = []
        if portfolio is not None:
            sql += " AND portfolio = ?"
            params.append(portfolio)
        if symbol is not None:
            sql += " AND symbol = ?"
            params.append(symbol)
        if since is not None:
            sql += " AND entry_ts >= ?"
            params.append(since)
        sql += " ORDER BY entry_ts DESC LIMIT ?"
        params.append(limit)
        conn = self._conn()
        rows = conn.execute(sql, params).fetchall()
        return [TradeRow.from_row(r) for r in rows]

    def aggregate_counters(self, portfolio: str | None = None) -> dict[str, float]:
        """Return running totals derived from trades.

        Keys: ``total_trades``, ``wins``, ``losses``, ``total_pnl_net``,
        ``total_fees``. Counters are always accurate regardless of how
        long ago the bootstrap snapshot was written.
        """
        sql = (
            "SELECT "
            " COUNT(*) AS total_trades, "
            " SUM(CASE WHEN pnl_net > 0 THEN 1 ELSE 0 END) AS wins, "
            " SUM(CASE WHEN pnl_net < 0 THEN 1 ELSE 0 END) AS losses, "
            " COALESCE(SUM(pnl_net), 0.0) AS total_pnl_net, "
            " COALESCE(SUM(fees), 0.0) AS total_fees "
            "FROM trades WHERE 1=1"
        )
        params: list[Any] = []
        if portfolio is not None:
            sql += " AND portfolio = ?"
            params.append(portfolio)
        conn = self._conn()
        row = conn.execute(sql, params).fetchone()
        return {
            "total_trades": int(row["total_trades"] or 0),
            "wins": int(row["wins"] or 0),
            "losses": int(row["losses"] or 0),
            "total_pnl_net": float(row["total_pnl_net"] or 0.0),
            "total_fees": float(row["total_fees"] or 0.0),
        }
