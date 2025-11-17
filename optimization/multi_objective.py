#!/usr/bin/env python3
"""
MULTI-OBJECTIVE OPTIMIZATION
=============================
Optimize multiple objectives simultaneously using NSGA-II

For trading, we want to optimize:
- Maximize PnL
- Maximize Sharpe Ratio
- Minimize Maximum Drawdown
- Maximize Win Rate
- Minimize number of trades (reduce costs)

Returns a Pareto front of non-dominated solutions
"""

import numpy as np
from typing import Dict, List, Tuple, Callable, Optional
from dataclasses import dataclass
import copy


@dataclass
class MultiObjectiveConfig:
    """Configuration for multi-objective optimization"""
    population_size: int = 100
    generations: int = 50
    crossover_rate: float = 0.9
    mutation_rate: float = 0.1
    tournament_size: int = 2  # For selection


class Individual:
    """Individual for multi-objective optimization"""

    def __init__(self, genes: Dict):
        self.genes = genes
        self.objectives: List[float] = []  # Multiple objective scores
        self.rank: int = 0  # Pareto rank (0 = best)
        self.crowding_distance: float = 0.0  # Diversity metric

    def __repr__(self):
        return f"Individual(rank={self.rank}, objectives={self.objectives})"

    def clone(self):
        """Create a deep copy"""
        new_ind = Individual(copy.deepcopy(self.genes))
        new_ind.objectives = self.objectives.copy()
        new_ind.rank = self.rank
        new_ind.crowding_distance = self.crowding_distance
        return new_ind

    def dominates(self, other: 'Individual') -> bool:
        """
        Check if this individual dominates another

        Domination: Better or equal in all objectives AND strictly better in at least one
        """
        if not self.objectives or not other.objectives:
            return False

        better_or_equal = all(s1 >= s2 for s1, s2 in zip(self.objectives, other.objectives))
        strictly_better = any(s1 > s2 for s1, s2 in zip(self.objectives, other.objectives))

        return better_or_equal and strictly_better


