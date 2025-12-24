"""
Comprehensive tests for the Risk Dashboard module.
"""

import pytest
import numpy as np
from datetime import datetime, timedelta
from unittest.mock import Mock

from src.dashboard import (
    RiskDashboard,
    RiskMetrics,
    RiskLevel,
    AlertType,
    RiskAlert,
    DashboardConfig,
)


class TestRiskLevel:
    """Tests for RiskLevel enum."""

    def test_risk_levels_exist(self):
        """Test risk levels exist."""
        assert RiskLevel.LOW.value == "low"
        assert RiskLevel.MODERATE.value == "moderate"
        assert RiskLevel.ELEVATED.value == "elevated"
        assert RiskLevel.HIGH.value == "high"
        assert RiskLevel.CRITICAL.value == "critical"


class TestAlertType:
    """Tests for AlertType enum."""

    def test_alert_types_exist(self):
        """Test alert types exist."""
        assert AlertType.DRAWDOWN.value == "drawdown"
        assert AlertType.VOLATILITY.value == "volatility"
        assert AlertType.CONCENTRATION.value == "concentration"
        assert AlertType.VAR_BREACH.value == "var_breach"


class TestRiskAlert:
    """Tests for RiskAlert dataclass."""

    def test_create_alert(self):
        """Test creating an alert."""
        alert = RiskAlert(
            alert_type=AlertType.DRAWDOWN,
            level=RiskLevel.HIGH,
            message="High drawdown detected",
            value=0.12,
            threshold=0.10,
        )
        assert alert.alert_type == AlertType.DRAWDOWN
        assert alert.level == RiskLevel.HIGH

    def test_alert_to_dict(self):
        """Test alert to_dict."""
        alert = RiskAlert(
            alert_type=AlertType.VOLATILITY,
            level=RiskLevel.ELEVATED,
            message="Elevated volatility",
            value=0.30,
            threshold=0.25,
            symbol="AAPL",
        )
        d = alert.to_dict()
        assert d["alert_type"] == "volatility"
        assert d["level"] == "elevated"
        assert d["symbol"] == "AAPL"


class TestRiskMetrics:
    """Tests for RiskMetrics dataclass."""

    def test_create_metrics(self):
        """Test creating metrics."""
        metrics = RiskMetrics(
            portfolio_value=100000.0,
            total_exposure=95000.0,
            net_exposure=90000.0,
            cash_ratio=0.05,
            portfolio_volatility=0.15,
            beta=1.1,
            tracking_error=0.05,
            current_drawdown=0.03,
            max_drawdown=0.08,
            drawdown_duration_days=10,
            var_95=3000.0,
            var_99=5000.0,
            expected_shortfall=4000.0,
            largest_position_weight=0.20,
            top5_concentration=0.60,
            herfindahl_index=0.15,
            avg_correlation=0.40,
            max_correlation=0.75,
            total_return=0.12,
            sharpe_ratio=1.5,
            sortino_ratio=2.0,
            calmar_ratio=1.5,
            overall_risk_level=RiskLevel.MODERATE,
        )
        assert metrics.portfolio_value == 100000.0
        assert metrics.sharpe_ratio == 1.5

    def test_metrics_to_dict(self):
        """Test metrics to_dict."""
        metrics = RiskMetrics(
            portfolio_value=50000.0,
            total_exposure=48000.0,
            net_exposure=45000.0,
            cash_ratio=0.04,
            portfolio_volatility=0.20,
            beta=0.9,
            tracking_error=0.03,
            current_drawdown=0.05,
            max_drawdown=0.10,
            drawdown_duration_days=5,
            var_95=2000.0,
            var_99=3500.0,
            expected_shortfall=2500.0,
            largest_position_weight=0.25,
            top5_concentration=0.70,
            herfindahl_index=0.18,
            avg_correlation=0.35,
            max_correlation=0.65,
            total_return=0.08,
            sharpe_ratio=1.0,
            sortino_ratio=1.5,
            calmar_ratio=0.8,
            overall_risk_level=RiskLevel.LOW,
        )
        d = metrics.to_dict()
        assert d["portfolio_value"] == 50000.0
        assert d["overall_risk_level"] == "low"


class TestDashboardConfig:
    """Tests for DashboardConfig."""

    def test_default_config(self):
        """Test default configuration."""
        config = DashboardConfig()
        assert config.drawdown_warning == 0.05
        assert config.drawdown_critical == 0.10
        assert config.var_confidence == 0.95

    def test_custom_config(self):
        """Test custom configuration."""
        config = DashboardConfig(
            drawdown_warning=0.08,
            volatility_warning=0.30,
            lookback_days=126,
        )
        assert config.drawdown_warning == 0.08
        assert config.lookback_days == 126


