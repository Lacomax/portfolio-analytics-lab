#!/usr/bin/env python3
"""
Unified Symbol Analysis
=======================
All symbol-related analysis in one command.

Usage:
    python analysis/symbol.py AAPL              # Single symbol stats
    python analysis/symbol.py --all             # All traded symbols
    python analysis/symbol.py correlation AAPL  # Correlation check
    python analysis/symbol.py matrix            # Full correlation matrix
    python analysis/symbol.py profile AAPL      # Detailed symbol profile
"""

import argparse
import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import numpy as np
    import pandas as pd
    import yfinance as yf

    YFINANCE_AVAILABLE = True
except ImportError:
    yf = None
    pd = None
    np = None
    YFINANCE_AVAILABLE = False

# Database paths
PAPER_DB = Path("data/paper_trading.db")
SIGNALS_DB = Path("data/signals.db")

# =============================================================================
# SHARED UTILITIES
# =============================================================================


def get_db_connection(db_path: Path):
    """Get database connection."""
    if not db_path.exists():
        return None
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def get_symbol_trades(symbol: str = None, days: int = 90) -> List[Dict]:
    """Get trades for symbol(s)."""
    conn = get_db_connection(PAPER_DB)
    if not conn:
        return []

    try:
        query = "SELECT * FROM trades WHERE exit_time IS NOT NULL"
        params = []

        if days:
            cutoff = (datetime.now() - timedelta(days=days)).isoformat()
            query += " AND exit_time > ?"
            params.append(cutoff)

        if symbol:
            query += " AND symbol = ?"
            params.append(symbol.upper())

        query += " ORDER BY exit_time DESC"

        cursor = conn.cursor()
        cursor.execute(query, params)
        trades = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return trades
    except Exception:
        return []


