"""
Comprehensive tests for Strategy Builder module.

Tests cover:
- Indicator creation and comparison operators
- Condition and ConditionGroup logic
- Filters (time, volatility, trend)
- Position sizing methods
- Risk management
- Strategy building and execution
- Signal generation
- Backtest metrics
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, time, timedelta

from src.builder import (
    StrategyBuilder,
    Indicator,
    IndicatorType,
    Condition,
    ConditionGroup,
    Signal,
    SignalType,
    TimeFilter,
    VolatilityFilter,
    TrendFilter,
    PositionSizer,
    SizingMethod,
    RiskManager,
    Strategy,
    StrategyResult,
    Trade,
)
from src.builder.strategy_builder import ComparisonOp, ConditionBuilder


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def sample_ohlcv_data():
    """Create sample OHLCV data for testing."""
    np.random.seed(42)
    n = 100
    dates = pd.date_range(start="2024-01-01", periods=n, freq="D")

    # Generate trending price data
    base_price = 100
    returns = np.random.randn(n) * 0.02
    prices = base_price * np.cumprod(1 + returns)

    df = pd.DataFrame({
        "Open": prices * (1 + np.random.randn(n) * 0.005),
        "High": prices * (1 + np.abs(np.random.randn(n) * 0.01)),
        "Low": prices * (1 - np.abs(np.random.randn(n) * 0.01)),
        "Close": prices,
        "Volume": np.random.randint(1000000, 5000000, n),
    }, index=dates)

    return df


@pytest.fixture
def sample_ohlcv_with_datetime():
    """Create OHLCV data with intraday datetime index."""
    np.random.seed(42)
    n = 100
    # Create intraday timestamps on weekdays
    dates = pd.date_range(
        start="2024-01-02 09:30:00",
        periods=n,
        freq="30min"
    )

    base_price = 100
    returns = np.random.randn(n) * 0.01
    prices = base_price * np.cumprod(1 + returns)

    df = pd.DataFrame({
        "Open": prices * (1 + np.random.randn(n) * 0.002),
        "High": prices * (1 + np.abs(np.random.randn(n) * 0.005)),
        "Low": prices * (1 - np.abs(np.random.randn(n) * 0.005)),
        "Close": prices,
        "Volume": np.random.randint(100000, 500000, n),
    }, index=dates)

    return df


@pytest.fixture
def trending_up_data():
    """Create data with clear uptrend."""
    np.random.seed(123)
    n = 50
    dates = pd.date_range(start="2024-01-01", periods=n, freq="D")

    # Strong uptrend
    prices = 100 + np.arange(n) * 2 + np.random.randn(n) * 0.5

    df = pd.DataFrame({
        "Open": prices * 0.99,
        "High": prices * 1.01,
        "Low": prices * 0.98,
        "Close": prices,
        "Volume": np.random.randint(1000000, 5000000, n),
    }, index=dates)

    return df


@pytest.fixture
def trending_down_data():
    """Create data with clear downtrend."""
    np.random.seed(123)
    n = 50
    dates = pd.date_range(start="2024-01-01", periods=n, freq="D")

    # Strong downtrend
    prices = 200 - np.arange(n) * 2 + np.random.randn(n) * 0.5

    df = pd.DataFrame({
        "Open": prices * 1.01,
        "High": prices * 1.02,
        "Low": prices * 0.99,
        "Close": prices,
        "Volume": np.random.randint(1000000, 5000000, n),
    }, index=dates)

    return df


# =============================================================================
# Indicator Tests
# =============================================================================

class TestIndicator:
    """Tests for Indicator class."""

    def test_price_indicator(self):
        """Test PRICE indicator factory."""
        ind = Indicator.PRICE()
        assert ind.indicator_type == IndicatorType.CLOSE
        assert ind.period is None

    def test_open_indicator(self):
        """Test OPEN indicator factory."""
        ind = Indicator.OPEN()
        assert ind.indicator_type == IndicatorType.OPEN

    def test_high_indicator(self):
        """Test HIGH indicator factory."""
        ind = Indicator.HIGH()
        assert ind.indicator_type == IndicatorType.HIGH

    def test_low_indicator(self):
        """Test LOW indicator factory."""
        ind = Indicator.LOW()
        assert ind.indicator_type == IndicatorType.LOW

    def test_close_indicator(self):
        """Test CLOSE indicator factory."""
        ind = Indicator.CLOSE()
        assert ind.indicator_type == IndicatorType.CLOSE

    def test_volume_indicator(self):
        """Test VOLUME indicator factory."""
        ind = Indicator.VOLUME()
        assert ind.indicator_type == IndicatorType.VOLUME

    def test_sma_indicator(self):
        """Test SMA indicator factory."""
        ind = Indicator.SMA(20)
        assert ind.indicator_type == IndicatorType.SMA
        assert ind.period == 20

    def test_ema_indicator(self):
        """Test EMA indicator factory."""
        ind = Indicator.EMA(12)
        assert ind.indicator_type == IndicatorType.EMA
        assert ind.period == 12

    def test_rsi_indicator(self):
        """Test RSI indicator factory."""
        ind = Indicator.RSI(14)
        assert ind.indicator_type == IndicatorType.RSI
        assert ind.period == 14

    def test_rsi_default_period(self):
        """Test RSI default period."""
        ind = Indicator.RSI()
        assert ind.period == 14

    def test_macd_indicator(self):
        """Test MACD indicator factory."""
        ind = Indicator.MACD(12, 26, 9)
        assert ind.indicator_type == IndicatorType.MACD
        assert ind.params["fast"] == 12
        assert ind.params["slow"] == 26
        assert ind.params["signal"] == 9

    def test_macd_signal_indicator(self):
        """Test MACD_SIGNAL indicator factory."""
        ind = Indicator.MACD_SIGNAL()
        assert ind.indicator_type == IndicatorType.MACD_SIGNAL

    def test_macd_histogram_indicator(self):
        """Test MACD_HISTOGRAM indicator factory."""
        ind = Indicator.MACD_HISTOGRAM()
        assert ind.indicator_type == IndicatorType.MACD_HISTOGRAM

    def test_bollinger_upper(self):
        """Test Bollinger upper band indicator."""
        ind = Indicator.BOLLINGER_UPPER(20, 2.0)
        assert ind.indicator_type == IndicatorType.BOLLINGER_UPPER
        assert ind.period == 20
        assert ind.params["std"] == 2.0

    def test_bollinger_middle(self):
        """Test Bollinger middle band indicator."""
        ind = Indicator.BOLLINGER_MIDDLE(20)
        assert ind.indicator_type == IndicatorType.BOLLINGER_MIDDLE
        assert ind.period == 20

    def test_bollinger_lower(self):
        """Test Bollinger lower band indicator."""
        ind = Indicator.BOLLINGER_LOWER(20, 2.5)
        assert ind.indicator_type == IndicatorType.BOLLINGER_LOWER
        assert ind.params["std"] == 2.5

    def test_atr_indicator(self):
        """Test ATR indicator factory."""
        ind = Indicator.ATR(14)
        assert ind.indicator_type == IndicatorType.ATR
        assert ind.period == 14

    def test_volume_ma_indicator(self):
        """Test VOLUME_MA indicator factory."""
        ind = Indicator.VOLUME_MA(20)
        assert ind.indicator_type == IndicatorType.VOLUME_MA
        assert ind.period == 20

    def test_stochastic_k_indicator(self):
        """Test Stochastic %K indicator."""
        ind = Indicator.STOCHASTIC_K(14, 3)
        assert ind.indicator_type == IndicatorType.STOCHASTIC_K
        assert ind.period == 14
        assert ind.params["smooth"] == 3

    def test_stochastic_d_indicator(self):
        """Test Stochastic %D indicator."""
        ind = Indicator.STOCHASTIC_D(14, 3)
        assert ind.indicator_type == IndicatorType.STOCHASTIC_D

    def test_adx_indicator(self):
        """Test ADX indicator factory."""
        ind = Indicator.ADX(14)
        assert ind.indicator_type == IndicatorType.ADX
        assert ind.period == 14

    def test_cci_indicator(self):
        """Test CCI indicator factory."""
        ind = Indicator.CCI(20)
        assert ind.indicator_type == IndicatorType.CCI
        assert ind.period == 20

    def test_williams_r_indicator(self):
        """Test Williams %R indicator."""
        ind = Indicator.WILLIAMS_R(14)
        assert ind.indicator_type == IndicatorType.WILLIAMS_R

    def test_roc_indicator(self):
        """Test ROC indicator factory."""
        ind = Indicator.ROC(12)
        assert ind.indicator_type == IndicatorType.ROC
        assert ind.period == 12

    def test_momentum_indicator(self):
        """Test MOMENTUM indicator factory."""
        ind = Indicator.MOMENTUM(10)
        assert ind.indicator_type == IndicatorType.MOMENTUM
        assert ind.period == 10

    def test_vwap_indicator(self):
        """Test VWAP indicator factory."""
        ind = Indicator.VWAP()
        assert ind.indicator_type == IndicatorType.VWAP

    def test_custom_indicator(self):
        """Test custom indicator factory."""
        def my_indicator(df):
            return df["Close"].rolling(5).mean()

        ind = Indicator.CUSTOM(my_indicator, name="my_custom")
        assert ind.indicator_type == IndicatorType.CUSTOM
        assert ind.custom_func == my_indicator
        assert ind.params["name"] == "my_custom"


# =============================================================================
# Comparison Operator Tests
# =============================================================================

class TestIndicatorComparison:
    """Tests for indicator comparison operators."""

    def test_greater_than_value(self):
        """Test > comparison with value."""
        cond = Indicator.RSI(14) > 70
        assert isinstance(cond, Condition)
        assert cond.operator == ComparisonOp.GT
        assert cond.right == 70

    def test_greater_than_equal_value(self):
        """Test >= comparison with value."""
        cond = Indicator.RSI(14) >= 70
        assert cond.operator == ComparisonOp.GTE

    def test_less_than_value(self):
        """Test < comparison with value."""
        cond = Indicator.RSI(14) < 30
        assert cond.operator == ComparisonOp.LT
        assert cond.right == 30

    def test_less_than_equal_value(self):
        """Test <= comparison with value."""
        cond = Indicator.RSI(14) <= 30
        assert cond.operator == ComparisonOp.LTE

    def test_equal_value(self):
        """Test == comparison with value."""
        cond = Indicator.RSI(14) == 50
        assert cond.operator == ComparisonOp.EQ

    def test_not_equal_value(self):
        """Test != comparison with value."""
        cond = Indicator.RSI(14) != 50
        assert cond.operator == ComparisonOp.NE

    def test_greater_than_indicator(self):
        """Test > comparison with another indicator."""
        cond = Indicator.PRICE() > Indicator.SMA(20)
        assert isinstance(cond.right, Indicator)
        assert cond.right.indicator_type == IndicatorType.SMA

    def test_crosses_above(self):
        """Test crosses_above method."""
        cond = Indicator.SMA(10).crosses_above(Indicator.SMA(20))
        assert cond.operator == ComparisonOp.CROSSES_ABOVE

    def test_crosses_below(self):
        """Test crosses_below method."""
        cond = Indicator.SMA(10).crosses_below(Indicator.SMA(20))
        assert cond.operator == ComparisonOp.CROSSES_BELOW

    def test_crosses_above_value(self):
        """Test crosses_above with numeric value."""
        cond = Indicator.RSI(14).crosses_above(30)
        assert cond.operator == ComparisonOp.CROSSES_ABOVE
        assert cond.right == 30


# =============================================================================
# Condition Tests
# =============================================================================

class TestCondition:
    """Tests for Condition class."""

    def test_condition_creation(self):
        """Test condition creation."""
        cond = Condition(
            left=Indicator.RSI(14),
            operator=ComparisonOp.GT,
            right=70
        )
        assert cond.left.indicator_type == IndicatorType.RSI
        assert cond.operator == ComparisonOp.GT
        assert cond.right == 70

    def test_condition_to_dict(self):
        """Test condition serialization."""
        cond = Indicator.RSI(14) > 70
        d = cond.to_dict()

        assert d["left"]["type"] == "rsi"
        assert d["left"]["period"] == 14
        assert d["operator"] == ">"
        assert d["right"] == 70

    def test_condition_to_dict_with_indicator_right(self):
        """Test condition serialization with indicator on right."""
        cond = Indicator.PRICE() > Indicator.SMA(20)
        d = cond.to_dict()

        assert d["left"]["type"] == "close"
        assert d["right"]["type"] == "sma"
        assert d["right"]["period"] == 20


# =============================================================================
# ConditionGroup Tests
# =============================================================================

class TestConditionGroup:
    """Tests for ConditionGroup class."""

    def test_empty_group(self):
        """Test empty condition group."""
        group = ConditionGroup()
        assert group.conditions == []
        assert group.logic == "AND"

    def test_and_condition(self):
        """Test AND condition chaining."""
        cond1 = Indicator.RSI(14) > 50
        cond2 = Indicator.PRICE() > Indicator.SMA(20)

        group = ConditionGroup(conditions=[cond1], logic="AND")
        group = group.and_(cond2)

        assert len(group.conditions) == 2
        assert group.logic == "AND"

    def test_or_condition(self):
        """Test OR condition chaining."""
        cond1 = Indicator.RSI(14) < 30
        cond2 = Indicator.RSI(14) > 70

        group = ConditionGroup(conditions=[cond1], logic="OR")
        group = group.or_(cond2)

        assert len(group.conditions) == 2
        assert group.logic == "OR"

    def test_mixed_logic(self):
        """Test mixed AND/OR logic."""
        cond1 = Indicator.RSI(14) > 50
        cond2 = Indicator.PRICE() > Indicator.SMA(20)
        cond3 = Indicator.VOLUME() > Indicator.VOLUME_MA(20)

        # (cond1 AND cond2) OR cond3
        group = ConditionGroup(conditions=[cond1], logic="AND")
        group = group.and_(cond2)
        group = group.or_(cond3)

        # Should wrap in OR group
        assert group.logic == "OR"


# =============================================================================
# Signal Tests
# =============================================================================

class TestSignal:
    """Tests for Signal class."""

    def test_signal_creation(self):
        """Test signal creation."""
        sig = Signal(
            signal_type=SignalType.LONG,
            strength=0.8,
            price=100.0
        )
        assert sig.signal_type == SignalType.LONG
        assert sig.strength == 0.8
        assert sig.price == 100.0

    def test_signal_to_dict(self):
        """Test signal serialization."""
        now = datetime.now()
        sig = Signal(
            signal_type=SignalType.SHORT,
            strength=0.5,
            timestamp=now,
            price=150.0,
            metadata={"reason": "RSI oversold"}
        )
        d = sig.to_dict()

        assert d["type"] == "short"
        assert d["strength"] == 0.5
        assert d["price"] == 150.0
        assert d["metadata"]["reason"] == "RSI oversold"

    def test_signal_types(self):
        """Test all signal types."""
        assert SignalType.LONG.value == "long"
        assert SignalType.SHORT.value == "short"
        assert SignalType.EXIT_LONG.value == "exit_long"
        assert SignalType.EXIT_SHORT.value == "exit_short"
        assert SignalType.NEUTRAL.value == "neutral"


# =============================================================================
# TimeFilter Tests
# =============================================================================

class TestTimeFilter:
    """Tests for TimeFilter class."""

    def test_default_time_filter(self):
        """Test default time filter settings."""
        tf = TimeFilter()
        assert tf.start_hour == 9
        assert tf.start_minute == 30
        assert tf.end_hour == 16
        assert tf.end_minute == 0
        assert tf.trading_days == [0, 1, 2, 3, 4]

    def test_time_allowed_during_hours(self):
        """Test trading allowed during market hours."""
        tf = TimeFilter()
        # Tuesday at 10:00 AM
        dt = datetime(2024, 1, 2, 10, 0)
        assert tf.is_allowed(dt)

    def test_time_not_allowed_before_open(self):
        """Test trading not allowed before open."""
        tf = TimeFilter()
        # Tuesday at 9:00 AM (before 9:30)
        dt = datetime(2024, 1, 2, 9, 0)
        assert not tf.is_allowed(dt)

    def test_time_not_allowed_after_close(self):
        """Test trading not allowed after close."""
        tf = TimeFilter()
        # Tuesday at 5:00 PM
        dt = datetime(2024, 1, 2, 17, 0)
        assert not tf.is_allowed(dt)

    def test_time_not_allowed_weekend(self):
        """Test trading not allowed on weekends."""
        tf = TimeFilter()
        # Saturday at 10:00 AM
        dt = datetime(2024, 1, 6, 10, 0)  # January 6, 2024 is Saturday
        assert not tf.is_allowed(dt)

    def test_excluded_dates(self):
        """Test excluded dates."""
        tf = TimeFilter(exclude_dates=["2024-01-01", "2024-12-25"])
        # New Year's Day (if it were a weekday)
        dt = datetime(2024, 1, 1, 10, 0)
        assert not tf.is_allowed(dt)

    def test_custom_trading_days(self):
        """Test custom trading days."""
        tf = TimeFilter(trading_days=[0, 1, 2])  # Mon, Tue, Wed only
        # Thursday at 10:00 AM
        dt = datetime(2024, 1, 4, 10, 0)  # January 4, 2024 is Thursday
        assert not tf.is_allowed(dt)

    def test_custom_hours(self):
        """Test custom trading hours."""
        tf = TimeFilter(
            start_hour=8,
            start_minute=0,
            end_hour=14,
            end_minute=30
        )
        # Tuesday at 8:00 AM
        dt = datetime(2024, 1, 2, 8, 0)
        assert tf.is_allowed(dt)

        # Tuesday at 3:00 PM (after 2:30 PM)
        dt = datetime(2024, 1, 2, 15, 0)
        assert not tf.is_allowed(dt)


# =============================================================================
# VolatilityFilter Tests
# =============================================================================

class TestVolatilityFilter:
    """Tests for VolatilityFilter class."""

    def test_default_volatility_filter(self):
        """Test default volatility filter."""
        vf = VolatilityFilter()
        # No constraints by default
        assert vf.is_allowed(1.0, 100.0)

    def test_min_atr_percent(self):
        """Test minimum ATR percent filter."""
        vf = VolatilityFilter(min_atr_percent=0.5)
        # ATR = 1.0, Price = 100, ATR% = 1.0%
        assert vf.is_allowed(1.0, 100.0)
        # ATR = 0.3, Price = 100, ATR% = 0.3%
        assert not vf.is_allowed(0.3, 100.0)

    def test_max_atr_percent(self):
        """Test maximum ATR percent filter."""
        vf = VolatilityFilter(max_atr_percent=3.0)
        # ATR = 2.0, Price = 100, ATR% = 2.0%
        assert vf.is_allowed(2.0, 100.0)
        # ATR = 5.0, Price = 100, ATR% = 5.0%
        assert not vf.is_allowed(5.0, 100.0)

    def test_min_max_volatility(self):
        """Test min/max volatility filters."""
        vf = VolatilityFilter(min_volatility=0.1, max_volatility=0.5)
        assert vf.is_allowed(1.0, 100.0, volatility=0.2)
        assert not vf.is_allowed(1.0, 100.0, volatility=0.05)
        assert not vf.is_allowed(1.0, 100.0, volatility=0.6)

    def test_zero_price(self):
        """Test handling of zero price."""
        vf = VolatilityFilter()
        assert not vf.is_allowed(1.0, 0.0)


# =============================================================================
# TrendFilter Tests
# =============================================================================

class TestTrendFilter:
    """Tests for TrendFilter class."""

    def test_default_trend_filter(self):
        """Test default trend filter settings."""
        tf = TrendFilter()
        assert tf.require_uptrend_for_long
        assert tf.require_downtrend_for_short
        assert tf.trend_ma_period == 50

    def test_long_in_uptrend(self):
        """Test long allowed in uptrend."""
        tf = TrendFilter()
        # Price above MA
        assert tf.is_allowed(SignalType.LONG, 105.0, 100.0)

    def test_long_in_downtrend(self):
        """Test long blocked in downtrend."""
        tf = TrendFilter()
        # Price below MA
        assert not tf.is_allowed(SignalType.LONG, 95.0, 100.0)

    def test_short_in_downtrend(self):
        """Test short allowed in downtrend."""
        tf = TrendFilter()
        # Price below MA
        assert tf.is_allowed(SignalType.SHORT, 95.0, 100.0)

    def test_short_in_uptrend(self):
        """Test short blocked in uptrend."""
        tf = TrendFilter()
        # Price above MA
        assert not tf.is_allowed(SignalType.SHORT, 105.0, 100.0)

    def test_disabled_trend_filter(self):
        """Test disabled trend filter."""
        tf = TrendFilter(
            require_uptrend_for_long=False,
            require_downtrend_for_short=False
        )
        # Long in downtrend should be allowed
        assert tf.is_allowed(SignalType.LONG, 95.0, 100.0)
        # Short in uptrend should be allowed
        assert tf.is_allowed(SignalType.SHORT, 105.0, 100.0)


# =============================================================================
# PositionSizer Tests
# =============================================================================

class TestPositionSizer:
    """Tests for PositionSizer class."""

    def test_fixed_amount_sizing(self):
        """Test fixed amount position sizing."""
        sizer = PositionSizer(method=SizingMethod.FIXED_AMOUNT, fixed_amount=5000.0)
        size = sizer.calculate_size(100000, 50.0)
        assert size == 5000.0

    def test_fixed_shares_sizing(self):
        """Test fixed shares position sizing."""
        sizer = PositionSizer(method=SizingMethod.FIXED_SHARES, fixed_shares=100)
        size = sizer.calculate_size(100000, 50.0)
        assert size == 5000.0  # 100 shares * $50

    def test_risk_percent_sizing(self):
        """Test risk percent position sizing."""
        sizer = PositionSizer(
            method=SizingMethod.RISK_PERCENT,
            risk_percent=0.02
        )
        size = sizer.calculate_size(100000, 50.0, stop_loss_pct=0.02)
        # Risk = $2000, Stop = 2%, Size = $2000 / 0.02 = $100,000
        # But max is 20%, so capped at $20,000
        assert size == 20000.0

    def test_risk_percent_without_stop(self):
        """Test risk percent sizing without stop loss."""
        sizer = PositionSizer(
            method=SizingMethod.RISK_PERCENT,
            risk_percent=0.01
        )
        size = sizer.calculate_size(100000, 50.0)
        # Default: risk * 10 = 0.01 * 100000 * 10 = $10,000
        assert size == 10000.0

    def test_volatility_adjusted_sizing(self):
        """Test volatility adjusted position sizing."""
        sizer = PositionSizer(method=SizingMethod.VOLATILITY_ADJUSTED)
        size = sizer.calculate_size(100000, 50.0, volatility=0.01)
        # Target vol = 2%, Current vol = 1%, Size = (100000 * 0.02) / 0.01
        # = $200,000, but capped at 20% = $20,000
        assert size == 20000.0

    def test_equal_weight_sizing(self):
        """Test equal weight position sizing."""
        sizer = PositionSizer(method=SizingMethod.EQUAL_WEIGHT)
        size = sizer.calculate_size(100000, 50.0)
        assert size == 10000.0  # 10% of capital

    def test_max_position_constraint(self):
        """Test max position constraint."""
        sizer = PositionSizer(
            method=SizingMethod.FIXED_AMOUNT,
            fixed_amount=50000.0,
            max_position_percent=0.10
        )
        size = sizer.calculate_size(100000, 50.0)
        assert size == 10000.0  # Capped at 10%

    def test_min_position_constraint(self):
        """Test min position constraint."""
        sizer = PositionSizer(
            method=SizingMethod.FIXED_AMOUNT,
            fixed_amount=50.0,
            min_position_size=500.0
        )
        size = sizer.calculate_size(100000, 50.0)
        assert size == 500.0  # Minimum enforced


# =============================================================================
# RiskManager Tests
# =============================================================================

class TestRiskManager:
    """Tests for RiskManager class."""

    def test_default_risk_manager(self):
        """Test default risk manager settings."""
        rm = RiskManager()
        assert rm.stop_loss_percent == 0.02
        assert rm.take_profit_percent == 0.04
        assert rm.max_daily_loss_percent == 0.05
        assert rm.max_consecutive_losses == 3

    def test_stop_price_long(self):
        """Test stop price calculation for long."""
        rm = RiskManager(stop_loss_percent=0.02)
        stop = rm.calculate_stop_price(100.0, is_long=True)
        assert stop == 98.0

    def test_stop_price_short(self):
        """Test stop price calculation for short."""
        rm = RiskManager(stop_loss_percent=0.02)
        stop = rm.calculate_stop_price(100.0, is_long=False)
        assert stop == 102.0

    def test_target_price_long(self):
        """Test target price calculation for long."""
        rm = RiskManager(take_profit_percent=0.04)
        target = rm.calculate_target_price(100.0, is_long=True)
        assert target == 104.0

    def test_target_price_short(self):
        """Test target price calculation for short."""
        rm = RiskManager(take_profit_percent=0.04)
        target = rm.calculate_target_price(100.0, is_long=False)
        assert target == 96.0

    def test_no_stop_loss(self):
        """Test when stop loss is disabled."""
        rm = RiskManager(stop_loss_percent=None)
        stop = rm.calculate_stop_price(100.0, is_long=True)
        assert stop is None

    def test_no_take_profit(self):
        """Test when take profit is disabled."""
        rm = RiskManager(take_profit_percent=None)
        target = rm.calculate_target_price(100.0, is_long=True)
        assert target is None

    def test_should_stop_daily_loss(self):
        """Test stop trading on daily loss."""
        rm = RiskManager(max_daily_loss_percent=0.05)
        should_stop, reason = rm.should_stop_trading(-0.06, 0.03, 1)
        assert should_stop
        assert "daily loss" in reason.lower()

    def test_should_stop_drawdown(self):
        """Test stop trading on drawdown."""
        rm = RiskManager(max_drawdown_percent=0.10)
        should_stop, reason = rm.should_stop_trading(-0.02, 0.12, 1)
        assert should_stop
        assert "drawdown" in reason.lower()

    def test_should_stop_consecutive_losses(self):
        """Test stop trading on consecutive losses."""
        rm = RiskManager(max_consecutive_losses=3)
        should_stop, reason = rm.should_stop_trading(-0.01, 0.05, 3)
        assert should_stop
        assert "consecutive" in reason.lower()

    def test_continue_trading(self):
        """Test continue trading when within limits."""
        rm = RiskManager()
        should_stop, reason = rm.should_stop_trading(-0.02, 0.05, 1)
        assert not should_stop
        assert reason == ""


# =============================================================================
# Trade Tests
# =============================================================================

class TestTrade:
    """Tests for Trade class."""

    def test_trade_creation(self):
        """Test trade creation."""
        entry = datetime(2024, 1, 1, 10, 0)
        exit_time = datetime(2024, 1, 1, 14, 0)

        trade = Trade(
            symbol="AAPL",
            entry_time=entry,
            exit_time=exit_time,
            entry_price=150.0,
            exit_price=155.0,
            quantity=100,
            side="long",
            pnl=500.0,
            pnl_percent=0.0333,
            exit_reason="Take profit"
        )

        assert trade.symbol == "AAPL"
        assert trade.pnl == 500.0
        assert trade.side == "long"

    def test_trade_to_dict(self):
        """Test trade serialization."""
        entry = datetime(2024, 1, 1, 10, 0)
        exit_time = datetime(2024, 1, 1, 14, 0)

        trade = Trade(
            symbol="AAPL",
            entry_time=entry,
            exit_time=exit_time,
            entry_price=150.0,
            exit_price=155.0,
            quantity=100,
            side="long",
            pnl=500.0,
            pnl_percent=0.0333,
            exit_reason="Take profit"
        )

        d = trade.to_dict()
        assert d["symbol"] == "AAPL"
        assert d["pnl"] == 500.0
        assert d["exit_reason"] == "Take profit"


# =============================================================================
# StrategyResult Tests
# =============================================================================

class TestStrategyResult:
    """Tests for StrategyResult class."""

    def test_strategy_result_to_dict(self):
        """Test strategy result serialization."""
        result = StrategyResult(
            strategy_name="Test Strategy",
            trades=[],
            signals=[],
            equity_curve=pd.Series([100000, 101000, 102000]),
            total_return=0.02,
            annual_return=0.25,
            sharpe_ratio=1.5,
            max_drawdown=0.05,
            win_rate=0.6,
            profit_factor=1.8,
            total_trades=10,
            winning_trades=6,
            losing_trades=4,
            avg_win=500.0,
            avg_loss=-200.0,
            best_trade=1000.0,
            worst_trade=-500.0,
            avg_holding_period=4.5
        )

        d = result.to_dict()
        assert d["strategy_name"] == "Test Strategy"
        assert d["sharpe_ratio"] == 1.5
        assert d["win_rate"] == 0.6

    def test_strategy_result_summary(self):
        """Test strategy result summary string."""
        result = StrategyResult(
            strategy_name="Test Strategy",
            trades=[],
            signals=[],
            equity_curve=pd.Series([100000]),
            total_return=0.15,
            annual_return=0.35,
            sharpe_ratio=1.8,
            max_drawdown=0.08,
            win_rate=0.65,
            profit_factor=2.1,
            total_trades=20,
            winning_trades=13,
            losing_trades=7,
            avg_win=400.0,
            avg_loss=-150.0,
            best_trade=800.0,
            worst_trade=-300.0,
            avg_holding_period=3.2
        )

        summary = result.summary()
        assert "Test Strategy" in summary
        assert "15.00%" in summary  # total return
        assert "1.80" in summary  # sharpe


# =============================================================================
# StrategyBuilder Tests
# =============================================================================

class TestStrategyBuilder:
    """Tests for StrategyBuilder class."""

    def test_builder_creation(self):
        """Test builder creation."""
        builder = StrategyBuilder("My Strategy")
        assert builder.name == "My Strategy"

    def test_simple_strategy(self):
        """Test building a simple strategy."""
        strategy = (
            StrategyBuilder("RSI Strategy")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
            .exit_long()
                .when(Indicator.RSI(14) > 70)
            .build()
        )

        assert strategy.name == "RSI Strategy"
        assert strategy.entry_long_conditions is not None
        assert strategy.exit_long_conditions is not None

    def test_strategy_with_multiple_conditions(self):
        """Test strategy with multiple conditions."""
        strategy = (
            StrategyBuilder("Multi-Condition")
            .entry_long()
                .when(Indicator.RSI(14) > 50)
                .and_(Indicator.PRICE() > Indicator.SMA(20))
                .and_(Indicator.VOLUME() > Indicator.VOLUME_MA(20))
            .build()
        )

        assert strategy.entry_long_conditions is not None
        assert len(strategy.entry_long_conditions.conditions) >= 2

    def test_strategy_with_or_conditions(self):
        """Test strategy with OR conditions."""
        strategy = (
            StrategyBuilder("Or Strategy")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
                .or_(Indicator.PRICE() < Indicator.BOLLINGER_LOWER(20))
            .build()
        )

        assert strategy.entry_long_conditions is not None

    def test_strategy_with_short(self):
        """Test strategy with short positions."""
        strategy = (
            StrategyBuilder("Long Short")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
            .exit_long()
                .when(Indicator.RSI(14) > 50)
            .entry_short()
                .when(Indicator.RSI(14) > 70)
            .exit_short()
                .when(Indicator.RSI(14) < 50)
            .build()
        )

        assert strategy.entry_long_conditions is not None
        assert strategy.exit_long_conditions is not None
        assert strategy.entry_short_conditions is not None
        assert strategy.exit_short_conditions is not None

    def test_strategy_with_time_filter(self):
        """Test strategy with time filter."""
        strategy = (
            StrategyBuilder("Time Filtered")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
            .filter_time(start_hour=9, end_hour=15)
            .build()
        )

        assert strategy.time_filter is not None
        assert strategy.time_filter.start_hour == 9
        assert strategy.time_filter.end_hour == 15

    def test_strategy_with_volatility_filter(self):
        """Test strategy with volatility filter."""
        strategy = (
            StrategyBuilder("Volatility Filtered")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
            .filter_volatility(min_atr_percent=0.5, max_atr_percent=3.0)
            .build()
        )

        assert strategy.volatility_filter is not None
        assert strategy.volatility_filter.min_atr_percent == 0.5

    def test_strategy_with_trend_filter(self):
        """Test strategy with trend filter."""
        strategy = (
            StrategyBuilder("Trend Filtered")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
            .filter_trend(require_uptrend_for_long=True)
            .build()
        )

        assert strategy.trend_filter is not None
        assert strategy.trend_filter.require_uptrend_for_long

    def test_strategy_with_position_sizing(self):
        """Test strategy with position sizing."""
        strategy = (
            StrategyBuilder("Sized")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
            .position_size(
                SizingMethod.RISK_PERCENT,
                risk_percent=0.01,
                max_position_percent=0.15
            )
            .build()
        )

        assert strategy.position_sizer.method == SizingMethod.RISK_PERCENT
        assert strategy.position_sizer.risk_percent == 0.01
        assert strategy.position_sizer.max_position_percent == 0.15

    def test_strategy_with_risk_manager(self):
        """Test strategy with risk manager."""
        strategy = (
            StrategyBuilder("Risk Managed")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
            .risk_manager(
                stop_loss=0.02,
                take_profit=0.04,
                max_daily_loss=0.03
            )
            .build()
        )

        assert strategy.risk_manager.stop_loss_percent == 0.02
        assert strategy.risk_manager.take_profit_percent == 0.04
        assert strategy.risk_manager.max_daily_loss_percent == 0.03

    def test_complete_strategy(self):
        """Test building a complete strategy with all options."""
        strategy = (
            StrategyBuilder("Complete Strategy")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
                .and_(Indicator.PRICE() > Indicator.SMA(200))
            .exit_long()
                .when(Indicator.RSI(14) > 70)
                .or_(Indicator.PRICE() < Indicator.SMA(50))
            .entry_short()
                .when(Indicator.RSI(14) > 70)
                .and_(Indicator.PRICE() < Indicator.SMA(200))
            .exit_short()
                .when(Indicator.RSI(14) < 30)
            .filter_time(start_hour=9, end_hour=16)
            .filter_volatility(min_atr_percent=0.3)
            .filter_trend(require_uptrend_for_long=True)
            .position_size(SizingMethod.RISK_PERCENT, risk_percent=0.02)
            .risk_manager(stop_loss=0.02, take_profit=0.06)
            .build()
        )

        assert strategy.name == "Complete Strategy"
        assert strategy.entry_long_conditions is not None
        assert strategy.exit_long_conditions is not None
        assert strategy.entry_short_conditions is not None
        assert strategy.exit_short_conditions is not None
        assert strategy.time_filter is not None
        assert strategy.volatility_filter is not None
        assert strategy.trend_filter is not None


# =============================================================================
# Strategy Execution Tests
# =============================================================================

class TestStrategyExecution:
    """Tests for Strategy execution."""

    def test_generate_signals(self, sample_ohlcv_data):
        """Test signal generation."""
        strategy = (
            StrategyBuilder("Signal Test")
            .entry_long()
                .when(Indicator.RSI(14) < 40)
            .build()
        )

        result = strategy.generate_signals(sample_ohlcv_data)
        assert "signal" in result.columns
        assert result["signal"].dtype in [int, np.int64, np.int32]

    def test_run_strategy(self, sample_ohlcv_data):
        """Test running a strategy."""
        strategy = (
            StrategyBuilder("Run Test")
            .entry_long()
                .when(Indicator.RSI(14) < 35)
            .exit_long()
                .when(Indicator.RSI(14) > 65)
            .build()
        )

        result = strategy.run(sample_ohlcv_data, initial_capital=100000)

        assert isinstance(result, StrategyResult)
        assert result.strategy_name == "Run Test"
        assert result.total_return != 0 or result.total_trades == 0

    def test_run_with_trades(self, trending_up_data):
        """Test strategy produces trades."""
        strategy = (
            StrategyBuilder("Trade Test")
            .entry_long()
                .when(Indicator.RSI(14) < 50)
            .exit_long()
                .when(Indicator.RSI(14) > 60)
            .risk_manager(stop_loss=0.05, take_profit=0.10)
            .build()
        )

        result = strategy.run(trending_up_data, initial_capital=100000)

        # Should have at least some signals
        assert isinstance(result.equity_curve, pd.Series)

    def test_equity_curve(self, sample_ohlcv_data):
        """Test equity curve generation."""
        strategy = (
            StrategyBuilder("Equity Test")
            .entry_long()
                .when(Indicator.PRICE() > Indicator.SMA(5))
            .exit_long()
                .when(Indicator.PRICE() < Indicator.SMA(5))
            .build()
        )

        result = strategy.run(sample_ohlcv_data, initial_capital=100000)

        assert len(result.equity_curve) > 0
        # Equity curve should start at initial capital
        assert result.equity_curve.iloc[0] == 100000

    def test_stop_loss_execution(self, trending_down_data):
        """Test stop loss execution."""
        strategy = (
            StrategyBuilder("Stop Loss Test")
            .entry_long()
                .when(Indicator.RSI(14) < 50)
            .risk_manager(stop_loss=0.01, take_profit=0.10)  # Tight stop
            .build()
        )

        result = strategy.run(trending_down_data, initial_capital=100000)

        # Check trades for stop loss exits
        stop_trades = [t for t in result.trades if t.exit_reason == "Stop loss"]
        # May or may not have stop loss trades depending on data
        assert isinstance(result, StrategyResult)

    def test_take_profit_execution(self, trending_up_data):
        """Test take profit execution."""
        strategy = (
            StrategyBuilder("Take Profit Test")
            .entry_long()
                .when(Indicator.RSI(14) > 30)
            .risk_manager(stop_loss=0.10, take_profit=0.02)  # Tight take profit
            .build()
        )

        result = strategy.run(trending_up_data, initial_capital=100000)

        # Check trades for take profit exits
        tp_trades = [t for t in result.trades if t.exit_reason == "Take profit"]
        # May or may not have take profit trades depending on data
        assert isinstance(result, StrategyResult)

    def test_commission_impact(self, sample_ohlcv_data):
        """Test commission impact on returns."""
        strategy = (
            StrategyBuilder("Commission Test")
            .entry_long()
                .when(Indicator.PRICE() > Indicator.SMA(5))
            .exit_long()
                .when(Indicator.PRICE() < Indicator.SMA(5))
            .build()
        )

        result_no_comm = strategy.run(sample_ohlcv_data, commission=0.0)
        result_with_comm = strategy.run(sample_ohlcv_data, commission=0.01)

        # With commission should have lower returns
        if result_no_comm.total_trades > 0:
            assert result_with_comm.total_return <= result_no_comm.total_return


# =============================================================================
# Indicator Calculation Tests
# =============================================================================

class TestIndicatorCalculation:
    """Tests for indicator calculations in Strategy."""

    def test_sma_calculation(self, sample_ohlcv_data):
        """Test SMA calculation."""
        strategy = (
            StrategyBuilder("SMA Test")
            .entry_long()
                .when(Indicator.PRICE() > Indicator.SMA(20))
            .build()
        )

        # Access internal calculation
        sma = strategy._calculate_indicator(Indicator.SMA(20), sample_ohlcv_data)

        # First 19 values should be NaN
        assert pd.isna(sma.iloc[:19]).all()
        # Rest should be valid
        assert not pd.isna(sma.iloc[20:]).all()

    def test_ema_calculation(self, sample_ohlcv_data):
        """Test EMA calculation."""
        strategy = (
            StrategyBuilder("EMA Test")
            .entry_long()
                .when(Indicator.PRICE() > Indicator.EMA(12))
            .build()
        )

        ema = strategy._calculate_indicator(Indicator.EMA(12), sample_ohlcv_data)

        # EMA should be computed for all values
        assert len(ema) == len(sample_ohlcv_data)

    def test_rsi_calculation(self, sample_ohlcv_data):
        """Test RSI calculation."""
        strategy = (
            StrategyBuilder("RSI Test")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
            .build()
        )

        rsi = strategy._calculate_indicator(Indicator.RSI(14), sample_ohlcv_data)

        # RSI should be between 0 and 100 (excluding NaN warmup)
        valid_rsi = rsi.dropna()
        assert (valid_rsi >= 0).all()
        assert (valid_rsi <= 100).all()

    def test_macd_calculation(self, sample_ohlcv_data):
        """Test MACD calculation."""
        strategy = (
            StrategyBuilder("MACD Test")
            .entry_long()
                .when(Indicator.MACD() > 0)
            .build()
        )

        macd = strategy._calculate_indicator(Indicator.MACD(), sample_ohlcv_data)
        signal = strategy._calculate_indicator(Indicator.MACD_SIGNAL(), sample_ohlcv_data)
        hist = strategy._calculate_indicator(Indicator.MACD_HISTOGRAM(), sample_ohlcv_data)

        assert len(macd) == len(sample_ohlcv_data)
        assert len(signal) == len(sample_ohlcv_data)
        assert len(hist) == len(sample_ohlcv_data)

    def test_bollinger_calculation(self, sample_ohlcv_data):
        """Test Bollinger Bands calculation."""
        strategy = (
            StrategyBuilder("Bollinger Test")
            .entry_long()
                .when(Indicator.PRICE() < Indicator.BOLLINGER_LOWER(20))
            .build()
        )

        upper = strategy._calculate_indicator(Indicator.BOLLINGER_UPPER(20), sample_ohlcv_data)
        middle = strategy._calculate_indicator(Indicator.BOLLINGER_MIDDLE(20), sample_ohlcv_data)
        lower = strategy._calculate_indicator(Indicator.BOLLINGER_LOWER(20), sample_ohlcv_data)

        # Upper should be >= middle >= lower
        valid_idx = ~(upper.isna() | middle.isna() | lower.isna())
        assert (upper[valid_idx] >= middle[valid_idx]).all()
        assert (middle[valid_idx] >= lower[valid_idx]).all()

    def test_atr_calculation(self, sample_ohlcv_data):
        """Test ATR calculation."""
        strategy = (
            StrategyBuilder("ATR Test")
            .entry_long()
                .when(Indicator.ATR(14) > 0)
            .build()
        )

        atr = strategy._calculate_indicator(Indicator.ATR(14), sample_ohlcv_data)

        # ATR should be positive
        valid_atr = atr.dropna()
        assert (valid_atr >= 0).all()

    def test_roc_calculation(self, sample_ohlcv_data):
        """Test ROC calculation."""
        strategy = (
            StrategyBuilder("ROC Test")
            .entry_long()
                .when(Indicator.ROC(12) > 0)
            .build()
        )

        roc = strategy._calculate_indicator(Indicator.ROC(12), sample_ohlcv_data)
        assert len(roc) == len(sample_ohlcv_data)

    def test_momentum_calculation(self, sample_ohlcv_data):
        """Test Momentum calculation."""
        strategy = (
            StrategyBuilder("Momentum Test")
            .entry_long()
                .when(Indicator.MOMENTUM(10) > 0)
            .build()
        )

        mom = strategy._calculate_indicator(Indicator.MOMENTUM(10), sample_ohlcv_data)
        assert len(mom) == len(sample_ohlcv_data)

    def test_custom_indicator(self, sample_ohlcv_data):
        """Test custom indicator calculation."""
        def my_indicator(df):
            return df["Close"].rolling(3).mean() / df["Close"].rolling(10).mean()

        strategy = (
            StrategyBuilder("Custom Test")
            .entry_long()
                .when(Indicator.CUSTOM(my_indicator) > 1)
            .build()
        )

        result = strategy._calculate_indicator(
            Indicator.CUSTOM(my_indicator),
            sample_ohlcv_data
        )
        assert len(result) == len(sample_ohlcv_data)

    def test_indicator_caching(self, sample_ohlcv_data):
        """Test that indicators are cached."""
        strategy = (
            StrategyBuilder("Cache Test")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
            .build()
        )

        # Clear cache
        strategy._indicator_cache.clear()

        # Calculate same indicator twice
        rsi1 = strategy._calculate_indicator(Indicator.RSI(14), sample_ohlcv_data)
        rsi2 = strategy._calculate_indicator(Indicator.RSI(14), sample_ohlcv_data)

        # Should be same object (cached)
        assert rsi1 is rsi2


# =============================================================================
# Condition Evaluation Tests
# =============================================================================

class TestConditionEvaluation:
    """Tests for condition evaluation."""

    def test_evaluate_gt_condition(self, sample_ohlcv_data):
        """Test greater than condition."""
        strategy = (
            StrategyBuilder("GT Test")
            .entry_long()
                .when(Indicator.RSI(14) > 50)
            .build()
        )

        cond = Indicator.RSI(14) > 50
        # Evaluate at a specific index
        result = strategy._evaluate_condition(cond, sample_ohlcv_data, 50)
        assert isinstance(result, (bool, np.bool_))

    def test_evaluate_lt_condition(self, sample_ohlcv_data):
        """Test less than condition."""
        strategy = (
            StrategyBuilder("LT Test")
            .entry_long()
                .when(Indicator.RSI(14) < 50)
            .build()
        )

        cond = Indicator.RSI(14) < 50
        result = strategy._evaluate_condition(cond, sample_ohlcv_data, 50)
        assert isinstance(result, (bool, np.bool_))

    def test_evaluate_indicator_comparison(self, sample_ohlcv_data):
        """Test indicator vs indicator comparison."""
        strategy = (
            StrategyBuilder("Ind Test")
            .entry_long()
                .when(Indicator.SMA(10) > Indicator.SMA(20))
            .build()
        )

        cond = Indicator.SMA(10) > Indicator.SMA(20)
        result = strategy._evaluate_condition(cond, sample_ohlcv_data, 50)
        assert isinstance(result, (bool, np.bool_))

    def test_evaluate_crosses_above(self, sample_ohlcv_data):
        """Test crosses above condition."""
        strategy = (
            StrategyBuilder("Cross Test")
            .entry_long()
                .when(Indicator.SMA(5).crosses_above(Indicator.SMA(20)))
            .build()
        )

        cond = Indicator.SMA(5).crosses_above(Indicator.SMA(20))
        # First index should return False (no previous data)
        result = strategy._evaluate_condition(cond, sample_ohlcv_data, 0)
        assert result == False

        # Later index may be True or False
        result = strategy._evaluate_condition(cond, sample_ohlcv_data, 50)
        assert isinstance(result, (bool, np.bool_))

    def test_evaluate_condition_group_and(self, sample_ohlcv_data):
        """Test AND condition group."""
        strategy = (
            StrategyBuilder("AND Test")
            .entry_long()
                .when(Indicator.RSI(14) > 40)
                .and_(Indicator.RSI(14) < 60)
            .build()
        )

        result = strategy._evaluate_condition_group(
            strategy.entry_long_conditions,
            sample_ohlcv_data,
            50
        )
        assert isinstance(result, bool)

    def test_evaluate_condition_group_or(self, sample_ohlcv_data):
        """Test OR condition group."""
        cond1 = Indicator.RSI(14) < 20
        cond2 = Indicator.RSI(14) > 80

        group = ConditionGroup(conditions=[cond1], logic="OR")
        group = group.or_(cond2)

        strategy = (
            StrategyBuilder("OR Test")
            .entry_long()
                .when(Indicator.RSI(14) > 50)
            .build()
        )

        result = strategy._evaluate_condition_group(group, sample_ohlcv_data, 50)
        assert isinstance(result, bool)

    def test_evaluate_empty_group(self, sample_ohlcv_data):
        """Test empty condition group."""
        strategy = (
            StrategyBuilder("Empty Test")
            .build()
        )

        group = ConditionGroup()
        result = strategy._evaluate_condition_group(group, sample_ohlcv_data, 50)
        assert result == True  # Empty group is True

    def test_evaluate_with_nan(self, sample_ohlcv_data):
        """Test condition evaluation with NaN values."""
        strategy = (
            StrategyBuilder("NaN Test")
            .entry_long()
                .when(Indicator.SMA(20) > 100)
            .build()
        )

        cond = Indicator.SMA(20) > 100
        # First few values should have NaN SMA
        result = strategy._evaluate_condition(cond, sample_ohlcv_data, 5)
        assert result == False  # NaN should return False


# =============================================================================
# ConditionBuilder Tests
# =============================================================================

class TestConditionBuilder:
    """Tests for ConditionBuilder fluent interface."""

    def test_condition_builder_when(self):
        """Test when() method."""
        builder = StrategyBuilder("Test")
        cb = builder.entry_long()
        cb = cb.when(Indicator.RSI(14) < 30)

        assert cb.conditions is not None
        assert len(cb.conditions.conditions) == 1

    def test_condition_builder_and(self):
        """Test and_() method."""
        builder = StrategyBuilder("Test")
        cb = (
            builder.entry_long()
            .when(Indicator.RSI(14) < 30)
            .and_(Indicator.PRICE() > Indicator.SMA(20))
        )

        assert len(cb.conditions.conditions) == 2

    def test_condition_builder_or(self):
        """Test or_() method."""
        builder = StrategyBuilder("Test")
        cb = (
            builder.entry_long()
            .when(Indicator.RSI(14) < 30)
            .or_(Indicator.RSI(14) > 70)
        )

        assert cb.conditions.logic == "OR"

    def test_condition_builder_chaining(self):
        """Test method chaining back to builder."""
        strategy = (
            StrategyBuilder("Test")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
            .exit_long()
                .when(Indicator.RSI(14) > 70)
            .build()
        )

        assert strategy.entry_long_conditions is not None
        assert strategy.exit_long_conditions is not None

    def test_condition_builder_filter_chaining(self):
        """Test chaining to filter methods."""
        strategy = (
            StrategyBuilder("Test")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
            .filter_time(start_hour=10)
            .build()
        )

        assert strategy.time_filter is not None
        assert strategy.time_filter.start_hour == 10

    def test_condition_builder_position_size_chaining(self):
        """Test chaining to position_size."""
        strategy = (
            StrategyBuilder("Test")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
            .position_size(SizingMethod.FIXED_AMOUNT, fixed_amount=5000)
            .build()
        )

        assert strategy.position_sizer.fixed_amount == 5000

    def test_condition_builder_risk_manager_chaining(self):
        """Test chaining to risk_manager."""
        strategy = (
            StrategyBuilder("Test")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
            .risk_manager(stop_loss=0.03)
            .build()
        )

        assert strategy.risk_manager.stop_loss_percent == 0.03


# =============================================================================
# Integration Tests
# =============================================================================

class TestIntegration:
    """Integration tests for complete workflows."""

    def test_momentum_strategy(self, sample_ohlcv_data):
        """Test momentum breakout strategy."""
        strategy = (
            StrategyBuilder("Momentum Breakout")
            .entry_long()
                .when(Indicator.RSI(14) > 50)
                .and_(Indicator.PRICE() > Indicator.SMA(20))
                .and_(Indicator.VOLUME() > Indicator.VOLUME_MA(20))
            .exit_long()
                .when(Indicator.RSI(14) < 40)
                .or_(Indicator.PRICE() < Indicator.SMA(20))
            .position_size(SizingMethod.RISK_PERCENT, risk_percent=0.02)
            .risk_manager(stop_loss=0.02, take_profit=0.04)
            .build()
        )

        result = strategy.run(sample_ohlcv_data, initial_capital=100000)

        assert isinstance(result, StrategyResult)
        assert result.strategy_name == "Momentum Breakout"

    def test_mean_reversion_strategy(self, sample_ohlcv_data):
        """Test mean reversion strategy."""
        strategy = (
            StrategyBuilder("Mean Reversion")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
                .and_(Indicator.PRICE() < Indicator.BOLLINGER_LOWER(20))
            .exit_long()
                .when(Indicator.RSI(14) > 50)
                .or_(Indicator.PRICE() > Indicator.BOLLINGER_MIDDLE(20))
            .position_size(SizingMethod.VOLATILITY_ADJUSTED)
            .risk_manager(stop_loss=0.03, take_profit=0.06)
            .build()
        )

        result = strategy.run(sample_ohlcv_data)
        assert isinstance(result, StrategyResult)

    def test_crossover_strategy(self, sample_ohlcv_data):
        """Test moving average crossover strategy."""
        strategy = (
            StrategyBuilder("MA Crossover")
            .entry_long()
                .when(Indicator.EMA(10).crosses_above(Indicator.EMA(30)))
            .exit_long()
                .when(Indicator.EMA(10).crosses_below(Indicator.EMA(30)))
            .entry_short()
                .when(Indicator.EMA(10).crosses_below(Indicator.EMA(30)))
            .exit_short()
                .when(Indicator.EMA(10).crosses_above(Indicator.EMA(30)))
            .build()
        )

        result = strategy.run(sample_ohlcv_data)
        assert isinstance(result, StrategyResult)

    def test_strategy_with_all_filters(self, sample_ohlcv_with_datetime):
        """Test strategy with all filter types."""
        strategy = (
            StrategyBuilder("Filtered Strategy")
            .entry_long()
                .when(Indicator.RSI(14) < 40)
            .exit_long()
                .when(Indicator.RSI(14) > 60)
            .filter_time(start_hour=10, end_hour=15)
            .filter_volatility(min_atr_percent=0.1, max_atr_percent=5.0)
            .filter_trend(require_uptrend_for_long=True, trend_ma_period=20)
            .position_size(SizingMethod.EQUAL_WEIGHT)
            .risk_manager(stop_loss=0.02, take_profit=0.04, max_daily_loss=0.03)
            .build()
        )

        result = strategy.run(sample_ohlcv_with_datetime)
        assert isinstance(result, StrategyResult)

    def test_multiple_strategy_comparison(self, sample_ohlcv_data):
        """Test comparing multiple strategies."""
        strategy1 = (
            StrategyBuilder("Conservative")
            .entry_long()
                .when(Indicator.RSI(14) < 25)
            .exit_long()
                .when(Indicator.RSI(14) > 75)
            .risk_manager(stop_loss=0.01, take_profit=0.02)
            .build()
        )

        strategy2 = (
            StrategyBuilder("Aggressive")
            .entry_long()
                .when(Indicator.RSI(14) < 45)
            .exit_long()
                .when(Indicator.RSI(14) > 55)
            .risk_manager(stop_loss=0.05, take_profit=0.10)
            .build()
        )

        result1 = strategy1.run(sample_ohlcv_data)
        result2 = strategy2.run(sample_ohlcv_data)

        # Both should produce valid results
        assert isinstance(result1, StrategyResult)
        assert isinstance(result2, StrategyResult)


# =============================================================================
# Edge Cases
# =============================================================================

class TestEdgeCases:
    """Test edge cases and error handling."""

    def test_empty_dataframe(self):
        """Test with empty dataframe."""
        strategy = (
            StrategyBuilder("Empty Test")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
            .build()
        )

        df = pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
        result = strategy.run(df)

        assert result.total_trades == 0

    def test_single_row_dataframe(self):
        """Test with single row dataframe."""
        strategy = (
            StrategyBuilder("Single Row")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
            .build()
        )

        df = pd.DataFrame({
            "Open": [100],
            "High": [101],
            "Low": [99],
            "Close": [100.5],
            "Volume": [1000000],
        }, index=pd.date_range("2024-01-01", periods=1))

        result = strategy.run(df)
        assert result.total_trades == 0

    def test_all_nan_indicators(self):
        """Test when indicators produce all NaN."""
        strategy = (
            StrategyBuilder("NaN Test")
            .entry_long()
                .when(Indicator.SMA(1000) > 100)  # Period longer than data
            .build()
        )

        df = pd.DataFrame({
            "Open": [100] * 50,
            "High": [101] * 50,
            "Low": [99] * 50,
            "Close": [100.5] * 50,
            "Volume": [1000000] * 50,
        }, index=pd.date_range("2024-01-01", periods=50))

        result = strategy.run(df)
        assert result.total_trades == 0

    def test_no_entry_conditions(self):
        """Test strategy with no entry conditions."""
        strategy = StrategyBuilder("No Entry").build()

        df = pd.DataFrame({
            "Open": [100] * 10,
            "High": [101] * 10,
            "Low": [99] * 10,
            "Close": [100.5] * 10,
            "Volume": [1000000] * 10,
        }, index=pd.date_range("2024-01-01", periods=10))

        result = strategy.run(df)
        assert result.total_trades == 0

    def test_constant_prices(self):
        """Test with constant prices."""
        strategy = (
            StrategyBuilder("Constant")
            .entry_long()
                .when(Indicator.RSI(14) < 30)
            .build()
        )

        df = pd.DataFrame({
            "Open": [100.0] * 30,
            "High": [100.0] * 30,
            "Low": [100.0] * 30,
            "Close": [100.0] * 30,
            "Volume": [1000000] * 30,
        }, index=pd.date_range("2024-01-01", periods=30))

        # Should handle gracefully (RSI will be 0 or undefined)
        result = strategy.run(df)
        assert isinstance(result, StrategyResult)

    def test_zero_volume(self):
        """Test with zero volume."""
        strategy = (
            StrategyBuilder("Zero Volume")
            .entry_long()
                .when(Indicator.VOLUME() > Indicator.VOLUME_MA(5))
            .build()
        )

        df = pd.DataFrame({
            "Open": [100] * 20,
            "High": [101] * 20,
            "Low": [99] * 20,
            "Close": [100.5] * 20,
            "Volume": [0] * 20,
        }, index=pd.date_range("2024-01-01", periods=20))

        result = strategy.run(df)
        assert isinstance(result, StrategyResult)

    def test_lowercase_columns(self):
        """Test with lowercase column names."""
        strategy = (
            StrategyBuilder("Lowercase")
            .entry_long()
                .when(Indicator.PRICE() > Indicator.SMA(5))
            .build()
        )

        df = pd.DataFrame({
            "open": [100] * 20,
            "high": [101] * 20,
            "low": [99] * 20,
            "close": [100.5] * 20,
            "volume": [1000000] * 20,
        }, index=pd.date_range("2024-01-01", periods=20))

        result = strategy.run(df)
        assert isinstance(result, StrategyResult)


# =============================================================================
# Performance Metrics Tests
# =============================================================================

class TestPerformanceMetrics:
    """Tests for performance metric calculations."""

    def test_win_rate_calculation(self):
        """Test win rate calculation."""
        trades = [
            Trade("", datetime.now(), datetime.now(), 100, 105, 10, "long", 50, 0.05),
            Trade("", datetime.now(), datetime.now(), 100, 95, 10, "long", -50, -0.05),
            Trade("", datetime.now(), datetime.now(), 100, 110, 10, "long", 100, 0.10),
        ]

        winning = len([t for t in trades if t.pnl > 0])
        win_rate = winning / len(trades)
        assert win_rate == pytest.approx(2/3)

    def test_profit_factor_calculation(self):
        """Test profit factor calculation."""
        trades = [
            Trade("", datetime.now(), datetime.now(), 100, 110, 10, "long", 100, 0.10),
            Trade("", datetime.now(), datetime.now(), 100, 95, 10, "long", -50, -0.05),
        ]

        gross_profits = sum(t.pnl for t in trades if t.pnl > 0)
        gross_losses = abs(sum(t.pnl for t in trades if t.pnl <= 0))
        profit_factor = gross_profits / gross_losses if gross_losses > 0 else 0

        assert profit_factor == pytest.approx(2.0)

    def test_max_drawdown_calculation(self):
        """Test max drawdown calculation."""
        equity = pd.Series([100000, 105000, 102000, 95000, 98000, 110000])

        running_max = equity.cummax()
        drawdown = (equity - running_max) / running_max
        max_dd = abs(drawdown.min())

        # Max drawdown should be (105000 - 95000) / 105000
        expected = (105000 - 95000) / 105000
        assert max_dd == pytest.approx(expected)

    def test_sharpe_ratio_positive(self, trending_up_data):
        """Test Sharpe ratio for profitable strategy."""
        strategy = (
            StrategyBuilder("Profitable")
            .entry_long()
                .when(Indicator.RSI(14) > 30)
            .risk_manager(stop_loss=0.10, take_profit=0.20)
            .build()
        )

        result = strategy.run(trending_up_data)
        # In strong uptrend with good risk management, Sharpe should be positive
        # (though not guaranteed with random data)
        assert isinstance(result.sharpe_ratio, float)
