"""
Sector Rotation Analysis Module
===============================
Analysis of sector performance and rotation patterns for tactical allocation.

Features:
- Sector relative strength ranking
- Rotation momentum tracking
- Sector correlation analysis
- Business cycle positioning
- Sector breadth metrics
- Performance attribution
"""

from .analyzer import (
    Sector,
    SectorPerformance,
    RotationSignal,
    SectorRanking,
    RelativeStrengthRanker,
    RotationMomentum,
    SectorBreadth,
    BusinessCycleTracker,
    SectorRotationAnalyzer,
)

__all__ = [
    'Sector',
    'SectorPerformance',
    'RotationSignal',
    'SectorRanking',
    'RelativeStrengthRanker',
    'RotationMomentum',
    'SectorBreadth',
    'BusinessCycleTracker',
    'SectorRotationAnalyzer',
]
