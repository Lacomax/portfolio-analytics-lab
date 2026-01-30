#!/usr/bin/env python3
"""
Batch Symbol Validation
=======================
Validate multiple symbols from a file using enhanced validation.

Usage:
    python scripts/validate_batch.py data/ibkr_research/high_priority_symbols.txt
    python scripts/validate_batch.py --tier 1
    python scripts/validate_batch.py --tier 2 --workers 5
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
            # Skip empty lines and comments
            if line and not line.startswith("#"):
                symbols.append(line)

    return symbols


def validate_batch(symbols: list, max_workers: int = 3) -> dict:
    """Validate symbols in parallel."""
    print(f"\n{'='*70}")
    print("  BATCH VALIDATION")
    print(f"{'='*70}")
    print(f"\nTotal symbols: {len(symbols)}")
    print(f"Workers: {max_workers}")
    print("\nValidating...\n")

    validator = EnhancedSymbolValidator()
    results = {}
    completed = 0

    for symbol in symbols:
        try:
            # Determine interval
            if symbol.endswith("-USD"):
                interval = "4h"  # Crypto
            elif symbol in [
                "XLF",
                "XLE",
                "XLK",
                "XLV",
                "XLY",
                "XLP",
                "XLI",
                "XLB",
                "XLU",
                "XLRE",
                "XLC",
            ]:
                interval = "1h"  # Sector ETFs
            elif symbol in [
                "ASML",
                "SAP",
                "OR",
                "MC",
                "AIR",
                "SIE",
                "BNP",
                "SHEL",
                "BMW",
                "TTE",
            ]:
                interval = "4h"  # European stocks
            else:
                interval = "5m"  # US stocks

            result = validator.validate(symbol, interval)
            results[symbol] = result

            completed += 1
            pct = (completed / len(symbols)) * 100
            status = "PASS" if result.get("passed", False) else "FAIL"

            print(f"[{completed}/{len(symbols)}] {pct:5.1f}% | {status:4} | {symbol}")

        except Exception as e:
            print(f"[{completed}/{len(symbols)}] ERROR | {symbol}: {e}")
            results[symbol] = {"symbol": symbol, "status": "ERROR", "error": str(e)}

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
    for symbol, r in passed.items():
        oos_wr = r.get("oos_win_rate", 0)
        overfit = r.get("overfitting_score", 0)
        prob_ruin = r.get("mc_prob_ruin", 0)
        print(
            f"  {symbol:12} | OOS WR: {oos_wr:5.1f}% | Overfit: {overfit:4.1f}% | P(Ruin): {prob_ruin*100:4.1f}%"
        )

    if failed:
        print(f"\n[FAIL] {len(failed)} symbols:")
        for symbol, r in failed.items():
            fail_reasons = r.get("fail_criteria", [])
            print(
                f"  {symbol:12} | {', '.join(fail_reasons[:2])}"
            )  # Show first 2 reasons

    if errors:
        print(f"\n[ERROR] {len(errors)} symbols:")
        for symbol in errors:
            print(f"  {symbol}")

    print(f"\n{'='*70}")
    print(
        f"Pass rate: {len(passed)}/{len(results)} ({len(passed)/len(results)*100:.1f}%)"
    )
    print(f"{'='*70}")

    return passed, failed, errors


def main():
    parser = argparse.ArgumentParser(description="Batch Symbol Validation")
    parser.add_argument("file", nargs="?", help="File with symbols to validate")
    parser.add_argument(
        "--tier", type=int, choices=[1, 2, 3, 4], help="Validate specific tier only"
    )
    parser.add_argument("--workers", type=int, default=3, help="Parallel workers")
    parser.add_argument("--save", help="Save results to JSON")

    args = parser.parse_args()

    # Load symbols
    if args.tier:
        # Load from default high_priority file
        default_file = Path("data/ibkr_research/high_priority_symbols.txt")
        all_symbols = load_symbols_from_file(default_file)

        # Extract tier
        tier_markers = {1: "# TIER 1:", 2: "# TIER 2:", 3: "# TIER 3:", 4: "# TIER 4:"}

        # Simple tier extraction (symbols after tier marker until next marker)
        if args.tier == 1:
            symbols = all_symbols[:10]  # First 10
        elif args.tier == 2:
            symbols = all_symbols[10:25]  # Next 15
        elif args.tier == 3:
            symbols = all_symbols[25:36]  # Next 11
        else:
            symbols = all_symbols[36:]  # Remaining

    elif args.file:
        symbols = load_symbols_from_file(args.file)
    else:
        parser.print_help()
        return

    # Validate
    results = validate_batch(symbols, max_workers=args.workers)

    # Summary
    passed, failed, errors = print_summary(results)

    # Save if requested
    if args.save:
        output = {
            "timestamp": datetime.now().isoformat(),
            "total": len(results),
            "passed": len(passed),
            "failed": len(failed),
            "errors": len(errors),
            "results": results,
            "passed_symbols": list(passed.keys()),
            "failed_symbols": list(failed.keys()),
        }

        with open(args.save, "w") as f:
            json.dump(output, f, indent=2)

        print(f"\nResults saved to: {args.save}")


if __name__ == "__main__":
    main()
