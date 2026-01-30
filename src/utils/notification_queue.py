#!/usr/bin/env python3
"""
Telegram Notification Queue - Shared between paper_trader_v3 and telegram_daemon.

This module provides a file-based queue for proactive notifications.
paper_trader_v3 writes notifications, telegram_daemon reads and sends them.
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

# File locking for safe concurrent access
try:
    import filelock

    FILE_LOCK_AVAILABLE = True
except ImportError:
    FILE_LOCK_AVAILABLE = False

logger = logging.getLogger(__name__)

# Notification file path
NOTIFICATION_FILE = (
    Path(__file__).parent.parent.parent / "data" / "telegram_notifications.json"
)


def _get_lock():
    """Get file lock for notification file."""
    if FILE_LOCK_AVAILABLE:
        lock_file = NOTIFICATION_FILE.with_suffix(".json.lock")
        return filelock.FileLock(lock_file, timeout=5)
    else:
        from contextlib import nullcontext

        return nullcontext()


def add_notification(notification: Dict) -> bool:
    """
    Add a notification to the queue.

    Args:
        notification: Dict with keys like:
            - type: "ENTRY" or "EXIT"
            - portfolio: "AGGRESSIVE", "CONSERVATIVE", "HYBRID", "SMART", or "CARVER"
            - symbol: Stock/crypto symbol
            - price: Entry/exit price
            - shares: Number of shares
            - pnl: P&L (for EXIT only)
            - pnl_pct: P&L percentage (for EXIT only)
            - reason: Exit reason (for EXIT only)
            - stop_loss: Stop loss price (for ENTRY only)

    Returns:
        True if notification was added successfully.
    """
    try:
        # Ensure timestamp
        if "timestamp" not in notification:
            notification["timestamp"] = datetime.now().isoformat()

        with _get_lock():
            # Read existing notifications
            data = {"pending": [], "sent": []}
            if NOTIFICATION_FILE.exists():
                try:
                    with open(NOTIFICATION_FILE, encoding="utf-8") as f:
                        data = json.load(f)
                except (json.JSONDecodeError, OSError):
                    data = {"pending": [], "sent": []}

            # Ensure structure
            if "pending" not in data:
                data["pending"] = []

            # Add notification
            data["pending"].append(notification)

            # Keep only last 100 sent notifications (for history)
            if "sent" in data:
                data["sent"] = data["sent"][-100:]

            # Write back
            NOTIFICATION_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(NOTIFICATION_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, default=str)

        return True

    except Exception as e:
        if FILE_LOCK_AVAILABLE and isinstance(e, filelock.Timeout):
            logger.warning("Could not acquire lock for notification file")
        else:
            logger.error(f"Error adding notification: {e}")
        return False


def get_pending_notifications() -> List[Dict]:
    """
    Get all pending notifications and clear them from the queue.

    Returns:
        List of notification dicts.
    """
    try:
        with _get_lock():
            if not NOTIFICATION_FILE.exists():
                return []

            with open(NOTIFICATION_FILE, encoding="utf-8") as f:
                data = json.load(f)

            pending = data.get("pending", [])
            if not pending:
                return []

            # Move pending to sent and clear pending
            if "sent" not in data:
                data["sent"] = []
            data["sent"].extend(pending)
            data["pending"] = []

            # Keep only last 100 sent
            data["sent"] = data["sent"][-100:]

            with open(NOTIFICATION_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, default=str)

            return pending

    except Exception as e:
        if FILE_LOCK_AVAILABLE and isinstance(e, filelock.Timeout):
            logger.warning("Could not acquire lock for notification file")
        else:
            logger.error(f"Error getting notifications: {e}")
        return []


def add_entry_notification(
    portfolio: str,
    symbol: str,
    price: float,
    shares: float,
    direction: str,
    stop_loss: float,
) -> bool:
    """Helper to add an entry notification."""
    return add_notification(
        {
            "type": "ENTRY",
            "portfolio": portfolio.upper(),
            "symbol": symbol,
            "price": price,
            "shares": shares,
            "direction": direction,
            "stop_loss": stop_loss,
        }
    )


def add_exit_notification(
    portfolio: str,
    symbol: str,
    pnl: float,
    pnl_pct: float,
    reason: str,
    entry_price: float,
    exit_price: float,
    direction: str = "long",
) -> bool:
    """Helper to add an exit notification."""
    return add_notification(
        {
            "type": "EXIT",
            "portfolio": portfolio.upper(),
            "symbol": symbol,
            "pnl": pnl,
            "pnl_pct": pnl_pct,
            "reason": reason,
            "entry_price": entry_price,
            "exit_price": exit_price,
            "direction": direction,
        }
    )


def add_partial_exit_notification(
    portfolio: str, symbol: str, pnl_pct: float, shares_closed_pct: float = 50.0
) -> bool:
    """Helper to add a partial exit notification (A1 feature - 50% profit taking)."""
    return add_notification(
        {
            "type": "PARTIAL_EXIT",
            "portfolio": portfolio.upper(),
            "symbol": symbol,
            "pnl_pct": pnl_pct,
            "shares_closed_pct": shares_closed_pct,
        }
    )


def add_cooling_notification(
    portfolio: str, consecutive_losses: int, cooling_until: str
) -> bool:
    """Helper to add a cooling period notification (B2 filter activated)."""
    return add_notification(
        {
            "type": "COOLING",
            "portfolio": portfolio.upper(),
            "consecutive_losses": consecutive_losses,
            "cooling_until": cooling_until,
        }
    )


def add_cooling_expired_notification(portfolio: str) -> bool:
    """Helper to add a cooling period expired notification (B2 filter deactivated)."""
    return add_notification(
        {
            "type": "COOLING_EXPIRED",
            "portfolio": portfolio.upper(),
        }
    )


def add_manual_close_notification(portfolio: str, symbol: str, pnl: float) -> bool:
    """Helper to add a manual close notification (via Telegram /close command)."""
    return add_notification(
        {
            "type": "MANUAL_CLOSE",
            "portfolio": portfolio.upper(),
            "symbol": symbol,
            "pnl": pnl,
        }
    )


def format_notification_message(notif: Dict) -> str:
    """
    Format a notification for Telegram display.

    Args:
        notif: Notification dict with type, portfolio, symbol, etc.

    Returns:
        Formatted HTML message for Telegram.
    """
    notif_type = notif.get("type", "")
    portfolio = notif.get("portfolio", "UNKNOWN")
    symbol = notif.get("symbol", "UNKNOWN")

    if notif_type == "ENTRY":
        price = notif.get("price", 0)
        shares = notif.get("shares", 0)
        direction = notif.get("direction", "long").upper()
        stop_loss = notif.get("stop_loss", 0)

        # Smart price formatting for small prices (crypto like SHIB)
        def fmt_price(p):
            if p < 0.01:
                return f"${p:.8f}"
            elif p < 1:
                return f"${p:.4f}"
            else:
                return f"${p:.2f}"

        # Smart shares formatting (for crypto can be < 1)
        def fmt_shares(s):
            if s >= 1000000:
                return f"{s/1000000:.1f}M"
            elif s >= 1000:
                return f"{s/1000:.1f}K"
            elif s >= 1:
                return f"{s:.0f}"
            elif s >= 0.01:
                return f"{s:.2f}"
            else:
                return f"{s:.6f}"

        return (
            f"<b>ENTRY {direction}</b> | {portfolio}\n"
            f"<b>{symbol}</b> a {fmt_price(price)}\n"
            f"{fmt_shares(shares)} shares | Stop: {fmt_price(stop_loss)}"
        )

    elif notif_type == "EXIT":
        pnl = notif.get("pnl", 0)
        pnl_pct = notif.get("pnl_pct", 0)
        reason = notif.get("reason", "UNKNOWN")
        direction = notif.get("direction", "long").upper()
        timestamp = notif.get("timestamp", "")

        # Parse timestamp and format in Munich time (Europe/Berlin)
        time_str = ""
        if timestamp:
            try:
                from datetime import datetime

                import pytz

                dt = datetime.fromisoformat(timestamp)
                # Convert to Munich time (Europe/Berlin)
                munich_tz = pytz.timezone("Europe/Berlin")
                if dt.tzinfo is None:
                    dt = pytz.utc.localize(dt)
                dt_munich = dt.astimezone(munich_tz)
                time_str = dt_munich.strftime("%H:%M")
            except (ValueError, TypeError, ImportError) as e:
                logger.debug(f"Could not parse timestamp: {e}")
                time_str = ""

        # Translate reason to friendly text
        reason_map = {
            "TRAILING_STOP": "Trailing Stop",
            "STOP_LOSS": "Stop Loss",
            "TARGET": "Target",
            "US_MARKET_CLOSE": "Cierre mercado US",
            "TIME_EXIT": "Time exit",
            "PARTIAL_PROFIT": "Parcial",
        }

        # Handle composite reasons like "EOD_CLOSE (EOD close (JP closes at 15:00))"
        if reason.startswith("EOD_CLOSE"):
            # Extract market info from parentheses
            if "(" in reason:
                # Extract content between first "(" and last ")"
                inner = reason[reason.find("(") + 1 : reason.rfind(")")]
                # Remove duplicate "EOD close" if present
                inner = inner.replace("EOD close", "").strip()
                # Remove leading parentheses
                inner = inner.lstrip("(").rstrip(")")
                friendly_reason = f"Cierre EOD ({inner})"
            else:
                friendly_reason = "Cierre EOD"

        # Handle composite reasons like "SECTOR_MOVE:GLD"
        elif reason.startswith("SECTOR_MOVE:"):
            sector = reason.split(":")[1] if ":" in reason else "sector"
            friendly_reason = f"Mov. {sector}"

        else:
            friendly_reason = reason_map.get(reason, reason)

        # Smart P&L formatting for small amounts
        def fmt_pnl(p):
            if abs(p) < 0.01:
                return f"{p:+.6f}"
            elif abs(p) < 1:
                return f"{p:+.4f}"
            else:
                return f"{p:+.2f}"

        # Build message with timestamp if available
        msg = f"<b>EXIT {direction}</b> | {portfolio}\n"
        msg += f"<b>{symbol}</b> ${fmt_pnl(pnl)} ({pnl_pct:+.1f}%)\n"
        if time_str:
            msg += f"{friendly_reason} ({time_str})"
        else:
            msg += friendly_reason

        return msg

    elif notif_type == "COOLING":
        consecutive_losses = notif.get("consecutive_losses", 3)
        cooling_until = notif.get("cooling_until", "")
        # Parse time and format nicely
        try:
            from datetime import datetime

            dt = datetime.fromisoformat(cooling_until)
            time_str = dt.strftime("%H:%M")
        except (ValueError, TypeError):
            time_str = cooling_until

        return (
            f"<b>COOLING</b> | {portfolio}\n"
            f"{consecutive_losses} perdidas consecutivas\n"
            f"Pausado hasta {time_str}"
        )

    elif notif_type == "COOLING_EXPIRED":
        return f"<b>COOLING EXPIRED</b> | {portfolio}\n" f"Puede operar de nuevo"

    elif notif_type == "PARTIAL_EXIT":
        pnl_pct = notif.get("pnl_pct", 0)
        shares_pct = notif.get("shares_closed_pct", 50)
        return (
            f"<b>PARTIAL EXIT</b> | {portfolio}\n"
            f"<b>{symbol}</b> +{pnl_pct:.1f}%\n"
            f"{shares_pct:.0f}% cerrado, stop a breakeven"
        )

    elif notif_type == "MANUAL_CLOSE":
        pnl = notif.get("pnl", 0)
        return f"<b>MANUAL CLOSE</b> | {portfolio}\n" f"<b>{symbol}</b> ${pnl:+.2f}"

    else:
        return f"[{notif_type}] {portfolio}: {symbol}"


def get_daily_summary_data(state_file: Path) -> Optional[Dict]:
    """
    Get data for daily summary from state file.

    Returns:
        Dict with summary data for each portfolio, or None if state unavailable.
    """
    try:
        if not state_file.exists():
            return None

        with open(state_file, encoding="utf-8") as f:
            state = json.load(f)

        summary = {}

        # 4 portfolios (AGGRESSIVE and REDDIT eliminated 2026-01-22)
        all_portfolios = ["conservative", "hybrid", "smart", "carver"]

        for portfolio_key in all_portfolios:
            portfolio_data = state.get(portfolio_key, {})
            if not portfolio_data:
                continue  # Skip if portfolio doesn't exist in state

            trades = portfolio_data.get("trades_history", [])

            # Calculate today's trades
            today = datetime.now().date()
            today_trades = []
            for t in trades:
                try:
                    exit_time_str = t.get("exit_time", "")
                    if exit_time_str:
                        exit_time = datetime.fromisoformat(
                            exit_time_str.replace("Z", "+00:00")
                        )
                        if exit_time.date() == today:
                            today_trades.append(t)
                except (ValueError, AttributeError):
                    continue

            # Calculate stats
            today_pnl = sum(t.get("pnl", 0) for t in today_trades)
            wins = sum(
                1 for t in today_trades if t.get("pnl", 0) >= 0
            )  # Breakeven = win
            losses = sum(1 for t in today_trades if t.get("pnl", 0) < 0)

            # Get equity and calculate percentage
            equity = portfolio_data.get("equity", 10000)
            initial = 10000  # Assuming initial capital
            pnl_pct = ((equity - initial) / initial) * 100 if initial > 0 else 0

            summary[portfolio_key] = {
                "name": portfolio_key.upper(),
                "today_pnl": today_pnl,
                "today_pnl_pct": (today_pnl / initial) * 100 if initial > 0 else 0,
                "wins": wins,
                "losses": losses,
                "equity": equity,
                "total_pnl_pct": pnl_pct,
            }

        return summary

    except Exception as e:
        logger.error(f"Error getting daily summary data: {e}")
        return None


def format_daily_summary(summary: Dict) -> str:
    """
    Format daily summary for Telegram in tabular format.

    Args:
        summary: Dict from get_daily_summary_data()

    Returns:
        Formatted HTML message.
    """
    msg = "<b>RESUMEN DEL DIA</b>\n\n"
    msg += "<pre>"
    msg += "Portfolio    P&L Hoy    W/L\n"
    msg += "─" * 30 + "\n"

    # 4 portfolios (AGGRESSIVE and REDDIT eliminated 2026-01-22)
    portfolios = ["conservative", "hybrid", "smart", "carver"]
    short_names = {
        "conservative": "CON",
        "hybrid": "HYBRID",
        "smart": "SMART",
        "carver": "CARVER",
    }

    leader = None
    leader_pnl = float("-inf")

    for pf_key in portfolios:
        pf = summary.get(pf_key, {})
        if not pf:
            continue  # Skip if portfolio not in summary

        today_pnl = pf.get("today_pnl", 0)
        pf.get("today_pnl_pct", 0)
        wins = pf.get("wins", 0)
        losses = pf.get("losses", 0)

        # Track leader
        if today_pnl > leader_pnl:
            leader_pnl = today_pnl
            leader = short_names[pf_key]

        # Format P&L with sign
        pnl_str = f"{today_pnl:+.2f}"

        # Tabular row
        name = short_names[pf_key]
        msg += f"{name:10} ${pnl_str:>8}  {wins}W/{losses}L\n"

    msg += "</pre>\n"

    # Add leader with medal emoji
    if leader:
        emoji = "🏆" if leader_pnl > 0 else "📊"
        msg += f"\n{emoji} Lider: <b>{leader}</b> ({leader_pnl:+.2f})"

    return msg
