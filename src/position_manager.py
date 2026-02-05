"""
Position Manager
================
Automated position monitoring with stop-loss and take-profit management.

Based on Claude_Prophet's approach:
- Stop loss: -15% or thesis break
- Take profit: +25-50% aggressively
- Trailing stop: Activate at +5%
- Daily loss limit: -5% halts trading
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

logger = logging.getLogger(__name__)


class PositionSide(Enum):
    LONG = "LONG"
    SHORT = "SHORT"


class ExitReason(Enum):
    STOP_LOSS = "stop_loss"
    TAKE_PROFIT = "take_profit"
    TRAILING_STOP = "trailing_stop"
    THESIS_BREAK = "thesis_break"
    TIME_STOP = "time_stop"
    MANUAL = "manual"
    DAILY_LOSS_LIMIT = "daily_loss_limit"


@dataclass
class ManagedPosition:
    """A position managed by the Position Manager"""

    symbol: str
    side: PositionSide
    quantity: int
    entry_price: float
    entry_time: datetime
    stop_loss_price: float
    take_profit_price: float
    trailing_stop_pct: float = 0.0
    trailing_stop_activated: bool = False
    highest_price: float = 0.0  # For trailing stop
    lowest_price: float = float("inf")  # For short trailing stop
    trade_id: int | None = None
    thesis: str = ""
    current_price: float = 0.0
    last_update: datetime = field(default_factory=datetime.now)

    @property
    def unrealized_pnl(self) -> float:
        """Calculate unrealized P&L"""
        if self.side == PositionSide.LONG:
            return (self.current_price - self.entry_price) * self.quantity
        else:
            return (self.entry_price - self.current_price) * self.quantity

    @property
    def unrealized_pnl_pct(self) -> float:
        """Calculate unrealized P&L percentage"""
        if self.entry_price == 0:
            return 0
        if self.side == PositionSide.LONG:
            return (self.current_price - self.entry_price) / self.entry_price * 100
        else:
            return (self.entry_price - self.current_price) / self.entry_price * 100

    @property
    def position_value(self) -> float:
        """Current position value"""
        return self.current_price * self.quantity

    @property
    def age_minutes(self) -> int:
        """Position age in minutes"""
        return int((datetime.now() - self.entry_time).total_seconds() / 60)

    def should_exit(self) -> tuple[bool, ExitReason | None]:
        """Check if position should be exited"""

        # Stop loss check
        if self.side == PositionSide.LONG:
            if self.current_price <= self.stop_loss_price:
                return True, ExitReason.STOP_LOSS
        else:
            if self.current_price >= self.stop_loss_price:
                return True, ExitReason.STOP_LOSS

        # Take profit check
        if self.side == PositionSide.LONG:
            if self.current_price >= self.take_profit_price:
                return True, ExitReason.TAKE_PROFIT
        else:
            if self.current_price <= self.take_profit_price:
                return True, ExitReason.TAKE_PROFIT

        # Trailing stop check
        if self.trailing_stop_activated and self.trailing_stop_pct > 0:
            if self.side == PositionSide.LONG:
                trail_price = self.highest_price * (1 - self.trailing_stop_pct)
                if self.current_price <= trail_price:
                    return True, ExitReason.TRAILING_STOP
            else:
                trail_price = self.lowest_price * (1 + self.trailing_stop_pct)
                if self.current_price >= trail_price:
                    return True, ExitReason.TRAILING_STOP

        return False, None

    def update_price(self, price: float):
        """Update current price and trailing stop levels"""
        self.current_price = price
        self.last_update = datetime.now()

        # Update highest/lowest for trailing stop
        if self.side == PositionSide.LONG:
            if price > self.highest_price:
                self.highest_price = price
                # Check if trailing stop should activate
                if not self.trailing_stop_activated and self.entry_price > 0:
                    gain_pct = (price - self.entry_price) / self.entry_price
                    if gain_pct >= 0.05:  # 5% gain triggers trailing stop
                        self.trailing_stop_activated = True
                        logger.info(
                            f"{self.symbol}: Trailing stop activated at +{gain_pct*100:.1f}%"
                        )
        else:
            if price < self.lowest_price:
                self.lowest_price = price
                if not self.trailing_stop_activated and self.entry_price > 0:
                    gain_pct = (self.entry_price - price) / self.entry_price
                    if gain_pct >= 0.05:
                        self.trailing_stop_activated = True
                        logger.info(
                            f"{self.symbol}: Trailing stop activated at +{gain_pct*100:.1f}%"
                        )

    def to_dict(self) -> dict:
        """Convert to dict for API response"""
        return {
            "symbol": self.symbol,
            "side": self.side.value,
            "qty": self.quantity,
            "entry": round(self.entry_price, 2),
            "current": round(self.current_price, 2),
            "pnl": round(self.unrealized_pnl, 2),
            "pnl_pct": round(self.unrealized_pnl_pct, 2),
            "stop_loss": round(self.stop_loss_price, 2),
            "take_profit": round(self.take_profit_price, 2),
            "trailing_active": self.trailing_stop_activated,
            "age_min": self.age_minutes,
        }


@dataclass
class PositionManagerConfig:
    """Configuration for Position Manager"""

    check_interval_seconds: int = 30
    default_stop_loss_pct: float = 0.15  # 15%
    default_take_profit_pct: float = 0.25  # 25%
    aggressive_take_profit_pct: float = 0.50  # 50%
    trailing_stop_pct: float = 0.05  # 5%
    trailing_stop_activation_pct: float = 0.05  # Activate at 5% gain
    max_position_age_hours: int = 24
    daily_loss_limit_pct: float = 0.05  # 5%


class PositionManager:
    """
    Automated position manager with stop-loss and take-profit.

    Features:
    - Continuous monitoring of positions
    - Automatic stop-loss execution
    - Trailing stop management
    - Take-profit triggers
    - Daily loss circuit breaker
    """

    def __init__(
        self,
        config: PositionManagerConfig | None = None,
        price_fetcher: Callable | None = None,
        order_executor: Callable | None = None,
        on_exit_callback: Callable | None = None,
    ):
        """
        Initialize Position Manager.

        Args:
            config: Configuration settings
            price_fetcher: Async function to get current prices
            order_executor: Async function to execute orders
            on_exit_callback: Callback when position is exited
        """
        self.config = config or PositionManagerConfig()
        self.price_fetcher = price_fetcher
        self.order_executor = order_executor
        self.on_exit_callback = on_exit_callback

        self.positions: dict[str, ManagedPosition] = {}
        self.closed_positions: list[dict] = []
        self.daily_pnl: float = 0.0
        self.daily_loss_limit_hit: bool = False
        self.is_running: bool = False
        self._monitor_task: asyncio.Task | None = None

        # Stats
        self.total_trades: int = 0
        self.winning_trades: int = 0
        self.total_profit: float = 0.0
        self.total_loss: float = 0.0

    async def start(self):
        """Start the position monitoring loop"""
        if self.is_running:
            return

        self.is_running = True
        self._monitor_task = asyncio.create_task(self._monitoring_loop())
        logger.info("Position Manager started")

    async def stop(self):
        """Stop the position monitoring loop"""
        self.is_running = False
        if self._monitor_task:
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass
        logger.info("Position Manager stopped")

    async def _monitoring_loop(self):
        """Main monitoring loop"""
        while self.is_running:
            try:
                await self._check_positions()
                await asyncio.sleep(self.config.check_interval_seconds)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in monitoring loop: {e}")
                await asyncio.sleep(5)

    async def _check_positions(self):
        """Check all positions for exit conditions"""
        if not self.positions:
            return

        # Check daily loss limit
        if self._check_daily_loss_limit():
            await self._close_all_positions(ExitReason.DAILY_LOSS_LIMIT)
            return

        # Update prices and check each position
        symbols = list(self.positions.keys())

        for symbol in symbols:
            if symbol not in self.positions:
                continue

            pos = self.positions[symbol]

            # Get current price
            if self.price_fetcher:
                try:
                    price = await self.price_fetcher(symbol)
                    pos.update_price(price)
                except Exception as e:
                    logger.warning(f"Error fetching price for {symbol}: {e}")
                    continue

            # Check exit conditions
            should_exit, reason = pos.should_exit()

            if should_exit and reason:
                await self._close_position(symbol, reason)

            # Check time stop
            if pos.age_minutes >= self.config.max_position_age_hours * 60:
                await self._close_position(symbol, ExitReason.TIME_STOP)

    def _check_daily_loss_limit(self) -> bool:
        """Check if daily loss limit has been hit"""
        if self.daily_loss_limit_hit:
            return True

        # Calculate total portfolio value
        # Use config default if actual portfolio value not available
        from src.config import get_config

        config = get_config()
        # FIX: Use config.default_initial_capital property
        portfolio_value = (
            config.default_initial_capital
            if config.default_initial_capital > 0
            else 10000
        )

        daily_loss_pct = (
            abs(self.daily_pnl) / portfolio_value
            if self.daily_pnl < 0 and portfolio_value > 0
            else 0
        )

        if daily_loss_pct >= self.config.daily_loss_limit_pct:
            self.daily_loss_limit_hit = True
            logger.warning(f"DAILY LOSS LIMIT HIT: {daily_loss_pct*100:.2f}%")
            return True

        return False

    async def _close_position(self, symbol: str, reason: ExitReason):
        """Close a position with given reason"""
        if symbol not in self.positions:
            return

        pos = self.positions[symbol]
        pnl = pos.unrealized_pnl

        logger.info(
            f"Closing {symbol} - Reason: {reason.value}, "
            f"PnL: ${pnl:.2f} ({pos.unrealized_pnl_pct:.2f}%)"
        )

        # Execute close order
        if self.order_executor:
            try:
                action = "SELL" if pos.side == PositionSide.LONG else "COVER"
                await self.order_executor(
                    symbol, action, pos.quantity, pos.current_price
                )
            except Exception as e:
                logger.error(f"Error executing close order for {symbol}: {e}")
                return

        # Update stats
        self.total_trades += 1
        self.daily_pnl += pnl

        if pnl > 0:
            self.winning_trades += 1
            self.total_profit += pnl
        else:
            self.total_loss += abs(pnl)

        # Record closed position
        closed_record = {
            "symbol": symbol,
            "side": pos.side.value,
            "entry_price": pos.entry_price,
            "exit_price": pos.current_price,
            "quantity": pos.quantity,
            "pnl": pnl,
            "pnl_pct": pos.unrealized_pnl_pct,
            "exit_reason": reason.value,
            "entry_time": pos.entry_time.isoformat(),
            "exit_time": datetime.now().isoformat(),
            "age_minutes": pos.age_minutes,
            "trade_id": pos.trade_id,
        }
        self.closed_positions.append(closed_record)

        # Callback
        if self.on_exit_callback:
            try:
                await self.on_exit_callback(closed_record)
            except Exception as e:
                logger.error(f"Error in exit callback: {e}")

        # Remove from active positions
        del self.positions[symbol]

    async def _close_all_positions(self, reason: ExitReason):
        """Close all positions (circuit breaker)"""
        symbols = list(self.positions.keys())
        for symbol in symbols:
            await self._close_position(symbol, reason)

    def add_position(
        self,
        symbol: str,
        side: str,
        quantity: int,
        entry_price: float,
        stop_loss_pct: float | None = None,
        take_profit_pct: float | None = None,
        trailing_stop_pct: float | None = None,
        thesis: str = "",
        trade_id: int | None = None,
    ) -> ManagedPosition:
        """
        Add a position to be managed.

        Args:
            symbol: Stock symbol
            side: LONG or SHORT
            quantity: Number of shares
            entry_price: Entry price
            stop_loss_pct: Stop loss percentage (optional)
            take_profit_pct: Take profit percentage (optional)
            trailing_stop_pct: Trailing stop percentage (optional)
            thesis: Trade thesis for reference
            trade_id: Trade ID from memory system

        Returns:
            ManagedPosition object
        """
        stop_loss_pct = stop_loss_pct or self.config.default_stop_loss_pct
        take_profit_pct = take_profit_pct or self.config.default_take_profit_pct
        trailing_stop_pct = trailing_stop_pct or self.config.trailing_stop_pct

        pos_side = PositionSide(side)

        # Calculate stop loss and take profit prices
        if pos_side == PositionSide.LONG:
            stop_loss_price = entry_price * (1 - stop_loss_pct)
            take_profit_price = entry_price * (1 + take_profit_pct)
        else:
            stop_loss_price = entry_price * (1 + stop_loss_pct)
            take_profit_price = entry_price * (1 - take_profit_pct)

        position = ManagedPosition(
            symbol=symbol,
            side=pos_side,
            quantity=quantity,
            entry_price=entry_price,
            entry_time=datetime.now(),
            stop_loss_price=stop_loss_price,
            take_profit_price=take_profit_price,
            trailing_stop_pct=trailing_stop_pct,
            highest_price=entry_price,
            lowest_price=entry_price,
            current_price=entry_price,
            trade_id=trade_id,
            thesis=thesis,
        )

        self.positions[symbol] = position
        logger.info(
            f"Added managed position: {symbol} {side} {quantity}@{entry_price:.2f} "
            f"SL: {stop_loss_price:.2f} TP: {take_profit_price:.2f}"
        )

        return position

    def remove_position(self, symbol: str):
        """Remove a position without closing (manual management)"""
        if symbol in self.positions:
            del self.positions[symbol]
            logger.info(f"Removed {symbol} from position manager")

    def update_stop_loss(self, symbol: str, new_stop_price: float):
        """Update stop loss for a position"""
        if symbol in self.positions:
            self.positions[symbol].stop_loss_price = new_stop_price
            logger.info(f"Updated {symbol} stop loss to {new_stop_price:.2f}")

    def update_take_profit(self, symbol: str, new_tp_price: float):
        """Update take profit for a position"""
        if symbol in self.positions:
            self.positions[symbol].take_profit_price = new_tp_price
            logger.info(f"Updated {symbol} take profit to {new_tp_price:.2f}")

    def get_status(self) -> dict:
        """Get position manager status"""
        win_rate = (
            self.winning_trades / self.total_trades * 100
            if self.total_trades > 0
            else 0
        )
        profit_factor = (
            self.total_profit / self.total_loss if self.total_loss > 0 else float("inf")
        )

        return {
            "is_running": self.is_running,
            "active_positions": len(self.positions),
            "daily_pnl": round(self.daily_pnl, 2),
            "daily_loss_limit_hit": self.daily_loss_limit_hit,
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "win_rate": round(win_rate, 1),
            "profit_factor": round(profit_factor, 2)
            if profit_factor != float("inf")
            else None,
            "positions": [pos.to_dict() for pos in self.positions.values()],
        }

    def reset_daily_stats(self):
        """Reset daily statistics (call at market open)"""
        self.daily_pnl = 0.0
        self.daily_loss_limit_hit = False
        self.closed_positions = []
        logger.info("Daily stats reset")
