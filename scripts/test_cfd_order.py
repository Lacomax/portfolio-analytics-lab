#!/usr/bin/env python3
"""
Phase 0: Verify CFD Index contracts work on IB account.

Tests:
  1. Connect to IB Gateway/TWS
  2. Create and qualify a CFD contract (IBUS500 = S&P 500 CFD)
  3. Place a bracket order (1 unit, tight SL/TP)
  4. Verify fill and margin
  5. Close position immediately

Usage:
    python scripts/test_cfd_order.py              # Full test (place + close)
    python scripts/test_cfd_order.py --qualify     # Only qualify contracts, no orders
    python scripts/test_cfd_order.py --dry-run     # Log what would happen

Decision gate:
    - If bracket orders work → CFDs use hardware stops (like stocks/futures)
    - If bracket orders fail → need software stops (like spot crypto)
    - If CFDs not available → STOP, feature cannot proceed

Requires: IB Gateway or TWS running on localhost:4002 (paper) or 4001 (live)
"""

import argparse
import asyncio
import logging
import time

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger(__name__)

# CFD indices to test qualification (all 10 planned)
TEST_CFDS = [
    {"symbol": "IBUS500", "exchange": "SMART", "currency": "USD", "name": "S&P 500"},
    {"symbol": "IBUS30", "exchange": "SMART", "currency": "USD", "name": "Dow 30"},
    {
        "symbol": "IBUST100",
        "exchange": "SMART",
        "currency": "USD",
        "name": "Nasdaq 100",
    },
    {"symbol": "IBDE40", "exchange": "SMART", "currency": "EUR", "name": "DAX 40"},
    {"symbol": "IBGB100", "exchange": "SMART", "currency": "GBP", "name": "FTSE 100"},
    {"symbol": "IBFR40", "exchange": "SMART", "currency": "EUR", "name": "CAC 40"},
    {"symbol": "IBES35", "exchange": "SMART", "currency": "EUR", "name": "IBEX 35"},
    {"symbol": "IBAU200", "exchange": "SMART", "currency": "AUD", "name": "ASX 200"},
    {"symbol": "IBJP225", "exchange": "SMART", "currency": "JPY", "name": "Nikkei 225"},
    {
        "symbol": "IBHK50",
        "exchange": "SMART",
        "currency": "HKD",
        "name": "Hang Seng 50",
    },
]


async def run_qualification_test(ib):
    """Test contract qualification for all CFD indices."""
    from ib_async import CFD

    results = {}
    for cfd in TEST_CFDS:
        contract = CFD(cfd["symbol"], cfd["exchange"], cfd["currency"])
        try:
            qualified = await ib.qualifyContractsAsync(contract)
            if qualified and hasattr(qualified[0], "conId") and qualified[0].conId > 0:
                results[cfd["symbol"]] = {
                    "status": "OK",
                    "conId": qualified[0].conId,
                    "name": cfd["name"],
                }
                logger.info(
                    "PASS: %s (%s) — conId=%d",
                    cfd["symbol"],
                    cfd["name"],
                    qualified[0].conId,
                )
            else:
                results[cfd["symbol"]] = {"status": "FAIL", "name": cfd["name"]}
                logger.warning(
                    "FAIL: %s (%s) — qualification returned empty",
                    cfd["symbol"],
                    cfd["name"],
                )
        except Exception as e:
            results[cfd["symbol"]] = {
                "status": "ERROR",
                "error": str(e),
                "name": cfd["name"],
            }
            logger.error("ERROR: %s (%s) — %s", cfd["symbol"], cfd["name"], e)

    passed = sum(1 for r in results.values() if r["status"] == "OK")
    total = len(results)
    logger.info("Qualification: %d/%d passed", passed, total)
    return results


