#!/usr/bin/env python3
"""
Trade Pattern Analysis Script
=============================
Analyze historical trades to identify patterns and optimize trading.

Usage:
    python scripts/analyze_trade_patterns.py              # Analyze all trades
    python scripts/analyze_trade_patterns.py --portfolio SMART  # Specific portfolio
    python scripts/analyze_trade_patterns.py --days 30    # Last 30 days only
"""

import argparse
import json
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path


def load_decisions(days: int = 90) -> list[dict]:
    """Load decisions from v4_decisions.jsonl."""
    decisions_path = (
        Path(__file__).resolve().parent.parent / "data" / "v4_decisions.jsonl"
    )

    if not decisions_path.exists():
        print(f"Warning: {decisions_path} not found")
        return []

    cutoff = datetime.now() - timedelta(days=days)
    decisions = []

    with open(decisions_path) as f:
        for line in f:
            try:
                decision = json.loads(line.strip())
                # Parse timestamp
                ts_str = decision.get("timestamp", "")
                if ts_str:
                    try:
                        ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                        if ts.replace(tzinfo=None) >= cutoff:
                            decision["_datetime"] = ts
                            decisions.append(decision)
                    except ValueError:
                        pass
            except json.JSONDecodeError:
                continue

    return decisions


def load_portfolio_state() -> dict:
    """Load current portfolio state from paper_trading_v4.json."""
    state_path = (
        Path(__file__).resolve().parent.parent / "data" / "paper_trading_v4.json"
    )

    if not state_path.exists():
        return {}

    with open(state_path) as f:
        return json.load(f)


def extract_trades(state: dict) -> list[dict]:
    """Extract trades from portfolio state (V4 dict-keyed format)."""
    trades = []

    for pf_name in ["conservative", "hybrid", "smart", "carver", "max"]:
        pf_data = state.get(pf_name, {})
        if not isinstance(pf_data, dict):
            continue

        for trade in pf_data.get("trades_history", []):
            trade_copy = trade.copy()
            trade_copy["portfolio"] = pf_name.upper()
            # Parse entry/exit times
            try:
                trade_copy["_entry_dt"] = datetime.fromisoformat(
                    trade.get("entry_time", "")
                )
                trade_copy["_exit_dt"] = datetime.fromisoformat(
                    trade.get("exit_time", "")
                )
            except (ValueError, TypeError):
                pass
            trades.append(trade_copy)

    return trades


def analyze_by_hour(trades: list[dict]) -> dict:
    """Analyze win rate by hour of day."""
    by_hour = defaultdict(lambda: {"wins": 0, "losses": 0, "total_pnl": 0.0})

    for trade in trades:
        if "_entry_dt" not in trade:
            continue

        hour = trade["_entry_dt"].hour
        pnl = trade.get("pnl", 0)

        if pnl > 0:
            by_hour[hour]["wins"] += 1
        else:
            by_hour[hour]["losses"] += 1
        by_hour[hour]["total_pnl"] += pnl

    # Calculate win rates
    results = {}
    for hour in sorted(by_hour.keys()):
        data = by_hour[hour]
        total = data["wins"] + data["losses"]
        win_rate = (data["wins"] / total * 100) if total > 0 else 0
        results[hour] = {
            "trades": total,
            "wins": data["wins"],
            "losses": data["losses"],
            "win_rate": win_rate,
            "total_pnl": data["total_pnl"],
            "avg_pnl": data["total_pnl"] / total if total > 0 else 0,
        }

    return results


def analyze_by_day_of_week(trades: list[dict]) -> dict:
    """Analyze win rate by day of week."""
    days = [
        "Monday",
        "Tuesday",
        "Wednesday",
        "Thursday",
        "Friday",
        "Saturday",
        "Sunday",
    ]
    by_day = defaultdict(lambda: {"wins": 0, "losses": 0, "total_pnl": 0.0})

    for trade in trades:
        if "_entry_dt" not in trade:
            continue

        day_idx = trade["_entry_dt"].weekday()
        day_name = days[day_idx]
        pnl = trade.get("pnl", 0)

        if pnl > 0:
            by_day[day_name]["wins"] += 1
        else:
            by_day[day_name]["losses"] += 1
        by_day[day_name]["total_pnl"] += pnl

    # Calculate win rates
    results = {}
    for day in days:
        if day in by_day:
            data = by_day[day]
            total = data["wins"] + data["losses"]
            win_rate = (data["wins"] / total * 100) if total > 0 else 0
            results[day] = {
                "trades": total,
                "wins": data["wins"],
                "losses": data["losses"],
                "win_rate": win_rate,
                "total_pnl": data["total_pnl"],
                "avg_pnl": data["total_pnl"] / total if total > 0 else 0,
            }

    return results


