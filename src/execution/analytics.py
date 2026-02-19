"""
Advanced Execution Analytics
============================

Extends the base ExecutionAnalyzer with advanced analytics:
- Implementation Shortfall analysis
- TWAP/VWAP/TWAP benchmark comparison
- Execution Quality Scoring
- Trade Cost Analysis (TCA)
- Arrival Price analysis
- Opportunity cost measurement
"""

from dataclasses import dataclass, field
from datetime import datetime, time
from enum import Enum
from typing import Dict, List, Optional

import numpy as np


class BenchmarkType(Enum):
    """Benchmark types for execution analysis."""

    VWAP = "vwap"
    TWAP = "twap"
    ARRIVAL_PRICE = "arrival_price"
    CLOSE = "close"
    OPEN = "open"
    MIDPOINT = "midpoint"
    PREVIOUS_CLOSE = "previous_close"


class ExecutionQuality(Enum):
    """Execution quality grades."""

    EXCELLENT = "excellent"
    GOOD = "good"
    FAIR = "fair"
    POOR = "poor"
    VERY_POOR = "very_poor"


@dataclass
class TradeExecution:
    """Extended trade execution with market data."""

    execution_id: str
    symbol: str
    side: str
    quantity: int
    filled_quantity: int
    order_price: float
    filled_price: float
    timestamp: datetime

    # Market data at time of order
    arrival_price: Optional[float] = None
    bid_price: Optional[float] = None
    ask_price: Optional[float] = None
    midpoint_price: Optional[float] = None
    spread: Optional[float] = None

    # Benchmark prices
    vwap: Optional[float] = None
    twap: Optional[float] = None
    close_price: Optional[float] = None

    # Metadata
    order_time: Optional[datetime] = None
    algo_type: Optional[str] = None
    urgency: Optional[str] = None

    @property
    def is_buy(self) -> bool:
        return self.side.lower() == "buy"

    @property
    def fill_rate(self) -> float:
        if self.quantity == 0:
            return 0.0
        return self.filled_quantity / self.quantity

    @property
    def execution_value(self) -> float:
        return self.filled_price * self.filled_quantity

    @property
    def slippage_vs_arrival(self) -> Optional[float]:
        """Slippage vs arrival price in basis points."""
        if self.arrival_price is None or self.arrival_price == 0:
            return None
        if self.is_buy:
            return (self.filled_price - self.arrival_price) / self.arrival_price * 10000
        else:
            return (self.arrival_price - self.filled_price) / self.arrival_price * 10000

    @property
    def slippage_vs_vwap(self) -> Optional[float]:
        """Slippage vs VWAP in basis points."""
        if self.vwap is None or self.vwap == 0:
            return None
        if self.is_buy:
            return (self.filled_price - self.vwap) / self.vwap * 10000
        else:
            return (self.vwap - self.filled_price) / self.vwap * 10000

    @property
    def spread_capture(self) -> Optional[float]:
        """Spread captured (0-1, higher is better for limit orders)."""
        if self.bid_price is None or self.ask_price is None:
            return None
        spread = self.ask_price - self.bid_price
        if spread <= 0:
            return None
        if self.is_buy:
            return 1 - (self.filled_price - self.bid_price) / spread
        else:
            return 1 - (self.ask_price - self.filled_price) / spread

    def to_dict(self) -> Dict:
        return {
            "execution_id": self.execution_id,
            "symbol": self.symbol,
            "side": self.side,
            "quantity": self.quantity,
            "filled_quantity": self.filled_quantity,
            "order_price": self.order_price,
            "filled_price": self.filled_price,
            "fill_rate": round(self.fill_rate, 4),
            "arrival_price": self.arrival_price,
            "vwap": self.vwap,
            "slippage_vs_arrival_bps": round(self.slippage_vs_arrival, 2)
            if self.slippage_vs_arrival
            else None,
            "slippage_vs_vwap_bps": round(self.slippage_vs_vwap, 2)
            if self.slippage_vs_vwap
            else None,
            "spread_capture": round(self.spread_capture, 4)
            if self.spread_capture
            else None,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class ImplementationShortfall:
    """Implementation shortfall breakdown."""

    total_shortfall: float
    total_shortfall_bps: float
    delay_cost: float
    timing_cost: float
    market_impact: float
    opportunity_cost: float
    delay_cost_pct: float = 0.0
    timing_cost_pct: float = 0.0
    market_impact_pct: float = 0.0
    opportunity_cost_pct: float = 0.0

    def to_dict(self) -> Dict:
        return {
            "total_shortfall": round(self.total_shortfall, 2),
            "total_shortfall_bps": round(self.total_shortfall_bps, 2),
            "components": {
                "delay_cost": round(self.delay_cost, 2),
                "timing_cost": round(self.timing_cost, 2),
                "market_impact": round(self.market_impact, 2),
                "opportunity_cost": round(self.opportunity_cost, 2),
            },
            "component_breakdown_pct": {
                "delay_cost": round(self.delay_cost_pct * 100, 1),
                "timing_cost": round(self.timing_cost_pct * 100, 1),
                "market_impact": round(self.market_impact_pct * 100, 1),
                "opportunity_cost": round(self.opportunity_cost_pct * 100, 1),
            },
        }


@dataclass
class BenchmarkComparison:
    """Comparison of execution against benchmarks."""

    symbol: str
    execution_price: float
    total_quantity: int
    total_value: float
    benchmarks: Dict[str, Dict] = field(default_factory=dict)
    best_benchmark: str = ""
    worst_benchmark: str = ""

    def add_benchmark(
        self, benchmark_type: str, benchmark_price: float, side: str
    ) -> None:
        if benchmark_price <= 0:
            return
        is_buy = side.lower() == "buy"
        if is_buy:
            deviation = self.execution_price - benchmark_price
        else:
            deviation = benchmark_price - self.execution_price
        deviation_bps = (deviation / benchmark_price) * 10000
        self.benchmarks[benchmark_type] = {
            "price": round(benchmark_price, 4),
            "deviation": round(deviation, 4),
            "deviation_bps": round(deviation_bps, 2),
            "beat_benchmark": deviation_bps < 0,
        }
        if not self.best_benchmark or deviation_bps < self.benchmarks.get(
            self.best_benchmark, {}
        ).get("deviation_bps", float("inf")):
            self.best_benchmark = benchmark_type
        if not self.worst_benchmark or deviation_bps > self.benchmarks.get(
            self.worst_benchmark, {}
        ).get("deviation_bps", float("-inf")):
            self.worst_benchmark = benchmark_type

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "execution_price": round(self.execution_price, 4),
            "total_quantity": self.total_quantity,
            "total_value": round(self.total_value, 2),
            "benchmarks": self.benchmarks,
            "best_benchmark": self.best_benchmark,
            "worst_benchmark": self.worst_benchmark,
        }


