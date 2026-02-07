"""
Comprehensive tests for Risk Analytics module.

Tests cover:
- RiskLevel enum
- TradeRecord dataclass
- RiskMetrics dataclass
- RiskAnalyzer class
- PositionSizer class
- RiskMonitor class
"""

from datetime import datetime, timedelta

import numpy as np
import pytest

from src.risk import (
    AlertSeverity,
    MonitoredPosition,
    PositionSizer,
    RiskAnalyzer,
    RiskConfig,
    RiskLevel,
    RiskMetrics,
    RiskMonitor,
    TradeRecord,
)

# ============================================================================
# Fixtures
# ============================================================================


@pytest.fixture
def sample_trades():
    """Create sample trade records for testing"""
    base_date = datetime(2024, 1, 1)
    trades = [
        TradeRecord(
            symbol="AAPL",
            entry_date=base_date,
            exit_date=base_date + timedelta(days=5),
            entry_price=150.0,
            exit_price=165.0,
            quantity=100,
            side="LONG",
            pnl=1500.0,
            return_pct=10.0,
        ),
        TradeRecord(
            symbol="GOOGL",
            entry_date=base_date + timedelta(days=10),
            exit_date=base_date + timedelta(days=15),
            entry_price=100.0,
            exit_price=92.0,
            quantity=50,
            side="LONG",
            pnl=-400.0,
            return_pct=-8.0,
        ),
        TradeRecord(
            symbol="MSFT",
            entry_date=base_date + timedelta(days=20),
            exit_date=base_date + timedelta(days=28),
            entry_price=300.0,
            exit_price=330.0,
            quantity=30,
            side="LONG",
            pnl=900.0,
            return_pct=10.0,
        ),
        TradeRecord(
            symbol="TSLA",
            entry_date=base_date + timedelta(days=30),
            exit_date=base_date + timedelta(days=32),
            entry_price=200.0,
            exit_price=190.0,
            quantity=40,
            side="LONG",
            pnl=-400.0,
            return_pct=-5.0,
        ),
        TradeRecord(
            symbol="NVDA",
            entry_date=base_date + timedelta(days=35),
            exit_date=base_date + timedelta(days=45),
            entry_price=450.0,
            exit_price=495.0,
            quantity=20,
            side="LONG",
            pnl=900.0,
            return_pct=10.0,
        ),
    ]
    return trades


@pytest.fixture
def winning_trades():
    """All winning trades"""
    base_date = datetime(2024, 1, 1)
    return [
        TradeRecord(
            symbol="AAPL",
            entry_date=base_date,
            exit_date=base_date + timedelta(days=5),
            entry_price=100.0,
            exit_price=110.0,
            quantity=100,
            side="LONG",
            pnl=1000.0,
            return_pct=10.0,
        ),
        TradeRecord(
            symbol="MSFT",
            entry_date=base_date + timedelta(days=10),
            exit_date=base_date + timedelta(days=15),
            entry_price=200.0,
            exit_price=230.0,
            quantity=50,
            side="LONG",
            pnl=1500.0,
            return_pct=15.0,
        ),
    ]


@pytest.fixture
def losing_trades():
    """All losing trades"""
    base_date = datetime(2024, 1, 1)
    return [
        TradeRecord(
            symbol="AAPL",
            entry_date=base_date,
            exit_date=base_date + timedelta(days=5),
            entry_price=100.0,
            exit_price=90.0,
            quantity=100,
            side="LONG",
            pnl=-1000.0,
            return_pct=-10.0,
        ),
        TradeRecord(
            symbol="MSFT",
            entry_date=base_date + timedelta(days=10),
            exit_date=base_date + timedelta(days=15),
            entry_price=200.0,
            exit_price=180.0,
            quantity=50,
            side="LONG",
            pnl=-1000.0,
            return_pct=-10.0,
        ),
    ]


@pytest.fixture
def sample_daily_returns():
    """Sample daily returns array"""
    np.random.seed(42)
    # Slight positive drift with volatility
    returns = np.random.normal(0.0005, 0.02, 252)  # 1 year of data
    return returns


@pytest.fixture
def risk_analyzer():
    """Create RiskAnalyzer instance"""
    return RiskAnalyzer(risk_free_rate=0.05)


@pytest.fixture
def position_sizer():
    """Create PositionSizer instance"""
    return PositionSizer(
        portfolio_value=100000, risk_per_trade=0.02, max_position_pct=0.20
    )


@pytest.fixture
def risk_monitor():
    """Create RiskMonitor instance"""
    config = RiskConfig(
        max_daily_loss_pct=5.0,  # 5% daily loss limit
        max_position_pct=25.0,  # 25% concentration limit
    )
    return RiskMonitor(portfolio_value=100000, config=config)


# ============================================================================
# RiskLevel Tests
# ============================================================================


class TestRiskLevel:
    """Tests for RiskLevel enum"""

    def test_conservative_value(self):
        assert RiskLevel.CONSERVATIVE.value == "conservative"

    def test_moderate_value(self):
        assert RiskLevel.MODERATE.value == "moderate"

    def test_aggressive_value(self):
        assert RiskLevel.AGGRESSIVE.value == "aggressive"

    def test_all_values(self):
        values = [level.value for level in RiskLevel]
        assert "conservative" in values
        assert "moderate" in values
        assert "aggressive" in values

    def test_enum_count(self):
        assert len(RiskLevel) == 3


# ============================================================================
# TradeRecord Tests
# ============================================================================


