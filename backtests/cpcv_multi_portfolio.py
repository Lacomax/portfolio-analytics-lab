#!/usr/bin/env python3
"""
Multi-Portfolio CPCV Optimizer
================================
Master orchestrator that finds optimal parameters for ALL 5 portfolios using
CPCV (Combinatorial Purged Cross-Validation) on the full 91-symbol universe.

Unlike the single-portfolio cpcv_parameter_optimizer.py (which only optimized MAX
with 22 symbols), this:
  1. Uses 91 symbols (crypto, stocks, futures, forex)
  2. Runs portfolio-specific entry filters (precomputed as boolean flags)
  3. Uses per-portfolio parameter grids (~30K total combos)
  4. Generates comparison report across all 5 portfolios

Usage:
    python backtests/cpcv_multi_portfolio.py                     # Run all 5
    python backtests/cpcv_multi_portfolio.py --portfolio CARVER   # Run one
    python backtests/cpcv_multi_portfolio.py --quick              # 32-combo smoke test
    python backtests/cpcv_multi_portfolio.py --compare-only       # Just generate report

Data Flow:
    Phase 0: Download 91 symbols (12 months) + VIX  [~5 min]
    Phase 1: Precompute signals + portfolio flags    [~10 min, shared]
    Phase 2: Per-portfolio CPCV optimization          [~10-15 min each]
    Phase 3: Comparison report generation             [instant]

Created: 2026-02-09
"""

import argparse
import gc
import json
import logging
import time
import warnings
from datetime import datetime, timedelta
from pathlib import Path

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent

# Ensure project root is on sys.path for script-mode execution
import sys

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
import yfinance as yf

from backtests.cpcv_parameter_optimizer import (
    GPU_AVAILABLE,
    MIN_BARS_SIGNAL,
    N_FOLDS,
    CPCVParameterOptimizer,
    FoldResult,
    ParamResult,
    batch_simulate_portfolio,
    calculate_regime_for_dates,
    compute_fold_metrics,
    download_vix_data,
)
from backtests.cpcv_portfolio_grids import (
    PORTFOLIO_NAMES,
    get_all_grid_sizes,
    get_grid,
)

# Import futures/forex registry for symbol universe
from src.core.futures_registry import (
    get_cfd_spec,
    get_contract_spec,
    get_forex_spec,
)

# =============================================================================
# LOGGING
# =============================================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("cpcv_multi")

logging.getLogger("yfinance").setLevel(logging.CRITICAL)
logging.getLogger("peewee").setLevel(logging.CRITICAL)

# =============================================================================
# CONSTANTS
# =============================================================================
DATA_MONTHS = 12
RESULTS_DIR = ROOT / "data" / "cpcv_results"


# =============================================================================
# FULL 91-SYMBOL UNIVERSE
# =============================================================================


def load_symbol_universe() -> dict[str, dict]:
    """Load full 101-symbol universe from validated watchlist.

    Returns dict of symbol -> {interval, is_crypto, category}
    """
    watchlist_path = ROOT / "data" / "validated_watchlist.json"
    try:
        with open(watchlist_path) as f:
            watchlist = json.load(f)
    except FileNotFoundError:
        log.error(f"Watchlist not found: {watchlist_path}")
        return {}

    universe = {}

    # Crypto (4h) — spot + crypto futures
    for sym in watchlist.get("validated_4h", []):
        info: dict = {"interval": "4h", "is_crypto": True, "category": "crypto"}
        # Crypto futures (e.g. MET-FUT) need yahoo ticker from registry
        spec = get_contract_spec(sym)
        if spec:
            info["yahoo_ticker"] = spec.yahoo_ticker
        universe[sym] = info

    # CME Futures (4h) — use yahoo tickers from registry
    for sym in watchlist.get("validated_futures_4h", []):
        spec = get_contract_spec(sym)
        yahoo = spec.yahoo_ticker if spec else sym
        universe[sym] = {
            "interval": "4h",
            "is_crypto": False,
            "category": "futures",
            "yahoo_ticker": yahoo,
        }

    # Forex (4h)
    for sym in watchlist.get("validated_forex_4h", []):
        spec = get_forex_spec(sym)
        yahoo = spec.yahoo_ticker if spec else sym
        universe[sym] = {
            "interval": "4h",
            "is_crypto": False,
            "category": "forex",
            "yahoo_ticker": yahoo,
        }

    # CFD indices (4h) — use yahoo tickers from registry
    for sym in watchlist.get("validated_cfds_4h", []):
        spec = get_cfd_spec(sym)
        yahoo = spec.yahoo_ticker if spec else sym
        universe[sym] = {
            "interval": "4h",
            "is_crypto": False,
            "category": "cfd_index",
            "yahoo_ticker": yahoo,
        }

    # US stocks (1h)
    for sym in watchlist.get("validated", []):
        universe[sym] = {"interval": "1h", "is_crypto": False, "category": "us_stock"}

    # European stocks (4h)
    for sym in watchlist.get("validated_europe_4h", []):
        universe[sym] = {"interval": "4h", "is_crypto": False, "category": "european"}

    # Asian stocks (1h)
    for sym in watchlist.get("validated_asia_1h", []):
        universe[sym] = {"interval": "1h", "is_crypto": False, "category": "asian"}

    # Emerging stocks (1h)
    for sym in watchlist.get("validated_emerging_1h", []):
        universe[sym] = {"interval": "1h", "is_crypto": False, "category": "emerging"}

    return universe