def get_symbol_signals(symbol: str, limit: int = 20) -> List[Dict]:
    """Get recent signals for a symbol."""
    conn = get_db_connection(SIGNALS_DB)
    if not conn:
        return []

    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT * FROM signals
            WHERE symbol = ?
            ORDER BY timestamp DESC
            LIMIT ?
        """,
            (symbol.upper(), limit),
        )
        signals = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return signals
    except Exception:
        return []


def calculate_stats(trades: List[Dict]) -> Dict[str, Any]:
    """Calculate statistics from trades."""
    if not trades:
        return {}

    total = len(trades)
    winners = [t for t in trades if t.get("pnl", 0) > 0]
    losers = [t for t in trades if t.get("pnl", 0) <= 0]

    total_pnl = sum(t.get("pnl", 0) for t in trades)
    gross_profit = sum(t.get("pnl", 0) for t in winners)
    gross_loss = abs(sum(t.get("pnl", 0) for t in losers))

    # Direction breakdown
    longs = [t for t in trades if t.get("direction", "").lower() == "long"]
    shorts = [t for t in trades if t.get("direction", "").lower() == "short"]

    return {
        "total_trades": total,
        "winners": len(winners),
        "losers": len(losers),
        "win_rate": len(winners) / total * 100 if total > 0 else 0,
        "total_pnl": total_pnl,
        "avg_pnl": total_pnl / total if total > 0 else 0,
        "avg_win": gross_profit / len(winners) if winners else 0,
        "avg_loss": gross_loss / len(losers) if losers else 0,
        "profit_factor": gross_profit / gross_loss if gross_loss > 0 else float("inf"),
        "long_trades": len(longs),
        "short_trades": len(shorts),
        "long_win_rate": sum(1 for t in longs if t.get("pnl", 0) > 0) / len(longs) * 100
        if longs
        else 0,
        "short_win_rate": sum(1 for t in shorts if t.get("pnl", 0) > 0)
        / len(shorts)
        * 100
        if shorts
        else 0,
    }


def get_price_data(symbol: str, days: int = 60) -> Optional[pd.DataFrame]:
    """Get price data from Yahoo Finance."""
    if not YFINANCE_AVAILABLE:
        return None
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=f"{days}d")
        if df.empty:
            return None
        return df
    except Exception:
        return None


# =============================================================================
# STATS MODE - Symbol statistics
# =============================================================================


def show_symbol_stats(
    symbol: str, days: int = 90, include_signals: bool = False, as_json: bool = False
) -> Dict:
    """Show statistics for a symbol."""
    trades = get_symbol_trades(symbol, days)
    stats = calculate_stats(trades)

    result = {
        "mode": "stats",
        "symbol": symbol.upper(),
        "days": days,
        "stats": stats,
    }

    if include_signals:
        result["signals"] = get_symbol_signals(symbol)

    if as_json:
        print(json.dumps(result, indent=2, default=str))
        return result

    if not stats:
        print(f"No trades found for {symbol.upper()}")
        return result

    print("=" * 60)
    print(f"SYMBOL STATISTICS: {symbol.upper()} ({days} days)")
    print("=" * 60)
    print(f"  Total Trades: {stats['total_trades']}")
    print(f"  Winners: {stats['winners']} | Losers: {stats['losers']}")
    print(f"  Win Rate: {stats['win_rate']:.1f}%")
    print("-" * 60)
    print(f"  Total P&L: ${stats['total_pnl']:,.2f}")
    print(f"  Avg P&L: ${stats['avg_pnl']:,.2f}")
    print(f"  Profit Factor: {stats['profit_factor']:.2f}")
    print("-" * 60)
    print(f"  Long Trades: {stats['long_trades']} ({stats['long_win_rate']:.1f}% WR)")
    print(
        f"  Short Trades: {stats['short_trades']} ({stats['short_win_rate']:.1f}% WR)"
    )

    if include_signals and result.get("signals"):
        print("\nRECENT SIGNALS:")
        for sig in result["signals"][:5]:
            score = sig.get("score", 0)
            ts = sig.get("timestamp", "")[:16]
            print(f"  [{score:+.0f}] {ts}")

    print("=" * 60)
    return result


def show_all_symbols(days: int = 90, as_json: bool = False) -> Dict:
    """Show stats for all traded symbols."""
    trades = get_symbol_trades(None, days)

    by_symbol = defaultdict(list)
    for t in trades:
        by_symbol[t.get("symbol", "Unknown")].append(t)

    result = {"mode": "all", "days": days, "symbols": {}}

    for symbol, symbol_trades in by_symbol.items():
        result["symbols"][symbol] = calculate_stats(symbol_trades)

    if as_json:
        print(json.dumps(result, indent=2, default=str))
        return result

    print("=" * 70)
    print(f"ALL SYMBOL STATISTICS ({days} days)")
    print("=" * 70)
    print(f"{'Symbol':<10} {'Trades':>6} {'WR%':>8} {'P&L':>12} {'PF':>8}")
    print("-" * 70)

    for symbol, stats in sorted(
        result["symbols"].items(), key=lambda x: -x[1].get("total_pnl", 0)
    ):
        print(
            f"{symbol:<10} {stats['total_trades']:>6} "
            f"{stats['win_rate']:>7.1f}% ${stats['total_pnl']:>10.2f} "
            f"{stats['profit_factor']:>7.2f}"
        )

    print("=" * 70)
    return result


# =============================================================================
# CORRELATION MODE - Check correlation
# =============================================================================


def check_correlation(
    symbol: str, existing: List[str] = None, days: int = 60, as_json: bool = False
) -> Dict:
    """Check correlation of symbol with existing positions."""
    if not YFINANCE_AVAILABLE:
        return {"error": "yfinance not available"}

    result = {
        "mode": "correlation",
        "symbol": symbol.upper(),
        "days": days,
        "correlations": {},
        "recommendation": "PROCEED",
        "size_multiplier": 1.0,
    }

    # Get price data for new symbol
    new_df = get_price_data(symbol, days)
    if new_df is None or len(new_df) < 20:
        result["error"] = f"No price data for {symbol}"
        if as_json:
            print(json.dumps(result, indent=2))
        return result

    new_returns = new_df["Close"].pct_change().dropna()

    # Default comparison symbols if none provided
    if not existing:
        existing = ["SPY", "QQQ"]

    high_correlation = False
    for comp_symbol in existing:
        comp_df = get_price_data(comp_symbol, days)
        if comp_df is None or len(comp_df) < 20:
            continue

        comp_returns = comp_df["Close"].pct_change().dropna()

        # Align dates
        aligned = pd.concat([new_returns, comp_returns], axis=1, join="inner")
        if len(aligned) < 20:
            continue

        corr = aligned.iloc[:, 0].corr(aligned.iloc[:, 1])
        result["correlations"][comp_symbol] = round(corr, 3)

        if abs(corr) > 0.7:
            high_correlation = True

    # Determine recommendation
    if high_correlation:
        result["recommendation"] = "CAUTION"
        result["size_multiplier"] = 0.5
    elif any(abs(c) > 0.5 for c in result["correlations"].values()):
        result["recommendation"] = "REDUCE"
        result["size_multiplier"] = 0.75

    if as_json:
        print(json.dumps(result, indent=2, default=str))
        return result

    print("=" * 60)
    print(f"CORRELATION CHECK: {symbol.upper()}")
    print("=" * 60)

    if result["correlations"]:
        print("\nCorrelations:")
        for comp, corr in result["correlations"].items():
            level = (
                "HIGH" if abs(corr) > 0.7 else "MODERATE" if abs(corr) > 0.5 else "LOW"
            )
            print(f"  vs {comp}: {corr:+.3f} ({level})")

    print(f"\nRecommendation: {result['recommendation']}")
    print(f"Size Multiplier: {result['size_multiplier']}x")
    print("=" * 60)

    return result


# =============================================================================
# MATRIX MODE - Full correlation matrix
# =============================================================================


def show_correlation_matrix(
    symbols: List[str] = None, days: int = 60, as_json: bool = False
) -> Dict:
    """Show correlation matrix for symbols."""
    if not YFINANCE_AVAILABLE:
        return {"error": "yfinance not available"}

    # Default symbols if none provided
    if not symbols:
        symbols = ["SPY", "QQQ", "AAPL", "MSFT", "NVDA", "TSLA"]

    result = {
        "mode": "matrix",
        "days": days,
        "symbols": symbols,
        "matrix": {},
    }

    # Get all price data
    returns_data = {}
    for symbol in symbols:
        df = get_price_data(symbol, days)
        if df is not None and len(df) >= 20:
            returns_data[symbol] = df["Close"].pct_change().dropna()

    if len(returns_data) < 2:
        result["error"] = "Not enough price data"
        if as_json:
            print(json.dumps(result, indent=2))
        return result

    # Calculate correlation matrix
    for sym1 in returns_data:
        result["matrix"][sym1] = {}
        for sym2 in returns_data:
            if sym1 == sym2:
                result["matrix"][sym1][sym2] = 1.0
            else:
                aligned = pd.concat(
                    [returns_data[sym1], returns_data[sym2]], axis=1, join="inner"
                )
                if len(aligned) >= 20:
                    corr = aligned.iloc[:, 0].corr(aligned.iloc[:, 1])
                    result["matrix"][sym1][sym2] = round(corr, 3)

    if as_json:
        print(json.dumps(result, indent=2, default=str))
        return result

    print("=" * 70)
    print(f"CORRELATION MATRIX ({days} days)")
    print("=" * 70)

    # Print header
    header = "        " + "".join(f"{s:>8}" for s in returns_data)
    print(header)
    print("-" * len(header))

    # Print matrix
    for sym1 in returns_data:
        row = f"{sym1:<8}"
        for sym2 in returns_data:
            corr = result["matrix"].get(sym1, {}).get(sym2, 0)
            row += f"{corr:>8.2f}"
        print(row)

    print("=" * 70)
    return result


# =============================================================================
# PROFILE MODE - Detailed symbol profile
# =============================================================================


def show_symbol_profile(symbol: str, days: int = 90, as_json: bool = False) -> Dict:
    """Show detailed profile for a symbol."""
    trades = get_symbol_trades(symbol, days)
    stats = calculate_stats(trades)
    signals = get_symbol_signals(symbol, 10)

    result = {
        "mode": "profile",
        "symbol": symbol.upper(),
        "days": days,
        "trading_stats": stats,
        "recent_signals": signals,
        "price_data": {},
    }

    # Get current price data
    if YFINANCE_AVAILABLE:
        df = get_price_data(symbol, 5)
        if df is not None and len(df) > 0:
            result["price_data"] = {
                "current_price": float(df["Close"].iloc[-1]),
                "change_1d": float(
                    (df["Close"].iloc[-1] / df["Close"].iloc[-2] - 1) * 100
                )
                if len(df) > 1
                else 0,
                "volume": int(df["Volume"].iloc[-1]),
            }

    if as_json:
        print(json.dumps(result, indent=2, default=str))
        return result

    print("=" * 60)
    print(f"SYMBOL PROFILE: {symbol.upper()}")
    print("=" * 60)

    if result["price_data"]:
        pd_data = result["price_data"]
        print("\nPRICE DATA:")
        print(f"  Current: ${pd_data.get('current_price', 0):.2f}")
        print(f"  Change (1d): {pd_data.get('change_1d', 0):+.2f}%")
        print(f"  Volume: {pd_data.get('volume', 0):,}")

    if stats:
        print(f"\nTRADING STATS ({days} days):")
        print(
            f"  Trades: {stats['total_trades']} ({stats['winners']}W/{stats['losers']}L)"
        )
        print(f"  Win Rate: {stats['win_rate']:.1f}%")
        print(f"  P&L: ${stats['total_pnl']:,.2f}")
        print(f"  Profit Factor: {stats['profit_factor']:.2f}")
        print(
            f"  Long WR: {stats['long_win_rate']:.1f}% | Short WR: {stats['short_win_rate']:.1f}%"
        )

    if signals:
        print("\nRECENT SIGNALS:")
        for sig in signals[:5]:
            score = sig.get("score", 0)
            ts = sig.get("timestamp", "")[:16]
            direction = "LONG" if score > 0 else "SHORT"
            print(f"  [{score:+.0f}] {direction} @ {ts}")

    print("=" * 60)
    return result


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="Unified symbol analysis",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  (default)    Symbol statistics
  correlation  Check correlation with portfolio
  matrix       Full correlation matrix
  profile      Detailed symbol profile

Examples:
  python analysis/symbol.py AAPL              # AAPL stats
  python analysis/symbol.py AAPL --signals    # With signal history
  python analysis/symbol.py --all             # All symbols
  python analysis/symbol.py correlation TSLA  # Correlation check
  python analysis/symbol.py matrix            # Correlation matrix
  python analysis/symbol.py profile NVDA      # Full profile
        """,
    )

    parser.add_argument(
        "mode_or_symbol",
        nargs="?",
        default=None,
        help="Mode (correlation/matrix/profile) or symbol",
    )
    parser.add_argument(
        "symbol", nargs="?", default=None, help="Symbol for correlation/profile modes"
    )
    parser.add_argument("--all", "-a", action="store_true", help="Show all symbols")
    parser.add_argument("--signals", action="store_true", help="Include signals")
    parser.add_argument("--days", "-d", type=int, default=90, help="Days to analyze")
    parser.add_argument("--symbols", "-s", nargs="+", help="Symbols for matrix")
    parser.add_argument("--compare", "-c", nargs="+", help="Comparison symbols")
    parser.add_argument("--json", "-j", action="store_true", help="JSON output")

    args = parser.parse_args()

    # Determine mode and symbol
    mode = args.mode_or_symbol
    symbol = args.symbol

    if mode in ["correlation", "matrix", "profile"]:
        # Mode specified explicitly
        pass
    elif mode and mode.upper() != mode.lower():
        # Looks like a symbol (has letters)
        symbol = mode
        mode = "stats"
    elif args.all:
        mode = "all"
    else:
        mode = "stats"

    # Execute
    if mode == "all":
        show_all_symbols(args.days, args.json)
    elif mode == "correlation":
        if not symbol:
            print("Error: Symbol required for correlation check")
            return
        check_correlation(symbol, args.compare, args.days, args.json)
    elif mode == "matrix":
        show_correlation_matrix(args.symbols, args.days, args.json)
    elif mode == "profile":
        if not symbol:
            print("Error: Symbol required for profile")
            return
        show_symbol_profile(symbol, args.days, args.json)
    elif symbol:
        show_symbol_stats(symbol, args.days, args.signals, args.json)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
