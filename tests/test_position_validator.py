#!/usr/bin/env python3
"""
Comprehensive tests for PositionRiskValidator module.

Tests cover:
- RiskLevel enum
- RiskAction enum
- RiskCheckResult dataclass
- PositionRisk dataclass
- PositionRiskValidator class
- validate_trade_risk function
"""

from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pytest

from src.risk.position_validator import (
    PositionRisk,
    PositionRiskValidator,
    RiskAction,
    RiskCheckResult,
    RiskLevel,
    validate_trade_risk,
)

# ============================================================================
# RiskLevel Tests
# ============================================================================


class TestRiskLevel:
    """Tests for RiskLevel enum."""

    def test_low_value(self):
        assert RiskLevel.LOW.value == "low"

    def test_moderate_value(self):
        assert RiskLevel.MODERATE.value == "moderate"

    def test_high_value(self):
        assert RiskLevel.HIGH.value == "high"

    def test_extreme_value(self):
        assert RiskLevel.EXTREME.value == "extreme"

    def test_enum_count(self):
        assert len(RiskLevel) == 4


# ============================================================================
# RiskAction Tests
# ============================================================================


class TestRiskAction:
    """Tests for RiskAction enum."""

    def test_proceed_value(self):
        assert RiskAction.PROCEED.value == "proceed"

    def test_reduce_value(self):
        assert RiskAction.REDUCE.value == "reduce"

    def test_delay_value(self):
        assert RiskAction.DELAY.value == "delay"

    def test_reject_value(self):
        assert RiskAction.REJECT.value == "reject"

    def test_enum_count(self):
        assert len(RiskAction) == 4


# ============================================================================
# RiskCheckResult Tests
# ============================================================================


class TestRiskCheckResult:
    """Tests for RiskCheckResult dataclass."""

    def test_create_result_passed(self):
        result = RiskCheckResult(
            passed=True,
            level=RiskLevel.LOW,
            action=RiskAction.PROCEED,
            message="All checks passed",
        )
        assert result.passed is True
        assert result.level == RiskLevel.LOW
        assert result.action == RiskAction.PROCEED
        assert result.message == "All checks passed"
        assert result.details == {}

    def test_create_result_with_details(self):
        result = RiskCheckResult(
            passed=False,
            level=RiskLevel.HIGH,
            action=RiskAction.REDUCE,
            message="Position too large",
            details={"position_pct": 25.0, "max_allowed": 20.0},
        )
        assert result.details["position_pct"] == 25.0
        assert result.details["max_allowed"] == 20.0


# ============================================================================
# PositionRisk Tests
# ============================================================================


class TestPositionRisk:
    """Tests for PositionRisk dataclass."""

    def test_create_position_risk(self):
        checks = [
            RiskCheckResult(True, RiskLevel.LOW, RiskAction.PROCEED, "Check 1"),
            RiskCheckResult(True, RiskLevel.LOW, RiskAction.PROCEED, "Check 2"),
        ]
        risk = PositionRisk(
            symbol="AAPL",
            dollar_risk=500.0,
            percent_risk=0.5,
            max_loss=500.0,
            risk_level=RiskLevel.LOW,
            checks=checks,
            overall_action=RiskAction.PROCEED,
        )
        assert risk.symbol == "AAPL"
        assert risk.dollar_risk == 500.0
        assert risk.percent_risk == 0.5
        assert risk.max_loss == 500.0
        assert risk.risk_level == RiskLevel.LOW
        assert len(risk.checks) == 2
        assert risk.overall_action == RiskAction.PROCEED
        assert risk.size_multiplier == 1.0
        assert risk.warnings == []

    def test_create_position_risk_with_warnings(self):
        risk = PositionRisk(
            symbol="TSLA",
            dollar_risk=2000.0,
            percent_risk=2.0,
            max_loss=2000.0,
            risk_level=RiskLevel.HIGH,
            checks=[],
            overall_action=RiskAction.REDUCE,
            size_multiplier=0.5,
            warnings=["Position too large", "High volatility"],
        )
        assert len(risk.warnings) == 2
        assert "Position too large" in risk.warnings


# ============================================================================
# PositionRiskValidator Tests
# ============================================================================


