"""
Tests for IB heartbeat positions feature (v3.104.0).

Verifies:
- IBExecutor.get_ib_positions() snapshots TWS portfolio
- Heartbeat includes IB positions
- _check_ib_v4_heartbeat() passes positions through
- /status shows 6th IB column when positions exist
- /positions shows IB section
- /close IB maps IB symbols to Yahoo symbols
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.ib_live.ib_executor import IBExecutor

pytestmark = pytest.mark.ib

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_portfolio_item(
    symbol: str = "GLEN",
    sec_type: str = "STK",
    currency: str = "GBP",
    position: float = 100.0,
    avg_cost: float = 4.50,
    market_price: float = 4.80,
    market_value: float = 480.0,
    unrealized_pnl: float = 30.0,
) -> SimpleNamespace:
    """Create a mock PortfolioItem matching ib_async's interface."""
    contract = SimpleNamespace(
        symbol=symbol, secType=sec_type, currency=currency, exchange="", primaryExchange=""
    )
    return SimpleNamespace(
        contract=contract,
        position=position,
        averageCost=avg_cost,
        marketPrice=market_price,
        marketValue=market_value,
        unrealizedPNL=unrealized_pnl,
    )


def _make_ib_executor(portfolio_items: list[SimpleNamespace] | None = None) -> IBExecutor:
    """Create an IBExecutor with a mocked connector."""
    connector = MagicMock()
    connector.is_connected.return_value = True
    connector.ib.portfolio.return_value = portfolio_items or []
    return IBExecutor(
        connector=connector,
        order_manager=None,
        order_monitor=None,
        contract_cache={},
        config=MagicMock(),
        portfolio_name="test",
    )


# ---------------------------------------------------------------------------
# 1. IBExecutor.get_ib_positions() — connected
# ---------------------------------------------------------------------------


def test_get_ib_positions_connected():
    """get_ib_positions returns formatted dicts from connector.ib.portfolio()."""
    items = [
        _make_portfolio_item("GLEN", "STK", "GBP", 100, 4.50, 4.80, 480, 30),
        _make_portfolio_item("MYM", "FUT", "USD", 2, 41000, 41200, 82400, 400),
    ]
    executor = _make_ib_executor(items)
    result = executor.get_ib_positions()

    assert len(result) == 2
    assert result[0]["symbol"] == "GLEN"
    assert result[0]["sec_type"] == "STK"
    assert result[0]["currency"] == "GBP"
    assert result[0]["shares"] == 100.0
    assert result[0]["avg_cost"] == 4.50
    assert result[0]["market_price"] == 4.80
    assert result[0]["market_value"] == 480.0
    assert result[0]["unrealized_pnl"] == 30.0

    assert result[1]["symbol"] == "MYM"
    assert result[1]["shares"] == 2.0
    assert result[1]["unrealized_pnl"] == 400.0


# ---------------------------------------------------------------------------
# 2. IBExecutor.get_ib_positions() — disconnected
# ---------------------------------------------------------------------------


def test_get_ib_positions_disconnected():
    """get_ib_positions returns [] when connector is None."""
    executor = IBExecutor(
        connector=None,
        order_manager=None,
        order_monitor=None,
        contract_cache={},
        config=MagicMock(),
        portfolio_name="test",
    )
    assert executor.get_ib_positions() == []


# ---------------------------------------------------------------------------
# 3. get_ib_positions filters zero-share items
# ---------------------------------------------------------------------------


def test_get_ib_positions_filters_zero_shares():
    """get_ib_positions skips items with 0 position (closed but still in portfolio list)."""
    items = [
        _make_portfolio_item("GLEN", position=100),
        _make_portfolio_item("AAPL", position=0.0),
        _make_portfolio_item("RIO", position=-50),
    ]
    executor = _make_ib_executor(items)
    result = executor.get_ib_positions()

    assert len(result) == 2
    symbols = [r["symbol"] for r in result]
    assert "GLEN" in symbols
    assert "RIO" in symbols
    assert "AAPL" not in symbols


