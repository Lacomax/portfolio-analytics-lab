#!/usr/bin/env python3
"""
UNIFIED OPTIMIZER
=================
Unified interface for all optimization methods

Supports:
1. Grid Search - Systematic exploration
2. Random Search - Random sampling
3. Basic Genetic - Original genetic algorithm
4. Improved Genetic - With elitism, niching, adaptive mutation
5. Bayesian - Gaussian Process optimization
6. Multi-Objective - NSGA-II for Pareto optimization
"""

import numpy as np
import pandas as pd
from typing import Dict, List, Tuple, Optional, Callable
from dataclasses import dataclass
import json
from datetime import datetime

# Import advanced optimizers
from .genetic_improved import ImprovedGeneticOptimizer, GeneticConfig
from .bayesian import BayesianOptimizer, BayesianConfig
from .multi_objective import MultiObjectiveOptimizer, MultiObjectiveConfig


@dataclass
class UnifiedConfig:
    """Configuration for unified optimizer"""
    method: str = "improved_genetic"  # grid, random, genetic, improved_genetic, bayesian, multi_objective

    # Grid search
    grid_max_combinations: int = 100

    # Random search
    random_iterations: int = 200

    # Basic genetic
    basic_population: int = 50
    basic_generations: int = 20

    # Improved genetic
    improved_population: int = 100
    improved_generations: int = 50
    improved_elitism: float = 0.15
    improved_adaptive_mutation: bool = True
    improved_niching: bool = True

    # Bayesian
    bayesian_n_calls: int = 100
    bayesian_n_initial: int = 20
    bayesian_acq_func: str = "EI"

    # Multi-objective
    multi_population: int = 100
    multi_generations: int = 50

    # General
    verbose: bool = True
    save_results: bool = True
    output_path: str = "optimization_results.json"


