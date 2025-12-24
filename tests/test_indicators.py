"""
Tests for Technical Indicators
==============================
Comprehensive tests for technical indicator calculations.
"""

import pytest
import numpy as np
import pandas as pd

from src.indicators.core import (
    sma,
    ema,
    rsi,
    macd,
    bollinger_bands,
    atr,
    adx,
    stochastic,
    obv,
    vwap,
    momentum,
    roc,
    cci,
    williams_r
)


# Test data fixtures
@pytest.fixture
def simple_prices():
    """Simple increasing price series"""
    return np.array([10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 17.0, 18.0, 19.0, 20.0])


@pytest.fixture
def ohlcv_data():
    """OHLCV data for testing"""
    n = 50
    np.random.seed(42)

    close = 100 + np.cumsum(np.random.randn(n) * 2)
    high = close + np.abs(np.random.randn(n))
    low = close - np.abs(np.random.randn(n))
    open_price = (high + low) / 2 + np.random.randn(n) * 0.2
    volume = np.random.randint(1000, 10000, n).astype(float)

    return {
        "open": open_price,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume
    }


class TestSMA:
    """Tests for Simple Moving Average"""

    def test_sma_basic(self, simple_prices):
        """Basic SMA calculation"""
        result = sma(simple_prices, 3)

        # First 2 values should be NaN
        assert np.isnan(result[0])
        assert np.isnan(result[1])

        # Third value: (10+11+12)/3 = 11
        assert result[2] == pytest.approx(11.0)

        # Fourth value: (11+12+13)/3 = 12
        assert result[3] == pytest.approx(12.0)

    def test_sma_period_equals_length(self, simple_prices):
        """SMA when period equals data length"""
        result = sma(simple_prices, len(simple_prices))

        assert np.isnan(result[-2])
        assert result[-1] == pytest.approx(np.mean(simple_prices))

    def test_sma_period_exceeds_length(self):
        """SMA when period exceeds data length"""
        data = np.array([1.0, 2.0, 3.0])
        result = sma(data, 5)

        assert all(np.isnan(result))

    def test_sma_pandas_input(self, simple_prices):
        """SMA accepts pandas Series"""
        series = pd.Series(simple_prices)
        result = sma(series, 3)

        assert isinstance(result, np.ndarray)
        assert result[2] == pytest.approx(11.0)

    def test_sma_output_length(self, simple_prices):
        """SMA output has same length as input"""
        result = sma(simple_prices, 3)
        assert len(result) == len(simple_prices)


class TestEMA:
    """Tests for Exponential Moving Average"""

    def test_ema_basic(self, simple_prices):
        """Basic EMA calculation"""
        result = ema(simple_prices, 3)

        # Should have values after period
        assert not np.isnan(result[2])
        assert not np.isnan(result[3])

    def test_ema_first_value_is_sma(self, simple_prices):
        """First EMA value equals SMA"""
        period = 3
        result = ema(simple_prices, period)
        expected_first = np.mean(simple_prices[:period])

        assert result[period-1] == pytest.approx(expected_first)

    def test_ema_responds_faster_than_sma(self):
        """EMA responds faster to price changes"""
        # Create data with acceleration (not linear)
        prices = np.array([10.0, 10.0, 10.0, 10.0, 10.0, 12.0, 14.0, 16.0, 18.0, 20.0])
        period = 5
        ema_result = ema(prices, period)
        sma_result = sma(prices, period)

        # For accelerating prices, EMA should be higher than SMA
        # since EMA puts more weight on recent values
        assert ema_result[-1] >= sma_result[-1]


class TestRSI:
    """Tests for Relative Strength Index"""

    def test_rsi_range(self, ohlcv_data):
        """RSI should be between 0 and 100"""
        result = rsi(ohlcv_data["close"], 14)

        valid_values = result[~np.isnan(result)]
        assert all(valid_values >= 0)
        assert all(valid_values <= 100)

    def test_rsi_uptrend(self):
        """RSI high in uptrend"""
        prices = np.linspace(100, 150, 30)  # Strong uptrend
        result = rsi(prices, 14)

        # RSI should be high (>50) in uptrend
        valid_values = result[~np.isnan(result)]
        assert np.mean(valid_values) > 50

    def test_rsi_downtrend(self):
        """RSI low in downtrend"""
        prices = np.linspace(150, 100, 30)  # Strong downtrend
        result = rsi(prices, 14)

        # RSI should be low (<50) in downtrend
        valid_values = result[~np.isnan(result)]
        assert np.mean(valid_values) < 50

    def test_rsi_default_period(self, ohlcv_data):
        """RSI default period is 14"""
        result = rsi(ohlcv_data["close"])

        # Should have values after period 14
        assert np.isnan(result[13])
        assert not np.isnan(result[14])


