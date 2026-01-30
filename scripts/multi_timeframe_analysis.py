#!/usr/bin/env python3
"""
Multi-Timeframe Analysis Script
===============================
Analyze signals across multiple timeframes to identify confluence.

Usage:
    python scripts/multi_timeframe_analysis.py                    # Analyze all symbols
    python scripts/multi_timeframe_analysis.py --symbols AAPL TSLA  # Specific symbols
    python scripts/multi_timeframe_analysis.py --crypto           # Crypto only
    python scripts/multi_timeframe_analysis.py --stocks           # Stocks only
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

# Configuration
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
FINDINGS_DIR = Path(__file__).resolve().parent.parent / "findings"

TIMEFRAMES = ["5m", "15m", "1h", "4h"]
TIMEFRAME_INTERVALS = {
    "5m": "5m",
    "15m": "15m",
    "1h": "60m",
    "4h": "1d",  # 4h not directly available in yfinance, use 1d as proxy
}

# Default symbols to analyze
DEFAULT_STOCKS = ["AAPL", "TSLA", "NVDA", "AMD", "META", "GOOGL", "MSFT", "AMZN"]
DEFAULT_CRYPTO = ["BTC-USD", "ETH-USD", "SOL-USD"]


def load_watchlist() -> List[str]:
    """Load validated watchlist."""
    watchlist_file = DATA_DIR / "validated_watchlist.json"
    if not watchlist_file.exists():
        return DEFAULT_STOCKS + DEFAULT_CRYPTO

    with open(watchlist_file) as f:
        data = json.load(f)
        # Handle different watchlist formats
        symbols = []
        for key in [
            "validated",
            "validated_4h",
            "validated_europe_4h",
            "validated_asia_1h",
        ]:
            if key in data:
                symbols.extend(data[key])
        return symbols if symbols else DEFAULT_STOCKS + DEFAULT_CRYPTO


def is_crypto(symbol: str) -> bool:
    """Check if symbol is cryptocurrency."""
    return symbol.endswith("-USD")


def fetch_data(
    symbol: str, interval: str, period: str = "5d"
) -> Optional["pd.DataFrame"]:
    """Fetch OHLCV data for a symbol."""
    try:
        import yfinance as yf

        ticker = yf.Ticker(symbol)
        df = ticker.history(period=period, interval=interval)
        if df.empty:
            return None
        return df
    except Exception as e:
        print(f"    Error fetching {symbol} ({interval}): {e}")
        return None


def calculate_signal(df: "pd.DataFrame") -> Dict:
    """Calculate simplified signal from OHLCV data."""
    if df is None or len(df) < 20:
        return {"direction": "NEUTRAL", "score": 0, "reason": "Insufficient data"}

    try:
        close = df["Close"].values
        high = df["High"].values
        low = df["Low"].values

        # Calculate indicators
        # 1. Price vs SMA20
        sma20 = close[-20:].mean() if len(close) >= 20 else close.mean()
        price_vs_sma = (close[-1] - sma20) / sma20 * 100

        # 2. RSI (simplified)
        changes = [close[i] - close[i - 1] for i in range(1, len(close))]
        gains = [c if c > 0 else 0 for c in changes[-14:]]
        losses = [-c if c < 0 else 0 for c in changes[-14:]]
        avg_gain = sum(gains) / 14 if gains else 0
        avg_loss = sum(losses) / 14 if losses else 0
        rs = avg_gain / avg_loss if avg_loss > 0 else 100
        rsi = 100 - (100 / (1 + rs))

        # 3. Momentum (5-bar)
        momentum = (close[-1] - close[-6]) / close[-6] * 100 if len(close) >= 6 else 0

        # 4. Trend (higher highs, higher lows for last 5 bars)
        higher_highs = sum(1 for i in range(-5, -1) if high[i] > high[i - 1])
        higher_lows = sum(1 for i in range(-5, -1) if low[i] > low[i - 1])
        uptrend_score = (higher_highs + higher_lows) / 8  # 0 to 1

        lower_highs = sum(1 for i in range(-5, -1) if high[i] < high[i - 1])
        lower_lows = sum(1 for i in range(-5, -1) if low[i] < low[i - 1])
        downtrend_score = (lower_highs + lower_lows) / 8  # 0 to 1

        # Combine into score
        score = 0

        # Price vs SMA contribution (-30 to +30)
        score += max(-30, min(30, price_vs_sma * 5))

        # RSI contribution (-20 to +20)
        if rsi > 70:
            score -= (rsi - 70) * 0.5  # Overbought = bearish
        elif rsi < 30:
            score += (30 - rsi) * 0.5  # Oversold = bullish
        else:
            score += (rsi - 50) * 0.4

        # Momentum contribution (-25 to +25)
        score += max(-25, min(25, momentum * 5))

        # Trend contribution (-25 to +25)
        score += uptrend_score * 25 - downtrend_score * 25

        # Determine direction
        if score > 15:
            direction = "LONG"
        elif score < -15:
            direction = "SHORT"
        else:
            direction = "NEUTRAL"

        return {
            "direction": direction,
            "score": round(score, 1),
            "rsi": round(rsi, 1),
            "momentum": round(momentum, 2),
            "price_vs_sma": round(price_vs_sma, 2),
            "trend": "UP"
            if uptrend_score > downtrend_score
            else "DOWN"
            if downtrend_score > uptrend_score
            else "FLAT",
        }

    except Exception as e:
        return {"direction": "NEUTRAL", "score": 0, "reason": str(e)}


def analyze_symbol(symbol: str, timeframes: List[str] = None) -> Dict:
    """Analyze a symbol across multiple timeframes."""
    if timeframes is None:
        timeframes = TIMEFRAMES

    print(f"  Analyzing {symbol}...")
    results = {
        "symbol": symbol,
        "timeframes": {},
        "confluence": None,
        "confluence_strength": 0,
    }

    directions = []

    for tf in timeframes:
        interval = TIMEFRAME_INTERVALS.get(tf, tf)
        period = "1mo" if tf in ["1h", "4h"] else "5d"

        df = fetch_data(symbol, interval, period)
        signal = calculate_signal(df)
        results["timeframes"][tf] = signal

        if signal["direction"] != "NEUTRAL":
            directions.append(signal["direction"])

    # Calculate confluence
    if directions:
        long_count = directions.count("LONG")
        short_count = directions.count("SHORT")

        if long_count == len(directions):
            results["confluence"] = "STRONG_LONG"
            results["confluence_strength"] = long_count
        elif short_count == len(directions):
            results["confluence"] = "STRONG_SHORT"
            results["confluence_strength"] = short_count
        elif long_count > short_count:
            results["confluence"] = "MIXED_LONG"
            results["confluence_strength"] = long_count - short_count
        elif short_count > long_count:
            results["confluence"] = "MIXED_SHORT"
            results["confluence_strength"] = short_count - long_count
        else:
            results["confluence"] = "NEUTRAL"
            results["confluence_strength"] = 0
    else:
        results["confluence"] = "NO_SIGNAL"
        results["confluence_strength"] = 0

    return results


def generate_report(analyses: List[Dict]) -> str:
    """Generate markdown report."""
    now = datetime.now()

    # Calculate statistics
    strong_long = [a for a in analyses if a["confluence"] == "STRONG_LONG"]
    strong_short = [a for a in analyses if a["confluence"] == "STRONG_SHORT"]
    mixed_long = [a for a in analyses if a["confluence"] == "MIXED_LONG"]
    mixed_short = [a for a in analyses if a["confluence"] == "MIXED_SHORT"]
    neutral = [a for a in analyses if a["confluence"] in ["NEUTRAL", "NO_SIGNAL"]]

    report = f"""# Multi-Timeframe Analysis Report

