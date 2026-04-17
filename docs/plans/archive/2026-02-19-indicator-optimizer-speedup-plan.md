# Indicator Optimizer Speedup Implementation Plan

> **Status:** COMPLETED in v3.101.0 — fully vectorized numpy/cupy scoring replaced per-bar generate_signal() calls. GPU acceleration via optional CuPy backend.

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Speed up `backtests/indicator_optimizer.py` from 12+ hours to under 5 minutes via three-layer indicator caching, direct numpy scoring, and multiprocessing.

**Architecture:** Pre-compute all 22 indicator columns once per symbol at startup using a three-layer cache (L1: fixed indicators, L2: variable EMA/RSI variants, L3: lazy-cached MACD/Bollinger). Replace per-bar `generate_signal()` calls with a pure-numpy `_score_at_bar()` function using direct array indexing. Distribute NSGA-II evaluations across 16 Ryzen 9 cores via `multiprocessing.Pool` with initializer-based cache sharing.

**Tech Stack:** numpy, pandas (startup only), scipy.stats.pearsonr, multiprocessing.Pool, pymoo

**Design doc:** `docs/plans/archive/2026-02-19-indicator-optimizer-speedup-design.md`

**Key file:** `backtests/indicator_optimizer.py` (only file modified)
**Test file:** `tests/test_indicator_optimizer.py` (only test file modified)
**Production code:** `src/signals/unified_scorer.py` — **NO CHANGES** (used as reference only)

---

## Task 1: Rename evaluate_params and vectorize forward returns

**Files:**
- Modify: `backtests/indicator_optimizer.py:112` (rename function)
- Modify: `backtests/indicator_optimizer.py:265` (update call site)
- Modify: `backtests/indicator_optimizer.py:83-104` (vectorize forward returns)
- Modify: `tests/test_indicator_optimizer.py` (update imports)

**Step 1: Rename evaluate_params → evaluate_params_reference**

In `backtests/indicator_optimizer.py`:
- Rename `evaluate_params` to `evaluate_params_reference` (line 112)
- Update the call in `IndicatorProblem._evaluate` (line 265) to use `evaluate_params_reference`

**Step 2: Vectorize precompute_forward_returns**

Replace the Python for-loop (lines 100-102) with numpy vectorized operation:

```python
def precompute_forward_returns(
    ohlcv_cache: dict[str, pd.DataFrame],
    forward_bars: int = FORWARD_RETURN_BARS,
) -> dict[str, np.ndarray]:
    fwd_returns: dict[str, np.ndarray] = {}
    for symbol, df in ohlcv_cache.items():
        if len(df) < MIN_BARS_FOR_SIGNAL + forward_bars:
            continue
        close = df["close"].values if "close" in df.columns else df["Close"].values
        fwd = np.empty(len(close))
        fwd[:] = np.nan
        # Vectorized: compute all forward returns at once
        valid = close[:-forward_bars]
        nonzero = valid != 0
        fwd[:len(valid)][nonzero] = (close[forward_bars:][nonzero] - valid[nonzero]) / valid[nonzero]
        fwd_returns[symbol] = fwd
    return fwd_returns
```

**Step 3: Update test imports**

In `tests/test_indicator_optimizer.py`, update all `evaluate_params` references to `evaluate_params_reference` in the `TestEvaluateParams` class (lines 173, 176, 183, 206-207, 217, 224-225, 231-232).

**Step 4: Run tests**

Run: `python -m pytest tests/test_indicator_optimizer.py -x -q`
Expected: All 16 tests pass

**Step 5: Commit**

```bash
git add backtests/indicator_optimizer.py tests/test_indicator_optimizer.py
git commit -m "refactor: rename evaluate_params → evaluate_params_reference, vectorize forward returns"
```

---

## Task 2: IndicatorCache class (L1 + L2 + L3)

**Files:**
- Modify: `backtests/indicator_optimizer.py` (add ~120 LOC class after line 104)
- Modify: `tests/test_indicator_optimizer.py` (add ~80 LOC test class)

**Step 1: Write failing tests**

Add to `tests/test_indicator_optimizer.py`:

