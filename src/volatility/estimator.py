"""
Volatility Estimator
=====================
Comprehensive volatility calculation and forecasting.

Implements multiple volatility estimators:
- Close-to-Close (standard historical volatility)
- Parkinson (High-Low range)
- Garman-Klass (OHLC)
- Rogers-Satchell (drift-independent)
- Yang-Zhang (opening jump adjusted)
- EWMA (Exponentially Weighted)
- GARCH-like estimation
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple
import numpy as np
import pandas as pd


class VolatilityType(Enum):
    """Types of volatility estimators."""
    CLOSE_TO_CLOSE = "close_to_close"
    PARKINSON = "parkinson"
    GARMAN_KLASS = "garman_klass"
    ROGERS_SATCHELL = "rogers_satchell"
    YANG_ZHANG = "yang_zhang"
    EWMA = "ewma"
    GARCH = "garch"


@dataclass
class VolatilityMetrics:
    """Container for volatility measurements."""
    symbol: str
    timestamp: datetime
    close_to_close: float = 0.0
    parkinson: float = 0.0
    garman_klass: float = 0.0
    rogers_satchell: float = 0.0
    yang_zhang: float = 0.0
    ewma: float = 0.0
    garch: float = 0.0
    window: int = 20
    annualization_factor: float = 252.0

    @property
    def average(self) -> float:
        """Average of all estimators."""
        values = [
            self.close_to_close, self.parkinson, self.garman_klass,
            self.rogers_satchell, self.yang_zhang
        ]
        valid = [v for v in values if v > 0]
        return np.mean(valid) if valid else 0.0

    @property
    def median(self) -> float:
        """Median of all estimators."""
        values = [
            self.close_to_close, self.parkinson, self.garman_klass,
            self.rogers_satchell, self.yang_zhang
        ]
        valid = [v for v in values if v > 0]
        return float(np.median(valid)) if valid else 0.0

    @property
    def range(self) -> Tuple[float, float]:
        """Min and max across estimators."""
        values = [
            self.close_to_close, self.parkinson, self.garman_klass,
            self.rogers_satchell, self.yang_zhang
        ]
        valid = [v for v in values if v > 0]
        if not valid:
            return (0.0, 0.0)
        return (min(valid), max(valid))

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "timestamp": self.timestamp.isoformat(),
            "close_to_close": round(self.close_to_close, 4),
            "parkinson": round(self.parkinson, 4),
            "garman_klass": round(self.garman_klass, 4),
            "rogers_satchell": round(self.rogers_satchell, 4),
            "yang_zhang": round(self.yang_zhang, 4),
            "ewma": round(self.ewma, 4),
            "garch": round(self.garch, 4),
            "average": round(self.average, 4),
            "median": round(self.median, 4),
            "window": self.window,
            "annualization_factor": self.annualization_factor
        }


@dataclass
class VolatilityCone:
    """Volatility cone for term structure analysis."""
    symbol: str
    windows: List[int]
    current: Dict[int, float] = field(default_factory=dict)
    min_: Dict[int, float] = field(default_factory=dict)
    max_: Dict[int, float] = field(default_factory=dict)
    median: Dict[int, float] = field(default_factory=dict)
    percentile_25: Dict[int, float] = field(default_factory=dict)
    percentile_75: Dict[int, float] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)

    def get_percentile_rank(self, window: int) -> Optional[float]:
        """Get current volatility's percentile rank for a window."""
        if window not in self.current:
            return None

        current = self.current[window]
        min_val = self.min_.get(window, 0)
        max_val = self.max_.get(window, 0)

        if max_val == min_val:
            return 50.0

        return ((current - min_val) / (max_val - min_val)) * 100

    def is_elevated(self, window: int, threshold: float = 75.0) -> bool:
        """Check if volatility is elevated (above threshold percentile)."""
        rank = self.get_percentile_rank(window)
        return rank is not None and rank > threshold

    def is_compressed(self, window: int, threshold: float = 25.0) -> bool:
        """Check if volatility is compressed (below threshold percentile)."""
        rank = self.get_percentile_rank(window)
        return rank is not None and rank < threshold

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "timestamp": self.timestamp.isoformat(),
            "windows": self.windows,
            "current": {k: round(v, 4) for k, v in self.current.items()},
            "min": {k: round(v, 4) for k, v in self.min_.items()},
            "max": {k: round(v, 4) for k, v in self.max_.items()},
            "median": {k: round(v, 4) for k, v in self.median.items()},
            "percentile_25": {k: round(v, 4) for k, v in self.percentile_25.items()},
            "percentile_75": {k: round(v, 4) for k, v in self.percentile_75.items()},
        }


