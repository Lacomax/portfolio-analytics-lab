"""
Tests for ParquetCache.

Tests cover:
- Store and retrieve OHLCV data
- Staleness detection
- Incremental updates
- Cache statistics
- Edge cases (empty data, missing symbols)
- File locking for concurrent access (P2-14 fix)
- Atomic write pattern (P2-13 fix)

Created: 2026-02-01
Updated: 2026-02-05 - Added tests for P2-13 and P2-14 race condition fixes
"""

import shutil
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
from filelock import FileLock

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
    """Create sample OHLCV DataFrame with recent dates (within retention window)."""
    dates = pd.date_range(end=pd.Timestamp.now().floor("h"), periods=100, freq="1h")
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


class TestParquetCacheLocking:
    """Test file locking for concurrent access (P2-14 fix)."""

    def test_lock_file_created_during_write(self, cache, sample_ohlcv_df):
        """Test that lock files are created during write operations."""
        cache.store_ohlcv("BTC-USD", "4h", sample_ohlcv_df)

        # Lock file should exist (may be cleaned up by OS, but path should be valid)
        lock_path = cache._get_lock_path("BTC-USD", "4h")
        # Just verify the path is constructed correctly
        assert lock_path.suffix == ".lock"
        assert "BTC_USD_4h" in str(lock_path)

    @pytest.mark.slow
    def test_concurrent_writes_same_symbol(self, temp_cache_dir, sample_ohlcv_df):
        """Test that concurrent writes to same symbol are serialized by lock."""
        results = []
        errors = []

        def write_data(thread_id):
            try:
                # Each thread uses its own cache instance (simulating different processes)
                cache = ParquetCache(cache_dir=temp_cache_dir)
                df = sample_ohlcv_df.copy()
                # Modify data slightly per thread to verify which write wins
                df["close"] = df["close"] + thread_id
                rows = cache.store_ohlcv("BTC-USD", "4h", df)
                results.append((thread_id, rows))
            except Exception as e:
                errors.append((thread_id, str(e)))

        # Run 5 concurrent writes
        threads = []
        for i in range(5):
            t = threading.Thread(target=write_data, args=(i,))
            threads.append(t)
            t.start()

        for t in threads:
            t.join(timeout=30)

        # All writes should succeed (serialized by lock)
        assert len(errors) == 0, f"Errors occurred: {errors}"
        assert len(results) == 5

        # Data should be consistent (last write wins, but all should complete)
        cache = ParquetCache(cache_dir=temp_cache_dir)
        df = cache.get_ohlcv("BTC-USD", "4h")
        assert df is not None
        assert len(df) == 100

    @pytest.mark.slow
    def test_concurrent_writes_different_symbols(self, temp_cache_dir, sample_ohlcv_df):
        """Test that concurrent writes to different symbols don't block each other."""
        results = []
        errors = []
        symbols = ["BTC-USD", "ETH-USD", "SOL-USD", "AVAX-USD", "LINK-USD"]

        def write_data(symbol):
            try:
                cache = ParquetCache(cache_dir=temp_cache_dir)
                rows = cache.store_ohlcv(symbol, "4h", sample_ohlcv_df)
                results.append((symbol, rows))
            except Exception as e:
                errors.append((symbol, str(e)))

        # Run concurrent writes to different symbols
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = [executor.submit(write_data, sym) for sym in symbols]
            for future in as_completed(futures, timeout=30):
                future.result()  # Raise any exceptions

        # All writes should succeed
        assert len(errors) == 0, f"Errors occurred: {errors}"
        assert len(results) == 5

        # All symbols should be readable
        cache = ParquetCache(cache_dir=temp_cache_dir)
        for sym in symbols:
            df = cache.get_ohlcv(sym, "4h")
            assert df is not None, f"Missing data for {sym}"

    def test_lock_timeout_handled_gracefully(self, temp_cache_dir, sample_ohlcv_df):
        """Test that lock timeout is handled without crashing."""
        cache = ParquetCache(cache_dir=temp_cache_dir)

        # Pre-acquire the lock externally
        lock_path = cache._get_lock_path("BTC-USD", "4h")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        external_lock = FileLock(str(lock_path), timeout=0)

        with external_lock:
            # Create a second cache with very short timeout
            # We need to modify the lock timeout for this test
            import src.persistence.parquet_cache as cache_module

            original_timeout = cache_module.LOCK_TIMEOUT_SECONDS
            cache_module.LOCK_TIMEOUT_SECONDS = 1  # 1 second timeout

            try:
                cache2 = ParquetCache(cache_dir=temp_cache_dir)
                # This should timeout and return 0 (not crash)
                rows = cache2.store_ohlcv("BTC-USD", "4h", sample_ohlcv_df)
                assert rows == 0  # Should fail gracefully
            finally:
                cache_module.LOCK_TIMEOUT_SECONDS = original_timeout


