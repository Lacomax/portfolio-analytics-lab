#!/usr/bin/env python3
"""NSGA-II indicator parameter optimizer -- per-market signal param optimization.

Optimizes upstream indicator parameters (MACD, RSI, BB, EMA, ROC, KAMA, OBV)
per market using multi-objective genetic algorithm.  Uses forward-returns
correlation as fast proxy, validated via CPCV staged engine.

Usage:
    python backtests/indicator_optimizer.py                        # Full run (8 markets)
    python backtests/indicator_optimizer.py --market crypto         # Single market
    python backtests/indicator_optimizer.py --pop-size 20 --n-gen 5 # Quick smoke test
    python backtests/indicator_optimizer.py --skip-download         # Reuse cached OHLCV
"""

from __future__ import annotations

import argparse
import json
import logging
import pickle
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import pearsonr

# Import from our config module
from backtests.indicator_optimizer_config import (
    DEFAULT_N_GEN,
    DEFAULT_POP_SIZE,
    DEFAULT_SEED,
    FORWARD_RETURN_BARS,
    INDICATOR_PARAMS,
    MAX_NOISE,
    MIN_BARS_FOR_SIGNAL,
    MIN_HIT_RATE,
    SIGNAL_EVERY_N,
    check_constraints,
    load_market_groups,
)
from src.signals.macro_scorer import MacroScorer
from src.signals.unified_scorer import UnifiedSignalScorer

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = PROJECT_ROOT / "data" / "indicator_opt"
OHLCV_CACHE_PATH = RESULTS_DIR / "ohlcv_cache.pkl"

# Module-level singleton so 15-min cache persists across _score_at_bar() calls
_macro_scorer = MacroScorer()


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class MarketResult:
    """Results from optimizing one market."""

    market: str
    pareto_solutions: list[dict]  # Each: {params: dict, objectives: tuple}
    best_params: dict
    best_objectives: tuple  # (neg_corr, neg_hit_rate, noise)
    n_generations: int
    n_evaluations: int
    elapsed_seconds: float


@dataclass
class OptimizationReport:
    """Full optimization report across all markets."""

    timestamp: str
    markets: dict[str, MarketResult] = field(default_factory=dict)
    total_elapsed: float = 0.0


# ---------------------------------------------------------------------------
# Phase 0: Precomputation
# ---------------------------------------------------------------------------


def precompute_forward_returns(
    ohlcv_cache: dict[str, pd.DataFrame],
    forward_bars: int = FORWARD_RETURN_BARS,
) -> dict[str, np.ndarray]:
    """Compute forward returns for each symbol.

    Returns dict of symbol -> array of forward returns aligned to OHLCV index.
    Bars beyond ``len - forward_bars`` are set to NaN.
    """
    fwd_returns: dict[str, np.ndarray] = {}
    for symbol, df in ohlcv_cache.items():
        if len(df) < MIN_BARS_FOR_SIGNAL + forward_bars:
            continue
        # Case-insensitive column access
        close = df["close"].values if "close" in df.columns else df["Close"].values
        fwd = np.full(len(close), np.nan)
        # Vectorized: compute all forward returns at once
        valid = close[:-forward_bars]
        nonzero = valid != 0
        fwd_slice = fwd[: len(valid)]
        fwd_slice[nonzero] = (close[forward_bars:][nonzero] - valid[nonzero]) / valid[
            nonzero
        ]
        fwd_returns[symbol] = fwd
    return fwd_returns


# ---------------------------------------------------------------------------
# Three-layer indicator cache
# ---------------------------------------------------------------------------


