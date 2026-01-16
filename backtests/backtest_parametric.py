#!/usr/bin/env python3
"""
Parametric Backtest Runner
==========================
Runs multiple backtests with different parameter configurations.

Usage:
    python backtests/backtest_parametric.py --test A  # Score threshold test
    python backtests/backtest_parametric.py --test B  # Trailing stop test
    python backtests/backtest_parametric.py --test C  # Symbol filter test
    python backtests/backtest_parametric.py --test D  # Region test
    python backtests/backtest_parametric.py --test E  # Signal-aware trailing stop test
    python backtests/backtest_parametric.py --all     # All tests
"""

import argparse
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import json

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd
import yfinance as yf

from src.signals.unified_scorer import UnifiedSignalScorer

# =============================================================================
# BASE CONFIGURATION
# =============================================================================

INITIAL_CAPITAL = 10_000.0
MAX_POSITIONS = 5
MAX_CRYPTO = 3
MAX_STOCKS = 3
MAX_POSITION_PCT = 0.20
BREAKEVEN_PCT = 0.75
COMMISSION_CRYPTO = 0.0014
COMMISSION_STOCK = 0.001

# Symbol lists by category
CRYPTO_SYMBOLS = [
    'BTC-USD', 'ETH-USD', 'SOL-USD', 'DOT-USD', 'ADA-USD',
    'ATOM-USD', 'NEAR-USD', 'AVAX-USD', 'LINK-USD', 'DOGE-USD',
    'BNB-USD', 'LTC-USD', 'XRP-USD'
]

QUANTUM_SYMBOLS = ['IONQ', 'RGTI', 'QBTS', 'ARQQ', 'QUBT']

US_STOCK_SYMBOLS = [
    'IONQ', 'RGTI', 'QBTS', 'ARQQ', 'QUBT',  # Quantum
    'SOXS', 'SOXL', 'NVDA', 'AMD', 'SMCI',   # Semiconductors
    'HOOD', 'UPST', 'SOFI', 'AFRM',          # Fintech
    'LABD', 'TZA', 'MSTR', 'COIN'            # Leveraged/Crypto stocks
]

EUROPE_SYMBOLS = [
    'BA.L', 'RIO.L', 'BARC.L', 'RR.L', 'LLOY.L',  # UK
    'TEF.MC', 'SAN.MC', 'BBVA.MC', 'IBE.MC',       # Spain
    'BNP.PA', 'ENEL.MI', 'UCG.MI', 'RWE.DE'        # France/Italy/Germany
]

# =============================================================================
# TEST CONFIGURATIONS
# =============================================================================

@dataclass
class TestConfig:
    name: str
    description: str
    symbols: List[str]
    interval: str  # '4h', '1h', '5m'
    agg_min_score: int = 35
    con_min_score: int = 40
    hybrid_min_score: int = 40
    smart_min_score: int = 40
    carver_min_score: int = 40
    atr_trail_stock: float = 1.5
    atr_trail_crypto: float = 2.0
    atr_trail_leveraged: float = 2.5
    months: int = 3
    # Signal-aware trailing stop settings
    signal_aware_trailing: bool = False
    signal_aware_max_resets: int = 2
    signal_aware_cooldown_bars: int = 6  # ~30 min at 5m interval, ~6 bars at 4h
    signal_aware_min_score: int = 20


# Test A: Score threshold comparison for AGG
TEST_A_BASELINE = TestConfig(
    name="A1_AGG_Score35",
    description="AGG with score >= 35 (baseline)",
    symbols=CRYPTO_SYMBOLS,
    interval='4h',
    agg_min_score=35
)

TEST_A_VARIANT = TestConfig(
    name="A2_AGG_Score40",
    description="AGG with score >= 40 (stricter)",
    symbols=CRYPTO_SYMBOLS,
    interval='4h',
    agg_min_score=40
)

