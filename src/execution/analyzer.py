"""
Execution Analyzer
==================
Analyzes trade execution quality and costs.

Features:
- Slippage measurement
- Fill rate analysis
- Execution cost tracking
- Time-of-day analysis
- Market impact estimation
"""

from dataclasses import dataclass, field
from datetime import datetime, time
from enum import Enum
from typing import Dict, List, Optional, Tuple
import numpy as np


class OrderType(Enum):
    """Order type"""
    MARKET = "market"
    LIMIT = "limit"
    STOP = "stop"
    STOP_LIMIT = "stop_limit"


class OrderSide(Enum):
    """Order side"""
    BUY = "buy"
    SELL = "sell"


class FillStatus(Enum):
    """Fill status"""
    FILLED = "filled"
    PARTIAL = "partial"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


@dataclass
class ExecutionRecord:
    """Records a single trade execution"""
    execution_id: str
    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: int
    expected_price: float
    filled_price: float
    filled_quantity: int
    timestamp: datetime
    fill_status: FillStatus = FillStatus.FILLED

    # Optional fields
    commission: float = 0.0
    order_time: Optional[datetime] = None
    market_price_at_order: Optional[float] = None

    @property
    def slippage(self) -> float:
        """Calculate slippage (positive = unfavorable)"""
        if self.side == OrderSide.BUY:
            return self.filled_price - self.expected_price
        else:
            return self.expected_price - self.filled_price

    @property
    def slippage_pct(self) -> float:
        """Slippage as percentage of expected price"""
        if self.expected_price == 0:
            return 0.0
        return (self.slippage / self.expected_price) * 100

    @property
    def slippage_bps(self) -> float:
        """Slippage in basis points"""
        return self.slippage_pct * 100

    @property
    def fill_rate(self) -> float:
        """Fill rate (0-1)"""
        if self.quantity == 0:
            return 0.0
        return self.filled_quantity / self.quantity

    @property
    def is_complete_fill(self) -> bool:
        """Check if fully filled"""
        return self.filled_quantity == self.quantity

    @property
    def execution_value(self) -> float:
        """Total value of execution"""
        return self.filled_price * self.filled_quantity

    @property
    def total_cost(self) -> float:
        """Total cost including slippage and commission"""
        return abs(self.slippage * self.filled_quantity) + self.commission

    @property
    def latency_ms(self) -> Optional[float]:
        """Latency in milliseconds if order_time available"""
        if self.order_time is None:
            return None
        delta = self.timestamp - self.order_time
        return delta.total_seconds() * 1000

    def to_dict(self) -> Dict:
        return {
            "execution_id": self.execution_id,
            "symbol": self.symbol,
            "side": self.side.value,
            "order_type": self.order_type.value,
            "quantity": self.quantity,
            "filled_quantity": self.filled_quantity,
            "expected_price": round(self.expected_price, 4),
            "filled_price": round(self.filled_price, 4),
            "slippage": round(self.slippage, 4),
            "slippage_bps": round(self.slippage_bps, 2),
            "fill_rate": round(self.fill_rate, 4),
            "commission": round(self.commission, 4),
            "total_cost": round(self.total_cost, 4),
            "fill_status": self.fill_status.value,
            "timestamp": self.timestamp.isoformat(),
            "latency_ms": self.latency_ms
        }