class MultiObjectiveOptimizer:
    """
    NSGA-II (Non-dominated Sorting Genetic Algorithm II)

    Multi-objective optimization that returns Pareto front of solutions
    """

    def __init__(
        self,
        parameter_space: Dict[str, Tuple[float, float]],
        objective_functions: List[Callable[[Dict], float]],
        objective_names: List[str],
        config: MultiObjectiveConfig = None
    ):
        """
        Args:
            parameter_space: Dict mapping parameter names to (min, max) ranges
            objective_functions: List of objective functions (all to MAXIMIZE)
            objective_names: Names for each objective
            config: Configuration
        """
        self.parameter_space = parameter_space
        self.objective_functions = objective_functions
        self.objective_names = objective_names
        self.config = config or MultiObjectiveConfig()

        self.population: List[Individual] = []
        self.pareto_front: List[Individual] = []
        self.history: List[Dict] = []

    def create_individual(self) -> Individual:
        """Create a random individual"""
        genes = {}
        for param_name, (min_val, max_val) in self.parameter_space.items():
            if isinstance(min_val, int) and isinstance(max_val, int):
                genes[param_name] = np.random.randint(min_val, max_val + 1)
            else:
                genes[param_name] = np.random.uniform(min_val, max_val)
        return Individual(genes)

    def initialize_population(self) -> List[Individual]:
        """Initialize random population"""
        return [self.create_individual() for _ in range(self.config.population_size)]

    def evaluate_objectives(self, individual: Individual) -> None:
        """Evaluate all objectives for an individual"""
        if not individual.objectives:  # Not evaluated yet
            individual.objectives = [
                obj_func(individual.genes)
                for obj_func in self.objective_functions
            ]

    def fast_non_dominated_sort(self, population: List[Individual]) -> List[List[Individual]]:
        """
        Fast non-dominated sorting algorithm from NSGA-II

        Returns:
            List of fronts, where front[0] is Pareto optimal
        """
        # Domination counts and sets
        domination_count = {}  # How many individuals dominate this one
        dominated_set = {}  # Set of individuals this one dominates

        fronts = [[]]  # List of fronts

        for p in population:
            domination_count[id(p)] = 0
            dominated_set[id(p)] = []

            for q in population:
                if p.dominates(q):
                    dominated_set[id(p)].append(q)
                elif q.dominates(p):
                    domination_count[id(p)] += 1

            # If not dominated by anyone, belongs to first front
            if domination_count[id(p)] == 0:
                p.rank = 0
                fronts[0].append(p)

        # Build subsequent fronts
        i = 0
        while fronts[i]:
            next_front = []
            for p in fronts[i]:
                for q in dominated_set[id(p)]:
                    domination_count[id(q)] -= 1
                    if domination_count[id(q)] == 0:
                        q.rank = i + 1
                        next_front.append(q)

            i += 1
            if next_front:
                fronts.append(next_front)

        return fronts[:-1] if not fronts[-1] else fronts  # Remove empty last front

    def calculate_crowding_distance(self, front: List[Individual]) -> None:
        """
        Calculate crowding distance for individuals in a front

        Crowding distance: Average distance to neighbors in objective space
        Higher = more isolated = more diverse
        """
        if len(front) <= 2:
            for ind in front:
                ind.crowding_distance = float('inf')
            return

        num_objectives = len(front[0].objectives)

        # Initialize
        for ind in front:
            ind.crowding_distance = 0.0

        # For each objective
        for m in range(num_objectives):
            # Sort by this objective
            front.sort(key=lambda x: x.objectives[m])

            # Boundary points get infinite distance
            front[0].crowding_distance = float('inf')
            front[-1].crowding_distance = float('inf')

            # Calculate range
            obj_min = front[0].objectives[m]
            obj_max = front[-1].objectives[m]
            obj_range = obj_max - obj_min

            if obj_range == 0:
                continue

            # Calculate distance for middle points
            for i in range(1, len(front) - 1):
                distance = (front[i + 1].objectives[m] - front[i - 1].objectives[m]) / obj_range
                front[i].crowding_distance += distance

    def tournament_selection(self, population: List[Individual]) -> Individual:
        """
        Binary tournament selection based on:
        1. Pareto rank (lower is better)
        2. Crowding distance (higher is better for diversity)
        """
        tournament = np.random.choice(
            population,
            size=self.config.tournament_size,
            replace=False
        )

        # Select best based on rank, then crowding distance
        best = tournament[0]
        for candidate in tournament[1:]:
            if candidate.rank < best.rank:
                best = candidate
            elif candidate.rank == best.rank:
                if candidate.crowding_distance > best.crowding_distance:
                    best = candidate

        return best

    def crossover(self, parent1: Individual, parent2: Individual) -> Tuple[Individual, Individual]:
        """
        Simulated Binary Crossover (SBX)
        """
        if np.random.random() > self.config.crossover_rate:
            return parent1.clone(), parent2.clone()

        child1_genes = {}
        child2_genes = {}

        for key in parent1.genes.keys():
            if np.random.random() < 0.5:
                # Crossover this gene
                val1 = parent1.genes[key]
                val2 = parent2.genes[key]

                # Weighted average with random weight
                beta = np.random.uniform(0, 1)
                child1_genes[key] = beta * val1 + (1 - beta) * val2
                child2_genes[key] = (1 - beta) * val1 + beta * val2

                # Clip to valid range
                min_val, max_val = self.parameter_space[key]
                child1_genes[key] = np.clip(child1_genes[key], min_val, max_val)
                child2_genes[key] = np.clip(child2_genes[key], min_val, max_val)

                # Handle integer parameters
                if isinstance(min_val, int) and isinstance(max_val, int):
                    child1_genes[key] = int(child1_genes[key])
                    child2_genes[key] = int(child2_genes[key])
            else:
                # No crossover, inherit directly
                child1_genes[key] = parent1.genes[key]
                child2_genes[key] = parent2.genes[key]

        return Individual(child1_genes), Individual(child2_genes)

    def mutate(self, individual: Individual) -> Individual:
        """
        Polynomial mutation
        """
        mutated_genes = copy.deepcopy(individual.genes)

        for key, value in mutated_genes.items():
            if np.random.random() < self.config.mutation_rate:
                min_val, max_val = self.parameter_space[key]

                if isinstance(min_val, int) and isinstance(max_val, int):
                    # Integer: Random small change
                    delta = np.random.randint(-2, 3)
                    mutated_genes[key] = np.clip(
                        int(value + delta),
                        min_val,
                        max_val
                    )
                else:
                    # Float: Gaussian noise
                    range_size = max_val - min_val
                    noise = np.random.normal(0, range_size * 0.1)
                    mutated_genes[key] = np.clip(
                        value + noise,
                        min_val,
                        max_val
                    )

        return Individual(mutated_genes)

    def optimize(self, verbose: bool = True) -> List[Individual]:
        """
        Run NSGA-II optimization

        Returns:
            Pareto front (list of non-dominated individuals)
        """
        if verbose:
            print("\n🎯 MULTI-OBJECTIVE OPTIMIZATION (NSGA-II)")
            print("=" * 70)
            print(f"Population size: {self.config.population_size}")
            print(f"Generations: {self.config.generations}")
            print(f"Objectives: {', '.join(self.objective_names)}")
            print("=" * 70)

        # Initialize population
        self.population = self.initialize_population()

        # Evolution loop
        for gen in range(self.config.generations):
            # Evaluate objectives
            for individual in self.population:
                self.evaluate_objectives(individual)

            # Fast non-dominated sort
            fronts = self.fast_non_dominated_sort(self.population)

            # Calculate crowding distance for each front
            for front in fronts:
                self.calculate_crowding_distance(front)

            # Track Pareto front
            self.pareto_front = fronts[0] if fronts else []

            # Generate offspring
            offspring = []
            while len(offspring) < self.config.population_size:
                # Select parents
                parent1 = self.tournament_selection(self.population)
                parent2 = self.tournament_selection(self.population)

                # Crossover
                child1, child2 = self.crossover(parent1, parent2)

                # Mutation
                child1 = self.mutate(child1)
                child2 = self.mutate(child2)

                offspring.extend([child1, child2])

            # Combine parent and offspring
            combined = self.population + offspring[:self.config.population_size]

            # Evaluate offspring objectives
            for individual in combined:
                self.evaluate_objectives(individual)

            # Non-dominated sort on combined population
            fronts = self.fast_non_dominated_sort(combined)

            # Calculate crowding distance
            for front in fronts:
                self.calculate_crowding_distance(front)

            # Select next generation
            new_population = []
            for front in fronts:
                if len(new_population) + len(front) <= self.config.population_size:
                    new_population.extend(front)
                else:
                    # Sort by crowding distance and fill remaining spots
                    front.sort(key=lambda x: x.crowding_distance, reverse=True)
                    remaining = self.config.population_size - len(new_population)
                    new_population.extend(front[:remaining])
                    break

            self.population = new_population

            # Track statistics
            if verbose and (gen + 1) % 10 == 0:
                print(f"\n📊 Generation {gen + 1}/{self.config.generations}")
                print(f"   Pareto front size: {len(self.pareto_front)}")

                if self.pareto_front:
                    # Show range of objectives in Pareto front
                    for i, obj_name in enumerate(self.objective_names):
                        values = [ind.objectives[i] for ind in self.pareto_front]
                        print(f"   {obj_name:20} [{min(values):>10.2f}, {max(values):>10.2f}]")

        # Final Pareto front
        fronts = self.fast_non_dominated_sort(self.population)
        self.pareto_front = fronts[0] if fronts else []

        if verbose:
            print("\n✅ Optimization complete!")
            print(f"🏆 Pareto front size: {len(self.pareto_front)}")
            print(f"\n📊 Pareto Front Solutions:")
            self.print_pareto_front()

        return self.pareto_front

    def print_pareto_front(self, max_solutions: int = 10):
        """Print Pareto front solutions"""
        print(f"\n{'='*70}")
        print(f"PARETO FRONT ({len(self.pareto_front)} solutions)")
        print(f"{'='*70}")

        if not self.pareto_front:
            print("No solutions found")
            return

        # Header
        header = "  # |"
        for name in self.objective_names:
            header += f" {name[:12]:>12} |"
        print(header)
        print("-" * len(header))

        # Solutions
        for i, individual in enumerate(self.pareto_front[:max_solutions], 1):
            line = f"{i:3} |"
            for obj_value in individual.objectives:
                line += f" {obj_value:>12.4f} |"
            print(line)

        if len(self.pareto_front) > max_solutions:
            print(f"... ({len(self.pareto_front) - max_solutions} more solutions)")

        print(f"{'='*70}")

    def get_best_by_objective(self, objective_index: int) -> Individual:
        """
        Get best individual for a specific objective from Pareto front

        Args:
            objective_index: Index of objective to optimize

        Returns:
            Best individual for that objective
        """
        if not self.pareto_front:
            return None

        return max(self.pareto_front, key=lambda x: x.objectives[objective_index])

    def get_balanced_solution(self) -> Individual:
        """
        Get most balanced solution (best average rank across objectives)

        Returns:
            Most balanced individual from Pareto front
        """
        if not self.pareto_front:
            return None

        # Rank each individual for each objective
        num_objectives = len(self.objective_names)
        ranks = np.zeros((len(self.pareto_front), num_objectives))

        for obj_idx in range(num_objectives):
            # Sort by this objective
            sorted_front = sorted(
                enumerate(self.pareto_front),
                key=lambda x: x[1].objectives[obj_idx],
                reverse=True
            )
            # Assign ranks
            for rank, (orig_idx, _) in enumerate(sorted_front):
                ranks[orig_idx, obj_idx] = rank

        # Find individual with best average rank
        avg_ranks = ranks.mean(axis=1)
        best_idx = np.argmin(avg_ranks)

        return self.pareto_front[best_idx]

    def plot_pareto_front_2d(self, obj_idx1: int, obj_idx2: int, save_path: Optional[str] = None):
        """
        Plot 2D Pareto front

        Args:
            obj_idx1: Index of first objective (x-axis)
            obj_idx2: Index of second objective (y-axis)
            save_path: If provided, save plot to this path
        """
        try:
            import matplotlib.pyplot as plt

            obj1_values = [ind.objectives[obj_idx1] for ind in self.pareto_front]
            obj2_values = [ind.objectives[obj_idx2] for ind in self.pareto_front]

            plt.figure(figsize=(10, 6))
            plt.scatter(obj1_values, obj2_values, c='blue', s=50, alpha=0.6, edgecolors='black')
            plt.xlabel(self.objective_names[obj_idx1])
            plt.ylabel(self.objective_names[obj_idx2])
            plt.title("Pareto Front")
            plt.grid(True, alpha=0.3)

            if save_path:
                plt.savefig(save_path, dpi=300, bbox_inches='tight')
                print(f"💾 Plot saved to: {save_path}")
            else:
                plt.show()

        except ImportError:
            print("⚠️ matplotlib required for plotting. Install: pip install matplotlib")

    def plot_pareto_front_3d(self, obj_idx1: int, obj_idx2: int, obj_idx3: int, save_path: Optional[str] = None):
        """
        Plot 3D Pareto front

        Args:
            obj_idx1, obj_idx2, obj_idx3: Indices of three objectives
            save_path: If provided, save plot to this path
        """
        try:
            import matplotlib.pyplot as plt
            from mpl_toolkits.mplot3d import Axes3D

            obj1_values = [ind.objectives[obj_idx1] for ind in self.pareto_front]
            obj2_values = [ind.objectives[obj_idx2] for ind in self.pareto_front]
            obj3_values = [ind.objectives[obj_idx3] for ind in self.pareto_front]

            fig = plt.figure(figsize=(12, 8))
            ax = fig.add_subplot(111, projection='3d')

            ax.scatter(obj1_values, obj2_values, obj3_values, c='blue', s=50, alpha=0.6, edgecolors='black')
            ax.set_xlabel(self.objective_names[obj_idx1])
            ax.set_ylabel(self.objective_names[obj_idx2])
            ax.set_zlabel(self.objective_names[obj_idx3])
            ax.set_title("3D Pareto Front")

            if save_path:
                plt.savefig(save_path, dpi=300, bbox_inches='tight')
                print(f"💾 Plot saved to: {save_path}")
            else:
                plt.show()

        except ImportError:
            print("⚠️ matplotlib required for plotting")


