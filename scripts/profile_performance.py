#!/usr/bin/env python3
"""
Performance Profiling Script
============================
Profile key components of the trading bot to identify bottlenecks.

Usage:
    python scripts/profile_performance.py              # Run all profiles
    python scripts/profile_performance.py --scorer     # Profile UnifiedScorer only
    python scripts/profile_performance.py --fetcher    # Profile HybridFetcher only
    python scripts/profile_performance.py --io         # Profile File I/O only
"""

import argparse
import json
import statistics
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

# Only import what we need for profiling


def timeit(func: Callable, iterations: int = 10, warmup: int = 2) -> dict:
    """
    Time a function with warmup iterations.

    Returns:
        Dict with min, max, mean, median, std times in milliseconds
    """
    # Warmup
    for _ in range(warmup):
        try:
            func()
        except Exception:
            pass

    # Measure
    times = []
    for _ in range(iterations):
        start = time.perf_counter()
        try:
            func()
            success = True
        except Exception:
            success = False
        end = time.perf_counter()

        if success:
            times.append((end - start) * 1000)  # Convert to ms

    if not times:
        return {"error": "All iterations failed"}

    return {
        "iterations": len(times),
        "min_ms": min(times),
        "max_ms": max(times),
        "mean_ms": statistics.mean(times),
        "median_ms": statistics.median(times),
        "std_ms": statistics.stdev(times) if len(times) > 1 else 0,
    }


def profile_unified_scorer() -> dict:
    """Profile UnifiedScorer signal generation."""
    print("\n" + "=" * 60)
    print("PROFILING: UnifiedScorer")
    print("=" * 60)

    try:
        from src.signals.unified_scorer import UnifiedSignalScorer
    except ImportError as e:
        return {"error": f"Import error: {e}"}

    # Create sample data
    np.random.seed(42)
    dates = pd.date_range(start="2026-01-01", periods=200, freq="4h")
    close = 100 + np.cumsum(np.random.randn(200) * 0.5)
    high = close + np.abs(np.random.randn(200) * 0.3)
    low = close - np.abs(np.random.randn(200) * 0.3)
    open_ = close + np.random.randn(200) * 0.2
    volume = np.random.randint(1000000, 10000000, 200)

    df = pd.DataFrame(
        {"Open": open_, "High": high, "Low": low, "Close": close, "Volume": volume},
        index=dates,
    )

    scorer = UnifiedSignalScorer()
    results = {}

    # Profile signal generation
    def generate_signal():
        return scorer.generate_signal(df.copy())

    print("  Testing signal generation...")
    results["signal_generation"] = timeit(generate_signal, iterations=20)

    # Profile with different data sizes
    sizes = [50, 100, 200, 500]
    results["by_data_size"] = {}

    for size in sizes:
        if size <= len(df):
            test_df = df.tail(size).copy()

            def gen_signal_sized(df=test_df):
                return scorer.generate_signal(df.copy())

            results["by_data_size"][f"{size}_bars"] = timeit(
                gen_signal_sized, iterations=10
            )
            print(
                f"    {size} bars: {results['by_data_size'][f'{size}_bars']['mean_ms']:.2f}ms"
            )

    return results


def profile_hybrid_fetcher() -> dict:
    """Profile HybridFetcher data fetching."""
    print("\n" + "=" * 60)
    print("PROFILING: HybridFetcher")
    print("=" * 60)

    try:
        from src.market_data.hybrid_fetcher import HybridFetcher
    except ImportError as e:
        return {"error": f"Import error: {e}"}

    fetcher = HybridFetcher()
    results = {}

    # Test symbol fetch (Yahoo only, for consistency)
    symbols = ["BTC-USD", "ETH-USD", "AAPL"]
    results["by_symbol"] = {}

    for symbol in symbols:
        print(f"  Testing {symbol}...")

        def fetch_data(sym=symbol):
            return fetcher.fetch_historical(sym, period="5d", interval="1h")

        result = timeit(fetch_data, iterations=3, warmup=1)
        results["by_symbol"][symbol] = result
        if "mean_ms" in result:
            print(f"    {symbol}: {result['mean_ms']:.2f}ms")
        else:
            print(f"    {symbol}: {result.get('error', 'Unknown error')}")

    return results


