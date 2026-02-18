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
from src.signals.unified_scorer import UnifiedSignalScorer

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = PROJECT_ROOT / "data" / "indicator_opt"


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
        fwd = np.empty(len(close))
        fwd[:] = np.nan
        for i in range(len(close) - forward_bars):
            if close[i] != 0:
                fwd[i] = (close[i + forward_bars] - close[i]) / close[i]
        fwd_returns[symbol] = fwd
    return fwd_returns


# ---------------------------------------------------------------------------
# Objective evaluation
# ---------------------------------------------------------------------------


def evaluate_params(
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

            objectives = evaluate_params(params, symbols, ohlcv_cache, fwd_returns)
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
    """Load OHLCV data for all symbols via HybridFetcher."""
    from src.market_data.hybrid_fetcher import HybridFetcher

    cache: dict[str, pd.DataFrame] = {}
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

    # Run optimization for each market
    for market, symbols in groups.items():
        valid_symbols = [s for s in symbols if s in ohlcv_cache and s in fwd_returns]
        if len(valid_symbols) < 2:
            print(
                f"Skipping {market}: only {len(valid_symbols)} valid symbols (need >= 2)"
            )
            continue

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

    report.total_elapsed = time.time() - start_total

    # Save and print
    results_path = save_results(report)
    print_summary(report)
    print(f"Results saved to: {results_path}")


if __name__ == "__main__":
    main()
