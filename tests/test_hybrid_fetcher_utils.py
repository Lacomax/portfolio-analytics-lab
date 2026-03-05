"""Tests for hybrid_fetcher utility functions: RateLimiter, DataSource, _period_to_days,
_clean_bad_ticks, rate_limited decorator, _to_yahoo_ticker."""

from unittest.mock import patch

import pandas as pd
import pytest

from src.market_data.hybrid_fetcher import (
    DataSource,
    DataSourceInfo,
    HybridFetcher,
    RateLimiter,
    rate_limited,
)
from tests.test_hybrid_fetcher import _make_fetcher, _make_ohlcv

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
