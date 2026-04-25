"""TradesRepo: insert + filter queries + post-cutover metrics derivation."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from src.persistence.trading_db.connection import create_connection
from src.persistence.trading_db.dtos import TradeRow
from src.persistence.trading_db.migrations import apply_pending
from src.persistence.trading_db.repositories.trades import TradesRepo


def _sample(**overrides) -> TradeRow:  # noqa: ANN003
    base = {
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
    return TradeRow(**base)


@pytest.fixture
def repo(tmp_path: Path) -> Iterator[TradesRepo]:
    c = create_connection(tmp_path / "test.db")
    apply_pending(c)
    try:
        yield TradesRepo(lambda: c)
    finally:
        c.close()


def test_insert_returns_id(repo: TradesRepo) -> None:
    id1 = repo.insert(_sample())
    id2 = repo.insert(_sample())
    assert id2 == id1 + 1


def test_get_closed_by_portfolio(repo: TradesRepo) -> None:
    repo.insert(_sample(portfolio="HYBRID"))
    repo.insert(_sample(portfolio="CONSERVATIVE"))
    trades = repo.get_closed(portfolio="HYBRID")
    assert len(trades) == 1
    assert trades[0].portfolio == "HYBRID"


def test_get_closed_filters_by_since(repo: TradesRepo) -> None:
    repo.insert(_sample(entry_ts="2026-04-20T10:00:00+00:00"))
    repo.insert(_sample(entry_ts="2026-04-22T10:00:00+00:00"))
    trades = repo.get_closed(since="2026-04-21T00:00:00+00:00")
    assert len(trades) == 1


def test_aggregate_counters_derived_from_trades(repo: TradesRepo) -> None:
    """Post-cutover /metrics derives counters from trades (advisor item 1)."""
    repo.insert(_sample(portfolio="HYBRID", pnl_net=10.0, fees=1.0))
    repo.insert(_sample(portfolio="HYBRID", pnl_net=-5.0, fees=1.0))
    repo.insert(_sample(portfolio="HYBRID", pnl_net=3.0, fees=1.0))
    repo.insert(_sample(portfolio="CONSERVATIVE", pnl_net=7.0, fees=1.0))
    agg = repo.aggregate_counters(portfolio="HYBRID")
    assert agg["total_trades"] == 3
    assert agg["wins"] == 2
    assert agg["losses"] == 1
    assert agg["total_pnl_net"] == pytest.approx(8.0)
    assert agg["total_fees"] == pytest.approx(3.0)


def test_aggregate_counters_all_portfolios(repo: TradesRepo) -> None:
    repo.insert(_sample(portfolio="HYBRID", pnl_net=10.0))
    repo.insert(_sample(portfolio="CONSERVATIVE", pnl_net=-5.0))
    agg = repo.aggregate_counters(portfolio=None)
    assert agg["total_trades"] == 2
    assert agg["wins"] == 1
    assert agg["losses"] == 1
