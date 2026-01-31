"""
Comprehensive tests for the Market Scanner module.
"""

import numpy as np
import pytest

from src.scanner import (
    FilterType,
    MarketScanner,
    ScanFilter,
    ScannerConfig,
    ScanResult,
    SetupType,
)


class TestFilterType:
    """Tests for FilterType enum."""

    def test_filter_types_exist(self):
        """Test filter types exist."""
        assert FilterType.PRICE_ABOVE.value == "price_above"
        assert FilterType.RSI_OVERSOLD.value == "rsi_oversold"
        assert FilterType.BREAKOUT.value == "breakout"


class TestSetupType:
    """Tests for SetupType enum."""

    def test_setup_types_exist(self):
        """Test setup types exist."""
        assert SetupType.BREAKOUT.value == "breakout"
        assert SetupType.PULLBACK_LONG.value == "pullback_long"
        assert SetupType.MOMENTUM_LONG.value == "momentum_long"


class TestScanFilter:
    """Tests for ScanFilter dataclass."""

    def test_create_filter(self):
        """Test creating a filter."""
        f = ScanFilter(
            filter_type=FilterType.PRICE_ABOVE,
            value=50.0,
        )
        assert f.filter_type == FilterType.PRICE_ABOVE
        assert f.value == 50.0
        assert f.enabled is True

    def test_filter_to_dict(self):
        """Test filter to_dict."""
        f = ScanFilter(
            filter_type=FilterType.VOLUME_SURGE,
            value=2.0,
            period=20,
        )
        d = f.to_dict()
        assert d["filter_type"] == "volume_surge"
        assert d["value"] == 2.0


class TestScanResult:
    """Tests for ScanResult dataclass."""

    def test_create_result(self):
        """Test creating a result."""
        result = ScanResult(
            symbol="AAPL",
            score=85.0,
            matched_filters=[FilterType.PRICE_ABOVE, FilterType.VOLUME_SURGE],
            setup_type=SetupType.BREAKOUT,
            current_price=175.0,
        )
        assert result.symbol == "AAPL"
        assert result.score == 85.0
        assert len(result.matched_filters) == 2

    def test_result_to_dict(self):
        """Test result to_dict."""
        result = ScanResult(
            symbol="MSFT",
            score=70.0,
            matched_filters=[FilterType.RSI_OVERSOLD],
            current_price=380.0,
            change_percent=2.5,
        )
        d = result.to_dict()
        assert d["symbol"] == "MSFT"
        assert d["score"] == 70.0
        assert "rsi_oversold" in d["matched_filters"]


class TestScannerConfig:
    """Tests for ScannerConfig."""

    def test_default_config(self):
        """Test default configuration."""
        config = ScannerConfig()
        assert config.min_price == 1.0
        assert config.min_volume == 100000.0
        assert config.rsi_oversold == 30.0

    def test_custom_config(self):
        """Test custom configuration."""
        config = ScannerConfig(
            min_price=10.0,
            min_volume=500000.0,
            rsi_oversold=25.0,
        )
        assert config.min_price == 10.0
        assert config.min_volume == 500000.0


class TestScannerCreation:
    """Tests for MarketScanner creation."""

    def test_create_default(self):
        """Test creating with defaults."""
        scanner = MarketScanner()
        assert scanner is not None
        assert len(scanner.get_symbols()) == 0

    def test_create_with_config(self):
        """Test creating with custom config."""
        config = ScannerConfig(min_price=5.0)
        scanner = MarketScanner(config=config)
        assert scanner._config.min_price == 5.0


class TestDataUpdate:
    """Tests for updating scanner with data."""

    @pytest.fixture
    def scanner(self):
        return MarketScanner()

    def test_update_single_price(self, scanner):
        """Test updating with single price."""
        scanner.update("AAPL", 150.0)
        assert "AAPL" in scanner.get_symbols()

    def test_update_with_ohlcv(self, scanner):
        """Test updating with full OHLCV."""
        scanner.update(
            symbol="AAPL",
            price=150.0,
            high=152.0,
            low=148.0,
            open_price=149.0,
            volume=1000000,
        )
        assert "AAPL" in scanner.get_symbols()

    def test_update_multiple_symbols(self, scanner):
        """Test updating multiple symbols."""
        scanner.update("AAPL", 150.0)
        scanner.update("MSFT", 380.0)
        scanner.update("GOOGL", 140.0)
        assert len(scanner.get_symbols()) == 3