**Generated:** {now.strftime('%Y-%m-%d %H:%M:%S')}

---

## Summary

| Category | Count | Symbols |
|----------|-------|---------|
| Strong Long (all TFs aligned) | {len(strong_long)} | {', '.join([a['symbol'] for a in strong_long][:5])} |
| Strong Short (all TFs aligned) | {len(strong_short)} | {', '.join([a['symbol'] for a in strong_short][:5])} |
| Mixed Long (majority long) | {len(mixed_long)} | {', '.join([a['symbol'] for a in mixed_long][:5])} |
| Mixed Short (majority short) | {len(mixed_short)} | {', '.join([a['symbol'] for a in mixed_short][:5])} |
| Neutral/No Signal | {len(neutral)} | {', '.join([a['symbol'] for a in neutral][:5])} |

---

## High Confluence Signals

These symbols have all timeframes aligned in the same direction.

"""

    # Strong long section
    if strong_long:
        report += "### Strong Long (All Timeframes Bullish)\n\n"
        report += "| Symbol | 5m | 15m | 1h | 4h | Avg Score |\n"
        report += "|--------|----|----|----|----|----------|\n"

        for a in sorted(
            strong_long,
            key=lambda x: sum(
                x["timeframes"].get(tf, {}).get("score", 0) for tf in TIMEFRAMES
            ),
            reverse=True,
        ):
            scores = [a["timeframes"].get(tf, {}).get("score", 0) for tf in TIMEFRAMES]
            avg_score = sum(scores) / len(scores) if scores else 0

            row = f"| {a['symbol']} |"
            for tf in TIMEFRAMES:
                sig = a["timeframes"].get(tf, {})
                score = sig.get("score", 0)
                row += f" +{score:.0f} |" if score > 0 else f" {score:.0f} |"
            row += f" **{avg_score:+.1f}** |\n"
            report += row

        report += "\n"

    # Strong short section
    if strong_short:
        report += "### Strong Short (All Timeframes Bearish)\n\n"
        report += "| Symbol | 5m | 15m | 1h | 4h | Avg Score |\n"
        report += "|--------|----|----|----|----|----------|\n"

        for a in sorted(
            strong_short,
            key=lambda x: sum(
                x["timeframes"].get(tf, {}).get("score", 0) for tf in TIMEFRAMES
            ),
        ):
            scores = [a["timeframes"].get(tf, {}).get("score", 0) for tf in TIMEFRAMES]
            avg_score = sum(scores) / len(scores) if scores else 0

            row = f"| {a['symbol']} |"
            for tf in TIMEFRAMES:
                sig = a["timeframes"].get(tf, {})
                score = sig.get("score", 0)
                row += f" {score:.0f} |"
            row += f" **{avg_score:+.1f}** |\n"
            report += row

        report += "\n"

    # Detailed breakdown
    report += """---

