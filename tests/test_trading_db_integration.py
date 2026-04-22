# tests/test_trading_db_integration.py
"""End-to-end scenario: full trade lifecycle through the V4-DB API.

Exercises the transaction() pattern, reconcile invariants, and
cross-table coherence that Phase 2 wiring will rely on. If this test
passes, the Phase 1 API surface is fit to wire.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.persistence.trading_db import TradingDB
from src.persistence.trading_db.dtos import PositionRow, SnapshotRow, TradeRow


def _position(**ov: Any) -> PositionRow:
    base: dict[str, Any] = {
        "portfolio": "HYBRID",
        "symbol": "AAPL",
        "entry_time": "2026-04-22T10:00:00+00:00",
        "direction": "long",
        "entry_price": 150.0,
        "current_price": 150.0,
        "shares": 10.0,
        "original_shares": 10.0,
        "stop_loss": 145.0,
        "trailing_stop": 145.0,
        "target": 160.0,
        "entry_commission": 1.0,
        "at_breakeven": False,
        "signal_quality": "EXCELLENT",
        "signal_score": 60.0,
        "atr": 2.5,
        "highest_price": 150.0,
        "lowest_price": 150.0,
        "partial_exit_done": False,
        "mae": None,
        "mfe": None,
        "trailing_resets": 0,
        "multiplier": 1.0,
        "contract_month": "",
        "margin_cost": 0.0,
        "ib_execution": None,
        "updated_at": "2026-04-22T10:00:00+00:00",
    }
    base.update(ov)
    return PositionRow(**base)


def test_full_trade_lifecycle(trading_db: TradingDB) -> None:
    db = trading_db

    # (a) INITIAL deposit
    db.cash_events.record(portfolio="HYBRID", delta_cash=10000.0, reason="INITIAL")

    # (b) ENTRY: buy 10 AAPL @ $150 ($1500 + $1 fee)
    with db.transaction() as txn:
        txn.cash_events.record(
            portfolio="HYBRID",
            delta_cash=-1500.0,
            reason="ENTRY_FILL",
        )
        txn.cash_events.record(
            portfolio="HYBRID",
            delta_cash=-1.0,
            reason="FEE",
        )
        txn.position_events.record(
            portfolio="HYBRID",
            symbol="AAPL",
            event_type="ENTRY",
            delta_shares=10.0,
            price=150.0,
        )
        txn.positions.upsert(_position())

    # (c) PARTIAL_EXIT: sell 4 @ $155
    with db.transaction() as txn:
        txn.cash_events.record(
            portfolio="HYBRID",
            delta_cash=620.0,
            reason="EXIT_FILL",
        )
        txn.position_events.record(
            portfolio="HYBRID",
            symbol="AAPL",
            event_type="PARTIAL_EXIT",
            delta_shares=-4.0,
            price=155.0,
        )
        txn.positions.upsert(_position(shares=6.0, partial_exit_done=True))

    # (d) FULL_EXIT: sell remaining 6 @ $158
    with db.transaction() as txn:
        trade = TradeRow(
            id=None,
            portfolio="HYBRID",
            symbol="AAPL",
            direction="long",
            entry_ts="2026-04-22T10:00:00+00:00",
            exit_ts="2026-04-22T12:00:00+00:00",
            duration_hours=2.0,
            entry_price=150.0,
            exit_price=158.0,
            shares=10.0,
            pnl_gross=100.0,
            fees=3.0,
            pnl_net=97.0,
            exit_reason="TAKE_PROFIT",
            mae=-0.5,
            mfe=2.0,
            signal_score=60.0,
            signal_quality="EXCELLENT",
            multiplier=1.0,
            ib_execution=None,
            signal_id=None,
            created_at=None,
        )
        trade_id = txn.trades.insert(trade)
        txn.cash_events.record(
            portfolio="HYBRID",
            delta_cash=948.0,
            reason="EXIT_FILL",
            source_table="trades",
            source_id=trade_id,
        )
        txn.position_events.record(
            portfolio="HYBRID",
            symbol="AAPL",
            event_type="FULL_EXIT",
            delta_shares=-6.0,
            price=158.0,
        )
        txn.positions.delete(
            "HYBRID",
            "AAPL",
            "2026-04-22T10:00:00+00:00",
        )

    # (e) Snapshot reflects the final cash after all events.
    # Cash: 10000 - 1500 - 1 + 620 + 948 = 10067
    final_cash = 10067.0
    db.snapshots.insert(
        SnapshotRow(
            id=None,
            portfolio="HYBRID",
            ts="2026-04-22T12:01:00+00:00",
            equity=final_cash,
            cash=final_cash,
            realized_pnl=97.0,
            unrealized_pnl=0.0,
            fees_total=3.0,
            open_positions=0,
            heat_pct=0.0,
            peak_equity=final_cash,
            drawdown_pct=0.0,
            vix=None,
            consecutive_losses=0,
            cooling_until=None,
            total_trades=1,
            wins=1,
            losses=0,
            total_commissions=3.0,
        )
    )

    # (f) All three reconciliation checks pass.
    drifts = db.reconcile.check_cash_invariant()
    assert drifts["HYBRID"] == pytest.approx(0.0)
    db.reconcile.check_position_invariant()
    db.reconcile.check_trade_linkage()

    # (g) Derived /metrics counters match the bootstrap-style aggregation.
    counters = db.trades.aggregate_counters(portfolio="HYBRID")
    assert counters["total_trades"] == 1
    assert counters["wins"] == 1
    assert counters["losses"] == 0
    assert counters["total_pnl_net"] == pytest.approx(97.0)
