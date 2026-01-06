#!/usr/bin/env python3
"""
Unified Exit Optimization
=========================
Optimize exit strategies (targets, trails, stops).

Usage:
    python optimization/exits.py                    # Test all strategies (default)
    python optimization/exits.py targets            # Fixed target optimization
    python optimization/exits.py trails             # Trailing stop optimization
    python optimization/exits.py stops              # Stop loss optimization
    python optimization/exits.py combined           # Combined strategy test
    python optimization/exits.py --quick            # Quick mode
"""

import argparse
import json
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Check dependencies
try:
    import numpy as np
    import pandas as pd
    import yfinance as yf
    DEPS_AVAILABLE = True
except ImportError:
    DEPS_AVAILABLE = False

# Default symbols
VALIDATED_SYMBOLS = ['IONQ', 'ARQQ', 'LAZR', 'FCEL', 'WKHS', 'RGTI', 'QUBT']


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class ExitResult:
    """Result of exit strategy test."""
    strategy: str
    params: Dict[str, Any]
    total_trades: int
    wins: int
    losses: int
    win_rate: float
    avg_pnl: float
    total_pnl: float
    max_drawdown: float
    avg_bars: float
    score: float


# =============================================================================
# EXIT SIMULATION
# =============================================================================

def simulate_exit(entry_price: float, future_prices: List[float], is_long: bool,
                  target_pct: float = None, trail_pct: float = None,
                  stop_pct: float = 8.0, max_bars: int = 20) -> Tuple[float, int, str, float]:
    """
    Simulate trade exit with given strategy.
    Returns: (exit_price, exit_bar, exit_reason, pnl_pct)
    """
    high_since_entry = entry_price
    low_since_entry = entry_price
    trail_stop = None

    for i, price in enumerate(future_prices):
        if i >= max_bars:
            # Time stop
            pnl = ((price - entry_price) / entry_price * 100) if is_long else \
                  ((entry_price - price) / entry_price * 100)
            return price, i, 'TIME_STOP', pnl

        # Update highs/lows
        high_since_entry = max(high_since_entry, price)
        low_since_entry = min(low_since_entry, price)

        # Check stop loss
        if is_long:
            pnl = (price - entry_price) / entry_price * 100
            if pnl <= -stop_pct:
                return price, i, 'STOP_LOSS', pnl
        else:
            pnl = (entry_price - price) / entry_price * 100
            if pnl <= -stop_pct:
                return price, i, 'STOP_LOSS', pnl

        # Check target
        if target_pct:
            if is_long and pnl >= target_pct:
                return price, i, 'TARGET', pnl
            elif not is_long and pnl >= target_pct:
                return price, i, 'TARGET', pnl

        # Check trailing stop
        if trail_pct:
            if is_long:
                if price >= entry_price * (1 + trail_pct / 100):
                    trail_stop = high_since_entry * (1 - trail_pct / 100)
                if trail_stop and price <= trail_stop:
                    return price, i, 'TRAIL_STOP', pnl
            else:
                if price <= entry_price * (1 - trail_pct / 100):
                    trail_stop = low_since_entry * (1 + trail_pct / 100)
                if trail_stop and price >= trail_stop:
                    return price, i, 'TRAIL_STOP', pnl

    # End of data
    final_pnl = ((future_prices[-1] - entry_price) / entry_price * 100) if is_long else \
                ((entry_price - future_prices[-1]) / entry_price * 100)
    return future_prices[-1], len(future_prices), 'END_DATA', final_pnl


def get_price_data(symbol: str, days: int = 60, interval: str = '5m') -> Optional[pd.DataFrame]:
    """Fetch price data."""
    if not DEPS_AVAILABLE:
        return None
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=f'{days}d', interval=interval)
        if df.empty:
            return None
        return df
    except Exception:
        return None


def generate_signals(df: pd.DataFrame, min_score: int = 30) -> List[Dict]:
    """Generate simple signals from price data."""
    signals = []
    closes = df['Close'].values

    for i in range(20, len(closes) - 20):
        # Simple momentum signal
        momentum = (closes[i] - closes[i-10]) / closes[i-10] * 100

        if abs(momentum) > 1:
            signals.append({
                'index': i,
                'price': closes[i],
                'is_long': momentum > 0,
                'score': abs(momentum) * 10,
                'future_prices': closes[i+1:i+21].tolist()
            })

    return signals


# =============================================================================
# OPTIMIZATION MODES
# =============================================================================

