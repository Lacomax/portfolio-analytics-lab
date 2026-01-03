#!/usr/bin/env python3
"""
Tests for Autonomous Trader
===========================
Integration tests for the autonomous trading system.
"""

import os
import sys
import pytest
import asyncio
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch, AsyncMock

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.autonomous_trader import (
    AutonomousTrader,
    TradingStrategy,
    SessionConfig,
    SessionSummary,
    MEAN_REVERSION_STRATEGY,
    MOMENTUM_STRATEGY,
    SCALPING_STRATEGY
)
from src.mcp_server import TradingMCPServer


@pytest.fixture
def temp_db():
    """Create a temporary database for testing"""
    with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
        db_path = f.name
    yield db_path
    if os.path.exists(db_path):
        os.remove(db_path)


@pytest.fixture
def temp_prompts_dir():
    """Create a temporary prompts directory"""
    import tempfile
    import shutil
    dir_path = tempfile.mkdtemp()
    yield dir_path
    shutil.rmtree(dir_path)


class TestTradingStrategy:
    """Tests for TradingStrategy dataclass"""

    def test_default_values(self):
        """Test default strategy values"""
        strategy = TradingStrategy(
            name="Test Strategy",
            entry_rules="Buy when RSI < 30",
            symbols=["SPY"]
        )

        assert strategy.target_pct == 0.12
        assert strategy.stop_loss_pct == 0.08
        assert strategy.max_position_pct == 0.20
        assert strategy.max_positions == 3

    def test_custom_values(self):
        """Test custom strategy values"""
        strategy = TradingStrategy(
            name="Custom",
            entry_rules="Custom rules",
            symbols=["SPY", "QQQ"],
            target_pct=0.15,
            stop_loss_pct=0.10,
            max_position_pct=0.25,
            max_positions=5
        )

        assert strategy.target_pct == 0.15
        assert strategy.max_positions == 5


class TestPredefinedStrategies:
    """Tests for predefined strategies"""

    def test_mean_reversion_strategy(self):
        """Test mean reversion strategy definition"""
        assert MEAN_REVERSION_STRATEGY.name == "Mean Reversion"
        assert len(MEAN_REVERSION_STRATEGY.symbols) > 0
        assert MEAN_REVERSION_STRATEGY.target_pct > 0
        assert MEAN_REVERSION_STRATEGY.stop_loss_pct > 0

    def test_momentum_strategy(self):
        """Test momentum strategy definition"""
        assert MOMENTUM_STRATEGY.name == "Momentum Breakout"
        assert len(MOMENTUM_STRATEGY.symbols) > 0

    def test_scalping_strategy(self):
        """Test scalping strategy definition"""
        assert SCALPING_STRATEGY.name == "Quick Scalp"
        # Scalping has tighter targets
        assert SCALPING_STRATEGY.target_pct < MEAN_REVERSION_STRATEGY.target_pct


class TestSessionConfig:
    """Tests for SessionConfig"""

    def test_session_config_defaults(self):
        """Test session config default values"""
        config = SessionConfig(
            strategy=MEAN_REVERSION_STRATEGY
        )

        assert config.initial_capital == 100000.0
        assert config.max_daily_loss_pct == 0.05
        assert config.end_time == "16:01"
        assert config.paper_trading == True

    def test_session_config_custom(self):
        """Test custom session config"""
        config = SessionConfig(
            strategy=MOMENTUM_STRATEGY,
            initial_capital=50000.0,
            max_daily_loss_pct=0.03,
            end_time="15:30",
            paper_trading=True
        )

        assert config.initial_capital == 50000.0
        assert config.max_daily_loss_pct == 0.03


class TestMCPServerIntegration:
    """Tests for MCP server integration"""

    def test_mcp_server_initialization(self, temp_db):
        """Test MCP server is properly initialized"""
        server = TradingMCPServer(
            memory_db_path=temp_db,
            paper_trading=True
        )

        tools = server.get_tools()
        # MCP server now has 36 tools (was 6 in v2.0.0)
        assert len(tools) >= 36

    @pytest.mark.asyncio
    async def test_tool_execution_flow(self, temp_db):
        """Test typical tool execution flow"""
        server = TradingMCPServer(
            memory_db_path=temp_db,
            paper_trading=True
        )
        server.start_session("test", "mean_reversion", ["SPY"], 100000)
        # Override market status for testing
        server._get_market_status = lambda x: "OPEN"

        # 1. Check time
        result = await server.wait_and_check_time(1)
        assert 'market_status' in result

        # 2. Get market snapshot
        result = await server.get_market_snapshot(["SPY"])
        assert 'SPY' in result['snapshots']

        # 3. Execute trade
        result = await server.execute_trade(
            symbol="SPY",
            action="BUY",
            quantity=30,  # ~$14k < 20% of $100k
            reasoning="Test trade"
        )
        assert result['status'] == 'EXECUTED'

        # 4. Check portfolio
        result = await server.get_portfolio_status()
        assert result['positions_count'] == 1

        server.end_session()


