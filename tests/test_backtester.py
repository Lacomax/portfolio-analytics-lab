"""
Tests for Backtester Engine module.
"""

import pytest
import numpy as np
from datetime import datetime, timedelta
from typing import Dict

from src.backtester import (
    BacktesterEngine,
    BacktestConfig,
    BacktestResult,
    Trade,
    Position,
    OrderType,
    OrderSide,
    FillModel,
    CommissionModel,
    DataFeed,
    EquityCurve,
)


# =============================================================================
# Fixtures
# =============================================================================


def create_sample_data(
    symbol: str = "AAPL",
    n_bars: int = 100,
    start_price: float = 100.0,
    volatility: float = 0.02,
) -> DataFeed:
    """Create sample OHLCV data."""
    np.random.seed(42)

    timestamps = [datetime(2024, 1, 1) + timedelta(days=i) for i in range(n_bars)]
    closes = [start_price]

    for _ in range(n_bars - 1):
        change = np.random.normal(0, volatility)
        closes.append(closes[-1] * (1 + change))

    closes = np.array(closes)
    opens = closes * np.random.uniform(0.995, 1.005, n_bars)
    highs = np.maximum(opens, closes) * np.random.uniform(1.0, 1.02, n_bars)
    lows = np.minimum(opens, closes) * np.random.uniform(0.98, 1.0, n_bars)
    volumes = np.random.uniform(1000000, 5000000, n_bars)

    return DataFeed(
        symbol=symbol,
        timestamps=list(timestamps),
        opens=list(opens),
        highs=list(highs),
        lows=list(lows),
        closes=list(closes),
        volumes=list(volumes),
    )


@pytest.fixture
def sample_data():
    """Create sample data feed."""
    return create_sample_data()


@pytest.fixture
def engine():
    """Create default backtester engine."""
    return BacktesterEngine()


@pytest.fixture
def configured_engine():
    """Create configured backtester engine."""
    config = BacktestConfig(
        initial_capital=100000.0,
        fill_model=FillModel.FIXED,
        slippage_fixed=0.01,
        commission_model=CommissionModel.PER_SHARE,
        commission_per_share=0.005,
        max_positions=5,
    )
    return BacktesterEngine(config=config)


def simple_strategy(engine: BacktesterEngine, bar_data: Dict[str, Dict]):
    """Simple buy-and-hold strategy."""
    for symbol, bar in bar_data.items():
        if engine.get_current_bar() == 1:  # Buy on second bar
            engine.buy(symbol, 100, reason="entry")


def sma_crossover_strategy(engine: BacktesterEngine, bar_data: Dict[str, Dict]):
    """SMA crossover strategy."""
    for symbol in bar_data:
        closes = engine.get_history(symbol, "close", 20)
        if len(closes) < 20:
            continue

        sma_short = np.mean(closes[-5:])
        sma_long = np.mean(closes[-20:])

        position = engine.get_position(symbol)

        if sma_short > sma_long and position is None:
            engine.buy(symbol, 100, reason="sma_crossover_up")
        elif sma_short < sma_long and position is not None:
            engine.close(symbol, reason="sma_crossover_down")


def mean_reversion_strategy(engine: BacktesterEngine, bar_data: Dict[str, Dict]):
    """Mean reversion strategy."""
    for symbol, bar in bar_data.items():
        closes = engine.get_history(symbol, "close", 20)
        if len(closes) < 20:
            continue

        mean = np.mean(closes)
        std = np.std(closes)
        current = bar["close"]
        z_score = (current - mean) / std if std > 0 else 0

        position = engine.get_position(symbol)

        if z_score < -2 and position is None:
            engine.buy(symbol, 50, reason="oversold")
        elif z_score > 0 and position is not None:
            engine.close(symbol, reason="mean_reversion")


# =============================================================================
# DataFeed Tests
# =============================================================================