def analyze_by_portfolio(trades: list[dict]) -> dict:
    """Analyze performance by portfolio."""
    by_portfolio = defaultdict(
        lambda: {"wins": 0, "losses": 0, "total_pnl": 0.0, "trades": []}
    )

    for trade in trades:
        portfolio = trade.get("portfolio", "UNKNOWN")
        pnl = trade.get("pnl", 0)

        if pnl > 0:
            by_portfolio[portfolio]["wins"] += 1
        else:
            by_portfolio[portfolio]["losses"] += 1
        by_portfolio[portfolio]["total_pnl"] += pnl
        by_portfolio[portfolio]["trades"].append(trade)

    # Calculate stats
    results = {}
    for portfolio, data in by_portfolio.items():
        total = data["wins"] + data["losses"]
        win_rate = (data["wins"] / total * 100) if total > 0 else 0

        # Calculate avg win/loss
        wins_pnl = [t["pnl"] for t in data["trades"] if t.get("pnl", 0) > 0]
        losses_pnl = [t["pnl"] for t in data["trades"] if t.get("pnl", 0) <= 0]

        avg_win = sum(wins_pnl) / len(wins_pnl) if wins_pnl else 0
        avg_loss = sum(losses_pnl) / len(losses_pnl) if losses_pnl else 0

        results[portfolio] = {
            "trades": total,
            "wins": data["wins"],
            "losses": data["losses"],
            "win_rate": win_rate,
            "total_pnl": data["total_pnl"],
            "avg_pnl": data["total_pnl"] / total if total > 0 else 0,
            "avg_win": avg_win,
            "avg_loss": avg_loss,
            "profit_factor": abs(sum(wins_pnl) / sum(losses_pnl))
            if losses_pnl and sum(losses_pnl) != 0
            else 0,
        }

    return results


def analyze_by_asset_type(trades: list[dict]) -> dict:
    """Analyze performance by asset type (crypto vs stocks)."""
    by_type = defaultdict(lambda: {"wins": 0, "losses": 0, "total_pnl": 0.0})

    for trade in trades:
        symbol = trade.get("symbol", "")
        asset_type = "crypto" if "-USD" in symbol else "stock"
        pnl = trade.get("pnl", 0)

        if pnl > 0:
            by_type[asset_type]["wins"] += 1
        else:
            by_type[asset_type]["losses"] += 1
        by_type[asset_type]["total_pnl"] += pnl

    # Calculate win rates
    results = {}
    for asset_type, data in by_type.items():
        total = data["wins"] + data["losses"]
        win_rate = (data["wins"] / total * 100) if total > 0 else 0
        results[asset_type] = {
            "trades": total,
            "wins": data["wins"],
            "losses": data["losses"],
            "win_rate": win_rate,
            "total_pnl": data["total_pnl"],
            "avg_pnl": data["total_pnl"] / total if total > 0 else 0,
        }

    return results


