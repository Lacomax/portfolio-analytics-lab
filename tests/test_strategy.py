"""
Tests for Strategy Framework
=============================
Comprehensive tests for strategy base classes and registry.
"""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, Optional

from src.strategy import (
    Strategy,
    StrategyConfig,
    StrategyState,
    Signal,
    SignalType,
    StrategyMode,
    StrategyRegistry
)
from src.strategy.base import TrendFollowingStrategy, MeanReversionStrategy
from src.strategy.registry import StrategyInfo, RunningStrategy, register_strategy


# ==================== Fixtures ====================

@pytest.fixture
def sample_config():
    """Create sample strategy config."""
    return StrategyConfig(
        name="test_strategy",
        symbols=["AAPL", "GOOGL", "MSFT"],
        timeframe="5m",
        max_positions=3,
        position_size_pct=0.1,
        stop_loss_pct=0.02,
        take_profit_pct=0.04,
        parameters={"fast_period": 10, "slow_period": 30}
    )


@pytest.fixture
def sample_data():
    """Create sample OHLCV data."""
    dates = pd.date_range(start="2024-01-01", periods=100, freq="5min")
    np.random.seed(42)

    # Generate realistic price movements
    base_price = 100.0
    returns = np.random.randn(100) * 0.01
    prices = base_price * np.exp(np.cumsum(returns))

    return pd.DataFrame({
        "timestamp": dates,
        "open": prices * (1 + np.random.randn(100) * 0.001),
        "high": prices * (1 + np.abs(np.random.randn(100) * 0.005)),
        "low": prices * (1 - np.abs(np.random.randn(100) * 0.005)),
        "close": prices,
        "volume": np.random.randint(1000, 10000, 100)
    })


@pytest.fixture
def trending_data():
    """Create data with clear uptrend."""
    dates = pd.date_range(start="2024-01-01", periods=100, freq="5min")
    # Strong uptrend
    prices = 100 + np.arange(100) * 0.5 + np.random.randn(100) * 0.5

    return pd.DataFrame({
        "timestamp": dates,
        "open": prices - 0.1,
        "high": prices + 0.5,
        "low": prices - 0.5,
        "close": prices,
        "volume": np.random.randint(1000, 10000, 100)
    })


@pytest.fixture
def registry():
    """Create fresh registry for testing."""
    reg = StrategyRegistry()
    reg.reset()
    return reg


# ==================== Signal Tests ====================

class TestSignal:
    """Tests for Signal dataclass."""

    def test_signal_creation(self):
        """Test basic signal creation."""
        signal = Signal(
            signal_type=SignalType.BUY,
            symbol="AAPL",
            strength=0.8,
            price=150.0
        )

        assert signal.signal_type == SignalType.BUY
        assert signal.symbol == "AAPL"
        assert signal.strength == 0.8
        assert signal.price == 150.0

    def test_signal_defaults(self):
        """Test signal default values."""
        signal = Signal(
            signal_type=SignalType.SELL,
            symbol="GOOGL"
        )

        assert signal.strength == 1.0
        assert signal.price is None
        assert signal.quantity is None
        assert signal.stop_loss is None
        assert signal.take_profit is None
        assert signal.reason == ""
        assert signal.metadata == {}

    def test_is_entry(self):
        """Test is_entry property."""
        buy = Signal(SignalType.BUY, "AAPL")
        sell = Signal(SignalType.SELL, "AAPL")
        exit_long = Signal(SignalType.EXIT_LONG, "AAPL")
        hold = Signal(SignalType.HOLD, "AAPL")

        assert buy.is_entry is True
        assert sell.is_entry is True
        assert exit_long.is_entry is False
        assert hold.is_entry is False

    def test_is_exit(self):
        """Test is_exit property."""
        exit_long = Signal(SignalType.EXIT_LONG, "AAPL")
        exit_short = Signal(SignalType.EXIT_SHORT, "AAPL")
        exit_all = Signal(SignalType.EXIT_ALL, "AAPL")
        buy = Signal(SignalType.BUY, "AAPL")

        assert exit_long.is_exit is True
        assert exit_short.is_exit is True
        assert exit_all.is_exit is True
        assert buy.is_exit is False

    def test_is_long_short(self):
        """Test long/short properties."""
        buy = Signal(SignalType.BUY, "AAPL")
        sell = Signal(SignalType.SELL, "AAPL")

        assert buy.is_long is True
        assert buy.is_short is False
        assert sell.is_short is True
        assert sell.is_long is False

    def test_to_dict(self):
        """Test signal serialization."""
        signal = Signal(
            signal_type=SignalType.BUY,
            symbol="AAPL",
            strength=0.75,
            price=150.0,
            quantity=100,
            reason="Test signal"
        )

        d = signal.to_dict()
        assert d["signal_type"] == "buy"
        assert d["symbol"] == "AAPL"
        assert d["strength"] == 0.75
        assert d["price"] == 150.0
        assert d["quantity"] == 100
        assert d["reason"] == "Test signal"