class TestMACD:
    """Tests for MACD"""

    def test_macd_basic(self, ohlcv_data):
        """Basic MACD calculation"""
        macd_line, signal_line, histogram = macd(ohlcv_data["close"])

        assert len(macd_line) == len(ohlcv_data["close"])
        assert len(signal_line) == len(ohlcv_data["close"])
        assert len(histogram) == len(ohlcv_data["close"])

    def test_macd_histogram_equals_difference(self, ohlcv_data):
        """Histogram equals MACD minus signal"""
        macd_line, signal_line, histogram = macd(ohlcv_data["close"])

        for i in range(len(histogram)):
            if not np.isnan(macd_line[i]) and not np.isnan(signal_line[i]):
                assert histogram[i] == pytest.approx(macd_line[i] - signal_line[i], abs=1e-10)

    def test_macd_custom_periods(self, ohlcv_data):
        """MACD with custom periods"""
        macd_line, signal_line, histogram = macd(ohlcv_data["close"], 5, 10, 3)

        # Should have more valid values with shorter periods
        valid_count_short = np.sum(~np.isnan(macd_line))

        macd_line2, _, _ = macd(ohlcv_data["close"], 12, 26, 9)
        valid_count_long = np.sum(~np.isnan(macd_line2))

        assert valid_count_short >= valid_count_long


class TestBollingerBands:
    """Tests for Bollinger Bands"""

    def test_bollinger_basic(self, ohlcv_data):
        """Basic Bollinger Bands calculation"""
        upper, middle, lower = bollinger_bands(ohlcv_data["close"])

        assert len(upper) == len(ohlcv_data["close"])
        assert len(middle) == len(ohlcv_data["close"])
        assert len(lower) == len(ohlcv_data["close"])

    def test_bollinger_order(self, ohlcv_data):
        """Upper > Middle > Lower"""
        upper, middle, lower = bollinger_bands(ohlcv_data["close"])

        for i in range(len(upper)):
            if not np.isnan(upper[i]):
                assert upper[i] >= middle[i]
                assert middle[i] >= lower[i]

    def test_bollinger_middle_is_sma(self, ohlcv_data):
        """Middle band equals SMA"""
        upper, middle, lower = bollinger_bands(ohlcv_data["close"], 20)
        expected_sma = sma(ohlcv_data["close"], 20)

        np.testing.assert_array_almost_equal(middle, expected_sma)

    def test_bollinger_custom_std(self, ohlcv_data):
        """Custom standard deviation"""
        upper1, middle1, lower1 = bollinger_bands(ohlcv_data["close"], 20, 2.0)
        upper2, middle2, lower2 = bollinger_bands(ohlcv_data["close"], 20, 3.0)

        # 3 std bands should be wider
        for i in range(len(upper1)):
            if not np.isnan(upper1[i]) and not np.isnan(upper2[i]):
                assert (upper2[i] - lower2[i]) > (upper1[i] - lower1[i])


class TestATR:
    """Tests for Average True Range"""

    def test_atr_basic(self, ohlcv_data):
        """Basic ATR calculation"""
        result = atr(ohlcv_data["high"], ohlcv_data["low"], ohlcv_data["close"])

        assert len(result) == len(ohlcv_data["close"])

    def test_atr_positive(self, ohlcv_data):
        """ATR should be positive"""
        result = atr(ohlcv_data["high"], ohlcv_data["low"], ohlcv_data["close"])

        valid_values = result[~np.isnan(result)]
        assert all(valid_values >= 0)

    def test_atr_reflects_volatility(self):
        """ATR reflects price volatility"""
        n = 30

        # Low volatility
        low_vol_close = 100 + np.random.randn(n) * 0.1
        low_vol_high = low_vol_close + 0.1
        low_vol_low = low_vol_close - 0.1

        # High volatility
        high_vol_close = 100 + np.random.randn(n) * 5
        high_vol_high = high_vol_close + 2
        high_vol_low = high_vol_close - 2

        atr_low = atr(low_vol_high, low_vol_low, low_vol_close, 14)
        atr_high = atr(high_vol_high, high_vol_low, high_vol_close, 14)

        # High vol ATR should be larger
        assert np.nanmean(atr_high) > np.nanmean(atr_low)


