"""
Tests for Liquidity Analyzer Module
===================================
Comprehensive tests for liquidity analysis and slippage estimation.
"""

import pytest
from datetime import datetime, timedelta
import numpy as np

from src.liquidity import (
    LiquidityAnalyzer,
    LiquidityLevel,
    Quote,
    OrderBook,
    OrderBookLevel,
    SlippageEstimate,
    LiquidityMetrics,
    VolumeProfile
)


# ==================== Quote Tests ====================

class TestQuote:
    """Test Quote dataclass."""

    def test_quote_creation(self):
        """Test basic quote creation."""
        quote = Quote(
            symbol="AAPL",
            bid=150.00,
            ask=150.05,
            bid_size=100,
            ask_size=150
        )

        assert quote.symbol == "AAPL"
        assert quote.bid == 150.00
        assert quote.ask == 150.05
        assert quote.bid_size == 100
        assert quote.ask_size == 150

    def test_mid_price(self):
        """Test mid price calculation."""
        quote = Quote(
            symbol="AAPL",
            bid=150.00,
            ask=150.10,
            bid_size=100,
            ask_size=100
        )

        assert quote.mid_price == 150.05

    def test_spread(self):
        """Test spread calculation."""
        quote = Quote(
            symbol="AAPL",
            bid=150.00,
            ask=150.05,
            bid_size=100,
            ask_size=100
        )

        assert quote.spread == pytest.approx(0.05)

    def test_spread_bps(self):
        """Test spread in basis points."""
        quote = Quote(
            symbol="AAPL",
            bid=100.00,
            ask=100.10,
            bid_size=100,
            ask_size=100
        )

        # Spread = 0.10, mid = 100.05
        # bps = (0.10 / 100.05) * 10000 ≈ 9.995
        assert quote.spread_bps == pytest.approx(9.995, rel=0.01)

    def test_spread_bps_zero_price(self):
        """Test spread bps with zero price."""
        quote = Quote(
            symbol="AAPL",
            bid=0.0,
            ask=0.0,
            bid_size=100,
            ask_size=100
        )

        assert quote.spread_bps == 0

    def test_spread_pct(self):
        """Test spread percentage."""
        quote = Quote(
            symbol="AAPL",
            bid=100.00,
            ask=101.00,
            bid_size=100,
            ask_size=100
        )

        # Spread = 1.00, mid = 100.50
        # pct = (1.00 / 100.50) * 100 ≈ 0.995%
        assert quote.spread_pct == pytest.approx(0.995, rel=0.01)

    def test_quote_to_dict(self):
        """Test quote serialization."""
        quote = Quote(
            symbol="AAPL",
            bid=150.00,
            ask=150.05,
            bid_size=100,
            ask_size=150
        )

        data = quote.to_dict()

        assert data["symbol"] == "AAPL"
        assert data["bid"] == 150.00
        assert data["ask"] == 150.05
        assert "spread" in data
        assert "spread_bps" in data


# ==================== OrderBook Tests ====================

