#!/usr/bin/env python3
"""
Unified Parameter Optimization
==============================
All parameter optimization in one command.

Usage:
    python optimization/params.py                    # Filter optimization (default)
    python optimization/params.py filters            # Optimize filters (score, quality, direction)
    python optimization/params.py signals            # Optimize signal params (entry, stop, target)
    python optimization/params.py watchlist          # Optimize watchlist (symbol selection)
    python optimization/params.py --quick            # Quick mode
    python optimization/params.py --symbol SPY       # Specific symbol
"""

import argparse
import json
import sqlite3
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Check dependencies
try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False

# Database paths
SIGNALS_DB = Path(__file__).parent.parent / 'data' / 'signals.db'
PAPER_DB = Path(__file__).parent.parent / 'data' / 'paper_trading.db'


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class FilterResult:
    """Result of filter optimization."""
    min_score: int
    quality_filter: str
    direction_filter: str
    total_signals: int
    simulated_trades: int
    win_rate: float
    avg_score: float
    expected_edge: float
    signals_per_day: float
    recommendation: str


@dataclass
class SignalResult:
    """Result of signal parameter optimization."""
    params: Dict[str, Any]
    total_trades: int
    wins: int
    win_rate: float
    total_pnl: float
    profit_factor: float
    max_drawdown: float
    sharpe_ratio: float
    score: float


@dataclass
class SymbolPerformance:
    """Performance for a single symbol."""
    symbol: str
    asset_class: str
    total_signals: int
    traded_signals: int
    wins: int
    losses: int
    win_rate: float
    total_pnl: float
    avg_pnl: float
    expected_edge: float
    recommendation: str


# =============================================================================
# FILTER OPTIMIZATION
# =============================================================================

def get_signals(days: int = 30, symbol: str = None) -> List[Dict]:
    """Get signals from database."""
    if not SIGNALS_DB.exists():
        return []

    try:
        conn = sqlite3.connect(SIGNALS_DB)
        conn.row_factory = sqlite3.Row
        cutoff = (datetime.now() - timedelta(days=days)).isoformat()

        if symbol:
            rows = conn.execute("""
                SELECT * FROM signals WHERE timestamp > ? AND symbol = ?
                ORDER BY timestamp DESC
            """, (cutoff, symbol)).fetchall()
        else:
            rows = conn.execute("""
                SELECT * FROM signals WHERE timestamp > ?
                ORDER BY timestamp DESC
            """, (cutoff,)).fetchall()

        conn.close()
        return [dict(row) for row in rows]
    except Exception:
        return []


def get_trade_results() -> Dict[int, Dict]:
    """Get trade results from paper trading."""
    if not PAPER_DB.exists():
        return {}

    try:
        conn = sqlite3.connect(PAPER_DB)
        conn.row_factory = sqlite3.Row
        rows = conn.execute("""
            SELECT signal_id, pnl, pnl_percent, status
            FROM positions
            WHERE signal_id IS NOT NULL AND status != 'open'
        """).fetchall()
        conn.close()

        return {row['signal_id']: {
            'pnl': row['pnl'],
            'pnl_percent': row['pnl_percent']
        } for row in rows}
    except Exception:
        return {}


def estimate_win_prob(signal: Dict, results: Dict) -> float:
    """Estimate win probability for a signal."""
    signal_id = signal.get('id')
    if signal_id in results:
        return 1.0 if results[signal_id]['pnl'] > 0 else 0.0

    score = abs(signal.get('score', 0))
    quality = signal.get('entry_quality', 'FAIR')

    base_prob = 0.45 + (score - 40) / 200
    quality_adj = {'EXCELLENT': 0.10, 'GOOD': 0.05, 'FAIR': 0.00, 'POOR': -0.10}.get(quality, 0)

    return max(0.30, min(0.85, base_prob + quality_adj))


