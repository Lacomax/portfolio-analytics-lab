"""
Tests for the Unified Signal Scorer.
"""

from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from src.signals.unified_scorer import TradingSignal, UnifiedSignalScorer


@pytest.fixture
def sample_data():
    """Generate sample OHLCV data for testing."""
    np.random.seed(42)
    dates = pd.date_range(end=datetime.now(), periods=200, freq="5min")

    # Generate realistic price data with a trend
    base_price = 100
    returns = np.random.randn(200) * 0.005  # 0.5% volatility per bar
    prices = base_price * np.exp(np.cumsum(returns))

    df = pd.DataFrame(
        {
            "open": prices * (1 + np.random.randn(200) * 0.001),
            "high": prices * (1 + np.abs(np.random.randn(200)) * 0.005),
            "low": prices * (1 - np.abs(np.random.randn(200)) * 0.005),
            "close": prices,
            "volume": np.random.randint(100000, 1000000, 200),
        },
        index=dates,
    )

    return df


@pytest.fixture
def scorer():
    """Create a UnifiedSignalScorer instance."""
    return UnifiedSignalScorer()


class TestUnifiedSignalScorer:
    """Tests for UnifiedSignalScorer class."""

    def test_init(self, scorer):
        """Test scorer initialization."""
        assert scorer is not None
        assert hasattr(scorer, "generate_signal")

    def test_generate_signal_returns_trading_signal(self, scorer, sample_data):
        """Test that generate_signal returns a TradingSignal."""
        signal = scorer.generate_signal(sample_data, "TEST")

        assert isinstance(signal, TradingSignal)
        assert signal.symbol == "TEST"
        assert isinstance(signal.score, float)
        assert -100 <= signal.score <= 100

    def test_signal_has_required_fields(self, scorer, sample_data):
        """Test that signal has all required fields."""
        signal = scorer.generate_signal(sample_data, "TEST")

        assert hasattr(signal, "score")
        assert hasattr(signal, "direction")
        assert hasattr(signal, "confidence")
        assert hasattr(signal, "entry_quality")
        assert hasattr(signal, "price")
        assert hasattr(signal, "stop_loss")
        assert hasattr(signal, "target")
        assert hasattr(signal, "risk_reward")

    def test_direction_matches_score(self, scorer, sample_data):
        """Test that direction aligns with score sign."""
        signal = scorer.generate_signal(sample_data, "TEST")

        if signal.score > 50:
            assert signal.direction in ["LONG", "STRONG_LONG"]
        elif signal.score < -50:
            assert signal.direction in ["SHORT", "STRONG_SHORT"]
        elif signal.score > 25:
            assert signal.direction == "LONG"
        elif signal.score < -25:
            assert signal.direction == "SHORT"
        else:
            assert signal.direction == "NEUTRAL"

    def test_confidence_in_valid_range(self, scorer, sample_data):
        """Test that confidence is between 0 and 1."""
        signal = scorer.generate_signal(sample_data, "TEST")

        assert 0 <= signal.confidence <= 1

    def test_entry_quality_valid_values(self, scorer, sample_data):
        """Test that entry_quality has valid values."""
        signal = scorer.generate_signal(sample_data, "TEST")

        valid_qualities = ["EXCELLENT", "GOOD", "FAIR", "POOR", "AVOID"]
        assert signal.entry_quality in valid_qualities

    def test_price_is_last_close(self, scorer, sample_data):
        """Test that price is the last close price."""
        signal = scorer.generate_signal(sample_data, "TEST")

        expected_price = sample_data["close"].iloc[-1]
        assert abs(signal.price - expected_price) < 0.01

    def test_stop_loss_for_long(self, scorer, sample_data):
        """Test stop loss is below price for long signals."""
        # Force a long signal by manipulating data
        sample_data = sample_data.copy()
        sample_data["close"] = sample_data["close"] * np.linspace(
            0.9, 1.1, len(sample_data)
        )

        signal = scorer.generate_signal(sample_data, "TEST")

        if signal.score > 0:  # Long signal
            assert signal.stop_loss < signal.price

    def test_risk_reward_calculation(self, scorer, sample_data):
        """Test risk reward ratio calculation."""
        signal = scorer.generate_signal(sample_data, "TEST")

        if signal.score > 0:  # Long
            risk = abs(signal.price - signal.stop_loss)
            reward = abs(signal.target - signal.price)
        else:  # Short
            risk = abs(signal.stop_loss - signal.price)
            reward = abs(signal.price - signal.target)

        if risk > 0:
            expected_rr = reward / risk
            assert abs(signal.risk_reward - expected_rr) < 0.1