class TestTradeRecord:
    """Tests for TradeRecord dataclass"""

    def test_create_trade_record(self):
        trade = TradeRecord(
            symbol="AAPL",
            entry_date=datetime(2024, 1, 1),
            exit_date=datetime(2024, 1, 5),
            entry_price=150.0,
            exit_price=165.0,
            quantity=100,
            side="LONG",
            pnl=1500.0,
            return_pct=10.0,
        )
        assert trade.symbol == "AAPL"
        assert trade.quantity == 100

    def test_holding_days_positive(self):
        trade = TradeRecord(
            symbol="AAPL",
            entry_date=datetime(2024, 1, 1),
            exit_date=datetime(2024, 1, 10),
            entry_price=100.0,
            exit_price=110.0,
            quantity=100,
            side="LONG",
            pnl=1000.0,
            return_pct=10.0,
        )
        assert trade.holding_days == 9

    def test_holding_days_zero(self):
        """Same day trade"""
        trade = TradeRecord(
            symbol="AAPL",
            entry_date=datetime(2024, 1, 1),
            exit_date=datetime(2024, 1, 1),
            entry_price=100.0,
            exit_price=101.0,
            quantity=100,
            side="LONG",
            pnl=100.0,
            return_pct=1.0,
        )
        assert trade.holding_days == 0

    def test_is_winner_true(self):
        trade = TradeRecord(
            symbol="AAPL",
            entry_date=datetime(2024, 1, 1),
            exit_date=datetime(2024, 1, 5),
            entry_price=100.0,
            exit_price=110.0,
            quantity=100,
            side="LONG",
            pnl=1000.0,
            return_pct=10.0,
        )
        assert trade.is_winner is True

    def test_is_winner_false(self):
        trade = TradeRecord(
            symbol="AAPL",
            entry_date=datetime(2024, 1, 1),
            exit_date=datetime(2024, 1, 5),
            entry_price=100.0,
            exit_price=90.0,
            quantity=100,
            side="LONG",
            pnl=-1000.0,
            return_pct=-10.0,
        )
        assert trade.is_winner is False

    def test_is_winner_breakeven(self):
        """Zero PnL is not a winner"""
        trade = TradeRecord(
            symbol="AAPL",
            entry_date=datetime(2024, 1, 1),
            exit_date=datetime(2024, 1, 5),
            entry_price=100.0,
            exit_price=100.0,
            quantity=100,
            side="LONG",
            pnl=0.0,
            return_pct=0.0,
        )
        assert trade.is_winner is False

    def test_short_trade(self):
        trade = TradeRecord(
            symbol="AAPL",
            entry_date=datetime(2024, 1, 1),
            exit_date=datetime(2024, 1, 5),
            entry_price=100.0,
            exit_price=90.0,
            quantity=100,
            side="SHORT",
            pnl=1000.0,
            return_pct=10.0,
        )
        assert trade.side == "SHORT"
        assert trade.is_winner is True


# ============================================================================
# RiskMetrics Tests
# ============================================================================


class TestRiskMetrics:
    """Tests for RiskMetrics dataclass"""

    @pytest.fixture
    def sample_metrics(self):
        return RiskMetrics(
            total_return=0.25,
            annualized_return=0.30,
            daily_returns_std=0.015,
            annualized_volatility=0.24,
            sharpe_ratio=1.25,
            sortino_ratio=1.80,
            max_drawdown=-0.12,
            max_drawdown_duration_days=30,
            var_95=-0.025,
            var_99=-0.04,
            cvar_95=-0.035,
            total_trades=50,
            winning_trades=30,
            losing_trades=20,
            win_rate=0.60,
            profit_factor=1.80,
            avg_win=500.0,
            avg_loss=300.0,
            largest_win=2000.0,
            largest_loss=800.0,
            avg_holding_days=5.5,
            calmar_ratio=2.50,
            risk_reward_ratio=1.67,
        )

    def test_to_dict_returns_dict(self, sample_metrics):
        result = sample_metrics.to_dict()
        assert isinstance(result, dict)

    def test_to_dict_has_returns_section(self, sample_metrics):
        result = sample_metrics.to_dict()
        assert "returns" in result
        assert "total_return_pct" in result["returns"]
        assert "annualized_return_pct" in result["returns"]
        assert "volatility_pct" in result["returns"]

    def test_to_dict_has_risk_section(self, sample_metrics):
        result = sample_metrics.to_dict()
        assert "risk" in result
        assert "sharpe_ratio" in result["risk"]
        assert "sortino_ratio" in result["risk"]
        assert "max_drawdown_pct" in result["risk"]
        assert "var_95_pct" in result["risk"]
        assert "calmar_ratio" in result["risk"]

    def test_to_dict_has_trades_section(self, sample_metrics):
        result = sample_metrics.to_dict()
        assert "trades" in result
        assert "total" in result["trades"]
        assert "winners" in result["trades"]
        assert "win_rate_pct" in result["trades"]
        assert "profit_factor" in result["trades"]

    def test_to_dict_values_rounded(self, sample_metrics):
        result = sample_metrics.to_dict()
        # Total return should be rounded to 2 decimals (25.00%)
        assert result["returns"]["total_return_pct"] == 25.0

    def test_summary_returns_string(self, sample_metrics):
        result = sample_metrics.summary()
        assert isinstance(result, str)

    def test_summary_contains_key_metrics(self, sample_metrics):
        result = sample_metrics.summary()
        assert "Total Return" in result
        assert "Sharpe" in result
        assert "Max Drawdown" in result
        assert "Win Rate" in result
        assert "Profit Factor" in result

    def test_summary_contains_var(self, sample_metrics):
        result = sample_metrics.summary()
        assert "VaR" in result
        assert "CVaR" in result


# ============================================================================
# RiskAnalyzer Tests
# ============================================================================


