#!/usr/bin/env python3
"""
Adaptive Signal Filter
======================
Learns from recent trading outcomes to filter signals more effectively.
Instead of fixed thresholds, it adapts to current market conditions.

How it works:
1. Analyzes last N days of signals and outcomes
2. Identifies which signal characteristics predict success
3. Builds a scoring model based on recent patterns
4. Applies learned filters to new signals
5. Updates continuously as new data comes in

This gives you an edge by:
- Focusing on what's working NOW
- Avoiding setups that recently failed
- Adapting to changing market conditions

Usage:
    python adaptive_filter.py                    # Show current filters
    python adaptive_filter.py --train            # Train on recent data
    python adaptive_filter.py --score AAPL 45    # Score a specific signal
    python adaptive_filter.py --apply            # Apply to pending signals
"""

import argparse
import sqlite3
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from collections import defaultdict
from dataclasses import dataclass, field, asdict
import math


@dataclass
class AdaptiveFilter:
    """Learned filter parameters."""
    min_score: float = 40.0
    preferred_direction: str = "BOTH"  # LONG, SHORT, BOTH
    best_symbols: List[str] = field(default_factory=list)
    avoid_symbols: List[str] = field(default_factory=list)
    best_hours: List[int] = field(default_factory=list)
    avoid_hours: List[int] = field(default_factory=list)
    min_quality: str = "FAIR"
    score_multipliers: Dict[str, float] = field(default_factory=dict)
    confidence: float = 0.0
    last_updated: str = ""
    sample_size: int = 0


@dataclass
class SignalScore:
    """Score for a signal based on adaptive filters."""
    symbol: str
    raw_score: float
    adjusted_score: float
    pass_filter: bool
    reasons: List[str]
    recommendation: str
    confidence: float