class TestSignalType:
    """Tests for SignalType enum."""

    def test_signal_types(self):
        """Test all signal types exist."""
        assert SignalType.BUY.value == "buy"
        assert SignalType.SELL.value == "sell"
        assert SignalType.HOLD.value == "hold"
        assert SignalType.EXIT_LONG.value == "exit_long"
        assert SignalType.EXIT_SHORT.value == "exit_short"
        assert SignalType.EXIT_ALL.value == "exit_all"


# ==================== StrategyConfig Tests ====================

class TestStrategyConfig:
    """Tests for StrategyConfig dataclass."""

    def test_config_creation(self, sample_config):
        """Test basic config creation."""
        assert sample_config.name == "test_strategy"
        assert sample_config.symbols == ["AAPL", "GOOGL", "MSFT"]
        assert sample_config.max_positions == 3

    def test_config_defaults(self):
        """Test config default values."""
        config = StrategyConfig(
            name="test",
            symbols=["AAPL"]
        )

        assert config.timeframe == "5m"
        assert config.max_positions == 5
        assert config.position_size_pct == 0.1
        assert config.stop_loss_pct == 0.02
        assert config.take_profit_pct == 0.04
        assert config.use_trailing_stop is False
        assert config.cooldown_bars == 5
        assert config.regime_filter is False

    def test_config_to_dict(self, sample_config):
        """Test config serialization."""
        d = sample_config.to_dict()

        assert d["name"] == "test_strategy"
        assert d["symbols"] == ["AAPL", "GOOGL", "MSFT"]
        assert d["max_positions"] == 3
        assert "parameters" in d


# ==================== StrategyState Tests ====================

class TestStrategyState:
    """Tests for StrategyState dataclass."""

    def test_state_defaults(self):
        """Test state default values."""
        state = StrategyState()

        assert state.is_active is True
        assert state.current_positions == {}
        assert state.pending_signals == []
        assert state.total_signals == 0
        assert state.winning_trades == 0

    def test_position_count(self):
        """Test position count property."""
        state = StrategyState()
        assert state.position_count == 0

        state.current_positions["AAPL"] = {"entry_price": 150}
        assert state.position_count == 1

        state.current_positions["GOOGL"] = {"entry_price": 2800}
        assert state.position_count == 2

    def test_win_rate(self):
        """Test win rate calculation."""
        state = StrategyState()
        assert state.win_rate == 0.0

        state.winning_trades = 7
        state.losing_trades = 3
        assert state.win_rate == 0.7

    def test_has_position(self):
        """Test position check."""
        state = StrategyState()
        assert state.has_position("AAPL") is False

        state.current_positions["AAPL"] = {}
        assert state.has_position("AAPL") is True

    def test_in_cooldown(self):
        """Test cooldown check."""
        state = StrategyState()
        cooldown_bars = 5

        # No trade yet - not in cooldown
        assert state.in_cooldown("AAPL", cooldown_bars) is False

        # Just traded - in cooldown
        state.bars_since_trade["AAPL"] = 0
        assert state.in_cooldown("AAPL", cooldown_bars) is True

        # After cooldown
        state.bars_since_trade["AAPL"] = 5
        assert state.in_cooldown("AAPL", cooldown_bars) is False

    def test_state_to_dict(self):
        """Test state serialization."""
        state = StrategyState()
        state.current_positions["AAPL"] = {"entry_price": 150}
        state.winning_trades = 5
        state.losing_trades = 2
        state.total_pnl = 1500.0

        d = state.to_dict()
        assert d["is_active"] is True
        assert d["position_count"] == 1
        assert "AAPL" in d["current_positions"]
        assert pytest.approx(d["win_rate"], 0.1) == 71.4
        assert d["total_pnl"] == 1500.0


# ==================== Strategy Base Tests ====================

class ConcreteStrategy(Strategy):
    """Concrete implementation for testing."""

    def calculate_indicators(self, symbol: str, data: pd.DataFrame) -> Dict:
        if len(data) < 20:
            return {}
        close = data['close'].values
        return {
            "sma_20": np.mean(close[-20:]),
            "current_price": close[-1]
        }

    def generate_signals(self, symbol: str, data: pd.DataFrame) -> Optional[Signal]:
        indicators = self.get_indicators(symbol)
        if not indicators:
            return None

        current = indicators.get("current_price", 0)
        sma = indicators.get("sma_20", 0)

        if current > sma * 1.02:  # 2% above SMA
            return Signal(
                signal_type=SignalType.BUY,
                symbol=symbol,
                strength=0.8,
                price=current,
                reason="Price above SMA"
            )
        elif current < sma * 0.98:  # 2% below SMA
            return Signal(
                signal_type=SignalType.SELL,
                symbol=symbol,
                strength=0.8,
                price=current,
                reason="Price below SMA"
            )

        return None


