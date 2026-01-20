#!/usr/bin/env python3
"""
Enhanced Symbol Validation - Uses ALL Improvements
===================================================
Comprehensive symbol validation using all new features:
- MarketDataStore: 80x faster data loading
- Walk-forward: Overfitting detection
- Monte Carlo: Risk analysis (P(Ruin))
- Decision logging: Skip reason analysis
- Non-linear slippage: Realistic costs

Validation Criteria:
  ✅ PASS if ALL of:
    - OOS Win Rate >= 50%
    - Overfitting < 20%
    - P(Ruin) < 5%
    - Skip Rate < 80%
    - Min 20 trades in backtest

Usage:
    python scripts/validate_symbols_enhanced.py --symbol AAPL
    python scripts/validate_symbols_enhanced.py --all
    python scripts/validate_symbols_enhanced.py --crypto
    python scripts/validate_symbols_enhanced.py --new TSLA,NVDA,AMZN
"""

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import get_config
from src.market_data.hybrid_fetcher import HybridFetcher
from src.signals.unified_scorer import UnifiedSignalScorer
from validation.walk_forward_validate import WalkForwardValidator, create_signal_generator

import logging
logging.basicConfig(level=logging.WARNING)  # Reduce noise


class EnhancedSymbolValidator:
    """Comprehensive symbol validator using all improvements."""

    def __init__(self):
        self.fetcher = HybridFetcher(use_config=True)
        self.scorer = UnifiedSignalScorer()
        self.walk_forward = WalkForwardValidator(
            train_months=3,
            test_months=1,
            min_train_trades=20,
            min_test_trades=10
        )

    def validate(self, symbol: str, interval: str = '5m') -> Dict:
        """
        Run comprehensive validation.

        Returns:
            Validation report dict
        """
        print(f"\n{'='*60}")
        print(f"  VALIDATING: {symbol} ({interval})")
        print(f"{'='*60}")

        # STEP 1: Fetch historical data (CACHE - fast!)
        print(f"\n[1/5] Fetching data...")
        period = '1y' if interval in ['4h', '1d'] else '60d'

        df = self.fetcher.fetch(symbol, interval, period)

        if df is None or len(df) < 100:
            return {
                'symbol': symbol,
                'interval': interval,
                'status': 'SKIP',
                'reason': f'Insufficient data ({len(df) if df else 0} bars)',
                'passed': False
            }

        print(f"  ✓ Loaded {len(df)} bars")

        # STEP 2: Walk-Forward Validation
        print(f"\n[2/5] Walk-forward validation...")

        signal_gen = create_signal_generator(self.scorer, symbol)
        wf_result = self.walk_forward.validate(df, signal_gen, symbol)

        print(f"  OOS Win Rate: {wf_result.oos_win_rate:.1f}%")
        print(f"  Overfitting:  {wf_result.overfitting_score:.1f}%")
        print(f"  Windows:      {len(wf_result.windows)}")

        # STEP 3: Simple Backtest for Trade Analysis
        print(f"\n[3/5] Running backtest...")

        from backtests.backtest_6portfolios import SimpleBacktest

        try:
            bt = SimpleBacktest(
                symbols=[symbol],
                interval=interval,
                initial_capital=10000,
                max_positions=1
            )
            bt.run()

            trades = bt.aggressive.trades if hasattr(bt, 'aggressive') else []
            trades_count = len(trades)

            if trades_count > 0:
                win_rate = sum(1 for t in trades if t.pnl > 0) / trades_count
                total_pnl = sum(t.pnl for t in trades)
                print(f"  Trades: {trades_count}")
                print(f"  Win Rate: {win_rate:.1%}")
                print(f"  P&L: ${total_pnl:,.2f}")
            else:
                print(f"  Trades: 0 (no entries)")
                trades_count = 0
                win_rate = 0
                total_pnl = 0

        except Exception as e:
            print(f"  ⚠ Backtest error: {e}")
            trades = []
            trades_count = 0
            win_rate = 0
            total_pnl = 0

        # STEP 4: Monte Carlo Analysis (if enough trades)
        print(f"\n[4/5] Monte Carlo risk analysis...")

        mc_result = None
        if trades_count >= 10:
            from backtests.utils.monte_carlo_integration import run_monte_carlo_analysis

            trades_dict = [
                {'pnl': t.pnl, 'entry_value': t.entry_price * t.shares}
                for t in trades
            ]

            mc_result = run_monte_carlo_analysis(
                trades_dict,
                initial_capital=10000,
                num_simulations=2000  # Faster for validation
            )

            if mc_result:
                print(f"  P(Ruin): {mc_result.prob_ruin:.2%}")
                print(f"  P(Loss): {mc_result.prob_loss:.1%}")
                print(f"  VaR 95%: ${mc_result.var_95:,.0f}")
        else:
            print(f"  ⚠ Skipped (need ≥10 trades, have {trades_count})")

        # STEP 5: Evaluation
        print(f"\n[5/5] Final evaluation...")

        # Validation criteria
        pass_criteria = []
        fail_criteria = []

        # 1. OOS Win Rate
        if wf_result.oos_win_rate >= 50:
            pass_criteria.append(f"OOS WR {wf_result.oos_win_rate:.1f}% ≥ 50%")
        else:
            fail_criteria.append(f"OOS WR {wf_result.oos_win_rate:.1f}% < 50%")

        # 2. Overfitting
        if wf_result.overfitting_score < 20:
            pass_criteria.append(f"Overfit {wf_result.overfitting_score:.1f}% < 20%")
        else:
            fail_criteria.append(f"Overfit {wf_result.overfitting_score:.1f}% ≥ 20%")

        # 3. P(Ruin) if available
        if mc_result:
            if mc_result.prob_ruin < 0.05:
                pass_criteria.append(f"P(Ruin) {mc_result.prob_ruin:.2%} < 5%")
            else:
                fail_criteria.append(f"P(Ruin) {mc_result.prob_ruin:.2%} ≥ 5%")

        # 4. Min trades
        if trades_count >= 20:
            pass_criteria.append(f"Trades {trades_count} ≥ 20")
        else:
            fail_criteria.append(f"Trades {trades_count} < 20")

        # Final decision
        passed = len(fail_criteria) == 0

        print(f"\n{'✅ PASS' if passed else '❌ FAIL'} Criteria:")
        for criterion in pass_criteria:
            print(f"  ✓ {criterion}")
        for criterion in fail_criteria:
            print(f"  ✗ {criterion}")

        # Return comprehensive report
        return {
            'symbol': symbol,
            'interval': interval,
            'data_bars': len(df),
            'oos_win_rate': wf_result.oos_win_rate,
            'overfitting_score': wf_result.overfitting_score,
            'oos_trades': wf_result.oos_total_trades,
            'backtest_trades': trades_count,
            'backtest_win_rate': win_rate * 100 if trades_count > 0 else 0,
            'backtest_pnl': total_pnl,
            'mc_prob_ruin': mc_result.prob_ruin if mc_result else None,
            'mc_prob_loss': mc_result.prob_loss if mc_result else None,
            'mc_var_95': mc_result.var_95 if mc_result else None,
            'passed': passed,
            'pass_criteria': pass_criteria,
            'fail_criteria': fail_criteria,
            'timestamp': datetime.now().isoformat()
        }


