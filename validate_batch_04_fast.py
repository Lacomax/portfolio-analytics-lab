#!/usr/bin/env python3
"""
Fast validation for IBKR batch 04 symbols.
Checks data availability and basic signal generation (same criteria as batch 05).
"""

import sys
import json
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from src.market_data.hybrid_fetcher import HybridFetcher
from src.signals.unified_scorer import UnifiedSignalScorer

def load_batch_symbols(batch_file: str) -> list:
    """Load symbols from batch text file."""
    symbols = []
    with open(batch_file, 'r') as f:
        for line in f:
            line = line.strip()
            if line and '→' in line:
                symbol = line.split('→')[1]
                symbols.append(symbol)
            elif line:
                symbols.append(line)
    return symbols

def quick_validate(symbol: str, fetcher: HybridFetcher, scorer: UnifiedSignalScorer) -> dict:
    """Quick validation: check data availability and signal generation."""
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
        signal = scorer.generate_signal(df, symbol)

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
            'score': float(signal.score),
            'quality': str(signal.entry_quality),
            'direction': str(signal.direction),
            'confidence': float(signal.confidence) if hasattr(signal, 'confidence') else 1.0,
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
    batch_file = Path("data/ibkr_research/7k_batch_04.txt")

    if not batch_file.exists():
        print(f"ERROR: {batch_file} not found")
        sys.exit(1)

    # Load symbols
    symbols = load_batch_symbols(str(batch_file))

    print("=" * 70)
    print("  BATCH 04 FAST VALIDATION")
    print("=" * 70)
    print(f"Total symbols: {len(symbols)}")
    print(f"Pass criteria: Has data (>100 bars) & signal can be generated")
    print("=" * 70)

    # Initialize
    scorer = UnifiedSignalScorer()
    fetcher = HybridFetcher()

    results = {}
    passed = []
    failed = []

    # Validate each symbol
    for i, symbol in enumerate(symbols, 1):
        result = quick_validate(symbol, fetcher, scorer)
        results[symbol] = result

        if result.get("passed"):
            passed.append(result)
            status = "PASS"
        else:
            failed.append(result)
            status = "FAIL"

        pct = (i / len(symbols)) * 100
        reason = result.get("reason", result.get("error", "Unknown"))
        if status == "PASS":
            print(f"[{i:3}/{len(symbols)}] {pct:5.1f}% | {status:4} | {symbol} | Score: {result.get('score', 0):+.1f}")
        else:
            print(f"[{i:3}/{len(symbols)}] {pct:5.1f}% | {status:4} | {symbol} | {reason}")

        if i % 50 == 0:
            print(f"  Progress: {len(passed)} passed, {len(failed)} failed\n")

    # Summary
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"Total:  {len(results)}")
    print(f"Passed: {len(passed)} ({len(passed)/len(results)*100:.1f}%)")
    print(f"Failed: {len(failed)} ({len(failed)/len(results)*100:.1f}%)")

    # Save results as dict keyed by symbol (matching batch 05 format)
    output_path = Path("data/ibkr_research/7k_batch_04_results.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Convert to dict format keyed by symbol
    output = {sym: results[sym] for sym in sorted(results.keys())}

    with open(output_path, "w") as f:
        json.dump(output, f, indent=2)

    print(f"\nResults saved to: {output_path}")
    print("=" * 70)

if __name__ == "__main__":
    main()
