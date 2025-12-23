"""
Trade Memory System
===================
Vector-based trade memory for autonomous trading with Claude.

Inspired by Claude_Prophet's architecture:
- SQLite database for trade decision storage
- Vector embeddings for similarity search
- Memory feedback loop for improved decisions
"""

from .memory_manager import (
    TradeMemoryManager,
    MarketConditions,
    TradeDecision,
    TradeOutcome,
    SimilarSetup,
    SuccessStats
)

__all__ = [
    'TradeMemoryManager',
    'MarketConditions',
    'TradeDecision',
    'TradeOutcome',
    'SimilarSetup',
    'SuccessStats'
]

__version__ = '1.0.0'
