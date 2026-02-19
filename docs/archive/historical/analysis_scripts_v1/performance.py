#!/usr/bin/env python3
"""
Unified Performance Analysis
============================
All trade performance analysis in one command.

Usage:
    python analysis/performance.py                    # Full analysis (default)
    python analysis/performance.py stats              # Summary statistics
    python analysis/performance.py patterns           # Winning/losing patterns
    python analysis/performance.py journal            # Trade journal
    python analysis/performance.py log                # Detailed trade log
    python analysis/performance.py --symbols          # By symbol breakdown
    python analysis/performance.py --scores           # By score range
    python analysis/performance.py --times            # By time of day
    python analysis/performance.py --recommendations  # Actionable tips
"""

import argparse
import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List

# Database paths
PAPER_DB = Path("data/paper_trading.db")
SIGNALS_DB = Path("data/signals.db")

# =============================================================================
# SHARED UTILITIES
# =============================================================================


def get_db_connection(db_path: Path):
    """Get database connection with row factory."""
    if not db_path.exists():
        return None
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def get_trades(days: int = 90, symbol: str = None) -> List[Dict]:
    """Get trade history from paper trading database."""
    conn = get_db_connection(PAPER_DB)
    if not conn:
        return []

    try:
        query = """
            SELECT * FROM trades
            WHERE exit_time IS NOT NULL
        """
        params = []

        if days:
            cutoff = (datetime.now() - timedelta(days=days)).isoformat()
            query += " AND exit_time > ?"
            params.append(cutoff)

        if symbol:
            query += " AND symbol = ?"
            params.append(symbol.upper())

        query += " ORDER BY exit_time DESC"

        cursor = conn.cursor()
        cursor.execute(query, params)
        trades = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return trades
    except Exception:
        return []


def calculate_stats(trades: List[Dict]) -> Dict[str, Any]:
    """Calculate basic statistics from trades."""
    if not trades:
        return {}

    total = len(trades)
    winners = [t for t in trades if t.get("pnl", 0) > 0]
    losers = [t for t in trades if t.get("pnl", 0) <= 0]

    total_pnl = sum(t.get("pnl", 0) for t in trades)
    gross_profit = sum(t.get("pnl", 0) for t in winners)
    gross_loss = abs(sum(t.get("pnl", 0) for t in losers))

    return {
        "total_trades": total,
        "winners": len(winners),
        "losers": len(losers),
        "win_rate": len(winners) / total * 100 if total > 0 else 0,
        "total_pnl": total_pnl,
        "avg_pnl": total_pnl / total if total > 0 else 0,
        "avg_win": gross_profit / len(winners) if winners else 0,
        "avg_loss": gross_loss / len(losers) if losers else 0,
        "profit_factor": gross_profit / gross_loss if gross_loss > 0 else float("inf"),
        "expectancy": total_pnl / total if total > 0 else 0,
    }


# =============================================================================
# STATS MODE - Summary statistics
# =============================================================================


def show_stats(days: int = 90, symbol: str = None, as_json: bool = False) -> Dict:
    """Show summary statistics."""
    trades = get_trades(days, symbol)
    stats = calculate_stats(trades)

    if not stats:
        result = {"error": "No trades found"}
        if as_json:
            print(json.dumps(result, indent=2))
        else:
            print("No trades found")
        return result

    result = {"mode": "stats", "days": days, "symbol": symbol, **stats}

    if as_json:
        print(json.dumps(result, indent=2, default=str))
        return result

    print("=" * 60)
    print(f"PERFORMANCE STATISTICS ({days} days)")
    if symbol:
        print(f"Symbol: {symbol}")
    print("=" * 60)
    print(f"  Total Trades: {stats['total_trades']}")
    print(f"  Winners: {stats['winners']} | Losers: {stats['losers']}")
    print(f"  Win Rate: {stats['win_rate']:.1f}%")
    print("-" * 60)
    print(f"  Total P&L: ${stats['total_pnl']:,.2f}")
    print(f"  Avg Win: ${stats['avg_win']:,.2f}")
    print(f"  Avg Loss: ${stats['avg_loss']:,.2f}")
    print(f"  Profit Factor: {stats['profit_factor']:.2f}")
    print(f"  Expectancy: ${stats['expectancy']:.2f}")
    print("=" * 60)

    return result