class UnifiedOptimizer:
    """
    Unified optimizer that provides access to all optimization methods
    """

    def __init__(
        self,
        parameter_space: Dict[str, Tuple],
        fitness_function: Callable[[Dict], float],
        config: UnifiedConfig = None
    ):
        """
        Args:
            parameter_space: Dict mapping param names to (min, max) or (min, max, 'int')
            fitness_function: Function that takes params dict and returns fitness (to maximize)
            config: Optimization configuration
        """
        self.parameter_space = parameter_space
        self.fitness_function = fitness_function
        self.config = config or UnifiedConfig()

        self.best_result: Optional[Dict] = None
        self.all_results: List[Dict] = []
        self.history: List[Dict] = []

    def optimize(self) -> Dict:
        """
        Run optimization using configured method

        Returns:
            Dict with 'parameters', 'fitness', 'method', 'timestamp'
        """
        method = self.config.method.lower()

        if self.config.verbose:
            print("\n" + "="*70)
            print(f"🚀 UNIFIED OPTIMIZER - Method: {method.upper()}")
            print("="*70)

        if method == "improved_genetic":
            result = self._optimize_improved_genetic()
        elif method == "bayesian":
            result = self._optimize_bayesian()
        elif method == "multi_objective":
            result = self._optimize_multi_objective()
        elif method == "grid":
            result = self._optimize_grid()
        elif method == "random":
            result = self._optimize_random()
        elif method == "hybrid":
            result = self._optimize_hybrid()
        else:
            raise ValueError(f"Unknown optimization method: {method}")

        # Save results
        if self.config.save_results and result:
            self._save_results(result)

        return result

    def _optimize_improved_genetic(self) -> Dict:
        """Run improved genetic algorithm"""
        genetic_config = GeneticConfig(
            population_size=self.config.improved_population,
            generations=self.config.improved_generations,
            elitism_rate=self.config.improved_elitism,
            adaptive_mutation=self.config.improved_adaptive_mutation,
            niching=self.config.improved_niching
        )

        optimizer = ImprovedGeneticOptimizer(
            self.parameter_space,
            self.fitness_function,
            genetic_config
        )

        best_params, best_fitness = optimizer.optimize(verbose=self.config.verbose)

        return {
            'method': 'improved_genetic',
            'parameters': best_params,
            'fitness': best_fitness,
            'timestamp': datetime.now().isoformat(),
            'history': optimizer.history
        }

    def _optimize_bayesian(self) -> Dict:
        """Run Bayesian optimization"""
        bayesian_config = BayesianConfig(
            n_calls=self.config.bayesian_n_calls,
            n_initial_points=self.config.bayesian_n_initial,
            acq_func=self.config.bayesian_acq_func,
            verbose=self.config.verbose
        )

        optimizer = BayesianOptimizer(
            self.parameter_space,
            self.fitness_function,
            bayesian_config
        )

        best_params, best_fitness = optimizer.optimize(verbose=self.config.verbose)

        return {
            'method': 'bayesian',
            'parameters': best_params,
            'fitness': best_fitness,
            'timestamp': datetime.now().isoformat(),
            'history': optimizer.history
        }

    def _optimize_multi_objective(self) -> Dict:
        """
        Run multi-objective optimization

        Note: For multi-objective, we need multiple fitness functions
        This method assumes fitness_function is a tuple of functions
        """
        if not isinstance(self.fitness_function, (list, tuple)):
            raise ValueError("Multi-objective optimization requires list of fitness functions")

        objective_names = [f"Objective_{i+1}" for i in range(len(self.fitness_function))]

        multi_config = MultiObjectiveConfig(
            population_size=self.config.multi_population,
            generations=self.config.multi_generations
        )

        optimizer = MultiObjectiveOptimizer(
            self.parameter_space,
            self.fitness_function,
            objective_names,
            multi_config
        )

        pareto_front = optimizer.optimize(verbose=self.config.verbose)

        # Return most balanced solution
        balanced = optimizer.get_balanced_solution()

        return {
            'method': 'multi_objective',
            'parameters': balanced.genes,
            'fitness': balanced.objectives,  # Multiple objectives
            'pareto_front_size': len(pareto_front),
            'timestamp': datetime.now().isoformat(),
            'pareto_front': [
                {'genes': ind.genes, 'objectives': ind.objectives}
                for ind in pareto_front[:20]  # Save top 20
            ]
        }

    def _optimize_grid(self) -> Dict:
        """Run grid search (simplified version)"""
        if self.config.verbose:
            print("\n🔍 GRID SEARCH")
            print("=" * 70)

        # Generate grid combinations
        param_grids = {}
        for param_name, param_range in self.parameter_space.items():
            min_val, max_val = param_range[:2]
            is_int = len(param_range) > 2 and param_range[2] == 'int'

            if is_int:
                param_grids[param_name] = list(range(min_val, max_val + 1, max(1, (max_val - min_val) // 10)))
            else:
                param_grids[param_name] = list(np.linspace(min_val, max_val, 10))

        # Generate all combinations
        import itertools
        keys = list(param_grids.keys())
        values = list(param_grids.values())
        all_combinations = list(itertools.product(*values))

        # Limit if too many
        if len(all_combinations) > self.config.grid_max_combinations:
            indices = np.random.choice(len(all_combinations), self.config.grid_max_combinations, replace=False)
            all_combinations = [all_combinations[i] for i in indices]

        if self.config.verbose:
            print(f"Testing {len(all_combinations)} combinations...")

        # Evaluate all
        results = []
        for combo in all_combinations:
            params = dict(zip(keys, combo))
            fitness = self.fitness_function(params)
            results.append({'parameters': params, 'fitness': fitness})

        # Best result
        best = max(results, key=lambda x: x['fitness'])

        if self.config.verbose:
            print(f"✅ Best fitness: {best['fitness']:.4f}")

        return {
            'method': 'grid',
            'parameters': best['parameters'],
            'fitness': best['fitness'],
            'timestamp': datetime.now().isoformat(),
            'all_results': results
        }

    def _optimize_random(self) -> Dict:
        """Run random search"""
        if self.config.verbose:
            print("\n🎲 RANDOM SEARCH")
            print("=" * 70)
            print(f"Testing {self.config.random_iterations} random configurations...")

        results = []
        for i in range(self.config.random_iterations):
            # Generate random parameters
            params = {}
            for param_name, param_range in self.parameter_space.items():
                min_val, max_val = param_range[:2]
                is_int = len(param_range) > 2 and param_range[2] == 'int'

                if is_int:
                    params[param_name] = np.random.randint(min_val, max_val + 1)
                else:
                    params[param_name] = np.random.uniform(min_val, max_val)

            # Evaluate
            fitness = self.fitness_function(params)
            results.append({'parameters': params, 'fitness': fitness})

            if self.config.verbose and (i + 1) % 20 == 0:
                best_so_far = max(results, key=lambda x: x['fitness'])
                print(f"   Progress: {i+1}/{self.config.random_iterations} - Best: {best_so_far['fitness']:.4f}")

        # Best result
        best = max(results, key=lambda x: x['fitness'])

        if self.config.verbose:
            print(f"✅ Best fitness: {best['fitness']:.4f}")

        return {
            'method': 'random',
            'parameters': best['parameters'],
            'fitness': best['fitness'],
            'timestamp': datetime.now().isoformat(),
            'all_results': results
        }

    def _optimize_hybrid(self) -> Dict:
        """
        Run hybrid optimization: Combine multiple methods

        1. Random search for initial exploration
        2. Bayesian optimization for refinement
        3. Improved genetic for final optimization
        """
        if self.config.verbose:
            print("\n🎯 HYBRID OPTIMIZATION")
            print("=" * 70)
            print("Phase 1: Random exploration")
            print("Phase 2: Bayesian refinement")
            print("Phase 3: Genetic optimization")
            print("=" * 70)

        all_results = []

        # Phase 1: Random search
        if self.config.verbose:
            print("\n📍 Phase 1: Random Search (quick exploration)")

        random_config = UnifiedConfig(method="random", random_iterations=50, verbose=False)
        random_optimizer = UnifiedOptimizer(self.parameter_space, self.fitness_function, random_config)
        random_result = random_optimizer._optimize_random()
        all_results.append(random_result)

        # Phase 2: Bayesian optimization
        if self.config.verbose:
            print("\n📍 Phase 2: Bayesian Optimization (intelligent refinement)")

        bayesian_config = UnifiedConfig(
            method="bayesian",
            bayesian_n_calls=50,
            bayesian_n_initial=10,
            verbose=False
        )
        bayesian_optimizer = UnifiedOptimizer(self.parameter_space, self.fitness_function, bayesian_config)
        bayesian_result = bayesian_optimizer._optimize_bayesian()
        all_results.append(bayesian_result)

        # Phase 3: Improved genetic
        if self.config.verbose:
            print("\n📍 Phase 3: Improved Genetic Algorithm (final optimization)")

        genetic_config = UnifiedConfig(
            method="improved_genetic",
            improved_population=50,
            improved_generations=30,
            verbose=False
        )
        genetic_optimizer = UnifiedOptimizer(self.parameter_space, self.fitness_function, genetic_config)
        genetic_result = genetic_optimizer._optimize_improved_genetic()
        all_results.append(genetic_result)

        # Find best overall
        best = max(all_results, key=lambda x: x['fitness'])

        if self.config.verbose:
            print("\n✅ Hybrid optimization complete!")
            print(f"🏆 Best method: {best['method']}")
            print(f"🏆 Best fitness: {best['fitness']:.4f}")
            print(f"\n📊 Comparison:")
            for result in all_results:
                print(f"   {result['method']:20} {result['fitness']:>12.4f}")

        return {
            'method': 'hybrid',
            'parameters': best['parameters'],
            'fitness': best['fitness'],
            'timestamp': datetime.now().isoformat(),
            'best_method': best['method'],
            'all_phase_results': all_results
        }

    def _save_results(self, result: Dict):
        """Save optimization results to file"""
        output_path = self.config.output_path

        try:
            with open(output_path, 'w') as f:
                json.dump(result, f, indent=2, default=str)

            if self.config.verbose:
                print(f"\n💾 Results saved to: {output_path}")

        except Exception as e:
            print(f"⚠️ Error saving results: {e}")

    def compare_methods(self, methods: List[str], n_runs: int = 3) -> pd.DataFrame:
        """
        Compare different optimization methods

        Args:
            methods: List of method names to compare
            n_runs: Number of runs per method (for statistical significance)

        Returns:
            DataFrame with comparison results
        """
        print("\n📊 COMPARING OPTIMIZATION METHODS")
        print("=" * 70)

        results = []

        for method in methods:
            print(f"\n🔬 Testing {method}...")

            method_results = []
            for run in range(n_runs):
                # Configure
                config = UnifiedConfig(method=method, verbose=False)
                optimizer = UnifiedOptimizer(self.parameter_space, self.fitness_function, config)

                # Run
                result = optimizer.optimize()
                method_results.append(result['fitness'])

            # Statistics
            results.append({
                'method': method,
                'mean_fitness': np.mean(method_results),
                'std_fitness': np.std(method_results),
                'min_fitness': np.min(method_results),
                'max_fitness': np.max(method_results),
                'n_runs': n_runs
            })

        # Create DataFrame
        df = pd.DataFrame(results)
        df = df.sort_values('mean_fitness', ascending=False)

        print("\n" + "=" * 70)
        print("COMPARISON RESULTS")
        print("=" * 70)
        print(df.to_string(index=False))
        print("=" * 70)

        return df


if __name__ == "__main__":
    # Example usage
    def test_fitness(params: Dict) -> float:
        """Test fitness function: Rastrigin function"""
        A = 10
        n = len(params)
        result = A * n
        for val in params.values():
            result += val**2 - A * np.cos(2 * np.pi * val)
        return -result  # Negate because we maximize (minimum is 0)

    # Parameter space
    param_space = {
        'x1': (-5.12, 5.12),
        'x2': (-5.12, 5.12),
        'x3': (-5.12, 5.12)
    }

    # Test single method
    print("=" * 70)
    print("Testing Unified Optimizer")
    print("=" * 70)

    config = UnifiedConfig(
        method="improved_genetic",
        improved_population=50,
        improved_generations=30,
        verbose=True,
        save_results=False
    )

    optimizer = UnifiedOptimizer(param_space, test_fitness, config)
    result = optimizer.optimize()

    print(f"\n🎯 Result:")
    print(f"   Fitness: {result['fitness']:.6f}")
    print(f"   Parameters: {result['parameters']}")
