"""IB Live V4 — Telegram notification helpers.

Standalone functions that delegate to ``src.utils.notification_queue``.
Every call is wrapped in try/except so a notification failure **never**
crashes the trader.
"""

from __future__ import annotations

import logging
import time as _time
from typing import Any

# ── Telegram Notifications (optional — never crash trader) ───────────────────
try:
    from src.utils.notification_queue import (
        add_entry_notification,
        add_exit_notification,
        add_notification,
        add_partial_exit_notification,
    )

    _NOTIFICATIONS_AVAILABLE = True
except ImportError:
    _NOTIFICATIONS_AVAILABLE = False

    # Stub: matches real signature loosely to avoid crashes when telegram unavailable
    def add_notification(*_args: Any, **_kwargs: Any) -> bool:  # type: ignore[misc]  # noqa: E302
        return False

    def add_entry_notification(*_args: Any, **_kwargs: Any) -> bool:  # type: ignore[misc]  # noqa: E302
        return False

    def add_exit_notification(*_args: Any, **_kwargs: Any) -> bool:  # type: ignore[misc]  # noqa: E302
        return False

    def add_partial_exit_notification(*_args: Any, **_kwargs: Any) -> bool:  # type: ignore[misc]  # noqa: E302
        return False


# ---------------------------------------------------------------------------
# IB error notification rate-limiting
# ---------------------------------------------------------------------------
_ib_error_last_sent: dict[str, float] = {}
_IB_ERROR_COOLDOWN = 120.0  # seconds between repeat notifications of same category


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------


def notify_ib_error(
    logger: logging.Logger,
    portfolio_name: str,
    category: str,
    message: str,
    *,
    cooldown: float = _IB_ERROR_COOLDOWN,
) -> None:
    """Send IB error notification with rate-limiting.

    Throttles repeat notifications of the same *category* to avoid
    spamming Telegram during sustained IB disconnections (where every
    order fails with "Not connected" in rapid succession).

    Categories: ``DISCONNECTED``, ``RECONNECTED``, ``ENTRY_FAILED``,
    ``EXIT_FAILED``, ``PARTIAL_EXIT_FAILED``, ``ROLL_FAILED``.
    """
    now = _time.time()
    last = _ib_error_last_sent.get(category, 0.0)
    if now - last < cooldown:
        logger.debug("Suppressed IB error notification (cooldown): %s", message)
        return
    _ib_error_last_sent[category] = now
    notify(logger, portfolio_name, message, notif_type="IB_ERROR")


def notify(
    logger: logging.Logger,
    portfolio_name: str,
    message: str,
    notif_type: str = "SYSTEM",
    symbol: str = "",
) -> None:
    """Send a system-level notification to Telegram via the file queue.

    Wraps in try/except so a notification failure never crashes the trader.
    For trade entry/exit, use the typed helpers instead.
    """
    if not _NOTIFICATIONS_AVAILABLE:
        return
    try:
        add_notification(
            {
                "type": notif_type,
                "portfolio": f"IB_{portfolio_name}",
                "symbol": symbol,
                "message": message,
            }
        )
    except Exception:
        logger.debug("Notification error", exc_info=True)


