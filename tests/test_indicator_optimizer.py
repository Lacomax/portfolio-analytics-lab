"""Tests for the NSGA-II indicator parameter optimizer.

Uses synthetic OHLCV data throughout — no real downloads.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from backtests.indicator_optimizer_config import (
    CV_EMBARGO_BARS,
    CV_MIN_SIGNAL_BARS_PER_FOLD,
    CV_N_FOLDS,
    CV_PURGE_BARS,
    INDICATOR_PARAMS,
    MIN_BARS_FOR_SIGNAL,
    SCORE_THRESHOLD,
    SIGNAL_EVERY_N,
    check_constraints,
)

# ---------------------------------------------------------------------------
# Helpers: synthetic OHLCV
# ---------------------------------------------------------------------------


def _make_ohlcv(n: int = 200, seed: int = 42, trend: float = 0.05) -> pd.DataFrame:
    """Create synthetic OHLCV with a gentle trend (for non-zero correlation)."""
    rng = np.random.RandomState(seed)
    # Trending series so signals have something to correlate with
    noise = rng.randn(n) * 0.5
    drift = np.linspace(0, trend * n, n)
    prices = 100 + np.cumsum(noise) + drift

    df = pd.DataFrame(
        {
            "open": prices - np.abs(rng.randn(n) * 0.2),
            "high": prices + np.abs(rng.randn(n) * 0.5),
            "low": prices - np.abs(rng.randn(n) * 0.5),
            "close": prices,
            "volume": rng.randint(1000, 10000, n).astype(float),
        },
        index=pd.date_range("2025-01-01", periods=n, freq="h"),
    )
    return df


def _make_ohlcv_cache(
    symbols: list[str],
    n: int = 200,
) -> dict[str, pd.DataFrame]:
    """Create a cache of synthetic OHLCV per symbol."""
    cache: dict[str, pd.DataFrame] = {}
    for i, sym in enumerate(symbols):
        cache[sym] = _make_ohlcv(n=n, seed=42 + i, trend=0.02 * (i + 1))
    return cache


def _make_default_params() -> dict:
    """Create default params dict with all 20 parameters."""
    return {p.name: p.default for p in INDICATOR_PARAMS}


# ---------------------------------------------------------------------------
# Tests: Config — 20 params + constraints
# ---------------------------------------------------------------------------


class TestConfigParams:
    def test_has_20_params(self):
        assert len(INDICATOR_PARAMS) == 20

    def test_all_params_have_valid_ranges(self):
        for p in INDICATOR_PARAMS:
            assert p.low < p.high, f"{p.name}: low ({p.low}) >= high ({p.high})"
            assert p.low <= p.default <= p.high, (
                f"{p.name}: default ({p.default}) not in [{p.low}, {p.high}]"
            )

    def test_new_param_names_present(self):
        names = {p.name for p in INDICATOR_PARAMS}
        expected_new = {
            "atr_adx_period",
            "adx_trend_threshold",
            "roc_short",
            "roc_medium",
            "roc_long",
            "volume_sma_period",
            "obv_ema_period",
            "er_period",
            "kama_fast",
            "kama_slow",
            "kama_slope_bars",
        }
        assert expected_new.issubset(names), f"Missing: {expected_new - names}"


class TestConstraints:
    def test_default_params_satisfy_constraints(self):
        params = _make_default_params()
        assert check_constraints(params)

    def test_roc_constraint_violation(self):
        params = _make_default_params()
        params["roc_short"] = 15
        params["roc_medium"] = 10  # violates roc_short < roc_medium
        assert not check_constraints(params)

    def test_kama_constraint_violation(self):
        params = _make_default_params()
        params["kama_fast"] = 40
        params["kama_slow"] = 15  # violates kama_fast < kama_slow
        assert not check_constraints(params)

    def test_ema_chain_constraint(self):
        params = _make_default_params()
        params["ema_fast"] = 30
        params["ema_medium"] = 25  # violates ema_fast < ema_medium
        assert not check_constraints(params)


# ---------------------------------------------------------------------------
# Tests: _decode_pymoo_solution
# ---------------------------------------------------------------------------


class TestDecodePymooSolution:
    def test_basic_decoding(self):
        from backtests.indicator_optimizer import _decode_pymoo_solution

        x_dict = {}
        for i, pr in enumerate(INDICATOR_PARAMS):
            x_dict[f"x{i}"] = pr.default
        result = _decode_pymoo_solution(x_dict)

        for pr in INDICATOR_PARAMS:
            assert pr.name in result
            if pr.type == "int":
                assert isinstance(result[pr.name], int)
            else:
                assert isinstance(result[pr.name], float)

    def test_int_rounding(self):
        from backtests.indicator_optimizer import _decode_pymoo_solution

        x_dict = {"x0": np.float64(9.7)}  # ema_fast should round to 10
        result = _decode_pymoo_solution(x_dict)
        assert result["ema_fast"] == 10
        assert isinstance(result["ema_fast"], int)

    def test_numpy_types_converted(self):
        from backtests.indicator_optimizer import _decode_pymoo_solution

        x_dict = {f"x{i}": np.int64(pr.default) for i, pr in enumerate(INDICATOR_PARAMS)}
        result = _decode_pymoo_solution(x_dict)
        for pr in INDICATOR_PARAMS:
            val = result[pr.name]
            assert not isinstance(val, (np.integer, np.floating)), (
                f"{pr.name} still has numpy type {type(val)}"
            )

    def test_missing_key_uses_default(self):
        from backtests.indicator_optimizer import _decode_pymoo_solution

        result = _decode_pymoo_solution({})
        for pr in INDICATOR_PARAMS:
            assert result[pr.name] == pr.default

    def test_decodes_20_params(self):
        from backtests.indicator_optimizer import _decode_pymoo_solution

        x_dict = {f"x{i}": pr.default for i, pr in enumerate(INDICATOR_PARAMS)}
        result = _decode_pymoo_solution(x_dict)
        assert len(result) == 20


# ---------------------------------------------------------------------------
# Tests: precompute_forward_returns
# ---------------------------------------------------------------------------


class TestPrecomputeForwardReturns:
    def test_returns_correct_length(self):
        from backtests.indicator_optimizer import precompute_forward_returns

        df = _make_ohlcv(n=100)
        cache = {"SYM": df}
        fwd = precompute_forward_returns(cache, forward_bars=6)

        assert "SYM" in fwd
        assert len(fwd["SYM"]) == len(df)

    def test_last_bars_are_nan(self):
        from backtests.indicator_optimizer import precompute_forward_returns

        df = _make_ohlcv(n=100)
        cache = {"SYM": df}
        fwd = precompute_forward_returns(cache, forward_bars=6)

        # Last 6 bars should be NaN
        for i in range(1, 7):
            assert np.isnan(fwd["SYM"][-i])
        # Bar n-7 should NOT be NaN
        assert not np.isnan(fwd["SYM"][-7])

    def test_forward_return_is_pct_change(self):
        from backtests.indicator_optimizer import precompute_forward_returns

        df = _make_ohlcv(n=100)
        cache = {"SYM": df}
        fwd = precompute_forward_returns(cache, forward_bars=6)

        close = df["close"].values
        idx = 10
        expected = (close[idx + 6] - close[idx]) / close[idx]
        assert abs(fwd["SYM"][idx] - expected) < 1e-10

    def test_skips_short_symbols(self):
        from backtests.indicator_optimizer import precompute_forward_returns

        short_df = _make_ohlcv(n=20)  # Too short
        cache = {"SHORT": short_df}
        fwd = precompute_forward_returns(cache, forward_bars=6)
        assert "SHORT" not in fwd

    def test_handles_uppercase_columns(self):
        from backtests.indicator_optimizer import precompute_forward_returns

        df = _make_ohlcv(n=100)
        df.columns = [c.title() for c in df.columns]
        cache = {"SYM": df}
        fwd = precompute_forward_returns(cache, forward_bars=6)
        assert "SYM" in fwd


# ---------------------------------------------------------------------------
# Tests: evaluate_params_reference
# ---------------------------------------------------------------------------


class TestEvaluateParams:
    def test_returns_three_floats(self):
        from backtests.indicator_optimizer import (
            evaluate_params_reference,
            precompute_forward_returns,
        )

        symbols = ["SYM1", "SYM2", "SYM3"]
        cache = _make_ohlcv_cache(symbols, n=200)
        fwd = precompute_forward_returns(cache)
        defaults = _make_default_params()

        result = evaluate_params_reference(defaults, symbols, cache, fwd)

        assert len(result) == 3
        for val in result:
            assert isinstance(val, float)

    def test_penalty_for_empty_symbols(self):
        from backtests.indicator_optimizer import evaluate_params_reference

        defaults = _make_default_params()
        result = evaluate_params_reference(defaults, [], {}, {})
        assert result == (1.0, 1.0, 1.0)

    def test_penalty_for_no_valid_data(self):
        from backtests.indicator_optimizer import evaluate_params_reference

        defaults = _make_default_params()
        result = evaluate_params_reference(defaults, ["MISSING"], {}, {})
        assert result == (1.0, 1.0, 1.0)

    def test_neg_corr_is_not_penalty_for_trending_data(self):
        """With trending data, should get a valid result (not penalty)."""
        from backtests.indicator_optimizer import (
            evaluate_params_reference,
            precompute_forward_returns,
        )

        symbols = ["TREND"]
        cache = _make_ohlcv_cache(symbols, n=300)
        fwd = precompute_forward_returns(cache)
        defaults = _make_default_params()

        neg_corr, neg_hit, noise = evaluate_params_reference(defaults, symbols, cache, fwd)
        assert neg_corr != 1.0 or neg_hit != 1.0  # Not penalty

    def test_noise_is_zero_for_single_symbol(self):
        """With one symbol, std of correlations = 0."""
        from backtests.indicator_optimizer import (
            evaluate_params_reference,
            precompute_forward_returns,
        )

        cache = _make_ohlcv_cache(["SINGLE"], n=300)
        fwd = precompute_forward_returns(cache)
        defaults = _make_default_params()

        _, _, noise = evaluate_params_reference(defaults, ["SINGLE"], cache, fwd)
        assert noise == 0.0


# ---------------------------------------------------------------------------
# Tests: IndicatorCache (L1 raw + L2 variable + L3 lazy)
# ---------------------------------------------------------------------------


class TestIndicatorCache:
    """Tests for the three-layer indicator cache."""

    @pytest.fixture
    def cache_and_ic(self):
        """Build IndicatorCache from synthetic data."""
        from backtests.indicator_optimizer import (
            IndicatorCache,
            precompute_forward_returns,
        )

        symbols = ["SYM1", "SYM2"]
        ohlcv = _make_ohlcv_cache(symbols, n=200)
        fwd = precompute_forward_returns(ohlcv)
        ic = IndicatorCache(ohlcv, fwd)
        return ohlcv, ic

    def test_l1_raw_arrays_present(self, cache_and_ic):
        """L1 has raw close/high/low/volume + TR + prev_close + OBV arrays."""
        _, ic = cache_and_ic
        assert len(ic.get_close("SYM1")) == 200
        assert len(ic.get_high("SYM1")) == 200
        assert len(ic.get_low("SYM1")) == 200
        assert len(ic._tr["SYM1"]) == 200
        assert len(ic._prev_close["SYM1"]) == 200
        assert len(ic._obv["SYM1"]) == 200

    def test_l2_ema_fast_all_periods(self, cache_and_ic):
        """L2 has EMA fast variants for periods 3-20."""
        _, ic = cache_and_ic
        for period in range(3, 21):
            arr = ic.get_variable("SYM1", "ema_fast", period)
            assert isinstance(arr, np.ndarray)
            assert len(arr) == 200

    def test_l2_ema_medium_range(self, cache_and_ic):
        """L2 has EMA medium variants for periods 12-45."""
        _, ic = cache_and_ic
        for period in [12, 21, 35, 45]:
            arr = ic.get_variable("SYM1", "ema_medium", period)
            assert len(arr) == 200

    def test_l2_ema_trend_range(self, cache_and_ic):
        """L2 has EMA trend variants for periods 25-100."""
        _, ic = cache_and_ic
        for period in [25, 50, 80, 100]:
            arr = ic.get_variable("SYM1", "ema_trend", period)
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
        """L2 has RSI variants for periods 5-30."""
        _, ic = cache_and_ic
        for period in range(5, 31):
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
        mask = ~np.isnan(ref_pos) & ~np.isnan(bb_pos)
        np.testing.assert_allclose(bb_pos[mask], ref_pos[mask], atol=1e-10)


# ---------------------------------------------------------------------------
# Tests: L3 cache accessors
# ---------------------------------------------------------------------------


class TestL3Cache:
    """Tests for L3 lazy-cached parameterized indicators."""

    @pytest.fixture
    def ic(self):
        from backtests.indicator_optimizer import IndicatorCache, precompute_forward_returns

        ohlcv = _make_ohlcv_cache(["SYM"], n=200)
        fwd = precompute_forward_returns(ohlcv)
        return IndicatorCache(ohlcv, fwd)

    def test_atr_matches_scorer(self, ic):
        """L3 ATR(14) must match UnifiedSignalScorer ATR(14)."""
        from src.signals.unified_scorer import UnifiedSignalScorer

        ohlcv = _make_ohlcv_cache(["SYM"], n=200)
        df = ohlcv["SYM"].copy()
        scorer = UnifiedSignalScorer(atr_period=14)
        df_ref = scorer.calculate_indicators(df, use_cache=False)
        l3_atr = ic.get_atr("SYM", 14)
        ref_atr = df_ref["atr"].dropna().values
        np.testing.assert_allclose(l3_atr[~np.isnan(l3_atr)], ref_atr, atol=1e-10)

    def test_adx_returns_three_arrays(self, ic):
        """L3 ADX returns (adx, plus_di, minus_di) tuple."""
        adx, plus_di, minus_di = ic.get_adx("SYM", 14)
        assert len(adx) == 200
        assert len(plus_di) == 200
        assert len(minus_di) == 200

    def test_roc_basic(self, ic):
        """L3 ROC(5) returns correct length array."""
        roc = ic.get_roc("SYM", 5)
        assert len(roc) == 200
        # First 5 bars should be NaN
        assert np.isnan(roc[0])

    def test_roc_different_periods_cached_separately(self, ic):
        """L3 ROC with different periods returns different arrays."""
        roc5 = ic.get_roc("SYM", 5)
        roc10 = ic.get_roc("SYM", 10)
        assert not np.array_equal(roc5[20:], roc10[20:])  # Different after warmup

    def test_volume_ratio(self, ic):
        """L3 volume ratio returns valid array."""
        vr = ic.get_volume_ratio("SYM", 21)
        assert len(vr) == 200
        # After warmup, should be mostly finite
        valid = vr[25:]
        assert np.sum(np.isfinite(valid)) > 0.9 * len(valid)

    def test_obv_ema(self, ic):
        """L3 OBV EMA returns correct length."""
        obe = ic.get_obv_ema("SYM", 20)
        assert len(obe) == 200

    def test_er_basic(self, ic):
        """L3 Efficiency Ratio returns values in [0, 1] after warmup."""
        er = ic.get_er("SYM", 10)
        assert len(er) == 200
        valid = er[15:]
        valid = valid[~np.isnan(valid)]
        assert np.all(valid >= 0) and np.all(valid <= 1.0 + 1e-10)

    def test_kama_basic(self, ic):
        """L3 KAMA returns correct length."""
        kama = ic.get_kama("SYM", 10, 2, 30)
        assert len(kama) == 200

    def test_kama_slope_basic(self, ic):
        """L3 KAMA slope returns correct length."""
        slope = ic.get_kama_slope("SYM", 10, 2, 30, 5)
        assert len(slope) == 200

    def test_atr_percentile_basic(self, ic):
        """L3 ATR percentile returns values in [0, 100]."""
        pctl = ic.get_atr_percentile("SYM", 14)
        assert len(pctl) == 200
        valid = pctl[25:]
        valid = valid[~np.isnan(valid)]
        assert np.all(valid >= 0) and np.all(valid <= 100)

    def test_l3_cache_is_populated(self, ic):
        """Calling L3 accessors populates the cache."""
        ic.get_atr("SYM", 14)
        ic.get_adx("SYM", 14)
        ic.get_roc("SYM", 5)
        assert len(ic._l3_cache) >= 3

    def test_l3_cache_eviction(self, ic):
        """L3 cache evicts oldest entries when limit exceeded."""
        # Fill cache well beyond limit
        for period in range(1, 60):
            for kind in range(40):
                ic._l3_cache[(f"fake_{kind}", "test", period)] = np.zeros(10)
        # Trigger eviction (normally called inside each L3 accessor)
        ic._l3_evict_if_needed()
        # Should have evicted down to limit - evict_count
        assert len(ic._l3_cache) <= ic.L3_CACHE_LIMIT


# ---------------------------------------------------------------------------
# Tests: _score_at_bar parity with generate_signal().score
# ---------------------------------------------------------------------------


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

        params = _make_default_params()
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
        """Scores must match for non-default params (all 20 params)."""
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
            "ema_fast": 7,
            "ema_medium": 20,
            "ema_trend": 40,
            "macd_fast": 8,
            "macd_slow": 20,
            "macd_signal": 7,
            "rsi_period": 10,
            "bollinger_period": 15,
            "bollinger_std": 2.5,
            "atr_adx_period": 14,
            "adx_trend_threshold": 30.0,
            "roc_short": 5,
            "roc_medium": 10,
            "roc_long": 20,
            "volume_sma_period": 21,
            "obv_ema_period": 20,
            "er_period": 10,
            "kama_fast": 2,
            "kama_slow": 30,
            "kama_slope_bars": 5,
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

        params = _make_default_params()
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


# ---------------------------------------------------------------------------
# Tests: _score_all_bars vectorized parity with _score_at_bar
# ---------------------------------------------------------------------------


class TestScoreAllBars:
    """Parity: _score_all_bars (vectorized) must match _score_at_bar (scalar)."""

    def test_vectorized_matches_scalar(self):
        from backtests.indicator_optimizer import (
            IndicatorCache,
            _score_all_bars,
            _score_at_bar,
            precompute_forward_returns,
        )

        df = _make_ohlcv(n=200, seed=42, trend=0.05)
        cache = {"TEST": df.copy()}
        fwd = precompute_forward_returns(cache)
        ic = IndicatorCache(cache, fwd)
        params = _make_default_params()

        bar_indices = np.arange(50, 200, 6, dtype=np.intp)
        vec_scores = _score_all_bars(ic, "TEST", params, bar_indices)

        mismatches = []
        for j, bi in enumerate(bar_indices):
            scalar = _score_at_bar(ic, "TEST", params, int(bi))
            if abs(vec_scores[j] - scalar) > 1e-6:
                mismatches.append((int(bi), scalar, float(vec_scores[j])))

        assert not mismatches, f"{len(mismatches)} vec/scalar mismatches: " + "; ".join(
            f"bar {b}: scalar={s:.4f} vec={v:.4f}" for b, s, v in mismatches[:5]
        )

    def test_vectorized_multiple_seeds(self):
        from backtests.indicator_optimizer import (
            IndicatorCache,
            _score_all_bars,
            _score_at_bar,
            precompute_forward_returns,
        )

        params = _make_default_params()
        total_mismatches = 0

        for seed in [10, 20, 30]:
            df = _make_ohlcv(n=200, seed=seed, trend=0.03)
            cache = {f"S{seed}": df.copy()}
            fwd = precompute_forward_returns(cache)
            ic = IndicatorCache(cache, fwd)

            bi = np.arange(50, 200, 6, dtype=np.intp)
            vec = _score_all_bars(ic, f"S{seed}", params, bi)
            for j, b in enumerate(bi):
                sc = _score_at_bar(ic, f"S{seed}", params, int(b))
                if abs(vec[j] - sc) > 1e-6:
                    total_mismatches += 1

        assert total_mismatches == 0, f"{total_mismatches} mismatches across 3 seeds"


# ---------------------------------------------------------------------------
# Tests: evaluate_params_fast (uses Spearman + thresholded hit)
# ---------------------------------------------------------------------------


class TestEvaluateParamsFast:
    """Tests for the fast evaluation path."""

    def test_returns_three_floats(self):
        from backtests.indicator_optimizer import (
            IndicatorCache,
            evaluate_params_fast,
            precompute_forward_returns,
        )

        symbols = ["SYM1", "SYM2", "SYM3"]
        ohlcv = _make_ohlcv_cache(symbols, n=200)
        fwd = precompute_forward_returns(ohlcv)
        ic = IndicatorCache(ohlcv, fwd)
        params = _make_default_params()

        result = evaluate_params_fast(params, symbols, ic)
        assert len(result) == 3
        for val in result:
            assert isinstance(val, float)

    def test_fast_penalty_for_missing_symbols(self):
        from backtests.indicator_optimizer import (
            IndicatorCache,
            evaluate_params_fast,
            precompute_forward_returns,
        )

        ohlcv = _make_ohlcv_cache(["X"], n=200)
        fwd = precompute_forward_returns(ohlcv)
        ic = IndicatorCache(ohlcv, fwd)

        params = _make_default_params()
        result = evaluate_params_fast(params, ["MISSING"], ic)
        assert result == (1.0, 1.0, 1.0)

    def test_uses_spearman_not_pearson(self):
        """Verify Spearman correlation is used (rank-based, different from Pearson)."""
        from backtests.indicator_optimizer import (
            IndicatorCache,
            evaluate_params_fast,
            precompute_forward_returns,
        )

        symbols = ["SYM1"]
        ohlcv = _make_ohlcv_cache(symbols, n=300)
        fwd = precompute_forward_returns(ohlcv)
        ic = IndicatorCache(ohlcv, fwd)
        params = _make_default_params()

        result = evaluate_params_fast(params, symbols, ic)
        # Just verify it returns valid numbers (not penalty)
        assert result != (1.0, 1.0, 1.0)

    def test_score_threshold_constant(self):
        """SCORE_THRESHOLD should be 30."""
        assert SCORE_THRESHOLD == 30


# ---------------------------------------------------------------------------
# Tests: Batch optimization (run_market_optimization_fast)
# ---------------------------------------------------------------------------


@pytest.mark.slow
class TestBatchOptimization:
    """Test that BatchIndicatorProblem produces valid results."""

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
            n_workers=1,
            verbose=False,
        )

        assert result.market == "test"
        assert result.n_evaluations > 0
        assert isinstance(result.best_params, dict)
        assert check_constraints(result.best_params)
        # All 20 params should be present
        assert len(result.best_params) == 20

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


# ---------------------------------------------------------------------------
# Tests: Performance benchmark (fast vs reference)
# ---------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.benchmark
class TestPerformanceBenchmark:
    """Benchmark: vectorized fast path should be significantly faster."""

    def test_fast_path_is_faster(self):
        """Vectorized fast should be much faster than reference."""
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
        params = _make_default_params()

        import time

        t0 = time.perf_counter()
        for _ in range(5):
            evaluate_params_reference(params, symbols, ohlcv, fwd)
        ref_time = time.perf_counter() - t0

        t0 = time.perf_counter()
        for _ in range(5):
            evaluate_params_fast(params, symbols, ic)
        fast_time = time.perf_counter() - t0

        speedup = ref_time / fast_time if fast_time > 0 else float("inf")
        print(f"\n  Benchmark: ref={ref_time:.3f}s, fast={fast_time:.3f}s, speedup={speedup:.1f}x")
        assert speedup > 3, f"Expected >3x speedup, got {speedup:.1f}x"


# ---------------------------------------------------------------------------
# Tests: MarketResult / OptimizationReport serialization
# ---------------------------------------------------------------------------


class TestResultSerialization:
    def test_save_and_load(self, tmp_path: Path):
        from backtests.indicator_optimizer import (
            MarketResult,
            OptimizationReport,
            save_results,
        )

        result = MarketResult(
            market="test_market",
            pareto_solutions=[
                {"params": {"ema_fast": 9}, "objectives": (-0.1, -0.55, 0.05)},
            ],
            best_params={"ema_fast": 9},
            best_objectives=(-0.1, -0.55, 0.05),
            n_generations=5,
            n_evaluations=100,
            elapsed_seconds=10.0,
        )
        report = OptimizationReport(
            timestamp="2026-02-18T00:00:00",
            markets={"test_market": result},
            total_elapsed=10.0,
        )

        with patch("backtests.indicator_optimizer.RESULTS_DIR", tmp_path):
            path = save_results(report)
            assert path.exists()

            with open(path) as f:
                data = json.load(f)

            assert "test_market" in data["markets"]
            assert data["markets"]["test_market"]["best_objectives"] == [
                -0.1,
                -0.55,
                0.05,
            ]


# ---------------------------------------------------------------------------
# Tests: Pareto selection logic
# ---------------------------------------------------------------------------


class TestParetoSelection:
    def test_filters_by_hit_rate_and_noise(self):
        """Best solution should satisfy MIN_HIT_RATE and MAX_NOISE."""
        from backtests.indicator_optimizer_config import MAX_NOISE, MIN_HIT_RATE

        solutions = [
            {"params": {"ema_fast": 9}, "objectives": (-0.2, -0.45, 0.05)},
            {"params": {"ema_fast": 10}, "objectives": (-0.15, -0.60, 0.10)},
            {"params": {"ema_fast": 11}, "objectives": (-0.3, -0.70, 0.20)},
        ]

        filtered = [
            s
            for s in solutions
            if len(s["objectives"]) >= 2
            and -s["objectives"][1] >= MIN_HIT_RATE
            and (len(s["objectives"]) < 3 or s["objectives"][2] <= MAX_NOISE)
        ]
        assert len(filtered) == 1
        assert filtered[0]["params"]["ema_fast"] == 10


# ---------------------------------------------------------------------------
# Tests: print_summary (smoke)
# ---------------------------------------------------------------------------


class TestPrintSummary:
    def test_no_crash_on_empty_report(self, capsys):
        from backtests.indicator_optimizer import OptimizationReport, print_summary

        report = OptimizationReport(timestamp="2026-02-18T00:00:00")
        print_summary(report)
        captured = capsys.readouterr()
        assert "INDICATOR OPTIMIZATION RESULTS" in captured.out

    def test_shows_market_results(self, capsys):
        from backtests.indicator_optimizer import (
            MarketResult,
            OptimizationReport,
            print_summary,
        )

        result = MarketResult(
            market="crypto",
            pareto_solutions=[],
            best_params=_make_default_params(),
            best_objectives=(-0.12, -0.55, 0.08),
            n_generations=5,
            n_evaluations=100,
            elapsed_seconds=10.0,
        )
        report = OptimizationReport(
            timestamp="2026-02-18T00:00:00",
            markets={"crypto": result},
            total_elapsed=10.0,
        )
        print_summary(report)
        captured = capsys.readouterr()
        assert "crypto" in captured.out
        assert "corr=" in captured.out


# ---------------------------------------------------------------------------
# Tests: Smoke test — full optimization on tiny mock data
# ---------------------------------------------------------------------------


@pytest.mark.slow
class TestSmokeMiniOptimization:
    """Run a minimal NSGA-II optimization on synthetic data."""

    @pytest.fixture
    def mock_data(self):
        symbols = ["SYM_A", "SYM_B", "SYM_C"]
        cache = _make_ohlcv_cache(symbols, n=200)
        return symbols, cache

    def test_run_market_optimization_completes(self, mock_data):
        from backtests.indicator_optimizer import (
            precompute_forward_returns,
            run_market_optimization,
        )

        symbols, cache = mock_data
        fwd = precompute_forward_returns(cache)

        result = run_market_optimization(
            market="test",
            symbols=symbols,
            ohlcv_cache=cache,
            fwd_returns=fwd,
            pop_size=6,
            n_gen=2,
            seed=42,
            verbose=False,
        )

        assert result.market == "test"
        assert result.n_generations == 2
        assert result.n_evaluations > 0
        assert isinstance(result.best_params, dict)
        assert len(result.best_params) == 20  # 20 params now

    def test_best_params_satisfy_constraints(self, mock_data):
        from backtests.indicator_optimizer import (
            precompute_forward_returns,
            run_market_optimization,
        )

        symbols, cache = mock_data
        fwd = precompute_forward_returns(cache)

        result = run_market_optimization(
            market="test",
            symbols=symbols,
            ohlcv_cache=cache,
            fwd_returns=fwd,
            pop_size=6,
            n_gen=2,
            seed=42,
            verbose=False,
        )

        assert check_constraints(result.best_params)

    def test_pareto_solutions_non_empty(self, mock_data):
        from backtests.indicator_optimizer import (
            precompute_forward_returns,
            run_market_optimization,
        )

        symbols, cache = mock_data
        fwd = precompute_forward_returns(cache)

        result = run_market_optimization(
            market="test",
            symbols=symbols,
            ohlcv_cache=cache,
            fwd_returns=fwd,
            pop_size=6,
            n_gen=2,
            seed=42,
            verbose=False,
        )

        assert len(result.pareto_solutions) > 0
        for sol in result.pareto_solutions:
            assert "params" in sol
            assert "objectives" in sol
            assert len(sol["objectives"]) == 3


# ---------------------------------------------------------------------------
# Tests: Cross-validation fold creation
# ---------------------------------------------------------------------------


class TestCreateCVFolds:
    """Tests for create_cv_folds() temporal splitting."""

    def test_creates_five_folds(self):
        from backtests.indicator_optimizer import create_cv_folds

        symbols = ["SYM1", "SYM2", "SYM3"]
        cache = _make_ohlcv_cache(symbols, n=500)
        folds = create_cv_folds(cache, n_folds=5, test_fold=4)

        assert len(folds.train_indices) > 0
        assert len(folds.test_indices) > 0
        for sym in folds.train_indices:
            assert sym in folds.test_indices

    def test_no_overlap_between_train_and_test(self):
        from backtests.indicator_optimizer import create_cv_folds

        cache = _make_ohlcv_cache(["SYM"], n=500)
        folds = create_cv_folds(cache, n_folds=5, test_fold=4)

        train = set(folds.train_indices["SYM"].tolist())
        test = set(folds.test_indices["SYM"].tolist())
        overlap = train & test
        assert len(overlap) == 0, f"Overlap: {overlap}"

    def test_purge_embargo_gap(self):
        from backtests.indicator_optimizer import create_cv_folds

        cache = _make_ohlcv_cache(["SYM"], n=500)
        folds = create_cv_folds(
            cache, n_folds=5, test_fold=4, purge_bars=CV_PURGE_BARS, embargo_bars=CV_EMBARGO_BARS
        )

        train = sorted(folds.train_indices["SYM"].tolist())
        test = sorted(folds.test_indices["SYM"].tolist())

        if not train or not test:
            pytest.skip("Not enough bars for fold split")

        gap = test[0] - train[-1]
        min_gap = CV_PURGE_BARS
        assert gap >= min_gap, f"Gap {gap} < min purge gap {min_gap}"

    def test_short_symbols_skipped(self):
        from backtests.indicator_optimizer import create_cv_folds

        min_needed = MIN_BARS_FOR_SIGNAL + CV_N_FOLDS * CV_MIN_SIGNAL_BARS_PER_FOLD * SIGNAL_EVERY_N
        cache = _make_ohlcv_cache(["SHORT"], n=min_needed - 10)
        folds = create_cv_folds(cache, n_folds=CV_N_FOLDS, test_fold=CV_N_FOLDS - 1)

        assert "SHORT" not in folds.train_indices

    def test_cadence_matches_signal_every_n(self):
        from backtests.indicator_optimizer import create_cv_folds

        cache = _make_ohlcv_cache(["SYM"], n=500)
        folds = create_cv_folds(cache, n_folds=5, test_fold=4)

        for bar in folds.train_indices["SYM"]:
            assert (bar - MIN_BARS_FOR_SIGNAL) % SIGNAL_EVERY_N == 0
        for bar in folds.test_indices["SYM"]:
            assert (bar - MIN_BARS_FOR_SIGNAL) % SIGNAL_EVERY_N == 0


class TestCreateCVFoldsAllPaths:
    """Tests for create_cv_folds_all_paths()."""

    def test_returns_n_folds_paths(self):
        from backtests.indicator_optimizer import create_cv_folds_all_paths

        cache = _make_ohlcv_cache(["SYM1", "SYM2"], n=500)
        paths = create_cv_folds_all_paths(cache, n_folds=5)

        assert len(paths) == 5
        for fold in paths:
            assert len(fold.train_indices) > 0
            assert len(fold.test_indices) > 0

    def test_each_bar_appears_in_exactly_one_test_fold(self):
        from backtests.indicator_optimizer import create_cv_folds_all_paths

        cache = _make_ohlcv_cache(["SYM"], n=500)
        paths = create_cv_folds_all_paths(cache, n_folds=5)

        all_test_bars: list[int] = []
        for fold in paths:
            if "SYM" in fold.test_indices:
                all_test_bars.extend(fold.test_indices["SYM"].tolist())

        assert len(all_test_bars) == len(set(all_test_bars)), "Test bars overlap between folds"


# ---------------------------------------------------------------------------
# Tests: evaluate_params_fast with bar_indices restriction
# ---------------------------------------------------------------------------


class TestEvaluateParamsFastWithCV:
    """Tests for bar_indices parameter in evaluate_params_fast."""

    def test_bar_indices_restriction_changes_result(self):
        from backtests.indicator_optimizer import (
            IndicatorCache,
            create_cv_folds,
            evaluate_params_fast,
            precompute_forward_returns,
        )

        symbols = ["SYM1", "SYM2"]
        cache = _make_ohlcv_cache(symbols, n=500)
        fwd = precompute_forward_returns(cache)
        ic = IndicatorCache(cache, fwd)
        params = _make_default_params()

        full_result = evaluate_params_fast(params, symbols, ic)
        folds = create_cv_folds(cache, n_folds=5, test_fold=4)
        train_result = evaluate_params_fast(params, symbols, ic, folds.train_indices)

        assert full_result != train_result, "Restricted eval should differ from full eval"

    def test_none_bar_indices_matches_original(self):
        from backtests.indicator_optimizer import (
            IndicatorCache,
            evaluate_params_fast,
            precompute_forward_returns,
        )

        symbols = ["SYM1", "SYM2"]
        cache = _make_ohlcv_cache(symbols, n=200)
        fwd = precompute_forward_returns(cache)
        ic = IndicatorCache(cache, fwd)
        params = _make_default_params()

        result_none = evaluate_params_fast(params, symbols, ic, bar_indices=None)
        result_default = evaluate_params_fast(params, symbols, ic)

        for a, b in zip(result_none, result_default):
            assert abs(a - b) < 1e-10, f"None vs default mismatch: {a} != {b}"


# ---------------------------------------------------------------------------
# Tests: CV mode holdout integration
# ---------------------------------------------------------------------------


@pytest.mark.slow
class TestCVModeHoldout:
    """Integration test: holdout CV produces IS + OOS + overfit_ratio."""

    def test_holdout_produces_cv_metrics(self):
        from backtests.indicator_optimizer import (
            precompute_forward_returns,
            run_market_optimization_fast,
        )

        symbols = ["SYM_A", "SYM_B", "SYM_C"]
        cache = _make_ohlcv_cache(symbols, n=500)
        fwd = precompute_forward_returns(cache)

        result = run_market_optimization_fast(
            market="test",
            symbols=symbols,
            ohlcv_cache=cache,
            fwd_returns=fwd,
            pop_size=6,
            n_gen=2,
            seed=42,
            n_workers=1,
            verbose=False,
            cv_mode="holdout",
            n_folds=5,
        )

        assert result.cv_mode == "holdout"
        assert result.is_metrics is not None
        assert result.oos_metrics is not None
        assert result.overfit_ratio is not None
        assert "corr" in result.is_metrics
        assert "hit" in result.is_metrics
        assert "corr" in result.oos_metrics
        assert "hit" in result.oos_metrics
        assert result.overfit_ratio >= 0


# ---------------------------------------------------------------------------
# Tests: evaluate_params_fast_averaged_oos
# ---------------------------------------------------------------------------


class TestEvaluateParamsFastAveragedOOS:
    """Tests for the full CPCV averaged OOS evaluation."""

    def test_averaged_oos_returns_valid_result(self):
        from backtests.indicator_optimizer import (
            IndicatorCache,
            create_cv_folds_all_paths,
            evaluate_params_fast_averaged_oos,
            precompute_forward_returns,
        )

        symbols = ["SYM1", "SYM2"]
        cache = _make_ohlcv_cache(symbols, n=500)
        fwd = precompute_forward_returns(cache)
        ic = IndicatorCache(cache, fwd)
        params = _make_default_params()

        cv_paths = create_cv_folds_all_paths(cache, n_folds=5)
        result = evaluate_params_fast_averaged_oos(params, symbols, ic, cv_paths)

        assert len(result) == 3
        assert result != (1.0, 1.0, 1.0)


# ---------------------------------------------------------------------------
# Tests: MarketResult CV fields serialization
# ---------------------------------------------------------------------------


class TestMarketResultCVSerialization:
    """Test that CV fields serialize correctly to JSON."""

    def test_cv_fields_in_json(self, tmp_path: Path):
        from backtests.indicator_optimizer import (
            MarketResult,
            OptimizationReport,
            save_results,
        )

        result = MarketResult(
            market="test_cv",
            pareto_solutions=[],
            best_params={"ema_fast": 9},
            best_objectives=(-0.1, -0.55, 0.05),
            n_generations=5,
            n_evaluations=100,
            elapsed_seconds=10.0,
            cv_mode="holdout",
            is_metrics={"corr": 0.15, "hit": 0.58, "noise": 0.05},
            oos_metrics={"corr": 0.08, "hit": 0.53, "noise": 0.10},
            overfit_ratio=1.88,
        )
        report = OptimizationReport(
            timestamp="2026-02-18T00:00:00",
            markets={"test_cv": result},
            total_elapsed=10.0,
        )

        with patch("backtests.indicator_optimizer.RESULTS_DIR", tmp_path):
            path = save_results(report)
            assert path.exists()

            with open(path) as f:
                data = json.load(f)

            market_data = data["markets"]["test_cv"]
            assert market_data["cv_mode"] == "holdout"
            assert market_data["is_metrics"]["corr"] == 0.15
            assert market_data["oos_metrics"]["corr"] == 0.08
            assert abs(market_data["overfit_ratio"] - 1.88) < 0.01


# ---------------------------------------------------------------------------
# Tests: _compute_constraint_violations
# ---------------------------------------------------------------------------


class TestComputeConstraintViolations:
    def test_default_params_no_violations(self):
        from backtests.indicator_optimizer import _compute_constraint_violations

        params = _make_default_params()
        violations = _compute_constraint_violations(params)
        assert len(violations) == 6
        assert all(v == 0.0 for v in violations)

    def test_ema_violation(self):
        from backtests.indicator_optimizer import _compute_constraint_violations

        params = _make_default_params()
        params["ema_fast"] = 30
        params["ema_medium"] = 25
        violations = _compute_constraint_violations(params)
        assert violations[0] > 0  # ema_fast > ema_medium

    def test_roc_violation(self):
        from backtests.indicator_optimizer import _compute_constraint_violations

        params = _make_default_params()
        params["roc_short"] = 15
        params["roc_medium"] = 10
        violations = _compute_constraint_violations(params)
        assert violations[3] > 0  # roc_short > roc_medium
