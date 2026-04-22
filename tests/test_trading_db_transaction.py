"""TradingDB.transaction(): shared connection, atomic multi-table writes."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from src.persistence.trading_db import TradingDB
from src.persistence.trading_db.dtos import TradeRow


def _sample_trade(**overrides) -> TradeRow:  # noqa: ANN003
    base: dict[str, object] = {
        "id": None,
        "portfolio": "HYBRID",
        "symbol": "AAPL",
        "direction": "long",
        "entry_ts": "2026-04-22T10:00:00+00:00",
        "exit_ts": "2026-04-22T12:00:00+00:00",
        "duration_hours": 2.0,
        "entry_price": 150.0,
        "exit_price": 152.0,
        "shares": 10.0,
        "pnl_gross": 20.0,
        "fees": 2.0,
        "pnl_net": 18.0,
        "exit_reason": "TAKE_PROFIT",
        "mae": -0.5,
        "mfe": 1.5,
        "signal_score": 60.0,
        "signal_quality": "EXCELLENT",
        "multiplier": 1.0,
        "ib_execution": None,
        "signal_id": None,
        "created_at": None,
    }
    base.update(overrides)
    return TradeRow(**base)  # type: ignore[arg-type]


@pytest.fixture
def db(tmp_path: Path) -> Iterator[TradingDB]:
    d = TradingDB(path=tmp_path / "test.db")
    try:
        yield d
    finally:
        d.close()


def test_transaction_commits_on_success(db: TradingDB) -> None:
    with db.transaction() as txn:
        txn.cash_events.record(portfolio="H", delta_cash=10.0, reason="INITIAL")
        txn.cash_events.record(portfolio="H", delta_cash=-5.0, reason="FEE")
    sums = db.cash_events.sum_by_portfolio()
    assert sums["H"] == pytest.approx(5.0)


def test_transaction_rolls_back_on_exception(db: TradingDB) -> None:
    with pytest.raises(RuntimeError):
        with db.transaction() as txn:
            txn.cash_events.record(portfolio="H", delta_cash=10.0, reason="INITIAL")
            raise RuntimeError("boom")
    sums = db.cash_events.sum_by_portfolio()
    assert sums == {}


def test_transaction_multitable_atomic(db: TradingDB) -> None:
    """Entry operation writes 4 tables; failure in one rolls back all."""
    try:
        with db.transaction() as txn:
            trade_id = txn.trades.insert(_sample_trade())
            txn.cash_events.record(
                portfolio="HYBRID",
                delta_cash=-1500.0,
                reason="ENTRY_FILL",
                source_table="trades",
                source_id=trade_id,
            )
            txn.position_events.record(
                portfolio="HYBRID",
                symbol="AAPL",
                event_type="ENTRY",
                delta_shares=10.0,
                price=150.0,
            )
            # Invalid event_type triggers ValueError mid-transaction
            txn.position_events.record(
                portfolio="HYBRID",
                symbol="AAPL",
                event_type="HACK",
                delta_shares=0.0,
                price=150.0,
            )
    except ValueError:
        pass
    # All three preceding writes must be rolled back
    assert db.trades.get_closed() == []
    assert db.cash_events.sum_by_portfolio() == {}
    assert db.position_events.sum_shares_by_position() == {}


def test_transaction_visible_after_commit(db: TradingDB) -> None:
    with db.transaction() as txn:
        txn.cash_events.record(portfolio="H", delta_cash=100.0, reason="INITIAL")
    # New connection (outside txn) reads committed data
    assert db.cash_events.for_portfolio("H")[0].delta_cash == 100.0
