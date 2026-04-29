"""Regression: _save_state_to_db detects partial exits + pyramiding (bug #7).

2026-04-28 incident: paper_trader_v4 crashed at startup with
``position reconciliation drift: CARVER/NUAI: open=0.0 events=216.0``.

Root cause: ``_save_state_to_db`` (PR #43) wrote ENTRY events for new
symbols and FULL_EXIT events for closed symbols, but **NOT** events for
share-count changes within an existing position (partial exits or
pyramiding entries). NUAI history:

- ENTRY +433 shares (event written)
- partial exit to 217 shares (NO event — silent decrement in upsert)
- FULL_EXIT -217 shares (event written, references the *remaining* count)
- Net SUM(delta_shares) = +216 -> position_invariant broken

This test suite covers the missing detection. After the fix, every
share-count transition writes an event:

- shares decreased (long) -> PARTIAL_EXIT with negative delta
- shares increased (long) -> additional ENTRY (treated as pyramiding)
- shares decreased (short) -> PARTIAL_EXIT with positive delta after sign flip
- shares unchanged -> no event written
"""

from __future__ import annotations

from pathlib import Path

from src.core.types import Position
from src.paper_trading.portfolio import Portfolio
from src.paper_trading.state_manager import StateManager
from src.persistence.trading_db import TradingDB
from src.persistence.trading_db.dtos import SnapshotRow


def _build_state_manager(tmp_path: Path, db: TradingDB) -> StateManager:
    return StateManager(
        state_file=tmp_path / "paper_trading_v4.json",
        heartbeat_file=tmp_path / "heartbeat.json",
        decisions_file=tmp_path / "decisions.jsonl",
        signals_file=tmp_path / "signals.json",
        trading_db=db,
    )


def _seed_portfolio(db: TradingDB, *, portfolio: str, initial: float = 10000.0) -> None:
    db.cash_events.record(portfolio=portfolio, delta_cash=initial, reason="INITIAL")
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


def _make_position(symbol: str, shares: float, *, direction: str = "long") -> Position:
    return Position(
        symbol=symbol,
        entry_time="2026-04-28T10:00:00+00:00",
        direction=direction,
        entry_price=10.0,
        current_price=10.0,
        shares=shares,
        original_shares=shares,
        stop_loss=9.5,
        target=11.0,
    )


def test_partial_exit_writes_event(tmp_path: Path) -> None:
    """Long position decreased -> PARTIAL_EXIT with negative delta."""
    db = TradingDB(path=tmp_path / "test.db")
    try:
        _seed_portfolio(db, portfolio="CARVER")
        sm = _build_state_manager(tmp_path, db)
        p = Portfolio(name="CARVER", initial_capital=10000.0)

        # Cycle 1: open with 433 shares
        p.cash = 5670.0
        p.positions["NUAI"] = _make_position("NUAI", 433.0)
        sm._save_state_to_db({"CARVER": p})

        # Cycle 2: partial exit to 217 shares (the silent transition)
        p.positions["NUAI"].shares = 217.0
        p.cash = 7830.0  # cash up by 2160 (216 shares × $10)
        sm._save_state_to_db({"CARVER": p})

        events = db.position_events.for_position("CARVER", "NUAI")
        types = [e.event_type for e in events]
        assert "ENTRY" in types
        assert "PARTIAL_EXIT" in types

        partial = next(e for e in events if e.event_type == "PARTIAL_EXIT")
        assert partial.delta_shares == -216.0

        # Most importantly: invariants pass
        db.reconcile.check_position_invariant()
    finally:
        db.close()


def test_pyramiding_writes_extra_entry(tmp_path: Path) -> None:
    """Long position increased (additional buy) -> ENTRY event for the delta."""
    db = TradingDB(path=tmp_path / "test.db")
    try:
        _seed_portfolio(db, portfolio="HYBRID")
        sm = _build_state_manager(tmp_path, db)
        p = Portfolio(name="HYBRID", initial_capital=10000.0)

        # Cycle 1: open 100 shares
        p.cash = 9000.0
        p.positions["AAPL"] = _make_position("AAPL", 100.0)
        sm._save_state_to_db({"HYBRID": p})

        # Cycle 2: pyramid to 150 shares
        p.positions["AAPL"].shares = 150.0
        p.cash = 8500.0
        sm._save_state_to_db({"HYBRID": p})

        events = db.position_events.for_position("HYBRID", "AAPL")
        entries = [e for e in events if e.event_type == "ENTRY"]
        assert len(entries) == 2  # original + pyramid
        deltas = sorted(e.delta_shares for e in entries)
        assert deltas == [50.0, 100.0]

        db.reconcile.check_position_invariant()
    finally:
        db.close()


