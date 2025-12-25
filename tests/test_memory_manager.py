#!/usr/bin/env python3
"""
Tests for Trade Memory Manager
==============================
Comprehensive tests for the vector-based trade memory system.
"""

import os
import sys
import pytest
import tempfile
import numpy as np
from datetime import datetime, timedelta
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.memory import (
    TradeMemoryManager,
    MarketConditions,
    TradeDecision,
    TradeOutcome,
    SimilarSetup,
    SuccessStats
)


@pytest.fixture
def temp_db():
    """Create a temporary database for testing"""
    with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
        db_path = f.name
    yield db_path
    # Cleanup
    if os.path.exists(db_path):
        os.remove(db_path)


@pytest.fixture
def memory_manager(temp_db):
    """Create a memory manager with temporary database"""
    # Use legacy embeddings for consistent test behavior
    return TradeMemoryManager(temp_db, use_semantic_embeddings=False)


@pytest.fixture
def memory_manager_semantic(temp_db):
    """Create a memory manager with semantic embeddings (if available)"""
    return TradeMemoryManager(temp_db, use_semantic_embeddings=True)


@pytest.fixture
def sample_conditions():
    """Create sample market conditions"""
    return MarketConditions(
        symbol="SPY",
        price=480.0,
        rsi=32.0,
        volume_ratio=1.5,
        price_vs_vwap=-0.02,
        macd=-2.5,
        macd_signal=-1.8,
        macd_histogram=-0.7,
        bollinger_position=0.15,
        sma_20=482.0,
        sma_50=478.0,
        atr=5.0,
        market_sentiment="BEARISH"
    )


class TestMarketConditions:
    """Tests for MarketConditions dataclass"""

    def test_to_dict(self, sample_conditions):
        """Test conversion to dictionary"""
        d = sample_conditions.to_dict()
        assert d['symbol'] == 'SPY'
        assert d['price'] == 480.0
        assert d['rsi'] == 32.0

    def test_to_vector(self, sample_conditions):
        """Test conversion to vector"""
        vec = sample_conditions.to_vector()
        assert isinstance(vec, np.ndarray)
        assert len(vec) == 8
        # Values should be roughly normalized (some may be slightly outside 0-1)
        assert all(-0.5 <= v <= 1.5 for v in vec)

    def test_vector_normalization(self):
        """Test that vectors are properly normalized"""
        # Extreme conditions
        extreme = MarketConditions(
            symbol="TEST",
            price=100.0,
            rsi=10.0,  # Very oversold
            volume_ratio=5.0,  # Very high volume
            price_vs_vwap=-0.10,
            macd=-100,
            bollinger_position=0.0,
            market_sentiment="BEARISH"
        )
        vec = extreme.to_vector()
        # Should still be within bounds
        assert all(-0.5 <= v <= 1.5 for v in vec)


class TestDatabaseInitialization:
    """Tests for database initialization"""

    def test_database_created(self, temp_db):
        """Test that database file is created"""
        manager = TradeMemoryManager(temp_db)
        assert os.path.exists(temp_db)

    def test_tables_exist(self, memory_manager):
        """Test that required tables are created"""
        import sqlite3
        with sqlite3.connect(memory_manager.db_path) as conn:
            cursor = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
            tables = [row[0] for row in cursor.fetchall()]

        assert 'trade_memory' in tables
        assert 'market_conditions_log' in tables
        assert 'trading_sessions' in tables


class TestTradeStorage:
    """Tests for storing trade decisions"""

    def test_store_trade_decision(self, memory_manager, sample_conditions):
        """Test storing a trade decision"""
        decision = TradeDecision(
            symbol="SPY",
            action="BUY",
            reasoning="RSI oversold at 32, expecting bounce",
            conditions=sample_conditions,
            quantity=100,
            price=480.0,
            confidence_score=0.75,
            expected_outcome="Target +2% in 2 hours",
            strategy_used="mean_reversion",
            session_id="test_session_001"
        )

        trade_id = memory_manager.store_trade_decision(decision)

        assert trade_id is not None
        assert trade_id > 0

    def test_retrieve_stored_trade(self, memory_manager):
        """Test retrieving a stored trade"""
        # Create QQQ-specific conditions
        qqq_conditions = MarketConditions(
            symbol="QQQ",
            price=420.0,
            rsi=72.0,
            volume_ratio=1.5
        )
        decision = TradeDecision(
            symbol="QQQ",
            action="SHORT",
            reasoning="RSI overbought",
            conditions=qqq_conditions,
            quantity=50,
            price=420.0,
            confidence_score=0.65
        )

        trade_id = memory_manager.store_trade_decision(decision)
        trade = memory_manager.get_trade_by_id(trade_id)

        assert trade is not None
        assert trade['symbol'] == 'QQQ'
        assert trade['action'] == 'SHORT'
        assert trade['quantity'] == 50

    def test_store_multiple_trades(self, memory_manager, sample_conditions):
        """Test storing multiple trades"""
        for i in range(5):
            decision = TradeDecision(
                symbol=f"TEST{i}",
                action="BUY",
                reasoning=f"Test reasoning {i}",
                conditions=sample_conditions,
                quantity=100 + i * 10
            )
            memory_manager.store_trade_decision(decision)

        trades = memory_manager.get_recent_trades(limit=10)
        assert len(trades) == 5


