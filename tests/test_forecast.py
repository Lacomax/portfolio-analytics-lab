"""
Tests for Time Series Forecasting Module
========================================
Comprehensive tests for forecasting methods and utilities.
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime

from src.forecast import (
    TimeSeriesForecaster,
    ForecastResult,
    ForecastMethod,
    ForecastConfig,
    SimpleMovingAverageForecaster,
    ExponentialSmoothingForecaster,
    HoltWintersForecaster,
    RegressionForecaster,
    EnsembleForecaster,
    AutoForecaster,
)


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def simple_series() -> np.ndarray:
    """Create a simple test series."""
    return np.array([100, 102, 104, 103, 105, 107, 106, 108, 110, 109])


@pytest.fixture
def trending_series() -> np.ndarray:
    """Create a trending series."""
    return np.array([100 + i * 2 for i in range(50)])


@pytest.fixture
def seasonal_series() -> np.ndarray:
    """Create a seasonal series (weekly pattern)."""
    np.random.seed(42)
    n = 100
    trend = np.linspace(100, 120, n)
    seasonal = 5 * np.sin(2 * np.pi * np.arange(n) / 5)  # 5-day week
    noise = np.random.normal(0, 0.5, n)
    return trend + seasonal + noise


@pytest.fixture
def random_walk_series() -> np.ndarray:
    """Create a random walk series."""
    np.random.seed(42)
    returns = np.random.normal(0.001, 0.02, 100)
    prices = 100 * np.cumprod(1 + returns)
    return prices


@pytest.fixture
def pandas_series(simple_series) -> pd.Series:
    """Create a pandas Series."""
    dates = pd.date_range(start='2023-01-01', periods=len(simple_series), freq='D')
    return pd.Series(simple_series, index=dates)


@pytest.fixture
def default_config() -> ForecastConfig:
    """Create default forecast config."""
    return ForecastConfig()


# =============================================================================
# ForecastConfig Tests
# =============================================================================

class TestForecastConfig:
    """Tests for ForecastConfig."""

    def test_default_config(self):
        """Test default configuration values."""
        config = ForecastConfig()
        assert config.method == ForecastMethod.EMA
        assert config.horizon == 10
        assert config.confidence_level == 0.95
        assert config.window == 20
        assert config.alpha == 0.3

    def test_custom_config(self):
        """Test custom configuration."""
        config = ForecastConfig(
            method=ForecastMethod.HOLT_WINTERS,
            horizon=20,
            alpha=0.5,
            beta=0.2,
            gamma=0.15,
        )
        assert config.method == ForecastMethod.HOLT_WINTERS
        assert config.horizon == 20
        assert config.alpha == 0.5
        assert config.beta == 0.2
        assert config.gamma == 0.15


# =============================================================================
# ForecastResult Tests
# =============================================================================

class TestForecastResult:
    """Tests for ForecastResult."""

    def test_result_creation(self):
        """Test creating a forecast result."""
        result = ForecastResult(
            method=ForecastMethod.EMA,
            point_forecast=np.array([105, 106, 107]),
            lower_bound=np.array([103, 104, 105]),
            upper_bound=np.array([107, 108, 109]),
            confidence_level=0.95,
            horizon=3,
        )
        assert result.method == ForecastMethod.EMA
        assert result.horizon == 3
        assert len(result.point_forecast) == 3

    def test_mean_forecast(self):
        """Test mean forecast calculation."""
        result = ForecastResult(
            method=ForecastMethod.EMA,
            point_forecast=np.array([100, 110, 120]),
            lower_bound=np.array([90, 100, 110]),
            upper_bound=np.array([110, 120, 130]),
            confidence_level=0.95,
            horizon=3,
        )
        assert result.mean_forecast == 110.0

    def test_final_forecast(self):
        """Test final forecast value."""
        result = ForecastResult(
            method=ForecastMethod.EMA,
            point_forecast=np.array([100, 105, 110]),
            lower_bound=np.array([90, 95, 100]),
            upper_bound=np.array([110, 115, 120]),
            confidence_level=0.95,
            horizon=3,
        )
        assert result.final_forecast == 110.0

    def test_forecast_range(self):
        """Test forecast range."""
        result = ForecastResult(
            method=ForecastMethod.EMA,
            point_forecast=np.array([100, 95, 110]),
            lower_bound=np.array([90, 85, 100]),
            upper_bound=np.array([110, 105, 120]),
            confidence_level=0.95,
            horizon=3,
        )
        assert result.forecast_range == (95.0, 110.0)

    def test_direction_up(self):
        """Test upward direction detection."""
        result = ForecastResult(
            method=ForecastMethod.EMA,
            point_forecast=np.array([100, 105, 110]),
            lower_bound=np.array([90, 95, 100]),
            upper_bound=np.array([110, 115, 120]),
            confidence_level=0.95,
            horizon=3,
        )
        assert result.direction == "up"

    def test_direction_down(self):
        """Test downward direction detection."""
        result = ForecastResult(
            method=ForecastMethod.EMA,
            point_forecast=np.array([110, 105, 100]),
            lower_bound=np.array([100, 95, 90]),
            upper_bound=np.array([120, 115, 110]),
            confidence_level=0.95,
            horizon=3,
        )
        assert result.direction == "down"

    def test_direction_flat(self):
        """Test flat direction detection."""
        result = ForecastResult(
            method=ForecastMethod.EMA,
            point_forecast=np.array([100, 100, 100]),
            lower_bound=np.array([90, 90, 90]),
            upper_bound=np.array([110, 110, 110]),
            confidence_level=0.95,
            horizon=3,
        )
        assert result.direction == "flat"

    def test_to_dict(self):
        """Test conversion to dictionary."""
        result = ForecastResult(
            method=ForecastMethod.EMA,
            point_forecast=np.array([100, 105, 110]),
            lower_bound=np.array([90, 95, 100]),
            upper_bound=np.array([110, 115, 120]),
            confidence_level=0.95,
            horizon=3,
            metrics={"rmse": 1.5, "mae": 1.2},
        )
        d = result.to_dict()
        assert "method" in d
        assert d["method"] == "exponential_smoothing"
        assert "horizon" in d
        assert "point_forecast" in d
        assert "metrics" in d
        assert d["metrics"]["rmse"] == 1.5

    def test_to_dataframe(self):
        """Test conversion to DataFrame."""
        result = ForecastResult(
            method=ForecastMethod.EMA,
            point_forecast=np.array([100, 105, 110]),
            lower_bound=np.array([90, 95, 100]),
            upper_bound=np.array([110, 115, 120]),
            confidence_level=0.95,
            horizon=3,
        )
        df = result.to_dataframe()
        assert isinstance(df, pd.DataFrame)
        assert "forecast" in df.columns
        assert "lower" in df.columns
        assert "upper" in df.columns
        assert len(df) == 3


# =============================================================================
# SimpleMovingAverageForecaster Tests
# =============================================================================

class TestSimpleMovingAverageForecaster:
    """Tests for SMA Forecaster."""

    def test_creation(self):
        """Test forecaster creation."""
        forecaster = SimpleMovingAverageForecaster()
        assert forecaster is not None
        assert not forecaster._fitted

    def test_fit(self, simple_series):
        """Test fitting the model."""
        forecaster = SimpleMovingAverageForecaster()
        result = forecaster.fit(simple_series)
        assert result is forecaster  # Fluent interface
        assert forecaster._fitted

    def test_predict_without_fit_raises(self):
        """Test prediction without fitting raises error."""
        forecaster = SimpleMovingAverageForecaster()
        with pytest.raises(ValueError, match="not fitted"):
            forecaster.predict()

    def test_predict(self, simple_series):
        """Test prediction."""
        forecaster = SimpleMovingAverageForecaster()
        forecaster.fit(simple_series)
        result = forecaster.predict(5)

        assert isinstance(result, ForecastResult)
        assert result.method == ForecastMethod.SMA
        assert len(result.point_forecast) == 5

    def test_predict_constant_forecast(self, simple_series):
        """Test SMA produces constant forecast."""
        forecaster = SimpleMovingAverageForecaster()
        forecaster.fit(simple_series)
        result = forecaster.predict(5)

        # All forecasts should be the same (SMA value)
        assert np.allclose(result.point_forecast, result.point_forecast[0])

    def test_fit_predict(self, simple_series):
        """Test fit_predict method."""
        forecaster = SimpleMovingAverageForecaster()
        result = forecaster.fit_predict(simple_series, 5)

        assert isinstance(result, ForecastResult)
        assert len(result.point_forecast) == 5

    def test_with_pandas_series(self, pandas_series):
        """Test with pandas Series input."""
        forecaster = SimpleMovingAverageForecaster()
        result = forecaster.fit_predict(pandas_series, 5)
        assert len(result.point_forecast) == 5

    def test_custom_window(self, trending_series):
        """Test with custom window size."""
        config = ForecastConfig(window=5)
        forecaster = SimpleMovingAverageForecaster(config)
        result = forecaster.fit_predict(trending_series, 5)

        # SMA of last 5 values
        expected = np.mean(trending_series[-5:])
        assert np.isclose(result.point_forecast[0], expected)

    def test_metrics_calculated(self, simple_series):
        """Test that metrics are calculated."""
        forecaster = SimpleMovingAverageForecaster()
        result = forecaster.fit_predict(simple_series, 5)

        assert "mae" in result.metrics
        assert "rmse" in result.metrics
        assert "mape" in result.metrics


# =============================================================================
# ExponentialSmoothingForecaster Tests
# =============================================================================

class TestExponentialSmoothingForecaster:
    """Tests for Exponential Smoothing Forecaster."""

    def test_single_ema_creation(self):
        """Test single EMA creation."""
        forecaster = ExponentialSmoothingForecaster()
        assert not forecaster.double

    def test_double_ema_creation(self):
        """Test double EMA creation."""
        forecaster = ExponentialSmoothingForecaster(double=True)
        assert forecaster.double

    def test_fit(self, simple_series):
        """Test fitting."""
        forecaster = ExponentialSmoothingForecaster()
        forecaster.fit(simple_series)
        assert forecaster._fitted

    def test_single_ema_predict(self, simple_series):
        """Test single EMA prediction."""
        forecaster = ExponentialSmoothingForecaster()
        result = forecaster.fit_predict(simple_series, 5)

        assert result.method == ForecastMethod.EMA
        assert len(result.point_forecast) == 5
        # Single EMA produces flat forecast
        assert np.allclose(result.point_forecast, result.point_forecast[0])

    def test_double_ema_predict(self, trending_series):
        """Test double EMA prediction on trending data."""
        forecaster = ExponentialSmoothingForecaster(double=True)
        result = forecaster.fit_predict(trending_series, 5)

        assert result.method == ForecastMethod.DOUBLE_EMA
        # Double EMA should capture trend
        assert result.point_forecast[-1] > result.point_forecast[0]

    def test_custom_alpha(self, simple_series):
        """Test with custom alpha."""
        config = ForecastConfig(alpha=0.5)
        forecaster = ExponentialSmoothingForecaster(config)
        result = forecaster.fit_predict(simple_series, 5)
        assert result is not None

    def test_confidence_intervals(self, simple_series):
        """Test confidence intervals are calculated."""
        forecaster = ExponentialSmoothingForecaster()
        result = forecaster.fit_predict(simple_series, 5)

        assert len(result.lower_bound) == 5
        assert len(result.upper_bound) == 5
        # Lower should be below point forecast
        assert np.all(result.lower_bound <= result.point_forecast)
        # Upper should be above point forecast
        assert np.all(result.upper_bound >= result.point_forecast)


# =============================================================================
# HoltWintersForecaster Tests
# =============================================================================

class TestHoltWintersForecaster:
    """Tests for Holt-Winters Forecaster."""

    def test_creation(self):
        """Test forecaster creation."""
        forecaster = HoltWintersForecaster()
        assert forecaster is not None

    def test_fit_with_seasonal_data(self, seasonal_series):
        """Test fitting with seasonal data."""
        forecaster = HoltWintersForecaster()
        forecaster.fit(seasonal_series)
        assert forecaster._fitted

    def test_predict_with_seasonal_data(self, seasonal_series):
        """Test prediction with seasonal data."""
        forecaster = HoltWintersForecaster()
        result = forecaster.fit_predict(seasonal_series, 10)

        assert result.method == ForecastMethod.HOLT_WINTERS
        assert len(result.point_forecast) == 10

    def test_fallback_for_short_series(self, simple_series):
        """Test fallback to double EMA for short series."""
        config = ForecastConfig(seasonal_period=20)  # Need 40 points
        forecaster = HoltWintersForecaster(config)
        result = forecaster.fit_predict(simple_series, 5)

        # Should fall back to double EMA
        assert len(result.point_forecast) == 5

    def test_seasonal_pattern_captured(self, seasonal_series):
        """Test that seasonal pattern is captured."""
        forecaster = HoltWintersForecaster()
        result = forecaster.fit_predict(seasonal_series, 10)

        # Forecast should vary (not constant) due to seasonality
        forecast_range = result.point_forecast.max() - result.point_forecast.min()
        assert forecast_range > 0.1  # Some variation


# =============================================================================
# RegressionForecaster Tests
# =============================================================================

class TestRegressionForecaster:
    """Tests for Regression Forecaster."""

    def test_creation(self):
        """Test forecaster creation."""
        forecaster = RegressionForecaster()
        assert forecaster is not None

    def test_linear_regression(self, trending_series):
        """Test linear regression on trending data."""
        config = ForecastConfig(polynomial_degree=1)
        forecaster = RegressionForecaster(config)
        result = forecaster.fit_predict(trending_series, 5)

        assert result.method == ForecastMethod.LINEAR
        # Should continue the trend
        assert result.point_forecast[-1] > result.point_forecast[0]

    def test_polynomial_regression(self, trending_series):
        """Test polynomial regression."""
        config = ForecastConfig(polynomial_degree=2)
        forecaster = RegressionForecaster(config)
        result = forecaster.fit_predict(trending_series, 5)

        assert result.method == ForecastMethod.POLYNOMIAL
        assert len(result.point_forecast) == 5

    def test_linear_captures_trend(self, trending_series):
        """Test that linear regression captures linear trend."""
        config = ForecastConfig(polynomial_degree=1)
        forecaster = RegressionForecaster(config)
        result = forecaster.fit_predict(trending_series, 5)

        # The trend is +2 per period, forecast should continue
        expected_start = trending_series[-1] + 2  # Next value
        assert np.isclose(result.point_forecast[0], expected_start, rtol=0.1)

    def test_fitted_values(self, simple_series):
        """Test fitted values are stored."""
        forecaster = RegressionForecaster()
        result = forecaster.fit_predict(simple_series, 5)

        assert result.fitted_values is not None
        assert len(result.fitted_values) == len(simple_series)


# =============================================================================
# EnsembleForecaster Tests
# =============================================================================

class TestEnsembleForecaster:
    """Tests for Ensemble Forecaster."""

    def test_creation(self):
        """Test ensemble creation."""
        forecaster = EnsembleForecaster()
        assert forecaster is not None
        assert len(forecaster.methods) == 3  # Default methods

    def test_custom_methods(self):
        """Test with custom methods."""
        methods = [ForecastMethod.SMA, ForecastMethod.EMA]
        forecaster = EnsembleForecaster(methods=methods)
        assert len(forecaster.methods) == 2

    def test_custom_weights(self):
        """Test with custom weights."""
        methods = [ForecastMethod.SMA, ForecastMethod.EMA]
        weights = [0.7, 0.3]
        forecaster = EnsembleForecaster(methods=methods, weights=weights)
        assert forecaster.weights == [0.7, 0.3]

    def test_fit(self, simple_series):
        """Test fitting all models."""
        forecaster = EnsembleForecaster()
        forecaster.fit(simple_series)
        assert forecaster._fitted
        assert len(forecaster._forecasters) == len(forecaster.methods)

    def test_predict(self, simple_series):
        """Test ensemble prediction."""
        forecaster = EnsembleForecaster()
        result = forecaster.fit_predict(simple_series, 5)

        assert result.method == ForecastMethod.ENSEMBLE
        assert len(result.point_forecast) == 5

    def test_weighted_average(self, trending_series):
        """Test that prediction is weighted average."""
        methods = [ForecastMethod.SMA, ForecastMethod.LINEAR]
        weights = [0.5, 0.5]
        forecaster = EnsembleForecaster(methods=methods, weights=weights)
        result = forecaster.fit_predict(trending_series, 5)

        # Get individual forecasts
        sma = SimpleMovingAverageForecaster().fit_predict(trending_series, 5)
        linear = RegressionForecaster().fit_predict(trending_series, 5)

        expected = 0.5 * sma.point_forecast + 0.5 * linear.point_forecast
        np.testing.assert_array_almost_equal(result.point_forecast, expected)


# =============================================================================
# AutoForecaster Tests
# =============================================================================

class TestAutoForecaster:
    """Tests for Auto Forecaster."""

    def test_creation(self):
        """Test auto forecaster creation."""
        forecaster = AutoForecaster()
        assert forecaster is not None

    def test_fit_selects_method(self, trending_series):
        """Test that fit selects best method."""
        forecaster = AutoForecaster()
        forecaster.fit(trending_series)

        assert forecaster._fitted
        assert forecaster.selected_method is not None

    def test_predict(self, trending_series):
        """Test prediction."""
        forecaster = AutoForecaster()
        result = forecaster.fit_predict(trending_series, 5)

        assert result.method == ForecastMethod.AUTO
        assert len(result.point_forecast) == 5
        assert "selected_method" in result.metrics

    def test_short_series(self, simple_series):
        """Test with short series."""
        forecaster = AutoForecaster()
        result = forecaster.fit_predict(simple_series, 5)

        assert result is not None
        assert len(result.point_forecast) == 5

    def test_selected_method_property(self, trending_series):
        """Test selected_method property."""
        forecaster = AutoForecaster()
        forecaster.fit(trending_series)

        method = forecaster.selected_method
        assert method in list(ForecastMethod)


# =============================================================================
# Integration Tests
# =============================================================================

class TestIntegration:
    """Integration tests for forecasting module."""

    def test_all_methods_work(self, simple_series):
        """Test all forecasting methods work."""
        methods = [
            SimpleMovingAverageForecaster(),
            ExponentialSmoothingForecaster(double=False),
            ExponentialSmoothingForecaster(double=True),
            RegressionForecaster(),
            EnsembleForecaster(),
            AutoForecaster(),
        ]

        for forecaster in methods:
            result = forecaster.fit_predict(simple_series, 5)
            assert result is not None
            assert len(result.point_forecast) == 5

    def test_holt_winters_with_enough_data(self, seasonal_series):
        """Test Holt-Winters with sufficient data."""
        forecaster = HoltWintersForecaster()
        result = forecaster.fit_predict(seasonal_series, 10)
        assert len(result.point_forecast) == 10

    def test_forecast_comparison(self, trending_series):
        """Test comparing different forecast methods."""
        results = {}

        config = ForecastConfig(polynomial_degree=1)  # Linear regression
        for method_class in [SimpleMovingAverageForecaster,
                              lambda: ExponentialSmoothingForecaster(double=True),
                              lambda: RegressionForecaster(config)]:
            forecaster = method_class() if callable(method_class) else method_class()
            result = forecaster.fit_predict(trending_series, 5)
            results[result.method.value] = result

        # All should have forecasts
        assert len(results) == 3

        # Linear should best capture the trend
        linear_dir = results["linear_regression"].direction
        assert linear_dir == "up"

    def test_with_real_like_data(self, random_walk_series):
        """Test with realistic price data."""
        forecaster = AutoForecaster()
        result = forecaster.fit_predict(random_walk_series, 10)

        assert result is not None
        assert len(result.point_forecast) == 10
        # Forecast should be in reasonable range
        assert result.point_forecast[0] > 0


# =============================================================================
# Edge Cases
# =============================================================================

class TestEdgeCases:
    """Test edge cases and error handling."""

    def test_empty_series(self):
        """Test with empty series."""
        forecaster = SimpleMovingAverageForecaster()
        forecaster.fit(np.array([]))
        # Should handle gracefully
        result = forecaster.predict(5)
        assert len(result.point_forecast) == 5

    def test_single_value_series(self):
        """Test with single value."""
        forecaster = SimpleMovingAverageForecaster()
        result = forecaster.fit_predict(np.array([100.0]), 5)
        assert len(result.point_forecast) == 5
        assert np.all(result.point_forecast == 100.0)

    def test_constant_series(self):
        """Test with constant series."""
        series = np.array([100.0] * 20)
        forecaster = SimpleMovingAverageForecaster()
        result = forecaster.fit_predict(series, 5)

        # Forecast should be the constant value
        assert np.allclose(result.point_forecast, 100.0)

    def test_negative_values(self):
        """Test with negative values."""
        series = np.array([-10, -5, 0, 5, 10])
        forecaster = RegressionForecaster()
        result = forecaster.fit_predict(series, 5)

        # Should handle negative values
        assert len(result.point_forecast) == 5

    def test_very_large_values(self):
        """Test with very large values."""
        series = np.array([1e10, 1.1e10, 1.2e10, 1.15e10, 1.25e10])
        forecaster = SimpleMovingAverageForecaster()
        result = forecaster.fit_predict(series, 5)

        assert not np.any(np.isnan(result.point_forecast))

    def test_very_small_values(self):
        """Test with very small values."""
        series = np.array([1e-10, 1.1e-10, 1.2e-10, 1.15e-10, 1.25e-10])
        forecaster = SimpleMovingAverageForecaster()
        result = forecaster.fit_predict(series, 5)

        assert not np.any(np.isnan(result.point_forecast))

    def test_zero_horizon(self):
        """Test with zero horizon defaults to config horizon."""
        config = ForecastConfig(horizon=5)
        forecaster = SimpleMovingAverageForecaster(config)
        forecaster.fit(np.array([100, 105, 110]))
        # When 0 is passed, it should use config.horizon (or handle gracefully)
        result = forecaster.predict()  # Use default
        assert len(result.point_forecast) == 5

    def test_large_horizon(self):
        """Test with large horizon."""
        series = np.array([100, 102, 104, 103, 105])
        forecaster = SimpleMovingAverageForecaster()
        result = forecaster.fit_predict(series, 100)

        assert len(result.point_forecast) == 100
        # Confidence intervals should widen
        interval_start = result.upper_bound[0] - result.lower_bound[0]
        interval_end = result.upper_bound[-1] - result.lower_bound[-1]
        assert interval_end > interval_start

    def test_nan_in_series(self):
        """Test handling of NaN values."""
        series = np.array([100, 102, np.nan, 105, 107])
        forecaster = SimpleMovingAverageForecaster()
        # Should handle NaN somehow (may produce NaN forecast)
        forecaster.fit(series)

    def test_inf_in_series(self):
        """Test handling of infinity values."""
        series = np.array([100, 102, np.inf, 105, 107])
        forecaster = SimpleMovingAverageForecaster()
        forecaster.fit(series)


# =============================================================================
# Metrics Tests
# =============================================================================

class TestMetrics:
    """Test forecast accuracy metrics."""

    def test_mae_calculation(self, simple_series):
        """Test MAE is calculated correctly."""
        forecaster = SimpleMovingAverageForecaster()
        result = forecaster.fit_predict(simple_series, 5)

        assert "mae" in result.metrics
        assert result.metrics["mae"] >= 0

    def test_rmse_calculation(self, simple_series):
        """Test RMSE is calculated correctly."""
        forecaster = SimpleMovingAverageForecaster()
        result = forecaster.fit_predict(simple_series, 5)

        assert "rmse" in result.metrics
        assert result.metrics["rmse"] >= 0
        # RMSE >= MAE always
        assert result.metrics["rmse"] >= result.metrics["mae"]

    def test_mape_calculation(self, simple_series):
        """Test MAPE is calculated correctly."""
        forecaster = SimpleMovingAverageForecaster()
        result = forecaster.fit_predict(simple_series, 5)

        assert "mape" in result.metrics
        assert result.metrics["mape"] >= 0

    def test_smape_calculation(self, simple_series):
        """Test SMAPE is calculated correctly."""
        forecaster = SimpleMovingAverageForecaster()
        result = forecaster.fit_predict(simple_series, 5)

        assert "smape" in result.metrics
        assert 0 <= result.metrics["smape"] <= 200  # SMAPE is 0-200%

    def test_perfect_fit_metrics(self):
        """Test metrics when fit is perfect."""
        # Constant series - SMA should fit perfectly
        series = np.array([100.0] * 20)
        config = ForecastConfig(window=5)
        forecaster = SimpleMovingAverageForecaster(config)
        result = forecaster.fit_predict(series, 5)

        # All metrics should be very small
        assert result.metrics["mae"] < 0.01
        assert result.metrics["rmse"] < 0.01