class TestPositionRiskValidator:
    """Tests for PositionRiskValidator class."""

    @pytest.fixture
    def validator(self):
        """Create a validator with explicit values (avoid config loading)."""
        return PositionRiskValidator(
            max_position_pct=20.0,
            max_daily_loss_pct=2.0,
            max_single_loss_pct=2.0,
            max_positions=10,
            max_correlated_exposure=40.0,
            min_risk_reward=1.1,
        )

    # Initialization tests

    def test_init_with_explicit_values(self, validator):
        assert validator.max_position_pct == 20.0
        assert validator.max_daily_loss_pct == 2.0
        assert validator.max_single_loss_pct == 2.0
        assert validator.max_positions == 10
        assert validator.max_correlated_exposure == 40.0
        assert validator.min_risk_reward == 1.1

    @patch("src.config.get_config")
    def test_init_loads_from_config(self, mock_get_config):
        """Test that validator loads defaults from config when not specified."""
        mock_config = Mock()
        mock_config._raw = {
            "positions": {"max_position_pct": 25.0, "max_total": 15},
            "circuit_breakers": {"daily_loss_pct": -0.03},
            "entry": {"min_risk_reward": 1.5},
        }
        mock_get_config.return_value = mock_config

        validator = PositionRiskValidator()
        assert validator.max_position_pct == 25.0
        assert validator.max_daily_loss_pct == 3.0  # abs(-0.03) * 100
        assert validator.max_positions == 15
        assert validator.min_risk_reward == 1.5

    # update_daily_pnl tests

    def test_update_daily_pnl_first_time(self, validator):
        validator.update_daily_pnl(500.0)
        assert validator._daily_pnl == 500.0
        assert validator._daily_pnl_date is not None

    def test_update_daily_pnl_same_day(self, validator):
        now = datetime.now()
        validator.update_daily_pnl(500.0, now)
        validator.update_daily_pnl(300.0, now)
        assert validator._daily_pnl == 800.0

    def test_update_daily_pnl_new_day(self, validator):
        yesterday = datetime.now() - timedelta(days=1)
        today = datetime.now()

        validator.update_daily_pnl(500.0, yesterday)
        validator.update_daily_pnl(300.0, today)

        # Should reset for new day
        assert validator._daily_pnl == 300.0

    # check_position_size tests

    def test_check_position_size_within_limit(self, validator):
        result = validator.check_position_size(
            shares=100, price=100.0, portfolio_value=100000.0
        )
        assert result.passed is True
        assert result.level == RiskLevel.LOW
        assert result.action == RiskAction.PROCEED
        assert result.details["position_pct"] == 10.0

    def test_check_position_size_approaching_limit(self, validator):
        # 17% of portfolio, approaching 20% limit (80% of limit = 16%)
        result = validator.check_position_size(
            shares=170, price=100.0, portfolio_value=100000.0
        )
        assert result.passed is True
        assert result.level == RiskLevel.MODERATE
        assert "approaching" in result.message.lower()

    def test_check_position_size_exceeds_limit(self, validator):
        # 25% of portfolio, exceeds 20% limit
        result = validator.check_position_size(
            shares=250, price=100.0, portfolio_value=100000.0
        )
        assert result.passed is False
        assert result.level == RiskLevel.HIGH
        assert result.action == RiskAction.REDUCE
        assert result.details["position_pct"] == 25.0

    def test_check_position_size_zero_portfolio(self, validator):
        result = validator.check_position_size(
            shares=100, price=100.0, portfolio_value=0.0
        )
        # Should handle gracefully
        assert result.details["position_pct"] == 0

    # check_stop_loss_risk tests

    def test_check_stop_loss_risk_within_limit(self, validator):
        result = validator.check_stop_loss_risk(
            shares=100,
            entry_price=100.0,
            stop_loss=98.0,  # $2 risk per share, $200 total = 0.2%
            portfolio_value=100000.0,
        )
        assert result.passed is True
        assert result.level == RiskLevel.LOW
        assert result.details["loss_pct"] == 0.2

    def test_check_stop_loss_risk_exceeds_limit(self, validator):
        result = validator.check_stop_loss_risk(
            shares=100,
            entry_price=100.0,
            stop_loss=75.0,  # $25 risk per share, $2500 total = 2.5%
            portfolio_value=100000.0,
        )
        assert result.passed is False
        assert result.level == RiskLevel.HIGH
        assert result.action == RiskAction.REDUCE
        assert "recommended_shares" in result.details

    def test_check_stop_loss_risk_invalid_entry(self, validator):
        result = validator.check_stop_loss_risk(
            shares=100, entry_price=0.0, stop_loss=95.0, portfolio_value=100000.0
        )
        assert result.passed is False
        assert result.level == RiskLevel.EXTREME
        assert result.action == RiskAction.REJECT

    def test_check_stop_loss_risk_invalid_stop(self, validator):
        result = validator.check_stop_loss_risk(
            shares=100, entry_price=100.0, stop_loss=0.0, portfolio_value=100000.0
        )
        assert result.passed is False
        assert result.level == RiskLevel.EXTREME

    def test_check_stop_loss_risk_zero_portfolio(self, validator):
        result = validator.check_stop_loss_risk(
            shares=100, entry_price=100.0, stop_loss=95.0, portfolio_value=0.0
        )
        assert result.details["loss_pct"] == 0

    def test_check_stop_loss_risk_moderate_level(self, validator):
        """Test that loss between 1% and limit returns MODERATE level."""
        result = validator.check_stop_loss_risk(
            shares=100,
            entry_price=100.0,
            stop_loss=85.0,  # $15 risk per share, $1500 total = 1.5%
            portfolio_value=100000.0,
        )
        assert result.passed is True
        assert result.level == RiskLevel.MODERATE

    # check_daily_loss_limit tests

    def test_check_daily_loss_limit_no_loss(self, validator):
        result = validator.check_daily_loss_limit(portfolio_value=100000.0)
        assert result.passed is True
        assert result.level == RiskLevel.LOW

    def test_check_daily_loss_limit_within_range(self, validator):
        validator.update_daily_pnl(-500.0)  # -0.5% loss
        result = validator.check_daily_loss_limit(portfolio_value=100000.0)
        assert result.passed is True

    def test_check_daily_loss_limit_approaching(self, validator):
        validator.update_daily_pnl(-1500.0)  # -1.5% loss (75% of 2% limit)
        result = validator.check_daily_loss_limit(portfolio_value=100000.0)
        assert result.passed is True
        assert result.level == RiskLevel.HIGH
        assert result.action == RiskAction.REDUCE
        assert "approaching" in result.message.lower()

    def test_check_daily_loss_limit_exceeded(self, validator):
        validator.update_daily_pnl(-2500.0)  # -2.5% loss
        result = validator.check_daily_loss_limit(portfolio_value=100000.0)
        assert result.passed is False
        assert result.level == RiskLevel.EXTREME
        assert result.action == RiskAction.REJECT
        assert "circuit breaker" in result.message.lower()

    def test_check_daily_loss_limit_different_day(self, validator):
        yesterday = datetime.now() - timedelta(days=1)
        validator.update_daily_pnl(-5000.0, yesterday)

        # Today's check should not see yesterday's loss
        result = validator.check_daily_loss_limit(portfolio_value=100000.0)
        assert result.passed is True

    # check_position_count tests

    def test_check_position_count_below_limit(self, validator):
        result = validator.check_position_count(
            current_positions=5, is_new_position=True
        )
        assert result.passed is True
        assert result.level == RiskLevel.LOW
        assert "6/10" in result.message

    def test_check_position_count_at_limit(self, validator):
        result = validator.check_position_count(
            current_positions=9, is_new_position=True
        )
        assert result.passed is True
        assert result.level == RiskLevel.MODERATE
        assert "maximum" in result.message.lower()

    def test_check_position_count_exceeds_limit(self, validator):
        result = validator.check_position_count(
            current_positions=10, is_new_position=True
        )
        assert result.passed is False
        assert result.level == RiskLevel.HIGH
        assert result.action == RiskAction.REJECT

    def test_check_position_count_not_new(self, validator):
        result = validator.check_position_count(
            current_positions=10, is_new_position=False
        )
        # Existing position, count stays at 10
        assert result.passed is True
        assert result.level == RiskLevel.MODERATE  # At max positions
        assert "10" in result.message

    # check_risk_reward tests

    def test_check_risk_reward_good_long(self, validator):
        result = validator.check_risk_reward(
            entry_price=100.0,
            stop_loss=95.0,  # $5 risk
            target=115.0,  # $15 reward, R:R = 3:1
            direction="long",
        )
        assert result.passed is True
        assert result.level == RiskLevel.LOW
        assert result.details["risk_reward"] == 3.0

    def test_check_risk_reward_good_short(self, validator):
        result = validator.check_risk_reward(
            entry_price=100.0,
            stop_loss=105.0,  # $5 risk
            target=85.0,  # $15 reward, R:R = 3:1
            direction="short",
        )
        assert result.passed is True
        assert result.details["risk_reward"] == 3.0

    def test_check_risk_reward_below_minimum(self, validator):
        result = validator.check_risk_reward(
            entry_price=100.0,
            stop_loss=95.0,  # $5 risk
            target=105.0,  # $5 reward, R:R = 1:1
            direction="long",
        )
        assert result.passed is False
        assert result.level == RiskLevel.MODERATE
        assert result.action == RiskAction.REDUCE

    def test_check_risk_reward_below_one(self, validator):
        result = validator.check_risk_reward(
            entry_price=100.0,
            stop_loss=90.0,  # $10 risk
            target=105.0,  # $5 reward, R:R = 0.5:1
            direction="long",
        )
        assert result.passed is False
        assert result.level == RiskLevel.HIGH
        assert result.action == RiskAction.REJECT

    def test_check_risk_reward_invalid_setup(self, validator):
        # Stop above entry for long = invalid
        result = validator.check_risk_reward(
            entry_price=100.0,
            stop_loss=105.0,  # Negative risk
            target=110.0,
            direction="long",
        )
        assert result.passed is False
        assert result.level == RiskLevel.EXTREME
        assert result.action == RiskAction.REJECT

    def test_check_risk_reward_zero_risk(self, validator):
        result = validator.check_risk_reward(
            entry_price=100.0,
            stop_loss=100.0,  # Zero risk
            target=110.0,
            direction="long",
        )
        assert result.passed is False
        assert result.action == RiskAction.REJECT

    # check_volatility_adjustment tests

    def test_check_volatility_adjustment_normal(self, validator):
        result = validator.check_volatility_adjustment(
            current_volatility=20.0, normal_volatility=20.0
        )
        assert result.passed is True
        assert result.level == RiskLevel.LOW
        assert result.details["size_multiplier"] == 1.0

    def test_check_volatility_adjustment_low(self, validator):
        result = validator.check_volatility_adjustment(
            current_volatility=8.0, normal_volatility=20.0
        )
        assert result.passed is True
        assert result.level == RiskLevel.LOW
        assert result.details["size_multiplier"] == 1.2
        assert "increase" in result.message.lower()

    def test_check_volatility_adjustment_elevated(self, validator):
        result = validator.check_volatility_adjustment(
            current_volatility=35.0,
            normal_volatility=20.0,  # 1.75x normal
        )
        assert result.passed is True
        assert result.level == RiskLevel.MODERATE
        assert result.details["size_multiplier"] == 0.7
        assert "30%" in result.message

    def test_check_volatility_adjustment_high(self, validator):
        result = validator.check_volatility_adjustment(
            current_volatility=50.0,
            normal_volatility=20.0,  # 2.5x normal
        )
        assert result.passed is True
        assert result.level == RiskLevel.HIGH
        assert result.action == RiskAction.REDUCE
        assert result.details["size_multiplier"] == 0.5
        assert "50%" in result.message

    def test_check_volatility_adjustment_zero_normal(self, validator):
        """Test handling of zero normal volatility (division by zero)."""
        result = validator.check_volatility_adjustment(
            current_volatility=20.0, normal_volatility=0.0
        )
        # Should use safe_divide and return default ratio of 1.0
        assert result.passed is True
        assert result.details["size_multiplier"] == 1.0

    # validate_position tests

    def test_validate_position_all_passed(self, validator):
        result = validator.validate_position(
            symbol="AAPL",
            shares=100,
            entry_price=150.0,
            stop_loss=145.0,
            target=165.0,
            direction="long",
            portfolio_value=100000.0,
            current_positions=3,
            is_new_position=True,
        )
        assert result.overall_action == RiskAction.PROCEED
        assert result.risk_level == RiskLevel.LOW
        assert result.size_multiplier == 1.0
        assert len(result.warnings) == 0

    def test_validate_position_with_volatility(self, validator):
        result = validator.validate_position(
            symbol="TSLA",
            shares=50,
            entry_price=200.0,
            stop_loss=190.0,
            target=230.0,
            direction="long",
            portfolio_value=100000.0,
            current_positions=2,
            is_new_position=True,
            current_volatility=50.0,  # High volatility
        )
        # Should have volatility check included
        assert len(result.checks) == 6
        assert result.size_multiplier <= 0.5

    def test_validate_position_rejected(self, validator):
        result = validator.validate_position(
            symbol="NVDA",
            shares=500,
            entry_price=200.0,
            stop_loss=180.0,
            target=210.0,  # Poor R:R
            direction="long",
            portfolio_value=100000.0,
            current_positions=12,  # Over limit
            is_new_position=True,
        )
        assert result.overall_action == RiskAction.REJECT
        assert result.risk_level == RiskLevel.EXTREME
        assert len(result.warnings) > 0

    def test_validate_position_needs_reduction(self, validator):
        result = validator.validate_position(
            symbol="AMD",
            shares=300,
            entry_price=100.0,
            stop_loss=90.0,  # $10 risk, $3000 total = 3%
            target=120.0,
            direction="long",
            portfolio_value=100000.0,
            current_positions=5,
            is_new_position=True,
        )
        assert result.overall_action == RiskAction.REDUCE
        assert result.size_multiplier <= 0.5

    def test_validate_position_dollar_risk_calculation(self, validator):
        result = validator.validate_position(
            symbol="SPY",
            shares=100,
            entry_price=450.0,
            stop_loss=440.0,  # $10 risk per share
            target=480.0,
            direction="long",
            portfolio_value=100000.0,
        )
        assert result.dollar_risk == 1000.0  # 100 * $10
        assert result.percent_risk == 1.0  # 1% of portfolio
        assert result.max_loss == 1000.0

    def test_validate_position_short(self, validator):
        result = validator.validate_position(
            symbol="RIVN",
            shares=200,
            entry_price=15.0,
            stop_loss=17.0,  # $2 risk for short
            target=10.0,
            direction="short",
            portfolio_value=100000.0,
        )
        assert result.overall_action == RiskAction.PROCEED
        assert result.dollar_risk == 400.0  # 200 * $2


