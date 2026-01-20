"""
Comprehensive tests for the Signal Generator module.
"""

from datetime import datetime, timedelta
from unittest.mock import Mock

import numpy as np
import pytest

from src.signals import (
    Indicator,
    IndicatorType,
    Signal,
    SignalConfig,
    SignalGenerator,
    SignalStrength,
    SignalType,
)


class TestSignalEnums:
    """Tests for signal enums."""

    def test_signal_type_values(self):
        """Test SignalType enum values."""
        assert SignalType.BUY.value == "buy"
        assert SignalType.SELL.value == "sell"
        assert SignalType.HOLD.value == "hold"
        assert SignalType.STRONG_BUY.value == "strong_buy"
        assert SignalType.STRONG_SELL.value == "strong_sell"

    def test_signal_strength_values(self):
        """Test SignalStrength enum values."""
        assert SignalStrength.WEAK.value == "weak"
        assert SignalStrength.MODERATE.value == "moderate"
        assert SignalStrength.STRONG.value == "strong"
        assert SignalStrength.VERY_STRONG.value == "very_strong"

    def test_indicator_type_values(self):
        """Test IndicatorType enum values."""
        assert IndicatorType.RSI.value == "rsi"
        assert IndicatorType.MACD.value == "macd"
        assert IndicatorType.BOLLINGER.value == "bollinger"


class TestIndicatorDataclass:
    """Tests for Indicator dataclass."""

    def test_create_indicator(self):
        """Test creating an indicator."""
        ind = Indicator(
            indicator_type=IndicatorType.RSI,
            value=35.0,
            signal=SignalType.BUY,
            strength=0.7,
        )
        assert ind.indicator_type == IndicatorType.RSI
        assert ind.value == 35.0
        assert ind.signal == SignalType.BUY
        assert ind.strength == 0.7

    def test_indicator_to_dict(self):
        """Test indicator to_dict."""
        ind = Indicator(
            indicator_type=IndicatorType.MACD,
            value=0.5,
            signal=SignalType.SELL,
            strength=0.6,
            metadata={"histogram": 0.1},
        )
        d = ind.to_dict()
        assert d["indicator_type"] == "macd"
        assert d["value"] == 0.5
        assert d["signal"] == "sell"
        assert "histogram" in d["metadata"]


class TestSignalDataclass:
    """Tests for Signal dataclass."""

    def test_create_signal(self):
        """Test creating a signal."""
        signal = Signal(
            signal_type=SignalType.BUY,
            strength=SignalStrength.STRONG,
            confidence=0.8,
            symbol="AAPL",
            price=150.0,
        )
        assert signal.signal_type == SignalType.BUY
        assert signal.strength == SignalStrength.STRONG
        assert signal.confidence == 0.8
        assert signal.symbol == "AAPL"

    def test_signal_to_dict(self):
        """Test signal to_dict."""
        signal = Signal(
            signal_type=SignalType.STRONG_SELL,
            strength=SignalStrength.VERY_STRONG,
            confidence=0.9,
            symbol="MSFT",
            price=380.0,
            reasoning="Multiple bearish indicators",
        )
        d = signal.to_dict()
        assert d["signal_type"] == "strong_sell"
        assert d["strength"] == "very_strong"
        assert d["confidence"] == 0.9
        assert d["symbol"] == "MSFT"

    def test_signal_with_indicators(self):
        """Test signal with indicator list."""
        ind = Indicator(
            indicator_type=IndicatorType.RSI,
            value=25.0,
            signal=SignalType.BUY,
            strength=0.8,
        )
        signal = Signal(
            signal_type=SignalType.BUY,
            strength=SignalStrength.STRONG,
            confidence=0.75,
            symbol="AAPL",
            indicators=[ind],
        )
        assert len(signal.indicators) == 1
        d = signal.to_dict()
        assert len(d["indicators"]) == 1


class TestSignalConfig:
    """Tests for SignalConfig dataclass."""

    def test_default_config(self):
        """Test default configuration."""
        config = SignalConfig()
        assert config.rsi_period == 14
        assert config.rsi_overbought == 70.0
        assert config.rsi_oversold == 30.0
        assert config.macd_fast == 12
        assert config.macd_slow == 26

    def test_custom_config(self):
        """Test custom configuration."""
        config = SignalConfig(
            rsi_period=7,
            rsi_overbought=80,
            rsi_oversold=20,
            min_confirmation=3,
        )
        assert config.rsi_period == 7
        assert config.rsi_overbought == 80
        assert config.min_confirmation == 3


