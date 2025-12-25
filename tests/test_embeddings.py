#!/usr/bin/env python3
"""
Tests for Semantic Embeddings Module
====================================
Tests for 384-dimensional trade memory embeddings.
"""

import pytest
import numpy as np
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.memory.embeddings import (
    SemanticEmbeddings,
    get_embeddings,
    embed_text,
    embed_trade,
    similarity,
    SENTENCE_TRANSFORMERS_AVAILABLE
)


class TestSemanticEmbeddings:
    """Tests for SemanticEmbeddings class"""

    @pytest.fixture
    def embeddings(self):
        return SemanticEmbeddings()

    def test_embedding_dimension(self, embeddings):
        """Embeddings should be 384-dimensional"""
        vec = embeddings.embed_text("Test text")
        assert len(vec) == 384

    def test_embedding_type(self, embeddings):
        """Embeddings should be numpy float32 arrays"""
        vec = embeddings.embed_text("Test text")
        assert isinstance(vec, np.ndarray)
        assert vec.dtype in [np.float32, np.float64]

    def test_embedding_normalized(self, embeddings):
        """Embeddings should be L2 normalized"""
        vec = embeddings.embed_text("Test text")
        norm = np.linalg.norm(vec)
        assert norm == pytest.approx(1.0, rel=0.01)

    def test_deterministic_embeddings(self, embeddings):
        """Same text should produce same embedding"""
        text = "RSI oversold at 28, expecting bounce"
        vec1 = embeddings.embed_text(text)
        vec2 = embeddings.embed_text(text)
        assert np.allclose(vec1, vec2)

    def test_different_texts_different_embeddings(self, embeddings):
        """Different texts should produce different embeddings"""
        vec1 = embeddings.embed_text("Buy SPY calls")
        vec2 = embeddings.embed_text("Sell AAPL puts")
        # Should not be identical
        assert not np.allclose(vec1, vec2)

    def test_empty_text_handling(self, embeddings):
        """Empty text should produce valid embedding"""
        vec = embeddings.embed_text("")
        assert len(vec) == 384
        # Should still be normalized (fallback handles this)
        norm = np.linalg.norm(vec)
        assert norm == pytest.approx(1.0, rel=0.1) or norm == 0

    def test_long_text_handling(self, embeddings):
        """Long text should produce valid embedding"""
        long_text = "RSI is oversold. MACD showing divergence. " * 100
        vec = embeddings.embed_text(long_text)
        assert len(vec) == 384


class TestBatchEmbeddings:
    """Tests for batch embedding operations"""

    @pytest.fixture
    def embeddings(self):
        return SemanticEmbeddings()

    def test_batch_embed_shape(self, embeddings):
        """Batch embedding should return correct shape"""
        texts = ["Text 1", "Text 2", "Text 3"]
        vecs = embeddings.embed_batch(texts)
        assert vecs.shape == (3, 384)

    def test_batch_embed_matches_single(self, embeddings):
        """Batch embedding should match individual embeddings"""
        texts = ["Buy call", "Sell put"]
        batch_vecs = embeddings.embed_batch(texts)

        single_vec1 = embeddings.embed_text(texts[0])
        single_vec2 = embeddings.embed_text(texts[1])

        assert np.allclose(batch_vecs[0], single_vec1)
        assert np.allclose(batch_vecs[1], single_vec2)

    def test_empty_batch(self, embeddings):
        """Empty batch should return empty array"""
        vecs = embeddings.embed_batch([])
        assert len(vecs) == 0


