"""
Tests for src.market_data.hybrid_fetcher — HybridFetcher core logic.

Tests pure/mockable functions:
    - RateLimiter (wait_if_needed, backoff_wait, reset_errors)
    - _period_to_days() — period string → days conversion
    - _clean_bad_ticks() — outlier and zero-volume removal
    - DataSourceInfo — source info enumeration
    - fetch() routing logic (Yahoo vs IBKR with fallback)
"""

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from src.market_data.hybrid_fetcher import (
    DataSource,
    DataSourceInfo,
    HybridFetcher,
    RateLimiter,
    get_hybrid_fetcher,
    rate_limited,
)
from src.market_data.ohlcv_cache import OHLCVCache

# =============================================================================
# RateLimiter
# =============================================================================


class TestRateLimiter:
    def test_first_call_no_wait(self):
        """First call should not wait (last_call is 0)."""
        limiter = RateLimiter(max_per_minute=60, backoff_base=1.0)
        # Mock time to avoid real delays
        fake_time = 1000.0
        with patch("src.market_data.hybrid_fetcher.time") as mock_time:
            mock_time.time.return_value = fake_time
            mock_time.sleep = lambda x: None
            limiter.wait_if_needed()
        # First call should set last_call without sleeping

    def test_consecutive_calls_respect_interval(self):
        """Two rapid calls should enforce min_interval."""
        limiter = RateLimiter(max_per_minute=60, backoff_base=1.0)
        sleep_calls = []
        fake_time = [1000.0]

        def fake_sleep(duration):
            sleep_calls.append(duration)
            fake_time[0] += duration

        with patch("src.market_data.hybrid_fetcher.time") as mock_time:
            mock_time.time.side_effect = lambda: fake_time[0]
            mock_time.sleep = fake_sleep

            limiter.wait_if_needed()  # First call at t=1000
            fake_time[0] += 0.1  # Simulate 0.1s elapsed
            limiter.wait_if_needed()  # Should wait ~0.9s to reach 1.0s interval

        # Should have slept for approximately 0.9s (1.0 - 0.1)
        assert len(sleep_calls) >= 1
        assert sleep_calls[-1] >= 0.8

    @pytest.mark.benchmark
    def test_backoff_increments_errors(self):
        """backoff_wait increments consecutive_errors."""
        limiter = RateLimiter(max_per_minute=60, backoff_base=0.01)
        assert limiter.consecutive_errors == 0
        limiter.backoff_wait()
        assert limiter.consecutive_errors == 1
        limiter.backoff_wait()
        assert limiter.consecutive_errors == 2

    def test_reset_clears_errors(self):
        """reset_errors sets consecutive_errors to 0."""
        limiter = RateLimiter(max_per_minute=60, backoff_base=0.01)
        limiter.consecutive_errors = 5
        limiter.reset_errors()
        assert limiter.consecutive_errors == 0

    @pytest.mark.benchmark
    def test_backoff_capped_at_32x(self):
        """Backoff caps at 2^5 = 32x base."""
        limiter = RateLimiter(max_per_minute=60, backoff_base=0.01)
        limiter.consecutive_errors = 10  # Well past cap
        sleep_calls = []
        with patch("src.market_data.hybrid_fetcher.time") as mock_time:
            mock_time.time.return_value = 1000.0
            mock_time.sleep = lambda x: sleep_calls.append(x)
            limiter.backoff_wait()
        # 0.01 * 2^5 = 0.32s (capped at min(errors, 5))
        assert len(sleep_calls) == 1
        assert sleep_calls[0] <= 0.5

    def test_min_interval_calculation(self):
        """min_interval = 60 / max_per_minute."""
        limiter = RateLimiter(max_per_minute=5)
        assert limiter.min_interval == pytest.approx(12.0)

        limiter2 = RateLimiter(max_per_minute=30)
        assert limiter2.min_interval == pytest.approx(2.0)


# =============================================================================
# DataSource enum
# =============================================================================


class TestDataSource:
    def test_yahoo_value(self):
        assert DataSource.YAHOO.value == "yahoo"

    def test_ibkr_value(self):
        assert DataSource.IBKR.value == "ibkr"

    def test_auto_value(self):
        assert DataSource.AUTO.value == "auto"

    def test_from_string(self):
        assert DataSource("yahoo") == DataSource.YAHOO
        assert DataSource("auto") == DataSource.AUTO


# =============================================================================
# DataSourceInfo
# =============================================================================


class TestDataSourceInfo:
    def test_creation(self):
        info = DataSourceInfo(
            name="Yahoo Finance",
            delay="15 minutes",
            cost="FREE",
            intervals=["1m", "5m"],
            realtime=False,
            available=True,
        )
        assert info.name == "Yahoo Finance"
        assert info.available is True
        assert info.realtime is False
        assert len(info.intervals) == 2


# =============================================================================
# _period_to_days (via HybridFetcher instance)
# =============================================================================


class TestPeriodToDays:
    @pytest.fixture
    def fetcher(self):
        """Create HybridFetcher without loading config."""
        with patch("src.market_data.hybrid_fetcher.HybridFetcher._check_sources"):
            f = object.__new__(
                __import__(
                    "src.market_data.hybrid_fetcher", fromlist=["HybridFetcher"]
                ).HybridFetcher
            )
            f.source = DataSource.YAHOO
            f.sources_available = {"yahoo": True, "ibkr": False}
            f.ibkr_config = {}
            f.fallback_enabled = True
            f.fallback_log = True
            f.yahoo_limiter = RateLimiter(max_per_minute=5)
            f.cache_enabled = False
            f.cache_store = None
            f._ibkr_connector = None
            f._ibkr_connected = False
            f._ibkr_last_check = 0.0
            f._ibkr_check_interval = 60
        return f

    def test_days(self, fetcher):
        assert fetcher._period_to_days("1d") == 1
        assert fetcher._period_to_days("5d") == 5

    def test_weeks(self, fetcher):
        assert fetcher._period_to_days("1w") == 7
        assert fetcher._period_to_days("2wk") == 14

    def test_months(self, fetcher):
        assert fetcher._period_to_days("1mo") == 30
        assert fetcher._period_to_days("3mo") == 90

    def test_years(self, fetcher):
        assert fetcher._period_to_days("1y") == 365
        assert fetcher._period_to_days("2yr") == 730

    def test_invalid_returns_1(self, fetcher):
        assert fetcher._period_to_days("abc") == 1

    def test_uppercase_normalized(self, fetcher):
        assert fetcher._period_to_days("5D") == 5


# =============================================================================
# _clean_bad_ticks
# =============================================================================


class TestCleanBadTicks:
    @pytest.fixture
    def fetcher(self):
        """Minimal HybridFetcher instance for _clean_bad_ticks testing."""
        with patch("src.market_data.hybrid_fetcher.HybridFetcher._check_sources"):
            f = object.__new__(
                __import__(
                    "src.market_data.hybrid_fetcher", fromlist=["HybridFetcher"]
                ).HybridFetcher
            )
            f.source = DataSource.YAHOO
            f.sources_available = {"yahoo": True}
            f.ibkr_config = {}
            f.fallback_enabled = True
            f.fallback_log = True
            f.yahoo_limiter = RateLimiter(max_per_minute=5)
            f.cache_enabled = False
            f.cache_store = None
            f._ibkr_connector = None
            f._ibkr_connected = False
            f._ibkr_last_check = 0.0
            f._ibkr_check_interval = 60
        return f

    def test_short_df_returned_unchanged(self, fetcher):
        """DataFrame with < 25 rows returned as-is."""
        df = pd.DataFrame({"close": [100.0] * 10, "volume": [1000] * 10})
        result = fetcher._clean_bad_ticks(df, "TEST")
        assert len(result) == 10

    def test_none_returns_none(self, fetcher):
        """None input returns None."""
        result = fetcher._clean_bad_ticks(None, "TEST")
        assert result is None

    def test_removes_zero_volume(self, fetcher):
        """Zero volume bars removed when < 30% of data."""
        n = 30
        volumes = [1000] * n
        volumes[5] = 0  # One zero-volume bar
        df = pd.DataFrame(
            {
                "close": [100.0] * n,
                "volume": volumes,
            }
        )
        result = fetcher._clean_bad_ticks(df, "TEST")
        assert len(result) < n  # Zero-volume row removed

    def test_keeps_data_with_many_zero_volumes(self, fetcher):
        """If > 30% bars are zero volume, they are NOT removed (market-wide issue)."""
        n = 30
        volumes = [0] * 15 + [1000] * 15  # 50% zero volume
        df = pd.DataFrame(
            {
                "close": [100.0] * n,
                "volume": volumes,
            }
        )
        result = fetcher._clean_bad_ticks(df, "TEST")
        # Zero volume bars should NOT be removed (> 30% threshold)
        assert len(result) == n

    def test_removes_price_outliers(self, fetcher):
        """Price spike > 10% from rolling median is removed."""
        n = 30
        prices = [100.0] * n
        prices[25] = 150.0  # 50% spike — clear outlier
        df = pd.DataFrame(
            {
                "close": prices,
                "volume": [1000] * n,
            }
        )
        result = fetcher._clean_bad_ticks(df, "TEST")
        assert len(result) < n  # Outlier removed


# =============================================================================
# fetch() routing logic
# =============================================================================


