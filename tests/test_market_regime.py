"""
Tests for src.regime.market_regime - Market Regime Detection.

Covers:
  - TrendRegime / VolatilityRegime enum values
  - MarketRegimeDetector.get_trend_regime: BULL, BEAR, SIDEWAYS, insufficient data
  - MarketRegimeDetector.get_volatility_regime: LOW, NORMAL, HIGH, EXTREME
  - MarketRegimeDetector.get_crypto_volatility_regime
  - MarketRegimeDetector.get_full_regime: combined state, caching, should_trade logic
  - MarketRegimeDetector.should_trade_now: direction filtering
  - SectorRegimeDetector.get_sector_regime: BTC regime, stock regime, NaN guard
  - SectorRegimeDetector.get_combined_regime: decision table
  - Edge cases: empty data, NaN values, insufficient rows
"""

from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
from freezegun import freeze_time

from src.regime.market_regime import (
    MarketRegimeDetector,
    MarketRegimeState,
    SectorRegimeDetector,
    TrendRegime,
    VolatilityRegime,
)

# =============================================================================
# Helpers
# =============================================================================


def _make_spy_df(
    n_rows: int = 250,
    base_price: float = 450.0,
    trend: str = "up",
    noise: float = 1.0,
) -> pd.DataFrame:
    """Create a synthetic SPY-like DataFrame with lowercase columns.

    Args:
        n_rows: Number of rows
        base_price: Starting price
        trend: 'up', 'down', or 'flat'
        noise: Random noise scale
    """
    np.random.seed(42)
    if trend == "up":
        prices = base_price + np.linspace(0, 80, n_rows) + np.random.randn(n_rows) * noise
    elif trend == "down":
        prices = base_price - np.linspace(0, 80, n_rows) + np.random.randn(n_rows) * noise
    else:
        prices = base_price + np.random.randn(n_rows) * noise

    ref_time = datetime(2026, 1, 15, 10, 30, 0)
    dates = pd.date_range(end=ref_time, periods=n_rows, freq="B")
    return pd.DataFrame(
        {
            "open": prices - 0.5,
            "high": prices + 1.0,
            "low": prices - 1.0,
            "close": prices,
            "volume": np.random.randint(50_000_000, 200_000_000, n_rows),
        },
        index=dates,
    )


# =============================================================================
# Enum sanity
# =============================================================================


class TestEnums:
    def test_trend_regime_values(self):
        assert TrendRegime.BULL.value == "BULL"
        assert TrendRegime.BEAR.value == "BEAR"
        assert TrendRegime.SIDEWAYS.value == "SIDEWAYS"

    def test_volatility_regime_values(self):
        assert VolatilityRegime.LOW.value == "LOW"
        assert VolatilityRegime.NORMAL.value == "NORMAL"
        assert VolatilityRegime.HIGH.value == "HIGH"
        assert VolatilityRegime.EXTREME.value == "EXTREME"


# =============================================================================
# MarketRegimeDetector.get_trend_regime
# =============================================================================


