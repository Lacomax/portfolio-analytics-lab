#!/usr/bin/env python3
"""
Comprehensive validation for batch 05.
Validates symbols from wf_batch_05.txt and saves results to comprehensive_batch_05.json.

Criteria (same as batch 01):
- Fetch 1 month of data for each symbol
- Check for: sufficient data, volume, volatility, data quality
- Pass/Fail/Warn status based on metrics
"""

import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import json
import time
from pathlib import Path

# Read batch 05 symbols
batch_file = Path(__file__).parent / "data" / "validation_results" / "wf_batch_05.txt"
with open(batch_file) as f:
    symbols = [line.strip() for line in f if line.strip()]

results = {
    "passed": [],
    "failed": [],
    "total": len(symbols),
    "passed_count": 0,
    "failed_count": 0,
    "details": {},
    "timestamp": datetime.now().isoformat()
}

end_date = datetime.now()
start_date = end_date - timedelta(days=30)

print(f'Comprehensive Validation for Batch 05')
print(f'=====================================')
print(f'Validating {len(symbols)} symbols (1 month lookback)...\n')

for i, symbol in enumerate(symbols, 1):
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(start=start_date, end=end_date, interval='1d')

        if df.empty or len(df) < 5:  # At least 5 trading days
            results["failed"].append(symbol)
            results["details"][symbol] = {
                'status': 'FAIL',
                'reason': 'Insufficient data',
                'bars': len(df)
            }
            print(f'{i:3d}. {symbol:6s} FAIL - No data')
            continue

        # Calculate basic metrics
        bars = len(df)
        avg_volume = df['Volume'].mean()
        avg_range = ((df['High'] - df['Low']) / df['Close']).mean() * 100
        last_price = df['Close'].iloc[-1]

        # Volatility (std of returns)
        returns = df['Close'].pct_change().dropna()
        volatility = returns.std() * np.sqrt(252) * 100  # Annualized

        # Pass criteria: good volume (> 100K) OR reasonable range (> 0.5%) and data available
        passed = False
        reason = 'OK'

        if len(df) < 5:
            reason = 'Insufficient data'
        elif avg_volume < 50000:
            reason = 'Very low volume'
        elif avg_range < 0.3:
            reason = 'Very low volatility'
        else:
            passed = True
            reason = 'Pass'

        if passed:
            results["passed"].append(symbol)
        else:
            results["failed"].append(symbol)

        results["details"][symbol] = {
            'status': 'PASS' if passed else 'FAIL',
            'reason': reason,
            'bars': bars,
            'avg_volume': int(avg_volume),
            'avg_range_pct': round(avg_range, 2),
            'volatility_pct': round(volatility, 2),
            'last_price': round(last_price, 2)
        }

        status_str = "PASS" if passed else "FAIL"
        print(f'{i:3d}. {symbol:6s} {status_str:4s} - Vol:{avg_volume/1e6:5.1f}M Range:{avg_range:4.2f}% Vola:{volatility:5.1f}%')

        time.sleep(0.05)  # Rate limiting

    except Exception as e:
        results["failed"].append(symbol)
        results["details"][symbol] = {
            'status': 'FAIL',
            'reason': str(e)[:100],
            'error': True
        }
        print(f'{i:3d}. {symbol:6s} FAIL - {str(e)[:50]}')

# Calculate counts and pass rate
results["passed_count"] = len(results["passed"])
results["failed_count"] = len(results["failed"])
results["pass_rate"] = results["passed_count"] / results["total"] if results["total"] > 0 else 0

# Save results
output_file = Path(__file__).parent / "comprehensive_batch_05.json"
with open(output_file, 'w') as f:
    json.dump(results, f, indent=2)

print(f'\n=====================================')
print(f'Summary:')
print(f'  Total:     {results["total"]}')
print(f'  Passed:    {results["passed_count"]} ({results["pass_rate"]*100:.1f}%)')
print(f'  Failed:    {results["failed_count"]} ({(1-results["pass_rate"])*100:.1f}%)')
print(f'\nResults saved to: {output_file}')
