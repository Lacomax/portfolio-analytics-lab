#!/usr/bin/env python3
"""
Backtest R:R Extended - Risk:Reward Ratio Optimization
=======================================================
Tests different R:R ratios (1.5, 2.0, 2.5, 3.0, 3.5) to find optimal value.

The R:R ratio determines where the profit target is set relative to the stop loss:
- R:R 1.5 = Target at 1.5x the stop distance (conservative, more wins, smaller gains)
- R:R 2.0 = Target at 2.0x the stop distance (balanced)
- R:R 3.0 = Target at 3.0x the stop distance (aggressive, fewer wins, larger gains)

Created: 2026-01-25 (Phase 1 backtest suite)
"""

import argparse
import json
import sys
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

warnings.filterwarnings('ignore')

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd
import yfinance as yf

from src.indicators.core import atr as calculate_atr
from src.indicators.core import sma
from src.signals.unified_scorer import UnifiedSignalScorer

# Load constants from config
from backtests.shared_config import (
    INITIAL_CAPITAL, MAX_POSITIONS, MAX_POSITION_PCT, BREAKEVEN_PCT,
    COMMISSION_CRYPTO, COMMISSION_STOCK,
    SMART_PARTIAL_EXIT_PCT, SMART_MOMENTUM_BARS, SMART_VOLUME_MULTIPLIER,
    SMART_MAX_HOLD_HOURS as SMART_MAX_HOLD_BARS,
    SMART_SCORE_EXCELLENT, SMART_SCORE_GOOD,
    CARVER_MAX_POSITION_PCT, CARVER_KELLY_DEFAULT as CARVER_KELLY_FRACTION,
    ATR_TRAIL_STOCK, ATR_TRAIL_CRYPTO,
    QUANTUM_SYMBOLS, EXCLUDED_CRYPTO,
)

# =============================================================================
# LOAD ALL VALIDATED SYMBOLS FROM WATCHLIST
# =============================================================================

def load_validated_symbols() -> Dict[str, List[str]]:
    """Load symbols from validated_watchlist.json organized by timeframe."""
    watchlist_path = Path(__file__).parent.parent / 'data' / 'validated_watchlist.json'

    with open(watchlist_path, 'r') as f:
        data = json.load(f)

    symbols = {
        'us_5m': [],      # US stocks (5m)
        'crypto_4h': [],  # Crypto (4h)
        'europe_4h': [],  # European (4h)
        'asia_1h': [],    # Asian (1h)
        'emerging_1h': [] # Emerging markets (1h)
    }

    # Parse from detailed symbols array
    for item in data.get('symbols', []):
        symbol = item['symbol']
        timeframe = item['timeframe']
        region = item['region']

        if region == 'us':
            symbols['us_5m'].append(symbol)
        elif region == 'crypto':
            symbols['crypto_4h'].append(symbol)
        elif region == 'europe':
            symbols['europe_4h'].append(symbol)
        elif region == 'asia':
            symbols['asia_1h'].append(symbol)
        elif region == 'emerging':
            symbols['emerging_1h'].append(symbol)

    return symbols


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class Position:
    symbol: str
    direction: str
    entry_price: float
    entry_bar: int
    shares: float
    initial_shares: float
    stop_loss: float
    target: float
    portfolio: str
    is_crypto: bool
    trailing_stop: float = 0.0
    at_breakeven: bool = False
    partial_exit_done: bool = False
    trailing_resets: int = 0
    last_reset_bar: int = 0

    def unrealized_pct(self, price: float) -> float:
        mult = 1 if self.direction == 'long' else -1
        return mult * (price - self.entry_price) / self.entry_price * 100


@dataclass
class Trade:
    symbol: str
    direction: str
    entry_price: float
    exit_price: float
    shares: float
    pnl: float
    pnl_pct: float
    bars_held: int
    exit_reason: str
    portfolio: str
    is_crypto: bool


@dataclass
class BacktestResult:
    rr_ratio: float
    total_trades: int
    win_rate: float
    total_pnl: float
    profit_factor: float
    max_drawdown: float
    sharpe_ratio: float
    avg_win: float
    avg_loss: float

    def to_dict(self) -> dict:
        return {
            'rr_ratio': self.rr_ratio,
            'total_trades': self.total_trades,
            'win_rate': round(self.win_rate, 2),
            'total_pnl': round(self.total_pnl, 2),
            'profit_factor': round(self.profit_factor, 2),
            'max_drawdown': round(self.max_drawdown, 2),
            'sharpe_ratio': round(self.sharpe_ratio, 3),
            'avg_win': round(self.avg_win, 2),
            'avg_loss': round(self.avg_loss, 2)
        }


