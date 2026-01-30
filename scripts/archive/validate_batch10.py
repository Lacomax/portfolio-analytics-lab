#!/usr/bin/env python3
"""
Quick validation script for batch 10 symbols.
Runs validation/walk_forward_validate.py on each symbol and aggregates results.
"""

import json
import subprocess
import sys
from pathlib import Path

# Batch 10 symbols
SYMBOLS = [
    # Australian stocks
    "CBA.AX",
    "BHP.AX",
    "RIO.AX",
    "NAB.AX",
    "WBC.AX",
    "ANZ.AX",
    "CSL.AX",
    "FMG.AX",
    "WDS.AX",
    "WOW.AX",
    # Canadian stocks
    "RY",
    "TD",
    "BNS",
    "BMO",
    "CM",
    "ENB",
    "CNQ",
    "SU",
    "TRP",
    "CNR",
    "CP",
    "MFC",
    "SLF",
    # Crypto
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",
    "AVAX-USD",
    "LINK-USD",
    "DOGE-USD",
    "LTC-USD",
    "BCH-USD",
    "XRP-USD",
    "ADA-USD",
    "SUI-USD",
]


def main():
    project_root = Path(__file__).parent.parent
    validator_script = project_root / "validation" / "walk_forward_validate.py"
    output_file = project_root / "data" / "validation_results" / "batch_10_results.json"

    results = {}
    failed = []

    print(f"Validating {len(SYMBOLS)} symbols from batch 10...")
    print("=" * 60)

    for i, symbol in enumerate(SYMBOLS, 1):
        print(f"\n[{i}/{len(SYMBOLS)}] Validating {symbol}...")

        try:
            # Run validator
            cmd = [sys.executable, str(validator_script), symbol]
            result = subprocess.run(
                cmd, cwd=str(project_root), capture_output=True, text=True, timeout=120
            )

            if result.returncode == 0:
                # Parse output for key metrics
                output = result.stdout

                # Extract metrics (look for patterns in output)
                validation_result = {
                    "symbol": symbol,
                    "status": "PASS",
                    "output": output[:500],  # First 500 chars
                }

                # Try to extract win rate
                if "Win Rate:" in output:
                    try:
                        wr_line = [
                            line for line in output.split("\n") if "Win Rate:" in line
                        ][0]
                        wr = wr_line.split(":")[1].strip().split()[0].rstrip("%")
                        validation_result["win_rate"] = float(wr)
                    except (ValueError, IndexError):
                        pass

                # Try to extract sharpe
                if "Sharpe:" in output:
                    try:
                        sharpe_line = [
                            line for line in output.split("\n") if "Sharpe:" in line
                        ][0]
                        sharpe = sharpe_line.split(":")[1].strip().split()[0]
                        validation_result["sharpe"] = float(sharpe)
                    except (ValueError, IndexError):
                        pass

                results[symbol] = validation_result
                print("  [OK] PASS")
                if "win_rate" in validation_result:
                    print(f"    Win Rate: {validation_result['win_rate']:.1f}%")

            else:
                print(f"  [X] FAIL (exit code {result.returncode})")
                failed.append(symbol)
                results[symbol] = {
                    "symbol": symbol,
                    "status": "FAIL",
                    "error": result.stderr[:500],
                }

        except subprocess.TimeoutExpired:
            print("  ✗ TIMEOUT")
            failed.append(symbol)
            results[symbol] = {
                "symbol": symbol,
                "status": "TIMEOUT",
                "error": "Validation timed out after 120 seconds",
            }
        except Exception as e:
            print(f"  ✗ ERROR: {e}")
            failed.append(symbol)
            results[symbol] = {"symbol": symbol, "status": "ERROR", "error": str(e)}

    # Save results
    output_file.parent.mkdir(parents=True, exist_ok=True)
    with open(output_file, "w") as f:
        json.dump(results, f, indent=2)

    # Print summary
    print("\n" + "=" * 60)
    print("BATCH 10 VALIDATION SUMMARY")
    print("=" * 60)
    print(f"Total symbols: {len(SYMBOLS)}")
    print(f"Passed: {len([r for r in results.values() if r['status'] == 'PASS'])}")
    print(f"Failed: {len(failed)}")

    if failed:
        print(f"\nFailed symbols: {', '.join(failed)}")

    print(f"\nResults saved to: {output_file}")

    # Quick stats by region
    aus_symbols = [s for s in SYMBOLS if s.endswith(".AX")]
    can_symbols = [
        s
        for s in SYMBOLS
        if s
        in [
            "RY",
            "TD",
            "BNS",
            "BMO",
            "CM",
            "ENB",
            "CNQ",
            "SU",
            "TRP",
            "CNR",
            "CP",
            "MFC",
            "SLF",
        ]
    ]
    crypto_symbols = [s for s in SYMBOLS if s.endswith("-USD")]

    print("\nBy region:")
    print(
        f"  Australian (10): {len([s for s in aus_symbols if results.get(s, {}).get('status') == 'PASS'])} passed"
    )
    print(
        f"  Canadian (13): {len([s for s in can_symbols if results.get(s, {}).get('status') == 'PASS'])} passed"
    )
    print(
        f"  Crypto (11): {len([s for s in crypto_symbols if results.get(s, {}).get('status') == 'PASS'])} passed"
    )


if __name__ == "__main__":
    main()
