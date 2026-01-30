#!/usr/bin/env python3
"""
Comprehensive Validation for Batch 03 (126 symbols)
=====================================================
Validates wf_batch_03.txt symbols with technical indicator scoring.

Usage:
    python scripts/comprehensive_validate_batch_03.py

Validation Criteria (PASS if):
  - Quality must be EXCELLENT or GOOD
  - Based on SMA, RSI, MACD technical indicators
"""

import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf


def load_symbols_from_file(file_path):
    """Load symbols from text file with numbered format."""
    symbols = []
    with open(file_path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                if "→" in line:
                    parts = line.split("→")
                    if len(parts) >= 2:
                        symbol = parts[1].strip()
                        if symbol:
                            symbols.append(symbol)
                else:
                    symbols.append(line)
    return symbols


def fetch_data_yahoo(symbol, period="60d", interval="5m"):
    """Fetch data from Yahoo Finance."""
    try:
        df = yf.download(
            symbol, period=period, interval=interval, progress=False, timeout=10
        )
        return df if df is not None and len(df) > 0 else None
    except Exception:
        return None


def calculate_rsi(prices, period=14):
    """Calculate RSI."""
    deltas = np.diff(prices)
    seed = deltas[: period + 1]
    up = seed[seed >= 0].sum() / period
    down = -seed[seed < 0].sum() / period
    rs = up / down if down != 0 else 0
    rsi = np.zeros_like(prices)
    rsi[:period] = 100.0 - 100.0 / (1.0 + rs)

    for i in range(period, len(prices)):
        delta = deltas[i - 1]
        if delta > 0:
            upval = delta
            downval = 0.0
        else:
            upval = 0.0
            downval = -delta

        up = (up * (period - 1) + upval) / period
        down = (down * (period - 1) + downval) / period
        rs = up / down if down != 0 else 0
        rsi[i] = 100.0 - 100.0 / (1.0 + rs)

    return rsi


def calculate_macd(prices, fast=12, slow=26, signal=9):
    """Calculate MACD."""
    ema_fast = prices.ewm(span=fast).mean()
    ema_slow = prices.ewm(span=slow).mean()
    macd_line = ema_fast - ema_slow
    macd_signal = macd_line.ewm(span=signal).mean()
    return macd_line, macd_signal


def calculate_basic_signal(df, symbol):
    """Calculate a basic signal without UnifiedScorer."""
    try:
        if df is None or len(df) < 100:
            return None

        # Calculate simple technical indicators
        df["SMA20"] = df["Close"].rolling(20).mean()
        df["SMA50"] = df["Close"].rolling(50).mean()
        df["RSI"] = calculate_rsi(df["Close"].values, 14)
        df["MACD"], df["MACD_signal"] = calculate_macd(df["Close"])

        # Get latest values
        latest_close = df["Close"].iloc[-1]
        latest_sma20 = df["SMA20"].iloc[-1]
        latest_sma50 = df["SMA50"].iloc[-1]
        latest_rsi = df["RSI"].iloc[-1]
        latest_macd = df["MACD"].iloc[-1]
        latest_macd_signal = df["MACD_signal"].iloc[-1]

        # Score calculation (simple)
        score = 0
        reasons = []

        # Trend score
        if latest_close > latest_sma20 > latest_sma50:
            score += 20
            reasons.append("Uptrend (price > SMA20 > SMA50)")
        elif latest_close < latest_sma20 < latest_sma50:
            score -= 20
            reasons.append("Downtrend (price < SMA20 < SMA50)")

        # RSI score
        if latest_rsi < 30:
            score += 15
            reasons.append("Oversold (RSI < 30)")
        elif latest_rsi > 70:
            score -= 15
            reasons.append("Overbought (RSI > 70)")

        # MACD score
        if not pd.isna(latest_macd) and not pd.isna(latest_macd_signal):
            if latest_macd > latest_macd_signal:
                score += 10
                reasons.append("MACD bullish crossover")
            else:
                score -= 10
                reasons.append("MACD bearish crossover")

        # Determine quality based on score
        if abs(score) >= 35:
            quality = "EXCELLENT"
        elif abs(score) >= 25:
            quality = "GOOD"
        elif abs(score) >= 15:
            quality = "FAIR"
        else:
            quality = "POOR"

        # Direction
        if score > 10:
            direction = "STRONG_LONG" if score >= 35 else "LONG"
        elif score < -10:
            direction = "STRONG_SHORT" if score <= -35 else "SHORT"
        else:
            direction = "NEUTRAL"

        return {
            "score": float(score),
            "quality": quality,
            "direction": direction,
            "reasons": reasons,
        }
    except Exception:
        return None


def validate_symbol(symbol):
    """Validate a single symbol."""
    try:
        # Fetch 5m data (60 days)
        df = fetch_data_yahoo(symbol, "60d", "5m")

        if df is None or len(df) < 100:
            return {
                "symbol": symbol,
                "passed": False,
                "quality": "POOR",
                "score": 0.0,
                "direction": "NEUTRAL",
                "asset_type": "stock",
                "interval": "5m",
                "reason": "Insufficient data",
            }

        # Generate signal
        signal = calculate_basic_signal(df, symbol)

        if signal is None:
            return {
                "symbol": symbol,
                "passed": False,
                "quality": "POOR",
                "score": 0.0,
                "direction": "NEUTRAL",
                "asset_type": "stock",
                "interval": "5m",
                "reason": "No signal generated",
            }

        # Extract data
        quality = signal["quality"]
        score = signal["score"]
        direction = signal["direction"]

        # Pass if EXCELLENT or GOOD
        passed = quality in ["EXCELLENT", "GOOD"]
        reason = None if passed else f"Quality: {quality}, Score: {score:.1f}"

        return {
            "symbol": symbol,
            "passed": passed,
            "score": score,
            "quality": quality,
            "direction": direction,
            "asset_type": "stock",
            "interval": "5m",
            "reason": reason,
        }

    except Exception as e:
        return {
            "symbol": symbol,
            "passed": False,
            "quality": "POOR",
            "score": 0.0,
            "direction": "NEUTRAL",
            "asset_type": "stock",
            "interval": "5m",
            "reason": f"Error: {str(e)[:50]}",
        }


def main():
    # Load symbols
    batch_file = Path("data/validation_results/wf_batch_03.txt")
    if not batch_file.exists():
        print(f"ERROR: {batch_file} not found")
        return

    symbols = load_symbols_from_file(str(batch_file))
    print(f"Loaded {len(symbols)} symbols")

    print(f"\n{'='*70}")
    print(f"  COMPREHENSIVE BATCH 03 VALIDATION ({len(symbols)} symbols)")
    print("  Criteria: Quality must be EXCELLENT or GOOD")
    print("  Scoring: Technical indicators (SMA, RSI, MACD)")
    print(f"{'='*70}\n")

    results = []
    passed_list = []
    failed_list = []
    passed_details = []

    for i, symbol in enumerate(symbols, 1):
        result = validate_symbol(symbol)
        results.append(result)

        if result["passed"]:
            passed_list.append(symbol)
            passed_details.append(result)
        else:
            failed_list.append(symbol)

        pct = (i / len(symbols)) * 100
        status = "PASS" if result["passed"] else "FAIL"
        print(
            f"[{i:3}/{len(symbols)}] {pct:5.1f}% | {status:4} | {symbol} | {result['quality']:10} | Score: {result['score']:7.1f}"
        )

        if i % 50 == 0:
            print(f"  Progress: {len(passed_list)} passed, {len(failed_list)} failed")

    # Create output
    output = {
        "batch": 3,
        "timestamp": datetime.now().isoformat(),
        "total": len(symbols),
        "passed": len(passed_list),
        "failed": len(failed_list),
        "pass_rate": (len(passed_list) / len(symbols) * 100) if len(symbols) > 0 else 0,
        "results": results,
        "passed_symbols": sorted(passed_list),
        "failed_symbols": sorted(failed_list),
        "passed_details": passed_details,
    }

    # Save
    output_file = Path("data/validation_results/comprehensive_batch_03.json")
    with open(output_file, "w") as f:
        json.dump(output, f, indent=2)

    print(f"\n{'='*70}")
    print("  VALIDATION COMPLETE")
    print(f"{'='*70}")
    print(f"Total:  {len(symbols)}")
    print(f"Passed: {len(passed_list)} ({len(passed_list)/len(symbols)*100:.1f}%)")
    print(f"Failed: {len(failed_list)} ({len(failed_list)/len(symbols)*100:.1f}%)")
    print(f"Results saved to: {output_file}")
    print(f"{'='*70}\n")


if __name__ == "__main__":
    main()
