#!/usr/bin/env python3
"""
European Market 4H Analysis
===========================
Tests European stocks on 4H timeframe (similar to crypto success).

The 5m strategy showed high win rates but low profit factors for EU stocks.
This tests if 4H timeframe captures better moves like it did for crypto.
"""

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
import yfinance as yf

from src.signals.unified_scorer import UnifiedSignalScorer

# European symbols to test on 4H
EUROPEAN_SYMBOLS_4H = [
    # UK - High volatility
    "HSBA.L",
    "BA.L",
    "BP.L",
    "RIO.L",
    "GLEN.L",
    "BARC.L",
    "RR.L",
    # Germany
    "MBG.DE",
    "DBK.DE",
    "IFX.DE",
    "BAS.DE",
    # Spain
    "SAN.MC",
    "TEF.MC",
    "REP.MC",
    "BBVA.MC",
    # France
    "BNP.PA",
    "TTE.PA",
    # Italy
    "ISP.MI",
    "G.MI",
    "ENEL.MI",
    "UCG.MI",
    # ETFs
    "FEZ",
    "EWG",
    "VGK",
    "EWU",
]


def fetch_4h_data(symbol: str, years: int = 2) -> Optional[pd.DataFrame]:
    """
    Fetch and resample to 4H data.
    yfinance doesn't support 4H directly, so we fetch 1H and resample.
    """
    try:
        ticker = yf.Ticker(symbol)

        # Get 2 years of 1H data
        df = ticker.history(period=f"{years}y", interval="1h")

        if df.empty:
            print(f"[Warning] No 1h data for {symbol}")
            return None

        # Resample to 4H
        df_4h = (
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

        if len(df_4h) < 200:
            print(f"[Warning] Insufficient 4h data for {symbol}: {len(df_4h)} bars")
            return None

        return df_4h

    except Exception as e:
        print(f"[Error] Fetching {symbol}: {e}")
        return None


def calculate_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Calculate Average True Range."""
    high = df["High"]
    low = df["Low"]
    close = df["Close"].shift(1)

    tr1 = high - low
    tr2 = abs(high - close)
    tr3 = abs(low - close)

    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.rolling(period).mean()

    return atr


def run_4h_backtest(
    df: pd.DataFrame, symbol: str, scorer: UnifiedSignalScorer, verbose: bool = False
) -> Dict:
    """
    Run backtest on 4H data.
    """
    trades = []
    in_position = False
    entry_price = 0
    entry_idx = 0
    direction = None
    stop_loss = 0
    target = 0

    # Need enough data for indicators
    min_bars = 100

    for i in range(min_bars, len(df) - 1):
        current_df = df.iloc[: i + 1].copy()
        current_price = current_df["Close"].iloc[-1]

        if in_position:
            # Check exit conditions
            hit_stop = (direction == "long" and current_price <= stop_loss) or (
                direction == "short" and current_price >= stop_loss
            )
            hit_target = (direction == "long" and current_price >= target) or (
                direction == "short" and current_price <= target
            )

            # Time stop: max 30 bars (120 hours = 5 days)
            time_stop = (i - entry_idx) > 30

            if hit_stop or hit_target or time_stop:
                exit_price = current_price
                if direction == "long":
                    pnl_pct = ((exit_price - entry_price) / entry_price) * 100
                else:
                    pnl_pct = ((entry_price - exit_price) / entry_price) * 100

                trades.append(
                    {
                        "entry_idx": entry_idx,
                        "exit_idx": i,
                        "direction": direction,
                        "entry_price": entry_price,
                        "exit_price": exit_price,
                        "pnl_pct": pnl_pct,
                        "exit_reason": "stop"
                        if hit_stop
                        else ("target" if hit_target else "time"),
                    }
                )

                in_position = False
                continue
        else:
            # Check for entry signal
            try:
                signal = scorer.generate_signal(current_df, symbol)

                if signal is None:
                    continue

                # Only take GOOD or EXCELLENT quality
                if signal.entry_quality not in ["EXCELLENT", "GOOD"]:
                    continue

                # Need strong signal
                if abs(signal.score) < 40:
                    continue

                # Determine direction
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
        return {
            "symbol": symbol,
            "total_trades": 0,
            "win_rate": 0,
            "avg_win": 0,
            "avg_loss": 0,
            "profit_factor": 0,
            "total_return": 0,
            "sharpe": 0,
            "status": "NO_TRADES",
        }

    wins = [t for t in trades if t["pnl_pct"] > 0]
    losses = [t for t in trades if t["pnl_pct"] <= 0]

    win_rate = len(wins) / len(trades) * 100
    avg_win = np.mean([t["pnl_pct"] for t in wins]) if wins else 0
    avg_loss = np.mean([t["pnl_pct"] for t in losses]) if losses else 0

    gross_profit = sum(t["pnl_pct"] for t in wins) if wins else 0
    gross_loss = abs(sum(t["pnl_pct"] for t in losses)) if losses else 1
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0

    total_return = sum(t["pnl_pct"] for t in trades)

    # Sharpe (annualized for 4H bars)
    returns = [t["pnl_pct"] for t in trades]
    if len(returns) > 1:
        sharpe = (
            np.mean(returns) / np.std(returns) * np.sqrt(252 * 6)
        )  # 6 4H bars per day
    else:
        sharpe = 0

    # Exit reason breakdown
    exit_reasons = {}
    for t in trades:
        reason = t["exit_reason"]
        exit_reasons[reason] = exit_reasons.get(reason, 0) + 1

    status = (
        "EXCELLENT"
        if win_rate >= 60 and profit_factor >= 1.3
        else "GOOD"
        if win_rate >= 55 and profit_factor >= 1.1
        else "FAIR"
        if win_rate >= 50
        else "POOR"
    )

    return {
        "symbol": symbol,
        "timeframe": "4h",
        "total_trades": len(trades),
        "win_rate": win_rate,
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "profit_factor": profit_factor,
        "total_return": total_return,
        "sharpe": sharpe,
        "exit_reasons": exit_reasons,
        "status": status,
    }


def analyze_4h_european(
    symbols: List[str] = None, save_results: bool = False, verbose: bool = True
) -> Dict:
    """Run 4H analysis on European symbols."""

    if symbols is None:
        symbols = EUROPEAN_SYMBOLS_4H

    results = {
        "timestamp": datetime.now().isoformat(),
        "timeframe": "4h",
        "backtests": {},
        "validated": [],
        "failed": [],
        "summary": {},
    }

    print(f"\n{'='*70}")
    print(f"EUROPEAN 4H ANALYSIS - {len(symbols)} symbols")
    print(f"{'='*70}")

    scorer = UnifiedSignalScorer()

    for symbol in symbols:
        if verbose:
            print(f"\n[{symbol}]", end=" ")

        # Fetch 4H data
        df = fetch_4h_data(symbol)
        if df is None:
            if verbose:
                print("SKIP - no data")
            results["failed"].append(symbol)
            continue

        if verbose:
            print(f"({len(df)} bars)", end=" ")

        # Run backtest
        bt_result = run_4h_backtest(df, symbol, scorer, verbose=False)
        results["backtests"][symbol] = bt_result

        if verbose:
            print(
                f"Trades={bt_result['total_trades']}, WR={bt_result['win_rate']:.1f}%, PF={bt_result['profit_factor']:.2f} [{bt_result['status']}]"
            )

        if bt_result["status"] in ["EXCELLENT", "GOOD"]:
            results["validated"].append(symbol)

        # Rate limit
        time.sleep(0.5)

    # Summary
    results["summary"] = {
        "total_tested": len(symbols),
        "validated": len(results["validated"]),
        "by_status": {},
    }

    for status in ["EXCELLENT", "GOOD", "FAIR", "POOR", "NO_TRADES"]:
        count = len(
            [s for s, r in results["backtests"].items() if r.get("status") == status]
        )
        results["summary"]["by_status"][status] = count

    print(f"\n{'='*70}")
    print("SUMMARY")
    print(f"{'='*70}")
    print(f"  Total tested: {results['summary']['total_tested']}")
    print(f"  Validated: {results['summary']['validated']}")
    print("\n  By status:")
    for status, count in results["summary"]["by_status"].items():
        print(f"    {status}: {count}")

    if results["validated"]:
        print("\n  VALIDATED SYMBOLS (4H):")
        for s in results["validated"]:
            bt = results["backtests"][s]
            print(
                f"    {s}: WR={bt['win_rate']:.1f}%, PF={bt['profit_factor']:.2f}, Return={bt['total_return']:.1f}%"
            )

    # Compare with 5m results
    print("\n  Comparison 5m vs 4H:")
    print("    5m validated: ~16 symbols (60-69% WR, but low PF on walk-forward)")
    print(f"    4H validated: {len(results['validated'])} symbols")

    if save_results:
        output_path = Path(__file__).parent.parent / "data" / "european_4h_results.json"
        with open(output_path, "w") as f:
            json.dump(results, f, indent=2)
        print(f"\n  Results saved to: {output_path}")

    return results


def main():
    import argparse

    parser = argparse.ArgumentParser(description="European 4H Analysis")
    parser.add_argument("--save", action="store_true", help="Save results to JSON")
    parser.add_argument("--symbol", type=str, help="Single symbol to test")

    args = parser.parse_args()

    if args.symbol:
        results = analyze_4h_european(symbols=[args.symbol], save_results=args.save)
    else:
        results = analyze_4h_european(save_results=args.save)


if __name__ == "__main__":
    main()