class TestTradeOutcome:
    """Tests for updating trade outcomes"""

    def test_update_trade_outcome(self, memory_manager, sample_conditions):
        """Test updating a trade with outcome"""
        decision = TradeDecision(
            symbol="SPY",
            action="BUY",
            reasoning="Test trade",
            conditions=sample_conditions,
            quantity=100,
            price=480.0
        )
        trade_id = memory_manager.store_trade_decision(decision)

        outcome = TradeOutcome(
            trade_id=trade_id,
            exit_price=490.0,
            actual_pnl=1000.0,
            actual_return_pct=2.08,
            exit_reason="TAKE_PROFIT",
            success=True
        )
        memory_manager.update_trade_outcome(trade_id, outcome)

        trade = memory_manager.get_trade_by_id(trade_id)
        assert trade['actual_pnl'] == 1000.0
        assert trade['success'] == 1
        assert trade['exit_reason'] == 'TAKE_PROFIT'

    def test_update_losing_trade(self, memory_manager, sample_conditions):
        """Test updating a losing trade"""
        decision = TradeDecision(
            symbol="SPY",
            action="BUY",
            reasoning="Test trade",
            conditions=sample_conditions,
            quantity=100,
            price=480.0
        )
        trade_id = memory_manager.store_trade_decision(decision)

        outcome = TradeOutcome(
            trade_id=trade_id,
            exit_price=460.0,
            actual_pnl=-2000.0,
            actual_return_pct=-4.17,
            exit_reason="STOP_LOSS",
            success=False
        )
        memory_manager.update_trade_outcome(trade_id, outcome)

        trade = memory_manager.get_trade_by_id(trade_id)
        assert trade['actual_pnl'] == -2000.0
        assert trade['success'] == 0


class TestSimilaritySearch:
    """Tests for similarity search"""

    def test_create_embedding(self, memory_manager, sample_conditions):
        """Test legacy embedding creation (16-dim)"""
        embedding = memory_manager._create_embedding(
            sample_conditions,
            "RSI oversold, expecting bounce"
        )

        assert isinstance(embedding, np.ndarray)
        # Legacy embeddings are 16-dim (8 conditions + 8 text features)
        assert len(embedding) == 16
        # Should be normalized
        assert abs(np.linalg.norm(embedding) - 1.0) < 0.01

    def test_create_embedding_semantic(self, memory_manager_semantic, sample_conditions):
        """Test semantic embedding creation (384-dim if available)"""
        embedding = memory_manager_semantic._create_embedding(
            sample_conditions,
            "RSI oversold, expecting bounce"
        )

        assert isinstance(embedding, np.ndarray)
        # Semantic embeddings are 384-dim, legacy are 16-dim
        assert len(embedding) in [16, 384]
        # Should be normalized
        assert abs(np.linalg.norm(embedding) - 1.0) < 0.01

    def test_cosine_similarity(self, memory_manager):
        """Test cosine similarity calculation"""
        vec1 = np.array([1.0, 0.0, 0.0])
        vec2 = np.array([1.0, 0.0, 0.0])
        vec3 = np.array([0.0, 1.0, 0.0])

        # Same vectors = 1.0
        assert memory_manager._cosine_similarity(vec1, vec2) == pytest.approx(1.0)

        # Orthogonal vectors = 0.0
        assert memory_manager._cosine_similarity(vec1, vec3) == pytest.approx(0.0)

    def test_find_similar_setups(self, memory_manager):
        """Test finding similar setups"""
        # Store some trades with outcomes
        for i in range(5):
            conditions = MarketConditions(
                symbol="SPY",
                price=480.0,
                rsi=30 + i * 2,
                volume_ratio=1.5,
                bollinger_position=0.15
            )
            decision = TradeDecision(
                symbol="SPY",
                action="BUY",
                reasoning="RSI oversold bounce play",
                conditions=conditions,
                quantity=100,
                price=480.0
            )
            trade_id = memory_manager.store_trade_decision(decision)

            # Add outcome
            outcome = TradeOutcome(
                trade_id=trade_id,
                exit_price=490.0 if i % 2 == 0 else 475.0,
                actual_pnl=1000.0 if i % 2 == 0 else -500.0,
                actual_return_pct=2.0 if i % 2 == 0 else -1.0,
                exit_reason="TAKE_PROFIT" if i % 2 == 0 else "STOP_LOSS",
                success=i % 2 == 0
            )
            memory_manager.update_trade_outcome(trade_id, outcome)

        # Search for similar setups
        query_conditions = MarketConditions(
            symbol="SPY",
            price=480.0,
            rsi=32,
            volume_ratio=1.6,
            bollinger_position=0.12
        )

        similar = memory_manager.find_similar_setups(
            query_conditions,
            "RSI oversold expecting mean reversion",
            limit=5
        )

        assert len(similar) > 0
        assert all(isinstance(s, SimilarSetup) for s in similar)
        # Should be sorted by similarity
        for i in range(len(similar) - 1):
            assert similar[i].similarity_score >= similar[i + 1].similarity_score