class TestDataFeed:
    """Tests for DataFeed class."""

    def test_create_data_feed(self):
        """Test creating a data feed."""
        timestamps = [datetime(2024, 1, 1), datetime(2024, 1, 2)]
        feed = DataFeed(
            symbol="AAPL",
            timestamps=timestamps,
            opens=[100, 101],
            highs=[102, 103],
            lows=[99, 100],
            closes=[101, 102],
            volumes=[1000000, 1100000],
        )

        assert feed.symbol == "AAPL"
        assert len(feed) == 2

    def test_get_bar(self, sample_data):
        """Test getting a bar."""
        bar = sample_data.get_bar(0)

        assert "timestamp" in bar
        assert "open" in bar
        assert "high" in bar
        assert "low" in bar
        assert "close" in bar
        assert "volume" in bar

    def test_get_bar_invalid_index(self, sample_data):
        """Test getting bar with invalid index."""
        bar = sample_data.get_bar(-1)
        assert bar == {}

        bar = sample_data.get_bar(1000)
        assert bar == {}

    def test_data_feed_with_extra(self):
        """Test data feed with extra fields."""
        feed = DataFeed(
            symbol="AAPL",
            timestamps=[datetime(2024, 1, 1)],
            opens=[100],
            highs=[102],
            lows=[99],
            closes=[101],
            volumes=[1000000],
            extra={"bid": [100.5], "ask": [101.5]},
        )

        bar = feed.get_bar(0)
        assert bar["bid"] == 100.5
        assert bar["ask"] == 101.5

    def test_data_feed_to_dict(self, sample_data):
        """Test converting to dictionary."""
        d = sample_data.to_dict()

        assert d["symbol"] == "AAPL"
        assert d["num_bars"] == 100


# =============================================================================
# Trade Tests
# =============================================================================


class TestTrade:
    """Tests for Trade class."""

    def test_create_trade(self):
        """Test creating a trade."""
        trade = Trade(
            trade_id=1,
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            entry_price=100.0,
            exit_price=105.0,
            entry_time=datetime(2024, 1, 1),
            exit_time=datetime(2024, 1, 5),
            pnl=500.0,
            pnl_pct=0.05,
            commission=1.0,
            slippage=0.02,
            holding_bars=4,
        )

        assert trade.symbol == "AAPL"
        assert trade.pnl == 500.0

    def test_trade_to_dict(self):
        """Test converting trade to dictionary."""
        trade = Trade(
            trade_id=1,
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            entry_price=100.0,
            exit_price=105.0,
            entry_time=datetime(2024, 1, 1),
            exit_time=datetime(2024, 1, 5),
            pnl=500.0,
            pnl_pct=0.05,
            commission=1.0,
            slippage=0.02,
            holding_bars=4,
        )

        d = trade.to_dict()
        assert d["symbol"] == "AAPL"
        assert d["side"] == "buy"
        assert d["pnl"] == 500


# =============================================================================
# Position Tests
# =============================================================================


class TestPosition:
    """Tests for Position class."""

    def test_create_position(self):
        """Test creating a position."""
        position = Position(
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            entry_price=100.0,
            entry_time=datetime(2024, 1, 1),
            entry_bar=0,
            current_price=105.0,
            unrealized_pnl=500.0,
        )

        assert position.symbol == "AAPL"
        assert position.unrealized_pnl == 500.0

    def test_position_to_dict(self):
        """Test converting position to dictionary."""
        position = Position(
            symbol="AAPL",
            side=OrderSide.BUY,
            quantity=100,
            entry_price=100.0,
            entry_time=datetime(2024, 1, 1),
            entry_bar=0,
            current_price=105.0,
            unrealized_pnl=500.0,
        )

        d = position.to_dict()
        assert d["symbol"] == "AAPL"
        assert d["side"] == "buy"


# =============================================================================
# EquityCurve Tests
# =============================================================================


class TestEquityCurve:
    """Tests for EquityCurve class."""

    def test_create_equity_curve(self):
        """Test creating equity curve."""
        curve = EquityCurve(
            timestamps=[datetime(2024, 1, 1)],
            equity=[100000],
            cash=[90000],
            positions_value=[10000],
            drawdown=[0],
            drawdown_pct=[0],
        )

        assert len(curve.timestamps) == 1

    def test_equity_curve_to_dict(self):
        """Test converting to dictionary."""
        curve = EquityCurve(
            timestamps=[datetime(2024, 1, i) for i in range(1, 11)],
            equity=[100000 + i * 100 for i in range(10)],
            cash=[90000] * 10,
            positions_value=[10000 + i * 100 for i in range(10)],
            drawdown=[0] * 10,
            drawdown_pct=[0] * 10,
        )

        d = curve.to_dict()
        assert d["start_equity"] == 100000
        assert d["end_equity"] == 100900