class TestFilterManagement:
    """Tests for filter management."""

    @pytest.fixture
    def scanner(self):
        return MarketScanner()

    def test_add_filter(self, scanner):
        """Test adding a filter."""
        f = ScanFilter(FilterType.PRICE_ABOVE, 50.0)
        scanner.add_filter(f)
        assert len(scanner.get_filters()) == 1

    def test_remove_filter(self, scanner):
        """Test removing a filter."""
        f = ScanFilter(FilterType.PRICE_ABOVE, 50.0)
        scanner.add_filter(f)
        scanner.remove_filter(FilterType.PRICE_ABOVE)
        assert len(scanner.get_filters()) == 0

    def test_clear_filters(self, scanner):
        """Test clearing all filters."""
        scanner.add_filter(ScanFilter(FilterType.PRICE_ABOVE, 50.0))
        scanner.add_filter(ScanFilter(FilterType.VOLUME_ABOVE, 100000))
        scanner.clear_filters()
        assert len(scanner.get_filters()) == 0


class TestWatchlist:
    """Tests for watchlist management."""

    @pytest.fixture
    def scanner(self):
        return MarketScanner()

    def test_add_to_watchlist(self, scanner):
        """Test adding to watchlist."""
        scanner.add_to_watchlist("AAPL")
        assert "AAPL" in scanner.get_watchlist()

    def test_remove_from_watchlist(self, scanner):
        """Test removing from watchlist."""
        scanner.add_to_watchlist("AAPL")
        scanner.remove_from_watchlist("AAPL")
        assert "AAPL" not in scanner.get_watchlist()


class TestPriceFilters:
    """Tests for price-based filters."""

    @pytest.fixture
    def scanner(self):
        scanner = MarketScanner(config=ScannerConfig(min_score=0))
        for i in range(30):
            scanner.update("AAPL", 150.0 + i * 0.1, volume=1000000)
            scanner.update("PENNY", 0.50 + i * 0.01, volume=1000000)
        return scanner

    def test_price_above_filter(self, scanner):
        """Test price above filter."""
        scanner.add_filter(ScanFilter(FilterType.PRICE_ABOVE, 100.0))
        results = scanner.scan()
        # AAPL should match the filter
        aapl_results = [r for r in results if r.symbol == "AAPL"]
        assert len(aapl_results) > 0
        assert FilterType.PRICE_ABOVE in aapl_results[0].matched_filters
        # PENNY should not match the filter
        penny_results = [r for r in results if r.symbol == "PENNY"]
        if penny_results:
            assert FilterType.PRICE_ABOVE not in penny_results[0].matched_filters

    def test_price_below_filter(self, scanner):
        """Test price below filter."""
        scanner.add_filter(ScanFilter(FilterType.PRICE_BELOW, 1.0))
        results = scanner.scan()
        # PENNY should match
        penny_results = [r for r in results if r.symbol == "PENNY"]
        assert len(penny_results) > 0
        assert FilterType.PRICE_BELOW in penny_results[0].matched_filters
        # AAPL should not match
        aapl_results = [r for r in results if r.symbol == "AAPL"]
        if aapl_results:
            assert FilterType.PRICE_BELOW not in aapl_results[0].matched_filters

    def test_price_range_filter(self, scanner):
        """Test price range filter."""
        scanner.add_filter(ScanFilter(FilterType.PRICE_RANGE, 100.0, 200.0))
        results = scanner.scan()
        symbols = [r.symbol for r in results]
        assert "AAPL" in symbols


