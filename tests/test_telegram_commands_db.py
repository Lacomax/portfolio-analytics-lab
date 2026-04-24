"""Telegram command parity: each command produces expected output vs snapshot.

Snapshots in tests/fixtures/telegram_cmd_parity/ capture pre-cutover format.
Post-wiring tests assert that the DB-backed command produces bit-identical
output (modulo float tolerance on numeric fields).
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import (  # noqa: F401  # used by downstream tests (Tasks 15-18)
    AsyncMock,
    MagicMock,
)

import pytest

from src.persistence.trading_db import TradingDB
from src.persistence.trading_db.dtos import SnapshotRow

PARITY_DIR = Path(__file__).parent / "fixtures" / "telegram_cmd_parity"


@pytest.fixture
def seeded_db(trading_db: TradingDB) -> Iterator[TradingDB]:
    """Seed a consistent fixture state matching the parity snapshots."""
    for p in ("CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"):
        trading_db.cash_events.record(portfolio=p, delta_cash=10000.0, reason="INITIAL")
    for p in ("CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"):
        trading_db.snapshots.insert(
            SnapshotRow(
                id=None,
                portfolio=p,
                ts="2026-04-23T10:00:00+00:00",
                equity=10000.0,
                cash=10000.0,
                realized_pnl=0.0,
                unrealized_pnl=0.0,
                fees_total=0.0,
                open_positions=0,
                heat_pct=0.0,
                peak_equity=10000.0,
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
    yield trading_db


def _diff_float_tolerant(actual: str, expected: str, tol: float = 0.01) -> bool:
    """Compare two text blobs with tolerance on numeric tokens."""
    import re

    num = re.compile(r"-?\d+\.?\d*")
    a_nums = list(map(float, num.findall(actual)))
    e_nums = list(map(float, num.findall(expected)))
    if len(a_nums) != len(e_nums):
        return False
    for a, e in zip(a_nums, e_nums, strict=True):
        if abs(a - e) > tol:
            return False
    a_text = num.sub("X", actual)
    e_text = num.sub("X", expected)
    return a_text == e_text


def test_parity_fixtures_directory_exists() -> None:
    """Sanity: the parity fixtures directory is committed to the repo."""
    assert PARITY_DIR.exists()
    assert PARITY_DIR.is_dir()


def test_parity_fixtures_complete() -> None:
    """All 12 expected command parity files are present (may be empty until Tasks 15-18)."""
    expected = {
        "status",
        "positions",
        "trades",
        "metrics",
        "daily",
        "signals",
        "regime",
        "slippage",
        "pause",
        "resume",
        "analyze_AAPL",
        "close_SPY",
    }
    actual = {p.stem for p in PARITY_DIR.glob("*.txt")}
    missing = expected - actual
    assert not missing, f"Missing parity fixtures: {missing}"


# Per-command tests (Tasks 15-18) will be appended below.
