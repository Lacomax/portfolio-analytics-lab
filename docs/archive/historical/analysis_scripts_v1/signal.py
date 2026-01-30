#!/usr/bin/env python3
"""
Unified Signal Analysis Command
================================
All signal analysis in one command.

Usage:
    python analysis/signal.py                    # Signal quality (default)
    python analysis/signal.py quality            # Quality by score range
    python analysis/signal.py filter             # Show adaptive filter
    python analysis/signal.py train              # Train adaptive filter
    python analysis/signal.py score AAPL 45      # Score a signal
    python analysis/signal.py apply              # Apply to pending signals
    python analysis/signal.py predict AAPL 45   # Predict outcome
"""

import argparse
import json
import sqlite3
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List

# =============================================================================
# CONSTANTS
# =============================================================================

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "data"
PAPER_DB = DATA_DIR / "paper_trading.db"
SIGNALS_DB = DATA_DIR / "signals.db"
FILTER_FILE = DATA_DIR / "adaptive_filter.json"

# =============================================================================
# DATA CLASSES
# =============================================================================


@dataclass
class SignalQuality:
    """Quality metrics for a signal type."""

    category: str
    value: str
    total_signals: int
    wins: int
    losses: int
    win_rate: float
    avg_pnl: float
    total_pnl: float
    expected_value: float


@dataclass
class AdaptiveFilter:
    """Learned filter parameters."""

    min_score: float = 40.0
    preferred_direction: str = "BOTH"
    best_symbols: List[str] = field(default_factory=list)
    avoid_symbols: List[str] = field(default_factory=list)
    best_hours: List[int] = field(default_factory=list)
    avoid_hours: List[int] = field(default_factory=list)
    score_multipliers: Dict[str, float] = field(default_factory=dict)
    confidence: float = 0.0
    last_updated: str = ""
    sample_size: int = 0


@dataclass
class SignalScore:
    """Score for a signal."""

    symbol: str
    raw_score: float
    adjusted_score: float
    pass_filter: bool
    reasons: List[str]
    recommendation: str
    confidence: float


# =============================================================================
# SHARED UTILITIES
# =============================================================================


def get_signals_with_outcomes() -> List[Dict]:
    """Get signals that have been traded with their outcomes."""
    results = []

    if PAPER_DB.exists():
        try:
            with sqlite3.connect(PAPER_DB) as conn:
                conn.row_factory = sqlite3.Row
                trades = conn.execute("""
                    SELECT * FROM positions WHERE status != 'open'
                """).fetchall()

                for trade in trades:
                    t = dict(trade)
                    pnl = t.get("pnl", 0) or 0
                    entry_time = t.get("entry_time", "")
                    hour = None
                    if entry_time and "T" in entry_time:
                        try:
                            hour = int(entry_time.split("T")[1][:2])
                        except (ValueError, IndexError):
                            pass

                    results.append(
                        {
                            "symbol": t.get("symbol"),
                            "score": t.get("signal_score", 0) or 0,
                            "direction": t.get("direction", "long"),
                            "entry_quality": t.get("entry_quality", "UNKNOWN"),
                            "pnl": pnl,
                            "won": pnl > 0,
                            "hour": hour,
                            "timestamp": t.get("exit_time"),
                        }
                    )
        except Exception:
            pass

    return results


def load_filter() -> AdaptiveFilter:
    """Load saved filter."""
    if FILTER_FILE.exists():
        try:
            with open(FILTER_FILE) as f:
                data = json.load(f)
                return AdaptiveFilter(**data)
        except Exception:
            pass
    return AdaptiveFilter()


def save_filter(flt: AdaptiveFilter):
    """Save filter to file."""
    FILTER_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(FILTER_FILE, "w") as f:
        json.dump(asdict(flt), f, indent=2)


# =============================================================================
# QUALITY MODE
# =============================================================================


