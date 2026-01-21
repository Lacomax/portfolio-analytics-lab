#!/usr/bin/env python3
"""
Quick validation for IBKR batch 2 symbols.
Checks current signal quality and score for each symbol.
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

# Batch 2 symbols
SYMBOLS = [
    "MRK", "PFE", "TMO", "ABT", "DHR", "AMGN", "GILD", "ISRG", "VRTX", "CVS",
    "CI", "WMT", "HD", "MCD", "NKE", "SBUX", "TGT", "LOW", "COST", "TJX",
    "PG", "KO", "PEP", "PM", "MO", "CL", "XOM", "CVX", "COP", "SLB",
    "EOG", "PXD", "BA", "GE", "CAT", "DE", "UNP", "UPS", "RTX", "LMT",
    "HON", "COIN", "HOOD"
]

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
            "passed": passed,
            "score": signal.score,
            "quality": signal.entry_quality,
            "direction": signal.direction,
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
    print("=" * 60)
    print("BATCH 2 VALIDATION - IBKR TOP 500 SYMBOLS")
    print("=" * 60)
    print(f"Total symbols: {len(SYMBOLS)}")
    print(f"Pass criteria: EXCELLENT/GOOD quality AND score >= 40")
    print("=" * 60)

    # Initialize
    scorer = UnifiedSignalScorer()
    fetcher = HybridFetcher()

    results = []
    passed = []
    failed = []

    # Validate each symbol
    for i, symbol in enumerate(SYMBOLS, 1):
        print(f"\n[{i}/{len(SYMBOLS)}] Validating {symbol}...", end=" ", flush=True)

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
    print(f"Passed: {len(passed)} ({len(passed)/len(results)*100:.1f}%)")
    print(f"Failed: {len(failed)} ({len(failed)/len(results)*100:.1f}%)")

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
    output_path = Path("data/validation_results/batch_2_results.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    output = {
        "timestamp": datetime.now().isoformat(),
        "batch": "batch_2",
        "total": len(results),
        "passed": len(passed),
        "failed": len(failed),
        "pass_rate": len(passed) / len(results) * 100,
        "results": results,
        "passed_symbols": [r["symbol"] for r in passed],
        "failed_symbols": [r["symbol"] for r in failed]
    }

    with open(output_path, "w") as f:
        json.dump(output, f, indent=2)

    print(f"\nResults saved to: {output_path}")
    print("=" * 60)

if __name__ == "__main__":
    main()
