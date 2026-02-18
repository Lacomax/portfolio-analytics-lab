#!/usr/bin/env python3
"""
Unit Tests for Auto Sector Mapper
==================================
Tests the auto-mapping functionality that maps symbols to sector proxies
using yfinance metadata.

Created: 2026-01-21
Updated: 2026-02-18 - Mock yfinance to avoid live HTTP calls
"""

import pytest

from src.regime.auto_sector_mapper import (
    auto_map_sector,
    clear_cache,
    get_cache_info,
)

# Synthetic sector/industry data for mocking yfinance.Ticker
SECTOR_MAP = {
    "NVDA": {"sector": "Technology", "industry": "Semiconductors"},
    "AMD": {"sector": "Technology", "industry": "Semiconductors"},
    "AAPL": {"sector": "Technology", "industry": "Consumer Electronics"},
    "MSFT": {"sector": "Technology", "industry": "Software—Infrastructure"},
    "JPM": {"sector": "Financial Services", "industry": "Banks—Diversified"},
    "XOM": {"sector": "Energy", "industry": "Oil & Gas Integrated"},
    "PFE": {"sector": "Healthcare", "industry": "Drug Manufacturers"},
    "JNJ": {"sector": "Healthcare", "industry": "Drug Manufacturers"},
    "ABBV": {"sector": "Healthcare", "industry": "Drug Manufacturers"},
    "PG": {"sector": "Consumer Defensive", "industry": "Household Products"},
    "WMT": {"sector": "Consumer Defensive", "industry": "Discount Stores"},
    "CAT": {"sector": "Industrials", "industry": "Farm & Heavy Construction Machinery"},
    "IONQ": {"sector": "Technology", "industry": "Semiconductors"},
    "MSTR": {"sector": "Technology", "industry": "Software—Application"},
    "BTC-USD": {},
    "BA.L": {"sector": "Industrials", "industry": "Aerospace & Defense"},
    "SOXL": {},
}


class FakeTicker:
    """Mock yfinance.Ticker that returns synthetic sector/industry data."""

    def __init__(self, symbol):
        self.info = SECTOR_MAP.get(symbol, {})


@pytest.fixture(autouse=True)
def clear_sector_cache():
    """Clear LRU cache before and after each test to prevent leaking."""
    auto_map_sector.cache_clear()
    yield
    auto_map_sector.cache_clear()


@pytest.fixture(autouse=True)
def mock_yfinance(monkeypatch):
    """Mock yfinance.Ticker to avoid live HTTP calls."""
    monkeypatch.setattr("yfinance.Ticker", FakeTicker)