# Test B: Trailing stop multiplier comparison
TEST_B_BASELINE = TestConfig(
    name="B1_Trail_1.5x",
    description="Stock trailing stop 1.5x ATR (baseline)",
    symbols=CRYPTO_SYMBOLS,
    interval='4h',
    atr_trail_stock=1.5,
    atr_trail_crypto=2.0
)

TEST_B_VARIANT = TestConfig(
    name="B2_Trail_2.0x",
    description="Stock trailing stop 2.0x ATR (wider)",
    symbols=CRYPTO_SYMBOLS,
    interval='4h',
    atr_trail_stock=2.0,
    atr_trail_crypto=2.5
)

# Test C: Exclude quantum (for US stocks)
TEST_C_WITH_QUANTUM = TestConfig(
    name="C1_WithQuantum",
    description="US stocks including quantum",
    symbols=US_STOCK_SYMBOLS,
    interval='1h',
    months=2  # Shorter for US stocks
)

TEST_C_NO_QUANTUM = TestConfig(
    name="C2_NoQuantum",
    description="US stocks excluding quantum",
    symbols=[s for s in US_STOCK_SYMBOLS if s not in QUANTUM_SYMBOLS],
    interval='1h',
    months=2
)

# Test D: Region comparison
TEST_D_US_ONLY = TestConfig(
    name="D1_US_Only",
    description="US stocks only",
    symbols=US_STOCK_SYMBOLS,
    interval='1h',
    months=2
)

TEST_D_CRYPTO_ONLY = TestConfig(
    name="D2_Crypto_Only",
    description="Crypto only",
    symbols=CRYPTO_SYMBOLS,
    interval='4h',
    months=3
)

TEST_D_EUROPE_ONLY = TestConfig(
    name="D3_Europe_Only",
    description="European stocks only",
    symbols=EUROPE_SYMBOLS,
    interval='4h',
    months=3
)

# Test E: Signal-aware trailing stop comparison
TEST_E_WITHOUT_SIGNAL_AWARE = TestConfig(
    name="E1_NoSignalAware",
    description="Standard trailing stops (baseline)",
    symbols=CRYPTO_SYMBOLS,
    interval='4h',
    signal_aware_trailing=False,
    months=3
)

TEST_E_WITH_SIGNAL_AWARE = TestConfig(
    name="E2_WithSignalAware",
    description="Signal-aware trailing stops (re-evaluate signal before exit)",
    symbols=CRYPTO_SYMBOLS,
    interval='4h',
    signal_aware_trailing=True,
    signal_aware_max_resets=2,
    signal_aware_cooldown_bars=6,
    signal_aware_min_score=20,
    months=3
)

# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class Position:
    symbol: str
    direction: str
    entry_price: float
    shares: float
    stop_loss: float
    target: float
    entry_time: datetime
    entry_commission: float
    atr: float
    highest_price: float = 0.0
    lowest_price: float = float('inf')
    trailing_stop: Optional[float] = None
    at_breakeven: bool = False
    signal_quality: str = ""
    signal_score: float = 0.0
    # Signal-aware trailing stop fields
    trailing_resets: int = 0
    last_reset_bar: int = -999  # Bar index of last reset (for cooldown)


@dataclass
class Trade:
    symbol: str
    direction: str
    entry_price: float
    exit_price: float
    shares: float
    entry_time: datetime
    exit_time: datetime
    pnl: float
    pnl_pct: float
    exit_reason: str


@dataclass
class Portfolio:
    name: str
    cash: float = INITIAL_CAPITAL
    positions: Dict[str, Position] = field(default_factory=dict)
    trades: List[Trade] = field(default_factory=list)
    total_commissions: float = 0.0
    equity_curve: List[float] = field(default_factory=list)

    def get_equity(self, prices: Dict[str, float]) -> float:
        position_value = sum(
            p.shares * prices.get(p.symbol, p.entry_price)
            for p in self.positions.values()
        )
        return self.cash + position_value


# =============================================================================
# BACKTESTER
# =============================================================================