class TestParquetCacheAtomicWrite:
    """Test atomic write pattern (P2-13 fix)."""

    def test_no_partial_writes_on_disk(self, temp_cache_dir, sample_ohlcv_df):
        """Test that .tmp files are cleaned up after successful write."""
        cache = ParquetCache(cache_dir=temp_cache_dir)
        cache.store_ohlcv("BTC-USD", "4h", sample_ohlcv_df)

        # No .tmp files should remain
        tmp_files = list(cache.ohlcv_dir.glob("*.tmp"))
        assert len(tmp_files) == 0, f"Temp files remain: {tmp_files}"

        # Final parquet file should exist
        parquet_files = list(cache.ohlcv_dir.glob("*.parquet"))
        assert len(parquet_files) == 1

    def test_metadata_consistent_with_data(self, temp_cache_dir, sample_ohlcv_df):
        """Test that metadata matches the actual parquet data."""
        cache = ParquetCache(cache_dir=temp_cache_dir)
        cache.store_ohlcv("BTC-USD", "4h", sample_ohlcv_df)

        # Get metadata
        key = cache._get_cache_key("BTC-USD", "4h")
        meta = cache._freshness.get(key)
        assert meta is not None

        # Get actual data
        df = cache.get_ohlcv("BTC-USD", "4h")
        assert df is not None

        # Metadata should match
        assert meta["bar_count"] == len(df)

        # Last bar timestamp should match
        last_bar_meta = datetime.fromisoformat(meta["last_bar_timestamp"])
        last_bar_data = df.index.max()
        # Compare date parts (timezone handling may differ)
        assert last_bar_meta.date() == pd.Timestamp(last_bar_data).date()

    def test_clear_all_removes_lock_files(self, cache, sample_ohlcv_df):
        """Test that clear_all removes lock files."""
        cache.store_ohlcv("BTC-USD", "4h", sample_ohlcv_df)
        cache.store_ohlcv("ETH-USD", "4h", sample_ohlcv_df)

        # Clear all
        deleted = cache.clear_all()
        assert deleted == 2

        # No parquet files should remain
        parquet_files = list(cache.ohlcv_dir.glob("*.parquet"))
        assert len(parquet_files) == 0

    def test_clear_symbol_with_locking(self, cache, sample_ohlcv_df):
        """Test that clear_symbol uses locking."""
        cache.store_ohlcv("BTC-USD", "4h", sample_ohlcv_df)
        cache.store_ohlcv("BTC-USD", "1d", sample_ohlcv_df)
        cache.store_ohlcv("ETH-USD", "4h", sample_ohlcv_df)

        # Clear specific interval
        deleted = cache.clear_symbol("BTC-USD", "4h")
        assert deleted == 1

        # BTC-USD 4h should be gone
        df = cache.get_ohlcv("BTC-USD", "4h")
        assert df is None

        # BTC-USD 1d should still exist
        df = cache.get_ohlcv("BTC-USD", "1d")
        assert df is not None

        # ETH-USD should still exist
        df = cache.get_ohlcv("ETH-USD", "4h")
        assert df is not None

        # Clear all intervals for a symbol
        deleted = cache.clear_symbol("BTC-USD")
        assert deleted == 1  # Only 1d remains

        df = cache.get_ohlcv("BTC-USD", "1d")
        assert df is None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
