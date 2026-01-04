#!/usr/bin/env python3
"""
Symbol Re-Validation Script
============================
Automatically re-validates all symbols to ensure they're still profitable
after transaction costs. Run this monthly to maintain strategy edge.

Usage:
    python revalidate_symbols.py                # Validate all symbols
    python revalidate_symbols.py --days 90      # Use 90-day window
    python revalidate_symbols.py --export       # Export results to JSON
    python revalidate_symbols.py --update       # Update config files
"""

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

# All symbols to validate (current validated + candidates)
SYMBOLS_TO_VALIDATE = {
    # Current validated symbols
    'validated': [
        'IONQ', 'RGTI', 'QUBT', 'QBTS', 'ARQQ',  # Quantum
        'BITF', 'RIOT',  # BTC Miners
        'LAZR',  # Lidar
    ],
    # Candidates to test
    'candidates': [
        'MARA', 'CLSK', 'HIVE', 'WULF',  # Other BTC miners
        'STEM', 'LCID', 'RIVN',  # EV/clean energy
        'RKLB', 'LUNR', 'RDW', 'ASTS',  # Space
        'SOUN', 'SMCI',  # AI
    ],
    # Previously unprofitable (monitor for changes)
    'monitor': [
        'GME', 'AMC',  # Meme stocks
        'AEVA',  # Lidar
    ]
}

# Minimum thresholds for validation
MIN_PROFIT_FACTOR = 1.10  # Must be > 1.10 after costs
MIN_WIN_RATE = 55.0  # Must have > 55% win rate
MIN_ALPHA = 0.0  # Must beat buy-and-hold


def run_backtest(symbol: str, days: int = 60) -> dict:
    """Run backtest for a single symbol and parse results."""
    try:
        result = subprocess.run(
            ['python', 'backtest_signals.py', '--symbol', symbol, '--days', str(days)],
            capture_output=True,
            text=True,
            timeout=120
        )

        output = result.stdout

        # Parse key metrics from output
        metrics = {
            'symbol': symbol,
            'valid': False,
            'alpha': 0.0,
            'win_rate': 0.0,
            'profit_factor': 0.0,
            'sharpe': 0.0,
            'total_return': 0.0,
            'buy_hold': 0.0,
        }

        for line in output.split('\n'):
            if 'Alpha:' in line:
                try:
                    metrics['alpha'] = float(line.split('+')[1].replace('%', '').strip().split()[0])
                except:
                    try:
                        metrics['alpha'] = float(line.split('-')[1].replace('%', '').strip().split()[0]) * -1
                    except:
                        pass
            elif 'Win Rate:' in line:
                try:
                    metrics['win_rate'] = float(line.split(':')[1].split('%')[0].strip())
                except:
                    pass
            elif 'Profit Factor:' in line:
                try:
                    metrics['profit_factor'] = float(line.split(':')[1].strip())
                except:
                    pass
            elif 'Sharpe Ratio:' in line:
                try:
                    metrics['sharpe'] = float(line.split(':')[1].strip())
                except:
                    pass
            elif 'Total Return:' in line:
                try:
                    val = line.split(':')[1].strip().replace('%', '').replace('+', '')
                    metrics['total_return'] = float(val)
                except:
                    pass
            elif 'Buy & Hold:' in line:
                try:
                    val = line.split(':')[1].strip().replace('%', '').replace('+', '')
                    metrics['buy_hold'] = float(val)
                except:
                    pass

        # Determine if valid
        metrics['valid'] = (
            metrics['profit_factor'] >= MIN_PROFIT_FACTOR and
            metrics['win_rate'] >= MIN_WIN_RATE and
            metrics['alpha'] >= MIN_ALPHA
        )

        return metrics

    except subprocess.TimeoutExpired:
        return {'symbol': symbol, 'valid': False, 'error': 'Timeout'}
    except Exception as e:
        return {'symbol': symbol, 'valid': False, 'error': str(e)}


