#!/usr/bin/env python3
"""
Telegram Notification Queue - Shared between paper_trader_v3 and telegram_daemon.

This module provides a file-based queue for proactive notifications.
paper_trader_v3 writes notifications, telegram_daemon reads and sends them.

Locking convention (F056) -- notification_queue owns its own FileLock
(`_get_lock()`, a lock file at NOTIFICATION_FILE.with_suffix(".json.lock")).
To prevent double-lock on the same path:

- Read-modify-write sequences over NOTIFICATION_FILE (`add_notification`,
  `get_pending_notifications`) hold `_get_lock()` across the whole operation
  and use RAW I/O (Path.read_text / write_text / json.loads) plus
  `atomic_write_json` INSIDE the held lock. `atomic_write_json` does NOT
  acquire its own lock, so nesting is safe. Do NOT use `safe_read_json` /
  `safe_write_json` here -- those acquire a FileLock on the same path and
  would deadlock.

- Read-modify-write sequences over UNSENT_FILE (`get_unsent_notifications`)
  follow the same rule (raw I/O under `_get_lock()`).

- Simple append-only operations on UNSENT_FILE (`persist_unsent_notification`)
  use `safe_read_json` + `safe_write_json`, each of which handles its own
  FileLock internally. These operations do NOT hold `_get_lock()`.

If you extend this module, pick the appropriate strategy based on whether
the operation is a simple append (safe_*) or a read-modify-write sequence
that needs to be atomic as a whole (raw I/O under `_get_lock()`).
"""

import json
import logging
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from src.utils.file_io import atomic_write_json, safe_read_json, safe_write_json
from src.utils.symbol_utils import get_market_prefix

# File locking for safe concurrent access
try:
    import filelock

    FILE_LOCK_AVAILABLE = True
except ImportError:
    import types as _types

    filelock = _types.ModuleType("filelock")  # stub for type checker
    FILE_LOCK_AVAILABLE = False

logger = logging.getLogger(__name__)

# Notification file path
NOTIFICATION_FILE = Path(__file__).parent.parent.parent / "data" / "telegram_notifications.json"

# Unsent notifications persistence file (retry after reconnect)
UNSENT_FILE = Path(__file__).parent.parent.parent / "data" / "unsent_notifications.json"

# Max age for retrying unsent notifications (1 hour)
_UNSENT_MAX_AGE_SECONDS = 3600


def _get_lock() -> AbstractContextManager[Any]:
    """Get file lock for notification file."""
    if FILE_LOCK_AVAILABLE:
        lock_file = NOTIFICATION_FILE.with_suffix(".json.lock")
        return filelock.FileLock(lock_file, timeout=5)
    from contextlib import nullcontext

    return nullcontext()


def persist_unsent_notification(message_text: str) -> bool:
    """Persist a failed notification for retry on the next check cycle.

    Called by the Telegram scheduler when ``_send_with_retry`` fails
    (e.g. network outage). The notification is stored with a timestamp
    so stale messages (>1 hour) can be discarded.

    Args:
        message_text: The formatted HTML message that failed to send.

    Returns:
        True if persisted successfully.
    """
    try:
        data: list[dict[str, Any]] = safe_read_json(str(UNSENT_FILE), default=[]) or []
        data.append(
            {
                "message": message_text,
                "failed_at": datetime.now(tz=UTC).isoformat(),
            }
        )
        return safe_write_json(str(UNSENT_FILE), data)
    except Exception as e:
        logger.error("Failed to persist unsent notification: %s", e)
        return False