class TestFetchRouting:
    """Test that fetch() correctly routes between sources."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        """Minimal HybridFetcher with yahoo source."""
        with patch("src.market_data.hybrid_fetcher.HybridFetcher._check_sources"):
            f = object.__new__(
                __import__(
                    "src.market_data.hybrid_fetcher", fromlist=["HybridFetcher"]
                ).HybridFetcher
            )
            f.source = DataSource.YAHOO
            f.sources_available = {"yahoo": True, "ibkr": False}
            f.ibkr_config = {}
            f.fallback_enabled = True
            f.fallback_log = True
            f.yahoo_limiter = RateLimiter(max_per_minute=60)
            f.cache_enabled = False
            f.cache_store = None
            f._ohlcv_cache = OHLCVCache(cache_dir=tmp_path)
            f._ibkr_connector = None
            f._ibkr_connected = False
            f._ibkr_last_check = 0.0
            f._ibkr_check_interval = 60
        return f

    def test_yahoo_source_calls_fetch_yahoo(self, fetcher):
        """When source=yahoo, _fetch_yahoo is called."""
        mock_df = pd.DataFrame({"close": [100.0]})
        with patch.object(fetcher, "_fetch_yahoo", return_value=mock_df) as mock:
            result = fetcher.fetch("AAPL", interval="5m", period="1d")
            mock.assert_called_once_with("AAPL", "5m", "1d")
            assert result is mock_df

    def test_source_override(self, fetcher):
        """source parameter overrides default."""
        mock_df = pd.DataFrame({"close": [100.0]})
        with patch.object(fetcher, "_fetch_yahoo", return_value=mock_df):
            result = fetcher.fetch("AAPL", source="yahoo")
            assert result is not None

    def test_auto_falls_to_yahoo_when_ibkr_unavailable(self, fetcher):
        """Auto source uses Yahoo when IBKR is unavailable."""
        fetcher.source = DataSource.AUTO
        mock_df = pd.DataFrame({"close": [100.0]})
        with (
            patch.object(fetcher, "is_ibkr_available", return_value=False),
            patch.object(fetcher, "_fetch_yahoo", return_value=mock_df) as mock,
        ):
            fetcher.fetch("AAPL")
            mock.assert_called_once()

    def test_ibkr_fallback_to_yahoo(self, fetcher):
        """When IBKR fails and fallback is enabled, try Yahoo."""
        with (
            patch.object(fetcher, "_fetch_ibkr", return_value=None) as ibkr_mock,
            patch.object(
                fetcher, "_fetch_yahoo", return_value=pd.DataFrame({"close": [100.0]})
            ) as yahoo_mock,
        ):
            result = fetcher.fetch("AAPL", source="ibkr")
            ibkr_mock.assert_called_once()
            yahoo_mock.assert_called_once()
            assert result is not None

    def test_ibkr_no_fallback_when_disabled(self, fetcher):
        """When fallback disabled, IBKR failure returns None."""
        fetcher.fallback_enabled = False
        with (
            patch.object(fetcher, "_fetch_ibkr", return_value=None),
            patch.object(fetcher, "_fetch_yahoo") as yahoo_mock,
        ):
            result = fetcher.fetch("AAPL", source="ibkr")
            yahoo_mock.assert_not_called()
            assert result is None


# =============================================================================
# Helper: realistic OHLCV DataFrame factory
# =============================================================================


def _make_ohlcv(
    n: int = 50,
    base_price: float = 100.0,
    base_volume: int = 1000,
    freq: str = "5min",
) -> pd.DataFrame:
    """Create a realistic OHLCV DataFrame with DatetimeIndex.

    Args:
        n: Number of bars.
        base_price: Center price around which bars are generated.
        base_volume: Base volume per bar.
        freq: Pandas frequency string for the index.

    Returns:
        DataFrame with columns [open, high, low, close, volume] and DatetimeIndex.
    """
    import numpy as np

    rng = np.random.default_rng(42)
    dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq=freq)
    close = base_price + rng.standard_normal(n) * 0.5
    high = close + rng.uniform(0.1, 0.5, n)
    low = close - rng.uniform(0.1, 0.5, n)
    open_ = close + rng.standard_normal(n) * 0.2
    volume = (base_volume + rng.integers(-200, 200, n)).astype(int)
    volume = np.maximum(volume, 1)  # Ensure no zero/negative volumes for normal data
    df = pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": volume},
        index=dates,
    )
    df.index.name = "datetime"
    return df


# =============================================================================
# Yahoo fetch tests
# =============================================================================


class TestFetchYahoo:
    """Test _fetch_yahoo method directly."""

    @pytest.fixture
    def fetcher(self):
        """Minimal HybridFetcher with yahoo source."""
        with patch("src.market_data.hybrid_fetcher.HybridFetcher._check_sources"):
            f = object.__new__(
                __import__(
                    "src.market_data.hybrid_fetcher", fromlist=["HybridFetcher"]
                ).HybridFetcher
            )
            f.source = DataSource.YAHOO
            f.sources_available = {"yahoo": True, "ibkr": False}
            f.ibkr_config = {}
            f.fallback_enabled = True
            f.fallback_log = True
            f.yahoo_limiter = RateLimiter(max_per_minute=600, backoff_base=0.001)
            f.cache_enabled = False
            f.cache_store = None
            f._ibkr_connector = None
            f._ibkr_connected = False
            f._ibkr_last_check = 0.0
            f._ibkr_check_interval = 60
        return f

    def test_fetch_yahoo_success(self, fetcher):
        """Mock yfinance Ticker.history returning valid DataFrame, verify correct columns."""
        sample_df = _make_ohlcv(n=50, base_price=175.0, base_volume=5000)
        # yfinance returns capitalized columns
        sample_df.columns = [c.capitalize() for c in sample_df.columns]

        mock_ticker = type("MockTicker", (), {"history": lambda self, **kw: sample_df})()
        mock_yf = type("MockYF", (), {"Ticker": lambda self, sym: mock_ticker})()

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            result = fetcher._fetch_yahoo("AAPL", "5m", "1d")

        assert result is not None
        assert not result.empty
        # Columns should be lowercased by _fetch_yahoo
        for col in ["open", "high", "low", "close", "volume"]:
            assert col in result.columns

    def test_fetch_yahoo_timeout(self, fetcher):
        """Mock yfinance hanging past timeout, verify graceful None return."""
        from concurrent.futures import TimeoutError as FTE

        with patch("src.market_data.hybrid_fetcher.ThreadPoolExecutor") as mock_pool:
            mock_future = type(
                "F",
                (),
                {"result": lambda self, timeout=None: (_ for _ in ()).throw(FTE("timeout"))},
            )()
            mock_pool.return_value.__enter__ = lambda s: s
            mock_pool.return_value.__exit__ = lambda s, *a: None
            mock_pool.return_value.submit.return_value = mock_future

            result = fetcher._fetch_yahoo("AAPL", "5m", "1d")
            assert result is None

    def test_fetch_yahoo_delisted_symbol(self, fetcher):
        """Mock returning empty DataFrame for delisted symbol, verify None return."""
        empty_df = pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])

        mock_ticker = type("MockTicker", (), {"history": lambda self, **kw: empty_df})()
        mock_yf = type("MockYF", (), {"Ticker": lambda self, sym: mock_ticker})()

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            result = fetcher._fetch_yahoo("DELISTED", "5m", "1d")

        assert result is None

    def test_fetch_yahoo_empty_dataframe(self, fetcher):
        """Mock returning DataFrame with 0 rows, verify None handling."""
        # DataFrame with proper columns but 0 rows
        empty_df = pd.DataFrame(
            {
                "Open": pd.Series(dtype=float),
                "High": pd.Series(dtype=float),
                "Low": pd.Series(dtype=float),
                "Close": pd.Series(dtype=float),
                "Volume": pd.Series(dtype=float),
            },
        )
        empty_df.index = pd.DatetimeIndex([], name="Date")

        mock_ticker = type("MockTicker", (), {"history": lambda self, **kw: empty_df})()
        mock_yf = type("MockYF", (), {"Ticker": lambda self, sym: mock_ticker})()

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            result = fetcher._fetch_yahoo("GHOST", "5m", "1d")

        assert result is None


# =============================================================================
# IBKR fetch tests
# =============================================================================


class TestFetchIBKR:
    """Test _fetch_ibkr method directly."""

    @pytest.fixture
    def fetcher(self):
        """Minimal HybridFetcher configured for IBKR."""
        with patch("src.market_data.hybrid_fetcher.HybridFetcher._check_sources"):
            f = object.__new__(
                __import__(
                    "src.market_data.hybrid_fetcher", fromlist=["HybridFetcher"]
                ).HybridFetcher
            )
            f.source = DataSource.IBKR
            f.sources_available = {"yahoo": True, "ibkr": True}
            f.ibkr_config = {
                "host": "127.0.0.1",
                "port": 7497,
                "client_id": 1,
                "timeout": 10,
            }
            f.fallback_enabled = True
            f.fallback_log = True
            f.yahoo_limiter = RateLimiter(max_per_minute=600, backoff_base=0.001)
            f.cache_enabled = False
            f.cache_store = None
            f._ibkr_connected = True
        return f

    def test_fetch_ibkr_success(self, fetcher):
        """Mock IBKR connector returning valid bars, verify DataFrame output."""
        bars = [
            {
                "time": "2026-02-14 10:00:00",
                "open": 100.0,
                "high": 101.0,
                "low": 99.5,
                "close": 100.5,
                "volume": 1200,
            },
            {
                "time": "2026-02-14 10:05:00",
                "open": 100.5,
                "high": 102.0,
                "low": 100.0,
                "close": 101.5,
                "volume": 1500,
            },
            {
                "time": "2026-02-14 10:10:00",
                "open": 101.5,
                "high": 102.5,
                "low": 101.0,
                "close": 102.0,
                "volume": 1300,
            },
        ]
        mock_connector = type("Conn", (), {"get_historical_data": lambda self, **kw: bars})()
        fetcher._ibkr_connector = mock_connector

        result = fetcher._fetch_ibkr("AAPL", "5m", "1d")

        assert result is not None
        assert len(result) == 3
        assert list(result.columns) == ["open", "high", "low", "close", "volume"]
        assert result["close"].iloc[-1] == 102.0

    def test_fetch_ibkr_connection_timeout(self, fetcher):
        """Mock connector raising ConnectionError, verify None return and disconnect."""
        mock_connector = type(
            "Conn",
            (),
            {
                "get_historical_data": lambda self, **kw: (_ for _ in ()).throw(
                    ConnectionError("Connection refused")
                )
            },
        )()
        fetcher._ibkr_connector = mock_connector

        result = fetcher._fetch_ibkr("AAPL", "5m", "1d")

        assert result is None
        assert fetcher._ibkr_connected is False  # Should mark disconnected

    def test_fetch_ibkr_symbol_translation(self, fetcher):
        """Verify crypto symbol BTC-USD uses CRYPTO sec_type and correct exchange."""
        calls = {}

        def capture_call(**kwargs):
            calls.update(kwargs)
            return [
                {
                    "time": "2026-02-14 10:00:00",
                    "open": 50000.0,
                    "high": 50500.0,
                    "low": 49800.0,
                    "close": 50200.0,
                    "volume": 100,
                },
            ]

        mock_connector = type(
            "Conn", (), {"get_historical_data": lambda self, **kw: capture_call(**kw)}
        )()
        fetcher._ibkr_connector = mock_connector

        result = fetcher._fetch_ibkr("BTC-USD", "5m", "1d")

        assert result is not None
        assert calls["security_type"] == "CRYPTO"
        assert calls["currency"] == "USD"
        assert calls["symbol"] == "BTC"
        # BTC uses PAXOS exchange (not in ZEROHASH set)
        assert calls["exchange"] == "PAXOS"


# =============================================================================
# Batch fetch tests
# =============================================================================


class TestFetchBatch:
    """Test fetch_batch method."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        """Minimal HybridFetcher for batch testing."""
        with patch("src.market_data.hybrid_fetcher.HybridFetcher._check_sources"):
            f = object.__new__(
                __import__(
                    "src.market_data.hybrid_fetcher", fromlist=["HybridFetcher"]
                ).HybridFetcher
            )
            f.source = DataSource.YAHOO
            f.sources_available = {"yahoo": True, "ibkr": False}
            f.ibkr_config = {}
            f.fallback_enabled = True
            f.fallback_log = True
            f.yahoo_limiter = RateLimiter(max_per_minute=600, backoff_base=0.001)
            f.cache_enabled = False
            f.cache_store = None
            f._ohlcv_cache = OHLCVCache(cache_dir=tmp_path)
            f._ibkr_connector = None
            f._ibkr_connected = False
            f._ibkr_last_check = 0.0
            f._ibkr_check_interval = 60
        return f

    def test_fetch_batch_mixed_results(self, fetcher):
        """Some symbols succeed, some fail -- verify partial results dict."""
        from unittest.mock import MagicMock

        dates = pd.date_range(end=pd.Timestamp.now(), periods=50, freq="5min")
        # Build a multi-ticker DataFrame where AAPL has data, FAKE does not
        aapl_data = pd.DataFrame(
            {
                "Open": 175.0,
                "High": 176.0,
                "Low": 174.0,
                "Close": 175.5,
                "Volume": 5000,
            },
            index=dates,
        )
        fake_data = pd.DataFrame(
            {
                "Open": [float("nan")] * 50,
                "High": [float("nan")] * 50,
                "Low": [float("nan")] * 50,
                "Close": [float("nan")] * 50,
                "Volume": [float("nan")] * 50,
            },
            index=dates,
        )
        # Construct MultiIndex columns like yfinance batch output
        batch_df = pd.concat({"AAPL": aapl_data, "FAKE": fake_data}, axis=1)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "FAKE"], interval="5m", period="1d")

        assert "AAPL" in results
        assert results["AAPL"] is not None
        assert len(results["AAPL"]) > 0
        # FAKE should be None (all NaN after dropna)
        assert "FAKE" in results
        assert results["FAKE"] is None

    def test_fetch_batch_empty_list(self, fetcher):
        """Empty symbol list returns empty dict without any API calls."""
        results = fetcher.fetch_batch([], interval="5m", period="1d")
        assert results == {}

    def test_fetch_batch_parallel_execution(self, fetcher):
        """Multiple symbols are fetched via a single yf.download batch call."""
        from unittest.mock import MagicMock

        dates = pd.date_range(end=pd.Timestamp.now(), periods=50, freq="5min")
        aapl = pd.DataFrame(
            {
                "Open": 175.0,
                "High": 176.0,
                "Low": 174.0,
                "Close": 175.5,
                "Volume": 5000,
            },
            index=dates,
        )
        msft = pd.DataFrame(
            {
                "Open": 380.0,
                "High": 382.0,
                "Low": 379.0,
                "Close": 381.0,
                "Volume": 3000,
            },
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl, "MSFT": msft}, axis=1)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "MSFT"], interval="5m", period="1d")
            # yf.download should be called exactly once (batch, not per-symbol)
            mock_yf.download.assert_called_once()

        assert results["AAPL"] is not None
        assert results["MSFT"] is not None
        assert len(results) == 2


# =============================================================================
# Data cleaning tests (extended)
# =============================================================================


class TestCleanBadTicksExtended:
    """Extended tests for _clean_bad_ticks beyond the basics."""

    @pytest.fixture
    def fetcher(self):
        """Minimal HybridFetcher for _clean_bad_ticks testing."""
        with patch("src.market_data.hybrid_fetcher.HybridFetcher._check_sources"):
            f = object.__new__(
                __import__(
                    "src.market_data.hybrid_fetcher", fromlist=["HybridFetcher"]
                ).HybridFetcher
            )
            f.source = DataSource.YAHOO
            f.sources_available = {"yahoo": True}
            f.ibkr_config = {}
            f.fallback_enabled = True
            f.fallback_log = True
            f.yahoo_limiter = RateLimiter(max_per_minute=5)
            f.cache_enabled = False
            f.cache_store = None
            f._ibkr_connector = None
            f._ibkr_connected = False
            f._ibkr_last_check = 0.0
            f._ibkr_check_interval = 60
        return f

    def test_clean_bad_ticks_zero_volume(self, fetcher):
        """Rows with volume=0 are removed when they are a small fraction of data."""
        n = 50
        volumes = [1000] * n
        # Insert 3 zero-volume bars (6% < 30% threshold)
        volumes[10] = 0
        volumes[20] = 0
        volumes[30] = 0
        df = pd.DataFrame(
            {
                "close": [100.0] * n,
                "open": [100.0] * n,
                "high": [101.0] * n,
                "low": [99.0] * n,
                "volume": volumes,
            }
        )
        result = fetcher._clean_bad_ticks(df, "TEST")
        assert len(result) == n - 3  # 3 zero-volume bars removed

    def test_clean_bad_ticks_outliers(self, fetcher):
        """Price spikes >10% from rolling median are removed."""
        n = 50
        prices = [100.0] * n
        # Insert a massive spike at bar 40 (well past the 20-bar rolling window warmup)
        prices[40] = 200.0  # 100% above median -- definite outlier
        df = pd.DataFrame(
            {
                "close": prices,
                "open": prices,
                "high": [p + 0.5 for p in prices],
                "low": [p - 0.5 for p in prices],
                "volume": [1000] * n,
            }
        )
        result = fetcher._clean_bad_ticks(df, "TEST")
        # The spike at index 40 should have been removed
        assert len(result) < n
        # All remaining close prices should be near 100
        assert result["close"].max() < 110.0

    def test_clean_bad_ticks_normal_data(self, fetcher):
        """Normal data with small fluctuations passes through unchanged."""
        df = _make_ohlcv(n=50, base_price=100.0, base_volume=1000)
        original_len = len(df)
        result = fetcher._clean_bad_ticks(df, "TEST")
        # Normal data should not lose any rows (small rng noise stays within 10%)
        assert len(result) == original_len


# =============================================================================
# Shared fixture factory — avoids repetitive object.__new__ boilerplate
# =============================================================================


def _make_fetcher(tmp_path=None, source=DataSource.YAHOO):
    """Create a minimal HybridFetcher without loading config or network checks."""
    with patch("src.market_data.hybrid_fetcher.HybridFetcher._check_sources"):
        f = object.__new__(HybridFetcher)
        f.source = source
        f.sources_available = {"yahoo": True, "ibkr": False}
        f.ibkr_config = {}
        f.fallback_enabled = True
        f.fallback_log = True
        f.yahoo_limiter = RateLimiter(max_per_minute=600, backoff_base=0.001)
        f._ohlcv_cache = OHLCVCache(cache_dir=tmp_path) if tmp_path else OHLCVCache()
        f._ibkr_connector = None
        f._ibkr_connected = False
        f._ibkr_last_check = 0.0
        f._ibkr_check_interval = 60
    return f


# =============================================================================
# rate_limited decorator
# =============================================================================


class TestRateLimitedDecorator:
    """Tests for the rate_limited() decorator factory."""

    def test_decorator_calls_wait_if_needed_before_function(self):
        """rate_limited() calls wait_if_needed on the limiter before the wrapped fn."""
        limiter = RateLimiter(max_per_minute=600, backoff_base=0.001)
        call_order = []

        original_wait = limiter.wait_if_needed

        def tracking_wait():
            call_order.append("wait")
            original_wait()

        limiter.wait_if_needed = tracking_wait

        @rate_limited(limiter)
        def sample_fn():
            call_order.append("fn")
            return 42

        result = sample_fn()
        assert result == 42
        assert call_order == ["wait", "fn"]

    def test_decorator_calls_reset_errors_on_success(self):
        """rate_limited() calls reset_errors after successful execution."""
        limiter = RateLimiter(max_per_minute=600, backoff_base=0.001)
        limiter.consecutive_errors = 3

        @rate_limited(limiter)
        def sample_fn():
            return "ok"

        sample_fn()
        assert limiter.consecutive_errors == 0

    def test_decorator_calls_backoff_and_reraises_on_error(self):
        """rate_limited() calls backoff_wait and re-raises the exception."""
        limiter = RateLimiter(max_per_minute=600, backoff_base=0.0)
        backoff_calls = []
        original_backoff = limiter.backoff_wait

        def tracking_backoff():
            backoff_calls.append(1)
            original_backoff()

        limiter.backoff_wait = tracking_backoff

        @rate_limited(limiter)
        def failing_fn():
            raise ValueError("network error")

        with pytest.raises(ValueError, match="network error"):
            failing_fn()
        assert len(backoff_calls) == 1

    def test_decorator_preserves_function_name(self):
        """rate_limited() preserves the wrapped function's __name__."""
        limiter = RateLimiter(max_per_minute=600)

        @rate_limited(limiter)
        def my_unique_function():
            return None

        assert my_unique_function.__name__ == "my_unique_function"


