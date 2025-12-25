"""
Alert Manager
=============
Manages price and condition alerts for trading.

Features:
- Price alerts (above, below, crosses)
- Indicator alerts
- Custom condition alerts
- Callback support
- Alert history tracking
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Callable, Any
import uuid


class AlertType(Enum):
    """Type of alert"""
    PRICE_ABOVE = "price_above"
    PRICE_BELOW = "price_below"
    PRICE_CROSSES_ABOVE = "price_crosses_above"
    PRICE_CROSSES_BELOW = "price_crosses_below"
    PERCENT_CHANGE = "percent_change"
    INDICATOR = "indicator"
    CUSTOM = "custom"


class AlertStatus(Enum):
    """Alert status"""
    ACTIVE = "active"
    TRIGGERED = "triggered"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class AlertCondition(Enum):
    """Condition operators"""
    GREATER_THAN = ">"
    LESS_THAN = "<"
    EQUALS = "=="
    GREATER_EQUAL = ">="
    LESS_EQUAL = "<="
    CROSSES_ABOVE = "crosses_above"
    CROSSES_BELOW = "crosses_below"


@dataclass
class AlertTrigger:
    """Records when an alert was triggered"""
    timestamp: datetime
    value: float
    message: str

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "value": self.value,
            "message": self.message
        }


@dataclass
class Alert:
    """Individual alert"""
    alert_id: str
    symbol: str
    alert_type: AlertType
    condition: AlertCondition
    target_value: float
    message: str = ""

    # Optional fields
    indicator: str = ""  # For indicator alerts
    custom_fn: Optional[Callable] = None  # For custom alerts
    reference_price: Optional[float] = None  # For percent change

    # State
    status: AlertStatus = AlertStatus.ACTIVE
    created_at: datetime = field(default_factory=datetime.now)
    expires_at: Optional[datetime] = None
    triggered_at: Optional[datetime] = None
    triggered_value: Optional[float] = None

    # Settings
    repeat: bool = False  # Trigger multiple times
    cooldown_seconds: int = 0  # Cooldown between triggers
    last_check_value: Optional[float] = None  # For cross detection

    # History
    trigger_count: int = 0
    triggers: List[AlertTrigger] = field(default_factory=list)

    @property
    def is_active(self) -> bool:
        return self.status == AlertStatus.ACTIVE

    @property
    def is_triggered(self) -> bool:
        return self.status == AlertStatus.TRIGGERED or self.trigger_count > 0

    @property
    def is_expired(self) -> bool:
        if self.expires_at and datetime.now() > self.expires_at:
            return True
        return self.status == AlertStatus.EXPIRED

    def check(self, current_value: float) -> bool:
        """
        Check if alert condition is met.

        Args:
            current_value: Current price or indicator value

        Returns:
            True if alert should trigger
        """
        if not self.is_active:
            return False

        if self.is_expired:
            self.status = AlertStatus.EXPIRED
            return False

        # Check cooldown
        if self.triggered_at and self.cooldown_seconds > 0:
            elapsed = (datetime.now() - self.triggered_at).total_seconds()
            if elapsed < self.cooldown_seconds:
                self.last_check_value = current_value
                return False

        result = self._evaluate_condition(current_value)
        self.last_check_value = current_value

        return result

    def _evaluate_condition(self, current_value: float) -> bool:
        """Evaluate the alert condition"""
        target = self.target_value

        if self.condition == AlertCondition.GREATER_THAN:
            return current_value > target

        elif self.condition == AlertCondition.LESS_THAN:
            return current_value < target

        elif self.condition == AlertCondition.EQUALS:
            return abs(current_value - target) < 0.0001

        elif self.condition == AlertCondition.GREATER_EQUAL:
            return current_value >= target

        elif self.condition == AlertCondition.LESS_EQUAL:
            return current_value <= target

        elif self.condition == AlertCondition.CROSSES_ABOVE:
            if self.last_check_value is None:
                return False
            return self.last_check_value <= target < current_value

        elif self.condition == AlertCondition.CROSSES_BELOW:
            if self.last_check_value is None:
                return False
            return self.last_check_value >= target > current_value

        return False

    def trigger(self, value: float, message: str = ""):
        """Mark alert as triggered"""
        now = datetime.now()
        msg = message or self._default_message(value)

        trigger = AlertTrigger(
            timestamp=now,
            value=value,
            message=msg
        )
        self.triggers.append(trigger)
        self.trigger_count += 1
        self.triggered_at = now
        self.triggered_value = value

        if not self.repeat:
            self.status = AlertStatus.TRIGGERED

    def _default_message(self, value: float) -> str:
        """Generate default trigger message"""
        return (
            f"{self.symbol} {self.alert_type.value}: "
            f"value={value:.2f}, target={self.target_value:.2f}"
        )

    def cancel(self):
        """Cancel the alert"""
        self.status = AlertStatus.CANCELLED

    def to_dict(self) -> Dict:
        """Convert to dictionary"""
        return {
            "alert_id": self.alert_id,
            "symbol": self.symbol,
            "alert_type": self.alert_type.value,
            "condition": self.condition.value,
            "target_value": self.target_value,
            "message": self.message,
            "indicator": self.indicator,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "triggered_at": self.triggered_at.isoformat() if self.triggered_at else None,
            "triggered_value": self.triggered_value,
            "repeat": self.repeat,
            "trigger_count": self.trigger_count,
            "triggers": [t.to_dict() for t in self.triggers]
        }


class AlertManager:
    """
    Manages trading alerts.

    Features:
    - Create and manage alerts
    - Check alerts against current prices
    - Support callbacks for notifications
    - Track alert history
    """

    def __init__(self, on_trigger: Optional[Callable[[Alert, AlertTrigger], None]] = None):
        """
        Initialize alert manager.

        Args:
            on_trigger: Callback when alert triggers (alert, trigger) -> None
        """
        self.alerts: Dict[str, Alert] = {}
        self.on_trigger = on_trigger
        self.triggered_history: List[AlertTrigger] = []

    def _generate_id(self) -> str:
        """Generate unique alert ID"""
        return f"ALT-{uuid.uuid4().hex[:8].upper()}"

    def create_price_alert(
        self,
        symbol: str,
        condition: str,
        target_price: float,
        message: str = "",
        expires_at: Optional[datetime] = None,
        repeat: bool = False,
        cooldown_seconds: int = 0
    ) -> Alert:
        """
        Create a price-based alert.

        Args:
            symbol: Trading symbol
            condition: 'above', 'below', 'crosses_above', 'crosses_below'
            target_price: Target price
            message: Custom message
            expires_at: Expiration time
            repeat: Allow multiple triggers
            cooldown_seconds: Cooldown between triggers

        Returns:
            Created Alert
        """
        condition_map = {
            "above": (AlertType.PRICE_ABOVE, AlertCondition.GREATER_THAN),
            "below": (AlertType.PRICE_BELOW, AlertCondition.LESS_THAN),
            "crosses_above": (AlertType.PRICE_CROSSES_ABOVE, AlertCondition.CROSSES_ABOVE),
            "crosses_below": (AlertType.PRICE_CROSSES_BELOW, AlertCondition.CROSSES_BELOW),
            ">": (AlertType.PRICE_ABOVE, AlertCondition.GREATER_THAN),
            "<": (AlertType.PRICE_BELOW, AlertCondition.LESS_THAN),
            ">=": (AlertType.PRICE_ABOVE, AlertCondition.GREATER_EQUAL),
            "<=": (AlertType.PRICE_BELOW, AlertCondition.LESS_EQUAL),
        }

        if condition not in condition_map:
            raise ValueError(f"Unknown condition: {condition}")

        alert_type, alert_condition = condition_map[condition]

        alert = Alert(
            alert_id=self._generate_id(),
            symbol=symbol,
            alert_type=alert_type,
            condition=alert_condition,
            target_value=target_price,
            message=message,
            expires_at=expires_at,
            repeat=repeat,
            cooldown_seconds=cooldown_seconds
        )

        self.alerts[alert.alert_id] = alert
        return alert

    def create_percent_change_alert(
        self,
        symbol: str,
        reference_price: float,
        percent_threshold: float,
        direction: str = "any",
        message: str = "",
        expires_at: Optional[datetime] = None,
        repeat: bool = False
    ) -> Alert:
        """
        Create a percent change alert.

        Args:
            symbol: Trading symbol
            reference_price: Reference price for percentage calculation
            percent_threshold: Percentage threshold (e.g., 5 for 5%)
            direction: 'up', 'down', or 'any'
            message: Custom message
            expires_at: Expiration time
            repeat: Allow multiple triggers

        Returns:
            Created Alert
        """
        if direction == "up":
            target = reference_price * (1 + percent_threshold / 100)
            condition = AlertCondition.GREATER_THAN
        elif direction == "down":
            target = reference_price * (1 - percent_threshold / 100)
            condition = AlertCondition.LESS_THAN
        else:  # any
            # For 'any', we'll need to check both directions
            target = percent_threshold
            condition = AlertCondition.GREATER_THAN

        alert = Alert(
            alert_id=self._generate_id(),
            symbol=symbol,
            alert_type=AlertType.PERCENT_CHANGE,
            condition=condition,
            target_value=target,
            reference_price=reference_price,
            message=message,
            expires_at=expires_at,
            repeat=repeat
        )

        self.alerts[alert.alert_id] = alert
        return alert

    def create_indicator_alert(
        self,
        symbol: str,
        indicator: str,
        condition: str,
        target_value: float,
        message: str = "",
        expires_at: Optional[datetime] = None,
        repeat: bool = False
    ) -> Alert:
        """
        Create an indicator-based alert.

        Args:
            symbol: Trading symbol
            indicator: Indicator name (e.g., 'RSI', 'MACD')
            condition: '>', '<', '>=', '<=', 'crosses_above', 'crosses_below'
            target_value: Target indicator value
            message: Custom message
            expires_at: Expiration time
            repeat: Allow multiple triggers

        Returns:
            Created Alert
        """
        condition_map = {
            ">": AlertCondition.GREATER_THAN,
            "<": AlertCondition.LESS_THAN,
            ">=": AlertCondition.GREATER_EQUAL,
            "<=": AlertCondition.LESS_EQUAL,
            "crosses_above": AlertCondition.CROSSES_ABOVE,
            "crosses_below": AlertCondition.CROSSES_BELOW,
        }

        if condition not in condition_map:
            raise ValueError(f"Unknown condition: {condition}")

        alert = Alert(
            alert_id=self._generate_id(),
            symbol=symbol,
            alert_type=AlertType.INDICATOR,
            condition=condition_map[condition],
            target_value=target_value,
            indicator=indicator,
            message=message,
            expires_at=expires_at,
            repeat=repeat
        )

        self.alerts[alert.alert_id] = alert
        return alert

    def create_custom_alert(
        self,
        symbol: str,
        condition_fn: Callable[[float], bool],
        message: str = "",
        expires_at: Optional[datetime] = None,
        repeat: bool = False
    ) -> Alert:
        """
        Create a custom condition alert.

        Args:
            symbol: Trading symbol
            condition_fn: Function that takes current value, returns bool
            message: Custom message
            expires_at: Expiration time
            repeat: Allow multiple triggers

        Returns:
            Created Alert
        """
        alert = Alert(
            alert_id=self._generate_id(),
            symbol=symbol,
            alert_type=AlertType.CUSTOM,
            condition=AlertCondition.GREATER_THAN,  # Placeholder
            target_value=0,  # Placeholder
            custom_fn=condition_fn,
            message=message,
            expires_at=expires_at,
            repeat=repeat
        )

        self.alerts[alert.alert_id] = alert
        return alert

    def check_price(self, symbol: str, current_price: float) -> List[Alert]:
        """
        Check all price alerts for a symbol.

        Args:
            symbol: Trading symbol
            current_price: Current price

        Returns:
            List of triggered alerts
        """
        triggered = []

        for alert in self.get_active_alerts(symbol):
            if alert.alert_type in [
                AlertType.PRICE_ABOVE,
                AlertType.PRICE_BELOW,
                AlertType.PRICE_CROSSES_ABOVE,
                AlertType.PRICE_CROSSES_BELOW
            ]:
                if alert.check(current_price):
                    self._handle_trigger(alert, current_price)
                    triggered.append(alert)

            elif alert.alert_type == AlertType.PERCENT_CHANGE:
                if alert.reference_price:
                    # Check percent change from reference
                    pct_change = abs((current_price - alert.reference_price) / alert.reference_price * 100)
                    if pct_change >= alert.target_value:
                        self._handle_trigger(alert, current_price)
                        triggered.append(alert)

            elif alert.alert_type == AlertType.CUSTOM:
                if alert.custom_fn and alert.custom_fn(current_price):
                    self._handle_trigger(alert, current_price)
                    triggered.append(alert)

        return triggered

    def check_indicator(
        self,
        symbol: str,
        indicator: str,
        current_value: float
    ) -> List[Alert]:
        """
        Check all indicator alerts for a symbol.

        Args:
            symbol: Trading symbol
            indicator: Indicator name
            current_value: Current indicator value

        Returns:
            List of triggered alerts
        """
        triggered = []

        for alert in self.get_active_alerts(symbol):
            if (alert.alert_type == AlertType.INDICATOR and
                alert.indicator.upper() == indicator.upper()):

                if alert.check(current_value):
                    self._handle_trigger(alert, current_value)
                    triggered.append(alert)

        return triggered

    def _handle_trigger(self, alert: Alert, value: float):
        """Handle alert trigger"""
        trigger = AlertTrigger(
            timestamp=datetime.now(),
            value=value,
            message=alert.message or alert._default_message(value)
        )

        alert.trigger(value, trigger.message)
        self.triggered_history.append(trigger)

        if self.on_trigger:
            self.on_trigger(alert, trigger)

    def get_alert(self, alert_id: str) -> Optional[Alert]:
        """Get alert by ID"""
        return self.alerts.get(alert_id)

    def get_active_alerts(self, symbol: Optional[str] = None) -> List[Alert]:
        """Get all active alerts, optionally filtered by symbol"""
        alerts = [a for a in self.alerts.values() if a.is_active]
        if symbol:
            alerts = [a for a in alerts if a.symbol == symbol]
        return alerts

    def get_triggered_alerts(self, symbol: Optional[str] = None) -> List[Alert]:
        """Get all triggered alerts"""
        alerts = [a for a in self.alerts.values() if a.is_triggered]
        if symbol:
            alerts = [a for a in alerts if a.symbol == symbol]
        return alerts

    def get_alerts_by_symbol(self, symbol: str) -> List[Alert]:
        """Get all alerts for a symbol"""
        return [a for a in self.alerts.values() if a.symbol == symbol]

    def cancel_alert(self, alert_id: str) -> bool:
        """Cancel an alert"""
        alert = self.alerts.get(alert_id)
        if alert:
            alert.cancel()
            return True
        return False

    def cancel_all(self, symbol: Optional[str] = None):
        """Cancel all alerts, optionally for a specific symbol"""
        for alert in self.alerts.values():
            if symbol is None or alert.symbol == symbol:
                alert.cancel()

    def remove_alert(self, alert_id: str) -> bool:
        """Remove an alert completely"""
        if alert_id in self.alerts:
            del self.alerts[alert_id]
            return True
        return False

    def cleanup_expired(self) -> int:
        """Remove expired and triggered non-repeat alerts"""
        to_remove = []
        for alert_id, alert in self.alerts.items():
            if alert.is_expired or (alert.status == AlertStatus.TRIGGERED and not alert.repeat):
                to_remove.append(alert_id)

        for alert_id in to_remove:
            del self.alerts[alert_id]

        return len(to_remove)

    def summary(self) -> Dict:
        """Get alert manager summary"""
        active = [a for a in self.alerts.values() if a.is_active]
        triggered = [a for a in self.alerts.values() if a.is_triggered]

        by_symbol: Dict[str, int] = {}
        for alert in active:
            by_symbol[alert.symbol] = by_symbol.get(alert.symbol, 0) + 1

        return {
            "total_alerts": len(self.alerts),
            "active_alerts": len(active),
            "triggered_alerts": len(triggered),
            "total_triggers": len(self.triggered_history),
            "alerts_by_symbol": by_symbol,
            "price_alerts": sum(1 for a in active if a.alert_type in [
                AlertType.PRICE_ABOVE, AlertType.PRICE_BELOW,
                AlertType.PRICE_CROSSES_ABOVE, AlertType.PRICE_CROSSES_BELOW
            ]),
            "indicator_alerts": sum(1 for a in active if a.alert_type == AlertType.INDICATOR),
            "custom_alerts": sum(1 for a in active if a.alert_type == AlertType.CUSTOM)
        }

    def to_dict(self) -> Dict:
        """Export all alerts"""
        return {
            "alerts": [a.to_dict() for a in self.alerts.values()],
            "triggered_history": [t.to_dict() for t in self.triggered_history],
            "summary": self.summary()
        }
