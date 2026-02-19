#!/usr/bin/env python3
"""
Portfolio Performance Analysis Script
=====================================
Comprehensive analysis of AGG and REDDIT portfolios before elimination.
Compares performance against other portfolios and identifies reusable techniques.

Usage:
    python scripts/analyze_portfolio_performance.py              # Full analysis
    python scripts/analyze_portfolio_performance.py --export     # Export to CSV/JSON
    python scripts/analyze_portfolio_performance.py --archive    # Archive AGG/REDDIT data

Output:
    - Console: Detailed performance comparison
    - findings/PORTFOLIO_ANALYSIS.md: Markdown report
    - data/archive/agg_reddit_backup_YYYY-MM-DD.json: Backup (with --archive)
"""

import argparse
import json
import statistics
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict


def load_portfolio_data() -> Dict:
    """Load portfolio state from paper_trading_v3.json."""
    state_path = (
        Path(__file__).resolve().parent.parent / "data" / "paper_trading_v3.json"
    )

    if not state_path.exists():
        print(f"Error: {state_path} not found")
        return {}

    with open(state_path, encoding="utf-8") as f:
        return json.load(f)


def get_asset_type(symbol: str) -> str:
    """Determine asset type from symbol."""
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
        return "leveraged_etf"
    else:
        return "us_stock"


def analyze_portfolio_trades(portfolio_name: str, data: Dict) -> Dict:
    """Analyze trades for a single portfolio."""
    trades = data.get("trades_history", [])
    positions = data.get("position_details", [])

    if not trades:
        return {"name": portfolio_name, "trades": 0, "message": "No trades found"}

    # Basic stats
    total_pnl = sum(t.get("pnl", 0) for t in trades)
    wins = [t for t in trades if t.get("pnl", 0) > 0]
    losses = [t for t in trades if t.get("pnl", 0) <= 0]

    # Breakeven trades (±$0.50)
    breakeven_trades = [t for t in trades if -0.5 <= t.get("pnl", 0) <= 0.5]

    # Calculate hold times
    hold_times = []
    for trade in trades:
        try:
            entry = datetime.fromisoformat(trade.get("entry_time", ""))
            exit_t = datetime.fromisoformat(trade.get("exit_time", ""))
            hold_times.append((exit_t - entry).total_seconds() / 3600)  # hours
        except (ValueError, TypeError):
            pass

    # Analyze by asset type
    by_asset = defaultdict(lambda: {"count": 0, "pnl": 0, "wins": 0})
    for trade in trades:
        asset_type = get_asset_type(trade.get("symbol", ""))
        by_asset[asset_type]["count"] += 1
        by_asset[asset_type]["pnl"] += trade.get("pnl", 0)
        if trade.get("pnl", 0) > 0:
            by_asset[asset_type]["wins"] += 1

    # Analyze by exit reason
    by_exit = defaultdict(lambda: {"count": 0, "pnl": 0, "wins": 0})
    for trade in trades:
        reason = trade.get("exit_reason", "UNKNOWN").split(" ")[
            0
        ]  # Extract main reason
        by_exit[reason]["count"] += 1
        by_exit[reason]["pnl"] += trade.get("pnl", 0)
        if trade.get("pnl", 0) > 0:
            by_exit[reason]["wins"] += 1

    # Analyze by signal quality
    by_quality = defaultdict(lambda: {"count": 0, "pnl": 0, "wins": 0})
    for trade in trades:
        quality = trade.get("signal_quality", "UNKNOWN")
        by_quality[quality]["count"] += 1
        by_quality[quality]["pnl"] += trade.get("pnl", 0)
        if trade.get("pnl", 0) > 0:
            by_quality[quality]["wins"] += 1

    # Calculate profit factor
    gross_profit = sum(t.get("pnl", 0) for t in wins)
    gross_loss = abs(sum(t.get("pnl", 0) for t in losses))
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else float("inf")

    # Average win/loss
    avg_win = statistics.mean([t.get("pnl", 0) for t in wins]) if wins else 0
    avg_loss = statistics.mean([t.get("pnl", 0) for t in losses]) if losses else 0

    # Best and worst trades
    best_trade = max(trades, key=lambda t: t.get("pnl", 0)) if trades else None
    worst_trade = min(trades, key=lambda t: t.get("pnl", 0)) if trades else None

    # Score distribution
    scores = [t.get("signal_score", 0) for t in trades if t.get("signal_score")]
    avg_score = statistics.mean(scores) if scores else 0

    return {
        "name": portfolio_name,
        "equity": data.get("equity", 10000),
        "initial_capital": data.get("initial_capital", 10000),
        "total_pnl": total_pnl,
        "pnl_pct": (total_pnl / data.get("initial_capital", 10000)) * 100,
        "trades": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "breakeven_trades": len(breakeven_trades),
        "win_rate": (len(wins) / len(trades) * 100) if trades else 0,
        "profit_factor": profit_factor,
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "avg_win_loss_ratio": abs(avg_win / avg_loss)
        if avg_loss != 0
        else float("inf"),
        "max_drawdown": data.get("max_drawdown", 0),
        "total_commissions": data.get("total_commissions", 0),
        "open_positions": len(positions),
        "consecutive_losses": data.get("consecutive_losses", 0),
        "by_asset_type": dict(by_asset),
        "by_exit_reason": dict(by_exit),
        "by_quality": dict(by_quality),
        "hold_time_avg_hours": statistics.mean(hold_times) if hold_times else 0,
        "hold_time_median_hours": statistics.median(hold_times) if hold_times else 0,
        "avg_signal_score": avg_score,
        "best_trade": {
            "symbol": best_trade.get("symbol"),
            "pnl": best_trade.get("pnl"),
            "pnl_pct": best_trade.get("pnl_pct"),
            "exit_reason": best_trade.get("exit_reason"),
        }
        if best_trade
        else None,
        "worst_trade": {
            "symbol": worst_trade.get("symbol"),
            "pnl": worst_trade.get("pnl"),
            "pnl_pct": worst_trade.get("pnl_pct"),
            "exit_reason": worst_trade.get("exit_reason"),
        }
        if worst_trade
        else None,
    }