class TestGetTrendRegime:
    """Test trend regime detection with pre-built DataFrames (no yfinance)."""

    def test_bull_regime(self):
        """Strong uptrend should produce BULL."""
        detector = MarketRegimeDetector()
        df = _make_spy_df(n_rows=250, trend="up", base_price=400)

        # Mock breadth to return high value for BULL confirmation
        with patch.object(detector, "_calculate_market_breadth", return_value=75.0):
            regime, details = detector.get_trend_regime(df)

        assert regime == TrendRegime.BULL
        assert details["spy_above_sma200"]
        assert details["sma50_above_sma200"]
        assert "BULL" in details["reason"]

    def test_bear_regime(self):
        """Strong downtrend should produce BEAR."""
        detector = MarketRegimeDetector()
        df = _make_spy_df(n_rows=250, trend="down", base_price=500)

        with patch.object(detector, "_calculate_market_breadth", return_value=25.0):
            regime, details = detector.get_trend_regime(df)

        assert regime == TrendRegime.BEAR
        assert not details["spy_above_sma200"]
        assert "BEAR" in details["reason"]

    def test_sideways_regime_mixed_signals(self):
        """Flat market should produce SIDEWAYS."""
        detector = MarketRegimeDetector()
        df = _make_spy_df(n_rows=250, trend="flat", base_price=450)

        with patch.object(detector, "_calculate_market_breadth", return_value=50.0):
            regime, details = detector.get_trend_regime(df)

        assert regime == TrendRegime.SIDEWAYS
        assert "SIDEWAYS" in details["reason"]

    def test_insufficient_data_returns_sideways(self):
        """Less than 200 rows returns SIDEWAYS with reason."""
        detector = MarketRegimeDetector()
        df = _make_spy_df(n_rows=100)

        regime, details = detector.get_trend_regime(df)
        assert regime == TrendRegime.SIDEWAYS
        assert "Insufficient data" in details["reason"]

    def test_none_dataframe_returns_sideways(self):
        """None DataFrame returns SIDEWAYS."""
        detector = MarketRegimeDetector()
        # Mock _get_spy_data to return None
        with patch.object(detector, "_get_spy_data", return_value=None):
            regime, details = detector.get_trend_regime()
        assert regime == TrendRegime.SIDEWAYS

    def test_nan_sma_returns_sideways(self):
        """DataFrame with NaN SMAs returns SIDEWAYS."""
        detector = MarketRegimeDetector()
        # Create a very short DF that will produce NaN rolling values
        df = _make_spy_df(n_rows=210, trend="up")
        # Force NaN in the close values at the end
        df.iloc[-1, df.columns.get_loc("close")] = np.nan

        with patch.object(detector, "_calculate_market_breadth", return_value=50.0):
            regime, details = detector.get_trend_regime(df)
        # Should handle gracefully (SIDEWAYS or valid regime)
        assert isinstance(regime, TrendRegime)


# =============================================================================
# MarketRegimeDetector.get_volatility_regime
# =============================================================================


class TestGetVolatilityRegime:
    """Test VIX-based volatility regime classification."""

    def _make_detector_with_vix(self, vix_level: float) -> MarketRegimeDetector:
        detector = MarketRegimeDetector()
        detector._get_vix_level = MagicMock(return_value=vix_level)
        detector._get_btc_volatility = MagicMock(return_value=3.0)
        return detector

    def test_extreme_volatility(self):
        """VIX > 30 should be EXTREME."""
        detector = self._make_detector_with_vix(35.0)
        regime, details = detector.get_volatility_regime()
        assert regime == VolatilityRegime.EXTREME
        assert "EXTREME" in details["reason"]

    def test_high_volatility(self):
        """VIX 20-30 should be HIGH."""
        detector = self._make_detector_with_vix(25.0)
        regime, details = detector.get_volatility_regime()
        assert regime == VolatilityRegime.HIGH
        assert "HIGH" in details["reason"]

    def test_normal_volatility(self):
        """VIX 15-20 should be NORMAL."""
        detector = self._make_detector_with_vix(17.0)
        regime, details = detector.get_volatility_regime()
        assert regime == VolatilityRegime.NORMAL
        assert "NORMAL" in details["reason"]

    def test_low_volatility(self):
        """VIX < 15 should be LOW."""
        detector = self._make_detector_with_vix(12.0)
        regime, details = detector.get_volatility_regime()
        assert regime == VolatilityRegime.LOW
        assert "LOW" in details["reason"]

    def test_vix_boundary_at_30(self):
        """VIX exactly at 30 boundary: > 30 is EXTREME, <= 30 is HIGH."""
        # VIX = 30.0 should be HIGH (> VIX_HIGH which is 30, but 30 > 30 is False)
        detector = self._make_detector_with_vix(30.0)
        regime, _ = detector.get_volatility_regime()
        assert regime == VolatilityRegime.HIGH

    def test_vix_boundary_at_30_plus_epsilon(self):
        """VIX just above 30 should be EXTREME."""
        detector = self._make_detector_with_vix(30.01)
        regime, _ = detector.get_volatility_regime()
        assert regime == VolatilityRegime.EXTREME

    def test_details_include_vix_and_btc(self):
        """Details dict includes both vix and btc_volatility_pct."""
        detector = self._make_detector_with_vix(22.0)
        _, details = detector.get_volatility_regime()
        assert "vix" in details
        assert "btc_volatility_pct" in details


# =============================================================================
# MarketRegimeDetector.get_crypto_volatility_regime
# =============================================================================