def optimize_targets(symbols: List[str] = None, quick: bool = False,
                    as_json: bool = False) -> List[ExitResult]:
    """Optimize fixed target percentages."""
    if not DEPS_AVAILABLE:
        print("Error: pandas, numpy, yfinance required")
        return []

    symbols = symbols or VALIDATED_SYMBOLS[:3 if quick else 5]
    targets = [1, 2, 3, 5, 8] if quick else [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]

    results = []
    for target in targets:
        all_trades = []

        for symbol in symbols:
            df = get_price_data(symbol)
            if df is None:
                continue

            signals = generate_signals(df)
            for sig in signals:
                if len(sig['future_prices']) < 5:
                    continue

                _, bars, reason, pnl = simulate_exit(
                    sig['price'], sig['future_prices'], sig['is_long'],
                    target_pct=target, stop_pct=8.0, max_bars=20
                )
                all_trades.append({'pnl': pnl, 'bars': bars, 'reason': reason})

        if not all_trades:
            continue

        wins = sum(1 for t in all_trades if t['pnl'] > 0)
        total = len(all_trades)
        avg_pnl = sum(t['pnl'] for t in all_trades) / total
        total_pnl = sum(t['pnl'] for t in all_trades)
        avg_bars = sum(t['bars'] for t in all_trades) / total

        results.append(ExitResult(
            strategy='FIXED_TARGET',
            params={'target_pct': target},
            total_trades=total,
            wins=wins,
            losses=total - wins,
            win_rate=wins / total * 100,
            avg_pnl=avg_pnl,
            total_pnl=total_pnl,
            max_drawdown=0,
            avg_bars=avg_bars,
            score=total_pnl * (wins / total)
        ))

    results.sort(key=lambda x: x.score, reverse=True)

    if as_json:
        print(json.dumps([asdict(r) for r in results], indent=2))
        return results

    print("=" * 70)
    print("TARGET OPTIMIZATION")
    print("=" * 70)
    print(f"\n{'Target':>8} {'Trades':>8} {'WR%':>7} {'Avg PnL':>9} {'Total':>9} {'Bars':>6}")
    print("-" * 70)

    for r in results:
        print(f"{r.params['target_pct']:>7}% {r.total_trades:>8} {r.win_rate:>6.1f}% "
              f"{r.avg_pnl:>+8.2f}% {r.total_pnl:>+8.1f}% {r.avg_bars:>5.1f}")

    if results:
        best = results[0]
        print(f"\nBEST TARGET: {best.params['target_pct']}% - WR: {best.win_rate:.1f}%, Avg: {best.avg_pnl:+.2f}%")

    print("=" * 70)
    return results


def optimize_trails(symbols: List[str] = None, quick: bool = False,
                   as_json: bool = False) -> List[ExitResult]:
    """Optimize trailing stop percentages."""
    if not DEPS_AVAILABLE:
        print("Error: pandas, numpy, yfinance required")
        return []

    symbols = symbols or VALIDATED_SYMBOLS[:3 if quick else 5]
    trails = [0.5, 1.0, 1.5, 2.0] if quick else [0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 2.5, 3.0]

    results = []
    for trail in trails:
        all_trades = []

        for symbol in symbols:
            df = get_price_data(symbol)
            if df is None:
                continue

            signals = generate_signals(df)
            for sig in signals:
                if len(sig['future_prices']) < 5:
                    continue

                _, bars, reason, pnl = simulate_exit(
                    sig['price'], sig['future_prices'], sig['is_long'],
                    trail_pct=trail, stop_pct=8.0, max_bars=30
                )
                all_trades.append({'pnl': pnl, 'bars': bars, 'reason': reason})

        if not all_trades:
            continue

        wins = sum(1 for t in all_trades if t['pnl'] > 0)
        total = len(all_trades)
        avg_pnl = sum(t['pnl'] for t in all_trades) / total
        total_pnl = sum(t['pnl'] for t in all_trades)
        avg_bars = sum(t['bars'] for t in all_trades) / total

        results.append(ExitResult(
            strategy='TRAILING_STOP',
            params={'trail_pct': trail},
            total_trades=total,
            wins=wins,
            losses=total - wins,
            win_rate=wins / total * 100,
            avg_pnl=avg_pnl,
            total_pnl=total_pnl,
            max_drawdown=0,
            avg_bars=avg_bars,
            score=total_pnl * (wins / total)
        ))

    results.sort(key=lambda x: x.score, reverse=True)

    if as_json:
        print(json.dumps([asdict(r) for r in results], indent=2))
        return results

    print("=" * 70)
    print("TRAILING STOP OPTIMIZATION")
    print("=" * 70)
    print(f"\n{'Trail':>8} {'Trades':>8} {'WR%':>7} {'Avg PnL':>9} {'Total':>9} {'Bars':>6}")
    print("-" * 70)

    for r in results:
        print(f"{r.params['trail_pct']:>7}% {r.total_trades:>8} {r.win_rate:>6.1f}% "
              f"{r.avg_pnl:>+8.2f}% {r.total_pnl:>+8.1f}% {r.avg_bars:>5.1f}")

    if results:
        best = results[0]
        print(f"\nBEST TRAIL: {best.params['trail_pct']}% - WR: {best.win_rate:.1f}%, Avg: {best.avg_pnl:+.2f}%")

    print("=" * 70)
    return results


