#!/usr/bin/env python3
"""
Comprehensive Symbol Validation Script
Re-validates all symbols in validated_watchlist.json
Checks: existence, data availability, volume, price quality
"""

import json
from datetime import datetime, timezone
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
from src.config import get_config
from src.market_data.hybrid_fetcher import HybridFetcher

# Load configuration
_cfg = get_config()

# Constants from config.yaml (validation section or defaults)
_validation_cfg = _cfg._raw.get("validation", {})
MIN_BARS_REQUIRED = _validation_cfg.get("min_bars_required", 50)
MIN_VOLUME = _validation_cfg.get("min_volume", 100)  # Minimum average volume
MIN_PRICE = _validation_cfg.get(
    "min_price", 0.01
)  # Minimum price to avoid penny stocks issues
MAX_PRICE = _validation_cfg.get("max_price", 1000000)  # Sanity check


class SymbolValidator:
    def __init__(self):
        self.fetcher = HybridFetcher()
        self.config = get_config()
        self.results = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "passed": [],
            "failed": [],
            "warnings": [],
        }

    def validate_symbol(
        self, symbol: str, timeframe: str, region: str
    ) -> tuple[str, str, dict]:
        """
        Validate a single symbol
        Returns: (status, reason, details)
        status: "PASS", "FAIL", "WARNING"
        """
        print(f"Validating {symbol} ({timeframe}, {region})...", end=" ")

        details = {
            "symbol": symbol,
            "timeframe": timeframe,
            "region": region,
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }

        try:
            # Fetch data
            period_map = {
                "5m": "5d",  # 5 days of 5-minute data
                "15m": "7d",  # 7 days of 15-minute data
                "1h": "30d",  # 30 days of 1-hour data
                "4h": "60d",  # 60 days of 4-hour data
            }
            period = period_map.get(timeframe, "30d")

            df = self.fetcher.fetch(symbol, interval=timeframe, period=period)

            # Check 1: Data exists
            if df is None or df.empty:
                print("[FAIL] NO DATA")
                return "FAIL", "No data returned", details

            details["bars_count"] = len(df)

            # Check 2: Sufficient bars
            if len(df) < MIN_BARS_REQUIRED:
                print(f"[FAIL] INSUFFICIENT ({len(df)} bars)")
                return "FAIL", f"Only {len(df)} bars (min {MIN_BARS_REQUIRED})", details

            # Check 3: Price data quality (not all NaN)
            if df["close"].isna().all():
                print("[FAIL] ALL NaN")
                return "FAIL", "All close prices are NaN", details

            # Check 4: Recent data exists (within last 7 days)
            last_date = df.index[-1]
            days_old = (datetime.now() - last_date.replace(tzinfo=None)).days
            details["last_data_date"] = last_date.isoformat()
            details["days_since_last"] = days_old

            if days_old > 7:
                print(f"[WARN] STALE ({days_old} days old)")
                return (
                    "WARNING",
                    f"Data is {days_old} days old (possibly delisted)",
                    details,
                )

            # Check 5: Volume exists and is reasonable
            if "volume" in df.columns:
                avg_volume = df["volume"].mean()
                details["avg_volume"] = int(avg_volume)

                if avg_volume < MIN_VOLUME:
                    print(f"[WARN] LOW VOLUME ({int(avg_volume)})")
                    return "WARNING", f"Low average volume: {int(avg_volume)}", details
            else:
                details["avg_volume"] = "N/A"

            # Check 6: Price sanity
            avg_price = df["close"].mean()
            min_price = df["close"].min()
            max_price = df["close"].max()

            details["avg_price"] = round(avg_price, 2)
            details["min_price"] = round(min_price, 2)
            details["max_price"] = round(max_price, 2)

            if avg_price < MIN_PRICE:
                print(f"[WARN] PRICE TOO LOW (${avg_price:.4f})")
                return "WARNING", f"Average price too low: ${avg_price:.4f}", details

            if max_price > MAX_PRICE:
                print(f"[WARN] PRICE TOO HIGH (${max_price:.0f})")
                return (
                    "WARNING",
                    f"Max price suspiciously high: ${max_price:.0f}",
                    details,
                )

            # Check 7: No extreme gaps (possible data quality issues)
            price_changes = df["close"].pct_change().abs()
            max_change = price_changes.max()
            details["max_daily_change_pct"] = round(max_change * 100, 2)

            # Max gap threshold from config or default 90%
            max_gap_threshold = _validation_cfg.get("max_gap_pct", 0.90)
            if max_change > max_gap_threshold:  # Single-bar move (likely data error)
                print(f"[WARN] EXTREME GAP ({max_change * 100:.0f}%)")
                return "WARNING", f"Extreme price gap: {max_change * 100:.0f}%", details

            # All checks passed
            print(f"[PASS] ({len(df)} bars, ${avg_price:.2f} avg)")
            return "PASS", "All checks passed", details

        except Exception as e:
            error_msg = str(e)
            print(f"[ERROR] {error_msg}")
            details["error"] = error_msg
            return "FAIL", f"Exception: {error_msg}", details

    def validate_all(self, watchlist_path: Path) -> dict:
        """Validate all symbols in watchlist"""

        # Load watchlist
        with open(watchlist_path) as f:
            watchlist = json.load(f)

        symbols_list = watchlist.get("symbols", [])
        total = len(symbols_list)

        print(f"\n{'=' * 80}")
        print(f"SYMBOL VALIDATION - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"Total symbols to validate: {total}")
        print(f"{'=' * 80}\n")

        for i, sym_data in enumerate(symbols_list, 1):
            symbol = sym_data["symbol"]
            timeframe = sym_data["timeframe"]
            region = sym_data["region"]

            print(f"[{i}/{total}] ", end="")
            status, reason, details = self.validate_symbol(symbol, timeframe, region)

            if status == "PASS":
                self.results["passed"].append(details)
            elif status == "FAIL":
                details["reason"] = reason
                self.results["failed"].append(details)
            elif status == "WARNING":
                details["reason"] = reason
                self.results["warnings"].append(details)

        return self.results

    def print_summary(self):
        """Print validation summary"""
        total = (
            len(self.results["passed"])
            + len(self.results["failed"])
            + len(self.results["warnings"])
        )

        print(f"\n{'=' * 80}")
        print("VALIDATION SUMMARY")
        print(f"{'=' * 80}")
        print(f"[PASSED]   {len(self.results['passed'])} / {total}")
        print(f"[WARNINGS] {len(self.results['warnings'])} / {total}")
        print(f"[FAILED]   {len(self.results['failed'])} / {total}")
        print(f"{'=' * 80}\n")

        if self.results["failed"]:
            print("\n[FAILED SYMBOLS]:")
            print("-" * 80)
            for item in self.results["failed"]:
                print(
                    f"  {item['symbol']:15s} ({item['timeframe']:4s}, {item['region']:10s}) - {item['reason']}"
                )

        if self.results["warnings"]:
            print("\n[WARNING SYMBOLS]:")
            print("-" * 80)
            for item in self.results["warnings"]:
                print(
                    f"  {item['symbol']:15s} ({item['timeframe']:4s}, {item['region']:10s}) - {item['reason']}"
                )

    def generate_report(self, output_path: Path):
        """Generate markdown report"""

        report = []
        report.append(
            f"# Symbol Validation Report - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        )
        report.append("")
        report.append("## Summary")
        report.append("")

        total = (
            len(self.results["passed"])
            + len(self.results["failed"])
            + len(self.results["warnings"])
        )
        report.append(f"- **Total symbols checked**: {total}")
        report.append(f"- **Passed**: {len(self.results['passed'])} ✅")
        report.append(f"- **Warnings**: {len(self.results['warnings'])} ⚠️")
        report.append(f"- **Failed**: {len(self.results['failed'])} ❌")
        report.append("")

        # Failed symbols
        if self.results["failed"]:
            report.append("## ❌ Failed Symbols")
            report.append("")
            report.append("These symbols SHOULD BE REMOVED from the watchlist:")
            report.append("")
            report.append("| Symbol | Timeframe | Region | Reason |")
            report.append("|--------|-----------|--------|--------|")
            for item in self.results["failed"]:
                report.append(
                    f"| {item['symbol']} | {item['timeframe']} | {item['region']} | {item['reason']} |"
                )
            report.append("")

        # Warning symbols
        if self.results["warnings"]:
            report.append("## ⚠️ Warning Symbols")
            report.append("")
            report.append("These symbols have issues but may still be tradeable:")
            report.append("")
            report.append(
                "| Symbol | Timeframe | Region | Reason | Avg Price | Avg Volume |"
            )
            report.append(
                "|--------|-----------|--------|--------|-----------|------------|"
            )
            for item in self.results["warnings"]:
                avg_price = item.get("avg_price", "N/A")
                avg_volume = item.get("avg_volume", "N/A")
                report.append(
                    f"| {item['symbol']} | {item['timeframe']} | {item['region']} | {item['reason']} | ${avg_price} | {avg_volume} |"
                )
            report.append("")

        # Passed symbols
        report.append("## ✅ Passed Symbols")
        report.append("")
        report.append(
            f"**{len(self.results['passed'])} symbols** passed all validation checks."
        )
        report.append("")

        # Group by region
        by_region = {}
        for item in self.results["passed"]:
            region = item["region"]
            if region not in by_region:
                by_region[region] = []
            by_region[region].append(item)

        for region, items in sorted(by_region.items()):
            report.append(f"### {region.upper()} ({len(items)} symbols)")
            report.append("")
            report.append("| Symbol | Timeframe | Bars | Avg Price | Avg Volume |")
            report.append("|--------|-----------|------|-----------|------------|")
            for item in sorted(items, key=lambda x: x["symbol"]):
                bars = item.get("bars_count", "N/A")
                avg_price = item.get("avg_price", "N/A")
                avg_volume = item.get("avg_volume", "N/A")
                report.append(
                    f"| {item['symbol']} | {item['timeframe']} | {bars} | ${avg_price} | {avg_volume} |"
                )
            report.append("")

        # Recommendations
        report.append("## Recommendations")
        report.append("")

        if self.results["failed"]:
            report.append(
                f"1. **Remove {len(self.results['failed'])} failed symbols** from `data/validated_watchlist.json`"
            )
            failed_symbols = [item["symbol"] for item in self.results["failed"]]
            report.append(f"   - Symbols to remove: {', '.join(failed_symbols)}")
            report.append("")

        if self.results["warnings"]:
            report.append(
                f"2. **Review {len(self.results['warnings'])} warning symbols**"
            )
            report.append(
                "   - Check if issues are temporary (market closure, API issues)"
            )
            report.append("   - Monitor for next 7 days before removing")
            report.append("")

        if len(self.results["passed"]) == total:
            report.append("✅ All symbols are valid and tradeable. No action required.")

        report.append("")
        report.append("---")
        report.append(
            f"*Report generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*"
        )

        # Write report
        with open(output_path, "w", encoding="utf-8") as f:
            f.write("\n".join(report))

        print(f"\nReport saved to: {output_path}")

    def save_results(self, output_path: Path):
        """Save detailed results as JSON"""
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(self.results, f, indent=2)
        print(f"Detailed results saved to: {output_path}")

    def update_watchlist(self, watchlist_path: Path):
        """Remove failed symbols from watchlist"""

        if not self.results["failed"]:
            print("\nNo failed symbols to remove from watchlist.")
            return

        # Load current watchlist
        with open(watchlist_path) as f:
            watchlist = json.load(f)

        failed_symbols = {item["symbol"] for item in self.results["failed"]}

        # Filter out failed symbols
        original_count = len(watchlist.get("symbols", []))
        watchlist["symbols"] = [
            s for s in watchlist.get("symbols", []) if s["symbol"] not in failed_symbols
        ]
        new_count = len(watchlist["symbols"])
        removed = original_count - new_count

        # Update timestamp
        watchlist["last_updated"] = datetime.now().isoformat()
        watchlist["notes"] = (
            f"Validation run {datetime.now().strftime('%Y-%m-%d')}: Removed {removed} failed symbols."
        )

        # Backup old watchlist
        backup_path = (
            watchlist_path.parent
            / f"validated_watchlist_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        with open(backup_path, "w") as f:
            json.dump(watchlist, f, indent=2)
        print(f"\nBackup saved to: {backup_path}")

        # Save updated watchlist
        with open(watchlist_path, "w") as f:
            json.dump(watchlist, f, indent=2)

        print(
            f"Updated watchlist: removed {removed} symbols (from {original_count} to {new_count})"
        )
        print(f"   Removed: {', '.join(sorted(failed_symbols))}")


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Validate all symbols in watchlist")
    parser.add_argument(
        "--output",
        default=f"docs/symbol_validation_{datetime.now():%Y-%m-%d}.md",
        help="Output report path",
    )
    parser.add_argument(
        "--update-watchlist",
        action="store_true",
        help="Remove failed symbols from watchlist",
    )
    parser.add_argument(
        "--json", default="data/validation_results.json", help="JSON results path"
    )

    args = parser.parse_args()

    # Paths
    project_root = Path(__file__).parent.parent
    watchlist_path = project_root / "data" / "validated_watchlist.json"
    report_path = project_root / args.output
    json_path = project_root / args.json

    # Create validator
    validator = SymbolValidator()

    # Run validation
    validator.validate_all(watchlist_path)

    # Print summary
    validator.print_summary()

    # Generate report
    report_path.parent.mkdir(parents=True, exist_ok=True)
    validator.generate_report(report_path)

    # Save JSON results
    json_path.parent.mkdir(parents=True, exist_ok=True)
    validator.save_results(json_path)

    # Update watchlist if requested
    if args.update_watchlist:
        validator.update_watchlist(watchlist_path)
    else:
        if validator.results["failed"]:
            print(
                f"\nRun with --update-watchlist to automatically remove {len(validator.results['failed'])} failed symbols"
            )

    print("\nValidation complete!")


if __name__ == "__main__":
    main()