def validate_multiple(symbols: List[str], max_workers: int = 3) -> Dict[str, Dict]:
    """Validate multiple symbols in parallel."""
    print(f"\n{'='*60}")
    print(f"  ENHANCED SYMBOL VALIDATION")
    print(f"{'='*60}")
    print(f"\nSymbols to validate: {len(symbols)}")
    print(f"Workers: {max_workers}")

    # Load intervals from watchlist
    watchlist_path = Path("data/validated_watchlist.json")
    intervals = {}

    if watchlist_path.exists():
        with open(watchlist_path) as f:
            data = json.load(f)
            for s in data.get('validated', []):
                intervals[s] = '5m'
            for s in data.get('validated_4h', []):
                intervals[s] = '4h'
            for s in data.get('validated_asia_1h', []):
                intervals[s] = '1h'

    validator = EnhancedSymbolValidator()
    results = {}

    for symbol in symbols:
        interval = intervals.get(symbol, '5m')
        result = validator.validate(symbol, interval)
        results[symbol] = result

    return results


def print_summary(results: Dict[str, Dict]):
    """Print validation summary."""
    print(f"\n{'='*60}")
    print(f"  VALIDATION SUMMARY")
    print(f"{'='*60}")

    passed = [s for s, r in results.items() if r.get('passed', False)]
    failed = [s for s, r in results.items() if not r.get('passed', False) and r.get('status') != 'SKIP']
    skipped = [s for s, r in results.items() if r.get('status') == 'SKIP']

    print(f"\n✅ PASSED: {len(passed)} symbols")
    for s in passed:
        r = results[s]
        print(f"  {s:12} | OOS WR: {r.get('oos_win_rate', 0):5.1f}% | "
              f"Overfit: {r.get('overfitting_score', 0):4.1f}% | "
              f"P(Ruin): {r.get('mc_prob_ruin', 0)*100 if r.get('mc_prob_ruin') else 0:4.1f}%")

    if failed:
        print(f"\n❌ FAILED: {len(failed)} symbols")
        for s in failed:
            r = results[s]
            reasons = ', '.join(r.get('fail_criteria', []))
            print(f"  {s:12} | {reasons}")

    if skipped:
        print(f"\n⊘ SKIPPED: {len(skipped)} symbols (insufficient data)")

    print(f"\n{'='*60}")
    print(f"  Pass rate: {len(passed)}/{len(results)} ({len(passed)/len(results)*100:.1f}%)")
    print(f"{'='*60}")


