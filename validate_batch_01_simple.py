#!/usr/bin/env python3
"""
Ultra-fast Batch 01 Validation
===============================
Minimal dependencies, focus on SPEED.
"""

import json
import sys
from pathlib import Path
from datetime import datetime
from typing import List, Tuple

sys.path.insert(0, str(Path(__file__).parent))

# Suppress verbose logs
import logging
logging.basicConfig(level=logging.CRITICAL)
for logger_name in ['yfinance', 'ib_insync', 'alpaca']:
    logging.getLogger(logger_name).setLevel(logging.CRITICAL)

def load_symbols(file_path: str) -> List[str]:
    """Load symbols from file."""
    symbols = []
    with open(file_path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#'):
                symbols.append(line)
    return symbols

def validate_symbol(symbol: str) -> Tuple[bool, dict]:
    """Validate a single symbol (simplified)."""
    try:
        from src.market_data.hybrid_fetcher import HybridFetcher
        from src.signals.unified_scorer import UnifiedSignalScorer

        fetcher = HybridFetcher()
        scorer = UnifiedSignalScorer()

        # Fetch data
        df = fetcher.fetch(symbol=symbol, period='60d', interval='5m')
        if df is None or len(df) < 50:
            return False, {'symbol': symbol, 'reason': 'insufficient_data'}

        # Generate signal
        signal = scorer.generate_signal(df)
        if not signal:
            return False, {'symbol': symbol, 'reason': 'no_signal'}

        # Check criteria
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
        return False, {'symbol': symbol, 'error': str(e)[:50]}

def main():
    print("\n" + "="*70)
    print("  BATCH 01 VALIDATION - SIMPLE")
    print("="*70)

    input_file = Path("data/ibkr_research/7k_batch_01.txt")
    output_file = Path("data/validation_results/7k_batch_01_results.json")
    output_file.parent.mkdir(parents=True, exist_ok=True)

    # Load symbols
    symbols = load_symbols(str(input_file))
    print(f"\nLoaded {len(symbols)} symbols")

    # Validate
    passed = []
    failed = []

    print(f"\nValidating...")
    for i, sym in enumerate(symbols, 1):
        ok, details = validate_symbol(sym)
        if ok:
            passed.append(sym)
            if i % 20 == 0:
                print(f"  [{i:3}/{len(symbols)}] {len(passed)} passed so far...")
        else:
            failed.append(sym)

    # Save results
    results = {
        "timestamp": datetime.now().isoformat(),
        "passed": passed,
        "failed": failed,
        "total": len(symbols),
        "pass_rate": len(passed) / len(symbols) if symbols else 0
    }

    with open(output_file, 'w') as f:
        json.dump(results, f, indent=2)

    print(f"\n{'='*70}")
    print(f"Total:  {len(symbols)}")
    print(f"Passed: {len(passed)} ({len(passed)/len(symbols)*100:.1f}%)")
    print(f"Failed: {len(failed)}")
    print(f"{'='*70}")
    print(f"\nResults saved: {output_file}")

if __name__ == '__main__':
    main()
