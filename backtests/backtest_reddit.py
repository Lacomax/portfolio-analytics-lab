#!/usr/bin/env python3
"""
REDDIT Strategy Backtest
========================
Intensive backtest of the REDDIT portfolio (ORB + SMA/MACD + Market Structure)
comparing against the UnifiedScorer-based portfolios.

Usage:
    python backtests/backtest_reddit.py                    # Full backtest
    python backtests/backtest_reddit.py --quick            # Quick test (1 month)
    python backtests/backtest_reddit.py --crypto-only      # Crypto only
    python backtests/backtest_reddit.py --stocks-only      # US stocks only
"""

import argparse
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, time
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

from src.strategies.reddit_strategy import RedditStrategy, RedditSignal, SignalSource
from src.signals.unified_scorer import UnifiedSignalScorer
from src.indicators.core import atr as calculate_atr

# =============================================================================
# CONFIGURATION
# =============================================================================

INITIAL_CAPITAL = 10_000.0
MAX_POSITIONS = 5
MAX_POSITION_PCT = 0.20
BREAKEVEN_PCT = 0.0075  # 0.75%
COMMISSION_CRYPTO = 0.0014
COMMISSION_STOCK = 0.001

# Symbol lists
CRYPTO_SYMBOLS = [
    'BTC-USD', 'ETH-USD', 'SOL-USD', 'AVAX-USD', 'LINK-USD',
    'ATOM-USD', 'NEAR-USD', 'DOT-USD', 'ADA-USD'
]

US_STOCK_SYMBOLS = [
    'NVDA', 'AMD', 'SMCI', 'HOOD', 'SOFI', 'COIN', 'MSTR',
    'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'META', 'TSLA'
]

# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class Position:
    """Track a single position."""
    symbol: str
    direction: str  # 'long' or 'short'
    entry_price: float
    entry_bar: int
    shares: float
    stop_loss: float
    target: float
    strategy: str  # 'REDDIT' or 'UNIFIED'
    signal_source: Optional[str] = None  # 'ORB' or 'SMA_MACD'
    trailing_stop: float = 0.0
    at_breakeven: bool = False

    def unrealized_pnl(self, current_price: float) -> float:
        if self.direction == 'long':
            return (current_price - self.entry_price) * self.shares
        else:
            return (self.entry_price - current_price) * self.shares

    def unrealized_pct(self, current_price: float) -> float:
        if self.direction == 'long':
            return (current_price - self.entry_price) / self.entry_price * 100
        else:
            return (self.entry_price - current_price) / self.entry_price * 100


@dataclass
class Trade:
    """Completed trade record."""
    symbol: str
    direction: str
    entry_price: float
    exit_price: float
    shares: float
    pnl: float
    pnl_pct: float
    bars_held: int
    exit_reason: str
    strategy: str
    signal_source: Optional[str] = None


@dataclass
class PortfolioResult:
    """Results for one portfolio/strategy."""
    name: str
    trades: List[Trade] = field(default_factory=list)
    final_equity: float = 0.0

    @property
    def total_pnl(self) -> float:
        return sum(t.pnl for t in self.trades)

    @property
    def win_rate(self) -> float:
        if not self.trades:
            return 0.0
        wins = sum(1 for t in self.trades if t.pnl > 0)
        return wins / len(self.trades) * 100

    @property
    def avg_win(self) -> float:
        wins = [t.pnl for t in self.trades if t.pnl > 0]
        return sum(wins) / len(wins) if wins else 0.0

    @property
    def avg_loss(self) -> float:
        losses = [t.pnl for t in self.trades if t.pnl <= 0]
        return sum(losses) / len(losses) if losses else 0.0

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
            if dd > max_dd:
                max_dd = dd
        return max_dd

    @property
    def avg_bars_held(self) -> float:
        if not self.trades:
            return 0.0
        return sum(t.bars_held for t in self.trades) / len(self.trades)


# =============================================================================
# BACKTEST ENGINE
# =============================================================================

