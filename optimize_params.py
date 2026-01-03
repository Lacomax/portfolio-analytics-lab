#!/usr/bin/env python3
"""
Parameter Optimizer
===================
Finds optimal trading parameters by simulating different configurations
on historical signals.

Tests combinations of:
- Minimum score thresholds (40, 45, 50, 55, 60)
- Quality filters (EXCELLENT only, GOOD+, FAIR+)
- Direction filters (LONG only, SHORT only, BOTH)

Reports expected performance for each combination to help find the sweet spot
between trade frequency and win rate.

Usage:
    python optimize_params.py                    # Full optimization
    python optimize_params.py --quick            # Fast mode (fewer combinations)
    python optimize_params.py --symbol SPY       # Optimize for specific symbol
    python optimize_params.py --export           # Export results to JSON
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
class SimulationResult:
    """Result of simulating a parameter combination."""
    min_score: int
    quality_filter: str
    direction_filter: str
    total_signals: int
    simulated_trades: int
    estimated_wins: int
    estimated_losses: int
    win_rate: float
    avg_score: float
    avg_rr: float  # Average risk/reward
    expected_edge: float  # Win% * AvgWin - Loss% * AvgLoss
    signals_per_day: float
    recommendation: str


class ParameterOptimizer:
    """Optimizes trading parameters based on historical signals."""

    def __init__(self, signals_db_path: str = None, paper_db_path: str = None):
        if signals_db_path is None:
            signals_db_path = Path(__file__).parent / "data" / "signals.db"
        if paper_db_path is None:
            paper_db_path = Path(__file__).parent / "data" / "paper_trading.db"

        self.signals_db_path = Path(signals_db_path)
        self.paper_db_path = Path(paper_db_path)

        if not self.signals_db_path.exists():
            raise FileNotFoundError(f"Signals database not found: {self.signals_db_path}")

    def get_all_signals(self, symbol: str = None, days: int = 30) -> List[Dict]:
        """Get all signals from the database."""
        with sqlite3.connect(self.signals_db_path) as conn:
            conn.row_factory = sqlite3.Row

            cutoff = (datetime.now() - timedelta(days=days)).isoformat()

            if symbol:
                query = """
                    SELECT * FROM signals
                    WHERE timestamp > ? AND symbol = ?
                    ORDER BY timestamp DESC
                """
                rows = conn.execute(query, (cutoff, symbol)).fetchall()
            else:
                query = """
                    SELECT * FROM signals
                    WHERE timestamp > ?
                    ORDER BY timestamp DESC
                """
                rows = conn.execute(query, (cutoff,)).fetchall()

            return [dict(row) for row in rows]

    def get_trade_results(self) -> Dict[int, Dict]:
        """Get actual trade results from paper trading database."""
        if not self.paper_db_path.exists():
            return {}

        results = {}
        try:
            with sqlite3.connect(self.paper_db_path) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT signal_id, pnl, pnl_percent, status
                    FROM positions
                    WHERE signal_id IS NOT NULL AND status != 'open'
                """).fetchall()

                for row in rows:
                    results[row['signal_id']] = {
                        'pnl': row['pnl'],
                        'pnl_percent': row['pnl_percent'],
                        'status': row['status']
                    }
        except (KeyError, TypeError, Exception):
            pass

        return results

    def estimate_win_probability(self, signal: Dict, trade_results: Dict) -> float:
        """
        Estimate win probability for a signal.

        Uses actual results if available, otherwise estimates based on:
        - Score (higher = better)
        - Quality (EXCELLENT > GOOD > FAIR)
        - Risk/Reward ratio
        """
        signal_id = signal.get('id')

        # If we have actual results, use them
        if signal_id in trade_results:
            return 1.0 if trade_results[signal_id]['pnl'] > 0 else 0.0

        # Otherwise, estimate based on signal quality
        score = abs(signal.get('score', 0))
        quality = signal.get('entry_quality', 'FAIR')
        rr = signal.get('risk_reward', 1.0)

        # Base probability from score (40-100 maps to 45%-75%)
        base_prob = 0.45 + (score - 40) / 200  # 0.45 at 40, 0.75 at 100

        # Quality adjustment
        quality_adj = {
            'EXCELLENT': 0.10,
            'GOOD': 0.05,
            'FAIR': 0.00,
            'POOR': -0.10
        }.get(quality, 0)

        # R:R adjustment (higher R:R slightly lower win rate but better expected value)
        rr_adj = -0.02 * (rr - 1.5)  # Slight penalty for very high R:R

        prob = base_prob + quality_adj + rr_adj
        return max(0.30, min(0.85, prob))  # Clamp to reasonable range

    def simulate_params(
        self,
        signals: List[Dict],
        trade_results: Dict,
        min_score: int,
        quality_filter: str,
        direction_filter: str
    ) -> SimulationResult:
        """Simulate trading with given parameters."""
        quality_levels = {
            'EXCELLENT': ['EXCELLENT'],
            'GOOD+': ['EXCELLENT', 'GOOD'],
            'FAIR+': ['EXCELLENT', 'GOOD', 'FAIR'],
            'ALL': ['EXCELLENT', 'GOOD', 'FAIR', 'POOR']
        }

        allowed_qualities = quality_levels.get(quality_filter, ['EXCELLENT', 'GOOD'])

        # Filter signals
        filtered = []
        for signal in signals:
            score = abs(signal.get('score', 0))
            quality = signal.get('entry_quality', 'FAIR')
            direction = signal.get('direction', '')

            # Score filter
            if score < min_score:
                continue

            # Quality filter
            if quality not in allowed_qualities:
                continue

            # Direction filter
            if direction_filter == 'LONG' and 'LONG' not in direction:
                continue
            if direction_filter == 'SHORT' and 'SHORT' not in direction:
                continue

            filtered.append(signal)

        if not filtered:
            return SimulationResult(
                min_score=min_score,
                quality_filter=quality_filter,
                direction_filter=direction_filter,
                total_signals=len(signals),
                simulated_trades=0,
                estimated_wins=0,
                estimated_losses=0,
                win_rate=0,
                avg_score=0,
                avg_rr=0,
                expected_edge=0,
                signals_per_day=0,
                recommendation="NO_TRADES"
            )

        # Calculate metrics
        wins = 0
        losses = 0
        total_score = 0
        total_rr = 0
        win_amounts = []
        loss_amounts = []

        for signal in filtered:
            win_prob = self.estimate_win_probability(signal, trade_results)
            rr = signal.get('risk_reward', 1.5)
            score = abs(signal.get('score', 0))

            total_score += score
            total_rr += rr

            # Simulate outcome
            if win_prob > 0.5:  # Likely win
                wins += 1
                # Assume target hit = 1.5x risk on average
                win_amounts.append(rr)
            else:
                losses += 1
                loss_amounts.append(1.0)  # Lose 1x risk

        total = len(filtered)
        win_rate = wins / total * 100 if total > 0 else 0
        avg_score = total_score / total if total > 0 else 0
        avg_rr = total_rr / total if total > 0 else 0

        # Calculate expected edge (expectancy per trade)
        avg_win = sum(win_amounts) / len(win_amounts) if win_amounts else 0
        avg_loss = sum(loss_amounts) / len(loss_amounts) if loss_amounts else 0
        expected_edge = (win_rate/100 * avg_win) - ((100-win_rate)/100 * avg_loss)

        # Calculate signals per day
        if signals:
            first_date = datetime.fromisoformat(signals[-1]['timestamp'].replace('Z', ''))
            last_date = datetime.fromisoformat(signals[0]['timestamp'].replace('Z', ''))
            days = max((last_date - first_date).days, 1)
            signals_per_day = len(filtered) / days
        else:
            signals_per_day = 0

        # Generate recommendation
        if expected_edge > 0.3 and win_rate > 60:
            recommendation = "EXCELLENT"
        elif expected_edge > 0.15 and win_rate > 55:
            recommendation = "GOOD"
        elif expected_edge > 0 and win_rate > 50:
            recommendation = "MARGINAL"
        else:
            recommendation = "AVOID"

        return SimulationResult(
            min_score=min_score,
            quality_filter=quality_filter,
            direction_filter=direction_filter,
            total_signals=len(signals),
            simulated_trades=total,
            estimated_wins=wins,
            estimated_losses=losses,
            win_rate=win_rate,
            avg_score=avg_score,
            avg_rr=avg_rr,
            expected_edge=expected_edge,
            signals_per_day=signals_per_day,
            recommendation=recommendation
        )

    def optimize(
        self,
        symbol: str = None,
        days: int = 30,
        quick: bool = False
    ) -> List[SimulationResult]:
        """Run optimization across parameter combinations."""
        signals = self.get_all_signals(symbol=symbol, days=days)
        trade_results = self.get_trade_results()

        if not signals:
            print(f"No signals found for the last {days} days")
            return []

        print(f"\nAnalyzing {len(signals)} signals from last {days} days...")
        if symbol:
            print(f"Symbol: {symbol}")

        # Define parameter ranges
        if quick:
            score_thresholds = [40, 50, 60]
            quality_filters = ['GOOD+', 'FAIR+']
            direction_filters = ['BOTH']
        else:
            score_thresholds = [40, 45, 50, 55, 60, 65, 70]
            quality_filters = ['EXCELLENT', 'GOOD+', 'FAIR+']
            direction_filters = ['BOTH', 'LONG', 'SHORT']

        results = []
        total_combos = len(score_thresholds) * len(quality_filters) * len(direction_filters)
        current = 0

        for min_score in score_thresholds:
            for quality in quality_filters:
                for direction in direction_filters:
                    current += 1
                    result = self.simulate_params(
                        signals, trade_results,
                        min_score, quality, direction
                    )
                    results.append(result)

        # Sort by expected edge
        results.sort(key=lambda x: x.expected_edge, reverse=True)

        return results

    def print_results(self, results: List[SimulationResult]):
        """Print optimization results."""
        if not results:
            print("\nNo results to display.")
            return

        print("\n" + "=" * 90)
        print("PARAMETER OPTIMIZATION RESULTS")
        print("=" * 90)

        # Best configurations
        print("\nTOP 5 CONFIGURATIONS (by expected edge):\n")
        print(f"{'Score':>6} {'Quality':>10} {'Dir':>7} {'Trades':>7} {'WR%':>6} {'Edge':>6} {'Sig/Day':>8} {'Rec':>10}")
        print("-" * 90)

        for i, r in enumerate(results[:10]):
            if r.simulated_trades == 0:
                continue
            print(f"{r.min_score:>6} {r.quality_filter:>10} {r.direction_filter:>7} "
                  f"{r.simulated_trades:>7} {r.win_rate:>5.1f}% {r.expected_edge:>+5.2f} "
                  f"{r.signals_per_day:>7.1f} {r.recommendation:>10}")

        # Find sweet spots
        print("\n" + "-" * 90)
        print("ANALYSIS:\n")

        # Best overall
        best = results[0] if results else None
        if best and best.simulated_trades > 0:
            print(f"  BEST CONFIG: Score >= {best.min_score}, Quality = {best.quality_filter}, "
                  f"Direction = {best.direction_filter}")
            print(f"    Expected Win Rate: {best.win_rate:.1f}%")
            print(f"    Expected Edge: {best.expected_edge:+.2f} per trade")
            print(f"    Signals per Day: {best.signals_per_day:.1f}")

        # Best for frequency (at least 5 trades/day)
        high_freq = [r for r in results if r.signals_per_day >= 5 and r.expected_edge > 0]
        if high_freq:
            best_hf = max(high_freq, key=lambda x: x.expected_edge)
            print(f"\n  BEST HIGH-FREQUENCY: Score >= {best_hf.min_score}, Quality = {best_hf.quality_filter}")
            print(f"    Win Rate: {best_hf.win_rate:.1f}% | Edge: {best_hf.expected_edge:+.2f} | "
                  f"Signals/Day: {best_hf.signals_per_day:.1f}")

        # Best for selectivity (fewer than 2 trades/day)
        low_freq = [r for r in results if r.signals_per_day < 2 and r.simulated_trades > 5]
        if low_freq:
            best_lf = max(low_freq, key=lambda x: x.win_rate)
            print(f"\n  BEST SELECTIVE: Score >= {best_lf.min_score}, Quality = {best_lf.quality_filter}")
            print(f"    Win Rate: {best_lf.win_rate:.1f}% | Edge: {best_lf.expected_edge:+.2f} | "
                  f"Signals/Day: {best_lf.signals_per_day:.1f}")

        # Direction analysis
        long_results = [r for r in results if r.direction_filter == 'LONG' and r.simulated_trades > 0]
        short_results = [r for r in results if r.direction_filter == 'SHORT' and r.simulated_trades > 0]

        if long_results and short_results:
            best_long = max(long_results, key=lambda x: x.expected_edge)
            best_short = max(short_results, key=lambda x: x.expected_edge)

            if abs(best_long.expected_edge - best_short.expected_edge) > 0.1:
                better = 'LONG' if best_long.expected_edge > best_short.expected_edge else 'SHORT'
                print(f"\n  DIRECTION BIAS: {better} trades show better edge")
                print(f"    LONG best edge: {best_long.expected_edge:+.2f}")
                print(f"    SHORT best edge: {best_short.expected_edge:+.2f}")

        # Recommendations
        print("\n" + "-" * 90)
        print("RECOMMENDATIONS:\n")

        if best and best.expected_edge > 0.2:
            print(f"  1. Use minimum score of {best.min_score} for best edge")
            print(f"  2. Filter for {best.quality_filter} quality signals")
            if best.direction_filter != 'BOTH':
                print(f"  3. Focus on {best.direction_filter} trades only")
            print(f"\n  Expected results: {best.win_rate:.0f}% win rate with {best.signals_per_day:.1f} trades/day")
        else:
            print("  Current signals may not have positive edge.")
            print("  Consider:")
            print("    - Raising minimum score threshold")
            print("    - Filtering for EXCELLENT quality only")
            print("    - Waiting for better market conditions")

        print("\n" + "=" * 90)

    def export_results(self, results: List[SimulationResult], filepath: str):
        """Export results to JSON."""
        data = {
            'generated_at': datetime.now().isoformat(),
            'results': [asdict(r) for r in results]
        }

        with open(filepath, 'w') as f:
            json.dump(data, f, indent=2)

        print(f"\nResults exported to {filepath}")


def main():
    parser = argparse.ArgumentParser(
        description='Optimize trading parameters based on historical signals'
    )
    parser.add_argument('--symbol', '-s', type=str,
                        help='Optimize for specific symbol only')
    parser.add_argument('--days', '-d', type=int, default=30,
                        help='Days of history to analyze (default: 30)')
    parser.add_argument('--quick', '-q', action='store_true',
                        help='Quick mode with fewer parameter combinations')
    parser.add_argument('--export', '-e', type=str, metavar='FILE',
                        help='Export results to JSON file')

    args = parser.parse_args()

    try:
        optimizer = ParameterOptimizer()
        results = optimizer.optimize(
            symbol=args.symbol,
            days=args.days,
            quick=args.quick
        )

        optimizer.print_results(results)

        if args.export:
            optimizer.export_results(results, args.export)

    except FileNotFoundError as e:
        print(f"\nError: {e}")
        print("Run the daemon first to generate signals.")
    except Exception as e:
        print(f"\nError: {e}")
        raise


if __name__ == '__main__':
    main()
