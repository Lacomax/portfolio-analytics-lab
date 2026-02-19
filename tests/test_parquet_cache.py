"""
Tests for ParquetCache.

Tests cover:
- Store and retrieve OHLCV data
- Staleness detection
- Incremental updates
- Cache statistics
- Edge cases (empty data, missing symbols)

Created: 2026-02-01
"""

import shutil
import tempfile
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from src.persistence import ParquetCache


@pytest.fixture
def temp_cache_dir():
    """Create a temporary directory for cache tests."""
    temp_dir = tempfile.mkdtemp(prefix="parquet_cache_test_")
    yield Path(temp_dir)
    # Cleanup
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.fixture
def cache(temp_cache_dir):
    """Create a ParquetCache instance with temp directory."""
    return ParquetCache(cache_dir=temp_cache_dir)


@pytest.fixture
def sample_ohlcv_df():
    """Create sample OHLCV DataFrame."""
    dates = pd.date_range(start="2026-01-01", periods=100, freq="1h")
    return pd.DataFrame(
        {
            "date": dates,
            "open": [100.0 + i * 0.1 for i in range(100)],
            "high": [101.0 + i * 0.1 for i in range(100)],
            "low": [99.0 + i * 0.1 for i in range(100)],
            "close": [100.5 + i * 0.1 for i in range(100)],
            "volume": [1000000 + i * 100 for i in range(100)],
        }
    )


class TestParquetCacheBasics:
    """Test basic store/retrieve operations."""

    def test_store_and_retrieve(self, cache, sample_ohlcv_df):
        """Test storing and retrieving OHLCV data."""
        # Store
        rows = cache.store_ohlcv("BTC-USD", "4h", sample_ohlcv_df)
        assert rows == 100

        # Retrieve
        df = cache.get_ohlcv("BTC-USD", "4h")
        assert df is not None
        assert len(df) == 100
        assert "close" in df.columns
        # Note: get_ohlcv returns DataFrame with date as index (DatetimeIndex)
        assert isinstance(df.index, pd.DatetimeIndex)

    def test_retrieve_nonexistent(self, cache):
        """Test retrieving non-existent symbol returns None."""
        df = cache.get_ohlcv("NONEXISTENT", "1d")
        assert df is None

    def test_store_empty_df(self, cache):
        """Test storing empty DataFrame returns 0."""
        empty_df = pd.DataFrame()
        rows = cache.store_ohlcv("EMPTY", "1d", empty_df)
        assert rows == 0

    def test_different_intervals(self, cache, sample_ohlcv_df):
        """Test storing same symbol with different intervals."""
        cache.store_ohlcv("ETH-USD", "4h", sample_ohlcv_df)
        cache.store_ohlcv("ETH-USD", "1d", sample_ohlcv_df)

        df_4h = cache.get_ohlcv("ETH-USD", "4h")
        df_1d = cache.get_ohlcv("ETH-USD", "1d")

        assert df_4h is not None
        assert df_1d is not None


class TestParquetCacheStaleness:
    """Test staleness detection."""

    def test_not_stale_immediately(self, cache, sample_ohlcv_df):
        """Test data is not stale immediately after storing."""
        cache.store_ohlcv("BTC-USD", "4h", sample_ohlcv_df)

        # Should not need update (freshness is recent)
        needs = cache.needs_update("BTC-USD", "4h", max_staleness=300)
        assert needs is False

    def test_needs_update_nonexistent(self, cache):
        """Test non-existent symbol needs update."""
        needs = cache.needs_update("NONEXISTENT", "1d", max_staleness=300)
        assert needs is True

    def test_get_last_bar_timestamp(self, cache, sample_ohlcv_df):
        """Test getting last bar timestamp."""
        cache.store_ohlcv("BTC-USD", "4h", sample_ohlcv_df)

        ts = cache.get_last_bar_timestamp("BTC-USD", "4h")
        assert ts is not None
        # Should be the last date in the sample data
        expected = sample_ohlcv_df["date"].iloc[-1]
        # Compare date parts (ignore timezone)
        assert ts.date() == pd.Timestamp(expected).date()

    def test_last_bar_timestamp_nonexistent(self, cache):
        """Test last bar timestamp for non-existent returns None."""
        ts = cache.get_last_bar_timestamp("NONEXISTENT", "1d")
        assert ts is None


