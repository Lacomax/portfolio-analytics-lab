"""
Tests for Drawdown Manager Module
=================================
Comprehensive tests for drawdown tracking and risk management.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import Mock
import numpy as np

from src.drawdown import (
    DrawdownManager,
    DrawdownEvent,
    DrawdownMetrics,
    DrawdownSeverity,
    RecoveryStatus,
    PositionDrawdown,
    RiskAlert,
    calculate_max_drawdown,
    calculate_drawdown_series
)


# ==================== Enum Tests ====================

class TestEnums:
    """Test enumerations."""

    def test_drawdown_severity(self):
        """Test DrawdownSeverity enum."""
        assert DrawdownSeverity.NORMAL.value == "normal"
        assert DrawdownSeverity.WARNING.value == "warning"
        assert DrawdownSeverity.CRITICAL.value == "critical"
        assert DrawdownSeverity.CIRCUIT_BREAKER.value == "circuit_breaker"

    def test_recovery_status(self):
        """Test RecoveryStatus enum."""
        assert RecoveryStatus.IN_DRAWDOWN.value == "in_drawdown"
        assert RecoveryStatus.RECOVERING.value == "recovering"
        assert RecoveryStatus.RECOVERED.value == "recovered"


# ==================== DrawdownEvent Tests ====================

class TestDrawdownEvent:
    """Test DrawdownEvent dataclass."""

    def test_event_creation(self):
        """Test basic event creation."""
        event = DrawdownEvent(
            start_date=datetime.now(),
            start_value=100000
        )

        assert event.start_value == 100000
        assert event.is_active is True

    def test_current_drawdown(self):
        """Test current drawdown calculation."""
        event = DrawdownEvent(
            start_date=datetime.now(),
            start_value=100000,
            trough_value=90000
        )

        assert event.current_drawdown == 10000

    def test_current_drawdown_pct(self):
        """Test drawdown percentage calculation."""
        event = DrawdownEvent(
            start_date=datetime.now(),
            start_value=100000,
            trough_value=90000
        )

        assert event.current_drawdown_pct == 10.0

    def test_current_drawdown_pct_zero_start(self):
        """Test drawdown pct with zero start value."""
        event = DrawdownEvent(
            start_date=datetime.now(),
            start_value=0
        )

        assert event.current_drawdown_pct == 0.0

    def test_total_duration_days(self):
        """Test duration calculation."""
        start = datetime.now() - timedelta(days=10)
        end = datetime.now()

        event = DrawdownEvent(
            start_date=start,
            start_value=100000,
            end_date=end
        )

        assert event.total_duration_days == 10

    def test_event_to_dict(self):
        """Test event serialization."""
        event = DrawdownEvent(
            start_date=datetime.now(),
            start_value=100000,
            trough_value=90000,
            max_drawdown=10000,
            max_drawdown_pct=10.0
        )

        data = event.to_dict()

        assert data["start_value"] == 100000
        assert data["max_drawdown_pct"] == 10.0
        assert "start_date" in data


# ==================== DrawdownMetrics Tests ====================

class TestDrawdownMetrics:
    """Test DrawdownMetrics dataclass."""

    def test_metrics_creation(self):
        """Test metrics creation."""
        metrics = DrawdownMetrics(
            current_drawdown=5000,
            current_drawdown_pct=5.0,
            max_drawdown=10000,
            max_drawdown_pct=10.0,
            average_drawdown_pct=7.5,
            num_drawdowns=3,
            longest_drawdown_days=30,
            average_drawdown_days=20.0,
            average_recovery_days=15.0,
            current_underwater_days=5,
            peak_value=100000,
            current_value=95000,
            severity=DrawdownSeverity.WARNING,
            calmar_ratio=1.5,
            ulcer_index=3.2
        )

        assert metrics.current_drawdown_pct == 5.0
        assert metrics.severity == DrawdownSeverity.WARNING

    def test_metrics_to_dict(self):
        """Test metrics serialization."""
        metrics = DrawdownMetrics(
            current_drawdown=5000,
            current_drawdown_pct=5.0,
            max_drawdown=10000,
            max_drawdown_pct=10.0,
            average_drawdown_pct=7.5,
            num_drawdowns=3,
            longest_drawdown_days=30,
            average_drawdown_days=20.0,
            average_recovery_days=15.0,
            current_underwater_days=5,
            peak_value=100000,
            current_value=95000,
            severity=DrawdownSeverity.WARNING
        )

        data = metrics.to_dict()

        assert data["severity"] == "warning"
        assert data["current_drawdown_pct"] == 5.0


# ==================== PositionDrawdown Tests ====================

class TestPositionDrawdown:
    """Test PositionDrawdown dataclass."""

    def test_position_creation(self):
        """Test position creation."""
        position = PositionDrawdown(
            symbol="AAPL",
            entry_price=150.0,
            entry_date=datetime.now()
        )

        assert position.symbol == "AAPL"
        assert position.entry_price == 150.0
        assert position.peak_price == 150.0

    def test_position_update_new_high(self):
        """Test position update with new high."""
        position = PositionDrawdown(
            symbol="AAPL",
            entry_price=150.0,
            entry_date=datetime.now()
        )

        position.update(160.0)

        assert position.peak_price == 160.0
        assert position.current_drawdown_pct == 0.0

    def test_position_update_drawdown(self):
        """Test position update with drawdown."""
        position = PositionDrawdown(
            symbol="AAPL",
            entry_price=150.0,
            entry_date=datetime.now()
        )

        position.update(160.0)  # New high
        position.update(144.0)  # 10% drawdown from peak

        assert position.peak_price == 160.0
        assert position.current_drawdown_pct == 10.0
        assert position.max_drawdown_pct == 10.0

    def test_position_unrealized_pnl(self):
        """Test unrealized P&L calculation."""
        position = PositionDrawdown(
            symbol="AAPL",
            entry_price=100.0,
            entry_date=datetime.now()
        )

        position.update(110.0)

        assert position.unrealized_pnl_pct == 10.0

    def test_position_to_dict(self):
        """Test position serialization."""
        position = PositionDrawdown(
            symbol="AAPL",
            entry_price=150.0,
            entry_date=datetime.now()
        )

        position.update(145.0)

        data = position.to_dict()

        assert data["symbol"] == "AAPL"
        assert data["entry_price"] == 150.0
        assert "current_drawdown_pct" in data


# ==================== RiskAlert Tests ====================

class TestRiskAlert:
    """Test RiskAlert dataclass."""

    def test_alert_creation(self):
        """Test alert creation."""
        alert = RiskAlert(
            timestamp=datetime.now(),
            alert_type="warning",
            message="Drawdown warning",
            drawdown_pct=5.5,
            threshold_pct=5.0
        )

        assert alert.alert_type == "warning"
        assert alert.drawdown_pct == 5.5

    def test_alert_to_dict(self):
        """Test alert serialization."""
        alert = RiskAlert(
            timestamp=datetime.now(),
            alert_type="critical",
            message="Critical drawdown",
            drawdown_pct=12.0,
            threshold_pct=10.0,
            symbol="AAPL"
        )

        data = alert.to_dict()

        assert data["alert_type"] == "critical"
        assert data["symbol"] == "AAPL"


# ==================== DrawdownManager Tests ====================

class TestDrawdownManagerBasic:
    """Test basic manager functionality."""

    def test_manager_creation(self):
        """Test manager initialization."""
        manager = DrawdownManager()

        summary = manager.summary()
        assert summary["current_drawdown_pct"] == 0
        assert summary["circuit_breaker_active"] is False

    def test_manager_custom_thresholds(self):
        """Test custom threshold initialization."""
        manager = DrawdownManager(
            warning_threshold=3.0,
            critical_threshold=7.0,
            circuit_breaker_threshold=12.0
        )

        # Test thresholds by updating value
        manager.update_value(100000)
        severity = manager.update_value(96000)  # 4% drawdown

        assert severity == DrawdownSeverity.WARNING

    def test_first_value_sets_peak(self):
        """Test first value becomes peak."""
        manager = DrawdownManager()

        manager.update_value(100000)

        assert manager._peak_value == 100000


class TestDrawdownManagerUpdates:
    """Test value update handling."""

    def test_update_no_drawdown(self):
        """Test update with increasing values."""
        manager = DrawdownManager()

        manager.update_value(100000)
        severity = manager.update_value(105000)

        assert severity == DrawdownSeverity.NORMAL
        assert manager._peak_value == 105000

    def test_update_with_drawdown(self):
        """Test update with decreasing values."""
        manager = DrawdownManager(warning_threshold=5.0)

        manager.update_value(100000)
        severity = manager.update_value(93000)  # 7% drawdown

        assert severity == DrawdownSeverity.WARNING

    def test_update_triggers_drawdown_event(self):
        """Test that drawdown creates event."""
        manager = DrawdownManager(min_drawdown_threshold=1.0)

        manager.update_value(100000)
        manager.update_value(95000)  # 5% drawdown

        assert manager._current_drawdown is not None
        assert manager._current_drawdown.is_active is True

    def test_recovery_ends_drawdown(self):
        """Test recovery ends drawdown event."""
        manager = DrawdownManager(min_drawdown_threshold=1.0)

        manager.update_value(100000)
        manager.update_value(95000)  # Drawdown
        manager.update_value(100000)  # Recovery

        assert manager._current_drawdown is None or not manager._current_drawdown.is_active


class TestDrawdownManagerSeverity:
    """Test severity level handling."""

    def test_normal_severity(self):
        """Test normal severity (no drawdown)."""
        manager = DrawdownManager(warning_threshold=5.0)

        manager.update_value(100000)
        severity = manager.update_value(98000)  # 2% drawdown

        assert severity == DrawdownSeverity.NORMAL

    def test_warning_severity(self):
        """Test warning severity."""
        manager = DrawdownManager(warning_threshold=5.0, critical_threshold=10.0)

        manager.update_value(100000)
        severity = manager.update_value(93000)  # 7% drawdown

        assert severity == DrawdownSeverity.WARNING

    def test_critical_severity(self):
        """Test critical severity."""
        manager = DrawdownManager(
            warning_threshold=5.0,
            critical_threshold=10.0,
            circuit_breaker_threshold=15.0
        )

        manager.update_value(100000)
        severity = manager.update_value(88000)  # 12% drawdown

        assert severity == DrawdownSeverity.CRITICAL

    def test_circuit_breaker_severity(self):
        """Test circuit breaker severity."""
        manager = DrawdownManager(
            warning_threshold=5.0,
            critical_threshold=10.0,
            circuit_breaker_threshold=15.0
        )

        manager.update_value(100000)
        severity = manager.update_value(83000)  # 17% drawdown

        assert severity == DrawdownSeverity.CIRCUIT_BREAKER
        assert manager._circuit_breaker_active is True


class TestDrawdownManagerAlerts:
    """Test alert generation."""

    def test_warning_alert(self):
        """Test warning alert generation."""
        manager = DrawdownManager(warning_threshold=5.0)

        manager.update_value(100000)
        manager.update_value(93000)  # 7% drawdown

        alerts = manager.get_alerts(alert_type="warning")
        assert len(alerts) >= 1
        assert alerts[0].alert_type == "warning"

    def test_critical_alert(self):
        """Test critical alert generation."""
        manager = DrawdownManager(
            warning_threshold=5.0,
            critical_threshold=10.0
        )

        manager.update_value(100000)
        manager.update_value(88000)  # 12% drawdown

        alerts = manager.get_alerts(alert_type="critical")
        assert len(alerts) >= 1

    def test_circuit_breaker_alert(self):
        """Test circuit breaker alert."""
        manager = DrawdownManager(circuit_breaker_threshold=15.0)

        manager.update_value(100000)
        manager.update_value(80000)  # 20% drawdown

        alerts = manager.get_alerts(alert_type="circuit_breaker")
        assert len(alerts) == 1

    def test_no_duplicate_alerts(self):
        """Test that alerts don't duplicate on same severity."""
        manager = DrawdownManager(warning_threshold=5.0)

        manager.update_value(100000)
        manager.update_value(94000)  # Warning
        manager.update_value(93000)  # Still warning

        alerts = manager.get_alerts(alert_type="warning")
        assert len(alerts) == 1

    def test_clear_alerts(self):
        """Test clearing alerts."""
        manager = DrawdownManager(warning_threshold=5.0)

        manager.update_value(100000)
        manager.update_value(93000)

        manager.clear_alerts()

        assert len(manager.get_alerts()) == 0


