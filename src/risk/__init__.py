"""
Risk Management Module
======================
Portfolio risk analysis, position sizing, and monitoring.

Features:
- Risk metrics (Sharpe, Sortino, Max Drawdown, VaR)
- Position sizing (Fixed Fractional, Kelly Criterion, ATR-based)
- Real-time risk monitoring with alerts
"""

from .analytics import (
    RiskAnalyzer,
    RiskMetrics,
    RiskLevel,
    TradeRecord,
    PositionSizer,
    RiskMonitor
)

__all__ = [
    'RiskAnalyzer',
    'RiskMetrics',
    'RiskLevel',
    'TradeRecord',
    'PositionSizer',
    'RiskMonitor'
]

__version__ = '1.0.0'
