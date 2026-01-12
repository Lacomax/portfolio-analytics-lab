#!/usr/bin/env python3
"""
Tests for Paper Trader V3.
Run with: pytest tests/test_paper_trader_v3.py -v
"""

import json
import pytest
from pathlib import Path
from datetime import datetime
from unittest.mock import Mock, patch

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from paper_trader_v3 import (
    Portfolio, Position, Trade, PaperTraderV3,
    MAX_POSITIONS, MAX_STOCK_POSITIONS, MAX_CRYPTO_POSITIONS,
    BREAKEVEN_PCT, TelegramNotifier
)


class TestPortfolio:
    """Tests for Portfolio class."""

    def test_portfolio_initialization(self):
        """Test portfolio initializes with correct values."""
        portfolio = Portfolio("test", 10000.0)
        assert portfolio.name == "test"
        assert portfolio.initial_capital == 10000.0
        assert portfolio.cash == 10000.0
        assert len(portfolio.positions) == 0
        assert len(portfolio.trades) == 0

    def test_portfolio_equity_no_positions(self):
        """Test equity calculation with no positions."""
        portfolio = Portfolio("test", 10000.0)
        assert portfolio.get_equity() == 10000.0

    def test_portfolio_count_by_type(self):
        """Test counting positions by type."""
        portfolio = Portfolio("test", 10000.0)
        
        # Add a crypto position
        portfolio.positions["BTC-USD"] = Position(
            symbol="BTC-USD", direction="long", entry_price=50000,
            shares=0.1, stop_loss=45000, target=60000, entry_time=datetime.now(),
            entry_commission=7.0
        )

        # Add a stock position
        portfolio.positions["AAPL"] = Position(
            symbol="AAPL", direction="long", entry_price=150,
            shares=10, stop_loss=140, target=170, entry_time=datetime.now(),
            entry_commission=1.5
        )
        
        counts = portfolio.count_by_type()
        assert counts["crypto"] == 1
        assert counts["stock"] == 1


class TestPosition:
    """Tests for Position class."""

    def test_position_pnl_long(self):
        """Test P&L calculation for long position."""
        pos = Position(
            symbol="AAPL", direction="long", entry_price=100,
            shares=10, stop_loss=90, target=120, entry_time=datetime.now(),
            entry_commission=1.5
        )
        
        # Price goes up
        pnl = pos.get_pnl(110)
        assert pnl == 100.0  # (110-100) * 10
        
        # Price goes down
        pnl = pos.get_pnl(95)
        assert pnl == -50.0  # (95-100) * 10

    def test_position_pnl_short(self):
        """Test P&L calculation for short position."""
        pos = Position(
            symbol="AAPL", direction="short", entry_price=100,
            shares=10, stop_loss=110, target=80, entry_time=datetime.now(),
            entry_commission=1.5
        )
        
        # Price goes down (profit for short)
        pnl = pos.get_pnl(90)
        assert pnl == 100.0  # (100-90) * 10
        
        # Price goes up (loss for short)
        pnl = pos.get_pnl(105)
        assert pnl == -50.0  # (100-105) * 10


class TestCommissions:
    """Tests for commission calculations."""

    def test_crypto_commission(self):
        """Test crypto commission is 0.14% flat."""
        trader = PaperTraderV3.__new__(PaperTraderV3)
        # Note: _price_fetcher is not needed for these tests
        
        # 000 crypto trade should be ~.80
        commission = trader._calculate_commission(1000, 2.0, "BTC-USD")
        expected = max(0.50, 2000 * 0.0014)  # 0.14%
        assert abs(commission - expected) < 0.01

    def test_stock_commission(self):
        """Test stock commission calculation."""
        trader = PaperTraderV3.__new__(PaperTraderV3)
        # Note: _price_fetcher is not needed for these tests
        
        # 100 shares at 0 = 000
        commission = trader._calculate_commission(100, 20.0, "AAPL")
        # Base: max(1.0, min(100*0.005, 2000*0.01)) = max(1.0, min(0.5, 20)) = 1.0
        # Spread: 2000 * 0.0002 = 0.4
        # Slippage: 2000 * 0.0002 = 0.4
        # Total: 1.0 + 0.4 + 0.4 = 1.8
        assert 1.5 < commission < 2.5


class TestPositionLimits:
    """Tests for position limit enforcement."""

    def test_max_positions_check(self):
        """Test that max positions limit is enforced."""
        trader = PaperTraderV3.__new__(PaperTraderV3)
        trader.aggressive = Portfolio("aggressive", 10000)

        # Add required attributes for _check_base_entry_criteria
        trader.calendar = Mock()
        trader.calendar.should_close_for_eod = Mock(return_value=(False, None))

        # Fill portfolio to max
        for i in range(MAX_POSITIONS):
            trader.aggressive.positions[f"SYM{i}"] = Position(
                symbol=f"SYM{i}", direction="long", entry_price=100,
                shares=10, stop_loss=90, target=110, entry_time=datetime.now(),
                entry_commission=1.5
            )

        # Try to add another
        signal = {"symbol": "NEW", "entry_quality": "EXCELLENT", "score": 50}
        can_enter, reason = trader._check_base_entry_criteria(signal, trader.aggressive)

        assert not can_enter
        assert "Max positions" in reason


class TestTelegramNotifier:
    """Tests for TelegramNotifier."""

    @patch("os.environ.get")
    def test_notifier_disabled_without_credentials(self, mock_env):
        """Test notifier is disabled when credentials missing."""
        mock_env.return_value = None
        notifier = TelegramNotifier()
        assert notifier.enabled == False

    @patch("os.environ.get")
    def test_notifier_enabled_with_credentials(self, mock_env):
        """Test notifier is enabled when credentials present."""
        mock_env.side_effect = lambda k, d=None: "test_value" if k in ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"] else d
        notifier = TelegramNotifier()
        assert notifier.enabled == True


class TestStateValidation:
    """Tests for state validation."""

    def test_load_positions_validates_required_fields(self):
        """Test that position loading validates required fields."""
        trader = PaperTraderV3.__new__(PaperTraderV3)
        trader.aggressive = Portfolio("aggressive", 10000)
        
        # Position missing required field
        invalid_positions = [{"symbol": "AAPL"}]  # Missing direction, price, etc.
        
        trader._load_positions(trader.aggressive, invalid_positions)
        
        # Should not load invalid position
        assert len(trader.aggressive.positions) == 0

    def test_load_positions_validates_values(self):
        """Test that position loading validates field values."""
        trader = PaperTraderV3.__new__(PaperTraderV3)
        trader.aggressive = Portfolio("aggressive", 10000)
        
        # Position with invalid direction
        invalid_positions = [{
            "symbol": "AAPL",
            "direction": "invalid",
            "entry_price": 100,
            "shares": 10,
            "entry_time": datetime.now().isoformat()
        }]
        
        trader._load_positions(trader.aggressive, invalid_positions)
        
        # Should not load invalid position
        assert len(trader.aggressive.positions) == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