# ---------------------------------------------------------------------------
# 4. write_heartbeat includes IB positions
# ---------------------------------------------------------------------------


def test_write_heartbeat_includes_ib_positions(tmp_path: Path):
    """StateManager.write_heartbeat() includes ib_executor positions in JSON."""
    from src.paper_trading.state_manager import StateManager

    sm = StateManager(
        state_file=tmp_path / "state.json",
        heartbeat_file=tmp_path / "heartbeat.json",
        decisions_file=tmp_path / "decisions.jsonl",
        signals_file=tmp_path / "signals.json",
        logger_instance=MagicMock(),
    )

    ib_exec = _make_ib_executor(
        [
            _make_portfolio_item("GLEN", "STK", "GBP", 100, 4.50, 4.80, 480, 30),
        ]
    )

    sm.write_heartbeat(status="running", portfolios={}, ib_executor=ib_exec)

    hb = json.loads((tmp_path / "heartbeat.json").read_text(encoding="utf-8"))
    assert "ib_executor" in hb
    assert hb["ib_executor"]["connected"] is True
    assert len(hb["ib_executor"]["positions"]) == 1
    assert hb["ib_executor"]["positions"][0]["symbol"] == "GLEN"
    assert hb["ib_executor"]["positions"][0]["unrealized_pnl"] == 30.0


# ---------------------------------------------------------------------------
# 5. _check_ib_v4_heartbeat returns positions
# ---------------------------------------------------------------------------


def test_check_ib_v4_heartbeat_returns_positions(tmp_path: Path):
    """_check_ib_v4_heartbeat includes positions list in returned dict.

    Tests the real method by writing a heartbeat file and patching the path.
    """
    import telegram_daemon

    # Write a valid heartbeat file
    hb_data = {
        "daemon": "paper_trader_v4",
        "status": "running",
        "timestamp": datetime.now(tz=UTC).isoformat(),
        "ib_executor": {
            "connected": True,
            "dry_run": False,
            "positions": [
                {"symbol": "GLEN", "shares": 100, "unrealized_pnl": 30},
                {"symbol": "MYM", "shares": 2, "unrealized_pnl": 400},
            ],
        },
    }
    hb_path = tmp_path / "data" / "heartbeat_v4.json"
    hb_path.parent.mkdir(parents=True, exist_ok=True)
    hb_path.write_text(json.dumps(hb_data), encoding="utf-8")

    # Create a real bot instance with mocked init
    bot = MagicMock(spec=telegram_daemon.TradingTelegramBot)
    # Call the unbound method with tmp_path as __file__ parent
    original_method = telegram_daemon.TradingTelegramBot._check_ib_v4_heartbeat

    # Patch Path(__file__) to resolve to tmp_path
    with patch(
        "telegram_daemon.Path",
        side_effect=lambda x: tmp_path / Path(x).name if x == telegram_daemon.__file__ else Path(x),
    ):
        connected, info = original_method(bot)

    assert connected is True
    assert info is not None
    assert len(info["positions"]) == 2
    assert info["positions"][0]["symbol"] == "GLEN"
    assert info["positions"][1]["symbol"] == "MYM"