def validate_all(days: int = 60, categories: list = None) -> dict:
    """Validate all symbols and categorize results."""
    results = {
        'timestamp': datetime.now().isoformat(),
        'validation_days': days,
        'validated': [],
        'marginal': [],
        'unprofitable': [],
        'errors': [],
    }

    if categories is None:
        categories = ['validated', 'candidates']

    all_symbols = []
    for cat in categories:
        all_symbols.extend(SYMBOLS_TO_VALIDATE.get(cat, []))

    total = len(all_symbols)

    print(f"\n{'='*70}")
    print(f"SYMBOL RE-VALIDATION - {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"{'='*70}")
    print(f"Testing {total} symbols with {days}-day backtests")
    print(f"Thresholds: PF >= {MIN_PROFIT_FACTOR}, WR >= {MIN_WIN_RATE}%, Alpha >= {MIN_ALPHA}%")
    print(f"{'='*70}\n")

    for i, symbol in enumerate(all_symbols, 1):
        print(f"[{i}/{total}] Testing {symbol}...", end=" ", flush=True)

        metrics = run_backtest(symbol, days)

        if 'error' in metrics:
            print(f"ERROR: {metrics['error']}")
            results['errors'].append(metrics)
        elif metrics['valid']:
            print(f"✓ VALID (PF={metrics['profit_factor']:.2f}, WR={metrics['win_rate']:.1f}%, Alpha=+{metrics['alpha']:.1f}%)")
            results['validated'].append(metrics)
        elif metrics['profit_factor'] >= 1.0:
            print(f"~ MARGINAL (PF={metrics['profit_factor']:.2f}, WR={metrics['win_rate']:.1f}%, Alpha={metrics['alpha']:+.1f}%)")
            results['marginal'].append(metrics)
        else:
            print(f"✗ UNPROFITABLE (PF={metrics['profit_factor']:.2f})")
            results['unprofitable'].append(metrics)

    return results


def print_summary(results: dict):
    """Print validation summary."""
    print(f"\n{'='*70}")
    print("VALIDATION SUMMARY")
    print(f"{'='*70}")

    print(f"\n✓ VALIDATED ({len(results['validated'])} symbols):")
    for m in sorted(results['validated'], key=lambda x: x['alpha'], reverse=True):
        print(f"  {m['symbol']:<10} Alpha: +{m['alpha']:5.1f}% | WR: {m['win_rate']:4.1f}% | PF: {m['profit_factor']:.2f}")

    if results['marginal']:
        print(f"\n~ MARGINAL ({len(results['marginal'])} symbols):")
        for m in results['marginal']:
            print(f"  {m['symbol']:<10} Alpha: {m['alpha']:+5.1f}% | WR: {m['win_rate']:4.1f}% | PF: {m['profit_factor']:.2f}")

    if results['unprofitable']:
        print(f"\n✗ UNPROFITABLE ({len(results['unprofitable'])} symbols):")
        for m in results['unprofitable'][:5]:
            print(f"  {m['symbol']:<10} PF: {m['profit_factor']:.2f}")
        if len(results['unprofitable']) > 5:
            print(f"  ... and {len(results['unprofitable']) - 5} more")

    print(f"\n{'='*70}")
    print("RECOMMENDATIONS")
    print(f"{'='*70}")

    # Compare with current validated
    current_validated = set(SYMBOLS_TO_VALIDATE['validated'])
    new_validated = set(m['symbol'] for m in results['validated'])

    added = new_validated - current_validated
    removed = current_validated - new_validated

    if added:
        print(f"\n➕ ADD to validated: {', '.join(sorted(added))}")
    if removed:
        print(f"\n➖ REMOVE from validated: {', '.join(sorted(removed))}")
    if not added and not removed:
        print("\n✓ No changes needed - all symbols still valid")

    # Best performers
    if results['validated']:
        best = max(results['validated'], key=lambda x: x['alpha'])
        print(f"\n🏆 Best performer: {best['symbol']} (+{best['alpha']:.1f}% alpha)")

    print(f"{'='*70}\n")


def export_results(results: dict, filepath: str = 'validation_results.json'):
    """Export results to JSON file."""
    with open(filepath, 'w') as f:
        json.dump(results, f, indent=2, default=str)
    print(f"Results exported to: {filepath}")


def main():
    parser = argparse.ArgumentParser(
        description="Re-validate trading symbols for profitability",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python revalidate_symbols.py                # Validate current symbols
  python revalidate_symbols.py --days 90      # Use 90-day window
  python revalidate_symbols.py --all          # Include all categories
  python revalidate_symbols.py --export       # Export to JSON
        """
    )

    parser.add_argument(
        '--days', '-d',
        type=int,
        default=60,
        help='Backtest period in days (default: 60)'
    )

    parser.add_argument(
        '--all', '-a',
        action='store_true',
        help='Test all categories including candidates and monitor'
    )

    parser.add_argument(
        '--export', '-e',
        action='store_true',
        help='Export results to JSON'
    )

    parser.add_argument(
        '--output', '-o',
        type=str,
        default='validation_results.json',
        help='Output file for export (default: validation_results.json)'
    )

    args = parser.parse_args()

    categories = None
    if args.all:
        categories = ['validated', 'candidates', 'monitor']

    results = validate_all(days=args.days, categories=categories)
    print_summary(results)

    if args.export:
        export_results(results, args.output)


if __name__ == "__main__":
    main()
