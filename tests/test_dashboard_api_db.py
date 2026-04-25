"""Dashboard /api/data shape + DB-compatibility (Phase 2 DB->JSON dual-write)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.persistence.trading_db import TradingDB


@pytest.fixture
def seeded_db_with_json(trading_db: TradingDB, tmp_path: Path) -> tuple[TradingDB, Path]:
    """Seed DB and produce the JSON shadow via StateManager.save_state dual-write."""
    from src.paper_trading.portfolio import Portfolio
    from src.paper_trading.state_manager import StateManager

    for p in ("CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"):
        trading_db.cash_events.record(portfolio=p, delta_cash=10000.0, reason="INITIAL")

    state_file = tmp_path / "paper_trading_v4.json"
    sm = StateManager(
        state_file=state_file,
        heartbeat_file=tmp_path / "heartbeat.json",
        decisions_file=tmp_path / "decisions.jsonl",
        signals_file=tmp_path / "signals.json",
        trading_db=trading_db,
    )
    portfolios = {
        name: Portfolio(name=name, initial_capital=10000.0)
        for name in ("CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX")
    }
    sm.load_state(portfolios, initial_capital=10000.0)
    sm.save_state(portfolios, scan_count=1)
    assert state_file.exists()
    return trading_db, state_file


def test_api_data_returns_5_portfolios(
    seeded_db_with_json: tuple[TradingDB, Path],
) -> None:
    """build_api_data_response returns 5 portfolios with expected keys."""
    db, state_file = seeded_db_with_json

    # Mock IB heartbeat so the function doesn't depend on a real daemon.
    # Both check_ib_heartbeat and StateStore are imported LAZILY inside
    # build_api_data_response() body (see scripts/serve_dashboard.py ~line 395 for the
    # `from src.utils.ib_status import check_ib_heartbeat` inside the function).
    # Lazy imports create symbols only at call-time, so:
    #   WRONG: patch("scripts.serve_dashboard.check_ib_heartbeat")  -> AttributeError
    #   RIGHT: patch("src.utils.ib_status.check_ib_heartbeat")      -> patches source
    # If you add more lazy imports, patch them at their source modules too.
    with (
        patch("src.utils.ib_status.check_ib_heartbeat") as mock_hb,
        patch("src.persistence.store.StateStore") as mock_store,
    ):
        mock_hb.return_value = MagicMock(positions=[], ib_connected=False, configured=False)
        mock_store.return_value.read.return_value = None

        from scripts.serve_dashboard import build_api_data_response

        data = build_api_data_response(trading_db=db, state_path=state_file)

    assert "portfolios" in data
    # The dashboard represents portfolios as dict keyed by portfolio name.
    # JSON shadow stores UPPERCASE keys; collect_data passes them through as-is.
    portfolios_dict = data["portfolios"]
    actual_lower = {k.lower() for k in portfolios_dict.keys()}
    expected = {"conservative", "hybrid", "smart", "carver", "max"}
    assert expected == actual_lower, (
        f"Expected exactly {len(expected)} portfolios {expected}, got {actual_lower}"
    )


def test_api_data_is_json_serializable(
    seeded_db_with_json: tuple[TradingDB, Path],
) -> None:
    """Response must be json-dumpable (no datetimes, no Decimals)."""
    db, state_file = seeded_db_with_json
    with (
        patch("src.utils.ib_status.check_ib_heartbeat") as mock_hb,
        patch("src.persistence.store.StateStore") as mock_store,
    ):
        mock_hb.return_value = MagicMock(positions=[], ib_connected=False, configured=False)
        mock_store.return_value.read.return_value = None

        from scripts.serve_dashboard import build_api_data_response

        data = build_api_data_response(trading_db=db, state_path=state_file)

    # Must not raise; use default=str to mirror what the HTTP handler does
    json.dumps(data, default=str)