@pytest.mark.network
class TestAutoSectorMapper:
    """Test suite for automatic sector mapping via yfinance (mocked)."""

    def test_auto_map_semiconductor(self):
        """NVDA should map to SOXX (semiconductor industry)."""
        proxy = auto_map_sector("NVDA")
        assert proxy == "SOXX", f"NVDA should map to SOXX, got {proxy}"

    def test_auto_map_semiconductor_amd(self):
        """AMD should also map to SOXX."""
        proxy = auto_map_sector("AMD")
        assert proxy == "SOXX", f"AMD should map to SOXX, got {proxy}"

    def test_auto_map_healthcare_pharma(self):
        """ABBV should map to XLV (Drug Manufacturers -> healthcare)."""
        proxy = auto_map_sector("ABBV")
        assert proxy == "XLV", f"ABBV should map to XLV, got {proxy}"

    def test_auto_map_healthcare_jnj(self):
        """JNJ should map to healthcare sector."""
        proxy = auto_map_sector("JNJ")
        assert proxy == "XLV", f"JNJ should map to XLV, got {proxy}"

    def test_auto_map_tech(self):
        """AAPL should map to XLK (technology sector)."""
        proxy = auto_map_sector("AAPL")
        assert proxy == "XLK", f"AAPL should map to XLK, got {proxy}"

    def test_auto_map_finance(self):
        """JPM should map to financial sector (XLF or KBE)."""
        proxy = auto_map_sector("JPM")
        assert proxy in ["XLF", "KBE"], f"JPM should map to XLF or KBE, got {proxy}"

    def test_auto_map_energy(self):
        """XOM should map to XLE (energy sector)."""
        proxy = auto_map_sector("XOM")
        assert proxy == "XLE", f"XOM should map to XLE, got {proxy}"

    def test_auto_map_consumer(self):
        """WMT should map to consumer sector (XLP or XLY)."""
        proxy = auto_map_sector("WMT")
        assert proxy in ["XLP", "XLY"], f"WMT should map to XLP or XLY, got {proxy}"

    def test_auto_map_industrials(self):
        """CAT should map to XLI (industrials)."""
        proxy = auto_map_sector("CAT")
        assert proxy == "XLI", f"CAT should map to XLI, got {proxy}"

    def test_fallback_on_invalid_symbol(self):
        """Invalid symbol should return None (fallback to regional proxy)."""
        proxy = auto_map_sector("INVALID_XYZ_123")
        assert proxy is None, f"Invalid symbol should return None, got {proxy}"

    def test_fallback_on_nonexistent_symbol(self):
        """Non-existent but valid-looking symbol should return None."""
        proxy = auto_map_sector("ZZZZZ")
        assert proxy is None, f"Non-existent symbol should return None, got {proxy}"

    def test_lru_cache_working(self):
        """LRU cache should avoid repeated API calls."""
        # First call (cache miss)
        proxy1 = auto_map_sector("AAPL")
        info_after_first = get_cache_info()
        assert info_after_first["misses"] == 1

        # Second call (cache hit)
        proxy2 = auto_map_sector("AAPL")
        info_after_second = get_cache_info()
        assert info_after_second["hits"] == 1
        assert info_after_second["misses"] == 1

        assert proxy1 == proxy2, "Cached result should match original"

    def test_cache_persistence_across_calls(self):
        """Cache should persist across multiple different symbol lookups."""
        # First lookup
        proxy1 = auto_map_sector("NVDA")

        # Look up different symbol
        _ = auto_map_sector("AAPL")

        # Original symbol should still be cached
        info_before = get_cache_info()
        proxy2 = auto_map_sector("NVDA")
        info_after = get_cache_info()

        assert proxy1 == proxy2
        assert (
            info_after["hits"] == info_before["hits"] + 1
        ), "Second NVDA lookup should be cache hit"

    def test_cache_size_limit(self):
        """Cache should respect maxsize limit of 500."""
        info = get_cache_info()

        assert info["maxsize"] == 500, "Cache maxsize should be 500"
        assert info["size"] == 0, "Cleared cache should have size 0"

    def test_cache_clear(self):
        """clear_cache() should empty the cache."""
        # Populate cache
        auto_map_sector("AAPL")
        auto_map_sector("NVDA")

        info_before = get_cache_info()
        assert info_before["size"] >= 2, "Cache should have at least 2 entries"

        # Clear cache
        clear_cache()

        info_after = get_cache_info()
        assert info_after["size"] == 0, "Cache should be empty after clear"
        assert info_after["hits"] == 0, "Cache hits should be reset"
        assert info_after["misses"] == 0, "Cache misses should be reset"

    def test_get_cache_info_structure(self):
        """get_cache_info() should return correct structure."""
        info = get_cache_info()

        assert isinstance(info, dict), "Cache info should be dict"
        assert "hits" in info, "Cache info should have 'hits'"
        assert "misses" in info, "Cache info should have 'misses'"
        assert "size" in info, "Cache info should have 'size'"
        assert "maxsize" in info, "Cache info should have 'maxsize'"

        assert isinstance(info["hits"], int), "'hits' should be int"
        assert isinstance(info["misses"], int), "'misses' should be int"
        assert isinstance(info["size"], int), "'size' should be int"
        assert isinstance(info["maxsize"], int), "'maxsize' should be int"

    def test_multiple_symbols_batch(self):
        """Test mapping multiple symbols in sequence."""
        test_symbols = {
            "NVDA": "SOXX",
            "AAPL": "XLK",
            "JNJ": "XLV",
            "XOM": "XLE",
        }

        for symbol, expected in test_symbols.items():
            proxy = auto_map_sector(symbol)
            assert proxy == expected, f"{symbol} should map to {expected}, got {proxy}"


@pytest.mark.network
class TestAutoSectorMapperEdgeCases:
    """Test edge cases and error handling (mocked)."""

    def test_empty_string_symbol(self):
        """Empty string symbol should return None."""
        proxy = auto_map_sector("")
        assert proxy is None

    def test_special_characters(self):
        """Symbols with special characters should be handled gracefully."""
        proxy = auto_map_sector("BTC-USD")
        # BTC-USD has empty info in our mock -> returns None
        assert proxy is None

    def test_european_stock(self):
        """European stocks with sector data should map correctly."""
        proxy = auto_map_sector("BA.L")
        # BA.L has Aerospace & Defense industry -> ITA
        assert proxy == "ITA"

    def test_leveraged_etf(self):
        """Leveraged ETFs without sector data should return None."""
        proxy = auto_map_sector("SOXL")
        # SOXL has empty info in our mock -> returns None
        assert proxy is None


@pytest.mark.network
class TestAutoSectorMapperIntegration:
    """Integration tests with sector_mapping module."""

    def test_integration_with_get_sector_proxy(self):
        """Auto-mapper should integrate with get_sector_proxy()."""
        from src.regime.sector_mapping import get_sector_proxy

        # MSFT will go through Tier 3 (auto-mapping) and match
        # "Software" substring in industry "Software-Infrastructure"
        proxy = get_sector_proxy("MSFT")

        assert isinstance(proxy, str)
        assert len(proxy) > 0

    def test_tier_priority(self):
        """Verify that built-in mapping takes priority over auto-mapping."""
        from src.regime.sector_mapping import get_sector_proxy

        # IONQ is in built-in mapping (quantum -> SOXX)
        proxy = get_sector_proxy("IONQ")
        assert proxy == "SOXX", "Built-in mapping should take priority"

    def test_config_override_priority(self):
        """Verify that config overrides take highest priority."""
        from src.regime.sector_mapping import get_sector_proxy

        # MSTR is in config overrides (should map to BTC-USD)
        proxy = get_sector_proxy("MSTR")
        assert proxy == "BTC-USD", "Config override should take highest priority"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