# ============================================================================
# validate_trade_risk Function Tests
# ============================================================================


class TestValidateTradeRisk:
    """Tests for the validate_trade_risk convenience function."""

    @patch("src.config.get_config")
    def test_validate_trade_risk_valid(self, mock_get_config):
        mock_config = Mock()
        mock_config._raw = {
            "positions": {"max_position_pct": 20.0, "max_total": 10},
            "circuit_breakers": {"daily_loss_pct": -0.02},
            "entry": {"min_risk_reward": 1.1},
        }
        mock_get_config.return_value = mock_config

        is_valid, reason, multiplier = validate_trade_risk(
            symbol="AAPL",
            shares=100,
            entry_price=150.0,
            stop_loss=145.0,
            target=165.0,
            direction="long",
            portfolio_value=100000.0,
        )

        assert is_valid is True
        assert "passed" in reason.lower() or reason == "All checks passed"
        assert multiplier == 1.0

    @patch("src.config.get_config")
    def test_validate_trade_risk_invalid(self, mock_get_config):
        mock_config = Mock()
        mock_config._raw = {
            "positions": {"max_position_pct": 20.0, "max_total": 10},
            "circuit_breakers": {"daily_loss_pct": -0.02},
            "entry": {"min_risk_reward": 1.1},
        }
        mock_get_config.return_value = mock_config

        is_valid, reason, multiplier = validate_trade_risk(
            symbol="AAPL",
            shares=500,
            entry_price=150.0,
            stop_loss=100.0,  # Huge risk
            target=155.0,  # Poor R:R
            direction="long",
            portfolio_value=100000.0,
        )

        assert is_valid is False
        assert len(reason) > 0


