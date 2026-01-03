#!/usr/bin/env python3
"""
Correlation Matrix Analyzer
============================
Analyzes correlation between validated symbols to optimize portfolio diversification.

Usage:
    python correlation_matrix.py                # Analyze all validated symbols
    python correlation_matrix.py --days 60      # Use 60 days of data
    python correlation_matrix.py --cluster      # Show correlation clusters
"""

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path

try:
    import yfinance as yf
    import pandas as pd
    import numpy as np
except ImportError:
    print("Error: yfinance, pandas, numpy required")
    sys.exit(1)

# All 12 validated symbols
VALIDATED_SYMBOLS = [
    'IONQ', 'RGTI', 'QUBT', 'QBTS', 'ARQQ',  # Quantum
    'BITF', 'RIOT',  # BTC Miners
    'LAZR',  # Lidar
    'FCEL',  # Clean Energy
    'WKHS', 'LCID', 'OPEN',  # Crash Plays
]

CATEGORIES = {
    'IONQ': 'Quantum', 'RGTI': 'Quantum', 'QUBT': 'Quantum',
    'QBTS': 'Quantum', 'ARQQ': 'Quantum',
    'BITF': 'BTC', 'RIOT': 'BTC',
    'LAZR': 'Lidar',
    'FCEL': 'Energy',
    'WKHS': 'EV', 'LCID': 'EV', 'OPEN': 'Tech',
}


def fetch_prices(symbols: list, days: int = 90) -> pd.DataFrame:
    """Fetch daily closing prices for all symbols."""
    end = datetime.now()
    start = end - timedelta(days=days)

    prices = {}
    for symbol in symbols:
        try:
            ticker = yf.Ticker(symbol)
            df = ticker.history(start=start, end=end)
            if len(df) > 20:
                prices[symbol] = df['Close']
        except Exception as e:
            print(f"  Skip {symbol}: {e}")

    return pd.DataFrame(prices)


def calculate_returns(prices: pd.DataFrame) -> pd.DataFrame:
    """Calculate daily returns."""
    return prices.pct_change().dropna()