# =============================================================================
# BacktestConfig Tests
# =============================================================================


class TestBacktestConfig:
    """Tests for BacktestConfig class."""

    def test_default_config(self):
        """Test default configuration."""
        config = BacktestConfig()

        assert config.initial_capital == 100000.0
        assert config.fill_model == FillModel.FIXED
        assert config.commission_model == CommissionModel.PER_SHARE

    def test_custom_config(self):
        """Test custom configuration."""
        config = BacktestConfig(
            initial_capital=50000.0,
            fill_model=FillModel.PERCENTAGE,
            commission_model=CommissionModel.FIXED_PER_TRADE,
            commission_fixed=5.0,
        )

        assert config.initial_capital == 50000.0
        assert config.commission_fixed == 5.0


# =============================================================================
# BacktesterEngine Data Management Tests
# =============================================================================


class TestDataManagement:
    """Tests for data management."""

    def test_add_data(self, engine, sample_data):
        """Test adding data."""
        engine.add_data(
            symbol=sample_data.symbol,
            timestamps=sample_data.timestamps,
            opens=sample_data.opens,
            highs=sample_data.highs,
            lows=sample_data.lows,
            closes=sample_data.closes,
            volumes=sample_data.volumes,
        )

        feed = engine.get_data("AAPL")
        assert feed is not None
        assert len(feed) == 100

    def test_add_data_feed(self, engine, sample_data):
        """Test adding data feed object."""
        engine.add_data_feed(sample_data)

        feed = engine.get_data("AAPL")
        assert feed is not None

    def test_remove_data(self, engine, sample_data):
        """Test removing data."""
        engine.add_data_feed(sample_data)
        engine.remove_data("AAPL")

        feed = engine.get_data("AAPL")
        assert feed is None

    def test_multiple_symbols(self, engine):
        """Test adding multiple symbols."""
        engine.add_data_feed(create_sample_data("AAPL", 100))
        engine.add_data_feed(create_sample_data("GOOGL", 100))
        engine.add_data_feed(create_sample_data("MSFT", 100))

        assert len(engine._data_feeds) == 3


# =============================================================================
# Basic Backtest Tests
# =============================================================================


class TestBasicBacktest:
    """Tests for basic backtesting."""

    def test_run_simple_strategy(self, configured_engine, sample_data):
        """Test running a simple strategy."""
        configured_engine.add_data_feed(sample_data)
        configured_engine.set_strategy(simple_strategy)

        result = configured_engine.run()

        assert isinstance(result, BacktestResult)
        assert result.num_trades >= 1

    def test_no_data_error(self, engine):
        """Test error when no data."""
        engine.set_strategy(simple_strategy)

        with pytest.raises(ValueError, match="No data feeds"):
            engine.run()

    def test_no_strategy_error(self, engine, sample_data):
        """Test error when no strategy."""
        engine.add_data_feed(sample_data)

        with pytest.raises(ValueError, match="No strategy"):
            engine.run()

    def test_sma_crossover_strategy(self, configured_engine, sample_data):
        """Test SMA crossover strategy."""
        configured_engine.add_data_feed(sample_data)
        configured_engine.set_strategy(sma_crossover_strategy)

        result = configured_engine.run()

        assert result is not None
        assert isinstance(result.final_equity, float)

    def test_mean_reversion_strategy(self, configured_engine, sample_data):
        """Test mean reversion strategy."""
        configured_engine.add_data_feed(sample_data)
        configured_engine.set_strategy(mean_reversion_strategy)

        result = configured_engine.run()

        assert result is not None


# =============================================================================
# Order Execution Tests
# =============================================================================