class TestOrderBook:
    """Test OrderBook dataclass."""

    def test_orderbook_creation(self):
        """Test basic order book creation."""
        book = OrderBook(symbol="AAPL")

        assert book.symbol == "AAPL"
        assert len(book.bids) == 0
        assert len(book.asks) == 0

    def test_orderbook_with_levels(self):
        """Test order book with bid/ask levels."""
        book = OrderBook(
            symbol="AAPL",
            bids=[
                OrderBookLevel(150.00, 100),
                OrderBookLevel(149.95, 200),
                OrderBookLevel(149.90, 300)
            ],
            asks=[
                OrderBookLevel(150.05, 150),
                OrderBookLevel(150.10, 250),
                OrderBookLevel(150.15, 350)
            ]
        )

        assert book.best_bid == 150.00
        assert book.best_ask == 150.05
        assert book.mid_price == 150.025
        assert book.spread == pytest.approx(0.05)

    def test_total_depth(self):
        """Test total depth calculation."""
        book = OrderBook(
            symbol="AAPL",
            bids=[
                OrderBookLevel(150.00, 100),
                OrderBookLevel(149.95, 200)
            ],
            asks=[
                OrderBookLevel(150.05, 150),
                OrderBookLevel(150.10, 250)
            ]
        )

        assert book.total_bid_depth == 300
        assert book.total_ask_depth == 400

    def test_imbalance(self):
        """Test order book imbalance."""
        book = OrderBook(
            symbol="AAPL",
            bids=[OrderBookLevel(150.00, 300)],
            asks=[OrderBookLevel(150.05, 100)]
        )

        # Imbalance = (300 - 100) / 400 = 0.5
        assert book.imbalance == 0.5

    def test_imbalance_empty_book(self):
        """Test imbalance with empty book."""
        book = OrderBook(symbol="AAPL")

        assert book.imbalance == 0

    def test_vwap_for_size_buy(self):
        """Test VWAP calculation for buy order."""
        book = OrderBook(
            symbol="AAPL",
            bids=[],
            asks=[
                OrderBookLevel(150.05, 100),  # Level 1
                OrderBookLevel(150.10, 200),  # Level 2
                OrderBookLevel(150.15, 300)   # Level 3
            ]
        )

        # Buy 150 shares: 100@150.05 + 50@150.10
        # VWAP = (100*150.05 + 50*150.10) / 150
        vwap = book.vwap_for_size(150, "buy")

        expected = (100 * 150.05 + 50 * 150.10) / 150
        assert vwap == pytest.approx(expected)

    def test_vwap_for_size_sell(self):
        """Test VWAP calculation for sell order."""
        book = OrderBook(
            symbol="AAPL",
            bids=[
                OrderBookLevel(150.00, 100),
                OrderBookLevel(149.95, 200),
                OrderBookLevel(149.90, 300)
            ],
            asks=[]
        )

        # Sell 150 shares: 100@150.00 + 50@149.95
        vwap = book.vwap_for_size(150, "sell")

        expected = (100 * 150.00 + 50 * 149.95) / 150
        assert vwap == pytest.approx(expected)

    def test_vwap_insufficient_liquidity(self):
        """Test VWAP with insufficient liquidity."""
        book = OrderBook(
            symbol="AAPL",
            bids=[],
            asks=[OrderBookLevel(150.05, 100)]
        )

        vwap = book.vwap_for_size(200, "buy")

        assert vwap is None

    def test_depth_at_price(self):
        """Test depth at price level."""
        book = OrderBook(
            symbol="AAPL",
            bids=[
                OrderBookLevel(150.00, 100),
                OrderBookLevel(149.95, 200),
                OrderBookLevel(149.90, 300)
            ],
            asks=[]
        )

        depth = book.depth_at_price(149.95, "bid")

        # Cumulative at 149.95+: 100 + 200 = 300
        assert depth == 300

    def test_orderbook_to_dict(self):
        """Test order book serialization."""
        book = OrderBook(
            symbol="AAPL",
            bids=[OrderBookLevel(150.00, 100)],
            asks=[OrderBookLevel(150.05, 150)]
        )

        data = book.to_dict()

        assert data["symbol"] == "AAPL"
        assert data["best_bid"] == 150.00
        assert data["best_ask"] == 150.05
        assert "imbalance" in data


# ==================== SlippageEstimate Tests ====================

class TestSlippageEstimate:
    """Test SlippageEstimate dataclass."""

    def test_slippage_creation(self):
        """Test slippage estimate creation."""
        estimate = SlippageEstimate(
            symbol="AAPL",
            side="buy",
            size=1000,
            reference_price=150.00,
            expected_fill_price=150.10,
            slippage_absolute=0.10,
            slippage_bps=6.67,
            slippage_pct=0.0667,
            market_impact=2.0,
            confidence=0.8,
            method="book"
        )

        assert estimate.symbol == "AAPL"
        assert estimate.slippage_bps == 6.67

    def test_slippage_to_dict(self):
        """Test slippage serialization."""
        estimate = SlippageEstimate(
            symbol="AAPL",
            side="buy",
            size=1000,
            reference_price=150.00,
            expected_fill_price=150.10,
            slippage_absolute=0.10,
            slippage_bps=6.67,
            slippage_pct=0.0667,
            market_impact=2.0,
            confidence=0.8,
            method="book"
        )

        data = estimate.to_dict()

        assert data["symbol"] == "AAPL"
        assert data["slippage_bps"] == 6.67
        assert data["method"] == "book"