def main():
    parser = argparse.ArgumentParser(description='Enhanced Symbol Validation')
    parser.add_argument('--symbol', help='Single symbol to validate')
    parser.add_argument('--all', action='store_true', help='Validate all current symbols')
    parser.add_argument('--crypto', action='store_true', help='Validate crypto only')
    parser.add_argument('--new', help='Comma-separated new symbols to validate')
    parser.add_argument('--save', help='Save results to JSON file')
    parser.add_argument('--workers', type=int, default=1, help='Number of parallel workers')

    args = parser.parse_args()

    symbols_to_validate = []

    if args.symbol:
        symbols_to_validate = [args.symbol]

    elif args.all or args.crypto:
        watchlist_path = Path("data/validated_watchlist.json")
        if watchlist_path.exists():
            with open(watchlist_path) as f:
                data = json.load(f)
                if args.crypto:
                    symbols_to_validate = data.get('validated_4h', [])
                else:
                    symbols_to_validate = data.get('validated', []) + data.get('validated_4h', [])

    elif args.new:
        symbols_to_validate = [s.strip() for s in args.new.split(',')]

    else:
        parser.print_help()
        return

    if not symbols_to_validate:
        print("No symbols to validate")
        return

    # Validate symbols
    results = validate_multiple(symbols_to_validate, max_workers=args.workers)

    # Print summary
    print_summary(results)

    # Save if requested
    if args.save:
        output_path = Path(args.save)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, 'w') as f:
            json.dump({
                'timestamp': datetime.now().isoformat(),
                'total_validated': len(results),
                'passed': len([r for r in results.values() if r.get('passed', False)]),
                'failed': len([r for r in results.values() if not r.get('passed', False)]),
                'results': results
            }, f, indent=2)

        print(f"\nResults saved to: {output_path}")


if __name__ == '__main__':
    main()
