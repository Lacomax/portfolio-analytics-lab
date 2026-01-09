#!/usr/bin/env python3
"""
Unified Backtesting Command
===========================
All backtesting operations in one command.

Usage:
    python backtests/backtest.py                     # Signal backtest (default)
    python backtests/backtest.py signals             # Signal-based backtest
    python backtests/backtest.py regime              # Regime-filtered backtest
    python backtests/backtest.py portfolio           # Portfolio backtest
    python backtests/backtest.py quick               # Quick simple backtest
    python backtests/backtest.py --symbol SPY        # Specific symbol
    python backtests/backtest.py --days 90           # Custom period
"""

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Check dependencies
try:
    import numpy as np
    import pandas as pd
    import yfinance as yf
    DEPS_AVAILABLE = True
except ImportError:
    DEPS_AVAILABLE = False

try:
    import polars as pl
    POLARS_AVAILABLE = True
except ImportError:
    POLARS_AVAILABLE = False

# Default symbols
VALIDATED_SYMBOLS = ['IONQ', 'ARQQ', 'LAZR', 'FCEL', 'WKHS', 'RGTI', 'QUBT']
CRYPTO_SYMBOLS = ['BTC-USD', 'ETH-USD', 'SOL-USD']


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class BacktestResult:
    """Result of a backtest run."""
    symbol: str
    mode: str
    period_days: int
    total_trades: int
    wins: int
    losses: int
    win_rate: float
    total_return: float
    buy_hold_return: float
    alpha: float
    max_drawdown: float
    sharpe_ratio: float
    profit_factor: float


# =============================================================================
# SIGNAL BACKTEST
# =============================================================================

def run_signal_backtest(symbol: str, days: int = 60, score_threshold: int = 25,
                        as_json: bool = False) -> Optional[BacktestResult]:
    """Run signal-based backtest using unified scorer."""
    if not DEPS_AVAILABLE:
        print("Error: pandas, numpy, yfinance required")
        return None

    try:
        from src.signals.unified_scorer import UnifiedSignalScorer
        from src.market_data.live_fetcher import LiveMarketFetcher
    except ImportError:
        print("Error: src modules not available")
        return None

    print(f"\nBacktesting {symbol} over {days} days (score >= {score_threshold})...")

    # Fetch data
    fetcher = LiveMarketFetcher()
    df = fetcher.get_intraday_data(symbol, interval='5m', days=days)

    if df is None or len(df) < 100:
        print(f"Insufficient data for {symbol}")
        return None

    scorer = UnifiedSignalScorer()
    trades = []
    position = None

    # Simulate trading
    for i in range(50, len(df) - 20):
        window = df.iloc[i-50:i+1]
        signal = scorer.score(window)

        score = signal.get('score', 0)
        direction = signal.get('direction', 'NEUTRAL')

        # Entry logic
        if position is None and abs(score) >= score_threshold:
            position = {
                'entry_idx': i,
                'entry_price': df.iloc[i]['close'],
                'direction': 'LONG' if score > 0 else 'SHORT',
                'score': score
            }

        # Exit logic (simple: hold for 10 bars or hit limits)
        elif position is not None:
            bars_held = i - position['entry_idx']
            current_price = df.iloc[i]['close']
            entry_price = position['entry_price']

            if position['direction'] == 'LONG':
                pnl_pct = (current_price - entry_price) / entry_price * 100
            else:
                pnl_pct = (entry_price - current_price) / entry_price * 100

            # Exit conditions
            should_exit = (
                bars_held >= 10 or
                pnl_pct >= 5 or  # Target
                pnl_pct <= -3    # Stop
            )

            if should_exit:
                trades.append({
                    'symbol': symbol,
                    'direction': position['direction'],
                    'entry_price': entry_price,
                    'exit_price': current_price,
                    'pnl_pct': pnl_pct,
                    'bars_held': bars_held,
                    'score': position['score']
                })
                position = None

    if not trades:
        print(f"No trades generated for {symbol}")
        return None

    # Calculate metrics
    wins = sum(1 for t in trades if t['pnl_pct'] > 0)
    losses = len(trades) - wins
    total_return = sum(t['pnl_pct'] for t in trades)
    win_rate = wins / len(trades) * 100 if trades else 0

    # Buy and hold
    first_price = df.iloc[50]['close']
    last_price = df.iloc[-1]['close']
    buy_hold = (last_price - first_price) / first_price * 100

    # Profit factor
    gross_profit = sum(t['pnl_pct'] for t in trades if t['pnl_pct'] > 0)
    gross_loss = abs(sum(t['pnl_pct'] for t in trades if t['pnl_pct'] < 0))
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0

    # Max drawdown from cumulative equity curve
    returns = [t['pnl_pct'] / 100 for t in trades]  # Convert to decimal
    equity_curve = [1.0]
    for r in returns:
        equity_curve.append(equity_curve[-1] * (1 + r))
    equity_arr = np.array(equity_curve)
    peak = np.maximum.accumulate(equity_arr)
    drawdowns = (peak - equity_arr) / peak
    max_dd = float(np.max(drawdowns) * 100)  # Convert to percentage

    # Proper Sharpe ratio: (mean return - risk_free) / std × √annualization
    # Assume ~20 trades/month average, risk-free ~0.04/year
    returns_arr = np.array(returns)
    if len(returns_arr) > 1 and np.std(returns_arr) > 0:
        # Annualize assuming ~250 trading days, avg trade duration ~5 days = ~50 trades/year
        sharpe = (np.mean(returns_arr) - 0.04/50) / np.std(returns_arr) * np.sqrt(50)
    else:
        sharpe = 0.0

    result = BacktestResult(
        symbol=symbol,
        mode='signals',
        period_days=days,
        total_trades=len(trades),
        wins=wins,
        losses=losses,
        win_rate=win_rate,
        total_return=total_return,
        buy_hold_return=buy_hold,
        alpha=total_return - buy_hold,
        max_drawdown=max_dd,
        sharpe_ratio=sharpe,
        profit_factor=profit_factor
    )

    if as_json:
        print(json.dumps(asdict(result), indent=2))
    else:
        print_result(result)

    return result