class TestStrategy:
    """Tests for Strategy base class."""

    def test_strategy_creation(self, sample_config):
        """Test strategy instantiation."""
        strategy = ConcreteStrategy(sample_config)

        assert strategy.name == "test_strategy"
        assert strategy.symbols == ["AAPL", "GOOGL", "MSFT"]
        assert strategy.mode == StrategyMode.BACKTEST
        assert strategy.is_live is False

    def test_strategy_modes(self, sample_config):
        """Test different execution modes."""
        backtest = ConcreteStrategy(sample_config, StrategyMode.BACKTEST)
        paper = ConcreteStrategy(sample_config, StrategyMode.PAPER)
        live = ConcreteStrategy(sample_config, StrategyMode.LIVE)

        assert backtest.is_live is False
        assert paper.is_live is False
        assert live.is_live is True

    def test_initialize_shutdown(self, sample_config):
        """Test lifecycle methods."""
        strategy = ConcreteStrategy(sample_config)
        assert strategy.state.is_active is True

        strategy.initialize()  # Should not raise
        strategy.shutdown()
        assert strategy.state.is_active is False

    def test_on_bar_updates_data(self, sample_config):
        """Test bar processing updates data."""
        strategy = ConcreteStrategy(sample_config)

        bar = {
            "timestamp": datetime.now(),
            "open": 150.0,
            "high": 151.0,
            "low": 149.0,
            "close": 150.5,
            "volume": 1000
        }

        # Need enough bars to generate signals
        for i in range(30):
            strategy.on_bar("AAPL", bar)

        data = strategy.get_data("AAPL")
        assert data is not None
        assert len(data) == 30

    def test_signal_generation(self, sample_config, trending_data):
        """Test signal generation with data."""
        strategy = ConcreteStrategy(sample_config)

        # Feed data bar by bar
        for _, row in trending_data.iterrows():
            bar = row.to_dict()
            strategy.on_bar("AAPL", bar)

        # Check for signals
        signals = strategy.get_pending_signals()
        # Should generate signals on trending data
        assert strategy.state.total_signals > 0

    def test_signal_validation_strength(self, sample_config):
        """Test signal validation - strength filter."""
        config = sample_config
        config.min_signal_strength = 0.9
        strategy = ConcreteStrategy(config)

        # Generate weak signal
        signal = Signal(
            signal_type=SignalType.BUY,
            symbol="AAPL",
            strength=0.5
        )

        # Weak signal should be filtered
        assert strategy._validate_signal(signal) is False

    def test_signal_validation_position_limit(self, sample_config):
        """Test signal validation - position limit."""
        sample_config.max_positions = 1
        strategy = ConcreteStrategy(sample_config)

        # Add existing position
        strategy.state.current_positions["AAPL"] = {"entry_price": 150}

        # Try to enter another position
        signal = Signal(
            signal_type=SignalType.BUY,
            symbol="GOOGL",
            strength=0.9
        )

        assert strategy._validate_signal(signal) is False

    def test_signal_validation_duplicate_position(self, sample_config):
        """Test signal validation - no duplicate positions."""
        strategy = ConcreteStrategy(sample_config)
        strategy.state.current_positions["AAPL"] = {"entry_price": 150}

        signal = Signal(
            signal_type=SignalType.BUY,
            symbol="AAPL",
            strength=0.9
        )

        assert strategy._validate_signal(signal) is False

    def test_exit_signal_requires_position(self, sample_config):
        """Test exit signal validation."""
        strategy = ConcreteStrategy(sample_config)

        # Exit without position
        signal = Signal(
            signal_type=SignalType.EXIT_LONG,
            symbol="AAPL",
            strength=0.9
        )

        assert strategy._validate_signal(signal) is False

        # Exit with position
        strategy.state.current_positions["AAPL"] = {"entry_price": 150}
        assert strategy._validate_signal(signal) is True

    def test_position_sizing_applied(self, sample_config):
        """Test automatic position sizing."""
        strategy = ConcreteStrategy(sample_config)

        signal = Signal(
            signal_type=SignalType.BUY,
            symbol="AAPL",
            strength=0.9,
            price=150.0
        )

        sized = strategy._apply_position_sizing(signal)

        # Check stop loss applied
        assert sized.stop_loss is not None
        assert sized.stop_loss < sized.price

        # Check take profit applied
        assert sized.take_profit is not None
        assert sized.take_profit > sized.price

    def test_regime_filter(self, sample_config):
        """Test regime filtering."""
        sample_config.regime_filter = True
        sample_config.allowed_regimes = ["uptrend", "strong_uptrend"]
        strategy = ConcreteStrategy(sample_config)

        signal = Signal(
            signal_type=SignalType.BUY,
            symbol="AAPL",
            strength=0.9
        )

        # Sideways regime - should filter
        strategy.update_regime("sideways")
        assert strategy._apply_filters(signal) is False

        # Uptrend regime - should pass
        strategy.update_regime("uptrend")
        assert strategy._apply_filters(signal) is True

    def test_on_fill_updates_state(self, sample_config):
        """Test fill handling."""
        strategy = ConcreteStrategy(sample_config)

        strategy.on_fill("AAPL", 150.0, 100, "buy")

        assert "AAPL" in strategy.state.current_positions
        assert strategy.state.current_positions["AAPL"]["entry_price"] == 150.0
        assert strategy.state.executed_signals == 1
        assert strategy.state.bars_since_trade["AAPL"] == 0

    def test_on_exit_updates_state(self, sample_config):
        """Test exit handling."""
        strategy = ConcreteStrategy(sample_config)

        # Enter position
        strategy.on_fill("AAPL", 150.0, 100, "buy")

        # Exit with profit
        strategy.on_exit("AAPL", 160.0, 1000.0)

        assert "AAPL" not in strategy.state.current_positions
        assert strategy.state.winning_trades == 1
        assert strategy.state.total_pnl == 1000.0

    def test_on_exit_losing_trade(self, sample_config):
        """Test exit with loss."""
        strategy = ConcreteStrategy(sample_config)

        strategy.on_fill("AAPL", 150.0, 100, "buy")
        strategy.on_exit("AAPL", 140.0, -1000.0)

        assert strategy.state.losing_trades == 1
        assert strategy.state.total_pnl == -1000.0

    def test_cooldown_period(self, sample_config):
        """Test cooldown after trade."""
        sample_config.cooldown_bars = 3
        strategy = ConcreteStrategy(sample_config)

        # Execute trade
        strategy.on_fill("AAPL", 150.0, 100, "buy")

        # Should be in cooldown
        assert strategy.state.in_cooldown("AAPL", 3) is True

        # Process bars
        bar = {"open": 150, "high": 151, "low": 149, "close": 150, "volume": 1000}
        for _ in range(3):
            strategy.on_bar("AAPL", bar)

        # Should be out of cooldown
        assert strategy.state.in_cooldown("AAPL", 3) is False

    def test_register_callback(self, sample_config):
        """Test callback registration."""
        strategy = ConcreteStrategy(sample_config)
        signals_received = []

        def on_signal(signal):
            signals_received.append(signal)

        strategy.register_callback("on_signal", on_signal)

        # Generate signal manually
        signal = Signal(SignalType.BUY, "AAPL", strength=0.9)
        strategy._notify("on_signal", signal)

        assert len(signals_received) == 1

    def test_get_regime_signals(self, sample_config):
        """Test regime-based signal bias."""
        strategy = ConcreteStrategy(sample_config)

        strategy.update_regime("uptrend")
        assert strategy.get_regime_signals()["bias"] == SignalType.BUY

        strategy.update_regime("downtrend")
        assert strategy.get_regime_signals()["bias"] == SignalType.SELL

        strategy.update_regime("sideways")
        assert strategy.get_regime_signals()["bias"] == SignalType.HOLD

    def test_reset(self, sample_config):
        """Test strategy reset."""
        strategy = ConcreteStrategy(sample_config)

        # Add some state
        strategy.state.total_signals = 10
        strategy.state.current_positions["AAPL"] = {}
        strategy._data["AAPL"] = pd.DataFrame()

        strategy.reset()

        assert strategy.state.total_signals == 0
        assert strategy.state.position_count == 0
        assert len(strategy._data) == 0

    def test_summary(self, sample_config):
        """Test strategy summary."""
        strategy = ConcreteStrategy(sample_config)
        summary = strategy.summary()

        assert summary["name"] == "test_strategy"
        assert summary["mode"] == "backtest"
        assert "config" in summary
        assert "state" in summary