def notify_entry(
    logger: logging.Logger,
    portfolio_name: str,
    symbol: str,
    *,
    price: float = 0.0,
    shares: float = 0.0,
    direction: str = "long",
    stop_loss: float = 0.0,
    target: float = 0.0,
    score: float = 0,
    risk_reward: float = 0,
    quality: str = "",
    multiplier: float = 1.0,
    margin_cost: float = 0.0,
) -> None:
    """Send trade entry notification to Telegram.

    Parameters
    ----------
    logger:
        Logger instance for debug output on failure.
    portfolio_name:
        E.g. ``"CARVER"`` — will be prefixed with ``IB_``.
    symbol:
        Instrument symbol.
    price:
        Fill price (USD).
    shares:
        Number of shares / contracts.
    direction:
        ``"long"`` or ``"short"``.
    stop_loss:
        Initial stop-loss price.
    target:
        Target price (0 if none).
    score:
        Signal score.
    risk_reward:
        Signal risk/reward ratio.
    quality:
        Signal quality string (e.g. ``"EXCELLENT"``).
    multiplier:
        Contract multiplier for futures/forex (default 1.0).
    margin_cost:
        Per-unit margin for CFDs/futures (0 = notional sizing).
    """
    if not _NOTIFICATIONS_AVAILABLE:
        return
    try:
        add_entry_notification(
            portfolio=f"IB_{portfolio_name}",
            symbol=symbol,
            price=price,
            shares=shares,
            direction=direction,
            stop_loss=stop_loss,
            target=target,
            score=score,
            risk_reward=risk_reward,
            quality=quality,
            multiplier=multiplier,
            margin_cost=margin_cost,
        )
    except Exception:
        logger.debug("Notification error", exc_info=True)


def notify_exit(
    logger: logging.Logger,
    portfolio_name: str,
    symbol: str,
    *,
    exit_price: float = 0.0,
    pnl: float = 0.0,
    entry_time: str = "",
    reason: str = "",
    pnl_pct: float = 0.0,
    entry_price: float = 0.0,
    direction: str = "long",
    shares: float = 0.0,
    equity: float = 0.0,
) -> None:
    """Send trade exit notification to Telegram.

    Parameters
    ----------
    logger:
        Logger instance for debug output on failure.
    portfolio_name:
        E.g. ``"CARVER"`` — will be prefixed with ``IB_``.
    symbol:
        Instrument symbol.
    exit_price:
        Fill price (USD).
    pnl:
        Net P&L in dollars.
    entry_time:
        ISO timestamp string of the entry time (used for duration calc).
    reason:
        Exit reason code (e.g. ``"TRAILING_STOP"``).
    pnl_pct:
        P&L as a percentage of position cost.
    entry_price:
        Original entry price.
    direction:
        ``"long"`` or ``"short"``.
    shares:
        Shares closed (informational, not used by queue).
    equity:
        Current portfolio equity (informational, not used by queue).
    """
    if not _NOTIFICATIONS_AVAILABLE:
        return
    try:
        add_exit_notification(
            portfolio=f"IB_{portfolio_name}",
            symbol=symbol,
            pnl=pnl,
            pnl_pct=pnl_pct,
            reason=reason,
            entry_price=entry_price,
            exit_price=exit_price,
            direction=direction,
            entry_time=entry_time,
        )
    except Exception:
        logger.debug("Notification error", exc_info=True)


def notify_partial_exit(
    logger: logging.Logger,
    portfolio_name: str,
    symbol: str,
    *,
    pnl: float = 0.0,
    pnl_pct: float = 0.0,
    shares_closed_pct: float = 50.0,
    shares_sold: float = 0.0,
    exit_price: float = 0.0,
    remaining_shares: float = 0.0,
    reason: str = "",
) -> None:
    """Send partial exit notification to Telegram.

    Parameters
    ----------
    logger:
        Logger instance for debug output on failure.
    portfolio_name:
        E.g. ``"CARVER"`` — will be prefixed with ``IB_``.
    symbol:
        Instrument symbol.
    pnl:
        Net P&L in dollars for the closed portion.
    pnl_pct:
        P&L as a percentage for the closed portion.
    shares_closed_pct:
        Percentage of the original position closed (default 50%).
    shares_sold:
        Number of shares/contracts closed (informational, not used by queue).
    exit_price:
        Fill price (informational, not used by queue).
    remaining_shares:
        Shares still held after this partial exit (informational).
    reason:
        Exit reason code (informational, not used by queue).
    """
    if not _NOTIFICATIONS_AVAILABLE:
        return
    try:
        add_partial_exit_notification(
            portfolio=f"IB_{portfolio_name}",
            symbol=symbol,
            pnl_pct=pnl_pct,
            shares_closed_pct=shares_closed_pct,
            pnl=pnl,
        )
    except Exception:
        logger.debug("Notification error", exc_info=True)