@dataclass
class ExecutionQualityScore:
    """Comprehensive execution quality score."""

    overall_score: float
    grade: ExecutionQuality
    slippage_score: float = 0.0
    fill_rate_score: float = 0.0
    timing_score: float = 0.0
    cost_score: float = 0.0
    benchmark_score: float = 0.0
    total_executions: int = 0
    total_volume: int = 0
    avg_slippage_bps: float = 0.0
    avg_fill_rate: float = 0.0
    benchmark_beat_rate: float = 0.0

    def to_dict(self) -> Dict:
        return {
            "overall_score": round(self.overall_score, 1),
            "grade": self.grade.value,
            "component_scores": {
                "slippage": round(self.slippage_score, 1),
                "fill_rate": round(self.fill_rate_score, 1),
                "timing": round(self.timing_score, 1),
                "cost": round(self.cost_score, 1),
                "benchmark": round(self.benchmark_score, 1),
            },
            "details": {
                "total_executions": self.total_executions,
                "total_volume": self.total_volume,
                "avg_slippage_bps": round(self.avg_slippage_bps, 2),
                "avg_fill_rate_pct": round(self.avg_fill_rate * 100, 1),
                "benchmark_beat_rate_pct": round(self.benchmark_beat_rate * 100, 1),
            },
        }


@dataclass
class TradeCostAnalysis:
    """Trade Cost Analysis (TCA) results."""

    symbol: str
    period_start: datetime
    period_end: datetime
    total_quantity: int = 0
    total_value: float = 0.0
    num_executions: int = 0
    commission: float = 0.0
    exchange_fees: float = 0.0
    clearing_fees: float = 0.0
    total_explicit_costs: float = 0.0
    spread_cost: float = 0.0
    market_impact: float = 0.0
    timing_cost: float = 0.0
    opportunity_cost: float = 0.0
    total_implicit_costs: float = 0.0
    total_costs: float = 0.0
    cost_per_share: float = 0.0
    cost_bps: float = 0.0

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "period": f"{self.period_start.date()} to {self.period_end.date()}",
            "volume": {
                "total_quantity": self.total_quantity,
                "total_value": round(self.total_value, 2),
                "num_executions": self.num_executions,
            },
            "explicit_costs": {
                "commission": round(self.commission, 2),
                "exchange_fees": round(self.exchange_fees, 2),
                "clearing_fees": round(self.clearing_fees, 2),
                "total": round(self.total_explicit_costs, 2),
            },
            "implicit_costs": {
                "spread_cost": round(self.spread_cost, 2),
                "market_impact": round(self.market_impact, 2),
                "timing_cost": round(self.timing_cost, 2),
                "opportunity_cost": round(self.opportunity_cost, 2),
                "total": round(self.total_implicit_costs, 2),
            },
            "total_costs": {
                "total": round(self.total_costs, 2),
                "per_share": round(self.cost_per_share, 4),
                "bps": round(self.cost_bps, 2),
            },
        }