class AdaptiveSignalFilter:
    """Learns and applies adaptive signal filters."""

    def __init__(self, lookback_days: int = 30):
        self.lookback_days = lookback_days
        self.project_dir = Path(__file__).parent
        self.paper_db = self.project_dir / "data" / "paper_trading.db"
        self.signals_db = self.project_dir / "data" / "signals.db"
        self.filter_file = self.project_dir / "data" / "adaptive_filter.json"

        self.filter = self.load_filter()

    def load_filter(self) -> AdaptiveFilter:
        """Load saved filter or create new one."""
        if self.filter_file.exists():
            try:
                with open(self.filter_file) as f:
                    data = json.load(f)
                    return AdaptiveFilter(**data)
            except Exception:
                pass
        return AdaptiveFilter()

    def save_filter(self):
        """Save filter to file."""
        self.filter_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.filter_file, 'w') as f:
            json.dump(asdict(self.filter), f, indent=2)

    def get_training_data(self) -> List[Dict]:
        """Get recent signals with outcomes for training."""
        data = []
        cutoff = (datetime.now() - timedelta(days=self.lookback_days)).isoformat()

        # Get from paper trading
        if self.paper_db.exists():
            try:
                with sqlite3.connect(self.paper_db) as conn:
                    conn.row_factory = sqlite3.Row
                    rows = conn.execute("""
                        SELECT * FROM positions
                        WHERE status != 'open'
                          AND entry_time > ?
                    """, (cutoff,)).fetchall()

                    for row in rows:
                        r = dict(row)
                        pnl = r.get('pnl', 0) or 0
                        score = r.get('signal_score', 0) or 0

                        # Extract hour from entry time
                        entry_time = r.get('entry_time', '')
                        hour = None
                        if entry_time and 'T' in entry_time:
                            try:
                                hour = int(entry_time.split('T')[1][:2])
                            except (ValueError, IndexError):
                                pass

                        data.append({
                            'symbol': r.get('symbol', ''),
                            'score': score,
                            'direction': r.get('direction', 'long'),
                            'entry_quality': r.get('entry_quality', 'UNKNOWN'),
                            'hour': hour,
                            'pnl': pnl,
                            'won': pnl > 0,
                            'pnl_pct': (pnl / (r.get('entry_price', 1) * r.get('shares', 1))) * 100
                                       if r.get('entry_price') and r.get('shares') else 0
                        })

            except Exception as e:
                print(f"Error loading training data: {e}")

        return data

    def train(self) -> AdaptiveFilter:
        """Train the adaptive filter on recent data."""
        data = self.get_training_data()

        if len(data) < 10:
            print(f"Insufficient data ({len(data)} trades). Need at least 10.")
            return self.filter

        print(f"Training on {len(data)} trades from last {self.lookback_days} days...")

        # Calculate overall stats
        wins = [d for d in data if d['won']]
        losses = [d for d in data if not d['won']]
        overall_win_rate = len(wins) / len(data) * 100

        print(f"Overall win rate: {overall_win_rate:.1f}%")

        # Find optimal minimum score
        score_ranges = [
            (25, 35), (35, 45), (45, 55), (55, 65), (65, 100)
        ]

        best_score_threshold = 40
        best_edge = 0

        for low, high in score_ranges:
            subset = [d for d in data if low <= abs(d['score']) < high]
            if len(subset) >= 5:
                wr = len([d for d in subset if d['won']]) / len(subset) * 100
                avg_pnl = sum(d['pnl'] for d in subset) / len(subset)
                edge = (wr - 50) * avg_pnl  # Simple edge calculation

                if edge > best_edge:
                    best_edge = edge
                    best_score_threshold = low

        self.filter.min_score = best_score_threshold
        print(f"Optimal min score: {best_score_threshold}")

        # Find best/worst symbols
        symbol_stats = defaultdict(lambda: {'wins': 0, 'losses': 0, 'pnl': 0})
        for d in data:
            symbol = d['symbol']
            symbol_stats[symbol]['pnl'] += d['pnl']
            if d['won']:
                symbol_stats[symbol]['wins'] += 1
            else:
                symbol_stats[symbol]['losses'] += 1

        # Best symbols (positive expected value)
        self.filter.best_symbols = []
        self.filter.avoid_symbols = []

        for symbol, stats in symbol_stats.items():
            total = stats['wins'] + stats['losses']
            if total >= 3:
                win_rate = stats['wins'] / total * 100
                avg_pnl = stats['pnl'] / total

                if win_rate >= 55 and avg_pnl > 0:
                    self.filter.best_symbols.append(symbol)
                elif win_rate <= 40 or avg_pnl < -50:
                    self.filter.avoid_symbols.append(symbol)

        print(f"Best symbols: {self.filter.best_symbols}")
        print(f"Avoid symbols: {self.filter.avoid_symbols}")

        # Find best/worst hours
        hour_stats = defaultdict(lambda: {'wins': 0, 'losses': 0, 'pnl': 0})
        for d in data:
            hour = d.get('hour')
            if hour is not None:
                hour_stats[hour]['pnl'] += d['pnl']
                if d['won']:
                    hour_stats[hour]['wins'] += 1
                else:
                    hour_stats[hour]['losses'] += 1

        self.filter.best_hours = []
        self.filter.avoid_hours = []

        for hour, stats in hour_stats.items():
            total = stats['wins'] + stats['losses']
            if total >= 3:
                win_rate = stats['wins'] / total * 100
                if win_rate >= 60:
                    self.filter.best_hours.append(hour)
                elif win_rate <= 40:
                    self.filter.avoid_hours.append(hour)

        print(f"Best hours: {self.filter.best_hours}")
        print(f"Avoid hours: {self.filter.avoid_hours}")

        # Direction analysis
        long_trades = [d for d in data if d['direction'] == 'long']
        short_trades = [d for d in data if d['direction'] == 'short']

        if long_trades and short_trades:
            long_wr = len([d for d in long_trades if d['won']]) / len(long_trades) * 100
            short_wr = len([d for d in short_trades if d['won']]) / len(short_trades) * 100

            if long_wr > short_wr + 15:
                self.filter.preferred_direction = "LONG"
            elif short_wr > long_wr + 15:
                self.filter.preferred_direction = "SHORT"
            else:
                self.filter.preferred_direction = "BOTH"

            print(f"Long win rate: {long_wr:.1f}%, Short win rate: {short_wr:.1f}%")
            print(f"Preferred direction: {self.filter.preferred_direction}")

        # Calculate score multipliers for symbols
        self.filter.score_multipliers = {}
        for symbol, stats in symbol_stats.items():
            total = stats['wins'] + stats['losses']
            if total >= 5:
                win_rate = stats['wins'] / total
                # Multiplier based on how much better/worse than average
                multiplier = win_rate / (overall_win_rate / 100) if overall_win_rate > 0 else 1
                multiplier = max(0.5, min(1.5, multiplier))  # Clamp
                if abs(multiplier - 1.0) > 0.1:  # Only store if significant
                    self.filter.score_multipliers[symbol] = round(multiplier, 2)

        # Set metadata
        self.filter.confidence = min(95, 50 + len(data))  # More data = more confidence
        self.filter.last_updated = datetime.now().isoformat()
        self.filter.sample_size = len(data)

        # Save
        self.save_filter()

        return self.filter

    def score_signal(
        self,
        symbol: str,
        raw_score: float,
        entry_quality: str = "GOOD",
        hour: Optional[int] = None
    ) -> SignalScore:
        """Score a signal using the adaptive filter."""
        reasons = []
        adjusted_score = raw_score
        pass_filter = True

        # Apply score threshold
        if abs(raw_score) < self.filter.min_score:
            pass_filter = False
            reasons.append(f"Score {raw_score:.0f} below threshold {self.filter.min_score:.0f}")

        # Apply symbol multiplier
        if symbol in self.filter.score_multipliers:
            multiplier = self.filter.score_multipliers[symbol]
            adjusted_score = raw_score * multiplier
            if multiplier > 1:
                reasons.append(f"Symbol boost: x{multiplier:.2f}")
            else:
                reasons.append(f"Symbol penalty: x{multiplier:.2f}")

        # Check best/avoid symbols
        if symbol in self.filter.best_symbols:
            adjusted_score *= 1.1
            reasons.append("Preferred symbol")
        elif symbol in self.filter.avoid_symbols:
            adjusted_score *= 0.7
            reasons.append("Avoid symbol (poor history)")
            pass_filter = False

        # Check direction preference
        direction = "LONG" if raw_score > 0 else "SHORT"
        if self.filter.preferred_direction != "BOTH":
            if direction != self.filter.preferred_direction:
                adjusted_score *= 0.8
                reasons.append(f"Non-preferred direction (prefer {self.filter.preferred_direction})")

        # Check hours
        if hour is not None:
            if hour in self.filter.best_hours:
                adjusted_score *= 1.1
                reasons.append(f"Preferred hour ({hour}:00)")
            elif hour in self.filter.avoid_hours:
                adjusted_score *= 0.8
                reasons.append(f"Avoid hour ({hour}:00)")
                pass_filter = False

        # Determine recommendation
        if pass_filter and abs(adjusted_score) >= 50:
            recommendation = "TRADE"
        elif pass_filter and abs(adjusted_score) >= 40:
            recommendation = "CONSIDER"
        elif pass_filter:
            recommendation = "WEAK"
        else:
            recommendation = "SKIP"

        return SignalScore(
            symbol=symbol,
            raw_score=raw_score,
            adjusted_score=adjusted_score,
            pass_filter=pass_filter,
            reasons=reasons,
            recommendation=recommendation,
            confidence=self.filter.confidence
        )

    def apply_to_pending_signals(self) -> List[SignalScore]:
        """Apply filter to pending signals in database."""
        results = []

        if not self.signals_db.exists():
            return results

        try:
            with sqlite3.connect(self.signals_db) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("""
                    SELECT * FROM signals
                    WHERE status = 'new' OR status IS NULL
                    ORDER BY timestamp DESC
                    LIMIT 20
                """).fetchall()

                current_hour = datetime.now().hour

                for row in rows:
                    signal = dict(row)
                    symbol = signal.get('symbol', '')
                    score = signal.get('score', 0) or 0
                    quality = signal.get('entry_quality', 'UNKNOWN')

                    result = self.score_signal(
                        symbol=symbol,
                        raw_score=score,
                        entry_quality=quality,
                        hour=current_hour
                    )
                    results.append(result)

        except Exception as e:
            print(f"Error applying filter: {e}")

        return results

    def print_filter(self):
        """Print current filter settings."""
        print("\n" + "=" * 70)
        print("  ADAPTIVE SIGNAL FILTER")
        print("=" * 70)

        if not self.filter.last_updated:
            print("\n  Filter not trained yet. Run: python adaptive_filter.py --train")
            return

        print(f"\n  Last updated: {self.filter.last_updated[:16]}")
        print(f"  Sample size:  {self.filter.sample_size} trades")
        print(f"  Confidence:   {self.filter.confidence:.0f}%")

        print("\n  LEARNED PARAMETERS")
        print("-" * 70)
        print(f"  Min score threshold:    {self.filter.min_score:.0f}")
        print(f"  Preferred direction:    {self.filter.preferred_direction}")
        print(f"  Min entry quality:      {self.filter.min_quality}")

        if self.filter.best_symbols:
            print(f"  Best symbols:           {', '.join(self.filter.best_symbols)}")
        if self.filter.avoid_symbols:
            print(f"  Avoid symbols:          {', '.join(self.filter.avoid_symbols)}")

        if self.filter.best_hours:
            hours = [f"{h}:00" for h in sorted(self.filter.best_hours)]
            print(f"  Best hours:             {', '.join(hours)}")
        if self.filter.avoid_hours:
            hours = [f"{h}:00" for h in sorted(self.filter.avoid_hours)]
            print(f"  Avoid hours:            {', '.join(hours)}")

        if self.filter.score_multipliers:
            print("\n  SYMBOL MULTIPLIERS")
            print("-" * 70)
            for symbol, mult in sorted(self.filter.score_multipliers.items(),
                                       key=lambda x: x[1], reverse=True):
                direction = "boost" if mult > 1 else "penalty"
                print(f"  {symbol:<8}: x{mult:.2f} ({direction})")

        print("\n" + "=" * 70)

    def print_scored_signals(self, signals: List[SignalScore]):
        """Print scored signals."""
        print("\n" + "=" * 70)
        print("  FILTERED SIGNALS")
        print("=" * 70)

        if not signals:
            print("\n  No pending signals found")
            return

        # Passing signals
        passing = [s for s in signals if s.pass_filter]
        if passing:
            print("\n  ACTIONABLE")
            print("-" * 70)
            for s in passing:
                print(f"  {s.symbol:<8} Raw: {s.raw_score:+5.0f} -> Adj: {s.adjusted_score:+5.0f}  "
                      f"[{s.recommendation}]")
                for reason in s.reasons:
                    print(f"           {reason}")

        # Filtered out
        filtered = [s for s in signals if not s.pass_filter]
        if filtered:
            print("\n  FILTERED OUT")
            print("-" * 70)
            for s in filtered:
                print(f"  {s.symbol:<8} Score: {s.raw_score:+5.0f}  [SKIP]")
                for reason in s.reasons[:2]:
                    print(f"           {reason}")

        print("\n" + "=" * 70)