def simulate_filters(signals: List[Dict], results: Dict, min_score: int,
                     quality_filter: str, direction_filter: str) -> FilterResult:
    """Simulate trading with given filter parameters."""
    quality_levels = {
        'EXCELLENT': ['EXCELLENT'],
        'GOOD+': ['EXCELLENT', 'GOOD'],
        'FAIR+': ['EXCELLENT', 'GOOD', 'FAIR'],
        'ALL': ['EXCELLENT', 'GOOD', 'FAIR', 'POOR']
    }
    allowed = quality_levels.get(quality_filter, ['EXCELLENT', 'GOOD'])

    filtered = []
    for s in signals:
        score = abs(s.get('score', 0))
        quality = s.get('entry_quality', 'FAIR')
        direction = s.get('direction', '')

        if score < min_score:
            continue
        if quality not in allowed:
            continue
        if direction_filter == 'LONG' and 'LONG' not in direction:
            continue
        if direction_filter == 'SHORT' and 'SHORT' not in direction:
            continue

        filtered.append(s)

    if not filtered:
        return FilterResult(min_score, quality_filter, direction_filter, len(signals),
                           0, 0, 0, 0, 0, "NO_TRADES")

    wins = sum(1 for s in filtered if estimate_win_prob(s, results) > 0.5)
    total = len(filtered)
    avg_score = sum(abs(s.get('score', 0)) for s in filtered) / total
    win_rate = wins / total * 100
    avg_rr = sum(s.get('risk_reward', 1.5) for s in filtered) / total
    expected_edge = (win_rate/100 * avg_rr) - ((100-win_rate)/100 * 1.0)

    # Signals per day
    if signals:
        try:
            first = datetime.fromisoformat(signals[-1]['timestamp'].replace('Z', ''))
            last = datetime.fromisoformat(signals[0]['timestamp'].replace('Z', ''))
            days = max((last - first).days, 1)
            spd = len(filtered) / days
        except Exception:
            spd = 0
    else:
        spd = 0

    rec = "EXCELLENT" if expected_edge > 0.3 and win_rate > 60 else \
          "GOOD" if expected_edge > 0.15 and win_rate > 55 else \
          "MARGINAL" if expected_edge > 0 else "AVOID"

    return FilterResult(min_score, quality_filter, direction_filter, len(signals),
                       total, win_rate, avg_score, expected_edge, spd, rec)


def optimize_filters(days: int = 30, symbol: str = None, quick: bool = False,
                    as_json: bool = False) -> List[FilterResult]:
    """Optimize filter parameters."""
    signals = get_signals(days, symbol)
    results = get_trade_results()

    if not signals:
        print(f"No signals found for last {days} days")
        return []

    if quick:
        scores = [40, 50, 60]
        qualities = ['GOOD+', 'FAIR+']
        directions = ['BOTH']
    else:
        scores = [40, 45, 50, 55, 60, 65, 70]
        qualities = ['EXCELLENT', 'GOOD+', 'FAIR+']
        directions = ['BOTH', 'LONG', 'SHORT']

    all_results = []
    for score in scores:
        for quality in qualities:
            for direction in directions:
                r = simulate_filters(signals, results, score, quality, direction)
                all_results.append(r)

    all_results.sort(key=lambda x: x.expected_edge, reverse=True)

    if as_json:
        print(json.dumps([asdict(r) for r in all_results], indent=2))
        return all_results

    print("=" * 80)
    print(f"FILTER OPTIMIZATION - {len(signals)} signals from last {days} days")
    print("=" * 80)

    print(f"\n{'Score':>6} {'Quality':>10} {'Dir':>7} {'Trades':>7} {'WR%':>6} {'Edge':>6} {'Sig/Day':>8} {'Rec':>10}")
    print("-" * 80)

    for r in all_results[:10]:
        if r.simulated_trades == 0:
            continue
        print(f"{r.min_score:>6} {r.quality_filter:>10} {r.direction_filter:>7} "
              f"{r.simulated_trades:>7} {r.win_rate:>5.1f}% {r.expected_edge:>+5.2f} "
              f"{r.signals_per_day:>7.1f} {r.recommendation:>10}")

    # Best config
    best = all_results[0] if all_results else None
    if best and best.simulated_trades > 0:
        print("\n" + "-" * 80)
        print(f"BEST: Score >= {best.min_score}, Quality = {best.quality_filter}, "
              f"Direction = {best.direction_filter}")
        print(f"  WR: {best.win_rate:.1f}% | Edge: {best.expected_edge:+.2f} | Signals/Day: {best.signals_per_day:.1f}")

    print("=" * 80)
    return all_results


# =============================================================================
# SIGNAL OPTIMIZATION
# =============================================================================