# =============================================================================
# PATTERNS MODE - Winning/Losing patterns
# =============================================================================


def analyze_patterns(days: int = 90, as_json: bool = False) -> Dict:
    """Analyze winning and losing trade patterns."""
    trades = get_trades(days)

    if not trades:
        return {"error": "No trades found"}

    winners = [t for t in trades if t.get("pnl", 0) > 0]
    losers = [t for t in trades if t.get("pnl", 0) <= 0]

    # Analyze patterns
    def get_patterns(trade_list: List[Dict]) -> Dict:
        if not trade_list:
            return {}

        by_symbol = defaultdict(list)
        by_direction = defaultdict(list)
        by_hour = defaultdict(list)

        for t in trade_list:
            by_symbol[t.get("symbol", "Unknown")].append(t)
            by_direction[t.get("direction", "Unknown")].append(t)

            # Parse entry time for hour analysis
            try:
                entry_time = t.get("entry_time", "")
                if entry_time:
                    dt = datetime.fromisoformat(entry_time.replace("Z", ""))
                    by_hour[dt.hour].append(t)
            except Exception:
                pass

        return {
            "by_symbol": {
                k: len(v)
                for k, v in sorted(by_symbol.items(), key=lambda x: -len(x[1]))[:5]
            },
            "by_direction": {k: len(v) for k, v in by_direction.items()},
            "by_hour": {k: len(v) for k, v in sorted(by_hour.items())},
        }

    result = {
        "mode": "patterns",
        "days": days,
        "total_trades": len(trades),
        "winners": {
            "count": len(winners),
            "patterns": get_patterns(winners),
        },
        "losers": {
            "count": len(losers),
            "patterns": get_patterns(losers),
        },
    }

    if as_json:
        print(json.dumps(result, indent=2, default=str))
        return result

    print("=" * 60)
    print(f"TRADE PATTERNS ({days} days)")
    print("=" * 60)

    print(f"\nWINNERS ({len(winners)}):")
    wp = result["winners"]["patterns"]
    if wp.get("by_symbol"):
        print(f"  Top Symbols: {wp['by_symbol']}")
    if wp.get("by_direction"):
        print(f"  By Direction: {wp['by_direction']}")

    print(f"\nLOSERS ({len(losers)}):")
    lp = result["losers"]["patterns"]
    if lp.get("by_symbol"):
        print(f"  Top Symbols: {lp['by_symbol']}")
    if lp.get("by_direction"):
        print(f"  By Direction: {lp['by_direction']}")

    print("=" * 60)
    return result


# =============================================================================
# JOURNAL MODE - Trade journal with notes
# =============================================================================


def show_journal(days: int = 30, symbol: str = None, as_json: bool = False) -> Dict:
    """Show trade journal with notes."""
    trades = get_trades(days, symbol)

    result = {"mode": "journal", "days": days, "entries": []}

    for trade in trades[:20]:  # Last 20 trades
        entry = {
            "symbol": trade.get("symbol", ""),
            "direction": trade.get("direction", ""),
            "entry_time": trade.get("entry_time", ""),
            "exit_time": trade.get("exit_time", ""),
            "pnl": trade.get("pnl", 0),
            "notes": trade.get("notes", ""),
            "is_winner": trade.get("pnl", 0) > 0,
        }
        result["entries"].append(entry)

    if as_json:
        print(json.dumps(result, indent=2, default=str))
        return result

    print("=" * 60)
    print(f"TRADE JOURNAL (Last {len(result['entries'])} trades)")
    print("=" * 60)

    for entry in result["entries"]:
        icon = "W" if entry["is_winner"] else "L"
        pnl = entry["pnl"]
        print(f"\n[{icon}] {entry['symbol']} {entry['direction'].upper()}")
        print(
            f"    Entry: {entry['entry_time'][:16] if entry['entry_time'] else 'N/A'}"
        )
        print(f"    Exit: {entry['exit_time'][:16] if entry['exit_time'] else 'N/A'}")
        print(f"    P&L: ${pnl:+.2f}")
        if entry["notes"]:
            print(f"    Notes: {entry['notes']}")

    print("=" * 60)
    return result