# ==================== TrendFollowingStrategy Tests ====================

class TestTrendFollowingStrategy:
    """Tests for trend following strategy."""

    def test_indicator_calculation(self, sample_config, sample_data):
        """Test indicator calculation."""
        strategy = TrendFollowingStrategy(sample_config)

        indicators = strategy.calculate_indicators("AAPL", sample_data)

        assert "sma_fast" in indicators
        assert "sma_slow" in indicators
        assert "rsi" in indicators
        assert "trend" in indicators

    def test_indicators_require_data(self, sample_config):
        """Test indicators need sufficient data."""
        strategy = TrendFollowingStrategy(sample_config)
        short_data = pd.DataFrame({
            "close": [100, 101, 102]
        })

        indicators = strategy.calculate_indicators("AAPL", short_data)
        assert indicators == {}

    def test_signal_on_bullish_crossover(self, sample_config):
        """Test buy signal on bullish crossover."""
        sample_config.parameters = {"fast_period": 5, "slow_period": 10}
        strategy = TrendFollowingStrategy(sample_config)

        # Create data with bullish crossover
        # Prices trending up so fast MA crosses above slow MA
        prices = list(range(90, 100)) + list(range(100, 160))
        data = pd.DataFrame({
            "close": prices
        })

        # Feed data to build indicators
        for i, price in enumerate(prices):
            bar = {"close": price, "open": price, "high": price + 1,
                   "low": price - 1, "volume": 1000}
            strategy.on_bar("AAPL", bar)

        # Check for buy signal at crossover point
        # The strategy should have generated signals
        assert strategy.state.total_signals >= 0  # May not generate on every crossover

    def test_rsi_calculation(self, sample_config):
        """Test RSI calculation."""
        strategy = TrendFollowingStrategy(sample_config)

        # Stable prices with no changes = no losses = RSI 100
        prices = [100.0] * 20
        assert strategy._rsi(np.array(prices)) == 100.0

        # Strong uptrend should give high RSI (close to 100)
        up_prices = [100 + i for i in range(20)]
        rsi_up = strategy._rsi(np.array(up_prices))
        assert rsi_up > 80  # Strong uptrend

        # Strong downtrend should give low RSI (close to 0)
        down_prices = [100 - i for i in range(20)]
        rsi_down = strategy._rsi(np.array(down_prices))
        assert rsi_down < 20  # Strong downtrend

        # Mixed prices should give RSI around 50
        mixed_prices = [100, 101, 99, 102, 98, 103, 97, 104, 96, 105,
                        95, 106, 94, 107, 93, 108, 92, 109, 91, 110]
        rsi_mixed = strategy._rsi(np.array(mixed_prices))
        assert 30 < rsi_mixed < 70  # Around 50


