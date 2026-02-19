"""
Trailing Stop Manager
=====================
Manages dynamic trailing stops for open positions to protect profits.

Features:
- Multiple trailing methods (ATR, percentage, Chandelier, support-based)
- Breakeven protection after threshold gain
- Profit lock-in at key levels
- Position tracking and stop recommendations

Usage:
    from src.stops import TrailingStopManager, StopMethod

    manager = TrailingStopManager()

    # Register a new position
    manager.register_position(
        symbol="AAPL",
        entry_price=180.0,
        initial_stop=172.0,
        direction="LONG",
        atr=2.5
    )

    # Update stops based on new price
    update = manager.update_stop("AAPL", current_price=190.0, current_high=192.0)
    print(f"New stop: ${update.new_stop}, Reason: {update.reason}")
"""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple


class StopMethod(Enum):
    """Trailing stop methods."""

    FIXED_PCT = "fixed_pct"  # Trail by fixed percentage
    ATR_BASED = "atr_based"  # Trail by ATR multiple
    CHANDELIER = "chandelier"  # Chandelier Exit (highest high - ATR)
    PARABOLIC = "parabolic"  # Parabolic SAR-style acceleration
    SUPPORT_BASED = "support_based"  # Trail to support levels
    HYBRID = "hybrid"  # Combination approach


class StopAction(Enum):
    """Recommended action for stop update."""

    HOLD = "hold"  # Keep current stop
    TIGHTEN = "tighten"  # Move stop closer (more risk)
    TRAIL = "trail"  # Normal trailing update
    BREAKEVEN = "breakeven"  # Move stop to entry
    LOCK_PROFIT = "lock_profit"  # Lock in profit level
    EXIT = "exit"  # Stop triggered, exit now


@dataclass
class PositionStop:
    """Stop tracking for a single position."""

    symbol: str
    direction: str  # LONG or SHORT
    entry_price: float
    initial_stop: float
    current_stop: float
    highest_price: float  # Since entry (for longs)
    lowest_price: float  # Since entry (for shorts)
    entry_time: datetime
    atr: float
    method: StopMethod = StopMethod.ATR_BASED

    # Profit tracking
    is_breakeven: bool = False
    profit_locked_at: Optional[float] = None
    max_unrealized_pnl_pct: float = 0.0

    # Method-specific parameters
    trail_pct: float = 0.02  # For fixed percentage
    atr_multiplier: float = 2.0  # For ATR-based
    acceleration: float = 0.02  # For parabolic
    max_acceleration: float = 0.20  # For parabolic

    def current_pnl_pct(self, current_price: float) -> float:
        """Calculate current unrealized P&L percentage."""
        if self.direction == "LONG":
            return (current_price - self.entry_price) / self.entry_price * 100
        else:
            return (self.entry_price - current_price) / self.entry_price * 100

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "direction": self.direction,
            "entry_price": round(self.entry_price, 2),
            "current_stop": round(self.current_stop, 2),
            "initial_stop": round(self.initial_stop, 2),
            "is_breakeven": self.is_breakeven,
            "profit_locked_at": round(self.profit_locked_at, 2)
            if self.profit_locked_at
            else None,
            "max_gain_pct": round(self.max_unrealized_pnl_pct, 2),
            "method": self.method.value,
        }


@dataclass
class StopUpdate:
    """Result of a stop update check."""

    symbol: str
    action: StopAction
    old_stop: float
    new_stop: float
    reason: str
    current_pnl_pct: float
    stop_distance_pct: float

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "action": self.action.value,
            "old_stop": round(self.old_stop, 2),
            "new_stop": round(self.new_stop, 2),
            "reason": self.reason,
            "current_pnl_pct": round(self.current_pnl_pct, 2),
            "stop_distance_pct": round(self.stop_distance_pct, 2),
        }