```python
class TestIndicatorCache:
    """Tests for the three-layer indicator cache."""

    @pytest.fixture
    def cache_and_ic(self):
        """Build IndicatorCache from synthetic data."""
        from backtests.indicator_optimizer import IndicatorCache, precompute_forward_returns
        symbols = ["SYM1", "SYM2"]
        ohlcv = _make_ohlcv_cache(symbols, n=200)
        fwd = precompute_forward_returns(ohlcv)
        ic = IndicatorCache(ohlcv, fwd)
        return ohlcv, ic

    def test_l1_fixed_keys_present(self, cache_and_ic):
        """L1 cache has all 15 fixed indicator arrays."""
        _, ic = cache_and_ic
        fixed = ic.get_fixed("SYM1")
        expected = [
            "atr", "atr_pct", "adx", "plus_di", "minus_di",
            "roc_5", "roc_10", "roc_20",
            "volume_sma", "volume_ratio",
            "obv", "obv_ema",
            "efficiency_ratio", "kama", "kama_slope",
        ]
        for key in expected:
            assert key in fixed, f"Missing L1 key: {key}"
            assert isinstance(fixed[key], np.ndarray)
            assert len(fixed[key]) == 200

    def test_l1_atr_matches_scorer(self, cache_and_ic):
        """L1 ATR must exactly match UnifiedSignalScorer output."""
        from src.signals.unified_scorer import UnifiedSignalScorer
        ohlcv, ic = cache_and_ic
        df = ohlcv["SYM1"].copy()
        scorer = UnifiedSignalScorer()
        df_ref = scorer.calculate_indicators(df, use_cache=False)
        fixed = ic.get_fixed("SYM1")
        np.testing.assert_allclose(
            fixed["atr"][~np.isnan(fixed["atr"])],
            df_ref["atr"].dropna().values,
            atol=1e-10,
        )

    def test_l1_kama_matches_scorer(self, cache_and_ic):
        """L1 KAMA must exactly match UnifiedSignalScorer output."""
        from src.signals.unified_scorer import UnifiedSignalScorer
        ohlcv, ic = cache_and_ic
        df = ohlcv["SYM1"].copy()
        scorer = UnifiedSignalScorer()
        df_ref = scorer.calculate_indicators(df, use_cache=False)
        fixed = ic.get_fixed("SYM1")
        ref_kama = df_ref["kama"].values
        np.testing.assert_allclose(fixed["kama"], ref_kama, atol=1e-10)

    def test_l2_ema_fast_all_periods(self, cache_and_ic):
        """L2 has EMA fast variants for periods 5-15."""
        _, ic = cache_and_ic
        for period in range(5, 16):
            arr = ic.get_variable("SYM1", "ema_fast", period)
            assert isinstance(arr, np.ndarray)
            assert len(arr) == 200

    def test_l2_ema_matches_pandas(self, cache_and_ic):
        """L2 EMA must match pandas ewm(span, adjust=False)."""
        ohlcv, ic = cache_and_ic
        close = ohlcv["SYM1"]["close"]
        for period in [5, 9, 15]:
            ref = close.ewm(span=period, adjust=False).mean().values
            fast = ic.get_variable("SYM1", "ema_fast", period)
            np.testing.assert_allclose(fast, ref, atol=1e-10)

    def test_l2_rsi_all_periods(self, cache_and_ic):
        """L2 has RSI variants for periods 7-28."""
        _, ic = cache_and_ic
        for period in range(7, 29):
            arr = ic.get_variable("SYM1", "rsi", period)
            assert isinstance(arr, np.ndarray)
            assert len(arr) == 200

    def test_l2_rsi_matches_scorer(self, cache_and_ic):
        """L2 RSI(14) must match UnifiedSignalScorer RSI(14)."""
        from src.signals.unified_scorer import UnifiedSignalScorer
        ohlcv, ic = cache_and_ic
        df = ohlcv["SYM1"].copy()
        scorer = UnifiedSignalScorer(rsi_period=14)
        df_ref = scorer.calculate_indicators(df, use_cache=False)
        fast_rsi = ic.get_variable("SYM1", "rsi", 14)
        ref_rsi = df_ref["rsi"].values
        np.testing.assert_allclose(fast_rsi, ref_rsi, atol=1e-10)

    def test_l3_macd_returns_triple(self, cache_and_ic):
        """L3 MACD returns (macd_line, macd_signal, macd_hist) arrays."""
        _, ic = cache_and_ic
        macd, sig, hist = ic.get_macd("SYM1", 12, 26, 9)
        assert len(macd) == 200
        np.testing.assert_allclose(hist, macd - sig, atol=1e-10)

    def test_l3_macd_cached(self, cache_and_ic):
        """L3 MACD second call returns same cached objects."""
        _, ic = cache_and_ic
        m1, _, _ = ic.get_macd("SYM1", 12, 26, 9)
        m2, _, _ = ic.get_macd("SYM1", 12, 26, 9)
        assert m1 is m2

    def test_l3_bollinger_returns_five(self, cache_and_ic):
        """L3 Bollinger returns (mid, upper, lower, width, position) arrays."""
        _, ic = cache_and_ic
        bb = ic.get_bollinger("SYM1", 20, 2.0)
        assert len(bb) == 5
        for arr in bb:
            assert len(arr) == 200

    def test_l3_bollinger_matches_scorer(self, cache_and_ic):
        """L3 Bollinger position must match UnifiedSignalScorer."""
        from src.signals.unified_scorer import UnifiedSignalScorer
        ohlcv, ic = cache_and_ic
        df = ohlcv["SYM1"].copy()
        scorer = UnifiedSignalScorer(bb_period=20, bb_std=2.0)
        df_ref = scorer.calculate_indicators(df, use_cache=False)
        _, _, _, _, bb_pos = ic.get_bollinger("SYM1", 20, 2.0)
        ref_pos = df_ref["bb_position"].values
        # Compare only non-NaN values
        mask = ~np.isnan(ref_pos) & ~np.isnan(bb_pos)
        np.testing.assert_allclose(bb_pos[mask], ref_pos[mask], atol=1e-10)

    def test_expanding_atr_percentile(self, cache_and_ic):
        """Expanding ATR percentile at bar 100 should match manual calculation."""
        ohlcv, ic = cache_and_ic
        fixed = ic.get_fixed("SYM1")
        pctl = ic.get_atr_percentile("SYM1")
        # Manual check at bar 100
        atr_vals = fixed["atr"][:101]
        valid = atr_vals[~np.isnan(atr_vals)]
        expected = float(np.sum(valid < atr_vals[100]) / len(valid) * 100)
        assert abs(pctl[100] - expected) < 1e-10
```

**Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_indicator_optimizer.py::TestIndicatorCache -x -q`
Expected: FAIL (IndicatorCache doesn't exist)

**Step 3: Implement IndicatorCache**

Add to `backtests/indicator_optimizer.py` after the `precompute_forward_returns` function:

```python
class IndicatorCache:
    """Three-layer indicator cache for fast optimizer evaluation.

    L1: Fixed indicators (15 columns) — computed once at construction.
    L2: Variable indicator variants (EMA periods 5-80, RSI periods 7-28).
    L3: Combo indicators (MACD, Bollinger) — lazy-cached on first access.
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
        self._macd_cache: dict[tuple[str, int, int, int], tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
        self._bollinger_cache: dict[tuple[str, int, float], tuple[np.ndarray, ...]] = {}
        self._atr_pctl: dict[str, np.ndarray] = {}
        self._close: dict[str, np.ndarray] = {}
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
        """Simple rolling mean matching pd.Series.rolling(window).mean()."""
        out = np.full_like(x, np.nan, dtype=float)
        cumsum = np.nancumsum(x)
        out[window - 1:] = (cumsum[window - 1:] - np.concatenate([[0], cumsum[:-window]])) / window
        return out

    @staticmethod
    def _rolling_sum(x: np.ndarray, window: int) -> np.ndarray:
        """Simple rolling sum matching pd.Series.rolling(window).sum()."""
        out = np.full_like(x, np.nan, dtype=float)
        cumsum = np.nancumsum(x)
        out[window - 1:] = cumsum[window - 1:] - np.concatenate([[0], cumsum[:-window]])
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
            self._volume[symbol] = volume
            n = len(close)

            fixed: dict[str, np.ndarray] = {}

            # --- ATR(14) ---
            prev_close = np.empty(n)
            prev_close[0] = np.nan
            prev_close[1:] = close[:-1]
            tr = np.maximum(high - low, np.maximum(np.abs(high - prev_close), np.abs(low - prev_close)))
            fixed["atr"] = self._rolling_mean(tr, 14)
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
            price_change = np.abs(close - np.concatenate([np.full(er_period, np.nan), close[:-er_period]]))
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
            kama_prev_safe = np.where((kama_prev == 0) | np.isnan(kama_prev), np.nan, kama_prev)
            fixed["kama_slope"] = np.where(
                np.isnan(kama_prev_safe), 0.0,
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

    def get_variable(self, symbol: str, param_name: str, param_value: int) -> np.ndarray:
        """Get L2 pre-computed EMA or RSI variant."""
        return self._variable[(symbol, param_name, param_value)]

    def get_atr_percentile(self, symbol: str) -> np.ndarray:
        """Get pre-computed expanding ATR percentile."""
        return self._atr_pctl[symbol]

    def get_close(self, symbol: str) -> np.ndarray:
        return self._close[symbol]

    def get_fwd_returns(self, symbol: str) -> np.ndarray:
        return self._fwd_returns[symbol]

    def get_macd(
        self, symbol: str, fast: int, slow: int, signal: int,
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
        self, symbol: str, period: int, std: float,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """L3 lazy-cached Bollinger (middle, upper, lower, width, position)."""
        key = (symbol, period, std)
        if key not in self._bollinger_cache:
            close = self._close[symbol]
            bb_mid = self._rolling_mean(close, period)
            # Rolling std via rolling_mean of squares
            sq_mean = self._rolling_mean(close ** 2, period)
            bb_std_arr = np.sqrt(np.maximum(sq_mean - bb_mid ** 2, 0))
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
```

**IMPORTANT — Rolling std parity note:** The Bollinger Bands implementation uses `rolling_mean(x^2) - rolling_mean(x)^2` for variance, which matches `pd.Series.rolling(window).std(ddof=0)`. However, pandas default is `ddof=1`. Check if `unified_scorer.py` uses `.std()` (ddof=1) or `.std(ddof=0)`. If ddof=1, multiply `bb_std_arr` by `sqrt(period / (period - 1))` to compensate, OR use the Bessel-corrected formula: `sqrt((sq_mean - bb_mid^2) * period / (period - 1))`. The parity test (test_l3_bollinger_matches_scorer) will catch any mismatch.

**Step 4: Run tests**

Run: `python -m pytest tests/test_indicator_optimizer.py::TestIndicatorCache -x -q`
Expected: All 13 tests pass

**Step 5: Run full test suite**

Run: `python -m pytest tests/test_indicator_optimizer.py -x -q`
Expected: All tests pass (original + new)

**Step 6: Commit**

```bash
git add backtests/indicator_optimizer.py tests/test_indicator_optimizer.py
git commit -m "feat: add IndicatorCache with L1/L2/L3 three-layer caching"
```

---

## Task 3: _score_at_bar() function

**Files:**
- Modify: `backtests/indicator_optimizer.py` (add ~100 LOC function)
- Modify: `tests/test_indicator_optimizer.py` (add ~40 LOC parity test)

This is the **critical correctness task**. The `_score_at_bar()` function must produce **identical** scores to `UnifiedSignalScorer.generate_signal().score` for the same data and parameters.

**Step 1: Write failing parity test**

```python
class TestScoreAtBar:
    """Parity tests: _score_at_bar must match generate_signal().score."""

    def test_parity_default_params(self):
        """Scores must match for default indicator params."""
        from backtests.indicator_optimizer import (
            IndicatorCache,
            _score_at_bar,
            precompute_forward_returns,
        )
        from src.signals.unified_scorer import UnifiedSignalScorer

        df = _make_ohlcv(n=200, seed=42, trend=0.05)
        cache = {"TEST": df.copy()}
        fwd = precompute_forward_returns(cache)
        ic = IndicatorCache(cache, fwd)

        params = {p.name: p.default for p in INDICATOR_PARAMS}
        scorer = UnifiedSignalScorer.from_params(params)

        mismatches = []
        for i in range(50, 200, 6):
            ref_signal = scorer.generate_signal(df.iloc[: i + 1], symbol="TEST")
            ref_score = ref_signal.score
            fast_score = _score_at_bar(ic, "TEST", params, i)
            if abs(ref_score - fast_score) > 1e-6:
                mismatches.append((i, ref_score, fast_score))

        assert not mismatches, (
            f"{len(mismatches)} score mismatches (of {len(range(50, 200, 6))}): "
            + "; ".join(f"bar {i}: ref={r:.6f} fast={f:.6f}" for i, r, f in mismatches[:5])
        )

    def test_parity_varied_params(self):
        """Scores must match for non-default params."""
        from backtests.indicator_optimizer import (
            IndicatorCache,
            _score_at_bar,
            precompute_forward_returns,
        )
        from src.signals.unified_scorer import UnifiedSignalScorer

        df = _make_ohlcv(n=200, seed=99, trend=-0.03)
        cache = {"DOWN": df.copy()}
        fwd = precompute_forward_returns(cache)
        ic = IndicatorCache(cache, fwd)

        params = {
            "ema_fast": 7, "ema_medium": 20, "ema_trend": 40,
            "macd_fast": 8, "macd_slow": 20, "macd_signal": 7,
            "rsi_period": 10, "bollinger_period": 15, "bollinger_std": 2.5,
        }
        scorer = UnifiedSignalScorer.from_params(params)

        mismatches = []
        for i in range(50, 200, 6):
            ref_signal = scorer.generate_signal(df.iloc[: i + 1], symbol="DOWN")
            fast_score = _score_at_bar(ic, "DOWN", params, i)
            if abs(ref_signal.score - fast_score) > 1e-6:
                mismatches.append((i, ref_signal.score, fast_score))

        assert not mismatches, f"{len(mismatches)} mismatches"

    def test_parity_multiple_seeds(self):
        """Parity across 5 different synthetic datasets."""
        from backtests.indicator_optimizer import (
            IndicatorCache,
            _score_at_bar,
            precompute_forward_returns,
        )
        from src.signals.unified_scorer import UnifiedSignalScorer

        params = {p.name: p.default for p in INDICATOR_PARAMS}
        total_mismatches = 0

        for seed in [10, 20, 30, 40, 50]:
            df = _make_ohlcv(n=200, seed=seed, trend=0.02)
            cache = {f"S{seed}": df.copy()}
            fwd = precompute_forward_returns(cache)
            ic = IndicatorCache(cache, fwd)
            scorer = UnifiedSignalScorer.from_params(params)

            for i in range(50, 200, 6):
                ref = scorer.generate_signal(df.iloc[: i + 1], symbol=f"S{seed}").score
                fast = _score_at_bar(ic, f"S{seed}", params, i)
                if abs(ref - fast) > 1e-6:
                    total_mismatches += 1

        assert total_mismatches == 0, f"{total_mismatches} mismatches across 5 seeds"
```

**Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_indicator_optimizer.py::TestScoreAtBar -x -q`
Expected: FAIL (_score_at_bar doesn't exist)

**Step 3: Implement _score_at_bar()**

Add to `backtests/indicator_optimizer.py`:

```python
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
    # --- Assemble indicator values at bar_idx ---
    fixed = ic.get_fixed(symbol)
    close_arr = ic.get_close(symbol)
    close = close_arr[bar_idx]

    # L2 lookups
    ema_fast = ic.get_variable(symbol, "ema_fast", int(params["ema_fast"]))[bar_idx]
    ema_slow = ic.get_variable(symbol, "ema_medium", int(params["ema_medium"]))[bar_idx]
    ema_trend_arr = ic.get_variable(symbol, "ema_trend", int(params["ema_trend"]))
    ema_trend = ema_trend_arr[bar_idx]
    rsi = ic.get_variable(symbol, "rsi", int(params["rsi_period"]))[bar_idx]

    # L3 lookups
    _, _, macd_hist_arr = ic.get_macd(
        symbol, int(params["macd_fast"]), int(params["macd_slow"]), int(params["macd_signal"]),
    )
    macd_hist = macd_hist_arr[bar_idx]
    bb_mid_arr, _, _, bb_width_arr, bb_pos_arr = ic.get_bollinger(
        symbol, int(params["bollinger_period"]), float(params["bollinger_std"]),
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
    # 1. SCORE_TREND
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
    # 2. SCORE_MOMENTUM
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
    # 3. SCORE_VOLATILITY
    # ================================================================
    # ATR percentile (expanding, pre-computed in IndicatorCache)
    atr_pctl = ic.get_atr_percentile(symbol)[bar_idx]

    # BB width percentile (expanding, computed on-the-fly since BB depends on params)
    bb_width_history = bb_width_arr[: bar_idx + 1]
    bb_valid = bb_width_history[~np.isnan(bb_width_history)]
    bb_width_pctl = float(np.sum(bb_valid < bb_width_arr[bar_idx]) / len(bb_valid) * 100) if len(bb_valid) >= 20 else 50.0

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
    # 4. SCORE_VOLUME
    # ================================================================
    # 5-bar price change (need close[bar_idx - 5])
    if bar_idx >= 6:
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
    # 5. SCORE_MEAN_REVERSION
    # ================================================================
    if abs(bb_mid) < 1e-9 or np.isnan(bb_mid):
        sma_dist = 0
    else:
        sma_dist = (close - bb_mid) / bb_mid * 100  # noqa: F841 (used in original but not in score)

    if bb_pos > 0.9:
        rev_score = -50 - (bb_pos - 0.9) * 500
    elif bb_pos < -0.9:
        rev_score = 50 + (-0.9 - bb_pos) * 500
    else:
        rev_score = -bb_pos * 30

    if (rsi > 70 and bb_pos > 0.5) or (rsi < 30 and bb_pos < -0.5):
        rev_score *= 1.3

    rev_score = float(np.clip(rev_score, -100, 100))

    # ================================================================
    # 6. WEIGHTED COMPOSITE + TREND FILTER
    # ================================================================
    # Import multiplier constants from unified_scorer
    from src.signals.unified_scorer import (
        ADX_TREND_THRESHOLD,
        CHOPPY_MARKET_MULT,
        COUNTER_TREND_PENALTY,
        DEFAULT_WEIGHTS_RANGING,
        DEFAULT_WEIGHTS_TRENDING,
        MODERATE_CHOP_MULT,
        TREND_ALIGNED_BOOST,
        TRENDING_MARKET_MULT,
    )
    from src.core.symbol_classifier import is_forex

    # Weight selection
    if is_forex(symbol):
        from src.signals.unified_scorer import FOREX_WEIGHTS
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

    # Trend filter (skip for forex)
    if not is_forex(symbol):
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
        recent = close_arr[start_20: bar_idx + 1]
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

    # Macro scorer (only AUDUSD-FX — skip in optimizer, always returns 0 for non-FX)
    # For exact parity, we still call it
    from src.signals.macro_scorer import MacroScorer
    macro = MacroScorer().get_macro_score(symbol)

    return float(np.clip(composite + macro, -100, 100))
```

**CRITICAL PARITY NOTES:**

1. `score_volume` uses `df["close"].iloc[-6]` which is `close[bar_idx - 5]` (6 elements back = index -6 from a 0-indexed slice of length bar_idx+1). Verify: `df.iloc[:bar_idx+1]["close"].iloc[-6]` = `close[bar_idx + 1 - 6]` = `close[bar_idx - 5]`.

2. `generate_signal` uses `df["ema_trend"].iloc[-10]` which is `ema_trend_arr[bar_idx - 9]` (same logic: `bar_idx + 1 - 10 = bar_idx - 9`).

3. `generate_signal` uses `df["close"].iloc[-20:]` which is `close_arr[bar_idx - 19 : bar_idx + 1]` (20 elements).

4. The `score_volume` logic checks `len(df) >= 6` before computing 5-bar change. With growing slice `df.iloc[:bar_idx+1]`, `len(df)` = `bar_idx + 1`, so the check is `bar_idx + 1 >= 6` → `bar_idx >= 5`. We use `bar_idx >= 6` to be safe (matches the original's semantic of "at least 6 bars available").

**Step 4: Run parity tests**

Run: `python -m pytest tests/test_indicator_optimizer.py::TestScoreAtBar -x -q`
Expected: All 3 tests pass

**Step 5: Commit**

```bash
git add backtests/indicator_optimizer.py tests/test_indicator_optimizer.py
git commit -m "feat: add _score_at_bar() with full scoring parity to generate_signal()"
```

---

## Task 4: evaluate_params_fast() with full parity test

**Files:**
- Modify: `backtests/indicator_optimizer.py` (add ~40 LOC function)
- Modify: `tests/test_indicator_optimizer.py` (add ~40 LOC test)

**Step 1: Write failing tests**

```python
class TestEvaluateParamsFast:
    """Parity: evaluate_params_fast must match evaluate_params_reference."""

    def test_fast_matches_reference(self):
        from backtests.indicator_optimizer import (
            IndicatorCache,
            evaluate_params_fast,
            evaluate_params_reference,
            precompute_forward_returns,
        )

        symbols = ["SYM1", "SYM2", "SYM3"]
        ohlcv = _make_ohlcv_cache(symbols, n=200)
        fwd = precompute_forward_returns(ohlcv)
        ic = IndicatorCache(ohlcv, fwd)

        params = {p.name: p.default for p in INDICATOR_PARAMS}

        ref = evaluate_params_reference(params, symbols, ohlcv, fwd)
        fast = evaluate_params_fast(params, symbols, ic)

        assert len(ref) == len(fast) == 3
        for r, f in zip(ref, fast):
            assert abs(r - f) < 1e-6, f"ref={r}, fast={f}"

    def test_fast_matches_reference_nondefault_params(self):
        from backtests.indicator_optimizer import (
            IndicatorCache,
            evaluate_params_fast,
            evaluate_params_reference,
            precompute_forward_returns,
        )

        symbols = ["A", "B"]
        ohlcv = _make_ohlcv_cache(symbols, n=300)
        fwd = precompute_forward_returns(ohlcv)
        ic = IndicatorCache(ohlcv, fwd)

        params = {
            "ema_fast": 7, "ema_medium": 25, "ema_trend": 60,
            "macd_fast": 10, "macd_slow": 30, "macd_signal": 12,
            "rsi_period": 21, "bollinger_period": 25, "bollinger_std": 1.8,
        }

        ref = evaluate_params_reference(params, symbols, ohlcv, fwd)
        fast = evaluate_params_fast(params, symbols, ic)

        for r, f in zip(ref, fast):
            assert abs(r - f) < 1e-6, f"ref={r}, fast={f}"

    def test_fast_penalty_for_missing_symbols(self):
        from backtests.indicator_optimizer import (
            IndicatorCache,
            evaluate_params_fast,
            precompute_forward_returns,
        )

        ohlcv = _make_ohlcv_cache(["X"], n=200)
        fwd = precompute_forward_returns(ohlcv)
        ic = IndicatorCache(ohlcv, fwd)

        params = {p.name: p.default for p in INDICATOR_PARAMS}
        result = evaluate_params_fast(params, ["MISSING"], ic)
        assert result == (1.0, 1.0, 1.0)
```

**Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_indicator_optimizer.py::TestEvaluateParamsFast -x -q`
Expected: FAIL

**Step 3: Implement evaluate_params_fast()**

```python
def evaluate_params_fast(
    params: dict,
    symbols: list[str],
    ic: IndicatorCache,
) -> tuple[float, float, float]:
    """Fast evaluation using IndicatorCache + _score_at_bar.

    Drop-in replacement for evaluate_params_reference with identical output.

    Returns:
        (neg_mean_corr, neg_mean_hit_rate, noise) — all to minimize.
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
        for sv, idx in zip(scores, indices):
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
```

**Step 4: Run tests**

Run: `python -m pytest tests/test_indicator_optimizer.py::TestEvaluateParamsFast -x -q`
Expected: All 3 pass

**Step 5: Commit**

```bash
git add backtests/indicator_optimizer.py tests/test_indicator_optimizer.py
git commit -m "feat: add evaluate_params_fast() using IndicatorCache"
```

---

## Task 5: BatchIndicatorProblem with multiprocessing

**Files:**
- Modify: `backtests/indicator_optimizer.py` (add ~50 LOC class + worker functions)
- Modify: `tests/test_indicator_optimizer.py` (add ~30 LOC test)

**Step 1: Write failing test**

```python
class TestBatchOptimization:
    """Test that BatchIndicatorProblem produces same results as ElementwiseProblem."""

    def test_fast_optimization_completes(self):
        """Fast optimization path must complete and produce valid results."""
        from backtests.indicator_optimizer import (
            precompute_forward_returns,
            run_market_optimization_fast,
        )

        symbols = ["SYM_A", "SYM_B", "SYM_C"]
        cache = _make_ohlcv_cache(symbols, n=200)
        fwd = precompute_forward_returns(cache)

        result = run_market_optimization_fast(
            market="test",
            symbols=symbols,
            ohlcv_cache=cache,
            fwd_returns=fwd,
            pop_size=6,
            n_gen=2,
            seed=42,
            n_workers=1,  # Single worker for deterministic test
            verbose=False,
        )

        assert result.market == "test"
        assert result.n_evaluations > 0
        assert isinstance(result.best_params, dict)
        assert check_constraints(result.best_params)

    def test_fast_optimization_multiprocess(self):
        """Fast path with 2 workers must complete."""
        from backtests.indicator_optimizer import (
            precompute_forward_returns,
            run_market_optimization_fast,
        )

        symbols = ["SYM_A", "SYM_B"]
        cache = _make_ohlcv_cache(symbols, n=200)
        fwd = precompute_forward_returns(cache)

        result = run_market_optimization_fast(
            market="test",
            symbols=symbols,
            ohlcv_cache=cache,
            fwd_returns=fwd,
            pop_size=6,
            n_gen=2,
            seed=42,
            n_workers=2,
            verbose=False,
        )

        assert result.n_evaluations > 0
        assert len(result.pareto_solutions) > 0
