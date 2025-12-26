#!/usr/bin/env python3
"""
Tests for Trading MCP Server
============================
Comprehensive tests for the 6 MCP trading tools.
"""

import os
import sys
import pytest
import asyncio
import tempfile
from datetime import datetime
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.mcp_server import TradingMCPServer, RiskLimits, PortfolioPosition


@pytest.fixture
def temp_db():
    """Create a temporary database for testing"""
    with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
        db_path = f.name
    yield db_path
    if os.path.exists(db_path):
        os.remove(db_path)


@pytest.fixture
def mcp_server(temp_db):
    """Create an MCP server for testing"""
    server = TradingMCPServer(
        broker_client=None,
        memory_db_path=temp_db,
        paper_trading=True
    )
    server.start_session(
        session_id="test_session",
        strategy="test_strategy",
        symbols=["SPY", "QQQ", "IWM"],
        initial_capital=100000.0
    )
    # Override market status check for testing
    server._get_market_status = lambda x: "OPEN"
    return server


@pytest.fixture
def event_loop():
    """Create an event loop for async tests"""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


class TestToolDefinitions:
    """Tests for tool definitions"""

    def test_get_tools(self, mcp_server):
        """Test that all 36 tools are defined"""
        tools = mcp_server.get_tools()
        assert len(tools) == 36

        tool_names = [t['name'] for t in tools]
        # Core trading tools (6)
        assert 'wait_and_check_time' in tool_names
        assert 'get_market_snapshot' in tool_names
        assert 'find_similar_historical_setups' in tool_names
        assert 'execute_trade' in tool_names
        assert 'get_portfolio_status' in tool_names
        assert 'save_decision_to_memory' in tool_names
        # Ensemble tools (5)
        assert 'get_ensemble_signal' in tool_names
        assert 'get_strategy_rankings' in tool_names
        assert 'scan_for_opportunities' in tool_names
        # Risk & Regime tools (3)
        assert 'get_risk_status' in tool_names
        assert 'get_market_regime' in tool_names
        assert 'calculate_position_size' in tool_names
        # Live signal tools (2) - validated profitable
        assert 'get_live_signal' in tool_names
        assert 'scan_live_market' in tool_names

    def test_tool_schema(self, mcp_server):
        """Test that tools have proper schemas"""
        tools = mcp_server.get_tools()

        for tool in tools:
            assert 'name' in tool
            assert 'description' in tool
            assert 'input_schema' in tool
            assert 'type' in tool['input_schema']
            assert tool['input_schema']['type'] == 'object'


class TestWaitAndCheckTime:
    """Tests for wait_and_check_time tool"""

    @pytest.mark.asyncio
    async def test_wait_returns_time(self, mcp_server):
        """Test that wait returns current time"""
        result = await mcp_server.wait_and_check_time(1)

        assert 'current_time' in result
        assert 'current_date' in result
        assert 'market_status' in result
        assert 'minutes_until_close' in result
        assert result['waited_seconds'] == 1

    @pytest.mark.asyncio
    async def test_market_status_values(self, mcp_server):
        """Test that market status is valid"""
        result = await mcp_server.wait_and_check_time(1)

        valid_statuses = [
            'OPEN', 'PRE_MARKET', 'POST_MARKET',
            'CLOSED_WEEKEND', 'OPEN_CAUTION', 'CLOSE_CAUTION'
        ]
        assert result['market_status'] in valid_statuses


class TestGetMarketSnapshot:
    """Tests for get_market_snapshot tool"""

    @pytest.mark.asyncio
    async def test_snapshot_single_symbol(self, mcp_server):
        """Test snapshot for single symbol"""
        result = await mcp_server.get_market_snapshot(['SPY'])

        assert 'timestamp' in result
        assert 'snapshots' in result
        assert 'SPY' in result['snapshots']

        spy_data = result['snapshots']['SPY']
        assert 'price' in spy_data
        assert 'change_pct' in spy_data
        assert 'rsi' in spy_data
        assert 'volume_ratio' in spy_data
        assert 'signal' in spy_data

    @pytest.mark.asyncio
    async def test_snapshot_multiple_symbols(self, mcp_server):
        """Test snapshot for multiple symbols"""
        result = await mcp_server.get_market_snapshot(['SPY', 'QQQ', 'IWM'])

        assert len(result['snapshots']) == 3
        for symbol in ['SPY', 'QQQ', 'IWM']:
            assert symbol in result['snapshots']

    @pytest.mark.asyncio
    async def test_signal_values(self, mcp_server):
        """Test that signals are valid"""
        result = await mcp_server.get_market_snapshot(['SPY'])

        valid_signals = ['STRONG_BUY', 'BUY', 'HOLD', 'SELL', 'STRONG_SELL']
        assert result['snapshots']['SPY']['signal'] in valid_signals