def analyze_quality(
    outcomes: List[Dict], category: str = "score"
) -> List[SignalQuality]:
    """Analyze signal quality by category."""

    def get_score_range(o):
        score = abs(o.get("score", 0) or 0)
        if score >= 70:
            return "70-100 (Very Strong)"
        elif score >= 50:
            return "50-69 (Strong)"
        elif score >= 40:
            return "40-49 (Moderate)"
        elif score >= 25:
            return "25-39 (Weak)"
        return "0-24 (Very Weak)"

    if category == "score":
        extractor = get_score_range
    elif category == "symbol":

        def extractor(o):
            return o.get("symbol")
    elif category == "direction":

        def extractor(o):
            return (
                "LONG"
                if (o.get("score", 0) or 0) > 0 or o.get("direction") == "long"
                else "SHORT"
            )
    elif category == "quality":

        def extractor(o):
            return o.get("entry_quality", "UNKNOWN")
    else:
        extractor = get_score_range

    groups = defaultdict(list)
    for o in outcomes:
        value = extractor(o)
        if value:
            groups[value].append(o)

    results = []
    for value, items in groups.items():
        wins = [i for i in items if i.get("won")]
        pnls = [i.get("pnl", 0) or 0 for i in items]
        win_pnls = [i.get("pnl", 0) or 0 for i in wins]
        loss_pnls = [i.get("pnl", 0) or 0 for i in items if not i.get("won")]

        win_rate = len(wins) / len(items) * 100 if items else 0
        avg_pnl = sum(pnls) / len(pnls) if pnls else 0
        avg_win = sum(win_pnls) / len(win_pnls) if win_pnls else 0
        avg_loss = abs(sum(loss_pnls) / len(loss_pnls)) if loss_pnls else 0

        ev = (
            (win_rate / 100) * avg_win - (1 - win_rate / 100) * avg_loss if items else 0
        )

        results.append(
            SignalQuality(
                category=category,
                value=str(value),
                total_signals=len(items),
                wins=len(wins),
                losses=len(items) - len(wins),
                win_rate=win_rate,
                avg_pnl=avg_pnl,
                total_pnl=sum(pnls),
                expected_value=ev,
            )
        )

    results.sort(key=lambda x: x.expected_value, reverse=True)
    return results


def show_quality(
    results: List[SignalQuality], title: str, as_json: bool = False
) -> Dict:
    """Display quality analysis."""
    if as_json:
        output = [asdict(r) for r in results]
        print(json.dumps(output, indent=2))
        return {"results": output}

    print("=" * 70)
    print(f"SIGNAL QUALITY: {title}")
    print("=" * 70)

    if not results:
        print("\n  No data available")
        return {}

    print(
        f"\n{'Category':<22} {'Trades':>7} {'Win%':>7} {'Avg P&L':>10} {'EV/Trade':>10}"
    )
    print("-" * 70)

    for r in results:
        ev_ind = "+" if r.expected_value > 0 else ""
        print(
            f"{r.value:<22} {r.total_signals:>7} {r.win_rate:>6.1f}% ${r.avg_pnl:>9.2f} {ev_ind}${r.expected_value:>9.2f}"
        )

    if results:
        best = max(results, key=lambda x: x.expected_value)
        worst = min(results, key=lambda x: x.expected_value)
        print(f"\nBest:  {best.value} (EV: ${best.expected_value:.2f}/trade)")
        print(f"Worst: {worst.value} (EV: ${worst.expected_value:.2f}/trade)")

    print("=" * 70)
    return {"results": [asdict(r) for r in results]}