def analyze_correlation(symbols: list = None, days: int = 90, show_clusters: bool = False):
    """Analyze correlation between symbols."""
    if symbols is None:
        symbols = VALIDATED_SYMBOLS

    print(f"\n{'='*70}")
    print(f"CORRELATION MATRIX - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*70}")
    print(f"Analyzing {len(symbols)} symbols over {days} days")
    print(f"{'='*70}\n")

    # Fetch prices
    print("Fetching price data...")
    prices = fetch_prices(symbols, days)

    if prices.empty:
        print("Error: No price data available")
        return

    # Calculate returns
    returns = calculate_returns(prices)

    # Correlation matrix
    corr_matrix = returns.corr()

    # Print correlation matrix
    print(f"\nCORRELATION MATRIX:")
    print("-" * 70)

    # Header
    header = "        " + "".join(f"{s:>7}" for s in corr_matrix.columns)
    print(header)

    # Rows
    for symbol in corr_matrix.index:
        row = f"{symbol:<8}"
        for col in corr_matrix.columns:
            val = corr_matrix.loc[symbol, col]
            if symbol == col:
                row += "   1.00"
            elif val >= 0.7:
                row += f"  {val:+.2f}"  # High correlation
            elif val <= 0.3:
                row += f"  {val:+.2f}"  # Low correlation
            else:
                row += f"   {val:.2f}"  # Medium
        print(row)

    # Find high correlations
    print(f"\n{'='*70}")
    print("CORRELATION ANALYSIS")
    print(f"{'='*70}")

    # Get unique pairs with high correlation
    high_corr = []
    low_corr = []
    for i, s1 in enumerate(corr_matrix.columns):
        for j, s2 in enumerate(corr_matrix.columns):
            if i < j:  # Only upper triangle
                corr = corr_matrix.loc[s1, s2]
                if corr >= 0.7:
                    high_corr.append((s1, s2, corr))
                elif corr <= 0.3:
                    low_corr.append((s1, s2, corr))

    print(f"\n🔴 HIGH CORRELATION PAIRS (>= 0.70) - Avoid holding together:")
    high_corr.sort(key=lambda x: x[2], reverse=True)
    for s1, s2, corr in high_corr[:10]:
        print(f"  {s1:5} ↔ {s2:5}: {corr:.3f}  ({CATEGORIES.get(s1, '?')}/{CATEGORIES.get(s2, '?')})")

    print(f"\n🟢 LOW CORRELATION PAIRS (<= 0.30) - Good for diversification:")
    low_corr.sort(key=lambda x: x[2])
    for s1, s2, corr in low_corr[:10]:
        print(f"  {s1:5} ↔ {s2:5}: {corr:.3f}  ({CATEGORIES.get(s1, '?')}/{CATEGORIES.get(s2, '?')})")

    # Category analysis
    print(f"\n{'='*70}")
    print("CATEGORY CORRELATION")
    print(f"{'='*70}")

    # Get average correlation within and between categories
    categories = set(CATEGORIES.values())
    cat_symbols = {}
    for cat in categories:
        cat_symbols[cat] = [s for s in corr_matrix.columns if CATEGORIES.get(s) == cat]

    print("\nWithin-category correlation (internal diversification):")
    for cat, syms in cat_symbols.items():
        if len(syms) >= 2:
            pairs = []
            for i, s1 in enumerate(syms):
                for j, s2 in enumerate(syms):
                    if i < j:
                        pairs.append(corr_matrix.loc[s1, s2])
            if pairs:
                avg = np.mean(pairs)
                print(f"  {cat:10}: {avg:.3f} ({'HIGH' if avg > 0.6 else 'MEDIUM' if avg > 0.4 else 'LOW'})")

    # Cross-category correlation
    print("\nCross-category correlation (diversification potential):")
    cat_list = list(categories)
    for i, cat1 in enumerate(cat_list):
        for j, cat2 in enumerate(cat_list):
            if i < j and cat_symbols.get(cat1) and cat_symbols.get(cat2):
                pairs = []
                for s1 in cat_symbols[cat1]:
                    for s2 in cat_symbols[cat2]:
                        pairs.append(corr_matrix.loc[s1, s2])
                if pairs:
                    avg = np.mean(pairs)
                    print(f"  {cat1:8} ↔ {cat2:8}: {avg:.3f}")

    # Optimal diversified portfolios
    print(f"\n{'='*70}")
    print("OPTIMAL DIVERSIFIED PORTFOLIOS")
    print(f"{'='*70}")

    # Find best 4-symbol portfolio (minimize average correlation)
    from itertools import combinations

    best_portfolios = []
    for combo in combinations(corr_matrix.columns, 4):
        total_corr = 0
        count = 0
        for i, s1 in enumerate(combo):
            for j, s2 in enumerate(combo):
                if i < j:
                    total_corr += corr_matrix.loc[s1, s2]
                    count += 1
        avg_corr = total_corr / count if count > 0 else 0

        # Also check category diversity
        cats = set(CATEGORIES.get(s, 'Unknown') for s in combo)

        best_portfolios.append({
            'symbols': combo,
            'avg_corr': avg_corr,
            'num_categories': len(cats),
            'categories': cats,
        })

    # Sort by lowest correlation
    best_portfolios.sort(key=lambda x: x['avg_corr'])

    print("\n🏆 TOP 5 DIVERSIFIED PORTFOLIOS (4 symbols):")
    for i, p in enumerate(best_portfolios[:5], 1):
        syms = ", ".join(p['symbols'])
        cats = ", ".join(p['categories'])
        print(f"\n  #{i}: {syms}")
        print(f"      Avg Correlation: {p['avg_corr']:.3f}")
        print(f"      Categories ({p['num_categories']}): {cats}")

    # Find best 3-symbol portfolio
    best_3 = []
    for combo in combinations(corr_matrix.columns, 3):
        total_corr = 0
        count = 0
        for i, s1 in enumerate(combo):
            for j, s2 in enumerate(combo):
                if i < j:
                    total_corr += corr_matrix.loc[s1, s2]
                    count += 1
        avg_corr = total_corr / count if count > 0 else 0
        cats = set(CATEGORIES.get(s, 'Unknown') for s in combo)
        best_3.append({
            'symbols': combo,
            'avg_corr': avg_corr,
            'num_categories': len(cats),
        })

    best_3.sort(key=lambda x: x['avg_corr'])

    print("\n🏆 TOP 3 DIVERSIFIED PORTFOLIOS (3 symbols):")
    for i, p in enumerate(best_3[:3], 1):
        syms = ", ".join(p['symbols'])
        print(f"  #{i}: {syms} (corr: {p['avg_corr']:.3f})")

    print(f"\n{'='*70}")

    return corr_matrix


def main():
    parser = argparse.ArgumentParser(
        description="Analyze correlation between validated symbols",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument(
        '--days', '-d',
        type=int,
        default=90,
        help='Lookback period (default: 90)'
    )

    parser.add_argument(
        '--symbols', '-s',
        nargs='+',
        default=VALIDATED_SYMBOLS,
        help='Symbols to analyze'
    )

    parser.add_argument(
        '--cluster',
        action='store_true',
        help='Show correlation clusters'
    )

    args = parser.parse_args()

    analyze_correlation(
        symbols=args.symbols,
        days=args.days,
        show_clusters=args.cluster
    )


if __name__ == "__main__":
    main()