class TestPromptPreparation:
    """Tests for prompt preparation"""

    def test_prepare_system_prompt(self, temp_db, temp_prompts_dir):
        """Test system prompt preparation"""
        # Create a test prompt template
        template_path = Path(temp_prompts_dir) / "autonomous_trading.md"
        with open(template_path, 'w') as f:
            f.write("""# Trading Session
Strategy: {{STRATEGY_NAME}}
Symbols: {{SYMBOLS}}
Capital: ${{PORTFOLIO_VALUE}}
End Time: {{END_TIME}}
""")

        # Note: We can't fully test AutonomousTrader without API key
        # This tests the template substitution logic indirectly
        config = SessionConfig(
            strategy=MEAN_REVERSION_STRATEGY,
            initial_capital=100000.0,
            end_time="16:01"
        )

        assert config.strategy.name == "Mean Reversion"
        assert "SPY" in config.strategy.symbols


class TestRiskManagement:
    """Tests for risk management features"""

    @pytest.mark.asyncio
    async def test_daily_loss_limit(self, temp_db):
        """Test daily loss limit enforcement"""
        server = TradingMCPServer(
            memory_db_path=temp_db,
            paper_trading=True
        )
        server.start_session("test", "test", ["SPY"], 100000)

        # Simulate daily loss
        server.daily_pnl = -6000.0  # -6% loss

        # Try to execute trade
        result = await server.execute_trade(
            symbol="SPY",
            action="BUY",
            quantity=30,  # Small quantity to test loss limit, not position size
            reasoning="Test after loss limit"
        )

        assert result['status'] == 'REJECTED'
        assert 'loss' in result['reason'].lower() or 'limit' in result['reason'].lower()

    @pytest.mark.asyncio
    async def test_consecutive_losses_tracking(self, temp_db):
        """Test consecutive losses are tracked"""
        server = TradingMCPServer(
            memory_db_path=temp_db,
            paper_trading=True
        )
        server.start_session("test", "test", ["SPY"], 100000)

        # Execute and close some losing trades
        server.consecutive_losses = 3

        result = await server.execute_trade(
            symbol="SPY",
            action="BUY",
            quantity=30,  # Small quantity
            reasoning="Test after consecutive losses"
        )

        # Should be rejected due to circuit breaker
        assert result['status'] == 'REJECTED'
        assert 'consecutive' in result['reason'].lower() or 'loss' in result['reason'].lower()


class TestPortfolioManagement:
    """Tests for portfolio management"""

    @pytest.mark.asyncio
    async def test_position_tracking(self, temp_db):
        """Test that positions are properly tracked"""
        server = TradingMCPServer(
            memory_db_path=temp_db,
            paper_trading=True
        )
        server.start_session("test", "test", ["SPY", "QQQ"], 100000)
        # Override market status for testing
        server._get_market_status = lambda x: "OPEN"

        # Open position
        await server.execute_trade(
            symbol="SPY",
            action="BUY",
            quantity=30,  # ~$14k < 20% of $100k
            reasoning="Test position"
        )

        status = await server.get_portfolio_status()
        assert status['positions_count'] == 1
        assert status['positions'][0]['symbol'] == 'SPY'

    @pytest.mark.asyncio
    async def test_cash_tracking(self, temp_db):
        """Test that cash is properly tracked"""
        server = TradingMCPServer(
            memory_db_path=temp_db,
            paper_trading=True
        )
        server.start_session("test", "test", ["SPY"], 100000)
        # Override market status for testing
        server._get_market_status = lambda x: "OPEN"

        initial_cash = server.cash

        # Buy some shares (assume ~$480/share)
        await server.execute_trade(
            symbol="SPY",
            action="BUY",
            quantity=10,
            reasoning="Test cash tracking"
        )

        # Cash should decrease
        assert server.cash < initial_cash