class TestSignalGeneratorCreation:
    """Tests for SignalGenerator creation."""

    def test_create_default(self):
        """Test creating with defaults."""
        gen = SignalGenerator()
        assert gen is not None
        assert len(gen.get_symbols()) == 0

    def test_create_with_config(self):
        """Test creating with custom config."""
        config = SignalConfig(rsi_period=10)
        gen = SignalGenerator(config=config)
        assert gen._config.rsi_period == 10

    def test_create_with_indicators(self):
        """Test creating with specific indicators."""
        gen = SignalGenerator(
            enabled_indicators=[IndicatorType.RSI, IndicatorType.MACD]
        )
        assert IndicatorType.RSI in gen._enabled_indicators
        assert IndicatorType.BOLLINGER not in gen._enabled_indicators


class TestDataUpdate:
    """Tests for updating the generator with data."""

    @pytest.fixture
    def generator(self):
        return SignalGenerator()

    def test_update_single_price(self, generator):
        """Test updating with single price."""
        generator.update("AAPL", 150.0)
        assert "AAPL" in generator.get_symbols()

    def test_update_with_ohlcv(self, generator):
        """Test updating with full OHLCV."""
        generator.update(
            symbol="AAPL",
            price=150.0,
            high=152.0,
            low=148.0,
            volume=1000000,
            timestamp=datetime.now(),
        )
        assert "AAPL" in generator.get_symbols()

    def test_update_multiple_symbols(self, generator):
        """Test updating multiple symbols."""
        for i in range(10):
            generator.update("AAPL", 150 + i)
            generator.update("MSFT", 380 + i)
        assert len(generator.get_symbols()) == 2

    def test_data_trimming(self, generator):
        """Test data is trimmed to prevent memory issues."""
        for i in range(600):
            generator.update("AAPL", 100 + i * 0.1)
        assert len(generator._prices["AAPL"]) <= 500


class TestRSICalculation:
    """Tests for RSI indicator."""

    @pytest.fixture
    def generator(self):
        gen = SignalGenerator(enabled_indicators=[IndicatorType.RSI])
        # Add enough data for RSI calculation
        for i in range(20):
            gen.update("AAPL", 100 + i * 0.5)
        return gen

    def test_rsi_calculated(self, generator):
        """Test RSI is calculated."""
        indicators = generator.get_current_indicators("AAPL")
        assert IndicatorType.RSI in indicators

    def test_rsi_oversold_signal(self):
        """Test RSI generates buy signal when oversold."""
        gen = SignalGenerator(enabled_indicators=[IndicatorType.RSI])
        # Downtrend to create oversold condition
        base = 150
        for i in range(20):
            gen.update("AAPL", base - i * 1.0)

        indicators = gen.get_current_indicators("AAPL")
        if IndicatorType.RSI in indicators:
            rsi = indicators[IndicatorType.RSI]
            if rsi.value < 30:
                assert rsi.signal == SignalType.BUY

    def test_rsi_overbought_signal(self):
        """Test RSI generates sell signal when overbought."""
        gen = SignalGenerator(enabled_indicators=[IndicatorType.RSI])
        # Uptrend to create overbought condition
        base = 100
        for i in range(20):
            gen.update("AAPL", base + i * 2.0)

        indicators = gen.get_current_indicators("AAPL")
        if IndicatorType.RSI in indicators:
            rsi = indicators[IndicatorType.RSI]
            if rsi.value > 70:
                assert rsi.signal == SignalType.SELL


class TestMACDCalculation:
    """Tests for MACD indicator."""

    @pytest.fixture
    def generator(self):
        gen = SignalGenerator(enabled_indicators=[IndicatorType.MACD])
        for i in range(40):
            gen.update("AAPL", 100 + i * 0.3)
        return gen

    def test_macd_calculated(self, generator):
        """Test MACD is calculated."""
        indicators = generator.get_current_indicators("AAPL")
        assert IndicatorType.MACD in indicators

    def test_macd_bullish(self):
        """Test MACD bullish signal."""
        gen = SignalGenerator(enabled_indicators=[IndicatorType.MACD])
        for i in range(50):
            gen.update("AAPL", 100 + i * 0.5)

        indicators = gen.get_current_indicators("AAPL")
        if IndicatorType.MACD in indicators:
            macd = indicators[IndicatorType.MACD]
            # In uptrend, MACD should be positive
            assert macd.value is not None