@dataclass
class ExecutionMetrics:
    """Aggregated execution metrics."""

    total_executions: int = 0
    total_volume: int = 0
    total_value: float = 0.0
    avg_slippage_bps: float = 0.0
    median_slippage_bps: float = 0.0
    slippage_std_bps: float = 0.0
    max_slippage_bps: float = 0.0
    avg_fill_rate: float = 0.0
    complete_fill_pct: float = 0.0
    total_costs: float = 0.0
    cost_per_share: float = 0.0
    vwap_beat_rate: float = 0.0
    twap_beat_rate: float = 0.0
    arrival_beat_rate: float = 0.0
    quality_score: float = 0.0
    quality_grade: str = ""

    def to_dict(self) -> Dict:
        return {
            "volume": {
                "total_executions": self.total_executions,
                "total_volume": self.total_volume,
                "total_value": round(self.total_value, 2),
            },
            "slippage": {
                "avg_bps": round(self.avg_slippage_bps, 2),
                "median_bps": round(self.median_slippage_bps, 2),
                "std_bps": round(self.slippage_std_bps, 2),
                "max_bps": round(self.max_slippage_bps, 2),
            },
            "fill_quality": {
                "avg_fill_rate_pct": round(self.avg_fill_rate * 100, 1),
                "complete_fill_pct": round(self.complete_fill_pct, 1),
            },
            "costs": {
                "total": round(self.total_costs, 2),
                "per_share": round(self.cost_per_share, 4),
            },
            "benchmarks": {
                "vwap_beat_rate_pct": round(self.vwap_beat_rate * 100, 1),
                "twap_beat_rate_pct": round(self.twap_beat_rate * 100, 1),
                "arrival_beat_rate_pct": round(self.arrival_beat_rate * 100, 1),
            },
            "quality": {
                "score": round(self.quality_score, 1),
                "grade": self.quality_grade,
            },
        }


@dataclass
class SlippageAnalysis:
    """Detailed slippage analysis."""

    symbol: str
    period_start: datetime
    period_end: datetime
    total_executions: int
    avg_slippage_bps: float = 0.0
    median_slippage_bps: float = 0.0
    std_slippage_bps: float = 0.0
    percentile_95_bps: float = 0.0
    percentile_99_bps: float = 0.0
    buy_avg_slippage_bps: float = 0.0
    sell_avg_slippage_bps: float = 0.0
    small_order_slippage_bps: float = 0.0
    medium_order_slippage_bps: float = 0.0
    large_order_slippage_bps: float = 0.0
    morning_slippage_bps: float = 0.0
    midday_slippage_bps: float = 0.0
    afternoon_slippage_bps: float = 0.0
    algo_slippage: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "period": f"{self.period_start.date()} to {self.period_end.date()}",
            "total_executions": self.total_executions,
            "overall": {
                "avg_bps": round(self.avg_slippage_bps, 2),
                "median_bps": round(self.median_slippage_bps, 2),
                "std_bps": round(self.std_slippage_bps, 2),
                "p95_bps": round(self.percentile_95_bps, 2),
                "p99_bps": round(self.percentile_99_bps, 2),
            },
            "by_direction": {
                "buy_bps": round(self.buy_avg_slippage_bps, 2),
                "sell_bps": round(self.sell_avg_slippage_bps, 2),
            },
            "by_size": {
                "small_bps": round(self.small_order_slippage_bps, 2),
                "medium_bps": round(self.medium_order_slippage_bps, 2),
                "large_bps": round(self.large_order_slippage_bps, 2),
            },
            "by_time": {
                "morning_bps": round(self.morning_slippage_bps, 2),
                "midday_bps": round(self.midday_slippage_bps, 2),
                "afternoon_bps": round(self.afternoon_slippage_bps, 2),
            },
            "by_algorithm": {k: round(v, 2) for k, v in self.algo_slippage.items()},
        }