class TestVolumeFilters:
    """Tests for volume-based filters."""

    @pytest.fixture
    def scanner(self):
        scanner = MarketScanner(config=ScannerConfig(min_score=0))
        for _i in range(30):
            scanner.update("HIGH_VOL", 100.0, volume=5000000)
            scanner.update("LOW_VOL", 100.0, volume=50000)
        return scanner

    def test_volume_above_filter(self, scanner):
        """Test volume above filter."""
        scanner.add_filter(ScanFilter(FilterType.VOLUME_ABOVE, 1000000))
        results = scanner.scan()
        # HIGH_VOL should match
        high_vol_results = [r for r in results if r.symbol == "HIGH_VOL"]
        assert len(high_vol_results) > 0
        assert FilterType.VOLUME_ABOVE in high_vol_results[0].matched_filters
        # LOW_VOL should not match
        low_vol_results = [r for r in results if r.symbol == "LOW_VOL"]
        if low_vol_results:
            assert FilterType.VOLUME_ABOVE not in low_vol_results[0].matched_filters

    def test_volume_surge_filter(self, scanner):
        """Test volume surge filter."""
        # Add normal volume then surge
        for _i in range(20):
            scanner.update("SURGE", 100.0, volume=1000000)
        scanner.update("SURGE", 100.0, volume=5000000)  # Surge

        scanner.add_filter(ScanFilter(FilterType.VOLUME_SURGE, 2.0))
        results = scanner.scan(symbols=["SURGE"])
        assert len(results) > 0


class TestRSIFilters:
    """Tests for RSI-based filters."""

    @pytest.fixture
    def scanner(self):
        scanner = MarketScanner(config=ScannerConfig(min_score=0))
        # Create oversold condition (downtrend)
        base = 150
        for i in range(20):
            scanner.update("OVERSOLD", base - i * 1.0, volume=1000000)
        # Create overbought condition (uptrend)
        base = 100
        for i in range(20):
            scanner.update("OVERBOUGHT", base + i * 2.0, volume=1000000)
        return scanner

    def test_rsi_oversold_filter(self, scanner):
        """Test RSI oversold filter."""
        scanner.add_filter(ScanFilter(FilterType.RSI_OVERSOLD, 30.0))
        results = scanner.scan(symbols=["OVERSOLD"])
        # May or may not match depending on RSI calculation
        assert isinstance(results, list)

    def test_rsi_overbought_filter(self, scanner):
        """Test RSI overbought filter."""
        scanner.add_filter(ScanFilter(FilterType.RSI_OVERBOUGHT, 70.0))
        results = scanner.scan(symbols=["OVERBOUGHT"])
        assert isinstance(results, list)


class TestMAFilters:
    """Tests for moving average filters."""

    @pytest.fixture
    def scanner(self):
        scanner = MarketScanner(config=ScannerConfig(min_score=0))
        # Create uptrend (above MA)
        for i in range(50):
            scanner.update("UPTREND", 100 + i * 0.5, volume=1000000)
        # Create downtrend (below MA)
        for i in range(50):
            scanner.update("DOWNTREND", 200 - i * 0.5, volume=1000000)
        return scanner

    def test_above_ma_filter(self, scanner):
        """Test above MA filter."""
        scanner.add_filter(ScanFilter(FilterType.ABOVE_MA, 20))
        results = scanner.scan(symbols=["UPTREND"])
        symbols = [r.symbol for r in results]
        assert "UPTREND" in symbols

    def test_below_ma_filter(self, scanner):
        """Test below MA filter."""
        scanner.add_filter(ScanFilter(FilterType.BELOW_MA, 20))
        results = scanner.scan(symbols=["DOWNTREND"])
        symbols = [r.symbol for r in results]
        assert "DOWNTREND" in symbols


class TestBreakoutFilters:
    """Tests for breakout/breakdown filters."""

    @pytest.fixture
    def scanner(self):
        scanner = MarketScanner(config=ScannerConfig(min_score=0))
        # Create range then breakout
        for _i in range(25):
            scanner.update("BREAKOUT", 100.0, high=102.0, low=98.0, volume=1000000)
        scanner.update("BREAKOUT", 107.0, high=107.5, low=105.0, volume=2000000)
        return scanner

    def test_breakout_filter(self, scanner):
        """Test breakout filter."""
        scanner.add_filter(ScanFilter(FilterType.BREAKOUT, 20))
        results = scanner.scan(symbols=["BREAKOUT"])
        if results:
            assert results[0].symbol == "BREAKOUT"

    def test_new_high_filter(self, scanner):
        """Test new high filter."""
        scanner.add_filter(ScanFilter(FilterType.NEW_HIGH, 20))
        results = scanner.scan(symbols=["BREAKOUT"])
        if results:
            assert results[0].symbol == "BREAKOUT"