class TestFindSimilarHistoricalSetups:
    """Tests for find_similar_historical_setups tool"""

    @pytest.mark.asyncio
    async def test_find_similar_empty_db(self, mcp_server):
        """Test finding similar setups with empty database"""
        result = await mcp_server.find_similar_historical_setups(
            conditions={
                'symbol': 'SPY',
                'price': 480.0,
                'rsi': 32.0
            },
            reasoning='RSI oversold expecting bounce'
        )

        assert 'recommendation' in result
        assert result['recommendation'] == 'INSUFFICIENT_DATA'

    @pytest.mark.asyncio
    async def test_find_similar_with_data(self, mcp_server):
        """Test finding similar setups with data"""
        # First, add some trades
        for i in range(5):
            await mcp_server.execute_trade(
                symbol='SPY',
                action='BUY',
                quantity=50,
                reasoning=f'Test trade {i}'
            )

        result = await mcp_server.find_similar_historical_setups(
            conditions={
                'symbol': 'SPY',
                'price': 480.0,
                'rsi': 35.0,
                'volume_ratio': 1.5
            },
            reasoning='RSI oversold test'
        )

        assert 'recommendation' in result
        assert 'message' in result
        assert 'similar_count' in result


class TestExecuteTrade:
    """Tests for execute_trade tool"""

    @pytest.mark.asyncio
    async def test_execute_buy(self, mcp_server):
        """Test executing a buy order"""
        result = await mcp_server.execute_trade(
            symbol='SPY',
            action='BUY',
            quantity=30,  # ~$14k < 20% of $100k
            reasoning='Test buy order'
        )

        assert result['status'] == 'EXECUTED'
        assert result['trade_id'] is not None
        assert result['symbol'] == 'SPY'
        assert result['action'] == 'BUY'
        assert result['quantity'] == 30
        assert 'fill_price' in result
        assert 'stop_loss' in result
        assert 'target' in result

    @pytest.mark.asyncio
    async def test_execute_sell(self, mcp_server):
        """Test executing a sell order"""
        # First buy
        await mcp_server.execute_trade(
            symbol='SPY',
            action='BUY',
            quantity=30,  # ~$14k < 20% of $100k
            reasoning='Buy to sell'
        )

        # Then sell
        result = await mcp_server.execute_trade(
            symbol='SPY',
            action='SELL',
            quantity=30,
            reasoning='Test sell'
        )

        assert result['status'] == 'EXECUTED'
        assert result['action'] == 'SELL'

    @pytest.mark.asyncio
    async def test_risk_limit_max_positions(self, mcp_server):
        """Test that max positions limit is enforced"""
        # Fill up positions with small sizes
        for symbol in ['AAPL', 'MSFT', 'GOOGL']:
            await mcp_server.execute_trade(
                symbol=symbol,
                action='BUY',
                quantity=30,  # Small quantity to pass position size check
                reasoning='Fill positions'
            )

        # Try to open 4th position (should be rejected)
        result = await mcp_server.execute_trade(
            symbol='NVDA',
            action='BUY',
            quantity=30,
            reasoning='Exceed max positions'
        )

        assert result['status'] == 'REJECTED'
        assert 'Max positions' in result['reason'] or 'positions' in result['reason'].lower()

    @pytest.mark.asyncio
    async def test_risk_limit_position_size(self, mcp_server):
        """Test that position size limit is enforced"""
        # Try to buy too large position (>20% of portfolio)
        # With $100k portfolio, 20% = $20k
        # If SPY is ~$480, max quantity would be ~41 shares
        result = await mcp_server.execute_trade(
            symbol='SPY',
            action='BUY',
            quantity=100,  # ~$48k > $20k limit
            reasoning='Test position size limit'
        )

        assert result['status'] == 'REJECTED'
        assert 'size' in result['reason'].lower()


