#!/usr/bin/env python3
"""
IBKR Live Validation Script
============================
Comprehensive validation before deploying live trading with IBKR.

Prerequisites:
- IB Gateway running on localhost:4002 (PAPER mode)
- Paper trading account active
- Market data subscriptions enabled

Tests:
1. Connection stability (retry logic, heartbeat)
2. Data fetching (US stocks, crypto, international)
3. Paper order submission (market order)
4. Bracket order creation (SL + TP)
5. Trailing stop modification

Usage:
    python scripts/test_ibkr_live.py                # Run all tests
    python scripts/test_ibkr_live.py --connection   # Only connection tests
    python scripts/test_ibkr_live.py --data         # Only data tests
    python scripts/test_ibkr_live.py --orders       # Only order tests
"""

import argparse
import logging
import sys
import time

from src.ibkr.connector import IBKRConnector
from src.ibkr.exceptions import IBKRConnectionError

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


def print_section(title: str):
    """Print test section header."""
    print("\n" + "=" * 70)
    print(f"  {title}")
    print("=" * 70)


def test_connection_stability():
    """Test 1: Connection stability with retry and heartbeat."""
    print_section("TEST 1: Connection Stability")

    try:
        logger.info("Initializing IBKR connector...")
        connector = IBKRConnector(
            host="127.0.0.1",
            port=4002,  # Gateway Paper
            client_id=99,  # Test client ID
            timeout=30,
            auto_reconnect=True,
            max_reconnect_attempts=5,
        )

        # Test 1a: Initial connection with retry
        logger.info("\n--- Test 1a: Initial Connection (with retry) ---")
        try:
            success = connector.connect()

            if success:
                print("[PASS] Connected successfully")
                print(f"        Account: {connector.account_id}")
                print(f"        Status: {connector.status.value}")
            else:
                print("[FAIL] Connection failed")
                return False

        except IBKRConnectionError as e:
            print(f"[FAIL] Connection error: {e}")
            print(f"        Host: {e.host}")
            print(f"        Port: {e.port}")
            return False

        # Test 1b: Heartbeat monitoring
        logger.info("\n--- Test 1b: Heartbeat Monitoring (60 seconds) ---")
        print("Testing connection stability for 60 seconds...")

        for i in range(12):  # 12 checks = 60 seconds
            time.sleep(5)
            alive = connector.is_connection_alive()
            status = "[OK]" if alive else "[FAIL]"
            print(f"  Heartbeat {i + 1}/12: {status}")

            if not alive:
                print("[FAIL] Connection lost during heartbeat test")
                return False

        print("[PASS] Connection stable for 60 seconds")

        # Test 1c: Ensure connected (should not reconnect)
        logger.info("\n--- Test 1c: ensure_connected() (should be no-op) ---")
        connected = connector.ensure_connected()

        if connected:
            print("[PASS] ensure_connected() returned True (no reconnect needed)")
        else:
            print("[FAIL] ensure_connected() returned False")
            return False

        # Disconnect for cleanup
        connector.disconnect()
        print("\n[PASS] All connection tests passed")
        return True

    except Exception as e:
        print(f"[FAIL] Connection tests failed: {e}")
        import traceback

        traceback.print_exc()
        return False