def show_recommendations(outcomes: List[Dict]):
    """Show recommendations based on analysis."""
    print("\n" + "=" * 70)
    print("RECOMMENDATIONS")
    print("=" * 70)

    score_analysis = analyze_quality(outcomes, "score")
    symbol_analysis = analyze_quality(outcomes, "symbol")

    recommendations = []

    # Score recommendations
    profitable = [s for s in score_analysis if s.expected_value > 0]
    if profitable:
        recommendations.append(
            f"Focus on {profitable[0].value} signals (EV: ${profitable[0].expected_value:.2f})"
        )

    unprofitable = [s for s in score_analysis if s.expected_value < 0]
    if unprofitable:
        worst = unprofitable[-1]
        recommendations.append(
            f"Avoid {worst.value} signals (losing ${abs(worst.expected_value):.2f}/trade)"
        )

    # Symbol recommendations
    if symbol_analysis:
        best_symbols = [
            s.value
            for s in symbol_analysis
            if s.expected_value > 0 and s.total_signals >= 3
        ][:3]
        if best_symbols:
            recommendations.append(f"Best symbols: {', '.join(best_symbols)}")

        losing = [
            s.value
            for s in symbol_analysis
            if s.expected_value < -10 and s.total_signals >= 3
        ][:3]
        if losing:
            recommendations.append(f"Consider removing: {', '.join(losing)}")

    if recommendations:
        for i, rec in enumerate(recommendations, 1):
            print(f"\n  {i}. {rec}")
    else:
        print("\n  Need more trades for recommendations")

    print("\n" + "=" * 70)


# =============================================================================
# FILTER MODE
# =============================================================================


def train_filter(lookback_days: int = 30) -> AdaptiveFilter:
    """Train adaptive filter on recent data."""
    outcomes = get_signals_with_outcomes()
    datetime.now() - timedelta(days=lookback_days)

    # Filter to recent
    data = [o for o in outcomes if o.get("timestamp")]

    if len(data) < 10:
        print(f"Insufficient data ({len(data)} trades). Need at least 10.")
        return load_filter()

    print(f"Training on {len(data)} trades from last {lookback_days} days...")

    wins = [d for d in data if d["won"]]
    overall_wr = len(wins) / len(data) * 100

    print(f"Overall win rate: {overall_wr:.1f}%")

    flt = AdaptiveFilter()

    # Find optimal min score
    best_threshold = 40
    best_edge = 0
    for low in [25, 35, 45, 55, 65]:
        high = low + 10 if low < 65 else 100
        subset = [d for d in data if low <= abs(d["score"]) < high]
        if len(subset) >= 5:
            wr = len([d for d in subset if d["won"]]) / len(subset) * 100
            avg_pnl = sum(d["pnl"] for d in subset) / len(subset)
            edge = (wr - 50) * avg_pnl
            if edge > best_edge:
                best_edge = edge
                best_threshold = low

    flt.min_score = best_threshold
    print(f"Optimal min score: {best_threshold}")

    # Best/worst symbols
    symbol_stats = defaultdict(lambda: {"wins": 0, "losses": 0, "pnl": 0})
    for d in data:
        symbol = d["symbol"]
        symbol_stats[symbol]["pnl"] += d["pnl"]
        if d["won"]:
            symbol_stats[symbol]["wins"] += 1
        else:
            symbol_stats[symbol]["losses"] += 1

    flt.best_symbols = []
    flt.avoid_symbols = []
    flt.score_multipliers = {}

    for symbol, stats in symbol_stats.items():
        total = stats["wins"] + stats["losses"]
        if total >= 3:
            wr = stats["wins"] / total * 100
            avg_pnl = stats["pnl"] / total

            if wr >= 55 and avg_pnl > 0:
                flt.best_symbols.append(symbol)
            elif wr <= 40 or avg_pnl < -50:
                flt.avoid_symbols.append(symbol)

            if total >= 5:
                mult = (wr / 100) / (overall_wr / 100) if overall_wr > 0 else 1
                mult = max(0.5, min(1.5, mult))
                if abs(mult - 1.0) > 0.1:
                    flt.score_multipliers[symbol] = round(mult, 2)

    print(f"Best symbols: {flt.best_symbols}")
    print(f"Avoid symbols: {flt.avoid_symbols}")

    # Best/worst hours
    hour_stats = defaultdict(lambda: {"wins": 0, "losses": 0})
    for d in data:
        hour = d.get("hour")
        if hour is not None:
            if d["won"]:
                hour_stats[hour]["wins"] += 1
            else:
                hour_stats[hour]["losses"] += 1

    flt.best_hours = []
    flt.avoid_hours = []

    for hour, stats in hour_stats.items():
        total = stats["wins"] + stats["losses"]
        if total >= 3:
            wr = stats["wins"] / total * 100
            if wr >= 60:
                flt.best_hours.append(hour)
            elif wr <= 40:
                flt.avoid_hours.append(hour)

    print(f"Best hours: {flt.best_hours}")
    print(f"Avoid hours: {flt.avoid_hours}")

    # Direction
    long_trades = [d for d in data if d["direction"] == "long"]
    short_trades = [d for d in data if d["direction"] == "short"]

    if long_trades and short_trades:
        long_wr = len([d for d in long_trades if d["won"]]) / len(long_trades) * 100
        short_wr = len([d for d in short_trades if d["won"]]) / len(short_trades) * 100

        if long_wr > short_wr + 15:
            flt.preferred_direction = "LONG"
        elif short_wr > long_wr + 15:
            flt.preferred_direction = "SHORT"

        print(f"Long WR: {long_wr:.1f}%, Short WR: {short_wr:.1f}%")
        print(f"Preferred: {flt.preferred_direction}")

    flt.confidence = min(95, 50 + len(data))
    flt.last_updated = datetime.now().isoformat()
    flt.sample_size = len(data)

    save_filter(flt)
    return flt