class ParametricBacktester:
    def __init__(self, config: TestConfig):
        self.config = config
        self.symbols = config.symbols
        self.scorer = UnifiedSignalScorer()

        # Entry thresholds from config (5 portfolios)
        self.entry_thresholds = {
            'AGGRESSIVE': {'min_quality': ['EXCELLENT'], 'min_score': config.agg_min_score},
            'CONSERVATIVE': {'min_quality': ['EXCELLENT', 'GOOD'], 'min_score': config.con_min_score},
            'HYBRID': {'min_quality': ['EXCELLENT', 'GOOD'], 'min_score': config.hybrid_min_score},
            'SMART': {'min_quality': ['EXCELLENT', 'GOOD'], 'min_score': config.smart_min_score},
            'CARVER': {'min_quality': ['EXCELLENT', 'GOOD'], 'min_score': config.carver_min_score}
        }

        # ATR multipliers from config
        self.atr_trail = {
            'crypto': config.atr_trail_crypto,
            'stock': config.atr_trail_stock,
            'leveraged': config.atr_trail_leveraged
        }

        # Calculate dates
        self.end_date = datetime.now()
        self.start_date = self.end_date - timedelta(days=config.months * 30)

        # Portfolios (5 portfolios matching V3)
        self.aggressive = Portfolio(name='AGGRESSIVE')
        self.conservative = Portfolio(name='CONSERVATIVE')
        self.hybrid = Portfolio(name='HYBRID')
        self.smart = Portfolio(name='SMART')
        self.carver = Portfolio(name='CARVER')

        # Data
        self.data: Dict[str, pd.DataFrame] = {}
        self.current_prices: Dict[str, float] = {}

    def load_data(self) -> bool:
        """Load historical data."""
        print(f"\n  Loading {len(self.symbols)} symbols ({self.config.interval})...")

        for symbol in self.symbols:
            try:
                df = yf.download(
                    symbol,
                    start=self.start_date,
                    end=self.end_date,
                    interval=self.config.interval,
                    progress=False
                )
                if len(df) > 50:
                    if isinstance(df.columns, pd.MultiIndex):
                        df.columns = df.columns.get_level_values(0)
                    self.data[symbol] = df
            except Exception:
                pass

        print(f"  Loaded {len(self.data)} symbols")
        return len(self.data) > 0

    def _calculate_atr(self, df: pd.DataFrame, period: int = 14) -> float:
        if len(df) < period:
            return 0.0
        high = df['High'].values
        low = df['Low'].values
        close = df['Close'].values
        tr = np.maximum(high[1:] - low[1:],
                       np.maximum(np.abs(high[1:] - close[:-1]),
                                 np.abs(low[1:] - close[:-1])))
        return float(np.mean(tr[-period:]))

    def _is_crypto(self, symbol: str) -> bool:
        return '-USD' in symbol

    def _is_leveraged(self, symbol: str) -> bool:
        leveraged = ['SOXS', 'SOXL', 'LABD', 'LABU', 'TZA', 'BOIL', 'JDST', 'DUST']
        return symbol in leveraged

    def _generate_signal(self, symbol: str, df: pd.DataFrame) -> Optional[Dict]:
        if len(df) < 50:
            return None
        try:
            signal = self.scorer.generate_signal(df)
            if signal is None:
                return None

            score = float(signal.score)
            direction = str(signal.direction)
            quality = str(signal.entry_quality)

            if direction == 'NEUTRAL':
                return None

            return {
                'symbol': symbol,
                'score': score,
                'direction': 'long' if 'LONG' in direction else 'short',
                'quality': quality,
                'price': float(signal.price),
                'atr': self._calculate_atr(df),
                'stop_loss': float(signal.stop_loss),
                'target': float(signal.target)
            }
        except Exception:
            return None

    def _can_enter(self, portfolio: Portfolio, signal: Dict) -> bool:
        if signal['symbol'] in portfolio.positions:
            return False
        if len(portfolio.positions) >= MAX_POSITIONS:
            return False

        crypto_count = sum(1 for s in portfolio.positions if '-USD' in s)
        if '-USD' in signal['symbol'] and crypto_count >= MAX_CRYPTO:
            return False

        thresholds = self.entry_thresholds[portfolio.name]
        if signal['quality'] not in thresholds['min_quality']:
            return False
        if abs(signal['score']) < thresholds['min_score']:
            return False

        return True

    def _enter_position(self, portfolio: Portfolio, signal: Dict, timestamp: datetime) -> Optional[Position]:
        equity = portfolio.cash + sum(p.shares * p.entry_price for p in portfolio.positions.values())
        position_value = min(equity * MAX_POSITION_PCT, portfolio.cash)

        commission = position_value * (COMMISSION_CRYPTO if self._is_crypto(signal['symbol']) else COMMISSION_STOCK)
        available = position_value - commission
        if available <= 0:
            return None

        shares = available / signal['price']

        position = Position(
            symbol=signal['symbol'],
            direction=signal['direction'],
            entry_price=signal['price'],
            shares=shares,
            stop_loss=signal['stop_loss'],
            target=signal['target'],
            entry_time=timestamp,
            entry_commission=commission,
            atr=signal['atr'],
            highest_price=signal['price'],
            lowest_price=signal['price'],
            signal_quality=signal['quality'],
            signal_score=signal['score']
        )

        portfolio.cash -= (shares * signal['price'] + commission)
        portfolio.total_commissions += commission
        portfolio.positions[signal['symbol']] = position
        return position

    def _update_position(self, position: Position, price: float) -> Tuple[Optional[str], Optional[float]]:
        if price > position.highest_price:
            position.highest_price = price
        if price < position.lowest_price:
            position.lowest_price = price

        if position.direction == 'long':
            pnl_pct = ((price - position.entry_price) / position.entry_price) * 100
        else:
            pnl_pct = ((position.entry_price - price) / position.entry_price) * 100

        # Breakeven
        if pnl_pct >= BREAKEVEN_PCT and not position.at_breakeven:
            total_comm = position.entry_commission * 2
            comm_per_share = total_comm / position.shares if position.shares > 0 else 0

            if position.direction == 'long':
                breakeven_price = position.entry_price + comm_per_share
                position.trailing_stop = max(position.trailing_stop or 0, breakeven_price)
            else:
                breakeven_price = position.entry_price - comm_per_share
                position.trailing_stop = min(position.trailing_stop or float('inf'), breakeven_price)
            position.at_breakeven = True

        # ATR trailing
        if position.atr > 0 and position.at_breakeven:
            symbol = position.symbol
            if self._is_crypto(symbol):
                atr_mult = self.atr_trail['crypto']
            elif self._is_leveraged(symbol):
                atr_mult = self.atr_trail['leveraged']
            else:
                atr_mult = self.atr_trail['stock']

            trail_distance = position.atr * atr_mult

            if position.direction == 'long':
                new_trail = position.highest_price - trail_distance
                if position.trailing_stop is None or new_trail > position.trailing_stop:
                    position.trailing_stop = new_trail
            else:
                new_trail = position.lowest_price + trail_distance
                if position.trailing_stop is None or new_trail < position.trailing_stop:
                    position.trailing_stop = new_trail

        # Check stops
        stop = position.trailing_stop or position.stop_loss
        if position.direction == 'long':
            if price <= stop:
                return ('TRAILING_STOP' if position.at_breakeven else 'STOP_LOSS', stop)
        else:
            if price >= stop:
                return ('TRAILING_STOP' if position.at_breakeven else 'STOP_LOSS', stop)

        # Check target
        if position.direction == 'long' and price >= position.target:
            return ('TARGET', position.target)
        if position.direction == 'short' and price <= position.target:
            return ('TARGET', position.target)

        return (None, None)

    def _should_reset_trailing_stop(
        self,
        position: Position,
        symbol: str,
        df: pd.DataFrame,
        bar_idx: int
    ) -> Tuple[bool, Optional[float]]:
        """
        Check if trailing stop should be reset instead of exiting.

        Signal-aware trailing stops: When a trailing stop is hit, re-evaluate
        the current signal. If it still supports the position direction and
        meets minimum score requirements, reset the trailing stop instead of exiting.

        Returns:
            (should_reset, new_score): True if stop should be reset, plus the new signal score
        """
        if not self.config.signal_aware_trailing:
            return False, None

        # Check max resets
        if position.trailing_resets >= self.config.signal_aware_max_resets:
            return False, None

        # Check cooldown (bars since last reset)
        bars_since_reset = bar_idx - position.last_reset_bar
        if bars_since_reset < self.config.signal_aware_cooldown_bars:
            return False, None

        # Re-evaluate signal at current bar
        try:
            signal = self._generate_signal(symbol, df.iloc[:bar_idx+1])
            if signal is None:
                return False, None

            new_score = signal['score']
            new_direction = signal['direction']

            # Check direction alignment
            if position.direction == 'long' and new_score <= 0:
                return False, new_score
            if position.direction == 'short' and new_score >= 0:
                return False, new_score

            # Check minimum score
            if abs(new_score) < self.config.signal_aware_min_score:
                return False, new_score

            # Signal still valid - should reset!
            return True, new_score

        except Exception:
            return False, None

    def _reset_trailing_stop(
        self,
        position: Position,
        bar_idx: int
    ) -> None:
        """Reset trailing stop to initial stop loss level."""
        position.trailing_stop = position.stop_loss
        position.at_breakeven = False
        position.trailing_resets += 1
        position.last_reset_bar = bar_idx

    def _exit_position(self, portfolio: Portfolio, symbol: str, exit_price: float,
                       exit_reason: str, timestamp: datetime) -> Optional[Trade]:
        if symbol not in portfolio.positions:
            return None

        position = portfolio.positions[symbol]
        exit_commission = (position.shares * exit_price) * (
            COMMISSION_CRYPTO if self._is_crypto(symbol) else COMMISSION_STOCK
        )

        if position.direction == 'long':
            gross_pnl = (exit_price - position.entry_price) * position.shares
            pnl_pct = ((exit_price - position.entry_price) / position.entry_price) * 100
        else:
            gross_pnl = (position.entry_price - exit_price) * position.shares
            pnl_pct = ((position.entry_price - exit_price) / position.entry_price) * 100

        net_pnl = gross_pnl - position.entry_commission - exit_commission

        trade = Trade(
            symbol=symbol,
            direction=position.direction,
            entry_price=position.entry_price,
            exit_price=exit_price,
            shares=position.shares,
            entry_time=position.entry_time,
            exit_time=timestamp,
            pnl=net_pnl,
            pnl_pct=pnl_pct,
            exit_reason=exit_reason
        )

        if position.direction == 'long':
            portfolio.cash += (position.shares * exit_price) - exit_commission
        else:
            portfolio.cash += (position.shares * position.entry_price) + gross_pnl - exit_commission

        portfolio.total_commissions += exit_commission
        portfolio.trades.append(trade)
        del portfolio.positions[symbol]
        return trade

    def run(self) -> Dict:
        """Run backtest."""
        if not self.load_data():
            return {}

        all_timestamps = set()
        for df in self.data.values():
            all_timestamps.update(df.index.tolist())
        timestamps = sorted(all_timestamps)

        print(f"  Running {len(timestamps)} bars...")

        for timestamp in timestamps:
            self.current_prices = {}
            for symbol, df in self.data.items():
                if timestamp in df.index:
                    self.current_prices[symbol] = float(df.loc[timestamp, 'Close'])

            # Get current bar index for signal-aware trailing
            bar_idx = len([t for t in timestamps if t <= timestamp]) - 1

            for portfolio in [self.aggressive, self.conservative, self.hybrid, self.smart, self.carver]:
                # Update positions
                for symbol in list(portfolio.positions.keys()):
                    if symbol not in self.current_prices:
                        continue
                    price = self.current_prices[symbol]
                    position = portfolio.positions[symbol]
                    exit_reason, exit_price = self._update_position(position, price)
                    if exit_reason:
                        # Signal-aware trailing: Check if should reset instead of exit
                        if exit_reason == 'TRAILING_STOP' and symbol in self.data:
                            should_reset, new_score = self._should_reset_trailing_stop(
                                position, symbol, self.data[symbol],
                                self.data[symbol].index.get_loc(timestamp) if timestamp in self.data[symbol].index else -1
                            )
                            if should_reset:
                                self._reset_trailing_stop(position, bar_idx)
                                continue  # Don't exit, continue to next position
                        self._exit_position(portfolio, symbol, exit_price, exit_reason, timestamp)

                # New signals
                for symbol, df in self.data.items():
                    if timestamp not in df.index:
                        continue
                    idx = df.index.get_loc(timestamp)
                    if idx < 50:
                        continue
                    signal = self._generate_signal(symbol, df.iloc[:idx+1])
                    if signal and self._can_enter(portfolio, signal):
                        self._enter_position(portfolio, signal, timestamp)

                # Record equity
                portfolio.equity_curve.append(portfolio.get_equity(self.current_prices))

        # Close remaining
        for portfolio in [self.aggressive, self.conservative, self.hybrid, self.smart, self.carver]:
            for symbol in list(portfolio.positions.keys()):
                if symbol in self.current_prices:
                    self._exit_position(portfolio, symbol, self.current_prices[symbol],
                                       'END_OF_BACKTEST', timestamps[-1])

        return self._calculate_results()

    def _calculate_results(self) -> Dict:
        """Calculate results."""
        results = {'config': self.config.name, 'description': self.config.description}

        for portfolio in [self.aggressive, self.conservative, self.hybrid, self.smart, self.carver]:
            trades = portfolio.trades
            wins = [t for t in trades if t.pnl >= 0]
            losses = [t for t in trades if t.pnl < 0]

            total_pnl = sum(t.pnl for t in trades)
            equity = INITIAL_CAPITAL + total_pnl
            win_rate = len(wins) / len(trades) * 100 if trades else 0

            gross_profit = sum(t.pnl for t in wins) if wins else 0
            gross_loss = abs(sum(t.pnl for t in losses)) if losses else 0
            profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')

            max_dd = 0
            peak = INITIAL_CAPITAL
            for eq in portfolio.equity_curve:
                if eq > peak:
                    peak = eq
                dd = (peak - eq) / peak * 100
                if dd > max_dd:
                    max_dd = dd

            results[portfolio.name] = {
                'equity': equity,
                'pnl': total_pnl,
                'pnl_pct': (total_pnl / INITIAL_CAPITAL) * 100,
                'trades': len(trades),
                'wins': len(wins),
                'losses': len(losses),
                'win_rate': win_rate,
                'profit_factor': profit_factor,
                'max_drawdown': max_dd,
                'avg_win': np.mean([t.pnl for t in wins]) if wins else 0,
                'avg_loss': np.mean([t.pnl for t in losses]) if losses else 0,
                'commissions': portfolio.total_commissions
            }

        return results