class TestSuccessStats:
    """Tests for success rate statistics"""

    def test_get_success_rate_empty(self, memory_manager):
        """Test success rate with no trades"""
        stats = memory_manager.get_success_rate()
        assert stats.total_trades == 0
        assert stats.win_rate == 0.0

    def test_get_success_rate_with_trades(self, memory_manager, sample_conditions):
        """Test success rate with trades"""
        # Add winning trades
        for i in range(3):
            decision = TradeDecision(
                symbol="SPY",
                action="BUY",
                reasoning="Test",
                conditions=sample_conditions
            )
            trade_id = memory_manager.store_trade_decision(decision)
            memory_manager.update_trade_outcome(trade_id, TradeOutcome(
                trade_id=trade_id,
                exit_price=490.0,
                actual_pnl=1000.0,
                actual_return_pct=2.0,
                exit_reason="TAKE_PROFIT",
                success=True
            ))

        # Add losing trades
        for i in range(2):
            decision = TradeDecision(
                symbol="SPY",
                action="BUY",
                reasoning="Test",
                conditions=sample_conditions
            )
            trade_id = memory_manager.store_trade_decision(decision)
            memory_manager.update_trade_outcome(trade_id, TradeOutcome(
                trade_id=trade_id,
                exit_price=470.0,
                actual_pnl=-500.0,
                actual_return_pct=-1.0,
                exit_reason="STOP_LOSS",
                success=False
            ))

        stats = memory_manager.get_success_rate()

        assert stats.total_trades == 5
        assert stats.winning_trades == 3
        assert stats.losing_trades == 2
        assert stats.win_rate == pytest.approx(0.6)

    def test_get_success_rate_by_symbol(self, memory_manager, sample_conditions):
        """Test success rate filtered by symbol"""
        # SPY trades
        for i in range(3):
            decision = TradeDecision(
                symbol="SPY",
                action="BUY",
                reasoning="Test",
                conditions=sample_conditions
            )
            trade_id = memory_manager.store_trade_decision(decision)
            memory_manager.update_trade_outcome(trade_id, TradeOutcome(
                trade_id=trade_id,
                exit_price=490.0,
                actual_pnl=1000.0,
                actual_return_pct=2.0,
                exit_reason="TAKE_PROFIT",
                success=True
            ))

        # QQQ trades
        qqq_conditions = MarketConditions(symbol="QQQ", price=420.0, rsi=35)
        for i in range(2):
            decision = TradeDecision(
                symbol="QQQ",
                action="BUY",
                reasoning="Test",
                conditions=qqq_conditions
            )
            trade_id = memory_manager.store_trade_decision(decision)
            memory_manager.update_trade_outcome(trade_id, TradeOutcome(
                trade_id=trade_id,
                exit_price=400.0,
                actual_pnl=-500.0,
                actual_return_pct=-4.76,
                exit_reason="STOP_LOSS",
                success=False
            ))

        spy_stats = memory_manager.get_success_rate(symbol="SPY")
        qqq_stats = memory_manager.get_success_rate(symbol="QQQ")

        assert spy_stats.total_trades == 3
        assert spy_stats.win_rate == pytest.approx(1.0)

        assert qqq_stats.total_trades == 2
        assert qqq_stats.win_rate == pytest.approx(0.0)


