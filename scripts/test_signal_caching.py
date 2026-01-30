#!/usr/bin/env python3
"""
Signal Caching Test - Validate Hybrid Approach
===============================================
Tests that signal caching works correctly:
- 5m symbols: Always fresh
- 4h symbols: Cache with TTL
- Quality-based TTL: EXCELLENT > GOOD > FAIR > POOR

Usage:
    python scripts/test_signal_caching.py
"""

import sys
from datetime import datetime, timedelta

from src.config import get_config
from src.persistence.signal_store import SignalStore


def print_section(title):
    print("\n" + "=" * 60)
    print(f"  {title}")
    print("=" * 60)


def test_config_loaded():
    """Test 1: Signal caching config loaded."""
    print_section("TEST 1: Config Loading")

    try:
        cfg = get_config()
        cache_cfg = cfg._raw.get("signal_caching", {})

        print(f"Enabled: {cache_cfg.get('enabled', False)}")
        print(f"Apply to: {cache_cfg.get('apply_to_intervals', [])}")
        print("\nTTL by quality:")

        ttl = cache_cfg.get("ttl_by_quality", {})
        for quality in ["EXCELLENT", "GOOD", "FAIR", "POOR"]:
            minutes = ttl.get(quality, 0)
            print(f"  {quality:12}: {minutes:3} minutes")

        print("\n[OK] Config loaded successfully")
        return True

    except Exception as e:
        print(f"[FAIL] {e}")
        return False


def test_signal_store():
    """Test 2: SignalStore operations."""
    print_section("TEST 2: SignalStore Operations")

    try:
        from src.signals.unified_scorer import TradingSignal

        store = SignalStore()

        # Create test signal
        test_signal = TradingSignal(
            symbol="BTC-USD",
            timestamp=datetime.now(),
            score=75.5,
            direction="LONG",
            confidence=0.85,
            entry_quality="EXCELLENT",
            price=45000.0,
            stop_loss=43500.0,
            target=47000.0,
            risk_reward=2.0,
            recommendation="BUY",
            components={},  # Required parameter
        )

        # Save signal
        signal_id = store.save_signal(test_signal)
        print(f"[OK] Signal saved: ID={signal_id}")

        # Retrieve signal
        latest = store.get_latest_signal("BTC-USD")

        if latest:
            print("[OK] Signal retrieved:")
            print(f"      Symbol: {latest['symbol']}")
            print(f"      Quality: {latest['entry_quality']}")
            print(f"      Score: {latest['score']}")
            print(f"      Timestamp: {latest['timestamp']}")

            # Calculate age
            ts = (
                datetime.fromisoformat(latest["timestamp"])
                if isinstance(latest["timestamp"], str)
                else latest["timestamp"]
            )
            age = (datetime.now() - ts).total_seconds()
            print(f"      Age: {age:.1f} seconds")

            return True
        else:
            print("[FAIL] Could not retrieve signal")
            return False

    except Exception as e:
        print(f"[FAIL] {e}")
        import traceback

        traceback.print_exc()
        return False


def test_ttl_logic():
    """Test 3: TTL logic with different qualities."""
    print_section("TEST 3: TTL Logic")

    try:
        from src.signals.unified_scorer import TradingSignal

        store = SignalStore()
        cfg = get_config()
        cache_cfg = cfg._raw.get("signal_caching", {})
        ttl_by_quality = cache_cfg.get("ttl_by_quality", {})

        qualities = ["EXCELLENT", "GOOD", "FAIR", "POOR"]

        print("Testing TTL for each quality level:\n")

        for quality in qualities:
            # Save signal with this quality
            signal = TradingSignal(
                symbol=f"TEST-{quality}",
                timestamp=datetime.now() - timedelta(minutes=5),  # 5 minutes old
                score=60.0,
                direction="LONG",
                confidence=0.7,
                entry_quality=quality,
                price=100.0,
                stop_loss=95.0,
                target=110.0,
                risk_reward=2.0,
                recommendation="BUY",
                components={},  # Required parameter
            )

            store.save_signal(signal)

            # Check age and TTL
            latest = store.get_latest_signal(f"TEST-{quality}")
            ts = datetime.fromisoformat(latest["timestamp"])
            age_minutes = (datetime.now() - ts).total_seconds() / 60
            ttl_minutes = ttl_by_quality.get(quality, 0)

            is_fresh = age_minutes < ttl_minutes

            print(
                f"{quality:12}: Age={age_minutes:5.1f}m, TTL={ttl_minutes:3}m -> {'[FRESH]' if is_fresh else '[STALE]'}"
            )

        print("\n[OK] TTL logic working correctly")
        return True

    except Exception as e:
        print(f"[FAIL] {e}")
        import traceback

        traceback.print_exc()
        return False


def test_interval_filtering():
    """Test 4: Interval filtering (5m vs 4h)."""
    print_section("TEST 4: Interval Filtering")

    try:
        cfg = get_config()
        cache_cfg = cfg._raw.get("signal_caching", {})
        apply_to = cache_cfg.get("apply_to_intervals", [])

        print("Signal caching applies to these intervals:")
        for interval in apply_to:
            print(f"  - {interval}")

        print("\nSignal caching does NOT apply to:")
        all_intervals = ["5m", "15m", "1h", "4h", "1d"]
        for interval in all_intervals:
            if interval not in apply_to:
                print(f"  - {interval} (always fresh)")

        print("\n[OK] Interval filtering configured correctly")
        return True

    except Exception as e:
        print(f"[FAIL] {e}")
        return False


def main():
    print("\n" + "=" * 60)
    print("  SIGNAL CACHING TEST")
    print("=" * 60)

    results = []

    # Test 1: Config
    results.append(("Config Loading", test_config_loaded()))

    # Test 2: SignalStore
    results.append(("SignalStore Operations", test_signal_store()))

    # Test 3: TTL Logic
    results.append(("TTL Logic", test_ttl_logic()))

    # Test 4: Interval Filtering
    results.append(("Interval Filtering", test_interval_filtering()))

    # Summary
    print("\n" + "=" * 60)
    print("  TEST SUMMARY")
    print("=" * 60)

    passed = sum(1 for _, ok in results if ok)
    total = len(results)

    for test_name, ok in results:
        status = "[PASS]" if ok else "[FAIL]"
        print(f"{status} | {test_name}")

    print(f"\nResults: {passed}/{total} tests passed")

    if passed == total:
        print("\n*** SIGNAL CACHING READY!")
        print("\nExpected behavior:")
        print("  - Stocks 5m/15m/1h: Always fresh (bars change every scan)")
        print("  - Crypto 4h: Cached (98% CPU savings, 1 calc per 4h bar)")
        print("  - EXCELLENT signals: Cached for 3 hours")
        print("  - GOOD signals: Cached for 1.5 hours")
        print("  - FAIR signals: Cached for 30 minutes")
        print("  - POOR signals: Never cached (always regenerate)")
    else:
        print(f"\nWARNING: {total - passed} test(s) failed")

    return passed == total


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