def main():
    parser = argparse.ArgumentParser(description='Adaptive signal filter')
    parser.add_argument('--train', '-t', action='store_true',
                        help='Train filter on recent data')
    parser.add_argument('--apply', '-a', action='store_true',
                        help='Apply filter to pending signals')
    parser.add_argument('--score', nargs=2, metavar=('SYMBOL', 'SCORE'),
                        help='Score a specific signal')
    parser.add_argument('--days', '-d', type=int, default=30,
                        help='Lookback days for training (default: 30)')
    parser.add_argument('--json', '-j', action='store_true',
                        help='Output as JSON')

    args = parser.parse_args()

    af = AdaptiveSignalFilter(lookback_days=args.days)

    if args.train:
        af.train()
        af.print_filter()

    elif args.score:
        symbol, score = args.score
        result = af.score_signal(symbol, float(score), hour=datetime.now().hour)

        if args.json:
            print(json.dumps({
                'symbol': result.symbol,
                'raw_score': result.raw_score,
                'adjusted_score': result.adjusted_score,
                'pass_filter': result.pass_filter,
                'recommendation': result.recommendation,
                'reasons': result.reasons,
                'confidence': result.confidence
            }, indent=2))
        else:
            print(f"\n  Signal: {symbol} (score {score})")
            print(f"  Adjusted score: {result.adjusted_score:.0f}")
            print(f"  Pass filter: {result.pass_filter}")
            print(f"  Recommendation: {result.recommendation}")
            print(f"  Reasons:")
            for r in result.reasons:
                print(f"    - {r}")

    elif args.apply:
        signals = af.apply_to_pending_signals()
        af.print_scored_signals(signals)

    else:
        af.print_filter()


if __name__ == '__main__':
    main()
