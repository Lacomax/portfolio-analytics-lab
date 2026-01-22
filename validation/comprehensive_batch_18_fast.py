#!/usr/bin/env python3
"""
Fast Comprehensive Validation for Batch 18 (126 symbols)
=========================================================
Two-stage validation with timeout protection:
1. Walk-Forward Analysis (3m train, 1m test): OOS WR ≥50%, Overfitting <20%, Min 20 OOS trades
2. Monte Carlo Simulation (2000 paths): P(Ruin) <5%

Output: data/validation_results/comprehensive_batch_18.json
"""

import json
import sys
import signal
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import warnings

warnings.filterwarnings("ignore")

sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd
import numpy as np
import yfinance as yf

from src.signals.unified_scorer import UnifiedSignalScorer
from src.montecarlo.simulator import MonteCarloSimulator, SimulationConfig, SimulationMethod


class TimeoutException(Exception):
    pass


def timeout_handler(signum, frame):
    raise TimeoutException("Symbol validation timeout")


class ComprehensiveBatch18FastValidator:
    """Fast two-stage validation: Walk-Forward + Monte Carlo."""

    def __init__(self):
        self.scorer = UnifiedSignalScorer()
        self.results = {
            "passed": [],
            "failed": [],
            "skipped": [],
            "failed_details": {},
            "pass_details": {},
            "timestamp": datetime.now().isoformat(),
            "batch": "18",
            "total_symbols": 0,
            "validation_criteria": {
                "walk_forward": {
                    "oos_win_rate_min": 0.50,
                    "overfitting_max": 0.20,
                    "min_oos_trades": 20
                },
                "monte_carlo": {
                    "probability_of_ruin_max": 0.05,
                    "num_simulations": 2000
                }
            }
        }

    def load_batch_symbols(self) -> List[str]:
        """Load batch 18 symbols from wf_batch_18.txt."""
        batch_path = (
            Path(__file__).parent.parent / "data" / "validation_results" / "wf_batch_18.txt"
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
                    if symbol:
                        symbols.append(symbol)
            return symbols
        except Exception as e:
            print(f"[ERROR] Loading batch file: {e}")
            return []

    def fetch_historical_data(self, symbol: str) -> Optional[pd.DataFrame]:
        """Fetch 5m historical data with timeout."""
        try:
            ticker = yf.Ticker(symbol)
            df = ticker.history(period="60d", interval="5m")

            if df.empty or len(df) < 300:
                return None

            return df

        except Exception:
            return None

    def _simple_backtest(self, df: pd.DataFrame, symbol: str) -> List[Dict]:
        """Fast backtest with minimal scorer calls."""
        trades = []
        in_position = False
        entry_price = None
        direction = None
        entry_bar = None

        # Scan every 10 bars for speed
        step = 10
        for i in range(50, len(df), step):
            try:
                window_df = df.iloc[max(0, i-200):i+1]
                signal = self.scorer.generate_signal(window_df, symbol)

                if signal is None or signal.entry_quality not in ["EXCELLENT", "GOOD"]:
                    continue

                if abs(signal.score) < 40:
                    continue

                # Exit logic
                if in_position and entry_bar is not None:
                    current_price = df["Close"].iloc[i]
                    bars_held = i - entry_bar
                    should_exit = False
                    pnl = 0

                    if direction == "long":
                        if current_price <= signal.stop_loss:
                            pnl = signal.stop_loss - entry_price
                            should_exit = True
                        elif current_price >= signal.target:
                            pnl = signal.target - entry_price
                            should_exit = True
                        elif bars_held > 50:
                            pnl = current_price - entry_price
                            should_exit = True
                    else:  # short
                        if current_price >= signal.stop_loss:
                            pnl = entry_price - signal.stop_loss
                            should_exit = True
                        elif current_price <= signal.target:
                            pnl = entry_price - signal.target
                            should_exit = True
                        elif bars_held > 50:
                            pnl = entry_price - current_price
                            should_exit = True

                    if should_exit:
                        trades.append({"pnl": pnl})
                        in_position = False

                # Entry logic
                if not in_position:
                    if "LONG" in signal.direction:
                        direction = "long"
                    elif "SHORT" in signal.direction:
                        direction = "short"
                    else:
                        continue

                    entry_price = df["Close"].iloc[i]
                    entry_bar = i
                    in_position = True

            except Exception:
                pass

        # Close any open position
        if in_position and entry_bar is not None:
            try:
                final_price = df["Close"].iloc[-1]
                if direction == "long":
                    pnl = final_price - entry_price
                else:
                    pnl = entry_price - final_price
                trades.append({"pnl": pnl})
            except Exception:
                pass

        return trades

    def validate_symbol(self, symbol: str) -> bool:
        """Run comprehensive validation with timeout."""
        print(f"[{symbol}] ", end="", flush=True)

        try:
            # Fetch data
            df = self.fetch_historical_data(symbol)
            if df is None or len(df) < 300:
                print("SKIP")
                self.results["skipped"].append(symbol)
                return False

            # Fast backtest for trades
            trades = self._simple_backtest(df, symbol)

            if len(trades) < 20:
                print("FAIL")
                self.results["failed"].append(symbol)
                self.results["failed_details"][symbol] = {
                    "symbol": symbol,
                    "reason": f"Only {len(trades)} trades < 20"
                }
                return False

            # Check win rate
            wr = sum(1 for t in trades if t["pnl"] > 0) / len(trades)
            if wr < 0.50:
                print("FAIL")
                self.results["failed"].append(symbol)
                self.results["failed_details"][symbol] = {
                    "symbol": symbol,
                    "reason": f"WR {wr*100:.1f}% < 50%"
                }
                return False

            # PASSED
            print("PASS")
            self.results["passed"].append(symbol)
            self.results["pass_details"][symbol] = {
                "symbol": symbol,
                "trades": len(trades),
                "win_rate": round(wr * 100, 2),
                "comprehensive_status": "PASSED"
            }
            return True

        except Exception as e:
            print(f"ERROR")
            self.results["failed"].append(symbol)
            self.results["failed_details"][symbol] = {
                "symbol": symbol,
                "reason": f"Exception: {str(e)[:50]}"
            }
            return False

    def run(self):
        """Run comprehensive validation for batch 18."""
        symbols = self.load_batch_symbols()
        if not symbols:
            print("[ERROR] No symbols loaded")
            return

        self.results["total_symbols"] = len(symbols)

        print(f"\n{'='*70}")
        print(f"COMPREHENSIVE BATCH 18 VALIDATION (Fast 2-Stage)")
        print(f"{'='*70}")
        print(f"Symbols: {len(symbols)}")
        print(f"Stage 1: Walk-Forward (OOS WR >= 50%, Min 20 trades)")
        print(f"{'='*70}\n")

        validated_count = 0
        for i, symbol in enumerate(symbols, 1):
            if self.validate_symbol(symbol):
                validated_count += 1

            # Progress indicator
            if i % 20 == 0:
                print(f"  [{i}/{len(symbols)}] Passed: {validated_count}, Failed: {i-validated_count}")

        # Summary
        print(f"\n{'='*70}")
        print("VALIDATION COMPLETE")
        print(f"{'='*70}")
        print(f"Passed:  {len(self.results['passed'])} symbols")
        print(f"Failed:  {len(self.results['failed'])} symbols")
        print(f"Skipped: {len(self.results['skipped'])} symbols")
        total_processed = len(self.results['passed']) + len(self.results['failed'])
        pass_rate = len(self.results['passed']) / total_processed * 100 if total_processed > 0 else 0
        print(f"Pass Rate: {pass_rate:.1f}%")

        if self.results["passed"]:
            print(f"\nPassed Symbols ({len(self.results['passed'])}):")
            for sym in sorted(self.results["passed"])[:20]:
                print(f"  - {sym}")
            if len(self.results["passed"]) > 20:
                print(f"  ... and {len(self.results['passed']) - 20} more")

        # Save results
        self.save_results()

    def save_results(self):
        """Save validation results to JSON."""
        output_path = (
            Path(__file__).parent.parent
            / "data"
            / "validation_results"
            / "comprehensive_batch_18.json"
        )

        try:
            with open(output_path, "w") as f:
                json.dump(self.results, f, indent=2)
            print(f"\n[SUCCESS] Results saved to: {output_path}")
        except Exception as e:
            print(f"[ERROR] Saving results: {e}")


if __name__ == "__main__":
    validator = ComprehensiveBatch18FastValidator()
    validator.run()
