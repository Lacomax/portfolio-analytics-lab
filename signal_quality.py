#!/usr/bin/env python3
"""
Signal Quality Analyzer
=======================
Analyzes historical signals and their outcomes to identify
which signal characteristics predict success.

Use this to:
1. Find your edge (what signals work best)
2. Filter out low-quality signals
3. Size positions based on signal quality

Usage:
    python signal_quality.py              # Analyze all signals
    python signal_quality.py --by-score   # Win rate by score range
    python signal_quality.py --by-symbol  # Win rate by symbol
    python signal_quality.py --by-quality # Win rate by entry quality
    python signal_quality.py --predict AAPL 45  # Predict outcome for signal
"""

import argparse
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from collections import defaultdict
from dataclasses import dataclass
import json


@dataclass
class SignalQuality:
    """Quality metrics for a signal type."""
    category: str
    value: str
    total_signals: int
    traded: int
    wins: int
    losses: int
    win_rate: float
    avg_pnl: float
    total_pnl: float
    best_trade: float
    worst_trade: float
    expected_value: float  # win_rate * avg_win - (1-win_rate) * avg_loss


class SignalQualityAnalyzer:
    """Analyzes signal quality based on historical outcomes."""

    def __init__(self):
        self.project_dir = Path(__file__).parent
        self.signals_db = self.project_dir / "data" / "signals.db"
        self.paper_db = self.project_dir / "data" / "paper_trading.db"

    def get_signals_with_outcomes(self) -> List[Dict]:
        """Get signals that have been traded with their outcomes."""
        results = []

        if not self.signals_db.exists() or not self.paper_db.exists():
            return results

        try:
            # Get all traded signals
            with sqlite3.connect(self.signals_db) as conn:
                conn.row_factory = sqlite3.Row
                signals = conn.execute("""
                    SELECT * FROM signals
                    WHERE status = 'traded' AND result IS NOT NULL
                    ORDER BY timestamp DESC
                """).fetchall()

                for signal in signals:
                    results.append(dict(signal))

            # Also get outcomes from paper trading
            with sqlite3.connect(self.paper_db) as conn:
                conn.row_factory = sqlite3.Row
                trades = conn.execute("""
                    SELECT * FROM positions
                    WHERE status != 'open'
                      AND signal_score IS NOT NULL
                """).fetchall()

                for trade in trades:
                    t = dict(trade)
                    results.append({
                        'symbol': t.get('symbol'),
                        'score': t.get('signal_score', 0),
                        'direction': 'LONG' if t.get('direction') == 'long' else 'SHORT',
                        'entry_quality': t.get('entry_quality', 'UNKNOWN'),
                        'pnl': t.get('pnl', 0),
                        'won': (t.get('pnl', 0) or 0) > 0,
                        'timestamp': t.get('exit_time')
                    })

        except Exception as e:
            print(f"Error loading data: {e}")

        return results

    def analyze_by_category(
        self,
        outcomes: List[Dict],
        category_key: str,
        value_extractor: callable
    ) -> List[SignalQuality]:
        """Analyze outcomes grouped by a category."""
        groups = defaultdict(list)

        for outcome in outcomes:
            value = value_extractor(outcome)
            if value is not None:
                groups[value].append(outcome)

        results = []

        for value, items in groups.items():
            wins = [i for i in items if i.get('won') or (i.get('pnl', 0) or 0) > 0]
            losses = [i for i in items if not (i.get('won') or (i.get('pnl', 0) or 0) > 0)]

            pnls = [i.get('pnl', 0) or 0 for i in items]
            win_pnls = [i.get('pnl', 0) or 0 for i in wins]
            loss_pnls = [i.get('pnl', 0) or 0 for i in losses]

            win_rate = len(wins) / len(items) * 100 if items else 0
            avg_pnl = sum(pnls) / len(pnls) if pnls else 0
            total_pnl = sum(pnls)

            avg_win = sum(win_pnls) / len(win_pnls) if win_pnls else 0
            avg_loss = abs(sum(loss_pnls) / len(loss_pnls)) if loss_pnls else 0

            # Expected value per trade
            if items:
                ev = (win_rate / 100) * avg_win - (1 - win_rate / 100) * avg_loss
            else:
                ev = 0

            results.append(SignalQuality(
                category=category_key,
                value=str(value),
                total_signals=len(items),
                traded=len(items),
                wins=len(wins),
                losses=len(losses),
                win_rate=win_rate,
                avg_pnl=avg_pnl,
                total_pnl=total_pnl,
                best_trade=max(pnls) if pnls else 0,
                worst_trade=min(pnls) if pnls else 0,
                expected_value=ev
            ))

        # Sort by expected value
        results.sort(key=lambda x: x.expected_value, reverse=True)

        return results

    def analyze_by_score_range(self, outcomes: List[Dict]) -> List[SignalQuality]:
        """Analyze by signal score ranges."""
        def get_range(outcome):
            score = abs(outcome.get('score', 0) or 0)
            if score >= 70:
                return "70-100 (Very Strong)"
            elif score >= 50:
                return "50-69 (Strong)"
            elif score >= 40:
                return "40-49 (Moderate)"
            elif score >= 25:
                return "25-39 (Weak)"
            else:
                return "0-24 (Very Weak)"

        return self.analyze_by_category(outcomes, "score_range", get_range)

    def analyze_by_symbol(self, outcomes: List[Dict]) -> List[SignalQuality]:
        """Analyze by symbol."""
        return self.analyze_by_category(
            outcomes, "symbol",
            lambda o: o.get('symbol')
        )

    def analyze_by_direction(self, outcomes: List[Dict]) -> List[SignalQuality]:
        """Analyze by direction."""
        def get_direction(outcome):
            score = outcome.get('score', 0) or 0
            direction = outcome.get('direction', '')
            if score > 0 or direction == 'LONG':
                return 'LONG'
            elif score < 0 or direction == 'SHORT':
                return 'SHORT'
            return 'NEUTRAL'

        return self.analyze_by_category(outcomes, "direction", get_direction)

    def analyze_by_quality(self, outcomes: List[Dict]) -> List[SignalQuality]:
        """Analyze by entry quality."""
        return self.analyze_by_category(
            outcomes, "entry_quality",
            lambda o: o.get('entry_quality', 'UNKNOWN')
        )

    def predict_outcome(
        self,
        symbol: str,
        score: float,
        entry_quality: str = "GOOD"
    ) -> Dict:
        """Predict expected outcome for a new signal."""
        outcomes = self.get_signals_with_outcomes()

        if not outcomes:
            return {
                'prediction': 'INSUFFICIENT_DATA',
                'confidence': 0,
                'expected_pnl': 0
            }

        # Find similar signals
        score_range = self._get_score_range(abs(score))

        similar = [
            o for o in outcomes
            if self._get_score_range(abs(o.get('score', 0) or 0)) == score_range
        ]

        if not similar:
            similar = outcomes  # Use all if no similar found

        # Calculate metrics
        wins = [o for o in similar if o.get('won') or (o.get('pnl', 0) or 0) > 0]
        win_rate = len(wins) / len(similar) * 100 if similar else 0

        pnls = [o.get('pnl', 0) or 0 for o in similar]
        avg_pnl = sum(pnls) / len(pnls) if pnls else 0

        # Adjust for symbol history
        symbol_outcomes = [o for o in outcomes if o.get('symbol') == symbol]
        if symbol_outcomes:
            symbol_wins = [o for o in symbol_outcomes if o.get('won') or (o.get('pnl', 0) or 0) > 0]
            symbol_win_rate = len(symbol_wins) / len(symbol_outcomes) * 100
            # Blend with overall
            win_rate = (win_rate + symbol_win_rate) / 2

        # Prediction
        if win_rate >= 65:
            prediction = "FAVORABLE"
            confidence = min(90, win_rate)
        elif win_rate >= 50:
            prediction = "NEUTRAL"
            confidence = 50 + (win_rate - 50)
        else:
            prediction = "UNFAVORABLE"
            confidence = 50 - (50 - win_rate)

        return {
            'symbol': symbol,
            'score': score,
            'prediction': prediction,
            'confidence': confidence,
            'historical_win_rate': win_rate,
            'expected_pnl': avg_pnl,
            'sample_size': len(similar),
            'recommendation': self._get_recommendation(prediction, confidence, score)
        }

    def _get_score_range(self, score: float) -> str:
        """Get score range category."""
        if score >= 70:
            return "very_strong"
        elif score >= 50:
            return "strong"
        elif score >= 40:
            return "moderate"
        elif score >= 25:
            return "weak"
        return "very_weak"

    def _get_recommendation(
        self,
        prediction: str,
        confidence: float,
        score: float
    ) -> str:
        """Get trading recommendation."""
        if prediction == "FAVORABLE" and confidence >= 70:
            return "TRADE with full position size"
        elif prediction == "FAVORABLE":
            return "TRADE with reduced position size"
        elif prediction == "NEUTRAL" and abs(score) >= 50:
            return "TRADE with small position size"
        elif prediction == "NEUTRAL":
            return "SKIP or paper trade only"
        else:
            return "AVOID this setup"

    def print_analysis(
        self,
        results: List[SignalQuality],
        title: str
    ):
        """Print analysis results."""
        print("\n" + "=" * 80)
        print(f"  SIGNAL QUALITY ANALYSIS: {title}")
        print("=" * 80)

        if not results:
            print("\n  No data available")
            return

        print(f"\n  {'Category':<20} {'Trades':>7} {'Win%':>7} {'Avg P&L':>10} "
              f"{'Total':>12} {'EV/Trade':>10}")
        print("-" * 80)

        for r in results:
            ev_indicator = "+" if r.expected_value > 0 else ""
            print(f"  {r.value:<20} {r.traded:>7} {r.win_rate:>6.1f}% "
                  f"${r.avg_pnl:>9.2f} ${r.total_pnl:>11.2f} "
                  f"{ev_indicator}${r.expected_value:>9.2f}")

        print("-" * 80)

        # Best and worst
        if results:
            best = max(results, key=lambda x: x.expected_value)
            worst = min(results, key=lambda x: x.expected_value)

            print(f"\n  Best:  {best.value} (EV: ${best.expected_value:.2f}/trade)")
            print(f"  Worst: {worst.value} (EV: ${worst.expected_value:.2f}/trade)")

        print("=" * 80)

    def print_recommendations(self, outcomes: List[Dict]):
        """Print actionable recommendations."""
        print("\n" + "=" * 80)
        print("  RECOMMENDATIONS FOR IMPROVING WIN RATE")
        print("=" * 80)

        score_analysis = self.analyze_by_score_range(outcomes)
        symbol_analysis = self.analyze_by_symbol(outcomes)
        direction_analysis = self.analyze_by_direction(outcomes)

        recommendations = []

        # Score recommendations
        profitable_scores = [s for s in score_analysis if s.expected_value > 0]
        if profitable_scores:
            best_score = profitable_scores[0]
            recommendations.append(
                f"Focus on {best_score.value} signals (EV: ${best_score.expected_value:.2f})"
            )

        unprofitable_scores = [s for s in score_analysis if s.expected_value < 0]
        if unprofitable_scores:
            worst_score = unprofitable_scores[-1]
            recommendations.append(
                f"Avoid {worst_score.value} signals (losing ${abs(worst_score.expected_value):.2f}/trade)"
            )

        # Symbol recommendations
        if symbol_analysis:
            profitable_symbols = [s for s in symbol_analysis
                                  if s.expected_value > 0 and s.traded >= 3]
            if profitable_symbols:
                best_symbols = [s.value for s in profitable_symbols[:3]]
                recommendations.append(
                    f"Best symbols: {', '.join(best_symbols)}"
                )

            losing_symbols = [s for s in symbol_analysis
                              if s.expected_value < -10 and s.traded >= 3]
            if losing_symbols:
                worst_symbols = [s.value for s in losing_symbols[:3]]
                recommendations.append(
                    f"Consider removing: {', '.join(worst_symbols)}"
                )

        # Direction recommendations
        for d in direction_analysis:
            if d.traded >= 5:
                if d.expected_value > 10:
                    recommendations.append(
                        f"{d.value} trades are profitable (EV: ${d.expected_value:.2f})"
                    )
                elif d.expected_value < -10:
                    recommendations.append(
                        f"Consider reducing {d.value} trades (losing ${abs(d.expected_value):.2f}/trade)"
                    )

        # Print recommendations
        if recommendations:
            for i, rec in enumerate(recommendations, 1):
                print(f"\n  {i}. {rec}")
        else:
            print("\n  Not enough data for recommendations. Keep trading!")

        print("\n" + "=" * 80)


