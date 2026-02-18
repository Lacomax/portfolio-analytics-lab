#!/usr/bin/env python3
"""
Crypto vs Stocks Performance Analysis
======================================
Compares trading performance between crypto and stock positions.
Used to inform decisions about position limits and weekend trading.

Usage:
    python scripts/analyze_crypto_vs_stocks.py              # Full analysis
    python scripts/analyze_crypto_vs_stocks.py --portfolio SMART  # Specific portfolio
    python scripts/analyze_crypto_vs_stocks.py --export     # Export to CSV

Output:
    - Console: Comparison tables and metrics
    - findings/CRYPTO_VS_STOCKS.md: Markdown report
"""

import argparse
import json
import statistics
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path


def load_portfolio_data() -> dict:
    """Load portfolio state from paper_trading_v3.json."""
    state_path = (
        Path(__file__).resolve().parent.parent / "data" / "paper_trading_v4.json"
    )

    if not state_path.exists():
        print(f"Error: {state_path} not found")
        return {}

    with open(state_path, encoding="utf-8") as f:
        return json.load(f)


def classify_asset(symbol: str) -> str:
    """Classify asset into crypto, us_stock, international, or leveraged."""
    if "-USD" in symbol:
        return "crypto"
    elif any(
        ext in symbol
        for ext in [
            ".L",
            ".DE",
            ".PA",
            ".MC",
            ".MI",
            ".AS",
            ".AX",
            ".HK",
            ".NS",
            ".T",
            ".KS",
            ".JO",
            ".BA",
            ".CA",
        ]
    ):
        return "international"
    elif symbol in [
        "SOXL",
        "SOXS",
        "LABD",
        "LABU",
        "TZA",
        "TQQQ",
        "SQQQ",
        "UVXY",
        "BOIL",
        "JDST",
        "DUST",
    ]:
        return "leveraged"
    else:
        return "us_stock"


def get_day_type(dt: datetime) -> str:
    """Determine if datetime is weekday or weekend."""
    return "weekend" if dt.weekday() >= 5 else "weekday"


def extract_all_trades(data: dict, portfolio_filter: str | None = None) -> list[dict]:
    """Extract all trades from portfolio data."""
    all_trades = []
    # 5 portfolios (AGGRESSIVE and REDDIT eliminated 2026-01-22, MAX added)
    portfolio_names = ["conservative", "hybrid", "smart", "carver", "max"]

    for pf_name in portfolio_names:
        if portfolio_filter and pf_name.upper() != portfolio_filter.upper():
            continue

        if pf_name not in data:
            continue

        pf_data = data[pf_name]
        for trade in pf_data.get("trades_history", []):
            trade_copy = trade.copy()
            trade_copy["_portfolio"] = pf_name
            trade_copy["_asset_type"] = classify_asset(trade.get("symbol", ""))

            # Parse timestamps
            try:
                trade_copy["_entry_dt"] = datetime.fromisoformat(
                    trade.get("entry_time", "")
                )
                trade_copy["_exit_dt"] = datetime.fromisoformat(
                    trade.get("exit_time", "")
                )
                trade_copy["_hold_hours"] = (
                    trade_copy["_exit_dt"] - trade_copy["_entry_dt"]
                ).total_seconds() / 3600
                trade_copy["_entry_day_type"] = get_day_type(trade_copy["_entry_dt"])
                trade_copy["_exit_day_type"] = get_day_type(trade_copy["_exit_dt"])
            except (ValueError, TypeError):
                trade_copy["_hold_hours"] = None
                trade_copy["_entry_day_type"] = "unknown"
                trade_copy["_exit_day_type"] = "unknown"

            all_trades.append(trade_copy)

    return all_trades


