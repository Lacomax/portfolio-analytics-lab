#!/usr/bin/env python3
"""
Overnight Holding Strategy Backtest - CARVER Portfolio
=======================================================
A/B comparison of EOD Close vs Overnight Holding using CARVER portfolio logic.

This backtest mirrors production CARVER behavior exactly:
- Entry: EXCELLENT/GOOD quality, score > 40, regime filter
- Sizing: Half-Kelly position sizing
- Exit: Breakeven at +0.75%, tiered trailing, signal-aware resets
- Stop: 2x ATR stop loss, 3x ATR target

Key comparison:
- G1 (EOD Close): Close all stock positions at 3:50 PM ET daily
- G2 (Overnight Hold): Hold stocks Mon-Thu, close Friday only + protective rules

Usage:
    python backtests/backtest_overnight_holding.py         # Run comparison
    python backtests/backtest_overnight_holding.py --verbose
    python backtests/backtest_overnight_holding.py --months 6

Expected Results (based on analysis):
    - EOD Close: ~1.42%/trade left on table, R-mult ~0.63
    - Overnight Hold: Should improve R-mult to 0.85-1.0
"""

import argparse
import logging
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import yfinance as yf

warnings.filterwarnings("ignore")
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# =============================================================================
# LOAD CONFIGURATION FROM SHARED CONFIG (same as production)
# =============================================================================
from backtests.shared_config import (
    ATR_TRAIL_CRYPTO,
    ATR_TRAIL_STOCK,
    BREAKEVEN_PCT,
    CARVER_KELLY_DEFAULT,
    CARVER_KELLY_MAX,
    CARVER_KELLY_MIN_TRADES,
    CARVER_MAX_POSITION_PCT,
    CARVER_MIN_SCORE,
    COMMISSION_CRYPTO,
    COMMISSION_STOCK,
    INITIAL_CAPITAL,
    MAX_POSITION_PCT,
    MAX_POSITIONS,
    TIERED_ENABLED,
    TIERED_TIER1_MULTIPLIER,
    TIERED_TIER1_PROFIT_PCT,
    TIERED_TIER2_MULTIPLIER,
    TIERED_TIER2_PROFIT_PCT,
    VIX_ELEVATED,
)
from src.indicators.core import atr as calculate_atr
from src.signals.unified_scorer import UnifiedSignalScorer

# =============================================================================
# SYMBOL LISTS (using validated watchlist subset)
# =============================================================================
# Focus on symbols with sufficient liquidity and data
STOCK_SYMBOLS = [
    # US Large-cap (liquid, good data)
    "AAPL",
    "MSFT",
    "NVDA",
    "AMD",
    "GOOGL",
    "AMZN",
    "META",
    "TSLA",
    # US Growth/Fintech
    "COIN",
    "HOOD",
    "SOFI",
    "PLTR",
]

CRYPTO_SYMBOLS = [
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",
    "AVAX-USD",
    "LINK-USD",
]


# =============================================================================
# DATA CLASSES (matching production)
# =============================================================================
@dataclass
class Position:
    """Position matching production CARVER logic."""

    symbol: str
    direction: str
    entry_price: float
    entry_bar: int
    entry_time: datetime
    shares: float
    initial_shares: float
    stop_loss: float
    target: float
    atr: float
    is_crypto: bool = False
    trailing_stop: float = 0.0
    at_breakeven: bool = False
    trailing_resets: int = 0
    last_reset_bar: int = 0
    highest_price: float = 0.0
    lowest_price: float = 0.0

    def unrealized_pct(self, price: float) -> float:
        if self.entry_price <= 0:
            return 0.0
        if self.direction == "long":
            return ((price - self.entry_price) / self.entry_price) * 100
        return ((self.entry_price - price) / self.entry_price) * 100

    def unrealized_pnl(self, price: float) -> float:
        if self.direction == "long":
            return (price - self.entry_price) * self.shares
        return (self.entry_price - price) * self.shares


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
    exit_reason: str
    entry_time: datetime
    exit_time: datetime
    bars_held: int
    is_crypto: bool = False
    # For overnight analysis
    next_open_price: float = 0.0  # Price at next day open
    overnight_pnl: float = 0.0  # P&L if held to next open


