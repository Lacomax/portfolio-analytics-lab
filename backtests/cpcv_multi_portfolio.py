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
    python backtests/cpcv_multi_portfolio.py                     # Run all 5 (auto workers)
    python backtests/cpcv_multi_portfolio.py --portfolio CARVER   # Run one
    python backtests/cpcv_multi_portfolio.py --quick              # 32-combo smoke test
    python backtests/cpcv_multi_portfolio.py --workers 8          # Use 8 CPU cores
    python backtests/cpcv_multi_portfolio.py --compare-only       # Just generate report
    python backtests/cpcv_multi_portfolio.py --skip-download      # Reuse cached OHLCV data
    python backtests/cpcv_multi_portfolio.py --skip-download --skip-precompute  # Skip to Phase 2

Data Flow:
    Phase 0: Download 91 symbols (12 months) + VIX  [~5 min]
    Phase 1: Precompute signals + portfolio flags    [~5 min, parallel]
    Phase 2: Per-portfolio CPCV optimization          [~8 min total, parallel]
    Phase 3: Comparison report generation             [instant]

Created: 2026-02-09
"""

import argparse
import gc
import json
import logging
import os
import pickle
import time
import traceback
import warnings
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta
from pathlib import Path

# M6 FIX: Filter only relevant warning categories instead of suppressing all
warnings.filterwarnings("ignore", category=FutureWarning, module="yfinance")
warnings.filterwarnings("ignore", category=UserWarning, module="pandas")
warnings.filterwarnings("ignore", category=DeprecationWarning, module="yfinance")

ROOT = Path(__file__).resolve().parent.parent
import sys

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
import yfinance as yf

from backtests.cpcv_parameter_optimizer import (
    MIN_BARS_SIGNAL,
    N_FOLDS,
    CPCVParameterOptimizer,
    FoldResult,
    ParamResult,
    _init_gpu,
    calculate_regime_for_dates,
    download_vix_data,
    set_signal_every_n,
)
from backtests.cpcv_portfolio_grids import (
    PORTFOLIO_NAMES,
    get_all_grid_sizes,
    get_grid,
)

# Import futures/forex registry for symbol universe
from src.core.asset_class import AssetClass
from src.core.symbol_registry import (
    get_cfd_spec,
    get_contract_spec,
    get_forex_spec,
    get_market_group,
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
CACHE_PHASE0 = RESULTS_DIR / "cache_phase0.pkl"
CACHE_PHASE1 = RESULTS_DIR / "cache_phase1.pkl"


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
    end = datetime.now(tz=UTC)
    start = end - timedelta(days=months * 30 + 10)

    # Group by interval for efficient downloading
    by_interval: dict[str, list[tuple[str, dict]]] = {}
    for sym, info in universe.items():
        interval = info["interval"]
        by_interval.setdefault(interval, []).append((sym, info))

    for interval, symbols_info in by_interval.items():
        log.info(f"Batch downloading {len(symbols_info)} symbols at {interval}...")
        # Build yahoo ticker mapping: internal_name -> yahoo_ticker
        sym_to_yahoo = {sym: info.get("yahoo_ticker", sym) for sym, info in symbols_info}
        yahoo_tickers = list(sym_to_yahoo.values())
        yahoo_to_sym = {v: k for k, v in sym_to_yahoo.items()}
        crypto_map = {sym: info["is_crypto"] for sym, info in symbols_info}

        try:
            df_batch = yf.download(
                tickers=yahoo_tickers,
                start=start,
                end=end,
                interval=interval,
                group_by="ticker",
                threads=False,
                progress=False,
            )
        except KeyboardInterrupt:
            raise
        except BaseException as e:
            log.error(f"  Batch download FATAL ({type(e).__name__}): {e}")
            continue

        if df_batch is None or df_batch.empty:
            log.warning(f"  Batch download returned empty for {interval}")
            continue

        min_bars = MIN_BARS_SIGNAL + 50
        for yahoo_sym in yahoo_tickers:
            sym = yahoo_to_sym[yahoo_sym]
            try:
                if len(yahoo_tickers) == 1:
                    df = df_batch.copy()
                    if hasattr(df.columns, "nlevels") and df.columns.nlevels > 1:
                        df.columns = df.columns.get_level_values(1)
                else:
                    if hasattr(df_batch.columns, "get_level_values"):
                        if yahoo_sym not in df_batch.columns.get_level_values(0):
                            log.warning(f"  {sym}: not found in batch result")
                            continue
                        df = df_batch[yahoo_sym].copy()
                    else:
                        continue
                df = df.dropna(how="all")
                if df is not None and len(df) >= min_bars:
                    data[sym] = (df, crypto_map[sym])
                    log.info(f"  {sym}: {len(df)} bars")
                else:
                    bars = len(df) if df is not None else 0
                    log.warning(f"  {sym}: insufficient data ({bars} bars)")
            except Exception as e:
                log.error(f"  {sym}: parse error ({type(e).__name__}): {e}")

    return data


def extract_vix_daily_values(vix_df: pd.DataFrame | None) -> dict[str, float]:
    """Convert VIX DataFrame to dict[date_str] -> close_value for signal lookup."""
    if vix_df is None or vix_df.empty:
        return {}
    close_col = "Close" if "Close" in vix_df.columns else "close"
    dates = vix_df.index.strftime("%Y-%m-%d")
    return dict(zip(dates, vix_df[close_col].astype(float).values))


# =============================================================================
# PARALLEL WORKER FUNCTIONS (must be top-level for Windows ProcessPoolExecutor)
# =============================================================================


def _precompute_symbol_worker(args_tuple):
    """Worker: precompute all CPCV folds for one symbol.

    Top-level function required by Windows multiprocessing (must be picklable).
    Each worker creates its own CPCVParameterOptimizer to avoid shared state.
    """
    # Support 7-tuple (legacy) or 8-tuple (with signal_every_n)
    if len(args_tuple) == 8:
        symbol, df, is_crypto, n_folds, regime_map, vix_daily, compute_flags, sig_n = args_tuple
    else:
        symbol, df, is_crypto, n_folds, regime_map, vix_daily, compute_flags = args_tuple
        sig_n = 6

    from backtests.cpcv_parameter_optimizer import (
        EMBARGO_CRYPTO_BARS,
        EMBARGO_STOCK_BARS,
        MIN_BARS_SIGNAL,
        PURGE_CRYPTO_BARS,
        PURGE_STOCK_BARS,
        CPCVParameterOptimizer,
        set_signal_every_n,
    )

    # Set signal frequency in this worker process
    set_signal_every_n(sig_n)

    opt = CPCVParameterOptimizer(n_folds=n_folds)
    result = {}
    total_signals = 0
    blocked = 0

    fold_indices = opt.create_fold_indices(len(df))
    paths = opt.get_cpcv_paths()
    purge = PURGE_CRYPTO_BARS if is_crypto else PURGE_STOCK_BARS
    embargo = EMBARGO_CRYPTO_BARS if is_crypto else EMBARGO_STOCK_BARS

    for train_ids, test_id in paths:
        train_df, test_df = opt.apply_purge_embargo(
            df, fold_indices, train_ids, test_id, purge, embargo
        )
        for label, fold_df in [("oos", test_df), ("is", train_df)]:
            if len(fold_df) >= MIN_BARS_SIGNAL:
                fold = opt.simulator.precompute_fold_signals(
                    fold_df,
                    symbol,
                    is_crypto,
                    regime_map=regime_map,
                    vix_daily=vix_daily,
                    compute_portfolio_flags=compute_flags,
                )
                result[(symbol, test_id, label)] = fold
                total_signals += len(fold.signals)
                blocked += sum(1 for s in fold.signals if s.regime_blocked)

    return result, total_signals, blocked


def _simulate_fold_worker(args_tuple):
    """Worker: simulate all param combos for one fold.

    Top-level function required by Windows multiprocessing (must be picklable).
    Computes metrics inline to avoid sending large Trade objects back to parent.
    """
    fold_data, grid, portfolio_name = args_tuple

    from backtests.cpcv_parameter_optimizer import (
        _init_gpu,
        batch_simulate_portfolio,
        compute_fold_metrics,
    )

    # Each worker lazily initializes GPU if available.
    # The fused CUDA kernel eliminates the Python bar loop entirely.
    _init_gpu()
    trades_per_combo = batch_simulate_portfolio(fold_data, grid, portfolio_name, use_gpu=True)

    # Compute metrics inline (avoid sending Trade objects back via IPC)
    _N_METRICS = 11
    n_params = len(grid)
    arr = np.empty((n_params, _N_METRICS), dtype=np.float64)
    for i, trades in enumerate(trades_per_combo):
        fr = compute_fold_metrics(trades, 0)  # fold_id unused in metric calc
        arr[i] = (
            fr.sharpe,
            fr.profit_factor,
            fr.win_rate,
            fr.max_drawdown,
            fr.net_pnl,
            fr.trade_count,
            fr.sum_ret,
            fr.sum_ret_sq,
            fr.gross_profit,
            fr.gross_loss,
            fr.win_count,
        )
    return arr


# =============================================================================
# PORTFOLIO CPCV RUNNER
# =============================================================================


def run_portfolio_cpcv(
    portfolio_name: str,
    precomputed: dict,
    data: dict[str, tuple[pd.DataFrame, bool]],
    quick: bool = False,
    n_workers: int = 1,
) -> tuple[list[ParamResult], float]:
    """Run CPCV optimization for a single portfolio.

    Args:
        portfolio_name: Portfolio to optimize
        precomputed: Pre-computed fold data (shared across portfolios)
        data: Symbol data for aggregation
        quick: Use reduced parameter grid
        n_workers: Number of parallel workers for fold simulation

    Returns:
        (results, elapsed_seconds)
    """
    grid = get_grid(portfolio_name, quick=quick)
    n_params = len(grid)
    log.info(f"  {portfolio_name.upper()}: {n_params} parameter combinations, {n_workers} workers")

    start_time = time.time()

    # Phase 2: Batch simulate with portfolio-specific logic (PARALLEL)
    # MEMORY FIX v2: Store metrics as numpy arrays instead of FoldResult objects.
    _SHARPE, _PF, _WR, _DD, _PNL, _COUNT = range(6)
    batch_metrics: dict[tuple, np.ndarray] = {}
    total_folds = len(precomputed)

    fold_args = [(fold_data, grid, portfolio_name) for fold_data in precomputed.values()]
    fold_keys = list(precomputed.keys())

    with ProcessPoolExecutor(max_workers=n_workers) as pool:
        futures = {
            pool.submit(_simulate_fold_worker, a): k
            for a, k in zip(fold_args, fold_keys, strict=True)
        }
        done = 0
        for future in as_completed(futures):
            key = futures[future]
            try:
                batch_metrics[key] = future.result()
            except Exception as e:
                log.error(f"  Fold {key}: simulation failed: {e}")
            done += 1
            if done % 50 == 0 or done == total_folds:
                log.info(f"    Fold {done}/{total_folds}")

    # Phase 3: Aggregate by CPCV path (pool across symbols, then average paths)
    # This gives 5 path-level metrics instead of ~455 per-(symbol, fold) values.
    optimizer = CPCVParameterOptimizer(n_folds=N_FOLDS)
    paths = optimizer.get_cpcv_paths()
    symbols = list(data.keys())

    # Column indices for the expanded 11-column metrics array
    _SUM_RET = 6
    _SUM_RET_SQ = 7
    _GROSS_WIN = 8
    _GROSS_LOSS = 9
    _WIN_COUNT = 10

    results = []
    for param_idx in range(n_params):
        # Pool sufficient stats per CPCV path (5 paths total)
        path_oos_sharpes = []
        path_oos_pfs = []
        path_oos_wrs = []
        path_oos_dds = []
        path_oos_pnls = []
        path_is_sharpes = []
        total_oos_trades = 0

        for _, test_fold_id in paths:
            # Accumulate across all symbols for this OOS path
            p_sum_ret = 0.0
            p_sum_ret_sq = 0.0
            p_gross_win = 0.0
            p_gross_loss = 0.0
            p_win_count = 0
            p_count = 0
            p_pnl = 0.0
            p_dd_sum = 0.0
            p_dd_n = 0

            for symbol in symbols:
                oos_key = (symbol, test_fold_id, "oos")
                if oos_key in batch_metrics:
                    row = batch_metrics[oos_key][param_idx]
                    n = int(row[_COUNT])
                    if n > 0:
                        p_sum_ret += row[_SUM_RET]
                        p_sum_ret_sq += row[_SUM_RET_SQ]
                        p_gross_win += row[_GROSS_WIN]
                        p_gross_loss += row[_GROSS_LOSS]
                        p_win_count += int(row[_WIN_COUNT])
                        p_count += n
                        p_pnl += row[_PNL]
                        p_dd_sum += row[_DD]
                        p_dd_n += 1

            if p_count >= 2:
                mean_r = p_sum_ret / p_count
                var_r = (p_sum_ret_sq - p_count * mean_r * mean_r) / (p_count - 1)
                std_r = np.sqrt(max(var_r, 0.0))
                path_sharpe = mean_r / std_r if std_r > 0 else 0.0
            elif p_count == 1:
                path_sharpe = 0.0  # Can't compute std with 1 trade
            else:
                continue  # Skip empty paths

            path_oos_sharpes.append(path_sharpe)
            path_oos_pfs.append(
                p_gross_win / p_gross_loss
                if p_gross_loss > 0
                else (2.0 if p_gross_win > 0 else 0.0)
            )
            path_oos_wrs.append(p_win_count / p_count * 100 if p_count > 0 else 0.0)
            path_oos_dds.append(p_dd_sum / p_dd_n if p_dd_n > 0 else 0.0)
            path_oos_pnls.append(p_pnl)
            total_oos_trades += p_count

            # IS path: same pooling
            is_sum_ret = 0.0
            is_sum_ret_sq = 0.0
            is_count = 0
            for symbol in symbols:
                is_key = (symbol, test_fold_id, "is")
                if is_key in batch_metrics:
                    row = batch_metrics[is_key][param_idx]
                    n = int(row[_COUNT])
                    if n > 0:
                        is_sum_ret += row[_SUM_RET]
                        is_sum_ret_sq += row[_SUM_RET_SQ]
                        is_count += n

            if is_count >= 2:
                is_mean = is_sum_ret / is_count
                is_var = (is_sum_ret_sq - is_count * is_mean * is_mean) / (is_count - 1)
                is_std = np.sqrt(max(is_var, 0.0))
                path_is_sharpes.append(is_mean / is_std if is_std > 0 else 0.0)

        result = ParamResult(params=grid[param_idx], asset_class=portfolio_name)

        if path_oos_sharpes:
            result.oos_sharpe = float(np.mean(path_oos_sharpes))
            result.oos_sharpe_std = (
                float(np.std(path_oos_sharpes)) if len(path_oos_sharpes) > 1 else 0.0
            )
            result.oos_pf = float(np.mean(path_oos_pfs))
            result.oos_wr = float(np.mean(path_oos_wrs))
            result.oos_max_dd = float(np.mean(path_oos_dds))
            result.oos_total_trades = total_oos_trades
            result.oos_net_pnl = sum(path_oos_pnls)
            # Store path-level FoldResults for consistency (net_pnl-based)
            result.fold_results = [
                FoldResult(fold_id=i, net_pnl=pnl, sharpe=s)
                for i, (pnl, s) in enumerate(zip(path_oos_pnls, path_oos_sharpes, strict=False))
            ]

        if path_is_sharpes:
            result.is_sharpe = float(np.mean(path_is_sharpes))

        # Overfitting detection (trade-count-adjusted threshold)
        # With few OOS trades, Sharpe is noisy — require stronger evidence.
        # Threshold: 2.0 at N>=50 trades, scales to 3.0 at N=0 trades.
        adaptive_threshold = 2.0 + max(0, (50 - total_oos_trades) * 0.02)

        if result.oos_sharpe > 0 and result.is_sharpe > 0:
            result.overfitting_ratio = result.is_sharpe / result.oos_sharpe
            result.is_overfit = result.overfitting_ratio > adaptive_threshold
        elif result.is_sharpe > 0 and result.oos_sharpe <= 0:
            result.overfitting_ratio = float("inf")
            result.is_overfit = True
        elif result.is_sharpe <= 0 and result.oos_sharpe <= 0:
            # Both negative: if IS less negative, it overfitted to noise
            if result.oos_sharpe < 0 and result.is_sharpe < 0:
                result.overfitting_ratio = abs(result.is_sharpe / result.oos_sharpe)
                result.is_overfit = result.overfitting_ratio < 0.5  # IS much less bad
            else:
                result.overfitting_ratio = 1.0
                result.is_overfit = False
        else:
            # IS <= 0, OOS > 0: underperformance in-sample (rare, not overfit)
            result.overfitting_ratio = 0.0
            result.is_overfit = False

        # Skip combos with too few OOS trades (unreliable metrics)
        if total_oos_trades < 10:
            result.is_overfit = True  # Flag as unreliable

        results.append(result)

    del batch_metrics
    gc.collect()

    elapsed = time.time() - start_time
    return results, elapsed


# =============================================================================
# RESULTS OUTPUT
# =============================================================================


def save_portfolio_results(portfolio_name: str, results: list[ParamResult], grid_size: int) -> Path:
    """Save single portfolio CPCV results to JSON."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    date_str = datetime.now(tz=UTC).strftime("%Y-%m-%d")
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
                    "net_pnl": round(r.oos_net_pnl, 2),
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
        "optimization_date": datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M"),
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