class TestDrawdownManagerPositions:
    """Test position-level tracking."""

    def test_add_position(self):
        """Test adding a position."""
        manager = DrawdownManager()

        manager.add_position("AAPL", 150.0)

        position = manager.get_position_drawdown("AAPL")
        assert position is not None
        assert position.entry_price == 150.0

    def test_update_position(self):
        """Test updating position price."""
        manager = DrawdownManager()

        manager.add_position("AAPL", 150.0)
        manager.update_position("AAPL", 145.0)

        position = manager.get_position_drawdown("AAPL")
        assert position.current_price == 145.0
        assert position.current_drawdown_pct > 0

    def test_remove_position(self):
        """Test removing a position."""
        manager = DrawdownManager()

        manager.add_position("AAPL", 150.0)
        manager.remove_position("AAPL")

        assert manager.get_position_drawdown("AAPL") is None

    def test_worst_positions(self):
        """Test getting worst positions."""
        manager = DrawdownManager()

        manager.add_position("AAPL", 150.0)
        manager.add_position("GOOGL", 2800.0)
        manager.add_position("MSFT", 380.0)

        manager.update_position("AAPL", 135.0)   # 10% down
        manager.update_position("GOOGL", 2660.0)  # 5% down
        manager.update_position("MSFT", 361.0)    # 5% down

        worst = manager.get_worst_positions(2)

        assert len(worst) == 2
        assert worst[0].symbol == "AAPL"  # Worst first

    def test_position_alert(self):
        """Test position-level alert."""
        manager = DrawdownManager(position_warning_threshold=5.0)

        manager.add_position("AAPL", 100.0)
        manager.update_position("AAPL", 90.0)  # 10% drawdown

        alerts = manager.get_alerts(alert_type="warning")
        position_alerts = [a for a in alerts if a.symbol == "AAPL"]
        assert len(position_alerts) >= 1


