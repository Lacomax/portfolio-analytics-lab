"""
Trading MCP Server
==================
Model Context Protocol server with 44 trading tools.

v2.0 - Full Claude_Prophet implementation:
- Trading Operations (6 tools)
- Market Data (10 tools)
- Options Trading (6 tools)
- Intelligence & Analysis (8 tools)
- Vector Memory (4 tools)
- Position Management (4 tools)
- Logging & Utilities (6 tools)

Inspired by Claude_Prophet's architecture.
"""

from .server import (
    TradingMCPServer,
    PortfolioPosition,
    RiskLimits
)

from .server_v2 import (
    TradingMCPServerV2,
    RiskLimits as RiskLimitsV2
)

__all__ = [
    # v1 (backward compatible)
    'TradingMCPServer',
    'PortfolioPosition',
    'RiskLimits',
    # v2 (full implementation)
    'TradingMCPServerV2',
    'RiskLimitsV2'
]

__version__ = '2.0.0'
