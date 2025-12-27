#!/usr/bin/env python3
"""
Sector Heatmap
==============
Visual overview of sector performance. See which sectors are
hot (green) and which are cold (red) at a glance.

Shows:
- All 11 GICS sectors ranked by performance
- Daily, weekly, and monthly changes
- Relative strength vs SPY
- Volume analysis
- ASCII heatmap visualization

Usage:
    python sector_heatmap.py              # Show sector heatmap
    python sector_heatmap.py --weekly     # Show weekly performance
    python sector_heatmap.py --monthly    # Show monthly performance
    python sector_heatmap.py --detailed   # Include top holdings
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


# GICS Sectors with their ETFs
SECTORS = {
    'XLK': {'name': 'Technology', 'top_holdings': ['AAPL', 'MSFT', 'NVDA']},
    'XLV': {'name': 'Healthcare', 'top_holdings': ['UNH', 'JNJ', 'LLY']},
    'XLF': {'name': 'Financials', 'top_holdings': ['BRK-B', 'JPM', 'V']},
    'XLY': {'name': 'Consumer Disc.', 'top_holdings': ['AMZN', 'TSLA', 'HD']},
    'XLP': {'name': 'Consumer Staples', 'top_holdings': ['PG', 'COST', 'WMT']},
    'XLE': {'name': 'Energy', 'top_holdings': ['XOM', 'CVX', 'COP']},
    'XLI': {'name': 'Industrials', 'top_holdings': ['CAT', 'RTX', 'UNP']},
    'XLB': {'name': 'Materials', 'top_holdings': ['LIN', 'APD', 'SHW']},
    'XLU': {'name': 'Utilities', 'top_holdings': ['NEE', 'DUK', 'SO']},
    'XLRE': {'name': 'Real Estate', 'top_holdings': ['PLD', 'AMT', 'EQIX']},
    'XLC': {'name': 'Comm. Services', 'top_holdings': ['META', 'GOOGL', 'NFLX']},
}


class SectorHeatmap:
    """Generates sector performance heatmap."""

    def __init__(self):
        pass

    def get_sector_data(self, symbol: str, period: str = "1mo") -> Optional[Dict]:
        """Get performance data for a sector ETF."""
        try:
            ticker = yf.Ticker(symbol)
            data = ticker.history(period=period)

            if data.empty or len(data) < 5:
                return None

            close = data['Close']
            volume = data['Volume']
            current = close.iloc[-1]

            # Calculate changes
            daily_change = 0
            weekly_change = 0
            monthly_change = 0

            if len(close) >= 2:
                prev = close.iloc[-2]
                daily_change = ((current - prev) / prev) * 100

            if len(close) >= 5:
                week_ago = close.iloc[-5]
                weekly_change = ((current - week_ago) / week_ago) * 100

            if len(close) >= 20:
                month_ago = close.iloc[-20]
                monthly_change = ((current - month_ago) / month_ago) * 100
            elif len(close) >= 2:
                first = close.iloc[0]
                monthly_change = ((current - first) / first) * 100

            # Volume analysis
            avg_volume = volume.mean()
            recent_volume = volume.iloc[-1]
            volume_ratio = recent_volume / avg_volume if avg_volume > 0 else 1

            return {
                'symbol': symbol,
                'price': current,
                'daily_change': daily_change,
                'weekly_change': weekly_change,
                'monthly_change': monthly_change,
                'volume_ratio': volume_ratio,
            }

        except Exception:
            return None

    def get_spy_benchmark(self) -> Optional[Dict]:
        """Get SPY performance for relative strength calculation."""
        return self.get_sector_data('SPY', period="1mo")

    def scan_sectors(self) -> Dict[str, Dict]:
        """Scan all sectors for performance data."""
        results = {}
        spy = self.get_spy_benchmark()

        with ThreadPoolExecutor(max_workers=12) as executor:
            futures = {
                executor.submit(self.get_sector_data, symbol): symbol
                for symbol in SECTORS.keys()
            }

            for future in as_completed(futures):
                symbol = futures[future]
                result = future.result()
                if result:
                    # Add sector name
                    result['name'] = SECTORS[symbol]['name']
                    result['top_holdings'] = SECTORS[symbol]['top_holdings']

                    # Calculate relative strength vs SPY
                    if spy:
                        result['rs_daily'] = result['daily_change'] - spy['daily_change']
                        result['rs_weekly'] = result['weekly_change'] - spy['weekly_change']
                        result['rs_monthly'] = result['monthly_change'] - spy['monthly_change']
                    else:
                        result['rs_daily'] = 0
                        result['rs_weekly'] = 0
                        result['rs_monthly'] = 0

                    results[symbol] = result

        return results

    def generate_heatmap_bar(self, value: float, width: int = 20) -> str:
        """Generate an ASCII heatmap bar."""
        # Scale: -5% to +5% maps to full bar
        scaled = max(-5, min(5, value)) / 5  # Clamp to -1 to 1

        if scaled >= 0:
            # Green bar (positive)
            filled = int(scaled * width)
            bar = " " * width + "|" + "█" * filled + " " * (width - filled)
        else:
            # Red bar (negative)
            filled = int(abs(scaled) * width)
            bar = " " * (width - filled) + "░" * filled + "|" + " " * width

        return bar

    def print_heatmap(
        self,
        sectors: Dict[str, Dict],
        timeframe: str = 'daily',
        show_detailed: bool = False
    ):
        """Print sector heatmap."""
        print("\n" + "=" * 80)
        print(f"  SECTOR HEATMAP - {timeframe.upper()} Performance")
        print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        print("=" * 80)

        # Determine which change to use
        if timeframe == 'weekly':
            change_key = 'weekly_change'
            rs_key = 'rs_weekly'
        elif timeframe == 'monthly':
            change_key = 'monthly_change'
            rs_key = 'rs_monthly'
        else:
            change_key = 'daily_change'
            rs_key = 'rs_daily'

        # Sort by performance
        sorted_sectors = sorted(
            sectors.items(),
            key=lambda x: x[1][change_key],
            reverse=True
        )

        # Print header
        print(f"\n  {'Sector':<18} {'Change':>8}  {'vs SPY':>8}  {'Heatmap':<42}")
        print("-" * 80)

        for symbol, data in sorted_sectors:
            name = data['name'][:18]
            change = data[change_key]
            rs = data[rs_key]

            # Indicators
            if change > 2:
                indicator = "🔥"
            elif change > 0:
                indicator = "📈"
            elif change > -2:
                indicator = "📉"
            else:
                indicator = "❄️"

            bar = self.generate_heatmap_bar(change)

            print(f"  {name:<18} {change:>+7.2f}%  {rs:>+7.2f}%  {bar} {indicator}")

        # Summary
        print("-" * 80)

        # Leaders and laggards
        if sorted_sectors:
            leader = sorted_sectors[0]
            laggard = sorted_sectors[-1]

            print(f"\n  🏆 Leader: {leader[1]['name']} ({leader[1][change_key]:+.2f}%)")
            print(f"  ⚠️ Laggard: {laggard[1]['name']} ({laggard[1][change_key]:+.2f}%)")

        # Rotation insight
        outperformers = [s for s, d in sectors.items() if d[rs_key] > 1]
        underperformers = [s for s, d in sectors.items() if d[rs_key] < -1]

        if outperformers:
            names = [SECTORS[s]['name'] for s in outperformers[:3]]
            print(f"\n  💪 Outperforming SPY: {', '.join(names)}")

        if underperformers:
            names = [SECTORS[s]['name'] for s in underperformers[:3]]
            print(f"  📊 Underperforming SPY: {', '.join(names)}")

        # Detailed view with top holdings
        if show_detailed:
            print("\n" + "=" * 80)
            print("  SECTOR DETAILS")
            print("=" * 80)

            for symbol, data in sorted_sectors:
                name = data['name']
                holdings = data.get('top_holdings', [])

                print(f"\n  {symbol}: {name}")
                print(f"     Price: ${data['price']:.2f}")
                print(f"     Daily: {data['daily_change']:+.2f}%")
                print(f"     Weekly: {data['weekly_change']:+.2f}%")
                print(f"     Monthly: {data['monthly_change']:+.2f}%")
                print(f"     Volume: {data['volume_ratio']:.1f}x normal")
                print(f"     Holdings: {', '.join(holdings)}")

        print("\n" + "=" * 80)

        # Trading suggestions
        print("\n  Trading Suggestions:")
        print("-" * 80)

        # Strong sectors for longs
        strong = [s for s, d in sorted_sectors[:3] if d[change_key] > 0]
        if strong:
            suggestions = []
            for s in strong:
                holdings = SECTORS[s]['top_holdings']
                suggestions.extend(holdings[:2])
            print(f"  📈 Long candidates: {', '.join(suggestions)}")

        # Weak sectors for shorts/avoids
        weak = [s for s, d in sorted_sectors[-3:] if d[change_key] < 0]
        if weak:
            suggestions = []
            for s in weak:
                holdings = SECTORS[s]['top_holdings']
                suggestions.extend(holdings[:2])
            print(f"  📉 Avoid/Short: {', '.join(suggestions)}")

        # Rotation plays
        if outperformers and underperformers:
            print(f"  🔄 Rotation: Rotate from {SECTORS[underperformers[0]]['name']} "
                  f"to {SECTORS[outperformers[0]]['name']}")

        print("=" * 80)


def main():
    parser = argparse.ArgumentParser(
        description='Sector performance heatmap'
    )
    parser.add_argument('--weekly', '-w', action='store_true',
                        help='Show weekly performance')
    parser.add_argument('--monthly', '-m', action='store_true',
                        help='Show monthly performance')
    parser.add_argument('--detailed', '-d', action='store_true',
                        help='Show detailed view with holdings')
    parser.add_argument('--json', '-j', action='store_true',
                        help='Output as JSON')

    args = parser.parse_args()

    if not YFINANCE_AVAILABLE:
        print("Error: yfinance required. Install with: pip install yfinance")
        return

    # Determine timeframe
    if args.monthly:
        timeframe = 'monthly'
    elif args.weekly:
        timeframe = 'weekly'
    else:
        timeframe = 'daily'

    # Scan sectors
    heatmap = SectorHeatmap()
    print("Scanning sectors...")
    sectors = heatmap.scan_sectors()

    if args.json:
        import json
        print(json.dumps(sectors, indent=2, default=str))
        return

    heatmap.print_heatmap(sectors, timeframe=timeframe, show_detailed=args.detailed)


if __name__ == '__main__':
    main()