# ============================================================================
# Edge Case Tests
# ============================================================================


class TestPositionValidatorEdgeCases:
    """Edge case tests for PositionRiskValidator."""

    @pytest.fixture
    def validator(self):
        return PositionRiskValidator(
            max_position_pct=20.0,
            max_daily_loss_pct=2.0,
            max_single_loss_pct=2.0,
            max_positions=10,
            min_risk_reward=1.1,
        )

    def test_zero_shares(self, validator):
        result = validator.check_position_size(
            shares=0, price=100.0, portfolio_value=100000.0
        )
        assert result.passed is True
        assert result.details["position_pct"] == 0

    def test_negative_shares(self, validator):
        """Negative shares (should be treated as absolute value for sizing)."""
        result = validator.check_position_size(
            shares=-100, price=100.0, portfolio_value=100000.0
        )
        # Negative * positive = negative position value
        assert result.details["position_pct"] == -10.0

    def test_very_small_position(self, validator):
        result = validator.validate_position(
            symbol="PENNY",
            shares=1,
            entry_price=0.01,
            stop_loss=0.005,
            target=0.02,
            direction="long",
            portfolio_value=100000.0,
        )
        assert result.overall_action == RiskAction.PROCEED

    def test_very_large_position(self, validator):
        result = validator.validate_position(
            symbol="BRK.A",
            shares=1,
            entry_price=500000.0,
            stop_loss=490000.0,
            target=520000.0,
            direction="long",
            portfolio_value=100000.0,
        )
        # Position is too large (500% of portfolio) and loss exceeds limit
        # The code does not trigger REJECT for size/loss limits, only REDUCE
        assert result.overall_action == RiskAction.REDUCE
        assert result.risk_level == RiskLevel.HIGH
        assert len(result.warnings) >= 2  # At least size and loss warnings

    def test_exact_limit_boundary(self, validator):
        """Test exact boundary at max position percentage."""
        result = validator.check_position_size(
            shares=200,  # Exactly 20% of 100k at $100/share
            price=100.0,
            portfolio_value=100000.0,
        )
        # Exactly at limit, should pass but be moderate
        assert result.passed is True

    def test_check_all_with_all_failing(self, validator):
        """Test position that fails multiple checks."""
        result = validator.validate_position(
            symbol="FAIL",
            shares=10000,  # Too large
            entry_price=100.0,
            stop_loss=50.0,  # Huge risk
            target=101.0,  # Terrible R:R
            direction="long",
            portfolio_value=100000.0,
            current_positions=15,  # Over max
            is_new_position=True,
        )
        # Multiple failures should result in REJECT
        assert result.overall_action == RiskAction.REJECT
        assert len(result.warnings) > 0

    def test_daily_pnl_positive(self, validator):
        """Test that positive daily P&L doesn't trigger warnings."""
        validator.update_daily_pnl(5000.0)  # +5% gain
        result = validator.check_daily_loss_limit(portfolio_value=100000.0)
        assert result.passed is True
        assert result.level == RiskLevel.LOW


