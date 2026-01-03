#!/usr/bin/env python3
"""
Performance Analyzer
====================
Analyzes paper trading results to identify winning patterns and optimize strategy.

Provides actionable intelligence:
- Win rates by symbol, direction, score range
- Optimal entry thresholds
- Best trading times
- Stop loss effectiveness analysis
- Recommendations for improvement

Usage:
    python analyze_performance.py                  # Full analysis
    python analyze_performance.py --symbols        # By symbol breakdown
    python analyze_performance.py --scores         # By score range
    python analyze_performance.py --times          # By time of day
    python analyze_performance.py --stops          # Stop loss analysis
    python analyze_performance.py --recommendations # Actionable tips
    python analyze_performance.py --export report.json  # Export to JSON
"""

import argparse
import sqlite3
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, asdict
from collections import defaultdict
import statistics


@dataclass
class TradeRecord:
    """A completed trade record."""
    id: int
    symbol: str
    direction: str
    entry_price: float
    exit_price: float
    shares: float
    entry_time: datetime
    exit_time: datetime
    pnl: float
    pnl_percent: float
    status: str  # stopped_out, target_hit, closed
    signal_id: Optional[int]
    trailing_active: bool
    notes: str


@dataclass
class SymbolStats:
    """Statistics for a single symbol."""
    symbol: str
    total_trades: int
    wins: int
    losses: int
    win_rate: float
    total_pnl: float
    avg_pnl: float
    avg_win: float
    avg_loss: float
    profit_factor: float
    best_direction: str
    long_win_rate: float
    short_win_rate: float


@dataclass
class ScoreRangeStats:
    """Statistics for a score range."""
    range_name: str
    min_score: int
    max_score: int
    total_trades: int
    wins: int
    losses: int
    win_rate: float
    avg_pnl: float
    profit_factor: float


@dataclass
class TimeStats:
    """Statistics for a time period."""
    period: str
    total_trades: int
    wins: int
    win_rate: float
    avg_pnl: float


@dataclass
class Recommendation:
    """An actionable recommendation."""
    priority: str  # HIGH, MEDIUM, LOW
    category: str
    message: str
    expected_impact: str