@dataclass
class VolatilityForecast:
    """Volatility forecast with confidence intervals."""
    symbol: str
    horizon: int  # Days ahead
    forecast: float
    lower_bound: float  # 95% CI lower
    upper_bound: float  # 95% CI upper
    method: str = "ewma"
    timestamp: datetime = field(default_factory=datetime.now)

    @property
    def confidence_width(self) -> float:
        """Width of confidence interval."""
        return self.upper_bound - self.lower_bound

    @property
    def uncertainty_ratio(self) -> float:
        """Uncertainty relative to forecast."""
        if self.forecast == 0:
            return 0.0
        return self.confidence_width / self.forecast

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "horizon": self.horizon,
            "forecast": round(self.forecast, 4),
            "lower_bound": round(self.lower_bound, 4),
            "upper_bound": round(self.upper_bound, 4),
            "method": self.method,
            "confidence_width": round(self.confidence_width, 4),
            "uncertainty_ratio": round(self.uncertainty_ratio, 4),
            "timestamp": self.timestamp.isoformat()
        }


class VolatilityEstimator:
    """
    Comprehensive volatility calculator.

    Implements multiple volatility estimators for robust measurement.
    Each estimator has different properties and assumptions.

    Usage:
        estimator = VolatilityEstimator()

        # Single estimator
        vol = estimator.close_to_close(data, window=20)

        # All estimators
        metrics = estimator.calculate_all(data, "AAPL", window=20)

        # Volatility cone
        cone = estimator.volatility_cone(data, "AAPL")

        # Forecast
        forecast = estimator.forecast(data, "AAPL", horizon=5)
    """

    def __init__(
        self,
        annualization_factor: float = 252.0,
        ewma_lambda: float = 0.94,
        garch_omega: float = 0.000001,
        garch_alpha: float = 0.05,
        garch_beta: float = 0.94
    ):
        """
        Initialize volatility estimator.

        Args:
            annualization_factor: Trading days per year (252 for stocks)
            ewma_lambda: Decay factor for EWMA (0.94 = RiskMetrics)
            garch_omega: GARCH long-run variance weight
            garch_alpha: GARCH shock weight
            garch_beta: GARCH persistence
        """
        self.annualization_factor = annualization_factor
        self.ewma_lambda = ewma_lambda
        self.garch_omega = garch_omega
        self.garch_alpha = garch_alpha
        self.garch_beta = garch_beta

    # ==================== Core Estimators ====================

    def close_to_close(
        self,
        data: pd.DataFrame,
        window: int = 20,
        annualize: bool = True
    ) -> float:
        """
        Standard historical volatility using close-to-close returns.

        Simple and widely used, but ignores intraday information.

        Args:
            data: OHLCV DataFrame
            window: Lookback period
            annualize: Whether to annualize

        Returns:
            Volatility estimate
        """
        if len(data) < window + 1:
            return 0.0

        close = data['close'].values
        returns = np.diff(np.log(close[-window-1:]))

        vol = np.std(returns, ddof=1)

        if annualize:
            vol *= np.sqrt(self.annualization_factor)

        return float(vol)

    def parkinson(
        self,
        data: pd.DataFrame,
        window: int = 20,
        annualize: bool = True
    ) -> float:
        """
        Parkinson volatility using high-low range.

        More efficient than close-to-close (5x more efficient for
        continuous prices). Assumes no drift or jumps.

        Args:
            data: OHLCV DataFrame with 'high' and 'low' columns
            window: Lookback period
            annualize: Whether to annualize

        Returns:
            Volatility estimate
        """
        if len(data) < window:
            return 0.0

        high = data['high'].values[-window:]
        low = data['low'].values[-window:]

        # Avoid log of zero
        with np.errstate(divide='ignore', invalid='ignore'):
            log_hl = np.log(high / low)
            log_hl = np.nan_to_num(log_hl, nan=0.0, posinf=0.0, neginf=0.0)

        # Parkinson constant: 1 / (4 * ln(2))
        k = 1.0 / (4.0 * np.log(2.0))

        vol = np.sqrt(k * np.mean(log_hl ** 2))

        if annualize:
            vol *= np.sqrt(self.annualization_factor)

        return float(vol)

    def garman_klass(
        self,
        data: pd.DataFrame,
        window: int = 20,
        annualize: bool = True
    ) -> float:
        """
        Garman-Klass volatility using OHLC data.

        More efficient than Parkinson, uses open/close for overnight info.
        Assumes no drift.

        Args:
            data: OHLCV DataFrame with OHLC columns
            window: Lookback period
            annualize: Whether to annualize

        Returns:
            Volatility estimate
        """
        if len(data) < window:
            return 0.0

        o = data['open'].values[-window:]
        h = data['high'].values[-window:]
        l = data['low'].values[-window:]
        c = data['close'].values[-window:]

        with np.errstate(divide='ignore', invalid='ignore'):
            log_hl = np.log(h / l)
            log_co = np.log(c / o)

            log_hl = np.nan_to_num(log_hl, nan=0.0, posinf=0.0, neginf=0.0)
            log_co = np.nan_to_num(log_co, nan=0.0, posinf=0.0, neginf=0.0)

        # GK formula
        term1 = 0.5 * (log_hl ** 2)
        term2 = (2.0 * np.log(2.0) - 1.0) * (log_co ** 2)

        variance = np.mean(term1 - term2)
        variance = max(0, variance)  # Ensure non-negative

        vol = np.sqrt(variance)

        if annualize:
            vol *= np.sqrt(self.annualization_factor)

        return float(vol)

    def rogers_satchell(
        self,
        data: pd.DataFrame,
        window: int = 20,
        annualize: bool = True
    ) -> float:
        """
        Rogers-Satchell volatility.

        Works well with drift (trending markets). Doesn't handle jumps.

        Args:
            data: OHLCV DataFrame with OHLC columns
            window: Lookback period
            annualize: Whether to annualize

        Returns:
            Volatility estimate
        """
        if len(data) < window:
            return 0.0

        o = data['open'].values[-window:]
        h = data['high'].values[-window:]
        l = data['low'].values[-window:]
        c = data['close'].values[-window:]

        with np.errstate(divide='ignore', invalid='ignore'):
            log_ho = np.log(h / o)
            log_hc = np.log(h / c)
            log_lo = np.log(l / o)
            log_lc = np.log(l / c)

            # Replace invalid values
            log_ho = np.nan_to_num(log_ho, nan=0.0, posinf=0.0, neginf=0.0)
            log_hc = np.nan_to_num(log_hc, nan=0.0, posinf=0.0, neginf=0.0)
            log_lo = np.nan_to_num(log_lo, nan=0.0, posinf=0.0, neginf=0.0)
            log_lc = np.nan_to_num(log_lc, nan=0.0, posinf=0.0, neginf=0.0)

        # RS formula
        variance = np.mean(log_ho * log_hc + log_lo * log_lc)
        variance = max(0, variance)

        vol = np.sqrt(variance)

        if annualize:
            vol *= np.sqrt(self.annualization_factor)

        return float(vol)

    def yang_zhang(
        self,
        data: pd.DataFrame,
        window: int = 20,
        annualize: bool = True
    ) -> float:
        """
        Yang-Zhang volatility.

        Most robust OHLC estimator. Handles both drift and opening jumps.
        Minimum variance unbiased estimator.

        Args:
            data: OHLCV DataFrame with OHLC columns
            window: Lookback period
            annualize: Whether to annualize

        Returns:
            Volatility estimate
        """
        if len(data) < window + 1:
            return 0.0

        o = data['open'].values[-window-1:]
        h = data['high'].values[-window-1:]
        l = data['low'].values[-window-1:]
        c = data['close'].values[-window-1:]

        # Overnight volatility (close to open)
        with np.errstate(divide='ignore', invalid='ignore'):
            log_oc = np.log(o[1:] / c[:-1])
            log_oc = np.nan_to_num(log_oc, nan=0.0, posinf=0.0, neginf=0.0)

        overnight_var = np.var(log_oc, ddof=1)

        # Open to close volatility
        with np.errstate(divide='ignore', invalid='ignore'):
            log_co = np.log(c[1:] / o[1:])
            log_co = np.nan_to_num(log_co, nan=0.0, posinf=0.0, neginf=0.0)

        open_close_var = np.var(log_co, ddof=1)

        # Rogers-Satchell component
        rs_var = self.rogers_satchell(
            data.iloc[-window:],
            window=window,
            annualize=False
        ) ** 2

        # Yang-Zhang weighting
        k = 0.34 / (1.34 + (window + 1) / (window - 1))

        variance = overnight_var + k * open_close_var + (1 - k) * rs_var
        variance = max(0, variance)

        vol = np.sqrt(variance)

        if annualize:
            vol *= np.sqrt(self.annualization_factor)

        return float(vol)

    # ==================== Dynamic Estimators ====================

    def ewma(
        self,
        data: pd.DataFrame,
        lambda_: Optional[float] = None,
        annualize: bool = True
    ) -> float:
        """
        Exponentially Weighted Moving Average volatility.

        More reactive to recent data than equal-weighted.
        Lambda=0.94 is RiskMetrics standard for daily data.

        Args:
            data: OHLCV DataFrame
            lambda_: Decay factor (0.94 default)
            annualize: Whether to annualize

        Returns:
            Current EWMA volatility
        """
        if len(data) < 2:
            return 0.0

        lambda_ = lambda_ or self.ewma_lambda
        close = data['close'].values

        returns = np.diff(np.log(close))

        # Initialize with sample variance
        variance = np.var(returns[:min(20, len(returns))], ddof=1)

        # EWMA update
        for ret in returns:
            variance = lambda_ * variance + (1 - lambda_) * (ret ** 2)

        vol = np.sqrt(variance)

        if annualize:
            vol *= np.sqrt(self.annualization_factor)

        return float(vol)

    def garch_estimate(
        self,
        data: pd.DataFrame,
        annualize: bool = True
    ) -> float:
        """
        Simple GARCH(1,1)-like volatility estimate.

        Uses fixed parameters for computational efficiency.
        For full GARCH estimation, use a dedicated library.

        GARCH(1,1): sigma^2_t = omega + alpha*r^2_{t-1} + beta*sigma^2_{t-1}

        Args:
            data: OHLCV DataFrame
            annualize: Whether to annualize

        Returns:
            Current GARCH volatility estimate
        """
        if len(data) < 2:
            return 0.0

        close = data['close'].values
        returns = np.diff(np.log(close))

        # Long-run variance
        long_run_var = self.garch_omega / (1 - self.garch_alpha - self.garch_beta)

        # Initialize variance
        variance = np.var(returns[:min(20, len(returns))], ddof=1)

        # GARCH updates
        for ret in returns:
            variance = (
                self.garch_omega +
                self.garch_alpha * (ret ** 2) +
                self.garch_beta * variance
            )

        vol = np.sqrt(variance)

        if annualize:
            vol *= np.sqrt(self.annualization_factor)

        return float(vol)

    # ==================== Aggregate Methods ====================

    def calculate_all(
        self,
        data: pd.DataFrame,
        symbol: str,
        window: int = 20
    ) -> VolatilityMetrics:
        """
        Calculate all volatility estimators.

        Args:
            data: OHLCV DataFrame
            symbol: Symbol name
            window: Lookback period

        Returns:
            VolatilityMetrics with all estimates
        """
        return VolatilityMetrics(
            symbol=symbol,
            timestamp=datetime.now(),
            close_to_close=self.close_to_close(data, window),
            parkinson=self.parkinson(data, window),
            garman_klass=self.garman_klass(data, window),
            rogers_satchell=self.rogers_satchell(data, window),
            yang_zhang=self.yang_zhang(data, window),
            ewma=self.ewma(data),
            garch=self.garch_estimate(data),
            window=window,
            annualization_factor=self.annualization_factor
        )

    def calculate_by_type(
        self,
        data: pd.DataFrame,
        vol_type: VolatilityType,
        window: int = 20
    ) -> float:
        """
        Calculate specific volatility type.

        Args:
            data: OHLCV DataFrame
            vol_type: Type of estimator
            window: Lookback period

        Returns:
            Volatility estimate
        """
        methods = {
            VolatilityType.CLOSE_TO_CLOSE: lambda: self.close_to_close(data, window),
            VolatilityType.PARKINSON: lambda: self.parkinson(data, window),
            VolatilityType.GARMAN_KLASS: lambda: self.garman_klass(data, window),
            VolatilityType.ROGERS_SATCHELL: lambda: self.rogers_satchell(data, window),
            VolatilityType.YANG_ZHANG: lambda: self.yang_zhang(data, window),
            VolatilityType.EWMA: lambda: self.ewma(data),
            VolatilityType.GARCH: lambda: self.garch_estimate(data)
        }

        return methods[vol_type]()

    # ==================== Volatility Cone ====================

    def volatility_cone(
        self,
        data: pd.DataFrame,
        symbol: str,
        windows: Optional[List[int]] = None,
        lookback: int = 252
    ) -> VolatilityCone:
        """
        Calculate volatility cone for term structure analysis.

        Shows current volatility relative to historical range
        across different time horizons.

        Args:
            data: OHLCV DataFrame (need enough history)
            symbol: Symbol name
            windows: List of window sizes (default: [5, 10, 20, 30, 60, 90])
            lookback: Historical lookback for percentiles

        Returns:
            VolatilityCone with percentile data
        """
        if windows is None:
            windows = [5, 10, 20, 30, 60, 90]

        cone = VolatilityCone(symbol=symbol, windows=windows)

        for window in windows:
            # Calculate rolling volatility
            vols = self._rolling_volatility(data, window, lookback)

            if len(vols) == 0:
                continue

            cone.current[window] = vols[-1] if len(vols) > 0 else 0.0
            cone.min_[window] = float(np.min(vols))
            cone.max_[window] = float(np.max(vols))
            cone.median[window] = float(np.median(vols))
            cone.percentile_25[window] = float(np.percentile(vols, 25))
            cone.percentile_75[window] = float(np.percentile(vols, 75))

        return cone

    def _rolling_volatility(
        self,
        data: pd.DataFrame,
        window: int,
        lookback: int
    ) -> np.ndarray:
        """Calculate rolling volatility for cone."""
        if len(data) < window + lookback:
            lookback = max(1, len(data) - window)

        if len(data) < window + 1:
            return np.array([])

        vols = []
        for i in range(lookback):
            end = len(data) - i
            start = end - window
            if start < 0:
                break
            subset = data.iloc[start:end]
            vol = self.close_to_close(subset, window=window)
            vols.append(vol)

        return np.array(vols[::-1])  # Chronological order

    # ==================== Forecasting ====================

    def forecast(
        self,
        data: pd.DataFrame,
        symbol: str,
        horizon: int = 5,
        method: str = "ewma",
        confidence: float = 0.95
    ) -> VolatilityForecast:
        """
        Forecast volatility with confidence intervals.

        Args:
            data: OHLCV DataFrame
            symbol: Symbol name
            horizon: Forecast horizon in days
            method: "ewma" or "garch"
            confidence: Confidence level for intervals

        Returns:
            VolatilityForecast with bounds
        """
        if method == "ewma":
            current_vol = self.ewma(data, annualize=False)
            # EWMA is constant forecast
            forecast_vol = current_vol
        else:  # GARCH
            current_vol = self.garch_estimate(data, annualize=False)
            # GARCH mean reversion
            long_run_var = self.garch_omega / (
                1 - self.garch_alpha - self.garch_beta
            )
            long_run_vol = np.sqrt(long_run_var)
            persistence = self.garch_alpha + self.garch_beta
            forecast_vol = (
                long_run_vol + (current_vol - long_run_vol) *
                (persistence ** horizon)
            )

        # Annualize
        forecast_vol_ann = forecast_vol * np.sqrt(self.annualization_factor)

        # Confidence intervals (approximate)
        # Using chi-squared distribution approximation
        z = 1.96 if confidence == 0.95 else 2.576  # 95% or 99%
        std_error = forecast_vol_ann / np.sqrt(2 * 20)  # Approximate

        return VolatilityForecast(
            symbol=symbol,
            horizon=horizon,
            forecast=forecast_vol_ann,
            lower_bound=max(0, forecast_vol_ann - z * std_error),
            upper_bound=forecast_vol_ann + z * std_error,
            method=method
        )

    # ==================== Analysis Tools ====================

    def volatility_ratio(
        self,
        data: pd.DataFrame,
        short_window: int = 5,
        long_window: int = 20
    ) -> float:
        """
        Calculate volatility ratio (short/long).

        Ratio > 1 indicates increasing volatility.
        Ratio < 1 indicates decreasing volatility.

        Args:
            data: OHLCV DataFrame
            short_window: Short-term window
            long_window: Long-term window

        Returns:
            Volatility ratio
        """
        short_vol = self.close_to_close(data, short_window, annualize=False)
        long_vol = self.close_to_close(data, long_window, annualize=False)

        if long_vol == 0:
            return 1.0

        return short_vol / long_vol

    def realized_vs_implied(
        self,
        data: pd.DataFrame,
        implied_vol: float,
        window: int = 20
    ) -> Dict:
        """
        Compare realized vs implied volatility.

        Args:
            data: OHLCV DataFrame
            implied_vol: Market implied volatility (from options)
            window: Window for realized vol

        Returns:
            Comparison dict with premium analysis
        """
        realized = self.yang_zhang(data, window)  # Use robust estimator

        premium = implied_vol - realized
        premium_pct = (premium / realized * 100) if realized > 0 else 0

        return {
            "realized": round(realized, 4),
            "implied": round(implied_vol, 4),
            "premium": round(premium, 4),
            "premium_pct": round(premium_pct, 2),
            "is_expensive": premium > 0,
            "is_cheap": premium < 0,
            "window": window
        }

    def intraday_volatility(
        self,
        data: pd.DataFrame,
        window: int = 20
    ) -> float:
        """
        Calculate pure intraday volatility (open to close).

        Excludes overnight gaps.

        Args:
            data: OHLCV DataFrame
            window: Lookback period

        Returns:
            Intraday volatility (annualized)
        """
        if len(data) < window:
            return 0.0

        o = data['open'].values[-window:]
        c = data['close'].values[-window:]

        with np.errstate(divide='ignore', invalid='ignore'):
            log_co = np.log(c / o)
            log_co = np.nan_to_num(log_co, nan=0.0, posinf=0.0, neginf=0.0)

        vol = np.std(log_co, ddof=1)
        vol *= np.sqrt(self.annualization_factor)

        return float(vol)

    def overnight_volatility(
        self,
        data: pd.DataFrame,
        window: int = 20
    ) -> float:
        """
        Calculate overnight volatility (close to next open).

        Captures gap risk.

        Args:
            data: OHLCV DataFrame
            window: Lookback period

        Returns:
            Overnight volatility (annualized)
        """
        if len(data) < window + 1:
            return 0.0

        c = data['close'].values[-window-1:-1]
        o = data['open'].values[-window:]

        with np.errstate(divide='ignore', invalid='ignore'):
            log_oc = np.log(o / c)
            log_oc = np.nan_to_num(log_oc, nan=0.0, posinf=0.0, neginf=0.0)

        vol = np.std(log_oc, ddof=1)
        vol *= np.sqrt(self.annualization_factor)

        return float(vol)

    def volatility_of_volatility(
        self,
        data: pd.DataFrame,
        window: int = 20,
        vol_window: int = 60
    ) -> float:
        """
        Calculate volatility of volatility (vol of vol).

        Higher values indicate unstable volatility regime.

        Args:
            data: OHLCV DataFrame
            window: Window for each vol calculation
            vol_window: Number of vol observations

        Returns:
            Volatility of volatility
        """
        if len(data) < window + vol_window:
            return 0.0

        vols = []
        for i in range(vol_window):
            end = len(data) - i
            start = end - window
            if start < 0:
                break
            subset = data.iloc[start:end]
            vol = self.close_to_close(subset, window=window, annualize=False)
            vols.append(vol)

        if len(vols) < 2:
            return 0.0

        return float(np.std(vols, ddof=1) * np.sqrt(self.annualization_factor))

    def volatility_clustering(
        self,
        data: pd.DataFrame,
        threshold: float = 1.5
    ) -> Dict:
        """
        Analyze volatility clustering (ARCH effects).

        High-volatility days tend to cluster together.

        Args:
            data: OHLCV DataFrame
            threshold: Threshold for "high volatility" (std devs)

        Returns:
            Clustering analysis dict
        """
        if len(data) < 20:
            return {"clustering_score": 0.0, "avg_cluster_length": 0.0}

        close = data['close'].values
        returns = np.diff(np.log(close))
        abs_returns = np.abs(returns)

        mean_ret = np.mean(abs_returns)
        std_ret = np.std(abs_returns)

        # Identify high-vol days
        high_vol = abs_returns > (mean_ret + threshold * std_ret)

        # Count clusters
        clusters = []
        current_cluster = 0
        for is_high in high_vol:
            if is_high:
                current_cluster += 1
            elif current_cluster > 0:
                clusters.append(current_cluster)
                current_cluster = 0
        if current_cluster > 0:
            clusters.append(current_cluster)

        # Autocorrelation of absolute returns
        if len(abs_returns) > 1:
            autocorr = np.corrcoef(abs_returns[:-1], abs_returns[1:])[0, 1]
            autocorr = 0.0 if np.isnan(autocorr) else autocorr
        else:
            autocorr = 0.0

        return {
            "clustering_score": round(autocorr, 4),
            "avg_cluster_length": round(np.mean(clusters), 2) if clusters else 0.0,
            "max_cluster_length": max(clusters) if clusters else 0,
            "num_clusters": len(clusters),
            "high_vol_days": int(np.sum(high_vol)),
            "total_days": len(high_vol)
        }

    # ==================== Multi-Symbol Analysis ====================

    def rank_by_volatility(
        self,
        data_dict: Dict[str, pd.DataFrame],
        vol_type: VolatilityType = VolatilityType.YANG_ZHANG,
        window: int = 20
    ) -> List[Tuple[str, float]]:
        """
        Rank symbols by volatility.

        Args:
            data_dict: Dict mapping symbol to DataFrame
            vol_type: Volatility estimator to use
            window: Lookback period

        Returns:
            List of (symbol, volatility) sorted descending
        """
        volatilities = []

        for symbol, data in data_dict.items():
            vol = self.calculate_by_type(data, vol_type, window)
            volatilities.append((symbol, vol))

        return sorted(volatilities, key=lambda x: x[1], reverse=True)

    def volatility_surface(
        self,
        data: pd.DataFrame,
        symbol: str,
        windows: Optional[List[int]] = None
    ) -> pd.DataFrame:
        """
        Calculate volatility across multiple windows.

        Creates a term structure of volatility.

        Args:
            data: OHLCV DataFrame
            symbol: Symbol name
            windows: List of window sizes

        Returns:
            DataFrame with volatility by window
        """
        if windows is None:
            windows = [5, 10, 15, 20, 30, 45, 60, 90, 120]

        records = []
        for window in windows:
            if len(data) < window:
                continue

            records.append({
                "symbol": symbol,
                "window": window,
                "close_to_close": self.close_to_close(data, window),
                "parkinson": self.parkinson(data, window),
                "garman_klass": self.garman_klass(data, window),
                "yang_zhang": self.yang_zhang(data, window)
            })

        return pd.DataFrame(records)
