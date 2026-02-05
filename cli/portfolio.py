#!/usr/bin/env python3
"""
Unified Portfolio Command
=========================
All portfolio operations in one command.

Usage:
    python cli/portfolio.py                    # Show portfolio status (default)
    python cli/portfolio.py alerts             # Check alerts
    python cli/portfolio.py alerts --monitor   # Continuous monitoring
    python cli/portfolio.py snapshot           # Current snapshot
    python cli/portfolio.py snapshot --save    # Save snapshot
    python cli/portfolio.py size AAPL 150 145  # Position sizing
    python cli/portfolio.py monitor            # Monitor positions
"""

import argparse
import json
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from src.utils.file_io import safe_write_json

logger = logging.getLogger(__name__)

# Load config for thresholds
try:
    from src.config import get_config

    _cfg = get_config()
    # Position limits
    MAX_POSITION_PCT = (
        _cfg.positions.max_position_pct * 100
    )  # Convert to percentage (20%)
    # Risk settings - use 2% as default risk per trade (standard for swing trading)
    RISK_PCT = 2.0  # Not directly in config, standard default
    # Win rate threshold for alerts
    MIN_WIN_RATE = 40  # Standard threshold, not configurable
    MIN_TRADES_FOR_ALERT = 10  # Need enough trades for statistical significance
    # L11-L15 FIX: Load argparse defaults from config
    DEFAULT_CAPITAL = _cfg._raw.get("defaults", {}).get("initial_capital", 10000)
except ImportError:
    # Fallback defaults if config unavailable
    MAX_POSITION_PCT = 20.0
    RISK_PCT = 2.0
    MIN_WIN_RATE = 40
    MIN_TRADES_FOR_ALERT = 10
    DEFAULT_CAPITAL = 10000

# =============================================================================
# SHARED UTILITIES
# =============================================================================

SNAPSHOT_DIR = Path("data/snapshots")


def get_portfolio():
    """Get paper trading portfolio."""
    try:
        from src.paper_trading.portfolio import PaperPortfolio

        return PaperPortfolio()
    except Exception as e:
        logger.debug(f"Could not load PaperPortfolio: {e}")
        return None


def get_portfolio_status() -> dict[str, Any]:
    """Get current portfolio status."""
    portfolio = get_portfolio()
    if not portfolio:
        return {"error": "Portfolio not available"}

    try:
        positions = portfolio.get_open_positions()
        stats = portfolio.get_stats()

        return {
            "equity": portfolio.get_equity(),
            "cash": portfolio.get_cash(),
            "initial_capital": portfolio.initial_capital,
            "positions": len(positions),
            "position_list": positions,
            "pnl": portfolio.get_equity() - portfolio.initial_capital,
            "pnl_pct": (portfolio.get_equity() - portfolio.initial_capital)
            / portfolio.initial_capital
            * 100,
            "win_rate": stats.win_rate
            if hasattr(stats, "win_rate")
            else getattr(stats, "get", lambda x: 0)("win_rate"),
            "total_trades": stats.total_trades
            if hasattr(stats, "total_trades")
            else getattr(stats, "get", lambda x: 0)("total_trades"),
            "stats": stats,
        }
    except Exception as e:
        return {"error": str(e)}


# =============================================================================
# STATUS MODE (default)
# =============================================================================


def show_status(as_json: bool = False) -> dict:
    """Show portfolio status."""
    status = get_portfolio_status()

    if as_json:
        print(json.dumps(status, indent=2, default=str))
        return status

    if "error" in status:
        print(f"Error: {status['error']}")
        return status

    print("=" * 50)
    print("PORTFOLIO STATUS")
    print("=" * 50)
    print(f"  Equity: ${status['equity']:,.2f}")
    print(f"  Cash: ${status['cash']:,.2f}")
    print(f"  Positions: {status['positions']}")
    print("-" * 50)
    print(f"  P&L: ${status['pnl']:,.2f} ({status['pnl_pct']:+.2f}%)")
    print(f"  Win Rate: {status['win_rate']:.1f}%")
    print(f"  Total Trades: {status['total_trades']}")
    print("=" * 50)

    # Show positions
    positions = status.get("position_list", [])
    if positions:
        print("\nOPEN POSITIONS:")
        for p in positions:
            sym = p.symbol if hasattr(p, "symbol") else p.get("symbol", "?")
            dir_ = p.direction if hasattr(p, "direction") else p.get("direction", "?")
            shares = p.shares if hasattr(p, "shares") else p.get("shares", 0)
            entry = (
                p.entry_price if hasattr(p, "entry_price") else p.get("entry_price", 0)
            )
            print(f"  {sym}: {shares:.2f} {dir_} @ ${entry:.2f}")

    return status