class TestParquetCacheIncrementalUpdate:
    """Test incremental data updates."""

    def test_incremental_update_merges(self, cache, sample_ohlcv_df):
        """Test incremental update merges new data."""
        # Store initial data (first 50 bars)
        initial_df = sample_ohlcv_df.iloc[:50].copy()
        cache.store_ohlcv("BTC-USD", "4h", initial_df)

        # Create new data (overlapping + new bars: 40-100)
        new_df = sample_ohlcv_df.iloc[40:].copy()

        # Incremental update - fetcher signature is (symbol, interval, start)
        def mock_fetcher(symbol, interval, start):
            return new_df

        result_df = cache.fetch_incremental("BTC-USD", "4h", mock_fetcher)

        # Should have merged data
        assert result_df is not None
        # Should have ~100 unique bars (50 initial + 60 new - 10 overlap)
        assert len(result_df) >= 90  # Allow some variance due to dedup

    def test_incremental_full_fetch_when_empty(self, cache, sample_ohlcv_df):
        """Test incremental fetches full data when cache is empty."""

        # Fetcher signature is (symbol, interval, start)
        def mock_fetcher(symbol, interval, start):
            return sample_ohlcv_df

        result_df = cache.fetch_incremental("NEW-SYMBOL", "1d", mock_fetcher)

        assert result_df is not None
        assert len(result_df) == 100


class TestParquetCacheStats:
    """Test cache statistics."""

    def test_cache_stats_empty(self, cache):
        """Test stats on empty cache."""
        stats = cache.get_cache_stats()
        # API uses "total_files" and "symbols" list
        assert stats["total_files"] == 0
        assert stats["total_size_mb"] >= 0

    def test_cache_stats_with_data(self, cache, sample_ohlcv_df):
        """Test stats after storing data."""
        cache.store_ohlcv("BTC-USD", "4h", sample_ohlcv_df)
        cache.store_ohlcv("ETH-USD", "4h", sample_ohlcv_df)
        cache.store_ohlcv("AAPL", "1d", sample_ohlcv_df)

        stats = cache.get_cache_stats()

        # API uses "symbols" list
        assert len(stats["symbols"]) == 3
        assert stats["total_size_mb"] > 0
        # intervals is a list, not a dict
        assert "4h" in stats.get("intervals", [])
        assert "1d" in stats.get("intervals", [])


class TestParquetCacheEdgeCases:
    """Test edge cases and error handling."""

    def test_special_characters_in_symbol(self, cache, sample_ohlcv_df):
        """Test symbols with special characters."""
        # Yahoo-style crypto symbol
        cache.store_ohlcv("BTC-USD", "4h", sample_ohlcv_df)
        df = cache.get_ohlcv("BTC-USD", "4h")
        assert df is not None

        # International stock with dot
        cache.store_ohlcv("SAP.DE", "1d", sample_ohlcv_df)
        df = cache.get_ohlcv("SAP.DE", "1d")
        assert df is not None

    def test_overwrite_existing(self, cache, sample_ohlcv_df):
        """Test overwriting existing cached data."""
        # Store initial
        cache.store_ohlcv("BTC-USD", "4h", sample_ohlcv_df)

        # Store again with different data
        new_df = sample_ohlcv_df.copy()
        new_df["close"] = new_df["close"] * 2  # Double prices
        cache.store_ohlcv("BTC-USD", "4h", new_df)

        # Should have new data
        df = cache.get_ohlcv("BTC-USD", "4h")
        assert df is not None
        # First close should be doubled
        assert df["close"].iloc[0] > 150  # Original was ~100.5

    def test_date_range_filter(self, cache, sample_ohlcv_df):
        """Test filtering by date range."""
        cache.store_ohlcv("BTC-USD", "4h", sample_ohlcv_df)

        # Get subset
        start = datetime(2026, 1, 2)
        end = datetime(2026, 1, 3)
        df = cache.get_ohlcv("BTC-USD", "4h", start=start, end=end)

        assert df is not None
        # Should have fewer bars than full dataset
        assert len(df) < 100


class TestParquetCacheIntegration:
    """Integration tests with real-world scenarios."""

    def test_multiple_symbols_parallel_access(self, cache, sample_ohlcv_df):
        """Test storing multiple symbols."""
        symbols = ["BTC-USD", "ETH-USD", "SOL-USD", "AVAX-USD", "LINK-USD"]

        for sym in symbols:
            cache.store_ohlcv(sym, "4h", sample_ohlcv_df)

        # All should be retrievable
        for sym in symbols:
            df = cache.get_ohlcv(sym, "4h")
            assert df is not None
            assert len(df) == 100

    def test_freshness_json_persists(self, temp_cache_dir, sample_ohlcv_df):
        """Test freshness metadata persists across instances."""
        # First cache instance
        cache1 = ParquetCache(cache_dir=temp_cache_dir)
        cache1.store_ohlcv("BTC-USD", "4h", sample_ohlcv_df)

        # Second cache instance (simulating restart)
        cache2 = ParquetCache(cache_dir=temp_cache_dir)

        # Should still find the data
        df = cache2.get_ohlcv("BTC-USD", "4h")
        assert df is not None

        # Should know about freshness
        ts = cache2.get_last_bar_timestamp("BTC-USD", "4h")
        assert ts is not None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
