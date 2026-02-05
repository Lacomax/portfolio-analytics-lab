"""
Drawdown Management Module
==========================
Tools for tracking and managing portfolio drawdowns.
"""

from .manager import (
    DrawdownEvent,
    DrawdownManager,
    DrawdownMetrics,
    DrawdownSeverity,
    PositionDrawdown,
    RecoveryStatus,
    RiskAlert,
    calculate_drawdown_series,
    calculate_max_drawdown,
)

__all__ = [
    "DrawdownManager",
    "DrawdownEvent",
    "DrawdownMetrics",
    "DrawdownSeverity",
    "RecoveryStatus",
    "PositionDrawdown",
    "RiskAlert",
    "calculate_max_drawdown",
    "calculate_drawdown_series",
]
