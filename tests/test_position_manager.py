#!/usr/bin/env python3
"""
Tests for Position Manager
==========================
Comprehensive tests for automated stop-loss and take-profit management.
"""

import pytest
import asyncio
import sys
from datetime import datetime, timedelta
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.position_manager import (
    PositionManager,
    ManagedPosition,
    PositionManagerConfig,
    PositionSide,
    ExitReason
)


class TestManagedPosition:
    """Tests for ManagedPosition dataclass"""

    @pytest.fixture
    def long_position(self):
        return ManagedPosition(
            symbol="SPY",
            side=PositionSide.LONG,
            quantity=100,
            entry_price=480.0,
            entry_time=datetime.now(),
            stop_loss_price=408.0,  # -15%
            take_profit_price=600.0,  # +25%
            trailing_stop_pct=0.05,
            highest_price=480.0,
            current_price=480.0
        )

    @pytest.fixture
    def short_position(self):
        return ManagedPosition(
            symbol="AAPL",
            side=PositionSide.SHORT,
            quantity=50,
            entry_price=200.0,
            entry_time=datetime.now(),
            stop_loss_price=230.0,  # -15%
            take_profit_price=150.0,  # +25%
            trailing_stop_pct=0.05,
            lowest_price=200.0,
            current_price=200.0
        )

    def test_long_unrealized_pnl_profit(self, long_position):
        """Long position profit calculation"""
        long_position.current_price = 500.0
        pnl = long_position.unrealized_pnl
        assert pnl == 2000.0  # (500-480) * 100

    def test_long_unrealized_pnl_loss(self, long_position):
        """Long position loss calculation"""
        long_position.current_price = 460.0
        pnl = long_position.unrealized_pnl
        assert pnl == -2000.0  # (460-480) * 100

    def test_short_unrealized_pnl_profit(self, short_position):
        """Short position profit calculation"""
        short_position.current_price = 180.0
        pnl = short_position.unrealized_pnl
        assert pnl == 1000.0  # (200-180) * 50

    def test_short_unrealized_pnl_loss(self, short_position):
        """Short position loss calculation"""
        short_position.current_price = 220.0
        pnl = short_position.unrealized_pnl
        assert pnl == -1000.0  # (200-220) * 50

    def test_unrealized_pnl_pct(self, long_position):
        """P&L percentage calculation"""
        long_position.current_price = 504.0  # +5%
        pnl_pct = long_position.unrealized_pnl_pct
        assert pnl_pct == pytest.approx(5.0)

    def test_position_value(self, long_position):
        """Position value calculation"""
        long_position.current_price = 500.0
        value = long_position.position_value
        assert value == 50000.0

    def test_age_minutes(self, long_position):
        """Position age calculation"""
        long_position.entry_time = datetime.now() - timedelta(minutes=30)
        assert long_position.age_minutes == pytest.approx(30, abs=1)


class TestStopLoss:
    """Tests for stop loss logic"""

    @pytest.fixture
    def long_position(self):
        return ManagedPosition(
            symbol="SPY",
            side=PositionSide.LONG,
            quantity=100,
            entry_price=480.0,
            entry_time=datetime.now(),
            stop_loss_price=432.0,  # -10%
            take_profit_price=528.0,  # +10%
            current_price=480.0
        )

    def test_long_stop_loss_not_triggered(self, long_position):
        """Stop loss not triggered above threshold"""
        long_position.current_price = 450.0  # Above stop loss
        should_exit, reason = long_position.should_exit()
        assert not should_exit
        assert reason is None

    def test_long_stop_loss_triggered(self, long_position):
        """Stop loss triggered at threshold"""
        long_position.current_price = 432.0  # At stop loss
        should_exit, reason = long_position.should_exit()
        assert should_exit
        assert reason == ExitReason.STOP_LOSS

    def test_long_stop_loss_triggered_below(self, long_position):
        """Stop loss triggered below threshold"""
        long_position.current_price = 400.0  # Below stop loss
        should_exit, reason = long_position.should_exit()
        assert should_exit
        assert reason == ExitReason.STOP_LOSS

    def test_short_stop_loss_triggered(self):
        """Short stop loss triggered above threshold"""
        pos = ManagedPosition(
            symbol="AAPL",
            side=PositionSide.SHORT,
            quantity=50,
            entry_price=200.0,
            entry_time=datetime.now(),
            stop_loss_price=220.0,  # +10% (loss for short)
            take_profit_price=180.0,
            current_price=225.0  # Above stop loss
        )
        should_exit, reason = pos.should_exit()
        assert should_exit
        assert reason == ExitReason.STOP_LOSS


