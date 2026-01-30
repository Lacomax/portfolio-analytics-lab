"""
Position Sizing Module
======================
Re-exports from src/core/position_sizer for backwards compatibility.

The canonical implementation is now in src/core/position_sizer.py.
"""

from src.core.position_sizer import (
    calculate_carver_size,
    calculate_smart_size,
    calculate_standard_size,
    get_transition_multiplier,
)

__all__ = [
    "calculate_standard_size",
    "calculate_smart_size",
    "calculate_carver_size",
    "get_transition_multiplier",
]