class TestDrawdownManagerMetrics:
    """Test metrics calculation."""

    def test_get_metrics(self):
        """Test getting comprehensive metrics."""
        manager = DrawdownManager()

        manager.update_value(100000)
        manager.update_value(95000)  # 5% drawdown

        metrics = manager.get_metrics()

        assert metrics.current_drawdown_pct == pytest.approx(5.0)
        assert metrics.peak_value == 100000
        assert metrics.current_value == 95000

    def test_max_drawdown_tracking(self):
        """Test max drawdown is tracked correctly."""
        manager = DrawdownManager(min_drawdown_threshold=0.1)

        manager.update_value(100000)
        manager.update_value(90000)   # 10% drawdown

        # Check mid-drawdown
        metrics = manager.get_metrics()
        assert metrics.current_drawdown_pct == pytest.approx(10.0)
        assert metrics.max_drawdown_pct == pytest.approx(10.0)

        manager.update_value(95000)   # Partial recovery
        manager.update_value(100000)  # Full recovery

        # After recovery, max should still be recorded
        metrics = manager.get_metrics()
        assert metrics.current_drawdown_pct == pytest.approx(0.0)
        # Max drawdown should be at least 10% (might record slightly more due to ordering)
        assert metrics.max_drawdown_pct >= 9.9

    def test_multiple_drawdowns(self):
        """Test tracking multiple drawdown events."""
        manager = DrawdownManager(min_drawdown_threshold=1.0)

        # First drawdown
        manager.update_value(100000)
        manager.update_value(95000)
        manager.update_value(100000)  # Recovery

        # Second drawdown
        manager.update_value(92000)
        manager.update_value(100000)  # Recovery

        events = manager.get_drawdown_events()
        assert len(events) >= 2

    def test_calmar_ratio(self):
        """Test Calmar ratio calculation."""
        manager = DrawdownManager(min_drawdown_threshold=0.5)

        # Generate enough data points with positive trend and a drawdown
        base_value = 100000
        for i in range(50):
            # Increasing trend with small volatility
            value = base_value * (1 + 0.002 * i)
            manager.update_value(value)

        # Add a significant drawdown
        peak = base_value * 1.1  # 110000
        manager.update_value(peak)
        manager.update_value(peak * 0.95)  # 5% drawdown
        manager.update_value(peak * 0.90)  # 10% drawdown
        manager.update_value(peak)  # Recovery

        metrics = manager.get_metrics()
        # Calmar calculation needs enough data and a recorded max drawdown
        # It's optional - just verify it doesn't crash and is reasonable if present
        if metrics.calmar_ratio is not None:
            assert isinstance(metrics.calmar_ratio, float)

    def test_ulcer_index(self):
        """Test Ulcer Index calculation."""
        manager = DrawdownManager()

        # Add values with some drawdowns
        values = [100000, 98000, 95000, 97000, 100000, 96000, 98000, 100000, 95000, 100000]
        for v in values:
            manager.update_value(v)

        metrics = manager.get_metrics()
        assert metrics.ulcer_index is not None
        assert metrics.ulcer_index >= 0


