"""
Trading MCP Server
==================
Model Context Protocol server with 6 efficient trading tools.

Tools:
1. wait_and_check_time - Token efficiency
2. get_market_snapshot - Compact market data
3. find_similar_historical_setups - Memory queries
4. execute_trade - Trading with risk checks
5. get_portfolio_status - Portfolio summary
6. save_decision_to_memory - Decision logging

Inspired by Claude_Prophet's architecture.
"""

from .server import (
    TradingMCPServer,
    PortfolioPosition,
    RiskLimits
)

__all__ = [
    'TradingMCPServer',
    'PortfolioPosition',
    'RiskLimits'
]

__version__ = '1.0.0'
