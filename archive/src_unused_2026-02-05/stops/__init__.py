"""
Trailing Stop Manager Module
============================
Re-exports from src/core/exit_engine for backwards compatibility.

The canonical implementation is now in src/core/exit_engine.py.
"""

from src.core.exit_engine import (
    check_smart_partial_exit,
    evaluate_exit,
)

__all__ = [
    "evaluate_exit",
    "check_smart_partial_exit",
]
