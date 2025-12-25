#!/usr/bin/env python3
"""
Tests for Risk Analytics Module
===============================
Comprehensive tests for risk metrics, position sizing, and monitoring.
"""

import pytest
import numpy as np
import sys
from datetime import datetime, timedelta
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.risk.analytics import (
    RiskAnalyzer,
    RiskMetrics,
    TradeRecord,
    PositionSizer,
    RiskMonitor
)


class TestTradeRecord:
    """Tests for TradeRecord dataclass"""

    @pytest.fixture
    def winning_trade(self):
        return TradeRecord(
            symbol="SPY",
            entry_date=datetime(2024, 1, 1),
            exit_date=datetime(2024, 1, 5),
            entry_price=480.0,
            exit_price=492.0,
            quantity=100,
            side="LONG",
            pnl=1200.0,
            return_pct=2.5
        )

    @pytest.fixture
    def losing_trade(self):
        return TradeRecord(
            symbol="AAPL",
            entry_date=datetime(2024, 1, 1),
            exit_date=datetime(2024, 1, 3),
            entry_price=190.0,
            exit_price=185.0,
            quantity=50,
            side="LONG",
            pnl=-250.0,
            return_pct=-2.63
        )

    def test_holding_days(self, winning_trade):
        """Holding days calculation"""
        assert winning_trade.holding_days == 4

    def test_is_winner_true(self, winning_trade):
        """Winning trade identified"""
        assert winning_trade.is_winner is True

    def test_is_winner_false(self, losing_trade):
        """Losing trade identified"""
        assert losing_trade.is_winner is False


class TestRiskAnalyzerBasics:
    """Basic tests for RiskAnalyzer"""

    @pytest.fixture
    def analyzer(self):
        return RiskAnalyzer(risk_free_rate=0.05)

    def test_empty_trades(self, analyzer):
        """Empty trades should return zero metrics"""
        metrics = analyzer.analyze_trades([])
        assert metrics.total_trades == 0
        assert metrics.sharpe_ratio == 0
        assert metrics.max_drawdown == 0

    def test_single_winning_trade(self, analyzer):
        """Single winning trade analysis"""
        trades = [TradeRecord(
            symbol="SPY",
            entry_date=datetime(2024, 1, 1),
            exit_date=datetime(2024, 1, 5),
            entry_price=480.0,
            exit_price=500.0,
            quantity=100,
            side="LONG",
            pnl=2000.0,
            return_pct=4.17
        )]

        metrics = analyzer.analyze_trades(trades)

        assert metrics.total_trades == 1
        assert metrics.winning_trades == 1
        assert metrics.losing_trades == 0
        assert metrics.win_rate == 1.0
        assert metrics.avg_win == 2000.0

    def test_single_losing_trade(self, analyzer):
        """Single losing trade analysis"""
        trades = [TradeRecord(
            symbol="SPY",
            entry_date=datetime(2024, 1, 1),
            exit_date=datetime(2024, 1, 5),
            entry_price=480.0,
            exit_price=460.0,
            quantity=100,
            side="LONG",
            pnl=-2000.0,
            return_pct=-4.17
        )]

        metrics = analyzer.analyze_trades(trades)

        assert metrics.total_trades == 1
        assert metrics.winning_trades == 0
        assert metrics.losing_trades == 1
        assert metrics.win_rate == 0.0
        assert metrics.avg_loss == 2000.0