class TestRiskAnalyzer:
    """Tests for RiskAnalyzer class"""

    def test_init_default_risk_free_rate(self):
        analyzer = RiskAnalyzer()
        assert analyzer.risk_free_rate == 0.05

    def test_init_custom_risk_free_rate(self):
        analyzer = RiskAnalyzer(risk_free_rate=0.03)
        assert analyzer.risk_free_rate == 0.03

    def test_daily_rf_calculation(self, risk_analyzer):
        # Daily RF should be annualized rate adjusted for daily
        expected_daily = (1 + 0.05) ** (1 / 252) - 1
        assert abs(risk_analyzer.daily_rf - expected_daily) < 1e-10

    def test_analyze_trades_empty(self, risk_analyzer):
        result = risk_analyzer.analyze_trades([])
        assert result.total_trades == 0
        assert result.total_return == 0
        assert result.sharpe_ratio == 0

    def test_analyze_trades_basic(self, risk_analyzer, sample_trades):
        result = risk_analyzer.analyze_trades(sample_trades)
        assert result.total_trades == 5
        assert result.winning_trades == 3
        assert result.losing_trades == 2

    def test_analyze_trades_win_rate(self, risk_analyzer, sample_trades):
        result = risk_analyzer.analyze_trades(sample_trades)
        assert result.win_rate == 0.6  # 3/5

    def test_analyze_trades_all_winners(self, risk_analyzer, winning_trades):
        result = risk_analyzer.analyze_trades(winning_trades)
        assert result.winning_trades == 2
        assert result.losing_trades == 0
        assert result.win_rate == 1.0

    def test_analyze_trades_all_losers(self, risk_analyzer, losing_trades):
        result = risk_analyzer.analyze_trades(losing_trades)
        assert result.winning_trades == 0
        assert result.losing_trades == 2
        assert result.win_rate == 0.0

    def test_analyze_trades_profit_factor(self, risk_analyzer, sample_trades):
        result = risk_analyzer.analyze_trades(sample_trades)
        # Gross profit: 1500 + 900 + 900 = 3300
        # Gross loss: 400 + 400 = 800
        expected_pf = 3300 / 800
        assert abs(result.profit_factor - expected_pf) < 0.01

    def test_analyze_trades_profit_factor_no_losses(
        self, risk_analyzer, winning_trades
    ):
        result = risk_analyzer.analyze_trades(winning_trades)
        assert result.profit_factor == 999.99  # Capped at inf replacement

    def test_analyze_trades_avg_win_loss(self, risk_analyzer, sample_trades):
        result = risk_analyzer.analyze_trades(sample_trades)
        # Avg win: (1500 + 900 + 900) / 3 = 1100
        assert abs(result.avg_win - 1100.0) < 0.01
        # Avg loss: (400 + 400) / 2 = 400
        assert abs(result.avg_loss - 400.0) < 0.01

    def test_analyze_trades_largest_win_loss(self, risk_analyzer, sample_trades):
        result = risk_analyzer.analyze_trades(sample_trades)
        assert result.largest_win == 1500.0
        assert result.largest_loss == 400.0

    def test_analyze_trades_avg_holding(self, risk_analyzer, sample_trades):
        result = risk_analyzer.analyze_trades(sample_trades)
        # Holding days: 5, 5, 8, 2, 10 -> avg = 6.0
        assert abs(result.avg_holding_days - 6.0) < 0.01

    def test_analyze_trades_total_return(self, risk_analyzer, sample_trades):
        result = risk_analyzer.analyze_trades(sample_trades)
        # Compound: (1+0.1)*(1-0.08)*(1+0.1)*(1-0.05)*(1+0.1) - 1
        expected = (1.1 * 0.92 * 1.1 * 0.95 * 1.1) - 1
        assert abs(result.total_return - expected) < 0.01

    def test_analyze_trades_volatility(self, risk_analyzer, sample_trades):
        result = risk_analyzer.analyze_trades(sample_trades)
        assert result.daily_returns_std > 0
        assert result.annualized_volatility > 0

    def test_analyze_trades_sharpe_ratio(self, risk_analyzer, sample_trades):
        result = risk_analyzer.analyze_trades(sample_trades)
        # Should be positive given positive returns
        assert isinstance(result.sharpe_ratio, float)

    def test_analyze_trades_sortino_ratio(self, risk_analyzer, sample_trades):
        result = risk_analyzer.analyze_trades(sample_trades)
        assert isinstance(result.sortino_ratio, float)

    def test_analyze_trades_max_drawdown(self, risk_analyzer, sample_trades):
        result = risk_analyzer.analyze_trades(sample_trades)
        assert result.max_drawdown <= 0
        assert result.max_drawdown_duration_days >= 0

    def test_analyze_trades_var(self, risk_analyzer, sample_trades):
        result = risk_analyzer.analyze_trades(sample_trades)
        assert result.var_95 <= 0
        assert result.var_99 <= result.var_95  # 99% VaR should be more negative

    def test_analyze_trades_cvar(self, risk_analyzer, sample_trades):
        result = risk_analyzer.analyze_trades(sample_trades)
        assert result.cvar_95 <= result.var_95  # CVaR should be at least as negative

    def test_analyze_trades_calmar_ratio(self, risk_analyzer, sample_trades):
        result = risk_analyzer.analyze_trades(sample_trades)
        assert isinstance(result.calmar_ratio, float)

    def test_analyze_trades_risk_reward(self, risk_analyzer, sample_trades):
        result = risk_analyzer.analyze_trades(sample_trades)
        expected_rr = 1100.0 / 400.0  # avg_win / avg_loss
        assert abs(result.risk_reward_ratio - expected_rr) < 0.01

    def test_analyze_trades_single_trade(self, risk_analyzer):
        trade = TradeRecord(
            symbol="AAPL",
            entry_date=datetime(2024, 1, 1),
            exit_date=datetime(2024, 1, 5),
            entry_price=100.0,
            exit_price=110.0,
            quantity=100,
            side="LONG",
            pnl=1000.0,
            return_pct=10.0,
        )
        result = risk_analyzer.analyze_trades([trade])
        assert result.total_trades == 1
        assert result.winning_trades == 1

    def test_analyze_returns_empty(self, risk_analyzer):
        result = risk_analyzer.analyze_returns(np.array([]))
        assert result.total_return == 0
        assert result.sharpe_ratio == 0

    def test_analyze_returns_basic(self, risk_analyzer, sample_daily_returns):
        result = risk_analyzer.analyze_returns(sample_daily_returns)
        assert isinstance(result.total_return, float)
        assert isinstance(result.annualized_return, float)
        assert isinstance(result.sharpe_ratio, float)

    def test_analyze_returns_volatility(self, risk_analyzer, sample_daily_returns):
        result = risk_analyzer.analyze_returns(sample_daily_returns)
        assert result.daily_returns_std > 0
        assert result.annualized_volatility > 0

    def test_analyze_returns_var(self, risk_analyzer, sample_daily_returns):
        result = risk_analyzer.analyze_returns(sample_daily_returns)
        assert result.var_95 < 0  # Should be negative (loss)
        assert result.var_99 <= result.var_95

    def test_analyze_returns_no_trade_stats(self, risk_analyzer, sample_daily_returns):
        result = risk_analyzer.analyze_returns(sample_daily_returns)
        assert result.total_trades == 0
        assert result.winning_trades == 0
        assert result.avg_win == 0

    def test_analyze_returns_percentage_handling(self, risk_analyzer):
        # If returns are > 1, should be treated as percentages
        returns_as_pct = np.array([1.0, -0.5, 2.0, -1.0, 1.5])
        result = risk_analyzer.analyze_returns(returns_as_pct)
        # Should auto-detect and divide by 100
        assert abs(result.daily_returns_std - np.std(returns_as_pct / 100)) < 0.001

    def test_analyze_returns_decimal(self, risk_analyzer):
        # Small decimal returns (not percentages)
        returns = np.array([0.01, -0.005, 0.02, -0.01, 0.015])
        result = risk_analyzer.analyze_returns(returns)
        assert abs(result.daily_returns_std - np.std(returns)) < 0.001

    def test_calculate_max_drawdown_empty(self, risk_analyzer):
        dd, duration = risk_analyzer._calculate_max_drawdown(np.array([]))
        assert dd == 0
        assert duration == 0

    def test_calculate_max_drawdown_all_positive(self, risk_analyzer):
        # All positive returns = no drawdown
        returns = np.array([0.01, 0.02, 0.01, 0.03])
        dd, duration = risk_analyzer._calculate_max_drawdown(returns)
        assert dd >= 0 or abs(dd) < 1e-10

    def test_calculate_max_drawdown_with_loss(self, risk_analyzer):
        returns = np.array([0.10, -0.20, 0.05, 0.05])
        dd, duration = risk_analyzer._calculate_max_drawdown(returns)
        assert dd < 0

    def test_calculate_var_empty(self, risk_analyzer):
        result = risk_analyzer._calculate_var(np.array([]), 0.95)
        assert result == 0

    def test_calculate_var_95(self, risk_analyzer, sample_daily_returns):
        var = risk_analyzer._calculate_var(sample_daily_returns, 0.95)
        # Should be around 5th percentile (negative)
        expected = np.percentile(sample_daily_returns, 5)
        assert abs(var - expected) < 1e-10

    def test_calculate_cvar_empty(self, risk_analyzer):
        result = risk_analyzer._calculate_cvar(np.array([]), 0.95)
        assert result == 0

    def test_calculate_cvar_95(self, risk_analyzer, sample_daily_returns):
        cvar = risk_analyzer._calculate_cvar(sample_daily_returns, 0.95)
        var = risk_analyzer._calculate_var(sample_daily_returns, 0.95)
        # CVaR should be less than or equal to VaR (more extreme)
        assert cvar <= var

    def test_empty_metrics(self, risk_analyzer):
        metrics = risk_analyzer._empty_metrics()
        assert metrics.total_return == 0
        assert metrics.total_trades == 0
        assert metrics.sharpe_ratio == 0
        assert isinstance(metrics, RiskMetrics)