## All Symbols Detail

| Symbol | Confluence | 5m | 15m | 1h | 4h | Notes |
|--------|------------|----|----|----|----|-------|
"""

    for a in sorted(analyses, key=lambda x: x["confluence_strength"], reverse=True):
        conf = a["confluence"]
        conf_str = {
            "STRONG_LONG": "⬆️⬆️⬆️",
            "STRONG_SHORT": "⬇️⬇️⬇️",
            "MIXED_LONG": "⬆️↔️",
            "MIXED_SHORT": "⬇️↔️",
            "NEUTRAL": "↔️",
            "NO_SIGNAL": "-",
        }.get(conf, conf)

        row = f"| {a['symbol']} | {conf_str} |"

        for tf in TIMEFRAMES:
            sig = a["timeframes"].get(tf, {})
            direction = sig.get("direction", "N/A")
            d_str = "⬆️" if direction == "LONG" else "⬇️" if direction == "SHORT" else "↔️"
            score = sig.get("score", 0)
            row += f" {d_str} {score:+.0f} |"

        # Notes based on RSI
        notes = []
        for tf in ["1h", "4h"]:
            sig = a["timeframes"].get(tf, {})
            rsi = sig.get("rsi", 50)
            if rsi and rsi > 70:
                notes.append(f"{tf} overbought")
            elif rsi and rsi < 30:
                notes.append(f"{tf} oversold")

        row += f" {', '.join(notes) or '-'} |\n"
        report += row

    report += """
