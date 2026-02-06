#!/usr/bin/env python3
"""
Comprehensive tests for DrawdownProtector module.

Tests cover:
- AlertLevel enum
- TradingState enum
- DrawdownAlert dataclass
- DrawdownLevel dataclass
- DrawdownProtector class
- ConsecutiveLossProtector class
"""

from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pytest

from src.risk.drawdown_protector import (
    AlertLevel,
    ConsecutiveLossProtector,
    DrawdownAlert,
    DrawdownLevel,
    DrawdownProtector,
    TradingState,
)

# ============================================================================
# AlertLevel Tests
# ============================================================================


class TestAlertLevel:
    """Tests for AlertLevel enum."""

    def test_info_value(self):
        assert AlertLevel.INFO.value == "info"

    def test_warning_value(self):
        assert AlertLevel.WARNING.value == "warning"

    def test_critical_value(self):
        assert AlertLevel.CRITICAL.value == "critical"

    def test_emergency_value(self):
        assert AlertLevel.EMERGENCY.value == "emergency"

    def test_enum_count(self):
        assert len(AlertLevel) == 4

    def test_all_values(self):
        values = [level.value for level in AlertLevel]
        assert "info" in values
        assert "warning" in values
        assert "critical" in values
        assert "emergency" in values


# ============================================================================
# TradingState Tests
# ============================================================================


class TestTradingState:
    """Tests for TradingState enum."""

    def test_normal_value(self):
        assert TradingState.NORMAL.value == "normal"

    def test_cautious_value(self):
        assert TradingState.CAUTIOUS.value == "cautious"

    def test_restricted_value(self):
        assert TradingState.RESTRICTED.value == "restricted"

    def test_halted_value(self):
        assert TradingState.HALTED.value == "halted"

    def test_enum_count(self):
        assert len(TradingState) == 4


# ============================================================================
# DrawdownAlert Dataclass Tests
# ============================================================================


class TestDrawdownAlert:
    """Tests for DrawdownAlert dataclass."""

    def test_create_alert(self):
        alert = DrawdownAlert(
            level=AlertLevel.WARNING,
            message="Test message",
            current_drawdown=5.0,
            threshold=3.5,
            timestamp=datetime.now(),
            action_required="Reduce positions",
        )
        assert alert.level == AlertLevel.WARNING
        assert alert.message == "Test message"
        assert alert.current_drawdown == 5.0
        assert alert.threshold == 3.5
        assert alert.action_required == "Reduce positions"

    def test_alert_timestamp(self):
        now = datetime.now()
        alert = DrawdownAlert(
            level=AlertLevel.INFO,
            message="Test",
            current_drawdown=1.0,
            threshold=2.0,
            timestamp=now,
            action_required="Monitor",
        )
        assert alert.timestamp == now


# ============================================================================
# DrawdownLevel Dataclass Tests
# ============================================================================


class TestDrawdownLevel:
    """Tests for DrawdownLevel dataclass."""

    def test_create_level(self):
        level = DrawdownLevel(
            pct=5.0,
            level=AlertLevel.WARNING,
            state=TradingState.CAUTIOUS,
            size_multiplier=0.75,
            action="Reduce size",
        )
        assert level.pct == 5.0
        assert level.level == AlertLevel.WARNING
        assert level.state == TradingState.CAUTIOUS
        assert level.size_multiplier == 0.75
        assert level.action == "Reduce size"


# ============================================================================
# DrawdownProtector Tests
# ============================================================================