def compare_same_signals(data: Dict) -> Dict:
    """Find trades where multiple portfolios traded the same symbol at similar times."""
    all_trades = []

    for pf_name, pf_data in data.items():
        if isinstance(pf_data, dict) and "trades_history" in pf_data:
            for trade in pf_data.get("trades_history", []):
                trade["_portfolio"] = pf_name
                try:
                    trade["_entry_dt"] = datetime.fromisoformat(
                        trade.get("entry_time", "")
                    )
                except (ValueError, TypeError):
                    continue
                all_trades.append(trade)

    # Group by symbol and date
    by_symbol_date = defaultdict(list)
    for trade in all_trades:
        if "_entry_dt" in trade:
            key = (trade.get("symbol", ""), trade["_entry_dt"].date())
            by_symbol_date[key].append(trade)

    # Find overlapping trades
    overlaps = []
    for (symbol, date), trades in by_symbol_date.items():
        if len(trades) > 1:
            portfolios = {t["_portfolio"] for t in trades}
            if "aggressive" in portfolios or "reddit" in portfolios:
                overlaps.append(
                    {
                        "symbol": symbol,
                        "date": str(date),
                        "portfolios": list(portfolios),
                        "trades": [
                            {
                                "portfolio": t["_portfolio"],
                                "pnl": t.get("pnl", 0),
                                "direction": t.get("direction"),
                                "exit_reason": t.get("exit_reason"),
                            }
                            for t in trades
                        ],
                    }
                )

    # Analyze AGG/REDDIT performance vs others on same signals
    agg_better = 0
    agg_worse = 0
    reddit_better = 0
    reddit_worse = 0

    for overlap in overlaps:
        trades_by_pf = {t["portfolio"]: t for t in overlap["trades"]}

        if "aggressive" in trades_by_pf:
            agg_pnl = trades_by_pf["aggressive"]["pnl"]
            others = [t["pnl"] for p, t in trades_by_pf.items() if p != "aggressive"]
            if others:
                avg_other = statistics.mean(others)
                if agg_pnl > avg_other:
                    agg_better += 1
                else:
                    agg_worse += 1

        if "reddit" in trades_by_pf:
            reddit_pnl = trades_by_pf["reddit"]["pnl"]
            others = [t["pnl"] for p, t in trades_by_pf.items() if p != "reddit"]
            if others:
                avg_other = statistics.mean(others)
                if reddit_pnl > avg_other:
                    reddit_better += 1
                else:
                    reddit_worse += 1

    return {
        "total_overlaps": len(overlaps),
        "agg_outperformed": agg_better,
        "agg_underperformed": agg_worse,
        "reddit_outperformed": reddit_better,
        "reddit_underperformed": reddit_worse,
        "examples": overlaps[:10],  # First 10 examples
    }


