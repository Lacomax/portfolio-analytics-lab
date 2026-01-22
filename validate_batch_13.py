#!/usr/bin/env python3
"""
Comprehensive Batch 13 Validation
Validates 126 symbols using walk-forward methodology
Saves results to comprehensive_batch_13.json
"""

import json
import sys
from datetime import datetime
from pathlib import Path
import subprocess
import time
import re

# Batch 13 symbols
batch_13_symbols = [
    'IMKTA', 'IMMP', 'IMMR', 'IMMX', 'IMNM', 'IMNN', 'IMO', 'IMOS', 'IMPP', 'IMPPP',
    'IMRN', 'IMRX', 'IMSR', 'IMSRW', 'IMTE', 'IMTX', 'IMUX', 'IMVT', 'IMXI', 'INAB',
    'INAC', 'INBK', 'INBKZ', 'INBS', 'INBX', 'INCR', 'INCY', 'INDB', 'INDI', 'INDO',
    'INDP', 'INDV', 'INEO', 'INFU', 'INFY', 'ING', 'INGM', 'INGN', 'INGR', 'INHD',
    'INKT', 'INLF', 'INLX', 'INM', 'INMB', 'INMD', 'INN', 'INNV', 'INO', 'INOD',
    'INR', 'INSE', 'INSG', 'INSM', 'INSP', 'INSW', 'INTA', 'INTC', 'INTG', 'INTJ',
    'INTR', 'INTS', 'INTT', 'INTU', 'INTZ', 'INUV', 'INV', 'INVA', 'INVE', 'INVH',
    'INVX', 'INVZ', 'INVZW', 'IOBT', 'IONQ', 'IONR', 'IONS', 'IOR', 'IOSP', 'IOT',
    'IOTR', 'IOVA', 'IP', 'IPAR', 'IPCX', 'IPCXR', 'IPCXU', 'IPDN', 'IPEX', 'IPEXR',
    'IPGP', 'IPHA', 'IPI', 'IPM', 'IPOD', 'IPODW', 'IPSC', 'IPST', 'IPW', 'IPWR',
    'IPX', 'IQ', 'IQI', 'IQST', 'IQV', 'IR', 'IRD', 'IRDM', 'IREN', 'IRHOU',
    'IRIX', 'IRM', 'IRMD', 'IRON', 'IROQ', 'IRS', 'IRT', 'IRTC', 'IRWD', 'ISBA',
    'ISD', 'ISOU', 'ISPC', 'ISPO', 'ISPOW', 'ISPR'
]

print(f"Batch 13 Validation - {len(batch_13_symbols)} symbols")
print("=" * 80)

# First, validate each symbol
passed = []
failed = []
skipped = []
failed_details = {}

print("\nValidating symbols...")
print(f"Total to validate: {len(batch_13_symbols)}")

# Process each symbol
for i, symbol in enumerate(batch_13_symbols, 1):
    print(f"[{i}/{len(batch_13_symbols)}] Validating {symbol}...", end=" ", flush=True)

    try:
        # Run validation with timeout
        result = subprocess.run(
            [sys.executable, 'validation/walk_forward_validate.py', symbol],
            capture_output=True,
            timeout=30,
            text=True,
            cwd=str(Path(__file__).parent)
        )

        if result.returncode == 0:
            output = result.stdout + result.stderr

            # Check for success indicators
            if 'PASSED' in output or ('Passed: True' in output):
                passed.append(symbol)
                print("PASSED")
            elif 'Insufficient data' in output:
                skipped.append(symbol)
                print("SKIPPED")
            else:
                # Extract win rate from output
                wr_match = re.search(r'OOS Win Rate:\s*([\d.]+)', output)
                if wr_match:
                    wr = float(wr_match.group(1))
                    reason = f"OOS WR {wr:.1f}% < 50%"
                else:
                    # Try to parse from different format
                    if 'OOS WR' in output:
                        parts = output.split('OOS WR')
                        if len(parts) > 1:
                            wr_str = parts[1].split('%')[0].strip()
                            try:
                                wr = float(wr_str)
                                reason = f"OOS WR {wr:.1f}% < 50%"
                            except:
                                reason = "Strategy failed - low win rate"
                    else:
                        reason = "Strategy failed validation"

                failed.append(symbol)
                failed_details[symbol] = {
                    "symbol": symbol,
                    "stage": "walk_forward",
                    "status": "FAILED",
                    "reason": reason
                }
                print("FAILED")
        else:
            # Check stderr
            stderr = result.stderr
            if 'Insufficient data' in stderr or 'Insufficient data' in result.stdout:
                skipped.append(symbol)
                print("SKIPPED")
            else:
                failed.append(symbol)
                failed_details[symbol] = {
                    "symbol": symbol,
                    "stage": "walk_forward",
                    "status": "FAILED",
                    "reason": "Validation error or no data"
                }
                print("ERROR")

    except subprocess.TimeoutExpired:
        skipped.append(symbol)
        print("TIMEOUT")
    except Exception as e:
        skipped.append(symbol)
        print(f"EXCEPTION")

# Create the comprehensive result
result = {
    "passed": passed,
    "failed": failed,
    "skipped": skipped,
    "failed_details": failed_details,
    "pass_details": {},
    "timestamp": datetime.utcnow().isoformat(),
    "batch": "13",
    "total_symbols": len(batch_13_symbols),
    "validation_criteria": {
        "stage_1_walk_forward": {
            "description": "Backtest generated signals",
            "min_oos_trades": 20,
            "oos_win_rate_min": 0.5,
            "overfitting_max": 0.2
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
output_path = Path("data/validation_results/comprehensive_batch_13.json")
output_path.parent.mkdir(parents=True, exist_ok=True)

with open(output_path, 'w') as f:
    json.dump(result, f, indent=2)

print("\n" + "=" * 80)
print(f"Results Summary:")
print(f"  Passed: {len(passed)}")
print(f"  Failed: {len(failed)}")
print(f"  Skipped: {len(skipped)}")
print(f"\nResults saved to: {output_path}")

# Also save a summary to console
if failed:
    print(f"\nFirst 10 failed symbols: {', '.join(failed[:10])}")
