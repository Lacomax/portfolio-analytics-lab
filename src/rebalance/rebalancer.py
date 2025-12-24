"""
Portfolio Rebalancing Module.

Features:
- Multiple rebalancing strategies (threshold, calendar, band)
- Transaction cost awareness
- Tax-lot optimization
- Minimum trade size filters
- Drift analysis and monitoring
- Cash management
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, List, Optional, Tuple, Callable
import numpy as np
from threading import Lock


class TriggerType(Enum):
    """Types of rebalancing triggers."""
    THRESHOLD = "threshold"  # Drift exceeds threshold
    CALENDAR = "calendar"  # Scheduled rebalancing
    BAND = "band"  # Outside tolerance band
    CASH_FLOW = "cash_flow"  # New cash to invest
    MANUAL = "manual"  # User-triggered
    NONE = "none"


class RebalanceStrategy(Enum):
    """Rebalancing strategies."""
    FULL = "full"  # Rebalance to exact targets
    PARTIAL = "partial"  # Only rebalance drifted positions
    THRESHOLD = "threshold"  # Only if drift > threshold
    BAND = "band"  # Rebalance to band edges
    TAX_AWARE = "tax_aware"  # Consider tax implications
    COST_AWARE = "cost_aware"  # Minimize transaction costs


@dataclass
class RebalanceOrder:
    """Order to rebalance a position."""
    symbol: str
    side: str  # "buy" or "sell"
    shares: float
    current_value: float
    target_value: float
    current_weight: float
    target_weight: float
    drift: float
    estimated_cost: float = 0.0
    priority: int = 0  # Higher = execute first

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "symbol": self.symbol,
            "side": self.side,
            "shares": round(self.shares, 4),
            "current_value": round(self.current_value, 2),
            "target_value": round(self.target_value, 2),
            "current_weight": round(self.current_weight, 4),
            "target_weight": round(self.target_weight, 4),
            "drift": round(self.drift, 4),
            "estimated_cost": round(self.estimated_cost, 2),
            "priority": self.priority,
        }


@dataclass
class RebalanceResult:
    """Result of a rebalancing calculation."""
    trigger: TriggerType
    strategy: RebalanceStrategy
    orders: List[RebalanceOrder]
    total_buys: float
    total_sells: float
    estimated_costs: float
    portfolio_value: float
    max_drift: float
    avg_drift: float
    positions_adjusted: int
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "trigger": self.trigger.value,
            "strategy": self.strategy.value,
            "orders": [o.to_dict() for o in self.orders],
            "total_buys": round(self.total_buys, 2),
            "total_sells": round(self.total_sells, 2),
            "estimated_costs": round(self.estimated_costs, 2),
            "portfolio_value": round(self.portfolio_value, 2),
            "max_drift": round(self.max_drift, 4),
            "avg_drift": round(self.avg_drift, 4),
            "positions_adjusted": self.positions_adjusted,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class RebalanceConfig:
    """Configuration for rebalancing."""
    # Thresholds
    drift_threshold: float = 0.05  # 5% drift triggers rebalance
    band_width: float = 0.03  # 3% tolerance band

    # Costs
    commission_per_trade: float = 0.0
    commission_per_share: float = 0.0
    spread_estimate: float = 0.001  # 0.1% bid-ask spread

    # Constraints
    min_trade_value: float = 100.0
    min_trade_shares: float = 1.0
    round_lots: bool = False  # Round to 100 share lots
    round_shares: bool = True  # Round to whole shares

    # Calendar
    rebalance_frequency_days: int = 30
    last_rebalance: Optional[datetime] = None

    # Tax considerations
    short_term_rate: float = 0.37  # Tax rate for short-term gains
    long_term_rate: float = 0.20  # Tax rate for long-term gains
    holding_period_days: int = 365  # Days for long-term treatment


class PortfolioRebalancer:
    """
    Portfolio Rebalancer for maintaining target allocations.

    Calculates and executes trades to bring portfolio back
    to target weights while considering costs and constraints.
    """

    def __init__(
        self,
        config: Optional[RebalanceConfig] = None,
    ):
        """
        Initialize the rebalancer.

        Args:
            config: Rebalancing configuration
        """
        self._config = config or RebalanceConfig()
        self._target_weights: Dict[str, float] = {}
        self._current_positions: Dict[str, float] = {}  # symbol -> shares
        self._prices: Dict[str, float] = {}
        self._cost_basis: Dict[str, float] = {}  # symbol -> cost basis
        self._purchase_dates: Dict[str, datetime] = {}
        self._cash: float = 0.0
        self._history: List[RebalanceResult] = []
        self._callbacks: List[Callable] = []
        self._lock = Lock()

    def add_callback(self, callback: Callable):
        """Add callback for rebalance events."""
        self._callbacks.append(callback)

    def remove_callback(self, callback: Callable):
        """Remove a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _notify_callbacks(self, result: RebalanceResult):
        """Notify callbacks of rebalance."""
        for callback in self._callbacks:
            try:
                callback(result)
            except Exception:
                pass

    def set_target_weights(self, weights: Dict[str, float]):
        """
        Set target portfolio weights.

        Args:
            weights: Dict mapping symbol to target weight (0-1)
        """
        total = sum(weights.values())
        if abs(total - 1.0) > 0.001:
            # Normalize weights
            weights = {k: v / total for k, v in weights.items()}

        self._target_weights = weights.copy()

    def get_target_weights(self) -> Dict[str, float]:
        """Get target weights."""
        return self._target_weights.copy()

    def update_position(
        self,
        symbol: str,
        shares: float,
        price: Optional[float] = None,
        cost_basis: Optional[float] = None,
        purchase_date: Optional[datetime] = None,
    ):
        """
        Update position information.

        Args:
            symbol: Trading symbol
            shares: Number of shares
            price: Current price
            cost_basis: Average cost basis per share
            purchase_date: Original purchase date
        """
        with self._lock:
            if shares > 0:
                self._current_positions[symbol] = shares
                if price is not None:
                    self._prices[symbol] = price
                if cost_basis is not None:
                    self._cost_basis[symbol] = cost_basis
                if purchase_date is not None:
                    self._purchase_dates[symbol] = purchase_date
            else:
                self._current_positions.pop(symbol, None)
                self._cost_basis.pop(symbol, None)
                self._purchase_dates.pop(symbol, None)

    def update_price(self, symbol: str, price: float):
        """Update price for a symbol."""
        self._prices[symbol] = price

    def update_prices(self, prices: Dict[str, float]):
        """Update multiple prices."""
        self._prices.update(prices)

    def set_cash(self, cash: float):
        """Set available cash."""
        self._cash = cash

    def get_portfolio_value(self) -> float:
        """Get total portfolio value including cash."""
        value = self._cash
        for symbol, shares in self._current_positions.items():
            price = self._prices.get(symbol, 0)
            value += shares * price
        return value

    def get_current_weights(self) -> Dict[str, float]:
        """Get current portfolio weights."""
        total = self.get_portfolio_value()
        if total == 0:
            return {}

        weights = {}
        for symbol, shares in self._current_positions.items():
            price = self._prices.get(symbol, 0)
            value = shares * price
            weights[symbol] = value / total

        # Add cash weight
        weights["_CASH"] = self._cash / total

        return weights

    def calculate_drift(self) -> Dict[str, float]:
        """
        Calculate drift from target weights.

        Returns:
            Dict mapping symbol to drift (current - target)
        """
        current = self.get_current_weights()
        drift = {}

        for symbol in set(list(self._target_weights.keys()) + list(current.keys())):
            if symbol == "_CASH":
                continue
            target = self._target_weights.get(symbol, 0)
            actual = current.get(symbol, 0)
            drift[symbol] = actual - target

        return drift

    def get_max_drift(self) -> float:
        """Get maximum absolute drift."""
        drift = self.calculate_drift()
        if not drift:
            return 0.0
        return max(abs(d) for d in drift.values())

    def get_avg_drift(self) -> float:
        """Get average absolute drift."""
        drift = self.calculate_drift()
        if not drift:
            return 0.0
        return sum(abs(d) for d in drift.values()) / len(drift)

    def needs_rebalance(
        self,
        strategy: RebalanceStrategy = RebalanceStrategy.THRESHOLD,
    ) -> Tuple[bool, TriggerType]:
        """
        Check if portfolio needs rebalancing.

        Args:
            strategy: Rebalancing strategy to check

        Returns:
            Tuple of (needs_rebalance, trigger_type)
        """
        max_drift = self.get_max_drift()

        # Threshold check
        if strategy in [RebalanceStrategy.THRESHOLD, RebalanceStrategy.FULL]:
            if max_drift >= self._config.drift_threshold:
                return True, TriggerType.THRESHOLD

        # Band check
        if strategy == RebalanceStrategy.BAND:
            current = self.get_current_weights()
            for symbol, target in self._target_weights.items():
                actual = current.get(symbol, 0)
                if abs(actual - target) > self._config.band_width:
                    return True, TriggerType.BAND

        # Calendar check
        if self._config.last_rebalance:
            days_since = (datetime.now() - self._config.last_rebalance).days
            if days_since >= self._config.rebalance_frequency_days:
                return True, TriggerType.CALENDAR

        return False, TriggerType.NONE

    def calculate_rebalance(
        self,
        strategy: RebalanceStrategy = RebalanceStrategy.FULL,
        trigger: Optional[TriggerType] = None,
        available_cash: Optional[float] = None,
    ) -> RebalanceResult:
        """
        Calculate rebalancing orders.

        Args:
            strategy: Rebalancing strategy to use
            trigger: What triggered this rebalance
            available_cash: Additional cash to invest

        Returns:
            RebalanceResult with orders
        """
        # Determine trigger if not provided
        if trigger is None:
            _, trigger = self.needs_rebalance(strategy)
            if trigger == TriggerType.NONE:
                trigger = TriggerType.MANUAL

        # Add any new cash
        if available_cash:
            self._cash += available_cash
            trigger = TriggerType.CASH_FLOW

        portfolio_value = self.get_portfolio_value()
        current_weights = self.get_current_weights()
        drift = self.calculate_drift()

        orders = []
        total_buys = 0.0
        total_sells = 0.0
        total_costs = 0.0

        # Calculate orders for each position
        all_symbols = set(list(self._target_weights.keys()) + list(self._current_positions.keys()))

        for symbol in all_symbols:
            target_weight = self._target_weights.get(symbol, 0)
            current_weight = current_weights.get(symbol, 0)
            symbol_drift = drift.get(symbol, 0)

            # Check if needs adjustment based on strategy
            needs_adjustment = False

            if strategy == RebalanceStrategy.FULL:
                needs_adjustment = abs(symbol_drift) > 0.001

            elif strategy == RebalanceStrategy.THRESHOLD:
                needs_adjustment = abs(symbol_drift) >= self._config.drift_threshold

            elif strategy == RebalanceStrategy.PARTIAL:
                needs_adjustment = abs(symbol_drift) >= self._config.drift_threshold / 2

            elif strategy == RebalanceStrategy.BAND:
                needs_adjustment = abs(symbol_drift) > self._config.band_width

            if not needs_adjustment:
                continue

            # Calculate target values
            target_value = target_weight * portfolio_value
            current_shares = self._current_positions.get(symbol, 0)
            price = self._prices.get(symbol, 0)

            if price == 0:
                continue

            current_value = current_shares * price
            value_diff = target_value - current_value

            # Calculate shares to trade
            shares_diff = value_diff / price

            # Apply rounding
            if self._config.round_lots:
                shares_diff = round(shares_diff / 100) * 100
            elif self._config.round_shares:
                shares_diff = round(shares_diff)

            # Skip small trades
            if abs(shares_diff) < self._config.min_trade_shares:
                continue
            if abs(shares_diff * price) < self._config.min_trade_value:
                continue

            # Determine side
            if shares_diff > 0:
                side = "buy"
                total_buys += abs(shares_diff * price)
            else:
                side = "sell"
                total_sells += abs(shares_diff * price)

            # Estimate costs
            cost = self._estimate_trade_cost(abs(shares_diff), price)
            total_costs += cost

            # Calculate priority (larger drifts first)
            priority = int(abs(symbol_drift) * 1000)

            order = RebalanceOrder(
                symbol=symbol,
                side=side,
                shares=abs(shares_diff),
                current_value=current_value,
                target_value=target_value,
                current_weight=current_weight,
                target_weight=target_weight,
                drift=symbol_drift,
                estimated_cost=cost,
                priority=priority,
            )
            orders.append(order)

        # Sort by priority (highest first)
        orders.sort(key=lambda o: o.priority, reverse=True)

        # Create result
        result = RebalanceResult(
            trigger=trigger,
            strategy=strategy,
            orders=orders,
            total_buys=total_buys,
            total_sells=total_sells,
            estimated_costs=total_costs,
            portfolio_value=portfolio_value,
            max_drift=self.get_max_drift(),
            avg_drift=self.get_avg_drift(),
            positions_adjusted=len(orders),
        )

        # Store in history
        self._history.append(result)
        if len(self._history) > 100:
            self._history = self._history[-100:]

        # Notify callbacks
        self._notify_callbacks(result)

        return result

    def _estimate_trade_cost(self, shares: float, price: float) -> float:
        """Estimate transaction costs for a trade."""
        value = shares * price

        # Commission
        cost = self._config.commission_per_trade
        cost += self._config.commission_per_share * shares

        # Spread cost
        cost += value * self._config.spread_estimate / 2

        return cost

    def calculate_tax_impact(
        self,
        symbol: str,
        shares_to_sell: float,
    ) -> Dict:
        """
        Calculate tax impact of selling shares.

        Args:
            symbol: Symbol to sell
            shares_to_sell: Number of shares

        Returns:
            Dict with tax analysis
        """
        price = self._prices.get(symbol, 0)
        cost_basis = self._cost_basis.get(symbol, price)
        purchase_date = self._purchase_dates.get(symbol, datetime.now())

        gain_per_share = price - cost_basis
        total_gain = gain_per_share * shares_to_sell

        # Determine if long-term or short-term
        holding_days = (datetime.now() - purchase_date).days
        is_long_term = holding_days >= self._config.holding_period_days

        if is_long_term:
            tax_rate = self._config.long_term_rate
            holding_status = "long_term"
        else:
            tax_rate = self._config.short_term_rate
            holding_status = "short_term"

        tax_liability = max(0, total_gain * tax_rate)

        return {
            "symbol": symbol,
            "shares": shares_to_sell,
            "cost_basis": cost_basis,
            "current_price": price,
            "gain_per_share": round(gain_per_share, 2),
            "total_gain": round(total_gain, 2),
            "holding_days": holding_days,
            "holding_status": holding_status,
            "tax_rate": tax_rate,
            "tax_liability": round(tax_liability, 2),
        }

    def calculate_tax_aware_rebalance(self) -> RebalanceResult:
        """
        Calculate rebalancing with tax optimization.

        Minimizes tax impact by preferring sales of positions
        with losses or long-term gains.

        Returns:
            RebalanceResult
        """
        # First get standard rebalance orders
        result = self.calculate_rebalance(RebalanceStrategy.FULL)

        # Prioritize sells by tax efficiency
        sell_orders = [o for o in result.orders if o.side == "sell"]

        for order in sell_orders:
            tax_impact = self.calculate_tax_impact(order.symbol, order.shares)

            # Adjust priority based on tax efficiency
            # Prefer losses (negative priority boost)
            # Prefer long-term gains over short-term
            if tax_impact["total_gain"] < 0:
                order.priority += 1000  # Prefer selling losses
            elif tax_impact["holding_status"] == "long_term":
                order.priority += 500  # Prefer long-term gains
            # Short-term gains get no boost

        # Re-sort
        result.orders.sort(key=lambda o: o.priority, reverse=True)
        result.strategy = RebalanceStrategy.TAX_AWARE

        return result

    def calculate_cost_aware_rebalance(
        self,
        max_cost_ratio: float = 0.01,
    ) -> RebalanceResult:
        """
        Calculate rebalancing minimizing transaction costs.

        Only executes trades where benefit exceeds cost.

        Args:
            max_cost_ratio: Maximum cost as ratio of trade value

        Returns:
            RebalanceResult
        """
        result = self.calculate_rebalance(RebalanceStrategy.FULL)

        # Filter orders where cost exceeds benefit
        filtered_orders = []
        filtered_buys = 0.0
        filtered_sells = 0.0
        filtered_costs = 0.0

        for order in result.orders:
            trade_value = order.shares * self._prices.get(order.symbol, 0)
            if trade_value == 0:
                continue

            cost_ratio = order.estimated_cost / trade_value

            # Only include if cost is acceptable
            if cost_ratio <= max_cost_ratio:
                filtered_orders.append(order)
                if order.side == "buy":
                    filtered_buys += trade_value
                else:
                    filtered_sells += trade_value
                filtered_costs += order.estimated_cost

        return RebalanceResult(
            trigger=result.trigger,
            strategy=RebalanceStrategy.COST_AWARE,
            orders=filtered_orders,
            total_buys=filtered_buys,
            total_sells=filtered_sells,
            estimated_costs=filtered_costs,
            portfolio_value=result.portfolio_value,
            max_drift=result.max_drift,
            avg_drift=result.avg_drift,
            positions_adjusted=len(filtered_orders),
        )

    def apply_rebalance(self, result: RebalanceResult):
        """
        Apply rebalancing orders to internal state.

        Args:
            result: RebalanceResult to apply
        """
        with self._lock:
            for order in result.orders:
                current_shares = self._current_positions.get(order.symbol, 0)
                price = self._prices.get(order.symbol, 0)

                if order.side == "buy":
                    new_shares = current_shares + order.shares
                    cost = order.shares * price + order.estimated_cost
                    self._cash -= cost
                else:
                    new_shares = current_shares - order.shares
                    proceeds = order.shares * price - order.estimated_cost
                    self._cash += proceeds

                if new_shares > 0:
                    self._current_positions[order.symbol] = new_shares
                else:
                    self._current_positions.pop(order.symbol, None)

            # Update last rebalance time
            self._config.last_rebalance = datetime.now()

    def get_rebalance_schedule(
        self,
        days_ahead: int = 90,
    ) -> List[datetime]:
        """
        Get scheduled rebalancing dates.

        Args:
            days_ahead: Number of days to project

        Returns:
            List of scheduled dates
        """
        if self._config.last_rebalance is None:
            start = datetime.now()
        else:
            start = self._config.last_rebalance

        freq = self._config.rebalance_frequency_days
        dates = []
        current = start + timedelta(days=freq)

        while current <= datetime.now() + timedelta(days=days_ahead):
            dates.append(current)
            current += timedelta(days=freq)

        return dates

    def get_history(self, limit: int = 10) -> List[RebalanceResult]:
        """Get rebalancing history."""
        return self._history[-limit:]

    def summary(self) -> Dict:
        """Get rebalancer summary."""
        current_weights = self.get_current_weights()

        return {
            "portfolio_value": round(self.get_portfolio_value(), 2),
            "cash": round(self._cash, 2),
            "positions": len(self._current_positions),
            "target_positions": len(self._target_weights),
            "max_drift": round(self.get_max_drift(), 4),
            "avg_drift": round(self.get_avg_drift(), 4),
            "needs_rebalance": self.needs_rebalance()[0],
            "last_rebalance": self._config.last_rebalance.isoformat() if self._config.last_rebalance else None,
            "rebalance_count": len(self._history),
        }

    def to_dict(self) -> Dict:
        """Convert state to dictionary."""
        return {
            "summary": self.summary(),
            "target_weights": self._target_weights,
            "current_weights": self.get_current_weights(),
            "drift": self.calculate_drift(),
            "positions": {k: round(v, 4) for k, v in self._current_positions.items()},
            "prices": {k: round(v, 2) for k, v in self._prices.items()},
            "config": {
                "drift_threshold": self._config.drift_threshold,
                "band_width": self._config.band_width,
                "min_trade_value": self._config.min_trade_value,
                "rebalance_frequency_days": self._config.rebalance_frequency_days,
            },
        }
