"""
Tests for Multi-Timeframe Confirmation Module
==============================================
Comprehensive tests for multi-timeframe trend detection and signal confirmation.
"""

import pytest
import numpy as np
import pandas as pd

from src.indicators.multi_timeframe import (
    detect_trend,
    check_mtf_confirmation,
    get_mtf_multiplier,
)


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def bullish_df():
    """DataFrame with price 1% above SMA20 (bullish trend)."""
    n = 30
    # Create a clear uptrend where current price is above SMA
    close = np.linspace(100, 120, n)  # Trending up
    df = pd.DataFrame({'close': close})
    return df


@pytest.fixture
def bearish_df():
    """DataFrame with price 1% below SMA20 (bearish trend)."""
    n = 30
    # Create a clear downtrend where current price is below SMA
    close = np.linspace(120, 100, n)  # Trending down
    df = pd.DataFrame({'close': close})
    return df


@pytest.fixture
def neutral_df():
    """DataFrame with price within 1% band of SMA20 (neutral trend)."""
    n = 30
    # Flat price - current price equals SMA
    close = np.full(n, 100.0)
    df = pd.DataFrame({'close': close})
    return df


@pytest.fixture
def insufficient_data_df():
    """DataFrame with insufficient data for SMA calculation."""
    n = 20  # Less than sma_period + 5 (25)
    close = np.linspace(100, 110, n)
    df = pd.DataFrame({'close': close})
    return df


@pytest.fixture
def nan_sma_df():
    """DataFrame that would result in NaN SMA."""
    n = 10  # Very short
    close = np.linspace(100, 105, n)
    df = pd.DataFrame({'close': close})
    return df


@pytest.fixture
def identical_prices_df():
    """DataFrame with all identical close prices."""
    n = 30
    close = np.full(n, 100.0)
    df = pd.DataFrame({'close': close})
    return df


@pytest.fixture
def realistic_uptrend_df():
    """Realistic DataFrame with price movement and noise in uptrend."""
    np.random.seed(42)
    n = 50
    trend = np.linspace(100, 130, n)
    noise = np.random.randn(n) * 0.5
    close = trend + noise
    df = pd.DataFrame({'close': close})
    return df


@pytest.fixture
def realistic_downtrend_df():
    """Realistic DataFrame with price movement and noise in downtrend."""
    np.random.seed(42)
    n = 50
    trend = np.linspace(130, 100, n)
    noise = np.random.randn(n) * 0.5
    close = trend + noise
    df = pd.DataFrame({'close': close})
    return df


# =============================================================================
# Tests for detect_trend
# =============================================================================

class TestDetectTrend:
    """Tests for detect_trend function."""

    def test_bullish_trend_price_above_sma(self, bullish_df):
        """Price 1% above SMA should return bullish."""
        result = detect_trend(bullish_df, sma_period=20)
        assert result == 'bullish'

    def test_bearish_trend_price_below_sma(self, bearish_df):
        """Price 1% below SMA should return bearish."""
        result = detect_trend(bearish_df, sma_period=20)
        assert result == 'bearish'

    def test_neutral_trend_price_within_band(self, neutral_df):
        """Price within 1% band of SMA should return neutral."""
        result = detect_trend(neutral_df, sma_period=20)
        assert result == 'neutral'

    def test_neutral_when_insufficient_data(self, insufficient_data_df):
        """Insufficient data (< sma_period + 5) should return neutral."""
        result = detect_trend(insufficient_data_df, sma_period=20)
        assert result == 'neutral'

    def test_neutral_when_df_is_none(self):
        """None DataFrame should return neutral."""
        result = detect_trend(None, sma_period=20)
        assert result == 'neutral'

    def test_neutral_when_sma_is_nan(self):
        """When SMA calculation results in NaN, should return neutral."""
        # Create very short data that will have NaN SMA
        df = pd.DataFrame({'close': [100.0, 101.0, 102.0]})
        result = detect_trend(df, sma_period=20)
        assert result == 'neutral'

    def test_neutral_when_all_prices_identical(self, identical_prices_df):
        """All identical prices should return neutral (price equals SMA)."""
        result = detect_trend(identical_prices_df, sma_period=20)
        assert result == 'neutral'

    def test_custom_sma_period_10(self):
        """Test with SMA period 10."""
        n = 20
        close = np.linspace(100, 120, n)  # Strong uptrend
        df = pd.DataFrame({'close': close})
        result = detect_trend(df, sma_period=10)
        assert result == 'bullish'

    def test_custom_sma_period_50(self):
        """Test with SMA period 50."""
        n = 60
        close = np.linspace(100, 80, n)  # Strong downtrend
        df = pd.DataFrame({'close': close})
        result = detect_trend(df, sma_period=50)
        assert result == 'bearish'

    def test_realistic_uptrend(self, realistic_uptrend_df):
        """Realistic uptrend with noise should detect bullish."""
        result = detect_trend(realistic_uptrend_df, sma_period=20)
        assert result == 'bullish'

    def test_realistic_downtrend(self, realistic_downtrend_df):
        """Realistic downtrend with noise should detect bearish."""
        result = detect_trend(realistic_downtrend_df, sma_period=20)
        assert result == 'bearish'

    def test_edge_case_exactly_1_percent_above(self):
        """Price exactly 1% above SMA should still be neutral (need > 1%)."""
        n = 30
        # Create flat data where last value is exactly 1% above SMA
        close = np.full(n, 100.0)
        close[-1] = 101.0  # Exactly 1% above
        df = pd.DataFrame({'close': close})
        result = detect_trend(df, sma_period=20)
        # Price = 101, SMA ~= 100.05, 1.01 * 100.05 = 101.05
        # 101 < 101.05, so should be neutral
        assert result == 'neutral'