# ==================== LiquidityMetrics Tests ====================

class TestLiquidityMetrics:
    """Test LiquidityMetrics dataclass."""

    def test_metrics_creation(self):
        """Test metrics creation."""
        metrics = LiquidityMetrics(
            symbol="AAPL",
            spread_avg=0.05,
            spread_bps_avg=3.3,
            spread_std=0.02,
            volume_avg=5000000,
            volume_std=1000000,
            depth_bid_avg=50000,
            depth_ask_avg=48000,
            imbalance_avg=0.02,
            liquidity_score=85,
            liquidity_level=LiquidityLevel.HIGHLY_LIQUID
        )

        assert metrics.liquidity_score == 85
        assert metrics.liquidity_level == LiquidityLevel.HIGHLY_LIQUID

    def test_metrics_to_dict(self):
        """Test metrics serialization."""
        metrics = LiquidityMetrics(
            symbol="AAPL",
            spread_avg=0.05,
            spread_bps_avg=3.3,
            spread_std=0.02,
            volume_avg=5000000,
            volume_std=1000000,
            depth_bid_avg=50000,
            depth_ask_avg=48000,
            imbalance_avg=0.02,
            liquidity_score=85,
            liquidity_level=LiquidityLevel.HIGHLY_LIQUID
        )

        data = metrics.to_dict()

        assert data["liquidity_score"] == 85
        assert data["liquidity_level"] == "highly_liquid"


# ==================== VolumeProfile Tests ====================

class TestVolumeProfile:
    """Test VolumeProfile dataclass."""

    def test_profile_creation(self):
        """Test profile creation."""
        profile = VolumeProfile(
            symbol="AAPL",
            price_levels=[149.0, 150.0, 151.0],
            volumes=[1000, 5000, 2000],
            poc=150.0,
            value_area_high=151.0,
            value_area_low=149.5,
            total_volume=8000
        )

        assert profile.poc == 150.0
        assert profile.total_volume == 8000

    def test_profile_to_dict(self):
        """Test profile serialization."""
        profile = VolumeProfile(
            symbol="AAPL",
            price_levels=[149.0, 150.0, 151.0],
            volumes=[1000, 5000, 2000],
            poc=150.0,
            value_area_high=151.0,
            value_area_low=149.5,
            total_volume=8000
        )

        data = profile.to_dict()

        assert data["poc"] == 150.0
        assert data["num_levels"] == 3


# ==================== LiquidityAnalyzer Tests ====================

class TestLiquidityAnalyzerQuotes:
    """Test quote handling in analyzer."""

    def test_analyzer_creation(self):
        """Test analyzer initialization."""
        analyzer = LiquidityAnalyzer()

        assert len(analyzer.get_symbols()) == 0

    def test_add_quote(self):
        """Test adding a quote."""
        analyzer = LiquidityAnalyzer()
        quote = Quote("AAPL", 150.00, 150.05, 100, 150)

        analyzer.add_quote(quote)

        assert "AAPL" in analyzer.get_symbols()

    def test_add_quotes(self):
        """Test adding multiple quotes."""
        analyzer = LiquidityAnalyzer()
        quotes = [
            Quote("AAPL", 150.00, 150.05, 100, 150),
            Quote("AAPL", 150.01, 150.06, 100, 150),
            Quote("GOOGL", 2800.00, 2800.50, 50, 50)
        ]

        analyzer.add_quotes(quotes)

        symbols = analyzer.get_symbols()
        assert "AAPL" in symbols
        assert "GOOGL" in symbols