class RedditBacktester:
    """
    Backtest engine comparing REDDIT strategy vs UnifiedScorer.
    """

    def __init__(
        self,
        symbols: List[str],
        interval: str = '4h',
        months: int = 3,
        verbose: bool = True
    ):
        self.symbols = symbols
        self.interval = interval
        self.months = months
        self.verbose = verbose

        # Initialize strategies
        self.reddit_strategy = RedditStrategy()
        self.unified_scorer = UnifiedSignalScorer()

        # Results
        self.reddit_result = PortfolioResult(name="REDDIT")
        self.unified_result = PortfolioResult(name="UNIFIED")

        # Track positions
        self.reddit_positions: Dict[str, Position] = {}
        self.unified_positions: Dict[str, Position] = {}

        # Equity tracking
        self.reddit_equity = INITIAL_CAPITAL
        self.unified_equity = INITIAL_CAPITAL

    def _fetch_data(self, symbol: str) -> Optional[pd.DataFrame]:
        """Fetch historical data from Yahoo Finance."""
        try:
            end = datetime.now()
            start = end - timedelta(days=self.months * 30)

            ticker = yf.Ticker(symbol)
            df = ticker.history(start=start, end=end, interval=self.interval)

            if df.empty or len(df) < 50:
                return None

            # Keep original column names (capitalized) for RedditStrategy
            # but also create lowercase aliases for other uses
            return df

        except Exception as e:
            if self.verbose:
                print(f"  Error fetching {symbol}: {e}")
            return None

    def _calculate_position_size(self, equity: float, price: float) -> Tuple[float, float]:
        """Calculate position size (shares and dollar amount)."""
        max_position = equity * MAX_POSITION_PCT
        shares = max_position / price
        return shares, max_position

    def _get_commission(self, symbol: str) -> float:
        """Get commission rate for symbol."""
        return COMMISSION_CRYPTO if '-USD' in symbol else COMMISSION_STOCK

    def _check_stops(
        self,
        position: Position,
        current_price: float,
        current_bar: int,
        atr: float
    ) -> Tuple[bool, str, float]:
        """
        Check if position should exit.
        Returns: (should_exit, reason, exit_price)
        """
        pnl_pct = position.unrealized_pct(current_price)

        # Move to breakeven
        if not position.at_breakeven and pnl_pct >= BREAKEVEN_PCT * 100:
            position.at_breakeven = True
            position.trailing_stop = position.entry_price

        # Update trailing stop
        if position.at_breakeven:
            trail_distance = atr * 1.5  # 1.5x ATR trailing
            if position.direction == 'long':
                new_stop = current_price - trail_distance
                position.trailing_stop = max(position.trailing_stop, new_stop)
            else:
                new_stop = current_price + trail_distance
                position.trailing_stop = min(position.trailing_stop, new_stop)

        # Check stop loss
        if position.direction == 'long':
            if current_price <= position.stop_loss:
                return True, 'stop_loss', position.stop_loss
            if position.at_breakeven and current_price <= position.trailing_stop:
                return True, 'trailing_stop', position.trailing_stop
            if current_price >= position.target:
                return True, 'target', position.target
        else:  # short
            if current_price >= position.stop_loss:
                return True, 'stop_loss', position.stop_loss
            if position.at_breakeven and current_price >= position.trailing_stop:
                return True, 'trailing_stop', position.trailing_stop
            if current_price <= position.target:
                return True, 'target', position.target

        return False, '', 0.0

    def _close_position(
        self,
        position: Position,
        exit_price: float,
        exit_bar: int,
        exit_reason: str,
        is_reddit: bool
    ) -> Trade:
        """Close a position and record the trade."""
        commission = self._get_commission(position.symbol)

        if position.direction == 'long':
            gross_pnl = (exit_price - position.entry_price) * position.shares
        else:
            gross_pnl = (position.entry_price - exit_price) * position.shares

        # Deduct commissions (entry + exit)
        total_commission = (position.entry_price * position.shares * commission +
                          exit_price * position.shares * commission)
        net_pnl = gross_pnl - total_commission
        pnl_pct = net_pnl / (position.entry_price * position.shares) * 100

        trade = Trade(
            symbol=position.symbol,
            direction=position.direction,
            entry_price=position.entry_price,
            exit_price=exit_price,
            shares=position.shares,
            pnl=net_pnl,
            pnl_pct=pnl_pct,
            bars_held=exit_bar - position.entry_bar,
            exit_reason=exit_reason,
            strategy=position.strategy,
            signal_source=position.signal_source
        )

        # Update equity
        if is_reddit:
            self.reddit_equity += net_pnl
            self.reddit_result.trades.append(trade)
        else:
            self.unified_equity += net_pnl
            self.unified_result.trades.append(trade)

        return trade

    def _run_symbol(self, symbol: str) -> None:
        """Run backtest for a single symbol."""
        df = self._fetch_data(symbol)
        if df is None:
            return

        if self.verbose:
            print(f"  Processing {symbol}: {len(df)} bars")

        # Determine if crypto
        is_crypto = '-USD' in symbol

        # Calculate ATR for stop/trailing
        atr_values = calculate_atr(df['High'].values, df['Low'].values, df['Close'].values, period=14)

        # Iterate through bars
        for i in range(50, len(df)):
            current_bar = i
            current_price = df['Close'].iloc[i]
            current_atr = atr_values[i] if i < len(atr_values) else atr_values[-1]

            # Get the slice of data up to current bar for signal generation
            df_slice = df.iloc[:i+1].copy()

            # Check existing positions for exits
            for positions_dict, is_reddit in [(self.reddit_positions, True), (self.unified_positions, False)]:
                if symbol in positions_dict:
                    position = positions_dict[symbol]
                    should_exit, reason, exit_price = self._check_stops(
                        position, current_price, current_bar, current_atr
                    )
                    if should_exit:
                        self._close_position(position, exit_price, current_bar, reason, is_reddit)
                        del positions_dict[symbol]

            # Check for new entries (only if not already in position)

            # REDDIT Strategy
            if (symbol not in self.reddit_positions and
                len(self.reddit_positions) < MAX_POSITIONS):

                try:
                    reddit_signal = self.reddit_strategy.evaluate(symbol, df_slice, is_crypto=is_crypto)
                    # Debug: print signal if found
                    if reddit_signal is not None and self.verbose and i == 60:
                        print(f"    REDDIT signal: dir={reddit_signal.direction}, score={reddit_signal.score}, src={reddit_signal.source}")

                    # Only enter if we have a valid direction and sufficient score
                    should_enter = False
                    if reddit_signal is not None and reddit_signal.direction is not None:
                        if reddit_signal.direction == 'long' and reddit_signal.score >= 25:
                            should_enter = True
                        elif reddit_signal.direction == 'short' and reddit_signal.score <= -25:
                            should_enter = True

                    if should_enter:
                        shares, _ = self._calculate_position_size(self.reddit_equity, current_price)

                        # Use ATR-based stop if signal doesn't provide one
                        if reddit_signal.stop_loss and reddit_signal.stop_loss > 0:
                            stop_loss = reddit_signal.stop_loss
                        else:
                            stop_loss = current_price - (2 * current_atr) if reddit_signal.direction == 'long' else current_price + (2 * current_atr)

                        if reddit_signal.target and reddit_signal.target > 0:
                            target = reddit_signal.target
                        else:
                            target = current_price + (3 * current_atr) if reddit_signal.direction == 'long' else current_price - (3 * current_atr)

                        self.reddit_positions[symbol] = Position(
                            symbol=symbol,
                            direction=reddit_signal.direction,
                            entry_price=current_price,
                            entry_bar=current_bar,
                            shares=shares,
                            stop_loss=stop_loss,
                            target=target,
                            strategy='REDDIT',
                            signal_source=reddit_signal.source.value if reddit_signal.source else None,
                            trailing_stop=stop_loss
                        )
                except Exception as e:
                    pass  # Skip on errors

            # UNIFIED Strategy
            if (symbol not in self.unified_positions and
                len(self.unified_positions) < MAX_POSITIONS):

                try:
                    result = self.unified_scorer.generate_signal(df_slice, symbol)

                    # Debug: print score occasionally
                    if result and self.verbose and i == 60:
                        print(f"    UNIFIED score: {result.score:.1f}, quality={result.entry_quality}")

                    score = result.score if result else 0
                    if result and abs(score) >= 35:  # Lower threshold for testing
                        direction = 'long' if score > 0 else 'short'
                        shares, _ = self._calculate_position_size(self.unified_equity, current_price)

                        if direction == 'long':
                            stop_loss = current_price - (2 * current_atr)
                            target = current_price + (3 * current_atr)
                        else:
                            stop_loss = current_price + (2 * current_atr)
                            target = current_price - (3 * current_atr)

                        self.unified_positions[symbol] = Position(
                            symbol=symbol,
                            direction=direction,
                            entry_price=current_price,
                            entry_bar=current_bar,
                            shares=shares,
                            stop_loss=stop_loss,
                            target=target,
                            strategy='UNIFIED',
                            trailing_stop=stop_loss
                        )
                except Exception as e:
                    pass  # Skip on errors

        # Close any remaining positions at end
        last_price = df['Close'].iloc[-1]
        last_bar = len(df) - 1

        if symbol in self.reddit_positions:
            self._close_position(
                self.reddit_positions[symbol], last_price, last_bar, 'end_of_data', True
            )
            del self.reddit_positions[symbol]

        if symbol in self.unified_positions:
            self._close_position(
                self.unified_positions[symbol], last_price, last_bar, 'end_of_data', False
            )
            del self.unified_positions[symbol]

    def run(self) -> Tuple[PortfolioResult, PortfolioResult]:
        """Run the full backtest."""
        print(f"\n{'='*60}")
        print(f"REDDIT Strategy Backtest")
        print(f"{'='*60}")
        print(f"Symbols: {len(self.symbols)}")
        print(f"Interval: {self.interval}")
        print(f"Period: {self.months} months")
        print(f"Initial Capital: ${INITIAL_CAPITAL:,.0f}")
        print(f"{'='*60}\n")

        for symbol in self.symbols:
            self._run_symbol(symbol)

        # Set final equity
        self.reddit_result.final_equity = self.reddit_equity
        self.unified_result.final_equity = self.unified_equity

        return self.reddit_result, self.unified_result

    def print_results(self) -> None:
        """Print comparison results."""
        print(f"\n{'='*70}")
        print(f"BACKTEST RESULTS COMPARISON")
        print(f"{'='*70}\n")

        # Table header
        print(f"{'Metric':<25} {'REDDIT':>18} {'UNIFIED':>18}")
        print(f"{'-'*25} {'-'*18} {'-'*18}")

        # Metrics
        metrics = [
            ('Trades', len(self.reddit_result.trades), len(self.unified_result.trades)),
            ('Win Rate', f"{self.reddit_result.win_rate:.1f}%", f"{self.unified_result.win_rate:.1f}%"),
            ('Total P&L', f"${self.reddit_result.total_pnl:,.2f}", f"${self.unified_result.total_pnl:,.2f}"),
            ('Final Equity', f"${self.reddit_result.final_equity:,.2f}", f"${self.unified_result.final_equity:,.2f}"),
            ('Avg Win', f"${self.reddit_result.avg_win:,.2f}", f"${self.unified_result.avg_win:,.2f}"),
            ('Avg Loss', f"${self.reddit_result.avg_loss:,.2f}", f"${self.unified_result.avg_loss:,.2f}"),
            ('Profit Factor', f"{self.reddit_result.profit_factor:.2f}", f"{self.unified_result.profit_factor:.2f}"),
            ('Max Drawdown', f"{self.reddit_result.max_drawdown:.1f}%", f"{self.unified_result.max_drawdown:.1f}%"),
            ('Avg Bars Held', f"{self.reddit_result.avg_bars_held:.1f}", f"{self.unified_result.avg_bars_held:.1f}"),
        ]

        for metric, reddit_val, unified_val in metrics:
            print(f"{metric:<25} {str(reddit_val):>18} {str(unified_val):>18}")

        # REDDIT signal source breakdown
        if self.reddit_result.trades:
            print(f"\n{'='*70}")
            print("REDDIT Signal Source Breakdown")
            print(f"{'='*70}")

            orb_trades = [t for t in self.reddit_result.trades if t.signal_source == 'ORB']
            sma_trades = [t for t in self.reddit_result.trades if t.signal_source == 'SMA_MACD']
            other_trades = [t for t in self.reddit_result.trades if t.signal_source not in ['ORB', 'SMA_MACD']]

            for source_name, trades in [('ORB', orb_trades), ('SMA_MACD', sma_trades), ('Other', other_trades)]:
                if trades:
                    win_rate = sum(1 for t in trades if t.pnl > 0) / len(trades) * 100
                    total_pnl = sum(t.pnl for t in trades)
                    print(f"  {source_name}: {len(trades)} trades, {win_rate:.1f}% WR, ${total_pnl:,.2f} P&L")

        # Winner determination
        print(f"\n{'='*70}")
        if self.reddit_result.total_pnl > self.unified_result.total_pnl:
            diff = self.reddit_result.total_pnl - self.unified_result.total_pnl
            print(f"WINNER: REDDIT (+${diff:,.2f} vs UNIFIED)")
        elif self.unified_result.total_pnl > self.reddit_result.total_pnl:
            diff = self.unified_result.total_pnl - self.reddit_result.total_pnl
            print(f"WINNER: UNIFIED (+${diff:,.2f} vs REDDIT)")
        else:
            print("RESULT: TIE")
        print(f"{'='*70}\n")


