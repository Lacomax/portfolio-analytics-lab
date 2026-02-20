#!/usr/bin/env python3
"""
Test multiple trading strategies on crypto to find profitable ones.
"""

import pandas as pd
import yfinance as yf


def calculate_indicators(df):
    """Calculate all indicators."""
    close = df["close"]
    high = df["high"]
    low = df["low"]

    # RSI
    delta = close.diff()
    gain = delta.where(delta > 0, 0).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
    rs = gain / loss
    df["rsi"] = 100 - (100 / (1 + rs))

    # Bollinger Bands
    df["bb_ma"] = close.rolling(20).mean()
    df["bb_std"] = close.rolling(20).std()
    df["bb_upper"] = df["bb_ma"] + 2 * df["bb_std"]
    df["bb_lower"] = df["bb_ma"] - 2 * df["bb_std"]

    # ATR
    tr = pd.concat(
        [high - low, abs(high - close.shift()), abs(low - close.shift())], axis=1
    ).max(axis=1)
    df["atr"] = tr.rolling(14).mean()

    # EMAs
    df["ema9"] = close.ewm(span=9).mean()
    df["ema21"] = close.ewm(span=21).mean()
    df["ema50"] = close.ewm(span=50).mean()

    # Donchian Channels (for breakout)
    df["dc_high"] = high.rolling(20).max()
    df["dc_low"] = low.rolling(20).min()

    # Volume
    df["vol_ma"] = df["volume"].rolling(20).mean()

    # Stochastic
    low_14 = low.rolling(14).min()
    high_14 = high.rolling(14).max()
    df["stoch_k"] = 100 * (close - low_14) / (high_14 - low_14)
    df["stoch_d"] = df["stoch_k"].rolling(3).mean()

    return df


def backtest_strategy(df, strategy_func, stop_mult=1.5, target_mult=2.0, min_bars=50):
    """Generic backtest function."""
    initial_capital = 100000
    capital = initial_capital
    position = None
    trades = []
    position_pct = 0.10
    cost_pct = 0.12
    max_bars = 20  # Max holding period

    for i in range(min_bars, len(df)):
        row = df.iloc[i]

        # Check position exit
        if position:
            bars_held = i - position["bar"]
            exit_signal = False
            pnl = 0

            if position["type"] == "long":
                if row["close"] <= position["stop"]:
                    exit_signal = True
                    pnl = (row["close"] - position["entry"]) / position[
                        "entry"
                    ] * 100 - cost_pct
                elif row["close"] >= position["target"]:
                    exit_signal = True
                    pnl = (row["close"] - position["entry"]) / position[
                        "entry"
                    ] * 100 - cost_pct
                elif bars_held >= max_bars:
                    exit_signal = True
                    pnl = (row["close"] - position["entry"]) / position[
                        "entry"
                    ] * 100 - cost_pct
            else:
                if row["close"] >= position["stop"]:
                    exit_signal = True
                    pnl = (position["entry"] - row["close"]) / position[
                        "entry"
                    ] * 100 - cost_pct
                elif row["close"] <= position["target"]:
                    exit_signal = True
                    pnl = (position["entry"] - row["close"]) / position[
                        "entry"
                    ] * 100 - cost_pct
                elif bars_held >= max_bars:
                    exit_signal = True
                    pnl = (position["entry"] - row["close"]) / position[
                        "entry"
                    ] * 100 - cost_pct

            if exit_signal:
                trades.append({"pnl": pnl})
                capital += position["value"] * pnl / 100
                position = None

        # Check entry
        if position is None:
            signal = strategy_func(
                df.iloc[: i + 1],
                row,
                df.iloc[i - 1] if i > 0 else row,
                stop_mult,
                target_mult,
            )
            if signal:
                position = {
                    "type": signal["type"],
                    "entry": row["close"],
                    "stop": signal["stop"],
                    "target": signal["target"],
                    "value": capital * position_pct,
                    "bar": i,
                }

    if not trades:
        return 0, 0, 0

    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] <= 0]

    win_rate = len(wins) / len(trades) * 100
    total_profit = sum(t["pnl"] for t in wins)
    total_loss = abs(sum(t["pnl"] for t in losses))
    pf = total_profit / total_loss if total_loss > 0 else 0

    return len(trades), win_rate, pf


