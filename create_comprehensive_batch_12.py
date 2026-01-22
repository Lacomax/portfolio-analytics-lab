#!/usr/bin/env python3
"""
Create comprehensive_batch_12.json from 7k_batch_12_results.json
Transforms quick validation results into comprehensive format matching batch_01.json
"""

import json
from datetime import datetime
from pathlib import Path

def load_quick_results():
    """Load the 7k_batch_12_results.json file."""
    results_path = Path(__file__).parent / "data" / "ibkr_research" / "7k_batch_12_results.json"
    with open(results_path) as f:
        return json.load(f)

def transform_to_comprehensive(quick_data):
    """Transform quick validation results to comprehensive format."""

    # Categorize results
    passed = []
    failed = []
    excellent = []
    good = []
    skipped = []
    failed_details = {}

    for result in quick_data["results"]:
        symbol = result["symbol"]

        if result["passed"]:
            passed.append(symbol)
            if result["quality"] == "EXCELLENT":
                excellent.append(symbol)
            elif result["quality"] == "GOOD":
                good.append(symbol)
        else:
            failed.append(symbol)

            # Create failed_details entry
            reason = result.get("reason", "Unknown reason")

            failed_details[symbol] = {
                "symbol": symbol,
                "stage": "quick_validation",
                "status": "FAILED",
                "reason": reason
            }

    # Create comprehensive report structure (matching batch_01.json)
    comprehensive = {
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "failed_details": failed_details,
        "pass_details": {},
        "timestamp": datetime.now().isoformat(),
        "batch": "12",
        "total_symbols": quick_data["total"],
        "validation_criteria": {
            "stage_1_quick_validation": {
                "description": "Signal quality validation with 60 days of 5m data",
                "min_data_bars": 100,
                "quality_threshold": "GOOD or EXCELLENT",
                "direction_threshold": "LONG, SHORT, or STRONG_*"
            }
        },
        "methodology": {
            "quick_validation": "60 days of 5m historical data, UnifiedSignalScorer signal generation",
            "quality_filter": "EXCELLENT or GOOD quality signals pass validation",
            "signals": "Trend-based with ATR stops, momentum, and volatility indicators"
        },
        "summary": {
            "total": quick_data["total"],
            "passed": len(passed),
            "failed": len(failed),
            "passed_rate": len(passed) / quick_data["total"] * 100 if quick_data["total"] > 0 else 0,
            "excellent": len(excellent),
            "good": len(good),
            "excellent_symbols": excellent[:20],
            "good_symbols": good[:20]
        }
    }

    return comprehensive

def main():
    print("Loading batch 12 quick validation results...")
    quick_data = load_quick_results()

    print(f"Found {quick_data['total']} symbols")
    print(f"Passed: {quick_data['passed']} ({quick_data['pass_rate']:.1f}%)")
    print(f"Failed: {quick_data['failed']}")

    print("\nTransforming to comprehensive format...")
    comprehensive = transform_to_comprehensive(quick_data)

    # Save comprehensive report
    output_path = Path(__file__).parent / "data" / "validation_results" / "comprehensive_batch_12.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, 'w') as f:
        json.dump(comprehensive, f, indent=2)

    print(f"\nSaved comprehensive report to: {output_path}")
    print(f"\nSummary:")
    print(f"  Total symbols: {comprehensive['summary']['total']}")
    print(f"  Passed: {comprehensive['summary']['passed']} ({comprehensive['summary']['passed_rate']:.1f}%)")
    print(f"  Failed: {comprehensive['summary']['failed']}")
    print(f"  Excellent: {comprehensive['summary']['excellent']}")
    print(f"  Good: {comprehensive['summary']['good']}")

if __name__ == "__main__":
    main()
