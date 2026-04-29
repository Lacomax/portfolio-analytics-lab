"""
Tests for Telegram analytics command handlers: /metrics, /daily, /analyze, /slippage.

Tests the async command functions in src/telegram/commands_analytics.py using mocked
Telegram Update/Context objects and a mocked TradingTelegramBot instance.
"""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Shared fixtures (mock_update, mock_context, mock_bot from conftest.py)
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _inject_telegram_daemon(mock_telegram_daemon):
    """Autouse wrapper: injects mock telegram_daemon for every test in this file."""
    yield mock_telegram_daemon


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
                    "pnl_pct": 2.5,
                    "exit_reason": "TRAILING_STOP",
                    "entry_time": "2026-02-13T10:00:00",
                    "exit_time": "2026-02-13T14:00:00",
                    "entry_commission": 1.0,
                    "exit_commission": 1.0,
                    "mae": -1.5,
                    "mfe": 3.0,
                },
                {
                    "symbol": "GOOG",
                    "direction": "long",
                    "entry_price": 180.0,
                    "shares": 8,
                    "pnl": -20.0,
                    "pnl_pct": -1.4,
                    "exit_reason": "STOP_LOSS",
                    "entry_time": "2026-02-12T10:00:00",
                    "exit_time": "2026-02-12T16:00:00",
                    "entry_commission": 1.0,
                    "exit_commission": 1.0,
                    "mae": -3.0,
                    "mfe": 1.0,
                },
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
# /metrics tests
# ===========================================================================