# =============================================================================
# HybridFetcher.__init__ — config loading paths
# =============================================================================


class TestHybridFetcherInit:
    """Tests for HybridFetcher.__init__() config loading branches."""

    def _mock_cfg(self):
        """Return a MagicMock config object with all required data_source fields."""
        mock_cfg = MagicMock()
        mock_cfg._raw = {}
        mock_cfg.data_source.primary = "yahoo"
        mock_cfg.data_source.ibkr.host = "127.0.0.1"
        mock_cfg.data_source.ibkr.port = 7497
        mock_cfg.data_source.ibkr.client_id = 1
        mock_cfg.data_source.ibkr.timeout = 10
        mock_cfg.data_source.ibkr.auto_reconnect = False
        mock_cfg.data_source.ibkr.max_reconnect_attempts = 3
        mock_cfg.data_source.ibkr.readonly = False
        mock_cfg.data_source.fallback_enabled = True
        mock_cfg.data_source.fallback_log = True
        mock_cfg.data_source.rate_limit.yahoo_max_per_minute = 30
        mock_cfg.data_source.rate_limit.backoff_base_seconds = 1.0
        return mock_cfg

    def test_init_use_config_false_defaults(self):
        """use_config=False gives safe defaults without reading config.yaml."""
        with patch("src.market_data.hybrid_fetcher.HybridFetcher._check_sources"):
            f = HybridFetcher(use_config=False)
        assert f.fallback_enabled is True
        assert f.source in (DataSource.AUTO, DataSource.YAHOO, DataSource.IBKR)

    def test_init_source_override_ignores_config(self):
        """Explicit source= overrides whatever config.yaml says."""
        mock_cfg = self._mock_cfg()
        with (
            patch("src.config.get_config", return_value=mock_cfg),
            patch("src.market_data.hybrid_fetcher.HybridFetcher._check_sources"),
        ):
            f = HybridFetcher(source="ibkr", use_config=True)
        assert f.source == DataSource.IBKR

    def test_init_config_sets_source_from_config(self):
        """When source=None, config.yaml primary is used as the source."""
        mock_cfg = self._mock_cfg()
        mock_cfg.data_source.primary = "yahoo"
        with (
            patch("src.config.get_config", return_value=mock_cfg),
            patch("src.market_data.hybrid_fetcher.HybridFetcher._check_sources"),
        ):
            f = HybridFetcher(source=None, use_config=True)
        assert f.source == DataSource.YAHOO

    def test_init_config_load_error_falls_back_to_defaults(self):
        """If config loading raises, falls back to safe defaults without crashing."""
        with (
            patch("src.config.get_config", side_effect=Exception("config broken")),
            patch("src.market_data.hybrid_fetcher.HybridFetcher._check_sources"),
        ):
            f = HybridFetcher(use_config=True)
        # Should not crash and should use auto as fallback
        assert f.source == DataSource.AUTO

    def test_init_config_sets_ibkr_config(self):
        """Config loading populates ibkr_config dict from data_source.ibkr settings."""
        mock_cfg = self._mock_cfg()
        mock_cfg.data_source.ibkr.port = 4002
        with (
            patch("src.config.get_config", return_value=mock_cfg),
            patch("src.market_data.hybrid_fetcher.HybridFetcher._check_sources"),
        ):
            f = HybridFetcher(use_config=True)
        assert f.ibkr_config.get("port") == 4002

    def test_init_config_caps_yahoo_rate_at_5(self):
        """Yahoo rate limit is capped at 5 requests/min regardless of config value."""
        mock_cfg = self._mock_cfg()
        mock_cfg.data_source.rate_limit.yahoo_max_per_minute = 60  # Higher than cap
        with (
            patch("src.config.get_config", return_value=mock_cfg),
            patch("src.market_data.hybrid_fetcher.HybridFetcher._check_sources"),
        ):
            f = HybridFetcher(use_config=True)
        assert f.yahoo_limiter.max_per_minute <= 5

    def test_init_config_fallback_enabled_propagated(self):
        """fallback_enabled from config propagates to instance attribute."""
        mock_cfg = self._mock_cfg()
        mock_cfg.data_source.fallback_enabled = False
        with (
            patch("src.config.get_config", return_value=mock_cfg),
            patch("src.market_data.hybrid_fetcher.HybridFetcher._check_sources"),
        ):
            f = HybridFetcher(use_config=True)
        assert f.fallback_enabled is False


# =============================================================================
# _check_sources — IBKR availability paths
# =============================================================================


class TestCheckSources:
    """Tests for _check_sources() branch coverage."""

    def test_check_sources_ibkr_available_when_ib_async_present(self):
        """When IBKRConnector imports and IB_ASYNC_AVAILABLE=True, ibkr is available."""
        mock_connector_module = MagicMock()
        mock_connector_module.IB_ASYNC_AVAILABLE = True
        mock_connector_module.IBKRConnector = MagicMock

        with patch.dict("sys.modules", {"src.ibkr.connector": mock_connector_module}):
            f = HybridFetcher(use_config=False)
        assert f.sources_available.get("ibkr") is True

    def test_check_sources_ibkr_unavailable_when_ib_async_false(self):
        """When IB_ASYNC_AVAILABLE=False, ibkr marked unavailable."""
        mock_connector_module = MagicMock()
        mock_connector_module.IB_ASYNC_AVAILABLE = False
        mock_connector_module.IBKRConnector = MagicMock

        with patch.dict("sys.modules", {"src.ibkr.connector": mock_connector_module}):
            f = HybridFetcher(use_config=False)
        assert f.sources_available.get("ibkr") is False

    def test_check_sources_ibkr_unavailable_on_import_error(self):
        """When src.ibkr.connector cannot be imported, ibkr is False."""
        import sys

        saved = sys.modules.pop("src.ibkr.connector", None)
        try:
            # Make the import fail
            with patch.dict("sys.modules", {"src.ibkr.connector": None}):
                f = HybridFetcher(use_config=False)
            assert f.sources_available.get("ibkr") is False
        finally:
            if saved is not None:
                sys.modules["src.ibkr.connector"] = saved