def download_universe(
    universe: dict[str, dict], months: int = DATA_MONTHS
) -> dict[str, tuple[pd.DataFrame, bool]]:
    """Download historical data for all symbols in universe.

    Returns dict of symbol -> (DataFrame, is_crypto)
    """
    data = {}
    end = datetime.now()
    start = end - timedelta(days=months * 30 + 10)

    # Group by interval for efficient downloading
    by_interval: dict[str, list[tuple[str, dict]]] = {}
    for sym, info in universe.items():
        interval = info["interval"]
        by_interval.setdefault(interval, []).append((sym, info))

    for interval, symbols_info in by_interval.items():
        log.info(f"Downloading {len(symbols_info)} symbols at {interval}...")
        for sym, info in symbols_info:
            # Use yahoo ticker for futures/forex (e.g., ES=F instead of MES-FUT)
            yahoo_sym = info.get("yahoo_ticker", sym)
            try:
                ticker = yf.Ticker(yahoo_sym)
                df = ticker.history(start=start, end=end, interval=interval)
                if df is not None and len(df) >= MIN_BARS_SIGNAL + 50:
                    data[sym] = (df, info["is_crypto"])
                    log.info(f"  {sym}: {len(df)} bars")
                else:
                    bars = len(df) if df is not None else 0
                    log.warning(f"  {sym}: insufficient data ({bars} bars)")
            except Exception as e:
                log.warning(f"  {sym}: download failed: {e}")

    return data


def extract_vix_daily_values(vix_df: pd.DataFrame | None) -> dict[str, float]:
    """Convert VIX DataFrame to dict[date_str] -> close_value for signal lookup."""
    if vix_df is None or vix_df.empty:
        return {}
    vix_daily = {}
    for idx, row in vix_df.iterrows():
        date_str = (
            idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
        )
        vix_daily[date_str] = float(row["Close"])
    return vix_daily


# =============================================================================
# PORTFOLIO CPCV RUNNER
# =============================================================================