# =============================================================================
# LOG MODE - Detailed trade log
# =============================================================================


def show_log(days: int = 30, limit: int = 50, as_json: bool = False) -> Dict:
    """Show detailed trade log."""
    trades = get_trades(days)[:limit]

    result = {"mode": "log", "days": days, "trades": []}

    for trade in trades:
        entry_price = trade.get("entry_price", 0)
        exit_price = trade.get("exit_price", 0)
        pnl = trade.get("pnl", 0)

        # Calculate return percentage
        if entry_price > 0:
            direction = trade.get("direction", "long").lower()
            if direction == "long":
                return_pct = (exit_price - entry_price) / entry_price * 100
            else:
                return_pct = (entry_price - exit_price) / entry_price * 100
        else:
            return_pct = 0

        trade_entry = {
            "symbol": trade.get("symbol", ""),
            "direction": trade.get("direction", ""),
            "shares": trade.get("shares", 0),
            "entry_price": entry_price,
            "exit_price": exit_price,
            "entry_time": trade.get("entry_time", ""),
            "exit_time": trade.get("exit_time", ""),
            "pnl": pnl,
            "return_pct": return_pct,
            "status": trade.get("status", ""),
        }
        result["trades"].append(trade_entry)

    if as_json:
        print(json.dumps(result, indent=2, default=str))
        return result

    print("=" * 80)
    print(f"TRADE LOG (Last {len(result['trades'])} trades)")
    print("=" * 80)
    print(
        f"{'Symbol':<8} {'Dir':<6} {'Entry':>10} {'Exit':>10} {'P&L':>10} {'Ret%':>8} {'Status':<12}"
    )
    print("-" * 80)

    for t in result["trades"]:
        print(
            f"{t['symbol']:<8} {t['direction']:<6} "
            f"${t['entry_price']:>8.2f} ${t['exit_price']:>8.2f} "
            f"${t['pnl']:>+8.2f} {t['return_pct']:>+7.2f}% {t['status']:<12}"
        )

    print("=" * 80)
    return result


# =============================================================================
# ANALYSIS MODES - By symbol, score, time
# =============================================================================


def analyze_by_symbol(days: int = 90, as_json: bool = False) -> Dict:
    """Analyze performance by symbol."""
    trades = get_trades(days)

    by_symbol = defaultdict(list)
    for t in trades:
        by_symbol[t.get("symbol", "Unknown")].append(t)

    result = {"mode": "by_symbol", "days": days, "symbols": {}}

    for symbol, symbol_trades in sorted(by_symbol.items()):
        stats = calculate_stats(symbol_trades)
        result["symbols"][symbol] = stats

    if as_json:
        print(json.dumps(result, indent=2, default=str))
        return result

    print("=" * 70)
    print(f"PERFORMANCE BY SYMBOL ({days} days)")
    print("=" * 70)
    print(f"{'Symbol':<10} {'Trades':>6} {'WR%':>8} {'P&L':>12} {'PF':>8}")
    print("-" * 70)

    for symbol, stats in sorted(
        result["symbols"].items(), key=lambda x: -x[1].get("total_pnl", 0)
    ):
        print(
            f"{symbol:<10} {stats['total_trades']:>6} "
            f"{stats['win_rate']:>7.1f}% ${stats['total_pnl']:>10.2f} "
            f"{stats['profit_factor']:>7.2f}"
        )

    print("=" * 70)
    return result


