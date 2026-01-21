#!/usr/bin/env python3
"""
Quick validation for IBKR batch 04 symbols (7k_batch_04.txt).
Checks current signal quality and score for each symbol.
Pass criteria: EXCELLENT/GOOD quality AND score >= 40
"""

import sys
import json
from datetime import datetime
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from src.signals.unified_scorer import UnifiedSignalScorer
from src.market_data.hybrid_fetcher import HybridFetcher
from src.utils.symbol_utils import is_crypto, is_leveraged_etf

def load_batch_symbols(batch_file: str) -> list:
    """Load symbols from batch text file."""
    symbols = []
    with open(batch_file, 'r') as f:
        for line in f:
            line = line.strip()
            if line and '→' in line:
                # Format: "1→BTA"
                symbol = line.split('→')[1]
                symbols.append(symbol)
            elif line:
                # Format: plain symbol
                symbols.append(line)
    return symbols

def validate_symbol(symbol: str, scorer: UnifiedSignalScorer, fetcher: HybridFetcher) -> dict:
    """Quick validation: check current signal quality and score."""
    try:
        # Classify symbol
        if is_crypto(symbol):
            asset_type = "crypto"
            interval = "4h"
        elif is_leveraged_etf(symbol):
            asset_type = "leveraged_etf"
            interval = "5m"
        else:
            asset_type = "stock"
            interval = "5m"

        # Fetch data
        df = fetcher.fetch(symbol, interval=interval, period="5d")
        if df is None or len(df) < 50:
            return {
                "symbol": symbol,
                "passed": False,
                "reason": "Insufficient data",
                "asset_type": asset_type
            }

        # Score signal
        signal = scorer.generate_signal(df, symbol)

        # Pass criteria: EXCELLENT/GOOD quality AND score >= 40
        quality_ok = signal.entry_quality in ["EXCELLENT", "GOOD"]
        score_ok = abs(signal.score) >= 40
        passed = quality_ok and score_ok

        return {
            "symbol": symbol,
            "passed": bool(passed),
            "score": float(signal.score),
            "quality": str(signal.entry_quality),
            "direction": str(signal.direction),
            "asset_type": asset_type,
            "reason": None if passed else f"Quality: {signal.entry_quality}, Score: {signal.score}"
        }

    except Exception as e:
        return {
            "symbol": symbol,
            "passed": False,
            "reason": f"Error: {str(e)}",
            "asset_type": "unknown"
        }

def main():
    batch_file = Path("data/ibkr_research/7k_batch_04.txt")

    if not batch_file.exists():
        print(f"ERROR: {batch_file} not found")
        sys.exit(1)

    # Load symbols
    symbols = load_batch_symbols(str(batch_file))

    print("=" * 60)
    print("BATCH 04 VALIDATION - 7K BATCH SYMBOLS")
    print("=" * 60)
    print(f"Total symbols: {len(symbols)}")
    print(f"Pass criteria: EXCELLENT/GOOD quality AND score >= 40")
    print("=" * 60)

    # Initialize
    scorer = UnifiedSignalScorer()
    fetcher = HybridFetcher()

    results = []
    passed = []
    failed = []

    # Validate each symbol
    for i, symbol in enumerate(symbols, 1):
        print(f"\n[{i}/{len(symbols)}] Validating {symbol}...", end=" ", flush=True)

        result = validate_symbol(symbol, scorer, fetcher)
        results.append(result)

        if result["passed"]:
            passed.append(result)
            print(f"OK PASS (Score: {result['score']}, Quality: {result['quality']})")
        else:
            failed.append(result)
            print(f"XX FAIL ({result['reason']})")

    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"Total:  {len(results)}")
    if len(results) > 0:
        print(f"Passed: {len(passed)} ({len(passed)/len(results)*100:.1f}%)")
        print(f"Failed: {len(failed)} ({len(failed)/len(results)*100:.1f}%)")
    else:
        print("No results to display")

    # Breakdown by asset type
    print("\n" + "-" * 60)
    print("BY ASSET TYPE:")
    print("-" * 60)

    asset_types = {}
    for r in results:
        atype = r.get("asset_type", "unknown")
        if atype not in asset_types:
            asset_types[atype] = {"total": 0, "passed": 0}
        asset_types[atype]["total"] += 1
        if r["passed"]:
            asset_types[atype]["passed"] += 1

    for atype, counts in sorted(asset_types.items()):
        pct = counts["passed"] / counts["total"] * 100 if counts["total"] > 0 else 0
        print(f"{atype:15s}: {counts['passed']:2d}/{counts['total']:2d} ({pct:5.1f}%)")

    # Top passed symbols
    if passed:
        print("\n" + "-" * 60)
        print("TOP PASSED SYMBOLS (by score):")
        print("-" * 60)
        sorted_passed = sorted(passed, key=lambda x: abs(x["score"]), reverse=True)
        for r in sorted_passed[:10]:
            print(f"{r['symbol']:6s} | Score: {r['score']:+6.1f} | Quality: {r['quality']:10s} | {r['asset_type']}")

    # Save results
    output_path = Path("data/ibkr_research/7k_batch_04_results.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    output = {
        "timestamp": datetime.now().isoformat(),
        "batch": "batch_04",
        "total": len(results),
        "passed": len(passed),
        "failed": len(failed),
        "pass_rate": float(len(passed) / len(results) * 100) if len(results) > 0 else 0.0,
        "results": results,
        "passed_symbols": [r["symbol"] for r in passed],
        "failed_symbols": [r["symbol"] for r in failed]
    }

    with open(output_path, "w") as f:
        json.dump(output, f, indent=2)

    print(f"\n\nResults saved to: {output_path}")
    print("=" * 60)

if __name__ == "__main__":
    main()
