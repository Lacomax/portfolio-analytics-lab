#!/usr/bin/env python3
"""
Trade Exit
==========
Exit open positions with proper tracking.

Usage:
    python trade_exit.py AAPL                   # Close AAPL position
    python trade_exit.py AAPL --partial 50      # Close 50 shares
    python trade_exit.py --all                  # Close all positions
    python trade_exit.py --show                 # Show open positions
"""

import argparse
import sys
from datetime import datetime
from typing import Dict, Any, List, Optional

sys.path.insert(0, '.')


def get_open_positions() -> List[Dict[str, Any]]:
    """Get all open positions."""
    try:
        from src.paper_trading.portfolio import PaperPortfolio
        portfolio = PaperPortfolio()
        return portfolio.get_open_positions()
    except Exception as e:
        print(f"Error getting positions: {e}")
        return []


def get_position(symbol: str) -> Optional[Dict[str, Any]]:
    """Get a specific position."""
    positions = get_open_positions()
    for p in positions:
        if p.get('symbol', '').upper() == symbol.upper():
            return p
    return None


def close_position(symbol: str, shares: Optional[int] = None, price: Optional[float] = None) -> Dict[str, Any]:
    """Close a position."""
    try:
        from src.paper_trading.portfolio import PaperPortfolio
        portfolio = PaperPortfolio()

        result = portfolio.close_position(
            symbol=symbol,
            shares=shares,
            exit_price=price
        )

        return {
            'success': True,
            'result': result
        }
    except Exception as e:
        return {
            'success': False,
            'error': str(e)
        }


def print_positions(positions: List[Dict]) -> None:
    """Print open positions."""
    if not positions:
        print("\nNo open positions.")
        return

    print("\n" + "=" * 60)
    print("OPEN POSITIONS")
    print("=" * 60)

    total_value = 0
    total_pnl = 0

    for p in positions:
        symbol = p.get('symbol', 'Unknown')
        shares = p.get('shares', 0)
        entry = p.get('entry_price', 0)
        current = p.get('current_price', entry)
        direction = p.get('direction', 'long')

        if direction.lower() == 'long':
            pnl = (current - entry) * shares
        else:
            pnl = (entry - current) * shares

        pnl_pct = (pnl / (entry * shares) * 100) if entry > 0 else 0
        value = shares * current

        total_value += value
        total_pnl += pnl

        pnl_str = f"+${pnl:.2f}" if pnl >= 0 else f"-${abs(pnl):.2f}"
        print(f"\n{symbol} ({direction.upper()})")
        print(f"  Shares: {shares} @ ${entry:.2f}")
        print(f"  Current: ${current:.2f}")
        print(f"  P&L: {pnl_str} ({pnl_pct:+.1f}%)")
        print(f"  Stop: ${p.get('stop_loss', 0):.2f} | Target: ${p.get('target', 0):.2f}")

    print("\n" + "-" * 60)
    total_pnl_str = f"+${total_pnl:.2f}" if total_pnl >= 0 else f"-${abs(total_pnl):.2f}"
    print(f"Total Value: ${total_value:,.2f}")
    print(f"Total P&L: {total_pnl_str}")
    print("=" * 60)


def print_exit_result(symbol: str, result: Dict, shares: int) -> None:
    """Print exit result."""
    print("\n" + "=" * 50)
    print("TRADE EXIT")
    print("=" * 50)

    if result.get('success'):
        r = result.get('result', {})
        pnl = r.get('pnl', 0)
        pnl_str = f"+${pnl:.2f}" if pnl >= 0 else f"-${abs(pnl):.2f}"

        print(f"\nSymbol: {symbol}")
        print(f"Shares Closed: {shares}")
        print(f"Exit Price: ${r.get('exit_price', 0):.2f}")
        print(f"P&L: {pnl_str}")
        print("\nSTATUS: POSITION CLOSED")
    else:
        print(f"\nError: {result.get('error', 'Unknown error')}")
        print("\nSTATUS: FAILED")

    print("=" * 50)


def main():
    parser = argparse.ArgumentParser(description="Trade exit")
    parser.add_argument("symbol", nargs='?', help="Symbol to close")
    parser.add_argument("--partial", type=int, help="Partial close (shares)")
    parser.add_argument("--price", type=float, help="Exit price (default: current)")
    parser.add_argument("--all", action="store_true", help="Close all positions")
    parser.add_argument("--show", action="store_true", help="Show open positions")
    parser.add_argument("--dry-run", action="store_true", help="Simulate only")
    parser.add_argument("--json", action="store_true", help="Output as JSON")

    args = parser.parse_args()

    if args.show or (not args.symbol and not args.all):
        positions = get_open_positions()
        if args.json:
            import json
            print(json.dumps(positions, indent=2, default=str))
        else:
            print_positions(positions)
        return

    if args.all:
        positions = get_open_positions()
        if not positions:
            print("No positions to close.")
            return

        results = []
        for p in positions:
            symbol = p.get('symbol')
            shares = p.get('shares')

            if args.dry_run:
                print(f"Would close: {shares} {symbol}")
                continue

            result = close_position(symbol)
            results.append({'symbol': symbol, **result})

        if args.json:
            import json
            print(json.dumps(results, indent=2, default=str))
        elif not args.dry_run:
            print(f"\nClosed {len(results)} positions.")
        return

    # Single symbol close
    symbol = args.symbol.upper()
    position = get_position(symbol)

    if not position:
        print(f"No open position in {symbol}")
        return

    shares = args.partial or position.get('shares', 0)

    if args.dry_run:
        print(f"Would close: {shares} {symbol}")
        return

    result = close_position(symbol, shares, args.price)

    if args.json:
        import json
        print(json.dumps(result, indent=2, default=str))
    else:
        print_exit_result(symbol, result, shares)


if __name__ == "__main__":
    main()
