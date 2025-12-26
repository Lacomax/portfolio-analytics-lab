"""
Options Analytics Module
========================
Options pricing, Greeks calculation, and strategy analysis.

Features:
- Black-Scholes pricing
- Greeks calculation (Delta, Gamma, Theta, Vega, Rho)
- Implied volatility solving
- Option strategy payoff analysis
- Probability calculations
- Options chain analysis
"""

from .analyzer import (
    OptionType,
    OptionContract,
    OptionGreeks,
    BlackScholes,
    ImpliedVolatility,
    OptionPayoff,
    OptionStrategy,
    OptionsAnalyzer,
)

from .chain_analyzer import OptionsChainAnalyzer
from .greeks import GreeksCalculator
from .strategies import LEAPS, Scalp, ProtectivePut

__all__ = [
    'OptionType',
    'OptionContract',
    'OptionGreeks',
    'BlackScholes',
    'ImpliedVolatility',
    'OptionPayoff',
    'OptionStrategy',
    'OptionsAnalyzer',
    'OptionsChainAnalyzer',
    'GreeksCalculator',
    'LEAPS',
    'Scalp',
    'ProtectivePut',
]