@dataclass
class BacktestResults:
    """Backtest results container."""

    name: str
    trades: list = field(default_factory=list)
    total_pnl: float = 0.0
    stock_pnl: float = 0.0
    crypto_pnl: float = 0.0
    num_trades: int = 0
    num_winners: int = 0
    win_rate: float = 0.0
    avg_r_multiple: float = 0.0
    sharpe_ratio: float = 0.0
    max_drawdown: float = 0.0
    # Overnight-specific metrics
    eod_exits: int = 0  # Trades closed at EOD
    overnight_gain_total: float = 0.0  # Total gain from holding overnight
    overnight_loss_total: float = 0.0  # Total loss from holding overnight


# =============================================================================
# CARVER BACKTESTER
# =============================================================================
class CarverBacktester:
    """
    CARVER portfolio backtester with production-equivalent logic.

    This mirrors exactly what paper_trader_v3.py does for CARVER:
    - Entry: EXCELLENT/GOOD quality, score > 40, regime filter
    - Sizing: Half-Kelly (after 20 trades)
    - Exit: Breakeven + tiered trailing + signal-aware resets
    """

    def __init__(
        self,
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        overnight_holding: bool = False,
        verbose: bool = False,
    ):
        self.symbols = symbols
        self.start_date = start_date
        self.end_date = end_date
        self.overnight_holding = overnight_holding
        self.verbose = verbose

        # Portfolio state
        self.cash = INITIAL_CAPITAL
        self.positions: dict[str, Position] = {}
        self.trades: list[Trade] = []
        self.equity_curve: list[float] = []

        # Kelly tracking (production mirrors this)
        self.wins = 0
        self.losses = 0
        self.avg_win = 0.0
        self.avg_loss = 0.0

        # Signal scorer
        self.scorer = UnifiedSignalScorer()

        # Data cache
        self.data_cache: dict[str, pd.DataFrame] = {}
        self.vix_data: pd.DataFrame = pd.DataFrame()

    def _is_crypto(self, symbol: str) -> bool:
        return symbol.endswith("-USD")

    def _get_trail_mult(self, symbol: str) -> float:
        return ATR_TRAIL_CRYPTO if self._is_crypto(symbol) else ATR_TRAIL_STOCK

    def _get_commission(self, symbol: str, shares: float, price: float) -> float:
        value = shares * price
        if self._is_crypto(symbol):
            return value * COMMISSION_CRYPTO
        return max(1.0, shares * COMMISSION_STOCK)

    def _get_regime(self, vix: float) -> str:
        """Simple regime based on VIX."""
        if vix > 30:
            return "BEAR"
        elif vix < 15:
            return "BULL"
        return "NEUTRAL"

    def _is_eod_close_window(self, dt: datetime) -> bool:
        """
        Check if in EOD close window for stocks.

        For hourly backtest data, we check if it's the last trading hour (3-4 PM ET).
        In production with 5min bars, this would be 3:50-4:00 PM.
        """
        import pytz

        # Convert to ET timezone (yfinance returns UTC-aware timestamps)
        et = pytz.timezone("US/Eastern")
        try:
            if dt.tzinfo is None:
                # Assume UTC if no timezone
                dt = pytz.utc.localize(dt)
            dt_et = dt.astimezone(et)
        except Exception:
            # Fallback: just use the raw hour
            dt_et = dt

        # For hourly data: close at the 3PM or 4PM bar (15:00-16:00 range)
        # This captures the last trading hour of the day
        hour = dt_et.hour
        weekday = dt_et.weekday()

        # Only close on weekdays during market hours
        if weekday >= 5:  # Weekend
            return False

        # Close at the 3PM bar (bar that represents 3:00-4:00 PM)
        # or 4PM bar if data includes it
        return hour >= 15 and hour <= 16

    def _is_friday(self, dt: datetime) -> bool:
        """Check if Friday in ET timezone."""
        import pytz

        et = pytz.timezone("US/Eastern")
        try:
            if dt.tzinfo is None:
                dt = pytz.utc.localize(dt)
            dt_et = dt.astimezone(et)
            return dt_et.weekday() == 4
        except Exception:
            return dt.weekday() == 4

    def _is_friday_close_window(self, dt: datetime) -> bool:
        """Friday close window (after 3:30 PM ET)."""
        import pytz

        et = pytz.timezone("US/Eastern")
        try:
            if dt.tzinfo is None:
                dt = pytz.utc.localize(dt)
            dt_et = dt.astimezone(et)
        except Exception:
            dt_et = dt

        if dt_et.weekday() != 4:  # Not Friday
            return False
        hour, minute = dt_et.hour, dt_et.minute
        return hour >= 15 and minute >= 30

    def _should_protective_close(
        self, pos: Position, price: float, vix: float, bar_time: datetime
    ) -> tuple[bool, str]:
        """
        Protective close rules for overnight holding.

        Rules:
        1. Loss + High VIX (> 25): Close losing positions in volatile market
        2. Flat Position: Close if < 0.5% movement after 4+ hours
        """
        if pos.is_crypto:
            return False, ""

        pnl_pct = pos.unrealized_pct(price)
        hold_hours = (bar_time - pos.entry_time).total_seconds() / 3600

        # Rule 1: Loss + High VIX
        if pnl_pct < 0 and vix > VIX_ELEVATED:
            return True, f"PROTECTIVE (loss + VIX={vix:.0f})"

        # Rule 2: Flat position after 4+ hours
        if hold_hours >= 4 and abs(pnl_pct) < 0.5:
            return True, f"PROTECTIVE (flat {hold_hours:.0f}h)"

        return False, ""

    def _fetch_data(self) -> bool:
        """Fetch all data upfront."""
        logger.info("Fetching market data...")

        # Fetch VIX
        try:
            vix_ticker = yf.Ticker("^VIX")
            self.vix_data = vix_ticker.history(
                start=self.start_date, end=self.end_date, interval="1d"
            )
        except Exception as e:
            logger.warning(f"Could not fetch VIX: {e}")

        # Fetch symbol data
        for symbol in self.symbols:
            try:
                interval = "4h" if self._is_crypto(symbol) else "1h"
                ticker = yf.Ticker(symbol)
                df = ticker.history(
                    start=self.start_date, end=self.end_date, interval=interval
                )
                if not df.empty and len(df) > 30:
                    self.data_cache[symbol] = df
                    if self.verbose:
                        logger.info(f"  {symbol}: {len(df)} bars")
            except Exception as e:
                logger.warning(f"Error fetching {symbol}: {e}")

        logger.info(f"Loaded {len(self.data_cache)} symbols")
        return len(self.data_cache) > 0

    def _get_vix(self, dt: datetime) -> float:
        """Get VIX value for a given date."""
        try:
            date = dt.date() if hasattr(dt, "date") else dt
            mask = self.vix_data.index.date == date
            if mask.any():
                return float(self.vix_data.loc[mask, "Close"].iloc[0])
        except (IndexError, KeyError):
            pass
        return 20.0  # Default

    def _calculate_kelly_size(self) -> float:
        """
        Calculate Half-Kelly position size multiplier.

        Production CARVER uses this after 20 trades.
        """
        total = self.wins + self.losses
        if total < CARVER_KELLY_MIN_TRADES:
            return 0.5  # Default before enough data

        if self.losses == 0 or self.avg_loss == 0:
            return 0.5

        wr = self.wins / total
        wlr = abs(self.avg_win / self.avg_loss) if self.avg_loss != 0 else 1.0

        # Kelly formula: (p * b - q) / b, where p=win_rate, q=loss_rate, b=win/loss ratio
        kelly = max(
            0, min((wr - (1 - wr) / wlr) * CARVER_KELLY_DEFAULT, CARVER_KELLY_MAX)
        )
        size_mult = kelly / MAX_POSITION_PCT

        return max(0.3, min(size_mult, 1.0))

    def _check_entry(
        self, symbol: str, data: pd.DataFrame, bar_idx: int, vix: float
    ) -> tuple[bool, str, float, float, float, float, float]:
        """
        Check CARVER entry conditions.

        Returns:
            (can_enter, direction, price, stop_loss, target, atr, shares)
        """
        if symbol in self.positions:
            return False, "", 0, 0, 0, 0, 0

        if len(self.positions) >= MAX_POSITIONS:
            return False, "", 0, 0, 0, 0, 0

        lookback = data.iloc[max(0, bar_idx - 50) : bar_idx + 1]
        if len(lookback) < 20:
            return False, "", 0, 0, 0, 0, 0

        try:
            # Generate signal
            signal = self.scorer.generate_signal(lookback, symbol)

            # CARVER entry filter: EXCELLENT/GOOD quality, score > 40
            quality = (
                signal.entry_quality if hasattr(signal, "entry_quality") else "POOR"
            )
            score = signal.score if hasattr(signal, "score") else 0

            if quality not in ["EXCELLENT", "GOOD"]:
                return False, "", 0, 0, 0, 0, 0
            if abs(score) < CARVER_MIN_SCORE:
                return False, "", 0, 0, 0, 0, 0

            direction = "long" if score > 0 else "short"
            regime = self._get_regime(vix)

            # Regime filter
            if direction == "long" and regime == "BEAR":
                return False, "", 0, 0, 0, 0, 0
            if direction == "short" and regime == "BULL":
                return False, "", 0, 0, 0, 0, 0

            # Calculate ATR using correct signature: high, low, close, period
            price = float(lookback["Close"].iloc[-1])
            atr_values = calculate_atr(
                lookback["High"].values,
                lookback["Low"].values,
                lookback["Close"].values,
                14,
            )
            atr_val = (
                float(atr_values[-1])
                if len(atr_values) > 0 and not np.isnan(atr_values[-1])
                else 0
            )

            if atr_val <= 0:
                return False, "", 0, 0, 0, 0, 0

            # Stop loss and target (2x ATR stop, 3x ATR target)
            if direction == "long":
                stop_loss = price - 2 * atr_val
                target = price + 3 * atr_val
            else:
                stop_loss = price + 2 * atr_val
                target = price - 3 * atr_val

            # Position sizing (Half-Kelly)
            kelly_mult = self._calculate_kelly_size()
            if regime == "NEUTRAL":
                kelly_mult *= 0.7

            position_pct = min(CARVER_MAX_POSITION_PCT, MAX_POSITION_PCT * kelly_mult)
            position_value = self.cash * position_pct
            shares = position_value / price

            return True, direction, price, stop_loss, target, atr_val, shares

        except Exception as e:
            if self.verbose:
                logger.debug(f"Entry check error {symbol}: {e}")
            return False, "", 0, 0, 0, 0, 0

    def _check_exit(
        self, pos: Position, price: float, bar_idx: int, atr_val: float, signal=None
    ) -> tuple[bool, str, float]:
        """
        Check CARVER exit conditions.

        Same as production:
        - Stop loss
        - Target
        - Breakeven move at +0.75%
        - Tiered trailing (tightens at +1.5% and +3%)
        - Signal-aware trailing (max 2 resets)
        """
        pnl_pct = pos.unrealized_pct(price)
        trail_mult = self._get_trail_mult(pos.symbol)

        # Update high/low tracking
        if price > pos.highest_price:
            pos.highest_price = price
        if price < pos.lowest_price or pos.lowest_price == 0:
            pos.lowest_price = price

        # Breakeven move
        if not pos.at_breakeven and pnl_pct >= BREAKEVEN_PCT * 100:
            pos.at_breakeven = True
            pos.trailing_stop = pos.entry_price

        # Tiered trailing (production logic)
        if pos.at_breakeven and TIERED_ENABLED:
            if pnl_pct >= TIERED_TIER2_PROFIT_PCT:
                mult = TIERED_TIER2_MULTIPLIER
            elif pnl_pct >= TIERED_TIER1_PROFIT_PCT:
                mult = TIERED_TIER1_MULTIPLIER
            else:
                mult = trail_mult

            trail_dist = atr_val * mult
            if pos.direction == "long":
                new_stop = price - trail_dist
                pos.trailing_stop = max(pos.trailing_stop, new_stop)
            else:
                new_stop = price + trail_dist
                if pos.trailing_stop == 0:
                    pos.trailing_stop = new_stop
                else:
                    pos.trailing_stop = min(pos.trailing_stop, new_stop)

        # Stop loss check
        if pos.direction == "long":
            if price <= pos.stop_loss:
                return True, "STOP_LOSS", pos.stop_loss

            # Trailing stop (signal-aware)
            if pos.at_breakeven and price <= pos.trailing_stop:
                # Signal-aware: check if signal still valid for reset
                if (
                    pos.trailing_resets < 2
                    and bar_idx - pos.last_reset_bar >= 6
                    and signal
                    and hasattr(signal, "score")
                    and signal.score >= 20
                ):
                    pos.trailing_resets += 1
                    pos.last_reset_bar = bar_idx
                    pos.trailing_stop = price - (atr_val * trail_mult)
                    return False, "", 0
                return True, "TRAILING_STOP", pos.trailing_stop

            # Target
            if price >= pos.target:
                return True, "TARGET", pos.target

        else:  # Short
            if price >= pos.stop_loss:
                return True, "STOP_LOSS", pos.stop_loss

            if pos.at_breakeven and price >= pos.trailing_stop:
                if (
                    pos.trailing_resets < 2
                    and bar_idx - pos.last_reset_bar >= 6
                    and signal
                    and hasattr(signal, "score")
                    and signal.score <= -20
                ):
                    pos.trailing_resets += 1
                    pos.last_reset_bar = bar_idx
                    pos.trailing_stop = price + (atr_val * trail_mult)
                    return False, "", 0
                return True, "TRAILING_STOP", pos.trailing_stop

            if price <= pos.target:
                return True, "TARGET", pos.target

        return False, "", 0

    def _close_position(
        self,
        symbol: str,
        exit_price: float,
        exit_reason: str,
        bar_idx: int,
        exit_time: datetime,
        next_open_price: float = 0.0,
    ):
        """Close position and record trade."""
        pos = self.positions.pop(symbol)

        pnl = pos.unrealized_pnl(exit_price)
        pnl_pct = pos.unrealized_pct(exit_price)

        # Commission
        commission = self._get_commission(symbol, pos.shares, exit_price)
        pnl -= commission

        # Calculate what P&L would have been if held to next open
        overnight_pnl = 0.0
        if next_open_price > 0 and not pos.is_crypto:
            if pos.direction == "long":
                overnight_pnl = (next_open_price - exit_price) * pos.shares
            else:
                overnight_pnl = (exit_price - next_open_price) * pos.shares

        trade = Trade(
            symbol=symbol,
            direction=pos.direction,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            shares=pos.shares,
            pnl=pnl,
            pnl_pct=pnl_pct,
            exit_reason=exit_reason,
            entry_time=pos.entry_time,
            exit_time=exit_time,
            bars_held=bar_idx - pos.entry_bar,
            is_crypto=pos.is_crypto,
            next_open_price=next_open_price,
            overnight_pnl=overnight_pnl,
        )

        self.trades.append(trade)
        self.cash += pos.shares * exit_price - commission

        # Update Kelly stats
        if pnl > 0:
            self.wins += 1
            self.avg_win = (self.avg_win * (self.wins - 1) + pnl) / self.wins
        else:
            self.losses += 1
            self.avg_loss = (self.avg_loss * (self.losses - 1) + abs(pnl)) / self.losses

        if self.verbose:
            emoji = "🟢" if pnl > 0 else "🔴"
            print(f"  {emoji} {symbol}: {exit_reason} ${pnl:+.2f} ({pnl_pct:+.1f}%)")

    def run(self) -> BacktestResults:
        """Run the backtest."""
        name = "G2 (Overnight Holding)" if self.overnight_holding else "G1 (EOD Close)"

        if self.verbose:
            print(f"\nRunning: {name}")
            print(f"Period: {self.start_date.date()} to {self.end_date.date()}")

        if not self._fetch_data():
            logger.error("No data available")
            return BacktestResults(name=name)

        # Process each bar across all symbols
        # Get all unique timestamps
        all_times = set()
        for df in self.data_cache.values():
            all_times.update(df.index.tolist())
        all_times = sorted(all_times)

        for i, bar_time in enumerate(all_times):
            if i < 20:  # Warmup
                continue

            # Convert to datetime
            if hasattr(bar_time, "to_pydatetime"):
                dt = bar_time.to_pydatetime()
            else:
                dt = bar_time

            vix = self._get_vix(dt)

            # Process each symbol at this time
            for symbol, df in self.data_cache.items():
                if bar_time not in df.index:
                    continue

                bar_idx = df.index.get_loc(bar_time)
                price = float(df.loc[bar_time, "Close"])

                # Calculate ATR using correct signature: high, low, close, period
                df_slice = df.iloc[: bar_idx + 1]
                atr_values = calculate_atr(
                    df_slice["High"].values,
                    df_slice["Low"].values,
                    df_slice["Close"].values,
                    14,
                )
                atr_val = (
                    float(atr_values[-1])
                    if len(atr_values) > 0 and not np.isnan(atr_values[-1])
                    else 0
                )

                is_crypto = self._is_crypto(symbol)

                # Get next day open price for overnight analysis
                next_open = 0.0
                if bar_idx + 1 < len(df):
                    next_open = float(df.iloc[bar_idx + 1]["Open"])

                # Check open positions
                if symbol in self.positions:
                    pos = self.positions[symbol]

                    # Get current signal for signal-aware trailing
                    try:
                        lookback = df.iloc[max(0, bar_idx - 50) : bar_idx + 1]
                        signal = self.scorer.generate_signal(lookback, symbol)
                    except Exception:
                        signal = None

                    # Check EOD close (stocks only)
                    if not is_crypto:
                        if self.overnight_holding:
                            # G2: Protective close + Friday close
                            should_protect, protect_reason = (
                                self._should_protective_close(pos, price, vix, dt)
                            )
                            if should_protect:
                                self._close_position(
                                    symbol,
                                    price,
                                    protect_reason,
                                    bar_idx,
                                    dt,
                                    next_open,
                                )
                                continue

                            if self._is_friday_close_window(dt):
                                self._close_position(
                                    symbol,
                                    price,
                                    "FRIDAY_CLOSE",
                                    bar_idx,
                                    dt,
                                    next_open,
                                )
                                continue
                        else:
                            # G1: EOD close every day
                            if self._is_eod_close_window(dt):
                                self._close_position(
                                    symbol, price, "EOD_CLOSE", bar_idx, dt, next_open
                                )
                                continue

                    # Check normal exits
                    should_exit, reason, exit_price = self._check_exit(
                        pos, price, bar_idx, atr_val, signal
                    )
                    if should_exit:
                        self._close_position(
                            symbol, exit_price, reason, bar_idx, dt, next_open
                        )

                # Check for new entry
                elif len(self.positions) < MAX_POSITIONS:
                    can_enter, direction, entry_price, stop, target, atr, shares = (
                        self._check_entry(symbol, df, bar_idx, vix)
                    )

                    if can_enter:
                        commission = self._get_commission(symbol, shares, entry_price)
                        position_value = shares * entry_price

                        if position_value + commission <= self.cash:
                            pos = Position(
                                symbol=symbol,
                                direction=direction,
                                entry_price=entry_price,
                                entry_bar=bar_idx,
                                entry_time=dt,
                                shares=shares,
                                initial_shares=shares,
                                stop_loss=stop,
                                target=target,
                                atr=atr,
                                is_crypto=is_crypto,
                                highest_price=entry_price,
                                lowest_price=entry_price,
                            )
                            self.positions[symbol] = pos
                            self.cash -= position_value + commission

                            if self.verbose:
                                print(
                                    f"  → ENTRY {symbol} {direction} @ ${entry_price:.2f}"
                                )

            # Track equity
            equity = self.cash
            for sym, pos in self.positions.items():
                if sym in self.data_cache and bar_time in self.data_cache[sym].index:
                    price = float(self.data_cache[sym].loc[bar_time, "Close"])
                    equity += pos.shares * price
            self.equity_curve.append(equity)

        # Close any remaining positions
        for symbol in list(self.positions.keys()):
            df = self.data_cache.get(symbol)
            if df is not None and len(df) > 0:
                price = float(df.iloc[-1]["Close"])
                dt = df.index[-1]
                if hasattr(dt, "to_pydatetime"):
                    dt = dt.to_pydatetime()
                self._close_position(symbol, price, "END_OF_TEST", len(df) - 1, dt)

        return self._calculate_results(name)

    def _calculate_results(self, name: str) -> BacktestResults:
        """Calculate final results."""
        results = BacktestResults(name=name)
        results.trades = self.trades
        results.num_trades = len(self.trades)

        if not self.trades:
            return results

        # Basic stats
        results.total_pnl = sum(t.pnl for t in self.trades)
        results.stock_pnl = sum(t.pnl for t in self.trades if not t.is_crypto)
        results.crypto_pnl = sum(t.pnl for t in self.trades if t.is_crypto)
        results.num_winners = sum(1 for t in self.trades if t.pnl > 0)
        results.win_rate = results.num_winners / results.num_trades * 100

        # EOD exits count
        results.eod_exits = sum(
            1 for t in self.trades if t.exit_reason in ["EOD_CLOSE", "FRIDAY_CLOSE"]
        )

        # Overnight analysis (for EOD exits, what would have happened?)
        for t in self.trades:
            if t.exit_reason == "EOD_CLOSE" and t.overnight_pnl != 0:
                if t.overnight_pnl > 0:
                    results.overnight_gain_total += t.overnight_pnl
                else:
                    results.overnight_loss_total += abs(t.overnight_pnl)

        # R-multiple (risk = distance to stop)
        r_multiples = []
        for t in self.trades:
            risk = abs(t.entry_price - (t.entry_price - 2 * (t.entry_price * 0.02)))
            if risk > 0:
                r_multiples.append(t.pnl / (risk * t.shares))
        results.avg_r_multiple = np.mean(r_multiples) if r_multiples else 0

        # Sharpe ratio
        if len(self.equity_curve) > 1:
            returns = np.diff(self.equity_curve) / self.equity_curve[:-1]
            if len(returns) > 1 and np.std(returns) > 0:
                results.sharpe_ratio = np.mean(returns) / np.std(returns) * np.sqrt(252)

        # Max drawdown
        if self.equity_curve:
            peak = self.equity_curve[0]
            max_dd = 0
            for val in self.equity_curve:
                if val > peak:
                    peak = val
                dd = (peak - val) / peak
                if dd > max_dd:
                    max_dd = dd
            results.max_drawdown = max_dd * 100

        return results