# ============================================================================
# PositionSizer Tests
# ============================================================================


class TestPositionSizer:
    """Tests for PositionSizer class"""

    def test_init(self, position_sizer):
        assert position_sizer.portfolio_value == 100000
        assert position_sizer.risk_per_trade == 0.02
        assert position_sizer.max_position_pct == 0.20

    def test_fixed_fractional_basic(self, position_sizer):
        shares, value = position_sizer.fixed_fractional(
            entry_price=100.0, stop_loss_price=95.0
        )
        # Risk $2000 (2% of $100k), $5 risk per share = 400 shares
        # But max position is 20% = $20,000 = 200 shares at $100
        # So capped at 200 shares
        assert shares == 200
        assert value == 20000.0

    def test_fixed_fractional_max_position_limit(self, position_sizer):
        shares, value = position_sizer.fixed_fractional(
            entry_price=100.0,
            stop_loss_price=99.0,  # Only $1 risk per share
        )
        # Without limit: $2000 / $1 = 2000 shares = $200k (200%)
        # With 20% limit: 200 shares max
        assert shares == 200
        assert value == 20000.0

    def test_fixed_fractional_zero_risk(self, position_sizer):
        shares, value = position_sizer.fixed_fractional(
            entry_price=100.0,
            stop_loss_price=100.0,  # No risk
        )
        assert shares == 0
        assert value == 0

    def test_fixed_fractional_short_position(self, position_sizer):
        # Stop loss above entry for short
        shares, value = position_sizer.fixed_fractional(
            entry_price=100.0, stop_loss_price=105.0
        )
        # $5 risk per share, $2000 risk = 400 shares
        # But capped at 20% = 200 shares
        assert shares == 200

    def test_kelly_criterion_basic(self, position_sizer):
        position_pct = position_sizer.kelly_criterion(
            win_rate=0.55,
            avg_win=1000,
            avg_loss=500,
            kelly_fraction=1.0,  # Full Kelly for testing
        )
        # b = 1000/500 = 2
        # f = (2*0.55 - 0.45) / 2 = (1.1 - 0.45) / 2 = 0.325
        expected = 0.325
        assert abs(position_pct - min(expected, 0.20)) < 0.01

    def test_kelly_criterion_fractional(self, position_sizer):
        # Kelly formula with win_rate=0.60, avg_win=1000, avg_loss=500:
        # b = 1000/500 = 2, p = 0.60, q = 0.40
        # kelly = (b*p - q) / b = (1.2 - 0.4) / 2 = 0.40
        full_kelly = position_sizer.kelly_criterion(
            win_rate=0.60, avg_win=1000, avg_loss=500, kelly_fraction=1.0
        )
        quarter_kelly = position_sizer.kelly_criterion(
            win_rate=0.60, avg_win=1000, avg_loss=500, kelly_fraction=0.25
        )
        # Full kelly = min(0.40, 0.20) = 0.20 (capped)
        # Quarter kelly = min(0.40 * 0.25, 0.20) = min(0.10, 0.20) = 0.10
        assert full_kelly == 0.20
        assert abs(quarter_kelly - 0.10) < 0.01

    def test_kelly_criterion_negative(self, position_sizer):
        # Poor win rate should give 0
        position_pct = position_sizer.kelly_criterion(
            win_rate=0.30, avg_win=500, avg_loss=500
        )
        assert position_pct == 0

    def test_kelly_criterion_zero_win_rate(self, position_sizer):
        position_pct = position_sizer.kelly_criterion(
            win_rate=0, avg_win=1000, avg_loss=500
        )
        assert position_pct == 0

    def test_kelly_criterion_zero_avg_loss(self, position_sizer):
        position_pct = position_sizer.kelly_criterion(
            win_rate=0.60, avg_win=1000, avg_loss=0
        )
        assert position_pct == 0

    def test_kelly_criterion_max_position_cap(self, position_sizer):
        # Very favorable edge should be capped
        position_pct = position_sizer.kelly_criterion(
            win_rate=0.80, avg_win=2000, avg_loss=500, kelly_fraction=1.0
        )
        assert position_pct <= 0.20

    def test_volatility_based_basic(self, position_sizer):
        shares, value = position_sizer.volatility_based(
            entry_price=100.0, atr=5.0, atr_multiplier=2.0
        )
        # Risk per share = 5 * 2 = $10
        # Risk amount = $2000
        # Shares = 200
        assert shares == 200
        assert value == 20000.0

    def test_volatility_based_max_position_limit(self, position_sizer):
        shares, value = position_sizer.volatility_based(
            entry_price=100.0,
            atr=1.0,  # Very low volatility
            atr_multiplier=1.0,
        )
        # $1 risk = 2000 shares without limit
        # With 20% limit = 200 shares max
        assert shares == 200

    def test_volatility_based_zero_atr(self, position_sizer):
        shares, value = position_sizer.volatility_based(
            entry_price=100.0, atr=0, atr_multiplier=2.0
        )
        assert shares == 0
        assert value == 0

    def test_volatility_based_high_atr(self, position_sizer):
        shares, value = position_sizer.volatility_based(
            entry_price=100.0,
            atr=20.0,  # High volatility
            atr_multiplier=2.0,
        )
        # Risk per share = $40
        # Risk amount = $2000
        # Shares = 50
        assert shares == 50
        assert value == 5000.0

    def test_update_portfolio_value(self, position_sizer):
        position_sizer.update_portfolio_value(150000)
        assert position_sizer.portfolio_value == 150000

        # Position sizes should now be larger
        shares, value = position_sizer.fixed_fractional(
            entry_price=100.0, stop_loss_price=95.0
        )
        # Risk $3000 (2% of $150k), $5 risk = 600 shares
        # But max position is 20% of $150k = $30,000 = 300 shares at $100
        assert shares == 300