def main():
    parser = argparse.ArgumentParser(description='Signal quality analysis')
    parser.add_argument('--by-score', action='store_true',
                        help='Analyze by score range')
    parser.add_argument('--by-symbol', action='store_true',
                        help='Analyze by symbol')
    parser.add_argument('--by-quality', action='store_true',
                        help='Analyze by entry quality')
    parser.add_argument('--by-direction', action='store_true',
                        help='Analyze by direction')
    parser.add_argument('--recommend', '-r', action='store_true',
                        help='Show recommendations')
    parser.add_argument('--predict', nargs=2, metavar=('SYMBOL', 'SCORE'),
                        help='Predict outcome for a signal')
    parser.add_argument('--json', '-j', action='store_true',
                        help='Output as JSON')

    args = parser.parse_args()

    analyzer = SignalQualityAnalyzer()
    outcomes = analyzer.get_signals_with_outcomes()

    if not outcomes:
        print("\nNo historical data found.")
        print("Trade some signals first to build history.")
        print("\nStart with:")
        print("  python paper_trader.py --auto")
        return

    print(f"\nAnalyzing {len(outcomes)} historical outcomes...")

    if args.predict:
        symbol, score = args.predict
        prediction = analyzer.predict_outcome(symbol, float(score))

        if args.json:
            print(json.dumps(prediction, indent=2))
        else:
            print("\n" + "=" * 60)
            print(f"  PREDICTION: {symbol} (Score: {score})")
            print("=" * 60)
            print(f"\n  Prediction:     {prediction['prediction']}")
            print(f"  Confidence:     {prediction['confidence']:.1f}%")
            print(f"  Historical Win: {prediction['historical_win_rate']:.1f}%")
            print(f"  Expected P&L:   ${prediction['expected_pnl']:.2f}")
            print(f"  Sample Size:    {prediction['sample_size']}")
            print(f"\n  Recommendation: {prediction['recommendation']}")
            print("=" * 60)
        return

    if args.by_score:
        results = analyzer.analyze_by_score_range(outcomes)
        analyzer.print_analysis(results, "By Score Range")

    if args.by_symbol:
        results = analyzer.analyze_by_symbol(outcomes)
        analyzer.print_analysis(results, "By Symbol")

    if args.by_quality:
        results = analyzer.analyze_by_quality(outcomes)
        analyzer.print_analysis(results, "By Entry Quality")

    if args.by_direction:
        results = analyzer.analyze_by_direction(outcomes)
        analyzer.print_analysis(results, "By Direction")

    if args.recommend:
        analyzer.print_recommendations(outcomes)

    # Default: show all
    if not any([args.by_score, args.by_symbol, args.by_quality,
                args.by_direction, args.recommend]):
        results = analyzer.analyze_by_score_range(outcomes)
        analyzer.print_analysis(results, "By Score Range")
        analyzer.print_recommendations(outcomes)


if __name__ == '__main__':
    main()
