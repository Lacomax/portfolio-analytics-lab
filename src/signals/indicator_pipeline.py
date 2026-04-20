"""
IndicatorPipeline — technical-indicator calculation for the signal layer.

Task #7 step 7. Extracted verbatim from
``UnifiedSignalScorer.calculate_indicators`` (+ ``_validate_dataframe`` +
``_get_cache_key`` + ``_calculate_kama``). Logic is bit-identical to the
pre-split implementation; this commit is a pure structural move.

Owns:

- EMA / RSI / MACD / ATR / BB / IBS / ADX / RoC / OBV / volume SMA.
- Efficiency Ratio + ``er_regime`` categorical column.
- KAMA + KAMA slope.
- Per-instance indicator cache keyed by (symbol, shape, first/last close,
  last timestamp).

Usage::

    from src.signals.indicator_pipeline import IndicatorPipeline

    pipeline = IndicatorPipeline(ema_fast=8, ema_slow=21, ...)
    indicators = pipeline.calculate(df, symbol="AAPL")

The :class:`UnifiedSignalScorer` now composes a pipeline instance and
delegates ``calculate_indicators`` to it — no behavior change for callers.
"""

from __future__ import annotations

import logging
import threading

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class IndicatorPipeline:
    """Stateful indicator calculator with a bounded LRU-style cache.

    Construction takes the full set of period / window parameters. Once
    built, ``calculate(df, symbol)`` returns an indicator-enriched copy
    of the DataFrame. Cache key includes symbol + shape + timestamps so
    concurrent scans over different symbols never collide.

    Cache policy: when the cache exceeds 100 entries it is cleared in
    full (not LRU — clearing is O(1), the scan that caused overflow
    will rebuild what it needs). At ~50 KB per entry that caps memory
    use at ~5 MB.
    """

    def __init__(
        self,
        *,
        ema_fast: int,
        ema_slow: int,
        ema_trend: int,
        rsi_period: int,
        macd_fast: int,
        macd_slow: int,
        macd_signal: int,
        atr_period: int,
        bb_period: int,
        bb_std: float,
        adx_period: int,
        roc_short: int,
        roc_medium: int,
        roc_long: int,
        volume_avg_bars: int,
        obv_ema_period: int,
        er_period: int,
        kama_fast: int,
        kama_slow: int,
        kama_slope_bars: int,
    ) -> None:
        self.ema_fast = ema_fast
        self.ema_slow = ema_slow
        self.ema_trend = ema_trend
        self.rsi_period = rsi_period
        self.macd_fast = macd_fast
        self.macd_slow = macd_slow
        self.macd_signal = macd_signal
        self.atr_period = atr_period
        self.bb_period = bb_period
        self.bb_std = bb_std
        self.adx_period = adx_period
        self.roc_short = roc_short
        self.roc_medium = roc_medium
        self.roc_long = roc_long
        self.volume_avg_bars = volume_avg_bars
        self.obv_ema_period = obv_ema_period
        self.er_period = er_period
        self.kama_fast = kama_fast
        self.kama_slow = kama_slow
        self.kama_slope_bars = kama_slope_bars

        self._indicator_cache: dict[int, pd.DataFrame] = {}
        self._cache_lock = threading.RLock()

    # =========================================================================
    # PUBLIC API
    # =========================================================================

    def calculate(self, df: pd.DataFrame, symbol: str = "", use_cache: bool = True) -> pd.DataFrame:
        """Return an indicator-enriched copy of ``df``.

        Raises:
            TypeError: If df is not a DataFrame.
            ValueError: If required OHLCV columns are missing or df is empty.
        """
        df = self._validate_dataframe(df)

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
        rs = gain / loss.replace(0, np.nan)  # pyright: ignore[reportAttributeAccessIssue]
        df["rsi"] = 100 - (100 / (1 + rs))
        df["rsi"] = df["rsi"].fillna(50)

        # MACD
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
        bb_std_series = df["close"].rolling(window=self.bb_period).std()
        df["bb_upper"] = df["bb_middle"] + (self.bb_std * bb_std_series)
        df["bb_lower"] = df["bb_middle"] - (self.bb_std * bb_std_series)
        df["bb_width"] = (df["bb_upper"] - df["bb_lower"]) / df["bb_middle"].replace(0, np.nan)
        df["bb_width"] = df["bb_width"].fillna(0)

        # Bollinger position (-1 at lower band, +1 at upper band)
        bb_range = (df["bb_upper"] - df["bb_lower"]).replace(0, np.nan)
        df["bb_position"] = (df["close"] - df["bb_lower"]) / bb_range * 2 - 1
        df["bb_position"] = df["bb_position"].fillna(0)

        # IBS (Internal Bar Strength)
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

        # Rate of Change
        shifted_short = df["close"].shift(self.roc_short).replace(0, np.nan)
        shifted_medium = df["close"].shift(self.roc_medium).replace(0, np.nan)
        shifted_long = df["close"].shift(self.roc_long).replace(0, np.nan)
        df["roc_5"] = ((df["close"] / shifted_short) - 1) * 100
        df["roc_10"] = ((df["close"] / shifted_medium) - 1) * 100
        df["roc_20"] = ((df["close"] / shifted_long) - 1) * 100

        # Volume
        df["volume_sma"] = df["volume"].rolling(window=self.volume_avg_bars).mean()
        df["volume_ratio"] = df["volume"] / df["volume_sma"].replace(0, np.nan)

        # OBV
        df["obv"] = (np.sign(df["close"].diff()).fillna(0) * df["volume"]).cumsum()  # pyright: ignore[reportAttributeAccessIssue]
        df["obv_ema"] = df["obv"].ewm(span=self.obv_ema_period, adjust=False).mean()

        # Efficiency Ratio (Kaufman)
        price_change = np.abs(df["close"] - df["close"].shift(self.er_period))
        volatility_sum = df["close"].diff().abs().rolling(window=self.er_period).sum()
        df["efficiency_ratio"] = price_change / volatility_sum.replace(0, np.nan)  # pyright: ignore[reportAttributeAccessIssue]
        df["efficiency_ratio"] = df["efficiency_ratio"].fillna(0)

        # ER regime classification
        df["er_regime"] = pd.cut(
            df["efficiency_ratio"],
            bins=[-np.inf, 0.2, 0.3, 0.5, np.inf],
            labels=["CHOPPY", "MIXED", "TRENDING", "STRONG_TREND"],
        )

        # KAMA + KAMA slope
        df["kama"] = self._calculate_kama(df["close"], df["efficiency_ratio"])  # pyright: ignore[reportArgumentType]
        kama_prev = df["kama"].shift(self.kama_slope_bars)
        df["kama_slope"] = ((df["kama"] - kama_prev) / kama_prev.replace(0, np.nan)) * 100
        df["kama_slope"] = df["kama_slope"].fillna(0)

        if use_cache:
            with self._cache_lock:
                # Bounded cache: clear in full on overflow.
                if len(self._indicator_cache) > 100:
                    self._indicator_cache.clear()
                self._indicator_cache[cache_key] = df.copy()

        return df

    def clear_cache(self) -> None:
        """Clear the indicator cache (M2)."""
        with self._cache_lock:
            self._indicator_cache.clear()

    # =========================================================================
    # INTERNAL HELPERS
    # =========================================================================

    def _validate_dataframe(self, df: pd.DataFrame) -> pd.DataFrame:
        """Validate shape + required columns and return a normalized copy.

        Returns a copy so the caller's DataFrame is never mutated. Raises
        TypeError for wrong types and ValueError for missing columns /
        empty input.
        """
        if not isinstance(df, pd.DataFrame):
            raise TypeError(f"Expected DataFrame, got {type(df).__name__}")

        if df.empty:
            raise ValueError("DataFrame is empty")

        df = df.copy()

        if not isinstance(df.index, pd.DatetimeIndex):
            try:
                df.index = pd.to_datetime(df.index)
            except (ValueError, TypeError):
                logger.warning(
                    f"DataFrame index is {type(df.index).__name__}, not DatetimeIndex. "
                    "Some time-based operations may fail."
                )

        df.columns = df.columns.str.lower()

        required_columns = ["open", "high", "low", "close", "volume"]
        missing_columns = [col for col in required_columns if col not in df.columns]
        if missing_columns:
            raise ValueError(f"Missing required OHLCV columns: {missing_columns}")

        return df

    def _get_cache_key(self, df: pd.DataFrame, symbol: str = "") -> int:
        """Cache key from (symbol, shape, first/last close, last timestamp).

        Including ``symbol`` prevents collisions when scanning many symbols
        whose frames happen to share shape + timestamps.
        """
        last_idx = str(df.index[-1]) if len(df) > 0 else ""
        first_close = df["close"].iloc[0] if len(df) > 0 else 0
        last_close = df["close"].iloc[-1] if len(df) > 0 else 0
        return hash((symbol, len(df), last_idx, first_close, last_close))

    def _calculate_kama(
        self,
        close: pd.Series,
        efficiency_ratio: pd.Series,
        fast_period: int | None = None,
        slow_period: int | None = None,
    ) -> pd.Series:
        """Kaufman Adaptive Moving Average (KAMA).

        Adaptive smoothing:
          - High ER (trending): acts like a fast EMA (``kama_fast``).
          - Low ER (choppy): acts like a slow SMA (``kama_slow``).

        Squaring the smoothing constant amplifies the gap between trending
        and choppy regimes. Implementation uses numpy arrays directly
        because pandas ``.iloc`` is ~10x slower for typical 200-500 row
        frames we feed here.
        """
        if fast_period is None:
            fast_period = self.kama_fast
        if slow_period is None:
            slow_period = self.kama_slow

        fast_sc = 2 / (fast_period + 1)
        slow_sc = 2 / (slow_period + 1)

        sc = (efficiency_ratio * (fast_sc - slow_sc) + slow_sc) ** 2

        close_values = close.values.astype(float)
        sc_values = sc.values
        kama_values = np.empty_like(close_values)
        kama_values[0] = close_values[0]

        for i in range(1, len(close_values)):
            if not np.isnan(sc_values[i]):
                kama_values[i] = kama_values[i - 1] + sc_values[i] * (
                    close_values[i] - kama_values[i - 1]
                )
            else:
                kama_values[i] = kama_values[i - 1]

        return pd.Series(kama_values, index=close.index)
