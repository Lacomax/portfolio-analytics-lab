"""
Technical Indicators Core
=========================
Efficient implementations of common technical indicators.

All functions accept either pandas Series or numpy arrays.
Returns are always numpy arrays for consistency and performance.
"""

import logging
from typing import TypeAlias

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

ArrayLike: TypeAlias = np.ndarray | pd.Series


def _to_numpy(data: ArrayLike) -> np.ndarray:
    """Convert to numpy array"""
    if isinstance(data, pd.Series):
        return data.values  # type: ignore[no-any-return]
    return np.asarray(data)


# =============================================================================
# Moving Averages
# =============================================================================


def sma(data: ArrayLike, period: int) -> np.ndarray:
    """
    Simple Moving Average.

    Args:
        data: Price data
        period: Lookback period

    Returns:
        SMA values (first period-1 values are NaN)
    """
    arr = _to_numpy(data)
    result = np.full(len(arr), np.nan)

    if len(arr) < period:
        return result

    # NaN-safe: cumsum propagates NaN silently, use fallback for dirty data
    if np.any(np.isnan(arr)):
        for i in range(period - 1, len(arr)):
            window = arr[i - period + 1 : i + 1]
            if not np.any(np.isnan(window)):
                result[i] = np.mean(window)
    else:
        # Fast path: cumsum for clean data
        cumsum = np.cumsum(arr)
        cumsum[period:] = cumsum[period:] - cumsum[:-period]
        result[period - 1 :] = cumsum[period - 1 :] / period

    return result


def ema(data: ArrayLike, period: int) -> np.ndarray:
    """
    Exponential Moving Average.

    Args:
        data: Price data
        period: Lookback period

    Returns:
        EMA values
    """
    arr = _to_numpy(data)
    result = np.full(len(arr), np.nan)

    if len(arr) < period:
        return result

    alpha = 2.0 / (period + 1)

    # Initialize with SMA
    result[period - 1] = np.mean(arr[:period])

    # Calculate EMA
    for i in range(period, len(arr)):
        result[i] = alpha * arr[i] + (1 - alpha) * result[i - 1]

    return result


# =============================================================================
# Oscillators
# =============================================================================


def rsi(data: ArrayLike, period: int = 14) -> np.ndarray:
    """
    Relative Strength Index.

    Args:
        data: Price data (typically close prices)
        period: Lookback period (default 14)

    Returns:
        RSI values (0-100)
    """
    arr = _to_numpy(data)
    result = np.full(len(arr), np.nan)

    if len(arr) < period + 1:
        return result

    # Calculate price changes
    delta = np.diff(arr)

    # Separate gains and losses
    gains = np.where(delta > 0, delta, 0)
    losses = np.where(delta < 0, -delta, 0)

    # Initial average gain/loss
    avg_gain = np.mean(gains[:period])
    avg_loss = np.mean(losses[:period])

    if avg_loss == 0:
        result[period] = 100.0
    else:
        rs = avg_gain / avg_loss
        result[period] = 100.0 - (100.0 / (1.0 + rs))

    # Smooth average using Wilder's method
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

        if avg_loss == 0:
            result[i + 1] = 100.0
        else:
            rs = avg_gain / avg_loss
            result[i + 1] = 100.0 - (100.0 / (1.0 + rs))

    return result