class PerformanceAnalyzer:
    """Analyzes paper trading performance to find winning patterns."""

    def __init__(self, db_path: str = None, signals_db_path: str = None):
        if db_path is None:
            db_path = Path(__file__).parent / "data" / "paper_trading.db"
        if signals_db_path is None:
            signals_db_path = Path(__file__).parent / "data" / "signals.db"

        self.db_path = Path(db_path)
        self.signals_db_path = Path(signals_db_path)

        if not self.db_path.exists():
            raise FileNotFoundError(f"Paper trading database not found: {self.db_path}")

    def get_closed_trades(self) -> List[TradeRecord]:
        """Get all closed trades from database."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""
                SELECT * FROM positions
                WHERE status != 'open'
                ORDER BY exit_time DESC
            """).fetchall()

            trades = []
            for row in rows:
                try:
                    trades.append(TradeRecord(
                        id=row['id'],
                        symbol=row['symbol'],
                        direction=row['direction'],
                        entry_price=row['entry_price'],
                        exit_price=row['exit_price'] or row['entry_price'],
                        shares=row['shares'],
                        entry_time=datetime.fromisoformat(row['entry_time']),
                        exit_time=datetime.fromisoformat(row['exit_time']) if row['exit_time'] else datetime.now(),
                        pnl=row['pnl'] or 0,
                        pnl_percent=row['pnl_percent'] or 0,
                        status=row['status'],
                        signal_id=row['signal_id'],
                        trailing_active=bool(row.get('trailing_active', 0)),
                        notes=row['notes'] or ""
                    ))
                except Exception as e:
                    print(f"Warning: Could not parse trade {row['id']}: {e}")

            return trades

    def get_signal_score(self, signal_id: int) -> Optional[int]:
        """Get the score for a signal from the signals database."""
        if not self.signals_db_path.exists():
            return None

        try:
            with sqlite3.connect(self.signals_db_path) as conn:
                row = conn.execute(
                    "SELECT score FROM signals WHERE id = ?",
                    (signal_id,)
                ).fetchone()
                return row[0] if row else None
        except (sqlite3.Error, FileNotFoundError):
            return None

    def analyze_by_symbol(self, trades: List[TradeRecord]) -> List[SymbolStats]:
        """Analyze performance by symbol."""
        symbol_trades = defaultdict(list)
        for trade in trades:
            symbol_trades[trade.symbol].append(trade)

        results = []
        for symbol, strades in symbol_trades.items():
            wins = [t for t in strades if t.pnl > 0]
            losses = [t for t in strades if t.pnl <= 0]

            longs = [t for t in strades if t.direction == 'long']
            shorts = [t for t in strades if t.direction == 'short']
            long_wins = len([t for t in longs if t.pnl > 0])
            short_wins = len([t for t in shorts if t.pnl > 0])

            gross_profit = sum(t.pnl for t in wins) if wins else 0
            gross_loss = abs(sum(t.pnl for t in losses)) if losses else 0

            long_wr = (long_wins / len(longs) * 100) if longs else 0
            short_wr = (short_wins / len(shorts) * 100) if shorts else 0

            results.append(SymbolStats(
                symbol=symbol,
                total_trades=len(strades),
                wins=len(wins),
                losses=len(losses),
                win_rate=len(wins) / len(strades) * 100 if strades else 0,
                total_pnl=sum(t.pnl for t in strades),
                avg_pnl=statistics.mean([t.pnl for t in strades]) if strades else 0,
                avg_win=statistics.mean([t.pnl for t in wins]) if wins else 0,
                avg_loss=statistics.mean([t.pnl for t in losses]) if losses else 0,
                profit_factor=gross_profit / gross_loss if gross_loss > 0 else float('inf'),
                best_direction='long' if long_wr > short_wr else 'short',
                long_win_rate=long_wr,
                short_win_rate=short_wr
            ))

        # Sort by total P&L
        results.sort(key=lambda x: x.total_pnl, reverse=True)
        return results

    def analyze_by_score_range(self, trades: List[TradeRecord]) -> List[ScoreRangeStats]:
        """Analyze performance by signal score ranges."""
        ranges = [
            ("Very Weak", 0, 25),
            ("Weak", 25, 40),
            ("Moderate", 40, 55),
            ("Strong", 55, 70),
            ("Very Strong", 70, 85),
            ("Exceptional", 85, 100)
        ]

        results = []
        for name, min_score, max_score in ranges:
            range_trades = []
            for trade in trades:
                if trade.signal_id:
                    score = self.get_signal_score(trade.signal_id)
                    if score is not None and min_score <= abs(score) < max_score:
                        range_trades.append(trade)

            if not range_trades:
                continue

            wins = [t for t in range_trades if t.pnl > 0]
            losses = [t for t in range_trades if t.pnl <= 0]
            gross_profit = sum(t.pnl for t in wins) if wins else 0
            gross_loss = abs(sum(t.pnl for t in losses)) if losses else 0

            results.append(ScoreRangeStats(
                range_name=name,
                min_score=min_score,
                max_score=max_score,
                total_trades=len(range_trades),
                wins=len(wins),
                losses=len(losses),
                win_rate=len(wins) / len(range_trades) * 100 if range_trades else 0,
                avg_pnl=statistics.mean([t.pnl for t in range_trades]) if range_trades else 0,
                profit_factor=gross_profit / gross_loss if gross_loss > 0 else float('inf')
            ))

        return results

    def analyze_by_time(self, trades: List[TradeRecord]) -> Dict[str, List[TimeStats]]:
        """Analyze performance by time periods."""
        results = {
            'hour_of_day': [],
            'day_of_week': [],
            'market_session': []
        }

        # By hour of day
        hour_trades = defaultdict(list)
        for trade in trades:
            hour = trade.entry_time.hour
            hour_trades[hour].append(trade)

        for hour in sorted(hour_trades.keys()):
            htrades = hour_trades[hour]
            wins = [t for t in htrades if t.pnl > 0]
            results['hour_of_day'].append(TimeStats(
                period=f"{hour:02d}:00",
                total_trades=len(htrades),
                wins=len(wins),
                win_rate=len(wins) / len(htrades) * 100 if htrades else 0,
                avg_pnl=statistics.mean([t.pnl for t in htrades]) if htrades else 0
            ))

        # By day of week
        day_names = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
        day_trades = defaultdict(list)
        for trade in trades:
            day = trade.entry_time.weekday()
            day_trades[day].append(trade)

        for day in range(7):
            if day not in day_trades:
                continue
            dtrades = day_trades[day]
            wins = [t for t in dtrades if t.pnl > 0]
            results['day_of_week'].append(TimeStats(
                period=day_names[day],
                total_trades=len(dtrades),
                wins=len(wins),
                win_rate=len(wins) / len(dtrades) * 100 if dtrades else 0,
                avg_pnl=statistics.mean([t.pnl for t in dtrades]) if dtrades else 0
            ))

        # By market session
        sessions = {
            'Pre-Market': (4, 9, 30),   # 4:00-9:30
            'Opening': (9, 30, 10, 30),  # 9:30-10:30
            'Mid-Day': (10, 30, 14, 0),  # 10:30-14:00
            'Afternoon': (14, 0, 15, 30), # 14:00-15:30
            'Closing': (15, 30, 16, 0),  # 15:30-16:00
            'After-Hours': (16, 0, 20, 0), # 16:00-20:00
            'Overnight': (20, 0, 4, 0)   # 20:00-4:00 (crypto)
        }

        for session_name, times in sessions.items():
            session_trades = []
            for trade in trades:
                hour = trade.entry_time.hour
                minute = trade.entry_time.minute
                time_val = hour * 60 + minute

                if len(times) == 3:
                    start = times[0] * 60 + times[1]
                    end = times[2] * 60
                else:
                    start = times[0] * 60 + times[1]
                    end = times[2] * 60 + times[3]

                if start <= time_val < end:
                    session_trades.append(trade)

            if not session_trades:
                continue

            wins = [t for t in session_trades if t.pnl > 0]
            results['market_session'].append(TimeStats(
                period=session_name,
                total_trades=len(session_trades),
                wins=len(wins),
                win_rate=len(wins) / len(session_trades) * 100 if session_trades else 0,
                avg_pnl=statistics.mean([t.pnl for t in session_trades]) if session_trades else 0
            ))

        return results

    def analyze_stops(self, trades: List[TradeRecord]) -> Dict[str, Any]:
        """Analyze stop loss and trailing stop effectiveness."""
        stopped_out = [t for t in trades if t.status == 'stopped_out']
        target_hit = [t for t in trades if t.status == 'target_hit']
        manual_close = [t for t in trades if t.status == 'closed']

        trailing_trades = [t for t in trades if t.trailing_active]
        non_trailing = [t for t in trades if not t.trailing_active]

        trailing_wins = [t for t in trailing_trades if t.pnl > 0]
        non_trailing_wins = [t for t in non_trailing if t.pnl > 0]

        return {
            'exit_types': {
                'stopped_out': {
                    'count': len(stopped_out),
                    'avg_loss': statistics.mean([t.pnl for t in stopped_out]) if stopped_out else 0,
                    'percent': len(stopped_out) / len(trades) * 100 if trades else 0
                },
                'target_hit': {
                    'count': len(target_hit),
                    'avg_profit': statistics.mean([t.pnl for t in target_hit]) if target_hit else 0,
                    'percent': len(target_hit) / len(trades) * 100 if trades else 0
                },
                'manual_close': {
                    'count': len(manual_close),
                    'avg_pnl': statistics.mean([t.pnl for t in manual_close]) if manual_close else 0,
                    'percent': len(manual_close) / len(trades) * 100 if trades else 0
                }
            },
            'trailing_stops': {
                'with_trailing': {
                    'count': len(trailing_trades),
                    'win_rate': len(trailing_wins) / len(trailing_trades) * 100 if trailing_trades else 0,
                    'avg_pnl': statistics.mean([t.pnl for t in trailing_trades]) if trailing_trades else 0
                },
                'without_trailing': {
                    'count': len(non_trailing),
                    'win_rate': len(non_trailing_wins) / len(non_trailing) * 100 if non_trailing else 0,
                    'avg_pnl': statistics.mean([t.pnl for t in non_trailing]) if non_trailing else 0
                },
                'trailing_advantage': (
                    (len(trailing_wins) / len(trailing_trades) * 100 if trailing_trades else 0) -
                    (len(non_trailing_wins) / len(non_trailing) * 100 if non_trailing else 0)
                )
            }
        }

    def generate_recommendations(self, trades: List[TradeRecord]) -> List[Recommendation]:
        """Generate actionable recommendations based on analysis."""
        recommendations = []

        if len(trades) < 10:
            recommendations.append(Recommendation(
                priority="HIGH",
                category="Data",
                message="Insufficient data for reliable analysis. Need at least 10 closed trades.",
                expected_impact="Better statistical significance"
            ))
            return recommendations

        # Analyze symbols
        symbol_stats = self.analyze_by_symbol(trades)

        # Find consistently losing symbols
        losing_symbols = [s for s in symbol_stats if s.win_rate < 40 and s.total_trades >= 3]
        if losing_symbols:
            symbols_str = ", ".join([s.symbol for s in losing_symbols[:3]])
            recommendations.append(Recommendation(
                priority="HIGH",
                category="Symbol Selection",
                message=f"Consider removing {symbols_str} from watchlist. Win rate < 40%.",
                expected_impact=f"Avoid {sum(s.total_pnl for s in losing_symbols):.2f} in losses"
            ))

        # Find best performing symbols
        winning_symbols = [s for s in symbol_stats if s.win_rate > 65 and s.total_trades >= 3]
        if winning_symbols:
            symbols_str = ", ".join([s.symbol for s in winning_symbols[:3]])
            recommendations.append(Recommendation(
                priority="MEDIUM",
                category="Symbol Selection",
                message=f"Increase focus on {symbols_str}. Win rate > 65%.",
                expected_impact="Higher overall win rate"
            ))

        # Analyze direction bias
        for stat in symbol_stats:
            if stat.total_trades >= 5:
                diff = abs(stat.long_win_rate - stat.short_win_rate)
                if diff > 20:
                    better = 'long' if stat.long_win_rate > stat.short_win_rate else 'short'
                    worse = 'short' if better == 'long' else 'long'
                    recommendations.append(Recommendation(
                        priority="MEDIUM",
                        category="Direction",
                        message=f"{stat.symbol}: Consider only taking {better} trades. {worse.title()} win rate is {diff:.0f}% lower.",
                        expected_impact="Improved win rate"
                    ))

        # Analyze score thresholds
        score_stats = self.analyze_by_score_range(trades)
        if score_stats:
            best_range = max(score_stats, key=lambda x: x.win_rate if x.total_trades >= 3 else 0)
            worst_range = min(score_stats, key=lambda x: x.win_rate if x.total_trades >= 3 else 100)

            if best_range.win_rate > worst_range.win_rate + 15:
                recommendations.append(Recommendation(
                    priority="HIGH",
                    category="Entry Threshold",
                    message=f"Increase minimum score to {best_range.min_score}+. '{best_range.range_name}' signals have {best_range.win_rate:.1f}% win rate vs {worst_range.win_rate:.1f}% for '{worst_range.range_name}'.",
                    expected_impact=f"+{best_range.win_rate - worst_range.win_rate:.1f}% win rate improvement"
                ))

        # Analyze time patterns
        time_stats = self.analyze_by_time(trades)
        if time_stats['hour_of_day']:
            best_hours = sorted(time_stats['hour_of_day'], key=lambda x: x.win_rate if x.total_trades >= 3 else 0, reverse=True)
            worst_hours = sorted(time_stats['hour_of_day'], key=lambda x: x.win_rate if x.total_trades >= 3 else 100)

            if best_hours and worst_hours and best_hours[0].total_trades >= 3:
                if best_hours[0].win_rate > worst_hours[0].win_rate + 20:
                    recommendations.append(Recommendation(
                        priority="MEDIUM",
                        category="Timing",
                        message=f"Best trading hour: {best_hours[0].period} ({best_hours[0].win_rate:.1f}% WR). Avoid {worst_hours[0].period} ({worst_hours[0].win_rate:.1f}% WR).",
                        expected_impact="Better timing = higher win rate"
                    ))

        # Analyze stops
        stop_analysis = self.analyze_stops(trades)
        trailing_adv = stop_analysis['trailing_stops']['trailing_advantage']
        if trailing_adv > 5:
            recommendations.append(Recommendation(
                priority="LOW",
                category="Risk Management",
                message=f"Trailing stops are working. They add +{trailing_adv:.1f}% to win rate.",
                expected_impact="Continue using trailing stops"
            ))
        elif trailing_adv < -5:
            recommendations.append(Recommendation(
                priority="MEDIUM",
                category="Risk Management",
                message=f"Trailing stops may be exiting too early. Consider widening trail percentage.",
                expected_impact="Capture more of winning moves"
            ))

        # Check if stops are too tight
        stopped_pct = stop_analysis['exit_types']['stopped_out']['percent']
        if stopped_pct > 50:
            recommendations.append(Recommendation(
                priority="HIGH",
                category="Risk Management",
                message=f"{stopped_pct:.1f}% of trades are stopped out. Consider widening stop loss.",
                expected_impact="Fewer premature exits"
            ))

        return recommendations

    def get_overall_stats(self, trades: List[TradeRecord]) -> Dict[str, Any]:
        """Get overall portfolio statistics."""
        if not trades:
            return {'error': 'No closed trades found'}

        wins = [t for t in trades if t.pnl > 0]
        losses = [t for t in trades if t.pnl <= 0]

        gross_profit = sum(t.pnl for t in wins) if wins else 0
        gross_loss = abs(sum(t.pnl for t in losses)) if losses else 0

        holding_times = [(t.exit_time - t.entry_time).total_seconds() / 3600 for t in trades]

        # Calculate drawdown from equity history
        max_drawdown = 0
        try:
            with sqlite3.connect(self.db_path) as conn:
                rows = conn.execute("SELECT max_drawdown FROM portfolio_state WHERE id = 1").fetchone()
                if rows:
                    max_drawdown = rows[0] or 0
        except (sqlite3.Error, FileNotFoundError):
            pass

        # Calculate returns for Sharpe
        if len(trades) > 1:
            returns = [t.pnl_percent for t in trades]
            avg_return = statistics.mean(returns)
            std_return = statistics.stdev(returns) if len(returns) > 1 else 1
            sharpe = (avg_return / std_return) * (252 ** 0.5) if std_return > 0 else 0
        else:
            sharpe = 0

        return {
            'total_trades': len(trades),
            'winning_trades': len(wins),
            'losing_trades': len(losses),
            'win_rate': len(wins) / len(trades) * 100,
            'total_pnl': sum(t.pnl for t in trades),
            'gross_profit': gross_profit,
            'gross_loss': gross_loss,
            'profit_factor': gross_profit / gross_loss if gross_loss > 0 else float('inf'),
            'avg_win': statistics.mean([t.pnl for t in wins]) if wins else 0,
            'avg_loss': statistics.mean([t.pnl for t in losses]) if losses else 0,
            'largest_win': max([t.pnl for t in wins]) if wins else 0,
            'largest_loss': min([t.pnl for t in losses]) if losses else 0,
            'avg_holding_hours': statistics.mean(holding_times) if holding_times else 0,
            'max_drawdown': max_drawdown,
            'sharpe_ratio': sharpe,
            'expectancy': sum(t.pnl for t in trades) / len(trades) if trades else 0
        }

    def print_analysis(self, sections: List[str] = None):
        """Print comprehensive analysis to console."""
        trades = self.get_closed_trades()

        if not trades:
            print("\n" + "=" * 60)
            print("NO CLOSED TRADES FOUND")
            print("=" * 60)
            print("\nRun paper_trader.py to generate trades first.")
            return

        if sections is None:
            sections = ['overall', 'symbols', 'scores', 'times', 'stops', 'recommendations']

        # Overall Stats
        if 'overall' in sections:
            stats = self.get_overall_stats(trades)
            print("\n" + "=" * 60)
            print("OVERALL PERFORMANCE")
            print("=" * 60)
            print(f"Total Trades:     {stats['total_trades']}")
            print(f"Win Rate:         {stats['win_rate']:.1f}%")
            print(f"Total P&L:        ${stats['total_pnl']:,.2f}")
            print(f"Profit Factor:    {stats['profit_factor']:.2f}")
            print(f"Sharpe Ratio:     {stats['sharpe_ratio']:.2f}")
            print(f"Max Drawdown:     {stats['max_drawdown']:.1f}%")
            print(f"Avg Win:          ${stats['avg_win']:,.2f}")
            print(f"Avg Loss:         ${stats['avg_loss']:,.2f}")
            print(f"Largest Win:      ${stats['largest_win']:,.2f}")
            print(f"Largest Loss:     ${stats['largest_loss']:,.2f}")
            print(f"Avg Holding:      {stats['avg_holding_hours']:.1f} hours")
            print(f"Expectancy:       ${stats['expectancy']:,.2f} per trade")

        # By Symbol
        if 'symbols' in sections:
            symbol_stats = self.analyze_by_symbol(trades)
            print("\n" + "=" * 60)
            print("PERFORMANCE BY SYMBOL")
            print("=" * 60)
            print(f"{'Symbol':<10} {'Trades':>6} {'WR%':>6} {'P&L':>10} {'PF':>6} {'Best Dir':>10}")
            print("-" * 60)
            for s in symbol_stats:
                pf_str = f"{s.profit_factor:.2f}" if s.profit_factor != float('inf') else "inf"
                print(f"{s.symbol:<10} {s.total_trades:>6} {s.win_rate:>5.1f}% ${s.total_pnl:>8,.0f} {pf_str:>6} {s.best_direction:>10}")

        # By Score Range
        if 'scores' in sections:
            score_stats = self.analyze_by_score_range(trades)
            if score_stats:
                print("\n" + "=" * 60)
                print("PERFORMANCE BY SIGNAL SCORE")
                print("=" * 60)
                print(f"{'Range':<15} {'Score':>10} {'Trades':>7} {'WR%':>7} {'Avg P&L':>10} {'PF':>6}")
                print("-" * 60)
                for s in score_stats:
                    pf_str = f"{s.profit_factor:.2f}" if s.profit_factor != float('inf') else "inf"
                    print(f"{s.range_name:<15} {s.min_score:>3}-{s.max_score:<3} {s.total_trades:>7} {s.win_rate:>6.1f}% ${s.avg_pnl:>8,.0f} {pf_str:>6}")

        # By Time
        if 'times' in sections:
            time_stats = self.analyze_by_time(trades)

            if time_stats['day_of_week']:
                print("\n" + "=" * 60)
                print("PERFORMANCE BY DAY OF WEEK")
                print("=" * 60)
                print(f"{'Day':<12} {'Trades':>7} {'Wins':>6} {'WR%':>7} {'Avg P&L':>10}")
                print("-" * 60)
                for t in time_stats['day_of_week']:
                    print(f"{t.period:<12} {t.total_trades:>7} {t.wins:>6} {t.win_rate:>6.1f}% ${t.avg_pnl:>8,.0f}")

            if time_stats['market_session']:
                print("\n" + "-" * 60)
                print("PERFORMANCE BY MARKET SESSION")
                print("-" * 60)
                print(f"{'Session':<15} {'Trades':>7} {'Wins':>6} {'WR%':>7} {'Avg P&L':>10}")
                print("-" * 60)
                for t in sorted(time_stats['market_session'], key=lambda x: x.win_rate, reverse=True):
                    print(f"{t.period:<15} {t.total_trades:>7} {t.wins:>6} {t.win_rate:>6.1f}% ${t.avg_pnl:>8,.0f}")

        # Stop Analysis
        if 'stops' in sections:
            stop_analysis = self.analyze_stops(trades)
            print("\n" + "=" * 60)
            print("STOP LOSS ANALYSIS")
            print("=" * 60)

            print("\nExit Types:")
            for exit_type, data in stop_analysis['exit_types'].items():
                if data['count'] > 0:
                    pnl_key = 'avg_loss' if exit_type == 'stopped_out' else 'avg_profit' if exit_type == 'target_hit' else 'avg_pnl'
                    print(f"  {exit_type:<15}: {data['count']:>4} trades ({data['percent']:>5.1f}%) avg: ${data[pnl_key]:>8,.0f}")

            print("\nTrailing Stops Effectiveness:")
            ts = stop_analysis['trailing_stops']
            print(f"  With trailing:    {ts['with_trailing']['count']:>4} trades, {ts['with_trailing']['win_rate']:>5.1f}% WR, avg: ${ts['with_trailing']['avg_pnl']:>8,.0f}")
            print(f"  Without trailing: {ts['without_trailing']['count']:>4} trades, {ts['without_trailing']['win_rate']:>5.1f}% WR, avg: ${ts['without_trailing']['avg_pnl']:>8,.0f}")
            adv = ts['trailing_advantage']
            adv_str = f"+{adv:.1f}%" if adv > 0 else f"{adv:.1f}%"
            print(f"  Trailing advantage: {adv_str}")

        # Recommendations
        if 'recommendations' in sections:
            recommendations = self.generate_recommendations(trades)
            print("\n" + "=" * 60)
            print("RECOMMENDATIONS")
            print("=" * 60)

            if not recommendations:
                print("\nNo recommendations at this time. Keep trading!")
            else:
                for i, rec in enumerate(recommendations, 1):
                    priority_color = {'HIGH': '!!!', 'MEDIUM': '!!', 'LOW': '!'}
                    print(f"\n{i}. [{rec.priority}] {rec.category}")
                    print(f"   {rec.message}")
                    print(f"   Expected impact: {rec.expected_impact}")

    def export_analysis(self, filepath: str):
        """Export analysis to JSON file."""
        trades = self.get_closed_trades()

        analysis = {
            'generated_at': datetime.now().isoformat(),
            'total_trades': len(trades),
            'overall': self.get_overall_stats(trades),
            'by_symbol': [asdict(s) for s in self.analyze_by_symbol(trades)],
            'by_score': [asdict(s) for s in self.analyze_by_score_range(trades)],
            'by_time': {k: [asdict(t) for t in v] for k, v in self.analyze_by_time(trades).items()},
            'stops': self.analyze_stops(trades),
            'recommendations': [asdict(r) for r in self.generate_recommendations(trades)]
        }

        with open(filepath, 'w') as f:
            json.dump(analysis, f, indent=2, default=str)

        print(f"\nAnalysis exported to {filepath}")


