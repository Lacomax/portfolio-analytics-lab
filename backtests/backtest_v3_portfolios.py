#!/usr/bin/env python3
"""
V3 Four Portfolio Backtest
===========================
Simulates the four V3 portfolios (CONSERVATIVE, HYBRID, SMART, CARVER)
with their specific entry criteria on historical data.

Note: AGGRESSIVE and REDDIT portfolios were eliminated 2026-01-22.

Usage:
    python backtests/backtest_v3_portfolios.py                    # Default 6 months
    python backtests/backtest_v3_portfolios.py --months 12        # 1 year
    python backtests/backtest_v3_portfolios.py --start 2025-01-01 # Custom start
"""

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yfinance as yf

from src.signals.unified_scorer import UnifiedSignalScorer

# =============================================================================
# CONFIGURATION
# =============================================================================

INITIAL_CAPITAL = 10_000.0
MAX_POSITIONS = 5
MAX_CRYPTO = 3
MAX_STOCKS = 3
MAX_POSITION_PCT = 0.20

# Entry thresholds by portfolio (C12 FIX: AGGRESSIVE eliminated 2026-01-22)
# Note: Thresholds match config.yaml (CON=45, HYB=40, SMART=45, CARVER=45)
ENTRY_THRESHOLDS = {
    "CONSERVATIVE": {"min_quality": ["EXCELLENT", "GOOD"], "min_score": 45},
    "HYBRID": {"min_quality": ["EXCELLENT", "GOOD"], "min_score": 40},
    "SMART": {"min_quality": ["EXCELLENT", "GOOD"], "min_score": 45},
    "CARVER": {"min_quality": ["EXCELLENT", "GOOD"], "min_score": 45},
}

# SMART portfolio specific features (A1, A4)
SMART_PARTIAL_EXIT_PCT = 1.5  # Take 50% profit at this %
SMART_MAX_HOLD_HOURS = 48  # Exit after N hours

# CARVER portfolio specific features
CARVER_ATR_RISK_PCT = 0.01  # Risk 1% of equity per trade
CARVER_MAX_POSITION_PCT = 0.15  # Max 15% per position

# ATR trailing stop multipliers (C12 FIX: values match config.yaml)
ATR_TRAIL = {"crypto": 1.5, "stock": 2.0, "leveraged": 2.5}

# Breakeven threshold (% profit to move stop to breakeven)
BREAKEVEN_PCT = 0.75

# Commission rates
COMMISSION_CRYPTO = 0.0014  # 0.14%
COMMISSION_STOCK = 0.001  # ~0.10%

# Crypto symbols to backtest
CRYPTO_SYMBOLS = [
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",
    "DOT-USD",
    "ADA-USD",
    "ATOM-USD",
    "NEAR-USD",
    "AVAX-USD",
    "LINK-USD",
    "DOGE-USD",
    "BNB-USD",
    "FET-USD",
    "LTC-USD",
    "XRP-USD",
    "UNI-USD",
]

# =============================================================================
# DATA CLASSES
# =============================================================================


@dataclass
class Position:
    symbol: str
    direction: str  # 'long' or 'short'
    entry_price: float
    shares: float
    stop_loss: float
    target: float
    entry_time: datetime
    entry_commission: float
    atr: float
    highest_price: float = 0.0
    lowest_price: float = float("inf")
    trailing_stop: Optional[float] = None
    at_breakeven: bool = False
    signal_quality: str = ""
    signal_score: float = 0.0
    partial_exited: bool = False  # For SMART portfolio partial exit tracking
    original_shares: float = 0.0  # Track original position size for SMART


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
# BACKTEST ENGINE
# =============================================================================


