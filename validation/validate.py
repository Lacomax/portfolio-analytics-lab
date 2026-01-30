#!/usr/bin/env python3
"""
Unified Validation Command
==========================
All symbol validation operations in one command.

Usage:
    python validation/validate.py                    # Quick validation (default)
    python validation/validate.py costs              # Validate with transaction costs
    python validation/validate.py revalidate         # Full re-validation
    python validation/validate.py oos                # Out-of-sample validation
    python validation/validate.py oos --preset new   # Specific preset
    python validation/validate.py --symbols AAPL TSLA  # Custom symbols
"""

import argparse
import json
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

try:
    import numpy as np
    import pandas as pd
    import yfinance as yf
except ImportError:
    pd = None
    np = None
    yf = None

# =============================================================================
# SYMBOL PRESETS
# =============================================================================

PRESETS = {
    # Core validated symbols
    "validated": [
        "IONQ",
        "RGTI",
        "QUBT",
        "QBTS",
        "ARQQ",  # Quantum
        "BITF",
        "RIOT",  # BTC Miners
        "LAZR",  # Lidar
    ],
    # Candidates to test
    "candidates": [
        "MARA",
        "CLSK",
        "HIVE",
        "WULF",  # Other BTC miners
        "STEM",
        "LCID",
        "RIVN",  # EV/clean energy
        "RKLB",
        "LUNR",
        "RDW",
        "ASTS",  # Space
        "SOUN",
        "SMCI",  # AI
    ],
    # New discoveries
    "new": [
        "SOUN",
        "BLNK",
        "AFRM",
        "CLOV",
    ],
    # Biotech & SPACs
    "biotech": [
        "NVAX",
        "MRNA",
        "INO",
        "VXRT",  # Biotech
        "LCID",
        "RIVN",
        "DNA",
        "JOBY",  # SPACs
        "SQQQ",
        "TQQQ",
        "SOXL",  # Leveraged
    ],
    # New sectors
    "sectors": [
        "TLRY",
        "CGC",
        "ACB",
        "CRON",
        "SNDL",  # Cannabis
        "RBLX",
        "DKNG",
        "PENN",  # Gaming
        "SNAP",
        "PINS",  # Social Media
        "SPCE",
        "RKT",
        "ASTS",  # Space
        "ENPH",
        "SEDG",
        "RUN",  # Clean Energy
        "DDD",
        "SSYS",  # 3D Printing
    ],
    # BEEM elite
    "beem": [
        "BEEM",
        "BE",
        "AFRM",
        "PSFE",
        "BBBY",
        "PYPL",
        "OCGN",
        "BIDU",
    ],
    # More symbols
    "more": [
        "WKHS",
        "UPST",
        "CHPT",
    ],
    # All symbols
    "all": [
        "IONQ",
        "RGTI",
        "QUBT",
        "QBTS",
        "ARQQ",
        "BITF",
        "RIOT",
        "LAZR",
        "SOUN",
        "BLNK",
        "AFRM",
        "CLOV",
        "WKHS",
        "UPST",
        "CHPT",
        "NVAX",
        "MRNA",
        "LCID",
        "RIVN",
        "SQQQ",
        "TQQQ",
        "SOXL",
    ],
    # Quick test
    "quick": [
        "IONQ",
        "QUBT",
        "RIOT",
        "LAZR",
    ],
}

# Validation thresholds
MIN_PROFIT_FACTOR = 1.10
MIN_WIN_RATE = 55.0
MIN_ALPHA = 0.0

# =============================================================================
# SHARED UTILITIES
# =============================================================================


def get_data(
    symbol: str, interval: str = "15m", days: int = 60
) -> Optional[pd.DataFrame]:
    """Fetch OHLCV data from Yahoo Finance."""
    if yf is None:
        return None
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=f"{min(days, 60)}d", interval=interval)
        if df.empty or len(df) < 100:
            return None
        df = df.rename(
            columns={
                "Open": "open",
                "High": "high",
                "Low": "low",
                "Close": "close",
                "Volume": "volume",
            }
        )
        return df[["open", "high", "low", "close", "volume"]].copy()
    except Exception:
        return None


