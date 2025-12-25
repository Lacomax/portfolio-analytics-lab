"""
Trade Execution Analysis Implementation
=======================================
Comprehensive trade execution quality analysis.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, List, Optional, Tuple, Any
import numpy as np
import pandas as pd


class ExecutionSide(Enum):
    """Trade execution side."""
    BUY = "buy"
    SELL = "sell"


class ExecutionBenchmark(Enum):
    """Benchmark types for execution comparison."""
    ARRIVAL_PRICE = "arrival_price"
    VWAP = "vwap"
    TWAP = "twap"
    CLOSE = "close"
    OPEN = "open"
    MIDPOINT = "midpoint"
    BEST_BID = "best_bid"
    BEST_ASK = "best_ask"


@dataclass
class Trade:
    """Represents a trade order."""
    symbol: str
    side: ExecutionSide
    quantity: float
    decision_time: datetime
    decision_price: float
    target_completion_time: Optional[datetime] = None

    @property
    def is_buy(self) -> bool:
        """Whether this is a buy order."""
        return self.side == ExecutionSide.BUY

    @property
    def notional_value(self) -> float:
        """Notional value at decision price."""
        return self.quantity * self.decision_price


@dataclass
class ExecutionFill:
    """Represents a single fill/execution."""
    timestamp: datetime
    price: float
    quantity: float
    side: ExecutionSide
    venue: str = ""
    fees: float = 0.0

    @property
    def notional(self) -> float:
        """Notional value of this fill."""
        return self.price * self.quantity

    @property
    def total_cost(self) -> float:
        """Total cost including fees."""
        return self.notional + self.fees


@dataclass
class SlippageAnalysis:
    """Slippage analysis results."""
    expected_price: float
    actual_avg_price: float
    slippage_bps: float
    slippage_dollars: float
    total_quantity: float

    @property
    def slippage_percent(self) -> float:
        """Slippage as percentage."""
        return self.slippage_bps / 100

    def is_favorable(self, side: ExecutionSide) -> bool:
        """Whether slippage was favorable (got better price)."""
        if side == ExecutionSide.BUY:
            return self.actual_avg_price < self.expected_price
        else:
            return self.actual_avg_price > self.expected_price


class MarketImpactModel:
    """Models for estimating and measuring market impact."""

    def __init__(self, daily_volume: float = 1_000_000, volatility: float = 0.02):
        """Initialize market impact model.

        Args:
            daily_volume: Average daily volume
            volatility: Daily volatility (decimal)
        """
        self.daily_volume = daily_volume
        self.volatility = volatility

    def estimate_temporary_impact(
        self,
        quantity: float,
        price: float,
        urgency: float = 0.5
    ) -> float:
        """Estimate temporary market impact.

        Uses a square-root model: Impact = k * sigma * sqrt(Q/V)

        Args:
            quantity: Order quantity
            price: Current price
            urgency: Trading urgency (0 to 1)

        Returns:
            Estimated impact in price terms
        """
        participation_rate = quantity / self.daily_volume
        k = 0.1 + 0.4 * urgency  # Impact coefficient based on urgency

        impact_bps = k * self.volatility * 10000 * np.sqrt(participation_rate)
        return price * impact_bps / 10000

    def estimate_permanent_impact(
        self,
        quantity: float,
        price: float
    ) -> float:
        """Estimate permanent market impact.

        Uses linear model: Permanent Impact = gamma * (Q/V)

        Args:
            quantity: Order quantity
            price: Current price

        Returns:
            Estimated permanent impact in price terms
        """
        participation_rate = quantity / self.daily_volume
        gamma = 0.3  # Permanent impact coefficient

        impact_bps = gamma * self.volatility * 10000 * participation_rate
        return price * impact_bps / 10000

    def estimate_total_impact(
        self,
        quantity: float,
        price: float,
        urgency: float = 0.5
    ) -> Tuple[float, float, float]:
        """Estimate total market impact.

        Args:
            quantity: Order quantity
            price: Current price
            urgency: Trading urgency (0 to 1)

        Returns:
            Tuple of (temporary_impact, permanent_impact, total_impact)
        """
        temp = self.estimate_temporary_impact(quantity, price, urgency)
        perm = self.estimate_permanent_impact(quantity, price)
        return (temp, perm, temp + perm)

    def measure_realized_impact(
        self,
        fills: List[ExecutionFill],
        pre_trade_price: float,
        post_trade_price: float
    ) -> Dict[str, float]:
        """Measure realized market impact from actual fills.

        Args:
            fills: List of execution fills
            pre_trade_price: Price before trading started
            post_trade_price: Price after trading completed

        Returns:
            Dictionary with impact metrics
        """
        if not fills:
            return {
                'realized_impact_bps': 0.0,
                'temporary_impact_bps': 0.0,
                'permanent_impact_bps': 0.0,
                'avg_fill_price': 0.0
            }

        total_qty = sum(f.quantity for f in fills)
        total_value = sum(f.quantity * f.price for f in fills)
        avg_fill_price = total_value / total_qty if total_qty > 0 else 0

        is_buy = fills[0].side == ExecutionSide.BUY

        if is_buy:
            realized_impact = (avg_fill_price - pre_trade_price) / pre_trade_price * 10000
            permanent_impact = (post_trade_price - pre_trade_price) / pre_trade_price * 10000
        else:
            realized_impact = (pre_trade_price - avg_fill_price) / pre_trade_price * 10000
            permanent_impact = (pre_trade_price - post_trade_price) / pre_trade_price * 10000

        temporary_impact = realized_impact - permanent_impact

        return {
            'realized_impact_bps': realized_impact,
            'temporary_impact_bps': temporary_impact,
            'permanent_impact_bps': permanent_impact,
            'avg_fill_price': avg_fill_price
        }


class VWAPCalculator:
    """Volume-Weighted Average Price calculator."""

    def __init__(self):
        """Initialize VWAP calculator."""
        pass

    def calculate(
        self,
        prices: pd.Series,
        volumes: pd.Series,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None
    ) -> float:
        """Calculate VWAP for a time period.

        Args:
            prices: Price series
            volumes: Volume series
            start_time: Optional start time
            end_time: Optional end time

        Returns:
            VWAP value
        """
        if len(prices) == 0 or len(volumes) == 0:
            return 0.0

        # Filter by time if specified
        mask = pd.Series(True, index=prices.index)
        if start_time is not None:
            mask &= prices.index >= start_time
        if end_time is not None:
            mask &= prices.index <= end_time

        filtered_prices = prices[mask]
        filtered_volumes = volumes[mask]

        if len(filtered_prices) == 0:
            return 0.0

        total_value = (filtered_prices * filtered_volumes).sum()
        total_volume = filtered_volumes.sum()

        if total_volume == 0:
            return float(filtered_prices.mean())

        return float(total_value / total_volume)

    def calculate_execution_vwap(self, fills: List[ExecutionFill]) -> float:
        """Calculate VWAP of execution fills.

        Args:
            fills: List of execution fills

        Returns:
            Execution VWAP
        """
        if not fills:
            return 0.0

        total_value = sum(f.price * f.quantity for f in fills)
        total_qty = sum(f.quantity for f in fills)

        if total_qty == 0:
            return 0.0

        return total_value / total_qty

    def compare_to_benchmark(
        self,
        fills: List[ExecutionFill],
        benchmark_vwap: float
    ) -> Dict[str, float]:
        """Compare execution VWAP to benchmark VWAP.

        Args:
            fills: List of execution fills
            benchmark_vwap: Benchmark VWAP to compare against

        Returns:
            Dictionary with comparison metrics
        """
        if not fills or benchmark_vwap == 0:
            return {
                'execution_vwap': 0.0,
                'benchmark_vwap': benchmark_vwap,
                'difference_bps': 0.0,
                'outperformed': False
            }

        exec_vwap = self.calculate_execution_vwap(fills)
        diff_bps = (exec_vwap - benchmark_vwap) / benchmark_vwap * 10000

        is_buy = fills[0].side == ExecutionSide.BUY
        outperformed = diff_bps < 0 if is_buy else diff_bps > 0

        return {
            'execution_vwap': exec_vwap,
            'benchmark_vwap': benchmark_vwap,
            'difference_bps': diff_bps,
            'outperformed': outperformed
        }


class TWAPCalculator:
    """Time-Weighted Average Price calculator."""

    def __init__(self):
        """Initialize TWAP calculator."""
        pass

    def calculate(
        self,
        prices: pd.Series,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None
    ) -> float:
        """Calculate TWAP for a time period.

        Args:
            prices: Price series
            start_time: Optional start time
            end_time: Optional end time

        Returns:
            TWAP value
        """
        if len(prices) == 0:
            return 0.0

        # Filter by time if specified
        mask = pd.Series(True, index=prices.index)
        if start_time is not None:
            mask &= prices.index >= start_time
        if end_time is not None:
            mask &= prices.index <= end_time

        filtered_prices = prices[mask]

        if len(filtered_prices) == 0:
            return 0.0

        return float(filtered_prices.mean())

    def compare_to_benchmark(
        self,
        fills: List[ExecutionFill],
        benchmark_twap: float
    ) -> Dict[str, float]:
        """Compare execution to benchmark TWAP.

        Args:
            fills: List of execution fills
            benchmark_twap: Benchmark TWAP to compare against

        Returns:
            Dictionary with comparison metrics
        """
        if not fills or benchmark_twap == 0:
            return {
                'execution_avg': 0.0,
                'benchmark_twap': benchmark_twap,
                'difference_bps': 0.0,
                'outperformed': False
            }

        total_value = sum(f.price * f.quantity for f in fills)
        total_qty = sum(f.quantity for f in fills)
        exec_avg = total_value / total_qty if total_qty > 0 else 0

        diff_bps = (exec_avg - benchmark_twap) / benchmark_twap * 10000

        is_buy = fills[0].side == ExecutionSide.BUY
        outperformed = diff_bps < 0 if is_buy else diff_bps > 0

        return {
            'execution_avg': exec_avg,
            'benchmark_twap': benchmark_twap,
            'difference_bps': diff_bps,
            'outperformed': outperformed
        }


@dataclass
class ImplementationShortfall:
    """Implementation shortfall analysis."""
    decision_price: float
    execution_price: float
    end_price: float
    quantity: float
    side: ExecutionSide

    @property
    def total_shortfall_bps(self) -> float:
        """Total implementation shortfall in basis points."""
        if self.decision_price == 0:
            return 0.0

        if self.side == ExecutionSide.BUY:
            return (self.execution_price - self.decision_price) / self.decision_price * 10000
        else:
            return (self.decision_price - self.execution_price) / self.decision_price * 10000

    @property
    def delay_cost_bps(self) -> float:
        """Delay cost (price movement before execution started)."""
        # Simplified - would need actual execution start price
        return self.total_shortfall_bps * 0.3  # Approximate

    @property
    def trading_cost_bps(self) -> float:
        """Trading cost (market impact during execution)."""
        return self.total_shortfall_bps * 0.7  # Approximate

    @property
    def opportunity_cost_bps(self) -> float:
        """Opportunity cost (unfilled portion impact)."""
        # For fully filled orders, this is 0
        return 0.0

    @property
    def total_shortfall_dollars(self) -> float:
        """Total shortfall in dollar terms."""
        return abs(self.execution_price - self.decision_price) * self.quantity

    def decompose(self) -> Dict[str, float]:
        """Decompose implementation shortfall into components.

        Returns:
            Dictionary with shortfall components
        """
        return {
            'total_shortfall_bps': self.total_shortfall_bps,
            'delay_cost_bps': self.delay_cost_bps,
            'trading_cost_bps': self.trading_cost_bps,
            'opportunity_cost_bps': self.opportunity_cost_bps,
            'total_shortfall_dollars': self.total_shortfall_dollars
        }


@dataclass
class ExecutionQualityMetrics:
    """Comprehensive execution quality metrics."""
    symbol: str
    side: ExecutionSide
    total_quantity: float
    total_fills: int
    avg_fill_price: float
    decision_price: float
    arrival_price: float
    benchmark_vwap: float
    benchmark_twap: float
    execution_start: datetime
    execution_end: datetime
    fees: float = 0.0

    @property
    def execution_duration(self) -> timedelta:
        """Duration of execution."""
        return self.execution_end - self.execution_start

    @property
    def execution_duration_seconds(self) -> float:
        """Execution duration in seconds."""
        return self.execution_duration.total_seconds()

    @property
    def slippage_vs_decision_bps(self) -> float:
        """Slippage vs decision price in basis points."""
        if self.decision_price == 0:
            return 0.0

        if self.side == ExecutionSide.BUY:
            return (self.avg_fill_price - self.decision_price) / self.decision_price * 10000
        else:
            return (self.decision_price - self.avg_fill_price) / self.decision_price * 10000

    @property
    def slippage_vs_arrival_bps(self) -> float:
        """Slippage vs arrival price in basis points."""
        if self.arrival_price == 0:
            return 0.0

        if self.side == ExecutionSide.BUY:
            return (self.avg_fill_price - self.arrival_price) / self.arrival_price * 10000
        else:
            return (self.arrival_price - self.avg_fill_price) / self.arrival_price * 10000

    @property
    def vs_vwap_bps(self) -> float:
        """Performance vs VWAP in basis points."""
        if self.benchmark_vwap == 0:
            return 0.0

        if self.side == ExecutionSide.BUY:
            return (self.avg_fill_price - self.benchmark_vwap) / self.benchmark_vwap * 10000
        else:
            return (self.benchmark_vwap - self.avg_fill_price) / self.benchmark_vwap * 10000

    @property
    def vs_twap_bps(self) -> float:
        """Performance vs TWAP in basis points."""
        if self.benchmark_twap == 0:
            return 0.0

        if self.side == ExecutionSide.BUY:
            return (self.avg_fill_price - self.benchmark_twap) / self.benchmark_twap * 10000
        else:
            return (self.benchmark_twap - self.avg_fill_price) / self.benchmark_twap * 10000

    @property
    def total_cost(self) -> float:
        """Total execution cost including fees."""
        return self.avg_fill_price * self.total_quantity + self.fees

    @property
    def effective_spread_bps(self) -> float:
        """Effective spread in basis points (2x slippage vs mid)."""
        return 2 * abs(self.slippage_vs_arrival_bps)

    @property
    def fill_rate(self) -> float:
        """Average fill rate (fills per second)."""
        if self.execution_duration_seconds == 0:
            return float('inf') if self.total_fills > 0 else 0.0
        return self.total_fills / self.execution_duration_seconds

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            'symbol': self.symbol,
            'side': self.side.value,
            'total_quantity': self.total_quantity,
            'total_fills': self.total_fills,
            'avg_fill_price': self.avg_fill_price,
            'decision_price': self.decision_price,
            'arrival_price': self.arrival_price,
            'benchmark_vwap': self.benchmark_vwap,
            'benchmark_twap': self.benchmark_twap,
            'execution_duration_seconds': self.execution_duration_seconds,
            'slippage_vs_decision_bps': self.slippage_vs_decision_bps,
            'slippage_vs_arrival_bps': self.slippage_vs_arrival_bps,
            'vs_vwap_bps': self.vs_vwap_bps,
            'vs_twap_bps': self.vs_twap_bps,
            'fees': self.fees,
            'total_cost': self.total_cost
        }


class TransactionCostAnalyzer:
    """Comprehensive transaction cost analysis."""

    def __init__(self):
        """Initialize TCA analyzer."""
        self.vwap_calc = VWAPCalculator()
        self.twap_calc = TWAPCalculator()

    def analyze_execution(
        self,
        trade: Trade,
        fills: List[ExecutionFill],
        market_prices: pd.Series,
        market_volumes: pd.Series
    ) -> ExecutionQualityMetrics:
        """Analyze execution quality for a trade.

        Args:
            trade: Original trade order
            fills: List of execution fills
            market_prices: Market price series during execution
            market_volumes: Market volume series during execution

        Returns:
            ExecutionQualityMetrics with comprehensive analysis
        """
        if not fills:
            return ExecutionQualityMetrics(
                symbol=trade.symbol,
                side=trade.side,
                total_quantity=0,
                total_fills=0,
                avg_fill_price=0,
                decision_price=trade.decision_price,
                arrival_price=trade.decision_price,
                benchmark_vwap=0,
                benchmark_twap=0,
                execution_start=trade.decision_time,
                execution_end=trade.decision_time,
                fees=0
            )

        # Calculate execution metrics
        total_qty = sum(f.quantity for f in fills)
        total_value = sum(f.price * f.quantity for f in fills)
        avg_price = total_value / total_qty if total_qty > 0 else 0
        total_fees = sum(f.fees for f in fills)

        exec_start = min(f.timestamp for f in fills)
        exec_end = max(f.timestamp for f in fills)

        # Get arrival price (first available market price)
        if len(market_prices) > 0:
            arrival_price = float(market_prices.iloc[0])
        else:
            arrival_price = trade.decision_price

        # Calculate benchmarks
        benchmark_vwap = self.vwap_calc.calculate(
            market_prices, market_volumes, exec_start, exec_end
        )
        benchmark_twap = self.twap_calc.calculate(
            market_prices, exec_start, exec_end
        )

        return ExecutionQualityMetrics(
            symbol=trade.symbol,
            side=trade.side,
            total_quantity=total_qty,
            total_fills=len(fills),
            avg_fill_price=avg_price,
            decision_price=trade.decision_price,
            arrival_price=arrival_price,
            benchmark_vwap=benchmark_vwap if benchmark_vwap > 0 else avg_price,
            benchmark_twap=benchmark_twap if benchmark_twap > 0 else avg_price,
            execution_start=exec_start,
            execution_end=exec_end,
            fees=total_fees
        )

    def analyze_slippage(
        self,
        fills: List[ExecutionFill],
        expected_price: float
    ) -> SlippageAnalysis:
        """Analyze slippage for a set of fills.

        Args:
            fills: List of execution fills
            expected_price: Expected/target price

        Returns:
            SlippageAnalysis with detailed slippage metrics
        """
        if not fills or expected_price == 0:
            return SlippageAnalysis(
                expected_price=expected_price,
                actual_avg_price=0,
                slippage_bps=0,
                slippage_dollars=0,
                total_quantity=0
            )

        total_qty = sum(f.quantity for f in fills)
        total_value = sum(f.price * f.quantity for f in fills)
        avg_price = total_value / total_qty if total_qty > 0 else 0

        slippage_bps = (avg_price - expected_price) / expected_price * 10000
        slippage_dollars = (avg_price - expected_price) * total_qty

        return SlippageAnalysis(
            expected_price=expected_price,
            actual_avg_price=avg_price,
            slippage_bps=slippage_bps,
            slippage_dollars=slippage_dollars,
            total_quantity=total_qty
        )

    def calculate_implementation_shortfall(
        self,
        trade: Trade,
        fills: List[ExecutionFill],
        end_price: float
    ) -> ImplementationShortfall:
        """Calculate implementation shortfall.

        Args:
            trade: Original trade order
            fills: List of execution fills
            end_price: Price at end of execution window

        Returns:
            ImplementationShortfall analysis
        """
        if not fills:
            return ImplementationShortfall(
                decision_price=trade.decision_price,
                execution_price=trade.decision_price,
                end_price=end_price,
                quantity=trade.quantity,
                side=trade.side
            )

        total_qty = sum(f.quantity for f in fills)
        total_value = sum(f.price * f.quantity for f in fills)
        exec_price = total_value / total_qty if total_qty > 0 else 0

        return ImplementationShortfall(
            decision_price=trade.decision_price,
            execution_price=exec_price,
            end_price=end_price,
            quantity=total_qty,
            side=trade.side
        )

    def analyze_multiple_trades(
        self,
        executions: List[Tuple[Trade, List[ExecutionFill], pd.Series, pd.Series]]
    ) -> Dict[str, Any]:
        """Analyze multiple trade executions.

        Args:
            executions: List of (trade, fills, prices, volumes) tuples

        Returns:
            Aggregated analysis results
        """
        if not executions:
            return {
                'total_trades': 0,
                'avg_slippage_bps': 0,
                'total_volume': 0,
                'avg_vs_vwap_bps': 0,
                'avg_vs_twap_bps': 0,
                'win_rate_vs_vwap': 0
            }

        metrics_list = []
        for trade, fills, prices, volumes in executions:
            metrics = self.analyze_execution(trade, fills, prices, volumes)
            metrics_list.append(metrics)

        total_qty = sum(m.total_quantity for m in metrics_list)

        # Count wins vs VWAP (buys want negative, sells want positive)
        vwap_wins = 0
        for m in metrics_list:
            if m.side == ExecutionSide.BUY and m.vs_vwap_bps < 0:
                vwap_wins += 1
            elif m.side == ExecutionSide.SELL and m.vs_vwap_bps > 0:
                vwap_wins += 1

        return {
            'total_trades': len(metrics_list),
            'avg_slippage_bps': np.mean([m.slippage_vs_arrival_bps for m in metrics_list]),
            'total_volume': total_qty,
            'avg_vs_vwap_bps': np.mean([m.vs_vwap_bps for m in metrics_list]),
            'avg_vs_twap_bps': np.mean([m.vs_twap_bps for m in metrics_list]),
            'win_rate_vs_vwap': vwap_wins / len(metrics_list) if metrics_list else 0
        }


@dataclass
class ExecutionReport:
    """Comprehensive execution report."""
    metrics: ExecutionQualityMetrics
    slippage: SlippageAnalysis
    shortfall: ImplementationShortfall
    market_impact: Optional[Dict[str, float]] = None

    def generate_summary(self) -> Dict[str, Any]:
        """Generate report summary.

        Returns:
            Dictionary with report summary
        """
        summary = {
            'trade_summary': {
                'symbol': self.metrics.symbol,
                'side': self.metrics.side.value,
                'quantity': self.metrics.total_quantity,
                'avg_price': self.metrics.avg_fill_price,
                'total_cost': self.metrics.total_cost
            },
            'execution_quality': {
                'vs_decision_bps': self.metrics.slippage_vs_decision_bps,
                'vs_arrival_bps': self.metrics.slippage_vs_arrival_bps,
                'vs_vwap_bps': self.metrics.vs_vwap_bps,
                'vs_twap_bps': self.metrics.vs_twap_bps,
                'duration_seconds': self.metrics.execution_duration_seconds,
                'fill_count': self.metrics.total_fills
            },
            'slippage': {
                'slippage_bps': self.slippage.slippage_bps,
                'slippage_dollars': self.slippage.slippage_dollars,
                'favorable': self.slippage.is_favorable(self.metrics.side)
            },
            'implementation_shortfall': self.shortfall.decompose()
        }

        if self.market_impact:
            summary['market_impact'] = self.market_impact

        return summary

    def get_text_summary(self) -> str:
        """Generate human-readable summary.

        Returns:
            Text summary
        """
        s = self.generate_summary()
        lines = [
            f"=== Execution Report for {s['trade_summary']['symbol']} ===",
            f"Side: {s['trade_summary']['side'].upper()}",
            f"Quantity: {s['trade_summary']['quantity']:,.0f}",
            f"Average Price: ${s['trade_summary']['avg_price']:.4f}",
            f"Total Cost: ${s['trade_summary']['total_cost']:,.2f}",
            "",
            "Execution Quality:",
            f"  vs Decision: {s['execution_quality']['vs_decision_bps']:+.2f} bps",
            f"  vs Arrival:  {s['execution_quality']['vs_arrival_bps']:+.2f} bps",
            f"  vs VWAP:     {s['execution_quality']['vs_vwap_bps']:+.2f} bps",
            f"  vs TWAP:     {s['execution_quality']['vs_twap_bps']:+.2f} bps",
            f"  Duration:    {s['execution_quality']['duration_seconds']:.1f} seconds",
            f"  Fills:       {s['execution_quality']['fill_count']}",
            "",
            "Slippage:",
            f"  Amount:    {s['slippage']['slippage_bps']:+.2f} bps (${s['slippage']['slippage_dollars']:+,.2f})",
            f"  Favorable: {'Yes' if s['slippage']['favorable'] else 'No'}",
            "",
            "Implementation Shortfall:",
            f"  Total:       {s['implementation_shortfall']['total_shortfall_bps']:+.2f} bps",
            f"  Delay Cost:  {s['implementation_shortfall']['delay_cost_bps']:+.2f} bps",
            f"  Trading Cost:{s['implementation_shortfall']['trading_cost_bps']:+.2f} bps"
        ]

        return "\n".join(lines)
