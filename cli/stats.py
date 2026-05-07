#!/usr/bin/env python3
"""
Trade Statistics Command
========================
Comprehensive trade statistics by day, portfolio, and region.

Usage:
    python cli/stats.py              # Full stats (default)
    python cli/stats.py --summary    # Summary only
    python cli/stats.py --portfolio CON  # Single portfolio
    python cli/stats.py --region     # Region breakdown
    python cli/stats.py --daily      # Daily breakdown
    python cli/stats.py --json       # JSON output
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# =============================================================================
# SYMBOL CLASSIFICATION
# =============================================================================


def classify_symbol(symbol: str) -> str:
    """Classify symbol into a region (US, EU, ASIA, or CRYPTO)."""
    if symbol.endswith("-USD"):
        return "CRYPTO"
    if any(
        symbol.endswith(s)
        for s in [
            ".L",
            ".MC",
            ".PA",
            ".MI",
            ".DE",
            ".AS",
            ".SW",
            ".CO",
            ".ST",
            ".OL",
            ".HE",
            ".LS",
            ".AT",
        ]
    ):
        return "EU"
    if any(symbol.endswith(s) for s in [".T", ".HK", ".SI", ".NS", ".KS", ".AX", ".TW"]):
        return "ASIA"
    return "US"


# =============================================================================
# STATISTICS CALCULATION
# =============================================================================


def calc_stats(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """Calculate comprehensive statistics for a list of trades."""
    if not trades:
        return {
            "trades": 0,
            "pnl": 0,
            "wr": 0,
            "max_win": 0,
            "max_loss": 0,
            "longs": 0,
            "shorts": 0,
            "wr_long": 0,
            "wr_short": 0,
            "pnl_long": 0,
            "pnl_short": 0,
            "wins": 0,
            "losses": 0,
        }

    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] <= 0]
    longs = [t for t in trades if t["direction"] == "long"]
    shorts = [t for t in trades if t["direction"] == "short"]
    long_wins = [t for t in longs if t["pnl"] > 0]
    short_wins = [t for t in shorts if t["pnl"] > 0]

    pnls = [t["pnl"] for t in trades]

    return {
        "trades": len(trades),
        "pnl": sum(pnls),
        "wr": len(wins) / len(trades) * 100 if trades else 0,
        "max_win": max(pnls) if pnls else 0,
        "max_loss": min(pnls) if pnls else 0,
        "longs": len(longs),
        "shorts": len(shorts),
        "wr_long": len(long_wins) / len(longs) * 100 if longs else 0,
        "wr_short": len(short_wins) / len(shorts) * 100 if shorts else 0,
        "pnl_long": sum(t["pnl"] for t in longs),
        "pnl_short": sum(t["pnl"] for t in shorts),
        "wins": len(wins),
        "losses": len(losses),
    }


def calc_region_stats(trades: list[dict[str, Any]], region: str) -> dict[str, Any]:
    """Calculate statistics for a specific region."""
    region_trades = [t for t in trades if t.get("region") == region]
    if not region_trades:
        return {"trades": 0, "wins": 0, "losses": 0, "pnl": 0, "longs": 0, "shorts": 0}

    wins = [t for t in region_trades if t["pnl"] > 0]
    losses = [t for t in region_trades if t["pnl"] <= 0]
    longs = [t for t in region_trades if t["direction"] == "long"]
    shorts = [t for t in region_trades if t["direction"] == "short"]

    return {
        "trades": len(region_trades),
        "wins": len(wins),
        "losses": len(losses),
        "pnl": sum(t["pnl"] for t in region_trades),
        "longs": len(longs),
        "shorts": len(shorts),
    }


# =============================================================================
# DATA LOADING
# =============================================================================


def load_trades() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Load all trades and portfolio state from V4-DB (data/trading.db).

    Returns:
        Tuple of (all_trades, portfolio_state) where portfolio_state maps
        portfolio short name (CON/HYB/SMT/CVR/MAX) to its saved state dict.
    """
    from src.paper_trading._legacy_adapters import load_legacy_state_via_sm
    from src.paper_trading.state_manager import StateManager
    from src.persistence.trading_db import TradingDB

    base = Path(__file__).parent.parent / "data"
    db_path = base / "trading.db"
    if not db_path.exists():
        print(f"Error: {db_path} not found")
        sys.exit(1)

    db = TradingDB(path=db_path)
    try:
        sm = StateManager(
            state_file=base / "paper_trading_v4.json",
            decisions_file=base / "v4_decisions.jsonl",
            signals_file=base / "v4_signals.json",
            trading_db=db,
        )
        state = load_legacy_state_via_sm(sm, initial_capital=10000.0)
    finally:
        db.close()

    pf_name_map = {
        "conservative": "CON",
        "hybrid": "HYB",
        "smart": "SMT",
        "carver": "CVR",
        "max": "MAX",
    }

    all_trades = []
    portfolio_state = {}
    for portfolio_name, short_name in pf_name_map.items():
        portfolio_data = state["portfolios"].get(portfolio_name, {})
        portfolio_state[short_name] = {
            "total_pnl": float(portfolio_data.get("total_pnl", 0)),
            "equity": float(portfolio_data.get("equity", 0)),
            "total_trades": int(portfolio_data.get("total_trades", 0)),
            "win_rate": float(portfolio_data.get("win_rate", 0)),
            "total_commissions": float(portfolio_data.get("total_commissions", 0)),
        }
        for trade in portfolio_data.get("trades_history", []):
            trade["portfolio"] = short_name
            trade["region"] = classify_symbol(trade["symbol"])
            try:
                exit_dt = datetime.fromisoformat(trade["exit_time"])
                trade["exit_date"] = exit_dt.strftime("%Y-%m-%d")
            except (ValueError, TypeError, KeyError):
                trade["exit_date"] = "unknown"
            all_trades.append(trade)

    return all_trades, portfolio_state


