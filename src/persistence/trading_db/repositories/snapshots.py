"""SnapshotsRepo — time-series inserts, latest-per-portfolio queries.

Snapshots are written once per scan cycle per portfolio (5 x 288 =
~1,440 rows/day; ~525K rows/year). No update path — each row is immutable
after insert.
"""

from __future__ import annotations

import sqlite3  # noqa: TC003
from collections.abc import Callable  # noqa: TC003

from src.persistence.trading_db.dtos import SnapshotRow


class SnapshotsRepo:
    def __init__(self, conn_factory: Callable[[], sqlite3.Connection]):
        self._conn = conn_factory

    def insert(self, snapshot: SnapshotRow) -> int:
        conn = self._conn()
        cursor = conn.execute(
            "INSERT INTO snapshots "
            "(portfolio, ts, equity, cash, realized_pnl, unrealized_pnl, "
            " fees_total, open_positions, heat_pct, peak_equity, drawdown_pct, "
            " vix, consecutive_losses, cooling_until, "
            " total_trades, wins, losses, total_commissions) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                snapshot.portfolio,
                snapshot.ts,
                snapshot.equity,
                snapshot.cash,
                snapshot.realized_pnl,
                snapshot.unrealized_pnl,
                snapshot.fees_total,
                snapshot.open_positions,
                snapshot.heat_pct,
                snapshot.peak_equity,
                snapshot.drawdown_pct,
                snapshot.vix,
                snapshot.consecutive_losses,
                snapshot.cooling_until,
                snapshot.total_trades,
                snapshot.wins,
                snapshot.losses,
                snapshot.total_commissions,
            ),
        )
        conn.commit()
        return cursor.lastrowid or -1

    def latest(self, portfolio: str) -> SnapshotRow | None:
        conn = self._conn()
        row = conn.execute(
            "SELECT * FROM snapshots WHERE portfolio = ? ORDER BY ts DESC LIMIT 1",
            (portfolio,),
        ).fetchone()
        return SnapshotRow.from_row(row) if row is not None else None

    def latest_per_portfolio(self) -> dict[str, SnapshotRow]:
        """Most recent snapshot per portfolio. Used by reconciliation."""
        conn = self._conn()
        rows = conn.execute(
            "SELECT s.* FROM snapshots s "
            "JOIN (SELECT portfolio, MAX(ts) AS mx FROM snapshots "
            "      GROUP BY portfolio) latest "
            "  ON s.portfolio = latest.portfolio AND s.ts = latest.mx"
        ).fetchall()
        return {r["portfolio"]: SnapshotRow.from_row(r) for r in rows}
