#!/usr/bin/env python3
"""
Unified Report Command
======================
All reporting operations in one command.

Usage:
    python cli/report.py                     # Today's summary (default)
    python cli/report.py daily               # Daily report
    python cli/report.py weekly              # Weekly breakdown
    python cli/report.py profit              # Profit tracker
    python cli/report.py streak              # Win/loss streaks
    python cli/report.py --telegram          # Send to Telegram
"""

import argparse
import json
import logging
import os
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

logger = logging.getLogger(__name__)

# =============================================================================
# SHARED UTILITIES
# =============================================================================

PAPER_DB = Path("data/paper_trading.db")
SIGNALS_DB = Path("data/signals.db")


def get_trades(days: int = 30) -> list[dict]:
    """Get closed trades."""
    if not PAPER_DB.exists():
        return []

    try:
        with sqlite3.connect(PAPER_DB) as conn:
            conn.row_factory = sqlite3.Row

            cutoff = (datetime.now() - timedelta(days=days)).isoformat()
            rows = conn.execute(
                """
                SELECT * FROM trades
                WHERE exit_time IS NOT NULL
                  AND exit_time > ?
                ORDER BY exit_time DESC
            """,
                (cutoff,),
            ).fetchall()

            return [dict(row) for row in rows]
    except Exception as e:
        logger.debug(f"Failed to get trades: {e}")
        return []


def get_portfolio_status() -> dict:
    """Get current portfolio status."""
    try:
        from src.paper_trading.portfolio import PaperPortfolio

        p = PaperPortfolio()
        stats = p.get_stats()
        return {
            "equity": p.get_equity(),
            "cash": p.get_cash(),
            "initial": p.initial_capital,
            "win_rate": stats.win_rate if hasattr(stats, "win_rate") else 0,
            "total_trades": stats.total_trades if hasattr(stats, "total_trades") else 0,
        }
    except Exception as e:
        logger.debug(f"Failed to get portfolio status: {e}")
        return {}


def send_telegram(message: str) -> bool:
    """Send message to Telegram."""
    try:
        import requests

        token = os.environ.get("TELEGRAM_BOT_TOKEN")
        chat_id = os.environ.get("TELEGRAM_CHAT_ID")
        if not token or not chat_id:
            return False

        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data={"chat_id": chat_id, "text": message, "parse_mode": "HTML"},
        )
        return True
    except Exception as e:
        logger.warning(f"Failed to send Telegram message: {e}")
        return False


# =============================================================================
# DAILY MODE
# =============================================================================


def daily_report(
    date_str: str = None, as_json: bool = False, _internal: bool = False
) -> dict:
    """Generate daily report."""
    if not date_str:
        date_str = datetime.now().strftime("%Y-%m-%d")

    result = {"date": date_str, "trades": [], "pnl": 0, "wins": 0, "losses": 0}

    # Get trades for this date
    if PAPER_DB.exists():
        try:
            with sqlite3.connect(PAPER_DB) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    """
                    SELECT * FROM trades
                    WHERE date(exit_time) = ?
                    ORDER BY exit_time
                """,
                    (date_str,),
                ).fetchall()

            for row in rows:
                trade = dict(row)
                pnl = trade.get("pnl", 0)
                result["trades"].append(trade)
                result["pnl"] += pnl
                if pnl > 0:
                    result["wins"] += 1
                else:
                    result["losses"] += 1
        except Exception as e:
            logger.debug(f"Error processing trade in daily report: {e}")

    result["total_trades"] = result["wins"] + result["losses"]
    result["win_rate"] = (
        (result["wins"] / result["total_trades"] * 100)
        if result["total_trades"] > 0
        else 0
    )

    if _internal:
        return result

    if as_json:
        print(json.dumps(result, indent=2, default=str))
        return result

    print("=" * 50)
    print(f"DAILY REPORT - {date_str}")
    print("=" * 50)
    print(f"  Trades: {result['total_trades']}")
    print(f"  Wins: {result['wins']} | Losses: {result['losses']}")
    print(f"  Win Rate: {result['win_rate']:.1f}%")
    print(f"  P&L: ${result['pnl']:+.2f}")

    if result["trades"]:
        print("\nTRADES:")
        for t in result["trades"]:
            pnl = t.get("pnl", 0)
            symbol = t.get("symbol", "?")
            direction = t.get("direction", "?")
            print(f"  {symbol} ({direction}): ${pnl:+.2f}")

    print("=" * 50)
    return result


# =============================================================================
# WEEKLY MODE
# =============================================================================