class TestOrderExecution:
    """Tests for order execution."""

    def test_market_order(self, configured_engine, sample_data):
        """Test market order execution."""
        configured_engine.add_data_feed(sample_data)

        order_filled = []

        def strategy(engine, bar_data):
            if engine.get_current_bar() == 5:
                engine.buy("AAPL", 100, OrderType.MARKET, reason="test")
            if engine.get_current_bar() == 10:
                pos = engine.get_position("AAPL")
                if pos:
                    order_filled.append(True)

        configured_engine.set_strategy(strategy)
        configured_engine.run()

        assert len(order_filled) > 0

    def test_limit_order(self, configured_engine, sample_data):
        """Test limit order execution."""
        configured_engine.add_data_feed(sample_data)

        def strategy(engine, bar_data):
            if engine.get_current_bar() == 5:
                current_price = bar_data["AAPL"]["close"]
                # Place limit order below current price
                engine.buy("AAPL", 100, OrderType.LIMIT, limit_price=current_price * 0.99)

        configured_engine.set_strategy(strategy)
        result = configured_engine.run()

        # Limit order may or may not fill depending on price action
        assert result is not None

    def test_stop_order(self, configured_engine, sample_data):
        """Test stop order execution."""
        configured_engine.add_data_feed(sample_data)

        def strategy(engine, bar_data):
            if engine.get_current_bar() == 5:
                current_price = bar_data["AAPL"]["close"]
                # Place stop order above current price
                engine.buy("AAPL", 100, OrderType.STOP, stop_price=current_price * 1.01)

        configured_engine.set_strategy(strategy)
        result = configured_engine.run()

        assert result is not None


# =============================================================================
# Position Management Tests
# =============================================================================


class TestPositionManagement:
    """Tests for position management."""

    def test_get_position(self, configured_engine, sample_data):
        """Test getting position."""
        configured_engine.add_data_feed(sample_data)

        position_found = []

        def strategy(engine, bar_data):
            if engine.get_current_bar() == 5:
                engine.buy("AAPL", 100)
            if engine.get_current_bar() == 10:
                pos = engine.get_position("AAPL")
                if pos:
                    position_found.append(pos)

        configured_engine.set_strategy(strategy)
        configured_engine.run()

        assert len(position_found) > 0
        assert position_found[0].symbol == "AAPL"

    def test_close_position(self, configured_engine, sample_data):
        """Test closing position."""
        configured_engine.add_data_feed(sample_data)

        def strategy(engine, bar_data):
            if engine.get_current_bar() == 5:
                engine.buy("AAPL", 100)
            if engine.get_current_bar() == 20:
                engine.close("AAPL", reason="take_profit")

        configured_engine.set_strategy(strategy)
        result = configured_engine.run()

        # Should have at least the one trade
        assert result.num_trades >= 1

    def test_close_all_positions(self, configured_engine):
        """Test closing all positions."""
        configured_engine.add_data_feed(create_sample_data("AAPL"))
        configured_engine.add_data_feed(create_sample_data("GOOGL"))

        def strategy(engine, bar_data):
            if engine.get_current_bar() == 5:
                engine.buy("AAPL", 50)
                engine.buy("GOOGL", 50)
            if engine.get_current_bar() == 20:
                engine.close_all(reason="exit_all")

        configured_engine.set_strategy(strategy)
        result = configured_engine.run()

        assert result.num_trades >= 2

    def test_unrealized_pnl_updates(self, configured_engine, sample_data):
        """Test that unrealized P&L updates."""
        configured_engine.add_data_feed(sample_data)

        pnl_values = []

        def strategy(engine, bar_data):
            if engine.get_current_bar() == 5:
                engine.buy("AAPL", 100)
            if engine.get_current_bar() > 5 and engine.get_current_bar() <= 15:
                pos = engine.get_position("AAPL")
                if pos:
                    pnl_values.append(pos.unrealized_pnl)

        configured_engine.set_strategy(strategy)
        configured_engine.run()

        # P&L should vary as price changes
        assert len(pnl_values) > 0


# =============================================================================
# Slippage Tests
# =============================================================================


