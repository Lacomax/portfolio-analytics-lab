"""
Data loading utilities for the dashboard.
Handles reading portfolio state, signals, and trade history.

FIX (2026-02-01): Added file locking to prevent reading partial/corrupted data
during concurrent writes from paper_trader_v3.py
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from src.utils.file_io import safe_file_lock, safe_read_json
from src.utils.pnl_calculator import calc_position_pnl as _calc_pos_pnl
from src.utils.trade_stats import (
    calc_closed_trades_stats,
    calc_profit_factor,
    calc_sharpe_ratio,
    calc_win_rate,
)

# Canonical short names matching Telegram display
PORTFOLIO_SHORT_NAMES = {
    "conservative": "CON",
    "hybrid": "HYB",
    "smart": "SMT",
    "carver": "CVR",
    "max": "MAX",
}


def _calc_trade_duration_hours(trade: dict) -> float:
    """Compute trade duration in hours from entry_time and exit_time strings."""
    entry_str = trade.get("entry_time", "")
    exit_str = trade.get("exit_time", "")
    if not entry_str or not exit_str:
        return 0.0
    try:
        fmt = "%Y-%m-%d %H:%M"
        entry_dt = datetime.strptime(str(entry_str)[:16], fmt)
        exit_dt = datetime.strptime(str(exit_str)[:16], fmt)
        return max(0.0, (exit_dt - entry_dt).total_seconds() / 3600)
    except (ValueError, TypeError):
        return 0.0


# =============================================================================
# FILE PATHS
# =============================================================================

PROJECT_ROOT = Path(__file__).parent.parent.parent
DATA_DIR = PROJECT_ROOT / "data"

# 2026-02-04: Support both V3 and V4 files (prefer V4 if available)
STATE_FILE_V4 = DATA_DIR / "paper_trading_v4.json"
STATE_FILE_V3 = DATA_DIR / "paper_trading_v3.json"
STATE_FILE = STATE_FILE_V4 if STATE_FILE_V4.exists() else STATE_FILE_V3

SIGNALS_FILE_V4 = DATA_DIR / "v4_signals.json"
SIGNALS_FILE_V3 = DATA_DIR / "v3_signals.json"
SIGNALS_FILE = SIGNALS_FILE_V4 if SIGNALS_FILE_V4.exists() else SIGNALS_FILE_V3

DECISIONS_FILE_V4 = DATA_DIR / "v4_decisions.jsonl"
DECISIONS_FILE_V3 = DATA_DIR / "v3_decisions.jsonl"
DECISIONS_FILE = DECISIONS_FILE_V4 if DECISIONS_FILE_V4.exists() else DECISIONS_FILE_V3


# =============================================================================
# DATA LOADING
# =============================================================================


@st.cache_data(ttl=60)  # Cache for 60 seconds
def load_portfolio_state() -> dict[str, Any]:
    """
    Load portfolio state from JSON file.

    FIX (2026-02-01): Uses safe_read_json with file locking to prevent
    reading partial data during concurrent writes.

    Returns:
        Dict with portfolio data (conservative, hybrid, smart, carver)
    """
    try:
        # FIX (2026-02-01): Use safe_read_json with file locking
        data = safe_read_json(STATE_FILE, timeout=5.0, default={})
        return data if data else {}
    except Exception as e:
        st.error(f"Error loading portfolio state: {e}")
        return {}


@st.cache_data(ttl=60)
def load_signals() -> dict[str, Any]:
    """
    Load real-time signals from JSON file.

    FIX (2026-02-01): Uses safe_read_json with file locking.

    Returns:
        Dict with signal data
    """
    try:
        # FIX (2026-02-01): Use safe_read_json with file locking
        data = safe_read_json(SIGNALS_FILE, timeout=5.0, default={})
        return data if data else {}
    except Exception as e:
        st.error(f"Error loading signals: {e}")
        return {}


@st.cache_data(ttl=300)  # Cache for 5 minutes (decisions don't change as fast)
def load_decisions(limit: int = 1000) -> list[dict[str, Any]]:
    """
    Load decision log from JSONL file.

    FIX (2026-02-01): Uses file locking to prevent reading during writes.

    Args:
        limit: Maximum number of recent decisions to load

    Returns:
        List of decision dicts
    """
    if not DECISIONS_FILE.exists():
        return []

    try:
        decisions = []
        # FIX (2026-02-01): Use file locking for JSONL read
        with (
            safe_file_lock(DECISIONS_FILE, timeout=5.0),
            open(DECISIONS_FILE, encoding="utf-8") as f,
        ):
            for line in f:
                if line.strip():
                    decisions.append(json.loads(line))

        # Return most recent N decisions
        return decisions[-limit:]
    except Exception as e:
        st.error(f"Error loading decisions: {e}")
        return []


# =============================================================================
# DATA EXTRACTION
# =============================================================================


def _extract_portfolios(state: dict[str, Any]) -> dict[str, Any]:
    """
    Extract portfolios dict from state, handling both V3 and V4 formats.

    V3 format: portfolios are at top level (state['conservative'], etc.)
    V4 format: portfolios are nested (state['portfolios']['conservative'], etc.)

    2026-02-04: Added to support V4 data structure.
    """
    if "portfolios" in state and isinstance(state["portfolios"], dict):
        return state["portfolios"]  # V4 format
    return state  # V3 format (portfolios at top level)


def get_portfolio_summary(state: dict[str, Any]) -> pd.DataFrame:
    """
    Extract summary metrics for all portfolios.

    Recalculates equity using same logic as Telegram /status to ensure consistency.

    Args:
        state: Portfolio state dict from load_portfolio_state()

    Returns:
        DataFrame with one row per portfolio
    """
    # 2026-02-04: Added MAX portfolio (5 portfolios total)
    portfolios = ["conservative", "hybrid", "smart", "carver", "max"]
    rows = []

    # 2026-02-04: Handle V4 nested structure
    portfolio_data = _extract_portfolios(state)

    for name in portfolios:
        if name not in portfolio_data:
            continue

        p = portfolio_data[name]
        trades = p.get("trades_history", [])

        # Calculate Sharpe ratio from trade history (shared formula with Telegram)
        sharpe = calculate_sharpe(trades)

        # Calculate win rate from trades (shared formula with Telegram)
        # Excludes breakevens, properly combines partial exits by position_id
        win_rate = calc_win_rate(trades)

        # Recalculate equity (same logic as Telegram /status)
        initial_capital = p.get("initial_capital", 10000)

        # Realized P&L from closed trades (NET, already includes fees)
        realized_pnl = sum(t.get("pnl", 0) for t in trades)

        # Unrealized P&L from open positions (GROSS) — unified calculator
        unrealized_gross = 0.0
        open_entry_fees = 0.0
        for pos in p.get("position_details", []):
            current = pos.get("current_price", pos["entry_price"])
            entry = pos["entry_price"]
            shares = pos["shares"]
            direction = pos.get("direction", "long")
            open_entry_fees += pos.get("entry_commission", 0)

            unrealized_gross += _calc_pos_pnl(
                entry_price=entry,
                current_price=current,
                shares=shares,
                direction=direction,
            )

        # Estimate exit fees (assume same as entry fees)
        open_exit_fees = open_entry_fees

        # Total P&L = realized (net) + unrealized (gross) - open fees
        total_pnl = realized_pnl + unrealized_gross - open_entry_fees - open_exit_fees

        # Equity = initial capital + total P&L
        equity = initial_capital + total_pnl

        # P&L percentage
        pnl_pct = (total_pnl / initial_capital * 100) if initial_capital > 0 else 0

        rows.append(
            {
                "Portfolio": name.upper(),
                "Equity": equity,
                "Total P&L": total_pnl,
                "P&L %": pnl_pct,
                "Unrealized": unrealized_gross
                - open_entry_fees
                - open_exit_fees,  # NET unrealized
                "Open Positions": p.get("open_positions", 0),
                "Total Trades": p.get("total_trades", 0),
                "Win Rate": win_rate,
                "Max DD": p.get("max_drawdown", 0),  # Already stored as percentage
                "Sharpe": sharpe,
            }
        )

    return pd.DataFrame(rows)


def get_all_positions(state: dict[str, Any]) -> pd.DataFrame:
    """
    Extract all open positions across portfolios.

    Args:
        state: Portfolio state dict from load_portfolio_state()

    Returns:
        DataFrame with one row per position
    """
    portfolios = ["conservative", "hybrid", "smart", "carver", "max"]
    rows = []
    portfolio_data = _extract_portfolios(state)

    for name in portfolios:
        if name not in portfolio_data:
            continue

        p = portfolio_data[name]

        for pos in p.get("position_details", []):
            rows.append(
                {
                    "Portfolio": PORTFOLIO_SHORT_NAMES.get(
                        name, name.upper()[:3]
                    ),  # Shorten: CON, HYB, SMA, CAR
                    "Symbol": pos["symbol"],
                    "Direction": pos["direction"].upper(),
                    "Entry": pos["entry_price"],
                    "Current": pos["current_price"],
                    "Shares": pos["shares"],
                    "P&L": pos["pnl"],
                    "P&L %": pos["pnl_pct"],
                    "Stop Loss": pos["stop_loss"],
                    "At Breakeven": pos.get("at_breakeven", False),
                    "Quality": pos.get("signal_quality", "N/A"),
                    "Score": pos.get("signal_score", 0),
                    "Entry Time": pos.get("entry_time", ""),
                }
            )

    return pd.DataFrame(rows)


def get_all_trades(state: dict[str, Any]) -> pd.DataFrame:
    """
    Extract all completed trades across portfolios.

    Args:
        state: Portfolio state dict from load_portfolio_state()

    Returns:
        DataFrame with one row per trade
    """
    portfolios = ["conservative", "hybrid", "smart", "carver", "max"]
    rows = []
    portfolio_data = _extract_portfolios(state)

    for name in portfolios:
        if name not in portfolio_data:
            continue

        p = portfolio_data[name]

        for trade in p.get("trades_history", []):
            rows.append(
                {
                    "Portfolio": PORTFOLIO_SHORT_NAMES.get(name, name.upper()[:3]),
                    "Symbol": trade["symbol"],
                    "Direction": trade["direction"].upper(),
                    "Entry": trade["entry_price"],
                    "Exit": trade["exit_price"],
                    "Shares": trade["shares"],
                    "P&L": trade["pnl"],
                    "P&L %": trade.get("pnl_pct", 0),
                    "Exit Reason": trade.get("exit_reason", "N/A"),
                    "Entry Time": trade.get("entry_time", ""),
                    "Exit Time": trade.get("exit_time", ""),
                    "Duration Hours": _calc_trade_duration_hours(trade),
                }
            )

    return pd.DataFrame(rows)


def get_equity_curves(state: dict[str, Any]) -> pd.DataFrame:
    """
    Build equity curves over time for all portfolios.

    Args:
        state: Portfolio state dict from load_portfolio_state()

    Returns:
        DataFrame with columns: Date, Portfolio, Equity
    """
    portfolios = ["conservative", "hybrid", "smart", "carver", "max"]
    all_rows = []
    portfolio_data = _extract_portfolios(state)

    for name in portfolios:
        if name not in portfolio_data:
            continue

        p = portfolio_data[name]
        initial_capital = p.get("initial_capital", 10000)
        trades = p.get("trades_history", [])

        # Skip if no trades
        if not trades:
            # Just show initial and current capital
            all_rows.append(
                {
                    "Date": pd.Timestamp("2026-01-01"),
                    "Portfolio": name.upper(),
                    "Equity": initial_capital,
                }
            )
            all_rows.append(
                {
                    "Date": pd.Timestamp.now(),
                    "Portfolio": name.upper(),
                    "Equity": p.get("equity", initial_capital),
                }
            )
            continue

        # Find earliest trade for start date
        valid_trades = [t for t in trades if t.get("exit_time")]
        if not valid_trades:
            # No valid exit times, just show current state
            all_rows.append(
                {
                    "Date": pd.Timestamp.now(),
                    "Portfolio": name.upper(),
                    "Equity": p.get("equity", initial_capital),
                }
            )
            continue

        # Sort trades by exit time
        sorted_trades = sorted(valid_trades, key=lambda t: t.get("exit_time", ""))

        # Get start date from first trade
        try:
            first_trade_time = pd.to_datetime(sorted_trades[0]["exit_time"])
        except (ValueError, TypeError, KeyError, IndexError):
            first_trade_time = pd.Timestamp("2026-01-01")

        # Start with initial capital
        equity = initial_capital
        all_rows.append(
            {
                "Date": first_trade_time
                - pd.Timedelta(days=1),  # Day before first trade
                "Portfolio": name.upper(),
                "Equity": equity,
            }
        )

        # Add each trade result
        for trade in sorted_trades:
            exit_time = trade.get("exit_time", "")
            if not exit_time:
                continue

            # Parse exit time
            try:
                dt = pd.to_datetime(exit_time)
            except (ValueError, TypeError):
                continue

            equity += trade.get("pnl", 0)

            all_rows.append(
                {
                    "Date": dt,
                    "Portfolio": name.upper(),
                    "Equity": equity,
                }
            )

        # Add current equity as final point
        all_rows.append(
            {
                "Date": pd.Timestamp.now(),
                "Portfolio": name.upper(),
                "Equity": p.get("equity", initial_capital),
            }
        )

    return pd.DataFrame(all_rows)


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================


def calculate_sharpe(
    trades: list[dict[str, Any]], risk_free_rate: float = 0.05
) -> float:
    """
    Calculate annualized Sharpe ratio from trade history.

    Delegates to calc_sharpe_ratio() in src/utils/trade_stats.py which is the
    canonical formula shared with Telegram. Uses percentage returns (pnl_pct),
    sample variance (ddof=1), risk-free rate subtraction, and annualization.

    FIX (2026-02-08): Unified with Telegram formula. Previously used dollar P&L,
    population variance (ddof=0), no risk-free rate, and sqrt(N) scaling.

    Args:
        trades: List of trade dicts with 'pnl_pct' field (percentage return)
        risk_free_rate: Annual risk-free rate (default 0.05 = 5%)

    Returns:
        Annualized Sharpe ratio
    """
    return calc_sharpe_ratio(trades, risk_free_rate=risk_free_rate)


def classify_symbol(symbol: str) -> str:
    """
    Classify symbol into a region/type.

    Args:
        symbol: Symbol string (e.g., 'AAPL', 'BTC-USD', 'MES-FUT', 'EURUSD-FX')

    Returns:
        Region string: 'CRYPTO', 'EU', 'ASIA', 'EMERGING', 'FUTURES', 'FOREX', 'CFD', or 'US'
    """
    if symbol.endswith("-USD"):
        return "CRYPTO"
    elif symbol.endswith("-FUT"):
        return "FUTURES"
    elif symbol.endswith("-FX"):
        return "FOREX"
    elif symbol.endswith("-CFD"):
        return "CFD"
    elif any(
        symbol.endswith(s) for s in [".L", ".MC", ".PA", ".MI", ".DE", ".AS", ".SW"]
    ):
        return "EU"
    elif any(symbol.endswith(s) for s in [".BA", ".SN", ".JO"]):
        return "EMERGING"
    elif any(symbol.endswith(s) for s in [".T", ".HK", ".SI", ".NS", ".KS"]):
        return "ASIA"
    else:
        return "US"


# =============================================================================
# ADVANCED ANALYTICS (PHASE 3)
# =============================================================================


def get_win_rate_by_portfolio_region(state: dict[str, Any]) -> pd.DataFrame:
    """
    Calculate win rate for each portfolio × region combination.

    Args:
        state: Portfolio state dict from load_portfolio_state()

    Returns:
        DataFrame with columns: Portfolio, Region, Win Rate (%), Trades
    """
    portfolios = ["conservative", "hybrid", "smart", "carver", "max"]
    rows = []
    portfolio_data = _extract_portfolios(state)

    for name in portfolios:
        if name not in portfolio_data:
            continue

        p = portfolio_data[name]
        trades = p.get("trades_history", [])

        # Group trades by region
        region_trades: dict[str, list[dict]] = {
            "US": [],
            "EU": [],
            "ASIA": [],
            "CRYPTO": [],
        }
        for trade in trades:
            region = classify_symbol(trade["symbol"])
            region_trades[region].append(trade)

        # Calculate win rate per region
        for region, region_trade_list in region_trades.items():
            if not region_trade_list:
                continue

            wins = sum(1 for t in region_trade_list if t.get("pnl", 0) > 0)
            total = len(region_trade_list)
            win_rate = (wins / total * 100) if total > 0 else 0

            rows.append(
                {
                    "Portfolio": PORTFOLIO_SHORT_NAMES.get(
                        name, name.upper()[:3]
                    ),  # CON, HYB, SMA, CAR
                    "Region": region,
                    "Win Rate": win_rate,
                    "Trades": total,
                }
            )

    return pd.DataFrame(rows)


def get_pnl_by_region(state: dict[str, Any]) -> pd.DataFrame:
    """
    Calculate total P&L by region across all portfolios.

    Args:
        state: Portfolio state dict from load_portfolio_state()

    Returns:
        DataFrame with columns: Region, P&L, Trades, Win Rate
    """
    portfolios = ["conservative", "hybrid", "smart", "carver", "max"]
    region_data: dict[str, list[dict]] = {"US": [], "EU": [], "ASIA": [], "CRYPTO": []}
    portfolio_data = _extract_portfolios(state)

    for name in portfolios:
        if name not in portfolio_data:
            continue

        p = portfolio_data[name]
        trades = p.get("trades_history", [])

        for trade in trades:
            region = classify_symbol(trade["symbol"])
            region_data[region].append(trade)

    # Aggregate stats per region
    rows = []
    for region, trades in region_data.items():
        if not trades:
            continue

        total_pnl = sum(t.get("pnl", 0) for t in trades)
        total_trades = len(trades)
        wins = sum(1 for t in trades if t.get("pnl", 0) > 0)
        win_rate = (wins / total_trades * 100) if total_trades > 0 else 0

        rows.append(
            {
                "Region": region,
                "P&L": total_pnl,
                "Trades": total_trades,
                "Win Rate": win_rate,
            }
        )

    return pd.DataFrame(rows)


def get_pnl_by_symbol(
    state: dict[str, Any], top_n: int = 10
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Get top winning and losing symbols across all portfolios.

    Args:
        state: Portfolio state dict from load_portfolio_state()
        top_n: Number of top/bottom symbols to return

    Returns:
        Tuple of (top_winners_df, top_losers_df)
    """
    portfolios = ["conservative", "hybrid", "smart", "carver", "max"]
    symbol_pnl = {}
    portfolio_data = _extract_portfolios(state)

    for name in portfolios:
        if name not in portfolio_data:
            continue

        p = portfolio_data[name]
        trades = p.get("trades_history", [])

        for trade in trades:
            symbol = trade["symbol"]
            pnl = trade.get("pnl", 0)

            if symbol not in symbol_pnl:
                symbol_pnl[symbol] = {"pnl": 0, "trades": 0}

            symbol_pnl[symbol]["pnl"] += pnl
            symbol_pnl[symbol]["trades"] += 1

    # Convert to DataFrame
    rows = []
    for symbol, data in symbol_pnl.items():
        rows.append(
            {
                "Symbol": symbol,
                "P&L": data["pnl"],
                "Trades": data["trades"],
                "Avg P&L": data["pnl"] / data["trades"] if data["trades"] > 0 else 0,
            }
        )

    df = pd.DataFrame(rows)

    if df.empty:
        return pd.DataFrame(), pd.DataFrame()

    # Sort and get top/bottom
    df_sorted = df.sort_values("P&L", ascending=False)
    top_winners = df_sorted.head(top_n)
    top_losers = df_sorted.tail(top_n).sort_values("P&L")

    return top_winners, top_losers