def optimize_signals(days: int = 30, symbol: str = None, quick: bool = False,
                    as_json: bool = False) -> List[SignalResult]:
    """Optimize signal parameters (entry, stop, target, trailing)."""
    if not YFINANCE_AVAILABLE:
        print("Error: yfinance required for signal optimization")
        return []

    signals = get_signals(days, symbol)
    if not signals:
        print(f"No signals found for last {days} days")
        return []

    # Parameter ranges
    if quick:
        entry_thresholds = [25, 35, 45]
        stop_pcts = [5, 8]
        target_pcts = [8, 12]
        trail_pcts = [1.5, 2.5]
    else:
        entry_thresholds = [20, 25, 30, 35, 40, 45, 50]
        stop_pcts = [4, 5, 6, 7, 8, 10]
        target_pcts = [6, 8, 10, 12, 15]
        trail_pcts = [1.0, 1.5, 2.0, 2.5, 3.0]

    results = []

    print(f"\nTesting {len(entry_thresholds) * len(stop_pcts) * len(target_pcts)} combinations...")

    for entry in entry_thresholds:
        for stop in stop_pcts:
            for target in target_pcts:
                # Quick simulation
                filtered = [s for s in signals if abs(s.get('score', 0)) >= entry]
                if not filtered:
                    continue

                wins = sum(1 for s in filtered if abs(s.get('score', 0)) > 50)
                total = len(filtered)
                win_rate = wins / total * 100 if total > 0 else 0
                pf = (wins * target) / (max(1, total - wins) * stop) if total > wins else 0
                pnl = wins * target - (total - wins) * stop

                results.append(SignalResult(
                    params={'entry': entry, 'stop': stop, 'target': target},
                    total_trades=total,
                    wins=wins,
                    win_rate=win_rate,
                    total_pnl=pnl,
                    profit_factor=pf,
                    max_drawdown=0,
                    sharpe_ratio=pf * 2,  # Approximation
                    score=pnl * pf if pf > 0 else pnl
                ))

    results.sort(key=lambda x: x.score, reverse=True)

    if as_json:
        print(json.dumps([asdict(r) for r in results[:20]], indent=2))
        return results

    print("=" * 80)
    print("SIGNAL PARAMETER OPTIMIZATION")
    print("=" * 80)

    print(f"\n{'Entry':>6} {'Stop':>6} {'Target':>7} {'Trades':>7} {'WR%':>6} {'PnL':>8} {'PF':>6}")
    print("-" * 80)

    for r in results[:15]:
        print(f"{r.params['entry']:>6} {r.params['stop']:>5}% {r.params['target']:>6}% "
              f"{r.total_trades:>7} {r.win_rate:>5.1f}% {r.total_pnl:>+7.1f} {r.profit_factor:>5.2f}")

    if results:
        best = results[0]
        print("\n" + "-" * 80)
        print(f"BEST PARAMS: Entry >= {best.params['entry']}, Stop = {best.params['stop']}%, "
              f"Target = {best.params['target']}%")

    print("=" * 80)
    return results


# =============================================================================
# WATCHLIST OPTIMIZATION
# =============================================================================

ASSET_CLASSES = {
    'SPY': 'US_INDEX', 'QQQ': 'US_INDEX', 'DIA': 'US_INDEX', 'IWM': 'US_INDEX',
    'TQQQ': 'LEVERAGED', 'SQQQ': 'LEVERAGED', 'SOXL': 'LEVERAGED', 'SOXS': 'LEVERAGED',
    'BTC-USD': 'CRYPTO', 'ETH-USD': 'CRYPTO', 'SOL-USD': 'CRYPTO',
    'IONQ': 'QUANTUM', 'RGTI': 'QUANTUM', 'QUBT': 'QUANTUM', 'ARQQ': 'QUANTUM',
    'LAZR': 'LIDAR', 'FCEL': 'CLEAN_ENERGY', 'WKHS': 'EV',
}