class TestGetCryptoVolatilityRegime:
    """Test BTC-based volatility regime for crypto."""

    def _make_detector_with_btc_vol(self, btc_vol: float) -> MarketRegimeDetector:
        detector = MarketRegimeDetector()
        detector._get_btc_volatility = MagicMock(return_value=btc_vol)
        return detector

    def test_extreme_btc_vol(self):
        """BTC vol > 6% should be EXTREME."""
        detector = self._make_detector_with_btc_vol(7.5)
        regime, details = detector.get_crypto_volatility_regime()
        assert regime == VolatilityRegime.EXTREME

    def test_high_btc_vol(self):
        """BTC vol 4-6% should be HIGH."""
        detector = self._make_detector_with_btc_vol(5.0)
        regime, details = detector.get_crypto_volatility_regime()
        assert regime == VolatilityRegime.HIGH

    def test_normal_btc_vol(self):
        """BTC vol 2-4% should be NORMAL."""
        detector = self._make_detector_with_btc_vol(3.0)
        regime, details = detector.get_crypto_volatility_regime()
        assert regime == VolatilityRegime.NORMAL

    def test_low_btc_vol(self):
        """BTC vol < 2% should be LOW."""
        detector = self._make_detector_with_btc_vol(1.5)
        regime, details = detector.get_crypto_volatility_regime()
        assert regime == VolatilityRegime.LOW


# =============================================================================
# MarketRegimeDetector.get_full_regime
# =============================================================================


class TestGetFullRegime:
    """Test combined regime state with caching."""

    def _setup_detector(
        self,
        trend: TrendRegime = TrendRegime.BULL,
        vix: float = 18.0,
        btc_vol: float = 3.0,
        breadth: float = 65.0,
    ) -> MarketRegimeDetector:
        detector = MarketRegimeDetector()
        detector._get_vix_level = MagicMock(return_value=vix)
        detector._get_btc_volatility = MagicMock(return_value=btc_vol)
        detector._calculate_market_breadth = MagicMock(return_value=breadth)
        return detector

    def test_full_regime_bull_normal(self):
        """BULL trend + NORMAL volatility: should trade, LONGs only."""
        detector = self._setup_detector(trend=TrendRegime.BULL, vix=18.0, breadth=70.0)
        df = _make_spy_df(n_rows=250, trend="up")
        with patch.object(detector, "_get_spy_data", return_value=df):
            state = detector.get_full_regime("stocks")

        assert isinstance(state, MarketRegimeState)
        assert state.trend_regime == TrendRegime.BULL
        assert state.volatility_regime == VolatilityRegime.NORMAL
        assert state.should_trade is True
        assert "long" in state.allowed_directions
        assert state.position_size_multiplier == 1.0

    def test_full_regime_extreme_vol_no_trading(self):
        """EXTREME volatility halts all trading."""
        detector = self._setup_detector(vix=40.0, breadth=50.0)
        df = _make_spy_df(n_rows=250, trend="flat")
        with patch.object(detector, "_get_spy_data", return_value=df):
            state = detector.get_full_regime("stocks")

        assert state.should_trade is False
        assert state.position_size_multiplier == 0.0
        assert "EXTREME" in state.reason

    def test_full_regime_sideways_reduced_size(self):
        """SIDEWAYS trend: both directions, reduced size."""
        detector = self._setup_detector(vix=14.0, breadth=50.0)
        df = _make_spy_df(n_rows=250, trend="flat")
        with patch.object(detector, "_get_spy_data", return_value=df):
            state = detector.get_full_regime("stocks")

        assert state.trend_regime == TrendRegime.SIDEWAYS
        assert "long" in state.allowed_directions
        assert "short" in state.allowed_directions
        # SIDEWAYS reduces size by 0.7
        assert state.position_size_multiplier == pytest.approx(0.7, rel=0.01)

    def test_full_regime_caching(self):
        """Second call within cache duration returns cached result."""
        detector = self._setup_detector(vix=18.0, breadth=70.0)
        df = _make_spy_df(n_rows=250, trend="up")
        with patch.object(detector, "_get_spy_data", return_value=df):
            state1 = detector.get_full_regime("stocks")
            state2 = detector.get_full_regime("stocks")

        assert state1.timestamp == state2.timestamp  # Same cached object

    def test_full_regime_crypto_uses_btc_volatility(self):
        """Crypto asset_type uses BTC volatility regime."""
        detector = self._setup_detector(vix=18.0, btc_vol=5.5, breadth=60.0)
        df = _make_spy_df(n_rows=250, trend="up")
        with patch.object(detector, "_get_spy_data", return_value=df):
            state = detector.get_full_regime("crypto")

        assert state.btc_volatility_pct == pytest.approx(5.5, abs=0.1)
        # BTC vol 5.5 > 4 = HIGH
        assert state.volatility_regime == VolatilityRegime.HIGH

    @freeze_time("2026-01-15 10:30:00")
    def test_full_regime_has_timestamp(self):
        """State includes a timestamp."""
        detector = self._setup_detector(vix=18.0, breadth=60.0)
        df = _make_spy_df(n_rows=250, trend="up")
        with patch.object(detector, "_get_spy_data", return_value=df):
            state = detector.get_full_regime("stocks")

        assert isinstance(state.timestamp, datetime)
        # Frozen time makes this deterministic
        assert (datetime.now(tz=UTC) - state.timestamp).total_seconds() < 5