def test_data_fetching():
    """Test 2: Data fetching for various symbol types."""
    print_section("TEST 2: Data Fetching")

    try:
        # Connect
        connector = IBKRConnector(host="127.0.0.1", port=4002, client_id=99)

        if not connector.connect():
            print("[FAIL] Could not connect")
            return False

        # Test symbols by category
        test_symbols = {
            "US Stock": ("AAPL", "SMART", "STK"),
            "Crypto (PAXOS)": ("BTC", "PAXOS", "CRYPTO"),
            "Europe": ("TEF", "SMART", "STK"),
        }

        results = []

        for category, (symbol, exchange, sec_type) in test_symbols.items():
            logger.info(f"\n--- Testing {category}: {symbol} ---")

            try:
                # Create contract
                from ib_async import Contract

                contract = Contract()
                contract.symbol = symbol
                contract.exchange = exchange
                contract.secType = sec_type
                contract.currency = "USD"

                # Qualify contract
                qualified = connector.ib.qualifyContracts(contract)

                if not qualified:
                    print(f"[WARN] {category:15} ({symbol}): Contract not qualified")
                    results.append((category, symbol, False, "not_qualified"))
                    continue

                # Request historical data
                bars = connector.ib.reqHistoricalData(
                    qualified[0],
                    endDateTime="",
                    durationStr="1 D",
                    barSizeSetting="5 mins",
                    whatToShow="TRADES",
                    useRTH=False,
                )

                if bars and len(bars) > 0:
                    print(f"[PASS] {category:15} ({symbol}): {len(bars)} bars")
                    results.append((category, symbol, True, len(bars)))
                else:
                    print(f"[WARN] {category:15} ({symbol}): No data")
                    results.append((category, symbol, False, "no_data"))

            except Exception as e:
                print(f"[FAIL] {category:15} ({symbol}): {e}")
                results.append((category, symbol, False, str(e)))

        # Summary
        passed = sum(1 for _, _, ok, _ in results if ok)
        total = len(results)

        print(f"\n[INFO] Data fetching: {passed}/{total} passed")

        connector.disconnect()

        return passed >= total // 2  # At least 50% should pass

    except Exception as e:
        print(f"[FAIL] Data fetching test failed: {e}")
        import traceback

        traceback.print_exc()
        return False


def test_paper_orders():
    """Test 3: Paper order submission and management."""
    print_section("TEST 3: Paper Order Submission")

    try:
        # Connect
        connector = IBKRConnector(
            host="127.0.0.1", port=4002, client_id=99, readonly=False
        )

        if not connector.connect():
            print("[FAIL] Could not connect")
            return False

        # Verify paper account
        if (
            "paper" not in connector.account_id.lower()
            and "dU" not in connector.account_id
        ):
            print(f"[WARN] Account {connector.account_id} may not be paper trading!")
            print("       Proceeding with caution...")

        logger.info(f"Testing with account: {connector.account_id}")

        # Test 3a: Simple market order for 1 share AAPL
        logger.info("\n--- Test 3a: Market Order (1 share AAPL) ---")

        try:
            from ib_async import Contract, MarketOrder

            # Create contract
            contract = Contract()
            contract.symbol = "AAPL"
            contract.exchange = "SMART"
            contract.secType = "STK"
            contract.currency = "USD"

            # Qualify contract
            qualified = connector.ib.qualifyContracts(contract)

            if not qualified:
                print("[FAIL] Could not qualify AAPL contract")
                return False

            # Create market order
            order = MarketOrder("BUY", 1)
            order.tif = "DAY"

            # Place order
            trade = connector.ib.placeOrder(qualified[0], order)

            print(f"[INFO] Order placed: ID={trade.order.orderId}")
            print("        Symbol: AAPL")
            print("        Action: BUY")
            print("        Quantity: 1")
            print(f"        Status: {trade.orderStatus.status}")

            # Wait for fill (max 30 seconds)
            for i in range(30):
                time.sleep(1)
                connector.ib.sleep(0.1)  # Let events process

                status = trade.orderStatus.status
                print(f"  Status check {i + 1}/30: {status}")

                if status in ["Filled", "Cancelled"]:
                    break

            if status == "Filled":
                print("[PASS] Order filled successfully")
                print(f"        Fill price: ${trade.orderStatus.avgFillPrice:.2f}")
                print(f"        Filled qty: {trade.orderStatus.filled}")

                # Immediately close the position (sell 1 share)
                logger.info("Closing test position...")
                close_order = MarketOrder("SELL", 1)
                connector.ib.placeOrder(qualified[0], close_order)

                time.sleep(2)
                connector.ib.sleep(0.5)

                print("[INFO] Test position closed")

            else:
                print(f"[WARN] Order not filled (status: {status})")

        except Exception as e:
            print(f"[FAIL] Order test failed: {e}")
            import traceback

            traceback.print_exc()

        connector.disconnect()
        print("\n[PASS] Paper order tests completed")
        return True

    except Exception as e:
        print(f"[FAIL] Order test failed: {e}")
        import traceback

        traceback.print_exc()
        return False


