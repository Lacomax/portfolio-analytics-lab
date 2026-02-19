#!/usr/bin/env python3
"""
CARVER Portfolio Optimization Backtest
=======================================
Tests CARVER-specific parameters to find optimal volatility targeting and Kelly sizing.

Parameters tested:
1. ATR Risk % (position sizing based on volatility): 0.5%, 1.0%, 1.5%, 2.0%
2. Kelly Fraction: 0.25 (quarter), 0.5 (half), 0.75, 1.0 (full)
3. Kelly Min Trades: 10, 20, 30, 50
4. Regime Filter: on/off, different VIX thresholds

Usage:
    python backtests/backtest_carver_optimization.py                  # Run all tests
    python backtests/backtest_carver_optimization.py --test atr       # ATR risk % only
    python backtests/backtest_carver_optimization.py --test kelly     # Kelly fraction only
    python backtests/backtest_carver_optimization.py --test min-trades # Kelly min trades
    python backtests/backtest_carver_optimization.py --test regime    # Regime filter
    python backtests/backtest_carver_optimization.py --test compare   # CARVER vs Fixed sizing
    python backtests/backtest_carver_optimization.py --quick          # 1 month quick test
"""

import argparse
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yfinance as yf

# Load shared config
from backtests.shared_config import (
    ATR_TRAIL_CRYPTO,
    ATR_TRAIL_STOCK,
    BREAKEVEN_PCT,
    COMMISSION_CRYPTO,
    COMMISSION_STOCK,
    EXCLUDED_CRYPTO,
    EXCLUDED_QUANTUM,
    INITIAL_CAPITAL,
    MAX_POSITIONS,
)
from src.indicators.core import atr as calculate_atr
from src.indicators.core import sma
from src.signals.unified_scorer import UnifiedSignalScorer

# =============================================================================
# SYMBOL LISTS
# =============================================================================
CRYPTO_SYMBOLS = [
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",
    "AVAX-USD",
    "LINK-USD",
    "ATOM-USD",
    "DOT-USD",
    "ADA-USD",
]
STOCK_SYMBOLS = [
    "NVDA",
    "AMD",
    "AAPL",
    "MSFT",
    "GOOGL",
    "AMZN",
    "META",
    "TSLA",
    "COIN",
    "HOOD",
]
ALL_SYMBOLS = CRYPTO_SYMBOLS + STOCK_SYMBOLS

EXCLUDED_SYMBOLS = EXCLUDED_QUANTUM | EXCLUDED_CRYPTO

# =============================================================================
# DATA CLASSES
# =============================================================================


@dataclass
class CarverConfig:
    """CARVER-specific configuration for testing."""

    name: str
    description: str

    # ATR-based volatility targeting
    atr_risk_pct: float = 0.01  # Risk % of equity per trade (1% default)
    atr_multiplier: float = 1.5  # Stop at N x ATR
    max_position_pct: float = 0.15  # Max position size (15% default)

    # Kelly criterion
    kelly_enabled: bool = True
    kelly_fraction: float = 0.5  # Half-Kelly default
    kelly_min_trades: int = 20  # Min trades before using Kelly
    kelly_max_fraction: float = 0.10  # Cap Kelly at 10%

    # Regime filter
    regime_filter_enabled: bool = True
    vix_halt_threshold: float = 35.0  # No entries if VIX > this
    reduce_size_vix: float = 25.0  # Reduce position size if VIX > this
    reduce_size_mult: float = 0.5  # Multiplier when VIX elevated

    # Backtest settings
    months: int = 3
    interval: str = "4h"
    min_score: int = 40


@dataclass
class Position:
    symbol: str
    direction: str
    entry_price: float
    entry_bar: int
    shares: float
    stop_loss: float
    target: float
    trailing_stop: float = 0.0
    at_breakeven: bool = False
    is_crypto: bool = False

    def unrealized_pct(self, price: float) -> float:
        mult = 1 if self.direction == "long" else -1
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