class TestScanWithUnifiedScorer:
    """Tests for scan_with_unified_scorer function."""

    def test_import(self):
        """Test that scan function can be imported."""
        from src.signals.unified_scorer import scan_with_unified_scorer

        assert callable(scan_with_unified_scorer)


class TestEdgeCases:
    """Tests for edge cases."""

    def test_short_data_series(self, scorer):
        """Test with insufficient data."""
        df = pd.DataFrame(
            {
                "open": [100, 101],
                "high": [101, 102],
                "low": [99, 100],
                "close": [100.5, 101.5],
                "volume": [1000, 1100],
            }
        )

        # Should handle gracefully (return neutral or raise appropriate error)
        try:
            signal = scorer.generate_signal(df, "TEST")
            # If it returns, score should be neutral
            assert signal is not None
        except ValueError:
            # Acceptable to raise error for insufficient data
            pass

    def test_missing_columns(self, scorer):
        """Test with missing columns."""
        df = pd.DataFrame(
            {
                "open": [100] * 200,
                "high": [101] * 200,
                # Missing 'low', 'close', 'volume'
            }
        )

        with pytest.raises((KeyError, ValueError)):
            scorer.generate_signal(df, "TEST")

    def test_nan_values_in_data(self, scorer, sample_data):
        """Test handling of NaN values."""
        sample_data = sample_data.copy()
        sample_data.loc[sample_data.index[50], "close"] = np.nan

        # Should handle NaN gracefully
        signal = scorer.generate_signal(sample_data.dropna(), "TEST")
        assert signal is not None


class TestTradingSignal:
    """Tests for TradingSignal dataclass."""

    def test_trading_signal_creation(self):
        """Test creating a TradingSignal."""
        signal = TradingSignal(
            symbol="TEST",
            score=45.0,
            direction="LONG",
            confidence=0.65,
            entry_quality="GOOD",
            price=100.0,
            stop_loss=98.0,
            target=104.0,
            risk_reward=2.0,
            recommendation="Consider long position",
            components={"rsi": 55},
            timestamp=datetime.now(),
        )

        assert signal.symbol == "TEST"
        assert signal.score == 45.0
        assert signal.direction == "LONG"
        assert signal.risk_reward == 2.0


class TestDivisionByZero:
    """Tests for division by zero edge cases (Bug Fixes 2026-02-03)."""

    def test_flat_market_atr_zero(self, scorer):
        """Test handling when ATR is zero (completely flat market)."""
        # Create data with zero price movement (flat market)
        dates = pd.date_range(end=datetime.now(), periods=100, freq="5min")
        df = pd.DataFrame(
            {
                "open": [100.0] * 100,
                "high": [100.0] * 100,
                "low": [100.0] * 100,
                "close": [100.0] * 100,
                "volume": [1000] * 100,
            },
            index=dates,
        )

        # Should handle gracefully without raising division by zero
        signal = scorer.generate_signal(df, "FLAT")
        assert signal is not None
        assert not np.isnan(signal.score)
        assert not np.isinf(signal.score)

    def test_zero_price_history(self, scorer):
        """Test handling when historical close price is near zero."""
        dates = pd.date_range(end=datetime.now(), periods=100, freq="5min")
        # Start with very small prices, grow to normal
        prices = np.concatenate([np.full(50, 0.0001), np.linspace(0.0001, 100, 50)])
        df = pd.DataFrame(
            {
                "open": prices,
                "high": prices * 1.01,
                "low": prices * 0.99,
                "close": prices,
                "volume": [1000] * 100,
            },
            index=dates,
        )

        # Should handle gracefully
        signal = scorer.generate_signal(df, "SMALL_PRICE")
        assert signal is not None
        assert not np.isnan(signal.score)

    def test_kama_with_zero_price(self, scorer):
        """Test KAMA calculation with near-zero prices."""
        dates = pd.date_range(end=datetime.now(), periods=100, freq="5min")
        # Very small but positive prices
        prices = np.full(100, 0.00001)
        df = pd.DataFrame(
            {
                "open": prices,
                "high": prices * 1.01,
                "low": prices * 0.99,
                "close": prices,
                "volume": [1000] * 100,
            },
            index=dates,
        )

        signal = scorer.generate_signal(df, "MICRO_PRICE")
        assert signal is not None
        # KAMA position should be 0 when kama is near zero
        assert not np.isnan(signal.kama_slope)