class TrailingStopManager:
    """
    Manages trailing stops for all open positions.

    Supports multiple trailing methods:
    1. Fixed Percentage - Simple X% trail from high/low
    2. ATR-Based - Trail by N * ATR from high/low
    3. Chandelier - Classic Chandelier Exit (22-period high - 3*ATR)
    4. Parabolic - SAR-style acceleration on new highs
    5. Support-Based - Trail to support levels
    6. Hybrid - Combination approach
    """

    def __init__(
        self,
        default_method: StopMethod = StopMethod.ATR_BASED,
        breakeven_threshold_pct: float = 3.0,
        profit_lock_threshold_pct: float = 5.0,
        profit_lock_amount_pct: float = 50.0,
        atr_multiplier: float = 2.0,
        trail_pct: float = 2.0,
    ):
        """
        Initialize trailing stop manager.

        Args:
            default_method: Default trailing method
            breakeven_threshold_pct: Move to breakeven at this % gain
            profit_lock_threshold_pct: Lock profits at this % gain
            profit_lock_amount_pct: Lock this % of profit (e.g., 50% = lock half)
            atr_multiplier: ATR multiplier for ATR-based stops
            trail_pct: Trail percentage for fixed percentage method
        """
        self.default_method = default_method
        self.breakeven_threshold_pct = breakeven_threshold_pct
        self.profit_lock_threshold_pct = profit_lock_threshold_pct
        self.profit_lock_amount_pct = profit_lock_amount_pct
        self.atr_multiplier = atr_multiplier
        self.trail_pct = trail_pct / 100  # Convert to decimal

        # Active positions
        self.positions: Dict[str, PositionStop] = {}

        # History
        self.stop_history: Dict[str, List[StopUpdate]] = {}

    def register_position(
        self,
        symbol: str,
        entry_price: float,
        initial_stop: float,
        direction: str,
        atr: float,
        method: Optional[StopMethod] = None,
    ) -> PositionStop:
        """
        Register a new position for stop tracking.

        Args:
            symbol: Stock symbol
            entry_price: Entry price of position
            initial_stop: Initial stop loss price
            direction: LONG or SHORT
            atr: Current ATR value
            method: Trailing method (uses default if not specified)

        Returns:
            PositionStop object
        """
        symbol = symbol.upper()
        direction = direction.upper()

        position = PositionStop(
            symbol=symbol,
            direction=direction,
            entry_price=entry_price,
            initial_stop=initial_stop,
            current_stop=initial_stop,
            highest_price=entry_price,
            lowest_price=entry_price,
            entry_time=datetime.now(),
            atr=atr,
            method=method or self.default_method,
            atr_multiplier=self.atr_multiplier,
            trail_pct=self.trail_pct,
        )

        self.positions[symbol] = position
        self.stop_history[symbol] = []

        return position

    def update_stop(
        self,
        symbol: str,
        current_price: float,
        current_high: Optional[float] = None,
        current_low: Optional[float] = None,
        new_atr: Optional[float] = None,
        support_level: Optional[float] = None,
    ) -> StopUpdate:
        """
        Update trailing stop for a position.

        Args:
            symbol: Stock symbol
            current_price: Current market price
            current_high: Session high (optional, uses current_price if not provided)
            current_low: Session low (optional, uses current_price if not provided)
            new_atr: Updated ATR (optional)
            support_level: Nearest support level for support-based trailing

        Returns:
            StopUpdate with action and new stop level
        """
        symbol = symbol.upper()

        if symbol not in self.positions:
            return StopUpdate(
                symbol=symbol,
                action=StopAction.HOLD,
                old_stop=0,
                new_stop=0,
                reason="Position not found",
                current_pnl_pct=0,
                stop_distance_pct=0,
            )

        position = self.positions[symbol]

        # Update ATR if provided
        if new_atr is not None:
            position.atr = new_atr

        # Use current price if high/low not provided
        if current_high is None:
            current_high = current_price
        if current_low is None:
            current_low = current_price

        # Update price extremes
        if position.direction == "LONG":
            if current_high > position.highest_price:
                position.highest_price = current_high
            if current_low < position.lowest_price:
                position.lowest_price = current_low
        else:
            if current_low < position.lowest_price:
                position.lowest_price = current_low
            if current_high > position.highest_price:
                position.highest_price = current_high

        # Calculate current P&L
        current_pnl_pct = position.current_pnl_pct(current_price)

        # Update max unrealized P&L
        if current_pnl_pct > position.max_unrealized_pnl_pct:
            position.max_unrealized_pnl_pct = current_pnl_pct

        # Check if stop is triggered
        if self._is_stop_triggered(position, current_price):
            return StopUpdate(
                symbol=symbol,
                action=StopAction.EXIT,
                old_stop=position.current_stop,
                new_stop=position.current_stop,
                reason=f"STOP TRIGGERED! Price ${current_price:.2f} hit stop ${position.current_stop:.2f}",
                current_pnl_pct=current_pnl_pct,
                stop_distance_pct=0,
            )

        old_stop = position.current_stop
        new_stop = old_stop
        action = StopAction.HOLD
        reason = "No change"

        # Check breakeven threshold
        if (
            not position.is_breakeven
            and current_pnl_pct >= self.breakeven_threshold_pct
        ):
            # Move to breakeven
            position.is_breakeven = True
            new_stop = position.entry_price

            # Only update if it's an improvement
            if self._is_better_stop(position.direction, new_stop, old_stop):
                action = StopAction.BREAKEVEN
                reason = f"Moved to breakeven at {self.breakeven_threshold_pct}% gain"

        # Check profit lock threshold
        if (
            position.profit_locked_at is None
            and current_pnl_pct >= self.profit_lock_threshold_pct
        ):
            # Lock in partial profit
            profit = (
                current_price - position.entry_price
                if position.direction == "LONG"
                else position.entry_price - current_price
            )
            lock_amount = profit * (self.profit_lock_amount_pct / 100)

            if position.direction == "LONG":
                profit_lock_stop = position.entry_price + lock_amount
            else:
                profit_lock_stop = position.entry_price - lock_amount

            if self._is_better_stop(position.direction, profit_lock_stop, new_stop):
                position.profit_locked_at = profit_lock_stop
                new_stop = profit_lock_stop
                action = StopAction.LOCK_PROFIT
                reason = f"Locked {self.profit_lock_amount_pct}% of profit at {current_pnl_pct:.1f}% gain"

        # Apply trailing method
        if action == StopAction.HOLD:
            method_stop, method_reason = self._calculate_trailing_stop(
                position, current_price, current_high, current_low, support_level
            )

            if method_stop is not None and self._is_better_stop(
                position.direction, method_stop, old_stop
            ):
                new_stop = method_stop
                action = StopAction.TRAIL
                reason = method_reason

        # Update position
        if new_stop != old_stop:
            position.current_stop = new_stop

        # Calculate stop distance
        if position.direction == "LONG":
            stop_distance_pct = (current_price - new_stop) / current_price * 100
        else:
            stop_distance_pct = (new_stop - current_price) / current_price * 100

        update = StopUpdate(
            symbol=symbol,
            action=action,
            old_stop=old_stop,
            new_stop=new_stop,
            reason=reason,
            current_pnl_pct=current_pnl_pct,
            stop_distance_pct=stop_distance_pct,
        )

        # Save to history
        self.stop_history[symbol].append(update)

        return update

    def _is_stop_triggered(self, position: PositionStop, current_price: float) -> bool:
        """Check if stop has been triggered."""
        if position.direction == "LONG":
            return current_price <= position.current_stop
        else:
            return current_price >= position.current_stop

    def _is_better_stop(self, direction: str, new_stop: float, old_stop: float) -> bool:
        """Check if new stop is better (tighter but still valid)."""
        if direction == "LONG":
            return new_stop > old_stop
        else:
            return new_stop < old_stop

    def _calculate_trailing_stop(
        self,
        position: PositionStop,
        current_price: float,
        current_high: float,
        current_low: float,
        support_level: Optional[float] = None,
    ) -> Tuple[Optional[float], str]:
        """Calculate trailing stop based on method."""

        method = position.method

        if method == StopMethod.FIXED_PCT:
            return self._fixed_pct_trail(position, current_high, current_low)

        elif method == StopMethod.ATR_BASED:
            return self._atr_trail(position, current_high, current_low)

        elif method == StopMethod.CHANDELIER:
            return self._chandelier_trail(position)

        elif method == StopMethod.PARABOLIC:
            return self._parabolic_trail(position, current_high, current_low)

        elif method == StopMethod.SUPPORT_BASED:
            return self._support_trail(position, support_level)

        elif method == StopMethod.HYBRID:
            return self._hybrid_trail(
                position, current_high, current_low, support_level
            )

        return None, "Unknown method"

    def _fixed_pct_trail(
        self, position: PositionStop, current_high: float, current_low: float
    ) -> Tuple[float, str]:
        """Fixed percentage trailing stop."""
        if position.direction == "LONG":
            new_stop = position.highest_price * (1 - position.trail_pct)
            return (
                new_stop,
                f"Fixed {position.trail_pct*100:.1f}% trail from high ${position.highest_price:.2f}",
            )
        else:
            new_stop = position.lowest_price * (1 + position.trail_pct)
            return (
                new_stop,
                f"Fixed {position.trail_pct*100:.1f}% trail from low ${position.lowest_price:.2f}",
            )

    def _atr_trail(
        self, position: PositionStop, current_high: float, current_low: float
    ) -> Tuple[Optional[float], str]:
        """ATR-based trailing stop.

        HIGH-8 FIX (2026-01-20): Added ATR <= 0 guard to prevent immediate exits.
        If ATR is zero, the stop would equal the highest/lowest price, causing exit.

        Returns:
            Tuple of (new_stop, reason). Returns (None, reason) if ATR is invalid.
        """
        # HIGH-8 FIX: Validate ATR is positive to prevent immediate exits
        if position.atr is None or position.atr <= 0:
            import logging

            logging.getLogger(__name__).warning(
                f"Invalid ATR ({position.atr}) for {position.symbol}, skipping ATR trail"
            )
            return None, f"Invalid ATR ({position.atr}), cannot calculate trail"

        atr_distance = position.atr * position.atr_multiplier

        if position.direction == "LONG":
            new_stop = position.highest_price - atr_distance
            return (
                new_stop,
                f"{position.atr_multiplier}x ATR trail from high ${position.highest_price:.2f}",
            )
        else:
            new_stop = position.lowest_price + atr_distance
            return (
                new_stop,
                f"{position.atr_multiplier}x ATR trail from low ${position.lowest_price:.2f}",
            )

    def _chandelier_trail(self, position: PositionStop) -> Tuple[float, str]:
        """Chandelier Exit trailing stop."""
        # Classic: 22-period high - 3*ATR (we use highest since entry)
        chandelier_atr = 3.0
        atr_distance = position.atr * chandelier_atr

        if position.direction == "LONG":
            new_stop = position.highest_price - atr_distance
            return new_stop, "Chandelier Exit (high - 3xATR)"
        else:
            new_stop = position.lowest_price + atr_distance
            return new_stop, "Chandelier Exit (low + 3xATR)"

    def _parabolic_trail(
        self, position: PositionStop, current_high: float, current_low: float
    ) -> Tuple[float, str]:
        """Parabolic SAR-style trailing with acceleration."""
        # Increase acceleration on new extremes
        made_new_extreme = False

        if position.direction == "LONG":
            if current_high > position.highest_price:
                made_new_extreme = True
        else:
            if current_low < position.lowest_price:
                made_new_extreme = True

        if made_new_extreme:
            position.acceleration = min(
                position.acceleration + 0.02, position.max_acceleration
            )

        # Calculate SAR-style stop
        if position.direction == "LONG":
            distance = position.highest_price - position.current_stop
            move = distance * position.acceleration
            new_stop = position.current_stop + move
            return new_stop, f"Parabolic trail (accel={position.acceleration:.2f})"
        else:
            distance = position.current_stop - position.lowest_price
            move = distance * position.acceleration
            new_stop = position.current_stop - move
            return new_stop, f"Parabolic trail (accel={position.acceleration:.2f})"

    def _support_trail(
        self, position: PositionStop, support_level: Optional[float]
    ) -> Tuple[Optional[float], str]:
        """Support/resistance-based trailing stop."""
        if support_level is None:
            return None, "No support level provided"

        if position.direction == "LONG":
            # Place stop just below support
            buffer = position.atr * 0.5
            new_stop = support_level - buffer
            return new_stop, f"Trail to support ${support_level:.2f} - buffer"
        else:
            # For shorts, use resistance
            buffer = position.atr * 0.5
            new_stop = support_level + buffer
            return new_stop, f"Trail to resistance ${support_level:.2f} + buffer"

    def _hybrid_trail(
        self,
        position: PositionStop,
        current_high: float,
        current_low: float,
        support_level: Optional[float],
    ) -> Tuple[Optional[float], str]:
        """Hybrid approach: use best of ATR and support-based."""
        # Get ATR stop
        atr_stop, atr_reason = self._atr_trail(position, current_high, current_low)

        # HIGH-8 FIX: Handle case where ATR is invalid
        if atr_stop is None:
            # Fall back to support-based or return None
            if support_level is not None:
                return self._support_trail(position, support_level)
            return None, atr_reason

        # Get support stop if available
        if support_level is not None:
            support_stop, _ = self._support_trail(position, support_level)
        else:
            support_stop = None

        # Use the tighter stop that still gives room
        if support_stop is not None:
            if position.direction == "LONG":
                new_stop = max(atr_stop, support_stop)
            else:
                new_stop = min(atr_stop, support_stop)
            return new_stop, "Hybrid (best of ATR and support)"

        return atr_stop, "Hybrid (ATR-based, no support)"

    def get_position(self, symbol: str) -> Optional[PositionStop]:
        """Get position stop info."""
        return self.positions.get(symbol.upper())

    def remove_position(self, symbol: str) -> bool:
        """Remove a closed position."""
        symbol = symbol.upper()
        if symbol in self.positions:
            del self.positions[symbol]
            return True
        return False

    def get_all_stops(self) -> Dict[str, Dict]:
        """Get all current stop levels."""
        return {
            symbol: position.to_dict() for symbol, position in self.positions.items()
        }

    def get_stop_recommendations(
        self, current_prices: Dict[str, float]
    ) -> List[StopUpdate]:
        """
        Get stop recommendations for all positions.

        Args:
            current_prices: Dict of symbol -> current price

        Returns:
            List of StopUpdate recommendations
        """
        recommendations = []

        for symbol, _position in self.positions.items():
            if symbol in current_prices:
                update = self.update_stop(symbol, current_prices[symbol])
                recommendations.append(update)

        return recommendations

    def get_summary(self) -> Dict:
        """Get summary of all positions and stops."""
        positions_summary = []

        for symbol, position in self.positions.items():
            positions_summary.append(
                {
                    "symbol": symbol,
                    "direction": position.direction,
                    "entry": position.entry_price,
                    "stop": position.current_stop,
                    "is_breakeven": position.is_breakeven,
                    "max_gain_pct": round(position.max_unrealized_pnl_pct, 2),
                }
            )

        return {
            "total_positions": len(self.positions),
            "positions": positions_summary,
            "at_breakeven": sum(1 for p in self.positions.values() if p.is_breakeven),
            "profit_locked": sum(
                1 for p in self.positions.values() if p.profit_locked_at is not None
            ),
        }


