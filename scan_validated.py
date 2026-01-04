#!/usr/bin/env python3
"""
Validated Symbol Scanner
========================
Scans ONLY symbols that have been validated through backtesting
WITH REALISTIC TRANSACTION COSTS (spread + slippage + commission).

As of 2026-01-03 (UPDATED), 12 symbols are tradeable after costs:
- 5 Quantum stocks: IONQ, RGTI, QUBT, QBTS, ARQQ
- 2 BTC Miners: BITF, RIOT
- 1 Lidar: LAZR (Luminar - best alpha!)
- 1 Clean Energy: FCEL (FuelCell Energy)
- 3 Crash Plays: WKHS, LCID, OPEN (NEW! from crash screener)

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
    # QUANTUM COMPUTING - MOST CONSISTENTLY PROFITABLE AFTER COSTS
    # Updated 2026-01-03 with CURRENT honest metrics (90-day backtests)
    "IONQ": {"alpha": 53.72, "win_rate": 74.6, "pf": 1.76, "category": "Quantum"},
    "RGTI": {"alpha": 63.58, "win_rate": 76.6, "pf": 1.69, "category": "Quantum"},
    "QUBT": {"alpha": 63.22, "win_rate": 75.1, "pf": 1.70, "category": "Quantum"},
    "QBTS": {"alpha": 39.11, "win_rate": 67.1, "pf": 1.50, "category": "Quantum"},  # D-Wave - NEW!
    "ARQQ": {"alpha": 71.08, "win_rate": 68.2, "pf": 1.49, "category": "Quantum"},  # Upgraded from marginal!

    # BTC MINERS - SOLID PERFORMERS
    "BITF": {"alpha": 41.70, "win_rate": 74.2, "pf": 1.61, "category": "BTC Miner"},
    "RIOT": {"alpha": 43.87, "win_rate": 74.8, "pf": 1.59, "category": "BTC Miner"},

    # LIDAR/AUTONOMOUS TECH - EXCEPTIONAL ALPHA
    "LAZR": {"alpha": 114.84, "win_rate": 66.2, "pf": 1.55, "category": "Lidar"},  # Best alpha! NEW!

    # CLEAN ENERGY - NEW SECTOR!
    "FCEL": {"alpha": 27.50, "win_rate": 60.4, "pf": 1.28, "category": "Clean Energy"},  # FuelCell Energy

    # HIGH-VOLATILITY CRASHERS - NEW SECTOR!
    "WKHS": {"alpha": 65.04, "win_rate": 61.6, "pf": 1.23, "category": "EV/Crash"},  # Workhorse Group - NEW!
    "LCID": {"alpha": 52.29, "win_rate": 59.4, "pf": 1.23, "category": "EV/Crash"},  # Lucid Motors - NEW!
    "OPEN": {"alpha": 39.38, "win_rate": 63.2, "pf": 1.19, "category": "Tech/Crash"},  # Opendoor - NEW!
}

# REMOVED SYMBOLS (UNPROFITABLE WITH COSTS - 2026-01-03):
# - MARA: PF 0.98 (was 1.05, now unprofitable)
# - CLSK: Negative alpha despite good PF
# - ALL CRYPTO: -7% to -15% alpha after costs
# - ALL MAJOR ETFs: Spreads eat all profits
# - TSLA, PLTR, NVDA, AMD: PF < 1.0
# - MSTR, COIN, SMCI: PF < 1.0
# - HIVE, WULF, CIFR: PF barely > 1 with negative alpha
# - GME, AMC, BBBY: Meme stocks all PF < 1.0
# - RKLB, LUNR, RDW, ASTS: Space stocks negative alpha


def scan_validated(min_score: int = 35, interval: str = "5m", show_portfolio: bool = False):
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
All 12 symbols validated through backtesting WITH 0.12% transaction costs.

OPTIMAL PORTFOLIOS:
  Ultra-Diversified: LAZR, FCEL, WKHS (0.028 correlation!)
  Best Balanced: ARQQ, LAZR, FCEL, WKHS (+69.61% alpha)

TIMEFRAME RECOMMENDATION:
  5m = Most signals, +69% alpha
  15m = Best risk-adjusted (69.6% WR, 7.78 Sharpe) <- RECOMMENDED

EXAMPLES:
  python scan_validated.py                    # All symbols, 5m
  python scan_validated.py -i 15m             # All symbols, 15m (better)
  python scan_validated.py -p -i 15m          # Portfolio view, 15m

See STRATEGY_GUIDE.md for complete trading guide.
        """
    )

    parser.add_argument(
        "--min-score", "-m",
        type=int,
        default=35,
        help="Minimum absolute score (default: 35, optimized for PF)"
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