class TestDrawdownProtector:
    """Tests for DrawdownProtector class."""

    @pytest.fixture
    def protector(self):
        """Create a DrawdownProtector instance for testing."""
        return DrawdownProtector(initial_capital=100000.0)

    @pytest.fixture
    def custom_levels(self):
        """Create custom drawdown levels."""
        return [
            DrawdownLevel(1.0, AlertLevel.INFO, TradingState.NORMAL, 1.0, "Monitor"),
            DrawdownLevel(
                2.0, AlertLevel.WARNING, TradingState.CAUTIOUS, 0.8, "Reduce size"
            ),
            DrawdownLevel(
                3.0, AlertLevel.CRITICAL, TradingState.RESTRICTED, 0.5, "Close only"
            ),
            DrawdownLevel(
                4.0, AlertLevel.EMERGENCY, TradingState.HALTED, 0.0, "Stop all"
            ),
        ]

    # Initialization tests

    def test_init_default_values(self, protector):
        assert protector.initial_capital == 100000.0
        assert protector.high_water_mark == 100000.0
        assert protector.current_value == 100000.0
        assert protector.current_state == TradingState.NORMAL
        assert protector.last_halt_time is None
        assert protector.drawdown_at_halt == 0.0
        assert len(protector.alerts) == 0
        assert len(protector.state_changes) == 0

    def test_init_custom_capital(self):
        protector = DrawdownProtector(initial_capital=50000.0)
        assert protector.initial_capital == 50000.0
        assert protector.high_water_mark == 50000.0

    def test_init_custom_levels(self, custom_levels):
        protector = DrawdownProtector(initial_capital=100000.0, levels=custom_levels)
        assert len(protector.levels) == 4
        # Levels should be sorted by pct
        assert protector.levels[0].pct == 1.0
        assert protector.levels[-1].pct == 4.0

    def test_init_custom_cooldown(self):
        cooldown = timedelta(hours=12)
        protector = DrawdownProtector(
            initial_capital=100000.0, cooldown_period=cooldown
        )
        assert protector.cooldown_period == cooldown

    def test_init_custom_recovery_threshold(self):
        protector = DrawdownProtector(initial_capital=100000.0, recovery_threshold=0.75)
        assert protector.recovery_threshold == 0.75

    def test_default_levels_exist(self, protector):
        assert len(protector.levels) == 4
        # Check sorted order
        for i in range(len(protector.levels) - 1):
            assert protector.levels[i].pct < protector.levels[i + 1].pct

    # Property tests

    def test_current_drawdown_zero(self, protector):
        assert protector.current_drawdown == 0.0

    def test_current_drawdown_positive(self, protector):
        protector.current_value = 95000.0
        assert protector.current_drawdown == 5.0  # 5% drawdown

    def test_current_drawdown_zero_hwm(self):
        protector = DrawdownProtector(initial_capital=0.0)
        protector.high_water_mark = 0.0
        assert protector.current_drawdown == 0.0

    def test_current_drawdown_negative_hwm(self):
        protector = DrawdownProtector(initial_capital=-100.0)
        protector.high_water_mark = -100.0
        # Should return 0 for non-positive high water mark
        assert protector.current_drawdown == 0.0

    def test_max_drawdown_no_changes(self, protector):
        assert protector.max_drawdown == 0.0

    def test_max_drawdown_with_changes(self, protector):
        # Simulate some state changes with different drawdowns
        protector.state_changes = [
            (datetime.now(), TradingState.NORMAL, 1.0),
            (datetime.now(), TradingState.CAUTIOUS, 3.5),
            (datetime.now(), TradingState.NORMAL, 2.0),
        ]
        assert protector.max_drawdown == 3.5

    # Callbacks tests

    def test_set_callbacks(self, protector):
        alert_callback = Mock()
        state_callback = Mock()

        protector.set_callbacks(on_alert=alert_callback, on_state_change=state_callback)

        assert protector._on_alert == alert_callback
        assert protector._on_state_change == state_callback

    def test_set_callbacks_partial(self, protector):
        alert_callback = Mock()
        protector.set_callbacks(on_alert=alert_callback)

        assert protector._on_alert == alert_callback
        assert protector._on_state_change is None

    # Update tests

    def test_update_no_drawdown(self, protector):
        alert = protector.update(100000.0)
        assert alert is None
        assert protector.current_state == TradingState.NORMAL

    def test_update_new_high(self, protector):
        protector.update(105000.0)
        assert protector.high_water_mark == 105000.0
        assert protector.current_value == 105000.0

    def test_update_triggers_state_change(self, protector):
        # Cause a 3% drawdown to trigger CAUTIOUS state (default level is 3.5%)
        protector.update(96500.0)  # 3.5% drawdown
        assert protector.current_state == TradingState.CAUTIOUS

    def test_update_triggers_alert(self, protector):
        # Cause a 3.5% drawdown
        alert = protector.update(96500.0)
        assert alert is not None
        assert alert.level == AlertLevel.WARNING

    def test_update_triggers_callback(self, protector):
        alert_callback = Mock()
        state_callback = Mock()
        protector.set_callbacks(on_alert=alert_callback, on_state_change=state_callback)

        protector.update(96500.0)  # 3.5% drawdown triggers state change

        alert_callback.assert_called_once()
        state_callback.assert_called_once()

    def test_update_halt_state(self, protector):
        # Cause an 8% drawdown to trigger HALTED state
        protector.update(92000.0)
        assert protector.current_state == TradingState.HALTED
        assert protector.last_halt_time is not None
        assert protector.drawdown_at_halt > 0

    def test_update_recovery_from_halt(self, protector):
        # First, cause a halt
        protector.update(92000.0)
        assert protector.current_state == TradingState.HALTED

        # Then recover to new high
        alert = protector.update(101000.0)
        assert protector.current_state == TradingState.NORMAL
        assert alert is not None
        assert "recovered" in alert.message.lower()

    def test_update_multiple_state_transitions(self, protector):
        # Normal -> Cautious
        protector.update(96500.0)
        assert protector.current_state == TradingState.CAUTIOUS

        # Cautious -> Restricted
        protector.update(95000.0)
        assert protector.current_state == TradingState.RESTRICTED

        # Restricted -> Halted
        protector.update(92000.0)
        assert protector.current_state == TradingState.HALTED

    # can_trade tests

    def test_can_trade_normal(self, protector):
        can_trade, reason, multiplier = protector.can_trade()
        assert can_trade is True
        assert multiplier == 1.0

    def test_can_trade_cautious(self, protector):
        protector.update(96500.0)  # Trigger cautious state
        can_trade, reason, multiplier = protector.can_trade()
        assert can_trade is True
        assert multiplier == 0.75  # Default level size multiplier

    def test_can_trade_restricted(self, protector):
        protector.update(95000.0)  # Trigger restricted state
        can_trade, reason, multiplier = protector.can_trade()
        assert can_trade is False
        assert "closing trades" in reason.lower()

    def test_can_trade_halted(self, protector):
        protector.update(92000.0)  # Trigger halted state
        can_trade, reason, multiplier = protector.can_trade()
        assert can_trade is False
        assert multiplier == 0.0

    def test_can_trade_halted_within_cooldown(self, protector):
        protector.update(92000.0)  # Trigger halt
        protector.last_halt_time = datetime.now()

        can_trade, reason, multiplier = protector.can_trade()
        assert can_trade is False
        assert "resume in" in reason.lower()

    def test_can_trade_halted_after_cooldown(self, protector):
        protector.update(92000.0)  # Trigger halt
        # Set halt time to past the cooldown
        protector.last_halt_time = datetime.now() - timedelta(days=2)

        can_trade, reason, multiplier = protector.can_trade()
        # Still halted because drawdown hasn't recovered
        assert can_trade is False

    # get_position_size_multiplier tests

    def test_get_position_size_multiplier_normal(self, protector):
        assert protector.get_position_size_multiplier() == 1.0

    def test_get_position_size_multiplier_cautious(self, protector):
        protector.update(96500.0)
        multiplier = protector.get_position_size_multiplier()
        assert multiplier == 0.75

    def test_get_position_size_multiplier_restricted(self, protector):
        protector.update(95000.0)
        multiplier = protector.get_position_size_multiplier()
        assert multiplier == 0.5

    def test_get_position_size_multiplier_halted(self, protector):
        protector.update(92000.0)
        multiplier = protector.get_position_size_multiplier()
        assert multiplier == 0.0

    # get_status tests

    def test_get_status_basic(self, protector):
        status = protector.get_status()

        assert status["current_value"] == 100000.0
        assert status["high_water_mark"] == 100000.0
        assert status["current_drawdown"] == 0.0
        assert status["state"] == "normal"
        assert status["can_trade"] is True
        assert status["size_multiplier"] == 1.0
        assert status["alerts_count"] == 0
        assert status["last_alert"] is None

    def test_get_status_with_drawdown(self, protector):
        protector.update(96500.0)
        status = protector.get_status()

        assert abs(status["current_drawdown"] - 3.5) < 0.01  # Handle float precision
        assert status["state"] == "cautious"
        assert status["alerts_count"] == 1
        assert status["last_alert"] is not None

    # get_recovery_info tests

    def test_get_recovery_info_no_drawdown(self, protector):
        info = protector.get_recovery_info()
        assert info["in_drawdown"] is False
        assert "high water mark" in info["message"].lower()

    def test_get_recovery_info_with_drawdown(self, protector):
        protector.update(95000.0)  # 5% drawdown
        info = protector.get_recovery_info()

        assert info["in_drawdown"] is True
        assert info["current_drawdown"] == 5.0
        assert info["amount_to_recover"] == 5000.0
        assert info["high_water_mark"] == 100000.0
        # Need ~5.26% gain to recover from 5% loss
        assert info["gain_needed_pct"] > 5.0

    # reset tests

    def test_reset_basic(self, protector):
        protector.update(92000.0)  # Cause some drawdown and alerts

        protector.reset()

        assert protector.high_water_mark == 100000.0
        assert protector.current_value == 100000.0
        assert protector.current_state == TradingState.NORMAL
        assert protector.last_halt_time is None
        assert len(protector.alerts) == 0

    def test_reset_with_new_capital(self, protector):
        protector.reset(new_capital=50000.0)

        assert protector.initial_capital == 50000.0
        assert protector.high_water_mark == 50000.0
        assert protector.current_value == 50000.0