def test_no_event_when_shares_unchanged(tmp_path: Path) -> None:
    """Save with no share-count change -> no spurious event."""
    db = TradingDB(path=tmp_path / "test.db")
    try:
        _seed_portfolio(db, portfolio="HYBRID")
        sm = _build_state_manager(tmp_path, db)
        p = Portfolio(name="HYBRID", initial_capital=10000.0)
        p.cash = 9000.0
        p.positions["AAPL"] = _make_position("AAPL", 100.0)

        sm._save_state_to_db({"HYBRID": p})  # cycle 1: ENTRY
        before = len(db.position_events.for_position("HYBRID", "AAPL"))

        # Cycle 2: nothing changed
        sm._save_state_to_db({"HYBRID": p})
        after = len(db.position_events.for_position("HYBRID", "AAPL"))

        assert after == before, "No new event when shares unchanged"
    finally:
        db.close()


def test_full_lifecycle_partial_then_close(tmp_path: Path) -> None:
    """End-to-end: ENTRY + PARTIAL_EXIT + FULL_EXIT all balance to zero net.

    Reproduces the NUAI bug exactly. Without the fix, net would be +216
    instead of 0 and check_position_invariant would crash on the next
    daemon startup.
    """
    db = TradingDB(path=tmp_path / "test.db")
    try:
        _seed_portfolio(db, portfolio="CARVER")
        sm = _build_state_manager(tmp_path, db)
        p = Portfolio(name="CARVER", initial_capital=10000.0)

        # Cycle 1: open 433 shares
        p.cash = 5670.0
        p.positions["NUAI"] = _make_position("NUAI", 433.0)
        sm._save_state_to_db({"CARVER": p})

        # Cycle 2: partial exit to 217 shares
        p.positions["NUAI"].shares = 217.0
        p.cash = 7830.0
        sm._save_state_to_db({"CARVER": p})

        # Cycle 3: full close
        p.positions = {}
        p.cash = 10000.0
        sm._save_state_to_db({"CARVER": p})

        events = db.position_events.for_position("CARVER", "NUAI")
        net = sum(e.delta_shares for e in events)
        assert abs(net) < 0.001, (
            f"Total events should net to 0; got {net} (this is the NUAI bug pattern)"
        )
        db.reconcile.check_position_invariant()
    finally:
        db.close()


def test_short_partial_exit_writes_correct_sign(tmp_path: Path) -> None:
    """Short position partial exit (cover) uses raw delta (no direction sign).

    positions.shares is stored as positive magnitude; events use the same
    convention so the invariant compares like-with-like.
    """
    db = TradingDB(path=tmp_path / "test.db")
    try:
        _seed_portfolio(db, portfolio="HYBRID")
        sm = _build_state_manager(tmp_path, db)
        p = Portfolio(name="HYBRID", initial_capital=10000.0)
        p.cash = 9000.0
        p.positions["TSLA"] = _make_position("TSLA", 100.0, direction="short")
        sm._save_state_to_db({"HYBRID": p})

        # Cover half (shares decreased to 50)
        p.positions["TSLA"].shares = 50.0
        sm._save_state_to_db({"HYBRID": p})

        events = db.position_events.for_position("HYBRID", "TSLA")
        entry = next(e for e in events if e.event_type == "ENTRY")
        partial = next(e for e in events if e.event_type == "PARTIAL_EXIT")
        # Same convention as long: ENTRY positive, PARTIAL_EXIT negative.
        # Direction is reflected in `direction` column on positions, not in event sign.
        assert entry.delta_shares == 100.0
        assert partial.delta_shares == -50.0
        net = sum(e.delta_shares for e in events)
        assert net == 50.0  # = positions.shares (positive 50)
        db.reconcile.check_position_invariant()
    finally:
        db.close()