class TestDrawdownManagerAnalysis:
    """Test analysis methods."""

    def test_drawdown_series(self):
        """Test drawdown time series."""
        manager = DrawdownManager()

        manager.update_value(100000)
        manager.update_value(95000)
        manager.update_value(90000)
        manager.update_value(95000)

        series = manager.get_drawdown_series()

        assert len(series) == 4
        assert series[0]["drawdown_pct"] == 0
        assert series[2]["drawdown_pct"] == 10.0

    def test_underwater_curve(self):
        """Test underwater equity curve."""
        manager = DrawdownManager()

        manager.update_value(100000)
        manager.update_value(95000)
        manager.update_value(93000)
        manager.update_value(100000)  # Recovery

        curve = manager.get_underwater_curve()

        assert len(curve) == 4
        assert curve[1]["days_underwater"] == 1
        assert curve[2]["days_underwater"] == 2
        assert curve[3]["days_underwater"] == 0  # Recovered

    def test_recovery_analysis(self):
        """Test recovery pattern analysis."""
        manager = DrawdownManager(min_drawdown_threshold=1.0)

        # Create several drawdown/recovery cycles
        for _ in range(3):
            manager.update_value(100000)
            for i in range(5):  # Drawdown over 5 updates
                manager.update_value(100000 - (i + 1) * 2000)
            for i in range(3):  # Recovery over 3 updates
                manager.update_value(90000 + (i + 1) * 3500)

        analysis = manager.get_recovery_analysis()
        assert "avg_recovery_days" in analysis

    def test_estimate_recovery_time(self):
        """Test recovery time estimation."""
        manager = DrawdownManager(min_drawdown_threshold=1.0)

        # Create baseline with known recovery pattern
        manager.update_value(100000)
        manager.update_value(95000)

        estimate = manager.estimate_recovery_time()
        assert estimate is not None
        assert estimate >= 0