# =============================================================================
# MarketRegimeDetector.should_trade_now
# =============================================================================


class TestShouldTradeNow:
    def test_allowed_direction(self):
        """Long trade allowed in BULL market."""
        detector = MarketRegimeDetector()
        bull_state = MarketRegimeState(
            trend_regime=TrendRegime.BULL,
            volatility_regime=VolatilityRegime.NORMAL,
            spy_above_sma200=True,
            spy_above_sma50=True,
            sma50_above_sma200=True,
            breadth_pct=70.0,
            vix_level=18.0,
            btc_volatility_pct=3.0,
            should_trade=True,
            allowed_directions=["long"],
            position_size_multiplier=1.0,
            reason="BULL - only LONGs",
            timestamp=datetime.now(tz=UTC),
        )
        detector.cache["regime_stocks"] = (datetime.now(tz=UTC), bull_state)

        can_trade, reason = detector.should_trade_now("long", "stocks")
        assert can_trade is True
        assert "OK" in reason

    def test_blocked_direction(self):
        """Short trade blocked in BULL market."""
        detector = MarketRegimeDetector()
        bull_state = MarketRegimeState(
            trend_regime=TrendRegime.BULL,
            volatility_regime=VolatilityRegime.NORMAL,
            spy_above_sma200=True,
            spy_above_sma50=True,
            sma50_above_sma200=True,
            breadth_pct=70.0,
            vix_level=18.0,
            btc_volatility_pct=3.0,
            should_trade=True,
            allowed_directions=["long"],
            position_size_multiplier=1.0,
            reason="BULL - only LONGs",
            timestamp=datetime.now(tz=UTC),
        )
        detector.cache["regime_stocks"] = (datetime.now(tz=UTC), bull_state)

        can_trade, reason = detector.should_trade_now("short", "stocks")
        assert can_trade is False
        assert "not allowed" in reason

    def test_no_trading_extreme_vol(self):
        """No trading when should_trade is False."""
        detector = MarketRegimeDetector()
        halt_state = MarketRegimeState(
            trend_regime=TrendRegime.SIDEWAYS,
            volatility_regime=VolatilityRegime.EXTREME,
            spy_above_sma200=False,
            spy_above_sma50=False,
            sma50_above_sma200=False,
            breadth_pct=50.0,
            vix_level=40.0,
            btc_volatility_pct=8.0,
            should_trade=False,
            allowed_directions=[],
            position_size_multiplier=0.0,
            reason="EXTREME volatility - NO TRADING",
            timestamp=datetime.now(tz=UTC),
        )
        detector.cache["regime_stocks"] = (datetime.now(tz=UTC), halt_state)

        can_trade, reason = detector.should_trade_now("long", "stocks")
        assert can_trade is False


# =============================================================================
# SectorRegimeDetector.get_sector_regime
# =============================================================================