class TestLiquidityAnalyzerSpread:
    """Test spread analysis."""

    def test_get_spread_metrics(self):
        """Test spread metrics calculation."""
        analyzer = LiquidityAnalyzer()

        # Add quotes with varying spreads
        for i in range(10):
            spread = 0.05 + i * 0.01
            analyzer.add_quote(Quote(
                "AAPL",
                150.00,
                150.00 + spread,
                100,
                100
            ))

        metrics = analyzer.get_spread_metrics("AAPL")

        assert metrics["symbol"] == "AAPL"
        assert metrics["count"] == 10
        assert "spread_mean" in metrics
        assert "spread_bps_mean" in metrics

    def test_get_spread_metrics_no_data(self):
        """Test spread metrics with no data."""
        analyzer = LiquidityAnalyzer()

        metrics = analyzer.get_spread_metrics("AAPL")

        assert "error" in metrics

    def test_spread_percentiles(self):
        """Test spread percentile calculation."""
        analyzer = LiquidityAnalyzer(spread_percentiles=(50, 90, 99))

        for i in range(100):
            analyzer.add_quote(Quote(
                "AAPL",
                150.00,
                150.00 + (i / 100),
                100,
                100
            ))

        metrics = analyzer.get_spread_metrics("AAPL")

        assert "spread_p50" in metrics
        assert "spread_p90" in metrics
        assert "spread_p99" in metrics

    def test_spread_time_series(self):
        """Test spread time series."""
        analyzer = LiquidityAnalyzer()

        for i in range(20):
            analyzer.add_quote(Quote(
                "AAPL",
                150.00,
                150.05 + i * 0.01,
                100,
                100
            ))

        series = analyzer.get_spread_time_series("AAPL", window=10)

        assert len(series) == 10
        assert "spread" in series[0]
        assert "spread_bps" in series[0]


class TestLiquidityAnalyzerVolume:
    """Test volume analysis."""

    def test_add_volume(self):
        """Test adding volume data."""
        analyzer = LiquidityAnalyzer()

        analyzer.add_volume("AAPL", 5000000)
        analyzer.add_volume("AAPL", 6000000)

        metrics = analyzer.get_volume_metrics("AAPL")

        assert metrics["count"] == 2
        assert metrics["volume_mean"] == 5500000

    def test_get_adv(self):
        """Test ADV calculation."""
        analyzer = LiquidityAnalyzer(adv_window=5)

        for vol in [1000000, 2000000, 3000000, 4000000, 5000000]:
            analyzer.add_volume("AAPL", vol)

        adv = analyzer.get_adv("AAPL")

        assert adv == 3000000  # Average of all 5

    def test_get_adv_no_data(self):
        """Test ADV with no data."""
        analyzer = LiquidityAnalyzer()

        adv = analyzer.get_adv("AAPL")

        assert adv == 0

    def test_relative_volume(self):
        """Test relative volume calculation."""
        analyzer = LiquidityAnalyzer(adv_window=5)

        for _ in range(5):
            analyzer.add_volume("AAPL", 1000000)

        relative = analyzer.get_relative_volume("AAPL", 2000000)

        assert relative == 2.0

    def test_relative_volume_no_adv(self):
        """Test relative volume with no ADV."""
        analyzer = LiquidityAnalyzer()

        relative = analyzer.get_relative_volume("AAPL", 1000000)

        assert relative == 0