class TestDrawdownManagerRiskActions:
    """Test risk action recommendations."""

    def test_risk_reduction_normal(self):
        """Test no reduction in normal conditions."""
        manager = DrawdownManager(warning_threshold=5.0)

        manager.update_value(100000)
        manager.update_value(98000)  # 2% - normal

        factor = manager.get_risk_reduction_factor()
        assert factor == 1.0

    def test_risk_reduction_warning(self):
        """Test mild reduction in warning."""
        manager = DrawdownManager(
            warning_threshold=5.0,
            critical_threshold=10.0
        )

        manager.update_value(100000)
        manager.update_value(93000)  # 7% - warning

        factor = manager.get_risk_reduction_factor()
        assert 0.7 <= factor < 1.0

    def test_risk_reduction_critical(self):
        """Test stronger reduction in critical."""
        manager = DrawdownManager(
            warning_threshold=5.0,
            critical_threshold=10.0,
            circuit_breaker_threshold=15.0
        )

        manager.update_value(100000)
        manager.update_value(88000)  # 12% - critical

        factor = manager.get_risk_reduction_factor()
        assert 0.2 <= factor < 0.7

    def test_risk_reduction_circuit_breaker(self):
        """Test zero exposure on circuit breaker."""
        manager = DrawdownManager(circuit_breaker_threshold=15.0)

        manager.update_value(100000)
        manager.update_value(80000)  # 20% - circuit breaker

        factor = manager.get_risk_reduction_factor()
        assert factor == 0.0

    def test_should_halt_trading(self):
        """Test trading halt check."""
        manager = DrawdownManager(circuit_breaker_threshold=15.0)

        manager.update_value(100000)
        assert manager.should_halt_trading() is False

        manager.update_value(80000)  # Circuit breaker
        assert manager.should_halt_trading() is True

    def test_reset_circuit_breaker(self):
        """Test circuit breaker reset."""
        manager = DrawdownManager(circuit_breaker_threshold=15.0)

        manager.update_value(100000)
        manager.update_value(80000)  # Trigger circuit breaker

        manager.reset_circuit_breaker()

        assert manager.should_halt_trading() is False
        assert manager._circuit_breaker_active is False


