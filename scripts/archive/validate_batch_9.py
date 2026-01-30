#!/usr/bin/env python3
"""Quick validation for batch 9 symbols - shipping, meme stocks, Asian markets."""

import json
from datetime import datetime
from pathlib import Path

import yfinance as yf

# Batch 9 symbols from batch_9_symbols.txt
BATCH_9_SYMBOLS = [
    # US Shipping (high volatility)
    "DAC", "MATX", "SBLK",
    # Meme stocks (extreme volatility)
    "AMC", "GME", "BBBY",
    # Penny stocks (pump & dump risk)
    "CTRM", "MULN", "GNUS",
    # Hong Kong (needs SEHK subscription)
    "0700.HK", "9988.HK", "0005.HK", "1398.HK", "0939.HK", "0941.HK",
    "9618.HK", "3690.HK", "1810.HK", "2318.HK", "1299.HK", "0388.HK",
    # Tokyo (needs TSEJ subscription)
    "7203.T", "8306.T", "9984.T", "6758.T", "6861.T", "9433.T",
    "6501.T", "8035.T", "6981.T", "4063.T", "9432.T", "6954.T",
    # Singapore (needs SGX subscription)
    "D05.SI", "O39.SI", "Z74.SI", "U11.SI", "C6L.SI",
    # India (needs NSE subscription)
    "TCS.NS", "INFY.NS", "RELIANCE.NS", "HDFCBANK.NS", "WIPRO.NS",
]

def quick_validate(symbol: str) -> dict:
    """Quick validation using yfinance."""
    try:
        ticker = yf.Ticker(symbol)
        info = ticker.info
        hist = ticker.history(period="5d")

        if hist.empty:
            return {
                "symbol": symbol,
                "status": "FAIL",
                "reason": "No data available",
                "data_available": False
            }

        # Get basic info
        name = info.get('longName', info.get('shortName', 'Unknown'))
        market = symbol.split('.')[-1] if '.' in symbol else 'US'

        # Calculate basic metrics
        avg_volume = hist['Volume'].mean()
        avg_price = hist['Close'].mean()
        price_std = hist['Close'].std()

        # Validation criteria
        has_volume = avg_volume > 100000  # Min 100K daily volume
        has_price_movement = price_std > 0.01  # Some volatility

        if has_volume and has_price_movement:
            status = "PASS"
            reason = "Sufficient volume and volatility"
        elif not has_volume:
            status = "WARN"
            reason = f"Low volume: {avg_volume:,.0f}"
        else:
            status = "WARN"
            reason = "Low volatility"

        return {
            "symbol": symbol,
            "name": name,
            "market": market,
            "status": status,
            "reason": reason,
            "data_available": True,
            "avg_volume": float(avg_volume),
            "avg_price": float(avg_price),
            "price_std": float(price_std),
        }

    except Exception as e:
        return {
            "symbol": symbol,
            "status": "FAIL",
            "reason": f"Error: {str(e)}",
            "data_available": False
        }

def main():
    print(f"Validating batch 9: {len(BATCH_9_SYMBOLS)} symbols")
    print("=" * 80)

    results = []
    pass_count = 0
    warn_count = 0
    fail_count = 0

    for i, symbol in enumerate(BATCH_9_SYMBOLS, 1):
        print(f"[{i}/{len(BATCH_9_SYMBOLS)}] {symbol}...", end=" ", flush=True)

        result = quick_validate(symbol)
        results.append(result)

        if result['status'] == 'PASS':
            pass_count += 1
            print(f"[PASS] {result.get('name', 'Unknown')}")
        elif result['status'] == 'WARN':
            warn_count += 1
            print(f"[WARN] {result['reason']}")
        else:
            fail_count += 1
            print(f"[FAIL] {result['reason']}")

    # Save results
    output_file = Path("data/validation_results/batch_9_results.json")
    output_data = {
        "batch": 9,
        "timestamp": datetime.now().isoformat(),
        "total_symbols": len(BATCH_9_SYMBOLS),
        "summary": {
            "pass": pass_count,
            "warn": warn_count,
            "fail": fail_count
        },
        "results": results
    }

    with open(output_file, 'w') as f:
        json.dump(output_data, f, indent=2)

    print("\n" + "=" * 80)
    print(f"SUMMARY: {pass_count} PASS, {warn_count} WARN, {fail_count} FAIL")
    print(f"Results saved to: {output_file}")

    # Print categories
    print("\n" + "=" * 80)
    print("CATEGORY BREAKDOWN:")

    categories = {
        "Shipping (US)": ["DAC", "MATX", "SBLK"],
        "Meme Stocks": ["AMC", "GME", "BBBY"],
        "Penny Stocks": ["CTRM", "MULN", "GNUS"],
        "Hong Kong": [s for s in BATCH_9_SYMBOLS if s.endswith('.HK')],
        "Tokyo": [s for s in BATCH_9_SYMBOLS if s.endswith('.T')],
        "Singapore": [s for s in BATCH_9_SYMBOLS if s.endswith('.SI')],
        "India": [s for s in BATCH_9_SYMBOLS if s.endswith('.NS')],
    }

    for category, symbols in categories.items():
        cat_results = [r for r in results if r['symbol'] in symbols]
        cat_pass = sum(1 for r in cat_results if r['status'] == 'PASS')
        cat_warn = sum(1 for r in cat_results if r['status'] == 'WARN')
        cat_fail = sum(1 for r in cat_results if r['status'] == 'FAIL')
        print(f"{category:20s}: {cat_pass} PASS, {cat_warn} WARN, {cat_fail} FAIL ({len(symbols)} total)")

if __name__ == "__main__":
    main()
