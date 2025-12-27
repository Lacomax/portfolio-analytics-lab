#!/usr/bin/env python3
"""
Best Trading Hours Analyzer
===========================
Analyzes your trading history to find the most profitable hours
and days of the week. Trade when your edge is strongest!

Shows:
- Win rate by hour of day
- P&L by hour
- Best and worst trading hours
- Day of week analysis
- Market session analysis (open, midday, close)

Usage:
    python best_hours.py                   # Analyze all trades
    python best_hours.py --signals         # Analyze signals (not just trades)
    python best_hours.py --days 30         # Last 30 days only
    python best_hours.py --symbol AAPL     # Specific symbol
"""

import argparse
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Any, Optional
from collections import defaultdict


class BestHoursAnalyzer:
    """Analyzes trading performance by time of day."""

    def __init__(self):
        self.project_dir = Path(__file__).parent
        self.paper_db = self.project_dir / "data" / "paper_trading.db"
        self.signals_db = self.project_dir / "data" / "signals.db"

    def get_trades(
        self,
        days: Optional[int] = None,
        symbol: Optional[str] = None
    ) -> List[Dict]:
        """Get trade history."""
        if not self.paper_db.exists():
            return []

        try:
            with sqlite3.connect(self.paper_db) as conn:
                conn.row_factory = sqlite3.Row

                query = """
                    SELECT * FROM positions
                    WHERE status != 'open'
                      AND entry_time IS NOT NULL
                """
                params = []

                if days:
                    cutoff = (datetime.now() - timedelta(days=days)).isoformat()
                    query += " AND entry_time > ?"
                    params.append(cutoff)

                if symbol:
                    query += " AND symbol = ?"
                    params.append(symbol.upper())

                query += " ORDER BY entry_time DESC"

                rows = conn.execute(query, params).fetchall()
                return [dict(row) for row in rows]
        except Exception:
            return []

    def get_signals(
        self,
        days: Optional[int] = None,
        symbol: Optional[str] = None
    ) -> List[Dict]:
        """Get signal history."""
        if not self.signals_db.exists():
            return []

        try:
            with sqlite3.connect(self.signals_db) as conn:
                conn.row_factory = sqlite3.Row

                query = "SELECT * FROM signals WHERE 1=1"
                params = []

                if days:
                    cutoff = (datetime.now() - timedelta(days=days)).isoformat()
                    query += " AND timestamp > ?"
                    params.append(cutoff)

                if symbol:
                    query += " AND symbol = ?"
                    params.append(symbol.upper())

                query += " ORDER BY timestamp DESC"

                rows = conn.execute(query, params).fetchall()
                return [dict(row) for row in rows]
        except Exception:
            return []

    def analyze_trades_by_hour(self, trades: List[Dict]) -> Dict[int, Dict]:
        """Analyze trades by hour of day."""
        hours = defaultdict(lambda: {
            'count': 0, 'wins': 0, 'losses': 0, 'pnl': 0.0,
            'avg_pnl': 0.0, 'win_rate': 0.0
        })

        for trade in trades:
            try:
                entry_time = trade.get('entry_time', '')
                if not entry_time:
                    continue

                # Parse hour
                if 'T' in entry_time:
                    hour = int(entry_time.split('T')[1][:2])
                else:
                    hour = int(entry_time.split(' ')[1][:2])

                pnl = trade.get('pnl', 0) or 0

                hours[hour]['count'] += 1
                hours[hour]['pnl'] += pnl

                if pnl > 0:
                    hours[hour]['wins'] += 1
                elif pnl < 0:
                    hours[hour]['losses'] += 1

            except Exception:
                continue

        # Calculate averages
        for h in hours:
            count = hours[h]['count']
            if count > 0:
                hours[h]['avg_pnl'] = hours[h]['pnl'] / count
                hours[h]['win_rate'] = (hours[h]['wins'] / count) * 100

        return dict(hours)

    def analyze_trades_by_day(self, trades: List[Dict]) -> Dict[str, Dict]:
        """Analyze trades by day of week."""
        day_names = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
        days = defaultdict(lambda: {
            'count': 0, 'wins': 0, 'losses': 0, 'pnl': 0.0,
            'avg_pnl': 0.0, 'win_rate': 0.0
        })

        for trade in trades:
            try:
                entry_time = trade.get('entry_time', '')
                if not entry_time:
                    continue

                # Parse date
                date_str = entry_time.split('T')[0] if 'T' in entry_time else entry_time.split(' ')[0]
                dt = datetime.strptime(date_str, '%Y-%m-%d')
                day_name = day_names[dt.weekday()]

                pnl = trade.get('pnl', 0) or 0

                days[day_name]['count'] += 1
                days[day_name]['pnl'] += pnl

                if pnl > 0:
                    days[day_name]['wins'] += 1
                elif pnl < 0:
                    days[day_name]['losses'] += 1

            except Exception:
                continue

        # Calculate averages
        for d in days:
            count = days[d]['count']
            if count > 0:
                days[d]['avg_pnl'] = days[d]['pnl'] / count
                days[d]['win_rate'] = (days[d]['wins'] / count) * 100

        return dict(days)

    def analyze_by_session(self, trades: List[Dict]) -> Dict[str, Dict]:
        """Analyze trades by market session."""
        sessions = {
            'market_open': {'hours': range(9, 11), 'name': 'Market Open (9-11 AM)'},
            'midday': {'hours': range(11, 14), 'name': 'Midday (11 AM - 2 PM)'},
            'power_hour': {'hours': range(14, 16), 'name': 'Power Hour (2-4 PM)'}
        }

        results = {}
        for session, config in sessions.items():
            results[session] = {
                'name': config['name'],
                'count': 0, 'wins': 0, 'losses': 0, 'pnl': 0.0,
                'avg_pnl': 0.0, 'win_rate': 0.0
            }

        for trade in trades:
            try:
                entry_time = trade.get('entry_time', '')
                if not entry_time:
                    continue

                # Parse hour
                if 'T' in entry_time:
                    hour = int(entry_time.split('T')[1][:2])
                else:
                    hour = int(entry_time.split(' ')[1][:2])

                pnl = trade.get('pnl', 0) or 0

                for session, config in sessions.items():
                    if hour in config['hours']:
                        results[session]['count'] += 1
                        results[session]['pnl'] += pnl
                        if pnl > 0:
                            results[session]['wins'] += 1
                        elif pnl < 0:
                            results[session]['losses'] += 1
                        break

            except Exception:
                continue

        # Calculate averages
        for s in results:
            count = results[s]['count']
            if count > 0:
                results[s]['avg_pnl'] = results[s]['pnl'] / count
                results[s]['win_rate'] = (results[s]['wins'] / count) * 100

        return results

    def analyze_signals_by_hour(self, signals: List[Dict]) -> Dict[int, Dict]:
        """Analyze signal strength by hour."""
        hours = defaultdict(lambda: {
            'count': 0, 'strong_long': 0, 'strong_short': 0,
            'avg_score': 0.0, 'scores': []
        })

        for signal in signals:
            try:
                timestamp = signal.get('timestamp', '')
                if not timestamp:
                    continue

                # Parse hour
                if 'T' in timestamp:
                    hour = int(timestamp.split('T')[1][:2])
                else:
                    continue

                score = signal.get('score', 0) or 0

                hours[hour]['count'] += 1
                hours[hour]['scores'].append(abs(score))

                if score >= 40:
                    hours[hour]['strong_long'] += 1
                elif score <= -40:
                    hours[hour]['strong_short'] += 1

            except Exception:
                continue

        # Calculate averages
        for h in hours:
            scores = hours[h]['scores']
            if scores:
                hours[h]['avg_score'] = sum(scores) / len(scores)
            del hours[h]['scores']  # Remove raw scores

        return dict(hours)

    def print_analysis(
        self,
        trades: List[Dict],
        signals: List[Dict],
        analyze_signals: bool = False
    ):
        """Print comprehensive time analysis."""
        print("\n" + "=" * 70)
        print("  BEST TRADING HOURS ANALYSIS")
        print(f"  Based on {len(trades)} trades")
        print("=" * 70)

        if not trades and not signals:
            print("\n  No data to analyze. Start trading first!")
            print("  Use: python paper_trader.py --auto")
            return

        # Analyze by hour
        if trades:
            hour_stats = self.analyze_trades_by_hour(trades)

            if hour_stats:
                print("\n  PERFORMANCE BY HOUR")
                print("-" * 70)
                print(f"  {'Hour':<8} {'Trades':>8} {'Win Rate':>10} {'P&L':>12} {'Avg P&L':>10}")
                print("-" * 70)

                # Sort by hour
                for hour in sorted(hour_stats.keys()):
                    stats = hour_stats[hour]
                    if stats['count'] < 2:  # Skip hours with too few trades
                        continue

                    win_indicator = "🔥" if stats['win_rate'] >= 60 else \
                                   "❄️" if stats['win_rate'] <= 40 else ""

                    print(f"  {hour:02d}:00   {stats['count']:>8} "
                          f"{stats['win_rate']:>9.1f}% ${stats['pnl']:>10.2f} "
                          f"${stats['avg_pnl']:>9.2f} {win_indicator}")

                # Best and worst hours
                if len(hour_stats) >= 3:
                    best_hour = max(hour_stats.items(),
                                    key=lambda x: x[1]['win_rate'] if x[1]['count'] >= 3 else 0)
                    worst_hour = min(hour_stats.items(),
                                     key=lambda x: x[1]['win_rate'] if x[1]['count'] >= 3 else 100)

                    print("\n  🏆 Best Hour:", f"{best_hour[0]:02d}:00",
                          f"({best_hour[1]['win_rate']:.1f}% win rate)")
                    print("  ⚠️ Worst Hour:", f"{worst_hour[0]:02d}:00",
                          f"({worst_hour[1]['win_rate']:.1f}% win rate)")

            # Analyze by session
            session_stats = self.analyze_by_session(trades)

            if session_stats:
                print("\n" + "-" * 70)
                print("  PERFORMANCE BY SESSION")
                print("-" * 70)

                for session, stats in session_stats.items():
                    if stats['count'] == 0:
                        continue

                    win_indicator = "🔥" if stats['win_rate'] >= 60 else \
                                   "❄️" if stats['win_rate'] <= 40 else ""

                    print(f"  {stats['name']:<25} "
                          f"{stats['count']:>5} trades  "
                          f"{stats['win_rate']:>5.1f}% win  "
                          f"${stats['pnl']:>8.2f} {win_indicator}")

            # Analyze by day
            day_stats = self.analyze_trades_by_day(trades)

            if day_stats:
                print("\n" + "-" * 70)
                print("  PERFORMANCE BY DAY OF WEEK")
                print("-" * 70)

                # Order by weekday
                day_order = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']

                for day in day_order:
                    if day not in day_stats:
                        continue

                    stats = day_stats[day]
                    if stats['count'] == 0:
                        continue

                    win_indicator = "🔥" if stats['win_rate'] >= 60 else \
                                   "❄️" if stats['win_rate'] <= 40 else ""

                    print(f"  {day:<12} "
                          f"{stats['count']:>5} trades  "
                          f"{stats['win_rate']:>5.1f}% win  "
                          f"${stats['pnl']:>8.2f} {win_indicator}")

                # Best and worst days
                active_days = {k: v for k, v in day_stats.items() if v['count'] >= 3}
                if active_days:
                    best_day = max(active_days.items(),
                                   key=lambda x: x[1]['win_rate'])
                    worst_day = min(active_days.items(),
                                    key=lambda x: x[1]['win_rate'])

                    print(f"\n  🏆 Best Day: {best_day[0]} ({best_day[1]['win_rate']:.1f}% win rate)")
                    print(f"  ⚠️ Worst Day: {worst_day[0]} ({worst_day[1]['win_rate']:.1f}% win rate)")

        # Analyze signals if requested
        if analyze_signals and signals:
            signal_hours = self.analyze_signals_by_hour(signals)

            if signal_hours:
                print("\n" + "-" * 70)
                print("  SIGNAL STRENGTH BY HOUR")
                print("-" * 70)

                for hour in sorted(signal_hours.keys()):
                    stats = signal_hours[hour]
                    if stats['count'] < 5:
                        continue

                    actionable = stats['strong_long'] + stats['strong_short']
                    actionable_pct = (actionable / stats['count']) * 100 if stats['count'] > 0 else 0

                    print(f"  {hour:02d}:00   {stats['count']:>5} signals  "
                          f"Avg score: {stats['avg_score']:>5.1f}  "
                          f"Actionable: {actionable_pct:>5.1f}%")

        # Recommendations
        print("\n" + "=" * 70)
        print("  RECOMMENDATIONS")
        print("=" * 70)

        recommendations = []

        if trades:
            hour_stats = self.analyze_trades_by_hour(trades)
            best_hours = [h for h, s in hour_stats.items()
                          if s['count'] >= 3 and s['win_rate'] >= 55]
            worst_hours = [h for h, s in hour_stats.items()
                           if s['count'] >= 3 and s['win_rate'] <= 45]

            if best_hours:
                hours_str = ", ".join(f"{h:02d}:00" for h in sorted(best_hours))
                recommendations.append(f"• Focus trading on: {hours_str}")

            if worst_hours:
                hours_str = ", ".join(f"{h:02d}:00" for h in sorted(worst_hours))
                recommendations.append(f"• Avoid or reduce trading at: {hours_str}")

            day_stats = self.analyze_trades_by_day(trades)
            best_days = [d for d, s in day_stats.items()
                         if s['count'] >= 3 and s['win_rate'] >= 55]
            if best_days:
                recommendations.append(f"• Best days: {', '.join(best_days)}")

        if not recommendations:
            recommendations.append("• Need more trades to generate recommendations")
            recommendations.append("• Start with: python paper_trader.py --auto")

        for rec in recommendations:
            print(f"  {rec}")

        print("=" * 70)


def main():
    parser = argparse.ArgumentParser(
        description='Analyze best trading hours and days'
    )
    parser.add_argument('--signals', '-s', action='store_true',
                        help='Include signal analysis')
    parser.add_argument('--days', '-d', type=int, default=None,
                        help='Analyze last N days only')
    parser.add_argument('--symbol', type=str, default=None,
                        help='Analyze specific symbol only')
    parser.add_argument('--json', '-j', action='store_true',
                        help='Output as JSON')

    args = parser.parse_args()

    analyzer = BestHoursAnalyzer()

    trades = analyzer.get_trades(days=args.days, symbol=args.symbol)
    signals = analyzer.get_signals(days=args.days, symbol=args.symbol) if args.signals else []

    if args.json:
        import json
        result = {
            'by_hour': analyzer.analyze_trades_by_hour(trades),
            'by_day': analyzer.analyze_trades_by_day(trades),
            'by_session': analyzer.analyze_by_session(trades),
        }
        if signals:
            result['signals_by_hour'] = analyzer.analyze_signals_by_hour(signals)
        print(json.dumps(result, indent=2, default=str))
        return

    analyzer.print_analysis(trades, signals, analyze_signals=args.signals)


if __name__ == '__main__':
    main()