class IndicatorCache:
    """Three-layer indicator cache for fast optimizer evaluation.

    L1: Fixed indicators (15 columns) -- computed once at construction.
    L2: Variable indicator variants (EMA periods 5-80, RSI periods 7-28).
    L3: Combo indicators (MACD, Bollinger) -- lazy-cached on first access.
    """

    def __init__(
        self,
        ohlcv_cache: dict[str, pd.DataFrame],
        fwd_returns: dict[str, np.ndarray],
    ) -> None:
        self.symbols = list(ohlcv_cache.keys())
        self._fwd_returns = fwd_returns
        self._fixed: dict[str, dict[str, np.ndarray]] = {}
        self._variable: dict[tuple[str, str, int], np.ndarray] = {}
        self._macd_cache: dict[
            tuple[str, int, int, int], tuple[np.ndarray, np.ndarray, np.ndarray]
        ] = {}
        self._bollinger_cache: dict[tuple[str, int, float], tuple[np.ndarray, ...]] = {}
        self._atr_pctl: dict[str, np.ndarray] = {}
        self._close: dict[str, np.ndarray] = {}
        self._high: dict[str, np.ndarray] = {}
        self._low: dict[str, np.ndarray] = {}
        self._volume: dict[str, np.ndarray] = {}
        self._build_caches(ohlcv_cache)

    # --- Static numpy helpers (must match pandas exactly) ---

    @staticmethod
    def _ema(x: np.ndarray, span: int) -> np.ndarray:
        """EMA matching pd.Series.ewm(span=span, adjust=False).mean()."""
        alpha = 2.0 / (span + 1)
        out = np.empty_like(x, dtype=float)
        out[0] = x[0]
        for i in range(1, len(x)):
            out[i] = alpha * x[i] + (1 - alpha) * out[i - 1]
        return out

    @staticmethod
    def _rolling_mean(x: np.ndarray, window: int) -> np.ndarray:
        """Simple rolling mean matching pd.Series.rolling(window).mean().

        NaN propagation: if any value in the window is NaN, result is NaN
        (matching pandas default min_periods=window behavior).
        """
        out = np.full_like(x, np.nan, dtype=float)
        # Replace NaN with 0 for cumsum, then mask windows containing NaN
        x_filled = np.where(np.isnan(x), 0.0, x)
        cumsum = np.cumsum(x_filled)
        out[window - 1 :] = (
            cumsum[window - 1 :] - np.concatenate([[0], cumsum[:-window]])
        ) / window
        # Build NaN mask: rolling count of NaN values in each window
        nan_mask = np.isnan(x).astype(float)
        nan_cumsum = np.cumsum(nan_mask)
        nan_count = np.zeros(len(x))
        nan_count[window - 1 :] = nan_cumsum[window - 1 :] - np.concatenate(
            [[0], nan_cumsum[:-window]]
        )
        out[nan_count > 0] = np.nan
        return out

    @staticmethod
    def _rolling_sum(x: np.ndarray, window: int) -> np.ndarray:
        """Simple rolling sum matching pd.Series.rolling(window).sum().

        NaN propagation: if any value in the window is NaN, result is NaN.
        """
        out = np.full_like(x, np.nan, dtype=float)
        x_filled = np.where(np.isnan(x), 0.0, x)
        cumsum = np.cumsum(x_filled)
        out[window - 1 :] = cumsum[window - 1 :] - np.concatenate(
            [[0], cumsum[:-window]]
        )
        # Build NaN mask
        nan_mask = np.isnan(x).astype(float)
        nan_cumsum = np.cumsum(nan_mask)
        nan_count = np.zeros(len(x))
        nan_count[window - 1 :] = nan_cumsum[window - 1 :] - np.concatenate(
            [[0], nan_cumsum[:-window]]
        )
        out[nan_count > 0] = np.nan
        return out

    @staticmethod
    def _wilder_ema(x: np.ndarray, period: int) -> np.ndarray:
        """Wilder's smoothing: ewm(alpha=1/period, min_periods=period, adjust=False).

        Matches pd.Series.ewm(alpha=1.0/period, min_periods=period, adjust=False).mean()
        used by UnifiedSignalScorer for ATR calculation.
        """
        alpha = 1.0 / period
        n = len(x)
        out = np.empty(n, dtype=float)
        out[0] = x[0]
        for i in range(1, n):
            if np.isnan(x[i]):
                out[i] = out[i - 1]
            else:
                out[i] = alpha * x[i] + (1 - alpha) * out[i - 1]
        # Apply min_periods: NaN for first (period-1) bars
        out[: period - 1] = np.nan
        return out

    @staticmethod
    def _kama(
        close: np.ndarray, er: np.ndarray, fast_p: int = 2, slow_p: int = 30
    ) -> np.ndarray:
        """KAMA matching UnifiedSignalScorer._calculate_kama()."""
        fast_sc = 2.0 / (fast_p + 1)
        slow_sc = 2.0 / (slow_p + 1)
        sc = (er * (fast_sc - slow_sc) + slow_sc) ** 2
        out = np.empty_like(close, dtype=float)
        out[0] = close[0]
        for i in range(1, len(close)):
            if not np.isnan(sc[i]):
                out[i] = out[i - 1] + sc[i] * (close[i] - out[i - 1])
            else:
                out[i] = out[i - 1]
        return out

    @staticmethod
    def _expanding_percentile(arr: np.ndarray) -> np.ndarray:
        """Expanding strict-less-than percentile, matching score_volatility logic.

        At bar i: percentile = (count of arr[0:i+1] < arr[i], excluding NaN) / count_valid * 100.
        Returns 50.0 if fewer than 20 valid values.
        """
        n = len(arr)
        pctl = np.full(n, 50.0)
        for i in range(n):
            if np.isnan(arr[i]):
                continue
            valid = arr[: i + 1]
            valid = valid[~np.isnan(valid)]
            if len(valid) >= 20:
                pctl[i] = float(np.sum(valid < arr[i]) / len(valid) * 100)
        return pctl

    def _build_caches(self, ohlcv_cache: dict[str, pd.DataFrame]) -> None:
        """Compute L1 fixed + L2 variable caches."""
        for symbol, df in ohlcv_cache.items():
            if symbol not in self._fwd_returns:
                continue
            df = df.copy()
            df.columns = [c.lower() for c in df.columns]

            close = df["close"].values.astype(float)
            high = df["high"].values.astype(float)
            low = df["low"].values.astype(float)
            volume = df["volume"].values.astype(float)
            self._close[symbol] = close
            self._high[symbol] = high
            self._low[symbol] = low
            self._volume[symbol] = volume
            n = len(close)

            fixed: dict[str, np.ndarray] = {}

            # --- ATR(14) ---
            prev_close = np.empty(n)
            prev_close[0] = np.nan
            prev_close[1:] = close[:-1]
            # Use fmax (NaN-ignoring) to match pandas .max(axis=1, skipna=True)
            tr = np.fmax(
                high - low, np.fmax(np.abs(high - prev_close), np.abs(low - prev_close))
            )
            fixed["atr"] = self._wilder_ema(tr, 14)
            fixed["atr_pct"] = np.where(close != 0, fixed["atr"] / close * 100, 0)

            # --- ADX(14), +DI, -DI ---
            plus_dm = np.diff(high, prepend=high[0])
            minus_dm = -np.diff(low, prepend=low[0])
            # Apply directional movement rules
            pm_mask = (plus_dm > minus_dm) & (plus_dm > 0)
            mm_mask = (minus_dm > plus_dm) & (minus_dm > 0)
            plus_dm = np.where(pm_mask, plus_dm, 0.0)
            minus_dm = np.where(mm_mask, minus_dm, 0.0)

            tr_sum = self._rolling_sum(tr, 14)
            tr_sum_safe = np.where(tr_sum == 0, np.nan, tr_sum)
            plus_di = 100 * self._rolling_sum(plus_dm, 14) / tr_sum_safe
            minus_di = 100 * self._rolling_sum(minus_dm, 14) / tr_sum_safe
            di_sum = plus_di + minus_di
            di_sum_safe = np.where(di_sum == 0, np.nan, di_sum)
            dx = 100 * np.abs(plus_di - minus_di) / di_sum_safe
            fixed["adx"] = self._rolling_mean(dx, 14)
            fixed["plus_di"] = plus_di
            fixed["minus_di"] = minus_di

            # --- ROC(5, 10, 20) ---
            for period, key in [(5, "roc_5"), (10, "roc_10"), (20, "roc_20")]:
                shifted = np.empty(n)
                shifted[:period] = np.nan
                shifted[period:] = close[:-period]
                shifted_safe = np.where(shifted == 0, np.nan, shifted)
                fixed[key] = (close / shifted_safe - 1) * 100

            # --- Volume SMA(21), ratio ---
            fixed["volume_sma"] = self._rolling_mean(volume, 21)
            vs_safe = np.where(fixed["volume_sma"] == 0, np.nan, fixed["volume_sma"])
            fixed["volume_ratio"] = volume / vs_safe

            # --- OBV, OBV EMA(20) ---
            sign_diff = np.sign(np.diff(close, prepend=close[0]))
            sign_diff[0] = 0  # First bar has no diff
            fixed["obv"] = np.cumsum(sign_diff * volume)
            fixed["obv_ema"] = self._ema(fixed["obv"], 20)

            # --- Efficiency Ratio(10) ---
            er_period = 10
            price_change = np.abs(
                close - np.concatenate([np.full(er_period, np.nan), close[:-er_period]])
            )
            daily_change = np.abs(np.diff(close, prepend=close[0]))
            daily_change[0] = np.nan
            vol_sum = self._rolling_sum(daily_change, er_period)
            vol_sum_safe = np.where(vol_sum == 0, np.nan, vol_sum)
            er = price_change / vol_sum_safe
            er = np.where(np.isnan(er), 0.0, er)
            fixed["efficiency_ratio"] = er

            # --- KAMA(2/30) + slope ---
            fixed["kama"] = self._kama(close, er)
            kama_prev = np.empty(n)
            kama_prev[:5] = np.nan
            kama_prev[5:] = fixed["kama"][:-5]
            kama_prev_safe = np.where(
                (kama_prev == 0) | np.isnan(kama_prev), np.nan, kama_prev
            )
            fixed["kama_slope"] = np.where(
                np.isnan(kama_prev_safe),
                0.0,
                (fixed["kama"] - kama_prev) / kama_prev_safe * 100,
            )

            self._fixed[symbol] = fixed

            # Pre-compute expanding ATR percentile
            self._atr_pctl[symbol] = self._expanding_percentile(fixed["atr"])

            # --- L2: Variable indicators ---
            # EMA variants: ema_fast (5-15), ema_medium (15-35), ema_trend (30-80)
            for period in range(5, 81):  # covers all three EMA ranges
                ema_arr = self._ema(close, period)
                if 5 <= period <= 15:
                    self._variable[(symbol, "ema_fast", period)] = ema_arr
                if 15 <= period <= 35:
                    self._variable[(symbol, "ema_medium", period)] = ema_arr
                if 30 <= period <= 80:
                    self._variable[(symbol, "ema_trend", period)] = ema_arr

            # RSI variants (7-28)
            for period in range(7, 29):
                delta = np.diff(close, prepend=close[0])
                delta[0] = np.nan
                gain = np.where(delta > 0, delta, 0.0)
                loss_arr = np.where(delta < 0, -delta, 0.0)
                avg_gain = self._rolling_mean(gain, period)
                avg_loss = self._rolling_mean(loss_arr, period)
                avg_loss_safe = np.where(avg_loss == 0, np.nan, avg_loss)
                rs = avg_gain / avg_loss_safe
                rsi = 100 - 100 / (1 + rs)
                rsi = np.where(np.isnan(rsi), 50.0, rsi)
                self._variable[(symbol, "rsi", period)] = rsi

    def get_fixed(self, symbol: str) -> dict[str, np.ndarray]:
        """Get L1 fixed indicator arrays."""
        return self._fixed[symbol]

    def get_variable(
        self, symbol: str, param_name: str, param_value: int
    ) -> np.ndarray:
        """Get L2 pre-computed EMA or RSI variant."""
        return self._variable[(symbol, param_name, param_value)]

    def get_atr_percentile(self, symbol: str) -> np.ndarray:
        """Get pre-computed expanding ATR percentile."""
        return self._atr_pctl[symbol]

    def get_close(self, symbol: str) -> np.ndarray:
        return self._close[symbol]

    def get_high(self, symbol: str) -> np.ndarray:
        return self._high[symbol]

    def get_low(self, symbol: str) -> np.ndarray:
        return self._low[symbol]

    def get_fwd_returns(self, symbol: str) -> np.ndarray:
        return self._fwd_returns[symbol]

    def get_macd(
        self,
        symbol: str,
        fast: int,
        slow: int,
        signal: int,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """L3 lazy-cached MACD (line, signal, histogram)."""
        key = (symbol, fast, slow, signal)
        if key not in self._macd_cache:
            close = self._close[symbol]
            ema_f = self._ema(close, fast)
            ema_s = self._ema(close, slow)
            macd_line = ema_f - ema_s
            macd_sig = self._ema(macd_line, signal)
            self._macd_cache[key] = (macd_line, macd_sig, macd_line - macd_sig)
            if len(self._macd_cache) > 1000:
                to_del = list(self._macd_cache.keys())[:500]
                for k in to_del:
                    del self._macd_cache[k]
        return self._macd_cache[key]

    def get_bollinger(
        self,
        symbol: str,
        period: int,
        std: float,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """L3 lazy-cached Bollinger (middle, upper, lower, width, position)."""
        key = (symbol, period, std)
        if key not in self._bollinger_cache:
            close = self._close[symbol]
            bb_mid = self._rolling_mean(close, period)
            # Rolling std with Bessel correction (ddof=1) to match pandas default
            sq_mean = self._rolling_mean(close**2, period)
            bb_std_arr = np.sqrt(
                np.maximum(sq_mean - bb_mid**2, 0) * period / (period - 1)
            )
            bb_upper = bb_mid + std * bb_std_arr
            bb_lower = bb_mid - std * bb_std_arr
            bb_mid_safe = np.where(bb_mid == 0, np.nan, bb_mid)
            bb_width = (bb_upper - bb_lower) / bb_mid_safe
            bb_width = np.where(np.isnan(bb_width), 0.0, bb_width)
            bb_range = bb_upper - bb_lower
            bb_range_safe = np.where(bb_range == 0, np.nan, bb_range)
            bb_pos = (close - bb_lower) / bb_range_safe * 2 - 1
            bb_pos = np.where(np.isnan(bb_pos), 0.0, bb_pos)
            self._bollinger_cache[key] = (bb_mid, bb_upper, bb_lower, bb_width, bb_pos)
            if len(self._bollinger_cache) > 1000:
                to_del = list(self._bollinger_cache.keys())[:500]
                for k in to_del:
                    del self._bollinger_cache[k]
        return self._bollinger_cache[key]


# ---------------------------------------------------------------------------
# Fast scoring (must produce identical output to generate_signal().score)
# ---------------------------------------------------------------------------


def _score_at_bar(
    ic: IndicatorCache,
    symbol: str,
    params: dict,
    bar_idx: int,
) -> float:
    """Compute composite signal score at a specific bar index.

    Replicates UnifiedSignalScorer.generate_signal().score using cached arrays.
    Must produce identical output for parity guarantee.

    Args:
        ic: Pre-built IndicatorCache
        symbol: Symbol name
        params: Dict of optimizer param values (ema_fast, ema_medium, etc.)
        bar_idx: Index into the arrays (evaluation bar)

    Returns:
        Composite score in [-100, 100].
    """
    from src.core.symbol_registry import is_forex
    from src.signals.unified_scorer import (
        ADX_TREND_THRESHOLD,
        CHOPPY_MARKET_MULT,
        COUNTER_TREND_PENALTY,
        DEFAULT_WEIGHTS_RANGING,
        DEFAULT_WEIGHTS_TRENDING,
        FOREX_WEIGHTS,
        MODERATE_CHOP_MULT,
        TREND_ALIGNED_BOOST,
        TRENDING_MARKET_MULT,
    )

    # --- Assemble indicator values at bar_idx ---
    fixed = ic.get_fixed(symbol)
    close_arr = ic.get_close(symbol)
    high_arr = ic.get_high(symbol)
    low_arr = ic.get_low(symbol)
    close = close_arr[bar_idx]

    # L2 lookups
    ema_fast = ic.get_variable(symbol, "ema_fast", int(params["ema_fast"]))[bar_idx]
    ema_slow = ic.get_variable(symbol, "ema_medium", int(params["ema_medium"]))[bar_idx]
    ema_trend_arr = ic.get_variable(symbol, "ema_trend", int(params["ema_trend"]))
    ema_trend = ema_trend_arr[bar_idx]
    rsi = ic.get_variable(symbol, "rsi", int(params["rsi_period"]))[bar_idx]

    # L3 lookups
    _, _, macd_hist_arr = ic.get_macd(
        symbol,
        int(params["macd_fast"]),
        int(params["macd_slow"]),
        int(params["macd_signal"]),
    )
    macd_hist = macd_hist_arr[bar_idx]
    bb_mid_arr, _, _, bb_width_arr, bb_pos_arr = ic.get_bollinger(
        symbol,
        int(params["bollinger_period"]),
        float(params["bollinger_std"]),
    )
    bb_pos = bb_pos_arr[bar_idx]
    bb_mid = bb_mid_arr[bar_idx]

    # L1 lookups
    atr = fixed["atr"][bar_idx]
    adx = fixed["adx"][bar_idx]
    plus_di = fixed["plus_di"][bar_idx]
    minus_di = fixed["minus_di"][bar_idx]
    kama = fixed["kama"][bar_idx]
    kama_slope = fixed["kama_slope"][bar_idx]
    roc_5 = fixed["roc_5"][bar_idx]
    roc_10 = fixed["roc_10"][bar_idx]
    vol_ratio = fixed["volume_ratio"][bar_idx]
    obv = fixed["obv"][bar_idx]
    obv_ema = fixed["obv_ema"][bar_idx]

    # NaN guards (match unified_scorer defaults)
    def _nan(v: float, default: float = 0.0) -> float:
        return default if np.isnan(v) else float(v)

    atr = _nan(atr, close * 0.02 if close > 0 else 1.0)
    adx = _nan(adx, 20.0)
    plus_di = _nan(plus_di, 0.0)
    minus_di = _nan(minus_di, 0.0)
    kama = _nan(kama, ema_trend)
    kama_slope = _nan(kama_slope, 0.0)
    rsi = _nan(rsi, 50.0)
    macd_hist = _nan(macd_hist, 0.0)
    roc_5 = _nan(roc_5, 0.0)
    roc_10 = _nan(roc_10, 0.0)
    vol_ratio = _nan(vol_ratio, 1.0)
    bb_pos = _nan(bb_pos, 0.0)
    bb_mid = _nan(bb_mid, close)
    obv_ema = _nan(obv_ema, obv)

    # ================================================================
    # 1. SCORE_TREND (matches score_trend in unified_scorer.py:576-678)
    # ================================================================
    trend_score = 0.0

    # EMA alignment (30 pts)
    if close > ema_fast > ema_slow > ema_trend:
        trend_score += 30
    elif close < ema_fast < ema_slow < ema_trend:
        trend_score -= 30
    elif close > ema_trend:
        trend_score += 12
    elif close < ema_trend:
        trend_score -= 12

    # KAMA (25 pts)
    kama_position = (
        (close - kama) / kama * 100 if kama > 0 and not np.isnan(kama) else 0
    )
    trend_score += float(np.clip(kama_position * 5, -15, 15))
    trend_score += float(np.clip(kama_slope * 5, -10, 10))

    # ADX (25 pts)
    di_diff = plus_di - minus_di
    if adx > 25:
        trend_score += 25 * np.sign(di_diff) * min(adx / 50, 1)
    elif adx > 15:
        trend_score += 8 * np.sign(di_diff)

    # EMA distance (20 pts)
    if abs(ema_trend) >= 1e-9:
        ema_dist = (close - ema_trend) / ema_trend * 100
    else:
        ema_dist = 0
    trend_score += float(np.clip(ema_dist * 8, -20, 20))

    trend_score = float(np.clip(trend_score, -100, 100))

    # ================================================================
    # 2. SCORE_MOMENTUM (matches score_momentum in unified_scorer.py:680-738)
    # ================================================================
    mom_score = 0.0

    # RSI (35 pts)
    if rsi > 70:
        rsi_s = 35 * (1 - (rsi - 70) / 30)
        rsi_s = max(rsi_s, 0)
    elif rsi < 30:
        rsi_s = -35 * (1 - (30 - rsi) / 30)
        rsi_s = min(rsi_s, 0)
    else:
        rsi_s = (rsi - 50) * 35 / 20
    mom_score += rsi_s

    # MACD hist (35 pts)
    atr_safe = atr if atr > 0 else 1.0
    mom_score += float(np.clip(macd_hist / atr_safe * 100, -35, 35))

    # ROC (30 pts)
    avg_roc = (roc_5 + roc_10) / 2
    mom_score += float(np.clip(avg_roc * 10, -30, 30))

    mom_score = float(np.clip(mom_score, -100, 100))

    # ================================================================
    # 3. SCORE_VOLATILITY (matches score_volatility in unified_scorer.py:740-797)
    # ================================================================
    # ATR percentile (expanding, pre-computed in IndicatorCache)
    atr_pctl = ic.get_atr_percentile(symbol)[bar_idx]

    # BB width percentile is computed in production scorer for details dict only,
    # but not used in actual scoring — skipped here for speed.

    # Base score from BB position
    if bb_pos > 0.5:
        vol_score = 30 + (bb_pos - 0.5) * 80
    elif bb_pos < -0.5:
        vol_score = -30 + (bb_pos + 0.5) * 80
    else:
        vol_score = bb_pos * 60

    # Volatility regime modifier
    if atr_pctl > 75:
        vol_score *= 1.2
    elif atr_pctl < 25:
        vol_score *= 0.8

    vol_score = float(np.clip(vol_score, -100, 100))

    # ================================================================
    # 4. SCORE_VOLUME (matches score_volume in unified_scorer.py:799-849)
    # ================================================================
    # Production uses df["close"].iloc[-6] which is close[bar_idx - 5]
    # (df.iloc[:bar_idx+1] has length bar_idx+1, iloc[-6] = index bar_idx+1-6 = bar_idx-5)
    if bar_idx >= 5:
        prev_close = close_arr[bar_idx - 5]
        price_change = (
            (close - prev_close) / prev_close * 100 if abs(prev_close) > 1e-9 else 0
        )
    else:
        price_change = 0.0

    obv_trend = obv - obv_ema

    if price_change > 0:
        volume_score = (50 + min(vol_ratio - 1, 1) * 50) if vol_ratio > 1.2 else 25.0
    elif price_change < 0:
        volume_score = (-50 - min(vol_ratio - 1, 1) * 50) if vol_ratio > 1.2 else -25.0
    else:
        volume_score = 0.0

    # OBV confirmation
    if np.sign(obv_trend) == np.sign(price_change):
        volume_score *= 1.2  # OBV_CONFIRM_MULT
    else:
        volume_score *= 0.8  # OBV_DIVERGE_MULT

    volume_score = float(np.clip(volume_score, -100, 100))

    # ================================================================
    # 5. SCORE_MEAN_REVERSION (matches score_mean_reversion in unified_scorer.py:851-900)
    # ================================================================
    if bb_pos > 0.9:
        rev_score = -50 - (bb_pos - 0.9) * 500
    elif bb_pos < -0.9:
        rev_score = 50 + (-0.9 - bb_pos) * 500
    else:
        rev_score = -bb_pos * 30

    if (rsi > 70 and bb_pos > 0.5) or (rsi < 30 and bb_pos < -0.5):
        rev_score *= 1.3

    # IBS (Internal Bar Strength) component: ±10 points
    # Only fires when both IBS extreme AND Bollinger position confirms
    high_bar = high_arr[bar_idx]
    low_bar = low_arr[bar_idx]
    hl_range = high_bar - low_bar
    if hl_range > 0:
        ibs = (close - low_bar) / hl_range
    else:
        ibs = 0.5  # Default to midpoint when high == low
    if ibs < 0.2 and bb_pos < -0.3:
        rev_score += 10.0
    elif ibs > 0.8 and bb_pos > 0.3:
        rev_score -= 10.0

    rev_score = float(np.clip(rev_score, -100, 100))

    # ================================================================
    # 6. WEIGHTED COMPOSITE + TREND FILTER
    # (matches generate_signal in unified_scorer.py:987-1044)
    # ================================================================
    # Weight selection
    if is_forex(symbol):
        weights = FOREX_WEIGHTS
    elif adx > ADX_TREND_THRESHOLD:
        weights = DEFAULT_WEIGHTS_TRENDING
    else:
        weights = DEFAULT_WEIGHTS_RANGING

    composite = (
        trend_score * weights["trend"]
        + mom_score * weights["momentum"]
        + vol_score * weights["volatility"]
        + volume_score * weights["volume"]
        + rev_score * weights["reversion"]
    )

    # Trend filter (skip for forex - v3.58.3)
    if not is_forex(symbol):
        # Major trend: compare ema_trend at bar_idx vs bar_idx-9
        # Production: df["ema_trend"].iloc[-10] = ema_trend_arr[bar_idx - 9]
        ema_trend_prev_idx = max(bar_idx - 9, 0)
        ema_trend_prev = ema_trend_arr[ema_trend_prev_idx]
        major_trend_up = ema_trend > ema_trend_prev
        if abs(ema_trend) >= 1e-9:
            major_trend_strength = abs(ema_trend - ema_trend_prev) / ema_trend * 100
        else:
            major_trend_strength = 0

        # Trendiness (ADX + consistency of last 20 closes)
        # Production: df["close"].iloc[-20:] = close_arr[bar_idx - 19 : bar_idx + 1]
        start_20 = max(bar_idx - 19, 0)
        recent = close_arr[start_20 : bar_idx + 1]
        num_closes = len(recent)
        if num_closes >= 2:
            up_moves = int(np.sum(np.diff(recent) > 0))
            num_moves = num_closes - 1
            consistency = max(up_moves, num_moves - up_moves) / num_moves * 100
        else:
            consistency = 50
        trendiness = (adx / 50 * 50) + (consistency / 100 * 50)
        trendiness = min(max(trendiness, 0), 100)

        # Counter-trend penalty
        if major_trend_strength > 0.1:
            if major_trend_up and composite < 0:
                composite *= COUNTER_TREND_PENALTY
            elif not major_trend_up and composite > 0:
                composite *= COUNTER_TREND_PENALTY

        # Trend-aligned boost
        trend_aligned = (major_trend_up and composite > 0) or (
            not major_trend_up and composite < 0
        )
        if major_trend_strength > 0.2 and trend_aligned:
            composite *= TREND_ALIGNED_BOOST

        # Chop multiplier
        if trendiness < 30:
            composite *= CHOPPY_MARKET_MULT
        elif trendiness < 40:
            composite *= MODERATE_CHOP_MULT
        elif trendiness > 60:
            composite *= TRENDING_MARKET_MULT

    # Macro scorer (only affects AUDUSD-FX, returns 0 for everything else)
    # Use module-level singleton so 15-min cache persists across calls
    macro = _macro_scorer.get_macro_score(symbol)

    return float(np.clip(composite + macro, -100, 100))


def evaluate_params_fast(
    params: dict,
    symbols: list[str],
    ic: IndicatorCache,
) -> tuple[float, float, float]:
    """Fast evaluation using IndicatorCache + _score_at_bar.

    Drop-in replacement for evaluate_params_reference with identical output.

    Returns:
        (neg_mean_corr, neg_mean_hit_rate, noise) -- all to minimize.
    """
    correlations: list[float] = []
    hit_rates: list[float] = []

    for symbol in symbols:
        try:
            fwd = ic.get_fwd_returns(symbol)
        except KeyError:
            continue
        close = ic.get_close(symbol)
        n = len(close)

        if n < MIN_BARS_FOR_SIGNAL + FORWARD_RETURN_BARS:
            continue

        scores: list[float] = []
        indices: list[int] = []
        for i in range(MIN_BARS_FOR_SIGNAL, n, SIGNAL_EVERY_N):
            try:
                s = _score_at_bar(ic, symbol, params, i)
                scores.append(s)
                indices.append(i)
            except Exception:
                continue

        if len(scores) < 10:
            continue

        valid_scores: list[float] = []
        valid_fwd: list[float] = []
        for sv, idx in zip(scores, indices, strict=False):
            if idx < len(fwd) and not np.isnan(fwd[idx]):
                valid_scores.append(sv)
                valid_fwd.append(fwd[idx])

        if len(valid_scores) < 10:
            continue

        scores_arr = np.array(valid_scores)
        fwd_arr = np.array(valid_fwd)

        if np.std(scores_arr) < 1e-10 or np.std(fwd_arr) < 1e-10:
            continue

        corr, _ = pearsonr(scores_arr, fwd_arr)
        hit = float(np.mean(np.sign(scores_arr) == np.sign(fwd_arr)))

        correlations.append(corr)
        hit_rates.append(hit)

    if not correlations:
        return (1.0, 1.0, 1.0)

    return (
        -float(np.mean(correlations)),
        -float(np.mean(hit_rates)),
        float(np.std(correlations)),
    )


# ---------------------------------------------------------------------------
# Multiprocessing worker + fast optimization
# ---------------------------------------------------------------------------

# --- Multiprocessing worker ---

_worker_ic: IndicatorCache | None = None
_worker_symbols: list[str] = []


def _init_worker(
    ohlcv_cache: dict[str, pd.DataFrame],
    fwd_returns: dict[str, np.ndarray],
    symbols: list[str],
) -> None:
    """Initialize per-worker IndicatorCache (called once per process)."""
    global _worker_ic, _worker_symbols
    _worker_ic = IndicatorCache(ohlcv_cache, fwd_returns)
    _worker_symbols = symbols


def _worker_evaluate(params_dict: dict) -> tuple[float, float, float]:
    """Evaluate one parameter set using worker's IndicatorCache."""
    assert _worker_ic is not None
    return evaluate_params_fast(params_dict, _worker_symbols, _worker_ic)


def run_market_optimization_fast(
    market: str,
    symbols: list[str],
    ohlcv_cache: dict[str, pd.DataFrame],
    fwd_returns: dict[str, np.ndarray],
    pop_size: int = DEFAULT_POP_SIZE,
    n_gen: int = DEFAULT_N_GEN,
    seed: int = DEFAULT_SEED,
    n_workers: int = 1,
    verbose: bool = True,
) -> MarketResult:
    """Run NSGA-II with fast evaluation + optional multiprocessing."""
    import multiprocessing as mp

    from pymoo.algorithms.moo.nsga2 import NSGA2
    from pymoo.core.mixed import (
        MixedVariableDuplicateElimination,
        MixedVariableMating,
        MixedVariableSampling,
    )
    from pymoo.core.problem import Problem
    from pymoo.core.variable import Integer, Real
    from pymoo.optimize import minimize

    start = time.time()

    # Build local IndicatorCache (for single-process or as reference)
    ic_local = IndicatorCache(ohlcv_cache, fwd_returns)

    # Optionally set up multiprocessing pool
    pool = None
    if n_workers > 1:
        # Filter ohlcv_cache to only needed symbols
        needed_ohlcv = {s: ohlcv_cache[s] for s in symbols if s in ohlcv_cache}
        needed_fwd = {s: fwd_returns[s] for s in symbols if s in fwd_returns}
        pool = mp.Pool(
            processes=n_workers,
            initializer=_init_worker,
            initargs=(needed_ohlcv, needed_fwd, symbols),
        )

    class BatchIndicatorProblem(Problem):
        def __init__(self) -> None:
            variables: dict = {}
            for i, pr in enumerate(INDICATOR_PARAMS):
                key = f"x{i}"
                if pr.type == "int":
                    variables[key] = Integer(bounds=(int(pr.low), int(pr.high)))
                else:
                    variables[key] = Real(bounds=(float(pr.low), float(pr.high)))
            super().__init__(
                vars=variables,
                n_obj=3,
                n_ieq_constr=2,
                elementwise=True,  # pymoo calls _evaluate per individual
            )
            self.n_evals = 0

        def _evaluate(self, X: dict, out: dict, *args, **kwargs) -> None:
            params = _decode_pymoo_solution(X)
            self.n_evals += 1

            g1 = float(params["ema_fast"] - params["ema_medium"] + 1)
            g2 = float(params["macd_fast"] - params["macd_slow"] + 1)

            if not check_constraints(params):
                out["F"] = [1.0, 1.0, 1.0]
                out["G"] = [max(0.0, g1), max(0.0, g2)]
                return

            if pool is not None:
                result = pool.apply(_worker_evaluate, (params,))
            else:
                result = evaluate_params_fast(params, symbols, ic_local)

            out["F"] = list(result)
            out["G"] = [max(0.0, g1), max(0.0, g2)]

    problem = BatchIndicatorProblem()

    algorithm = NSGA2(
        pop_size=pop_size,
        sampling=MixedVariableSampling(),
        mating=MixedVariableMating(
            eliminate_duplicates=MixedVariableDuplicateElimination(),
        ),
        eliminate_duplicates=MixedVariableDuplicateElimination(),
    )

    if verbose:
        print(f"\n{'=' * 60}")
        print(
            f"  FAST Optimizing: {market} ({len(symbols)} symbols, {n_workers} workers)"
        )
        print(f"  Pop: {pop_size}, Gen: {n_gen}")
        print(f"{'=' * 60}")

    res = minimize(problem, algorithm, ("n_gen", n_gen), seed=seed, verbose=verbose)

    if pool is not None:
        pool.close()
        pool.join()

    elapsed = time.time() - start

    # Extract Pareto front (same logic as run_market_optimization)
    pareto_solutions: list[dict] = []
    if res.X is not None:
        x_array = res.X
        f_array = res.F
        if not hasattr(x_array, "__len__") or (
            isinstance(x_array, np.ndarray) and x_array.ndim == 0
        ):
            x_array = [x_array.item() if isinstance(x_array, np.ndarray) else x_array]
            f_array = (
                f_array.reshape(1, -1) if isinstance(f_array, np.ndarray) else [f_array]
            )
        for x_row, f_row in zip(x_array, f_array, strict=False):
            sol_params = _decode_pymoo_solution(x_row)
            obj_tuple = tuple(float(v) for v in f_row)
            pareto_solutions.append({"params": sol_params, "objectives": obj_tuple})

    # Select best (same logic as run_market_optimization)
    best_params = {p.name: p.default for p in INDICATOR_PARAMS}
    best_obj: tuple = (0.0, 0.0, 1.0)
    filtered = [
        s
        for s in pareto_solutions
        if len(s["objectives"]) >= 2
        and -s["objectives"][1] >= MIN_HIT_RATE
        and (len(s["objectives"]) < 3 or s["objectives"][2] <= MAX_NOISE)
    ]
    if not filtered:
        filtered = pareto_solutions
    if filtered:
        filtered.sort(key=lambda s: s["objectives"][0])
        best = filtered[0]
        best_params = best["params"]
        best_obj = best["objectives"]

    return MarketResult(
        market=market,
        pareto_solutions=pareto_solutions,
        best_params=best_params,
        best_objectives=best_obj,
        n_generations=n_gen,
        n_evaluations=problem.n_evals,
        elapsed_seconds=elapsed,
    )


# ---------------------------------------------------------------------------
# Objective evaluation
# ---------------------------------------------------------------------------


def evaluate_params_reference(
    params: dict,
    symbols: list[str],
    ohlcv_cache: dict[str, pd.DataFrame],
    fwd_returns: dict[str, np.ndarray],
) -> tuple[float, float, float]:
    """Evaluate indicator params for one market.

    Returns:
        ``(neg_mean_corr, neg_mean_hit_rate, noise)`` -- all to **minimize**.
    """
    scorer = UnifiedSignalScorer.from_params(params)
    correlations: list[float] = []
    hit_rates: list[float] = []

    for symbol in symbols:
        if symbol not in ohlcv_cache or symbol not in fwd_returns:
            continue
        df = ohlcv_cache[symbol]
        fwd = fwd_returns[symbol]

        if len(df) < MIN_BARS_FOR_SIGNAL + FORWARD_RETURN_BARS:
            continue

        # Generate signals at every Nth bar (matches production cadence)
        scores: list[float] = []
        indices: list[int] = []
        for i in range(MIN_BARS_FOR_SIGNAL, len(df), SIGNAL_EVERY_N):
            try:
                signal = scorer.generate_signal(df.iloc[: i + 1], symbol=symbol)
                scores.append(signal.score)
                indices.append(i)
            except Exception:
                continue

        scorer.clear_cache()

        if len(scores) < 10:
            continue

        # Align with forward returns
        valid_scores: list[float] = []
        valid_fwd: list[float] = []
        for score_val, idx in zip(scores, indices, strict=False):
            if idx < len(fwd) and not np.isnan(fwd[idx]):
                valid_scores.append(score_val)
                valid_fwd.append(fwd[idx])

        if len(valid_scores) < 10:
            continue

        scores_arr = np.array(valid_scores)
        fwd_arr = np.array(valid_fwd)

        # Skip if constant (pearsonr would fail)
        if np.std(scores_arr) < 1e-10 or np.std(fwd_arr) < 1e-10:
            continue

        corr, _ = pearsonr(scores_arr, fwd_arr)
        hit = float(np.mean(np.sign(scores_arr) == np.sign(fwd_arr)))

        correlations.append(corr)
        hit_rates.append(hit)

    if not correlations:
        return (1.0, 1.0, 1.0)  # Penalty for no valid evaluations

    return (
        -float(np.mean(correlations)),  # minimize = maximize correlation
        -float(np.mean(hit_rates)),  # minimize = maximize hit rate
        float(np.std(correlations)),  # minimize noise
    )


# ---------------------------------------------------------------------------
# pymoo helpers
# ---------------------------------------------------------------------------


def _decode_pymoo_solution(x_dict: dict) -> dict:
    """Decode a pymoo mixed-variable solution dict to a flat param dict."""
    params: dict = {}
    for i, pr in enumerate(INDICATOR_PARAMS):
        key = f"x{i}"
        val = x_dict.get(key, pr.default)
        # pymoo may return numpy scalar types -- convert to native Python
        if pr.type == "int":
            params[pr.name] = int(round(float(val)))
        else:
            params[pr.name] = float(val)
    return params


# ---------------------------------------------------------------------------
# Phase 1: NSGA-II per market
# ---------------------------------------------------------------------------


def run_market_optimization(
    market: str,
    symbols: list[str],
    ohlcv_cache: dict[str, pd.DataFrame],
    fwd_returns: dict[str, np.ndarray],
    pop_size: int = DEFAULT_POP_SIZE,
    n_gen: int = DEFAULT_N_GEN,
    seed: int = DEFAULT_SEED,
    verbose: bool = True,
) -> MarketResult:
    """Run NSGA-II optimization for one market."""
    from pymoo.algorithms.moo.nsga2 import NSGA2
    from pymoo.core.mixed import (
        MixedVariableDuplicateElimination,
        MixedVariableMating,
        MixedVariableSampling,
    )
    from pymoo.core.problem import ElementwiseProblem
    from pymoo.core.variable import Integer, Real
    from pymoo.optimize import minimize

    start = time.time()

    # ------------------------------------------------------------------
    # Define the multi-objective problem
    # ------------------------------------------------------------------
    class IndicatorProblem(ElementwiseProblem):
        def __init__(self) -> None:
            variables: dict = {}
            for i, pr in enumerate(INDICATOR_PARAMS):
                key = f"x{i}"
                if pr.type == "int":
                    variables[key] = Integer(bounds=(int(pr.low), int(pr.high)))
                else:
                    variables[key] = Real(bounds=(float(pr.low), float(pr.high)))
            super().__init__(
                vars=variables,
                n_obj=3,
                n_ieq_constr=2,
            )
            self.n_evals = 0

        def _evaluate(self, X: dict, out: dict, *args, **kwargs) -> None:  # type: ignore[override]
            params = _decode_pymoo_solution(X)
            self.n_evals += 1

            # Inequality constraints (g <= 0 means satisfied)
            g1 = float(params["ema_fast"] - params["ema_medium"] + 1)
            g2 = float(params["macd_fast"] - params["macd_slow"] + 1)

            if not check_constraints(params):
                out["F"] = [1.0, 1.0, 1.0]
                out["G"] = [max(0.0, g1), max(0.0, g2)]
                return

            objectives = evaluate_params_reference(
                params, symbols, ohlcv_cache, fwd_returns
            )
            out["F"] = list(objectives)
            out["G"] = [max(0.0, g1), max(0.0, g2)]

    problem = IndicatorProblem()

    # NSGA-II with mixed-variable operators (int + float)
    algorithm = NSGA2(
        pop_size=pop_size,
        sampling=MixedVariableSampling(),
        mating=MixedVariableMating(
            eliminate_duplicates=MixedVariableDuplicateElimination(),
        ),
        eliminate_duplicates=MixedVariableDuplicateElimination(),
    )

    if verbose:
        print(f"\n{'=' * 60}")
        print(f"  Optimizing market: {market} ({len(symbols)} symbols)")
        print(f"  Pop size: {pop_size}, Generations: {n_gen}")
        print(f"{'=' * 60}")

    res = minimize(
        problem,
        algorithm,
        ("n_gen", n_gen),
        seed=seed,
        verbose=verbose,
    )

    elapsed = time.time() - start

    # ------------------------------------------------------------------
    # Extract Pareto-front solutions
    # ------------------------------------------------------------------
    pareto_solutions: list[dict] = []
    if res.X is not None:
        # res.X is an ndarray of dicts, res.F is (N, 3) float array
        x_array = res.X
        f_array = res.F

        # Handle single-solution edge case
        if not hasattr(x_array, "__len__") or (
            isinstance(x_array, np.ndarray) and x_array.ndim == 0
        ):
            x_array = [x_array.item() if isinstance(x_array, np.ndarray) else x_array]
            f_array = (
                f_array.reshape(1, -1) if isinstance(f_array, np.ndarray) else [f_array]
            )

        for x_row, f_row in zip(x_array, f_array, strict=False):
            sol_params = _decode_pymoo_solution(x_row)
            obj_tuple = tuple(float(v) for v in f_row)
            pareto_solutions.append(
                {
                    "params": sol_params,
                    "objectives": obj_tuple,
                }
            )

    # ------------------------------------------------------------------
    # Phase 2: Select best from Pareto front
    # ------------------------------------------------------------------
    best_params = {p.name: p.default for p in INDICATOR_PARAMS}
    best_obj: tuple = (0.0, 0.0, 1.0)

    # Filter by hit-rate and noise thresholds
    filtered = [
        s
        for s in pareto_solutions
        if len(s["objectives"]) >= 2
        and -s["objectives"][1] >= MIN_HIT_RATE
        and (len(s["objectives"]) < 3 or s["objectives"][2] <= MAX_NOISE)
    ]

    if not filtered:
        filtered = pareto_solutions  # Fallback to unfiltered

    if filtered:
        # Sort by negative correlation (most negative = highest positive correlation)
        filtered.sort(key=lambda s: s["objectives"][0])
        best = filtered[0]
        best_params = best["params"]
        best_obj = best["objectives"]

    return MarketResult(
        market=market,
        pareto_solutions=pareto_solutions,
        best_params=best_params,
        best_objectives=best_obj,
        n_generations=n_gen,
        n_evaluations=problem.n_evals,
        elapsed_seconds=elapsed,
    )


# ---------------------------------------------------------------------------
# OHLCV loading
# ---------------------------------------------------------------------------


def load_ohlcv_cache(
    symbols: list[str],
    skip_download: bool = False,
) -> dict[str, pd.DataFrame]:
    """Load OHLCV data for all symbols via HybridFetcher.

    When *skip_download* is True, loads from a pickle cache file instead
    of re-fetching from Yahoo/IBKR.  The cache is written after every
    fresh download so subsequent runs with --skip-download are fast.
    """
    # --- Try loading from cache ---
    if skip_download and OHLCV_CACHE_PATH.exists():
        cache_mtime = datetime.fromtimestamp(OHLCV_CACHE_PATH.stat().st_mtime)
        cache_age = datetime.now() - cache_mtime
        hours_ago = cache_age.total_seconds() / 3600
        print(
            f"  Loading OHLCV cache from {OHLCV_CACHE_PATH.name} "
            f"({hours_ago:.1f}h old)"
        )
        with open(OHLCV_CACHE_PATH, "rb") as f:
            cache: dict[str, pd.DataFrame] = pickle.load(f)
        print(f"  Loaded {len(cache)} symbols from cache")
        return cache
    elif skip_download:
        print(f"  Cache not found at {OHLCV_CACHE_PATH}, falling back to download")

    # --- Fresh download ---
    from src.market_data.hybrid_fetcher import HybridFetcher

    cache = {}
    fetcher = HybridFetcher()

    for sym in symbols:
        try:
            df = fetcher.fetch(sym, period="6mo", interval="1h")
            if df is not None and len(df) >= MIN_BARS_FOR_SIGNAL:
                # Normalize columns to lowercase
                df.columns = [c.lower() for c in df.columns]
                cache[sym] = df
        except Exception as e:
            logger.warning("Failed to fetch %s: %s", sym, e)

    # --- Save cache for next --skip-download run ---
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    with open(OHLCV_CACHE_PATH, "wb") as f:
        pickle.dump(cache, f, protocol=pickle.HIGHEST_PROTOCOL)
    size_mb = OHLCV_CACHE_PATH.stat().st_size / (1024 * 1024)
    print(f"  Saved OHLCV cache ({size_mb:.1f} MB, {len(cache)} symbols)")

    return cache


# ---------------------------------------------------------------------------
# Results I/O
# ---------------------------------------------------------------------------


def save_results(report: OptimizationReport) -> Path:
    """Save optimization results to JSON."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    date_str = datetime.now().strftime("%Y-%m-%d")
    path = RESULTS_DIR / f"results_{date_str}.json"

    data: dict = {
        "timestamp": report.timestamp,
        "total_elapsed_seconds": report.total_elapsed,
        "markets": {},
    }
    for market, result in report.markets.items():
        data["markets"][market] = {
            "best_params": result.best_params,
            "best_objectives": list(result.best_objectives),
            "n_pareto_solutions": len(result.pareto_solutions),
            "n_evaluations": result.n_evaluations,
            "elapsed_seconds": result.elapsed_seconds,
            "pareto_front": [
                {"params": s["params"], "objectives": list(s["objectives"])}
                for s in result.pareto_solutions[:10]  # Top 10 only
            ],
        }

    with open(path, "w") as f:
        json.dump(data, f, indent=2)

    return path


def print_summary(report: OptimizationReport) -> None:
    """Print human-readable optimization summary."""
    print(f"\n{'=' * 70}")
    print("  INDICATOR OPTIMIZATION RESULTS")
    print(f"  {report.timestamp}")
    print(f"{'=' * 70}")

    for market, result in report.markets.items():
        obj = result.best_objectives
        corr = -obj[0] if len(obj) > 0 else 0
        hit = -obj[1] if len(obj) > 1 else 0
        noise = obj[2] if len(obj) > 2 else 0

        print(f"\n  {market:12s} | corr={corr:+.4f}  hit={hit:.1%}  noise={noise:.4f}")
        print(
            f"  {'':12s} | evals={result.n_evaluations}  "
            f"pareto={len(result.pareto_solutions)}  "
            f"time={result.elapsed_seconds:.0f}s"
        )

        # Show params that differ from defaults
        defaults = {p.name: p.default for p in INDICATOR_PARAMS}
        changes = {
            k: v
            for k, v in result.best_params.items()
            if k in defaults and v != defaults[k]
        }
        if changes:
            changes_str = ", ".join(f"{k}={v}" for k, v in changes.items())
            print(f"  {'':12s} | changes: {changes_str}")
        else:
            print(f"  {'':12s} | no changes from defaults")

    print(f"\n  Total time: {report.total_elapsed:.0f}s")
    print(f"{'=' * 70}\n")


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(
        description="NSGA-II Indicator Parameter Optimizer"
    )
    parser.add_argument(
        "--market",
        type=str,
        help="Optimize single market (e.g. crypto, us_stock)",
    )
    parser.add_argument(
        "--pop-size",
        type=int,
        default=DEFAULT_POP_SIZE,
        help=f"Population size (default: {DEFAULT_POP_SIZE})",
    )
    parser.add_argument(
        "--n-gen",
        type=int,
        default=DEFAULT_N_GEN,
        help=f"Number of generations (default: {DEFAULT_N_GEN})",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"Random seed (default: {DEFAULT_SEED})",
    )
    parser.add_argument(
        "--skip-download",
        action="store_true",
        help="Skip OHLCV download (use cached)",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress pymoo verbose output",
    )
    parser.add_argument(
        "--no-fast",
        action="store_true",
        help="Use original slow evaluation (for comparison only)",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=0,
        help="Number of worker processes (0 = auto-detect cores)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    start_total = time.time()
    report = OptimizationReport(timestamp=datetime.now().isoformat())

    # Load market groups from validated watchlist
    all_groups = load_market_groups()
    if not all_groups:
        print(
            "ERROR: No market groups found. Run scripts/weekly_symbol_validator.py first."
        )
        return

    # Filter to requested market
    if args.market:
        if args.market not in all_groups:
            print(
                f"ERROR: Unknown market '{args.market}'. "
                f"Available: {list(all_groups.keys())}"
            )
            return
        groups = {args.market: all_groups[args.market]}
    else:
        groups = all_groups

    # Collect all unique symbols
    all_symbols: list[str] = []
    for syms in groups.values():
        all_symbols.extend(syms)
    all_symbols = sorted(set(all_symbols))

    print(
        f"Loading OHLCV for {len(all_symbols)} symbols across {len(groups)} markets..."
    )
    ohlcv_cache = load_ohlcv_cache(all_symbols, skip_download=args.skip_download)
    print(f"Loaded {len(ohlcv_cache)} symbols successfully.")

    # Precompute forward returns
    print("Computing forward returns...")
    fwd_returns = precompute_forward_returns(ohlcv_cache)
    print(f"Forward returns computed for {len(fwd_returns)} symbols.")

    import os

    n_workers = args.workers if args.workers > 0 else max(1, os.cpu_count() or 1)
    use_fast = not args.no_fast
    if use_fast:
        print(f"Using FAST evaluation with {n_workers} workers")
    else:
        print("Using REFERENCE (slow) evaluation")

    # Run optimization for each market
    for market, symbols in groups.items():
        valid_symbols = [s for s in symbols if s in ohlcv_cache and s in fwd_returns]
        if len(valid_symbols) < 2:
            print(
                f"Skipping {market}: only {len(valid_symbols)} valid symbols (need >= 2)"
            )
            continue

        if use_fast:
            result = run_market_optimization_fast(
                market=market,
                symbols=valid_symbols,
                ohlcv_cache=ohlcv_cache,
                fwd_returns=fwd_returns,
                pop_size=args.pop_size,
                n_gen=args.n_gen,
                seed=args.seed,
                n_workers=n_workers,
                verbose=not args.quiet,
            )
        else:
            result = run_market_optimization(
                market=market,
                symbols=valid_symbols,
                ohlcv_cache=ohlcv_cache,
                fwd_returns=fwd_returns,
                pop_size=args.pop_size,
                n_gen=args.n_gen,
                seed=args.seed,
                verbose=not args.quiet,
            )
        report.markets[market] = result

        # Incremental save — preserves completed markets if killed mid-run
        report.total_elapsed = time.time() - start_total
        results_path = save_results(report)
        print(f"  [Saved incremental results to: {results_path}]")

    report.total_elapsed = time.time() - start_total

    # Final save and print
    results_path = save_results(report)
    print_summary(report)
    print(f"Results saved to: {results_path}")


if __name__ == "__main__":
    main()