# ============================================================================
# RiskMonitor Tests
# ============================================================================


class TestRiskMonitor:
    """Tests for RiskMonitor class with new position-based API"""

    def test_init_empty(self):
        """Test initializing RiskMonitor with no positions"""
        monitor = RiskMonitor(portfolio_value=100000)
        assert monitor.portfolio_value == 100000
        assert monitor.positions == {}
        assert monitor.daily_pnl == 0.0

    def test_init_with_positions(self):
        """Test initializing RiskMonitor with positions"""
        positions = {
            "AAPL": MonitoredPosition(
                symbol="AAPL",
                direction="LONG",
                entry_price=150.0,
                current_price=155.0,
                quantity=100,
                stop_loss=145.0,
                target=165.0,
            )
        }
        monitor = RiskMonitor(positions=positions, portfolio_value=100000)
        assert len(monitor.positions) == 1
        assert "AAPL" in monitor.positions

    def test_init_with_config(self):
        """Test initializing RiskMonitor with custom config"""
        config = RiskConfig(
            max_daily_loss_pct=3.0,
            max_position_pct=15.0,
        )
        monitor = RiskMonitor(config=config, portfolio_value=100000)
        assert monitor.config.max_daily_loss_pct == 3.0
        assert monitor.config.max_position_pct == 15.0

    def test_check_all_risks_no_alerts(self):
        """Test that no alerts are generated for healthy positions"""
        positions = {
            "AAPL": MonitoredPosition(
                symbol="AAPL",
                direction="LONG",
                entry_price=150.0,
                current_price=155.0,  # 3.3% profit
                quantity=50,
                stop_loss=140.0,  # 10.3% away from stop
                target=170.0,
            )
        }
        monitor = RiskMonitor(positions=positions, portfolio_value=100000)
        alerts = monitor.check_all_risks()

        # No critical alerts expected
        critical_alerts = [a for a in alerts if a.severity == AlertSeverity.CRITICAL]
        assert len(critical_alerts) == 0

    def test_stop_loss_warning(self):
        """Test stop loss proximity warning"""
        positions = {
            "AAPL": MonitoredPosition(
                symbol="AAPL",
                direction="LONG",
                entry_price=150.0,
                current_price=146.0,  # Getting close to stop
                quantity=50,
                stop_loss=145.0,  # Only 0.7% away
            )
        }
        config = RiskConfig(stop_warning_pct=2.0, stop_critical_pct=1.0)
        monitor = RiskMonitor(
            positions=positions, config=config, portfolio_value=100000
        )
        alerts = monitor.check_all_risks()

        stop_alerts = [a for a in alerts if a.category == "STOP_LOSS"]
        assert len(stop_alerts) > 0
        assert stop_alerts[0].severity == AlertSeverity.CRITICAL  # Within 1%

    def test_stop_loss_critical(self):
        """Test stop loss critical alert when very close"""
        positions = {
            "AAPL": MonitoredPosition(
                symbol="AAPL",
                direction="LONG",
                entry_price=150.0,
                current_price=145.5,  # Very close to stop
                quantity=50,
                stop_loss=145.0,  # 0.34% away
            )
        }
        config = RiskConfig(stop_critical_pct=1.0)
        monitor = RiskMonitor(
            positions=positions, config=config, portfolio_value=100000
        )
        alerts = monitor.check_all_risks()

        stop_alerts = [a for a in alerts if a.category == "STOP_LOSS"]
        assert len(stop_alerts) > 0
        assert stop_alerts[0].severity == AlertSeverity.CRITICAL

    def test_target_proximity_alert(self):
        """Test target proximity info alert"""
        positions = {
            "AAPL": MonitoredPosition(
                symbol="AAPL",
                direction="LONG",
                entry_price=150.0,
                current_price=164.0,  # Close to target
                quantity=50,
                stop_loss=140.0,
                target=165.0,  # 0.6% away
            )
        }
        config = RiskConfig(target_warning_pct=2.0)
        monitor = RiskMonitor(
            positions=positions, config=config, portfolio_value=100000
        )
        alerts = monitor.check_all_risks()

        target_alerts = [a for a in alerts if a.category == "TARGET"]
        assert len(target_alerts) > 0
        assert target_alerts[0].severity == AlertSeverity.INFO

    def test_position_count_warning(self):
        """Test max positions warning"""
        positions = {
            f"STOCK{i}": MonitoredPosition(
                symbol=f"STOCK{i}",
                direction="LONG",
                entry_price=100.0,
                current_price=100.0,
                quantity=10,
            )
            for i in range(3)  # 3 positions
        }
        config = RiskConfig(max_positions=3)
        monitor = RiskMonitor(
            positions=positions, config=config, portfolio_value=100000
        )
        alerts = monitor.check_all_risks()

        count_alerts = [a for a in alerts if a.category == "POSITION_COUNT"]
        assert len(count_alerts) == 1
        assert count_alerts[0].severity == AlertSeverity.WARNING

    def test_concentration_warning(self):
        """Test position concentration warning"""
        positions = {
            "AAPL": MonitoredPosition(
                symbol="AAPL",
                direction="LONG",
                entry_price=100.0,
                current_price=100.0,
                quantity=250,  # $25,000 = 25% of portfolio
            )
        }
        config = RiskConfig(max_position_pct=20.0)
        monitor = RiskMonitor(
            positions=positions, config=config, portfolio_value=100000
        )
        alerts = monitor.check_all_risks()

        conc_alerts = [a for a in alerts if a.category == "CONCENTRATION"]
        assert len(conc_alerts) == 1
        assert "AAPL" in conc_alerts[0].message

    def test_daily_loss_circuit_breaker(self):
        """Test daily loss circuit breaker"""
        monitor = RiskMonitor(
            portfolio_value=100000,
            daily_pnl=-5500,  # -5.5% daily loss
        )
        alerts = monitor.check_all_risks()

        cb_alerts = [a for a in alerts if a.category == "CIRCUIT_BREAKER"]
        assert len(cb_alerts) == 1
        assert cb_alerts[0].severity == AlertSeverity.EMERGENCY
        assert "CIRCUIT BREAKER" in cb_alerts[0].message

    def test_daily_loss_warning(self):
        """Test daily loss warning (approaching limit)"""
        monitor = RiskMonitor(
            portfolio_value=100000,
            daily_pnl=-3500,  # -3.5% daily loss, within warning range
        )
        alerts = monitor.check_all_risks()

        loss_alerts = [a for a in alerts if a.category == "DAILY_LOSS"]
        assert len(loss_alerts) == 1
        assert loss_alerts[0].severity == AlertSeverity.CRITICAL

    def test_get_risk_summary_ok_status(self):
        """Test get_risk_summary returns OK status for healthy portfolio"""
        positions = {
            "AAPL": MonitoredPosition(
                symbol="AAPL",
                direction="LONG",
                entry_price=150.0,
                current_price=155.0,
                quantity=50,
                stop_loss=140.0,
            )
        }
        monitor = RiskMonitor(positions=positions, portfolio_value=100000)
        summary = monitor.get_risk_summary()

        assert summary["status"] == "OK"
        assert summary["action"] == "CONTINUE"
        assert "portfolio" in summary
        assert summary["portfolio"]["positions"] == 1

    def test_get_risk_summary_alert_status(self):
        """Test get_risk_summary returns ALERT status when critical"""
        monitor = RiskMonitor(
            portfolio_value=100000,
            daily_pnl=-5500,  # Circuit breaker triggered
        )
        summary = monitor.get_risk_summary()

        assert summary["status"] == "ALERT"
        assert summary["action"] == "STOP_TRADING"
        assert "critical_alerts" in summary

    def test_get_risk_summary_portfolio_metrics(self):
        """Test portfolio metrics in risk summary"""
        positions = {
            "AAPL": MonitoredPosition(
                symbol="AAPL",
                direction="LONG",
                entry_price=150.0,
                current_price=155.0,
                quantity=100,  # $15,500 position, $500 unrealized
            )
        }
        monitor = RiskMonitor(
            positions=positions,
            portfolio_value=100000,
            daily_pnl=200,  # $200 realized
        )
        summary = monitor.get_risk_summary()

        assert summary["portfolio"]["unrealized_pnl"] == 500.0
        assert (
            summary["portfolio"]["daily_pnl"] == 700.0
        )  # 200 realized + 500 unrealized
        assert summary["portfolio"]["positions"] == 1

    def test_short_position_pnl(self):
        """Test P&L calculation for short positions"""
        position = MonitoredPosition(
            symbol="TSLA",
            direction="SHORT",
            entry_price=250.0,
            current_price=240.0,  # Price dropped, short is winning
            quantity=20,
            stop_loss=260.0,
            target=230.0,
        )

        # Position should be profitable
        assert position.pnl == 200.0  # (250-240) * 20
        assert position.pnl_pct == 4.0  # 4% profit

    def test_alerts_sorted_by_severity(self):
        """Test that alerts are sorted by severity (most critical first)"""
        positions = {
            "AAPL": MonitoredPosition(
                symbol="AAPL",
                direction="LONG",
                entry_price=150.0,
                current_price=145.5,  # Critical - close to stop
                quantity=50,
                stop_loss=145.0,
                target=165.0,
            ),
            "MSFT": MonitoredPosition(
                symbol="MSFT",
                direction="LONG",
                entry_price=380.0,
                current_price=379.0,  # Info - close to target
                quantity=20,
                stop_loss=370.0,
                target=380.0,
            ),
        }
        monitor = RiskMonitor(positions=positions, portfolio_value=100000)
        alerts = monitor.check_all_risks()

        # Alerts should be sorted: EMERGENCY > CRITICAL > WARNING > INFO
        if len(alerts) > 1:
            severity_order = {
                AlertSeverity.EMERGENCY: 0,
                AlertSeverity.CRITICAL: 1,
                AlertSeverity.WARNING: 2,
                AlertSeverity.INFO: 3,
            }
            for i in range(len(alerts) - 1):
                assert (
                    severity_order[alerts[i].severity]
                    <= severity_order[alerts[i + 1].severity]
                )

    def test_multiple_concentration_alerts(self):
        """Test multiple concentration alerts for different symbols"""
        positions = {
            "AAPL": MonitoredPosition(
                symbol="AAPL",
                direction="LONG",
                entry_price=100.0,
                current_price=100.0,
                quantity=250,  # 25% of portfolio
            ),
            "MSFT": MonitoredPosition(
                symbol="MSFT",
                direction="LONG",
                entry_price=100.0,
                current_price=100.0,
                quantity=220,  # 22% of portfolio
            ),
        }
        config = RiskConfig(max_position_pct=20.0)
        monitor = RiskMonitor(
            positions=positions, config=config, portfolio_value=100000
        )
        alerts = monitor.check_all_risks()

        conc_alerts = [a for a in alerts if a.category == "CONCENTRATION"]
        assert len(conc_alerts) == 2

    def test_unrealized_loss_warning(self):
        """Test unrealized P&L warning when portfolio is losing"""
        positions = {
            "AAPL": MonitoredPosition(
                symbol="AAPL",
                direction="LONG",
                entry_price=150.0,
                current_price=140.0,  # -6.67% loss
                quantity=50,  # -$500 unrealized = -0.5% of portfolio
            ),
            "MSFT": MonitoredPosition(
                symbol="MSFT",
                direction="LONG",
                entry_price=400.0,
                current_price=360.0,  # -10% loss
                quantity=75,  # -$3000 unrealized = -3% of portfolio
            ),
        }
        monitor = RiskMonitor(positions=positions, portfolio_value=100000)
        alerts = monitor.check_all_risks()

        unr_alerts = [a for a in alerts if a.category == "UNREALIZED_PNL"]
        assert len(unr_alerts) == 1  # Total unrealized is -$3500 = -3.5%

    def test_alert_to_dict(self):
        """Test RiskAlert to_dict method"""
        positions = {
            "AAPL": MonitoredPosition(
                symbol="AAPL",
                direction="LONG",
                entry_price=150.0,
                current_price=145.5,
                quantity=50,
                stop_loss=145.0,
            )
        }
        monitor = RiskMonitor(positions=positions, portfolio_value=100000)
        alerts = monitor.check_all_risks()

        if alerts:
            alert_dict = alerts[0].to_dict()
            assert "severity" in alert_dict
            assert "category" in alert_dict
            assert "message" in alert_dict
            assert "details" in alert_dict