# =============================================================================
# MAIN
# =============================================================================

def main():
    parser = argparse.ArgumentParser(description='REDDIT Strategy Backtest')
    parser.add_argument('--quick', action='store_true', help='Quick test (1 month)')
    parser.add_argument('--crypto-only', action='store_true', help='Crypto only')
    parser.add_argument('--stocks-only', action='store_true', help='US stocks only')
    parser.add_argument('--months', type=int, default=3, help='Months of data')
    parser.add_argument('--interval', type=str, default='4h', help='Data interval')
    args = parser.parse_args()

    # Determine symbols
    if args.crypto_only:
        symbols = CRYPTO_SYMBOLS
        interval = '4h'
    elif args.stocks_only:
        symbols = US_STOCK_SYMBOLS
        interval = '1h'
    else:
        symbols = CRYPTO_SYMBOLS + US_STOCK_SYMBOLS[:5]  # Mix
        interval = args.interval

    # Determine period
    months = 1 if args.quick else args.months

    # Run backtest
    bt = RedditBacktester(
        symbols=symbols,
        interval=interval,
        months=months,
        verbose=True
    )

    reddit_result, unified_result = bt.run()
    bt.print_results()

    # Save results
    results = {
        'timestamp': datetime.now().isoformat(),
        'config': {
            'symbols': symbols,
            'interval': interval,
            'months': months
        },
        'reddit': {
            'trades': len(reddit_result.trades),
            'win_rate': reddit_result.win_rate,
            'total_pnl': reddit_result.total_pnl,
            'final_equity': reddit_result.final_equity,
            'profit_factor': reddit_result.profit_factor,
            'max_drawdown': reddit_result.max_drawdown
        },
        'unified': {
            'trades': len(unified_result.trades),
            'win_rate': unified_result.win_rate,
            'total_pnl': unified_result.total_pnl,
            'final_equity': unified_result.final_equity,
            'profit_factor': unified_result.profit_factor,
            'max_drawdown': unified_result.max_drawdown
        }
    }

    results_path = Path(__file__).parent / 'backtest_reddit_results.json'
    with open(results_path, 'w') as f:
        json.dump(results, f, indent=2)
    print(f"Results saved to: {results_path}")


if __name__ == '__main__':
    main()
