"""
Tests for src.paper_trading.scanner - Market Scanning and Signal Evaluation.

Covers:
  - Scanner.calculate_atr: valid data, empty data, short data, error handling
  - Scanner.calculate_efficiency_ratio: valid data, edge cases, flat market
  - Scanner.get_timeframe: crypto, EU, Asian, US symbols
  - Scanner.sort_symbols_by_priority: priority ordering
  - Scanner._is_international: symbol classification
  - Scanner.get_current_price: caching, stale fallback
  - Scanner.evaluate_signal: valid signal, None data
  - Scanner.check_correlation: no positions, insufficient data
"""

import time
from datetime import datetime
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd

from src.core.trading_config import TradingConfig
from src.paper_trading.scanner import Scanner

# =============================================================================
# Helpers
# =============================================================================


def _make_ohlcv(
    n_rows: int = 60,
    base_price: float = 100.0,
    trend: str = "up",
    noise: float = 0.5,
) -> pd.DataFrame:
    """Create a synthetic OHLCV DataFrame with lowercase columns.

    Args:
        n_rows: Number of rows
        base_price: Starting close price
        trend: 'up', 'down', or 'flat'
        noise: Random noise scale
    """
    np.random.seed(42)
    if trend == "up":
        closes = (
            base_price + np.linspace(0, 20, n_rows) + np.random.randn(n_rows) * noise
        )
    elif trend == "down":
        closes = (
            base_price - np.linspace(0, 20, n_rows) + np.random.randn(n_rows) * noise
        )
    else:
        closes = base_price + np.random.randn(n_rows) * noise

    highs = closes + np.abs(np.random.randn(n_rows)) * 1.5
    lows = closes - np.abs(np.random.randn(n_rows)) * 1.5
    opens = closes - np.random.randn(n_rows) * 0.3
    volumes = np.random.randint(1_000_000, 10_000_000, n_rows).astype(float)

    ref_time = datetime(2026, 1, 15, 10, 30, 0)
    dates = pd.date_range(end=ref_time, periods=n_rows, freq="h")
    return pd.DataFrame(
        {
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": volumes,
        },
        index=dates,
    )


def _make_mock_scanner(**overrides) -> Scanner:
    """Create a Scanner with all dependencies mocked.

    Override any dependency by passing keyword arguments.

    Previously used MagicMock for config, which hid real bugs by
    returning truthy MagicMock objects for any attribute access.
    Now uses the production TradingConfig with its real defaults.
    """
    config = overrides.pop("config", None) or TradingConfig.from_overrides()

    defaults = {
        "config": config,
        "strategy": MagicMock(),
        "data_fetcher": MagicMock(),
        "price_fetcher": MagicMock(),
        "calendar": MagicMock(),
        "sector_regime": MagicMock(),
        "validated_symbols": {"AAPL": "5m", "BTC-USD": "4h", "BA.L": "4h"},
        "portfolios": {},
        "state_manager": MagicMock(),
    }
    defaults.update(overrides)
    return Scanner(**defaults)


# =============================================================================
# calculate_atr
# =============================================================================


