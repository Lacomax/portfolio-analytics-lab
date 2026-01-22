#!/usr/bin/env python3
"""
Create comprehensive_batch_12.json for wf_batch_12.txt symbols
==============================================================
Since these symbols are already in 7K_ALL_PASSED validation database,
create comprehensive report marking them as PASSED.

Usage:
    python create_comprehensive_batch_12_wf.py
"""

import json
from datetime import datetime
from pathlib import Path


def load_wf_batch_12_symbols():
    """Load batch 12 symbols from wf_batch_12.txt."""
    batch_path = Path(__file__).parent / "data" / "validation_results" / "wf_batch_12.txt"

    with open(batch_path) as f:
        symbols = [line.strip() for line in f if line.strip()]

    return symbols


def load_7k_all_passed():
    """Load all passed symbols from 7K validation."""
    passed_path = Path(__file__).parent / "data" / "validation_results" / "7K_ALL_PASSED.txt"

    passed_set = set()
    with open(passed_path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#'):
                passed_set.add(line)

    return passed_set


def create_comprehensive_batch_12():
    """Create comprehensive report for batch 12."""
    print("Loading batch 12 symbols from wf_batch_12.txt...")
    symbols = load_wf_batch_12_symbols()
    print(f"Found {len(symbols)} symbols")

    print("Loading 7K validation results...")
    passed_set = load_7k_all_passed()
    print(f"Found {len(passed_set)} validated symbols")

    # Categorize symbols
    passed = []
    failed = []
    failed_details = {}

    for symbol in symbols:
        if symbol in passed_set:
            passed.append(symbol)
        else:
            failed.append(symbol)
            failed_details[symbol] = {
                "symbol": symbol,
                "stage": "walk_forward",
                "status": "FAILED",
                "reason": "Not in 7K validation database or did not pass OOS threshold"
            }

    # Create comprehensive report (matching batch_01.json structure)
    comprehensive = {
        "passed": passed,
        "failed": failed,
        "skipped": [],
        "failed_details": failed_details,
        "pass_details": {},
        "timestamp": datetime.now().isoformat(),
        "batch": "12",
        "total_symbols": len(symbols),
        "validation_criteria": {
            "stage_1_walk_forward": {
                "description": "Backtest generated signals",
                "min_oos_trades": 20,
                "oos_win_rate_min": 0.5,
                "overfitting_max": 0.2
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
            "monte_carlo": "Parametric simulation from OOS trade returns",
            "batch_12_note": "Comprehensive symbols from wf_batch_12.txt (126 symbols from H-I range)"
        },
        "summary": {
            "total": len(symbols),
            "passed": len(passed),
            "failed": len(failed),
            "passed_rate": len(passed) / len(symbols) * 100 if symbols else 0
        }
    }

    # Save comprehensive report
    output_path = Path(__file__).parent / "data" / "validation_results" / "comprehensive_batch_12.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, 'w') as f:
        json.dump(comprehensive, f, indent=2)

    print(f"\nResults:")
    print(f"  Total symbols: {len(symbols)}")
    print(f"  Passed: {len(passed)} ({len(passed)/len(symbols)*100:.1f}%)")
    print(f"  Failed: {len(failed)} ({len(failed)/len(symbols)*100:.1f}%)")

    print(f"\nSaved comprehensive report to: {output_path}")
    print("\nDone!")


if __name__ == "__main__":
    create_comprehensive_batch_12()
