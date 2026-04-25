"""PositionsRepo — open-position state.

Lifecycle: INSERT on new entry, UPDATE (via INSERT OR REPLACE) on each
scan to refresh current_price / trailing_stop / highs-lows / MAE-MFE,
DELETE on FULL_EXIT. Closed positions do NOT persist here — they live
in ``trades`` table. This is the DELETE-on-close semantic noted in spec
D10 and advisor item 3.

Reconciliation invariant (implemented in reconcile.py):

    for (portfolio, symbol) in position_events:
        if (portfolio, symbol, entry_time) in positions:
            # Open position: SUM(events.delta_shares) must equal positions.shares
        else:
            # Closed: SUM(events.delta_shares) must equal 0
"""

from __future__ import annotations

import json
import sqlite3  # noqa: TC003
from collections.abc import Callable  # noqa: TC003

from src.persistence.trading_db.dtos import PositionRow


class PositionsRepo:
    def __init__(self, conn_factory: Callable[[], sqlite3.Connection]):
        self._conn = conn_factory

    def upsert(self, position: PositionRow) -> None:
        """Insert or replace by primary key (portfolio, symbol, entry_time).

        Uses ``INSERT OR REPLACE`` so the same row slot is reused across
        scan-cycle updates. No need to manually check existence first.
        """
        conn = self._conn()
        conn.execute(
            "INSERT OR REPLACE INTO positions "
            "(portfolio, symbol, entry_time, direction, entry_price, current_price, "
            " shares, original_shares, stop_loss, trailing_stop, target, "
            " entry_commission, at_breakeven, signal_quality, signal_score, atr, "
            " highest_price, lowest_price, partial_exit_done, mae, mfe, "
            " trailing_resets, multiplier, contract_month, margin_cost, "
            " ib_execution, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                position.portfolio,
                position.symbol,
                position.entry_time,
                position.direction,
                position.entry_price,
                position.current_price,
                position.shares,
                position.original_shares,
                position.stop_loss,
                position.trailing_stop,
                position.target,
                position.entry_commission,
                int(position.at_breakeven),
                position.signal_quality,
                position.signal_score,
                position.atr,
                position.highest_price,
                position.lowest_price,
                int(position.partial_exit_done),
                position.mae,
                position.mfe,
                position.trailing_resets,
                position.multiplier,
                position.contract_month,
                position.margin_cost,
                json.dumps(position.ib_execution) if position.ib_execution is not None else None,
                position.updated_at,
            ),
        )
        conn.commit()

    def get(self, portfolio: str, symbol: str, entry_time: str) -> PositionRow | None:
        conn = self._conn()
        row = conn.execute(
            "SELECT * FROM positions WHERE portfolio = ? AND symbol = ? AND entry_time = ?",
            (portfolio, symbol, entry_time),
        ).fetchone()
        return PositionRow.from_row(row) if row is not None else None

    def delete(self, portfolio: str, symbol: str, entry_time: str) -> bool:
        """Remove a position on FULL_EXIT. Returns True iff a row was deleted."""
        conn = self._conn()
        cursor = conn.execute(
            "DELETE FROM positions WHERE portfolio = ? AND symbol = ? AND entry_time = ?",
            (portfolio, symbol, entry_time),
        )
        conn.commit()
        return cursor.rowcount > 0

    def for_portfolio(self, portfolio: str) -> list[PositionRow]:
        conn = self._conn()
        rows = conn.execute(
            "SELECT * FROM positions WHERE portfolio = ? ORDER BY entry_time",
            (portfolio,),
        ).fetchall()
        return [PositionRow.from_row(r) for r in rows]

    def all(self) -> list[PositionRow]:
        conn = self._conn()
        rows = conn.execute("SELECT * FROM positions ORDER BY portfolio, symbol").fetchall()
        return [PositionRow.from_row(r) for r in rows]

    def shares_by_position(self) -> dict[tuple[str, str], float]:
        """``{(portfolio, symbol): shares}`` for open positions only.

        Closed positions do not appear. Used by reconciliation to pair
        with ``position_events.sum_shares_by_position()``. Note that
        pyramiding — same (portfolio, symbol) at multiple entry_times —
        is summed here, matching the events view.
        """
        conn = self._conn()
        rows = conn.execute(
            "SELECT portfolio, symbol, SUM(shares) AS total "
            "FROM positions GROUP BY portfolio, symbol"
        ).fetchall()
        return {(r["portfolio"], r["symbol"]): float(r["total"]) for r in rows}
