#!/usr/bin/env python3
"""
Quick script to close specific IB positions.
Usage: python scripts/close_positions.py AAPL MSFT GOOGL
"""

import logging
import sys
import time

from ibkr.connector import IBKRConnector
from ibkr.orders import OrderManager, OrderRequest, OrderType

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s"
)
logger = logging.getLogger(__name__)


def close_positions(symbols: list):
    """Close positions for given symbols."""

    # Connect to IB
    connector = IBKRConnector(client_id=12)  # Different client ID
    if not connector.connect():
        logger.error("Failed to connect to IB Gateway")
        return False

    logger.info("Connected to IB Gateway")
    time.sleep(1)  # Let connection stabilize

    # Get account ID from connection
    accounts = connector.ib.managedAccounts()
    account_id = accounts[0] if accounts else "DUO318336"
    logger.info(f"Using account: {account_id}")

    order_manager = OrderManager(connector.ib, account_id)

    # Get current portfolio
    portfolio = connector.ib.portfolio()
    logger.info(f"Found {len(portfolio)} positions in portfolio")

    for item in portfolio:
        symbol = item.contract.symbol
        if symbol in symbols:
            position_size = item.position
            if position_size == 0:
                logger.info(f"{symbol}: No position to close")
                continue

            # Determine action
            action = "SELL" if position_size > 0 else "BUY"
            quantity = abs(int(position_size))

            logger.info(f"Closing {symbol}: {action} {quantity} shares")

            # Create contract
            contract = connector.create_contract(symbol, "STK", "SMART", "USD")

            # Create market order
            order_request = OrderRequest(
                contract=contract,
                action=action,
                quantity=quantity,
                order_type=OrderType.MARKET,
            )

            # Execute
            order_id = order_manager.create_order(order_request)
            if order_id:
                logger.info(f"  Order submitted: ID={order_id}")
                # Wait for fill
                time.sleep(5)
                # Check active orders to see status
                if order_id in order_manager.active_orders:
                    trade = order_manager.active_orders[order_id]
                    status = (
                        trade.orderStatus.status
                        if hasattr(trade, "orderStatus")
                        else "Unknown"
                    )
                    fill_price = (
                        trade.orderStatus.avgFillPrice
                        if hasattr(trade, "orderStatus")
                        else 0
                    )
                    logger.info(f"  Status: {status}, Fill: ${fill_price:.2f}")
                else:
                    logger.info("  Order completed")
            else:
                logger.error(f"  ❌ Order failed for {symbol}")

    # Disconnect
    connector.disconnect()
    logger.info("Disconnected from IB")
    return True


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/close_positions.py AAPL MSFT GOOGL")
        sys.exit(1)

    symbols = [s.upper() for s in sys.argv[1:]]
    print(f"Closing positions for: {symbols}")

    success = close_positions(symbols)
    sys.exit(0 if success else 1)
