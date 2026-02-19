#!/usr/bin/env python3
"""
European Out-of-Sample Validation
=================================
Simple 70/30 train/test split to validate European symbols.

Walk-forward doesn't work well with limited 4H data (~8 months).
This uses a simple temporal split to prevent overfitting.
"""

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yfinance as yf

from src.signals.unified_scorer import UnifiedSignalScorer

# All European symbols to validate
EUROPEAN_SYMBOLS = {
    # UK
    "HSBA.L": {"name": "HSBC", "sector": "banking"},
    "BA.L": {"name": "BAE Systems", "sector": "defense"},
    "BP.L": {"name": "BP", "sector": "energy"},
    "RIO.L": {"name": "Rio Tinto", "sector": "mining"},
    "GLEN.L": {"name": "Glencore", "sector": "mining"},
    "BARC.L": {"name": "Barclays", "sector": "banking"},
    "RR.L": {"name": "Rolls-Royce", "sector": "aerospace"},
    "LLOY.L": {"name": "Lloyds", "sector": "banking"},
    "VOD.L": {"name": "Vodafone", "sector": "telecom"},
    # Germany
    "MBG.DE": {"name": "Mercedes-Benz", "sector": "auto"},
    "DBK.DE": {"name": "Deutsche Bank", "sector": "banking"},
    "IFX.DE": {"name": "Infineon", "sector": "semiconductors"},
    "BAS.DE": {"name": "BASF", "sector": "chemicals"},
    "DTE.DE": {"name": "Deutsche Telekom", "sector": "telecom"},
    "RWE.DE": {"name": "RWE", "sector": "energy"},
    # Spain
    "SAN.MC": {"name": "Santander", "sector": "banking"},
    "TEF.MC": {"name": "Telefonica", "sector": "telecom"},
    "REP.MC": {"name": "Repsol", "sector": "energy"},
    "BBVA.MC": {"name": "BBVA", "sector": "banking"},
    "IBE.MC": {"name": "Iberdrola", "sector": "utilities"},
    # France
    "BNP.PA": {"name": "BNP Paribas", "sector": "banking"},
    "TTE.PA": {"name": "TotalEnergies", "sector": "energy"},
    "ORA.PA": {"name": "Orange", "sector": "telecom"},
    # Italy
    "ISP.MI": {"name": "Intesa Sanpaolo", "sector": "banking"},
    "G.MI": {"name": "Generali", "sector": "insurance"},
    "ENEL.MI": {"name": "Enel", "sector": "utilities"},
    "UCG.MI": {"name": "UniCredit", "sector": "banking"},
    "ENI.MI": {"name": "ENI", "sector": "energy"},
    # Netherlands
    "INGA.AS": {"name": "ING Group", "sector": "banking"},
    # ETFs (US-listed)
    "FEZ": {"name": "SPDR Euro Stoxx 50", "sector": "etf"},
    "EWG": {"name": "iShares Germany", "sector": "etf"},
}


def fetch_data(
    symbol: str, interval: str = "4h", years: int = 2
) -> Optional[pd.DataFrame]:
    """Fetch historical data."""
    try:
        ticker = yf.Ticker(symbol)

        if interval == "4h":
            # yfinance doesn't support 4H, get 1H and resample
            df = ticker.history(period=f"{years}y", interval="1h")
            if df.empty:
                return None
            df = (
                df.resample("4h")
                .agg(
                    {
                        "Open": "first",
                        "High": "max",
                        "Low": "min",
                        "Close": "last",
                        "Volume": "sum",
                    }
                )
                .dropna()
            )
        else:
            df = ticker.history(period="60d", interval=interval)

        return df if len(df) >= 200 else None

    except Exception as e:
        print(f"[Error] {symbol}: {e}")
        return None