# =============================================================================
# Tests for check_mtf_confirmation
# =============================================================================

class TestCheckMTFConfirmation:
    """Tests for check_mtf_confirmation function."""

    def test_long_signal_bullish_htf_confirmed(self, bullish_df, neutral_df):
        """LONG signal + bullish HTF should return True."""
        result = check_mtf_confirmation('long', neutral_df, bullish_df)
        assert result is True

    def test_long_signal_bearish_htf_rejected(self, bearish_df, neutral_df):
        """LONG signal + bearish HTF should return False."""
        result = check_mtf_confirmation('long', neutral_df, bearish_df)
        assert result is False

    def test_long_signal_neutral_htf_allow_neutral_true(self, neutral_df):
        """LONG signal + neutral HTF + allow_neutral=True should return True."""
        result = check_mtf_confirmation('long', neutral_df, neutral_df, allow_neutral=True)
        assert result is True

    def test_long_signal_neutral_htf_allow_neutral_false(self, neutral_df):
        """LONG signal + neutral HTF + allow_neutral=False should return False."""
        result = check_mtf_confirmation('long', neutral_df, neutral_df, allow_neutral=False)
        assert result is False

    def test_short_signal_bearish_htf_confirmed(self, bearish_df, neutral_df):
        """SHORT signal + bearish HTF should return True."""
        result = check_mtf_confirmation('short', neutral_df, bearish_df)
        assert result is True

    def test_short_signal_bullish_htf_rejected(self, bullish_df, neutral_df):
        """SHORT signal + bullish HTF should return False."""
        result = check_mtf_confirmation('short', neutral_df, bullish_df)
        assert result is False

    def test_short_signal_neutral_htf_allow_neutral_true(self, neutral_df):
        """SHORT signal + neutral HTF + allow_neutral=True should return True."""
        result = check_mtf_confirmation('short', neutral_df, neutral_df, allow_neutral=True)
        assert result is True

    def test_short_signal_neutral_htf_allow_neutral_false(self, neutral_df):
        """SHORT signal + neutral HTF + allow_neutral=False should return False."""
        result = check_mtf_confirmation('short', neutral_df, neutral_df, allow_neutral=False)
        assert result is False

    def test_no_higher_tf_data_returns_true(self, neutral_df):
        """When df_higher is None, should return True (don't block trades)."""
        result = check_mtf_confirmation('long', neutral_df, None)
        assert result is True

    def test_unknown_direction_returns_true(self, bullish_df, neutral_df):
        """Unknown direction should return True (don't block)."""
        result = check_mtf_confirmation('unknown', neutral_df, bullish_df)
        assert result is True

    def test_direction_case_insensitive_long(self, bullish_df, neutral_df):
        """Direction 'LONG' should be treated same as 'long'."""
        result = check_mtf_confirmation('LONG', neutral_df, bullish_df)
        assert result is True

    def test_direction_case_insensitive_Long(self, bullish_df, neutral_df):
        """Direction 'Long' should be treated same as 'long'."""
        result = check_mtf_confirmation('Long', neutral_df, bullish_df)
        assert result is True

    def test_direction_case_insensitive_short(self, bearish_df, neutral_df):
        """Direction 'SHORT' should be treated same as 'short'."""
        result = check_mtf_confirmation('SHORT', neutral_df, bearish_df)
        assert result is True

    def test_direction_case_insensitive_Short(self, bearish_df, neutral_df):
        """Direction 'Short' should be treated same as 'short'."""
        result = check_mtf_confirmation('Short', neutral_df, bearish_df)
        assert result is True

    def test_custom_sma_period(self, bullish_df, neutral_df):
        """Test with custom SMA period."""
        result = check_mtf_confirmation('long', neutral_df, bullish_df, sma_period=10)
        assert result is True