def detect_regime(closes: np.ndarray) -> str:
    if len(closes) < 50:
        return 'NEUTRAL'
    sma20 = sma(closes, 20)
    sma50 = sma(closes, 50)
    if np.isnan(sma20[-1]) or np.isnan(sma50[-1]):
        return 'NEUTRAL'
    if sma20[-1] > sma50[-1] and closes[-1] > sma20[-1]:
        return 'BULL'
    elif sma20[-1] < sma50[-1] and closes[-1] < sma20[-1]:
        return 'BEAR'
    return 'NEUTRAL'


# =============================================================================
# BACKTEST ENGINE WITH CONFIGURABLE R:R
# =============================================================================

class RRBacktester:
    """Backtester with configurable Risk:Reward ratio."""

    def __init__(self, rr_ratio: float, months: int = 6):
        self.rr_ratio = rr_ratio
        self.months = months
        self.unified = UnifiedSignalScorer()

        # Single portfolio for simplicity (HYBRID logic)
        self.positions: Dict[str, Position] = {}
        self.trades: List[Trade] = []
        self.equity = INITIAL_CAPITAL
        self.daily_returns: List[float] = []
        self.peak_equity = INITIAL_CAPITAL
        self.max_dd = 0.0

    def _fetch_data(self, symbol: str, interval: str) -> Optional[pd.DataFrame]:
        try:
            end = datetime.now()
            start = end - timedelta(days=self.months * 30 + 10)
            df = yf.Ticker(symbol).history(start=start, end=end, interval=interval)
            if df.empty or len(df) < 60:
                return None
            return df
        except Exception:
            return None

    def _get_commission(self, symbol: str) -> float:
        return COMMISSION_CRYPTO if '-USD' in symbol else COMMISSION_STOCK

    def _get_trail_mult(self, symbol: str) -> float:
        return ATR_TRAIL_CRYPTO if '-USD' in symbol else ATR_TRAIL_STOCK

    def _check_entry(self, signal, symbol: str, df: pd.DataFrame,
                     regime: str) -> Tuple[bool, str, float]:
        """Entry check using HYBRID logic."""
        if not signal or signal.entry_quality not in ['EXCELLENT', 'GOOD']:
            return False, None, 1.0
        if abs(signal.score) <= 40:
            return False, None, 1.0

        direction = 'long' if signal.score > 0 else 'short'

        # Regime filter
        if (direction == 'long' and regime == 'BEAR') or \
           (direction == 'short' and regime == 'BULL'):
            return False, None, 1.0

        size_mult = 1.0 if regime != 'NEUTRAL' else 0.7
        return True, direction, size_mult

    def _check_exit(self, pos: Position, price: float, bar: int,
                    atr_val: float) -> Tuple[bool, str, float]:
        """Check if position should exit."""
        pnl_pct = pos.unrealized_pct(price)
        trail_mult = self._get_trail_mult(pos.symbol)

        # Breakeven
        if not pos.at_breakeven and pnl_pct >= BREAKEVEN_PCT * 100:
            pos.at_breakeven = True
            pos.trailing_stop = pos.entry_price

        # Tiered trailing
        if pos.at_breakeven:
            if pnl_pct >= 3.0:
                mult = 0.75
            elif pnl_pct >= 1.5:
                mult = 1.0
            else:
                mult = trail_mult

            trail_dist = atr_val * mult
            if pos.direction == 'long':
                pos.trailing_stop = max(pos.trailing_stop, price - trail_dist)
            else:
                pos.trailing_stop = min(pos.trailing_stop, price + trail_dist)

        # Stop checks
        if pos.direction == 'long':
            if price <= pos.stop_loss:
                return True, 'stop_loss', pos.stop_loss
            if pos.at_breakeven and price <= pos.trailing_stop:
                return True, 'trailing', pos.trailing_stop
            if price >= pos.target:
                return True, 'target', pos.target
        else:
            if price >= pos.stop_loss:
                return True, 'stop_loss', pos.stop_loss
            if pos.at_breakeven and price >= pos.trailing_stop:
                return True, 'trailing', pos.trailing_stop
            if price <= pos.target:
                return True, 'target', pos.target

        return False, '', 0.0

    def _close_position(self, pos: Position, exit_price: float,
                        bar: int, reason: str):
        """Close position and record trade."""
        commission = self._get_commission(pos.symbol)

        if pos.direction == 'long':
            gross = (exit_price - pos.entry_price) * pos.shares
        else:
            gross = (pos.entry_price - exit_price) * pos.shares

        fees = (pos.entry_price + exit_price) * pos.shares * commission
        net_pnl = gross - fees

        trade = Trade(
            symbol=pos.symbol,
            direction=pos.direction,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            shares=pos.shares,
            pnl=net_pnl,
            pnl_pct=net_pnl / (pos.entry_price * pos.shares) * 100,
            bars_held=bar - pos.entry_bar,
            exit_reason=reason,
            portfolio='TEST',
            is_crypto=pos.is_crypto
        )

        self.equity += net_pnl
        self.trades.append(trade)

        # Track drawdown
        if self.equity > self.peak_equity:
            self.peak_equity = self.equity
        dd = (self.peak_equity - self.equity) / self.peak_equity * 100
        self.max_dd = max(self.max_dd, dd)

        # Track daily return (approximate)
        self.daily_returns.append(net_pnl / INITIAL_CAPITAL)

    def _run_symbol(self, symbol: str, interval: str):
        """Run backtest on single symbol."""
        df = self._fetch_data(symbol, interval)
        if df is None:
            return

        is_crypto = '-USD' in symbol

        atr_values = calculate_atr(df['High'].values, df['Low'].values,
                                   df['Close'].values, 14)

        for i in range(50, len(df)):
            price = df['Close'].iloc[i]
            atr_val = atr_values[i] if i < len(atr_values) and not np.isnan(atr_values[i]) else (df['High'].iloc[i] - df['Low'].iloc[i])
            df_slice = df.iloc[:i+1].copy()
            regime = detect_regime(df_slice['Close'].values)

            # Generate signal
            signal = None
            try:
                signal = self.unified.generate_signal(df_slice, symbol)
            except Exception:
                pass

            # Check exits
            if symbol in self.positions:
                pos = self.positions[symbol]
                should_exit, reason, exit_price = self._check_exit(pos, price, i, atr_val)
                if should_exit:
                    self._close_position(pos, exit_price, i, reason)
                    del self.positions[symbol]

            # Check entries
            if symbol not in self.positions and len(self.positions) < MAX_POSITIONS:
                can_enter, direction, size_mult = self._check_entry(
                    signal, symbol, df_slice, regime
                )

                if can_enter and direction:
                    shares = (self.equity * MAX_POSITION_PCT * size_mult) / price

                    # KEY: Use configurable R:R ratio for target
                    stop_dist = 2 * atr_val  # Stop at 2x ATR
                    target_dist = stop_dist * self.rr_ratio  # Target based on R:R

                    if direction == 'long':
                        stop = price - stop_dist
                        target = price + target_dist
                    else:
                        stop = price + stop_dist
                        target = price - target_dist

                    self.positions[symbol] = Position(
                        symbol=symbol,
                        direction=direction,
                        entry_price=price,
                        entry_bar=i,
                        shares=shares,
                        initial_shares=shares,
                        stop_loss=stop,
                        target=target,
                        portfolio='TEST',
                        is_crypto=is_crypto,
                        trailing_stop=stop
                    )

        # Close remaining positions at end
        last_price = df['Close'].iloc[-1]
        last_bar = len(df) - 1
        if symbol in self.positions:
            self._close_position(self.positions[symbol], last_price, last_bar, 'end')
            del self.positions[symbol]

    def run(self, symbols_dict: Dict[str, List[str]], verbose: bool = True) -> BacktestResult:
        """Run backtest on all symbols."""
        if verbose:
            print(f"\n{'='*70}")
            print(f"BACKTEST R:R = {self.rr_ratio} | Period: {self.months} months")
            print(f"{'='*70}")

        # Run each category with appropriate interval
        intervals = {
            'us_5m': '1h',      # Use 1h for faster backtest (5m too slow)
            'crypto_4h': '4h',
            'europe_4h': '4h',
            'asia_1h': '1h',
            'emerging_1h': '1h'
        }

        total_symbols = sum(len(s) for s in symbols_dict.values())
        processed = 0

        for category, symbols in symbols_dict.items():
            interval = intervals.get(category, '1h')
            if verbose:
                print(f"\n{category.upper()} ({interval}):")

            for symbol in symbols:
                processed += 1
                if verbose:
                    print(f"  [{processed}/{total_symbols}] {symbol}...", end='', flush=True)
                self._run_symbol(symbol, interval)
                if verbose:
                    print(" done")

        # Calculate metrics
        return self._calculate_results()

    def _calculate_results(self) -> BacktestResult:
        """Calculate final backtest metrics."""
        if not self.trades:
            return BacktestResult(
                rr_ratio=self.rr_ratio,
                total_trades=0, win_rate=0, total_pnl=0,
                profit_factor=0, max_drawdown=0, sharpe_ratio=0,
                avg_win=0, avg_loss=0
            )

        wins = [t for t in self.trades if t.pnl > 0]
        losses = [t for t in self.trades if t.pnl <= 0]

        win_rate = len(wins) / len(self.trades) * 100 if self.trades else 0
        total_pnl = sum(t.pnl for t in self.trades)

        total_wins = sum(t.pnl for t in wins) if wins else 0
        total_losses = abs(sum(t.pnl for t in losses)) if losses else 0
        profit_factor = total_wins / total_losses if total_losses > 0 else float('inf')

        avg_win = total_wins / len(wins) if wins else 0
        avg_loss = total_losses / len(losses) if losses else 0

        # Sharpe ratio (simplified daily)
        if self.daily_returns and len(self.daily_returns) > 1:
            mean_ret = np.mean(self.daily_returns)
            std_ret = np.std(self.daily_returns)
            sharpe = (mean_ret * 252) / (std_ret * np.sqrt(252)) if std_ret > 0 else 0
        else:
            sharpe = 0

        return BacktestResult(
            rr_ratio=self.rr_ratio,
            total_trades=len(self.trades),
            win_rate=win_rate,
            total_pnl=total_pnl,
            profit_factor=profit_factor,
            max_drawdown=self.max_dd,
            sharpe_ratio=sharpe,
            avg_win=avg_win,
            avg_loss=avg_loss
        )


