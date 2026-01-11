#!/usr/bin/env python3
"""
Smart Execution v2.0
====================
Improved trade execution with scaling and partial profits.

Features:
- Scaled entries (50% initial, 50% on confirmation)
- Partial profit taking (50% at first target)
- Limit order placement
- Slippage estimation
- VWAP tracking
"""

from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class OrderType(Enum):
    """Order type - consistent lowercase values with analyzer.py"""
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"
    STOP_LIMIT = "stop_limit"


class ExecutionPhase(Enum):
    INITIAL = "INITIAL"       # 50% position
    SCALE_IN = "SCALE_IN"     # Additional 50%
    PARTIAL_EXIT = "PARTIAL"  # 50% profit take
    FULL_EXIT = "FULL"        # Remaining position


@dataclass
class ExecutionPlan:
    """Plan for executing a trade"""
    symbol: str
    direction: str  # 'long' or 'short'
    total_shares: int
    initial_shares: int
    scale_in_shares: int
    entry_price: float
    scale_in_price: float
    stop_loss: float
    target_1: float  # 50% exit
    target_2: float  # 100% exit
    order_type: OrderType
    max_slippage: float


@dataclass
class ExecutionState:
    """Current state of an execution"""
    symbol: str
    phase: ExecutionPhase
    filled_shares: int
    remaining_shares: int
    avg_fill_price: float
    partial_exits: int
    realized_pnl: float
    created_at: datetime


