"""Tests for src.market_data.ohlcv_cache — OHLCVCache parquet disk cache."""

import os

import pandas as pd
import pytest

from src.market_data.ohlcv_cache import OHLCVCache


@pytest.fixture
def cache(tmp_path):
    """Create an OHLCVCache backed by a temporary directory."""
    return OHLCVCache(cache_dir=tmp_path)


@pytest.fixture
def sample_df():
    """Sample OHLCV DataFrame with 2 bars."""
    return pd.DataFrame(
        {
            "Open": [100.0, 101.0],
            "High": [102.0, 103.0],
            "Low": [99.0, 100.0],
            "Close": [101.0, 102.0],
            "Volume": [1000, 1100],
        },
        index=pd.to_datetime(["2026-02-17 09:30", "2026-02-17 09:35"]),
    )


def test_put_and_get(cache, sample_df):
    """put() stores data, get() retrieves it."""
    cache.put("AAPL", "5m", sample_df)
    result = cache.get("AAPL", "5m")
    assert result is not None
    assert len(result) == 2


def test_get_missing_returns_none(cache):
    """get() returns None when no cached file exists."""
    assert cache.get("AAPL", "5m") is None


def test_get_stale_returns_none(cache, sample_df):
    """get() returns None when cached file exceeds TTL."""
    cache.put("AAPL", "5m", sample_df)
    path = cache._cache_path("AAPL", "5m")
    # Set mtime to epoch 0 (very stale)
    os.utime(path, (0, 0))
    assert cache.get("AAPL", "5m") is None


def test_invalidate_symbol(cache, sample_df):
    """invalidate(symbol) removes only that symbol's files."""
    cache.put("AAPL", "5m", sample_df)
    cache.put("MSFT", "5m", sample_df)
    cache.invalidate("AAPL")
    assert cache.get("AAPL", "5m") is None
    assert cache.get("MSFT", "5m") is not None


def test_invalidate_all(cache, sample_df):
    """invalidate() with no args removes all cached files."""
    cache.put("AAPL", "5m", sample_df)
    cache.put("MSFT", "5m", sample_df)
    cache.invalidate()
    assert cache.get("AAPL", "5m") is None
    assert cache.get("MSFT", "5m") is None


def test_get_or_fetch_cached(cache, sample_df):
    """get_or_fetch() returns cached data without calling fetcher."""
    cache.put("AAPL", "5m", sample_df)
    called = []

    def fetcher():
        called.append(1)
        return sample_df

    result = cache.get_or_fetch("AAPL", "5m", fetcher)
    assert result is not None
    assert len(called) == 0  # fetcher not called


def test_get_or_fetch_miss(cache, sample_df):
    """get_or_fetch() calls fetcher on cache miss and caches result."""
    called = []

    def fetcher():
        called.append(1)
        return sample_df

    result = cache.get_or_fetch("AAPL", "5m", fetcher)
    assert result is not None
    assert len(called) == 1


def test_put_empty_df_ignored(cache):
    """put() with empty DataFrame does not create a file."""
    cache.put("AAPL", "5m", pd.DataFrame())
    assert cache.get("AAPL", "5m") is None


def test_put_none_ignored(cache):
    """put() with None does not create a file."""
    cache.put("AAPL", "5m", None)
    assert cache.get("AAPL", "5m") is None


def test_cleanup_lru(cache, sample_df):
    """cleanup_lru() runs without error and preserves data under limit."""
    cache.put("AAPL", "5m", sample_df)
    cache.cleanup_lru()
    assert cache.get("AAPL", "5m") is not None


def test_special_chars_in_symbol(cache, sample_df):
    """Symbols with / and = are sanitized in file paths."""
    cache.put("BTC/USD", "4h", sample_df)
    result = cache.get("BTC/USD", "4h")
    assert result is not None