class TestNaNHandling:
    """Tests for NaN handling in indicators (Bug Fixes 2026-02-03)."""

    def test_nan_in_atr_calculation(self, scorer, sample_data):
        """Test handling of NaN in ATR values."""
        df = sample_data.copy()
        # Inject NaN in middle of data
        df.loc[df.index[50:55], "high"] = np.nan
        df.loc[df.index[50:55], "low"] = np.nan

        # Should handle gracefully by using defaults
        signal = scorer.generate_signal(df.ffill(), "NAN_ATR")
        assert signal is not None

    def test_di_both_nan(self, scorer):
        """Test handling when both plus_di and minus_di could be NaN."""
        dates = pd.date_range(end=datetime.now(), periods=100, freq="5min")
        # All same prices = zero True Range = NaN DI values
        df = pd.DataFrame(
            {
                "open": [100.0] * 100,
                "high": [100.0] * 100,
                "low": [100.0] * 100,
                "close": [100.0] * 100,
                "volume": [1000] * 100,
            },
            index=dates,
        )

        signal = scorer.generate_signal(df, "ZERO_TR")
        assert signal is not None
        # DI diff should be 0 when both are NaN
        assert not np.isnan(signal.score)


class TestConsistencyCalculation:
    """Tests for consistency calculation with varying data lengths."""

    def test_consistency_with_minimum_data(self, scorer):
        """Test trendiness calculation with minimum data (50 bars)."""
        dates = pd.date_range(end=datetime.now(), periods=50, freq="5min")
        np.random.seed(42)
        prices = 100 + np.cumsum(np.random.randn(50) * 0.5)
        df = pd.DataFrame(
            {
                "open": prices - 0.1,
                "high": prices + 0.5,
                "low": prices - 0.5,
                "close": prices,
                "volume": np.random.randint(1000, 10000, 50),
            },
            index=dates,
        )

        signal = scorer.generate_signal(df, "MIN_BARS")
        assert signal is not None
        assert not np.isnan(signal.score)

    def test_consistency_with_very_short_recent(self, scorer):
        """Test that consistency calculation handles short recent_closes correctly."""
        # This tests the fix for hardcoded /19 divisor
        dates = pd.date_range(end=datetime.now(), periods=55, freq="5min")
        prices = np.linspace(100, 110, 55)  # Strong uptrend
        df = pd.DataFrame(
            {
                "open": prices - 0.1,
                "high": prices + 0.5,
                "low": prices - 0.5,
                "close": prices,
                "volume": [1000] * 55,
            },
            index=dates,
        )

        signal = scorer.generate_signal(df, "SHORT_RECENT")
        assert signal is not None
        assert not np.isnan(signal.score)


