#!/usr/bin/env python3
"""
Unified Market Analysis Command
================================
All market analysis in one command.

Usage:
    python analysis/market.py                    # VIX check (default)
    python analysis/market.py regime             # ADX regime analysis
    python analysis/market.py vix                # VIX regime analysis
    python analysis/market.py volatility         # Find high-vol opportunities
    python analysis/market.py hours              # Best trading hours
    python analysis/market.py intraday           # Intraday patterns
    python analysis/market.py volatility --crypto  # Crypto volatility
"""

import argparse
import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

try:
    import numpy as np
    import pandas as pd
    import yfinance as yf

    DEPS_AVAILABLE = True
except ImportError:
    DEPS_AVAILABLE = False

try:
    import sqlite3

    SQLITE_AVAILABLE = True
except ImportError:
    SQLITE_AVAILABLE = False

# =============================================================================
# CONSTANTS
# =============================================================================

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "data"
PAPER_DB = DATA_DIR / "paper_trading.db"
SIGNALS_DB = DATA_DIR / "signals.db"

VALIDATED_SYMBOLS = [
    "IONQ",
    "RGTI",
    "QUBT",
    "ARQQ",
    "BITF",
    "RIOT",
    "LAZR",
    "FCEL",
    "WKHS",
]

ALL_SYMBOLS = [
    "SPY",
    "QQQ",
    "AAPL",
    "MSFT",
    "GOOGL",
    "AMZN",
    "TSLA",
    "NVDA",
    "META",
    "AMD",
    "TQQQ",
    "SQQQ",
    "SOXL",
    "SOXS",
    "UPRO",
    "SPXS",
    "TNA",
    "TZA",
    "GLD",
    "SLV",
    "USO",
    "UNG",
    "UVXY",
    "XLE",
    "XLF",
    "ARKK",
]

CRYPTO_SYMBOLS = [
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",
    "ADA-USD",
    "XRP-USD",
    "DOGE-USD",
    "AVAX-USD",
    "LINK-USD",
    "DOT-USD",
    "ATOM-USD",
]

VIX_REGIMES = {
    "PANIC": (35, 100),
    "ELEVATED": (25, 35),
    "NORMAL": (15, 25),
    "LOW": (12, 15),
    "COMPLACENT": (0, 12),
}

# =============================================================================
# UTILITIES
# =============================================================================


def calculate_adx(df, period: int = 14):
    """Calculate ADX indicator."""
    high_col = "high" if "high" in df.columns else "High"
    low_col = "low" if "low" in df.columns else "Low"
    close_col = "close" if "close" in df.columns else "Close"

    high = df[high_col]
    low = df[low_col]
    close = df[close_col]

    tr1 = high - low
    tr2 = abs(high - close.shift(1))
    tr3 = abs(low - close.shift(1))
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

    up_move = high - high.shift(1)
    down_move = low.shift(1) - low

    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0)

    atr = tr.rolling(window=period).mean()
    plus_di = 100 * pd.Series(plus_dm).rolling(window=period).mean() / atr
    minus_di = 100 * pd.Series(minus_dm).rolling(window=period).mean() / atr

    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = dx.rolling(window=period).mean()

    return adx


def get_market_regime(adx_value: float) -> str:
    """Classify ADX value."""
    if adx_value >= 40:
        return "STRONG_TREND"
    elif adx_value >= 25:
        return "TRENDING"
    elif adx_value >= 15:
        return "CHOPPY"
    else:
        return "RANGING"


def get_vix_regime(vix_value: float) -> str:
    """Classify VIX value."""
    for regime, (low, high) in VIX_REGIMES.items():
        if low <= vix_value < high:
            return regime
    return "PANIC" if vix_value >= 35 else "COMPLACENT"


def get_trend_direction(df, lookback: int = 20) -> str:
    """Determine trend direction."""
    close_col = "close" if "close" in df.columns else "Close"
    close = df[close_col]

    if len(close) < lookback:
        return "NEUTRAL"

    change_pct = (close.iloc[-1] - close.iloc[-lookback]) / close.iloc[-lookback] * 100

    if change_pct > 5:
        return "BULLISH"
    elif change_pct < -5:
        return "BEARISH"
    return "NEUTRAL"