def analyze_by_asset_type(trades: list[dict]) -> dict:
    """Detailed analysis by asset type."""
    by_type = defaultdict(
        lambda: {
            "trades": [],
            "wins": 0,
            "losses": 0,
            "total_pnl": 0.0,
            "hold_times": [],
            "win_hold_times": [],
            "loss_hold_times": [],
        }
    )

    for trade in trades:
        asset_type = trade.get("_asset_type", "unknown")
        pnl = trade.get("pnl", 0)
        hold_hours = trade.get("_hold_hours")

        by_type[asset_type]["trades"].append(trade)
        by_type[asset_type]["total_pnl"] += pnl

        if pnl > 0:
            by_type[asset_type]["wins"] += 1
            if hold_hours:
                by_type[asset_type]["win_hold_times"].append(hold_hours)
        else:
            by_type[asset_type]["losses"] += 1
            if hold_hours:
                by_type[asset_type]["loss_hold_times"].append(hold_hours)

        if hold_hours:
            by_type[asset_type]["hold_times"].append(hold_hours)

    # Calculate statistics
    results = {}
    for asset_type, data in by_type.items():
        n_trades = len(data["trades"])
        pnl_list = [t.get("pnl", 0) for t in data["trades"]]
        win_pnl = [p for p in pnl_list if p > 0]
        loss_pnl = [p for p in pnl_list if p <= 0]

        results[asset_type] = {
            "count": n_trades,
            "wins": data["wins"],
            "losses": data["losses"],
            "win_rate": (data["wins"] / n_trades * 100) if n_trades > 0 else 0,
            "total_pnl": data["total_pnl"],
            "avg_pnl": data["total_pnl"] / n_trades if n_trades > 0 else 0,
            "avg_win": statistics.mean(win_pnl) if win_pnl else 0,
            "avg_loss": statistics.mean(loss_pnl) if loss_pnl else 0,
            "profit_factor": abs(sum(win_pnl) / sum(loss_pnl))
            if loss_pnl and sum(loss_pnl) != 0
            else float("inf"),
            "hold_time_avg": statistics.mean(data["hold_times"])
            if data["hold_times"]
            else 0,
            "hold_time_median": statistics.median(data["hold_times"])
            if data["hold_times"]
            else 0,
            "win_hold_avg": statistics.mean(data["win_hold_times"])
            if data["win_hold_times"]
            else 0,
            "loss_hold_avg": statistics.mean(data["loss_hold_times"])
            if data["loss_hold_times"]
            else 0,
        }

    return results


def analyze_weekend_crypto(trades: list[dict]) -> dict:
    """Analyze crypto performance on weekends vs weekdays."""
    crypto_trades = [t for t in trades if t.get("_asset_type") == "crypto"]

    weekend_trades = [t for t in crypto_trades if t.get("_entry_day_type") == "weekend"]
    weekday_trades = [t for t in crypto_trades if t.get("_entry_day_type") == "weekday"]

    def calc_stats(trade_list: list[dict]) -> dict:
        if not trade_list:
            return {"count": 0, "pnl": 0, "win_rate": 0, "avg_pnl": 0}

        total_pnl = sum(t.get("pnl", 0) for t in trade_list)
        wins = sum(1 for t in trade_list if t.get("pnl", 0) > 0)

        return {
            "count": len(trade_list),
            "pnl": total_pnl,
            "win_rate": (wins / len(trade_list) * 100) if trade_list else 0,
            "avg_pnl": total_pnl / len(trade_list) if trade_list else 0,
        }

    # Also analyze trades that span the weekend
    spanning_weekend = [
        t
        for t in crypto_trades
        if (
            t.get("_entry_day_type") == "weekday"
            and t.get("_exit_day_type") == "weekend"
        )
        or (
            t.get("_entry_day_type") == "weekend"
            and t.get("_exit_day_type") == "weekday"
        )
    ]

    return {
        "weekend_entries": calc_stats(weekend_trades),
        "weekday_entries": calc_stats(weekday_trades),
        "spanning_weekend": calc_stats(spanning_weekend),
        "recommendation": (
            "Consider increasing weekend crypto limit"
            if weekend_trades
            and calc_stats(weekend_trades)["avg_pnl"]
            > calc_stats(weekday_trades)["avg_pnl"]
            else "Weekend performance not significantly better"
        ),
    }


def analyze_by_portfolio_and_type(trades: list[dict]) -> dict:
    """Cross-analyze by portfolio and asset type."""
    results = defaultdict(
        lambda: defaultdict(lambda: {"count": 0, "pnl": 0, "wins": 0})
    )

    for trade in trades:
        pf = trade.get("_portfolio", "unknown")
        asset = trade.get("_asset_type", "unknown")
        pnl = trade.get("pnl", 0)

        results[pf][asset]["count"] += 1
        results[pf][asset]["pnl"] += pnl
        if pnl > 0:
            results[pf][asset]["wins"] += 1

    # Convert to regular dict and add win rates
    final_results = {}
    for pf, assets in results.items():
        final_results[pf] = {}
        for asset, data in assets.items():
            data["win_rate"] = (
                (data["wins"] / data["count"] * 100) if data["count"] > 0 else 0
            )
            final_results[pf][asset] = dict(data)

    return final_results