def get_unsent_notifications() -> list[dict[str, Any]]:
    """Retrieve unsent notifications that are still within the max age window.

    Reads ``data/unsent_notifications.json``, filters out entries older
    than ``_UNSENT_MAX_AGE_SECONDS``, and clears the file.  The caller
    is responsible for attempting to send each message and calling
    ``persist_unsent_notification`` again for any that still fail.

    Returns:
        List of dicts with ``message`` and ``failed_at`` keys.
    """
    try:
        # Atomic read+clear under single lock (TOCTOU fix v3.113.1):
        # Separate safe_read_json + safe_write_json would release the lock
        # between read and write, allowing a concurrent persist_unsent to
        # write a new entry that gets immediately cleared.
        lock = _get_lock()
        with lock:
            data: list[dict[str, Any]] = []
            if UNSENT_FILE.exists():
                try:
                    raw = UNSENT_FILE.read_text(encoding="utf-8").strip()
                    parsed = json.loads(raw) if raw else []
                    if isinstance(parsed, list):
                        data = parsed
                except (json.JSONDecodeError, OSError) as e:
                    logger.warning("Unsent file corrupt: %s", e)
            if not data:
                return []
            # Clear immediately while still holding the lock
            UNSENT_FILE.write_text("[]", encoding="utf-8")

        # Filter out stale notifications (older than 1 hour)
        now = datetime.now(tz=UTC)
        valid: list[dict[str, Any]] = []
        for entry in data:
            failed_at_str = entry.get("failed_at", "")
            if not failed_at_str:
                continue
            try:
                failed_at = datetime.fromisoformat(failed_at_str)
                if failed_at.tzinfo is None:
                    failed_at = failed_at.replace(tzinfo=UTC)
                age_seconds = (now - failed_at).total_seconds()
                if age_seconds <= _UNSENT_MAX_AGE_SECONDS:
                    valid.append(entry)
                else:
                    logger.debug(
                        "Discarding stale unsent notification (age=%.0fs): %s",
                        age_seconds,
                        entry.get("message", "")[:80],
                    )
            except (ValueError, TypeError):
                logger.debug("Skipping unsent entry with invalid timestamp")
                continue

        if len(data) != len(valid):
            logger.info(
                "Unsent notifications: %d valid, %d expired/invalid (discarded)",
                len(valid),
                len(data) - len(valid),
            )
        return valid
    except Exception as e:
        logger.error("Failed to read unsent notifications: %s", e)
        return []