def calculate_optimal_initial_stop(
    entry_price: float,
    direction: str,
    atr: float,
    support_level: Optional[float] = None,
    resistance_level: Optional[float] = None,
    max_risk_pct: float = 8.0,
) -> Tuple[float, str]:
    """
    Calculate optimal initial stop loss.

    Args:
        entry_price: Entry price
        direction: LONG or SHORT
        atr: Current ATR
        support_level: Nearest support (for longs)
        resistance_level: Nearest resistance (for shorts)
        max_risk_pct: Maximum risk percentage

    Returns:
        Tuple of (stop_price, reason)
    """
    direction = direction.upper()

    # ATR-based stop (2x ATR)
    atr_stop = (
        entry_price - (2 * atr) if direction == "LONG" else entry_price + (2 * atr)
    )

    # Max risk stop
    max_risk_stop = (
        entry_price * (1 - max_risk_pct / 100)
        if direction == "LONG"
        else entry_price * (1 + max_risk_pct / 100)
    )

    if direction == "LONG":
        if support_level and support_level < entry_price:
            # Place stop just below support
            support_stop = support_level - (atr * 0.5)

            # Use the tightest stop that respects all constraints
            if support_stop > max_risk_stop:
                return support_stop, f"Below support ${support_level:.2f}"
            elif atr_stop > max_risk_stop:
                return atr_stop, f"2x ATR (${atr:.2f})"
            else:
                return max_risk_stop, f"Max risk {max_risk_pct}%"
        else:
            if atr_stop > max_risk_stop:
                return atr_stop, f"2x ATR (${atr:.2f})"
            else:
                return max_risk_stop, f"Max risk {max_risk_pct}%"
    else:
        if resistance_level and resistance_level > entry_price:
            # Place stop just above resistance
            resistance_stop = resistance_level + (atr * 0.5)

            if resistance_stop < max_risk_stop:
                return resistance_stop, f"Above resistance ${resistance_level:.2f}"
            elif atr_stop < max_risk_stop:
                return atr_stop, f"2x ATR (${atr:.2f})"
            else:
                return max_risk_stop, f"Max risk {max_risk_pct}%"
        else:
            if atr_stop < max_risk_stop:
                return atr_stop, f"2x ATR (${atr:.2f})"
            else:
                return max_risk_stop, f"Max risk {max_risk_pct}%"
