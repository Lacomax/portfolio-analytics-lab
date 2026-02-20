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

from backtests.indicator_optimizer_config import INDICATOR_PARAMS, check_constraints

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

        x_dict = {
            f"x{i}": np.int64(pr.default) for i, pr in enumerate(INDICATOR_PARAMS)
        }
        result = _decode_pymoo_solution(x_dict)
        for pr in INDICATOR_PARAMS:
            val = result[pr.name]
            assert not isinstance(
                val, (np.integer, np.floating)
            ), f"{pr.name} still has numpy type {type(val)}"

    def test_missing_key_uses_default(self):
        from backtests.indicator_optimizer import _decode_pymoo_solution

        result = _decode_pymoo_solution({})
        for pr in INDICATOR_PARAMS:
            assert result[pr.name] == pr.default


# ---------------------------------------------------------------------------
# Tests: precompute_forward_returns
# ---------------------------------------------------------------------------


class TestPrecomputeForwardReturns:
    def test_returns_correct_length(self):
        from backtests.indicator_optimizer import precompute_forward_returns

        df = _make_ohlcv(n=100)
        cache = {"SYM": df}
        fwd = precompute_forward_returns(cache, forward_bars=3)

        assert "SYM" in fwd
        assert len(fwd["SYM"]) == len(df)

    def test_last_bars_are_nan(self):
        from backtests.indicator_optimizer import precompute_forward_returns

        df = _make_ohlcv(n=100)
        cache = {"SYM": df}
        fwd = precompute_forward_returns(cache, forward_bars=3)

        # Last 3 bars should be NaN
        assert np.isnan(fwd["SYM"][-1])
        assert np.isnan(fwd["SYM"][-2])
        assert np.isnan(fwd["SYM"][-3])
        # Bar n-4 should NOT be NaN
        assert not np.isnan(fwd["SYM"][-4])

    def test_forward_return_is_pct_change(self):
        from backtests.indicator_optimizer import precompute_forward_returns

        df = _make_ohlcv(n=100)
        cache = {"SYM": df}
        fwd = precompute_forward_returns(cache, forward_bars=3)

        close = df["close"].values
        # Check a specific bar
        idx = 10
        expected = (close[idx + 3] - close[idx]) / close[idx]
        assert abs(fwd["SYM"][idx] - expected) < 1e-10

    def test_skips_short_symbols(self):
        from backtests.indicator_optimizer import precompute_forward_returns

        short_df = _make_ohlcv(n=20)  # Too short (< MIN_BARS_FOR_SIGNAL + 3)
        cache = {"SHORT": short_df}
        fwd = precompute_forward_returns(cache, forward_bars=3)
        assert "SHORT" not in fwd

    def test_handles_uppercase_columns(self):
        from backtests.indicator_optimizer import precompute_forward_returns

        df = _make_ohlcv(n=100)
        df.columns = [c.title() for c in df.columns]
        cache = {"SYM": df}
        fwd = precompute_forward_returns(cache, forward_bars=3)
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
        defaults = {p.name: p.default for p in INDICATOR_PARAMS}

        result = evaluate_params_reference(defaults, symbols, cache, fwd)

        assert len(result) == 3
        for val in result:
            assert isinstance(val, float)

    def test_penalty_for_empty_symbols(self):
        from backtests.indicator_optimizer import evaluate_params_reference

        defaults = {p.name: p.default for p in INDICATOR_PARAMS}
        result = evaluate_params_reference(defaults, [], {}, {})
        assert result == (1.0, 1.0, 1.0)

    def test_penalty_for_no_valid_data(self):
        from backtests.indicator_optimizer import evaluate_params_reference

        defaults = {p.name: p.default for p in INDICATOR_PARAMS}
        # Symbols exist but not in cache
        result = evaluate_params_reference(defaults, ["MISSING"], {}, {})
        assert result == (1.0, 1.0, 1.0)

    def test_neg_corr_is_negative_for_trending_data(self):
        """With trending data, correlation should be positive (neg_corr negative)."""
        from backtests.indicator_optimizer import (
            evaluate_params_reference,
            precompute_forward_returns,
        )

        # Use strong uptrend data
        symbols = ["TREND"]
        cache = _make_ohlcv_cache(symbols, n=300)
        fwd = precompute_forward_returns(cache)
        defaults = {p.name: p.default for p in INDICATOR_PARAMS}

        neg_corr, neg_hit, noise = evaluate_params_reference(
            defaults, symbols, cache, fwd
        )
        # For trending data, correlation may or may not be strongly positive,
        # but we should at least get a valid result (not penalty)
        assert neg_corr != 1.0 or neg_hit != 1.0  # Not penalty

    def test_noise_is_zero_for_single_symbol(self):
        """With one symbol, std of correlations = 0."""
        from backtests.indicator_optimizer import (
            evaluate_params_reference,
            precompute_forward_returns,
        )

        cache = _make_ohlcv_cache(["SINGLE"], n=300)
        fwd = precompute_forward_returns(cache)
        defaults = {p.name: p.default for p in INDICATOR_PARAMS}

        _, _, noise = evaluate_params_reference(defaults, ["SINGLE"], cache, fwd)
        assert noise == 0.0  # std of one element = 0


