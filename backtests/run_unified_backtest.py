#!/usr/bin/env python3
"""
Run Unified Backtest - CLI Runner
=================================

Convenience script for running the unified backtest engine with common options.

Examples:
    # Run all portfolios with 6-month history (default)
    python backtests/run_unified_backtest.py

    # Run specific portfolio
    python backtests/run_unified_backtest.py --months 3 --portfolios max

    # Run multiple portfolios
    python backtests/run_unified_backtest.py --portfolios con,smart,max

    # Refresh cache before running
    python backtests/run_unified_backtest.py --refresh-cache

    # Show cache statistics
    python backtests/run_unified_backtest.py --cache-stats

    # Test with just crypto
    python backtests/run_unified_backtest.py --symbols crypto --months 3

Created: 2026-02-01
"""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from backtests.unified_backtest_engine import main

if __name__ == "__main__":
    main()
