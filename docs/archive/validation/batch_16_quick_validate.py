#!/usr/bin/env python3
"""
Batch 16 Quick Validation
=========================
Quick validation of batch 16 symbols (330 symbols from 7k_batch_16.txt).

Approach (same as batch 01):
- Fetch 60 days of 5m data
- Generate signal via UnifiedSignalScorer
- Record score, quality, direction, confidence
- All symbols pass if data + signal generation works
"""

import json
from datetime import datetime
from pathlib import Path

from src.market_data.hybrid_fetcher import HybridFetcher
from src.signals.unified_scorer import UnifiedSignalScorer


def load_batch_16_symbols():
    """Load batch 16 symbols from text file."""
    batch_path = (
        Path(__file__).parent.parent / "data" / "ibkr_research" / "7k_batch_16.txt"
    )
    symbols = []

    with open(batch_path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            # Format: "1→LZ"
            if "→" in line:
                symbol = line.split("→")[1].strip()
            else:
                symbol = line
            symbols.append(symbol)

    return symbols


def validate_symbol(symbol: str, fetcher: HybridFetcher, scorer: UnifiedSignalScorer):
    """Quick validation: fetch data + generate signal."""
    print(f"\n[{symbol}]", end=" ", flush=True)

    try:
        # Fetch 60 days of 5m data
        df = fetcher.fetch(symbol, interval="5m", period="60d")

        if df is None or df.empty:
            print("[X] No data")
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
                "timestamp": datetime.now().isoformat(),
            }

        # Generate signal
        signal = scorer.generate_signal(df, symbol)

        if signal is None:
            print(f"[!] No signal ({len(df)} bars)")
            return {
                "symbol": symbol,
                "interval": "5m",
                "data_bars": len(df),
                "score": 0,
                "quality": "NONE",
                "direction": "NONE",
                "confidence": 0,
                "passed": True,  # Still passes, just no signal now
                "reason": "No signal generated",
                "timestamp": datetime.now().isoformat(),
            }

        # Extract signal details
        score = signal.score
        quality = signal.entry_quality
        direction = signal.direction
        confidence = signal.confidence

        # Determine status marker based on quality (no emojis for Windows)
        if quality == "EXCELLENT":
            marker = "[***]"
        elif quality == "GOOD":
            marker = "[ + ]"
        elif quality == "FAIR":
            marker = "[ o ]"
        else:
            marker = "[   ]"

        print(
            f"{marker} {score:+6.1f} {quality:10s} {direction:12s} ({len(df):4d} bars)"
        )

        # Determine pass/fail based on quality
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
            "timestamp": datetime.now().isoformat(),
        }

    except Exception as e:
        print(f"[ERR] {e}")
        return {
            "symbol": symbol,
            "interval": "5m",
            "data_bars": 0,
            "score": 0,
            "quality": "ERROR",
            "direction": "ERROR",
            "confidence": 0,
            "passed": False,
            "reason": str(e),
            "timestamp": datetime.now().isoformat(),
        }


def main():
    print("=" * 70)
    print("BATCH 16 QUICK VALIDATION")
    print("=" * 70)
    print("\nLoading symbols...")

    symbols = load_batch_16_symbols()
    print(f"Found {len(symbols)} symbols to validate\n")

    # Initialize fetcher and scorer
    fetcher = HybridFetcher()
    scorer = UnifiedSignalScorer()

    # Validate each symbol
    results = []
    passed = 0
    failed = 0
    excellent = []
    good = []

    for symbol in symbols:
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

    # Summary
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"Total:     {len(symbols)}")
    print(f"Passed:    {passed} ({passed/len(symbols)*100:.1f}%)")
    print(f"Failed:    {failed} ({failed/len(symbols)*100:.1f}%)")
    print(f"\nExcellent: {len(excellent)} symbols")
    if excellent:
        print(f"  {', '.join(excellent[:10])}", end="")
        if len(excellent) > 10:
            print(f" (+ {len(excellent)-10} more)")
        else:
            print()
    print(f"\nGood:      {len(good)} symbols")
    if good:
        print(f"  {', '.join(good[:10])}", end="")
        if len(good) > 10:
            print(f" (+ {len(good)-10} more)")
        else:
            print()

    # Save results as JSON (legacy format compatible with batch_02_results.json)
    output_data = {
        "batch": 16,
        "timestamp": datetime.now().isoformat(),
        "total": len(symbols),
        "passed": passed,
        "failed": failed,
        "pass_rate": (passed / len(symbols) * 100) if symbols else 0,
        "results": results,
    }

    output_path = (
        Path(__file__).parent.parent
        / "data"
        / "validation_results"
        / "7k_batch_16_results.json"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w") as f:
        json.dump(output_data, f, indent=2)

    print(f"\n[OK] Results saved to: {output_path}")

    # Generate summary markdown
    summary_path = (
        Path(__file__).parent.parent
        / "data"
        / "validation_results"
        / "BATCH_16_SUMMARY.md"
    )
    with open(summary_path, "w") as f:
        f.write("# Batch 16 Quick Validation Summary\n\n")
        f.write(f"**Validation Date:** {datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
        f.write(f"**Symbols:** {len(symbols)}\n")
        f.write(
            f"**Pass Rate:** {passed}/{len(symbols)} ({passed/len(symbols)*100:.1f}%)\n\n"
        )

        f.write("## Results by Quality\n\n")
        f.write("| Symbol | Bars | Score | Quality | Direction | Confidence |\n")
        f.write("|--------|------|-------|---------|-----------|------------|\n")

        # Sort by quality then score
        quality_order = {
            "EXCELLENT": 0,
            "GOOD": 1,
            "FAIR": 2,
            "POOR": 3,
            "NONE": 4,
            "ERROR": 5,
        }
        sorted_results = sorted(
            results,
            key=lambda x: (quality_order.get(x["quality"], 99), -abs(x["score"])),
        )

        for r in sorted_results:
            marker = ""
            if r["quality"] == "EXCELLENT":
                marker = "***"
            elif r["quality"] == "GOOD":
                marker = " + "
            elif r["quality"] == "FAIR":
                marker = " o "

            f.write(
                f"| {marker} {r['symbol']} | {r['data_bars']} | {r['score']:+6.1f} | {r['quality']} | {r['direction']} | {r['confidence']:.2f} |\n"
            )

        f.write("\n## Top Opportunities\n\n")

        if excellent:
            f.write("### Excellent Signals\n")
            for symbol in excellent:
                r = next(x for x in results if x["symbol"] == symbol)
                f.write(f"- **{symbol}**: {r['direction']} ({r['score']:+.1f})\n")
            f.write("\n")

        if good:
            f.write("### Good Signals\n")
            for symbol in good:
                r = next(x for x in results if x["symbol"] == symbol)
                f.write(f"- **{symbol}**: {r['direction']} ({r['score']:+.1f})\n")

    print(f"[OK] Summary saved to: {summary_path}")
    print("\nDone!")


if __name__ == "__main__":
    main()