# =============================================================================
# OUTPUT FORMATTING
# =============================================================================


def print_portfolio_table(trades: list[dict[str, Any]], portfolio: str) -> None:
    """Print stats table for a single portfolio."""
    pf_trades = [t for t in trades if t["portfolio"] == portfolio]

    if not pf_trades:
        print(f"\n{portfolio}: No trades found")
        return

    dates = sorted({t["exit_date"] for t in pf_trades})

    # Header
    print(f"\n{'=' * 120}")
    print(f"  {portfolio} PORTFOLIO")
    print(f"{'=' * 120}")
    print(
        f"{'Date':<12}{'Trades':>7}{'PnL':>10}{'WR%':>6}{'MaxW':>9}{'MaxL':>9}{'Long':>6}{'Short':>6}{'WR_L':>6}{'WR_S':>6}{'US':>5}{'US$':>8}{'EU':>4}{'EU$':>8}{'CR':>4}{'CR$':>8}{'AS':>4}{'AS$':>8}"
    )
    print("-" * 120)

    totals = {"trades": 0, "pnl": 0, "wins": 0, "longs": 0, "shorts": 0}
    region_totals = {r: {"trades": 0, "pnl": 0} for r in ["US", "EU", "CRYPTO", "ASIA"]}

    for date in dates:
        day_trades = [t for t in pf_trades if t["exit_date"] == date]
        stats = calc_stats(day_trades)
        us = calc_region_stats(day_trades, "US")
        eu = calc_region_stats(day_trades, "EU")
        cr = calc_region_stats(day_trades, "CRYPTO")
        asia = calc_region_stats(day_trades, "ASIA")

        # Accumulate totals
        totals["trades"] += stats["trades"]
        totals["pnl"] += stats["pnl"]
        totals["wins"] += stats["wins"]
        totals["longs"] += stats["longs"]
        totals["shorts"] += stats["shorts"]
        for r, s in [("US", us), ("EU", eu), ("CRYPTO", cr), ("ASIA", asia)]:
            region_totals[r]["trades"] += s["trades"]
            region_totals[r]["pnl"] += s["pnl"]

        date_short = date[5:]  # Remove year
        print(
            f"{date_short:<12}{stats['trades']:>7}{stats['pnl']:>+10.0f}{stats['wr']:>5.0f}%{stats['max_win']:>+9.0f}{stats['max_loss']:>+9.0f}"
            f"{stats['longs']:>6}{stats['shorts']:>6}{stats['wr_long']:>5.0f}%{stats['wr_short']:>5.0f}%"
            f"{us['trades']:>5}{us['pnl']:>+8.0f}{eu['trades']:>4}{eu['pnl']:>+8.0f}"
            f"{cr['trades']:>4}{cr['pnl']:>+8.0f}{asia['trades']:>4}{asia['pnl']:>+8.0f}"
        )

    # Totals row
    print("-" * 120)
    all_stats = calc_stats(pf_trades)
    print(
        f"{'TOTAL':<12}{all_stats['trades']:>7}{all_stats['pnl']:>+10.0f}{all_stats['wr']:>5.0f}%{all_stats['max_win']:>+9.0f}{all_stats['max_loss']:>+9.0f}"
        f"{all_stats['longs']:>6}{all_stats['shorts']:>6}{all_stats['wr_long']:>5.0f}%{all_stats['wr_short']:>5.0f}%"
        f"{region_totals['US']['trades']:>5}{region_totals['US']['pnl']:>+8.0f}"
        f"{region_totals['EU']['trades']:>4}{region_totals['EU']['pnl']:>+8.0f}"
        f"{region_totals['CRYPTO']['trades']:>4}{region_totals['CRYPTO']['pnl']:>+8.0f}"
        f"{region_totals['ASIA']['trades']:>4}{region_totals['ASIA']['pnl']:>+8.0f}"
    )