# =============================================================================
# Tests for get_mtf_multiplier
# =============================================================================

class TestGetMTFMultiplier:
    """Tests for get_mtf_multiplier function."""

    def test_long_bullish_htf_returns_1_3(self, bullish_df, neutral_df):
        """LONG + bullish HTF should return 1.3."""
        result = get_mtf_multiplier('long', neutral_df, bullish_df)
        assert result == pytest.approx(1.3)

    def test_long_neutral_htf_returns_1_0(self, neutral_df):
        """LONG + neutral HTF should return 1.0."""
        result = get_mtf_multiplier('long', neutral_df, neutral_df)
        assert result == pytest.approx(1.0)

    def test_long_bearish_htf_returns_0_7(self, bearish_df, neutral_df):
        """LONG + bearish HTF should return 0.7."""
        result = get_mtf_multiplier('long', neutral_df, bearish_df)
        assert result == pytest.approx(0.7)

    def test_short_bearish_htf_returns_1_3(self, bearish_df, neutral_df):
        """SHORT + bearish HTF should return 1.3."""
        result = get_mtf_multiplier('short', neutral_df, bearish_df)
        assert result == pytest.approx(1.3)

    def test_short_neutral_htf_returns_1_0(self, neutral_df):
        """SHORT + neutral HTF should return 1.0."""
        result = get_mtf_multiplier('short', neutral_df, neutral_df)
        assert result == pytest.approx(1.0)

    def test_short_bullish_htf_returns_0_7(self, bullish_df, neutral_df):
        """SHORT + bullish HTF should return 0.7."""
        result = get_mtf_multiplier('short', neutral_df, bullish_df)
        assert result == pytest.approx(0.7)

    def test_no_htf_data_returns_1_0(self, neutral_df):
        """When df_higher is None, should return 1.0."""
        result = get_mtf_multiplier('long', neutral_df, None)
        assert result == pytest.approx(1.0)

    def test_unknown_direction_returns_1_0(self, bullish_df, neutral_df):
        """Unknown direction should return 1.0."""
        result = get_mtf_multiplier('unknown', neutral_df, bullish_df)
        assert result == pytest.approx(1.0)

    def test_direction_case_insensitive_LONG(self, bullish_df, neutral_df):
        """Direction 'LONG' should be treated same as 'long'."""
        result = get_mtf_multiplier('LONG', neutral_df, bullish_df)
        assert result == pytest.approx(1.3)

    def test_direction_case_insensitive_SHORT(self, bearish_df, neutral_df):
        """Direction 'SHORT' should be treated same as 'short'."""
        result = get_mtf_multiplier('SHORT', neutral_df, bearish_df)
        assert result == pytest.approx(1.3)


# =============================================================================
# Integration Tests
# =============================================================================