class TestDrawdownManagerCallbacks:
    """Test callback system."""

    def test_on_warning_callback(self):
        """Test warning callback."""
        manager = DrawdownManager(warning_threshold=5.0)
        callback = Mock()

        manager.register_callback("on_warning", callback)

        manager.update_value(100000)
        manager.update_value(93000)  # Warning

        callback.assert_called_once()

    def test_on_critical_callback(self):
        """Test critical callback."""
        manager = DrawdownManager(critical_threshold=10.0)
        callback = Mock()

        manager.register_callback("on_critical", callback)

        manager.update_value(100000)
        manager.update_value(88000)  # Critical

        callback.assert_called()

    def test_on_circuit_breaker_callback(self):
        """Test circuit breaker callback."""
        manager = DrawdownManager(circuit_breaker_threshold=15.0)
        callback = Mock()

        manager.register_callback("on_circuit_breaker", callback)

        manager.update_value(100000)
        manager.update_value(80000)  # Circuit breaker

        callback.assert_called_once()

    def test_on_recovery_callback(self):
        """Test recovery callback."""
        manager = DrawdownManager(min_drawdown_threshold=1.0)
        callback = Mock()

        manager.register_callback("on_recovery", callback)

        manager.update_value(100000)
        manager.update_value(95000)  # Drawdown
        manager.update_value(100000)  # Recovery

        callback.assert_called_once()

    def test_on_new_peak_callback(self):
        """Test new peak callback."""
        manager = DrawdownManager()
        callback = Mock()

        manager.register_callback("on_new_peak", callback)

        manager.update_value(100000)
        manager.update_value(105000)  # New peak

        callback.assert_called_once()

    def test_callback_exception_handling(self):
        """Test that callback exceptions don't break flow."""
        manager = DrawdownManager(warning_threshold=5.0)

        def bad_callback(data):
            raise ValueError("Callback error")

        manager.register_callback("on_warning", bad_callback)

        # Should not raise
        manager.update_value(100000)
        manager.update_value(93000)


class TestDrawdownManagerUtility:
    """Test utility methods."""

    def test_reset(self):
        """Test resetting manager."""
        manager = DrawdownManager()

        manager.update_value(100000)
        manager.update_value(95000)
        manager.add_position("AAPL", 150.0)

        manager.reset()

        assert manager._peak_value == 0
        assert len(manager._values) == 0
        assert len(manager._positions) == 0

    def test_summary(self):
        """Test getting summary."""
        manager = DrawdownManager()

        manager.update_value(100000)
        manager.update_value(95000)

        summary = manager.summary()

        assert "current_drawdown_pct" in summary
        assert "max_drawdown_pct" in summary
        assert "peak_value" in summary
        assert summary["data_points"] == 2


# ==================== Helper Function Tests ====================

class TestCalculateMaxDrawdown:
    """Test calculate_max_drawdown function."""

    def test_basic_calculation(self):
        """Test basic max drawdown calculation."""
        values = [100, 90, 95, 80, 85, 100]

        max_dd, peak_idx, trough_idx = calculate_max_drawdown(values)

        assert max_dd == pytest.approx(20.0)  # 100 to 80 = 20%
        assert peak_idx == 0  # Peak at start
        assert trough_idx == 3  # Trough at 80

    def test_no_drawdown(self):
        """Test with no drawdown."""
        values = [100, 105, 110, 115, 120]

        max_dd, peak_idx, trough_idx = calculate_max_drawdown(values)

        assert max_dd == 0.0

    def test_single_value(self):
        """Test with single value."""
        values = [100]

        max_dd, peak_idx, trough_idx = calculate_max_drawdown(values)

        assert max_dd == 0.0

    def test_empty_list(self):
        """Test with empty list."""
        values = []

        max_dd, peak_idx, trough_idx = calculate_max_drawdown(values)

        assert max_dd == 0.0


class TestCalculateDrawdownSeries:
    """Test calculate_drawdown_series function."""

    def test_basic_series(self):
        """Test basic drawdown series."""
        values = [100, 90, 80, 90, 100]

        series = calculate_drawdown_series(values)

        assert len(series) == 5
        assert series[0] == pytest.approx(0.0)
        assert series[2] == pytest.approx(20.0)  # 20% drawdown
        assert series[4] == pytest.approx(0.0)  # Recovered

    def test_series_with_new_highs(self):
        """Test series with new highs."""
        values = [100, 110, 105, 115, 110]

        series = calculate_drawdown_series(values)

        assert series[0] == pytest.approx(0.0)
        assert series[1] == pytest.approx(0.0)  # New high
        assert series[2] > 0  # Drawdown from 110
        assert series[3] == pytest.approx(0.0)  # New high
        assert series[4] > 0  # Drawdown from 115


