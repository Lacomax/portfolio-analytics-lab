"""
Time Series Forecasting Implementation
======================================
Statistical forecasting methods for trading applications.

Implements:
- Simple Moving Average (SMA) extrapolation
- Exponential Smoothing (Single, Double, Triple)
- Holt-Winters seasonal method
- Linear and Polynomial Regression
- Differencing for non-stationary series
- Ensemble forecasting with multiple methods
- Confidence interval estimation
"""

import numpy as np
import pandas as pd
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Union, Tuple, Any
from datetime import datetime, timedelta
from enum import Enum
from abc import ABC, abstractmethod
import logging

logger = logging.getLogger(__name__)


class ForecastMethod(Enum):
    """Available forecasting methods."""
    SMA = "simple_moving_average"
    EMA = "exponential_smoothing"
    DOUBLE_EMA = "double_exponential_smoothing"
    HOLT_WINTERS = "holt_winters"
    LINEAR = "linear_regression"
    POLYNOMIAL = "polynomial_regression"
    DRIFT = "drift"
    NAIVE = "naive"
    SEASONAL_NAIVE = "seasonal_naive"
    ENSEMBLE = "ensemble"
    AUTO = "auto"


@dataclass
class ForecastConfig:
    """Configuration for forecasting."""
    method: ForecastMethod = ForecastMethod.EMA
    horizon: int = 10  # Number of periods to forecast
    confidence_level: float = 0.95  # For confidence intervals
    window: int = 20  # Lookback window for SMA/EMA
    alpha: float = 0.3  # Smoothing factor for EMA
    beta: float = 0.1  # Trend smoothing for Holt
    gamma: float = 0.1  # Seasonal smoothing for Holt-Winters
    seasonal_period: int = 5  # Trading week = 5 days
    polynomial_degree: int = 2  # For polynomial regression
    difference_order: int = 0  # Differencing for non-stationarity


@dataclass
class ForecastResult:
    """Result of a forecast."""
    method: ForecastMethod
    point_forecast: np.ndarray
    lower_bound: np.ndarray
    upper_bound: np.ndarray
    confidence_level: float
    horizon: int
    fitted_values: Optional[np.ndarray] = None
    residuals: Optional[np.ndarray] = None
    metrics: Dict[str, float] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)

    @property
    def mean_forecast(self) -> float:
        """Mean of point forecasts."""
        return float(np.mean(self.point_forecast))

    @property
    def final_forecast(self) -> float:
        """Final forecasted value."""
        return float(self.point_forecast[-1])

    @property
    def forecast_range(self) -> Tuple[float, float]:
        """Range of forecasted values."""
        return float(np.min(self.point_forecast)), float(np.max(self.point_forecast))

    @property
    def direction(self) -> str:
        """Forecast direction: up, down, or flat."""
        if len(self.point_forecast) < 2:
            return "flat"
        change = self.point_forecast[-1] - self.point_forecast[0]
        if change > 0.001:
            return "up"
        elif change < -0.001:
            return "down"
        return "flat"

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "method": self.method.value,
            "horizon": self.horizon,
            "point_forecast": self.point_forecast.tolist(),
            "lower_bound": self.lower_bound.tolist(),
            "upper_bound": self.upper_bound.tolist(),
            "confidence_level": self.confidence_level,
            "mean_forecast": self.mean_forecast,
            "final_forecast": self.final_forecast,
            "direction": self.direction,
            "metrics": self.metrics,
            "timestamp": self.timestamp.isoformat(),
        }

    def to_dataframe(self) -> pd.DataFrame:
        """Convert to DataFrame."""
        return pd.DataFrame({
            "forecast": self.point_forecast,
            "lower": self.lower_bound,
            "upper": self.upper_bound,
        })


