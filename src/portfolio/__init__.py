"""
Portfolio Optimization Module
=============================
Modern Portfolio Theory implementations for asset allocation.

Requires scipy for optimization.
"""

from .optimizer import (
    PortfolioOptimizer,
    OptimizationMethod,
    PortfolioWeights,
    EfficientFrontier,
    SCIPY_AVAILABLE
)

__all__ = [
    'PortfolioOptimizer',
    'OptimizationMethod',
    'PortfolioWeights',
    'EfficientFrontier',
    'SCIPY_AVAILABLE'
]
