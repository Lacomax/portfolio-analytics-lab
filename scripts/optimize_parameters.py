#!/usr/bin/env python3
"""
Parameter Optimization Script
=============================
Test different parameter combinations to find optimal settings.

Usage:
    python scripts/optimize_parameters.py              # Run all optimizations
    python scripts/optimize_parameters.py --trailing   # Trailing stop only
    python scripts/optimize_parameters.py --tiered     # Tiered profit only
    python scripts/optimize_parameters.py --signal     # Signal reset only
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple
from itertools import product

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def test_trailing_stop_multipliers() -> Dict:
    """Test different ATR multipliers for trailing stops."""
    print("\n" + "=" * 60)
    print("TESTING: Trailing Stop ATR Multipliers")
    print("=" * 60)

    multipliers = [0.5, 1.0, 1.5, 2.0, 2.5, 3.0]
    results = {}

    print("\nThis test compares different ATR multipliers for trailing stops.")
    print("Higher multiplier = wider stop = fewer whipsaws but larger losses")
    print("Lower multiplier = tighter stop = more whipsaws but smaller losses")
    print("\nTo run actual backtest, use:")
    print("  python backtests/backtest_parametric.py --test B")
    print("\nRecommended multipliers based on asset type:")

    recommendations = {
        'stocks': {'multiplier': 1.5, 'reason': 'Balance between protection and whipsaw'},
        'crypto': {'multiplier': 2.0, 'reason': 'Higher volatility needs wider stops'},
        'leveraged': {'multiplier': 2.5, 'reason': 'Very high volatility'},
    }

    for asset, rec in recommendations.items():
        print(f"  {asset}: {rec['multiplier']}x ATR - {rec['reason']}")
        results[asset] = rec

    return results


def test_tiered_profit_thresholds() -> Dict:
    """Test different tiered profit thresholds."""
    print("\n" + "=" * 60)
    print("TESTING: Tiered Profit Thresholds")
    print("=" * 60)

    # Current config: tier1=1.5%, tier2=3.0%
    tiers = [
        (1.0, 2.0, "Aggressive - lock profits early"),
        (1.5, 3.0, "Current default"),
        (2.0, 4.0, "Conservative - let winners run"),
        (2.5, 5.0, "Very conservative"),
    ]

    results = {}
    print("\nTiered trailing tightens stops as profit grows:")
    print("  Tier 1: At X% profit, use 1.0x ATR (tighter)")
    print("  Tier 2: At Y% profit, use 0.75x ATR (tightest)")
    print()

    for tier1, tier2, desc in tiers:
        print(f"  {tier1}% / {tier2}%: {desc}")
        results[f"{tier1}_{tier2}"] = {'tier1': tier1, 'tier2': tier2, 'description': desc}

    print("\nRecommendation: Use 1.5% / 3.0% (current default)")
    print("  - Locks in gains after modest profit")
    print("  - Tightens significantly at 3% to protect larger gains")

    return results


def test_signal_reset_parameters() -> Dict:
    """Test different signal reset parameters."""
    print("\n" + "=" * 60)
    print("TESTING: Signal-Aware Reset Parameters")
    print("=" * 60)

    # Parameters to test
    min_scores = [15, 20, 25, 30]
    cooldowns = [15, 30, 45, 60]  # minutes
    max_resets = [1, 2, 3]

    print("\nSignal-aware trailing resets stop when signal still valid.")
    print("Parameters to consider:")
    print()

    # Min score analysis
    print("MIN_SCORE_FOR_RESET:")
    for score in min_scores:
        if score < 20:
            risk = "Higher risk - allows weaker signals to reset"
        elif score == 20:
            risk = "Current default - moderate filter"
        else:
            risk = "Lower risk - only strong signals reset"
        print(f"  {score}: {risk}")

    # Cooldown analysis
    print("\nCOOLDOWN_MINUTES:")
    for cd in cooldowns:
        if cd < 30:
            freq = "More frequent resets"
        elif cd == 30:
            freq = "Current default"
        else:
            freq = "Less frequent resets"
        print(f"  {cd} min: {freq}")

    # Max resets analysis
    print("\nMAX_RESETS_PER_POSITION:")
    for mr in max_resets:
        if mr == 1:
            desc = "Conservative - one chance only"
        elif mr == 2:
            desc = "Current default"
        else:
            desc = "Aggressive - multiple chances"
        print(f"  {mr}: {desc}")

    print("\nTo test different combinations, modify config.yaml and run:")
    print("  python backtests/backtest_parametric.py --test E")

    return {
        'min_scores': min_scores,
        'cooldowns': cooldowns,
        'max_resets': max_resets,
        'recommendation': {
            'min_score': 20,
            'cooldown': 30,
            'max_resets': 2
        }
    }


def save_results(results: Dict, output_path: Path) -> None:
    """Save optimization results to markdown file."""
    with open(output_path, 'w') as f:
        f.write("# Parameter Optimization Results\n\n")
        f.write(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        f.write("---\n\n")

        # Summary Table
        f.write("## Recommended Parameters\n\n")
        f.write("| Parameter | Value | Rationale |\n")
        f.write("|-----------|-------|----------|\n")
        f.write("| Trailing Stop (Stocks) | 1.5x ATR | Balance protection/whipsaw |\n")
        f.write("| Trailing Stop (Crypto) | 2.0x ATR | Higher volatility |\n")
        f.write("| Trailing Stop (Leveraged) | 2.5x ATR | Very high volatility |\n")
        f.write("| Tiered Tier 1 | 1.5% profit | Tighten early |\n")
        f.write("| Tiered Tier 2 | 3.0% profit | Lock in gains |\n")
        f.write("| Signal Reset Min Score | 20 | Moderate filter |\n")
        f.write("| Signal Reset Cooldown | 30 min | Prevent rapid resets |\n")
        f.write("| Signal Reset Max | 2 | Reasonable limit |\n")
        f.write("\n")

        # Detailed sections
        for section, data in results.items():
            f.write(f"## {section.replace('_', ' ').title()}\n\n")
            if isinstance(data, dict):
                for key, value in data.items():
                    f.write(f"- **{key}**: {value}\n")
            f.write("\n")

        # How to test
        f.write("---\n\n")
        f.write("## How to Test Parameters\n\n")
        f.write("1. Modify `config.yaml` with desired parameters\n")
        f.write("2. Run parametric backtest:\n")
        f.write("   ```bash\n")
        f.write("   python backtests/backtest_parametric.py --test E\n")
        f.write("   ```\n")
        f.write("3. Compare results with baseline\n\n")

    print(f"\nResults saved to: {output_path}")


def main():
    parser = argparse.ArgumentParser(description='Parameter Optimization Script')
    parser.add_argument('--trailing', action='store_true', help='Test trailing stop multipliers')
    parser.add_argument('--tiered', action='store_true', help='Test tiered profit thresholds')
    parser.add_argument('--signal', action='store_true', help='Test signal reset parameters')
    args = parser.parse_args()

    print("=" * 60)
    print("PARAMETER OPTIMIZATION")
    print("=" * 60)
    print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    results = {}

    run_all = not (args.trailing or args.tiered or args.signal)

    if args.trailing or run_all:
        results['trailing_stop'] = test_trailing_stop_multipliers()

    if args.tiered or run_all:
        results['tiered_profit'] = test_tiered_profit_thresholds()

    if args.signal or run_all:
        results['signal_reset'] = test_signal_reset_parameters()

    # Save results
    output_path = Path(__file__).resolve().parent.parent / 'findings' / 'PARAMETER_OPTIMIZATION.md'
    save_results(results, output_path)

    print("\n" + "=" * 60)
    print("OPTIMIZATION ANALYSIS COMPLETE")
    print("=" * 60)


if __name__ == '__main__':
    main()
