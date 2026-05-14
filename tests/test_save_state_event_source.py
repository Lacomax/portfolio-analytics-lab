"""Regression tests for ``_save_state_to_db`` event-source coherence.

Bug surfaced 2026-04-28 post-cutover-recovery: ``_save_state_to_db`` only
wrote ``snapshots`` + ``positions`` rows. It never wrote ``cash_events``
(for realized P&L) or ``position_events`` (for entries/exits). After the
PR #42 fix wired ``trading_db`` into ``main()``, every save cycle that
mutated cash or closed a position broke the V4-DB invariants:

- ``cash_invariant``: ``SUM(cash_events) == snapshots.latest.cash`` failed
  with drift = realized P&L since cutover (e.g., CARVER -2267.40).
- ``position_invariant``: SUM(events.delta_shares) per (portfolio, symbol)
  diverged from positions.shares.

The fix in ``_save_state_to_db``:

1. Snapshot row (existing).
2. Diff DB.positions vs portfolio.positions; write EXIT events + delete
   rows for closed positions, ENTRY events for new ones.
3. Upsert current positions (existing).
4. Compute ``portfolio.cash - SUM(cash_events_pre_txn)``; if nonzero,
   write a single ``RECONCILE`` cash_event so the cash_invariant holds.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from src.core.types import Position
from src.paper_trading.portfolio import Portfolio
from src.paper_trading.state_manager import StateManager
from src.persistence.trading_db import TradingDB


def _build_state_manager(tmp_path: Path, db: TradingDB) -> StateManager:
    return StateManager(
        state_file=tmp_path / "paper_trading_v4.json",
        decisions_file=tmp_path / "decisions.jsonl",
        signals_file=tmp_path / "signals.json",
        trading_db=db,
    )


def _seed_portfolio(db: TradingDB, *, portfolio: str, initial: float = 10000.0) -> None:
    db.cash_events.record(portfolio=portfolio, delta_cash=initial, reason="INITIAL")
    from src.persistence.trading_db.dtos import SnapshotRow

    db.snapshots.insert(
        SnapshotRow(
            id=None,
            portfolio=portfolio,
            ts="2026-04-27T05:00:00+00:00",
            equity=initial,
            cash=initial,
            realized_pnl=0.0,
            unrealized_pnl=0.0,
            fees_total=0.0,
            open_positions=0,
            heat_pct=0.0,
            peak_equity=initial,
            drawdown_pct=0.0,
            vix=None,
            consecutive_losses=0,
            cooling_until=None,
            total_trades=0,
            wins=0,
            losses=0,
            total_commissions=0.0,
        )
    )


def test_save_writes_reconcile_when_cash_differs(tmp_path: Path) -> None:
    """Cash drift across save_state -> RECONCILE event keeps invariant."""
    db = TradingDB(path=tmp_path / "test.db")
    try:
        _seed_portfolio(db, portfolio="HYBRID", initial=10000.0)
        sm = _build_state_manager(tmp_path, db)

        # Portfolio with cash=10500 (ie. simulating realized P&L of $500)
        p = Portfolio(name="HYBRID", initial_capital=10000.0)
        p.cash = 10500.0
        portfolios = {"HYBRID": p}

        sm._save_state_to_db(portfolios)

        # Invariant: cash_events sum should match new snapshot.cash
        sums = db.cash_events.sum_by_portfolio()
        assert abs(sums["HYBRID"] - 10500.0) < 0.01, (
            f"cash_events sum {sums['HYBRID']} should equal portfolio.cash 10500"
        )
        # Verify a RECONCILE event was written
        events = db.cash_events.for_portfolio("HYBRID")
        reasons = [e.reason for e in events]
        assert "RECONCILE" in reasons
        # And it's the +500 delta
        reconcile_evt = next(e for e in events if e.reason == "RECONCILE")
        assert abs(reconcile_evt.delta_cash - 500.0) < 0.01
    finally:
        db.close()


def test_save_does_not_write_reconcile_when_cash_unchanged(tmp_path: Path) -> None:
    """No spurious events when portfolio.cash == sum(existing cash_events)."""
    db = TradingDB(path=tmp_path / "test.db")
    try:
        _seed_portfolio(db, portfolio="HYBRID", initial=10000.0)
        sm = _build_state_manager(tmp_path, db)

        p = Portfolio(name="HYBRID", initial_capital=10000.0)
        # cash already == sum(cash_events) = 10000 (just INITIAL)
        portfolios = {"HYBRID": p}

        events_before = len(db.cash_events.for_portfolio("HYBRID"))
        sm._save_state_to_db(portfolios)
        events_after = len(db.cash_events.for_portfolio("HYBRID"))

        # No RECONCILE event written when delta is 0
        assert events_after == events_before
    finally:
        db.close()


def test_save_writes_entry_event_for_new_position(tmp_path: Path) -> None:
    """A position appearing in portfolio but not in DB triggers ENTRY event."""
    db = TradingDB(path=tmp_path / "test.db")
    try:
        _seed_portfolio(db, portfolio="HYBRID", initial=10000.0)
        sm = _build_state_manager(tmp_path, db)

        p = Portfolio(name="HYBRID", initial_capital=10000.0)
        p.cash = 8500.0  # spent 1500 on the position
        p.positions["AAPL"] = Position(
            symbol="AAPL",
            entry_time="2026-04-27T05:30:00+00:00",
            direction="long",
            entry_price=150.0,
            current_price=151.0,
            shares=10.0,
            original_shares=10.0,
            stop_loss=145.0,
            target=160.0,
        )
        portfolios = {"HYBRID": p}

        sm._save_state_to_db(portfolios)

        # ENTRY event recorded
        events = db.position_events.for_position("HYBRID", "AAPL")
        assert len(events) == 1
        assert events[0].event_type == "ENTRY"
        assert events[0].delta_shares == 10.0  # long: positive

        # positions table has the row
        rows = db.positions.for_portfolio("HYBRID")
        assert any(r.symbol == "AAPL" for r in rows)

        # Position invariant holds
        db.reconcile.check_position_invariant()
    finally:
        db.close()


def test_save_writes_exit_event_when_position_closes(tmp_path: Path) -> None:
    """A position in DB but absent from portfolio.positions triggers EXIT event."""
    db = TradingDB(path=tmp_path / "test.db")
    try:
        _seed_portfolio(db, portfolio="HYBRID", initial=10000.0)
        sm = _build_state_manager(tmp_path, db)

        # Cycle 1: enter a position
        p = Portfolio(name="HYBRID", initial_capital=10000.0)
        p.cash = 8500.0
        p.positions["AAPL"] = Position(
            symbol="AAPL",
            entry_time="2026-04-27T05:30:00+00:00",
            direction="long",
            entry_price=150.0,
            current_price=151.0,
            shares=10.0,
            original_shares=10.0,
            stop_loss=145.0,
            target=160.0,
        )
        sm._save_state_to_db({"HYBRID": p})

        # Cycle 2: position closed (gone from portfolio.positions),
        # cash returned with profit
        p.positions = {}
        p.cash = 10100.0  # initial 10000 + 100 P&L net
        sm._save_state_to_db({"HYBRID": p})

        events = db.position_events.for_position("HYBRID", "AAPL")
        types = [e.event_type for e in events]
        assert "ENTRY" in types
        assert "FULL_EXIT" in types
        # net delta_shares == 0
        net = sum(e.delta_shares for e in events)
        assert abs(net) < 0.001

        # positions row removed for closed AAPL
        rows = db.positions.for_portfolio("HYBRID")
        assert not any(r.symbol == "AAPL" for r in rows)

        # All invariants hold
        db.reconcile.check_cash_invariant()
        db.reconcile.check_position_invariant()
    finally:
        db.close()


def test_save_state_invariants_hold_across_cycles(tmp_path: Path) -> None:
    """End-to-end: 3 cycles with entry, hold, exit -> all invariants pass."""
    db = TradingDB(path=tmp_path / "test.db")
    try:
        _seed_portfolio(db, portfolio="HYBRID", initial=10000.0)
        sm = _build_state_manager(tmp_path, db)
        p = Portfolio(name="HYBRID", initial_capital=10000.0)

        # Cycle 1: open AAPL
        p.cash = 8500.0
        p.positions["AAPL"] = Position(
            symbol="AAPL",
            entry_time="2026-04-27T05:30:00+00:00",
            direction="long",
            entry_price=150.0,
            current_price=150.0,
            shares=10.0,
            original_shares=10.0,
            stop_loss=145.0,
            target=160.0,
        )
        sm._save_state_to_db({"HYBRID": p})
        db.reconcile.check_cash_invariant()
        db.reconcile.check_position_invariant()

        # Cycle 2: hold (price moves)
        p.positions["AAPL"].current_price = 152.0
        sm._save_state_to_db({"HYBRID": p})
        db.reconcile.check_cash_invariant()
        db.reconcile.check_position_invariant()

        # Cycle 3: exit at +100
        p.positions = {}
        p.cash = 10100.0
        sm._save_state_to_db({"HYBRID": p})
        db.reconcile.check_cash_invariant()
        db.reconcile.check_position_invariant()
        db.reconcile.check_trade_linkage()
    finally:
        db.close()


def test_save_ib_snapshot_writes_row_when_connected(tmp_path: Path) -> None:
    """When ib_executor returns a valid net_liquidation, an IB_LIVE snapshot is persisted."""
    db = TradingDB(path=tmp_path / "test.db")
    try:
        _seed_portfolio(db, portfolio="HYBRID", initial=10000.0)
        sm = _build_state_manager(tmp_path, db)

        ib_exec = MagicMock()
        ib_exec.get_ib_account_summary.return_value = {
            "net_liquidation": 13500.0,
            "total_cash": 8000.0,
            "gross_position_value": 5500.0,
        }
        ib_exec.get_ib_positions.return_value = [
            {"symbol": "AAPL", "unrealized_pnl": 150.0},
            {"symbol": "MSFT", "unrealized_pnl": 50.0},
        ]
        sm._save_ib_snapshot(ib_exec)

        row = db.snapshots.latest("IB_LIVE")
        assert row is not None
        assert row.equity == 13500.0
        assert row.cash == 8000.0
        assert row.unrealized_pnl == 200.0  # 150 + 50
        assert row.open_positions == 2
    finally:
        db.close()


def test_save_ib_snapshot_skips_when_net_liq_zero(tmp_path: Path) -> None:
    """No snapshot written when net_liquidation is 0 (no live IB connection)."""
    db = TradingDB(path=tmp_path / "test.db")
    try:
        sm = _build_state_manager(tmp_path, db)
        ib_exec = MagicMock()
        ib_exec.get_ib_account_summary.return_value = {"net_liquidation": 0.0}
        sm._save_ib_snapshot(ib_exec)
        assert db.snapshots.latest("IB_LIVE") is None
    finally:
        db.close()


def test_save_ib_snapshot_isolated_from_paper_failure(tmp_path: Path) -> None:
    """An ib_executor that raises does NOT break paper save_state.

    Verifies the advisor-flagged isolation: IB writes are wrapped in
    try/except so any heartbeat hiccup leaves paper persistence intact.
    """
    db = TradingDB(path=tmp_path / "test.db")
    try:
        _seed_portfolio(db, portfolio="HYBRID", initial=10000.0)
        sm = _build_state_manager(tmp_path, db)

        ib_exec = MagicMock()
        ib_exec.get_ib_account_summary.side_effect = RuntimeError("IB connection lost")

        p = Portfolio(name="HYBRID", initial_capital=10000.0)
        p.cash = 10100.0
        ok = sm.save_state(portfolios={"HYBRID": p}, ib_executor=ib_exec)
        assert ok, "paper save_state must succeed even when ib_executor raises"
        # Paper snapshot exists; IB snapshot does NOT.
        assert db.snapshots.latest("HYBRID") is not None
        assert db.snapshots.latest("IB_LIVE") is None
    finally:
        db.close()
