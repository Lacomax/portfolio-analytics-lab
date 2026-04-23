"""SignalsRepo: validation ported from signal_store.save_signal."""

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.persistence.trading_db.connection import create_connection
from src.persistence.trading_db.migrations import apply_pending
from src.persistence.trading_db.repositories.signals import SignalsRepo


@dataclass
class FakeSignal:
    symbol: str = "AAPL"
    score: float = 60.0
    direction: str = "LONG"
    price: float = 150.0
    stop_loss: float = 145.0
    target: float = 160.0
    risk_reward: float = 2.0
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    confidence: float = 0.7
    entry_quality: str = "EXCELLENT"
    recommendation: str = "ENTER"


@pytest.fixture
def repo(tmp_path: Path) -> Iterator[SignalsRepo]:
    c = create_connection(tmp_path / "test.db")
    apply_pending(c)
    try:
        yield SignalsRepo(lambda: c)
    finally:
        c.close()


def test_save_valid_signal(repo: SignalsRepo):
    id1 = repo.save(FakeSignal())
    assert id1 > 0


def test_save_rejects_nan_score(repo: SignalsRepo):
    assert repo.save(FakeSignal(score=float("nan"))) == -1


def test_save_rejects_out_of_range_score(repo: SignalsRepo):
    assert repo.save(FakeSignal(score=150.0)) == -1


def test_save_rejects_invalid_direction(repo: SignalsRepo):
    assert repo.save(FakeSignal(direction="HACK")) == -1


def test_save_rejects_long_with_stop_above_price(repo: SignalsRepo):
    """Cross-validation: long direction → stop_loss < price."""
    assert repo.save(FakeSignal(direction="LONG", price=150.0, stop_loss=160.0)) == -1


def test_save_rejects_zero_price(repo: SignalsRepo):
    assert repo.save(FakeSignal(price=0.0)) == -1


def test_get_recent(repo: SignalsRepo):
    repo.save(FakeSignal(symbol="AAPL"))
    repo.save(FakeSignal(symbol="MSFT"))
    signals = repo.get_recent(hours=24)
    assert len(signals) == 2


def test_stats_via_join(repo: SignalsRepo):
    """Spec D7: signal_stats derived via JOIN, not a separate table."""
    repo.save(FakeSignal(symbol="AAPL"))
    repo.save(FakeSignal(symbol="AAPL"))
    repo.save(FakeSignal(symbol="MSFT"))
    stats = repo.per_symbol_stats()
    # {'AAPL': {'total_signals': 2, ...}, 'MSFT': {...}}
    assert stats["AAPL"]["total_signals"] == 2
    assert stats["MSFT"]["total_signals"] == 1
