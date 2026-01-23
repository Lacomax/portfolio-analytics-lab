#!/usr/bin/env python3
"""
Map All Sectors - Verification Script
======================================
Generates comprehensive report showing sector mapping for all 408 symbols.

Purpose:
    - Verify 3-tier lookup system is working correctly
    - Identify unmapped symbols that fallback to regional proxies
    - Show distribution of symbols across sector proxies
    - Generate human-readable report for validation

Usage:
    python scripts/map_all_sectors.py

Output:
    - Console: Summary statistics
    - File: data/sector_mapping_report.json (detailed mapping data)

Created: 2026-01-21
"""

import json
import sys
from pathlib import Path
from collections import Counter, defaultdict

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))


def map_all_sectors():
    """Generate comprehensive sector mapping report for all watchlist symbols."""
    from src.regime.sector_mapping import get_sector_proxy, get_region, get_sector

    # Load watchlist
    watchlist_path = project_root / "data" / "validated_watchlist.json"
    with open(watchlist_path) as f:
        data = json.load(f)

    # Results structure
    results = {
        "mapped": {},           # symbol → {region, proxy, sector, mapping_tier}
        "by_proxy": {},         # proxy → count
        "by_region": {},        # region → count
        "by_tier": {},          # tier → count
        "unmapped": [],         # symbols with no specific mapping (using regional fallback)
        "summary": {}
    }

    # Collect all symbols from different arrays
    all_symbols = []
    symbol_sources = {}

    # Define all possible keys in watchlist JSON
    watchlist_keys = [
        "validated",              # US stocks (5m)
        "validated_4h",           # Crypto (4H)
        "validated_europe_4h",    # European stocks (4H)
        "validated_asia_1h",      # Asian stocks (1H)
        "validated_emerging_1h",  # Emerging markets (1H)
    ]

    for key in watchlist_keys:
        symbols_list = data.get(key, [])
        all_symbols.extend(symbols_list)
        for symbol in symbols_list:
            symbol_sources[symbol] = key

    print(f"\n{'=' * 70}")
    print(f"SECTOR MAPPING VERIFICATION")
    print(f"{'=' * 70}")
    print(f"\nMapping {len(all_symbols)} symbols...")
    print(f"Progress: ", end="", flush=True)

    # Map each symbol
    for i, symbol in enumerate(all_symbols):
        if i % 50 == 0:
            print(".", end="", flush=True)

        region = get_region(symbol)
        proxy = get_sector_proxy(symbol)
        sector = get_sector(symbol)  # Built-in mapping (may be None)
        source = symbol_sources.get(symbol, "unknown")

        # Determine mapping tier
        from src.config import get_config
        try:
            cfg = get_config()
            overrides = cfg._raw.get('sector_regime', {}).get('overrides', {})
            if symbol in overrides:
                tier = "Tier 1: Config Override"
            elif sector:
                tier = "Tier 2: Built-in Mapping"
            elif proxy != get_global_proxy_for_region(region):
                tier = "Tier 3: Auto-mapped (yfinance)"
            else:
                tier = "Tier 4: Regional Fallback"
        except Exception:
            if sector:
                tier = "Tier 2: Built-in Mapping"
            else:
                tier = "Tier 4: Regional Fallback"

        # Import here to avoid circular dependency
        from src.regime.sector_mapping import get_global_proxy_for_region

        # Store mapping data
        results["mapped"][symbol] = {
            "region": region,
            "proxy": proxy,
            "sector": sector or "N/A",
            "tier": tier,
            "source": source
        }

        # Count by proxy
        results["by_proxy"][proxy] = results["by_proxy"].get(proxy, 0) + 1

        # Count by region
        results["by_region"][region] = results["by_region"].get(region, 0) + 1

        # Count by tier
        results["by_tier"][tier] = results["by_tier"].get(tier, 0) + 1

        # Track unmapped (using regional fallback)
        regional_fallback = get_global_proxy_for_region(region)
        if proxy == regional_fallback and sector is None:
            try:
                cfg = get_config()
                overrides = cfg._raw.get('sector_regime', {}).get('overrides', {})
                if symbol not in overrides:
                    results["unmapped"].append(symbol)
            except Exception:
                results["unmapped"].append(symbol)

    print(" Done!\n")

    # Generate summary statistics
    results["summary"] = {
        "total_symbols": len(all_symbols),
        "unmapped_count": len(results["unmapped"]),
        "unique_proxies": len(results["by_proxy"]),
        "mapping_coverage_pct": round(
            (1 - len(results["unmapped"]) / len(all_symbols)) * 100, 1
        )
    }

    # Save detailed report
    report_path = project_root / "data" / "sector_mapping_report.json"
    with open(report_path, "w") as f:
        json.dump(results, f, indent=2)

    # Print summary to console
    print(f"{'=' * 70}")
    print(f"SUMMARY")
    print(f"{'=' * 70}\n")

    print(f"Total symbols:              {results['summary']['total_symbols']}")
    print(f"Mapped (sector-specific):   {results['summary']['total_symbols'] - len(results['unmapped'])}")
    print(f"Unmapped (regional proxy):  {len(results['unmapped'])}")
    print(f"Mapping coverage:           {results['summary']['mapping_coverage_pct']}%")
    print(f"Unique sector proxies:      {results['summary']['unique_proxies']}")

    print(f"\n{'=' * 70}")
    print(f"TOP 15 SECTOR PROXIES")
    print(f"{'=' * 70}\n")

    sorted_proxies = sorted(results["by_proxy"].items(), key=lambda x: -x[1])
    for proxy, count in sorted_proxies[:15]:
        pct = count / len(all_symbols) * 100
        print(f"  {proxy:15} {count:4} symbols ({pct:5.1f}%)")

    if len(sorted_proxies) > 15:
        other_count = sum(count for proxy, count in sorted_proxies[15:])
        other_pct = other_count / len(all_symbols) * 100
        print(f"  {'[Other]':15} {other_count:4} symbols ({other_pct:5.1f}%)")

    print(f"\n{'=' * 70}")
    print(f"BY REGION")
    print(f"{'=' * 70}\n")

    for region in sorted(results["by_region"].keys()):
        count = results["by_region"][region]
        pct = count / len(all_symbols) * 100
        print(f"  {region:10} {count:4} symbols ({pct:5.1f}%)")

    print(f"\n{'=' * 70}")
    print(f"BY MAPPING TIER")
    print(f"{'=' * 70}\n")

    tier_order = [
        "Tier 1: Config Override",
        "Tier 2: Built-in Mapping",
        "Tier 3: Auto-mapped (yfinance)",
        "Tier 4: Regional Fallback"
    ]

    for tier in tier_order:
        count = results["by_tier"].get(tier, 0)
        pct = count / len(all_symbols) * 100 if len(all_symbols) > 0 else 0
        print(f"  {tier:35} {count:4} symbols ({pct:5.1f}%)")

    # Show sample unmapped symbols (if any)
    if results["unmapped"]:
        print(f"\n{'=' * 70}")
        print(f"SAMPLE UNMAPPED SYMBOLS (first 20)")
        print(f"{'=' * 70}\n")

        for symbol in results["unmapped"][:20]:
            region = results["mapped"][symbol]["region"]
            proxy = results["mapped"][symbol]["proxy"]
            print(f"  {symbol:10} -> {proxy:15} (region: {region})")

        if len(results["unmapped"]) > 20:
            print(f"\n  ... and {len(results['unmapped']) - 20} more")

    print(f"\n{'=' * 70}")
    print(f"Report saved to: {report_path}")
    print(f"{'=' * 70}\n")

    # Return results for testing
    return results


if __name__ == "__main__":
    map_all_sectors()
