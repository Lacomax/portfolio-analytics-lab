#!/usr/bin/env python3
"""
Quick script to close all IB positions.
Usage: python scripts/close_ib_positions.py
"""
import sys
import time
sys.path.insert(0, '.')

from ib_insync import IB, Stock, MarketOrder

# Config
HOST = "127.0.0.1"
PORT = 4002  # IB Gateway Paper
CLIENT_ID = 99  # Different from other traders

def main():
    ib = IB()

    print(f"Connecting to IB Gateway at {HOST}:{PORT}...")
    try:
        ib.connect(HOST, PORT, clientId=CLIENT_ID, timeout=15)
    except Exception as e:
        print(f"ERROR: Could not connect to IB: {e}")
        return 1

    print("Connected!")

    # Get positions
    positions = ib.positions()

    if not positions:
        print("No open positions to close.")
        ib.disconnect()
        return 0

    print(f"\nFound {len(positions)} positions to close:\n")

    for pos in positions:
        symbol = pos.contract.symbol
        shares = pos.position
        avg_cost = pos.avgCost
        direction = "LONG" if shares > 0 else "SHORT"

        print(f"  {symbol}: {direction} {abs(shares)} shares @ ${avg_cost:.2f}")

    print("\n" + "="*50)
    confirm = input("Close ALL positions? (yes/no): ")

    if confirm.lower() != 'yes':
        print("Cancelled.")
        ib.disconnect()
        return 0

    print("\nClosing positions...\n")

    for pos in positions:
        symbol = pos.contract.symbol
        shares = int(abs(pos.position))

        # Determine action (opposite of position)
        action = 'SELL' if pos.position > 0 else 'BUY'

        # Create contract
        contract = Stock(symbol, 'SMART', 'USD')
        ib.qualifyContracts(contract)

        # Create market order
        order = MarketOrder(action, shares)

        print(f"  {action} {shares} {symbol}...", end=" ")

        trade = ib.placeOrder(contract, order)

        # Wait for fill (max 10 seconds)
        timeout = 10
        start = time.time()
        while not trade.isDone() and (time.time() - start) < timeout:
            ib.sleep(0.5)

        if trade.orderStatus.status == 'Filled':
            fill_price = trade.orderStatus.avgFillPrice
            print(f"FILLED @ ${fill_price:.2f}")
        else:
            print(f"Status: {trade.orderStatus.status}")

    print("\nDone!")

    # Clear state file
    print("\nClearing IB Live state file...")
    import json
    state_file = "data/paper_trading_ib_live.json"
    try:
        with open(state_file, 'r') as f:
            state = json.load(f)
        state['positions'] = {}
        with open(state_file, 'w') as f:
            json.dump(state, f, indent=2)
        print(f"  Cleared positions from {state_file}")
    except Exception as e:
        print(f"  Warning: Could not clear state file: {e}")

    ib.disconnect()
    return 0

if __name__ == '__main__':
    sys.exit(main())