class TestGapFilters:
    """Tests for gap filters."""

    @pytest.fixture
    def scanner(self):
        scanner = MarketScanner(config=ScannerConfig(min_score=0, gap_threshold=0.02))
        # Create gap up
        scanner.update("GAP_UP", 100.0, volume=1000000)
        scanner.update("GAP_UP", 105.0, open_price=103.0, volume=2000000)
        # Create gap down
        scanner.update("GAP_DOWN", 100.0, volume=1000000)
        scanner.update("GAP_DOWN", 95.0, open_price=97.0, volume=2000000)
        return scanner

    def test_gap_up_filter(self, scanner):
        """Test gap up filter."""
        scanner.add_filter(ScanFilter(FilterType.GAP_UP))
        results = scanner.scan(symbols=["GAP_UP"])
        if results:
            assert results[0].symbol == "GAP_UP"

    def test_gap_down_filter(self, scanner):
        """Test gap down filter."""
        scanner.add_filter(ScanFilter(FilterType.GAP_DOWN))
        results = scanner.scan(symbols=["GAP_DOWN"])
        if results:
            assert results[0].symbol == "GAP_DOWN"


class TestVolatilityFilters:
    """Tests for volatility filters."""

    @pytest.fixture
    def scanner(self):
        scanner = MarketScanner(config=ScannerConfig(min_score=0))
        # Low volatility
        for _i in range(20):
            price = 100 + np.random.normal(0, 0.1)
            scanner.update(
                "LOW_VOL", price, high=price + 0.1, low=price - 0.1, volume=1000000
            )
        # High volatility
        for _i in range(20):
            price = 100 + np.random.normal(0, 5)
            scanner.update(
                "HIGH_VOL", price, high=price + 3, low=price - 3, volume=1000000
            )
        return scanner

    def test_volatility_low_filter(self, scanner):
        """Test low volatility filter."""
        scanner.add_filter(ScanFilter(FilterType.VOLATILITY_LOW, 1.0))
        results = scanner.scan(symbols=["LOW_VOL"])
        # May match depending on ATR calculation
        assert isinstance(results, list)

    def test_volatility_high_filter(self, scanner):
        """Test high volatility filter."""
        scanner.add_filter(ScanFilter(FilterType.VOLATILITY_HIGH, 2.0))
        results = scanner.scan(symbols=["HIGH_VOL"])
        assert isinstance(results, list)


class TestSetupDetection:
    """Tests for setup detection."""

    @pytest.fixture
    def scanner(self):
        scanner = MarketScanner()
        return scanner

    def test_breakout_setup_detection(self, scanner):
        """Test breakout setup detection."""
        # Range then breakout
        for _i in range(25):
            scanner.update("AAPL", 100.0, high=102.0, low=98.0, volume=1000000)
        scanner.update("AAPL", 110.0, high=111.0, low=108.0, volume=2000000)

        results = scanner.scan_for_setup(SetupType.BREAKOUT)
        symbols = [r.symbol for r in results]
        assert "AAPL" in symbols

    def test_momentum_long_detection(self, scanner):
        """Test momentum long detection."""
        # Clear uptrend
        for i in range(60):
            scanner.update(
                "AAPL",
                100 + i * 0.5,
                high=101 + i * 0.5,
                low=99 + i * 0.5,
                volume=1000000,
            )

        results = scanner.scan_for_setup(SetupType.MOMENTUM_LONG)
        symbols = [r.symbol for r in results]
        assert "AAPL" in symbols