class TestRecommendation:
    """Tests for similar setup recommendation"""

    def test_recommendation_insufficient_data(self, memory_manager, sample_conditions):
        """Test recommendation with insufficient data"""
        rec = memory_manager.get_similar_setup_recommendation(
            sample_conditions,
            "Test reasoning"
        )

        assert rec['recommendation'] == 'INSUFFICIENT_DATA'
        assert rec['similar_count'] < 3

    def test_recommendation_with_data(self, memory_manager):
        """Test recommendation with sufficient data"""
        # Add 10 similar trades with 70% success rate
        for i in range(10):
            conditions = MarketConditions(
                symbol="SPY",
                price=480.0,
                rsi=32 + i,
                volume_ratio=1.5,
                bollinger_position=0.15
            )
            decision = TradeDecision(
                symbol="SPY",
                action="BUY",
                reasoning="RSI oversold bounce",
                conditions=conditions
            )
            trade_id = memory_manager.store_trade_decision(decision)

            success = i < 7  # 7 wins, 3 losses
            memory_manager.update_trade_outcome(trade_id, TradeOutcome(
                trade_id=trade_id,
                exit_price=490.0 if success else 470.0,
                actual_pnl=1000.0 if success else -500.0,
                actual_return_pct=2.0 if success else -1.0,
                exit_reason="TAKE_PROFIT" if success else "STOP_LOSS",
                success=success
            ))

        # Query
        query = MarketConditions(
            symbol="SPY",
            price=480.0,
            rsi=35,
            volume_ratio=1.6,
            bollinger_position=0.12
        )
        rec = memory_manager.get_similar_setup_recommendation(query, "RSI oversold")

        assert rec['recommendation'] in ['PROCEED', 'CAUTION', 'AVOID', 'INSUFFICIENT_DATA']
        assert rec['similar_count'] >= 3


class TestSessionManagement:
    """Tests for session management"""

    def test_start_session(self, memory_manager):
        """Test starting a session"""
        memory_manager.start_session(
            session_id="test_001",
            strategy="mean_reversion",
            symbols=["SPY", "QQQ"],
            portfolio_value=100000.0
        )
        # Should not raise

    def test_end_session(self, memory_manager):
        """Test ending a session"""
        memory_manager.start_session(
            session_id="test_002",
            strategy="mean_reversion",
            symbols=["SPY"],
            portfolio_value=100000.0
        )
        memory_manager.end_session(
            session_id="test_002",
            final_value=105000.0,
            status="COMPLETED"
        )
        # Should not raise


class TestOpenTrades:
    """Tests for tracking open trades"""

    def test_get_open_trades(self, memory_manager, sample_conditions):
        """Test getting open trades"""
        # Add some trades without outcomes
        for i in range(3):
            decision = TradeDecision(
                symbol=f"TEST{i}",
                action="BUY",
                reasoning="Test",
                conditions=sample_conditions,
                session_id="session_001"
            )
            memory_manager.store_trade_decision(decision)

        open_trades = memory_manager.get_open_trades(session_id="session_001")
        assert len(open_trades) == 3

    def test_open_trades_excludes_closed(self, memory_manager):
        """Test that closed trades are excluded from open trades"""
        # Create conditions for closed trade
        closed_conditions = MarketConditions(
            symbol="CLOSED",
            price=100.0,
            rsi=50.0
        )
        decision = TradeDecision(
            symbol="CLOSED",
            action="BUY",
            reasoning="Test",
            conditions=closed_conditions
        )
        trade_id = memory_manager.store_trade_decision(decision)
        memory_manager.update_trade_outcome(trade_id, TradeOutcome(
            trade_id=trade_id,
            exit_price=490.0,
            actual_pnl=1000.0,
            actual_return_pct=2.0,
            exit_reason="TAKE_PROFIT",
            success=True
        ))

        # Create conditions for open trade
        open_conditions = MarketConditions(
            symbol="OPEN",
            price=100.0,
            rsi=50.0
        )
        decision = TradeDecision(
            symbol="OPEN",
            action="BUY",
            reasoning="Test",
            conditions=open_conditions
        )
        memory_manager.store_trade_decision(decision)

        open_trades = memory_manager.get_open_trades()
        assert len(open_trades) == 1
        assert open_trades[0]['symbol'] == 'OPEN'


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