---

## How to Use This Analysis

### Confluence Trading Rules

1. **Strong Confluence (4/4 timeframes aligned)**
   - High probability setup
   - Full position size allowed
   - Use tighter stops (signal well-supported)

2. **Mixed Confluence (3/4 or 2/4 aligned)**
   - Medium probability setup
   - Reduced position size (50-75%)
   - Wider stops (potential for correction)

3. **No Confluence (1/4 or 0/4)**
   - Low probability setup
   - Avoid entry or use minimal size
   - Wait for alignment

### Timeframe Interpretation

- **5m**: Entry timing, immediate momentum
- **15m**: Short-term trend confirmation
- **1h**: Intraday trend direction
- **4h**: Swing trade context, major trend

### Best Practices

- Enter when lower timeframes align with higher timeframes
- If 1h/4h are long but 5m is short → wait for 5m reversal to long
- If 5m/15m are long but 4h is short → take quick profits, expect pullback

"""

    return report


def main():
    parser = argparse.ArgumentParser(description="Multi-Timeframe Analysis")
    parser.add_argument("--symbols", nargs="+", help="Specific symbols to analyze")
    parser.add_argument("--crypto", action="store_true", help="Crypto only")
    parser.add_argument("--stocks", action="store_true", help="Stocks only")
    parser.add_argument("--limit", type=int, default=20, help="Max symbols to analyze")
    args = parser.parse_args()

    print("=" * 60)
    print("MULTI-TIMEFRAME ANALYSIS")
    print("=" * 60)
    print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Timeframes: {', '.join(TIMEFRAMES)}")

    # Determine symbols to analyze
    if args.symbols:
        symbols = args.symbols
    else:
        all_symbols = load_watchlist()

        if args.crypto:
            symbols = [s for s in all_symbols if is_crypto(s)]
        elif args.stocks:
            symbols = [s for s in all_symbols if not is_crypto(s)]
        else:
            symbols = all_symbols

    symbols = symbols[: args.limit]
    print(f"\nAnalyzing {len(symbols)} symbols...")

    # Analyze each symbol
    analyses = []
    for symbol in symbols:
        try:
            result = analyze_symbol(symbol)
            analyses.append(result)
        except Exception as e:
            print(f"    Error analyzing {symbol}: {e}")

    # Generate report
    print("\nGenerating report...")
    report = generate_report(analyses)

    # Save report
    FINDINGS_DIR.mkdir(parents=True, exist_ok=True)
    output_file = FINDINGS_DIR / "MULTI_TIMEFRAME.md"
    with open(output_file, "w", encoding="utf-8") as f:
        f.write(report)

    print(f"\nReport saved to: {output_file}")

    # Print summary
    print("\n" + "=" * 60)
    print("ANALYSIS SUMMARY")
    print("=" * 60)

    strong_long = [a for a in analyses if a["confluence"] == "STRONG_LONG"]
    strong_short = [a for a in analyses if a["confluence"] == "STRONG_SHORT"]

    print(f"  Total symbols analyzed: {len(analyses)}")
    print(f"  Strong Long confluence: {len(strong_long)}")
    print(f"  Strong Short confluence: {len(strong_short)}")

    if strong_long:
        print(f"\n  STRONG LONG: {', '.join([a['symbol'] for a in strong_long])}")
    if strong_short:
        print(f"  STRONG SHORT: {', '.join([a['symbol'] for a in strong_short])}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