# =============================================================================
# MAIN
# =============================================================================

def run_rr_sweep(months: int = 6, verbose: bool = True) -> List[BacktestResult]:
    """Run backtest across all R:R ratios."""
    rr_ratios = [1.5, 2.0, 2.5, 3.0, 3.5]
    results = []

    # Load symbols once
    symbols = load_validated_symbols()
    total_symbols = sum(len(s) for s in symbols.values())

    print(f"\n{'#'*80}")
    print(f"# R:R EXTENDED BACKTEST - Testing {len(rr_ratios)} R:R ratios")
    print(f"# Total symbols: {total_symbols} | Period: {months} months")
    print(f"{'#'*80}")

    for rr in rr_ratios:
        bt = RRBacktester(rr_ratio=rr, months=months)
        result = bt.run(symbols, verbose=verbose)
        results.append(result)

        print(f"\n[R:R={rr}] Trades: {result.total_trades}, "
              f"WR: {result.win_rate:.1f}%, P&L: ${result.total_pnl:,.0f}, "
              f"PF: {result.profit_factor:.2f}, DD: {result.max_drawdown:.1f}%")

    return results


def print_results_table(results: List[BacktestResult]):
    """Print formatted results table."""
    print(f"\n{'='*90}")
    print("R:R RATIO COMPARISON - SUMMARY")
    print(f"{'='*90}\n")

    # Header
    print(f"{'R:R':<6} {'Trades':>8} {'WR%':>8} {'P&L':>12} {'PF':>8} {'Sharpe':>8} {'MaxDD':>8} {'AvgWin':>10} {'AvgLoss':>10}")
    print('-' * 90)

    # Sort by Sharpe (primary metric)
    sorted_results = sorted(results, key=lambda x: x.sharpe_ratio, reverse=True)

    for r in sorted_results:
        marker = ' <-- BEST' if r == sorted_results[0] else ''
        print(f"{r.rr_ratio:<6.1f} {r.total_trades:>8} {r.win_rate:>7.1f}% ${r.total_pnl:>10,.0f} "
              f"{r.profit_factor:>7.2f} {r.sharpe_ratio:>7.3f} {r.max_drawdown:>7.1f}% "
              f"${r.avg_win:>8,.0f} ${r.avg_loss:>8,.0f}{marker}")

    print(f"\n{'='*90}")

    # Recommendation
    best = sorted_results[0]
    print(f"\nRECOMMENDATION: R:R = {best.rr_ratio}")
    print(f"  - Best Sharpe Ratio: {best.sharpe_ratio:.3f}")
    print(f"  - Profit Factor: {best.profit_factor:.2f}")
    print(f"  - Total P&L: ${best.total_pnl:,.2f}")
    print(f"  - Max Drawdown: {best.max_drawdown:.1f}%")

    # Save results to JSON
    output_path = Path(__file__).parent / 'results' / 'rr_extended_results.json'
    output_path.parent.mkdir(exist_ok=True)

    with open(output_path, 'w') as f:
        json.dump({
            'timestamp': datetime.now().isoformat(),
            'results': [r.to_dict() for r in results],
            'recommendation': best.rr_ratio
        }, f, indent=2)

    print(f"\nResults saved to: {output_path}")


def main():
    parser = argparse.ArgumentParser(description='R:R Extended Backtest')
    parser.add_argument('--months', type=int, default=6,
                        help='Backtest period in months (default: 6)')
    parser.add_argument('--quick', action='store_true',
                        help='Quick run with fewer symbols for testing')
    parser.add_argument('--quiet', action='store_true',
                        help='Suppress verbose output')
    args = parser.parse_args()

    results = run_rr_sweep(
        months=1 if args.quick else args.months,
        verbose=not args.quiet
    )

    print_results_table(results)


if __name__ == '__main__':
    main()
