#!/usr/bin/env python3
"""
BAYESIAN OPTIMIZATION
=====================
Intelligent parameter search using Gaussian Processes

Advantages:
- Efficient exploration of parameter space
- Uses past evaluations to guide search
- Good for expensive function evaluations
- Balances exploration vs exploitation
"""

import numpy as np
from typing import Dict, List, Tuple, Callable, Optional
from dataclasses import dataclass

try:
    from skopt import gp_minimize
    from skopt.space import Real, Integer
    from skopt.utils import use_named_args
    from skopt import dump, load
    SKOPT_AVAILABLE = True
except ImportError:
    SKOPT_AVAILABLE = False
    print("⚠️ Warning: scikit-optimize not installed. Install with: pip install scikit-optimize")


@dataclass
class BayesianConfig:
    """Configuration for Bayesian optimization"""
    n_calls: int = 100  # Number of evaluations
    n_initial_points: int = 20  # Random points before GP model
    acq_func: str = "EI"  # Acquisition function: EI, LCB, PI, gp_hedge
    acq_optimizer: str = "auto"  # How to optimize acquisition: auto, sampling, lbfgs
    initial_point_generator: str = "random"  # random, sobol, halton, hammersly, lhs, grid
    n_jobs: int = 1  # Parallel evaluations
    random_state: int = 42
    verbose: bool = True


