#!/usr/bin/env python3
"""
Alpha Decay Detection Module
=============================
Monitors strategy performance degradation over time.

Key Metrics:
- Rolling 30-day Sharpe ratio
- Rolling 30-day win rate
- Rolling 30-day profit factor
- Comparison vs 6-month baseline

Alert if:
- 30-day Sharpe < 70% of 6-month Sharpe
- 30-day WR drops > 15 percentage points
- 30-day PF < 1.0 (losing strategy)

Based on Reddit research: Strategies degrade 5-10% annually.
Early detection allows rebalancing before major losses.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np


@dataclass
class AlphaDecayMetrics:
    """Alpha decay detection metrics."""

    sharpe_30d: float
    sharpe_6m: float
    sharpe_ratio: float  # 30d / 6m (should be >= 0.7)

    win_rate_30d: float
    win_rate_6m: float
    wr_delta: float  # Difference in percentage points

    profit_factor_30d: float
    profit_factor_6m: float

    is_degrading: bool
    alert_level: str  # 'OK', 'WARNING', 'CRITICAL'
    message: str


def calculate_sharpe(
    trades: list[dict[str, Any]], risk_free_rate: float = 0.05, is_crypto: bool = False
) -> float:
    """
    Calculate Sharpe ratio from trade list.

    Args:
        trades: List of trades with 'pnl_pct' field
        risk_free_rate: Annual risk-free rate (default 5%)
        is_crypto: If True, annualize with 365 days instead of 250

    Returns:
        Sharpe ratio (annualized)
    """
    if not trades:
        return 0.0

    # F021: Exclude breakevens (abs(pnl) <= $1) for consistency with
    # calculate_win_rate and calculate_profit_factor. Keeping them inflated
    # std (zero-return dilution) vs WR/PF which excluded them -- Sharpe
    # looked artificially low for strategies with many scratch trades.
    returns = [t.get("pnl_pct", 0) / 100 for t in trades if abs(t.get("pnl", 0)) > 1]

    if len(returns) < 2:
        return 0.0

    mean_return = np.mean(returns)
    std_return = np.std(returns, ddof=1)

    if std_return == 0:
        return 0.0

    # Annualize: 365 for crypto (24/7 market), 250 for stocks
    trading_days = 365 if is_crypto else 250
    sharpe = (mean_return - (risk_free_rate / trading_days)) / std_return
    sharpe_annualized = sharpe * np.sqrt(trading_days)

    return float(sharpe_annualized)


def calculate_win_rate(trades: list[dict[str, Any]]) -> float:
    """Calculate win rate from trades.

    FIX (2026-02-02): Use > 1 threshold to exclude breakevens (±$1).
    Win rate = wins / (wins + losses), excludes breakeven trades.
    """
    if not trades:
        return 0.0

    # Breakevens: -$1 to +$1 (scratch trades)
    wins = sum(1 for t in trades if t.get("pnl", 0) > 1)
    losses = sum(1 for t in trades if t.get("pnl", 0) < -1)
    decisive_trades = wins + losses

    return (wins / decisive_trades * 100) if decisive_trades > 0 else 0.0


def calculate_profit_factor(trades: list[dict[str, Any]]) -> float:
    """Calculate profit factor from trades.

    FIX (2026-02-02): Use > 1 threshold to exclude breakevens.
    """
    if not trades:
        return 0.0

    # Only count real wins/losses (exclude breakevens ±$1)
    gross_profit = sum(t.get("pnl", 0) for t in trades if t.get("pnl", 0) > 1)
    gross_loss = abs(sum(t.get("pnl", 0) for t in trades if t.get("pnl", 0) < -1))

    # F039: Return a sentinel (999.99) instead of float('inf') when there
    # are no losses. inf renders as 'inf' in format strings and breaks
    # json.dumps unless allow_nan=True — the dashboard API has bitten us
    # with NaN before (bug #11 pattern). 999.99 clearly signals "no losses"
    # without breaking downstream numeric consumers.
    if gross_loss == 0:
        return 999.99 if gross_profit > 0 else 0.0

    return float(gross_profit / gross_loss)


def filter_trades_by_days(trades: list[dict[str, Any]], days: int) -> list[dict[str, Any]]:
    """Filter trades to last N days."""
    if not trades:
        return []

    cutoff = datetime.now(tz=UTC) - timedelta(days=days)

    filtered = []
    for t in trades:
        exit_time = t.get("exit_time")
        if exit_time:
            try:
                if isinstance(exit_time, str):
                    exit_dt = datetime.fromisoformat(exit_time)
                else:
                    exit_dt = exit_time

                # Ensure tz-aware for comparison with UTC cutoff
                if hasattr(exit_dt, "tzinfo") and exit_dt.tzinfo is None:
                    exit_dt = exit_dt.replace(tzinfo=UTC)

                if exit_dt >= cutoff:
                    filtered.append(t)
            except (ValueError, TypeError):
                continue

    return filtered


def detect_alpha_decay(
    trades: list[dict[str, Any]],
    min_trades_30d: int = 10,
    min_trades_6m: int = 30,
    sharpe_threshold: float = 0.7,
    wr_drop_threshold: float = 15.0,
) -> AlphaDecayMetrics:
    """
    Detect if strategy alpha is degrading.

    Args:
        trades: List of all trades (with 'exit_time', 'pnl', 'pnl_pct')
        min_trades_30d: Minimum trades in 30d for valid comparison
        min_trades_6m: Minimum trades in 6m for valid comparison
        sharpe_threshold: Alert if sharpe_30d / sharpe_6m < this (default 0.7)
        wr_drop_threshold: Alert if WR drops by this many percentage points

    Returns:
        AlphaDecayMetrics with degradation analysis
    """
    # Filter trades by timeframe
    trades_30d = filter_trades_by_days(trades, 30)
    trades_6m = filter_trades_by_days(trades, 180)

    # Calculate 30-day metrics
    sharpe_30d = calculate_sharpe(trades_30d) if len(trades_30d) >= min_trades_30d else 0.0
    wr_30d = calculate_win_rate(trades_30d) if trades_30d else 0.0
    pf_30d = calculate_profit_factor(trades_30d) if trades_30d else 0.0

    # Calculate 6-month metrics
    sharpe_6m = calculate_sharpe(trades_6m) if len(trades_6m) >= min_trades_6m else 0.0
    wr_6m = calculate_win_rate(trades_6m) if trades_6m else 0.0
    pf_6m = calculate_profit_factor(trades_6m) if trades_6m else 0.0

    # Check degradation
    is_degrading = False
    alert_level = "OK"
    messages = []

    # Insufficient data check
    if len(trades_30d) < min_trades_30d:
        return AlphaDecayMetrics(
            sharpe_30d=sharpe_30d,
            sharpe_6m=sharpe_6m,
            sharpe_ratio=0.0,
            win_rate_30d=wr_30d,
            win_rate_6m=wr_6m,
            wr_delta=0.0,
            profit_factor_30d=pf_30d,
            profit_factor_6m=pf_6m,
            is_degrading=False,
            alert_level="INSUFFICIENT_DATA",
            message=f"Only {len(trades_30d)} trades in last 30d (need {min_trades_30d})",
        )

    if len(trades_6m) < min_trades_6m:
        return AlphaDecayMetrics(
            sharpe_30d=sharpe_30d,
            sharpe_6m=sharpe_6m,
            sharpe_ratio=0.0,
            win_rate_30d=wr_30d,
            win_rate_6m=wr_6m,
            wr_delta=0.0,
            profit_factor_30d=pf_30d,
            profit_factor_6m=pf_6m,
            is_degrading=False,
            alert_level="INSUFFICIENT_DATA",
            message=f"Only {len(trades_6m)} trades in last 6m (need {min_trades_6m})",
        )

    # Sharpe ratio comparison
    sharpe_ratio = sharpe_30d / sharpe_6m if sharpe_6m != 0 else 1.0
    if sharpe_ratio < sharpe_threshold and sharpe_6m > 0:
        is_degrading = True
        alert_level = "CRITICAL" if sharpe_ratio < 0.5 else "WARNING"
        messages.append(
            f"Sharpe degraded {(1 - sharpe_ratio) * 100:.1f}% (30d={sharpe_30d:.2f} vs 6m={sharpe_6m:.2f})"
        )

    # Win rate comparison
    wr_delta = wr_30d - wr_6m
    if wr_delta < -wr_drop_threshold:
        is_degrading = True
        if alert_level == "OK":
            alert_level = "WARNING"
        messages.append(
            f"Win rate dropped {abs(wr_delta):.1f}% (30d={wr_30d:.1f}% vs 6m={wr_6m:.1f}%)"
        )

    # Profit factor check
    if pf_30d < 1.0 and pf_6m >= 1.0:
        is_degrading = True
        alert_level = "CRITICAL"
        messages.append(f"Profit factor < 1.0 (30d={pf_30d:.2f} vs 6m={pf_6m:.2f})")

    message = " | ".join(messages) if messages else "Strategy performing normally"

    return AlphaDecayMetrics(
        sharpe_30d=sharpe_30d,
        sharpe_6m=sharpe_6m,
        sharpe_ratio=sharpe_ratio,
        win_rate_30d=wr_30d,
        win_rate_6m=wr_6m,
        wr_delta=wr_delta,
        profit_factor_30d=pf_30d,
        profit_factor_6m=pf_6m,
        is_degrading=is_degrading,
        alert_level=alert_level,
        message=message,
    )


def check_all_portfolios(state: dict[str, Any]) -> dict[str, AlphaDecayMetrics]:
    """
    Check alpha decay for all portfolios.

    Args:
        state: V3 state dict with all portfolio data

    Returns:
        Dict mapping portfolio name to AlphaDecayMetrics
    """
    results = {}

    # 5 active portfolios (AGGRESSIVE and REDDIT eliminated 2026-01-22)
    portfolios = ["conservative", "hybrid", "smart", "carver", "max"]

    for pf_name in portfolios:
        pf_data = state.get(pf_name, {})
        trades = pf_data.get("trades_history", [])

        metrics = detect_alpha_decay(trades)
        results[pf_name] = metrics

    return results


def format_decay_alert(portfolio: str, metrics: AlphaDecayMetrics) -> str:
    """Format alpha decay alert for Telegram."""
    emoji = {"OK": "✅", "WARNING": "⚠️", "CRITICAL": "🚨", "INSUFFICIENT_DATA": "ℹ️"}  # noqa: RUF001

    msg = f"{emoji.get(metrics.alert_level, '?')} <b>{portfolio.upper()}</b>\n"

    if metrics.alert_level == "INSUFFICIENT_DATA":
        msg += f"<code>{metrics.message}</code>"
        return msg

    msg += "<pre>"
    msg += f"Sharpe:  {metrics.sharpe_30d:>5.2f} (30d) vs {metrics.sharpe_6m:>5.2f} (6m)\n"
    msg += f"Win Rate: {metrics.win_rate_30d:>4.1f}% (30d) vs {metrics.win_rate_6m:>4.1f}% (6m)\n"
    msg += f"PF:      {metrics.profit_factor_30d:>5.2f} (30d) vs {metrics.profit_factor_6m:>5.2f} (6m)\n"
    msg += "</pre>"

    if metrics.is_degrading:
        msg += f"\n<b>⚠️ DEGRADATION DETECTED</b>\n<code>{metrics.message}</code>"

    return msg
