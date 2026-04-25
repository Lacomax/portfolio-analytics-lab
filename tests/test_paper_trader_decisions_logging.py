"""log_decision writes to db.decisions when trading_db is set."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from src.paper_trading.state_manager import StateManager
from src.persistence.trading_db import TradingDB


@pytest.fixture
def db(tmp_path: Path) -> Iterator[TradingDB]:
    """Create a TradingDB instance for testing."""
    d = TradingDB(path=tmp_path / "test.db")
    try:
        yield d
    finally:
        d.close()


@pytest.fixture
def state_manager(tmp_path: Path, db: TradingDB) -> StateManager:
    """Create a StateManager with DB configured."""
    return StateManager(
        state_file=tmp_path / "paper_trading_v4.json",
        heartbeat_file=tmp_path / "heartbeat.json",
        decisions_file=tmp_path / "v4_decisions.jsonl",
        signals_file=tmp_path / "signals.json",
        trading_db=db,
    )


def test_log_decision_writes_to_db(state_manager: StateManager, db: TradingDB) -> None:
    """SKIP decision with portfolio and symbol lands in db.decisions."""
    state_manager.log_decision(
        decision_type="SKIP",
        portfolio_name="HYBRID",
        symbol="AAPL",
        reason="cooldown active",
        details={"subtype": "COOLDOWN"},
    )
    rows = db.decisions.recent(portfolio="HYBRID")
    assert len(rows) == 1
    assert rows[0].type == "SKIP"
    assert rows[0].portfolio == "HYBRID"
    assert rows[0].symbol == "AAPL"


def test_log_decision_scan_has_no_portfolio(state_manager: StateManager, db: TradingDB) -> None:
    """SCAN decision has no portfolio/symbol."""
    state_manager.log_decision(
        decision_type="SCAN",
        portfolio_name="",
        symbol="",
        reason="cycle start",
    )
    rows = db.decisions.recent()
    assert len(rows) == 1
    assert rows[0].type == "SCAN"
    assert rows[0].portfolio is None or rows[0].portfolio == ""
    assert rows[0].symbol is None or rows[0].symbol == ""


def test_log_decision_writes_to_jsonl_fallback(state_manager: StateManager, tmp_path: Path) -> None:
    """Decision is always written to JSONL (legacy shadow)."""
    state_manager.log_decision(
        decision_type="ENTRY",
        portfolio_name="CONSERVATIVE",
        symbol="GLD",
        reason="score above threshold",
    )
    decisions_file = tmp_path / "v4_decisions.jsonl"
    assert decisions_file.exists()
    lines = decisions_file.read_text().strip().split("\n")
    assert len(lines) >= 1


def test_log_decision_with_invalid_subtype_skips_db(
    state_manager: StateManager, db: TradingDB
) -> None:
    """Invalid subtype does not crash; JSONL still written."""
    # Pass an invalid subtype in details (not validated by log_decision itself)
    state_manager.log_decision(
        decision_type="SKIP",
        portfolio_name="SMART",
        symbol="BTC",
        reason="bad subtype",
        details={"invalid_key": "value"},
    )
    # JSONL should still exist
    assert state_manager.decisions_file.exists()
