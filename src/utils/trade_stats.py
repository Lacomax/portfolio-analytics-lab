"""
Trade Statistics Utilities

Functions for calculating trade statistics with proper handling of partial exits.

The key insight: when a position has partial exits (e.g., SMART portfolio A1 rule),
the win/loss determination should be based on the COMBINED P&L of all trades for
that position, not individual trade records.

Example:
    - Partial exit: +$50 (is_partial=True, position_id="AAPL_2026-01-15")
    - Final exit: -$20 (is_partial=False, position_id="AAPL_2026-01-15")
    - Combined P&L: +$30 -> This is ONE WIN, not "1 win + 1 loss"

Usage:
    from src.utils.trade_stats import calc_closed_trades_stats

    trades = [{"pnl": 50, "position_id": "AAPL_1", "is_partial": True}, ...]
    stats = calc_closed_trades_stats(trades)
    print(f"Win rate: {stats['win_count']}/{stats['total_positions']}")
"""

from typing import Any, TypedDict


class TradeStatsResult(TypedDict):
    """Result of calc_closed_trades_stats."""

    # F026: Renamed from `realized_pnl` which claimed "NET, fees subtracted"
    # but summed Trade.pnl (GROSS, bug #27 pattern). Explicit `_gross` suffix
    # forces callers to consciously choose gross vs net and not rely on a
    # misleading docstring.
    realized_pnl_gross: float  # Sum of Trade.pnl (GROSS — fees NOT subtracted)
    win_count: int  # Number of winning positions
    loss_count: int  # Number of losing positions
    total_positions: int  # Total unique positions (win + loss + breakeven)
    avg_win: float  # Average winning P&L (0 if no wins)
    avg_loss: float  # Average losing P&L (0 if no losses, always negative)
    breakeven_count: int  # Number of positions with exactly 0 P&L


def calc_closed_trades_stats(trades: list[dict[str, Any]]) -> TradeStatsResult:
    """
    Calculate statistics for closed trades, properly combining partial exits.

    Trades for the same position (linked by position_id) are combined before
    determining if the position was a win or loss. This fixes the win rate
    inflation bug where a partial exit (+$50) followed by a stop loss (-$100)
    would incorrectly count as "1 win + 1 loss" instead of "1 loss (-$50 net)".

    Args:
        trades: List of trade dictionaries. Expected fields:
            - pnl (float): Trade P&L (required, NET after fees)
            - position_id (str, optional): Links trades from same position
            - is_partial (bool, optional): True if partial exit
            - symbol (str, optional): Used for fallback position_id
            - entry_time (str, optional): Used for fallback position_id

    Returns:
        TradeStatsResult with:
            - realized_pnl_gross: Sum of all trade P&L (GROSS — caller must subtract fees for net)
            - win_count: Positions with combined P&L > 0
            - loss_count: Positions with combined P&L < 0
            - total_positions: Total unique positions
            - avg_win: Average P&L of winning positions
            - avg_loss: Average P&L of losing positions
            - breakeven_count: Positions with combined P&L == 0

    Examples:
        # Single winning trade
        >>> calc_closed_trades_stats([{"pnl": 100, "position_id": "AAPL_1"}])
        {'realized_pnl_gross': 100.0, 'win_count': 1, 'loss_count': 0, ...}

        # Partial exit followed by final exit
        >>> trades = [
        ...     {"pnl": 50, "position_id": "AAPL_1", "is_partial": True},
        ...     {"pnl": -100, "position_id": "AAPL_1", "is_partial": False},
        ... ]
        >>> calc_closed_trades_stats(trades)
        {'realized_pnl_gross': -50.0, 'win_count': 0, 'loss_count': 1, ...}
    """
    realized_pnl_gross = 0.0

    # Group trades by position_id to combine partials
    position_pnls: dict[str, float] = {}

    for t in trades:
        pnl = t.get("pnl", 0)
        realized_pnl_gross += pnl

        # Use position_id if available, else generate fallback from symbol+entry_time
        pos_id = t.get("position_id", "")
        if not pos_id:
            # Fallback for old trades without position_id
            entry = t.get("entry_time", t.get("symbol", ""))
            pos_id = f"{t.get('symbol', '')}_{entry}"

        position_pnls[pos_id] = position_pnls.get(pos_id, 0) + pnl

    # Count wins/losses based on combined position P&L
    wins = [p for p in position_pnls.values() if p > 0]
    losses = [p for p in position_pnls.values() if p < 0]
    breakevens = [p for p in position_pnls.values() if p == 0]

    avg_win = sum(wins) / len(wins) if wins else 0.0
    avg_loss = sum(losses) / len(losses) if losses else 0.0

    return TradeStatsResult(
        realized_pnl_gross=realized_pnl_gross,
        win_count=len(wins),
        loss_count=len(losses),
        total_positions=len(position_pnls),
        avg_win=avg_win,
        avg_loss=avg_loss,
        breakeven_count=len(breakevens),
    )


