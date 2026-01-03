#!/usr/bin/env python3
"""
Profit Tracker
==============
Track daily/weekly/monthly profits and set goals.

Usage:
    python profit_tracker.py                    # Show profit summary
    python profit_tracker.py --goal 500         # Set daily goal
    python profit_tracker.py --weekly           # Show weekly breakdown
    python profit_tracker.py --chart            # Show ASCII chart
"""

import argparse
import sys
import sqlite3
from datetime import datetime, timedelta
from typing import Dict, Any, List
from collections import defaultdict

sys.path.insert(0, '.')


def get_trades_by_date() -> Dict[str, List[Dict]]:
    """Get trades grouped by date."""
    try:
        conn = sqlite3.connect('data/paper_trading.db')
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cursor.execute("""
            SELECT * FROM trades
            WHERE exit_time IS NOT NULL
            ORDER BY exit_time DESC
            LIMIT 500
        """)

        trades = [dict(row) for row in cursor.fetchall()]
        conn.close()

        by_date = defaultdict(list)
        for trade in trades:
            exit_time = trade.get('exit_time', '')
            if exit_time:
                try:
                    dt = datetime.fromisoformat(exit_time.replace('Z', ''))
                    date_str = dt.strftime('%Y-%m-%d')
                    by_date[date_str].append(trade)
                except (ValueError, TypeError):
                    pass

        return dict(by_date)

    except Exception as e:
        print(f"Error: {e}")
        return {}


def calculate_daily_pnl(trades_by_date: Dict[str, List]) -> Dict[str, Dict]:
    """Calculate P&L for each day."""
    daily_stats = {}

    for date_str, trades in trades_by_date.items():
        pnl = sum(t.get('pnl', 0) for t in trades)
        winners = sum(1 for t in trades if t.get('pnl', 0) > 0)
        losers = len(trades) - winners

        daily_stats[date_str] = {
            'pnl': pnl,
            'trades': len(trades),
            'winners': winners,
            'losers': losers,
            'win_rate': winners / len(trades) * 100 if trades else 0
        }

    return daily_stats


def get_period_summary(daily_stats: Dict[str, Dict], days: int = 7) -> Dict[str, Any]:
    """Get summary for a period."""
    end_date = datetime.now()
    start_date = end_date - timedelta(days=days)

    period_pnl = 0
    period_trades = 0
    period_winners = 0
    period_losers = 0
    days_with_trades = 0
    winning_days = 0

    for date_str, stats in daily_stats.items():
        try:
            date = datetime.strptime(date_str, '%Y-%m-%d')
            if start_date <= date <= end_date:
                period_pnl += stats['pnl']
                period_trades += stats['trades']
                period_winners += stats['winners']
                period_losers += stats['losers']
                days_with_trades += 1
                if stats['pnl'] > 0:
                    winning_days += 1
        except (ValueError, KeyError):
            pass

    return {
        'period_days': days,
        'total_pnl': period_pnl,
        'total_trades': period_trades,
        'total_winners': period_winners,
        'total_losers': period_losers,
        'days_traded': days_with_trades,
        'winning_days': winning_days,
        'avg_daily_pnl': period_pnl / days_with_trades if days_with_trades > 0 else 0,
        'win_rate': period_winners / period_trades * 100 if period_trades > 0 else 0
    }


def print_summary(daily_stats: Dict[str, Dict], goal: float = 0) -> None:
    """Print profit summary."""
    print("\n" + "=" * 60)
    print("PROFIT TRACKER")
    print("=" * 60)

    # Today
    today = datetime.now().strftime('%Y-%m-%d')
    today_stats = daily_stats.get(today, {'pnl': 0, 'trades': 0})

    print(f"\nTODAY ({today}):")
    print(f"  P&L: ${today_stats['pnl']:,.2f}")
    print(f"  Trades: {today_stats['trades']}")

    if goal > 0:
        progress = (today_stats['pnl'] / goal * 100)
        remaining = goal - today_stats['pnl']
        print(f"  Goal: ${goal:,.2f}")
        print(f"  Progress: {progress:.1f}%")
        if remaining > 0:
            print(f"  Remaining: ${remaining:,.2f}")
        else:
            print(f"  EXCEEDED GOAL!")

    # This week
    week_summary = get_period_summary(daily_stats, days=7)
    print(f"\nTHIS WEEK (7 days):")
    print(f"  P&L: ${week_summary['total_pnl']:,.2f}")
    print(f"  Trades: {week_summary['total_trades']}")
    print(f"  Win Rate: {week_summary['win_rate']:.1f}%")
    print(f"  Days Traded: {week_summary['days_traded']}")
    print(f"  Winning Days: {week_summary['winning_days']}")
    print(f"  Avg Daily: ${week_summary['avg_daily_pnl']:,.2f}")

    # This month
    month_summary = get_period_summary(daily_stats, days=30)
    print(f"\nTHIS MONTH (30 days):")
    print(f"  P&L: ${month_summary['total_pnl']:,.2f}")
    print(f"  Trades: {month_summary['total_trades']}")
    print(f"  Win Rate: {month_summary['win_rate']:.1f}%")
    print(f"  Avg Daily: ${month_summary['avg_daily_pnl']:,.2f}")

    print("\n" + "=" * 60)