class TestLiquidityAnalyzerSlippage:
    """Test slippage estimation."""

    def test_estimate_from_book(self):
        """Test slippage estimation from order book."""
        analyzer = LiquidityAnalyzer()

        # Set up complete order book with both bids and asks
        book = OrderBook(
            symbol="AAPL",
            bids=[
                OrderBookLevel(150.00, 500),
                OrderBookLevel(149.95, 500),
                OrderBookLevel(149.90, 500)
            ],
            asks=[
                OrderBookLevel(150.05, 500),
                OrderBookLevel(150.10, 500),
                OrderBookLevel(150.15, 500)
            ]
        )
        analyzer.update_order_book(book)

        # Add quote for mid price reference
        analyzer.add_quote(Quote("AAPL", 150.00, 150.05, 100, 500))

        estimate = analyzer.estimate_slippage("AAPL", 600, "buy", method="book")

        assert estimate.symbol == "AAPL"
        assert estimate.side == "buy"
        assert estimate.method == "book"
        assert estimate.slippage_bps > 0

    def test_estimate_from_model(self):
        """Test slippage estimation from model."""
        analyzer = LiquidityAnalyzer()

        # Add minimal quote data
        analyzer.add_quote(Quote("AAPL", 150.00, 150.05, 100, 100))
        analyzer.add_volume("AAPL", 1000000)

        estimate = analyzer.estimate_slippage("AAPL", 1000, "buy", method="model")

        assert estimate.method == "model"
        assert estimate.slippage_bps >= 0

    def test_estimate_from_history(self):
        """Test slippage estimation from historical trades."""
        analyzer = LiquidityAnalyzer()

        # Record historical trades
        for i in range(20):
            analyzer.record_trade(
                "AAPL",
                "buy",
                size=100 * (i + 1),
                price=150.00 + 0.01 * (i + 1),
                reference_price=150.00
            )

        analyzer.add_quote(Quote("AAPL", 150.00, 150.05, 100, 100))

        estimate = analyzer.estimate_slippage("AAPL", 500, "buy", method="historical")

        assert estimate.method == "historical"

    def test_estimate_auto_method(self):
        """Test automatic method selection."""
        analyzer = LiquidityAnalyzer()

        # Only quotes - should use model
        analyzer.add_quote(Quote("AAPL", 150.00, 150.05, 100, 100))

        estimate = analyzer.estimate_slippage("AAPL", 100, "buy", method="auto")

        assert estimate.method in ["book", "model", "historical"]

    def test_estimate_buy_vs_sell(self):
        """Test slippage differs by side."""
        analyzer = LiquidityAnalyzer()
        analyzer.add_quote(Quote("AAPL", 150.00, 150.05, 100, 100))
        analyzer.add_volume("AAPL", 1000000)

        buy_estimate = analyzer.estimate_slippage("AAPL", 1000, "buy")
        sell_estimate = analyzer.estimate_slippage("AAPL", 1000, "sell")

        # Both should have positive slippage
        assert buy_estimate.slippage_bps >= 0
        assert sell_estimate.slippage_bps >= 0


class TestLiquidityAnalyzerMetrics:
    """Test liquidity metrics calculation."""

    def test_get_liquidity_metrics(self):
        """Test comprehensive metrics."""
        analyzer = LiquidityAnalyzer()

        # Add data
        for _ in range(10):
            analyzer.add_quote(Quote("AAPL", 150.00, 150.05, 100, 100))
            analyzer.add_volume("AAPL", 5000000)

        metrics = analyzer.get_liquidity_metrics("AAPL")

        assert metrics.symbol == "AAPL"
        assert metrics.liquidity_score >= 0
        assert metrics.liquidity_score <= 100
        assert isinstance(metrics.liquidity_level, LiquidityLevel)

    def test_liquidity_score_highly_liquid(self):
        """Test high liquidity score."""
        analyzer = LiquidityAnalyzer()

        # Very tight spread, high volume
        for _ in range(10):
            analyzer.add_quote(Quote("AAPL", 150.00, 150.01, 10000, 10000))
            analyzer.add_volume("AAPL", 50000000)

        # Add deep order book
        book = OrderBook(
            symbol="AAPL",
            bids=[OrderBookLevel(149.99, 500000)],
            asks=[OrderBookLevel(150.01, 500000)]
        )
        analyzer.update_order_book(book)

        metrics = analyzer.get_liquidity_metrics("AAPL")

        assert metrics.liquidity_score >= 70
        assert metrics.liquidity_level in [LiquidityLevel.HIGHLY_LIQUID, LiquidityLevel.LIQUID]

    def test_liquidity_score_illiquid(self):
        """Test low liquidity score."""
        analyzer = LiquidityAnalyzer()

        # Wide spread, low volume
        for _ in range(10):
            analyzer.add_quote(Quote("PENNY", 1.00, 1.50, 100, 100))
            analyzer.add_volume("PENNY", 1000)

        metrics = analyzer.get_liquidity_metrics("PENNY")

        assert metrics.liquidity_score < 50

    def test_compare_liquidity(self):
        """Test comparing liquidity across symbols."""
        analyzer = LiquidityAnalyzer()

        # Liquid stock
        for _ in range(10):
            analyzer.add_quote(Quote("AAPL", 150.00, 150.02, 1000, 1000))
            analyzer.add_volume("AAPL", 10000000)

        # Illiquid stock
        for _ in range(10):
            analyzer.add_quote(Quote("PENNY", 1.00, 1.10, 100, 100))
            analyzer.add_volume("PENNY", 10000)

        comparison = analyzer.compare_liquidity(["AAPL", "PENNY"])

        assert len(comparison) == 2
        # AAPL should be more liquid
        assert comparison[0]["symbol"] == "AAPL"


