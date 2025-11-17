"""
Advanced Trading Metrics Module
================================
Professional risk and performance metrics for trading systems
"""

from .advanced_metrics import (
    CalmarRatio,
    SortinoRatio,
    OmegaRatio,
    InformationRatio,
    KellyCriterion,
    ValueAtRisk,
    ConditionalVaR,
    MaximumAdverseExcursion,
    MaximumFavorableExcursion,
    UlcerIndex,
    PainIndex,
    MetricsCalculator
)

__all__ = [
    'CalmarRatio',
    'SortinoRatio',
    'OmegaRatio',
    'InformationRatio',
    'KellyCriterion',
    'ValueAtRisk',
    'ConditionalVaR',
    'MaximumAdverseExcursion',
    'MaximumFavorableExcursion',
    'UlcerIndex',
    'PainIndex',
    'MetricsCalculator'
]

__version__ = '2.0.0'
