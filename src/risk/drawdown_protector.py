#!/usr/bin/env python3
"""
Drawdown Protection System
==========================
Protects portfolio from excessive drawdowns with circuit breakers.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class AlertLevel(Enum):
    """Alert severity levels."""

    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"
    EMERGENCY = "emergency"


class TradingState(Enum):
    """Trading state."""

    NORMAL = "normal"  # Full trading allowed
    CAUTIOUS = "cautious"  # Reduced position sizes
    RESTRICTED = "restricted"  # Only closing trades allowed
    HALTED = "halted"  # No trading allowed


@dataclass
class DrawdownAlert:
    """Alert for drawdown conditions."""

    level: AlertLevel
    message: str
    current_drawdown: float
    threshold: float
    timestamp: datetime
    action_required: str


@dataclass
class DrawdownLevel:
    """Drawdown threshold configuration."""

    pct: float
    level: AlertLevel
    state: TradingState
    size_multiplier: float
    action: str


class DrawdownProtector:
    """
    Protects portfolio from excessive drawdowns.

    Features:
    - Multi-level drawdown thresholds
    - Automatic trading restrictions
    - Recovery tracking
    - Alert notifications
    """

    DEFAULT_LEVELS = [
        DrawdownLevel(
            2.0, AlertLevel.INFO, TradingState.NORMAL, 1.0, "Monitor closely"
        ),
        DrawdownLevel(
            3.5,
            AlertLevel.WARNING,
            TradingState.CAUTIOUS,
            0.75,
            "Reduce new positions by 25%",
        ),
        DrawdownLevel(
            5.0,
            AlertLevel.CRITICAL,
            TradingState.RESTRICTED,
            0.5,
            "Close only - no new positions",
        ),
        DrawdownLevel(
            7.5,
            AlertLevel.EMERGENCY,
            TradingState.HALTED,
            0.0,
            "Stop all trading immediately",
        ),
    ]

    def __init__(
        self,
        initial_capital: float = 100000.0,
        levels: Optional[List[DrawdownLevel]] = None,
        cooldown_period: timedelta = timedelta(hours=24),
        recovery_threshold: float = 0.5,
    ):
        """
        Initialize the protector.

        Args:
            initial_capital: Starting capital
            levels: Custom drawdown levels (or use defaults)
            cooldown_period: Time before allowing trading after halt
            recovery_threshold: % of drawdown that must be recovered before resuming
        """
        self.initial_capital = initial_capital
        self.levels = sorted(levels or self.DEFAULT_LEVELS, key=lambda x: x.pct)
        self.cooldown_period = cooldown_period
        self.recovery_threshold = recovery_threshold

        # Tracking
        self.high_water_mark = initial_capital
        self.current_value = initial_capital
        self.current_state = TradingState.NORMAL
        self.last_halt_time: Optional[datetime] = None
        self.drawdown_at_halt: float = 0.0

        # History
        self.alerts: List[DrawdownAlert] = []
        self.state_changes: List[Tuple[datetime, TradingState, float]] = []

        # Callbacks
        self._on_alert: Optional[Callable[[DrawdownAlert], None]] = None
        self._on_state_change: Optional[
            Callable[[TradingState, TradingState], None]
        ] = None

    def set_callbacks(
        self,
        on_alert: Optional[Callable[[DrawdownAlert], None]] = None,
        on_state_change: Optional[Callable[[TradingState, TradingState], None]] = None,
    ) -> None:
        """Set callback functions for alerts and state changes."""
        self._on_alert = on_alert
        self._on_state_change = on_state_change

    @property
    def current_drawdown(self) -> float:
        """Current drawdown from high water mark as percentage."""
        if self.high_water_mark <= 0:
            return 0.0
        return (
            (self.high_water_mark - self.current_value) / self.high_water_mark
        ) * 100

    @property
    def max_drawdown(self) -> float:
        """Maximum drawdown recorded."""
        if not self.state_changes:
            return self.current_drawdown
        return max(dd for _, _, dd in self.state_changes)

    def update(self, portfolio_value: float) -> Optional[DrawdownAlert]:
        """
        Update portfolio value and check drawdown levels.

        Args:
            portfolio_value: Current portfolio value

        Returns:
            Alert if threshold crossed, None otherwise
        """
        self.current_value = portfolio_value

        # Update high water mark
        if portfolio_value > self.high_water_mark:
            old_hwm = self.high_water_mark
            self.high_water_mark = portfolio_value
            # Check for recovery from halt - reaching new high means full recovery
            if self.current_state == TradingState.HALTED:
                self._transition_state(TradingState.NORMAL)
                return self._create_alert(
                    AlertLevel.INFO,
                    f"Portfolio recovered to new high of ${portfolio_value:.2f} (was ${old_hwm:.2f})",
                    0.0,
                    0.0,
                    "Resume normal trading",
                )

        drawdown = self.current_drawdown

        # Find appropriate level
        new_state = TradingState.NORMAL
        for level in self.levels:
            if drawdown >= level.pct:
                new_state = level.state

        # Check for state change
        if new_state != self.current_state:
            self._transition_state(new_state)

            # Find the level for alert
            level = next(
                (lvl for lvl in self.levels if lvl.state == new_state), self.levels[0]
            )

            alert = self._create_alert(
                level.level,
                f"Drawdown {drawdown:.2f}% - {level.action}",
                drawdown,
                level.pct,
                level.action,
            )

            if new_state == TradingState.HALTED:
                self.last_halt_time = datetime.now()
                self.drawdown_at_halt = drawdown

            return alert

        return None

    def _transition_state(self, new_state: TradingState) -> None:
        """Transition to a new trading state."""
        old_state = self.current_state
        self.current_state = new_state
        self.state_changes.append((datetime.now(), new_state, self.current_drawdown))

        logger.info(f"Trading state changed: {old_state.value} -> {new_state.value}")

        if self._on_state_change:
            self._on_state_change(old_state, new_state)

    def _create_alert(
        self,
        level: AlertLevel,
        message: str,
        current_dd: float,
        threshold: float,
        action: str,
    ) -> DrawdownAlert:
        """Create and record an alert."""
        alert = DrawdownAlert(
            level=level,
            message=message,
            current_drawdown=current_dd,
            threshold=threshold,
            timestamp=datetime.now(),
            action_required=action,
        )
        self.alerts.append(alert)

        if self._on_alert:
            self._on_alert(alert)

        return alert

    def can_trade(self) -> Tuple[bool, str, float]:
        """
        Check if trading is allowed.

        Returns:
            Tuple of (can_trade, reason, size_multiplier)
        """
        # Check cooldown period
        if self.current_state == TradingState.HALTED and self.last_halt_time:
            time_since_halt = datetime.now() - self.last_halt_time
            if time_since_halt < self.cooldown_period:
                remaining = self.cooldown_period - time_since_halt
                return False, f"Trading halted. Resume in {remaining}", 0.0

        # Get current level
        for level in reversed(self.levels):
            if self.current_drawdown >= level.pct:
                if level.state == TradingState.HALTED:
                    return False, "Trading halted due to drawdown", 0.0
                elif level.state == TradingState.RESTRICTED:
                    return False, "Only closing trades allowed", 0.0
                else:
                    return True, level.action, level.size_multiplier

        return True, "Normal trading conditions", 1.0

    def get_position_size_multiplier(self) -> float:
        """Get position size multiplier based on current state."""
        for level in reversed(self.levels):
            if self.current_drawdown >= level.pct:
                return level.size_multiplier
        return 1.0

    def get_status(self) -> Dict[str, Any]:
        """Get current protection status."""
        can_trade, reason, multiplier = self.can_trade()

        return {
            "current_value": self.current_value,
            "high_water_mark": self.high_water_mark,
            "current_drawdown": self.current_drawdown,
            "max_drawdown": self.max_drawdown,
            "state": self.current_state.value,
            "can_trade": can_trade,
            "reason": reason,
            "size_multiplier": multiplier,
            "alerts_count": len(self.alerts),
            "last_alert": self.alerts[-1].message if self.alerts else None,
        }

    def get_recovery_info(self) -> Dict[str, Any]:
        """Get recovery information if in drawdown."""
        if self.current_drawdown == 0:
            return {"in_drawdown": False, "message": "At high water mark"}

        amount_down = self.high_water_mark - self.current_value
        pct_needed = (
            amount_down / self.current_value
        ) * 100  # % gain needed to recover

        return {
            "in_drawdown": True,
            "current_drawdown": self.current_drawdown,
            "amount_to_recover": amount_down,
            "gain_needed_pct": pct_needed,
            "high_water_mark": self.high_water_mark,
            "message": f"Need {pct_needed:.2f}% gain (${amount_down:.2f}) to reach new highs",
        }

    def reset(self, new_capital: Optional[float] = None) -> None:
        """Reset the protector state."""
        if new_capital:
            self.initial_capital = new_capital
        self.high_water_mark = self.initial_capital
        self.current_value = self.initial_capital
        self.current_state = TradingState.NORMAL
        self.last_halt_time = None
        self.drawdown_at_halt = 0.0
        self.alerts = []
        self.state_changes = []


class ConsecutiveLossProtector:
    """
    Protects against consecutive losing trades.
    """

    def __init__(
        self,
        max_consecutive_losses: int = 3,
        cooldown_period: timedelta = None,  # H3-RSK FIX: Default from config
        size_reduction_per_loss: float = 0.25,
    ):
        """
        Initialize the protector.

        Args:
            max_consecutive_losses: Number of losses before pause
            cooldown_period: How long to pause after hitting limit (default: from config, 30 min)
            size_reduction_per_loss: Reduce size by this much per consecutive loss
        """
        # H3-RSK FIX: Use config value for cooldown (30 min default) instead of hardcoded 4 hours
        if cooldown_period is None:
            from src.config import get_config

            _cfg = get_config()
            cooldown_minutes = _cfg._raw.get("cooldown", {}).get("pause_minutes", 30)
            cooldown_period = timedelta(minutes=cooldown_minutes)
        self.max_consecutive_losses = max_consecutive_losses
        self.cooldown_period = cooldown_period
        self.size_reduction_per_loss = size_reduction_per_loss

        self.consecutive_losses = 0
        self.consecutive_wins = 0
        self.last_pause_time: Optional[datetime] = None
        self.total_pauses = 0

    def record_trade(self, is_winner: bool) -> Tuple[bool, str, float]:
        """
        Record a trade result.

        Args:
            is_winner: Whether the trade was profitable

        Returns:
            Tuple of (can_continue_trading, message, size_multiplier)
        """
        if is_winner:
            self.consecutive_wins += 1
            self.consecutive_losses = 0
            return True, f"Winner! Streak: {self.consecutive_wins}", 1.0
        else:
            self.consecutive_losses += 1
            self.consecutive_wins = 0

            if self.consecutive_losses >= self.max_consecutive_losses:
                self.last_pause_time = datetime.now()
                self.total_pauses += 1
                return (
                    False,
                    f"{self.consecutive_losses} consecutive losses - PAUSE",
                    0.0,
                )

            # Reduce size
            multiplier = 1.0 - (self.consecutive_losses * self.size_reduction_per_loss)
            return (
                True,
                f"Loss {self.consecutive_losses}/{self.max_consecutive_losses}",
                max(0.25, multiplier),
            )

    def can_trade(self) -> Tuple[bool, str]:
        """Check if trading is allowed."""
        if self.consecutive_losses >= self.max_consecutive_losses:
            if self.last_pause_time:
                elapsed = datetime.now() - self.last_pause_time
                if elapsed < self.cooldown_period:
                    remaining = self.cooldown_period - elapsed
                    return (
                        False,
                        f"Paused for {self.consecutive_losses} consecutive losses. Resume in {remaining}",
                    )

            # Reset after cooldown
            self.consecutive_losses = 0
            return True, "Cooldown complete, trading resumed"

        return True, "Trading allowed"

    def reset(self) -> None:
        """Reset streak counters."""
        self.consecutive_losses = 0
        self.consecutive_wins = 0


if __name__ == "__main__":
    print("Drawdown Protection Test")
    print("=" * 50)

    protector = DrawdownProtector(initial_capital=100000.0)

    # Simulate declining portfolio
    print("\nSimulating portfolio decline...")
    values = [100000, 98500, 97000, 96000, 95000, 93500, 92000]

    for value in values:
        alert = protector.update(value)
        status = protector.get_status()
        print(
            f"  Value: ${value:,.0f} | DD: {status['current_drawdown']:.2f}% | "
            f"State: {status['state']} | Can Trade: {status['can_trade']}"
        )
        if alert:
            print(f"    ALERT: {alert.message}")

    # Get recovery info
    print("\nRecovery Info:")
    recovery = protector.get_recovery_info()
    print(f"  {recovery['message']}")

    # Test consecutive loss protector
    print("\nConsecutive Loss Protector Test")
    print("-" * 50)

    loss_protector = ConsecutiveLossProtector(max_consecutive_losses=3)

    results = [False, False, True, False, False, False]  # 3 consecutive losses
    for is_win in results:
        can_continue, msg, mult = loss_protector.record_trade(is_win)
        result = "WIN" if is_win else "LOSS"
        print(f"  {result}: {msg} (size mult: {mult:.2f})")