class TestLiquidityAnalyzerExecution:
    """Test execution optimization."""

    def test_optimal_order_size(self):
        """Test optimal order size calculation."""
        analyzer = LiquidityAnalyzer()

        analyzer.add_quote(Quote("AAPL", 150.00, 150.05, 100, 100))
        analyzer.add_volume("AAPL", 1000000)

        result = analyzer.optimal_order_size(
            "AAPL",
            target_value=1000000,  # $1M
            max_slippage_bps=10,
            max_participation=0.05
        )

        assert result["symbol"] == "AAPL"
        assert result["optimal_size"] > 0
        assert result["optimal_size"] <= result["target_shares"]
        assert "binding_constraint" in result

    def test_twap_schedule(self):
        """Test TWAP schedule generation."""
        analyzer = LiquidityAnalyzer()

        schedule = analyzer.twap_schedule(
            "AAPL",
            total_size=10000,
            duration_minutes=60,
            interval_minutes=10
        )

        assert len(schedule) == 6  # 60/10
        assert schedule[-1]["cumulative_size"] == 10000
        assert schedule[-1]["pct_complete"] == 100.0

    def test_twap_schedule_single_interval(self):
        """Test TWAP with short duration."""
        analyzer = LiquidityAnalyzer()

        schedule = analyzer.twap_schedule(
            "AAPL",
            total_size=1000,
            duration_minutes=5,
            interval_minutes=10
        )

        assert len(schedule) == 1
        assert schedule[0]["size"] == 1000

    def test_vwap_schedule(self):
        """Test VWAP schedule generation."""
        analyzer = LiquidityAnalyzer()

        volume_profile = [100, 200, 300, 200, 100]  # Total = 900

        schedule = analyzer.vwap_schedule(
            "AAPL",
            total_size=9000,
            volume_profile=volume_profile
        )

        assert len(schedule) == 5
        # First interval: 100/900 * 9000 = 1000
        assert schedule[0]["size"] == pytest.approx(1000, rel=0.01)
        # Third interval (highest): 300/900 * 9000 = 3000
        assert schedule[2]["size"] == pytest.approx(3000, rel=0.01)

    def test_vwap_schedule_empty_profile(self):
        """Test VWAP with empty profile falls back to TWAP."""
        analyzer = LiquidityAnalyzer()

        schedule = analyzer.vwap_schedule(
            "AAPL",
            total_size=1000,
            volume_profile=[]
        )

        assert len(schedule) > 0


class TestLiquidityAnalyzerVolumeProfile:
    """Test volume profile calculation."""

    def test_calculate_volume_profile(self):
        """Test basic volume profile."""
        analyzer = LiquidityAnalyzer()

        prices = [149.0, 149.5, 150.0, 150.0, 150.0, 150.5, 151.0]
        volumes = [1000, 1500, 3000, 3000, 3000, 2000, 1000]

        profile = analyzer.calculate_volume_profile(
            "AAPL",
            prices,
            volumes,
            num_bins=10
        )

        assert profile.symbol == "AAPL"
        assert profile.total_volume == sum(volumes)
        # POC should be near 150.0 where volume is highest
        assert 149.5 <= profile.poc <= 150.5

    def test_calculate_volume_profile_empty(self):
        """Test volume profile with empty data."""
        analyzer = LiquidityAnalyzer()

        profile = analyzer.calculate_volume_profile("AAPL", [], [])

        assert profile.total_volume == 0
        assert profile.poc == 0

    def test_calculate_volume_profile_single_price(self):
        """Test volume profile with single price."""
        analyzer = LiquidityAnalyzer()

        prices = [150.0, 150.0, 150.0]
        volumes = [1000, 2000, 1500]

        profile = analyzer.calculate_volume_profile("AAPL", prices, volumes)

        assert profile.poc == 150.0
        assert profile.total_volume == 4500

    def test_value_area(self):
        """Test value area calculation."""
        analyzer = LiquidityAnalyzer()

        # Create profile with concentrated volume
        prices = list(range(100, 110))
        volumes = [100, 200, 500, 1000, 2000, 1000, 500, 200, 100, 50]

        profile = analyzer.calculate_volume_profile(
            "AAPL",
            prices,
            volumes,
            num_bins=10,
            value_area_pct=0.70
        )

        # Value area should contain majority of volume
        assert profile.value_area_high >= profile.value_area_low