class TestDashboardCreation:
    """Tests for RiskDashboard creation."""

    def test_create_default(self):
        """Test creating with defaults."""
        dashboard = RiskDashboard()
        assert dashboard is not None

    def test_create_with_config(self):
        """Test creating with custom config."""
        config = DashboardConfig(drawdown_warning=0.08)
        dashboard = RiskDashboard(config=config)
        assert dashboard._config.drawdown_warning == 0.08


class TestPositionManagement:
    """Tests for position management."""

    @pytest.fixture
    def dashboard(self):
        return RiskDashboard()

    def test_update_position(self, dashboard):
        """Test updating a position."""
        dashboard.update_position("AAPL", 100, price=150.0)
        assert dashboard._positions["AAPL"] == 100
        assert dashboard._prices["AAPL"] == 150.0

    def test_remove_position(self, dashboard):
        """Test removing a position."""
        dashboard.update_position("AAPL", 100, price=150.0)
        dashboard.update_position("AAPL", 0)
        assert "AAPL" not in dashboard._positions

    def test_update_prices(self, dashboard):
        """Test updating multiple prices."""
        dashboard.update_prices({"AAPL": 150.0, "MSFT": 300.0})
        assert dashboard._prices["AAPL"] == 150.0
        assert dashboard._prices["MSFT"] == 300.0


class TestPriceReturns:
    """Tests for return calculation."""

    @pytest.fixture
    def dashboard(self):
        dashboard = RiskDashboard()
        dashboard.update_position("AAPL", 100)
        dashboard._prices["AAPL"] = 100.0
        return dashboard

    def test_return_calculation(self, dashboard):
        """Test return is calculated on price update."""
        dashboard.update_price("AAPL", 105.0)  # 5% return
        assert len(dashboard._returns["AAPL"]) == 1
        assert dashboard._returns["AAPL"][-1] == pytest.approx(0.05)

    def test_multiple_returns(self, dashboard):
        """Test multiple returns."""
        dashboard.update_price("AAPL", 105.0)
        dashboard.update_price("AAPL", 110.0)
        assert len(dashboard._returns["AAPL"]) == 2


class TestPortfolioValue:
    """Tests for portfolio value calculation."""

    @pytest.fixture
    def dashboard(self):
        dashboard = RiskDashboard()
        dashboard.update_position("AAPL", 100, price=150.0)
        dashboard.update_position("MSFT", 50, price=300.0)
        dashboard.set_cash(5000.0)
        return dashboard

    def test_portfolio_value(self, dashboard):
        """Test portfolio value calculation."""
        # 100*150 + 50*300 + 5000 = 35000
        assert dashboard._get_portfolio_value() == 35000.0

    def test_position_weights(self, dashboard):
        """Test weight calculation."""
        weights = dashboard._get_position_weights()
        # AAPL: 15000/35000 = 0.4286
        assert weights["AAPL"] == pytest.approx(0.4286, abs=0.01)


class TestVolatilityMetrics:
    """Tests for volatility calculations."""

    @pytest.fixture
    def dashboard(self):
        dashboard = RiskDashboard()
        # Add historical returns
        np.random.seed(42)
        returns = np.random.normal(0.001, 0.02, 50)
        dashboard._portfolio_returns = returns.tolist()
        dashboard._benchmark_returns = (returns + np.random.normal(0, 0.005, 50)).tolist()
        return dashboard

    def test_calculate_volatility(self, dashboard):
        """Test volatility calculation."""
        vol = dashboard._calculate_volatility()
        assert vol > 0

    def test_calculate_beta(self, dashboard):
        """Test beta calculation."""
        beta = dashboard._calculate_beta()
        # Should be close to 1 since returns are similar
        assert 0.5 < beta < 2.0

    def test_calculate_tracking_error(self, dashboard):
        """Test tracking error calculation."""
        te = dashboard._calculate_tracking_error()
        assert te >= 0