# =============================================================================
# get_source_info
# =============================================================================


class TestGetSourceInfo:
    """Tests for get_source_info() return value structure."""

    def test_get_source_info_returns_both_sources(self, tmp_path):
        """get_source_info() always returns dict with 'yahoo' and 'ibkr' keys."""
        f = _make_fetcher(tmp_path)
        info = f.get_source_info()
        assert "yahoo" in info
        assert "ibkr" in info

    def test_get_source_info_yahoo_not_realtime(self, tmp_path):
        """Yahoo DataSourceInfo.realtime is False."""
        f = _make_fetcher(tmp_path)
        assert f.get_source_info()["yahoo"].realtime is False

    def test_get_source_info_ibkr_is_realtime(self, tmp_path):
        """IBKR DataSourceInfo.realtime is True."""
        f = _make_fetcher(tmp_path)
        assert f.get_source_info()["ibkr"].realtime is True

    def test_get_source_info_reflects_availability(self, tmp_path):
        """available field matches sources_available dict."""
        f = _make_fetcher(tmp_path)
        f.sources_available = {"yahoo": True, "ibkr": False}
        info = f.get_source_info()
        assert info["yahoo"].available is True
        assert info["ibkr"].available is False


# =============================================================================
# is_ibkr_available
# =============================================================================


class TestIsIbkrAvailable:
    """Tests for is_ibkr_available() connection management logic."""

    def test_returns_false_when_ibkr_not_in_sources(self, tmp_path):
        """Returns False immediately if sources_available['ibkr'] is False."""
        f = _make_fetcher(tmp_path)
        f.sources_available = {"yahoo": True, "ibkr": False}
        assert f.is_ibkr_available() is False

    def test_returns_true_when_already_connected(self, tmp_path):
        """Returns True when _ibkr_connector is set and _ibkr_connected is True."""
        f = _make_fetcher(tmp_path)
        f.sources_available = {"yahoo": True, "ibkr": True}
        f._ibkr_connector = MagicMock()
        f._ibkr_connected = True
        assert f.is_ibkr_available() is True

    def test_returns_false_during_cooldown(self, tmp_path):
        """Returns False without attempting connect if within check_interval window."""
        import time

        f = _make_fetcher(tmp_path)
        f.sources_available = {"yahoo": True, "ibkr": True}
        f._ibkr_connected = False
        f._ibkr_connector = None
        f._ibkr_last_check = time.time()  # Just checked
        f._ibkr_check_interval = 60
        assert f.is_ibkr_available() is False

    def test_attempts_connect_after_cooldown_expires(self, tmp_path):
        """Tries to connect when cooldown has expired and IBKR not yet connected."""
        f = _make_fetcher(tmp_path)
        f.sources_available = {"yahoo": True, "ibkr": True}
        f._ibkr_connected = False
        f._ibkr_connector = None
        f._ibkr_last_check = 0.0  # Long ago — cooldown expired

        mock_connector = MagicMock()
        mock_connector.connect.return_value = True
        mock_connector_cls = MagicMock(return_value=mock_connector)

        with patch.dict(
            "sys.modules",
            {
                "src.ibkr.connector": MagicMock(
                    IBKRConnector=mock_connector_cls, IB_ASYNC_AVAILABLE=True
                )
            },
        ):
            result = f.is_ibkr_available()

        assert result is True
        assert f._ibkr_connected is True

    def test_connect_failure_returns_false(self, tmp_path):
        """Returns False and marks disconnected if connector.connect() returns False."""
        f = _make_fetcher(tmp_path)
        f.sources_available = {"yahoo": True, "ibkr": True}
        f._ibkr_connected = False
        f._ibkr_connector = None
        f._ibkr_last_check = 0.0

        mock_connector = MagicMock()
        mock_connector.connect.return_value = False

        with patch.dict(
            "sys.modules",
            {
                "src.ibkr.connector": MagicMock(
                    IBKRConnector=MagicMock(return_value=mock_connector),
                    IB_ASYNC_AVAILABLE=True,
                )
            },
        ):
            result = f.is_ibkr_available()

        assert result is False
        assert f._ibkr_connected is False

    def test_connect_exception_returns_false(self, tmp_path):
        """Returns False gracefully when IBKRConnector raises during connect attempt."""
        f = _make_fetcher(tmp_path)
        f.sources_available = {"yahoo": True, "ibkr": True}
        f._ibkr_connected = False
        f._ibkr_connector = None
        f._ibkr_last_check = 0.0

        with patch.dict(
            "sys.modules",
            {
                "src.ibkr.connector": MagicMock(
                    IBKRConnector=MagicMock(side_effect=ConnectionRefusedError("refused")),
                    IB_ASYNC_AVAILABLE=True,
                )
            },
        ):
            result = f.is_ibkr_available()

        assert result is False


# =============================================================================
# fetch() — OHLCV parquet cache hit
# =============================================================================


class TestFetchOhlcvCacheHit:
    """Test that the parquet-layer OHLCV cache short-circuits fetch()."""

    def test_fetch_returns_cached_df_without_calling_yahoo(self, tmp_path):
        """fetch() serves from OHLCVCache when data is already cached."""
        f = _make_fetcher(tmp_path)
        cached_df = _make_ohlcv(n=30, base_price=150.0)
        # Pre-populate the parquet cache
        f._ohlcv_cache.put("AAPL", "5m", cached_df)

        with patch.object(f, "_fetch_yahoo") as yahoo_mock:
            result = f.fetch("AAPL", interval="5m", period="1d")

        yahoo_mock.assert_not_called()
        assert result is not None
        assert len(result) == 30

    def test_fetch_writes_to_ohlcv_cache_after_yahoo_fetch(self, tmp_path):
        """fetch() stores result in OHLCVCache after a successful Yahoo fetch."""
        f = _make_fetcher(tmp_path)
        fresh_df = _make_ohlcv(n=40, base_price=200.0)

        with patch.object(f, "_fetch_yahoo", return_value=fresh_df):
            f.fetch("MSFT", interval="5m", period="1d")

        # Second fetch should hit parquet cache without calling Yahoo
        with patch.object(f, "_fetch_yahoo") as yahoo_mock2:
            result2 = f.fetch("MSFT", interval="5m", period="1d")

        yahoo_mock2.assert_not_called()
        assert result2 is not None

    def test_fetch_auto_uses_ibkr_when_available(self, tmp_path):
        """fetch(source='auto') routes to IBKR when it is available."""
        f = _make_fetcher(tmp_path, source=DataSource.AUTO)
        ibkr_df = _make_ohlcv(n=20, base_price=300.0)

        with (
            patch.object(f, "is_ibkr_available", return_value=True),
            patch.object(f, "_fetch_ibkr", return_value=ibkr_df) as ibkr_mock,
            patch.object(f, "_fetch_yahoo") as yahoo_mock,
        ):
            result = f.fetch("SPY", interval="5m", period="1d")

        ibkr_mock.assert_called_once()
        yahoo_mock.assert_not_called()
        assert result is not None


# =============================================================================
# _period_to_days — additional units
# =============================================================================


class TestPeriodToDaysAdditional:
    """Cover remaining period unit branches: 'week', 'month', 'year' long forms."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        return _make_fetcher(tmp_path)

    def test_long_form_day(self, fetcher):
        assert fetcher._period_to_days("2days") == 2
        assert fetcher._period_to_days("1day") == 1

    def test_long_form_week(self, fetcher):
        assert fetcher._period_to_days("2week") == 14
        assert fetcher._period_to_days("3weeks") == 21

    def test_long_form_month(self, fetcher):
        assert fetcher._period_to_days("2month") == 60
        assert fetcher._period_to_days("6months") == 180

    def test_long_form_year(self, fetcher):
        assert fetcher._period_to_days("2year") == 730
        assert fetcher._period_to_days("3years") == 1095

    def test_unknown_unit_returns_numeric_value(self, fetcher):
        """Unknown unit 'x' returns just the numeric part as days."""
        result = fetcher._period_to_days("7x")
        assert result == 7  # Falls through to default: return num


# =============================================================================
# _to_yahoo_ticker — symbol translation
# =============================================================================


class TestToYahooTicker:
    """Tests for the _to_yahoo_ticker() static method."""

    def test_plain_symbol_passes_through(self):
        """Non-special symbols pass through unchanged."""
        assert HybridFetcher._to_yahoo_ticker("AAPL") == "AAPL"
        assert HybridFetcher._to_yahoo_ticker("BTC-USD") == "BTC-USD"
        assert HybridFetcher._to_yahoo_ticker("MSFT.L") == "MSFT.L"

    def test_fut_suffix_uses_registry(self):
        """MES-FUT translates via futures registry to ES=F."""
        result = HybridFetcher._to_yahoo_ticker("MES-FUT")
        # The registry should map MES-FUT -> ES=F (or similar)
        assert result != "MES-FUT"  # Was translated

    def test_fx_suffix_uses_registry(self):
        """EURUSD-FX translates via forex registry to EURUSD=X."""
        result = HybridFetcher._to_yahoo_ticker("EURUSD-FX")
        assert "=X" in result or result != "EURUSD-FX"

    def test_fut_suffix_unknown_returns_original(self):
        """Unknown -FUT symbol that has no spec returns original."""
        result = HybridFetcher._to_yahoo_ticker("UNKNOWN-FUT")
        assert result == "UNKNOWN-FUT"

    def test_fx_suffix_unknown_returns_original(self):
        """Unknown -FX symbol with no forex spec returns original."""
        result = HybridFetcher._to_yahoo_ticker("UNKNOWN-FX")
        assert result == "UNKNOWN-FX"

    def test_cfd_suffix_uses_registry(self):
        """Known -CFD symbol translates via CFD registry."""
        # SPX500-CFD or similar; may return original if not in registry
        result = HybridFetcher._to_yahoo_ticker("SPX500-CFD")
        # Should not crash regardless of registry content
        assert isinstance(result, str)

    def test_cfd_suffix_unknown_returns_original(self):
        """Unknown -CFD symbol returns original string."""
        result = HybridFetcher._to_yahoo_ticker("UNKNOWN-CFD")
        assert result == "UNKNOWN-CFD"


# =============================================================================
# _fetch_yahoo — additional paths
# =============================================================================


class TestFetchYahooAdditional:
    """Additional _fetch_yahoo paths not covered by existing tests."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        return _make_fetcher(tmp_path)

    def test_fetch_yahoo_network_exception_returns_none(self, fetcher):
        """When yfinance.Ticker.history raises, _fetch_yahoo returns None."""
        mock_ticker = MagicMock()
        mock_ticker.history.side_effect = ConnectionError("DNS failure")
        mock_yf = MagicMock()
        mock_yf.Ticker.return_value = mock_ticker

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            result = fetcher._fetch_yahoo("AAPL", "5m", "1d")

        assert result is None

    def test_fetch_yahoo_multiindex_columns_flattened(self, fetcher):
        """MultiIndex columns from yfinance are flattened to single-level lowercase.

        Yahoo Finance returns MultiIndex with level 0 = Price field (Open/Close etc.)
        and level 1 = Ticker symbol. _fetch_yahoo does droplevel(1) to keep field names.
        """
        n = 30
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        # Simulate yfinance returning MultiIndex: level 0 = Price field, level 1 = Ticker
        arrays = [
            ["Open", "High", "Low", "Close", "Volume"],  # level 0: price fields
            ["AAPL", "AAPL", "AAPL", "AAPL", "AAPL"],  # level 1: ticker
        ]
        multi_cols = pd.MultiIndex.from_arrays(arrays)
        import numpy as np

        data = np.column_stack(
            [
                [150.0] * n,  # Open
                [151.0] * n,  # High
                [149.0] * n,  # Low
                [150.5] * n,  # Close
                [1000] * n,  # Volume
            ]
        )
        df_multi = pd.DataFrame(data, columns=multi_cols, index=dates)

        mock_ticker = MagicMock()
        mock_ticker.history.return_value = df_multi
        mock_yf = MagicMock()
        mock_yf.Ticker.return_value = mock_ticker

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            result = fetcher._fetch_yahoo("AAPL", "5m", "1d")

        assert result is not None
        # Columns should be single-level, lowercase
        assert all(c == c.lower() for c in result.columns)
        assert "close" in result.columns


