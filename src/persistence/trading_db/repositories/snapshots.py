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

    def daily_equity_history(self, portfolio: str, days: int = 30) -> list[tuple[str, float]]:
        """Return ``[(date_yyyy_mm_dd, equity), ...]`` — last snapshot per day.

        Used by the dashboard equity-curve renderer in place of reconstructing
        equity by walking ``trades_history``. The trades-walk approach
        diverges from reality whenever the trades list loses entries
        (e.g. partial-exit filtering when DB.trades is the source) — see
        v3.137.7 incident. Snapshots are immutable and store the actual
        equity value the bot saw at each save_state cycle, so they are the
        canonical source of truth for the historical equity curve.

        ``days`` caps the lookback window to avoid shipping months of
        history; the equity curve typically renders 30 days max anyway.
        """
        # GROUP BY pattern with MAX(ts): SQLite returns the ``equity`` from
        # the row that has the MAX(ts) within each group (documented bare-
        # column-with-aggregate behaviour). O(N) with an index on
        # (portfolio, ts) — vs an O(N²) correlated subquery that hung the
        # dashboard at ~12K snapshots per portfolio (incident 2026-05-08).
        conn = self._conn()
        rows = conn.execute(
            "SELECT substr(ts, 1, 10) AS date, equity, MAX(ts) AS max_ts "
            "FROM snapshots "
            "WHERE portfolio = ? "
            "  AND ts >= date('now', '-' || ? || ' days') "
            "GROUP BY substr(ts, 1, 10) "
            "ORDER BY date",
            (portfolio, days),
        ).fetchall()
        return [(r["date"], float(r["equity"])) for r in rows]

    def daily_equity_history_full(
        self, portfolio: str, days: int = 30
    ) -> list[tuple[str, float, float, float]]:
        """Return ``[(date, equity, realized_pnl, unrealized_pnl), ...]``
        — last snapshot per day with all three P&L components.

        Used by the IB drill-down view to compute closed equity as
        ``equity - unrealized_pnl`` (the broker-side analog: realized for IB
        isn't computable without knowing the account's initial funding,
        so we derive closed from the equity/unrealized pair instead).
        """
        conn = self._conn()
        rows = conn.execute(
            "SELECT substr(ts, 1, 10) AS date, equity, realized_pnl, "
            "       unrealized_pnl, MAX(ts) AS max_ts "
            "FROM snapshots "
            "WHERE portfolio = ? "
            "  AND ts >= date('now', '-' || ? || ' days') "
            "GROUP BY substr(ts, 1, 10) "
            "ORDER BY date",
            (portfolio, days),
        ).fetchall()
        return [
            (r["date"], float(r["equity"]), float(r["realized_pnl"]), float(r["unrealized_pnl"]))
            for r in rows
        ]

    def daily_equity_history_split(
        self, portfolio: str, days: int = 30
    ) -> list[tuple[str, float, float]]:
        """Like :meth:`daily_equity_history` but also returns ``realized_pnl``.

        Returns ``[(date, equity, realized_pnl), ...]`` — last snapshot per
        day. Used by the dashboard to render the "closed equity" overlay
        (drill-down view): ``closed_equity = initial_capital + realized_pnl``,
        which equals ``equity - unrealized_pnl`` by construction in
        ``state_manager._portfolio_to_snapshot_row``.
        """
        conn = self._conn()
        rows = conn.execute(
            "SELECT substr(ts, 1, 10) AS date, equity, realized_pnl, MAX(ts) AS max_ts "
            "FROM snapshots "
            "WHERE portfolio = ? "
            "  AND ts >= date('now', '-' || ? || ' days') "
            "GROUP BY substr(ts, 1, 10) "
            "ORDER BY date",
            (portfolio, days),
        ).fetchall()
        return [(r["date"], float(r["equity"]), float(r["realized_pnl"])) for r in rows]