@dataclass
class CarverResult:
    config_name: str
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
        wins = sum(t.pnl for t in self.trades if t.pnl > 0)
        losses = abs(sum(t.pnl for t in self.trades if t.pnl < 0))
        return wins / losses if losses > 0 else float("inf")

    @property
    def max_drawdown(self) -> float:
        if not self.trades:
            return 0.0
        curve = [INITIAL_CAPITAL]
        for trade in self.trades:
            curve.append(curve[-1] + trade.pnl)
        peak = curve[0]
        max_dd = 0.0
        for eq in curve:
            peak = max(peak, eq)
            dd = (peak - eq) / peak * 100
            max_dd = max(max_dd, dd)
        return max_dd

    @property
    def avg_win(self) -> float:
        wins = [t.pnl for t in self.trades if t.pnl > 0]
        return np.mean(wins) if wins else 0.0

    @property
    def avg_loss(self) -> float:
        losses = [t.pnl for t in self.trades if t.pnl < 0]
        return np.mean(losses) if losses else 0.0

    @property
    def sharpe_ratio(self) -> float:
        """Annualized Sharpe ratio (simplified)."""
        if not self.trades:
            return 0.0
        returns = [t.pnl_pct for t in self.trades]
        if len(returns) < 2:
            return 0.0
        mean_ret = np.mean(returns)
        std_ret = np.std(returns)
        if std_ret == 0:
            return 0.0
        # Annualize assuming ~250 trades per year
        return (mean_ret / std_ret) * np.sqrt(250 / max(len(returns), 1))


# =============================================================================
# CARVER BACKTESTER
# =============================================================================