class TestIntegration:
    """Integration tests with realistic scenarios."""

    def test_5m_long_signal_15m_bullish_trend(self):
        """Simulate 5m LONG signal with 15m bullish trend."""
        np.random.seed(42)

        # 5m data (100 bars = ~8 hours)
        n_5m = 100
        df_5m = pd.DataFrame({
            'close': 100 + np.cumsum(np.random.randn(n_5m) * 0.2)
        })

        # 15m data (30 bars = ~7.5 hours) - clear uptrend
        n_15m = 30
        df_15m = pd.DataFrame({
            'close': np.linspace(95, 115, n_15m)
        })

        # Check confirmation
        confirmed = check_mtf_confirmation('long', df_5m, df_15m)
        multiplier = get_mtf_multiplier('long', df_5m, df_15m)

        # Should be confirmed with boost
        assert confirmed is True
        assert multiplier == pytest.approx(1.3)

    def test_5m_short_signal_15m_bearish_trend(self):
        """Simulate 5m SHORT signal with 15m bearish trend."""
        np.random.seed(123)

        # 5m data
        n_5m = 100
        df_5m = pd.DataFrame({
            'close': 100 + np.cumsum(np.random.randn(n_5m) * 0.2)
        })

        # 15m data - clear downtrend
        n_15m = 30
        df_15m = pd.DataFrame({
            'close': np.linspace(115, 95, n_15m)
        })

        # Check confirmation
        confirmed = check_mtf_confirmation('short', df_5m, df_15m)
        multiplier = get_mtf_multiplier('short', df_5m, df_15m)

        # Should be confirmed with boost
        assert confirmed is True
        assert multiplier == pytest.approx(1.3)

    def test_long_signal_contratrend_rejected(self):
        """LONG signal should be rejected when higher TF is bearish."""
        # 5m data - doesn't matter for this test
        df_5m = pd.DataFrame({
            'close': np.linspace(100, 110, 50)
        })

        # 15m data - strong downtrend
        df_15m = pd.DataFrame({
            'close': np.linspace(130, 100, 30)
        })

        # Check confirmation
        confirmed = check_mtf_confirmation('long', df_5m, df_15m)
        multiplier = get_mtf_multiplier('long', df_5m, df_15m)

        # Should be rejected with penalty
        assert confirmed is False
        assert multiplier == pytest.approx(0.7)

    def test_short_signal_contratrend_rejected(self):
        """SHORT signal should be rejected when higher TF is bullish."""
        # 5m data
        df_5m = pd.DataFrame({
            'close': np.linspace(100, 90, 50)
        })

        # 15m data - strong uptrend
        df_15m = pd.DataFrame({
            'close': np.linspace(100, 130, 30)
        })

        # Check confirmation
        confirmed = check_mtf_confirmation('short', df_5m, df_15m)
        multiplier = get_mtf_multiplier('short', df_5m, df_15m)

        # Should be rejected with penalty
        assert confirmed is False
        assert multiplier == pytest.approx(0.7)

    def test_workflow_with_multiple_timeframes(self):
        """Test complete workflow checking multiple timeframes."""
        np.random.seed(42)

        # Create consistent uptrend across timeframes
        df_5m = pd.DataFrame({
            'close': np.linspace(100, 105, 50)
        })
        df_15m = pd.DataFrame({
            'close': np.linspace(95, 107, 30)
        })
        df_1h = pd.DataFrame({
            'close': np.linspace(90, 110, 30)
        })

        # All should confirm LONG
        confirmed_15m = check_mtf_confirmation('long', df_5m, df_15m)
        confirmed_1h = check_mtf_confirmation('long', df_5m, df_1h)

        assert confirmed_15m is True
        assert confirmed_1h is True

        # All should boost LONG
        mult_15m = get_mtf_multiplier('long', df_5m, df_15m)
        mult_1h = get_mtf_multiplier('long', df_5m, df_1h)

        assert mult_15m == pytest.approx(1.3)
        assert mult_1h == pytest.approx(1.3)


# =============================================================================
# Edge Cases
# =============================================================================

class TestEdgeCases:
    """Edge case tests."""

    def test_empty_dataframe(self):
        """Empty DataFrame should return neutral trend."""
        df = pd.DataFrame({'close': []})
        result = detect_trend(df, sma_period=20)
        assert result == 'neutral'

    def test_single_value_dataframe(self):
        """Single value DataFrame should return neutral."""
        df = pd.DataFrame({'close': [100.0]})
        result = detect_trend(df, sma_period=20)
        assert result == 'neutral'

    def test_dataframe_with_nan_values(self):
        """DataFrame with NaN values should still work."""
        close = np.linspace(100, 120, 30)
        close[5] = np.nan
        close[10] = np.nan
        df = pd.DataFrame({'close': close})
        # May not get clean result but shouldn't crash
        result = detect_trend(df, sma_period=20)
        assert result in ['bullish', 'bearish', 'neutral']

    def test_very_small_sma_period(self):
        """Very small SMA period should still work."""
        df = pd.DataFrame({
            'close': np.linspace(100, 110, 30)
        })
        result = detect_trend(df, sma_period=3)
        assert result in ['bullish', 'bearish', 'neutral']

    def test_sma_period_equals_data_length_minus_5(self):
        """SMA period exactly sma_period + 5 = data length."""
        n = 25
        df = pd.DataFrame({
            'close': np.linspace(100, 120, n)
        })
        result = detect_trend(df, sma_period=20)
        # Should have exactly enough data
        assert result in ['bullish', 'bearish', 'neutral']

    def test_confirmation_with_empty_lower_tf(self):
        """Empty lower TF should still check higher TF."""
        df_lower = pd.DataFrame({'close': []})
        df_higher = pd.DataFrame({
            'close': np.linspace(100, 120, 30)
        })
        # Higher TF check only
        result = check_mtf_confirmation('long', df_lower, df_higher)
        assert result is True  # Higher TF is bullish

    def test_multiplier_calculation_precision(self):
        """Ensure multiplier values are exact."""
        df_bull = pd.DataFrame({'close': np.linspace(100, 130, 30)})
        df_bear = pd.DataFrame({'close': np.linspace(130, 100, 30)})
        df_neutral = pd.DataFrame({'close': np.full(30, 100.0)})

        assert get_mtf_multiplier('long', df_neutral, df_bull) == 1.3
        assert get_mtf_multiplier('long', df_neutral, df_neutral) == 1.0
        assert get_mtf_multiplier('long', df_neutral, df_bear) == 0.7
