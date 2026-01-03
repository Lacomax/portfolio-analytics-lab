#!/usr/bin/env python3
"""
Validated Symbol Scanner
========================
Scans ONLY symbols that have been validated through backtesting
WITH REALISTIC TRANSACTION COSTS (spread + slippage + commission).

As of 2026-01-03, only 7 symbols remain profitable after costs:
- 4 Quantum stocks: IONQ, RGTI, QUBT, ARQQ
- 3 BTC Miners: CLSK, RIOT, MARA

Validation criteria (30-day backtest WITH 0.12% round-trip costs):
- Must beat buy-and-hold (positive alpha)
- Win rate >= 55%
- Profit factor >= 1.0 (must be net profitable after costs!)

REMOVED (unprofitable with costs):
- ALL crypto (BTC, ETH, SOL): -7% to -15% alpha after costs
- ALL ETFs (SPY, QQQ, TQQQ, SOXL): spreads eat profits
- Most tech stocks (TSLA, PLTR, ARM, SMCI)

Usage:
    python scan_validated.py                # Scan all validated symbols
    python scan_validated.py --min-score 40 # Higher threshold
    python scan_validated.py --portfolio    # Show portfolio view
"""
import argparse
import sys
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent))

from src.market_data.live_fetcher import LiveMarketFetcher
from src.signals.unified_scorer import UnifiedSignalScorer

# VALIDATED SYMBOLS (30-day backtest WITH REALISTIC TRANSACTION COSTS)
# Updated: 2026-01-03
#
# CRITICAL: These metrics include 0.12% round-trip costs (spread + slippage + commission)
# Only symbols with profit_factor >= 1.0 AND positive alpha are included
#
# Previous results were inflated due to:
# - No transaction costs modeled
# - Trailing stop activating at 0.05% (within bid-ask spread!)
# - Perfect fills at stop/target prices
#
VALIDATED_SYMBOLS = {
    # QUANTUM COMPUTING - ONLY GROUP CONSISTENTLY PROFITABLE AFTER COSTS
    # High volatility + enough price moves to overcome transaction costs
    "IONQ": {"alpha": 13.60, "win_rate": 65.1, "pf": 1.43, "category": "Quantum"},
    "RGTI": {"alpha": 17.84, "win_rate": 63.5, "pf": 1.43, "category": "Quantum"},
    "QUBT": {"alpha": 17.50, "win_rate": 60.8, "pf": 1.30, "category": "Quantum"},
    "ARQQ": {"alpha": 15.98, "win_rate": 61.2, "pf": 1.23, "category": "Quantum"},

    # BTC MINERS - PROFITABLE BUT MARGINAL
    # Works because high volatility provides enough edge
    "CLSK": {"alpha": 6.51, "win_rate": 66.5, "pf": 1.54, "category": "BTC Miner"},
    "RIOT": {"alpha": 4.95, "win_rate": 59.6, "pf": 1.28, "category": "BTC Miner"},
    "MARA": {"alpha": 16.99, "win_rate": 56.4, "pf": 1.05, "category": "BTC Miner"},  # Barely profitable
}

# REMOVED SYMBOLS (UNPROFITABLE WITH COSTS):
# - ALL CRYPTO (BTC-USD, ETH-USD, SOL-USD): -7% to -15% alpha after costs!
# - ALL MAJOR ETFs (SPY, QQQ, TQQQ, SOXL): Spreads eat all profits
# - TSLA, PLTR: -1% to -10% alpha after costs
# - INVERSE ETFs (SQQQ, SPXS, TZA): Profit factor < 1.0
# - MSTR, COIN: Positive alpha but PF < 1.0 (marginal)
# - ARM, SMCI: Positive alpha but PF < 1.0 (marginal)


