"""
Portfolio Optimization Module
=============================
Modern Portfolio Theory implementations for asset allocation.

Requires scipy for optimization.
"""

from .optimizer import (
    SCIPY_AVAILABLE,
    EfficientFrontier,
    OptimizationMethod,
    PortfolioOptimizer,
    PortfolioWeights,
)

__all__ = [
    "PortfolioOptimizer",
    "OptimizationMethod",
    "PortfolioWeights",
    "EfficientFrontier",
    "SCIPY_AVAILABLE",
]