# ============================================================================
# Integration Tests
# ============================================================================


class TestRiskIntegration:
    """Integration tests combining multiple risk components"""

    def test_analyzer_to_sizer_workflow(self, sample_trades):
        """Test workflow from trade analysis to position sizing"""
        # Analyze trades
        analyzer = RiskAnalyzer()
        metrics = analyzer.analyze_trades(sample_trades)

        # Use results for position sizing
        sizer = PositionSizer(portfolio_value=100000)

        kelly_size = sizer.kelly_criterion(
            win_rate=metrics.win_rate,
            avg_win=metrics.avg_win,
            avg_loss=metrics.avg_loss,
        )

        assert kelly_size >= 0
        assert kelly_size <= sizer.max_position_pct

    def test_monitor_with_position_updates(self):
        """Test monitor with changing position values"""
        # Start with winning position
        positions = {
            "AAPL": MonitoredPosition(
                symbol="AAPL",
                direction="LONG",
                entry_price=150.0,
                current_price=160.0,  # Winning
                quantity=100,
                stop_loss=140.0,
            )
        }
        monitor = RiskMonitor(positions=positions, portfolio_value=100000)
        summary = monitor.get_risk_summary()

        # Should be OK
        assert summary["status"] == "OK"
        assert summary["portfolio"]["unrealized_pnl"] == 1000.0

        # Update position to losing
        positions["AAPL"] = MonitoredPosition(
            symbol="AAPL",
            direction="LONG",
            entry_price=150.0,
            current_price=145.0,  # Now losing
            quantity=100,
            stop_loss=140.0,
        )
        monitor = RiskMonitor(positions=positions, portfolio_value=100000)
        summary = monitor.get_risk_summary()

        # Should still be OK but unrealized negative
        assert summary["portfolio"]["unrealized_pnl"] == -500.0

    def test_full_risk_pipeline(self, sample_trades, sample_daily_returns):
        """Test full risk analysis pipeline"""
        # Analyze historical performance
        analyzer = RiskAnalyzer()
        trade_metrics = analyzer.analyze_trades(sample_trades)
        return_metrics = analyzer.analyze_returns(sample_daily_returns)

        # Set up position sizing based on historical performance
        sizer = PositionSizer(portfolio_value=100000)
        kelly = sizer.kelly_criterion(
            win_rate=trade_metrics.win_rate,
            avg_win=trade_metrics.avg_win,
            avg_loss=trade_metrics.avg_loss,
        )

        # Set up monitoring with positions
        positions = {
            "AAPL": MonitoredPosition(
                symbol="AAPL",
                direction="LONG",
                entry_price=150.0,
                current_price=155.0,
                quantity=50,
                stop_loss=140.0,
            )
        }
        monitor = RiskMonitor(positions=positions, portfolio_value=100000)
        summary = monitor.get_risk_summary()

        # Verify all components work together
        assert trade_metrics.total_trades == 5
        assert return_metrics.sharpe_ratio != 0
        assert kelly >= 0
        assert summary["status"] == "OK"

    def test_risk_metrics_consistency(self, sample_trades):
        """Test that risk metrics are internally consistent"""
        analyzer = RiskAnalyzer()
        metrics = analyzer.analyze_trades(sample_trades)

        # Win rate + loss rate = 1
        assert metrics.winning_trades + metrics.losing_trades == metrics.total_trades

        # Win rate calculation
        assert (
            abs(metrics.win_rate - metrics.winning_trades / metrics.total_trades)
            < 0.001
        )

        # Risk metrics should be consistent
        if metrics.max_drawdown != 0:
            expected_calmar = metrics.annualized_return / abs(metrics.max_drawdown)
            assert abs(metrics.calmar_ratio - expected_calmar) < 0.01

    def test_sizer_to_monitor_workflow(self):
        """Test position sizer feeding into monitor"""
        # Size a position
        sizer = PositionSizer(portfolio_value=100000)
        shares, value = sizer.fixed_fractional(
            entry_price=100.0,
            stop_loss_price=95.0,  # $5 risk per share
        )

        # Create position with sized quantity
        positions = {
            "SPY": MonitoredPosition(
                symbol="SPY",
                direction="LONG",
                entry_price=100.0,
                current_price=102.0,
                quantity=shares,
                stop_loss=95.0,
                target=110.0,
            )
        }

        # Monitor the position
        monitor = RiskMonitor(positions=positions, portfolio_value=100000)
        summary = monitor.get_risk_summary()

        # Position should be within limits
        assert summary["status"] == "OK"
        # Unrealized P&L should be shares * $2 profit
        assert summary["portfolio"]["unrealized_pnl"] == shares * 2.0

    def test_circuit_breaker_recovery_scenario(self):
        """Test monitoring after circuit breaker is triggered"""
        # First day: Circuit breaker triggered
        monitor1 = RiskMonitor(
            portfolio_value=100000,
            daily_pnl=-5500,  # -5.5% loss
        )
        summary1 = monitor1.get_risk_summary()
        assert summary1["action"] == "STOP_TRADING"

        # Next day: Reset with smaller portfolio
        monitor2 = RiskMonitor(
            portfolio_value=94500,  # After the loss
            daily_pnl=0,  # Fresh day
        )
        summary2 = monitor2.get_risk_summary()
        assert summary2["action"] == "CONTINUE"


