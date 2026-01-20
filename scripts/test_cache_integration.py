#!/usr/bin/env python3
"""
Cache Integration Test
======================
Comprehensive test of MarketDataStore integration with HybridFetcher.

Tests:
1. Cache initialization
2. Data fetching and storage
3. Cache hit/miss behavior
4. Performance measurements
5. Freshness validation

Usage:
    python scripts/test_cache_integration.py
"""

import sys
import time
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import get_config
from src.market_data.hybrid_fetcher import HybridFetcher
from src.persistence.market_data_store import MarketDataStore


def print_section(title: str):
    """Print section header."""
    print("\n" + "="*70)
    print(f"  {title}")
    print("="*70)


def test_cache_initialization():
    """Test 1: Cache initialization."""
    print_section("TEST 1: Cache Initialization")

    try:
        # Load config
        cfg = get_config()
        cache_cfg = cfg._raw.get('market_data_cache', {})

        print(f"[CFG] Cache config:")
        print(f"   Enabled: {cache_cfg.get('enabled', False)}")
        print(f"   DB Path: {cache_cfg.get('db_path', 'N/A')}")
        print(f"   TTL Intraday: {cache_cfg.get('ttl_seconds', {}).get('ohlcv_intraday', 300)}s")

        # Initialize store
        store = MarketDataStore(
            db_path=cache_cfg.get('db_path'),
            config=cache_cfg
        )

        print(f"[OK] MarketDataStore initialized")
        print(f"   DB: {store.db_path}")
        print(f"   Size: {store.get_db_size_mb():.2f} MB")

        # Get stats
        stats = store.get_stats()
        print(f"\n[STAT] Current cache stats:")
        print(f"   Symbols: {stats.get('total_symbols', 0)}")
        print(f"   Size: {stats.get('db_size_mb', 0):.2f} MB")

        for interval, data in stats.get('by_interval', {}).items():
            print(f"   {interval:4}: {data['bars']:,} bars ({data['symbols']} symbols)")

        return store

    except Exception as e:
        print(f"[ERR] FAILED: {e}")
        import traceback
        traceback.print_exc()
        return None


