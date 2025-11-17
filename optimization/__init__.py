"""
Advanced Optimization Module
=============================
Enhanced optimization algorithms for trading strategy parameters
"""

from .genetic_improved import ImprovedGeneticOptimizer
from .bayesian import BayesianOptimizer
from .multi_objective import MultiObjectiveOptimizer

__all__ = [
    'ImprovedGeneticOptimizer',
    'BayesianOptimizer',
    'MultiObjectiveOptimizer'
]

__version__ = '2.0.0'
