"""
Tests for src.market_data.hybrid_fetcher — HybridFetcher core logic.

Tests pure/mockable functions:
    - RateLimiter (wait_if_needed, backoff_wait, reset_errors)
    - _period_to_days() — period string → days conversion
    - _clean_bad_ticks() — outlier and zero-volume removal
    - DataSourceInfo — source info enumeration
    - fetch() routing logic (Yahoo vs IBKR with fallback)
"""

import time
from unittest.mock import patch

import pandas as pd
import pytest

from src.market_data.hybrid_fetcher import (
    DataSource,
    DataSourceInfo,
    RateLimiter,
)

# =============================================================================
# RateLimiter
# =============================================================================


class TestRateLimiter:
    def test_first_call_no_wait(self):
        """First call should not wait (last_call is 0)."""
        limiter = RateLimiter(max_per_minute=60, backoff_base=1.0)
        start = time.time()
        limiter.wait_if_needed()
        elapsed = time.time() - start
        assert elapsed < 0.5  # Should be nearly instant

    def test_consecutive_calls_respect_interval(self):
        """Two rapid calls should enforce min_interval."""
        limiter = RateLimiter(max_per_minute=60, backoff_base=1.0)
        limiter.wait_if_needed()  # First call
        start = time.time()
        limiter.wait_if_needed()  # Should wait ~1 second
        elapsed = time.time() - start
        assert elapsed >= 0.9  # At least min_interval (1s for 60/min)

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

    def test_backoff_capped_at_32x(self):
        """Backoff caps at 2^5 = 32x base."""
        limiter = RateLimiter(max_per_minute=60, backoff_base=0.01)
        limiter.consecutive_errors = 10  # Well past cap
        start = time.time()
        limiter.backoff_wait()
        elapsed = time.time() - start
        # 0.01 * 2^5 = 0.32s (capped at min(errors, 5))
        assert elapsed < 0.5  # Should be ~0.32s, not exponentially large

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
            f.yahoo_limiter = RateLimiter(max_per_minute=60)
            f.cache_enabled = False
            f.cache_store = None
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