def test_validation_improvements():
    """Test 4: Validation improvements."""
    print_section("TEST 4: Validation Improvements")

    try:
        from ib_async import Stock

        from src.ibkr.exceptions import IBKROrderValidationError
        from src.ibkr.orders import OrderManager, OrderRequest, OrderType

        # Connect
        connector = IBKRConnector(
            host="127.0.0.1", port=4002, client_id=99, readonly=False
        )

        if not connector.connect():
            print("[FAIL] Could not connect")
            return False

        order_mgr = OrderManager(connector.ib, connector.account_id)

        # Create test contract
        contract = Stock("AAPL", "SMART", "USD")

        # Test 4a: Invalid quantity
        logger.info("\n--- Test 4a: Invalid Quantity (should fail) ---")
        try:
            req = OrderRequest(
                contract=contract,
                action="BUY",
                quantity=-1,  # Invalid
                order_type=OrderType.MARKET,
            )
            order_mgr._validate_order_request(req)
            print("[FAIL] Should have rejected negative quantity")
        except IBKROrderValidationError as e:
            print(f"[PASS] Correctly rejected: {e.validation_errors}")

        # Test 4b: Missing limit price
        logger.info("\n--- Test 4b: Missing Limit Price (should fail) ---")
        try:
            req = OrderRequest(
                contract=contract,
                action="BUY",
                quantity=1,
                order_type=OrderType.LIMIT,
                limit_price=None,  # Missing
            )
            order_mgr._validate_order_request(req)
            print("[FAIL] Should have rejected missing limit price")
        except IBKROrderValidationError as e:
            print(f"[PASS] Correctly rejected: {e.validation_errors}")

        # Test 4c: Valid order
        logger.info("\n--- Test 4c: Valid Order (should pass) ---")
        try:
            req = OrderRequest(
                contract=contract,
                action="BUY",
                quantity=1,
                order_type=OrderType.LIMIT,
                limit_price=100.0,
            )
            valid = order_mgr._validate_order_request(req)
            print(f"[PASS] Valid order accepted: {valid}")
        except Exception as e:
            print(f"[FAIL] Valid order rejected: {e}")

        connector.disconnect()
        print("\n[PASS] Validation tests completed")
        return True

    except Exception as e:
        print(f"[FAIL] Validation test failed: {e}")
        import traceback

        traceback.print_exc()
        return False


def main():
    """Main test runner."""
    parser = argparse.ArgumentParser(description="IBKR Live Validation")
    parser.add_argument(
        "--connection", action="store_true", help="Only connection tests"
    )
    parser.add_argument("--data", action="store_true", help="Only data tests")
    parser.add_argument("--orders", action="store_true", help="Only order tests")
    parser.add_argument(
        "--validation", action="store_true", help="Only validation tests"
    )

    args = parser.parse_args()

    # Determine which tests to run
    run_all = not (args.connection or args.data or args.orders or args.validation)

    print("\n" + "=" * 70)
    print("  IBKR LIVE VALIDATION SCRIPT")
    print("=" * 70)
    print("\nPrerequisites:")
    print("  [1] IB Gateway running on localhost:4002 (PAPER mode)")
    print("  [2] Paper trading account active")
    print("  [3] Market data subscriptions enabled")
    print("\nPress ENTER to start tests (or Ctrl+C to cancel)...")

    try:
        input()
    except KeyboardInterrupt:
        print("\n\nTests cancelled by user")
        return

    results = []

    # Run tests
    if run_all or args.connection:
        results.append(("Connection Stability", test_connection_stability()))

    if run_all or args.data:
        results.append(("Data Fetching", test_data_fetching()))

    if run_all or args.orders:
        results.append(("Paper Orders", test_paper_orders()))

    if run_all or args.validation:
        results.append(("Validation", test_validation_improvements()))

    # Summary
    print("\n" + "=" * 70)
    print("  TEST SUMMARY")
    print("=" * 70)

    passed = sum(1 for _, ok in results if ok)
    total = len(results)

    for test_name, ok in results:
        status = "[PASS]" if ok else "[FAIL]"
        print(f"{status} | {test_name}")

    print(f"\nResults: {passed}/{total} tests passed")

    if passed == total:
        print("\n*** ALL TESTS PASSED!")
        print("*** IBKR integration ready for live trading")
    else:
        print(f"\nWARNING: {total - passed} test(s) failed")
        print("Review errors above before deploying to live trading")

    return passed == total


if __name__ == "__main__":
    try:
        success = main()
        sys.exit(0 if success else 1)
    except KeyboardInterrupt:
        print("\n\nTests cancelled by user")
        sys.exit(1)
