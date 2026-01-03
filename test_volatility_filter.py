#!/usr/bin/env python3
"""
Test if filtering by volatility improves profitability.
Hypothesis: Only trade when ATR% is above a threshold.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

import pandas as pd
import yfinance as yf
from backtest_signals import SignalBacktester


def analyze_trades_by_volatility(symbol: str, days: int = 30):
    """Analyze how trade performance varies with volatility."""

    # Run backtest and get trades
    bt = SignalBacktester(
        position_size_pct=0.15,
        adaptive_sizing=True,
        realistic_costs=True,
        trail_activation_pct=0.5
    )
    result = bt.run_backtest(symbol, days=days)

    if not result.trades:
        print(f"No trades for {symbol}")
        return

    # Get price data to calculate ATR at each trade
    ticker = yf.Ticker(symbol)
    df = ticker.history(period=f"{days}d", interval="5m")

    # Calculate ATR%
    df['tr'] = pd.concat([
        df['High'] - df['Low'],
        abs(df['High'] - df['Close'].shift(1)),
        abs(df['Low'] - df['Close'].shift(1))
    ], axis=1).max(axis=1)
    df['atr'] = df['tr'].rolling(14).mean()
    df['atr_pct'] = df['atr'] / df['Close'] * 100

    # Categorize trades by ATR% at entry
    low_vol_trades = []
    mid_vol_trades = []
    high_vol_trades = []

    for trade in result.trades:
        # Find ATR at entry time (approximate by index position)
        # For simplicity, use recent avg ATR%
        avg_atr = df['atr_pct'].mean()

        if trade.pnl_pct > 0:
            # Winner
            if avg_atr < 1.0:
                low_vol_trades.append(('W', trade.pnl_pct))
            elif avg_atr < 2.0:
                mid_vol_trades.append(('W', trade.pnl_pct))
            else:
                high_vol_trades.append(('W', trade.pnl_pct))
        else:
            # Loser
            if avg_atr < 1.0:
                low_vol_trades.append(('L', trade.pnl_pct))
            elif avg_atr < 2.0:
                mid_vol_trades.append(('L', trade.pnl_pct))
            else:
                high_vol_trades.append(('L', trade.pnl_pct))

    print(f"\n=== {symbol} Trade Analysis ===")
    print(f"Total Trades: {len(result.trades)}")
    print(f"Avg ATR%: {df['atr_pct'].mean():.2f}%")
    print(f"Win Rate: {result.win_rate:.1%}")
    print(f"Profit Factor: {result.profit_factor:.2f}")
    print(f"Alpha: {(result.total_return - result.buy_hold_return):.2%}")

    return result


def test_different_thresholds():
    """Test if higher score thresholds improve quality."""
    symbols = ["IONQ", "RGTI", "QUBT"]

    print("=" * 70)
    print("TESTING SCORE THRESHOLD IMPACT ON QUALITY")
    print("=" * 70)

    for symbol in symbols:
        print(f"\n=== {symbol} ===")
        for threshold in [25, 35, 45]:
            bt = SignalBacktester(
                position_size_pct=0.15,
                score_threshold=threshold,
                realistic_costs=True,
                trail_activation_pct=0.5
            )
            result = bt.run_backtest(symbol, days=30)

            if result.trades:
                alpha = result.total_return - result.buy_hold_return
                print(f"  Thresh {threshold}: {len(result.trades):>3} trades, "
                      f"WR {result.win_rate:.1%}, PF {result.profit_factor:.2f}, "
                      f"Alpha {alpha:+.2%}")


def test_holding_time():
    """Test if longer holding periods improve profitability."""
    print("\n" + "=" * 70)
    print("TESTING MAX BARS HELD IMPACT")
    print("=" * 70)

    for max_bars in [10, 20, 40, 60]:
        bt = SignalBacktester(
            position_size_pct=0.15,
            max_bars_held=max_bars,
            realistic_costs=True,
            trail_activation_pct=0.5
        )
        result = bt.run_backtest("IONQ", days=30)

        if result.trades:
            alpha = result.total_return - result.buy_hold_return
            avg_bars = sum(t.bars_held for t in result.trades) / len(result.trades)
            print(f"  MaxBars {max_bars:>2}: {len(result.trades):>3} trades, "
                  f"WR {result.win_rate:.1%}, PF {result.profit_factor:.2f}, "
                  f"Alpha {alpha:+.2%}, AvgHold {avg_bars:.1f}")


if __name__ == "__main__":
    # Test score thresholds
    test_different_thresholds()

    # Test holding times
    test_holding_time()

    # Analyze individual symbols
    for symbol in ["IONQ", "RGTI"]:
        analyze_trades_by_volatility(symbol)
