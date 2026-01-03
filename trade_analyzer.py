#!/usr/bin/env python3
"""
Trade Analyzer
==============
Analyze individual trades or patterns in trading history.

Usage:
    python trade_analyzer.py                    # Show recent trade analysis
    python trade_analyzer.py --symbol AAPL      # Analyze specific symbol
    python trade_analyzer.py --winners          # Show winning patterns
    python trade_analyzer.py --losers           # Show losing patterns
    python trade_analyzer.py --mistakes         # Identify common mistakes
"""

import argparse
import sys
import sqlite3
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
from collections import defaultdict

sys.path.insert(0, '.')


def get_trades_from_db() -> List[Dict[str, Any]]:
    """Get trades from paper trading database."""
    try:
        conn = sqlite3.connect('data/paper_trading.db')
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM trades
            ORDER BY exit_time DESC
            LIMIT 100
        """)

        trades = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return trades
    except Exception as e:
        return []


def analyze_trade(trade: Dict[str, Any]) -> Dict[str, Any]:
    """Analyze a single trade."""
    analysis = {
        'symbol': trade.get('symbol', 'Unknown'),
        'direction': trade.get('direction', 'Unknown'),
        'entry_price': trade.get('entry_price', 0),
        'exit_price': trade.get('exit_price', 0),
        'pnl': trade.get('pnl', 0),
        'is_winner': trade.get('pnl', 0) > 0
    }

    entry = analysis['entry_price']
    exit_p = analysis['exit_price']

    if entry > 0:
        if analysis['direction'].lower() == 'long':
            analysis['return_pct'] = (exit_p - entry) / entry * 100
        else:
            analysis['return_pct'] = (entry - exit_p) / entry * 100
    else:
        analysis['return_pct'] = 0

    # Calculate R-multiple if we have stop info
    stop_loss = trade.get('stop_loss', 0)
    if stop_loss > 0 and entry > 0:
        if analysis['direction'].lower() == 'long':
            risk = entry - stop_loss
            reward = exit_p - entry
        else:
            risk = stop_loss - entry
            reward = entry - exit_p

        if risk > 0:
            analysis['r_multiple'] = reward / risk
        else:
            analysis['r_multiple'] = 0
    else:
        analysis['r_multiple'] = None

    # Identify issues
    issues = []
    if analysis['r_multiple'] is not None and analysis['r_multiple'] < -1:
        issues.append("Let loss run beyond stop")
    if analysis['return_pct'] < -10:
        issues.append("Large loss - position too big?")
    if analysis['is_winner'] and analysis['return_pct'] < 2:
        issues.append("Cut winner too early")

    analysis['issues'] = issues

    return analysis


def find_patterns(trades: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Find patterns in trading history."""
    if not trades:
        return {'error': 'No trades to analyze'}

    patterns = {
        'total_trades': len(trades),
        'winners': 0,
        'losers': 0,
        'by_symbol': defaultdict(lambda: {'trades': 0, 'wins': 0, 'pnl': 0}),
        'by_direction': defaultdict(lambda: {'trades': 0, 'wins': 0, 'pnl': 0}),
        'by_hour': defaultdict(lambda: {'trades': 0, 'wins': 0, 'pnl': 0}),
        'by_day': defaultdict(lambda: {'trades': 0, 'wins': 0, 'pnl': 0}),
        'streaks': {'current': 0, 'best_win': 0, 'worst_loss': 0},
        'common_mistakes': []
    }

    current_streak = 0
    best_win_streak = 0
    worst_loss_streak = 0

    for trade in trades:
        analysis = analyze_trade(trade)
        pnl = analysis.get('pnl', 0)
        is_winner = analysis['is_winner']
        symbol = analysis['symbol']
        direction = analysis['direction']

        if is_winner:
            patterns['winners'] += 1
            current_streak = max(1, current_streak + 1)
            best_win_streak = max(best_win_streak, current_streak)
        else:
            patterns['losers'] += 1
            current_streak = min(-1, current_streak - 1)
            worst_loss_streak = min(worst_loss_streak, current_streak)

        # By symbol
        patterns['by_symbol'][symbol]['trades'] += 1
        if is_winner:
            patterns['by_symbol'][symbol]['wins'] += 1
        patterns['by_symbol'][symbol]['pnl'] += pnl

        # By direction
        patterns['by_direction'][direction]['trades'] += 1
        if is_winner:
            patterns['by_direction'][direction]['wins'] += 1
        patterns['by_direction'][direction]['pnl'] += pnl

        # By entry time
        entry_time = trade.get('entry_time', '')
        if entry_time:
            try:
                dt = datetime.fromisoformat(entry_time.replace('Z', ''))
                hour = dt.hour
                day = dt.strftime('%A')

                patterns['by_hour'][hour]['trades'] += 1
                if is_winner:
                    patterns['by_hour'][hour]['wins'] += 1
                patterns['by_hour'][hour]['pnl'] += pnl

                patterns['by_day'][day]['trades'] += 1
                if is_winner:
                    patterns['by_day'][day]['wins'] += 1
                patterns['by_day'][day]['pnl'] += pnl
            except (ValueError, KeyError, TypeError):
                pass

        # Track issues
        for issue in analysis.get('issues', []):
            patterns['common_mistakes'].append(issue)

    patterns['streaks']['current'] = current_streak
    patterns['streaks']['best_win'] = best_win_streak
    patterns['streaks']['worst_loss'] = abs(worst_loss_streak)

    # Convert defaultdicts to regular dicts
    patterns['by_symbol'] = dict(patterns['by_symbol'])
    patterns['by_direction'] = dict(patterns['by_direction'])
    patterns['by_hour'] = dict(patterns['by_hour'])
    patterns['by_day'] = dict(patterns['by_day'])

    # Count mistakes
    mistake_counts = defaultdict(int)
    for m in patterns['common_mistakes']:
        mistake_counts[m] += 1
    patterns['common_mistakes'] = dict(mistake_counts)

    return patterns


