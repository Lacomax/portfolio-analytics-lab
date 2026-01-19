#!/usr/bin/env python3
"""
6-Portfolio Comparison Backtest
===============================
Compares all 6 V3 portfolios: AGGRESSIVE, CONSERVATIVE, HYBRID, SMART, CARVER, REDDIT

Usage:
    python backtests/backtest_6portfolios.py                    # Full backtest (3 months crypto)
    python backtests/backtest_6portfolios.py --quick            # Quick test (1 month)
    python backtests/backtest_6portfolios.py --stocks           # US stocks (1h)
"""

import argparse
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import json
import warnings

warnings.filterwarnings('ignore')

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd
import yfinance as yf

from src.strategies.reddit_strategy import RedditStrategy
from src.signals.unified_scorer import UnifiedSignalScorer
from src.indicators.core import atr as calculate_atr

# =============================================================================
# CONFIGURATION
# =============================================================================

INITIAL_CAPITAL = 10_000.0
MAX_POSITIONS = 5
MAX_POSITION_PCT = 0.20
BREAKEVEN_PCT = 0.0075

# Portfolio score thresholds (from paper_trader_v3.py)
THRESHOLDS = {
    'AGGRESSIVE': {'min_score': 35, 'qualities': ['EXCELLENT']},
    'CONSERVATIVE': {'min_score': 40, 'qualities': ['EXCELLENT', 'GOOD']},
    'HYBRID': {'min_score': 40, 'qualities': ['EXCELLENT', 'GOOD']},
    'SMART': {'min_score': 40, 'qualities': ['EXCELLENT', 'GOOD']},
    'CARVER': {'min_score': 40, 'qualities': ['EXCELLENT', 'GOOD']},
    'REDDIT': {'min_score': 25, 'qualities': ['EXCELLENT', 'GOOD', 'FAIR']},  # Uses own strategy
}

# Symbol lists
CRYPTO_SYMBOLS = [
    'BTC-USD', 'ETH-USD', 'SOL-USD', 'AVAX-USD', 'LINK-USD',
    'ATOM-USD', 'NEAR-USD', 'DOT-USD', 'ADA-USD'
]

US_STOCK_SYMBOLS = [
    'NVDA', 'AMD', 'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'META', 'TSLA',
    'HOOD', 'SOFI', 'COIN'
]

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
    stop_loss: float
    target: float
    portfolio: str
    trailing_stop: float = 0.0
    at_breakeven: bool = False

    def unrealized_pnl(self, current_price: float) -> float:
        if self.direction == 'long':
            return (current_price - self.entry_price) * self.shares
        return (self.entry_price - current_price) * self.shares

    def unrealized_pct(self, current_price: float) -> float:
        if self.direction == 'long':
            return (current_price - self.entry_price) / self.entry_price * 100
        return (self.entry_price - current_price) / self.entry_price * 100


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


@dataclass
class PortfolioResult:
    name: str
    trades: List[Trade] = field(default_factory=list)
    equity: float = INITIAL_CAPITAL

    @property
    def total_pnl(self) -> float:
        return sum(t.pnl for t in self.trades)

    @property
    def win_rate(self) -> float:
        if not self.trades:
            return 0.0
        return sum(1 for t in self.trades if t.pnl > 0) / len(self.trades) * 100

    @property
    def profit_factor(self) -> float:
        gross_profit = sum(t.pnl for t in self.trades if t.pnl > 0)
        gross_loss = abs(sum(t.pnl for t in self.trades if t.pnl < 0))
        return gross_profit / gross_loss if gross_loss > 0 else float('inf')

    @property
    def max_drawdown(self) -> float:
        if not self.trades:
            return 0.0
        equity_curve = [INITIAL_CAPITAL]
        for t in self.trades:
            equity_curve.append(equity_curve[-1] + t.pnl)
        peak = equity_curve[0]
        max_dd = 0.0
        for eq in equity_curve:
            if eq > peak:
                peak = eq
            dd = (peak - eq) / peak * 100
            max_dd = max(max_dd, dd)
        return max_dd


# =============================================================================
# BACKTEST ENGINE
# =============================================================================