class TestRiskMetrics:
    """Tests for risk metrics calculations"""

    @pytest.fixture
    def analyzer(self):
        return RiskAnalyzer(risk_free_rate=0.05)

    @pytest.fixture
    def mixed_trades(self):
        """Create mixed winning/losing trades"""
        base_date = datetime(2024, 1, 1)
        trades = []

        # 7 winners, 3 losers (70% win rate)
        results = [
            (2.5, 1250),   # Win
            (3.0, 1500),   # Win
            (-2.0, -1000), # Loss
            (1.5, 750),    # Win
            (4.0, 2000),   # Win
            (-1.5, -750),  # Loss
            (2.0, 1000),   # Win
            (1.0, 500),    # Win
            (-3.0, -1500), # Loss
            (2.5, 1250),   # Win
        ]

        for i, (ret, pnl) in enumerate(results):
            trades.append(TradeRecord(
                symbol="SPY",
                entry_date=base_date + timedelta(days=i*7),
                exit_date=base_date + timedelta(days=i*7+3),
                entry_price=480.0,
                exit_price=480.0 * (1 + ret/100),
                quantity=100,
                side="LONG",
                pnl=pnl,
                return_pct=ret
            ))

        return trades

    def test_win_rate(self, analyzer, mixed_trades):
        """Win rate calculation"""
        metrics = analyzer.analyze_trades(mixed_trades)
        assert metrics.win_rate == pytest.approx(0.7)

    def test_profit_factor(self, analyzer, mixed_trades):
        """Profit factor = gross profit / gross loss"""
        metrics = analyzer.analyze_trades(mixed_trades)
        # Gross profit: 1250+1500+750+2000+1000+500+1250 = 8250
        # Gross loss: 1000+750+1500 = 3250
        # Profit factor: 8250/3250 = 2.54
        assert metrics.profit_factor == pytest.approx(2.54, rel=0.01)

    def test_avg_win_loss(self, analyzer, mixed_trades):
        """Average win and loss calculations"""
        metrics = analyzer.analyze_trades(mixed_trades)
        # Avg win: 8250/7 = 1178.57
        assert metrics.avg_win == pytest.approx(1178.57, rel=0.01)
        # Avg loss: 3250/3 = 1083.33
        assert metrics.avg_loss == pytest.approx(1083.33, rel=0.01)

    def test_largest_win_loss(self, analyzer, mixed_trades):
        """Largest win and loss"""
        metrics = analyzer.analyze_trades(mixed_trades)
        assert metrics.largest_win == 2000.0
        assert metrics.largest_loss == 1500.0

    def test_total_return(self, analyzer, mixed_trades):
        """Total return calculation"""
        metrics = analyzer.analyze_trades(mixed_trades)
        # Sum of returns: 2.5+3-2+1.5+4-1.5+2+1-3+2.5 = 10%
        # Cumulative: (1.025)(1.03)(0.98)... etc
        assert metrics.total_return > 0  # Should be positive overall


class TestSharpeRatio:
    """Tests for Sharpe ratio calculation"""

    @pytest.fixture
    def analyzer(self):
        return RiskAnalyzer(risk_free_rate=0.05)

    def test_positive_sharpe(self, analyzer):
        """Consistent positive returns should have positive Sharpe"""
        trades = []
        base_date = datetime(2024, 1, 1)

        for i in range(20):
            trades.append(TradeRecord(
                symbol="SPY",
                entry_date=base_date + timedelta(days=i*5),
                exit_date=base_date + timedelta(days=i*5+3),
                entry_price=480.0,
                exit_price=485.0,
                quantity=100,
                side="LONG",
                pnl=500.0,
                return_pct=1.04
            ))

        metrics = analyzer.analyze_trades(trades)
        assert metrics.sharpe_ratio > 0

    def test_negative_sharpe(self, analyzer):
        """Consistent negative returns should have negative Sharpe"""
        trades = []
        base_date = datetime(2024, 1, 1)

        for i in range(20):
            trades.append(TradeRecord(
                symbol="SPY",
                entry_date=base_date + timedelta(days=i*5),
                exit_date=base_date + timedelta(days=i*5+3),
                entry_price=480.0,
                exit_price=475.0,
                quantity=100,
                side="LONG",
                pnl=-500.0,
                return_pct=-1.04
            ))

        metrics = analyzer.analyze_trades(trades)
        assert metrics.sharpe_ratio < 0


class TestMaxDrawdown:
    """Tests for maximum drawdown calculation"""

    @pytest.fixture
    def analyzer(self):
        return RiskAnalyzer()

    def test_no_drawdown(self, analyzer):
        """Only positive returns = no drawdown"""
        returns = np.array([0.01, 0.02, 0.01, 0.03, 0.02])
        max_dd, duration = analyzer._calculate_max_drawdown(returns)
        assert max_dd == 0

    def test_single_drawdown(self, analyzer):
        """Single drawdown period"""
        # Up, up, down, down, up
        returns = np.array([0.05, 0.05, -0.10, -0.05, 0.10])
        max_dd, duration = analyzer._calculate_max_drawdown(returns)
        assert max_dd < 0  # Drawdown is negative

    def test_empty_returns(self, analyzer):
        """Empty returns array"""
        max_dd, duration = analyzer._calculate_max_drawdown(np.array([]))
        assert max_dd == 0
        assert duration == 0


class TestValueAtRisk:
    """Tests for VaR calculations"""

    @pytest.fixture
    def analyzer(self):
        return RiskAnalyzer()

    def test_var_95(self, analyzer):
        """95% VaR calculation"""
        # Known distribution
        np.random.seed(42)
        returns = np.random.normal(0, 0.02, 1000)  # Mean 0, std 2%

        var_95 = analyzer._calculate_var(returns, 0.95)

        # 95% VaR should be around -1.645 * std = -3.29%
        assert var_95 < 0
        assert var_95 > -0.10  # Should be reasonable

    def test_var_99(self, analyzer):
        """99% VaR should be more extreme than 95%"""
        np.random.seed(42)
        returns = np.random.normal(0, 0.02, 1000)

        var_95 = analyzer._calculate_var(returns, 0.95)
        var_99 = analyzer._calculate_var(returns, 0.99)

        assert var_99 < var_95  # 99% VaR is more extreme (more negative)

    def test_cvar_more_extreme(self, analyzer):
        """CVaR should be more extreme than VaR"""
        np.random.seed(42)
        returns = np.random.normal(0, 0.02, 1000)

        var_95 = analyzer._calculate_var(returns, 0.95)
        cvar_95 = analyzer._calculate_cvar(returns, 0.95)

        assert cvar_95 <= var_95  # CVaR is average of tail losses


