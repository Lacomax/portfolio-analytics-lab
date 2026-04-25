"""PositionsRepo: upsert open positions, DELETE on FULL_EXIT (advisor item 3)."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from src.persistence.trading_db.connection import create_connection
from src.persistence.trading_db.dtos import PositionRow
from src.persistence.trading_db.migrations import apply_pending
from src.persistence.trading_db.repositories.positions import PositionsRepo


def _sample(**overrides) -> PositionRow:  # noqa: ANN003
    base: dict[str, object] = {
        "portfolio": "HYBRID",
        "symbol": "AAPL",
        "entry_time": "2026-04-22T10:00:00+00:00",
        "direction": "long",
        "entry_price": 150.0,
        "current_price": 151.0,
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
        "highest_price": 151.0,
        "lowest_price": 149.0,
        "partial_exit_done": False,
        "mae": -0.5,
        "mfe": 0.7,
        "trailing_resets": 0,
        "multiplier": 1.0,
        "contract_month": "",
        "margin_cost": 0.0,
        "ib_execution": None,
        "updated_at": "2026-04-22T10:00:00+00:00",
    }
    base.update(overrides)
    return PositionRow(**base)


@pytest.fixture
def repo(tmp_path: Path) -> Iterator[PositionsRepo]:
    c = create_connection(tmp_path / "test.db")
    apply_pending(c)
    try:
        yield PositionsRepo(lambda: c)
    finally:
        c.close()


def test_upsert_inserts_new(repo: PositionsRepo) -> None:
    repo.upsert(_sample())
    all_positions = repo.all()
    assert len(all_positions) == 1


def test_upsert_replaces_existing(repo: PositionsRepo) -> None:
    repo.upsert(_sample(current_price=150.0))
    repo.upsert(_sample(current_price=155.0))
    positions = repo.all()
    assert len(positions) == 1
    assert positions[0].current_price == 155.0


def test_upsert_distinguishes_by_entry_time(repo: PositionsRepo) -> None:
    """Same (portfolio, symbol), different entry_time → two rows (pyramiding)."""
    repo.upsert(_sample(entry_time="2026-04-22T10:00:00+00:00"))
    repo.upsert(_sample(entry_time="2026-04-22T11:00:00+00:00"))
    positions = repo.all()
    assert len(positions) == 2


def test_get_by_key(repo: PositionsRepo) -> None:
    repo.upsert(_sample())
    p = repo.get("HYBRID", "AAPL", "2026-04-22T10:00:00+00:00")
    assert p is not None
    assert p.entry_price == 150.0


def test_get_returns_none_when_missing(repo: PositionsRepo) -> None:
    assert repo.get("HYBRID", "NOPE", "2026-01-01T00:00:00+00:00") is None


def test_delete_on_full_exit(repo: PositionsRepo) -> None:
    repo.upsert(_sample())
    removed = repo.delete("HYBRID", "AAPL", "2026-04-22T10:00:00+00:00")
    assert removed is True
    assert repo.get("HYBRID", "AAPL", "2026-04-22T10:00:00+00:00") is None


def test_delete_returns_false_when_missing(repo: PositionsRepo) -> None:
    removed = repo.delete("HYBRID", "NOPE", "2026-01-01T00:00:00+00:00")
    assert removed is False


def test_for_portfolio_returns_only_that_portfolio(repo: PositionsRepo) -> None:
    repo.upsert(_sample(portfolio="HYBRID"))
    repo.upsert(_sample(portfolio="CONSERVATIVE"))
    h = repo.for_portfolio("HYBRID")
    assert len(h) == 1
    assert h[0].portfolio == "HYBRID"


def test_shares_by_position_excludes_closed(repo: PositionsRepo) -> None:
    """Spec D10 / advisor item 3: closed positions do not appear here.

    After FULL_EXIT, the row is deleted. Reconcile uses this to compare
    against SUM(position_events). Invariant: for open positions (row
    exists), SUM(events)==shares; for closed (no row), SUM==0.
    """
    repo.upsert(_sample(portfolio="H", symbol="AAPL", shares=10.0))
    repo.upsert(_sample(portfolio="H", symbol="MSFT", shares=5.0))
    repo.delete("H", "AAPL", "2026-04-22T10:00:00+00:00")
    result = repo.shares_by_position()
    assert ("H", "MSFT") in result
    assert ("H", "AAPL") not in result
    assert result[("H", "MSFT")] == 5.0
