#!/usr/bin/env python3
"""
Trading Session Summary
=======================
End-of-day summary of trading activity. Shows what happened
during the session and key takeaways.

Usage:
    python session_summary.py              # Today's summary
    python session_summary.py --yesterday  # Yesterday's summary
    python session_summary.py --week       # This week's summary
    python session_summary.py --telegram   # Send to Telegram
"""

import argparse
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Any, Optional


class SessionSummary:
    """Generates trading session summaries."""

    def __init__(self):
        self.project_dir = Path(__file__).parent
        self.paper_db = self.project_dir / "data" / "paper_trading.db"
        self.signals_db = self.project_dir / "data" / "signals.db"

    def get_session_trades(
        self,
        start_date: str,
        end_date: str
    ) -> List[Dict]:
        """Get all trades for a session period."""
        if not self.paper_db.exists():
            return []

        try:
            with sqlite3.connect(self.paper_db) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM positions
                    WHERE status != 'open'
                      AND date(exit_time) >= ? AND date(exit_time) <= ?
                    ORDER BY exit_time DESC
                """, (start_date, end_date)).fetchall()
                return [dict(row) for row in rows]
        except Exception:
            return []

    def get_session_signals(
        self,
        start_date: str,
        end_date: str
    ) -> List[Dict]:
        """Get signals generated during session."""
        if not self.signals_db.exists():
            return []

        try:
            with sqlite3.connect(self.signals_db) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM signals
                    WHERE date(timestamp) >= ? AND date(timestamp) <= ?
                    ORDER BY timestamp DESC
                """, (start_date, end_date)).fetchall()
                return [dict(row) for row in rows]
        except Exception:
            return []

    def get_open_positions(self) -> List[Dict]:
        """Get current open positions."""
        if not self.paper_db.exists():
            return []

        try:
            with sqlite3.connect(self.paper_db) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    "SELECT * FROM positions WHERE status = 'open'"
                ).fetchall()
                return [dict(row) for row in rows]
        except Exception:
            return []

    def get_portfolio_state(self) -> Optional[Dict]:
        """Get current portfolio state."""
        if not self.paper_db.exists():
            return None

        try:
            with sqlite3.connect(self.paper_db) as conn:
                conn.row_factory = sqlite3.Row
                row = conn.execute(
                    "SELECT * FROM portfolio_state WHERE id = 1"
                ).fetchone()
                return dict(row) if row else None
        except Exception:
            return None

    def generate_summary(
        self,
        start_date: str,
        end_date: str,
        period_name: str = "Today"
    ) -> Dict[str, Any]:
        """Generate comprehensive session summary."""
        trades = self.get_session_trades(start_date, end_date)
        signals = self.get_session_signals(start_date, end_date)
        open_positions = self.get_open_positions()
        portfolio = self.get_portfolio_state()

        summary = {
            'period': period_name,
            'start_date': start_date,
            'end_date': end_date,
            'generated_at': datetime.now().isoformat()
        }

        # Trade Summary
        if trades:
            winners = [t for t in trades if (t.get('pnl') or 0) > 0]
            losers = [t for t in trades if (t.get('pnl') or 0) < 0]
            breakeven = [t for t in trades if (t.get('pnl') or 0) == 0]

            total_pnl = sum(t.get('pnl', 0) or 0 for t in trades)
            gross_profit = sum(t.get('pnl', 0) or 0 for t in winners)
            gross_loss = abs(sum(t.get('pnl', 0) or 0 for t in losers))

            summary['trades'] = {
                'count': len(trades),
                'winners': len(winners),
                'losers': len(losers),
                'breakeven': len(breakeven),
                'win_rate': len(winners) / len(trades) * 100 if trades else 0,
                'total_pnl': total_pnl,
                'gross_profit': gross_profit,
                'gross_loss': gross_loss,
                'profit_factor': gross_profit / gross_loss if gross_loss > 0 else float('inf'),
                'avg_winner': gross_profit / len(winners) if winners else 0,
                'avg_loser': -gross_loss / len(losers) if losers else 0,
                'best_trade': max(trades, key=lambda t: t.get('pnl', 0) or 0),
                'worst_trade': min(trades, key=lambda t: t.get('pnl', 0) or 0),
                'trades_list': trades
            }
        else:
            summary['trades'] = {
                'count': 0,
                'total_pnl': 0
            }

        # Signal Summary
        if signals:
            strong_long = len([s for s in signals if (s.get('score') or 0) >= 40])
            long_signals = len([s for s in signals if 15 <= (s.get('score') or 0) < 40])
            neutral = len([s for s in signals if -15 < (s.get('score') or 0) < 15])
            short_signals = len([s for s in signals if -40 < (s.get('score') or 0) <= -15])
            strong_short = len([s for s in signals if (s.get('score') or 0) <= -40])

            summary['signals'] = {
                'count': len(signals),
                'strong_long': strong_long,
                'long': long_signals,
                'neutral': neutral,
                'short': short_signals,
                'strong_short': strong_short,
                'actionable': strong_long + strong_short,
                'avg_score': sum(abs(s.get('score', 0) or 0) for s in signals) / len(signals)
            }
        else:
            summary['signals'] = {
                'count': 0,
                'actionable': 0
            }

        # Open Positions
        summary['open_positions'] = {
            'count': len(open_positions),
            'positions': open_positions
        }

        # Portfolio State
        if portfolio:
            initial = portfolio.get('initial_capital', 10000)
            equity = portfolio.get('equity', initial)
            summary['portfolio'] = {
                'equity': equity,
                'cash': portfolio.get('cash', 0),
                'total_pnl': equity - initial,
                'total_pnl_pct': (equity - initial) / initial * 100,
                'peak_equity': portfolio.get('peak_equity', equity),
                'max_drawdown': portfolio.get('max_drawdown', 0),
                'total_trades': portfolio.get('trade_count', 0),
                'total_wins': portfolio.get('win_count', 0)
            }

        # Generate takeaways
        summary['takeaways'] = self._generate_takeaways(summary)

        return summary

    def _generate_takeaways(self, summary: Dict) -> List[str]:
        """Generate key takeaways from the session."""
        takeaways = []

        trades = summary.get('trades', {})
        signals = summary.get('signals', {})
        portfolio = summary.get('portfolio', {})

        # Trade takeaways
        if trades.get('count', 0) > 0:
            win_rate = trades.get('win_rate', 0)
            total_pnl = trades.get('total_pnl', 0)

            if total_pnl > 0:
                takeaways.append(f"Profitable session: +${total_pnl:.2f}")
            elif total_pnl < 0:
                takeaways.append(f"Losing session: ${total_pnl:.2f}")

            if win_rate >= 60:
                takeaways.append(f"Strong win rate: {win_rate:.0f}%")
            elif win_rate <= 40:
                takeaways.append(f"Low win rate: {win_rate:.0f}% - review signal quality")

            # Profit factor
            pf = trades.get('profit_factor', 0)
            if pf >= 2:
                takeaways.append(f"Excellent profit factor: {pf:.1f}")
            elif pf < 1:
                takeaways.append(f"Profit factor below 1 - losses exceed wins")

            # Best/worst trades
            best = trades.get('best_trade', {})
            worst = trades.get('worst_trade', {})
            if best.get('pnl', 0) > 100:
                takeaways.append(f"Big winner: {best.get('symbol')} +${best.get('pnl', 0):.2f}")
            if worst.get('pnl', 0) < -100:
                takeaways.append(f"Big loser: {worst.get('symbol')} ${worst.get('pnl', 0):.2f}")

        else:
            takeaways.append("No closed trades this session")

        # Signal takeaways
        if signals.get('count', 0) > 0:
            actionable = signals.get('actionable', 0)
            if actionable > 5:
                takeaways.append(f"High activity: {actionable} actionable signals")
            elif actionable == 0:
                takeaways.append("No strong signals - quiet market")

        # Portfolio takeaways
        if portfolio:
            max_dd = portfolio.get('max_drawdown', 0)
            if max_dd > 10:
                takeaways.append(f"Warning: Max drawdown at {max_dd:.1f}%")

            total_pnl_pct = portfolio.get('total_pnl_pct', 0)
            if total_pnl_pct > 5:
                takeaways.append(f"Portfolio up {total_pnl_pct:.1f}% overall")
            elif total_pnl_pct < -5:
                takeaways.append(f"Portfolio down {abs(total_pnl_pct):.1f}% - review strategy")

        # Open positions
        open_count = summary.get('open_positions', {}).get('count', 0)
        if open_count > 0:
            takeaways.append(f"{open_count} position(s) open overnight")

        return takeaways

    def print_summary(self, summary: Dict):
        """Print session summary."""
        print("\n" + "=" * 70)
        print(f"  TRADING SESSION SUMMARY: {summary['period']}")
        print(f"  {summary['start_date']} to {summary['end_date']}")
        print("=" * 70)

        # Portfolio Status
        portfolio = summary.get('portfolio', {})
        if portfolio:
            equity = portfolio.get('equity', 0)
            total_pnl = portfolio.get('total_pnl', 0)
            total_pnl_pct = portfolio.get('total_pnl_pct', 0)

            print(f"\n  PORTFOLIO STATUS")
            print("-" * 70)
            print(f"  Equity:      ${equity:,.2f} ({total_pnl_pct:+.1f}%)")
            print(f"  Cash:        ${portfolio.get('cash', 0):,.2f}")
            print(f"  All-time:    {portfolio.get('total_trades', 0)} trades, "
                  f"{portfolio.get('total_wins', 0)} wins")
            print(f"  Max DD:      {portfolio.get('max_drawdown', 0):.1f}%")

        # Session Trades
        trades = summary.get('trades', {})
        if trades.get('count', 0) > 0:
            print(f"\n  SESSION TRADES")
            print("-" * 70)
            print(f"  Closed:      {trades['count']} trades")
            print(f"  Win/Loss:    {trades['winners']}W / {trades['losers']}L "
                  f"({trades['win_rate']:.0f}% win rate)")
            print(f"  Session P&L: ${trades['total_pnl']:+,.2f}")
            print(f"  Profit Factor: {trades['profit_factor']:.2f}")
            print(f"  Avg Winner:  ${trades['avg_winner']:+,.2f}")
            print(f"  Avg Loser:   ${trades['avg_loser']:+,.2f}")

            # Trade list
            if trades.get('trades_list'):
                print(f"\n  Trade Details:")
                for t in trades['trades_list'][:10]:  # Show last 10
                    symbol = t.get('symbol', '???')
                    direction = "L" if t.get('direction') == 'long' else "S"
                    pnl = t.get('pnl', 0) or 0
                    exit_reason = t.get('exit_reason', 'unknown')
                    print(f"    {direction} {symbol:<8} ${pnl:+8.2f} ({exit_reason})")
        else:
            print(f"\n  No closed trades this session")

        # Signals
        signals = summary.get('signals', {})
        if signals.get('count', 0) > 0:
            print(f"\n  SIGNALS GENERATED")
            print("-" * 70)
            print(f"  Total:       {signals['count']} signals")
            print(f"  Actionable:  {signals['actionable']} (score >= 40)")
            print(f"  Strong Long: {signals.get('strong_long', 0)}")
            print(f"  Strong Short: {signals.get('strong_short', 0)}")
            print(f"  Avg Score:   {signals.get('avg_score', 0):.1f}")

        # Open Positions
        open_pos = summary.get('open_positions', {})
        if open_pos.get('count', 0) > 0:
            print(f"\n  OPEN POSITIONS ({open_pos['count']})")
            print("-" * 70)
            for pos in open_pos.get('positions', []):
                symbol = pos.get('symbol', '???')
                direction = "LONG" if pos.get('direction') == 'long' else "SHORT"
                entry = pos.get('entry_price', 0)
                stop = pos.get('stop_loss', 0)
                target = pos.get('target', 0)
                print(f"    {direction} {symbol:<8} Entry: ${entry:.2f} | "
                      f"Stop: ${stop:.2f} | Target: ${target:.2f}")

        # Takeaways
        takeaways = summary.get('takeaways', [])
        if takeaways:
            print(f"\n  KEY TAKEAWAYS")
            print("-" * 70)
            for takeaway in takeaways:
                print(f"  • {takeaway}")

        print("\n" + "=" * 70)

    def send_to_telegram(self, summary: Dict) -> bool:
        """Send summary to Telegram."""
        import os

        token = os.environ.get('TELEGRAM_BOT_TOKEN')
        chat_id = os.environ.get('TELEGRAM_CHAT_ID')

        if not token or not chat_id:
            print("Telegram not configured. Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID")
            return False

        try:
            import requests

            # Build message
            portfolio = summary.get('portfolio', {})
            trades = summary.get('trades', {})

            lines = [
                f"📊 *{summary['period']} Session Summary*",
                f"_{summary['start_date']} to {summary['end_date']}_",
                ""
            ]

            if portfolio:
                equity = portfolio.get('equity', 0)
                total_pnl = portfolio.get('total_pnl', 0)
                emoji = "📈" if total_pnl >= 0 else "📉"
                lines.extend([
                    f"{emoji} *Portfolio*: ${equity:,.2f} ({total_pnl:+.1f}%)",
                    f"💰 Cash: ${portfolio.get('cash', 0):,.2f}",
                    ""
                ])

            if trades.get('count', 0) > 0:
                pnl = trades.get('total_pnl', 0)
                emoji = "✅" if pnl >= 0 else "❌"
                lines.extend([
                    f"{emoji} *Session*: {trades['count']} trades",
                    f"W/L: {trades['winners']}/{trades['losers']} ({trades['win_rate']:.0f}%)",
                    f"P&L: ${pnl:+,.2f}",
                    ""
                ])
            else:
                lines.append("No trades closed this session\n")

            # Takeaways
            takeaways = summary.get('takeaways', [])
            if takeaways:
                lines.append("*Takeaways:*")
                for t in takeaways[:5]:
                    lines.append(f"• {t}")

            message = "\n".join(lines)

            # Send
            url = f"https://api.telegram.org/bot{token}/sendMessage"
            response = requests.post(url, json={
                'chat_id': chat_id,
                'text': message,
                'parse_mode': 'Markdown'
            })

            return response.status_code == 200

        except Exception as e:
            print(f"Error sending to Telegram: {e}")
            return False