class TestCalculateAtr:
    def test_valid_data(self):
        """ATR calculation on valid OHLCV data returns positive value."""
        df = _make_ohlcv(n_rows=30, base_price=100.0)
        atr = Scanner.calculate_atr(df, period=14)
        assert atr > 0.0
        # ATR should be reasonable (not huge relative to price)
        assert atr < df["close"].max() * 0.20

    def test_none_dataframe(self):
        """None DataFrame returns 0.0."""
        assert Scanner.calculate_atr(None) == 0.0

    def test_empty_dataframe(self):
        """Empty DataFrame returns 0.0."""
        df = pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
        assert Scanner.calculate_atr(df) == 0.0

    def test_insufficient_rows(self):
        """Fewer rows than period+1 returns 0.0."""
        df = _make_ohlcv(n_rows=10)
        assert Scanner.calculate_atr(df, period=14) == 0.0

    def test_exactly_period_plus_one_rows(self):
        """Exactly period+1 rows should work."""
        df = _make_ohlcv(n_rows=15)
        atr = Scanner.calculate_atr(df, period=14)
        assert atr > 0.0

    def test_custom_period(self):
        """Different periods produce different ATR values."""
        df = _make_ohlcv(n_rows=50, base_price=100.0)
        atr_7 = Scanner.calculate_atr(df, period=7)
        atr_21 = Scanner.calculate_atr(df, period=21)
        # Both should be positive
        assert atr_7 > 0.0
        assert atr_21 > 0.0
        # They should differ (unlikely to be exactly equal)
        assert atr_7 != atr_21

    def test_flat_market_low_atr(self):
        """Flat market with low noise should have low ATR."""
        df = _make_ohlcv(n_rows=30, base_price=100.0, trend="flat", noise=0.01)
        atr = Scanner.calculate_atr(df, period=14)
        # ATR includes high-low range from _make_ohlcv noise on H/L columns
        assert atr < 5.0  # Still small relative to $100 price

    def test_volatile_market_high_atr(self):
        """Volatile market should have higher ATR."""
        df = _make_ohlcv(n_rows=30, base_price=100.0, trend="flat", noise=5.0)
        atr = Scanner.calculate_atr(df, period=14)
        assert atr > 1.0  # Should be relatively high

    def test_returns_float(self):
        """ATR always returns a Python float."""
        df = _make_ohlcv(n_rows=30)
        atr = Scanner.calculate_atr(df)
        assert isinstance(atr, float)

    def test_wilder_smoothing_consistency(self):
        """Same data produces same ATR (deterministic)."""
        df = _make_ohlcv(n_rows=30)
        atr1 = Scanner.calculate_atr(df)
        atr2 = Scanner.calculate_atr(df)
        assert atr1 == atr2

    def test_missing_column_returns_zero(self):
        """DataFrame missing required columns returns 0.0."""
        df = pd.DataFrame({"close": [100, 101, 102], "volume": [1e6, 1e6, 1e6]})
        atr = Scanner.calculate_atr(df)
        assert atr == 0.0


# =============================================================================
# calculate_efficiency_ratio
# =============================================================================


class TestCalculateEfficiencyRatio:
    def test_valid_trending_data(self):
        """Strong uptrend should have ER close to 1.0."""
        np.random.seed(42)
        # Almost perfect trend: direction ~= volatility
        closes = np.linspace(100, 120, 20)
        df = pd.DataFrame({"close": closes})
        er = Scanner.calculate_efficiency_ratio(df, period=10)
        assert 0.8 < er <= 1.0  # Strong trend efficiency

    def test_choppy_data_low_er(self):
        """Choppy market should have low ER."""
        np.random.seed(42)
        # Oscillating prices (high volatility, low direction)
        closes = [100 + 5 * ((-1) ** i) for i in range(20)]
        df = pd.DataFrame({"close": closes})
        er = Scanner.calculate_efficiency_ratio(df, period=10)
        assert er < 0.5  # Low efficiency

    def test_none_dataframe(self):
        """None DataFrame returns default 0.5."""
        assert Scanner.calculate_efficiency_ratio(None) == 0.5

    def test_empty_dataframe(self):
        """Empty DataFrame returns default 0.5."""
        df = pd.DataFrame(columns=["close"])
        assert Scanner.calculate_efficiency_ratio(df) == 0.5

    def test_insufficient_rows(self):
        """Fewer rows than period+1 returns default 0.5."""
        df = pd.DataFrame({"close": [100, 101, 102]})
        assert Scanner.calculate_efficiency_ratio(df, period=10) == 0.5

    def test_flat_market(self):
        """Flat market (no price change) returns 0 direction / volatility."""
        # All same prices: direction=0, volatility could be 0 or small
        closes = [100.0] * 15
        df = pd.DataFrame({"close": closes})
        er = Scanner.calculate_efficiency_ratio(df, period=10)
        # direction=0, volatility=0 -> returns 0.5 (default for zero division)
        assert er == 0.5

    def test_returns_float(self):
        """ER always returns a float."""
        df = _make_ohlcv(n_rows=20)
        er = Scanner.calculate_efficiency_ratio(df)
        assert isinstance(er, float)

    def test_er_between_zero_and_one(self):
        """ER should be between 0 and 1 (inclusive)."""
        df = _make_ohlcv(n_rows=30, trend="up")
        er = Scanner.calculate_efficiency_ratio(df, period=10)
        assert 0.0 <= er <= 1.0

    def test_custom_period(self):
        """Different periods produce different ER values."""
        df = _make_ohlcv(n_rows=40, trend="up")
        er_5 = Scanner.calculate_efficiency_ratio(df, period=5)
        er_20 = Scanner.calculate_efficiency_ratio(df, period=20)
        # Both should be in valid range
        assert 0.0 <= er_5 <= 1.0
        assert 0.0 <= er_20 <= 1.0


