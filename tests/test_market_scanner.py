"""
Tests for Market Scanner
========================
Comprehensive tests for multi-symbol market scanning.
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, timedelta

from src.scanner.market_scanner import (
    MarketScanner,
    ScanResult,
    ScanFilter,
    SignalStrength
)


def generate_ohlcv(
    n_bars: int = 100,
    start_price: float = 100.0,
    trend: float = 0.0,
    volatility: float = 0.02,
    seed: int = None
) -> pd.DataFrame:
    """Generate synthetic OHLCV data"""
    if seed is not None:
        np.random.seed(seed)

    prices = [start_price]
    for _ in range(n_bars - 1):
        change = np.random.normal(trend, volatility) * prices[-1]
        prices.append(prices[-1] + change)

    prices = np.array(prices)

    return pd.DataFrame({
        "time": [datetime.now() - timedelta(minutes=5*(n_bars-i)) for i in range(n_bars)],
        "open": prices,
        "high": prices * (1 + np.abs(np.random.normal(0, 0.005, n_bars))),
        "low": prices * (1 - np.abs(np.random.normal(0, 0.005, n_bars))),
        "close": prices + np.random.normal(0, 0.002, n_bars) * prices,
        "volume": np.random.randint(1000, 10000, n_bars)
    })


@pytest.fixture
def scanner():
    """Scanner fixture"""
    return MarketScanner()


@pytest.fixture
def sample_data():
    """Sample market data"""
    return generate_ohlcv(100, seed=42)


@pytest.fixture
def multi_symbol_data():
    """Multi-symbol market data"""
    return {
        "SPY": generate_ohlcv(100, start_price=450, trend=0.0005, seed=42),
        "QQQ": generate_ohlcv(100, start_price=380, trend=0.001, seed=43),
        "AAPL": generate_ohlcv(100, start_price=175, trend=-0.0005, seed=44),
        "MSFT": generate_ohlcv(100, start_price=350, trend=0.0003, seed=45),
    }


class TestScanResult:
    """Tests for ScanResult dataclass"""

    def test_bullish_detection(self):
        """Detect bullish signal"""
        result = ScanResult(
            symbol="SPY",
            signal=SignalStrength.BUY,
            score=30,
            indicators={"rsi": 35},
            conditions_met=["RSI Oversold"],
            conditions_failed=[]
        )
        assert result.is_bullish is True
        assert result.is_bearish is False

    def test_bearish_detection(self):
        """Detect bearish signal"""
        result = ScanResult(
            symbol="SPY",
            signal=SignalStrength.SELL,
            score=-30,
            indicators={"rsi": 75},
            conditions_met=["RSI Overbought"],
            conditions_failed=[]
        )
        assert result.is_bullish is False
        assert result.is_bearish is True

    def test_to_dict(self):
        """Convert to dictionary"""
        result = ScanResult(
            symbol="SPY",
            signal=SignalStrength.STRONG_BUY,
            score=50,
            indicators={"rsi": 25, "bb_position": 0.1},
            conditions_met=["RSI Oversold", "BB Lower Touch"],
            conditions_failed=["MACD Bullish"]
        )
        d = result.to_dict()

        assert d["symbol"] == "SPY"
        assert d["signal"] == "STRONG_BUY"
        assert d["score"] == 50
        assert "rsi" in d["indicators"]


class TestSignalStrength:
    """Tests for SignalStrength enum"""

    def test_signal_values(self):
        """Signal values are correct"""
        assert SignalStrength.STRONG_BUY.value == 2
        assert SignalStrength.BUY.value == 1
        assert SignalStrength.NEUTRAL.value == 0
        assert SignalStrength.SELL.value == -1
        assert SignalStrength.STRONG_SELL.value == -2


class TestMarketScannerFilters:
    """Tests for scanner filters"""

    def test_default_filters_exist(self, scanner):
        """Default filters are set up"""
        assert len(scanner.filters) > 0

        filter_names = [f.name for f in scanner.filters]
        assert "RSI Oversold" in filter_names
        assert "MACD Bullish Cross" in filter_names

    def test_add_custom_filter(self, scanner):
        """Add custom filter"""
        initial_count = len(scanner.filters)

        scanner.add_filter(
            "Custom Filter",
            lambda d: d.get("price", 0) > 100,
            weight=2.0
        )

        assert len(scanner.filters) == initial_count + 1

    def test_remove_filter(self, scanner):
        """Remove filter by name"""
        initial_count = len(scanner.filters)

        scanner.remove_filter("RSI Oversold")

        assert len(scanner.filters) == initial_count - 1
        assert "RSI Oversold" not in [f.name for f in scanner.filters]

    def test_clear_filters(self, scanner):
        """Clear all filters"""
        scanner.clear_filters()
        assert len(scanner.filters) == 0


class TestIndicatorCalculation:
    """Tests for indicator calculation"""

    def test_calculate_indicators(self, scanner, sample_data):
        """Calculate all indicators"""
        indicators = scanner.calculate_indicators(sample_data)

        assert "price" in indicators
        assert "rsi" in indicators
        assert "macd" in indicators
        assert "bb_position" in indicators
        assert "sma_20" in indicators
        assert "atr" in indicators

    def test_indicators_in_valid_ranges(self, scanner, sample_data):
        """Indicators are in valid ranges"""
        indicators = scanner.calculate_indicators(sample_data)

        # RSI: 0-100
        assert 0 <= indicators["rsi"] <= 100

        # BB position: 0-1
        assert 0 <= indicators["bb_position"] <= 1

        # Stochastic: 0-100
        assert 0 <= indicators["stoch_k"] <= 100

    def test_insufficient_data(self, scanner):
        """Handle insufficient data"""
        short_data = generate_ohlcv(10)
        indicators = scanner.calculate_indicators(short_data)

        assert indicators == {}


class TestSymbolScanning:
    """Tests for single symbol scanning"""

    def test_scan_single_symbol(self, scanner, sample_data):
        """Scan single symbol"""
        result = scanner.scan_symbol("SPY", sample_data)

        assert isinstance(result, ScanResult)
        assert result.symbol == "SPY"
        assert isinstance(result.signal, SignalStrength)
        assert -100 <= result.score <= 100

    def test_scan_produces_conditions(self, scanner, sample_data):
        """Scan produces conditions met/failed"""
        result = scanner.scan_symbol("SPY", sample_data)

        # Should have some conditions
        total_conditions = len(result.conditions_met) + len(result.conditions_failed)
        assert total_conditions > 0


class TestMultiSymbolScanning:
    """Tests for multi-symbol scanning"""

    def test_scan_multiple_symbols(self, scanner, multi_symbol_data):
        """Scan multiple symbols"""
        results = scanner.scan(multi_symbol_data)

        assert len(results) == len(multi_symbol_data)

        symbols = [r.symbol for r in results]
        for symbol in multi_symbol_data.keys():
            assert symbol in symbols

    def test_results_sorted_by_score(self, scanner, multi_symbol_data):
        """Results sorted by absolute score"""
        results = scanner.scan(multi_symbol_data)

        scores = [abs(r.score) for r in results]
        assert scores == sorted(scores, reverse=True)

    def test_min_score_filter(self, scanner, multi_symbol_data):
        """Filter by minimum score"""
        results = scanner.scan(multi_symbol_data, min_score=20)

        for result in results:
            assert abs(result.score) >= 20

    def test_signal_filter(self, scanner, multi_symbol_data):
        """Filter by signal type"""
        results = scanner.scan(
            multi_symbol_data,
            signal_filter=[SignalStrength.BUY, SignalStrength.STRONG_BUY]
        )

        for result in results:
            assert result.signal in [SignalStrength.BUY, SignalStrength.STRONG_BUY]


class TestSetupScanning:
    """Tests for specific setup scanning"""

    def test_scan_oversold_bounce(self, scanner, multi_symbol_data):
        """Scan for oversold bounce setup"""
        results = scanner.scan_for_setups(multi_symbol_data, "oversold_bounce")

        # Results should have correct metadata
        for result in results:
            assert result.metadata.get("setup_type") == "oversold_bounce"

    def test_scan_trend_continuation(self, scanner, multi_symbol_data):
        """Scan for trend continuation setup"""
        results = scanner.scan_for_setups(multi_symbol_data, "trend_continuation")

        for result in results:
            assert result.metadata.get("setup_type") == "trend_continuation"

    def test_scan_breakout(self, scanner, multi_symbol_data):
        """Scan for breakout setup"""
        results = scanner.scan_for_setups(multi_symbol_data, "breakout")

        for result in results:
            assert result.metadata.get("setup_type") == "breakout"


class TestTopMovers:
    """Tests for top movers functionality"""

    def test_get_top_movers(self, scanner, multi_symbol_data):
        """Get top price movers"""
        results = scanner.get_top_movers(multi_symbol_data, n=3)

        assert len(results) <= 3

    def test_top_movers_up_only(self, scanner, multi_symbol_data):
        """Get only upward movers"""
        results = scanner.get_top_movers(multi_symbol_data, direction="up")

        for result in results:
            assert result.metadata.get("price_change_pct", 0) >= 0

    def test_top_movers_down_only(self, scanner, multi_symbol_data):
        """Get only downward movers"""
        results = scanner.get_top_movers(multi_symbol_data, direction="down")

        for result in results:
            assert result.metadata.get("price_change_pct", 0) <= 0


class TestSummary:
    """Tests for scan summary"""

    def test_summary_basic(self, scanner, multi_symbol_data):
        """Basic summary generation"""
        results = scanner.scan(multi_symbol_data)
        summary = scanner.summary(results)

        assert "count" in summary
        assert "bullish" in summary
        assert "bearish" in summary
        assert "neutral" in summary
        assert summary["count"] == len(results)

    def test_summary_empty_results(self, scanner):
        """Summary of empty results"""
        summary = scanner.summary([])

        assert summary["count"] == 0
        assert summary["bullish"] == 0


class TestEdgeCases:
    """Edge case tests"""

    def test_empty_market_data(self, scanner):
        """Handle empty market data"""
        results = scanner.scan({})
        assert len(results) == 0

    def test_single_symbol(self, scanner, sample_data):
        """Handle single symbol"""
        results = scanner.scan({"SPY": sample_data})
        assert len(results) == 1

    def test_very_short_data(self, scanner):
        """Handle very short data"""
        short_data = generate_ohlcv(5)
        result = scanner.scan_symbol("SPY", short_data)

        # Should return neutral with no indicators
        assert result.signal == SignalStrength.NEUTRAL

    def test_constant_price(self, scanner):
        """Handle constant price data"""
        df = pd.DataFrame({
            "time": [datetime.now() - timedelta(minutes=5*i) for i in range(50)],
            "open": [100.0] * 50,
            "high": [100.0] * 50,
            "low": [100.0] * 50,
            "close": [100.0] * 50,
            "volume": [1000] * 50
        })

        result = scanner.scan_symbol("FLAT", df)
        assert isinstance(result, ScanResult)


class TestCustomFilters:
    """Tests for custom filter functionality"""

    def test_custom_bullish_filter(self):
        """Custom bullish filter"""
        scanner = MarketScanner()
        scanner.clear_filters()

        scanner.add_filter(
            "Always Bullish",
            lambda d: True,
            weight=10.0
        )

        data = generate_ohlcv(100, seed=42)
        result = scanner.scan_symbol("TEST", data)

        assert result.score > 0
        assert "Always Bullish" in result.conditions_met

    def test_custom_bearish_filter(self):
        """Custom bearish filter"""
        scanner = MarketScanner()
        scanner.clear_filters()

        scanner.add_filter(
            "Always Bearish",
            lambda d: True,
            weight=-10.0
        )

        data = generate_ohlcv(100, seed=42)
        result = scanner.scan_symbol("TEST", data)

        assert result.score < 0

    def test_combined_filters(self):
        """Multiple custom filters"""
        scanner = MarketScanner()
        scanner.clear_filters()

        scanner.add_filter("Filter A", lambda d: d.get("rsi", 50) < 40, weight=5.0)
        scanner.add_filter("Filter B", lambda d: d.get("rsi", 50) > 60, weight=-5.0)
        scanner.add_filter("Neutral", lambda d: True, weight=0.0)

        data = generate_ohlcv(100, seed=42)
        result = scanner.scan_symbol("TEST", data)

        assert isinstance(result, ScanResult)


class TestIntegration:
    """Integration tests"""

    def test_full_scan_workflow(self):
        """Complete scanning workflow"""
        # Create scanner
        scanner = MarketScanner()

        # Add custom filter
        scanner.add_filter(
            "High Volume Day",
            lambda d: d.get("volume_ratio", 1) > 1.2,
            weight=0.5
        )

        # Generate market data
        market_data = {
            "AAPL": generate_ohlcv(100, start_price=175, trend=0.001, seed=1),
            "MSFT": generate_ohlcv(100, start_price=350, trend=-0.0005, seed=2),
            "GOOGL": generate_ohlcv(100, start_price=140, trend=0.0008, seed=3),
            "AMZN": generate_ohlcv(100, start_price=180, trend=0.0003, seed=4),
            "META": generate_ohlcv(100, start_price=500, trend=-0.001, seed=5),
        }

        # Run scan
        results = scanner.scan(market_data)
        assert len(results) == 5

        # Get summary
        summary = scanner.summary(results)
        assert summary["count"] == 5

        # Get top movers
        movers = scanner.get_top_movers(market_data, n=3)
        assert len(movers) <= 3

        # Scan for setups
        setups = scanner.scan_for_setups(market_data, "trend_continuation")
        assert isinstance(setups, list)