# =============================================================================
# REGIME MODE (ADX)
# =============================================================================


def analyze_regime(
    symbols: List[str] = None,
    days: int = 90,
    min_score: int = 35,
    as_json: bool = False,
) -> Dict:
    """Analyze strategy performance by ADX regime."""
    if symbols is None:
        symbols = VALIDATED_SYMBOLS

    from src.market_data.live_fetcher import LiveMarketFetcher
    from src.signals.unified_scorer import UnifiedSignalScorer

    regime_stats = defaultdict(lambda: {"wins": 0, "losses": 0, "pnl": []})
    trend_stats = defaultdict(lambda: {"wins": 0, "losses": 0, "pnl": []})

    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    print(f"Analyzing ADX regimes for {len(symbols)} symbols...")

    for symbol in symbols:
        print(f"  {symbol}...", end=" ", flush=True)
        try:
            df = fetcher.get_intraday_data(symbol, interval="15m", days=days)
            if df is None or len(df) < 100:
                print("skip")
                continue

            close_col = "close" if "close" in df.columns else "Close"
            adx = calculate_adx(df)
            count = 0

            for i in range(100, len(df) - 20):
                subset = df.iloc[: i + 1]
                signal = scorer.generate_signal(subset, symbol)

                if abs(signal.score) < min_score:
                    continue

                current_adx = (
                    adx.iloc[i] if i < len(adx) and not pd.isna(adx.iloc[i]) else 20
                )
                regime = get_market_regime(current_adx)
                trend = get_trend_direction(df.iloc[: i + 1])

                entry = df[close_col].iloc[i]
                future = df[close_col].iloc[i + 1 : i + 21]
                if len(future) < 20:
                    continue

                exit_price = future.iloc[-1]
                is_long = signal.score > 0
                pnl = (
                    (exit_price - entry) / entry * 100
                    if is_long
                    else (entry - exit_price) / entry * 100
                ) - 0.12
                is_win = pnl > 0

                if is_win:
                    regime_stats[regime]["wins"] += 1
                    trend_stats[trend]["wins"] += 1
                else:
                    regime_stats[regime]["losses"] += 1
                    trend_stats[trend]["losses"] += 1

                regime_stats[regime]["pnl"].append(pnl)
                trend_stats[trend]["pnl"].append(pnl)
                count += 1

            print(f"{count} signals")
        except Exception as e:
            print(f"error: {e}")

    result = {"regime": {}, "trend": {}}

    for regime in ["RANGING", "CHOPPY", "TRENDING", "STRONG_TREND"]:
        stats = regime_stats[regime]
        total = stats["wins"] + stats["losses"]
        if total >= 10:
            result["regime"][regime] = {
                "trades": total,
                "win_rate": stats["wins"] / total * 100,
                "avg_pnl": np.mean(stats["pnl"]) if stats["pnl"] else 0,
            }

    for trend in ["BULLISH", "NEUTRAL", "BEARISH"]:
        stats = trend_stats[trend]
        total = stats["wins"] + stats["losses"]
        if total >= 10:
            result["trend"][trend] = {
                "trades": total,
                "win_rate": stats["wins"] / total * 100,
                "avg_pnl": np.mean(stats["pnl"]) if stats["pnl"] else 0,
            }

    if as_json:
        print(json.dumps(result, indent=2))
        return result

    print("\n" + "=" * 60)
    print("ADX REGIME ANALYSIS")
    print("=" * 60)

    print(
        f"\n{'Regime':<15} {'ADX':>10} {'Trades':>8} {'Win Rate':>10} {'Avg P&L':>10}"
    )
    print("-" * 60)
    adx_ranges = {
        "RANGING": "<15",
        "CHOPPY": "15-25",
        "TRENDING": "25-40",
        "STRONG_TREND": ">40",
    }
    for regime, data in result["regime"].items():
        ind = (
            " <- BEST"
            if data["win_rate"] >= 60
            else " <- AVOID"
            if data["win_rate"] < 50
            else ""
        )
        print(
            f"{regime:<15} {adx_ranges.get(regime, ''):>10} {data['trades']:>8} {data['win_rate']:>9.1f}% {data['avg_pnl']:>9.2f}%{ind}"
        )

    print(f"\n{'Trend':<15} {'Trades':>8} {'Win Rate':>10} {'Avg P&L':>10}")
    print("-" * 60)
    for trend, data in result["trend"].items():
        ind = (
            " <- BEST"
            if data["win_rate"] >= 60
            else " <- AVOID"
            if data["win_rate"] < 50
            else ""
        )
        print(
            f"{trend:<15} {data['trades']:>8} {data['win_rate']:>9.1f}% {data['avg_pnl']:>9.2f}%{ind}"
        )

    print("=" * 60)
    return result


