"""
Support/Resistance Level Detection Module
==========================================
Identifies key price levels for better entry/exit decisions.

Usage:
    from src.levels import LevelDetector, get_level_summary

    detector = LevelDetector()
    levels = detector.find_levels(df, symbol="SPY")

    print(get_level_summary(levels))

    # Evaluate entry quality
    entry = detector.evaluate_entry(price=500, direction="LONG", levels=levels)
    if entry.quality in ["EXCELLENT", "GOOD"]:
        # Proceed with trade
        pass
"""

from .detector import (
    LevelDetector,
    LevelAnalysis,
    PriceLevel,
    EntryQuality,
    LevelType,
    LevelStrength,
    get_level_summary
)

__all__ = [
    'LevelDetector',
    'LevelAnalysis',
    'PriceLevel',
    'EntryQuality',
    'LevelType',
    'LevelStrength',
    'get_level_summary'
]