class TimeSeriesForecaster(ABC):
    """Base class for time series forecasters."""

    def __init__(self, config: Optional[ForecastConfig] = None):
        self.config = config or ForecastConfig()
        self._fitted = False
        self._last_series: Optional[np.ndarray] = None

    @abstractmethod
    def fit(self, series: Union[pd.Series, np.ndarray]) -> 'TimeSeriesForecaster':
        """Fit the model to the time series."""
        pass

    @abstractmethod
    def predict(self, horizon: Optional[int] = None) -> ForecastResult:
        """Generate forecasts."""
        pass

    def fit_predict(
        self,
        series: Union[pd.Series, np.ndarray],
        horizon: Optional[int] = None
    ) -> ForecastResult:
        """Fit and predict in one step."""
        self.fit(series)
        return self.predict(horizon)

    def _to_array(self, series: Union[pd.Series, np.ndarray]) -> np.ndarray:
        """Convert to numpy array."""
        if isinstance(series, pd.Series):
            return series.values.astype(float)
        return np.array(series, dtype=float)

    def _calculate_confidence_interval(
        self,
        point_forecast: np.ndarray,
        residuals: np.ndarray,
        confidence_level: float
    ) -> Tuple[np.ndarray, np.ndarray]:
        """Calculate confidence intervals from residuals."""
        if len(residuals) < 2:
            std = 0.01 * np.abs(point_forecast).mean()
        else:
            std = np.std(residuals)

        # z-score for confidence level
        from scipy import stats as scipy_stats
        try:
            z = scipy_stats.norm.ppf((1 + confidence_level) / 2)
        except ImportError:
            # Approximate z-scores for common confidence levels
            z_map = {0.90: 1.645, 0.95: 1.96, 0.99: 2.576}
            z = z_map.get(confidence_level, 1.96)

        # Widen intervals for longer horizons
        horizon_factors = np.sqrt(np.arange(1, len(point_forecast) + 1))

        margin = z * std * horizon_factors
        return point_forecast - margin, point_forecast + margin

    def _calculate_metrics(
        self,
        actual: np.ndarray,
        fitted: np.ndarray
    ) -> Dict[str, float]:
        """Calculate forecast accuracy metrics."""
        residuals = actual - fitted
        n = len(actual)

        if n == 0:
            return {}

        mae = float(np.mean(np.abs(residuals)))
        mse = float(np.mean(residuals ** 2))
        rmse = float(np.sqrt(mse))

        # MAPE (handle zeros)
        mask = actual != 0
        if np.any(mask):
            mape = float(np.mean(np.abs(residuals[mask] / actual[mask])) * 100)
        else:
            mape = 0.0

        # Symmetric MAPE
        denom = (np.abs(actual) + np.abs(fitted)) / 2
        mask = denom != 0
        if np.any(mask):
            smape = float(np.mean(np.abs(residuals[mask]) / denom[mask]) * 100)
        else:
            smape = 0.0

        return {
            "mae": mae,
            "mse": mse,
            "rmse": rmse,
            "mape": mape,
            "smape": smape,
        }


class SimpleMovingAverageForecaster(TimeSeriesForecaster):
    """Forecast using Simple Moving Average."""

    def fit(self, series: Union[pd.Series, np.ndarray]) -> 'SimpleMovingAverageForecaster':
        """Fit SMA model."""
        self._last_series = self._to_array(series)
        self._fitted = True
        return self

    def predict(self, horizon: Optional[int] = None) -> ForecastResult:
        """Generate SMA forecast."""
        if not self._fitted:
            raise ValueError("Model not fitted. Call fit() first.")

        h = horizon or self.config.horizon
        series = self._last_series
        window = min(self.config.window, len(series))

        # Calculate SMA of last window values
        sma_value = np.mean(series[-window:])

        # Point forecast is constant SMA value
        point_forecast = np.full(h, sma_value)

        # Calculate fitted values for metrics
        fitted = np.array([
            np.mean(series[max(0, i-window+1):i+1])
            for i in range(len(series))
        ])
        residuals = series - fitted

        # Confidence intervals
        lower, upper = self._calculate_confidence_interval(
            point_forecast, residuals, self.config.confidence_level
        )

        metrics = self._calculate_metrics(series, fitted)

        return ForecastResult(
            method=ForecastMethod.SMA,
            point_forecast=point_forecast,
            lower_bound=lower,
            upper_bound=upper,
            confidence_level=self.config.confidence_level,
            horizon=h,
            fitted_values=fitted,
            residuals=residuals,
            metrics=metrics,
        )


