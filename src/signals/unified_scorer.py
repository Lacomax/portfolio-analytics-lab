#!/usr/bin/env python3
"""
Unified Signal Scorer
=====================
A practical, unified scoring system that generates actionable trading signals
from real market data. Unlike the individual strategies that only fire on
crossovers, this system continuously evaluates market conditions and provides
a composite score.

Scoring Components:
1. Trend Strength (30%) - EMA alignment, ADX, price position
2. Momentum (25%) - RSI, MACD histogram, rate of change
3. Volatility Context (15%) - ATR percentile, Bollinger position
4. Volume Confirmation (15%) - Volume trend, OBV
5. Mean Reversion (15%) - Distance from MA, Bollinger bands

Output:
- Score: -100 to +100 (negative = bearish, positive = bullish)
- Confidence: 0-100%
- Signal: STRONG_LONG, LONG, NEUTRAL, SHORT, STRONG_SHORT
- Entry Quality: EXCELLENT, GOOD, FAIR, POOR
"""

from __future__ import annotations

import inspect
import logging
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd

from src.config import get_config
from src.core.symbol_registry import is_forex
from src.signals.macro_scorer import MacroScorer


def _as_float(value: Any, fallback: float = 0.0) -> float:
    """Coerce a numeric value from a ``dict[str, Any]`` to float without
    triggering mypy's arg-type warning on ``float(Any)``.

    Returns ``fallback`` if the value is non-numeric. Used in hot-path score
    composition where the source dict keys are heterogeneous by design.
    """
    if isinstance(value, (int, float)):
        return float(value)
    return fallback


logger = logging.getLogger(__name__)

# Load config values (lazy-safe — fallback to defaults if config.yaml unavailable)
try:
    _cfg = get_config()
    _ind_cfg = _cfg._raw.get("indicators", {})
    _scoring_cfg = _cfg._raw.get("scoring", {})
except Exception:
    logger.warning("Could not load config for indicator defaults — using fallbacks", exc_info=True)
    _ind_cfg = {}
    _scoring_cfg = {}

# =============================================================================
# INDICATOR PERIOD CONSTANTS - ALL LOADED FROM config.yaml
# =============================================================================
# Values loaded from config.yaml, with fallbacks to standard TA values

# EMA periods - from config.yaml indicators section
DEFAULT_EMA_FAST = _ind_cfg.get("ema_fast", 9)
DEFAULT_EMA_SLOW = _ind_cfg.get("ema_medium", 21)  # Note: config uses ema_medium
DEFAULT_EMA_TREND = _ind_cfg.get("ema_trend", 50)

# MACD periods - from config.yaml indicators section
MACD_FAST = _ind_cfg.get("macd_fast", 12)
MACD_SLOW = _ind_cfg.get("macd_slow", 26)
MACD_SIGNAL = _ind_cfg.get("macd_signal", 9)

# RSI period - from config.yaml
DEFAULT_RSI_PERIOD = _ind_cfg.get("rsi_period", 14)

# ATR period - from config.yaml
DEFAULT_ATR_PERIOD = _ind_cfg.get("atr_period", 14)

# ADX period (uses same as ATR by default)
DEFAULT_ADX_PERIOD = _ind_cfg.get("atr_period", 14)

# Bollinger Bands - from config.yaml indicators section
DEFAULT_BB_PERIOD = _ind_cfg.get("bollinger_period", 20)
DEFAULT_BB_STD = _ind_cfg.get("bollinger_std", 2.0)

# Rate of Change periods - from config.yaml indicators section
ROC_SHORT = _ind_cfg.get("roc_short", 5)
ROC_MEDIUM = _ind_cfg.get("roc_medium", 10)
ROC_LONG = _ind_cfg.get("roc_long", 20)

# Volume averaging period - from config.yaml
VOLUME_SMA_PERIOD = _ind_cfg.get("volume_avg_bars", 21)

# OBV EMA period - from config.yaml indicators section
OBV_EMA_PERIOD = _ind_cfg.get("obv_ema_period", 20)

# Efficiency Ratio period (Kaufman) - from config.yaml
ER_PERIOD = _ind_cfg.get("efficiency_ratio_period", 10)

# KAMA periods - from config.yaml indicators section
KAMA_FAST_PERIOD = _ind_cfg.get("kama_fast", 2)
KAMA_SLOW_PERIOD = _ind_cfg.get("kama_slow", 30)

# KAMA slope lookback - from config.yaml indicators section
KAMA_SLOPE_BARS = _ind_cfg.get("kama_slope_bars", 5)

# Minimum bars required for signal generation - from config.yaml
MIN_BARS_REQUIRED = _ind_cfg.get("min_trend_bars", 50)

# =============================================================================
# SCORE WEIGHT DEFAULTS - LOADED FROM config.yaml scoring section
# =============================================================================
# Weights for combining component scores (must sum to 1.0)

_wt = _scoring_cfg.get("weights_trending", {})
_mult = _scoring_cfg.get("multipliers", {})

# =============================================================================
# SCORE MULTIPLIERS - LOADED FROM config.yaml scoring.multipliers section
# =============================================================================
# These multipliers adjust scores based on confirmation, trend alignment, and market regime

# OBV confirmation multipliers (score_volume method)
OBV_CONFIRM_MULT = _mult.get("obv_confirm", 1.2)  # OBV confirms price direction
OBV_DIVERGE_MULT = _mult.get("obv_diverge", 0.8)  # OBV diverges from price

# Major trend filter multipliers (generate_signal method)
COUNTER_TREND_PENALTY = _mult.get("counter_trend_penalty", 0.5)  # Penalty for trading against trend
TREND_ALIGNED_BOOST = _mult.get("trend_aligned_boost", 1.15)  # Boost for trading with trend
TREND_MOMENTUM_BOOST = _mult.get("trend_momentum_boost", 1.2)  # Boost when trend+momentum agree

# Trendiness/choppiness multipliers (based on ADX + consistency)
CHOPPY_MARKET_MULT = _mult.get("choppy_market", 0.6)  # trendiness < 30
MODERATE_CHOP_MULT = _mult.get("moderate_chop", 0.8)  # trendiness < 40
TRENDING_MARKET_MULT = _mult.get("trending_market", 1.1)  # trendiness > 60

# Volatility-based ATR stop/target multipliers
_vol_stops = _scoring_cfg.get("volatility_stops", {})
HIGH_VOL_STOP_MULT = _vol_stops.get("high_vol_stop", 2.5)
HIGH_VOL_TARGET_MULT = _vol_stops.get("high_vol_target", 3.5)
NORMAL_VOL_STOP_MULT = _vol_stops.get("normal_vol_stop", 2.0)
NORMAL_VOL_TARGET_MULT = _vol_stops.get("normal_vol_target", 3.0)
LOW_VOL_STOP_MULT = _vol_stops.get("low_vol_stop", 1.5)
LOW_VOL_TARGET_MULT = _vol_stops.get("low_vol_target", 2.5)
DEFAULT_WEIGHTS_TRENDING = {
    "trend": _wt.get("trend", 0.35),
    "momentum": _wt.get("momentum", 0.30),
    "volatility": _wt.get("volatility", 0.15),
    "volume": _wt.get("volume", 0.15),
    "reversion": _wt.get("reversion", 0.05),
}

_wr = _scoring_cfg.get("weights_ranging", {})
DEFAULT_WEIGHTS_RANGING = {
    "trend": _wr.get("trend", 0.25),
    "momentum": _wr.get("momentum", 0.25),
    "volatility": _wr.get("volatility", 0.15),
    "volume": _wr.get("volume", 0.15),
    "reversion": _wr.get("reversion", 0.20),
}