class TestForexMeanReversion:
    """Tests for the forex mean-reversion model (v3.58.3)."""

    @pytest.fixture
    def forex_oversold_data(self):
        """Generate EURUSD-like data with oversold conditions (RSI ~27, BB -0.93)."""
        np.random.seed(99)
        dates = pd.date_range(end=datetime.now(), periods=200, freq="5min")

        # Simulate EURUSD-like price around 1.08 with a recent decline
        base = 1.08
        # Gentle uptrend then sharp decline to create oversold
        prices = np.full(200, base)
        prices[:150] = base + np.linspace(0, 0.01, 150)  # gentle rise
        prices[150:] = base + 0.01 - np.linspace(0, 0.025, 50)  # sharp drop

        atr_like = 0.0035  # Typical EURUSD ATR

        df = pd.DataFrame(
            {
                "open": prices + np.random.randn(200) * 0.0002,
                "high": prices + np.abs(np.random.randn(200)) * atr_like * 0.3,
                "low": prices - np.abs(np.random.randn(200)) * atr_like * 0.3,
                "close": prices,
                "volume": np.random.randint(50000, 200000, 200),
            },
            index=dates,
        )
        return df

    @pytest.fixture
    def scorer(self):
        return UnifiedSignalScorer()

    def test_forex_rr_not_killed_by_2pct_floor(self, scorer, forex_oversold_data):
        """Forex R:R should not be crushed by the price*0.02 stop floor."""
        signal = scorer.generate_signal(forex_oversold_data, "EURUSD-FX")
        # For stocks, price*0.02 = 0.0216 would dominate ATR (0.00525)
        # For forex, stop should be ATR-based only, giving R:R >= 1.0
        if signal.risk_reward > 0:
            assert signal.risk_reward >= 1.0, (
                f"Forex R:R {signal.risk_reward:.2f} too low — "
                f"price*0.02 floor likely still active"
            )

    def test_forex_oversold_scores_positive(self, scorer, forex_oversold_data):
        """Oversold forex should produce a positive score (mean-reversion long bias)."""
        signal = scorer.generate_signal(forex_oversold_data, "EURUSD-FX")
        # With 60% reversion weight and oversold conditions, score should be positive
        # (synthetic data may not reach LONG threshold, but direction must be correct)
        assert (
            signal.score > 0
        ), f"Expected positive score for oversold forex, got {signal.score:.1f}"
        # Verify reversion component is the dominant positive contributor
        assert (
            signal.components["reversion"] > 20
        ), f"Expected strong reversion signal, got {signal.components['reversion']:.1f}"

    def test_forex_stop_is_atr_based(self, scorer, forex_oversold_data):
        """Forex stop distance should be small relative to price (ATR-based, not 2%)."""
        signal = scorer.generate_signal(forex_oversold_data, "EURUSD-FX")
        if signal.stop_loss > 0 and signal.price > 0:
            stop_distance = abs(signal.price - signal.stop_loss)
            stop_pct = stop_distance / signal.price
            # ATR-based stop for forex should be well under 1% of price
            # (price*0.02 floor would make it exactly 2%)
            assert stop_pct < 0.015, (
                f"Forex stop distance {stop_pct:.4f} too wide — "
                f"likely using price*0.02 floor instead of ATR"
            )

    def test_stock_unchanged_by_forex_model(self, scorer):
        """Stock signal generation should be unaffected by forex model changes."""
        np.random.seed(42)
        dates = pd.date_range(end=datetime.now(), periods=200, freq="5min")
        prices = 100 * np.exp(np.cumsum(np.random.randn(200) * 0.005))
        df = pd.DataFrame(
            {
                "open": prices * (1 + np.random.randn(200) * 0.001),
                "high": prices * (1 + np.abs(np.random.randn(200)) * 0.005),
                "low": prices * (1 - np.abs(np.random.randn(200)) * 0.005),
                "close": prices,
                "volume": np.random.randint(100000, 1000000, 200),
            },
            index=dates,
        )
        signal = scorer.generate_signal(df, "AAPL")
        # Stock should still use price*0.005 floor (reduced from 2% in v3.59.4)
        if signal.stop_loss > 0 and signal.price > 0:
            stop_distance = abs(signal.price - signal.stop_loss)
            min_floor = signal.price * 0.005
            # Stock stop should be at least the 0.5% floor
            assert (
                stop_distance >= min_floor * 0.95
            ), f"Stock stop {stop_distance:.4f} below 0.5% floor {min_floor:.4f}"