class ExponentialSmoothingForecaster(TimeSeriesForecaster):
    """Forecast using Exponential Smoothing (Single or Double)."""

    def __init__(self, config: Optional[ForecastConfig] = None, double: bool = False):
        super().__init__(config)
        self.double = double
        self._level: float = 0.0
        self._trend: float = 0.0

    def fit(self, series: Union[pd.Series, np.ndarray]) -> 'ExponentialSmoothingForecaster':
        """Fit exponential smoothing model."""
        self._last_series = self._to_array(series)
        self._fit_model()
        self._fitted = True
        return self

    def _fit_model(self):
        """Fit the exponential smoothing model."""
        series = self._last_series
        alpha = self.config.alpha
        beta = self.config.beta

        n = len(series)
        if n == 0:
            return

        # Initialize
        self._level = series[0]
        if self.double and n > 1:
            self._trend = series[1] - series[0]
        else:
            self._trend = 0.0

        self._fitted_values = np.zeros(n)
        self._fitted_values[0] = self._level

        # Fit using exponential smoothing equations
        for t in range(1, n):
            prev_level = self._level
            prev_trend = self._trend

            if self.double:
                # Double exponential smoothing (Holt's method)
                self._level = alpha * series[t] + (1 - alpha) * (prev_level + prev_trend)
                self._trend = beta * (self._level - prev_level) + (1 - beta) * prev_trend
                self._fitted_values[t] = self._level + self._trend
            else:
                # Single exponential smoothing
                self._level = alpha * series[t] + (1 - alpha) * prev_level
                self._fitted_values[t] = self._level

    def predict(self, horizon: Optional[int] = None) -> ForecastResult:
        """Generate exponential smoothing forecast."""
        if not self._fitted:
            raise ValueError("Model not fitted. Call fit() first.")

        h = horizon or self.config.horizon
        series = self._last_series

        # Generate forecasts
        point_forecast = np.zeros(h)
        for i in range(h):
            if self.double:
                point_forecast[i] = self._level + (i + 1) * self._trend
            else:
                point_forecast[i] = self._level

        # Calculate residuals
        residuals = series - self._fitted_values

        # Confidence intervals
        lower, upper = self._calculate_confidence_interval(
            point_forecast, residuals, self.config.confidence_level
        )

        metrics = self._calculate_metrics(series, self._fitted_values)

        method = ForecastMethod.DOUBLE_EMA if self.double else ForecastMethod.EMA

        return ForecastResult(
            method=method,
            point_forecast=point_forecast,
            lower_bound=lower,
            upper_bound=upper,
            confidence_level=self.config.confidence_level,
            horizon=h,
            fitted_values=self._fitted_values,
            residuals=residuals,
            metrics=metrics,
        )