class TestTakeProfit:
    """Tests for take profit logic"""

    @pytest.fixture
    def long_position(self):
        return ManagedPosition(
            symbol="SPY",
            side=PositionSide.LONG,
            quantity=100,
            entry_price=480.0,
            entry_time=datetime.now(),
            stop_loss_price=432.0,
            take_profit_price=528.0,  # +10%
            current_price=480.0
        )

    def test_long_take_profit_not_triggered(self, long_position):
        """Take profit not triggered below threshold"""
        long_position.current_price = 500.0  # Below take profit
        should_exit, reason = long_position.should_exit()
        assert not should_exit

    def test_long_take_profit_triggered(self, long_position):
        """Take profit triggered at threshold"""
        long_position.current_price = 528.0  # At take profit
        should_exit, reason = long_position.should_exit()
        assert should_exit
        assert reason == ExitReason.TAKE_PROFIT

    def test_long_take_profit_triggered_above(self, long_position):
        """Take profit triggered above threshold"""
        long_position.current_price = 550.0  # Above take profit
        should_exit, reason = long_position.should_exit()
        assert should_exit
        assert reason == ExitReason.TAKE_PROFIT

    def test_short_take_profit_triggered(self):
        """Short take profit triggered below threshold"""
        pos = ManagedPosition(
            symbol="AAPL",
            side=PositionSide.SHORT,
            quantity=50,
            entry_price=200.0,
            entry_time=datetime.now(),
            stop_loss_price=220.0,
            take_profit_price=180.0,  # -10% (profit for short)
            current_price=175.0  # Below take profit
        )
        should_exit, reason = pos.should_exit()
        assert should_exit
        assert reason == ExitReason.TAKE_PROFIT


class TestTrailingStop:
    """Tests for trailing stop logic"""

    @pytest.fixture
    def long_position(self):
        return ManagedPosition(
            symbol="SPY",
            side=PositionSide.LONG,
            quantity=100,
            entry_price=100.0,
            entry_time=datetime.now(),
            stop_loss_price=85.0,
            take_profit_price=150.0,
            trailing_stop_pct=0.05,  # 5%
            highest_price=100.0,
            current_price=100.0
        )

    def test_trailing_stop_activation(self, long_position):
        """Trailing stop should activate at 5% gain"""
        assert not long_position.trailing_stop_activated

        # Price rises 5%
        long_position.update_price(105.0)
        assert long_position.trailing_stop_activated
        assert long_position.highest_price == 105.0

    def test_trailing_stop_not_activated_below_threshold(self, long_position):
        """Trailing stop should not activate below threshold"""
        long_position.update_price(104.0)  # +4%
        assert not long_position.trailing_stop_activated

    def test_trailing_stop_tracks_highest(self, long_position):
        """Trailing stop should track highest price"""
        long_position.update_price(105.0)  # Activate
        long_position.update_price(110.0)
        assert long_position.highest_price == 110.0

        long_position.update_price(108.0)  # Price drops
        assert long_position.highest_price == 110.0  # Should not change

    def test_trailing_stop_triggered(self, long_position):
        """Trailing stop should trigger on pullback"""
        long_position.update_price(105.0)  # Activate at +5%
        long_position.update_price(110.0)  # New high

        # Price drops 5% from high
        long_position.update_price(104.5)  # 110 * 0.95 = 104.5
        should_exit, reason = long_position.should_exit()
        assert should_exit
        assert reason == ExitReason.TRAILING_STOP

    def test_trailing_stop_not_triggered_above_trail(self, long_position):
        """Trailing stop should not trigger above trail level"""
        long_position.update_price(105.0)  # Activate
        long_position.update_price(110.0)  # New high

        long_position.update_price(106.0)  # Above 104.5 trail level
        should_exit, reason = long_position.should_exit()
        assert not should_exit


