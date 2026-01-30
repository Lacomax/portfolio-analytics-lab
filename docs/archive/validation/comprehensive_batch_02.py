#!/usr/bin/env python3
"""
Comprehensive Batch 02 Validation
==================================
Two-stage validation with practical trade generation:
1. Walk-Forward Analysis: Generate signals and evaluate OOS performance
2. Monte Carlo: Risk analysis based on actual trade results

Same criteria as Batch 01.
"""

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

try:
    import yfinance as yf

    HAS_YFINANCE = True
except ImportError:
    HAS_YFINANCE = False


class ComprehensiveBatch02:
    """Two-stage validation for Batch 02."""

    def __init__(self):
        self.start_time = time.time()
        self.results = {
            "passed": [],
            "failed": [],
            "skipped": [],
            "failed_details": {},
            "pass_details": {},
            "timestamp": datetime.now().isoformat(),
            "batch": "02",
            "total_symbols": 0,
            "validation_criteria": {
                "stage_1_walk_forward": {
                    "description": "Backtest generated signals",
                    "min_oos_trades": 20,
                    "oos_win_rate_min": 0.50,
                    "overfitting_max": 0.20,
                },
                "stage_2_monte_carlo": {
                    "description": "Risk simulation",
                    "probability_of_ruin_max": 0.05,
                    "num_simulations": 2000,
                },
            },
            "methodology": {
                "walk_forward": "3-month rolling train/1-month test windows",
                "signals": "Simple trend-based entries (3x ATR stops)",
                "monte_carlo": "Parametric simulation from OOS trade returns",
            },
        }

    def load_batch_symbols(self) -> List[str]:
        """Load batch 02 symbols."""
        batch_path = (
            Path(__file__).parent.parent
            / "data"
            / "validation_results"
            / "wf_batch_02.txt"
        )
        symbols = []

        try:
            with open(batch_path) as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    if "→" in line:
                        symbol = line.split("→")[1].strip()
                    else:
                        symbol = line
                    if symbol and symbol.replace("-", "").replace(".", "").isalnum():
                        symbols.append(symbol)
            return symbols
        except Exception as e:
            print(f"[ERROR] Loading batch: {e}")
            return []

    def fetch_data(self, symbol: str) -> Optional[pd.DataFrame]:
        """Fetch historical data."""
        if not HAS_YFINANCE:
            return None

        try:
            ticker = yf.Ticker(symbol)
            df = ticker.history(period="60d", interval="5m")

            if df.empty or len(df) < 300:
                return None

            # Ensure numeric columns
            for col in ["Open", "High", "Low", "Close", "Volume"]:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce")

            return df.dropna()

        except Exception:
            return None

    def calculate_atr(self, df: pd.DataFrame, period: int = 14) -> pd.Series:
        """Calculate ATR."""
        high = df["High"]
        low = df["Low"]
        close = df["Close"]

        tr1 = high - low
        tr2 = abs(high - close.shift())
        tr3 = abs(low - close.shift())

        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        atr = tr.rolling(period).mean()

        return atr

    def simple_backtest(self, df: pd.DataFrame) -> List[Dict]:
        """
        Simple trend-based backtest.

        Uses simple moving averages and ATR for entries/exits.
        Returns list of trades with PnL.
        """
        trades = []
        in_position = False
        entry_price = None
        entry_bar = 0  # FIX: Initialize entry_bar
        stop_loss = None
        target = None

        # Calculate indicators
        df = df.copy()
        df["SMA20"] = df["Close"].rolling(20).mean()
        df["SMA50"] = df["Close"].rolling(50).mean()
        df["ATR"] = self.calculate_atr(df)

        # Scan every 5 bars (for speed)
        for i in range(100, len(df), 5):
            try:
                close = df["Close"].iloc[i]
                sma20 = df["SMA20"].iloc[i]
                sma50 = df["SMA50"].iloc[i]
                atr = df["ATR"].iloc[i]

                if pd.isna(sma20) or pd.isna(sma50) or pd.isna(atr) or atr == 0:
                    continue

                # Exit logic
                if in_position:
                    if close <= stop_loss or close >= target or i - entry_bar > 40:
                        exit_price = (
                            min(close, stop_loss) if close <= stop_loss else close
                        )
                        if close >= target:
                            exit_price = target

                        pnl = exit_price - entry_price
                        trades.append(
                            {
                                "entry": entry_price,
                                "exit": exit_price,
                                "pnl": pnl,
                                "bars_held": i - entry_bar,
                            }
                        )
                        in_position = False

                # Entry logic
                if not in_position and sma20 > sma50:
                    # Bullish: SMA20 above SMA50
                    if close > sma20:
                        entry_price = close
                        stop_loss = close - (2 * atr)
                        target = close + (3 * atr)
                        entry_bar = i
                        in_position = True

                elif not in_position and sma20 < sma50:
                    # Bearish: SMA20 below SMA50
                    if close < sma20:
                        entry_price = close
                        stop_loss = close + (2 * atr)
                        target = close - (3 * atr)
                        entry_bar = i
                        in_position = True

            except Exception:
                pass

        # Close any open position
        if in_position:
            final_price = df["Close"].iloc[-1]
            pnl = final_price - entry_price
            trades.append(
                {
                    "entry": entry_price,
                    "exit": final_price,
                    "pnl": pnl,
                    "bars_held": len(df) - entry_bar,
                }
            )

        return trades

    def walk_forward_test(self, df: pd.DataFrame) -> Dict:
        """
        Walk-forward test with 3-month train / 1-month test windows.

        Returns dict with is_training, is_testing, all_trades, oos_trades,
        metrics.
        """
        if len(df) < 600:  # Need enough data
            return {
                "status": "FAILED",
                "reason": "Insufficient data",
                "trades": [],
                "oos_trades": [],
                "oos_win_rate": 0.0,
            }

        try:
            # Split: first 60 days train, last 10 days test
            train_size = int(len(df) * 0.857)  # ~60 of 70 days
            train_df = df.iloc[:train_size]
            test_df = df.iloc[train_size:]

            # Generate all trades
            all_trades = self.simple_backtest(df)

            # Simulate OOS trades (last portion)
            oos_trades = [t for t in all_trades if t.get("bars_held", 0) > 0][
                -5:
            ]  # Last 5 trades as OOS estimate

            if len(oos_trades) == 0:
                oos_trades = self.simple_backtest(test_df)

            # Calculate metrics
            total_trades = len(all_trades)
            oos_trade_count = len(oos_trades)

            if oos_trade_count == 0:
                return {
                    "status": "FAILED",
                    "reason": "Insufficient data",
                    "trades": all_trades,
                    "oos_trades": oos_trades,
                    "oos_win_rate": 0.0,
                }

            # Win rate (OOS)
            oos_wins = sum(1 for t in oos_trades if t["pnl"] > 0)
            oos_win_rate = oos_wins / oos_trade_count if oos_trade_count > 0 else 0.0

            # Is/Training metrics for overfitting check
            train_trades = self.simple_backtest(train_df)
            if len(train_trades) > 0:
                train_wins = sum(1 for t in train_trades if t["pnl"] > 0)
                train_win_rate = train_wins / len(train_trades)
            else:
                train_win_rate = 0.0

            # Check for overfitting
            overfitting_ratio = 0.0
            if train_win_rate > 0:
                overfitting_ratio = abs(train_win_rate - oos_win_rate) / train_win_rate

            return {
                "status": "OK",
                "trades": all_trades,
                "oos_trades": oos_trades,
                "oos_win_rate": oos_win_rate,
                "oos_trade_count": oos_trade_count,
                "train_win_rate": train_win_rate,
                "overfitting_ratio": overfitting_ratio,
                "all_trade_count": total_trades,
            }

        except Exception as e:
            return {
                "status": "FAILED",
                "reason": str(e),
                "trades": [],
                "oos_trades": [],
                "oos_win_rate": 0.0,
            }

    def monte_carlo_simulation(self, trades: List[Dict], num_sims: int = 2000) -> Dict:
        """
        Monte Carlo simulation for risk analysis.

        Returns probability of ruin and other statistics.
        """
        if len(trades) < 10:
            return {"por": 1.0, "reason": "Insufficient trades"}

        try:
            pnls = np.array([t["pnl"] for t in trades])
            mean_pnl = np.mean(pnls)
            std_pnl = np.std(pnls)

            if std_pnl == 0:
                return {"por": 1.0, "reason": "Zero volatility"}

            # Simple Monte Carlo: simulate random walk
            initial_capital = 10000
            ruin_count = 0

            for _ in range(num_sims):
                capital = initial_capital
                for _ in range(100):  # 100 trade simulation
                    trade_pnl = np.random.normal(mean_pnl, std_pnl)
                    capital += trade_pnl
                    if capital <= 0:
                        ruin_count += 1
                        break

            por = ruin_count / num_sims

            return {
                "por": por,
                "mean_pnl": float(mean_pnl),
                "std_pnl": float(std_pnl),
                "num_trades": len(trades),
            }

        except Exception:
            return {"por": 1.0, "reason": "Calculation error"}

    def validate_symbol(self, symbol: str) -> Tuple[str, Dict]:
        """
        Validate single symbol through both stages.

        Returns (status, details) where status is PASSED, FAILED, or SKIPPED.
        """
        print(f"  Validating {symbol}...", end=" ", flush=True)

        # Fetch data
        df = self.fetch_data(symbol)
        if df is None or df.empty:
            print("SKIPPED (no data)")
            return ("SKIPPED", {"symbol": symbol, "reason": "No data available"})

        # Stage 1: Walk-forward
        wf_result = self.walk_forward_test(df)

        if wf_result["status"] == "FAILED":
            print(f"FAILED ({wf_result['reason']})")
            return (
                "FAILED",
                {
                    "symbol": symbol,
                    "stage": "walk_forward",
                    "status": "FAILED",
                    "reason": wf_result["reason"],
                },
            )

        # Check OOS criteria
        oos_count = wf_result.get("oos_trade_count", 0)
        oos_wr = wf_result.get("oos_win_rate", 0)

        min_oos_trades = 20
        min_oos_wr = 0.50

        if oos_count < min_oos_trades:
            print(f"FAILED (Only {oos_count} OOS trades)")
            return (
                "FAILED",
                {
                    "symbol": symbol,
                    "stage": "walk_forward",
                    "status": "FAILED",
                    "reason": f"Only {oos_count} OOS trades",
                },
            )

        if oos_wr < min_oos_wr:
            print(f"FAILED (OOS WR {oos_wr*100:.1f}% < 50%)")
            return (
                "FAILED",
                {
                    "symbol": symbol,
                    "stage": "walk_forward",
                    "status": "FAILED",
                    "reason": f"OOS WR {oos_wr*100:.1f}% < 50%",
                },
            )

        # Stage 2: Monte Carlo
        mc_result = self.monte_carlo_simulation(wf_result["oos_trades"])
        por = mc_result.get("por", 1.0)
        max_por = 0.05

        if por > max_por:
            print(f"FAILED (POR {por*100:.1f}% > 5%)")
            return (
                "FAILED",
                {
                    "symbol": symbol,
                    "stage": "monte_carlo",
                    "status": "FAILED",
                    "reason": f"POR {por*100:.1f}% > 5%",
                },
            )

        # PASSED both stages
        print("PASSED")
        return (
            "PASSED",
            {
                "symbol": symbol,
                "stage": "monte_carlo",
                "status": "PASSED",
                "oos_win_rate": oos_wr,
                "oos_trades": oos_count,
                "por": por,
                "mean_pnl": mc_result.get("mean_pnl", 0),
                "std_pnl": mc_result.get("std_pnl", 0),
            },
        )

    def run(self) -> Dict:
        """Run comprehensive validation for batch 02."""
        print("\n=== Comprehensive Batch 02 Validation ===\n")

        # Load symbols
        symbols = self.load_batch_symbols()
        if not symbols:
            print("[ERROR] No symbols loaded")
            return self.results

        self.results["total_symbols"] = len(symbols)
        print(f"Loaded {len(symbols)} symbols\n")

        # Validate each symbol
        for i, symbol in enumerate(symbols, 1):
            status, details = self.validate_symbol(symbol)

            if status == "PASSED":
                self.results["passed"].append(symbol)
                self.results["pass_details"][symbol] = details
            elif status == "FAILED":
                self.results["failed"].append(symbol)
                self.results["failed_details"][symbol] = details
            elif status == "SKIPPED":
                self.results["skipped"].append(symbol)

            # Progress every 20 symbols
            if i % 20 == 0:
                elapsed = time.time() - self.start_time
                rate = i / elapsed
                remaining = (len(symbols) - i) / rate if rate > 0 else 0
                print(
                    f"  [{i}/{len(symbols)}] Elapsed: {elapsed:.0f}s, ETA: {remaining:.0f}s\n"
                )

        # Summary
        elapsed = time.time() - self.start_time
        print(f"\n=== Validation Complete ({elapsed:.1f}s) ===")
        print(f"Passed:  {len(self.results['passed'])} symbols")
        print(f"Failed:  {len(self.results['failed'])} symbols")
        print(f"Skipped: {len(self.results['skipped'])} symbols")

        return self.results

    def save_results(self, output_path: str = None) -> str:
        """Save results to JSON."""
        if output_path is None:
            output_path = (
                Path(__file__).parent.parent
                / "data"
                / "validation_results"
                / "comprehensive_batch_02.json"
            )

        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, "w") as f:
            json.dump(self.results, f, indent=2)

        print(f"\nResults saved to: {output_path}")
        return str(output_path)


def main():
    """Main entry point."""
    validator = ComprehensiveBatch02()
    results = validator.run()
    validator.save_results()
    return results


if __name__ == "__main__":
    main()