class TestAnalyzeReturns:
    """Tests for analyzing daily returns array"""

    @pytest.fixture
    def analyzer(self):
        return RiskAnalyzer()

    def test_positive_returns(self, analyzer):
        """Analyze positive return stream"""
        returns = np.array([0.01, 0.005, 0.015, 0.01, 0.02] * 50)  # 250 days

        metrics = analyzer.analyze_returns(returns)

        assert metrics.total_return > 0
        assert metrics.annualized_return > 0
        assert metrics.sharpe_ratio > 0

    def test_volatile_returns(self, analyzer):
        """Higher volatility should show in metrics"""
        np.random.seed(42)

        low_vol = np.random.normal(0.001, 0.005, 252)
        high_vol = np.random.normal(0.001, 0.02, 252)

        metrics_low = analyzer.analyze_returns(low_vol)
        metrics_high = analyzer.analyze_returns(high_vol)

        assert metrics_high.annualized_volatility > metrics_low.annualized_volatility


class TestRiskMetricsOutput:
    """Tests for RiskMetrics output formatting"""

    @pytest.fixture
    def sample_metrics(self):
        return RiskMetrics(
            total_return=0.25,
            annualized_return=0.30,
            daily_returns_std=0.01,
            annualized_volatility=0.16,
            sharpe_ratio=1.5,
            sortino_ratio=2.0,
            max_drawdown=-0.08,
            max_drawdown_duration_days=15,
            var_95=-0.02,
            var_99=-0.03,
            cvar_95=-0.025,
            total_trades=50,
            winning_trades=35,
            losing_trades=15,
            win_rate=0.70,
            profit_factor=2.5,
            avg_win=1000,
            avg_loss=500,
            largest_win=3000,
            largest_loss=1200,
            avg_holding_days=3.5,
            calmar_ratio=3.75,
            risk_reward_ratio=2.0
        )

    def test_to_dict(self, sample_metrics):
        """Metrics should serialize to dict"""
        d = sample_metrics.to_dict()

        assert "returns" in d
        assert "risk" in d
        assert "trades" in d

        assert d["returns"]["total_return_pct"] == 25.0
        assert d["risk"]["sharpe_ratio"] == 1.5
        assert d["trades"]["win_rate_pct"] == 70.0

    def test_summary(self, sample_metrics):
        """Summary should be readable string"""
        summary = sample_metrics.summary()

        assert "25.0%" in summary  # Total return
        assert "1.50" in summary   # Sharpe
        assert "70.0%" in summary  # Win rate


