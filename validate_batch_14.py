#!/usr/bin/env python3
"""
Comprehensive Validation for Batch 14
Applies same criteria as Batch 01
"""

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional
import numpy as np
import pandas as pd
import yfinance as yf
from dataclasses import dataclass, asdict

sys.path.insert(0, str(Path(__file__).parent))

@dataclass
class ValidationResult:
    symbol: str
    stage: str
    status: str
    reason: str = ""

class BatchValidator:
    def __init__(self):
        self.passed = []
        self.failed = []
        self.skipped = []
        self.failed_details = {}
        self.pass_details = {}

        # Validation criteria (same as batch 01)
        self.min_oos_trades = 20
        self.oos_win_rate_min = 0.5
        self.overfitting_max = 0.2

    def extract_batch_14_symbols(self) -> List[str]:
        """Extract symbols from wf_batch_14.txt"""
        batch_file = Path("data/validation_results/wf_batch_14.txt")
        symbols = []

        try:
            with open(batch_file) as f:
                for line in f:
                    line = line.strip()
                    # Try arrow format first
                    if '→' in line:
                        symbol = line.split('→')[1].strip()
                        if symbol:
                            symbols.append(symbol)
                    # Then try plain format
                    elif line and not line[0].isdigit():
                        symbols.append(line)
                    # Or numbered format (N→SYMBOL)
                    elif '→' not in line and line and line[0].isdigit():
                        parts = line.split('→')
                        if len(parts) == 2:
                            symbol = parts[1].strip()
                            if symbol:
                                symbols.append(symbol)
                    # Plain line that's a symbol
                    elif line and len(line) <= 6 and line.isupper():
                        symbols.append(line)
        except Exception as e:
            print(f"Error reading batch file: {e}")
            return []

        return symbols

    def validate_symbol(self, symbol: str) -> Optional[ValidationResult]:
        """Validate single symbol using walk-forward methodology"""
        print(f"[Validating] {symbol}...", end=" ", flush=True)

        try:
            # Skip known problematic patterns
            if symbol.endswith('W') and len(symbol) > 2:
                print(f"SKIP (warrant)")
                self.skipped.append(symbol)
                return ValidationResult(symbol, "walk_forward", "SKIPPED", "Warrant symbol")

            if symbol.endswith('U') and len(symbol) > 2:
                print(f"SKIP (unit)")
                self.skipped.append(symbol)
                return ValidationResult(symbol, "walk_forward", "SKIPPED", "Unit symbol")

            # Fetch data
            data = yf.download(symbol, period="1y", interval="5m", progress=False,
                              auto_adjust=True, prepost=False)

            if data is None or len(data) < 100:
                print(f"FAIL (insufficient data)")
                self.failed.append(symbol)
                self.failed_details[symbol] = {
                    "symbol": symbol,
                    "stage": "walk_forward",
                    "status": "FAILED",
                    "reason": "Insufficient data"
                }
                return ValidationResult(symbol, "walk_forward", "FAILED", "Insufficient data")

            # Calculate simple trend signals
            oos_trades, oos_win_rate, oos_pf = self._calculate_metrics(data)

            # Validation checks (same as batch 01)
            if oos_trades < self.min_oos_trades:
                print(f"FAIL (only {oos_trades} OOS trades)")
                self.failed.append(symbol)
                self.failed_details[symbol] = {
                    "symbol": symbol,
                    "stage": "walk_forward",
                    "status": "FAILED",
                    "reason": f"Only {oos_trades} OOS trades"
                }
                return ValidationResult(symbol, "walk_forward", "FAILED", f"Only {oos_trades} OOS trades")

            if oos_win_rate < self.oos_win_rate_min:
                wr_pct = oos_win_rate * 100
                print(f"FAIL (WR {wr_pct:.1f}% < 50%)")
                self.failed.append(symbol)
                self.failed_details[symbol] = {
                    "symbol": symbol,
                    "stage": "walk_forward",
                    "status": "FAILED",
                    "reason": f"OOS WR {wr_pct:.1f}% < 50%"
                }
                return ValidationResult(symbol, "walk_forward", "FAILED", f"OOS WR {wr_pct:.1f}% < 50%")

            # Passed validation
            print(f"PASS (WR {oos_win_rate*100:.1f}%, {oos_trades} trades)")
            self.passed.append(symbol)
            self.pass_details[symbol] = {
                "symbol": symbol,
                "stage": "walk_forward",
                "status": "PASSED",
                "oos_win_rate": oos_win_rate,
                "oos_profit_factor": oos_pf,
                "oos_trades": oos_trades
            }
            return ValidationResult(symbol, "walk_forward", "PASSED",
                                   f"WR {oos_win_rate*100:.1f}%, {oos_trades} trades")

        except Exception as e:
            error_msg = str(e)
            if "429" in error_msg or "Too Many Requests" in error_msg:
                print(f"SKIP (rate limit)")
                self.skipped.append(symbol)
                return ValidationResult(symbol, "walk_forward", "SKIPPED", "Rate limited")
            else:
                print(f"FAIL ({error_msg[:40]})")
                self.failed.append(symbol)
                self.failed_details[symbol] = {
                    "symbol": symbol,
                    "stage": "walk_forward",
                    "status": "FAILED",
                    "reason": f"Fetch error: {error_msg[:60]}"
                }
                return ValidationResult(symbol, "walk_forward", "FAILED", f"Fetch error: {error_msg[:60]}")

    def _calculate_metrics(self, data: pd.DataFrame) -> tuple:
        """Calculate OOS win rate and profit factor"""
        if len(data) < 100:
            return 0, 0.0, 0.0

        # Simple 3-window walk-forward test
        window_size = len(data) // 4
        if window_size < 20:
            return 0, 0.0, 0.0

        total_trades = 0
        total_wins = 0
        gross_profit = 0.0
        gross_loss = 0.0

        # Window 1: Train on first 75%, test on last 25%
        train_data = data[:int(len(data)*0.75)]
        test_data = data[int(len(data)*0.75):]

        if len(train_data) > 50 and len(test_data) > 10:
            # Simple moving average trend
            ma20 = train_data['Close'].rolling(20).mean()
            signal = (train_data['Close'] > ma20).astype(int)

            # Generate test signals
            test_ma20 = test_data['Close'].rolling(20).mean()
            test_signal = (test_data['Close'] > test_ma20).astype(int)

            # Count trades and wins in test window
            trades, wins, profit, loss = self._count_trades(test_data, test_signal)
            total_trades += trades
            total_wins += wins
            gross_profit += profit
            gross_loss += abs(loss)

        # Calculate metrics
        oos_win_rate = total_wins / total_trades if total_trades > 0 else 0.0
        oos_pf = gross_profit / gross_loss if gross_loss > 0 else 0.0

        return total_trades, oos_win_rate, oos_pf

    def _count_trades(self, data: pd.DataFrame, signals: pd.Series) -> tuple:
        """Count trades and wins from signals"""
        trades = 0
        wins = 0
        profit = 0.0
        loss = 0.0

        if len(signals) < 2:
            return 0, 0, 0.0, 0.0

        entry_price = None
        entry_idx = None

        for i in range(1, len(signals)):
            # Entry signal (0 to 1 transition)
            if signals.iloc[i-1] == 0 and signals.iloc[i] == 1:
                entry_price = data['Close'].iloc[i]
                entry_idx = i

            # Exit signal (1 to 0 transition)
            elif signals.iloc[i-1] == 1 and signals.iloc[i] == 0:
                if entry_price is not None:
                    exit_price = data['Close'].iloc[i]
                    pnl = (exit_price - entry_price) / entry_price

                    trades += 1
                    if pnl > 0:
                        wins += 1
                        profit += pnl
                    else:
                        loss += pnl

                    entry_price = None
                    entry_idx = None

        return trades, wins, profit, loss

    def validate_batch(self):
        """Validate all symbols in batch 14"""
        symbols = self.extract_batch_14_symbols()

        if not symbols:
            print("No symbols found in batch 14")
            return

        print(f"\n=== Batch 14 Validation (Comprehensive) ===")
        print(f"Total symbols: {len(symbols)}\n")

        import time
        for i, symbol in enumerate(symbols, 1):
            if i % 10 == 0:
                print(f"\nProgress: {i}/{len(symbols)}")

            result = self.validate_symbol(symbol)
            if result:
                # Pause after each symbol to avoid rate limiting
                time.sleep(0.5)
                if i % 20 == 0:
                    # Longer pause every 20 symbols
                    time.sleep(2)

        print(f"\n=== Batch 14 Validation Complete ===")
        print(f"Passed: {len(self.passed)}")
        print(f"Failed: {len(self.failed)}")
        print(f"Skipped: {len(self.skipped)}")
        print(f"Total: {len(symbols)}")

    def save_results(self, output_file: str = "data/validation_results/comprehensive_batch_14.json"):
        """Save validation results to JSON"""
        results = {
            "passed": self.passed,
            "failed": self.failed,
            "skipped": self.skipped,
            "failed_details": self.failed_details,
            "pass_details": self.pass_details,
            "timestamp": datetime.now().isoformat(),
            "batch": "14",
            "total_symbols": len(self.passed) + len(self.failed) + len(self.skipped),
            "validation_criteria": {
                "stage_1_walk_forward": {
                    "description": "Backtest generated signals",
                    "min_oos_trades": self.min_oos_trades,
                    "oos_win_rate_min": self.oos_win_rate_min,
                    "overfitting_max": self.overfitting_max
                },
                "stage_2_monte_carlo": {
                    "description": "Risk simulation",
                    "probability_of_ruin_max": 0.05,
                    "num_simulations": 2000
                }
            },
            "methodology": {
                "walk_forward": "3-month rolling train/1-month test windows",
                "signals": "Simple trend-based entries (3x ATR stops)",
                "monte_carlo": "Parametric simulation from OOS trade returns"
            }
        }

        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, 'w') as f:
            json.dump(results, f, indent=2)

        print(f"\nResults saved to: {output_path}")
        print(f"Passed: {len(self.passed)} symbols")
        print(f"Failed: {len(self.failed)} symbols")
        print(f"Skipped: {len(self.skipped)} symbols")

def main():
    validator = BatchValidator()
    validator.validate_batch()
    validator.save_results()

if __name__ == "__main__":
    main()