# =============================================================================
# VIX MODE
# =============================================================================


def analyze_vix(
    symbols: List[str] = None,
    days: int = 90,
    min_score: int = 25,
    as_json: bool = False,
) -> Dict:
    """Analyze strategy performance by VIX regime."""
    if symbols is None:
        symbols = VALIDATED_SYMBOLS

    from src.market_data.live_fetcher import LiveMarketFetcher
    from src.signals.unified_scorer import UnifiedSignalScorer

    # Fetch VIX
    print("Fetching VIX data...")
    vix = yf.Ticker("^VIX")
    vix_df = vix.history(period=f"{days}d")
    if vix_df.empty:
        print("Error: Could not fetch VIX")
        return {}

    current_vix = vix_df["Close"].iloc[-1]
    current_regime = get_vix_regime(current_vix)

    print(f"Current VIX: {current_vix:.2f} ({current_regime})")

    regime_stats = defaultdict(lambda: {"wins": 0, "losses": 0, "pnl": []})

    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    for symbol in symbols:
        print(f"  {symbol}...", end=" ", flush=True)
        try:
            df = fetcher.get_intraday_data(symbol, interval="15m", days=days)
            if df is None or len(df) < 100:
                print("skip")
                continue

            close_col = "close" if "close" in df.columns else "Close"
            count = 0

            for i in range(100, len(df) - 20):
                subset = df.iloc[: i + 1]
                signal = scorer.generate_signal(subset, symbol)

                if abs(signal.score) < min_score:
                    continue

                day_offset = i // 26
                vix_value = (
                    vix_df["Close"].iloc[-(day_offset + 1)]
                    if day_offset < len(vix_df)
                    else current_vix
                )
                regime = get_vix_regime(vix_value)

                entry = df[close_col].iloc[i]
                future = df[close_col].iloc[i + 1 : i + 21]
                if len(future) < 20:
                    continue

                exit_price = future.iloc[-1]
                is_long = signal.score > 0
                pnl = (
                    (exit_price - entry) / entry * 100
                    if is_long
                    else (entry - exit_price) / entry * 100
                ) - 0.12
                is_win = pnl > 0

                if is_win:
                    regime_stats[regime]["wins"] += 1
                else:
                    regime_stats[regime]["losses"] += 1
                regime_stats[regime]["pnl"].append(pnl)
                count += 1

            print(f"{count} signals")
        except Exception as e:
            print(f"error: {e}")

    result = {
        "current_vix": current_vix,
        "current_regime": current_regime,
        "regimes": {},
    }

    for regime in ["COMPLACENT", "LOW", "NORMAL", "ELEVATED", "PANIC"]:
        stats = regime_stats[regime]
        total = stats["wins"] + stats["losses"]
        if total >= 5:
            result["regimes"][regime] = {
                "trades": total,
                "win_rate": stats["wins"] / total * 100,
                "avg_pnl": np.mean(stats["pnl"]) if stats["pnl"] else 0,
            }

    if as_json:
        print(json.dumps(result, indent=2))
        return result

    print("\n" + "=" * 60)
    print("VIX REGIME ANALYSIS")
    print("=" * 60)

    print(
        f"\n{'Regime':<12} {'VIX Range':>12} {'Trades':>8} {'Win Rate':>10} {'Avg P&L':>10}"
    )
    print("-" * 60)
    for regime, data in result["regimes"].items():
        vix_range = f"{VIX_REGIMES[regime][0]}-{VIX_REGIMES[regime][1]}"
        ind = (
            " <- BEST"
            if data["win_rate"] >= 65
            else " <- AVOID"
            if data["win_rate"] < 55
            else ""
        )
        print(
            f"{regime:<12} {vix_range:>12} {data['trades']:>8} {data['win_rate']:>9.1f}% {data['avg_pnl']:>9.2f}%{ind}"
        )

    print(f"\nCurrent: VIX {current_vix:.2f} ({current_regime})")
    if current_regime in result["regimes"]:
        wr = result["regimes"][current_regime]["win_rate"]
        if wr >= 65:
            print("-> FAVORABLE conditions")
        elif wr >= 55:
            print("-> NEUTRAL conditions")
        else:
            print("-> UNFAVORABLE conditions")

    print("=" * 60)
    return result