class TestPriceUpdate:
    """Tests for price update logic"""

    def test_update_long_highest_price(self):
        """Update should track highest price for long"""
        pos = ManagedPosition(
            symbol="SPY",
            side=PositionSide.LONG,
            quantity=100,
            entry_price=100.0,
            entry_time=datetime.now(),
            stop_loss_price=90.0,
            take_profit_price=120.0,
            highest_price=100.0,
            current_price=100.0
        )

        pos.update_price(105.0)
        assert pos.highest_price == 105.0
        assert pos.current_price == 105.0

        pos.update_price(102.0)
        assert pos.highest_price == 105.0  # Should not decrease
        assert pos.current_price == 102.0

    def test_update_short_lowest_price(self):
        """Update should track lowest price for short"""
        pos = ManagedPosition(
            symbol="AAPL",
            side=PositionSide.SHORT,
            quantity=50,
            entry_price=100.0,
            entry_time=datetime.now(),
            stop_loss_price=110.0,
            take_profit_price=80.0,
            lowest_price=100.0,
            current_price=100.0
        )

        pos.update_price(95.0)
        assert pos.lowest_price == 95.0

        pos.update_price(97.0)
        assert pos.lowest_price == 95.0  # Should not increase


class TestPositionManager:
    """Tests for PositionManager class"""

    @pytest.fixture
    def config(self):
        return PositionManagerConfig(
            check_interval_seconds=1,
            default_stop_loss_pct=0.10,
            default_take_profit_pct=0.20,
            trailing_stop_pct=0.05
        )

    @pytest.fixture
    def manager(self, config):
        return PositionManager(config=config)

    def test_add_long_position(self, manager):
        """Add long position correctly"""
        pos = manager.add_position(
            symbol="SPY",
            side="LONG",
            quantity=100,
            entry_price=480.0
        )

        assert pos.symbol == "SPY"
        assert pos.side == PositionSide.LONG
        assert pos.quantity == 100
        assert pos.entry_price == 480.0
        assert pos.stop_loss_price == pytest.approx(432.0)  # -10%
        assert pos.take_profit_price == pytest.approx(576.0)  # +20%
        assert "SPY" in manager.positions

    def test_add_short_position(self, manager):
        """Add short position correctly"""
        pos = manager.add_position(
            symbol="AAPL",
            side="SHORT",
            quantity=50,
            entry_price=200.0
        )

        assert pos.side == PositionSide.SHORT
        assert pos.stop_loss_price == pytest.approx(220.0)  # +10%
        assert pos.take_profit_price == pytest.approx(160.0)  # -20%

    def test_add_position_custom_stops(self, manager):
        """Add position with custom stop loss/take profit"""
        pos = manager.add_position(
            symbol="TSLA",
            side="LONG",
            quantity=10,
            entry_price=250.0,
            stop_loss_pct=0.05,  # 5%
            take_profit_pct=0.15  # 15%
        )

        assert pos.stop_loss_price == pytest.approx(237.5)  # -5%
        assert pos.take_profit_price == pytest.approx(287.5)  # +15%

    def test_remove_position(self, manager):
        """Remove position from manager"""
        manager.add_position("SPY", "LONG", 100, 480.0)
        assert "SPY" in manager.positions

        manager.remove_position("SPY")
        assert "SPY" not in manager.positions

    def test_update_stop_loss(self, manager):
        """Update stop loss for position"""
        manager.add_position("SPY", "LONG", 100, 480.0)
        manager.update_stop_loss("SPY", 450.0)
        assert manager.positions["SPY"].stop_loss_price == 450.0

    def test_update_take_profit(self, manager):
        """Update take profit for position"""
        manager.add_position("SPY", "LONG", 100, 480.0)
        manager.update_take_profit("SPY", 550.0)
        assert manager.positions["SPY"].take_profit_price == 550.0

    def test_get_status_empty(self, manager):
        """Status with no positions"""
        status = manager.get_status()
        assert status["active_positions"] == 0
        assert status["is_running"] is False
        assert status["daily_pnl"] == 0

    def test_get_status_with_positions(self, manager):
        """Status with positions"""
        manager.add_position("SPY", "LONG", 100, 480.0)
        manager.add_position("AAPL", "SHORT", 50, 200.0)

        status = manager.get_status()
        assert status["active_positions"] == 2
        assert len(status["positions"]) == 2

    def test_reset_daily_stats(self, manager):
        """Reset daily statistics"""
        manager.daily_pnl = -1000.0
        manager.daily_loss_limit_hit = True
        manager.closed_positions = [{"symbol": "TEST"}]

        manager.reset_daily_stats()

        assert manager.daily_pnl == 0.0
        assert manager.daily_loss_limit_hit is False
        assert len(manager.closed_positions) == 0