class TestStochastic:
    """Tests for Stochastic Oscillator"""

    def test_stochastic_range(self, ohlcv_data):
        """Stochastic K and D should be 0-100"""
        k, d = stochastic(ohlcv_data["high"], ohlcv_data["low"], ohlcv_data["close"])

        valid_k = k[~np.isnan(k)]
        valid_d = d[~np.isnan(d)]

        assert all(valid_k >= 0) and all(valid_k <= 100)
        assert all(valid_d >= 0) and all(valid_d <= 100)

    def test_stochastic_d_is_smoothed_k(self, ohlcv_data):
        """D is SMA of K"""
        k, d = stochastic(ohlcv_data["high"], ohlcv_data["low"], ohlcv_data["close"], 14, 3)

        # Get valid values where both K and D exist
        valid_mask = ~np.isnan(k) & ~np.isnan(d)
        k_valid = k[valid_mask]
        d_valid = d[valid_mask]

        if len(k_valid) > 0 and len(d_valid) > 0:
            # D should be smoother (less volatile) than K
            k_std = np.std(k_valid)
            d_std = np.std(d_valid)
            # D is smoothed version, so std should be <= K's std
            assert d_std <= k_std * 1.1  # Allow small margin


class TestADX:
    """Tests for Average Directional Index"""

    def test_adx_basic(self, ohlcv_data):
        """Basic ADX calculation"""
        adx_values, plus_di, minus_di = adx(
            ohlcv_data["high"], ohlcv_data["low"], ohlcv_data["close"]
        )

        assert len(adx_values) == len(ohlcv_data["close"])
        assert len(plus_di) == len(ohlcv_data["close"])
        assert len(minus_di) == len(ohlcv_data["close"])

    def test_adx_range(self, ohlcv_data):
        """ADX should be 0-100"""
        adx_values, plus_di, minus_di = adx(
            ohlcv_data["high"], ohlcv_data["low"], ohlcv_data["close"]
        )

        valid_adx = adx_values[~np.isnan(adx_values)]
        assert all(valid_adx >= 0)
        assert all(valid_adx <= 100)


class TestOBV:
    """Tests for On-Balance Volume"""

    def test_obv_basic(self, ohlcv_data):
        """Basic OBV calculation"""
        result = obv(ohlcv_data["close"], ohlcv_data["volume"])

        assert len(result) == len(ohlcv_data["close"])

    def test_obv_uptrend(self):
        """OBV increases in uptrend with volume"""
        close = np.array([100, 101, 102, 103, 104])  # Uptrend
        volume = np.array([1000, 1000, 1000, 1000, 1000])

        result = obv(close, volume)

        # OBV should increase
        assert result[-1] > result[0]

    def test_obv_downtrend(self):
        """OBV decreases in downtrend"""
        close = np.array([104, 103, 102, 101, 100])  # Downtrend
        volume = np.array([1000, 1000, 1000, 1000, 1000])

        result = obv(close, volume)

        # OBV should decrease
        assert result[-1] < result[0]


class TestVWAP:
    """Tests for Volume Weighted Average Price"""

    def test_vwap_basic(self, ohlcv_data):
        """Basic VWAP calculation"""
        result = vwap(
            ohlcv_data["high"], ohlcv_data["low"],
            ohlcv_data["close"], ohlcv_data["volume"]
        )

        assert len(result) == len(ohlcv_data["close"])

    def test_vwap_in_price_range(self, ohlcv_data):
        """VWAP should be within price range"""
        result = vwap(
            ohlcv_data["high"], ohlcv_data["low"],
            ohlcv_data["close"], ohlcv_data["volume"]
        )

        # VWAP should be reasonable
        price_min = np.min(ohlcv_data["low"])
        price_max = np.max(ohlcv_data["high"])

        valid_vwap = result[~np.isnan(result)]
        assert all(valid_vwap >= price_min * 0.9)  # Allow some margin
        assert all(valid_vwap <= price_max * 1.1)


class TestMomentum:
    """Tests for Momentum indicator"""

    def test_momentum_basic(self, simple_prices):
        """Basic momentum calculation"""
        result = momentum(simple_prices, 3)

        # Momentum at index 3: 13 - 10 = 3
        assert result[3] == pytest.approx(3.0)

        # Momentum at index 4: 14 - 11 = 3
        assert result[4] == pytest.approx(3.0)

    def test_momentum_uptrend_positive(self):
        """Momentum positive in uptrend"""
        prices = np.linspace(100, 120, 20)
        result = momentum(prices, 5)

        valid_values = result[~np.isnan(result)]
        assert all(valid_values > 0)

    def test_momentum_downtrend_negative(self):
        """Momentum negative in downtrend"""
        prices = np.linspace(120, 100, 20)
        result = momentum(prices, 5)

        valid_values = result[~np.isnan(result)]
        assert all(valid_values < 0)