class CarverBacktester:
    """Backtest engine specifically for CARVER optimization."""

    def __init__(self, config: CarverConfig):
        self.config = config
        self.scorer = UnifiedSignalScorer()
        self.result = CarverResult(config_name=config.name)
        self.positions: Dict[str, Position] = {}
        self.equity = INITIAL_CAPITAL

        # Kelly tracking
        self.kelly_wins = 0
        self.kelly_losses = 0
        self.kelly_avg_win = 0.0
        self.kelly_avg_loss = 0.0

        # VIX data for regime filter
        self.vix_data: Optional[pd.DataFrame] = None

    def _fetch_data(self, symbol: str) -> Optional[pd.DataFrame]:
        """Fetch historical data for symbol."""
        try:
            end = datetime.now()
            start = end - timedelta(days=self.config.months * 30 + 10)
            df = yf.Ticker(symbol).history(
                start=start, end=end, interval=self.config.interval
            )
            if df.empty or len(df) < 60:
                return None
            return df
        except Exception:
            return None

    def _fetch_vix(self) -> Optional[pd.DataFrame]:
        """Fetch VIX data for regime filtering."""
        try:
            end = datetime.now()
            start = end - timedelta(days=self.config.months * 30 + 10)
            df = yf.Ticker("^VIX").history(start=start, end=end, interval="1d")
            if not df.empty:
                return df
        except Exception:
            pass
        return None

    def _get_vix_level(self, timestamp) -> float:
        """Get VIX level for a given timestamp."""
        if self.vix_data is None:
            return 20.0  # Default moderate VIX

        try:
            # Find the closest VIX date <= timestamp
            vix_dates = self.vix_data.index
            valid_dates = [d for d in vix_dates if d.date() <= timestamp.date()]
            if valid_dates:
                closest = max(valid_dates)
                return float(self.vix_data.loc[closest, "Close"])
        except Exception:
            pass
        return 20.0

    def _detect_regime(self, closes: np.ndarray) -> str:
        """Detect market regime from price data."""
        if len(closes) < 50:
            return "NEUTRAL"
        sma20 = sma(closes, 20)
        sma50 = sma(closes, 50)
        if np.isnan(sma20[-1]) or np.isnan(sma50[-1]):
            return "NEUTRAL"
        if sma20[-1] > sma50[-1] and closes[-1] > sma20[-1]:
            return "BULL"
        elif sma20[-1] < sma50[-1] and closes[-1] < sma20[-1]:
            return "BEAR"
        return "NEUTRAL"

    def _get_commission(self, symbol: str) -> float:
        """Get commission rate for symbol."""
        return COMMISSION_CRYPTO if "-USD" in symbol else COMMISSION_STOCK

    def _calculate_kelly_fraction(self) -> float:
        """Calculate Kelly fraction based on historical performance."""
        if not self.config.kelly_enabled:
            return self.config.max_position_pct  # Use fixed sizing

        total_trades = self.kelly_wins + self.kelly_losses

        # Not enough trades - use a reasonable default that allows trading
        # CARVER_KELLY_DEFAULT (2%) is too conservative for testing
        if total_trades < self.config.kelly_min_trades:
            # Use 5% default (halfway between 2% and 10% cap)
            return 0.05

        # Calculate Kelly criterion
        win_rate = self.kelly_wins / total_trades

        # Win/loss ratio (average win / average loss)
        if self.kelly_avg_loss == 0:
            wl_ratio = 1.0
        else:
            wl_ratio = abs(self.kelly_avg_win / self.kelly_avg_loss)

        # Kelly formula: f* = W - (1-W)/R where W=win rate, R=win/loss ratio
        kelly = win_rate - (1 - win_rate) / wl_ratio if wl_ratio > 0 else 0

        # Apply fraction (half-Kelly, quarter-Kelly, etc.)
        kelly = kelly * self.config.kelly_fraction

        # Clamp to reasonable range
        kelly = max(0.02, min(kelly, self.config.kelly_max_fraction))  # Min 2%

        return kelly

    def _calculate_position_size(
        self, price: float, atr_val: float, timestamp, regime: str
    ) -> float:
        """
        Calculate position size using CARVER's volatility targeting.

        Method: Size position so that 1 ATR move = atr_risk_pct of equity
        This means more volatile assets get smaller positions.
        """
        # Base position size from volatility targeting
        # If stop is 2x ATR away, we risk: shares * 2 * ATR
        # We want: shares * 2 * ATR = equity * atr_risk_pct
        # So: shares = (equity * atr_risk_pct) / (2 * ATR)

        if atr_val <= 0:
            atr_val = price * 0.02  # Assume 2% volatility if no ATR

        # Volatility-based sizing
        risk_amount = self.equity * self.config.atr_risk_pct
        stop_distance = atr_val * self.config.atr_multiplier
        shares_from_vol = risk_amount / stop_distance if stop_distance > 0 else 0

        # Value of position
        position_value = shares_from_vol * price

        # Kelly-based adjustment
        kelly_frac = self._calculate_kelly_fraction()
        max_value_kelly = self.equity * kelly_frac

        # Standard max position cap
        max_value_cap = self.equity * self.config.max_position_pct

        # Take minimum of all caps
        final_value = min(position_value, max_value_kelly, max_value_cap)

        # VIX-based reduction
        if self.config.regime_filter_enabled:
            vix = self._get_vix_level(timestamp)
            if vix > self.config.reduce_size_vix:
                final_value *= self.config.reduce_size_mult

        # Regime-based reduction
        if regime == "NEUTRAL":
            final_value *= 0.7  # Reduce in sideways markets

        return final_value / price if price > 0 else 0

    def _check_entry(
        self, signal, symbol: str, regime: str, timestamp
    ) -> Tuple[bool, str, float]:
        """Check if CARVER should enter this trade."""
        if not signal:
            return False, None, 1.0

        # Quality filter
        if signal.entry_quality not in ["EXCELLENT", "GOOD"]:
            return False, None, 1.0

        # Score filter
        if abs(signal.score) < self.config.min_score:
            return False, None, 1.0

        # Excluded symbols
        if symbol in EXCLUDED_SYMBOLS:
            return False, None, 1.0

        direction = "long" if signal.score > 0 else "short"

        # Regime alignment
        if (direction == "long" and regime == "BEAR") or (
            direction == "short" and regime == "BULL"
        ):
            return False, None, 1.0

        # VIX halt
        if self.config.regime_filter_enabled:
            vix = self._get_vix_level(timestamp)
            if vix > self.config.vix_halt_threshold:
                return False, None, 1.0

        return True, direction, 1.0

    def _check_exit(
        self, pos: Position, price: float, bar: int, atr_val: float
    ) -> Tuple[bool, str, float]:
        """Check if position should exit."""
        pnl_pct = pos.unrealized_pct(price)
        trail_mult = ATR_TRAIL_CRYPTO if pos.is_crypto else ATR_TRAIL_STOCK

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
            if pos.direction == "long":
                pos.trailing_stop = max(pos.trailing_stop, price - trail_dist)
            else:
                pos.trailing_stop = min(pos.trailing_stop, price + trail_dist)

        # Stop checks
        if pos.direction == "long":
            if price <= pos.stop_loss:
                return True, "stop_loss", pos.stop_loss
            if pos.at_breakeven and price <= pos.trailing_stop:
                return True, "trailing", pos.trailing_stop
            if price >= pos.target:
                return True, "target", pos.target
        else:
            if price >= pos.stop_loss:
                return True, "stop_loss", pos.stop_loss
            if pos.at_breakeven and price >= pos.trailing_stop:
                return True, "trailing", pos.trailing_stop
            if price <= pos.target:
                return True, "target", pos.target

        return False, "", 0.0

    def _close_position(self, pos: Position, exit_price: float, bar: int, reason: str):
        """Close position and record trade."""
        commission = self._get_commission(pos.symbol)

        if pos.direction == "long":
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
        )

        self.equity += net_pnl
        self.result.trades.append(trade)

        # Update Kelly tracking
        if net_pnl > 0:
            self.kelly_wins += 1
            self.kelly_avg_win = (
                self.kelly_avg_win * (self.kelly_wins - 1) + net_pnl
            ) / self.kelly_wins
        else:
            self.kelly_losses += 1
            if self.kelly_losses > 0:
                self.kelly_avg_loss = (
                    self.kelly_avg_loss * (self.kelly_losses - 1) + net_pnl
                ) / self.kelly_losses

    def _run_symbol(self, symbol: str, df: pd.DataFrame):
        """Run backtest for a single symbol."""
        is_crypto = "-USD" in symbol
        atr_values = calculate_atr(
            df["High"].values, df["Low"].values, df["Close"].values, 14
        )

        for i in range(50, len(df)):
            price = df["Close"].iloc[i]
            timestamp = df.index[i]
            atr_val = (
                atr_values[i]
                if i < len(atr_values) and not np.isnan(atr_values[i])
                else (df["High"].iloc[i] - df["Low"].iloc[i])
            )
            df_slice = df.iloc[: i + 1].copy()
            regime = self._detect_regime(df_slice["Close"].values)

            # Generate signal
            signal = None
            try:
                signal = self.scorer.generate_signal(df_slice, symbol)
            except Exception:
                pass

            # Check exit
            if symbol in self.positions:
                pos = self.positions[symbol]
                should_exit, reason, exit_price = self._check_exit(
                    pos, price, i, atr_val
                )
                if should_exit:
                    self._close_position(pos, exit_price, i, reason)
                    del self.positions[symbol]

            # Check entry
            if symbol not in self.positions and len(self.positions) < MAX_POSITIONS:
                can_enter, direction, _ = self._check_entry(
                    signal, symbol, regime, timestamp
                )

                if can_enter and direction:
                    shares = self._calculate_position_size(
                        price, atr_val, timestamp, regime
                    )

                    if (
                        shares > 0 and shares * price < self.equity * 0.95
                    ):  # Leave some cash
                        stop = (
                            price - (self.config.atr_multiplier * atr_val)
                            if direction == "long"
                            else price + (self.config.atr_multiplier * atr_val)
                        )
                        target = (
                            price + (3 * atr_val)
                            if direction == "long"
                            else price - (3 * atr_val)
                        )

                        self.positions[symbol] = Position(
                            symbol=symbol,
                            direction=direction,
                            entry_price=price,
                            entry_bar=i,
                            shares=shares,
                            stop_loss=stop,
                            target=target,
                            trailing_stop=stop,
                            is_crypto=is_crypto,
                        )

        # Close remaining position
        if symbol in self.positions:
            last_price = df["Close"].iloc[-1]
            self._close_position(self.positions[symbol], last_price, len(df) - 1, "end")
            del self.positions[symbol]

    def run(self) -> CarverResult:
        """Run the full backtest."""
        print(f"\n  {self.config.name}: {self.config.description}")

        # Fetch VIX for regime filter
        if self.config.regime_filter_enabled:
            self.vix_data = self._fetch_vix()

        # Run for each symbol
        symbols = CRYPTO_SYMBOLS + STOCK_SYMBOLS
        for symbol in symbols:
            df = self._fetch_data(symbol)
            if df is not None:
                self._run_symbol(symbol, df)

        self.result.equity = self.equity
        return self.result


