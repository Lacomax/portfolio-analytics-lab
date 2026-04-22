# tests/test_trading_db_reconcile.py
"""Reconciliation invariants: cash, position shares, trade linkage.

These are the runtime checks that close bug #194 class structurally:
any drift between snapshots and their source event logs is detected
deterministically rather than relying on code discipline.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest

from src.persistence.trading_db import ReconciliationError, TradingDB
from src.persistence.trading_db.dtos import PositionRow, SnapshotRow, TradeRow


def _mk_snapshot(portfolio: str, cash: float) -> SnapshotRow:
    return SnapshotRow(
        id=None,
        portfolio=portfolio,
        ts="2026-04-22T10:00:00+00:00",
        equity=cash,
        cash=cash,
        realized_pnl=0.0,
        unrealized_pnl=0.0,
        fees_total=0.0,
        open_positions=0,
        heat_pct=0.0,
        peak_equity=cash,
        drawdown_pct=0.0,
        vix=None,
        consecutive_losses=0,
        cooling_until=None,
        total_trades=0,
        wins=0,
        losses=0,
        total_commissions=0.0,
    )


def _mk_position(portfolio: str, symbol: str, shares: float) -> PositionRow:
    return PositionRow(
        portfolio=portfolio,
        symbol=symbol,
        entry_time="2026-04-22T10:00:00+00:00",
        direction="long",
        entry_price=100.0,
        current_price=100.0,
        shares=shares,
        original_shares=shares,
        stop_loss=95.0,
        trailing_stop=95.0,
        target=110.0,
        entry_commission=1.0,
        at_breakeven=False,
        signal_quality=None,
        signal_score=None,
        atr=None,
        highest_price=None,
        lowest_price=None,
        partial_exit_done=False,
        mae=None,
        mfe=None,
        trailing_resets=0,
        multiplier=1.0,
        contract_month="",
        margin_cost=0.0,
        ib_execution=None,
        updated_at="2026-04-22T10:00:00+00:00",
    )


@pytest.fixture
def db(tmp_path: Path) -> Iterator[TradingDB]:
    d = TradingDB(path=tmp_path / "test.db")
    try:
        yield d
    finally:
        d.close()


def test_cash_invariant_passes_when_consistent(db: TradingDB) -> None:
    db.cash_events.record(portfolio="H", delta_cash=10000.0, reason="INITIAL")
    db.cash_events.record(portfolio="H", delta_cash=-200.0, reason="ENTRY_FILL")
    db.snapshots.insert(_mk_snapshot("H", cash=9800.0))
    drifts = db.reconcile.check_cash_invariant()
    assert drifts == {"H": 0.0}


def test_cash_invariant_detects_drift(db: TradingDB) -> None:
    db.cash_events.record(portfolio="H", delta_cash=10000.0, reason="INITIAL")
    db.snapshots.insert(_mk_snapshot("H", cash=9500.0))  # 500 drift
    with pytest.raises(ReconciliationError, match="cash"):
        db.reconcile.check_cash_invariant()


def test_cash_invariant_raises_with_drift_dict(db: TradingDB) -> None:
    db.cash_events.record(portfolio="H", delta_cash=10000.0, reason="INITIAL")
    db.snapshots.insert(_mk_snapshot("H", cash=9500.0))
    try:
        db.reconcile.check_cash_invariant()
        pytest.fail("expected ReconciliationError")
    except ReconciliationError as exc:
        assert "H" in str(exc)
        assert "500" in str(exc)


def test_position_invariant_open_position(db: TradingDB) -> None:
    """Open position: SUM(events.delta_shares) == positions.shares."""
    db.positions.upsert(_mk_position("H", "A", shares=10.0))
    db.position_events.record(
        portfolio="H",
        symbol="A",
        event_type="ENTRY",
        delta_shares=10.0,
        price=100.0,
    )
    db.reconcile.check_position_invariant()  # passes


def test_position_invariant_closed_position(db: TradingDB) -> None:
    """Closed position: no row in positions; SUM(events) must equal 0."""
    db.position_events.record(
        portfolio="H",
        symbol="A",
        event_type="ENTRY",
        delta_shares=10.0,
        price=100.0,
    )
    db.position_events.record(
        portfolio="H",
        symbol="A",
        event_type="FULL_EXIT",
        delta_shares=-10.0,
        price=105.0,
    )
    # No positions row (was never inserted or was deleted)
    db.reconcile.check_position_invariant()  # passes


def test_position_invariant_detects_open_drift(db: TradingDB) -> None:
    """Open row but events don't sum to shares."""
    db.positions.upsert(_mk_position("H", "A", shares=10.0))
    db.position_events.record(
        portfolio="H",
        symbol="A",
        event_type="ENTRY",
        delta_shares=8.0,
        price=100.0,  # should be 10
    )
    with pytest.raises(ReconciliationError, match="position"):
        db.reconcile.check_position_invariant()


def test_position_invariant_detects_orphan_closed(db: TradingDB) -> None:
    """Closed position (no row) but events don't sum to 0."""
    db.position_events.record(
        portfolio="H",
        symbol="A",
        event_type="ENTRY",
        delta_shares=10.0,
        price=100.0,
    )
    # Missing exit event
    with pytest.raises(ReconciliationError, match="position"):
        db.reconcile.check_position_invariant()


def test_trade_linkage_passes(db: TradingDB) -> None:
    trade = TradeRow(
        id=None,
        portfolio="H",
        symbol="A",
        direction="long",
        entry_ts="2026-04-22T10:00:00+00:00",
        exit_ts="2026-04-22T11:00:00+00:00",
        duration_hours=1.0,
        entry_price=100.0,
        exit_price=105.0,
        shares=10.0,
        pnl_gross=50.0,
        fees=2.0,
        pnl_net=48.0,
        exit_reason="TAKE_PROFIT",
        mae=None,
        mfe=None,
        signal_score=None,
        signal_quality=None,
        multiplier=1.0,
        ib_execution=None,
        signal_id=None,
        created_at=None,
    )
    with db.transaction() as txn:
        trade_id = txn.trades.insert(trade)
        txn.cash_events.record(
            portfolio="H",
            delta_cash=-1000.0,
            reason="ENTRY_FILL",
            source_table="trades",
            source_id=trade_id,
        )
        txn.cash_events.record(
            portfolio="H",
            delta_cash=1050.0,
            reason="EXIT_FILL",
            source_table="trades",
            source_id=trade_id,
        )
    db.reconcile.check_trade_linkage()  # passes


def test_trade_linkage_detects_unlinked_trade(db: TradingDB) -> None:
    trade = TradeRow(
        id=None,
        portfolio="H",
        symbol="A",
        direction="long",
        entry_ts="2026-04-22T10:00:00+00:00",
        exit_ts="2026-04-22T11:00:00+00:00",
        duration_hours=1.0,
        entry_price=100.0,
        exit_price=105.0,
        shares=10.0,
        pnl_gross=50.0,
        fees=2.0,
        pnl_net=48.0,
        exit_reason="TAKE_PROFIT",
        mae=None,
        mfe=None,
        signal_score=None,
        signal_quality=None,
        multiplier=1.0,
        ib_execution=None,
        signal_id=None,
        created_at=None,
    )
    db.trades.insert(trade)  # no linked cash_events
    with pytest.raises(ReconciliationError, match="linkage"):
        db.reconcile.check_trade_linkage()