def main():
    parser = argparse.ArgumentParser(
        description='Trading session summary'
    )
    parser.add_argument('--yesterday', '-y', action='store_true',
                        help='Show yesterday\'s summary')
    parser.add_argument('--week', '-w', action='store_true',
                        help='Show this week\'s summary')
    parser.add_argument('--telegram', '-t', action='store_true',
                        help='Send summary to Telegram')
    parser.add_argument('--json', '-j', action='store_true',
                        help='Output as JSON')

    args = parser.parse_args()

    # Determine date range
    today = datetime.now().date()

    if args.week:
        # This week (Monday to today)
        start = today - timedelta(days=today.weekday())
        end = today
        period = "This Week"
    elif args.yesterday:
        start = today - timedelta(days=1)
        end = start
        period = "Yesterday"
    else:
        start = today
        end = today
        period = "Today"

    # Generate summary
    summarizer = SessionSummary()
    summary = summarizer.generate_summary(
        start.isoformat(),
        end.isoformat(),
        period
    )

    if args.json:
        import json
        print(json.dumps(summary, indent=2, default=str))
        return

    # Print summary
    summarizer.print_summary(summary)

    # Send to Telegram if requested
    if args.telegram:
        print("\nSending to Telegram...")
        if summarizer.send_to_telegram(summary):
            print("✓ Summary sent to Telegram")
        else:
            print("✗ Failed to send to Telegram")


if __name__ == '__main__':
    main()