# =============================================================================
# TEST CONFIGURATIONS
# =============================================================================


def create_atr_risk_tests(months: int = 3) -> List[CarverConfig]:
    """Test different ATR risk percentages (Kelly disabled to isolate ATR effect)."""
    return [
        CarverConfig(
            name="ATR_0.5%",
            description="ATR risk = 0.5% (conservative, no Kelly)",
            atr_risk_pct=0.005,
            kelly_enabled=False,  # Disable Kelly to see pure ATR effect
            months=months,
        ),
        CarverConfig(
            name="ATR_1.0%",
            description="ATR risk = 1.0% (default, no Kelly)",
            atr_risk_pct=0.01,
            kelly_enabled=False,
            months=months,
        ),
        CarverConfig(
            name="ATR_1.5%",
            description="ATR risk = 1.5% (moderate, no Kelly)",
            atr_risk_pct=0.015,
            kelly_enabled=False,
            months=months,
        ),
        CarverConfig(
            name="ATR_2.0%",
            description="ATR risk = 2.0% (aggressive, no Kelly)",
            atr_risk_pct=0.02,
            kelly_enabled=False,
            months=months,
        ),
    ]


def create_kelly_fraction_tests(months: int = 3) -> List[CarverConfig]:
    """Test different Kelly fractions."""
    return [
        CarverConfig(
            name="Kelly_0.25",
            description="Quarter-Kelly (most conservative)",
            kelly_fraction=0.25,
            months=months,
        ),
        CarverConfig(
            name="Kelly_0.50",
            description="Half-Kelly (default - balanced)",
            kelly_fraction=0.50,
            months=months,
        ),
        CarverConfig(
            name="Kelly_0.75",
            description="Three-quarter Kelly",
            kelly_fraction=0.75,
            months=months,
        ),
        CarverConfig(
            name="Kelly_1.00",
            description="Full Kelly (most aggressive)",
            kelly_fraction=1.0,
            months=months,
        ),
    ]