def print_summary(
    trades: list[dict[str, Any]],
    portfolio_state: dict[str, dict[str, Any]] | None = None,
) -> None:
    """Print summary comparison of all portfolios."""
    print("\n" + "=" * 80)
    print("  PORTFOLIO SUMMARY")
    print("=" * 80)
    print(
        f"{'Portfolio':<12}{'Trades':>8}{'PnL':>12}{'WR%':>8}{'Best Region':<15}{'Worst Region':<15}"
    )
    print("-" * 80)

    total_pnl_sum = 0
    for portfolio_key in ["CON", "HYB", "SMT", "CVR", "MAX"]:
        portfolio_trades = [t for t in trades if t["portfolio"] == portfolio_key]
        stats = calc_stats(portfolio_trades)

        # Use portfolio state PnL (from equity) when available — it includes
        # trades that may have been truncated from trades_history in the past.
        pnl_display = stats["pnl"]
        if portfolio_state and portfolio_key in portfolio_state:
            pnl_display = portfolio_state[portfolio_key]["total_pnl"]
        total_pnl_sum += pnl_display

        # Find best/worst region
        regions = {}
        for r in ["US", "EU", "CRYPTO", "ASIA"]:
            rs = calc_region_stats(portfolio_trades, r)
            if rs["trades"] > 0:
                regions[r] = rs["pnl"]

        if regions:
            best = max(regions, key=regions.get)
            worst = min(regions, key=regions.get)
            best_str = f"{best} (${regions[best]:+.0f})"
            worst_str = f"{worst} (${regions[worst]:+.0f})"
        else:
            best_str = worst_str = "-"

        print(
            f"{portfolio_key:<12}{stats['trades']:>8}{pnl_display:>+12.0f}{stats['wr']:>7.0f}%{best_str:<15}{worst_str:<15}"
        )

    # Grand total
    print("-" * 80)
    all_stats = calc_stats(trades)
    print(f"{'TOTAL':<12}{all_stats['trades']:>8}{total_pnl_sum:>+12.0f}{all_stats['wr']:>7.0f}%")