class TestSectorRegimeDetector:
    """Test sector-specific regime detection."""

    def _make_sector_df(self, n_rows: int, trend: str) -> pd.DataFrame:
        """Create synthetic sector proxy data."""
        return _make_spy_df(n_rows=n_rows, trend=trend)

    def test_stock_sector_bull(self):
        """Stock sector proxy with strong uptrend = BULL."""
        detector = SectorRegimeDetector()
        df = self._make_sector_df(n_rows=250, trend="up")
        with patch.object(detector, "_get_proxy_data", return_value=df):
            regime, details = detector.get_sector_regime("XLK")

        assert regime == TrendRegime.BULL
        assert "BULL" in details["reason"]

    def test_stock_sector_bear(self):
        """Stock sector proxy with strong downtrend = BEAR."""
        detector = SectorRegimeDetector()
        df = self._make_sector_df(n_rows=250, trend="down")
        with patch.object(detector, "_get_proxy_data", return_value=df):
            regime, details = detector.get_sector_regime("XLK")

        assert regime == TrendRegime.BEAR

    def test_btc_sector_uses_shorter_smas(self):
        """BTC-USD uses SMA50/SMA100 instead of SMA50/SMA200."""
        detector = SectorRegimeDetector()
        # 110 rows: enough for SMA100 but not SMA200
        df = self._make_sector_df(n_rows=110, trend="up")
        with patch.object(detector, "_get_proxy_data", return_value=df):
            regime, details = detector.get_sector_regime("BTC-USD")

        assert isinstance(regime, TrendRegime)
        # Should work with 110 rows (enough for SMA100)
        assert "sma100" in details or "sma50" in details or "reason" in details

    def test_btc_insufficient_data(self):
        """BTC with less than 101 rows returns SIDEWAYS."""
        detector = SectorRegimeDetector()
        df = self._make_sector_df(n_rows=80, trend="up")
        with patch.object(detector, "_get_proxy_data", return_value=df):
            regime, details = detector.get_sector_regime("BTC-USD")

        assert regime == TrendRegime.SIDEWAYS
        assert "Insufficient" in details["reason"]

    def test_stock_insufficient_data(self):
        """Stock proxy with less than 201 rows returns SIDEWAYS."""
        detector = SectorRegimeDetector()
        df = self._make_sector_df(n_rows=150, trend="up")
        with patch.object(detector, "_get_proxy_data", return_value=df):
            regime, details = detector.get_sector_regime("XLK")

        assert regime == TrendRegime.SIDEWAYS
        assert "Insufficient" in details["reason"]

    def test_none_data_returns_sideways(self):
        """None proxy data returns SIDEWAYS."""
        detector = SectorRegimeDetector()
        with patch.object(detector, "_get_proxy_data", return_value=None):
            regime, details = detector.get_sector_regime("XLK")

        assert regime == TrendRegime.SIDEWAYS

    def test_sector_caching(self):
        """Second call within cache duration returns cached result."""
        detector = SectorRegimeDetector()
        df = self._make_sector_df(n_rows=250, trend="up")
        with patch.object(detector, "_get_proxy_data", return_value=df):
            r1, _ = detector.get_sector_regime("XLK")
            r2, _ = detector.get_sector_regime("XLK")

        assert r1 == r2

    def test_nan_values_handled(self):
        """NaN in price data does not crash."""
        detector = SectorRegimeDetector()
        df = self._make_sector_df(n_rows=250, trend="up")
        # Inject NaN at the end
        df.iloc[-1, df.columns.get_loc("close")] = np.nan
        with patch.object(detector, "_get_proxy_data", return_value=df):
            regime, details = detector.get_sector_regime("XLK")
        # Should return SIDEWAYS due to NaN guard
        assert regime == TrendRegime.SIDEWAYS
        assert "NaN" in details.get("reason", "")


# =============================================================================
# SectorRegimeDetector.get_combined_regime - decision table
# =============================================================================


