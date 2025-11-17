#!/usr/bin/env python3
"""
IMPROVED GENETIC ALGORITHM
===========================
Enhanced genetic optimization with:
- Elitism: Preserve best individuals
- Niching: Maintain genetic diversity
- Adaptive mutation: Dynamic mutation rates
- Multi-population: Parallel evolution
"""

import numpy as np
from typing import Dict, List, Tuple, Callable, Optional
from dataclasses import dataclass
import copy


@dataclass
class GeneticConfig:
    """Configuration for genetic algorithm"""
    population_size: int = 100
    generations: int = 50
    elitism_rate: float = 0.1  # Top 10% always survive
    mutation_rate: float = 0.2
    mutation_rate_min: float = 0.05  # Minimum mutation rate
    mutation_rate_max: float = 0.4  # Maximum mutation rate
    adaptive_mutation: bool = True  # Adjust mutation rate dynamically
    crossover_rate: float = 0.8
    tournament_size: int = 5  # For tournament selection
    niching: bool = True  # Enable niching for diversity
    niching_threshold: float = 0.1  # Similarity threshold
    multi_population: bool = False  # Multiple sub-populations
    num_populations: int = 4  # Number of sub-populations
    migration_rate: float = 0.1  # Migration between populations
    migration_interval: int = 5  # Migrate every N generations


class Individual:
    """Represents an individual in the population"""

    def __init__(self, genes: Dict, fitness: float = -np.inf):
        self.genes = genes
        self.fitness = fitness
        self.age = 0  # Track how many generations it survives

    def __repr__(self):
        return f"Individual(fitness={self.fitness:.2f}, age={self.age})"

    def clone(self):
        """Create a deep copy"""
        return Individual(copy.deepcopy(self.genes), self.fitness)