@pytest.mark.asyncio
async def test_cmd_metrics_success(mock_update, mock_context, mock_bot):
    """cmd_metrics with valid state should generate metrics table."""
    from src.telegram.commands_analytics import cmd_metrics

    mock_bot._get_cached_state = AsyncMock(return_value=SAMPLE_STATE)

    # Mock alpha_decay to avoid needing real trade data
    mock_alpha = MagicMock()
    mock_alpha.sharpe_30d = 0.5
    mock_alpha.sharpe_6m = 0.4
    mock_alpha.win_rate_30d = 60.0
    mock_alpha.win_rate_6m = 55.0
    mock_alpha.profit_factor_30d = 1.5
    mock_alpha.profit_factor_6m = 1.3
    mock_alpha.is_degrading = False
    mock_alpha.alert_level = "none"

    with patch("src.analytics.alpha_decay.detect_alpha_decay", return_value=mock_alpha):
        await cmd_metrics(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "METRICS" in reply_text
    assert "CON" in reply_text
    assert "HYB" in reply_text


@pytest.mark.asyncio
async def test_cmd_metrics_no_state(mock_update, mock_context, mock_bot):
    """cmd_metrics with None state should tell user V4 has not started."""
    from src.telegram.commands_analytics import cmd_metrics

    mock_bot._get_cached_state = AsyncMock(return_value=None)

    await cmd_metrics(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "no ha iniciado" in reply_text


@pytest.mark.asyncio
async def test_cmd_metrics_without_ib_column(mock_update, mock_context, mock_bot):
    """cmd_metrics should show 5 columns (IB removed as separate column in v3.103.0)."""
    from src.telegram.commands_analytics import cmd_metrics

    mock_bot._get_cached_state = AsyncMock(return_value=SAMPLE_STATE)

    mock_alpha = MagicMock()
    mock_alpha.sharpe_30d = 0.5
    mock_alpha.sharpe_6m = 0.4
    mock_alpha.win_rate_30d = 60.0
    mock_alpha.win_rate_6m = 55.0
    mock_alpha.profit_factor_30d = 1.5
    mock_alpha.profit_factor_6m = 1.3
    mock_alpha.is_degrading = False
    mock_alpha.alert_level = "none"

    with patch("src.analytics.alpha_decay.detect_alpha_decay", return_value=mock_alpha):
        await cmd_metrics(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    # IB is no longer a separate column — data is embedded in paper portfolios
    assert "CON" in reply_text
    assert "CVR" in reply_text


@pytest.mark.asyncio
async def test_cmd_metrics_alpha_decay(mock_update, mock_context, mock_bot):
    """cmd_metrics with degrading alpha should show warning."""
    from src.telegram.commands_analytics import cmd_metrics

    mock_bot._get_cached_state = AsyncMock(return_value=SAMPLE_STATE)

    mock_alpha_degrading = MagicMock()
    mock_alpha_degrading.sharpe_30d = 0.1
    mock_alpha_degrading.sharpe_6m = 0.8
    mock_alpha_degrading.win_rate_30d = 40.0
    mock_alpha_degrading.win_rate_6m = 65.0
    mock_alpha_degrading.profit_factor_30d = 0.8
    mock_alpha_degrading.profit_factor_6m = 1.5
    mock_alpha_degrading.is_degrading = True
    mock_alpha_degrading.alert_level = "warning"

    mock_alpha_ok = MagicMock()
    mock_alpha_ok.sharpe_30d = 0.5
    mock_alpha_ok.sharpe_6m = 0.4
    mock_alpha_ok.win_rate_30d = 60.0
    mock_alpha_ok.win_rate_6m = 55.0
    mock_alpha_ok.profit_factor_30d = 1.5
    mock_alpha_ok.profit_factor_6m = 1.3
    mock_alpha_ok.is_degrading = False
    mock_alpha_ok.alert_level = "none"

    call_count = [0]

    def alpha_side_effect(trades):
        call_count[0] += 1
        # First portfolio (CON) is degrading, rest are OK
        if call_count[0] == 1:
            return mock_alpha_degrading
        return mock_alpha_ok

    with patch("src.analytics.alpha_decay.detect_alpha_decay", side_effect=alpha_side_effect):
        await cmd_metrics(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "Alpha Decay" in reply_text
    assert "CON" in reply_text


# ===========================================================================
# /metrics — AvgR clarity (fix #1: rename label + legend formula)
# ===========================================================================


@pytest.mark.asyncio
async def test_cmd_metrics_avgr_label_says_mae_based(mock_update, mock_context, mock_bot):
    """The AvgR row label must signal that the formula is MAE-based, not stop-based.

    The previous label ``AvgR`` was indistinguishable from a standard
    R-multiple ``(exit-entry)/(entry-stop)``. The actual formula is
    ``pnl_pct / max(mae_pct, 2.0)`` — risk denominator is MAE, not stop
    distance. Make that explicit in both the column label and the legend.
    """
    from src.telegram.commands_analytics import cmd_metrics

    mock_bot._get_cached_state = AsyncMock(return_value=SAMPLE_STATE)

    mock_alpha = MagicMock()
    mock_alpha.sharpe_30d = 0.5
    mock_alpha.sharpe_6m = 0.4
    mock_alpha.win_rate_30d = 60.0
    mock_alpha.win_rate_6m = 55.0
    mock_alpha.profit_factor_30d = 1.5
    mock_alpha.profit_factor_6m = 1.3
    mock_alpha.is_degrading = False
    mock_alpha.alert_level = "none"

    with patch("src.analytics.alpha_decay.detect_alpha_decay", return_value=mock_alpha):
        await cmd_metrics(mock_update, mock_context, mock_bot)

    reply_text = mock_bot._safe_reply.call_args[0][1]
    # Row label is now MAE-aware
    assert "R(MAE)" in reply_text
    # Legend explains the formula so users don't confuse it with stop-based R
    assert "R(MAE)=" in reply_text
    assert "MAE" in reply_text


# ===========================================================================
# /metrics — alpha decay messaging (fix #2: distinguish OK from INSUFFICIENT_DATA)
# ===========================================================================


@pytest.mark.asyncio
async def test_cmd_metrics_alpha_decay_all_insufficient(mock_update, mock_context, mock_bot):
    """When every portfolio reports INSUFFICIENT_DATA the verdict must say so.

    Previously ``is_degrading=False`` for INSUFFICIENT_DATA collapsed into the
    same ✅ verdict as a healthy strategy with full history — misleading. The
    new message names the cause (window <30d).
    """
    from src.telegram.commands_analytics import cmd_metrics

    mock_bot._get_cached_state = AsyncMock(return_value=SAMPLE_STATE)

    mock_alpha = MagicMock()
    mock_alpha.sharpe_30d = 0.0
    mock_alpha.sharpe_6m = 0.0
    mock_alpha.win_rate_30d = 0.0
    mock_alpha.win_rate_6m = 0.0
    mock_alpha.profit_factor_30d = 0.0
    mock_alpha.profit_factor_6m = 0.0
    mock_alpha.is_degrading = False
    mock_alpha.alert_level = "INSUFFICIENT_DATA"

    with patch("src.analytics.alpha_decay.detect_alpha_decay", return_value=mock_alpha):
        await cmd_metrics(mock_update, mock_context, mock_bot)

    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "n/a" in reply_text.lower() or "insufficient" in reply_text.lower()
    assert "window <30d" in reply_text or "<30d" in reply_text
    # Must NOT say "No alpha decay detected" alone — that was the misleading verdict.
    assert "No alpha decay detected\n" not in reply_text


@pytest.mark.asyncio
async def test_cmd_metrics_alpha_decay_mixed_insufficient(mock_update, mock_context, mock_bot):
    """When some portfolios are OK and some are INSUFFICIENT_DATA, show count."""
    from src.telegram.commands_analytics import cmd_metrics

    mock_bot._get_cached_state = AsyncMock(return_value=SAMPLE_STATE)

    mock_alpha_ok = MagicMock()
    mock_alpha_ok.sharpe_30d = 0.5
    mock_alpha_ok.sharpe_6m = 0.4
    mock_alpha_ok.win_rate_30d = 60.0
    mock_alpha_ok.win_rate_6m = 55.0
    mock_alpha_ok.profit_factor_30d = 1.5
    mock_alpha_ok.profit_factor_6m = 1.3
    mock_alpha_ok.is_degrading = False
    mock_alpha_ok.alert_level = "OK"

    mock_alpha_insuf = MagicMock()
    mock_alpha_insuf.sharpe_30d = 0.0
    mock_alpha_insuf.sharpe_6m = 0.0
    mock_alpha_insuf.win_rate_30d = 0.0
    mock_alpha_insuf.win_rate_6m = 0.0
    mock_alpha_insuf.profit_factor_30d = 0.0
    mock_alpha_insuf.profit_factor_6m = 0.0
    mock_alpha_insuf.is_degrading = False
    mock_alpha_insuf.alert_level = "INSUFFICIENT_DATA"

    call_count = [0]

    def alpha_side_effect(trades):
        call_count[0] += 1
        # First two portfolios OK, rest INSUFFICIENT_DATA
        if call_count[0] <= 2:
            return mock_alpha_ok
        return mock_alpha_insuf

    with patch("src.analytics.alpha_decay.detect_alpha_decay", side_effect=alpha_side_effect):
        await cmd_metrics(mock_update, mock_context, mock_bot)

    reply_text = mock_bot._safe_reply.call_args[0][1]
    # Mention how many were OK and how many had insufficient data
    assert "OK" in reply_text
    assert "insufficient" in reply_text.lower()


# ===========================================================================
# /daily tests
# ===========================================================================


@pytest.mark.asyncio
async def test_cmd_daily_default_7_days(mock_update, mock_context, mock_bot, tmp_path):
    """cmd_daily with no args should use 7 days default."""
    from src.telegram.commands_analytics import cmd_daily

    mock_context.args = []

    # Write a state file with recent trades
    state_file = tmp_path / "paper_trading_v4.json"
    state_file.write_text(json.dumps(SAMPLE_STATE), encoding="utf-8")

    with patch("src.telegram.commands_analytics.STATE_FILE", state_file):
        mock_bot._read_ib_live_v4_state = AsyncMock(return_value=None)
        await cmd_daily(mock_update, mock_context, mock_bot)

    # Might show "no trades in last 7 days" or actual data depending on dates
    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    # Either shows daily or "no trades"
    assert "DAILY" in reply_text or "No hay trades" in reply_text


@pytest.mark.asyncio
async def test_cmd_daily_custom_days(mock_update, mock_context, mock_bot, tmp_path):
    """cmd_daily with args=['14'] should use 14 days."""
    from src.telegram.commands_analytics import cmd_daily

    mock_context.args = ["14"]

    state_file = tmp_path / "paper_trading_v4.json"
    state_file.write_text(json.dumps(SAMPLE_STATE), encoding="utf-8")

    with patch("src.telegram.commands_analytics.STATE_FILE", state_file):
        mock_bot._read_ib_live_v4_state = AsyncMock(return_value=None)
        await cmd_daily(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "14d" in reply_text or "No hay trades" in reply_text


@pytest.mark.asyncio
async def test_cmd_daily_no_trades(mock_update, mock_context, mock_bot, tmp_path):
    """cmd_daily with no trades in period should show message."""
    from src.telegram.commands_analytics import cmd_daily

    empty_state = {
        "portfolios": {
            "conservative": {"position_details": [], "trades_history": []},
            "hybrid": {"position_details": [], "trades_history": []},
            "smart": {"position_details": [], "trades_history": []},
            "carver": {"position_details": [], "trades_history": []},
            "max": {"position_details": [], "trades_history": []},
        }
    }

    state_file = tmp_path / "paper_trading_v4.json"
    state_file.write_text(json.dumps(empty_state), encoding="utf-8")

    with patch("src.telegram.commands_analytics.STATE_FILE", state_file):
        mock_bot._read_ib_live_v4_state = AsyncMock(return_value=None)
        await cmd_daily(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "No hay trades" in reply_text


@pytest.mark.asyncio
async def test_cmd_daily_without_ib_column(mock_update, mock_context, mock_bot, tmp_path):
    """cmd_daily should show 5 columns (IB removed as separate column in v3.103.0)."""
    from datetime import datetime

    from src.telegram.commands_analytics import cmd_daily

    # Use a recent exit time so the trade falls within 7 days
    recent_time = datetime.now().isoformat()

    state_with_recent = {
        "portfolios": {
            "conservative": {
                "position_details": [],
                "trades_history": [
                    {
                        "symbol": "MSFT",
                        "direction": "long",
                        "entry_price": 400.0,
                        "shares": 5,
                        "pnl": 50.0,
                        "exit_reason": "TRAILING_STOP",
                        "entry_time": recent_time,
                        "exit_time": recent_time,
                        "entry_commission": 1.0,
                        "exit_commission": 1.0,
                    }
                ],
            },
            "hybrid": {"position_details": [], "trades_history": []},
            "smart": {"position_details": [], "trades_history": []},
            "carver": {"position_details": [], "trades_history": []},
            "max": {"position_details": [], "trades_history": []},
        }
    }

    state_file = tmp_path / "paper_trading_v4.json"
    state_file.write_text(json.dumps(state_with_recent), encoding="utf-8")

    with patch("src.telegram.commands_analytics.STATE_FILE", state_file):
        await cmd_daily(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "DAILY" in reply_text
    # IB no longer a separate column — data embedded in paper portfolios
    assert "CON" in reply_text


# ===========================================================================
# /analyze tests
# ===========================================================================


@pytest.mark.asyncio
async def test_cmd_analyze_no_symbol(mock_update, mock_context, mock_bot):
    """cmd_analyze with no symbol should show usage message."""
    from src.telegram.commands_analytics import cmd_analyze

    mock_context.args = []

    await cmd_analyze(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "Uso:" in reply_text or "SYMBOL" in reply_text


@pytest.mark.asyncio
async def test_cmd_analyze_invalid_symbol(mock_update, mock_context, mock_bot):
    """cmd_analyze with invalid symbol format should reject."""
    from src.telegram.commands_analytics import cmd_analyze

    mock_context.args = ["AAPL$$%"]

    # Need to mock the import that happens inside cmd_analyze
    with patch.dict(
        "sys.modules",
        {
            "src.market_data.live_fetcher": MagicMock(),
            "src.signals.unified_scorer": MagicMock(),
        },
    ):
        await cmd_analyze(mock_update, mock_context, mock_bot)

    # Should see at least 2 calls: first "Analizando..." then "Invalid" or error
    # Actually the validation happens before the "Analizando" message
    calls = mock_bot._safe_reply.call_args_list
    assert any("Invalid" in str(call) for call in calls)


# ===========================================================================
# /slippage tests
# ===========================================================================


@pytest.mark.asyncio
async def test_cmd_slippage_no_ib(mock_update, mock_context, mock_bot):
    """cmd_slippage with no IB trades in paper state should say no IB trades."""
    from src.telegram.commands_analytics import cmd_slippage

    # State exists but no trades have ib_execution
    state_no_ib = {
        "portfolios": {
            "conservative": {
                "equity": 10000,
                "cash": 10000,
                "position_details": [],
                "trades_history": [],
            },
            "hybrid": {
                "equity": 10000,
                "cash": 10000,
                "position_details": [],
                "trades_history": [],
            },
            "smart": {"equity": 10000, "cash": 10000, "position_details": [], "trades_history": []},
            "carver": {
                "equity": 10000,
                "cash": 10000,
                "position_details": [],
                "trades_history": [],
            },
            "max": {"equity": 10000, "cash": 10000, "position_details": [], "trades_history": []},
        }
    }
    mock_bot._get_cached_state = AsyncMock(return_value=state_no_ib)

    await cmd_slippage(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "No hay trades IB" in reply_text


@pytest.mark.asyncio
async def test_cmd_slippage_success(mock_update, mock_context, mock_bot):
    """cmd_slippage with IB trades in paper state should show execution quality report."""
    from src.telegram.commands_analytics import cmd_slippage

    # Paper state with IB-executed trades in carver portfolio
    state_with_ib = {
        "portfolios": {
            "conservative": {
                "equity": 10000,
                "cash": 10000,
                "position_details": [],
                "trades_history": [],
            },
            "hybrid": {
                "equity": 10000,
                "cash": 10000,
                "position_details": [],
                "trades_history": [],
            },
            "smart": {"equity": 10000, "cash": 10000, "position_details": [], "trades_history": []},
            "carver": {
                "equity": 10000,
                "cash": 9000,
                "position_details": [],
                "trades_history": [
                    {
                        "symbol": "AAPL",
                        "direction": "long",
                        "pnl": 10,
                        "shares": 5,
                        "entry_price": 150.0,
                        "signal_price": 149.5,
                        "entry_commission": 1.25,
                        "exit_commission": 1.25,
                        "entry_time": "2026-02-13T10:30:00",
                        "exit_time": "2026-02-13T14:00:00",
                        "ib_execution": {"fill_price": 150.0, "status": "FILLED"},
                    },
                    {
                        "symbol": "MSFT",
                        "direction": "long",
                        "pnl": -5,
                        "shares": 3,
                        "entry_price": 400.0,
                        "signal_price": 399.0,
                        "entry_commission": 1.50,
                        "exit_commission": 1.50,
                        "entry_time": "2026-02-13T11:00:00",
                        "exit_time": "2026-02-13T15:00:00",
                        "ib_execution": {"fill_price": 400.0, "status": "FILLED"},
                    },
                ],
            },
            "max": {"equity": 10000, "cash": 10000, "position_details": [], "trades_history": []},
        }
    }
    mock_bot._get_cached_state = AsyncMock(return_value=state_with_ib)

    await cmd_slippage(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_called_once()
    reply_text = mock_bot._safe_reply.call_args[0][1]
    assert "EXECUTION QUALITY" in reply_text
    assert "UNIFIED" in reply_text
    assert "2 trades" in reply_text
    assert "Slippage" in reply_text
    assert "Fees" in reply_text