def format_results(results: Dict) -> str:
    """Format results for display."""
    lines = []
    lines.append(f"\n{'='*60}")
    lines.append(f"TEST: {results.get('config', 'Unknown')}")
    lines.append(f"  {results.get('description', '')}")
    lines.append(f"{'='*60}")

    for name in ['AGGRESSIVE', 'CONSERVATIVE', 'HYBRID', 'SMART', 'CARVER']:
        r = results.get(name, {})
        pnl = r.get('pnl', 0)
        pnl_pct = r.get('pnl_pct', 0)
        wr = r.get('win_rate', 0)
        pf = r.get('profit_factor', 0)
        trades = r.get('trades', 0)
        dd = r.get('max_drawdown', 0)

        pnl_str = f"${pnl:+,.0f}" if abs(pnl) < 10000 else f"${pnl:+,.0f}"
        lines.append(f"  {name:<12} P&L: {pnl_str:>8} ({pnl_pct:+.1f}%)  WR: {wr:.0f}%  PF: {pf:.2f}  Trades: {trades}  DD: {dd:.1f}%")

    return '\n'.join(lines)


def run_test_pair(test_a: TestConfig, test_b: TestConfig) -> Tuple[Dict, Dict]:
    """Run two tests and return results."""
    print(f"\n{'='*60}")
    print(f"Running: {test_a.name} vs {test_b.name}")
    print(f"{'='*60}")

    print(f"\n[{test_a.name}] {test_a.description}")
    bt_a = ParametricBacktester(test_a)
    results_a = bt_a.run()

    print(f"\n[{test_b.name}] {test_b.description}")
    bt_b = ParametricBacktester(test_b)
    results_b = bt_b.run()

    return results_a, results_b