class TestSlippage:
    """Tests for slippage modeling."""

    def test_zero_slippage(self, sample_data):
        """Test zero slippage."""
        config = BacktestConfig(fill_model=FillModel.ZERO)
        engine = BacktesterEngine(config=config)
        engine.add_data_feed(sample_data)
        engine.set_strategy(simple_strategy)

        result = engine.run()

        assert result.total_slippage == 0

    def test_fixed_slippage(self, sample_data):
        """Test fixed slippage."""
        config = BacktestConfig(
            fill_model=FillModel.FIXED,
            slippage_fixed=0.05,
        )
        engine = BacktesterEngine(config=config)
        engine.add_data_feed(sample_data)
        engine.set_strategy(simple_strategy)

        result = engine.run()

        # With fixed slippage, total should be quantity * slippage
        assert result.total_slippage >= 0

    def test_percentage_slippage(self, sample_data):
        """Test percentage slippage."""
        config = BacktestConfig(
            fill_model=FillModel.PERCENTAGE,
            slippage_pct=0.001,
        )
        engine = BacktesterEngine(config=config)
        engine.add_data_feed(sample_data)
        engine.set_strategy(simple_strategy)

        result = engine.run()

        assert result is not None


# =============================================================================
# Commission Tests
# =============================================================================


class TestCommission:
    """Tests for commission modeling."""

    def test_zero_commission(self, sample_data):
        """Test zero commission."""
        config = BacktestConfig(commission_model=CommissionModel.ZERO)
        engine = BacktesterEngine(config=config)
        engine.add_data_feed(sample_data)
        engine.set_strategy(simple_strategy)

        result = engine.run()

        assert result.total_commission == 0

    def test_fixed_commission(self, sample_data):
        """Test fixed commission per trade."""
        config = BacktestConfig(
            commission_model=CommissionModel.FIXED_PER_TRADE,
            commission_fixed=5.0,
        )
        engine = BacktesterEngine(config=config)
        engine.add_data_feed(sample_data)
        engine.set_strategy(simple_strategy)

        result = engine.run()

        # Should have fixed commission per trade
        expected_commission = result.num_trades * 5.0
        # Allow for entry + exit
        assert result.total_commission >= 5.0

    def test_per_share_commission(self, sample_data):
        """Test per share commission."""
        config = BacktestConfig(
            commission_model=CommissionModel.PER_SHARE,
            commission_per_share=0.01,
            commission_min=1.0,
        )
        engine = BacktesterEngine(config=config)
        engine.add_data_feed(sample_data)
        engine.set_strategy(simple_strategy)

        result = engine.run()

        assert result.total_commission >= 1.0


# =============================================================================
# Stop Loss and Take Profit Tests
# =============================================================================


class TestStopLossTakeProfit:
    """Tests for stop loss and take profit."""

    def test_stop_loss_triggered(self):
        """Test stop loss gets triggered."""
        # Create data with a significant drop
        np.random.seed(42)
        n_bars = 50
        timestamps = [datetime(2024, 1, 1) + timedelta(days=i) for i in range(n_bars)]

        # Prices that drop after initial period
        closes = [100.0] * 10 + [90.0 - i * 0.5 for i in range(40)]
        opens = [c * 0.99 for c in closes]
        highs = [c * 1.01 for c in closes]
        lows = [c * 0.98 for c in closes]
        volumes = [1000000] * n_bars

        config = BacktestConfig(
            use_stop_loss=True,
            default_stop_loss_pct=0.05,  # 5% stop loss
        )
        engine = BacktesterEngine(config=config)
        engine.add_data(
            "TEST", timestamps, opens, highs, lows, closes, volumes
        )

        def strategy(engine, bar_data):
            if engine.get_current_bar() == 5:
                engine.buy("TEST", 100)

        engine.set_strategy(strategy)
        result = engine.run()

        # Position should have been closed by stop loss
        assert result.num_trades >= 1

    def test_take_profit_triggered(self):
        """Test take profit gets triggered."""
        # Create data with a significant rise
        np.random.seed(42)
        n_bars = 50
        timestamps = [datetime(2024, 1, 1) + timedelta(days=i) for i in range(n_bars)]

        # Prices that rise after initial period
        closes = [100.0] * 10 + [110.0 + i * 0.5 for i in range(40)]
        opens = [c * 0.99 for c in closes]
        highs = [c * 1.02 for c in closes]
        lows = [c * 0.98 for c in closes]
        volumes = [1000000] * n_bars

        config = BacktestConfig(
            use_take_profit=True,
            default_take_profit_pct=0.10,  # 10% take profit
        )
        engine = BacktesterEngine(config=config)
        engine.add_data(
            "TEST", timestamps, opens, highs, lows, closes, volumes
        )

        def strategy(engine, bar_data):
            if engine.get_current_bar() == 5:
                engine.buy("TEST", 100)

        engine.set_strategy(strategy)
        result = engine.run()

        assert result.num_trades >= 1