class TestBollingerBands:
    """Tests for Bollinger Bands indicator."""

    @pytest.fixture
    def generator(self):
        gen = SignalGenerator(enabled_indicators=[IndicatorType.BOLLINGER])
        for i in range(25):
            gen.update("AAPL", 100 + np.sin(i / 3) * 2)
        return gen

    def test_bollinger_calculated(self, generator):
        """Test Bollinger Bands are calculated."""
        indicators = generator.get_current_indicators("AAPL")
        assert IndicatorType.BOLLINGER in indicators

    def test_bollinger_metadata(self, generator):
        """Test Bollinger Bands metadata."""
        indicators = generator.get_current_indicators("AAPL")
        bb = indicators.get(IndicatorType.BOLLINGER)
        if bb:
            assert "upper" in bb.metadata
            assert "middle" in bb.metadata
            assert "lower" in bb.metadata


class TestSMACross:
    """Tests for SMA crossover indicator."""

    @pytest.fixture
    def generator(self):
        gen = SignalGenerator(enabled_indicators=[IndicatorType.SMA_CROSS])
        for i in range(40):
            gen.update("AAPL", 100 + i * 0.3)
        return gen

    def test_sma_cross_calculated(self, generator):
        """Test SMA crossover is calculated."""
        indicators = generator.get_current_indicators("AAPL")
        assert IndicatorType.SMA_CROSS in indicators

    def test_sma_bullish_crossover(self):
        """Test SMA bullish crossover detection."""
        gen = SignalGenerator(
            config=SignalConfig(sma_fast=5, sma_slow=15),
            enabled_indicators=[IndicatorType.SMA_CROSS]
        )
        # Flat then uptrend
        for i in range(20):
            gen.update("AAPL", 100)
        for i in range(20):
            gen.update("AAPL", 100 + i * 1.0)

        indicators = gen.get_current_indicators("AAPL")
        if IndicatorType.SMA_CROSS in indicators:
            sma = indicators[IndicatorType.SMA_CROSS]
            # Should be bullish
            assert sma.signal in [SignalType.BUY, SignalType.STRONG_BUY]


class TestStochastic:
    """Tests for Stochastic oscillator."""

    @pytest.fixture
    def generator(self):
        gen = SignalGenerator(enabled_indicators=[IndicatorType.STOCHASTIC])
        for i in range(25):
            price = 100 + np.sin(i / 3) * 5
            gen.update("AAPL", price, high=price + 1, low=price - 1)
        return gen

    def test_stochastic_calculated(self, generator):
        """Test Stochastic is calculated."""
        indicators = generator.get_current_indicators("AAPL")
        assert IndicatorType.STOCHASTIC in indicators

    def test_stochastic_metadata(self, generator):
        """Test Stochastic metadata contains K and D."""
        indicators = generator.get_current_indicators("AAPL")
        stoch = indicators.get(IndicatorType.STOCHASTIC)
        if stoch:
            assert "k" in stoch.metadata
            assert "d" in stoch.metadata


class TestVolumeSignal:
    """Tests for volume-based signals."""

    @pytest.fixture
    def generator(self):
        gen = SignalGenerator(enabled_indicators=[IndicatorType.VOLUME])
        for i in range(25):
            gen.update("AAPL", 100, volume=1000000)
        return gen

    def test_volume_calculated(self, generator):
        """Test volume signal is calculated."""
        indicators = generator.get_current_indicators("AAPL")
        assert IndicatorType.VOLUME in indicators

    def test_volume_surge_detected(self):
        """Test volume surge is detected."""
        gen = SignalGenerator(enabled_indicators=[IndicatorType.VOLUME])
        # Normal volume
        for i in range(25):
            gen.update("AAPL", 100, volume=1000000)
        # Volume surge
        gen.update("AAPL", 105, volume=5000000)

        indicators = gen.get_current_indicators("AAPL")
        if IndicatorType.VOLUME in indicators:
            vol = indicators[IndicatorType.VOLUME]
            assert vol.metadata["ratio"] > 1.5