class TestGetPortfolioStatus:
    """Tests for get_portfolio_status tool"""

    @pytest.mark.asyncio
    async def test_portfolio_empty(self, mcp_server):
        """Test portfolio status with no positions"""
        result = await mcp_server.get_portfolio_status()

        assert 'total_value' in result
        assert 'cash' in result
        assert 'positions' in result
        assert result['positions_count'] == 0
        assert result['total_value'] == pytest.approx(100000.0, rel=0.01)

    @pytest.mark.asyncio
    async def test_portfolio_with_positions(self, mcp_server):
        """Test portfolio status with positions"""
        await mcp_server.execute_trade(
            symbol='SPY',
            action='BUY',
            quantity=30,  # ~$14k < 20% of $100k
            reasoning='Test position'
        )

        result = await mcp_server.get_portfolio_status()

        assert result['positions_count'] == 1
        assert len(result['positions']) == 1
        assert result['positions'][0]['symbol'] == 'SPY'
        assert result['positions'][0]['qty'] == 30

    @pytest.mark.asyncio
    async def test_portfolio_pnl_tracking(self, mcp_server):
        """Test that P&L is tracked"""
        await mcp_server.execute_trade(
            symbol='SPY',
            action='BUY',
            quantity=30,  # ~$14k < 20% of $100k
            reasoning='Test P&L'
        )

        result = await mcp_server.get_portfolio_status()

        assert 'unrealized_pnl' in result
        assert 'realized_pnl' in result
        assert 'day_pnl' in result
        assert 'day_pnl_pct' in result


class TestSaveDecisionToMemory:
    """Tests for save_decision_to_memory tool"""

    @pytest.mark.asyncio
    async def test_save_buy_decision(self, mcp_server):
        """Test saving a buy decision"""
        result = await mcp_server.save_decision_to_memory(
            symbol='SPY',
            action='BUY',
            reasoning='RSI oversold at 30, expecting bounce'
        )

        assert result['status'] == 'SAVED'
        assert result['trade_id'] is not None
        assert result['symbol'] == 'SPY'
        assert result['action'] == 'BUY'

    @pytest.mark.asyncio
    async def test_save_skip_decision(self, mcp_server):
        """Test saving a SKIP decision"""
        result = await mcp_server.save_decision_to_memory(
            symbol='QQQ',
            action='SKIP',
            reasoning='RSI at 50, no clear signal, waiting for better setup'
        )

        assert result['status'] == 'SAVED'
        assert result['action'] == 'SKIP'

    @pytest.mark.asyncio
    async def test_save_with_conditions(self, mcp_server):
        """Test saving decision with conditions"""
        result = await mcp_server.save_decision_to_memory(
            symbol='IWM',
            action='SHORT',
            reasoning='RSI overbought',
            conditions={
                'price': 220.0,
                'rsi': 72.0,
                'volume_ratio': 1.8
            },
            confidence=0.75
        )

        assert result['status'] == 'SAVED'


class TestToolExecution:
    """Tests for generic tool execution"""

    @pytest.mark.asyncio
    async def test_execute_valid_tool(self, mcp_server):
        """Test executing a valid tool"""
        result = await mcp_server.execute_tool(
            'wait_and_check_time',
            {'seconds': 1}
        )

        assert 'error' not in result
        assert 'current_time' in result

    @pytest.mark.asyncio
    async def test_execute_invalid_tool(self, mcp_server):
        """Test executing an invalid tool"""
        result = await mcp_server.execute_tool(
            'invalid_tool_name',
            {}
        )

        assert 'error' in result


class TestSessionManagement:
    """Tests for session management"""

    def test_start_session(self, temp_db):
        """Test starting a session"""
        server = TradingMCPServer(memory_db_path=temp_db)
        server.start_session(
            session_id='test_001',
            strategy='mean_reversion',
            symbols=['SPY'],
            initial_capital=50000.0
        )

        assert server.session_id == 'test_001'
        assert server.portfolio_value == 50000.0

    def test_end_session(self, mcp_server):
        """Test ending a session"""
        mcp_server.end_session(status='COMPLETED')
        assert mcp_server.session_id is None


class TestRiskLimits:
    """Tests for risk limits configuration"""

    def test_default_risk_limits(self, mcp_server):
        """Test default risk limits"""
        limits = mcp_server.risk_limits

        assert limits.max_position_pct == 0.20
        assert limits.max_positions == 3
        assert limits.max_daily_loss_pct == 0.05
        assert limits.stop_loss_pct == 0.08
        assert limits.target_gain_pct == 0.12

    def test_custom_risk_limits(self, temp_db):
        """Test custom risk limits"""
        custom_limits = RiskLimits(
            max_position_pct=0.15,
            max_positions=5,
            max_daily_loss_pct=0.03
        )

        server = TradingMCPServer(
            memory_db_path=temp_db,
            risk_limits=custom_limits
        )

        assert server.risk_limits.max_position_pct == 0.15
        assert server.risk_limits.max_positions == 5


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
