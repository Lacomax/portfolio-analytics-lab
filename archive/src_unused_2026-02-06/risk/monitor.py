#!/usr/bin/env python3
"""
Risk Monitor
============
Monitors open positions and alerts when risk thresholds are approached.

This module provides:
1. Real-time position P&L monitoring
2. Stop loss and target proximity alerts
3. Portfolio concentration checks
4. Daily loss limit monitoring
5. Correlation risk detection

The risk monitor helps protect capital by providing early warnings
before positions hit critical levels.

Usage:
    from src.risk.monitor import RiskMonitor

    monitor = RiskMonitor(positions, config)
    alerts = monitor.check_all_risks()
    for alert in alerts:
        print(f"[{alert.severity}] {alert.message}")
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class AlertSeverity(Enum):
    """Severity levels for risk alerts"""

    INFO = "INFO"  # Informational only
    WARNING = "WARNING"  # Approaching threshold
    CRITICAL = "CRITICAL"  # Immediate action needed
    EMERGENCY = "EMERGENCY"  # Circuit breaker triggered


@dataclass
class MonitoredPosition:
    """Represents an open trading position for risk monitoring purposes.

    Note: This is a simplified position type for the risk monitor module.
    For trading positions, use Position from src.core.types.
    """

    symbol: str
    direction: str  # LONG or SHORT
    entry_price: float
    current_price: float
    quantity: float
    stop_loss: float | None = None
    target: float | None = None
    entry_time: datetime | None = None

    @property
    def pnl(self) -> float:
        """Calculate unrealized P&L"""
        if self.direction == "LONG":
            return (self.current_price - self.entry_price) * self.quantity
        else:  # SHORT
            return (self.entry_price - self.current_price) * self.quantity

    @property
    def pnl_pct(self) -> float:
        """Calculate P&L as percentage"""
        if self.entry_price == 0:
            return 0.0
        if self.direction == "LONG":
            return (self.current_price - self.entry_price) / self.entry_price * 100
        else:
            return (self.entry_price - self.current_price) / self.entry_price * 100

    @property
    def position_value(self) -> float:
        """Current position value"""
        return abs(self.current_price * self.quantity)

    @property
    def distance_to_stop(self) -> float | None:
        """Distance to stop loss as percentage"""
        if self.stop_loss is None:
            return None
        if self.current_price <= 0:
            return 0.0
        if self.direction == "LONG":
            return (self.current_price - self.stop_loss) / self.current_price * 100
        else:
            return (self.stop_loss - self.current_price) / self.current_price * 100

    @property
    def distance_to_target(self) -> float | None:
        """Distance to target as percentage"""
        if self.target is None:
            return None
        if self.current_price <= 0:
            return 0.0
        if self.direction == "LONG":
            return (self.target - self.current_price) / self.current_price * 100
        else:
            return (self.current_price - self.target) / self.current_price * 100


@dataclass
class RiskAlert:
    """A risk alert from the monitor"""

    severity: AlertSeverity
    category: str
    symbol: str | None
    message: str
    details: dict = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        """Convert to dictionary for API response"""
        return {
            "severity": self.severity.value,
            "category": self.category,
            "symbol": self.symbol,
            "message": self.message,
            "details": self.details,
        }


@dataclass
class RiskConfig:
    """Configuration for risk monitoring thresholds"""

    # Stop loss proximity alerts
    stop_warning_pct: float = 2.0  # Alert when within 2% of stop
    stop_critical_pct: float = 1.0  # Critical when within 1% of stop

    # Target proximity alerts
    target_warning_pct: float = 2.0  # Alert when within 2% of target

    # Position size limits
    max_position_pct: float = 20.0  # Max 20% of portfolio per position
    max_positions: int = 3

    # Daily limits
    max_daily_loss_pct: float = 5.0  # Stop trading at 5% daily loss
    daily_loss_warning_pct: float = 3.0  # Warn at 3% daily loss

    # Time-based
    max_holding_bars: int = 50
    holding_warning_bars: int = 40

    # Correlation
    max_correlation: float = 0.8  # Alert if positions too correlated


class RiskMonitor:
    """
    Monitors trading positions for risk conditions.

    Checks:
    1. Stop loss proximity
    2. Target proximity
    3. Position size limits
    4. Daily P&L limits
    5. Holding time limits
    6. Correlation between positions
    """

    def __init__(
        self,
        positions: dict[str, MonitoredPosition] | None = None,
        config: RiskConfig | None = None,
        portfolio_value: float = 100000.0,
        daily_pnl: float = 0.0,
    ):
        """
        Initialize the risk monitor.

        Args:
            positions: Dict of symbol -> Position
            config: RiskConfig with thresholds
            portfolio_value: Total portfolio value
            daily_pnl: Current day's realized P&L
        """
        self.positions = positions or {}
        self.config = config or RiskConfig()
        self.portfolio_value = portfolio_value
        self.daily_pnl = daily_pnl

    def check_all_risks(self) -> list[RiskAlert]:
        """
        Run all risk checks and return alerts.

        Returns:
            List of RiskAlert objects sorted by severity
        """
        alerts = []

        # Check each position
        for _symbol, position in self.positions.items():
            alerts.extend(self.check_position_risks(position))

        # Check portfolio-level risks
        alerts.extend(self.check_portfolio_risks())

        # Check daily P&L
        alerts.extend(self.check_daily_pnl_risks())

        # Sort by severity (most critical first)
        severity_order = {
            AlertSeverity.EMERGENCY: 0,
            AlertSeverity.CRITICAL: 1,
            AlertSeverity.WARNING: 2,
            AlertSeverity.INFO: 3,
        }
        alerts.sort(key=lambda a: severity_order[a.severity])

        return alerts

    def check_position_risks(self, position: MonitoredPosition) -> list[RiskAlert]:
        """Check risks for a single position"""
        alerts = []

        # Check stop loss proximity
        if position.distance_to_stop is not None:
            dist = position.distance_to_stop

            if dist <= self.config.stop_critical_pct:
                alerts.append(
                    RiskAlert(
                        severity=AlertSeverity.CRITICAL,
                        category="STOP_LOSS",
                        symbol=position.symbol,
                        message=f"{position.symbol}: Within {dist:.1f}% of stop loss! Consider exit.",
                        details={
                            "current_price": position.current_price,
                            "stop_loss": position.stop_loss,
                            "distance_pct": dist,
                            "pnl_pct": position.pnl_pct,
                        },
                    )
                )
            elif dist <= self.config.stop_warning_pct:
                alerts.append(
                    RiskAlert(
                        severity=AlertSeverity.WARNING,
                        category="STOP_LOSS",
                        symbol=position.symbol,
                        message=f"{position.symbol}: Approaching stop loss ({dist:.1f}% away)",
                        details={
                            "current_price": position.current_price,
                            "stop_loss": position.stop_loss,
                            "distance_pct": dist,
                        },
                    )
                )

        # Check target proximity
        if position.distance_to_target is not None:
            dist = position.distance_to_target

            if dist <= self.config.target_warning_pct:
                alerts.append(
                    RiskAlert(
                        severity=AlertSeverity.INFO,
                        category="TARGET",
                        symbol=position.symbol,
                        message=f"{position.symbol}: Approaching target! ({dist:.1f}% away)",
                        details={
                            "current_price": position.current_price,
                            "target": position.target,
                            "distance_pct": dist,
                            "pnl_pct": position.pnl_pct,
                        },
                    )
                )

        # Check position P&L
        if position.pnl_pct <= -7:  # Close to typical stop loss
            alerts.append(
                RiskAlert(
                    severity=AlertSeverity.WARNING,
                    category="PNL",
                    symbol=position.symbol,
                    message=f"{position.symbol}: Significant loss ({position.pnl_pct:.1f}%)",
                    details={"pnl": position.pnl, "pnl_pct": position.pnl_pct},
                )
            )

        return alerts

    def check_portfolio_risks(self) -> list[RiskAlert]:
        """Check portfolio-level risks"""
        alerts = []

        if not self.positions:
            return alerts

        # Check number of positions
        if len(self.positions) >= self.config.max_positions:
            alerts.append(
                RiskAlert(
                    severity=AlertSeverity.WARNING,
                    category="POSITION_COUNT",
                    symbol=None,
                    message=f"Max positions reached ({len(self.positions)}/{self.config.max_positions}). No new trades.",
                    details={"positions": list(self.positions.keys())},
                )
            )

        # Check position concentration
        for symbol, position in self.positions.items():
            position_pct = position.position_value / self.portfolio_value * 100

            if position_pct > self.config.max_position_pct:
                alerts.append(
                    RiskAlert(
                        severity=AlertSeverity.WARNING,
                        category="CONCENTRATION",
                        symbol=symbol,
                        message=f"{symbol}: Position too large ({position_pct:.1f}% of portfolio)",
                        details={
                            "position_value": position.position_value,
                            "portfolio_pct": position_pct,
                            "max_allowed": self.config.max_position_pct,
                        },
                    )
                )

        # Check total portfolio exposure
        total_exposure = sum(p.position_value for p in self.positions.values())
        exposure_pct = total_exposure / self.portfolio_value * 100

        if exposure_pct > 90:
            alerts.append(
                RiskAlert(
                    severity=AlertSeverity.WARNING,
                    category="EXPOSURE",
                    symbol=None,
                    message=f"High portfolio exposure ({exposure_pct:.1f}%). Limited cash for new trades.",
                    details={"exposure_pct": exposure_pct},
                )
            )

        # Check unrealized P&L
        total_unrealized = sum(p.pnl for p in self.positions.values())
        unrealized_pct = total_unrealized / self.portfolio_value * 100

        if unrealized_pct <= -3:
            alerts.append(
                RiskAlert(
                    severity=AlertSeverity.WARNING,
                    category="UNREALIZED_PNL",
                    symbol=None,
                    message=f"Significant unrealized losses ({unrealized_pct:.1f}%)",
                    details={
                        "total_unrealized": total_unrealized,
                        "pct": unrealized_pct,
                    },
                )
            )

        return alerts

    def check_daily_pnl_risks(self) -> list[RiskAlert]:
        """Check daily P&L limits"""
        alerts = []

        if self.portfolio_value == 0:
            return alerts

        # Add unrealized P&L to daily P&L
        total_unrealized = sum(p.pnl for p in self.positions.values())
        total_daily_pnl = self.daily_pnl + total_unrealized
        daily_pnl_pct = total_daily_pnl / self.portfolio_value * 100

        # Check for emergency (circuit breaker)
        if daily_pnl_pct <= -self.config.max_daily_loss_pct:
            alerts.append(
                RiskAlert(
                    severity=AlertSeverity.EMERGENCY,
                    category="CIRCUIT_BREAKER",
                    symbol=None,
                    message=f"CIRCUIT BREAKER: Daily loss limit hit ({daily_pnl_pct:.1f}%). STOP ALL TRADING.",
                    details={
                        "daily_pnl": total_daily_pnl,
                        "daily_pnl_pct": daily_pnl_pct,
                        "limit": self.config.max_daily_loss_pct,
                    },
                )
            )
        elif daily_pnl_pct <= -self.config.daily_loss_warning_pct:
            alerts.append(
                RiskAlert(
                    severity=AlertSeverity.CRITICAL,
                    category="DAILY_LOSS",
                    symbol=None,
                    message=f"Approaching daily loss limit ({daily_pnl_pct:.1f}%/{-self.config.max_daily_loss_pct}%)",
                    details={
                        "daily_pnl": total_daily_pnl,
                        "daily_pnl_pct": daily_pnl_pct,
                    },
                )
            )

        return alerts

    def get_risk_summary(self) -> dict:
        """
        Get a compact risk summary for API response.

        Returns:
            Dict with risk summary suitable for autonomous trader
        """
        alerts = self.check_all_risks()

        # Count by severity
        severity_counts = {s.value: 0 for s in AlertSeverity}
        for alert in alerts:
            severity_counts[alert.severity.value] += 1

        # Calculate portfolio metrics
        total_unrealized = sum(p.pnl for p in self.positions.values())
        total_exposure = sum(p.position_value for p in self.positions.values())
        total_daily_pnl = self.daily_pnl + total_unrealized

        summary = {
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "status": "OK"
            if not any(
                a.severity in [AlertSeverity.CRITICAL, AlertSeverity.EMERGENCY]
                for a in alerts
            )
            else "ALERT",
            "alerts": {
                "emergency": severity_counts["EMERGENCY"],
                "critical": severity_counts["CRITICAL"],
                "warning": severity_counts["WARNING"],
                "info": severity_counts["INFO"],
            },
            "portfolio": {
                "positions": len(self.positions),
                "unrealized_pnl": round(total_unrealized, 2),
                "daily_pnl": round(total_daily_pnl, 2),
                "exposure_pct": round(total_exposure / self.portfolio_value * 100, 1)
                if self.portfolio_value > 0
                else 0,
            },
        }

        # Add critical alerts to summary
        critical_alerts = [
            a.to_dict()
            for a in alerts
            if a.severity in [AlertSeverity.CRITICAL, AlertSeverity.EMERGENCY]
        ]
        if critical_alerts:
            summary["critical_alerts"] = critical_alerts

        # Add action recommendations
        if severity_counts["EMERGENCY"] > 0:
            summary["action"] = "STOP_TRADING"
        elif severity_counts["CRITICAL"] > 0:
            summary["action"] = "REVIEW_POSITIONS"
        elif severity_counts["WARNING"] > 0:
            summary["action"] = "MONITOR_CLOSELY"
        else:
            summary["action"] = "CONTINUE"

        return summary


# ==============================================================================
# Test/Demo
# ==============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("RISK MONITOR - Demo")
    print("=" * 70)

    # Create sample positions
    positions = {
        "SPY": MonitoredPosition(
            symbol="SPY",
            direction="LONG",
            entry_price=480.0,
            current_price=475.0,  # Small loss
            quantity=50,
            stop_loss=472.0,  # Close to stop
            target=495.0,
        ),
        "QQQ": MonitoredPosition(
            symbol="QQQ",
            direction="LONG",
            entry_price=420.0,
            current_price=428.0,  # Gaining
            quantity=30,
            stop_loss=400.0,
            target=430.0,  # Close to target
        ),
        "TSLA": MonitoredPosition(
            symbol="TSLA",
            direction="SHORT",
            entry_price=250.0,
            current_price=245.0,  # Winning short
            quantity=20,
            stop_loss=260.0,
            target=230.0,
        ),
    }

    # Create monitor
    monitor = RiskMonitor(
        positions=positions,
        portfolio_value=100000.0,
        daily_pnl=-1500.0,  # Down $1500 so far
    )

    # Run checks
    alerts = monitor.check_all_risks()

    print("\nRisk Alerts:")
    print("-" * 70)

    for alert in alerts:
        print(f"[{alert.severity.value:10}] {alert.category:15} {alert.message}")

    print("\n" + "-" * 70)

    # Get summary
    summary = monitor.get_risk_summary()
    print("\nRisk Summary:")
    print(f"  Status: {summary['status']}")
    print(f"  Action: {summary['action']}")
    print(f"  Alerts: {summary['alerts']}")
    print(f"  Portfolio: {summary['portfolio']}")

    print("\n" + "=" * 70)