# Validate weight sums — scores may be scaled incorrectly if they don't sum to 1.0
for _name, _weights in [
    ("trending", DEFAULT_WEIGHTS_TRENDING),
    ("ranging", DEFAULT_WEIGHTS_RANGING),
]:
    _total = sum(_weights.values())
    if abs(_total - 1.0) > 0.01:
        logging.getLogger(__name__).warning(
            "Scoring weights_%s sum to %.3f (expected 1.0) — scores may be scaled incorrectly",
            _name,
            _total,
        )

# Forex balanced weights: trend-following + mean-reversion blend
# Volume = 0 because Yahoo forex volume is meaningless (OTC market, no real volume)
# Previous MR-heavy (65% reversion) produced only 3/39 signals — too few entries
FOREX_WEIGHTS: dict[str, float] = {
    "trend": 0.30,
    "momentum": 0.25,
    "volatility": 0.15,
    "volume": 0.00,
    "reversion": 0.30,
}
FOREX_STOP_MULT: float = 1.5
FOREX_TARGET_MULT: float = 2.5

# ADX threshold for trending vs ranging market - from config.yaml indicators section
ADX_TREND_THRESHOLD = _ind_cfg.get("adx_trend_threshold", 30)


@dataclass
class TradingSignal:
    """Unified trading signal with all relevant data"""

    symbol: str
    score: float  # -100 to +100
    confidence: float  # 0 to 1
    direction: str  # STRONG_LONG, LONG, NEUTRAL, SHORT, STRONG_SHORT
    entry_quality: str  # EXCELLENT, GOOD, FAIR, POOR
    recommendation: str
    components: dict[str, float]  # Individual component scores
    price: float
    stop_loss: float
    target: float
    risk_reward: float
    timestamp: datetime
    # Volatility regime and position sizing
    volatility_regime: str = "NORMAL"  # LOW, NORMAL, HIGH, EXTREME
    volatility_pct: float = 0.0  # Current volatility as percentage
    position_size_mult: float = 1.0  # Multiplier for position size (0.5-1.2)
    # Efficiency Ratio (Kaufman) - trend quality
    efficiency_ratio: float = 0.0  # 0-1, higher = stronger trend
    er_regime: str = "MIXED"  # CHOPPY, MIXED, TRENDING, STRONG_TREND
    # KAMA (Kaufman Adaptive Moving Average) - adaptive trend following
    kama: float = 0.0  # Current KAMA value
    kama_slope: float = 0.0  # KAMA slope (% change over 5 bars)

    def to_dict(self) -> dict[str, object]:
        return {
            "symbol": self.symbol,
            "score": round(self.score, 1),
            "confidence": round(self.confidence * 100, 1),
            "direction": self.direction,
            "entry_quality": self.entry_quality,
            "recommendation": self.recommendation,
            "price": round(self.price, 2),
            "stop_loss": round(self.stop_loss, 2),
            "target": round(self.target, 2),
            "risk_reward": round(self.risk_reward, 2),
            "components": {k: round(v, 1) for k, v in self.components.items()},
            "volatility_regime": self.volatility_regime,
            "volatility_pct": round(self.volatility_pct, 2),
            "position_size_mult": round(self.position_size_mult, 2),
            "efficiency_ratio": round(self.efficiency_ratio, 3),
            "er_regime": self.er_regime,
            "kama": round(self.kama, 4),
            "kama_slope": round(self.kama_slope, 4),
        }


