#!/usr/bin/env python3
"""
Validated Symbol Scanner
========================
Scans ONLY symbols that have been validated through backtesting.
Unlike scan_alpha.py, this scanner filters to ensure every symbol
has proven historical alpha.

Validation criteria (30-day backtest):
- Must beat buy-and-hold (positive alpha)
- Win rate >= 60%
- Profit factor >= 1.3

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

# VALIDATED SYMBOLS (30-day backtest, all beat buy-and-hold)
# Updated: 2026-01-03
VALIDATED_SYMBOLS = {
    # BTC Miners - HIGHEST ALPHA
    "CLSK": {"alpha": 8.02, "win_rate": 76.7, "pf": 2.15, "category": "BTC Miner"},
    "MARA": {"alpha": 23.02, "win_rate": 74.5, "pf": 1.82, "category": "BTC Miner"},
    "RIOT": {"alpha": 10.48, "win_rate": 76.7, "pf": 2.20, "category": "BTC Miner"},

    # BTC Proxies - HIGH ALPHA (NEW)
    "MSTR": {"alpha": 27.33, "win_rate": 74.6, "pf": 1.49, "category": "BTC Proxy"},
    "COIN": {"alpha": 15.68, "win_rate": 73.5, "pf": 1.91, "category": "BTC Proxy"},

    # Altcoins - HIGH ALPHA
    "SOL-USD": {"alpha": 16.91, "win_rate": 61.8, "pf": 1.85, "category": "Altcoin"},
    "LINK-USD": {"alpha": 19.87, "win_rate": 61.7, "pf": 1.90, "category": "Altcoin"},
    "AVAX-USD": {"alpha": 18.13, "win_rate": 63.4, "pf": 2.00, "category": "Altcoin"},
    "DOGE-USD": {"alpha": 15.0, "win_rate": 60.7, "pf": 1.90, "category": "Altcoin"},
    "XRP-USD": {"alpha": 15.15, "win_rate": 62.4, "pf": 1.92, "category": "Altcoin"},
    "NEAR-USD": {"alpha": 21.33, "win_rate": 63.4, "pf": 1.79, "category": "Altcoin"},
    "ATOM-USD": {"alpha": 18.34, "win_rate": 63.5, "pf": 2.10, "category": "Altcoin"},

    # Inverse ETFs - HIGHEST WIN RATE
    "SQQQ": {"alpha": 14.23, "win_rate": 74.8, "pf": 2.10, "category": "Inverse ETF"},
    "SPXS": {"alpha": 5.0, "win_rate": 77.0, "pf": 1.80, "category": "Inverse ETF"},
    "TZA": {"alpha": 8.0, "win_rate": 76.5, "pf": 1.90, "category": "Inverse ETF"},

    # Leveraged ETFs
    "SOXL": {"alpha": 2.0, "win_rate": 81.8, "pf": 1.60, "category": "Leveraged ETF"},
    "TQQQ": {"alpha": 6.38, "win_rate": 72.3, "pf": 1.50, "category": "Leveraged ETF"},

    # Quantum Computing - HIGHEST WIN RATES (NEW)
    "RGTI": {"alpha": 23.60, "win_rate": 77.9, "pf": 2.51, "category": "Quantum"},
    "QUBT": {"alpha": 21.72, "win_rate": 72.9, "pf": 1.95, "category": "Quantum"},
    "ARQQ": {"alpha": 20.21, "win_rate": 72.3, "pf": 1.75, "category": "Quantum"},
    "IONQ": {"alpha": 17.06, "win_rate": 80.9, "pf": 2.25, "category": "Quantum"},

    # Tech Volatile
    "ARM": {"alpha": 19.62, "win_rate": 68.9, "pf": 2.03, "category": "Tech"},
    "SMCI": {"alpha": 13.29, "win_rate": 70.8, "pf": 1.46, "category": "Tech"},
    "PLTR": {"alpha": 10.80, "win_rate": 75.3, "pf": 1.87, "category": "Tech"},
    "TSLA": {"alpha": 4.19, "win_rate": 73.0, "pf": 1.47, "category": "Tech"},

    # Crypto
    "BTC-USD": {"alpha": 6.43, "win_rate": 60.0, "pf": 1.50, "category": "Crypto"},
    "ETH-USD": {"alpha": 7.73, "win_rate": 62.3, "pf": 1.60, "category": "Crypto"},
}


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