def analyze_contribution_to_daily_target(
    trades: list[dict], target_pct: float = 0.3
) -> dict:
    """Analyze contribution of each asset type to the 0.3% daily target."""
    # Group trades by date
    by_date = defaultdict(lambda: defaultdict(list))

    for trade in trades:
        if "_exit_dt" not in trade:
            continue
        date_str = trade["_exit_dt"].strftime("%Y-%m-%d")
        asset_type = trade.get("_asset_type", "unknown")
        by_date[date_str][asset_type].append(trade)

    # Calculate daily contribution
    daily_contributions = defaultdict(list)
    target_dollar = 10000 * (target_pct / 100)  # $30 for 0.3%

    for date, assets in by_date.items():
        for asset_type, trade_list in assets.items():
            daily_pnl = sum(t.get("pnl", 0) for t in trade_list)
            contribution_pct = (
                (daily_pnl / target_dollar * 100) if target_dollar > 0 else 0
            )
            daily_contributions[asset_type].append(
                {"date": date, "pnl": daily_pnl, "contribution_pct": contribution_pct}
            )

    # Summarize
    summary = {}
    for asset_type, contributions in daily_contributions.items():
        total_contrib = sum(c["contribution_pct"] for c in contributions)
        avg_contrib = total_contrib / len(contributions) if contributions else 0
        positive_days = sum(1 for c in contributions if c["pnl"] > 0)

        summary[asset_type] = {
            "trading_days": len(contributions),
            "positive_days": positive_days,
            "total_pnl": sum(c["pnl"] for c in contributions),
            "avg_daily_pnl": sum(c["pnl"] for c in contributions) / len(contributions)
            if contributions
            else 0,
            "avg_contribution_to_target_pct": avg_contrib,
        }

    return summary