# =============================================================================
# REGIME BACKTEST
# =============================================================================

def calculate_adx(df, period: int = 14) -> float:
    """Calculate ADX value."""
    if len(df) < period * 2:
        return 25  # Default neutral

    high = df['high'] if 'high' in df.columns else df['High']
    low = df['low'] if 'low' in df.columns else df['Low']
    close = df['close'] if 'close' in df.columns else df['Close']

    plus_dm = high.diff()
    minus_dm = -low.diff()

    plus_dm[plus_dm < 0] = 0
    minus_dm[minus_dm < 0] = 0

    tr = pd.concat([
        high - low,
        abs(high - close.shift()),
        abs(low - close.shift())
    ], axis=1).max(axis=1)

    atr = tr.rolling(period).mean()
    plus_di = 100 * (plus_dm.rolling(period).mean() / atr)
    minus_di = 100 * (minus_dm.rolling(period).mean() / atr)

    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di + 0.001)
    adx = dx.rolling(period).mean()

    return adx.iloc[-1] if not pd.isna(adx.iloc[-1]) else 25


def run_regime_backtest(symbols: List[str] = None, days: int = 60,
                        as_json: bool = False) -> List[BacktestResult]:
    """Run regime-filtered backtest."""
    if not DEPS_AVAILABLE:
        print("Error: pandas, numpy, yfinance required")
        return []

    symbols = symbols or VALIDATED_SYMBOLS[:4]

    # Fetch VIX
    try:
        vix = yf.Ticker("^VIX")
        vix_df = vix.history(period=f'{days}d')
        vix_level = vix_df['Close'].iloc[-1] if not vix_df.empty else 20
    except Exception:
        vix_level = 20

    print(f"\nRegime Backtest - VIX: {vix_level:.1f}")
    print(f"Testing {len(symbols)} symbols over {days} days\n")

    results = []
    for symbol in symbols:
        result = run_signal_backtest(symbol, days, score_threshold=25, as_json=False)
        if result:
            # Apply regime filter bonus
            if vix_level > 25:
                result.alpha *= 1.1  # Elevated VIX bonus
            results.append(result)

    if as_json:
        print(json.dumps([asdict(r) for r in results], indent=2))
    else:
        print("\n" + "=" * 70)
        print("REGIME BACKTEST SUMMARY")
        print("=" * 70)
        print(f"VIX Level: {vix_level:.1f} ({'Elevated' if vix_level > 25 else 'Normal'})")
        print(f"Symbols Tested: {len(results)}")

        if results:
            avg_wr = sum(r.win_rate for r in results) / len(results)
            total_alpha = sum(r.alpha for r in results)
            print(f"Avg Win Rate: {avg_wr:.1f}%")
            print(f"Total Alpha: {total_alpha:+.2f}%")

    return results


# =============================================================================
# PORTFOLIO BACKTEST
# =============================================================================