# ============================================================================
# Edge Case Tests
# ============================================================================


class TestRiskEdgeCases:
    """Edge case tests"""

    def test_very_small_portfolio(self):
        sizer = PositionSizer(portfolio_value=100)
        shares, value = sizer.fixed_fractional(entry_price=50.0, stop_loss_price=45.0)
        # $2 risk, $5 per share = 0 shares
        assert shares == 0

    def test_very_large_portfolio(self):
        sizer = PositionSizer(portfolio_value=1_000_000_000)
        shares, value = sizer.fixed_fractional(entry_price=100.0, stop_loss_price=95.0)
        # Should still respect max position limit
        max_shares = int(1_000_000_000 * 0.20 / 100)
        assert shares <= max_shares

    def test_extreme_volatility_returns(self):
        analyzer = RiskAnalyzer()
        # Extreme returns
        returns = np.array([0.50, -0.40, 0.30, -0.25, 0.20])
        metrics = analyzer.analyze_returns(returns)

        assert np.isfinite(metrics.sharpe_ratio)
        assert np.isfinite(
            metrics.volatility
            if hasattr(metrics, "volatility")
            else metrics.annualized_volatility
        )

    def test_all_zero_returns(self):
        analyzer = RiskAnalyzer()
        returns = np.zeros(100)
        metrics = analyzer.analyze_returns(returns)

        assert metrics.total_return == 0
        assert metrics.sharpe_ratio == 0
        assert metrics.daily_returns_std == 0

    def test_single_large_loss(self):
        analyzer = RiskAnalyzer()
        base_date = datetime(2024, 1, 1)
        trades = [
            TradeRecord(
                symbol="AAPL",
                entry_date=base_date,
                exit_date=base_date + timedelta(days=1),
                entry_price=100.0,
                exit_price=50.0,
                quantity=100,
                side="LONG",
                pnl=-5000.0,
                return_pct=-50.0,
            )
        ]
        metrics = analyzer.analyze_trades(trades)

        assert metrics.losing_trades == 1
        assert metrics.largest_loss == 5000.0
        # Single trade doesn't have a prior peak for drawdown calculation
        # so max_drawdown = 0, but total_return shows the loss
        assert metrics.total_return < 0
        assert abs(metrics.total_return - (-0.5)) < 0.01

    def test_monitor_exact_limit_values(self):
        """Test boundary conditions for concentration alerts"""
        # Position exactly at 25% limit - should NOT trigger (limit is > not >=)
        positions_at_limit = {
            "AAPL": MonitoredPosition(
                symbol="AAPL",
                direction="LONG",
                entry_price=100.0,
                current_price=100.0,
                quantity=250,  # $25,000 = exactly 25%
            )
        }
        config = RiskConfig(max_position_pct=25.0)
        monitor = RiskMonitor(
            positions=positions_at_limit, config=config, portfolio_value=100000
        )
        alerts = monitor.check_all_risks()

        conc_alerts = [a for a in alerts if a.category == "CONCENTRATION"]
        assert len(conc_alerts) == 0  # Exactly at limit, not over

        # Position slightly over 25% limit - should trigger
        positions_over_limit = {
            "AAPL": MonitoredPosition(
                symbol="AAPL",
                direction="LONG",
                entry_price=100.0,
                current_price=100.0,
                quantity=260,  # $26,000 = 26%
            )
        }
        monitor2 = RiskMonitor(
            positions=positions_over_limit, config=config, portfolio_value=100000
        )
        alerts2 = monitor2.check_all_risks()

        conc_alerts2 = [a for a in alerts2 if a.category == "CONCENTRATION"]
        assert len(conc_alerts2) == 1

    def test_very_high_win_rate_kelly(self):
        sizer = PositionSizer(portfolio_value=100000)
        kelly = sizer.kelly_criterion(
            win_rate=0.99, avg_win=1000, avg_loss=100, kelly_fraction=1.0
        )
        # Should be capped at max position
        assert kelly <= 0.20
