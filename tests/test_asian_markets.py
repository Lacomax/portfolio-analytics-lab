"""
Test Asian Market Symbols for Yahoo Finance Data Availability
============================================================
Tests data availability for major Asian market symbols including:
- Japan (.T), Hong Kong (.HK), Australia (.AX)
- South Korea (.KS), Singapore (.SI), India (.NS)
"""

import time
from datetime import datetime

import yfinance as yf

# Asian Market Symbols to Test
ASIAN_SYMBOLS = {
    "Japan (.T)": [
        ("7203.T", "Toyota"),
        ("6758.T", "Sony"),
        ("7974.T", "Nintendo"),
        ("9984.T", "SoftBank"),
    ],
    "Hong Kong (.HK)": [
        ("9988.HK", "Alibaba"),
        ("0700.HK", "Tencent"),
        ("0005.HK", "HSBC"),
        ("1299.HK", "AIA"),
    ],
    "Australia (.AX)": [
        ("BHP.AX", "BHP"),
        ("CBA.AX", "Commonwealth Bank"),
        ("CSL.AX", "CSL Limited"),
        ("FMG.AX", "Fortescue"),
    ],
    "South Korea (.KS)": [
        ("005930.KS", "Samsung"),
        ("005380.KS", "Hyundai Motor"),
        ("000660.KS", "SK Hynix"),
    ],
    "Singapore (.SI)": [
        ("D05.SI", "DBS Group"),
        ("Z74.SI", "Singtel"),
        ("9CI.SI", "CapitaLand Invest"),
        ("U11.SI", "UOB"),
        ("O39.SI", "OCBC Bank"),
    ],
    "India (.NS)": [
        ("RELIANCE.NS", "Reliance"),
        ("TCS.NS", "TCS"),
        ("INFY.NS", "Infosys"),
        ("HDFCBANK.NS", "HDFC Bank"),
    ],
}

# Market Hours in Local Time and ET offset
MARKET_HOURS = {
    "Japan (.T)": {
        "local_open": "09:00",
        "local_close": "15:00",
        "timezone": "JST",
        "et_offset": 14,  # JST = ET + 14
        "et_open": "19:00 (prev day)",
        "et_close": "01:00",
        "lunch_break": "11:30-12:30 JST",
    },
    "Hong Kong (.HK)": {
        "local_open": "09:30",
        "local_close": "16:00",
        "timezone": "HKT",
        "et_offset": 13,  # HKT = ET + 13
        "et_open": "20:30 (prev day)",
        "et_close": "03:00",
        "lunch_break": "12:00-13:00 HKT",
    },
    "Australia (.AX)": {
        "local_open": "10:00",
        "local_close": "16:00",
        "timezone": "AEDT",
        "et_offset": 16,  # AEDT = ET + 16 (summer)
        "et_open": "18:00 (prev day)",
        "et_close": "00:00",
        "note": "AEST = ET + 15 in winter",
    },
    "South Korea (.KS)": {
        "local_open": "09:00",
        "local_close": "15:30",
        "timezone": "KST",
        "et_offset": 14,  # KST = ET + 14
        "et_open": "19:00 (prev day)",
        "et_close": "01:30",
    },
    "Singapore (.SI)": {
        "local_open": "09:00",
        "local_close": "17:00",
        "timezone": "SGT",
        "et_offset": 13,  # SGT = ET + 13
        "et_open": "20:00 (prev day)",
        "et_close": "04:00",
    },
    "India (.NS)": {
        "local_open": "09:15",
        "local_close": "15:30",
        "timezone": "IST",
        "et_offset": 10.5,  # IST = ET + 10.5
        "et_open": "22:45 (prev day)",
        "et_close": "05:00",
    },
}

# Intervals to test
INTERVALS = ["5m", "15m", "1h", "4h", "1d"]