def main():
    parser = argparse.ArgumentParser(
        description='Analyze paper trading performance to find winning patterns'
    )
    parser.add_argument('--symbols', action='store_true', help='Show symbol breakdown only')
    parser.add_argument('--scores', action='store_true', help='Show score range analysis only')
    parser.add_argument('--times', action='store_true', help='Show time analysis only')
    parser.add_argument('--stops', action='store_true', help='Show stop loss analysis only')
    parser.add_argument('--recommendations', action='store_true', help='Show recommendations only')
    parser.add_argument('--export', type=str, metavar='FILE', help='Export analysis to JSON file')
    parser.add_argument('--db', type=str, help='Path to paper trading database')

    args = parser.parse_args()

    try:
        analyzer = PerformanceAnalyzer(db_path=args.db)

        if args.export:
            analyzer.export_analysis(args.export)
            return

        # Determine sections to show
        sections = []
        if args.symbols:
            sections.append('symbols')
        if args.scores:
            sections.append('scores')
        if args.times:
            sections.append('times')
        if args.stops:
            sections.append('stops')
        if args.recommendations:
            sections.append('recommendations')

        # If no specific section requested, show all
        if not sections:
            sections = None
        else:
            # Always include overall for context
            sections = ['overall'] + sections

        analyzer.print_analysis(sections)

    except FileNotFoundError as e:
        print(f"\nError: {e}")
        print("Run paper_trader.py first to create the database.")
    except Exception as e:
        print(f"\nError: {e}")
        raise


if __name__ == '__main__':
    main()