def analyze_reddit_techniques(data: Dict) -> Dict:
    """Analyze which Reddit-specific techniques (ORB, SMA+MACD) contributed to trades."""
    reddit_data = data.get("reddit", {})
    trades = reddit_data.get("trades_history", [])

    if not trades:
        return {"message": "No Reddit trades found"}

    # Try to categorize trades by technique (based on entry time and symbol characteristics)
    orb_trades = []  # Trades entered in first 2 hours of market open
    other_trades = []

    for trade in trades:
        try:
            entry = datetime.fromisoformat(trade.get("entry_time", ""))
            # ORB is typically first 2 hours
            if entry.hour < 12:  # Rough approximation
                orb_trades.append(trade)
            else:
                other_trades.append(trade)
        except (ValueError, TypeError):
            other_trades.append(trade)

    orb_pnl = sum(t.get("pnl", 0) for t in orb_trades)
    orb_wins = sum(1 for t in orb_trades if t.get("pnl", 0) > 0)

    other_pnl = sum(t.get("pnl", 0) for t in other_trades)
    other_wins = sum(1 for t in other_trades if t.get("pnl", 0) > 0)

    return {
        "total_trades": len(trades),
        "orb_approximation": {
            "count": len(orb_trades),
            "pnl": orb_pnl,
            "win_rate": (orb_wins / len(orb_trades) * 100) if orb_trades else 0,
        },
        "other_times": {
            "count": len(other_trades),
            "pnl": other_pnl,
            "win_rate": (other_wins / len(other_trades) * 100) if other_trades else 0,
        },
        "recommendation": "Consider migrating ORB to SMART/CARVER if ORB shows positive edge",
    }