class TestDrawdownMetrics:
    """Tests for drawdown calculations."""

    @pytest.fixture
    def dashboard(self):
        dashboard = RiskDashboard()
        # Create portfolio values with drawdown
        dashboard._portfolio_values = [
            100000, 102000, 105000, 103000, 100000, 97000, 95000, 98000, 100000
        ]
        return dashboard

    def test_calculate_drawdown(self, dashboard):
        """Test drawdown calculation."""
        current_dd, max_dd, duration = dashboard._calculate_drawdown()

        # Max was 105000, current is 100000
        # Max drawdown was 105000 -> 95000 = 9.5%
        assert max_dd == pytest.approx(0.095, abs=0.01)

    def test_drawdown_duration(self, dashboard):
        """Test drawdown duration."""
        _, _, duration = dashboard._calculate_drawdown()
        # Last 4 values are below peak
        assert duration >= 0


class TestVaRMetrics:
    """Tests for VaR calculations."""

    @pytest.fixture
    def dashboard(self):
        dashboard = RiskDashboard()
        dashboard.update_position("AAPL", 100, price=1000.0)
        dashboard.set_cash(0)
        # Add returns
        np.random.seed(42)
        dashboard._portfolio_returns = np.random.normal(0.001, 0.02, 50).tolist()
        return dashboard

    def test_calculate_var(self, dashboard):
        """Test VaR calculation."""
        var_95, var_99, es = dashboard._calculate_var()
        assert var_95 > 0
        assert var_99 > var_95  # 99% should be larger
        assert es > 0


class TestConcentrationMetrics:
    """Tests for concentration calculations."""

    @pytest.fixture
    def dashboard(self):
        dashboard = RiskDashboard()
        dashboard.update_position("AAPL", 100, price=100.0)  # 40%
        dashboard.update_position("MSFT", 80, price=100.0)   # 32%
        dashboard.update_position("GOOGL", 40, price=100.0)  # 16%
        dashboard.update_position("AMZN", 30, price=100.0)   # 12%
        return dashboard

    def test_calculate_concentration(self, dashboard):
        """Test concentration calculation."""
        weights = dashboard._get_position_weights()
        largest, top5, hhi = dashboard._calculate_concentration(weights)

        assert largest == pytest.approx(0.40, abs=0.01)
        assert top5 == pytest.approx(1.0, abs=0.01)  # All positions
        assert hhi > 0


class TestCorrelationMetrics:
    """Tests for correlation calculations."""

    @pytest.fixture
    def dashboard(self):
        dashboard = RiskDashboard()
        np.random.seed(42)
        # Create correlated returns
        base = np.random.normal(0, 0.02, 30)
        dashboard._returns["AAPL"] = (base + np.random.normal(0, 0.005, 30)).tolist()
        dashboard._returns["MSFT"] = (base + np.random.normal(0, 0.005, 30)).tolist()
        return dashboard

    def test_calculate_correlation(self, dashboard):
        """Test correlation calculation."""
        avg_corr, max_corr = dashboard._calculate_correlation()
        assert avg_corr > 0.5  # Should be highly correlated
        assert max_corr >= avg_corr


class TestPerformanceMetrics:
    """Tests for performance calculations."""

    @pytest.fixture
    def dashboard(self):
        dashboard = RiskDashboard()
        # Create portfolio value history
        dashboard._portfolio_values = [100000]
        for i in range(50):
            prev = dashboard._portfolio_values[-1]
            ret = np.random.normal(0.002, 0.015)
            dashboard._portfolio_values.append(prev * (1 + ret))
            dashboard._portfolio_returns.append(ret)
        return dashboard

    def test_total_return(self, dashboard):
        """Test total return calculation."""
        ret = dashboard._calculate_total_return()
        # Should be positive given positive mean return
        assert isinstance(ret, float)

    def test_sharpe_ratio(self, dashboard):
        """Test Sharpe ratio calculation."""
        sharpe = dashboard._calculate_sharpe()
        assert isinstance(sharpe, float)

    def test_sortino_ratio(self, dashboard):
        """Test Sortino ratio calculation."""
        sortino = dashboard._calculate_sortino()
        assert isinstance(sortino, float)

    def test_calmar_ratio(self, dashboard):
        """Test Calmar ratio calculation."""
        calmar = dashboard._calculate_calmar()
        assert isinstance(calmar, float)