def weekly_report(weeks: int = 4, as_json: bool = False) -> dict:
    """Generate weekly breakdown."""
    trades = get_trades(days=weeks * 7)

    # Group by week
    by_week = defaultdict(lambda: {"pnl": 0, "trades": 0, "wins": 0})

    for trade in trades:
        exit_time = trade.get("exit_time", "")
        if exit_time:
            try:
                dt = datetime.fromisoformat(exit_time.replace("Z", ""))
                week = dt.strftime("%Y-W%W")
                by_week[week]["trades"] += 1
                pnl = trade.get("pnl", 0)
                by_week[week]["pnl"] += pnl
                if pnl > 0:
                    by_week[week]["wins"] += 1
            except Exception as e:
                logger.debug(f"Error processing trade in weekly report: {e}")

    result = {
        "weeks": dict(sorted(by_week.items(), reverse=True)),
        "total_pnl": sum(w["pnl"] for w in by_week.values()),
        "total_trades": sum(w["trades"] for w in by_week.values()),
    }

    if as_json:
        print(json.dumps(result, indent=2))
        return result

    print("=" * 50)
    print("WEEKLY BREAKDOWN")
    print("=" * 50)

    for week, data in sorted(by_week.items(), reverse=True):
        wr = (data["wins"] / data["trades"] * 100) if data["trades"] > 0 else 0
        pnl_str = f"${data['pnl']:+.2f}"
        print(f"  {week}: {data['trades']} trades, {wr:.0f}% WR, {pnl_str}")

    print("-" * 50)
    print(f"  Total: {result['total_trades']} trades, ${result['total_pnl']:+.2f}")
    print("=" * 50)

    return result


# =============================================================================
# PROFIT MODE
# =============================================================================


def profit_report(days: int = 30, goal: float = 0, as_json: bool = False) -> dict:
    """Profit tracker with daily breakdown."""
    trades = get_trades(days=days)

    # Group by date
    by_date = defaultdict(lambda: {"pnl": 0, "trades": 0})

    for trade in trades:
        exit_time = trade.get("exit_time", "")
        if exit_time:
            try:
                dt = datetime.fromisoformat(exit_time.replace("Z", ""))
                date = dt.strftime("%Y-%m-%d")
                by_date[date]["trades"] += 1
                by_date[date]["pnl"] += trade.get("pnl", 0)
            except Exception as e:
                logger.debug(f"Error processing trade in profit report: {e}")

    # Calculate cumulative
    cumulative = 0
    daily_data = []
    for date in sorted(by_date.keys()):
        data = by_date[date]
        cumulative += data["pnl"]
        daily_data.append(
            {
                "date": date,
                "pnl": data["pnl"],
                "trades": data["trades"],
                "cumulative": cumulative,
            }
        )

    result = {
        "days": daily_data[-days:] if len(daily_data) > days else daily_data,
        "total_pnl": cumulative,
        "trading_days": len(by_date),
        "avg_daily": cumulative / len(by_date) if by_date else 0,
        "goal": goal,
        "goal_met": cumulative >= goal if goal > 0 else None,
    }

    if as_json:
        print(json.dumps(result, indent=2))
        return result

    print("=" * 50)
    print(f"PROFIT TRACKER ({days} days)")
    print("=" * 50)

    # Show last 10 days
    for day in result["days"][-10:]:
        bar = (
            "+" * int(abs(day["pnl"]) / 10)
            if day["pnl"] > 0
            else "-" * int(abs(day["pnl"]) / 10)
        )
        bar = bar[:20]  # Max 20 chars
        print(f"  {day['date']}: ${day['pnl']:+7.2f} {bar}")

    print("-" * 50)
    print(f"  Total P&L: ${result['total_pnl']:+.2f}")
    print(f"  Avg/Day: ${result['avg_daily']:+.2f}")
    print(f"  Trading Days: {result['trading_days']}")

    if goal > 0:
        progress = (result["total_pnl"] / goal * 100) if goal > 0 else 0
        print(f"  Goal Progress: {progress:.0f}% (${goal:.0f})")

    print("=" * 50)
    return result


# =============================================================================
# STREAK MODE
# =============================================================================