class HoltWintersForecaster(TimeSeriesForecaster):
    """Forecast using Holt-Winters (Triple Exponential Smoothing)."""

    def fit(self, series: Union[pd.Series, np.ndarray]) -> 'HoltWintersForecaster':
        """Fit Holt-Winters model."""
        self._last_series = self._to_array(series)
        self._fit_model()
        self._fitted = True
        return self

    def _fit_model(self):
        """Fit the Holt-Winters model."""
        series = self._last_series
        alpha = self.config.alpha
        beta = self.config.beta
        gamma = self.config.gamma
        m = self.config.seasonal_period

        n = len(series)
        if n < m * 2:
            # Not enough data for seasonal model, fall back to double EMA
            self._use_seasonal = False
            ema = ExponentialSmoothingForecaster(self.config, double=True)
            ema.fit(series)
            self._fallback = ema
            return

        self._use_seasonal = True

        # Initialize components
        # Level: average of first season
        self._level = np.mean(series[:m])

        # Trend: average change between first two seasons
        self._trend = np.mean((series[m:2*m] - series[:m]) / m)

        # Seasonal: ratio of first season values to level
        self._seasonal = np.zeros(m)
        for i in range(m):
            self._seasonal[i] = series[i] / self._level if self._level != 0 else 1.0

        # Fit model
        self._fitted_values = np.zeros(n)
        levels = np.zeros(n)
        trends = np.zeros(n)
        seasonals = np.zeros(n)

        for t in range(n):
            prev_level = self._level
            prev_trend = self._trend
            s_idx = t % m

            # Multiplicative seasonality
            if self._seasonal[s_idx] != 0:
                self._level = alpha * (series[t] / self._seasonal[s_idx]) + (1 - alpha) * (prev_level + prev_trend)
            else:
                self._level = alpha * series[t] + (1 - alpha) * (prev_level + prev_trend)

            self._trend = beta * (self._level - prev_level) + (1 - beta) * prev_trend

            if self._level != 0:
                self._seasonal[s_idx] = gamma * (series[t] / self._level) + (1 - gamma) * self._seasonal[s_idx]

            self._fitted_values[t] = (prev_level + prev_trend) * self._seasonal[s_idx]
            levels[t] = self._level
            trends[t] = self._trend
            seasonals[t] = self._seasonal[s_idx]

        self._levels = levels
        self._trends = trends
        self._seasonals_history = seasonals

    def predict(self, horizon: Optional[int] = None) -> ForecastResult:
        """Generate Holt-Winters forecast."""
        if not self._fitted:
            raise ValueError("Model not fitted. Call fit() first.")

        if not self._use_seasonal:
            return self._fallback.predict(horizon)

        h = horizon or self.config.horizon
        series = self._last_series
        m = self.config.seasonal_period

        # Generate forecasts
        point_forecast = np.zeros(h)
        for i in range(h):
            s_idx = (len(series) + i) % m
            point_forecast[i] = (self._level + (i + 1) * self._trend) * self._seasonal[s_idx]

        # Calculate residuals
        residuals = series - self._fitted_values

        # Confidence intervals
        lower, upper = self._calculate_confidence_interval(
            point_forecast, residuals, self.config.confidence_level
        )

        metrics = self._calculate_metrics(series, self._fitted_values)

        return ForecastResult(
            method=ForecastMethod.HOLT_WINTERS,
            point_forecast=point_forecast,
            lower_bound=lower,
            upper_bound=upper,
            confidence_level=self.config.confidence_level,
            horizon=h,
            fitted_values=self._fitted_values,
            residuals=residuals,
            metrics=metrics,
        )


class RegressionForecaster(TimeSeriesForecaster):
    """Forecast using Linear or Polynomial Regression."""

    def fit(self, series: Union[pd.Series, np.ndarray]) -> 'RegressionForecaster':
        """Fit regression model."""
        self._last_series = self._to_array(series)
        self._fit_model()
        self._fitted = True
        return self

    def _fit_model(self):
        """Fit the regression model."""
        series = self._last_series
        n = len(series)
        degree = self.config.polynomial_degree

        if n == 0:
            self._coefficients = np.array([0.0])
            return

        # Create feature matrix
        x = np.arange(n)

        # Fit polynomial
        self._coefficients = np.polyfit(x, series, degree)
        self._poly = np.poly1d(self._coefficients)

        # Calculate fitted values
        self._fitted_values = self._poly(x)

    def predict(self, horizon: Optional[int] = None) -> ForecastResult:
        """Generate regression forecast."""
        if not self._fitted:
            raise ValueError("Model not fitted. Call fit() first.")

        h = horizon or self.config.horizon
        series = self._last_series
        n = len(series)

        # Generate forecasts
        future_x = np.arange(n, n + h)
        point_forecast = self._poly(future_x)

        # Calculate residuals
        residuals = series - self._fitted_values

        # Confidence intervals
        lower, upper = self._calculate_confidence_interval(
            point_forecast, residuals, self.config.confidence_level
        )

        metrics = self._calculate_metrics(series, self._fitted_values)

        method = ForecastMethod.POLYNOMIAL if self.config.polynomial_degree > 1 else ForecastMethod.LINEAR

        return ForecastResult(
            method=method,
            point_forecast=point_forecast,
            lower_bound=lower,
            upper_bound=upper,
            confidence_level=self.config.confidence_level,
            horizon=h,
            fitted_values=self._fitted_values,
            residuals=residuals,
            metrics=metrics,
        )


