"""
Strategy Optimizer for Parameter Optimization and Walk-Forward Analysis.

Features:
- Parameter space definition
- Grid search and random search
- Walk-forward optimization
- Overfitting detection
- Multi-objective optimization
- Cross-validation
- Robustness testing
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple, Callable, Any, Union
import numpy as np
from threading import Lock
import itertools


class OptimizationMethod(Enum):
    """Optimization methods."""
    GRID_SEARCH = "grid_search"
    RANDOM_SEARCH = "random_search"
    BAYESIAN = "bayesian"
    GENETIC = "genetic"


class ObjectiveFunction(Enum):
    """Objective functions to optimize."""
    SHARPE_RATIO = "sharpe_ratio"
    SORTINO_RATIO = "sortino_ratio"
    CALMAR_RATIO = "calmar_ratio"
    TOTAL_RETURN = "total_return"
    PROFIT_FACTOR = "profit_factor"
    MAX_DRAWDOWN = "max_drawdown"
    WIN_RATE = "win_rate"
    CUSTOM = "custom"


@dataclass
class ParameterSpace:
    """Definition of a parameter search space."""
    name: str
    param_type: str  # "int", "float", "choice"
    low: Optional[float] = None
    high: Optional[float] = None
    step: Optional[float] = None
    choices: Optional[List[Any]] = None
    log_scale: bool = False

    def get_values(self, n_points: int = 10) -> List[Any]:
        """Get values to test."""
        if self.param_type == "choice" and self.choices:
            return self.choices

        elif self.param_type == "int":
            if self.step:
                return list(range(int(self.low), int(self.high) + 1, int(self.step)))
            else:
                return list(np.linspace(self.low, self.high, n_points, dtype=int))

        elif self.param_type == "float":
            if self.step:
                return list(np.arange(self.low, self.high + self.step / 2, self.step))
            elif self.log_scale:
                return list(np.logspace(np.log10(self.low), np.log10(self.high), n_points))
            else:
                return list(np.linspace(self.low, self.high, n_points))

        return []

    def sample(self) -> Any:
        """Random sample from parameter space."""
        if self.param_type == "choice" and self.choices:
            return np.random.choice(self.choices)

        elif self.param_type == "int":
            return int(np.random.randint(self.low, self.high + 1))

        elif self.param_type == "float":
            if self.log_scale:
                return float(np.exp(np.random.uniform(np.log(self.low), np.log(self.high))))
            else:
                return float(np.random.uniform(self.low, self.high))

        return None

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "name": self.name,
            "param_type": self.param_type,
            "low": self.low,
            "high": self.high,
            "step": self.step,
            "choices": self.choices,
            "log_scale": self.log_scale,
        }


@dataclass
class OptimizationResult:
    """Result of an optimization run."""
    parameters: Dict[str, Any]
    objective_value: float
    metrics: Dict[str, float]
    is_sample: str  # "in_sample" or "out_of_sample"
    fold: Optional[int] = None
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "parameters": self.parameters,
            "objective_value": round(self.objective_value, 6),
            "metrics": {k: round(v, 6) for k, v in self.metrics.items()},
            "is_sample": self.is_sample,
            "fold": self.fold,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class WalkForwardResult:
    """Result of walk-forward optimization."""
    windows: List[Dict]  # Each window's results
    in_sample_performance: float
    out_of_sample_performance: float
    efficiency_ratio: float  # OOS / IS ratio
    is_overfit: bool
    best_parameters_per_window: List[Dict]
    stability_score: float  # Parameter stability
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "num_windows": len(self.windows),
            "in_sample_performance": round(self.in_sample_performance, 6),
            "out_of_sample_performance": round(self.out_of_sample_performance, 6),
            "efficiency_ratio": round(self.efficiency_ratio, 4),
            "is_overfit": self.is_overfit,
            "stability_score": round(self.stability_score, 4),
            "windows": self.windows,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class OptimizerConfig:
    """Optimizer configuration."""
    # Search settings
    method: OptimizationMethod = OptimizationMethod.GRID_SEARCH
    objective: ObjectiveFunction = ObjectiveFunction.SHARPE_RATIO
    maximize: bool = True
    n_random_samples: int = 100
    n_grid_points: int = 10

    # Walk-forward
    n_folds: int = 5
    train_pct: float = 0.70
    anchored: bool = False  # Expanding window

    # Overfitting detection
    overfit_threshold: float = 0.50  # OOS should be > 50% of IS

    # Constraints
    min_trades: int = 30
    max_drawdown_limit: float = 0.25

    # Robustness
    n_bootstrap: int = 100
    confidence_level: float = 0.95


class StrategyOptimizer:
    """
    Strategy Optimizer for parameter optimization.

    Performs parameter search, walk-forward optimization,
    and overfitting detection for trading strategies.
    """

    def __init__(
        self,
        config: Optional[OptimizerConfig] = None,
    ):
        """
        Initialize the optimizer.

        Args:
            config: Optimizer configuration
        """
        self._config = config or OptimizerConfig()
        self._parameter_spaces: Dict[str, ParameterSpace] = {}
        self._results: List[OptimizationResult] = []
        self._walk_forward_results: List[WalkForwardResult] = []
        self._best_result: Optional[OptimizationResult] = None
        self._callbacks: List[Callable] = []
        self._lock = Lock()

    def add_callback(self, callback: Callable):
        """Add callback for optimization events."""
        self._callbacks.append(callback)

    def remove_callback(self, callback: Callable):
        """Remove a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _notify_callbacks(self, event: str, data: Dict):
        """Notify callbacks."""
        for callback in self._callbacks:
            try:
                callback(event, data)
            except Exception:
                pass

    def add_parameter(
        self,
        name: str,
        param_type: str,
        low: Optional[float] = None,
        high: Optional[float] = None,
        step: Optional[float] = None,
        choices: Optional[List[Any]] = None,
        log_scale: bool = False,
    ):
        """
        Add a parameter to optimize.

        Args:
            name: Parameter name
            param_type: "int", "float", or "choice"
            low: Minimum value
            high: Maximum value
            step: Step size
            choices: List of choices (for choice type)
            log_scale: Use logarithmic scale
        """
        self._parameter_spaces[name] = ParameterSpace(
            name=name,
            param_type=param_type,
            low=low,
            high=high,
            step=step,
            choices=choices,
            log_scale=log_scale,
        )

    def remove_parameter(self, name: str):
        """Remove a parameter."""
        self._parameter_spaces.pop(name, None)

    def clear_parameters(self):
        """Clear all parameters."""
        self._parameter_spaces.clear()

    def get_parameters(self) -> Dict[str, ParameterSpace]:
        """Get all parameters."""
        return self._parameter_spaces.copy()

    def optimize(
        self,
        objective_func: Callable[[Dict[str, Any]], Dict[str, float]],
        data: Any = None,
        method: Optional[OptimizationMethod] = None,
        n_iterations: Optional[int] = None,
    ) -> OptimizationResult:
        """
        Run optimization.

        Args:
            objective_func: Function that takes parameters and returns metrics dict
                           Must include key matching self._config.objective
            data: Data to pass to objective function
            method: Optimization method (or uses config default)
            n_iterations: Number of iterations for random search

        Returns:
            Best OptimizationResult
        """
        method = method or self._config.method

        if method == OptimizationMethod.GRID_SEARCH:
            results = self._grid_search(objective_func, data)

        elif method == OptimizationMethod.RANDOM_SEARCH:
            n_iter = n_iterations or self._config.n_random_samples
            results = self._random_search(objective_func, data, n_iter)

        elif method == OptimizationMethod.GENETIC:
            n_iter = n_iterations or self._config.n_random_samples
            results = self._genetic_search(objective_func, data, n_iter)

        else:
            results = self._grid_search(objective_func, data)

        # Store results
        self._results.extend(results)

        # Find best
        if self._config.maximize:
            best = max(results, key=lambda r: r.objective_value)
        else:
            best = min(results, key=lambda r: r.objective_value)

        self._best_result = best

        self._notify_callbacks("optimization_complete", best.to_dict())

        return best

    def _grid_search(
        self,
        objective_func: Callable,
        data: Any,
    ) -> List[OptimizationResult]:
        """Perform grid search."""
        # Get all parameter combinations
        param_names = list(self._parameter_spaces.keys())
        param_values = [
            self._parameter_spaces[name].get_values(self._config.n_grid_points)
            for name in param_names
        ]

        combinations = list(itertools.product(*param_values))
        results = []

        for combo in combinations:
            params = dict(zip(param_names, combo))

            try:
                metrics = objective_func(params, data) if data is not None else objective_func(params)

                objective_key = self._config.objective.value
                objective_val = metrics.get(objective_key, 0)

                # Check constraints
                if not self._check_constraints(metrics):
                    continue

                result = OptimizationResult(
                    parameters=params,
                    objective_value=objective_val,
                    metrics=metrics,
                    is_sample="in_sample",
                )
                results.append(result)

                self._notify_callbacks("iteration_complete", result.to_dict())

            except Exception:
                continue

        return results

    def _random_search(
        self,
        objective_func: Callable,
        data: Any,
        n_iterations: int,
    ) -> List[OptimizationResult]:
        """Perform random search."""
        results = []

        for _ in range(n_iterations):
            params = {
                name: space.sample()
                for name, space in self._parameter_spaces.items()
            }

            try:
                metrics = objective_func(params, data) if data is not None else objective_func(params)

                objective_key = self._config.objective.value
                objective_val = metrics.get(objective_key, 0)

                if not self._check_constraints(metrics):
                    continue

                result = OptimizationResult(
                    parameters=params,
                    objective_value=objective_val,
                    metrics=metrics,
                    is_sample="in_sample",
                )
                results.append(result)

            except Exception:
                continue

        return results

    def _genetic_search(
        self,
        objective_func: Callable,
        data: Any,
        n_generations: int,
        population_size: int = 20,
    ) -> List[OptimizationResult]:
        """Perform genetic algorithm search."""
        # Initialize population
        population = [
            {name: space.sample() for name, space in self._parameter_spaces.items()}
            for _ in range(population_size)
        ]

        all_results = []

        for gen in range(n_generations):
            # Evaluate population
            scored = []
            for params in population:
                try:
                    metrics = objective_func(params, data) if data is not None else objective_func(params)
                    objective_key = self._config.objective.value
                    score = metrics.get(objective_key, 0)

                    if self._check_constraints(metrics):
                        scored.append((params, score, metrics))

                        result = OptimizationResult(
                            parameters=params,
                            objective_value=score,
                            metrics=metrics,
                            is_sample="in_sample",
                        )
                        all_results.append(result)

                except Exception:
                    continue

            if not scored:
                break

            # Sort by score
            scored.sort(key=lambda x: x[1], reverse=self._config.maximize)

            # Select top half
            survivors = [s[0] for s in scored[:population_size // 2]]

            # Create next generation
            population = survivors.copy()

            while len(population) < population_size:
                # Crossover
                p1 = survivors[np.random.randint(len(survivors))]
                p2 = survivors[np.random.randint(len(survivors))]

                child = {}
                for name in self._parameter_spaces:
                    child[name] = p1[name] if np.random.random() < 0.5 else p2[name]

                # Mutation
                for name, space in self._parameter_spaces.items():
                    if np.random.random() < 0.1:  # 10% mutation rate
                        child[name] = space.sample()

                population.append(child)

        return all_results

    def _check_constraints(self, metrics: Dict[str, float]) -> bool:
        """Check if metrics satisfy constraints."""
        num_trades = metrics.get("num_trades", 0)
        if num_trades < self._config.min_trades:
            return False

        max_dd = metrics.get("max_drawdown", 0)
        if abs(max_dd) > self._config.max_drawdown_limit:
            return False

        return True

    def walk_forward_optimize(
        self,
        objective_func: Callable[[Dict[str, Any], Any], Dict[str, float]],
        data: List[Any],  # List of data periods
        n_folds: Optional[int] = None,
    ) -> WalkForwardResult:
        """
        Perform walk-forward optimization.

        Args:
            objective_func: Function(params, data) -> metrics dict
            data: List of data periods (chronological)
            n_folds: Number of folds

        Returns:
            WalkForwardResult
        """
        n_folds = n_folds or self._config.n_folds
        n_periods = len(data)

        if n_periods < n_folds + 1:
            raise ValueError(f"Need at least {n_folds + 1} periods for {n_folds} folds")

        windows = []
        in_sample_scores = []
        out_of_sample_scores = []
        best_params_per_window = []

        for fold in range(n_folds):
            # Calculate window boundaries
            if self._config.anchored:
                # Anchored: training starts from beginning
                train_end = int((fold + 1) / n_folds * n_periods * self._config.train_pct) + int(n_periods * (1 - self._config.train_pct) / n_folds * fold)
                train_start = 0
            else:
                # Rolling window
                window_size = n_periods // n_folds
                train_start = fold * window_size
                train_end = train_start + int(window_size * self._config.train_pct)

            test_start = train_end
            test_end = min(test_start + int(n_periods / n_folds * (1 - self._config.train_pct)) + 1, n_periods)

            if test_end <= test_start or train_end <= train_start:
                continue

            train_data = data[train_start:train_end]
            test_data = data[test_start:test_end]

            # Optimize on training data
            def train_objective(params):
                return objective_func(params, train_data)

            is_result = self.optimize(train_objective, method=OptimizationMethod.RANDOM_SEARCH)
            best_params = is_result.parameters

            # Test on out-of-sample
            try:
                oos_metrics = objective_func(best_params, test_data)
                objective_key = self._config.objective.value
                oos_score = oos_metrics.get(objective_key, 0)
            except Exception:
                oos_score = 0
                oos_metrics = {}

            oos_result = OptimizationResult(
                parameters=best_params,
                objective_value=oos_score,
                metrics=oos_metrics,
                is_sample="out_of_sample",
                fold=fold,
            )

            windows.append({
                "fold": fold,
                "train_start": train_start,
                "train_end": train_end,
                "test_start": test_start,
                "test_end": test_end,
                "in_sample": is_result.to_dict(),
                "out_of_sample": oos_result.to_dict(),
            })

            in_sample_scores.append(is_result.objective_value)
            out_of_sample_scores.append(oos_score)
            best_params_per_window.append(best_params)

        # Calculate aggregate metrics
        avg_is = np.mean(in_sample_scores) if in_sample_scores else 0
        avg_oos = np.mean(out_of_sample_scores) if out_of_sample_scores else 0
        efficiency = avg_oos / avg_is if avg_is != 0 else 0

        # Detect overfitting
        is_overfit = efficiency < self._config.overfit_threshold

        # Calculate parameter stability
        stability = self._calculate_parameter_stability(best_params_per_window)

        result = WalkForwardResult(
            windows=windows,
            in_sample_performance=float(avg_is),
            out_of_sample_performance=float(avg_oos),
            efficiency_ratio=float(efficiency),
            is_overfit=is_overfit,
            best_parameters_per_window=best_params_per_window,
            stability_score=float(stability),
        )

        self._walk_forward_results.append(result)
        self._notify_callbacks("walk_forward_complete", result.to_dict())

        return result

    def _calculate_parameter_stability(self, params_list: List[Dict]) -> float:
        """Calculate how stable parameters are across windows."""
        if len(params_list) < 2:
            return 1.0

        stabilities = []

        for param_name in params_list[0].keys():
            values = [p.get(param_name) for p in params_list if param_name in p]

            if not values or not all(isinstance(v, (int, float)) for v in values):
                continue

            values = np.array(values)
            mean_val = np.mean(values)

            if mean_val == 0:
                continue

            cv = np.std(values) / abs(mean_val)  # Coefficient of variation
            stability = 1 / (1 + cv)  # Transform to 0-1 scale
            stabilities.append(stability)

        return float(np.mean(stabilities)) if stabilities else 1.0

    def cross_validate(
        self,
        objective_func: Callable,
        data: List[Any],
        parameters: Dict[str, Any],
        n_folds: Optional[int] = None,
    ) -> Dict:
        """
        Cross-validate specific parameters.

        Args:
            objective_func: Function(params, data) -> metrics
            data: Data to split
            parameters: Parameters to test
            n_folds: Number of folds

        Returns:
            Cross-validation results
        """
        n_folds = n_folds or self._config.n_folds
        fold_size = len(data) // n_folds

        scores = []
        metrics_list = []

        for fold in range(n_folds):
            # Leave one fold out
            test_start = fold * fold_size
            test_end = (fold + 1) * fold_size

            train_data = data[:test_start] + data[test_end:]
            test_data = data[test_start:test_end]

            if not train_data or not test_data:
                continue

            try:
                metrics = objective_func(parameters, test_data)
                objective_key = self._config.objective.value
                score = metrics.get(objective_key, 0)

                scores.append(score)
                metrics_list.append(metrics)

            except Exception:
                continue

        return {
            "parameters": parameters,
            "mean_score": float(np.mean(scores)) if scores else 0,
            "std_score": float(np.std(scores)) if scores else 0,
            "min_score": float(np.min(scores)) if scores else 0,
            "max_score": float(np.max(scores)) if scores else 0,
            "n_folds": len(scores),
            "scores": scores,
        }

    def robustness_test(
        self,
        objective_func: Callable,
        data: Any,
        parameters: Dict[str, Any],
        n_bootstrap: Optional[int] = None,
    ) -> Dict:
        """
        Test parameter robustness with bootstrap sampling.

        Args:
            objective_func: Objective function
            data: Data (assumed to be array-like)
            parameters: Parameters to test
            n_bootstrap: Number of bootstrap samples

        Returns:
            Robustness results
        """
        n_bootstrap = n_bootstrap or self._config.n_bootstrap
        scores = []

        # Convert data to array if possible
        if hasattr(data, '__len__'):
            n_samples = len(data)
        else:
            return {"error": "Data must be array-like"}

        for _ in range(n_bootstrap):
            # Bootstrap sample
            indices = np.random.choice(n_samples, size=n_samples, replace=True)

            if isinstance(data, list):
                sample = [data[i] for i in indices]
            else:
                sample = data[indices]

            try:
                metrics = objective_func(parameters, sample)
                objective_key = self._config.objective.value
                score = metrics.get(objective_key, 0)
                scores.append(score)

            except Exception:
                continue

        if not scores:
            return {"error": "No valid scores"}

        ci_lower = np.percentile(scores, (1 - self._config.confidence_level) / 2 * 100)
        ci_upper = np.percentile(scores, (1 + self._config.confidence_level) / 2 * 100)

        return {
            "parameters": parameters,
            "mean_score": float(np.mean(scores)),
            "std_score": float(np.std(scores)),
            "ci_lower": float(ci_lower),
            "ci_upper": float(ci_upper),
            "n_samples": len(scores),
            "is_robust": ci_lower > 0 if self._config.maximize else ci_upper < 0,
        }

    def sensitivity_analysis(
        self,
        objective_func: Callable,
        data: Any,
        base_parameters: Dict[str, Any],
        perturbation_pct: float = 0.10,
    ) -> Dict:
        """
        Analyze sensitivity of objective to parameter changes.

        Args:
            objective_func: Objective function
            data: Data
            base_parameters: Base parameter values
            perturbation_pct: Perturbation percentage

        Returns:
            Sensitivity analysis results
        """
        # Get base score
        try:
            base_metrics = objective_func(base_parameters, data) if data is not None else objective_func(base_parameters)
            objective_key = self._config.objective.value
            base_score = base_metrics.get(objective_key, 0)
        except Exception:
            return {"error": "Failed to evaluate base parameters"}

        sensitivities = {}

        for param_name, param_value in base_parameters.items():
            if not isinstance(param_value, (int, float)):
                continue

            # Perturb up
            up_params = base_parameters.copy()
            up_params[param_name] = param_value * (1 + perturbation_pct)

            try:
                up_metrics = objective_func(up_params, data) if data is not None else objective_func(up_params)
                up_score = up_metrics.get(objective_key, 0)
            except Exception:
                up_score = base_score

            # Perturb down
            down_params = base_parameters.copy()
            down_params[param_name] = param_value * (1 - perturbation_pct)

            try:
                down_metrics = objective_func(down_params, data) if data is not None else objective_func(down_params)
                down_score = down_metrics.get(objective_key, 0)
            except Exception:
                down_score = base_score

            # Calculate sensitivity
            if base_score != 0:
                sensitivity = ((up_score - down_score) / (2 * perturbation_pct)) / abs(base_score)
            else:
                sensitivity = 0

            sensitivities[param_name] = {
                "base_value": param_value,
                "up_score": float(up_score),
                "down_score": float(down_score),
                "sensitivity": float(sensitivity),
                "is_sensitive": abs(sensitivity) > 1.0,
            }

        # Rank by sensitivity
        ranked = sorted(sensitivities.items(), key=lambda x: abs(x[1]["sensitivity"]), reverse=True)

        return {
            "base_score": float(base_score),
            "sensitivities": sensitivities,
            "most_sensitive": ranked[0][0] if ranked else None,
            "least_sensitive": ranked[-1][0] if ranked else None,
        }

    def get_best_result(self) -> Optional[OptimizationResult]:
        """Get best optimization result."""
        return self._best_result

    def get_all_results(self, limit: int = 100) -> List[OptimizationResult]:
        """Get all results."""
        return self._results[-limit:]

    def get_top_results(self, n: int = 10) -> List[OptimizationResult]:
        """Get top N results."""
        sorted_results = sorted(
            self._results,
            key=lambda r: r.objective_value,
            reverse=self._config.maximize,
        )
        return sorted_results[:n]

    def get_walk_forward_results(self) -> List[WalkForwardResult]:
        """Get walk-forward results."""
        return self._walk_forward_results

    def clear_results(self):
        """Clear all results."""
        self._results.clear()
        self._walk_forward_results.clear()
        self._best_result = None

    def summary(self) -> Dict:
        """Get optimizer summary."""
        return {
            "num_parameters": len(self._parameter_spaces),
            "parameters": list(self._parameter_spaces.keys()),
            "num_results": len(self._results),
            "num_walk_forward": len(self._walk_forward_results),
            "best_result": self._best_result.to_dict() if self._best_result else None,
            "config": {
                "method": self._config.method.value,
                "objective": self._config.objective.value,
                "maximize": self._config.maximize,
            },
        }

    def to_dict(self) -> Dict:
        """Convert optimizer state to dictionary."""
        return {
            "summary": self.summary(),
            "parameters": {k: v.to_dict() for k, v in self._parameter_spaces.items()},
            "top_results": [r.to_dict() for r in self.get_top_results(5)],
        }