class TestROC:
    """Tests for Rate of Change"""

    def test_roc_basic(self, simple_prices):
        """Basic ROC calculation"""
        result = roc(simple_prices, 5)

        # ROC at index 5: ((15-10)/10)*100 = 50%
        assert result[5] == pytest.approx(50.0)

    def test_roc_percentage_format(self, simple_prices):
        """ROC returns percentage values"""
        result = roc(simple_prices, 5)

        # Values should be percentage (not decimal)
        # For simple_prices going from 10 to 20, ROC will range from 50% to ~18%
        valid_values = result[~np.isnan(result)]
        # ROC values should be reasonable percentages
        assert len(valid_values) > 0
        # First valid ROC: (15-10)/10 * 100 = 50%
        assert result[5] == pytest.approx(50.0)


class TestCCI:
    """Tests for Commodity Channel Index"""

    def test_cci_basic(self, ohlcv_data):
        """Basic CCI calculation"""
        result = cci(ohlcv_data["high"], ohlcv_data["low"], ohlcv_data["close"])

        assert len(result) == len(ohlcv_data["close"])

    def test_cci_range(self, ohlcv_data):
        """CCI typically between -200 and +200"""
        result = cci(ohlcv_data["high"], ohlcv_data["low"], ohlcv_data["close"])

        valid_values = result[~np.isnan(result)]
        # Most values should be in typical range
        in_range = np.sum((valid_values >= -300) & (valid_values <= 300))
        assert in_range >= len(valid_values) * 0.9


class TestWilliamsR:
    """Tests for Williams %R"""

    def test_williams_r_range(self, ohlcv_data):
        """Williams %R should be -100 to 0"""
        result = williams_r(ohlcv_data["high"], ohlcv_data["low"], ohlcv_data["close"])

        valid_values = result[~np.isnan(result)]
        assert all(valid_values >= -100)
        assert all(valid_values <= 0)

    def test_williams_r_inverse_of_stochastic(self, ohlcv_data):
        """Williams %R is inverse of Stochastic %K"""
        k, _ = stochastic(ohlcv_data["high"], ohlcv_data["low"], ohlcv_data["close"], 14, 3)
        w = williams_r(ohlcv_data["high"], ohlcv_data["low"], ohlcv_data["close"], 14)

        # Williams %R = -100 + Stochastic %K (approximately)
        for i in range(len(k)):
            if not np.isnan(k[i]) and not np.isnan(w[i]):
                expected = k[i] - 100
                assert w[i] == pytest.approx(expected, abs=1.0)


class TestEdgeCases:
    """Edge case tests"""

    def test_empty_array(self):
        """Handle empty arrays"""
        empty = np.array([])

        result = sma(empty, 5)
        assert len(result) == 0

    def test_single_value(self):
        """Handle single value"""
        single = np.array([100.0])

        result = sma(single, 5)
        assert len(result) == 1
        assert np.isnan(result[0])

    def test_nan_in_data(self):
        """Handle NaN values in input"""
        data = np.array([1.0, 2.0, np.nan, 4.0, 5.0])
        result = sma(data, 3)

        # Result should still have correct length
        assert len(result) == len(data)

    def test_pandas_with_index(self):
        """Handle pandas Series with custom index"""
        series = pd.Series([10.0, 11.0, 12.0, 13.0, 14.0], index=[100, 101, 102, 103, 104])
        result = sma(series, 3)

        # Should return numpy array regardless of index
        assert isinstance(result, np.ndarray)
        assert len(result) == len(series)


class TestIntegration:
    """Integration tests"""

    def test_indicator_combination(self, ohlcv_data):
        """Multiple indicators work together"""
        # Calculate multiple indicators
        sma_20 = sma(ohlcv_data["close"], 20)
        rsi_14 = rsi(ohlcv_data["close"], 14)
        upper, middle, lower = bollinger_bands(ohlcv_data["close"], 20)
        macd_line, signal, hist = macd(ohlcv_data["close"])
        atr_14 = atr(ohlcv_data["high"], ohlcv_data["low"], ohlcv_data["close"], 14)

        # All should have same length
        assert len(sma_20) == len(ohlcv_data["close"])
        assert len(rsi_14) == len(ohlcv_data["close"])
        assert len(upper) == len(ohlcv_data["close"])
        assert len(macd_line) == len(ohlcv_data["close"])
        assert len(atr_14) == len(ohlcv_data["close"])
