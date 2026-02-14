"""
Tradebot Source Package
=======================
Trading bot for paper trading with multiple portfolio strategies.

Active Modules:
- analytics: Trade analytics and alpha decay detection
- calendar: Trading calendar with market hours
- core: Position types, entry filters, exit engine, sizing
- dashboard: Streamlit data loaders
- market_data: HybridFetcher (Yahoo/IBKR)
- persistence: State persistence utilities
- regime: Market and sector regime detection
- risk: Risk management and circuit breakers
- signals: Unified signal scoring system
- telegram: Telegram bot formatters and utilities
- utils: File I/O, notifications, price fetcher
"""

__version__ = "3.55.2"
