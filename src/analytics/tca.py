"""
Transaction Cost Analysis (TCA) Module
=======================================
Measures execution quality by comparing signal prices to actual fill prices.

Metrics:
- Arrival price slippage: (fill_price - signal_price) / signal_price
- Implementation shortfall: total cost of execution vs paper fill
- Slippage by symbol/portfolio/hour: identify patterns in execution quality

Usage:
    from src.analytics.tca import calculate_slippage, slippage_by_symbol
    trades = [...]  # list of Trade dicts or Trade objects
    avg_slip = calculate_slippage(trades)
"""

from __future__ import annotations

from datetime import datetime
from typing import Any


def _get_float(trade: object, field: str, default: float = 0.0) -> float:
    """Get a numeric field from a Trade object or dict, returning float."""
    if isinstance(trade, dict):
        val = trade.get(field, default)
    else:
        val = getattr(trade, field, default)
    if isinstance(val, (int, float)):
        return float(val)
    return default


def _get_str(trade: object, field: str, default: str = "") -> str:
    """Get a string field from a Trade object or dict, returning str."""
    if isinstance(trade, dict):
        val = trade.get(field, default)
    else:
        val = getattr(trade, field, default)
    if isinstance(val, str):
        return val
    return default


def _get_field(
    trade: object, field: str, default: float | str | None = None
) -> float | str | None:
    """Get field from Trade object or dict."""
    if isinstance(trade, dict):
        return trade.get(field, default)
    return getattr(trade, field, default)