def fetch_symbol_data(symbol: str, name: str) -> dict:
    """Test data availability for a single symbol."""
    result = {
        "symbol": symbol,
        "name": name,
        "available": False,
        "current_price": None,
        "volume": None,
        "currency": None,
        "history_days": 0,
        "working_intervals": [],
        "errors": [],
    }

    try:
        ticker = yf.Ticker(symbol)
        info = ticker.info

        # Check if we got valid data
        if info and "regularMarketPrice" in info:
            result["available"] = True
            result["current_price"] = info.get("regularMarketPrice")
            result["volume"] = info.get("regularMarketVolume") or info.get("volume")
            result["currency"] = info.get("currency", "N/A")
            result["market_cap"] = info.get("marketCap")
            result["exchange"] = info.get("exchange", "N/A")

        # Test historical data (90 days)
        hist = ticker.history(period="3mo")
        if not hist.empty:
            result["history_days"] = len(hist)
            result["available"] = True
            if result["current_price"] is None and len(hist) > 0:
                result["current_price"] = hist["Close"].iloc[-1]
                result["volume"] = hist["Volume"].iloc[-1]

        # Test different intervals
        for interval in INTERVALS:
            try:
                if interval in ["5m", "15m"]:
                    # Intraday data limited to last 60 days
                    test_hist = ticker.history(period="5d", interval=interval)
                elif interval in ["1h"]:
                    test_hist = ticker.history(period="30d", interval=interval)
                elif interval == "4h":
                    # yfinance doesn't support 4h directly, we'd need to resample
                    test_hist = ticker.history(period="60d", interval="1h")
                    if not test_hist.empty:
                        result["working_intervals"].append("4h (resampled from 1h)")
                    continue
                else:
                    test_hist = ticker.history(period="90d", interval=interval)

                if not test_hist.empty and len(test_hist) > 5:
                    result["working_intervals"].append(interval)
            except Exception as e:
                result["errors"].append(f"{interval}: {str(e)[:50]}")

    except Exception as e:
        result["errors"].append(str(e)[:100])

    return result


def format_number(num) -> str:
    """Format large numbers with K, M, B suffixes."""
    if num is None:
        return "N/A"
    if num >= 1e12:
        return f"{num / 1e12:.2f}T"
    if num >= 1e9:
        return f"{num / 1e9:.2f}B"
    if num >= 1e6:
        return f"{num / 1e6:.2f}M"
    if num >= 1e3:
        return f"{num / 1e3:.2f}K"
    return f"{num:.2f}"