def analyze_time_distribution(trades: list[dict]) -> dict:
    """Analyze hold time distribution by asset type."""
    crypto_times = []
    stock_times = []

    for trade in trades:
        hold = trade.get("_hold_hours")
        if hold is None:
            continue

        if trade.get("_asset_type") == "crypto":
            crypto_times.append(hold)
        elif trade.get("_asset_type") in ["us_stock", "international"]:
            stock_times.append(hold)

    def calc_distribution(times: list[float], label: str) -> dict:
        if not times:
            return {"label": label, "count": 0}

        return {
            "label": label,
            "count": len(times),
            "min": min(times),
            "max": max(times),
            "avg": statistics.mean(times),
            "median": statistics.median(times),
            "std_dev": statistics.stdev(times) if len(times) > 1 else 0,
            "percentile_25": sorted(times)[len(times) // 4]
            if len(times) >= 4
            else min(times),
            "percentile_75": sorted(times)[3 * len(times) // 4]
            if len(times) >= 4
            else max(times),
        }

    return {
        "crypto": calc_distribution(crypto_times, "Crypto"),
        "stocks": calc_distribution(stock_times, "Stocks"),
    }


def generate_report(
    by_type: dict, weekend: dict, by_pf_type: dict, contribution: dict, time_dist: dict
) -> str:
    """Generate markdown report."""
    lines = [
        "# Crypto vs Stocks Performance Analysis",
        f"\n**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "\n---\n",
        "## Summary Comparison\n",
    ]

    # Main comparison table
    lines.append("| Metric | Crypto | US Stocks | International | Leveraged |")
    lines.append("|--------|--------|-----------|---------------|-----------|")

    metrics = [
        ("Trades", "count", "{:d}"),
        ("Win Rate", "win_rate", "{:.1f}%"),
        ("Total P&L", "total_pnl", "${:.2f}"),
        ("Avg P&L", "avg_pnl", "${:.2f}"),
        ("Avg Win", "avg_win", "${:.2f}"),
        ("Avg Loss", "avg_loss", "${:.2f}"),
        ("Profit Factor", "profit_factor", "{:.2f}"),
        ("Avg Hold (hrs)", "hold_time_avg", "{:.1f}"),
    ]

    for label, key, fmt in metrics:
        row = [label]
        for asset in ["crypto", "us_stock", "international", "leveraged"]:
            val = by_type.get(asset, {}).get(key, 0)
            if val == float("inf"):
                row.append("∞")
            else:
                row.append(fmt.format(val))
        lines.append(f"| {' | '.join(row)} |")

    # Weekend Analysis
    lines.append("\n## Weekend Crypto Analysis\n")
    lines.append(
        "Should we increase crypto limits on weekends when stock markets are closed?\n"
    )
    lines.append("| Entry Period | Trades | Total P&L | Win Rate | Avg P&L |")
    lines.append("|--------------|--------|-----------|----------|---------|")

    for period in ["weekend_entries", "weekday_entries", "spanning_weekend"]:
        data = weekend.get(period, {})
        lines.append(
            f"| {period.replace('_', ' ').title()} | {data.get('count', 0)} | ${data.get('pnl', 0):.2f} | {data.get('win_rate', 0):.1f}% | ${data.get('avg_pnl', 0):.2f} |"
        )

    lines.append(f"\n**Recommendation:** {weekend.get('recommendation', 'N/A')}")

    # Contribution to daily target
    lines.append("\n## Contribution to 0.3% Daily Target\n")
    lines.append(
        "| Asset Type | Trading Days | Positive Days | Total P&L | Avg Daily | Contribution |"
    )
    lines.append(
        "|------------|--------------|---------------|-----------|-----------|--------------|"
    )

    for asset, data in contribution.items():
        lines.append(
            f"| {asset} | {data.get('trading_days', 0)} | {data.get('positive_days', 0)} | "
            f"${data.get('total_pnl', 0):.2f} | ${data.get('avg_daily_pnl', 0):.2f} | "
            f"{data.get('avg_contribution_to_target_pct', 0):.1f}% |"
        )

    # Hold Time Distribution
    lines.append("\n## Hold Time Distribution (Hours)\n")
    lines.append("| Metric | Crypto | Stocks |")
    lines.append("|--------|--------|--------|")

    crypto_dist = time_dist.get("crypto", {})
    stock_dist = time_dist.get("stocks", {})

    time_metrics = ["count", "min", "max", "avg", "median", "std_dev"]
    for metric in time_metrics:
        c_val = crypto_dist.get(metric, 0)
        s_val = stock_dist.get(metric, 0)
        if metric == "count":
            lines.append(f"| {metric.title()} | {c_val} | {s_val} |")
        else:
            lines.append(
                f"| {metric.replace('_', ' ').title()} | {c_val:.1f}h | {s_val:.1f}h |"
            )

    # Portfolio breakdown
    lines.append("\n## Performance by Portfolio & Asset Type\n")

    for pf_name, assets in sorted(by_pf_type.items()):
        lines.append(f"\n### {pf_name.upper()}")
        lines.append("| Asset Type | Trades | P&L | Win Rate |")
        lines.append("|------------|--------|-----|----------|")
        for asset, data in assets.items():
            lines.append(
                f"| {asset} | {data['count']} | ${data['pnl']:.2f} | {data['win_rate']:.1f}% |"
            )

    # Recommendations
    lines.append("\n---\n")
    lines.append("## Recommendations\n")

    # Compare crypto vs stocks
    crypto_wr = by_type.get("crypto", {}).get("win_rate", 0)
    stock_wr = by_type.get("us_stock", {}).get("win_rate", 0)
    crypto_pnl = by_type.get("crypto", {}).get("total_pnl", 0)
    stock_pnl = by_type.get("us_stock", {}).get("total_pnl", 0)

    if crypto_pnl > stock_pnl:
        lines.append(
            f"1. **Crypto outperforming stocks** (${crypto_pnl:.2f} vs ${stock_pnl:.2f}, WR {crypto_wr:.1f}% vs {stock_wr:.1f}%) - consider increasing crypto allocation"
        )
    else:
        lines.append(
            f"1. **Stocks outperforming crypto** (${stock_pnl:.2f} vs ${crypto_pnl:.2f}, WR {stock_wr:.1f}% vs {crypto_wr:.1f}%) - maintain current limits"
        )

    weekend_pnl = weekend.get("weekend_entries", {}).get("avg_pnl", 0)
    weekday_pnl = weekend.get("weekday_entries", {}).get("avg_pnl", 0)

    if weekend_pnl > weekday_pnl * 1.2:  # 20% better
        lines.append(
            "2. **Weekend crypto trading shows edge** - recommend increasing weekend limit to 5"
        )
    else:
        lines.append("2. **No significant weekend edge** - current limits are adequate")

    crypto_hold = by_type.get("crypto", {}).get("hold_time_avg", 0)
    stock_hold = by_type.get("us_stock", {}).get("hold_time_avg", 0)

    lines.append(
        f"3. **Hold times:** Crypto avg {crypto_hold:.1f}h vs Stocks avg {stock_hold:.1f}h"
    )

    return "\n".join(lines)


def export_to_csv(by_type: dict, output_dir: Path) -> str:
    """Export comparison to CSV."""
    output_dir.mkdir(parents=True, exist_ok=True)

    csv_file = (
        output_dir / f"crypto_vs_stocks_{datetime.now().strftime('%Y-%m-%d')}.csv"
    )

    headers = [
        "Asset_Type",
        "Trades",
        "Wins",
        "Losses",
        "Win_Rate",
        "Total_PnL",
        "Avg_PnL",
        "Avg_Win",
        "Avg_Loss",
        "Profit_Factor",
        "Avg_Hold_Hours",
    ]

    import csv

    with open(csv_file, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(headers)

        for asset, data in by_type.items():
            pf = data.get("profit_factor", 0)
            pf_str = f"{pf:.4f}" if pf != float("inf") else "999999"
            writer.writerow(
                [
                    asset,
                    data.get("count", 0),
                    data.get("wins", 0),
                    data.get("losses", 0),
                    f"{data.get('win_rate', 0):.2f}",
                    f"{data.get('total_pnl', 0):.2f}",
                    f"{data.get('avg_pnl', 0):.2f}",
                    f"{data.get('avg_win', 0):.2f}",
                    f"{data.get('avg_loss', 0):.2f}",
                    pf_str,
                    f"{data.get('hold_time_avg', 0):.2f}",
                ]
            )

    return str(csv_file)


def main():
    parser = argparse.ArgumentParser(description="Crypto vs Stocks Analysis")
    parser.add_argument("--portfolio", type=str, help="Filter by portfolio name")
    parser.add_argument("--export", action="store_true", help="Export to CSV")
    args = parser.parse_args()

    print("=" * 70)
    print("CRYPTO VS STOCKS PERFORMANCE ANALYSIS")
    print("=" * 70)
    print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    if args.portfolio:
        print(f"Portfolio Filter: {args.portfolio.upper()}")
    print()

    # Load data
    print("Loading portfolio data...")
    data = load_portfolio_data()

    if not data:
        print("Error: No portfolio data found")
        return 1

    # Extract trades
    print("Extracting trades...")
    trades = extract_all_trades(data, args.portfolio)
    print(f"  Found {len(trades)} total trades")

    if not trades:
        print("No trades found for analysis.")
        return 1

    # Run analyses
    print("Analyzing by asset type...")
    by_type = analyze_by_asset_type(trades)

    print("Analyzing weekend crypto performance...")
    weekend = analyze_weekend_crypto(trades)

    print("Analyzing by portfolio and type...")
    by_pf_type = analyze_by_portfolio_and_type(trades)

    print("Analyzing contribution to daily target...")
    contribution = analyze_contribution_to_daily_target(trades)

    print("Analyzing time distribution...")
    time_dist = analyze_time_distribution(trades)

    # Generate report
    print("\nGenerating report...")
    report = generate_report(by_type, weekend, by_pf_type, contribution, time_dist)

    # Save report
    output_dir = Path(__file__).resolve().parent.parent / "findings"
    output_dir.mkdir(parents=True, exist_ok=True)
    report_file = output_dir / "CRYPTO_VS_STOCKS.md"

    with open(report_file, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"  Report saved to: {report_file}")

    if args.export:
        csv_file = export_to_csv(by_type, output_dir)
        print(f"  CSV exported to: {csv_file}")

    # Print quick summary
    print("\n" + "=" * 70)
    print("QUICK SUMMARY")
    print("=" * 70)

    print("\nBy Asset Type:")
    for asset in ["crypto", "us_stock", "international", "leveraged"]:
        if asset in by_type:
            d = by_type[asset]
            print(
                f"  {asset:15} | {d['count']:3d} trades | WR: {d['win_rate']:5.1f}% | P&L: ${d['total_pnl']:>8.2f}"
            )

    print("\nWeekend Crypto:")
    we = weekend.get("weekend_entries", {})
    wd = weekend.get("weekday_entries", {})
    print(
        f"  Weekend entries: {we.get('count', 0)} trades, ${we.get('pnl', 0):.2f} P&L, {we.get('win_rate', 0):.1f}% WR"
    )
    print(
        f"  Weekday entries: {wd.get('count', 0)} trades, ${wd.get('pnl', 0):.2f} P&L, {wd.get('win_rate', 0):.1f}% WR"
    )

    print("\n" + "=" * 70)
    print("ANALYSIS COMPLETE")
    print("=" * 70)

    return 0


if __name__ == "__main__":
    sys.exit(main())