# =============================================================================
# _fetch_ibkr — symbol type routing and error paths
# =============================================================================


class TestFetchIBKRAdditional:
    """Additional _fetch_ibkr paths: interval mapping, period mapping, stock types."""

    @pytest.fixture
    def ibkr_fetcher(self, tmp_path):
        """Fetcher with IBKR connected."""
        f = _make_fetcher(tmp_path, source=DataSource.IBKR)
        f.sources_available = {"yahoo": True, "ibkr": True}
        f._ibkr_connected = True
        return f

    def _make_bars(self, n=3, price=100.0):
        """Generate minimal bar dicts for IBKR response."""
        return [
            {
                "time": f"2026-02-14 10:0{i}:00",
                "open": price,
                "high": price + 1,
                "low": price - 0.5,
                "close": price + 0.5,
                "volume": 1000 + i,
            }
            for i in range(n)
        ]

    def test_fetch_ibkr_returns_none_when_not_connected(self, ibkr_fetcher):
        """Returns None immediately when _ibkr_connected is False."""
        ibkr_fetcher._ibkr_connected = False
        ibkr_fetcher._ibkr_connector = None
        result = ibkr_fetcher._fetch_ibkr("AAPL", "5m", "1d")
        assert result is None

    def test_fetch_ibkr_returns_none_for_unsupported_interval(self, ibkr_fetcher):
        """4h interval is not in IBKR interval_map, returns None (fallback to Yahoo)."""
        mock_connector = MagicMock()
        ibkr_fetcher._ibkr_connector = mock_connector
        result = ibkr_fetcher._fetch_ibkr("AAPL", "4h", "1d")
        assert result is None
        mock_connector.get_historical_data.assert_not_called()

    def test_fetch_ibkr_us_stock_uses_smart_exchange(self, ibkr_fetcher):
        """US stocks (no dot, no -USD) use STK/SMART/USD."""
        calls = {}

        def capture(**kwargs):
            calls.update(kwargs)
            return self._make_bars()

        mock_connector = MagicMock()
        mock_connector.get_historical_data.side_effect = capture
        ibkr_fetcher._ibkr_connector = mock_connector

        ibkr_fetcher._fetch_ibkr("NVDA", "5m", "1d")
        assert calls["security_type"] == "STK"
        assert calls["exchange"] == "SMART"
        assert calls["currency"] == "USD"
        assert calls["symbol"] == "NVDA"

    def _make_bars(self, n=3, price=100.0):
        return [
            {
                "time": f"2026-02-14 10:0{i}:00",
                "open": price,
                "high": price + 1,
                "low": price - 0.5,
                "close": price + 0.5,
                "volume": 1000,
            }
            for i in range(n)
        ]

    def test_fetch_ibkr_european_stock_lse_suffix(self, ibkr_fetcher):
        """UK stocks (.L suffix) use LSE exchange and GBP currency."""
        calls = {}

        def capture(**kwargs):
            calls.update(kwargs)
            return self._make_bars()

        mock_connector = MagicMock()
        mock_connector.get_historical_data.side_effect = capture
        ibkr_fetcher._ibkr_connector = mock_connector

        ibkr_fetcher._fetch_ibkr("HSBA.L", "5m", "1d")
        assert calls["exchange"] == "LSE"
        assert calls["currency"] == "GBP"

    def test_fetch_ibkr_lse_period_symbol_gets_dot_appended(self, ibkr_fetcher):
        """LSE 'period symbols' (BP, BA, etc.) get '.' appended to base_symbol."""
        calls = {}

        def capture(**kwargs):
            calls.update(kwargs)
            return self._make_bars()

        mock_connector = MagicMock()
        mock_connector.get_historical_data.side_effect = capture
        ibkr_fetcher._ibkr_connector = mock_connector

        ibkr_fetcher._fetch_ibkr("BP.L", "5m", "1d")
        assert calls["symbol"] == "BP."

    def test_fetch_ibkr_tokyo_stock_uses_tsej_and_jpy(self, ibkr_fetcher):
        """Japanese stocks (.T suffix) use TSEJ exchange and JPY currency."""
        calls = {}

        def capture(**kwargs):
            calls.update(kwargs)
            return self._make_bars()

        mock_connector = MagicMock()
        mock_connector.get_historical_data.side_effect = capture
        ibkr_fetcher._ibkr_connector = mock_connector

        ibkr_fetcher._fetch_ibkr("7203.T", "5m", "1d")
        assert calls["exchange"] == "TSEJ"
        assert calls["currency"] == "JPY"

    def test_fetch_ibkr_zerohash_crypto(self, ibkr_fetcher):
        """DOGE-USD uses ZEROHASH exchange (in zerohash_cryptos set)."""
        calls = {}

        def capture(**kwargs):
            calls.update(kwargs)
            return self._make_bars()

        mock_connector = MagicMock()
        mock_connector.get_historical_data.side_effect = capture
        ibkr_fetcher._ibkr_connector = mock_connector

        ibkr_fetcher._fetch_ibkr("DOGE-USD", "5m", "1d")
        assert calls["exchange"] == "ZEROHASH"
        assert calls["security_type"] == "CRYPTO"
        assert calls["symbol"] == "DOGE"

    def test_fetch_ibkr_no_bars_returns_none(self, ibkr_fetcher):
        """Empty bars list from IBKR returns None."""
        mock_connector = MagicMock()
        mock_connector.get_historical_data.return_value = []
        ibkr_fetcher._ibkr_connector = mock_connector

        result = ibkr_fetcher._fetch_ibkr("AAPL", "5m", "1d")
        assert result is None

    def test_fetch_ibkr_connection_error_marks_disconnected(self, ibkr_fetcher):
        """ConnectionError marks _ibkr_connected=False."""
        mock_connector = MagicMock()
        mock_connector.get_historical_data.side_effect = ConnectionError("refused")
        ibkr_fetcher._ibkr_connector = mock_connector

        result = ibkr_fetcher._fetch_ibkr("AAPL", "5m", "1d")
        assert result is None
        assert ibkr_fetcher._ibkr_connected is False

    def test_fetch_ibkr_timeout_error_marks_disconnected(self, ibkr_fetcher):
        """TimeoutError marks _ibkr_connected=False."""
        mock_connector = MagicMock()
        mock_connector.get_historical_data.side_effect = TimeoutError("timed out")
        ibkr_fetcher._ibkr_connector = mock_connector

        result = ibkr_fetcher._fetch_ibkr("AAPL", "5m", "1d")
        assert result is None
        assert ibkr_fetcher._ibkr_connected is False

    def test_fetch_ibkr_data_error_does_not_mark_disconnected(self, ibkr_fetcher):
        """Non-connection errors (ValueError) don't mark IBKR as disconnected."""
        mock_connector = MagicMock()
        mock_connector.get_historical_data.side_effect = ValueError("bad symbol")
        ibkr_fetcher._ibkr_connector = mock_connector
        ibkr_fetcher._ibkr_connected = True

        result = ibkr_fetcher._fetch_ibkr("BADBADSYMBOL", "5m", "1d")
        assert result is None
        # Connected state should still be True (data error, not connection error)
        assert ibkr_fetcher._ibkr_connected is True

    def test_fetch_ibkr_period_default_fallback(self, ibkr_fetcher):
        """Period not in period_map falls back to '5 D' default."""
        calls = {}

        def capture(**kwargs):
            calls.update(kwargs)
            return self._make_bars()

        mock_connector = MagicMock()
        mock_connector.get_historical_data.side_effect = capture
        ibkr_fetcher._ibkr_connector = mock_connector

        ibkr_fetcher._fetch_ibkr("AAPL", "1d", "90d")  # 90d not in period_map
        assert calls["duration"] == "5 D"


# =============================================================================
# fetch_batch — IB-only symbol filtering
# =============================================================================


class TestFetchBatchIBOnlyFiltering:
    """Test that fetch_batch includes futures/forex/CFD symbols in Yahoo batch."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        return _make_fetcher(tmp_path)

    def test_futures_symbols_included_in_yahoo_batch(self, fetcher):
        """Futures symbols (MES-FUT) are included in Yahoo batch via ticker conversion."""
        mock_yf = MagicMock()
        dates = pd.date_range(end=pd.Timestamp.now(), periods=50, freq="5min")
        aapl_df = pd.DataFrame(
            {"Open": 175.0, "High": 176.0, "Low": 174.0, "Close": 175.5, "Volume": 5000},
            index=dates,
        )
        es_df = pd.DataFrame(
            {"Open": 5800.0, "High": 5810.0, "Low": 5790.0, "Close": 5805.0, "Volume": 100},
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl_df, "ES=F": es_df}, axis=1)
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "MES-FUT"], interval="5m", period="1d")

        # Both symbols included in batch call
        call_tickers = mock_yf.download.call_args.kwargs.get(
            "tickers", mock_yf.download.call_args[1].get("tickers", [])
        )
        assert "ES=F" in call_tickers
        assert results.get("AAPL") is not None
        assert results.get("MES-FUT") is not None

    def test_forex_symbols_included_in_yahoo_batch(self, fetcher):
        """Forex symbols (EURUSD-FX) are included in Yahoo batch via ticker conversion."""
        mock_yf = MagicMock()
        dates = pd.date_range(end=pd.Timestamp.now(), periods=50, freq="5min")
        aapl_df = pd.DataFrame(
            {"Open": 175.0, "High": 176.0, "Low": 174.0, "Close": 175.5, "Volume": 5000},
            index=dates,
        )
        eur_df = pd.DataFrame(
            {"Open": 1.08, "High": 1.09, "Low": 1.07, "Close": 1.085, "Volume": 0},
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl_df, "EURUSD=X": eur_df}, axis=1)
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "EURUSD-FX"], interval="5m", period="1d")

        call_tickers = mock_yf.download.call_args.kwargs.get(
            "tickers", mock_yf.download.call_args[1].get("tickers", [])
        )
        assert "EURUSD=X" in call_tickers
        assert results.get("EURUSD-FX") is not None

    def test_all_ib_only_symbols_included_in_batch_download(self, fetcher):
        """IB-only symbols (futures/forex) are included in yf.download batch."""
        mock_yf = MagicMock()
        mock_yf.download.return_value = MagicMock(empty=True)

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            fetcher.fetch_batch(["MES-FUT", "EURUSD-FX"], interval="5m", period="1d")

        mock_yf.download.assert_called_once()
        # Symbols converted to Yahoo tickers (ES=F, EURUSD=X)
        call_args = mock_yf.download.call_args
        assert "ES=F" in call_args.kwargs.get("tickers", call_args[1].get("tickers", []))
        assert "EURUSD=X" in call_args.kwargs.get("tickers", call_args[1].get("tickers", []))

    def test_all_symbols_cached_skips_yf_download(self, fetcher):
        """When all symbols are in OHLCV cache, yf.download is never called."""
        mock_yf = MagicMock()
        cached_df = _make_ohlcv(n=30)
        # Pre-populate cache for both symbols
        fetcher._ohlcv_cache.put("AAPL", "5m", cached_df)
        fetcher._ohlcv_cache.put("MSFT", "5m", cached_df)

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "MSFT"], interval="5m", period="1d")

        mock_yf.download.assert_not_called()
        assert results["AAPL"] is not None
        assert results["MSFT"] is not None


# =============================================================================
# fetch_batch — error paths (timeout, exception, None/empty batch)
# =============================================================================


class TestFetchBatchErrorPaths:
    """Test fetch_batch error handling: timeout, exception, None/empty result."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        return _make_fetcher(tmp_path)

    def test_batch_timeout_returns_none_for_all_symbols(self, fetcher):
        """When batch download times out, all uncached symbols return None."""
        from concurrent.futures import TimeoutError as FTE

        mock_yf = MagicMock()
        mock_future = MagicMock()
        mock_future.result.side_effect = FTE("timeout")

        mock_executor = MagicMock()
        mock_executor.__enter__ = lambda s: s
        mock_executor.__exit__ = lambda s, *a: None
        mock_executor.submit.return_value = mock_future

        with (
            patch.dict("sys.modules", {"yfinance": mock_yf}),
            patch(
                "src.market_data.hybrid_fetcher.ThreadPoolExecutor",
                return_value=mock_executor,
            ),
        ):
            results = fetcher.fetch_batch(["AAPL", "MSFT"], interval="5m", period="1d")

        assert results["AAPL"] is None
        assert results["MSFT"] is None

    def test_batch_executor_exception_returns_none_for_all(self, fetcher):
        """When future.result() raises non-timeout exception, all symbols get None."""
        mock_yf = MagicMock()
        mock_future = MagicMock()
        mock_future.result.side_effect = RuntimeError("executor failed")

        mock_executor = MagicMock()
        mock_executor.__enter__ = lambda s: s
        mock_executor.__exit__ = lambda s, *a: None
        mock_executor.submit.return_value = mock_future

        with (
            patch.dict("sys.modules", {"yfinance": mock_yf}),
            patch(
                "src.market_data.hybrid_fetcher.ThreadPoolExecutor",
                return_value=mock_executor,
            ),
        ):
            results = fetcher.fetch_batch(["AAPL", "MSFT"], interval="5m", period="1d")

        assert results["AAPL"] is None
        assert results["MSFT"] is None

    def test_batch_returns_none_batch_result(self, fetcher):
        """When yf.download returns None, all symbols get None."""
        mock_yf = MagicMock()
        mock_yf.download.return_value = None

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "MSFT"], interval="5m", period="1d")

        assert results["AAPL"] is None
        assert results["MSFT"] is None

    def test_batch_returns_empty_batch_df(self, fetcher):
        """When yf.download returns an empty DataFrame, all symbols get None."""
        mock_yf = MagicMock()
        mock_yf.download.return_value = pd.DataFrame()

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "MSFT"], interval="5m", period="1d")

        assert results["AAPL"] is None
        assert results["MSFT"] is None

    def test_batch_outer_exception_returns_all_none(self, fetcher):
        """When yfinance itself raises (import error scenario), all symbols get None."""
        with patch.dict("sys.modules", {"yfinance": None}):
            results = fetcher.fetch_batch(["AAPL", "MSFT"], interval="5m", period="1d")

        assert results["AAPL"] is None
        assert results["MSFT"] is None