class SmartExecution:
    """
    Handles intelligent trade execution.

    Features:
    - Scale-in entries
    - Partial profit taking
    - Limit orders when possible
    - Slippage tracking
    """

    def __init__(
        self,
        initial_entry_pct: float = 0.5,
        scale_in_pullback: float = 0.5,  # 0.5% pullback for scale-in
        partial_exit_pct: float = 0.5,
        use_limits: bool = True,
        max_slippage_pct: float = 0.3,
    ):
        self.initial_entry_pct = initial_entry_pct
        self.scale_in_pullback = scale_in_pullback
        self.partial_exit_pct = partial_exit_pct
        self.use_limits = use_limits
        self.max_slippage_pct = max_slippage_pct

        self.active_executions: Dict[str, ExecutionState] = {}
        self.slippage_history: List[float] = []

    def create_execution_plan(
        self,
        symbol: str,
        direction: str,
        total_shares: int,
        current_price: float,
        stop_loss: float,
        target: float,
        atr: float = None,
    ) -> ExecutionPlan:
        """
        Create an execution plan for a trade.

        Args:
            symbol: Trading symbol
            direction: 'long' or 'short'
            total_shares: Total position size
            current_price: Current market price
            stop_loss: Stop loss price
            target: Ultimate target price
            atr: Average True Range for scaling

        Returns:
            ExecutionPlan with all details
        """
        # Calculate shares for each phase
        initial_shares = int(total_shares * self.initial_entry_pct)
        scale_in_shares = total_shares - initial_shares

        # Calculate scale-in price (slight pullback from entry)
        if direction == 'long':
            pullback_amount = current_price * (self.scale_in_pullback / 100)
            scale_in_price = current_price - pullback_amount

            # Targets
            risk = current_price - stop_loss
            target_1 = current_price + (risk * 1.5)  # 1.5R
            target_2 = target  # Full target
        else:
            pullback_amount = current_price * (self.scale_in_pullback / 100)
            scale_in_price = current_price + pullback_amount

            # Targets for short
            risk = stop_loss - current_price
            target_1 = current_price - (risk * 1.5)  # 1.5R
            target_2 = target

        # Determine order type
        order_type = OrderType.LIMIT if self.use_limits else OrderType.MARKET

        # Max slippage
        max_slippage = current_price * (self.max_slippage_pct / 100)

        return ExecutionPlan(
            symbol=symbol,
            direction=direction,
            total_shares=total_shares,
            initial_shares=initial_shares,
            scale_in_shares=scale_in_shares,
            entry_price=current_price,
            scale_in_price=scale_in_price,
            stop_loss=stop_loss,
            target_1=target_1,
            target_2=target_2,
            order_type=order_type,
            max_slippage=max_slippage
        )

    def start_execution(self, plan: ExecutionPlan) -> ExecutionState:
        """
        Start executing a plan (initial entry).

        Returns:
            ExecutionState tracking the execution
        """
        state = ExecutionState(
            symbol=plan.symbol,
            phase=ExecutionPhase.INITIAL,
            filled_shares=0,
            remaining_shares=plan.total_shares,
            avg_fill_price=0.0,
            partial_exits=0,
            realized_pnl=0.0,
            created_at=datetime.now()
        )

        self.active_executions[plan.symbol] = state
        logger.info(f"Started execution for {plan.symbol}: {plan.initial_shares} shares initial")

        return state

    def record_fill(
        self,
        symbol: str,
        shares: int,
        fill_price: float,
        expected_price: float
    ) -> Tuple[bool, str]:
        """
        Record a fill and track slippage.

        Returns:
            (success, message)
        """
        if symbol not in self.active_executions:
            return False, f"No active execution for {symbol}"

        state = self.active_executions[symbol]

        # Calculate slippage
        slippage = ((fill_price - expected_price) / expected_price) * 100
        self.slippage_history.append(abs(slippage))

        # Update average fill price
        if state.filled_shares == 0:
            state.avg_fill_price = fill_price
        else:
            total_cost = state.avg_fill_price * state.filled_shares + fill_price * shares
            state.avg_fill_price = total_cost / (state.filled_shares + shares)

        # Update shares
        state.filled_shares += shares
        state.remaining_shares -= shares

        # Update phase
        if state.phase == ExecutionPhase.INITIAL:
            state.phase = ExecutionPhase.SCALE_IN

        logger.info(f"Fill recorded: {symbol} {shares}@{fill_price:.2f} (slippage: {slippage:.2f}%)")

        return True, f"Filled {shares} at {fill_price:.2f}"

    def check_scale_in(
        self,
        symbol: str,
        current_price: float,
        plan: ExecutionPlan
    ) -> Tuple[bool, int, float]:
        """
        Check if we should scale into position.

        Returns:
            (should_scale, shares, limit_price)
        """
        if symbol not in self.active_executions:
            return False, 0, 0.0

        state = self.active_executions[symbol]

        if state.phase != ExecutionPhase.SCALE_IN:
            return False, 0, 0.0

        # Check if price hit scale-in level
        if plan.direction == 'long':
            if current_price <= plan.scale_in_price:
                return True, plan.scale_in_shares, plan.scale_in_price
        else:
            if current_price >= plan.scale_in_price:
                return True, plan.scale_in_shares, plan.scale_in_price

        return False, 0, 0.0

    def check_partial_exit(
        self,
        symbol: str,
        current_price: float,
        plan: ExecutionPlan
    ) -> Tuple[bool, int, float]:
        """
        Check if we should take partial profit.

        Returns:
            (should_exit, shares, limit_price)
        """
        if symbol not in self.active_executions:
            return False, 0, 0.0

        state = self.active_executions[symbol]

        if state.partial_exits > 0:
            return False, 0, 0.0  # Already took partial

        if state.filled_shares == 0:
            return False, 0, 0.0

        # Check if price hit first target
        if plan.direction == 'long':
            if current_price >= plan.target_1:
                shares_to_exit = int(state.filled_shares * self.partial_exit_pct)
                return True, shares_to_exit, plan.target_1
        else:
            if current_price <= plan.target_1:
                shares_to_exit = int(state.filled_shares * self.partial_exit_pct)
                return True, shares_to_exit, plan.target_1

        return False, 0, 0.0

    def record_partial_exit(
        self,
        symbol: str,
        shares: int,
        exit_price: float
    ) -> Tuple[bool, float]:
        """
        Record a partial exit.

        Returns:
            (success, realized_pnl)
        """
        if symbol not in self.active_executions:
            return False, 0.0

        state = self.active_executions[symbol]

        # Calculate P&L
        pnl = (exit_price - state.avg_fill_price) * shares
        state.realized_pnl += pnl
        state.filled_shares -= shares
        state.partial_exits += 1
        state.phase = ExecutionPhase.PARTIAL_EXIT

        logger.info(f"Partial exit: {symbol} {shares}@{exit_price:.2f} = ${pnl:.2f}")

        return True, pnl

    def complete_execution(
        self,
        symbol: str,
        exit_price: float
    ) -> Tuple[bool, float]:
        """
        Complete execution (full exit).

        Returns:
            (success, total_pnl)
        """
        if symbol not in self.active_executions:
            return False, 0.0

        state = self.active_executions[symbol]

        # Calculate remaining P&L
        pnl = (exit_price - state.avg_fill_price) * state.filled_shares
        total_pnl = state.realized_pnl + pnl

        logger.info(f"Execution complete: {symbol} total P&L = ${total_pnl:.2f}")

        # Remove from active
        del self.active_executions[symbol]

        return True, total_pnl

    def get_limit_price(
        self,
        current_price: float,
        direction: str,
        action: str  # 'entry' or 'exit'
    ) -> float:
        """
        Calculate limit price with small buffer.

        For entries: slightly above market (long) or below (short)
        For exits: slightly below market (long) or above (short)
        """
        buffer_pct = 0.1  # 0.1% buffer
        buffer = current_price * (buffer_pct / 100)

        if action == 'entry':
            if direction == 'long':
                return current_price + buffer  # Pay slightly more
            else:
                return current_price - buffer
        else:  # exit
            if direction == 'long':
                return current_price - buffer  # Accept slightly less
            else:
                return current_price + buffer

    def estimate_slippage(self, shares: int, avg_volume: float) -> float:
        """
        Estimate expected slippage based on size and volume.

        Returns expected slippage percentage.
        """
        # Base slippage from history
        if self.slippage_history:
            base_slippage = sum(self.slippage_history[-20:]) / min(20, len(self.slippage_history))
        else:
            base_slippage = 0.1  # 0.1% default

        # Size impact
        if avg_volume > 0:
            size_pct = (shares / avg_volume) * 100
            if size_pct > 1:  # More than 1% of volume
                size_impact = (size_pct - 1) * 0.05  # 0.05% per % over 1
            else:
                size_impact = 0
        else:
            size_impact = 0.1

        return base_slippage + size_impact

    def get_execution_stats(self) -> Dict:
        """Get execution statistics."""
        if not self.slippage_history:
            return {
                'avg_slippage': 0.0,
                'max_slippage': 0.0,
                'total_executions': 0,
                'active_executions': len(self.active_executions)
            }

        return {
            'avg_slippage': sum(self.slippage_history) / len(self.slippage_history),
            'max_slippage': max(self.slippage_history),
            'min_slippage': min(self.slippage_history),
            'total_fills': len(self.slippage_history),
            'active_executions': len(self.active_executions)
        }