def analyze_hold_time(trades: list[dict]) -> dict:
    """Analyze average hold time by outcome."""
    winners = []
    losers = []

    for trade in trades:
        if "_entry_dt" not in trade or "_exit_dt" not in trade:
            continue

        hold_hours = (trade["_exit_dt"] - trade["_entry_dt"]).total_seconds() / 3600
        pnl = trade.get("pnl", 0)

        if pnl > 0:
            winners.append(hold_hours)
        else:
            losers.append(hold_hours)

    return {
        "avg_hold_winners_hours": sum(winners) / len(winners) if winners else 0,
        "avg_hold_losers_hours": sum(losers) / len(losers) if losers else 0,
        "median_hold_winners_hours": sorted(winners)[len(winners) // 2]
        if winners
        else 0,
        "median_hold_losers_hours": sorted(losers)[len(losers) // 2] if losers else 0,
        "total_winners": len(winners),
        "total_losers": len(losers),
    }


def analyze_exit_reasons(trades: list[dict]) -> dict:
    """Analyze distribution of exit reasons."""
    by_reason = defaultdict(lambda: {"count": 0, "total_pnl": 0.0, "wins": 0})

    for trade in trades:
        reason = trade.get("exit_reason", "UNKNOWN")
        pnl = trade.get("pnl", 0)

        by_reason[reason]["count"] += 1
        by_reason[reason]["total_pnl"] += pnl
        if pnl > 0:
            by_reason[reason]["wins"] += 1

    results = {}
    for reason, data in by_reason.items():
        win_rate = (data["wins"] / data["count"] * 100) if data["count"] > 0 else 0
        results[reason] = {
            "count": data["count"],
            "total_pnl": data["total_pnl"],
            "avg_pnl": data["total_pnl"] / data["count"] if data["count"] > 0 else 0,
            "win_rate": win_rate,
        }

    return results


def save_results(results: dict, output_path: Path) -> None:
    """Save analysis results to markdown file."""
    with open(output_path, "w") as f:
        f.write("# Trade Pattern Analysis\n\n")
        f.write(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        f.write("---\n\n")

        # Summary
        f.write("## Summary\n\n")
        f.write(f"- Total trades analyzed: **{results.get('total_trades', 0)}**\n")
        f.write(f"- Analysis period: {results.get('period_days', 90)} days\n\n")

        # By Portfolio
        if "by_portfolio" in results:
            f.write("## Performance by Portfolio\n\n")
            f.write(
                "| Portfolio | Trades | Win Rate | Total P&L | Avg P&L | Profit Factor |\n"
            )
            f.write(
                "|-----------|--------|----------|-----------|---------|---------------|\n"
            )
            for portfolio, data in sorted(results["by_portfolio"].items()):
                f.write(
                    f"| {portfolio} | {data['trades']} | {data['win_rate']:.1f}% | ${data['total_pnl']:.2f} | ${data['avg_pnl']:.2f} | {data['profit_factor']:.2f} |\n"
                )
            f.write("\n")

        # By Asset Type
        if "by_asset_type" in results:
            f.write("## Performance by Asset Type\n\n")
            f.write("| Type | Trades | Win Rate | Total P&L | Avg P&L |\n")
            f.write("|------|--------|----------|-----------|--------|\n")
            for asset_type, data in results["by_asset_type"].items():
                f.write(
                    f"| {asset_type.capitalize()} | {data['trades']} | {data['win_rate']:.1f}% | ${data['total_pnl']:.2f} | ${data['avg_pnl']:.2f} |\n"
                )
            f.write("\n")

        # By Day of Week
        if "by_day" in results:
            f.write("## Performance by Day of Week\n\n")
            f.write("| Day | Trades | Win Rate | Total P&L | Avg P&L |\n")
            f.write("|-----|--------|----------|-----------|--------|\n")
            for day, data in results["by_day"].items():
                f.write(
                    f"| {day} | {data['trades']} | {data['win_rate']:.1f}% | ${data['total_pnl']:.2f} | ${data['avg_pnl']:.2f} |\n"
                )
            f.write("\n")

        # By Hour
        if "by_hour" in results and results["by_hour"]:
            f.write("## Performance by Hour (Entry Time)\n\n")
            f.write("| Hour | Trades | Win Rate | Total P&L |\n")
            f.write("|------|--------|----------|-----------|\n")
            for hour, data in sorted(results["by_hour"].items()):
                f.write(
                    f"| {hour:02d}:00 | {data['trades']} | {data['win_rate']:.1f}% | ${data['total_pnl']:.2f} |\n"
                )
            f.write("\n")

        # Hold Time
        if "hold_time" in results:
            f.write("## Hold Time Analysis\n\n")
            ht = results["hold_time"]
            f.write("| Metric | Winners | Losers |\n")
            f.write("|--------|---------|--------|\n")
            f.write(f"| Count | {ht['total_winners']} | {ht['total_losers']} |\n")
            f.write(
                f"| Avg Hold (hours) | {ht['avg_hold_winners_hours']:.1f} | {ht['avg_hold_losers_hours']:.1f} |\n"
            )
            f.write(
                f"| Median Hold (hours) | {ht['median_hold_winners_hours']:.1f} | {ht['median_hold_losers_hours']:.1f} |\n"
            )
            f.write("\n")

        # Exit Reasons
        if "exit_reasons" in results:
            f.write("## Exit Reason Distribution\n\n")
            f.write("| Exit Reason | Count | Win Rate | Avg P&L |\n")
            f.write("|-------------|-------|----------|--------|\n")
            for reason, data in sorted(
                results["exit_reasons"].items(), key=lambda x: -x[1]["count"]
            ):
                f.write(
                    f"| {reason} | {data['count']} | {data['win_rate']:.1f}% | ${data['avg_pnl']:.2f} |\n"
                )
            f.write("\n")

        # Recommendations
        f.write("---\n\n")
        f.write("## Recommendations\n\n")

        # Best day
        if "by_day" in results and results["by_day"]:
            best_day = max(
                results["by_day"].items(), key=lambda x: x[1].get("win_rate", 0)
            )
            worst_day = min(
                results["by_day"].items(), key=lambda x: x[1].get("win_rate", 100)
            )
            f.write(
                f"- **Best day:** {best_day[0]} ({best_day[1]['win_rate']:.1f}% win rate)\n"
            )
            f.write(
                f"- **Worst day:** {worst_day[0]} ({worst_day[1]['win_rate']:.1f}% win rate)\n"
            )

        # Best portfolio
        if "by_portfolio" in results and results["by_portfolio"]:
            best_pf = max(
                results["by_portfolio"].items(),
                key=lambda x: x[1].get("profit_factor", 0),
            )
            f.write(
                f"- **Best portfolio:** {best_pf[0]} (PF: {best_pf[1]['profit_factor']:.2f})\n"
            )

        f.write("\n")

    print(f"\nResults saved to: {output_path}")


def main():
    parser = argparse.ArgumentParser(description="Trade Pattern Analysis")
    parser.add_argument("--portfolio", type=str, help="Filter by portfolio name")
    parser.add_argument("--days", type=int, default=90, help="Analysis period in days")
    args = parser.parse_args()

    print("=" * 60)
    print("TRADE PATTERN ANALYSIS")
    print("=" * 60)
    print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Period: Last {args.days} days")

    # Load data
    print("\nLoading data...")
    state = load_portfolio_state()
    trades = extract_trades(state)

    if args.portfolio:
        trades = [
            t
            for t in trades
            if t.get("portfolio", "").upper() == args.portfolio.upper()
        ]
        print(f"Filtered to {args.portfolio}: {len(trades)} trades")
    else:
        print(f"Total trades: {len(trades)}")

    if not trades:
        print("No trades found for analysis.")
        return

    # Run analyses
    results = {
        "total_trades": len(trades),
        "period_days": args.days,
        "by_portfolio": analyze_by_portfolio(trades),
        "by_asset_type": analyze_by_asset_type(trades),
        "by_day": analyze_by_day_of_week(trades),
        "by_hour": analyze_by_hour(trades),
        "hold_time": analyze_hold_time(trades),
        "exit_reasons": analyze_exit_reasons(trades),
    }

    # Print summary
    print("\n" + "-" * 60)
    print("QUICK SUMMARY")
    print("-" * 60)

    for portfolio, data in results["by_portfolio"].items():
        print(
            f"  {portfolio}: {data['trades']} trades, {data['win_rate']:.1f}% WR, ${data['total_pnl']:.2f} P&L"
        )

    # Save results
    output_path = (
        Path(__file__).resolve().parent.parent / "findings" / "TRADE_PATTERNS.md"
    )
    save_results(results, output_path)

    print("\n" + "=" * 60)
    print("ANALYSIS COMPLETE")
    print("=" * 60)


if __name__ == "__main__":
    main()