# =============================================================================
# get_timeframe
# =============================================================================


class TestGetTimeframe:
    def test_known_symbol_from_validated(self):
        """Known symbol returns its validated timeframe."""
        scanner = _make_mock_scanner()
        assert scanner.get_timeframe("AAPL") == "5m"
        assert scanner.get_timeframe("BTC-USD") == "4h"
        assert scanner.get_timeframe("BA.L") == "4h"

    def test_unknown_crypto(self):
        """Unknown crypto returns 4h."""
        scanner = _make_mock_scanner(validated_symbols={})
        assert scanner.get_timeframe("ETH-USD") == "4h"

    def test_unknown_european(self):
        """Unknown European stock returns 4h."""
        scanner = _make_mock_scanner(validated_symbols={})
        assert scanner.get_timeframe("RIO.L") == "4h"
        assert scanner.get_timeframe("SAP.DE") == "4h"

    def test_unknown_asian(self):
        """Unknown Asian stock returns 1h."""
        scanner = _make_mock_scanner(validated_symbols={})
        assert scanner.get_timeframe("9984.T") == "1h"
        assert scanner.get_timeframe("D05.SI") == "1h"

    def test_unknown_us_stock(self):
        """Unknown US stock returns 5m (default)."""
        scanner = _make_mock_scanner(validated_symbols={})
        assert scanner.get_timeframe("UNKNOWN") == "5m"


# =============================================================================
# _is_international
# =============================================================================


class TestIsInternational:
    def test_european_symbols(self):
        assert Scanner._is_international("BA.L") is True
        assert Scanner._is_international("SAP.DE") is True
        assert Scanner._is_international("SAN.MC") is True

    def test_asian_symbols(self):
        assert Scanner._is_international("9984.T") is True
        assert Scanner._is_international("D05.SI") is True

    def test_us_stock_not_international(self):
        assert Scanner._is_international("AAPL") is False
        assert Scanner._is_international("MSFT") is False

    def test_crypto_not_international(self):
        assert Scanner._is_international("BTC-USD") is False

    def test_emerging_suffix(self):
        """Symbols with emerging market suffixes."""
        assert Scanner._is_international("MTN.JO") is True
        assert Scanner._is_international("FMG.AX") is True


# =============================================================================
# sort_symbols_by_priority
# =============================================================================


class TestSortSymbolsByPriority:
    def test_priority_ordering(self):
        """International > Leveraged > Crypto > US."""
        scanner = _make_mock_scanner()
        symbols = ["AAPL", "BTC-USD", "TQQQ", "BA.L"]
        sorted_syms = scanner.sort_symbols_by_priority(symbols)

        # BA.L (international) should be first, AAPL (US) should be last
        assert sorted_syms[0] == "BA.L"
        assert sorted_syms[-1] == "AAPL"

    def test_empty_list(self):
        """Empty list returns empty list."""
        scanner = _make_mock_scanner()
        assert scanner.sort_symbols_by_priority([]) == []

    def test_single_symbol(self):
        """Single symbol list returns same list."""
        scanner = _make_mock_scanner()
        assert scanner.sort_symbols_by_priority(["AAPL"]) == ["AAPL"]


# =============================================================================
# get_current_price (caching)
# =============================================================================


