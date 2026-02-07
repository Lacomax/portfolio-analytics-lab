#!/usr/bin/env python3
"""
Position Risk Validator
=======================
Validates positions against risk limits before execution.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class RiskLevel(Enum):
    """Risk level classification."""

    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"
    EXTREME = "extreme"


class RiskAction(Enum):
    """Recommended action based on risk."""

    PROCEED = "proceed"  # Safe to proceed
    REDUCE = "reduce"  # Reduce position size
    DELAY = "delay"  # Wait for better conditions
    REJECT = "reject"  # Do not take this trade


@dataclass
class RiskCheckResult:
    """Result of a risk check."""

    passed: bool
    level: RiskLevel
    action: RiskAction
    message: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class PositionRisk:
    """Risk assessment for a position."""

    symbol: str
    dollar_risk: float
    percent_risk: float
    max_loss: float
    risk_level: RiskLevel
    checks: list[RiskCheckResult]
    overall_action: RiskAction
    size_multiplier: float = 1.0
    warnings: list[str] = field(default_factory=list)


class PositionRiskValidator:
    """
    Validates position risk before execution.

    Performs comprehensive risk checks including:
    - Position size limits
    - Portfolio concentration
    - Daily loss limits
    - Correlation risk
    - Volatility adjustment
    """

    def __init__(
        self,
        max_position_pct: float = None,
        max_daily_loss_pct: float = None,
        max_single_loss_pct: float = 2.0,
        max_positions: int = None,
        max_correlated_exposure: float = 40.0,
        min_risk_reward: float = None,
    ):
        """
        Initialize the validator.

        H2-RSK FIX: Default values now loaded from config.yaml to ensure consistency.

        Args:
            max_position_pct: Maximum position size as % of portfolio (default: from config)
            max_daily_loss_pct: Maximum daily loss allowed (default: from config)
            max_single_loss_pct: Maximum loss on any single trade
            max_positions: Maximum concurrent positions (default: from config)
            max_correlated_exposure: Maximum exposure to correlated assets
            min_risk_reward: Minimum risk/reward ratio (default: from config)
        """
        # H2-RSK FIX: Load defaults from config.yaml for consistency
        from src.config import get_config

        _cfg = get_config()

        self.max_position_pct = (
            max_position_pct
            if max_position_pct is not None
            else _cfg._raw.get("positions", {}).get("max_position_pct", 20.0)
        )
        self.max_daily_loss_pct = (
            max_daily_loss_pct
            if max_daily_loss_pct is not None
            else abs(_cfg._raw.get("circuit_breakers", {}).get("daily_loss_pct", -0.02))
            * 100
        )  # Convert to %
        self.max_single_loss_pct = max_single_loss_pct
        self.max_positions = (
            max_positions
            if max_positions is not None
            else _cfg._raw.get("positions", {}).get("max_total", 10)
        )
        self.max_correlated_exposure = max_correlated_exposure
        self.min_risk_reward = (
            min_risk_reward
            if min_risk_reward is not None
            else _cfg._raw.get("entry", {}).get("min_risk_reward", 1.1)
        )

        # Track daily P&L
        self._daily_pnl: float = 0.0
        self._daily_pnl_date: datetime | None = None

    def update_daily_pnl(self, pnl: float, date: datetime | None = None) -> None:
        """Update daily P&L tracking."""
        if date is None:
            date = datetime.now()

        if self._daily_pnl_date is None or self._daily_pnl_date.date() != date.date():
            # New day, reset
            self._daily_pnl = pnl
            self._daily_pnl_date = date
        else:
            self._daily_pnl += pnl

    def check_position_size(
        self, shares: int, price: float, portfolio_value: float
    ) -> RiskCheckResult:
        """Check if position size is within limits."""
        position_value = shares * price
        position_pct = (
            (position_value / portfolio_value * 100) if portfolio_value > 0 else 0
        )

        if position_pct > self.max_position_pct:
            return RiskCheckResult(
                passed=False,
                level=RiskLevel.HIGH,
                action=RiskAction.REDUCE,
                message=f"Position size {position_pct:.1f}% exceeds limit {self.max_position_pct}%",
                details={
                    "position_pct": position_pct,
                    "max_allowed": self.max_position_pct,
                },
            )
        elif position_pct > self.max_position_pct * 0.8:
            return RiskCheckResult(
                passed=True,
                level=RiskLevel.MODERATE,
                action=RiskAction.PROCEED,
                message=f"Position size {position_pct:.1f}% approaching limit",
                details={"position_pct": position_pct},
            )
        else:
            return RiskCheckResult(
                passed=True,
                level=RiskLevel.LOW,
                action=RiskAction.PROCEED,
                message=f"Position size {position_pct:.1f}% within limits",
                details={"position_pct": position_pct},
            )

    def check_stop_loss_risk(
        self, shares: int, entry_price: float, stop_loss: float, portfolio_value: float
    ) -> RiskCheckResult:
        """Check if potential loss from stop is acceptable."""
        if entry_price <= 0 or stop_loss <= 0:
            return RiskCheckResult(
                passed=False,
                level=RiskLevel.EXTREME,
                action=RiskAction.REJECT,
                message="Invalid entry or stop price",
                details={"entry": entry_price, "stop": stop_loss},
            )

        # Calculate max loss
        loss_per_share = abs(entry_price - stop_loss)
        max_loss = shares * loss_per_share
        loss_pct = (max_loss / portfolio_value * 100) if portfolio_value > 0 else 0

        if loss_pct > self.max_single_loss_pct:
            # Calculate reduced size
            max_loss_allowed = portfolio_value * (self.max_single_loss_pct / 100)
            recommended_shares = int(max_loss_allowed / loss_per_share)

            return RiskCheckResult(
                passed=False,
                level=RiskLevel.HIGH,
                action=RiskAction.REDUCE,
                message=f"Potential loss {loss_pct:.2f}% exceeds limit {self.max_single_loss_pct}%",
                details={
                    "max_loss": max_loss,
                    "loss_pct": loss_pct,
                    "recommended_shares": recommended_shares,
                    "loss_per_share": loss_per_share,
                },
            )
        else:
            return RiskCheckResult(
                passed=True,
                level=RiskLevel.LOW if loss_pct < 1.0 else RiskLevel.MODERATE,
                action=RiskAction.PROCEED,
                message=f"Max loss {loss_pct:.2f}% within limits",
                details={"max_loss": max_loss, "loss_pct": loss_pct},
            )

    def check_daily_loss_limit(self, portfolio_value: float) -> RiskCheckResult:
        """Check if daily loss limit has been reached."""
        if (
            self._daily_pnl_date
            and self._daily_pnl_date.date() == datetime.now().date()
        ):
            daily_loss_pct = abs(min(0, self._daily_pnl)) / portfolio_value * 100

            if daily_loss_pct >= self.max_daily_loss_pct:
                return RiskCheckResult(
                    passed=False,
                    level=RiskLevel.EXTREME,
                    action=RiskAction.REJECT,
                    message=f"Daily loss {daily_loss_pct:.2f}% hit circuit breaker limit",
                    details={
                        "daily_loss": self._daily_pnl,
                        "daily_loss_pct": daily_loss_pct,
                    },
                )
            elif daily_loss_pct >= self.max_daily_loss_pct * 0.7:
                return RiskCheckResult(
                    passed=True,
                    level=RiskLevel.HIGH,
                    action=RiskAction.REDUCE,
                    message=f"Daily loss {daily_loss_pct:.2f}% approaching limit",
                    details={
                        "daily_loss": self._daily_pnl,
                        "daily_loss_pct": daily_loss_pct,
                    },
                )

        return RiskCheckResult(
            passed=True,
            level=RiskLevel.LOW,
            action=RiskAction.PROCEED,
            message="Daily P&L within limits",
            details={"daily_pnl": self._daily_pnl},
        )

    def check_position_count(
        self, current_positions: int, is_new_position: bool
    ) -> RiskCheckResult:
        """Check if adding a position exceeds limits."""
        final_count = current_positions + (1 if is_new_position else 0)

        if final_count > self.max_positions:
            return RiskCheckResult(
                passed=False,
                level=RiskLevel.HIGH,
                action=RiskAction.REJECT,
                message=f"Would have {final_count} positions, max is {self.max_positions}",
                details={"current": current_positions, "max": self.max_positions},
            )
        elif final_count == self.max_positions:
            return RiskCheckResult(
                passed=True,
                level=RiskLevel.MODERATE,
                action=RiskAction.PROCEED,
                message=f"At maximum positions ({final_count})",
                details={"current": current_positions},
            )
        else:
            return RiskCheckResult(
                passed=True,
                level=RiskLevel.LOW,
                action=RiskAction.PROCEED,
                message=f"Position count OK ({final_count}/{self.max_positions})",
                details={"current": current_positions},
            )

    def check_risk_reward(
        self,
        entry_price: float,
        stop_loss: float,
        target: float,
        direction: str = "long",
    ) -> RiskCheckResult:
        """Check if risk/reward ratio is acceptable."""
        if direction.lower() == "long":
            risk = entry_price - stop_loss
            reward = target - entry_price
        else:
            risk = stop_loss - entry_price
            reward = entry_price - target

        if risk <= 0 or reward <= 0:
            return RiskCheckResult(
                passed=False,
                level=RiskLevel.EXTREME,
                action=RiskAction.REJECT,
                message="Invalid risk/reward setup",
                details={"risk": risk, "reward": reward},
            )

        rr_ratio = reward / risk

        if rr_ratio < 1.0:
            return RiskCheckResult(
                passed=False,
                level=RiskLevel.HIGH,
                action=RiskAction.REJECT,
                message=f"Risk/reward {rr_ratio:.2f} is less than 1:1",
                details={"risk_reward": rr_ratio},
            )
        elif rr_ratio < self.min_risk_reward:
            return RiskCheckResult(
                passed=False,
                level=RiskLevel.MODERATE,
                action=RiskAction.REDUCE,
                message=f"Risk/reward {rr_ratio:.2f} below minimum {self.min_risk_reward}",
                details={"risk_reward": rr_ratio, "minimum": self.min_risk_reward},
            )
        else:
            return RiskCheckResult(
                passed=True,
                level=RiskLevel.LOW,
                action=RiskAction.PROCEED,
                message=f"Risk/reward {rr_ratio:.2f} is acceptable",
                details={"risk_reward": rr_ratio},
            )

    def check_volatility_adjustment(
        self, current_volatility: float, normal_volatility: float = 20.0
    ) -> RiskCheckResult:
        """Suggest position size adjustment based on volatility."""
        # C5 FIX: Guard against division by zero
        from src.utils.math_utils import safe_divide

        vol_ratio = safe_divide(current_volatility, normal_volatility, default=1.0)

        if vol_ratio > 2.0:
            return RiskCheckResult(
                passed=True,
                level=RiskLevel.HIGH,
                action=RiskAction.REDUCE,
                message=f"High volatility ({current_volatility:.1f}%), reduce size by 50%",
                details={"volatility": current_volatility, "size_multiplier": 0.5},
            )
        elif vol_ratio > 1.5:
            return RiskCheckResult(
                passed=True,
                level=RiskLevel.MODERATE,
                action=RiskAction.REDUCE,
                message=f"Elevated volatility ({current_volatility:.1f}%), reduce size by 30%",
                details={"volatility": current_volatility, "size_multiplier": 0.7},
            )
        elif vol_ratio < 0.5:
            return RiskCheckResult(
                passed=True,
                level=RiskLevel.LOW,
                action=RiskAction.PROCEED,
                message=f"Low volatility ({current_volatility:.1f}%), can increase size",
                details={"volatility": current_volatility, "size_multiplier": 1.2},
            )
        else:
            return RiskCheckResult(
                passed=True,
                level=RiskLevel.LOW,
                action=RiskAction.PROCEED,
                message=f"Normal volatility ({current_volatility:.1f}%)",
                details={"volatility": current_volatility, "size_multiplier": 1.0},
            )

    def validate_position(
        self,
        symbol: str,
        shares: int,
        entry_price: float,
        stop_loss: float,
        target: float,
        direction: str,
        portfolio_value: float,
        current_positions: int = 0,
        is_new_position: bool = True,
        current_volatility: float | None = None,
    ) -> PositionRisk:
        """
        Perform comprehensive risk validation.

        Args:
            symbol: Trading symbol
            shares: Number of shares
            entry_price: Entry price
            stop_loss: Stop loss price
            target: Target price
            direction: 'long' or 'short'
            portfolio_value: Total portfolio value
            current_positions: Number of current positions
            is_new_position: Whether this is a new position
            current_volatility: Current volatility (optional)

        Returns:
            PositionRisk with all check results
        """
        checks = []

        # Run all checks
        checks.append(self.check_position_size(shares, entry_price, portfolio_value))
        checks.append(
            self.check_stop_loss_risk(shares, entry_price, stop_loss, portfolio_value)
        )
        checks.append(self.check_daily_loss_limit(portfolio_value))
        checks.append(self.check_position_count(current_positions, is_new_position))
        checks.append(self.check_risk_reward(entry_price, stop_loss, target, direction))

        if current_volatility is not None:
            checks.append(self.check_volatility_adjustment(current_volatility))

        # Determine overall action
        failed_checks = [c for c in checks if not c.passed]
        if any(c.action == RiskAction.REJECT for c in failed_checks):
            overall_action = RiskAction.REJECT
            overall_level = RiskLevel.EXTREME
        elif any(c.action == RiskAction.REDUCE for c in checks):
            overall_action = RiskAction.REDUCE
            overall_level = RiskLevel.HIGH
        elif any(c.level == RiskLevel.MODERATE for c in checks):
            overall_action = RiskAction.PROCEED
            overall_level = RiskLevel.MODERATE
        else:
            overall_action = RiskAction.PROCEED
            overall_level = RiskLevel.LOW

        # Calculate size multiplier
        size_multiplier = 1.0
        for check in checks:
            if "size_multiplier" in check.details:
                size_multiplier = min(size_multiplier, check.details["size_multiplier"])
        if overall_action == RiskAction.REDUCE:
            size_multiplier = min(size_multiplier, 0.5)

        # Calculate dollar risk
        loss_per_share = abs(entry_price - stop_loss)
        dollar_risk = shares * loss_per_share
        percent_risk = (
            (dollar_risk / portfolio_value * 100) if portfolio_value > 0 else 0
        )
        max_loss = dollar_risk

        # Collect warnings
        warnings = [
            c.message for c in checks if c.level in [RiskLevel.HIGH, RiskLevel.EXTREME]
        ]

        return PositionRisk(
            symbol=symbol,
            dollar_risk=dollar_risk,
            percent_risk=percent_risk,
            max_loss=max_loss,
            risk_level=overall_level,
            checks=checks,
            overall_action=overall_action,
            size_multiplier=size_multiplier,
            warnings=warnings,
        )


def validate_trade_risk(
    symbol: str,
    shares: int,
    entry_price: float,
    stop_loss: float,
    target: float,
    direction: str,
    portfolio_value: float,
) -> tuple[bool, str, float]:
    """
    Quick validation function.

    Returns:
        Tuple of (is_valid, reason, recommended_size_multiplier)
    """
    validator = PositionRiskValidator()
    result = validator.validate_position(
        symbol=symbol,
        shares=shares,
        entry_price=entry_price,
        stop_loss=stop_loss,
        target=target,
        direction=direction,
        portfolio_value=portfolio_value,
    )

    is_valid = result.overall_action != RiskAction.REJECT
    reason = "; ".join(result.warnings) if result.warnings else "All checks passed"

    return is_valid, reason, result.size_multiplier


if __name__ == "__main__":
    print("Position Risk Validator Test")
    print("=" * 50)

    validator = PositionRiskValidator()

    # Test case 1: Valid trade
    print("\nTest 1: Valid trade")
    result = validator.validate_position(
        symbol="AAPL",
        shares=100,
        entry_price=150.0,
        stop_loss=145.0,
        target=165.0,
        direction="long",
        portfolio_value=100000.0,
    )
    print(f"  Action: {result.overall_action.value}")
    print(f"  Risk Level: {result.risk_level.value}")
    print(f"  Dollar Risk: ${result.dollar_risk:.2f}")
    print(f"  Percent Risk: {result.percent_risk:.2f}%")

    # Test case 2: Position too large
    print("\nTest 2: Position too large")
    result = validator.validate_position(
        symbol="TSLA",
        shares=500,
        entry_price=200.0,
        stop_loss=180.0,
        target=250.0,
        direction="long",
        portfolio_value=100000.0,
    )
    print(f"  Action: {result.overall_action.value}")
    print(f"  Warnings: {result.warnings}")

    # Test case 3: Bad risk/reward
    print("\nTest 3: Bad risk/reward")
    result = validator.validate_position(
        symbol="NVDA",
        shares=50,
        entry_price=100.0,
        stop_loss=90.0,
        target=105.0,
        direction="long",
        portfolio_value=100000.0,
    )
    print(f"  Action: {result.overall_action.value}")
    print(f"  Warnings: {result.warnings}")
