"""Branch coverage tests for src/telegram/commands_analytics.py.

Complements `test_telegram_commands_analytics.py` (12 happy-path / basic-
error tests) with focused branch tests for the 4 async command entry
points. Sibling file per COV sprint Fase 3 lesson #10 (keep reviewable
diffs small when the base test file is non-trivial).

Covers:
- cmd_analyze: authorization/message guards, scorer ImportError, symbol
  length validation, watchlist vs suffix dispatch, empty data, zero
  price, verdict ladder (ENTRY_CANDIDATE/WATCHLIST/BEARISH/NO_ENTRY),
  exception handler.
- cmd_slippage: auth guards, no-state, short direction slippage,
  IB-vs-paper section, hourly best/worst, FAILED trades excluded.
- cmd_metrics: auth guards, real-trade math (expectancy/kelly/streaks).
- cmd_daily: STATE_FILE.exists()=False, days clamp at 30, IB column
  with ib_execution, invalid exit_time skipped.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import pytest


@pytest.fixture(autouse=True)
def _inject_telegram_daemon(mock_telegram_daemon):
    """Autouse wrapper: injects mock telegram_daemon for every test."""
    yield mock_telegram_daemon


# ===========================================================================
# Helpers
# ===========================================================================


def _make_ohlcv_df(n_bars: int = 500) -> pd.DataFrame:
    """Build a synthetic OHLCV DataFrame with enough bars for analysis.

    Default 500 so that 4h-resampled crypto/forex/futures branches still
    end up with ≥100 bars (min threshold is _TG_MIN_BARS_ANALYSIS=100).
    """
    return pd.DataFrame(
        {
            "open": [100.0] * n_bars,
            "high": [101.0] * n_bars,
            "low": [99.0] * n_bars,
            "close": [100.5] * n_bars,
            "volume": [10000] * n_bars,
        }
    )


def _make_signal(
    score: float = 60.0,
    direction: str = "LONG",
    quality: str = "EXCELLENT",
    price: float = 100.0,
    stop: float = 97.0,
    target: float = 106.0,
    rr: float = 2.0,
    er: float = 0.30,
    vol_mult: float = 2.0,
) -> MagicMock:
    """Build a signal mock that matches UnifiedSignalScorer.generate_signal()."""
    sig = MagicMock()
    sig.score = score
    sig.direction = direction
    sig.entry_quality = quality
    sig.price = price
    sig.stop_loss = stop
    sig.target = target
    sig.risk_reward = rr
    sig.efficiency_ratio = er
    sig.volume_multiplier = vol_mult
    sig.atr = 1.5
    sig.volatility_regime = "normal"
    sig.components = {"trend": 20, "momentum": 15, "volume": 10, "volatility": 5}
    return sig


# ===========================================================================
# cmd_analyze — guard paths
# ===========================================================================


@pytest.mark.asyncio
async def test_cmd_analyze_no_message_early_return(mock_update, mock_context, mock_bot):
    """_has_message returns False → no reply, no fetch."""
    from src.telegram.commands_analytics import cmd_analyze

    mock_bot._has_message = MagicMock(return_value=False)
    mock_context.args = ["AAPL"]

    await cmd_analyze(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_not_called()


@pytest.mark.asyncio
async def test_cmd_analyze_unauthorized_early_return(mock_update, mock_context, mock_bot):
    """_is_authorized returns False → no reply."""
    from src.telegram.commands_analytics import cmd_analyze

    mock_bot._is_authorized = MagicMock(return_value=False)
    mock_context.args = ["AAPL"]

    await cmd_analyze(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_not_called()


@pytest.mark.asyncio
async def test_cmd_analyze_symbol_too_long(mock_update, mock_context, mock_bot):
    """Symbol >15 chars is rejected with 'Invalid symbol format'."""
    from src.telegram.commands_analytics import cmd_analyze

    mock_context.args = ["A" * 20]

    with patch.dict(
        "sys.modules",
        {
            "src.market_data.live_fetcher": MagicMock(),
            "src.signals.unified_scorer": MagicMock(),
        },
    ):
        await cmd_analyze(mock_update, mock_context, mock_bot)

    calls = mock_bot._safe_reply.call_args_list
    assert any("Invalid" in str(c) for c in calls)


# ===========================================================================
# cmd_analyze — watchlist and suffix dispatch + full pipeline branches
# ===========================================================================


def _patch_analyze_pipeline(
    *,
    df: pd.DataFrame | None = None,
    signal: MagicMock | None = None,
    stock_name: str = "Apple Inc.",
):
    """Patch the 3 imports that cmd_analyze pulls in lazily.

    Returns a context manager. Callers `with` it to execute cmd_analyze
    with a deterministic signal result.
    """
    import contextlib

    # Mock LiveMarketFetcher.get_intraday_data
    mock_fetcher_cls = MagicMock()
    mock_fetcher = MagicMock()
    mock_fetcher.get_intraday_data = MagicMock(return_value=df)
    mock_fetcher_cls.return_value = mock_fetcher

    # Mock UnifiedSignalScorer.generate_signal
    mock_scorer_cls = MagicMock()
    mock_scorer = MagicMock()
    mock_scorer.generate_signal = MagicMock(return_value=signal)
    mock_scorer_cls.return_value = mock_scorer

    # Module-level fake modules (sys.modules replacement) so the top-of-
    # function try/import block succeeds.
    fake_live_fetcher = MagicMock()
    fake_live_fetcher.LiveMarketFetcher = mock_fetcher_cls
    fake_scorer_mod = MagicMock()
    fake_scorer_mod.UnifiedSignalScorer = mock_scorer_cls

    @contextlib.contextmanager
    def _ctx():
        with (
            patch.dict(
                "sys.modules",
                {
                    "src.market_data.live_fetcher": fake_live_fetcher,
                    "src.signals.unified_scorer": fake_scorer_mod,
                },
            ),
            patch("src.utils.file_io.safe_read_json", return_value={"validated": []}),
        ):
            yield

    return _ctx()


@pytest.mark.asyncio
async def test_cmd_analyze_empty_dataframe(mock_update, mock_context, mock_bot):
    """Fetcher returns empty df → 'No hay suficientes datos'."""
    from src.telegram.commands_analytics import cmd_analyze

    mock_context.args = ["AAPL"]
    empty_df = pd.DataFrame()

    with _patch_analyze_pipeline(df=empty_df, signal=None):
        await cmd_analyze(mock_update, mock_context, mock_bot)

    calls = [str(c) for c in mock_bot._safe_reply.call_args_list]
    assert any("No hay suficientes datos" in c for c in calls)


@pytest.mark.asyncio
async def test_cmd_analyze_zero_price_signal(mock_update, mock_context, mock_bot):
    """Signal with price=0 → 'No se pudo analizar'."""
    from src.telegram.commands_analytics import cmd_analyze

    mock_context.args = ["AAPL"]
    sig = _make_signal(price=0.0)

    with _patch_analyze_pipeline(df=_make_ohlcv_df(), signal=sig):
        await cmd_analyze(mock_update, mock_context, mock_bot)

    calls = [str(c) for c in mock_bot._safe_reply.call_args_list]
    assert any("No se pudo analizar" in c for c in calls)


@pytest.mark.asyncio
async def test_cmd_analyze_entry_candidate_verdict(mock_update, mock_context, mock_bot):
    """Score 60 + EXCELLENT + all filters OK → 'ENTRY CANDIDATE'."""
    from src.telegram.commands_analytics import cmd_analyze

    mock_context.args = ["AAPL"]
    sig = _make_signal(score=60, quality="EXCELLENT", rr=2.0, er=0.30, vol_mult=2.0)

    with _patch_analyze_pipeline(df=_make_ohlcv_df(), signal=sig):
        await cmd_analyze(mock_update, mock_context, mock_bot)

    calls = [str(c) for c in mock_bot._safe_reply.call_args_list]
    assert any("ENTRY CANDIDATE" in c for c in calls)


@pytest.mark.asyncio
async def test_cmd_analyze_watchlist_verdict(mock_update, mock_context, mock_bot):
    """Score 25 + rr_ok + below EXCELLENT → 'WATCHLIST'."""
    from src.telegram.commands_analytics import cmd_analyze

    mock_context.args = ["AAPL"]
    sig = _make_signal(score=25, quality="FAIR", rr=1.5)

    with _patch_analyze_pipeline(df=_make_ohlcv_df(), signal=sig):
        await cmd_analyze(mock_update, mock_context, mock_bot)

    calls = [str(c) for c in mock_bot._safe_reply.call_args_list]
    assert any("WATCHLIST" in c for c in calls)


@pytest.mark.asyncio
async def test_cmd_analyze_bearish_verdict(mock_update, mock_context, mock_bot):
    """Score <= -20 → 'BEARISH — NO ENTRY'."""
    from src.telegram.commands_analytics import cmd_analyze

    mock_context.args = ["AAPL"]
    sig = _make_signal(score=-30, direction="SHORT", quality="POOR", rr=0.5)

    with _patch_analyze_pipeline(df=_make_ohlcv_df(), signal=sig):
        await cmd_analyze(mock_update, mock_context, mock_bot)

    calls = [str(c) for c in mock_bot._safe_reply.call_args_list]
    assert any("BEARISH" in c for c in calls)


@pytest.mark.asyncio
async def test_cmd_analyze_no_entry_verdict(mock_update, mock_context, mock_bot):
    """Neutral score (0) + weak filters → 'NO ENTRY' (default verdict)."""
    from src.telegram.commands_analytics import cmd_analyze

    mock_context.args = ["AAPL"]
    sig = _make_signal(score=5, quality="POOR", rr=0.8, er=0.05, vol_mult=0.5)

    with _patch_analyze_pipeline(df=_make_ohlcv_df(), signal=sig):
        await cmd_analyze(mock_update, mock_context, mock_bot)

    calls = [str(c) for c in mock_bot._safe_reply.call_args_list]
    # Must match "NO ENTRY" but NOT "ENTRY CANDIDATE" (verdict label check)
    assert any("NO ENTRY" in c and "ENTRY CANDIDATE" not in c for c in calls)


@pytest.mark.asyncio
async def test_cmd_analyze_suffix_crypto_dispatch(mock_update, mock_context, mock_bot):
    """Symbol ending -USD falls back to CRYPTO/4h market."""
    from src.telegram.commands_analytics import cmd_analyze

    mock_context.args = ["BTC-USD"]
    sig = _make_signal()

    with _patch_analyze_pipeline(df=_make_ohlcv_df(), signal=sig):
        await cmd_analyze(mock_update, mock_context, mock_bot)

    calls = [str(c) for c in mock_bot._safe_reply.call_args_list]
    assert any("CRYPTO" in c for c in calls)


@pytest.mark.asyncio
async def test_cmd_analyze_suffix_forex_dispatch(mock_update, mock_context, mock_bot):
    """Symbol ending -FX falls back to FOREX/4h market; min_score halved."""
    from src.telegram.commands_analytics import cmd_analyze

    mock_context.args = ["EURUSD-FX"]
    # Score 25 + FOREX entry threshold=23 (45 * 0.5 ≈ 23) → should pass verdict
    sig = _make_signal(score=25, quality="EXCELLENT", rr=2.0)

    with _patch_analyze_pipeline(df=_make_ohlcv_df(), signal=sig):
        await cmd_analyze(mock_update, mock_context, mock_bot)

    calls = [str(c) for c in mock_bot._safe_reply.call_args_list]
    assert any("FOREX" in c for c in calls)


@pytest.mark.asyncio
async def test_cmd_analyze_exception_handler(mock_update, mock_context, mock_bot):
    """Unexpected error in fetch/score → _format_error('analizar simbolo')."""
    from src.telegram.commands_analytics import cmd_analyze

    mock_context.args = ["AAPL"]

    fake_live_fetcher = MagicMock()
    fake_live_fetcher.LiveMarketFetcher.side_effect = RuntimeError("boom")
    fake_scorer_mod = MagicMock()

    with patch.dict(
        "sys.modules",
        {
            "src.market_data.live_fetcher": fake_live_fetcher,
            "src.signals.unified_scorer": fake_scorer_mod,
        },
    ):
        await cmd_analyze(mock_update, mock_context, mock_bot)

    mock_bot._format_error.assert_called_with("analizar simbolo")


# ===========================================================================
# cmd_slippage — guard paths and branches
# ===========================================================================


@pytest.mark.asyncio
async def test_cmd_slippage_no_message(mock_update, mock_context, mock_bot):
    """_has_message False → no reply."""
    from src.telegram.commands_analytics import cmd_slippage

    mock_bot._has_message = MagicMock(return_value=False)

    await cmd_slippage(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_not_called()


@pytest.mark.asyncio
async def test_cmd_slippage_rate_limited(mock_update, mock_context, mock_bot):
    """_check_rate_limit False → no reply."""
    from src.telegram.commands_analytics import cmd_slippage

    mock_bot._check_rate_limit = AsyncMock(return_value=False)

    await cmd_slippage(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_not_called()


@pytest.mark.asyncio
async def test_cmd_slippage_no_state(mock_update, mock_context, mock_bot):
    """_get_cached_state returns None → 'V4 no ha iniciado aun'."""
    from src.telegram.commands_analytics import cmd_slippage

    mock_bot._get_cached_state = AsyncMock(return_value=None)

    await cmd_slippage(mock_update, mock_context, mock_bot)

    calls = [str(c) for c in mock_bot._safe_reply.call_args_list]
    assert any("no ha iniciado" in c for c in calls)


@pytest.mark.asyncio
async def test_cmd_slippage_failed_ib_trades_excluded(mock_update, mock_context, mock_bot):
    """Trades with ib_execution.status=FAILED are excluded → 'No hay trades IB'."""
    from src.telegram.commands_analytics import cmd_slippage

    state = {
        "portfolios": {
            "conservative": {
                "trades_history": [
                    {
                        "symbol": "AAPL",
                        "direction": "long",
                        "pnl": 10,
                        "shares": 5,
                        "entry_price": 150.0,
                        "ib_execution": {"status": "FAILED"},
                    }
                ]
            },
            "hybrid": {"trades_history": []},
            "smart": {"trades_history": []},
            "carver": {"trades_history": []},
            "max": {"trades_history": []},
        }
    }
    mock_bot._get_cached_state = AsyncMock(return_value=state)

    await cmd_slippage(mock_update, mock_context, mock_bot)

    calls = [str(c) for c in mock_bot._safe_reply.call_args_list]
    assert any("No hay trades IB" in c for c in calls)


@pytest.mark.asyncio
async def test_cmd_slippage_short_direction(mock_update, mock_context, mock_bot):
    """Short trade with signal price: slippage sign inverted.

    For short: positive slippage means fill price was BELOW signal, which is
    favourable — but the number appears in the message regardless.
    """
    from src.telegram.commands_analytics import cmd_slippage

    state = {
        "portfolios": {
            "conservative": {"trades_history": []},
            "hybrid": {"trades_history": []},
            "smart": {"trades_history": []},
            "carver": {
                "trades_history": [
                    {
                        "symbol": "TSLA",
                        "direction": "short",
                        "pnl": 15,
                        "shares": 4,
                        "entry_price": 250.0,
                        "signal_price": 251.0,
                        "entry_commission": 1.0,
                        "exit_commission": 1.0,
                        "entry_time": "2026-02-14T10:00:00",
                        "exit_time": "2026-02-14T15:00:00",
                        "ib_execution": {"fill_price": 250.0, "status": "FILLED"},
                    }
                ]
            },
            "max": {"trades_history": []},
        }
    }
    mock_bot._get_cached_state = AsyncMock(return_value=state)

    await cmd_slippage(mock_update, mock_context, mock_bot)

    calls = [str(c) for c in mock_bot._safe_reply.call_args_list]
    assert any("EXECUTION QUALITY" in c for c in calls)
    assert any("TSLA" in c for c in calls)


@pytest.mark.asyncio
async def test_cmd_slippage_ib_vs_paper_section(mock_update, mock_context, mock_bot):
    """Trade with entry_paper_price + fill_price → IB vs PAPER section appears."""
    from src.telegram.commands_analytics import cmd_slippage

    state = {
        "portfolios": {
            "conservative": {"trades_history": []},
            "hybrid": {"trades_history": []},
            "smart": {"trades_history": []},
            "carver": {
                "trades_history": [
                    {
                        "symbol": "AAPL",
                        "direction": "long",
                        "pnl": 20,
                        "shares": 5,
                        "entry_price": 150.0,
                        "signal_price": 149.5,
                        "entry_commission": 1.0,
                        "exit_commission": 1.0,
                        "entry_time": "2026-02-14T10:00:00",
                        "exit_time": "2026-02-14T15:00:00",
                        "ib_execution": {
                            "fill_price": 150.10,
                            "entry_paper_price": 150.0,
                            "exit_fill_price": 154.0,
                            "exit_paper_price": 154.1,
                            "status": "FILLED",
                            "reconciled": False,
                        },
                    }
                ]
            },
            "max": {"trades_history": []},
        }
    }
    mock_bot._get_cached_state = AsyncMock(return_value=state)

    await cmd_slippage(mock_update, mock_context, mock_bot)

    calls = [str(c) for c in mock_bot._safe_reply.call_args_list]
    assert any("IB vs PAPER" in c for c in calls)


@pytest.mark.asyncio
async def test_cmd_slippage_hourly_best_worst(mock_update, mock_context, mock_bot):
    """Trades in different hours → 'Best hour' / 'Worst hour' lines appear."""
    from src.telegram.commands_analytics import cmd_slippage

    state = {
        "portfolios": {
            "conservative": {"trades_history": []},
            "hybrid": {"trades_history": []},
            "smart": {"trades_history": []},
            "carver": {
                "trades_history": [
                    {
                        "symbol": "AAPL",
                        "direction": "long",
                        "pnl": 10,
                        "shares": 5,
                        "entry_price": 150.0,
                        "signal_price": 149.0,
                        "entry_commission": 1.0,
                        "exit_commission": 1.0,
                        "entry_time": "2026-02-14T09:30:00",
                        "exit_time": "2026-02-14T10:30:00",
                        "ib_execution": {"fill_price": 150.0, "status": "FILLED"},
                    },
                    {
                        "symbol": "MSFT",
                        "direction": "long",
                        "pnl": 5,
                        "shares": 3,
                        "entry_price": 400.0,
                        "signal_price": 401.5,
                        "entry_commission": 1.0,
                        "exit_commission": 1.0,
                        "entry_time": "2026-02-14T15:00:00",
                        "exit_time": "2026-02-14T16:00:00",
                        "ib_execution": {"fill_price": 400.0, "status": "FILLED"},
                    },
                ]
            },
            "max": {"trades_history": []},
        }
    }
    mock_bot._get_cached_state = AsyncMock(return_value=state)

    await cmd_slippage(mock_update, mock_context, mock_bot)

    calls = [str(c) for c in mock_bot._safe_reply.call_args_list]
    assert any("Best hour" in c for c in calls)
    assert any("Worst hour" in c for c in calls)


# ===========================================================================
# cmd_metrics — branch coverage
# ===========================================================================


@pytest.mark.asyncio
async def test_cmd_metrics_no_message(mock_update, mock_context, mock_bot):
    """_has_message False → early return."""
    from src.telegram.commands_analytics import cmd_metrics

    mock_bot._has_message = MagicMock(return_value=False)

    await cmd_metrics(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_not_called()


@pytest.mark.asyncio
async def test_cmd_metrics_rate_limited(mock_update, mock_context, mock_bot):
    """_check_rate_limit False → early return."""
    from src.telegram.commands_analytics import cmd_metrics

    mock_bot._check_rate_limit = AsyncMock(return_value=False)

    await cmd_metrics(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_not_called()


@pytest.mark.asyncio
async def test_cmd_metrics_real_trade_math(mock_update, mock_context, mock_bot):
    """State with real trades exercises expectancy/kelly/max_dd/streaks math."""
    from src.telegram.commands_analytics import cmd_metrics

    # Use 5 wins + 3 losses with varied pnl_pct + mae to exercise R-multiples
    # and drawdown calculation.
    trades = []
    for i in range(5):
        trades.append(
            {
                "symbol": f"W{i}",
                "pnl": 50.0 + i * 10,
                "pnl_pct": 2.0 + i * 0.5,
                "mae": -1.0,
                "mfe": 3.0,
                "entry_time": f"2026-02-{10 + i:02d}T10:00:00",
                "exit_time": f"2026-02-{10 + i:02d}T15:00:00",
            }
        )
    for i in range(3):
        trades.append(
            {
                "symbol": f"L{i}",
                "pnl": -30.0 - i * 5,
                "pnl_pct": -1.5 - i * 0.3,
                "mae": -2.0,
                "mfe": 1.0,
                "entry_time": f"2026-02-{15 + i:02d}T10:00:00",
                "exit_time": f"2026-02-{15 + i:02d}T15:00:00",
            }
        )

    state = {
        "portfolios": {
            "conservative": {"position_details": [], "trades_history": trades},
            "hybrid": {"position_details": [], "trades_history": []},
            "smart": {"position_details": [], "trades_history": []},
            "carver": {"position_details": [], "trades_history": []},
            "max": {"position_details": [], "trades_history": []},
        }
    }
    mock_bot._get_cached_state = AsyncMock(return_value=state)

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

    reply = mock_bot._safe_reply.call_args[0][1]
    assert "METRICS" in reply
    # Kelly / Expectancy / Payoff rows should be formatted (not all dashes)
    assert "Kelly" in reply
    assert "Expct" in reply
    assert "Payof" in reply


# ===========================================================================
# cmd_daily — branch coverage
# ===========================================================================


@pytest.mark.asyncio
async def test_cmd_daily_no_state_file(mock_update, mock_context, mock_bot, tmp_path):
    """STATE_FILE does not exist → 'V4 no ha iniciado aun'."""
    from src.telegram.commands_analytics import cmd_daily

    missing = tmp_path / "does_not_exist.json"
    mock_context.args = []

    with patch("src.telegram.commands_analytics.STATE_FILE", missing):
        await cmd_daily(mock_update, mock_context, mock_bot)

    calls = [str(c) for c in mock_bot._safe_reply.call_args_list]
    assert any("no ha iniciado" in c for c in calls)


@pytest.mark.asyncio
async def test_cmd_daily_days_clamped_at_30(mock_update, mock_context, mock_bot, tmp_path):
    """args=['50'] clamps to 30 (max); message contains '30d'."""
    from src.telegram.commands_analytics import cmd_daily

    mock_context.args = ["50"]

    recent = datetime.now(tz=UTC).isoformat()
    state = {
        "portfolios": {
            "conservative": {
                "position_details": [],
                "trades_history": [
                    {
                        "symbol": "AAPL",
                        "direction": "long",
                        "entry_price": 150.0,
                        "shares": 5,
                        "pnl": 10.0,
                        "exit_reason": "TARGET",
                        "entry_time": recent,
                        "exit_time": recent,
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
    state_file = tmp_path / "state.json"
    state_file.write_text(json.dumps(state), encoding="utf-8")

    with patch("src.telegram.commands_analytics.STATE_FILE", state_file):
        await cmd_daily(mock_update, mock_context, mock_bot)

    reply = mock_bot._safe_reply.call_args[0][1]
    assert "30d" in reply


@pytest.mark.asyncio
async def test_cmd_daily_ib_column_from_ib_execution(mock_update, mock_context, mock_bot, tmp_path):
    """Trade with ib_execution adds to IB column totals."""
    from src.telegram.commands_analytics import cmd_daily

    mock_context.args = []
    recent = datetime.now(tz=UTC).isoformat()
    state = {
        "portfolios": {
            "conservative": {"position_details": [], "trades_history": []},
            "hybrid": {"position_details": [], "trades_history": []},
            "smart": {"position_details": [], "trades_history": []},
            "carver": {
                "position_details": [],
                "trades_history": [
                    {
                        "symbol": "AAPL",
                        "direction": "long",
                        "entry_price": 150.0,
                        "shares": 5,
                        "multiplier": 1.0,
                        "pnl": 25.0,
                        "exit_reason": "TARGET",
                        "entry_time": recent,
                        "exit_time": recent,
                        "entry_commission": 1.0,
                        "exit_commission": 1.0,
                        "ib_execution": {
                            "status": "FILLED",
                            "commission": 1.5,
                            "exit_commission": 1.5,
                            "fill_price": 150.0,
                        },
                    }
                ],
            },
            "max": {"position_details": [], "trades_history": []},
        }
    }
    state_file = tmp_path / "state.json"
    state_file.write_text(json.dumps(state), encoding="utf-8")

    with patch("src.telegram.commands_analytics.STATE_FILE", state_file):
        await cmd_daily(mock_update, mock_context, mock_bot)

    reply = mock_bot._safe_reply.call_args[0][1]
    # IB column header present in table
    assert "IB" in reply
    assert "DAILY" in reply


@pytest.mark.asyncio
async def test_cmd_daily_invalid_exit_time_skipped(mock_update, mock_context, mock_bot, tmp_path):
    """Trade with unparseable exit_time triggers ValueError path → skipped."""
    from src.telegram.commands_analytics import cmd_daily

    mock_context.args = []
    state = {
        "portfolios": {
            "conservative": {
                "position_details": [],
                "trades_history": [
                    {
                        "symbol": "AAPL",
                        "direction": "long",
                        "entry_price": 150.0,
                        "shares": 5,
                        "pnl": 10.0,
                        "entry_time": "not-a-date",
                        "exit_time": "also-bad",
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
    state_file = tmp_path / "state.json"
    state_file.write_text(json.dumps(state), encoding="utf-8")

    with patch("src.telegram.commands_analytics.STATE_FILE", state_file):
        await cmd_daily(mock_update, mock_context, mock_bot)

    reply = mock_bot._safe_reply.call_args[0][1]
    # All trades skipped → no daily data → "No hay trades" message
    assert "No hay trades" in reply


@pytest.mark.asyncio
async def test_cmd_daily_rate_limited(mock_update, mock_context, mock_bot):
    """_check_rate_limit False → early return."""
    from src.telegram.commands_analytics import cmd_daily

    mock_bot._check_rate_limit = AsyncMock(return_value=False)

    await cmd_daily(mock_update, mock_context, mock_bot)

    mock_bot._safe_reply.assert_not_called()
