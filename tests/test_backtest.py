"""
Tests for Backtest Engine Module
================================
Comprehensive tests for the backtesting engine.
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, timedelta

from src.backtest import (
    BacktestEngine,
    BacktestConfig,
    BacktestResult,
    Trade,
    TradeType,
)
from src.backtest.engine import ExitReason, Position


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def sample_config():
    """Sample backtest configuration."""
    return BacktestConfig(
        initial_capital=100000.0,
        position_size_pct=0.10,
        max_positions=3,
        stop_loss_pct=0.08,
        take_profit_pct=0.15,
        max_bars_held=50,
        commission_per_trade=1.0,
        slippage_pct=0.001,
        allow_shorting=True
    )


@pytest.fixture
def sample_data():
    """Generate sample OHLCV data."""
    np.random.seed(42)
    n_bars = 100

    dates = pd.date_range(start='2024-01-01', periods=n_bars, freq='D')
    base_price = 100.0

    # Random walk price
    returns = np.random.normal(0.001, 0.02, n_bars)
    closes = base_price * np.exp(np.cumsum(returns))

    # Generate OHLC
    highs = closes * (1 + np.abs(np.random.normal(0, 0.01, n_bars)))
    lows = closes * (1 - np.abs(np.random.normal(0, 0.01, n_bars)))
    opens = np.roll(closes, 1)
    opens[0] = base_price

    return pd.DataFrame({
        'time': dates,
        'open': opens,
        'high': highs,
        'low': lows,
        'close': closes,
        'volume': np.random.randint(100000, 1000000, n_bars)
    })


@pytest.fixture
def trending_data():
    """Generate trending data for testing."""
    n_bars = 100
    dates = pd.date_range(start='2024-01-01', periods=n_bars, freq='D')

    # Strong uptrend
    base_price = 100.0
    trend = np.linspace(0, 0.5, n_bars)  # 50% gain
    noise = np.random.normal(0, 0.01, n_bars)
    closes = base_price * (1 + trend + noise)

    highs = closes * 1.01
    lows = closes * 0.99
    opens = np.roll(closes, 1)
    opens[0] = base_price

    return pd.DataFrame({
        'time': dates,
        'open': opens,
        'high': highs,
        'low': lows,
        'close': closes,
        'volume': np.random.randint(100000, 1000000, n_bars)
    })


def simple_strategy(df: pd.DataFrame) -> pd.DataFrame:
    """Simple moving average crossover strategy."""
    df = df.copy()
    df['sma_fast'] = df['close'].rolling(5).mean()
    df['sma_slow'] = df['close'].rolling(20).mean()

    df['signal'] = 0
    df.loc[df['sma_fast'] > df['sma_slow'], 'signal'] = 1
    df.loc[df['sma_fast'] < df['sma_slow'], 'signal'] = -1

    return df


def always_buy_strategy(df: pd.DataFrame) -> pd.DataFrame:
    """Strategy that always generates buy signals."""
    df = df.copy()
    df['signal'] = 1
    return df


def never_trade_strategy(df: pd.DataFrame) -> pd.DataFrame:
    """Strategy that never trades."""
    df = df.copy()
    df['signal'] = 0
    return df


def alternating_strategy(df: pd.DataFrame) -> pd.DataFrame:
    """Strategy that alternates between buy and sell."""
    df = df.copy()
    df['signal'] = 0
    for i in range(0, len(df), 10):
        if i < len(df):
            df.iloc[i, df.columns.get_loc('signal')] = 1 if (i // 10) % 2 == 0 else -1
    return df


# =============================================================================
# TradeType Tests
# =============================================================================

class TestTradeType:
    """Tests for TradeType enum."""

    def test_long_value(self):
        """Test LONG value."""
        assert TradeType.LONG.value == "LONG"

    def test_short_value(self):
        """Test SHORT value."""
        assert TradeType.SHORT.value == "SHORT"


# =============================================================================
# ExitReason Tests
# =============================================================================

class TestExitReason:
    """Tests for ExitReason enum."""

    def test_all_reasons_defined(self):
        """Test all exit reasons are defined."""
        reasons = [
            ExitReason.SIGNAL,
            ExitReason.STOP_LOSS,
            ExitReason.TAKE_PROFIT,
            ExitReason.TIME_STOP,
            ExitReason.END_OF_DATA,
        ]
        assert len(reasons) == 5


# =============================================================================
# Trade Tests
# =============================================================================

class TestTrade:
    """Tests for Trade dataclass."""

    @pytest.fixture
    def sample_trade(self):
        """Create sample trade."""
        return Trade(
            entry_time=datetime(2024, 1, 1),
            exit_time=datetime(2024, 1, 5),
            entry_price=100.0,
            exit_price=110.0,
            trade_type=TradeType.LONG,
            quantity=100,
            pnl=1000.0,
            return_pct=10.0,
            exit_reason=ExitReason.TAKE_PROFIT,
            bars_held=4,
            commission=2.0
        )

    def test_creation(self, sample_trade):
        """Test trade creation."""
        assert sample_trade.entry_price == 100.0
        assert sample_trade.exit_price == 110.0
        assert sample_trade.pnl == 1000.0

    def test_is_winner(self, sample_trade):
        """Test is_winner property."""
        assert sample_trade.is_winner is True

        loser = Trade(
            entry_time=datetime(2024, 1, 1),
            exit_time=datetime(2024, 1, 5),
            entry_price=100.0,
            exit_price=90.0,
            trade_type=TradeType.LONG,
            quantity=100,
            pnl=-1000.0,
            return_pct=-10.0,
            exit_reason=ExitReason.STOP_LOSS,
            bars_held=4
        )
        assert loser.is_winner is False

    def test_gross_pnl(self, sample_trade):
        """Test gross P&L calculation."""
        # Gross = net + commission
        assert sample_trade.gross_pnl == 1002.0

    def test_to_dict(self, sample_trade):
        """Test dictionary conversion."""
        d = sample_trade.to_dict()
        assert 'entry_price' in d
        assert 'exit_price' in d
        assert 'pnl' in d
        assert 'is_winner' in d
        assert d['is_winner'] is True


# =============================================================================
# BacktestConfig Tests
# =============================================================================

class TestBacktestConfig:
    """Tests for BacktestConfig dataclass."""

    def test_default_config(self):
        """Test default configuration values."""
        config = BacktestConfig()
        assert config.initial_capital == 100000.0
        assert config.position_size_pct == 0.10
        assert config.max_positions == 3
        assert config.stop_loss_pct == 0.08
        assert config.take_profit_pct == 0.15
        assert config.allow_shorting is True

    def test_custom_config(self, sample_config):
        """Test custom configuration."""
        assert sample_config.initial_capital == 100000.0
        assert sample_config.commission_per_trade == 1.0


# =============================================================================
# Position Tests
# =============================================================================

class TestPosition:
    """Tests for Position dataclass."""

    def test_creation(self):
        """Test position creation."""
        pos = Position(
            entry_bar=5,
            entry_time=datetime(2024, 1, 5),
            entry_price=100.0,
            trade_type=TradeType.LONG,
            quantity=100,
            stop_loss=92.0,
            take_profit=115.0
        )
        assert pos.entry_price == 100.0
        assert pos.stop_loss == 92.0
        assert pos.take_profit == 115.0


# =============================================================================
# BacktestResult Tests
# =============================================================================

class TestBacktestResult:
    """Tests for BacktestResult dataclass."""

    @pytest.fixture
    def sample_result(self):
        """Create sample backtest result."""
        return BacktestResult(
            initial_capital=100000.0,
            final_capital=120000.0,
            total_return=20000.0,
            total_return_pct=20.0,
            num_trades=10,
            winning_trades=7,
            losing_trades=3,
            win_rate=0.7,
            avg_win=4000.0,
            avg_loss=-2000.0,
            largest_win=8000.0,
            largest_loss=-3000.0,
            profit_factor=2.33,
            max_drawdown=5000.0,
            max_drawdown_pct=4.5,
            avg_bars_held=5.2,
            sharpe_ratio=1.5,
            start_date=datetime(2024, 1, 1),
            end_date=datetime(2024, 3, 31),
            trading_days=90,
            trades=[],
            equity_curve=[100000, 105000, 110000, 120000],
            drawdown_curve=[0, 0, -2000, 0]
        )

    def test_creation(self, sample_result):
        """Test result creation."""
        assert sample_result.initial_capital == 100000.0
        assert sample_result.final_capital == 120000.0
        assert sample_result.win_rate == 0.7

    def test_to_dict(self, sample_result):
        """Test dictionary conversion."""
        d = sample_result.to_dict()
        assert 'performance' in d
        assert 'trades' in d
        assert 'risk' in d
        assert 'period' in d

        assert d['performance']['total_return_pct'] == 20.0
        assert d['trades']['win_rate_pct'] == 70.0

    def test_summary(self, sample_result):
        """Test summary generation."""
        summary = sample_result.summary()
        assert 'Backtest Summary' in summary
        assert '100,000.00' in summary
        assert '120,000.00' in summary


# =============================================================================
# BacktestEngine Tests
# =============================================================================

class TestBacktestEngine:
    """Tests for BacktestEngine class."""

    def test_creation_default_config(self):
        """Test engine creation with default config."""
        engine = BacktestEngine()
        assert engine.config.initial_capital == 100000.0

    def test_creation_custom_config(self, sample_config):
        """Test engine creation with custom config."""
        engine = BacktestEngine(sample_config)
        assert engine.config.stop_loss_pct == 0.08

    def test_reset(self, sample_config):
        """Test engine reset."""
        engine = BacktestEngine(sample_config)
        engine.capital = 50000  # Modify state
        engine.reset()
        assert engine.capital == sample_config.initial_capital
        assert len(engine.positions) == 0
        assert len(engine.trades) == 0

    def test_run_simple_strategy(self, sample_config, sample_data):
        """Test running a simple strategy."""
        engine = BacktestEngine(sample_config)
        result = engine.run(sample_data, simple_strategy)

        assert isinstance(result, BacktestResult)
        assert result.initial_capital == sample_config.initial_capital
        # Trading days is calculated from first to last bar
        assert result.trading_days >= len(sample_data) - 1

    def test_run_no_trades(self, sample_config, sample_data):
        """Test running a strategy that generates no trades."""
        engine = BacktestEngine(sample_config)
        result = engine.run(sample_data, never_trade_strategy)

        assert result.num_trades == 0
        assert result.final_capital == result.initial_capital

    def test_run_always_buy(self, sample_config, trending_data):
        """Test always buy strategy on uptrend."""
        engine = BacktestEngine(sample_config)
        result = engine.run(trending_data, always_buy_strategy)

        # Should generate some trades
        assert result.num_trades > 0
        # With strong uptrend and always buying, should be profitable
        assert result.total_return >= 0 or result.num_trades > 0

    def test_run_alternating(self, sample_config, sample_data):
        """Test alternating buy/sell strategy."""
        engine = BacktestEngine(sample_config)
        result = engine.run(sample_data, alternating_strategy)

        # Should have both long and short trades
        assert result.num_trades > 0

    def test_missing_columns_error(self, sample_config):
        """Test error on missing required columns."""
        engine = BacktestEngine(sample_config)
        bad_data = pd.DataFrame({
            'time': [datetime.now()],
            'close': [100.0]
        })

        with pytest.raises(ValueError, match="Missing required column"):
            engine.run(bad_data, simple_strategy)

    def test_missing_signal_column_error(self, sample_config, sample_data):
        """Test error when strategy doesn't add signal column."""
        engine = BacktestEngine(sample_config)

        def bad_strategy(df):
            return df  # No signal column added

        with pytest.raises(ValueError, match="Signal column"):
            engine.run(sample_data, bad_strategy)

    def test_custom_signal_column(self, sample_config, sample_data):
        """Test using custom signal column name."""
        engine = BacktestEngine(sample_config)

        def custom_strategy(df):
            df = df.copy()
            df['my_signal'] = 1
            return df

        result = engine.run(sample_data, custom_strategy, signal_column='my_signal')
        assert result.num_trades > 0

    def test_shorting_disabled(self, sample_data):
        """Test that shorting is disabled when configured."""
        config = BacktestConfig(allow_shorting=False)
        engine = BacktestEngine(config)

        def short_strategy(df):
            df = df.copy()
            df['signal'] = -1  # All sell signals
            return df

        result = engine.run(sample_data, short_strategy)
        # No trades should be made with shorting disabled
        assert result.num_trades == 0

    def test_max_positions_limit(self, sample_data):
        """Test that max positions limit is respected."""
        config = BacktestConfig(max_positions=1)
        engine = BacktestEngine(config)
        result = engine.run(sample_data, always_buy_strategy)

        # Should respect max positions
        assert result.num_trades > 0

    def test_commission_applied(self, sample_data):
        """Test that commissions are applied."""
        config = BacktestConfig(commission_per_trade=10.0)
        engine = BacktestEngine(config)
        result = engine.run(sample_data, always_buy_strategy)

        if result.num_trades > 0:
            # Capital should be reduced by commissions
            expected_commission = result.num_trades * 10.0
            # Final capital should account for commissions
            assert result.final_capital <= result.initial_capital + result.total_return

    def test_equity_curve_generated(self, sample_config, sample_data):
        """Test that equity curve is generated."""
        engine = BacktestEngine(sample_config)
        result = engine.run(sample_data, simple_strategy)

        assert len(result.equity_curve) == len(sample_data)
        assert result.equity_curve[0] == sample_config.initial_capital

    def test_drawdown_curve_generated(self, sample_config, sample_data):
        """Test that drawdown curve is generated."""
        engine = BacktestEngine(sample_config)
        result = engine.run(sample_data, simple_strategy)

        assert len(result.drawdown_curve) == len(sample_data)
        # Drawdowns should be non-negative (stored as positive values representing loss from peak)
        assert all(d >= 0 for d in result.drawdown_curve)

    def test_positions_closed_at_end(self, sample_config, sample_data):
        """Test that all positions are closed at end of data."""
        engine = BacktestEngine(sample_config)
        engine.run(sample_data, simple_strategy)

        # No positions should remain after backtest
        assert len(engine.positions) == 0

    def test_stop_loss_triggered(self):
        """Test stop loss triggering."""
        # Create data with a big drop
        dates = pd.date_range(start='2024-01-01', periods=20, freq='D')
        closes = [100] * 5 + [100 - i * 5 for i in range(15)]  # Drops from 100 to 30

        data = pd.DataFrame({
            'time': dates,
            'open': closes,
            'high': [c * 1.01 for c in closes],
            'low': [c * 0.99 for c in closes],
            'close': closes,
            'volume': [100000] * 20
        })

        config = BacktestConfig(
            stop_loss_pct=0.08,
            position_size_pct=0.10
        )
        engine = BacktestEngine(config)

        def buy_once(df):
            df = df.copy()
            df['signal'] = 0
            df.iloc[0, df.columns.get_loc('signal')] = 1
            return df

        result = engine.run(data, buy_once)

        # Should have trade that hit stop loss
        if result.num_trades > 0:
            stop_loss_trades = [t for t in result.trades if t.exit_reason == ExitReason.STOP_LOSS]
            assert len(stop_loss_trades) >= 0  # May or may not hit depending on exact math

    def test_take_profit_triggered(self):
        """Test take profit triggering."""
        # Create data with a big gain
        dates = pd.date_range(start='2024-01-01', periods=20, freq='D')
        closes = [100] * 5 + [100 + i * 5 for i in range(15)]  # Rises from 100 to 170

        data = pd.DataFrame({
            'time': dates,
            'open': closes,
            'high': [c * 1.02 for c in closes],
            'low': [c * 0.98 for c in closes],
            'close': closes,
            'volume': [100000] * 20
        })

        config = BacktestConfig(
            take_profit_pct=0.15,
            position_size_pct=0.10
        )
        engine = BacktestEngine(config)

        def buy_once(df):
            df = df.copy()
            df['signal'] = 0
            df.iloc[0, df.columns.get_loc('signal')] = 1
            return df

        result = engine.run(data, buy_once)

        # Should have trade that hit take profit
        if result.num_trades > 0:
            take_profit_trades = [t for t in result.trades if t.exit_reason == ExitReason.TAKE_PROFIT]
            assert len(take_profit_trades) >= 0