def calc_win_rate(trades: list[dict[str, Any]]) -> float:
    """
    Calculate win rate as percentage, properly handling partial exits.

    Args:
        trades: List of trade dictionaries (same format as calc_closed_trades_stats)

    Returns:
        Win rate as percentage (0-100). Returns 0.0 if no trades.

    Examples:
        >>> calc_win_rate([{"pnl": 100}, {"pnl": -50}])
        50.0
    """
    stats = calc_closed_trades_stats(trades)
    total = stats["win_count"] + stats["loss_count"]
    if total == 0:
        return 0.0
    return (stats["win_count"] / total) * 100


def calc_sharpe_ratio(
    trades: list[dict[str, Any]],
    risk_free_rate: float = 0.05,
    trading_days: int = 250,
) -> float:
    """
    Calculate annualized Sharpe ratio from trade history using percentage returns.

    Uses the standard formula:
        excess_returns = pnl_pct - (risk_free_rate / trading_days)
        sharpe = mean(excess_returns) / std(excess_returns, ddof=1) * sqrt(trading_days)

    This is the canonical formula used by both Telegram and Dashboard.

    Args:
        trades: List of trade dicts. Each must have 'pnl_pct' field (percentage return,
                e.g. 3.5 for +3.5%). Falls back to 0 if missing.
        risk_free_rate: Annual risk-free rate (default 0.05 = 5%).
        trading_days: Trading days per year for annualization (default 250).

    Returns:
        Annualized Sharpe ratio. Returns 0.0 if fewer than 2 trades or zero std.

    Examples:
        >>> trades = [{"pnl_pct": 3.5}, {"pnl_pct": -2.0}, {"pnl_pct": 5.0}]
        >>> sharpe = calc_sharpe_ratio(trades)
        >>> isinstance(sharpe, float)
        True
    """
    if len(trades) < 2:
        return 0.0

    # Use percentage returns (pnl_pct is stored as e.g. 3.5 for +3.5%)
    returns = [t.get("pnl_pct", 0) / 100 for t in trades]

    mean_return = sum(returns) / len(returns)

    # Sample variance (ddof=1)
    variance = sum((r - mean_return) ** 2 for r in returns) / (len(returns) - 1)
    std_return = variance**0.5

    if std_return < 0.0001:
        return 0.0

    # Daily risk-free rate
    risk_free_daily = risk_free_rate / trading_days

    # Annualized Sharpe
    sharpe = (mean_return - risk_free_daily) / std_return * (trading_days**0.5)

    return float(round(sharpe, 2))


def calc_profit_factor(trades: list[dict[str, Any]]) -> float:
    """
    Calculate profit factor (gross profits / gross losses).

    Args:
        trades: List of trade dictionaries

    Returns:
        Profit factor. Returns float('inf') if no losses, 0.0 if no wins.

    Examples:
        >>> calc_profit_factor([{"pnl": 100}, {"pnl": -50}])
        2.0
    """
    stats = calc_closed_trades_stats(trades)

    total_wins = stats["avg_win"] * stats["win_count"] if stats["win_count"] > 0 else 0
    total_losses = abs(stats["avg_loss"] * stats["loss_count"]) if stats["loss_count"] > 0 else 0

    if total_losses == 0:
        return float("inf") if total_wins > 0 else 0.0
    return total_wins / total_losses
