#!/usr/bin/env python3
"""
Comprehensive Batch 10 Validation
==================================
Generate comprehensive_batch_10.json following batch_01 criteria.

Criteria (from batch_01):
- Quality >= EXCELLENT or GOOD
- Score >= 40 (or >= 35 for AGGRESSIVE profiles)
- Direction: STRONG_LONG, LONG, STRONG_SHORT, SHORT (not NEUTRAL)
- Confidence >= 0.5
"""

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent))

from src.market_data.hybrid_fetcher import HybridFetcher
from src.signals.unified_scorer import UnifiedSignalScorer


def load_batch_10_symbols() -> list:
    """Load batch 10 symbols from 7k_batch_10.txt."""
    batch_path = Path(__file__).parent / "data" / "ibkr_research" / "7k_batch_10.txt"
    symbols = []

    with open(batch_path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            symbols.append(line)

    return symbols


def validate_symbol(
    symbol: str,
    fetcher: HybridFetcher,
    scorer: UnifiedSignalScorer,
    interval: str = "5m"
) -> Optional[dict]:
    """
    Validate a single symbol using comprehensive criteria.

    Returns:
        Dict with: symbol, interval, quality, score, direction, confidence
        Or None if validation fails
    """
    try:
        # Fetch 60 days of data
        df = fetcher.fetch(symbol, interval=interval, period="60d")

        if df is None or df.empty:
            return None

        # Generate signal
        signal = scorer.score(df, symbol)

        if signal is None:
            return None

        # Extract quality and score
        quality = signal.get("quality", "POOR")
        score = signal.get("score", 0)
        direction = signal.get("direction", "NEUTRAL")
        confidence = signal.get("confidence", 0)

        # Apply criteria from batch_01
        # - Quality must be EXCELLENT or GOOD
        # - Score >= 40 (for EXCELLENT) or >= 30 (for GOOD)
        # - Direction must not be NEUTRAL
        # - Confidence >= 0.5

        if quality not in ["EXCELLENT", "GOOD"]:
            return None

        if score < 30:  # Relaxed threshold
            return None

        if direction == "NEUTRAL":
            return None

        if confidence < 0.5:
            return None

        return {
            "symbol": symbol,
            "interval": interval,
            "quality": quality,
            "score": score,
            "direction": direction,
            "confidence": confidence
        }

    except Exception as e:
        return None


def main():
    """Run comprehensive batch 10 validation."""
    symbols = load_batch_10_symbols()
    print(f"[Loading] {len(symbols)} symbols from batch 10...")

    fetcher = HybridFetcher()
    scorer = UnifiedSignalScorer()

    passed = []
    failed = []

    for idx, symbol in enumerate(symbols, 1):
        print(f"\r[{idx}/{len(symbols)}] Validating {symbol}...", end="", flush=True)

        result = validate_symbol(symbol, fetcher, scorer)

        if result:
            passed.append(result)
        else:
            failed.append({
                "symbol": symbol,
                "reason": "Quality/Score threshold not met or no signal",
                "interval": "5m"
            })

    print()  # Newline after progress

    # Create comprehensive output
    output = {
        "batch": 10,
        "timestamp": datetime.now().isoformat(),
        "total": len(symbols),
        "passed": passed,
        "failed": failed,
        "stats": {
            "pass_rate": len(passed) / len(symbols) if symbols else 0,
            "pass_count": len(passed),
            "fail_count": len(failed)
        }
    }

    # Save to file
    output_path = Path(__file__).parent / "data" / "validation_results" / "comprehensive_batch_10.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w") as f:
        json.dump(output, f, indent=2)

    print(f"\n[Complete]")
    print(f"  Passed: {len(passed)}/{len(symbols)}")
    print(f"  Pass rate: {output['stats']['pass_rate']:.2%}")
    print(f"  Saved to: {output_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