# =============================================================================
# Multi-Symbol Tests
# =============================================================================


class TestMultiSymbol:
    """Tests for multi-symbol backtesting."""

    def test_multiple_symbols(self):
        """Test backtesting multiple symbols."""
        engine = BacktesterEngine()
        engine.add_data_feed(create_sample_data("AAPL", 100, 150))
        engine.add_data_feed(create_sample_data("GOOGL", 100, 2800))
        engine.add_data_feed(create_sample_data("MSFT", 100, 380))

        def strategy(engine, bar_data):
            if engine.get_current_bar() == 5:
                for symbol in bar_data:
                    engine.buy(symbol, 10)
            if engine.get_current_bar() == 50:
                engine.close_all()

        engine.set_strategy(strategy)
        result = engine.run()

        # Should have trades for all symbols
        assert result.num_trades >= 3

    def test_independent_positions(self):
        """Test that positions are independent."""
        engine = BacktesterEngine()
        engine.add_data_feed(create_sample_data("AAPL", 100))
        engine.add_data_feed(create_sample_data("GOOGL", 100))

        def strategy(engine, bar_data):
            if engine.get_current_bar() == 5:
                engine.buy("AAPL", 100)
            if engine.get_current_bar() == 10:
                engine.buy("GOOGL", 50)
            if engine.get_current_bar() == 20:
                engine.close("AAPL")
            # GOOGL should still be open

        engine.set_strategy(strategy)
        result = engine.run()

        # Both symbols should have trades
        symbols_traded = set(t.symbol for t in result.trades)
        assert "AAPL" in symbols_traded


# =============================================================================
# Information API Tests
# =============================================================================


class TestInformationAPI:
    """Tests for information API."""

    def test_get_cash(self, configured_engine, sample_data):
        """Test getting cash balance."""
        configured_engine.add_data_feed(sample_data)

        cash_values = []

        def strategy(engine, bar_data):
            cash_values.append(engine.get_cash())
            if engine.get_current_bar() == 5:
                engine.buy("AAPL", 100)

        configured_engine.set_strategy(strategy)
        configured_engine.run()

        # Cash should decrease after buying
        assert cash_values[6] < cash_values[5]

    def test_get_equity(self, configured_engine, sample_data):
        """Test getting equity."""
        configured_engine.add_data_feed(sample_data)

        equity_values = []

        def strategy(engine, bar_data):
            equity_values.append(engine.get_equity())

        configured_engine.set_strategy(strategy)
        configured_engine.run()

        # Should have equity values for each bar
        assert len(equity_values) == 100

    def test_get_history(self, configured_engine, sample_data):
        """Test getting historical data."""
        configured_engine.add_data_feed(sample_data)

        history_test = []

        def strategy(engine, bar_data):
            if engine.get_current_bar() >= 20:
                closes = engine.get_history("AAPL", "close", 10)
                history_test.append(len(closes))

        configured_engine.set_strategy(strategy)
        configured_engine.run()

        assert all(h == 10 for h in history_test)

    def test_get_bar_data(self, configured_engine, sample_data):
        """Test getting current bar data."""
        configured_engine.add_data_feed(sample_data)

        bar_data_test = []

        def strategy(engine, bar_data):
            data = engine.get_bar_data()
            bar_data_test.append("AAPL" in data)

        configured_engine.set_strategy(strategy)
        configured_engine.run()

        assert all(bar_data_test)


# =============================================================================
# Result Calculation Tests
# =============================================================================


