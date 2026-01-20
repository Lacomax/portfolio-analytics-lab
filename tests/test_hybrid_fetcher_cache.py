"""
Test HybridFetcher cache integration
=====================================
Verifies that MarketDataStore is properly integrated with HybridFetcher.
"""

import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from src.market_data.hybrid_fetcher import HybridFetcher


@pytest.fixture
def temp_cache_db():
    """Create temporary cache database."""
    with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
        db_path = f.name

    yield db_path

    # Cleanup
    for suffix in ['', '-wal', '-shm', '-journal']:
        try:
            Path(f"{db_path}{suffix}").unlink()
        except:
            pass


@pytest.fixture
def mock_config(temp_cache_db):
    """Mock configuration with cache enabled."""
    config = {
        'market_data_cache': {
            'enabled': True,
            'db_path': temp_cache_db,
            'ttl_seconds': {
                'ohlcv_intraday': 300,
                'ohlcv_daily': 3600,
            },
            'retention_days': {
                'intraday': 7,
                'daily': 365,
            }
        }
    }
    return config


def test_cache_disabled_by_default():
    """Test that cache is disabled by default (backward compatible)."""
    fetcher = HybridFetcher(use_config=False)
    assert fetcher.cache_enabled is False
    assert fetcher.cache_store is None


def test_cache_enabled_with_config(mock_config, temp_cache_db):
    """Test that cache is enabled when configured."""
    with patch('src.config.get_config') as mock_get_config:
        # Create mock config object
        mock_cfg = MagicMock()
        mock_cfg._raw = mock_config
        mock_cfg.data_source.primary = 'yahoo'
        mock_cfg.data_source.ibkr.host = '127.0.0.1'
        mock_cfg.data_source.ibkr.port = 4002
        mock_cfg.data_source.ibkr.client_id = 1
        mock_cfg.data_source.ibkr.timeout = 30
        mock_cfg.data_source.ibkr.auto_reconnect = True
        mock_cfg.data_source.ibkr.max_reconnect_attempts = 5
        mock_cfg.data_source.ibkr.readonly = False
        mock_cfg.data_source.alpaca.enabled = False
        mock_cfg.data_source.alpaca.paper = True
        mock_cfg.data_source.alpaca.timeout = 30
        mock_cfg.data_source.alpaca.max_retries = 3
        mock_cfg.data_source.alpaca.data_feed = 'iex'
        mock_cfg.data_source.fallback_enabled = True
        mock_cfg.data_source.fallback_log = True
        mock_cfg.data_source.rate_limit.yahoo_max_per_minute = 30
        mock_cfg.data_source.rate_limit.backoff_base_seconds = 1.0

        mock_get_config.return_value = mock_cfg

        fetcher = HybridFetcher(use_config=True)

        assert fetcher.cache_enabled is True
        assert fetcher.cache_store is not None
        assert fetcher.cache_store.db_path == Path(temp_cache_db)


def test_cache_stores_fetched_data(mock_config, temp_cache_db):
    """Test that fetched data is stored in cache."""
    with patch('src.config.get_config') as mock_get_config:
        # Setup mock config
        mock_cfg = MagicMock()
        mock_cfg._raw = mock_config
        mock_cfg.data_source.primary = 'yahoo'
        mock_cfg.data_source.ibkr.host = '127.0.0.1'
        mock_cfg.data_source.ibkr.port = 4002
        mock_cfg.data_source.ibkr.client_id = 1
        mock_cfg.data_source.ibkr.timeout = 30
        mock_cfg.data_source.ibkr.auto_reconnect = True
        mock_cfg.data_source.ibkr.max_reconnect_attempts = 5
        mock_cfg.data_source.ibkr.readonly = False
        mock_cfg.data_source.alpaca.enabled = False
        mock_cfg.data_source.alpaca.paper = True
        mock_cfg.data_source.alpaca.timeout = 30
        mock_cfg.data_source.alpaca.max_retries = 3
        mock_cfg.data_source.alpaca.data_feed = 'iex'
        mock_cfg.data_source.fallback_enabled = True
        mock_cfg.data_source.fallback_log = True
        mock_cfg.data_source.rate_limit.yahoo_max_per_minute = 30
        mock_cfg.data_source.rate_limit.backoff_base_seconds = 1.0

        mock_get_config.return_value = mock_cfg

        fetcher = HybridFetcher(use_config=True)

        # Create sample data (lowercase column names for cache)
        dates = pd.date_range(start='2026-01-20', periods=10, freq='5min')
        sample_df = pd.DataFrame({
            'open': 100.0,
            'high': 101.0,
            'low': 99.0,
            'close': 100.5,
            'volume': 1000000
        }, index=dates)
        sample_df.index.name = 'timestamp'

        # Mock _fetch_yahoo to return our sample data
        with patch.object(fetcher, '_fetch_yahoo', return_value=sample_df):
            # First fetch - should store in cache
            df1 = fetcher.fetch('AAPL', '5m', '1d')
            assert df1 is not None
            assert len(df1) == 10

            # Verify data was stored in cache
            cached = fetcher.cache_store.get_ohlcv('AAPL', '5m')
            assert cached is not None
            assert len(cached) == 10


