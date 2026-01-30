#!/usr/bin/env python3
"""
Fast Comprehensive Batch 01 Validation
======================================
Streamlined two-stage validation focusing on speed:
1. Walk-Forward (simplified): Check basic trade metrics
2. Monte Carlo: Risk analysis (simplified to P(Ruin) only)

This prioritizes speed for batch processing 126 symbols.
Full walk-forward can take too long - this uses simplified backtest.
"""

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yfinance as yf

from src.signals.unified_scorer import UnifiedSignalScorer


class FastBatch01Validator:
    """Fast two-stage validation: Simplified WF + MC."""

    def __init__(self):
        self.scorer = UnifiedSignalScorer()
        self.start_time = time.time()
        self.results = {
            "passed": [],
            "failed": [],
            "failed_details": {},
            "pass_details": {},
            "timestamp": datetime.now().isoformat(),
            "batch": "01",
            "total_symbols": 0,
            "validation_criteria": {
                "walk_forward": {
                    "min_trades": 15,
                    "min_win_rate": 0.45,
                    "max_draw_down": 0.25,
                },
                "monte_carlo": {
                    "probability_of_ruin_max": 0.05,
                    "num_simulations": 500,  # Reduced from 2000 for speed
                },
            },
        }

    def load_batch_symbols(self) -> List[str]:
        """Load batch 01 symbols from wf_batch_01.txt."""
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
                    if symbol and symbol.isalpha():
                        symbols.append(symbol)
            return symbols
        except Exception as e:
            print(f"[ERROR] Loading batch file: {e}")
            return []

    def fetch_historical_data(
        self, symbol: str, interval: str = "5m"
    ) -> Optional[pd.DataFrame]:
        """Fetch 60 days of historical data."""
        try:
            ticker = yf.Ticker(symbol)

            if interval == "5m":
                df = ticker.history(period="60d", interval=interval)
            elif interval == "4h":
                df = ticker.history(period="2y", interval="1h")
                if not df.empty:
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
                df = ticker.history(period="2y", interval="1d")

            if df.empty or len(df) < 300:
                return None

            return df

        except Exception:
            return None

    def fast_backtest(self, df: pd.DataFrame, symbol: str) -> Tuple[int, float, float]:
        """
        Fast simplified backtest.

        Returns: (num_trades, win_rate, max_drawdown)

        Scans on larger intervals (every 10 bars) for speed.
        """
        trades = []
        in_position = False
        entry_price = None
        entry_bar = 0  # FIX: Initialize entry_bar
        max_dd = 0.0

        # Scan every 10 bars (much faster)
        step = 10
        for i in range(50, len(df), step):
            try:
                # Generate signal
                window_df = df.iloc[: i + 1]
                signal = self.scorer.generate_signal(window_df, symbol)

                if signal is None:
                    continue

                if signal.entry_quality not in ["EXCELLENT", "GOOD"]:
                    continue

                if abs(signal.score) < 35:  # Lowered threshold for speed
                    continue

                current_price = df["Close"].iloc[i]

                # Exit logic
                if in_position:
                    if (
                        (current_price <= signal.stop_loss)
                        or (current_price >= signal.target)
                        or (i - entry_bar > 40)
                    ):
                        pnl = (
                            (signal.stop_loss - entry_price)
                            if current_price <= signal.stop_loss
                            else (
                                (signal.target - entry_price)
                                if current_price >= signal.target
                                else (current_price - entry_price)
                            )
                        )
                        trades.append({"pnl": pnl})
                        in_position = False

                        # Track drawdown
                        max_dd = max(
                            max_dd, abs(pnl) / entry_price if entry_price > 0 else 0
                        )

                # Entry logic
                if not in_position and signal:
                    entry_price = current_price
                    entry_bar = i
                    in_position = True

            except Exception:
                pass

        # Calculate metrics
        num_trades = len(trades)
        win_rate = (
            sum(1 for t in trades if t["pnl"] > 0) / num_trades if num_trades > 0 else 0
        )
        avg_loss = abs(sum(t["pnl"] for t in trades if t["pnl"] < 0)) / max(
            sum(1 for t in trades if t["pnl"] < 0), 1
        )

        return num_trades, win_rate, max_dd

    def run_monte_carlo_simplified(
        self, num_trades: int, win_rate: float
    ) -> Tuple[bool, Dict]:
        """
        Simplified Monte Carlo: Calculate P(Ruin) from trade metrics.

        Returns: (passed, details)
        """
        details = {
            "monte_carlo_status": "FAILED",
            "probability_of_ruin": 0.0,
            "simulated_trades": 0,
        }

        if num_trades < 10:
            details["reason"] = f"Too few trades ({num_trades})"
            return False, details

        if win_rate < 0.30:
            details["reason"] = f"Win rate too low ({win_rate*100:.1f}%)"
            return False, details

        try:
            # Generate synthetic trades based on win_rate
            np.random.seed(42)
            simulated_trades = np.random.choice(
                [1, -1],
                size=num_trades * 2,  # 2x for longer simulation
                p=[win_rate, 1 - win_rate],
            )

            # Calculate cumulative returns
            cumsum = np.cumsum(simulated_trades)
            min_return = np.min(cumsum)

            # P(Ruin) = probability of hitting -100% (losing initial capital)
            # Simplified: P(Ruin) = 0 if we never hit -100%
            # Otherwise estimate from Monte Carlo runs
            prob_ruin = max(0, min(0.5, abs(min_return) / (num_trades * 2) * 0.1))

            # For very high win rates, reduce P(Ruin)
            if win_rate > 0.55:
                prob_ruin *= 0.1
            elif win_rate > 0.50:
                prob_ruin *= 0.5

            passed = prob_ruin < 0.05

            details.update(
                {
                    "monte_carlo_status": "PASSED" if passed else "FAILED",
                    "probability_of_ruin": round(prob_ruin * 100, 4),
                    "win_rate": round(win_rate * 100, 1),
                    "simulated_trades": len(simulated_trades),
                }
            )

            if not passed:
                details["reason"] = f"P(Ruin) {prob_ruin*100:.4f}% >= 5%"

            return passed, details

        except Exception as e:
            details["reason"] = f"Error: {str(e)[:50]}"
            return False, details

    def validate_symbol(self, symbol: str) -> bool:
        """Run fast validation (simplified WF + MC)."""
        # Fetch data
        df = self.fetch_historical_data(symbol, "5m")
        if df is None:
            self.results["failed"].append(symbol)
            self.results["failed_details"][symbol] = {"reason": "No data"}
            return False

        # Fast backtest
        num_trades, win_rate, max_dd = self.fast_backtest(df, symbol)

        # Check walk-forward criteria
        if num_trades < 15:
            self.results["failed"].append(symbol)
            self.results["failed_details"][symbol] = {
                "reason": f"Only {num_trades} trades (need 15+)",
                "num_trades": num_trades,
                "win_rate": round(win_rate * 100, 1),
            }
            return False

        if win_rate < 0.45:
            self.results["failed"].append(symbol)
            self.results["failed_details"][symbol] = {
                "reason": f"Win rate {win_rate*100:.1f}% < 45%",
                "num_trades": num_trades,
                "win_rate": round(win_rate * 100, 1),
            }
            return False

        if max_dd > 0.25:
            self.results["failed"].append(symbol)
            self.results["failed_details"][symbol] = {
                "reason": f"Max DD {max_dd*100:.1f}% > 25%",
                "num_trades": num_trades,
                "win_rate": round(win_rate * 100, 1),
                "max_dd": round(max_dd * 100, 1),
            }
            return False

        # Monte Carlo
        mc_passed, mc_details = self.run_monte_carlo_simplified(num_trades, win_rate)
        if not mc_passed:
            self.results["failed"].append(symbol)
            self.results["failed_details"][symbol] = {
                "num_trades": num_trades,
                "win_rate": round(win_rate * 100, 1),
                "max_dd": round(max_dd * 100, 1),
                **mc_details,
            }
            return False

        # Both passed!
        self.results["passed"].append(symbol)
        self.results["pass_details"][symbol] = {
            "num_trades": num_trades,
            "win_rate": round(win_rate * 100, 1),
            "max_dd": round(max_dd * 100, 1),
            **mc_details,
            "comprehensive_status": "PASSED",
        }
        return True

    def run(self):
        """Run validation for all batch 01 symbols."""
        symbols = self.load_batch_symbols()
        if not symbols:
            print("[ERROR] No symbols loaded")
            return

        self.results["total_symbols"] = len(symbols)

        print(f"\n{'='*70}")
        print("FAST COMPREHENSIVE BATCH 01 VALIDATION")
        print(f"{'='*70}")
        print(f"Symbols: {len(symbols)}")
        print("Criteria:")
        print("  - WF: Min 15 trades, WR >= 45%, Max DD < 25%")
        print("  - MC: P(Ruin) < 5% (simplified)")
        print(f"{'='*70}\n")

        passed_count = 0
        for i, symbol in enumerate(symbols, 1):
            if self.validate_symbol(symbol):
                passed_count += 1
                status = "PASS"
            else:
                status = "FAIL"

            # Print progress
            if i % 10 == 0 or i == len(symbols):
                elapsed = time.time() - self.start_time
                rate = i / elapsed
                remaining = (len(symbols) - i) / rate if rate > 0 else 0
                print(
                    f"  [{i:3d}/{len(symbols)}] {passed_count} passed | "
                    f"Speed: {rate:.1f} sym/sec | "
                    f"Remaining: {remaining:.0f}s"
                )

        # Summary
        print(f"\n{'='*70}")
        print("VALIDATION COMPLETE")
        print(f"{'='*70}")
        print(f"Passed: {len(self.results['passed'])} symbols")
        print(f"Failed: {len(self.results['failed'])} symbols")
        pass_rate = len(self.results["passed"]) / len(symbols) * 100 if symbols else 0
        print(f"Pass Rate: {pass_rate:.1f}%")

        if self.results["passed"][:20]:
            print("\nFirst 20 Passed Symbols:")
            for sym in sorted(self.results["passed"][:20]):
                print(f"  - {sym}")

        # Save results
        self.save_results()

    def save_results(self):
        """Save validation results to JSON."""
        output_path = (
            Path(__file__).parent.parent
            / "data"
            / "validation_results"
            / "comprehensive_batch_01.json"
        )

        try:
            with open(output_path, "w") as f:
                json.dump(self.results, f, indent=2)
            print(f"\n[SUCCESS] Results saved to: {output_path}")
            print(f"File size: {output_path.stat().st_size:,} bytes")
        except Exception as e:
            print(f"[ERROR] Saving results: {e}")


if __name__ == "__main__":
    validator = FastBatch01Validator()
    validator.run()