@dataclass
class MarketImpactAnalysis:
    """Market impact analysis."""

    symbol: str
    total_volume: int
    avg_daily_volume: int
    participation_rate: float = 0.0
    temporary_impact_bps: float = 0.0
    permanent_impact_bps: float = 0.0
    total_impact_bps: float = 0.0
    impact_cost: float = 0.0
    volatility: float = 0.0
    spread_bps: float = 0.0

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "volume": {
                "total_traded": self.total_volume,
                "avg_daily_volume": self.avg_daily_volume,
                "participation_rate_pct": round(self.participation_rate * 100, 2),
            },
            "impact": {
                "temporary_bps": round(self.temporary_impact_bps, 2),
                "permanent_bps": round(self.permanent_impact_bps, 2),
                "total_bps": round(self.total_impact_bps, 2),
                "cost": round(self.impact_cost, 2),
            },
            "market_conditions": {
                "volatility_pct": round(self.volatility * 100, 2),
                "spread_bps": round(self.spread_bps, 2),
            },
        }


@dataclass
class FillAnalysis:
    """Fill rate analysis."""

    total_orders: int = 0
    total_quantity_ordered: int = 0
    total_quantity_filled: int = 0
    order_fill_rate: float = 0.0
    quantity_fill_rate: float = 0.0
    market_fill_rate: float = 0.0
    limit_fill_rate: float = 0.0
    small_fill_rate: float = 0.0
    medium_fill_rate: float = 0.0
    large_fill_rate: float = 0.0
    avg_fill_time_ms: float = 0.0
    median_fill_time_ms: float = 0.0

    def to_dict(self) -> Dict:
        return {
            "overall": {
                "total_orders": self.total_orders,
                "quantity_ordered": self.total_quantity_ordered,
                "quantity_filled": self.total_quantity_filled,
                "order_fill_rate_pct": round(self.order_fill_rate * 100, 1),
                "quantity_fill_rate_pct": round(self.quantity_fill_rate * 100, 1),
            },
            "by_order_type": {
                "market_fill_rate_pct": round(self.market_fill_rate * 100, 1),
                "limit_fill_rate_pct": round(self.limit_fill_rate * 100, 1),
            },
            "by_size": {
                "small_fill_rate_pct": round(self.small_fill_rate * 100, 1),
                "medium_fill_rate_pct": round(self.medium_fill_rate * 100, 1),
                "large_fill_rate_pct": round(self.large_fill_rate * 100, 1),
            },
            "timing": {
                "avg_fill_time_ms": round(self.avg_fill_time_ms, 1),
                "median_fill_time_ms": round(self.median_fill_time_ms, 1),
            },
        }


@dataclass
class ExecutionReport:
    """Comprehensive execution report."""

    report_date: datetime
    period_start: datetime
    period_end: datetime
    metrics: ExecutionMetrics = field(default_factory=ExecutionMetrics)
    slippage: Optional[SlippageAnalysis] = None
    fill_analysis: Optional[FillAnalysis] = None
    market_impact: Optional[MarketImpactAnalysis] = None
    tca: Optional[TradeCostAnalysis] = None
    quality_score: Optional[ExecutionQualityScore] = None
    symbol_metrics: Dict[str, ExecutionMetrics] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return {
            "report_date": self.report_date.isoformat(),
            "period": f"{self.period_start.date()} to {self.period_end.date()}",
            "summary": self.metrics.to_dict(),
            "slippage_analysis": self.slippage.to_dict() if self.slippage else None,
            "fill_analysis": self.fill_analysis.to_dict()
            if self.fill_analysis
            else None,
            "market_impact": self.market_impact.to_dict()
            if self.market_impact
            else None,
            "tca": self.tca.to_dict() if self.tca else None,
            "quality_score": self.quality_score.to_dict()
            if self.quality_score
            else None,
            "by_symbol": {s: m.to_dict() for s, m in self.symbol_metrics.items()},
        }


