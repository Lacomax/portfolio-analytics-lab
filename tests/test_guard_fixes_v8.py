"""
Tests for Deep Audit v8 Phase 4 guard fixes.

Covers:
  - NaN price not cached in PriceFetcher
  - get_direction(score=0) returns valid direction
  - EOD fail-close in IB exit executor
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest

from src.core.entry_filters import get_direction
from src.core.types import Position, Trade
from src.ib_live.exit_executor import update_position
from src.ib_live.trader_state import TraderState
from src.ibkr.position_bridge import IBOrderState, IBPositionBridge

# =============================================================================
# Test: NaN price not cached in PriceFetcher
# =============================================================================


class TestNaNPriceNotCached:
    """Verify that NaN prices from Yahoo are not cached."""

    def test_nan_price_returns_none_and_not_cached(self):
        """PriceFetcher.get_price() should return None and skip cache for NaN."""
        from src.utils.price_fetcher import PriceFetcher

        fetcher = PriceFetcher(cache_ttl_seconds=60)

        # Mock yfinance to return NaN price
        mock_hist = MagicMock()
        mock_hist.empty = False
        mock_hist.index = [MagicMock()]
        mock_hist.index[-1].date.return_value = datetime.now(tz=UTC).date()
        mock_hist.__getitem__ = lambda self, key: MagicMock(
            iloc=MagicMock(__getitem__=lambda s, i: float("nan"))
        )

        with (
            patch("src.utils.price_fetcher.YF_AVAILABLE", True),
            patch("src.utils.price_fetcher.yf") as mock_yf,
        ):
            mock_ticker = MagicMock()
            mock_ticker.history.return_value = mock_hist
            mock_yf.Ticker.return_value = mock_ticker

            result = fetcher.get_price("TEST")

        assert result is None
        assert "TEST" not in fetcher._cache

    def test_valid_price_is_cached(self):
        """Verify that valid (non-NaN) prices ARE cached."""
        from src.utils.price_fetcher import PriceFetcher

        fetcher = PriceFetcher(cache_ttl_seconds=60)

        mock_hist = MagicMock()
        mock_hist.empty = False
        mock_hist.index = [MagicMock()]
        mock_hist.index[-1].date.return_value = datetime.now(tz=UTC).date()
        mock_hist.__getitem__ = lambda self, key: MagicMock(
            iloc=MagicMock(__getitem__=lambda s, i: 150.0)
        )

        with (
            patch("src.utils.price_fetcher.YF_AVAILABLE", True),
            patch("src.utils.price_fetcher.yf") as mock_yf,
        ):
            mock_ticker = MagicMock()
            mock_ticker.history.return_value = mock_hist
            mock_yf.Ticker.return_value = mock_ticker

            result = fetcher.get_price("TEST")

        assert result == 150.0
        assert "TEST" in fetcher._cache


# =============================================================================
# Test: get_direction(score=0) returns valid direction
# =============================================================================


class TestGetDirectionScoreZero:
    """Verify get_direction handles score=0 safely."""

    def test_score_zero_returns_long(self):
        """score=0 should return 'long' (safe default, neutral guard blocks upstream)."""
        result = get_direction({"score": 0})
        assert result == "long"

    def test_score_zero_not_none(self):
        """score=0 must never return None."""
        result = get_direction({"score": 0})
        assert result is not None
        assert result in ("long", "short")

    def test_score_positive_long(self):
        assert get_direction({"score": 50}) == "long"

    def test_score_negative_short(self):
        assert get_direction({"score": -50}) == "short"


# =============================================================================
# Test: EOD fail-close in IB exit executor
# =============================================================================


def _make_bridge(symbol: str = "AAPL") -> IBPositionBridge:
    pos = Position(
        symbol=symbol,
        direction="long",
        entry_price=150.0,
        shares=10,
        stop_loss=145.0,
        target=160.0,
        current_price=155.0,
        highest_price=155.0,
    )
    orders = IBOrderState(state="OPEN")
    return IBPositionBridge(position=pos, orders=orders)


def _make_config() -> MagicMock:
    """Minimal TradingConfig mock."""
    cfg = MagicMock()
    cfg.risk.min_risk_reward = 1.2
    cfg.positions.max_total = 10
    cfg.commissions = MagicMock()
    cfg.leveraged_etfs = frozenset()
    cfg.met_futures.roll_days_before_expiry = 5
    return cfg


class TestEodFailClose:
    """Verify EOD check fail-close behavior: exception triggers exit."""

    @pytest.mark.ib
    def test_eod_exception_triggers_exit(self):
        """When calendar.should_close_for_eod raises, position should be force-closed."""
        bridge = _make_bridge("AAPL")
        positions = {"AAPL": bridge}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        state = TraderState(cash=10000.0, equity=10000.0, peak_equity=10000.0)

        # Calendar that raises on should_close_for_eod
        calendar = MagicMock()
        calendar.should_close_for_eod.side_effect = RuntimeError("calendar crash")

        # App config that does NOT enable overnight hold (so we hit the EOD path)
        app_cfg = MagicMock()
        app_cfg._raw = {}
        app_cfg.market_hours.eod_close_minutes = 15

        config = _make_config()

        with (
            patch("src.ib_live.exit_executor.execute_full_exit", return_value=True) as mock_exit,
            patch("src.ib_live.exit_executor._check_overnight_hold", return_value=False),
        ):
            update_position(
                bridge=bridge,
                positions=positions,
                config=config,
                portfolio_name="CONSERVATIVE",
                trades=trades,
                recently_closed=recently_closed,
                state=state,
                current_vix=20.0,
                calendar=calendar,
                app_cfg=app_cfg,
                get_current_price=lambda s: 155.0,
                dry_run=True,
            )

        # Verify execute_full_exit was called (fail-close)
        mock_exit.assert_called_once()
        # All args are keyword-only after bridge
        call_kwargs = mock_exit.call_args.kwargs
        assert "EOD_FAILCLOSE" in call_kwargs["exit_reason"]