# =============================================================================
# DISPLAY FUNCTIONS
# =============================================================================
def format_results(results: BacktestResults) -> str:
    """Format results for display."""
    lines = []
    lines.append(f"\n{results.name}")
    lines.append("=" * 50)
    lines.append(f"  Trades:           {results.num_trades}")
    lines.append(f"  Winners:          {results.num_winners} ({results.win_rate:.1f}%)")
    lines.append(f"  Total P&L:        ${results.total_pnl:+,.2f}")
    lines.append(f"    Stock P&L:      ${results.stock_pnl:+,.2f}")
    lines.append(f"    Crypto P&L:     ${results.crypto_pnl:+,.2f}")
    lines.append(f"  Avg R-Multiple:   {results.avg_r_multiple:.2f}")
    lines.append(f"  Sharpe Ratio:     {results.sharpe_ratio:.2f}")
    lines.append(f"  Max Drawdown:     {results.max_drawdown:.1f}%")
    lines.append(f"  EOD Exits:        {results.eod_exits}")
    if results.overnight_gain_total > 0 or results.overnight_loss_total > 0:
        lines.append(f"  Overnight Gain:   ${results.overnight_gain_total:+,.2f}")
        lines.append(f"  Overnight Loss:   ${results.overnight_loss_total:+,.2f}")
    return "\n".join(lines)