# =============================================================================
# VOLATILITY MODE
# =============================================================================


def calculate_volatility(symbol: str, period: int = 20) -> Optional[Dict]:
    """Calculate volatility metrics."""
    try:
        ticker = yf.Ticker(symbol)
        data = ticker.history(period="60d")
        if data.empty or len(data) < period:
            return None

        close = data["Close"]
        high = data["High"]
        low = data["Low"]
        volume = data["Volume"]
        current_price = close.iloc[-1]

        # ATR
        tr1 = high - low
        tr2 = abs(high - close.shift(1))
        tr3 = abs(low - close.shift(1))
        true_range = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        atr = true_range.rolling(period).mean().iloc[-1]
        atr_pct = (atr / current_price) * 100

        # BB Width
        sma20 = close.rolling(20).mean()
        std20 = close.rolling(20).std()
        bb_width = ((std20 * 4) / sma20 * 100).iloc[-1]

        # Volume ratio
        avg_vol = volume.tail(20).mean()
        recent_vol = volume.tail(5).mean()
        vol_ratio = recent_vol / avg_vol if avg_vol > 0 else 1

        # Vol trend
        returns = close.pct_change().dropna()
        old_vol = returns.tail(20).head(10).std()
        new_vol = returns.tail(10).std()
        vol_trend = (
            "EXPANDING"
            if new_vol > old_vol * 1.2
            else "CONTRACTING"
            if new_vol < old_vol * 0.8
            else "STABLE"
        )

        vol_level = (
            "VERY_HIGH"
            if atr_pct > 4
            else "HIGH"
            if atr_pct > 2.5
            else "MODERATE"
            if atr_pct > 1.5
            else "LOW"
        )

        return {
            "symbol": symbol,
            "price": current_price,
            "atr_pct": atr_pct,
            "bb_width": bb_width,
            "volume_ratio": vol_ratio,
            "vol_trend": vol_trend,
            "vol_level": vol_level,
        }
    except Exception:
        return None


