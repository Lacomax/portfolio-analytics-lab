"""
Analytics module for trading performance analysis.
"""

from src.analytics.alpha_decay import (
    AlphaDecayMetrics,
    detect_alpha_decay,
)

__all__ = ["AlphaDecayMetrics", "detect_alpha_decay"]