if __name__ == "__main__":
    # Example: Multi-objective trading optimization
    def objective_pnl(params: Dict) -> float:
        """Simulate PnL"""
        return params['param1'] * 100 - params['param2'] * 50

    def objective_sharpe(params: Dict) -> float:
        """Simulate Sharpe ratio"""
        return params['param1'] * 2 + params['param2'] * 1.5

    def objective_drawdown(params: Dict) -> float:
        """Simulate drawdown (maximize = minimize negative)"""
        return -(params['param1']**2 + params['param2']**2) * 0.01

    # Parameter space
    param_space = {
        'param1': (0.0, 10.0),
        'param2': (0.0, 10.0)
    }

    # Optimize
    optimizer = MultiObjectiveOptimizer(
        parameter_space=param_space,
        objective_functions=[objective_pnl, objective_sharpe, objective_drawdown],
        objective_names=['PnL', 'Sharpe', 'Min Drawdown'],
        config=MultiObjectiveConfig(population_size=50, generations=30)
    )

    pareto_front = optimizer.optimize(verbose=True)

    # Get best for each objective
    print("\n🎯 Best solutions for each objective:")
    for i, name in enumerate(optimizer.objective_names):
        best = optimizer.get_best_by_objective(i)
        print(f"   Best {name}: {best.objectives}")

    # Get balanced solution
    balanced = optimizer.get_balanced_solution()
    print(f"\n⚖️ Most balanced solution: {balanced.objectives}")
    print(f"   Parameters: {balanced.genes}")
