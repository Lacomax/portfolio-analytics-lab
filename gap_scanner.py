#!/usr/bin/env python3
"""
Gap Scanner
===========
Scan for overnight price gaps. Gaps often fill (fade) or continue
in the direction of the gap. Great for morning trading opportunities.

Gap Types:
- Gap Up: Opens above previous close
- Gap Down: Opens below previous close

Strategy Hints:
- Small gaps (0.5-1.5%) tend to fill quickly
- Large gaps (>2%) may continue or take longer to fill
- Volume confirms gap strength
- Watch first 15 minutes for direction

Usage:
    python gap_scanner.py                # Scan for today's gaps
    python gap_scanner.py --extended     # Extended watchlist
    python gap_scanner.py --min-gap 1    # Minimum 1% gap
    python gap_scanner.py --fill-check   # Check which gaps filled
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
    'TQQQ', 'SQQQ', 'SOXL', 'IWM', 'XLE', 'XLF',
    'GLD', 'SLV', 'USO', 'ARKK', 'COIN', 'PLTR', 'MARA', 'RIOT'
]


class GapScanner:
    """Scans for overnight gaps."""

    def __init__(self):
        pass

    def get_gap_data(self, symbol: str) -> Optional[Dict]:
        """Get gap data for a symbol."""
        try:
            ticker = yf.Ticker(symbol)
            data = ticker.history(period="5d")

            if data.empty or len(data) < 2:
                return None

            # Today's data
            today_open = data['Open'].iloc[-1]
            today_high = data['High'].iloc[-1]
            today_low = data['Low'].iloc[-1]
            today_close = data['Close'].iloc[-1]
            today_volume = data['Volume'].iloc[-1]

            # Yesterday's data
            prev_close = data['Close'].iloc[-2]
            prev_high = data['High'].iloc[-2]
            prev_low = data['Low'].iloc[-2]

            # Calculate gap
            gap = today_open - prev_close
            gap_pct = (gap / prev_close) * 100

            # Gap direction
            if gap_pct > 0.2:
                gap_type = 'UP'
            elif gap_pct < -0.2:
                gap_type = 'DOWN'
            else:
                gap_type = 'FLAT'

            # Check if gap filled
            filled = False
            fill_pct = 0

            if gap_type == 'UP':
                # Gap up fills when price drops to prev close
                if today_low <= prev_close:
                    filled = True
                    fill_pct = 100
                else:
                    fill_pct = ((today_open - today_low) / gap) * 100 if gap != 0 else 0

            elif gap_type == 'DOWN':
                # Gap down fills when price rises to prev close
                if today_high >= prev_close:
                    filled = True
                    fill_pct = 100
                else:
                    fill_pct = ((today_high - today_open) / abs(gap)) * 100 if gap != 0 else 0

            # Gap classification
            abs_gap = abs(gap_pct)
            if abs_gap < 0.5:
                gap_size = 'TINY'
            elif abs_gap < 1.5:
                gap_size = 'SMALL'
            elif abs_gap < 3:
                gap_size = 'MEDIUM'
            else:
                gap_size = 'LARGE'

            # Volume analysis
            avg_volume = data['Volume'].mean()
            volume_ratio = today_volume / avg_volume if avg_volume > 0 else 1

            # Current status
            from_open = ((today_close - today_open) / today_open) * 100

            return {
                'symbol': symbol,
                'prev_close': prev_close,
                'today_open': today_open,
                'today_close': today_close,
                'gap': gap,
                'gap_pct': gap_pct,
                'gap_type': gap_type,
                'gap_size': gap_size,
                'filled': filled,
                'fill_pct': fill_pct,
                'volume_ratio': volume_ratio,
                'from_open': from_open,
                'timestamp': datetime.now().isoformat()
            }

        except Exception:
            return None

    def scan_gaps(
        self,
        symbols: List[str],
        min_gap_pct: float = 0.3
    ) -> List[Dict]:
        """Scan symbols for gaps."""
        results = []

        print(f"Scanning {len(symbols)} symbols for gaps...")

        with ThreadPoolExecutor(max_workers=10) as executor:
            futures = {
                executor.submit(self.get_gap_data, s): s
                for s in symbols
            }

            for future in as_completed(futures):
                result = future.result()
                if result and abs(result['gap_pct']) >= min_gap_pct:
                    results.append(result)

        return results

    def print_gaps(
        self,
        results: List[Dict],
        show_filled: bool = False
    ):
        """Print gap scan results."""
        if not results:
            print("\nNo significant gaps found today")
            return

        # Sort by gap percentage (descending)
        results.sort(key=lambda x: abs(x['gap_pct']), reverse=True)

        print("\n" + "=" * 80)
        print(f"  GAP SCANNER - {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        print("=" * 80)

        # Gap Up
        gap_ups = [r for r in results if r['gap_type'] == 'UP']
        if gap_ups:
            print("\n  📈 GAP UP")
            print("-" * 80)
            print(f"  {'Symbol':<10} {'Gap':>8} {'Size':<8} {'Filled':>8} "
                  f"{'From Open':>10} {'Volume':>8}")
            print("-" * 80)

            for g in gap_ups:
                symbol = g['symbol']
                gap = g['gap_pct']
                size = g['gap_size']
                filled = "YES ✓" if g['filled'] else f"{g['fill_pct']:.0f}%"
                from_open = g['from_open']
                volume = g['volume_ratio']

                vol_ind = "🔥" if volume > 1.5 else ""
                move_ind = "↑" if from_open > 0 else "↓" if from_open < 0 else "→"

                print(f"  {symbol:<10} {gap:>+7.2f}% {size:<8} {filled:>8} "
                      f"{move_ind}{from_open:>+8.2f}% {volume:>6.1f}x {vol_ind}")

        # Gap Down
        gap_downs = [r for r in results if r['gap_type'] == 'DOWN']
        if gap_downs:
            print("\n  📉 GAP DOWN")
            print("-" * 80)
            print(f"  {'Symbol':<10} {'Gap':>8} {'Size':<8} {'Filled':>8} "
                  f"{'From Open':>10} {'Volume':>8}")
            print("-" * 80)

            for g in gap_downs:
                symbol = g['symbol']
                gap = g['gap_pct']
                size = g['gap_size']
                filled = "YES ✓" if g['filled'] else f"{g['fill_pct']:.0f}%"
                from_open = g['from_open']
                volume = g['volume_ratio']

                vol_ind = "🔥" if volume > 1.5 else ""
                move_ind = "↑" if from_open > 0 else "↓" if from_open < 0 else "→"

                print(f"  {symbol:<10} {gap:>+7.2f}% {size:<8} {filled:>8} "
                      f"{move_ind}{from_open:>+8.2f}% {volume:>6.1f}x {vol_ind}")

        # Summary
        print("\n" + "=" * 80)
        print("  SUMMARY")
        print("-" * 80)

        total_ups = len(gap_ups)
        total_downs = len(gap_downs)
        filled_count = len([r for r in results if r['filled']])

        print(f"  Gap Ups: {total_ups} | Gap Downs: {total_downs} | Filled: {filled_count}")

        # Trading opportunities
        print("\n  TRADING OPPORTUNITIES")
        print("-" * 80)

        # Unfilled gaps that might fill
        unfilled_ups = [g for g in gap_ups if not g['filled'] and g['gap_size'] in ['SMALL', 'MEDIUM']]
        unfilled_downs = [g for g in gap_downs if not g['filled'] and g['gap_size'] in ['SMALL', 'MEDIUM']]

        if unfilled_ups:
            print("  🎯 Fade Gap Up (short candidates):")
            for g in unfilled_ups[:3]:
                target = g['prev_close']
                print(f"     {g['symbol']}: gap {g['gap_pct']:+.2f}%, target ${target:.2f} (prev close)")

        if unfilled_downs:
            print("  🎯 Fade Gap Down (long candidates):")
            for g in unfilled_downs[:3]:
                target = g['prev_close']
                print(f"     {g['symbol']}: gap {g['gap_pct']:+.2f}%, target ${target:.2f} (prev close)")

        # Large unfilled gaps (continuation plays)
        large_unfilled = [r for r in results if not r['filled'] and r['gap_size'] == 'LARGE']
        if large_unfilled:
            print("\n  🚀 Large Gap Continuation Plays:")
            for g in large_unfilled[:3]:
                direction = "long" if g['gap_type'] == 'UP' else "short"
                print(f"     {g['symbol']}: {g['gap_pct']:+.2f}% gap - consider {direction}")

        print("\n" + "=" * 80)
        print("\n  Strategy Notes:")
        print("  • Small gaps (0.5-1.5%) often fill within the day")
        print("  • Large gaps (>3%) may continue or take days to fill")
        print("  • High volume confirms gap direction")
        print("  • First 15 minutes show gap's intention")
        print("=" * 80)


def main():
    parser = argparse.ArgumentParser(
        description='Scan for overnight gaps'
    )
    parser.add_argument('--extended', '-e', action='store_true',
                        help='Use extended watchlist')
    parser.add_argument('--min-gap', '-m', type=float, default=0.3,
                        help='Minimum gap percentage (default: 0.3)')
    parser.add_argument('--fill-check', '-f', action='store_true',
                        help='Focus on gap fill analysis')
    parser.add_argument('--json', '-j', action='store_true',
                        help='Output as JSON')

    args = parser.parse_args()

    if not YFINANCE_AVAILABLE:
        print("Error: yfinance required. Install with: pip install yfinance")
        return

    # Determine symbols
    symbols = EXTENDED_WATCHLIST if args.extended else CORE_WATCHLIST

    # Scan
    scanner = GapScanner()
    results = scanner.scan_gaps(symbols, min_gap_pct=args.min_gap)

    if args.json:
        import json
        print(json.dumps(results, indent=2, default=str))
        return

    scanner.print_gaps(results, show_filled=args.fill_check)


if __name__ == '__main__':
    main()
