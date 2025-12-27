#!/usr/bin/env python3
"""
Position Correlation Checker
============================
Checks correlation between potential new positions and existing
portfolio to avoid concentrated risk.

Features:
- Calculates correlation matrix
- Warns about highly correlated pairs
- Suggests position sizing adjustments
- Shows sector exposure

Usage:
    python check_correlation.py AAPL            # Check AAPL vs portfolio
    python check_correlation.py TSLA NVDA       # Check multiple symbols
    python check_correlation.py --portfolio     # Show portfolio correlation
"""

import argparse
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple

# Try to import libraries
try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False

try:
    import numpy as np
    NUMPY_AVAILABLE = True
except ImportError:
    NUMPY_AVAILABLE = False


class CorrelationChecker:
    """Checks correlation between symbols and portfolio."""

    # Sector classification
    SECTORS = {
        'AAPL': 'Tech', 'MSFT': 'Tech', 'GOOGL': 'Tech', 'AMZN': 'Tech',
        'META': 'Tech', 'NVDA': 'Semiconductors', 'AMD': 'Semiconductors',
        'TSLA': 'Auto', 'NFLX': 'Tech',
        'SPY': 'Index', 'QQQ': 'Index', 'DIA': 'Index', 'IWM': 'Index',
        'TQQQ': 'LeveragedTech', 'SQQQ': 'InverseTech', 'SOXL': 'LeveragedSemi',
        'XLK': 'Tech', 'XLF': 'Financials', 'XLE': 'Energy', 'XLV': 'Healthcare',
        'BTC-USD': 'Crypto', 'ETH-USD': 'Crypto', 'SOL-USD': 'Crypto',
        'DOGE-USD': 'Crypto', 'XRP-USD': 'Crypto',
        'GLD': 'Gold', 'SLV': 'Silver', 'USO': 'Oil',
    }

    # Known high correlations
    HIGH_CORR_PAIRS = [
        ('TQQQ', 'QQQ'), ('SOXL', 'NVDA'), ('SOXL', 'AMD'),
        ('SPY', 'QQQ'), ('AAPL', 'MSFT'), ('NVDA', 'AMD'),
        ('BTC-USD', 'ETH-USD'), ('SOL-USD', 'ETH-USD'),
        ('META', 'GOOGL'), ('TSLA', 'ARKK'),
    ]

    CORRELATION_THRESHOLDS = {
        'very_high': 0.85,
        'high': 0.70,
        'moderate': 0.50,
        'low': 0.30
    }

    def __init__(self, paper_db_path: str = None):
        if not YFINANCE_AVAILABLE:
            raise ImportError("yfinance required: pip install yfinance")
        if not NUMPY_AVAILABLE:
            raise ImportError("numpy required: pip install numpy")

        if paper_db_path is None:
            paper_db_path = Path(__file__).parent / "data" / "paper_trading.db"
        self.paper_db_path = Path(paper_db_path)

    def get_open_positions(self) -> List[str]:
        """Get symbols of open positions."""
        if not self.paper_db_path.exists():
            return []

        try:
            with sqlite3.connect(self.paper_db_path) as conn:
                rows = conn.execute(
                    "SELECT DISTINCT symbol FROM positions WHERE status = 'open'"
                ).fetchall()
                return [r[0] for r in rows]
        except Exception:
            return []

    def get_historical_prices(self, symbols: List[str], days: int = 60) -> Dict[str, List[float]]:
        """Get historical closing prices for symbols."""
        prices = {}
        for symbol in symbols:
            try:
                ticker = yf.Ticker(symbol)
                data = ticker.history(period=f"{days}d")
                if not data.empty:
                    prices[symbol] = data['Close'].tolist()
            except Exception:
                continue
        return prices

    def calculate_correlation(self, prices1: List[float], prices2: List[float]) -> float:
        """Calculate Pearson correlation between two price series."""
        # Align lengths
        min_len = min(len(prices1), len(prices2))
        if min_len < 20:
            return 0.0

        p1 = np.array(prices1[-min_len:])
        p2 = np.array(prices2[-min_len:])

        # Calculate returns
        r1 = np.diff(p1) / p1[:-1]
        r2 = np.diff(p2) / p2[:-1]

        # Correlation
        return np.corrcoef(r1, r2)[0, 1]

    def classify_correlation(self, corr: float) -> Tuple[str, str]:
        """Classify correlation level and provide recommendation."""
        abs_corr = abs(corr)

        if abs_corr >= self.CORRELATION_THRESHOLDS['very_high']:
            level = "VERY HIGH"
            rec = "AVOID - essentially same position"
        elif abs_corr >= self.CORRELATION_THRESHOLDS['high']:
            level = "HIGH"
            rec = "CAUTION - reduce combined size by 50%"
        elif abs_corr >= self.CORRELATION_THRESHOLDS['moderate']:
            level = "MODERATE"
            rec = "OK - normal sizing"
        else:
            level = "LOW"
            rec = "GOOD - diversified"

        return level, rec

    def get_sector(self, symbol: str) -> str:
        """Get sector for a symbol."""
        if symbol in self.SECTORS:
            return self.SECTORS[symbol]
        elif symbol.endswith('-USD'):
            return 'Crypto'
        else:
            return 'Unknown'

    def check_symbol(self, new_symbol: str, portfolio_symbols: List[str]) -> Dict:
        """Check correlation of new symbol against portfolio."""
        all_symbols = [new_symbol] + portfolio_symbols
        prices = self.get_historical_prices(all_symbols, days=60)

        if new_symbol not in prices:
            return {
                'symbol': new_symbol,
                'error': 'Could not fetch price data'
            }

        new_prices = prices[new_symbol]
        new_sector = self.get_sector(new_symbol)

        correlations = []
        sector_exposure = {}

        for portfolio_sym in portfolio_symbols:
            if portfolio_sym in prices:
                corr = self.calculate_correlation(new_prices, prices[portfolio_sym])
                level, rec = self.classify_correlation(corr)

                correlations.append({
                    'symbol': portfolio_sym,
                    'correlation': corr,
                    'level': level,
                    'recommendation': rec,
                    'sector': self.get_sector(portfolio_sym)
                })

                # Track sector exposure
                sector = self.get_sector(portfolio_sym)
                sector_exposure[sector] = sector_exposure.get(sector, 0) + 1

        # Check if new symbol adds to sector concentration
        if new_sector in sector_exposure:
            sector_warning = f"Adding more {new_sector} exposure ({sector_exposure[new_sector]+1} positions)"
        else:
            sector_warning = None

        # Calculate max correlation
        max_corr = max([c['correlation'] for c in correlations]) if correlations else 0
        max_level, _ = self.classify_correlation(max_corr)

        # Overall recommendation
        if max_corr >= self.CORRELATION_THRESHOLDS['very_high']:
            overall = "AVOID"
            size_multiplier = 0.0
        elif max_corr >= self.CORRELATION_THRESHOLDS['high']:
            overall = "REDUCE SIZE"
            size_multiplier = 0.5
        elif max_corr >= self.CORRELATION_THRESHOLDS['moderate']:
            overall = "PROCEED"
            size_multiplier = 0.75
        else:
            overall = "PROCEED"
            size_multiplier = 1.0

        return {
            'symbol': new_symbol,
            'sector': new_sector,
            'correlations': sorted(correlations, key=lambda x: abs(x['correlation']), reverse=True),
            'max_correlation': max_corr,
            'max_level': max_level,
            'overall_recommendation': overall,
            'size_multiplier': size_multiplier,
            'sector_warning': sector_warning
        }

    def get_portfolio_correlation_matrix(self) -> Dict:
        """Calculate correlation matrix for current portfolio."""
        positions = self.get_open_positions()

        if not positions:
            return {'error': 'No open positions'}

        if len(positions) < 2:
            return {'error': 'Need at least 2 positions for correlation'}

        prices = self.get_historical_prices(positions, days=60)

        matrix = {}
        high_correlations = []

        for i, sym1 in enumerate(positions):
            if sym1 not in prices:
                continue

            for sym2 in positions[i+1:]:
                if sym2 not in prices:
                    continue

                corr = self.calculate_correlation(prices[sym1], prices[sym2])
                pair_key = f"{sym1}/{sym2}"
                level, _ = self.classify_correlation(corr)

                matrix[pair_key] = {
                    'correlation': corr,
                    'level': level
                }

                if abs(corr) >= self.CORRELATION_THRESHOLDS['high']:
                    high_correlations.append({
                        'pair': pair_key,
                        'correlation': corr,
                        'level': level
                    })

        return {
            'positions': positions,
            'matrix': matrix,
            'high_correlations': sorted(high_correlations, key=lambda x: abs(x['correlation']), reverse=True),
            'diversification_score': self._calculate_diversification_score(matrix)
        }

    def _calculate_diversification_score(self, matrix: Dict) -> float:
        """Calculate diversification score (0-100)."""
        if not matrix:
            return 100

        avg_corr = sum(abs(m['correlation']) for m in matrix.values()) / len(matrix)
        # Higher score = better diversified (lower correlation)
        return max(0, min(100, (1 - avg_corr) * 100))

    def print_check(self, symbols: List[str]):
        """Print correlation check results."""
        portfolio = self.get_open_positions()

        print("\n" + "=" * 70)
        print("CORRELATION CHECK")
        print("=" * 70)

        if portfolio:
            print(f"\nCurrent Portfolio: {', '.join(portfolio)}")
        else:
            print("\nNo current positions")

        for symbol in symbols:
            print("\n" + "-" * 70)
            print(f"Checking: {symbol}")
            print("-" * 70)

            if not portfolio:
                print(f"  Sector: {self.get_sector(symbol)}")
                print(f"  No existing positions to compare")
                print(f"  Recommendation: PROCEED (first position)")
                continue

            result = self.check_symbol(symbol, portfolio)

            if 'error' in result:
                print(f"  Error: {result['error']}")
                continue

            print(f"  Sector: {result['sector']}")

            if result['sector_warning']:
                print(f"  Warning: {result['sector_warning']}")

            print(f"\n  Correlations with portfolio:")
            for corr in result['correlations'][:5]:
                bar_len = int(abs(corr['correlation']) * 20)
                bar = '#' * bar_len
                sign = '+' if corr['correlation'] >= 0 else '-'
                print(f"    {corr['symbol']:<10} {sign}{abs(corr['correlation']):.2f} {bar} [{corr['level']}]")

            print(f"\n  Max Correlation: {result['max_correlation']:.2f} ({result['max_level']})")
            print(f"  Recommendation: {result['overall_recommendation']}")
            print(f"  Size Multiplier: {result['size_multiplier']:.0%}")

        print("\n" + "=" * 70)

    def print_portfolio_matrix(self):
        """Print portfolio correlation matrix."""
        result = self.get_portfolio_correlation_matrix()

        print("\n" + "=" * 70)
        print("PORTFOLIO CORRELATION MATRIX")
        print("=" * 70)

        if 'error' in result:
            print(f"\n{result['error']}")
            return

        print(f"\nPositions: {', '.join(result['positions'])}")
        print(f"Diversification Score: {result['diversification_score']:.0f}/100")

        if result['high_correlations']:
            print("\nHigh Correlation Pairs:")
            for pair in result['high_correlations']:
                print(f"  {pair['pair']}: {pair['correlation']:.2f} ({pair['level']})")
        else:
            print("\nNo high correlations - portfolio is well diversified")

        print("\nAll Pairs:")
        for pair, data in sorted(result['matrix'].items(), key=lambda x: abs(x[1]['correlation']), reverse=True):
            bar_len = int(abs(data['correlation']) * 20)
            bar = '#' * bar_len
            print(f"  {pair:<20} {data['correlation']:+.2f} {bar}")

        print("=" * 70)


def main():
    parser = argparse.ArgumentParser(
        description='Check correlation between symbols and portfolio'
    )
    parser.add_argument('symbols', nargs='*',
                        help='Symbols to check')
    parser.add_argument('--portfolio', '-p', action='store_true',
                        help='Show portfolio correlation matrix')

    args = parser.parse_args()

    try:
        checker = CorrelationChecker()

        if args.portfolio:
            checker.print_portfolio_matrix()
        elif args.symbols:
            checker.print_check(args.symbols)
        else:
            print("\nUsage:")
            print("  python check_correlation.py AAPL       # Check AAPL vs portfolio")
            print("  python check_correlation.py --portfolio # Show portfolio correlations")

    except ImportError as e:
        print(f"\nError: {e}")
    except Exception as e:
        print(f"\nError: {e}")


if __name__ == '__main__':
    main()