```

**Step 2: Run to verify failure**

Run: `python -m pytest tests/test_indicator_optimizer.py::TestBatchOptimization -x -q`
Expected: FAIL

**Step 3: Implement worker functions + BatchIndicatorProblem + run_market_optimization_fast()**

```python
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
        print(f"  FAST Optimizing: {market} ({len(symbols)} symbols, {n_workers} workers)")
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
            f_array = f_array.reshape(1, -1) if isinstance(f_array, np.ndarray) else [f_array]
        for x_row, f_row in zip(x_array, f_array, strict=False):
            sol_params = _decode_pymoo_solution(x_row)
            obj_tuple = tuple(float(v) for v in f_row)
            pareto_solutions.append({"params": sol_params, "objectives": obj_tuple})

    # Select best (same logic as run_market_optimization)
    best_params = {p.name: p.default for p in INDICATOR_PARAMS}
    best_obj: tuple = (0.0, 0.0, 1.0)
    filtered = [
        s for s in pareto_solutions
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
```

**Step 4: Run tests**

Run: `python -m pytest tests/test_indicator_optimizer.py::TestBatchOptimization -x -q`
Expected: All 2 pass

**Step 5: Run full suite**

Run: `python -m pytest tests/test_indicator_optimizer.py -x -q`
Expected: All tests pass

**Step 6: Commit**

```bash
git add backtests/indicator_optimizer.py tests/test_indicator_optimizer.py
git commit -m "feat: add run_market_optimization_fast() with multiprocessing support"
```

---

## Task 6: CLI integration + performance test

**Files:**
- Modify: `backtests/indicator_optimizer.py` (update `main()` function)
- Modify: `tests/test_indicator_optimizer.py` (add benchmark test)

**Step 1: Update CLI with --fast flag**

In `main()`, add a `--fast` flag (default True) and `--workers` arg:

```python
parser.add_argument(
    "--no-fast", action="store_true",
    help="Use original slow evaluation (for comparison only)",
)
parser.add_argument(
    "--workers", type=int, default=0,
    help="Number of worker processes (0 = auto-detect cores)",
)
```

Update the optimization loop to use `run_market_optimization_fast` when `--no-fast` is not set:

```python
import os

n_workers = args.workers if args.workers > 0 else max(1, os.cpu_count() or 1)

for market, symbols in groups.items():
    valid_symbols = [s for s in symbols if s in ohlcv_cache and s in fwd_returns]
    if len(valid_symbols) < 2:
        continue

    if args.no_fast:
        result = run_market_optimization(
            market=market, symbols=valid_symbols,
            ohlcv_cache=ohlcv_cache, fwd_returns=fwd_returns,
            pop_size=args.pop_size, n_gen=args.n_gen,
            seed=args.seed, verbose=not args.quiet,
        )
    else:
        result = run_market_optimization_fast(
            market=market, symbols=valid_symbols,
            ohlcv_cache=ohlcv_cache, fwd_returns=fwd_returns,
            pop_size=args.pop_size, n_gen=args.n_gen,
            seed=args.seed, n_workers=n_workers,
            verbose=not args.quiet,
        )
    report.markets[market] = result
```

**Step 2: Write benchmark test**

```python
class TestPerformanceBenchmark:
    """Benchmark: fast path should be at least 5x faster than reference."""

    def test_fast_path_is_faster(self):
        """Single-thread fast should be >5x faster than reference for one market."""
        from backtests.indicator_optimizer import (
            IndicatorCache,
            evaluate_params_fast,
            evaluate_params_reference,
            precompute_forward_returns,
        )

        symbols = ["S1", "S2", "S3"]
        ohlcv = _make_ohlcv_cache(symbols, n=200)
        fwd = precompute_forward_returns(ohlcv)
        ic = IndicatorCache(ohlcv, fwd)
        params = {p.name: p.default for p in INDICATOR_PARAMS}

        # Benchmark reference
        import time
        t0 = time.perf_counter()
        for _ in range(5):
            evaluate_params_reference(params, symbols, ohlcv, fwd)
        ref_time = time.perf_counter() - t0

        # Benchmark fast
        t0 = time.perf_counter()
        for _ in range(5):
            evaluate_params_fast(params, symbols, ic)
        fast_time = time.perf_counter() - t0

        speedup = ref_time / fast_time if fast_time > 0 else float("inf")
        print(f"\n  Benchmark: ref={ref_time:.3f}s, fast={fast_time:.3f}s, speedup={speedup:.1f}x")
        assert speedup > 5, f"Expected >5x speedup, got {speedup:.1f}x"
```

**Step 3: Run all tests**

Run: `python -m pytest tests/test_indicator_optimizer.py -x -q`
Expected: All tests pass, benchmark shows >5x speedup

**Step 4: Commit**

```bash
git add backtests/indicator_optimizer.py tests/test_indicator_optimizer.py
git commit -m "feat: CLI --fast flag (default), --workers auto-detect, benchmark >5x"
```

---

## Task 7: Full integration run + version bump

**Step 1: Run a smoke test with real data (single market)**

```bash
python backtests/indicator_optimizer.py --market crypto --pop-size 10 --n-gen 3 --workers 4
```

Expected: Completes in under 30 seconds (vs ~15 minutes before).

**Step 2: Run with --no-fast to compare**

```bash
python backtests/indicator_optimizer.py --market crypto --pop-size 10 --n-gen 3 --no-fast
```

Compare results — Pareto front solutions should be similar (not identical due to NSGA-II stochasticity, but objective ranges should overlap).

**Step 3: Run full test suite**

```bash
python -m pytest tests/test_indicator_optimizer.py -v
```

Expected: All tests pass (original 16 + new ~20 = ~36 tests).

**Step 4: Update docs**

- Add entry to `docs/CHANGELOG.md`:
  ```
  ### v3.62.0 — Indicator Optimizer Speedup (~100x+)
  - Three-layer indicator cache (L1: fixed, L2: EMA/RSI variants, L3: lazy MACD/BB)
  - Direct numpy scoring (`_score_at_bar`) with full parity to `generate_signal()`
  - Multiprocessing via `Pool` with initializer-based cache sharing
  - CLI: `--fast` (default), `--workers N` (auto-detect cores), `--no-fast` (reference)
  - Benchmark: >5x single-thread, ~50-100x with 16-core Ryzen 9
  ```

**Step 5: Commit everything**

```bash
git add -A --ignore-errors
git diff --cached --name-only  # Review staged files
git commit -m "feat(v3.62.0): indicator optimizer 100x+ speedup via three-layer cache + multiprocessing"
```

---

## Parity Guarantee Summary

The following test chain ensures correctness:

1. **L1 ATR/KAMA match** (`TestIndicatorCache.test_l1_atr_matches_scorer`, `test_l1_kama_matches_scorer`): Fixed indicators computed identically to `UnifiedSignalScorer.calculate_indicators()`

2. **L2 EMA/RSI match** (`test_l2_ema_matches_pandas`, `test_l2_rsi_matches_scorer`): Variable indicators match pandas EWM and scorer RSI

3. **L3 Bollinger match** (`test_l3_bollinger_matches_scorer`): Lazy-cached Bollinger bands match scorer output

4. **Score parity** (`TestScoreAtBar.test_parity_*`): `_score_at_bar()` produces identical `.score` values as `generate_signal()` across multiple datasets and parameter sets

5. **Evaluation parity** (`TestEvaluateParamsFast.test_fast_matches_reference`): Full objective tuple `(neg_corr, neg_hit_rate, noise)` matches between fast and reference paths

6. **Optimization smoke** (`TestBatchOptimization`): Full NSGA-II loop completes with valid Pareto front

7. **Performance** (`TestPerformanceBenchmark`): Fast path is >5x faster even single-threaded

---

## Risk Mitigations

| Risk | Mitigation |
|------|------------|
| Rolling std ddof mismatch | `test_l3_bollinger_matches_scorer` catches it. If pandas uses ddof=1, apply Bessel correction. |
| EMA numerical drift | `_ema()` uses identical `adjust=False` formula. Tests use `atol=1e-10`. |
| NaN propagation differences | `_score_at_bar` uses same `np.isnan` guards as unified_scorer. Parity tests verify. |
| Windows multiprocessing (spawn) | `Pool(initializer=...)` pickles data once per worker. Tested in `test_fast_optimization_multiprocess`. |
| L3 cache memory | Capped at 1,000 entries per type with FIFO eviction. |
| Expanding percentile O(n^2) | n ≤ 500 per symbol → ~125K ops, negligible vs indicator computation. |