def print_portfolio_results(portfolio_name: str, results: list[ParamResult], top_n: int = 10):
    """Print ranked table for one portfolio."""
    sorted_r = sorted(results, key=lambda r: r.oos_sharpe, reverse=True)

    print()
    print("=" * 150)
    print(f"  {portfolio_name.upper()} — CPCV Results ({len(results)} combinations)")
    print("=" * 150)
    print(
        f"{'Rank':>4} | {'OOS Sharpe':>10} | {'OOS PF':>6} | {'WR%':>5} | {'MaxDD':>6} | "
        f"{'Net PnL':>8} | {'Trades':>6} | {'IS/OOS':>6} | {'Fit':>4} | Parameters"
    )
    print("-" * 150)

    for i, r in enumerate(sorted_r[:top_n]):
        if r.is_overfit:
            fit_flag = "OFIT"
        elif r.consistency >= 0.6:
            fit_flag = "GOOD"
        elif r.consistency < 0.4:
            fit_flag = "WEAK"
        else:
            fit_flag = "OK"
        params_str = repr(r.params) if hasattr(r.params, "__repr__") else str(r.params)
        # Truncate params string (80 chars to show ER fields)
        if len(params_str) > 80:
            params_str = params_str[:77] + "..."
        print(
            f"{i + 1:>4} | {r.oos_sharpe:>10.3f} | {r.oos_pf:>6.2f} | {r.oos_wr:>4.1f}% | "
            f"{r.oos_max_dd:>5.1f}% | {r.oos_net_pnl:>8.0f} | {r.oos_total_trades:>6} | "
            f"{r.overfitting_ratio:>6.2f} | {fit_flag:>4} | {params_str}"
        )

    print("-" * 150)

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
# BOOTSTRAP CONFIDENCE INTERVALS
# =============================================================================


