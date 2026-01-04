#!/usr/bin/env python3
"""
Optimal Portfolio Test
=======================
Tests the optimized portfolio based on all discoveries:

Portfolio:
- ARQQ: SHORT-ONLY
- LAZR: SHORT-ONLY
- WKHS: BIDIRECTIONAL
- FCEL: REMOVED (losing both ways)

Parameters:
- Stop loss: 5%
- Trail: 1.0%
- Max bars: 15
- Score: 45+
- Regime filtering: ENABLED

Usage:
    python optimal_portfolio_test.py
"""

import sys
from datetime import datetime, timedelta
from pathlib import Path

try:
    import yfinance as yf
    import pandas as pd
    import numpy as np
except ImportError:
    print("Error: yfinance, pandas, numpy required")
    sys.exit(1)

sys.path.insert(0, str(Path(__file__).parent))

from src.market_data.live_fetcher import LiveMarketFetcher
from src.signals.unified_scorer import UnifiedSignalScorer

# Optimized portfolio with direction rules
PORTFOLIO = {
    'ARQQ': 'SHORT_ONLY',
    'LAZR': 'SHORT_ONLY',
    'WKHS': 'BIDIRECTIONAL',
    # FCEL removed - losing money both ways
}

# Optimal parameters
PARAMS = {
    'min_score': 45,
    'stop_loss': 5.0,
    'trail_pct': 1.0,
    'max_bars': 15,
}


def calculate_adx(df, period: int = 14):
    """Calculate ADX."""
    high_col = 'high' if 'high' in df.columns else 'High'
    low_col = 'low' if 'low' in df.columns else 'Low'
    close_col = 'close' if 'close' in df.columns else 'Close'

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


def get_regime(adx_value, prices, lookback=20):
    """Get combined regime."""
    if pd.isna(adx_value):
        adx_regime = 'CHOPPY'
    elif adx_value >= 40:
        adx_regime = 'STRONG_TREND'
    elif adx_value >= 25:
        adx_regime = 'TRENDING'
    elif adx_value >= 15:
        adx_regime = 'CHOPPY'
    else:
        adx_regime = 'RANGING'

    if len(prices) >= lookback:
        change = (prices.iloc[-1] - prices.iloc[-lookback]) / prices.iloc[-lookback] * 100
        if change > 5:
            trend = 'BULLISH'
        elif change < -5:
            trend = 'BEARISH'
        else:
            trend = 'NEUTRAL'
    else:
        trend = 'NEUTRAL'

    return f"{adx_regime}_{trend}"


def should_trade(regime, is_long, symbol):
    """Check if we should trade based on regime and direction rules."""
    # Check direction rule for symbol
    direction_rule = PORTFOLIO.get(symbol, 'BIDIRECTIONAL')
    if direction_rule == 'SHORT_ONLY' and is_long:
        return False, "Skip: SHORT_ONLY symbol"

    # Check regime
    if 'BULLISH' in regime:
        return False, "Skip: BULLISH regime"
    if 'RANGING' in regime:
        return False, "Skip: RANGING regime"

    return True, "Trade"


