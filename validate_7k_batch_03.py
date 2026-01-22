#!/usr/bin/env python3
"""
Quick validation for batch 03 of 6,590 US symbols.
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

def load_batch_symbols(batch_num: int = 3, sample_size: int = 126) -> list:
    """Load symbols from batch file."""
    batch_file = Path(f"data/validation_results/wf_batch_{batch_num:02d}.txt")
    symbols = []

    with open(batch_file) as f:
        for line in f:
            symbol = line.strip()
            if symbol:
                symbols.append(symbol)
                if len(symbols) >= sample_size:
                    break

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
                "score": 0.0,
                "quality": "POOR",
                "direction": "NEUTRAL",
                "reason": "Insufficient data",
                "asset_type": asset_type,
                "interval": interval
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
            "interval": interval,
            "reason": None if passed else f"Quality: {signal.entry_quality}, Score: {signal.score:.1f}"
        }

    except Exception as e:
        return {
            "symbol": symbol,
            "passed": False,
            "score": 0.0,
            "quality": "POOR",
            "direction": "NEUTRAL",
            "reason": f"Error: {str(e)[:60]}",
            "asset_type": "unknown",
            "interval": "unknown"
        }

def main():
    print("=" * 75)
    print("BATCH 03 VALIDATION - 6,590 US SYMBOLS (Sample: 126)")
    print("=" * 75)

    # Load symbols
    symbols = load_batch_symbols(batch_num=3, sample_size=126)
    print(f"Total symbols to validate: {len(symbols)}")
    print(f"Pass criteria: EXCELLENT/GOOD quality AND score >= 40")
    print("=" * 75)

    # Initialize
    scorer = UnifiedSignalScorer()
    fetcher = HybridFetcher()

    results = []
    passed = []
    failed = []

    # Validate each symbol
    for i, symbol in enumerate(symbols, 1):
        print(f"[{i:3d}/{len(symbols):3d}] {symbol:8s}", end=" ", flush=True)

        result = validate_symbol(symbol, scorer, fetcher)
        results.append(result)

        if result["passed"]:
            passed.append(result)
            print(f"PASS (Score: {result['score']:+6.1f}, Quality: {result['quality']:10s})")
        else:
            failed.append(result)
            reason = result.get("reason", "Unknown")[:50]
            print(f"FAIL ({reason})")

    # Summary
    print("\n" + "=" * 75)
    print("SUMMARY")
    print("=" * 75)
    print(f"Total:  {len(results):3d}")
    print(f"Passed: {len(passed):3d} ({len(passed)/len(results)*100:5.1f}%)")
    print(f"Failed: {len(failed):3d} ({len(failed)/len(results)*100:5.1f}%)")

    # Breakdown by asset type
    print("\n" + "-" * 75)
    print("BY ASSET TYPE:")
    print("-" * 75)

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
        print(f"{atype:15s}: {counts['passed']:3d}/{counts['total']:3d} ({pct:5.1f}%)")

    # Top passed symbols
    if passed:
        print("\n" + "-" * 75)
        print("TOP PASSED SYMBOLS (by score):")
        print("-" * 75)
        sorted_passed = sorted(passed, key=lambda x: abs(x["score"]), reverse=True)
        for r in sorted_passed[:15]:
            direction = "LONG" if r["direction"] in ["LONG", "STRONG_LONG"] else "SHORT"
            print(f"{r['symbol']:6s} | Score: {r['score']:+7.1f} | {direction:6s} | {r['quality']:10s}")

    # Save results to comprehensive format
    output_path = Path("data/validation_results/comprehensive_batch_03.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Convert to comprehensive format (same as batch_01)
    failed_details = {}
    pass_details = {}

    for r in failed:
        failed_details[r["symbol"]] = {
            "symbol": r["symbol"],
            "stage": "signal_quality",
            "status": "FAILED",
            "reason": r.get("reason", "Failed signal quality check")
        }

    for r in passed:
        pass_details[r["symbol"]] = {
            "symbol": r["symbol"],
            "stage": "signal_quality",
            "status": "PASSED",
            "score": r["score"],
            "quality": r["quality"],
            "direction": r["direction"]
        }

    output = {
        "passed": [r["symbol"] for r in passed],
        "failed": [r["symbol"] for r in failed],
        "fail_details": failed_details,
        "pass_details": pass_details,
        "timestamp": datetime.now().isoformat(),
        "batch": "03",
        "total_symbols": len(results),
        "validation_criteria": {
            "stage_1_signal_quality": {
                "description": "Current signal quality check",
                "min_quality": "EXCELLENT/GOOD",
                "min_score": 40
            }
        },
        "methodology": {
            "signal_scoring": "UnifiedSignalScorer across multiple indicators",
            "pass_rate": f"{len(passed)/len(results)*100:.1f}%"
        }
    }

    with open(output_path, "w") as f:
        json.dump(output, f, indent=2)

    print(f"\nResults saved to: {output_path}")
    print("=" * 75)

if __name__ == "__main__":
    main()