def print_weekly_breakdown(daily_stats: Dict[str, Dict]) -> None:
    """Print weekly breakdown."""
    print("\n" + "=" * 60)
    print("WEEKLY BREAKDOWN")
    print("=" * 60)

    # Sort by date
    sorted_dates = sorted(daily_stats.keys(), reverse=True)[:21]  # Last 3 weeks

    current_week = None
    week_pnl = 0
    week_trades = 0

    for date_str in sorted_dates:
        dt = datetime.strptime(date_str, '%Y-%m-%d')
        week_num = dt.isocalendar()[1]

        if current_week is not None and week_num != current_week:
            print(f"  Week Total: ${week_pnl:,.2f} ({week_trades} trades)")
            print()
            week_pnl = 0
            week_trades = 0

        if week_num != current_week:
            print(f"WEEK {week_num}:")
            current_week = week_num

        stats = daily_stats[date_str]
        pnl_str = f"${stats['pnl']:+,.2f}"
        print(f"  {date_str}: {pnl_str} ({stats['trades']} trades)")

        week_pnl += stats['pnl']
        week_trades += stats['trades']

    if week_trades > 0:
        print(f"  Week Total: ${week_pnl:,.2f} ({week_trades} trades)")

    print("\n" + "=" * 60)


def print_chart(daily_stats: Dict[str, Dict], days: int = 14) -> None:
    """Print ASCII P&L chart."""
    print("\n" + "=" * 60)
    print(f"P&L CHART (Last {days} days)")
    print("=" * 60)

    # Get recent days
    end_date = datetime.now()
    chart_data = []

    for i in range(days):
        date = end_date - timedelta(days=i)
        date_str = date.strftime('%Y-%m-%d')
        pnl = daily_stats.get(date_str, {}).get('pnl', 0)
        chart_data.append((date_str, pnl))

    chart_data.reverse()

    # Find max for scaling
    max_abs = max(abs(pnl) for _, pnl in chart_data) or 100
    width = 40

    print()
    for date_str, pnl in chart_data:
        short_date = date_str[5:]  # MM-DD
        bar_len = int(abs(pnl) / max_abs * width)

        if pnl >= 0:
            bar = " " * width + "|" + "=" * bar_len
            pnl_str = f"+${pnl:.0f}"
        else:
            bar = " " * (width - bar_len) + "=" * bar_len + "|"
            pnl_str = f"-${abs(pnl):.0f}"

        print(f"{short_date} {bar} {pnl_str}")

    print()
    print("=" * 60)


def main():
    parser = argparse.ArgumentParser(description="Profit tracker")
    parser.add_argument("--goal", type=float, default=0, help="Daily profit goal")
    parser.add_argument("--weekly", action="store_true", help="Show weekly breakdown")
    parser.add_argument("--chart", action="store_true", help="Show ASCII chart")
    parser.add_argument("--days", type=int, default=14, help="Days for chart")
    parser.add_argument("--json", action="store_true", help="Output as JSON")

    args = parser.parse_args()

    trades_by_date = get_trades_by_date()

    if not trades_by_date:
        print("No trades found.")
        print("Run paper_trader.py to generate some trades first.")
        return

    daily_stats = calculate_daily_pnl(trades_by_date)

    if args.json:
        import json
        output = {
            'daily': daily_stats,
            'week': get_period_summary(daily_stats, 7),
            'month': get_period_summary(daily_stats, 30)
        }
        print(json.dumps(output, indent=2, default=str))
        return

    print_summary(daily_stats, args.goal)

    if args.weekly:
        print_weekly_breakdown(daily_stats)

    if args.chart:
        print_chart(daily_stats, args.days)


if __name__ == "__main__":
    main()