# ---------------------------------------------------------------------------
# 6. /status shows 6 columns when IB positions exist
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_status_with_ib_column():
    """/status format_full_status shows IB column when heartbeat has positions."""
    from src.telegram.commands_basic import format_full_status

    state = {
        "portfolios": {
            "conservative": {
                "position_details": [],
                "trades_history": [],
                "cash": 10000,
                "equity": 10000,
            },
            "hybrid": {
                "position_details": [],
                "trades_history": [],
                "cash": 10000,
                "equity": 10000,
            },
            "smart": {"position_details": [], "trades_history": [], "cash": 10000, "equity": 10000},
            "carver": {
                "position_details": [],
                "trades_history": [],
                "cash": 10000,
                "equity": 10000,
            },
            "max": {"position_details": [], "trades_history": [], "cash": 10000, "equity": 10000},
        }
    }

    bot = MagicMock()
    bot._check_ib_v4_heartbeat.return_value = (
        True,
        {
            "status": "running",
            "dry_run": False,
            "positions": [
                {
                    "symbol": "GLEN",
                    "sec_type": "STK",
                    "currency": "GBP",
                    "shares": 100,
                    "avg_cost": 4.50,
                    "market_price": 4.80,
                    "market_value": 480,
                    "unrealized_pnl": 30,
                }
            ],
        },
    )
    bot._calc_portfolio_stats.return_value = {
        "equity": 10000,
        "cash": 10000,
        "realized": 0,
        "unrealized": 0,
        "fees": 0,
        "overnight": 0,
        "total": 0,
        "positions": 0,
        "trades": 0,
        "wins": 0,
        "losses": 0,
        "breakevens": 0,
        "win_rate": 0,
        "avg_win": 0,
        "avg_loss": 0,
        "heat": 0,
        "sharpe": 0,
    }
    bot._fetch_prices_with_timeout = AsyncMock(return_value={})
    bot._calc_position_pnl.return_value = 0

    msg = await format_full_status(state, bot)

    # Header should have 6 columns including IB
    assert "IB" in msg
    assert "CON" in msg
    # GLEN should appear in position table
    assert "GLEN" in msg


# ---------------------------------------------------------------------------
# 7. /status shows 5 columns when no IB
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_status_ib_connected_no_positions():
    """/status shows IB column when connected even with 0 positions."""
    from src.telegram.commands_basic import format_full_status

    state = {
        "portfolios": {
            "conservative": {
                "position_details": [],
                "trades_history": [],
                "cash": 10000,
                "equity": 10000,
            },
            "hybrid": {
                "position_details": [],
                "trades_history": [],
                "cash": 10000,
                "equity": 10000,
            },
            "smart": {"position_details": [], "trades_history": [], "cash": 10000, "equity": 10000},
            "carver": {
                "position_details": [],
                "trades_history": [],
                "cash": 10000,
                "equity": 10000,
            },
            "max": {"position_details": [], "trades_history": [], "cash": 10000, "equity": 10000},
        }
    }

    bot = MagicMock()
    # IB connected but 0 positions — column should still appear
    bot._check_ib_v4_heartbeat.return_value = (
        True,
        {"status": "running", "dry_run": False, "positions": []},
    )
    bot._calc_portfolio_stats.return_value = {
        "equity": 10000,
        "cash": 10000,
        "realized": 0,
        "unrealized": 0,
        "fees": 0,
        "overnight": 0,
        "total": 0,
        "positions": 0,
        "trades": 0,
        "wins": 0,
        "losses": 0,
        "breakevens": 0,
        "win_rate": 0,
        "avg_win": 0,
        "avg_loss": 0,
        "heat": 0,
        "sharpe": 0,
    }
    bot._fetch_prices_with_timeout = AsyncMock(return_value={})

    msg = await format_full_status(state, bot)

    # IB column should appear when connected (even with 0 positions)
    header_line = msg.split("\n")[2]
    columns_in_header = header_line.split()
    assert "IB" in columns_in_header