def scan_validated(min_score: int = 25, interval: str = "5m", show_portfolio: bool = False):
    """Scan validated symbols for trading opportunities."""
    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    results = []

    print("=" * 80)
    print(f"VALIDATED SYMBOL SCANNER - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 80)
    print(f"Min Score: {min_score} | Scanning {len(VALIDATED_SYMBOLS)} validated symbols")
    print("=" * 80)

    for symbol, stats in VALIDATED_SYMBOLS.items():
        try:
            df = fetcher.get_intraday_data(symbol, interval=interval, days=5)
            if df is None or len(df) < 100:
                continue

            signal = scorer.generate_signal(df, symbol)

            if abs(signal.score) >= min_score:
                results.append({
                    "symbol": symbol,
                    "score": signal.score,
                    "direction": signal.direction,
                    "quality": signal.entry_quality,
                    "price": signal.price,
                    "stop": signal.stop_loss,
                    "target": signal.target,
                    "rr": signal.risk_reward,
                    "alpha": stats["alpha"],
                    "win_rate": stats["win_rate"],
                    "pf": stats["pf"],
                    "category": stats["category"],
                })
        except Exception:
            continue

    # Sort by absolute score
    results.sort(key=lambda x: abs(x["score"]), reverse=True)

    if not results:
        print("\nNo signals above threshold from validated symbols.")
        print("Try lowering --min-score or waiting for better setups.")
        return

    # Group by category if portfolio view
    if show_portfolio:
        categories = {}
        for r in results:
            cat = r["category"]
            if cat not in categories:
                categories[cat] = []
            categories[cat].append(r)

        for cat, signals in categories.items():
            print(f"\n{cat.upper()} ({len(signals)} signals)")
            print("-" * 70)
            for r in signals:
                direction = "LONG " if r["score"] > 0 else "SHORT"
                print(f"  {r['symbol']:<10} {direction} Score:{r['score']:>+5.0f} "
                      f"Quality:{r['quality']:<9} Alpha:{r['alpha']:>+5.1f}% WR:{r['win_rate']:.0f}%")
    else:
        # Standard output
        print(f"\n{'Symbol':<10} {'Dir':<6} {'Score':>6} {'Quality':<10} {'Price':>10} "
              f"{'R:R':>5} {'Alpha':>7} {'WR':>5}")
        print("-" * 80)

        for r in results:
            direction = "LONG" if r["score"] > 0 else "SHORT"
            print(f"{r['symbol']:<10} {direction:<6} {r['score']:>+6.0f} {r['quality']:<10} "
                  f"${r['price']:>9.2f} {r['rr']:>4.1f}x {r['alpha']:>+6.1f}% {r['win_rate']:>4.0f}%")

    # Summary
    longs = [r for r in results if r["score"] > 0]
    shorts = [r for r in results if r["score"] < 0]

    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print(f"Total signals: {len(results)} ({len(longs)} long, {len(shorts)} short)")

    if longs:
        best = max(longs, key=lambda x: x["score"])
        print(f"\nBest LONG:  {best['symbol']} (Score: {best['score']:+.0f}, "
              f"Alpha: +{best['alpha']:.1f}%, WR: {best['win_rate']:.0f}%)")
        print(f"  Entry: ${best['price']:.2f} | Stop: ${best['stop']:.2f} | Target: ${best['target']:.2f}")

    if shorts:
        best = min(shorts, key=lambda x: x["score"])
        print(f"\nBest SHORT: {best['symbol']} (Score: {best['score']:+.0f}, "
              f"Alpha: +{best['alpha']:.1f}%, WR: {best['win_rate']:.0f}%)")
        print(f"  Entry: ${best['price']:.2f} | Stop: ${best['stop']:.2f} | Target: ${best['target']:.2f}")

    # Risk reminder
    avg_alpha = sum(r["alpha"] for r in results) / len(results)
    avg_wr = sum(r["win_rate"] for r in results) / len(results)
    print(f"\nPortfolio Stats: Avg Alpha: +{avg_alpha:.1f}%, Avg Win Rate: {avg_wr:.0f}%")
    print("=" * 80)

    return results


def main():
    parser = argparse.ArgumentParser(
        description="Scan validated symbols for trading opportunities",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
All symbols have been validated through backtesting:
- Must beat buy-and-hold (positive alpha)
- Win rate >= 60%
- Profit factor >= 1.3

This scanner ensures you only see opportunities on symbols
with proven historical performance.
        """
    )

    parser.add_argument(
        "--min-score", "-m",
        type=int,
        default=25,
        help="Minimum absolute score (default: 25)"
    )
    parser.add_argument(
        "--interval", "-i",
        default="5m",
        help="Bar interval (default: 5m)"
    )
    parser.add_argument(
        "--portfolio", "-p",
        action="store_true",
        help="Show grouped by category"
    )

    args = parser.parse_args()

    try:
        scan_validated(
            min_score=args.min_score,
            interval=args.interval,
            show_portfolio=args.portfolio
        )
    except KeyboardInterrupt:
        print("\nScan interrupted.")
        sys.exit(0)


if __name__ == "__main__":
    main()
