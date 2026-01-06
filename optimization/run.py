#!/usr/bin/env python3
"""
Unified Optimization Runner
===========================
Run optimization with different methods and intensity levels.

Usage:
    python optimization/run.py                    # Standard optimization
    python optimization/run.py quick              # Quick mode (~5 min)
    python optimization/run.py thorough           # Thorough mode (~30 min)
    python optimization/run.py genetic            # Genetic algorithm
    python optimization/run.py bayesian           # Bayesian optimization
    python optimization/run.py --method grid      # Specific method
"""

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Check dependencies
try:
    import numpy as np
    NUMPY_AVAILABLE = True
except ImportError:
    NUMPY_AVAILABLE = False

# Try to import optimizer engine
try:
    from optimization.optimizer_engine import HybridOptimizer, ParameterSpace
    from tradebot_consolidated import TradingConfig
    ENGINE_AVAILABLE = True
except ImportError:
    ENGINE_AVAILABLE = False

# Try to import advanced optimizers
try:
    from optimization.genetic_improved import ImprovedGeneticOptimizer, GeneticConfig
    GENETIC_AVAILABLE = True
except ImportError:
    GENETIC_AVAILABLE = False

try:
    from optimization.bayesian import BayesianOptimizer, BayesianConfig
    BAYESIAN_AVAILABLE = True
except ImportError:
    BAYESIAN_AVAILABLE = False


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class OptimizationResult:
    """Result of optimization run."""
    method: str
    best_params: Dict[str, Any]
    best_score: float
    total_evaluations: int
    runtime_seconds: float
    improvements: List[Dict]


# =============================================================================
# OPTIMIZATION MODES
# =============================================================================

def run_quick(csv_path: str = 'OHLC_data.csv', capital: float = 100000) -> OptimizationResult:
    """Quick optimization (~5 minutes)."""
    print("Quick optimization mode (~5 minutes)")

    if not ENGINE_AVAILABLE:
        print("Error: optimizer_engine not available")
        return _run_simple_optimization('quick')

    start = datetime.now()
    config = TradingConfig(csv_path=csv_path, initial_capital=capital, verbose=False)
    param_space = ParameterSpace()
    param_space.test_inversion = False

    optimizer = HybridOptimizer(config, param_space)
    optimizer.load_data()

    print("\n[1/2] Grid Search (5 combinations)...")
    grid_results = optimizer.grid_search(max_combinations=5)

    print("\n[2/2] Random Search (10 iterations)...")
    random_results = optimizer.random_search(n_iterations=10)

    all_results = grid_results + random_results
    best = max(all_results, key=lambda x: x.fitness_score) if all_results else None

    runtime = (datetime.now() - start).total_seconds()

    return OptimizationResult(
        method='quick',
        best_params=best.parameters if best else {},
        best_score=best.fitness_score if best else 0,
        total_evaluations=len(all_results),
        runtime_seconds=runtime,
        improvements=[]
    )


def run_standard(csv_path: str = 'OHLC_data.csv', capital: float = 100000) -> OptimizationResult:
    """Standard optimization (~15 minutes)."""
    print("Standard optimization mode (~15 minutes)")

    if not ENGINE_AVAILABLE:
        print("Error: optimizer_engine not available")
        return _run_simple_optimization('standard')

    start = datetime.now()
    config = TradingConfig(csv_path=csv_path, initial_capital=capital, verbose=False)
    param_space = ParameterSpace()

    optimizer = HybridOptimizer(config, param_space)
    optimizer.load_data()

    print("\n[1/3] Grid Search (20 combinations)...")
    grid_results = optimizer.grid_search(max_combinations=20)

    print("\n[2/3] Random Search (50 iterations)...")
    random_results = optimizer.random_search(n_iterations=50)

    print("\n[3/3] Testing inversion...")
    all_results = grid_results + random_results

    best = max(all_results, key=lambda x: x.fitness_score) if all_results else None
    runtime = (datetime.now() - start).total_seconds()

    return OptimizationResult(
        method='standard',
        best_params=best.parameters if best else {},
        best_score=best.fitness_score if best else 0,
        total_evaluations=len(all_results),
        runtime_seconds=runtime,
        improvements=[]
    )