def compare_results(g1: BacktestResults, g2: BacktestResults) -> str:
    """Compare G1 vs G2 results."""
    lines = []
    lines.append(f"\n{'='*65}")
    lines.append("COMPARISON: EOD Close vs Overnight Holding (CARVER)")
    lines.append(f"{'='*65}")
    lines.append(
        f"{'Metric':<20} | {'G1 (EOD)':<15} | {'G2 (Overnight)':<15} | {'Delta':<10}"
    )
    lines.append("-" * 65)

    # P&L
    delta = g2.total_pnl - g1.total_pnl
    lines.append(
        f"{'Total P&L':<20} | ${g1.total_pnl:>+12,.0f} | ${g2.total_pnl:>+12,.0f} | ${delta:>+8,.0f}"
    )

    # Stock P&L
    delta = g2.stock_pnl - g1.stock_pnl
    lines.append(
        f"{'Stock P&L':<20} | ${g1.stock_pnl:>+12,.0f} | ${g2.stock_pnl:>+12,.0f} | ${delta:>+8,.0f}"
    )

    # Win Rate
    delta = g2.win_rate - g1.win_rate
    lines.append(
        f"{'Win Rate':<20} | {g1.win_rate:>12.1f}% | {g2.win_rate:>12.1f}% | {delta:>+7.1f}%"
    )

    # Trades
    delta = g2.num_trades - g1.num_trades
    lines.append(
        f"{'Num Trades':<20} | {g1.num_trades:>12} | {g2.num_trades:>12} | {delta:>+8}"
    )

    # R-Multiple
    delta = g2.avg_r_multiple - g1.avg_r_multiple
    lines.append(
        f"{'Avg R-Multiple':<20} | {g1.avg_r_multiple:>12.2f} | {g2.avg_r_multiple:>12.2f} | {delta:>+8.2f}"
    )

    # Sharpe
    delta = g2.sharpe_ratio - g1.sharpe_ratio
    lines.append(
        f"{'Sharpe Ratio':<20} | {g1.sharpe_ratio:>12.2f} | {g2.sharpe_ratio:>12.2f} | {delta:>+8.2f}"
    )

    # Max Drawdown
    delta = g2.max_drawdown - g1.max_drawdown
    lines.append(
        f"{'Max Drawdown':<20} | {g1.max_drawdown:>11.1f}% | {g2.max_drawdown:>11.1f}% | {delta:>+7.1f}%"
    )

    # EOD Exits
    delta = g2.eod_exits - g1.eod_exits
    lines.append(
        f"{'EOD/Friday Exits':<20} | {g1.eod_exits:>12} | {g2.eod_exits:>12} | {delta:>+8}"
    )

    lines.append("-" * 65)

    # Overnight analysis
    if g1.overnight_gain_total > 0 or g1.overnight_loss_total > 0:
        net_overnight = g1.overnight_gain_total - g1.overnight_loss_total
        lines.append("\nG1 Overnight Analysis (what G1 missed by closing EOD):")
        lines.append(f"  Potential gains:   ${g1.overnight_gain_total:+,.2f}")
        lines.append(f"  Potential losses:  ${g1.overnight_loss_total:+,.2f}")
        lines.append(f"  Net opportunity:   ${net_overnight:+,.2f}")

    # Winner
    lines.append(f"\n{'='*65}")
    if g2.total_pnl > g1.total_pnl:
        improvement = (
            (g2.total_pnl - g1.total_pnl) / abs(g1.total_pnl) * 100
            if g1.total_pnl != 0
            else 0
        )
        lines.append(
            f"WINNER: G2 (Overnight Holding) by ${g2.total_pnl - g1.total_pnl:+,.2f} (+{improvement:.1f}%)"
        )
    else:
        improvement = (
            (g1.total_pnl - g2.total_pnl) / abs(g2.total_pnl) * 100
            if g2.total_pnl != 0
            else 0
        )
        lines.append(
            f"WINNER: G1 (EOD Close) by ${g1.total_pnl - g2.total_pnl:+,.2f} (+{improvement:.1f}%)"
        )
    lines.append(f"{'='*65}")

    return "\n".join(lines)