def run_backtest(
    df: pd.DataFrame, symbol: str, scorer: UnifiedSignalScorer
) -> Tuple[List[Dict], Dict]:
    """Run backtest and return trades list and metrics."""
    trades = []
    in_position = False
    entry_price = 0
    entry_idx = 0
    direction = None
    stop_loss = 0
    target = 0

    min_bars = 100

    for i in range(min_bars, len(df) - 1):
        current_df = df.iloc[: i + 1].copy()
        current_price = current_df["Close"].iloc[-1]

        if in_position:
            # Exit conditions
            hit_stop = (direction == "long" and current_price <= stop_loss) or (
                direction == "short" and current_price >= stop_loss
            )
            hit_target = (direction == "long" and current_price >= target) or (
                direction == "short" and current_price <= target
            )
            time_stop = (i - entry_idx) > 30  # Max 30 bars (5 days for 4H)

            if hit_stop or hit_target or time_stop:
                if direction == "long":
                    pnl_pct = ((current_price - entry_price) / entry_price) * 100
                else:
                    pnl_pct = ((entry_price - current_price) / entry_price) * 100

                trades.append(
                    {
                        "entry_idx": entry_idx,
                        "exit_idx": i,
                        "direction": direction,
                        "entry_price": entry_price,
                        "exit_price": current_price,
                        "pnl_pct": pnl_pct,
                        "exit_reason": "stop"
                        if hit_stop
                        else ("target" if hit_target else "time"),
                    }
                )
                in_position = False
                continue
        else:
            # Entry signal
            try:
                signal = scorer.generate_signal(current_df, symbol)
                if signal is None:
                    continue
                if signal.entry_quality not in ["EXCELLENT", "GOOD"]:
                    continue
                if abs(signal.score) < 40:
                    continue

                if "LONG" in signal.direction:
                    direction = "long"
                elif "SHORT" in signal.direction:
                    direction = "short"
                else:
                    continue

                in_position = True
                entry_price = current_price
                entry_idx = i
                stop_loss = signal.stop_loss
                target = signal.target
            except Exception:
                continue

    # Calculate metrics
    if not trades:
        return [], {
            "win_rate": 0,
            "profit_factor": 0,
            "total_return": 0,
            "total_trades": 0,
        }

    wins = [t for t in trades if t["pnl_pct"] > 0]
    losses = [t for t in trades if t["pnl_pct"] <= 0]

    win_rate = len(wins) / len(trades) * 100
    gross_profit = sum(t["pnl_pct"] for t in wins) if wins else 0
    gross_loss = abs(sum(t["pnl_pct"] for t in losses)) if losses else 1
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0
    total_return = sum(t["pnl_pct"] for t in trades)

    return trades, {
        "win_rate": win_rate,
        "profit_factor": profit_factor,
        "total_return": total_return,
        "total_trades": len(trades),
        "avg_win": np.mean([t["pnl_pct"] for t in wins]) if wins else 0,
        "avg_loss": np.mean([t["pnl_pct"] for t in losses]) if losses else 0,
    }


def validate_symbol(
    symbol: str, interval: str = "4h", train_pct: float = 0.7, verbose: bool = True
) -> Optional[Dict]:
    """
    Validate symbol using temporal train/test split.

    Returns validation results or None if failed.
    """
    info = EUROPEAN_SYMBOLS.get(symbol, {})
    if verbose:
        print(f"\n[{symbol}] {info.get('name', '')} ({interval})")

    # Fetch data
    df = fetch_data(symbol, interval)
    if df is None:
        if verbose:
            print("  SKIP - no data")
        return None

    # Split: first 70% train, last 30% test
    split_idx = int(len(df) * train_pct)
    train_df = df.iloc[:split_idx].copy()
    test_df = df.iloc[split_idx:].copy()

    if verbose:
        print(f"  Data: {len(df)} bars total")
        print(
            f"  Train: {len(train_df)} bars ({df.index[0]} to {df.index[split_idx-1]})"
        )
        print(f"  Test:  {len(test_df)} bars ({df.index[split_idx]} to {df.index[-1]})")

    scorer = UnifiedSignalScorer()

    # Run on train set
    train_trades, train_metrics = run_backtest(train_df, symbol, scorer)

    # Run on test set (out-of-sample)
    test_trades, test_metrics = run_backtest(test_df, symbol, scorer)

    if verbose:
        print(
            f"\n  TRAIN: {train_metrics['total_trades']} trades, WR={train_metrics['win_rate']:.1f}%, PF={train_metrics['profit_factor']:.2f}"
        )
        print(
            f"  TEST:  {test_metrics['total_trades']} trades, WR={test_metrics['win_rate']:.1f}%, PF={test_metrics['profit_factor']:.2f}"
        )

    # Calculate degradation
    if train_metrics["win_rate"] > 0:
        degradation = (
            (train_metrics["win_rate"] - test_metrics["win_rate"])
            / train_metrics["win_rate"]
        ) * 100
    else:
        degradation = 0

    # Validation criteria
    passed = True
    notes = []

    if test_metrics["total_trades"] < 10:
        notes.append("FAIL: Too few test trades")
        passed = False
    else:
        notes.append(f"OK: {test_metrics['total_trades']} test trades")

    if test_metrics["win_rate"] < 52:
        notes.append(f"FAIL: Test WR {test_metrics['win_rate']:.1f}% < 52%")
        passed = False
    else:
        notes.append(f"OK: Test WR {test_metrics['win_rate']:.1f}%")

    if test_metrics["profit_factor"] < 1.0:
        notes.append(f"FAIL: Test PF {test_metrics['profit_factor']:.2f} < 1.0")
        passed = False
    else:
        notes.append(f"OK: Test PF {test_metrics['profit_factor']:.2f}")

    if degradation > 30:
        notes.append(f"WARN: High degradation {degradation:.1f}%")
    else:
        notes.append(f"OK: Degradation {degradation:.1f}%")

    status = "PASS" if passed else "FAIL"

    if verbose:
        print(f"\n  Degradation: {degradation:.1f}%")
        print(f"  Status: {status}")
        for note in notes:
            print(f"    {note}")

    return {
        "symbol": symbol,
        "name": info.get("name", ""),
        "sector": info.get("sector", ""),
        "interval": interval,
        "train_metrics": train_metrics,
        "test_metrics": test_metrics,
        "degradation": degradation,
        "passed": passed,
        "notes": notes,
        "status": status,
    }