class TestPositionManagerConfig:
    """Tests for PositionManagerConfig"""

    def test_default_config(self):
        """Default config values"""
        config = PositionManagerConfig()
        assert config.check_interval_seconds == 30
        assert config.default_stop_loss_pct == 0.15
        assert config.default_take_profit_pct == 0.25
        assert config.daily_loss_limit_pct == 0.05

    def test_custom_config(self):
        """Custom config values"""
        config = PositionManagerConfig(
            check_interval_seconds=10,
            default_stop_loss_pct=0.08,
            default_take_profit_pct=0.15
        )
        assert config.check_interval_seconds == 10
        assert config.default_stop_loss_pct == 0.08
        assert config.default_take_profit_pct == 0.15


class TestPositionToDict:
    """Tests for position serialization"""

    def test_to_dict(self):
        """Position should serialize to dict"""
        pos = ManagedPosition(
            symbol="SPY",
            side=PositionSide.LONG,
            quantity=100,
            entry_price=480.0,
            entry_time=datetime.now(),
            stop_loss_price=432.0,
            take_profit_price=576.0,
            current_price=490.0,
            trailing_stop_activated=True
        )

        d = pos.to_dict()
        assert d["symbol"] == "SPY"
        assert d["side"] == "LONG"
        assert d["qty"] == 100
        assert d["entry"] == 480.0
        assert d["current"] == 490.0
        assert d["pnl"] == 1000.0  # (490-480)*100
        assert d["pnl_pct"] == pytest.approx(2.08, abs=0.01)
        assert d["trailing_active"] is True


class TestExitReasons:
    """Tests for exit reason handling"""

    def test_stop_loss_reason(self):
        pos = ManagedPosition(
            symbol="SPY",
            side=PositionSide.LONG,
            quantity=100,
            entry_price=100.0,
            entry_time=datetime.now(),
            stop_loss_price=90.0,
            take_profit_price=120.0,
            current_price=85.0
        )
        should_exit, reason = pos.should_exit()
        assert should_exit
        assert reason == ExitReason.STOP_LOSS
        assert reason.value == "stop_loss"

    def test_take_profit_reason(self):
        pos = ManagedPosition(
            symbol="SPY",
            side=PositionSide.LONG,
            quantity=100,
            entry_price=100.0,
            entry_time=datetime.now(),
            stop_loss_price=90.0,
            take_profit_price=120.0,
            current_price=125.0
        )
        should_exit, reason = pos.should_exit()
        assert should_exit
        assert reason == ExitReason.TAKE_PROFIT
        assert reason.value == "take_profit"


class TestDailyLossLimit:
    """Tests for daily loss limit circuit breaker"""

    def test_daily_loss_limit_not_hit(self):
        manager = PositionManager()
        manager.daily_pnl = -1000.0  # -1% of 100k default
        assert not manager._check_daily_loss_limit()

    def test_daily_loss_limit_hit(self):
        manager = PositionManager()
        manager.daily_pnl = -5000.0  # -5% of 100k default
        assert manager._check_daily_loss_limit()
        assert manager.daily_loss_limit_hit

    def test_daily_loss_limit_stays_hit(self):
        manager = PositionManager()
        manager.daily_loss_limit_hit = True
        manager.daily_pnl = 0  # Even if PnL recovers
        assert manager._check_daily_loss_limit()  # Still hit until reset


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