def get_vix_data(days: int = 60) -> Optional[pd.DataFrame]:
    """Fetch VIX data."""
    if yf is None:
        return None
    try:
        ticker = yf.Ticker("^VIX")
        df = ticker.history(period=f"{min(days, 60)}d", interval="15m")
        if df.empty:
            return None
        df = df.rename(columns={"Close": "vix"})
        return df[["vix"]].copy()
    except Exception:
        return None


def calculate_adx(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Calculate ADX indicator."""
    if pd is None or np is None:
        return pd.Series()

    high = df["high"]
    low = df["low"]
    close = df["close"]

    tr1 = high - low
    tr2 = abs(high - close.shift(1))
    tr3 = abs(low - close.shift(1))
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

    up_move = high - high.shift(1)
    down_move = low.shift(1) - low

    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0)

    atr = tr.rolling(window=period).mean()
    plus_di = 100 * pd.Series(plus_dm).rolling(window=period).mean() / atr
    minus_di = 100 * pd.Series(minus_dm).rolling(window=period).mean() / atr

    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    return dx.rolling(window=period).mean()


def get_regime(adx_value: float, prices: pd.Series, lookback: int = 20) -> str:
    """Get market regime."""
    if pd.isna(adx_value):
        adx_regime = "CHOPPY"
    elif adx_value >= 40:
        adx_regime = "STRONG_TREND"
    elif adx_value >= 25:
        adx_regime = "TRENDING"
    elif adx_value >= 15:
        adx_regime = "CHOPPY"
    else:
        adx_regime = "RANGING"

    if len(prices) >= lookback:
        change = (
            (prices.iloc[-1] - prices.iloc[-lookback]) / prices.iloc[-lookback] * 100
        )
        if change > 5:
            trend = "BULLISH"
        elif change < -5:
            trend = "BEARISH"
        else:
            trend = "NEUTRAL"
    else:
        trend = "NEUTRAL"

    return f"{adx_regime}_{trend}"


# =============================================================================
# COSTS MODE - Simple validation with transaction costs
# =============================================================================


def validate_costs(symbols: List[str], days: int = 30, as_json: bool = False) -> Dict:
    """Validate symbols with transaction costs."""
    try:
        from backtests.backtest_signals import SignalBacktester
    except ImportError:
        try:
            # Try alternative import path
            import importlib.util

            spec = importlib.util.spec_from_file_location(
                "backtest_signals",
                Path(__file__).resolve().parent.parent
                / "backtests"
                / "backtest_signals.py",
            )
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            SignalBacktester = module.SignalBacktester
        except Exception:
            return {"error": "SignalBacktester not available"}

    results = {
        "mode": "costs",
        "timestamp": datetime.now().isoformat(),
        "days": days,
        "profitable": [],
        "marginal": [],
        "unprofitable": [],
    }

    if not as_json:
        print("=" * 80)
        print("SYMBOL VALIDATION WITH REALISTIC COSTS")
        print("=" * 80)
        print(
            f"{'Symbol':<10} {'Trades':>6} {'WinRate':>8} {'PF':>6} {'Return':>8} {'B&H':>8} {'Alpha':>8} {'Verdict':<12}"
        )
        print("-" * 80)

    for symbol in symbols:
        try:
            bt = SignalBacktester(
                position_size_pct=0.15,
                adaptive_sizing=True,
                realistic_costs=True,
                trail_activation_pct=0.5,
            )
            result = bt.run_backtest(symbol, days=days)

            alpha = result.total_return - result.buy_hold_return

            if alpha > 0 and result.profit_factor >= 1.0:
                verdict = "PROFITABLE"
                results["profitable"].append(
                    {
                        "symbol": symbol,
                        "alpha": alpha,
                        "win_rate": result.win_rate,
                        "profit_factor": result.profit_factor,
                    }
                )
            elif alpha > 0:
                verdict = "MARGINAL"
                results["marginal"].append(
                    {
                        "symbol": symbol,
                        "alpha": alpha,
                        "win_rate": result.win_rate,
                        "profit_factor": result.profit_factor,
                    }
                )
            else:
                verdict = "UNPROFITABLE"
                results["unprofitable"].append(
                    {
                        "symbol": symbol,
                        "alpha": alpha,
                        "win_rate": result.win_rate,
                        "profit_factor": result.profit_factor,
                    }
                )

            if not as_json:
                print(
                    f"{symbol:<10} {result.total_trades:>6} {result.win_rate:>7.1%} "
                    f"{result.profit_factor:>6.2f} {result.total_return:>+7.2%} "
                    f"{result.buy_hold_return:>+7.2%} {alpha:>+7.2%} {verdict:<12}"
                )

        except Exception as e:
            if not as_json:
                print(f"{symbol:<10} ERROR: {e}")

    if not as_json:
        print("\n" + "=" * 80)
        print("SUMMARY")
        print("=" * 80)
        print(f"\nPROFITABLE ({len(results['profitable'])}):")
        for s in sorted(results["profitable"], key=lambda x: -x["alpha"]):
            print(
                f"  {s['symbol']}: +{s['alpha']:.2%} alpha, {s['win_rate']:.1%} WR, {s['profit_factor']:.2f} PF"
            )

    return results


# =============================================================================
# REVALIDATE MODE - Full re-validation via subprocess
# =============================================================================


def run_backtest_subprocess(symbol: str, days: int = 60) -> Dict:
    """Run backtest for a single symbol via subprocess."""
    try:
        result = subprocess.run(
            [
                "python",
                "backtests/backtest_signals.py",
                "--symbol",
                symbol,
                "--days",
                str(days),
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )

        output = result.stdout
        metrics = {
            "symbol": symbol,
            "valid": False,
            "alpha": 0.0,
            "win_rate": 0.0,
            "profit_factor": 0.0,
            "sharpe": 0.0,
            "total_return": 0.0,
            "buy_hold": 0.0,
        }

        for line in output.split("\n"):
            if "Alpha:" in line:
                try:
                    metrics["alpha"] = float(
                        line.split("+")[1].replace("%", "").strip().split()[0]
                    )
                except Exception:
                    try:
                        metrics["alpha"] = (
                            float(
                                line.split("-")[1].replace("%", "").strip().split()[0]
                            )
                            * -1
                        )
                    except Exception:
                        pass
            elif "Win Rate:" in line:
                try:
                    metrics["win_rate"] = float(
                        line.split(":")[1].split("%")[0].strip()
                    )
                except Exception:
                    pass
            elif "Profit Factor:" in line:
                try:
                    metrics["profit_factor"] = float(line.split(":")[1].strip())
                except Exception:
                    pass
            elif "Sharpe Ratio:" in line:
                try:
                    metrics["sharpe"] = float(line.split(":")[1].strip())
                except Exception:
                    pass

        metrics["valid"] = (
            metrics["profit_factor"] >= MIN_PROFIT_FACTOR
            and metrics["win_rate"] >= MIN_WIN_RATE
            and metrics["alpha"] >= MIN_ALPHA
        )

        return metrics

    except subprocess.TimeoutExpired:
        return {"symbol": symbol, "valid": False, "error": "Timeout"}
    except Exception as e:
        return {"symbol": symbol, "valid": False, "error": str(e)}


def validate_revalidate(
    symbols: List[str], days: int = 60, as_json: bool = False
) -> Dict:
    """Full re-validation of symbols."""
    results = {
        "mode": "revalidate",
        "timestamp": datetime.now().isoformat(),
        "days": days,
        "validated": [],
        "marginal": [],
        "unprofitable": [],
        "errors": [],
    }

    total = len(symbols)

    if not as_json:
        print(f"\n{'='*70}")
        print(f"SYMBOL RE-VALIDATION - {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        print(f"{'='*70}")
        print(f"Testing {total} symbols with {days}-day backtests")
        print(
            f"Thresholds: PF >= {MIN_PROFIT_FACTOR}, WR >= {MIN_WIN_RATE}%, Alpha >= {MIN_ALPHA}%"
        )
        print(f"{'='*70}\n")

    for i, symbol in enumerate(symbols, 1):
        if not as_json:
            print(f"[{i}/{total}] Testing {symbol}...", end=" ", flush=True)

        metrics = run_backtest_subprocess(symbol, days)

        if "error" in metrics:
            if not as_json:
                print(f"ERROR: {metrics['error']}")
            results["errors"].append(metrics)
        elif metrics["valid"]:
            if not as_json:
                print(
                    f"VALID (PF={metrics['profit_factor']:.2f}, WR={metrics['win_rate']:.1f}%, Alpha=+{metrics['alpha']:.1f}%)"
                )
            results["validated"].append(metrics)
        elif metrics["profit_factor"] >= 1.0:
            if not as_json:
                print(f"MARGINAL (PF={metrics['profit_factor']:.2f})")
            results["marginal"].append(metrics)
        else:
            if not as_json:
                print(f"UNPROFITABLE (PF={metrics['profit_factor']:.2f})")
            results["unprofitable"].append(metrics)

    if not as_json:
        print(f"\n{'='*70}")
        print("VALIDATION SUMMARY")
        print(f"{'='*70}")
        print(f"\nVALIDATED ({len(results['validated'])} symbols):")
        for m in sorted(results["validated"], key=lambda x: x["alpha"], reverse=True):
            print(
                f"  {m['symbol']:<10} Alpha: +{m['alpha']:5.1f}% | WR: {m['win_rate']:4.1f}% | PF: {m['profit_factor']:.2f}"
            )

    return results


# =============================================================================
# OOS MODE - Out-of-sample validation
# =============================================================================

BEST_DAYS = [0, 3]
BEST_HOURS = [9, 10, 14]

OOS_CONFIGS = [
    {
        "name": "Score 85",
        "min_score": 85,
        "stop_loss": 4.0,
        "trail_pct": 1.5,
        "max_bars": 15,
    },
    {
        "name": "Score 75",
        "min_score": 75,
        "stop_loss": 4.0,
        "trail_pct": 1.5,
        "max_bars": 15,
    },
    {
        "name": "Score 65",
        "min_score": 65,
        "stop_loss": 4.0,
        "trail_pct": 1.5,
        "max_bars": 15,
    },
]


def should_trade(regime: str, entry_time, vix_value: float) -> bool:
    """Check if trade passes filters."""
    if "BULLISH" in regime:
        return False
    if "RANGING" in regime:
        return False

    try:
        if entry_time.dayofweek not in BEST_DAYS:
            return False
        if entry_time.hour not in BEST_HOURS:
            return False
    except Exception:
        pass

    if vix_value < 15:
        return False

    return True


def backtest_oos_period(
    symbols: List[str],
    config: Dict,
    df_dict: Dict,
    vix_df: Optional[pd.DataFrame],
    start_idx: int,
    end_idx: int,
) -> Optional[Dict]:
    """Backtest on a specific period for OOS validation."""
    try:
        from src.signals.unified_scorer import UnifiedSignalScorer
    except ImportError:
        return None

    scorer = UnifiedSignalScorer()
    all_trades = []

    for symbol in symbols:
        if symbol not in df_dict or df_dict[symbol] is None:
            continue

        df = df_dict[symbol]
        if len(df) < end_idx:
            continue

        adx = calculate_adx(df)

        for i in range(max(100, start_idx), min(end_idx, len(df) - 20)):
            subset = df.iloc[: i + 1]
            try:
                signal = scorer.generate_signal(subset, symbol)
            except Exception:
                continue

            # Only SHORT signals
            if signal.score >= 0:
                continue
            if abs(signal.score) < config["min_score"]:
                continue

            current_adx = adx.iloc[i] if i < len(adx) else 20
            prices = df["close"].iloc[: i + 1]
            regime = get_regime(current_adx, prices)

            entry_time = df.index[i]

            vix_value = 20
            if vix_df is not None:
                try:
                    vix_idx = vix_df.index.get_indexer([entry_time], method="nearest")[
                        0
                    ]
                    if 0 <= vix_idx < len(vix_df):
                        vix_value = vix_df["vix"].iloc[vix_idx]
                except Exception:
                    pass

            if not should_trade(regime, entry_time, vix_value):
                continue

            entry_price = df["close"].iloc[i]
            future_prices = df["close"].iloc[i + 1 : i + config["max_bars"] + 5]

            if len(future_prices) < config["max_bars"]:
                continue

            low_since = entry_price
            exit_price = entry_price

            for j, price in enumerate(future_prices):
                if j >= config["max_bars"]:
                    exit_price = price
                    break

                if price < low_since:
                    low_since = price

                pnl = (entry_price - price) / entry_price * 100

                if pnl <= -config["stop_loss"]:
                    exit_price = price
                    break

                if pnl >= config["trail_pct"]:
                    trail_level = low_since * (1 + config["trail_pct"] / 100)
                    if price >= trail_level:
                        exit_price = price
                        break

            pnl = (entry_price - exit_price) / entry_price * 100
            pnl -= 0.12  # Transaction costs

            all_trades.append({"pnl": pnl, "is_win": pnl > 0, "symbol": symbol})

    if not all_trades:
        return None

    total = len(all_trades)
    wins = sum(1 for t in all_trades if t["is_win"])
    win_rate = wins / total * 100
    total_pnl = sum(t["pnl"] for t in all_trades)

    gross_profit = sum(t["pnl"] for t in all_trades if t["pnl"] > 0)
    gross_loss = abs(sum(t["pnl"] for t in all_trades if t["pnl"] < 0))
    pf = gross_profit / gross_loss if gross_loss > 0 else float("inf")

    return {
        "trades": total,
        "win_rate": win_rate,
        "profit_factor": pf,
        "total_pnl": total_pnl,
    }


def get_oos_status(pf: float) -> str:
    """Get status from profit factor."""
    if pf == float("inf"):
        return "PERFECT"
    elif pf >= 5.0:
        return "EXCELLENT"
    elif pf >= 3.0:
        return "VALIDATED"
    elif pf >= 2.0:
        return "GOOD"
    elif pf >= 1.5:
        return "WEAK"
    else:
        return "OVERFIT"


def validate_oos(symbols: List[str], days: int = 60, as_json: bool = False) -> Dict:
    """Out-of-sample validation."""
    if pd is None or yf is None:
        return {"error": "pandas/yfinance not available"}

    results = {
        "mode": "oos",
        "timestamp": datetime.now().isoformat(),
        "days": days,
        "perfect": [],
        "excellent": [],
        "validated": [],
        "good": [],
        "overfit": [],
    }

    if not as_json:
        print(f"\n{'='*70}")
        print("OUT-OF-SAMPLE VALIDATION")
        print(f"{'='*70}")
        print(f"Date: {datetime.now().strftime('%Y-%m-%d')}")
        print(f"Testing {len(symbols)} symbols")
        print(f"{'='*70}\n")

    # Fetch data
    if not as_json:
        print("Fetching data...")

    df_dict = {}
    for symbol in symbols:
        df = get_data(symbol, "15m", days)
        if df is not None:
            df_dict[symbol] = df
            if not as_json:
                print(f"  {symbol}: {len(df)} bars")
        else:
            if not as_json:
                print(f"  {symbol}: No data")

    vix_df = get_vix_data(days)

    if not df_dict:
        return {"error": "No data available"}

    # Get sample for split calculation
    sample_df = list(df_dict.values())[0]
    total_bars = len(sample_df)
    train_end = int(total_bars * 0.67)
    test_start = train_end
    test_end = total_bars - 20

    if not as_json:
        print(f"\nData split: Train 100-{train_end}, Test {test_start}-{test_end}\n")

    # Test each symbol individually
    for symbol in symbols:
        if symbol not in df_dict:
            continue

        if not as_json:
            print(f"\n--- {symbol} ---")

        best_status = "OVERFIT"
        best_pf = 0

        for config in OOS_CONFIGS:
            train = backtest_oos_period(
                [symbol], config, df_dict, vix_df, 100, train_end
            )
            test = backtest_oos_period(
                [symbol], config, df_dict, vix_df, test_start, test_end
            )

            if train and test:
                status = get_oos_status(test["profit_factor"])

                train_pf = (
                    f"{train['profit_factor']:.2f}"
                    if train["profit_factor"] != float("inf")
                    else "inf"
                )
                test_pf = (
                    f"{test['profit_factor']:.2f}"
                    if test["profit_factor"] != float("inf")
                    else "inf"
                )

                if not as_json:
                    print(
                        f"  {config['name']}: Train {train['win_rate']:.1f}% PF {train_pf} | "
                        f"Test {test['win_rate']:.1f}% PF {test_pf} [{status}]"
                    )

                # Track best result
                if test["profit_factor"] > best_pf or test["profit_factor"] == float(
                    "inf"
                ):
                    best_pf = test["profit_factor"]
                    best_status = status
            else:
                if not as_json:
                    print(f"  {config['name']}: Insufficient trades")

        # Categorize symbol
        symbol_data = {"symbol": symbol, "profit_factor": best_pf}
        if best_status == "PERFECT":
            results["perfect"].append(symbol_data)
        elif best_status == "EXCELLENT":
            results["excellent"].append(symbol_data)
        elif best_status == "VALIDATED":
            results["validated"].append(symbol_data)
        elif best_status == "GOOD":
            results["good"].append(symbol_data)
        else:
            results["overfit"].append(symbol_data)

    # Summary
    if not as_json:
        print(f"\n{'='*70}")
        print("OOS VALIDATION RESULTS")
        print(f"{'='*70}")
        print(f"PERFECT (100% WR): {[s['symbol'] for s in results['perfect']]}")
        print(f"EXCELLENT (PF >= 5): {[s['symbol'] for s in results['excellent']]}")
        print(f"VALIDATED (PF >= 3): {[s['symbol'] for s in results['validated']]}")
        print(f"GOOD (PF >= 2): {[s['symbol'] for s in results['good']]}")
        print(f"OVERFIT (skip): {[s['symbol'] for s in results['overfit']]}")

        if results["perfect"]:
            print(
                f"\n*** ADD TO MEGA_ELITE: {[s['symbol'] for s in results['perfect']]} ***"
            )
        if results["excellent"]:
            print(
                f"\n*** ADD TO EXTENDED: {[s['symbol'] for s in results['excellent']]} ***"
            )

        print(f"{'='*70}\n")

    return results


# =============================================================================
# QUICK MODE - Fast validation of current portfolio
# =============================================================================


def validate_quick(symbols: List[str], as_json: bool = False) -> Dict:
    """Quick validation using SignalBacktester."""
    return validate_costs(symbols, days=30, as_json=as_json)


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="Unified symbol validation command",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  (default)    Quick validation with costs (30 days)
  costs        Full validation with transaction costs
  revalidate   Re-validate via subprocess backtests
  oos          Out-of-sample validation

Presets:
  validated    Current validated symbols (IONQ, QUBT, etc.)
  candidates   Candidate symbols for testing
  new          New discoveries (SOUN, BLNK, etc.)
  biotech      Biotech & SPACs
  sectors      New sectors (cannabis, gaming, etc.)
  beem         BEEM elite symbols
  more         Additional symbols
  all          All symbols combined
  quick        Quick test subset

Examples:
  python validation/validate.py                          # Quick validation
  python validation/validate.py costs                    # With costs
  python validation/validate.py revalidate --preset all  # Full revalidation
  python validation/validate.py oos --preset new         # OOS new discoveries
  python validation/validate.py --symbols AAPL TSLA      # Custom symbols
  python validation/validate.py oos --days 90            # 90-day OOS
        """,
    )

    parser.add_argument(
        "mode",
        nargs="?",
        default="quick",
        choices=["quick", "costs", "revalidate", "oos"],
        help="Validation mode",
    )
    parser.add_argument("--symbols", "-s", nargs="+", help="Custom symbols to validate")
    parser.add_argument(
        "--preset",
        "-p",
        choices=list(PRESETS.keys()),
        default="validated",
        help="Symbol preset",
    )
    parser.add_argument("--days", "-d", type=int, default=60, help="Backtest days")
    parser.add_argument("--json", "-j", action="store_true", help="JSON output")
    parser.add_argument("--export", "-e", type=str, help="Export to JSON file")

    args = parser.parse_args()

    # Get symbols
    if args.symbols:
        symbols = args.symbols
    else:
        symbols = PRESETS.get(args.preset, PRESETS["validated"])

    # Run validation
    if args.mode == "costs":
        result = validate_costs(symbols, args.days, args.json)
    elif args.mode == "revalidate":
        result = validate_revalidate(symbols, args.days, args.json)
    elif args.mode == "oos":
        result = validate_oos(symbols, args.days, args.json)
    else:
        result = validate_quick(symbols, args.json)

    # Output
    if args.json:
        print(json.dumps(result, indent=2, default=str))

    if args.export:
        with open(args.export, "w") as f:
            json.dump(result, f, indent=2, default=str)
        print(f"\nExported to: {args.export}")


if __name__ == "__main__":
    main()