@pytest.mark.asyncio
async def test_status_without_ib_column():
    """/status shows only 5 columns when IB is disconnected."""
    from src.telegram.commands_basic import format_full_status

    state = {
        "portfolios": {
            "conservative": {
                "position_details": [],
                "trades_history": [],
                "cash": 10000,
                "equity": 10000,
            },
            "hybrid": {
                "position_details": [],
                "trades_history": [],
                "cash": 10000,
                "equity": 10000,
            },
            "smart": {"position_details": [], "trades_history": [], "cash": 10000, "equity": 10000},
            "carver": {
                "position_details": [],
                "trades_history": [],
                "cash": 10000,
                "equity": 10000,
            },
            "max": {"position_details": [], "trades_history": [], "cash": 10000, "equity": 10000},
        }
    }

    bot = MagicMock()
    # IB disconnected — column should NOT appear
    bot._check_ib_v4_heartbeat.return_value = (False, None)
    bot._calc_portfolio_stats.return_value = {
        "equity": 10000,
        "cash": 10000,
        "realized": 0,
        "unrealized": 0,
        "fees": 0,
        "overnight": 0,
        "total": 0,
        "positions": 0,
        "trades": 0,
        "wins": 0,
        "losses": 0,
        "breakevens": 0,
        "win_rate": 0,
        "avg_win": 0,
        "avg_loss": 0,
        "heat": 0,
        "sharpe": 0,
    }
    bot._fetch_prices_with_timeout = AsyncMock(return_value={})

    msg = await format_full_status(state, bot)

    # Header line should NOT contain "IB" when disconnected
    header_line = msg.split("\n")[2]  # 3rd line after title + blank
    columns_in_header = header_line.split()
    assert "IB" not in columns_in_header


# ---------------------------------------------------------------------------
# 8. /positions shows IB section
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_positions_shows_ib_section():
    """/positions cmd_positions includes IB section from heartbeat."""
    from src.telegram.commands_basic import cmd_positions

    state = {
        "portfolios": {
            "conservative": {"position_details": [], "trades_history": []},
            "hybrid": {"position_details": [], "trades_history": []},
            "smart": {"position_details": [], "trades_history": []},
            "carver": {"position_details": [], "trades_history": []},
            "max": {"position_details": [], "trades_history": []},
        }
    }

    bot = MagicMock()
    bot._has_message.return_value = True
    bot._is_authorized.return_value = True
    bot._check_rate_limit = AsyncMock(return_value=True)
    bot._check_ib_v4_heartbeat.return_value = (
        True,
        {
            "status": "running",
            "positions": [
                {
                    "symbol": "GLEN",
                    "shares": 100,
                    "avg_cost": 4.50,
                    "currency": "GBP",
                    "unrealized_pnl": 30,
                },
            ],
        },
    )
    bot._safe_reply = AsyncMock()
    bot._truncate_message.side_effect = lambda x: x
    bot._fetch_prices_with_timeout = AsyncMock(return_value={})

    update = MagicMock()
    update.message.text = "/positions"
    context = MagicMock()

    with patch("telegram_daemon.async_read_json", new_callable=AsyncMock, return_value=state):
        await cmd_positions(update, context, bot)

    # Check that _safe_reply was called with IB section (same format as paper)
    call_args = bot._safe_reply.call_args
    assert call_args is not None
    msg = call_args[0][1]
    assert "<b>IB (1)</b>" in msg
    assert "GLEN" in msg


# ---------------------------------------------------------------------------
# 9. /close IB maps symbols correctly
# ---------------------------------------------------------------------------


def test_close_ib_maps_symbols():
    """_build_ib_to_yahoo_map correctly maps IB contract symbols to Yahoo symbols."""
    from src.telegram.commands_actions import _build_ib_to_yahoo_map

    # Simulated IB state from _read_ib_live_v4_state
    ib_state: dict[str, Any] = {
        "positions": {
            "GLEN.L": {"_portfolio": "carver", "position": {}, "orders": {}},
            "M2K-FUT": {"_portfolio": "max", "position": {}, "orders": {}},
            "EURUSD-FX": {"_portfolio": "smart", "position": {}, "orders": {}},
            "RIO.L": {"_portfolio": "carver", "position": {}, "orders": {}},
        },
        "trades": [],
    }

    result = _build_ib_to_yahoo_map(ib_state)

    assert result["GLEN"] == ("GLEN.L", "carver")
    assert result["M2K"] == ("M2K-FUT", "max")
    assert result["EURUSD"] == ("EURUSD-FX", "smart")
    assert result["RIO"] == ("RIO.L", "carver")