def print_analysis(patterns: Dict[str, Any]) -> None:
    """Print formatted analysis."""
    print("\n" + "=" * 60)
    print("TRADE PATTERN ANALYSIS")
    print("=" * 60)

    if 'error' in patterns:
        print(f"Error: {patterns['error']}")
        return

    total = patterns['total_trades']
    winners = patterns['winners']
    win_rate = winners / total * 100 if total > 0 else 0

    print(f"\nOVERALL: {winners}/{total} winners ({win_rate:.1f}%)")

    print("\nBY SYMBOL:")
    for symbol, stats in sorted(patterns['by_symbol'].items(),
                                  key=lambda x: x[1]['pnl'], reverse=True)[:10]:
        wr = stats['wins'] / stats['trades'] * 100 if stats['trades'] > 0 else 0
        print(f"  {symbol}: {stats['trades']} trades, {wr:.0f}% win rate, ${stats['pnl']:.2f}")

    print("\nBY DIRECTION:")
    for direction, stats in patterns['by_direction'].items():
        wr = stats['wins'] / stats['trades'] * 100 if stats['trades'] > 0 else 0
        print(f"  {direction}: {stats['trades']} trades, {wr:.0f}% win rate, ${stats['pnl']:.2f}")

    if patterns['by_hour']:
        print("\nBEST HOURS:")
        sorted_hours = sorted(patterns['by_hour'].items(),
                              key=lambda x: x[1]['pnl'], reverse=True)[:3]
        for hour, stats in sorted_hours:
            wr = stats['wins'] / stats['trades'] * 100 if stats['trades'] > 0 else 0
            print(f"  {hour}:00 - {wr:.0f}% win rate, ${stats['pnl']:.2f}")

    if patterns['by_day']:
        print("\nBEST DAYS:")
        sorted_days = sorted(patterns['by_day'].items(),
                             key=lambda x: x[1]['pnl'], reverse=True)[:3]
        for day, stats in sorted_days:
            wr = stats['wins'] / stats['trades'] * 100 if stats['trades'] > 0 else 0
            print(f"  {day}: {wr:.0f}% win rate, ${stats['pnl']:.2f}")

    print(f"\nSTREAKS:")
    print(f"  Current: {patterns['streaks']['current']}")
    print(f"  Best Win: {patterns['streaks']['best_win']}")
    print(f"  Worst Loss: {patterns['streaks']['worst_loss']}")

    if patterns['common_mistakes']:
        print("\nCOMMON MISTAKES:")
        for mistake, count in sorted(patterns['common_mistakes'].items(),
                                     key=lambda x: x[1], reverse=True)[:5]:
            print(f"  {mistake}: {count}x")

    print("\n" + "=" * 60)


def main():
    parser = argparse.ArgumentParser(description="Trade pattern analyzer")
    parser.add_argument("--symbol", help="Filter by symbol")
    parser.add_argument("--winners", action="store_true", help="Show winning trades")
    parser.add_argument("--losers", action="store_true", help="Show losing trades")
    parser.add_argument("--mistakes", action="store_true", help="Focus on mistakes")
    parser.add_argument("--json", action="store_true", help="Output as JSON")

    args = parser.parse_args()

    trades = get_trades_from_db()

    if not trades:
        print("No trades found in database.")
        print("Run paper_trader.py to generate some trades first.")
        return

    # Filter if needed
    if args.symbol:
        trades = [t for t in trades if t.get('symbol', '').upper() == args.symbol.upper()]

    if args.winners:
        trades = [t for t in trades if t.get('pnl', 0) > 0]

    if args.losers:
        trades = [t for t in trades if t.get('pnl', 0) <= 0]

    patterns = find_patterns(trades)

    if args.json:
        import json
        print(json.dumps(patterns, indent=2, default=str))
    else:
        print_analysis(patterns)


if __name__ == "__main__":
    main()