# =============================================================================
# ALERTS MODE
# =============================================================================


def check_alerts(threshold: float = 5.0, as_json: bool = False) -> list[dict]:
    """Check for portfolio alerts."""
    alerts = []
    status = get_portfolio_status()

    if "error" in status:
        return [{"level": "ERROR", "message": status["error"]}]

    # Drawdown alert
    pnl_pct = status["pnl_pct"]
    if pnl_pct <= -threshold:
        alerts.append(
            {
                "level": "CRITICAL",
                "title": "Drawdown Alert",
                "message": f"Portfolio down {abs(pnl_pct):.1f}% - exceeds {threshold}% threshold",
            }
        )
    elif pnl_pct <= -threshold * 0.7:
        alerts.append(
            {
                "level": "WARNING",
                "title": "Drawdown Warning",
                "message": f"Portfolio down {abs(pnl_pct):.1f}% - approaching {threshold}% threshold",
            }
        )

    # Win rate alert (using config-based thresholds)
    win_rate = status["win_rate"]
    total_trades = status["total_trades"]
    if total_trades >= MIN_TRADES_FOR_ALERT and win_rate < MIN_WIN_RATE:
        alerts.append(
            {
                "level": "WARNING",
                "title": "Win Rate Low",
                "message": f"Win rate at {win_rate:.1f}% after {total_trades} trades",
            }
        )

    # Equity high
    if pnl_pct >= 5:
        alerts.append(
            {
                "level": "INFO",
                "title": "Equity High",
                "message": f"Portfolio up {pnl_pct:.1f}%!",
            }
        )

    if as_json:
        print(json.dumps(alerts, indent=2))
        return alerts

    print("=" * 50)
    print("PORTFOLIO ALERTS")
    print("=" * 50)

    if not alerts:
        print("  No alerts - portfolio is healthy")
    else:
        for alert in alerts:
            level = alert["level"]
            icon = {"CRITICAL": "!", "WARNING": "-", "INFO": "*"}.get(level, " ")
            print(f"  [{icon}] {alert['title']}: {alert['message']}")

    print("=" * 50)
    return alerts


def run_alert_monitor(threshold: float = 5.0, interval: int = 60):
    """Run continuous alert monitoring."""
    import time

    print(f"Monitoring portfolio (threshold: {threshold}%, interval: {interval}s)")
    print("Press Ctrl+C to stop\n")

    try:
        while True:
            alerts = check_alerts(threshold)
            critical = [a for a in alerts if a.get("level") == "CRITICAL"]

            if critical:
                # Try to send Telegram
                try:
                    import requests

                    token = os.environ.get("TELEGRAM_BOT_TOKEN")
                    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
                    if token and chat_id:
                        msg = "\n".join(
                            [f"{a['title']}: {a['message']}" for a in critical]
                        )
                        # P1 FIX: Add timeout to prevent indefinite hang
                        requests.post(
                            f"https://api.telegram.org/bot{token}/sendMessage",
                            data={"chat_id": chat_id, "text": f"ALERT\n{msg}"},
                            timeout=10,
                        )
                except Exception as e:
                    logger.warning(f"Failed to send Telegram alert: {e}")

            time.sleep(interval)
    except KeyboardInterrupt:
        print("\nMonitoring stopped")


# =============================================================================
# SNAPSHOT MODE
# =============================================================================