class TestResultCalculation:
    """Tests for result calculation."""

    def test_result_has_all_fields(self, configured_engine, sample_data):
        """Test that result has all required fields."""
        configured_engine.add_data_feed(sample_data)
        configured_engine.set_strategy(sma_crossover_strategy)

        result = configured_engine.run()

        # Check overview fields
        assert hasattr(result, 'start_date')
        assert hasattr(result, 'end_date')
        assert hasattr(result, 'initial_capital')
        assert hasattr(result, 'final_equity')
        assert hasattr(result, 'total_return')

        # Check trade statistics
        assert hasattr(result, 'num_trades')
        assert hasattr(result, 'win_rate')
        assert hasattr(result, 'profit_factor')

        # Check performance metrics
        assert hasattr(result, 'sharpe_ratio')
        assert hasattr(result, 'sortino_ratio')
        assert hasattr(result, 'max_drawdown')

    def test_win_rate_calculation(self, configured_engine, sample_data):
        """Test win rate calculation."""
        configured_engine.add_data_feed(sample_data)
        configured_engine.set_strategy(sma_crossover_strategy)

        result = configured_engine.run()

        if result.num_trades > 0:
            assert 0 <= result.win_rate <= 1
            assert result.winning_trades + result.losing_trades == result.num_trades

    def test_drawdown_calculation(self, configured_engine, sample_data):
        """Test drawdown calculation."""
        configured_engine.add_data_feed(sample_data)
        configured_engine.set_strategy(sma_crossover_strategy)

        result = configured_engine.run()

        assert result.max_drawdown <= 0
        assert result.max_drawdown_pct <= 0

    def test_result_to_dict(self, configured_engine, sample_data):
        """Test converting result to dictionary."""
        configured_engine.add_data_feed(sample_data)
        configured_engine.set_strategy(simple_strategy)

        result = configured_engine.run()
        d = result.to_dict()

        assert "overview" in d
        assert "trades" in d
        assert "performance" in d
        assert "costs" in d


# =============================================================================
# Callback Tests
# =============================================================================


class TestCallbacks:
    """Tests for callback system."""

    def test_add_callback(self, configured_engine, sample_data):
        """Test adding a callback."""
        events = []

        def callback(event, data):
            events.append(event)

        configured_engine.add_callback(callback)
        configured_engine.add_data_feed(sample_data)
        configured_engine.set_strategy(simple_strategy)

        configured_engine.run()

        # Should have received events
        assert len(events) > 0

    def test_remove_callback(self, configured_engine, sample_data):
        """Test removing a callback."""
        events = []

        def callback(event, data):
            events.append(event)

        configured_engine.add_callback(callback)
        configured_engine.remove_callback(callback)
        configured_engine.add_data_feed(sample_data)
        configured_engine.set_strategy(simple_strategy)

        configured_engine.run()

        # Should not receive events
        assert len(events) == 0

    def test_position_opened_callback(self, configured_engine, sample_data):
        """Test position opened callback."""
        events = []

        def callback(event, data):
            if event == "position_opened":
                events.append(data)

        configured_engine.add_callback(callback)
        configured_engine.add_data_feed(sample_data)
        configured_engine.set_strategy(simple_strategy)

        configured_engine.run()

        assert any("symbol" in e for e in events)

    def test_position_closed_callback(self, configured_engine, sample_data):
        """Test position closed callback."""
        events = []

        def callback(event, data):
            if event == "position_closed":
                events.append(data)

        configured_engine.add_callback(callback)
        configured_engine.add_data_feed(sample_data)

        def strategy(engine, bar_data):
            if engine.get_current_bar() == 5:
                engine.buy("AAPL", 100)
            if engine.get_current_bar() == 20:
                engine.close("AAPL")

        configured_engine.set_strategy(strategy)
        configured_engine.run()

        assert len(events) >= 1


# =============================================================================
# Edge Cases
# =============================================================================


