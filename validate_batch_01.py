#!/usr/bin/env python3
"""
Fast Batch 01 Validation (7k_batch_01.txt)
===========================================
Validate 329 US symbols with focus on SPEED.

Rules:
1. Fetch 60d of 5m data (with cache)
2. Generate signal using UnifiedSignalScorer
3. PASS if: Quality=EXCELLENT/GOOD AND |score|>=40
4. FAIL otherwise

Output: data/validation_results/7k_batch_01_results.json
Format: {"passed": [...], "failed": [...], "total": 329}
"""

import json
import sys
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).parent))

from src.market_data.hybrid_fetcher import HybridFetcher
from src.signals.unified_scorer import UnifiedSignalScorer
import logging

logging.basicConfig(level=logging.WARNING)  # Suppress verbose logs
logger = logging.getLogger(__name__)

def load_symbols(file_path: str) -> List[str]:
    """Load symbols from file (one per line, skip empty/comments)."""
    symbols = []
    with open(file_path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#'):
                symbols.append(line)
    return symbols

def validate_symbol(symbol: str, fetcher: HybridFetcher, scorer: UnifiedSignalScorer) -> Tuple[bool, Dict]:
    """
    Validate a single symbol.

    Returns (passed: bool, details: dict)
    """
    try:
        # Fetch 60 days of 5m data
        end_date = datetime.now()
        start_date = end_date - timedelta(days=60)

        df = fetcher.fetch(
            symbol=symbol,
            period='60d',
            interval='5m'
        )

        if df is None or len(df) < 50:
            return False, {'symbol': symbol, 'reason': 'insufficient_data', 'bars': len(df) if df is not None else 0}

        # Generate signal
        signal_data = scorer.generate_signal(df)

        if not signal_data:
            return False, {'symbol': symbol, 'reason': 'signal_error'}

        # Extract quality and score (TradingSignal dataclass)
        quality = signal_data.entry_quality
        score = signal_data.score

        # Check pass criteria: Quality in [EXCELLENT, GOOD] AND |score| >= 40
        passed = (quality in ['EXCELLENT', 'GOOD']) and (abs(score) >= 40)

        details = {
            'symbol': symbol,
            'quality': quality,
            'score': score,
            'signal': signal_data.direction,
            'bars': len(df),
            'passed': passed
        }

        return passed, details

    except Exception as e:
        print(f"DEBUG ERROR for {symbol}: {str(e)}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        return False, {
            'symbol': symbol,
            'reason': 'error',
            'error': str(e)[:100]
        }

def main():
    print("\n" + "="*70)
    print("  BATCH 01 VALIDATION - 7k_batch_01.txt (329 symbols)")
    print("="*70)

    input_file = Path("data/ibkr_research/7k_batch_01.txt")
    output_file = Path("data/validation_results/7k_batch_01_results.json")

    # Create output directory
    output_file.parent.mkdir(parents=True, exist_ok=True)

    # Load symbols
    symbols = load_symbols(str(input_file))
    print(f"\nLoaded {len(symbols)} symbols from {input_file}")

    # Initialize tools
    fetcher = HybridFetcher()
    scorer = UnifiedSignalScorer()

    passed_symbols = []
    failed_symbols = []
    details_list = []

    # Validate each symbol
    print(f"\nValidating {len(symbols)} symbols...")
    print("-" * 70)

    for i, symbol in enumerate(symbols, 1):
        passed, details = validate_symbol(symbol, fetcher, scorer)
        details_list.append(details)

        if passed:
            passed_symbols.append(symbol)
            status = "PASS"
        else:
            failed_symbols.append(symbol)
            status = "FAIL"

        # Progress
        pct = (i / len(symbols)) * 100
        reason = details.get('reason', details.get('quality', '?'))
        score = details.get('score', 0)

        if i % 10 == 0 or i == 1:
            print(f"[{i:3}/{len(symbols)}] {pct:5.1f}% | {status} | {symbol:8} | Score: {score:6.1f} | {reason}")

    # Summary
    print("-" * 70)
    print(f"\n{'='*70}")
    print(f"  RESULTS SUMMARY")
    print(f"{'='*70}")
    print(f"\nTotal:  {len(symbols)}")
    print(f"Passed: {len(passed_symbols)} ({len(passed_symbols)/len(symbols)*100:.1f}%)")
    print(f"Failed: {len(failed_symbols)} ({len(failed_symbols)/len(symbols)*100:.1f}%)")

    # Save results
    results = {
        "timestamp": datetime.now().isoformat(),
        "passed": passed_symbols,
        "failed": failed_symbols,
        "total": len(symbols),
        "passed_count": len(passed_symbols),
        "failed_count": len(failed_symbols),
        "pass_rate": len(passed_symbols) / len(symbols)
    }

    with open(output_file, 'w') as f:
        json.dump(results, f, indent=2)

    print(f"\n[OK] Results saved to: {output_file}")

    # Show top passed symbols (first 20)
    if passed_symbols:
        print(f"\nTop passed symbols (first 20):")
        for symbol in passed_symbols[:20]:
            detail = next((d for d in details_list if d.get('symbol') == symbol), {})
            score = detail.get('score', 0)
            quality = detail.get('quality', '?')
            print(f"  {symbol:8} | Score: {score:6.1f} | Quality: {quality}")

    print(f"\n{'='*70}\n")

if __name__ == '__main__':
    main()
