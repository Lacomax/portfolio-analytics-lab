"""
Drawdown Manager
================
Track and manage drawdowns for risk control.

Features:
- Peak-to-trough drawdown tracking
- Drawdown duration analysis
- Recovery time estimation
- Risk alerts and circuit breakers
- Underwater equity analysis
- Position-level drawdown tracking
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, List, Optional, Callable, Tuple
import numpy as np
from collections import deque


class DrawdownSeverity(Enum):
    """Drawdown severity levels."""
    NORMAL = "normal"       # Below warning threshold
    WARNING = "warning"     # Above warning, below critical
    CRITICAL = "critical"   # Above critical threshold
    CIRCUIT_BREAKER = "circuit_breaker"  # Trading halted


class RecoveryStatus(Enum):
    """Recovery status."""
    IN_DRAWDOWN = "in_drawdown"
    RECOVERING = "recovering"
    RECOVERED = "recovered"


@dataclass
class DrawdownEvent:
    """Single drawdown event with full tracking."""
    start_date: datetime
    start_value: float  # Peak value
    trough_date: Optional[datetime] = None
    trough_value: Optional[float] = None
    end_date: Optional[datetime] = None
    end_value: Optional[float] = None
    max_drawdown: float = 0.0  # Peak drawdown during event
    max_drawdown_pct: float = 0.0
    duration_days: int = 0
    recovery_days: Optional[int] = None
    is_active: bool = True

    @property
    def current_drawdown(self) -> float:
        """Current drawdown from peak."""
        if self.trough_value is None:
            return 0.0
        return self.start_value - self.trough_value

    @property
    def current_drawdown_pct(self) -> float:
        """Current drawdown percentage."""
        if self.start_value == 0:
            return 0.0
        return (self.current_drawdown / self.start_value) * 100

    @property
    def total_duration_days(self) -> int:
        """Total duration including recovery."""
        if self.end_date and self.start_date:
            return (self.end_date - self.start_date).days
        elif self.start_date:
            return (datetime.now() - self.start_date).days
        return 0

    def to_dict(self) -> Dict:
        return {
            "start_date": self.start_date.isoformat(),
            "start_value": round(self.start_value, 2),
            "trough_date": self.trough_date.isoformat() if self.trough_date else None,
            "trough_value": round(self.trough_value, 2) if self.trough_value else None,
            "end_date": self.end_date.isoformat() if self.end_date else None,
            "max_drawdown": round(self.max_drawdown, 2),
            "max_drawdown_pct": round(self.max_drawdown_pct, 2),
            "duration_days": self.duration_days,
            "recovery_days": self.recovery_days,
            "is_active": self.is_active,
            "total_duration_days": self.total_duration_days
        }


@dataclass
class DrawdownMetrics:
    """Comprehensive drawdown statistics."""
    current_drawdown: float
    current_drawdown_pct: float
    max_drawdown: float
    max_drawdown_pct: float
    average_drawdown_pct: float
    num_drawdowns: int
    longest_drawdown_days: int
    average_drawdown_days: float
    average_recovery_days: float
    current_underwater_days: int
    peak_value: float
    current_value: float
    severity: DrawdownSeverity
    calmar_ratio: Optional[float] = None
    ulcer_index: Optional[float] = None

    def to_dict(self) -> Dict:
        return {
            "current_drawdown": round(self.current_drawdown, 2),
            "current_drawdown_pct": round(self.current_drawdown_pct, 2),
            "max_drawdown": round(self.max_drawdown, 2),
            "max_drawdown_pct": round(self.max_drawdown_pct, 2),
            "average_drawdown_pct": round(self.average_drawdown_pct, 2),
            "num_drawdowns": self.num_drawdowns,
            "longest_drawdown_days": self.longest_drawdown_days,
            "average_drawdown_days": round(self.average_drawdown_days, 1),
            "average_recovery_days": round(self.average_recovery_days, 1),
            "current_underwater_days": self.current_underwater_days,
            "peak_value": round(self.peak_value, 2),
            "current_value": round(self.current_value, 2),
            "severity": self.severity.value,
            "calmar_ratio": round(self.calmar_ratio, 2) if self.calmar_ratio else None,
            "ulcer_index": round(self.ulcer_index, 4) if self.ulcer_index else None
        }


@dataclass
class PositionDrawdown:
    """Drawdown tracking for a single position."""
    symbol: str
    entry_price: float
    entry_date: datetime
    peak_price: float = 0.0
    peak_date: Optional[datetime] = None
    current_price: float = 0.0
    max_drawdown_pct: float = 0.0
    current_drawdown_pct: float = 0.0
    unrealized_pnl_pct: float = 0.0

    def __post_init__(self):
        if self.peak_price == 0:
            self.peak_price = self.entry_price
            self.peak_date = self.entry_date

    def update(self, price: float):
        """Update position with new price."""
        self.current_price = price

        # Update peak
        if price > self.peak_price:
            self.peak_price = price
            self.peak_date = datetime.now()

        # Calculate drawdown from peak
        if self.peak_price > 0:
            self.current_drawdown_pct = ((self.peak_price - price) / self.peak_price) * 100
            self.max_drawdown_pct = max(self.max_drawdown_pct, self.current_drawdown_pct)

        # Calculate unrealized P&L
        if self.entry_price > 0:
            self.unrealized_pnl_pct = ((price - self.entry_price) / self.entry_price) * 100

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "entry_price": round(self.entry_price, 4),
            "peak_price": round(self.peak_price, 4),
            "current_price": round(self.current_price, 4),
            "current_drawdown_pct": round(self.current_drawdown_pct, 2),
            "max_drawdown_pct": round(self.max_drawdown_pct, 2),
            "unrealized_pnl_pct": round(self.unrealized_pnl_pct, 2)
        }


@dataclass
class RiskAlert:
    """Risk alert from drawdown breach."""
    timestamp: datetime
    alert_type: str  # "warning", "critical", "circuit_breaker"
    message: str
    drawdown_pct: float
    threshold_pct: float
    symbol: Optional[str] = None  # None for portfolio-level

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "alert_type": self.alert_type,
            "message": self.message,
            "drawdown_pct": round(self.drawdown_pct, 2),
            "threshold_pct": round(self.threshold_pct, 2),
            "symbol": self.symbol
        }


class DrawdownManager:
    """
    Manage and monitor portfolio drawdowns.

    Usage:
        manager = DrawdownManager(
            warning_threshold=5.0,
            critical_threshold=10.0,
            circuit_breaker_threshold=15.0
        )

        # Update with portfolio value
        manager.update_value(100000)
        manager.update_value(95000)  # 5% drawdown

        # Get metrics
        metrics = manager.get_metrics()

        # Check severity
        if metrics.severity == DrawdownSeverity.WARNING:
            reduce_risk()
    """

    def __init__(
        self,
        warning_threshold: float = 5.0,
        critical_threshold: float = 10.0,
        circuit_breaker_threshold: float = 15.0,
        position_warning_threshold: float = 8.0,
        min_drawdown_threshold: float = 0.5,  # Minimum to count as drawdown
        history_size: int = 1000
    ):
        """
        Initialize drawdown manager.

        Args:
            warning_threshold: Warning threshold (%)
            critical_threshold: Critical threshold (%)
            circuit_breaker_threshold: Circuit breaker threshold (%)
            position_warning_threshold: Position-level warning (%)
            min_drawdown_threshold: Minimum drawdown to track (%)
            history_size: Max values to store
        """
        self._warning_threshold = warning_threshold
        self._critical_threshold = critical_threshold
        self._circuit_breaker_threshold = circuit_breaker_threshold
        self._position_warning_threshold = position_warning_threshold
        self._min_drawdown_threshold = min_drawdown_threshold
        self._history_size = history_size

        # Portfolio tracking
        self._values: deque = deque(maxlen=history_size)
        self._timestamps: deque = deque(maxlen=history_size)
        self._peak_value: float = 0.0
        self._peak_date: Optional[datetime] = None
        self._current_value: float = 0.0

        # Drawdown events
        self._drawdown_events: List[DrawdownEvent] = []
        self._current_drawdown: Optional[DrawdownEvent] = None

        # Position tracking
        self._positions: Dict[str, PositionDrawdown] = {}

        # Alerts
        self._alerts: List[RiskAlert] = []
        self._last_alert_severity: Optional[DrawdownSeverity] = None

        # Callbacks
        self._callbacks: Dict[str, List[Callable]] = {
            "on_warning": [],
            "on_critical": [],
            "on_circuit_breaker": [],
            "on_recovery": [],
            "on_new_peak": []
        }

        # Circuit breaker state
        self._circuit_breaker_active: bool = False
        self._circuit_breaker_triggered_at: Optional[datetime] = None

    # ==================== Value Updates ====================

    def update_value(
        self,
        value: float,
        timestamp: Optional[datetime] = None
    ) -> DrawdownSeverity:
        """
        Update portfolio value and check drawdown.

        Args:
            value: Current portfolio value
            timestamp: Optional timestamp (defaults to now)

        Returns:
            Current drawdown severity
        """
        timestamp = timestamp or datetime.now()

        self._values.append(value)
        self._timestamps.append(timestamp)
        self._current_value = value

        # Check for new peak
        if value >= self._peak_value:
            old_peak = self._peak_value
            self._peak_value = value
            self._peak_date = timestamp

            # End current drawdown if recovering
            if self._current_drawdown and self._current_drawdown.is_active:
                self._end_drawdown(value, timestamp)
                self._notify("on_recovery", {"peak": value})

            # New all-time high
            if value > old_peak and old_peak > 0:
                self._notify("on_new_peak", {"value": value, "previous": old_peak})

            return DrawdownSeverity.NORMAL

        # Calculate current drawdown
        drawdown_pct = self._calculate_drawdown_pct(value)

        # Update or start drawdown event
        if drawdown_pct >= self._min_drawdown_threshold:
            if self._current_drawdown is None or not self._current_drawdown.is_active:
                self._start_drawdown(timestamp)

            self._update_drawdown(value, timestamp, drawdown_pct)

        # Determine severity
        severity = self._get_severity(drawdown_pct)

        # Check for alerts
        self._check_alerts(drawdown_pct, severity)

        return severity

    def _calculate_drawdown_pct(self, value: float) -> float:
        """Calculate drawdown percentage from peak."""
        if self._peak_value == 0:
            return 0.0
        return ((self._peak_value - value) / self._peak_value) * 100

    def _start_drawdown(self, timestamp: datetime):
        """Start a new drawdown event."""
        self._current_drawdown = DrawdownEvent(
            start_date=self._peak_date or timestamp,
            start_value=self._peak_value,
            trough_date=None,  # Will be set in _update_drawdown
            trough_value=None  # Will be set in _update_drawdown
        )
        self._drawdown_events.append(self._current_drawdown)

    def _update_drawdown(
        self,
        value: float,
        timestamp: datetime,
        drawdown_pct: float
    ):
        """Update current drawdown event."""
        if not self._current_drawdown:
            return

        dd = self._current_drawdown

        # Update trough if new low
        if dd.trough_value is None or value < dd.trough_value:
            dd.trough_value = value
            dd.trough_date = timestamp
            dd.max_drawdown = dd.start_value - value
            dd.max_drawdown_pct = drawdown_pct

        # Update duration
        dd.duration_days = (timestamp - dd.start_date).days

    def _end_drawdown(self, value: float, timestamp: datetime):
        """End current drawdown event."""
        if not self._current_drawdown:
            return

        dd = self._current_drawdown
        dd.end_date = timestamp
        dd.end_value = value
        dd.is_active = False

        # Calculate recovery days
        if dd.trough_date:
            dd.recovery_days = (timestamp - dd.trough_date).days

    def _get_severity(self, drawdown_pct: float) -> DrawdownSeverity:
        """Get severity level for drawdown."""
        if drawdown_pct >= self._circuit_breaker_threshold:
            return DrawdownSeverity.CIRCUIT_BREAKER
        elif drawdown_pct >= self._critical_threshold:
            return DrawdownSeverity.CRITICAL
        elif drawdown_pct >= self._warning_threshold:
            return DrawdownSeverity.WARNING
        return DrawdownSeverity.NORMAL

    def _check_alerts(self, drawdown_pct: float, severity: DrawdownSeverity):
        """Check and generate alerts."""
        # Only alert on severity changes (upward)
        if severity == self._last_alert_severity:
            return

        if severity == DrawdownSeverity.WARNING and (
            self._last_alert_severity is None or
            self._last_alert_severity == DrawdownSeverity.NORMAL
        ):
            self._generate_alert(
                "warning",
                f"Portfolio drawdown warning: {drawdown_pct:.2f}%",
                drawdown_pct,
                self._warning_threshold
            )
            self._notify("on_warning", {"drawdown_pct": drawdown_pct})

        elif severity == DrawdownSeverity.CRITICAL and (
            self._last_alert_severity in [None, DrawdownSeverity.NORMAL, DrawdownSeverity.WARNING]
        ):
            self._generate_alert(
                "critical",
                f"Portfolio drawdown critical: {drawdown_pct:.2f}%",
                drawdown_pct,
                self._critical_threshold
            )
            self._notify("on_critical", {"drawdown_pct": drawdown_pct})

        elif severity == DrawdownSeverity.CIRCUIT_BREAKER and not self._circuit_breaker_active:
            self._circuit_breaker_active = True
            self._circuit_breaker_triggered_at = datetime.now()
            self._generate_alert(
                "circuit_breaker",
                f"CIRCUIT BREAKER TRIGGERED: {drawdown_pct:.2f}% drawdown",
                drawdown_pct,
                self._circuit_breaker_threshold
            )
            self._notify("on_circuit_breaker", {"drawdown_pct": drawdown_pct})

        self._last_alert_severity = severity

    def _generate_alert(
        self,
        alert_type: str,
        message: str,
        drawdown_pct: float,
        threshold_pct: float,
        symbol: Optional[str] = None
    ):
        """Generate a risk alert."""
        alert = RiskAlert(
            timestamp=datetime.now(),
            alert_type=alert_type,
            message=message,
            drawdown_pct=drawdown_pct,
            threshold_pct=threshold_pct,
            symbol=symbol
        )
        self._alerts.append(alert)

    # ==================== Position Tracking ====================

    def add_position(
        self,
        symbol: str,
        entry_price: float,
        entry_date: Optional[datetime] = None
    ):
        """Add a position to track."""
        self._positions[symbol] = PositionDrawdown(
            symbol=symbol,
            entry_price=entry_price,
            entry_date=entry_date or datetime.now()
        )

    def update_position(self, symbol: str, current_price: float):
        """Update position price."""
        if symbol not in self._positions:
            return

        position = self._positions[symbol]
        position.update(current_price)

        # Check for position-level warning
        if position.current_drawdown_pct >= self._position_warning_threshold:
            self._generate_alert(
                "warning",
                f"{symbol} position drawdown: {position.current_drawdown_pct:.2f}%",
                position.current_drawdown_pct,
                self._position_warning_threshold,
                symbol=symbol
            )

    def remove_position(self, symbol: str):
        """Remove position from tracking."""
        self._positions.pop(symbol, None)

    def get_position_drawdown(self, symbol: str) -> Optional[PositionDrawdown]:
        """Get drawdown info for a position."""
        return self._positions.get(symbol)

    def get_worst_positions(self, n: int = 5) -> List[PositionDrawdown]:
        """Get n positions with worst drawdown."""
        positions = list(self._positions.values())
        return sorted(
            positions,
            key=lambda p: p.current_drawdown_pct,
            reverse=True
        )[:n]

    # ==================== Metrics ====================

    def get_metrics(self) -> DrawdownMetrics:
        """Get comprehensive drawdown metrics."""
        current_dd_pct = self._calculate_drawdown_pct(self._current_value)

        # Analyze historical drawdowns
        completed_drawdowns = [dd for dd in self._drawdown_events if not dd.is_active]

        if completed_drawdowns:
            max_dd_pct = max(dd.max_drawdown_pct for dd in self._drawdown_events)
            max_dd = max(dd.max_drawdown for dd in self._drawdown_events)
            avg_dd_pct = np.mean([dd.max_drawdown_pct for dd in completed_drawdowns])
            longest_days = max(dd.duration_days for dd in self._drawdown_events)
            avg_days = np.mean([dd.duration_days for dd in completed_drawdowns])

            recoveries = [dd.recovery_days for dd in completed_drawdowns if dd.recovery_days is not None]
            avg_recovery = np.mean(recoveries) if recoveries else 0.0
        else:
            # Use current drawdown if no completed ones
            if self._current_drawdown:
                max_dd_pct = self._current_drawdown.max_drawdown_pct
                max_dd = self._current_drawdown.max_drawdown
            else:
                max_dd_pct = current_dd_pct
                max_dd = self._peak_value - self._current_value if self._peak_value > 0 else 0

            avg_dd_pct = current_dd_pct
            longest_days = self._current_drawdown.duration_days if self._current_drawdown else 0
            avg_days = 0.0
            avg_recovery = 0.0

        # Current underwater days
        if self._current_drawdown and self._current_drawdown.is_active:
            underwater_days = (datetime.now() - self._current_drawdown.start_date).days
        else:
            underwater_days = 0

        severity = self._get_severity(current_dd_pct)

        # Calculate Calmar ratio if we have enough data
        calmar = self._calculate_calmar_ratio()

        # Calculate Ulcer Index
        ulcer = self._calculate_ulcer_index()

        return DrawdownMetrics(
            current_drawdown=self._peak_value - self._current_value,
            current_drawdown_pct=current_dd_pct,
            max_drawdown=max_dd,
            max_drawdown_pct=max_dd_pct,
            average_drawdown_pct=avg_dd_pct,
            num_drawdowns=len(self._drawdown_events),
            longest_drawdown_days=longest_days,
            average_drawdown_days=avg_days,
            average_recovery_days=avg_recovery,
            current_underwater_days=underwater_days,
            peak_value=self._peak_value,
            current_value=self._current_value,
            severity=severity,
            calmar_ratio=calmar,
            ulcer_index=ulcer
        )

    def _calculate_calmar_ratio(self) -> Optional[float]:
        """Calculate Calmar ratio (annualized return / max drawdown)."""
        if len(self._values) < 2:
            return None

        values = list(self._values)
        if values[0] <= 0:
            return None

        # Simple return calculation
        total_return = (values[-1] - values[0]) / values[0]

        # Annualize (assume daily data)
        days = len(values)
        if days < 30:
            return None

        annualized_return = (1 + total_return) ** (252 / days) - 1

        # Calculate max drawdown directly (avoid recursion)
        max_dd_pct = 0.0
        for dd in self._drawdown_events:
            if dd.max_drawdown_pct > max_dd_pct:
                max_dd_pct = dd.max_drawdown_pct

        # Also check current drawdown
        current_dd_pct = self._calculate_drawdown_pct(self._current_value)
        max_dd_pct = max(max_dd_pct, current_dd_pct)

        if max_dd_pct <= 0:
            return None

        return annualized_return / (max_dd_pct / 100)

    def _calculate_ulcer_index(self) -> Optional[float]:
        """Calculate Ulcer Index (measure of downside volatility)."""
        if len(self._values) < 10:
            return None

        values = np.array(list(self._values))

        # Calculate running maximum
        running_max = np.maximum.accumulate(values)

        # Calculate drawdowns as percentages
        drawdowns = ((running_max - values) / running_max) * 100

        # Ulcer Index = sqrt(mean(squared drawdowns))
        ulcer_index = np.sqrt(np.mean(drawdowns ** 2))

        return ulcer_index

    # ==================== Analysis ====================

    def get_drawdown_series(self) -> List[Dict]:
        """Get time series of drawdowns."""
        if len(self._values) < 2:
            return []

        values = list(self._values)
        timestamps = list(self._timestamps)

        # Calculate running maximum
        running_max = [values[0]]
        for v in values[1:]:
            running_max.append(max(running_max[-1], v))

        series = []
        for i, (ts, val, peak) in enumerate(zip(timestamps, values, running_max)):
            dd_pct = ((peak - val) / peak * 100) if peak > 0 else 0
            series.append({
                "timestamp": ts.isoformat(),
                "value": round(val, 2),
                "peak": round(peak, 2),
                "drawdown_pct": round(dd_pct, 2)
            })

        return series

    def get_underwater_curve(self) -> List[Dict]:
        """Get underwater equity curve (days in drawdown)."""
        if len(self._values) < 2:
            return []

        values = list(self._values)
        timestamps = list(self._timestamps)

        running_max = values[0]
        days_underwater = 0
        curve = []

        for ts, val in zip(timestamps, values):
            if val >= running_max:
                running_max = val
                days_underwater = 0
            else:
                days_underwater += 1

            dd_pct = ((running_max - val) / running_max * 100) if running_max > 0 else 0

            curve.append({
                "timestamp": ts.isoformat(),
                "days_underwater": days_underwater,
                "drawdown_pct": round(dd_pct, 2)
            })

        return curve

    def get_recovery_analysis(self) -> Dict:
        """Analyze recovery patterns."""
        completed = [dd for dd in self._drawdown_events if not dd.is_active and dd.recovery_days]

        if not completed:
            return {
                "num_recoveries": 0,
                "avg_recovery_days": 0,
                "max_recovery_days": 0,
                "min_recovery_days": 0
            }

        recovery_days = [dd.recovery_days for dd in completed]

        return {
            "num_recoveries": len(completed),
            "avg_recovery_days": round(np.mean(recovery_days), 1),
            "max_recovery_days": max(recovery_days),
            "min_recovery_days": min(recovery_days),
            "median_recovery_days": round(np.median(recovery_days), 1)
        }

    def get_drawdown_events(
        self,
        min_drawdown_pct: float = 0,
        include_active: bool = True
    ) -> List[DrawdownEvent]:
        """
        Get drawdown events meeting criteria.

        Args:
            min_drawdown_pct: Minimum drawdown to include
            include_active: Include current active drawdown

        Returns:
            List of DrawdownEvent objects
        """
        events = []
        for dd in self._drawdown_events:
            if dd.max_drawdown_pct >= min_drawdown_pct:
                if include_active or not dd.is_active:
                    events.append(dd)
        return events

    def estimate_recovery_time(self) -> Optional[int]:
        """
        Estimate days to recover based on historical patterns.

        Returns:
            Estimated days to recovery or None
        """
        if not self._current_drawdown or not self._current_drawdown.is_active:
            return 0  # Not in drawdown

        current_dd_pct = self._calculate_drawdown_pct(self._current_value)

        # Find similar historical drawdowns
        similar = [
            dd for dd in self._drawdown_events
            if not dd.is_active and dd.recovery_days and
            abs(dd.max_drawdown_pct - current_dd_pct) < 2  # Within 2%
        ]

        if similar:
            return int(np.mean([dd.recovery_days for dd in similar]))

        # Fallback: estimate based on depth
        # Deeper drawdowns typically take longer
        return int(current_dd_pct * 3)  # Rough heuristic: 3 days per %

    # ==================== Risk Actions ====================

    def get_risk_reduction_factor(self) -> float:
        """
        Get recommended position size reduction factor.

        Returns:
            Factor between 0 (close all) and 1 (no reduction)
        """
        current_dd_pct = self._calculate_drawdown_pct(self._current_value)

        if current_dd_pct < self._warning_threshold:
            return 1.0

        if self._circuit_breaker_active:
            return 0.0  # Close all

        if current_dd_pct >= self._critical_threshold:
            # Scale down aggressively
            excess = current_dd_pct - self._critical_threshold
            max_excess = self._circuit_breaker_threshold - self._critical_threshold
            reduction = 0.5 * (1 - excess / max_excess)
            return max(0.2, reduction)

        if current_dd_pct >= self._warning_threshold:
            # Mild reduction
            excess = current_dd_pct - self._warning_threshold
            max_excess = self._critical_threshold - self._warning_threshold
            reduction = 1.0 - 0.3 * (excess / max_excess)
            return max(0.7, reduction)

        return 1.0

    def should_halt_trading(self) -> bool:
        """Check if trading should be halted."""
        return self._circuit_breaker_active

    def reset_circuit_breaker(self):
        """Reset circuit breaker (manual override)."""
        self._circuit_breaker_active = False
        self._circuit_breaker_triggered_at = None
        self._last_alert_severity = None

    # ==================== Callbacks ====================

    def register_callback(self, event: str, callback: Callable):
        """Register callback for drawdown events."""
        if event in self._callbacks:
            self._callbacks[event].append(callback)

    def _notify(self, event: str, data: Dict):
        """Notify registered callbacks."""
        for callback in self._callbacks.get(event, []):
            try:
                callback(data)
            except Exception:
                pass

    # ==================== Alerts ====================

    def get_alerts(
        self,
        since: Optional[datetime] = None,
        alert_type: Optional[str] = None
    ) -> List[RiskAlert]:
        """Get risk alerts."""
        alerts = self._alerts

        if since:
            alerts = [a for a in alerts if a.timestamp >= since]

        if alert_type:
            alerts = [a for a in alerts if a.alert_type == alert_type]

        return alerts

    def clear_alerts(self):
        """Clear all alerts."""
        self._alerts.clear()

    # ==================== Utility ====================

    def reset(self):
        """Reset all tracking."""
        self._values.clear()
        self._timestamps.clear()
        self._peak_value = 0.0
        self._peak_date = None
        self._current_value = 0.0
        self._drawdown_events.clear()
        self._current_drawdown = None
        self._positions.clear()
        self._alerts.clear()
        self._last_alert_severity = None
        self._circuit_breaker_active = False
        self._circuit_breaker_triggered_at = None

    def summary(self) -> Dict:
        """Get manager summary."""
        metrics = self.get_metrics()
        return {
            "current_drawdown_pct": metrics.current_drawdown_pct,
            "max_drawdown_pct": metrics.max_drawdown_pct,
            "severity": metrics.severity.value,
            "circuit_breaker_active": self._circuit_breaker_active,
            "num_drawdown_events": len(self._drawdown_events),
            "num_positions_tracked": len(self._positions),
            "num_alerts": len(self._alerts),
            "peak_value": self._peak_value,
            "current_value": self._current_value,
            "data_points": len(self._values)
        }


def calculate_max_drawdown(values: List[float]) -> Tuple[float, int, int]:
    """
    Calculate maximum drawdown from a series of values.

    Args:
        values: List of portfolio values

    Returns:
        Tuple of (max_drawdown_pct, peak_index, trough_index)
    """
    if len(values) < 2:
        return 0.0, 0, 0

    values = np.array(values)
    running_max = np.maximum.accumulate(values)

    drawdowns = (running_max - values) / running_max * 100

    max_dd_idx = np.argmax(drawdowns)
    max_dd = drawdowns[max_dd_idx]

    # Find peak before the max drawdown point
    peak_idx = np.argmax(values[:max_dd_idx + 1])

    return float(max_dd), int(peak_idx), int(max_dd_idx)


def calculate_drawdown_series(values: List[float]) -> List[float]:
    """
    Calculate drawdown series from values.

    Args:
        values: List of portfolio values

    Returns:
        List of drawdown percentages
    """
    if len(values) < 2:
        return [0.0] * len(values)

    values = np.array(values)
    running_max = np.maximum.accumulate(values)

    drawdowns = np.where(
        running_max > 0,
        (running_max - values) / running_max * 100,
        0
    )

    return list(drawdowns)