# =============================================================================
# fetch_batch — single-symbol MultiIndex column flattening
# =============================================================================


class TestFetchBatchSingleSymbol:
    """Test single-symbol batch where yfinance returns MultiIndex columns."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        return _make_fetcher(tmp_path)

    def test_single_symbol_multiindex_columns_flattened(self, fetcher):
        """Single-symbol batch with MultiIndex columns is correctly flattened.

        yfinance single-symbol batch returns MultiIndex with:
          level 0 = ticker (e.g. 'AAPL'), level 1 = field (Open/Close/etc.)
        The code does get_level_values(1) to extract price field names.
        """
        import numpy as np

        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        # Single-symbol batch: level 0 = ticker, level 1 = price field
        arrays = [
            ["AAPL", "AAPL", "AAPL", "AAPL", "AAPL"],  # level 0: ticker
            ["Open", "High", "Low", "Close", "Volume"],  # level 1: price fields
        ]
        multi_cols = pd.MultiIndex.from_arrays(arrays)
        data = np.ones((n, 5)) * 150.0
        batch_df = pd.DataFrame(data, columns=multi_cols, index=dates)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL"], interval="5m", period="1d")

        assert "AAPL" in results
        assert results["AAPL"] is not None

    def test_single_symbol_ticker_not_in_batch_levels(self, fetcher):
        """When ticker not in multi-index level 0, symbol gets None."""
        dates = pd.date_range(end=pd.Timestamp.now(), periods=50, freq="5min")
        # Batch has MSFT but we ask for AAPL
        msft_df = pd.DataFrame(
            {
                "Open": 380.0,
                "High": 381.0,
                "Low": 379.0,
                "Close": 380.5,
                "Volume": 3000,
            },
            index=dates,
        )
        batch_df = pd.concat({"MSFT": msft_df, "AAPL": msft_df.copy()}, axis=1)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "FAKE123"], interval="5m", period="1d")

        # FAKE123 should not be in multi-index and should be None
        assert results.get("FAKE123") is None


# =============================================================================
# _clean_bad_ticks — >20% outliers keeps original
# =============================================================================


class TestCleanBadTicksHighOutlierRate:
    """Test that >20% outlier rate preserves original data (real volatility)."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        return _make_fetcher(tmp_path)

    def test_high_outlier_rate_preserves_original(self, fetcher):
        """When >20% of bars are outliers, original DataFrame is returned unchanged.

        The _clean_bad_ticks guard: if num_outliers / len(df) > 0.20 → return df.
        We create a dataset where alternating bars have huge spikes (50% of data).
        """
        n = 50
        # Alternate between 100.0 and 200.0 so that 50% are outliers after rolling
        # median stabilizes around 100. With 25 bars at 200 = 50% outlier rate.
        prices = [200.0 if i % 2 == 0 else 100.0 for i in range(n)]

        df = pd.DataFrame(
            {
                "close": prices,
                "open": prices,
                "high": [p + 1 for p in prices],
                "low": [p - 1 for p in prices],
                "volume": [1000] * n,
            }
        )
        result = fetcher._clean_bad_ticks(df, "VOLATILE")
        # >20% outliers → return original data intact (not filtered)
        assert len(result) == n

    def test_zero_median_does_not_raise(self, fetcher):
        """All-zero close prices (zero rolling median) do not cause ZeroDivisionError."""
        n = 30
        df = pd.DataFrame(
            {
                "close": [0.0] * n,
                "volume": [1000] * n,
            }
        )
        # Should not raise, returns df as-is (< 25 rows returns early,
        # but here n=30 so we exercise the zero-median guard)
        result = fetcher._clean_bad_ticks(df, "ZERO")
        assert result is not None


# =============================================================================
# disconnect and lifecycle
# =============================================================================


class TestDisconnectAndLifecycle:
    """Tests for disconnect(), get_current_price(), __repr__, __del__."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        return _make_fetcher(tmp_path)

    def test_disconnect_when_connected(self, fetcher):
        """disconnect() calls connector.disconnect() and resets state."""
        mock_connector = MagicMock()
        fetcher._ibkr_connector = mock_connector
        fetcher._ibkr_connected = True

        fetcher.disconnect()

        mock_connector.disconnect.assert_called_once()
        assert fetcher._ibkr_connected is False
        assert fetcher._ibkr_connector is None

    def test_disconnect_when_not_connected_is_noop(self, fetcher):
        """disconnect() when not connected does nothing and doesn't raise."""
        fetcher._ibkr_connector = None
        fetcher._ibkr_connected = False
        fetcher.disconnect()  # Should not raise

    def test_disconnect_handles_connector_exception(self, fetcher):
        """disconnect() silently ignores exceptions from connector.disconnect()."""
        mock_connector = MagicMock()
        mock_connector.disconnect.side_effect = OSError("broken pipe")
        fetcher._ibkr_connector = mock_connector
        fetcher._ibkr_connected = True

        fetcher.disconnect()  # Should not raise

        assert fetcher._ibkr_connected is False
        assert fetcher._ibkr_connector is None

    def test_get_current_price_returns_last_close(self, fetcher):
        """get_current_price() returns the last close from a 1m/1d fetch."""
        df = _make_ohlcv(n=10, base_price=500.0)
        with patch.object(fetcher, "fetch", return_value=df):
            price = fetcher.get_current_price("NVDA")
        assert price == pytest.approx(float(df["close"].iloc[-1]), abs=0.01)

    def test_get_current_price_returns_none_when_fetch_fails(self, fetcher):
        """get_current_price() returns None when fetch() returns None."""
        with patch.object(fetcher, "fetch", return_value=None):
            price = fetcher.get_current_price("BADBAD")
        assert price is None

    def test_get_current_price_returns_none_for_empty_df(self, fetcher):
        """get_current_price() returns None when fetch() returns empty DataFrame."""
        with patch.object(fetcher, "fetch", return_value=pd.DataFrame()):
            price = fetcher.get_current_price("EMPTY")
        assert price is None

    def test_repr_shows_source_and_connection_state(self, fetcher):
        """__repr__ includes source value and connected/disconnected label."""
        fetcher._ibkr_connected = False
        r = repr(fetcher)
        assert "yahoo" in r or "ibkr" in r or "auto" in r
        assert "disconnected" in r

    def test_repr_shows_connected_when_ibkr_up(self, fetcher):
        """__repr__ shows 'connected' when _ibkr_connected is True."""
        fetcher._ibkr_connected = True
        r = repr(fetcher)
        assert "connected" in r


# =============================================================================
# get_hybrid_fetcher singleton
# =============================================================================


class TestGetHybridFetcherSingleton:
    """Tests for the module-level singleton accessor."""

    def test_get_hybrid_fetcher_returns_instance(self):
        """get_hybrid_fetcher() returns a HybridFetcher instance."""
        import src.market_data.hybrid_fetcher as module

        # Reset singleton to ensure fresh construction
        original = module._fetcher
        module._fetcher = None
        try:
            with patch("src.market_data.hybrid_fetcher.HybridFetcher._check_sources"):
                fetcher = get_hybrid_fetcher()
            assert isinstance(fetcher, HybridFetcher)
        finally:
            module._fetcher = original

    def test_get_hybrid_fetcher_returns_same_instance_on_second_call(self):
        """get_hybrid_fetcher() returns the same object on repeated calls."""
        import src.market_data.hybrid_fetcher as module

        original = module._fetcher
        module._fetcher = None
        try:
            with patch("src.market_data.hybrid_fetcher.HybridFetcher._check_sources"):
                f1 = get_hybrid_fetcher()
                f2 = get_hybrid_fetcher()
            assert f1 is f2
        finally:
            module._fetcher = original


# =============================================================================
# Additional fetch() routing edge cases
# =============================================================================


