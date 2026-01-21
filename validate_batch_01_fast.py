#!/usr/bin/env python3
"""
FAST Batch 01 Validation
==========================
Optimized for speed: reuse fetcher/scorer, minimal logging, parallel-ready.

Rules:
1. Fetch 60d of 5m data
2. Generate signal using UnifiedSignalScorer
3. PASS if: Quality=EXCELLENT/GOOD AND |score|>=40
4. FAIL otherwise
"""

import json
import sys
from pathlib import Path
from datetime import datetime
from typing import List, Tuple, Dict
import warnings

sys.path.insert(0, str(Path(__file__).parent))

# Suppress all warnings
warnings.filterwarnings('ignore')

# Minimize logging
import logging
logging.basicConfig(level=logging.ERROR)
for module in ['yfinance', 'ib_insync', 'alpaca', 'src']:
    logging.getLogger(module).setLevel(logging.ERROR)

def load_symbols(file_path: str) -> List[str]:
    """Load symbols from file (one per line)."""
    symbols = []
    with open(file_path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#'):
                symbols.append(line)
    return symbols

def validate_symbols(symbols: List[str]) -> Tuple[List[str], List[str], List[Dict]]:
    """Validate all symbols. Returns (passed, failed, all_details)."""
    from src.market_data.hybrid_fetcher import HybridFetcher
    from src.signals.unified_scorer import UnifiedSignalScorer

    fetcher = HybridFetcher()
    scorer = UnifiedSignalScorer()

    passed_symbols = []
    failed_symbols = []
    all_details = []

    total = len(symbols)
    for i, symbol in enumerate(symbols, 1):
        try:
            # Fetch data
            df = fetcher.fetch(symbol=symbol, period='60d', interval='5m')

            # Check if data is sufficient
            if df is None or len(df) < 50:
                failed_symbols.append(symbol)
                all_details.append({'symbol': symbol, 'passed': False, 'reason': 'insufficient_data'})
                status = 'FAIL'
            else:
                # Generate signal
                signal = scorer.generate_signal(df)

                if not signal:
                    failed_symbols.append(symbol)
                    all_details.append({'symbol': symbol, 'passed': False, 'reason': 'no_signal'})
                    status = 'FAIL'
                else:
                    # Extract criteria
                    quality = signal.entry_quality
                    score = signal.score

                    # Check pass condition: Quality EXCELLENT/GOOD AND |score| >= 40
                    passed = (quality in ['EXCELLENT', 'GOOD']) and (abs(score) >= 40)

                    if passed:
                        passed_symbols.append(symbol)
                        status = 'PASS'
                    else:
                        failed_symbols.append(symbol)
                        status = 'FAIL'

                    all_details.append({
                        'symbol': symbol,
                        'passed': passed,
                        'quality': quality,
                        'score': round(score, 2),
                        'direction': signal.direction
                    })

            # Progress output
            if i % 20 == 0 or i == 1:
                pct = (i / total) * 100
                print(f"[{i:3}/{total}] {pct:5.1f}% | Passed: {len(passed_symbols):3} | {status:4} | {symbol}")

        except Exception as e:
            failed_symbols.append(symbol)
            all_details.append({
                'symbol': symbol,
                'passed': False,
                'error': str(e)[:50]
            })
            if i % 50 == 0:
                print(f"[{i:3}/{total}] ERROR | {symbol}")

    return passed_symbols, failed_symbols, all_details

def main():
    print("\n" + "="*70)
    print("  BATCH 01 VALIDATION - FAST")
    print("  File: data/ibkr_research/7k_batch_01.txt (329 symbols)")
    print("="*70)

    input_file = Path("data/ibkr_research/7k_batch_01.txt")
    output_file = Path("data/validation_results/7k_batch_01_results.json")

    # Create output directory
    output_file.parent.mkdir(parents=True, exist_ok=True)

    # Load symbols
    symbols = load_symbols(str(input_file))
    print(f"\nLoaded: {len(symbols)} symbols")
    print("\nStarting validation (60d 5m data)...\n")

    # Validate
    passed, failed, details = validate_symbols(symbols)

    # Summary
    print(f"\n{'='*70}")
    print(f"  RESULTS")
    print(f"{'='*70}")
    print(f"\nTotal:  {len(symbols)}")
    print(f"Passed: {len(passed):3} ({len(passed)/len(symbols)*100:5.1f}%)")
    print(f"Failed: {len(failed):3} ({len(failed)/len(symbols)*100:5.1f}%)")

    # Save JSON
    results = {
        "timestamp": datetime.now().isoformat(),
        "passed": passed,
        "failed": failed,
        "total": len(symbols),
        "passed_count": len(passed),
        "failed_count": len(failed),
        "pass_rate": len(passed) / len(symbols) if symbols else 0
    }

    with open(output_file, 'w') as f:
        json.dump(results, f, indent=2)

    print(f"\n[SAVED] Results: {output_file}")

    # Show sample passed symbols
    if passed:
        print(f"\nTop passed symbols (first 10):")
        for sym in passed[:10]:
            detail = next((d for d in details if d['symbol'] == sym), {})
            score = detail.get('score', '?')
            quality = detail.get('quality', '?')
            print(f"  {sym:8} | Quality: {quality:10} | Score: {score:7}")

    print(f"\n{'='*70}\n")

if __name__ == '__main__':
    main()
