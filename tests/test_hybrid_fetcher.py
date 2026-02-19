"""
Tests for src.market_data.hybrid_fetcher — HybridFetcher core logic.

Tests pure/mockable functions:
    - RateLimiter (wait_if_needed, backoff_wait, reset_errors)
    - _period_to_days() — period string → days conversion
    - _clean_bad_ticks() — outlier and zero-volume removal
    - DataSourceInfo — source info enumeration
    - fetch() routing logic (Yahoo vs IBKR with fallback)
"""

from unittest.mock import patch

import pandas as pd
import pytest

from src.market_data.hybrid_fetcher import (
    DataSource,
    DataSourceInfo,
    RateLimiter,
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

        mock_ticker = type(
            "MockTicker", (), {"history": lambda self, **kw: sample_df}
        )()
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
                {
                    "result": lambda self, timeout=None: (_ for _ in ()).throw(
                        FTE("timeout")
                    )
                },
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
        mock_connector = type(
            "Conn", (), {"get_historical_data": lambda self, **kw: bars}
        )()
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
# Cache tests
# =============================================================================


class TestCacheBehavior:
    """Test cache hit and expiry logic via fetch() method."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        """HybridFetcher with mock cache_store attached."""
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
            f.cache_enabled = True
            f._ohlcv_cache = OHLCVCache(cache_dir=tmp_path)
            f._ibkr_connector = None
            f._ibkr_connected = False
            f._ibkr_last_check = 0.0
            f._ibkr_check_interval = 60
        return f

    def test_cache_hit(self, fetcher):
        """Second fetch for same symbol returns cached data, no Yahoo call."""
        from unittest.mock import MagicMock

        cached_df = _make_ohlcv(n=30, base_price=175.0)
        mock_store = MagicMock()
        mock_store.is_data_fresh.return_value = True
        mock_store.get_ohlcv.return_value = cached_df
        fetcher.cache_store = mock_store

        with patch.object(fetcher, "_fetch_yahoo") as yahoo_mock:
            result = fetcher.fetch("AAPL", interval="5m", period="1d")

        # Yahoo should never be called -- cache served the data
        yahoo_mock.assert_not_called()
        assert result is not None
        assert len(result) == 30
        mock_store.is_data_fresh.assert_called_once_with("AAPL", "5m")

    def test_cache_expiry(self, fetcher):
        """After TTL expires (stale cache), data is refetched from Yahoo."""
        from unittest.mock import MagicMock

        fresh_df = _make_ohlcv(n=40, base_price=180.0)
        mock_store = MagicMock()
        # Cache is stale
        mock_store.is_data_fresh.return_value = False
        fetcher.cache_store = mock_store

        with patch.object(fetcher, "_fetch_yahoo", return_value=fresh_df) as yahoo_mock:
            result = fetcher.fetch("AAPL", interval="5m", period="1d")

        # Yahoo SHOULD be called because cache is stale
        yahoo_mock.assert_called_once_with("AAPL", "5m", "1d")
        assert result is not None
        assert len(result) == 40
        # New data should be stored back to cache
        mock_store.store_ohlcv.assert_called_once_with("AAPL", "5m", fresh_df)