class TestTradeDecisionEmbeddings:
    """Tests for trade decision embeddings"""

    @pytest.fixture
    def embeddings(self):
        return SemanticEmbeddings()

    def test_trade_decision_embedding(self, embeddings):
        """Trade decision embedding should work"""
        vec = embeddings.embed_trade_decision(
            symbol="SPY",
            action="BUY",
            reasoning="RSI oversold, expecting mean reversion",
            conditions={"rsi": 28, "price": 480.0, "volume_ratio": 1.5}
        )
        assert len(vec) == 384
        assert np.linalg.norm(vec) == pytest.approx(1.0, rel=0.01)

    @pytest.mark.skipif(
        not SENTENCE_TRANSFORMERS_AVAILABLE,
        reason="Semantic similarity requires sentence-transformers"
    )
    def test_similar_decisions_similar_embeddings(self, embeddings):
        """Similar trade decisions should have high similarity (requires sentence-transformers)"""
        vec1 = embeddings.embed_trade_decision(
            symbol="SPY",
            action="BUY",
            reasoning="RSI oversold at 28",
            conditions={"rsi": 28, "price": 480.0}
        )
        vec2 = embeddings.embed_trade_decision(
            symbol="SPY",
            action="BUY",
            reasoning="RSI oversold at 30",
            conditions={"rsi": 30, "price": 481.0}
        )

        sim = embeddings.cosine_similarity(vec1, vec2)
        assert sim > 0.8  # High similarity expected

    def test_different_decisions_lower_similarity(self, embeddings):
        """Different trade decisions should have lower similarity"""
        vec1 = embeddings.embed_trade_decision(
            symbol="SPY",
            action="BUY",
            reasoning="RSI oversold expecting bounce",
            conditions={"rsi": 28, "price": 480.0}
        )
        vec2 = embeddings.embed_trade_decision(
            symbol="AAPL",
            action="SELL",
            reasoning="Breaking down through support",
            conditions={"rsi": 65, "price": 190.0}
        )

        sim = embeddings.cosine_similarity(vec1, vec2)
        assert sim < 0.8  # Lower similarity expected


class TestMarketConditionsEmbeddings:
    """Tests for market conditions embeddings"""

    @pytest.fixture
    def embeddings(self):
        return SemanticEmbeddings()

    def test_conditions_embedding(self, embeddings):
        """Market conditions embedding should work"""
        vec = embeddings.embed_market_conditions({
            "symbol": "SPY",
            "price": 480.0,
            "rsi": 28,
            "macd": -2.5,
            "volume_ratio": 1.5,
            "bollinger_position": 0.1
        })
        assert len(vec) == 384

    @pytest.mark.skipif(
        not SENTENCE_TRANSFORMERS_AVAILABLE,
        reason="Semantic similarity requires sentence-transformers"
    )
    def test_oversold_conditions_similar(self, embeddings):
        """Similar oversold conditions should embed similarly (requires sentence-transformers)"""
        vec1 = embeddings.embed_market_conditions({
            "symbol": "SPY",
            "rsi": 25,
            "volume_ratio": 1.5
        })
        vec2 = embeddings.embed_market_conditions({
            "symbol": "QQQ",
            "rsi": 28,
            "volume_ratio": 1.6
        })

        sim = embeddings.cosine_similarity(vec1, vec2)
        assert sim > 0.5  # Some similarity due to similar RSI

    def test_conditions_to_text(self, embeddings):
        """Conditions to text conversion should work"""
        text = embeddings._conditions_to_text({
            "symbol": "SPY",
            "price": 480.0,
            "rsi": 25,
            "macd": -2.0,
            "volume_ratio": 2.0,
            "bollinger_position": 0.1
        })
        assert "SPY" in text
        assert "oversold" in text.lower()
        assert "high volume" in text.lower()


class TestCosineSimilarity:
    """Tests for cosine similarity"""

    @pytest.fixture
    def embeddings(self):
        return SemanticEmbeddings()

    def test_identical_vectors(self, embeddings):
        """Identical vectors should have similarity 1.0"""
        vec = np.array([1.0, 0.0, 0.0])
        sim = embeddings.cosine_similarity(vec, vec)
        assert sim == pytest.approx(1.0)

    def test_opposite_vectors(self, embeddings):
        """Opposite vectors should have similarity -1.0"""
        vec1 = np.array([1.0, 0.0, 0.0])
        vec2 = np.array([-1.0, 0.0, 0.0])
        sim = embeddings.cosine_similarity(vec1, vec2)
        assert sim == pytest.approx(-1.0)

    def test_orthogonal_vectors(self, embeddings):
        """Orthogonal vectors should have similarity 0.0"""
        vec1 = np.array([1.0, 0.0, 0.0])
        vec2 = np.array([0.0, 1.0, 0.0])
        sim = embeddings.cosine_similarity(vec1, vec2)
        assert sim == pytest.approx(0.0)

    def test_zero_vector(self, embeddings):
        """Zero vector should return 0.0 similarity"""
        vec1 = np.array([1.0, 0.0, 0.0])
        vec2 = np.zeros(3)
        sim = embeddings.cosine_similarity(vec1, vec2)
        assert sim == 0.0


