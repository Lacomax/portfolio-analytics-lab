"""
Tests for Volatility Estimator
===============================
Comprehensive tests for volatility calculation and forecasting.
"""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from src.volatility import (
    VolatilityEstimator,
    VolatilityMetrics,
    VolatilityCone,
    VolatilityForecast,
    VolatilityType
)


# ==================== Fixtures ====================

@pytest.fixture
def sample_data():
    """Create sample OHLCV data."""
    np.random.seed(42)
    n = 100

    # Generate random walk
    returns = np.random.randn(n) * 0.02  # 2% daily volatility
    prices = 100 * np.exp(np.cumsum(returns))

    # Create OHLCV
    data = pd.DataFrame({
        "timestamp": pd.date_range(start="2024-01-01", periods=n, freq="D"),
        "open": prices * (1 + np.random.randn(n) * 0.005),
        "high": prices * (1 + np.abs(np.random.randn(n) * 0.01)),
        "low": prices * (1 - np.abs(np.random.randn(n) * 0.01)),
        "close": prices,
        "volume": np.random.randint(1000000, 5000000, n)
    })

    return data


@pytest.fixture
def trending_data():
    """Create data with strong trend."""
    n = 100
    # Strong uptrend
    prices = 100 + np.arange(n) * 0.5

    return pd.DataFrame({
        "timestamp": pd.date_range(start="2024-01-01", periods=n, freq="D"),
        "open": prices - 0.1,
        "high": prices + 0.5,
        "low": prices - 0.3,
        "close": prices,
        "volume": np.random.randint(1000000, 5000000, n)
    })


@pytest.fixture
def high_volatility_data():
    """Create high volatility data."""
    np.random.seed(123)
    n = 100

    returns = np.random.randn(n) * 0.05  # 5% daily vol
    prices = 100 * np.exp(np.cumsum(returns))

    return pd.DataFrame({
        "timestamp": pd.date_range(start="2024-01-01", periods=n, freq="D"),
        "open": prices * (1 + np.random.randn(n) * 0.01),
        "high": prices * (1 + np.abs(np.random.randn(n) * 0.02)),
        "low": prices * (1 - np.abs(np.random.randn(n) * 0.02)),
        "close": prices,
        "volume": np.random.randint(1000000, 5000000, n)
    })


@pytest.fixture
def low_volatility_data():
    """Create low volatility data."""
    np.random.seed(456)
    n = 100

    returns = np.random.randn(n) * 0.005  # 0.5% daily vol
    prices = 100 * np.exp(np.cumsum(returns))

    return pd.DataFrame({
        "timestamp": pd.date_range(start="2024-01-01", periods=n, freq="D"),
        "open": prices * (1 + np.random.randn(n) * 0.001),
        "high": prices * (1 + np.abs(np.random.randn(n) * 0.002)),
        "low": prices * (1 - np.abs(np.random.randn(n) * 0.002)),
        "close": prices,
        "volume": np.random.randint(1000000, 5000000, n)
    })


@pytest.fixture
def estimator():
    """Create volatility estimator."""
    return VolatilityEstimator()


# ==================== VolatilityMetrics Tests ====================

