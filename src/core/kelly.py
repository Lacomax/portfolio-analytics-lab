"""
Half-Kelly Fraction Calculation.

Extracted from paper_trader_v3.py:3230-3277. Implements the Kelly criterion
for optimal position sizing with safety margin (Half-Kelly).

Pure function: no I/O, no logging. All parameters passed in.

Kelly Formula:
    f* = (p * b - q) / b
    where p = win_rate, q = 1-p, b = avg_win/avg_loss

We use HALF-Kelly for safety (reduces variance significantly while
only reducing geometric growth rate slightly).
"""

from __future__ import annotations


def calculate_kelly_fraction(
    trades_pnl: list[float],
    min_trades: int = 20,
    default_fraction: float = 0.02,
    max_fraction: float = 0.10,
    max_payoff_ratio: float = 20.0,
) -> float:
    """Calculate Half-Kelly fraction from a list of trade P&L values.

    Args:
        trades_pnl: List of P&L values (positive = win, negative = loss)
        min_trades: Minimum trades required for Kelly calc (use default below this)
        default_fraction: Default fraction if not enough data
        max_fraction: Maximum allowed fraction (cap)
        max_payoff_ratio: Cap on win/loss ratio to prevent extreme values

    Returns:
        Half-Kelly fraction, clamped between default_fraction and max_fraction
    """
    if len(trades_pnl) < min_trades:
        return default_fraction

    # F015: exclude breakeven trades (pnl == 0) from both buckets. Treating
    # zero-pnl as a loss under-estimates win_rate by a few percentage points
    # when the strategy has many scratch trades, and matches the Phase 3
    # F021 decision to exclude breakevens uniformly from alpha_decay
    # Sharpe / win_rate / profit_factor.
    wins = [p for p in trades_pnl if p > 0]
    losses = [p for p in trades_pnl if p < 0]

    if not wins or not losses:
        return default_fraction

    win_rate = len(wins) / len(trades_pnl)
    avg_win = sum(wins) / len(wins)
    avg_loss = abs(sum(losses) / len(losses))

    if avg_loss <= 0:
        return default_fraction

    # Payoff ratio (b)
    b = avg_win / avg_loss

    if b <= 0:
        return default_fraction

    # Clamp to prevent extreme Kelly from tiny avg_loss
    b = min(b, max_payoff_ratio)

    # Kelly formula: f* = (p*b - q) / b
    q = 1 - win_rate
    kelly = (win_rate * b - q) / b

    # Half-Kelly for safety
    half_kelly = kelly / 2

    # Clamp to [default_fraction, max_fraction]
    return max(default_fraction, min(max_fraction, half_kelly))


def calculate_kelly_from_trades(
    trades: list[dict[str, float] | object],
    min_trades: int = 20,
    default_fraction: float = 0.02,
    max_fraction: float = 0.10,
) -> float:
    """Convenience wrapper that extracts P&L from Trade objects.

    Works with both src.core.types.Trade objects (have .pnl attribute)
    and plain dicts with 'pnl' key.

    Args:
        trades: List of Trade objects or dicts with 'pnl'
        min_trades: Minimum trades for Kelly calc
        default_fraction: Default fraction
        max_fraction: Maximum fraction

    Returns:
        Half-Kelly fraction
    """
    pnl_list = []
    for t in trades:
        if hasattr(t, "pnl"):
            pnl_list.append(t.pnl)  # pyright: ignore[reportAttributeAccessIssue]
        elif isinstance(t, dict) and "pnl" in t:
            pnl_list.append(t["pnl"])

    return calculate_kelly_fraction(
        pnl_list,
        min_trades=min_trades,
        default_fraction=default_fraction,
        max_fraction=max_fraction,
    )