class BayesianOptimizer:
    """
    Bayesian Optimization using Gaussian Processes

    Uses scikit-optimize library for efficient parameter search
    """

    def __init__(
        self,
        parameter_space: Dict[str, Tuple],
        fitness_function: Callable[[Dict], float],
        config: BayesianConfig = None
    ):
        """
        Args:
            parameter_space: Dict mapping param names to (min, max) or (min, max, type)
                            type can be 'int' or 'float' (default: float)
            fitness_function: Function that takes parameters dict and returns fitness score (to maximize)
            config: Bayesian optimization configuration
        """
        if not SKOPT_AVAILABLE:
            raise ImportError("scikit-optimize required. Install: pip install scikit-optimize")

        self.parameter_space = parameter_space
        self.fitness_function = fitness_function
        self.config = config or BayesianConfig()

        # Convert parameter space to skopt format
        self.dimensions = []
        self.param_names = []
        self._build_dimensions()

        # Results
        self.optimization_result = None
        self.history: List[Dict] = []

    def _build_dimensions(self):
        """Convert parameter space to skopt dimension objects"""
        for param_name, param_range in self.parameter_space.items():
            self.param_names.append(param_name)

            if len(param_range) == 3 and param_range[2] == 'int':
                # Integer parameter
                min_val, max_val, _ = param_range
                self.dimensions.append(Integer(min_val, max_val, name=param_name))
            else:
                # Float parameter
                min_val, max_val = param_range[:2]
                self.dimensions.append(Real(min_val, max_val, name=param_name))

    def _objective_wrapper(self, *args):
        """
        Wrapper to convert skopt format to dict and handle minimization

        skopt minimizes, so we negate fitness to maximize
        """
        # Convert positional args to dict
        params = {name: value for name, value in zip(self.param_names, args)}

        # Evaluate fitness (to maximize)
        fitness = self.fitness_function(params)

        # Track history
        self.history.append({
            'params': params.copy(),
            'fitness': fitness,
            'iteration': len(self.history) + 1
        })

        # Return negative (skopt minimizes, we want to maximize)
        return -fitness

    def optimize(self, verbose: bool = None) -> Tuple[Dict, float]:
        """
        Run Bayesian optimization

        Returns:
            (best_parameters, best_fitness)
        """
        verbose = verbose if verbose is not None else self.config.verbose

        if verbose:
            print("\n🎯 BAYESIAN OPTIMIZATION")
            print("=" * 70)
            print(f"Number of evaluations: {self.config.n_calls}")
            print(f"Initial random points: {self.config.n_initial_points}")
            print(f"Acquisition function: {self.config.acq_func}")
            print(f"Parameter space:")
            for name, dim in zip(self.param_names, self.dimensions):
                print(f"   {name:30} {dim}")
            print("=" * 70)

        # Run optimization
        self.optimization_result = gp_minimize(
            func=self._objective_wrapper,
            dimensions=self.dimensions,
            acq_func=self.config.acq_func,
            n_calls=self.config.n_calls,
            n_initial_points=self.config.n_initial_points,
            initial_point_generator=self.config.initial_point_generator,
            acq_optimizer=self.config.acq_optimizer,
            random_state=self.config.random_state,
            verbose=verbose,
            n_jobs=self.config.n_jobs
        )

        # Extract best result
        best_params = {
            name: value
            for name, value in zip(self.param_names, self.optimization_result.x)
        }
        best_fitness = -self.optimization_result.fun  # Negate back (we minimized negative)

        if verbose:
            print("\n✅ Optimization complete!")
            print(f"🏆 Best fitness: {best_fitness:.4f}")
            print(f"⚙️ Best parameters:")
            for key, value in best_params.items():
                if isinstance(value, float):
                    print(f"   {key:30} = {value:.6f}")
                else:
                    print(f"   {key:30} = {value}")

            # Show convergence
            print(f"\n📈 Convergence:")
            print(f"   Initial best:    {-self.optimization_result.func_vals[0]:.4f}")
            print(f"   Final best:      {best_fitness:.4f}")
            print(f"   Improvement:     {best_fitness + self.optimization_result.func_vals[0]:.4f}")

        return best_params, best_fitness

    def get_best_n_results(self, n: int = 10) -> List[Dict]:
        """
        Get top N results from optimization history

        Returns:
            List of dicts with 'params' and 'fitness' keys
        """
        sorted_history = sorted(self.history, key=lambda x: x['fitness'], reverse=True)
        return sorted_history[:n]

    def plot_convergence(self, save_path: Optional[str] = None):
        """
        Plot optimization convergence

        Args:
            save_path: If provided, save plot to this path
        """
        try:
            from skopt.plots import plot_convergence
            import matplotlib.pyplot as plt

            fig, ax = plt.subplots(figsize=(10, 6))
            plot_convergence(self.optimization_result, ax=ax)
            ax.set_title("Bayesian Optimization Convergence")
            ax.set_xlabel("Number of evaluations")
            ax.set_ylabel("Minimum found (negative fitness)")

            if save_path:
                plt.savefig(save_path, dpi=300, bbox_inches='tight')
                print(f"💾 Convergence plot saved to: {save_path}")
            else:
                plt.show()

        except ImportError:
            print("⚠️ matplotlib required for plotting. Install: pip install matplotlib")

    def plot_evaluations(self, save_path: Optional[str] = None):
        """
        Plot parameter evaluations

        Args:
            save_path: If provided, save plot to this path
        """
        try:
            from skopt.plots import plot_evaluations
            import matplotlib.pyplot as plt

            fig = plot_evaluations(self.optimization_result)
            fig.suptitle("Parameter Evaluations")

            if save_path:
                plt.savefig(save_path, dpi=300, bbox_inches='tight')
                print(f"💾 Evaluations plot saved to: {save_path}")
            else:
                plt.show()

        except ImportError:
            print("⚠️ matplotlib required for plotting")

    def plot_objective(self, save_path: Optional[str] = None):
        """
        Plot objective function (for 1D or 2D parameter spaces)

        Args:
            save_path: If provided, save plot to this path
        """
        try:
            from skopt.plots import plot_objective
            import matplotlib.pyplot as plt

            if len(self.dimensions) > 2:
                print("⚠️ Objective plot only available for 1D or 2D parameter spaces")
                return

            fig = plot_objective(self.optimization_result)
            fig.suptitle("Objective Function")

            if save_path:
                plt.savefig(save_path, dpi=300, bbox_inches='tight')
                print(f"💾 Objective plot saved to: {save_path}")
            else:
                plt.show()

        except ImportError:
            print("⚠️ matplotlib required for plotting")

    def save_result(self, filepath: str):
        """
        Save optimization result to file

        Args:
            filepath: Path to save result (pickle format)
        """
        if self.optimization_result is None:
            print("⚠️ No optimization result to save")
            return

        dump(self.optimization_result, filepath)
        print(f"💾 Optimization result saved to: {filepath}")

    def load_result(self, filepath: str):
        """
        Load optimization result from file

        Args:
            filepath: Path to load result from
        """
        self.optimization_result = load(filepath)
        print(f"📂 Optimization result loaded from: {filepath}")