def scan_volatility(
    symbols: List[str],
    min_atr: float = 0,
    sort_by: str = "atr",
    top_n: int = 20,
    as_json: bool = False,
) -> List[Dict]:
    """Scan for high volatility symbols."""
    results = []

    print(f"Scanning {len(symbols)} symbols...")

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = {executor.submit(calculate_volatility, s): s for s in symbols}
        for future in as_completed(futures):
            result = future.result()
            if result and result["atr_pct"] >= min_atr:
                results.append(result)

    # Sort
    if sort_by == "bb":
        results.sort(key=lambda x: x["bb_width"], reverse=True)
    elif sort_by == "volume":
        results.sort(key=lambda x: x["volume_ratio"], reverse=True)
    else:
        results.sort(key=lambda x: x["atr_pct"], reverse=True)

    results = results[:top_n]

    if as_json:
        print(json.dumps(results, indent=2, default=str))
        return results

    print("\n" + "=" * 70)
    print(f"VOLATILITY SCANNER - Top {len(results)}")
    print("=" * 70)

    print(
        f"\n{'Symbol':<10} {'Price':>10} {'ATR%':>8} {'BBW%':>8} {'VolRatio':>8} {'Level':<10} {'Trend':<12}"
    )
    print("-" * 70)

    for r in results:
        print(
            f"{r['symbol']:<10} ${r['price']:>9.2f} {r['atr_pct']:>7.2f}% {r['bb_width']:>7.2f}% {r['volume_ratio']:>7.1f}x {r['vol_level']:<10} {r['vol_trend']:<12}"
        )

    # Hot opportunities
    hot = [
        r
        for r in results
        if r["vol_level"] in ["VERY_HIGH", "HIGH"] and r["vol_trend"] == "EXPANDING"
    ]
    if hot:
        print("\nHot Opportunities:")
        for h in hot[:3]:
            print(f"  {h['symbol']}: {h['atr_pct']:.2f}% ATR, expanding")

    print("=" * 70)
    return results


# =============================================================================
# HOURS MODE
# =============================================================================


def analyze_hours(days: int = None, symbol: str = None, as_json: bool = False) -> Dict:
    """Analyze best trading hours."""
    if not PAPER_DB.exists():
        print("No trade history. Run paper trading first.")
        return {}

    trades = []
    try:
        with sqlite3.connect(PAPER_DB) as conn:
            conn.row_factory = sqlite3.Row
            query = "SELECT * FROM positions WHERE status != 'open' AND entry_time IS NOT NULL"
            params = []
            if days:
                cutoff = (datetime.now() - timedelta(days=days)).isoformat()
                query += " AND entry_time > ?"
                params.append(cutoff)
            if symbol:
                query += " AND symbol = ?"
                params.append(symbol.upper())
            rows = conn.execute(query, params).fetchall()
            trades = [dict(row) for row in rows]
    except Exception:
        pass

    if not trades:
        print("No trades found")
        return {}

    hour_stats = defaultdict(lambda: {"count": 0, "wins": 0, "pnl": 0.0})
    day_stats = defaultdict(lambda: {"count": 0, "wins": 0, "pnl": 0.0})

    day_names = [
        "Monday",
        "Tuesday",
        "Wednesday",
        "Thursday",
        "Friday",
        "Saturday",
        "Sunday",
    ]

    for trade in trades:
        entry_time = trade.get("entry_time", "")
        if not entry_time:
            continue
        try:
            if "T" in entry_time:
                hour = int(entry_time.split("T")[1][:2])
                date_str = entry_time.split("T")[0]
            else:
                hour = int(entry_time.split(" ")[1][:2])
                date_str = entry_time.split(" ")[0]

            dt = datetime.strptime(date_str, "%Y-%m-%d")
            day_name = day_names[dt.weekday()]

            pnl = trade.get("pnl", 0) or 0

            hour_stats[hour]["count"] += 1
            hour_stats[hour]["pnl"] += pnl
            if pnl > 0:
                hour_stats[hour]["wins"] += 1

            day_stats[day_name]["count"] += 1
            day_stats[day_name]["pnl"] += pnl
            if pnl > 0:
                day_stats[day_name]["wins"] += 1
        except Exception:
            continue

    result = {"by_hour": {}, "by_day": {}}

    for h, stats in hour_stats.items():
        if stats["count"] >= 2:
            result["by_hour"][h] = {
                "trades": stats["count"],
                "win_rate": stats["wins"] / stats["count"] * 100,
                "pnl": stats["pnl"],
            }

    for d, stats in day_stats.items():
        if stats["count"] >= 1:
            result["by_day"][d] = {
                "trades": stats["count"],
                "win_rate": stats["wins"] / stats["count"] * 100
                if stats["count"] > 0
                else 0,
                "pnl": stats["pnl"],
            }

    if as_json:
        print(json.dumps(result, indent=2))
        return result

    print("\n" + "=" * 60)
    print(f"BEST TRADING HOURS ({len(trades)} trades)")
    print("=" * 60)

    print(f"\n{'Hour':<8} {'Trades':>8} {'Win Rate':>10} {'P&L':>12}")
    print("-" * 60)

    for hour in sorted(result["by_hour"].keys()):
        data = result["by_hour"][hour]
        ind = (
            " <- BEST"
            if data["win_rate"] >= 60
            else " <- AVOID"
            if data["win_rate"] <= 40
            else ""
        )
        print(
            f"{hour:02d}:00   {data['trades']:>8} {data['win_rate']:>9.1f}% ${data['pnl']:>10.2f}{ind}"
        )

    print(f"\n{'Day':<12} {'Trades':>8} {'Win Rate':>10} {'P&L':>12}")
    print("-" * 60)

    for day in ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]:
        if day in result["by_day"]:
            data = result["by_day"][day]
            ind = (
                " <- BEST"
                if data["win_rate"] >= 60
                else " <- AVOID"
                if data["win_rate"] <= 40
                else ""
            )
            print(
                f"{day:<12} {data['trades']:>8} {data['win_rate']:>9.1f}% ${data['pnl']:>10.2f}{ind}"
            )

    print("=" * 60)
    return result


