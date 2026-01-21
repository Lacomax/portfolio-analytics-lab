#!/usr/bin/env python3
"""Silent fast batch 15 validation - minimal output."""

import sys
import json
from datetime import datetime
from pathlib import Path
import logging

# Suppress all warnings
logging.basicConfig(level=logging.CRITICAL)
sys.path.insert(0, str(Path(__file__).parent))

from src.signals.unified_scorer import UnifiedSignalScorer
from src.market_data.hybrid_fetcher import HybridFetcher
from src.utils.symbol_utils import is_crypto, is_leveraged_etf

def load_symbols():
    batch_file = Path("data/ibkr_research/7k_batch_15.txt")
    symbols = []
    with open(batch_file) as f:
        for line in f:
            symbol = line.strip()
            if symbol and "→" in symbol:
                symbol = symbol.split("→")[1].strip()
            if symbol:
                symbols.append(symbol)
    return symbols

def main():
    print("[*] Starting validation...")

    symbols = load_symbols()
    print(f"[*] Loaded {len(symbols)} symbols")

    scorer = UnifiedSignalScorer()
    fetcher = HybridFetcher()

    results = []
    passed_list = []
    failed_list = []

    for i, symbol in enumerate(symbols, 1):
        try:
            asset_type = "crypto" if is_crypto(symbol) else "leveraged_etf" if is_leveraged_etf(symbol) else "stock"
            interval = "4h" if asset_type == "crypto" else "5m"

            df = fetcher.fetch(symbol, interval=interval, period="5d")

            result = {
                "symbol": symbol,
                "passed": False,
                "score": 0.0,
                "quality": "POOR",
                "direction": "NEUTRAL",
                "asset_type": asset_type,
                "interval": interval,
                "reason": "Insufficient data"
            }

            if df is not None and len(df) >= 50:
                signal = scorer.generate_signal(df, symbol)
                quality_ok = signal.entry_quality in ["EXCELLENT", "GOOD"]
                score_ok = abs(signal.score) >= 40
                passed = quality_ok and score_ok

                result = {
                    "symbol": symbol,
                    "passed": bool(passed),
                    "score": float(signal.score),
                    "quality": str(signal.entry_quality),
                    "direction": str(signal.direction),
                    "asset_type": asset_type,
                    "interval": interval,
                    "reason": None if passed else f"Quality: {signal.entry_quality}, Score: {signal.score:.1f}"
                }

            results.append(result)
            if result["passed"]:
                passed_list.append(symbol)
            else:
                failed_list.append(symbol)

            if i % 50 == 0:
                print(f"[{i}/{len(symbols)}] Passed: {len(passed_list)}, Failed: {len(failed_list)}")

        except Exception as e:
            results.append({
                "symbol": symbol,
                "passed": False,
                "score": 0.0,
                "quality": "POOR",
                "direction": "NEUTRAL",
                "asset_type": "unknown",
                "interval": "unknown",
                "reason": str(type(e).__name__)
            })
            failed_list.append(symbol)

    # Save
    output_data = {
        "batch": 15,
        "timestamp": datetime.now().isoformat(),
        "total": len(symbols),
        "passed": len(passed_list),
        "failed": len(failed_list),
        "pass_rate": round(len(passed_list) / len(symbols) * 100, 1) if symbols else 0,
        "results": results,
        "passed_symbols": passed_list,
        "failed_symbols": failed_list,
        "passed_details": [r for r in results if r["passed"]]
    }

    output_file = Path("data/ibkr_research/7k_batch_15_results.json")
    output_file.parent.mkdir(parents=True, exist_ok=True)

    with open(output_file, 'w') as f:
        json.dump(output_data, f, indent=2)

    print(f"[+] Done! Results: {len(passed_list)}/{len(symbols)} passed")
    print(f"[+] Saved to: {output_file}")

if __name__ == '__main__':
    main()