def create_kelly_min_trades_tests(months: int = 3) -> List[CarverConfig]:
    """Test different minimum trades before Kelly kicks in."""
    return [
        CarverConfig(
            name="MinTrades_10",
            description="Kelly after 10 trades (early adaptation)",
            kelly_min_trades=10,
            months=months,
        ),
        CarverConfig(
            name="MinTrades_20",
            description="Kelly after 20 trades (default)",
            kelly_min_trades=20,
            months=months,
        ),
        CarverConfig(
            name="MinTrades_30",
            description="Kelly after 30 trades (more data)",
            kelly_min_trades=30,
            months=months,
        ),
        CarverConfig(
            name="MinTrades_50",
            description="Kelly after 50 trades (conservative start)",
            kelly_min_trades=50,
            months=months,
        ),
    ]


def create_regime_tests(months: int = 3) -> List[CarverConfig]:
    """Test regime filter on/off and VIX thresholds."""
    return [
        CarverConfig(
            name="Regime_OFF",
            description="No regime filtering",
            regime_filter_enabled=False,
            months=months,
        ),
        CarverConfig(
            name="Regime_ON_VIX35",
            description="Regime filter: halt VIX>35 (default)",
            regime_filter_enabled=True,
            vix_halt_threshold=35.0,
            reduce_size_vix=25.0,
            months=months,
        ),
        CarverConfig(
            name="Regime_ON_VIX30",
            description="Regime filter: halt VIX>30 (stricter)",
            regime_filter_enabled=True,
            vix_halt_threshold=30.0,
            reduce_size_vix=20.0,
            months=months,
        ),
        CarverConfig(
            name="Regime_ON_VIX25",
            description="Regime filter: halt VIX>25 (very strict)",
            regime_filter_enabled=True,
            vix_halt_threshold=25.0,
            reduce_size_vix=18.0,
            months=months,
        ),
    ]