def take_snapshot(save: bool = False, as_json: bool = False) -> dict:
    """Take portfolio snapshot."""
    status = get_portfolio_status()
    status["timestamp"] = datetime.now().isoformat()

    if save:
        SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
        filename = (
            SNAPSHOT_DIR / f"snapshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        # P2-3 FIX: Use safe_write_json with FileLock for consistency
        if safe_write_json(filename, status, timeout=10.0, indent=2):
            status["saved_to"] = str(filename)
        else:
            status["error"] = "Failed to save snapshot"

    if as_json:
        print(json.dumps(status, indent=2, default=str))
        return status

    print("=" * 50)
    print(f"PORTFOLIO SNAPSHOT - {status['timestamp'][:19]}")
    print("=" * 50)

    if "error" not in status:
        print(f"  Equity: ${status['equity']:,.2f}")
        print(f"  Cash: ${status['cash']:,.2f}")
        print(f"  Positions: {status['positions']}")
        print(f"  P&L: ${status['pnl']:,.2f} ({status['pnl_pct']:+.2f}%)")

    if save:
        print(f"\n  Saved to: {status['saved_to']}")

    print("=" * 50)
    return status


def list_snapshots(as_json: bool = False) -> list[dict]:
    """List saved snapshots."""
    if not SNAPSHOT_DIR.exists():
        return []

    snapshots = []
    for f in sorted(SNAPSHOT_DIR.glob("snapshot_*.json"), reverse=True)[:10]:
        try:
            with open(f) as file:
                data = json.load(file)
                snapshots.append(
                    {
                        "file": f.name,
                        "timestamp": data.get("timestamp", ""),
                        "equity": data.get("equity", 0),
                        "pnl_pct": data.get("pnl_pct", 0),
                    }
                )
        except Exception as e:
            logger.debug(f"Error loading snapshot {f}: {e}")

    if as_json:
        print(json.dumps(snapshots, indent=2))
        return snapshots

    print("=" * 50)
    print("SAVED SNAPSHOTS")
    print("=" * 50)

    for s in snapshots:
        print(f"  {s['timestamp'][:16]}: ${s['equity']:,.2f} ({s['pnl_pct']:+.2f}%)")

    print("=" * 50)
    return snapshots


# =============================================================================
# SIZE MODE - Position sizing
# =============================================================================


def calculate_size(
    entry: float,
    stop: float,
    target: float = 0,
    portfolio: float = 10000,
    risk_pct: float = RISK_PCT,
    max_position: float = MAX_POSITION_PCT,
    as_json: bool = False,
) -> dict:
    """Calculate position size."""

    # Default target if not provided
    if target <= 0:
        if stop < entry:  # Long
            target = entry + 2 * (entry - stop)  # 2:1 R:R
        else:  # Short
            target = entry - 2 * (stop - entry)

    # P2-17 FIX: Guard against division by zero for entry and risk_per_share
    if entry <= 0:
        return {"error": "Invalid entry price (must be > 0)"}

    risk_per_share = abs(entry - stop)
    reward_per_share = abs(target - entry)

    if risk_per_share <= 0:
        return {"error": "Invalid stop loss"}

    # R:R ratio
    rr = reward_per_share / risk_per_share

    # Calculate shares
    risk_amount = portfolio * (risk_pct / 100)
    risk_shares = int(risk_amount / risk_per_share)

    max_value = portfolio * (max_position / 100)
    max_shares = int(max_value / entry)

    shares = min(risk_shares, max_shares)
    limited_by = "risk" if shares == risk_shares else "position_size"

    result = {
        "entry": entry,
        "stop": stop,
        "target": target,
        "risk_reward": rr,
        "shares": shares,
        "position_value": shares * entry,
        "position_pct": (shares * entry / portfolio) * 100,
        "risk_amount": shares * risk_per_share,
        "risk_pct_actual": (shares * risk_per_share / portfolio) * 100,
        "potential_profit": shares * reward_per_share,
        "limited_by": limited_by,
    }

    if as_json:
        print(json.dumps(result, indent=2))
        return result

    print("=" * 50)
    print("POSITION SIZE")
    print("=" * 50)
    print(f"  Entry: ${entry:.2f}")
    print(f"  Stop: ${stop:.2f}")
    print(f"  Target: ${target:.2f}")
    print(f"  R:R: {rr:.2f}:1")
    print("-" * 50)
    print(f"  Shares: {shares}")
    print(f"  Value: ${result['position_value']:,.2f} ({result['position_pct']:.1f}%)")
    print(f"  Risk: ${result['risk_amount']:.2f} ({result['risk_pct_actual']:.1f}%)")
    print(f"  Profit: ${result['potential_profit']:.2f}")
    print(f"  Limited by: {limited_by}")
    print("=" * 50)

    return result


# =============================================================================
# MONITOR MODE
# =============================================================================


def monitor_positions(interval: int = 30, as_json: bool = False) -> None:
    """Monitor open positions."""
    import time

    print(f"Monitoring positions (interval: {interval}s)")
    print("Press Ctrl+C to stop\n")

    try:
        while True:
            status = get_portfolio_status()

            if as_json:
                print(json.dumps(status, indent=2, default=str))
            else:
                print(f"\n[{datetime.now().strftime('%H:%M:%S')}]")
                print(f"  Equity: ${status.get('equity', 0):,.2f}")
                print(
                    f"  P&L: ${status.get('pnl', 0):,.2f} ({status.get('pnl_pct', 0):+.2f}%)"
                )

                positions = status.get("position_list", [])
                for p in positions:
                    sym = p.symbol if hasattr(p, "symbol") else p.get("symbol", "?")
                    dir_ = (
                        p.direction
                        if hasattr(p, "direction")
                        else p.get("direction", "?")
                    )
                    print(f"    {sym} ({dir_})")

            time.sleep(interval)
    except KeyboardInterrupt:
        print("\nMonitoring stopped")


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="Unified portfolio command",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  (default)     Show portfolio status
  alerts        Check/monitor alerts
  snapshot      Take/list snapshots
  size          Calculate position size
  monitor       Monitor positions

Examples:
  python cli/portfolio.py                    # Status
  python cli/portfolio.py alerts             # Check alerts
  python cli/portfolio.py alerts --monitor   # Continuous
  python cli/portfolio.py snapshot           # Current
  python cli/portfolio.py snapshot --save    # Save
  python cli/portfolio.py snapshot --list    # History
  python cli/portfolio.py size 150 145 160   # Sizing
  python cli/portfolio.py monitor            # Watch
        """,
    )

    parser.add_argument(
        "mode",
        nargs="?",
        default="status",
        choices=["status", "alerts", "snapshot", "size", "monitor"],
        help="Operation mode",
    )
    parser.add_argument("args", nargs="*", help="Mode-specific arguments")
    parser.add_argument("--save", action="store_true", help="Save snapshot")
    parser.add_argument("--list", action="store_true", help="List snapshots")
    parser.add_argument(
        "--monitor", "-m", action="store_true", help="Continuous monitoring"
    )
    parser.add_argument(
        "--threshold", type=float, default=5.0, help="Alert threshold %%"
    )
    parser.add_argument(
        "--interval", type=int, default=60, help="Monitor interval (sec)"
    )
    parser.add_argument(
        "--portfolio", "-p", type=float, default=DEFAULT_CAPITAL, help="Portfolio value"
    )
    parser.add_argument(
        "--risk", "-r", type=float, default=2.0, help="Risk per trade %%"
    )
    parser.add_argument("--json", "-j", action="store_true", help="JSON output")

    args = parser.parse_args()

    # Get portfolio capital if available
    portfolio = get_portfolio()
    if portfolio and args.portfolio == 10000:
        try:
            args.portfolio = portfolio.get_equity()
        except Exception as e:
            logger.debug(f"Could not get portfolio equity: {e}")

    if args.mode == "alerts":
        if args.monitor:
            run_alert_monitor(args.threshold, args.interval)
        else:
            check_alerts(args.threshold, args.json)

    elif args.mode == "snapshot":
        if args.list:
            list_snapshots(args.json)
        else:
            take_snapshot(args.save, args.json)

    elif args.mode == "size":
        if len(args.args) < 2:
            print("Usage: python cli/portfolio.py size ENTRY STOP [TARGET]")
            return
        try:
            entry = float(args.args[0])
            stop = float(args.args[1])
            target = float(args.args[2]) if len(args.args) > 2 else 0
        except ValueError as e:
            print(f"Error: Invalid numeric value - {e}")
            print("Usage: python cli/portfolio.py size ENTRY STOP [TARGET]")
            return
        calculate_size(
            entry, stop, target, args.portfolio, args.risk, as_json=args.json
        )

    elif args.mode == "monitor":
        monitor_positions(args.interval, args.json)

    else:  # status
        show_status(args.json)


if __name__ == "__main__":
    main()