def run_optimal_portfolio(days=60):
    """Run the optimal portfolio backtest."""
    print(f"\n{'='*70}")
    print(f"OPTIMAL PORTFOLIO TEST - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*70}")
    print(f"Portfolio: {', '.join(PORTFOLIO.keys())}")
    print(f"Direction Rules:")
    for sym, rule in PORTFOLIO.items():
        print(f"  {sym}: {rule}")
    print(f"Parameters: score={PARAMS['min_score']}, stop={PARAMS['stop_loss']}%, trail={PARAMS['trail_pct']}%, max_bars={PARAMS['max_bars']}")
    print(f"{'='*70}\n")

    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    all_trades = []
    skipped = 0

    for symbol, direction_rule in PORTFOLIO.items():
        print(f"Processing {symbol} ({direction_rule})...", end=" ", flush=True)

        try:
            df = fetcher.get_intraday_data(symbol, interval="15m", days=days)
            if df is None or len(df) < 150:
                print("Skip (no data)")
                continue

            close_col = 'close' if 'close' in df.columns else 'Close'
            adx = calculate_adx(df)

            trades_count = 0

            for i in range(100, len(df) - 20):
                subset = df.iloc[:i+1]
                signal = scorer.generate_signal(subset, symbol)

                if abs(signal.score) < PARAMS['min_score']:
                    continue

                is_long = signal.score > 0

                # Get regime
                current_adx = adx.iloc[i] if i < len(adx) else 20
                prices = df[close_col].iloc[:i+1]
                regime = get_regime(current_adx, prices)

                # Check if should trade
                should, reason = should_trade(regime, is_long, symbol)
                if not should:
                    skipped += 1
                    continue

                entry_price = df[close_col].iloc[i]
                future_prices = df[close_col].iloc[i+1:i+PARAMS['max_bars']+5]

                if len(future_prices) < PARAMS['max_bars']:
                    continue

                # Simulate exit
                high_since = entry_price
                low_since = entry_price
                exit_price = entry_price
                pnl = 0

                for j, price in enumerate(future_prices):
                    if j >= PARAMS['max_bars']:
                        exit_price = price
                        break

                    if price > high_since:
                        high_since = price
                    if price < low_since:
                        low_since = price

                    if is_long:
                        pnl = (price - entry_price) / entry_price * 100
                    else:
                        pnl = (entry_price - price) / entry_price * 100

                    if pnl <= -PARAMS['stop_loss']:
                        exit_price = price
                        break

                    if pnl >= PARAMS['trail_pct']:
                        if is_long:
                            trail_level = high_since * (1 - PARAMS['trail_pct'] / 100)
                            if price <= trail_level:
                                exit_price = price
                                break
                        else:
                            trail_level = low_since * (1 + PARAMS['trail_pct'] / 100)
                            if price >= trail_level:
                                exit_price = price
                                break

                if is_long:
                    pnl = (exit_price - entry_price) / entry_price * 100
                else:
                    pnl = (entry_price - exit_price) / entry_price * 100

                pnl -= 0.12

                all_trades.append({
                    'symbol': symbol,
                    'direction': 'LONG' if is_long else 'SHORT',
                    'pnl': pnl,
                    'is_win': pnl > 0,
                })
                trades_count += 1

            print(f"{trades_count} trades")

        except Exception as e:
            print(f"Error: {e}")
            continue

    # Results
    if not all_trades:
        print("\nNo trades!")
        return

    total = len(all_trades)
    wins = sum(1 for t in all_trades if t['is_win'])
    win_rate = wins / total * 100

    total_pnl = sum(t['pnl'] for t in all_trades)
    avg_pnl = np.mean([t['pnl'] for t in all_trades])

    gross_profit = sum(t['pnl'] for t in all_trades if t['pnl'] > 0)
    gross_loss = abs(sum(t['pnl'] for t in all_trades if t['pnl'] < 0))
    pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')

    print(f"\n{'='*70}")
    print("OPTIMAL PORTFOLIO RESULTS")
    print(f"{'='*70}")
    print(f"\nTotal Trades: {total}")
    print(f"Trades Skipped: {skipped}")
    print(f"Win Rate: {win_rate:.1f}%")
    print(f"Profit Factor: {pf:.2f}")
    print(f"Average P&L: {avg_pnl:.2f}%")
    print(f"Total P&L: {total_pnl:.1f}%")

    # Breakdown by symbol
    print(f"\n{'='*70}")
    print("BY SYMBOL")
    print(f"{'='*70}")

    for symbol in PORTFOLIO.keys():
        sym_trades = [t for t in all_trades if t['symbol'] == symbol]
        if sym_trades:
            sym_wins = sum(1 for t in sym_trades if t['is_win'])
            sym_wr = sym_wins / len(sym_trades) * 100
            sym_pnl = sum(t['pnl'] for t in sym_trades)
            print(f"{symbol}: {len(sym_trades)} trades, {sym_wr:.1f}% WR, {sym_pnl:.1f}% P&L")

    # Breakdown by direction
    print(f"\n{'='*70}")
    print("BY DIRECTION")
    print(f"{'='*70}")

    for direction in ['LONG', 'SHORT']:
        dir_trades = [t for t in all_trades if t['direction'] == direction]
        if dir_trades:
            dir_wins = sum(1 for t in dir_trades if t['is_win'])
            dir_wr = dir_wins / len(dir_trades) * 100
            dir_pnl = sum(t['pnl'] for t in dir_trades)
            print(f"{direction}: {len(dir_trades)} trades, {dir_wr:.1f}% WR, {dir_pnl:.1f}% P&L")

    print(f"\n{'='*70}")


def main():
    run_optimal_portfolio(days=60)


if __name__ == "__main__":
    main()