def optimize_stops(symbols: List[str] = None, quick: bool = False,
                  as_json: bool = False) -> List[ExitResult]:
    """Optimize stop loss percentages."""
    if not DEPS_AVAILABLE:
        print("Error: pandas, numpy, yfinance required")
        return []

    symbols = symbols or VALIDATED_SYMBOLS[:3 if quick else 5]
    stops = [3, 5, 8] if quick else [2, 3, 4, 5, 6, 7, 8, 10, 12]

    results = []
    for stop in stops:
        all_trades = []

        for symbol in symbols:
            df = get_price_data(symbol)
            if df is None:
                continue

            signals = generate_signals(df)
            for sig in signals:
                if len(sig['future_prices']) < 5:
                    continue

                _, bars, reason, pnl = simulate_exit(
                    sig['price'], sig['future_prices'], sig['is_long'],
                    target_pct=10, stop_pct=stop, max_bars=20
                )
                all_trades.append({'pnl': pnl, 'bars': bars, 'reason': reason})

        if not all_trades:
            continue

        wins = sum(1 for t in all_trades if t['pnl'] > 0)
        total = len(all_trades)
        avg_pnl = sum(t['pnl'] for t in all_trades) / total
        total_pnl = sum(t['pnl'] for t in all_trades)
        avg_bars = sum(t['bars'] for t in all_trades) / total

        results.append(ExitResult(
            strategy='STOP_LOSS',
            params={'stop_pct': stop},
            total_trades=total,
            wins=wins,
            losses=total - wins,
            win_rate=wins / total * 100,
            avg_pnl=avg_pnl,
            total_pnl=total_pnl,
            max_drawdown=0,
            avg_bars=avg_bars,
            score=total_pnl * (wins / total)
        ))

    results.sort(key=lambda x: x.score, reverse=True)

    if as_json:
        print(json.dumps([asdict(r) for r in results], indent=2))
        return results

    print("=" * 70)
    print("STOP LOSS OPTIMIZATION")
    print("=" * 70)
    print(f"\n{'Stop':>8} {'Trades':>8} {'WR%':>7} {'Avg PnL':>9} {'Total':>9} {'Bars':>6}")
    print("-" * 70)

    for r in results:
        print(f"{r.params['stop_pct']:>7}% {r.total_trades:>8} {r.win_rate:>6.1f}% "
              f"{r.avg_pnl:>+8.2f}% {r.total_pnl:>+8.1f}% {r.avg_bars:>5.1f}")

    if results:
        best = results[0]
        print(f"\nBEST STOP: {best.params['stop_pct']}% - WR: {best.win_rate:.1f}%, Avg: {best.avg_pnl:+.2f}%")

    print("=" * 70)
    return results


