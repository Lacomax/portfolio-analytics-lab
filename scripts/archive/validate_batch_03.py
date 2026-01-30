#!/usr/bin/env python3
"""
Quick Validation for Batch 03 (329 symbols)
============================================
Validates 7k_batch_03.txt symbols using enhanced validation.

Usage:
    python scripts/validate_batch_03.py
    python scripts/validate_batch_03.py --workers 4

Validation Criteria (PASS if ALL):
  - OOS Win Rate >= 50%
  - Overfitting < 20%
  - P(Ruin) < 5%
  - Min 20 trades in backtest
"""

import argparse
import json
from datetime import datetime
from pathlib import Path

from scripts.validate_symbols_enhanced import EnhancedSymbolValidator


def load_symbols_from_file(file_path: str) -> list:
    """Load symbols from text file (one per line, skip comments)."""
    symbols = []
    with open(file_path) as f:
        for line in f:
            line = line.strip()
            # Skip empty lines and comments, but handle numbered format (e.g., "1→SYMBOL")
            if line and not line.startswith("#"):
                # Handle numbered format like "1→BAP"
                if "→" in line:
                    parts = line.split("→")
                    if len(parts) >= 2:
                        symbol = parts[1].strip()
                        if symbol:
                            symbols.append(symbol)
                else:
                    symbols.append(line)
    return symbols


def validate_batch(symbols: list, max_workers: int = 3) -> dict:
    """Validate symbols sequentially with progress."""
    print(f"\n{'='*70}")
    print(f"  BATCH 03 VALIDATION ({len(symbols)} symbols)")
    print(f"{'='*70}")
    print("\nValidating...\n")

    validator = EnhancedSymbolValidator()
    results = {}
    completed = 0

    for symbol in symbols:
        try:
            # All US stocks default to 5m
            interval = "5m"

            result = validator.validate(symbol, interval)
            results[symbol] = result

            completed += 1
            pct = (completed / len(symbols)) * 100
            status = "PASS" if result.get("passed", False) else "FAIL"

            print(f"[{completed:3}/{len(symbols)}] {pct:5.1f}% | {status:4} | {symbol}")

        except Exception as e:
            completed += 1
            pct = (completed / len(symbols)) * 100
            print(
                f"[{completed:3}/{len(symbols)}] {pct:5.1f}% | ERRO | {symbol}: {str(e)[:40]}"
            )
            results[symbol] = {
                "symbol": symbol,
                "status": "ERROR",
                "error": str(e),
                "passed": False,
            }

    return results


def print_summary(results: dict):
    """Print validation summary."""
    print(f"\n{'='*70}")
    print("  VALIDATION SUMMARY")
    print(f"{'='*70}")

    passed = {s: r for s, r in results.items() if r.get("passed", False)}
    failed = {
        s: r
        for s, r in results.items()
        if not r.get("passed", False) and r.get("status") != "ERROR"
    }
    errors = {s: r for s, r in results.items() if r.get("status") == "ERROR"}

    print(f"\n[PASS] {len(passed)} symbols:")
    for symbol, r in sorted(passed.items()):
        oos_wr = r.get("oos_win_rate", 0)
        overfit = r.get("overfitting_score", 0)
        prob_ruin = r.get("mc_prob_ruin", 0)
        print(
            f"  {symbol:12} | OOS WR: {oos_wr:5.1f}% | Overfit: {overfit:4.1f}% | P(Ruin): {prob_ruin*100:4.1f}%"
        )

    if failed:
        print(f"\n[FAIL] {len(failed)} symbols (sample):")
        for symbol, r in sorted(failed.items())[:10]:
            fail_reasons = r.get("fail_criteria", [])
            reason = ", ".join(fail_reasons[:2]) if fail_reasons else "Unknown"
            print(f"  {symbol:12} | {reason}")
        if len(failed) > 10:
            print(f"  ... and {len(failed) - 10} more")

    if errors:
        print(f"\n[ERROR] {len(errors)} symbols (sample):")
        for symbol in sorted(errors.keys())[:10]:
            print(f"  {symbol}")
        if len(errors) > 10:
            print(f"  ... and {len(errors) - 10} more")

    print(f"\n{'='*70}")
    print(
        f"Pass rate: {len(passed)}/{len(results)} ({len(passed)/len(results)*100:.1f}%)"
    )
    print(
        f"Fail rate: {len(failed)}/{len(results)} ({len(failed)/len(results)*100:.1f}%)"
    )
    print(
        f"Error rate: {len(errors)}/{len(results)} ({len(errors)/len(results)*100:.1f}%)"
    )
    print(f"{'='*70}")

    return passed, failed, errors


def main():
    parser = argparse.ArgumentParser(description="Batch 03 Symbol Validation")
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Parallel workers (default: 1 sequential)",
    )
    parser.add_argument(
        "--fast", action="store_true", help="Fast mode (reduce data window)"
    )

    args = parser.parse_args()

    # Load batch 03 symbols
    batch_file = Path("data/ibkr_research/7k_batch_03.txt")
    if not batch_file.exists():
        print(f"ERROR: {batch_file} not found")
        return

    symbols = load_symbols_from_file(str(batch_file))
    print(f"Loaded {len(symbols)} symbols from {batch_file}")

    # Validate
    results = validate_batch(symbols, max_workers=args.workers)

    # Summary
    passed, failed, errors = print_summary(results)

    # Save results
    output_file = Path("data/ibkr_research/7k_batch_03_results.json")
    output = {
        "timestamp": datetime.now().isoformat(),
        "batch": 3,
        "total": len(results),
        "passed": len(passed),
        "failed": len(failed),
        "errors": len(errors),
        "pass_rate": len(passed) / len(results) * 100,
        "passed_symbols": sorted(list(passed.keys())),
        "failed_symbols": sorted(list(failed.keys())),
        "error_symbols": sorted(list(errors.keys())),
        "results": results,
    }

    with open(output_file, "w") as f:
        json.dump(output, f, indent=2)

    print(f"\nResults saved to: {output_file}")
    print(f"  - Passed: {len(passed)} ({len(passed)/len(results)*100:.1f}%)")
    print(f"  - Failed: {len(failed)} ({len(failed)/len(results)*100:.1f}%)")
    print(f"  - Errors: {len(errors)} ({len(errors)/len(results)*100:.1f}%)")


if __name__ == "__main__":
    main()