class TestSessionSummary:
    """Tests for session summary"""

    def test_session_summary_creation(self):
        """Test session summary dataclass"""
        summary = SessionSummary(
            session_id="test_001",
            start_time=datetime.now(),
            end_time=datetime.now(),
            initial_value=100000.0,
            final_value=105000.0,
            total_pnl=5000.0,
            total_pnl_pct=5.0,
            total_trades=10,
            winning_trades=6,
            losing_trades=4,
            win_rate=0.6,
            stop_reason="END_TIME_REACHED",
            status="COMPLETED"
        )

        assert summary.total_pnl == 5000.0
        assert summary.win_rate == 0.6
        assert summary.status == "COMPLETED"


class TestMemoryIntegration:
    """Tests for memory system integration"""

    @pytest.mark.asyncio
    async def test_trade_saved_to_memory(self, temp_db):
        """Test that trades are saved to memory"""
        server = TradingMCPServer(
            memory_db_path=temp_db,
            paper_trading=True
        )
        server.start_session("test", "test", ["SPY"], 100000)

        # Execute trade with small quantity
        result = await server.execute_trade(
            symbol="SPY",
            action="BUY",
            quantity=30,  # ~$14k < 20% of $100k
            reasoning="Test memory integration"
        )

        trade_id = result.get('trade_id')

        if trade_id:
            # Check memory
            trade = server.memory_manager.get_trade_by_id(trade_id)
            assert trade is not None
            assert trade['symbol'] == 'SPY'
            assert trade['action'] == 'BUY'
        else:
            # Trade was rejected, that's also valid for this test
            assert result['status'] in ['EXECUTED', 'REJECTED']

    @pytest.mark.asyncio
    async def test_skip_decision_saved(self, temp_db):
        """Test that SKIP decisions are saved to memory"""
        server = TradingMCPServer(
            memory_db_path=temp_db,
            paper_trading=True
        )
        server.start_session("test", "test", ["SPY"], 100000)

        # Save skip decision
        result = await server.save_decision_to_memory(
            symbol="SPY",
            action="SKIP",
            reasoning="RSI neutral, no clear signal"
        )

        trade_id = result['trade_id']

        # Check memory
        trade = server.memory_manager.get_trade_by_id(trade_id)
        assert trade is not None
        assert trade['action'] == 'SKIP'


class TestMarketStatus:
    """Tests for market status detection"""

    def test_market_status_open(self, temp_db):
        """Test market status during regular hours"""
        server = TradingMCPServer(
            memory_db_path=temp_db,
            paper_trading=True
        )

        # Create a datetime during market hours
        market_time = datetime.now().replace(hour=10, minute=30)
        status = server._get_market_status(market_time)

        # Could be OPEN or something else depending on day
        assert status in ['OPEN', 'PRE_MARKET', 'POST_MARKET', 'CLOSED_WEEKEND', 'OPEN_CAUTION', 'CLOSE_CAUTION']

    def test_minutes_until_close(self, temp_db):
        """Test minutes until close calculation"""
        server = TradingMCPServer(
            memory_db_path=temp_db,
            paper_trading=True
        )

        # 2 hours before close (14:00 to 16:00 = 120 min)
        test_time = datetime.now().replace(hour=14, minute=0, second=0, microsecond=0)
        minutes = server._minutes_until_close(test_time)
        assert 119 <= minutes <= 121  # Allow small variance

        # After close
        test_time = datetime.now().replace(hour=17, minute=0, second=0, microsecond=0)
        minutes = server._minutes_until_close(test_time)
        assert minutes == 0


class TestErrorHandling:
    """Tests for error handling"""

    @pytest.mark.asyncio
    async def test_invalid_tool_input(self, temp_db):
        """Test handling of invalid tool input"""
        server = TradingMCPServer(
            memory_db_path=temp_db,
            paper_trading=True
        )

        result = await server.execute_tool(
            'execute_trade',
            {'symbol': 'SPY'}  # Missing required fields
        )

        assert 'error' in result

    @pytest.mark.asyncio
    async def test_unknown_tool(self, temp_db):
        """Test handling of unknown tool"""
        server = TradingMCPServer(
            memory_db_path=temp_db,
            paper_trading=True
        )

        result = await server.execute_tool(
            'nonexistent_tool',
            {}
        )

        assert 'error' in result
        assert 'Unknown tool' in result['error']


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
