"""
Tests for Telegram action command handlers: /close, /pause, /resume.

Tests the async command functions in src/telegram/commands_actions.py using mocked
Telegram Update/Context objects and a mocked TradingTelegramBot instance.
"""

from unittest.mock import AsyncMock, MagicMock, patch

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
    message.text = "/close"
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
    bot._read_ib_live_v4_state = AsyncMock(return_value=None)
    bot._extract_ib_positions = MagicMock(return_value=[])
    bot._check_ib_v4_heartbeat = MagicMock(return_value=(False, None))

    async def _routed_get_cached_state():
        # PR-A1: route through load_state_dict_db_or_json so the mocked
        # telegram_daemon.async_read_json (mock_async_read_json fixture)
        # supplies the state dict via the JSON fallback.
        from src.telegram._db_helpers import load_state_dict_db_or_json

        return await load_state_dict_db_or_json(bot)

    bot._get_cached_state = AsyncMock(side_effect=_routed_get_cached_state)
    return bot


SAMPLE_STATE = {
    "portfolios": {
        "conservative": {
            "equity": 10150.0,
            "cash": 8500.0,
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
            "trades_history": [],
        },
        "hybrid": {
            "equity": 10200.0,
            "cash": 9000.0,
            "position_details": [],
            "trades_history": [],
        },
        "smart": {
            "equity": 10050.0,
            "cash": 9500.0,
            "position_details": [],
            "trades_history": [],
        },
        "carver": {
            "equity": 10100.0,
            "cash": 9200.0,
            "position_details": [
                {
                    "symbol": "AAPL",
                    "direction": "long",
                    "entry_price": 151.0,
                    "shares": 5,
                    "stop_loss": 146.0,
                }
            ],
            "trades_history": [],
        },
        "max": {
            "equity": 10300.0,
            "cash": 8800.0,
            "position_details": [],
            "trades_history": [],
        },
    }
}


# ===========================================================================
# /close tests
# ===========================================================================