def profile_file_io() -> dict:
    """Profile file I/O operations."""
    print("\n" + "=" * 60)
    print("PROFILING: File I/O")
    print("=" * 60)

    results = {}
    base_path = Path(__file__).resolve().parent.parent

    # Test JSON read
    test_files = [
        base_path / "data" / "paper_trading_v3.json",
        base_path / "data" / "v3_signals.json",
        base_path / "config.yaml",
    ]

    results["json_read"] = {}
    for file_path in test_files:
        if file_path.exists():
            name = file_path.name
            print(f"  Testing read: {name}...")

            def read_file(fp=file_path):
                with open(fp) as f:
                    if fp.suffix == ".json":
                        return json.load(f)
                    else:
                        return f.read()

            results["json_read"][name] = timeit(read_file, iterations=50)
            print(f"    {name}: {results['json_read'][name]['mean_ms']:.3f}ms")

    # Test JSON write (to temp file)
    import tempfile

    test_data = {
        "portfolios": [{"name": "TEST", "cash": 10000, "positions": []}],
        "timestamp": datetime.now().isoformat(),
        "data": list(range(1000)),
    }

    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        temp_path = f.name

    print("  Testing write: temp file...")

    def write_json():
        with open(temp_path, "w") as f:
            json.dump(test_data, f)

    results["json_write"] = timeit(write_json, iterations=50)
    print(f"    write: {results['json_write']['mean_ms']:.3f}ms")

    # Cleanup
    Path(temp_path).unlink(missing_ok=True)

    return results


def profile_correlation_calculation() -> dict:
    """Profile correlation calculations."""
    print("\n" + "=" * 60)
    print("PROFILING: Correlation Calculations")
    print("=" * 60)

    results = {}

    # Generate sample price data for multiple symbols
    np.random.seed(42)
    n_bars = 200
    symbols = ["SYM1", "SYM2", "SYM3", "SYM4", "SYM5"]
    prices = {}

    for i, sym in enumerate(symbols):
        base = 100 + i * 10
        prices[sym] = base + np.cumsum(np.random.randn(n_bars) * 0.5)

    df = pd.DataFrame(prices)

    # Test numpy correlation
    print("  Testing numpy correlation...")

    def numpy_corr():
        returns = df.pct_change().dropna()
        return np.corrcoef(returns.T)

    results["numpy_corr"] = timeit(numpy_corr, iterations=100)
    print(f"    numpy: {results['numpy_corr']['mean_ms']:.3f}ms")

    # Test pandas correlation
    print("  Testing pandas correlation...")

    def pandas_corr():
        returns = df.pct_change().dropna()
        return returns.corr()

    results["pandas_corr"] = timeit(pandas_corr, iterations=100)
    print(f"    pandas: {results['pandas_corr']['mean_ms']:.3f}ms")

    return results