# =============================================================================
# INTRADAY MODE
# =============================================================================


def analyze_intraday(
    symbols: List[str] = None,
    days: int = 30,
    min_score: int = 25,
    as_json: bool = False,
) -> Dict:
    """Analyze intraday patterns."""
    if symbols is None:
        symbols = VALIDATED_SYMBOLS

    from src.market_data.live_fetcher import LiveMarketFetcher
    from src.signals.unified_scorer import UnifiedSignalScorer

    hour_stats = defaultdict(lambda: {"wins": 0, "losses": 0, "total": 0})
    session_stats = defaultdict(lambda: {"wins": 0, "losses": 0})

    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    print(f"Analyzing intraday for {len(symbols)} symbols...")

    for symbol in symbols:
        print(f"  {symbol}...", end=" ", flush=True)
        try:
            df = fetcher.get_intraday_data(symbol, interval="5m", days=days)
            if df is None or len(df) < 100:
                print("skip")
                continue

            close_col = "close" if "close" in df.columns else "Close"
            count = 0

            for i in range(100, len(df) - 20):
                subset = df.iloc[: i + 1]
                signal = scorer.generate_signal(subset, symbol)

                if abs(signal.score) < min_score:
                    continue

                entry_time = df.index[i]
                entry = df[close_col].iloc[i]
                future = df[close_col].iloc[i + 1 : i + 21]
                if len(future) < 20:
                    continue

                exit_price = future.iloc[-1]
                is_long = signal.score > 0
                pnl = (
                    (exit_price - entry) / entry * 100
                    if is_long
                    else (entry - exit_price) / entry * 100
                )
                is_win = pnl > 0.12

                hour = entry_time.hour
                hour_stats[hour]["total"] += 1
                if is_win:
                    hour_stats[hour]["wins"] += 1
                else:
                    hour_stats[hour]["losses"] += 1

                # Session
                session = (
                    "Open"
                    if hour < 10
                    else "Morning"
                    if hour < 12
                    else "Midday"
                    if hour < 14
                    else "Afternoon"
                )
                if is_win:
                    session_stats[session]["wins"] += 1
                else:
                    session_stats[session]["losses"] += 1

                count += 1

            print(f"{count} signals")
        except Exception as e:
            print(f"error: {e}")

    result = {"by_hour": {}, "by_session": {}}

    for hour, stats in hour_stats.items():
        total = stats["total"]
        if total >= 10:
            result["by_hour"][hour] = {
                "trades": total,
                "win_rate": (stats["wins"] / total) * 100,
            }

    for session, stats in session_stats.items():
        total = stats["wins"] + stats["losses"]
        if total >= 10:
            result["by_session"][session] = {
                "trades": total,
                "win_rate": (stats["wins"] / total) * 100,
            }

    if as_json:
        print(json.dumps(result, indent=2))
        return result

    print("\n" + "=" * 60)
    print("INTRADAY PATTERN ANALYSIS")
    print("=" * 60)

    print(f"\n{'Hour':>6} {'Trades':>8} {'Win Rate':>10}")
    print("-" * 60)

    for hour in sorted(result["by_hour"].keys()):
        data = result["by_hour"][hour]
        ind = (
            " <- BEST"
            if data["win_rate"] >= 60
            else " <- AVOID"
            if data["win_rate"] < 50
            else ""
        )
        print(f"{hour:02d}:00  {data['trades']:>8} {data['win_rate']:>9.1f}%{ind}")

    print(f"\n{'Session':<12} {'Trades':>8} {'Win Rate':>10}")
    print("-" * 60)

    for session, data in result["by_session"].items():
        ind = " <- BEST" if data["win_rate"] >= 60 else ""
        print(f"{session:<12} {data['trades']:>8} {data['win_rate']:>9.1f}%{ind}")

    print("=" * 60)
    return result


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="Unified market analysis",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  (default)     Quick VIX check
  regime        ADX regime analysis
  vix           VIX regime analysis
  volatility    Find high-vol symbols
  hours         Best trading hours
  intraday      Intraday patterns

