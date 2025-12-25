"""
Drawdown Management Module
==========================
Tools for tracking and managing portfolio drawdowns.
"""

from .manager import (
    DrawdownManager,
    DrawdownEvent,
    DrawdownMetrics,
    DrawdownSeverity,
    RecoveryStatus,
    PositionDrawdown,
    RiskAlert,
    calculate_max_drawdown,
    calculate_drawdown_series
)

__all__ = [
    'DrawdownManager',
    'DrawdownEvent',
    'DrawdownMetrics',
    'DrawdownSeverity',
    'RecoveryStatus',
    'PositionDrawdown',
    'RiskAlert',
    'calculate_max_drawdown',
    'calculate_drawdown_series'
]
