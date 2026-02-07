"""
src.paper_trading - Paper Trading Portfolio Management
======================================================

Extracted from paper_trader_v4.py to reduce the 4,400+ LOC god file.

Modules:
    portfolio      - Portfolio class (mutable state container for positions/trades)
    constants      - Infrastructure/operational constants loaded from config
    state_manager  - State persistence (save/load/backup/heartbeat/cleanup)
    scanner        - Market scanning, signal evaluation, data fetching
    entry_pipeline - Entry orchestration (I/O checks + core filter delegation)
    exit_pipeline  - Exit orchestration (position updates, exits, partial exits)

Created: 2026-02-07
Purpose: Phases 1-8 of paper_trader_v4.py decomposition (Task #14).
"""

from src.paper_trading.portfolio import Portfolio, SignalQuality

__all__ = [
    "Portfolio",
    "SignalQuality",
]
