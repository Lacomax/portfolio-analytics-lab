"""
Trade Memory System
===================
Vector-based trade memory for autonomous trading with Claude.

Inspired by Claude_Prophet's architecture:
- SQLite database for trade decision storage
- 384-dimensional semantic embeddings for similarity search
- Memory feedback loop for improved decisions

Install sentence-transformers for best results:
    pip install sentence-transformers
"""

from .memory_manager import (
    TradeMemoryManager,
    MarketConditions,
    TradeDecision,
    TradeOutcome,
    SimilarSetup,
    SuccessStats
)

# Optional: semantic embeddings
try:
    from .embeddings import (
        SemanticEmbeddings,
        SENTENCE_TRANSFORMERS_AVAILABLE,
        embed_text,
        embed_trade,
        similarity
    )
    HAS_EMBEDDINGS = True
except ImportError:
    HAS_EMBEDDINGS = False
    SENTENCE_TRANSFORMERS_AVAILABLE = False

__all__ = [
    'TradeMemoryManager',
    'MarketConditions',
    'TradeDecision',
    'TradeOutcome',
    'SimilarSetup',
    'SuccessStats',
    # Embeddings (if available)
    'SemanticEmbeddings',
    'embed_text',
    'embed_trade',
    'similarity',
    'SENTENCE_TRANSFORMERS_AVAILABLE',
    'HAS_EMBEDDINGS'
]

__version__ = '2.0.0'
