#!/usr/bin/env python3
"""
Check Yahoo Finance Availability for IBKR Symbols
==================================================
Verifies which IBKR symbols are available on Yahoo Finance for validation.

Strategy:
1. Check if symbol exists on Yahoo
2. If yes → Can validate with enhanced validator (uses cache)
3. If no → IBKR-only (need IB Gateway for historical data)

Usage:
    python scripts/check_yahoo_availability.py --file data/ibkr_research/high_priority_symbols.txt
    python scripts/check_yahoo_availability.py --tier 1
"""

import argparse
import json
from datetime import datetime
from pathlib import Path

import yfinance as yf


def check_yahoo_availability(symbol: str) -> dict:
    """
    Check if symbol is available on Yahoo Finance.

    Returns:
        Dict with availability status and metadata
    """
    try:
        ticker = yf.Ticker(symbol)

        # Try to fetch minimal data (1 day)
        df = ticker.history(period="1d", interval="1d")

        if df.empty:
            return {"symbol": symbol, "available": False, "reason": "No data returned"}

        # Get some metadata
        info = {}
        try:
            info = ticker.info
        except Exception:
            pass

        return {
            "symbol": symbol,
            "available": True,
            "bars_1d": len(df),
            "last_price": float(df["Close"].iloc[-1]) if len(df) > 0 else None,
            "name": info.get("longName", info.get("shortName", "Unknown")),
        }

    except Exception as e:
        return {"symbol": symbol, "available": False, "reason": str(e)}


def main():
    parser = argparse.ArgumentParser(description="Check Yahoo Finance availability")
    parser.add_argument("--file", help="File with symbols")
    parser.add_argument(
        "--tier", type=int, choices=[1, 2, 3, 4], help="Check specific tier"
    )
    parser.add_argument("--save", help="Save results to JSON")

    args = parser.parse_args()

    # Load symbols
    if args.tier:
        symbols_file = Path("data/ibkr_research/high_priority_symbols.txt")
    elif args.file:
        symbols_file = Path(args.file)
    else:
        parser.print_help()
        return

    if not symbols_file.exists():
        print(f"File not found: {symbols_file}")
        return

    # Load symbols
    symbols = []
    with open(symbols_file) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                symbols.append(line)

    if args.tier:
        # Extract specific tier
        if args.tier == 1:
            symbols = symbols[:10]
        elif args.tier == 2:
            symbols = symbols[10:25]
        elif args.tier == 3:
            symbols = symbols[25:36]
        else:
            symbols = symbols[36:]

    print(f"\n{'='*70}")
    print("  YAHOO FINANCE AVAILABILITY CHECK")
    print(f"{'='*70}")
    print(f"\nChecking {len(symbols)} symbols...")

    # Check availability
    results = {}
    available_count = 0
    unavailable_count = 0

    for i, symbol in enumerate(symbols, 1):
        result = check_yahoo_availability(symbol)
        results[symbol] = result

        if result["available"]:
            available_count += 1
            price = result.get("last_price", 0)
            name = result.get("name", "Unknown")
            print(
                f"[{i:2}/{len(symbols)}] OK   | {symbol:12} | ${price:8.2f} | {name[:40]}"
            )
        else:
            unavailable_count += 1
            reason = result.get("reason", "Unknown")
            print(f"[{i:2}/{len(symbols)}] MISS | {symbol:12} | {reason[:50]}")

    # Summary
    print(f"\n{'='*70}")
    print("  SUMMARY")
    print(f"{'='*70}")
    print(
        f"\nAvailable on Yahoo:     {available_count}/{len(symbols)} ({available_count/len(symbols)*100:.1f}%)"
    )
    print(
        f"Not available on Yahoo: {unavailable_count}/{len(symbols)} ({unavailable_count/len(symbols)*100:.1f}%)"
    )

    available_symbols = [s for s, r in results.items() if r["available"]]
    unavailable_symbols = [s for s, r in results.items() if not r["available"]]

    if available_symbols:
        print(
            f"\n[CAN VALIDATE] These {len(available_symbols)} symbols available on Yahoo:"
        )
        for s in available_symbols:
            print(f"  {s}")

    if unavailable_symbols:
        print(
            f"\n[IBKR-ONLY] These {len(unavailable_symbols)} symbols need IB Gateway:"
        )
        for s in unavailable_symbols:
            print(f"  {s} - {results[s].get('reason', 'No data')}")

    # Save if requested
    if args.save:
        output = {
            "timestamp": datetime.now().isoformat(),
            "total_checked": len(symbols),
            "available": available_count,
            "unavailable": unavailable_count,
            "available_symbols": available_symbols,
            "unavailable_symbols": unavailable_symbols,
            "results": results,
        }

        with open(args.save, "w") as f:
            json.dump(output, f, indent=2)

        print(f"\nResults saved to: {args.save}")

    # Generate validation commands
    if available_symbols:
        print(f"\n{'='*70}")
        print("  NEXT STEPS")
        print(f"{'='*70}")
        print("\n1. Validate Yahoo-available symbols:")
        print(
            f"   python scripts/validate_symbols_enhanced.py --new {','.join(available_symbols[:5])}"
        )

        if unavailable_symbols:
            print("\n2. For IBKR-only symbols, need IB Gateway running:")
            print("   - Start IB Gateway on localhost:4002")
            print(f"   - Then validate: {','.join(unavailable_symbols[:3])}")


if __name__ == "__main__":
    main()
