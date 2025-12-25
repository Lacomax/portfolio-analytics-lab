"""
Time Series Forecasting Module
==============================
Statistical forecasting methods for price prediction and market timing.

Features:
- Simple Moving Average forecast
- Exponential Smoothing (Single, Double, Triple/Holt-Winters)
- Linear and Polynomial Regression
- ARIMA-like differencing
- Ensemble forecasting
- Confidence intervals
"""

from .forecaster import (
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

__all__ = [
    'TimeSeriesForecaster',
    'ForecastResult',
    'ForecastMethod',
    'ForecastConfig',
    'SimpleMovingAverageForecaster',
    'ExponentialSmoothingForecaster',
    'HoltWintersForecaster',
    'RegressionForecaster',
    'EnsembleForecaster',
    'AutoForecaster',
]