def test_cache_returns_fresh_data(mock_config, temp_cache_db):
    """Test that fresh cached data is returned without API call."""
    with patch('src.config.get_config') as mock_get_config:
        # Setup mock config
        mock_cfg = MagicMock()
        mock_cfg._raw = mock_config
        mock_cfg.data_source.primary = 'yahoo'
        mock_cfg.data_source.ibkr.host = '127.0.0.1'
        mock_cfg.data_source.ibkr.port = 4002
        mock_cfg.data_source.ibkr.client_id = 1
        mock_cfg.data_source.ibkr.timeout = 30
        mock_cfg.data_source.ibkr.auto_reconnect = True
        mock_cfg.data_source.ibkr.max_reconnect_attempts = 5
        mock_cfg.data_source.ibkr.readonly = False
        mock_cfg.data_source.alpaca.enabled = False
        mock_cfg.data_source.alpaca.paper = True
        mock_cfg.data_source.alpaca.timeout = 30
        mock_cfg.data_source.alpaca.max_retries = 3
        mock_cfg.data_source.alpaca.data_feed = 'iex'
        mock_cfg.data_source.fallback_enabled = True
        mock_cfg.data_source.fallback_log = True
        mock_cfg.data_source.rate_limit.yahoo_max_per_minute = 30
        mock_cfg.data_source.rate_limit.backoff_base_seconds = 1.0

        mock_get_config.return_value = mock_cfg

        fetcher = HybridFetcher(use_config=True)

        # Create sample data (lowercase column names for cache)
        dates = pd.date_range(start='2026-01-20', periods=10, freq='5min')
        sample_df = pd.DataFrame({
            'open': 100.0,
            'high': 101.0,
            'low': 99.0,
            'close': 100.5,
            'volume': 1000000
        }, index=dates)
        sample_df.index.name = 'timestamp'

        # Mock _fetch_yahoo
        mock_fetch = MagicMock(return_value=sample_df)

        with patch.object(fetcher, '_fetch_yahoo', mock_fetch):
            # First fetch - calls API
            df1 = fetcher.fetch('AAPL', '5m', '1d')
            assert df1 is not None
            assert mock_fetch.call_count == 1

            # Second fetch - should use cache, not call API
            df2 = fetcher.fetch('AAPL', '5m', '1d')
            assert df2 is not None
            assert len(df2) == 10
            # Verify API was NOT called again (still 1 call)
            assert mock_fetch.call_count == 1


def test_cache_can_be_disabled_per_call():
    """Test that cache can be disabled for a specific call."""
    fetcher = HybridFetcher(use_config=False)

    # Create sample data (lowercase column names)
    dates = pd.date_range(start='2026-01-20', periods=10, freq='5min')
    sample_df = pd.DataFrame({
        'open': 100.0,
        'high': 101.0,
        'low': 99.0,
        'close': 100.5,
        'volume': 1000000
    }, index=dates)
    sample_df.index.name = 'timestamp'

    with patch.object(fetcher, '_fetch_yahoo', return_value=sample_df):
        # Fetch with cache explicitly disabled
        df = fetcher.fetch('AAPL', '5m', '1d', use_cache=False)
        assert df is not None
        assert len(df) == 10


def test_period_to_days_conversion():
    """Test period string to days conversion."""
    fetcher = HybridFetcher(use_config=False)

    assert fetcher._period_to_days('1d') == 1
    assert fetcher._period_to_days('5d') == 5
    assert fetcher._period_to_days('1w') == 7
    assert fetcher._period_to_days('2wk') == 14
    assert fetcher._period_to_days('1mo') == 30
    assert fetcher._period_to_days('3mo') == 90
    assert fetcher._period_to_days('1y') == 365


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
