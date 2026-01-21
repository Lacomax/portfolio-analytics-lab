#!/usr/bin/env python3
"""
Quick validation for batch 18 of 6,590 US symbols.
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

def load_batch_symbols(batch_num: int = 18, sample_size: int = None) -> list:
    """Load symbols from batch file."""
    batch_file = Path(f"data/ibkr_research/7k_batch_{batch_num:02d}.txt")
    symbols = []

    with open(batch_file) as f:
        for line in f:
            symbol = line.strip()
            if symbol:
                # Handle both formats: simple "NVT" or indexed "1→NVT"
                if "→" in symbol:
                    parts = symbol.split("→")
                    if len(parts) == 2:
                        symbol = parts[1].strip()
                symbols.append(symbol)
                if sample_size and len(symbols) >= sample_size:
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
    print("  BATCH 18 - Quick Validation (6,590 US symbols)")
    print("=" * 75)

    # Load symbols
    symbols = load_batch_symbols(batch_num=18)
    print(f"\nLoaded {len(symbols)} symbols from batch 18")

    # Initialize
    scorer = UnifiedSignalScorer()
    fetcher = HybridFetcher()

    results = []
    passed_list = []
    failed_list = []

    # Validate each
    print(f"\nValidating {len(symbols)} symbols...")
    print("-" * 75)

    for i, symbol in enumerate(symbols, 1):
        result = validate_symbol(symbol, scorer, fetcher)
        results.append(result)

        if result["passed"]:
            passed_list.append(symbol)
            status = "PASS"
        else:
            failed_list.append(symbol)
            status = "FAIL"

        pct = (i / len(symbols)) * 100
        reason = result.get("reason", result.get("quality", "?"))
        score = result.get("score", 0)

        if i % 50 == 0 or i == 1:
            print(f"[{i:4}/{len(symbols)}] {pct:5.1f}% | {status} | {symbol:8} | Score: {score:7.1f} | {reason}")

    # Summary
    print("-" * 75)
    print(f"\n{'='*75}")
    print(f"  RESULTS SUMMARY")
    print(f"{'='*75}")
    print(f"\nTotal:  {len(symbols)}")
    print(f"Passed: {len(passed_list)} ({len(passed_list)/len(symbols)*100:.1f}%)")
    print(f"Failed: {len(failed_list)} ({len(failed_list)/len(symbols)*100:.1f}%)")

    # Save results
    output_data = {
        "batch": 18,
        "timestamp": datetime.now().isoformat(),
        "total": len(symbols),
        "passed": len(passed_list),
        "failed": len(failed_list),
        "pass_rate": round(len(passed_list) / len(symbols) * 100, 1),
        "results": results,
        "passed_symbols": passed_list,
        "failed_symbols": failed_list,
        "passed_details": [r for r in results if r["passed"]]
    }

    output_file = Path("data/validation_results/7k_batch_18_results.json")
    output_file.parent.mkdir(parents=True, exist_ok=True)

    with open(output_file, 'w') as f:
        json.dump(output_data, f, indent=2)

    print(f"\n[OK] Results saved to: {output_file}")

    # Show top passed symbols
    if passed_list:
        print(f"\nTop passed symbols (first 20):")
        passed_details = [r for r in results if r["passed"]][:20]
        for detail in passed_details:
            print(f"  {detail['symbol']:8} | Score: {detail['score']:7.1f} | Quality: {detail['quality']:10} | Direction: {detail['direction']}")

    print(f"\n{'='*75}\n")

if __name__ == '__main__':
    main()
