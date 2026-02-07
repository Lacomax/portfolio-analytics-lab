"""
src.paper_trading - Paper Trading Portfolio Management
======================================================

Extracted from paper_trader_v4.py to reduce the 4,400+ LOC god file.

Modules:
    portfolio - Portfolio class (mutable state container for positions/trades)

Created: 2026-02-07
Purpose: Phase 1 of paper_trader_v4.py decomposition (Task #14).
"""

from src.paper_trading.portfolio import Portfolio, SignalQuality

__all__ = [
    "Portfolio",
    "SignalQuality",
]