def run_portfolio_cpcv(
    portfolio_name: str,
    precomputed: dict,
    data: dict[str, tuple[pd.DataFrame, bool]],
    quick: bool = False,
) -> tuple[list[ParamResult], float]:
    """Run CPCV optimization for a single portfolio.

    Args:
        portfolio_name: Portfolio to optimize
        precomputed: Pre-computed fold data (shared across portfolios)
        data: Symbol data for aggregation
        quick: Use reduced parameter grid

    Returns:
        (results, elapsed_seconds)
    """
    grid = get_grid(portfolio_name, quick=quick)
    n_params = len(grid)
    log.info(f"  {portfolio_name.upper()}: {n_params} parameter combinations")

    start_time = time.time()

    # Phase 2: Batch simulate with portfolio-specific logic
    # MEMORY FIX v2: Store metrics as numpy arrays instead of FoldResult objects.
    # With 1000 folds x 1728 combos, FoldResult objects (~350 bytes each without
    # __slots__) consumed ~600 MB causing OOM at fold ~810. Numpy arrays use
    # ~56 bytes per row (7 float64) = ~97 MB total. 6x memory reduction.
    _SHARPE, _PF, _WR, _DD, _PNL, _COUNT = range(6)
    _N_METRICS = 6
    batch_metrics: dict[tuple, np.ndarray] = {}
    fold_count = 0
    total_folds = len(precomputed)

    for key, fold_data in precomputed.items():
        trades_per_combo = batch_simulate_portfolio(
            fold_data, grid, portfolio_name, use_gpu=GPU_AVAILABLE
        )
        # Compute metrics and store as compact numpy array (not FoldResult objects)
        fold_id = key[1]  # key = (symbol, fold_id, "oos"/"is")
        arr = np.empty((n_params, _N_METRICS), dtype=np.float64)
        for i, trades in enumerate(trades_per_combo):
            fr = compute_fold_metrics(trades, fold_id)
            arr[i] = (
                fr.sharpe,
                fr.profit_factor,
                fr.win_rate,
                fr.max_drawdown,
                fr.net_pnl,
                fr.trade_count,
            )
        batch_metrics[key] = arr
        del trades_per_combo  # Explicitly free Trade objects
        fold_count += 1
        if fold_count % 10 == 0 or fold_count == total_folds:
            log.info(f"    Fold {fold_count}/{total_folds}")
        if fold_count % 200 == 0:
            gc.collect()

    # Phase 3: Aggregate pre-computed metrics from numpy arrays
    optimizer = CPCVParameterOptimizer(n_folds=N_FOLDS)
    paths = optimizer.get_cpcv_paths()
    symbols = list(data.keys())

    results = []
    for param_idx in range(n_params):
        oos_sharpes = []
        oos_pfs = []
        oos_wrs = []
        oos_dds = []
        oos_counts = []
        is_sharpes = []

        for symbol in symbols:
            for _, test_fold_id in paths:
                oos_key = (symbol, test_fold_id, "oos")
                if oos_key in batch_metrics:
                    row = batch_metrics[oos_key][param_idx]
                    oos_sharpes.append(row[_SHARPE])
                    oos_pfs.append(row[_PF])
                    oos_wrs.append(row[_WR])
                    oos_dds.append(row[_DD])
                    oos_counts.append(int(row[_COUNT]))

                is_key = (symbol, test_fold_id, "is")
                if is_key in batch_metrics:
                    is_sharpes.append(batch_metrics[is_key][param_idx, _SHARPE])

        result = ParamResult(params=grid[param_idx], asset_class=portfolio_name)

        if oos_sharpes:
            result.oos_sharpe = float(np.mean(oos_sharpes))
            result.oos_sharpe_std = (
                float(np.std(oos_sharpes)) if len(oos_sharpes) > 1 else 0.0
            )
            result.oos_pf = float(np.mean(oos_pfs))
            result.oos_wr = float(np.mean(oos_wrs))
            result.oos_max_dd = float(np.mean(oos_dds))
            result.oos_total_trades = sum(oos_counts)
            # Lightweight FoldResult list only for consistency calculation
            result.fold_results = [FoldResult(fold_id=0, sharpe=s) for s in oos_sharpes]

        if is_sharpes:
            result.is_sharpe = float(np.mean(is_sharpes))

        # Overfitting detection
        if result.oos_sharpe > 0 and result.is_sharpe > 0:
            result.overfitting_ratio = result.is_sharpe / result.oos_sharpe
            result.is_overfit = result.overfitting_ratio > 2.0
        elif result.is_sharpe > 0 and result.oos_sharpe <= 0:
            result.overfitting_ratio = float("inf")
            result.is_overfit = True
        else:
            result.overfitting_ratio = 1.0
            result.is_overfit = False

        results.append(result)

    del batch_metrics
    gc.collect()

    elapsed = time.time() - start_time
    return results, elapsed


# =============================================================================
# RESULTS OUTPUT
# =============================================================================