class AdvancedExecutionAnalyzer:
    """Advanced execution analytics."""

    def __init__(self):
        self.executions: List[TradeExecution] = []

    def add_execution(
        self,
        execution_id: str,
        symbol: str,
        side: str,
        quantity: int,
        filled_quantity: int,
        order_price: float,
        filled_price: float,
        timestamp: datetime,
        arrival_price: Optional[float] = None,
        bid_price: Optional[float] = None,
        ask_price: Optional[float] = None,
        vwap: Optional[float] = None,
        twap: Optional[float] = None,
        close_price: Optional[float] = None,
        order_time: Optional[datetime] = None,
        algo_type: Optional[str] = None,
        urgency: Optional[str] = None,
    ) -> TradeExecution:
        """Add an execution with market data."""
        midpoint = None
        spread = None
        if bid_price and ask_price:
            midpoint = (bid_price + ask_price) / 2
            spread = ask_price - bid_price

        execution = TradeExecution(
            execution_id=execution_id,
            symbol=symbol,
            side=side,
            quantity=quantity,
            filled_quantity=filled_quantity,
            order_price=order_price,
            filled_price=filled_price,
            timestamp=timestamp,
            arrival_price=arrival_price,
            bid_price=bid_price,
            ask_price=ask_price,
            midpoint_price=midpoint,
            spread=spread,
            vwap=vwap,
            twap=twap,
            close_price=close_price,
            order_time=order_time,
            algo_type=algo_type,
            urgency=urgency,
        )
        self.executions.append(execution)
        return execution

    def get_executions(
        self,
        symbol: Optional[str] = None,
        side: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        algo_type: Optional[str] = None,
    ) -> List[TradeExecution]:
        """Filter executions."""
        results = self.executions
        if symbol:
            results = [e for e in results if e.symbol == symbol]
        if side:
            results = [e for e in results if e.side.lower() == side.lower()]
        if start_date:
            results = [e for e in results if e.timestamp >= start_date]
        if end_date:
            results = [e for e in results if e.timestamp <= end_date]
        if algo_type:
            results = [e for e in results if e.algo_type == algo_type]
        return results

    def calculate_implementation_shortfall(
        self,
        executions: Optional[List[TradeExecution]] = None,
        decision_price: Optional[float] = None,
    ) -> ImplementationShortfall:
        """Calculate implementation shortfall."""
        execs = executions or self.executions
        if not execs:
            return ImplementationShortfall(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

        total_shortfall = 0.0
        total_value = 0.0
        delay_cost = 0.0
        opportunity_cost = 0.0

        for e in execs:
            ref_price = decision_price or e.arrival_price or e.order_price
            if e.is_buy:
                shortfall = (e.filled_price - ref_price) * e.filled_quantity
                if e.order_price and e.arrival_price:
                    delay_cost += (e.order_price - e.arrival_price) * e.filled_quantity
            else:
                shortfall = (ref_price - e.filled_price) * e.filled_quantity
                if e.order_price and e.arrival_price:
                    delay_cost += (e.arrival_price - e.order_price) * e.filled_quantity

            total_shortfall += shortfall
            total_value += e.execution_value

            unfilled = e.quantity - e.filled_quantity
            if unfilled > 0 and e.close_price:
                if e.is_buy:
                    opp_cost = (e.close_price - ref_price) * unfilled
                else:
                    opp_cost = (ref_price - e.close_price) * unfilled
                if opp_cost > 0:
                    opportunity_cost += opp_cost

        timing_cost = total_shortfall * 0.3 if total_shortfall > 0 else 0.0
        market_impact = total_shortfall * 0.5 if total_shortfall > 0 else 0.0

        total = delay_cost + timing_cost + market_impact + opportunity_cost
        total_shortfall_bps = (total / total_value * 10000) if total_value > 0 else 0

        result = ImplementationShortfall(
            total,
            total_shortfall_bps,
            delay_cost,
            timing_cost,
            market_impact,
            opportunity_cost,
        )
        if total > 0:
            result.delay_cost_pct = delay_cost / total
            result.timing_cost_pct = timing_cost / total
            result.market_impact_pct = market_impact / total
            result.opportunity_cost_pct = opportunity_cost / total
        return result

    def benchmark_comparison(
        self,
        executions: Optional[List[TradeExecution]] = None,
        symbol: Optional[str] = None,
    ) -> BenchmarkComparison:
        """Compare executions against multiple benchmarks."""
        execs = executions or self.get_executions(symbol=symbol)
        if not execs:
            return BenchmarkComparison(symbol or "", 0.0, 0, 0.0)

        total_value = sum(e.execution_value for e in execs)
        total_qty = sum(e.filled_quantity for e in execs)
        avg_price = total_value / total_qty if total_qty > 0 else 0

        buy_qty = sum(e.filled_quantity for e in execs if e.is_buy)
        sell_qty = sum(e.filled_quantity for e in execs if not e.is_buy)
        side = "buy" if buy_qty >= sell_qty else "sell"

        comparison = BenchmarkComparison(
            execs[0].symbol if execs else "", avg_price, total_qty, total_value
        )

        vwaps = [e.vwap for e in execs if e.vwap]
        if vwaps:
            comparison.add_benchmark("vwap", np.mean(vwaps), side)

        twaps = [e.twap for e in execs if e.twap]
        if twaps:
            comparison.add_benchmark("twap", np.mean(twaps), side)

        arrivals = [e.arrival_price for e in execs if e.arrival_price]
        if arrivals:
            comparison.add_benchmark("arrival", np.mean(arrivals), side)

        closes = [e.close_price for e in execs if e.close_price]
        if closes:
            comparison.add_benchmark("close", np.mean(closes), side)

        midpoints = [e.midpoint_price for e in execs if e.midpoint_price]
        if midpoints:
            comparison.add_benchmark("midpoint", np.mean(midpoints), side)

        return comparison

    def calculate_quality_score(
        self,
        executions: Optional[List[TradeExecution]] = None,
    ) -> ExecutionQualityScore:
        """Calculate execution quality score (0-100)."""
        execs = executions or self.executions
        if not execs:
            return ExecutionQualityScore(0.0, ExecutionQuality.VERY_POOR)

        slippages = [
            e.slippage_vs_arrival for e in execs if e.slippage_vs_arrival is not None
        ]
        if slippages:
            avg_slippage = np.mean(slippages)
            slippage_score = max(0, 100 - abs(avg_slippage) * 2)
        else:
            slippage_score = 50.0
            avg_slippage = 0.0

        fill_rates = [e.fill_rate for e in execs]
        avg_fill_rate = np.mean(fill_rates)
        fill_rate_score = avg_fill_rate * 100

        latencies = []
        for e in execs:
            if e.order_time:
                latency = (e.timestamp - e.order_time).total_seconds() * 1000
                latencies.append(latency)
        if latencies:
            avg_latency = np.mean(latencies)
            timing_score = max(0, 100 - avg_latency / 100)
        else:
            timing_score = 75.0

        spread_captures = [
            e.spread_capture for e in execs if e.spread_capture is not None
        ]
        if spread_captures:
            avg_spread_capture = np.mean(spread_captures)
            cost_score = avg_spread_capture * 100
        else:
            cost_score = 50.0

        vwap_beats = sum(
            1
            for e in execs
            if e.slippage_vs_vwap is not None and e.slippage_vs_vwap < 0
        )
        vwap_total = sum(1 for e in execs if e.slippage_vs_vwap is not None)
        if vwap_total > 0:
            benchmark_beat_rate = vwap_beats / vwap_total
            benchmark_score = benchmark_beat_rate * 100
        else:
            benchmark_beat_rate = 0.0
            benchmark_score = 50.0

        overall_score = (
            0.30 * slippage_score
            + 0.25 * fill_rate_score
            + 0.15 * timing_score
            + 0.15 * cost_score
            + 0.15 * benchmark_score
        )

        if overall_score >= 85:
            grade = ExecutionQuality.EXCELLENT
        elif overall_score >= 70:
            grade = ExecutionQuality.GOOD
        elif overall_score >= 55:
            grade = ExecutionQuality.FAIR
        elif overall_score >= 40:
            grade = ExecutionQuality.POOR
        else:
            grade = ExecutionQuality.VERY_POOR

        return ExecutionQualityScore(
            overall_score,
            grade,
            slippage_score,
            fill_rate_score,
            timing_score,
            cost_score,
            benchmark_score,
            len(execs),
            sum(e.filled_quantity for e in execs),
            avg_slippage,
            avg_fill_rate,
            benchmark_beat_rate,
        )

    def analyze_slippage(
        self,
        symbol: Optional[str] = None,
        executions: Optional[List[TradeExecution]] = None,
    ) -> SlippageAnalysis:
        """Detailed slippage analysis."""
        execs = executions or self.get_executions(symbol=symbol)
        if not execs:
            return SlippageAnalysis(symbol or "", datetime.now(), datetime.now(), 0)

        slippages_bps = [
            e.slippage_vs_arrival for e in execs if e.slippage_vs_arrival is not None
        ]
        analysis = SlippageAnalysis(
            execs[0].symbol if execs else "",
            min(e.timestamp for e in execs),
            max(e.timestamp for e in execs),
            len(execs),
        )

        if slippages_bps:
            analysis.avg_slippage_bps = np.mean(slippages_bps)
            analysis.median_slippage_bps = np.median(slippages_bps)
            analysis.std_slippage_bps = np.std(slippages_bps)
            analysis.percentile_95_bps = np.percentile(slippages_bps, 95)
            analysis.percentile_99_bps = np.percentile(slippages_bps, 99)

        buys = [e for e in execs if e.is_buy and e.slippage_vs_arrival is not None]
        sells = [e for e in execs if not e.is_buy and e.slippage_vs_arrival is not None]
        if buys:
            analysis.buy_avg_slippage_bps = np.mean(
                [e.slippage_vs_arrival for e in buys]
            )
        if sells:
            analysis.sell_avg_slippage_bps = np.mean(
                [e.slippage_vs_arrival for e in sells]
            )

        small = [
            e for e in execs if e.quantity < 100 and e.slippage_vs_arrival is not None
        ]
        medium = [
            e
            for e in execs
            if 100 <= e.quantity <= 1000 and e.slippage_vs_arrival is not None
        ]
        large = [
            e for e in execs if e.quantity > 1000 and e.slippage_vs_arrival is not None
        ]
        if small:
            analysis.small_order_slippage_bps = np.mean(
                [e.slippage_vs_arrival for e in small]
            )
        if medium:
            analysis.medium_order_slippage_bps = np.mean(
                [e.slippage_vs_arrival for e in medium]
            )
        if large:
            analysis.large_order_slippage_bps = np.mean(
                [e.slippage_vs_arrival for e in large]
            )

        morning = [
            e
            for e in execs
            if time(9, 30) <= e.timestamp.time() < time(11, 0)
            and e.slippage_vs_arrival is not None
        ]
        midday = [
            e
            for e in execs
            if time(11, 0) <= e.timestamp.time() < time(14, 0)
            and e.slippage_vs_arrival is not None
        ]
        afternoon = [
            e
            for e in execs
            if time(14, 0) <= e.timestamp.time() < time(16, 0)
            and e.slippage_vs_arrival is not None
        ]
        if morning:
            analysis.morning_slippage_bps = np.mean(
                [e.slippage_vs_arrival for e in morning]
            )
        if midday:
            analysis.midday_slippage_bps = np.mean(
                [e.slippage_vs_arrival for e in midday]
            )
        if afternoon:
            analysis.afternoon_slippage_bps = np.mean(
                [e.slippage_vs_arrival for e in afternoon]
            )

        algo_groups: Dict[str, List[float]] = {}
        for e in execs:
            if e.algo_type and e.slippage_vs_arrival is not None:
                if e.algo_type not in algo_groups:
                    algo_groups[e.algo_type] = []
                algo_groups[e.algo_type].append(e.slippage_vs_arrival)
        analysis.algo_slippage = {
            algo: np.mean(slips) for algo, slips in algo_groups.items()
        }

        return analysis

    def analyze_fill_quality(
        self,
        executions: Optional[List[TradeExecution]] = None,
    ) -> FillAnalysis:
        """Analyze fill rates."""
        execs = executions or self.executions
        if not execs:
            return FillAnalysis()

        analysis = FillAnalysis(
            len(execs),
            sum(e.quantity for e in execs),
            sum(e.filled_quantity for e in execs),
        )

        complete_fills = sum(1 for e in execs if e.fill_rate >= 1.0)
        analysis.order_fill_rate = complete_fills / len(execs)
        if analysis.total_quantity_ordered > 0:
            analysis.quantity_fill_rate = (
                analysis.total_quantity_filled / analysis.total_quantity_ordered
            )

        small = [e for e in execs if e.quantity < 100]
        medium = [e for e in execs if 100 <= e.quantity <= 1000]
        large = [e for e in execs if e.quantity > 1000]
        if small:
            analysis.small_fill_rate = np.mean([e.fill_rate for e in small])
        if medium:
            analysis.medium_fill_rate = np.mean([e.fill_rate for e in medium])
        if large:
            analysis.large_fill_rate = np.mean([e.fill_rate for e in large])

        fill_times = []
        for e in execs:
            if e.order_time:
                fill_time = (e.timestamp - e.order_time).total_seconds() * 1000
                fill_times.append(fill_time)
        if fill_times:
            analysis.avg_fill_time_ms = np.mean(fill_times)
            analysis.median_fill_time_ms = np.median(fill_times)

        return analysis

    def estimate_market_impact(
        self,
        executions: Optional[List[TradeExecution]] = None,
        avg_daily_volume: int = 1000000,
        volatility: float = 0.02,
        spread_bps: float = 10.0,
    ) -> MarketImpactAnalysis:
        """Estimate market impact using Almgren-Chriss model."""
        execs = executions or self.executions
        if not execs or avg_daily_volume == 0:
            return MarketImpactAnalysis("", 0, avg_daily_volume)

        total_volume = sum(e.filled_quantity for e in execs)
        total_value = sum(e.execution_value for e in execs)
        participation = total_volume / avg_daily_volume

        eta = 0.1
        gamma = 0.1
        temp_impact = eta * volatility * np.sqrt(participation) * 10000
        perm_impact = gamma * participation * 10000
        total_impact = temp_impact + perm_impact
        impact_cost = total_value * total_impact / 10000

        return MarketImpactAnalysis(
            execs[0].symbol if execs else "",
            total_volume,
            avg_daily_volume,
            participation,
            temp_impact,
            perm_impact,
            total_impact,
            impact_cost,
            volatility,
            spread_bps,
        )

    def trade_cost_analysis(
        self,
        symbol: Optional[str] = None,
        executions: Optional[List[TradeExecution]] = None,
        commission_per_share: float = 0.005,
        exchange_fee_per_share: float = 0.003,
        clearing_fee_per_share: float = 0.001,
    ) -> TradeCostAnalysis:
        """Comprehensive trade cost analysis."""
        execs = executions or self.get_executions(symbol=symbol)
        if not execs:
            return TradeCostAnalysis(symbol or "", datetime.now(), datetime.now())

        tca = TradeCostAnalysis(
            execs[0].symbol if execs else "",
            min(e.timestamp for e in execs),
            max(e.timestamp for e in execs),
            sum(e.filled_quantity for e in execs),
            sum(e.execution_value for e in execs),
            len(execs),
        )

        tca.commission = tca.total_quantity * commission_per_share
        tca.exchange_fees = tca.total_quantity * exchange_fee_per_share
        tca.clearing_fees = tca.total_quantity * clearing_fee_per_share
        tca.total_explicit_costs = (
            tca.commission + tca.exchange_fees + tca.clearing_fees
        )

        slippages = [
            e.slippage_vs_arrival for e in execs if e.slippage_vs_arrival is not None
        ]
        if slippages:
            avg_slippage_bps = np.mean([abs(s) for s in slippages])
            tca.spread_cost = tca.total_value * avg_slippage_bps / 10000 * 0.3
            tca.market_impact = tca.total_value * avg_slippage_bps / 10000 * 0.5
            tca.timing_cost = tca.total_value * avg_slippage_bps / 10000 * 0.2

        unfilled = sum(e.quantity - e.filled_quantity for e in execs)
        if unfilled > 0:
            avg_price = (
                tca.total_value / tca.total_quantity if tca.total_quantity > 0 else 0
            )
            tca.opportunity_cost = unfilled * avg_price * 0.001

        tca.total_implicit_costs = (
            tca.spread_cost + tca.market_impact + tca.timing_cost + tca.opportunity_cost
        )
        tca.total_costs = tca.total_explicit_costs + tca.total_implicit_costs
        if tca.total_quantity > 0:
            tca.cost_per_share = tca.total_costs / tca.total_quantity
        if tca.total_value > 0:
            tca.cost_bps = tca.total_costs / tca.total_value * 10000

        return tca

    def calculate_metrics(
        self,
        executions: Optional[List[TradeExecution]] = None,
    ) -> ExecutionMetrics:
        """Calculate aggregated execution metrics."""
        execs = executions or self.executions
        if not execs:
            return ExecutionMetrics()

        metrics = ExecutionMetrics(
            len(execs),
            sum(e.filled_quantity for e in execs),
            sum(e.execution_value for e in execs),
        )

        slippages = [
            e.slippage_vs_arrival for e in execs if e.slippage_vs_arrival is not None
        ]
        if slippages:
            metrics.avg_slippage_bps = np.mean(slippages)
            metrics.median_slippage_bps = np.median(slippages)
            metrics.slippage_std_bps = np.std(slippages)
            metrics.max_slippage_bps = max(slippages)

        fill_rates = [e.fill_rate for e in execs]
        metrics.avg_fill_rate = np.mean(fill_rates)
        metrics.complete_fill_pct = (
            sum(1 for e in execs if e.fill_rate >= 1.0) / len(execs) * 100
        )

        vwap_execs = [e for e in execs if e.slippage_vs_vwap is not None]
        if vwap_execs:
            metrics.vwap_beat_rate = sum(
                1 for e in vwap_execs if e.slippage_vs_vwap < 0
            ) / len(vwap_execs)

        quality = self.calculate_quality_score(execs)
        metrics.quality_score = quality.overall_score
        metrics.quality_grade = quality.grade.value

        return metrics

    def generate_report(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> ExecutionReport:
        """Generate comprehensive execution report."""
        execs = self.get_executions(start_date=start_date, end_date=end_date)
        if not execs:
            return ExecutionReport(
                datetime.now(), start_date or datetime.now(), end_date or datetime.now()
            )

        report = ExecutionReport(
            datetime.now(),
            min(e.timestamp for e in execs),
            max(e.timestamp for e in execs),
            self.calculate_metrics(execs),
            self.analyze_slippage(executions=execs),
            self.analyze_fill_quality(execs),
            self.estimate_market_impact(execs),
            self.trade_cost_analysis(executions=execs),
            self.calculate_quality_score(execs),
        )

        symbols = {e.symbol for e in execs}
        for symbol in symbols:
            symbol_execs = [e for e in execs if e.symbol == symbol]
            report.symbol_metrics[symbol] = self.calculate_metrics(symbol_execs)

        return report

    def clear(self):
        """Clear all executions."""
        self.executions = []