# Strategy definitions
def mean_reversion_tight(data, row, prev, stop_mult, target_mult):
    if pd.isna(row["rsi"]) or pd.isna(row["atr"]):
        return None
    atr = row["atr"]
    if row["rsi"] < 25 and row["close"] < row["bb_lower"]:
        return {
            "type": "long",
            "stop": row["close"] - atr * stop_mult,
            "target": row["close"] + atr * target_mult,
        }
    elif row["rsi"] > 75 and row["close"] > row["bb_upper"]:
        return {
            "type": "short",
            "stop": row["close"] + atr * stop_mult,
            "target": row["close"] - atr * target_mult,
        }
    return None


def breakout_strategy(data, row, prev, stop_mult, target_mult):
    if pd.isna(row["atr"]) or pd.isna(row["dc_high"]) or pd.isna(prev["dc_high"]):
        return None
    atr = row["atr"]
    if row["close"] > prev["dc_high"] and row["volume"] > row["vol_ma"] * 1.5:
        return {
            "type": "long",
            "stop": row["close"] - atr * stop_mult,
            "target": row["close"] + atr * target_mult,
        }
    elif row["close"] < prev["dc_low"] and row["volume"] > row["vol_ma"] * 1.5:
        return {
            "type": "short",
            "stop": row["close"] + atr * stop_mult,
            "target": row["close"] - atr * target_mult,
        }
    return None


def ema_crossover(data, row, prev, stop_mult, target_mult):
    if pd.isna(row["ema9"]) or pd.isna(row["ema21"]) or pd.isna(row["atr"]):
        return None
    atr = row["atr"]
    if prev["ema9"] < prev["ema21"] and row["ema9"] > row["ema21"] and row["rsi"] < 65:
        return {
            "type": "long",
            "stop": row["close"] - atr * stop_mult,
            "target": row["close"] + atr * target_mult,
        }
    elif (
        prev["ema9"] > prev["ema21"] and row["ema9"] < row["ema21"] and row["rsi"] > 35
    ):
        return {
            "type": "short",
            "stop": row["close"] + atr * stop_mult,
            "target": row["close"] - atr * target_mult,
        }
    return None


def rsi_extremes(data, row, prev, stop_mult, target_mult):
    if pd.isna(row["rsi"]) or pd.isna(row["atr"]):
        return None
    atr = row["atr"]
    if row["rsi"] < 20:
        return {
            "type": "long",
            "stop": row["close"] - atr * stop_mult,
            "target": row["close"] + atr * target_mult,
        }
    elif row["rsi"] > 80:
        return {
            "type": "short",
            "stop": row["close"] + atr * stop_mult,
            "target": row["close"] - atr * target_mult,
        }
    return None


def bb_bounce(data, row, prev, stop_mult, target_mult):
    if pd.isna(row["bb_lower"]) or pd.isna(row["atr"]):
        return None
    atr = row["atr"]
    if row["close"] < row["bb_lower"] * 1.01 and row["rsi"] < 40:
        return {
            "type": "long",
            "stop": row["close"] - atr * stop_mult,
            "target": row["bb_ma"],
        }
    elif row["close"] > row["bb_upper"] * 0.99 and row["rsi"] > 60:
        return {
            "type": "short",
            "stop": row["close"] + atr * stop_mult,
            "target": row["bb_ma"],
        }
    return None


def stoch_crossover(data, row, prev, stop_mult, target_mult):
    if pd.isna(row["stoch_k"]) or pd.isna(row["stoch_d"]) or pd.isna(row["atr"]):
        return None
    atr = row["atr"]
    # Bullish: K crosses above D in oversold
    if (
        prev["stoch_k"] < prev["stoch_d"]
        and row["stoch_k"] > row["stoch_d"]
        and row["stoch_k"] < 30
    ):
        return {
            "type": "long",
            "stop": row["close"] - atr * stop_mult,
            "target": row["close"] + atr * target_mult,
        }
    # Bearish: K crosses below D in overbought
    elif (
        prev["stoch_k"] > prev["stoch_d"]
        and row["stoch_k"] < row["stoch_d"]
        and row["stoch_k"] > 70
    ):
        return {
            "type": "short",
            "stop": row["close"] + atr * stop_mult,
            "target": row["close"] - atr * target_mult,
        }
    return None


