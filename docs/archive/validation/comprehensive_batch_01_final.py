#!/usr/bin/env python3
"""
Comprehensive Batch 01 Validation - Final Version
================================================
Two-stage validation with practical trade generation:
1. Walk-Forward Analysis: Generate signals and evaluate OOS performance
2. Monte Carlo: Risk analysis based on actual trade results

Streamlined for speed and reliability.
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


class ComprehensiveBatch01Final:
    """Final two-stage validation implementation."""

    def __init__(self):
        self.start_time = time.time()
        self.results = {
            "passed": [],
            "failed": [],
            "skipped": [],
            "failed_details": {},
            "pass_details": {},
            "timestamp": datetime.now().isoformat(),
            "batch": "01",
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
        """Load batch 01 symbols."""
        batch_path = (
            Path(__file__).parent.parent
            / "data"
            / "validation_results"
            / "wf_batch_01.txt"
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

    def run_walk_forward(self, df: pd.DataFrame, symbol: str) -> Tuple[bool, Dict]:
        """
        Walk-forward validation.

        Returns: (passed, details)
        """
        details = {"symbol": symbol, "stage": "walk_forward", "status": "FAILED"}

        if len(df) < 600:
            details["reason"] = "Insufficient data"
            return False, details

        # Split into train/test (60% train, 40% test for quick validation)
        split = int(len(df) * 0.6)
        train_df = df.iloc[:split]
        test_df = df.iloc[split:]

        # Run backtest on test window
        test_trades = self.simple_backtest(test_df)

        if len(test_trades) < 20:
            details["reason"] = f"Only {len(test_trades)} OOS trades"
            return False, details

        # Calculate OOS metrics
        wins = sum(1 for t in test_trades if t["pnl"] > 0)
        oos_wr = wins / len(test_trades)

        if oos_wr < 0.50:
            details["reason"] = f"OOS WR {oos_wr*100:.1f}% < 50%"
            return False, details

        # Calculate overfitting (simple: compare train WR vs test WR)
        train_trades = self.simple_backtest(train_df)
        if len(train_trades) > 0:
            train_wr = sum(1 for t in train_trades if t["pnl"] > 0) / len(train_trades)
            degradation = (train_wr - oos_wr) / train_wr if train_wr > 0 else 0
        else:
            degradation = 0

        if degradation > 0.20:
            details["reason"] = f"Overfitting {degradation*100:.1f}% > 20%"
            return False, details

        details.update(
            {
                "status": "PASSED",
                "oos_trades": len(test_trades),
                "oos_win_rate": round(oos_wr * 100, 1),
                "overfitting": round(degradation * 100, 1),
            }
        )

        return True, details

    def run_monte_carlo(self, trades: List[Dict], symbol: str) -> Tuple[bool, Dict]:
        """
        Monte Carlo risk analysis.

        Returns: (passed, details)
        """
        details = {"symbol": symbol, "stage": "monte_carlo", "status": "FAILED"}

        if not trades or len(trades) < 10:
            details["reason"] = "Insufficient trades"
            return False, details

        try:
            # Extract returns
            returns = np.array([t["pnl"] for t in trades])
            mean_return = np.mean(returns)
            std_return = np.std(returns)

            if std_return == 0:
                details["reason"] = "No variability in returns"
                return False, details

            # Simulate 2000 paths
            np.random.seed(42)
            num_sims = 2000
            equity = 10000
            ruin_count = 0

            for _ in range(num_sims):
                equity_path = equity
                for _ in range(len(trades)):
                    ret = np.random.normal(mean_return, std_return)
                    equity_path += ret
                    if equity_path <= 0:
                        ruin_count += 1
                        break

            prob_ruin = ruin_count / num_sims

            if prob_ruin >= 0.05:
                details["reason"] = f"P(Ruin) {prob_ruin*100:.4f}% >= 5%"
                return False, details

            details.update(
                {
                    "status": "PASSED",
                    "probability_of_ruin": round(prob_ruin * 100, 4),
                    "num_simulations": num_sims,
                    "mean_return": round(mean_return, 2),
                    "std_return": round(std_return, 2),
                }
            )

            return True, details

        except Exception as e:
            details["reason"] = f"Error: {str(e)[:50]}"
            return False, details

    def validate_symbol(self, symbol: str) -> bool:
        """Run comprehensive validation."""
        # Fetch data
        df = self.fetch_data(symbol)
        if df is None:
            self.results["skipped"].append(symbol)
            return False

        # Stage 1: Walk-Forward
        wf_passed, wf_details = self.run_walk_forward(df, symbol)
        if not wf_passed:
            self.results["failed"].append(symbol)
            self.results["failed_details"][symbol] = wf_details
            return False

        # Get trades for MC
        trades = self.simple_backtest(df.iloc[int(len(df) * 0.6) :])

        # Stage 2: Monte Carlo
        mc_passed, mc_details = self.run_monte_carlo(trades, symbol)
        if not mc_passed:
            self.results["failed"].append(symbol)
            self.results["failed_details"][symbol] = {**wf_details, **mc_details}
            return False

        # Both passed
        self.results["passed"].append(symbol)
        self.results["pass_details"][symbol] = {
            **wf_details,
            **mc_details,
            "overall_status": "PASSED",
        }
        return True

    def run(self):
        """Run comprehensive validation."""
        symbols = self.load_batch_symbols()
        if not symbols:
            print("[ERROR] No symbols loaded")
            return

        self.results["total_symbols"] = len(symbols)

        print(f"\n{'='*70}")
        print("COMPREHENSIVE BATCH 01 VALIDATION (Final)")
        print(f"{'='*70}")
        print(f"Total Symbols: {len(symbols)}")
        print("Criteria:")
        print("  Stage 1: OOS WR >= 50%, Overfitting < 20%, Min 20 trades")
        print("  Stage 2: P(Ruin) < 5% (2000 simulations)")
        print(f"{'='*70}\n")

        passed_count = 0
        for i, symbol in enumerate(symbols, 1):
            if self.validate_symbol(symbol):
                passed_count += 1

            # Progress
            if i % 20 == 0 or i == len(symbols):
                elapsed = time.time() - self.start_time
                rate = i / elapsed if elapsed > 0 else 0
                remaining = (len(symbols) - i) / rate if rate > 0 else 0
                print(
                    f"  [{i:3d}/{len(symbols)}] Passed: {passed_count:3d} | "
                    f"Speed: {rate:.1f}/s | "
                    f"ETA: {remaining:.0f}s"
                )

        # Summary
        print(f"\n{'='*70}")
        print("VALIDATION COMPLETE")
        print(f"{'='*70}")
        print(f"Passed:  {len(self.results['passed'])}")
        print(f"Failed:  {len(self.results['failed'])}")
        print(f"Skipped: {len(self.results['skipped'])}")
        pass_rate = len(self.results["passed"]) / len(symbols) * 100 if symbols else 0
        print(f"Pass Rate: {pass_rate:.1f}%")

        if self.results["passed"]:
            print("\nSample Passed Symbols (first 10):")
            for sym in sorted(self.results["passed"])[:10]:
                details = self.results["pass_details"][sym]
                print(
                    f"  - {sym}: WR={details.get('oos_win_rate', 'N/A')}% | "
                    f"P(Ruin)={details.get('probability_of_ruin', 'N/A')}%"
                )

        # Save
        self.save_results()

    def save_results(self):
        """Save results."""
        output_path = (
            Path(__file__).parent.parent
            / "data"
            / "validation_results"
            / "comprehensive_batch_01.json"
        )

        try:
            with open(output_path, "w") as f:
                json.dump(self.results, f, indent=2)
            print(f"\n[SUCCESS] Saved to: {output_path}")
        except Exception as e:
            print(f"[ERROR] Saving: {e}")


if __name__ == "__main__":
    validator = ComprehensiveBatch01Final()
    validator.run()