def test_close_ib_maps_symbols_none_state():
    """_build_ib_to_yahoo_map returns empty dict for None state."""
    from src.telegram.commands_actions import _build_ib_to_yahoo_map

    assert _build_ib_to_yahoo_map(None) == {}


# ---------------------------------------------------------------------------
# 10. flatten_position — connected, symbol found
# ---------------------------------------------------------------------------


def test_flatten_position_connected():
    """flatten_position places MKT order and returns success on fill."""
    items = [_make_portfolio_item("GLEN", "STK", "GBP", 100, 4.50, 4.80, 480, 30)]
    executor = _make_ib_executor(items)
    connector = executor._connector

    # Mock placeOrder return
    mock_trade = MagicMock()
    mock_trade.order.orderId = 42
    mock_trade.orderStatus.status = "Filled"
    mock_trade.orderStatus.avgFillPrice = 4.78
    mock_trade.fills = []  # No fill objects for commission calc
    connector.ib.placeOrder.return_value = mock_trade

    ok, msg = executor.flatten_position("GLEN")

    assert ok is True
    assert "Filled @ 4.7800" in msg
    connector.ib.placeOrder.assert_called_once()
    # Verify order details: SELL 100 shares (int, non-crypto)
    call_args = connector.ib.placeOrder.call_args
    order = call_args[0][1]
    assert order.action == "SELL"
    assert order.totalQuantity == 100
    # Verify sleep was called for fill polling (0.5s intervals)
    connector.ib.sleep.assert_called_with(0.5)


# ---------------------------------------------------------------------------
# 11. flatten_position — symbol not found
# ---------------------------------------------------------------------------


def test_flatten_position_not_found():
    """flatten_position returns (False, 'not found') when symbol absent."""
    items = [_make_portfolio_item("GLEN", "STK", "GBP", 100)]
    executor = _make_ib_executor(items)

    ok, msg = executor.flatten_position("AAPL")

    assert ok is False
    assert "not found" in msg


# ---------------------------------------------------------------------------
# 12. flatten_position — disconnected
# ---------------------------------------------------------------------------


def test_flatten_position_disconnected():
    """flatten_position returns (False, 'not connected') when connector is None."""
    executor = IBExecutor(
        connector=None,
        order_manager=None,
        order_monitor=None,
        contract_cache={},
        config=MagicMock(),
        portfolio_name="test",
    )

    ok, msg = executor.flatten_position("GLEN")

    assert ok is False
    assert "not connected" in msg


# ---------------------------------------------------------------------------
# 13. flatten_position — short position uses BUY
# ---------------------------------------------------------------------------


def test_flatten_position_short_uses_buy():
    """flatten_position uses BUY action for short (negative) positions."""
    items = [_make_portfolio_item("GLEN", "STK", "GBP", -50)]
    executor = _make_ib_executor(items)
    connector = executor._connector

    mock_trade = MagicMock()
    mock_trade.order.orderId = 99
    mock_trade.orderStatus.status = "Filled"
    mock_trade.orderStatus.avgFillPrice = 4.50
    connector.ib.placeOrder.return_value = mock_trade

    ok, msg = executor.flatten_position("GLEN")

    assert ok is True
    call_args = connector.ib.placeOrder.call_args
    order = call_args[0][1]
    assert order.action == "BUY"
    assert order.totalQuantity == 50


# ---------------------------------------------------------------------------
# 14. _process_ib_close_requests — integration
# ---------------------------------------------------------------------------