# =============================================================================
# MAIN
# =============================================================================
def main():
    parser = argparse.ArgumentParser(
        description="Overnight Holding Strategy Backtest (CARVER)"
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose output")
    parser.add_argument(
        "--months", type=int, default=3, help="Backtest period in months"
    )
    parser.add_argument(
        "--stocks-only", action="store_true", help="Only test stocks (skip crypto)"
    )
    args = parser.parse_args()

    # Set dates
    end_date = datetime.now()
    start_date = end_date - timedelta(days=args.months * 30)

    # Select symbols
    if args.stocks_only:
        symbols = STOCK_SYMBOLS
    else:
        symbols = STOCK_SYMBOLS + CRYPTO_SYMBOLS

    print(f"\n{'='*65}")
    print("TEST G: EOD Close vs Overnight Holding (CARVER Portfolio)")
    print(f"{'='*65}")
    print(f"Period:   {start_date.date()} to {end_date.date()} ({args.months} months)")
    print(
        f"Symbols:  {len(symbols)} ({len(STOCK_SYMBOLS)} stocks, {len(CRYPTO_SYMBOLS)} crypto)"
    )
    print(f"Capital:  ${INITIAL_CAPITAL:,.0f}")
    print("Strategy: CARVER (Half-Kelly, signal-aware trailing, tiered stops)")

    # Run G1: EOD Close (baseline)
    print("\n[G1] EOD Close (close all stocks daily at 3:50 PM)...")
    bt_g1 = CarverBacktester(
        symbols=symbols,
        start_date=start_date,
        end_date=end_date,
        overnight_holding=False,
        verbose=args.verbose,
    )
    results_g1 = bt_g1.run()

    # Run G2: Overnight Holding
    print("\n[G2] Overnight Holding (hold Mon-Thu, Friday close + protective rules)...")
    bt_g2 = CarverBacktester(
        symbols=symbols,
        start_date=start_date,
        end_date=end_date,
        overnight_holding=True,
        verbose=args.verbose,
    )
    results_g2 = bt_g2.run()

    # Display results
    print(format_results(results_g1))
    print(format_results(results_g2))
    print(compare_results(results_g1, results_g2))


if __name__ == "__main__":
    main()