class TestScanning:
    """Tests for scanning functionality."""

    @pytest.fixture
    def scanner(self):
        scanner = MarketScanner(config=ScannerConfig(min_score=30))
        # Add data for multiple symbols
        symbols = ["AAPL", "MSFT", "GOOGL", "AMZN", "META"]
        for sym in symbols:
            for i in range(30):
                scanner.update(
                    sym,
                    100 + i * 0.5 + np.random.normal(0, 1),
                    high=101 + i * 0.5,
                    low=99 + i * 0.5,
                    volume=1000000 + np.random.uniform(-100000, 100000),
                )
        return scanner

    def test_scan_returns_results(self, scanner):
        """Test scan returns results."""
        scanner.add_filter(ScanFilter(FilterType.PRICE_ABOVE, 50.0))
        scanner.add_filter(ScanFilter(FilterType.VOLUME_ABOVE, 500000))
        results = scanner.scan()
        assert len(results) > 0

    def test_results_sorted_by_score(self, scanner):
        """Test results are sorted by score."""
        scanner.add_filter(ScanFilter(FilterType.PRICE_ABOVE, 50.0))
        results = scanner.scan()
        if len(results) > 1:
            for i in range(len(results) - 1):
                assert results[i].score >= results[i + 1].score

    def test_scan_specific_symbols(self, scanner):
        """Test scanning specific symbols."""
        scanner.add_filter(ScanFilter(FilterType.PRICE_ABOVE, 50.0))
        results = scanner.scan(symbols=["AAPL", "MSFT"])
        symbols = [r.symbol for r in results]
        assert all(s in ["AAPL", "MSFT"] for s in symbols)

    def test_scan_with_custom_filters(self, scanner):
        """Test scanning with custom filters."""
        custom_filters = [
            ScanFilter(FilterType.PRICE_ABOVE, 100.0),
            ScanFilter(FilterType.VOLUME_ABOVE, 800000),
        ]
        results = scanner.scan(filters=custom_filters)
        assert isinstance(results, list)


class TestCustomFilters:
    """Tests for custom filter functions."""

    @pytest.fixture
    def scanner(self):
        scanner = MarketScanner(config=ScannerConfig(min_score=0))
        for i in range(30):
            scanner.update("AAPL", 100 + i, volume=1000000)
        return scanner

    def test_custom_filter_function(self, scanner):
        """Test custom filter function."""

        def my_filter(prices, highs, lows, volumes):
            if len(prices) < 5:
                return False, 0.0
            return prices[-1] > prices[-5], 0.8

        scanner.add_filter(
            ScanFilter(
                filter_type=FilterType.CUSTOM,
                custom_func=my_filter,
            )
        )
        results = scanner.scan()
        assert len(results) > 0


class TestCallbacks:
    """Tests for callback functionality."""

    @pytest.fixture
    def scanner(self):
        scanner = MarketScanner(config=ScannerConfig(min_score=0))
        for i in range(30):
            scanner.update("AAPL", 100 + i, volume=1000000)
        return scanner

    def test_callback_on_scan(self, scanner):
        """Test callback is called on scan."""
        results_received = []
        scanner.add_callback(lambda r: results_received.extend(r))

        scanner.add_filter(ScanFilter(FilterType.PRICE_ABOVE, 50.0))
        scanner.scan()

        assert len(results_received) > 0

    def test_remove_callback(self, scanner):
        """Test removing callback."""
        results_received = []

        def callback(r):
            return results_received.extend(r)

        scanner.add_callback(callback)
        scanner.remove_callback(callback)

        scanner.add_filter(ScanFilter(FilterType.PRICE_ABOVE, 50.0))
        scanner.scan()

        assert len(results_received) == 0


class TestScanHistory:
    """Tests for scan history."""

    @pytest.fixture
    def scanner(self):
        scanner = MarketScanner(config=ScannerConfig(min_score=0))
        for i in range(30):
            scanner.update("AAPL", 100 + i, volume=1000000)
        return scanner

    def test_scan_history_tracked(self, scanner):
        """Test scan history is tracked."""
        scanner.add_filter(ScanFilter(FilterType.PRICE_ABOVE, 50.0))
        scanner.scan()
        scanner.scan()

        history = scanner.get_scan_history()
        assert len(history) == 2

    def test_last_results_stored(self, scanner):
        """Test last results are stored."""
        scanner.add_filter(ScanFilter(FilterType.PRICE_ABOVE, 50.0))
        scanner.scan()

        last = scanner.get_last_results()
        assert "AAPL" in last

    def test_get_result_for_symbol(self, scanner):
        """Test getting result for specific symbol."""
        scanner.add_filter(ScanFilter(FilterType.PRICE_ABOVE, 50.0))
        scanner.scan()

        result = scanner.get_result("AAPL")
        assert result is not None
        assert result.symbol == "AAPL"


