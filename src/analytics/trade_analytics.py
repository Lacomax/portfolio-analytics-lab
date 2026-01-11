"""
Trade Analytics - Learn from historical trades.

Provides insights into trading performance patterns including:
- Win rate by symbol
- Win rate by hour of entry
- Win rate by exit reason
- Portfolio comparison
"""

import json
import logging
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class TradeAnalytics:
    """Analyze trade history for patterns and insights."""

    def __init__(self, state_file: str = 'data/paper_trading_v3.json'):
        self.state_file = Path(state_file)

    def load_trades(self) -> Dict[str, List[dict]]:
        """Load trades from all portfolios."""
        if not self.state_file.exists():
            return {}

        try:
            with open(self.state_file, encoding='utf-8') as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            logger.error(f"Error loading trades: {e}")
            return {}

        return {
            'aggressive': data.get('aggressive', {}).get('trades_history', []),
            'conservative': data.get('conservative', {}).get('trades_history', []),
            'crazy': data.get('crazy', {}).get('trades_history', []),
        }

    def load_portfolio_data(self) -> Dict[str, dict]:
        """Load full portfolio data."""
        if not self.state_file.exists():
            return {}

        try:
            with open(self.state_file, encoding='utf-8') as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            logger.error(f"Error loading portfolio data: {e}")
            return {}

    def get_win_rate_by_symbol(self, portfolio: Optional[str] = None) -> Dict[str, dict]:
        """Win rate breakdown by symbol.

        Args:
            portfolio: Optional portfolio name to filter ('aggressive', 'conservative', 'crazy').
                      If None, aggregates across all portfolios.

        Returns:
            Dict mapping symbol to stats (win_rate, wins, losses, total_pnl, avg_pnl).
        """
        trades = self.load_trades()
        stats: Dict[str, Dict[str, Any]] = defaultdict(
            lambda: {'wins': 0, 'losses': 0, 'total_pnl': 0.0}
        )

        portfolios = [portfolio] if portfolio else list(trades.keys())

        for p in portfolios:
            for trade in trades.get(p, []):
                symbol = trade.get('symbol', 'UNKNOWN')
                pnl = float(trade.get('pnl', 0))

                if pnl >= 0:
                    stats[symbol]['wins'] += 1
                else:
                    stats[symbol]['losses'] += 1
                stats[symbol]['total_pnl'] += pnl

        # Calculate win rates
        result = {}
        for symbol, s in stats.items():
            total = s['wins'] + s['losses']
            result[symbol] = {
                'win_rate': s['wins'] / total * 100 if total > 0 else 0,
                'wins': s['wins'],
                'losses': s['losses'],
                'total_pnl': s['total_pnl'],
                'avg_pnl': s['total_pnl'] / total if total > 0 else 0,
                'total_trades': total,
            }

        return result

    def get_win_rate_by_hour(self) -> Dict[int, dict]:
        """Win rate by hour of entry.

        Returns:
            Dict mapping hour (0-23) to stats (win_rate, wins, losses).
        """
        trades = self.load_trades()
        stats: Dict[int, Dict[str, int]] = defaultdict(lambda: {'wins': 0, 'losses': 0})

        for _portfolio, trade_list in trades.items():
            for trade in trade_list:
                entry_time = trade.get('entry_time', '')
                if entry_time:
                    try:
                        # Handle both formats: with and without timezone
                        entry_time_clean = entry_time.replace('Z', '').split('+')[0]
                        hour = datetime.fromisoformat(entry_time_clean).hour
                        if trade.get('pnl', 0) >= 0:
                            stats[hour]['wins'] += 1
                        else:
                            stats[hour]['losses'] += 1
                    except (ValueError, AttributeError) as e:
                        logger.debug(f"Could not parse entry_time {entry_time}: {e}")

        result = {}
        for h, s in sorted(stats.items()):
            total = s['wins'] + s['losses']
            result[h] = {
                'win_rate': s['wins'] / total * 100 if total > 0 else 0,
                'wins': s['wins'],
                'losses': s['losses'],
                'total_trades': total,
            }

        return result

    def get_win_rate_by_exit_reason(self) -> Dict[str, dict]:
        """Win rate by exit reason.

        Returns:
            Dict mapping exit reason to stats (win_rate, wins, losses, total_pnl).
        """
        trades = self.load_trades()
        stats: Dict[str, Dict[str, Any]] = defaultdict(
            lambda: {'wins': 0, 'losses': 0, 'total_pnl': 0.0}
        )

        for _portfolio, trade_list in trades.items():
            for trade in trade_list:
                reason = trade.get('exit_reason', 'unknown')
                # Normalize exit reason (extract main type)
                reason = self._normalize_exit_reason(reason)
                pnl = float(trade.get('pnl', 0))

                if pnl >= 0:
                    stats[reason]['wins'] += 1
                else:
                    stats[reason]['losses'] += 1
                stats[reason]['total_pnl'] += pnl

        result = {}
        for r, s in stats.items():
            total = s['wins'] + s['losses']
            result[r] = {
                'win_rate': s['wins'] / total * 100 if total > 0 else 0,
                'wins': s['wins'],
                'losses': s['losses'],
                'total_pnl': s['total_pnl'],
                'total_trades': total,
            }

        return result

    def _normalize_exit_reason(self, reason: str) -> str:
        """Normalize exit reason to main categories."""
        reason_upper = reason.upper()
        if 'TRAILING' in reason_upper:
            return 'TRAILING_STOP'
        elif 'STOP_LOSS' in reason_upper:
            return 'STOP_LOSS'
        elif 'BREAKEVEN' in reason_upper:
            return 'BREAKEVEN'
        elif 'EOD' in reason_upper or 'MARKET_CLOSE' in reason_upper or 'US_MARKET' in reason_upper:
            return 'EOD_CLOSE'
        elif 'TARGET' in reason_upper:
            return 'TARGET'
        else:
            return reason[:20] if reason else 'unknown'

    def get_win_rate_by_direction(self) -> Dict[str, dict]:
        """Win rate by trade direction (long vs short).

        Returns:
            Dict mapping direction to stats.
        """
        trades = self.load_trades()
        stats: Dict[str, Dict[str, Any]] = defaultdict(
            lambda: {'wins': 0, 'losses': 0, 'total_pnl': 0.0}
        )

        for _portfolio, trade_list in trades.items():
            for trade in trade_list:
                direction = trade.get('direction', 'unknown').upper()
                pnl = float(trade.get('pnl', 0))

                if pnl >= 0:
                    stats[direction]['wins'] += 1
                else:
                    stats[direction]['losses'] += 1
                stats[direction]['total_pnl'] += pnl

        result = {}
        for d, s in stats.items():
            total = s['wins'] + s['losses']
            result[d] = {
                'win_rate': s['wins'] / total * 100 if total > 0 else 0,
                'wins': s['wins'],
                'losses': s['losses'],
                'total_pnl': s['total_pnl'],
                'total_trades': total,
            }

        return result

    def get_win_rate_by_quality(self) -> Dict[str, dict]:
        """Win rate by signal quality.

        Returns:
            Dict mapping quality (EXCELLENT, GOOD, FAIR, POOR) to stats.
        """
        trades = self.load_trades()
        stats: Dict[str, Dict[str, Any]] = defaultdict(
            lambda: {'wins': 0, 'losses': 0, 'total_pnl': 0.0}
        )

        for _portfolio, trade_list in trades.items():
            for trade in trade_list:
                quality = trade.get('signal_quality', 'UNKNOWN')
                pnl = float(trade.get('pnl', 0))

                if pnl >= 0:
                    stats[quality]['wins'] += 1
                else:
                    stats[quality]['losses'] += 1
                stats[quality]['total_pnl'] += pnl

        result = {}
        for q, s in stats.items():
            total = s['wins'] + s['losses']
            result[q] = {
                'win_rate': s['wins'] / total * 100 if total > 0 else 0,
                'wins': s['wins'],
                'losses': s['losses'],
                'total_pnl': s['total_pnl'],
                'total_trades': total,
            }

        return result

    def get_portfolio_comparison(self) -> Dict[str, dict]:
        """Compare portfolios performance.

        Returns:
            Dict mapping portfolio name to comprehensive stats.
        """
        data = self.load_portfolio_data()
        initial_capital = 10000.0

        portfolios = {}
        for name in ['aggressive', 'conservative', 'crazy', 'smart']:
            p = data.get(name, {})
            trades = p.get('trades_history', [])
            wins = sum(1 for t in trades if float(t.get('pnl', 0)) >= 0)
            losses = len(trades) - wins

            equity = float(p.get('equity', initial_capital))
            total_pnl = equity - initial_capital
            drawdown = float(p.get('max_drawdown', 0))

            portfolios[name] = {
                'equity': equity,
                'pnl': total_pnl,
                'pnl_pct': (total_pnl / initial_capital) * 100,
                'trades': len(trades),
                'wins': wins,
                'losses': losses,
                'win_rate': wins / len(trades) * 100 if trades else 0,
                'avg_pnl': sum(float(t.get('pnl', 0)) for t in trades) / len(trades) if trades else 0,
                'max_drawdown': drawdown,
                'open_positions': p.get('open_positions', 0),
                'total_commissions': float(p.get('total_commissions', 0)),
            }

        return portfolios

    def get_drawdown_status(self) -> Dict[str, dict]:
        """Get current drawdown status for each portfolio.

        Returns:
            Dict mapping portfolio name to drawdown info.
        """
        data = self.load_portfolio_data()
        initial_capital = 10000.0

        result = {}
        for name in ['aggressive', 'conservative', 'crazy', 'smart']:
            p = data.get(name, {})
            equity = float(p.get('equity', initial_capital))
            drawdown_pct = (initial_capital - equity) / initial_capital * 100 if equity < initial_capital else 0

            result[name] = {
                'equity': equity,
                'drawdown_pct': drawdown_pct,
                'max_drawdown': float(p.get('max_drawdown', 0)),
                'is_in_drawdown': drawdown_pct > 0,
            }

        return result

    def format_analytics_report(self) -> str:
        """Format a complete analytics report for Telegram.

        Returns:
            HTML-formatted string for Telegram message.
        """
        by_symbol = self.get_win_rate_by_symbol()
        by_hour = self.get_win_rate_by_hour()
        by_reason = self.get_win_rate_by_exit_reason()
        by_direction = self.get_win_rate_by_direction()
        by_quality = self.get_win_rate_by_quality()

        msg = "<b>TRADE ANALYTICS</b>\n\n"

        # Top performing symbols
        msg += "<b>Best Symbols (by P&L):</b>\n"
        sorted_symbols = sorted(by_symbol.items(), key=lambda x: x[1]['total_pnl'], reverse=True)[:5]
        if sorted_symbols:
            msg += "<pre>"
            for sym, stats in sorted_symbols:
                pnl_str = f"${stats['total_pnl']:+.0f}".rjust(7)
                wr_str = f"{stats['win_rate']:.0f}%".rjust(4)
                msg += f"  {sym:<10} {pnl_str}  {wr_str} WR\n"
            msg += "</pre>"
        else:
            msg += "  <i>No trades yet</i>\n"

        # Worst performing symbols
        msg += "\n<b>Worst Symbols:</b>\n"
        worst = sorted(by_symbol.items(), key=lambda x: x[1]['total_pnl'])[:3]
        if worst and worst[0][1]['total_pnl'] < 0:
            msg += "<pre>"
            for sym, stats in worst:
                if stats['total_pnl'] < 0:
                    pnl_str = f"${stats['total_pnl']:+.0f}".rjust(7)
                    wr_str = f"{stats['win_rate']:.0f}%".rjust(4)
                    msg += f"  {sym:<10} {pnl_str}  {wr_str} WR\n"
            msg += "</pre>"
        else:
            msg += "  <i>No losing symbols</i>\n"

        # Best hours
        msg += "\n<b>Best Hours (by Win Rate):</b>\n"
        if by_hour:
            best_hours = sorted(by_hour.items(), key=lambda x: x[1]['win_rate'], reverse=True)[:3]
            msg += "<pre>"
            for hour, stats in best_hours:
                if stats['total_trades'] >= 2:  # Only show hours with enough data
                    msg += f"  {hour:02d}:00 - {stats['win_rate']:.0f}% WR ({stats['total_trades']} trades)\n"
            msg += "</pre>"
        else:
            msg += "  <i>Not enough data</i>\n"

        # By exit reason
        msg += "\n<b>By Exit Reason:</b>\n"
        if by_reason:
            msg += "<pre>"
            for reason, stats in sorted(by_reason.items(), key=lambda x: x[1]['total_trades'], reverse=True):
                wr_str = f"{stats['win_rate']:.0f}%".rjust(4)
                pnl_str = f"${stats['total_pnl']:+.0f}".rjust(7)
                msg += f"  {reason:<14} {wr_str} WR {pnl_str}\n"
            msg += "</pre>"
        else:
            msg += "  <i>No trades yet</i>\n"

        # By direction
        msg += "\n<b>By Direction:</b>\n"
        if by_direction:
            msg += "<pre>"
            for direction, stats in by_direction.items():
                wr_str = f"{stats['win_rate']:.0f}%".rjust(4)
                pnl_str = f"${stats['total_pnl']:+.0f}".rjust(7)
                msg += f"  {direction:<6} {wr_str} WR {pnl_str} ({stats['total_trades']}T)\n"
            msg += "</pre>"
        else:
            msg += "  <i>No trades yet</i>\n"

        # By signal quality
        msg += "\n<b>By Signal Quality:</b>\n"
        if by_quality:
            msg += "<pre>"
            quality_order = ['EXCELLENT', 'GOOD', 'FAIR', 'POOR', 'UNKNOWN']
            for quality in quality_order:
                if quality in by_quality:
                    stats = by_quality[quality]
                    wr_str = f"{stats['win_rate']:.0f}%".rjust(4)
                    pnl_str = f"${stats['total_pnl']:+.0f}".rjust(7)
                    msg += f"  {quality:<10} {wr_str} WR {pnl_str}\n"
            msg += "</pre>"
        else:
            msg += "  <i>No trades yet</i>\n"

        return msg

    def format_comparison_report(self) -> str:
        """Format portfolio comparison report for Telegram.

        Returns:
            HTML-formatted string for Telegram message.
        """
        portfolios = self.get_portfolio_comparison()

        if not portfolios:
            return "<b>PORTFOLIO COMPARISON</b>\n\n<i>No data available</i>"

        # Find leader
        leader = max(portfolios.items(), key=lambda x: x[1]['equity'])[0]

        msg = "<b>PORTFOLIO COMPARISON</b>\n\n"

        for name, stats in portfolios.items():
            emoji = "LEADER" if name == leader else "      "
            name_upper = name.upper()

            msg += f"<b>{name_upper}</b> {emoji}\n"
            msg += "<pre>"
            msg += f"   Equity:    ${stats['equity']:>8,.0f} ({stats['pnl']:+,.0f})\n"
            msg += f"   Win Rate:  {stats['win_rate']:>7.0f}% ({stats['wins']}W/{stats['losses']}L)\n"
            msg += f"   Avg P&L:   ${stats['avg_pnl']:>+7.2f}\n"
            msg += f"   Drawdown:  {stats['max_drawdown']:>7.2f}%\n"
            msg += f"   Positions: {stats['open_positions']:>8}\n"
            msg += f"   Fees:      ${stats['total_commissions']:>8.2f}\n"
            msg += "</pre>\n"

        # Generate insights
        msg += "<b>INSIGHTS</b>\n"
        insights = []

        agg = portfolios.get('aggressive', {})
        con = portfolios.get('conservative', {})
        crazy = portfolios.get('crazy', {})
        smart = portfolios.get('smart', {})

        # Win rate comparison
        if con.get('win_rate', 0) > agg.get('win_rate', 0):
            diff = con['win_rate'] - agg['win_rate']
            insights.append(f"  - CONSERVATIVE filters improve win rate by {diff:.0f}%")

        if agg.get('win_rate', 0) > crazy.get('win_rate', 0):
            diff = agg['win_rate'] - crazy['win_rate']
            insights.append(f"  - Quality filters save {diff:.0f}% win rate vs CRAZY")

        # SMART vs CONSERVATIVE comparison
        if smart.get('win_rate', 0) > con.get('win_rate', 0):
            diff = smart['win_rate'] - con['win_rate']
            insights.append(f"  - SMART A2/A3 filters improve win rate by {diff:.0f}%")
        elif con.get('win_rate', 0) > smart.get('win_rate', 0) and smart.get('trades', 0) > 0:
            insights.append("  - SMART filters may be too strict")

        # P&L comparison
        if smart.get('pnl', 0) > con.get('pnl', 0):
            insights.append("  - SMART outperforming CONSERVATIVE")
        elif con.get('pnl', 0) > agg.get('pnl', 0):
            insights.append("  - CONSERVATIVE outperforming AGGRESSIVE")
        elif agg.get('pnl', 0) > con.get('pnl', 0):
            insights.append("  - AGGRESSIVE taking more risk, higher potential")

        # Crazy analysis
        if crazy.get('losses', 0) > crazy.get('wins', 0):
            insights.append("  - CRAZY losing more than winning - criteria too lax")

        # Drawdown
        max_dd = max(agg.get('max_drawdown', 0), con.get('max_drawdown', 0),
                     crazy.get('max_drawdown', 0), smart.get('max_drawdown', 0))
        if max_dd > 5:
            insights.append(f"  - Max drawdown {max_dd:.1f}% - consider risk reduction")

        if not insights:
            insights.append("  - Not enough data for insights yet")

        msg += "\n".join(insights)

        return msg