def optimize_watchlist(days: int = 30, top_n: int = 20, generate: bool = False,
                       as_json: bool = False) -> List[SymbolPerformance]:
    """Optimize watchlist based on performance."""
    signals = get_signals(days)
    results = get_trade_results()

    if not signals:
        print(f"No signals found for last {days} days")
        return []

    # Group by symbol
    by_symbol = defaultdict(list)
    for s in signals:
        by_symbol[s.get('symbol', 'UNKNOWN')].append(s)

    performances = []
    for symbol, sigs in by_symbol.items():
        wins = 0
        losses = 0
        total_pnl = 0

        for s in sigs:
            sid = s.get('id')
            if sid in results:
                pnl = results[sid].get('pnl', 0)
                total_pnl += pnl
                if pnl > 0:
                    wins += 1
                else:
                    losses += 1

        traded = wins + losses
        win_rate = (wins / traded * 100) if traded > 0 else 50
        avg_pnl = total_pnl / traded if traded > 0 else 0
        edge = win_rate / 100 * 1.5 - (100 - win_rate) / 100

        rec = "INCLUDE" if edge > 0.2 and win_rate > 55 else \
              "WATCH" if edge > 0 else "EXCLUDE"

        performances.append(SymbolPerformance(
            symbol=symbol,
            asset_class=ASSET_CLASSES.get(symbol, 'OTHER'),
            total_signals=len(sigs),
            traded_signals=traded,
            wins=wins,
            losses=losses,
            win_rate=win_rate,
            total_pnl=total_pnl,
            avg_pnl=avg_pnl,
            expected_edge=edge,
            recommendation=rec
        ))

    performances.sort(key=lambda x: x.expected_edge, reverse=True)

    if as_json:
        print(json.dumps([asdict(p) for p in performances], indent=2))
        return performances

    print("=" * 80)
    print(f"WATCHLIST OPTIMIZATION - {len(by_symbol)} symbols from last {days} days")
    print("=" * 80)

    print(f"\n{'Symbol':>10} {'Class':>12} {'Signals':>8} {'Traded':>7} {'WR%':>6} {'PnL':>8} {'Edge':>6} {'Rec':>8}")
    print("-" * 80)

    for p in performances[:top_n]:
        print(f"{p.symbol:>10} {p.asset_class:>12} {p.total_signals:>8} {p.traded_signals:>7} "
              f"{p.win_rate:>5.1f}% {p.total_pnl:>+7.2f} {p.expected_edge:>+5.2f} {p.recommendation:>8}")

    # Summary by recommendation
    include = [p for p in performances if p.recommendation == 'INCLUDE']
    exclude = [p for p in performances if p.recommendation == 'EXCLUDE']

    print("\n" + "-" * 80)
    print(f"INCLUDE ({len(include)}): {', '.join(p.symbol for p in include[:10])}")
    print(f"EXCLUDE ({len(exclude)}): {', '.join(p.symbol for p in exclude[:10])}")

    if generate:
        watchlist = [p.symbol for p in performances if p.recommendation == 'INCLUDE']
        print(f"\nGenerated watchlist: {watchlist}")

    print("=" * 80)
    return performances


# =============================================================================
# MAIN
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description='Unified parameter optimization',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  (default)     Filter optimization (score, quality, direction)
  filters       Filter optimization
  signals       Signal parameters (entry, stop, target)
  watchlist     Watchlist optimization (symbol selection)

Examples:
  python optimization/params.py                    # Filter optimization
  python optimization/params.py signals            # Signal params
  python optimization/params.py watchlist          # Watchlist
  python optimization/params.py --quick            # Quick mode
  python optimization/params.py --symbol SPY       # Specific symbol
        """
    )

    parser.add_argument('mode', nargs='?', default='filters',
                        choices=['filters', 'signals', 'watchlist'],
                        help='Optimization mode')
    parser.add_argument('--symbol', '-s', help='Specific symbol')
    parser.add_argument('--days', '-d', type=int, default=30)
    parser.add_argument('--quick', '-q', action='store_true', help='Quick mode')
    parser.add_argument('--top', '-n', type=int, default=20, help='Top N symbols')
    parser.add_argument('--generate', '-g', action='store_true', help='Generate watchlist')
    parser.add_argument('--export', '-e', type=str, help='Export to JSON file')
    parser.add_argument('--json', '-j', action='store_true', help='JSON output')

    args = parser.parse_args()

    if args.mode == 'signals':
        results = optimize_signals(args.days, args.symbol, args.quick, args.json)
    elif args.mode == 'watchlist':
        results = optimize_watchlist(args.days, args.top, args.generate, args.json)
    else:
        results = optimize_filters(args.days, args.symbol, args.quick, args.json)

    if args.export and results:
        with open(args.export, 'w') as f:
            json.dump([asdict(r) for r in results], f, indent=2)
        print(f"\nExported to {args.export}")


if __name__ == "__main__":
    main()
