#!/usr/bin/env python3
"""
Comprehensive tests for CircuitBreakerManager module.

Tests cover:
- BreakerType enum
- BreakerState enum
- BreakerTrip dataclass
- CircuitBreakerState dataclass
- CircuitBreakerManager class
- TypedDicts (PositionDict, CheckResult, etc.)
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import pytest

from src.risk.circuit_breaker import (
    BreakerState,
    BreakerTrip,
    BreakerType,
    CircuitBreakerManager,
    CircuitBreakerState,
)

# ============================================================================
# Mock Configuration
# ============================================================================


@dataclass
class MockCircuitBreakerConfig:
    """Mock circuit breaker configuration for testing."""

    enabled: bool = True
    daily_loss_pct: float = 2.0
    weekly_loss_pct: float = 5.0
    max_drawdown_pct: float = 10.0
    vix_halt_level: float = 35.0
    portfolio_heat_max_pct: float = 6.0
    daily_reset_hour_utc: int = 14
    weekly_reset_day: int = 0  # Monday
    persist_state: bool = False
    check_daily_loss: bool = False  # Disabled by default
    check_weekly_loss: bool = False  # Disabled by default
    check_max_drawdown: bool = False  # Disabled by default
    check_vix: bool = True
    check_heat: bool = True


# ============================================================================
# BreakerType Tests
# ============================================================================


class TestBreakerType:
    """Tests for BreakerType enum."""

    def test_daily_loss_value(self):
        assert BreakerType.DAILY_LOSS.value == "daily_loss"

    def test_weekly_loss_value(self):
        assert BreakerType.WEEKLY_LOSS.value == "weekly_loss"

    def test_max_drawdown_value(self):
        assert BreakerType.MAX_DRAWDOWN.value == "max_drawdown"

    def test_vix_halt_value(self):
        assert BreakerType.VIX_HALT.value == "vix_halt"

    def test_portfolio_heat_value(self):
        assert BreakerType.PORTFOLIO_HEAT.value == "portfolio_heat"

    def test_enum_count(self):
        assert len(BreakerType) == 5


# ============================================================================
# BreakerState Tests
# ============================================================================


class TestBreakerState:
    """Tests for BreakerState enum."""

    def test_ok_value(self):
        assert BreakerState.OK.value == "ok"

    def test_warning_value(self):
        assert BreakerState.WARNING.value == "warning"

    def test_tripped_value(self):
        assert BreakerState.TRIPPED.value == "tripped"

    def test_enum_count(self):
        assert len(BreakerState) == 3


# ============================================================================
# BreakerTrip Tests
# ============================================================================


class TestBreakerTrip:
    """Tests for BreakerTrip dataclass."""

    def test_create_trip(self):
        trip = BreakerTrip(
            breaker_type=BreakerType.DAILY_LOSS,
            value=2.5,
            threshold=2.0,
            timestamp=datetime.now(),
            message="Daily loss exceeded",
        )
        assert trip.breaker_type == BreakerType.DAILY_LOSS
        assert trip.value == 2.5
        assert trip.threshold == 2.0
        assert trip.message == "Daily loss exceeded"
        assert trip.resume_time is None

    def test_create_trip_with_resume_time(self):
        now = datetime.now()
        resume = now + timedelta(hours=1)
        trip = BreakerTrip(
            breaker_type=BreakerType.VIX_HALT,
            value=40.0,
            threshold=35.0,
            timestamp=now,
            message="VIX halt",
            resume_time=resume,
        )
        assert trip.resume_time == resume


# ============================================================================
# CircuitBreakerState Tests
# ============================================================================


class TestCircuitBreakerState:
    """Tests for CircuitBreakerState dataclass."""

    def test_default_state(self):
        state = CircuitBreakerState()
        assert state.day_start_equity == 0.0
        assert state.week_start_equity == 0.0
        assert state.peak_equity == 0.0
        assert state.day_start_timestamp is None
        assert state.week_start_timestamp is None
        assert state.halted_until is None
        assert state.halt_reason == ""
        assert state.halt_breaker is None
        assert state.trip_history == []

    def test_state_with_values(self):
        now = datetime.now()
        state = CircuitBreakerState(
            day_start_equity=10000.0,
            week_start_equity=10000.0,
            peak_equity=10500.0,
            day_start_timestamp=now,
            week_start_timestamp=now,
        )
        assert state.day_start_equity == 10000.0
        assert state.peak_equity == 10500.0


# ============================================================================
# CircuitBreakerManager Tests
# ============================================================================


class TestCircuitBreakerManager:
    """Tests for CircuitBreakerManager class."""

    @pytest.fixture
    def config(self):
        """Create a mock configuration."""
        return MockCircuitBreakerConfig()

    @pytest.fixture
    def manager(self, config):
        """Create a CircuitBreakerManager instance."""
        return CircuitBreakerManager(config=config, initial_capital=10000.0)

    # Initialization tests

    def test_init_basic(self, config):
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        assert manager.config == config
        assert manager.state.day_start_equity == 10000.0
        assert manager.state.week_start_equity == 10000.0
        assert manager.state.peak_equity == 10000.0

    def test_init_with_state_file(self, config):
        with TemporaryDirectory() as tmpdir:
            state_file = Path(tmpdir) / "circuit_breaker_state.json"
            config.persist_state = True

            manager = CircuitBreakerManager(
                config=config, initial_capital=10000.0, state_file=state_file
            )

            assert manager.state_file == state_file

    def test_init_with_callback(self, config):
        callback = Mock()
        manager = CircuitBreakerManager(
            config=config, initial_capital=10000.0, on_trip=callback
        )

        assert manager.on_trip == callback

    def test_init_disabled(self, config):
        config.enabled = False
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        can_trade, reason = manager.check_all(
            equity=5000.0,
            vix=50.0,
            positions={},  # Would normally trip
        )
        assert can_trade is True
        assert "disabled" in reason.lower()

    # check_all tests - VIX

    def test_check_all_normal_conditions(self, manager):
        can_trade, reason = manager.check_all(equity=10000.0, vix=20.0, positions={})

        assert can_trade is True
        assert reason == "OK"

    def test_check_all_vix_halt(self, manager):
        can_trade, reason = manager.check_all(equity=10000.0, vix=40.0, positions={})

        assert can_trade is False
        assert "VIX halt" in reason
        assert "40.0" in reason

    def test_check_all_vix_at_threshold(self, manager):
        can_trade, reason = manager.check_all(equity=10000.0, vix=35.0, positions={})

        assert can_trade is False
        assert "VIX halt" in reason

    def test_check_all_vix_below_threshold(self, manager):
        can_trade, reason = manager.check_all(equity=10000.0, vix=34.9, positions={})

        assert can_trade is True

    # check_all tests - Portfolio Heat

    def test_check_all_portfolio_heat_ok(self, manager):
        positions = {
            "AAPL": {"entry_price": 150.0, "stop_loss": 147.0, "shares": 50},
        }
        can_trade, reason = manager.check_all(
            equity=10000.0, vix=20.0, positions=positions
        )

        # Heat = (150-147)*50 / 10000 * 100 = 1.5%
        assert can_trade is True

    def test_check_all_portfolio_heat_exceeded(self, manager):
        positions = {
            "AAPL": {"entry_price": 150.0, "stop_loss": 140.0, "shares": 100},
            "MSFT": {"entry_price": 350.0, "stop_loss": 330.0, "shares": 50},
        }
        can_trade, reason = manager.check_all(
            equity=10000.0, vix=20.0, positions=positions
        )

        # Heat = ((150-140)*100 + (350-330)*50) / 10000 * 100 = 20%
        assert can_trade is False
        assert "heat" in reason.lower()

    # check_all tests - Daily Loss (when enabled)

    def test_check_all_daily_loss_ok(self, config):
        config.check_daily_loss = True
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        can_trade, reason = manager.check_all(equity=9900.0, vix=20.0, positions={})

        # 1% loss, below 2% threshold
        assert can_trade is True

    def test_check_all_daily_loss_exceeded(self, config):
        config.check_daily_loss = True
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        can_trade, reason = manager.check_all(equity=9750.0, vix=20.0, positions={})

        # 2.5% loss, exceeds 2% threshold
        assert can_trade is False
        assert "daily_loss" in reason.lower()

    # check_all tests - Weekly Loss (when enabled)

    def test_check_all_weekly_loss_ok(self, config):
        config.check_weekly_loss = True
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        can_trade, reason = manager.check_all(equity=9600.0, vix=20.0, positions={})

        # 4% loss, below 5% threshold
        assert can_trade is True

    def test_check_all_weekly_loss_exceeded(self, config):
        config.check_weekly_loss = True
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        can_trade, reason = manager.check_all(equity=9400.0, vix=20.0, positions={})

        # 6% loss, exceeds 5% threshold
        assert can_trade is False
        assert "weekly_loss" in reason.lower()

    # check_all tests - Max Drawdown (when enabled)

    def test_check_all_drawdown_ok(self, config):
        config.check_max_drawdown = True
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        # Update peak equity
        manager.check_all(equity=10500.0, vix=20.0, positions={})

        can_trade, reason = manager.check_all(equity=9600.0, vix=20.0, positions={})

        # ~8.5% drawdown from peak, below 10% threshold
        assert can_trade is True

    def test_check_all_drawdown_exceeded(self, config):
        config.check_max_drawdown = True
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        # Update peak equity
        manager.check_all(equity=10500.0, vix=20.0, positions={})

        can_trade, reason = manager.check_all(equity=9000.0, vix=20.0, positions={})

        # ~14% drawdown from peak, exceeds 10% threshold
        assert can_trade is False
        assert "max_drawdown" in reason.lower()
        assert "manual reset" in reason.lower()

    # check_all tests - Timed Halt

    def test_check_all_timed_halt_active(self, manager):
        # Set a halt until future time
        manager.state.halted_until = datetime.now() + timedelta(hours=1)
        manager.state.halt_reason = "Test halt"

        can_trade, reason = manager.check_all(equity=10000.0, vix=20.0, positions={})

        assert can_trade is False
        assert "Halted" in reason
        assert "resumes in" in reason.lower()

    def test_check_all_timed_halt_expired(self, manager):
        # Set a halt that has expired
        manager.state.halted_until = datetime.now() - timedelta(hours=1)
        manager.state.halt_reason = "Test halt"

        can_trade, reason = manager.check_all(equity=10000.0, vix=20.0, positions={})

        assert can_trade is True
        assert manager.state.halted_until is None

    # check_all tests - Peak Equity Updates

    def test_check_all_updates_peak_equity(self, manager):
        initial_peak = manager.state.peak_equity

        manager.check_all(equity=11000.0, vix=20.0, positions={})

        assert manager.state.peak_equity == 11000.0
        assert manager.state.peak_equity > initial_peak

    def test_check_all_does_not_decrease_peak(self, manager):
        manager.state.peak_equity = 12000.0

        manager.check_all(equity=10000.0, vix=20.0, positions={})

        assert manager.state.peak_equity == 12000.0

    # _calculate_portfolio_heat tests

    def test_calculate_portfolio_heat_empty(self, manager):
        heat = manager._calculate_portfolio_heat(equity=10000.0, positions={})
        assert heat == 0.0

    def test_calculate_portfolio_heat_single_position(self, manager):
        positions = {
            "AAPL": {"entry_price": 100.0, "stop_loss": 95.0, "shares": 100},
        }
        heat = manager._calculate_portfolio_heat(equity=10000.0, positions=positions)

        # Risk = |100-95| * 100 = $500 = 5% of equity
        assert heat == 5.0

    def test_calculate_portfolio_heat_multiple_positions(self, manager):
        positions = {
            "AAPL": {"entry_price": 100.0, "stop_loss": 95.0, "shares": 50},  # $250
            "MSFT": {"entry_price": 350.0, "stop_loss": 340.0, "shares": 20},  # $200
        }
        heat = manager._calculate_portfolio_heat(equity=10000.0, positions=positions)

        # Total risk = $250 + $200 = $450 = 4.5%
        assert heat == 4.5

    def test_calculate_portfolio_heat_zero_equity(self, manager):
        positions = {
            "AAPL": {"entry_price": 100.0, "stop_loss": 95.0, "shares": 50},
        }
        heat = manager._calculate_portfolio_heat(equity=0.0, positions=positions)

        assert heat == 0.0

    def test_calculate_portfolio_heat_invalid_position(self, manager):
        positions = {
            "AAPL": {"entry_price": 0.0, "stop_loss": 0.0, "shares": 0},
        }
        heat = manager._calculate_portfolio_heat(equity=10000.0, positions=positions)

        assert heat == 0.0

    def test_calculate_portfolio_heat_short_position(self, manager):
        """Test heat calculation for short positions (stop > entry)."""
        positions = {
            "AAPL": {
                "entry_price": 100.0,
                "stop_loss": 105.0,
                "shares": 100,
            },  # Short
        }
        heat = manager._calculate_portfolio_heat(equity=10000.0, positions=positions)

        # Risk = |100-105| * 100 = $500 = 5%
        assert heat == 5.0

    # _trip_breaker tests

    def test_trip_breaker_sets_halt(self, config):
        config.check_daily_loss = True
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        resume_time = datetime.now() + timedelta(hours=24)
        can_trade, reason = manager._trip_breaker(
            breaker_type=BreakerType.DAILY_LOSS,
            value=3.0,
            threshold=2.0,
            resume_time=resume_time,
        )

        assert can_trade is False
        assert manager.state.halted_until == resume_time
        assert manager.state.halt_breaker == "daily_loss"
        assert len(manager.state.trip_history) == 1

    def test_trip_breaker_no_resume_time(self, config):
        config.check_max_drawdown = True
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        can_trade, reason = manager._trip_breaker(
            breaker_type=BreakerType.MAX_DRAWDOWN,
            value=12.0,
            threshold=10.0,
            resume_time=None,
        )

        assert can_trade is False
        assert "manual reset" in reason.lower()
        assert manager.state.halted_until is None

    def test_trip_breaker_calls_callback(self, config):
        callback = Mock()
        manager = CircuitBreakerManager(
            config=config, initial_capital=10000.0, on_trip=callback
        )

        manager._trip_breaker(
            breaker_type=BreakerType.VIX_HALT,
            value=40.0,
            threshold=35.0,
            resume_time=None,
        )

        callback.assert_called_once()
        trip_arg = callback.call_args[0][0]
        assert isinstance(trip_arg, BreakerTrip)
        assert trip_arg.breaker_type == BreakerType.VIX_HALT

    def test_trip_breaker_limits_history_size(self, config):
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        # Add 150 trips (more than the 100 limit)
        for i in range(150):
            manager._trip_breaker(
                breaker_type=BreakerType.VIX_HALT,
                value=40.0,
                threshold=35.0,
                resume_time=None,
            )

        # Should be limited to 100
        assert len(manager.state.trip_history) == 100

    # update methods tests

    def test_update_day_start(self, manager):
        manager.update_day_start(equity=11000.0)

        assert manager.state.day_start_equity == 11000.0
        assert manager.state.day_start_timestamp is not None

    def test_update_week_start(self, manager):
        manager.update_week_start(equity=11500.0)

        assert manager.state.week_start_equity == 11500.0
        assert manager.state.week_start_timestamp is not None

    # manual_reset tests

    def test_manual_reset(self, manager):
        # Set up a halted state
        manager.state.halted_until = datetime.now() + timedelta(hours=1)
        manager.state.halt_reason = "Test halt"
        manager.state.peak_equity = 15000.0

        manager.manual_reset(equity=10000.0)

        assert manager.state.day_start_equity == 10000.0
        assert manager.state.week_start_equity == 10000.0
        assert manager.state.peak_equity == 10000.0
        assert manager.state.halted_until is None
        assert manager.state.halt_reason == ""

    # get_status tests

    def test_get_status_normal(self, manager):
        status = manager.get_status(equity=10000.0, vix=20.0, positions={})

        assert status["enabled"] is True
        assert status["halted"] is False
        assert status["halt_reason"] == ""
        assert status["halted_until"] is None
        assert status["checks"]["vix"]["ok"] is True
        assert status["checks"]["heat"]["ok"] is True
        assert status["equity_tracking"]["current"] == 10000.0
        assert status["trip_count"] == 0

    def test_get_status_halted(self, manager):
        halt_time = datetime.now() + timedelta(hours=1)
        manager.state.halted_until = halt_time
        manager.state.halt_reason = "Test halt"

        status = manager.get_status(equity=10000.0, vix=20.0, positions={})

        assert status["halted"] is True
        assert status["halt_reason"] == "Test halt"
        assert status["halted_until"] == halt_time.isoformat()

    def test_get_status_with_positions(self, manager):
        positions = {
            "AAPL": {"entry_price": 100.0, "stop_loss": 95.0, "shares": 100},
        }
        status = manager.get_status(equity=10000.0, vix=20.0, positions=positions)

        assert status["checks"]["heat"]["current"] == 5.0
        assert status["checks"]["heat"]["ok"] is True

    def test_get_status_equity_tracking(self, manager):
        manager.state.day_start_equity = 9800.0
        manager.state.week_start_equity = 9500.0
        manager.state.peak_equity = 10200.0

        status = manager.get_status(equity=10000.0, vix=20.0, positions={})

        assert status["equity_tracking"]["day_start"] == 9800.0
        assert status["equity_tracking"]["week_start"] == 9500.0
        assert status["equity_tracking"]["peak"] == 10200.0
        assert status["equity_tracking"]["current"] == 10000.0

    def test_get_status_loss_calculations(self, manager):
        manager.state.day_start_equity = 10000.0
        manager.state.week_start_equity = 10000.0
        manager.state.peak_equity = 10000.0

        status = manager.get_status(equity=9500.0, vix=20.0, positions={})

        # 5% loss across all metrics
        assert status["checks"]["daily_loss"]["current"] == 5.0
        assert status["checks"]["weekly_loss"]["current"] == 5.0
        assert status["checks"]["drawdown"]["current"] == 5.0

    # State persistence tests

    def test_save_and_load_state(self, config):
        with TemporaryDirectory() as tmpdir:
            state_file = Path(tmpdir) / "test_state.json"
            config.persist_state = True

            # Create manager and set state
            manager1 = CircuitBreakerManager(
                config=config, initial_capital=10000.0, state_file=state_file
            )
            manager1.state.day_start_equity = 9800.0
            manager1.state.peak_equity = 10500.0
            manager1.state.trip_history.append(
                {
                    "type": "vix_halt",
                    "value": 40.0,
                    "threshold": 35.0,
                    "timestamp": datetime.now().isoformat(),
                    "resume_time": None,
                }
            )
            manager1._save_state()

            # Create new manager and load state
            manager2 = CircuitBreakerManager(
                config=config, initial_capital=10000.0, state_file=state_file
            )

            assert manager2.state.day_start_equity == 9800.0
            assert manager2.state.peak_equity == 10500.0
            assert len(manager2.state.trip_history) == 1

    def test_load_state_file_not_exists(self, config):
        with TemporaryDirectory() as tmpdir:
            state_file = Path(tmpdir) / "nonexistent.json"
            config.persist_state = True

            # Should not crash when file doesn't exist
            manager = CircuitBreakerManager(
                config=config, initial_capital=10000.0, state_file=state_file
            )

            assert manager.state.day_start_equity == 10000.0


# ============================================================================
# Edge Case Tests
# ============================================================================


class TestCircuitBreakerEdgeCases:
    """Edge case tests for CircuitBreakerManager."""

    def test_zero_initial_capital(self):
        config = MockCircuitBreakerConfig()
        manager = CircuitBreakerManager(config=config, initial_capital=0.0)

        # Should handle gracefully
        can_trade, reason = manager.check_all(equity=0.0, vix=20.0, positions={})
        assert can_trade is True

    def test_negative_equity(self):
        config = MockCircuitBreakerConfig()
        config.check_daily_loss = True
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        # Negative equity (margin call scenario)
        can_trade, reason = manager.check_all(equity=-1000.0, vix=20.0, positions={})

        # Should trip daily loss
        assert can_trade is False

    def test_very_high_vix(self):
        config = MockCircuitBreakerConfig()
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        can_trade, reason = manager.check_all(equity=10000.0, vix=100.0, positions={})

        assert can_trade is False
        assert "100.0" in reason

    def test_zero_vix(self):
        config = MockCircuitBreakerConfig()
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        can_trade, reason = manager.check_all(equity=10000.0, vix=0.0, positions={})

        assert can_trade is True

    def test_missing_position_fields(self):
        config = MockCircuitBreakerConfig()
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        # Position missing some fields
        positions = {
            "AAPL": {"entry_price": 100.0},  # Missing stop_loss and shares
        }

        heat = manager._calculate_portfolio_heat(equity=10000.0, positions=positions)
        assert heat == 0.0

    def test_custom_time_override(self):
        config = MockCircuitBreakerConfig()
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        # Set halt until future time
        future = datetime.now() + timedelta(hours=1)
        manager.state.halted_until = future
        manager.state.halt_reason = "Test"

        # Check with time override past the halt
        past_halt = future + timedelta(hours=1)
        can_trade, reason = manager.check_all(
            equity=10000.0, vix=20.0, positions={}, current_time=past_halt
        )

        assert can_trade is True

    def test_callback_exception_handling(self):
        config = MockCircuitBreakerConfig()

        def bad_callback(trip):
            raise Exception("Callback error")

        manager = CircuitBreakerManager(
            config=config, initial_capital=10000.0, on_trip=bad_callback
        )

        # Should not crash even if callback raises
        manager._trip_breaker(
            breaker_type=BreakerType.VIX_HALT,
            value=40.0,
            threshold=35.0,
            resume_time=None,
        )

    def test_all_checks_disabled(self):
        config = MockCircuitBreakerConfig()
        config.check_vix = False
        config.check_heat = False

        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        can_trade, reason = manager.check_all(
            equity=1000.0,  # Huge loss
            vix=100.0,  # Huge VIX
            positions={
                "AAPL": {
                    "entry_price": 100.0,
                    "stop_loss": 50.0,
                    "shares": 1000,
                }  # Huge heat
            },
        )

        # Should pass because all checks are disabled
        assert can_trade is True


# ============================================================================
# Integration Tests
# ============================================================================


class TestCircuitBreakerIntegration:
    """Integration tests for CircuitBreakerManager."""

    def test_full_trading_day_scenario(self):
        """Test a complete trading day with various circuit breaker scenarios."""
        config = MockCircuitBreakerConfig()
        config.check_daily_loss = True
        # Disable VIX and heat checks to isolate daily loss testing
        config.check_vix = False
        config.check_heat = False
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        # Morning: Start trading
        manager.update_day_start(equity=10000.0)

        # Trade 1: Small loss (1%)
        can_trade, _ = manager.check_all(equity=9900.0, vix=18.0, positions={})
        assert can_trade is True

        # Trade 2: Small loss (1.5% total - still under 2% threshold)
        can_trade, _ = manager.check_all(equity=9850.0, vix=19.0, positions={})
        assert can_trade is True

        # Trade 3: Hit exactly 2% loss, trips daily limit (>= threshold)
        can_trade, reason = manager.check_all(equity=9800.0, vix=20.0, positions={})
        assert can_trade is False
        assert "daily_loss" in reason.lower()

        # Verify halt is set
        assert manager.state.halted_until is not None

    def test_vix_spike_recovery_scenario(self):
        """Test VIX spike and recovery."""
        config = MockCircuitBreakerConfig()
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        # Normal conditions
        can_trade, _ = manager.check_all(equity=10000.0, vix=20.0, positions={})
        assert can_trade is True

        # VIX spikes
        can_trade, _ = manager.check_all(equity=10000.0, vix=40.0, positions={})
        assert can_trade is False

        # VIX recovers
        can_trade, _ = manager.check_all(equity=10000.0, vix=25.0, positions={})
        assert can_trade is True

    def test_portfolio_heat_management(self):
        """Test portfolio heat accumulation and management."""
        config = MockCircuitBreakerConfig()
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        # Start with one position - calculate heat: (100-97)*100 / 10000 * 100 = 3%
        positions = {
            "AAPL": {"entry_price": 100.0, "stop_loss": 97.0, "shares": 100},  # 3% heat
        }
        can_trade, _ = manager.check_all(equity=10000.0, vix=20.0, positions=positions)
        assert can_trade is True

        # Add more positions - heat: (350-340)*30 / 10000 * 100 = 3%
        # Total: 3% + 3% = 6%, which is AT the limit (>= triggers halt)
        positions["MSFT"] = {
            "entry_price": 350.0,
            "stop_loss": 340.0,
            "shares": 20,  # 2% heat to stay under
        }
        can_trade, _ = manager.check_all(equity=10000.0, vix=20.0, positions=positions)
        assert can_trade is True  # 3% + 2% = 5% < 6%

        # Add another position that tips over the limit
        positions["GOOGL"] = {
            "entry_price": 140.0,
            "stop_loss": 130.0,
            "shares": 20,
        }  # +2% heat
        # Total heat now = 3% + 2% + 2% = 7% > 6%
        can_trade, _ = manager.check_all(equity=10000.0, vix=20.0, positions=positions)
        assert can_trade is False

        # Close a position, heat decreases
        del positions["GOOGL"]
        can_trade, _ = manager.check_all(equity=10000.0, vix=20.0, positions=positions)
        assert can_trade is True

    def test_recovery_from_max_drawdown(self):
        """Test manual reset after max drawdown halt."""
        config = MockCircuitBreakerConfig()
        config.check_max_drawdown = True
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        # Hit max drawdown
        manager.check_all(equity=11000.0, vix=20.0, positions={})  # New peak
        manager.check_all(equity=9000.0, vix=20.0, positions={})  # 18% drawdown

        can_trade, reason = manager.check_all(equity=9000.0, vix=20.0, positions={})
        assert can_trade is False
        assert "manual reset" in reason.lower()

        # Manual reset
        manager.manual_reset(equity=9000.0)

        can_trade, _ = manager.check_all(equity=9000.0, vix=20.0, positions={})
        assert can_trade is True
        assert manager.state.peak_equity == 9000.0