class TestFindMostSimilar:
    """Tests for finding most similar embeddings"""

    @pytest.fixture
    def embeddings(self):
        return SemanticEmbeddings()

    def test_find_most_similar(self, embeddings):
        """Should find most similar embeddings"""
        query = np.array([1.0, 0.0, 0.0])
        candidates = [
            np.array([0.9, 0.1, 0.0]),   # Most similar
            np.array([0.5, 0.5, 0.0]),   # Medium
            np.array([0.0, 1.0, 0.0]),   # Orthogonal
        ]

        results = embeddings.find_most_similar(query, candidates, top_k=2)

        assert len(results) == 2
        assert results[0][0] == 0  # Index 0 is most similar
        assert results[0][1] > results[1][1]  # Sorted by similarity

    def test_find_most_similar_empty(self, embeddings):
        """Empty candidates should return empty list"""
        query = np.array([1.0, 0.0, 0.0])
        results = embeddings.find_most_similar(query, [], top_k=5)
        assert len(results) == 0

    def test_find_most_similar_top_k(self, embeddings):
        """Should respect top_k parameter"""
        query = np.array([1.0, 0.0, 0.0])
        candidates = [np.random.randn(3) for _ in range(10)]

        results = embeddings.find_most_similar(query, candidates, top_k=3)
        assert len(results) == 3


class TestConvenienceFunctions:
    """Tests for module-level convenience functions"""

    def test_get_embeddings_singleton(self):
        """get_embeddings should return singleton"""
        emb1 = get_embeddings()
        emb2 = get_embeddings()
        assert emb1 is emb2

    def test_embed_text_function(self):
        """embed_text convenience function should work"""
        vec = embed_text("Test text")
        assert len(vec) == 384

    def test_embed_trade_function(self):
        """embed_trade convenience function should work"""
        vec = embed_trade(
            symbol="SPY",
            action="BUY",
            reasoning="Test trade",
            conditions={"rsi": 30}
        )
        assert len(vec) == 384

    def test_similarity_function(self):
        """similarity convenience function should work"""
        vec1 = embed_text("Buy SPY")
        vec2 = embed_text("Buy SPY")
        sim = similarity(vec1, vec2)
        assert sim == pytest.approx(1.0, rel=0.01)


class TestFallbackMode:
    """Tests for fallback mode (when sentence-transformers unavailable)"""

    @pytest.fixture
    def embeddings(self):
        return SemanticEmbeddings()

    def test_fallback_produces_valid_output(self, embeddings):
        """Fallback should produce valid 384-dim embeddings"""
        # Force fallback
        text = "Test fallback embedding"
        vec = embeddings._fallback_embedding(text)

        assert len(vec) == 384
        assert isinstance(vec, np.ndarray)
        norm = np.linalg.norm(vec)
        assert norm == pytest.approx(1.0, rel=0.01)

    def test_fallback_deterministic(self, embeddings):
        """Fallback should be deterministic"""
        text = "Consistent text"
        vec1 = embeddings._fallback_embedding(text)
        vec2 = embeddings._fallback_embedding(text)
        assert np.allclose(vec1, vec2)

    def test_fallback_different_texts(self, embeddings):
        """Fallback should produce different embeddings for different texts"""
        vec1 = embeddings._fallback_embedding("Text A")
        vec2 = embeddings._fallback_embedding("Text B completely different")
        assert not np.allclose(vec1, vec2)


class TestEmbeddingConstant:
    """Tests for embedding dimension constant"""

    def test_embedding_dim_constant(self):
        """EMBEDDING_DIM should be 384"""
        assert SemanticEmbeddings.EMBEDDING_DIM == 384


@pytest.mark.skipif(
    not SENTENCE_TRANSFORMERS_AVAILABLE,
    reason="sentence-transformers not installed"
)
class TestSentenceTransformersIntegration:
    """Tests specific to sentence-transformers integration"""

    @pytest.fixture
    def embeddings(self):
        return SemanticEmbeddings()

    def test_model_loaded(self, embeddings):
        """Model should be loaded when available"""
        assert embeddings.model is not None
        assert not embeddings._fallback_mode

    def test_semantic_similarity_quality(self, embeddings):
        """Semantic similarity should capture meaning"""
        # These should be similar (same meaning)
        vec1 = embeddings.embed_text("The stock price is going up")
        vec2 = embeddings.embed_text("The equity value is increasing")

        # These should be different
        vec3 = embeddings.embed_text("The weather is nice today")

        sim_similar = embeddings.cosine_similarity(vec1, vec2)
        sim_different = embeddings.cosine_similarity(vec1, vec3)

        assert sim_similar > sim_different


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