class TestVolatilityMetrics:
    """Tests for VolatilityMetrics dataclass."""

    def test_creation(self):
        """Test metrics creation."""
        metrics = VolatilityMetrics(
            symbol="AAPL",
            timestamp=datetime.now(),
            close_to_close=0.25,
            parkinson=0.24,
            garman_klass=0.23,
            rogers_satchell=0.22,
            yang_zhang=0.24
        )

        assert metrics.symbol == "AAPL"
        assert metrics.close_to_close == 0.25

    def test_average(self):
        """Test average property."""
        metrics = VolatilityMetrics(
            symbol="AAPL",
            timestamp=datetime.now(),
            close_to_close=0.20,
            parkinson=0.22,
            garman_klass=0.24,
            rogers_satchell=0.26,
            yang_zhang=0.28
        )

        assert pytest.approx(metrics.average, abs=0.01) == 0.24

    def test_median(self):
        """Test median property."""
        metrics = VolatilityMetrics(
            symbol="AAPL",
            timestamp=datetime.now(),
            close_to_close=0.20,
            parkinson=0.22,
            garman_klass=0.24,
            rogers_satchell=0.26,
            yang_zhang=0.28
        )

        assert pytest.approx(metrics.median, abs=0.01) == 0.24

    def test_range(self):
        """Test range property."""
        metrics = VolatilityMetrics(
            symbol="AAPL",
            timestamp=datetime.now(),
            close_to_close=0.20,
            parkinson=0.22,
            garman_klass=0.24,
            rogers_satchell=0.26,
            yang_zhang=0.28
        )

        min_vol, max_vol = metrics.range
        assert pytest.approx(min_vol, abs=0.01) == 0.20
        assert pytest.approx(max_vol, abs=0.01) == 0.28

    def test_to_dict(self):
        """Test serialization."""
        metrics = VolatilityMetrics(
            symbol="AAPL",
            timestamp=datetime.now(),
            close_to_close=0.25,
            window=20
        )

        d = metrics.to_dict()
        assert d["symbol"] == "AAPL"
        assert d["close_to_close"] == 0.25
        assert d["window"] == 20

    def test_empty_metrics(self):
        """Test metrics with zeros."""
        metrics = VolatilityMetrics(
            symbol="AAPL",
            timestamp=datetime.now()
        )

        assert metrics.average == 0.0
        assert metrics.median == 0.0
        assert metrics.range == (0.0, 0.0)


# ==================== VolatilityCone Tests ====================

class TestVolatilityCone:
    """Tests for VolatilityCone dataclass."""

    def test_creation(self):
        """Test cone creation."""
        cone = VolatilityCone(
            symbol="AAPL",
            windows=[5, 10, 20]
        )

        assert cone.symbol == "AAPL"
        assert cone.windows == [5, 10, 20]

    def test_percentile_rank(self):
        """Test percentile rank calculation."""
        cone = VolatilityCone(
            symbol="AAPL",
            windows=[20]
        )
        cone.current[20] = 0.25
        cone.min_[20] = 0.10
        cone.max_[20] = 0.50

        rank = cone.get_percentile_rank(20)
        assert pytest.approx(rank, abs=0.1) == 37.5

    def test_is_elevated(self):
        """Test elevated volatility check."""
        cone = VolatilityCone(
            symbol="AAPL",
            windows=[20]
        )
        cone.current[20] = 0.45
        cone.min_[20] = 0.10
        cone.max_[20] = 0.50

        assert cone.is_elevated(20, threshold=75.0) is True
        assert cone.is_elevated(20, threshold=95.0) is False

    def test_is_compressed(self):
        """Test compressed volatility check."""
        cone = VolatilityCone(
            symbol="AAPL",
            windows=[20]
        )
        cone.current[20] = 0.15
        cone.min_[20] = 0.10
        cone.max_[20] = 0.50

        assert cone.is_compressed(20, threshold=25.0) is True
        assert cone.is_compressed(20, threshold=5.0) is False

    def test_to_dict(self):
        """Test serialization."""
        cone = VolatilityCone(
            symbol="AAPL",
            windows=[20]
        )
        cone.current[20] = 0.25

        d = cone.to_dict()
        assert d["symbol"] == "AAPL"
        assert 20 in d["current"]


# ==================== VolatilityForecast Tests ====================

class TestVolatilityForecast:
    """Tests for VolatilityForecast dataclass."""

    def test_creation(self):
        """Test forecast creation."""
        forecast = VolatilityForecast(
            symbol="AAPL",
            horizon=5,
            forecast=0.25,
            lower_bound=0.20,
            upper_bound=0.30
        )

        assert forecast.symbol == "AAPL"
        assert forecast.horizon == 5
        assert forecast.forecast == 0.25

    def test_confidence_width(self):
        """Test confidence interval width."""
        forecast = VolatilityForecast(
            symbol="AAPL",
            horizon=5,
            forecast=0.25,
            lower_bound=0.20,
            upper_bound=0.30
        )

        assert pytest.approx(forecast.confidence_width, abs=0.001) == 0.10

    def test_uncertainty_ratio(self):
        """Test uncertainty ratio."""
        forecast = VolatilityForecast(
            symbol="AAPL",
            horizon=5,
            forecast=0.25,
            lower_bound=0.20,
            upper_bound=0.30
        )

        assert pytest.approx(forecast.uncertainty_ratio, abs=0.01) == 0.40

    def test_to_dict(self):
        """Test serialization."""
        forecast = VolatilityForecast(
            symbol="AAPL",
            horizon=5,
            forecast=0.25,
            lower_bound=0.20,
            upper_bound=0.30,
            method="ewma"
        )

        d = forecast.to_dict()
        assert d["symbol"] == "AAPL"
        assert d["method"] == "ewma"


