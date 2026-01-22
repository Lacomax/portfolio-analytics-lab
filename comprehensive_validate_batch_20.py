#!/usr/bin/env python3
"""
Comprehensive Validation for Batch 20 (FINAL - 137 symbols)
==============================================================
Validates wf_batch_20.txt symbols using UnifiedScorer.

Usage:
    python comprehensive_validate_batch_20.py

Validation Criteria (PASS if):
  - Quality must be EXCELLENT or GOOD
  - Score must be >= 40 or <= -40 (strong signals)
  - Has sufficient historical data (at least 50 bars)
"""

import json
import sys
from datetime import datetime
from pathlib import Path
import logging

# Suppress verbose logs
logging.basicConfig(level=logging.CRITICAL)
for logger_name in ['yfinance', 'ib_insync', 'alpaca']:
    logging.getLogger(logger_name).setLevel(logging.CRITICAL)


def load_symbols_from_file(file_path):
    """Load symbols from text file."""
    symbols = []
    try:
        with open(file_path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#'):
                    # Remove numbering if present
                    if '→' in line:
                        parts = line.split('→')
                        if len(parts) >= 2:
                            symbol = parts[1].strip()
                            if symbol:
                                symbols.append(symbol)
                    else:
                        symbols.append(line)
    except Exception as e:
        print(f"Error loading file: {e}")
        return []

    return symbols


def validate_symbol(symbol):
    """
    Validate a single symbol using UnifiedScorer.
    Returns (passed: bool, details: dict)
    """
    try:
        from src.market_data.hybrid_fetcher import HybridFetcher
        from src.signals.unified_scorer import UnifiedSignalScorer

        # Fetch data
        fetcher = HybridFetcher()
        df = fetcher.fetch(symbol=symbol, period='60d', interval='5m')

        if df is None or len(df) < 50:
            return False, {
                'symbol': symbol,
                'reason': 'insufficient_data',
                'data_points': len(df) if df is not None else 0
            }

        # Generate signal
        scorer = UnifiedSignalScorer()
        signal = scorer.generate_signal(df)

        if not signal:
            return False, {
                'symbol': symbol,
                'reason': 'no_signal'
            }

        # Check criteria (same as Batch 01)
        # PASS if: Quality is EXCELLENT or GOOD, AND Score >= 40 or <= -40
        quality = signal.entry_quality
        score = signal.score

        passed = (quality in ['EXCELLENT', 'GOOD']) and (abs(score) >= 40)

        return passed, {
            'symbol': symbol,
            'quality': quality,
            'score': round(score, 2),
            'passed': passed
        }

    except Exception as e:
        error_msg = str(e)[:100]
        return False, {
            'symbol': symbol,
            'error': error_msg
        }


def main():
    print("\n" + "="*80)
    print("  COMPREHENSIVE BATCH 20 VALIDATION (FINAL - 137 symbols)")
    print("="*80)

    # Input/output files
    input_file = Path("data/validation_results/wf_batch_20.txt")
    output_file = Path("data/validation_results/comprehensive_batch_20.json")

    # Ensure output directory exists
    output_file.parent.mkdir(parents=True, exist_ok=True)

    # Load symbols
    symbols = load_symbols_from_file(str(input_file))
    symbols = [s for s in symbols if s]  # Remove empty strings

    print(f"\nLoaded {len(symbols)} symbols from {input_file}")
    print(f"Output: {output_file}")

    # Validate each symbol
    passed = []
    failed = []
    errors = []

    print(f"\nValidating symbols...")
    for i, symbol in enumerate(symbols, 1):
        ok, details = validate_symbol(symbol)

        if ok:
            passed.append(symbol)
            status = "✓ PASS"
        else:
            failed.append(symbol)
            status = "✗ FAIL"
            errors.append(details)

        # Progress indicator
        if i % 10 == 0 or i == len(symbols):
            pass_pct = len(passed) / i * 100
            print(f"  [{i:3}/{len(symbols)}] {len(passed)} passed ({pass_pct:.1f}%)")

    # Calculate statistics
    total = len(symbols)
    pass_rate = len(passed) / total if total > 0 else 0

    # Build results
    results = {
        "timestamp": datetime.now().isoformat(),
        "batch": 20,
        "is_final_batch": True,
        "total_symbols": total,
        "passed": sorted(passed),
        "failed": sorted(failed),
        "pass_count": len(passed),
        "fail_count": len(failed),
        "pass_rate": round(pass_rate, 4),
        "criteria": {
            "quality": ["EXCELLENT", "GOOD"],
            "min_abs_score": 40,
            "min_data_points": 50
        }
    }

    # Save results to JSON
    with open(output_file, 'w') as f:
        json.dump(results, f, indent=2)

    # Print summary
    print(f"\n{'='*80}")
    print(f"RESULTS SUMMARY")
    print(f"{'='*80}")
    print(f"Total symbols:    {total}")
    print(f"Passed:           {len(passed)} ({pass_rate*100:.1f}%)")
    print(f"Failed:           {len(failed)} ({(1-pass_rate)*100:.1f}%)")
    print(f"{'='*80}")

    if passed:
        print(f"\nPASSED SYMBOLS ({len(passed)}):")
        for sym in sorted(passed):
            print(f"  {sym}")

    if failed:
        print(f"\nFAILED SYMBOLS ({len(failed)}):")
        for sym in sorted(failed)[:20]:  # Show first 20
            print(f"  {sym}")
        if len(failed) > 20:
            print(f"  ... and {len(failed) - 20} more")

    print(f"\n{'='*80}")
    print(f"Results saved to: {output_file}")
    print(f"{'='*80}\n")


if __name__ == '__main__':
    main()