def analyze_by_time(days: int = 90, as_json: bool = False) -> Dict:
    """Analyze performance by time of day."""
    trades = get_trades(days)

    by_hour = defaultdict(list)
    by_day = defaultdict(list)

    for t in trades:
        try:
            entry_time = t.get("entry_time", "")
            if entry_time:
                dt = datetime.fromisoformat(entry_time.replace("Z", ""))
                by_hour[dt.hour].append(t)
                by_day[dt.strftime("%A")].append(t)
        except Exception:
            pass

    result = {
        "mode": "by_time",
        "days": days,
        "by_hour": {},
        "by_day": {},
    }

    for hour, hour_trades in sorted(by_hour.items()):
        stats = calculate_stats(hour_trades)
        result["by_hour"][hour] = stats

    for day, day_trades in by_day.items():
        stats = calculate_stats(day_trades)
        result["by_day"][day] = stats

    if as_json:
        print(json.dumps(result, indent=2, default=str))
        return result

    print("=" * 60)
    print(f"PERFORMANCE BY TIME ({days} days)")
    print("=" * 60)

    print("\nBy Hour:")
    print(f"{'Hour':<6} {'Trades':>6} {'WR%':>8} {'P&L':>12}")
    print("-" * 40)
    for hour in sorted(result["by_hour"].keys()):
        stats = result["by_hour"][hour]
        print(
            f"{hour:02d}:00  {stats['total_trades']:>6} "
            f"{stats['win_rate']:>7.1f}% ${stats['total_pnl']:>10.2f}"
        )

    print("\nBy Day:")
    print(f"{'Day':<12} {'Trades':>6} {'WR%':>8} {'P&L':>12}")
    print("-" * 40)
    for day, stats in result["by_day"].items():
        print(
            f"{day:<12} {stats['total_trades']:>6} "
            f"{stats['win_rate']:>7.1f}% ${stats['total_pnl']:>10.2f}"
        )

    print("=" * 60)
    return result


# =============================================================================
# RECOMMENDATIONS MODE
# =============================================================================


def get_recommendations(days: int = 90, as_json: bool = False) -> Dict:
    """Generate actionable recommendations."""
    trades = get_trades(days)
    stats = calculate_stats(trades)

    recommendations = []

    # Win rate recommendations
    if stats.get("win_rate", 0) < 50:
        recommendations.append(
            {
                "type": "warning",
                "title": "Low Win Rate",
                "message": f"Win rate is {stats['win_rate']:.1f}%. Consider raising entry thresholds.",
            }
        )
    elif stats.get("win_rate", 0) > 65:
        recommendations.append(
            {
                "type": "info",
                "title": "High Win Rate",
                "message": f"Excellent win rate of {stats['win_rate']:.1f}%. May be able to increase position size.",
            }
        )

    # Profit factor recommendations
    pf = stats.get("profit_factor", 0)
    if pf < 1.2:
        recommendations.append(
            {
                "type": "warning",
                "title": "Low Profit Factor",
                "message": f"Profit factor is {pf:.2f}. Review losing trades and tighten stops.",
            }
        )
    elif pf > 2.0:
        recommendations.append(
            {
                "type": "info",
                "title": "Strong Profit Factor",
                "message": f"Excellent profit factor of {pf:.2f}.",
            }
        )

    # Risk/reward recommendations
    avg_win = stats.get("avg_win", 0)
    avg_loss = stats.get("avg_loss", 0)
    if avg_loss > 0 and avg_win / avg_loss < 1.5:
        recommendations.append(
            {
                "type": "warning",
                "title": "Low R:R Ratio",
                "message": f"Avg win (${avg_win:.0f}) vs avg loss (${avg_loss:.0f}). Consider wider targets or tighter stops.",
            }
        )

    result = {
        "mode": "recommendations",
        "days": days,
        "stats": stats,
        "recommendations": recommendations,
    }

    if as_json:
        print(json.dumps(result, indent=2, default=str))
        return result

    print("=" * 60)
    print(f"RECOMMENDATIONS ({days} days)")
    print("=" * 60)

    if not recommendations:
        print("  No specific recommendations - performance looks good!")
    else:
        for rec in recommendations:
            icon = "!" if rec["type"] == "warning" else "*"
            print(f"\n[{icon}] {rec['title']}")
            print(f"    {rec['message']}")

    print("=" * 60)
    return result


# =============================================================================
# FULL ANALYSIS MODE (default)
# =============================================================================