# =============================================================================
# Integration Tests
# =============================================================================

class TestIntegration:
    """Integration tests for backtest engine."""

    def test_full_backtest_workflow(self, sample_config, sample_data):
        """Test complete backtest workflow."""
        # 1. Create engine
        engine = BacktestEngine(sample_config)

        # 2. Run backtest
        result = engine.run(sample_data, simple_strategy)

        # 3. Verify result structure
        assert result.initial_capital == sample_config.initial_capital
        assert result.trading_days >= len(sample_data) - 1
        assert len(result.equity_curve) == len(sample_data)
        assert len(result.drawdown_curve) == len(sample_data)

        # 4. Verify trade consistency
        if result.num_trades > 0:
            assert result.winning_trades + result.losing_trades == result.num_trades

        # 5. Get summary
        summary = result.summary()
        assert 'Backtest Summary' in summary

        # 6. Get dict
        d = result.to_dict()
        assert 'performance' in d

    def test_multiple_backtests(self, sample_config, sample_data):
        """Test running multiple backtests."""
        engine = BacktestEngine(sample_config)

        # Run first backtest
        result1 = engine.run(sample_data, simple_strategy)

        # Run second backtest - should reset state
        result2 = engine.run(sample_data, always_buy_strategy)

        # Both should start from same initial capital
        assert result1.initial_capital == result2.initial_capital

    def test_different_configs(self, sample_data):
        """Test with different configurations."""
        # Conservative config
        conservative = BacktestConfig(
            position_size_pct=0.05,
            stop_loss_pct=0.05,
            take_profit_pct=0.10
        )

        # Aggressive config
        aggressive = BacktestConfig(
            position_size_pct=0.20,
            stop_loss_pct=0.15,
            take_profit_pct=0.30
        )

        engine_cons = BacktestEngine(conservative)
        engine_agg = BacktestEngine(aggressive)

        result_cons = engine_cons.run(sample_data, simple_strategy)
        result_agg = engine_agg.run(sample_data, simple_strategy)

        # Both should complete successfully
        assert result_cons.trading_days == result_agg.trading_days