class SixPortfolioBacktester:
    """Backtest comparing all 6 V3 portfolios."""

    def __init__(self, symbols: List[str], interval: str = '4h', months: int = 3):
        self.symbols = symbols
        self.interval = interval
        self.months = months

        # Initialize strategies
        self.unified_scorer = UnifiedSignalScorer()
        self.reddit_strategy = RedditStrategy()

        # Results per portfolio
        self.results = {
            name: PortfolioResult(name=name)
            for name in ['AGGRESSIVE', 'CONSERVATIVE', 'HYBRID', 'SMART', 'CARVER', 'REDDIT']
        }

        # Positions per portfolio
        self.positions: Dict[str, Dict[str, Position]] = {
            name: {} for name in self.results.keys()
        }

        # Equity per portfolio
        self.equity = {name: INITIAL_CAPITAL for name in self.results.keys()}

    def _fetch_data(self, symbol: str) -> Optional[pd.DataFrame]:
        try:
            end = datetime.now()
            start = end - timedelta(days=self.months * 30)
            ticker = yf.Ticker(symbol)
            df = ticker.history(start=start, end=end, interval=self.interval)
            if df.empty or len(df) < 50:
                return None
            return df
        except Exception:
            return None

    def _get_commission(self, symbol: str) -> float:
        return 0.0014 if '-USD' in symbol else 0.001

    def _check_exit(self, pos: Position, price: float, bar: int, atr_val: float) -> Tuple[bool, str, float]:
        """Check if position should exit."""
        pnl_pct = pos.unrealized_pct(price)

        # Breakeven logic
        if not pos.at_breakeven and pnl_pct >= BREAKEVEN_PCT * 100:
            pos.at_breakeven = True
            pos.trailing_stop = pos.entry_price

        # Update trailing
        if pos.at_breakeven:
            trail_dist = atr_val * 1.5
            if pos.direction == 'long':
                pos.trailing_stop = max(pos.trailing_stop, price - trail_dist)
            else:
                pos.trailing_stop = min(pos.trailing_stop, price + trail_dist)

        # Check stops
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

    def _close_position(self, pos: Position, exit_price: float, bar: int, reason: str):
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
            portfolio=pos.portfolio
        )

        self.equity[pos.portfolio] += net_pnl
        self.results[pos.portfolio].trades.append(trade)

    def _can_enter(self, portfolio: str, signal_score: float, quality: str, direction: str) -> bool:
        """Check if portfolio allows this entry."""
        cfg = THRESHOLDS[portfolio]

        if abs(signal_score) < cfg['min_score']:
            return False

        if quality not in cfg['qualities']:
            return False

        # Direction check
        if direction == 'long' and signal_score < 0:
            return False
        if direction == 'short' and signal_score > 0:
            return False

        return True

    def _run_symbol(self, symbol: str):
        """Process one symbol through all portfolios."""
        df = self._fetch_data(symbol)
        if df is None:
            return

        print(f"  {symbol}: {len(df)} bars")

        is_crypto = '-USD' in symbol
        atr_values = calculate_atr(df['High'].values, df['Low'].values, df['Close'].values, 14)

        for i in range(50, len(df)):
            price = df['Close'].iloc[i]
            atr_val = atr_values[i] if i < len(atr_values) else atr_values[-1]
            df_slice = df.iloc[:i+1].copy()

            # Check exits for all portfolios
            for pf_name, pf_positions in self.positions.items():
                if symbol in pf_positions:
                    pos = pf_positions[symbol]
                    should_exit, reason, exit_price = self._check_exit(pos, price, i, atr_val)
                    if should_exit:
                        self._close_position(pos, exit_price, i, reason)
                        del pf_positions[symbol]

            # Generate unified signal (for AGG, CON, HYBRID, SMART, CARVER)
            unified_result = None
            try:
                unified_result = self.unified_scorer.generate_signal(df_slice, symbol)
            except:
                pass

            # Generate reddit signal
            reddit_signal = None
            try:
                reddit_signal = self.reddit_strategy.evaluate(symbol, df_slice, is_crypto=is_crypto)
            except:
                pass

            # Try entries for each portfolio
            for pf_name in self.results.keys():
                if symbol in self.positions[pf_name]:
                    continue
                if len(self.positions[pf_name]) >= MAX_POSITIONS:
                    continue

                should_enter = False
                direction = None
                stop_loss = None
                target = None

                if pf_name == 'REDDIT':
                    # Use Reddit strategy
                    if reddit_signal and reddit_signal.direction:
                        score = reddit_signal.score
                        quality = reddit_signal.quality
                        direction = reddit_signal.direction

                        if self._can_enter(pf_name, score, quality, direction):
                            should_enter = True
                            stop_loss = reddit_signal.stop_loss if reddit_signal.stop_loss else None
                            target = reddit_signal.target if reddit_signal.target else None
                else:
                    # Use unified scorer
                    if unified_result:
                        score = unified_result.score
                        quality = unified_result.entry_quality

                        if score > 0:
                            direction = 'long'
                        elif score < 0:
                            direction = 'short'

                        if direction and self._can_enter(pf_name, score, quality, direction):
                            should_enter = True

                if should_enter and direction:
                    shares = (self.equity[pf_name] * MAX_POSITION_PCT) / price

                    if not stop_loss:
                        stop_loss = price - (2 * atr_val) if direction == 'long' else price + (2 * atr_val)
                    if not target:
                        target = price + (3 * atr_val) if direction == 'long' else price - (3 * atr_val)

                    self.positions[pf_name][symbol] = Position(
                        symbol=symbol,
                        direction=direction,
                        entry_price=price,
                        entry_bar=i,
                        shares=shares,
                        stop_loss=stop_loss,
                        target=target,
                        portfolio=pf_name,
                        trailing_stop=stop_loss
                    )

        # Close remaining positions
        last_price = df['Close'].iloc[-1]
        last_bar = len(df) - 1
        for pf_name, pf_positions in self.positions.items():
            if symbol in pf_positions:
                self._close_position(pf_positions[symbol], last_price, last_bar, 'end')
                del pf_positions[symbol]

    def run(self):
        """Run full backtest."""
        print(f"\n{'='*70}")
        print(f"6-PORTFOLIO COMPARISON BACKTEST")
        print(f"{'='*70}")
        print(f"Symbols: {len(self.symbols)} | Interval: {self.interval} | Period: {self.months} months")
        print(f"{'='*70}\n")

        for symbol in self.symbols:
            self._run_symbol(symbol)

        # Update final equity
        for name, result in self.results.items():
            result.equity = self.equity[name]

    def print_results(self):
        """Print comparison table."""
        print(f"\n{'='*90}")
        print(f"RESULTS: 6-PORTFOLIO COMPARISON")
        print(f"{'='*90}\n")

        # Header
        print(f"{'Portfolio':<12} {'Trades':>8} {'Win Rate':>10} {'P&L':>12} {'Max DD':>10} {'PF':>8} {'Equity':>14}")
        print(f"{'-'*12} {'-'*8} {'-'*10} {'-'*12} {'-'*10} {'-'*8} {'-'*14}")

        # Sort by P&L
        sorted_results = sorted(self.results.values(), key=lambda x: x.total_pnl, reverse=True)

        for r in sorted_results:
            pf_str = f"{r.profit_factor:.2f}" if r.profit_factor != float('inf') else "∞"
            print(f"{r.name:<12} {len(r.trades):>8} {r.win_rate:>9.1f}% ${r.total_pnl:>10,.2f} {r.max_drawdown:>9.1f}% {pf_str:>8} ${r.equity:>12,.2f}")

        # Winner
        winner = sorted_results[0]
        print(f"\n{'='*90}")
        print(f"WINNER: {winner.name} with ${winner.total_pnl:,.2f} P&L and {winner.win_rate:.1f}% Win Rate")
        print(f"{'='*90}\n")

        return {name: {
            'trades': len(r.trades),
            'win_rate': r.win_rate,
            'pnl': r.total_pnl,
            'max_dd': r.max_drawdown,
            'pf': r.profit_factor,
            'equity': r.equity
        } for name, r in self.results.items()}


def main():
    parser = argparse.ArgumentParser(description='6-Portfolio Backtest')
    parser.add_argument('--quick', action='store_true', help='Quick 1-month test')
    parser.add_argument('--stocks', action='store_true', help='Test US stocks instead of crypto')
    parser.add_argument('--months', type=int, default=3, help='Months of data')
    args = parser.parse_args()

    symbols = US_STOCK_SYMBOLS if args.stocks else CRYPTO_SYMBOLS
    interval = '1h' if args.stocks else '4h'
    months = 1 if args.quick else args.months

    bt = SixPortfolioBacktester(symbols=symbols, interval=interval, months=months)
    bt.run()
    results = bt.print_results()

    # Save results
    output = {
        'timestamp': datetime.now().isoformat(),
        'config': {'symbols': symbols, 'interval': interval, 'months': months},
        'results': results
    }
    with open(Path(__file__).parent / 'backtest_6portfolios_results.json', 'w') as f:
        json.dump(output, f, indent=2, default=str)
    print("Results saved to backtest_6portfolios_results.json")


if __name__ == '__main__':
    main()