def _bootstrap_sharpe_ci(
    path_sharpes: list[float], n_bootstrap: int = 1000, ci: float = 0.95
) -> tuple[float, float]:
    """Compute bootstrap confidence interval for mean of path-level Sharpes.

    Resamples the N path-level Sharpe ratios with replacement to estimate
    the distribution of the mean Sharpe. Returns (lower, upper) bounds
    at the specified confidence level.

    Args:
        path_sharpes: List of per-path OOS Sharpe ratios (typically 5 values).
        n_bootstrap: Number of bootstrap resamples.
        ci: Confidence level (default 0.95 = 95% CI).

    Returns:
        (lower_bound, upper_bound) of the CI. Returns (0.0, 0.0) if <2 paths.
    """
    n = len(path_sharpes)
    if n < 2:
        return (0.0, 0.0)

    rng = np.random.default_rng(42)  # Fixed seed for reproducibility
    arr = np.array(path_sharpes)
    boot_means = np.empty(n_bootstrap)
    for i in range(n_bootstrap):
        sample = rng.choice(arr, size=n, replace=True)
        boot_means[i] = sample.mean()

    alpha = (1 - ci) / 2
    lower = float(np.percentile(boot_means, alpha * 100))
    upper = float(np.percentile(boot_means, (1 - alpha) * 100))
    return (lower, upper)


# =============================================================================
# COMPARISON REPORT
# =============================================================================


