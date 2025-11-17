#!/usr/bin/env python3
"""
EXAMPLE 1: Simple Backtest
===========================
Run a basic backtest with a single strategy
"""

import pandas as pd
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from tradebot_consolidated import TradeBotConsolidated, TradingConfig, DataLoader


def main():
    print("="*70)
    print("EXAMPLE 1: Simple Backtest")
    print("="*70)

    # Configuration
    config = TradingConfig(
        csv_path="OHLC_data.csv",  # Your data file
        initial_capital=100000,
        verbose=True
    )

    # Create bot
    bot = TradeBotConsolidated(config)

    # Load data
    print("\n📊 Loading data...")
    data_loader = DataLoader(config)
    df = data_loader.load_data()
    df = data_loader.add_features(df)
    print(f"✅ Loaded {len(df):,} bars")

    # Run backtest
    print("\n🚀 Running backtest...")
    results = bot.run_backtest(df)

    # Print results
    print("\n" + "="*70)
    print("BACKTEST RESULTS")
    print("="*70)

    metrics = results['metrics']
    print(f"\n💰 FINANCIAL PERFORMANCE:")
    print(f"   Initial Capital:   €{config.initial_capital:>12,.2f}")
    print(f"   Final Capital:     €{metrics['final_capital']:>12,.2f}")
    print(f"   Total PnL:         €{metrics['final_capital']-config.initial_capital:>12,.2f}")
    print(f"   Total Return:      {metrics['total_return']*100:>12.2f}%")

    print(f"\n📊 RISK METRICS:")
    print(f"   Sharpe Ratio:      {metrics['sharpe_ratio']:>12.2f}")
    print(f"   Max Drawdown:      {metrics['max_drawdown']*100:>12.2f}%")

    print(f"\n🎯 TRADING STATISTICS:")
    print(f"   Total Trades:      {metrics['num_trades']:>12}")
    print(f"   Winning Trades:    {metrics['winning_trades']:>12}")
    print(f"   Losing Trades:     {metrics['losing_trades']:>12}")
    print(f"   Win Rate:          {metrics['win_rate']*100:>12.1f}%")
    print(f"   Profit Factor:     {metrics['profit_factor']:>12.2f}")

    print("\n✅ Backtest complete!")


if __name__ == "__main__":
    main()