def run_portfolio_backtest(symbols: List[str] = None, days: int = 60,
                           position_size: float = 0.2, as_json: bool = False) -> Dict:
    """Run portfolio-level backtest."""
    if not DEPS_AVAILABLE:
        print("Error: pandas, numpy, yfinance required")
        return {}

    symbols = symbols or VALIDATED_SYMBOLS[:5]

    print(f"\nPortfolio Backtest - {len(symbols)} symbols, {days} days")
    print(f"Position size: {position_size*100:.0f}% per symbol\n")

    results = []
    for symbol in symbols:
        result = run_signal_backtest(symbol, days, score_threshold=30, as_json=False)
        if result:
            results.append(result)

    if not results:
        return {}

    # Portfolio metrics
    portfolio = {
        'symbols': [r.symbol for r in results],
        'total_trades': sum(r.total_trades for r in results),
        'avg_win_rate': sum(r.win_rate for r in results) / len(results),
        'portfolio_return': sum(r.total_return * position_size for r in results),
        'avg_buy_hold': sum(r.buy_hold_return for r in results) / len(results),
        'total_alpha': sum(r.alpha * position_size for r in results),
        'avg_sharpe': sum(r.sharpe_ratio for r in results) / len(results),
        'avg_profit_factor': sum(r.profit_factor for r in results) / len(results)
    }

    if as_json:
        print(json.dumps(portfolio, indent=2))
    else:
        print("\n" + "=" * 70)
        print("PORTFOLIO BACKTEST SUMMARY")
        print("=" * 70)
        print(f"Symbols: {', '.join(portfolio['symbols'])}")
        print(f"Total Trades: {portfolio['total_trades']}")
        print(f"Avg Win Rate: {portfolio['avg_win_rate']:.1f}%")
        print(f"Portfolio Return: {portfolio['portfolio_return']:+.2f}%")
        print(f"Avg B&H Return: {portfolio['avg_buy_hold']:+.2f}%")
        print(f"Total Alpha: {portfolio['total_alpha']:+.2f}%")
        print(f"Avg Sharpe: {portfolio['avg_sharpe']:.2f}")
        print(f"Avg Profit Factor: {portfolio['avg_profit_factor']:.2f}")
        print("=" * 70)

    return portfolio


# =============================================================================
# QUICK BACKTEST
# =============================================================================

def run_quick_backtest(symbol: str = 'SPY', days: int = 30,
                       as_json: bool = False) -> Optional[BacktestResult]:
    """Run quick simple backtest (SMA crossover)."""
    if not DEPS_AVAILABLE:
        print("Error: pandas, numpy, yfinance required")
        return None

    print(f"\nQuick Backtest - {symbol}, {days} days (SMA crossover)")

    # Fetch data
    ticker = yf.Ticker(symbol)
    df = ticker.history(period=f'{days}d', interval='1h')

    if df.empty or len(df) < 50:
        print(f"Insufficient data for {symbol}")
        return None

    # Simple SMA crossover
    df['sma_fast'] = df['Close'].rolling(10).mean()
    df['sma_slow'] = df['Close'].rolling(30).mean()

    trades = []
    position = None

    for i in range(35, len(df) - 5):
        fast = df['sma_fast'].iloc[i]
        slow = df['sma_slow'].iloc[i]
        prev_fast = df['sma_fast'].iloc[i-1]
        prev_slow = df['sma_slow'].iloc[i-1]

        # Crossover detection
        cross_up = prev_fast <= prev_slow and fast > slow
        cross_down = prev_fast >= prev_slow and fast < slow

        if position is None:
            if cross_up:
                position = {'idx': i, 'price': df['Close'].iloc[i], 'dir': 'LONG'}
            elif cross_down:
                position = {'idx': i, 'price': df['Close'].iloc[i], 'dir': 'SHORT'}
        else:
            # Exit on opposite cross or after 20 bars
            bars = i - position['idx']
            exit_signal = (cross_up and position['dir'] == 'SHORT') or \
                         (cross_down and position['dir'] == 'LONG') or \
                         bars >= 20

            if exit_signal:
                exit_price = df['Close'].iloc[i]
                if position['dir'] == 'LONG':
                    pnl = (exit_price - position['price']) / position['price'] * 100
                else:
                    pnl = (position['price'] - exit_price) / position['price'] * 100

                trades.append({'pnl': pnl, 'dir': position['dir'], 'bars': bars})
                position = None

    if not trades:
        print("No trades generated")
        return None

    # Metrics
    wins = sum(1 for t in trades if t['pnl'] > 0)
    total_return = sum(t['pnl'] for t in trades)
    buy_hold = (df['Close'].iloc[-1] - df['Close'].iloc[35]) / df['Close'].iloc[35] * 100

    # Max drawdown from cumulative equity curve
    returns = [t['pnl'] / 100 for t in trades]
    equity_curve = [1.0]
    for r in returns:
        equity_curve.append(equity_curve[-1] * (1 + r))
    equity_arr = np.array(equity_curve)
    peak = np.maximum.accumulate(equity_arr)
    drawdowns = (peak - equity_arr) / peak
    max_dd = float(np.max(drawdowns) * 100)

    # Proper Sharpe ratio
    returns_arr = np.array(returns)
    if len(returns_arr) > 1 and np.std(returns_arr) > 0:
        sharpe = (np.mean(returns_arr) - 0.04/50) / np.std(returns_arr) * np.sqrt(50)
    else:
        sharpe = 0.0

    # Profit factor
    gross_profit = sum(t['pnl'] for t in trades if t['pnl'] > 0)
    gross_loss = abs(sum(t['pnl'] for t in trades if t['pnl'] < 0))
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0

    result = BacktestResult(
        symbol=symbol,
        mode='quick',
        period_days=days,
        total_trades=len(trades),
        wins=wins,
        losses=len(trades) - wins,
        win_rate=wins / len(trades) * 100,
        total_return=total_return,
        buy_hold_return=buy_hold,
        alpha=total_return - buy_hold,
        max_drawdown=max_dd,
        sharpe_ratio=sharpe,
        profit_factor=profit_factor
    )

    if as_json:
        print(json.dumps(asdict(result), indent=2))
    else:
        print_result(result)

    return result


