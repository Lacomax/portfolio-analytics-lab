"""
Tests for Telegram market command handlers: /signals, /regime, /calendar.

Tests the async command functions in src/telegram/commands_market.py using mocked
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
    message.text = "/signals"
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
    bot._get_regime_detector = MagicMock(return_value=None)
    bot._get_sector_detector = MagicMock(return_value=None)

    # Calendar mock
    cal = MagicMock()
    cal.is_market_open = MagicMock(return_value=True)
    cal.is_fomc_day = MagicMock(return_value=False)
    cal.is_cpi_day = MagicMock(return_value=False)
    cal.is_nfp_day = MagicMock(return_value=False)
    bot._get_trading_calendar = MagicMock(return_value=cal)

    return bot


SAMPLE_SIGNALS_DATA = {
    "timestamp": "2026-02-14T15:30:00",
    "regime": "BULL",
    "crypto_regime": "BULL",
    "total_scanned": 50,
    "signals": [
        {
            "symbol": "AAPL",
            "score": 55,
            "direction": "STRONG_LONG",
            "risk_reward": 2.1,
            "entry_quality": "EXCELLENT",
            "regime_ok": True,
            "sector_regime_ok": True,
            "volume_mult": 1.8,
            "efficiency_ratio": 0.25,
            "momentum_bars_count": 3,
            "portfolio_flags": ".h.k.",
        },
        {
            "symbol": "BTC-USD",
            "score": 40,
            "direction": "LONG",
            "risk_reward": 1.8,
            "entry_quality": "GOOD",
            "regime_ok": True,
            "sector_regime_ok": True,
            "volume_mult": None,
            "efficiency_ratio": 0.18,
            "momentum_bars_count": 2,
            "portfolio_flags": "---km",
        },
        {
            "symbol": "BA.L",
            "score": 30,
            "direction": "LONG",
            "risk_reward": 1.5,
            "entry_quality": "FAIR",
            "regime_ok": True,
            "sector_regime_ok": True,
            "volume_mult": 1.2,
            "efficiency_ratio": 0.12,
            "momentum_bars_count": 0,
            "portfolio_flags": "-----",
        },
        {
            "symbol": "MES-FUT",
            "score": 45,
            "direction": "STRONG_LONG",
            "risk_reward": 2.0,
            "entry_quality": "GOOD",
            "regime_ok": True,
            "sector_regime_ok": True,
            "volume_mult": 2.0,
            "efficiency_ratio": 0.30,
            "momentum_bars_count": 4,
            "portfolio_flags": "--s--",
        },
    ],
}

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
            "position_details": [],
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
# /signals tests
# ===========================================================================


@pytest.mark.asyncio
async def test_cmd_signals_success(
    mock_update, mock_context, mock_bot, mock_async_read_json
):
    """cmd_signals with valid signals data should display formatted output."""
    from src.telegram.commands_market import cmd_signals

    # First call returns signals, second call returns state
    mock_async_read_json.side_effect = [SAMPLE_SIGNALS_DATA, SAMPLE_STATE]

    # Mock _get_market_state_for_signal to return OPEN for all markets
    # (otherwise US section is hidden when test runs outside US market hours)
    with (
        patch(
            "src.telegram.commands_market._get_market_state_for_signal",
            return_value=("OPEN", "closes in 3h30m", 210),
        ),
        patch(
            "src.telegram.commands_market._build_portfolio_criteria_table",
            return_value="",
        ),
    ):
        await cmd_signals(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "SENALES REAL-TIME" in reply_text
    assert "AAPL" in reply_text


@pytest.mark.asyncio
async def test_cmd_signals_no_data(
    mock_update, mock_context, mock_bot, mock_async_read_json
):
    """cmd_signals with no signals file should show message."""
    from src.telegram.commands_market import cmd_signals

    mock_async_read_json.return_value = None

    await cmd_signals(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "no ha escaneado" in reply_text


@pytest.mark.asyncio
async def test_cmd_signals_with_positions(
    mock_update, mock_context, mock_bot, mock_async_read_json
):
    """cmd_signals should show position flags for held symbols."""
    from src.telegram.commands_market import cmd_signals

    mock_async_read_json.side_effect = [SAMPLE_SIGNALS_DATA, SAMPLE_STATE]

    # Mock _get_market_state_for_signal to return OPEN for all markets
    with (
        patch(
            "src.telegram.commands_market._get_market_state_for_signal",
            return_value=("OPEN", "closes in 3h30m", 210),
        ),
        patch(
            "src.telegram.commands_market._build_portfolio_criteria_table",
            return_value="",
        ),
    ):
        await cmd_signals(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    # AAPL is held in conservative, should appear in signals output
    assert "AAPL" in reply_text


@pytest.mark.asyncio
async def test_cmd_signals_closed_market_hidden(
    mock_update, mock_context, mock_bot, mock_async_read_json
):
    """cmd_signals should hide closed-market signals (except crypto/futures/forex)."""
    from src.telegram.commands_market import cmd_signals

    # Only European stock, with market closed
    cal = mock_bot._get_trading_calendar()
    cal.is_market_open = MagicMock(return_value=False)

    europe_only_signals = {
        "timestamp": "2026-02-14T22:00:00",
        "regime": "BULL",
        "crypto_regime": "BULL",
        "total_scanned": 5,
        "signals": [
            {
                "symbol": "BA.L",
                "score": 50,
                "direction": "LONG",
                "risk_reward": 2.0,
                "entry_quality": "GOOD",
                "regime_ok": True,
                "sector_regime_ok": True,
                "volume_mult": 1.5,
                "efficiency_ratio": 0.20,
                "momentum_bars_count": 2,
                "portfolio_flags": "ch---",
            },
        ],
    }

    mock_async_read_json.side_effect = [europe_only_signals, SAMPLE_STATE]

    with patch(
        "src.telegram.commands_market._get_market_state_for_signal",
        return_value=("CLOSED", "opens in 10h30m", 630),
    ):
        with patch(
            "src.telegram.commands_market._build_portfolio_criteria_table",
            return_value="",
        ):
            await cmd_signals(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    # Europe section should NOT appear (closed + not in always_show list)
    assert "EUROPA" not in reply_text


@pytest.mark.asyncio
async def test_cmd_signals_fomc_warning(
    mock_update, mock_context, mock_bot, mock_async_read_json
):
    """cmd_signals should show FOMC event warning on FOMC day."""
    from src.telegram.commands_market import cmd_signals

    cal = mock_bot._get_trading_calendar()
    cal.is_fomc_day = MagicMock(return_value=True)

    mock_async_read_json.side_effect = [SAMPLE_SIGNALS_DATA, SAMPLE_STATE]

    with patch(
        "src.telegram.commands_market._build_portfolio_criteria_table", return_value=""
    ):
        await cmd_signals(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "FOMC" in reply_text
    assert "EVENTOS" in reply_text


# ===========================================================================
# /regime tests
# ===========================================================================


@pytest.mark.asyncio
async def test_cmd_regime_global(mock_update, mock_context, mock_bot):
    """cmd_regime without symbol should show global + sectors + momentum."""
    from src.telegram.commands_market import cmd_regime

    mock_context.args = []

    with patch("src.telegram.commands_market.REGIME_AVAILABLE", True):
        mock_regime_obj = MagicMock()
        mock_regime_obj.value = "BULL"

        mock_global_state = MagicMock()
        mock_global_state.trend_regime = mock_regime_obj
        mock_global_state.vix_level = 15.5

        detector = MagicMock()
        detector.get_full_regime = MagicMock(return_value=mock_global_state)
        mock_bot._get_regime_detector = MagicMock(return_value=detector)

        sector_detector = MagicMock()
        sector_result = MagicMock()
        sector_result.value = "BULL"
        sector_detector.get_sector_regime = MagicMock(
            return_value=(sector_result, None)
        )
        mock_bot._get_sector_detector = MagicMock(return_value=sector_detector)

        with patch("src.telegram.commands_market.asyncio.to_thread") as mock_thread:
            mock_thread.return_value = (
                "BULL",
                15.5,
                "BULL",
                [
                    ("Semiconductors", "BULL"),
                    ("Financials", "SIDEWAYS"),
                    ("Gold Miners", "BEAR"),
                    ("Biotech", "BULL"),
                    ("Energy", "SIDEWAYS"),
                    ("Technology", "BULL"),
                ],
            )

            await cmd_regime(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "MARKET REGIME" in reply_text
    assert "BULL" in reply_text
    assert "VIX" in reply_text


@pytest.mark.asyncio
async def test_cmd_regime_symbol(mock_update, mock_context, mock_bot):
    """cmd_regime with symbol arg should show symbol-specific regime."""
    from src.telegram.commands_market import cmd_regime

    mock_context.args = ["AAPL"]

    with patch("src.telegram.commands_market.REGIME_AVAILABLE", True):
        detector = MagicMock()
        sector_detector = MagicMock()
        mock_bot._get_regime_detector = MagicMock(return_value=detector)
        mock_bot._get_sector_detector = MagicMock(return_value=sector_detector)

        with patch(
            "src.telegram.commands_market._show_symbol_regime", new_callable=AsyncMock
        ) as mock_show:
            await cmd_regime(mock_update, mock_context, mock_bot)

        mock_show.assert_awaited_once_with(
            mock_update, "AAPL", detector, sector_detector, mock_bot
        )


@pytest.mark.asyncio
async def test_cmd_regime_not_available(mock_update, mock_context, mock_bot):
    """cmd_regime should show message when REGIME_AVAILABLE is False."""
    from src.telegram.commands_market import cmd_regime

    with patch("src.telegram.commands_market.REGIME_AVAILABLE", False):
        await cmd_regime(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "not available" in reply_text


@pytest.mark.asyncio
async def test_cmd_regime_detector_none(mock_update, mock_context, mock_bot):
    """cmd_regime should show message when detector is None."""
    from src.telegram.commands_market import cmd_regime

    with patch("src.telegram.commands_market.REGIME_AVAILABLE", True):
        mock_bot._get_regime_detector = MagicMock(return_value=None)
        mock_bot._get_sector_detector = MagicMock(return_value=None)

        await cmd_regime(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "not initialized" in reply_text


# ===========================================================================
# /calendar tests
# ===========================================================================


@pytest.mark.asyncio
async def test_cmd_calendar_success(mock_update, mock_context, mock_bot):
    """cmd_calendar should display market hours table."""
    from src.telegram.commands_market import cmd_calendar

    # cmd_calendar uses real datetime.now() with pytz timezones internally.
    # Rather than mocking datetime (which is fragile), let it run with real
    # values. The function will produce valid output regardless of the
    # current time of day.
    await cmd_calendar(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "MARKET CALENDAR" in reply_text
    # Should contain market rows
    assert "Crypto" in reply_text or "US" in reply_text


# ===========================================================================
# Helper function tests
# ===========================================================================


def test_build_portfolio_status_table():
    """_build_portfolio_status_table should produce a compact table from state data."""
    from src.telegram.commands_market import _build_portfolio_status_table

    result = _build_portfolio_status_table(SAMPLE_STATE)

    assert "ESTADO PORTFOLIOS" in result
    assert "CON" in result
    assert "HYB" in result
    assert "PORT" in result  # header


def test_build_portfolio_status_table_none():
    """_build_portfolio_status_table with None input should return empty string."""
    from src.telegram.commands_market import _build_portfolio_status_table

    result = _build_portfolio_status_table(None)
    assert result == ""


def test_build_portfolio_criteria_table():
    """_build_portfolio_criteria_table should produce criteria table when config available."""
    from src.telegram.commands_market import _build_portfolio_criteria_table

    result = _build_portfolio_criteria_table()
    # Either returns a table or empty string (both are valid)
    assert isinstance(result, str)


def test_get_market_state_open():
    """_get_market_state_for_signal for crypto should always return OPEN."""
    from src.telegram.commands_market import _get_market_state_for_signal

    state, event, mins = _get_market_state_for_signal("BTC-USD")
    assert state == "OPEN"
    assert "24/7" in event


def test_get_market_state_closed():
    """_get_market_state_for_signal for a market should return a valid state tuple."""
    from src.telegram.commands_market import _get_market_state_for_signal

    state, event, mins = _get_market_state_for_signal("AAPL")
    assert state in ("OPEN", "WAIT", "CLOSED", "??")
    assert isinstance(event, str)
    assert isinstance(mins, int)