def validate_all(
    symbols: List[str] = None, interval: str = "4h", save_results: bool = False
) -> Dict:
    """Validate all symbols."""

    if symbols is None:
        symbols = list(EUROPEAN_SYMBOLS.keys())

    results = {
        "timestamp": datetime.now().isoformat(),
        "interval": interval,
        "passed": [],
        "failed": [],
        "skipped": [],
        "details": {},
    }

    print(f"\n{'='*70}")
    print(f"EUROPEAN OUT-OF-SAMPLE VALIDATION ({interval})")
    print(f"{'='*70}")
    print("Method: 70% train / 30% test temporal split")
    print(f"Symbols: {len(symbols)}")

    for symbol in symbols:
        result = validate_symbol(symbol, interval, verbose=False)

        if result is None:
            results["skipped"].append(symbol)
            print(f"  [SKIP] {symbol}")
        elif result["passed"]:
            results["passed"].append(symbol)
            results["details"][symbol] = result
            print(
                f"  [PASS] {symbol}: Test WR={result['test_metrics']['win_rate']:.1f}%, PF={result['test_metrics']['profit_factor']:.2f}"
            )
        else:
            results["failed"].append(symbol)
            results["details"][symbol] = result
            print(
                f"  [FAIL] {symbol}: Test WR={result['test_metrics']['win_rate']:.1f}%, PF={result['test_metrics']['profit_factor']:.2f}"
            )

    # Summary
    print(f"\n{'='*70}")
    print("SUMMARY")
    print(f"{'='*70}")
    print(f"  Passed: {len(results['passed'])}")
    print(f"  Failed: {len(results['failed'])}")
    print(f"  Skipped: {len(results['skipped'])}")

    if results["passed"]:
        print(f"\n  VALIDATED EUROPEAN SYMBOLS ({interval}):")
        for s in results["passed"]:
            d = results["details"][s]
            print(f"    {s} ({d['name']})")
            print(
                f"      Train: WR={d['train_metrics']['win_rate']:.1f}%, PF={d['train_metrics']['profit_factor']:.2f}"
            )
            print(
                f"      Test:  WR={d['test_metrics']['win_rate']:.1f}%, PF={d['test_metrics']['profit_factor']:.2f}"
            )

    if save_results:
        output_path = (
            Path(__file__).parent.parent
            / "data"
            / f"european_oos_{interval}_results.json"
        )
        with open(output_path, "w") as f:
            json.dump(results, f, indent=2)
        print(f"\n  Results saved to: {output_path}")

    return results


def main():
    parser = argparse.ArgumentParser(description="European OOS Validation")
    parser.add_argument("symbol", nargs="?", help="Symbol to validate")
    parser.add_argument("--interval", default="4h", help="Interval (4h or 5m)")
    parser.add_argument("--save", action="store_true", help="Save results")

    args = parser.parse_args()

    if args.symbol:
        validate_symbol(args.symbol, args.interval, verbose=True)
    else:
        validate_all(interval=args.interval, save_results=args.save)


if __name__ == "__main__":
    main()
