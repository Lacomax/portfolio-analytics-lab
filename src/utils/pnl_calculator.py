"""
Unified P&L Calculator -- Single source of truth for all P&L calculations.

This module consolidates P&L calculation logic that was previously duplicated in:
- src/telegram/formatters.py (calc_position_pnl)
- src/telegram/commands_basic.py (inline in format_positions)
- src/dashboard/data_loader.py (inline in get_portfolio_summary)
- src/utils/trade_stats.py (realized P&L summation)

All functions are PURE: no I/O, no network, no state, no logging.

Usage:
    from src.utils.pnl_calculator import calc_position_pnl, calc_portfolio_pnl
"""

from typing import Any


def calc_position_pnl(
    entry_price: float,
    current_price: float,
    shares: float,
    direction: str = "long",
    multiplier: float = 1.0,
) -> float:
    """Calculate gross unrealized P&L for a single position (no fees).

    Args:
        entry_price: Price at which the position was opened.
        current_price: Current market price.
        shares: Number of shares/coins held.
        direction: 'long' or 'short' (case-insensitive).
        multiplier: Contract multiplier (e.g. 5.0 for MES futures, 1.0 for stocks).

    Returns:
        Gross P&L in dollars (positive = profit, negative = loss).

    Examples:
        >>> calc_position_pnl(100.0, 110.0, 10, "long")
        100.0
        >>> calc_position_pnl(100.0, 90.0, 10, "short")
        100.0
    """
    if direction.lower() == "long":
        return (current_price - entry_price) * shares * multiplier
    else:
        return (entry_price - current_price) * shares * multiplier


def calc_position_pnl_from_dict(pos: dict[str, Any], live_price: float) -> float:
    """Calculate gross P&L for a position dict (convenience wrapper).

    Extracts entry_price, shares, and direction from a position dict,
    then delegates to calc_position_pnl(). This preserves the original
    interface used by formatters.py and telegram_daemon.py.

    Args:
        pos: Position dict with keys: entry_price, shares, direction.
        live_price: Current market price.

    Returns:
        Gross P&L in dollars.
    """
    entry = pos.get("entry_price", 0)
    shares = pos.get("shares", 0)
    direction = pos.get("direction", "long")
    multiplier = pos.get("multiplier", 1.0)
    return calc_position_pnl(
        entry_price=entry,
        current_price=live_price,
        shares=shares,
        direction=direction,
        multiplier=multiplier,
    )


def calc_position_pnl_net(
    entry_price: float,
    current_price: float,
    shares: float,
    direction: str = "long",
    entry_commission: float = 0.0,
    exit_commission_estimate: float = 0.0,
    multiplier: float = 1.0,
) -> float:
    """Calculate net unrealized P&L including fees.

    Args:
        entry_price: Price at which the position was opened.
        current_price: Current market price.
        shares: Number of shares/coins held.
        direction: 'long' or 'short' (case-insensitive).
        entry_commission: Commission paid at entry.
        exit_commission_estimate: Estimated commission for exit.

    Returns:
        Net P&L in dollars (gross P&L minus all fees).

    Examples:
        >>> calc_position_pnl_net(100.0, 110.0, 10, "long", 5.0, 5.0)
        90.0
    """
    gross = calc_position_pnl(
        entry_price=entry_price,
        current_price=current_price,
        shares=shares,
        direction=direction,
        multiplier=multiplier,
    )
    return gross - entry_commission - exit_commission_estimate


def calc_trade_pnl(
    entry_price: float,
    exit_price: float,
    shares: float,
    direction: str = "long",
    multiplier: float = 1.0,
) -> float:
    """Calculate gross realized P&L for a closed trade.

    Args:
        entry_price: Price at which the position was opened.
        exit_price: Price at which the position was closed.
        shares: Number of shares/coins traded.
        direction: 'long' or 'short' (case-insensitive).

    Returns:
        Gross realized P&L in dollars.

    Examples:
        >>> calc_trade_pnl(100.0, 120.0, 10, "long")
        200.0
        >>> calc_trade_pnl(100.0, 80.0, 10, "short")
        200.0
    """
    # Same formula as unrealized -- just using exit_price instead of current_price
    return calc_position_pnl(
        entry_price=entry_price,
        current_price=exit_price,
        shares=shares,
        direction=direction,
        multiplier=multiplier,
    )


def calc_portfolio_pnl(
    positions: list[dict[str, Any]],
    trades: list[dict[str, Any]],
    total_commissions: float = 0.0,
    initial_capital: float = 10000.0,
) -> dict[str, float]:
    """Calculate full portfolio P&L breakdown.

    Computes realized P&L from closed trades, unrealized P&L from open
    positions, and combines them with total commissions for the net result.

    Args:
        positions: List of open position dicts. Each must have:
            - entry_price (float)
            - current_price (float)
            - shares (float)
            - direction (str): 'long' or 'short'
        trades: List of closed trade dicts. Each must have:
            - pnl (float): GROSS P&L (price diff * shares * multiplier)
        total_commissions: Total commissions across all trades and positions.
            If 0, fees are estimated from position entry_commission fields.

    Returns:
        Dict with keys:
            - realized (float): Sum of closed trade P&L (NET)
            - unrealized (float): Sum of open position gross P&L
            - fees (float): Total commissions
            - total (float): realized + unrealized - fees
            - equity (float): 10000 + total (default initial capital)

    Note:
        The 'realized' field sums GROSS pnl from trades (before fees).
        The 'fees' field tracks total commissions separately.
        The 'total' field is: realized + unrealized - fees = combined NET P&L.
    """
    # Realized from closed trades (pnl is GROSS: price diff * shares * mult)
    realized = sum(t.get("pnl", 0) for t in trades)

    # Unrealized from open positions (GROSS - price diff only)
    unrealized = 0.0
    for pos in positions:
        entry = pos.get("entry_price", 0)
        current = pos.get("current_price", entry)
        shares = pos.get("shares", 0)
        direction = pos.get("direction", "long")
        multiplier = pos.get("multiplier", 1.0)
        unrealized += calc_position_pnl(
            entry_price=entry,
            current_price=current,
            shares=shares,
            direction=direction,
            multiplier=multiplier,
        )

    # If no explicit total_commissions, estimate from position entry fees
    if total_commissions == 0:
        open_entry_fees = sum(pos.get("entry_commission", 0) for pos in positions)
        open_exit_fees = open_entry_fees  # Estimate: same as entry
        total_commissions = open_entry_fees + open_exit_fees

    total = realized + unrealized - total_commissions
    equity = initial_capital + total

    return {
        "realized": realized,
        "unrealized": unrealized,
        "fees": total_commissions,
        "total": total,
        "equity": equity,
    }
