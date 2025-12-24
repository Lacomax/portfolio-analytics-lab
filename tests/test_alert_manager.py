"""
Tests for Alert Manager
=======================
Comprehensive tests for trading alerts.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import Mock

from src.alerts.alert_manager import (
    AlertManager,
    Alert,
    AlertCondition,
    AlertType,
    AlertStatus,
    AlertTrigger
)


@pytest.fixture
def manager():
    return AlertManager()


@pytest.fixture
def manager_with_callback():
    callback = Mock()
    return AlertManager(on_trigger=callback), callback


class TestAlertType:
    """Tests for AlertType enum"""

    def test_all_types_exist(self):
        assert AlertType.PRICE_ABOVE.value == "price_above"
        assert AlertType.PRICE_BELOW.value == "price_below"
        assert AlertType.PRICE_CROSSES_ABOVE.value == "price_crosses_above"
        assert AlertType.PRICE_CROSSES_BELOW.value == "price_crosses_below"
        assert AlertType.PERCENT_CHANGE.value == "percent_change"
        assert AlertType.INDICATOR.value == "indicator"
        assert AlertType.CUSTOM.value == "custom"


class TestAlertStatus:
    """Tests for AlertStatus enum"""

    def test_all_statuses_exist(self):
        assert AlertStatus.ACTIVE.value == "active"
        assert AlertStatus.TRIGGERED.value == "triggered"
        assert AlertStatus.EXPIRED.value == "expired"
        assert AlertStatus.CANCELLED.value == "cancelled"


class TestAlertCondition:
    """Tests for AlertCondition enum"""

    def test_all_conditions_exist(self):
        assert AlertCondition.GREATER_THAN.value == ">"
        assert AlertCondition.LESS_THAN.value == "<"
        assert AlertCondition.EQUALS.value == "=="
        assert AlertCondition.GREATER_EQUAL.value == ">="
        assert AlertCondition.LESS_EQUAL.value == "<="
        assert AlertCondition.CROSSES_ABOVE.value == "crosses_above"
        assert AlertCondition.CROSSES_BELOW.value == "crosses_below"


class TestAlertTrigger:
    """Tests for AlertTrigger"""

    def test_to_dict(self):
        trigger = AlertTrigger(
            timestamp=datetime.now(),
            value=150.0,
            message="Price alert triggered"
        )
        d = trigger.to_dict()

        assert "timestamp" in d
        assert d["value"] == 150.0
        assert d["message"] == "Price alert triggered"


class TestAlert:
    """Tests for Alert dataclass"""

    def test_creation(self):
        alert = Alert(
            alert_id="ALT-001",
            symbol="AAPL",
            alert_type=AlertType.PRICE_ABOVE,
            condition=AlertCondition.GREATER_THAN,
            target_value=150.0
        )

        assert alert.alert_id == "ALT-001"
        assert alert.symbol == "AAPL"
        assert alert.is_active is True

    def test_is_active(self):
        alert = Alert(
            alert_id="ALT-001",
            symbol="AAPL",
            alert_type=AlertType.PRICE_ABOVE,
            condition=AlertCondition.GREATER_THAN,
            target_value=150.0
        )
        assert alert.is_active is True

        alert.status = AlertStatus.TRIGGERED
        assert alert.is_active is False

    def test_is_expired_by_time(self):
        alert = Alert(
            alert_id="ALT-001",
            symbol="AAPL",
            alert_type=AlertType.PRICE_ABOVE,
            condition=AlertCondition.GREATER_THAN,
            target_value=150.0,
            expires_at=datetime.now() - timedelta(hours=1)
        )
        assert alert.is_expired is True

    def test_check_greater_than(self):
        alert = Alert(
            alert_id="ALT-001",
            symbol="AAPL",
            alert_type=AlertType.PRICE_ABOVE,
            condition=AlertCondition.GREATER_THAN,
            target_value=150.0
        )

        assert alert.check(151.0) is True
        assert alert.check(149.0) is False

    def test_check_less_than(self):
        alert = Alert(
            alert_id="ALT-001",
            symbol="AAPL",
            alert_type=AlertType.PRICE_BELOW,
            condition=AlertCondition.LESS_THAN,
            target_value=150.0
        )

        assert alert.check(149.0) is True
        assert alert.check(151.0) is False

    def test_check_crosses_above(self):
        alert = Alert(
            alert_id="ALT-001",
            symbol="AAPL",
            alert_type=AlertType.PRICE_CROSSES_ABOVE,
            condition=AlertCondition.CROSSES_ABOVE,
            target_value=150.0
        )

        # First check sets last_check_value
        assert alert.check(148.0) is False

        # Crosses above
        assert alert.check(152.0) is True

        # Already above, doesn't cross again
        assert alert.check(155.0) is False

    def test_check_crosses_below(self):
        alert = Alert(
            alert_id="ALT-001",
            symbol="AAPL",
            alert_type=AlertType.PRICE_CROSSES_BELOW,
            condition=AlertCondition.CROSSES_BELOW,
            target_value=150.0
        )

        # First check sets last_check_value
        assert alert.check(152.0) is False

        # Crosses below
        assert alert.check(148.0) is True

    def test_check_equals(self):
        alert = Alert(
            alert_id="ALT-001",
            symbol="AAPL",
            alert_type=AlertType.PRICE_ABOVE,
            condition=AlertCondition.EQUALS,
            target_value=150.0
        )

        assert alert.check(150.0) is True
        assert alert.check(150.00001) is True  # Within tolerance
        assert alert.check(150.001) is False

    def test_trigger(self):
        alert = Alert(
            alert_id="ALT-001",
            symbol="AAPL",
            alert_type=AlertType.PRICE_ABOVE,
            condition=AlertCondition.GREATER_THAN,
            target_value=150.0
        )

        alert.trigger(155.0)

        assert alert.is_triggered is True
        assert alert.trigger_count == 1
        assert alert.triggered_value == 155.0
        assert len(alert.triggers) == 1

    def test_trigger_repeat(self):
        alert = Alert(
            alert_id="ALT-001",
            symbol="AAPL",
            alert_type=AlertType.PRICE_ABOVE,
            condition=AlertCondition.GREATER_THAN,
            target_value=150.0,
            repeat=True
        )

        alert.trigger(155.0)
        assert alert.is_active is True  # Still active because repeat=True

        alert.trigger(160.0)
        assert alert.trigger_count == 2

    def test_cancel(self):
        alert = Alert(
            alert_id="ALT-001",
            symbol="AAPL",
            alert_type=AlertType.PRICE_ABOVE,
            condition=AlertCondition.GREATER_THAN,
            target_value=150.0
        )

        alert.cancel()
        assert alert.status == AlertStatus.CANCELLED
        assert alert.is_active is False

    def test_cooldown(self):
        alert = Alert(
            alert_id="ALT-001",
            symbol="AAPL",
            alert_type=AlertType.PRICE_ABOVE,
            condition=AlertCondition.GREATER_THAN,
            target_value=150.0,
            repeat=True,
            cooldown_seconds=60
        )

        # First trigger
        assert alert.check(155.0) is True
        alert.trigger(155.0)

        # Should be in cooldown
        assert alert.check(160.0) is False

    def test_to_dict(self):
        alert = Alert(
            alert_id="ALT-001",
            symbol="AAPL",
            alert_type=AlertType.PRICE_ABOVE,
            condition=AlertCondition.GREATER_THAN,
            target_value=150.0,
            message="Price hit target"
        )
        d = alert.to_dict()

        assert d["alert_id"] == "ALT-001"
        assert d["symbol"] == "AAPL"
        assert d["alert_type"] == "price_above"


class TestAlertManagerCreation:
    """Tests for alert creation"""

    def test_create_price_alert_above(self, manager):
        alert = manager.create_price_alert(
            symbol="AAPL",
            condition="above",
            target_price=150.0
        )

        assert alert.symbol == "AAPL"
        assert alert.alert_type == AlertType.PRICE_ABOVE
        assert alert.target_value == 150.0
        assert alert.alert_id in manager.alerts

    def test_create_price_alert_below(self, manager):
        alert = manager.create_price_alert(
            symbol="AAPL",
            condition="below",
            target_price=140.0
        )

        assert alert.alert_type == AlertType.PRICE_BELOW
        assert alert.condition == AlertCondition.LESS_THAN

    def test_create_price_alert_crosses_above(self, manager):
        alert = manager.create_price_alert(
            symbol="AAPL",
            condition="crosses_above",
            target_price=150.0
        )

        assert alert.alert_type == AlertType.PRICE_CROSSES_ABOVE
        assert alert.condition == AlertCondition.CROSSES_ABOVE

    def test_create_price_alert_crosses_below(self, manager):
        alert = manager.create_price_alert(
            symbol="AAPL",
            condition="crosses_below",
            target_price=140.0
        )

        assert alert.alert_type == AlertType.PRICE_CROSSES_BELOW
        assert alert.condition == AlertCondition.CROSSES_BELOW

    def test_create_price_alert_with_expiry(self, manager):
        expires = datetime.now() + timedelta(days=7)
        alert = manager.create_price_alert(
            symbol="AAPL",
            condition="above",
            target_price=150.0,
            expires_at=expires
        )

        assert alert.expires_at == expires

    def test_create_price_alert_invalid_condition(self, manager):
        with pytest.raises(ValueError):
            manager.create_price_alert(
                symbol="AAPL",
                condition="invalid",
                target_price=150.0
            )

    def test_create_percent_change_alert(self, manager):
        alert = manager.create_percent_change_alert(
            symbol="AAPL",
            reference_price=150.0,
            percent_threshold=5.0,
            direction="up"
        )

        assert alert.alert_type == AlertType.PERCENT_CHANGE
        assert alert.reference_price == 150.0
        assert alert.target_value == 157.5  # 150 * 1.05

    def test_create_percent_change_alert_down(self, manager):
        alert = manager.create_percent_change_alert(
            symbol="AAPL",
            reference_price=150.0,
            percent_threshold=5.0,
            direction="down"
        )

        assert alert.target_value == 142.5  # 150 * 0.95
        assert alert.condition == AlertCondition.LESS_THAN

    def test_create_indicator_alert(self, manager):
        alert = manager.create_indicator_alert(
            symbol="AAPL",
            indicator="RSI",
            condition=">",
            target_value=70.0
        )

        assert alert.alert_type == AlertType.INDICATOR
        assert alert.indicator == "RSI"
        assert alert.target_value == 70.0

    def test_create_indicator_alert_invalid_condition(self, manager):
        with pytest.raises(ValueError):
            manager.create_indicator_alert(
                symbol="AAPL",
                indicator="RSI",
                condition="invalid",
                target_value=70.0
            )

    def test_create_custom_alert(self, manager):
        def is_volatile(price):
            return price > 200 or price < 100

        alert = manager.create_custom_alert(
            symbol="AAPL",
            condition_fn=is_volatile,
            message="Volatility alert"
        )

        assert alert.alert_type == AlertType.CUSTOM
        assert alert.custom_fn is not None


class TestAlertManagerChecking:
    """Tests for alert checking"""

    def test_check_price_triggers(self, manager):
        manager.create_price_alert("AAPL", "above", 150.0)

        triggered = manager.check_price("AAPL", 155.0)

        assert len(triggered) == 1
        assert triggered[0].is_triggered is True

    def test_check_price_no_trigger(self, manager):
        manager.create_price_alert("AAPL", "above", 150.0)

        triggered = manager.check_price("AAPL", 145.0)

        assert len(triggered) == 0

    def test_check_price_multiple_alerts(self, manager):
        manager.create_price_alert("AAPL", "above", 150.0)
        manager.create_price_alert("AAPL", "above", 155.0)
        manager.create_price_alert("AAPL", "above", 160.0)

        triggered = manager.check_price("AAPL", 156.0)

        assert len(triggered) == 2  # 150 and 155 triggered, not 160

    def test_check_price_different_symbols(self, manager):
        manager.create_price_alert("AAPL", "above", 150.0)
        manager.create_price_alert("MSFT", "above", 300.0)

        # Only AAPL alert should be checked
        triggered = manager.check_price("AAPL", 155.0)

        assert len(triggered) == 1
        assert triggered[0].symbol == "AAPL"

    def test_check_indicator(self, manager):
        manager.create_indicator_alert("AAPL", "RSI", ">", 70.0)

        triggered = manager.check_indicator("AAPL", "RSI", 75.0)

        assert len(triggered) == 1

    def test_check_indicator_case_insensitive(self, manager):
        manager.create_indicator_alert("AAPL", "RSI", ">", 70.0)

        triggered = manager.check_indicator("AAPL", "rsi", 75.0)

        assert len(triggered) == 1

    def test_check_custom_alert(self, manager):
        def is_high(price):
            return price > 200

        manager.create_custom_alert("AAPL", is_high)

        triggered = manager.check_price("AAPL", 250.0)

        assert len(triggered) == 1

    def test_check_percent_change_alert(self, manager):
        manager.create_percent_change_alert(
            "AAPL", reference_price=100.0, percent_threshold=5.0, direction="any"
        )

        triggered = manager.check_price("AAPL", 106.0)  # 6% change

        assert len(triggered) == 1


class TestAlertManagerCallback:
    """Tests for callback functionality"""

    def test_callback_called_on_trigger(self, manager_with_callback):
        manager, callback = manager_with_callback

        manager.create_price_alert("AAPL", "above", 150.0)
        manager.check_price("AAPL", 155.0)

        callback.assert_called_once()
        alert, trigger = callback.call_args[0]
        assert alert.symbol == "AAPL"
        assert trigger.value == 155.0

    def test_callback_not_called_when_no_trigger(self, manager_with_callback):
        manager, callback = manager_with_callback

        manager.create_price_alert("AAPL", "above", 150.0)
        manager.check_price("AAPL", 145.0)

        callback.assert_not_called()


class TestAlertManagerQueries:
    """Tests for alert queries"""

    def test_get_alert(self, manager):
        alert = manager.create_price_alert("AAPL", "above", 150.0)
        retrieved = manager.get_alert(alert.alert_id)

        assert retrieved is not None
        assert retrieved.alert_id == alert.alert_id

    def test_get_alert_not_found(self, manager):
        retrieved = manager.get_alert("INVALID")
        assert retrieved is None

    def test_get_active_alerts(self, manager):
        manager.create_price_alert("AAPL", "above", 150.0)
        manager.create_price_alert("MSFT", "above", 300.0)

        active = manager.get_active_alerts()

        assert len(active) == 2

    def test_get_active_alerts_by_symbol(self, manager):
        manager.create_price_alert("AAPL", "above", 150.0)
        manager.create_price_alert("AAPL", "below", 140.0)
        manager.create_price_alert("MSFT", "above", 300.0)

        active = manager.get_active_alerts("AAPL")

        assert len(active) == 2
        assert all(a.symbol == "AAPL" for a in active)

    def test_get_triggered_alerts(self, manager):
        manager.create_price_alert("AAPL", "above", 150.0)
        manager.check_price("AAPL", 155.0)

        triggered = manager.get_triggered_alerts()

        assert len(triggered) == 1

    def test_get_alerts_by_symbol(self, manager):
        manager.create_price_alert("AAPL", "above", 150.0)
        manager.create_price_alert("AAPL", "below", 140.0)
        manager.create_price_alert("MSFT", "above", 300.0)

        aapl_alerts = manager.get_alerts_by_symbol("AAPL")

        assert len(aapl_alerts) == 2


class TestAlertManagerManagement:
    """Tests for alert management"""

    def test_cancel_alert(self, manager):
        alert = manager.create_price_alert("AAPL", "above", 150.0)
        result = manager.cancel_alert(alert.alert_id)

        assert result is True
        assert manager.get_alert(alert.alert_id).status == AlertStatus.CANCELLED

    def test_cancel_alert_not_found(self, manager):
        result = manager.cancel_alert("INVALID")
        assert result is False

    def test_cancel_all(self, manager):
        manager.create_price_alert("AAPL", "above", 150.0)
        manager.create_price_alert("MSFT", "above", 300.0)

        manager.cancel_all()

        active = manager.get_active_alerts()
        assert len(active) == 0

    def test_cancel_all_by_symbol(self, manager):
        manager.create_price_alert("AAPL", "above", 150.0)
        manager.create_price_alert("AAPL", "below", 140.0)
        manager.create_price_alert("MSFT", "above", 300.0)

        manager.cancel_all("AAPL")

        active = manager.get_active_alerts()
        assert len(active) == 1
        assert active[0].symbol == "MSFT"

    def test_remove_alert(self, manager):
        alert = manager.create_price_alert("AAPL", "above", 150.0)
        result = manager.remove_alert(alert.alert_id)

        assert result is True
        assert manager.get_alert(alert.alert_id) is None

    def test_remove_alert_not_found(self, manager):
        result = manager.remove_alert("INVALID")
        assert result is False

    def test_cleanup_expired(self, manager):
        # Create expired alert
        alert1 = manager.create_price_alert(
            "AAPL", "above", 150.0,
            expires_at=datetime.now() - timedelta(hours=1)
        )

        # Create active alert
        alert2 = manager.create_price_alert("MSFT", "above", 300.0)

        # Force expiry check
        alert1.status = AlertStatus.EXPIRED

        removed = manager.cleanup_expired()

        assert removed == 1
        assert manager.get_alert(alert1.alert_id) is None
        assert manager.get_alert(alert2.alert_id) is not None


class TestAlertManagerSummary:
    """Tests for summary functionality"""

    def test_summary(self, manager):
        manager.create_price_alert("AAPL", "above", 150.0)
        manager.create_price_alert("AAPL", "below", 140.0)
        manager.create_indicator_alert("MSFT", "RSI", ">", 70.0)

        summary = manager.summary()

        assert summary["total_alerts"] == 3
        assert summary["active_alerts"] == 3
        assert summary["price_alerts"] == 2
        assert summary["indicator_alerts"] == 1
        assert "AAPL" in summary["alerts_by_symbol"]

    def test_to_dict(self, manager):
        manager.create_price_alert("AAPL", "above", 150.0)
        manager.check_price("AAPL", 155.0)

        data = manager.to_dict()

        assert "alerts" in data
        assert "triggered_history" in data
        assert "summary" in data
        assert len(data["alerts"]) == 1


class TestAlertCrossDetection:
    """Tests for price crossing detection"""

    def test_cross_above_detection(self, manager):
        alert = manager.create_price_alert("AAPL", "crosses_above", 150.0)

        # Below target
        manager.check_price("AAPL", 145.0)
        assert alert.trigger_count == 0

        # Still below
        manager.check_price("AAPL", 148.0)
        assert alert.trigger_count == 0

        # Cross above
        triggered = manager.check_price("AAPL", 152.0)
        assert len(triggered) == 1
        assert alert.trigger_count == 1

    def test_cross_below_detection(self, manager):
        alert = manager.create_price_alert("AAPL", "crosses_below", 150.0)

        # Above target
        manager.check_price("AAPL", 155.0)
        assert alert.trigger_count == 0

        # Cross below
        triggered = manager.check_price("AAPL", 148.0)
        assert len(triggered) == 1


class TestAlertEdgeCases:
    """Edge case tests"""

    def test_expired_alert_not_triggered(self, manager):
        alert = manager.create_price_alert(
            "AAPL", "above", 150.0,
            expires_at=datetime.now() - timedelta(minutes=1)
        )

        triggered = manager.check_price("AAPL", 200.0)

        assert len(triggered) == 0

    def test_already_triggered_not_retriggered(self, manager):
        manager.create_price_alert("AAPL", "above", 150.0, repeat=False)

        # First trigger
        triggered1 = manager.check_price("AAPL", 155.0)
        assert len(triggered1) == 1

        # Should not trigger again
        triggered2 = manager.check_price("AAPL", 160.0)
        assert len(triggered2) == 0

    def test_repeat_alert_triggers_multiple_times(self, manager):
        manager.create_price_alert("AAPL", "above", 150.0, repeat=True)

        # First trigger
        triggered1 = manager.check_price("AAPL", 155.0)
        assert len(triggered1) == 1

        # Should trigger again
        triggered2 = manager.check_price("AAPL", 160.0)
        assert len(triggered2) == 1

    def test_empty_manager_operations(self, manager):
        assert manager.get_active_alerts() == []
        assert manager.get_triggered_alerts() == []
        assert manager.cancel_alert("INVALID") is False
        assert manager.summary()["total_alerts"] == 0


class TestAlertIntegration:
    """Integration tests"""

    def test_full_workflow(self):
        triggered_alerts = []

        def on_trigger(alert, trigger):
            triggered_alerts.append((alert, trigger))

        manager = AlertManager(on_trigger=on_trigger)

        # Create various alerts
        manager.create_price_alert("AAPL", "above", 150.0, message="AAPL breakout")
        manager.create_price_alert("AAPL", "below", 140.0, message="AAPL breakdown")
        manager.create_indicator_alert("AAPL", "RSI", ">", 70.0, message="AAPL overbought")

        # Simulate price updates
        manager.check_price("AAPL", 145.0)  # No triggers
        manager.check_price("AAPL", 155.0)  # Above 150 triggers
        manager.check_indicator("AAPL", "RSI", 75.0)  # RSI > 70 triggers

        assert len(triggered_alerts) == 2
        assert manager.summary()["triggered_alerts"] == 2

    def test_multi_symbol_monitoring(self):
        manager = AlertManager()

        # Set up alerts for multiple symbols
        manager.create_price_alert("AAPL", "above", 150.0)
        manager.create_price_alert("MSFT", "above", 300.0)
        manager.create_price_alert("GOOGL", "above", 140.0)

        # Check each symbol
        manager.check_price("AAPL", 155.0)  # Triggers
        manager.check_price("MSFT", 295.0)  # No trigger
        manager.check_price("GOOGL", 145.0)  # Triggers

        triggered = manager.get_triggered_alerts()
        assert len(triggered) == 2

        symbols = [a.symbol for a in triggered]
        assert "AAPL" in symbols
        assert "GOOGL" in symbols
        assert "MSFT" not in symbols
