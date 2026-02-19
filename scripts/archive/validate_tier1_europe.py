#!/usr/bin/env python3
"""
Tier 1 European Stock Validation
=================================
Validates 7 Tier 1 European stocks with detailed analysis.
Uses 4h interval with 6-month lookback.

Symbols:
- ASML.AS (Amsterdam - semiconductor)
- SAP (Germany - enterprise software)
- OR.PA (Paris - L'Oreal luxury)
- MC.PA (Paris - LVMH luxury)
- AIR.PA (Paris - Airbus aerospace)
- SHEL.L (London - Shell energy)
- TTE (Paris - TotalEnergies)
"""

import json
import warnings
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, Optional

warnings.filterwarnings("ignore")

import pandas as pd
import yfinance as yf

from src.indicators.core import atr as calculate_atr
from src.signals.unified_scorer import UnifiedSignalScorer

TIER1_SYMBOLS = {
    "ASML.AS": {
        "name": "ASML",
        "exchange": "Amsterdam",
        "sector": "Semiconductor Equipment",
    },
    "SAP": {"name": "SAP", "exchange": "Germany", "sector": "Enterprise Software"},
    "OR.PA": {"name": "L'Oreal", "exchange": "Paris", "sector": "Luxury/Consumer"},
    "MC.PA": {"name": "LVMH", "exchange": "Paris", "sector": "Luxury"},
    "AIR.PA": {"name": "Airbus", "exchange": "Paris", "sector": "Aerospace"},
    "SHEL.L": {"name": "Shell", "exchange": "London", "sector": "Energy"},
    "TTE": {"name": "TotalEnergies", "exchange": "Paris", "sector": "Energy"},
}

INITIAL_CAPITAL = 10_000.0
MAX_POSITION_PCT = 0.20
COMMISSION_PCT = 0.001  # 0.1% round-trip


def fetch_data(symbol: str, months: int = 6) -> Optional[pd.DataFrame]:
    """Fetch 4h data for symbol."""
    try:
        end = datetime.now()
        start = end - timedelta(days=months * 30)
        ticker = yf.Ticker(symbol)
        df = ticker.history(start=start, end=end, interval="4h")
        if df.empty or len(df) < 50:
            return None
        return df
    except Exception as e:
        print(f"  [ERROR] Failed to fetch {symbol}: {e}")
        return None


def backtest_symbol(symbol: str, df: pd.DataFrame) -> Dict:
    """Simple backtest for validation."""
    scorer = UnifiedSignalScorer()

    equity = INITIAL_CAPITAL
    position = None
    trades = []

    atr_values = calculate_atr(
        df["High"].values, df["Low"].values, df["Close"].values, 14
    )

    for i in range(50, len(df)):
        price = df["Close"].iloc[i]
        atr_val = atr_values[i] if i < len(atr_values) else atr_values[-1]
        df_slice = df.iloc[: i + 1].copy()

        # Check exit first
        if position:
            (price - position["entry"]) / position["entry"] * 100

            # Stop loss
            if price <= position["stop"]:
                exit_price = position["stop"]
                gross = (exit_price - position["entry"]) * position["shares"]
                fees = (
                    (position["entry"] + exit_price)
                    * position["shares"]
                    * COMMISSION_PCT
                )
                net_pnl = gross - fees

                trades.append(
                    {
                        "entry": position["entry"],
                        "exit": exit_price,
                        "pnl": net_pnl,
                        "pnl_pct": net_pnl
                        / (position["entry"] * position["shares"])
                        * 100,
                        "bars_held": i - position["bar"],
                        "reason": "stop",
                    }
                )
                equity += net_pnl
                position = None

            # Target
            elif price >= position["target"]:
                exit_price = position["target"]
                gross = (exit_price - position["entry"]) * position["shares"]
                fees = (
                    (position["entry"] + exit_price)
                    * position["shares"]
                    * COMMISSION_PCT
                )
                net_pnl = gross - fees

                trades.append(
                    {
                        "entry": position["entry"],
                        "exit": exit_price,
                        "pnl": net_pnl,
                        "pnl_pct": net_pnl
                        / (position["entry"] * position["shares"])
                        * 100,
                        "bars_held": i - position["bar"],
                        "reason": "target",
                    }
                )
                equity += net_pnl
                position = None

        # Check entry (if no position)
        if not position:
            try:
                signal = scorer.generate_signal(df_slice, symbol)

                # Entry criteria: Score > 40, Quality EXCELLENT or GOOD
                if (
                    abs(signal.score) >= 40
                    and signal.entry_quality
                    in [
                        "EXCELLENT",
                        "GOOD",
                    ]
                    and signal.score > 0
                ):  # LONG
                    shares = (equity * MAX_POSITION_PCT) / price
                    stop = price - (2 * atr_val)
                    target = price + (3 * atr_val)

                    position = {
                        "entry": price,
                        "shares": shares,
                        "stop": stop,
                        "target": target,
                        "bar": i,
                    }
            except Exception:
                pass

    # Close any remaining position
    if position:
        exit_price = df["Close"].iloc[-1]
        gross = (exit_price - position["entry"]) * position["shares"]
        fees = (position["entry"] + exit_price) * position["shares"] * COMMISSION_PCT
        net_pnl = gross - fees

        trades.append(
            {
                "entry": position["entry"],
                "exit": exit_price,
                "pnl": net_pnl,
                "pnl_pct": net_pnl / (position["entry"] * position["shares"]) * 100,
                "bars_held": len(df) - position["bar"],
                "reason": "end",
            }
        )
        equity += net_pnl

    # Calculate metrics
    if not trades:
        return {
            "trades": 0,
            "win_rate": 0.0,
            "total_pnl": 0.0,
            "profit_factor": 0.0,
            "avg_win": 0.0,
            "avg_loss": 0.0,
            "passed": False,
        }

    wins = [t["pnl"] for t in trades if t["pnl"] > 0]
    losses = [t["pnl"] for t in trades if t["pnl"] < 0]

    win_rate = len(wins) / len(trades) * 100 if trades else 0
    total_pnl = sum(t["pnl"] for t in trades)

    gross_profit = sum(wins) if wins else 0
    gross_loss = abs(sum(losses)) if losses else 0
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else float("inf")

    avg_win = sum(wins) / len(wins) if wins else 0
    avg_loss = sum(losses) / len(losses) if losses else 0

    # Pass criteria: Win Rate >= 50%, Min 20 trades
    passed = win_rate >= 50.0 and len(trades) >= 20

    return {
        "trades": len(trades),
        "win_rate": win_rate,
        "total_pnl": total_pnl,
        "profit_factor": profit_factor,
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "final_equity": equity,
        "passed": passed,
    }