Examples:
  python analysis/market.py                    # Quick VIX
  python analysis/market.py regime             # ADX regimes
  python analysis/market.py vix                # VIX regimes
  python analysis/market.py volatility         # Volatility scan
  python analysis/market.py volatility --crypto  # Crypto volatility
  python analysis/market.py hours              # Best hours
  python analysis/market.py intraday           # Intraday patterns
        """,
    )

    parser.add_argument(
        "mode",
        nargs="?",
        default="vix",
        choices=["vix", "regime", "volatility", "hours", "intraday"],
        help="Analysis mode",
    )
    parser.add_argument("--symbol", "-s", help="Specific symbol")
    parser.add_argument("--days", "-d", type=int, default=90)
    parser.add_argument("--min-score", "-m", type=int, default=25)
    parser.add_argument("--crypto", "-c", action="store_true", help="Crypto symbols")
    parser.add_argument("--all", "-a", action="store_true", help="All symbols")
    parser.add_argument("--min-vol", type=float, default=0, help="Min ATR%%")
    parser.add_argument("--sort", choices=["atr", "bb", "volume"], default="atr")
    parser.add_argument("--top", "-n", type=int, default=20)
    parser.add_argument("--json", "-j", action="store_true")

    args = parser.parse_args()

    if not DEPS_AVAILABLE:
        print("Error: pandas, numpy, yfinance required")
        return

    # Determine symbols
    if args.symbol:
        symbols = [args.symbol]
    elif args.crypto:
        symbols = CRYPTO_SYMBOLS
    elif args.all:
        symbols = list(set(ALL_SYMBOLS + CRYPTO_SYMBOLS))
    else:
        symbols = VALIDATED_SYMBOLS

    if args.mode == "regime":
        analyze_regime(symbols, args.days, args.min_score, args.json)
    elif args.mode == "vix":
        analyze_vix(symbols, args.days, args.min_score, args.json)
    elif args.mode == "volatility":
        if args.crypto:
            symbols = CRYPTO_SYMBOLS
        elif args.all:
            symbols = list(set(ALL_SYMBOLS + CRYPTO_SYMBOLS))
        else:
            symbols = ALL_SYMBOLS
        scan_volatility(symbols, args.min_vol, args.sort, args.top, args.json)
    elif args.mode == "hours":
        analyze_hours(args.days, args.symbol, args.json)
    elif args.mode == "intraday":
        analyze_intraday(symbols, args.days, args.min_score, args.json)


if __name__ == "__main__":
    main()