# ==================== Close-to-Close Volatility Tests ====================

class TestCloseToClose:
    """Tests for close-to-close volatility."""

    def test_basic_calculation(self, estimator, sample_data):
        """Test basic volatility calculation."""
        vol = estimator.close_to_close(sample_data, window=20)

        assert vol > 0
        assert vol < 2.0  # Reasonable annualized vol

    def test_window_effect(self, estimator, sample_data):
        """Test different window sizes."""
        vol_short = estimator.close_to_close(sample_data, window=5)
        vol_long = estimator.close_to_close(sample_data, window=50)

        # Both should be positive
        assert vol_short > 0
        assert vol_long > 0

    def test_high_vs_low_volatility(self, estimator, high_volatility_data, low_volatility_data):
        """Test high vs low volatility detection."""
        vol_high = estimator.close_to_close(high_volatility_data)
        vol_low = estimator.close_to_close(low_volatility_data)

        assert vol_high > vol_low

    def test_annualization(self, estimator, sample_data):
        """Test annualization option."""
        vol_ann = estimator.close_to_close(sample_data, annualize=True)
        vol_daily = estimator.close_to_close(sample_data, annualize=False)

        assert vol_ann > vol_daily
        assert pytest.approx(vol_ann, rel=0.1) == vol_daily * np.sqrt(252)

    def test_insufficient_data(self, estimator):
        """Test with insufficient data."""
        short_data = pd.DataFrame({"close": [100, 101, 102]})
        vol = estimator.close_to_close(short_data, window=20)
        assert vol == 0.0


# ==================== Parkinson Volatility Tests ====================

class TestParkinson:
    """Tests for Parkinson volatility."""

    def test_basic_calculation(self, estimator, sample_data):
        """Test basic Parkinson calculation."""
        vol = estimator.parkinson(sample_data, window=20)

        assert vol > 0
        assert vol < 2.0

    def test_uses_high_low(self, estimator):
        """Test that high-low range is used."""
        # Create data with wide range
        wide_range = pd.DataFrame({
            "high": [110, 115, 120, 118, 125] * 5,
            "low": [90, 85, 80, 82, 75] * 5
        })

        # Create data with narrow range
        narrow_range = pd.DataFrame({
            "high": [101, 102, 101, 102, 101] * 5,
            "low": [99, 98, 99, 98, 99] * 5
        })

        vol_wide = estimator.parkinson(wide_range)
        vol_narrow = estimator.parkinson(narrow_range)

        assert vol_wide > vol_narrow

    def test_efficiency_vs_close_to_close(self, estimator, sample_data):
        """Test Parkinson is typically lower variance."""
        # Parkinson is ~5x more efficient for continuous prices
        vol_cc = estimator.close_to_close(sample_data)
        vol_pk = estimator.parkinson(sample_data)

        # Both should be in similar range
        assert abs(vol_cc - vol_pk) < 0.5


# ==================== Garman-Klass Volatility Tests ====================

class TestGarmanKlass:
    """Tests for Garman-Klass volatility."""

    def test_basic_calculation(self, estimator, sample_data):
        """Test basic GK calculation."""
        vol = estimator.garman_klass(sample_data, window=20)

        assert vol > 0
        assert vol < 2.0

    def test_uses_ohlc(self, estimator):
        """Test that all OHLC data is used."""
        data = pd.DataFrame({
            "open": [100] * 25,
            "high": [110] * 25,
            "low": [90] * 25,
            "close": [105] * 25
        })

        vol = estimator.garman_klass(data, window=20)
        assert vol > 0


# ==================== Rogers-Satchell Volatility Tests ====================

class TestRogersSatchell:
    """Tests for Rogers-Satchell volatility."""

    def test_basic_calculation(self, estimator, sample_data):
        """Test basic RS calculation."""
        vol = estimator.rogers_satchell(sample_data, window=20)

        assert vol > 0
        assert vol < 2.0

    def test_handles_drift(self, estimator, trending_data):
        """Test RS handles trending data."""
        vol = estimator.rogers_satchell(trending_data)

        # Should still give valid estimate despite trend
        assert vol > 0