def stochastic(
    high: ArrayLike,
    low: ArrayLike,
    close: ArrayLike,
    k_period: int = 14,
    d_period: int = 3,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Stochastic Oscillator.

    Args:
        high: High prices
        low: Low prices
        close: Close prices
        k_period: %K lookback period (default 14)
        d_period: %D smoothing period (default 3)

    Returns:
        Tuple of (%K, %D) values
    """
    h = _to_numpy(high)
    lo = _to_numpy(low)
    c = _to_numpy(close)

    k_values = np.full(len(c), np.nan)

    for i in range(k_period - 1, len(c)):
        highest_high = np.max(h[i - k_period + 1 : i + 1])
        lowest_low = np.min(lo[i - k_period + 1 : i + 1])

        if highest_high == lowest_low:
            k_values[i] = 50.0
        else:
            k_values[i] = 100 * (c[i] - lowest_low) / (highest_high - lowest_low)

    # %D is SMA of %K
    d_values = sma(k_values, d_period)

    return k_values, d_values


def williams_r(
    high: ArrayLike, low: ArrayLike, close: ArrayLike, period: int = 14
) -> np.ndarray:
    """
    Williams %R.

    Args:
        high: High prices
        low: Low prices
        close: Close prices
        period: Lookback period (default 14)

    Returns:
        Williams %R values (-100 to 0)
    """
    h = _to_numpy(high)
    lo = _to_numpy(low)
    c = _to_numpy(close)

    result = np.full(len(c), np.nan)

    for i in range(period - 1, len(c)):
        highest_high = np.max(h[i - period + 1 : i + 1])
        lowest_low = np.min(lo[i - period + 1 : i + 1])

        if highest_high == lowest_low:
            result[i] = -50.0
        else:
            result[i] = -100 * (highest_high - c[i]) / (highest_high - lowest_low)

    return result


def cci(
    high: ArrayLike, low: ArrayLike, close: ArrayLike, period: int = 20
) -> np.ndarray:
    """
    Commodity Channel Index.

    Args:
        high: High prices
        low: Low prices
        close: Close prices
        period: Lookback period (default 20)

    Returns:
        CCI values
    """
    h = _to_numpy(high)
    lo = _to_numpy(low)
    c = _to_numpy(close)

    # Typical price
    tp = (h + lo + c) / 3

    # SMA of typical price
    tp_sma = sma(tp, period)

    # Mean deviation
    result = np.full(len(c), np.nan)

    for i in range(period - 1, len(c)):
        mean_dev = np.mean(np.abs(tp[i - period + 1 : i + 1] - tp_sma[i]))

        if mean_dev == 0:
            result[i] = 0.0
        else:
            result[i] = (tp[i] - tp_sma[i]) / (0.015 * mean_dev)

    return result


# =============================================================================
# Trend Indicators
# =============================================================================


def macd(
    data: ArrayLike,
    fast_period: int = 12,
    slow_period: int = 26,
    signal_period: int = 9,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Moving Average Convergence Divergence.

    Args:
        data: Price data
        fast_period: Fast EMA period (default 12)
        slow_period: Slow EMA period (default 26)
        signal_period: Signal line period (default 9)

    Returns:
        Tuple of (MACD line, Signal line, Histogram)
    """
    arr = _to_numpy(data)
    n = len(arr)

    fast_ema = ema(arr, fast_period)
    slow_ema = ema(arr, slow_period)

    macd_line = fast_ema - slow_ema

    # Calculate signal line EMA starting from first valid MACD value
    # The slow EMA needs slow_period bars to become valid
    signal_line = np.full(n, np.nan)
    first_valid = slow_period - 1  # First non-NaN index in macd_line

    if n > first_valid + signal_period:
        # Calculate signal line only on valid portion
        alpha = 2.0 / (signal_period + 1)
        # Initialize with SMA of first signal_period valid MACD values
        start_idx = first_valid + signal_period - 1
        signal_line[start_idx] = np.mean(
            macd_line[first_valid : first_valid + signal_period]
        )
        # Continue EMA calculation
        for i in range(start_idx + 1, n):
            signal_line[i] = alpha * macd_line[i] + (1 - alpha) * signal_line[i - 1]

    histogram = macd_line - signal_line

    return macd_line, signal_line, histogram


def adx(
    high: ArrayLike, low: ArrayLike, close: ArrayLike, period: int = 14
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Average Directional Index.

    Args:
        high: High prices
        low: Low prices
        close: Close prices
        period: Lookback period (default 14)

    Returns:
        Tuple of (ADX, +DI, -DI)
    """
    h = _to_numpy(high)
    lo = _to_numpy(low)
    c = _to_numpy(close)
    n = len(c)

    adx_values = np.full(n, np.nan)
    plus_di = np.full(n, np.nan)
    minus_di = np.full(n, np.nan)

    if n < period + 1:
        return adx_values, plus_di, minus_di

    # True Range
    tr = np.zeros(n)
    tr[0] = h[0] - lo[0]
    for i in range(1, n):
        hl = h[i] - lo[i]
        hc = abs(h[i] - c[i - 1])
        lc = abs(lo[i] - c[i - 1])
        tr[i] = max(hl, hc, lc)

    # +DM and -DM
    plus_dm = np.zeros(n)
    minus_dm = np.zeros(n)

    for i in range(1, n):
        up_move = h[i] - h[i - 1]
        down_move = lo[i - 1] - lo[i]

        if up_move > down_move and up_move > 0:
            plus_dm[i] = up_move
        if down_move > up_move and down_move > 0:
            minus_dm[i] = down_move

    # Smoothed TR, +DM, -DM
    atr_smooth = np.zeros(n)
    plus_dm_smooth = np.zeros(n)
    minus_dm_smooth = np.zeros(n)

    atr_smooth[period] = np.sum(tr[1 : period + 1])
    plus_dm_smooth[period] = np.sum(plus_dm[1 : period + 1])
    minus_dm_smooth[period] = np.sum(minus_dm[1 : period + 1])

    for i in range(period + 1, n):
        atr_smooth[i] = atr_smooth[i - 1] - (atr_smooth[i - 1] / period) + tr[i]
        plus_dm_smooth[i] = (
            plus_dm_smooth[i - 1] - (plus_dm_smooth[i - 1] / period) + plus_dm[i]
        )
        minus_dm_smooth[i] = (
            minus_dm_smooth[i - 1] - (minus_dm_smooth[i - 1] / period) + minus_dm[i]
        )

    # +DI and -DI
    for i in range(period, n):
        if atr_smooth[i] > 0:
            plus_di[i] = 100 * plus_dm_smooth[i] / atr_smooth[i]
            minus_di[i] = 100 * minus_dm_smooth[i] / atr_smooth[i]

    # DX
    dx = np.zeros(n)
    for i in range(period, n):
        di_sum = plus_di[i] + minus_di[i]
        if di_sum > 0:
            dx[i] = 100 * abs(plus_di[i] - minus_di[i]) / di_sum

    # ADX (smoothed DX)
    adx_values[2 * period - 1] = np.mean(dx[period : 2 * period])

    for i in range(2 * period, n):
        adx_values[i] = (adx_values[i - 1] * (period - 1) + dx[i]) / period

    return adx_values, plus_di, minus_di


# =============================================================================
# Volatility Indicators
# =============================================================================


def bollinger_bands(
    data: ArrayLike, period: int = 20, num_std: float = 2.0
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Bollinger Bands.

    Args:
        data: Price data
        period: SMA period (default 20)
        num_std: Number of standard deviations (default 2.0)

    Returns:
        Tuple of (Upper band, Middle band, Lower band)
    """
    arr = _to_numpy(data)
    n = len(arr)

    upper = np.full(n, np.nan)
    middle = sma(arr, period)
    lower = np.full(n, np.nan)

    for i in range(period - 1, n):
        std = np.std(arr[i - period + 1 : i + 1], ddof=0)
        upper[i] = middle[i] + num_std * std
        lower[i] = middle[i] - num_std * std

    return upper, middle, lower


def atr(
    high: ArrayLike, low: ArrayLike, close: ArrayLike, period: int = 14
) -> np.ndarray:
    """
    Average True Range.

    Args:
        high: High prices
        low: Low prices
        close: Close prices
        period: Lookback period (default 14)

    Returns:
        ATR values
    """
    h = _to_numpy(high)
    lo = _to_numpy(low)
    c = _to_numpy(close)
    n = len(c)

    result = np.full(n, np.nan)

    if n < period + 1:
        return result

    # M22 fix: Guard against NaN in input arrays
    if np.any(np.isnan(h)) or np.any(np.isnan(lo)) or np.any(np.isnan(c)):
        return result  # Return all-NaN array

    # Calculate True Range
    tr = np.zeros(n)
    tr[0] = h[0] - lo[0]

    for i in range(1, n):
        hl = h[i] - lo[i]
        hc = abs(h[i] - c[i - 1])
        lc = abs(lo[i] - c[i - 1])
        tr[i] = max(hl, hc, lc)

    # Initial ATR
    result[period] = np.mean(tr[1 : period + 1])

    # Smoothed ATR (Wilder's method)
    for i in range(period + 1, n):
        result[i] = (result[i - 1] * (period - 1) + tr[i]) / period

    return result


def efficiency_ratio(
    data: ArrayLike, period: int = 10, min_floor: float = 0.05
) -> float:
    """
    Perry Kaufman Efficiency Ratio (H2 FIX: centralized implementation).

    ER = |Total Change| / Sum(|Daily Changes|)

    Measures how efficiently price moves in one direction.
    - ER > 0.3: Strong trend, good for momentum trading
    - ER < 0.15: Choppy market, skip entry

    Args:
        data: Price data (typically close prices)
        period: Lookback period (default 10)
        min_floor: Minimum return value for sparse data (default 0.05)

    Returns:
        Efficiency Ratio between min_floor and 1.0
    """
    arr = _to_numpy(data)

    if len(arr) < period + 1:
        return 0.5  # Neutral default for insufficient data

    # Use last period+1 values
    close = arr[-(period + 1) :]

    # Net directional change (signal)
    direction = abs(close[-1] - close[0])

    # Sum of individual bar changes (noise/volatility)
    volatility = np.sum(np.abs(np.diff(close)))

    if volatility == 0:
        # direction=0 AND volatility=0 → flat market (0/0 undefined) → neutral
        # direction>0 AND volatility=0 → impossible (direction ≤ volatility)
        return 0.5

    er = direction / volatility

    # Floor for sparse data (international markets with gaps)
    if er < min_floor:
        return min_floor

    return float(np.clip(er, 0, 1))


# =============================================================================
# Volume Indicators
# =============================================================================


def obv(close: ArrayLike, volume: ArrayLike) -> np.ndarray:
    """
    On-Balance Volume.

    Args:
        close: Close prices
        volume: Volume data

    Returns:
        OBV values
    """
    c = _to_numpy(close)
    v = _to_numpy(volume)

    result = np.zeros(len(c))
    result[0] = v[0]

    for i in range(1, len(c)):
        if c[i] > c[i - 1]:
            result[i] = result[i - 1] + v[i]
        elif c[i] < c[i - 1]:
            result[i] = result[i - 1] - v[i]
        else:
            result[i] = result[i - 1]

    return result


def vwap(
    high: ArrayLike, low: ArrayLike, close: ArrayLike, volume: ArrayLike
) -> np.ndarray:
    """
    Volume Weighted Average Price.

    Args:
        high: High prices
        low: Low prices
        close: Close prices
        volume: Volume data

    Returns:
        VWAP values
    """
    h = _to_numpy(high)
    lo = _to_numpy(low)
    c = _to_numpy(close)
    v = _to_numpy(volume)

    # Typical price
    tp = (h + lo + c) / 3

    # Cumulative
    cumulative_tp_vol = np.cumsum(tp * v)
    cumulative_vol = np.cumsum(v)

    # Avoid division by zero
    result = np.where(cumulative_vol > 0, cumulative_tp_vol / cumulative_vol, np.nan)

    return result


# =============================================================================
# Momentum Indicators
# =============================================================================


def momentum(data: ArrayLike, period: int = 10) -> np.ndarray:
    """
    Momentum (price difference).

    Args:
        data: Price data
        period: Lookback period (default 10)

    Returns:
        Momentum values
    """
    arr = _to_numpy(data)
    result = np.full(len(arr), np.nan)

    for i in range(period, len(arr)):
        result[i] = arr[i] - arr[i - period]

    return result


def roc(data: ArrayLike, period: int = 10) -> np.ndarray:
    """
    Rate of Change (percentage).

    Args:
        data: Price data
        period: Lookback period (default 10)

    Returns:
        ROC values (percentage)
    """
    arr = _to_numpy(data)
    result = np.full(len(arr), np.nan)

    for i in range(period, len(arr)):
        if arr[i - period] != 0:
            result[i] = ((arr[i] - arr[i - period]) / arr[i - period]) * 100

    return result


# =============================================================================
# DataFrame-Friendly Wrappers
# =============================================================================


def atr_scalar(df: pd.DataFrame, period: int = 14) -> float:
    """ATR scalar from a DataFrame with high/low/close columns.

    Case-insensitive column lookup. Returns last non-NaN ATR value
    or 0.0 if data is insufficient.

    Args:
        df: OHLCV DataFrame
        period: ATR period (default 14)

    Returns:
        Last ATR value as float, or 0.0 on error.
    """
    if df is None or len(df) < period + 1:
        return 0.0
    try:
        high = df["high"] if "high" in df.columns else df["High"]
        low = df["low"] if "low" in df.columns else df["Low"]
        close = df["close"] if "close" in df.columns else df["Close"]
        arr = atr(high, low, close, period)  # pyright: ignore[reportArgumentType]
        last = arr[~np.isnan(arr)]
        return float(last[-1]) if len(last) > 0 else 0.0
    except Exception as e:
        logger.warning(
            "atr_scalar(%s, %d) failed: %s", getattr(df, "name", "?"), period, e
        )
        return 0.0


def efficiency_ratio_from_df(df: pd.DataFrame, period: int = 10) -> float:
    """Efficiency Ratio from a DataFrame with close column.

    Case-insensitive column lookup. Delegates to efficiency_ratio().

    Args:
        df: OHLCV DataFrame
        period: ER period (default 10)

    Returns:
        Efficiency Ratio between 0.05 and 1.0, or 0.5 on error.
    """
    if df is None or len(df) < period + 1:
        return 0.5
    try:
        close = df["close"] if "close" in df.columns else df["Close"]
        return efficiency_ratio(close, period)  # pyright: ignore[reportArgumentType]
    except Exception as e:
        logger.warning(
            "efficiency_ratio_from_df(%s) failed: %s", getattr(df, "name", "?"), e
        )
        return 0.5