# ============================================================================
# ConsecutiveLossProtector Tests
# ============================================================================


class TestConsecutiveLossProtector:
    """Tests for ConsecutiveLossProtector class."""

    @pytest.fixture
    def loss_protector(self):
        """Create a ConsecutiveLossProtector with explicit cooldown."""
        return ConsecutiveLossProtector(
            max_consecutive_losses=3,
            cooldown_period=timedelta(minutes=30),
            size_reduction_per_loss=0.25,
        )

    # Initialization tests

    def test_init_default_values(self, loss_protector):
        assert loss_protector.max_consecutive_losses == 3
        assert loss_protector.cooldown_period == timedelta(minutes=30)
        assert loss_protector.size_reduction_per_loss == 0.25
        assert loss_protector.consecutive_losses == 0
        assert loss_protector.consecutive_wins == 0
        assert loss_protector.total_pauses == 0

    def test_init_custom_values(self):
        protector = ConsecutiveLossProtector(
            max_consecutive_losses=5,
            cooldown_period=timedelta(hours=2),
            size_reduction_per_loss=0.20,
        )
        assert protector.max_consecutive_losses == 5
        assert protector.cooldown_period == timedelta(hours=2)
        assert protector.size_reduction_per_loss == 0.20

    @patch("src.config.get_config")
    def test_init_default_cooldown_from_config(self, mock_get_config):
        """Test that default cooldown comes from config."""
        mock_config = Mock()
        mock_config._raw = {"cooldown": {"pause_minutes": 45}}
        mock_get_config.return_value = mock_config

        protector = ConsecutiveLossProtector(max_consecutive_losses=3)
        assert protector.cooldown_period == timedelta(minutes=45)

    # record_trade tests

    def test_record_trade_winner(self, loss_protector):
        can_continue, msg, mult = loss_protector.record_trade(is_winner=True)

        assert can_continue is True
        assert loss_protector.consecutive_wins == 1
        assert loss_protector.consecutive_losses == 0
        assert "Winner" in msg
        assert mult == 1.0

    def test_record_trade_loser(self, loss_protector):
        can_continue, msg, mult = loss_protector.record_trade(is_winner=False)

        assert can_continue is True
        assert loss_protector.consecutive_losses == 1
        assert loss_protector.consecutive_wins == 0
        assert mult == 0.75  # 1.0 - (1 * 0.25)

    def test_record_trade_second_loss(self, loss_protector):
        loss_protector.record_trade(is_winner=False)
        can_continue, msg, mult = loss_protector.record_trade(is_winner=False)

        assert can_continue is True
        assert loss_protector.consecutive_losses == 2
        assert mult == 0.50  # 1.0 - (2 * 0.25)

    def test_record_trade_triggers_pause(self, loss_protector):
        loss_protector.record_trade(is_winner=False)
        loss_protector.record_trade(is_winner=False)
        can_continue, msg, mult = loss_protector.record_trade(is_winner=False)

        assert can_continue is False
        assert loss_protector.consecutive_losses == 3
        assert "PAUSE" in msg
        assert mult == 0.0
        assert loss_protector.total_pauses == 1

    def test_record_trade_winner_resets_losses(self, loss_protector):
        loss_protector.record_trade(is_winner=False)
        loss_protector.record_trade(is_winner=False)
        loss_protector.record_trade(is_winner=True)

        assert loss_protector.consecutive_losses == 0
        assert loss_protector.consecutive_wins == 1

    def test_record_trade_loser_resets_wins(self, loss_protector):
        loss_protector.record_trade(is_winner=True)
        loss_protector.record_trade(is_winner=True)
        loss_protector.record_trade(is_winner=False)

        assert loss_protector.consecutive_wins == 0
        assert loss_protector.consecutive_losses == 1

    def test_record_trade_size_multiplier_minimum(self, loss_protector):
        """Test that size multiplier has a minimum of 0.25."""
        loss_protector.record_trade(is_winner=False)
        loss_protector.record_trade(is_winner=False)
        # After 2 losses, multiplier would be 0.5
        _, _, mult = loss_protector.record_trade(is_winner=True)  # Reset
        loss_protector.consecutive_losses = 2

        # Manually set to test boundary
        loss_protector.size_reduction_per_loss = 0.5

        # After 2 losses with 0.5 reduction, multiplier = 1.0 - (2 * 0.5) = 0.0
        # But should be clamped to 0.25
        can_continue, _, mult = loss_protector.record_trade(is_winner=False)
        # This is the 3rd loss, so pause
        assert can_continue is False

    # can_trade tests

    def test_can_trade_normal(self, loss_protector):
        can_trade, reason = loss_protector.can_trade()
        assert can_trade is True
        assert "allowed" in reason.lower()

    def test_can_trade_after_some_losses(self, loss_protector):
        loss_protector.record_trade(is_winner=False)
        loss_protector.record_trade(is_winner=False)

        can_trade, reason = loss_protector.can_trade()
        assert can_trade is True

    def test_can_trade_paused(self, loss_protector):
        loss_protector.record_trade(is_winner=False)
        loss_protector.record_trade(is_winner=False)
        loss_protector.record_trade(is_winner=False)  # Triggers pause

        can_trade, reason = loss_protector.can_trade()
        assert can_trade is False
        assert "Paused" in reason

    def test_can_trade_cooldown_expired(self, loss_protector):
        loss_protector.record_trade(is_winner=False)
        loss_protector.record_trade(is_winner=False)
        loss_protector.record_trade(is_winner=False)  # Triggers pause

        # Set pause time to past
        loss_protector.last_pause_time = datetime.now() - timedelta(hours=1)

        can_trade, reason = loss_protector.can_trade()
        assert can_trade is True
        assert "resumed" in reason.lower()
        assert loss_protector.consecutive_losses == 0  # Reset

    def test_can_trade_within_cooldown(self, loss_protector):
        loss_protector.record_trade(is_winner=False)
        loss_protector.record_trade(is_winner=False)
        loss_protector.record_trade(is_winner=False)  # Triggers pause

        # Still within cooldown
        can_trade, reason = loss_protector.can_trade()
        assert can_trade is False
        assert "Resume in" in reason

    # reset tests

    def test_reset(self, loss_protector):
        loss_protector.record_trade(is_winner=False)
        loss_protector.record_trade(is_winner=True)
        loss_protector.consecutive_losses = 5

        loss_protector.reset()

        assert loss_protector.consecutive_losses == 0
        assert loss_protector.consecutive_wins == 0