def optimize_combined(symbols: List[str] = None, quick: bool = False,
                     as_json: bool = False) -> List[ExitResult]:
    """Test combined exit strategies."""
    if not DEPS_AVAILABLE:
        print("Error: pandas, numpy, yfinance required")
        return []

    symbols = symbols or VALIDATED_SYMBOLS[:3 if quick else 5]

    # Combined configs
    configs = [
        {'target': 5, 'stop': 5, 'trail': None, 'name': '1:1 R:R'},
        {'target': 8, 'stop': 4, 'trail': None, 'name': '2:1 R:R'},
        {'target': 10, 'stop': 5, 'trail': None, 'name': '2:1 Wide'},
        {'target': None, 'stop': 8, 'trail': 1.5, 'name': 'Trail Only'},
        {'target': 10, 'stop': 5, 'trail': 2.0, 'name': 'Target + Trail'},
    ]

    results = []
    for cfg in configs:
        all_trades = []

        for symbol in symbols:
            df = get_price_data(symbol)
            if df is None:
                continue

            signals = generate_signals(df)
            for sig in signals:
                if len(sig['future_prices']) < 5:
                    continue

                _, bars, reason, pnl = simulate_exit(
                    sig['price'], sig['future_prices'], sig['is_long'],
                    target_pct=cfg['target'], trail_pct=cfg['trail'],
                    stop_pct=cfg['stop'], max_bars=25
                )
                all_trades.append({'pnl': pnl, 'bars': bars, 'reason': reason})

        if not all_trades:
            continue

        wins = sum(1 for t in all_trades if t['pnl'] > 0)
        total = len(all_trades)
        avg_pnl = sum(t['pnl'] for t in all_trades) / total
        total_pnl = sum(t['pnl'] for t in all_trades)
        avg_bars = sum(t['bars'] for t in all_trades) / total

        results.append(ExitResult(
            strategy=cfg['name'],
            params={'target': cfg['target'], 'stop': cfg['stop'], 'trail': cfg['trail']},
            total_trades=total,
            wins=wins,
            losses=total - wins,
            win_rate=wins / total * 100,
            avg_pnl=avg_pnl,
            total_pnl=total_pnl,
            max_drawdown=0,
            avg_bars=avg_bars,
            score=total_pnl * (wins / total)
        ))

    results.sort(key=lambda x: x.score, reverse=True)

    if as_json:
        print(json.dumps([asdict(r) for r in results], indent=2))
        return results

    print("=" * 70)
    print("COMBINED EXIT STRATEGIES")
    print("=" * 70)
    print(f"\n{'Strategy':>15} {'Trades':>8} {'WR%':>7} {'Avg PnL':>9} {'Total':>9}")
    print("-" * 70)

    for r in results:
        print(f"{r.strategy:>15} {r.total_trades:>8} {r.win_rate:>6.1f}% "
              f"{r.avg_pnl:>+8.2f}% {r.total_pnl:>+8.1f}%")

    if results:
        best = results[0]
        print(f"\nBEST STRATEGY: {best.strategy} - WR: {best.win_rate:.1f}%, Avg: {best.avg_pnl:+.2f}%")

    print("=" * 70)
    return results


def optimize_all(symbols: List[str] = None, quick: bool = False,
                as_json: bool = False) -> Dict[str, List[ExitResult]]:
    """Run all exit optimizations."""
    all_results = {}

    print("\n[1/4] Testing targets...")
    all_results['targets'] = optimize_targets(symbols, quick, as_json)

    print("\n[2/4] Testing trailing stops...")
    all_results['trails'] = optimize_trails(symbols, quick, as_json)

    print("\n[3/4] Testing stop losses...")
    all_results['stops'] = optimize_stops(symbols, quick, as_json)

    print("\n[4/4] Testing combined strategies...")
    all_results['combined'] = optimize_combined(symbols, quick, as_json)

    return all_results


# =============================================================================
# MAIN
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description='Unified exit optimization',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  (default)     Test all exit strategies
  targets       Fixed target optimization
  trails        Trailing stop optimization
  stops         Stop loss optimization
  combined      Combined strategy test

Examples:
  python optimization/exits.py                    # All strategies
  python optimization/exits.py targets            # Targets only
  python optimization/exits.py trails --quick     # Quick trail test
  python optimization/exits.py combined           # Combined strategies
        """
    )

    parser.add_argument('mode', nargs='?', default='all',
                        choices=['all', 'targets', 'trails', 'stops', 'combined'],
                        help='Optimization mode')
    parser.add_argument('--symbols', '-s', nargs='+', help='Symbols to test')
    parser.add_argument('--quick', '-q', action='store_true', help='Quick mode')
    parser.add_argument('--export', '-e', type=str, help='Export to JSON')
    parser.add_argument('--json', '-j', action='store_true', help='JSON output')

    args = parser.parse_args()

    if not DEPS_AVAILABLE:
        print("Error: pandas, numpy, yfinance required")
        print("Install: pip install pandas numpy yfinance")
        return

    if args.mode == 'targets':
        results = optimize_targets(args.symbols, args.quick, args.json)
    elif args.mode == 'trails':
        results = optimize_trails(args.symbols, args.quick, args.json)
    elif args.mode == 'stops':
        results = optimize_stops(args.symbols, args.quick, args.json)
    elif args.mode == 'combined':
        results = optimize_combined(args.symbols, args.quick, args.json)
    else:
        results = optimize_all(args.symbols, args.quick, args.json)

    if args.export:
        with open(args.export, 'w') as f:
            if isinstance(results, dict):
                json.dump({k: [asdict(r) for r in v] for k, v in results.items()}, f, indent=2)
            else:
                json.dump([asdict(r) for r in results], f, indent=2)
        print(f"\nExported to {args.export}")


if __name__ == "__main__":
    main()
