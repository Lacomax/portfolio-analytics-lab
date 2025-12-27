#!/usr/bin/env python3
"""
Trade Execution Simulator
=========================
Simulates trade execution with realistic slippage and fill models.
"""

import random
import logging
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import numpy as np

logger = logging.getLogger(__name__)


class OrderType(Enum):
    """Order types."""
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"
    STOP_LIMIT = "stop_limit"


class OrderSide(Enum):
    """Order sides."""
    BUY = "buy"
    SELL = "sell"


class FillStatus(Enum):
    """Fill status."""
    FILLED = "filled"
    PARTIAL = "partial"
    PENDING = "pending"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


@dataclass
class OrderRequest:
    """Order request."""
    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: int
    limit_price: Optional[float] = None
    stop_price: Optional[float] = None
    time_in_force: str = "DAY"
    order_id: str = field(default_factory=lambda: f"ORD-{datetime.now().strftime('%Y%m%d%H%M%S%f')}")


@dataclass
class Fill:
    """Execution fill."""
    order_id: str
    symbol: str
    side: OrderSide
    quantity: int
    fill_price: float
    commission: float
    slippage: float
    timestamp: datetime
    status: FillStatus
    message: str = ""


@dataclass
class SlippageModel:
    """Slippage model parameters."""
    base_slippage_pct: float = 0.05  # Base slippage as % of price
    volatility_factor: float = 0.5  # Multiplier for volatility-based slippage
    size_factor: float = 0.01  # Additional slippage per 1% of ADV
    min_slippage_pct: float = 0.01
    max_slippage_pct: float = 2.0


@dataclass
class CommissionModel:
    """Commission model."""
    per_share: float = 0.005  # Per share commission
    minimum: float = 1.0  # Minimum commission
    maximum: float = 10.0  # Maximum per order
    percentage: float = 0.0  # Percentage-based (for some brokers)


