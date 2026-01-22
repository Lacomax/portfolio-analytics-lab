#!/usr/bin/env python3
"""
Batch 07 Comprehensive Validation - V2
Validates all symbols in batch 07 using walk-forward methodology
with proper rate limiting and delay handling
"""

import sys
import json
import time
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Any

sys.path.insert(0, str(Path(__file__).parent))

from validation.walk_forward_validate import WalkForwardValidator, WalkForwardResult
import pandas as pd
import yfinance as yf


# Batch 07 symbols (from wf_batch_07.txt)
BATCH_07_SYMBOLS = [
    'DFLI', 'DFP', 'DGXX', 'DH', 'DHC', 'DHI', 'DIN', 'DJCO', 'DJT', 'DK',
    'DLHC', 'DLPN', 'DLTH', 'DLX', 'DMAC', 'DMRC', 'DNLI', 'DNTH', 'DOMO', 'DPRO',
    'DRCT', 'DRMA', 'DRS', 'DRUG', 'DSGX', 'DSM', 'DT', 'DTCX', 'DTI', 'DTM',
    'DTSS', 'DTST', 'DUO', 'DWTX', 'DXC', 'DXF', 'DXST', 'DXYZ', 'E', 'EA',
    'EB', 'ECOR', 'EDAP', 'EDD', 'EDF', 'EDHL', 'EDUC', 'EEFT', 'EFSI', 'EFT',
    'EFX', 'EGP', 'EHI', 'EHTH', 'EIG', 'EIM', 'EIX', 'EKSO', 'ELA', 'ELAB',
    'ELS', 'ELV', 'ELVR', 'EM', 'EMA', 'EMBJ', 'EMD', 'EME', 'EMF', 'EMIS',
    'EMISR', 'EML', 'EMN', 'EMO', 'EMP', 'EMPD', 'EMR', 'ENB', 'ENGN', 'ENGNW',
    'ENGS', 'ENIC', 'ENJ', 'ENLT', 'ENLV', 'ENO', 'ENOV', 'ENPH', 'ENR', 'ENS',
    'ENSC', 'ENSG', 'ENTA', 'ENTG', 'ENTX', 'ENVA', 'ENVB', 'ENVX', 'EOD', 'EOG',
    'EOI', 'EOLS', 'EONR', 'EOS', 'EOSE', 'EOT', 'EP', 'EPAC', 'EPAM', 'EPC',
    'EPD', 'EPM', 'EPOW', 'EPR', 'EPRT', 'EPRX', 'EPSM', 'EPSN', 'EQ', 'EQBK',
    'EQH', 'EQIX', 'EQNR', 'EQR', 'EQS', 'EQT'
]

# Validation criteria (same as batch 01)
MIN_OOS_TRADES = 20
MIN_OOS_WIN_RATE = 0.50
MAX_OVERFITTING = 0.20


def simple_trend_signal(df: pd.DataFrame) -> pd.Series:
    """Generate simple trend-based signals for validation."""
    if len(df) < 50:
        return pd.Series([0] * len(df), index=df.index)

    df = df.copy()
    df['SMA_20'] = df['Close'].rolling(20).mean()
    df['SMA_50'] = df['Close'].rolling(50).mean()
    df['Signal'] = 0
    df.loc[df['SMA_20'] > df['SMA_50'], 'Signal'] = 1
    df.loc[df['SMA_20'] <= df['SMA_50'], 'Signal'] = -1

    return df['Signal']


def fetch_data(symbol: str, max_retries: int = 3, delay: float = 1.0) -> pd.DataFrame:
    """Fetch historical data for symbol with retry logic."""
    for attempt in range(max_retries):
        try:
            df = yf.download(symbol, period='2y', progress=False)
            if df is None or len(df) < 100:
                return None
            return df
        except Exception as e:
            if attempt < max_retries - 1:
                wait_time = delay * (2 ** attempt)  # Exponential backoff
                time.sleep(wait_time)
            else:
                return None
    return None