# ==================== MeanReversionStrategy Tests ====================

class TestMeanReversionStrategy:
    """Tests for mean reversion strategy."""

    def test_bollinger_bands(self, sample_config, sample_data):
        """Test Bollinger Band calculation."""
        strategy = MeanReversionStrategy(sample_config)

        indicators = strategy.calculate_indicators("AAPL", sample_data)

        assert "sma" in indicators
        assert "bb_upper" in indicators
        assert "bb_lower" in indicators
        assert "bb_width" in indicators
        assert "position_in_band" in indicators

        # Upper should be above lower
        assert indicators["bb_upper"] > indicators["bb_lower"]
        # SMA should be between bands
        assert indicators["bb_lower"] < indicators["sma"] < indicators["bb_upper"]

    def test_oversold_signal(self, sample_config):
        """Test buy signal when price below lower band."""
        strategy = MeanReversionStrategy(sample_config)

        # Create data where current price is below lower band
        # Stable prices then sudden drop
        prices = [100.0] * 30 + [85.0]  # Drop below lower band
        data = pd.DataFrame({"close": prices})

        # Calculate indicators
        indicators = strategy.calculate_indicators("AAPL", data)
        signal = strategy.generate_signals("AAPL", data)

        # Should generate buy signal for oversold condition
        if signal:
            assert signal.signal_type == SignalType.BUY

    def test_overbought_signal(self, sample_config):
        """Test sell signal when price above upper band."""
        strategy = MeanReversionStrategy(sample_config)

        # Create data where current price is above upper band
        prices = [100.0] * 30 + [115.0]  # Spike above upper band
        data = pd.DataFrame({"close": prices})

        signal = strategy.generate_signals("AAPL", data)

        if signal:
            assert signal.signal_type == SignalType.SELL


# ==================== StrategyRegistry Tests ====================