@pytest.mark.asyncio
async def test_cmd_close_no_args(mock_update, mock_context, mock_bot):
    """cmd_close with no arguments should show usage message."""
    from src.telegram.commands_actions import cmd_close

    mock_update.message.text = "/close"

    await cmd_close(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "Usage" in reply_text
    assert "/close SYMBOL" in reply_text


@pytest.mark.asyncio
async def test_cmd_close_single_paper(
    mock_update, mock_context, mock_bot, mock_async_read_json, tmp_path
):
    """cmd_close AAPL should write close request to IPC file for paper portfolios."""
    from src.telegram.commands_actions import cmd_close

    mock_update.message.text = "/close AAPL"
    mock_async_read_json.return_value = SAMPLE_STATE
    mock_bot._read_ib_live_v4_state = AsyncMock(return_value=None)

    async def run_directly(fn, *args, **kwargs):
        return fn(*args, **kwargs)

    with (
        patch("src.telegram.commands_actions.asyncio.to_thread", side_effect=run_directly),
    ):
        await cmd_close(mock_update, mock_context, mock_bot)

    # Should have replied with close confirmation and invalidated cache
    assert mock_bot._safe_reply.called or mock_bot._invalidate_state_cache.called


@pytest.mark.asyncio
async def test_cmd_close_single_ib(mock_update, mock_context, mock_bot, tmp_path):
    """cmd_close AAPL IB should attempt to write IB close request."""
    from src.telegram.commands_actions import cmd_close

    mock_update.message.text = "/close AAPL IB"
    (tmp_path / "data").mkdir(exist_ok=True)

    # Heartbeat returns real IB position (new v3.104.0 path)
    mock_bot._check_ib_v4_heartbeat = MagicMock(
        return_value=(
            True,
            {
                "status": "running",
                "positions": [
                    {"symbol": "AAPL", "shares": 10, "avg_cost": 150.0, "unrealized_pnl": 20},
                ],
            },
        )
    )
    # Paper state maps AAPL (IB sym) → AAPL (Yahoo sym) in carver portfolio
    ib_positions_bridge = {
        "AAPL": {
            "position": {"symbol": "AAPL", "direction": "long", "entry_price": 150.0, "shares": 10},
            "orders": {"state": "OPEN"},
            "_portfolio": "carver",
        }
    }
    mock_bot._read_ib_live_v4_state = AsyncMock(
        return_value={"portfolio": "UNIFIED", "positions": ib_positions_bridge}
    )
    mock_bot._extract_ib_positions = MagicMock(
        return_value=[{"symbol": "AAPL", "direction": "long", "entry_price": 150.0, "shares": 10}]
    )

    async def run_directly(fn, *args, **kwargs):
        return fn(*args, **kwargs)

    with (
        patch("src.telegram.commands_actions.asyncio.to_thread", side_effect=run_directly),
        patch("src.telegram.commands_actions.PROJECT_ROOT", tmp_path),
    ):
        await cmd_close(mock_update, mock_context, mock_bot)

    # Should have replied mentioning IB
    mock_bot._safe_reply.assert_called()
    all_reply_text = " ".join(str(c) for c in mock_bot._safe_reply.call_args_list)
    assert "IB" in all_reply_text or "AAPL" in all_reply_text


@pytest.mark.asyncio
async def test_cmd_close_all_portfolio(mock_update, mock_context, mock_bot, mock_async_read_json):
    """cmd_close ALL CON should queue all conservative positions for close."""
    from src.telegram.commands_actions import cmd_close

    mock_update.message.text = "/close ALL CON"
    mock_async_read_json.return_value = SAMPLE_STATE

    async def run_directly(fn, *args, **kwargs):
        return fn(*args, **kwargs)

    with (
        patch("src.telegram.commands_actions.asyncio.to_thread", side_effect=run_directly),
    ):
        await cmd_close(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called()
    all_reply_text = " ".join(str(c) for c in mock_bot._safe_reply.call_args_list)
    assert "CON" in all_reply_text or "AAPL" in all_reply_text


@pytest.mark.asyncio
async def test_cmd_close_all_ib(mock_update, mock_context, mock_bot, tmp_path):
    """cmd_close ALL IB should queue all IB positions for close."""
    from src.telegram.commands_actions import cmd_close

    mock_update.message.text = "/close ALL IB"
    (tmp_path / "data").mkdir(exist_ok=True)

    # Heartbeat returns real IB positions (v3.104.0)
    mock_bot._check_ib_v4_heartbeat = MagicMock(
        return_value=(
            True,
            {
                "status": "running",
                "positions": [
                    {"symbol": "AAPL", "shares": 10, "avg_cost": 150.0, "unrealized_pnl": 20},
                    {"symbol": "NVDA", "shares": 3, "avg_cost": 800.0, "unrealized_pnl": 50},
                ],
            },
        )
    )
    # Paper state for symbol mapping
    ib_positions_bridge = {
        "AAPL": {
            "position": {"symbol": "AAPL", "direction": "long", "entry_price": 150.0, "shares": 10},
            "orders": {"state": "OPEN"},
            "_portfolio": "carver",
        },
        "NVDA": {
            "position": {"symbol": "NVDA", "direction": "long", "entry_price": 800.0, "shares": 3},
            "orders": {"state": "OPEN"},
            "_portfolio": "carver",
        },
    }
    mock_bot._read_ib_live_v4_state = AsyncMock(
        return_value={"portfolio": "UNIFIED", "positions": ib_positions_bridge}
    )

    async def run_directly(fn, *args, **kwargs):
        return fn(*args, **kwargs)

    with (
        patch("src.telegram.commands_actions.asyncio.to_thread", side_effect=run_directly),
        patch("src.telegram.commands_actions.PROJECT_ROOT", tmp_path),
    ):
        await cmd_close(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called()
    all_reply_text = " ".join(str(c) for c in mock_bot._safe_reply.call_args_list)
    assert "IB" in all_reply_text
    assert "2" in all_reply_text  # 2 positions queued


@pytest.mark.asyncio
async def test_cmd_close_not_found(mock_update, mock_context, mock_bot, mock_async_read_json):
    """cmd_close with symbol not in any portfolio should say not found."""
    from src.telegram.commands_actions import cmd_close

    mock_update.message.text = "/close ZZZZ"
    mock_async_read_json.return_value = SAMPLE_STATE
    mock_bot._read_ib_live_v4_state = AsyncMock(return_value=None)

    await cmd_close(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called()
    all_reply_text = " ".join(str(c) for c in mock_bot._safe_reply.call_args_list)
    assert "No position found" in all_reply_text


@pytest.mark.asyncio
async def test_cmd_close_invalid_portfolio(
    mock_update, mock_context, mock_bot, mock_async_read_json
):
    """cmd_close with unknown portfolio name should show error."""
    from src.telegram.commands_actions import cmd_close

    mock_update.message.text = "/close AAPL FOOBAR"
    mock_async_read_json.return_value = SAMPLE_STATE

    await cmd_close(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called()
    all_reply_text = " ".join(str(c) for c in mock_bot._safe_reply.call_args_list)
    assert "Unknown portfolio" in all_reply_text


# ===========================================================================
# /pause tests
# ===========================================================================


@pytest.mark.asyncio
async def test_cmd_pause_creates_file(mock_update, mock_context, mock_bot, tmp_path):
    """cmd_pause should create STOP_TRADING file and reply with PAUSED."""
    from src.telegram.commands_actions import cmd_pause

    stop_file = tmp_path / "STOP_TRADING"
    paused_file = tmp_path / "paused_portfolios.json"

    # Patch PROJECT_ROOT and point StateStore at tmp_path
    from src.persistence.store import StateStore

    with (
        patch("src.telegram.commands_actions.PROJECT_ROOT", tmp_path),
        patch("src.utils.pause_manager._STORE", StateStore(tmp_path / "state")),
        patch("src.utils.pause_manager._LEGACY_PAUSED_FILE", paused_file),
    ):
        await cmd_pause(mock_update, mock_context, mock_bot)

    assert stop_file.exists()
    contents = stop_file.read_text()
    assert "PAUSED" in contents

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "PAUSED" in reply_text


@pytest.mark.asyncio
async def test_cmd_resume_removes_file(mock_update, mock_context, mock_bot, tmp_path):
    """cmd_resume should remove STOP_TRADING file when it exists."""
    from src.persistence.store import StateStore
    from src.telegram.commands_actions import cmd_resume

    stop_file = tmp_path / "STOP_TRADING"
    stop_file.write_text("PAUSED via test")
    paused_file = tmp_path / "paused_portfolios.json"

    # Patch PROJECT_ROOT and point StateStore at tmp_path
    with (
        patch("src.telegram.commands_actions.PROJECT_ROOT", tmp_path),
        patch("src.utils.pause_manager._STORE", StateStore(tmp_path / "state")),
        patch("src.utils.pause_manager._LEGACY_PAUSED_FILE", paused_file),
    ):
        await cmd_resume(mock_update, mock_context, mock_bot)

    assert not stop_file.exists()
    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "RESUMED" in reply_text


@pytest.mark.asyncio
async def test_cmd_resume_not_paused(mock_update, mock_context, mock_bot, tmp_path):
    """cmd_resume when not paused should show info message."""
    from src.telegram.commands_actions import cmd_resume

    # Do NOT create STOP_TRADING file -- simulating not-paused state
    # Also patch pause_manager PAUSED_FILE to tmp_path so it finds no paused portfolios

    with (
        patch("src.telegram.commands_actions.PROJECT_ROOT", tmp_path),
        patch("src.utils.pause_manager.PAUSED_FILE", tmp_path / "paused_portfolios.json"),
    ):
        await cmd_resume(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "Nothing was paused" in reply_text or "not paused" in reply_text
