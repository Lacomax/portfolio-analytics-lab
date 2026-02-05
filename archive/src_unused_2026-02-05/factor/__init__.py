"""
Factor Model Module
====================
Multi-factor analysis for portfolio returns and risk attribution.

Features:
- Fama-French style factor models (3-factor, 5-factor)
- Custom factor construction
- Factor exposure analysis
- Risk attribution
- Alpha/Beta decomposition
- Factor momentum and timing
"""

from .model import (
    CustomFactorModel,
    Factor,
    FactorExposure,
    FactorModel,
    FactorPortfolioOptimizer,
    FactorReport,
    FactorReturn,
    FactorRiskAttribution,
    FactorType,
    FamaFrench3Factor,
    FamaFrench5Factor,
)

__all__ = [
    "Factor",
    "FactorType",
    "FactorExposure",
    "FactorReturn",
    "FactorModel",
    "FamaFrench3Factor",
    "FamaFrench5Factor",
    "CustomFactorModel",
    "FactorRiskAttribution",
    "FactorPortfolioOptimizer",
    "FactorReport",
]