class ImprovedGeneticOptimizer:
    """
    Enhanced Genetic Algorithm with advanced features
    """

    def __init__(
        self,
        parameter_space: Dict[str, Tuple[float, float]],
        fitness_function: Callable[[Dict], float],
        config: GeneticConfig = None
    ):
        """
        Args:
            parameter_space: Dict mapping parameter names to (min, max) ranges
            fitness_function: Function that takes parameters dict and returns fitness score
            config: Genetic algorithm configuration
        """
        self.parameter_space = parameter_space
        self.fitness_function = fitness_function
        self.config = config or GeneticConfig()

        self.population: List[Individual] = []
        self.best_individual: Optional[Individual] = None
        self.history: List[Dict] = []  # Track evolution history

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
        """Initialize population with random individuals"""
        return [self.create_individual() for _ in range(self.config.population_size)]

    def evaluate_population(self, population: List[Individual]) -> None:
        """Evaluate fitness for all individuals in population"""
        for individual in population:
            if individual.fitness == -np.inf:  # Not evaluated yet
                individual.fitness = self.fitness_function(individual.genes)

    def tournament_selection(self, population: List[Individual]) -> Individual:
        """
        Tournament selection: Select best from random subset
        More robust than roulette wheel selection
        """
        tournament = np.random.choice(
            population,
            size=min(self.config.tournament_size, len(population)),
            replace=False
        )
        return max(tournament, key=lambda x: x.fitness)

    def crossover(self, parent1: Individual, parent2: Individual) -> Individual:
        """
        Uniform crossover: Each gene comes from either parent
        """
        if np.random.random() > self.config.crossover_rate:
            return parent1.clone()

        child_genes = {}
        for key in parent1.genes.keys():
            # Randomly choose from either parent
            if np.random.random() < 0.5:
                child_genes[key] = parent1.genes[key]
            else:
                child_genes[key] = parent2.genes[key]

        return Individual(child_genes)

    def mutate(self, individual: Individual, generation: int) -> Individual:
        """
        Mutation with adaptive rate and Gaussian noise

        Args:
            individual: Individual to mutate
            generation: Current generation (for adaptive mutation)
        """
        # Calculate adaptive mutation rate
        if self.config.adaptive_mutation:
            # Start high, decrease over time
            progress = generation / self.config.generations
            mutation_rate = self.config.mutation_rate_max * (1 - progress) + \
                          self.config.mutation_rate_min * progress
        else:
            mutation_rate = self.config.mutation_rate

        mutated_genes = copy.deepcopy(individual.genes)

        for key, value in mutated_genes.items():
            if np.random.random() < mutation_rate:
                min_val, max_val = self.parameter_space[key]

                if isinstance(min_val, int) and isinstance(max_val, int):
                    # Integer parameter: Add/subtract small integer
                    delta = np.random.randint(-3, 4)
                    mutated_genes[key] = np.clip(
                        int(value + delta),
                        min_val,
                        max_val
                    )
                else:
                    # Float parameter: Gaussian noise
                    range_size = max_val - min_val
                    noise = np.random.normal(0, range_size * 0.1)
                    mutated_genes[key] = np.clip(
                        value + noise,
                        min_val,
                        max_val
                    )

        return Individual(mutated_genes)

    def calculate_diversity(self, population: List[Individual]) -> float:
        """
        Calculate genetic diversity as average pairwise distance
        """
        if len(population) < 2:
            return 0.0

        distances = []
        for i in range(len(population)):
            for j in range(i + 1, len(population)):
                dist = self._genetic_distance(population[i], population[j])
                distances.append(dist)

        return np.mean(distances) if distances else 0.0

    def _genetic_distance(self, ind1: Individual, ind2: Individual) -> float:
        """
        Calculate normalized distance between two individuals
        """
        total_distance = 0.0
        num_params = len(ind1.genes)

        for key in ind1.genes.keys():
            min_val, max_val = self.parameter_space[key]
            range_size = max_val - min_val

            if range_size > 0:
                normalized_dist = abs(ind1.genes[key] - ind2.genes[key]) / range_size
                total_distance += normalized_dist

        return total_distance / num_params if num_params > 0 else 0.0

    def niching_selection(self, population: List[Individual]) -> List[Individual]:
        """
        Niching: Ensure diversity by penalizing similar individuals
        """
        if not self.config.niching or len(population) < 2:
            return population

        # Calculate pairwise distances
        distances = np.zeros((len(population), len(population)))
        for i in range(len(population)):
            for j in range(i + 1, len(population)):
                dist = self._genetic_distance(population[i], population[j])
                distances[i, j] = dist
                distances[j, i] = dist

        # Adjust fitness based on crowding
        adjusted_population = []
        for i, individual in enumerate(population):
            # Count how many similar individuals exist
            similar_count = np.sum(distances[i] < self.config.niching_threshold)

            # Penalize fitness if too crowded
            if similar_count > 1:
                adjusted_fitness = individual.fitness / similar_count
            else:
                adjusted_fitness = individual.fitness

            adj_individual = individual.clone()
            adj_individual.fitness = adjusted_fitness
            adjusted_population.append(adj_individual)

        return adjusted_population

    def evolve_generation(self, population: List[Individual], generation: int) -> List[Individual]:
        """
        Evolve population by one generation

        Args:
            population: Current population
            generation: Current generation number

        Returns:
            New population
        """
        # Evaluate population
        self.evaluate_population(population)

        # Sort by fitness
        population.sort(key=lambda x: x.fitness, reverse=True)

        # Track best
        if self.best_individual is None or population[0].fitness > self.best_individual.fitness:
            self.best_individual = population[0].clone()

        # Apply niching if enabled
        if self.config.niching:
            selection_population = self.niching_selection(population)
        else:
            selection_population = population

        # ELITISM: Preserve top individuals
        elite_size = int(self.config.population_size * self.config.elitism_rate)
        elite = [ind.clone() for ind in population[:elite_size]]

        # Age tracking for elites
        for ind in elite:
            ind.age += 1

        # Generate offspring
        offspring = []
        while len(offspring) < self.config.population_size - elite_size:
            # Select parents using tournament selection
            parent1 = self.tournament_selection(selection_population)
            parent2 = self.tournament_selection(selection_population)

            # Crossover
            child = self.crossover(parent1, parent2)

            # Mutation
            child = self.mutate(child, generation)

            offspring.append(child)

        # New population = elite + offspring
        new_population = elite + offspring

        return new_population

    def optimize(self, verbose: bool = True) -> Tuple[Dict, float]:
        """
        Run genetic algorithm optimization

        Returns:
            (best_parameters, best_fitness)
        """
        if verbose:
            print("\n🧬 IMPROVED GENETIC ALGORITHM")
            print("=" * 70)
            print(f"Population size: {self.config.population_size}")
            print(f"Generations: {self.config.generations}")
            print(f"Elitism rate: {self.config.elitism_rate * 100:.1f}%")
            print(f"Mutation: {'Adaptive' if self.config.adaptive_mutation else 'Fixed'} "
                  f"({self.config.mutation_rate_min:.2f} - {self.config.mutation_rate_max:.2f})")
            print(f"Niching: {'Enabled' if self.config.niching else 'Disabled'}")
            print("=" * 70)

        # Initialize population
        self.population = self.initialize_population()

        # Evolution loop
        for gen in range(self.config.generations):
            # Evolve
            self.population = self.evolve_generation(self.population, gen)

            # Calculate statistics
            fitnesses = [ind.fitness for ind in self.population]
            diversity = self.calculate_diversity(self.population)

            # Track history
            gen_stats = {
                'generation': gen + 1,
                'best_fitness': max(fitnesses),
                'mean_fitness': np.mean(fitnesses),
                'std_fitness': np.std(fitnesses),
                'diversity': diversity,
                'best_individual': self.best_individual.genes.copy() if self.best_individual else None
            }
            self.history.append(gen_stats)

            # Progress
            if verbose and (gen + 1) % 5 == 0:
                print(f"\n📊 Generation {gen + 1}/{self.config.generations}")
                print(f"   Best fitness:  {max(fitnesses):>12.2f}")
                print(f"   Mean fitness:  {np.mean(fitnesses):>12.2f}")
                print(f"   Diversity:     {diversity:>12.4f}")

                if self.best_individual:
                    print(f"   Best ever:     {self.best_individual.fitness:>12.2f} (age: {self.best_individual.age})")

        if verbose:
            print("\n✅ Optimization complete!")
            print(f"🏆 Best fitness: {self.best_individual.fitness:.2f}")
            print(f"⚙️ Best parameters:")
            for key, value in self.best_individual.genes.items():
                if isinstance(value, float):
                    print(f"   {key:30} = {value:.4f}")
                else:
                    print(f"   {key:30} = {value}")

        return self.best_individual.genes, self.best_individual.fitness

    def get_pareto_front(self, objectives: List[Callable[[Dict], float]]) -> List[Individual]:
        """
        Get Pareto-optimal solutions for multi-objective optimization

        Args:
            objectives: List of objective functions (all to be maximized)

        Returns:
            List of non-dominated individuals
        """
        # Evaluate all objectives
        evaluated = []
        for individual in self.population:
            scores = [obj(individual.genes) for obj in objectives]
            evaluated.append((individual, scores))

        # Find Pareto front
        pareto_front = []
        for i, (ind1, scores1) in enumerate(evaluated):
            dominated = False
            for j, (ind2, scores2) in enumerate(evaluated):
                if i == j:
                    continue

                # Check if ind2 dominates ind1
                if all(s2 >= s1 for s1, s2 in zip(scores1, scores2)) and \
                   any(s2 > s1 for s1, s2 in zip(scores1, scores2)):
                    dominated = True
                    break

            if not dominated:
                pareto_front.append(ind1)

        return pareto_front