class TestMacroScorerIntegration:
    """Test that macro scorer integrates into generate_signal."""

    def test_audusd_score_includes_macro(self, sample_data):
        """AUDUSD-FX score is shifted by the macro modifier."""
        from unittest.mock import patch

        scorer = UnifiedSignalScorer()

        # Get baseline score without macro
        with patch.object(scorer, "_macro_scorer") as mock_macro:
            mock_macro.get_macro_score.return_value = 0.0
            baseline = scorer.generate_signal(sample_data, "AUDUSD-FX")

        # Get score with +15 macro modifier
        with patch.object(scorer, "_macro_scorer") as mock_macro:
            mock_macro.get_macro_score.return_value = 15.0
            modified = scorer.generate_signal(sample_data, "AUDUSD-FX")

        # Modified score should be higher by ~15 (clamped to [-100, 100])
        expected = min(100, max(-100, baseline.score + 15.0))
        assert abs(modified.score - expected) < 0.01

    def test_non_aud_score_unaffected(self, sample_data):
        """Non-AUD symbols get macro_score=0.0 from MacroScorer."""
        scorer = UnifiedSignalScorer()
        # MacroScorer.get_macro_score returns 0.0 for non-AUDUSD symbols
        # so the integration should not change scores for other symbols
        signal = scorer.generate_signal(sample_data, "AAPL")
        assert signal.components.get("macro", 0.0) == 0.0

    def test_macro_score_in_components(self, sample_data):
        """Macro score is logged in the components dict."""
        from unittest.mock import patch

        scorer = UnifiedSignalScorer()
        with patch.object(scorer, "_macro_scorer") as mock_macro:
            mock_macro.get_macro_score.return_value = 12.5
            signal = scorer.generate_signal(sample_data, "AUDUSD-FX")
        assert "macro" in signal.components
        assert signal.components["macro"] == 12.5


