"""Signal save callsites migrate to db.signals.save()."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.paper_trading.state_manager import StateManager
from src.persistence.trading_db import TradingDB


@dataclass
class _FakeSignal:
    symbol: str = "AAPL"
    score: float = 60.0
    direction: str = "LONG"
    price: float = 150.0
    stop_loss: float = 145.0
    target: float = 160.0
    risk_reward: float = 2.0
    timestamp: str = ""
    confidence: float = 0.7
    entry_quality: str = "EXCELLENT"
    recommendation: str = "ENTER"

    def __post_init__(self) -> None:
        if not self.timestamp:
            self.timestamp = datetime.now(UTC).isoformat()


@pytest.fixture
def db(tmp_path: Path) -> Iterator[TradingDB]:
    d = TradingDB(path=tmp_path / "test.db")
    try:
        yield d
    finally:
        d.close()


def test_save_signals_writes_to_db(db: TradingDB, tmp_path: Path) -> None:
    """Verify save_signals writes scanned signals to db.signals."""
    sm = StateManager(
        state_file=tmp_path / "paper_trading_v4.json",
        heartbeat_file=tmp_path / "heartbeat_v4.json",
        decisions_file=tmp_path / "v4_decisions.jsonl",
        signals_file=tmp_path / "signals.json",
        trading_db=db,
    )
    signals = [
        {
            "symbol": "AAPL",
            "score": 60.0,
            "direction": "LONG",
            "price": 150.0,
            "stop_loss": 145.0,
            "target": 160.0,
            "risk_reward": 2.0,
            "timestamp": datetime.now(UTC).isoformat(),
            "confidence": 0.7,
            "entry_quality": "EXCELLENT",
            "recommendation": "ENTER",
        },
        {
            "symbol": "MSFT",
            "score": 50.0,
            "direction": "LONG",
            "price": 200.0,
            "stop_loss": 195.0,
            "target": 210.0,
            "risk_reward": 1.5,
            "timestamp": datetime.now(UTC).isoformat(),
            "confidence": 0.65,
            "entry_quality": "GOOD",
            "recommendation": "ENTER",
        },
    ]
    sm.save_signals(
        signals=signals,
        scan_count=1,
        current_regime="BULL",
        crypto_regime="BULL",
        current_vix=15.0,
        total_scanned=100,
    )
    rows = db.signals.get_recent(hours=1)
    assert len(rows) == 2
    symbols = {r.symbol for r in rows}
    assert symbols == {"AAPL", "MSFT"}


def test_save_signals_invalid_signal_rejected(db: TradingDB, tmp_path: Path) -> None:
    """Verify invalid signals are rejected and logged."""
    sm = StateManager(
        state_file=tmp_path / "paper_trading_v4.json",
        heartbeat_file=tmp_path / "heartbeat_v4.json",
        decisions_file=tmp_path / "v4_decisions.jsonl",
        signals_file=tmp_path / "signals.json",
        trading_db=db,
    )
    signals = [
        {
            "symbol": "AAPL",
            "score": 60.0,
            "direction": "LONG",
            "price": 150.0,
            "stop_loss": 145.0,
            "target": 160.0,
            "risk_reward": 2.0,
            "timestamp": datetime.now(UTC).isoformat(),
            "confidence": 0.7,
            "entry_quality": "EXCELLENT",
            "recommendation": "ENTER",
        },
        {
            # Invalid signal: score > 100
            "symbol": "MSFT",
            "score": 150.0,
            "direction": "LONG",
            "price": 200.0,
            "stop_loss": 195.0,
            "target": 210.0,
            "risk_reward": 1.5,
            "timestamp": datetime.now(UTC).isoformat(),
            "confidence": 0.65,
            "entry_quality": "GOOD",
            "recommendation": "ENTER",
        },
    ]
    sm.save_signals(
        signals=signals,
        scan_count=1,
        current_regime="BULL",
        crypto_regime="BULL",
        current_vix=15.0,
        total_scanned=100,
    )
    rows = db.signals.get_recent(hours=1)
    # Only AAPL should be saved (MSFT rejected)
    assert len(rows) == 1
    assert rows[0].symbol == "AAPL"