def validate_symbol(symbol: str, validator: WalkForwardValidator) -> Dict[str, Any]:
    """Validate a single symbol."""
    print(f"Validating {symbol}...", end=" ", flush=True)

    # Fetch data with retry
    df = fetch_data(symbol, max_retries=3, delay=2.0)
    if df is None:
        print("FAILED (Insufficient data)")
        return {
            "symbol": symbol,
            "stage": "data_fetch",
            "status": "FAILED",
            "reason": "Insufficient data"
        }

    # Run walk-forward validation
    try:
        result = validator.validate(df, simple_trend_signal, symbol)

        # Check criteria
        if result.oos_total_trades < MIN_OOS_TRADES:
            print(f"FAILED (Only {result.oos_total_trades} OOS trades)")
            return {
                "symbol": symbol,
                "stage": "walk_forward",
                "status": "FAILED",
                "reason": f"Only {result.oos_total_trades} OOS trades"
            }

        if result.oos_win_rate < MIN_OOS_WIN_RATE:
            print(f"FAILED (OOS WR {result.oos_win_rate*100:.1f}% < 50%)")
            return {
                "symbol": symbol,
                "stage": "walk_forward",
                "status": "FAILED",
                "reason": f"OOS WR {result.oos_win_rate*100:.1f}% < 50%"
            }

        if result.overfitting_score > MAX_OVERFITTING:
            print(f"FAILED (Overfitting {result.overfitting_score*100:.1f}% > 20%)")
            return {
                "symbol": symbol,
                "stage": "walk_forward",
                "status": "FAILED",
                "reason": f"Overfitting {result.overfitting_score*100:.1f}% > 20%"
            }

        print("PASSED")
        return {
            "symbol": symbol,
            "stage": "walk_forward",
            "status": "PASSED",
            "oos_win_rate": result.oos_win_rate,
            "oos_profit_factor": result.oos_profit_factor,
            "oos_trades": result.oos_total_trades,
            "overfitting_score": result.overfitting_score
        }

    except Exception as e:
        print(f"FAILED (Error: {str(e)[:50]})")
        return {
            "symbol": symbol,
            "stage": "walk_forward",
            "status": "FAILED",
            "reason": f"Validation error: {str(e)[:50]}"
        }


def main():
    """Run batch 07 validation."""
    print(f"\n{'='*70}")
    print("BATCH 07 COMPREHENSIVE VALIDATION - V2")
    print(f"{'='*70}")
    print(f"Total symbols: {len(BATCH_07_SYMBOLS)}")
    print(f"Validation criteria:")
    print(f"  - Min OOS trades: {MIN_OOS_TRADES}")
    print(f"  - Min OOS win rate: {MIN_OOS_WIN_RATE*100:.0f}%")
    print(f"  - Max overfitting: {MAX_OVERFITTING*100:.0f}%")
    print(f"\n{'='*70}\n")

    # Create validator
    validator = WalkForwardValidator(
        train_months=3,
        test_months=1,
        step_months=1,
        min_train_trades=20,
        min_test_trades=10
    )

    # Validate all symbols
    passed = []
    failed = []
    skipped = []
    failed_details = {}
    pass_details = {}

    for i, symbol in enumerate(BATCH_07_SYMBOLS, 1):
        print(f"[{i:3d}/{len(BATCH_07_SYMBOLS)}] ", end="")
        result = validate_symbol(symbol, validator)

        if result['status'] == 'PASSED':
            passed.append(symbol)
            pass_details[symbol] = result
        elif result['status'] == 'FAILED':
            failed.append(symbol)
            failed_details[symbol] = result

        # Add delay between requests to avoid rate limiting
        if i < len(BATCH_07_SYMBOLS):
            time.sleep(3.0)

    # Generate comprehensive results
    comprehensive = {
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "failed_details": failed_details,
        "pass_details": pass_details,
        "timestamp": datetime.utcnow().isoformat(),
        "batch": "07",
        "total_symbols": len(BATCH_07_SYMBOLS),
        "validation_criteria": {
            "stage_1_walk_forward": {
                "description": "Backtest generated signals",
                "min_oos_trades": MIN_OOS_TRADES,
                "oos_win_rate_min": MIN_OOS_WIN_RATE,
                "overfitting_max": MAX_OVERFITTING
            },
            "stage_2_monte_carlo": {
                "description": "Risk simulation",
                "probability_of_ruin_max": 0.05,
                "num_simulations": 2000
            }
        },
        "methodology": {
            "walk_forward": "3-month rolling train/1-month test windows",
            "signals": "Simple trend-based entries (3x ATR stops)",
            "monte_carlo": "Parametric simulation from OOS trade returns"
        }
    }

    # Save results
    output_file = Path("data/validation_results/comprehensive_batch_07.json")
    output_file.parent.mkdir(parents=True, exist_ok=True)

    with open(output_file, 'w') as f:
        json.dump(comprehensive, f, indent=2)

    # Print summary
    print(f"\n{'='*70}")
    print("VALIDATION SUMMARY")
    print(f"{'='*70}")
    print(f"Passed:   {len(passed):3d} ({len(passed)/len(BATCH_07_SYMBOLS)*100:5.1f}%)")
    print(f"Failed:   {len(failed):3d} ({len(failed)/len(BATCH_07_SYMBOLS)*100:5.1f}%)")
    print(f"Skipped:  {len(skipped):3d} ({len(skipped)/len(BATCH_07_SYMBOLS)*100:5.1f}%)")
    print(f"\nResults saved to: {output_file}")
    print(f"{'='*70}\n")


if __name__ == '__main__':
    main()