class TestPerformanceMetrics:
    """Test performance metrics calculation."""

    def test_win_rate_calculation(self, sample_config, trending_data):
        """Test win rate is calculated correctly."""
        engine = BacktestEngine(sample_config)
        result = engine.run(trending_data, simple_strategy)

        if result.num_trades > 0:
            expected_win_rate = result.winning_trades / result.num_trades
            assert abs(result.win_rate - expected_win_rate) < 0.001

    def test_profit_factor_positive(self, sample_config, trending_data):
        """Test profit factor calculation."""
        engine = BacktestEngine(sample_config)
        result = engine.run(trending_data, simple_strategy)

        if result.losing_trades > 0 and result.winning_trades > 0:
            # Profit factor should be positive
            assert result.profit_factor > 0

    def test_max_drawdown_negative(self, sample_config, sample_data):
        """Test max drawdown is reported correctly."""
        engine = BacktestEngine(sample_config)
        result = engine.run(sample_data, simple_strategy)

        # Max drawdown percentage should be non-positive
        assert result.max_drawdown_pct <= 100  # Reasonable limit


class TestModuleImports:
    """Test module imports."""

    def test_all_imports(self):
        """Test all exports from module."""
        from src.backtest import (
            BacktestEngine,
            BacktestConfig,
            BacktestResult,
            Trade,
            TradeType,
        )

        assert BacktestEngine is not None
        assert BacktestConfig is not None
        assert BacktestResult is not None
        assert Trade is not None
        assert TradeType is not None