class TestLiquidityAnalyzerUtility:
    """Test utility methods."""

    def test_get_symbols(self):
        """Test getting tracked symbols."""
        analyzer = LiquidityAnalyzer()

        analyzer.add_quote(Quote("AAPL", 150.00, 150.05, 100, 100))
        analyzer.add_volume("GOOGL", 1000000)

        symbols = analyzer.get_symbols()

        assert "AAPL" in symbols
        assert "GOOGL" in symbols

    def test_clear_symbol(self):
        """Test clearing data for a symbol."""
        analyzer = LiquidityAnalyzer()

        analyzer.add_quote(Quote("AAPL", 150.00, 150.05, 100, 100))
        analyzer.add_quote(Quote("GOOGL", 2800.00, 2800.50, 50, 50))

        analyzer.clear("AAPL")

        symbols = analyzer.get_symbols()
        assert "AAPL" not in symbols
        assert "GOOGL" in symbols

    def test_clear_all(self):
        """Test clearing all data."""
        analyzer = LiquidityAnalyzer()

        analyzer.add_quote(Quote("AAPL", 150.00, 150.05, 100, 100))
        analyzer.add_quote(Quote("GOOGL", 2800.00, 2800.50, 50, 50))

        analyzer.clear()

        assert len(analyzer.get_symbols()) == 0

    def test_summary(self):
        """Test analyzer summary."""
        analyzer = LiquidityAnalyzer()

        analyzer.add_quote(Quote("AAPL", 150.00, 150.05, 100, 100))
        analyzer.add_volume("AAPL", 1000000)

        summary = analyzer.summary()

        assert summary["symbols_tracked"] == 1
        assert summary["total_quotes"] == 1
        assert summary["total_volume_observations"] == 1


class TestLiquidityAnalyzerOrderBook:
    """Test order book handling."""

    def test_update_order_book(self):
        """Test updating order book."""
        analyzer = LiquidityAnalyzer()

        book = OrderBook(
            symbol="AAPL",
            bids=[OrderBookLevel(150.00, 100)],
            asks=[OrderBookLevel(150.05, 150)]
        )

        analyzer.update_order_book(book)

        assert "AAPL" in analyzer.get_symbols()

    def test_record_trade(self):
        """Test recording trades."""
        analyzer = LiquidityAnalyzer()

        analyzer.record_trade("AAPL", "buy", 100, 150.10, 150.00)

        # Should be available for historical analysis
        assert "AAPL" in analyzer.get_symbols()


class TestLiquidityLevel:
    """Test LiquidityLevel enum."""

    def test_liquidity_levels(self):
        """Test all liquidity levels exist."""
        assert LiquidityLevel.HIGHLY_LIQUID.value == "highly_liquid"
        assert LiquidityLevel.LIQUID.value == "liquid"
        assert LiquidityLevel.MODERATE.value == "moderate"
        assert LiquidityLevel.ILLIQUID.value == "illiquid"
        assert LiquidityLevel.VERY_ILLIQUID.value == "very_illiquid"


