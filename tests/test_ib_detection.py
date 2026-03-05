"""
Tests for IB position detection via config-based fallback.

Verifies that _read_ib_live_v4_state() detects IB positions from
IB-backed portfolios even when ib_execution data is missing
(serialization loss bug from v3.103.0).

These tests import the REAL telegram_daemon module (no autouse mock).
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import telegram_daemon

pytestmark = pytest.mark.ib


def _mock_cfg_with_executor(carver_executor: str = "paper") -> MagicMock:
    """Create a mock _cfg with _raw that mirrors config.yaml structure.

    The code reads executor from _cfg._raw["entry"][pname]["executor"]
    (and _cfg._raw["max"]["executor"] for MAX).
    """
    mock = MagicMock()
    mock._raw = {
        "entry": {
            "conservative": {"executor": "paper"},
            "hybrid": {"executor": "paper"},
            "smart": {"executor": "paper"},
            "carver": {"executor": carver_executor},
        },
        "max": {"executor": "paper"},
    }
    return mock


# ---------------------------------------------------------------------------
# _read_ib_live_v4_state config-aware detection
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_read_ib_live_v4_state_config_fallback():
    """_read_ib_live_v4_state detects IB positions via config even without ib_execution."""
    # State with CARVER position that has NO ib_execution (serialization loss bug)
    state_no_ib_exec = {
        "portfolios": {
            "conservative": {"position_details": [], "trades_history": []},
            "hybrid": {"position_details": [], "trades_history": []},
            "smart": {"position_details": [], "trades_history": []},
            "carver": {
                "position_details": [
                    {
                        "symbol": "NVDA",
                        "direction": "long",
                        "entry_price": 800.0,
                        "shares": 5,
                        # No ib_execution field
                    }
                ],
                "trades_history": [
                    {
                        "symbol": "AAPL",
                        "pnl": 50.0,
                        "entry_commission": 1.0,
                        "exit_commission": 1.0,
                        # No ib_execution field
                    }
                ],
            },
            "max": {"position_details": [], "trades_history": []},
        }
    }

    bot = MagicMock()
    bot._get_cached_state = AsyncMock(return_value=state_no_ib_exec)

    mock_cfg = _mock_cfg_with_executor(carver_executor="both")

    with patch.object(telegram_daemon, "_cfg", mock_cfg):
        result = await telegram_daemon.TradingTelegramBot._read_ib_live_v4_state(bot)

    assert result is not None
    assert "NVDA" in result["positions"]
    assert result["positions"]["NVDA"]["_portfolio"] == "carver"
    assert result["positions"]["NVDA"]["orders"]["state"] == "OPEN"
    # Trade from IB portfolio also included
    assert len(result["trades"]) == 1
    assert result["trades"][0]["symbol"] == "AAPL"
    assert result["total_commissions"] == 2.0


@pytest.mark.asyncio
async def test_read_ib_live_v4_state_no_config_fallback():
    """_read_ib_live_v4_state returns None when no IB portfolios and no ib_execution."""
    state_no_ib = {
        "portfolios": {
            "conservative": {
                "position_details": [
                    {"symbol": "AAPL", "direction": "long", "entry_price": 150.0, "shares": 10}
                ],
                "trades_history": [],
            },
            "hybrid": {"position_details": [], "trades_history": []},
            "smart": {"position_details": [], "trades_history": []},
            "carver": {"position_details": [], "trades_history": []},
            "max": {"position_details": [], "trades_history": []},
        }
    }

    bot = MagicMock()
    bot._get_cached_state = AsyncMock(return_value=state_no_ib)

    # All portfolios are paper-only
    mock_cfg = _mock_cfg_with_executor(carver_executor="paper")

    with patch.object(telegram_daemon, "_cfg", mock_cfg):
        result = await telegram_daemon.TradingTelegramBot._read_ib_live_v4_state(bot)

    assert result is None


@pytest.mark.asyncio
async def test_read_ib_live_v4_state_with_ib_execution():
    """_read_ib_live_v4_state works with actual ib_execution data (normal path)."""
    state_with_ib = {
        "portfolios": {
            "conservative": {"position_details": [], "trades_history": []},
            "hybrid": {"position_details": [], "trades_history": []},
            "smart": {"position_details": [], "trades_history": []},
            "carver": {
                "position_details": [
                    {
                        "symbol": "MSFT",
                        "direction": "long",
                        "entry_price": 420.0,
                        "shares": 3,
                        "ib_execution": {
                            "status": "OPEN",
                            "order_ids": {"sl": 101, "tp": 102},
                            "current_stop": 410.0,
                        },
                    }
                ],
                "trades_history": [],
            },
            "max": {"position_details": [], "trades_history": []},
        }
    }

    bot = MagicMock()
    bot._get_cached_state = AsyncMock(return_value=state_with_ib)

    mock_cfg = _mock_cfg_with_executor(carver_executor="both")

    with patch.object(telegram_daemon, "_cfg", mock_cfg):
        result = await telegram_daemon.TradingTelegramBot._read_ib_live_v4_state(bot)

    assert result is not None
    assert "MSFT" in result["positions"]
    pos = result["positions"]["MSFT"]
    assert pos["orders"]["state"] == "OPEN"
    assert pos["orders"]["sl_order_id"] == 101
    assert pos["orders"]["tp_order_id"] == 102
    assert pos["last_ib_stop_price"] == 410.0


@pytest.mark.asyncio
async def test_read_ib_live_v4_state_mixed_ib_execution():
    """Config fallback + real ib_execution coexist for different positions."""
    state_mixed = {
        "portfolios": {
            "conservative": {"position_details": [], "trades_history": []},
            "hybrid": {"position_details": [], "trades_history": []},
            "smart": {"position_details": [], "trades_history": []},
            "carver": {
                "position_details": [
                    {
                        "symbol": "AAPL",
                        "direction": "long",
                        "entry_price": 150.0,
                        "shares": 10,
                        # No ib_execution (lost)
                    },
                    {
                        "symbol": "MSFT",
                        "direction": "long",
                        "entry_price": 420.0,
                        "shares": 3,
                        "ib_execution": {
                            "status": "OPEN",
                            "order_ids": {"sl": 101},
                            "current_stop": 410.0,
                        },
                    },
                ],
                "trades_history": [],
            },
            "max": {"position_details": [], "trades_history": []},
        }
    }

    bot = MagicMock()
    bot._get_cached_state = AsyncMock(return_value=state_mixed)

    mock_cfg = _mock_cfg_with_executor(carver_executor="both")

    with patch.object(telegram_daemon, "_cfg", mock_cfg):
        result = await telegram_daemon.TradingTelegramBot._read_ib_live_v4_state(bot)

    assert result is not None
    # Both positions detected
    assert "AAPL" in result["positions"]
    assert "MSFT" in result["positions"]
    # AAPL has fallback defaults (no ib_execution)
    assert result["positions"]["AAPL"]["orders"]["state"] == "OPEN"
    assert result["positions"]["AAPL"]["last_ib_stop_price"] == 0
    # MSFT has real ib_execution data
    assert result["positions"]["MSFT"]["orders"]["sl_order_id"] == 101
    assert result["positions"]["MSFT"]["last_ib_stop_price"] == 410.0