class MultiPopulationOptimizer(ImprovedGeneticOptimizer):
    """
    Genetic algorithm with multiple sub-populations
    Allows parallel evolution with periodic migration
    """

    def __init__(
        self,
        parameter_space: Dict[str, Tuple[float, float]],
        fitness_function: Callable[[Dict], float],
        config: GeneticConfig = None
    ):
        super().__init__(parameter_space, fitness_function, config)
        self.populations: List[List[Individual]] = []

    def initialize_populations(self) -> List[List[Individual]]:
        """Initialize multiple sub-populations"""
        pop_size = self.config.population_size // self.config.num_populations

        populations = []
        for _ in range(self.config.num_populations):
            pop = [self.create_individual() for _ in range(pop_size)]
            populations.append(pop)

        return populations

    def migrate(self, populations: List[List[Individual]]) -> List[List[Individual]]:
        """
        Migrate best individuals between populations
        """
        num_migrants = max(1, int(self.config.population_size * self.config.migration_rate / self.config.num_populations))

        # Collect best from each population
        migrants = []
        for pop in populations:
            pop.sort(key=lambda x: x.fitness, reverse=True)
            migrants.extend([ind.clone() for ind in pop[:num_migrants]])

        # Redistribute migrants randomly
        np.random.shuffle(migrants)

        new_populations = []
        for i, pop in enumerate(populations):
            # Replace worst with migrants
            pop.sort(key=lambda x: x.fitness, reverse=True)
            new_pop = pop[:-num_migrants] + migrants[i*num_migrants:(i+1)*num_migrants]
            new_populations.append(new_pop)

        return new_populations

    def optimize(self, verbose: bool = True) -> Tuple[Dict, float]:
        """
        Run multi-population genetic algorithm
        """
        if verbose:
            print("\n🧬 MULTI-POPULATION GENETIC ALGORITHM")
            print("=" * 70)
            print(f"Number of populations: {self.config.num_populations}")
            print(f"Population size each: {self.config.population_size // self.config.num_populations}")
            print(f"Migration every: {self.config.migration_interval} generations")
            print("=" * 70)

        # Initialize populations
        self.populations = self.initialize_populations()

        # Evolution loop
        for gen in range(self.config.generations):
            # Evolve each population independently
            for i in range(len(self.populations)):
                self.populations[i] = self.evolve_generation(self.populations[i], gen)

            # Periodic migration
            if (gen + 1) % self.config.migration_interval == 0:
                self.populations = self.migrate(self.populations)
                if verbose:
                    print(f"\n🔄 Migration at generation {gen + 1}")

            # Track statistics across all populations
            all_individuals = [ind for pop in self.populations for ind in pop]
            fitnesses = [ind.fitness for ind in all_individuals]

            # Update global best
            best_gen = max(all_individuals, key=lambda x: x.fitness)
            if self.best_individual is None or best_gen.fitness > self.best_individual.fitness:
                self.best_individual = best_gen.clone()

            # Progress
            if verbose and (gen + 1) % 5 == 0:
                print(f"\n📊 Generation {gen + 1}/{self.config.generations}")
                print(f"   Best fitness:  {max(fitnesses):>12.2f}")
                print(f"   Mean fitness:  {np.mean(fitnesses):>12.2f}")

        if verbose:
            print("\n✅ Multi-population optimization complete!")
            print(f"🏆 Best fitness: {self.best_individual.fitness:.2f}")

        return self.best_individual.genes, self.best_individual.fitness


if __name__ == "__main__":
    # Example usage
    def test_function(params: Dict) -> float:
        """Test function: Sphere function (minimize sum of squares)"""
        return -sum(v**2 for v in params.values())  # Negative because we maximize

    # Parameter space
    param_space = {
        'x1': (-5.0, 5.0),
        'x2': (-5.0, 5.0),
        'x3': (-5.0, 5.0)
    }

    # Configure
    config = GeneticConfig(
        population_size=50,
        generations=30,
        elitism_rate=0.15,
        adaptive_mutation=True,
        niching=True
    )

    # Optimize
    optimizer = ImprovedGeneticOptimizer(param_space, test_function, config)
    best_params, best_fitness = optimizer.optimize(verbose=True)

    print(f"\n🎯 Optimal solution found:")
    print(f"   Parameters: {best_params}")
    print(f"   Fitness: {best_fitness:.6f}")
    print(f"   (Expected near 0 for sphere function)")