def calculate_slippage(trades: list[object]) -> dict[str, Any]:
    """Calculate per-trade arrival price slippage.

    Slippage = (entry_price - signal_price) / signal_price * 100
    For longs: positive = paid more than signal (bad)
    For shorts: positive = entered lower than signal (bad for shorts = good price)

    Returns:
        Dict with avg_slippage_pct, median_slippage_pct, total_slippage_usd,
        num_trades_with_signal_price, trades (list of per-trade slippage dicts)
    """
    results: list[dict[str, Any]] = []
    total_slippage_usd = 0.0

    for trade in trades:
        signal_price = _get_float(trade, "signal_price")
        entry_price = _get_float(trade, "entry_price")
        shares = _get_float(trade, "shares")
        direction = _get_str(trade, "direction", "long")
        symbol = _get_str(trade, "symbol")

        if signal_price <= 0 or entry_price <= 0:
            continue

        # Slippage percentage (direction-aware)
        if direction == "long":
            slippage_pct = (entry_price - signal_price) / signal_price * 100
            slippage_usd = (entry_price - signal_price) * shares
        else:
            slippage_pct = (signal_price - entry_price) / signal_price * 100
            slippage_usd = (signal_price - entry_price) * shares

        total_slippage_usd += slippage_usd

        results.append(
            {
                "symbol": symbol,
                "direction": direction,
                "signal_price": signal_price,
                "entry_price": entry_price,
                "slippage_pct": round(slippage_pct, 4),
                "slippage_usd": round(slippage_usd, 2),
                "shares": shares,
            }
        )

    if not results:
        return {
            "avg_slippage_pct": 0.0,
            "median_slippage_pct": 0.0,
            "total_slippage_usd": 0.0,
            "num_trades_with_signal_price": 0,
            "trades": [],
        }

    slippages: list[float] = [float(r["slippage_pct"]) for r in results]
    slippages_sorted = sorted(slippages)
    n = len(slippages_sorted)
    median = (
        slippages_sorted[n // 2]
        if n % 2 == 1
        else (slippages_sorted[n // 2 - 1] + slippages_sorted[n // 2]) / 2
    )

    return {
        "avg_slippage_pct": round(sum(slippages) / len(slippages), 4),
        "median_slippage_pct": round(median, 4),
        "total_slippage_usd": round(total_slippage_usd, 2),
        "num_trades_with_signal_price": len(results),
        "trades": results,
    }


def slippage_by_symbol(trades: list[object]) -> dict[str, dict[str, Any]]:
    """Average slippage grouped by symbol.

    Returns dict of symbol -> {avg_slippage_pct, count, total_slippage_usd}
    """
    by_symbol: dict[str, list[dict[str, float]]] = {}

    for trade in trades:
        signal_price = _get_float(trade, "signal_price")
        entry_price = _get_float(trade, "entry_price")
        shares = _get_float(trade, "shares")
        direction = _get_str(trade, "direction", "long")
        symbol = _get_str(trade, "symbol")

        if signal_price <= 0 or entry_price <= 0:
            continue

        if direction == "long":
            slip_pct = (entry_price - signal_price) / signal_price * 100
            slip_usd = (entry_price - signal_price) * shares
        else:
            slip_pct = (signal_price - entry_price) / signal_price * 100
            slip_usd = (signal_price - entry_price) * shares

        by_symbol.setdefault(symbol, []).append({"pct": slip_pct, "usd": slip_usd})

    result: dict[str, dict[str, Any]] = {}
    for sym, slips in by_symbol.items():
        pcts = [s["pct"] for s in slips]
        usds = [s["usd"] for s in slips]
        result[sym] = {
            "avg_slippage_pct": round(sum(pcts) / len(pcts), 4),
            "count": len(slips),
            "total_slippage_usd": round(sum(usds), 2),
        }

    return dict(
        sorted(
            result.items(), key=lambda x: abs(x[1]["avg_slippage_pct"]), reverse=True
        )
    )


def slippage_by_portfolio(trades: list[object]) -> dict[str, dict[str, Any]]:
    """Average slippage grouped by portfolio.

    Returns dict of portfolio -> {avg_slippage_pct, count, total_slippage_usd}
    """
    by_portfolio: dict[str, list[dict[str, float]]] = {}

    for trade in trades:
        signal_price = _get_float(trade, "signal_price")
        entry_price = _get_float(trade, "entry_price")
        shares = _get_float(trade, "shares")
        direction = _get_str(trade, "direction", "long")
        portfolio = _get_str(trade, "portfolio", "unknown")

        if signal_price <= 0 or entry_price <= 0:
            continue

        if direction == "long":
            slip_pct = (entry_price - signal_price) / signal_price * 100
            slip_usd = (entry_price - signal_price) * shares
        else:
            slip_pct = (signal_price - entry_price) / signal_price * 100
            slip_usd = (signal_price - entry_price) * shares

        by_portfolio.setdefault(portfolio, []).append(
            {"pct": slip_pct, "usd": slip_usd}
        )

    result: dict[str, dict[str, Any]] = {}
    for pf, slips in by_portfolio.items():
        pcts = [s["pct"] for s in slips]
        usds = [s["usd"] for s in slips]
        result[pf] = {
            "avg_slippage_pct": round(sum(pcts) / len(pcts), 4),
            "count": len(slips),
            "total_slippage_usd": round(sum(usds), 2),
        }

    return result


def slippage_by_hour(trades: list[object]) -> dict[int, dict[str, Any]]:
    """Average slippage grouped by hour-of-day (0-23).

    Helps identify bad execution windows (e.g. market open/close).

    Returns dict of hour -> {avg_slippage_pct, count}
    """
    by_hour: dict[int, list[float]] = {}

    for trade in trades:
        signal_price = _get_float(trade, "signal_price")
        entry_price = _get_float(trade, "entry_price")
        direction = _get_str(trade, "direction", "long")
        entry_time = _get_field(trade, "entry_time")

        if signal_price <= 0 or entry_price <= 0:
            continue

        # Parse entry_time
        hour: int | None = None
        if isinstance(entry_time, datetime):
            hour = entry_time.hour
        elif isinstance(entry_time, str) and entry_time:
            try:
                dt = datetime.fromisoformat(entry_time.replace("Z", "+00:00"))
                hour = dt.hour
            except (ValueError, TypeError):
                continue

        if hour is None:
            continue

        if direction == "long":
            slip_pct = (entry_price - signal_price) / signal_price * 100
        else:
            slip_pct = (signal_price - entry_price) / signal_price * 100

        by_hour.setdefault(hour, []).append(slip_pct)

    result: dict[int, dict[str, Any]] = {}
    for h in sorted(by_hour.keys()):
        pcts = by_hour[h]
        result[h] = {
            "avg_slippage_pct": round(sum(pcts) / len(pcts), 4),
            "count": len(pcts),
        }

    return result


def implementation_shortfall(trades: list[object]) -> float:
    """Calculate total implementation shortfall in USD.

    Implementation shortfall = sum of (actual fill price - signal price) * shares
    across all trades. Positive = total cost of poor execution.
    """
    total = 0.0
    for trade in trades:
        signal_price = _get_float(trade, "signal_price")
        entry_price = _get_float(trade, "entry_price")
        shares = _get_float(trade, "shares")
        direction = _get_str(trade, "direction", "long")

        if signal_price <= 0 or entry_price <= 0:
            continue

        if direction == "long":
            total += (entry_price - signal_price) * shares
        else:
            total += (signal_price - entry_price) * shares

    return round(total, 2)