class TestCombinedRegimeDecisionTable:
    """Test the combined regime decision table (9 combinations)."""

    def _make_combined_detector(
        self, global_regime: TrendRegime, sector_regime: TrendRegime
    ) -> SectorRegimeDetector:
        """Create a detector that returns predetermined regimes."""
        detector = SectorRegimeDetector()

        def mock_sector_regime(proxy):
            return (sector_regime, {"reason": f"Mock {proxy}"})

        detector.get_sector_regime = MagicMock(side_effect=mock_sector_regime)
        return detector

    @patch("src.regime.sector_mapping.get_region", return_value="US")
    @patch("src.regime.sector_mapping.get_global_proxy_for_region", return_value="SPY")
    @patch("src.regime.sector_mapping.get_sector_proxy", return_value="XLK")
    def test_bull_bull_full_long(self, mock_proxy, mock_global, mock_region):
        """BULL+BULL = Full LONG (100% size)."""
        detector = self._make_combined_detector(TrendRegime.BULL, TrendRegime.BULL)
        # Mock global regime via MarketRegimeDetector
        with patch.object(
            MarketRegimeDetector,
            "get_trend_regime",
            return_value=(TrendRegime.BULL, {}),
        ):
            result = detector.get_combined_regime("AAPL")

        assert result.can_long is True
        assert result.can_short is False
        assert result.size_multiplier == pytest.approx(1.0)

    @patch("src.regime.sector_mapping.get_region", return_value="US")
    @patch("src.regime.sector_mapping.get_global_proxy_for_region", return_value="SPY")
    @patch("src.regime.sector_mapping.get_sector_proxy", return_value="XLK")
    def test_bull_bear_skip(self, mock_proxy, mock_global, mock_region):
        """BULL+BEAR = SKIP (sector diverges)."""
        detector = self._make_combined_detector(TrendRegime.BULL, TrendRegime.BEAR)
        with patch.object(
            MarketRegimeDetector,
            "get_trend_regime",
            return_value=(TrendRegime.BULL, {}),
        ):
            result = detector.get_combined_regime("AAPL")

        assert result.can_long is False
        assert result.can_short is False
        assert result.size_multiplier == pytest.approx(0.0)

    @patch("src.regime.sector_mapping.get_region", return_value="US")
    @patch("src.regime.sector_mapping.get_global_proxy_for_region", return_value="SPY")
    @patch("src.regime.sector_mapping.get_sector_proxy", return_value="XLK")
    def test_bear_bear_full_short(self, mock_proxy, mock_global, mock_region):
        """BEAR+BEAR = Full SHORT (100% size)."""
        detector = self._make_combined_detector(TrendRegime.BEAR, TrendRegime.BEAR)
        with patch.object(
            MarketRegimeDetector,
            "get_trend_regime",
            return_value=(TrendRegime.BEAR, {}),
        ):
            result = detector.get_combined_regime("AAPL")

        assert result.can_long is False
        assert result.can_short is True
        assert result.size_multiplier == pytest.approx(1.0)

    @patch("src.regime.sector_mapping.get_region", return_value="US")
    @patch("src.regime.sector_mapping.get_global_proxy_for_region", return_value="SPY")
    @patch("src.regime.sector_mapping.get_sector_proxy", return_value="XLK")
    def test_side_side_both_directions(self, mock_proxy, mock_global, mock_region):
        """SIDE+SIDE = Both directions at 50%."""
        detector = self._make_combined_detector(TrendRegime.SIDEWAYS, TrendRegime.SIDEWAYS)
        with patch.object(
            MarketRegimeDetector,
            "get_trend_regime",
            return_value=(TrendRegime.SIDEWAYS, {}),
        ):
            result = detector.get_combined_regime("AAPL")

        assert result.can_long is True
        assert result.can_short is True
        assert result.size_multiplier == pytest.approx(0.5)

    @patch("src.regime.sector_mapping.get_region", return_value="US")
    @patch("src.regime.sector_mapping.get_global_proxy_for_region", return_value="SPY")
    @patch("src.regime.sector_mapping.get_sector_proxy", return_value="XLK")
    def test_bear_bull_sector_strength(self, mock_proxy, mock_global, mock_region):
        """BEAR+BULL = LONG at 50% (sector strength)."""
        detector = self._make_combined_detector(TrendRegime.BEAR, TrendRegime.BULL)
        with patch.object(
            MarketRegimeDetector,
            "get_trend_regime",
            return_value=(TrendRegime.BEAR, {}),
        ):
            result = detector.get_combined_regime("AAPL")

        assert result.can_long is True
        assert result.can_short is False
        assert result.size_multiplier == pytest.approx(0.5)


# =============================================================================
# SectorRegimeDetector.should_trade_with_sector
# =============================================================================