class TestPositionSizer:
    """Tests for position sizing"""

    @pytest.fixture
    def sizer(self):
        return PositionSizer(
            portfolio_value=100000,
            risk_per_trade=0.02,
            max_position_pct=0.20
        )

    def test_fixed_fractional_basic(self, sizer):
        """Basic fixed fractional sizing"""
        # $100k portfolio, 2% risk = $2000 max risk
        # Entry $100, Stop $95, Risk per share = $5
        # Risk-based shares = $2000 / $5 = 400
        # BUT max_position_pct = 20%, so max = $100k * 0.20 / $100 = 200 shares
        # Position is capped at 200 shares

        shares, value = sizer.fixed_fractional(
            entry_price=100.0,
            stop_loss_price=95.0
        )

        assert shares == 200  # Capped by max_position_pct
        assert value == 20000.0

    def test_fixed_fractional_max_position(self, sizer):
        """Should cap at max position size"""
        # $100k portfolio, 20% max = $20k max position
        # Entry $50, that's 400 shares max

        shares, value = sizer.fixed_fractional(
            entry_price=50.0,
            stop_loss_price=49.0  # $1 risk per share = 2000 shares wanted
        )

        # Should be capped at 400 (20% / $50)
        assert shares == 400
        assert value == 20000.0

    def test_fixed_fractional_zero_risk(self, sizer):
        """Zero risk distance returns zero shares"""
        shares, value = sizer.fixed_fractional(
            entry_price=100.0,
            stop_loss_price=100.0
        )

        assert shares == 0
        assert value == 0

    def test_kelly_criterion_positive(self, sizer):
        """Kelly with positive edge"""
        # 60% win rate, avg win $1000, avg loss $500
        # b = 2, p = 0.6, q = 0.4
        # Kelly = (2*0.6 - 0.4) / 2 = 0.4

        kelly = sizer.kelly_criterion(
            win_rate=0.60,
            avg_win=1000,
            avg_loss=500,
            kelly_fraction=1.0  # Full Kelly
        )

        assert kelly == pytest.approx(0.20, abs=0.01)  # Capped at 20%

    def test_kelly_criterion_fractional(self, sizer):
        """Fractional Kelly reduces position"""
        full_kelly = sizer.kelly_criterion(
            win_rate=0.60,
            avg_win=1000,
            avg_loss=500,
            kelly_fraction=1.0
        )

        quarter_kelly = sizer.kelly_criterion(
            win_rate=0.60,
            avg_win=1000,
            avg_loss=500,
            kelly_fraction=0.25
        )

        assert quarter_kelly < full_kelly

    def test_kelly_negative_edge(self, sizer):
        """Negative edge returns zero"""
        kelly = sizer.kelly_criterion(
            win_rate=0.30,  # Low win rate
            avg_win=500,
            avg_loss=1000   # Big losses
        )

        assert kelly == 0

    def test_volatility_based(self, sizer):
        """ATR-based position sizing"""
        # $100k, 2% risk = $2000
        # ATR = $5, multiplier = 2, risk per share = $10
        # Shares = 200

        shares, value = sizer.volatility_based(
            entry_price=100.0,
            atr=5.0,
            atr_multiplier=2.0
        )

        assert shares == 200
        assert value == 20000.0

    def test_update_portfolio_value(self, sizer):
        """Portfolio value update"""
        sizer.update_portfolio_value(150000)
        assert sizer.portfolio_value == 150000

        shares, _ = sizer.fixed_fractional(100.0, 95.0)
        # $150k * 2% = $3000 risk, $5 per share = 600 shares wanted
        # BUT max_position_pct = 20%, so max = $150k * 0.20 / $100 = 300 shares
        assert shares == 300  # Capped by max_position_pct


class TestRiskMonitor:
    """Tests for real-time risk monitoring"""

    @pytest.fixture
    def monitor(self):
        return RiskMonitor(
            portfolio_value=100000,
            daily_loss_limit=0.05,
            max_drawdown_alert=0.10,
            concentration_limit=0.25
        )

    def test_initial_state(self, monitor):
        """Initial state is clean"""
        status = monitor.get_status()

        assert status["current_value"] == 100000
        assert status["daily_pnl_pct"] == 0
        assert status["is_halted"] is False
        assert status["alerts_count"] == 0

    def test_daily_loss_limit(self, monitor):
        """Daily loss limit triggers halt"""
        # Lose 5%
        monitor.update(95000)

        assert monitor.is_halted is True
        assert len(monitor.alerts) > 0
        assert monitor.alerts[0]["type"] == "DAILY_LOSS_LIMIT"

    def test_drawdown_alert(self, monitor):
        """Drawdown triggers alert"""
        # Go up first to set high water mark
        monitor.update(110000)
        # Then drop 10%
        monitor.update(99000)

        has_dd_alert = any(a["type"] == "DRAWDOWN_ALERT" for a in monitor.alerts)
        assert has_dd_alert

    def test_concentration_alert(self, monitor):
        """Position concentration triggers alert"""
        positions = {
            "SPY": 30000,  # 30% concentration
            "QQQ": 20000
        }

        monitor.update(100000, positions)

        has_conc_alert = any(a["type"] == "CONCENTRATION_ALERT" for a in monitor.alerts)
        assert has_conc_alert

    def test_reset_daily(self, monitor):
        """Daily reset clears alerts and halt"""
        # Trigger halt
        monitor.update(95000)
        assert monitor.is_halted

        # Reset
        monitor.reset_daily()

        assert monitor.is_halted is False
        assert len(monitor.alerts) == 0
        assert monitor.daily_start_value == 95000

    def test_high_water_mark_updates(self, monitor):
        """High water mark tracks peaks"""
        monitor.update(105000)
        assert monitor.high_water_mark == 105000

        monitor.update(103000)  # Down
        assert monitor.high_water_mark == 105000  # Unchanged

        monitor.update(110000)  # New high
        assert monitor.high_water_mark == 110000

    def test_get_status(self, monitor):
        """Status contains all fields"""
        monitor.update(98000)

        status = monitor.get_status()

        assert "current_value" in status
        assert "daily_pnl_pct" in status
        assert "drawdown_pct" in status
        assert "is_halted" in status
        assert "alerts_count" in status


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
