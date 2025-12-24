"""
Vector Embeddings Module
========================
384-dimensional semantic embeddings using sentence-transformers.

Based on Claude_Prophet's approach for trade memory similarity search.
"""

import logging
from typing import List, Optional, Union
import numpy as np

logger = logging.getLogger(__name__)

# Flag for sentence-transformers availability
SENTENCE_TRANSFORMERS_AVAILABLE = False
_model = None

try:
    from sentence_transformers import SentenceTransformer
    SENTENCE_TRANSFORMERS_AVAILABLE = True
except ImportError:
    logger.warning(
        "sentence-transformers not installed. "
        "Install with: pip install sentence-transformers"
    )


def get_model():
    """Get or initialize the embedding model (lazy loading)"""
    global _model

    if not SENTENCE_TRANSFORMERS_AVAILABLE:
        return None

    if _model is None:
        try:
            # all-MiniLM-L6-v2 produces 384-dimensional embeddings
            # It's fast and good for semantic similarity
            _model = SentenceTransformer('all-MiniLM-L6-v2')
            logger.info("Loaded sentence-transformers model: all-MiniLM-L6-v2")
        except Exception as e:
            logger.error(f"Failed to load embedding model: {e}")
            return None

    return _model


class SemanticEmbeddings:
    """
    Generate 384-dimensional semantic embeddings for trade memory.

    Uses sentence-transformers for high-quality embeddings that capture
    semantic meaning of trading decisions and market conditions.
    """

    EMBEDDING_DIM = 384

    def __init__(self):
        self.model = get_model()
        self._fallback_mode = self.model is None

        if self._fallback_mode:
            logger.warning("Using fallback hash-based embeddings (install sentence-transformers for better results)")

    def embed_text(self, text: str) -> np.ndarray:
        """
        Generate embedding for a single text.

        Args:
            text: Text to embed

        Returns:
            384-dimensional numpy array
        """
        if self._fallback_mode:
            return self._fallback_embedding(text)

        try:
            embedding = self.model.encode(text, convert_to_numpy=True)
            return embedding.astype(np.float32)
        except Exception as e:
            logger.error(f"Embedding error: {e}")
            return self._fallback_embedding(text)

    def embed_batch(self, texts: List[str]) -> np.ndarray:
        """
        Generate embeddings for multiple texts.

        Args:
            texts: List of texts to embed

        Returns:
            Array of shape (n_texts, 384)
        """
        if self._fallback_mode:
            return np.array([self._fallback_embedding(t) for t in texts])

        try:
            embeddings = self.model.encode(texts, convert_to_numpy=True)
            return embeddings.astype(np.float32)
        except Exception as e:
            logger.error(f"Batch embedding error: {e}")
            return np.array([self._fallback_embedding(t) for t in texts])

    def embed_trade_decision(
        self,
        symbol: str,
        action: str,
        reasoning: str,
        conditions: dict
    ) -> np.ndarray:
        """
        Create embedding for a trade decision.

        Combines all relevant information into a single embedding.

        Args:
            symbol: Stock symbol
            action: Trade action (BUY, SELL, etc.)
            reasoning: Trade reasoning text
            conditions: Market conditions dict

        Returns:
            384-dimensional embedding
        """
        # Build comprehensive text representation
        condition_text = self._conditions_to_text(conditions)

        full_text = f"{action} {symbol}. {reasoning}. Conditions: {condition_text}"

        return self.embed_text(full_text)

    def embed_market_conditions(self, conditions: dict) -> np.ndarray:
        """
        Create embedding for market conditions.

        Args:
            conditions: Dict with price, RSI, MACD, etc.

        Returns:
            384-dimensional embedding
        """
        text = self._conditions_to_text(conditions)
        return self.embed_text(text)

    def _conditions_to_text(self, conditions: dict) -> str:
        """Convert conditions dict to descriptive text"""
        parts = []

        symbol = conditions.get('symbol', '')
        if symbol:
            parts.append(f"{symbol}")

        price = conditions.get('price', 0)
        if price:
            parts.append(f"price ${price:.2f}")

        rsi = conditions.get('rsi', 50)
        if rsi < 30:
            parts.append("RSI oversold")
        elif rsi > 70:
            parts.append("RSI overbought")
        else:
            parts.append(f"RSI neutral at {rsi:.0f}")

        macd = conditions.get('macd', 0)
        if macd > 0:
            parts.append("MACD bullish")
        elif macd < 0:
            parts.append("MACD bearish")

        volume_ratio = conditions.get('volume_ratio', 1.0)
        if volume_ratio > 1.5:
            parts.append("high volume")
        elif volume_ratio < 0.5:
            parts.append("low volume")

        vwap_dist = conditions.get('price_vs_vwap', 0)
        if vwap_dist > 0.01:
            parts.append("above VWAP")
        elif vwap_dist < -0.01:
            parts.append("below VWAP")

        bb_pos = conditions.get('bollinger_position', 0.5)
        if bb_pos < 0.2:
            parts.append("at lower Bollinger band")
        elif bb_pos > 0.8:
            parts.append("at upper Bollinger band")

        sentiment = conditions.get('market_sentiment', 'NEUTRAL')
        if sentiment != 'NEUTRAL':
            parts.append(f"sentiment {sentiment.lower()}")

        return ", ".join(parts)

    def _fallback_embedding(self, text: str) -> np.ndarray:
        """
        Fallback embedding when sentence-transformers is not available.

        Uses a deterministic hash-based approach that produces
        consistent 384-dimensional vectors.
        """
        import hashlib

        # Create multiple hashes for different parts of the embedding
        embedding = np.zeros(self.EMBEDDING_DIM, dtype=np.float32)

        # Use sliding window of n-grams for better representation
        words = text.lower().split()

        for i in range(0, self.EMBEDDING_DIM, 32):
            # Create hash for this segment
            segment_text = text + str(i)
            hash_bytes = hashlib.sha256(segment_text.encode()).digest()

            # Convert to floats
            for j, byte in enumerate(hash_bytes):
                if i + j < self.EMBEDDING_DIM:
                    # Normalize to [-1, 1] range
                    embedding[i + j] = (byte / 127.5) - 1.0

        # Add word-level features
        for idx, word in enumerate(words[:50]):  # Limit to first 50 words
            word_hash = hash(word) % self.EMBEDDING_DIM
            embedding[word_hash] += 0.1

        # L2 normalize
        norm = np.linalg.norm(embedding)
        if norm > 0:
            embedding = embedding / norm

        return embedding

    def cosine_similarity(self, vec1: np.ndarray, vec2: np.ndarray) -> float:
        """
        Calculate cosine similarity between two embeddings.

        Args:
            vec1: First embedding
            vec2: Second embedding

        Returns:
            Similarity score between -1 and 1
        """
        dot_product = np.dot(vec1, vec2)
        norm1 = np.linalg.norm(vec1)
        norm2 = np.linalg.norm(vec2)

        if norm1 == 0 or norm2 == 0:
            return 0.0

        return float(dot_product / (norm1 * norm2))

    def find_most_similar(
        self,
        query_embedding: np.ndarray,
        embeddings: List[np.ndarray],
        top_k: int = 5
    ) -> List[tuple]:
        """
        Find most similar embeddings to query.

        Args:
            query_embedding: Query vector
            embeddings: List of embeddings to search
            top_k: Number of results to return

        Returns:
            List of (index, similarity_score) tuples
        """
        if not embeddings:
            return []

        similarities = [
            (i, self.cosine_similarity(query_embedding, emb))
            for i, emb in enumerate(embeddings)
        ]

        # Sort by similarity descending
        similarities.sort(key=lambda x: x[1], reverse=True)

        return similarities[:top_k]


# Convenience functions
_embeddings_instance = None

def get_embeddings() -> SemanticEmbeddings:
    """Get singleton embeddings instance"""
    global _embeddings_instance
    if _embeddings_instance is None:
        _embeddings_instance = SemanticEmbeddings()
    return _embeddings_instance


def embed_text(text: str) -> np.ndarray:
    """Convenience function to embed text"""
    return get_embeddings().embed_text(text)


def embed_trade(symbol: str, action: str, reasoning: str, conditions: dict) -> np.ndarray:
    """Convenience function to embed trade decision"""
    return get_embeddings().embed_trade_decision(symbol, action, reasoning, conditions)


def similarity(vec1: np.ndarray, vec2: np.ndarray) -> float:
    """Convenience function for cosine similarity"""
    return get_embeddings().cosine_similarity(vec1, vec2)
