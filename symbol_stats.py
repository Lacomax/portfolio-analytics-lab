#!/usr/bin/env python3
"""
Symbol Stats
============
Get trading statistics for a specific symbol.

Usage:
    python symbol_stats.py AAPL              # Show AAPL stats
    python symbol_stats.py TSLA --signals    # Include signal history
    python symbol_stats.py --all             # Stats for all traded symbols
"""

import argparse
import sys
import sqlite3
from datetime import datetime, timedelta
from typing import Dict, Any, List
from collections import defaultdict

sys.path.insert(0, '.')


def get_symbol_trades(symbol: str = None) -> List[Dict]:
    """Get trades for symbol(s)."""
    try:
        conn = sqlite3.connect('data/paper_trading.db')
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        if symbol:
            cursor.execute("""
                SELECT * FROM trades
                WHERE symbol = ? AND exit_time IS NOT NULL
                ORDER BY exit_time DESC
            """, (symbol.upper(),))
        else:
            cursor.execute("""
                SELECT * FROM trades
                WHERE exit_time IS NOT NULL
                ORDER BY exit_time DESC
            """)

        trades = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return trades
    except (sqlite3.Error, FileNotFoundError, KeyError):
        return []


def get_symbol_signals(symbol: str) -> List[Dict]:
    """Get recent signals for a symbol."""
    try:
        conn = sqlite3.connect('data/signals.db')
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM signals
            WHERE symbol = ?
            ORDER BY timestamp DESC
            LIMIT 20
        """, (symbol.upper(),))

        signals = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return signals
    except (sqlite3.Error, FileNotFoundError, KeyError):
        return []


def calculate_symbol_stats(trades: List[Dict]) -> Dict[str, Any]:
    """Calculate statistics for trades."""
    if not trades:
        return {}

    total = len(trades)
    winners = sum(1 for t in trades if t.get('pnl', 0) > 0)
    losers = total - winners

    total_pnl = sum(t.get('pnl', 0) for t in trades)
    gross_profit = sum(t.get('pnl', 0) for t in trades if t.get('pnl', 0) > 0)
    gross_loss = abs(sum(t.get('pnl', 0) for t in trades if t.get('pnl', 0) < 0))

    winning_trades = [t for t in trades if t.get('pnl', 0) > 0]
    losing_trades = [t for t in trades if t.get('pnl', 0) < 0]

    avg_win = gross_profit / len(winning_trades) if winning_trades else 0
    avg_loss = gross_loss / len(losing_trades) if losing_trades else 0

    # Calculate avg hold time
    hold_times = []
    for t in trades:
        entry = t.get('entry_time')
        exit_t = t.get('exit_time')
        if entry and exit_t:
            try:
                entry_dt = datetime.fromisoformat(entry.replace('Z', ''))
                exit_dt = datetime.fromisoformat(exit_t.replace('Z', ''))
                hold_times.append((exit_dt - entry_dt).total_seconds() / 3600)  # hours
            except (ValueError, TypeError):
                pass

    avg_hold = sum(hold_times) / len(hold_times) if hold_times else 0

    # Long vs short performance
    long_trades = [t for t in trades if t.get('direction', '').lower() == 'long']
    short_trades = [t for t in trades if t.get('direction', '').lower() == 'short']

    long_pnl = sum(t.get('pnl', 0) for t in long_trades)
    short_pnl = sum(t.get('pnl', 0) for t in short_trades)
    long_wr = sum(1 for t in long_trades if t.get('pnl', 0) > 0) / len(long_trades) * 100 if long_trades else 0
    short_wr = sum(1 for t in short_trades if t.get('pnl', 0) > 0) / len(short_trades) * 100 if short_trades else 0

    return {
        'total_trades': total,
        'winners': winners,
        'losers': losers,
        'win_rate': winners / total * 100 if total > 0 else 0,
        'total_pnl': total_pnl,
        'gross_profit': gross_profit,
        'gross_loss': gross_loss,
        'profit_factor': gross_profit / gross_loss if gross_loss > 0 else float('inf'),
        'avg_win': avg_win,
        'avg_loss': avg_loss,
        'expectancy': (avg_win * winners - avg_loss * losers) / total if total > 0 else 0,
        'avg_hold_hours': avg_hold,
        'long_trades': len(long_trades),
        'short_trades': len(short_trades),
        'long_pnl': long_pnl,
        'short_pnl': short_pnl,
        'long_win_rate': long_wr,
        'short_win_rate': short_wr,
        'best_trade': max(trades, key=lambda x: x.get('pnl', 0)).get('pnl', 0) if trades else 0,
        'worst_trade': min(trades, key=lambda x: x.get('pnl', 0)).get('pnl', 0) if trades else 0
    }


def print_symbol_stats(symbol: str, stats: Dict[str, Any], signals: List[Dict] = None) -> None:
    """Print formatted symbol statistics."""
    print("\n" + "=" * 60)
    print(f"SYMBOL STATISTICS - {symbol}")
    print("=" * 60)

    if not stats:
        print("No trades found for this symbol.")
        return

    print(f"\nTRADE SUMMARY:")
    print(f"  Total Trades: {stats['total_trades']}")
    print(f"  Winners: {stats['winners']} | Losers: {stats['losers']}")
    print(f"  Win Rate: {stats['win_rate']:.1f}%")

    print(f"\nP&L:")
    print(f"  Total P&L: ${stats['total_pnl']:,.2f}")
    print(f"  Gross Profit: ${stats['gross_profit']:,.2f}")
    print(f"  Gross Loss: ${stats['gross_loss']:,.2f}")
    print(f"  Profit Factor: {stats['profit_factor']:.2f}")

    print(f"\nTRADE QUALITY:")
    print(f"  Avg Win: ${stats['avg_win']:.2f}")
    print(f"  Avg Loss: ${stats['avg_loss']:.2f}")
    print(f"  Expectancy: ${stats['expectancy']:.2f}")
    print(f"  Best Trade: ${stats['best_trade']:.2f}")
    print(f"  Worst Trade: ${stats['worst_trade']:.2f}")

    print(f"\nDIRECTION:")
    print(f"  Long: {stats['long_trades']} trades, ${stats['long_pnl']:.2f}, {stats['long_win_rate']:.0f}% WR")
    print(f"  Short: {stats['short_trades']} trades, ${stats['short_pnl']:.2f}, {stats['short_win_rate']:.0f}% WR")

    print(f"\nHOLD TIME:")
    print(f"  Average: {stats['avg_hold_hours']:.1f} hours")

    if signals:
        print(f"\nRECENT SIGNALS:")
        for s in signals[:5]:
            score = s.get('score', 0)
            quality = s.get('quality', '')
            time = s.get('timestamp', '')[:16] if s.get('timestamp') else ''
            print(f"  {time}: Score {score:+d} ({quality})")

    print("\n" + "=" * 60)


def print_all_symbols_stats(all_stats: Dict[str, Dict]) -> None:
    """Print stats for all symbols."""
    print("\n" + "=" * 60)
    print("ALL SYMBOLS PERFORMANCE")
    print("=" * 60)

    # Sort by total P&L
    sorted_symbols = sorted(
        all_stats.items(),
        key=lambda x: x[1].get('total_pnl', 0),
        reverse=True
    )

    print(f"\n{'Symbol':<10} {'Trades':<8} {'Win%':<8} {'P&L':<12} {'PF':<8}")
    print("-" * 50)

    for symbol, stats in sorted_symbols:
        pnl = stats.get('total_pnl', 0)
        pnl_str = f"${pnl:,.2f}" if pnl >= 0 else f"-${abs(pnl):,.2f}"
        print(f"{symbol:<10} {stats['total_trades']:<8} "
              f"{stats['win_rate']:.0f}%{'':<4} {pnl_str:<12} "
              f"{stats['profit_factor']:.2f}")

    print("-" * 50)

    # Totals
    total_pnl = sum(s.get('total_pnl', 0) for s in all_stats.values())
    total_trades = sum(s.get('total_trades', 0) for s in all_stats.values())
    print(f"{'TOTAL':<10} {total_trades:<8} {'':<8} ${total_pnl:,.2f}")

    print("\n" + "=" * 60)


def main():
    parser = argparse.ArgumentParser(description="Symbol statistics")
    parser.add_argument("symbol", nargs='?', help="Trading symbol")
    parser.add_argument("--signals", action="store_true", help="Include signal history")
    parser.add_argument("--all", action="store_true", help="Show all traded symbols")
    parser.add_argument("--json", action="store_true", help="Output as JSON")

    args = parser.parse_args()

    if args.all:
        trades = get_symbol_trades()
        if not trades:
            print("No trades found.")
            return

        # Group by symbol
        by_symbol = defaultdict(list)
        for t in trades:
            by_symbol[t.get('symbol', 'Unknown')].append(t)

        all_stats = {}
        for symbol, symbol_trades in by_symbol.items():
            all_stats[symbol] = calculate_symbol_stats(symbol_trades)

        if args.json:
            import json
            print(json.dumps(all_stats, indent=2))
        else:
            print_all_symbols_stats(all_stats)
        return

    if not args.symbol:
        print("Please specify a symbol or use --all")
        return

    symbol = args.symbol.upper()
    trades = get_symbol_trades(symbol)
    stats = calculate_symbol_stats(trades)

    signals = get_symbol_signals(symbol) if args.signals else None

    if args.json:
        import json
        output = {'symbol': symbol, 'stats': stats}
        if signals:
            output['signals'] = signals
        print(json.dumps(output, indent=2, default=str))
    else:
        print_symbol_stats(symbol, stats, signals)


if __name__ == "__main__":
    main()
