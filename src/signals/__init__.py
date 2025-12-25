"""
Signal Generator module for creating trading signals from technical indicators.
"""

from .generator import (
    SignalGenerator,
    Signal,
    SignalType,
    SignalStrength,
    Indicator,
    IndicatorType,
    SignalConfig,
)

__all__ = [
    "SignalGenerator",
    "Signal",
    "SignalType",
    "SignalStrength",
    "Indicator",
    "IndicatorType",
    "SignalConfig",
]