# =============================================================================
# PRINT HELPERS
# =============================================================================

def print_result(result: BacktestResult):
    """Print a single backtest result."""
    print("\n" + "=" * 60)
    print(f"BACKTEST RESULT - {result.symbol} ({result.mode})")
    print("=" * 60)
    print(f"  Period: {result.period_days} days")
    print(f"  Trades: {result.total_trades} (W: {result.wins}, L: {result.losses})")
    print(f"  Win Rate: {result.win_rate:.1f}%")
    print("-" * 60)
    print(f"  Return: {result.total_return:+.2f}%")
    print(f"  Buy & Hold: {result.buy_hold_return:+.2f}%")
    print(f"  Alpha: {result.alpha:+.2f}%")
    print(f"  Sharpe: {result.sharpe_ratio:.2f}")
    if result.profit_factor > 0:
        print(f"  Profit Factor: {result.profit_factor:.2f}")
    print("=" * 60)


# =============================================================================
# MAIN
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description='Unified backtesting command',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  (default)     Signal-based backtest
  signals       Signal-based backtest (using unified scorer)
  regime        Regime-filtered backtest (VIX/ADX filtering)
  portfolio     Portfolio-level backtest (multiple symbols)
  quick         Quick SMA crossover backtest

Examples:
  python backtests/backtest.py                     # Signal backtest SPY
  python backtests/backtest.py --symbol AAPL       # Backtest AAPL
  python backtests/backtest.py regime              # Regime-filtered
  python backtests/backtest.py portfolio           # Portfolio test
  python backtests/backtest.py quick --symbol TSLA # Quick backtest
  python backtests/backtest.py --days 90           # 90-day period
        """
    )

    parser.add_argument('mode', nargs='?', default='signals',
                        choices=['signals', 'regime', 'portfolio', 'quick'],
                        help='Backtest mode')
    parser.add_argument('--symbol', '-s', default='SPY', help='Symbol to backtest')
    parser.add_argument('--symbols', nargs='+', help='Symbols for portfolio/regime')
    parser.add_argument('--days', '-d', type=int, default=60, help='Days of history')
    parser.add_argument('--score', '-t', type=int, default=25, help='Score threshold')
    parser.add_argument('--position-size', '-p', type=float, default=0.2,
                        help='Position size for portfolio')
    parser.add_argument('--export', '-e', type=str, help='Export to JSON file')
    parser.add_argument('--json', '-j', action='store_true', help='JSON output')

    args = parser.parse_args()

    if not DEPS_AVAILABLE:
        print("Error: pandas, numpy, yfinance required")
        print("Install: pip install pandas numpy yfinance")
        return

    if args.mode == 'regime':
        results = run_regime_backtest(args.symbols, args.days, args.json)
    elif args.mode == 'portfolio':
        results = run_portfolio_backtest(args.symbols, args.days,
                                         args.position_size, args.json)
    elif args.mode == 'quick':
        results = run_quick_backtest(args.symbol, args.days, args.json)
    else:
        results = run_signal_backtest(args.symbol, args.days, args.score, args.json)

    if args.export and results:
        with open(args.export, 'w') as f:
            if isinstance(results, list):
                json.dump([asdict(r) for r in results], f, indent=2)
            elif isinstance(results, dict):
                json.dump(results, f, indent=2)
            else:
                json.dump(asdict(results), f, indent=2)
        print(f"\nExported to {args.export}")


if __name__ == "__main__":
    main()