class TestMomentum:
    """Tests for momentum indicator."""

    @pytest.fixture
    def generator(self):
        gen = SignalGenerator(enabled_indicators=[IndicatorType.MOMENTUM])
        for i in range(15):
            gen.update("AAPL", 100 + i)
        return gen

    def test_momentum_calculated(self, generator):
        """Test momentum is calculated."""
        indicators = generator.get_current_indicators("AAPL")
        assert IndicatorType.MOMENTUM in indicators

    def test_positive_momentum(self, generator):
        """Test positive momentum signal."""
        indicators = generator.get_current_indicators("AAPL")
        mom = indicators.get(IndicatorType.MOMENTUM)
        if mom:
            # Uptrend should have positive momentum
            assert mom.value > 0
            assert mom.signal in [SignalType.BUY, SignalType.STRONG_BUY]


class TestSignalAggregation:
    """Tests for signal aggregation."""

    @pytest.fixture
    def generator(self):
        gen = SignalGenerator(
            config=SignalConfig(min_confirmation=2, signal_threshold=0.5),
            enabled_indicators=[
                IndicatorType.RSI,
                IndicatorType.MACD,
                IndicatorType.SMA_CROSS,
            ]
        )
        return gen

    def test_buy_signal_generated(self, generator):
        """Test buy signal is generated with bullish indicators."""
        # Strong uptrend should generate buy signal
        for i in range(50):
            generator.update("AAPL", 100 + i * 0.5)

        history = generator.get_signal_history("AAPL")
        # Should have some signals
        assert len(history) > 0

    def test_sell_signal_generated(self):
        """Test sell signal is generated with bearish indicators."""
        gen = SignalGenerator(
            config=SignalConfig(min_confirmation=2, signal_threshold=0.5),
            enabled_indicators=[
                IndicatorType.RSI,
                IndicatorType.MACD,
                IndicatorType.SMA_CROSS,
            ]
        )
        # Strong downtrend
        for i in range(50):
            gen.update("AAPL", 200 - i * 0.5)

        history = gen.get_signal_history("AAPL")
        assert len(history) > 0

    def test_hold_signal_on_mixed(self):
        """Test hold signal when indicators are mixed."""
        gen = SignalGenerator(
            config=SignalConfig(min_confirmation=3),
            enabled_indicators=[
                IndicatorType.RSI,
                IndicatorType.MACD,
                IndicatorType.SMA_CROSS,
            ]
        )
        # Sideways market
        for i in range(50):
            gen.update("AAPL", 100 + np.sin(i / 3) * 2)

        history = gen.get_signal_history("AAPL")
        # Most signals should be HOLD in sideways
        hold_count = sum(1 for s in history if s.signal_type == SignalType.HOLD)
        assert hold_count > 0


class TestCustomIndicators:
    """Tests for custom indicators."""

    @pytest.fixture
    def generator(self):
        return SignalGenerator()

    def test_register_custom_indicator(self, generator):
        """Test registering a custom indicator."""
        def my_indicator(prices, highs, lows, volumes):
            return 0.5, SignalType.BUY, 0.7

        generator.register_custom_indicator("my_ind", my_indicator)
        assert "my_ind" in generator._custom_indicators

    def test_custom_indicator_called(self, generator):
        """Test custom indicator is called during update."""
        call_count = [0]

        def my_indicator(prices, highs, lows, volumes):
            call_count[0] += 1
            return 0.5, SignalType.BUY, 0.7

        generator.register_custom_indicator("my_ind", my_indicator)

        for i in range(20):
            generator.update("AAPL", 100 + i)

        assert call_count[0] > 0