def show_filter(flt: AdaptiveFilter, as_json: bool = False) -> Dict:
    """Display filter settings."""
    if as_json:
        print(json.dumps(asdict(flt), indent=2))
        return asdict(flt)

    print("=" * 70)
    print("ADAPTIVE SIGNAL FILTER")
    print("=" * 70)

    if not flt.last_updated:
        print("\n  Filter not trained. Run: python analysis/signal.py train")
        return {}

    print(f"\n  Updated:    {flt.last_updated[:16]}")
    print(f"  Trades:     {flt.sample_size}")
    print(f"  Confidence: {flt.confidence:.0f}%")

    print("\nLEARNED PARAMETERS:")
    print("-" * 70)
    print(f"  Min score:    {flt.min_score:.0f}")
    print(f"  Direction:    {flt.preferred_direction}")

    if flt.best_symbols:
        print(f"  Best symbols: {', '.join(flt.best_symbols)}")
    if flt.avoid_symbols:
        print(f"  Avoid:        {', '.join(flt.avoid_symbols)}")
    if flt.best_hours:
        print(f"  Best hours:   {', '.join(f'{h}:00' for h in sorted(flt.best_hours))}")
    if flt.avoid_hours:
        print(
            f"  Avoid hours:  {', '.join(f'{h}:00' for h in sorted(flt.avoid_hours))}"
        )

    if flt.score_multipliers:
        print("\nSYMBOL MULTIPLIERS:")
        print("-" * 70)
        for symbol, mult in sorted(
            flt.score_multipliers.items(), key=lambda x: x[1], reverse=True
        ):
            print(f"  {symbol:<8}: x{mult:.2f}")

    print("=" * 70)
    return asdict(flt)


# =============================================================================
# SCORE MODE
# =============================================================================


def score_signal(symbol: str, raw_score: float, hour: int = None) -> SignalScore:
    """Score a signal using adaptive filter."""
    flt = load_filter()
    reasons = []
    adjusted = raw_score
    pass_filter = True

    if abs(raw_score) < flt.min_score:
        pass_filter = False
        reasons.append(f"Score {raw_score:.0f} < threshold {flt.min_score:.0f}")

    if symbol in flt.score_multipliers:
        mult = flt.score_multipliers[symbol]
        adjusted = raw_score * mult
        reasons.append(f"Symbol multiplier: x{mult:.2f}")

    if symbol in flt.best_symbols:
        adjusted *= 1.1
        reasons.append("Preferred symbol")
    elif symbol in flt.avoid_symbols:
        adjusted *= 0.7
        reasons.append("Avoid symbol (poor history)")
        pass_filter = False

    direction = "LONG" if raw_score > 0 else "SHORT"
    if flt.preferred_direction != "BOTH" and direction != flt.preferred_direction:
        adjusted *= 0.8
        reasons.append("Non-preferred direction")

    if hour is not None:
        if hour in flt.best_hours:
            adjusted *= 1.1
            reasons.append(f"Best hour ({hour}:00)")
        elif hour in flt.avoid_hours:
            adjusted *= 0.8
            reasons.append(f"Avoid hour ({hour}:00)")
            pass_filter = False

    if pass_filter and abs(adjusted) >= 50:
        recommendation = "TRADE"
    elif pass_filter and abs(adjusted) >= 40:
        recommendation = "CONSIDER"
    elif pass_filter:
        recommendation = "WEAK"
    else:
        recommendation = "SKIP"

    return SignalScore(
        symbol=symbol,
        raw_score=raw_score,
        adjusted_score=adjusted,
        pass_filter=pass_filter,
        reasons=reasons,
        recommendation=recommendation,
        confidence=flt.confidence,
    )