def trend_pullback(data, row, prev, stop_mult, target_mult):
    """Enter on pullback in trend direction."""
    if (
        pd.isna(row["ema21"])
        or pd.isna(row["ema50"])
        or pd.isna(row["atr"])
        or pd.isna(row["rsi"])
    ):
        return None
    atr = row["atr"]
    # Uptrend: EMA21 > EMA50, price pulled back to EMA21, RSI oversold-ish
    if (
        row["ema21"] > row["ema50"]
        and row["close"] < row["ema21"] * 1.01
        and row["close"] > row["ema50"]
        and row["rsi"] < 45
    ):
        return {
            "type": "long",
            "stop": row["close"] - atr * stop_mult,
            "target": row["close"] + atr * target_mult,
        }
    # Downtrend: EMA21 < EMA50, price bounced to EMA21, RSI overbought-ish
    elif (
        row["ema21"] < row["ema50"]
        and row["close"] > row["ema21"] * 0.99
        and row["close"] < row["ema50"]
        and row["rsi"] > 55
    ):
        return {
            "type": "short",
            "stop": row["close"] + atr * stop_mult,
            "target": row["close"] - atr * target_mult,
        }
    return None


def run_symbol_backtest(symbol, days=60, interval="5m"):
    """Test all strategies on a symbol."""
    print(f"\n{'=' * 60}")
    print(f"TESTING: {symbol}")
    print("=" * 60)

    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=f"{days}d", interval=interval)
        if df.empty or len(df) < 100:
            print(f"  Not enough data ({len(df)} bars)")
            return []
        df.columns = [c.lower() for c in df.columns]
        df = calculate_indicators(df)
        print(f"Data: {len(df)} bars")
    except Exception as e:
        print(f"  Error fetching data: {e}")
        return []

    strategies = [
        ("Mean Rev Tight", mean_reversion_tight),
        ("Donchian Breakout", breakout_strategy),
        ("EMA Cross + RSI", ema_crossover),
        ("RSI Extremes", rsi_extremes),
        ("BB Bounce", bb_bounce),
        ("Stoch Crossover", stoch_crossover),
        ("Trend Pullback", trend_pullback),
    ]

    # Also test different stop/target combinations
    params = [
        (1.0, 1.5),  # Tight
        (1.5, 2.0),  # Medium
        (2.0, 3.0),  # Wide
    ]

    print(f"\n{'Strategy':<20} {'Stop/Tgt':<10} {'Trades':>8} {'WR':>8} {'PF':>8}")
    print("-" * 60)

    results = []
    for name, func in strategies:
        for stop, target in params:
            trades, wr, pf = backtest_strategy(df, func, stop, target)
            if trades > 10:  # Minimum trades
                results.append(
                    {
                        "symbol": symbol,
                        "strategy": name,
                        "params": f"{stop}/{target}",
                        "trades": trades,
                        "win_rate": wr,
                        "pf": pf,
                    }
                )
                status = "**GOOD**" if wr >= 55 and pf >= 1.0 else ""
                print(
                    f"{name:<20} {stop}/{target:<8} {trades:>8} {wr:>7.1f}% {pf:>8.2f} {status}"
                )

    return results


if __name__ == "__main__":
    all_results = []

    # Test crypto
    crypto = ["BTC-USD", "ETH-USD", "SOL-USD"]
    for sym in crypto:
        results = run_symbol_backtest(sym)
        all_results.extend(results)

    # Test forex (24/5)
    forex = ["EURUSD=X", "GBPUSD=X", "USDJPY=X"]
    for sym in forex:
        results = run_symbol_backtest(sym, days=30, interval="15m")
        all_results.extend(results)

    # Summary
    print("\n" + "=" * 60)
    print("PROFITABLE COMBINATIONS (WR >= 55% AND PF >= 1.0)")
    print("=" * 60)

    profitable = [r for r in all_results if r["win_rate"] >= 55 and r["pf"] >= 1.0]
    profitable.sort(key=lambda x: x["win_rate"], reverse=True)

    if profitable:
        for r in profitable[:15]:
            print(
                f"{r['symbol']:<12} {r['strategy']:<20} {r['params']:<8} WR:{r['win_rate']:5.1f}% PF:{r['pf']:.2f}"
            )
    else:
        print("No profitable combinations found with current strategies.")
        print("\nBest results found:")
        all_results.sort(key=lambda x: x["win_rate"], reverse=True)
        for r in all_results[:10]:
            print(
                f"{r['symbol']:<12} {r['strategy']:<20} {r['params']:<8} WR:{r['win_rate']:5.1f}% PF:{r['pf']:.2f}"
            )