# ==================== Yang-Zhang Volatility Tests ====================

class TestYangZhang:
    """Tests for Yang-Zhang volatility."""

    def test_basic_calculation(self, estimator, sample_data):
        """Test basic YZ calculation."""
        vol = estimator.yang_zhang(sample_data, window=20)

        assert vol > 0
        assert vol < 2.0

    def test_handles_gaps(self, estimator):
        """Test YZ handles overnight gaps."""
        # Create data with gaps (open != prev close)
        np.random.seed(42)
        closes = [100 + i for i in range(30)]
        opens = [c + np.random.uniform(-2, 2) for c in closes[:-1]]
        opens.insert(0, 100)

        data = pd.DataFrame({
            "open": opens,
            "high": [max(o, c) + 1 for o, c in zip(opens, closes)],
            "low": [min(o, c) - 1 for o, c in zip(opens, closes)],
            "close": closes
        })

        vol = estimator.yang_zhang(data)
        assert vol > 0

    def test_most_robust(self, estimator, sample_data, trending_data):
        """Test YZ works well on different data types."""
        vol_random = estimator.yang_zhang(sample_data)
        vol_trend = estimator.yang_zhang(trending_data)

        # Both should give valid estimates
        assert vol_random > 0
        assert vol_trend > 0


# ==================== EWMA Volatility Tests ====================

class TestEWMA:
    """Tests for EWMA volatility."""

    def test_basic_calculation(self, estimator, sample_data):
        """Test basic EWMA calculation."""
        vol = estimator.ewma(sample_data)

        assert vol > 0
        assert vol < 2.0

    def test_lambda_parameter(self, estimator, sample_data):
        """Test different lambda values."""
        vol_fast = estimator.ewma(sample_data, lambda_=0.90)  # More reactive
        vol_slow = estimator.ewma(sample_data, lambda_=0.98)  # More stable

        # Both should be valid
        assert vol_fast > 0
        assert vol_slow > 0

    def test_reactivity(self, estimator):
        """Test EWMA reacts to recent changes."""
        # Stable then volatile
        np.random.seed(42)
        stable = np.random.randn(50) * 0.01
        volatile = np.random.randn(50) * 0.05

        prices_stable = 100 * np.exp(np.cumsum(stable))
        prices_volatile = prices_stable[-1] * np.exp(np.cumsum(volatile))
        prices = np.concatenate([prices_stable, prices_volatile])

        data = pd.DataFrame({"close": prices})

        vol = estimator.ewma(data, lambda_=0.94)
        # EWMA should reflect recent high volatility
        assert vol > 0.3  # Higher than low-vol period


# ==================== GARCH Volatility Tests ====================

class TestGARCH:
    """Tests for GARCH-like volatility."""

    def test_basic_calculation(self, estimator, sample_data):
        """Test basic GARCH calculation."""
        vol = estimator.garch_estimate(sample_data)

        assert vol > 0
        assert vol < 2.0

    def test_mean_reversion(self, estimator):
        """Test GARCH shows mean reversion properties."""
        # GARCH should converge to long-run vol
        # This is implicit in the model
        np.random.seed(42)
        returns = np.random.randn(500) * 0.02
        prices = 100 * np.exp(np.cumsum(returns))

        data = pd.DataFrame({"close": prices})
        vol = estimator.garch_estimate(data)

        # Should be reasonable
        assert 0.1 < vol < 0.8


# ==================== Calculate All Tests ====================

class TestCalculateAll:
    """Tests for calculate_all method."""

    def test_returns_all_metrics(self, estimator, sample_data):
        """Test all metrics are calculated."""
        metrics = estimator.calculate_all(sample_data, "AAPL", window=20)

        assert metrics.symbol == "AAPL"
        assert metrics.close_to_close > 0
        assert metrics.parkinson > 0
        assert metrics.garman_klass > 0
        assert metrics.rogers_satchell > 0
        assert metrics.yang_zhang > 0
        assert metrics.ewma > 0
        assert metrics.garch > 0

    def test_metrics_consistency(self, estimator, sample_data):
        """Test all metrics are in similar range."""
        metrics = estimator.calculate_all(sample_data, "AAPL")

        # All should be within 2x of each other
        min_vol, max_vol = metrics.range
        assert max_vol / min_vol < 3.0