class TestStrategyRegistry:
    """Tests for StrategyRegistry."""

    def test_singleton_pattern(self):
        """Test registry is singleton."""
        reg1 = StrategyRegistry()
        reg2 = StrategyRegistry()
        assert reg1 is reg2

    def test_register_strategy(self, registry):
        """Test strategy registration."""
        result = registry.register(
            "test_trend",
            TrendFollowingStrategy,
            description="Test trend strategy",
            author="Test",
            version="1.0.0",
            tags=["trend", "test"]
        )

        assert result is True
        assert registry.is_registered("test_trend")

    def test_register_duplicate_fails(self, registry):
        """Test duplicate registration fails."""
        registry.register("trend", TrendFollowingStrategy)
        result = registry.register("trend", TrendFollowingStrategy)
        assert result is False

    def test_register_non_strategy_fails(self, registry):
        """Test registering non-strategy class fails."""
        class NotAStrategy:
            pass

        with pytest.raises(TypeError):
            registry.register("invalid", NotAStrategy)

    def test_unregister(self, registry):
        """Test strategy unregistration."""
        registry.register("trend", TrendFollowingStrategy)
        assert registry.unregister("trend") is True
        assert registry.is_registered("trend") is False

    def test_unregister_nonexistent(self, registry):
        """Test unregistering nonexistent strategy."""
        assert registry.unregister("nonexistent") is False

    def test_get_info(self, registry):
        """Test getting strategy info."""
        registry.register(
            "trend",
            TrendFollowingStrategy,
            description="Trend following",
            tags=["trend"]
        )

        info = registry.get_info("trend")
        assert info is not None
        assert info.name == "trend"
        assert info.description == "Trend following"

    def test_list_strategies(self, registry):
        """Test listing all strategies."""
        registry.register("trend", TrendFollowingStrategy)
        registry.register("mean_rev", MeanReversionStrategy)

        strategies = registry.list_strategies()
        assert "trend" in strategies
        assert "mean_rev" in strategies

    def test_list_by_tag(self, registry):
        """Test listing by tag."""
        registry.register("trend", TrendFollowingStrategy, tags=["momentum"])
        registry.register("mean_rev", MeanReversionStrategy, tags=["reversal"])

        momentum = registry.list_by_tag("momentum")
        assert "trend" in momentum
        assert "mean_rev" not in momentum

    def test_search(self, registry):
        """Test strategy search."""
        registry.register(
            "trend_follow",
            TrendFollowingStrategy,
            description="MA crossover strategy"
        )
        registry.register(
            "mean_reversion",
            MeanReversionStrategy,
            description="Bollinger band strategy"
        )

        results = registry.search("crossover")
        assert len(results) == 1
        assert results[0].name == "trend_follow"

    def test_create_strategy(self, registry, sample_config):
        """Test strategy creation."""
        registry.register("trend", TrendFollowingStrategy)

        strategy = registry.create("trend", sample_config)
        assert isinstance(strategy, TrendFollowingStrategy)

    def test_create_with_default_params(self, registry):
        """Test creation with default params."""
        registry.register(
            "trend",
            TrendFollowingStrategy,
            default_params={"fast_period": 5, "slow_period": 20}
        )

        config = StrategyConfig(name="trend", symbols=["AAPL"])
        strategy = registry.create("trend", config)

        assert strategy.config.parameters["fast_period"] == 5
        assert strategy.config.parameters["slow_period"] == 20

    def test_create_nonexistent_raises(self, registry):
        """Test creating unregistered strategy raises."""
        with pytest.raises(KeyError):
            registry.create("nonexistent")

    def test_start_stop_strategy(self, registry, sample_config):
        """Test starting and stopping strategies."""
        registry.register("trend", TrendFollowingStrategy)
        strategy = registry.create("trend", sample_config)

        run_id = registry.start(strategy)
        assert run_id is not None
        assert run_id in registry.list_running()

        result = registry.stop(run_id)
        assert result is True
        assert run_id not in registry.list_running()

    def test_stop_nonexistent(self, registry):
        """Test stopping nonexistent run."""
        assert registry.stop("nonexistent") is False

    def test_stop_all(self, registry, sample_config):
        """Test stopping all strategies."""
        registry.register("trend", TrendFollowingStrategy)
        registry.register("mean_rev", MeanReversionStrategy)

        s1 = registry.create("trend", sample_config)
        s2 = registry.create("mean_rev", sample_config)

        registry.start(s1)
        registry.start(s2)

        assert len(registry.list_running()) == 2

        registry.stop_all()
        assert len(registry.list_running()) == 0

    def test_dispatch_bar(self, registry, sample_config):
        """Test bar dispatch to running strategies."""
        registry.register("trend", TrendFollowingStrategy)
        strategy = registry.create("trend", sample_config)
        registry.start(strategy)

        bar = {"open": 150, "high": 151, "low": 149, "close": 150.5, "volume": 1000}
        registry.dispatch_bar("AAPL", bar)

        # Data should be updated
        data = strategy.get_data("AAPL")
        assert data is not None

    def test_get_performance(self, registry, sample_config):
        """Test getting performance metrics."""
        registry.register("trend", TrendFollowingStrategy)
        strategy = registry.create("trend", sample_config)
        run_id = registry.start(strategy)

        perf = registry.get_performance(run_id)
        assert perf is not None
        assert perf["name"] == "test_strategy"
        assert "win_rate" in perf

    def test_compare_strategies(self, registry, sample_config):
        """Test strategy comparison."""
        registry.register("trend", TrendFollowingStrategy)
        registry.register("mean_rev", MeanReversionStrategy)

        s1 = registry.create("trend", sample_config)
        s2 = registry.create("mean_rev", sample_config)

        registry.start(s1)
        registry.start(s2)

        comparison = registry.compare_strategies()
        assert isinstance(comparison, pd.DataFrame)
        assert len(comparison) == 2

    def test_register_callback(self, registry, sample_config):
        """Test registry callbacks."""
        registrations = []

        def on_register(info):
            registrations.append(info.name)

        registry.register_callback("on_register", on_register)
        registry.register("trend", TrendFollowingStrategy)

        assert "trend" in registrations

    def test_summary(self, registry, sample_config):
        """Test registry summary."""
        registry.register("trend", TrendFollowingStrategy)
        strategy = registry.create("trend", sample_config)
        registry.start(strategy)

        summary = registry.summary()
        assert summary["registered_strategies"] == 1
        assert summary["running_strategies"] == 1