# =============================================================================
# TRADE METRICS (shared with Telegram /metrics)
# =============================================================================


def get_portfolio_trade_metrics(
    state: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """
    Calculate advanced trade metrics per portfolio using shared trade_stats logic.

    Uses calc_closed_trades_stats() to properly group partial exits by position_id
    before computing win rate. Also calculates: Profit Factor, Expectancy, Kelly%,
    Sortino, Best/Worst trade, Win/Loss streaks, Payoff ratio.

    Mirrors the metrics from Telegram /metrics command (commands_analytics.py).

    Args:
        state: Portfolio state dict from load_portfolio_state()

    Returns:
        Dict mapping portfolio short name -> metrics dict.
        Example: {"CON": {"trades": 50, "win_rate": 45.0, ...}, ...}
    """
    portfolio_keys = ["conservative", "hybrid", "smart", "carver", "max"]
    pf_short_names = ["CON", "HYB", "SMT", "CVR", "MAX"]
    portfolio_data = _extract_portfolios(state)
    result = {}

    for pf_key, pf_short in zip(portfolio_keys, pf_short_names, strict=False):
        pdata = portfolio_data.get(pf_key, {})
        trades = pdata.get("trades_history", [])

        # Use shared function for proper partial-exit grouping
        trade_stats = calc_closed_trades_stats(trades)
        wins_count = trade_stats["win_count"]
        losses_count = trade_stats["loss_count"]
        decisive = wins_count + losses_count

        # Basic stats from shared function
        total_pnl = trade_stats["realized_pnl"]
        win_rate = (wins_count / decisive * 100) if decisive > 0 else 0
        avg_win = trade_stats["avg_win"]
        avg_loss = trade_stats["avg_loss"]

        # Profit Factor (shared function)
        profit_factor = calc_profit_factor(trades)
        # Cap inf for display
        if profit_factor == float("inf"):
            profit_factor = 0.0

        # Expectancy: (WR x avg_win) + ((1-WR) x avg_loss)
        wr_decimal = win_rate / 100
        expectancy = (wr_decimal * avg_win) + ((1 - wr_decimal) * avg_loss)

        # Kelly%: (p*b - q) / b where b = payoff ratio (avg_win / |avg_loss|)
        payoff_ratio = avg_win / abs(avg_loss) if avg_loss < -0.01 else 0
        if payoff_ratio > 0:
            kelly_pct = (
                ((wr_decimal * payoff_ratio) - (1 - wr_decimal)) / payoff_ratio * 100
            )
            kelly_pct = max(0, min(kelly_pct, 100))
        else:
            kelly_pct = 0

        # Sortino: expectancy / downside_std
        negative_returns = [t.get("pnl", 0) for t in trades if t.get("pnl", 0) < 0]
        downside_std = (
            (sum(r**2 for r in negative_returns) / len(negative_returns)) ** 0.5
            if negative_returns
            else 0
        )
        sortino = expectancy / downside_std if downside_std > 0.01 else 0

        # Best / Worst single trade
        pnls = [t.get("pnl", 0) for t in trades]
        best_trade = max(pnls) if pnls else 0
        worst_trade = min(pnls) if pnls else 0

        # Payoff ratio (avg_win / |avg_loss|)
        payoff = avg_win / abs(avg_loss) if avg_loss < -0.01 else 0

        # Max consecutive wins and losses (sorted by exit time)
        sorted_trades = sorted(trades, key=lambda x: x.get("exit_time", ""))

        max_win_streak = 0
        current_win = 0
        max_loss_streak = 0
        current_loss = 0
        for t in sorted_trades:
            pnl = t.get("pnl", 0)
            if pnl > 1:
                current_win += 1
                max_win_streak = max(max_win_streak, current_win)
            else:
                current_win = 0
            if pnl < -1:
                current_loss += 1
                max_loss_streak = max(max_loss_streak, current_loss)
            else:
                current_loss = 0

        result[pf_short] = {
            "trades": trade_stats["total_positions"],
            "wins": wins_count,
            "losses": losses_count,
            "win_rate": win_rate,
            "total_pnl": total_pnl,
            "avg_win": avg_win,
            "avg_loss": avg_loss,
            "profit_factor": profit_factor,
            "expectancy": expectancy,
            "kelly": kelly_pct,
            "sortino": sortino,
            "best_trade": best_trade,
            "worst_trade": worst_trade,
            "payoff": payoff,
            "max_win_streak": max_win_streak,
            "max_loss_streak": max_loss_streak,
        }

    return result
