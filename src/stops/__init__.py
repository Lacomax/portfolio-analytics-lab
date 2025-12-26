"""
Trailing Stop Manager Module
============================
Dynamic trailing stop management for protecting profits.

Usage:
    from src.stops import TrailingStopManager, StopMethod

    manager = TrailingStopManager(
        breakeven_threshold_pct=3.0,
        profit_lock_threshold_pct=5.0
    )

    # Register position
    manager.register_position("AAPL", 180.0, 172.0, "LONG", atr=2.5)

    # Update stop on price change
    update = manager.update_stop("AAPL", current_price=190.0)
    print(f"Action: {update.action}, New Stop: ${update.new_stop}")
"""

from .trailing_manager import (
    TrailingStopManager,
    PositionStop,
    StopUpdate,
    StopMethod,
    StopAction,
    calculate_optimal_initial_stop
)

__all__ = [
    'TrailingStopManager',
    'PositionStop',
    'StopUpdate',
    'StopMethod',
    'StopAction',
    'calculate_optimal_initial_stop'
]