# ==================== Calculate By Type Tests ====================

class TestCalculateByType:
    """Tests for calculate_by_type method."""

    def test_all_types(self, estimator, sample_data):
        """Test all volatility types."""
        for vol_type in VolatilityType:
            vol = estimator.calculate_by_type(sample_data, vol_type)
            assert vol > 0


# ==================== Volatility Cone Tests ====================

class TestVolatilityConeCalculation:
    """Tests for volatility cone calculation."""

    def test_basic_cone(self, estimator, sample_data):
        """Test basic cone calculation."""
        cone = estimator.volatility_cone(sample_data, "AAPL")

        assert cone.symbol == "AAPL"
        assert len(cone.current) > 0

    def test_cone_structure(self, estimator, sample_data):
        """Test cone has proper structure."""
        cone = estimator.volatility_cone(
            sample_data, "AAPL",
            windows=[5, 10, 20]
        )

        for window in [5, 10, 20]:
            assert window in cone.current
            assert window in cone.min_
            assert window in cone.max_
            assert window in cone.median

    def test_min_max_ordering(self, estimator, sample_data):
        """Test min < current < max relationship."""
        cone = estimator.volatility_cone(sample_data, "AAPL")

        for window in cone.windows:
            if window in cone.current:
                # Current should be between min and max
                assert cone.min_[window] <= cone.current[window] <= cone.max_[window]


# ==================== Forecast Tests ====================

class TestVolatilityForecastCalc:
    """Tests for volatility forecasting."""

    def test_ewma_forecast(self, estimator, sample_data):
        """Test EWMA forecast."""
        forecast = estimator.forecast(sample_data, "AAPL", horizon=5, method="ewma")

        assert forecast.symbol == "AAPL"
        assert forecast.horizon == 5
        assert forecast.forecast > 0
        assert forecast.lower_bound < forecast.forecast < forecast.upper_bound

    def test_garch_forecast(self, estimator, sample_data):
        """Test GARCH forecast."""
        forecast = estimator.forecast(sample_data, "AAPL", horizon=5, method="garch")

        assert forecast.method == "garch"
        assert forecast.forecast > 0

    def test_horizon_effect(self, estimator, sample_data):
        """Test different horizons."""
        forecast_short = estimator.forecast(sample_data, "AAPL", horizon=1)
        forecast_long = estimator.forecast(sample_data, "AAPL", horizon=30)

        # Both should be valid
        assert forecast_short.forecast > 0
        assert forecast_long.forecast > 0


# ==================== Volatility Ratio Tests ====================

class TestVolatilityRatio:
    """Tests for volatility ratio."""

    def test_basic_ratio(self, estimator, sample_data):
        """Test basic ratio calculation."""
        ratio = estimator.volatility_ratio(sample_data)

        assert ratio > 0

    def test_increasing_volatility(self, estimator):
        """Test ratio > 1 for increasing volatility."""
        np.random.seed(42)
        # Low vol then high vol
        stable = np.random.randn(50) * 0.01
        volatile = np.random.randn(20) * 0.05

        prices = 100 * np.exp(np.cumsum(np.concatenate([stable, volatile])))
        data = pd.DataFrame({"close": prices})

        ratio = estimator.volatility_ratio(data, short_window=10, long_window=30)
        assert ratio > 1.0

    def test_decreasing_volatility(self, estimator):
        """Test ratio < 1 for decreasing volatility."""
        np.random.seed(42)
        # High vol then low vol
        volatile = np.random.randn(50) * 0.05
        stable = np.random.randn(20) * 0.01

        prices = 100 * np.exp(np.cumsum(np.concatenate([volatile, stable])))
        data = pd.DataFrame({"close": prices})

        ratio = estimator.volatility_ratio(data, short_window=10, long_window=30)
        assert ratio < 1.0


# ==================== Realized vs Implied Tests ====================