class ExecutionSimulator:
    """
    Simulates realistic trade execution.

    Features:
    - Realistic slippage based on volatility and order size
    - Market impact modeling
    - Commission calculation
    - Partial fill simulation
    - Order rejection scenarios
    """

    def __init__(
        self,
        slippage_model: Optional[SlippageModel] = None,
        commission_model: Optional[CommissionModel] = None,
        fill_probability: float = 0.98,
        partial_fill_probability: float = 0.05
    ):
        """
        Initialize the simulator.

        Args:
            slippage_model: Model for calculating slippage
            commission_model: Model for calculating commissions
            fill_probability: Probability of order being filled
            partial_fill_probability: Probability of partial fill
        """
        self.slippage_model = slippage_model or SlippageModel()
        self.commission_model = commission_model or CommissionModel()
        self.fill_probability = fill_probability
        self.partial_fill_probability = partial_fill_probability

        # Execution history
        self.fills: List[Fill] = []
        self.total_commission: float = 0.0
        self.total_slippage: float = 0.0

    def calculate_slippage(
        self,
        price: float,
        quantity: int,
        side: OrderSide,
        volatility: float = 20.0,
        avg_daily_volume: int = 1000000
    ) -> float:
        """
        Calculate expected slippage for an order.

        Args:
            price: Current price
            quantity: Order quantity
            side: Buy or sell
            volatility: Annualized volatility (%)
            avg_daily_volume: Average daily volume

        Returns:
            Slippage in price terms
        """
        # Base slippage
        base_slip = price * (self.slippage_model.base_slippage_pct / 100)

        # Volatility adjustment (higher vol = higher slippage)
        vol_slip = base_slip * (volatility / 20.0) * self.slippage_model.volatility_factor

        # Size adjustment (larger orders = more slippage)
        size_pct = (quantity * price) / (avg_daily_volume * price / 100)  # % of ADV
        size_slip = base_slip * size_pct * self.slippage_model.size_factor

        # Total slippage
        total_slip = base_slip + vol_slip + size_slip

        # Add random component (market noise)
        noise = random.gauss(0, total_slip * 0.3)
        total_slip = max(total_slip + noise, 0)

        # Cap slippage
        min_slip = price * (self.slippage_model.min_slippage_pct / 100)
        max_slip = price * (self.slippage_model.max_slippage_pct / 100)
        total_slip = max(min_slip, min(max_slip, total_slip))

        return total_slip

    def calculate_commission(self, quantity: int, price: float) -> float:
        """
        Calculate commission for an order.

        Args:
            quantity: Order quantity
            price: Fill price

        Returns:
            Commission amount
        """
        per_share = quantity * self.commission_model.per_share
        percentage = quantity * price * (self.commission_model.percentage / 100)

        commission = per_share + percentage
        commission = max(self.commission_model.minimum, commission)
        commission = min(self.commission_model.maximum, commission)

        return commission

    def simulate_fill(
        self,
        order: OrderRequest,
        current_price: float,
        volatility: float = 20.0,
        avg_daily_volume: int = 1000000
    ) -> Fill:
        """
        Simulate order execution.

        Args:
            order: Order request
            current_price: Current market price
            volatility: Current volatility
            avg_daily_volume: Average daily volume

        Returns:
            Fill result
        """
        # Check for rejection
        if random.random() > self.fill_probability:
            return Fill(
                order_id=order.order_id,
                symbol=order.symbol,
                side=order.side,
                quantity=0,
                fill_price=0.0,
                commission=0.0,
                slippage=0.0,
                timestamp=datetime.now(),
                status=FillStatus.REJECTED,
                message="Order rejected - no liquidity"
            )

        # Check for limit order fillability
        if order.order_type == OrderType.LIMIT:
            if order.side == OrderSide.BUY and order.limit_price < current_price:
                return Fill(
                    order_id=order.order_id,
                    symbol=order.symbol,
                    side=order.side,
                    quantity=0,
                    fill_price=0.0,
                    commission=0.0,
                    slippage=0.0,
                    timestamp=datetime.now(),
                    status=FillStatus.PENDING,
                    message=f"Limit price ${order.limit_price:.2f} below market ${current_price:.2f}"
                )
            elif order.side == OrderSide.SELL and order.limit_price > current_price:
                return Fill(
                    order_id=order.order_id,
                    symbol=order.symbol,
                    side=order.side,
                    quantity=0,
                    fill_price=0.0,
                    commission=0.0,
                    slippage=0.0,
                    timestamp=datetime.now(),
                    status=FillStatus.PENDING,
                    message=f"Limit price ${order.limit_price:.2f} above market ${current_price:.2f}"
                )

        # Calculate slippage
        slippage = self.calculate_slippage(
            current_price, order.quantity, order.side, volatility, avg_daily_volume
        )

        # Apply slippage direction
        if order.side == OrderSide.BUY:
            fill_price = current_price + slippage
        else:
            fill_price = current_price - slippage

        # For limit orders, cap at limit price
        if order.order_type == OrderType.LIMIT and order.limit_price:
            if order.side == OrderSide.BUY:
                fill_price = min(fill_price, order.limit_price)
            else:
                fill_price = max(fill_price, order.limit_price)

        # Check for partial fill
        if random.random() < self.partial_fill_probability:
            fill_qty = int(order.quantity * random.uniform(0.3, 0.9))
            status = FillStatus.PARTIAL
            message = f"Partial fill: {fill_qty}/{order.quantity} shares"
        else:
            fill_qty = order.quantity
            status = FillStatus.FILLED
            message = "Order filled"

        # Calculate commission
        commission = self.calculate_commission(fill_qty, fill_price)

        fill = Fill(
            order_id=order.order_id,
            symbol=order.symbol,
            side=order.side,
            quantity=fill_qty,
            fill_price=round(fill_price, 2),
            commission=round(commission, 2),
            slippage=round(slippage, 4),
            timestamp=datetime.now(),
            status=status,
            message=message
        )

        # Track statistics
        self.fills.append(fill)
        self.total_commission += commission
        self.total_slippage += slippage * fill_qty

        return fill

    def execute_trade(
        self,
        symbol: str,
        side: str,
        quantity: int,
        current_price: float,
        order_type: str = "market",
        limit_price: Optional[float] = None,
        volatility: float = 20.0,
        avg_daily_volume: int = 1000000
    ) -> Dict[str, Any]:
        """
        Execute a trade and return result.

        Args:
            symbol: Trading symbol
            side: 'buy' or 'sell'
            quantity: Number of shares
            current_price: Current market price
            order_type: 'market' or 'limit'
            limit_price: Price for limit orders
            volatility: Current volatility
            avg_daily_volume: Average daily volume

        Returns:
            Execution result dictionary
        """
        order = OrderRequest(
            symbol=symbol,
            side=OrderSide.BUY if side.lower() == 'buy' else OrderSide.SELL,
            order_type=OrderType.MARKET if order_type.lower() == 'market' else OrderType.LIMIT,
            quantity=quantity,
            limit_price=limit_price
        )

        fill = self.simulate_fill(order, current_price, volatility, avg_daily_volume)

        return {
            'order_id': fill.order_id,
            'symbol': fill.symbol,
            'side': fill.side.value,
            'quantity': fill.quantity,
            'requested_quantity': quantity,
            'fill_price': fill.fill_price,
            'expected_price': current_price,
            'slippage': fill.slippage,
            'slippage_pct': (fill.slippage / current_price * 100) if current_price > 0 else 0,
            'commission': fill.commission,
            'status': fill.status.value,
            'message': fill.message,
            'timestamp': fill.timestamp.isoformat(),
            'total_cost': fill.quantity * fill.fill_price + fill.commission if fill.side == OrderSide.BUY else
            fill.quantity * fill.fill_price - fill.commission
        }

    def get_statistics(self) -> Dict[str, Any]:
        """Get execution statistics."""
        if not self.fills:
            return {
                'total_orders': 0,
                'filled_orders': 0,
                'fill_rate': 0.0,
                'avg_slippage': 0.0,
                'total_commission': 0.0,
                'total_slippage_cost': 0.0
            }

        filled = [f for f in self.fills if f.status in [FillStatus.FILLED, FillStatus.PARTIAL]]

        return {
            'total_orders': len(self.fills),
            'filled_orders': len(filled),
            'fill_rate': len(filled) / len(self.fills) * 100,
            'avg_slippage': np.mean([f.slippage for f in filled]) if filled else 0,
            'total_commission': self.total_commission,
            'total_slippage_cost': self.total_slippage
        }

    def reset(self) -> None:
        """Reset execution statistics."""
        self.fills = []
        self.total_commission = 0.0
        self.total_slippage = 0.0