def generate_comparison_report(
    all_results: dict[str, list[ParamResult]],
    n_symbols: int = 0,
) -> Path:
    """Generate markdown comparison report across all portfolios."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    date_str = datetime.now(tz=UTC).strftime("%Y-%m-%d")
    report_path = RESULTS_DIR / f"comparison_{date_str}.md"

    sym_str = f"{n_symbols} symbols" if n_symbols > 0 else "N symbols"
    lines = [
        "# Multi-Portfolio CPCV Comparison Report",
        f"**Date**: {datetime.now(tz=UTC).strftime('%Y-%m-%d %H:%M')}",
        "**Method**: CPCV 5-fold (Combinatorial Purged Cross-Validation)",
        f"**Data**: {sym_str}, {DATA_MONTHS} months",
        "",
        "## Portfolio Comparison",
        "",
        "| Portfolio | Grid | OOS Sharpe | OOS PF | WR% | MaxDD% | Net PnL | Trades | IS/OOS | Consistency | Status |",
        "|-----------|------|-----------|--------|-----|--------|---------|--------|--------|-------------|--------|",
    ]

    best_per_portfolio = {}
    for name in PORTFOLIO_NAMES:
        results = all_results.get(name, [])
        if not results:
            lines.append(f"| {name.upper()} | - | - | - | - | - | - | - | - | NO DATA |")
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
            if best.is_overfit:
                status = "OVERFIT"
            elif best.consistency >= 0.6:
                status = "ROBUST"
            elif best.consistency < 0.4:
                status = "WEAK"
            else:
                status = "OK"
            lines.append(
                f"| **{name.upper()}** | {len(results)} | "
                f"{best.oos_sharpe:.3f} | {best.oos_pf:.2f} | "
                f"{best.oos_wr:.1f} | {best.oos_max_dd:.1f} | "
                f"${best.oos_net_pnl:,.0f} | "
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
            lines.append(f"  {best.params!r}")
        lines.append("```")
        lines.append("")

    # Bootstrap confidence intervals for OOS Sharpe
    lines.extend(["## OOS Sharpe — Bootstrap 95% Confidence Intervals", ""])
    lines.append("| Portfolio | OOS Sharpe | 95% CI Lower | 95% CI Upper | Significant? |")
    lines.append("|-----------|-----------|-------------|-------------|--------------|")
    for name, best in best_per_portfolio.items():
        # Extract path-level Sharpes from fold_results
        if hasattr(best, "fold_results") and best.fold_results:
            path_sharpes = [fr.sharpe for fr in best.fold_results]
        else:
            path_sharpes = []

        if len(path_sharpes) >= 2:
            ci_lo, ci_hi = _bootstrap_sharpe_ci(path_sharpes)
            sig = "YES" if ci_lo > 0 else "NO"
            lines.append(
                f"| **{name.upper()}** | {best.oos_sharpe:.3f} | "
                f"{ci_lo:.3f} | {ci_hi:.3f} | {sig} |"
            )
        else:
            lines.append(f"| **{name.upper()}** | {best.oos_sharpe:.3f} | N/A | N/A | N/A |")

    # Per-path trade counts
    lines.extend(["", "## Per-Path Trade Counts (Best Robust Parameters)", ""])
    for name, best in best_per_portfolio.items():
        if hasattr(best, "fold_results") and best.fold_results:
            counts = [
                f"Path {fr.fold_id}: {int(fr.net_pnl):+d}$ ({fr.sharpe:.2f} Sharpe)"
                for fr in best.fold_results
            ]
            lines.append(f"- **{name.upper()}**: {', '.join(counts)}")
        else:
            lines.append(f"- **{name.upper()}**: No per-path data available")

    # Overfitting analysis
    lines.extend(["", "## Overfitting Analysis", ""])
    for name in PORTFOLIO_NAMES:
        results = all_results.get(name, [])
        if not results:
            continue
        overfit_count = sum(1 for r in results if r.is_overfit)
        total = len(results)
        pct = overfit_count / total * 100 if total > 0 else 0
        lines.append(f"- **{name.upper()}**: {overfit_count}/{total} ({pct:.0f}%) overfit")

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
            f"Generated by `cpcv_multi_portfolio.py` on {datetime.now(tz=UTC).strftime('%Y-%m-%d %H:%M')}",
        ]
    )

    report_path.write_text("\n".join(lines), encoding="utf-8")
    log.info(f"Comparison report saved: {report_path}")
    return report_path


# =============================================================================
# STAGED CPCV (Unified Engine — production-accurate cross-symbol simulation)
# =============================================================================

# Markets to optimize in order (most impactful first)
STAGED_MARKETS = [
    "us_stock",
    "european",
    "futures",
    "forex",
    "cfd",
    "leveraged",
]


def _staged_precompute_worker(args_tuple):
    """Worker: precompute SymbolData for one symbol.

    Top-level function for Windows multiprocessing (must be picklable).
    Creates a UnifiedSignalScorer per worker, using per-market optimized
    indicator params when available (from indicator_optimizer.py Step 1).
    """
    # Support 5-tuple (legacy), 6-tuple (signal_every_n), 7-tuple (+indicator_params)
    if len(args_tuple) == 7:
        symbol, df, is_crypto_flag, interval, category, signal_every_n, indicator_params = (
            args_tuple
        )
    elif len(args_tuple) == 6:
        symbol, df, is_crypto_flag, interval, category, signal_every_n = args_tuple
        indicator_params = None
    else:
        symbol, df, is_crypto_flag, interval, category = args_tuple
        signal_every_n = 1  # Default: every bar (original behavior)
        indicator_params = None

    import numpy as np

    from backtests.unified_engine import SymbolData
    from src.indicators.core import atr as calculate_atr
    from src.signals.unified_scorer import UnifiedSignalScorer

    if df is None or len(df) < 60:
        return None

    # Column normalization
    close_col = "close" if "close" in df.columns else "Close"
    high_col = "high" if "high" in df.columns else "High"
    low_col = "low" if "low" in df.columns else "Low"
    vol_col = "volume" if "volume" in df.columns else "Volume"

    atr_values = calculate_atr(df[high_col].values, df[low_col].values, df[close_col].values, 14)

    # Normalize timestamps to naive UTC
    if hasattr(df.index, "tz") and df.index.tz is not None:
        idx = df.index.tz_convert("UTC").tz_localize(None)
    else:
        idx = df.index
    timestamps = [ts.to_pydatetime() for ts in idx]

    # Generate signals — use market-specific scorer (matches production scanner)
    _scan_ac = AssetClass.for_symbol(symbol)
    if _scan_ac == AssetClass.FOREX:
        from src.signals.forex_scorer import ForexScorer

        scorer = ForexScorer(**(indicator_params or {}))
    elif _scan_ac == AssetClass.CFD_INDEX:
        from src.signals.cfd_scorer import CfdIndexScorer

        scorer = CfdIndexScorer(**(indicator_params or {}))
    elif indicator_params:
        scorer = UnifiedSignalScorer.from_params(indicator_params)
    else:
        scorer = UnifiedSignalScorer()
    signals: dict[int, dict] = {}

    for i in range(50, len(df)):
        if signal_every_n > 1 and (i - 50) % signal_every_n != 0:
            continue
        df_slice = df.iloc[: i + 1]
        try:
            unified_signal = scorer.generate_signal(df_slice, symbol)
        except Exception:
            continue

        if unified_signal is None or unified_signal.score == 0:
            continue

        price = float(df[close_col].iloc[i])
        atr_val = (
            float(atr_values[i])
            if i < len(atr_values) and not np.isnan(atr_values[i])
            else float(df[high_col].iloc[i] - df[low_col].iloc[i])
        )
        if price <= 0 or atr_val <= 0:
            continue

        sig_stop = getattr(unified_signal, "stop_loss", 0)
        if sig_stop and sig_stop > 0 and atr_val > 0:
            stop_atr_mult = abs(sig_stop - price) / atr_val
        else:
            stop_atr_mult = 2.0

        direction = "long" if unified_signal.score > 0 else "short"
        risk_reward = getattr(unified_signal, "risk_reward", 0)
        if not risk_reward or risk_reward <= 0:
            risk_reward = 1.5

        signals[i] = {
            "score": unified_signal.score,
            "entry_quality": unified_signal.entry_quality,
            "direction": direction,
            "efficiency_ratio": getattr(unified_signal, "efficiency_ratio", 0.5),
            "risk_reward": risk_reward,
            "vix_level": 20.0,
            "stop_atr_mult": stop_atr_mult,
            "calendar_blocked": False,
        }

    if not signals:
        return None

    # FX rate: international stocks return local currency from Yahoo
    fx_rate = 1.0
    if not is_crypto_flag:
        try:
            from src.core.symbol_registry import get_fx_rate

            fx_rate = get_fx_rate(symbol)
        except Exception:
            fx_rate = 1.0

    return SymbolData(
        symbol=symbol,
        interval=interval,
        category=category,
        timestamps=timestamps,
        closes=df[close_col].values.astype(np.float64),
        highs=df[high_col].values.astype(np.float64),
        lows=df[low_col].values.astype(np.float64),
        atr_values=atr_values,
        volumes=df[vol_col].values.astype(np.float64)
        if vol_col in df.columns
        else np.zeros(len(df)),
        fx_rate=fx_rate,
        signals=signals,
        is_crypto=is_crypto_flag,
    )


def create_calendar_folds(symbol_data_list: list, n_folds: int) -> list[tuple[datetime, datetime]]:
    """Create N equal-duration time windows covering the full data period.

    All symbols share the same fold boundaries (calendar-time, not bar-index).
    """
    min_ts = min(sd.timestamps[0] for sd in symbol_data_list if sd.timestamps)
    max_ts = max(sd.timestamps[-1] for sd in symbol_data_list if sd.timestamps)
    duration = (max_ts - min_ts) / n_folds
    return [(min_ts + i * duration, min_ts + (i + 1) * duration) for i in range(n_folds)]


def _filter_symbol_data_to_window(sym_data, start: datetime, end: datetime):
    """Subset SymbolData to bars within [start, end).

    Returns a new SymbolData with contiguous arrays and re-indexed signals.
    """
    import numpy as np

    from backtests.unified_engine import SymbolData

    # Find bar indices in range
    indices = [i for i, ts in enumerate(sym_data.timestamps) if start <= ts < end]
    if not indices:
        return None

    first_idx = indices[0]
    last_idx = indices[-1] + 1  # exclusive

    # Re-map signal indices
    new_signals = {}
    for old_idx, sig in sym_data.signals.items():
        if first_idx <= old_idx < last_idx:
            new_signals[old_idx - first_idx] = sig

    return SymbolData(
        symbol=sym_data.symbol,
        interval=sym_data.interval,
        category=sym_data.category,
        timestamps=sym_data.timestamps[first_idx:last_idx],
        closes=np.array(sym_data.closes[first_idx:last_idx]),
        highs=np.array(sym_data.highs[first_idx:last_idx]),
        lows=np.array(sym_data.lows[first_idx:last_idx]),
        atr_values=np.array(sym_data.atr_values[first_idx:last_idx]),
        volumes=np.array(sym_data.volumes[first_idx:last_idx]),
        fx_rate=sym_data.fx_rate,
        signals=new_signals,
        is_crypto=sym_data.is_crypto,
    )


def _staged_fold_worker(args_tuple):
    """Worker: simulate one fold for all parameter combos.

    Top-level function for Windows multiprocessing.
    Returns list of (Sharpe, net_pnl, trade_count) per combo.
    """
    fold_symbol_data_pkl, combos_pkl, market, portfolio_name, base_config_pkl = args_tuple

    import pickle

    import numpy as np

    from backtests.unified_engine import UnifiedSimulator

    fold_symbol_data = pickle.loads(fold_symbol_data_pkl)
    combos = pickle.loads(combos_pkl)
    base_config = pickle.loads(base_config_pkl)

    simulator = UnifiedSimulator()
    results = []

    for combo in combos:
        test_config = base_config.with_market_override(market, combo)
        trades = simulator.simulate(fold_symbol_data, test_config, portfolio_name)

        # Compute metrics inline
        if len(trades) < 2:
            results.append((0.0, 0.0, len(trades)))
            continue

        returns = [t.pnl_pct / 100 for t in trades if t.pnl_pct is not None]
        if len(returns) < 2:
            results.append((0.0, 0.0, len(trades)))
            continue

        arr = np.array(returns)
        mean_r = arr.mean()
        std_r = arr.std(ddof=1)
        sharpe = float(mean_r / std_r) if std_r > 0 else 0.0
        net_pnl = sum(t.pnl for t in trades)
        results.append((sharpe, net_pnl, len(trades)))

    return results


def run_staged_cpcv(
    portfolio_name: str,
    symbol_data_list: list,
    n_folds: int = 5,
    n_workers: int = 1,
    quick: bool = False,
) -> dict:
    """Run staged per-market CPCV optimization using the unified engine.

    Coordinate descent: optimize one market at a time, fixing the rest at
    production defaults (or previously optimized values for earlier markets).

    Uses simulate_batch() for timeline caching (build timeline once per fold,
    reuse across all parameter combos). Adds early termination: after 2 folds,
    combos with avg Sharpe < -0.5 are pruned from remaining folds.

    Args:
        portfolio_name: Portfolio to optimize.
        symbol_data_list: Precomputed SymbolData for all symbols.
        n_folds: Number of calendar-time folds.
        n_workers: Unused (kept for API compatibility). All runs sequential.
        quick: Use minimal grids (~16 combos per market).

    Returns:
        Dict with best_config, per-market best params, and metrics.
    """
    from backtests.market_params import (
        GlobalParamGrid,
        SimConfig,
        build_market_grid,
    )
    from backtests.unified_engine import UnifiedSimulator

    _ = n_workers  # Sequential only — parallel caused OOM from SymbolData pickling

    # Initialize with production defaults
    best_config = SimConfig.from_production(portfolio_name)

    # Create calendar-time folds
    folds = create_calendar_folds(symbol_data_list, n_folds)
    log.info(
        f"  Calendar folds: {n_folds} folds, "
        f"{folds[0][0].strftime('%Y-%m-%d')} to {folds[-1][1].strftime('%Y-%m-%d')}"
    )

    # Precompute fold subsets (shared across all market stages)
    fold_data_list: list[list] = []
    for fold_start, fold_end in folds:
        fold_symbols = []
        for sd in symbol_data_list:
            filtered = _filter_symbol_data_to_window(sd, fold_start, fold_end)
            if filtered and len(filtered.timestamps) >= 20:
                fold_symbols.append(filtered)
        fold_data_list.append(fold_symbols)
        log.info(
            f"    Fold {len(fold_data_list)}: "
            f"{fold_start.strftime('%Y-%m-%d')} to {fold_end.strftime('%Y-%m-%d')}, "
            f"{len(fold_symbols)} symbols"
        )

    market_results = {}
    simulator = UnifiedSimulator()

    # Early termination threshold: combos worse than this after 2 folds are pruned
    PRUNE_THRESHOLD = -0.5
    PRUNE_AFTER_FOLDS = 2

    for market in STAGED_MARKETS:
        grid = build_market_grid(market, portfolio_name, staged=True)

        if quick:
            grid.min_rr = grid.min_rr[:2]
            grid.stop_atr_minimum = grid.stop_atr_minimum[:2]

        base_params = best_config.get_params_by_name(market)
        combos = grid.enumerate(base_params)
        n_combos = len(combos)

        if n_combos <= 1:
            log.info(f"  {market}: skipping (only {n_combos} combos)")
            continue

        log.info(f"  {market}: {n_combos} combos x {n_folds} folds = {n_combos * n_folds} runs")
        stage_start = time.time()

        # Build all SimConfig variants for this market
        test_configs = [best_config.with_market_override(market, combo) for combo in combos]

        # Track per-combo results across folds: combo_idx -> list of (sharpe, pnl, tc)
        combo_fold_results: list[list[tuple[float, float, int]]] = [[] for _ in range(n_combos)]
        # Active combos (not pruned by early termination)
        active_mask = [True] * n_combos
        total_pruned = 0

        for fold_idx, fold_data in enumerate(fold_data_list):
            # Filter to only active configs for this fold
            active_indices = [i for i in range(n_combos) if active_mask[i]]
            active_configs = [test_configs[i] for i in active_indices]

            if not active_configs:
                break

            # simulate_batch: builds timeline once, runs all active configs
            fold_results = simulator.simulate_batch(fold_data, active_configs, portfolio_name)

            # Store results back into combo_fold_results
            for result_idx, combo_idx in enumerate(active_indices):
                combo_fold_results[combo_idx].append(fold_results[result_idx])

            # Early termination: after PRUNE_AFTER_FOLDS folds, prune bad combos
            if fold_idx + 1 == PRUNE_AFTER_FOLDS and fold_idx + 1 < n_folds:
                for i in range(n_combos):
                    if not active_mask[i]:
                        continue
                    results_so_far = combo_fold_results[i]
                    if len(results_so_far) >= PRUNE_AFTER_FOLDS:
                        avg_sharpe = np.mean([r[0] for r in results_so_far])
                        if avg_sharpe < PRUNE_THRESHOLD:
                            active_mask[i] = False
                            total_pruned += 1

                if total_pruned > 0:
                    remaining = sum(active_mask)
                    log.info(
                        f"    Pruned {total_pruned}/{n_combos} combos "
                        f"(Sharpe < {PRUNE_THRESHOLD} after {PRUNE_AFTER_FOLDS} folds), "
                        f"{remaining} remaining"
                    )

            elapsed_fold = time.time() - stage_start
            _n_active = sum(active_mask)
            log.info(
                f"    Fold {fold_idx + 1}/{n_folds}: {len(active_configs)} configs, "
                f"{elapsed_fold:.0f}s elapsed"
            )

        # Aggregate: average OOS Sharpe across folds per combo
        combo_avg_sharpes = []
        for combo_idx in range(n_combos):
            results = combo_fold_results[combo_idx]
            if not results:
                combo_avg_sharpes.append((0.0, 0, combo_idx))
                continue
            sharpes = [r[0] for r in results]
            total_trades = sum(r[2] for r in results)
            avg = float(np.mean(sharpes))
            combo_avg_sharpes.append((avg, total_trades, combo_idx))

        # Select best combo by average Sharpe (with minimum trade count)
        combo_avg_sharpes.sort(key=lambda x: x[0], reverse=True)
        best_sharpe, best_trades, best_idx = 0.0, 0, 0
        for avg_s, trades, idx in combo_avg_sharpes:
            if trades >= max(5, n_folds):
                best_sharpe = avg_s
                best_trades = trades
                best_idx = idx
                break

        # Apply best combo
        best_combo = combos[best_idx]
        best_config = best_config.with_market_override(market, best_combo)

        elapsed = time.time() - stage_start
        market_results[market] = {
            "best_sharpe": best_sharpe,
            "total_trades": best_trades,
            "n_combos": n_combos,
            "pruned": total_pruned,
            "elapsed": elapsed,
            "best_params": best_combo,
        }
        log.info(
            f"    {market}: Sharpe={best_sharpe:.3f} "
            f"({best_trades} trades, {total_pruned} pruned, {elapsed:.0f}s)"
        )

    # Global params optimization (using simulate_batch for timeline caching)
    global_grid = GlobalParamGrid()
    global_combos = global_grid.enumerate(best_config)
    if len(global_combos) > 1:
        log.info(f"  global: {len(global_combos)} combos x {n_folds} folds")
        global_start = time.time()

        # Run global stage across all folds using simulate_batch
        global_fold_results: list[list[tuple[float, float, int]]] = [
            [] for _ in range(len(global_combos))
        ]
        for _fold_idx, fold_data in enumerate(fold_data_list):
            fold_results = simulator.simulate_batch(fold_data, global_combos, portfolio_name)
            for combo_idx, result in enumerate(fold_results):
                global_fold_results[combo_idx].append(result)

        # Aggregate: average Sharpe across folds
        global_avg_sharpes = []
        for _combo_idx, results in enumerate(global_fold_results):
            sharpes = [r[0] for r in results]
            avg = float(np.mean(sharpes)) if sharpes else 0.0
            global_avg_sharpes.append(avg)

        best_global_idx = int(np.argmax(global_avg_sharpes))
        best_config = global_combos[best_global_idx]
        log.info(
            f"    global: Sharpe={global_avg_sharpes[best_global_idx]:.3f} "
            f"({time.time() - global_start:.0f}s)"
        )
        market_results["global"] = {
            "best_sharpe": global_avg_sharpes[best_global_idx],
            "n_combos": len(global_combos),
            "elapsed": time.time() - global_start,
        }

    return {
        "best_config": best_config,
        "market_results": market_results,
        "portfolio": portfolio_name,
    }


def _get_category_for_symbol(symbol: str) -> str:
    """Determine category for staged CPCV symbol data.

    v3.132.14: migrated to AssetClass dispatch. Note the output category
    strings differ slightly from AssetClass.market_category -- CPCV uses
    "cfd_index" (not "cfd") and "us_stock" (same). A dedicated dispatch
    keeps the CPCV category namespace stable.
    """
    return {
        AssetClass.CRYPTO: "crypto",
        AssetClass.CRYPTO_FUTURES: "crypto",
        AssetClass.FUTURES: "futures",
        AssetClass.FOREX: "forex",
        AssetClass.CFD_INDEX: "cfd_index",
        AssetClass.EUROPEAN_STOCK: "european",
        AssetClass.ASIAN_STOCK: "asian",
        AssetClass.EMERGING_STOCK: "emerging",
        AssetClass.LEVERAGED_ETF: "us_stock",
        AssetClass.US_STOCK: "us_stock",
    }.get(AssetClass.for_symbol(symbol), "us_stock")


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="Multi-Portfolio CPCV Optimizer — Find optimal parameters for all 5 portfolios"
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
    parser.add_argument(
        "--workers",
        "-w",
        type=int,
        default=0,
        help="Number of parallel workers (0=auto: cpu_count - 2)",
    )
    parser.add_argument(
        "--skip-download",
        action="store_true",
        help="Skip Phase 0, load cached OHLCV data from previous run",
    )
    parser.add_argument(
        "--skip-precompute",
        action="store_true",
        help="Skip Phase 1, load cached precomputed signals from previous run",
    )
    parser.add_argument(
        "--skip-crypto",
        action="store_true",
        help="Exclude crypto symbols (saves ~54 min when max_crypto=0)",
    )
    parser.add_argument(
        "--staged",
        action="store_true",
        help="Use unified engine for production-accurate cross-symbol CPCV "
        "(staged per-market optimization, ~25 min total)",
    )
    parser.add_argument(
        "--signal-every-n",
        type=int,
        default=6,
        help="Generate signals every Nth bar during precompute (default: 6). "
        "Set to 1 for full production parity (6x slower precompute, more trades).",
    )
    args = parser.parse_args()

    n_workers = args.workers if args.workers > 0 else max(1, (os.cpu_count() or 4) - 2)

    # Configure signal frequency for both standard and staged precomputation
    if args.signal_every_n != 6:
        set_signal_every_n(args.signal_every_n)
        log.info(f"Signal frequency override: every {args.signal_every_n} bars")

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
            print(f"  ERROR: Unknown portfolio '{args.portfolio}'. Valid: {PORTFOLIO_NAMES}")
            return
        portfolios = [name]
    else:
        portfolios = PORTFOLIO_NAMES

    # Show info
    print(f"\n  Portfolios: {', '.join(p.upper() for p in portfolios)}")
    if args.staged:
        from backtests.market_params import build_market_grid

        print("  Mode: STAGED (unified engine, per-market optimization)")
        for market in STAGED_MARKETS:
            grid = build_market_grid(market, portfolios[0], staged=True)
            print(f"    {market}: {grid.total_combos} combos")
    else:
        grid_sizes = get_all_grid_sizes(quick=args.quick)
        total_combos = sum(grid_sizes[p] for p in portfolios)
        print(f"  Mode: {'quick' if args.quick else 'full'}")
        for p in portfolios:
            print(f"    {p.upper()}: {grid_sizes[p]:,} combos")
        print(f"  Total: {total_combos:,} parameter combinations")
        has_gpu = _init_gpu()
        gpu_status = "GPU (CuPy)" if has_gpu else "CPU (numpy)"
        print(f"  Acceleration: {gpu_status}")
    print(f"  Workers: {n_workers} (of {os.cpu_count()} cores)")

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
        report_path = RESULTS_DIR / f"comparison_{datetime.now(tz=UTC).strftime('%Y-%m-%d')}.md"
        print(f"\n  Report would be at: {report_path}")
        return

    # Phase 0: Download data (or load from cache)
    print("\n--- Phase 0: Downloading Data ---")
    phase0_start = time.time()

    if args.skip_download and CACHE_PHASE0.exists():
        cache_mtime = datetime.fromtimestamp(CACHE_PHASE0.stat().st_mtime, tz=UTC)
        cache_age = datetime.now(tz=UTC) - cache_mtime
        hours_ago = cache_age.total_seconds() / 3600
        log.info(
            f"Loading cached Phase 0 data from {cache_mtime.strftime('%Y-%m-%d %H:%M')} "
            f"({hours_ago:.1f}h ago)"
        )
        try:
            with open(CACHE_PHASE0, "rb") as f:
                data, regime_map, vix_daily = pickle.load(f)
            log.info(f"Loaded {len(data)} symbols from cache")
        except (pickle.UnpicklingError, EOFError, Exception) as e:
            log.error(f"Cache file corrupt: {CACHE_PHASE0}: {e}")
            CACHE_PHASE0.unlink(missing_ok=True)
            args.skip_download = False  # Fall through to download
    elif args.skip_download:
        log.warning(f"Cache not found at {CACHE_PHASE0}, falling back to download")
        args.skip_download = False  # Fall through to download

    if not args.skip_download:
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

        # Save cache for future --skip-download runs
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        with open(CACHE_PHASE0, "wb") as f:
            pickle.dump((data, regime_map, vix_daily), f, protocol=pickle.HIGHEST_PROTOCOL)
        log.info(f"Phase 0 cache saved: {CACHE_PHASE0}")

    phase0_time = time.time() - phase0_start
    log.info(f"Phase 0 complete: {phase0_time:.0f}s")

    # Optional: remove crypto symbols to save time when max_crypto=0
    if args.skip_crypto:
        crypto_syms = [s for s, (_, ic) in data.items() if ic]
        for s in crypto_syms:
            del data[s]
        log.info(f"--skip-crypto: removed {len(crypto_syms)} crypto symbols")

    # =========================================================================
    # STAGED MODE: unified engine with per-market optimization
    # =========================================================================
    if args.staged:
        print("\n--- STAGED MODE: Unified Engine (production-accurate) ---")

        # Phase 1-S: Precompute SymbolData for all symbols
        phase1s_start = time.time()
        phase1s_workers = min(n_workers, 8)
        print(f"\n--- Phase 1-S: Precomputing SymbolData ({phase1s_workers} workers) ---")

        staged_cache = RESULTS_DIR / "cache_staged_phase1.pkl"

        if args.skip_precompute and staged_cache.exists():
            log.info("Loading cached staged SymbolData...")
            try:
                with open(staged_cache, "rb") as f:
                    all_symbol_data = pickle.load(f)
                log.info(f"Loaded {len(all_symbol_data)} symbols from staged cache")
            except (pickle.UnpicklingError, EOFError, Exception) as e:
                log.error(f"Cache file corrupt: {staged_cache}: {e}")
                staged_cache.unlink(missing_ok=True)
                args.skip_precompute = False  # Fall through to precompute
        if not (args.skip_precompute and staged_cache.exists()):
            args_list = [
                (
                    sym,
                    df,
                    is_crypto_flag,
                    info_dict.get("interval", "1h" if not is_crypto_flag else "4h"),
                    _get_category_for_symbol(sym),
                )
                for sym, (df, is_crypto_flag) in data.items()
                for info_dict in [{}]  # Dummy to get interval from universe
            ]

            # Re-derive interval from universe info if available
            universe_info = load_symbol_universe()
            args_list = []
            staged_signal_n = args.signal_every_n

            # Load per-market optimized indicator params (from Step 1)
            from src.core.trading_config import TradingConfig

            _config = TradingConfig.from_config_yaml()
            for sym, (df, is_crypto_flag) in data.items():
                info = universe_info.get(sym, {})
                interval = info.get("interval", "4h" if is_crypto_flag else "1h")
                category = _get_category_for_symbol(sym)
                market = get_market_group(sym)
                indicator_params = _config.get_indicator_params(market)
                args_list.append(
                    (sym, df, is_crypto_flag, interval, category, staged_signal_n, indicator_params)
                )

            all_symbol_data = []
            completed = 0
            BATCH_SIZE = 30
            for batch_start in range(0, len(args_list), BATCH_SIZE):
                batch = args_list[batch_start : batch_start + BATCH_SIZE]
                with ProcessPoolExecutor(max_workers=phase1s_workers) as pool:
                    future_map = {pool.submit(_staged_precompute_worker, a): a[0] for a in batch}
                    for future in as_completed(future_map):
                        sym = future_map[future]
                        try:
                            result = future.result()
                            if result is not None:
                                all_symbol_data.append(result)
                            completed += 1
                            if completed % 20 == 0:
                                log.info(f"  [{completed}/{len(args_list)}] symbols precomputed")
                        except Exception as e:
                            completed += 1
                            log.error(f"  {sym}: precompute failed: {e}")

            # Save cache
            RESULTS_DIR.mkdir(parents=True, exist_ok=True)
            with open(staged_cache, "wb") as f:
                pickle.dump(all_symbol_data, f, protocol=pickle.HIGHEST_PROTOCOL)
            log.info(f"Staged cache saved: {staged_cache}")

        phase1s_time = time.time() - phase1s_start
        log.info(
            f"Phase 1-S complete: {phase1s_time:.0f}s, {len(all_symbol_data)} symbols with signals"
        )

        if not all_symbol_data:
            log.error("No symbol data after precomputation. Aborting.")
            return

        # Phase 2-S: Staged per-market optimization
        print("\n--- Phase 2-S: Staged Per-Market Optimization ---")
        all_staged_results = {}

        for portfolio_name in portfolios:
            print(f"\n  === {portfolio_name.upper()} (STAGED) ===")
            result = run_staged_cpcv(
                portfolio_name,
                all_symbol_data,
                n_folds=N_FOLDS,
                n_workers=n_workers,
                quick=args.quick,
            )
            all_staged_results[portfolio_name] = result

            # Print summary table
            print(f"\n  {portfolio_name.upper()} — Per-Market Results:")
            print(f"  {'Market':>12} | {'Sharpe':>7} | {'Trades':>6} | {'Combos':>6} | {'Time':>5}")
            print(f"  {'-' * 50}")
            for market, mdata in result["market_results"].items():
                sharpe = mdata.get("best_sharpe", 0)
                trades = mdata.get("total_trades", 0)
                combos = mdata.get("n_combos", 0)
                elapsed = mdata.get("elapsed", 0)
                print(
                    f"  {market:>12} | {sharpe:>7.3f} | {trades:>6} | "
                    f"{combos:>6} | {elapsed:>4.0f}s"
                )

            # Print best parameters per market
            import dataclasses as _dc

            print(f"\n  {portfolio_name.upper()} — Optimal Parameters:")
            for market, mdata in result["market_results"].items():
                bp = mdata.get("best_params")
                if bp is None:
                    continue
                print(f"\n  [{market}]")
                for k, v in _dc.asdict(bp).items():
                    print(f"    {k}: {v}")

            # Save results with params
            date_str = datetime.now(tz=UTC).strftime("%Y-%m-%d")
            result_path = RESULTS_DIR / f"{portfolio_name}_staged_{date_str}.json"
            RESULTS_DIR.mkdir(parents=True, exist_ok=True)
            save_data = {
                "portfolio": portfolio_name,
                "mode": "staged",
                "date": date_str,
                "market_results": {},
            }
            for m, md in result["market_results"].items():
                entry: dict = {}
                for k, v in md.items():
                    if k == "best_params" and v is not None:
                        entry["best_params"] = _dc.asdict(v)
                    else:
                        entry[k] = v
                save_data["market_results"][m] = entry

            with open(result_path, "w") as f:
                json.dump(save_data, f, indent=2)
            log.info(f"  Results saved: {result_path}")

        total_time = time.time() - phase0_start
        print()
        print("=" * 80)
        print("  STAGED OPTIMIZATION COMPLETE")
        print("=" * 80)
        print(f"  Total time: {total_time:.0f}s ({total_time / 60:.1f} min)")
        print(f"  Symbols: {len(all_symbol_data)}")
        for pf_name, result in all_staged_results.items():
            markets = result["market_results"]
            best_market = max(
                ((m, d["best_sharpe"]) for m, d in markets.items() if "best_sharpe" in d),
                key=lambda x: x[1],
                default=("?", 0),
            )
            print(
                f"  {pf_name.upper():>12}: Best market={best_market[0]} "
                f"(Sharpe={best_market[1]:.3f})"
            )
        print()
        return

    # =========================================================================
    # STANDARD MODE: vectorized per-symbol optimizer
    # =========================================================================

    # Phase 1: Precompute signals with portfolio flags (PARALLEL, BATCHED)
    # Cap Phase 1 workers: signal precomputation is CPU-bound per symbol,
    # and each worker is a full Python process (~300-400 MB on Windows spawn).
    # Too many workers caused silent OOM kills at symbol ~81/102.
    phase1_workers = min(n_workers, 8)
    print(f"\n--- Phase 1: Precomputing Signals + Portfolio Flags ({phase1_workers} workers) ---")
    phase1_start = time.time()

    # Memory monitoring helper
    def _log_memory(label: str) -> None:
        try:
            import psutil

            proc = psutil.Process()
            rss_mb = proc.memory_info().rss / (1024 * 1024)
            avail_gb = psutil.virtual_memory().available / (1024**3)
            log.info(f"  [MEM] {label}: RSS={rss_mb:.0f} MB, Available={avail_gb:.1f} GB")
        except ImportError:
            pass

    if args.skip_precompute and CACHE_PHASE1.exists():
        cache_mtime = datetime.fromtimestamp(CACHE_PHASE1.stat().st_mtime, tz=UTC)
        cache_age = datetime.now(tz=UTC) - cache_mtime
        hours_ago = cache_age.total_seconds() / 3600
        log.info(
            f"Loading cached Phase 1 signals from {cache_mtime.strftime('%Y-%m-%d %H:%M')} "
            f"({hours_ago:.1f}h ago)"
        )
        try:
            with open(CACHE_PHASE1, "rb") as f:
                precomputed = pickle.load(f)
            log.info(f"Loaded {len(precomputed)} precomputed folds from cache")
        except (pickle.UnpicklingError, EOFError, Exception) as e:
            log.error(f"Cache file corrupt: {CACHE_PHASE1}: {e}")
            CACHE_PHASE1.unlink(missing_ok=True)
            args.skip_precompute = False  # Fall through to precompute
    elif args.skip_precompute:
        log.warning(f"Cache not found at {CACHE_PHASE1}, falling back to precompute")
        args.skip_precompute = False  # Fall through to precompute

    if not args.skip_precompute:
        sig_n = args.signal_every_n
        args_list = [
            (sym, df, is_crypto, N_FOLDS, regime_map, vix_daily, True, sig_n)
            for sym, (df, is_crypto) in data.items()
        ]

        precomputed = {}
        total_signals = 0
        blocked_signals = 0
        completed = 0

        # Process in batches to limit peak memory and allow GC between batches
        BATCH_SIZE = 30
        for batch_start in range(0, len(args_list), BATCH_SIZE):
            batch = args_list[batch_start : batch_start + BATCH_SIZE]
            batch_label = f"batch {batch_start // BATCH_SIZE + 1}/{(len(args_list) + BATCH_SIZE - 1) // BATCH_SIZE}"

            with ProcessPoolExecutor(max_workers=phase1_workers) as pool:
                futures = {pool.submit(_precompute_symbol_worker, a): a[0] for a in batch}
                for future in as_completed(futures):
                    sym = futures[future]
                    try:
                        result, sigs, blk = future.result()
                        precomputed.update(result)
                        total_signals += sigs
                        blocked_signals += blk
                        completed += 1
                        log.info(f"  [{completed}/{len(data)}] {sym}: {sigs} signals")
                    except Exception as e:
                        completed += 1
                        log.error(f"  {sym}: precompute failed: {e}")
                        log.error(f"    Traceback: {traceback.format_exc()}")

            # GC between batches to reclaim worker IPC buffers
            gc.collect()
            _log_memory(batch_label)

        log.info(
            f"  Pre-computed {len(precomputed)} folds, "
            f"{total_signals} signals ({blocked_signals} regime-blocked)"
        )

        # Save cache for future --skip-precompute runs
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        with open(CACHE_PHASE1, "wb") as f:
            pickle.dump(precomputed, f, protocol=pickle.HIGHEST_PROTOCOL)
        log.info(f"Phase 1 cache saved: {CACHE_PHASE1}")

    phase1_time = time.time() - phase1_start
    log.info(f"Phase 1 complete: {phase1_time:.0f}s ({len(precomputed)} folds)")
    _log_memory("Phase 1 end")

    # Phase 2: Run CPCV for each portfolio
    print("\n--- Phase 2: Per-Portfolio CPCV Optimization ---")
    all_results = {}

    for portfolio_name in portfolios:
        print(f"\n  === {portfolio_name.upper()} ===")
        results, elapsed = run_portfolio_cpcv(
            portfolio_name, precomputed, data, quick=args.quick, n_workers=n_workers
        )
        all_results[portfolio_name] = results
        log.info(f"  {portfolio_name.upper()} complete: {len(results)} combos in {elapsed:.0f}s")

        # Print and save results
        print_portfolio_results(portfolio_name, results)
        save_portfolio_results(portfolio_name, results, grid_sizes[portfolio_name])

        # Free memory before next portfolio (batch_metrics can be ~100s of MB)
        gc.collect()

    # Phase 3: Comparison report
    print("\n--- Phase 3: Comparison Report ---")
    report_path = generate_comparison_report(all_results, n_symbols=len(data))

    # Final summary
    total_time = time.time() - phase0_start
    print()
    print("=" * 80)
    print("  OPTIMIZATION COMPLETE")
    print("=" * 80)
    print(f"  Total time: {total_time:.0f}s ({total_time / 60:.1f} min)")
    print(f"  Symbols: {len(data)}")
    print(f"  Total combos: {total_combos:,}")
    print(f"  Report: {report_path}")
    print()

    for name in portfolios:
        results = all_results.get(name, [])
        if results:
            sorted_r = sorted(results, key=lambda r: r.oos_sharpe, reverse=True)
            best = sorted_r[0]
            if best.is_overfit:
                status = "OVERFIT"
            elif best.consistency >= 0.6:
                status = "ROBUST"
            elif best.consistency < 0.4:
                status = "WEAK"
            else:
                status = "OK"
            print(
                f"  {name.upper():>12}: Sharpe={best.oos_sharpe:.3f} "
                f"PF={best.oos_pf:.2f} WR={best.oos_wr:.1f}% "
                f"PnL=${best.oos_net_pnl:,.0f} [{status}]"
            )
    print()


if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        if e.code != 0:
            print(f"\n[FATAL] SystemExit caught: code={e.code}", flush=True)
            traceback.print_exc()
    except BaseException as e:
        print(f"\n[FATAL] {type(e).__name__}: {e}", flush=True)
        traceback.print_exc()
        raise
