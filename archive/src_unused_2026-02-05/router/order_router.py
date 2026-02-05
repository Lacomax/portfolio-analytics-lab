"""
Smart Order Router for Intelligent Order Execution.

Features:
- Multiple slicing algorithms (TWAP, VWAP, POV, Iceberg, Adaptive)
- Market impact estimation and minimization
- Real-time execution optimization
- Dynamic schedule adjustment
- Fill tracking and analytics
- Multi-venue routing simulation
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from threading import Lock
from typing import Callable, Dict, List, Optional

import numpy as np


class SlicingAlgorithm(Enum):
    """Order slicing algorithms."""

    TWAP = "twap"  # Time-Weighted Average Price
    VWAP = "vwap"  # Volume-Weighted Average Price
    POV = "pov"  # Percentage of Volume
    ICEBERG = "iceberg"  # Hidden size iceberg orders
    ADAPTIVE = "adaptive"  # Adaptive based on market conditions
    AGGRESSIVE = "aggressive"  # Front-load execution
    PASSIVE = "passive"  # Back-load execution
    IMPLEMENTATION_SHORTFALL = "is"  # Minimize implementation shortfall


class RoutingStrategy(Enum):
    """Order routing strategies."""

    BEST_PRICE = "best_price"
    LOWEST_COST = "lowest_cost"
    FASTEST = "fastest"
    DARK_POOL_FIRST = "dark_pool_first"
    SMART = "smart"


@dataclass
class OrderSlice:
    """A single slice of a parent order."""

    slice_id: int
    parent_order_id: str
    symbol: str
    side: str  # "buy" or "sell"
    quantity: float
    limit_price: Optional[float]
    scheduled_time: datetime
    venue: str = "primary"
    is_hidden: bool = False
    min_quantity: float = 0
    status: str = "pending"  # pending, active, filled, cancelled
    filled_quantity: float = 0
    filled_price: float = 0
    fill_time: Optional[datetime] = None

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "slice_id": self.slice_id,
            "parent_order_id": self.parent_order_id,
            "symbol": self.symbol,
            "side": self.side,
            "quantity": self.quantity,
            "limit_price": self.limit_price,
            "scheduled_time": self.scheduled_time.isoformat(),
            "venue": self.venue,
            "is_hidden": self.is_hidden,
            "status": self.status,
            "filled_quantity": self.filled_quantity,
            "filled_price": self.filled_price,
        }


@dataclass
class ExecutionPlan:
    """Complete execution plan for an order."""

    order_id: str
    symbol: str
    side: str
    total_quantity: float
    algorithm: SlicingAlgorithm
    strategy: RoutingStrategy
    slices: List[OrderSlice]
    start_time: datetime
    end_time: datetime
    target_price: float
    urgency: float  # 0-1, higher = more urgent
    participation_rate: float  # Target % of volume
    estimated_impact: float
    created_at: datetime = field(default_factory=datetime.now)

    @property
    def num_slices(self) -> int:
        return len(self.slices)

    @property
    def duration_minutes(self) -> float:
        return (self.end_time - self.start_time).total_seconds() / 60

    @property
    def filled_quantity(self) -> float:
        return sum(s.filled_quantity for s in self.slices)

    @property
    def remaining_quantity(self) -> float:
        return self.total_quantity - self.filled_quantity

    @property
    def avg_fill_price(self) -> float:
        total_value = sum(s.filled_quantity * s.filled_price for s in self.slices)
        total_qty = self.filled_quantity
        return total_value / total_qty if total_qty > 0 else 0

    @property
    def completion_pct(self) -> float:
        return (
            self.filled_quantity / self.total_quantity if self.total_quantity > 0 else 0
        )

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "order_id": self.order_id,
            "symbol": self.symbol,
            "side": self.side,
            "total_quantity": self.total_quantity,
            "algorithm": self.algorithm.value,
            "strategy": self.strategy.value,
            "num_slices": self.num_slices,
            "start_time": self.start_time.isoformat(),
            "end_time": self.end_time.isoformat(),
            "duration_minutes": self.duration_minutes,
            "target_price": self.target_price,
            "urgency": self.urgency,
            "participation_rate": self.participation_rate,
            "estimated_impact": round(self.estimated_impact, 4),
            "filled_quantity": self.filled_quantity,
            "remaining_quantity": self.remaining_quantity,
            "avg_fill_price": round(self.avg_fill_price, 4),
            "completion_pct": round(self.completion_pct, 4),
        }


@dataclass
class ExecutionReport:
    """Report on completed execution."""

    order_id: str
    symbol: str
    side: str
    total_quantity: float
    filled_quantity: float
    avg_fill_price: float
    target_price: float
    slippage: float  # vs target
    market_impact: float  # Estimated impact
    implementation_shortfall: float
    vwap: float
    vwap_slippage: float
    duration_seconds: float
    num_fills: int
    algorithm: SlicingAlgorithm
    start_time: datetime
    end_time: datetime

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "order_id": self.order_id,
            "symbol": self.symbol,
            "side": self.side,
            "total_quantity": self.total_quantity,
            "filled_quantity": self.filled_quantity,
            "avg_fill_price": round(self.avg_fill_price, 4),
            "target_price": round(self.target_price, 4),
            "slippage": round(self.slippage, 6),
            "market_impact": round(self.market_impact, 6),
            "implementation_shortfall": round(self.implementation_shortfall, 6),
            "vwap": round(self.vwap, 4),
            "vwap_slippage": round(self.vwap_slippage, 6),
            "duration_seconds": round(self.duration_seconds, 2),
            "num_fills": self.num_fills,
            "algorithm": self.algorithm.value,
        }


@dataclass
class RouterConfig:
    """Router configuration."""

    # Slicing
    default_algorithm: SlicingAlgorithm = SlicingAlgorithm.TWAP
    default_strategy: RoutingStrategy = RoutingStrategy.SMART
    min_slice_size: float = 1.0
    max_slices: int = 100
    default_duration_minutes: int = 60

    # Participation
    default_participation_rate: float = 0.10  # 10% of volume
    max_participation_rate: float = 0.25

    # Impact estimation
    impact_coefficient: float = 0.1  # Market impact model coefficient
    spread_factor: float = 0.5  # Half spread cost

    # Timing
    slice_interval_seconds: int = 60
    randomize_timing: bool = True
    timing_jitter_pct: float = 0.10

    # Venues
    venues: List[str] = field(
        default_factory=lambda: ["primary", "dark_pool_1", "dark_pool_2"]
    )
    dark_pool_probability: float = 0.3


class SmartOrderRouter:
    """
    Smart Order Router for intelligent order execution.

    Slices large orders and routes them to minimize market impact
    while achieving best execution.
    """

    def __init__(
        self,
        config: Optional[RouterConfig] = None,
    ):
        """
        Initialize the router.

        Args:
            config: Router configuration
        """
        self._config = config or RouterConfig()

        # Market data
        self._prices: Dict[str, float] = {}
        self._volumes: Dict[str, List[float]] = {}
        self._spreads: Dict[str, float] = {}
        self._adv: Dict[str, float] = {}  # Average daily volume

        # Active orders
        self._active_plans: Dict[str, ExecutionPlan] = {}
        self._completed_plans: Dict[str, ExecutionPlan] = {}
        self._reports: List[ExecutionReport] = []

        # Order ID counter
        self._order_counter = 0

        # Callbacks
        self._callbacks: List[Callable] = []
        self._lock = Lock()

    def add_callback(self, callback: Callable):
        """Add callback for execution events."""
        self._callbacks.append(callback)

    def remove_callback(self, callback: Callable):
        """Remove a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _notify_callbacks(self, event: str, data: Dict):
        """Notify callbacks of events."""
        for callback in self._callbacks:
            try:
                callback(event, data)
            except Exception:
                pass

    def _generate_order_id(self) -> str:
        """Generate unique order ID."""
        self._order_counter += 1
        return f"ORD-{datetime.now().strftime('%Y%m%d')}-{self._order_counter:06d}"

    def update_market_data(
        self,
        symbol: str,
        price: float,
        volume: Optional[float] = None,
        spread: Optional[float] = None,
        adv: Optional[float] = None,
    ):
        """
        Update market data for a symbol.

        Args:
            symbol: Trading symbol
            price: Current price
            volume: Current volume
            spread: Bid-ask spread
            adv: Average daily volume
        """
        with self._lock:
            self._prices[symbol] = price

            if volume is not None:
                if symbol not in self._volumes:
                    self._volumes[symbol] = []
                self._volumes[symbol].append(volume)
                if len(self._volumes[symbol]) > 390:  # ~1 trading day
                    self._volumes[symbol] = self._volumes[symbol][-390:]

            if spread is not None:
                self._spreads[symbol] = spread

            if adv is not None:
                self._adv[symbol] = adv

    def estimate_market_impact(
        self,
        symbol: str,
        quantity: float,
        side: str,
        duration_minutes: float = 60,
    ) -> float:
        """
        Estimate market impact of an order.

        Uses simplified Almgren-Chriss model.

        Args:
            symbol: Trading symbol
            quantity: Order quantity
            side: "buy" or "sell"
            duration_minutes: Execution duration

        Returns:
            Estimated impact as percentage
        """
        price = self._prices.get(symbol, 100)
        adv = self._adv.get(symbol, quantity * 10)
        spread = self._spreads.get(symbol, 0.01 * price)

        if adv == 0:
            adv = quantity * 10

        # Participation rate
        quantity / (adv * duration_minutes / 390)

        # Temporary impact (Almgren-Chriss style)
        # Impact = coefficient * sigma * sqrt(quantity / ADV) * sqrt(T)
        volatility = 0.02  # Assume 2% daily volatility
        temp_impact = (
            self._config.impact_coefficient * volatility * np.sqrt(quantity / adv)
        )

        # Permanent impact
        perm_impact = 0.5 * temp_impact

        # Spread cost
        spread_cost = (spread / price) * self._config.spread_factor

        total_impact = temp_impact + perm_impact + spread_cost

        # Adjust for urgency (shorter duration = higher impact)
        urgency_factor = np.sqrt(60 / max(duration_minutes, 1))
        total_impact *= urgency_factor

        return float(min(total_impact, 0.05))  # Cap at 5%

    def create_execution_plan(
        self,
        symbol: str,
        side: str,
        quantity: float,
        algorithm: Optional[SlicingAlgorithm] = None,
        strategy: Optional[RoutingStrategy] = None,
        duration_minutes: Optional[int] = None,
        urgency: float = 0.5,
        start_time: Optional[datetime] = None,
        participation_rate: Optional[float] = None,
        limit_price: Optional[float] = None,
    ) -> ExecutionPlan:
        """
        Create an execution plan for an order.

        Args:
            symbol: Trading symbol
            side: "buy" or "sell"
            quantity: Total quantity
            algorithm: Slicing algorithm
            strategy: Routing strategy
            duration_minutes: Execution window
            urgency: 0-1 urgency level
            start_time: When to start
            participation_rate: Target % of volume
            limit_price: Limit price

        Returns:
            ExecutionPlan
        """
        algorithm = algorithm or self._config.default_algorithm
        strategy = strategy or self._config.default_strategy
        duration_minutes = duration_minutes or self._config.default_duration_minutes
        start_time = start_time or datetime.now()
        participation_rate = (
            participation_rate or self._config.default_participation_rate
        )

        order_id = self._generate_order_id()
        target_price = limit_price or self._prices.get(symbol, 100)

        # Estimate impact
        estimated_impact = self.estimate_market_impact(
            symbol, quantity, side, duration_minutes
        )

        # Generate slices based on algorithm
        slices = self._generate_slices(
            order_id=order_id,
            symbol=symbol,
            side=side,
            quantity=quantity,
            algorithm=algorithm,
            strategy=strategy,
            start_time=start_time,
            duration_minutes=duration_minutes,
            participation_rate=participation_rate,
            limit_price=limit_price,
        )

        end_time = start_time + timedelta(minutes=duration_minutes)

        plan = ExecutionPlan(
            order_id=order_id,
            symbol=symbol,
            side=side,
            total_quantity=quantity,
            algorithm=algorithm,
            strategy=strategy,
            slices=slices,
            start_time=start_time,
            end_time=end_time,
            target_price=target_price,
            urgency=urgency,
            participation_rate=participation_rate,
            estimated_impact=estimated_impact,
        )

        # Store plan
        self._active_plans[order_id] = plan

        # Notify
        self._notify_callbacks("plan_created", plan.to_dict())

        return plan

    def _generate_slices(
        self,
        order_id: str,
        symbol: str,
        side: str,
        quantity: float,
        algorithm: SlicingAlgorithm,
        strategy: RoutingStrategy,
        start_time: datetime,
        duration_minutes: int,
        participation_rate: float,
        limit_price: Optional[float],
    ) -> List[OrderSlice]:
        """Generate order slices based on algorithm."""

        if algorithm == SlicingAlgorithm.TWAP:
            return self._generate_twap_slices(
                order_id,
                symbol,
                side,
                quantity,
                start_time,
                duration_minutes,
                limit_price,
                strategy,
            )

        elif algorithm == SlicingAlgorithm.VWAP:
            return self._generate_vwap_slices(
                order_id,
                symbol,
                side,
                quantity,
                start_time,
                duration_minutes,
                limit_price,
                strategy,
            )

        elif algorithm == SlicingAlgorithm.POV:
            return self._generate_pov_slices(
                order_id,
                symbol,
                side,
                quantity,
                start_time,
                duration_minutes,
                participation_rate,
                limit_price,
                strategy,
            )

        elif algorithm == SlicingAlgorithm.ICEBERG:
            return self._generate_iceberg_slices(
                order_id,
                symbol,
                side,
                quantity,
                start_time,
                duration_minutes,
                limit_price,
                strategy,
            )

        elif algorithm == SlicingAlgorithm.AGGRESSIVE:
            return self._generate_aggressive_slices(
                order_id,
                symbol,
                side,
                quantity,
                start_time,
                duration_minutes,
                limit_price,
                strategy,
            )

        elif algorithm == SlicingAlgorithm.PASSIVE:
            return self._generate_passive_slices(
                order_id,
                symbol,
                side,
                quantity,
                start_time,
                duration_minutes,
                limit_price,
                strategy,
            )

        elif algorithm == SlicingAlgorithm.ADAPTIVE:
            return self._generate_adaptive_slices(
                order_id,
                symbol,
                side,
                quantity,
                start_time,
                duration_minutes,
                limit_price,
                strategy,
            )

        else:  # Default to TWAP
            return self._generate_twap_slices(
                order_id,
                symbol,
                side,
                quantity,
                start_time,
                duration_minutes,
                limit_price,
                strategy,
            )

    def _generate_twap_slices(
        self,
        order_id: str,
        symbol: str,
        side: str,
        quantity: float,
        start_time: datetime,
        duration_minutes: int,
        limit_price: Optional[float],
        strategy: RoutingStrategy,
    ) -> List[OrderSlice]:
        """Generate TWAP slices - equal size over time."""
        interval = self._config.slice_interval_seconds
        num_slices = min(
            max(1, duration_minutes * 60 // interval), self._config.max_slices
        )

        slice_size = quantity / num_slices
        if slice_size < self._config.min_slice_size:
            num_slices = max(1, int(quantity / self._config.min_slice_size))
            slice_size = quantity / num_slices

        slices = []
        for i in range(num_slices):
            # Add timing jitter
            jitter = 0
            if self._config.randomize_timing and i > 0:
                jitter = int(
                    interval
                    * self._config.timing_jitter_pct
                    * (np.random.random() - 0.5)
                )

            scheduled = start_time + timedelta(seconds=i * interval + jitter)

            # Select venue
            venue = self._select_venue(strategy, slice_size)

            slices.append(
                OrderSlice(
                    slice_id=i,
                    parent_order_id=order_id,
                    symbol=symbol,
                    side=side,
                    quantity=slice_size,
                    limit_price=limit_price,
                    scheduled_time=scheduled,
                    venue=venue,
                    is_hidden=venue.startswith("dark"),
                )
            )

        return slices

    def _generate_vwap_slices(
        self,
        order_id: str,
        symbol: str,
        side: str,
        quantity: float,
        start_time: datetime,
        duration_minutes: int,
        limit_price: Optional[float],
        strategy: RoutingStrategy,
    ) -> List[OrderSlice]:
        """Generate VWAP slices - weighted by historical volume profile."""
        interval = self._config.slice_interval_seconds
        num_slices = min(
            max(1, duration_minutes * 60 // interval), self._config.max_slices
        )

        # Get volume profile (or simulate one)
        volumes = self._volumes.get(symbol, [])
        if len(volumes) < num_slices:
            # Simulate U-shaped volume profile
            profile = self._generate_volume_profile(num_slices)
        else:
            # Use actual volume data
            step = len(volumes) // num_slices
            profile = [
                sum(volumes[i * step : (i + 1) * step]) for i in range(num_slices)
            ]

        # Normalize
        total_profile = sum(profile)
        if total_profile == 0:
            profile = [1.0 / num_slices] * num_slices
        else:
            profile = [p / total_profile for p in profile]

        slices = []
        for i in range(num_slices):
            slice_size = max(self._config.min_slice_size, quantity * profile[i])

            jitter = 0
            if self._config.randomize_timing and i > 0:
                jitter = int(
                    interval
                    * self._config.timing_jitter_pct
                    * (np.random.random() - 0.5)
                )

            scheduled = start_time + timedelta(seconds=i * interval + jitter)
            venue = self._select_venue(strategy, slice_size)

            slices.append(
                OrderSlice(
                    slice_id=i,
                    parent_order_id=order_id,
                    symbol=symbol,
                    side=side,
                    quantity=slice_size,
                    limit_price=limit_price,
                    scheduled_time=scheduled,
                    venue=venue,
                    is_hidden=venue.startswith("dark"),
                )
            )

        return slices

    def _generate_volume_profile(self, num_periods: int) -> List[float]:
        """Generate U-shaped intraday volume profile."""
        # Higher volume at open and close
        profile = []
        for i in range(num_periods):
            x = i / (num_periods - 1) if num_periods > 1 else 0.5
            # U-shaped: higher at ends
            vol = 1 + 0.5 * (4 * (x - 0.5) ** 2)
            profile.append(vol)
        return profile

    def _generate_pov_slices(
        self,
        order_id: str,
        symbol: str,
        side: str,
        quantity: float,
        start_time: datetime,
        duration_minutes: int,
        participation_rate: float,
        limit_price: Optional[float],
        strategy: RoutingStrategy,
    ) -> List[OrderSlice]:
        """Generate POV slices - percentage of volume."""
        # POV adjusts slice size based on actual volume
        # For planning, we estimate expected volume
        adv = self._adv.get(symbol, quantity * 10)
        expected_volume = adv * duration_minutes / 390

        # Target is participation_rate of expected volume
        target_per_interval = expected_volume * participation_rate

        interval = self._config.slice_interval_seconds
        num_intervals = duration_minutes * 60 // interval

        slices = []
        remaining = quantity
        for i in range(num_intervals):
            if remaining <= 0:
                break

            # Slice size is min of target and remaining
            slice_size = min(target_per_interval / num_intervals * 10, remaining)
            slice_size = max(self._config.min_slice_size, slice_size)

            scheduled = start_time + timedelta(seconds=i * interval)
            venue = self._select_venue(strategy, slice_size)

            slices.append(
                OrderSlice(
                    slice_id=i,
                    parent_order_id=order_id,
                    symbol=symbol,
                    side=side,
                    quantity=slice_size,
                    limit_price=limit_price,
                    scheduled_time=scheduled,
                    venue=venue,
                    is_hidden=venue.startswith("dark"),
                )
            )

            remaining -= slice_size

        return slices

    def _generate_iceberg_slices(
        self,
        order_id: str,
        symbol: str,
        side: str,
        quantity: float,
        start_time: datetime,
        duration_minutes: int,
        limit_price: Optional[float],
        strategy: RoutingStrategy,
    ) -> List[OrderSlice]:
        """Generate iceberg slices - small visible, large hidden."""
        # Show only 10-20% at a time
        visible_pct = 0.15
        visible_size = max(self._config.min_slice_size, quantity * visible_pct)

        num_slices = int(np.ceil(quantity / visible_size))
        num_slices = min(num_slices, self._config.max_slices)

        interval = duration_minutes * 60 / num_slices

        slices = []
        remaining = quantity
        for i in range(num_slices):
            slice_size = min(visible_size, remaining)

            scheduled = start_time + timedelta(seconds=i * interval)

            slices.append(
                OrderSlice(
                    slice_id=i,
                    parent_order_id=order_id,
                    symbol=symbol,
                    side=side,
                    quantity=slice_size,
                    limit_price=limit_price,
                    scheduled_time=scheduled,
                    venue="primary",
                    is_hidden=True,
                    min_quantity=max(1, slice_size * 0.1),
                )
            )

            remaining -= slice_size

        return slices

    def _generate_aggressive_slices(
        self,
        order_id: str,
        symbol: str,
        side: str,
        quantity: float,
        start_time: datetime,
        duration_minutes: int,
        limit_price: Optional[float],
        strategy: RoutingStrategy,
    ) -> List[OrderSlice]:
        """Generate aggressive slices - front-loaded."""
        interval = self._config.slice_interval_seconds
        num_slices = min(
            max(1, duration_minutes * 60 // interval), self._config.max_slices
        )

        # Exponentially decreasing sizes
        weights = [np.exp(-i * 0.3) for i in range(num_slices)]
        total_weight = sum(weights)
        weights = [w / total_weight for w in weights]

        slices = []
        for i in range(num_slices):
            slice_size = max(self._config.min_slice_size, quantity * weights[i])
            scheduled = start_time + timedelta(seconds=i * interval)
            venue = self._select_venue(strategy, slice_size)

            slices.append(
                OrderSlice(
                    slice_id=i,
                    parent_order_id=order_id,
                    symbol=symbol,
                    side=side,
                    quantity=slice_size,
                    limit_price=limit_price,
                    scheduled_time=scheduled,
                    venue=venue,
                )
            )

        return slices

    def _generate_passive_slices(
        self,
        order_id: str,
        symbol: str,
        side: str,
        quantity: float,
        start_time: datetime,
        duration_minutes: int,
        limit_price: Optional[float],
        strategy: RoutingStrategy,
    ) -> List[OrderSlice]:
        """Generate passive slices - back-loaded."""
        interval = self._config.slice_interval_seconds
        num_slices = min(
            max(1, duration_minutes * 60 // interval), self._config.max_slices
        )

        # Exponentially increasing sizes
        weights = [np.exp(i * 0.3) for i in range(num_slices)]
        total_weight = sum(weights)
        weights = [w / total_weight for w in weights]

        slices = []
        for i in range(num_slices):
            slice_size = max(self._config.min_slice_size, quantity * weights[i])
            scheduled = start_time + timedelta(seconds=i * interval)
            venue = self._select_venue(strategy, slice_size)

            slices.append(
                OrderSlice(
                    slice_id=i,
                    parent_order_id=order_id,
                    symbol=symbol,
                    side=side,
                    quantity=slice_size,
                    limit_price=limit_price,
                    scheduled_time=scheduled,
                    venue=venue,
                )
            )

        return slices

    def _generate_adaptive_slices(
        self,
        order_id: str,
        symbol: str,
        side: str,
        quantity: float,
        start_time: datetime,
        duration_minutes: int,
        limit_price: Optional[float],
        strategy: RoutingStrategy,
    ) -> List[OrderSlice]:
        """Generate adaptive slices - adjusts based on market conditions."""
        # Start with VWAP base
        slices = self._generate_vwap_slices(
            order_id,
            symbol,
            side,
            quantity,
            start_time,
            duration_minutes,
            limit_price,
            strategy,
        )

        # Mark as adaptive for runtime adjustment
        for s in slices:
            s.min_quantity = self._config.min_slice_size

        return slices

    def _select_venue(self, strategy: RoutingStrategy, size: float) -> str:
        """Select venue based on strategy."""
        if strategy == RoutingStrategy.DARK_POOL_FIRST:
            if np.random.random() < 0.7:
                return np.random.choice(["dark_pool_1", "dark_pool_2"])
            return "primary"

        elif strategy == RoutingStrategy.SMART:
            # Larger orders more likely to go to dark pools
            dark_prob = min(
                0.5, self._config.dark_pool_probability * np.sqrt(size / 100)
            )
            if np.random.random() < dark_prob:
                return np.random.choice(["dark_pool_1", "dark_pool_2"])
            return "primary"

        else:
            return "primary"

    def simulate_fill(
        self,
        order_id: str,
        slice_id: int,
        filled_price: float,
        filled_quantity: Optional[float] = None,
    ):
        """
        Simulate a fill for a slice.

        Args:
            order_id: Parent order ID
            slice_id: Slice ID
            filled_price: Fill price
            filled_quantity: Fill quantity (defaults to slice quantity)
        """
        plan = self._active_plans.get(order_id)
        if not plan:
            return

        for s in plan.slices:
            if s.slice_id == slice_id:
                s.filled_price = filled_price
                s.filled_quantity = filled_quantity or s.quantity
                s.fill_time = datetime.now()
                s.status = "filled"

                self._notify_callbacks(
                    "slice_filled",
                    {
                        "order_id": order_id,
                        "slice_id": slice_id,
                        "filled_price": filled_price,
                        "filled_quantity": s.filled_quantity,
                    },
                )
                break

        # Check if order is complete
        if plan.filled_quantity >= plan.total_quantity * 0.99:
            self._complete_order(order_id)

    def _complete_order(self, order_id: str):
        """Mark order as complete and generate report."""
        plan = self._active_plans.pop(order_id, None)
        if not plan:
            return

        self._completed_plans[order_id] = plan

        # Generate execution report
        report = self._generate_report(plan)
        self._reports.append(report)

        self._notify_callbacks("order_completed", report.to_dict())

    def _generate_report(self, plan: ExecutionPlan) -> ExecutionReport:
        """Generate execution report for completed order."""
        fills = [s for s in plan.slices if s.filled_quantity > 0]

        # Calculate VWAP of fills
        total_value = sum(s.filled_quantity * s.filled_price for s in fills)
        total_qty = sum(s.filled_quantity for s in fills)
        avg_price = total_value / total_qty if total_qty > 0 else plan.target_price

        # Calculate slippage
        if plan.side == "buy":
            slippage = (avg_price - plan.target_price) / plan.target_price
        else:
            slippage = (plan.target_price - avg_price) / plan.target_price

        # Implementation shortfall
        impl_shortfall = abs(slippage) + plan.estimated_impact

        # Duration
        if fills:
            first_fill = min(s.fill_time for s in fills if s.fill_time)
            last_fill = max(s.fill_time for s in fills if s.fill_time)
            duration = (last_fill - first_fill).total_seconds()
        else:
            duration = 0

        # Market VWAP (simulated)
        market_vwap = plan.target_price * (1 + np.random.normal(0, 0.001))
        vwap_slippage = (
            (avg_price - market_vwap) / market_vwap
            if plan.side == "buy"
            else (market_vwap - avg_price) / market_vwap
        )

        return ExecutionReport(
            order_id=plan.order_id,
            symbol=plan.symbol,
            side=plan.side,
            total_quantity=plan.total_quantity,
            filled_quantity=total_qty,
            avg_fill_price=avg_price,
            target_price=plan.target_price,
            slippage=slippage,
            market_impact=plan.estimated_impact,
            implementation_shortfall=impl_shortfall,
            vwap=market_vwap,
            vwap_slippage=vwap_slippage,
            duration_seconds=duration,
            num_fills=len(fills),
            algorithm=plan.algorithm,
            start_time=plan.start_time,
            end_time=datetime.now(),
        )

    def cancel_order(self, order_id: str) -> bool:
        """Cancel an active order."""
        plan = self._active_plans.pop(order_id, None)
        if plan:
            for s in plan.slices:
                if s.status == "pending":
                    s.status = "cancelled"

            self._notify_callbacks("order_cancelled", {"order_id": order_id})
            return True
        return False

    def get_active_plans(self) -> List[ExecutionPlan]:
        """Get all active execution plans."""
        return list(self._active_plans.values())

    def get_plan(self, order_id: str) -> Optional[ExecutionPlan]:
        """Get a specific plan."""
        return self._active_plans.get(order_id) or self._completed_plans.get(order_id)

    def get_pending_slices(self, order_id: str) -> List[OrderSlice]:
        """Get pending slices for an order."""
        plan = self._active_plans.get(order_id)
        if not plan:
            return []
        return [s for s in plan.slices if s.status == "pending"]

    def get_next_slice(self, order_id: str) -> Optional[OrderSlice]:
        """Get the next slice to execute."""
        pending = self.get_pending_slices(order_id)
        if not pending:
            return None
        return min(pending, key=lambda s: s.scheduled_time)

    def get_reports(self, limit: int = 20) -> List[ExecutionReport]:
        """Get execution reports."""
        return self._reports[-limit:]

    def get_execution_stats(self) -> Dict:
        """Get aggregate execution statistics."""
        if not self._reports:
            return {}

        slippages = [r.slippage for r in self._reports]
        impacts = [r.market_impact for r in self._reports]
        is_values = [r.implementation_shortfall for r in self._reports]

        return {
            "total_orders": len(self._reports),
            "avg_slippage": float(np.mean(slippages)),
            "median_slippage": float(np.median(slippages)),
            "avg_market_impact": float(np.mean(impacts)),
            "avg_implementation_shortfall": float(np.mean(is_values)),
            "positive_slippage_pct": float(
                np.mean([1 if s > 0 else 0 for s in slippages])
            ),
        }

    def summary(self) -> Dict:
        """Get router summary."""
        return {
            "active_orders": len(self._active_plans),
            "completed_orders": len(self._completed_plans),
            "total_reports": len(self._reports),
            "symbols_tracked": len(self._prices),
            "execution_stats": self.get_execution_stats(),
        }

    def to_dict(self) -> Dict:
        """Convert router state to dictionary."""
        return {
            "summary": self.summary(),
            "active_plans": [p.to_dict() for p in self._active_plans.values()],
            "recent_reports": [r.to_dict() for r in self._reports[-5:]],
            "config": {
                "default_algorithm": self._config.default_algorithm.value,
                "default_duration_minutes": self._config.default_duration_minutes,
                "default_participation_rate": self._config.default_participation_rate,
            },
        }