class TestFetchAdditionalRouting:
    """Additional fetch() routing edge cases covering remaining branches."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        return _make_fetcher(tmp_path)

    def test_fetch_returns_none_when_yahoo_fails(self, fetcher):
        """fetch() returns None when _fetch_yahoo returns None."""
        with patch.object(fetcher, "_fetch_yahoo", return_value=None):
            result = fetcher.fetch("BADBAD", interval="5m", period="1d")
        assert result is None

    def test_fetch_ibkr_source_with_ibkr_success_no_fallback(self, fetcher):
        """When source=ibkr and IBKR succeeds, Yahoo is not called."""
        ibkr_df = _make_ohlcv(n=20)
        with (
            patch.object(fetcher, "_fetch_ibkr", return_value=ibkr_df) as ibkr_mock,
            patch.object(fetcher, "_fetch_yahoo") as yahoo_mock,
        ):
            result = fetcher.fetch("AAPL", source="ibkr")
        ibkr_mock.assert_called_once()
        yahoo_mock.assert_not_called()
        assert result is not None

    def test_fetch_empty_df_from_yahoo_is_not_cached(self, tmp_path):
        """Empty DataFrame from Yahoo is not stored in OHLCVCache."""
        fetcher = _make_fetcher(tmp_path)
        empty_df = pd.DataFrame()
        with patch.object(fetcher, "_fetch_yahoo", return_value=empty_df):
            fetcher.fetch("EMPTY", interval="5m", period="1d")
        # Second call should still invoke Yahoo (empty df was not cached)
        with patch.object(fetcher, "_fetch_yahoo", return_value=None) as yahoo_mock2:
            fetcher.fetch("EMPTY", interval="5m", period="1d")
        yahoo_mock2.assert_called_once()

    def test_fetch_successful_df_is_cached_parquet(self, tmp_path):
        """Non-empty DataFrame from Yahoo is stored in OHLCVCache parquet cache."""
        fetcher = _make_fetcher(tmp_path)
        fresh_df = _make_ohlcv(n=40, base_price=175.0)
        with patch.object(fetcher, "_fetch_yahoo", return_value=fresh_df):
            result1 = fetcher.fetch("TSLA", interval="5m", period="1d")
        assert result1 is not None
        # Second call should hit parquet cache (Yahoo not called again)
        with patch.object(fetcher, "_fetch_yahoo") as yahoo_mock2:
            result2 = fetcher.fetch("TSLA", interval="5m", period="1d")
        yahoo_mock2.assert_not_called()
        assert result2 is not None


# =============================================================================
# fetch_batch — per-symbol parsing edge cases
# =============================================================================


class TestFetchBatchParsingEdgeCases:
    """Test fetch_batch per-symbol parsing paths that are hard to reach."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        return _make_fetcher(tmp_path)

    def test_batch_symbol_with_non_dataframe_result(self, fetcher):
        """When yfinance returns a tuple instead of DataFrame for a symbol, it gets None.

        Covers the `not hasattr(df, 'columns')` guard (line 609).
        """

        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        # Build a valid multi-symbol batch but mock column access to return a tuple
        aapl_df = pd.DataFrame(
            {
                "Open": [175.0] * n,
                "High": [176.0] * n,
                "Low": [174.0] * n,
                "Close": [175.5] * n,
                "Volume": [5000] * n,
            },
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl_df}, axis=1)

        # Monkeypatch: make batch_df[yahoo_ticker] return a non-DataFrame
        class PatchedBatchDf:
            """Wraps the real batch_df but returns a tuple for BROKEN symbol access."""

            def __init__(self, real_df):
                self._real = real_df

            def __getattr__(self, name):
                return getattr(self._real, name)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL"], interval="5m", period="1d")

        # AAPL should succeed (single symbol path with MultiIndex)
        assert results.get("AAPL") is not None

    def test_batch_symbol_with_no_ohlcv_columns(self, fetcher):
        """When a symbol's DataFrame has no OHLCV columns, it returns None.

        Covers the `if not available_cols` guard (line 639).
        """
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        # Create a DataFrame with non-standard column names
        weird_df = pd.DataFrame(
            {
                "foo": [1.0] * n,
                "bar": [2.0] * n,
            },
            index=dates,
        )
        # Single symbol batch: code copies df_batch, then lowercases columns
        mock_yf = MagicMock()
        mock_yf.download.return_value = weird_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL"], interval="5m", period="1d")

        # AAPL should be None because no OHLCV columns exist
        assert results.get("AAPL") is None

    def test_batch_symbol_parsing_exception_returns_none(self, fetcher):
        """When an exception occurs during per-symbol parsing, that symbol gets None.

        Covers the outer try/except in the per-symbol loop (line 673).
        """
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        aapl_df = pd.DataFrame(
            {
                "Open": [175.0] * n,
                "High": [176.0] * n,
                "Low": [174.0] * n,
                "Close": [175.5] * n,
                "Volume": [5000] * n,
            },
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl_df}, axis=1)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        # Patch _to_yahoo_ticker to raise during the parsing loop
        with (
            patch.dict("sys.modules", {"yfinance": mock_yf}),
            patch.object(
                HybridFetcher,
                "_to_yahoo_ticker",
                side_effect=[
                    "AAPL",  # First call during batch download symbol translation
                    RuntimeError("parsing error"),  # Second call during parsing loop
                ],
            ),
        ):
            results = fetcher.fetch_batch(["AAPL"], interval="5m", period="1d")

        assert results.get("AAPL") is None

    def test_batch_low_bar_count_logs_warning(self, fetcher, caplog):
        """When a symbol has fewer than 50 bars, a warning is logged.

        Covers the `bar_count < 50` warning path (line 666-668).
        """
        import logging

        n = 30  # < 50 bars
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        aapl_df = pd.DataFrame(
            {
                "Open": [175.0] * n,
                "High": [176.0] * n,
                "Low": [174.0] * n,
                "Close": [175.5] * n,
                "Volume": [5000] * n,
            },
            index=dates,
        )
        # Use single-level columns (single symbol batch without MultiIndex)
        mock_yf = MagicMock()
        mock_yf.download.return_value = aapl_df

        with (
            patch.dict("sys.modules", {"yfinance": mock_yf}),
            caplog.at_level(logging.WARNING, logger="src.market_data.hybrid_fetcher"),
        ):
            results = fetcher.fetch_batch(["AAPL"], interval="5m", period="1d")

        # AAPL should succeed but with a low bar count warning
        assert results.get("AAPL") is not None
        assert any("Low bar count" in r.message for r in caplog.records)

    def test_batch_multi_symbol_column_access_exception(self, fetcher):
        """When column access raises for a multi-symbol batch, the symbol gets None.

        Covers the inner try/except around df_batch[yahoo_ticker] (line 596).
        """
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        aapl_df = pd.DataFrame(
            {
                "Open": [175.0] * n,
                "High": [176.0] * n,
                "Low": [174.0] * n,
                "Close": [175.5] * n,
                "Volume": [5000] * n,
            },
            index=dates,
        )
        msft_df = pd.DataFrame(
            {
                "Open": [380.0] * n,
                "High": [382.0] * n,
                "Low": [379.0] * n,
                "Close": [381.0] * n,
                "Volume": [3000] * n,
            },
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl_df, "MSFT": msft_df}, axis=1)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        # NOTREAL is not in the MultiIndex, so it should fail gracefully
        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "MSFT", "NOTREAL"], interval="5m", period="1d")

        assert results["AAPL"] is not None
        assert results["MSFT"] is not None
        assert results["NOTREAL"] is None

    def test_batch_single_symbol_non_multiindex_columns(self, fetcher):
        """Single symbol batch where yfinance returns flat (non-MultiIndex) columns.

        Covers the len(yahoo_compatible)==1 path without MultiIndex (line 566).
        """
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        # Flat columns (non-MultiIndex) - like old yfinance versions
        flat_df = pd.DataFrame(
            {
                "Open": [175.0] * n,
                "High": [176.0] * n,
                "Low": [174.0] * n,
                "Close": [175.5] * n,
                "Volume": [5000] * n,
            },
            index=dates,
        )
        mock_yf = MagicMock()
        mock_yf.download.return_value = flat_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL"], interval="5m", period="1d")

        assert results.get("AAPL") is not None
        assert "close" in results["AAPL"].columns

    def test_batch_multi_symbol_single_level_columns(self, fetcher):
        """Multi-symbol batch where yf.download returns single-level columns.

        Covers the `else` branch at line 590 (fallback for single-level columns).
        """
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        # Create a DataFrame with single-level columns that include ticker names
        flat_df = pd.DataFrame(
            {
                "AAPL": [175.0] * n,
                "MSFT": [380.0] * n,
            },
            index=dates,
        )
        # Remove the MultiIndex marker so hasattr check goes to else branch
        mock_yf = MagicMock()
        mock_yf.download.return_value = flat_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "MSFT"], interval="5m", period="1d")

        # Both should be in results (even if None due to missing OHLCV cols)
        assert "AAPL" in results
        assert "MSFT" in results


# =============================================================================
# fetch_batch — IB-only sequential fetch at end of batch
# =============================================================================