def create_comparison_tests(months: int = 3) -> List[CarverConfig]:
    """Compare CARVER volatility targeting vs fixed sizing."""
    return [
        CarverConfig(
            name="CARVER_Full",
            description="Full CARVER: ATR sizing + Half-Kelly + Regime",
            atr_risk_pct=0.01,
            kelly_enabled=True,
            kelly_fraction=0.5,
            regime_filter_enabled=True,
            months=months,
        ),
        CarverConfig(
            name="CARVER_NoKelly",
            description="CARVER without Kelly (ATR + Regime only)",
            atr_risk_pct=0.01,
            kelly_enabled=False,
            regime_filter_enabled=True,
            months=months,
        ),
        CarverConfig(
            name="CARVER_NoRegime",
            description="CARVER without Regime (ATR + Kelly only)",
            atr_risk_pct=0.01,
            kelly_enabled=True,
            kelly_fraction=0.5,
            regime_filter_enabled=False,
            months=months,
        ),
        CarverConfig(
            name="Fixed_20%",
            description="Fixed 20% position sizing (no CARVER features)",
            atr_risk_pct=0.05,  # High risk = essentially fixed sizing
            kelly_enabled=False,
            regime_filter_enabled=False,
            max_position_pct=0.20,
            months=months,
        ),
    ]


# =============================================================================
# RESULT FORMATTING
# =============================================================================


def format_results(results: List[CarverResult]) -> str:
    """Format results as a comparison table."""
    lines = []
    lines.append(f"\n{'='*100}")
    lines.append(
        f"{'Config':<20} {'P&L':>10} {'WR%':>8} {'PF':>8} {'MaxDD':>8} {'Trades':>8} {'AvgWin':>10} {'AvgLoss':>10} {'Sharpe':>8}"
    )
    lines.append("-" * 100)

    # Sort by P&L descending
    sorted_results = sorted(results, key=lambda r: r.total_pnl, reverse=True)

    for r in sorted_results:
        pnl = r.total_pnl
        wr = r.win_rate
        pf = r.profit_factor
        dd = r.max_drawdown
        trades = len(r.trades)
        avg_win = r.avg_win
        avg_loss = r.avg_loss
        sharpe = r.sharpe_ratio

        pf_str = f"{pf:.2f}" if pf < 100 else "INF"

        lines.append(
            f"{r.config_name:<20} ${pnl:>+8,.0f} {wr:>7.1f}% {pf_str:>8} {dd:>7.1f}% {trades:>8} ${avg_win:>+8,.0f} ${avg_loss:>+8,.0f} {sharpe:>7.2f}"
        )

    lines.append("=" * 100)

    # Winner
    if sorted_results:
        winner = sorted_results[0]
        lines.append(
            f"\nWINNER: {winner.config_name} with ${winner.total_pnl:+,.2f} P&L, {winner.win_rate:.1f}% WR, {winner.max_drawdown:.1f}% MaxDD"
        )

    return "\n".join(lines)