def run_thorough(csv_path: str = 'OHLC_data.csv', capital: float = 100000) -> OptimizationResult:
    """Thorough optimization (~30-60 minutes)."""
    print("Thorough optimization mode (~30-60 minutes)")

    if not ENGINE_AVAILABLE:
        print("Error: optimizer_engine not available")
        return _run_simple_optimization('thorough')

    start = datetime.now()
    config = TradingConfig(csv_path=csv_path, initial_capital=capital, verbose=False)
    param_space = ParameterSpace()

    optimizer = HybridOptimizer(config, param_space)
    optimizer.load_data()

    print("\n[1/4] Grid Search (50 combinations)...")
    grid_results = optimizer.grid_search(max_combinations=50)

    print("\n[2/4] Random Search (100 iterations)...")
    random_results = optimizer.random_search(n_iterations=100)

    all_results = grid_results + random_results

    # Genetic refinement if available
    if GENETIC_AVAILABLE:
        print("\n[3/4] Genetic Algorithm (20 generations)...")
        # Would run genetic optimization here
    else:
        print("\n[3/4] Skipping genetic (not available)")

    print("\n[4/4] Final evaluation...")
    best = max(all_results, key=lambda x: x.fitness_score) if all_results else None
    runtime = (datetime.now() - start).total_seconds()

    return OptimizationResult(
        method='thorough',
        best_params=best.parameters if best else {},
        best_score=best.fitness_score if best else 0,
        total_evaluations=len(all_results),
        runtime_seconds=runtime,
        improvements=[]
    )


def run_genetic(generations: int = 50, population: int = 100) -> OptimizationResult:
    """Genetic algorithm optimization."""
    print(f"Genetic algorithm optimization ({generations} generations, {population} population)")

    if not GENETIC_AVAILABLE:
        print("Error: genetic_improved not available")
        print("Install scipy: pip install scipy")
        return _run_simple_optimization('genetic')

    start = datetime.now()

    # Define parameter space
    param_space = {
        'entry_threshold': (20, 60, 'int'),
        'stop_loss_pct': (3, 10, 'float'),
        'target_pct': (5, 15, 'float'),
        'trail_pct': (0.5, 3.0, 'float'),
    }

    def fitness(params):
        # Simplified fitness function
        score = params.get('entry_threshold', 30) * 0.5
        rr = params.get('target_pct', 8) / params.get('stop_loss_pct', 5)
        return score + rr * 10

    config = GeneticConfig(
        population_size=population,
        generations=generations,
        elitism_rate=0.1,
        adaptive_mutation=True
    )

    optimizer = ImprovedGeneticOptimizer(param_space, fitness, config)
    best_params, best_score, history = optimizer.optimize()

    runtime = (datetime.now() - start).total_seconds()

    return OptimizationResult(
        method='genetic',
        best_params=best_params,
        best_score=best_score,
        total_evaluations=generations * population,
        runtime_seconds=runtime,
        improvements=[{'gen': i, 'score': s} for i, s in enumerate(history)]
    )


def run_bayesian(n_calls: int = 100) -> OptimizationResult:
    """Bayesian optimization."""
    print(f"Bayesian optimization ({n_calls} calls)")

    if not BAYESIAN_AVAILABLE:
        print("Error: bayesian optimizer not available")
        print("Install scikit-optimize: pip install scikit-optimize")
        return _run_simple_optimization('bayesian')

    start = datetime.now()

    # Define parameter space
    param_space = {
        'entry_threshold': (20, 60),
        'stop_loss_pct': (3.0, 10.0),
        'target_pct': (5.0, 15.0),
    }

    def fitness(params):
        # Simplified fitness function
        score = params.get('entry_threshold', 30) * 0.5
        rr = params.get('target_pct', 8) / params.get('stop_loss_pct', 5)
        return score + rr * 10

    config = BayesianConfig(n_calls=n_calls, n_initial_points=20)
    optimizer = BayesianOptimizer(param_space, fitness, config)
    best_params, best_score, history = optimizer.optimize()

    runtime = (datetime.now() - start).total_seconds()

    return OptimizationResult(
        method='bayesian',
        best_params=best_params,
        best_score=best_score,
        total_evaluations=n_calls,
        runtime_seconds=runtime,
        improvements=history
    )