class TestIBS:
    """Tests for IBS (Internal Bar Strength) indicator (SIG-1)."""

    def _make_df(self, closes, highs, lows, n_pad=200):
        """Build a DataFrame with synthetic leading bars + custom tail bars.

        Leading bars are flat at price=100 so that indicators warm up.
        The final rows use the supplied closes/highs/lows.
        """
        dates = pd.date_range(end=datetime.now(), periods=n_pad, freq="5min")
        # Warm-up rows
        n_lead = n_pad - len(closes)
        close_arr = np.concatenate([np.full(n_lead, 100.0), np.array(closes)])
        high_arr = np.concatenate([np.full(n_lead, 101.0), np.array(highs)])
        low_arr = np.concatenate([np.full(n_lead, 99.0), np.array(lows)])
        return pd.DataFrame(
            {
                "open": close_arr,
                "high": high_arr,
                "low": low_arr,
                "close": close_arr,
                "volume": np.random.randint(100000, 1000000, n_pad),
            },
            index=dates,
        )

    def test_ibs_close_at_low_is_zero(self):
        """IBS should be 0 when close equals the low."""
        scorer = UnifiedSignalScorer()
        df = self._make_df(closes=[99.0], highs=[101.0], lows=[99.0])
        indicators = scorer.calculate_indicators(df)
        assert indicators["ibs"].iloc[-1] == pytest.approx(0.0, abs=1e-9)

    def test_ibs_close_at_high_is_one(self):
        """IBS should be 1 when close equals the high."""
        scorer = UnifiedSignalScorer()
        df = self._make_df(closes=[101.0], highs=[101.0], lows=[99.0])
        indicators = scorer.calculate_indicators(df)
        assert indicators["ibs"].iloc[-1] == pytest.approx(1.0, abs=1e-9)

    def test_ibs_close_at_midpoint_is_half(self):
        """IBS should be 0.5 when close is exactly at the midpoint."""
        scorer = UnifiedSignalScorer()
        df = self._make_df(closes=[100.0], highs=[101.0], lows=[99.0])
        indicators = scorer.calculate_indicators(df)
        assert indicators["ibs"].iloc[-1] == pytest.approx(0.5, abs=1e-9)

    def test_ibs_zero_range_defaults_to_half(self):
        """IBS should default to 0.5 when high equals low (zero range)."""
        scorer = UnifiedSignalScorer()
        df = self._make_df(closes=[100.0], highs=[100.0], lows=[100.0])
        indicators = scorer.calculate_indicators(df)
        ibs_last = indicators["ibs"].iloc[-1]
        assert ibs_last == pytest.approx(0.5, abs=1e-9)

    def test_ibs_bullish_modifier_adds_10(self):
        """IBS < 0.2 combined with bb_pos < -0.3 should add +10 to mean reversion score."""
        scorer = UnifiedSignalScorer()
        # Build a sustained declining market to get strongly negative bb_pos
        np.random.seed(7)
        dates = pd.date_range(end=datetime.now(), periods=200, freq="5min")
        # Start at 110, decline sharply to ~85 to push bb_pos below -0.3
        prices = np.concatenate(
            [
                np.linspace(110, 100, 150),
                np.linspace(100, 85, 50),
            ]
        )
        # Force last bar: close at the low (IBS = 0.0)
        highs = prices + 1.0
        lows = prices - 1.0
        lows[-1] = prices[-1]  # close == low → IBS = 0
        highs[-1] = prices[-1] + 2.0
        df = pd.DataFrame(
            {
                "open": prices,
                "high": highs,
                "low": lows,
                "close": prices,
                "volume": np.random.randint(100000, 1000000, 200),
            },
            index=dates,
        )
        indicators = scorer.calculate_indicators(df)
        ibs_last = indicators["ibs"].iloc[-1]
        bb_pos_last = indicators["bb_position"].iloc[-1]

        # Only run the assertion if the conditions are actually triggered
        if ibs_last < 0.2 and bb_pos_last < -0.3:
            rev_score, details = scorer.score_mean_reversion(indicators)
            assert details["ibs_modifier"] == pytest.approx(10.0, abs=1e-9)

    def test_ibs_bearish_modifier_subtracts_10(self):
        """IBS > 0.8 combined with bb_pos > 0.3 should subtract 10 from mean reversion score."""
        scorer = UnifiedSignalScorer()
        # Build a sustained rising market to get strongly positive bb_pos
        np.random.seed(13)
        dates = pd.date_range(end=datetime.now(), periods=200, freq="5min")
        # Start at 90, rise sharply to ~115 to push bb_pos above 0.3
        prices = np.concatenate(
            [
                np.linspace(90, 100, 150),
                np.linspace(100, 115, 50),
            ]
        )
        # Force last bar: close at the high (IBS = 1.0)
        lows = prices - 1.0
        highs = prices + 1.0
        highs[-1] = prices[-1]  # close == high → IBS = 1
        lows[-1] = prices[-1] - 2.0
        df = pd.DataFrame(
            {
                "open": prices,
                "high": highs,
                "low": lows,
                "close": prices,
                "volume": np.random.randint(100000, 1000000, 200),
            },
            index=dates,
        )
        indicators = scorer.calculate_indicators(df)
        ibs_last = indicators["ibs"].iloc[-1]
        bb_pos_last = indicators["bb_position"].iloc[-1]

        if ibs_last > 0.8 and bb_pos_last > 0.3:
            rev_score, details = scorer.score_mean_reversion(indicators)
            assert details["ibs_modifier"] == pytest.approx(-10.0, abs=1e-9)

    def test_ibs_neutral_no_modifier(self):
        """IBS = 0.5 (neutral) should produce zero ibs_modifier."""
        scorer = UnifiedSignalScorer()
        np.random.seed(42)
        dates = pd.date_range(end=datetime.now(), periods=200, freq="5min")
        prices = 100 * np.exp(np.cumsum(np.random.randn(200) * 0.002))
        # Last bar: close exactly at midpoint → IBS = 0.5
        highs = prices + 1.0
        lows = prices - 1.0
        df = pd.DataFrame(
            {
                "open": prices,
                "high": highs,
                "low": lows,
                "close": prices,
                "volume": np.random.randint(100000, 1000000, 200),
            },
            index=dates,
        )
        indicators = scorer.calculate_indicators(df)
        rev_score, details = scorer.score_mean_reversion(indicators)
        # ibs_modifier must be 0 because IBS = 0.5 is in the neutral zone
        assert details["ibs_modifier"] == pytest.approx(0.0, abs=1e-9)

    def test_ibs_details_present_in_score_mean_reversion(self, sample_data):
        """score_mean_reversion must include 'ibs' and 'ibs_modifier' in details."""
        scorer = UnifiedSignalScorer()
        indicators = scorer.calculate_indicators(sample_data)
        _, details = scorer.score_mean_reversion(indicators)
        assert "ibs" in details
        assert "ibs_modifier" in details

    def test_ibs_column_in_calculate_indicators(self, sample_data):
        """calculate_indicators must produce an 'ibs' column."""
        scorer = UnifiedSignalScorer()
        indicators = scorer.calculate_indicators(sample_data)
        assert "ibs" in indicators.columns

    def test_ibs_values_bounded_zero_to_one(self, sample_data):
        """All IBS values must be in [0, 1]."""
        scorer = UnifiedSignalScorer()
        indicators = scorer.calculate_indicators(sample_data)
        assert (indicators["ibs"] >= 0).all()
        assert (indicators["ibs"] <= 1).all()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