async def run_bracket_test(ib, dry_run: bool = False):
    """Place a bracket order on IBUS500 (S&P 500 CFD) and close immediately."""
    from ib_async import CFD, LimitOrder, MarketOrder, StopOrder

    symbol = "IBUS500"
    contract = CFD(symbol, "SMART", "USD")

    # Qualify
    qualified = await ib.qualifyContractsAsync(contract)
    if not qualified or qualified[0].conId == 0:
        logger.error("Cannot qualify IBUS500 — bracket test aborted")
        return {"bracket_supported": None, "error": "qualification_failed"}

    contract = qualified[0]

    # Get current price via whatIf
    test_order = MarketOrder("BUY", 1)
    try:
        whatif = await ib.whatIfOrderAsync(contract, test_order)
        if whatif and whatif.initMarginChange:
            margin = float(whatif.initMarginChange)
            logger.info("WhatIf margin for 1 IBUS500: $%.2f", margin)
        else:
            logger.warning("WhatIf returned no margin info")
            margin = None
    except Exception as e:
        logger.warning("WhatIf failed: %s", e)
        margin = None

    if dry_run:
        logger.info("DRY RUN — would place bracket order for 1 %s", symbol)
        return {"bracket_supported": "dry_run", "margin": margin}

    # Place bracket order: parent BUY MKT + STP child + LMT child
    parent = MarketOrder("BUY", 1)
    parent.transmit = False  # Hold until children attached

    # Get approximate price for SL/TP
    ticker = ib.reqMktData(contract)
    await asyncio.sleep(2)
    price = ticker.marketPrice()
    ib.cancelMktData(contract)

    if not price or price != price:  # NaN check
        logger.error("Cannot get market price for %s — bracket test aborted", symbol)
        return {"bracket_supported": None, "error": "no_price"}

    sl_price = round(price * 0.997, 2)  # -0.3%
    tp_price = round(price * 1.003, 2)  # +0.3%

    logger.info(
        "Price=%.2f, SL=%.2f (-0.3%%), TP=%.2f (+0.3%%)",
        price,
        sl_price,
        tp_price,
    )

    # Place parent
    parent_trade = ib.placeOrder(contract, parent)
    parent_id = parent_trade.order.orderId

    # Attach stop loss child
    stop_order = StopOrder("SELL", 1, sl_price)
    stop_order.parentId = parent_id
    stop_order.transmit = False

    # Attach take profit child
    tp_order = LimitOrder("SELL", 1, tp_price)
    tp_order.parentId = parent_id
    tp_order.transmit = True  # Transmit all

    ib.placeOrder(contract, stop_order)
    ib.placeOrder(contract, tp_order)

    # Wait for parent fill
    logger.info("Waiting for parent fill...")
    timeout = 15
    start = time.time()
    while time.time() - start < timeout:
        await asyncio.sleep(0.5)
        if parent_trade.orderStatus.status in ("Filled",):
            break

    if parent_trade.orderStatus.status == "Filled":
        fill_price = parent_trade.orderStatus.avgFillPrice
        logger.info("FILLED: 1 %s @ %.2f", symbol, fill_price)
        bracket_ok = True
    else:
        logger.warning(
            "Parent order status: %s (may still fill)",
            parent_trade.orderStatus.status,
        )
        bracket_ok = parent_trade.orderStatus.status not in ("Cancelled", "Inactive")

    # Immediately close: cancel children + place MKT sell
    logger.info("Closing position immediately...")
    for order in ib.openOrders():
        if order.parentId == parent_id:
            ib.cancelOrder(order)
    await asyncio.sleep(1)

    close_order = MarketOrder("SELL", 1)
    close_trade = ib.placeOrder(contract, close_order)

    start = time.time()
    while time.time() - start < timeout:
        await asyncio.sleep(0.5)
        if close_trade.orderStatus.status == "Filled":
            break

    if close_trade.orderStatus.status == "Filled":
        close_price = close_trade.orderStatus.avgFillPrice
        logger.info("CLOSED: 1 %s @ %.2f", symbol, close_price)
    else:
        logger.warning("Close order status: %s", close_trade.orderStatus.status)

    return {
        "bracket_supported": bracket_ok,
        "margin": margin,
        "fill_price": parent_trade.orderStatus.avgFillPrice if bracket_ok else None,
    }


async def main(args):
    from ib_async import IB

    ib = IB()
    port = args.port
    client_id = 99  # Separate from production (client_id=10)

    logger.info("Connecting to IB on port %d (client_id=%d)...", port, client_id)
    try:
        await ib.connectAsync("127.0.0.1", port, clientId=client_id)
    except Exception as e:
        logger.error("Connection failed: %s", e)
        logger.info("Make sure IB Gateway/TWS is running on port %d", port)
        return

    logger.info("Connected: %s", ib.managedAccounts())

    try:
        # Phase 1: Qualify all CFD contracts
        logger.info("=" * 60)
        logger.info("PHASE 1: Contract Qualification")
        logger.info("=" * 60)
        qual_results = await run_qualification_test(ib)

        if args.qualify:
            logger.info("--qualify mode: skipping bracket test")
            return

        # Phase 2: Bracket order test
        passed = [s for s, r in qual_results.items() if r["status"] == "OK"]
        if "IBUS500" not in passed:
            logger.error("IBUS500 failed qualification — cannot test brackets")
            logger.info("DECISION: CFDs NOT available on this account")
            return

        logger.info("=" * 60)
        logger.info("PHASE 2: Bracket Order Test (IBUS500)")
        logger.info("=" * 60)
        bracket_result = await run_bracket_test(ib, dry_run=args.dry_run)

        # Summary
        logger.info("=" * 60)
        logger.info("SUMMARY")
        logger.info("=" * 60)
        logger.info("Qualified: %d/%d CFDs", len(passed), len(TEST_CFDS))
        logger.info("Qualified symbols: %s", ", ".join(passed))
        if bracket_result.get("bracket_supported") is True:
            logger.info("DECISION: Bracket orders SUPPORTED — use hardware stops")
        elif bracket_result.get("bracket_supported") is False:
            logger.info(
                "DECISION: Bracket orders FAILED — need software stops (like crypto)"
            )
        elif bracket_result.get("bracket_supported") == "dry_run":
            logger.info("DRY RUN — run without --dry-run to test actual orders")
        else:
            logger.info("DECISION: Inconclusive — check errors above")

        if bracket_result.get("margin"):
            logger.info("Margin per contract: $%.2f", bracket_result["margin"])

    finally:
        ib.disconnect()
        logger.info("Disconnected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Test CFD orders on IB")
    parser.add_argument(
        "--port", type=int, default=4002, help="IB Gateway port (4002=paper, 4001=live)"
    )
    parser.add_argument(
        "--qualify", action="store_true", help="Only qualify contracts, no orders"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Log decisions without placing orders"
    )
    args = parser.parse_args()

    asyncio.run(main(args))
