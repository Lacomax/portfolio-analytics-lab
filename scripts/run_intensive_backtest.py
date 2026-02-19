#!/usr/bin/env python3
"""
Intensive Backtest Runner
=========================
Runs all three intensive backtests sequentially:
1. V4 Parity Backtest (~30 min)
2. CPCV Full Sweep (~2-4 hours)
3. Historical Validation (~15 min)

Usage:
    python scripts/run_intensive_backtest.py              # Run all
    python scripts/run_intensive_backtest.py --quick      # Quick mode (reduced grids)
    python scripts/run_intensive_backtest.py --workers 16 # Set worker count

Leverages:
    - 16 CPU cores (Ryzen 9)
    - CuPy GPU acceleration (if available)
"""

import argparse
import logging
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

# Setup
ROOT = Path(__file__).resolve().parent.parent
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("intensive_bt")


def run_command(cmd: list, description: str, timeout_minutes: int = 300) -> tuple:
    """Run a command and capture output."""
    log.info(f"Starting: {description}")
    start = time.time()

    try:
        result = subprocess.run(
            cmd,
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=timeout_minutes * 60,
        )
        elapsed = time.time() - start
        success = result.returncode == 0

        if success:
            log.info(f"[OK] {description} completed in {elapsed/60:.1f} minutes")
        else:
            log.error(f"[FAIL] {description} failed after {elapsed/60:.1f} minutes")
            log.error(f"Error: {result.stderr[-500:]}")

        return success, elapsed, result.stdout, result.stderr
    except subprocess.TimeoutExpired:
        log.error(f"[TIMEOUT] {description} timed out after {timeout_minutes} minutes")
        return False, timeout_minutes * 60, "", "Timeout"
    except Exception as e:
        log.error(f"[FAIL] {description} exception: {e}")
        return False, 0, "", str(e)


def main():
    parser = argparse.ArgumentParser(description="Intensive Backtest Runner")
    parser.add_argument(
        "--quick", action="store_true", help="Quick mode (reduced grids)"
    )
    parser.add_argument("--workers", type=int, default=16, help="Parallel workers")
    parser.add_argument("--skip-cpcv", action="store_true", help="Skip CPCV (longest)")
    parser.add_argument(
        "--only", choices=["parity", "cpcv", "historical"], help="Run only one"
    )
    args = parser.parse_args()

    start_time = time.time()
    results = {}

    print("\n" + "=" * 70)
    print("  INTENSIVE BACKTEST SUITE")
    print("=" * 70)
    print(f"  Workers: {args.workers} cores")
    print(f"  Mode: {'Quick' if args.quick else 'Full'}")
    print(f"  Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 70 + "\n")

    # =========================================================================
    # 1. V4 Parity Backtest
    # =========================================================================
    if args.only is None or args.only == "parity":
        log.info("\n" + "=" * 50)
        log.info("[1/3] V4 PARITY BACKTEST")
        log.info("=" * 50)

        months = 3 if args.quick else 6
        cmd = [
            sys.executable,
            str(ROOT / "backtests" / "backtest_v4_parity.py"),
            f"--months={months}",
            f"--workers={args.workers}",
            "--gpu",
        ]

        success, elapsed, stdout, stderr = run_command(
            cmd, "V4 Parity Backtest", timeout_minutes=60
        )
        results["v4_parity"] = {"success": success, "elapsed": elapsed}

        # Print summary from output
        if stdout:
            lines = stdout.split("\n")
            for line in lines:
                if (
                    "CONSERVATIVE" in line
                    or "HYBRID" in line
                    or "SMART" in line
                    or "CARVER" in line
                ):
                    print(line)
                if "Equity:" in line or "Win Rate:" in line or "Sharpe:" in line:
                    print(line)

    # =========================================================================
    # 2. CPCV Full Sweep
    # =========================================================================
    if (args.only is None or args.only == "cpcv") and not args.skip_cpcv:
        log.info("\n" + "=" * 50)
        log.info("[2/3] CPCV PARAMETER OPTIMIZATION")
        log.info("=" * 50)

        cpcv_args = [
            sys.executable,
            str(ROOT / "backtests" / "cpcv_parameter_optimizer.py"),
            f"--workers={args.workers}",
        ]
        if args.quick:
            cpcv_args.append("--quick")

        # CPCV can take 2-4 hours
        timeout = 120 if args.quick else 300
        success, elapsed, stdout, stderr = run_command(
            cpcv_args, "CPCV Parameter Optimization", timeout_minutes=timeout
        )
        results["cpcv"] = {"success": success, "elapsed": elapsed}

        # Print top results
        if stdout:
            lines = stdout.split("\n")
            in_results = False
            for line in lines:
                if "TOP" in line or "RANK" in line:
                    in_results = True
                if in_results:
                    print(line)
                if in_results and line.strip() == "":
                    break

    # =========================================================================
    # 3. Historical Validation
    # =========================================================================
    if args.only is None or args.only == "historical":
        log.info("\n" + "=" * 50)
        log.info("[3/3] HISTORICAL VALIDATION")
        log.info("=" * 50)

        # Use production backtest v2
        cmd = [
            sys.executable,
            str(ROOT / "backtests" / "backtest_production_v2.py"),
        ]

        success, elapsed, stdout, stderr = run_command(
            cmd, "Historical Validation", timeout_minutes=30
        )
        results["historical"] = {"success": success, "elapsed": elapsed}

        if stdout:
            lines = stdout.split("\n")
            for line in lines:
                if "Total P&L" in line or "Win Rate" in line or "Sharpe" in line:
                    print(line)

    # =========================================================================
    # Summary
    # =========================================================================
    total_time = time.time() - start_time

    print("\n" + "=" * 70)
    print("  INTENSIVE BACKTEST SUMMARY")
    print("=" * 70)

    for name, res in results.items():
        status = "[OK]" if res["success"] else "[FAIL]"
        print(f"  {status} {name}: {res['elapsed']/60:.1f} minutes")

    print(f"\n  Total time: {total_time/60:.1f} minutes ({total_time/3600:.2f} hours)")
    print("=" * 70 + "\n")

    # Save summary
    summary_file = ROOT / "data" / "intensive_backtest_summary.json"
    import json

    with open(summary_file, "w") as f:
        json.dump(
            {
                "timestamp": datetime.now().isoformat(),
                "mode": "quick" if args.quick else "full",
                "workers": args.workers,
                "total_time_minutes": total_time / 60,
                "results": results,
            },
            f,
            indent=2,
        )

    log.info(f"Summary saved to {summary_file}")


if __name__ == "__main__":
    main()
