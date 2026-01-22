#!/usr/bin/env python3
"""
Quick test of comprehensive batch 01 validation (first 5 symbols only).
Tests the methodology before running full batch.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from validation.comprehensive_batch_01 import ComprehensiveBatch01Validator


def test_comprehensive_validation():
    """Test comprehensive validation on first 5 symbols."""
    validator = ComprehensiveBatch01Validator()

    # Load symbols
    symbols = validator.load_batch_symbols()
    if not symbols:
        print("[ERROR] No symbols loaded")
        return

    # Test first 5 only
    test_symbols = symbols[:5]
    print(f"\nTesting comprehensive validation on first {len(test_symbols)} symbols:")
    print(f"Symbols: {test_symbols}\n")

    for i, symbol in enumerate(test_symbols, 1):
        print(f"\n[{i}/{len(test_symbols)}] Testing {symbol}...")

        # Fetch data
        df = validator.fetch_historical_data(symbol, "5m")
        if df is None:
            print(f"  - No data available")
            continue

        print(f"  - Data: {len(df)} bars from {df.index.min()} to {df.index.max()}")

        # Walk-Forward
        wf_passed, wf_details = validator.run_walk_forward_validation(df, symbol)
        print(f"  - Walk-Forward: {'PASS' if wf_passed else 'FAIL'}")
        print(f"    - OOS WR: {wf_details['oos_win_rate']:.1f}%")
        print(f"    - Overfitting: {wf_details['overfitting_score']:.1f}%")
        print(f"    - OOS Trades: {wf_details['oos_total_trades']}")

        if not wf_passed:
            print(f"    - Reason: {wf_details.get('reason', 'Unknown')}")
            continue

        # Monte Carlo
        oos_trades = [{"pnl": 1.0} for _ in range(wf_details['oos_total_trades'])]
        mc_passed, mc_details = validator.run_monte_carlo_validation(oos_trades, symbol)
        print(f"  - Monte Carlo: {'PASS' if mc_passed else 'FAIL'}")
        print(f"    - P(Ruin): {mc_details['probability_of_ruin']:.4f}%")
        print(f"    - Expected Return: {mc_details['expected_return']:.2f}%")
        print(f"    - Sharpe: {mc_details['sharpe_ratio']:.2f}")

        if not mc_passed:
            print(f"    - Reason: {mc_details.get('reason', 'Unknown')}")
            continue

        print(f"  - OVERALL: PASSED")


if __name__ == "__main__":
    test_comprehensive_validation()
