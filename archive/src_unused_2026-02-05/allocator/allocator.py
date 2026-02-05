"""
Multi-Strategy Allocator for dynamic capital allocation across trading strategies.

Features:
- Multiple allocation methods (equal weight, risk parity, momentum, etc.)
- Dynamic rebalancing based on performance
- Strategy-level P&L and risk tracking
- Correlation-aware allocation
- Drawdown-based risk reduction
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from threading import Lock
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np

from src.config import get_config

# Load config for allocator defaults
_cfg = get_config()
_alloc_cfg = _cfg._raw.get("allocator", {})


class AllocationMethod(Enum):
    """Capital allocation methods."""

    EQUAL_WEIGHT = "equal_weight"
    RISK_PARITY = "risk_parity"
    MOMENTUM = "momentum"
    INVERSE_VOLATILITY = "inverse_volatility"
    MIN_VARIANCE = "min_variance"
    MAX_SHARPE = "max_sharpe"
    KELLY = "kelly"
    CUSTOM = "custom"


@dataclass
class StrategyMetrics:
    """Performance metrics for a strategy."""

    total_return: float = 0.0
    annualized_return: float = 0.0
    volatility: float = 0.0
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    max_drawdown: float = 0.0
    current_drawdown: float = 0.0
    win_rate: float = 0.0
    profit_factor: float = 0.0
    trades_count: int = 0
    avg_trade_return: float = 0.0
    calmar_ratio: float = 0.0

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "total_return": self.total_return,
            "annualized_return": self.annualized_return,
            "volatility": self.volatility,
            "sharpe_ratio": self.sharpe_ratio,
            "sortino_ratio": self.sortino_ratio,
            "max_drawdown": self.max_drawdown,
            "current_drawdown": self.current_drawdown,
            "win_rate": self.win_rate,
            "profit_factor": self.profit_factor,
            "trades_count": self.trades_count,
            "avg_trade_return": self.avg_trade_return,
            "calmar_ratio": self.calmar_ratio,
        }


@dataclass
class Strategy:
    """Represents a trading strategy in the allocator."""

    name: str
    strategy_id: str
    enabled: bool = True
    min_allocation: float = 0.0  # Minimum allocation (0-1)
    max_allocation: float = 1.0  # Maximum allocation (0-1)
    target_allocation: float = 0.0  # Target allocation (0-1)
    current_allocation: float = 0.0  # Current allocation (0-1)
    allocated_capital: float = 0.0  # Allocated capital in dollars
    current_value: float = 0.0  # Current strategy value
    peak_value: float = 0.0  # Peak value for drawdown
    returns: List[float] = field(default_factory=list)  # Historical returns
    trade_returns: List[float] = field(default_factory=list)  # Per-trade returns
    metrics: StrategyMetrics = field(default_factory=StrategyMetrics)
    metadata: Dict = field(default_factory=dict)
    created_at: datetime = field(default_factory=datetime.now)
    last_updated: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "name": self.name,
            "strategy_id": self.strategy_id,
            "enabled": self.enabled,
            "min_allocation": self.min_allocation,
            "max_allocation": self.max_allocation,
            "target_allocation": self.target_allocation,
            "current_allocation": self.current_allocation,
            "allocated_capital": self.allocated_capital,
            "current_value": self.current_value,
            "peak_value": self.peak_value,
            "metrics": self.metrics.to_dict(),
            "metadata": self.metadata,
            "created_at": self.created_at.isoformat(),
            "last_updated": self.last_updated.isoformat(),
        }


@dataclass
class AllocationResult:
    """Result of an allocation calculation."""

    allocations: Dict[str, float]  # strategy_id -> allocation (0-1)
    method: AllocationMethod
    timestamp: datetime = field(default_factory=datetime.now)
    total_capital: float = 0.0
    reasoning: str = ""
    metrics_used: Dict[str, Dict] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "allocations": self.allocations,
            "method": self.method.value,
            "timestamp": self.timestamp.isoformat(),
            "total_capital": self.total_capital,
            "reasoning": self.reasoning,
            "metrics_used": self.metrics_used,
        }


@dataclass
class RebalanceEvent:
    """Records a rebalancing event."""

    timestamp: datetime
    reason: str
    old_allocations: Dict[str, float]
    new_allocations: Dict[str, float]
    trades_required: List[Dict]  # List of trades needed to rebalance
    executed: bool = False
    execution_time: Optional[datetime] = None

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "timestamp": self.timestamp.isoformat(),
            "reason": self.reason,
            "old_allocations": self.old_allocations,
            "new_allocations": self.new_allocations,
            "trades_required": self.trades_required,
            "executed": self.executed,
            "execution_time": self.execution_time.isoformat()
            if self.execution_time
            else None,
        }


class StrategyAllocator:
    """
    Multi-Strategy Allocator for managing capital across multiple trading strategies.

    Supports various allocation methods:
    - Equal weight: Equal allocation to all strategies
    - Risk parity: Allocate inversely to volatility
    - Momentum: Favor recent outperformers
    - Inverse volatility: Weight by 1/volatility
    - Minimum variance: Minimize portfolio variance
    - Maximum Sharpe: Optimize for Sharpe ratio
    - Kelly criterion: Optimal growth allocation
    """

    def __init__(
        self,
        total_capital: float = _alloc_cfg.get("total_capital", 100000.0),
        default_method: AllocationMethod = AllocationMethod.EQUAL_WEIGHT,
        rebalance_threshold: float = _alloc_cfg.get("rebalance_threshold", 0.05),
        min_rebalance_interval: timedelta = timedelta(
            hours=_alloc_cfg.get("min_rebalance_interval_hours", 1)
        ),
        max_strategies: int = _alloc_cfg.get("max_strategies", 20),
        risk_free_rate: float = _alloc_cfg.get("risk_free_rate", 0.05),
        lookback_days: int = _alloc_cfg.get("lookback_days", 60),
        correlation_lookback: int = _alloc_cfg.get("correlation_lookback", 30),
    ):
        """
        Initialize the strategy allocator.

        Args:
            total_capital: Total capital to allocate
            default_method: Default allocation method
            rebalance_threshold: Minimum drift to trigger rebalance
            min_rebalance_interval: Minimum time between rebalances
            max_strategies: Maximum number of strategies
            risk_free_rate: Annual risk-free rate for Sharpe calculation
            lookback_days: Days to look back for metrics
            correlation_lookback: Days for correlation calculation
        """
        self._total_capital = total_capital
        self._default_method = default_method
        self._rebalance_threshold = rebalance_threshold
        self._min_rebalance_interval = min_rebalance_interval
        self._max_strategies = max_strategies
        self._risk_free_rate = risk_free_rate
        self._lookback_days = lookback_days
        self._correlation_lookback = correlation_lookback

        self._strategies: Dict[str, Strategy] = {}
        self._rebalance_history: List[RebalanceEvent] = []
        self._last_rebalance: Optional[datetime] = None
        self._correlation_matrix: Optional[np.ndarray] = None
        self._custom_allocator: Optional[Callable] = None

        self._lock = Lock()
        self._callbacks: List[Callable] = []

    @property
    def total_capital(self) -> float:
        """Get total capital."""
        return self._total_capital

    @total_capital.setter
    def total_capital(self, value: float):
        """Set total capital."""
        if value < 0:
            raise ValueError("Total capital cannot be negative")
        self._total_capital = value

    @property
    def strategies(self) -> Dict[str, Strategy]:
        """Get all strategies."""
        return self._strategies.copy()

    def add_callback(self, callback: Callable):
        """Add a callback for rebalance events."""
        self._callbacks.append(callback)

    def remove_callback(self, callback: Callable):
        """Remove a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _notify_callbacks(self, event: RebalanceEvent):
        """Notify all callbacks of a rebalance event."""
        for callback in self._callbacks:
            try:
                callback(event)
            except Exception:
                pass  # Don't let callback errors break the allocator

    def register_strategy(
        self,
        name: str,
        strategy_id: str,
        min_allocation: float = 0.0,
        max_allocation: float = 1.0,
        initial_allocation: float = 0.0,
        metadata: Optional[Dict] = None,
    ) -> Strategy:
        """
        Register a new strategy with the allocator.

        Args:
            name: Strategy display name
            strategy_id: Unique strategy identifier
            min_allocation: Minimum allowed allocation (0-1)
            max_allocation: Maximum allowed allocation (0-1)
            initial_allocation: Initial allocation (0-1)
            metadata: Optional strategy metadata

        Returns:
            The registered Strategy object
        """
        with self._lock:
            if strategy_id in self._strategies:
                raise ValueError(f"Strategy {strategy_id} already registered")

            if len(self._strategies) >= self._max_strategies:
                raise ValueError(f"Maximum strategies ({self._max_strategies}) reached")

            if min_allocation < 0 or min_allocation > 1:
                raise ValueError("min_allocation must be between 0 and 1")

            if max_allocation < 0 or max_allocation > 1:
                raise ValueError("max_allocation must be between 0 and 1")

            if min_allocation > max_allocation:
                raise ValueError("min_allocation cannot exceed max_allocation")

            if (
                initial_allocation < min_allocation
                or initial_allocation > max_allocation
            ):
                raise ValueError("initial_allocation must be within min/max bounds")

            allocated_capital = initial_allocation * self._total_capital

            strategy = Strategy(
                name=name,
                strategy_id=strategy_id,
                min_allocation=min_allocation,
                max_allocation=max_allocation,
                target_allocation=initial_allocation,
                current_allocation=initial_allocation,
                allocated_capital=allocated_capital,
                current_value=allocated_capital,
                peak_value=allocated_capital,
                metadata=metadata or {},
            )

            self._strategies[strategy_id] = strategy
            return strategy

    def unregister_strategy(self, strategy_id: str) -> Optional[Strategy]:
        """
        Unregister a strategy from the allocator.

        Args:
            strategy_id: Strategy to unregister

        Returns:
            The removed strategy or None if not found
        """
        with self._lock:
            return self._strategies.pop(strategy_id, None)

    def get_strategy(self, strategy_id: str) -> Optional[Strategy]:
        """Get a strategy by ID."""
        return self._strategies.get(strategy_id)

    def enable_strategy(self, strategy_id: str) -> bool:
        """Enable a strategy."""
        strategy = self._strategies.get(strategy_id)
        if strategy:
            strategy.enabled = True
            return True
        return False

    def disable_strategy(self, strategy_id: str) -> bool:
        """Disable a strategy."""
        strategy = self._strategies.get(strategy_id)
        if strategy:
            strategy.enabled = False
            return True
        return False

    def record_return(
        self,
        strategy_id: str,
        daily_return: float,
        timestamp: Optional[datetime] = None,
    ):
        """
        Record a daily return for a strategy.

        Args:
            strategy_id: Strategy identifier
            daily_return: Daily return as decimal (e.g., 0.01 for 1%)
            timestamp: Optional timestamp for the return
        """
        strategy = self._strategies.get(strategy_id)
        if not strategy:
            raise ValueError(f"Strategy {strategy_id} not found")

        strategy.returns.append(daily_return)

        # Keep only lookback period
        max_returns = self._lookback_days * 2  # Keep extra for calculations
        if len(strategy.returns) > max_returns:
            strategy.returns = strategy.returns[-max_returns:]

        # Update current value
        strategy.current_value *= 1 + daily_return

        # Update peak and drawdown
        if strategy.current_value > strategy.peak_value:
            strategy.peak_value = strategy.current_value

        strategy.last_updated = timestamp or datetime.now()
        self._update_strategy_metrics(strategy)

    def record_trade(
        self,
        strategy_id: str,
        trade_return: float,
        timestamp: Optional[datetime] = None,
    ):
        """
        Record a trade return for a strategy.

        Args:
            strategy_id: Strategy identifier
            trade_return: Trade return as decimal
            timestamp: Optional timestamp
        """
        strategy = self._strategies.get(strategy_id)
        if not strategy:
            raise ValueError(f"Strategy {strategy_id} not found")

        strategy.trade_returns.append(trade_return)

        # Keep reasonable history
        if len(strategy.trade_returns) > 1000:
            strategy.trade_returns = strategy.trade_returns[-1000:]

        strategy.last_updated = timestamp or datetime.now()
        self._update_strategy_metrics(strategy)

    def _update_strategy_metrics(self, strategy: Strategy):
        """Update metrics for a strategy."""
        returns = np.array(strategy.returns) if strategy.returns else np.array([])
        trade_returns = (
            np.array(strategy.trade_returns) if strategy.trade_returns else np.array([])
        )

        metrics = strategy.metrics

        # Total return
        if len(returns) > 0:
            metrics.total_return = float(np.prod(1 + returns) - 1)

        # Annualized return (assuming daily returns)
        if len(returns) > 1:
            days = len(returns)
            metrics.annualized_return = float(
                (1 + metrics.total_return) ** (252 / days) - 1
            )

        # Volatility
        if len(returns) > 1:
            metrics.volatility = float(np.std(returns) * np.sqrt(252))

        # Sharpe ratio
        if metrics.volatility > 0:
            excess_return = metrics.annualized_return - self._risk_free_rate
            metrics.sharpe_ratio = excess_return / metrics.volatility

        # Sortino ratio
        if len(returns) > 1:
            downside_returns = returns[returns < 0]
            if len(downside_returns) > 0:
                downside_std = float(np.std(downside_returns) * np.sqrt(252))
                if downside_std > 0:
                    excess_return = metrics.annualized_return - self._risk_free_rate
                    metrics.sortino_ratio = excess_return / downside_std

        # Max drawdown
        if strategy.peak_value > 0:
            metrics.current_drawdown = (
                strategy.peak_value - strategy.current_value
            ) / strategy.peak_value
            metrics.max_drawdown = max(metrics.max_drawdown, metrics.current_drawdown)

        # Trade-based metrics
        if len(trade_returns) > 0:
            metrics.trades_count = len(trade_returns)
            metrics.win_rate = float(np.sum(trade_returns > 0) / len(trade_returns))
            metrics.avg_trade_return = float(np.mean(trade_returns))

            # Profit factor
            gains = trade_returns[trade_returns > 0]
            losses = trade_returns[trade_returns < 0]
            if len(losses) > 0 and np.sum(np.abs(losses)) > 0:
                metrics.profit_factor = float(np.sum(gains) / np.sum(np.abs(losses)))

        # Calmar ratio
        if metrics.max_drawdown > 0:
            metrics.calmar_ratio = metrics.annualized_return / metrics.max_drawdown

    def calculate_allocations(
        self,
        method: Optional[AllocationMethod] = None,
    ) -> AllocationResult:
        """
        Calculate target allocations using the specified method.

        Args:
            method: Allocation method (uses default if not specified)

        Returns:
            AllocationResult with calculated allocations
        """
        method = method or self._default_method
        enabled_strategies = {
            sid: s for sid, s in self._strategies.items() if s.enabled
        }

        if not enabled_strategies:
            return AllocationResult(
                allocations={},
                method=method,
                total_capital=self._total_capital,
                reasoning="No enabled strategies",
            )

        # Calculate raw allocations based on method
        if method == AllocationMethod.EQUAL_WEIGHT:
            allocations, reasoning = self._equal_weight_allocation(enabled_strategies)
        elif method == AllocationMethod.RISK_PARITY:
            allocations, reasoning = self._risk_parity_allocation(enabled_strategies)
        elif method == AllocationMethod.MOMENTUM:
            allocations, reasoning = self._momentum_allocation(enabled_strategies)
        elif method == AllocationMethod.INVERSE_VOLATILITY:
            allocations, reasoning = self._inverse_volatility_allocation(
                enabled_strategies
            )
        elif method == AllocationMethod.MIN_VARIANCE:
            allocations, reasoning = self._min_variance_allocation(enabled_strategies)
        elif method == AllocationMethod.MAX_SHARPE:
            allocations, reasoning = self._max_sharpe_allocation(enabled_strategies)
        elif method == AllocationMethod.KELLY:
            allocations, reasoning = self._kelly_allocation(enabled_strategies)
        elif method == AllocationMethod.CUSTOM and self._custom_allocator:
            allocations, reasoning = self._custom_allocator(enabled_strategies, self)
        else:
            allocations, reasoning = self._equal_weight_allocation(enabled_strategies)

        # Apply constraints
        allocations = self._apply_constraints(allocations, enabled_strategies)

        # Collect metrics used
        metrics_used = {
            sid: s.metrics.to_dict() for sid, s in enabled_strategies.items()
        }

        return AllocationResult(
            allocations=allocations,
            method=method,
            total_capital=self._total_capital,
            reasoning=reasoning,
            metrics_used=metrics_used,
        )

    def _equal_weight_allocation(
        self,
        strategies: Dict[str, Strategy],
    ) -> Tuple[Dict[str, float], str]:
        """Equal weight allocation."""
        n = len(strategies)
        allocation = 1.0 / n if n > 0 else 0.0
        allocations = dict.fromkeys(strategies, allocation)
        return allocations, f"Equal weight: {allocation:.2%} each across {n} strategies"

    def _risk_parity_allocation(
        self,
        strategies: Dict[str, Strategy],
    ) -> Tuple[Dict[str, float], str]:
        """Risk parity allocation - equal risk contribution."""
        volatilities = {}
        for sid, strategy in strategies.items():
            vol = strategy.metrics.volatility
            if vol <= 0:
                vol = 0.20  # Default 20% volatility assumption
            volatilities[sid] = vol

        # Inverse volatility weights (simplified risk parity)
        inv_vols = {sid: 1.0 / vol for sid, vol in volatilities.items()}
        total_inv_vol = sum(inv_vols.values())

        allocations = {
            sid: inv_vol / total_inv_vol for sid, inv_vol in inv_vols.items()
        }

        return allocations, "Risk parity: Allocating to equalize risk contribution"

    def _momentum_allocation(
        self,
        strategies: Dict[str, Strategy],
    ) -> Tuple[Dict[str, float], str]:
        """Momentum-based allocation - favor recent outperformers."""
        # Use recent returns (last 20 days) as momentum signal
        momentum_scores = {}
        for sid, strategy in strategies.items():
            recent_returns = (
                strategy.returns[-20:]
                if len(strategy.returns) >= 20
                else strategy.returns
            )
            momentum = sum(recent_returns) if recent_returns else 0.0
            momentum_scores[sid] = momentum

        # Shift to make all positive for weighting
        min_momentum = min(momentum_scores.values()) if momentum_scores else 0
        shifted = {
            sid: score - min_momentum + 0.01 for sid, score in momentum_scores.items()
        }
        total = sum(shifted.values())

        allocations = {sid: score / total for sid, score in shifted.items()}

        return allocations, "Momentum: Favoring recent outperformers"

    def _inverse_volatility_allocation(
        self,
        strategies: Dict[str, Strategy],
    ) -> Tuple[Dict[str, float], str]:
        """Inverse volatility allocation."""
        volatilities = {}
        for sid, strategy in strategies.items():
            vol = strategy.metrics.volatility
            if vol <= 0:
                vol = 0.20
            volatilities[sid] = vol

        inv_vols = {sid: 1.0 / vol for sid, vol in volatilities.items()}
        total = sum(inv_vols.values())

        allocations = {sid: inv_vol / total for sid, inv_vol in inv_vols.items()}

        return (
            allocations,
            "Inverse volatility: Lower volatility gets higher allocation",
        )

    def _min_variance_allocation(
        self,
        strategies: Dict[str, Strategy],
    ) -> Tuple[Dict[str, float], str]:
        """Minimum variance allocation using correlation matrix."""
        n = len(strategies)
        strategy_ids = list(strategies.keys())

        # Build covariance matrix
        returns_matrix = []
        for sid in strategy_ids:
            strategy = strategies[sid]
            returns = strategy.returns[-self._correlation_lookback :]
            if len(returns) < 5:
                returns = [0.0] * 5  # Default if insufficient data
            returns_matrix.append(returns)

        # Pad to same length
        max_len = max(len(r) for r in returns_matrix)
        returns_matrix = [r + [0.0] * (max_len - len(r)) for r in returns_matrix]

        returns_array = np.array(returns_matrix)

        if returns_array.shape[1] < 2:
            # Insufficient data, fall back to equal weight
            return self._equal_weight_allocation(strategies)

        cov_matrix = np.cov(returns_array)
        if cov_matrix.ndim == 0:
            cov_matrix = np.array([[cov_matrix]])

        # Ensure positive definite
        cov_matrix = cov_matrix + np.eye(n) * 1e-6

        # Minimum variance portfolio (analytical solution)
        try:
            inv_cov = np.linalg.inv(cov_matrix)
            ones = np.ones(n)
            weights = inv_cov @ ones / (ones @ inv_cov @ ones)
            weights = np.maximum(weights, 0)  # No short selling
            weights = weights / np.sum(weights)  # Normalize

            allocations = {sid: float(weights[i]) for i, sid in enumerate(strategy_ids)}
        except np.linalg.LinAlgError:
            return self._equal_weight_allocation(strategies)

        return (
            allocations,
            "Minimum variance: Optimizing for lowest portfolio volatility",
        )

    def _max_sharpe_allocation(
        self,
        strategies: Dict[str, Strategy],
    ) -> Tuple[Dict[str, float], str]:
        """Maximum Sharpe ratio allocation."""
        # Simplified: weight by Sharpe ratio
        sharpe_scores = {}
        for sid, strategy in strategies.items():
            sharpe = strategy.metrics.sharpe_ratio
            if sharpe <= 0:
                sharpe = 0.01  # Small positive for all
            sharpe_scores[sid] = sharpe

        total = sum(sharpe_scores.values())
        allocations = {sid: score / total for sid, score in sharpe_scores.items()}

        return (
            allocations,
            "Max Sharpe: Favoring strategies with better risk-adjusted returns",
        )

    def _kelly_allocation(
        self,
        strategies: Dict[str, Strategy],
    ) -> Tuple[Dict[str, float], str]:
        """Kelly criterion allocation."""
        kelly_fractions = {}

        for sid, strategy in strategies.items():
            metrics = strategy.metrics

            if metrics.trades_count < 10:
                # Insufficient trades, use conservative estimate
                kelly = 0.1
            else:
                win_rate = metrics.win_rate
                # Estimate average win/loss ratio from trade returns
                trade_returns = np.array(strategy.trade_returns)
                wins = trade_returns[trade_returns > 0]
                losses = trade_returns[trade_returns < 0]

                if len(wins) > 0 and len(losses) > 0:
                    avg_win = np.mean(wins)
                    avg_loss = np.mean(np.abs(losses))
                    win_loss_ratio = avg_win / avg_loss if avg_loss > 0 else 1.0

                    # Kelly formula: f = p - q/b where b is win/loss ratio
                    kelly = win_rate - (1 - win_rate) / win_loss_ratio
                else:
                    kelly = 0.1

            # Apply fractional Kelly (half Kelly is common)
            kelly = max(0.01, kelly * 0.5)
            kelly_fractions[sid] = kelly

        total = sum(kelly_fractions.values())
        allocations = {sid: frac / total for sid, frac in kelly_fractions.items()}

        return (
            allocations,
            "Kelly: Optimal growth allocation based on win rate and payoff",
        )

    def _apply_constraints(
        self,
        allocations: Dict[str, float],
        strategies: Dict[str, Strategy],
    ) -> Dict[str, float]:
        """Apply min/max allocation constraints."""
        constrained = {}

        # First pass: apply individual constraints
        for sid, alloc in allocations.items():
            strategy = strategies[sid]
            alloc = max(strategy.min_allocation, min(strategy.max_allocation, alloc))
            constrained[sid] = alloc

        # Normalize to sum to 1
        total = sum(constrained.values())
        if total > 0:
            constrained = {sid: alloc / total for sid, alloc in constrained.items()}

        # Re-apply constraints after normalization (may need iteration)
        for _ in range(5):  # Max 5 iterations
            needs_adjustment = False
            for sid, alloc in constrained.items():
                strategy = strategies[sid]
                if alloc < strategy.min_allocation or alloc > strategy.max_allocation:
                    needs_adjustment = True
                    constrained[sid] = max(
                        strategy.min_allocation, min(strategy.max_allocation, alloc)
                    )

            if not needs_adjustment:
                break

            total = sum(constrained.values())
            if total > 0:
                constrained = {sid: alloc / total for sid, alloc in constrained.items()}

        return constrained

    def set_custom_allocator(self, allocator: Callable):
        """
        Set a custom allocation function.

        Args:
            allocator: Function(strategies, allocator) -> (Dict[str, float], str)
        """
        self._custom_allocator = allocator

    def apply_allocations(self, result: AllocationResult) -> RebalanceEvent:
        """
        Apply calculated allocations to strategies.

        Args:
            result: AllocationResult from calculate_allocations()

        Returns:
            RebalanceEvent with details of the rebalancing
        """
        with self._lock:
            old_allocations = {
                sid: s.current_allocation for sid, s in self._strategies.items()
            }

            trades_required = []

            for sid, new_alloc in result.allocations.items():
                strategy = self._strategies.get(sid)
                if not strategy:
                    continue

                old_alloc = strategy.current_allocation
                alloc_change = new_alloc - old_alloc

                if abs(alloc_change) > 0.001:  # Meaningful change
                    capital_change = alloc_change * self._total_capital
                    trades_required.append(
                        {
                            "strategy_id": sid,
                            "action": "increase" if capital_change > 0 else "decrease",
                            "amount": abs(capital_change),
                            "old_allocation": old_alloc,
                            "new_allocation": new_alloc,
                        }
                    )

                # Update strategy
                strategy.target_allocation = new_alloc
                strategy.current_allocation = new_alloc
                strategy.allocated_capital = new_alloc * self._total_capital
                strategy.last_updated = datetime.now()

            event = RebalanceEvent(
                timestamp=datetime.now(),
                reason=result.reasoning,
                old_allocations=old_allocations,
                new_allocations=result.allocations,
                trades_required=trades_required,
                executed=True,
                execution_time=datetime.now(),
            )

            self._rebalance_history.append(event)
            self._last_rebalance = datetime.now()

            self._notify_callbacks(event)

            return event

    def check_rebalance_needed(self) -> Tuple[bool, str]:
        """
        Check if rebalancing is needed based on drift.

        Returns:
            Tuple of (needs_rebalance, reason)
        """
        # Check minimum interval
        if self._last_rebalance:
            time_since = datetime.now() - self._last_rebalance
            if time_since < self._min_rebalance_interval:
                return False, f"Minimum interval not reached ({time_since})"

        # Check drift from target allocations
        max_drift = 0.0
        drifted_strategy = None

        for sid, strategy in self._strategies.items():
            if not strategy.enabled:
                continue

            # Calculate actual current allocation based on value
            total_value = sum(
                s.current_value for s in self._strategies.values() if s.enabled
            )
            if total_value > 0:
                actual_alloc = strategy.current_value / total_value
            else:
                actual_alloc = strategy.current_allocation

            drift = abs(actual_alloc - strategy.target_allocation)
            if drift > max_drift:
                max_drift = drift
                drifted_strategy = sid

        if max_drift > self._rebalance_threshold:
            return (
                True,
                f"Drift of {max_drift:.2%} exceeds threshold ({drifted_strategy})",
            )

        return False, f"Max drift {max_drift:.2%} within threshold"

    def auto_rebalance(
        self,
        method: Optional[AllocationMethod] = None,
        force: bool = False,
    ) -> Optional[RebalanceEvent]:
        """
        Automatically rebalance if needed.

        Args:
            method: Allocation method to use
            force: Force rebalance even if not needed

        Returns:
            RebalanceEvent if rebalanced, None otherwise
        """
        needed, reason = self.check_rebalance_needed()

        if not needed and not force:
            return None

        result = self.calculate_allocations(method)
        return self.apply_allocations(result)

    def get_correlation_matrix(self) -> Dict[str, Dict[str, float]]:
        """
        Calculate correlation matrix between strategies.

        Returns:
            Dict of strategy correlations
        """
        strategy_ids = list(self._strategies.keys())
        n = len(strategy_ids)

        if n < 2:
            return {}

        # Build returns matrix
        returns_matrix = []
        for sid in strategy_ids:
            strategy = self._strategies[sid]
            returns = strategy.returns[-self._correlation_lookback :]
            if len(returns) < 5:
                returns = [0.0] * 5
            returns_matrix.append(returns)

        # Pad to same length
        max_len = max(len(r) for r in returns_matrix)
        returns_matrix = [r + [0.0] * (max_len - len(r)) for r in returns_matrix]

        returns_array = np.array(returns_matrix)

        # Calculate correlation matrix
        if returns_array.shape[1] < 2:
            return {}

        corr_matrix = np.corrcoef(returns_array)
        if corr_matrix.ndim == 0:
            return {}

        # Convert to dict
        result = {}
        for i, sid1 in enumerate(strategy_ids):
            result[sid1] = {}
            for j, sid2 in enumerate(strategy_ids):
                result[sid1][sid2] = float(corr_matrix[i, j])

        self._correlation_matrix = corr_matrix
        return result

    def get_portfolio_metrics(self) -> Dict:
        """
        Calculate aggregate portfolio metrics.

        Returns:
            Dictionary of portfolio-level metrics
        """
        enabled_strategies = [s for s in self._strategies.values() if s.enabled]

        if not enabled_strategies:
            return {
                "total_value": 0.0,
                "total_pnl": 0.0,
                "total_return": 0.0,
                "portfolio_volatility": 0.0,
                "portfolio_sharpe": 0.0,
                "weighted_win_rate": 0.0,
                "strategy_count": 0,
            }

        # Calculate weighted metrics
        total_value = sum(s.current_value for s in enabled_strategies)
        total_allocated = sum(s.allocated_capital for s in enabled_strategies)

        total_pnl = total_value - total_allocated
        total_return = total_pnl / total_allocated if total_allocated > 0 else 0.0

        # Weighted volatility
        weighted_vol = sum(
            s.current_allocation * s.metrics.volatility for s in enabled_strategies
        )

        # Weighted Sharpe
        weighted_sharpe = sum(
            s.current_allocation * s.metrics.sharpe_ratio for s in enabled_strategies
        )

        # Weighted win rate
        total_trades = sum(s.metrics.trades_count for s in enabled_strategies)
        if total_trades > 0:
            weighted_win_rate = (
                sum(
                    s.metrics.win_rate * s.metrics.trades_count
                    for s in enabled_strategies
                )
                / total_trades
            )
        else:
            weighted_win_rate = 0.0

        return {
            "total_value": total_value,
            "total_pnl": total_pnl,
            "total_return": total_return,
            "portfolio_volatility": weighted_vol,
            "portfolio_sharpe": weighted_sharpe,
            "weighted_win_rate": weighted_win_rate,
            "strategy_count": len(enabled_strategies),
            "total_trades": total_trades,
        }

    def get_rebalance_history(
        self,
        limit: int = 100,
    ) -> List[RebalanceEvent]:
        """Get recent rebalance history."""
        return self._rebalance_history[-limit:]

    def to_dict(self) -> Dict:
        """Convert allocator state to dictionary."""
        return {
            "total_capital": self._total_capital,
            "default_method": self._default_method.value,
            "rebalance_threshold": self._rebalance_threshold,
            "strategies": {sid: s.to_dict() for sid, s in self._strategies.items()},
            "portfolio_metrics": self.get_portfolio_metrics(),
            "last_rebalance": self._last_rebalance.isoformat()
            if self._last_rebalance
            else None,
            "rebalance_count": len(self._rebalance_history),
        }