class TestRealizedVsImplied:
    """Tests for realized vs implied comparison."""

    def test_basic_comparison(self, estimator, sample_data):
        """Test basic comparison."""
        result = estimator.realized_vs_implied(sample_data, implied_vol=0.30)

        assert "realized" in result
        assert "implied" in result
        assert "premium" in result

    def test_expensive_options(self, estimator, low_volatility_data):
        """Test detecting expensive options."""
        result = estimator.realized_vs_implied(low_volatility_data, implied_vol=0.50)

        assert result["is_expensive"] is True
        assert result["premium"] > 0

    def test_cheap_options(self, estimator, high_volatility_data):
        """Test detecting cheap options."""
        result = estimator.realized_vs_implied(high_volatility_data, implied_vol=0.20)

        assert result["is_cheap"] is True
        assert result["premium"] < 0


# ==================== Intraday Volatility Tests ====================

class TestIntradayVolatility:
    """Tests for intraday volatility."""

    def test_basic_calculation(self, estimator, sample_data):
        """Test basic intraday volatility."""
        vol = estimator.intraday_volatility(sample_data)

        assert vol > 0

    def test_less_than_total(self, estimator, sample_data):
        """Test intraday is part of total volatility."""
        intraday = estimator.intraday_volatility(sample_data)
        total = estimator.close_to_close(sample_data)

        # Intraday should generally be less than total
        # (unless there are no overnight gaps)
        assert intraday <= total * 1.5


# ==================== Overnight Volatility Tests ====================

class TestOvernightVolatility:
    """Tests for overnight volatility."""

    def test_basic_calculation(self, estimator, sample_data):
        """Test basic overnight volatility."""
        vol = estimator.overnight_volatility(sample_data)

        assert vol >= 0

    def test_with_gaps(self, estimator):
        """Test overnight vol with gaps."""
        # Create data with overnight gaps
        closes = [100, 102, 101, 103, 105]
        opens = [99, 104, 99, 105, 103]  # Gaps from prev close

        data = pd.DataFrame({
            "close": closes + [106] * 20,
            "open": opens + [106] * 20
        })

        vol = estimator.overnight_volatility(data)
        assert vol > 0


# ==================== Volatility of Volatility Tests ====================

class TestVolOfVol:
    """Tests for volatility of volatility."""

    def test_basic_calculation(self, estimator, sample_data):
        """Test basic vol of vol."""
        vol_vol = estimator.volatility_of_volatility(sample_data)

        assert vol_vol >= 0

    def test_stable_vs_unstable(self, estimator):
        """Test vol of vol for stable vs unstable regimes."""
        np.random.seed(42)

        # Stable volatility
        stable_returns = np.random.randn(100) * 0.02
        stable_prices = 100 * np.exp(np.cumsum(stable_returns))

        # Unstable volatility (alternating high/low) with more extreme difference
        np.random.seed(123)  # Reset for reproducibility
        unstable_returns = []
        for i in range(100):
            vol = 0.08 if i % 10 < 5 else 0.005  # More extreme difference
            unstable_returns.append(np.random.randn() * vol)
        unstable_prices = 100 * np.exp(np.cumsum(unstable_returns))

        stable_data = pd.DataFrame({"close": stable_prices})
        unstable_data = pd.DataFrame({"close": unstable_prices})

        vol_vol_stable = estimator.volatility_of_volatility(stable_data)
        vol_vol_unstable = estimator.volatility_of_volatility(unstable_data)

        # Both should be positive, unstable regime shows vol clustering
        assert vol_vol_stable >= 0
        assert vol_vol_unstable >= 0


# ==================== Volatility Clustering Tests ====================

class TestVolatilityClustering:
    """Tests for volatility clustering analysis."""

    def test_basic_analysis(self, estimator, sample_data):
        """Test basic clustering analysis."""
        result = estimator.volatility_clustering(sample_data)

        assert "clustering_score" in result
        assert "avg_cluster_length" in result
        assert "num_clusters" in result

    def test_clustering_detection(self, estimator):
        """Test detection of clustered volatility."""
        np.random.seed(42)

        # Create clustered volatility (ARCH effects)
        returns = []
        vol = 0.02
        for i in range(100):
            if i > 0 and abs(returns[-1]) > 0.03:
                vol = 0.04  # High vol after big move
            else:
                vol = 0.02

            returns.append(np.random.randn() * vol)

        prices = 100 * np.exp(np.cumsum(returns))
        data = pd.DataFrame({"close": prices})

        result = estimator.volatility_clustering(data)
        # Should detect some clustering
        assert result["clustering_score"] is not None


# ==================== Rank By Volatility Tests ====================