def generate_report(analyses: Dict, overlaps: Dict, reddit_tech: Dict) -> str:
    """Generate markdown report."""
    lines = [
        "# Portfolio Performance Analysis Report",
        f"\n**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "\n---\n",
        "## Executive Summary\n",
        "This analysis compares AGGRESSIVE and REDDIT portfolios against CON/HYB/SMT/CVR to inform the decision to eliminate them.\n",
    ]

    # Ranking table
    lines.append("## Portfolio Ranking (by Total P&L)\n")
    lines.append("| Rank | Portfolio | P&L | Win Rate | Trades | Profit Factor |")
    lines.append("|------|-----------|-----|----------|--------|---------------|")

    sorted_portfolios = sorted(
        [a for a in analyses.values() if isinstance(a, dict) and "total_pnl" in a],
        key=lambda x: x["total_pnl"],
        reverse=True,
    )

    for i, pf in enumerate(sorted_portfolios, 1):
        emoji = "🔴" if pf["name"] in ["aggressive", "reddit"] else "🟢"
        pf_value = pf["profit_factor"]
        pf_str = f"{pf_value:.2f}" if pf_value != float("inf") else "∞"
        lines.append(
            f"| {i} {emoji} | {pf['name'].upper()} | ${pf['total_pnl']:.2f} | {pf['win_rate']:.1f}% | {pf['trades']} | {pf_str} |"
        )

    lines.append("")

    # AGGRESSIVE Analysis
    if "aggressive" in analyses:
        agg = analyses["aggressive"]
        lines.append("\n## AGGRESSIVE Portfolio Deep Dive\n")
        lines.append(
            f"- **Total P&L:** ${agg['total_pnl']:.2f} ({agg['pnl_pct']:.2f}%)"
        )
        lines.append(
            f"- **Win Rate:** {agg['win_rate']:.1f}% ({agg['wins']}W / {agg['losses']}L)"
        )
        lines.append(
            f"- **Avg Win:** ${agg['avg_win']:.2f} | **Avg Loss:** ${agg['avg_loss']:.2f}"
        )
        lines.append(f"- **Win/Loss Ratio:** {agg['avg_win_loss_ratio']:.2f}")
        lines.append(f"- **Max Drawdown:** {agg['max_drawdown']:.2f}%")
        lines.append(f"- **Commissions:** ${agg['total_commissions']:.2f}")

        if agg.get("best_trade"):
            lines.append(
                f"\n**Best Trade:** {agg['best_trade']['symbol']} → ${agg['best_trade']['pnl']:.2f}"
            )
        if agg.get("worst_trade"):
            lines.append(
                f"**Worst Trade:** {agg['worst_trade']['symbol']} → ${agg['worst_trade']['pnl']:.2f}"
            )

        lines.append("\n### By Asset Type")
        lines.append("| Asset Type | Trades | P&L | Win Rate |")
        lines.append("|------------|--------|-----|----------|")
        for asset, data in agg.get("by_asset_type", {}).items():
            wr = (data["wins"] / data["count"] * 100) if data["count"] > 0 else 0
            lines.append(
                f"| {asset} | {data['count']} | ${data['pnl']:.2f} | {wr:.1f}% |"
            )

    # REDDIT Analysis
    if "reddit" in analyses:
        reddit = analyses["reddit"]
        lines.append("\n## REDDIT Portfolio Deep Dive\n")
        lines.append(
            f"- **Total P&L:** ${reddit['total_pnl']:.2f} ({reddit['pnl_pct']:.2f}%)"
        )
        lines.append(
            f"- **Win Rate:** {reddit['win_rate']:.1f}% ({reddit['wins']}W / {reddit['losses']}L)"
        )
        lines.append(
            f"- **Avg Win:** ${reddit['avg_win']:.2f} | **Avg Loss:** ${reddit['avg_loss']:.2f}"
        )
        lines.append(f"- **Win/Loss Ratio:** {reddit['avg_win_loss_ratio']:.2f}")

        if reddit.get("best_trade"):
            lines.append(
                f"\n**Best Trade:** {reddit['best_trade']['symbol']} → ${reddit['best_trade']['pnl']:.2f}"
            )
        if reddit.get("worst_trade"):
            lines.append(
                f"**Worst Trade:** {reddit['worst_trade']['symbol']} → ${reddit['worst_trade']['pnl']:.2f}"
            )

    # Same-Signal Comparison
    lines.append("\n## Same-Signal Comparison\n")
    lines.append(
        f"Found **{overlaps['total_overlaps']}** instances where AGG/REDDIT traded the same symbol as other portfolios.\n"
    )
    lines.append("| Portfolio | Outperformed Others | Underperformed |")
    lines.append("|-----------|---------------------|----------------|")
    lines.append(
        f"| AGGRESSIVE | {overlaps['agg_outperformed']} | {overlaps['agg_underperformed']} |"
    )
    lines.append(
        f"| REDDIT | {overlaps['reddit_outperformed']} | {overlaps['reddit_underperformed']} |"
    )

    # Reddit Techniques
    lines.append("\n## Reddit Technique Analysis\n")
    lines.append(
        f"**ORB-like trades (morning entries):** {reddit_tech.get('orb_approximation', {}).get('count', 0)} trades, ${reddit_tech.get('orb_approximation', {}).get('pnl', 0):.2f} P&L"
    )
    lines.append(
        f"**Other trades:** {reddit_tech.get('other_times', {}).get('count', 0)} trades, ${reddit_tech.get('other_times', {}).get('pnl', 0):.2f} P&L"
    )

    # Recommendations
    lines.append("\n---\n")
    lines.append("## Recommendations\n")

    # Decision based on actual data
    agg_data = analyses.get("aggressive", {})
    reddit_data_analysis = analyses.get("reddit", {})

    if reddit_data_analysis.get("total_pnl", 0) < 0:
        lines.append(
            "✅ **REDDIT removal recommended** - Only portfolio with negative P&L"
        )
    else:
        lines.append("⚠️ **REDDIT removal debatable** - P&L is positive")

    if agg_data.get("total_pnl", 0) > 0:
        lines.append(
            f"⚠️ **AGGRESSIVE removal debatable** - P&L is positive (${agg_data.get('total_pnl', 0):.2f})"
        )
    else:
        lines.append("✅ **AGGRESSIVE removal recommended** - P&L is negative")

    lines.append("\n### Techniques to Consider Migrating:")
    lines.append(
        "1. **ORB (Opening Range Breakout)** - Test adding to SMART/CARVER if ORB-specific trades show edge"
    )
    lines.append("2. **Market Structure (HH/HL)** - Already partially in UnifiedScorer")
    lines.append("3. **SMA10+MACD** - Could complement existing momentum scoring")

    return "\n".join(lines)


