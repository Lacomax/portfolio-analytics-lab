"""IB Live V4 — Telegram notification helpers.

Standalone functions that delegate to ``src.utils.notification_queue``.
Every call is wrapped in try/except so a notification failure **never**
crashes the trader.
"""

from __future__ import annotations

import logging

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

    # Fallback stubs so pyright doesn't report possibly unbound
    def add_notification(*_args, **_kwargs) -> bool:  # type: ignore[misc]  # noqa: E302
        return False

    def add_entry_notification(*_args, **_kwargs) -> bool:  # type: ignore[misc]  # noqa: E302
        return False

    def add_exit_notification(*_args, **_kwargs) -> bool:  # type: ignore[misc]  # noqa: E302
        return False

    def add_partial_exit_notification(*_args, **_kwargs) -> bool:  # type: ignore[misc]  # noqa: E302
        return False


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------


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
    side: str,
    shares: float,
    entry_price: float,
    stop_price: float,
    target_price: float,
    signal: dict,
    equity: float,
    *,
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
    side:
        ``"long"`` or ``"short"``.
    shares:
        Number of shares / contracts.
    entry_price:
        Fill price (USD).
    stop_price:
        Initial stop-loss price.
    target_price:
        Target price (0 if none).
    signal:
        Signal dict — ``score``, ``risk_reward``, ``entry_quality`` are read.
    equity:
        Current portfolio equity (informational, not used by queue).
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
            price=entry_price,
            shares=shares,
            direction=side,
            stop_loss=stop_price,
            target=target_price,
            score=signal.get("score", 0),
            risk_reward=signal.get("risk_reward", 0),
            quality=signal.get("entry_quality", ""),
            multiplier=multiplier,
            margin_cost=margin_cost,
        )
    except Exception:
        logger.debug("Notification error", exc_info=True)


def notify_exit(
    logger: logging.Logger,
    portfolio_name: str,
    symbol: str,
    shares: float,
    exit_price: float,
    pnl: float,
    hold_time: str,
    reason: str,
    equity: float,
    *,
    pnl_pct: float = 0.0,
    entry_price: float = 0.0,
    direction: str = "long",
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
    shares:
        Shares closed (informational, not used by queue).
    exit_price:
        Fill price (USD).
    pnl:
        Net P&L in dollars.
    hold_time:
        ISO timestamp string of the entry time (used for duration calc).
    reason:
        Exit reason code (e.g. ``"TRAILING_STOP"``).
    equity:
        Current portfolio equity (informational, not used by queue).
    pnl_pct:
        P&L as a percentage of position cost.
    entry_price:
        Original entry price.
    direction:
        ``"long"`` or ``"short"``.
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
            entry_time=hold_time,
        )
    except Exception:
        logger.debug("Notification error", exc_info=True)


def notify_partial_exit(
    logger: logging.Logger,
    portfolio_name: str,
    symbol: str,
    shares_sold: float,
    exit_price: float,
    pnl: float,
    remaining_shares: float,
    reason: str,
    *,
    pnl_pct: float = 0.0,
    shares_closed_pct: float = 50.0,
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
    shares_sold:
        Number of shares/contracts closed in this partial exit.
    exit_price:
        Fill price (informational, not used by queue).
    pnl:
        Net P&L in dollars for the closed portion.
    remaining_shares:
        Shares still held after this partial exit (informational).
    reason:
        Exit reason code (informational, not used by queue).
    pnl_pct:
        P&L as a percentage for the closed portion.
    shares_closed_pct:
        Percentage of the original position closed (default 50%).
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
