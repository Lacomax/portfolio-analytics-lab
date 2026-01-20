#!/usr/bin/env python3
"""
Production-Like 6-Portfolio Backtest
====================================
Simulates real production conditions for all 6 portfolios with their unique features:

- AGGRESSIVE: EXCELLENT only, score > 35
- CONSERVATIVE: EXCELLENT/GOOD, score > 40, regime filter, no quantum
- HYBRID: CARVER logic for stocks, SMART logic for crypto
- SMART: A1-A5 (partial exits, momentum, volume filter, time exit, dynamic sizing)
- CARVER: ATR volatility targeting, Half-Kelly sizing, regime multipliers
- REDDIT: ORB + SMA/MACD + Market Structure (separate evaluation)

Usage:
    python backtests/backtest_production.py                 # Full 3-month crypto
    python backtests/backtest_production.py --stocks        # 2-month stocks
    python backtests/backtest_production.py --quick         # 1-month quick test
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
from src.strategies.reddit_strategy import RedditStrategy

# =============================================================================
# PRODUCTION CONSTANTS (from config.yaml and paper_trader_v3.py)
# =============================================================================

INITIAL_CAPITAL = 10_000.0
MAX_POSITIONS = 5
MAX_POSITION_PCT = 0.20
BREAKEVEN_PCT = 0.0075  # 0.75%

# Commissions
COMMISSION_CRYPTO = 0.0014
COMMISSION_STOCK = 0.001

# SMART A1-A5 constants
SMART_PARTIAL_EXIT_PCT = 0.015      # A1: Take 50% at +1.5%
SMART_MOMENTUM_BARS = 2              # A2: Require 2 confirming bars
SMART_VOLUME_MULTIPLIER = 1.3        # A3: Volume > 1.3x average
SMART_MAX_HOLD_BARS = 48             # A4: Max bars (~48h at 1h, ~8 days at 4h)
SMART_SCORE_EXCELLENT = 80           # A5: 100% size
SMART_SCORE_GOOD = 60                # A5: 75% size

# CARVER constants
CARVER_ATR_RISK_PCT = 0.01           # Risk 1% per trade
CARVER_MAX_POSITION_PCT = 0.15       # Max 15% (lower than 20%)
CARVER_KELLY_FRACTION = 0.5          # Half-Kelly

# Trailing stop multipliers
ATR_TRAIL_STOCK = 1.5
ATR_TRAIL_CRYPTO = 2.0

# Quantum symbols (excluded from CONSERVATIVE)
QUANTUM_SYMBOLS = {'IONQ', 'RGTI', 'QBTS', 'ARQQ', 'QUBT'}

# Symbol lists
CRYPTO_SYMBOLS = [
    'BTC-USD', 'ETH-USD', 'SOL-USD', 'AVAX-USD', 'LINK-USD',
    'ATOM-USD', 'NEAR-USD', 'DOT-USD', 'ADA-USD'
]

US_STOCK_SYMBOLS = [
    'NVDA', 'AMD', 'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'META', 'TSLA',
    'HOOD', 'SOFI', 'COIN', 'SMCI'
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
    initial_shares: float  # For partial exits
    stop_loss: float
    target: float
    portfolio: str
    trailing_stop: float = 0.0
    at_breakeven: bool = False
    partial_exit_done: bool = False
    trailing_resets: int = 0
    last_reset_bar: int = 0

    def unrealized_pnl(self, price: float) -> float:
        mult = 1 if self.direction == 'long' else -1
        return mult * (price - self.entry_price) * self.shares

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


@dataclass
class PortfolioResult:
    name: str
    trades: List[Trade] = field(default_factory=list)
    equity: float = INITIAL_CAPITAL
    partial_exits: int = 0
    trailing_resets: int = 0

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
        wins = sum(t.pnl for t in self.trades if t.pnl > 0)
        losses = abs(sum(t.pnl for t in self.trades if t.pnl < 0))
        return wins / losses if losses > 0 else float('inf')

    @property
    def max_drawdown(self) -> float:
        if not self.trades:
            return 0.0
        curve = [INITIAL_CAPITAL]
        for t in self.trades:
            curve.append(curve[-1] + t.pnl)
        peak = curve[0]
        max_dd = 0.0
        for eq in curve:
            peak = max(peak, eq)
            dd = (peak - eq) / peak * 100
            max_dd = max(max_dd, dd)
        return max_dd

    @property
    def avg_bars_held(self) -> float:
        if not self.trades:
            return 0.0
        return sum(t.bars_held for t in self.trades) / len(self.trades)


# =============================================================================
# REGIME DETECTION (simplified)
# =============================================================================

def detect_regime(closes: np.ndarray) -> str:
    """Simple regime detection based on SMA crossovers."""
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
# BACKTEST ENGINE
# =============================================================================

class ProductionBacktester:
    """Production-like backtest with all portfolio features."""

    def __init__(self, symbols: List[str], interval: str = '4h', months: int = 3):
        self.symbols = symbols
        self.interval = interval
        self.months = months
        self.is_crypto = '-USD' in symbols[0] if symbols else False

        # Strategies
        self.unified = UnifiedSignalScorer()
        self.reddit = RedditStrategy()

        # Results
        self.results = {
            name: PortfolioResult(name=name)
            for name in ['AGGRESSIVE', 'CONSERVATIVE', 'HYBRID', 'SMART', 'CARVER', 'REDDIT']
        }

        # Positions
        self.positions: Dict[str, Dict[str, Position]] = {
            name: {} for name in self.results.keys()
        }

        # Equity
        self.equity = dict.fromkeys(self.results.keys(), INITIAL_CAPITAL)

        # Win/loss tracking for Kelly (CARVER)
        self.carver_wins = 0
        self.carver_losses = 0
        self.carver_avg_win = 0.0
        self.carver_avg_loss = 0.0

        # Consecutive losses tracking (B2 cooling)
        self.consecutive_losses = dict.fromkeys(self.results.keys(), 0)
        self.cooling_until = dict.fromkeys(self.results.keys(), 0)

    def _fetch_data(self, symbol: str) -> Optional[pd.DataFrame]:
        try:
            end = datetime.now()
            start = end - timedelta(days=self.months * 30 + 10)
            ticker = yf.Ticker(symbol)
            df = ticker.history(start=start, end=end, interval=self.interval)
            if df.empty or len(df) < 60:
                return None
            return df
        except Exception as e:
            print(f"    Error fetching {symbol}: {e}")
            return None

    def _get_commission(self, symbol: str) -> float:
        return COMMISSION_CRYPTO if '-USD' in symbol else COMMISSION_STOCK

    def _get_trail_mult(self, symbol: str) -> float:
        return ATR_TRAIL_CRYPTO if '-USD' in symbol else ATR_TRAIL_STOCK

    # =========================================================================
    # ENTRY LOGIC PER PORTFOLIO
    # =========================================================================

    def _check_aggressive_entry(self, signal, symbol: str) -> Tuple[bool, str, float]:
        """AGGRESSIVE: EXCELLENT only, score > 35"""
        if not signal:
            return False, None, 1.0

        score = signal.score
        quality = signal.entry_quality

        if quality != 'EXCELLENT':
            return False, None, 1.0
        if abs(score) <= 35:
            return False, None, 1.0

        direction = 'long' if score > 0 else 'short'
        return True, direction, 1.0

    def _check_conservative_entry(self, signal, symbol: str, regime: str) -> Tuple[bool, str, float]:
        """CONSERVATIVE: EXCELLENT/GOOD, score > 40, regime filter, no quantum"""
        if not signal:
            return False, None, 1.0

        # No quantum
        if symbol in QUANTUM_SYMBOLS:
            return False, None, 1.0

        score = signal.score
        quality = signal.entry_quality

        if quality not in ['EXCELLENT', 'GOOD']:
            return False, None, 1.0
        if abs(score) <= 40:
            return False, None, 1.0

        direction = 'long' if score > 0 else 'short'

        # Regime filter
        if direction == 'long' and regime == 'BEAR':
            return False, None, 1.0
        if direction == 'short' and regime == 'BULL':
            return False, None, 1.0

        # Size adjustment for sideways
        size_mult = 0.7 if regime == 'NEUTRAL' else 1.0

        return True, direction, size_mult

    def _check_smart_entry(self, signal, symbol: str, df: pd.DataFrame, regime: str) -> Tuple[bool, str, float]:
        """SMART: CON filters + A2 momentum + A3 volume + A5 dynamic sizing"""
        if not signal:
            return False, None, 1.0

        score = signal.score
        quality = signal.entry_quality

        if quality not in ['EXCELLENT', 'GOOD']:
            return False, None, 1.0
        if abs(score) <= 40:
            return False, None, 1.0

        direction = 'long' if score > 0 else 'short'

        # Regime filter (from CON)
        if direction == 'long' and regime == 'BEAR':
            return False, None, 1.0
        if direction == 'short' and regime == 'BULL':
            return False, None, 1.0

        # A2: Momentum confirmation (2 bars in same direction)
        if len(df) >= 3:
            closes = df['Close'].values
            if direction == 'long':
                if not (closes[-1] > closes[-2] > closes[-3]):
                    return False, None, 1.0
            else:
                if not (closes[-1] < closes[-2] < closes[-3]):
                    return False, None, 1.0

        # A3: Volume filter
        if 'Volume' in df.columns and len(df) >= 21:
            vol = df['Volume'].values
            avg_vol = np.mean(vol[-21:-1])
            if vol[-1] < avg_vol * SMART_VOLUME_MULTIPLIER:
                return False, None, 1.0

        # A5: Dynamic sizing based on score
        abs_score = abs(score)
        if abs_score >= SMART_SCORE_EXCELLENT:
            size_mult = 1.0
        elif abs_score >= SMART_SCORE_GOOD:
            size_mult = 0.75
        else:
            size_mult = 0.5

        # Regime adjustment
        if regime == 'NEUTRAL':
            size_mult *= 0.7

        return True, direction, size_mult

    def _check_carver_entry(self, signal, symbol: str, atr_val: float, regime: str) -> Tuple[bool, str, float]:
        """CARVER: ATR volatility targeting + regime transitions"""
        if not signal:
            return False, None, 1.0

        score = signal.score
        quality = signal.entry_quality

        if quality not in ['EXCELLENT', 'GOOD']:
            return False, None, 1.0
        if abs(score) <= 40:
            return False, None, 1.0

        direction = 'long' if score > 0 else 'short'

        # Regime filter
        if direction == 'long' and regime == 'BEAR':
            return False, None, 1.0
        if direction == 'short' and regime == 'BULL':
            return False, None, 1.0

        # Regime transition multiplier
        regime_mult = 0.7 if regime == 'NEUTRAL' else 1.0

        # Half-Kelly sizing (simplified - use fixed fraction until enough trades)
        total_trades = self.carver_wins + self.carver_losses
        if total_trades >= 20 and self.carver_avg_loss != 0:
            win_rate = self.carver_wins / total_trades
            win_loss_ratio = abs(self.carver_avg_win / self.carver_avg_loss) if self.carver_avg_loss != 0 else 1
            kelly = win_rate - ((1 - win_rate) / win_loss_ratio)
            kelly = max(0, min(kelly * CARVER_KELLY_FRACTION, 0.10))  # Cap at 10%
            size_mult = kelly / MAX_POSITION_PCT if MAX_POSITION_PCT > 0 else 1.0
        else:
            size_mult = 0.5  # Conservative until we have data

        size_mult *= regime_mult
        size_mult = max(0.3, min(size_mult, 1.0))  # Clamp

        return True, direction, size_mult

    def _check_hybrid_entry(self, signal, reddit_signal, symbol: str, df: pd.DataFrame, regime: str, is_crypto: bool) -> Tuple[bool, str, float]:
        """HYBRID: CARVER for stocks, SMART for crypto"""
        if is_crypto:
            return self._check_smart_entry(signal, symbol, df, regime)
        else:
            atr_val = 0
            if len(df) >= 14:
                atr_vals = calculate_atr(df['High'].values, df['Low'].values, df['Close'].values, 14)
                atr_val = atr_vals[-1] if not np.isnan(atr_vals[-1]) else 0
            return self._check_carver_entry(signal, symbol, atr_val, regime)

    def _check_reddit_entry(self, reddit_signal, symbol: str) -> Tuple[bool, str, float]:
        """REDDIT: Own strategy evaluation"""
        if not reddit_signal or not reddit_signal.direction:
            return False, None, 1.0

        score = reddit_signal.score
        direction = reddit_signal.direction

        # Check score threshold
        if direction == 'long' and score < 25:
            return False, None, 1.0
        if direction == 'short' and score > -25:
            return False, None, 1.0

        size_mult = reddit_signal.size_multiplier if hasattr(reddit_signal, 'size_multiplier') else 1.0
        return True, direction, size_mult

    # =========================================================================
    # EXIT LOGIC
    # =========================================================================

    def _check_exit(self, pos: Position, price: float, bar: int, atr_val: float,
                    signal=None, reddit_signal=None) -> Tuple[bool, str, float, float]:
        """
        Check exit conditions.
        Returns: (should_exit, reason, exit_price, partial_shares)
        """
        pnl_pct = pos.unrealized_pct(price)
        trail_mult = self._get_trail_mult(pos.symbol)
        partial_shares = 0.0

        # SMART A1: Partial exit at +1.5%
        if pos.portfolio == 'SMART' and not pos.partial_exit_done:
            if pnl_pct >= SMART_PARTIAL_EXIT_PCT * 100:
                partial_shares = pos.shares * 0.5
                pos.shares -= partial_shares
                pos.partial_exit_done = True
                self.results[pos.portfolio].partial_exits += 1
                # Don't exit fully, just take partial

        # SMART A4: Time-based exit
        if pos.portfolio == 'SMART':
            if (bar - pos.entry_bar) >= SMART_MAX_HOLD_BARS:
                return True, 'time_exit', price, 0.0

        # Breakeven
        if not pos.at_breakeven and pnl_pct >= BREAKEVEN_PCT * 100:
            pos.at_breakeven = True
            pos.trailing_stop = pos.entry_price

        # Update trailing stop
        if pos.at_breakeven:
            # Tiered trailing (tighter as profit grows)
            if pnl_pct >= 3.0:
                mult = 0.75
            elif pnl_pct >= 1.5:
                mult = 1.0
            else:
                mult = trail_mult

            trail_dist = atr_val * mult
            if pos.direction == 'long':
                new_stop = price - trail_dist
                pos.trailing_stop = max(pos.trailing_stop, new_stop)
            else:
                new_stop = price + trail_dist
                pos.trailing_stop = min(pos.trailing_stop, new_stop)

        # Check stops
        if pos.direction == 'long':
            if price <= pos.stop_loss:
                return True, 'stop_loss', pos.stop_loss, partial_shares
            if pos.at_breakeven and price <= pos.trailing_stop:
                # Signal-aware trailing for HYBRID/SMART/CARVER
                if pos.portfolio in ['HYBRID', 'SMART', 'CARVER']:
                    if self._should_reset_trailing(pos, signal, reddit_signal, bar):
                        pos.trailing_resets += 1
                        pos.last_reset_bar = bar
                        pos.trailing_stop = price - (atr_val * trail_mult)
                        self.results[pos.portfolio].trailing_resets += 1
                        return False, '', 0.0, partial_shares
                return True, 'trailing', pos.trailing_stop, partial_shares
            if price >= pos.target:
                return True, 'target', pos.target, partial_shares
        else:
            if price >= pos.stop_loss:
                return True, 'stop_loss', pos.stop_loss, partial_shares
            if pos.at_breakeven and price >= pos.trailing_stop:
                if pos.portfolio in ['HYBRID', 'SMART', 'CARVER']:
                    if self._should_reset_trailing(pos, signal, reddit_signal, bar):
                        pos.trailing_resets += 1
                        pos.last_reset_bar = bar
                        pos.trailing_stop = price + (atr_val * trail_mult)
                        self.results[pos.portfolio].trailing_resets += 1
                        return False, '', 0.0, partial_shares
                return True, 'trailing', pos.trailing_stop, partial_shares
            if price <= pos.target:
                return True, 'target', pos.target, partial_shares

        return False, '', 0.0, partial_shares

    def _should_reset_trailing(self, pos: Position, signal, reddit_signal, bar: int) -> bool:
        """Check if trailing stop should be reset (signal-aware)."""
        # Max 2 resets
        if pos.trailing_resets >= 2:
            return False

        # Cooldown (6 bars minimum between resets)
        if bar - pos.last_reset_bar < 6:
            return False

        # Check if signal still supports position
        if signal:
            score = signal.score
            if pos.direction == 'long' and score >= 20:
                return True
            if pos.direction == 'short' and score <= -20:
                return True

        return False

    def _close_position(self, pos: Position, exit_price: float, bar: int, reason: str,
                        partial_shares: float = 0.0):
        """Close position and record trade."""
        shares_to_close = partial_shares if partial_shares > 0 else pos.shares
        commission = self._get_commission(pos.symbol)

        if pos.direction == 'long':
            gross = (exit_price - pos.entry_price) * shares_to_close
        else:
            gross = (pos.entry_price - exit_price) * shares_to_close

        fees = (pos.entry_price + exit_price) * shares_to_close * commission
        net_pnl = gross - fees

        trade = Trade(
            symbol=pos.symbol,
            direction=pos.direction,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            shares=shares_to_close,
            pnl=net_pnl,
            pnl_pct=net_pnl / (pos.entry_price * shares_to_close) * 100,
            bars_held=bar - pos.entry_bar,
            exit_reason=reason,
            portfolio=pos.portfolio
        )

        self.equity[pos.portfolio] += net_pnl
        self.results[pos.portfolio].trades.append(trade)

        # Update CARVER Kelly stats
        if pos.portfolio == 'CARVER':
            if net_pnl > 0:
                self.carver_wins += 1
                self.carver_avg_win = (self.carver_avg_win * (self.carver_wins - 1) + net_pnl) / self.carver_wins
            else:
                self.carver_losses += 1
                self.carver_avg_loss = (self.carver_avg_loss * (self.carver_losses - 1) + net_pnl) / self.carver_losses

        # Update consecutive losses (B2)
        if net_pnl < 0:
            self.consecutive_losses[pos.portfolio] += 1
            if self.consecutive_losses[pos.portfolio] >= 3:
                self.cooling_until[pos.portfolio] = bar + 12  # 2h cooling at 4h = 0.5 bars, use 12 for safety
        else:
            self.consecutive_losses[pos.portfolio] = 0

    # =========================================================================
    # MAIN LOOP
    # =========================================================================

    def _run_symbol(self, symbol: str):
        """Process one symbol."""
        df = self._fetch_data(symbol)
        if df is None:
            return

        print(f"  {symbol}: {len(df)} bars")

        is_crypto = '-USD' in symbol
        atr_values = calculate_atr(df['High'].values, df['Low'].values, df['Close'].values, 14)

        for i in range(50, len(df)):
            price = df['Close'].iloc[i]
            atr_val = atr_values[i] if i < len(atr_values) and not np.isnan(atr_values[i]) else (df['High'].iloc[i] - df['Low'].iloc[i])
            df_slice = df.iloc[:i+1].copy()

            # Detect regime
            regime = detect_regime(df_slice['Close'].values)

            # Generate signals
            unified_signal = None
            reddit_signal = None
            try:
                unified_signal = self.unified.generate_signal(df_slice, symbol)
            except Exception:
                pass
            try:
                reddit_signal = self.reddit.evaluate(symbol, df_slice, is_crypto=is_crypto)
            except Exception:
                pass

            # Check exits
            for pf_name, pf_positions in self.positions.items():
                if symbol in pf_positions:
                    pos = pf_positions[symbol]
                    should_exit, reason, exit_price, partial_shares = self._check_exit(
                        pos, price, i, atr_val, unified_signal, reddit_signal
                    )

                    # Handle partial exit
                    if partial_shares > 0:
                        self._close_position(pos, price, i, 'partial_a1', partial_shares)

                    if should_exit:
                        self._close_position(pos, exit_price, i, reason)
                        del pf_positions[symbol]

            # Check entries
            for pf_name in self.results.keys():
                if symbol in self.positions[pf_name]:
                    continue
                if len(self.positions[pf_name]) >= MAX_POSITIONS:
                    continue

                # B2 Cooling period check
                if i < self.cooling_until[pf_name]:
                    continue

                can_enter = False
                direction = None
                size_mult = 1.0

                if pf_name == 'AGGRESSIVE':
                    can_enter, direction, size_mult = self._check_aggressive_entry(unified_signal, symbol)
                elif pf_name == 'CONSERVATIVE':
                    can_enter, direction, size_mult = self._check_conservative_entry(unified_signal, symbol, regime)
                elif pf_name == 'SMART':
                    can_enter, direction, size_mult = self._check_smart_entry(unified_signal, symbol, df_slice, regime)
                elif pf_name == 'CARVER':
                    can_enter, direction, size_mult = self._check_carver_entry(unified_signal, symbol, atr_val, regime)
                elif pf_name == 'HYBRID':
                    can_enter, direction, size_mult = self._check_hybrid_entry(
                        unified_signal, reddit_signal, symbol, df_slice, regime, is_crypto
                    )
                elif pf_name == 'REDDIT':
                    can_enter, direction, size_mult = self._check_reddit_entry(reddit_signal, symbol)

                if can_enter and direction:
                    # Position sizing
                    base_size = self.equity[pf_name] * MAX_POSITION_PCT
                    if pf_name == 'CARVER':
                        base_size = self.equity[pf_name] * CARVER_MAX_POSITION_PCT

                    position_value = base_size * size_mult
                    shares = position_value / price

                    # Stop and target
                    if pf_name == 'REDDIT' and reddit_signal:
                        stop = reddit_signal.stop_loss if reddit_signal.stop_loss and reddit_signal.stop_loss > 0 else None
                        target = reddit_signal.target if reddit_signal.target and reddit_signal.target > 0 else None
                    else:
                        stop = None
                        target = None

                    if not stop:
                        stop = price - (2 * atr_val) if direction == 'long' else price + (2 * atr_val)
                    if not target:
                        target = price + (3 * atr_val) if direction == 'long' else price - (3 * atr_val)

                    self.positions[pf_name][symbol] = Position(
                        symbol=symbol,
                        direction=direction,
                        entry_price=price,
                        entry_bar=i,
                        shares=shares,
                        initial_shares=shares,
                        stop_loss=stop,
                        target=target,
                        portfolio=pf_name,
                        trailing_stop=stop
                    )

        # Close remaining
        last_price = df['Close'].iloc[-1]
        last_bar = len(df) - 1
        for pf_name, pf_positions in self.positions.items():
            if symbol in pf_positions:
                self._close_position(pf_positions[symbol], last_price, last_bar, 'end')
                del pf_positions[symbol]

    def run(self):
        """Run backtest."""
        asset_type = "CRYPTO" if self.is_crypto else "STOCKS"
        print(f"\n{'='*80}")
        print(f"PRODUCTION BACKTEST - 6 PORTFOLIOS ({asset_type})")
        print(f"{'='*80}")
        print(f"Symbols: {len(self.symbols)} | Interval: {self.interval} | Period: {self.months} months")
        print("Features: Partial exits, Signal-aware trailing, Kelly sizing, Regime filters")
        print(f"{'='*80}\n")

        for symbol in self.symbols:
            self._run_symbol(symbol)

        for name, result in self.results.items():
            result.equity = self.equity[name]

    def print_results(self):
        """Print detailed results."""
        print(f"\n{'='*100}")
        print("PRODUCTION BACKTEST RESULTS")
        print(f"{'='*100}\n")

        # Main table
        header = f"{'Portfolio':<12} {'Trades':>7} {'WinRate':>8} {'P&L':>12} {'MaxDD':>8} {'PF':>7} {'AvgBars':>8} {'Partial':>8} {'Resets':>7}"
        print(header)
        print('-' * 100)

        sorted_results = sorted(self.results.values(), key=lambda x: x.total_pnl, reverse=True)

        for r in sorted_results:
            pf = f"{r.profit_factor:.2f}" if r.profit_factor != float('inf') else "inf"
            print(f"{r.name:<12} {len(r.trades):>7} {r.win_rate:>7.1f}% ${r.total_pnl:>10,.0f} {r.max_drawdown:>7.1f}% {pf:>7} {r.avg_bars_held:>8.1f} {r.partial_exits:>8} {r.trailing_resets:>7}")

        winner = sorted_results[0]
        print(f"\n{'='*100}")
        print(f"WINNER: {winner.name}")
        print(f"  P&L: ${winner.total_pnl:,.2f} | Win Rate: {winner.win_rate:.1f}% | Max DD: {winner.max_drawdown:.1f}%")
        print(f"{'='*100}\n")

        return {name: {
            'trades': len(r.trades),
            'win_rate': r.win_rate,
            'pnl': r.total_pnl,
            'max_dd': r.max_drawdown,
            'pf': r.profit_factor if r.profit_factor != float('inf') else 999,
            'avg_bars': r.avg_bars_held,
            'partial_exits': r.partial_exits,
            'trailing_resets': r.trailing_resets
        } for name, r in self.results.items()}


def main():
    parser = argparse.ArgumentParser(description='Production-like 6-Portfolio Backtest')
    parser.add_argument('--quick', action='store_true', help='Quick 1-month test')
    parser.add_argument('--stocks', action='store_true', help='US stocks instead of crypto')
    parser.add_argument('--months', type=int, default=3, help='Months of data')
    args = parser.parse_args()

    symbols = US_STOCK_SYMBOLS if args.stocks else CRYPTO_SYMBOLS
    interval = '1h' if args.stocks else '4h'
    months = 1 if args.quick else args.months

    bt = ProductionBacktester(symbols=symbols, interval=interval, months=months)
    bt.run()
    results = bt.print_results()

    # Save
    output = {
        'timestamp': datetime.now().isoformat(),
        'config': {'symbols': symbols, 'interval': interval, 'months': months, 'type': 'stocks' if args.stocks else 'crypto'},
        'results': results
    }

    output_file = Path(__file__).parent / 'backtest_production_results.json'
    with open(output_file, 'w') as f:
        json.dump(output, f, indent=2, default=str)
    print(f"Results saved to {output_file}")


if __name__ == '__main__':
    main()