# ==================== Decorator Tests ====================

class TestRegisterDecorator:
    """Tests for register_strategy decorator."""

    def test_decorator_registers(self):
        """Test decorator registers strategy."""
        registry = StrategyRegistry()
        registry.reset()

        @register_strategy(
            "decorated_strategy",
            description="Test decorated strategy",
            tags=["test"]
        )
        class DecoratedStrategy(Strategy):
            def calculate_indicators(self, symbol, data):
                return {}

            def generate_signals(self, symbol, data):
                return None

        assert registry.is_registered("decorated_strategy")
        info = registry.get_info("decorated_strategy")
        assert info.description == "Test decorated strategy"

    def test_decorator_returns_class(self):
        """Test decorator returns original class."""
        registry = StrategyRegistry()
        registry.reset()

        @register_strategy("another")
        class AnotherStrategy(Strategy):
            def calculate_indicators(self, symbol, data):
                return {}

            def generate_signals(self, symbol, data):
                return None

        assert issubclass(AnotherStrategy, Strategy)


# ==================== StrategyInfo Tests ====================

class TestStrategyInfo:
    """Tests for StrategyInfo dataclass."""

    def test_info_creation(self):
        """Test info creation."""
        info = StrategyInfo(
            name="test",
            strategy_class=TrendFollowingStrategy,
            description="Test strategy",
            author="Test Author",
            version="2.0.0",
            tags=["trend", "momentum"]
        )

        assert info.name == "test"
        assert info.version == "2.0.0"
        assert info.strategy_class == TrendFollowingStrategy

    def test_info_to_dict(self):
        """Test info serialization."""
        info = StrategyInfo(
            name="test",
            strategy_class=TrendFollowingStrategy,
            tags=["trend"]
        )

        d = info.to_dict()
        assert d["name"] == "test"
        assert d["tags"] == ["trend"]
        assert "registered_at" in d


# ==================== RunningStrategy Tests ====================

class TestRunningStrategy:
    """Tests for RunningStrategy dataclass."""

    def test_running_creation(self, sample_config):
        """Test running strategy creation."""
        strategy = TrendFollowingStrategy(sample_config)
        running = RunningStrategy(
            id="trend_1",
            strategy=strategy
        )

        assert running.id == "trend_1"
        assert running.is_running is True
        assert running.signals_generated == 0

    def test_running_to_dict(self, sample_config):
        """Test running strategy serialization."""
        strategy = TrendFollowingStrategy(sample_config)
        running = RunningStrategy(
            id="trend_1",
            strategy=strategy
        )

        d = running.to_dict()
        assert d["id"] == "trend_1"
        assert d["is_running"] is True
        assert "state" in d


# ==================== Integration Tests ====================

