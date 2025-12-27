#!/usr/bin/env python3
"""
Top Movers Scanner
==================
Scans for today's biggest gainers and losers across your watchlist.
Shows price changes with trading signals for each.

Usage:
    python top_movers.py                    # Scan default watchlist
    python top_movers.py --extended         # Extended watchlist
    python top_movers.py --crypto           # Crypto only
    python top_movers.py --top 10           # Show top 10 each direction
    python top_movers.py --signals          # Include signal analysis
"""

import argparse
from datetime import datetime
from typing import Dict, List, Any, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed

# Try to import yfinance
try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False

# Watchlists
CORE_WATCHLIST = [
    'SPY', 'QQQ', 'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'TSLA', 'NVDA',
    'META', 'AMD', 'NFLX', 'DIS', 'BA', 'JPM', 'V', 'MA'
]

EXTENDED_WATCHLIST = CORE_WATCHLIST + [
    'TQQQ', 'SQQQ', 'SOXL', 'SOXS', 'UPRO', 'SPXS',
    'IWM', 'XLE', 'XLF', 'GLD', 'SLV', 'USO', 'UNG',
    'VNQ', 'TLT', 'HYG', 'EEM', 'FXI'
]

CRYPTO_WATCHLIST = [
    'BTC-USD', 'ETH-USD', 'SOL-USD', 'ADA-USD', 'XRP-USD',
    'DOGE-USD', 'AVAX-USD', 'LINK-USD', 'DOT-USD', 'ATOM-USD',
    'MATIC-USD', 'LTC-USD', 'SHIB-USD', 'AAVE-USD', 'UNI-USD'
]