class TestGetCurrentPrice:
    def test_price_returned(self):
        """Fetches and returns price."""
        price_fetcher = MagicMock()
        price_fetcher.get_price.return_value = 150.0
        scanner = _make_mock_scanner(price_fetcher=price_fetcher)

        price = scanner.get_current_price("AAPL")
        assert price == 150.0

    def test_price_cached(self):
        """Second call uses cache, does not re-fetch."""
        price_fetcher = MagicMock()
        price_fetcher.get_price.return_value = 150.0
        scanner = _make_mock_scanner(price_fetcher=price_fetcher)

        scanner.get_current_price("AAPL")
        scanner.get_current_price("AAPL")
        # Only one actual fetch
        assert price_fetcher.get_price.call_count == 1

    def test_stale_cache_refetches(self):
        """Expired cache triggers re-fetch."""
        price_fetcher = MagicMock()
        price_fetcher.get_price.return_value = 150.0
        scanner = _make_mock_scanner(price_fetcher=price_fetcher)

        # Prime the cache
        scanner.get_current_price("AAPL")

        # Expire the cache by manipulating timestamp
        with scanner._price_cache_lock:
            symbol_price, _ = scanner._price_cache["AAPL"]
            scanner._price_cache["AAPL"] = (symbol_price, time.time() - 10000)

        # Now it should re-fetch
        price_fetcher.get_price.return_value = 155.0
        price = scanner.get_current_price("AAPL")
        assert price == 155.0
        assert price_fetcher.get_price.call_count == 2

    def test_none_price_returns_cached_within_max_staleness(self):
        """If fresh fetch returns None, returns cached price within 10-min window."""
        price_fetcher = MagicMock()
        price_fetcher.get_price.side_effect = [150.0, None]
        scanner = _make_mock_scanner(price_fetcher=price_fetcher)

        # First call caches 150.0
        scanner.get_current_price("AAPL")
        # Expire TTL but stay within 10-min max staleness
        with scanner._price_cache_lock:
            p, _ = scanner._price_cache["AAPL"]
            scanner._price_cache["AAPL"] = (p, time.time() - 120)

        # Second call fails, returns cached 150.0 (within 10-min window)
        price = scanner.get_current_price("AAPL")
        assert price == 150.0

    def test_none_price_discards_very_stale_cache(self):
        """If fresh fetch returns None and cache >10 min old, returns None."""
        price_fetcher = MagicMock()
        price_fetcher.get_price.side_effect = [150.0, None]
        scanner = _make_mock_scanner(price_fetcher=price_fetcher)

        # First call caches 150.0
        scanner.get_current_price("AAPL")
        # Set cache far beyond 10-min max staleness
        with scanner._price_cache_lock:
            p, _ = scanner._price_cache["AAPL"]
            scanner._price_cache["AAPL"] = (p, time.time() - 10000)

        # Second call fails, stale cache discarded
        price = scanner.get_current_price("AAPL")
        assert price is None

    def test_no_cache_no_price_returns_none(self):
        """No cache and fetch fails returns None."""
        price_fetcher = MagicMock()
        price_fetcher.get_price.return_value = None
        scanner = _make_mock_scanner(price_fetcher=price_fetcher)

        price = scanner.get_current_price("UNKNOWN")
        assert price is None

    def test_fetch_exception_returns_cached_within_staleness(self):
        """Exception during fetch returns cached value within 10-min window."""
        price_fetcher = MagicMock()
        price_fetcher.get_price.side_effect = [150.0, Exception("Network error")]
        scanner = _make_mock_scanner(price_fetcher=price_fetcher)

        scanner.get_current_price("AAPL")
        # Expire TTL but stay within 10-min max staleness
        with scanner._price_cache_lock:
            p, _ = scanner._price_cache["AAPL"]
            scanner._price_cache["AAPL"] = (p, time.time() - 120)

        price = scanner.get_current_price("AAPL")
        assert price == 150.0


# =============================================================================
# evaluate_signal
# =============================================================================