def save_results(results: dict, output_path: Path) -> None:
    """Save profiling results to markdown file."""
    with open(output_path, "w") as f:
        f.write("# Performance Profiling Results\n\n")
        f.write(f"**Date:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        f.write("---\n\n")

        for section, data in results.items():
            f.write(f"## {section.replace('_', ' ').title()}\n\n")

            if isinstance(data, dict):
                if "error" in data:
                    f.write(f"**Error:** {data['error']}\n\n")
                elif "mean_ms" in data:
                    f.write("| Metric | Value |\n")
                    f.write("|--------|-------|\n")
                    f.write(f"| Mean | {data['mean_ms']:.2f}ms |\n")
                    f.write(f"| Median | {data['median_ms']:.2f}ms |\n")
                    f.write(f"| Min | {data['min_ms']:.2f}ms |\n")
                    f.write(f"| Max | {data['max_ms']:.2f}ms |\n")
                    f.write(f"| Std Dev | {data['std_ms']:.2f}ms |\n")
                    f.write(f"| Iterations | {data['iterations']} |\n\n")
                else:
                    for subsection, subdata in data.items():
                        f.write(f"### {subsection}\n\n")
                        if isinstance(subdata, dict) and "mean_ms" in subdata:
                            f.write(f"- Mean: **{subdata['mean_ms']:.2f}ms**\n")
                            f.write(f"- Median: {subdata['median_ms']:.2f}ms\n")
                            f.write(
                                f"- Range: {subdata['min_ms']:.2f}ms - {subdata['max_ms']:.2f}ms\n\n"
                            )
                        elif isinstance(subdata, dict):
                            f.write(f"```\n{json.dumps(subdata, indent=2)}\n```\n\n")
            f.write("\n")

        # Summary
        f.write("---\n\n")
        f.write("## Summary\n\n")
        f.write("| Component | Avg Time | Notes |\n")
        f.write("|-----------|----------|-------|\n")

        if (
            "unified_scorer" in results
            and "signal_generation" in results["unified_scorer"]
        ):
            sg = results["unified_scorer"]["signal_generation"]
            if "mean_ms" in sg:
                f.write(
                    f"| UnifiedScorer | {sg['mean_ms']:.2f}ms | Signal generation |\n"
                )

        if "hybrid_fetcher" in results and "by_symbol" in results["hybrid_fetcher"]:
            for sym, data in results["hybrid_fetcher"]["by_symbol"].items():
                if "mean_ms" in data:
                    f.write(
                        f"| HybridFetcher ({sym}) | {data['mean_ms']:.2f}ms | Data fetch |\n"
                    )

        if "file_io" in results:
            if (
                "json_write" in results["file_io"]
                and "mean_ms" in results["file_io"]["json_write"]
            ):
                f.write(
                    f"| File I/O (write) | {results['file_io']['json_write']['mean_ms']:.3f}ms | JSON write |\n"
                )

        if "correlation" in results:
            if (
                "numpy_corr" in results["correlation"]
                and "mean_ms" in results["correlation"]["numpy_corr"]
            ):
                f.write(
                    f"| Correlation (numpy) | {results['correlation']['numpy_corr']['mean_ms']:.3f}ms | 5x5 matrix |\n"
                )

        f.write("\n")

    print(f"\nResults saved to: {output_path}")


def main():
    parser = argparse.ArgumentParser(description="Performance Profiling Script")
    parser.add_argument(
        "--scorer", action="store_true", help="Profile UnifiedScorer only"
    )
    parser.add_argument(
        "--fetcher", action="store_true", help="Profile HybridFetcher only"
    )
    parser.add_argument("--io", action="store_true", help="Profile File I/O only")
    parser.add_argument(
        "--correlation", action="store_true", help="Profile correlation only"
    )
    args = parser.parse_args()

    print("=" * 60)
    print("PERFORMANCE PROFILING")
    print("=" * 60)
    print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    results = {}

    # Run selected or all profiles
    run_all = not (args.scorer or args.fetcher or args.io or args.correlation)

    if args.scorer or run_all:
        results["unified_scorer"] = profile_unified_scorer()

    if args.fetcher or run_all:
        results["hybrid_fetcher"] = profile_hybrid_fetcher()

    if args.io or run_all:
        results["file_io"] = profile_file_io()

    if args.correlation or run_all:
        results["correlation"] = profile_correlation_calculation()

    # Save results
    output_path = (
        Path(__file__).resolve().parent.parent / "findings" / "PERFORMANCE_PROFILE.md"
    )
    save_results(results, output_path)

    print("\n" + "=" * 60)
    print("PROFILING COMPLETE")
    print("=" * 60)


if __name__ == "__main__":
    main()