def run_test_suite(configs: List[CarverConfig], test_name: str) -> List[CarverResult]:
    """Run a suite of tests."""
    print(f"\n{'='*80}")
    print(f"  {test_name}")
    print(f"{'='*80}")

    results = []
    for config in configs:
        bt = CarverBacktester(config)
        result = bt.run()
        results.append(result)
        print(
            f"    {config.name}: ${result.total_pnl:+,.0f} ({result.win_rate:.1f}% WR, {len(result.trades)} trades)"
        )

    return results


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="CARVER Portfolio Optimization Backtest"
    )
    parser.add_argument(
        "--test",
        type=str,
        choices=["atr", "kelly", "min-trades", "regime", "compare"],
        help="Run specific test suite",
    )
    parser.add_argument("--quick", action="store_true", help="Quick 1-month test")
    parser.add_argument(
        "--months", type=int, default=3, help="Backtest period in months"
    )
    args = parser.parse_args()

    months = 1 if args.quick else args.months

    all_results = {}

    print(f"\n{'='*80}")
    print("  CARVER PORTFOLIO OPTIMIZATION BACKTEST")
    print(f"  Period: {months} month(s)")
    print(f"{'='*80}")

    # Run selected or all tests
    if args.test == "atr" or args.test is None:
        configs = create_atr_risk_tests(months)
        results = run_test_suite(configs, "TEST 1: ATR Risk % Comparison")
        print(format_results(results))
        all_results["atr_risk"] = results

    if args.test == "kelly" or args.test is None:
        configs = create_kelly_fraction_tests(months)
        results = run_test_suite(configs, "TEST 2: Kelly Fraction Comparison")
        print(format_results(results))
        all_results["kelly_fraction"] = results

    if args.test == "min-trades" or args.test is None:
        configs = create_kelly_min_trades_tests(months)
        results = run_test_suite(configs, "TEST 3: Kelly Minimum Trades Comparison")
        print(format_results(results))
        all_results["kelly_min_trades"] = results

    if args.test == "regime" or args.test is None:
        configs = create_regime_tests(months)
        results = run_test_suite(configs, "TEST 4: Regime Filter Comparison")
        print(format_results(results))
        all_results["regime_filter"] = results

    if args.test == "compare" or args.test is None:
        configs = create_comparison_tests(months)
        results = run_test_suite(configs, "TEST 5: CARVER vs Fixed Sizing")
        print(format_results(results))
        all_results["comparison"] = results

    # Summary
    if all_results and args.test is None:
        print(f"\n{'='*80}")
        print("  OPTIMIZATION SUMMARY")
        print(f"{'='*80}")

        recommendations = []

        if "atr_risk" in all_results:
            winner = max(all_results["atr_risk"], key=lambda r: r.total_pnl)
            recommendations.append(
                f"  ATR Risk %: {winner.config_name} (${winner.total_pnl:+,.0f})"
            )

        if "kelly_fraction" in all_results:
            winner = max(all_results["kelly_fraction"], key=lambda r: r.total_pnl)
            recommendations.append(
                f"  Kelly Fraction: {winner.config_name} (${winner.total_pnl:+,.0f})"
            )

        if "kelly_min_trades" in all_results:
            winner = max(all_results["kelly_min_trades"], key=lambda r: r.total_pnl)
            recommendations.append(
                f"  Kelly Min Trades: {winner.config_name} (${winner.total_pnl:+,.0f})"
            )

        if "regime_filter" in all_results:
            winner = max(all_results["regime_filter"], key=lambda r: r.total_pnl)
            recommendations.append(
                f"  Regime Filter: {winner.config_name} (${winner.total_pnl:+,.0f})"
            )

        if "comparison" in all_results:
            # Compare CARVER_Full with Fixed_20%
            carver_full = next(
                (r for r in all_results["comparison"] if "Full" in r.config_name), None
            )
            fixed = next(
                (r for r in all_results["comparison"] if "Fixed" in r.config_name), None
            )
            if carver_full and fixed:
                diff = carver_full.total_pnl - fixed.total_pnl
                better = "CARVER" if diff > 0 else "Fixed"
                recommendations.append(
                    f"\n  Volatility Targeting: {better} is better by ${abs(diff):,.0f}"
                )
                if carver_full.max_drawdown < fixed.max_drawdown:
                    recommendations.append(
                        f"  Risk-Adjusted: CARVER has {fixed.max_drawdown - carver_full.max_drawdown:.1f}% less drawdown"
                    )

        for rec in recommendations:
            print(rec)

        print(f"\n{'='*80}")

    # Save results
    if all_results:
        output_file = Path(__file__).parent / "carver_optimization_results.json"
        serializable = {}
        for test_name, results in all_results.items():
            serializable[test_name] = [
                {
                    "config": r.config_name,
                    "pnl": r.total_pnl,
                    "win_rate": r.win_rate,
                    "profit_factor": r.profit_factor if r.profit_factor < 100 else 999,
                    "max_drawdown": r.max_drawdown,
                    "trades": len(r.trades),
                    "avg_win": r.avg_win,
                    "avg_loss": r.avg_loss,
                    "sharpe": r.sharpe_ratio,
                }
                for r in results
            ]

        with open(output_file, "w") as f:
            json.dump(serializable, f, indent=2)
        print(f"\nResults saved to: {output_file}")


if __name__ == "__main__":
    main()