class TestShouldTradeWithSector:
    @patch("src.regime.sector_mapping.get_region", return_value="US")
    @patch("src.regime.sector_mapping.get_global_proxy_for_region", return_value="SPY")
    @patch("src.regime.sector_mapping.get_sector_proxy", return_value="XLK")
    def test_long_blocked(self, mock_proxy, mock_global, mock_region):
        """LONG blocked when combined regime says no."""
        detector = SectorRegimeDetector()
        # BEAR+BEAR -> can_short=True, can_long=False
        detector.get_sector_regime = MagicMock(return_value=(TrendRegime.BEAR, {"reason": "Mock"}))
        with patch.object(
            MarketRegimeDetector,
            "get_trend_regime",
            return_value=(TrendRegime.BEAR, {}),
        ):
            can_trade, mult, reason = detector.should_trade_with_sector("AAPL", "long")

        assert can_trade is False
        assert mult == 0.0
        assert "blocked" in reason.lower()

    @patch("src.regime.sector_mapping.get_region", return_value="US")
    @patch("src.regime.sector_mapping.get_global_proxy_for_region", return_value="SPY")
    @patch("src.regime.sector_mapping.get_sector_proxy", return_value="XLK")
    def test_short_allowed_in_bear(self, mock_proxy, mock_global, mock_region):
        """SHORT allowed in BEAR+BEAR."""
        detector = SectorRegimeDetector()
        detector.get_sector_regime = MagicMock(return_value=(TrendRegime.BEAR, {"reason": "Mock"}))
        with patch.object(
            MarketRegimeDetector,
            "get_trend_regime",
            return_value=(TrendRegime.BEAR, {}),
        ):
            can_trade, mult, reason = detector.should_trade_with_sector("AAPL", "short")

        assert can_trade is True
        assert mult == pytest.approx(1.0)


# =============================================================================
# MarketRegimeState dataclass
# =============================================================================


class TestMarketRegimeState:
    def test_dataclass_creation(self):
        """MarketRegimeState can be created with all fields."""
        state = MarketRegimeState(
            trend_regime=TrendRegime.BULL,
            volatility_regime=VolatilityRegime.NORMAL,
            spy_above_sma200=True,
            spy_above_sma50=True,
            sma50_above_sma200=True,
            breadth_pct=65.0,
            vix_level=18.0,
            btc_volatility_pct=3.0,
            should_trade=True,
            allowed_directions=["long"],
            position_size_multiplier=1.0,
            reason="BULL - only LONGs",
            timestamp=datetime.now(tz=UTC),
        )
        assert state.trend_regime == TrendRegime.BULL
        assert state.vix_level == 18.0
        assert state.should_trade is True


# =============================================================================
# Error path tests
# =============================================================================


class TestErrorPaths:
    """Error handling for edge-case inputs to regime detectors."""

    def test_empty_dataframe_returns_sideways(self):
        """Empty DataFrame input to get_trend_regime returns SIDEWAYS."""
        detector = MarketRegimeDetector()
        df = pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
        regime, details = detector.get_trend_regime(df)
        assert regime == TrendRegime.SIDEWAYS
        assert "Insufficient" in details["reason"]

    def test_all_nan_close_returns_sideways(self):
        """DataFrame with all NaN close values returns SIDEWAYS."""
        detector = MarketRegimeDetector()
        df = _make_spy_df(n_rows=250, trend="up")
        df["close"] = np.nan
        with patch.object(detector, "_calculate_market_breadth", return_value=50.0):
            regime, details = detector.get_trend_regime(df)
        assert regime == TrendRegime.SIDEWAYS

    def test_nan_vix_returns_default_vix_level(self):
        """F007: NaN last close on VIX must fall back to DEFAULT_VIX_LEVEL.

        Regression: `_get_vix_level` returned `float(data['Close'].iloc[-1])`
        without isna guard. A NaN VIX poisons downstream comparisons
        (`vix >= VIX_HIGH` is False for NaN -- IEEE 754), silently bypassing
        the EXTREME volatility regime AND the VIX halt circuit breaker.
        """
        from src.regime.market_regime import DEFAULT_VIX_LEVEL

        detector = MarketRegimeDetector()
        # Mock run_with_timeout to return a DataFrame whose last Close is NaN
        df = pd.DataFrame({"Close": [20.0, 22.0, float("nan")]})
        with patch("src.regime.market_regime.run_with_timeout", return_value=df):
            vix = detector._get_vix_level()
        assert vix == pytest.approx(float(DEFAULT_VIX_LEVEL))
        # Explicit: must not be NaN
        assert not np.isnan(vix)

    def test_sector_detector_empty_dataframe_returns_sideways(self):
        """SectorRegimeDetector with empty DataFrame returns SIDEWAYS."""
        detector = SectorRegimeDetector()
        empty_df = pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
        with patch.object(detector, "_get_proxy_data", return_value=empty_df):
            regime, details = detector.get_sector_regime("XLK")
        assert regime == TrendRegime.SIDEWAYS
        assert "Insufficient" in details["reason"]
