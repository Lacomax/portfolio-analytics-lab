"""Breaker migration: StateStore breakers/*.json -> db.breaker_events.

pause_manager.trip/reset writes to db when PauseManager is constructed
with trading_db set.
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from src.persistence.trading_db import TradingDB


@pytest.fixture
def db(tmp_path: Path) -> Iterator[TradingDB]:
    d = TradingDB(path=tmp_path / "test.db")
    try:
        yield d
    finally:
        d.close()


def test_pause_manager_trip_writes_to_db(db: TradingDB, tmp_path: Path) -> None:
    from src.utils.pause_manager import PauseManager

    pm = PauseManager(
        state_dir=tmp_path / "state",
        trading_db=db,
    )
    pm.trip(portfolio="HYBRID", breaker_type="DAILY_LOSS", reason="daily -3.5%")
    events = db.breaker_events.recent_for_portfolio("HYBRID")
    assert len(events) == 1
    assert events[0].state == "TRIPPED"
    assert events[0].breaker_type == "DAILY_LOSS"


def test_pause_manager_reset_writes_to_db(db: TradingDB, tmp_path: Path) -> None:
    from src.utils.pause_manager import PauseManager

    pm = PauseManager(state_dir=tmp_path / "state", trading_db=db)
    pm.trip(portfolio="HYBRID", breaker_type="DAILY_LOSS", reason="x")
    pm.reset(portfolio="HYBRID", breaker_type="DAILY_LOSS")
    events = db.breaker_events.recent_for_portfolio("HYBRID")
    assert len(events) == 2
    # Newest first
    assert events[0].state == "RESET"
    assert events[1].state == "TRIPPED"


def test_cutover_migrate_breakers(tmp_path: Path) -> None:
    """--migrate-breakers reads existing breakers/*.json -> TRIPPED events."""
    state_dir = tmp_path / "data" / "state" / "breakers"
    state_dir.mkdir(parents=True)
    (state_dir / "HYBRID.json").write_text(
        json.dumps(
            {
                "tripped_at": "2026-04-22T10:00:00+00:00",
                "breaker_type": "DAILY_LOSS",
                "reason": "daily -3.2%",
                "reset_at": None,
            }
        )
    )
    (tmp_path / "data").mkdir(exist_ok=True)
    # Initialise DB
    db = TradingDB(path=tmp_path / "data" / "trading.db")
    db.close()
    script = Path(__file__).parent.parent / "scripts" / "cutover_v4db.py"
    r = subprocess.run(
        [sys.executable, str(script), "--migrate-breakers"],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
    )
    assert r.returncode == 0, f"stdout={r.stdout} stderr={r.stderr}"
    db = TradingDB(path=tmp_path / "data" / "trading.db")
    try:
        events = db.breaker_events.recent_for_portfolio("HYBRID")
        assert len(events) == 1
        assert events[0].state == "TRIPPED"
        assert events[0].breaker_type == "DAILY_LOSS"
    finally:
        db.close()
