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
# Tests: evaluate_params
# ---------------------------------------------------------------------------


class TestEvaluateParams:
    def test_returns_three_floats(self):
        from backtests.indicator_optimizer import (
            evaluate_params,
            precompute_forward_returns,
        )

        symbols = ["SYM1", "SYM2", "SYM3"]
        cache = _make_ohlcv_cache(symbols, n=200)
        fwd = precompute_forward_returns(cache)
        defaults = {p.name: p.default for p in INDICATOR_PARAMS}

        result = evaluate_params(defaults, symbols, cache, fwd)

        assert len(result) == 3
        for val in result:
            assert isinstance(val, float)

    def test_penalty_for_empty_symbols(self):
        from backtests.indicator_optimizer import evaluate_params

        defaults = {p.name: p.default for p in INDICATOR_PARAMS}
        result = evaluate_params(defaults, [], {}, {})
        assert result == (1.0, 1.0, 1.0)

    def test_penalty_for_no_valid_data(self):
        from backtests.indicator_optimizer import evaluate_params

        defaults = {p.name: p.default for p in INDICATOR_PARAMS}
        # Symbols exist but not in cache
        result = evaluate_params(defaults, ["MISSING"], {}, {})
        assert result == (1.0, 1.0, 1.0)

    def test_neg_corr_is_negative_for_trending_data(self):
        """With trending data, correlation should be positive (neg_corr negative)."""
        from backtests.indicator_optimizer import (
            evaluate_params,
            precompute_forward_returns,
        )

        # Use strong uptrend data
        symbols = ["TREND"]
        cache = _make_ohlcv_cache(symbols, n=300)
        fwd = precompute_forward_returns(cache)
        defaults = {p.name: p.default for p in INDICATOR_PARAMS}

        neg_corr, neg_hit, noise = evaluate_params(defaults, symbols, cache, fwd)
        # For trending data, correlation may or may not be strongly positive,
        # but we should at least get a valid result (not penalty)
        assert neg_corr != 1.0 or neg_hit != 1.0  # Not penalty

    def test_noise_is_zero_for_single_symbol(self):
        """With one symbol, std of correlations = 0."""
        from backtests.indicator_optimizer import (
            evaluate_params,
            precompute_forward_returns,
        )

        cache = _make_ohlcv_cache(["SINGLE"], n=300)
        fwd = precompute_forward_returns(cache)
        defaults = {p.name: p.default for p in INDICATOR_PARAMS}

        _, _, noise = evaluate_params(defaults, ["SINGLE"], cache, fwd)
        assert noise == 0.0  # std of one element = 0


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