@dataclass
class ExecutionStats:
    """Aggregated execution statistics"""
    total_executions: int = 0
    total_volume: int = 0
    total_value: float = 0.0

    # Slippage metrics
    total_slippage: float = 0.0
    avg_slippage: float = 0.0
    avg_slippage_bps: float = 0.0
    max_slippage: float = 0.0
    min_slippage: float = 0.0
    slippage_std: float = 0.0

    # Fill metrics
    avg_fill_rate: float = 0.0
    complete_fills: int = 0
    partial_fills: int = 0
    rejected: int = 0

    # Cost metrics
    total_commission: float = 0.0
    total_cost: float = 0.0
    avg_cost_per_share: float = 0.0

    # Latency
    avg_latency_ms: Optional[float] = None
    max_latency_ms: Optional[float] = None

    def to_dict(self) -> Dict:
        return {
            "total_executions": self.total_executions,
            "total_volume": self.total_volume,
            "total_value": round(self.total_value, 2),
            "total_slippage": round(self.total_slippage, 2),
            "avg_slippage": round(self.avg_slippage, 4),
            "avg_slippage_bps": round(self.avg_slippage_bps, 2),
            "max_slippage": round(self.max_slippage, 4),
            "min_slippage": round(self.min_slippage, 4),
            "slippage_std": round(self.slippage_std, 4),
            "avg_fill_rate": round(self.avg_fill_rate, 4),
            "complete_fills_pct": round(self.complete_fills / max(1, self.total_executions) * 100, 1),
            "total_commission": round(self.total_commission, 2),
            "total_cost": round(self.total_cost, 2),
            "avg_cost_per_share": round(self.avg_cost_per_share, 4),
            "avg_latency_ms": round(self.avg_latency_ms, 1) if self.avg_latency_ms else None
        }


@dataclass
class SlippageReport:
    """Detailed slippage analysis"""
    symbol: str
    period_start: datetime
    period_end: datetime
    total_executions: int

    # By side
    buy_slippage_avg: float = 0.0
    sell_slippage_avg: float = 0.0

    # By order type
    market_order_slippage: float = 0.0
    limit_order_slippage: float = 0.0

    # By time of day
    morning_slippage: float = 0.0  # 9:30-11:00
    midday_slippage: float = 0.0   # 11:00-14:00
    afternoon_slippage: float = 0.0  # 14:00-16:00

    # By volume
    small_order_slippage: float = 0.0  # < 100 shares
    medium_order_slippage: float = 0.0  # 100-1000 shares
    large_order_slippage: float = 0.0  # > 1000 shares

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "period": f"{self.period_start.date()} to {self.period_end.date()}",
            "total_executions": self.total_executions,
            "by_side": {
                "buy_slippage_bps": round(self.buy_slippage_avg * 100, 2),
                "sell_slippage_bps": round(self.sell_slippage_avg * 100, 2)
            },
            "by_order_type": {
                "market_order_bps": round(self.market_order_slippage * 100, 2),
                "limit_order_bps": round(self.limit_order_slippage * 100, 2)
            },
            "by_time_of_day": {
                "morning_bps": round(self.morning_slippage * 100, 2),
                "midday_bps": round(self.midday_slippage * 100, 2),
                "afternoon_bps": round(self.afternoon_slippage * 100, 2)
            },
            "by_order_size": {
                "small_bps": round(self.small_order_slippage * 100, 2),
                "medium_bps": round(self.medium_order_slippage * 100, 2),
                "large_bps": round(self.large_order_slippage * 100, 2)
            }
        }