def archive_portfolios(data: Dict, output_dir: Path) -> str:
    """Archive AGG and REDDIT portfolio data."""
    output_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    archive_file = output_dir / f"agg_reddit_backup_{timestamp}.json"

    archive_data = {
        "archived_at": datetime.now().isoformat(),
        "reason": "Portfolio elimination analysis",
        "portfolios": {
            "aggressive": data.get("aggressive", {}),
            "reddit": data.get("reddit", {}),
        },
    }

    with open(archive_file, "w", encoding="utf-8") as f:
        json.dump(archive_data, f, indent=2, default=str)

    return str(archive_file)


def export_to_csv(analyses: Dict, output_dir: Path) -> str:
    """Export analysis to CSV for external tools."""
    output_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    csv_file = output_dir / f"portfolio_comparison_{timestamp}.csv"

    headers = [
        "Portfolio",
        "Total_PnL",
        "Win_Rate",
        "Trades",
        "Wins",
        "Losses",
        "Profit_Factor",
        "Avg_Win",
        "Avg_Loss",
        "Max_Drawdown",
        "Commissions",
    ]

    with open(csv_file, "w", encoding="utf-8") as f:
        f.write(",".join(headers) + "\n")

        for name, analysis in analyses.items():
            if isinstance(analysis, dict) and "total_pnl" in analysis:
                pf_val = analysis.get("profit_factor", 0)
                pf_str = f"{pf_val:.4f}" if pf_val != float("inf") else "999999"
                row = [
                    name.upper(),
                    f"{analysis.get('total_pnl', 0):.2f}",
                    f"{analysis.get('win_rate', 0):.2f}",
                    str(analysis.get("trades", 0)),
                    str(analysis.get("wins", 0)),
                    str(analysis.get("losses", 0)),
                    pf_str,
                    f"{analysis.get('avg_win', 0):.2f}",
                    f"{analysis.get('avg_loss', 0):.2f}",
                    f"{analysis.get('max_drawdown', 0):.4f}",
                    f"{analysis.get('total_commissions', 0):.2f}",
                ]
                f.write(",".join(row) + "\n")

    return str(csv_file)


