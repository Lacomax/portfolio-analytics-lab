"""
Dynamic Correlation Analysis Module
====================================
Track and analyze time-varying correlations for portfolio risk management.

Features:
- Rolling correlation calculations
- Exponentially weighted correlations
- Correlation regime detection
- Correlation breakdown detection (stress periods)
- DCC-inspired dynamic correlation estimation
- Correlation-based risk metrics
"""

from .tracker import (
    CorrelationRegime,
    CorrelationBreakdown,
    CorrelationPair,
    RollingCorrelation,
    ExponentialCorrelation,
    CorrelationRegimeDetector,
    DynamicCorrelationTracker,
    CorrelationRiskAnalyzer,
)

__all__ = [
    'CorrelationRegime',
    'CorrelationBreakdown',
    'CorrelationPair',
    'RollingCorrelation',
    'ExponentialCorrelation',
    'CorrelationRegimeDetector',
    'DynamicCorrelationTracker',
    'CorrelationRiskAnalyzer',
]