class OrderManager:
    """
    Manages pending orders and their lifecycle.
    """

    def __init__(self):
        self.pending_orders: Dict[str, Dict] = {}
        self.order_history: List[Dict] = []

    def create_order(
        self,
        symbol: str,
        order_type: OrderType,
        side: str,  # 'buy' or 'sell'
        shares: int,
        limit_price: float = None,
        stop_price: float = None,
        time_in_force: str = "DAY"
    ) -> Dict:
        """Create a new order."""
        order_id = f"{symbol}_{datetime.now().strftime('%Y%m%d%H%M%S')}"

        order = {
            'order_id': order_id,
            'symbol': symbol,
            'order_type': order_type.value,
            'side': side,
            'shares': shares,
            'limit_price': limit_price,
            'stop_price': stop_price,
            'time_in_force': time_in_force,
            'status': 'pending',
            'created_at': datetime.now(),
            'filled_shares': 0,
            'avg_fill_price': None
        }

        self.pending_orders[order_id] = order
        return order

    def cancel_order(self, order_id: str) -> bool:
        """Cancel a pending order."""
        if order_id in self.pending_orders:
            order = self.pending_orders.pop(order_id)
            order['status'] = 'cancelled'
            self.order_history.append(order)
            return True
        return False

    def fill_order(
        self,
        order_id: str,
        fill_price: float,
        filled_shares: int = None
    ) -> Optional[Dict]:
        """Mark an order as filled."""
        if order_id not in self.pending_orders:
            return None

        order = self.pending_orders.pop(order_id)
        order['status'] = 'filled'
        order['filled_at'] = datetime.now()
        order['avg_fill_price'] = fill_price
        order['filled_shares'] = filled_shares or order['shares']

        self.order_history.append(order)
        return order

    def get_pending_for_symbol(self, symbol: str) -> List[Dict]:
        """Get all pending orders for a symbol."""
        return [o for o in self.pending_orders.values() if o['symbol'] == symbol]

    def cancel_all_for_symbol(self, symbol: str) -> int:
        """Cancel all pending orders for a symbol."""
        to_cancel = [oid for oid, o in self.pending_orders.items() if o['symbol'] == symbol]
        for oid in to_cancel:
            self.cancel_order(oid)
        return len(to_cancel)