def add_notification(notification: dict[str, Any]) -> bool:
    """
    Add a notification to the queue.

    Args:
        notification: Dict with keys like:
            - type: "ENTRY" or "EXIT"
            - portfolio: "CONSERVATIVE", "HYBRID", "SMART", "CARVER", or "MAX"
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
            notification["timestamp"] = datetime.now(tz=UTC).isoformat()

        with _get_lock():
            # Read existing notifications (raw I/O within held lock to avoid deadlock)
            data: dict[str, Any] = {"pending": [], "sent": []}
            if NOTIFICATION_FILE.exists():
                try:
                    raw = NOTIFICATION_FILE.read_text(encoding="utf-8").strip()
                    parsed = json.loads(raw) if raw else {}
                    if isinstance(parsed, dict):
                        data = parsed
                except (json.JSONDecodeError, OSError) as e:
                    logger.warning("Notification file corrupt, pending may be lost: %s", e)

            # Ensure structure
            if "pending" not in data:
                data["pending"] = []

            # Add notification
            data["pending"].append(notification)

            # Keep only last 100 sent notifications (for history)
            if "sent" in data:
                data["sent"] = data["sent"][-100:]

            # Write back (atomic via temp-file + rename)
            NOTIFICATION_FILE.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(str(NOTIFICATION_FILE), data)

        return True

    except Exception as e:
        if FILE_LOCK_AVAILABLE and isinstance(e, filelock.Timeout):
            logger.warning("Could not acquire lock for notification file")
        else:
            logger.error(f"Error adding notification: {e}")
        return False


def get_pending_notifications() -> list[dict[str, Any]]:
    """
    Get all pending notifications and clear them from the queue.

    Returns:
        List of notification dicts.
    """
    try:
        with _get_lock():
            # Read within held lock (raw I/O to avoid nested lock deadlock)
            data: dict[str, Any] = {"pending": [], "sent": []}
            if NOTIFICATION_FILE.exists():
                try:
                    raw = NOTIFICATION_FILE.read_text(encoding="utf-8").strip()
                    parsed = json.loads(raw) if raw else {}
                    if isinstance(parsed, dict):
                        data = parsed
                except (json.JSONDecodeError, OSError) as e:
                    logger.warning("Notification file corrupt: %s", e)

            pending: list[dict[str, Any]] = data.get("pending", [])
            if not pending:
                return []

            # Move pending to sent and clear pending
            if "sent" not in data:
                data["sent"] = []
            data["sent"].extend(pending)
            data["pending"] = []

            # Keep only last 100 sent
            data["sent"] = data["sent"][-100:]

            atomic_write_json(str(NOTIFICATION_FILE), data)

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
    target: float = 0,
    score: float = 0,
    risk_reward: float = 0,
    quality: str = "",  # 2026-02-04: Added quality parameter
    multiplier: float = 1.0,  # Contract multiplier for futures/forex
    margin_cost: float = 0.0,  # Per-unit margin for CFDs/futures (0 = notional)
) -> bool:
    """Helper to add an entry notification with extended info."""
    # Calculate risk/target amounts in dollars (multiplier-aware for futures)
    risk_per_share = abs(price - stop_loss)
    risk_amount = risk_per_share * shares * multiplier
    target_amount = abs(target - price) * shares * multiplier if target > 0 else 0.0

    # Position value: margin cost for derivatives, notional for stocks/crypto
    notional = price * shares * multiplier
    position_value = margin_cost * shares if margin_cost > 0 else notional

    return add_notification(
        {
            "type": "ENTRY",
            "portfolio": portfolio.upper(),
            "symbol": symbol,
            "price": price,
            "shares": shares,
            "direction": direction,
            "stop_loss": stop_loss,
            "target": target,
            "score": score,
            "risk_reward": risk_reward,
            "risk_amount": risk_amount,
            "target_amount": target_amount,
            "position_value": position_value,
            "quality": quality,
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
    entry_time: str = "",
) -> bool:
    """Helper to add an exit notification with duration tracking."""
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
            "entry_time": entry_time,
        }
    )


def add_partial_exit_notification(
    portfolio: str,
    symbol: str,
    pnl_pct: float,
    shares_closed_pct: float = 50.0,
    pnl: float = 0,
) -> bool:
    """Helper to add a partial exit notification (A1 feature - 50% profit taking).

    Args:
        portfolio: Portfolio name (e.g., "SMART")
        symbol: Stock/crypto symbol
        pnl_pct: P&L percentage for the closed portion
        shares_closed_pct: Percentage of position closed (default 50%)
        pnl: Actual P&L dollar amount for the closed portion
    """
    return add_notification(
        {
            "type": "PARTIAL_EXIT",
            "portfolio": portfolio.upper(),
            "symbol": symbol,
            "pnl_pct": pnl_pct,
            "shares_closed_pct": shares_closed_pct,
            "pnl": pnl,
        }
    )


def add_cooling_notification(portfolio: str, consecutive_losses: int, cooling_until: str) -> bool:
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


def format_notification_message(notif: dict[str, Any]) -> str:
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

    # Smart price formatting for small prices (crypto like SHIB)
    def fmt_price(p: float) -> str:
        if p < 0.01:
            return f"${p:.8f}"
        if p < 1:
            return f"${p:.4f}"
        return f"${p:.2f}"

    # Smart shares formatting (for crypto can be < 1)
    def fmt_shares(s: float) -> str:
        if s >= 1000000:
            return f"{s / 1000000:.1f}M"
        if s >= 1000:
            return f"{s / 1000:.1f}K"
        if s >= 1:
            return f"{s:.0f}"
        if s >= 0.01:
            return f"{s:.2f}"
        return f"{s:.6f}"

    market = get_market_prefix(symbol)

    if notif_type == "ENTRY":
        price = notif.get("price", 0)
        shares = notif.get("shares", 0)
        direction = notif.get("direction", "long").upper()
        stop_loss = notif.get("stop_loss", 0)
        target = notif.get("target", 0)
        score = notif.get("score", 0)
        risk_reward = notif.get("risk_reward", 0)
        risk_amount = notif.get("risk_amount", 0)
        position_value = notif.get("position_value", 0)
        quality = notif.get("quality", "")

        # Calculate stop distance percentage
        stop_pct = ((stop_loss - price) / price * 100) if price else 0
        if direction == "SHORT":
            stop_pct = -stop_pct

        # Quality short code: E/G/F/P
        quality_code = {"EXCELLENT": "E", "GOOD": "G", "FAIR": "F", "POOR": "P"}.get(quality, "")

        # Build message — no emojis on entries (clean, distraction-free)
        msg = f"<b>ENTRY {direction}</b> | {portfolio}\n"
        msg += "━━━━━━━━━━━━━━━━━━\n"
        msg += f"<b>[{market}] {symbol}</b> @ {fmt_price(price)}\n"
        msg += f"{fmt_shares(shares)} shares (${position_value:,.0f})\n"
        msg += f"Stop: {fmt_price(stop_loss)} ({stop_pct:+.1f}% | -${risk_amount:.0f})\n"

        if target > 0:
            target_pct = ((target - price) / price * 100) if price else 0
            if direction == "SHORT":
                target_pct = -target_pct
            target_profit = notif.get("target_amount", abs(target - price) * shares)
            msg += f"Target: {fmt_price(target)} ({target_pct:+.1f}% | +${target_profit:.0f})\n"

        # Score, R:R, and Quality info
        info_parts = []
        if score != 0:
            info_parts.append(f"Scr:{score:+.0f}")
        if risk_reward > 0:
            info_parts.append(f"R:R {risk_reward:.1f}")
        if quality_code:
            info_parts.append(f"Q:{quality_code}")
        if info_parts:
            msg += " | ".join(info_parts)

        return msg

    if notif_type == "EXIT":
        pnl = notif.get("pnl", 0)
        pnl_pct = notif.get("pnl_pct", 0)
        reason = notif.get("reason", "UNKNOWN")
        direction = notif.get("direction", "long").upper()
        timestamp = notif.get("timestamp", "")
        entry_time_str = notif.get("entry_time", "")

        # Parse timestamp and format in Munich time (Europe/Berlin)
        time_str = ""
        exit_dt = None
        if timestamp:
            try:
                exit_dt = datetime.fromisoformat(timestamp)
                # Convert to Munich time (Europe/Berlin)
                munich_tz = ZoneInfo("Europe/Berlin")
                if exit_dt.tzinfo is None:
                    exit_dt = exit_dt.replace(tzinfo=UTC)
                exit_dt = exit_dt.astimezone(munich_tz)
                time_str = exit_dt.strftime("%H:%M")
            except (ValueError, TypeError) as e:
                logger.debug(f"Could not parse timestamp: {e}")
                time_str = ""

        # Calculate hold duration
        duration_str = ""
        if entry_time_str and exit_dt:
            try:
                # Handle both ISO string and Unix timestamp (float)
                if isinstance(entry_time_str, (int, float)):
                    entry_dt = datetime.fromtimestamp(entry_time_str, tz=UTC)
                else:
                    entry_dt = datetime.fromisoformat(str(entry_time_str))
                    if entry_dt.tzinfo is None:
                        entry_dt = entry_dt.replace(tzinfo=UTC)
                duration = exit_dt - entry_dt
                total_mins = int(duration.total_seconds() // 60)
                if total_mins >= 1440:  # 24 hours
                    days = total_mins // 1440
                    hours = (total_mins % 1440) // 60
                    duration_str = f"{days}d {hours}h"
                elif total_mins >= 60:
                    hours = total_mins // 60
                    mins = total_mins % 60
                    duration_str = f"{hours}h {mins}m"
                else:
                    duration_str = f"{total_mins}m"
            except (ValueError, TypeError, AttributeError) as e:
                logger.debug(f"Could not calculate duration: {e}")

        # Translate reason to friendly text
        reason_map = {
            "TRAILING_STOP": "Trailing Stop",
            "STOP_LOSS": "Stop Loss",
            "TARGET": "Target",
            "US_MARKET_CLOSE": "Cierre mercado US",
            "TIME_EXIT": "Time exit",
            "PARTIAL_PROFIT": "Parcial",
            "FRIDAY_CLOSE": "Cierre Viernes",
            "PROTECTIVE_CLOSE": "Cierre Protector",
        }

        # Handle composite reasons like "EOD_CLOSE (EOD close (JP closes at 15:00))"
        if reason.startswith("EOD_CLOSE"):
            if "(" in reason:
                inner = reason[reason.find("(") + 1 : reason.rfind(")")]
                inner = inner.replace("EOD close", "").strip()
                inner = inner.lstrip("(").rstrip(")")
                friendly_reason = f"Cierre EOD ({inner})"
            else:
                friendly_reason = "Cierre EOD"
        elif reason.startswith("SECTOR_MOVE:"):
            sector = reason.split(":")[1] if ":" in reason else "sector"
            friendly_reason = f"Mov. {sector}"
        else:
            friendly_reason = reason_map.get(reason, reason)

        # Build message — only P&L color emoji (red/green)
        emoji = "🔴" if pnl < 0 else "🟢" if pnl > 0 else "⚪"
        msg = f"{emoji} <b>EXIT {direction}</b> | {portfolio}\n"
        msg += "━━━━━━━━━━━━━━━━━━\n"
        msg += f"<b>[{market}] {symbol}</b>\n"
        msg += f"P&L: ${pnl:+.2f} ({pnl_pct:+.1f}%)\n"

        if duration_str:
            msg += f"Hold: {duration_str}\n"

        msg += f"{friendly_reason}"
        if time_str:
            msg += f" ({time_str})"

        return msg

    if notif_type == "COOLING":
        consecutive_losses = notif.get("consecutive_losses", 3)
        cooling_until = notif.get("cooling_until", "")
        # Parse time and convert UTC -> Munich (Europe/Berlin)
        try:
            dt = datetime.fromisoformat(cooling_until)
            munich_tz = ZoneInfo("Europe/Berlin")
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            dt = dt.astimezone(munich_tz)
            time_str = dt.strftime("%H:%M")
        except (ValueError, TypeError):
            time_str = cooling_until

        return (
            f"<b>COOLING</b> | {portfolio}\n"
            f"{consecutive_losses} perdidas consecutivas\n"
            f"Pausado hasta {time_str}"
        )

    if notif_type == "COOLING_EXPIRED":
        return f"<b>COOLING EXPIRED</b> | {portfolio}\nPuede operar de nuevo"

    if notif_type == "PARTIAL_EXIT":
        pnl_pct = notif.get("pnl_pct", 0)
        shares_pct = notif.get("shares_closed_pct", 50)
        pnl = notif.get("pnl", 0)

        # Show PnL with appropriate sign and formatting
        pnl_str = f"${pnl:+.2f}" if pnl != 0 else ""
        pnl_display = f" ({pnl_str})" if pnl_str else ""
        return (
            f"🟡 <b>PARTIAL EXIT</b> | {portfolio}\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"<b>[{market}] {symbol}</b> +{pnl_pct:.1f}%{pnl_display}\n"
            f"{shares_pct:.0f}% cerrado | Stop → BE\n"
            f"Runner activo"
        )

    if notif_type == "MANUAL_CLOSE":
        pnl = notif.get("pnl", 0)
        return f"<b>MANUAL CLOSE</b> | {portfolio}\n<b>[{market}] {symbol}</b> ${pnl:+.2f}"

    if notif_type == "WARNING":
        message = notif.get("message", "")
        sym_part = f" <b>{symbol}</b>" if symbol else ""
        return f"⚠️ <b>WARNING</b> | {portfolio}{sym_part}\n{message}"

    if notif_type == "SYSTEM":
        message = notif.get("message", "")
        return f"<b>{portfolio}</b>\n{message}"

    message = notif.get("message", "")
    msg_part = f"\n{message}" if message else ""
    sym_part = f" {symbol}" if symbol else ""
    return f"[{notif_type}] {portfolio}:{sym_part}{msg_part}"


def get_daily_summary_data(state_file: Path) -> dict[str, Any] | None:
    """
    Get data for daily summary from state file.

    Returns:
        Dict with summary data for each portfolio, or None if state unavailable.
    """
    try:
        if not state_file.exists():
            return None

        state = safe_read_json(str(state_file), default=None)
        if state is None:
            return None

        summary = {}

        # V4 nests portfolios under "portfolios" key; V3 had them at top level
        portfolios = state.get("portfolios", state)

        # 5 portfolios (AGGRESSIVE and REDDIT eliminated 2026-01-22, MAX added 2026-01-27)
        all_portfolios = ["conservative", "hybrid", "smart", "carver", "max"]

        for portfolio_key in all_portfolios:
            portfolio_data = portfolios.get(portfolio_key, {})
            if not portfolio_data:
                continue  # Skip if portfolio doesn't exist in state

            trades = portfolio_data.get("trades_history", [])

            # Calculate today's trades
            today = datetime.now(tz=UTC).date()
            today_trades = []
            for t in trades:
                try:
                    exit_time_str = t.get("exit_time", "")
                    if exit_time_str:
                        exit_time = datetime.fromisoformat(exit_time_str)
                        if exit_time.date() == today:
                            today_trades.append(t)
                except (ValueError, AttributeError):
                    continue

            # Calculate stats
            today_pnl = sum(t.get("pnl", 0) for t in today_trades)
            wins = sum(1 for t in today_trades if t.get("pnl", 0) >= 0)  # Breakeven = win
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


def format_daily_summary(summary: dict[str, Any]) -> str:
    """
    Format daily summary for Telegram in tabular format.

    Args:
        summary: Dict from get_daily_summary_data()

    Returns:
        Formatted HTML message.
    """
    # Get today's date for header
    today_str = datetime.now(tz=UTC).strftime("%d/%m/%Y")
    msg = f"<b>📅 RESUMEN {today_str}</b>\n"
    msg += "━" * 32 + "\n\n"
    msg += "<pre>"
    msg += "Portfolio   P&L Hoy  Trades  WR\n"
    msg += "─" * 32 + "\n"

    # 5 portfolios (AGGRESSIVE and REDDIT eliminated 2026-01-22, MAX added 2026-01-27)
    portfolios = ["conservative", "hybrid", "smart", "carver", "max"]
    short_names = {
        "conservative": "CON",
        "hybrid": "HYBRID",
        "smart": "SMART",
        "carver": "CARVER",
        "max": "MAX",
    }

    leader = None
    leader_pnl = float("-inf")

    for pf_key in portfolios:
        pf = summary.get(pf_key, {})
        if not pf:
            continue  # Skip if portfolio not in summary

        today_pnl = pf.get("today_pnl", 0)
        wins = pf.get("wins", 0)
        losses = pf.get("losses", 0)
        total_trades = wins + losses

        # Track leader
        if today_pnl > leader_pnl:
            leader_pnl = today_pnl
            leader = short_names[pf_key]

        # Calculate win rate
        wr = (wins / total_trades * 100) if total_trades > 0 else 0

        # Trend indicator
        trend = "📈" if today_pnl > 0 else "📉" if today_pnl < 0 else "➡️"

        # Tabular row
        name = short_names[pf_key]
        trades_str = f"{total_trades}/{wins}W"
        msg += f"{name:9} {today_pnl:>+8.2f}  {trades_str:>6}  {wr:3.0f}% {trend}\n"

    msg += "</pre>\n"

    # Add leader with medal emoji
    if leader:
        emoji = "🏆" if leader_pnl > 0 else "📊"
        msg += f"\n{emoji} Mejor: <b>{leader}</b> ({leader_pnl:+.2f})"

    return msg