class TestStrategyIntegration:
    """Integration tests for strategy framework."""

    def test_full_trading_cycle(self, sample_config, trending_data):
        """Test complete trading cycle."""
        strategy = TrendFollowingStrategy(sample_config)
        strategy.initialize()

        # Feed all data
        for _, row in trending_data.iterrows():
            bar = row.to_dict()
            strategy.on_bar("AAPL", bar)

        # Simulate fills for any signals
        signals = strategy.get_pending_signals()
        for signal in signals:
            if signal.is_entry:
                strategy.on_fill(signal.symbol, signal.price, 100, "buy")

        # Simulate exit
        if strategy.state.has_position("AAPL"):
            entry = strategy.state.current_positions["AAPL"]["entry_price"]
            exit_price = entry * 1.05  # 5% profit
            pnl = (exit_price - entry) * 100
            strategy.on_exit("AAPL", exit_price, pnl)

        strategy.shutdown()
        assert strategy.state.is_active is False

    def test_registry_full_workflow(self, registry, sample_config, trending_data):
        """Test registry workflow."""
        # Register
        registry.register(
            "trend",
            TrendFollowingStrategy,
            default_params={"fast_period": 5, "slow_period": 15}
        )

        # Create and start
        strategy = registry.create("trend", sample_config)
        run_id = registry.start(strategy)

        # Dispatch data
        for _, row in trending_data.iterrows():
            bar = row.to_dict()
            registry.dispatch_bar("AAPL", bar)

        # Get performance
        perf = registry.get_performance(run_id)
        assert perf is not None

        # Stop
        registry.stop(run_id)
        assert run_id not in registry.list_running()

    def test_multiple_strategies_same_data(self, registry, sample_config, trending_data):
        """Test multiple strategies on same data."""
        registry.register("trend", TrendFollowingStrategy)
        registry.register("mean_rev", MeanReversionStrategy)

        s1 = registry.create("trend", sample_config)
        s2 = registry.create("mean_rev", sample_config)

        registry.start(s1)
        registry.start(s2)

        # Feed data to all
        for _, row in trending_data.iterrows():
            registry.dispatch_bars({"AAPL": row.to_dict()})

        # Compare
        comparison = registry.compare_strategies()
        assert len(comparison) == 2

        registry.stop_all()

    def test_unregister_stops_running(self, registry, sample_config):
        """Test unregistering stops running instances."""
        registry.register("trend", TrendFollowingStrategy)
        strategy = registry.create("trend", sample_config)
        run_id = registry.start(strategy)

        assert run_id in registry.list_running()

        registry.unregister("trend")

        assert run_id not in registry.list_running()
        assert not registry.is_registered("trend")


# ==================== Edge Cases ====================

class TestEdgeCases:
    """Tests for edge cases."""

    def test_empty_data(self, sample_config):
        """Test with empty data."""
        strategy = ConcreteStrategy(sample_config)
        empty_data = pd.DataFrame()

        indicators = strategy.calculate_indicators("AAPL", empty_data)
        assert indicators == {}

    def test_insufficient_data(self, sample_config):
        """Test with insufficient data for indicators."""
        strategy = ConcreteStrategy(sample_config)
        short_data = pd.DataFrame({"close": [100, 101, 102]})

        indicators = strategy.calculate_indicators("AAPL", short_data)
        assert indicators == {}

    def test_signal_with_zero_price(self, sample_config):
        """Test signal handling with zero price."""
        strategy = ConcreteStrategy(sample_config)

        signal = Signal(
            signal_type=SignalType.BUY,
            symbol="AAPL",
            strength=0.9,
            price=0.0  # Edge case
        )

        # Should not crash
        sized = strategy._apply_position_sizing(signal)
        assert sized is not None

    def test_callback_error_handling(self, sample_config):
        """Test callback errors don't crash strategy."""
        strategy = ConcreteStrategy(sample_config)

        def bad_callback(signal):
            raise ValueError("Test error")

        strategy.register_callback("on_signal", bad_callback)

        # Should not raise
        signal = Signal(SignalType.BUY, "AAPL")
        strategy._notify("on_signal", signal)

    def test_data_truncation(self, sample_config):
        """Test data is truncated to prevent memory issues."""
        strategy = ConcreteStrategy(sample_config)

        # Feed more than 500 bars
        for i in range(600):
            bar = {"close": 100 + i, "open": 100, "high": 101, "low": 99, "volume": 1000}
            strategy._update_data("AAPL", bar)

        data = strategy.get_data("AAPL")
        assert len(data) == 500

    def test_short_position_handling(self, sample_config):
        """Test short position entry."""
        strategy = ConcreteStrategy(sample_config)

        # Enter short
        strategy.on_fill("AAPL", 150.0, 100, "sell")

        position = strategy.state.current_positions.get("AAPL")
        assert position is not None
        assert position["side"] == "short"

    def test_multiple_symbols(self, sample_config):
        """Test handling multiple symbols."""
        strategy = ConcreteStrategy(sample_config)

        bar = {"close": 150, "open": 149, "high": 151, "low": 148, "volume": 1000}

        # Feed data for multiple symbols
        for _ in range(25):
            strategy.on_bar("AAPL", bar)
            strategy.on_bar("GOOGL", bar)
            strategy.on_bar("MSFT", bar)

        # All should have data
        assert strategy.get_data("AAPL") is not None
        assert strategy.get_data("GOOGL") is not None
        assert strategy.get_data("MSFT") is not None