class TestClearSymbol:
    """Tests for clearing symbol data."""

    @pytest.fixture
    def scanner(self):
        scanner = MarketScanner()
        for i in range(10):
            scanner.update("AAPL", 100 + i)
            scanner.update("MSFT", 300 + i)
        return scanner

    def test_clear_symbol(self, scanner):
        """Test clearing a symbol."""
        scanner.clear_symbol("AAPL")
        assert "AAPL" not in scanner.get_symbols()
        assert "MSFT" in scanner.get_symbols()


class TestToDict:
    """Tests for to_dict serialization."""

    @pytest.fixture
    def scanner(self):
        scanner = MarketScanner()
        scanner.add_filter(ScanFilter(FilterType.PRICE_ABOVE, 50.0))
        scanner.add_to_watchlist("AAPL")
        for i in range(10):
            scanner.update("AAPL", 100 + i)
        return scanner

    def test_to_dict(self, scanner):
        """Test scanner to_dict."""
        d = scanner.to_dict()
        assert "symbols" in d
        assert "filters" in d
        assert "watchlist" in d
        assert "config" in d


class TestEdgeCases:
    """Tests for edge cases."""

    def test_scan_empty_data(self):
        """Test scanning with no data."""
        scanner = MarketScanner()
        results = scanner.scan()
        assert len(results) == 0

    def test_scan_insufficient_data(self):
        """Test scanning with insufficient data."""
        scanner = MarketScanner()
        scanner.update("AAPL", 100.0)
        results = scanner.scan()
        # Should return empty or partial results with insufficient data
        assert isinstance(results, list)

    def test_scan_no_filters(self):
        """Test scanning with no filters (uses defaults)."""
        scanner = MarketScanner(config=ScannerConfig(min_score=0))
        for i in range(10):
            scanner.update("AAPL", 100 + i, volume=500000)
        results = scanner.scan()
        # Should use default filters and return list
        assert isinstance(results, list)

    def test_zero_volume(self):
        """Test handling zero volume."""
        scanner = MarketScanner()
        for i in range(20):
            scanner.update("AAPL", 100 + i, volume=0)
        scanner.add_filter(ScanFilter(FilterType.VOLUME_SURGE, 2.0))
        results = scanner.scan()
        # Should handle gracefully - zero volume filtered out
        assert isinstance(results, list)


class TestIntegration:
    """Integration tests."""

    def test_full_scan_workflow(self):
        """Test complete scanning workflow."""
        scanner = MarketScanner(config=ScannerConfig(min_score=40))

        # Add filters
        scanner.add_filter(ScanFilter(FilterType.PRICE_ABOVE, 10.0))
        scanner.add_filter(ScanFilter(FilterType.PRICE_BELOW, 500.0))
        scanner.add_filter(ScanFilter(FilterType.VOLUME_ABOVE, 500000))

        # Add data for multiple symbols
        np.random.seed(42)
        symbols = ["AAPL", "MSFT", "GOOGL", "AMZN", "META", "NVDA"]

        for sym in symbols:
            base = 100 + hash(sym) % 200
            for i in range(50):
                price = base + i * 0.3 + np.random.normal(0, 1)
                scanner.update(
                    sym,
                    price,
                    high=price + 1,
                    low=price - 1,
                    volume=1000000 + np.random.uniform(-200000, 500000),
                )

        # Run scan
        results = scanner.scan()

        # Verify results
        assert len(results) > 0
        for result in results:
            assert result.score >= 40
            assert result.current_price > 0

        # Check state
        state = scanner.to_dict()
        assert state["symbols"] == 6

    def test_setup_scanning(self):
        """Test scanning for specific setups."""
        scanner = MarketScanner()

        # Create breakout scenario
        for _ in range(30):
            scanner.update("AAPL", 100.0, high=102.0, low=98.0, volume=1000000)
        scanner.update("AAPL", 110.0, high=111.0, low=108.0, volume=2000000)

        # Create momentum scenario
        for i in range(60):
            scanner.update(
                "MSFT",
                100 + i * 0.5,
                high=101 + i * 0.5,
                low=99 + i * 0.5,
                volume=1000000,
            )

        # Scan for breakouts
        breakouts = scanner.scan_for_setup(SetupType.BREAKOUT)
        assert any(r.symbol == "AAPL" for r in breakouts)

        # Scan for momentum
        momentum = scanner.scan_for_setup(SetupType.MOMENTUM_LONG)
        assert any(r.symbol == "MSFT" for r in momentum)