# ============================================================================
# Integration Tests
# ============================================================================


class TestPositionValidatorIntegration:
    """Integration tests for PositionRiskValidator."""

    def test_complete_validation_workflow(self):
        """Test complete validation workflow."""
        validator = PositionRiskValidator(
            max_position_pct=20.0,
            max_daily_loss_pct=2.0,
            max_single_loss_pct=2.0,
            max_positions=5,
            min_risk_reward=1.5,
        )

        # Simulate a trading day with daily P&L updates
        validator.update_daily_pnl(-200.0)  # Small loss

        # First trade
        result1 = validator.validate_position(
            symbol="AAPL",
            shares=50,
            entry_price=150.0,
            stop_loss=145.0,
            target=165.0,
            direction="long",
            portfolio_value=100000.0,
            current_positions=0,
            is_new_position=True,
        )
        assert result1.overall_action == RiskAction.PROCEED

        # Second trade (position count increases)
        result2 = validator.validate_position(
            symbol="MSFT",
            shares=30,
            entry_price=350.0,
            stop_loss=340.0,
            target=380.0,
            direction="long",
            portfolio_value=100000.0,
            current_positions=1,
            is_new_position=True,
        )
        assert result2.overall_action == RiskAction.PROCEED

        # Record more losses
        validator.update_daily_pnl(-1500.0)  # Now -1.7% for the day

        # Third trade - should still pass but with warning
        result3 = validator.validate_position(
            symbol="GOOGL",
            shares=20,
            entry_price=140.0,
            stop_loss=135.0,
            target=155.0,
            direction="long",
            portfolio_value=100000.0,
            current_positions=2,
            is_new_position=True,
        )
        # Should have daily loss warning
        daily_check = result3.checks[2]  # Daily loss limit check
        assert daily_check.level == RiskLevel.HIGH

    def test_multiple_validators_independent(self):
        """Test that multiple validators maintain independent state."""
        validator1 = PositionRiskValidator(
            max_position_pct=20.0,
            max_daily_loss_pct=2.0,
            max_single_loss_pct=2.0,
            max_positions=10,
            min_risk_reward=1.1,
        )
        validator2 = PositionRiskValidator(
            max_position_pct=15.0,
            max_daily_loss_pct=1.5,
            max_single_loss_pct=1.5,
            max_positions=5,
            min_risk_reward=2.0,
        )

        validator1.update_daily_pnl(-1000.0)

        # Validator 2 should not see validator 1's P&L
        result1 = validator1.check_daily_loss_limit(100000.0)
        result2 = validator2.check_daily_loss_limit(100000.0)

        assert result1.details["daily_pnl"] == -1000.0
        assert result2.details["daily_pnl"] == 0