class MarketImpactModel:
    """
    Models market impact for large orders.

    Uses square-root model: Impact = sigma * sqrt(Q/V)
    where sigma = volatility, Q = order size, V = daily volume
    """

    def __init__(self, impact_coefficient: float = 0.1):
        """
        Initialize the model.

        Args:
            impact_coefficient: Scaling factor for impact
        """
        self.impact_coefficient = impact_coefficient

    def estimate_impact(
        self,
        order_size: int,
        price: float,
        daily_volume: int,
        volatility: float
    ) -> Dict[str, float]:
        """
        Estimate market impact of an order.

        Args:
            order_size: Order size in shares
            price: Current price
            daily_volume: Average daily volume
            volatility: Annualized volatility (%)

        Returns:
            Dictionary with impact estimates
        """
        # Participation rate
        participation = order_size / daily_volume if daily_volume > 0 else 1.0

        # Square-root impact model
        # Impact = sigma * sqrt(participation_rate) * coefficient
        vol_decimal = volatility / 100
        impact_pct = vol_decimal * np.sqrt(participation) * self.impact_coefficient

        # Temporary vs permanent impact (roughly 2:1 ratio)
        temporary_impact = impact_pct * 0.67
        permanent_impact = impact_pct * 0.33

        return {
            'participation_rate': participation * 100,
            'total_impact_pct': impact_pct * 100,
            'temporary_impact_pct': temporary_impact * 100,
            'permanent_impact_pct': permanent_impact * 100,
            'expected_cost_pct': (temporary_impact + permanent_impact / 2) * 100,
            'estimated_cost': price * order_size * (temporary_impact + permanent_impact / 2),
            'recommendation': self._get_recommendation(participation)
        }

    def _get_recommendation(self, participation: float) -> str:
        """Get execution recommendation based on participation."""
        if participation < 0.01:
            return "Execute immediately - minimal impact"
        elif participation < 0.05:
            return "Use VWAP over 30 minutes"
        elif participation < 0.10:
            return "Use TWAP over 1-2 hours"
        elif participation < 0.25:
            return "Split into multiple orders over the day"
        else:
            return "Consider multi-day execution or dark pools"


def simulate_execution(
    symbol: str,
    side: str,
    quantity: int,
    price: float
) -> Dict[str, Any]:
    """Quick function to simulate an execution."""
    simulator = ExecutionSimulator()
    return simulator.execute_trade(symbol, side, quantity, price)


if __name__ == "__main__":
    print("Execution Simulator Test")
    print("=" * 50)

    simulator = ExecutionSimulator()

    # Test multiple executions
    print("\nSimulating 10 market orders...")
    for i in range(10):
        result = simulator.execute_trade(
            symbol="AAPL",
            side="buy" if i % 2 == 0 else "sell",
            quantity=100,
            current_price=150.0,
            volatility=25.0
        )
        print(f"  Order {i + 1}: {result['status']} @ ${result['fill_price']:.2f} "
              f"(slip: ${result['slippage']:.4f}, comm: ${result['commission']:.2f})")

    # Print statistics
    stats = simulator.get_statistics()
    print("\nExecution Statistics:")
    print(f"  Fill Rate: {stats['fill_rate']:.1f}%")
    print(f"  Avg Slippage: ${stats['avg_slippage']:.4f}")
    print(f"  Total Commission: ${stats['total_commission']:.2f}")
    print(f"  Total Slippage Cost: ${stats['total_slippage_cost']:.2f}")

    # Test market impact
    print("\nMarket Impact Analysis:")
    impact_model = MarketImpactModel()
    impact = impact_model.estimate_impact(
        order_size=10000,
        price=150.0,
        daily_volume=5000000,
        volatility=30.0
    )
    print(f"  Participation Rate: {impact['participation_rate']:.2f}%")
    print(f"  Expected Impact: {impact['total_impact_pct']:.3f}%")
    print(f"  Estimated Cost: ${impact['estimated_cost']:.2f}")
    print(f"  Recommendation: {impact['recommendation']}")