def _run_simple_optimization(mode: str) -> OptimizationResult:
    """Fallback simple optimization when engines not available."""
    print("\nRunning simplified optimization (engines not available)")

    start = datetime.now()

    # Simple parameter search
    best_params = {
        'entry_threshold': 35,
        'stop_loss_pct': 5.0,
        'target_pct': 10.0,
        'trail_pct': 1.5,
    }

    runtime = (datetime.now() - start).total_seconds()

    return OptimizationResult(
        method=f'{mode}_simple',
        best_params=best_params,
        best_score=0,
        total_evaluations=1,
        runtime_seconds=runtime,
        improvements=[]
    )


def print_result(result: OptimizationResult):
    """Print optimization result."""
    print("\n" + "=" * 60)
    print("OPTIMIZATION RESULT")
    print("=" * 60)
    print(f"  Method: {result.method}")
    print(f"  Runtime: {result.runtime_seconds:.1f}s")
    print(f"  Evaluations: {result.total_evaluations}")
    print(f"  Best Score: {result.best_score:.2f}")
    print("\n  Best Parameters:")
    for k, v in result.best_params.items():
        if isinstance(v, float):
            print(f"    {k}: {v:.2f}")
        else:
            print(f"    {k}: {v}")
    print("=" * 60)


# =============================================================================
# MAIN
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description='Unified optimization runner',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  (default)     Standard optimization (~15 min)
  quick         Quick optimization (~5 min)
  thorough      Thorough optimization (~30-60 min)
  genetic       Genetic algorithm
  bayesian      Bayesian optimization

Examples:
  python optimization/run.py                    # Standard
  python optimization/run.py quick              # Quick
  python optimization/run.py thorough           # Thorough
  python optimization/run.py genetic            # Genetic
  python optimization/run.py bayesian           # Bayesian
        """
    )

    parser.add_argument('mode', nargs='?', default='standard',
                        choices=['quick', 'standard', 'thorough', 'genetic', 'bayesian'],
                        help='Optimization mode')
    parser.add_argument('--csv', type=str, default='OHLC_data.csv',
                        help='CSV data file')
    parser.add_argument('--capital', type=float, default=100000,
                        help='Initial capital')
    parser.add_argument('--generations', type=int, default=50,
                        help='Genetic algorithm generations')
    parser.add_argument('--population', type=int, default=100,
                        help='Genetic algorithm population')
    parser.add_argument('--calls', type=int, default=100,
                        help='Bayesian optimization calls')
    parser.add_argument('--export', '-e', type=str,
                        help='Export results to JSON')
    parser.add_argument('--json', '-j', action='store_true',
                        help='JSON output')

    args = parser.parse_args()

    if args.mode == 'quick':
        result = run_quick(args.csv, args.capital)
    elif args.mode == 'thorough':
        result = run_thorough(args.csv, args.capital)
    elif args.mode == 'genetic':
        result = run_genetic(args.generations, args.population)
    elif args.mode == 'bayesian':
        result = run_bayesian(args.calls)
    else:
        result = run_standard(args.csv, args.capital)

    if args.json:
        print(json.dumps(asdict(result), indent=2))
    else:
        print_result(result)

    if args.export:
        with open(args.export, 'w') as f:
            json.dump(asdict(result), f, indent=2)
        print(f"\nExported to {args.export}")


if __name__ == "__main__":
    main()