def print_execution_example():
    """Print example of smart execution."""
    print("\n" + "=" * 60)
    print("SMART EXECUTION EXAMPLE")
    print("=" * 60)

    executor = SmartExecution()

    # Create execution plan
    plan = executor.create_execution_plan(
        symbol="AAPL",
        direction="long",
        total_shares=100,
        current_price=150.00,
        stop_loss=145.00,
        target=160.00
    )

    print(f"\n[EXECUTION PLAN]")
    print(f"  Symbol: {plan.symbol}")
    print(f"  Direction: {plan.direction}")
    print(f"  Total Shares: {plan.total_shares}")
    print(f"  Initial Entry: {plan.initial_shares} shares @ ${plan.entry_price:.2f}")
    print(f"  Scale-In: {plan.scale_in_shares} shares @ ${plan.scale_in_price:.2f}")
    print(f"  Stop Loss: ${plan.stop_loss:.2f}")
    print(f"  Target 1 (50% exit): ${plan.target_1:.2f}")
    print(f"  Target 2 (full exit): ${plan.target_2:.2f}")

    # Simulate execution
    print(f"\n[SIMULATION]")

    # 1. Initial entry
    state = executor.start_execution(plan)
    executor.record_fill("AAPL", plan.initial_shares, 150.05, 150.00)
    print(f"  1. Initial fill: {plan.initial_shares} @ $150.05")

    # 2. Scale-in
    executor.record_fill("AAPL", plan.scale_in_shares, 149.50, 149.50)
    print(f"  2. Scale-in fill: {plan.scale_in_shares} @ $149.50")

    # 3. Partial exit at target 1
    success, pnl = executor.record_partial_exit("AAPL", 50, 157.50)
    print(f"  3. Partial exit: 50 shares @ $157.50 = ${pnl:.2f}")

    # 4. Full exit
    success, total_pnl = executor.complete_execution("AAPL", 160.00)
    print(f"  4. Full exit: remaining @ $160.00")
    print(f"\n[RESULT]")
    print(f"  Total P&L: ${total_pnl:.2f}")

    # Stats
    stats = executor.get_execution_stats()
    print(f"\n[EXECUTION STATS]")
    print(f"  Avg Slippage: {stats['avg_slippage']:.3f}%")
    print(f"  Max Slippage: {stats['max_slippage']:.3f}%")

    print("=" * 60)


if __name__ == "__main__":
    print_execution_example()