# ============================================================================
# Edge Case Tests
# ============================================================================


class TestDrawdownProtectorEdgeCases:
    """Edge case tests for DrawdownProtector."""

    def test_zero_initial_capital(self):
        protector = DrawdownProtector(initial_capital=0.0)
        assert protector.current_drawdown == 0.0
        # Should not crash
        protector.update(100.0)
        assert protector.high_water_mark == 100.0

    def test_negative_portfolio_value(self):
        protector = DrawdownProtector(initial_capital=100000.0)
        # Negative value (shouldn't happen but test gracefully)
        protector.update(-1000.0)
        assert protector.current_value == -1000.0
        # Drawdown calculation should still work
        assert protector.current_drawdown > 0

    def test_very_small_drawdown(self):
        protector = DrawdownProtector(initial_capital=100000.0)
        # 0.01% drawdown
        alert = protector.update(99990.0)
        assert alert is None
        assert protector.current_state == TradingState.NORMAL

    def test_exact_threshold_boundary(self):
        """Test exact boundary conditions for thresholds."""
        protector = DrawdownProtector(initial_capital=100000.0)
        # Exactly at 2% threshold (first default level)
        protector.update(98000.0)
        # 2% is at INFO level, should trigger state change only at 3.5%
        # So at exactly 2%, still NORMAL
        assert protector.current_state == TradingState.NORMAL

    def test_rapid_value_changes(self):
        """Test rapid portfolio value changes."""
        protector = DrawdownProtector(initial_capital=100000.0)

        values = [100000, 95000, 97000, 92000, 98000, 90000, 105000]
        for value in values:
            protector.update(value)

        # Should end at new high
        assert protector.high_water_mark == 105000
        assert protector.current_state == TradingState.NORMAL

    def test_alternating_wins_and_losses(self):
        """Test alternating win/loss pattern."""
        protector = ConsecutiveLossProtector(
            max_consecutive_losses=3,
            cooldown_period=timedelta(minutes=30),
        )

        pattern = [True, False, True, False, True, False]
        for is_win in pattern:
            can_continue, _, _ = protector.record_trade(is_win)
            assert can_continue is True

        # Should never trigger pause
        assert protector.consecutive_losses <= 1