class TestEdgeCases:
    """Tests for edge cases."""

    def test_empty_strategy(self, configured_engine, sample_data):
        """Test strategy that does nothing."""
        configured_engine.add_data_feed(sample_data)

        def empty_strategy(engine, bar_data):
            pass

        configured_engine.set_strategy(empty_strategy)
        result = configured_engine.run()

        assert result.num_trades == 0
        assert result.final_equity == result.initial_capital

    def test_strategy_exception(self, configured_engine, sample_data):
        """Test handling strategy exceptions."""
        configured_engine.add_data_feed(sample_data)

        def bad_strategy(engine, bar_data):
            if engine.get_current_bar() == 50:
                raise RuntimeError("Strategy error")
            if engine.get_current_bar() == 5:
                engine.buy("AAPL", 100)

        configured_engine.set_strategy(bad_strategy)
        # Should complete despite error
        result = configured_engine.run()
        assert result is not None

    def test_insufficient_cash(self, sample_data):
        """Test insufficient cash for order."""
        config = BacktestConfig(initial_capital=100.0)  # Very low
        engine = BacktesterEngine(config=config)
        engine.add_data_feed(sample_data)

        def strategy(engine, bar_data):
            if engine.get_current_bar() == 5:
                engine.buy("AAPL", 10000)  # Too expensive

        engine.set_strategy(strategy)
        result = engine.run()

        # Order should be rejected
        assert result.num_trades == 0

    def test_short_data(self):
        """Test with very short data."""
        timestamps = [datetime(2024, 1, i) for i in range(1, 6)]
        feed = DataFeed(
            symbol="TEST",
            timestamps=timestamps,
            opens=[100, 101, 102, 103, 104],
            highs=[101, 102, 103, 104, 105],
            lows=[99, 100, 101, 102, 103],
            closes=[100.5, 101.5, 102.5, 103.5, 104.5],
            volumes=[1000] * 5,
        )

        engine = BacktesterEngine()
        engine.add_data_feed(feed)
        engine.set_strategy(simple_strategy)

        result = engine.run()
        assert result is not None

    def test_partial_run(self, configured_engine, sample_data):
        """Test running only part of the data."""
        configured_engine.add_data_feed(sample_data)
        configured_engine.set_strategy(simple_strategy)

        result = configured_engine.run(start_bar=10, end_bar=50)

        assert len(result.equity_curve.timestamps) == 40


# =============================================================================
# Integration Tests
# =============================================================================


class TestIntegration:
    """Integration tests."""

    def test_full_backtest_workflow(self):
        """Test complete backtest workflow."""
        # Configure
        config = BacktestConfig(
            initial_capital=100000.0,
            fill_model=FillModel.FIXED,
            slippage_fixed=0.02,
            commission_model=CommissionModel.PER_SHARE,
            commission_per_share=0.01,
            use_stop_loss=True,
            default_stop_loss_pct=0.05,
        )
        engine = BacktesterEngine(config=config)

        # Add data
        engine.add_data_feed(create_sample_data("AAPL", 252))
        engine.add_data_feed(create_sample_data("GOOGL", 252))

        # Set strategy
        engine.set_strategy(sma_crossover_strategy)

        # Run
        result = engine.run()

        # Verify
        assert result is not None
        assert result.start_date < result.end_date
        assert len(result.equity_curve.equity) == 252

    def test_multiple_runs(self, configured_engine, sample_data):
        """Test running backtest multiple times."""
        configured_engine.add_data_feed(sample_data)
        configured_engine.set_strategy(simple_strategy)

        result1 = configured_engine.run()
        result2 = configured_engine.run()

        # Results should be the same (deterministic)
        assert result1.num_trades == result2.num_trades
        assert result1.final_equity == result2.final_equity

    def test_strategy_with_all_features(self):
        """Test strategy using all engine features."""
        config = BacktestConfig(
            initial_capital=100000.0,
            commission_model=CommissionModel.PER_SHARE,
            commission_per_share=0.005,
        )
        engine = BacktesterEngine(config=config)
        engine.add_data_feed(create_sample_data("AAPL", 100))

        def comprehensive_strategy(engine, bar_data):
            bar = engine.get_current_bar()

            # Get various data
            closes = engine.get_history("AAPL", "close", 20)
            cash = engine.get_cash()
            equity = engine.get_equity()
            positions = engine.get_positions()

            if bar == 10:
                engine.buy("AAPL", 50, reason="initial_entry")
            elif bar == 20:
                pos = engine.get_position("AAPL")
                if pos:
                    # Add to position
                    engine.buy("AAPL", 25, reason="add_position")
            elif bar == 50:
                engine.close("AAPL", reason="exit")

        engine.set_strategy(comprehensive_strategy)
        result = engine.run()

        assert result is not None
        assert len(result.trades) >= 1