class ConstrainedBayesianOptimizer(BayesianOptimizer):
    """
    Bayesian Optimizer with parameter constraints

    Useful when parameters have dependencies (e.g., stop_loss < take_profit)
    """

    def __init__(
        self,
        parameter_space: Dict[str, Tuple],
        fitness_function: Callable[[Dict], float],
        constraint_function: Callable[[Dict], bool],
        config: BayesianConfig = None
    ):
        """
        Args:
            parameter_space: Parameter ranges
            fitness_function: Fitness function to maximize
            constraint_function: Function that returns True if parameters are valid
            config: Configuration
        """
        super().__init__(parameter_space, fitness_function, config)
        self.constraint_function = constraint_function

    def _objective_wrapper(self, *args):
        """
        Wrapper with constraint checking
        """
        # Convert to dict
        params = {name: value for name, value in zip(self.param_names, args)}

        # Check constraints
        if not self.constraint_function(params):
            # Return very bad fitness for invalid parameters
            return 1e10  # Large positive (we're minimizing)

        # Valid parameters - evaluate normally
        fitness = self.fitness_function(params)

        # Track history
        self.history.append({
            'params': params.copy(),
            'fitness': fitness,
            'iteration': len(self.history) + 1,
            'valid': True
        })

        return -fitness


# Example acquisition functions explained:
"""
Acquisition Functions:
----------------------

1. EI (Expected Improvement) - DEFAULT
   - Balances exploration vs exploitation
   - Good general purpose choice
   - Considers both mean and uncertainty

2. LCB (Lower Confidence Bound)
   - More exploitative
   - Good when you want to quickly improve
   - Less exploration of uncertain regions

3. PI (Probability of Improvement)
   - Similar to EI but simpler
   - Can be more greedy
   - Less robust than EI

4. gp_hedge
   - Automatically switches between EI, LCB, PI
   - Most robust for unknown problems
   - Slightly slower
"""


if __name__ == "__main__":
    # Example usage
    def test_function(params: Dict) -> float:
        """
        Test function: Rosenbrock function
        Minimum at (1, 1, ..., 1) with f=0
        """
        x = list(params.values())
        result = sum(100 * (x[i+1] - x[i]**2)**2 + (1 - x[i])**2 for i in range(len(x) - 1))
        # Return negative because optimizer maximizes
        return -result

    # Parameter space
    param_space = {
        'x1': (-2.0, 2.0),
        'x2': (-2.0, 2.0),
        'x3': (-2.0, 2.0)
    }

    # Configure
    config = BayesianConfig(
        n_calls=50,
        n_initial_points=10,
        acq_func="EI",
        verbose=True
    )

    # Optimize
    optimizer = BayesianOptimizer(param_space, test_function, config)
    best_params, best_fitness = optimizer.optimize()

    print(f"\n🎯 Optimal solution found:")
    print(f"   Expected: x1=1, x2=1, x3=1, fitness=0")
    print(f"   Found: {best_params}")
    print(f"   Fitness: {best_fitness:.6f}")

    # Show top 5 results
    print(f"\n📊 Top 5 results:")
    top_5 = optimizer.get_best_n_results(5)
    for i, result in enumerate(top_5, 1):
        print(f"   {i}. Fitness={result['fitness']:.6f}, Params={result['params']}")