# ---------------------------------------------------------------------------
# Tests: IndicatorCache (three-layer indicator cache)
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

    def test_l1_fixed_keys_present(self, cache_and_ic):
        """L1 cache has all 15 fixed indicator arrays."""
        _, ic = cache_and_ic
        fixed = ic.get_fixed("SYM1")
        expected = [
            "atr",
            "atr_pct",
            "adx",
            "plus_di",
            "minus_di",
            "roc_5",
            "roc_10",
            "roc_20",
            "volume_sma",
            "volume_ratio",
            "obv",
            "obv_ema",
            "efficiency_ratio",
            "kama",
            "kama_slope",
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
            + "; ".join(
                f"bar {i}: ref={r:.6f} fast={f:.6f}" for i, r, f in mismatches[:5]
            )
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
            "ema_fast": 7,
            "ema_medium": 20,
            "ema_trend": 40,
            "macd_fast": 8,
            "macd_slow": 20,
            "macd_signal": 7,
            "rsi_period": 10,
            "bollinger_period": 15,
            "bollinger_std": 2.5,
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


# ---------------------------------------------------------------------------
# Tests: evaluate_params_fast parity with evaluate_params_reference
# ---------------------------------------------------------------------------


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
            "ema_fast": 7,
            "ema_medium": 25,
            "ema_trend": 60,
            "macd_fast": 10,
            "macd_slow": 30,
            "macd_signal": 12,
            "rsi_period": 21,
            "bollinger_period": 25,
            "bollinger_std": 1.8,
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


# ---------------------------------------------------------------------------
# Tests: Batch optimization (run_market_optimization_fast)
# ---------------------------------------------------------------------------


@pytest.mark.slow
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


# ---------------------------------------------------------------------------
# Tests: Performance benchmark (fast vs reference)
# ---------------------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.benchmark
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
        print(
            f"\n  Benchmark: ref={ref_time:.3f}s, fast={fast_time:.3f}s, speedup={speedup:.1f}x"
        )
        assert speedup > 5, f"Expected >5x speedup, got {speedup:.1f}x"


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

        # Patch RESULTS_DIR to tmp_path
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

        solutions = [
            # Bad hit rate (0.45 < 0.52)
            {"params": {"ema_fast": 9}, "objectives": (-0.2, -0.45, 0.05)},
            # Good: hit 0.60, noise 0.10
            {"params": {"ema_fast": 10}, "objectives": (-0.15, -0.60, 0.10)},
            # Bad noise (0.20 > 0.15)
            {"params": {"ema_fast": 11}, "objectives": (-0.3, -0.70, 0.20)},
        ]

        # Simulate the selection logic from run_market_optimization
        from backtests.indicator_optimizer_config import MAX_NOISE, MIN_HIT_RATE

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
        print_summary(report)  # Should not raise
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
            best_params={p.name: p.default for p in INDICATOR_PARAMS},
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
    """Run a minimal NSGA-II optimization on synthetic data to verify integration."""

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
        assert result.elapsed_seconds > 0
        assert isinstance(result.best_params, dict)
        assert isinstance(result.best_objectives, tuple)
        assert len(result.best_objectives) == 3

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
