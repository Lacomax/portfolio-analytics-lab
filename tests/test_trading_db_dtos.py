"""DB-shape dataclasses: round-trip via sqlite3.Row → dataclass."""

import sqlite3
from datetime import UTC, datetime

from src.persistence.trading_db.dtos import (
    BreakerEvent,
    CashEvent,
    DecisionRow,
    PositionEvent,
    PositionRow,
    SignalRow,
    SnapshotRow,
    TradeRow,
)


def test_cash_event_from_row():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE cash_events (
        id INTEGER PRIMARY KEY, ts TEXT, portfolio TEXT, delta_cash REAL,
        reason TEXT, source_table TEXT, source_id INTEGER, metadata TEXT
    )""")
    conn.execute(
        "INSERT INTO cash_events (ts, portfolio, delta_cash, reason) VALUES (?,?,?,?)",
        ("2026-01-01T00:00:00+00:00", "HYBRID", -100.5, "ENTRY_FILL"),
    )
    row = conn.execute("SELECT * FROM cash_events").fetchone()
    evt = CashEvent.from_row(row)
    assert evt.portfolio == "HYBRID"
    assert evt.delta_cash == -100.5
    assert evt.reason == "ENTRY_FILL"
    assert evt.source_table is None


def test_all_dtos_importable():
    assert CashEvent is not None
    assert PositionEvent is not None
    assert BreakerEvent is not None
    assert DecisionRow is not None
    assert SnapshotRow is not None
    assert TradeRow is not None
    assert PositionRow is not None
    assert SignalRow is not None


def test_position_row_has_composite_key_fields():
    """PK = (portfolio, symbol, entry_time). All three must be str."""
    now = datetime.now(UTC).isoformat()
    p = PositionRow(
        portfolio="HYBRID",
        symbol="AAPL",
        entry_time=now,
        direction="long",
        entry_price=150.0,
        current_price=151.0,
        shares=10.0,
        original_shares=10.0,
        stop_loss=145.0,
        trailing_stop=145.0,
        target=160.0,
        entry_commission=1.0,
        at_breakeven=False,
        signal_quality="EXCELLENT",
        signal_score=60.0,
        atr=2.5,
        highest_price=151.0,
        lowest_price=149.0,
        partial_exit_done=False,
        mae=-0.5,
        mfe=0.7,
        trailing_resets=0,
        multiplier=1.0,
        contract_month="",
        margin_cost=0.0,
        ib_execution=None,
        updated_at=now,
    )
    assert p.portfolio == "HYBRID"
    assert p.symbol == "AAPL"
    assert p.entry_time == now