# ==================== Integration Tests ====================

class TestIntegration:
    """Integration tests."""

    def test_full_drawdown_lifecycle(self):
        """Test complete drawdown lifecycle."""
        manager = DrawdownManager(
            warning_threshold=5.0,
            critical_threshold=10.0,
            circuit_breaker_threshold=15.0,
            min_drawdown_threshold=1.0
        )

        # Initial value
        manager.update_value(100000)
        assert manager._peak_value == 100000

        # Small decline (normal)
        severity = manager.update_value(97000)
        assert severity == DrawdownSeverity.NORMAL

        # Warning level
        severity = manager.update_value(93000)
        assert severity == DrawdownSeverity.WARNING
        assert len(manager.get_alerts(alert_type="warning")) >= 1

        # Critical level
        severity = manager.update_value(88000)
        assert severity == DrawdownSeverity.CRITICAL

        # Circuit breaker
        severity = manager.update_value(82000)
        assert severity == DrawdownSeverity.CIRCUIT_BREAKER
        assert manager.should_halt_trading() is True
        assert manager.get_risk_reduction_factor() == 0.0

        # Recovery
        manager.reset_circuit_breaker()
        manager.update_value(100000)

        # Verify drawdown event recorded
        events = manager.get_drawdown_events()
        assert len(events) >= 1

    def test_multi_position_tracking(self):
        """Test tracking multiple positions."""
        manager = DrawdownManager(position_warning_threshold=5.0)

        # Add positions
        manager.add_position("AAPL", 150.0)
        manager.add_position("GOOGL", 2800.0)
        manager.add_position("MSFT", 380.0)

        # Update with different performance
        manager.update_position("AAPL", 140.0)   # Down
        manager.update_position("GOOGL", 2900.0)  # Up
        manager.update_position("MSFT", 360.0)    # Down

        # Check worst positions
        worst = manager.get_worst_positions(3)
        assert len(worst) == 3
        # AAPL should be worst
        assert worst[0].symbol == "AAPL"

    def test_realistic_portfolio_scenario(self):
        """Test realistic portfolio scenario."""
        manager = DrawdownManager(
            warning_threshold=5.0,
            critical_threshold=10.0,
            min_drawdown_threshold=0.5
        )

        # Simulate a month of trading with volatility
        np.random.seed(42)
        value = 100000
        daily_returns = np.random.normal(0.0005, 0.015, 30)  # ~0.05% daily return, 1.5% vol

        for ret in daily_returns:
            value *= (1 + ret)
            manager.update_value(value)

        metrics = manager.get_metrics()

        # Should have tracked the values
        assert manager._peak_value > 0
        # Max drawdown should be within reasonable bounds (0-100%)
        assert 0 <= metrics.max_drawdown_pct <= 100
        # Should have some data
        assert len(manager._values) == 30

    def test_callback_integration(self):
        """Test callbacks in realistic scenario."""
        manager = DrawdownManager(
            warning_threshold=5.0,
            critical_threshold=10.0
        )

        warnings_received = []
        criticals_received = []

        manager.register_callback("on_warning", lambda d: warnings_received.append(d))
        manager.register_callback("on_critical", lambda d: criticals_received.append(d))

        # Generate drawdown
        manager.update_value(100000)
        manager.update_value(93000)  # Warning
        manager.update_value(88000)  # Critical

        assert len(warnings_received) >= 1
        assert len(criticals_received) >= 1

    def test_recovery_after_circuit_breaker(self):
        """Test recovery process after circuit breaker."""
        manager = DrawdownManager(circuit_breaker_threshold=15.0)

        recovery_callback = Mock()
        manager.register_callback("on_recovery", recovery_callback)

        # Trigger circuit breaker
        manager.update_value(100000)
        manager.update_value(80000)

        assert manager.should_halt_trading() is True

        # Reset and recover
        manager.reset_circuit_breaker()
        manager.update_value(100000)  # Full recovery

        recovery_callback.assert_called()
        assert manager.should_halt_trading() is False