def show_score(result: SignalScore, as_json: bool = False) -> Dict:
    """Display signal score."""
    output = {
        "symbol": result.symbol,
        "raw_score": result.raw_score,
        "adjusted_score": result.adjusted_score,
        "pass_filter": result.pass_filter,
        "recommendation": result.recommendation,
        "reasons": result.reasons,
        "confidence": result.confidence,
    }

    if as_json:
        print(json.dumps(output, indent=2))
        return output

    print(f"\nSignal: {result.symbol} (score {result.raw_score})")
    print(f"Adjusted: {result.adjusted_score:.0f}")
    print(f"Pass: {result.pass_filter}")
    print(f"Recommendation: {result.recommendation}")
    print("Reasons:")
    for r in result.reasons:
        print(f"  - {r}")

    return output


# =============================================================================
# APPLY MODE
# =============================================================================


def apply_filter(as_json: bool = False) -> List[SignalScore]:
    """Apply filter to pending signals."""
    results = []

    if not SIGNALS_DB.exists():
        print("No signals database")
        return results

    try:
        with sqlite3.connect(SIGNALS_DB) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""
                SELECT * FROM signals
                WHERE status = 'new' OR status IS NULL
                ORDER BY timestamp DESC LIMIT 20
            """).fetchall()

            hour = datetime.now().hour

            for row in rows:
                signal = dict(row)
                result = score_signal(
                    symbol=signal.get("symbol", ""),
                    raw_score=signal.get("score", 0) or 0,
                    hour=hour,
                )
                results.append(result)
    except Exception as e:
        print(f"Error: {e}")

    if as_json:
        output = [asdict(r) for r in results]
        print(json.dumps(output, indent=2))
        return results

    print("=" * 70)
    print("FILTERED SIGNALS")
    print("=" * 70)

    passing = [s for s in results if s.pass_filter]
    if passing:
        print("\nACTIONABLE:")
        print("-" * 70)
        for s in passing:
            print(
                f"  {s.symbol:<8} Raw: {s.raw_score:+5.0f} -> Adj: {s.adjusted_score:+5.0f}  [{s.recommendation}]"
            )

    filtered = [s for s in results if not s.pass_filter]
    if filtered:
        print("\nFILTERED OUT:")
        print("-" * 70)
        for s in filtered:
            print(f"  {s.symbol:<8} Score: {s.raw_score:+5.0f}  [SKIP]")

    print("=" * 70)
    return results


# =============================================================================
# PREDICT MODE
# =============================================================================


def predict_outcome(symbol: str, score: float, as_json: bool = False) -> Dict:
    """Predict expected outcome for a signal."""
    outcomes = get_signals_with_outcomes()

    if not outcomes:
        result = {"prediction": "INSUFFICIENT_DATA", "confidence": 0}
        if as_json:
            print(json.dumps(result, indent=2))
        else:
            print("No historical data for prediction")
        return result

    # Find similar by score range
    def get_range(s):
        if s >= 70:
            return "very_strong"
        elif s >= 50:
            return "strong"
        elif s >= 40:
            return "moderate"
        elif s >= 25:
            return "weak"
        return "very_weak"

    target_range = get_range(abs(score))
    similar = [
        o for o in outcomes if get_range(abs(o.get("score", 0) or 0)) == target_range
    ]

    if not similar:
        similar = outcomes

    wins = [o for o in similar if o.get("won")]
    win_rate = len(wins) / len(similar) * 100 if similar else 0
    pnls = [o.get("pnl", 0) or 0 for o in similar]
    avg_pnl = sum(pnls) / len(pnls) if pnls else 0

    # Adjust for symbol
    symbol_outcomes = [o for o in outcomes if o.get("symbol") == symbol]
    if symbol_outcomes:
        symbol_wr = (
            len([o for o in symbol_outcomes if o.get("won")])
            / len(symbol_outcomes)
            * 100
        )
        win_rate = (win_rate + symbol_wr) / 2

    if win_rate >= 65:
        prediction = "FAVORABLE"
        recommendation = "TRADE with full size"
    elif win_rate >= 50:
        prediction = "NEUTRAL"
        recommendation = "TRADE with reduced size"
    else:
        prediction = "UNFAVORABLE"
        recommendation = "SKIP"

    result = {
        "symbol": symbol,
        "score": score,
        "prediction": prediction,
        "win_rate": win_rate,
        "expected_pnl": avg_pnl,
        "sample_size": len(similar),
        "recommendation": recommendation,
    }

    if as_json:
        print(json.dumps(result, indent=2))
        return result

    print("=" * 60)
    print(f"PREDICTION: {symbol} (Score: {score})")
    print("=" * 60)
    print(f"\n  Prediction:   {prediction}")
    print(f"  Win Rate:     {win_rate:.1f}%")
    print(f"  Expected P&L: ${avg_pnl:.2f}")
    print(f"  Sample:       {len(similar)} signals")
    print(f"\n  Recommendation: {recommendation}")
    print("=" * 60)

    return result


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="Unified signal analysis",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  (default)     Signal quality by score range
  quality       Quality analysis (--by score/symbol/direction/quality)
  filter        Show adaptive filter
  train         Train adaptive filter
  score         Score a specific signal
  apply         Apply filter to pending signals
  predict       Predict outcome for a signal

Examples:
  python analysis/signal.py                    # Quality by score
  python analysis/signal.py quality --by symbol  # By symbol
  python analysis/signal.py filter             # Show filter
  python analysis/signal.py train              # Train filter
  python analysis/signal.py score AAPL 45      # Score signal
  python analysis/signal.py apply              # Apply to pending
  python analysis/signal.py predict AAPL 45   # Predict outcome
        """,
    )

    parser.add_argument(
        "mode",
        nargs="?",
        default="quality",
        choices=["quality", "filter", "train", "score", "apply", "predict"],
    )
    parser.add_argument("args", nargs="*", help="Mode arguments (symbol, score)")
    parser.add_argument(
        "--by", choices=["score", "symbol", "direction", "quality"], default="score"
    )
    parser.add_argument("--days", "-d", type=int, default=30)
    parser.add_argument("--recommend", "-r", action="store_true")
    parser.add_argument("--json", "-j", action="store_true")

    args = parser.parse_args()

    if args.mode == "quality":
        outcomes = get_signals_with_outcomes()
        if not outcomes:
            print("No historical data. Run paper trading first.")
            return
        print(f"Analyzing {len(outcomes)} outcomes...")
        results = analyze_quality(outcomes, args.by)
        show_quality(results, f"By {args.by.title()}", args.json)
        if args.recommend:
            show_recommendations(outcomes)

    elif args.mode == "filter":
        flt = load_filter()
        show_filter(flt, args.json)

    elif args.mode == "train":
        flt = train_filter(args.days)
        show_filter(flt, args.json)

    elif args.mode == "score":
        if len(args.args) < 2:
            print("Usage: python analysis/signal.py score SYMBOL SCORE")
            return
        symbol = args.args[0]
        score = float(args.args[1])
        result = score_signal(symbol, score, datetime.now().hour)
        show_score(result, args.json)

    elif args.mode == "apply":
        apply_filter(args.json)

    elif args.mode == "predict":
        if len(args.args) < 2:
            print("Usage: python analysis/signal.py predict SYMBOL SCORE")
            return
        symbol = args.args[0]
        score = float(args.args[1])
        predict_outcome(symbol, score, args.json)


if __name__ == "__main__":
    main()