class EnsembleForecaster(TimeSeriesForecaster):
    """Ensemble forecaster combining multiple methods."""

    def __init__(
        self,
        config: Optional[ForecastConfig] = None,
        methods: Optional[List[ForecastMethod]] = None,
        weights: Optional[List[float]] = None
    ):
        super().__init__(config)
        self.methods = methods or [
            ForecastMethod.SMA,
            ForecastMethod.EMA,
            ForecastMethod.LINEAR,
        ]
        self.weights = weights or [1.0 / len(self.methods)] * len(self.methods)
        self._forecasters: List[TimeSeriesForecaster] = []

    def fit(self, series: Union[pd.Series, np.ndarray]) -> 'EnsembleForecaster':
        """Fit all ensemble models."""
        self._last_series = self._to_array(series)

        self._forecasters = []
        for method in self.methods:
            forecaster = self._create_forecaster(method)
            forecaster.fit(self._last_series)
            self._forecasters.append(forecaster)

        self._fitted = True
        return self

    def _create_forecaster(self, method: ForecastMethod) -> TimeSeriesForecaster:
        """Create forecaster for given method."""
        if method == ForecastMethod.SMA:
            return SimpleMovingAverageForecaster(self.config)
        elif method == ForecastMethod.EMA:
            return ExponentialSmoothingForecaster(self.config, double=False)
        elif method == ForecastMethod.DOUBLE_EMA:
            return ExponentialSmoothingForecaster(self.config, double=True)
        elif method == ForecastMethod.HOLT_WINTERS:
            return HoltWintersForecaster(self.config)
        elif method in [ForecastMethod.LINEAR, ForecastMethod.POLYNOMIAL]:
            return RegressionForecaster(self.config)
        else:
            return SimpleMovingAverageForecaster(self.config)

    def predict(self, horizon: Optional[int] = None) -> ForecastResult:
        """Generate ensemble forecast."""
        if not self._fitted:
            raise ValueError("Model not fitted. Call fit() first.")

        h = horizon or self.config.horizon

        # Get forecasts from all models
        forecasts = []
        for forecaster in self._forecasters:
            result = forecaster.predict(h)
            forecasts.append(result.point_forecast)

        # Weighted average
        point_forecast = np.zeros(h)
        for i, (forecast, weight) in enumerate(zip(forecasts, self.weights)):
            point_forecast += weight * forecast

        # Calculate confidence intervals from spread of forecasts
        forecasts_array = np.array(forecasts)
        spread = np.std(forecasts_array, axis=0)

        # z-score for confidence level
        z_map = {0.90: 1.645, 0.95: 1.96, 0.99: 2.576}
        z = z_map.get(self.config.confidence_level, 1.96)

        lower = point_forecast - z * spread
        upper = point_forecast + z * spread

        # Aggregate metrics
        all_metrics = [f.predict(h).metrics for f in self._forecasters]
        avg_metrics = {}
        if all_metrics:
            for key in all_metrics[0].keys():
                avg_metrics[key] = np.mean([m.get(key, 0) for m in all_metrics])

        return ForecastResult(
            method=ForecastMethod.ENSEMBLE,
            point_forecast=point_forecast,
            lower_bound=lower,
            upper_bound=upper,
            confidence_level=self.config.confidence_level,
            horizon=h,
            metrics=avg_metrics,
        )