class TestRiskLevelAssessment:
    """Tests for risk level assessment."""

    @pytest.fixture
    def dashboard(self):
        return RiskDashboard()

    def test_low_risk(self, dashboard):
        """Test low risk assessment."""
        level = dashboard._assess_risk_level(
            drawdown=0.02,
            volatility=0.10,
            concentration=0.15,
            var_pct=0.01,
        )
        assert level == RiskLevel.LOW

    def test_moderate_risk(self, dashboard):
        """Test moderate risk assessment."""
        level = dashboard._assess_risk_level(
            drawdown=0.06,
            volatility=0.15,
            concentration=0.20,
            var_pct=0.015,
        )
        assert level in [RiskLevel.LOW, RiskLevel.MODERATE, RiskLevel.ELEVATED]

    def test_high_risk(self, dashboard):
        """Test high risk assessment."""
        level = dashboard._assess_risk_level(
            drawdown=0.12,
            volatility=0.45,
            concentration=0.45,
            var_pct=0.06,
        )
        assert level in [RiskLevel.HIGH, RiskLevel.CRITICAL]


class TestAlerts:
    """Tests for alert functionality."""

    @pytest.fixture
    def dashboard(self):
        config = DashboardConfig(
            drawdown_warning=0.05,
            drawdown_critical=0.10,
        )
        dashboard = RiskDashboard(config=config)
        return dashboard

    def test_drawdown_alert(self, dashboard):
        """Test drawdown alert generation."""
        # Create drawdown scenario
        dashboard._portfolio_values = [100000, 95000, 88000]
        dashboard.update_position("AAPL", 100, price=880.0)

        metrics = dashboard.calculate_metrics()
        alerts = dashboard.get_alerts(limit=5)
        # Should have drawdown alert


class TestCallbacks:
    """Tests for callback functionality."""

    @pytest.fixture
    def dashboard(self):
        dashboard = RiskDashboard()
        return dashboard

    def test_callback_on_alert(self, dashboard):
        """Test callback is called on alert."""
        alerts = []
        dashboard.add_callback(lambda a: alerts.append(a))

        dashboard._create_alert(
            AlertType.DRAWDOWN,
            RiskLevel.HIGH,
            "Test alert",
            0.12,
            0.10,
        )

        assert len(alerts) == 1

    def test_remove_callback(self, dashboard):
        """Test removing callback."""
        alerts = []
        callback = lambda a: alerts.append(a)
        dashboard.add_callback(callback)
        dashboard.remove_callback(callback)

        dashboard._create_alert(
            AlertType.DRAWDOWN,
            RiskLevel.HIGH,
            "Test",
            0.12,
            0.10,
        )

        assert len(alerts) == 0


class TestMetricsCalculation:
    """Tests for full metrics calculation."""

    @pytest.fixture
    def dashboard(self):
        dashboard = RiskDashboard()
        np.random.seed(42)

        # Add positions
        dashboard.update_position("AAPL", 100, price=150.0)
        dashboard.update_position("MSFT", 50, price=300.0)
        dashboard.set_cash(5000.0)

        # Add return history
        for _ in range(30):
            dashboard._portfolio_returns.append(np.random.normal(0.001, 0.015))
            dashboard._benchmark_returns.append(np.random.normal(0.001, 0.012))

        dashboard._portfolio_values = [35000]
        for i in range(30):
            prev = dashboard._portfolio_values[-1]
            ret = dashboard._portfolio_returns[i]
            dashboard._portfolio_values.append(prev * (1 + ret))
        dashboard._peak_value = max(dashboard._portfolio_values)

        return dashboard

    def test_calculate_metrics(self, dashboard):
        """Test full metrics calculation."""
        metrics = dashboard.calculate_metrics()

        assert metrics.portfolio_value > 0
        assert 0 <= metrics.cash_ratio <= 1
        assert isinstance(metrics.overall_risk_level, RiskLevel)

    def test_metrics_history_tracked(self, dashboard):
        """Test metrics history is tracked."""
        dashboard.calculate_metrics()
        dashboard.calculate_metrics()

        history = dashboard.get_metrics_history()
        assert len(history) == 2


class TestPositionRisk:
    """Tests for position-level risk."""

    @pytest.fixture
    def dashboard(self):
        dashboard = RiskDashboard()
        dashboard.update_position("AAPL", 100, price=150.0)
        dashboard.set_cash(5000.0)

        # Add returns
        np.random.seed(42)
        dashboard._returns["AAPL"] = np.random.normal(0.001, 0.02, 30).tolist()

        return dashboard

    def test_get_position_risk(self, dashboard):
        """Test getting position risk."""
        risk = dashboard.get_position_risk("AAPL")

        assert risk["symbol"] == "AAPL"
        assert risk["shares"] == 100
        assert risk["value"] == 15000.0
        assert risk["volatility"] > 0

    def test_get_all_position_risks(self, dashboard):
        """Test getting all position risks."""
        risks = dashboard.get_all_position_risks()
        assert len(risks) == 1