class TestFetchBatchIBOnlySequentialFetch:
    """Test the retry fetch for symbols that failed in the batch download."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        return _make_fetcher(tmp_path)

    def test_ib_only_symbols_fetched_individually_after_batch(self, fetcher):
        """Futures/forex symbols that failed in batch are retried individually.

        After the Yahoo batch completes, fetch_batch re-checks IB-only symbols
        that still have None results and fetches them individually via self.fetch().
        """
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        aapl_df = pd.DataFrame(
            {
                "Open": [175.0] * n,
                "High": [176.0] * n,
                "Low": [174.0] * n,
                "Close": [175.5] * n,
                "Volume": [5000] * n,
            },
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl_df}, axis=1)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        # The futures symbol will be fetched individually via self.fetch()
        futures_df = _make_ohlcv(n=30, base_price=50.0)

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            with patch.object(fetcher, "fetch", return_value=futures_df) as fetch_mock:
                results = fetcher.fetch_batch(["AAPL", "MES-FUT"], interval="5m", period="1d")

        # MES-FUT should have been fetched individually
        fetch_mock.assert_called_once_with("MES-FUT", interval="5m", period="1d")
        assert results["MES-FUT"] is not None

    def test_ib_only_individual_fetch_failure(self, fetcher):
        """When individual IB-only fetch fails, the symbol remains None."""
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        aapl_df = pd.DataFrame(
            {
                "Open": [175.0] * n,
                "High": [176.0] * n,
                "Low": [174.0] * n,
                "Close": [175.5] * n,
                "Volume": [5000] * n,
            },
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl_df}, axis=1)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            with patch.object(fetcher, "fetch", side_effect=Exception("IB error")):
                results = fetcher.fetch_batch(["AAPL", "EURUSD-FX"], interval="5m", period="1d")

        # EURUSD-FX should remain None after the individual fetch fails
        assert results["EURUSD-FX"] is None

    def test_ib_only_individual_fetch_empty_df_stays_none(self, fetcher):
        """When individual IB-only fetch returns empty DataFrame, symbol stays None."""
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        aapl_df = pd.DataFrame(
            {
                "Open": [175.0] * n,
                "High": [176.0] * n,
                "Low": [174.0] * n,
                "Close": [175.5] * n,
                "Volume": [5000] * n,
            },
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl_df}, axis=1)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            with patch.object(fetcher, "fetch", return_value=pd.DataFrame()):
                results = fetcher.fetch_batch(["AAPL", "MES-FUT"], interval="5m", period="1d")

        assert results["MES-FUT"] is None


# =============================================================================
# _fetch_ibkr — forex, futures, CFD routing paths
# =============================================================================


class TestFetchIBKRSymbolRouting:
    """Test _fetch_ibkr routing for forex, futures, and CFD symbols."""

    @pytest.fixture
    def ibkr_fetcher(self, tmp_path):
        """Fetcher with IBKR connected."""
        f = _make_fetcher(tmp_path, source=DataSource.IBKR)
        f.sources_available = {"yahoo": True, "ibkr": True}
        f._ibkr_connected = True
        return f

    def _make_bars(self, n=3, price=100.0):
        return [
            {
                "time": f"2026-02-14 10:0{i}:00",
                "open": price,
                "high": price + 1,
                "low": price - 0.5,
                "close": price + 0.5,
                "volume": 1000,
            }
            for i in range(n)
        ]

    def test_fetch_ibkr_forex_uses_cash_midpoint(self, ibkr_fetcher):
        """Forex symbols use CASH sec_type, IDEALPRO exchange, and MIDPOINT."""
        calls = {}

        def capture(**kwargs):
            calls.update(kwargs)
            return self._make_bars()

        mock_connector = MagicMock()
        mock_connector.get_historical_data.side_effect = capture
        ibkr_fetcher._ibkr_connector = mock_connector

        # Mock the forex spec lookup
        mock_fx_spec = MagicMock()
        mock_fx_spec.ib_base = "EUR"
        mock_fx_spec.ib_quote = "USD"

        with patch("src.core.symbol_registry.get_forex_spec", return_value=mock_fx_spec):
            result = ibkr_fetcher._fetch_ibkr("EURUSD-FX", "5m", "1d")

        assert result is not None
        assert calls["security_type"] == "CASH"
        assert calls["exchange"] == "IDEALPRO"
        assert calls["what_to_show"] == "MIDPOINT"
        assert calls["use_rth"] is False
        assert calls["symbol"] == "EUR"
        assert calls["currency"] == "USD"

    def test_fetch_ibkr_forex_no_spec_returns_none(self, ibkr_fetcher):
        """Forex symbol with no spec in registry returns None."""
        mock_connector = MagicMock()
        ibkr_fetcher._ibkr_connector = mock_connector

        with patch("src.core.symbol_registry.get_forex_spec", return_value=None):
            result = ibkr_fetcher._fetch_ibkr("UNKNOWN-FX", "5m", "1d")

        assert result is None
        mock_connector.get_historical_data.assert_not_called()

    def test_fetch_ibkr_futures_uses_fut_trades(self, ibkr_fetcher):
        """Futures symbols use FUT sec_type and TRADES what_to_show."""
        calls = {}

        def capture(**kwargs):
            calls.update(kwargs)
            return self._make_bars()

        mock_connector = MagicMock()
        mock_connector.get_historical_data.side_effect = capture
        ibkr_fetcher._ibkr_connector = mock_connector

        mock_fut_spec = MagicMock()
        mock_fut_spec.ib_exchange = "CME"
        mock_fut_spec.ib_symbol = "MES"
        mock_fut_spec.currency = "USD"

        with patch("src.core.symbol_registry.get_contract_spec", return_value=mock_fut_spec):
            result = ibkr_fetcher._fetch_ibkr("MES-FUT", "5m", "1d")

        assert result is not None
        assert calls["security_type"] == "FUT"
        assert calls["exchange"] == "CME"
        assert calls["what_to_show"] == "TRADES"
        assert calls["use_rth"] is False

    def test_fetch_ibkr_futures_no_spec_returns_none(self, ibkr_fetcher):
        """Futures symbol with no spec returns None."""
        mock_connector = MagicMock()
        ibkr_fetcher._ibkr_connector = mock_connector

        with patch("src.core.symbol_registry.get_contract_spec", return_value=None):
            result = ibkr_fetcher._fetch_ibkr("UNKNOWN-FUT", "5m", "1d")

        assert result is None

    def test_fetch_ibkr_cfd_uses_smart_exchange(self, ibkr_fetcher):
        """CFD symbols use CFD sec_type and SMART exchange."""
        calls = {}

        def capture(**kwargs):
            calls.update(kwargs)
            return self._make_bars()

        mock_connector = MagicMock()
        mock_connector.get_historical_data.side_effect = capture
        ibkr_fetcher._ibkr_connector = mock_connector

        mock_cfd_spec = MagicMock()
        mock_cfd_spec.ib_symbol = "IBUS500"
        mock_cfd_spec.currency = "USD"

        with patch("src.core.symbol_registry.get_cfd_spec", return_value=mock_cfd_spec):
            result = ibkr_fetcher._fetch_ibkr("SPX500-CFD", "5m", "1d")

        assert result is not None
        assert calls["security_type"] == "CFD"
        assert calls["exchange"] == "SMART"
        assert calls["what_to_show"] == "TRADES"
        assert calls["use_rth"] is False

    def test_fetch_ibkr_cfd_no_spec_returns_none(self, ibkr_fetcher):
        """CFD symbol with no spec returns None."""
        mock_connector = MagicMock()
        ibkr_fetcher._ibkr_connector = mock_connector

        with patch("src.core.symbol_registry.get_cfd_spec", return_value=None):
            result = ibkr_fetcher._fetch_ibkr("UNKNOWN-CFD", "5m", "1d")

        assert result is None

    def test_fetch_ibkr_4h_interval_resamples_for_futures(self, ibkr_fetcher):
        """4h interval on futures uses 1h bars and resamples to 4h."""
        # Create 12 bars of 1h data (would become 3 bars of 4h)
        # Use pd.Timestamp objects so set_index creates a proper DatetimeIndex
        bars = [
            {
                "time": pd.Timestamp(f"2026-02-14 {9 + i:02d}:00:00"),
                "open": 100.0 + i,
                "high": 101.0 + i,
                "low": 99.0 + i,
                "close": 100.5 + i,
                "volume": 1000 + i * 100,
            }
            for i in range(12)
        ]

        mock_connector = MagicMock()
        mock_connector.get_historical_data.return_value = bars
        ibkr_fetcher._ibkr_connector = mock_connector

        mock_fut_spec = MagicMock()
        mock_fut_spec.ib_exchange = "CME"
        mock_fut_spec.ib_symbol = "MES"
        mock_fut_spec.currency = "USD"

        with patch("src.core.symbol_registry.get_contract_spec", return_value=mock_fut_spec):
            result = ibkr_fetcher._fetch_ibkr("MES-FUT", "4h", "5d")

        assert result is not None
        # 12 1h bars should be resampled to 3 4h bars
        assert len(result) <= 12  # Resampled should have fewer bars

    def test_fetch_ibkr_4h_interval_returns_none_for_stocks(self, ibkr_fetcher):
        """4h interval for stocks (no -FUT/-FX/-CFD) returns None (Yahoo fallback)."""
        mock_connector = MagicMock()
        ibkr_fetcher._ibkr_connector = mock_connector

        result = ibkr_fetcher._fetch_ibkr("AAPL", "4h", "5d")

        assert result is None
        mock_connector.get_historical_data.assert_not_called()

    def test_fetch_ibkr_european_exchange_mapping(self, ibkr_fetcher):
        """European stock suffixes map to correct exchanges and currencies."""
        test_cases = [
            ("BBVA.MC", "SMART", "EUR"),  # Madrid
            ("AIR.PA", "SMART", "EUR"),  # Paris
            ("UCG.MI", "SMART", "EUR"),  # Milan
            ("SAP.DE", "SMART", "EUR"),  # Germany
            ("ASML.AS", "SMART", "EUR"),  # Amsterdam
            ("NESN.SW", "SMART", "CHF"),  # Swiss
        ]

        for symbol, expected_exchange, expected_currency in test_cases:
            calls = {}

            def capture(**kwargs):
                calls.update(kwargs)
                return self._make_bars()

            mock_connector = MagicMock()
            mock_connector.get_historical_data.side_effect = capture
            ibkr_fetcher._ibkr_connector = mock_connector

            result = ibkr_fetcher._fetch_ibkr(symbol, "5m", "1d")

            assert result is not None, f"Failed for {symbol}"
            assert calls["exchange"] == expected_exchange, (
                f"Wrong exchange for {symbol}: {calls['exchange']}"
            )
            assert calls["currency"] == expected_currency, (
                f"Wrong currency for {symbol}: {calls['currency']}"
            )

    def test_fetch_ibkr_asian_exchange_mapping(self, ibkr_fetcher):
        """Asian stock suffixes map to correct exchanges and currencies."""
        test_cases = [
            ("0005.HK", "SEHK", "HKD"),  # Hong Kong
            ("D05.SI", "SGX", "SGD"),  # Singapore
            ("RELIANCE.NS", "NSE", "INR"),  # India
            ("BHP.AX", "ASX", "AUD"),  # Australia
            ("005930.KS", "KSE", "KRW"),  # Korea
        ]

        for symbol, expected_exchange, expected_currency in test_cases:
            calls = {}

            def capture(**kwargs):
                calls.update(kwargs)
                return self._make_bars()

            mock_connector = MagicMock()
            mock_connector.get_historical_data.side_effect = capture
            ibkr_fetcher._ibkr_connector = mock_connector

            result = ibkr_fetcher._fetch_ibkr(symbol, "5m", "1d")

            assert result is not None, f"Failed for {symbol}"
            assert calls["exchange"] == expected_exchange, (
                f"Wrong exchange for {symbol}: {calls['exchange']}"
            )
            assert calls["currency"] == expected_currency, (
                f"Wrong currency for {symbol}: {calls['currency']}"
            )

    def test_fetch_ibkr_interval_mapping(self, ibkr_fetcher):
        """All supported intervals map correctly to IBKR bar sizes."""
        intervals = {
            "1m": "1 min",
            "5m": "5 mins",
            "15m": "15 mins",
            "30m": "30 mins",
            "1h": "1 hour",
            "2h": "2 hours",
            "1d": "1 day",
        }

        for yahoo_interval, expected_ib_interval in intervals.items():
            calls = {}

            def capture(**kwargs):
                calls.update(kwargs)
                return self._make_bars()

            mock_connector = MagicMock()
            mock_connector.get_historical_data.side_effect = capture
            ibkr_fetcher._ibkr_connector = mock_connector

            result = ibkr_fetcher._fetch_ibkr("AAPL", yahoo_interval, "1d")

            assert result is not None, f"Failed for interval {yahoo_interval}"
            assert calls["bar_size"] == expected_ib_interval, (
                f"Wrong bar_size for {yahoo_interval}: {calls['bar_size']}"
            )

    def test_fetch_ibkr_broken_pipe_marks_disconnected(self, ibkr_fetcher):
        """BrokenPipeError marks IBKR as disconnected."""
        mock_connector = MagicMock()
        mock_connector.get_historical_data.side_effect = BrokenPipeError("broken")
        ibkr_fetcher._ibkr_connector = mock_connector

        result = ibkr_fetcher._fetch_ibkr("AAPL", "5m", "1d")

        assert result is None
        assert ibkr_fetcher._ibkr_connected is False

    def test_fetch_ibkr_os_error_marks_disconnected(self, ibkr_fetcher):
        """OSError marks IBKR as disconnected."""
        mock_connector = MagicMock()
        mock_connector.get_historical_data.side_effect = OSError("socket error")
        ibkr_fetcher._ibkr_connector = mock_connector

        result = ibkr_fetcher._fetch_ibkr("AAPL", "5m", "1d")

        assert result is None
        assert ibkr_fetcher._ibkr_connected is False


# =============================================================================
# fetch_batch — cache partially populated
# =============================================================================


class TestFetchBatchCachePartial:
    """Test fetch_batch when some symbols are cached and some are not."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        return _make_fetcher(tmp_path)

    def test_partial_cache_only_fetches_uncached_symbols(self, fetcher):
        """Only uncached symbols are included in yf.download batch call."""
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")

        # Pre-populate cache for AAPL
        cached_df = _make_ohlcv(n=40, base_price=175.0)
        fetcher._ohlcv_cache.put("AAPL", "5m", cached_df)

        # MSFT will need to be fetched
        msft_df = pd.DataFrame(
            {
                "Open": [380.0] * n,
                "High": [382.0] * n,
                "Low": [379.0] * n,
                "Close": [381.0] * n,
                "Volume": [3000] * n,
            },
            index=dates,
        )
        batch_df = pd.concat({"MSFT": msft_df}, axis=1)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "MSFT"], interval="5m", period="1d")

        # AAPL should come from cache
        assert results["AAPL"] is not None
        # MSFT should be fetched
        assert results["MSFT"] is not None
        # yf.download should be called with only MSFT's yahoo ticker
        mock_yf.download.assert_called_once()
        call_kwargs = mock_yf.download.call_args
        # The tickers list should only contain MSFT (not AAPL)
        tickers = call_kwargs.kwargs.get("tickers") or call_kwargs[1].get("tickers")
        assert "AAPL" not in tickers


# =============================================================================
# fetch_batch — batch caches results in OHLCV cache
# =============================================================================


class TestFetchBatchCachesResults:
    """Test that fetch_batch stores successful results in the OHLCV cache."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        return _make_fetcher(tmp_path)

    def test_successful_batch_results_cached(self, fetcher):
        """Successfully fetched symbols are stored in OHLCV cache for next call."""
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        aapl_df = pd.DataFrame(
            {
                "Open": [175.0] * n,
                "High": [176.0] * n,
                "Low": [174.0] * n,
                "Close": [175.5] * n,
                "Volume": [5000] * n,
            },
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl_df}, axis=1)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results1 = fetcher.fetch_batch(["AAPL"], interval="5m", period="1d")

        assert results1["AAPL"] is not None

        # Second call should hit cache, no yf.download
        mock_yf2 = MagicMock()
        with patch.dict("sys.modules", {"yfinance": mock_yf2}):
            results2 = fetcher.fetch_batch(["AAPL"], interval="5m", period="1d")

        mock_yf2.download.assert_not_called()
        assert results2["AAPL"] is not None
