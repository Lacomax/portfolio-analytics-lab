"""
Value at Risk (VaR) and Conditional VaR (CVaR) Calculator
=========================================================
Implements historical VaR and CVaR (Expected Shortfall) for portfolio
risk measurement. Used by dynamic circuit breakers to adapt thresholds
to current market volatility.

Usage:
    from src.risk.var_calculator import calculate_historical_var, calculate_cvar

    returns = [0.01, -0.02, 0.005, -0.03, ...]  # daily portfolio returns
    var_95 = calculate_historical_var(returns, confidence=0.95)
    cvar_95 = calculate_cvar(returns, confidence=0.95)
"""

from __future__ import annotations

import math
from typing import Any


def calculate_historical_var(
    returns: list[float],
    confidence: float = 0.95,
) -> float:
    """Calculate Historical Value at Risk.

    VaR answers: "What is the maximum loss at X% confidence over 1 period?"
    Uses historical simulation (non-parametric) -- no distribution assumptions.

    Args:
        returns: List of period returns (e.g. daily P&L percentages).
            Positive = gain, negative = loss.
        confidence: Confidence level (0.90, 0.95, 0.99). Default 0.95.

    Returns:
        VaR as a positive percentage. E.g. 2.5 means "95% confident
        the portfolio won't lose more than 2.5% in one period."
        Returns 0.0 if insufficient data.
    """
    if not returns or len(returns) < 10:
        return 0.0

    if not (0 < confidence < 1):
        raise ValueError(f"Confidence must be between 0 and 1, got {confidence}")

    sorted_returns = sorted(returns)
    # VaR is at the (1 - confidence) percentile
    index = math.floor((1 - confidence) * len(sorted_returns))
    index = max(0, min(index, len(sorted_returns) - 1))

    # Return as positive number (loss magnitude).
    # Use max(0, -x) instead of abs(x) so that a non-negative tail value
    # (gain or zero) correctly reports VaR=0.0 rather than a spurious positive
    # value.  abs() violates monotonicity: a higher confidence level can land on
    # a smaller index whose value is 0.0, yielding VaR(c_hi)=0 < VaR(c_lo)=0.125.
    return round(max(0.0, -sorted_returns[index]), 4)


def calculate_cvar(
    returns: list[float],
    confidence: float = 0.95,
) -> float:
    """Calculate Conditional VaR (Expected Shortfall / CVaR).

    CVaR answers: "Given that losses exceed VaR, what is the average loss?"
    CVaR is always >= VaR and is a coherent risk measure (unlike VaR).

    Args:
        returns: List of period returns.
        confidence: Confidence level (default 0.95).

    Returns:
        CVaR as a positive percentage. E.g. 3.8 means "when losses exceed
        VaR, the average loss is 3.8%."
        Returns 0.0 if insufficient data.
    """
    if not returns or len(returns) < 10:
        return 0.0

    if not (0 < confidence < 1):
        raise ValueError(f"Confidence must be between 0 and 1, got {confidence}")

    sorted_returns = sorted(returns)
    cutoff_index = math.floor((1 - confidence) * len(sorted_returns))
    cutoff_index = max(1, cutoff_index)  # At least 1 observation

    # Average of all returns in the tail (worst losses)
    tail = sorted_returns[:cutoff_index]
    if not tail:
        return 0.0

    avg_tail = sum(tail) / len(tail)
    # Same sign convention as calculate_historical_var: max(0, -x) so a
    # non-negative average tail doesn't produce a spurious positive CVaR.
    return round(max(0.0, -avg_tail), 4)


def calculate_portfolio_var(
    positions: list[dict[str, Any]],
    returns_data: dict[str, list[float]],
    confidence: float = 0.95,
    equity: float = 10000.0,
) -> float:
    """Calculate portfolio VaR using position-weighted returns.

    Simplified approach: weight each symbol's returns by its portfolio allocation,
    then calculate VaR on the weighted sum.

    Args:
        positions: List of position dicts with 'symbol', 'entry_price', 'shares'.
        returns_data: Dict of symbol -> list of daily returns.
        confidence: Confidence level.
        equity: Total portfolio equity.

    Returns:
        Portfolio VaR as positive percentage.
    """
    if not positions or not returns_data or equity <= 0:
        return 0.0

    # Calculate weights
    weights: dict[str, float] = {}
    for pos in positions:
        symbol = pos.get("symbol", "")
        entry_price = pos.get("entry_price", 0)
        shares = pos.get("shares", 0)
        # F024: derivative notional is entry_price * shares * multiplier
        # (ES with mult=50 at $5K: 1 * $5K * 50 = $250K, not $5K). Without
        # the multiplier, futures / forex / CFD positions enter the VaR
        # weight formula at ~1/multiplier of their real exposure, causing
        # portfolio VaR to understate real risk. Stocks/crypto use
        # multiplier=1 so the change is a no-op for them.
        multiplier = pos.get("multiplier", 1.0) or 1.0
        if entry_price > 0 and shares > 0:
            weights[symbol] = (entry_price * shares * multiplier) / equity

    if not weights:
        return 0.0

    # Find minimum common length across all held symbols that have return data
    lengths = [len(returns_data.get(sym, [])) for sym in weights if sym in returns_data]
    if not lengths:
        return 0.0
    min_len = min(lengths)
    if min_len < 10:
        return 0.0

    # Calculate portfolio returns
    portfolio_returns = []
    for i in range(min_len):
        period_return = 0.0
        for sym, weight in weights.items():
            sym_returns = returns_data.get(sym, [])
            if i < len(sym_returns):
                period_return += weight * sym_returns[i]
        portfolio_returns.append(period_return)

    return calculate_historical_var(portfolio_returns, confidence)


def calculate_dynamic_threshold(
    returns: list[float],
    static_threshold: float,
    confidence: float = 0.95,
    var_multiplier: float = 2.0,
) -> tuple[float, str]:
    """Calculate dynamic circuit breaker threshold using VaR.

    Dynamic threshold = min(static_threshold, var_multiplier * daily_VaR)
    The static threshold acts as a ceiling -- we never halt LESS
    aggressively than the static config value.

    In volatile markets VaR rises, so the dynamic threshold widens to match
    actual volatility (avoiding false triggers from normal market noise).

    Args:
        returns: Recent portfolio returns (e.g. rolling 60 days).
        static_threshold: Static threshold from config (e.g. 2.0 for -2%).
        confidence: VaR confidence level.
        var_multiplier: Multiplier for VaR to get threshold.

    Returns:
        Tuple of (threshold, mode) where mode is "static" or "dynamic".
    """
    var = calculate_historical_var(returns, confidence)

    if var <= 0:
        return static_threshold, "static"

    dynamic = round(var_multiplier * var, 2)

    # Use the WIDER threshold: in volatile markets, VaR-based threshold
    # prevents false circuit-breaker trips from normal volatility.
    if dynamic > static_threshold:
        return dynamic, "dynamic"
    return static_threshold, "static"