def main():
    parser = argparse.ArgumentParser(description="Portfolio Performance Analysis")
    parser.add_argument("--export", action="store_true", help="Export to CSV")
    parser.add_argument(
        "--archive", action="store_true", help="Archive AGG/REDDIT data"
    )
    parser.add_argument(
        "--json", action="store_true", help="Export full analysis as JSON"
    )
    args = parser.parse_args()

    print("=" * 70)
    print("PORTFOLIO PERFORMANCE ANALYSIS - Pre-Elimination Report")
    print("=" * 70)
    print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()

    # Load data
    print("Loading portfolio data...")
    data = load_portfolio_data()

    if not data:
        print("Error: No portfolio data found")
        return 1

    # Analyze each portfolio
    print("Analyzing portfolios...")
    analyses = {}
    # C9 FIX: 4 portfolios (AGGRESSIVE and REDDIT eliminated 2026-01-22)
    portfolio_names = ["conservative", "hybrid", "smart", "carver"]

    for name in portfolio_names:
        if name in data:
            analyses[name] = analyze_portfolio_trades(name, data[name])
            print(f"  [OK] {name.upper()}: {analyses[name].get('trades', 0)} trades")

    # Compare overlapping signals
    print("Analyzing overlapping signals...")
    overlaps = compare_same_signals(data)
    print(f"  Found {overlaps['total_overlaps']} overlapping trade scenarios")

    # Analyze Reddit-specific techniques
    print("Analyzing Reddit techniques...")
    reddit_tech = analyze_reddit_techniques(data)

    # Generate report
    print("\nGenerating report...")
    report = generate_report(analyses, overlaps, reddit_tech)

    # Save report
    output_dir = Path(__file__).resolve().parent.parent / "findings"
    output_dir.mkdir(parents=True, exist_ok=True)
    report_file = output_dir / "PORTFOLIO_ANALYSIS.md"

    with open(report_file, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"  Report saved to: {report_file}")

    # Optional exports
    archive_dir = Path(__file__).resolve().parent.parent / "data" / "archive"

    if args.archive:
        archive_file = archive_portfolios(data, archive_dir)
        print(f"  Archive saved to: {archive_file}")

    if args.export:
        csv_file = export_to_csv(analyses, output_dir)
        print(f"  CSV exported to: {csv_file}")

    if args.json:
        json_file = (
            output_dir
            / f'portfolio_analysis_{datetime.now().strftime("%Y-%m-%d")}.json'
        )
        with open(json_file, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "analyses": analyses,
                    "overlaps": overlaps,
                    "reddit_techniques": reddit_tech,
                    "generated_at": datetime.now().isoformat(),
                },
                f,
                indent=2,
                default=str,
            )
        print(f"  JSON exported to: {json_file}")

    # Print summary
    print("\n" + "=" * 70)
    print("QUICK SUMMARY")
    print("=" * 70)

    # Sort by P&L
    sorted_pf = sorted(
        [
            (n, a)
            for n, a in analyses.items()
            if isinstance(a, dict) and "total_pnl" in a
        ],
        key=lambda x: x[1]["total_pnl"],
        reverse=True,
    )

    print("\nRanking by Total P&L:")
    for i, (name, analysis) in enumerate(sorted_pf, 1):
        marker = " <-- ELIMINATE" if name in ["aggressive", "reddit"] else ""
        pnl = analysis.get("total_pnl", 0)
        sign = "+" if pnl >= 0 else ""
        print(
            f"  {i}. {name.upper():12} ${sign}{pnl:>8.2f}  WR:{analysis.get('win_rate', 0):>5.1f}%  ({analysis.get('trades', 0)} trades){marker}"
        )

    print("\n" + "=" * 70)
    print("ANALYSIS COMPLETE")
    print("=" * 70)
    print("\nNext steps:")
    print("  1. Review findings/PORTFOLIO_ANALYSIS.md")
    print("  2. Run with --archive to backup data before elimination")
    print("  3. Proceed with portfolio removal if analysis supports decision")

    return 0


if __name__ == "__main__":
    sys.exit(main())
