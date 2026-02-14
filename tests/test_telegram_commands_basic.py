"""
Tests for Telegram basic command handlers: /status, /positions, /trades, /help, /start.

Tests the async command functions in src/telegram/commands_basic.py using mocked
Telegram Update/Context objects and a mocked TradingTelegramBot instance.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest

from telegram import Chat, Message, Update, User

# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _inject_telegram_daemon(mock_telegram_daemon):
    """Autouse wrapper: injects mock telegram_daemon for every test in this file."""
    yield mock_telegram_daemon


@pytest.fixture
def mock_async_read_json(mock_telegram_daemon):
    """Convenience alias for the mock async_read_json from the daemon fixture."""
    return mock_telegram_daemon


@pytest.fixture
def mock_update():
    """Create a mock Telegram Update object."""
    update = MagicMock(spec=Update)
    message = MagicMock(spec=Message)
    message.text = "/status"
    message.reply_text = AsyncMock()
    user = MagicMock(spec=User)
    user.id = 12345
    message.from_user = user
    chat = MagicMock(spec=Chat)
    chat.id = 12345
    message.chat = chat
    update.message = message
    return update


@pytest.fixture
def mock_context():
    from telegram.ext import ContextTypes

    ctx = MagicMock(spec=ContextTypes.DEFAULT_TYPE)
    ctx.args = []
    return ctx


@pytest.fixture
def mock_bot():
    """Create a mock TradingTelegramBot with all needed methods."""
    bot = MagicMock()
    bot._has_message = MagicMock(return_value=True)
    bot._is_authorized = MagicMock(return_value=True)
    bot._check_rate_limit = AsyncMock(return_value=True)
    bot._safe_reply = AsyncMock(return_value=True)
    bot._truncate_message = MagicMock(side_effect=lambda x: x)
    bot._format_error = MagicMock(return_value="Error message")
    bot._invalidate_state_cache = AsyncMock()
    bot._get_cached_state = AsyncMock(return_value=None)
    bot._read_ib_live_v4_state = AsyncMock(return_value=None)
    bot._build_ib_portfolio_data = MagicMock(return_value=None)
    bot._extract_ib_positions = MagicMock(return_value=[])
    bot._fetch_prices_with_timeout = AsyncMock(return_value={})
    bot._calc_portfolio_stats = MagicMock(
        return_value={
            "equity": 10000,
            "cash": 10000,
            "realized": 0,
            "unrealized": 0,
            "fees": 0,
            "total": 0,
            "positions": 0,
            "trades": 0,
            "win_rate": 0,
            "heat": 0.0,
            "sharpe": 0.0,
        }
    )
    bot._calc_position_pnl = MagicMock(return_value=0.0)
    bot._get_regime_from_signals = AsyncMock(return_value=("BULL", "BULL"))
    bot._check_ib_v4_heartbeat = MagicMock(return_value=(False, None))
    return bot


SAMPLE_STATE = {
    "portfolios": {
        "conservative": {
            "equity": 10150.0,
            "cash": 8500.0,
            "total_fees": 45.0,
            "total_trades": 5,
            "wins": 3,
            "losses": 2,
            "win_rate": 60,
            "position_details": [
                {
                    "symbol": "AAPL",
                    "direction": "long",
                    "entry_price": 150.0,
                    "shares": 10,
                    "stop_loss": 145.0,
                    "target": 165.0,
                    "current_price": 152.0,
                    "entry_time": "2026-02-14T10:00:00",
                }
            ],
            "trades_history": [
                {
                    "symbol": "MSFT",
                    "direction": "long",
                    "entry_price": 400.0,
                    "shares": 5,
                    "pnl": 50.0,
                    "exit_reason": "TRAILING_STOP",
                    "entry_time": "2026-02-13T10:00:00",
                    "exit_time": "2026-02-13T14:00:00",
                    "entry_commission": 1.0,
                    "exit_commission": 1.0,
                    "mae": -1.5,
                    "mfe": 3.0,
                }
            ],
        },
        "hybrid": {
            "equity": 10200.0,
            "cash": 9000.0,
            "total_fees": 30.0,
            "total_trades": 3,
            "wins": 2,
            "losses": 1,
            "win_rate": 67,
            "position_details": [],
            "trades_history": [],
        },
        "smart": {
            "equity": 10050.0,
            "cash": 9500.0,
            "total_fees": 20.0,
            "total_trades": 2,
            "wins": 1,
            "losses": 1,
            "win_rate": 50,
            "position_details": [],
            "trades_history": [],
        },
        "carver": {
            "equity": 10100.0,
            "cash": 9200.0,
            "total_fees": 35.0,
            "total_trades": 4,
            "wins": 2,
            "losses": 2,
            "win_rate": 50,
            "position_details": [],
            "trades_history": [],
        },
        "max": {
            "equity": 10300.0,
            "cash": 8800.0,
            "total_fees": 50.0,
            "total_trades": 6,
            "wins": 4,
            "losses": 2,
            "win_rate": 67,
            "position_details": [],
            "trades_history": [],
        },
    }
}


# ===========================================================================
# /status tests
# ===========================================================================


@pytest.mark.asyncio
async def test_cmd_status_success(mock_update, mock_context, mock_bot):
    """cmd_status with valid state should call _safe_reply with formatted output."""
    from src.telegram.commands_basic import cmd_status

    mock_bot._get_cached_state = AsyncMock(return_value=SAMPLE_STATE)

    await cmd_status(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "PORTFOLIO STATUS" in reply_text


@pytest.mark.asyncio
async def test_cmd_status_no_state(mock_update, mock_context, mock_bot):
    """cmd_status with None state should tell user V4 has not started."""
    from src.telegram.commands_basic import cmd_status

    mock_bot._get_cached_state = AsyncMock(return_value=None)

    await cmd_status(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "no ha iniciado" in reply_text


@pytest.mark.asyncio
async def test_cmd_status_unauthorized(mock_update, mock_context, mock_bot):
    """cmd_status should do nothing if user is not authorized."""
    from src.telegram.commands_basic import cmd_status

    mock_bot._is_authorized = MagicMock(return_value=False)

    await cmd_status(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_not_called()
    mock_bot._get_cached_state.assert_not_called()


@pytest.mark.asyncio
async def test_cmd_status_rate_limited(mock_update, mock_context, mock_bot):
    """cmd_status should do nothing if rate limited."""
    from src.telegram.commands_basic import cmd_status

    mock_bot._check_rate_limit = AsyncMock(return_value=False)

    await cmd_status(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_not_called()
    mock_bot._get_cached_state.assert_not_called()


@pytest.mark.asyncio
async def test_cmd_status_error_handling(mock_update, mock_context, mock_bot):
    """cmd_status should reply with error message when exception occurs."""
    from src.telegram.commands_basic import cmd_status

    mock_bot._get_cached_state = AsyncMock(side_effect=RuntimeError("DB error"))

    await cmd_status(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert reply_text == "Error message"
    mock_bot._format_error.assert_called_once_with("obtener status")


# ===========================================================================
# /positions tests
# ===========================================================================


@pytest.mark.asyncio
async def test_cmd_positions_with_positions(
    mock_update, mock_context, mock_bot, mock_async_read_json
):
    """cmd_positions with open positions should format and display them."""
    from src.telegram.commands_basic import cmd_positions

    mock_async_read_json.return_value = SAMPLE_STATE
    mock_bot._read_ib_live_v4_state = AsyncMock(return_value=None)
    mock_bot._extract_ib_positions = MagicMock(return_value=[])
    mock_bot._fetch_prices_with_timeout = AsyncMock(return_value={"AAPL": 155.0})

    await cmd_positions(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "POSICIONES" in reply_text
    assert "CON" in reply_text


@pytest.mark.asyncio
async def test_cmd_positions_empty(
    mock_update, mock_context, mock_bot, mock_async_read_json
):
    """cmd_positions with no positions should say no positions."""
    from src.telegram.commands_basic import cmd_positions

    empty_state = {
        "portfolios": {
            "conservative": {"position_details": [], "trades_history": []},
            "hybrid": {"position_details": [], "trades_history": []},
            "smart": {"position_details": [], "trades_history": []},
            "carver": {"position_details": [], "trades_history": []},
            "max": {"position_details": [], "trades_history": []},
        }
    }
    mock_async_read_json.return_value = empty_state
    mock_bot._read_ib_live_v4_state = AsyncMock(return_value=None)
    mock_bot._extract_ib_positions = MagicMock(return_value=[])

    await cmd_positions(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "No hay posiciones" in reply_text


@pytest.mark.asyncio
async def test_cmd_positions_with_ib(
    mock_update, mock_context, mock_bot, mock_async_read_json
):
    """cmd_positions with IB positions should show IB section."""
    from src.telegram.commands_basic import cmd_positions

    empty_paper = {
        "portfolios": {
            "conservative": {"position_details": [], "trades_history": []},
            "hybrid": {"position_details": [], "trades_history": []},
            "smart": {"position_details": [], "trades_history": []},
            "carver": {"position_details": [], "trades_history": []},
            "max": {"position_details": [], "trades_history": []},
        }
    }

    ib_positions = [
        {
            "symbol": "NVDA",
            "direction": "long",
            "entry_price": 800.0,
            "shares": 3,
            "stop_loss": 780.0,
            "target": 850.0,
            "current_price": 810.0,
            "entry_time": "2026-02-14T09:30:00",
            "multiplier": 1.0,
        }
    ]

    mock_async_read_json.return_value = empty_paper
    mock_bot._read_ib_live_v4_state = AsyncMock(
        return_value={"portfolio": "CARVER", "positions": ib_positions}
    )
    mock_bot._extract_ib_positions = MagicMock(return_value=ib_positions)
    mock_bot._fetch_prices_with_timeout = AsyncMock(return_value={"NVDA": 815.0})

    await cmd_positions(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "IB" in reply_text


# ===========================================================================
# /trades tests
# ===========================================================================


@pytest.mark.asyncio
async def test_cmd_trades_with_history(
    mock_update, mock_context, mock_bot, mock_async_read_json
):
    """cmd_trades with trade history should format and display trades."""
    from src.telegram.commands_basic import cmd_trades

    mock_async_read_json.return_value = SAMPLE_STATE
    mock_bot._read_ib_live_v4_state = AsyncMock(return_value=None)

    await cmd_trades(mock_update, mock_context, mock_bot)

    assert mock_bot._safe_reply.call_count >= 1
    all_calls = mock_bot._safe_reply.call_args_list
    full_text = " ".join(call[0][1] for call in all_calls)
    assert "TRADES" in full_text
    assert "CON" in full_text


@pytest.mark.asyncio
async def test_cmd_trades_empty(
    mock_update, mock_context, mock_bot, mock_async_read_json
):
    """cmd_trades with no trade history should say no trades."""
    from src.telegram.commands_basic import cmd_trades

    empty_state = {
        "portfolios": {
            "conservative": {
                "position_details": [],
                "trades_history": [],
                "total_trades": 0,
                "wins": 0,
                "losses": 0,
                "win_rate": 0,
            },
            "hybrid": {
                "position_details": [],
                "trades_history": [],
                "total_trades": 0,
                "wins": 0,
                "losses": 0,
                "win_rate": 0,
            },
            "smart": {
                "position_details": [],
                "trades_history": [],
                "total_trades": 0,
                "wins": 0,
                "losses": 0,
                "win_rate": 0,
            },
            "carver": {
                "position_details": [],
                "trades_history": [],
                "total_trades": 0,
                "wins": 0,
                "losses": 0,
                "win_rate": 0,
            },
            "max": {
                "position_details": [],
                "trades_history": [],
                "total_trades": 0,
                "wins": 0,
                "losses": 0,
                "win_rate": 0,
            },
        }
    }
    mock_async_read_json.return_value = empty_state

    await cmd_trades(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "No hay trades" in reply_text


@pytest.mark.asyncio
async def test_cmd_trades_multi_message(
    mock_update, mock_context, mock_bot, mock_async_read_json
):
    """cmd_trades with enough trades should split into multiple messages."""
    from src.telegram.commands_basic import cmd_trades

    # Create 8 trades per portfolio (the default display limit).
    # Use long symbol names and high prices to make each row bigger.
    # With 5 paper portfolios + 1 IB portfolio = 6 sections, each ~900 chars,
    # total ~5400 chars exceeds the 4000 char split threshold.
    many_trades = []
    for i in range(8):
        many_trades.append(
            {
                "symbol": f"SYM{i:02d}",
                "direction": "long",
                "entry_price": 1000.0 + i * 100,
                "shares": 100,
                "pnl": 50.0 * (1 if i % 2 == 0 else -1),
                "exit_reason": "TRAILING_STOP",
                "entry_time": f"2026-02-{10 + (i % 5):02d}T10:00:00",
                "exit_time": f"2026-02-{10 + (i % 5):02d}T14:00:00",
                "entry_commission": 2.50,
                "exit_commission": 2.50,
                "mae": -2.0,
                "mfe": 4.0,
            }
        )

    state_with_many = {
        "portfolios": {
            "conservative": {
                "position_details": [],
                "trades_history": many_trades,
                "total_trades": 8,
                "wins": 4,
                "losses": 4,
                "win_rate": 50,
            },
            "hybrid": {
                "position_details": [],
                "trades_history": many_trades,
                "total_trades": 8,
                "wins": 4,
                "losses": 4,
                "win_rate": 50,
            },
            "smart": {
                "position_details": [],
                "trades_history": many_trades,
                "total_trades": 8,
                "wins": 4,
                "losses": 4,
                "win_rate": 50,
            },
            "carver": {
                "position_details": [],
                "trades_history": many_trades,
                "total_trades": 8,
                "wins": 4,
                "losses": 4,
                "win_rate": 50,
            },
            "max": {
                "position_details": [],
                "trades_history": many_trades,
                "total_trades": 8,
                "wins": 4,
                "losses": 4,
                "win_rate": 50,
            },
        }
    }

    mock_async_read_json.return_value = state_with_many

    # Add IB trades as 6th portfolio to guarantee total exceeds 4000 chars
    ib_state = {
        "portfolio": "CARVER",
        "trades": many_trades,
    }
    mock_bot._read_ib_live_v4_state = AsyncMock(return_value=ib_state)

    await cmd_trades(mock_update, mock_context, mock_bot)

    # 6 sections (5 paper + 1 IB) at ~900 chars each = ~5400 chars total,
    # exceeding the 4000 char split threshold => multiple messages
    assert mock_bot._safe_reply.call_count >= 2


# ===========================================================================
# /help and /start tests
# ===========================================================================


@pytest.mark.asyncio
async def test_cmd_help_compact(mock_update, mock_context, mock_bot):
    """cmd_help without 'full' should show compact command list (delegates to cmd_start)."""
    from src.telegram.commands_basic import cmd_help

    mock_update.message.text = "/help"

    await cmd_help(mock_update, mock_context, mock_bot)

    # cmd_help delegates to cmd_start which uses reply_text with reply_markup
    mock_update.message.reply_text.assert_called_once()
    reply_text = mock_update.message.reply_text.call_args[0][0]
    assert "Trading Bot V4" in reply_text
    assert "/status" in reply_text


@pytest.mark.asyncio
async def test_cmd_help_full(mock_update, mock_context, mock_bot):
    """cmd_help with 'full' keyword should show detailed help."""
    from src.telegram.commands_basic import cmd_help

    mock_update.message.text = "/help full"

    await cmd_help(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "AYUDA DETALLADA" in reply_text
    assert "/close SYMBOL" in reply_text


# ===========================================================================
# handle_unknown tests
# ===========================================================================


@pytest.mark.asyncio
async def test_handle_unknown_keyboard_button(mock_update, mock_context, mock_bot):
    """handle_unknown should route keyboard button 'Status' to cmd_status handler."""
    from src.telegram.commands_basic import handle_unknown

    mock_update.message.text = "Status"
    mock_bot.cmd_status = AsyncMock()

    await handle_unknown(mock_update, mock_context, mock_bot)

    mock_bot.cmd_status.assert_awaited_once_with(mock_update, mock_context)


@pytest.mark.asyncio
async def test_handle_unknown_unrecognized_command(mock_update, mock_context, mock_bot):
    """handle_unknown with an unknown /command should reply with 'not recognized'."""
    from src.telegram.commands_basic import handle_unknown

    mock_update.message.text = "/foobar"

    await handle_unknown(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "no reconocido" in reply_text


@pytest.mark.asyncio
async def test_handle_unknown_random_text(mock_update, mock_context, mock_bot):
    """handle_unknown with random text should fall back to cmd_start."""
    from src.telegram.commands_basic import handle_unknown

    mock_update.message.text = "hello world"

    await handle_unknown(mock_update, mock_context, mock_bot)

    # Falls back to cmd_start which uses reply_text with reply_markup
    mock_update.message.reply_text.assert_called_once()
    reply_text = mock_update.message.reply_text.call_args[0][0]
    assert "Trading Bot V4" in reply_text
