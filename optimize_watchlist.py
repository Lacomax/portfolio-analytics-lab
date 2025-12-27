#!/usr/bin/env python3
"""
Watchlist Optimizer
===================
Analyzes historical signal and trade performance to recommend an
optimized watchlist focused on the best-performing symbols.

Features:
- Calculates expected edge per symbol
- Ranks symbols by profitability
- Identifies consistently losing symbols
- Generates focused watchlist
- Tracks performance by asset class

Usage:
    python optimize_watchlist.py              # Analyze all symbols
    python optimize_watchlist.py --top 10     # Show top 10 symbols
    python optimize_watchlist.py --generate   # Generate optimized watchlist
    python optimize_watchlist.py --export     # Export to watchlist.txt
"""

import argparse
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, asdict
from collections import defaultdict
import json


@dataclass
class SymbolPerformance:
    """Performance metrics for a single symbol."""
    symbol: str
    asset_class: str
    total_signals: int
    traded_signals: int
    wins: int
    losses: int
    win_rate: float
    total_pnl: float
    avg_pnl: float
    avg_score: float
    profit_factor: float
    expected_edge: float
    recommendation: str  # INCLUDE, EXCLUDE, WATCH


class WatchlistOptimizer:
    """Optimizes the trading watchlist based on historical performance."""

    # Asset class classification
    ASSET_CLASSES = {
        # US Large Cap
        'SPY': 'US_INDEX', 'QQQ': 'US_INDEX', 'DIA': 'US_INDEX', 'IWM': 'US_INDEX',
        # Leveraged ETFs
        'TQQQ': 'LEVERAGED', 'SQQQ': 'LEVERAGED', 'SOXL': 'LEVERAGED', 'SOXS': 'LEVERAGED',
        'UPRO': 'LEVERAGED', 'SPXS': 'LEVERAGED', 'TNA': 'LEVERAGED', 'TZA': 'LEVERAGED',
        'UVXY': 'VOLATILITY', 'VXX': 'VOLATILITY', 'SVXY': 'VOLATILITY',
        # Tech
        'AAPL': 'TECH', 'MSFT': 'TECH', 'GOOGL': 'TECH', 'AMZN': 'TECH',
        'META': 'TECH', 'NVDA': 'TECH', 'TSLA': 'TECH', 'AMD': 'TECH', 'NFLX': 'TECH',
        # Crypto
        'BTC-USD': 'CRYPTO', 'ETH-USD': 'CRYPTO', 'SOL-USD': 'CRYPTO',
        'DOGE-USD': 'CRYPTO', 'XRP-USD': 'CRYPTO', 'ADA-USD': 'CRYPTO',
        'AVAX-USD': 'CRYPTO', 'LINK-USD': 'CRYPTO', 'DOT-USD': 'CRYPTO',
        'ATOM-USD': 'CRYPTO', 'AAVE-USD': 'DEFI', 'SHIB-USD': 'CRYPTO',
        'LTC-USD': 'CRYPTO',
        # Commodities
        'GLD': 'COMMODITY', 'SLV': 'COMMODITY', 'USO': 'COMMODITY', 'UNG': 'COMMODITY',
        'GDX': 'MINERS', 'NUGT': 'MINERS', 'JNUG': 'MINERS',
        # Bonds
        'TLT': 'BONDS', 'TBT': 'BONDS', 'TMF': 'BONDS',
        # Sectors
        'XLK': 'SECTOR', 'XLF': 'SECTOR', 'XLE': 'SECTOR', 'XLV': 'SECTOR',
        'XLY': 'SECTOR', 'XLP': 'SECTOR', 'XLI': 'SECTOR', 'XLB': 'SECTOR',
        'XLU': 'SECTOR', 'XLRE': 'SECTOR',
        # International
        'EEM': 'INTL', 'FXI': 'INTL', 'EWZ': 'INTL', 'EWJ': 'INTL', 'MCHI': 'INTL',
        # Innovation
        'ARKK': 'INNOVATION', 'ARKG': 'INNOVATION', 'SMH': 'SECTOR',
    }

    def __init__(self, signals_db_path: str = None, paper_db_path: str = None):
        if signals_db_path is None:
            signals_db_path = Path(__file__).parent / "data" / "signals.db"
        if paper_db_path is None:
            paper_db_path = Path(__file__).parent / "data" / "paper_trading.db"

        self.signals_db_path = Path(signals_db_path)
        self.paper_db_path = Path(paper_db_path)

    def get_asset_class(self, symbol: str) -> str:
        """Classify a symbol by asset class."""
        if symbol in self.ASSET_CLASSES:
            return self.ASSET_CLASSES[symbol]
        elif symbol.endswith('-USD'):
            return 'CRYPTO'
        elif symbol.startswith('X') and len(symbol) == 3:
            return 'SECTOR'
        else:
            return 'STOCK'

    def get_signals_by_symbol(self, days: int = 60) -> Dict[str, List[Dict]]:
        """Get all signals grouped by symbol."""
        if not self.signals_db_path.exists():
            return {}

        symbol_signals = defaultdict(list)

        try:
            with sqlite3.connect(self.signals_db_path) as conn:
                conn.row_factory = sqlite3.Row
                cutoff = (datetime.now() - timedelta(days=days)).isoformat()

                rows = conn.execute("""
                    SELECT * FROM signals
                    WHERE timestamp > ?
                    ORDER BY timestamp DESC
                """, (cutoff,)).fetchall()

                for row in rows:
                    signal = dict(row)
                    symbol_signals[signal['symbol']].append(signal)

        except Exception as e:
            print(f"Error reading signals: {e}")

        return dict(symbol_signals)

    def get_trades_by_symbol(self) -> Dict[str, List[Dict]]:
        """Get all closed trades grouped by symbol."""
        if not self.paper_db_path.exists():
            return {}

        symbol_trades = defaultdict(list)

        try:
            with sqlite3.connect(self.paper_db_path) as conn:
                conn.row_factory = sqlite3.Row

                rows = conn.execute("""
                    SELECT * FROM positions
                    WHERE status != 'open'
                """).fetchall()

                for row in rows:
                    trade = dict(row)
                    symbol_trades[trade['symbol']].append(trade)

        except Exception as e:
            print(f"Error reading trades: {e}")

        return dict(symbol_trades)

    def analyze_symbol(
        self,
        symbol: str,
        signals: List[Dict],
        trades: List[Dict]
    ) -> SymbolPerformance:
        """Analyze performance for a single symbol."""
        asset_class = self.get_asset_class(symbol)

        # Signal stats
        total_signals = len(signals)
        avg_score = sum(abs(s.get('score', 0)) for s in signals) / total_signals if signals else 0

        # Trade stats
        traded = len(trades)
        wins = len([t for t in trades if (t.get('pnl') or 0) > 0])
        losses = len([t for t in trades if (t.get('pnl') or 0) <= 0])
        win_rate = (wins / traded * 100) if traded > 0 else 0

        total_pnl = sum(t.get('pnl', 0) or 0 for t in trades)
        avg_pnl = total_pnl / traded if traded > 0 else 0

        # Profit factor
        gross_profit = sum(t.get('pnl', 0) or 0 for t in trades if (t.get('pnl') or 0) > 0)
        gross_loss = abs(sum(t.get('pnl', 0) or 0 for t in trades if (t.get('pnl') or 0) < 0))
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')

        # Expected edge (simplified: win% * avg_win - loss% * avg_loss)
        avg_win = gross_profit / wins if wins > 0 else 0
        avg_loss = gross_loss / losses if losses > 0 else 0
        expected_edge = (win_rate/100 * avg_win) - ((100-win_rate)/100 * avg_loss)

        # Recommendation logic
        if traded >= 3:
            if win_rate >= 60 and expected_edge > 10:
                recommendation = "INCLUDE"
            elif win_rate < 45 or expected_edge < -10:
                recommendation = "EXCLUDE"
            else:
                recommendation = "WATCH"
        elif total_signals >= 10:
            # Not enough trades but lots of signals - use signal quality
            if avg_score >= 55:
                recommendation = "WATCH"
            else:
                recommendation = "EXCLUDE"
        else:
            recommendation = "INSUFFICIENT_DATA"

        return SymbolPerformance(
            symbol=symbol,
            asset_class=asset_class,
            total_signals=total_signals,
            traded_signals=traded,
            wins=wins,
            losses=losses,
            win_rate=win_rate,
            total_pnl=total_pnl,
            avg_pnl=avg_pnl,
            avg_score=avg_score,
            profit_factor=profit_factor,
            expected_edge=expected_edge,
            recommendation=recommendation
        )

    def analyze_all(self, days: int = 60) -> List[SymbolPerformance]:
        """Analyze all symbols."""
        signals_by_symbol = self.get_signals_by_symbol(days)
        trades_by_symbol = self.get_trades_by_symbol()

        # Get all unique symbols
        all_symbols = set(signals_by_symbol.keys()) | set(trades_by_symbol.keys())

        results = []
        for symbol in all_symbols:
            signals = signals_by_symbol.get(symbol, [])
            trades = trades_by_symbol.get(symbol, [])

            if not signals and not trades:
                continue

            perf = self.analyze_symbol(symbol, signals, trades)
            results.append(perf)

        # Sort by expected edge
        results.sort(key=lambda x: x.expected_edge, reverse=True)

        return results

    def generate_optimized_watchlist(
        self,
        results: List[SymbolPerformance],
        max_symbols: int = 20
    ) -> Dict[str, List[str]]:
        """Generate an optimized watchlist by asset class."""
        watchlist = {
            'primary': [],      # Best performers to trade
            'secondary': [],    # Good but watch closely
            'avoid': [],        # Don't trade these
        }

        # Get INCLUDE recommendations first
        included = [r for r in results if r.recommendation == "INCLUDE"]
        included.sort(key=lambda x: x.expected_edge, reverse=True)

        for r in included[:max_symbols]:
            watchlist['primary'].append(r.symbol)

        # Get WATCH symbols
        watching = [r for r in results if r.recommendation == "WATCH"]
        watching.sort(key=lambda x: x.avg_score, reverse=True)

        for r in watching[:10]:
            if len(watchlist['primary']) + len(watchlist['secondary']) < max_symbols + 10:
                watchlist['secondary'].append(r.symbol)

        # Symbols to avoid
        avoid = [r for r in results if r.recommendation == "EXCLUDE"]
        for r in avoid:
            watchlist['avoid'].append(r.symbol)

        return watchlist

    def print_analysis(self, results: List[SymbolPerformance], top_n: int = None):
        """Print analysis results."""
        if not results:
            print("\nNo data to analyze. Run the daemon to generate signals.")
            return

        print("\n" + "=" * 90)
        print("WATCHLIST OPTIMIZATION ANALYSIS")
        print("=" * 90)

        # Summary by recommendation
        included = [r for r in results if r.recommendation == "INCLUDE"]
        watching = [r for r in results if r.recommendation == "WATCH"]
        excluded = [r for r in results if r.recommendation == "EXCLUDE"]
        insufficient = [r for r in results if r.recommendation == "INSUFFICIENT_DATA"]

        print(f"\nSymbol Summary:")
        print(f"  INCLUDE (trade actively): {len(included)}")
        print(f"  WATCH (monitor closely):  {len(watching)}")
        print(f"  EXCLUDE (avoid trading):  {len(excluded)}")
        print(f"  Insufficient data:        {len(insufficient)}")

        # Top performers
        if top_n:
            display = results[:top_n]
        else:
            display = results

        print("\n" + "-" * 90)
        print("SYMBOL RANKINGS (by expected edge)")
        print("-" * 90)
        print(f"{'Symbol':<12} {'Class':<10} {'Signals':>8} {'Trades':>7} {'WR%':>6} {'P&L':>10} {'Edge':>8} {'Rec':<10}")
        print("-" * 90)

        for r in display:
            if r.traded_signals > 0 or r.total_signals >= 5:
                pf_str = f"${r.total_pnl:+.0f}" if r.traded_signals > 0 else "N/A"
                edge_str = f"${r.expected_edge:+.0f}" if r.traded_signals > 0 else "N/A"
                wr_str = f"{r.win_rate:.0f}%" if r.traded_signals > 0 else "N/A"

                print(f"{r.symbol:<12} {r.asset_class:<10} {r.total_signals:>8} {r.traded_signals:>7} "
                      f"{wr_str:>6} {pf_str:>10} {edge_str:>8} {r.recommendation:<10}")

        # Asset class summary
        print("\n" + "-" * 90)
        print("ASSET CLASS SUMMARY")
        print("-" * 90)

        class_stats = defaultdict(lambda: {'count': 0, 'wins': 0, 'losses': 0, 'pnl': 0})
        for r in results:
            if r.traded_signals > 0:
                class_stats[r.asset_class]['count'] += r.traded_signals
                class_stats[r.asset_class]['wins'] += r.wins
                class_stats[r.asset_class]['losses'] += r.losses
                class_stats[r.asset_class]['pnl'] += r.total_pnl

        print(f"{'Asset Class':<15} {'Trades':>8} {'WR%':>8} {'P&L':>12}")
        print("-" * 50)

        for ac in sorted(class_stats.keys(), key=lambda x: class_stats[x]['pnl'], reverse=True):
            stats = class_stats[ac]
            wr = stats['wins'] / stats['count'] * 100 if stats['count'] > 0 else 0
            print(f"{ac:<15} {stats['count']:>8} {wr:>7.1f}% ${stats['pnl']:>10,.0f}")

        # Recommendations
        print("\n" + "-" * 90)
        print("RECOMMENDATIONS")
        print("-" * 90)

        if included:
            print("\nPRIMARY WATCHLIST (trade actively):")
            for r in included[:10]:
                print(f"  {r.symbol:<12} - {r.win_rate:.0f}% WR, ${r.expected_edge:+.0f}/trade edge")

        if watching:
            print("\nSECONDARY WATCHLIST (monitor):")
            for r in watching[:5]:
                print(f"  {r.symbol:<12} - Avg score: {r.avg_score:.0f}")

        if excluded:
            print("\nAVOID (poor performance):")
            for r in excluded[:5]:
                reason = f"{r.win_rate:.0f}% WR" if r.traded_signals >= 3 else "Low score"
                print(f"  {r.symbol:<12} - {reason}")

        print("\n" + "=" * 90)

    def export_watchlist(self, watchlist: Dict[str, List[str]], filepath: str):
        """Export watchlist to file."""
        # Export as simple list for daemon
        symbols = watchlist['primary'] + watchlist['secondary']

        with open(filepath, 'w') as f:
            f.write("# Optimized Watchlist\n")
            f.write(f"# Generated: {datetime.now().isoformat()}\n")
            f.write("# Use with: python trader_daemon.py --symbols-file watchlist.txt\n\n")

            f.write("# PRIMARY (high confidence):\n")
            for s in watchlist['primary']:
                f.write(f"{s}\n")

            f.write("\n# SECONDARY (monitor):\n")
            for s in watchlist['secondary']:
                f.write(f"{s}\n")

            f.write("\n# AVOID:\n")
            for s in watchlist['avoid']:
                f.write(f"# {s}\n")

        print(f"\nWatchlist exported to {filepath}")
        print(f"  Primary symbols: {len(watchlist['primary'])}")
        print(f"  Secondary symbols: {len(watchlist['secondary'])}")
        print(f"  Symbols to avoid: {len(watchlist['avoid'])}")


def main():
    parser = argparse.ArgumentParser(
        description='Optimize trading watchlist based on performance'
    )
    parser.add_argument('--days', '-d', type=int, default=60,
                        help='Days of history to analyze (default: 60)')
    parser.add_argument('--top', '-t', type=int,
                        help='Show only top N symbols')
    parser.add_argument('--generate', '-g', action='store_true',
                        help='Generate optimized watchlist')
    parser.add_argument('--export', '-e', type=str, default='watchlist.txt',
                        help='Export watchlist to file (default: watchlist.txt)')

    args = parser.parse_args()

    try:
        optimizer = WatchlistOptimizer()
        results = optimizer.analyze_all(days=args.days)

        optimizer.print_analysis(results, top_n=args.top)

        if args.generate:
            watchlist = optimizer.generate_optimized_watchlist(results)
            optimizer.export_watchlist(watchlist, args.export)

    except FileNotFoundError as e:
        print(f"\nError: {e}")
        print("Run the daemon first to generate signals.")
    except Exception as e:
        print(f"\nError: {e}")
        raise


if __name__ == '__main__':
    main()
