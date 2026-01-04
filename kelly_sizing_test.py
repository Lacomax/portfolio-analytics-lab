#!/usr/bin/env python3
"""
Kelly Criterion Position Sizing Test
=====================================
Tests if Kelly-optimal position sizing improves returns.

Formula: Kelly % = W - (1-W)/R
Where W = win rate, R = win/loss ratio

Usage:
    python kelly_sizing_test.py
"""

import sys
from datetime import datetime
from pathlib import Path

try:
    import pandas as pd
    import numpy as np
except ImportError:
    print("Error: pandas, numpy required")
    sys.exit(1)

sys.path.insert(0, str(Path(__file__).parent))

from src.market_data.live_fetcher import LiveMarketFetcher
from src.signals.unified_scorer import UnifiedSignalScorer

SYMBOLS = ['ARQQ', 'LAZR', 'FCEL', 'WKHS']


def calculate_kelly(win_rate: float, avg_win: float, avg_loss: float) -> float:
    """Calculate Kelly optimal fraction."""
    if avg_loss == 0:
        return 0.2  # Default

    W = win_rate
    R = abs(avg_win / avg_loss)

    kelly = W - (1 - W) / R

    # Cap at 25% and use half-Kelly for safety
    return min(max(kelly * 0.5, 0.02), 0.25)


def test_kelly_sizing(symbols, days=60, min_score=45):
    """Test Kelly-based position sizing vs fixed sizing."""
    fetcher = LiveMarketFetcher()
    scorer = UnifiedSignalScorer()

    # Track rolling performance for Kelly calculation
    rolling_wins = []
    rolling_losses = []

    # Results
    fixed_pnl = []
    kelly_pnl = []

    fixed_size = 0.15  # 15% fixed position size
    current_kelly = 0.15  # Start with same

    for symbol in symbols:
        print(f"Processing {symbol}...", flush=True)
        try:
            df = fetcher.get_intraday_data(symbol, interval="15m", days=days)
            if df is None or len(df) < 150:
                continue

            close_col = 'close' if 'close' in df.columns else 'Close'

            for i in range(100, len(df) - 30):
                subset = df.iloc[:i+1]
                signal = scorer.generate_signal(subset, symbol)

                if abs(signal.score) < min_score:
                    continue

                entry_price = df[close_col].iloc[i]
                is_long = signal.score > 0
                future_prices = df[close_col].iloc[i+1:i+26]

                if len(future_prices) < 20:
                    continue

                # Simulate exit with 1.0% trail
                high_since = entry_price
                low_since = entry_price
                exit_price = entry_price
                pnl_pct = 0

                for j, price in enumerate(future_prices):
                    if price > high_since:
                        high_since = price
                    if price < low_since:
                        low_since = price

                    if is_long:
                        pnl_pct = (price - entry_price) / entry_price * 100
                    else:
                        pnl_pct = (entry_price - price) / entry_price * 100

                    if pnl_pct <= -8.0:
                        exit_price = price
                        break

                    if pnl_pct >= 1.0:
                        if is_long:
                            trail_level = high_since * (1 - 1.0 / 100)
                            if price <= trail_level:
                                exit_price = price
                                break
                        else:
                            trail_level = low_since * (1 + 1.0 / 100)
                            if price >= trail_level:
                                exit_price = price
                                break

                    if j >= 20:
                        exit_price = price
                        break

                # Final P&L
                if is_long:
                    pnl_pct = (exit_price - entry_price) / entry_price * 100
                else:
                    pnl_pct = (entry_price - exit_price) / entry_price * 100

                pnl_pct -= 0.12  # Transaction costs

                # Fixed sizing P&L
                fixed_pnl.append(pnl_pct * fixed_size / 0.15)

                # Kelly sizing P&L
                kelly_pnl.append(pnl_pct * current_kelly / 0.15)

                # Update rolling stats
                if pnl_pct > 0:
                    rolling_wins.append(pnl_pct)
                else:
                    rolling_losses.append(pnl_pct)

                # Recalculate Kelly every 20 trades
                if len(rolling_wins) + len(rolling_losses) >= 20:
                    win_rate = len(rolling_wins) / (len(rolling_wins) + len(rolling_losses))
                    avg_win = np.mean(rolling_wins) if rolling_wins else 1.0
                    avg_loss = np.mean(rolling_losses) if rolling_losses else -1.0

                    current_kelly = calculate_kelly(win_rate, avg_win, avg_loss)

                    # Keep last 100 trades for rolling calculation
                    if len(rolling_wins) > 50:
                        rolling_wins = rolling_wins[-50:]
                    if len(rolling_losses) > 50:
                        rolling_losses = rolling_losses[-50:]

        except Exception as e:
            print(f"Error: {e}")
            continue

    # Calculate results
    if not fixed_pnl:
        print("No trades!")
        return

    fixed_total = sum(fixed_pnl)
    kelly_total = sum(kelly_pnl)

    fixed_wins = len([p for p in fixed_pnl if p > 0])
    total_trades = len(fixed_pnl)
    win_rate = fixed_wins / total_trades * 100

    print(f"\n{'='*70}")
    print("POSITION SIZING COMPARISON")
    print(f"{'='*70}")
    print(f"Total Trades: {total_trades}")
    print(f"Win Rate: {win_rate:.1f}%")

    print(f"\n{'Sizing Method':<20} {'Total P&L':>15} {'Avg P&L':>12}")
    print("-" * 50)
    print(f"{'Fixed (15%)':<20} {fixed_total:>14.1f}% {np.mean(fixed_pnl):>11.2f}%")
    print(f"{'Half-Kelly':<20} {kelly_total:>14.1f}% {np.mean(kelly_pnl):>11.2f}%")

    improvement = kelly_total - fixed_total
    print(f"\n{'='*70}")
    print(f"Kelly Improvement: {improvement:+.1f}%")
    print(f"{'='*70}")


def main():
    print(f"\n{'='*70}")
    print(f"KELLY POSITION SIZING TEST - {datetime.now().strftime('%Y-%m-%d')}")
    print(f"{'='*70}\n")

    test_kelly_sizing(SYMBOLS, days=60, min_score=45)


if __name__ == "__main__":
    main()