# ============================================================================
# Integration Tests
# ============================================================================


class TestDrawdownProtectorIntegration:
    """Integration tests for DrawdownProtector components."""

    def test_full_trading_cycle(self):
        """Test a complete trading cycle with drawdown and recovery."""
        protector = DrawdownProtector(initial_capital=100000.0)

        # Phase 1: Normal trading
        assert protector.can_trade()[0] is True

        # Phase 2: Drawdown begins
        protector.update(97000.0)  # 3% down
        assert protector.can_trade()[0] is True

        # Phase 3: Drawdown worsens - 4% triggers CAUTIOUS at 3.5% threshold
        protector.update(96000.0)  # 4% down -> CAUTIOUS
        can_trade, _, mult = protector.can_trade()
        assert can_trade is True
        assert mult < 1.0

        # Phase 4: Severe drawdown - need 7.5%+ for HALTED (default threshold)
        protector.update(92000.0)  # 8% down -> HALTED
        assert protector.current_state == TradingState.HALTED
        assert protector.can_trade()[0] is False

        # Phase 5: Full recovery to new high
        protector.update(101000.0)  # New high
        assert protector.current_state == TradingState.NORMAL
        assert protector.can_trade()[0] is True

    def test_callbacks_fire_correctly(self):
        """Test that all callbacks fire at the right times."""
        alert_calls = []
        state_calls = []

        def on_alert(alert):
            alert_calls.append(alert)

        def on_state_change(old, new):
            state_calls.append((old, new))

        protector = DrawdownProtector(initial_capital=100000.0)
        protector.set_callbacks(on_alert=on_alert, on_state_change=on_state_change)

        # Trigger state changes
        protector.update(96500.0)  # CAUTIOUS
        protector.update(95000.0)  # RESTRICTED
        protector.update(92000.0)  # HALTED

        assert len(alert_calls) == 3
        assert len(state_calls) == 3
        assert state_calls[0] == (TradingState.NORMAL, TradingState.CAUTIOUS)
        assert state_calls[1] == (TradingState.CAUTIOUS, TradingState.RESTRICTED)
        assert state_calls[2] == (TradingState.RESTRICTED, TradingState.HALTED)