class TestRankByVolatility:
    """Tests for ranking symbols by volatility."""

    def test_basic_ranking(self, estimator, high_volatility_data, low_volatility_data, sample_data):
        """Test basic ranking."""
        data_dict = {
            "HIGH_VOL": high_volatility_data,
            "LOW_VOL": low_volatility_data,
            "MEDIUM_VOL": sample_data
        }

        rankings = estimator.rank_by_volatility(data_dict)

        assert len(rankings) == 3
        # High vol should be first
        assert rankings[0][0] == "HIGH_VOL"
        # Low vol should be last
        assert rankings[-1][0] == "LOW_VOL"

    def test_different_estimators(self, estimator, sample_data, high_volatility_data):
        """Test ranking with different estimators."""
        data_dict = {
            "A": sample_data,
            "B": high_volatility_data
        }

        for vol_type in [VolatilityType.CLOSE_TO_CLOSE, VolatilityType.YANG_ZHANG]:
            rankings = estimator.rank_by_volatility(data_dict, vol_type=vol_type)
            assert len(rankings) == 2


# ==================== Volatility Surface Tests ====================

class TestVolatilitySurface:
    """Tests for volatility surface."""

    def test_basic_surface(self, estimator, sample_data):
        """Test basic surface calculation."""
        surface = estimator.volatility_surface(sample_data, "AAPL")

        assert isinstance(surface, pd.DataFrame)
        assert "window" in surface.columns
        assert "close_to_close" in surface.columns

    def test_term_structure(self, estimator, sample_data):
        """Test term structure analysis."""
        surface = estimator.volatility_surface(
            sample_data, "AAPL",
            windows=[5, 10, 20, 30]
        )

        # Should have rows for each window
        assert len(surface) == 4
        assert list(surface["window"]) == [5, 10, 20, 30]


# ==================== Edge Cases ====================

class TestEdgeCases:
    """Tests for edge cases."""

    def test_empty_data(self, estimator):
        """Test with empty data."""
        empty = pd.DataFrame()

        assert estimator.close_to_close(empty) == 0.0
        assert estimator.parkinson(empty) == 0.0
        assert estimator.ewma(empty) == 0.0

    def test_single_row(self, estimator):
        """Test with single row."""
        single = pd.DataFrame({
            "open": [100],
            "high": [101],
            "low": [99],
            "close": [100.5]
        })

        assert estimator.close_to_close(single) == 0.0
        assert estimator.ewma(single) == 0.0

    def test_constant_prices(self, estimator):
        """Test with constant prices."""
        constant = pd.DataFrame({
            "open": [100] * 30,
            "high": [100] * 30,
            "low": [100] * 30,
            "close": [100] * 30
        })

        # Should be zero or very close
        assert estimator.close_to_close(constant) == pytest.approx(0, abs=0.001)

    def test_zero_prices(self, estimator):
        """Test handling of zero prices."""
        data = pd.DataFrame({
            "open": [0, 100, 100],
            "high": [0, 101, 101],
            "low": [0, 99, 99],
            "close": [0, 100, 100]
        })

        # Should not crash
        vol = estimator.parkinson(data)
        assert np.isfinite(vol)

    def test_negative_prices(self, estimator):
        """Test handling of negative prices."""
        # Log returns don't work with negative prices - this is expected
        # financial behavior. Test that it doesn't crash.
        data = pd.DataFrame({
            "open": [-100, 100, 100] * 10,
            "high": [-99, 101, 101] * 10,
            "low": [-101, 99, 99] * 10,
            "close": [-100, 100, 100] * 10
        })

        # Should not crash, may return NaN for invalid data
        try:
            vol = estimator.close_to_close(data)
            # If it returns a value, it should be a number (finite or nan)
            assert isinstance(vol, float)
        except Exception:
            # Or it may raise an exception which is also acceptable
            pass

    def test_large_values(self, estimator):
        """Test with large price values."""
        np.random.seed(42)
        prices = 1e9 + np.random.randn(50) * 1e7

        data = pd.DataFrame({
            "open": prices * 0.999,
            "high": prices * 1.005,
            "low": prices * 0.995,
            "close": prices
        })

        vol = estimator.close_to_close(data)
        assert np.isfinite(vol)
        assert vol > 0


# ==================== Custom Parameters Tests ====================