class V3Backtester:
    def __init__(self, symbols: List[str], start_date: datetime, end_date: datetime):
        self.symbols = symbols
        self.start_date = start_date
        self.end_date = end_date
        self.scorer = UnifiedSignalScorer()

        # Five portfolios
        self.aggressive = Portfolio(name="AGGRESSIVE")
        self.conservative = Portfolio(name="CONSERVATIVE")
        self.hybrid = Portfolio(name="HYBRID")
        self.smart = Portfolio(name="SMART")
        self.carver = Portfolio(name="CARVER")

        # Data storage
        self.data: Dict[str, pd.DataFrame] = {}
        self.current_prices: Dict[str, float] = {}

    def load_data(self) -> bool:
        """Load historical data for all symbols."""
        print(f"\nLoading data for {len(self.symbols)} symbols...")
        print(f"Period: {self.start_date.date()} to {self.end_date.date()}")

        for symbol in self.symbols:
            try:
                df = yf.download(
                    symbol,
                    start=self.start_date,
                    end=self.end_date,
                    interval="4h",
                    progress=False,
                )
                if len(df) > 100:
                    # Flatten multi-index columns if present
                    if isinstance(df.columns, pd.MultiIndex):
                        df.columns = df.columns.get_level_values(0)
                    self.data[symbol] = df
                    print(f"  {symbol}: {len(df)} bars")
                else:
                    print(f"  {symbol}: Insufficient data ({len(df)} bars)")
            except Exception as e:
                print(f"  {symbol}: Error - {e}")

        print(f"\nLoaded {len(self.data)} symbols successfully")
        return len(self.data) > 0

    def _calculate_atr(self, df: pd.DataFrame, period: int = 14) -> float:
        """Calculate ATR from dataframe."""
        if len(df) < period:
            return 0.0
        high = df["High"].values
        low = df["Low"].values
        close = df["Close"].values

        tr = np.maximum(
            high[1:] - low[1:],
            np.maximum(np.abs(high[1:] - close[:-1]), np.abs(low[1:] - close[:-1])),
        )
        atr = np.mean(tr[-period:])
        return float(atr)

    def _generate_signal(self, symbol: str, df: pd.DataFrame) -> Optional[Dict]:
        """Generate signal for a symbol using last N bars."""
        if len(df) < 50:
            return None

        try:
            signal = self.scorer.generate_signal(df)
            if signal is None:
                return None

            # Extract signal info - attributes are strings, not enums
            score = float(signal.score)
            direction = str(signal.direction)
            quality = str(signal.entry_quality)

            # Skip NEUTRAL signals
            if direction == "NEUTRAL":
                return None

            # Use signal's price, stop, target (already calculated by scorer)
            current_price = float(signal.price)
            stop_loss = float(signal.stop_loss)
            target = float(signal.target)

            # Calculate ATR for trailing stop
            atr = self._calculate_atr(df)

            return {
                "symbol": symbol,
                "score": score,
                "direction": "long" if "LONG" in direction else "short",
                "quality": quality,
                "price": current_price,
                "atr": atr,
                "stop_loss": stop_loss,
                "target": target,
            }
        except Exception:
            return None

    def _can_enter(self, portfolio: Portfolio, signal: Dict) -> bool:
        """Check if portfolio can enter this position."""
        # Already have position?
        if signal["symbol"] in portfolio.positions:
            return False

        # Max positions?
        if len(portfolio.positions) >= MAX_POSITIONS:
            return False

        # Count crypto positions
        crypto_count = sum(1 for s in portfolio.positions if "-USD" in s)
        if "-USD" in signal["symbol"] and crypto_count >= MAX_CRYPTO:
            return False

        # Check entry criteria for this portfolio
        thresholds = ENTRY_THRESHOLDS[portfolio.name]

        if signal["quality"] not in thresholds["min_quality"]:
            return False

        if abs(signal["score"]) < thresholds["min_score"]:
            return False

        return True

    def _enter_position(
        self, portfolio: Portfolio, signal: Dict, timestamp: datetime
    ) -> Optional[Position]:
        """Enter a new position."""
        # Calculate position size
        equity = portfolio.cash + sum(
            p.shares * p.entry_price for p in portfolio.positions.values()
        )

        # CARVER uses ATR-based position sizing with lower max position
        # HYBRID uses CARVER sizing for stocks, standard sizing for crypto
        is_crypto = "-USD" in signal["symbol"]
        use_carver_sizing = (portfolio.name == "CARVER") or (
            portfolio.name == "HYBRID" and not is_crypto
        )

        if use_carver_sizing:
            # Risk 1% of equity per trade, calculate shares based on ATR distance to stop
            risk_amount = equity * CARVER_ATR_RISK_PCT
            stop_distance = abs(signal["price"] - signal["stop_loss"])
            if stop_distance > 0:
                shares_by_risk = risk_amount / stop_distance
                position_value = shares_by_risk * signal["price"]
                # Cap at CARVER max position (15%)
                max_value = equity * CARVER_MAX_POSITION_PCT
                if position_value > max_value:
                    position_value = max_value
            else:
                position_value = equity * CARVER_MAX_POSITION_PCT
        else:
            # Standard sizing: 20% max position
            position_value = equity * MAX_POSITION_PCT

        if position_value > portfolio.cash:
            position_value = portfolio.cash

        # Commission
        commission = (
            position_value * COMMISSION_CRYPTO
            if "-USD" in signal["symbol"]
            else position_value * COMMISSION_STOCK
        )

        # Available for shares
        available = position_value - commission
        if available <= 0:
            return None

        shares = available / signal["price"]

        position = Position(
            symbol=signal["symbol"],
            direction=signal["direction"],
            entry_price=signal["price"],
            shares=shares,
            stop_loss=signal["stop_loss"],
            target=signal["target"],
            entry_time=timestamp,
            entry_commission=commission,
            atr=signal["atr"],
            highest_price=signal["price"],
            lowest_price=signal["price"],
            signal_quality=signal["quality"],
            signal_score=signal["score"],
            original_shares=shares,  # Track for SMART partial exits
        )

        # Deduct from cash
        portfolio.cash -= shares * signal["price"] + commission
        portfolio.total_commissions += commission
        portfolio.positions[signal["symbol"]] = position

        return position

    def _update_position(
        self, position: Position, price: float
    ) -> Tuple[Optional[str], Optional[float]]:
        """Update position and check for exit. Returns (exit_reason, exit_price) or (None, None)."""
        # Track high/low
        if price > position.highest_price:
            position.highest_price = price
        if price < position.lowest_price:
            position.lowest_price = price

        # Calculate P&L % (guard against division by zero)
        if position.direction == "long":
            pnl_pct = (
                ((price - position.entry_price) / position.entry_price) * 100
                if position.entry_price > 0
                else 0
            )
        else:
            pnl_pct = (
                ((position.entry_price - price) / position.entry_price) * 100
                if position.entry_price > 0
                else 0
            )

        # Move to breakeven?
        if pnl_pct >= BREAKEVEN_PCT and not position.at_breakeven:
            # Calculate true breakeven price (covers commissions)
            exit_commission_est = position.entry_commission
            total_comm = position.entry_commission + exit_commission_est
            comm_per_share = total_comm / position.shares if position.shares > 0 else 0

            if position.direction == "long":
                breakeven_price = position.entry_price + comm_per_share
                position.trailing_stop = max(
                    position.trailing_stop or 0, breakeven_price
                )
            else:
                breakeven_price = position.entry_price - comm_per_share
                position.trailing_stop = min(
                    position.trailing_stop or float("inf"), breakeven_price
                )
            position.at_breakeven = True

        # ATR trailing stop (after breakeven)
        if position.atr > 0 and position.at_breakeven:
            atr_mult = (
                ATR_TRAIL["crypto"] if "-USD" in position.symbol else ATR_TRAIL["stock"]
            )
            trail_distance = position.atr * atr_mult

            if position.direction == "long":
                new_trail = position.highest_price - trail_distance
                if position.trailing_stop is None or new_trail > position.trailing_stop:
                    position.trailing_stop = new_trail
            else:
                new_trail = position.lowest_price + trail_distance
                if position.trailing_stop is None or new_trail < position.trailing_stop:
                    position.trailing_stop = new_trail

        # Check stop
        stop = position.trailing_stop or position.stop_loss
        if position.direction == "long":
            if price <= stop:
                return ("TRAILING_STOP" if position.at_breakeven else "STOP_LOSS", stop)
        else:
            if price >= stop:
                return ("TRAILING_STOP" if position.at_breakeven else "STOP_LOSS", stop)

        # Check target
        if position.direction == "long":
            if price >= position.target:
                return ("TARGET", position.target)
        else:
            if price <= position.target:
                return ("TARGET", position.target)

        return (None, None)

    def _check_smart_exits(
        self,
        portfolio: Portfolio,
        position: Position,
        price: float,
        timestamp: datetime,
    ) -> Tuple[Optional[str], Optional[float], bool]:
        """
        Check SMART-specific exit conditions.
        Returns (exit_reason, exit_price, partial_exit_occurred).
        partial_exit_occurred=True means we did a 50% partial exit.

        HYBRID portfolio uses SMART exits for crypto symbols only.
        """
        # SMART portfolio: apply to all symbols
        # HYBRID portfolio: apply SMART rules only to crypto
        is_crypto = "-USD" in position.symbol
        apply_smart = (portfolio.name == "SMART") or (
            portfolio.name == "HYBRID" and is_crypto
        )

        if not apply_smart:
            return (None, None, False)

        # A4: Time-based exit after 48 hours
        hours_held = (timestamp - position.entry_time).total_seconds() / 3600
        if hours_held >= SMART_MAX_HOLD_HOURS:
            return ("TIME_EXIT", price, False)

        # A1: Partial exit at +1.5% profit (50% of position)
        if not position.partial_exited:
            if position.direction == "long":
                pnl_pct = (
                    ((price - position.entry_price) / position.entry_price) * 100
                    if position.entry_price > 0
                    else 0
                )
            else:
                pnl_pct = (
                    ((position.entry_price - price) / position.entry_price) * 100
                    if position.entry_price > 0
                    else 0
                )

            if pnl_pct >= SMART_PARTIAL_EXIT_PCT:
                return (None, None, True)  # Signal partial exit

        return (None, None, False)

    def _partial_exit_position(
        self, portfolio: Portfolio, symbol: str, exit_price: float, timestamp: datetime
    ) -> Optional[Trade]:
        """Execute a 50% partial exit for SMART portfolio."""
        if symbol not in portfolio.positions:
            return None

        position = portfolio.positions[symbol]
        exit_shares = position.shares * 0.5  # Exit 50%

        # Commission on partial exit
        exit_commission = (exit_shares * exit_price) * (
            COMMISSION_CRYPTO if "-USD" in symbol else COMMISSION_STOCK
        )

        # Calculate P&L for the partial exit
        if position.direction == "long":
            gross_pnl = (exit_price - position.entry_price) * exit_shares
            pnl_pct = (
                ((exit_price - position.entry_price) / position.entry_price) * 100
                if position.entry_price > 0
                else 0
            )
        else:
            gross_pnl = (position.entry_price - exit_price) * exit_shares
            pnl_pct = (
                ((position.entry_price - exit_price) / position.entry_price) * 100
                if position.entry_price > 0
                else 0
            )

        # Proportional entry commission for this partial exit
        partial_entry_commission = position.entry_commission * 0.5
        net_pnl = gross_pnl - partial_entry_commission - exit_commission

        trade = Trade(
            symbol=symbol,
            direction=position.direction,
            entry_price=position.entry_price,
            exit_price=exit_price,
            shares=exit_shares,
            entry_time=position.entry_time,
            exit_time=timestamp,
            pnl=net_pnl,
            pnl_pct=pnl_pct,
            exit_reason="PARTIAL_EXIT",
        )

        # Update position
        position.shares -= exit_shares
        position.entry_commission *= 0.5  # Reduce remaining entry commission
        position.partial_exited = True

        # Return cash from partial exit
        if position.direction == "long":
            portfolio.cash += (exit_shares * exit_price) - exit_commission
        else:
            portfolio.cash += (
                (exit_shares * position.entry_price) + gross_pnl - exit_commission
            )

        portfolio.total_commissions += exit_commission
        portfolio.trades.append(trade)

        return trade

    def _exit_position(
        self,
        portfolio: Portfolio,
        symbol: str,
        exit_price: float,
        exit_reason: str,
        timestamp: datetime,
    ) -> Optional[Trade]:
        """Exit a position."""
        if symbol not in portfolio.positions:
            return None

        position = portfolio.positions[symbol]

        # Commission
        exit_commission = (position.shares * exit_price) * (
            COMMISSION_CRYPTO if "-USD" in symbol else COMMISSION_STOCK
        )

        # P&L (guard against division by zero for malformed data)
        if position.direction == "long":
            gross_pnl = (exit_price - position.entry_price) * position.shares
            pnl_pct = (
                ((exit_price - position.entry_price) / position.entry_price) * 100
                if position.entry_price > 0
                else 0
            )
        else:
            gross_pnl = (position.entry_price - exit_price) * position.shares
            pnl_pct = (
                ((position.entry_price - exit_price) / position.entry_price) * 100
                if position.entry_price > 0
                else 0
            )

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
            exit_reason=exit_reason,
        )

        # Return cash
        if position.direction == "long":
            portfolio.cash += (position.shares * exit_price) - exit_commission
        else:
            portfolio.cash += (
                (position.shares * position.entry_price) + gross_pnl - exit_commission
            )

        portfolio.total_commissions += exit_commission
        portfolio.trades.append(trade)
        del portfolio.positions[symbol]

        return trade

    def run(self) -> Dict:
        """Run the backtest."""
        if not self.load_data():
            return {}

        # Get common timestamps across all symbols
        all_timestamps = set()
        for df in self.data.values():
            all_timestamps.update(df.index.tolist())
        timestamps = sorted(all_timestamps)

        print(f"\nRunning backtest over {len(timestamps)} time periods...")

        bar_count = 0
        for timestamp in timestamps:
            bar_count += 1

            # Get current prices
            self.current_prices = {}
            for symbol, df in self.data.items():
                if timestamp in df.index:
                    self.current_prices[symbol] = float(df.loc[timestamp, "Close"])

            # Process each portfolio
            for portfolio in [
                self.aggressive,
                self.conservative,
                self.hybrid,
                self.smart,
                self.carver,
            ]:
                # Update existing positions
                for symbol in list(portfolio.positions.keys()):
                    if symbol not in self.current_prices:
                        continue

                    price = self.current_prices[symbol]
                    position = portfolio.positions[symbol]

                    # Check SMART-specific exits first (time-based, partial)
                    smart_exit_reason, smart_exit_price, do_partial = (
                        self._check_smart_exits(portfolio, position, price, timestamp)
                    )

                    if do_partial:
                        # Execute partial exit for SMART portfolio
                        self._partial_exit_position(portfolio, symbol, price, timestamp)
                    elif smart_exit_reason:
                        # Full exit due to SMART time-based exit
                        self._exit_position(
                            portfolio,
                            symbol,
                            smart_exit_price,
                            smart_exit_reason,
                            timestamp,
                        )
                        continue

                    # Standard exit checks (stop loss, trailing stop, target)
                    exit_reason, exit_price = self._update_position(position, price)

                    if exit_reason:
                        self._exit_position(
                            portfolio, symbol, exit_price, exit_reason, timestamp
                        )

                # Look for new signals
                for symbol, df in self.data.items():
                    if timestamp not in df.index:
                        continue

                    # Get data up to this point
                    idx = df.index.get_loc(timestamp)
                    if idx < 50:
                        continue

                    hist_df = df.iloc[: idx + 1]
                    signal = self._generate_signal(symbol, hist_df)

                    if signal and self._can_enter(portfolio, signal):
                        self._enter_position(portfolio, signal, timestamp)

                # Record equity
                equity = portfolio.get_equity(self.current_prices)
                portfolio.equity_curve.append(equity)

            # Progress
            if bar_count % 500 == 0:
                print(f"  Processed {bar_count}/{len(timestamps)} bars...")

        # Close remaining positions at end
        for portfolio in [
            self.aggressive,
            self.conservative,
            self.hybrid,
            self.smart,
            self.carver,
        ]:
            for symbol in list(portfolio.positions.keys()):
                if symbol in self.current_prices:
                    self._exit_position(
                        portfolio,
                        symbol,
                        self.current_prices[symbol],
                        "END_OF_BACKTEST",
                        timestamps[-1],
                    )

        return self._calculate_results()

    def _calculate_results(self) -> Dict:
        """Calculate final results."""
        results = {}

        for portfolio in [
            self.aggressive,
            self.conservative,
            self.hybrid,
            self.smart,
            self.carver,
        ]:
            trades = portfolio.trades
            wins = [t for t in trades if t.pnl >= 0]
            losses = [t for t in trades if t.pnl < 0]

            total_pnl = sum(t.pnl for t in trades)
            equity = INITIAL_CAPITAL + total_pnl

            # Win rate
            win_rate = len(wins) / len(trades) * 100 if trades else 0

            # Profit factor
            gross_profit = sum(t.pnl for t in wins) if wins else 0
            gross_loss = abs(sum(t.pnl for t in losses)) if losses else 0
            profit_factor = (
                gross_profit / gross_loss if gross_loss > 0 else float("inf")
            )

            # Max drawdown
            max_dd = 0
            peak = INITIAL_CAPITAL
            for eq in portfolio.equity_curve:
                if eq > peak:
                    peak = eq
                dd = (peak - eq) / peak * 100
                if dd > max_dd:
                    max_dd = dd

            # Average trade
            avg_win = np.mean([t.pnl for t in wins]) if wins else 0
            avg_loss = np.mean([t.pnl for t in losses]) if losses else 0

            # Sharpe Ratio (annualized)
            # Calculate daily returns from equity curve
            sharpe_ratio = 0.0
            if len(portfolio.equity_curve) > 1:
                equity_arr = np.array(portfolio.equity_curve)
                returns = np.diff(equity_arr) / equity_arr[:-1]
                if len(returns) > 0 and np.std(returns) > 0:
                    # Assuming 4H bars, ~6 bars per day, ~252 trading days
                    # Annualization factor for 4H bars: sqrt(6 * 252) = sqrt(1512) ~ 38.9
                    annualization = np.sqrt(6 * 252)
                    sharpe_ratio = (np.mean(returns) / np.std(returns)) * annualization

            results[portfolio.name] = {
                "equity": equity,
                "pnl": total_pnl,
                "pnl_pct": (total_pnl / INITIAL_CAPITAL) * 100,
                "trades": len(trades),
                "wins": len(wins),
                "losses": len(losses),
                "win_rate": win_rate,
                "profit_factor": profit_factor,
                "max_drawdown": max_dd,
                "avg_win": avg_win,
                "avg_loss": avg_loss,
                "commissions": portfolio.total_commissions,
                "sharpe_ratio": sharpe_ratio,
            }

        return results

    def print_results(self, results: Dict):
        """Print formatted results."""
        print("\n" + "=" * 70)
        print("V3 FIVE PORTFOLIO BACKTEST RESULTS")
        print("=" * 70)
        print(f"Period: {self.start_date.date()} to {self.end_date.date()}")
        print(f"Symbols: {len(self.data)} crypto")
        print(f"Initial Capital: ${INITIAL_CAPITAL:,.2f} per portfolio")
        print("=" * 70)

        for name in ["AGGRESSIVE", "CONSERVATIVE", "HYBRID", "SMART", "CARVER"]:
            r = results.get(name, {})
            print(f"\n[{name}]")
            print(f"  Final Equity:  ${r.get('equity', 0):,.2f}")
            print(
                f"  P&L:           ${r.get('pnl', 0):+,.2f} ({r.get('pnl_pct', 0):+.2f}%)"
            )
            print(
                f"  Trades:        {r.get('trades', 0)} (W:{r.get('wins', 0)} L:{r.get('losses', 0)})"
            )
            print(f"  Win Rate:      {r.get('win_rate', 0):.1f}%")
            print(f"  Profit Factor: {r.get('profit_factor', 0):.2f}")
            print(f"  Max Drawdown:  {r.get('max_drawdown', 0):.2f}%")
            print(f"  Sharpe Ratio:  {r.get('sharpe_ratio', 0):.2f}")
            print(f"  Avg Win:       ${r.get('avg_win', 0):+.2f}")
            print(f"  Avg Loss:      ${r.get('avg_loss', 0):.2f}")
            print(f"  Commissions:   ${r.get('commissions', 0):.2f}")

        # Summary comparison
        print("\n" + "-" * 80)
        print("PORTFOLIO COMPARISON")
        print("-" * 80)
        print(
            f"{'Portfolio':<15} {'P&L':>12} {'Win Rate':>10} {'PF':>8} {'Sharpe':>8} {'MaxDD':>8}"
        )
        print("-" * 80)

        for name in ["AGGRESSIVE", "CONSERVATIVE", "HYBRID", "SMART", "CARVER"]:
            r = results.get(name, {})
            pnl = f"${r.get('pnl', 0):+,.0f}"
            wr = f"{r.get('win_rate', 0):.1f}%"
            pf = f"{r.get('profit_factor', 0):.2f}"
            sr = f"{r.get('sharpe_ratio', 0):.2f}"
            dd = f"{r.get('max_drawdown', 0):.1f}%"
            print(f"{name:<15} {pnl:>12} {wr:>10} {pf:>8} {sr:>8} {dd:>8}")

        # Winner
        best = max(results.items(), key=lambda x: x[1].get("pnl", 0))
        print("-" * 80)
        print(f"LEADER: {best[0]} with ${best[1].get('pnl', 0):+,.2f}")
        print("=" * 80)


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(description="V3 Five Portfolio Backtest")
    parser.add_argument(
        "--months", type=int, default=6, help="Months of history (default: 6)"
    )
    parser.add_argument("--start", type=str, help="Start date (YYYY-MM-DD)")
    parser.add_argument("--end", type=str, help="End date (YYYY-MM-DD)")
    parser.add_argument("--symbols", nargs="+", help="Custom symbols to test")
    args = parser.parse_args()

    # Determine dates
    end_date = datetime.now()
    if args.end:
        end_date = datetime.strptime(args.end, "%Y-%m-%d")

    if args.start:
        start_date = datetime.strptime(args.start, "%Y-%m-%d")
    else:
        start_date = end_date - timedelta(days=args.months * 30)

    # Symbols
    symbols = args.symbols if args.symbols else CRYPTO_SYMBOLS

    # Run backtest
    backtester = V3Backtester(symbols, start_date, end_date)
    results = backtester.run()

    if results:
        backtester.print_results(results)


if __name__ == "__main__":
    main()