class TopMoversScanner:
    """Scans for top movers in a watchlist."""

    def __init__(self):
        pass

    def get_price_change(self, symbol: str) -> Optional[Dict]:
        """Get price and change for a symbol."""
        try:
            ticker = yf.Ticker(symbol)
            data = ticker.history(period="5d")

            if data.empty or len(data) < 2:
                return None

            current = data['Close'].iloc[-1]
            previous = data['Close'].iloc[-2]
            change = current - previous
            change_pct = (change / previous) * 100

            # Volume
            volume = data['Volume'].iloc[-1]
            avg_volume = data['Volume'].mean()
            volume_ratio = volume / avg_volume if avg_volume > 0 else 1

            # High/Low of the day
            day_high = data['High'].iloc[-1]
            day_low = data['Low'].iloc[-1]
            day_range = day_high - day_low
            day_range_pct = (day_range / current) * 100

            return {
                'symbol': symbol,
                'price': current,
                'change': change,
                'change_pct': change_pct,
                'volume': volume,
                'volume_ratio': volume_ratio,
                'day_high': day_high,
                'day_low': day_low,
                'day_range_pct': day_range_pct,
                'timestamp': datetime.now().isoformat()
            }
        except Exception as e:
            return None

    def get_signal(self, symbol: str) -> Optional[Dict]:
        """Get trading signal for a symbol."""
        try:
            from pathlib import Path
            import sys
            sys.path.insert(0, str(Path(__file__).parent))

            from src.signals.unified_scorer import UnifiedSignalScorer
            from src.market_data.live_fetcher import LiveMarketFetcher

            fetcher = LiveMarketFetcher()
            scorer = UnifiedSignalScorer()

            df = fetcher.fetch(symbol, period="60d", interval="1h")
            if df is None or df.empty:
                return None

            return scorer.score(df)
        except Exception:
            return None

    def scan_watchlist(
        self,
        symbols: List[str],
        include_signals: bool = False
    ) -> List[Dict]:
        """Scan a watchlist for price changes."""
        results = []

        with ThreadPoolExecutor(max_workers=10) as executor:
            futures = {
                executor.submit(self.get_price_change, s): s
                for s in symbols
            }

            for future in as_completed(futures):
                result = future.result()
                if result:
                    results.append(result)

        # Add signals if requested
        if include_signals:
            print("  Analyzing signals...")
            with ThreadPoolExecutor(max_workers=5) as executor:
                signal_futures = {
                    executor.submit(self.get_signal, r['symbol']): r
                    for r in results
                }

                for future in as_completed(signal_futures):
                    data = signal_futures[future]
                    signal = future.result()
                    if signal:
                        data['signal_score'] = signal.get('score', 0)
                        data['signal_direction'] = signal.get('direction', 'NEUTRAL')
                        data['entry_quality'] = signal.get('entry_quality', 'N/A')

        return results

    def get_top_movers(
        self,
        symbols: List[str],
        top_n: int = 5,
        include_signals: bool = False
    ) -> Dict[str, List[Dict]]:
        """Get top gainers and losers."""
        print(f"Scanning {len(symbols)} symbols...")
        results = self.scan_watchlist(symbols, include_signals)

        if not results:
            return {'gainers': [], 'losers': [], 'error': 'No data'}

        # Sort by change percentage
        sorted_results = sorted(
            results,
            key=lambda x: x['change_pct'],
            reverse=True
        )

        gainers = [r for r in sorted_results if r['change_pct'] > 0][:top_n]
        losers = [r for r in sorted_results if r['change_pct'] < 0][-top_n:][::-1]

        # Also find high volume movers
        high_volume = sorted(
            [r for r in results if r['volume_ratio'] > 1.5],
            key=lambda x: x['volume_ratio'],
            reverse=True
        )[:top_n]

        return {
            'gainers': gainers,
            'losers': losers,
            'high_volume': high_volume,
            'total_scanned': len(results),
            'timestamp': datetime.now().isoformat()
        }

    def print_movers(
        self,
        movers: Dict[str, List[Dict]],
        include_signals: bool = False
    ):
        """Print top movers."""
        print("\n" + "=" * 70)
        print(f"  TOP MOVERS - {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        print(f"  Scanned: {movers.get('total_scanned', 0)} symbols")
        print("=" * 70)

        # Gainers
        gainers = movers.get('gainers', [])
        if gainers:
            print("\n  TOP GAINERS")
            print("-" * 70)

            for i, g in enumerate(gainers, 1):
                symbol = g['symbol']
                price = g['price']
                change_pct = g['change_pct']
                volume_ratio = g['volume_ratio']

                vol_indicator = "🔥" if volume_ratio > 2 else ""

                if include_signals and 'signal_score' in g:
                    score = g['signal_score']
                    direction = g['signal_direction']
                    signal_str = f"| Signal: {score:+.0f} {direction}"
                else:
                    signal_str = ""

                print(f"  {i}. {symbol:<8} ${price:>8.2f}  {change_pct:>+6.2f}%  "
                      f"Vol: {volume_ratio:.1f}x {vol_indicator} {signal_str}")
        else:
            print("\n  No gainers found")

        # Losers
        losers = movers.get('losers', [])
        if losers:
            print("\n  TOP LOSERS")
            print("-" * 70)

            for i, l in enumerate(losers, 1):
                symbol = l['symbol']
                price = l['price']
                change_pct = l['change_pct']
                volume_ratio = l['volume_ratio']

                vol_indicator = "🔥" if volume_ratio > 2 else ""

                if include_signals and 'signal_score' in l:
                    score = l['signal_score']
                    direction = l['signal_direction']
                    signal_str = f"| Signal: {score:+.0f} {direction}"
                else:
                    signal_str = ""

                print(f"  {i}. {symbol:<8} ${price:>8.2f}  {change_pct:>+6.2f}%  "
                      f"Vol: {volume_ratio:.1f}x {vol_indicator} {signal_str}")
        else:
            print("\n  No losers found")

        # High Volume
        high_volume = movers.get('high_volume', [])
        if high_volume:
            print("\n  HIGH VOLUME (>1.5x average)")
            print("-" * 70)

            for h in high_volume:
                symbol = h['symbol']
                price = h['price']
                change_pct = h['change_pct']
                volume_ratio = h['volume_ratio']

                direction = "↑" if change_pct > 0 else "↓" if change_pct < 0 else "→"

                print(f"  {direction} {symbol:<8} ${price:>8.2f}  {change_pct:>+6.2f}%  "
                      f"Volume: {volume_ratio:.1f}x normal")

        print("\n" + "=" * 70)

        # Trading hints
        if gainers or losers:
            print("\nTrading Hints:")
            print("  • High volume + big move = potential continuation")
            print("  • Big move + low volume = potential reversal")
            print("  • Use 'python quick_trade.py SYMBOL' for trade planning")
            print("=" * 70)


def main():
    parser = argparse.ArgumentParser(
        description='Scan for top movers'
    )
    parser.add_argument('--extended', '-e', action='store_true',
                        help='Use extended watchlist')
    parser.add_argument('--crypto', '-c', action='store_true',
                        help='Scan crypto only')
    parser.add_argument('--all', '-a', action='store_true',
                        help='Scan all watchlists')
    parser.add_argument('--top', '-n', type=int, default=5,
                        help='Number of top movers to show (default: 5)')
    parser.add_argument('--signals', '-s', action='store_true',
                        help='Include signal analysis')
    parser.add_argument('--json', '-j', action='store_true',
                        help='Output as JSON')

    args = parser.parse_args()

    if not YFINANCE_AVAILABLE:
        print("Error: yfinance required. Install with: pip install yfinance")
        return

    # Determine watchlist
    if args.crypto:
        symbols = CRYPTO_WATCHLIST
    elif args.all:
        symbols = list(set(EXTENDED_WATCHLIST + CRYPTO_WATCHLIST))
    elif args.extended:
        symbols = EXTENDED_WATCHLIST
    else:
        symbols = CORE_WATCHLIST

    # Scan
    scanner = TopMoversScanner()
    movers = scanner.get_top_movers(
        symbols,
        top_n=args.top,
        include_signals=args.signals
    )

    if args.json:
        import json
        print(json.dumps(movers, indent=2, default=str))
        return

    scanner.print_movers(movers, include_signals=args.signals)


if __name__ == '__main__':
    main()