def main():
    print("=" * 80)
    print("ASIAN MARKET SYMBOLS - YAHOO FINANCE DATA AVAILABILITY TEST")
    print("=" * 80)
    print(f"Test Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()

    all_results = {}
    tradeable_symbols = []

    for market, symbols in ASIAN_SYMBOLS.items():
        print(f"\n{'=' * 60}")
        print(f"TESTING: {market}")
        print(f"{'=' * 60}")

        # Print market hours
        hours = MARKET_HOURS.get(market, {})
        if hours:
            print(
                f"  Market Hours (Local): {hours.get('local_open', 'N/A')} - {hours.get('local_close', 'N/A')} {hours.get('timezone', '')}"
            )
            print(
                f"  Market Hours (ET):    {hours.get('et_open', 'N/A')} - {hours.get('et_close', 'N/A')}"
            )
            if hours.get("lunch_break"):
                print(f"  Lunch Break:          {hours['lunch_break']}")
        print()

        market_results = []
        for symbol, name in symbols:
            print(f"  Testing {symbol} ({name})...", end=" ", flush=True)
            result = fetch_symbol_data(symbol, name)
            market_results.append(result)

            if result["available"]:
                print(
                    f"OK - Price: {result['current_price']:.2f} {result.get('currency', '')}"
                )
                if result["working_intervals"]:
                    tradeable_symbols.append(
                        {
                            "market": market,
                            "symbol": symbol,
                            "name": name,
                            "price": result["current_price"],
                            "currency": result.get("currency"),
                            "volume": result.get("volume"),
                            "intervals": result["working_intervals"],
                            "history_days": result["history_days"],
                        }
                    )
            else:
                print("FAILED")

            time.sleep(0.5)  # Avoid rate limiting

        all_results[market] = market_results

    # Print Summary
    print("\n" + "=" * 80)
    print("SUMMARY: DATA AVAILABILITY")
    print("=" * 80)

    for market, results in all_results.items():
        available = sum(1 for r in results if r["available"])
        print(f"\n{market}: {available}/{len(results)} symbols available")
        print("-" * 50)

        for r in results:
            status = "OK" if r["available"] else "FAIL"
            price_str = (
                f"{r['current_price']:.2f} {r.get('currency', '')}"
                if r["current_price"]
                else "N/A"
            )
            vol_str = format_number(r.get("volume"))
            intervals_str = (
                ", ".join(r["working_intervals"][:3])
                if r["working_intervals"]
                else "None"
            )

            print(
                f"  [{status}] {r['symbol']:15} {r['name']:20} | Price: {price_str:15} | Vol: {vol_str:10} | Intervals: {intervals_str}"
            )

    # Print Tradeable Symbols
    print("\n" + "=" * 80)
    print("TRADEABLE SYMBOLS (with working intervals)")
    print("=" * 80)

    if tradeable_symbols:
        print(f"\nFound {len(tradeable_symbols)} tradeable symbols:\n")

        for s in tradeable_symbols:
            print(f"  {s['symbol']:15} ({s['name']:20}) - {s['market']}")
            print(
                f"    Price: {s['price']:.2f} {s.get('currency', '')} | Volume: {format_number(s['volume'])} | History: {s['history_days']} days"
            )
            print(f"    Working Intervals: {', '.join(s['intervals'])}")
            print()
    else:
        print("\nNo tradeable symbols found with working intervals.")

    # Print Market Hours Summary
    print("\n" + "=" * 80)
    print("MARKET HOURS SUMMARY (in Eastern Time)")
    print("=" * 80)
    print()
    print(f"{'Market':<20} {'Local Hours':<20} {'ET Hours':<25} {'Notes'}")
    print("-" * 90)

    for market, hours in MARKET_HOURS.items():
        local = f"{hours.get('local_open', 'N/A')} - {hours.get('local_close', 'N/A')} {hours.get('timezone', '')}"
        et = f"{hours.get('et_open', 'N/A')} - {hours.get('et_close', 'N/A')}"
        notes = hours.get("lunch_break", hours.get("note", ""))
        print(f"{market:<20} {local:<20} {et:<25} {notes}")

    # Recommendations
    print("\n" + "=" * 80)
    print("RECOMMENDATIONS FOR TRADING BOT")
    print("=" * 80)
    print("""
1. JAPAN (.T):
   - Best interval: 1h or 1d (5m/15m have limited history)
   - Trade during: 19:00-01:00 ET (previous day to current day)
   - Note: Has lunch break 21:30-22:30 ET

2. HONG KONG (.HK):
   - Best interval: 1h or 1d
   - Trade during: 20:30-03:00 ET
   - Note: Has lunch break 23:00-00:00 ET

3. AUSTRALIA (.AX):
   - Best interval: 1h or 1d
   - Trade during: 18:00-00:00 ET (previous day to midnight)
   - Note: DST affects hours by 1 hour

4. SOUTH KOREA (.KS):
   - Best interval: 1h or 1d
   - Trade during: 19:00-01:30 ET
   - Note: No lunch break

5. SINGAPORE (.SI):
   - Best interval: 1h or 1d
   - Trade during: 20:00-04:00 ET
   - Note: Continuous trading

6. INDIA (.NS):
   - Best interval: 1h or 1d
   - Trade during: 22:45-05:00 ET
   - Note: IST offset is 10.5 hours (has 30-min offset)

INTERVAL NOTES:
- 5m/15m: Limited to ~7 days history for most Asian markets
- 1h: Good balance of granularity and history (~60 days)
- 4h: Must be resampled from 1h data
- 1d: Best for swing trading (90+ days history)
""")

    return tradeable_symbols


if __name__ == "__main__":
    results = main()
