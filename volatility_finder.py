#!/usr/bin/env python3
"""
Volatility Finder
=================
Scan for symbols with high volatility - great trading opportunities.
High volatility = more price movement = more profit potential.

Shows:
- ATR (Average True Range) as percentage
- Bollinger Band width
- Recent price range
- Volume confirmation

Usage:
    python volatility_finder.py                # Scan default watchlist
    python volatility_finder.py --crypto       # Crypto only (higher vol)
    python volatility_finder.py --min-vol 3    # Minimum 3% daily volatility
    python volatility_finder.py --sort atr     # Sort by ATR
"""

import argparse
from datetime import datetime
from typing import Dict, List, Any, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed
import numpy as np

# Try to import yfinance
try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False


# Watchlists
ALL_SYMBOLS = [
    # US Stocks
    'SPY', 'QQQ', 'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'TSLA', 'NVDA',
    'META', 'AMD', 'NFLX', 'DIS', 'BA', 'JPM', 'V', 'MA',
    # Leveraged ETFs (naturally higher volatility)
    'TQQQ', 'SQQQ', 'SOXL', 'SOXS', 'UPRO', 'SPXS', 'TNA', 'TZA',
    # Commodities & Volatility
    'GLD', 'SLV', 'USO', 'UNG', 'UVXY', 'VXX',
    # Sectors
    'XLE', 'XLF', 'ARKK', 'ARKG',
]

CRYPTO_SYMBOLS = [
    'BTC-USD', 'ETH-USD', 'SOL-USD', 'ADA-USD', 'XRP-USD',
    'DOGE-USD', 'AVAX-USD', 'LINK-USD', 'DOT-USD', 'ATOM-USD',
    'MATIC-USD', 'LTC-USD', 'SHIB-USD', 'AAVE-USD', 'UNI-USD'
]