def save_portfolio_results(
    portfolio_name: str, results: list[ParamResult], grid_size: int
) -> Path:
    """Save single portfolio CPCV results to JSON."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    date_str = datetime.now().strftime("%Y-%m-%d")
    output_path = RESULTS_DIR / f"{portfolio_name}_{date_str}.json"

    sorted_results = sorted(results, key=lambda r: r.oos_sharpe, reverse=True)

    formatted = []
    for i, r in enumerate(sorted_results):
        params_dict = (
            r.params.to_dict()
            if hasattr(r.params, "to_dict")
            else {
                "rr_ratio": r.params.rr_ratio,
                "min_score": r.params.min_score,
                "trail_stock": r.params.trail_stock,
                "trail_crypto": r.params.trail_crypto,
            }
        )

        formatted.append(
            {
                "rank": i + 1,
                "params": params_dict,
                "oos_metrics": {
                    "sharpe": round(r.oos_sharpe, 4),
                    "sharpe_std": round(r.oos_sharpe_std, 4),
                    "profit_factor": round(r.oos_pf, 4),
                    "win_rate": round(r.oos_wr, 2),
                    "max_drawdown": round(r.oos_max_dd, 2),
                    "total_trades": r.oos_total_trades,
                    "consistency": round(r.consistency, 2),
                },
                "is_sharpe": round(r.is_sharpe, 4),
                "overfitting_ratio": round(r.overfitting_ratio, 4)
                if not np.isinf(r.overfitting_ratio)
                else "inf",
                "is_overfit": r.is_overfit,
            }
        )

    output = {
        "portfolio": portfolio_name,
        "optimization_date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "method": "CPCV (Combinatorial Purged Cross-Validation)",
        "grid_size": grid_size,
        "total_results": len(results),
        "best_params": formatted[0] if formatted else None,
        "top_10": formatted[:10],
        "full_ranking": formatted,
    }

    with open(output_path, "w") as f:
        json.dump(output, f, indent=2)

    log.info(f"  Results saved: {output_path}")
    return output_path


def print_portfolio_results(
    portfolio_name: str, results: list[ParamResult], top_n: int = 10
):
    """Print ranked table for one portfolio."""
    sorted_r = sorted(results, key=lambda r: r.oos_sharpe, reverse=True)

    print()
    print("=" * 120)
    print(f"  {portfolio_name.upper()} — CPCV Results ({len(results)} combinations)")
    print("=" * 120)
    print(
        f"{'Rank':>4} | {'OOS Sharpe':>10} | {'OOS PF':>6} | {'WR%':>5} | {'MaxDD':>6} | "
        f"{'Trades':>6} | {'IS/OOS':>6} | {'Fit':>4} | Parameters"
    )
    print("-" * 120)

    for i, r in enumerate(sorted_r[:top_n]):
        fit_flag = "OFIT" if r.is_overfit else "OK"
        params_str = repr(r.params) if hasattr(r.params, "__repr__") else str(r.params)
        # Truncate params string
        if len(params_str) > 60:
            params_str = params_str[:57] + "..."
        print(
            f"{i+1:>4} | {r.oos_sharpe:>10.3f} | {r.oos_pf:>6.2f} | {r.oos_wr:>4.1f}% | "
            f"{r.oos_max_dd:>5.1f}% | {r.oos_total_trades:>6} | "
            f"{r.overfitting_ratio:>6.2f} | {fit_flag:>4} | {params_str}"
        )

    print("-" * 120)

    # Best robust result
    best_robust = None
    for r in sorted_r:
        if not r.is_overfit and r.oos_total_trades >= 5:
            best_robust = r
            break

    if best_robust:
        print(
            f"\n  BEST ROBUST: OOS Sharpe={best_robust.oos_sharpe:.3f} "
            f"PF={best_robust.oos_pf:.2f} WR={best_robust.oos_wr:.1f}% "
            f"DD={best_robust.oos_max_dd:.1f}% "
            f"Consistency={best_robust.consistency:.0%}"
        )
        if best_robust.is_overfit:
            print(f"  WARNING: IS/OOS={best_robust.overfitting_ratio:.2f} (overfit)")
    else:
        print("\n  WARNING: No robust parameters found (all overfit or <5 trades)")
    print()


# =============================================================================
# COMPARISON REPORT
# =============================================================================


def generate_comparison_report(all_results: dict[str, list[ParamResult]]) -> Path:
    """Generate markdown comparison report across all portfolios."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    date_str = datetime.now().strftime("%Y-%m-%d")
    report_path = RESULTS_DIR / f"comparison_{date_str}.md"

    lines = [
        "# Multi-Portfolio CPCV Comparison Report",
        f"**Date**: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "**Method**: CPCV 5-fold (Combinatorial Purged Cross-Validation)",
        "**Data**: 91 symbols, 12 months",
        "",
        "## Portfolio Comparison",
        "",
        "| Portfolio | Grid | OOS Sharpe | OOS PF | WR% | MaxDD% | Trades | IS/OOS | Consistency | Status |",
        "|-----------|------|-----------|--------|-----|--------|--------|--------|-------------|--------|",
    ]

    best_per_portfolio = {}
    for name in PORTFOLIO_NAMES:
        results = all_results.get(name, [])
        if not results:
            lines.append(
                f"| {name.upper()} | - | - | - | - | - | - | - | - | NO DATA |"
            )
            continue

        sorted_r = sorted(results, key=lambda r: r.oos_sharpe, reverse=True)

        # Find best robust
        best = None
        for r in sorted_r:
            if not r.is_overfit and r.oos_total_trades >= 5:
                best = r
                break
        if best is None and sorted_r:
            best = sorted_r[0]

        if best:
            best_per_portfolio[name] = best
            status = "OVERFIT" if best.is_overfit else "OK"
            lines.append(
                f"| **{name.upper()}** | {len(results)} | "
                f"{best.oos_sharpe:.3f} | {best.oos_pf:.2f} | "
                f"{best.oos_wr:.1f} | {best.oos_max_dd:.1f} | "
                f"{best.oos_total_trades} | {best.overfitting_ratio:.2f} | "
                f"{best.consistency:.0%} | {status} |"
            )

    # Best parameters per portfolio
    lines.extend(["", "## Optimal Parameters per Portfolio", ""])
    for name, best in best_per_portfolio.items():
        lines.append(f"### {name.upper()}")
        lines.append("```")
        if hasattr(best.params, "to_dict"):
            for k, v in best.params.to_dict().items():
                lines.append(f"  {k}: {v}")
        else:
            lines.append(f"  {repr(best.params)}")
        lines.append("```")
        lines.append("")

    # Overfitting analysis
    lines.extend(["## Overfitting Analysis", ""])
    for name in PORTFOLIO_NAMES:
        results = all_results.get(name, [])
        if not results:
            continue
        overfit_count = sum(1 for r in results if r.is_overfit)
        total = len(results)
        pct = overfit_count / total * 100 if total > 0 else 0
        lines.append(
            f"- **{name.upper()}**: {overfit_count}/{total} ({pct:.0f}%) overfit"
        )

    # Per-asset-class breakdown (if we tracked it)
    lines.extend(
        [
            "",
            "## Deployment Recommendation",
            "",
            "1. Review parameters above against current `config.yaml`",
            "2. Update config for portfolios with IS/OOS < 2.0 and consistency > 60%",
            "3. Run `backtest_production_v2.py` with new params to validate",
            "4. Deploy via `daemon_watchdog.py --restart-all`",
            "",
            "---",
            f"Generated by `cpcv_multi_portfolio.py` on {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        ]
    )

    report_path.write_text("\n".join(lines), encoding="utf-8")
    log.info(f"Comparison report saved: {report_path}")
    return report_path


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="Multi-Portfolio CPCV Optimizer — "
        "Find optimal parameters for all 5 portfolios"
    )
    parser.add_argument(
        "--portfolio",
        "-p",
        type=str,
        default=None,
        help="Run single portfolio (CON/SMART/CARVER/HYBRID/MAX)",
    )
    parser.add_argument(
        "--quick",
        "-q",
        action="store_true",
        help="Use reduced parameter grid for smoke testing (~32 combos per portfolio)",
    )
    parser.add_argument(
        "--compare-only",
        action="store_true",
        help="Skip optimization, just generate comparison from existing results",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable debug logging",
    )
    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    print()
    print("=" * 80)
    print("  Multi-Portfolio CPCV Optimizer")
    print("  Combinatorial Purged Cross-Validation for All 5 Portfolios")
    print("=" * 80)

    # Determine which portfolios to run
    if args.portfolio:
        name = args.portfolio.lower()
        # Support short names
        name_map = {"con": "conservative", "cons": "conservative"}
        name = name_map.get(name, name)
        if name not in PORTFOLIO_NAMES:
            print(
                f"  ERROR: Unknown portfolio '{args.portfolio}'. Valid: {PORTFOLIO_NAMES}"
            )
            return
        portfolios = [name]
    else:
        portfolios = PORTFOLIO_NAMES

    # Show grid sizes
    grid_sizes = get_all_grid_sizes(quick=args.quick)
    total_combos = sum(grid_sizes[p] for p in portfolios)
    print(f"\n  Portfolios: {', '.join(p.upper() for p in portfolios)}")
    print(f"  Mode: {'quick' if args.quick else 'full'}")
    for p in portfolios:
        print(f"    {p.upper()}: {grid_sizes[p]:,} combos")
    print(f"  Total: {total_combos:,} parameter combinations")
    gpu_status = "GPU (CuPy)" if GPU_AVAILABLE else "CPU (numpy)"
    print(f"  Acceleration: {gpu_status}")

    if args.compare_only:
        print("\n--- Compare-Only Mode: Loading existing results ---")
        all_results = {}
        for name in portfolios:
            # Find most recent result file
            pattern = f"{name}_*.json"
            result_files = sorted(RESULTS_DIR.glob(pattern), reverse=True)
            if result_files:
                with open(result_files[0]) as f:
                    data = json.load(f)
                log.info(f"  Loaded {name}: {result_files[0].name}")
                # We can't reconstruct full ParamResult from JSON easily,
                # so just report what's in the file
                print(f"\n  {name.upper()}: {data.get('grid_size', '?')} combos")
                best = data.get("best_params", {})
                if best:
                    metrics = best.get("oos_metrics", {})
                    print(f"    Best OOS Sharpe: {metrics.get('sharpe', '?')}")
                    print(f"    Best OOS PF: {metrics.get('profit_factor', '?')}")
            else:
                log.warning(f"  No results found for {name}")

        # Generate report from JSON files
        report_path = (
            RESULTS_DIR / f"comparison_{datetime.now().strftime('%Y-%m-%d')}.md"
        )
        print(f"\n  Report would be at: {report_path}")
        return

    # Phase 0: Download data
    print("\n--- Phase 0: Downloading Data ---")
    phase0_start = time.time()

    universe = load_symbol_universe()
    log.info(f"Symbol universe: {len(universe)} symbols")

    data = download_universe(universe, months=DATA_MONTHS)
    log.info(f"Downloaded: {len(data)} symbols with sufficient data")

    if not data:
        log.error("No data downloaded. Aborting.")
        return

    # Download VIX
    log.info("Downloading VIX data...")
    vix_df = download_vix_data(months=DATA_MONTHS)
    regime_map = calculate_regime_for_dates(vix_df)
    vix_daily = extract_vix_daily_values(vix_df)

    if regime_map:
        regime_counts = {}
        for regime in regime_map.values():
            regime_counts[regime] = regime_counts.get(regime, 0) + 1
        log.info(f"Regime map: {len(regime_map)} days - {regime_counts}")

    phase0_time = time.time() - phase0_start
    log.info(f"Phase 0 complete: {phase0_time:.0f}s")

    # Phase 1: Precompute signals with portfolio flags
    print("\n--- Phase 1: Precomputing Signals + Portfolio Flags ---")
    phase1_start = time.time()

    optimizer = CPCVParameterOptimizer(n_folds=N_FOLDS)
    precomputed = optimizer.precompute_all(
        data,
        regime_map=regime_map,
        vix_daily=vix_daily,
        compute_portfolio_flags=True,
    )

    phase1_time = time.time() - phase1_start
    log.info(f"Phase 1 complete: {phase1_time:.0f}s ({len(precomputed)} folds)")

    # Phase 2: Run CPCV for each portfolio
    print("\n--- Phase 2: Per-Portfolio CPCV Optimization ---")
    all_results = {}

    for portfolio_name in portfolios:
        print(f"\n  === {portfolio_name.upper()} ===")
        results, elapsed = run_portfolio_cpcv(
            portfolio_name, precomputed, data, quick=args.quick
        )
        all_results[portfolio_name] = results
        log.info(
            f"  {portfolio_name.upper()} complete: {len(results)} combos in {elapsed:.0f}s"
        )

        # Print and save results
        print_portfolio_results(portfolio_name, results)
        save_portfolio_results(portfolio_name, results, grid_sizes[portfolio_name])

        # Free memory before next portfolio (batch_metrics can be ~100s of MB)
        gc.collect()

    # Phase 3: Comparison report
    print("\n--- Phase 3: Comparison Report ---")
    report_path = generate_comparison_report(all_results)

    # Final summary
    total_time = time.time() - phase0_start
    print()
    print("=" * 80)
    print("  OPTIMIZATION COMPLETE")
    print("=" * 80)
    print(f"  Total time: {total_time:.0f}s ({total_time/60:.1f} min)")
    print(f"  Symbols: {len(data)}")
    print(f"  Total combos: {total_combos:,}")
    print(f"  Report: {report_path}")
    print()

    for name in portfolios:
        results = all_results.get(name, [])
        if results:
            sorted_r = sorted(results, key=lambda r: r.oos_sharpe, reverse=True)
            best = sorted_r[0]
            status = "OVERFIT" if best.is_overfit else "ROBUST"
            print(
                f"  {name.upper():>12}: Sharpe={best.oos_sharpe:.3f} "
                f"PF={best.oos_pf:.2f} WR={best.oos_wr:.1f}% [{status}]"
            )
    print()


if __name__ == "__main__":
    main()