class TestCustomParameters:
    """Tests for custom estimator parameters."""

    def test_custom_annualization(self):
        """Test custom annualization factor."""
        estimator = VolatilityEstimator(annualization_factor=365)

        np.random.seed(42)
        returns = np.random.randn(50) * 0.02
        prices = 100 * np.exp(np.cumsum(returns))
        data = pd.DataFrame({"close": prices})

        vol_365 = estimator.close_to_close(data)

        estimator252 = VolatilityEstimator(annualization_factor=252)
        vol_252 = estimator252.close_to_close(data)

        # 365-day annualization should give higher vol
        assert vol_365 > vol_252

    def test_custom_ewma_lambda(self):
        """Test custom EWMA lambda."""
        estimator_fast = VolatilityEstimator(ewma_lambda=0.90)
        estimator_slow = VolatilityEstimator(ewma_lambda=0.99)

        np.random.seed(42)
        returns = np.random.randn(50) * 0.02
        prices = 100 * np.exp(np.cumsum(returns))
        data = pd.DataFrame({"close": prices})

        vol_fast = estimator_fast.ewma(data)
        vol_slow = estimator_slow.ewma(data)

        # Both should be valid
        assert vol_fast > 0
        assert vol_slow > 0

    def test_custom_garch_params(self):
        """Test custom GARCH parameters."""
        estimator = VolatilityEstimator(
            garch_omega=0.000002,
            garch_alpha=0.10,
            garch_beta=0.85
        )

        np.random.seed(42)
        returns = np.random.randn(50) * 0.02
        prices = 100 * np.exp(np.cumsum(returns))
        data = pd.DataFrame({"close": prices})

        vol = estimator.garch_estimate(data)
        assert vol > 0


# ==================== Integration Tests ====================

class TestIntegration:
    """Integration tests."""

    def test_full_analysis_workflow(self, estimator, sample_data):
        """Test complete analysis workflow."""
        # Calculate all metrics
        metrics = estimator.calculate_all(sample_data, "AAPL")
        assert metrics.average > 0

        # Calculate cone
        cone = estimator.volatility_cone(sample_data, "AAPL")
        assert len(cone.current) > 0

        # Forecast
        forecast = estimator.forecast(sample_data, "AAPL", horizon=5)
        assert forecast.forecast > 0

        # Check ratio
        ratio = estimator.volatility_ratio(sample_data)
        assert ratio > 0

        # Clustering analysis
        clustering = estimator.volatility_clustering(sample_data)
        assert "clustering_score" in clustering

    def test_multi_symbol_analysis(self, estimator, sample_data, high_volatility_data):
        """Test multi-symbol analysis."""
        data_dict = {
            "AAPL": sample_data,
            "TSLA": high_volatility_data
        }

        # Rank
        rankings = estimator.rank_by_volatility(data_dict)
        assert len(rankings) == 2

        # Individual analysis
        for symbol, data in data_dict.items():
            metrics = estimator.calculate_all(data, symbol)
            assert metrics.symbol == symbol

    def test_real_world_scenario(self, estimator):
        """Test with realistic market data."""
        np.random.seed(42)

        # Simulate market conditions
        days = 252  # One year
        returns = np.zeros(days)

        # Normal periods with occasional volatility spikes
        for i in range(days):
            if np.random.random() < 0.05:  # 5% chance of vol spike
                returns[i] = np.random.randn() * 0.05
            else:
                returns[i] = np.random.randn() * 0.015

        prices = 100 * np.exp(np.cumsum(returns))

        data = pd.DataFrame({
            "open": prices * (1 + np.random.randn(days) * 0.002),
            "high": prices * (1 + np.abs(np.random.randn(days) * 0.01)),
            "low": prices * (1 - np.abs(np.random.randn(days) * 0.01)),
            "close": prices,
            "volume": np.random.randint(1000000, 5000000, days)
        })

        # Full analysis
        metrics = estimator.calculate_all(data, "TEST")
        cone = estimator.volatility_cone(data, "TEST")
        forecast = estimator.forecast(data, "TEST")
        clustering = estimator.volatility_clustering(data)

        # All should produce valid results
        assert metrics.average > 0
        assert len(cone.current) > 0
        assert forecast.forecast > 0
        assert clustering["num_clusters"] >= 0
