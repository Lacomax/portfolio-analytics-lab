#!/usr/bin/env python3
"""
EXAMPLE 2: Parameter Optimization
==================================
Optimize strategy parameters using improved genetic algorithm
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from optimization import UnifiedOptimizer, UnifiedConfig


def evaluate_strategy(params):
    """
    Evaluate strategy with given parameters

    This would run your backtest with these parameters
    and return a fitness score (e.g., PnL, Sharpe, etc.)
    """
    # Simplified example - replace with actual backtest
    # Higher is better
    fitness = (
        params['rsi_oversold'] * 0.5 +
        params['bb_std'] * 10 -
        params['confidence_threshold'] * 20
    )
    return fitness


def main():
    print("="*70)
    print("EXAMPLE 2: Parameter Optimization")
    print("="*70)

    # Define parameter space to optimize
    param_space = {
        'rsi_period': (7, 21, 'int'),
        'rsi_oversold': (25, 45, 'int'),
        'rsi_overbought': (55, 75, 'int'),
        'bb_period': (10, 30, 'int'),
        'bb_std': (1.5, 3.0),
        'confidence_threshold': (0.15, 0.5)
    }

    # Configure optimizer
    config = UnifiedConfig(
        method="improved_genetic",  # Can be: improved_genetic, bayesian, multi_objective, hybrid
        improved_population=50,
        improved_generations=20,
        verbose=True,
        save_results=True,
        output_path="optimization_results.json"
    )

    # Run optimization
    print("\n🧬 Running optimization...")
    optimizer = UnifiedOptimizer(param_space, evaluate_strategy, config)
    result = optimizer.optimize()

    # Print results
    print("\n" + "="*70)
    print("OPTIMIZATION RESULTS")
    print("="*70)
    print(f"\n🏆 Best fitness: {result['fitness']:.4f}")
    print(f"⚙️ Best parameters:")
    for key, value in result['parameters'].items():
        if isinstance(value, float):
            print(f"   {key:30} = {value:.4f}")
        else:
            print(f"   {key:30} = {value}")

    print(f"\n✅ Results saved to: {config.output_path}")


if __name__ == "__main__":
    main()