def streak_report(as_json: bool = False, _internal: bool = False) -> dict:
    """Analyze win/loss streaks."""
    trades = get_trades(days=90)

    if not trades:
        result = {"current": 0, "type": "none", "best_win": 0, "worst_loss": 0}
        if _internal:
            return result
        if as_json:
            print(json.dumps(result, indent=2))
        else:
            print("No trades to analyze")
        return result

    # Sort by exit time
    trades.sort(key=lambda x: x.get("exit_time", ""))

    # Calculate streaks
    current_streak = 0
    current_type = "none"
    best_win = 0
    worst_loss = 0
    temp_streak = 0
    last_result = None

    for trade in trades:
        pnl = trade.get("pnl", 0)
        is_win = pnl > 0

        if last_result is None:
            temp_streak = 1
        elif is_win == last_result:
            temp_streak += 1
        else:
            temp_streak = 1

        last_result = is_win

        if is_win:
            best_win = max(best_win, temp_streak)
        else:
            worst_loss = max(worst_loss, temp_streak)

    current_streak = temp_streak
    current_type = "win" if last_result else "loss"

    result = {
        "current": current_streak,
        "type": current_type,
        "best_win": best_win,
        "worst_loss": worst_loss,
        "total_trades": len(trades),
    }

    # Recommendation
    if current_type == "loss" and current_streak >= 3:
        result["recommendation"] = "PAUSE - Reduce size or take a break"
    elif current_type == "win" and current_streak >= 3:
        result["recommendation"] = "CAUTION - Avoid overconfidence"
    else:
        result["recommendation"] = "NORMAL - Continue trading"

    if _internal:
        return result

    if as_json:
        print(json.dumps(result, indent=2))
        return result

    print("=" * 50)
    print("STREAK TRACKER")
    print("=" * 50)

    icon = "W" * current_streak if current_type == "win" else "L" * current_streak
    print(f"  Current: {icon} ({current_streak} {current_type}s)")
    print(f"  Best Win Streak: {best_win}")
    print(f"  Worst Loss Streak: {worst_loss}")
    print("-" * 50)
    print(f"  Recommendation: {result['recommendation']}")
    print("=" * 50)

    return result


# =============================================================================
# SUMMARY MODE (default)
# =============================================================================


def summary_report(as_json: bool = False) -> dict:
    """Quick summary of today's trading."""
    today = datetime.now().strftime("%Y-%m-%d")

    result = {
        "date": today,
        "portfolio": get_portfolio_status(),
        "daily": daily_report(today, _internal=True),
        "streak": streak_report(_internal=True),
    }

    if as_json:
        print(json.dumps(result, indent=2, default=str))
        return result

    port = result["portfolio"]
    daily = result["daily"]
    streak = result["streak"]

    print("=" * 50)
    print(f"TRADING SUMMARY - {today}")
    print("=" * 50)

    if port:
        pnl = port.get("equity", 0) - port.get("initial", 0)
        print(f"  Portfolio: ${port.get('equity', 0):,.2f}")
        print(f"  Total P&L: ${pnl:+,.2f}")
        print(f"  Win Rate: {port.get('win_rate', 0):.1f}%")

    print("-" * 50)
    print(
        f"  Today: {daily.get('total_trades', 0)} trades, ${daily.get('pnl', 0):+.2f}"
    )
    print(f"  Streak: {streak.get('current', 0)} {streak.get('type', 'none')}s")
    print("=" * 50)

    return result


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="Unified report command",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  (default)     Today's summary
  daily         Daily report
  weekly        Weekly breakdown
  profit        Profit tracker
  streak        Win/loss streaks

Examples:
  python cli/report.py                    # Summary
  python cli/report.py daily              # Daily
  python cli/report.py daily --date 2026-01-05
  python cli/report.py weekly             # Weekly
  python cli/report.py profit --days 30   # Profit
  python cli/report.py streak             # Streaks
  python cli/report.py --telegram         # Send to Telegram
        """,
    )

    parser.add_argument(
        "mode",
        nargs="?",
        default="summary",
        choices=["summary", "daily", "weekly", "profit", "streak"],
        help="Report mode",
    )
    parser.add_argument("--date", help="Date for daily report (YYYY-MM-DD)")
    parser.add_argument("--days", type=int, default=30, help="Days to include")
    parser.add_argument("--goal", type=float, default=0, help="Profit goal")
    parser.add_argument(
        "--telegram", "-t", action="store_true", help="Send to Telegram"
    )
    parser.add_argument("--json", "-j", action="store_true", help="JSON output")

    args = parser.parse_args()

    if args.mode == "daily":
        result = daily_report(args.date, args.json)
    elif args.mode == "weekly":
        result = weekly_report(args.days // 7 or 4, args.json)
    elif args.mode == "profit":
        result = profit_report(args.days, args.goal, args.json)
    elif args.mode == "streak":
        result = streak_report(args.json)
    else:
        result = summary_report(args.json)

    # Send to Telegram if requested
    if args.telegram and not args.json:
        msg = f"<b>{args.mode.upper()} REPORT</b>\n"

        if args.mode == "summary":
            port = result.get("portfolio", {})
            daily = result.get("daily", {})
            pnl = port.get("equity", 0) - port.get("initial", 0)
            msg += f"Portfolio: ${port.get('equity', 0):,.2f}\n"
            msg += f"P&L: ${pnl:+,.2f}\n"
            msg += f"Today: {daily.get('total_trades', 0)} trades, ${daily.get('pnl', 0):+.2f}"

        if send_telegram(msg):
            print("\nSent to Telegram")


if __name__ == "__main__":
    main()
