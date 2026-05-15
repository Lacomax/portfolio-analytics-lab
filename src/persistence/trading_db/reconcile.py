# src/persistence/trading_db/reconcile.py
"""Runtime invariant checks — the structural defense against bug #194.

Three invariants are enforced:

1. **Cash**: ``SUM(cash_events.delta_cash) == snapshots.latest.cash`` per portfolio.
2. **Position shares**: for each (portfolio, symbol):
   - If positions row exists: ``SUM(position_events.delta_shares) == positions.shares``
   - If no row (closed): ``SUM(position_events.delta_shares) == 0``
3. **Trade linkage**: every row in ``trades`` has >= 1 ``cash_events`` row with
   ``source_table='trades'`` and ``source_id = trade.id``.

Callers should run these at daemon startup (always) and every N scans
(periodic). Any drift raises :class:`ReconciliationError` — the policy
is fail-closed (daemon blocks new entries, alerts operator).
"""

from __future__ import annotations

import sqlite3  # noqa: TC003
from collections.abc import Callable  # noqa: TC003

from src.persistence.trading_db.exceptions import ReconciliationError

_CASH_TOLERANCE = 0.01
_SHARES_TOLERANCE = 1e-9

# Portfolios whose cash is read live from the broker (IB API net_liquidation)
# rather than reconstructed from a cash_events ledger. The cash invariant
# `SUM(cash_events) == snapshots.latest.cash` does not apply to them — their
# cash_events table is empty by design, so including them produces a spurious
# drift equal to -snapshot.cash on every restart after the first snapshot.
_NON_EVENT_SOURCED_PORTFOLIOS = frozenset({"IB_LIVE"})


class ReconcileService:
    def __init__(self, conn_factory: Callable[[], sqlite3.Connection]):
        self._conn = conn_factory

    def check_cash_invariant(self) -> dict[str, float]:
        """Verify ``SUM(cash_events) == snapshots.latest.cash`` per portfolio.

        Returns ``{portfolio: drift}`` with drift == 0 on clean portfolios.
        Raises :class:`ReconciliationError` if any drift > ``_CASH_TOLERANCE``.
        """
        conn = self._conn()
        event_sums = {
            r["portfolio"]: float(r["total"] or 0.0)
            for r in conn.execute(
                "SELECT portfolio, SUM(delta_cash) AS total FROM cash_events GROUP BY portfolio"
            ).fetchall()
        }
        latest_cash = {
            r["portfolio"]: float(r["cash"])
            for r in conn.execute(
                "SELECT s.portfolio, s.cash FROM snapshots s "
                "JOIN (SELECT portfolio, MAX(ts) AS mx FROM snapshots "
                "      GROUP BY portfolio) latest "
                "  ON s.portfolio = latest.portfolio AND s.ts = latest.mx"
            ).fetchall()
        }
        portfolios = (set(event_sums) | set(latest_cash)) - _NON_EVENT_SOURCED_PORTFOLIOS
        drifts: dict[str, float] = {}
        bad: list[str] = []
        for p in portfolios:
            drift = event_sums.get(p, 0.0) - latest_cash.get(p, 0.0)
            drifts[p] = drift
            if abs(drift) > _CASH_TOLERANCE:
                bad.append(f"{p}: {drift:+.2f}")
        if bad:
            raise ReconciliationError("cash reconciliation drift: " + ", ".join(bad))
        return drifts

    def check_position_invariant(self) -> None:
        """Verify per-position share balance.

        For each (portfolio, symbol) in ``position_events``:
        - If ``positions`` has a row with matching (portfolio, symbol):
          SUM(event.delta_shares) must equal positions.shares.
        - If no row (closed): SUM must equal 0.

        Pyramiding: if multiple ``positions`` rows share a (portfolio, symbol)
        at different entry_times, their shares are summed for comparison
        (matches ``position_events`` which are indexed only by portfolio+symbol).
        """
        conn = self._conn()
        event_sums = {
            (r["portfolio"], r["symbol"]): float(r["total"] or 0.0)
            for r in conn.execute(
                "SELECT portfolio, symbol, SUM(delta_shares) AS total "
                "FROM position_events GROUP BY portfolio, symbol"
            ).fetchall()
        }
        open_shares = {
            (r["portfolio"], r["symbol"]): float(r["total"] or 0.0)
            for r in conn.execute(
                "SELECT portfolio, symbol, SUM(shares) AS total "
                "FROM positions GROUP BY portfolio, symbol"
            ).fetchall()
        }
        bad: list[str] = []
        for key in event_sums.keys() | open_shares.keys():
            expected = open_shares.get(key, 0.0)
            actual = event_sums.get(key, 0.0)
            if abs(expected - actual) > _SHARES_TOLERANCE:
                bad.append(f"{key[0]}/{key[1]}: open={expected} events={actual}")
        if bad:
            raise ReconciliationError("position reconciliation drift: " + "; ".join(bad))

    def check_trade_linkage(self) -> None:
        """Every closed trade must have at least one linked cash_events row."""
        conn = self._conn()
        orphans = conn.execute(
            "SELECT t.id FROM trades t "
            "LEFT JOIN cash_events ce "
            "  ON ce.source_table = 'trades' AND ce.source_id = t.id "
            "WHERE ce.id IS NULL"
        ).fetchall()
        if orphans:
            ids = ", ".join(str(r["id"]) for r in orphans[:10])
            raise ReconciliationError(
                f"trade linkage drift: {len(orphans)} trades lack cash_events (first ids: {ids})"
            )
