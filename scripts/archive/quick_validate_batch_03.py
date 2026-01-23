#!/usr/bin/env python3
"""
Quick Validation for Batch 03 (329 symbols)
============================================
Fast validation checking data availability and basic signal generation.

Usage:
    python scripts/quick_validate_batch_03.py

Validation Criteria (PASS if):
  - Data available (>= 100 bars for 5m)
  - Can generate signal (score calculated)
  - No errors
"""

import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.market_data.hybrid_fetcher import HybridFetcher
from src.signals.unified_scorer import UnifiedSignalScorer


def load_symbols_from_file(file_path: str) -> list:
    """Load symbols from text file (one per line)."""
    symbols = []
    with open(file_path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#'):
                # Handle numbered format like "1→BAP"
                if '→' in line:
                    parts = line.split('→')
                    if len(parts) >= 2:
                        symbol = parts[1].strip()
                        if symbol:
                            symbols.append(symbol)
                else:
                    symbols.append(line)
    return symbols


def quick_validate(symbol: str, fetcher: HybridFetcher, scorer: UnifiedSignalScorer) -> dict:
    """Quick validation using unified scorer."""
    try:
        # Fetch 5m data (60 days = ~2880 bars at 5m)
        df = fetcher.fetch(symbol, '5m', '60d')

        if df is None or len(df) < 100:
            return {
                'symbol': symbol,
                'interval': '5m',
                'data_bars': len(df) if df is not None else 0,
                'passed': False,
                'reason': 'Insufficient data',
                'timestamp': datetime.now().isoformat()
            }

        # Try to generate a signal
        signal = scorer.score(df, symbol)

        if signal is None:
            return {
                'symbol': symbol,
                'interval': '5m',
                'data_bars': len(df),
                'passed': False,
                'reason': 'No signal generated',
                'timestamp': datetime.now().isoformat()
            }

        return {
            'symbol': symbol,
            'interval': '5m',
            'data_bars': len(df),
            'score': signal.get('score', 0),
            'quality': signal.get('quality', 'UNKNOWN'),
            'direction': signal.get('direction', 'NEUTRAL'),
            'confidence': signal.get('confidence', 0),
            'passed': True,
            'timestamp': datetime.now().isoformat()
        }

    except Exception as e:
        return {
            'symbol': symbol,
            'interval': '5m',
            'passed': False,
            'error': str(e)[:100],
            'timestamp': datetime.now().isoformat()
        }


def main():
    # Load batch 03 symbols
    batch_file = Path('data/ibkr_research/7k_batch_03.txt')
    if not batch_file.exists():
        print(f"ERROR: {batch_file} not found")
        return

    symbols = load_symbols_from_file(str(batch_file))
    print(f"Loaded {len(symbols)} symbols from {batch_file}")

    # Initialize
    fetcher = HybridFetcher(use_config=True)
    scorer = UnifiedSignalScorer()

    print(f"\n{'='*70}")
    print(f"  BATCH 03 QUICK VALIDATION ({len(symbols)} symbols)")
    print(f"{'='*70}\n")

    results = {}
    passed_count = 0
    failed_count = 0

    for i, symbol in enumerate(symbols, 1):
        result = quick_validate(symbol, fetcher, scorer)
        results[symbol] = result

        if result.get('passed'):
            passed_count += 1
            status = 'PASS'
        else:
            failed_count += 1
            status = 'FAIL'

        pct = (i / len(symbols)) * 100
        print(f"[{i:3}/{len(symbols)}] {pct:5.1f}% | {status:4} | {symbol}")

        if i % 50 == 0:
            print(f"  Progress: {passed_count} passed, {failed_count} failed")

    # Summary
    print(f"\n{'='*70}")
    print(f"  VALIDATION SUMMARY")
    print(f"{'='*70}")
    print(f"Total:  {len(results)}")
    print(f"Passed: {passed_count} ({passed_count/len(results)*100:.1f}%)")
    print(f"Failed: {failed_count} ({failed_count/len(results)*100:.1f}%)")
    print(f"{'='*70}\n")

    # Save results
    output_file = Path('data/ibkr_research/7k_batch_03_results.json')
    output = {s: results[s] for s in sorted(symbols)}

    with open(output_file, 'w') as f:
        json.dump(output, f, indent=2)

    print(f"Results saved to: {output_file}")
    print(f"Total symbols: {len(output)}")
    print(f"Pass rate: {passed_count/len(results)*100:.1f}%")


if __name__ == '__main__':
    main()