class ExecutionAnalyzer:
    """
    Analyzes trade execution quality.

    Features:
    - Track execution records
    - Calculate slippage metrics
    - Analyze fill quality
    - Time-of-day analysis
    - Cost tracking
    """

    def __init__(self):
        self.executions: List[ExecutionRecord] = []

    def add_execution(
        self,
        execution_id: str,
        symbol: str,
        side: str,
        order_type: str,
        quantity: int,
        expected_price: float,
        filled_price: float,
        filled_quantity: int,
        timestamp: datetime,
        commission: float = 0.0,
        order_time: Optional[datetime] = None,
        fill_status: str = "filled"
    ) -> ExecutionRecord:
        """
        Add an execution record.

        Args:
            execution_id: Unique execution ID
            symbol: Trading symbol
            side: 'buy' or 'sell'
            order_type: 'market', 'limit', 'stop', 'stop_limit'
            quantity: Ordered quantity
            expected_price: Expected fill price
            filled_price: Actual fill price
            filled_quantity: Quantity filled
            timestamp: Execution timestamp
            commission: Commission paid
            order_time: Time order was placed
            fill_status: 'filled', 'partial', 'rejected', 'cancelled'

        Returns:
            ExecutionRecord
        """
        record = ExecutionRecord(
            execution_id=execution_id,
            symbol=symbol,
            side=OrderSide(side),
            order_type=OrderType(order_type),
            quantity=quantity,
            expected_price=expected_price,
            filled_price=filled_price,
            filled_quantity=filled_quantity,
            timestamp=timestamp,
            commission=commission,
            order_time=order_time,
            fill_status=FillStatus(fill_status)
        )

        self.executions.append(record)
        return record

    def get_executions(
        self,
        symbol: Optional[str] = None,
        side: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None
    ) -> List[ExecutionRecord]:
        """Filter executions by criteria"""
        results = self.executions

        if symbol:
            results = [e for e in results if e.symbol == symbol]

        if side:
            side_enum = OrderSide(side)
            results = [e for e in results if e.side == side_enum]

        if start_date:
            results = [e for e in results if e.timestamp >= start_date]

        if end_date:
            results = [e for e in results if e.timestamp <= end_date]

        return results

    def calculate_stats(
        self,
        executions: Optional[List[ExecutionRecord]] = None
    ) -> ExecutionStats:
        """
        Calculate execution statistics.

        Args:
            executions: List of executions (uses all if None)

        Returns:
            ExecutionStats
        """
        execs = executions or self.executions

        if not execs:
            return ExecutionStats()

        stats = ExecutionStats()
        stats.total_executions = len(execs)
        stats.total_volume = sum(e.filled_quantity for e in execs)
        stats.total_value = sum(e.execution_value for e in execs)

        # Slippage metrics
        slippages = [e.slippage_pct for e in execs]
        stats.total_slippage = sum(e.slippage * e.filled_quantity for e in execs)
        stats.avg_slippage = np.mean(slippages)
        stats.avg_slippage_bps = stats.avg_slippage * 100
        stats.max_slippage = max(slippages)
        stats.min_slippage = min(slippages)
        stats.slippage_std = np.std(slippages)

        # Fill metrics
        fill_rates = [e.fill_rate for e in execs]
        stats.avg_fill_rate = np.mean(fill_rates)
        stats.complete_fills = sum(1 for e in execs if e.is_complete_fill)
        stats.partial_fills = sum(1 for e in execs if e.fill_status == FillStatus.PARTIAL)
        stats.rejected = sum(1 for e in execs if e.fill_status == FillStatus.REJECTED)

        # Cost metrics
        stats.total_commission = sum(e.commission for e in execs)
        stats.total_cost = sum(e.total_cost for e in execs)
        stats.avg_cost_per_share = stats.total_cost / max(1, stats.total_volume)

        # Latency
        latencies = [e.latency_ms for e in execs if e.latency_ms is not None]
        if latencies:
            stats.avg_latency_ms = np.mean(latencies)
            stats.max_latency_ms = max(latencies)

        return stats

    def slippage_report(
        self,
        symbol: str,
        executions: Optional[List[ExecutionRecord]] = None
    ) -> SlippageReport:
        """
        Generate detailed slippage report for a symbol.

        Args:
            symbol: Symbol to analyze
            executions: Executions to analyze (uses all if None)

        Returns:
            SlippageReport
        """
        execs = executions or self.get_executions(symbol=symbol)

        if not execs:
            return SlippageReport(
                symbol=symbol,
                period_start=datetime.now(),
                period_end=datetime.now(),
                total_executions=0
            )

        report = SlippageReport(
            symbol=symbol,
            period_start=min(e.timestamp for e in execs),
            period_end=max(e.timestamp for e in execs),
            total_executions=len(execs)
        )

        # By side
        buys = [e for e in execs if e.side == OrderSide.BUY]
        sells = [e for e in execs if e.side == OrderSide.SELL]

        if buys:
            report.buy_slippage_avg = np.mean([e.slippage_pct for e in buys])
        if sells:
            report.sell_slippage_avg = np.mean([e.slippage_pct for e in sells])

        # By order type
        market_orders = [e for e in execs if e.order_type == OrderType.MARKET]
        limit_orders = [e for e in execs if e.order_type == OrderType.LIMIT]

        if market_orders:
            report.market_order_slippage = np.mean([e.slippage_pct for e in market_orders])
        if limit_orders:
            report.limit_order_slippage = np.mean([e.slippage_pct for e in limit_orders])

        # By time of day
        morning = [e for e in execs if time(9, 30) <= e.timestamp.time() < time(11, 0)]
        midday = [e for e in execs if time(11, 0) <= e.timestamp.time() < time(14, 0)]
        afternoon = [e for e in execs if time(14, 0) <= e.timestamp.time() < time(16, 0)]

        if morning:
            report.morning_slippage = np.mean([e.slippage_pct for e in morning])
        if midday:
            report.midday_slippage = np.mean([e.slippage_pct for e in midday])
        if afternoon:
            report.afternoon_slippage = np.mean([e.slippage_pct for e in afternoon])

        # By order size
        small = [e for e in execs if e.quantity < 100]
        medium = [e for e in execs if 100 <= e.quantity <= 1000]
        large = [e for e in execs if e.quantity > 1000]

        if small:
            report.small_order_slippage = np.mean([e.slippage_pct for e in small])
        if medium:
            report.medium_order_slippage = np.mean([e.slippage_pct for e in medium])
        if large:
            report.large_order_slippage = np.mean([e.slippage_pct for e in large])

        return report

    def vwap_analysis(
        self,
        executions: List[ExecutionRecord],
        vwap_price: float
    ) -> Dict:
        """
        Analyze execution vs VWAP.

        Args:
            executions: Executions to analyze
            vwap_price: VWAP benchmark price

        Returns:
            Analysis dict
        """
        if not executions:
            return {"error": "No executions"}

        total_value = sum(e.execution_value for e in executions)
        total_qty = sum(e.filled_quantity for e in executions)

        if total_qty == 0:
            return {"error": "No volume"}

        avg_execution_price = total_value / total_qty
        vwap_deviation = avg_execution_price - vwap_price
        vwap_deviation_pct = (vwap_deviation / vwap_price) * 100

        # Count beats/misses
        beats = sum(1 for e in executions if
                   (e.side == OrderSide.BUY and e.filled_price < vwap_price) or
                   (e.side == OrderSide.SELL and e.filled_price > vwap_price))

        return {
            "vwap_price": round(vwap_price, 4),
            "avg_execution_price": round(avg_execution_price, 4),
            "vwap_deviation": round(vwap_deviation, 4),
            "vwap_deviation_pct": round(vwap_deviation_pct, 4),
            "vwap_deviation_bps": round(vwap_deviation_pct * 100, 2),
            "beats_vwap": beats,
            "total_executions": len(executions),
            "beat_rate": round(beats / len(executions) * 100, 1)
        }

    def market_impact_estimate(
        self,
        executions: List[ExecutionRecord],
        avg_daily_volume: int
    ) -> Dict:
        """
        Estimate market impact of executions.

        Args:
            executions: Executions to analyze
            avg_daily_volume: Average daily volume for the symbol

        Returns:
            Market impact analysis
        """
        if not executions or avg_daily_volume == 0:
            return {"error": "Invalid input"}

        total_qty = sum(e.filled_quantity for e in executions)
        pct_of_adv = (total_qty / avg_daily_volume) * 100

        # Simple square-root market impact model
        # Impact = k * sqrt(volume / ADV)
        # Using typical k = 0.5 for liquid stocks
        k = 0.5
        estimated_impact_pct = k * np.sqrt(total_qty / avg_daily_volume) * 100

        return {
            "total_volume": total_qty,
            "avg_daily_volume": avg_daily_volume,
            "pct_of_adv": round(pct_of_adv, 4),
            "estimated_impact_bps": round(estimated_impact_pct * 100, 2),
            "participation_rate_category": self._categorize_participation(pct_of_adv)
        }

    def _categorize_participation(self, pct_of_adv: float) -> str:
        """Categorize participation rate"""
        if pct_of_adv < 1:
            return "minimal"
        elif pct_of_adv < 5:
            return "low"
        elif pct_of_adv < 10:
            return "moderate"
        elif pct_of_adv < 20:
            return "high"
        return "very_high"

    def best_execution_times(
        self,
        symbol: Optional[str] = None
    ) -> Dict:
        """
        Analyze best times for execution.

        Args:
            symbol: Optional symbol filter

        Returns:
            Time-of-day analysis
        """
        execs = self.get_executions(symbol=symbol)

        if not execs:
            return {"error": "No executions"}

        # Group by hour
        by_hour: Dict[int, List[float]] = {}
        for e in execs:
            hour = e.timestamp.hour
            if hour not in by_hour:
                by_hour[hour] = []
            by_hour[hour].append(e.slippage_pct)

        # Calculate average slippage per hour
        hourly_slippage = {
            hour: np.mean(slippages)
            for hour, slippages in by_hour.items()
        }

        if not hourly_slippage:
            return {"error": "No data"}

        best_hour = min(hourly_slippage, key=hourly_slippage.get)
        worst_hour = max(hourly_slippage, key=hourly_slippage.get)

        return {
            "best_hour": best_hour,
            "best_hour_slippage_bps": round(hourly_slippage[best_hour] * 100, 2),
            "worst_hour": worst_hour,
            "worst_hour_slippage_bps": round(hourly_slippage[worst_hour] * 100, 2),
            "hourly_slippage_bps": {
                h: round(s * 100, 2) for h, s in sorted(hourly_slippage.items())
            }
        }

    def fill_quality_analysis(self) -> Dict:
        """Analyze fill quality across all executions"""
        if not self.executions:
            return {"error": "No executions"}

        execs = self.executions

        # By order type
        by_type: Dict[OrderType, List[ExecutionRecord]] = {}
        for e in execs:
            if e.order_type not in by_type:
                by_type[e.order_type] = []
            by_type[e.order_type].append(e)

        type_stats = {}
        for order_type, type_execs in by_type.items():
            type_stats[order_type.value] = {
                "count": len(type_execs),
                "avg_fill_rate": round(np.mean([e.fill_rate for e in type_execs]), 4),
                "complete_fill_pct": round(
                    sum(1 for e in type_execs if e.is_complete_fill) / len(type_execs) * 100, 1
                ),
                "avg_slippage_bps": round(
                    np.mean([e.slippage_bps for e in type_execs]), 2
                )
            }

        return {
            "total_executions": len(execs),
            "overall_fill_rate": round(np.mean([e.fill_rate for e in execs]), 4),
            "overall_complete_fill_pct": round(
                sum(1 for e in execs if e.is_complete_fill) / len(execs) * 100, 1
            ),
            "by_order_type": type_stats
        }

    def summary(self) -> Dict:
        """Generate execution summary"""
        stats = self.calculate_stats()

        # Symbols traded
        symbols = set(e.symbol for e in self.executions)

        return {
            "total_executions": stats.total_executions,
            "total_volume": stats.total_volume,
            "total_value": round(stats.total_value, 2),
            "symbols_traded": len(symbols),
            "avg_slippage_bps": round(stats.avg_slippage_bps, 2),
            "total_cost": round(stats.total_cost, 2),
            "avg_fill_rate": round(stats.avg_fill_rate * 100, 1),
            "complete_fills_pct": round(stats.complete_fills / max(1, stats.total_executions) * 100, 1)
        }

    def clear(self):
        """Clear all execution records"""
        self.executions = []