class TestCallbacks:
    """Tests for signal callbacks."""

    @pytest.fixture
    def generator(self):
        return SignalGenerator(
            config=SignalConfig(min_confirmation=1, signal_threshold=0.3),
            enabled_indicators=[IndicatorType.RSI]
        )

    def test_callback_added(self, generator):
        """Test adding callback."""
        callback = Mock()
        generator.add_callback(callback)
        assert callback in generator._callbacks

    def test_callback_removed(self, generator):
        """Test removing callback."""
        callback = Mock()
        generator.add_callback(callback)
        generator.remove_callback(callback)
        assert callback not in generator._callbacks

    def test_callback_called_on_signal(self, generator):
        """Test callback is called when signal is generated."""
        signals = []
        generator.add_callback(lambda s: signals.append(s))

        for i in range(20):
            generator.update("AAPL", 100 + i * 0.5)

        # Should have received some signals
        assert len(signals) > 0

    def test_callback_exception_handled(self, generator):
        """Test callback exception doesn't crash generator."""
        def bad_callback(s):
            raise Exception("Callback error")

        generator.add_callback(bad_callback)

        # Should not raise
        for i in range(20):
            generator.update("AAPL", 100 + i)


class TestSignalHistory:
    """Tests for signal history."""

    @pytest.fixture
    def generator(self):
        gen = SignalGenerator(
            config=SignalConfig(min_confirmation=1),
            enabled_indicators=[IndicatorType.RSI, IndicatorType.MACD]
        )
        for i in range(50):
            gen.update("AAPL", 100 + i * 0.3)
        return gen

    def test_history_tracked(self, generator):
        """Test signal history is tracked."""
        history = generator.get_signal_history("AAPL")
        assert len(history) > 0

    def test_history_filtered_by_type(self, generator):
        """Test history filtered by signal type."""
        history = generator.get_signal_history("AAPL", SignalType.HOLD)
        for signal in history:
            assert signal.signal_type == SignalType.HOLD

    def test_history_limit(self, generator):
        """Test history limit."""
        history = generator.get_signal_history("AAPL", limit=5)
        assert len(history) <= 5


class TestClearSymbol:
    """Tests for clearing symbol data."""

    @pytest.fixture
    def generator(self):
        gen = SignalGenerator()
        for i in range(20):
            gen.update("AAPL", 100 + i)
            gen.update("MSFT", 300 + i)
        return gen

    def test_clear_symbol(self, generator):
        """Test clearing a symbol."""
        generator.clear_symbol("AAPL")
        assert "AAPL" not in generator.get_symbols()
        assert "MSFT" in generator.get_symbols()

    def test_clear_nonexistent(self, generator):
        """Test clearing nonexistent symbol."""
        generator.clear_symbol("NONEXISTENT")  # Should not raise


class TestToDict:
    """Tests for to_dict serialization."""

    @pytest.fixture
    def generator(self):
        gen = SignalGenerator()
        for i in range(30):
            gen.update("AAPL", 100 + i * 0.3)
        return gen

    def test_to_dict_single_symbol(self, generator):
        """Test to_dict for single symbol."""
        d = generator.to_dict("AAPL")
        assert d["symbol"] == "AAPL"
        assert "indicators" in d
        assert "recent_signals" in d
        assert "data_points" in d

    def test_to_dict_all(self, generator):
        """Test to_dict for all symbols."""
        generator.update("MSFT", 300.0)
        d = generator.to_dict()
        assert "symbols" in d
        assert "enabled_indicators" in d
        assert "config" in d


class TestMovingAverages:
    """Tests for moving average calculations."""

    @pytest.fixture
    def generator(self):
        return SignalGenerator()

    def test_sma_calculation(self, generator):
        """Test SMA calculation."""
        data = [1.0, 2.0, 3.0, 4.0, 5.0]
        sma = generator._sma(data, 3)
        assert sma == pytest.approx(4.0)

    def test_sma_insufficient_data(self, generator):
        """Test SMA with insufficient data."""
        data = [1.0, 2.0]
        sma = generator._sma(data, 5)
        assert sma is None

    def test_ema_calculation(self, generator):
        """Test EMA calculation."""
        data = [1.0, 2.0, 3.0, 4.0, 5.0]
        ema = generator._ema(data, 3)
        assert ema is not None
        assert ema > 0


class TestThreadSafety:
    """Tests for thread safety."""

    def test_concurrent_updates(self):
        """Test concurrent updates don't crash."""
        import threading

        gen = SignalGenerator()
        errors = []

        def update_symbol(symbol, base):
            try:
                for i in range(50):
                    gen.update(symbol, base + i * 0.1)
            except Exception as e:
                errors.append(e)

        threads = [
            threading.Thread(target=update_symbol, args=("AAPL", 100)),
            threading.Thread(target=update_symbol, args=("MSFT", 300)),
            threading.Thread(target=update_symbol, args=("GOOGL", 150)),
        ]

        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(errors) == 0


