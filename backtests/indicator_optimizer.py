#!/usr/bin/env python3
"""NSGA-III indicator parameter optimizer -- per-market signal param optimization.

Optimizes upstream indicator parameters (MACD, RSI, BB, EMA, ROC, KAMA, OBV)
per market using NSGA-III with Das-Dennis reference directions for 3-objective
optimization.  Uses forward-returns correlation as fast proxy, validated via
CPCV staged engine.

Usage:
    python backtests/indicator_optimizer.py                        # Full run (8 markets)
    python backtests/indicator_optimizer.py --market crypto         # Single market
    python backtests/indicator_optimizer.py --pop-size 20 --n-gen 5 # Quick smoke test
    python backtests/indicator_optimizer.py --skip-download         # Reuse cached OHLCV
    python backtests/indicator_optimizer.py --cv                    # Holdout CV (train+OOS)
    python backtests/indicator_optimizer.py --cv-full               # Full CPCV (~5x slower)
"""

from __future__ import annotations

import argparse
import json
import logging
import pickle
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

# Import from our config module
from backtests.indicator_optimizer_config import (
    CV_EMBARGO_BARS,
    CV_MIN_SIGNAL_BARS_PER_FOLD,
    CV_N_FOLDS,
    CV_OVERFIT_THRESHOLD,
    CV_PURGE_BARS,
    CV_TEST_FOLD,
    DEFAULT_N_GEN,
    DEFAULT_POP_SIZE,
    DEFAULT_SEED,
    FORWARD_RETURN_BARS,
    INDICATOR_PARAMS,
    MAX_NOISE,
    MIN_BARS_FOR_SIGNAL,
    MIN_HIT_RATE,
    N_OBJECTIVES,
    RESTART_INJECT_RATIO,
    RESTART_MAX,
    RESTART_PATIENCE,
    RESTART_TOL,
    SCORE_THRESHOLD,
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
RESULTS_RETENTION_COUNT = 20

# Module-level singleton so 15-min cache persists across _score_at_bar() calls
_macro_scorer = MacroScorer()

# GPU array module: set to cupy via init_gpu(), defaults to numpy
_xp = np  # type: ignore[assignment]


def init_gpu() -> bool:
    """Try to initialize CuPy for GPU acceleration. Returns True if successful.

    Validates that CuPy can actually execute CUDA kernels, not just detect the GPU.
    Device detection works without NVRTC, but real operations (where/clip/asarray)
    require the full CUDA toolkit (nvrtc, cuBLAS, cuRAND DLLs).

    On Windows, nvidia-cuda-nvrtc-cu12 installs DLLs under site-packages/nvidia/
    but CuPy can't find them unless they're in PATH or added via os.add_dll_directory.
    """
    global _xp
    try:
        import os
        import sys

        # Windows: register nvidia DLL directories before importing cupy kernels.
        # nvidia-cuda-nvrtc-cu12 installs DLLs under site-packages/nvidia/ but
        # CuPy/NVRTC can't find them unless they're on PATH.
        if sys.platform == "win32":
            import site

            for sp in site.getsitepackages():
                for subdir in ("cuda_nvrtc", "cuda_runtime"):
                    d = os.path.join(sp, "nvidia", subdir, "bin")
                    if os.path.isdir(d):
                        os.add_dll_directory(d)
                        os.environ["PATH"] = d + ";" + os.environ.get("PATH", "")

        import cupy as cp

        # Verify GPU is actually available
        cp.cuda.Device(0).compute_capability
        # Verify CUDA operations actually work (needs NVRTC + runtime DLLs)
        _test = cp.asarray(np.array([1.0, 2.0, 3.0]))
        _ = cp.where(_test > 1.5, _test, _test)  # triggers kernel compilation
        _xp = cp
        return True
    except Exception:
        _xp = np
        return False


# ---------------------------------------------------------------------------
# Convergence restart callback
# ---------------------------------------------------------------------------


class RestartOnStagnation:
    """pymoo-compatible callback that injects random individuals when the Pareto front stagnates.

    Tracks the ideal point (best value per objective) across generations.
    If the max absolute delta falls below ``tol`` for ``patience`` consecutive
    generations, replaces ``inject_ratio`` of the population with fresh random
    individuals while preserving the elite front.
    """

    def __init__(
        self,
        patience: int = RESTART_PATIENCE,
        tol: float = RESTART_TOL,
        max_restarts: int = RESTART_MAX,
        inject_ratio: float = RESTART_INJECT_RATIO,
    ) -> None:
        self.patience = patience
        self.tol = tol
        self.max_restarts = max_restarts
        self.inject_ratio = inject_ratio

        self._prev_ideal: np.ndarray | None = None
        self._stagnant_gens = 0
        self.n_restarts = 0

    def __call__(self, algorithm: Any) -> None:
        """Called by pymoo after each generation (pymoo invokes callback as callable)."""
        from pymoo.core.population import Population

        opt = algorithm.opt
        if opt is None:
            return
        F = opt.get("F")
        if F is None or len(F) == 0:
            return

        ideal = F.min(axis=0)

        if self._prev_ideal is not None:
            delta = np.max(np.abs(ideal - self._prev_ideal))
            if delta < self.tol:
                self._stagnant_gens += 1
            else:
                self._stagnant_gens = 0

        self._prev_ideal = ideal.copy()

        if self._stagnant_gens >= self.patience and self.n_restarts < self.max_restarts:
            self._do_restart(algorithm, Population)

    def _do_restart(self, algorithm: Any, Population: type) -> None:
        """Replace part of the population with fresh random individuals."""
        self.n_restarts += 1
        self._stagnant_gens = 0

        pop = algorithm.pop
        n_pop = len(pop)
        n_inject = int(n_pop * self.inject_ratio)
        n_keep = n_pop - n_inject

        # pop is already sorted by non-domination rank (best individuals first)
        survivors = pop[:n_keep]

        # Generate fresh random individuals via the problem's sampling
        from pymoo.core.evaluator import Evaluator
        from pymoo.core.mixed import MixedVariableSampling

        sampling = MixedVariableSampling()
        new_pop = sampling(algorithm.problem, n_inject)

        # Evaluate new individuals so they have F/G/CV values —
        # pymoo survival selection crashes on unevaluated individuals
        Evaluator().eval(algorithm.problem, new_pop)

        algorithm.pop = Population.merge(survivors, new_pop)

        print(
            f"  \u21bb Restart {self.n_restarts}/{self.max_restarts}: "
            f"injected {n_inject} random individuals (kept {n_keep} elite)"
        )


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
    n_restarts: int = 0
    # CV fields (None when cv_mode="none")
    cv_mode: str | None = None
    is_metrics: dict[str, float] | None = None  # {corr, hit, noise}
    oos_metrics: dict[str, float] | None = None  # {corr, hit, noise}
    overfit_ratio: float | None = None


@dataclass
class OptimizationReport:
    """Full optimization report across all markets."""

    timestamp: str
    markets: dict[str, MarketResult] = field(default_factory=dict)
    total_elapsed: float = 0.0


@dataclass
class CVFoldIndices:
    """Bar indices for one train/test split across symbols."""

    train_indices: dict[str, np.ndarray]  # symbol -> array of train bar indices
    test_indices: dict[str, np.ndarray]  # symbol -> array of test bar indices


# ---------------------------------------------------------------------------
# Cross-validation fold creation
# ---------------------------------------------------------------------------


def create_cv_folds(
    ohlcv_cache: dict[str, pd.DataFrame],
    n_folds: int = CV_N_FOLDS,
    test_fold: int = CV_TEST_FOLD,
    purge_bars: int = CV_PURGE_BARS,
    embargo_bars: int = CV_EMBARGO_BARS,
) -> CVFoldIndices:
    """Create temporal train/test split with purge+embargo gap.

    Splits each symbol's bar range [MIN_BARS_FOR_SIGNAL, N) into ``n_folds``
    chronological folds. The ``test_fold`` becomes the test set; all other
    folds (minus purge/embargo buffer) become the train set.

    Only bar indices on ``SIGNAL_EVERY_N`` cadence are included (matching
    the evaluation loop in ``evaluate_params_fast``).

    Args:
        ohlcv_cache: Symbol -> OHLCV DataFrame.
        n_folds: Number of chronological folds.
        test_fold: Which fold is the test set (0-indexed).
        purge_bars: Bars to remove *before* test fold start.
        embargo_bars: Bars to remove *after* test fold end.

    Returns:
        CVFoldIndices with train and test bar index arrays per symbol.
    """
    train_indices: dict[str, np.ndarray] = {}
    test_indices: dict[str, np.ndarray] = {}

    for symbol, df in ohlcv_cache.items():
        n = len(df)
        if n < MIN_BARS_FOR_SIGNAL + FORWARD_RETURN_BARS:
            continue

        # Usable bar range for signal evaluation
        start_bar = MIN_BARS_FOR_SIGNAL
        end_bar = n  # exclusive

        # All candidate signal bars on cadence
        all_bars = np.arange(start_bar, end_bar, SIGNAL_EVERY_N)
        if len(all_bars) < n_folds * CV_MIN_SIGNAL_BARS_PER_FOLD:
            continue

        # Fold boundaries (in raw bar index space, not signal-cadence space)
        fold_size = (end_bar - start_bar) / n_folds
        fold_start = start_bar + int(test_fold * fold_size)
        fold_end = start_bar + int((test_fold + 1) * fold_size)

        # Purge zone: bars before test fold whose forward returns leak into test
        purge_start = max(start_bar, fold_start - purge_bars)
        # Embargo zone: bars after test fold to prevent autocorrelation
        embargo_end = min(end_bar, fold_end + embargo_bars)

        # Classify each signal bar
        train_list: list[int] = []
        test_list: list[int] = []
        for bar in all_bars:
            if fold_start <= bar < fold_end:
                test_list.append(bar)
            elif purge_start <= bar < fold_start:
                pass  # purge zone — excluded from both
            elif fold_end <= bar < embargo_end:
                pass  # embargo zone — excluded from both
            else:
                train_list.append(bar)

        if len(test_list) < CV_MIN_SIGNAL_BARS_PER_FOLD:
            continue
        if len(train_list) < CV_MIN_SIGNAL_BARS_PER_FOLD:
            continue

        train_indices[symbol] = np.array(train_list, dtype=np.intp)
        test_indices[symbol] = np.array(test_list, dtype=np.intp)

    return CVFoldIndices(train_indices=train_indices, test_indices=test_indices)


def create_cv_folds_all_paths(
    ohlcv_cache: dict[str, pd.DataFrame],
    n_folds: int = CV_N_FOLDS,
    purge_bars: int = CV_PURGE_BARS,
    embargo_bars: int = CV_EMBARGO_BARS,
) -> list[CVFoldIndices]:
    """Create all K fold splits for full CPCV mode.

    Returns a list of ``n_folds`` CVFoldIndices, one per test fold.
    """
    return [
        create_cv_folds(
            ohlcv_cache,
            n_folds=n_folds,
            test_fold=k,
            purge_bars=purge_bars,
            embargo_bars=embargo_bars,
        )
        for k in range(n_folds)
    ]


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
        fwd_slice[nonzero] = (close[forward_bars:][nonzero] - valid[nonzero]) / valid[nonzero]
        fwd_returns[symbol] = fwd
    return fwd_returns


# ---------------------------------------------------------------------------
# Three-layer indicator cache
# ---------------------------------------------------------------------------


class IndicatorCache:
    """Three-layer indicator cache for fast optimizer evaluation.

    L1: Raw arrays (close, high, low, volume) + period-independent (OBV, TR, prev_close).
    L2: Variable indicator variants (EMA periods 3-100, RSI periods 5-30).
    L3: Lazy-cached parameterized indicators (ATR, ADX, ROC, KAMA, etc.) + MACD/Bollinger.
    """

    L3_CACHE_LIMIT = 2000  # Max entries before eviction
    L3_EVICT_COUNT = 1000  # Entries to evict when limit reached

    def __init__(
        self,
        ohlcv_cache: dict[str, pd.DataFrame],
        fwd_returns: dict[str, np.ndarray],
    ) -> None:
        self.symbols = list(ohlcv_cache.keys())
        self._fwd_returns = fwd_returns
        self._variable: dict[tuple[str, str, int], np.ndarray] = {}
        self._macd_cache: dict[
            tuple[str, int, int, int], tuple[np.ndarray, np.ndarray, np.ndarray]
        ] = {}
        self._bollinger_cache: dict[tuple[str, int, float], tuple[np.ndarray, ...]] = {}
        # L1: raw arrays + period-independent
        self._close: dict[str, np.ndarray] = {}
        self._high: dict[str, np.ndarray] = {}
        self._low: dict[str, np.ndarray] = {}
        self._volume: dict[str, np.ndarray] = {}
        self._tr: dict[str, np.ndarray] = {}  # True Range (period-independent base for ATR/ADX)
        self._prev_close: dict[str, np.ndarray] = {}
        self._obv: dict[str, np.ndarray] = {}  # OBV cumsum (period-independent)
        # L3: lazy-cached parameterized indicators
        self._l3_cache: dict[tuple, object] = {}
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
        out[window - 1 :] = cumsum[window - 1 :] - np.concatenate([[0], cumsum[:-window]])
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
    def _kama(close: np.ndarray, er: np.ndarray, fast_p: int = 2, slow_p: int = 30) -> np.ndarray:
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
        """Compute L1 raw arrays + period-independent indicators + L2 variable caches."""
        for symbol, df in ohlcv_cache.items():
            if symbol not in self._fwd_returns:
                continue
            df = df.copy()
            df.columns = [c.lower() for c in df.columns]

            close = df["close"].values.astype(float)
            high = df["high"].values.astype(float)
            low = df["low"].values.astype(float)
            volume = df["volume"].values.astype(float)
            n = len(close)

            # L1: raw arrays
            self._close[symbol] = close
            self._high[symbol] = high
            self._low[symbol] = low
            self._volume[symbol] = volume

            # L1: period-independent base indicators
            prev_close = np.empty(n)
            prev_close[0] = np.nan
            prev_close[1:] = close[:-1]
            self._prev_close[symbol] = prev_close

            # True Range (base for ATR/ADX — period-independent)
            tr = np.fmax(high - low, np.fmax(np.abs(high - prev_close), np.abs(low - prev_close)))
            self._tr[symbol] = tr

            # OBV (cumulative sum — no period parameter)
            sign_diff = np.sign(np.diff(close, prepend=close[0]))
            sign_diff[0] = 0
            self._obv[symbol] = np.cumsum(sign_diff * volume)

            # --- L2: Variable indicators (widened ranges for 20-param space) ---
            # EMA variants: covers ema_fast (3-20), ema_medium (12-45), ema_trend (25-100)
            for period in range(3, 101):
                ema_arr = self._ema(close, period)
                if 3 <= period <= 20:
                    self._variable[(symbol, "ema_fast", period)] = ema_arr
                if 12 <= period <= 45:
                    self._variable[(symbol, "ema_medium", period)] = ema_arr
                if 25 <= period <= 100:
                    self._variable[(symbol, "ema_trend", period)] = ema_arr

            # RSI variants (5-30)
            for period in range(5, 31):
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

    # --- L3 cache eviction helper ---

    def _l3_evict_if_needed(self) -> None:
        """Evict oldest entries from L3 cache when limit is exceeded."""
        if len(self._l3_cache) > self.L3_CACHE_LIMIT:
            to_del = list(self._l3_cache.keys())[: self.L3_EVICT_COUNT]
            for k in to_del:
                del self._l3_cache[k]

    # --- L3 lazy-cached accessor methods ---

    def get_atr(self, symbol: str, period: int) -> np.ndarray:
        """L3 lazy-cached ATR (Wilder EMA of True Range)."""
        key = (symbol, "atr", period)
        if key not in self._l3_cache:
            self._l3_cache[key] = self._wilder_ema(self._tr[symbol], period)
            self._l3_evict_if_needed()
        return self._l3_cache[key]  # type: ignore[return-value]

    def get_adx(self, symbol: str, period: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """L3 lazy-cached ADX + DI (adx, plus_di, minus_di)."""
        key = (symbol, "adx", period)
        if key not in self._l3_cache:
            high = self._high[symbol]
            low = self._low[symbol]
            tr = self._tr[symbol]

            plus_dm = np.diff(high, prepend=high[0])
            minus_dm = -np.diff(low, prepend=low[0])
            pm_mask = (plus_dm > minus_dm) & (plus_dm > 0)
            mm_mask = (minus_dm > plus_dm) & (minus_dm > 0)
            plus_dm = np.where(pm_mask, plus_dm, 0.0)
            minus_dm = np.where(mm_mask, minus_dm, 0.0)

            tr_sum = self._rolling_sum(tr, period)
            tr_sum_safe = np.where(tr_sum == 0, np.nan, tr_sum)
            plus_di = 100 * self._rolling_sum(plus_dm, period) / tr_sum_safe
            minus_di = 100 * self._rolling_sum(minus_dm, period) / tr_sum_safe
            di_sum = plus_di + minus_di
            di_sum_safe = np.where(di_sum == 0, np.nan, di_sum)
            dx = 100 * np.abs(plus_di - minus_di) / di_sum_safe
            adx = self._rolling_mean(dx, period)
            self._l3_cache[key] = (adx, plus_di, minus_di)
            self._l3_evict_if_needed()
        return self._l3_cache[key]  # type: ignore[return-value]

    def get_roc(self, symbol: str, period: int) -> np.ndarray:
        """L3 lazy-cached Rate of Change."""
        key = (symbol, "roc", period)
        if key not in self._l3_cache:
            close = self._close[symbol]
            n = len(close)
            shifted = np.empty(n)
            shifted[:period] = np.nan
            shifted[period:] = close[:-period]
            shifted_safe = np.where(shifted == 0, np.nan, shifted)
            self._l3_cache[key] = (close / shifted_safe - 1) * 100
            self._l3_evict_if_needed()
        return self._l3_cache[key]  # type: ignore[return-value]

    def get_volume_sma(self, symbol: str, period: int) -> np.ndarray:
        """L3 lazy-cached Volume SMA."""
        key = (symbol, "vol_sma", period)
        if key not in self._l3_cache:
            self._l3_cache[key] = self._rolling_mean(self._volume[symbol], period)
            self._l3_evict_if_needed()
        return self._l3_cache[key]  # type: ignore[return-value]

    def get_volume_ratio(self, symbol: str, period: int) -> np.ndarray:
        """L3 lazy-cached volume / volume_sma ratio."""
        key = (symbol, "vol_ratio", period)
        if key not in self._l3_cache:
            vol_sma = self.get_volume_sma(symbol, period)
            vs_safe = np.where(vol_sma == 0, np.nan, vol_sma)
            self._l3_cache[key] = self._volume[symbol] / vs_safe
            self._l3_evict_if_needed()
        return self._l3_cache[key]  # type: ignore[return-value]

    def get_obv_ema(self, symbol: str, period: int) -> np.ndarray:
        """L3 lazy-cached OBV EMA."""
        key = (symbol, "obv_ema", period)
        if key not in self._l3_cache:
            self._l3_cache[key] = self._ema(self._obv[symbol], period)
            self._l3_evict_if_needed()
        return self._l3_cache[key]  # type: ignore[return-value]

    def get_er(self, symbol: str, period: int) -> np.ndarray:
        """L3 lazy-cached Efficiency Ratio."""
        key = (symbol, "er", period)
        if key not in self._l3_cache:
            close = self._close[symbol]
            price_change = np.abs(
                close - np.concatenate([np.full(period, np.nan), close[:-period]])
            )
            daily_change = np.abs(np.diff(close, prepend=close[0]))
            daily_change[0] = np.nan
            vol_sum = self._rolling_sum(daily_change, period)
            vol_sum_safe = np.where(vol_sum == 0, np.nan, vol_sum)
            er = price_change / vol_sum_safe
            er = np.where(np.isnan(er), 0.0, er)
            self._l3_cache[key] = er
            self._l3_evict_if_needed()
        return self._l3_cache[key]  # type: ignore[return-value]

    def get_kama(self, symbol: str, er_period: int, fast: int, slow: int) -> np.ndarray:
        """L3 lazy-cached KAMA."""
        key = (symbol, "kama", er_period, fast, slow)
        if key not in self._l3_cache:
            close = self._close[symbol]
            er = self.get_er(symbol, er_period)
            self._l3_cache[key] = self._kama(close, er, fast, slow)
            self._l3_evict_if_needed()
        return self._l3_cache[key]  # type: ignore[return-value]

    def get_kama_slope(
        self, symbol: str, er_period: int, fast: int, slow: int, slope_bars: int
    ) -> np.ndarray:
        """L3 lazy-cached KAMA slope."""
        key = (symbol, "kama_slope", er_period, fast, slow, slope_bars)
        if key not in self._l3_cache:
            kama = self.get_kama(symbol, er_period, fast, slow)
            n = len(kama)
            kama_prev = np.empty(n)
            kama_prev[:slope_bars] = np.nan
            kama_prev[slope_bars:] = kama[:-slope_bars]
            kama_prev_safe = np.where((kama_prev == 0) | np.isnan(kama_prev), np.nan, kama_prev)
            slope = np.where(
                np.isnan(kama_prev_safe),
                0.0,
                (kama - kama_prev) / kama_prev_safe * 100,
            )
            self._l3_cache[key] = slope
            self._l3_evict_if_needed()
        return self._l3_cache[key]  # type: ignore[return-value]

    def get_atr_percentile(self, symbol: str, period: int = 14) -> np.ndarray:
        """L3 lazy-cached expanding ATR percentile."""
        key = (symbol, "atr_pctl", period)
        if key not in self._l3_cache:
            atr = self.get_atr(symbol, period)
            self._l3_cache[key] = self._expanding_percentile(atr)
            self._l3_evict_if_needed()
        return self._l3_cache[key]  # type: ignore[return-value]

    # --- L2 + remaining accessors ---

    def get_variable(self, symbol: str, param_name: str, param_value: int) -> np.ndarray:
        """Get L2 pre-computed EMA or RSI variant."""
        return self._variable[(symbol, param_name, param_value)]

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
            bb_std_arr = np.sqrt(np.maximum(sq_mean - bb_mid**2, 0) * period / (period - 1))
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
    from src.core.asset_class import AssetClass
    from src.signals.cfd_scorer import CFD_WEIGHTS
    from src.signals.unified_scorer import (
        CHOPPY_MARKET_MULT,
        COUNTER_TREND_PENALTY,
        DEFAULT_WEIGHTS_RANGING,
        DEFAULT_WEIGHTS_TRENDING,
        FOREX_WEIGHTS,
        MODERATE_CHOP_MULT,
        TREND_ALIGNED_BOOST,
        TRENDING_MARKET_MULT,
    )

    # --- Extract param values ---
    atr_adx_p = int(params.get("atr_adx_period", 14))
    adx_threshold = float(params.get("adx_trend_threshold", 30.0))
    roc_short_p = int(params.get("roc_short", 5))
    roc_medium_p = int(params.get("roc_medium", 10))
    roc_long_p = int(params.get("roc_long", 20))
    vol_sma_p = int(params.get("volume_sma_period", 21))
    obv_ema_p = int(params.get("obv_ema_period", 20))
    er_p = int(params.get("er_period", 10))
    kf = int(params.get("kama_fast", 2))
    ks = int(params.get("kama_slow", 30))
    slope_bars = int(params.get("kama_slope_bars", 5))

    # --- Assemble indicator values at bar_idx ---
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

    # L3 lookups (MACD + Bollinger)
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

    # L3 lookups (parameterized indicators — moved from old L1 fixed)
    atr = ic.get_atr(symbol, atr_adx_p)[bar_idx]
    adx_arr, plus_di_arr, minus_di_arr = ic.get_adx(symbol, atr_adx_p)
    adx = adx_arr[bar_idx]
    plus_di = plus_di_arr[bar_idx]
    minus_di = minus_di_arr[bar_idx]

    roc_5 = ic.get_roc(symbol, roc_short_p)[bar_idx]
    roc_10 = ic.get_roc(symbol, roc_medium_p)[bar_idx]
    roc_20 = ic.get_roc(symbol, roc_long_p)[bar_idx]

    vol_ratio = ic.get_volume_ratio(symbol, vol_sma_p)[bar_idx]

    obv = ic._obv[symbol][bar_idx]
    obv_ema = ic.get_obv_ema(symbol, obv_ema_p)[bar_idx]

    kama = ic.get_kama(symbol, er_p, kf, ks)[bar_idx]
    kama_slope = ic.get_kama_slope(symbol, er_p, kf, ks, slope_bars)[bar_idx]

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
    roc_20 = _nan(roc_20, 0.0)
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
    kama_position = (close - kama) / kama * 100 if kama > 0 and not np.isnan(kama) else 0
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
    avg_roc = (roc_5 + roc_10 + roc_20) / 3
    mom_score += float(np.clip(avg_roc * 10, -30, 30))

    mom_score = float(np.clip(mom_score, -100, 100))

    # ================================================================
    # 3. SCORE_VOLATILITY (matches score_volatility in unified_scorer.py:740-797)
    # ================================================================
    asset_class = AssetClass.for_symbol(symbol)
    is_cfd = asset_class is AssetClass.CFD_INDEX
    is_fx = asset_class is AssetClass.FOREX

    # ATR percentile (expanding, pre-computed in IndicatorCache)
    atr_pctl = ic.get_atr_percentile(symbol, atr_adx_p)[bar_idx]

    if is_cfd:
        # CFD: BB position (±50) only, no VIX in optimizer (static over backtest)
        if bb_pos > 0.5:
            vol_score = 15.0 + (bb_pos - 0.5) * 70.0
        elif bb_pos < -0.5:
            vol_score = -15.0 + (bb_pos + 0.5) * 70.0
        else:
            vol_score = bb_pos * 30.0
        vol_score = float(np.clip(vol_score, -50, 50))
    else:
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
    if is_cfd:
        # CFD: volume is synthetic/zero — always 0
        volume_score = 0.0
    else:
        # Production uses df["close"].iloc[-6] which is close[bar_idx - 5]
        if bar_idx >= 5:
            prev_close = close_arr[bar_idx - 5]
            price_change = (close - prev_close) / prev_close * 100 if abs(prev_close) > 1e-9 else 0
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
    # IBS (shared by both paths)
    high_bar = high_arr[bar_idx]
    low_bar = low_arr[bar_idx]
    hl_range = high_bar - low_bar
    if hl_range > 0:
        ibs = (close - low_bar) / hl_range
    else:
        ibs = 0.5

    if is_cfd:
        # CFD: lower thresholds (0.7), amplified RSI (1.4x), stronger IBS (±15), BB squeeze
        if bb_pos > 0.7:
            rev_score = -40.0 - (bb_pos - 0.7) * 200.0
        elif bb_pos < -0.7:
            rev_score = 40.0 + (-0.7 - bb_pos) * 200.0
        else:
            rev_score = -bb_pos * 40.0

        if (rsi > 70 and bb_pos > 0.3) or (rsi < 30 and bb_pos < -0.3):
            rev_score *= 1.4

        if ibs < 0.2 and bb_pos < -0.3:
            rev_score += 15.0
        elif ibs > 0.8 and bb_pos > 0.3:
            rev_score -= 15.0

        # BB squeeze: narrow bands amplify reversion signal
        bb_width = bb_width_arr[bar_idx]
        if bar_idx >= 20 and bb_width > 0:
            bb_w_history = bb_width_arr[max(bar_idx - 100, 0) : bar_idx + 1]
            bb_w_valid = bb_w_history[~np.isnan(bb_w_history)]
            if len(bb_w_valid) >= 20:
                bb_w_pctl = float(np.sum(bb_w_valid < bb_width) / len(bb_w_valid) * 100)
                if bb_w_pctl < 20 and abs(rev_score) > 5:
                    rev_score += 15.0 * np.sign(rev_score)
    else:
        if bb_pos > 0.9:
            rev_score = -50 - (bb_pos - 0.9) * 500
        elif bb_pos < -0.9:
            rev_score = 50 + (-0.9 - bb_pos) * 500
        else:
            rev_score = -bb_pos * 30

        if (rsi > 70 and bb_pos > 0.5) or (rsi < 30 and bb_pos < -0.5):
            rev_score *= 1.3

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
    if is_cfd:
        weights = CFD_WEIGHTS
    elif is_fx:
        weights = FOREX_WEIGHTS
    elif adx > adx_threshold:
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

    # Trend filter (skip for forex and CFD)
    # CFD: no choppy/counter-trend penalties, only mild trend-aligned boost (1.05x)
    if is_cfd:
        ema_trend_prev_idx = max(bar_idx - 9, 0)
        ema_trend_prev = ema_trend_arr[ema_trend_prev_idx]
        major_trend_up = ema_trend > ema_trend_prev
        if abs(ema_trend) >= 1e-9:
            major_trend_strength = abs(ema_trend - ema_trend_prev) / ema_trend * 100
        else:
            major_trend_strength = 0
        trend_aligned = (major_trend_up and composite > 0) or (not major_trend_up and composite < 0)
        if major_trend_strength > 0.3 and trend_aligned:
            composite *= 1.05
    elif not is_fx:
        # Major trend: compare ema_trend at bar_idx vs bar_idx-9
        ema_trend_prev_idx = max(bar_idx - 9, 0)
        ema_trend_prev = ema_trend_arr[ema_trend_prev_idx]
        major_trend_up = ema_trend > ema_trend_prev
        if abs(ema_trend) >= 1e-9:
            major_trend_strength = abs(ema_trend - ema_trend_prev) / ema_trend * 100
        else:
            major_trend_strength = 0

        # Trendiness (ADX + consistency of last 20 closes)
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
            if (major_trend_up and composite < 0) or (not major_trend_up and composite > 0):
                composite *= COUNTER_TREND_PENALTY

        # Trend-aligned boost
        trend_aligned = (major_trend_up and composite > 0) or (not major_trend_up and composite < 0)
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
    macro = _macro_scorer.get_macro_score(symbol)

    return float(np.clip(composite + macro, -100, 100))


def _score_all_bars(
    ic: IndicatorCache,
    symbol: str,
    params: dict,
    bar_indices: np.ndarray,
    xp: Any = None,
) -> np.ndarray:
    """Vectorized scoring of ALL bars at once for a symbol.

    Replaces per-bar _score_at_bar() calls with NumPy array operations.
    Must produce identical output to _score_at_bar() for each bar index.

    Args:
        ic: Pre-built IndicatorCache.
        symbol: Symbol name.
        params: Indicator parameter dict.
        bar_indices: Array of bar indices to score.
        xp: Array module (numpy or cupy). Defaults to numpy.

    Returns:
        Array of scores aligned with bar_indices.
    """
    from src.core.asset_class import AssetClass
    from src.signals.cfd_scorer import CFD_WEIGHTS
    from src.signals.unified_scorer import (
        CHOPPY_MARKET_MULT,
        COUNTER_TREND_PENALTY,
        DEFAULT_WEIGHTS_RANGING,
        DEFAULT_WEIGHTS_TRENDING,
        FOREX_WEIGHTS,
        MODERATE_CHOP_MULT,
        TREND_ALIGNED_BOOST,
        TRENDING_MARKET_MULT,
    )

    if xp is None:
        xp = np

    asset_class = AssetClass.for_symbol(symbol)
    is_cfd = asset_class is AssetClass.CFD_INDEX
    is_fx = asset_class is AssetClass.FOREX

    # Helper: move NumPy array to xp device (no-op when xp is np)
    _a = xp.asarray

    bi = _a(bar_indices)  # transfer bar indices to xp device

    # --- Extract param values ---
    atr_adx_p = int(params.get("atr_adx_period", 14))
    adx_threshold = float(params.get("adx_trend_threshold", 30.0))
    roc_short_p = int(params.get("roc_short", 5))
    roc_medium_p = int(params.get("roc_medium", 10))
    roc_long_p = int(params.get("roc_long", 20))
    vol_sma_p = int(params.get("volume_sma_period", 21))
    obv_ema_p = int(params.get("obv_ema_period", 20))
    er_p = int(params.get("er_period", 10))
    kf = int(params.get("kama_fast", 2))
    ks = int(params.get("kama_slow", 30))
    slope_bars = int(params.get("kama_slope_bars", 5))

    # --- Gather full arrays, slice, transfer to xp device ---
    close_arr_np = ic.get_close(symbol)
    high_arr_np = ic.get_high(symbol)
    low_arr_np = ic.get_low(symbol)
    close_arr = _a(close_arr_np)
    high_arr = _a(high_arr_np)
    low_arr = _a(low_arr_np)
    close = close_arr[bi]

    ema_f = _a(ic.get_variable(symbol, "ema_fast", int(params["ema_fast"])))[bi]
    ema_s = _a(ic.get_variable(symbol, "ema_medium", int(params["ema_medium"])))[bi]
    ema_t_full = _a(ic.get_variable(symbol, "ema_trend", int(params["ema_trend"])))
    ema_t = ema_t_full[bi]
    rsi = _a(ic.get_variable(symbol, "rsi", int(params["rsi_period"])))[bi]

    _, _, macd_hist_np = ic.get_macd(
        symbol, int(params["macd_fast"]), int(params["macd_slow"]), int(params["macd_signal"])
    )
    macd_hist = _a(macd_hist_np)[bi]

    bb_mid_np, _, _, bb_width_np, bb_pos_np = ic.get_bollinger(
        symbol, int(params["bollinger_period"]), float(params["bollinger_std"])
    )
    bb_pos = _a(bb_pos_np)[bi]
    bb_mid = _a(bb_mid_np)[bi]
    bb_width_full = bb_width_np  # Keep as NumPy for CFD squeeze percentile

    atr_full = _a(ic.get_atr(symbol, atr_adx_p))
    atr = atr_full[bi]
    adx_np, plus_di_np, minus_di_np = ic.get_adx(symbol, atr_adx_p)
    adx = _a(adx_np)[bi]
    plus_di = _a(plus_di_np)[bi]
    minus_di = _a(minus_di_np)[bi]

    roc_s = _a(ic.get_roc(symbol, roc_short_p))[bi]
    roc_m = _a(ic.get_roc(symbol, roc_medium_p))[bi]
    roc_l = _a(ic.get_roc(symbol, roc_long_p))[bi]

    vol_ratio = _a(ic.get_volume_ratio(symbol, vol_sma_p))[bi]
    obv = _a(ic._obv[symbol])[bi]
    obv_ema = _a(ic.get_obv_ema(symbol, obv_ema_p))[bi]
    kama = _a(ic.get_kama(symbol, er_p, kf, ks))[bi]
    kama_slope_v = _a(ic.get_kama_slope(symbol, er_p, kf, ks, slope_bars))[bi]
    atr_pctl = _a(ic.get_atr_percentile(symbol, atr_adx_p))[bi]

    n = len(bi)

    # --- NaN guards (vectorized, xp-aware) ---
    def _vnan(arr: Any, default: Any) -> Any:
        mask = xp.isnan(arr)
        return xp.where(mask, default, arr)

    atr = _vnan(atr, xp.where(close > 0, close * 0.02, 1.0))
    adx = _vnan(adx, 20.0)
    plus_di = _vnan(plus_di, 0.0)
    minus_di = _vnan(minus_di, 0.0)
    kama = _vnan(kama, ema_t)
    kama_slope_v = _vnan(kama_slope_v, 0.0)
    rsi = _vnan(rsi, 50.0)
    macd_hist = _vnan(macd_hist, 0.0)
    roc_s = _vnan(roc_s, 0.0)
    roc_m = _vnan(roc_m, 0.0)
    roc_l = _vnan(roc_l, 0.0)
    vol_ratio = _vnan(vol_ratio, 1.0)
    bb_pos = _vnan(bb_pos, 0.0)
    bb_mid = _vnan(bb_mid, close)
    obv_ema = _vnan(obv_ema, obv)

    # ================================================================
    # 1. SCORE_TREND (vectorized)
    # ================================================================
    trend_score = xp.zeros(n)

    # EMA alignment
    full_bull = (close > ema_f) & (ema_f > ema_s) & (ema_s > ema_t)
    full_bear = (close < ema_f) & (ema_f < ema_s) & (ema_s < ema_t)
    above_trend = (~full_bull) & (close > ema_t)
    below_trend = (~full_bear) & (close < ema_t)
    trend_score = xp.where(full_bull, 30.0, trend_score)
    trend_score = xp.where(full_bear, -30.0, trend_score)
    trend_score = xp.where(above_trend, 12.0, trend_score)
    trend_score = xp.where(below_trend, -12.0, trend_score)

    # KAMA position + slope
    kama_safe = xp.where((kama > 0) & (~xp.isnan(kama)), kama, xp.nan)
    kama_pos = xp.where(xp.isnan(kama_safe), 0.0, (close - kama) / kama_safe * 100)
    trend_score += xp.clip(kama_pos * 5, -15, 15)
    trend_score += xp.clip(kama_slope_v * 5, -10, 10)

    # ADX
    di_diff = plus_di - minus_di
    adx_strong = adx > 25
    adx_moderate = (~adx_strong) & (adx > 15)
    trend_score = xp.where(
        adx_strong,
        trend_score + 25 * xp.sign(di_diff) * xp.minimum(adx / 50, 1),
        trend_score,
    )
    trend_score = xp.where(adx_moderate, trend_score + 8 * xp.sign(di_diff), trend_score)

    # EMA distance
    ema_t_safe = xp.where(xp.abs(ema_t) >= 1e-9, ema_t, xp.nan)
    ema_dist = xp.where(xp.isnan(ema_t_safe), 0.0, (close - ema_t) / ema_t_safe * 100)
    trend_score += xp.clip(ema_dist * 8, -20, 20)
    trend_score = xp.clip(trend_score, -100, 100)

    # ================================================================
    # 2. SCORE_MOMENTUM (vectorized)
    # ================================================================
    mom_score = xp.zeros(n)

    # RSI
    rsi_high = rsi > 70
    rsi_low = rsi < 30
    rsi_mid = (~rsi_high) & (~rsi_low)
    rsi_s = xp.where(rsi_high, xp.maximum(35 * (1 - (rsi - 70) / 30), 0), 0.0)
    rsi_s = xp.where(rsi_low, xp.minimum(-35 * (1 - (30 - rsi) / 30), 0), rsi_s)
    rsi_s = xp.where(rsi_mid, (rsi - 50) * 35 / 20, rsi_s)
    mom_score += rsi_s

    # MACD histogram
    atr_safe = xp.where(atr > 0, atr, 1.0)
    mom_score += xp.clip(macd_hist / atr_safe * 100, -35, 35)

    # ROC (3-way average)
    avg_roc = (roc_s + roc_m + roc_l) / 3
    mom_score += xp.clip(avg_roc * 10, -30, 30)
    mom_score = xp.clip(mom_score, -100, 100)

    # ================================================================
    # 3. SCORE_VOLATILITY (vectorized)
    # ================================================================
    if is_cfd:
        # CFD: BB position (±50) only — no ATR percentile modifier, no VIX in optimizer
        vol_score = xp.where(
            bb_pos > 0.5,
            15.0 + (bb_pos - 0.5) * 70.0,
            xp.where(bb_pos < -0.5, -15.0 + (bb_pos + 0.5) * 70.0, bb_pos * 30.0),
        )
        vol_score = xp.clip(vol_score, -50, 50)
    else:
        vol_score = xp.where(
            bb_pos > 0.5,
            30 + (bb_pos - 0.5) * 80,
            xp.where(bb_pos < -0.5, -30 + (bb_pos + 0.5) * 80, bb_pos * 60),
        )
        vol_score = xp.where(atr_pctl > 75, vol_score * 1.2, vol_score)
        vol_score = xp.where(atr_pctl < 25, vol_score * 0.8, vol_score)
    vol_score = xp.clip(vol_score, -100, 100)

    # ================================================================
    # 4. SCORE_VOLUME (vectorized)
    # ================================================================
    if is_cfd:
        # CFD: volume is synthetic/zero — always 0
        volume_score = xp.zeros(n)
    else:
        # Price change from 5 bars ago
        prev5_idx = xp.maximum(bi - 5, 0)
        prev_close = close_arr[prev5_idx]
        pc_safe = xp.where(xp.abs(prev_close) > 1e-9, prev_close, xp.nan)
        price_change = xp.where(
            (bi >= 5) & (~xp.isnan(pc_safe)),
            (close - prev_close) / pc_safe * 100,
            0.0,
        )

        obv_trend = obv - obv_ema

        # Volume score base
        vol_high = vol_ratio > 1.2
        volume_score = xp.where(
            price_change > 0,
            xp.where(vol_high, 50 + xp.minimum(vol_ratio - 1, 1) * 50, 25.0),
            xp.where(
                price_change < 0,
                xp.where(vol_high, -50 - xp.minimum(vol_ratio - 1, 1) * 50, -25.0),
                0.0,
            ),
        )

        # OBV confirmation
        obv_confirms = xp.sign(obv_trend) == xp.sign(price_change)
        volume_score = xp.where(obv_confirms, volume_score * 1.2, volume_score * 0.8)
        volume_score = xp.clip(volume_score, -100, 100)

    # ================================================================
    # 5. SCORE_MEAN_REVERSION (vectorized)
    # ================================================================
    # IBS (shared by both paths)
    high_bar = high_arr[bi]
    low_bar = low_arr[bi]
    hl_range = high_bar - low_bar
    hl_safe = xp.where(hl_range > 0, hl_range, 1.0)  # avoid div-by-zero
    ibs = xp.where(hl_range > 0, (close - low_bar) / hl_safe, 0.5)

    if is_cfd:
        # CFD: lower thresholds (0.7), amplified RSI (1.4x), stronger IBS (±15), BB squeeze
        rev_score = xp.where(
            bb_pos > 0.7,
            -40.0 - (bb_pos - 0.7) * 200.0,
            xp.where(bb_pos < -0.7, 40.0 + (-0.7 - bb_pos) * 200.0, -bb_pos * 40.0),
        )
        rsi_bb_confirm = ((rsi > 70) & (bb_pos > 0.3)) | ((rsi < 30) & (bb_pos < -0.3))
        rev_score = xp.where(rsi_bb_confirm, rev_score * 1.4, rev_score)

        rev_score = xp.where((ibs < 0.2) & (bb_pos < -0.3), rev_score + 15.0, rev_score)
        rev_score = xp.where((ibs > 0.8) & (bb_pos > 0.3), rev_score - 15.0, rev_score)

        # BB squeeze: narrow bands amplify reversion signal (computed on CPU/NumPy)
        bi_cpu = bar_indices
        squeeze_mod = np.zeros(n)
        for idx_i in range(n):
            bar = int(bi_cpu[idx_i])
            if bar >= 20:
                bb_w_hist = bb_width_full[max(bar - 100, 0) : bar + 1]
                bb_w_valid = bb_w_hist[~np.isnan(bb_w_hist)]
                if len(bb_w_valid) >= 20:
                    bw = float(bb_width_full[bar])
                    if bw > 0:
                        pctl = float(np.sum(bb_w_valid < bw) / len(bb_w_valid) * 100)
                        if pctl < 20:
                            squeeze_mod[idx_i] = 15.0
        squeeze_xp = _a(squeeze_mod)
        # Apply squeeze in direction of existing signal (only when |score| > 5)
        rev_score = xp.where(
            (xp.abs(rev_score) > 5) & (squeeze_xp > 0),
            rev_score + squeeze_xp * xp.sign(rev_score),
            rev_score,
        )
    else:
        rev_score = xp.where(
            bb_pos > 0.9,
            -50 - (bb_pos - 0.9) * 500,
            xp.where(bb_pos < -0.9, 50 + (-0.9 - bb_pos) * 500, -bb_pos * 30),
        )
        rsi_bb_confirm = ((rsi > 70) & (bb_pos > 0.5)) | ((rsi < 30) & (bb_pos < -0.5))
        rev_score = xp.where(rsi_bb_confirm, rev_score * 1.3, rev_score)

        rev_score = xp.where((ibs < 0.2) & (bb_pos < -0.3), rev_score + 10.0, rev_score)
        rev_score = xp.where((ibs > 0.8) & (bb_pos > 0.3), rev_score - 10.0, rev_score)

    rev_score = xp.clip(rev_score, -100, 100)

    # ================================================================
    # 6. WEIGHTED COMPOSITE + TREND FILTER (vectorized)
    # ================================================================
    if is_cfd:
        w = CFD_WEIGHTS
        composite = (
            trend_score * w["trend"]
            + mom_score * w["momentum"]
            + vol_score * w["volatility"]
            + volume_score * w["volume"]
            + rev_score * w["reversion"]
        )
    elif is_fx:
        w = FOREX_WEIGHTS
        composite = (
            trend_score * w["trend"]
            + mom_score * w["momentum"]
            + vol_score * w["volatility"]
            + volume_score * w["volume"]
            + rev_score * w["reversion"]
        )
    else:
        # Per-bar weight selection based on adx vs threshold
        trending_mask = adx > adx_threshold
        wt = DEFAULT_WEIGHTS_TRENDING
        wr = DEFAULT_WEIGHTS_RANGING

        composite_trending = (
            trend_score * wt["trend"]
            + mom_score * wt["momentum"]
            + vol_score * wt["volatility"]
            + volume_score * wt["volume"]
            + rev_score * wt["reversion"]
        )
        composite_ranging = (
            trend_score * wr["trend"]
            + mom_score * wr["momentum"]
            + vol_score * wr["volatility"]
            + volume_score * wr["volume"]
            + rev_score * wr["reversion"]
        )
        composite = xp.where(trending_mask, composite_trending, composite_ranging)

    # Trend filter
    if is_cfd:
        # CFD: no choppy/counter-trend penalties, only mild trend-aligned boost (1.05x)
        prev9_idx = xp.maximum(bi - 9, 0)
        ema_trend_prev = ema_t_full[prev9_idx]
        major_trend_up = ema_t > ema_trend_prev
        ema_t_abs = xp.where(xp.abs(ema_t) >= 1e-9, ema_t, xp.nan)
        major_trend_strength = xp.where(
            xp.isnan(ema_t_abs),
            0.0,
            xp.abs(ema_t - ema_trend_prev) / xp.abs(ema_t_abs) * 100,
        )
        trend_aligned = (major_trend_up & (composite > 0)) | (~major_trend_up & (composite < 0))
        boost_mask = (major_trend_strength > 0.3) & trend_aligned
        composite = xp.where(boost_mask, composite * 1.05, composite)
    elif not is_fx:
        # Standard: full trend filter for non-forex
        prev9_idx = xp.maximum(bi - 9, 0)
        ema_trend_prev = ema_t_full[prev9_idx]
        major_trend_up = ema_t > ema_trend_prev

        ema_t_abs = xp.where(xp.abs(ema_t) >= 1e-9, ema_t, xp.nan)
        major_trend_strength = xp.where(
            xp.isnan(ema_t_abs),
            0.0,
            xp.abs(ema_t - ema_trend_prev) / xp.abs(ema_t_abs) * 100,
        )

        # Trendiness (ADX + consistency) — rolling window on CPU
        close_cpu = close_arr_np
        bi_cpu = bar_indices
        up_moves_arr = np.zeros(n)
        window_sizes = np.zeros(n)
        for idx_i in range(n):
            bar = int(bi_cpu[idx_i])
            start_20 = max(bar - 19, 0)
            recent = close_cpu[start_20 : bar + 1]
            num_closes = len(recent)
            if num_closes >= 2:
                up_moves_arr[idx_i] = float(np.sum(np.diff(recent) > 0))
                window_sizes[idx_i] = num_closes - 1
            else:
                window_sizes[idx_i] = 0

        up_moves_xp = _a(up_moves_arr)
        window_sizes_xp = _a(window_sizes)

        has_window = window_sizes_xp > 0
        consistency = xp.where(
            has_window,
            xp.maximum(up_moves_xp, window_sizes_xp - up_moves_xp) / window_sizes_xp * 100,
            50.0,
        )
        trendiness = xp.clip(adx + consistency / 100 * 50, 0, 100)

        # Counter-trend penalty
        counter_trend = (major_trend_strength > 0.1) & (
            (major_trend_up & (composite < 0)) | (~major_trend_up & (composite > 0))
        )
        composite = xp.where(counter_trend, composite * COUNTER_TREND_PENALTY, composite)

        # Trend-aligned boost
        trend_aligned = (major_trend_up & (composite > 0)) | (~major_trend_up & (composite < 0))
        boost_mask = (major_trend_strength > 0.2) & trend_aligned
        composite = xp.where(boost_mask, composite * TREND_ALIGNED_BOOST, composite)

        # Chop multiplier
        composite = xp.where(trendiness < 30, composite * CHOPPY_MARKET_MULT, composite)
        composite = xp.where(
            (trendiness >= 30) & (trendiness < 40),
            composite * MODERATE_CHOP_MULT,
            composite,
        )
        composite = xp.where(trendiness > 60, composite * TRENDING_MARKET_MULT, composite)

    # Macro scorer
    macro = _macro_scorer.get_macro_score(symbol)
    result = xp.clip(composite + macro, -100, 100)

    # Transfer back to NumPy if on GPU
    if xp is not np:
        return xp.asnumpy(result)  # type: ignore[union-attr]
    return result


def evaluate_params_fast(
    params: dict,
    symbols: list[str],
    ic: IndicatorCache,
    bar_indices: dict[str, np.ndarray] | None = None,
) -> tuple[float, float, float]:
    """Fast evaluation using vectorized _score_all_bars.

    Drop-in replacement for evaluate_params_reference with identical output.

    Args:
        params: Indicator parameter dict.
        symbols: List of symbols to evaluate.
        ic: Pre-built IndicatorCache.
        bar_indices: Optional per-symbol bar indices to restrict evaluation.
            When provided, only these bar indices are scored per symbol.
            When None, uses the default range(MIN_BARS_FOR_SIGNAL, n, SIGNAL_EVERY_N).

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

        # Choose bar indices: restricted (CV) or full (default)
        if bar_indices is not None and symbol in bar_indices:
            bi = np.asarray(bar_indices[symbol], dtype=np.intp)
        else:
            bi = np.arange(MIN_BARS_FOR_SIGNAL, n, SIGNAL_EVERY_N, dtype=np.intp)

        if len(bi) < 10:
            continue

        # Vectorized scoring: one call per symbol instead of N per-bar calls
        try:
            all_scores = _score_all_bars(ic, symbol, params, bi, xp=_xp)
        except Exception:
            continue

        # Filter valid (non-NaN forward return) bars
        fwd_at_bi = fwd[bi]
        valid_mask = ~np.isnan(fwd_at_bi)
        scores_arr = all_scores[valid_mask]
        fwd_arr = fwd_at_bi[valid_mask]

        if len(scores_arr) < 10:
            continue

        if np.std(scores_arr) < 1e-10 or np.std(fwd_arr) < 1e-10:
            continue

        corr, _ = spearmanr(scores_arr, fwd_arr)
        # Thresholded hit rate: only count bars where |score| > SCORE_THRESHOLD
        mask = np.abs(scores_arr) > SCORE_THRESHOLD
        if np.sum(mask) >= 5:
            hit = float(np.mean(np.sign(scores_arr[mask]) == np.sign(fwd_arr[mask])))
        else:
            hit = 0.5  # Not enough strong signals

        correlations.append(corr)
        hit_rates.append(hit)

    if not correlations:
        return (1.0, 1.0, 1.0)

    return (
        -float(np.mean(correlations)),
        -float(np.mean(hit_rates)),
        float(np.std(correlations)),
    )


def evaluate_params_fast_averaged_oos(
    params: dict,
    symbols: list[str],
    ic: IndicatorCache,
    cv_paths: list[CVFoldIndices],
) -> tuple[float, float, float]:
    """Evaluate params averaged across all OOS folds (full CPCV mode).

    For each fold path, evaluates on the test indices only, then averages
    the OOS metrics. The noise objective becomes the std of per-path
    correlations (temporal stability across folds).

    Returns:
        (neg_mean_corr, neg_mean_hit_rate, noise) -- all to minimize.
    """
    path_corrs: list[float] = []
    path_hits: list[float] = []

    for fold in cv_paths:
        result = evaluate_params_fast(params, symbols, ic, fold.test_indices)
        if result == (1.0, 1.0, 1.0):
            continue
        neg_corr, neg_hit, _ = result
        path_corrs.append(-neg_corr)  # Convert back to positive correlation
        path_hits.append(-neg_hit)

    if not path_corrs:
        return (1.0, 1.0, 1.0)

    return (
        -float(np.mean(path_corrs)),
        -float(np.mean(path_hits)),
        float(np.std(path_corrs)),  # Temporal stability across folds
    )


# ---------------------------------------------------------------------------
# Multiprocessing worker + fast optimization
# ---------------------------------------------------------------------------

# --- Multiprocessing worker ---

_worker_ic: IndicatorCache | None = None
_worker_symbols: list[str] = []
_worker_bar_indices: dict[str, np.ndarray] | None = None
_worker_cv_paths: list[CVFoldIndices] | None = None


def _init_worker(
    ohlcv_cache: dict[str, pd.DataFrame],
    fwd_returns: dict[str, np.ndarray],
    symbols: list[str],
    bar_indices: dict[str, np.ndarray] | None = None,
    cv_paths: list[CVFoldIndices] | None = None,
) -> None:
    """Initialize per-worker IndicatorCache (called once per process)."""
    global _worker_ic, _worker_symbols, _worker_bar_indices, _worker_cv_paths
    _worker_ic = IndicatorCache(ohlcv_cache, fwd_returns)
    _worker_symbols = symbols
    _worker_bar_indices = bar_indices
    _worker_cv_paths = cv_paths


def _worker_evaluate(params_dict: dict) -> tuple[float, float, float]:
    """Evaluate one parameter set using worker's IndicatorCache."""
    assert _worker_ic is not None
    return evaluate_params_fast(params_dict, _worker_symbols, _worker_ic, _worker_bar_indices)


def _worker_evaluate_cv_full(params_dict: dict) -> tuple[float, float, float]:
    """Evaluate one parameter set using full CPCV (averaged OOS across folds)."""
    assert _worker_ic is not None
    assert _worker_cv_paths is not None
    return evaluate_params_fast_averaged_oos(
        params_dict, _worker_symbols, _worker_ic, _worker_cv_paths
    )


def _compute_constraint_violations(params: dict) -> list[float]:
    """Compute inequality constraint violations for pymoo (g <= 0 means satisfied)."""
    return [
        max(0.0, float(params.get("ema_fast", 0) - params.get("ema_medium", 100) + 1)),
        max(0.0, float(params.get("ema_medium", 0) - params.get("ema_trend", 200) + 1)),
        max(0.0, float(params.get("macd_fast", 0) - params.get("macd_slow", 100) + 1)),
        max(0.0, float(params.get("roc_short", 0) - params.get("roc_medium", 100) + 1)),
        max(0.0, float(params.get("roc_medium", 0) - params.get("roc_long", 100) + 1)),
        max(0.0, float(params.get("kama_fast", 0) - params.get("kama_slow", 100) + 1)),
    ]


def _get_ref_dirs(n_obj: int, target_pop: int) -> np.ndarray:
    """Compute Das-Dennis reference directions closest to target population size.

    NSGA-III requires reference directions on the objective simplex. The number of
    directions is determined by n_partitions via C(p + n_obj - 1, n_obj - 1).
    We find the largest p whose direction count does not exceed target_pop.
    """
    from math import comb

    from pymoo.util.ref_dirs import get_reference_directions

    best_p = 1
    for p in range(1, 50):
        n = comb(p + n_obj - 1, n_obj - 1)
        if n <= target_pop:
            best_p = p
        else:
            break
    return get_reference_directions("das-dennis", n_obj, n_partitions=best_p)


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
    cv_mode: str = "none",
    n_folds: int = CV_N_FOLDS,
) -> MarketResult:
    """Run NSGA-III with fast evaluation + optional multiprocessing.

    Args:
        cv_mode: Cross-validation mode.
            "none" — original behavior (all data, no CV).
            "holdout" — trains on folds [0..K-2], post-hoc OOS on fold K-1.
            "full" — objective = averaged OOS across all K folds.
        n_folds: Number of temporal folds for CV modes.
    """
    import multiprocessing as mp

    from pymoo.algorithms.moo.nsga3 import NSGA3
    from pymoo.core.mixed import (
        MixedVariableDuplicateElimination,
        MixedVariableMating,
        MixedVariableSampling,
    )
    from pymoo.core.problem import Problem
    from pymoo.core.variable import Integer, Real
    from pymoo.optimize import minimize

    start = time.time()

    # --- CV fold setup ---
    train_bar_indices: dict[str, np.ndarray] | None = None
    cv_folds: CVFoldIndices | None = None
    cv_all_paths: list[CVFoldIndices] | None = None

    if cv_mode == "holdout":
        cv_folds = create_cv_folds(ohlcv_cache, n_folds=n_folds, test_fold=n_folds - 1)
        train_bar_indices = cv_folds.train_indices
        if verbose:
            n_train_syms = len(cv_folds.train_indices)
            n_test_syms = len(cv_folds.test_indices)
            print(
                f"  CV holdout: {n_folds} folds, train={n_train_syms} syms, test={n_test_syms} syms"
            )
    elif cv_mode == "full":
        cv_all_paths = create_cv_folds_all_paths(ohlcv_cache, n_folds=n_folds)
        if verbose:
            print(f"  CV full CPCV: {n_folds} folds, {len(cv_all_paths)} paths")

    # Build local IndicatorCache (for single-process or as reference)
    ic_local = IndicatorCache(ohlcv_cache, fwd_returns)

    # Optionally set up multiprocessing pool (for all CV modes)
    pool = None
    if n_workers > 1:
        needed_ohlcv = {s: ohlcv_cache[s] for s in symbols if s in ohlcv_cache}
        needed_fwd = {s: fwd_returns[s] for s in symbols if s in fwd_returns}
        pool = mp.Pool(
            processes=n_workers,
            initializer=_init_worker,
            initargs=(needed_ohlcv, needed_fwd, symbols, train_bar_indices, cv_all_paths),
        )

    # Capture cv_all_paths for full mode closure
    _cv_all_paths = cv_all_paths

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
                n_ieq_constr=6,
                elementwise=True,  # pymoo calls _evaluate per individual
            )
            self.n_evals = 0

        def _evaluate(self, X: dict, out: dict, *args, **kwargs) -> None:
            params = _decode_pymoo_solution(X)
            self.n_evals += 1

            g_vals = _compute_constraint_violations(params)

            if not check_constraints(params):
                out["F"] = [1.0, 1.0, 1.0]
                out["G"] = g_vals
                return

            if pool is not None:
                # Dispatch to pool: use cv-full or standard worker
                if cv_mode == "full":
                    result = pool.apply(_worker_evaluate_cv_full, (params,))
                else:
                    result = pool.apply(_worker_evaluate, (params,))
            elif cv_mode == "full" and _cv_all_paths is not None:
                # Full CPCV: single-process fallback
                result = evaluate_params_fast_averaged_oos(params, symbols, ic_local, _cv_all_paths)
            else:
                result = evaluate_params_fast(params, symbols, ic_local, train_bar_indices)

            out["F"] = list(result)
            out["G"] = g_vals

    problem = BatchIndicatorProblem()

    ref_dirs = _get_ref_dirs(N_OBJECTIVES, pop_size)
    actual_pop = len(ref_dirs)
    algorithm = NSGA3(
        ref_dirs=ref_dirs,
        pop_size=actual_pop,
        sampling=MixedVariableSampling(),
        mating=MixedVariableMating(
            eliminate_duplicates=MixedVariableDuplicateElimination(),
        ),
        eliminate_duplicates=MixedVariableDuplicateElimination(),
    )

    mode_label = {"none": "FAST", "holdout": "CV-HOLDOUT", "full": "CV-FULL"}
    if verbose:
        print(f"\n{'=' * 60}")
        print(
            f"  {mode_label.get(cv_mode, cv_mode)} Optimizing: "
            f"{market} ({len(symbols)} symbols, {n_workers} workers)"
        )
        print(f"  Pop: {actual_pop} (ref_dirs for {N_OBJECTIVES} obj), Gen: {n_gen}")
        print(f"{'=' * 60}")

    callback = RestartOnStagnation()
    res = minimize(
        problem, algorithm, ("n_gen", n_gen), seed=seed, verbose=verbose, callback=callback
    )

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
            f_array = f_array.reshape(1, -1) if isinstance(f_array, np.ndarray) else [f_array]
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

    # --- Post-hoc IS/OOS metrics for CV modes ---
    is_metrics: dict[str, float] | None = None
    oos_metrics: dict[str, float] | None = None
    overfit_ratio: float | None = None

    if cv_mode == "holdout" and cv_folds is not None:
        # IS = evaluate on train indices, OOS = evaluate on test indices
        is_result = evaluate_params_fast(best_params, symbols, ic_local, cv_folds.train_indices)
        oos_result = evaluate_params_fast(best_params, symbols, ic_local, cv_folds.test_indices)
        is_metrics = {"corr": -is_result[0], "hit": -is_result[1], "noise": is_result[2]}
        oos_metrics = {"corr": -oos_result[0], "hit": -oos_result[1], "noise": oos_result[2]}
        if oos_metrics["corr"] > 1e-6:
            overfit_ratio = is_metrics["corr"] / oos_metrics["corr"]
        else:
            overfit_ratio = float("inf") if is_metrics["corr"] > 1e-6 else 1.0

    elif cv_mode == "full" and cv_all_paths is not None:
        # IS = evaluate on full data, OOS = averaged across folds (already the objective)
        is_result = evaluate_params_fast(best_params, symbols, ic_local)
        oos_result = evaluate_params_fast_averaged_oos(best_params, symbols, ic_local, cv_all_paths)
        is_metrics = {"corr": -is_result[0], "hit": -is_result[1], "noise": is_result[2]}
        oos_metrics = {"corr": -oos_result[0], "hit": -oos_result[1], "noise": oos_result[2]}
        if oos_metrics["corr"] > 1e-6:
            overfit_ratio = is_metrics["corr"] / oos_metrics["corr"]
        else:
            overfit_ratio = float("inf") if is_metrics["corr"] > 1e-6 else 1.0

    return MarketResult(
        market=market,
        pareto_solutions=pareto_solutions,
        best_params=best_params,
        best_objectives=best_obj,
        n_generations=n_gen,
        n_evaluations=problem.n_evals,
        elapsed_seconds=elapsed,
        n_restarts=callback.n_restarts,
        cv_mode=cv_mode if cv_mode != "none" else None,
        is_metrics=is_metrics,
        oos_metrics=oos_metrics,
        overfit_ratio=overfit_ratio,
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

        # Skip if constant (spearmanr would fail)
        if np.std(scores_arr) < 1e-10 or np.std(fwd_arr) < 1e-10:
            continue

        corr, _ = spearmanr(scores_arr, fwd_arr)
        # Thresholded hit rate: only count bars where |score| > SCORE_THRESHOLD
        mask = np.abs(scores_arr) > SCORE_THRESHOLD
        if np.sum(mask) >= 5:
            hit = float(np.mean(np.sign(scores_arr[mask]) == np.sign(fwd_arr[mask])))
        else:
            hit = 0.5  # Not enough strong signals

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
# Phase 1: NSGA-III per market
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
    """Run NSGA-III optimization for one market."""
    from pymoo.algorithms.moo.nsga3 import NSGA3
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
                n_ieq_constr=6,
            )
            self.n_evals = 0

        def _evaluate(self, X: dict, out: dict, *args, **kwargs) -> None:  # type: ignore[override]
            params = _decode_pymoo_solution(X)
            self.n_evals += 1

            g_vals = _compute_constraint_violations(params)

            if not check_constraints(params):
                out["F"] = [1.0, 1.0, 1.0]
                out["G"] = g_vals
                return

            objectives = evaluate_params_reference(params, symbols, ohlcv_cache, fwd_returns)
            out["F"] = list(objectives)
            out["G"] = g_vals

    problem = IndicatorProblem()

    # NSGA-III with Das-Dennis reference directions (int + float mixed vars)
    ref_dirs = _get_ref_dirs(N_OBJECTIVES, pop_size)
    actual_pop = len(ref_dirs)
    algorithm = NSGA3(
        ref_dirs=ref_dirs,
        pop_size=actual_pop,
        sampling=MixedVariableSampling(),
        mating=MixedVariableMating(
            eliminate_duplicates=MixedVariableDuplicateElimination(),
        ),
        eliminate_duplicates=MixedVariableDuplicateElimination(),
    )

    if verbose:
        print(f"\n{'=' * 60}")
        print(f"  Optimizing market: {market} ({len(symbols)} symbols)")
        print(f"  Pop: {actual_pop} (ref_dirs for {N_OBJECTIVES} obj), Gen: {n_gen}")
        print(f"{'=' * 60}")

    callback = RestartOnStagnation()
    res = minimize(
        problem,
        algorithm,
        ("n_gen", n_gen),
        seed=seed,
        verbose=verbose,
        callback=callback,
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
            f_array = f_array.reshape(1, -1) if isinstance(f_array, np.ndarray) else [f_array]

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
        n_restarts=callback.n_restarts,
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
        cache_mtime = datetime.fromtimestamp(OHLCV_CACHE_PATH.stat().st_mtime, tz=UTC)
        cache_age = datetime.now(tz=UTC) - cache_mtime
        hours_ago = cache_age.total_seconds() / 3600
        print(f"  Loading OHLCV cache from {OHLCV_CACHE_PATH.name} ({hours_ago:.1f}h old)")
        try:
            with open(OHLCV_CACHE_PATH, "rb") as f:
                cache: dict[str, pd.DataFrame] = pickle.load(f)
            print(f"  Loaded {len(cache)} symbols from cache")
            return cache
        except (pickle.UnpicklingError, EOFError, Exception) as e:
            logger.error("Cache file corrupt: %s: %s", OHLCV_CACHE_PATH, e)
            OHLCV_CACHE_PATH.unlink(missing_ok=True)
    if skip_download:
        print(f"  Cache not found at {OHLCV_CACHE_PATH}, falling back to download")

    # --- Fresh download (batch: single yf.download call for all symbols) ---
    from src.market_data.hybrid_fetcher import HybridFetcher

    cache = {}
    fetcher = HybridFetcher()

    batch_results = fetcher.fetch_batch(symbols, period="6mo", interval="1h")
    for sym, df in batch_results.items():
        if df is not None and len(df) >= MIN_BARS_FOR_SIGNAL:
            # Normalize columns to lowercase
            df.columns = [c.lower() for c in df.columns]
            cache[sym] = df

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
    date_str = datetime.now(tz=UTC).strftime("%Y-%m-%d")
    path = RESULTS_DIR / f"results_{date_str}.json"

    data: dict = {
        "timestamp": report.timestamp,
        "total_elapsed_seconds": report.total_elapsed,
        "markets": {},
    }
    for market, result in report.markets.items():
        market_data: dict = {
            "best_params": result.best_params,
            "best_objectives": list(result.best_objectives),
            "n_pareto_solutions": len(result.pareto_solutions),
            "n_evaluations": result.n_evaluations,
            "n_restarts": result.n_restarts,
            "elapsed_seconds": result.elapsed_seconds,
            "pareto_front": [
                {"params": s["params"], "objectives": list(s["objectives"])}
                for s in result.pareto_solutions[:10]  # Top 10 only
            ],
        }
        # CV fields (only present when cv_mode is set)
        if result.cv_mode is not None:
            market_data["cv_mode"] = result.cv_mode
        if result.is_metrics is not None:
            market_data["is_metrics"] = result.is_metrics
        if result.oos_metrics is not None:
            market_data["oos_metrics"] = result.oos_metrics
        if result.overfit_ratio is not None:
            market_data["overfit_ratio"] = result.overfit_ratio
        data["markets"][market] = market_data

    with open(path, "w") as f:
        json.dump(data, f, indent=2)

    old_results = sorted(RESULTS_DIR.glob("results_*.json"))
    for old in old_results[:-RESULTS_RETENTION_COUNT]:
        try:
            old.unlink()
        except OSError:
            pass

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

        cv_label = f" [{result.cv_mode}]" if result.cv_mode else ""
        print(f"\n  {market:12s} | corr={corr:+.4f}  hit={hit:.1%}  noise={noise:.4f}{cv_label}")
        print(
            f"  {'':12s} | evals={result.n_evaluations}  "
            f"pareto={len(result.pareto_solutions)}  "
            f"restarts={result.n_restarts}  "
            f"time={result.elapsed_seconds:.0f}s"
        )

        # IS vs OOS metrics (when CV is enabled)
        if result.is_metrics and result.oos_metrics:
            is_m = result.is_metrics
            oos_m = result.oos_metrics
            overfit_flag = ""
            if result.overfit_ratio is not None and result.overfit_ratio > CV_OVERFIT_THRESHOLD:
                overfit_flag = " *** OVERFIT"
            print(f"  {'':12s} | IS:  corr={is_m['corr']:+.4f}  hit={is_m['hit']:.1%}")
            print(f"  {'':12s} | OOS: corr={oos_m['corr']:+.4f}  hit={oos_m['hit']:.1%}")
            ratio_str = (
                f"{result.overfit_ratio:.2f}" if result.overfit_ratio != float("inf") else "inf"
            )
            print(f"  {'':12s} | IS/OOS ratio: {ratio_str}{overfit_flag}")

        # Show params that differ from defaults
        defaults = {p.name: p.default for p in INDICATOR_PARAMS}
        changes = {
            k: v for k, v in result.best_params.items() if k in defaults and v != defaults[k]
        }
        if changes:
            changes_str = ", ".join(f"{k}={v}" for k, v in changes.items())
            print(f"  {'':12s} | changes: {changes_str}")
        else:
            print(f"  {'':12s} | no changes from defaults")

    print(f"\n  Total time: {report.total_elapsed:.0f}s")
    print(f"{'=' * 70}\n")


# ---------------------------------------------------------------------------
# Parallel market worker (top-level for Windows ProcessPoolExecutor pickling)
# ---------------------------------------------------------------------------


def _run_one_market(
    market: str,
    symbols: list[str],
    ohlcv_cache: dict[str, pd.DataFrame],
    fwd_returns: dict[str, np.ndarray],
    kwargs: dict,
) -> MarketResult:
    """Run optimization for a single market. Top-level function for pickling."""
    # Re-initialize GPU in spawned process (Windows spawn doesn't inherit _xp)
    if kwargs.get("use_gpu", False):
        init_gpu()
    if kwargs.get("use_fast", True):
        return run_market_optimization_fast(
            market=market,
            symbols=symbols,
            ohlcv_cache=ohlcv_cache,
            fwd_returns=fwd_returns,
            pop_size=kwargs["pop_size"],
            n_gen=kwargs["n_gen"],
            seed=kwargs["seed"],
            n_workers=1,  # Each market gets its own process; no inner pool
            verbose=kwargs.get("verbose", True),
            cv_mode=kwargs.get("cv_mode", "none"),
            n_folds=kwargs.get("n_folds", CV_N_FOLDS),
        )
    return run_market_optimization(
        market=market,
        symbols=symbols,
        ohlcv_cache=ohlcv_cache,
        fwd_returns=fwd_returns,
        pop_size=kwargs["pop_size"],
        n_gen=kwargs["n_gen"],
        seed=kwargs["seed"],
        verbose=kwargs.get("verbose", True),
    )


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(description="NSGA-III Indicator Parameter Optimizer")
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
    parser.add_argument(
        "--cv",
        action="store_true",
        help="Enable holdout CV: train on folds [0..K-2], validate on fold K-1",
    )
    parser.add_argument(
        "--cv-full",
        action="store_true",
        help="Enable full CPCV: NSGA-III objective = averaged OOS across K folds (~5x slower)",
    )
    parser.add_argument(
        "--n-folds",
        type=int,
        default=CV_N_FOLDS,
        help=f"Number of temporal folds for CV (default: {CV_N_FOLDS})",
    )
    parser.add_argument(
        "--gpu",
        action="store_true",
        help="Enable GPU acceleration via CuPy (requires cupy installed)",
    )
    args = parser.parse_args()

    # Determine CV mode
    if args.cv_full:
        cv_mode = "full"
    elif args.cv:
        cv_mode = "holdout"
    else:
        cv_mode = "none"

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    # Initialize GPU if requested
    if args.gpu:
        if init_gpu():
            dev = _xp.cuda.Device(0)  # type: ignore[union-attr]
            print(
                f"GPU enabled: {_xp.__name__} (device {dev.id}, compute {dev.compute_capability})"
            )
        else:
            print("WARNING: --gpu requested but CuPy not available, falling back to NumPy")

    start_total = time.time()
    report = OptimizationReport(timestamp=datetime.now(tz=UTC).isoformat())

    # Load market groups from validated watchlist
    all_groups = load_market_groups()
    if not all_groups:
        print("ERROR: No market groups found. Run scripts/weekly_symbol_validator.py first.")
        return

    # Filter to requested market
    if args.market:
        if args.market not in all_groups:
            print(f"ERROR: Unknown market '{args.market}'. Available: {list(all_groups.keys())}")
            return
        groups = {args.market: all_groups[args.market]}
    else:
        groups = all_groups

    # Collect all unique symbols
    all_symbols: list[str] = []
    for syms in groups.values():
        all_symbols.extend(syms)
    all_symbols = sorted(set(all_symbols))

    print(f"Loading OHLCV for {len(all_symbols)} symbols across {len(groups)} markets...")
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
        cv_label = f" + CV={cv_mode}" if cv_mode != "none" else ""
        print(f"Using FAST evaluation with {n_workers} workers{cv_label}")
    else:
        print("Using REFERENCE (slow) evaluation")

    # Build valid market tasks
    market_tasks: list[tuple[str, list[str]]] = []
    for market, syms in groups.items():
        valid_symbols = [s for s in syms if s in ohlcv_cache and s in fwd_returns]
        if len(valid_symbols) < 2:
            print(f"Skipping {market}: only {len(valid_symbols)} valid symbols (need >= 2)")
        else:
            market_tasks.append((market, valid_symbols))

    # Common kwargs for _run_one_market (top-level, picklable)
    market_kwargs = {
        "pop_size": args.pop_size,
        "n_gen": args.n_gen,
        "seed": args.seed,
        "verbose": not args.quiet,
        "cv_mode": cv_mode,
        "n_folds": args.n_folds,
        "use_gpu": args.gpu,
        "use_fast": use_fast,
    }

    # Run markets in parallel (each market = 1 process, all cores utilized)
    from concurrent.futures import ProcessPoolExecutor, as_completed

    n_parallel = min(len(market_tasks), n_workers, os.cpu_count() or 1)

    if n_parallel > 1 and len(market_tasks) > 1:
        print(f"\nRunning {len(market_tasks)} markets in parallel ({n_parallel} processes)")
        with ProcessPoolExecutor(max_workers=n_parallel) as executor:
            futures = {}
            for market, syms in market_tasks:
                # Subset data per market (avoid sending 416-symbol cache to each process)
                m_ohlcv = {s: ohlcv_cache[s] for s in syms}
                m_fwd = {s: fwd_returns[s] for s in syms}
                fut = executor.submit(_run_one_market, market, syms, m_ohlcv, m_fwd, market_kwargs)
                futures[fut] = market
            for future in as_completed(futures):
                market = futures[future]
                try:
                    result = future.result()
                    report.markets[market] = result
                    # Incremental save
                    report.total_elapsed = time.time() - start_total
                    results_path = save_results(report)
                    print(f"  [Saved {market} results to: {results_path}]")
                except Exception as e:
                    print(f"  ERROR: {market} optimization failed: {e}")
    else:
        # Sequential fallback (single market or single worker)
        for market, symbols in market_tasks:
            m_ohlcv = {s: ohlcv_cache[s] for s in symbols}
            m_fwd = {s: fwd_returns[s] for s in symbols}
            result = _run_one_market(market, symbols, m_ohlcv, m_fwd, market_kwargs)
            report.markets[market] = result
            report.total_elapsed = time.time() - start_total
            results_path = save_results(report)
            print(f"  [Saved {market} results to: {results_path}]")

    report.total_elapsed = time.time() - start_total

    # Final save and print
    results_path = save_results(report)
    print_summary(report)
    print(f"Results saved to: {results_path}")


if __name__ == "__main__":
    main()
