#!/usr/bin/env python3
"""
Streak Tracker
==============
Track your winning and losing streaks. Streaks matter for psychology
and can indicate when to size up or down.

Shows:
- Current win/loss streak
- Best and worst streaks ever
- Streak patterns
- Recommendations based on streaks

Usage:
    python streak_tracker.py              # Show current streak
    python streak_tracker.py --history    # Show streak history
    python streak_tracker.py --pattern    # Analyze streak patterns
"""

import argparse
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Any, Optional
from collections import defaultdict


class StreakTracker:
    """Tracks trading streaks."""

    def __init__(self):
        self.paper_db = Path(__file__).parent / "data" / "paper_trading.db"

    def get_trades(self) -> List[Dict]:
        """Get all closed trades in order."""
        if not self.paper_db.exists():
            return []

        try:
            with sqlite3.connect(self.paper_db) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM positions
                    WHERE status != 'open'
                      AND exit_time IS NOT NULL
                    ORDER BY exit_time ASC
                """).fetchall()
                return [dict(row) for row in rows]
        except Exception:
            return []

    def calculate_streaks(self, trades: List[Dict]) -> Dict[str, Any]:
        """Calculate all streak statistics."""
        if not trades:
            return {
                'current_streak': 0,
                'current_type': 'none',
                'best_win_streak': 0,
                'worst_loss_streak': 0,
                'streaks': []
            }

        # Build list of win/loss for each trade
        results = []
        for trade in trades:
            pnl = trade.get('pnl', 0) or 0
            results.append({
                'won': pnl > 0,
                'pnl': pnl,
                'symbol': trade.get('symbol', 'UNK'),
                'time': trade.get('exit_time', '')
            })

        # Calculate streaks
        streaks = []
        current_streak = 0
        current_type = None
        streak_pnl = 0

        for r in results:
            if current_type is None:
                current_type = 'win' if r['won'] else 'loss'
                current_streak = 1
                streak_pnl = r['pnl']
            elif (r['won'] and current_type == 'win') or (not r['won'] and current_type == 'loss'):
                current_streak += 1
                streak_pnl += r['pnl']
            else:
                # Streak ended, save it
                streaks.append({
                    'type': current_type,
                    'length': current_streak,
                    'pnl': streak_pnl,
                    'ended': r['time']
                })
                # Start new streak
                current_type = 'win' if r['won'] else 'loss'
                current_streak = 1
                streak_pnl = r['pnl']

        # Current ongoing streak
        last_trade = results[-1] if results else None

        # Best and worst streaks
        win_streaks = [s for s in streaks if s['type'] == 'win']
        loss_streaks = [s for s in streaks if s['type'] == 'loss']

        best_win = max((s['length'] for s in win_streaks), default=0)
        if current_type == 'win':
            best_win = max(best_win, current_streak)

        worst_loss = max((s['length'] for s in loss_streaks), default=0)
        if current_type == 'loss':
            worst_loss = max(worst_loss, current_streak)

        return {
            'current_streak': current_streak,
            'current_type': current_type or 'none',
            'current_pnl': streak_pnl,
            'best_win_streak': best_win,
            'worst_loss_streak': worst_loss,
            'total_trades': len(trades),
            'streaks': streaks,
            'last_trade': last_trade
        }

    def analyze_patterns(self, stats: Dict) -> List[str]:
        """Analyze streak patterns for insights."""
        patterns = []
        streaks = stats.get('streaks', [])

        if not streaks:
            return ["Not enough data for pattern analysis"]

        # Average streak length
        win_streaks = [s['length'] for s in streaks if s['type'] == 'win']
        loss_streaks = [s['length'] for s in streaks if s['type'] == 'loss']

        if win_streaks:
            avg_win_streak = sum(win_streaks) / len(win_streaks)
            patterns.append(f"Average winning streak: {avg_win_streak:.1f} trades")

        if loss_streaks:
            avg_loss_streak = sum(loss_streaks) / len(loss_streaks)
            patterns.append(f"Average losing streak: {avg_loss_streak:.1f} trades")

        # Streak frequency
        total_streaks = len(streaks)
        if total_streaks > 0:
            win_pct = (len(win_streaks) / total_streaks) * 100
            patterns.append(f"Win streak frequency: {win_pct:.0f}%")

        # Recovery pattern
        if len(streaks) >= 3:
            # How quickly do you recover from losses?
            recovery_times = []
            for i in range(len(streaks) - 1):
                if streaks[i]['type'] == 'loss' and streaks[i + 1]['type'] == 'win':
                    recovery_times.append(streaks[i + 1]['length'])

            if recovery_times:
                avg_recovery = sum(recovery_times) / len(recovery_times)
                patterns.append(f"Average recovery after loss streak: {avg_recovery:.1f} wins")

        # Streak P&L analysis
        win_streak_pnls = [s['pnl'] for s in streaks if s['type'] == 'win']
        loss_streak_pnls = [s['pnl'] for s in streaks if s['type'] == 'loss']

        if win_streak_pnls:
            avg_win_pnl = sum(win_streak_pnls) / len(win_streak_pnls)
            patterns.append(f"Average P&L per winning streak: ${avg_win_pnl:.2f}")

        if loss_streak_pnls:
            avg_loss_pnl = sum(loss_streak_pnls) / len(loss_streak_pnls)
            patterns.append(f"Average P&L per losing streak: ${avg_loss_pnl:.2f}")

        return patterns

    def get_recommendations(self, stats: Dict) -> List[str]:
        """Generate recommendations based on streak analysis."""
        recs = []

        current = stats['current_streak']
        ctype = stats['current_type']
        best_win = stats['best_win_streak']
        worst_loss = stats['worst_loss_streak']

        # Current streak recommendations
        if ctype == 'win':
            if current >= 3:
                recs.append("🔥 Hot streak! Consider sizing up slightly")
            if current >= best_win - 1:
                recs.append("⚠️ Near your best streak - don't get overconfident")
            if current >= 5:
                recs.append("💡 Lock in some profits - take partial position sizes")

        elif ctype == 'loss':
            if current >= 2:
                recs.append("⚠️ Losing streak - reduce position sizes by 50%")
            if current >= 3:
                recs.append("🛑 Consider pausing trading to review strategy")
            if current >= worst_loss - 1:
                recs.append("❄️ Near your worst streak - take a break")

        # General recommendations
        if worst_loss >= 4:
            recs.append("📊 Long losing streaks detected - review your entry criteria")

        if best_win >= 5 and worst_loss >= 4:
            recs.append("🎢 High variance - consider tighter risk management")

        return recs

    def print_streaks(self, show_history: bool = False, show_patterns: bool = False):
        """Print streak analysis."""
        trades = self.get_trades()
        stats = self.calculate_streaks(trades)

        print("\n" + "=" * 60)
        print("  STREAK TRACKER")
        print("=" * 60)

        if stats['total_trades'] == 0:
            print("\n  No trades yet. Start trading to track streaks!")
            print("  Use: python paper_trader.py --auto")
            return

        # Current streak
        print(f"\n  Total Trades: {stats['total_trades']}")
        print("-" * 60)

        current = stats['current_streak']
        ctype = stats['current_type']
        cpnl = stats.get('current_pnl', 0)

        if ctype == 'win':
            emoji = "🔥" * min(current, 5)
            print(f"\n  Current Streak: {current} WINS {emoji}")
            print(f"  Streak P&L: ${cpnl:+.2f}")
        elif ctype == 'loss':
            emoji = "❄️" * min(current, 5)
            print(f"\n  Current Streak: {current} LOSSES {emoji}")
            print(f"  Streak P&L: ${cpnl:.2f}")
        else:
            print("\n  Current Streak: None")

        # Records
        print("\n  RECORDS")
        print("-" * 60)
        print(f"  🏆 Best Win Streak:    {stats['best_win_streak']} trades")
        print(f"  ⚠️ Worst Loss Streak:  {stats['worst_loss_streak']} trades")

        # Recommendations
        recs = self.get_recommendations(stats)
        if recs:
            print("\n  RECOMMENDATIONS")
            print("-" * 60)
            for rec in recs:
                print(f"  {rec}")

        # Streak history
        if show_history:
            streaks = stats.get('streaks', [])
            if streaks:
                print("\n  STREAK HISTORY (Last 10)")
                print("-" * 60)

                for s in streaks[-10:]:
                    stype = "WIN" if s['type'] == 'win' else "LOSS"
                    length = s['length']
                    pnl = s['pnl']
                    ended = s['ended'][:10] if s.get('ended') else 'N/A'

                    indicator = "🟢" if s['type'] == 'win' else "🔴"
                    print(f"  {indicator} {stype:<6} x{length}  ${pnl:+8.2f}  ended {ended}")

        # Pattern analysis
        if show_patterns:
            patterns = self.analyze_patterns(stats)
            if patterns:
                print("\n  PATTERN ANALYSIS")
                print("-" * 60)
                for p in patterns:
                    print(f"  • {p}")

        print("\n" + "=" * 60)

        # Visual streak chart
        if stats['total_trades'] >= 5:
            print("\n  RECENT RESULTS (last 20 trades)")
            print("-" * 60)

            # Get last 20 trade results
            recent = trades[-20:]
            chart = "  "
            for t in recent:
                pnl = t.get('pnl', 0) or 0
                if pnl > 0:
                    chart += "█"  # Win
                elif pnl < 0:
                    chart += "░"  # Loss
                else:
                    chart += "─"  # Breakeven

            print(chart)
            print("  Legend: █ = Win, ░ = Loss, ─ = Breakeven")
            print("=" * 60)


def main():
    parser = argparse.ArgumentParser(
        description='Track trading streaks'
    )
    parser.add_argument('--history', '-h', action='store_true',
                        help='Show streak history')
    parser.add_argument('--pattern', '-p', action='store_true',
                        help='Show pattern analysis')
    parser.add_argument('--json', '-j', action='store_true',
                        help='Output as JSON')

    args = parser.parse_args()

    tracker = StreakTracker()

    if args.json:
        import json
        trades = tracker.get_trades()
        stats = tracker.calculate_streaks(trades)
        stats['patterns'] = tracker.analyze_patterns(stats)
        stats['recommendations'] = tracker.get_recommendations(stats)
        print(json.dumps(stats, indent=2, default=str))
        return

    tracker.print_streaks(
        show_history=args.history,
        show_patterns=args.pattern
    )


if __name__ == '__main__':
    main()