class TestEvaluateSignal:
    def setup_method(self) -> None:
        """Clear per-market scorer cache so tests use their own mock strategy."""
        from src.paper_trading import scanner as scanner_mod

        scanner_mod._scorer_cache.clear()

    @patch(
        "src.paper_trading.scanner._get_scorer_for_symbol",
        side_effect=lambda sym, cfg, fallback: fallback,
    )
    def test_valid_signal(self, _mock_get_scorer):
        """Signal evaluation with valid data returns signal dict."""
        strategy = MagicMock()
        signal_obj = MagicMock()
        signal_obj.score = 55
        signal_obj.direction = "LONG"
        signal_obj.entry_quality = "GOOD"
        signal_obj.price = 150.0
        signal_obj.stop_loss = 145.0
        signal_obj.target = 160.0
        signal_obj.risk_reward = 2.0
        strategy.generate_signal.return_value = signal_obj

        scanner = _make_mock_scanner(strategy=strategy)
        df = _make_ohlcv(n_rows=30)
        result = scanner.evaluate_signal("AAPL", df=df)

        assert result is not None
        assert result["symbol"] == "AAPL"
        assert result["score"] == 55
        assert result["direction"] == "LONG"
        assert result["atr"] > 0.0
        assert "efficiency_ratio" in result

    @patch(
        "src.paper_trading.scanner._get_scorer_for_symbol",
        side_effect=lambda sym, cfg, fallback: fallback,
    )
    def test_none_signal_from_strategy(self, _mock_get_scorer):
        """Strategy returning None produces None signal."""
        strategy = MagicMock()
        strategy.generate_signal.return_value = None
        scanner = _make_mock_scanner(strategy=strategy)

        df = _make_ohlcv(n_rows=30)
        result = scanner.evaluate_signal("AAPL", df=df)
        assert result is None

    @patch(
        "src.paper_trading.scanner._get_scorer_for_symbol",
        side_effect=lambda sym, cfg, fallback: fallback,
    )
    def test_exception_in_evaluation(self, _mock_get_scorer):
        """Exception during evaluation returns None."""
        strategy = MagicMock()
        strategy.generate_signal.side_effect = ValueError("Bad data")
        scanner = _make_mock_scanner(strategy=strategy)

        df = _make_ohlcv(n_rows=30)
        result = scanner.evaluate_signal("AAPL", df=df)
        assert result is None

    def test_fetches_data_when_df_is_none(self):
        """When df is None, fetches data internally."""
        strategy = MagicMock()
        signal_obj = MagicMock()
        signal_obj.score = 50
        signal_obj.direction = "LONG"
        signal_obj.entry_quality = "GOOD"
        signal_obj.price = 100.0
        signal_obj.stop_loss = 95.0
        signal_obj.target = 110.0
        signal_obj.risk_reward = 2.0
        strategy.generate_signal.return_value = signal_obj

        data_fetcher = MagicMock()
        data_fetcher.fetch.return_value = _make_ohlcv(n_rows=30)

        scanner = _make_mock_scanner(strategy=strategy, data_fetcher=data_fetcher)
        result = scanner.evaluate_signal("AAPL", df=None)

        assert result is not None
        data_fetcher.fetch.assert_called_once()


# =============================================================================
# check_correlation
# =============================================================================


class TestCheckCorrelation:
    def test_no_existing_positions(self):
        """Empty portfolio passes correlation check."""
        scanner = _make_mock_scanner()
        portfolio = MagicMock()
        portfolio.positions = {}

        can_enter, reason = scanner.check_correlation("AAPL", portfolio)
        assert can_enter is True
        assert "No existing" in reason

    def test_insufficient_data_allows_entry(self):
        """Insufficient correlation data allows entry (fail-open)."""
        scanner = _make_mock_scanner()

        portfolio = MagicMock()
        portfolio.positions = {"MSFT": MagicMock()}

        # Mock get_cached_price_data to return None (no data)
        scanner.get_cached_price_data = MagicMock(return_value=None)

        can_enter, reason = scanner.check_correlation("AAPL", portfolio)
        assert can_enter is True


# =============================================================================
# fetch_data
# =============================================================================


class TestFetchData:
    def test_valid_fetch(self):
        """Successful fetch returns DataFrame."""
        data_fetcher = MagicMock()
        df = _make_ohlcv(n_rows=30)
        data_fetcher.fetch.return_value = df

        scanner = _make_mock_scanner(data_fetcher=data_fetcher)
        result = scanner.fetch_data("AAPL", period="60d", interval="5m")

        assert result is not None
        assert len(result) == 30

    def test_none_fetch(self):
        """Failed fetch returns None."""
        data_fetcher = MagicMock()
        data_fetcher.fetch.return_value = None

        scanner = _make_mock_scanner(data_fetcher=data_fetcher)
        result = scanner.fetch_data("AAPL")
        assert result is None

    def test_empty_fetch(self):
        """Empty DataFrame fetch returns None."""
        data_fetcher = MagicMock()
        data_fetcher.fetch.return_value = pd.DataFrame()

        scanner = _make_mock_scanner(data_fetcher=data_fetcher)
        result = scanner.fetch_data("AAPL")
        assert result is None

    def test_exception_returns_none(self):
        """Exception during fetch returns None."""
        data_fetcher = MagicMock()
        data_fetcher.fetch.side_effect = Exception("Network error")

        scanner = _make_mock_scanner(data_fetcher=data_fetcher)
        result = scanner.fetch_data("AAPL")
        assert result is None


# =============================================================================
# shutdown
# =============================================================================


class TestShutdown:
    def test_shutdown_does_not_crash(self):
        """Calling shutdown does not raise."""
        scanner = _make_mock_scanner()
        scanner.shutdown()  # Should not raise
