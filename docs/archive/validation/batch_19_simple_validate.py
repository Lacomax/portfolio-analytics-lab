#!/usr/bin/env python3
"""
Batch 19 Fast Validation (simplified)
=====================================
Validates batch 19 symbols with minimal I/O interference.
"""

import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.market_data.hybrid_fetcher import HybridFetcher
from src.signals.unified_scorer import UnifiedSignalScorer


def load_batch_19_symbols():
    """Load batch 19 symbols from text file."""
    batch_path = Path(__file__).parent.parent / "data" / "ibkr_research" / "7k_batch_19.txt"
    symbols = []

    with open(batch_path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            if "→" in line:
                symbol = line.split("→")[1].strip()
            else:
                symbol = line
            if symbol:
                symbols.append(symbol)

    return symbols


def validate_symbol(symbol: str, fetcher: HybridFetcher, scorer: UnifiedSignalScorer):
    """Quick validation: fetch data + generate signal."""
    try:
        # Fetch 60 days of 5m data
        df = fetcher.fetch(symbol, interval="5m", period="60d")

        if df is None or df.empty:
            return {
                "symbol": symbol,
                "interval": "5m",
                "data_bars": 0,
                "score": 0,
                "quality": "NONE",
                "direction": "NONE",
                "confidence": 0,
                "passed": False,
                "reason": "No data available",
            }

        # Generate signal
        signal = scorer.generate_signal(df, symbol)

        if signal is None:
            return {
                "symbol": symbol,
                "interval": "5m",
                "data_bars": len(df),
                "score": 0,
                "quality": "NONE",
                "direction": "NONE",
                "confidence": 0,
                "passed": True,
                "reason": "No signal generated",
            }

        # Extract signal details
        score = signal.score
        quality = signal.entry_quality
        direction = signal.direction
        confidence = signal.confidence

        # Pass if EXCELLENT or GOOD quality
        passed = quality in ["EXCELLENT", "GOOD"]
        reason = f"Quality: {quality}, Score: {score:+.1f}" if not passed else None

        return {
            "symbol": symbol,
            "asset_type": "stock",
            "interval": "5m",
            "data_bars": len(df),
            "score": score,
            "quality": quality,
            "direction": direction,
            "confidence": confidence,
            "passed": passed,
            "reason": reason,
        }

    except Exception as e:
        return {
            "symbol": symbol,
            "interval": "5m",
            "data_bars": 0,
            "score": 0,
            "quality": "ERROR",
            "direction": "ERROR",
            "confidence": 0,
            "passed": False,
            "reason": str(e)[:100],
        }


def main():
    print("="*70)
    print("BATCH 19 QUICK VALIDATION (SIMPLIFIED)")
    print("="*70)

    symbols = load_batch_19_symbols()
    print(f"Loading {len(symbols)} symbols...")

    # Initialize fetcher and scorer
    fetcher = HybridFetcher()
    scorer = UnifiedSignalScorer()

    # Validate each symbol
    results = []
    passed = 0
    failed = 0
    excellent = []
    good = []

    for i, symbol in enumerate(symbols, 1):
        result = validate_symbol(symbol, fetcher, scorer)
        results.append(result)

        if result["passed"]:
            passed += 1
            if result["quality"] == "EXCELLENT":
                excellent.append(symbol)
            elif result["quality"] == "GOOD":
                good.append(symbol)
        else:
            failed += 1

        # Print progress every 10 symbols
        if i % 10 == 0:
            print(f"  [{i:3d}/{len(symbols)}] Passed: {passed:3d}, Failed: {failed:3d}")

    # Summary
    print("\n" + "="*70)
    print("SUMMARY")
    print("="*70)
    print(f"Total:     {len(symbols)}")
    print(f"Passed:    {passed} ({passed/len(symbols)*100:.1f}%)")
    print(f"Failed:    {failed} ({failed/len(symbols)*100:.1f}%)")
    print(f"Excellent: {len(excellent)}")
    print(f"Good:      {len(good)}")

    if excellent:
        print(f"\nTop Excellent: {', '.join(excellent[:15])}")
    if good:
        print(f"\nSample Good: {', '.join(good[:15])}")

    # Save results as JSON
    output_data = {
        "batch": 19,
        "timestamp": datetime.now().isoformat(),
        "total": len(symbols),
        "passed": passed,
        "failed": failed,
        "pass_rate": (passed / len(symbols) * 100) if symbols else 0,
        "excellent_count": len(excellent),
        "good_count": len(good),
        "excellent_symbols": excellent,
        "good_symbols": good,
        "results": results
    }

    output_path = Path(__file__).parent.parent / "data" / "ibkr_research" / "7k_batch_19_results.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, 'w') as f:
        json.dump(output_data, f, indent=2)

    print(f"\nResults saved to: {output_path}")
    print("Done!")


if __name__ == "__main__":
    main()