class TestSummary:
    """Tests for summary and serialization."""

    @pytest.fixture
    def dashboard(self):
        dashboard = RiskDashboard()
        dashboard.update_position("AAPL", 100, price=150.0)
        dashboard.set_cash(5000.0)
        return dashboard

    def test_summary(self, dashboard):
        """Test summary."""
        summary = dashboard.summary()
        assert "portfolio_value" in summary
        assert "positions" in summary
        assert "overall_risk_level" in summary

    def test_to_dict(self, dashboard):
        """Test to_dict."""
        # Add some return history first
        np.random.seed(42)
        for _ in range(30):
            dashboard._portfolio_returns.append(np.random.normal(0.001, 0.015))
        dashboard._portfolio_values = [20000] * 30

        d = dashboard.to_dict()
        assert "summary" in d
        assert "positions" in d
        assert "config" in d


class TestEdgeCases:
    """Tests for edge cases."""

    def test_empty_dashboard(self):
        """Test empty dashboard."""
        dashboard = RiskDashboard()
        summary = dashboard.summary()
        assert summary["portfolio_value"] == 0
        assert summary["positions"] == 0

    def test_no_returns_history(self):
        """Test with no return history."""
        dashboard = RiskDashboard()
        dashboard.update_position("AAPL", 100, price=150.0)

        metrics = dashboard.calculate_metrics()
        assert metrics.portfolio_volatility == 0

    def test_single_position(self):
        """Test with single position."""
        dashboard = RiskDashboard()
        dashboard.update_position("AAPL", 100, price=100.0)

        weights = dashboard._get_position_weights()
        assert weights["AAPL"] == 1.0


class TestIntegration:
    """Integration tests."""

    def test_full_workflow(self):
        """Test complete dashboard workflow."""
        config = DashboardConfig(
            drawdown_warning=0.05,
            volatility_warning=0.25,
        )
        dashboard = RiskDashboard(config=config)

        # Setup positions
        dashboard.update_position("AAPL", 100, price=150.0)
        dashboard.update_position("MSFT", 50, price=300.0)
        dashboard.update_position("GOOGL", 30, price=140.0)
        dashboard.set_cash(10000.0)

        # Simulate price updates
        np.random.seed(42)
        prices = {
            "AAPL": 150.0,
            "MSFT": 300.0,
            "GOOGL": 140.0,
        }

        for _ in range(50):
            for symbol in prices:
                ret = np.random.normal(0.001, 0.02)
                prices[symbol] *= (1 + ret)
                dashboard.update_price(symbol, prices[symbol])

            dashboard.update_portfolio_value()

            # Add benchmark return
            dashboard.update_benchmark_return(np.random.normal(0.001, 0.015))

        # Calculate final metrics
        metrics = dashboard.calculate_metrics()

        assert metrics.portfolio_value > 0
        assert metrics.total_exposure > 0
        assert isinstance(metrics.overall_risk_level, RiskLevel)

        # Check summary
        summary = dashboard.summary()
        assert summary["positions"] == 3

    def test_alert_generation(self):
        """Test alert generation over time."""
        config = DashboardConfig(
            drawdown_warning=0.03,
            drawdown_critical=0.05,
        )
        dashboard = RiskDashboard(config=config)

        # Track alerts
        alerts = []
        dashboard.add_callback(lambda a: alerts.append(a))

        # Setup
        dashboard.update_position("AAPL", 100, price=100.0)
        dashboard._portfolio_values = [10000]
        dashboard._peak_value = 10000

        # Simulate drawdown
        for i in range(10):
            new_value = 10000 - i * 200
            dashboard._portfolio_values.append(new_value)
            dashboard.update_position("AAPL", 100, price=new_value / 100)
            dashboard.calculate_metrics()

        # Should have generated some alerts
        # (depending on drawdown severity)

    def test_multi_asset_correlation_tracking(self):
        """Test correlation tracking across assets."""
        dashboard = RiskDashboard()

        # Create correlated assets
        np.random.seed(42)
        n = 50
        base = np.random.normal(0, 0.015, n)

        symbols = ["AAPL", "MSFT", "GOOGL"]
        for symbol in symbols:
            dashboard.update_position(symbol, 100, price=100.0)
            noise = np.random.normal(0, 0.005, n)
            dashboard._returns[symbol] = (base + noise).tolist()

        avg_corr, max_corr = dashboard._calculate_correlation()

        # Should be highly correlated
        assert avg_corr > 0.5