def validate_all():
    """Validate all Tier 1 European stocks."""
    print("=" * 70)
    print("TIER 1 EUROPEAN STOCK VALIDATION")
    print("=" * 70)
    print(f"Symbols: {len(TIER1_SYMBOLS)}")
    print("Interval: 4h")
    print("Lookback: 6 months")
    print(f"Initial Capital: ${INITIAL_CAPITAL:,.0f}")
    print("=" * 70)
    print()

    results = {}
    passed = []
    failed = []

    for symbol, info in TIER1_SYMBOLS.items():
        print(f"[{symbol}] {info['name']} ({info['exchange']} - {info['sector']})")

        # Fetch data
        df = fetch_data(symbol)
        if df is None:
            print("  [SKIP] No data available")
            failed.append(symbol)
            results[symbol] = {"error": "No data", "passed": False}
            print()
            continue

        print(f"  Data: {len(df)} bars from {df.index[0]} to {df.index[-1]}")

        # Backtest
        result = backtest_symbol(symbol, df)

        # Print results
        status = "PASS" if result["passed"] else "FAIL"
        print(f"  Trades: {result['trades']}")
        print(f"  Win Rate: {result['win_rate']:.1f}%")
        print(f"  Total P&L: ${result['total_pnl']:,.2f}")
        print(f"  Profit Factor: {result['profit_factor']:.2f}")
        print(f"  Status: [{status}]")
        print()

        results[symbol] = {**info, **result}

        if result["passed"]:
            passed.append(symbol)
        else:
            failed.append(symbol)

    # Summary
    print("=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"Total Validated: {len(TIER1_SYMBOLS)}")
    print(f"Passed: {len(passed)}")
    print(f"Failed: {len(failed)}")
    print()

    if passed:
        print("PASSED SYMBOLS:")
        for sym in passed:
            r = results[sym]
            print(
                f"  {sym:12} | {r['trades']:3} trades | WR: {r['win_rate']:5.1f}% | P&L: ${r['total_pnl']:>8,.2f}"
            )

    if failed:
        print()
        print("FAILED SYMBOLS:")
        for sym in failed:
            r = results[sym]
            if "error" in r:
                print(f"  {sym:12} | {r['error']}")
            else:
                reason = []
                if r["trades"] < 20:
                    reason.append(f"Only {r['trades']} trades (need 20+)")
                if r["win_rate"] < 50:
                    reason.append(f"Win rate {r['win_rate']:.1f}% (need 50%+)")
                print(f"  {sym:12} | {', '.join(reason)}")

    print("=" * 70)

    # Save results
    output = {
        "tier": 1,
        "category": "European Stocks",
        "interval": "4h",
        "lookback_months": 6,
        "timestamp": datetime.now().isoformat(),
        "symbols_validated": len(TIER1_SYMBOLS),
        "passed": passed,
        "failed": failed,
        "results": results,
    }

    output_path = (
        Path(__file__).parent.parent
        / "data"
        / "validation_results"
        / "tier1_europe.json"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w") as f:
        json.dump(output, f, indent=2, default=str)

    print(f"\nResults saved to: {output_path}")


if __name__ == "__main__":
    validate_all()