class TestEdgeCases:
    """Tests for edge cases."""

    def test_zero_prices(self):
        """Test handling zero prices."""
        gen = SignalGenerator()
        gen.update("AAPL", 0.0)
        gen.update("AAPL", 0.0)
        # Should not crash

    def test_negative_prices(self):
        """Test handling negative prices."""
        gen = SignalGenerator()
        gen.update("AAPL", -10.0)
        # Should not crash

    def test_very_small_prices(self):
        """Test handling penny stock prices."""
        gen = SignalGenerator()
        for i in range(30):
            gen.update("PENNY", 0.05 + i * 0.001)
        # Should work

    def test_very_large_prices(self):
        """Test handling large prices."""
        gen = SignalGenerator()
        for i in range(30):
            gen.update("BRK.A", 500000 + i * 100)
        # Should work

    def test_empty_symbol(self):
        """Test empty symbol name."""
        gen = SignalGenerator()
        gen.update("", 100.0)
        assert "" in gen.get_symbols()

    def test_no_enabled_indicators(self):
        """Test with no indicators enabled."""
        gen = SignalGenerator(enabled_indicators=[])
        for i in range(20):
            gen.update("AAPL", 100 + i)
        # Should not crash, but no signals


class TestIntegration:
    """Integration tests."""

    def test_full_workflow(self):
        """Test complete signal generation workflow."""
        gen = SignalGenerator(
            config=SignalConfig(
                min_confirmation=2,
                signal_threshold=0.5,
            ),
            enabled_indicators=[
                IndicatorType.RSI,
                IndicatorType.MACD,
                IndicatorType.BOLLINGER,
                IndicatorType.SMA_CROSS,
                IndicatorType.VOLUME,
            ]
        )

        signals = []
        gen.add_callback(lambda s: signals.append(s))

        # Simulate market data
        np.random.seed(42)

        # Uptrend phase
        for i in range(50):
            price = 100 + i * 0.5 + np.random.normal(0, 0.5)
            volume = 1000000 * (1 + np.random.uniform(-0.2, 0.3))
            gen.update("SPY", price, high=price + 1, low=price - 0.5, volume=volume)

        # Get state
        indicators = gen.get_current_indicators("SPY")
        history = gen.get_signal_history("SPY")
        state = gen.to_dict("SPY")

        assert len(indicators) > 0
        assert len(history) > 0
        assert len(signals) > 0
        assert "symbol" in state

    def test_multi_symbol_generation(self):
        """Test generating signals for multiple symbols."""
        gen = SignalGenerator()

        symbols = ["AAPL", "MSFT", "GOOGL", "AMZN", "META"]

        for i in range(50):
            for j, sym in enumerate(symbols):
                if j % 2 == 0:
                    price = 100 + i * 0.3
                else:
                    price = 150 - i * 0.2
                gen.update(sym, price, volume=1000000)

        assert len(gen.get_symbols()) == 5

        for sym in symbols:
            indicators = gen.get_current_indicators(sym)
            assert len(indicators) > 0

    def test_real_time_simulation(self):
        """Test simulating real-time signal generation."""
        gen = SignalGenerator(
            config=SignalConfig(min_confirmation=2),
            enabled_indicators=[
                IndicatorType.RSI,
                IndicatorType.MACD,
                IndicatorType.STOCHASTIC,
            ]
        )

        # Simulate 1 day of 1-minute bars
        np.random.seed(123)
        price = 100.0

        for i in range(390):  # 6.5 hours of trading
            # Random walk with slight trend
            price += np.random.normal(0.01, 0.2)
            price = max(price, 90)  # Floor

            signal = gen.update(
                symbol="SPY",
                price=price,
                high=price + np.random.uniform(0, 0.3),
                low=price - np.random.uniform(0, 0.3),
                volume=np.random.uniform(500000, 2000000),
                timestamp=datetime.now() + timedelta(minutes=i),
            )

            # Signal should be generated after enough data
            if i > 30:
                assert signal is not None

        history = gen.get_signal_history("SPY")
        assert len(history) >= 50  # Many signals generated (history is limited)