def compare_results(results_a: Dict, results_b: Dict) -> str:
    """Compare two result sets."""
    lines = []
    lines.append(f"\n{'='*70}")
    lines.append("COMPARISON")
    lines.append(f"{'='*70}")

    name_a = results_a.get('config', 'A')
    name_b = results_b.get('config', 'B')

    lines.append(f"{'Portfolio':<12} | {name_a:^20} | {name_b:^20} | {'Winner':^12}")
    lines.append("-" * 70)

    for portfolio in ['AGGRESSIVE', 'CONSERVATIVE', 'HYBRID', 'SMART', 'CARVER']:
        r_a = results_a.get(portfolio, {})
        r_b = results_b.get(portfolio, {})

        pnl_a = r_a.get('pnl', 0)
        pnl_b = r_b.get('pnl', 0)

        winner = name_a if pnl_a > pnl_b else name_b if pnl_b > pnl_a else "TIE"

        lines.append(f"{portfolio:<12} | ${pnl_a:>+8,.0f} ({r_a.get('win_rate', 0):>4.0f}% WR) | ${pnl_b:>+8,.0f} ({r_b.get('win_rate', 0):>4.0f}% WR) | {winner}")

    lines.append("-" * 70)

    # Overall winner
    total_a = sum(results_a.get(p, {}).get('pnl', 0) for p in ['AGGRESSIVE', 'CONSERVATIVE', 'HYBRID', 'SMART', 'CARVER'])
    total_b = sum(results_b.get(p, {}).get('pnl', 0) for p in ['AGGRESSIVE', 'CONSERVATIVE', 'HYBRID', 'SMART', 'CARVER'])

    overall_winner = name_a if total_a > total_b else name_b
    lines.append(f"{'TOTAL':<12} | ${total_a:>+8,.0f}               | ${total_b:>+8,.0f}               | {overall_winner}")
    lines.append(f"{'='*70}")

    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description='Parametric Backtest Runner')
    parser.add_argument('--test', type=str, choices=['A', 'B', 'C', 'D', 'E'], help='Run specific test')
    parser.add_argument('--all', action='store_true', help='Run all tests')
    args = parser.parse_args()

    all_results = []

    if args.test == 'A' or args.all:
        print("\n" + "=" * 70)
        print("TEST A: Score Threshold Comparison (AGG 35 vs 40)")
        print("=" * 70)
        results_a1, results_a2 = run_test_pair(TEST_A_BASELINE, TEST_A_VARIANT)
        print(format_results(results_a1))
        print(format_results(results_a2))
        print(compare_results(results_a1, results_a2))
        all_results.append(('A', results_a1, results_a2))

    if args.test == 'B' or args.all:
        print("\n" + "=" * 70)
        print("TEST B: Trailing Stop Comparison (1.5x vs 2.0x ATR)")
        print("=" * 70)
        results_b1, results_b2 = run_test_pair(TEST_B_BASELINE, TEST_B_VARIANT)
        print(format_results(results_b1))
        print(format_results(results_b2))
        print(compare_results(results_b1, results_b2))
        all_results.append(('B', results_b1, results_b2))

    if args.test == 'C' or args.all:
        print("\n" + "=" * 70)
        print("TEST C: Quantum Stocks Impact (With vs Without)")
        print("=" * 70)
        results_c1, results_c2 = run_test_pair(TEST_C_WITH_QUANTUM, TEST_C_NO_QUANTUM)
        print(format_results(results_c1))
        print(format_results(results_c2))
        print(compare_results(results_c1, results_c2))
        all_results.append(('C', results_c1, results_c2))

    if args.test == 'D' or args.all:
        print("\n" + "=" * 70)
        print("TEST D: Region Comparison (US vs Crypto vs Europe)")
        print("=" * 70)

        print(f"\n[D1] US Only")
        bt_d1 = ParametricBacktester(TEST_D_US_ONLY)
        results_d1 = bt_d1.run()
        print(format_results(results_d1))

        print(f"\n[D2] Crypto Only")
        bt_d2 = ParametricBacktester(TEST_D_CRYPTO_ONLY)
        results_d2 = bt_d2.run()
        print(format_results(results_d2))

        print(f"\n[D3] Europe Only")
        bt_d3 = ParametricBacktester(TEST_D_EUROPE_ONLY)
        results_d3 = bt_d3.run()
        print(format_results(results_d3))

        # Comparison table
        print(f"\n{'='*100}")
        print("REGION COMPARISON")
        print(f"{'='*100}")
        print(f"{'Region':<10} | {'AGG':>8} | {'CON':>8} | {'HYB':>8} | {'SMART':>8} | {'CARV':>8} | {'Total':>10}")
        print("-" * 100)

        for name, results in [('US', results_d1), ('Crypto', results_d2), ('Europe', results_d3)]:
            agg = results.get('AGGRESSIVE', {}).get('pnl', 0)
            con = results.get('CONSERVATIVE', {}).get('pnl', 0)
            hyb = results.get('HYBRID', {}).get('pnl', 0)
            smt = results.get('SMART', {}).get('pnl', 0)
            crv = results.get('CARVER', {}).get('pnl', 0)
            total = agg + con + hyb + smt + crv
            print(f"{name:<10} | ${agg:>+6,.0f} | ${con:>+6,.0f} | ${hyb:>+6,.0f} | ${smt:>+6,.0f} | ${crv:>+6,.0f} | ${total:>+8,.0f}")

        print(f"{'='*80}")
        all_results.append(('D', results_d1, results_d2, results_d3))

    if args.test == 'E' or args.all:
        print("\n" + "=" * 70)
        print("TEST E: Signal-Aware Trailing Stop Comparison")
        print("=" * 70)
        results_e1, results_e2 = run_test_pair(TEST_E_WITHOUT_SIGNAL_AWARE, TEST_E_WITH_SIGNAL_AWARE)
        print(format_results(results_e1))
        print(format_results(results_e2))
        print(compare_results(results_e1, results_e2))

        # Additional metrics for signal-aware trailing
        print(f"\n{'='*70}")
        print("SIGNAL-AWARE TRAILING ANALYSIS")
        print(f"{'='*70}")
        print("Note: Signal-aware trailing resets the trailing stop when the signal")
        print("      still supports the position direction (score >= 20).")
        print("      This can extend winning trades but also increase risk.")
        print(f"{'='*70}")

        all_results.append(('E', results_e1, results_e2))

    # Save results
    if all_results:
        output_file = Path(__file__).parent / 'backtest_results.json'
        with open(output_file, 'w') as f:
            # Convert to serializable format
            serializable = []
            for item in all_results:
                test_name = item[0]
                results = [r for r in item[1:]]
                serializable.append({
                    'test': test_name,
                    'results': results
                })
            json.dump(serializable, f, indent=2, default=str)
        print(f"\nResults saved to: {output_file}")


if __name__ == '__main__':
    main()