class AutoForecaster(TimeSeriesForecaster):
    """Automatic forecaster that selects the best method."""

    def __init__(self, config: Optional[ForecastConfig] = None):
        super().__init__(config)
        self._best_method: Optional[ForecastMethod] = None
        self._best_forecaster: Optional[TimeSeriesForecaster] = None

    def fit(self, series: Union[pd.Series, np.ndarray]) -> 'AutoForecaster':
        """Fit and select best method based on cross-validation."""
        self._last_series = self._to_array(series)

        # Try different methods and select best based on validation error
        methods_to_try = [
            ForecastMethod.SMA,
            ForecastMethod.EMA,
            ForecastMethod.DOUBLE_EMA,
            ForecastMethod.LINEAR,
        ]

        # Only try Holt-Winters if we have enough data
        if len(self._last_series) >= self.config.seasonal_period * 2:
            methods_to_try.append(ForecastMethod.HOLT_WINTERS)

        best_score = float('inf')
        best_method = ForecastMethod.SMA
        best_forecaster = None

        for method in methods_to_try:
            try:
                score = self._cross_validate(method)
                if score < best_score:
                    best_score = score
                    best_method = method
            except Exception as e:
                logger.debug(f"Method {method} failed: {e}")
                continue

        # Fit the best model
        self._best_method = best_method
        self._best_forecaster = self._create_forecaster(best_method)
        self._best_forecaster.fit(self._last_series)

        self._fitted = True
        return self

    def _cross_validate(self, method: ForecastMethod) -> float:
        """Cross-validate a method and return RMSE."""
        series = self._last_series
        n = len(series)

        if n < 10:
            # Not enough data for cross-validation
            forecaster = self._create_forecaster(method)
            forecaster.fit(series)
            result = forecaster.predict(1)
            return result.metrics.get('rmse', float('inf'))

        # Use last 20% for validation
        train_size = int(n * 0.8)
        train = series[:train_size]
        test = series[train_size:]

        forecaster = self._create_forecaster(method)
        forecaster.fit(train)
        result = forecaster.predict(len(test))

        # Calculate RMSE on test set
        error = test - result.point_forecast[:len(test)]
        rmse = np.sqrt(np.mean(error ** 2))

        return rmse

    def _create_forecaster(self, method: ForecastMethod) -> TimeSeriesForecaster:
        """Create forecaster for given method."""
        if method == ForecastMethod.SMA:
            return SimpleMovingAverageForecaster(self.config)
        elif method == ForecastMethod.EMA:
            return ExponentialSmoothingForecaster(self.config, double=False)
        elif method == ForecastMethod.DOUBLE_EMA:
            return ExponentialSmoothingForecaster(self.config, double=True)
        elif method == ForecastMethod.HOLT_WINTERS:
            return HoltWintersForecaster(self.config)
        elif method in [ForecastMethod.LINEAR, ForecastMethod.POLYNOMIAL]:
            return RegressionForecaster(self.config)
        else:
            return SimpleMovingAverageForecaster(self.config)

    def predict(self, horizon: Optional[int] = None) -> ForecastResult:
        """Generate forecast using best method."""
        if not self._fitted or self._best_forecaster is None:
            raise ValueError("Model not fitted. Call fit() first.")

        result = self._best_forecaster.predict(horizon)

        # Update method to AUTO and include selected method in metrics
        return ForecastResult(
            method=ForecastMethod.AUTO,
            point_forecast=result.point_forecast,
            lower_bound=result.lower_bound,
            upper_bound=result.upper_bound,
            confidence_level=result.confidence_level,
            horizon=result.horizon,
            fitted_values=result.fitted_values,
            residuals=result.residuals,
            metrics={**result.metrics, "selected_method": self._best_method.value},
        )

    @property
    def selected_method(self) -> Optional[ForecastMethod]:
        """Get the selected best method."""
        return self._best_method