def print_region_breakdown(trades: list[dict[str, Any]]) -> None:
    """Print breakdown by region."""
    print("\n" + "=" * 90)
    print("  REGION BREAKDOWN (All Portfolios)")
    print("=" * 90)
    print(
        f"{'Region':<10}{'Trades':>8}{'PnL':>12}{'WR%':>8}{'Long (WR/PnL)':<20}{'Short (WR/PnL)':<20}"
    )
    print("-" * 90)

    for region in ["US", "EU", "CRYPTO", "ASIA"]:
        region_trades = [t for t in trades if t["region"] == region]
        stats = calc_stats(region_trades)

        long_str = f"{stats['longs']} ({stats['wr_long']:.0f}%/${stats['pnl_long']:+.0f})"
        short_str = f"{stats['shorts']} ({stats['wr_short']:.0f}%/${stats['pnl_short']:+.0f})"

        print(
            f"{region:<10}{stats['trades']:>8}{stats['pnl']:>+12.0f}{stats['wr']:>7.0f}%{long_str:<20}{short_str:<20}"
        )


def print_daily_breakdown(trades: list[dict[str, Any]]) -> None:
    """Print breakdown by day."""
    print("\n" + "=" * 70)
    print("  DAILY BREAKDOWN (All Portfolios)")
    print("=" * 70)
    print(f"{'Date':<12}{'Trades':>8}{'PnL':>12}{'WR%':>8}{'MaxW':>10}{'MaxL':>10}")
    print("-" * 70)

    dates = sorted({t["exit_date"] for t in trades})
    for date in dates:
        day_trades = [t for t in trades if t["exit_date"] == date]
        stats = calc_stats(day_trades)
        print(
            f"{date:<12}{stats['trades']:>8}{stats['pnl']:>+12.0f}{stats['wr']:>7.0f}%{stats['max_win']:>+10.0f}{stats['max_loss']:>+10.0f}"
        )


def output_json(trades: list[dict[str, Any]]) -> None:
    """Output all stats as JSON."""
    result = {
        "generated": datetime.now(tz=UTC).isoformat(),
        "total_trades": len(trades),
        "portfolios": {},
        "regions": {},
        "daily": {},
    }

    for portfolio_key in ["CON", "HYB", "SMT", "CVR", "MAX"]:
        portfolio_trades = [t for t in trades if t["portfolio"] == portfolio_key]
        result["portfolios"][portfolio_key] = calc_stats(portfolio_trades)

    for region in ["US", "EU", "CRYPTO", "ASIA"]:
        region_trades = [t for t in trades if t["region"] == region]
        result["regions"][region] = calc_stats(region_trades)

    dates = sorted({t["exit_date"] for t in trades})
    for date in dates:
        day_trades = [t for t in trades if t["exit_date"] == date]
        result["daily"][date] = calc_stats(day_trades)

    print(json.dumps(result, indent=2))


# =============================================================================
# MAIN
# =============================================================================


def main() -> None:
    parser = argparse.ArgumentParser(description="Trade Statistics")
    parser.add_argument("--summary", action="store_true", help="Summary only")
    parser.add_argument(
        "--portfolio", "-p", type=str, help="Single portfolio (CON/HYB/SMT/CVR/MAX)"
    )
    parser.add_argument("--region", "-r", action="store_true", help="Region breakdown")
    parser.add_argument("--daily", "-d", action="store_true", help="Daily breakdown")
    parser.add_argument("--json", "-j", action="store_true", help="JSON output")
    args = parser.parse_args()

    trades, portfolio_state = load_trades()

    if not trades:
        print("No trades found")
        return

    print(
        f"\n[STATS] Trade Statistics | {len(trades)} trades | {min(t['exit_date'] for t in trades)} to {max(t['exit_date'] for t in trades)}"
    )

    if args.json:
        output_json(trades)
        return

    if args.portfolio:
        portfolio_key = args.portfolio.upper()[:3]
        print_portfolio_table(trades, portfolio_key)
    elif args.summary:
        print_summary(trades, portfolio_state)
    elif args.region:
        print_region_breakdown(trades)
    elif args.daily:
        print_daily_breakdown(trades)
    else:
        # Full output
        for portfolio_key in ["CON", "HYB", "SMT", "CVR", "MAX"]:
            print_portfolio_table(trades, portfolio_key)
        print_summary(trades, portfolio_state)
        print_region_breakdown(trades)
        print_daily_breakdown(trades)


if __name__ == "__main__":
    main()