class UnifiedSignalScorer:
    """
    Generates unified trading signals by combining multiple technical factors.

    This is designed for practical trading:
    - Works with any timeframe data
    - Provides continuous signals (not just crossovers)
    - Includes stop/target suggestions
    - Calculates risk/reward
    """

    def __init__(
        self,
        ema_fast: int = DEFAULT_EMA_FAST,
        ema_slow: int = DEFAULT_EMA_SLOW,
        ema_trend: int = DEFAULT_EMA_TREND,
        rsi_period: int = DEFAULT_RSI_PERIOD,
        atr_period: int = DEFAULT_ATR_PERIOD,
        adx_period: int = DEFAULT_ADX_PERIOD,
        bb_period: int = DEFAULT_BB_PERIOD,
        bb_std: float = DEFAULT_BB_STD,
        # Previously module-level only — now overridable for optimizer
        macd_fast: int = MACD_FAST,
        macd_slow: int = MACD_SLOW,
        macd_signal: int = MACD_SIGNAL,
        roc_short: int = ROC_SHORT,
        roc_medium: int = ROC_MEDIUM,
        roc_long: int = ROC_LONG,
        obv_ema_period: int = OBV_EMA_PERIOD,
        volume_avg_bars: int = VOLUME_SMA_PERIOD,
        er_period: int = ER_PERIOD,
        kama_fast: int = KAMA_FAST_PERIOD,
        kama_slow: int = KAMA_SLOW_PERIOD,
        kama_slope_bars: int = KAMA_SLOPE_BARS,
        weights_trending: dict[str, float] | None = None,
        weights_ranging: dict[str, float] | None = None,
    ) -> None:
        self.ema_fast = ema_fast
        self.ema_slow = ema_slow
        self.ema_trend = ema_trend
        self.rsi_period = rsi_period
        self.atr_period = atr_period
        self.adx_period = adx_period
        self.bb_period = bb_period
        self.bb_std = bb_std
        self.macd_fast = macd_fast
        self.macd_slow = macd_slow
        self.macd_signal = macd_signal
        self.roc_short = roc_short
        self.roc_medium = roc_medium
        self.roc_long = roc_long
        self.obv_ema_period = obv_ema_period
        self.volume_avg_bars = volume_avg_bars
        self.er_period = er_period
        self.kama_fast = kama_fast
        self.kama_slow = kama_slow
        self.kama_slope_bars = kama_slope_bars

        # Configurable score weights (M3)
        self.weights_trending = weights_trending or DEFAULT_WEIGHTS_TRENDING.copy()
        self.weights_ranging = weights_ranging or DEFAULT_WEIGHTS_RANGING.copy()

        # Indicator cache for repeated calculations (M2)
        self._indicator_cache: dict[int, pd.DataFrame] = {}
        self._cache_lock = threading.Lock()

        # Cross-asset macro scorer (AUDUSD-FX only)
        self._macro_scorer = MacroScorer()

    @classmethod
    def from_params(cls, params: dict[str, Any]) -> UnifiedSignalScorer:
        """Factory method: create scorer from a flat dict of param overrides.

        Maps optimizer-friendly param names to constructor kwargs.
        Unknown keys are silently ignored for forward compatibility.
        """
        # Map alternate names (e.g. bollinger_std → bb_std, ema_medium → ema_slow)
        name_map = {
            "ema_medium": "ema_slow",
            "bollinger_period": "bb_period",
            "bollinger_std": "bb_std",
            "volume_sma_period": "volume_avg_bars",
        }
        mapped: dict[str, Any] = {}
        for k, v in params.items():
            mapped[name_map.get(k, k)] = v

        # atr_adx_period maps to both atr_period and adx_period
        if "atr_adx_period" in params:
            mapped["atr_period"] = params["atr_adx_period"]
            mapped["adx_period"] = params["atr_adx_period"]

        # Filter to only valid __init__ kwargs
        valid_keys = set(inspect.signature(cls.__init__).parameters.keys()) - {"self"}
        filtered = {k: v for k, v in mapped.items() if k in valid_keys}
        return cls(**filtered)

    def clear_cache(self) -> None:
        """Clear the indicator cache (M2). Useful for testing or memory management."""
        with self._cache_lock:
            self._indicator_cache.clear()

    def _validate_dataframe(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Validate DataFrame has required structure and return a normalized copy (M4, M6).

        IMPORTANT: Returns a copy to avoid mutating the caller's DataFrame.

        Args:
            df: DataFrame to validate

        Returns:
            Validated and normalized copy of the DataFrame

        Raises:
            TypeError: If df is not a DataFrame or has wrong index type
            ValueError: If required columns are missing or DataFrame is empty
        """
        if not isinstance(df, pd.DataFrame):
            raise TypeError(f"Expected DataFrame, got {type(df).__name__}")

        if df.empty:
            raise ValueError("DataFrame is empty")

        # Make a copy to avoid mutating the caller's DataFrame
        df = df.copy()

        # Validate DatetimeIndex (M4)
        if not isinstance(df.index, pd.DatetimeIndex):
            # Try to convert if possible, otherwise warn
            try:
                df.index = pd.to_datetime(df.index)
            except (ValueError, TypeError):
                logger.warning(
                    f"DataFrame index is {type(df.index).__name__}, not DatetimeIndex. "
                    "Some time-based operations may fail."
                )

        # Normalize column names to lowercase
        df.columns = df.columns.str.lower()

        # Validate required columns exist
        required_columns = ["open", "high", "low", "close", "volume"]
        missing_columns = [col for col in required_columns if col not in df.columns]
        if missing_columns:
            raise ValueError(f"Missing required OHLCV columns: {missing_columns}")

        return df

    def _get_cache_key(self, df: pd.DataFrame, symbol: str = "") -> int:
        """
        Generate cache key from DataFrame shape, last timestamp, and symbol (M2).

        Includes symbol in the cache key to prevent collisions when scanning
        multiple symbols with identical DataFrame shapes and timestamps.
        """
        last_idx = str(df.index[-1]) if len(df) > 0 else ""
        # Include first close price too for additional uniqueness
        first_close = df["close"].iloc[0] if len(df) > 0 else 0
        last_close = df["close"].iloc[-1] if len(df) > 0 else 0
        return hash((symbol, len(df), last_idx, first_close, last_close))

    def calculate_indicators(
        self, df: pd.DataFrame, use_cache: bool = True, symbol: str = ""
    ) -> pd.DataFrame:
        """
        Calculate all required technical indicators.

        Args:
            df: DataFrame with OHLCV data
            use_cache: Whether to use cached results if available (M2)
            symbol: Symbol name for cache key uniqueness (prevents collisions)

        Returns:
            DataFrame with calculated indicators

        Raises:
            TypeError: If df is not a DataFrame
            ValueError: If required columns are missing
        """
        # Validate input and get normalized copy (M4, M6)
        # _validate_dataframe returns a copy, so we don't need df.copy() here
        df = self._validate_dataframe(df)

        # Check cache (M2) - now includes symbol for unique keys
        cache_key = 0
        if use_cache:
            cache_key = self._get_cache_key(df, symbol)
            with self._cache_lock:
                if cache_key in self._indicator_cache:
                    return self._indicator_cache[cache_key].copy()

        # EMAs
        df["ema_fast"] = df["close"].ewm(span=self.ema_fast, adjust=False).mean()
        df["ema_slow"] = df["close"].ewm(span=self.ema_slow, adjust=False).mean()
        df["ema_trend"] = df["close"].ewm(span=self.ema_trend, adjust=False).mean()

        # RSI
        delta = df["close"].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=self.rsi_period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=self.rsi_period).mean()
        rs = gain / loss.replace(0, np.nan)  # pyright: ignore[reportAttributeAccessIssue]  # Avoid division by zero
        df["rsi"] = 100 - (100 / (1 + rs))
        df["rsi"] = df["rsi"].fillna(50)  # Default to neutral RSI when undefined

        # MACD (using instance params)
        ema_fast_macd = df["close"].ewm(span=self.macd_fast, adjust=False).mean()
        ema_slow_macd = df["close"].ewm(span=self.macd_slow, adjust=False).mean()
        df["macd"] = ema_fast_macd - ema_slow_macd
        df["macd_signal"] = df["macd"].ewm(span=self.macd_signal, adjust=False).mean()
        df["macd_hist"] = df["macd"] - df["macd_signal"]

        # ATR
        high_low = df["high"] - df["low"]
        high_close = np.abs(df["high"] - df["close"].shift())
        low_close = np.abs(df["low"] - df["close"].shift())
        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        df["atr"] = tr.ewm(
            alpha=1.0 / self.atr_period, min_periods=self.atr_period, adjust=False
        ).mean()
        df["atr_pct"] = df["atr"] / df["close"].replace(0, np.nan) * 100

        # Bollinger Bands
        df["bb_middle"] = df["close"].rolling(window=self.bb_period).mean()
        bb_std = df["close"].rolling(window=self.bb_period).std()
        df["bb_upper"] = df["bb_middle"] + (self.bb_std * bb_std)
        df["bb_lower"] = df["bb_middle"] - (self.bb_std * bb_std)
        df["bb_width"] = (df["bb_upper"] - df["bb_lower"]) / df["bb_middle"].replace(0, np.nan)
        df["bb_width"] = df["bb_width"].fillna(0)

        # Bollinger position (-1 to +1, where -1 = at lower band, +1 = at upper band)
        bb_range = (df["bb_upper"] - df["bb_lower"]).replace(0, np.nan)
        df["bb_position"] = (df["close"] - df["bb_lower"]) / bb_range * 2 - 1
        df["bb_position"] = df["bb_position"].fillna(0)

        # IBS (Internal Bar Strength) - where close falls within the day's range
        # IBS = (Close - Low) / (High - Low)
        # 0 = closed at low, 1 = closed at high, 0.5 = midpoint
        hl_range = df["high"] - df["low"]
        df["ibs"] = ((df["close"] - df["low"]) / hl_range.replace(0, np.nan)).fillna(0.5)

        # ADX (simplified)
        plus_dm = df["high"].diff()
        minus_dm = -df["low"].diff()
        plus_dm = plus_dm.where((plus_dm > minus_dm) & (plus_dm > 0), 0)
        minus_dm = minus_dm.where((minus_dm > plus_dm) & (minus_dm > 0), 0)

        tr_smooth = tr.rolling(window=self.adx_period).sum().replace(0, np.nan)  # pyright: ignore[reportAttributeAccessIssue]
        plus_di = 100 * (plus_dm.rolling(window=self.adx_period).sum() / tr_smooth)
        minus_di = 100 * (minus_dm.rolling(window=self.adx_period).sum() / tr_smooth)
        dx = 100 * np.abs(plus_di - minus_di) / (plus_di + minus_di).replace(0, np.nan)  # pyright: ignore[reportAttributeAccessIssue]
        df["adx"] = dx.rolling(window=self.adx_period).mean()
        df["plus_di"] = plus_di
        df["minus_di"] = minus_di

        # Rate of Change (protect against division by zero for shifted values)
        shifted_short = df["close"].shift(self.roc_short).replace(0, np.nan)
        shifted_medium = df["close"].shift(self.roc_medium).replace(0, np.nan)
        shifted_long = df["close"].shift(self.roc_long).replace(0, np.nan)
        df["roc_5"] = ((df["close"] / shifted_short) - 1) * 100
        df["roc_10"] = ((df["close"] / shifted_medium) - 1) * 100
        df["roc_20"] = ((df["close"] / shifted_long) - 1) * 100

        # Volume indicators (using instance params)
        df["volume_sma"] = df["volume"].rolling(window=self.volume_avg_bars).mean()
        df["volume_ratio"] = df["volume"] / df["volume_sma"].replace(0, np.nan)

        # OBV (fill NaN on first row from diff with 0)
        df["obv"] = (np.sign(df["close"].diff()).fillna(0) * df["volume"]).cumsum()  # pyright: ignore[reportAttributeAccessIssue]
        df["obv_ema"] = df["obv"].ewm(span=self.obv_ema_period, adjust=False).mean()

        # Efficiency Ratio (Kaufman) - using instance params
        # ER = |Price Change| / Sum(|Daily Changes|)
        # High ER (>0.3) = strong trend, use momentum strategies
        # Low ER (<0.2) = choppy market, use mean reversion or skip
        price_change = np.abs(df["close"] - df["close"].shift(self.er_period))
        volatility_sum = df["close"].diff().abs().rolling(window=self.er_period).sum()
        df["efficiency_ratio"] = price_change / volatility_sum.replace(0, np.nan)  # pyright: ignore[reportAttributeAccessIssue]
        df["efficiency_ratio"] = df["efficiency_ratio"].fillna(0)

        # ER trend classification
        # 0.0-0.2 = CHOPPY, 0.2-0.3 = MIXED, 0.3-0.5 = TRENDING, >0.5 = STRONG_TREND
        df["er_regime"] = pd.cut(
            df["efficiency_ratio"],
            bins=[-np.inf, 0.2, 0.3, 0.5, np.inf],
            labels=["CHOPPY", "MIXED", "TRENDING", "STRONG_TREND"],
        )

        # KAMA (Kaufman Adaptive Moving Average)
        # Adapts smoothing based on Efficiency Ratio:
        # - High ER (trending): acts like fast EMA (2-period)
        # - Low ER (choppy): acts like slow SMA (30-period)
        df["kama"] = self._calculate_kama(df["close"], df["efficiency_ratio"])  # pyright: ignore[reportArgumentType]

        # KAMA slope (% change over N bars) - indicates trend direction/strength
        kama_prev = df["kama"].shift(self.kama_slope_bars)
        df["kama_slope"] = ((df["kama"] - kama_prev) / kama_prev.replace(0, np.nan)) * 100
        df["kama_slope"] = df["kama_slope"].fillna(0)

        # Store in cache (M2)
        if use_cache:
            with self._cache_lock:
                # Limit cache size to prevent memory issues
                # 100 entries = ~100 symbols * ~50KB each = ~5MB max memory usage
                if len(self._indicator_cache) > 100:
                    self._indicator_cache.clear()
                self._indicator_cache[cache_key] = df.copy()

        return df

    def _calculate_kama(
        self,
        close: pd.Series,
        efficiency_ratio: pd.Series,
        fast_period: int | None = None,
        slow_period: int | None = None,
    ) -> pd.Series:
        """
        Calculate Kaufman Adaptive Moving Average (KAMA).

        KAMA adapts its smoothing constant based on the Efficiency Ratio:
        - In trending markets (high ER): KAMA moves fast like a 2-period EMA
        - In choppy markets (low ER): KAMA moves slow like a 30-period SMA

        Args:
            close: Close prices
            efficiency_ratio: Pre-calculated ER values (0-1)
            fast_period: Fast EMA equivalent period (default: self.kama_fast)
            slow_period: Slow EMA equivalent period (default: self.kama_slow)

        Returns:
            KAMA series
        """
        if fast_period is None:
            fast_period = self.kama_fast
        if slow_period is None:
            slow_period = self.kama_slow
        # Smoothing constants
        fast_sc = 2 / (fast_period + 1)  # ~0.667
        slow_sc = 2 / (slow_period + 1)  # ~0.065

        # Calculate adaptive smoothing constant
        # SC = (ER * (fast_sc - slow_sc) + slow_sc)^2
        # Squaring amplifies the difference between trending and choppy markets
        sc = (efficiency_ratio * (fast_sc - slow_sc) + slow_sc) ** 2

        # PERF FIX: Use numpy arrays directly instead of pandas .iloc accessor
        # This is ~10x faster for typical DataFrame sizes (200-500 rows)
        close_values = close.values.astype(float)
        sc_values = sc.values
        kama_values = np.empty_like(close_values)
        kama_values[0] = close_values[0]

        # Calculate KAMA iteratively using numpy arrays
        # KAMA[i] = KAMA[i-1] + SC[i] * (Close[i] - KAMA[i-1])
        for i in range(1, len(close_values)):
            if not np.isnan(sc_values[i]):
                kama_values[i] = kama_values[i - 1] + sc_values[i] * (
                    close_values[i] - kama_values[i - 1]
                )
            else:
                kama_values[i] = kama_values[i - 1]

        return pd.Series(kama_values, index=close.index)

    def score_trend(self, df: pd.DataFrame) -> tuple[float, dict[str, object]]:
        """
        Score trend strength (-100 to +100).

        Bullish when:
        - Price above EMAs and KAMA
        - EMAs aligned (fast > slow > trend)
        - ADX high with +DI > -DI
        - KAMA slope positive (adaptive trend confirmation)

        Args:
            df: DataFrame with calculated indicators (from calculate_indicators)

        Returns:
            Tuple of (score, details_dict) where score is -100 to +100
        """
        row = df.iloc[-1]
        details: dict[str, object] = {}

        score: float = 0

        # EMA alignment (30% of trend score) - reduced from 40% to make room for KAMA
        if row["close"] > row["ema_fast"] > row["ema_slow"] > row["ema_trend"]:
            ema_score = 30
            details["ema_alignment"] = "bullish_aligned"
        elif row["close"] < row["ema_fast"] < row["ema_slow"] < row["ema_trend"]:
            ema_score = -30
            details["ema_alignment"] = "bearish_aligned"
        elif row["close"] > row["ema_trend"]:
            ema_score = 12
            details["ema_alignment"] = "above_trend"
        elif row["close"] < row["ema_trend"]:
            ema_score = -12
            details["ema_alignment"] = "below_trend"
        else:
            ema_score = 0
            details["ema_alignment"] = "mixed"

        score += ema_score

        # KAMA position and slope (25% of trend score) - NEW adaptive trend
        # KAMA is smarter than EMA: fast in trends, slow in chop
        kama = row["kama"] if not np.isnan(row.get("kama", np.nan)) else row["ema_trend"]
        kama_slope = row["kama_slope"] if not np.isnan(row.get("kama_slope", np.nan)) else 0

        # Price position relative to KAMA
        # Guard against zero and NaN values
        kama_position = (row["close"] - kama) / kama * 100 if kama > 0 and not np.isnan(kama) else 0

        # KAMA contribution: position (15 pts max) + slope (10 pts max)
        # Position: above/below KAMA
        kama_pos_score = float(np.clip(kama_position * 5, -15, 15))

        # Slope: KAMA direction (positive slope = uptrend)
        kama_slope_score = float(np.clip(kama_slope * 5, -10, 10))

        kama_score = kama_pos_score + kama_slope_score
        score += kama_score

        details["kama"] = round(kama, 4)
        details["kama_slope"] = round(kama_slope, 4)
        details["kama_position_pct"] = round(kama_position, 2)

        # ADX strength (25% of trend score) - reduced from 30%
        adx = row["adx"] if not np.isnan(row["adx"]) else 20
        # Check both plus_di and minus_di for NaN
        plus_di_val = row["plus_di"]
        minus_di_val = row["minus_di"]
        di_diff = (
            plus_di_val - minus_di_val
            if not np.isnan(plus_di_val) and not np.isnan(minus_di_val)
            else 0
        )

        # ADX > 25 indicates strong trend (industry standard threshold)
        # ADX normalized to 0-1 range (divided by 50, as ADX rarely exceeds 50)
        if adx > 25:
            adx_score = 25 * np.sign(di_diff) * min(adx / 50, 1)
        else:
            adx_score = 8 * np.sign(di_diff) if adx > 15 else 0

        score += adx_score
        details["adx"] = round(adx, 1)
        details["di_diff"] = round(di_diff, 1)

        # Price distance from EMA (20% of trend score) - reduced from 30%
        # Guard against division by zero
        ema_trend_val = row["ema_trend"]
        if abs(ema_trend_val) < 1e-9 or np.isnan(ema_trend_val):
            ema_dist = 0
        else:
            ema_dist = (row["close"] - ema_trend_val) / ema_trend_val * 100
        dist_score = float(np.clip(ema_dist * 8, -20, 20))
        score += dist_score
        details["ema_distance_pct"] = round(ema_dist, 2)

        return float(np.clip(score, -100, 100)), details

    def score_momentum(self, df: pd.DataFrame) -> tuple[float, dict[str, object]]:
        """
        Score momentum (-100 to +100).

        Uses RSI, MACD histogram, and rate of change.

        Args:
            df: DataFrame with calculated indicators (from calculate_indicators)

        Returns:
            Tuple of (score, details_dict) where score is -100 to +100
        """
        row = df.iloc[-1]
        details: dict[str, object] = {}
        score: float = 0

        # RSI contribution (35% of momentum score)
        # Continuous formula: maps 0-100 RSI to -35 to +35 score
        # RSI 50 = 0 (neutral), RSI 70 = 35 (overbought), RSI 30 = -35 (oversold)
        # Beyond 70/30, score fades toward 0 (momentum exhaustion in extreme zones)
        # 70/30 are standard RSI overbought/oversold thresholds (Wilder, 1978)
        rsi = row["rsi"] if not np.isnan(row["rsi"]) else 50
        if rsi > 70:
            # Overbought: score peaks at 70 (35) and fades toward 0 at RSI 100
            # Still positive (bullish momentum) but declining as extreme overbought
            rsi_score = 35 * (1 - (rsi - 70) / 30)  # 70->35, 100->0
            rsi_score = max(rsi_score, 0)  # Never negative for overbought
        elif rsi < 30:
            # Oversold: score peaks at 30 (-35) and fades toward 0 at RSI 0
            # Still negative (bearish momentum) but declining as extreme oversold
            rsi_score = -35 * (1 - (30 - rsi) / 30)  # 30->-35, 0->0
            rsi_score = min(rsi_score, 0)  # Never positive for oversold
        else:
            # Linear mapping: 30->-35, 50->0, 70->35
            rsi_score = (rsi - 50) * 35 / 20

        score += rsi_score
        details["rsi"] = round(rsi, 1)

        # MACD histogram contribution (35%)
        macd_hist = row["macd_hist"] if not np.isnan(row["macd_hist"]) else 0
        # Normalize MACD histogram by ATR (guard against NaN and zero)
        atr_val = row["atr"]
        atr = atr_val if not np.isnan(atr_val) and atr_val > 0 else 1
        macd_normalized = macd_hist / atr
        macd_score = float(np.clip(macd_normalized * 100, -35, 35))
        score += macd_score
        details["macd_hist"] = round(macd_hist, 3)

        # Rate of change contribution (30%)
        roc_5 = row["roc_5"] if not np.isnan(row["roc_5"]) else 0
        roc_10 = row["roc_10"] if not np.isnan(row["roc_10"]) else 0
        roc_20 = row["roc_20"] if not np.isnan(row["roc_20"]) else 0
        avg_roc = (roc_5 + roc_10 + roc_20) / 3
        roc_score = float(np.clip(avg_roc * 10, -30, 30))
        score += roc_score
        details["roc_5"] = round(roc_5, 2)
        details["roc_10"] = round(roc_10, 2)
        details["roc_20"] = round(roc_20, 2)

        return float(np.clip(score, -100, 100)), details

    def score_volatility(self, df: pd.DataFrame) -> tuple[float, dict[str, object]]:
        """
        Score volatility context (-100 to +100).

        High volatility = more extreme scores (trend continuation).
        Low volatility = muted scores (breakout potential).

        Args:
            df: DataFrame with calculated indicators (from calculate_indicators)

        Returns:
            Tuple of (score, details_dict) where score is -100 to +100
        """
        row = df.iloc[-1]
        details = {}

        # ATR percentile (compare current ATR to recent history)
        atr_history = df["atr"].dropna()
        if len(atr_history) >= 20:
            atr_percentile = (atr_history < row["atr"]).mean() * 100
        else:
            atr_percentile = 50

        details["atr_percentile"] = round(atr_percentile, 1)

        # Bollinger width percentile
        bb_history = df["bb_width"].dropna()
        if len(bb_history) >= 20:
            bb_percentile = (bb_history < row["bb_width"]).mean() * 100
        else:
            bb_percentile = 50

        details["bb_width_percentile"] = round(bb_percentile, 1)

        # Score based on Bollinger position
        bb_pos = row["bb_position"] if not np.isnan(row["bb_position"]) else 0

        # When at extremes of BB, score moves in that direction
        if bb_pos > 0.5:  # Upper half of bands
            score = 30 + (bb_pos - 0.5) * 80  # 30 to 70
        elif bb_pos < -0.5:  # Lower half of bands
            score = -30 + (bb_pos + 0.5) * 80  # -30 to -70
        else:
            score = bb_pos * 60  # -30 to 30

        # Modify based on volatility regime
        if atr_percentile > 75:  # High volatility
            score *= 1.2  # Amplify signals
            details["volatility_regime"] = "HIGH"
        elif atr_percentile < 25:  # Low volatility
            score *= 0.8  # Dampen signals
            details["volatility_regime"] = "LOW"
        else:
            details["volatility_regime"] = "NORMAL"

        details["bb_position"] = round(bb_pos, 2)

        return float(np.clip(score, -100, 100)), details

    def score_volume(self, df: pd.DataFrame) -> tuple[float, dict[str, object]]:
        """
        Score volume confirmation (-100 to +100).

        Volume should confirm price direction.

        Args:
            df: DataFrame with calculated indicators (from calculate_indicators)

        Returns:
            Tuple of (score, details_dict) where score is -100 to +100
        """
        row = df.iloc[-1]
        details = {}

        # Volume ratio
        vol_ratio = row["volume_ratio"] if not np.isnan(row["volume_ratio"]) else 1
        details["volume_ratio"] = round(vol_ratio, 2)

        # Price direction (using roc_short bars, with length check)
        lookback = self.roc_short + 1
        if len(df) >= lookback:
            close_prev = df["close"].iloc[-lookback]
            # Guard against zero or near-zero prices
            if abs(close_prev) > 1e-9:
                price_change = (df["close"].iloc[-1] - close_prev) / close_prev * 100
            else:
                price_change = 0
        else:
            # Fallback for short dataframes
            price_change = 0

        # OBV trend
        obv_trend = row["obv"] - row["obv_ema"] if not np.isnan(row["obv_ema"]) else 0

        # Score based on volume confirming price
        if price_change > 0:  # Price up
            score = (50 + min(vol_ratio - 1, 1) * 50) if vol_ratio > 1.2 else 25
        elif price_change < 0:  # Price down
            score = (-50 - min(vol_ratio - 1, 1) * 50) if vol_ratio > 1.2 else -25
        else:
            score = 0

        # OBV confirmation (multipliers from config)
        if np.sign(obv_trend) == np.sign(price_change):
            score *= OBV_CONFIRM_MULT
            details["obv_confirms"] = True
        else:
            score *= OBV_DIVERGE_MULT
            details["obv_confirms"] = False

        return float(np.clip(score, -100, 100)), details

    def score_mean_reversion(self, df: pd.DataFrame) -> tuple[float, dict[str, object]]:
        """
        Score mean reversion potential (-100 to +100).

        Contrarian signal - high when price is extended from mean.

        Args:
            df: DataFrame with calculated indicators (from calculate_indicators)

        Returns:
            Tuple of (score, details_dict) where score is -100 to +100
        """
        row = df.iloc[-1]
        details: dict[str, object] = {}

        # Distance from 20-period SMA (guard against division by zero)
        bb_middle = row["bb_middle"]
        if abs(bb_middle) < 1e-9 or np.isnan(bb_middle):
            sma_dist = 0
        else:
            sma_dist = (row["close"] - bb_middle) / bb_middle * 100
        details["sma_distance_pct"] = round(sma_dist, 2)

        # Bollinger position
        bb_pos = row["bb_position"] if not np.isnan(row["bb_position"]) else 0

        # RSI for extremes
        rsi = row["rsi"] if not np.isnan(row["rsi"]) else 50

        # Mean reversion score (opposite to extended direction)
        score: float
        if bb_pos > 0.9:  # Near upper band
            score = -50 - (bb_pos - 0.9) * 500  # -50 to -100
            details["condition"] = "OVERBOUGHT"
        elif bb_pos < -0.9:  # Near lower band
            score = 50 + (-0.9 - bb_pos) * 500  # 50 to 100
            details["condition"] = "OVERSOLD"
        else:
            # Mild reversion tendency
            score = -bb_pos * 30
            details["condition"] = "NORMAL"

        # Amplify if RSI confirms
        if (rsi > 70 and bb_pos > 0.5) or (rsi < 30 and bb_pos < -0.5):
            score *= 1.3
            details["rsi_confirms"] = True
        else:
            details["rsi_confirms"] = False

        # IBS (Internal Bar Strength) component: ±10 points
        # Only fires when both IBS extreme AND Bollinger position confirms
        # Research: Sharpe 2.11 over 25 years when combined with BB (Connors)
        ibs = row["ibs"] if not np.isnan(row["ibs"]) else 0.5
        ibs_modifier = 0.0
        if ibs < 0.2 and bb_pos < -0.3:
            # Closed near low + below lower BB → strong oversold reversal signal
            ibs_modifier = 10.0
        elif ibs > 0.8 and bb_pos > 0.3:
            # Closed near high + above upper BB → overbought, expect pullback
            ibs_modifier = -10.0
        score += ibs_modifier
        details["ibs"] = round(ibs, 3)
        details["ibs_modifier"] = ibs_modifier

        return float(np.clip(score, -100, 100)), details

    # ─── Overridable hooks (Template Method pattern) ────────────────────
    # Subclasses (e.g. CfdIndexScorer) override these to customize scoring
    # without copying the 300-line generate_signal() method.

    def _neutralize_volume(
        self, symbol: str, volume_score: float, volume_details: dict[str, object]
    ) -> float:
        """Hook: neutralize volume score for instruments with unreliable volume.

        Base implementation: zeros volume for forex only (Yahoo OTC volume meaningless).
        """
        if is_forex(symbol):
            volume_details["neutralized"] = True
            return 0.0
        return volume_score

    def _select_weights(self, symbol: str, adx: float) -> dict[str, float]:
        """Hook: select component weight allocation based on market regime.

        Base implementation: forex weights, trending weights (ADX>30), or ranging weights.
        """
        if is_forex(symbol):
            return FOREX_WEIGHTS
        if adx > ADX_TREND_THRESHOLD:
            return self.weights_trending
        return self.weights_ranging

    def _apply_post_composition(
        self,
        symbol: str,
        composite_score: float,
        major_trend_up: bool,
        major_trend_strength: float,
        trendiness: float,
    ) -> tuple[float, float]:
        """Hook: apply post-composition adjustments (trend penalties, choppy filter, macro).

        Returns (adjusted_score, macro_score) so macro_score can be stored in components.
        Base implementation: counter-trend penalty, trend-aligned boost, choppy filter, macro overlay.
        """
        if not is_forex(symbol):
            if major_trend_strength > 0.1 and (
                (major_trend_up and composite_score < 0)
                or (not major_trend_up and composite_score > 0)
            ):
                composite_score *= COUNTER_TREND_PENALTY

            trend_aligned = (major_trend_up and composite_score > 0) or (
                not major_trend_up and composite_score < 0
            )
            if major_trend_strength > 0.2 and trend_aligned:
                composite_score *= TREND_ALIGNED_BOOST

            if trendiness < 30:
                composite_score *= CHOPPY_MARKET_MULT
            elif trendiness < 40:
                composite_score *= MODERATE_CHOP_MULT
            elif trendiness > 60:
                composite_score *= TRENDING_MARKET_MULT

        macro_score = self._macro_scorer.get_macro_score(symbol)
        composite_score = float(np.clip(composite_score + macro_score, -100, 100))
        return composite_score, macro_score

    def _classify_quality(self, confidence: float, abs_score: float) -> str:
        """Hook: classify entry quality from confidence and absolute score.

        Base thresholds (stocks/crypto):
            EXCELLENT: confidence >= 0.8 AND |score| >= 40
            GOOD:      confidence >= 0.6 AND |score| >= 25
            FAIR:      confidence >= 0.4 OR  |score| >= 15
            POOR:      else

        Override in subclasses (ForexScorer, CfdIndexScorer) to use
        market-appropriate thresholds.
        """
        if confidence >= 0.8 and abs_score >= 40:
            return "EXCELLENT"
        if confidence >= 0.6 and abs_score >= 25:
            return "GOOD"
        if confidence >= 0.4 or abs_score >= 15:
            return "FAIR"
        return "POOR"

    def generate_signal(self, df: pd.DataFrame, symbol: str = "UNKNOWN") -> TradingSignal:
        """
        Generate a unified trading signal.

        Args:
            df: DataFrame with OHLCV data (needs at least MIN_BARS_REQUIRED bars)
            symbol: Symbol name for the signal

        Returns:
            TradingSignal with complete analysis

        Raises:
            TypeError: If df is not a DataFrame
            ValueError: If DataFrame is missing required columns
        """
        if len(df) < MIN_BARS_REQUIRED:
            # Return neutral signal for insufficient data (M6: consistent return, not exception)
            # Safely get price - check column exists and df not empty
            try:
                price = df["close"].iloc[-1] if not df.empty and "close" in df.columns else 0
            except (KeyError, IndexError):
                price = 0
            return TradingSignal(
                symbol=symbol,
                score=0,
                confidence=0,
                direction="NEUTRAL",
                entry_quality="POOR",
                recommendation=f"Insufficient data (need {MIN_BARS_REQUIRED} bars, got {len(df)})",
                components={},
                price=price,
                stop_loss=0,
                target=0,
                risk_reward=0,
                timestamp=datetime.now(tz=UTC),
            )

        # Calculate all indicators (pass symbol for unique cache key)
        df = self.calculate_indicators(df, symbol=symbol)
        row = df.iloc[-1]

        # Determine major trend direction (using 50-period EMA slope)
        ema_trend = row["ema_trend"]
        ema_trend_prev = df["ema_trend"].iloc[-10] if len(df) >= 10 else ema_trend
        major_trend_up = ema_trend > ema_trend_prev
        # Guard against division by zero in EMA trend slope calculation
        if abs(ema_trend) >= 1e-9:
            major_trend_strength = abs(ema_trend - ema_trend_prev) / ema_trend * 100  # % change
        else:
            major_trend_strength = 0

        # Calculate "trendiness" score (0-100) - higher = more trending, lower = more choppy
        # Uses ADX and directional consistency
        adx = row["adx"] if not np.isnan(row["adx"]) else 20
        recent_closes = df["close"].iloc[-20:].values
        num_closes = len(recent_closes)
        if num_closes >= 2:
            up_moves = np.sum(np.diff(recent_closes) > 0)
            # Use actual number of moves (num_closes - 1) instead of hardcoded 19
            num_moves = num_closes - 1
            consistency = (
                max(up_moves, num_moves - up_moves) / num_moves * 100
            )  # How consistent is direction?
        else:
            consistency = 50  # Neutral if insufficient data
        trendiness = (adx / 50 * 50) + (consistency / 100 * 50)  # ADX + consistency combined
        trendiness = min(max(trendiness, 0), 100)

        # Score each component
        trend_score, trend_details = self.score_trend(df)
        momentum_score, momentum_details = self.score_momentum(df)
        volatility_score, volatility_details = self.score_volatility(df)
        volume_score, volume_details = self.score_volume(df)
        reversion_score, _reversion_details = self.score_mean_reversion(df)

        # Neutralize volume for instruments with unreliable data (hook)
        volume_score = self._neutralize_volume(symbol, volume_score, volume_details)

        # Select weight allocation based on market regime (hook)
        weights = self._select_weights(symbol, adx)

        composite_score = (
            trend_score * weights["trend"]
            + momentum_score * weights["momentum"]
            + volatility_score * weights["volatility"]
            + volume_score * weights["volume"]
            + reversion_score * weights["reversion"]
        )

        # Post-composition adjustments: trend penalties, choppy filter, macro (hook)
        composite_score, macro_score = self._apply_post_composition(
            symbol, composite_score, major_trend_up, major_trend_strength, trendiness
        )

        # Determine direction
        if composite_score >= 40:
            direction = "STRONG_LONG"
        elif composite_score >= 15:
            direction = "LONG"
        elif composite_score <= -40:
            direction = "STRONG_SHORT"
        elif composite_score <= -15:
            direction = "SHORT"
        else:
            direction = "NEUTRAL"

        # Calculate confidence based on component agreement
        component_scores = [trend_score, momentum_score, volatility_score, volume_score]
        same_sign = sum(1 for s in component_scores if np.sign(s) == np.sign(composite_score))
        confidence = same_sign / len(component_scores)

        # Boost confidence if score is extreme
        if abs(composite_score) > 50:
            confidence = min(confidence * 1.2, 1.0)

        # Determine entry quality (hook: overridable per market type)
        entry_quality = self._classify_quality(confidence, abs(composite_score))

        # Calculate stop loss and target with volatility-adjusted ATR
        # Default ATR = 2% of price when not available (typical daily volatility for stocks)
        price = row["close"]
        # H1 fix: Guard against NaN/zero price before ATR fallback
        if price <= 0 or np.isnan(price):
            return TradingSignal(
                symbol=symbol,
                score=0,
                confidence=0,
                direction="NEUTRAL",
                entry_quality="POOR",
                recommendation="Invalid price (NaN or zero)",
                components={},
                price=0,
                stop_loss=0,
                target=0,
                risk_reward=0,
                timestamp=datetime.now(tz=UTC),
            )
        atr = row["atr"] if not np.isnan(row["atr"]) else price * 0.02

        # Adjust ATR multiplier based on volatility regime
        # Multipliers loaded from config.yaml scoring.volatility_stops section
        _atr_pctl = volatility_details.get("atr_percentile", 50)
        atr_percentile = float(_atr_pctl) if isinstance(_atr_pctl, (int, float)) else 50.0
        if is_forex(symbol):  # Forex: fixed ATR-based stops for mean-reversion
            stop_multiplier = FOREX_STOP_MULT
            target_multiplier = FOREX_TARGET_MULT
        elif atr_percentile > 75:  # High volatility - wider stops
            stop_multiplier = HIGH_VOL_STOP_MULT
            target_multiplier = HIGH_VOL_TARGET_MULT
        elif atr_percentile > 50:  # Normal volatility
            stop_multiplier = NORMAL_VOL_STOP_MULT
            target_multiplier = NORMAL_VOL_TARGET_MULT
        else:  # Low volatility - tighter stops, closer targets
            stop_multiplier = LOW_VOL_STOP_MULT
            target_multiplier = LOW_VOL_TARGET_MULT

        # Boost confidence if trend and momentum agree
        if (
            np.sign(trend_score) == np.sign(momentum_score)
            and abs(trend_score) > 20
            and abs(momentum_score) > 20
        ):
            confidence = min(confidence * 1.15, 1.0)
            # Also give more room to run in aligned trends
            target_multiplier *= TREND_MOMENTUM_BOOST

        # DEBUG: Log multipliers for diagnosis (2026-01-21)
        # F041: gate on isEnabledFor so a 400-symbol scan doesn't build
        # 800 formatted strings per cycle when DEBUG is off.
        if logger.isEnabledFor(logging.DEBUG):
            logger.debug(
                f"{symbol} target_multiplier={target_multiplier:.2f}, stop_multiplier={stop_multiplier:.2f}, atr_pct={atr_percentile:.0f}"
            )

        # Minimum stop distance: ATR-relative to preserve R:R ratio
        # Fixed 5% was killing R:R for low-volatility assets (2026-01-15)
        # Use stop_multiplier (not hardcoded 2.5) to preserve intended R:R
        # v3.50.0 fix: hardcoded 2.5 capped R:R at 1.68 max, blocking MAX portfolio
        # v3.58.3: Forex skips price floor entirely (reliable ATR, tight spreads)
        # v3.59.4: Reduced floor 2%→0.5% for stocks. 2% was 8.6x wider than ATR
        # for low-vol Japanese stocks (9432.T R:R=0.35 always rejected). Bug #70.
        if is_forex(symbol):
            min_stop_distance = stop_multiplier * atr
        else:
            min_stop_distance = max(stop_multiplier * atr, price * 0.005)

        if composite_score > 0:  # Long setup
            stop_loss = price - (stop_multiplier * atr)
            # Enforce minimum stop distance
            stop_loss = min(stop_loss, price - min_stop_distance)
            target = price + (target_multiplier * atr)
        else:  # Short setup
            stop_loss = price + (stop_multiplier * atr)
            # Enforce minimum stop distance
            stop_loss = max(stop_loss, price + min_stop_distance)
            target = price - (target_multiplier * atr)

        risk = abs(price - stop_loss)
        reward = abs(target - price)
        risk_reward = reward / risk if risk > 0 else 0

        # DEBUG: Log final stop/target calculation (2026-01-21)
        # F041: same isEnabledFor gate as the multipliers log above.
        if logger.isEnabledFor(logging.DEBUG):
            stop_dist_atr = abs(price - stop_loss) / atr if atr > 0 else 0
            target_dist_atr = abs(target - price) / atr if atr > 0 else 0
            logger.debug(
                f"{symbol} FINAL: price=${price:.2f}, stop=${stop_loss:.2f} ({stop_dist_atr:.2f}x), target=${target:.2f} ({target_dist_atr:.2f}x), RR={risk_reward:.3f}"
            )

        recommendation = self._generate_recommendation(
            direction,
            entry_quality,
            confidence,
            composite_score,
            trend_details,
            momentum_details,
        )

        # Calculate volatility regime and position size multiplier
        atr_pct = (atr / price) * 100 if price > 0 else 0  # ATR as % of price
        volatility_regime, position_size_mult = self._calculate_volatility_regime(
            atr_percentile, atr_pct
        )

        # Get Efficiency Ratio (Kaufman) for trend quality
        er_value = (
            row["efficiency_ratio"] if not np.isnan(row.get("efficiency_ratio", np.nan)) else 0.0
        )
        er_regime_val = row.get("er_regime", "MIXED")
        if pd.isna(er_regime_val):
            er_regime_val = "MIXED"

        # Get KAMA values for adaptive trend following
        kama_value = row["kama"] if not np.isnan(row.get("kama", np.nan)) else price
        kama_slope_value = row["kama_slope"] if not np.isnan(row.get("kama_slope", np.nan)) else 0.0

        return TradingSignal(
            symbol=symbol,
            score=composite_score,
            confidence=confidence,
            direction=direction,
            entry_quality=entry_quality,
            recommendation=recommendation,
            components={
                "trend": trend_score,
                "momentum": momentum_score,
                "volatility": volatility_score,
                "volume": volume_score,
                "reversion": reversion_score,
                "efficiency_ratio": er_value * 100,  # Scale to 0-100 for consistency
                "kama_contribution": _as_float(trend_details.get("kama_position_pct", 0))
                * 5,  # KAMA's contribution to score
                "macro": macro_score,
            },
            price=price,
            stop_loss=stop_loss,
            target=target,
            risk_reward=risk_reward,
            timestamp=datetime.now(tz=UTC),
            volatility_regime=volatility_regime,
            volatility_pct=atr_pct,
            position_size_mult=position_size_mult,
            efficiency_ratio=er_value,
            er_regime=str(er_regime_val),
            kama=kama_value,
            kama_slope=kama_slope_value,
        )

    def _generate_recommendation(
        self,
        direction: str,
        entry_quality: str,
        _confidence: float,
        score: float,
        trend_details: dict[str, Any],
        momentum_details: dict[str, Any],
    ) -> str:
        """Generate human-readable recommendation."""
        if direction == "NEUTRAL":
            return "No clear signal. Wait for better setup."

        dir_word = "long" if "LONG" in direction else "short"

        if entry_quality == "EXCELLENT":
            action = f"STRONG {dir_word.upper()} entry"
        elif entry_quality == "GOOD":
            action = f"Consider {dir_word} position"
        elif entry_quality == "FAIR":
            action = f"Weak {dir_word} setup"
        else:
            action = f"Avoid - poor {dir_word} setup"

        rsi = momentum_details.get("rsi", 50)
        ema = trend_details.get("ema_alignment", "mixed")

        details = f"RSI: {rsi:.0f}, EMA: {ema}"

        return f"{action}. {details}. Score: {score:+.0f}"

    def _calculate_volatility_regime(
        self, atr_percentile: float, _atr_pct: float
    ) -> tuple[str, float]:
        """
        Calculate volatility regime and position size multiplier.

        Args:
            atr_percentile: Current ATR percentile (0-100)
            atr_pct: ATR as percentage of price

        Returns:
            Tuple of (regime_name, position_size_multiplier)
        """
        # Classify volatility regime based on ATR percentile
        # ATR percentile tells us how current volatility compares to recent history
        # Thresholds: 85th = extreme, 70th = high, 30th = low (statistical percentiles)
        if atr_percentile >= 85:
            # Extreme volatility (top 15%) - significantly reduce position size
            regime = "EXTREME"
            multiplier = 0.5  # 50% position to limit risk in volatile conditions
        elif atr_percentile >= 70:
            # High volatility (top 30%) - reduce position size
            regime = "HIGH"
            multiplier = 0.7  # 70% position for elevated but manageable volatility
        elif atr_percentile >= 30:
            # Normal volatility (middle 40%) - standard position size
            regime = "NORMAL"
            multiplier = 1.0  # Full position in normal conditions
        else:
            # Low volatility (bottom 30%) - can increase position size, breakout may be coming
            regime = "LOW"
            multiplier = 1.2  # 120% position to capitalize on compressed volatility

        return regime, multiplier


def scan_with_unified_scorer(
    symbols: list[str], min_score: float = 20, interval: str = "5m"
) -> list[TradingSignal]:
    """
    Scan multiple symbols using the unified scorer.

    Args:
        symbols: List of symbols to scan
        min_score: Minimum absolute score to include
        interval: Timeframe interval ('5m', '15m', '1h', '4h', '1d')
                  Use '4h' for crypto which shows 61-80% win rates vs 31% on 5m

    Returns:
        List of TradingSignal sorted by absolute score
    """
    from src.market_data.live_fetcher import LiveMarketFetcher

    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()
    signals = []

    # Adjust days based on interval to ensure 100+ bars
    # 5m: 5 days = ~400 bars (market hours)
    # 15m: 10 days = ~400 bars
    # 1h: 15 days = ~100 bars
    # 4h: 30 days = ~180 bars (24/7 crypto)
    # 1d: 120 days = ~120 bars
    days_map = {
        "1m": 2,
        "2m": 3,
        "5m": 5,
        "15m": 10,
        "30m": 15,
        "1h": 20,
        "4h": 45,  # 45 days * 6 bars/day = 270 bars for crypto
        "1d": 150,
    }
    days = days_map.get(interval, 5)

    for symbol in symbols:
        try:
            df = fetcher.get_intraday_data(symbol, interval=interval, days=days)
            if len(df) >= MIN_BARS_REQUIRED:
                signal = scorer.generate_signal(df, symbol)
                if abs(signal.score) >= min_score:
                    signals.append(signal)
        except Exception as e:
            logger.warning(f"Error scanning {symbol}: {e}")

    # Sort by absolute score
    signals.sort(key=lambda x: abs(x.score), reverse=True)

    return signals


def print_scan_results(signals: list[TradingSignal]) -> None:
    """Print formatted scan results."""
    print("\n" + "=" * 80)
    print(f"UNIFIED SIGNAL SCAN - {datetime.now(tz=UTC).strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 80)

    if not signals:
        print("\nNo signals meet the minimum threshold.")
        return

    print(
        f"\n{'Symbol':<8} {'Score':>7} {'Direction':<12} {'Quality':<10} {'Price':>10} {'R:R':>6}"
    )
    print("-" * 80)

    for s in signals:
        print(
            f"{s.symbol:<8} {s.score:>6.1f}  {s.direction:<12} {s.entry_quality:<10} "
            f"${s.price:>9.2f} {s.risk_reward:>5.1f}x"
        )
        print(f"         {s.recommendation}")
        print()

    # Summary
    longs = [s for s in signals if "LONG" in s.direction]
    shorts = [s for s in signals if "SHORT" in s.direction]

    print("-" * 80)
    print(f"Found {len(signals)} signals: {len(longs)} bullish, {len(shorts)} bearish")

    if longs:
        best_long = max(longs, key=lambda x: x.score)
        print(
            f"Best LONG: {best_long.symbol} (Score: {best_long.score:.1f}, Entry: {best_long.entry_quality})"
        )

    if shorts:
        best_short = min(shorts, key=lambda x: x.score)
        print(
            f"Best SHORT: {best_short.symbol} (Score: {best_short.score:.1f}, Entry: {best_short.entry_quality})"
        )

    print("=" * 80 + "\n")


if __name__ == "__main__":
    # Demo with synthetic data
    import numpy as np

    print("Testing Unified Signal Scorer with synthetic data...")

    # Create test data
    np.random.seed(42)
    n = 200
    prices = 100 + np.cumsum(np.random.randn(n) * 0.5)

    df = pd.DataFrame(
        {
            "open": prices - np.abs(np.random.randn(n) * 0.2),
            "high": prices + np.abs(np.random.randn(n) * 0.5),
            "low": prices - np.abs(np.random.randn(n) * 0.5),
            "close": prices,
            "volume": np.random.randint(1000, 10000, n),
        }
    )

    scorer = UnifiedSignalScorer()
    signal = scorer.generate_signal(df, "TEST")

    print(f"\nSignal: {signal.direction}")
    print(f"Score: {signal.score:.1f}")
    print(f"Confidence: {signal.confidence:.0%}")
    print(f"Entry Quality: {signal.entry_quality}")
    print(f"Recommendation: {signal.recommendation}")
    print("\nComponents:")
    for comp, score in signal.components.items():
        print(f"  {comp}: {score:.1f}")

    print("\nTrade Setup:")
    print(f"  Entry: ${signal.price:.2f}")
    print(f"  Stop: ${signal.stop_loss:.2f}")
    print(f"  Target: ${signal.target:.2f}")
    print(f"  R:R: {signal.risk_reward:.1f}x")