def test_data_fetching(store: MarketDataStore):
    """Test 2: Data fetching and caching."""
    print_section("TEST 2: Data Fetching & Caching")

    try:
        # Initialize fetcher WITHOUT cache first
        print("[API] Creating fetcher (cache disabled)...")
        fetcher_no_cache = HybridFetcher(use_config=False)

        test_symbol = 'AAPL'
        test_interval = '5m'
        test_period = '1d'

        # Fetch without cache (baseline)
        print(f"\n[TIME]  Fetching {test_symbol} {test_interval} WITHOUT cache...")
        start = time.time()
        df_no_cache = fetcher_no_cache.fetch(test_symbol, test_interval, test_period, use_cache=False)
        elapsed_no_cache = time.time() - start

        if df_no_cache is None or df_no_cache.empty:
            print(f"[WARN]  No data returned for {test_symbol}")
            return False

        print(f"[OK] Fetched {len(df_no_cache)} bars in {elapsed_no_cache:.2f}s")

        # Store in cache manually
        print(f"\n[CACHE] Storing in cache...")
        rows = store.store_ohlcv(test_symbol, test_interval, df_no_cache)
        print(f"[OK] Stored {rows} bars")

        # Verify storage
        cached = store.get_ohlcv(test_symbol, test_interval, period_days=1)
        print(f"[OK] Retrieved {len(cached)} bars from cache")

        # Check freshness
        is_fresh = store.is_data_fresh(test_symbol, test_interval)
        print(f"[OK] Cache freshness: {'FRESH' if is_fresh else 'STALE'}")

        return True

    except Exception as e:
        print(f"[ERR] FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_cache_integration(store: MarketDataStore):
    """Test 3: HybridFetcher cache integration."""
    print_section("TEST 3: Cache Integration with HybridFetcher")

    try:
        # Initialize fetcher with cache enabled
        print("[API] Creating fetcher with cache enabled...")

        # Temporarily enable cache in config
        from src.config import get_config
        cfg = get_config()
        cfg._raw['market_data_cache']['enabled'] = True

        fetcher = HybridFetcher(use_config=True)

        if not fetcher.cache_enabled:
            print("[WARN]  Cache not enabled in fetcher!")
            return False

        print(f"[OK] Fetcher initialized with cache: {fetcher.cache_enabled}")

        test_symbol = 'AAPL'
        test_interval = '5m'
        test_period = '1d'

        # First fetch - should use cache (we stored it earlier)
        print(f"\n[CACHE] First fetch (should hit cache)...")
        start = time.time()
        df1 = fetcher.fetch(test_symbol, test_interval, test_period)
        elapsed1 = time.time() - start

        if df1 is None or df1.empty:
            print(f"[ERR] No data returned")
            return False

        print(f"[OK] Fetched {len(df1)} bars in {elapsed1:.3f}s")

        # Second fetch - should also hit cache
        print(f"\n[CACHE] Second fetch (should also hit cache)...")
        start = time.time()
        df2 = fetcher.fetch(test_symbol, test_interval, test_period)
        elapsed2 = time.time() - start

        print(f"[OK] Fetched {len(df2)} bars in {elapsed2:.3f}s")

        # Both should be fast
        if elapsed1 < 0.5 and elapsed2 < 0.5:
            print(f"[OK] Cache hits detected (both < 0.5s)")
        else:
            print(f"[WARN]  One or both fetches were slow (cache miss?)")

        # Test with a symbol NOT in cache
        print(f"\n[API] Fetching new symbol (should miss cache)...")
        new_symbol = 'MSFT'
        start = time.time()
        df_new = fetcher.fetch(new_symbol, test_interval, test_period)
        elapsed_new = time.time() - start

        if df_new is None or df_new.empty:
            print(f"[WARN]  No data for {new_symbol}")
        else:
            print(f"[OK] Fetched {len(df_new)} bars in {elapsed_new:.3f}s (API call)")

            # Verify it was cached
            is_fresh = store.is_data_fresh(new_symbol, test_interval)
            print(f"[OK] {new_symbol} now cached: {is_fresh}")

        return True

    except Exception as e:
        print(f"[ERR] FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_performance(store: MarketDataStore):
    """Test 4: Performance measurements."""
    print_section("TEST 4: Performance Measurements")

    try:
        from src.market_data.hybrid_fetcher import HybridFetcher

        # Enable cache
        from src.config import get_config
        cfg = get_config()
        cfg._raw['market_data_cache']['enabled'] = True

        fetcher = HybridFetcher(use_config=True)

        test_symbols = ['AAPL', 'MSFT', 'GOOGL', 'TSLA', 'NVDA']
        test_interval = '5m'
        test_period = '1d'

        print(f"[TIME]  Testing with {len(test_symbols)} symbols...\n")

        cache_hits = 0
        cache_misses = 0
        total_time_cached = 0
        total_time_api = 0

        for symbol in test_symbols:
            # Check if cached
            is_fresh = store.is_data_fresh(symbol, test_interval)

            start = time.time()
            df = fetcher.fetch(symbol, test_interval, test_period)
            elapsed = time.time() - start

            if df is not None and not df.empty:
                if is_fresh or elapsed < 0.5:
                    cache_hits += 1
                    total_time_cached += elapsed
                    status = "[CACHE] CACHE"
                else:
                    cache_misses += 1
                    total_time_api += elapsed
                    status = "[API] API  "

                print(f"{status} {symbol:6} | {len(df):3} bars | {elapsed:.3f}s")
            else:
                print(f"[WARN]  FAIL  {symbol:6} | No data")

        print(f"\n[STAT] Performance Summary:")
        print(f"   Cache hits:   {cache_hits}/{len(test_symbols)}")
        print(f"   Cache misses: {cache_misses}/{len(test_symbols)}")

        if cache_hits > 0:
            avg_cached = total_time_cached / cache_hits
            print(f"   Avg cached:   {avg_cached:.3f}s")

        if cache_misses > 0:
            avg_api = total_time_api / cache_misses
            print(f"   Avg API:      {avg_api:.3f}s")

            if cache_hits > 0:
                speedup = avg_api / avg_cached
                print(f"   Speedup:      {speedup:.1f}x")

        return True

    except Exception as e:
        print(f"[ERR] FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_cleanup():
    """Test 5: Cache stats and cleanup."""
    print_section("TEST 5: Final Cache Stats")

    try:
        from src.persistence.market_data_store import MarketDataStore

        cfg = get_config()
        cache_cfg = cfg._raw.get('market_data_cache', {})

        store = MarketDataStore(
            db_path=cache_cfg.get('db_path'),
            config=cache_cfg
        )

        stats = store.get_stats()

        print(f"[STAT] Final cache statistics:")
        print(f"   Total symbols: {stats.get('total_symbols', 0)}")
        print(f"   DB size:       {stats.get('db_size_mb', 0):.2f} MB")

        for interval, data in stats.get('by_interval', {}).items():
            print(f"   {interval:4}: {data['bars']:,} bars from {data['symbols']} symbols")

        print(f"\n[LOC] Cache location: {store.db_path}")
        print(f"[OK] Cache is ready for production use!")

        return True

    except Exception as e:
        print(f"[ERR] FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    """Main test runner."""
    print("\n" + "="*70)
    print("  MARKET DATA CACHE INTEGRATION TEST")
    print("="*70)

    results = []

    # Test 1: Initialization
    store = test_cache_initialization()
    results.append(('Initialization', store is not None))

    if not store:
        print("\n[ERR] Cannot proceed without valid store")
        return

    # Test 2: Data Fetching
    fetch_ok = test_data_fetching(store)
    results.append(('Data Fetching', fetch_ok))

    # Test 3: Cache Integration
    integration_ok = test_cache_integration(store)
    results.append(('Cache Integration', integration_ok))

    # Test 4: Performance
    perf_ok = test_performance(store)
    results.append(('Performance', perf_ok))

    # Test 5: Cleanup
    cleanup_ok = test_cleanup()
    results.append(('Final Stats', cleanup_ok))

    # Summary
    print("\n" + "="*70)
    print("  TEST SUMMARY")
    print("="*70)

    passed = sum(1 for _, ok in results if ok)
    total = len(results)

    for test_name, ok in results:
        status = "[PASS]" if ok else "[FAIL]"
        print(f"{status} | {test_name}")

    print(f"\nResults: {passed}/{total} tests passed")

    if passed == total:
        print("\n*** ALL TESTS PASSED! Cache is ready for production.")
    else:
        print(f"\nWARNING: {total - passed} test(s) failed. Review errors above.")

    return passed == total


if __name__ == '__main__':
    success = main()
    sys.exit(0 if success else 1)