class VolatilityFinder:
    """Finds symbols with high volatility for trading opportunities."""

    def __init__(self):
        pass

    def calculate_volatility(self, symbol: str, period: int = 20) -> Optional[Dict]:
        """Calculate volatility metrics for a symbol."""
        try:
            ticker = yf.Ticker(symbol)
            data = ticker.history(period="60d")

            if data.empty or len(data) < period:
                return None

            close = data['Close']
            high = data['High']
            low = data['Low']
            volume = data['Volume']

            current_price = close.iloc[-1]

            # ATR (Average True Range)
            tr1 = high - low
            tr2 = abs(high - close.shift(1))
            tr3 = abs(low - close.shift(1))
            true_range = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
            atr = true_range.rolling(period).mean().iloc[-1]
            atr_pct = (atr / current_price) * 100

            # Historical Volatility (standard deviation of returns)
            returns = close.pct_change().dropna()
            hist_vol = returns.std() * np.sqrt(252) * 100  # Annualized

            # Recent daily volatility
            recent_returns = returns.tail(5)
            recent_vol = recent_returns.std() * np.sqrt(252) * 100

            # Daily range percentage
            daily_range = ((high - low) / close) * 100
            avg_daily_range = daily_range.tail(period).mean()
            recent_range = daily_range.tail(5).mean()

            # Bollinger Band width
            sma20 = close.rolling(20).mean()
            std20 = close.rolling(20).std()
            bb_upper = sma20 + (std20 * 2)
            bb_lower = sma20 - (std20 * 2)
            bb_width = ((bb_upper - bb_lower) / sma20 * 100).iloc[-1]

            # Volume analysis
            avg_volume = volume.tail(20).mean()
            recent_volume = volume.tail(5).mean()
            volume_ratio = recent_volume / avg_volume if avg_volume > 0 else 1

            # Volatility trend (is vol increasing or decreasing?)
            old_vol = returns.tail(20).head(10).std()
            new_vol = returns.tail(10).std()
            vol_trend = "EXPANDING" if new_vol > old_vol * 1.2 else \
                        "CONTRACTING" if new_vol < old_vol * 0.8 else "STABLE"

            # Classify volatility level
            if atr_pct > 4:
                vol_level = "VERY_HIGH"
            elif atr_pct > 2.5:
                vol_level = "HIGH"
            elif atr_pct > 1.5:
                vol_level = "MODERATE"
            else:
                vol_level = "LOW"

            return {
                'symbol': symbol,
                'price': current_price,
                'atr': atr,
                'atr_pct': atr_pct,
                'hist_vol': hist_vol,
                'recent_vol': recent_vol,
                'avg_daily_range': avg_daily_range,
                'recent_range': recent_range,
                'bb_width': bb_width,
                'volume_ratio': volume_ratio,
                'vol_trend': vol_trend,
                'vol_level': vol_level,
                'timestamp': datetime.now().isoformat()
            }

        except Exception as e:
            return None

    def scan_volatility(
        self,
        symbols: List[str],
        min_atr_pct: float = 0
    ) -> List[Dict]:
        """Scan symbols for volatility."""
        results = []

        print(f"Scanning {len(symbols)} symbols for volatility...")

        with ThreadPoolExecutor(max_workers=10) as executor:
            futures = {
                executor.submit(self.calculate_volatility, s): s
                for s in symbols
            }

            for future in as_completed(futures):
                result = future.result()
                if result and result['atr_pct'] >= min_atr_pct:
                    results.append(result)

        return results

    def print_results(
        self,
        results: List[Dict],
        sort_by: str = 'atr_pct',
        top_n: int = 20
    ):
        """Print volatility scan results."""
        if not results:
            print("No results found")
            return

        # Sort results
        if sort_by == 'atr':
            results.sort(key=lambda x: x['atr_pct'], reverse=True)
        elif sort_by == 'bb':
            results.sort(key=lambda x: x['bb_width'], reverse=True)
        elif sort_by == 'range':
            results.sort(key=lambda x: x['recent_range'], reverse=True)
        elif sort_by == 'volume':
            results.sort(key=lambda x: x['volume_ratio'], reverse=True)
        else:
            results.sort(key=lambda x: x['atr_pct'], reverse=True)

        results = results[:top_n]

        print("\n" + "=" * 80)
        print(f"  VOLATILITY SCANNER - Top {len(results)} High Volatility Symbols")
        print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        print("=" * 80)

        # Header
        print(f"\n  {'Symbol':<10} {'Price':>10} {'ATR%':>8} {'Range%':>8} "
              f"{'BBWidth':>8} {'VolRatio':>8} {'Level':<10} {'Trend':<12}")
        print("-" * 80)

        for r in results:
            symbol = r['symbol']
            price = r['price']
            atr_pct = r['atr_pct']
            range_pct = r['recent_range']
            bb_width = r['bb_width']
            vol_ratio = r['volume_ratio']
            level = r['vol_level']
            trend = r['vol_trend']

            # Indicators
            vol_ind = "🔥" if atr_pct > 4 else ""
            trend_ind = "↑" if trend == "EXPANDING" else \
                        "↓" if trend == "CONTRACTING" else "→"

            print(f"  {symbol:<10} ${price:>9.2f} {atr_pct:>7.2f}% {range_pct:>7.2f}% "
                  f"{bb_width:>7.2f}% {vol_ratio:>7.1f}x {level:<10} {trend_ind}{trend:<11} {vol_ind}")

        print("=" * 80)

        # Summary stats
        very_high = len([r for r in results if r['vol_level'] == 'VERY_HIGH'])
        high = len([r for r in results if r['vol_level'] == 'HIGH'])
        expanding = len([r for r in results if r['vol_trend'] == 'EXPANDING'])

        print(f"\n  Summary:")
        print(f"  • Very High Volatility: {very_high}")
        print(f"  • High Volatility: {high}")
        print(f"  • Volatility Expanding: {expanding}")

        # Trading recommendations
        print("\n  Trading Recommendations:")
        print("-" * 80)

        # Best opportunities
        best = [r for r in results
                if r['vol_level'] in ['VERY_HIGH', 'HIGH']
                and r['vol_trend'] == 'EXPANDING']

        if best:
            print("  🔥 Hot Opportunities (High vol + expanding):")
            for b in best[:3]:
                print(f"     {b['symbol']}: {b['atr_pct']:.2f}% ATR, "
                      f"{b['volume_ratio']:.1f}x volume")

        # Breakout candidates
        breakout = [r for r in results
                    if r['vol_trend'] == 'CONTRACTING'
                    and r['bb_width'] < 5]

        if breakout:
            print("  📦 Breakout Candidates (Contracting vol):")
            for b in breakout[:3]:
                print(f"     {b['symbol']}: BB width {b['bb_width']:.2f}%")

        print("\n" + "=" * 80)
        print("\nHints:")
        print("  • High ATR% = larger price swings = bigger potential profits")
        print("  • Expanding volatility = momentum building")
        print("  • Contracting volatility = potential breakout coming")
        print("  • Use 'python quick_trade.py SYMBOL' to plan trades")
        print("=" * 80)


# Need pandas for some calculations
try:
    import pandas as pd
except ImportError:
    print("Warning: pandas required for full functionality")


def main():
    parser = argparse.ArgumentParser(
        description='Find high volatility trading opportunities'
    )
    parser.add_argument('--crypto', '-c', action='store_true',
                        help='Scan crypto only (higher volatility)')
    parser.add_argument('--all', '-a', action='store_true',
                        help='Scan all symbols including crypto')
    parser.add_argument('--min-vol', '-m', type=float, default=0,
                        help='Minimum ATR percentage (default: 0)')
    parser.add_argument('--sort', '-s', type=str, default='atr',
                        choices=['atr', 'bb', 'range', 'volume'],
                        help='Sort by: atr, bb (Bollinger), range, volume')
    parser.add_argument('--top', '-n', type=int, default=20,
                        help='Number of results to show (default: 20)')
    parser.add_argument('--json', '-j', action='store_true',
                        help='Output as JSON')

    args = parser.parse_args()

    if not YFINANCE_AVAILABLE:
        print("Error: yfinance required. Install with: pip install yfinance")
        return

    # Determine symbols to scan
    if args.crypto:
        symbols = CRYPTO_SYMBOLS
    elif args.all:
        symbols = list(set(ALL_SYMBOLS + CRYPTO_SYMBOLS))
    else:
        symbols = ALL_SYMBOLS

    # Scan
    finder = VolatilityFinder()
    results = finder.scan_volatility(symbols, min_atr_pct=args.min_vol)

    if args.json:
        import json
        print(json.dumps(results, indent=2, default=str))
        return

    finder.print_results(results, sort_by=args.sort, top_n=args.top)


if __name__ == '__main__':
    main()