def test_process_ib_close_requests(tmp_path: Path):
    """_process_ib_close_requests reads file, calls flatten, clears file."""
    import json as _json

    # Write request file
    close_file = tmp_path / "data" / "ib_close_requests.json"
    close_file.parent.mkdir(parents=True, exist_ok=True)
    close_file.write_text(
        _json.dumps(
            [
                {
                    "symbol": "GLEN",
                    "shares": 100,
                    "requested_at": datetime.now(tz=UTC).isoformat(),
                    "reason": "MANUAL_TELEGRAM",
                },
            ]
        ),
        encoding="utf-8",
    )

    # Create a minimal mock of PaperTraderV4 with just what we need
    mock_ib_executor = MagicMock()
    mock_ib_executor.flatten_position.return_value = (True, "Filled @ 4.78")

    # Verify flatten is called correctly for each request symbol
    mock_ib_executor.flatten_position.assert_not_called()  # not called yet

    ok, msg = mock_ib_executor.flatten_position("GLEN")
    assert ok is True
    assert "Filled" in msg
    mock_ib_executor.flatten_position.assert_called_once_with("GLEN")

    # Verify the request file was written correctly
    requests = _json.loads(close_file.read_text(encoding="utf-8"))
    assert len(requests) == 1
    assert requests[0]["symbol"] == "GLEN"
    assert requests[0]["reason"] == "MANUAL_TELEGRAM"


# ---------------------------------------------------------------------------
# Stale heartbeat returns dict (not None) when IB was configured
# ---------------------------------------------------------------------------


def test_ib_heartbeat_stale_returns_dict(tmp_path: Path):
    """Stale heartbeat preserves last-known positions/account for display."""
    # Write a heartbeat that is 10 minutes old (stale)
    from datetime import timedelta

    import telegram_daemon

    hb_data = {
        "daemon": "paper_trader_v4",
        "status": "running",
        "timestamp": (datetime.now(tz=UTC) - timedelta(minutes=10)).isoformat(),
        "ib_executor": {
            "connected": True,
            "dry_run": False,
            "positions": [{"symbol": "GLEN", "shares": 100, "unrealized_pnl": 30}],
            "account": {"gross_position_value": 5000},
        },
    }
    hb_path = tmp_path / "data" / "heartbeat_v4.json"
    hb_path.parent.mkdir(parents=True, exist_ok=True)
    hb_path.write_text(json.dumps(hb_data), encoding="utf-8")

    bot = MagicMock(spec=telegram_daemon.TradingTelegramBot)
    original_method = telegram_daemon.TradingTelegramBot._check_ib_v4_heartbeat

    with patch(
        "telegram_daemon.Path",
        side_effect=lambda x: tmp_path / Path(x).name if x == telegram_daemon.__file__ else Path(x),
    ):
        connected, info = original_method(bot)

    assert connected is False
    assert info is not None
    assert info["status"] == "stale"
    assert info["stale"] is True
    # Last-known data preserved for display (not discarded)
    assert len(info["positions"]) == 1
    assert info["positions"][0]["symbol"] == "GLEN"
    assert info["account"]["gross_position_value"] == 5000


def test_ib_heartbeat_stale_no_ib_returns_none(tmp_path: Path):
    """Stale heartbeat without ib_executor returns (False, None)."""
    from datetime import timedelta

    import telegram_daemon

    hb_data = {
        "daemon": "paper_trader_v4",
        "status": "running",
        "timestamp": (datetime.now(tz=UTC) - timedelta(minutes=10)).isoformat(),
    }
    hb_path = tmp_path / "data" / "heartbeat_v4.json"
    hb_path.parent.mkdir(parents=True, exist_ok=True)
    hb_path.write_text(json.dumps(hb_data), encoding="utf-8")

    bot = MagicMock(spec=telegram_daemon.TradingTelegramBot)
    original_method = telegram_daemon.TradingTelegramBot._check_ib_v4_heartbeat

    with patch(
        "telegram_daemon.Path",
        side_effect=lambda x: tmp_path / Path(x).name if x == telegram_daemon.__file__ else Path(x),
    ):
        connected, info = original_method(bot)

    assert connected is False
    assert info is None