class TestIntegration:
    """Integration tests."""

    def test_full_analysis_workflow(self):
        """Test complete analysis workflow."""
        analyzer = LiquidityAnalyzer()

        # Simulate market data stream
        for i in range(50):
            # Quote
            spread = 0.03 + np.random.random() * 0.04
            analyzer.add_quote(Quote(
                "AAPL",
                150.00 + np.random.random() * 0.5,
                150.00 + np.random.random() * 0.5 + spread,
                100 + int(np.random.random() * 100),
                100 + int(np.random.random() * 100)
            ))

            # Volume
            analyzer.add_volume("AAPL", 5000000 + np.random.random() * 2000000)

        # Update order book
        book = OrderBook(
            symbol="AAPL",
            bids=[
                OrderBookLevel(149.95, 500),
                OrderBookLevel(149.90, 1000),
                OrderBookLevel(149.85, 2000)
            ],
            asks=[
                OrderBookLevel(150.00, 600),
                OrderBookLevel(150.05, 1200),
                OrderBookLevel(150.10, 2500)
            ]
        )
        analyzer.update_order_book(book)

        # Get metrics
        metrics = analyzer.get_liquidity_metrics("AAPL")
        assert metrics.liquidity_score >= 0

        # Estimate slippage
        estimate = analyzer.estimate_slippage("AAPL", 1000, "buy")
        assert estimate.slippage_bps >= 0

        # Get optimal size
        optimal = analyzer.optimal_order_size("AAPL", 500000, max_slippage_bps=20)
        assert optimal["optimal_size"] > 0

        # Generate execution schedule
        schedule = analyzer.twap_schedule("AAPL", optimal["optimal_size"], 60, 5)
        assert len(schedule) > 0

    def test_multi_symbol_analysis(self):
        """Test analyzing multiple symbols."""
        analyzer = LiquidityAnalyzer()

        symbols = ["AAPL", "GOOGL", "MSFT", "AMZN"]

        for symbol in symbols:
            for _ in range(20):
                spread = 0.02 + np.random.random() * 0.08
                price = 100 + np.random.random() * 100
                analyzer.add_quote(Quote(
                    symbol,
                    price,
                    price + spread,
                    100,
                    100
                ))
                analyzer.add_volume(symbol, 1000000 + np.random.random() * 5000000)

        # Compare liquidity
        comparison = analyzer.compare_liquidity(symbols)

        assert len(comparison) == 4
        # Should be sorted by liquidity score
        scores = [c["liquidity_score"] for c in comparison]
        assert scores == sorted(scores, reverse=True)

    def test_execution_cost_analysis(self):
        """Test execution cost analysis for portfolio."""
        analyzer = LiquidityAnalyzer()

        # Set up data for multiple symbols
        symbols_data = {
            "AAPL": (150.00, 0.02, 50000000),   # Liquid
            "MSFT": (380.00, 0.03, 30000000),   # Liquid
            "SMALL": (25.00, 0.20, 100000),      # Less liquid
        }

        for symbol, (price, spread_pct, volume) in symbols_data.items():
            spread = price * spread_pct
            for _ in range(10):
                analyzer.add_quote(Quote(symbol, price, price + spread, 100, 100))
                analyzer.add_volume(symbol, volume)

        # Analyze execution costs for a portfolio trade
        portfolio_trades = {
            "AAPL": 100000,   # $100k
            "MSFT": 100000,   # $100k
            "SMALL": 100000,  # $100k
        }

        total_cost_bps = 0
        for symbol, value in portfolio_trades.items():
            estimate = analyzer.estimate_slippage(
                symbol,
                value / symbols_data[symbol][0],  # Convert to shares
                "buy"
            )
            total_cost_bps += estimate.slippage_bps

        # Small cap should have higher slippage
        small_estimate = analyzer.estimate_slippage(
            "SMALL",
            portfolio_trades["SMALL"] / symbols_data["SMALL"][0],
            "buy"
        )
        aapl_estimate = analyzer.estimate_slippage(
            "AAPL",
            portfolio_trades["AAPL"] / symbols_data["AAPL"][0],
            "buy"
        )

        # Less liquid stock should have higher slippage
        assert small_estimate.slippage_bps > aapl_estimate.slippage_bps