def full_analysis(days: int = 90, as_json: bool = False) -> Dict:
    """Run full performance analysis."""
    trades = get_trades(days)
    stats = calculate_stats(trades)

    if not stats:
        return {"error": "No trades found"}

    result = {
        "mode": "full",
        "timestamp": datetime.now().isoformat(),
        "days": days,
        "statistics": stats,
        "by_symbol": {},
        "by_direction": {},
        "recommendations": [],
    }

    # By symbol
    by_symbol = defaultdict(list)
    for t in trades:
        by_symbol[t.get("symbol", "Unknown")].append(t)

    for symbol, symbol_trades in by_symbol.items():
        result["by_symbol"][symbol] = calculate_stats(symbol_trades)

    # By direction
    by_direction = defaultdict(list)
    for t in trades:
        by_direction[t.get("direction", "Unknown")].append(t)

    for direction, dir_trades in by_direction.items():
        result["by_direction"][direction] = calculate_stats(dir_trades)

    if as_json:
        print(json.dumps(result, indent=2, default=str))
        return result

    # Print comprehensive report
    print("=" * 70)
    print(f"FULL PERFORMANCE ANALYSIS ({days} days)")
    print("=" * 70)

    print("\nOVERALL STATISTICS:")
    print(
        f"  Trades: {stats['total_trades']} ({stats['winners']}W / {stats['losers']}L)"
    )
    print(f"  Win Rate: {stats['win_rate']:.1f}%")
    print(f"  Total P&L: ${stats['total_pnl']:,.2f}")
    print(f"  Profit Factor: {stats['profit_factor']:.2f}")
    print(f"  Expectancy: ${stats['expectancy']:.2f}")

    print("\nBY SYMBOL (Top 5):")
    for symbol, sym_stats in sorted(
        result["by_symbol"].items(), key=lambda x: -x[1].get("total_pnl", 0)
    )[:5]:
        print(
            f"  {symbol}: {sym_stats['total_trades']} trades, "
            f"{sym_stats['win_rate']:.1f}% WR, ${sym_stats['total_pnl']:+.2f}"
        )

    print("\nBY DIRECTION:")
    for direction, dir_stats in result["by_direction"].items():
        print(
            f"  {direction.upper()}: {dir_stats['total_trades']} trades, "
            f"{dir_stats['win_rate']:.1f}% WR, ${dir_stats['total_pnl']:+.2f}"
        )

    print("=" * 70)
    return result


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="Unified performance analysis",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  (default)    Full performance analysis
  stats        Summary statistics
  patterns     Winning/losing patterns
  journal      Trade journal with notes
  log          Detailed trade log

Analysis Options:
  --symbols    Breakdown by symbol
  --times      Breakdown by time of day
  --recommendations  Actionable tips

Examples:
  python analysis/performance.py              # Full analysis
  python analysis/performance.py stats        # Summary stats
  python analysis/performance.py patterns     # Trade patterns
  python analysis/performance.py journal      # Trade journal
  python analysis/performance.py log          # Trade log
  python analysis/performance.py --symbols    # By symbol
  python analysis/performance.py --times      # By time
  python analysis/performance.py --recommendations  # Tips
        """,
    )

    parser.add_argument(
        "mode",
        nargs="?",
        default="full",
        choices=["full", "stats", "patterns", "journal", "log"],
        help="Analysis mode",
    )
    parser.add_argument("--days", "-d", type=int, default=90, help="Days to analyze")
    parser.add_argument("--symbol", "-s", type=str, help="Filter by symbol")
    parser.add_argument("--symbols", action="store_true", help="Analyze by symbol")
    parser.add_argument("--times", action="store_true", help="Analyze by time")
    parser.add_argument(
        "--recommendations", "-r", action="store_true", help="Show recommendations"
    )
    parser.add_argument("--json", "-j", action="store_true", help="JSON output")
    parser.add_argument("--export", "-e", type=str, help="Export to file")

    args = parser.parse_args()

    # Handle special analysis modes
    if args.symbols:
        result = analyze_by_symbol(args.days, args.json)
    elif args.times:
        result = analyze_by_time(args.days, args.json)
    elif args.recommendations:
        result = get_recommendations(args.days, args.json)
    elif args.mode == "stats":
        result = show_stats(args.days, args.symbol, args.json)
    elif args.mode == "patterns":
        result = analyze_patterns(args.days, args.json)
    elif args.mode == "journal":
        result = show_journal(args.days, args.symbol, args.json)
    elif args.mode == "log":
        result = show_log(args.days, as_json=args.json)
    else:
        result = full_analysis(args.days, args.json)

    if args.export:
        with open(args.export, "w") as f:
            json.dump(result, f, indent=2, default=str)
        print(f"\nExported to: {args.export}")


if __name__ == "__main__":
    main()
