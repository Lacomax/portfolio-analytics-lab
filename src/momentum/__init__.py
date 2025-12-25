"""
Momentum Analysis Module
========================
Technical momentum analysis for trading signals and trend confirmation.

Features:
- RSI (Relative Strength Index)
- MACD (Moving Average Convergence Divergence)
- Stochastic Oscillator
- Rate of Change (ROC)
- Momentum indicator
- Williams %R
- Multi-timeframe momentum
- Relative Strength vs benchmark
"""

from .analyzer import (
    MomentumIndicator,
    MomentumSignal,
    MomentumStrength,
    RSIReading,
    MACDReading,
    StochasticReading,
    MomentumAnalyzer,
    RSICalculator,
    MACDCalculator,
    StochasticCalculator,
    RelativeStrengthCalculator,
    MultiTimeframeMomentum,
)

__all__ = [
    'MomentumIndicator',
    'MomentumSignal',
    'MomentumStrength',
    'RSIReading',
    'MACDReading',
    'StochasticReading',
    'MomentumAnalyzer',
    'RSICalculator',
    'MACDCalculator',
    'StochasticCalculator',
    'RelativeStrengthCalculator',
    'MultiTimeframeMomentum',
]
