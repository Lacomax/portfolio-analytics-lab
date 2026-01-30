#!/usr/bin/env python3
"""
Backtest All Portfolios - Intensive Comparison
===============================================
Compares all 5 portfolios with 12 months of data:
- CONSERVATIVE: Defensive filters, no quantum
- HYBRID: CARVER for stocks, SMART for crypto
- SMART: A1-A5 enhancements
- CARVER: ATR sizing + Half-Kelly + Regime
- MAX: CPCV-optimized parameters (differentiated crypto/stock)

MAX uses optimal parameters from CPCV analysis (22 symbols, 10,368 combos):
- Crypto: Trail=1.5x, BE=1.25%, PE=2.0%, Score>=45, R:R=3.0
- Stock: Trail=2.5x, BE=1.25%, PE=1.5%, Score>=50, R:R=2.0

Created: 2026-01-29
"""

import argparse
import json
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Tuple

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import yfinance as yf

# Load all constants from shared_config
from backtests.shared_config import (
    ATR_TRAIL_CRYPTO,
    ATR_TRAIL_LEVERAGED,
    ATR_TRAIL_STOCK,
    BREAKEVEN_PCT,
    CARVER_ATR_RISK_PCT,
    CARVER_KELLY_DEFAULT,
    CARVER_KELLY_MAX,
    CARVER_KELLY_MIN_TRADES,
    CARVER_MAX_POSITION_PCT,
    CARVER_MIN_SCORE,
    COMMISSION_CRYPTO,
    COMMISSION_STOCK,
    COMMISSION_STOCK_MAX_PCT,
    COMMISSION_STOCK_MIN,
    CONSERVATIVE_MIN_SCORE,
    HYBRID_MIN_SCORE,
    INITIAL_CAPITAL,
    LEVERAGED_ETFS,
    MAX_ATR_RISK_PCT,
    MAX_ATR_TRAIL_CRYPTO,
    MAX_ATR_TRAIL_LEVERAGED,
    MAX_ATR_TRAIL_STOCK,
    MAX_BREAKEVEN_CRYPTO_PCT,
    MAX_BREAKEVEN_STOCK_PCT,
    MAX_CRYPTO_HOLD_HOURS,
    MAX_CRYPTO_MIN_SCORE,
    # MAX portfolio params
    MAX_ENABLED,
    MAX_KELLY_DEFAULT,
    MAX_KELLY_ENABLED,
    MAX_KELLY_MAX,
    MAX_KELLY_MIN_TRADES,
    MAX_PARTIAL_EXIT_CRYPTO_PCT,
    MAX_PARTIAL_EXIT_STOCK_PCT,
    MAX_POSITION_PCT,
    MAX_POSITIONS,
    MAX_STOCK_HOLD_HOURS,
    MAX_STOCK_MIN_SCORE,
    MAX_TIERED_CRYPTO_T1_MULT,
    MAX_TIERED_CRYPTO_T1_PCT,
    MAX_TIERED_CRYPTO_T2_MULT,
    MAX_TIERED_CRYPTO_T2_PCT,
    MAX_TIERED_STOCK_T1_MULT,
    MAX_TIERED_STOCK_T1_PCT,
    MAX_TIERED_STOCK_T2_MULT,
    MAX_TIERED_STOCK_T2_PCT,
    SLIPPAGE_PCT_STOCK,
    SMART_MAX_HOLD_HOURS,
    SMART_MIN_PARTIAL_SHARES,
    SMART_MIN_SCORE,
    SMART_PARTIAL_EXIT_PCT,
    SPREAD_PCT_STOCK,
    TIERED_TIER1_MULTIPLIER,
    TIERED_TIER1_PROFIT_PCT,
    TIERED_TIER2_MULTIPLIER,
    TIERED_TIER2_PROFIT_PCT,
)
from src.indicators.core import atr as calculate_atr
from src.indicators.core import sma

# Expanded symbol sets (same as CPCV optimization)
CRYPTO_SYMBOLS = [
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",  # Major
    "AVAX-USD",
    "LINK-USD",
    "ATOM-USD",  # Layer1 + DeFi
    "ADA-USD",
    "NEAR-USD",  # Layer1
]

STOCK_SYMBOLS = [
    # US stocks
    "NVDA",
    "AAPL",
    "MRNA",
    "UPST",
    "QBTS",
    "GE",
    # European stocks
    "BA.L",
    "TEF.MC",
    "RIO.L",
    "RR.L",
    "HSBA.L",
    "SAN.MC",
    "AZN.L",
    "INGA.AS",
]

ALL_PORTFOLIOS = ["CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"]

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
    is_leveraged: bool = False
    trailing_stop: float = 0.0
    at_breakeven: bool = False
    partial_exit_done: bool = False
    atr: float = 0.0
    signal_score: int = 0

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
    gross_pnl: float
    fees: float
    net_pnl: float
    pnl_pct: float
    bars_held: int
    exit_reason: str
    portfolio: str
    is_crypto: bool
    is_leveraged: bool = False


@dataclass
class PortfolioResult:
    name: str
    trades: List[Trade] = field(default_factory=list)
    equity: float = INITIAL_CAPITAL
    daily_equity: List[float] = field(default_factory=list)
    partial_exits: int = 0

    @property
    def total_trades(self) -> int:
        return len(self.trades)

    @property
    def crypto_trades(self) -> List[Trade]:
        return [t for t in self.trades if t.is_crypto]

    @property
    def stock_trades(self) -> List[Trade]:
        return [t for t in self.trades if not t.is_crypto]

    @property
    def gross_pnl(self) -> float:
        return sum(t.gross_pnl for t in self.trades)

    @property
    def total_fees(self) -> float:
        return sum(t.fees for t in self.trades)

    @property
    def net_pnl(self) -> float:
        return sum(t.net_pnl for t in self.trades)

    def win_rate(self, trades: List[Trade] = None) -> float:
        t = trades or self.trades
        if not t:
            return 0.0
        return sum(1 for x in t if x.net_pnl > 0) / len(t) * 100

    def profit_factor(self, trades: List[Trade] = None) -> float:
        t = trades or self.trades
        wins = sum(x.net_pnl for x in t if x.net_pnl > 0)
        losses = abs(sum(x.net_pnl for x in t if x.net_pnl < 0))
        return wins / losses if losses > 0 else float("inf")

    def max_drawdown(self) -> float:
        if not self.daily_equity:
            return 0.0
        peak = self.daily_equity[0]
        max_dd = 0.0
        for eq in self.daily_equity:
            peak = max(peak, eq)
            dd = (peak - eq) / peak * 100
            max_dd = max(max_dd, dd)
        return min(100.0, max_dd)

    def sharpe_ratio(self) -> float:
        if len(self.daily_equity) < 2:
            return 0.0
        returns = []
        for i in range(1, len(self.daily_equity)):
            ret = (self.daily_equity[i] - self.daily_equity[i - 1]) / self.daily_equity[
                i - 1
            ]
            returns.append(ret)
        if not returns:
            return 0.0
        mean_ret = np.mean(returns)
        std_ret = np.std(returns)
        if std_ret == 0:
            return 0.0
        return (mean_ret * 252) / (std_ret * np.sqrt(252))


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================


def is_crypto(symbol: str) -> bool:
    return symbol.endswith("-USD") and not symbol.startswith("USD")


def is_leveraged_etf(symbol: str) -> bool:
    return symbol in LEVERAGED_ETFS


def calculate_commission(
    shares: float, price: float, symbol: str, is_crypto: bool, is_leveraged: bool
) -> float:
    """Calculate commission with realistic IBKR rates."""
    if is_crypto:
        return max(0.50, shares * price * COMMISSION_CRYPTO)
    else:
        base_comm = shares * COMMISSION_STOCK
        base_comm = max(COMMISSION_STOCK_MIN, base_comm)
        max_comm = shares * price * COMMISSION_STOCK_MAX_PCT
        comm = min(base_comm, max_comm)
        spread_cost = shares * price * SPREAD_PCT_STOCK
        slippage_cost = shares * price * SLIPPAGE_PCT_STOCK
        return comm + spread_cost + slippage_cost


def detect_regime(closes: np.ndarray) -> str:
    """Detect market regime from price data."""
    if len(closes) < 50:
        return "SIDEWAYS"
    sma20 = sma(closes, 20)
    sma50 = sma(closes, 50)
    if sma20[-1] > sma50[-1] and closes[-1] > sma20[-1]:
        return "BULL"
    elif sma20[-1] < sma50[-1] and closes[-1] < sma20[-1]:
        return "BEAR"
    return "SIDEWAYS"


def calculate_kelly(
    trades: List[Trade], min_trades: int, default: float, max_frac: float
) -> float:
    """Calculate Half-Kelly fraction from trade history."""
    if len(trades) < min_trades:
        return default
    wins = [t for t in trades if t.net_pnl > 0]
    losses = [t for t in trades if t.net_pnl < 0]
    if not wins or not losses:
        return default
    win_rate = len(wins) / len(trades)
    avg_win = sum(t.net_pnl for t in wins) / len(wins)
    avg_loss = abs(sum(t.net_pnl for t in losses) / len(losses))
    if avg_loss == 0:
        return default
    win_loss_ratio = avg_win / avg_loss
    kelly = win_rate - (1 - win_rate) / win_loss_ratio
    half_kelly = kelly / 2
    return max(0, min(max_frac, half_kelly))


def get_position_size(
    equity: float,
    price: float,
    atr: float,
    portfolio: str,
    trades: List[Trade],
    is_crypto: bool,
) -> float:
    """Calculate position size based on portfolio strategy."""
    if portfolio == "MAX":
        # MAX uses CARVER-style sizing with Kelly
        if MAX_KELLY_ENABLED:
            kelly_frac = calculate_kelly(
                trades, MAX_KELLY_MIN_TRADES, MAX_KELLY_DEFAULT, MAX_KELLY_MAX
            )
        else:
            kelly_frac = MAX_KELLY_DEFAULT
        atr_based_shares = (equity * MAX_ATR_RISK_PCT) / atr if atr > 0 else 0
        kelly_based_shares = (equity * kelly_frac) / price
        shares = min(atr_based_shares, kelly_based_shares)
        max_shares = (equity * MAX_POSITION_PCT) / price
        return min(shares, max_shares)
    elif portfolio == "CARVER":
        kelly_frac = calculate_kelly(
            trades, CARVER_KELLY_MIN_TRADES, CARVER_KELLY_DEFAULT, CARVER_KELLY_MAX
        )
        atr_based_shares = (equity * CARVER_ATR_RISK_PCT) / atr if atr > 0 else 0
        kelly_based_shares = (equity * kelly_frac) / price
        shares = min(atr_based_shares, kelly_based_shares)
        max_shares = (equity * CARVER_MAX_POSITION_PCT) / price
        return min(shares, max_shares)
    else:
        # Standard position sizing for CON, HYBRID, SMART
        position_value = equity * MAX_POSITION_PCT
        return position_value / price


def get_trail_multiplier(portfolio: str, is_crypto: bool, is_leveraged: bool) -> float:
    """Get ATR trail multiplier for portfolio and asset type."""
    if portfolio == "MAX":
        if is_leveraged:
            return MAX_ATR_TRAIL_LEVERAGED
        elif is_crypto:
            return MAX_ATR_TRAIL_CRYPTO
        else:
            return MAX_ATR_TRAIL_STOCK
    else:
        if is_leveraged:
            return ATR_TRAIL_LEVERAGED
        elif is_crypto:
            return ATR_TRAIL_CRYPTO
        else:
            return ATR_TRAIL_STOCK


def get_breakeven_pct(portfolio: str, is_crypto: bool) -> float:
    """Get breakeven trigger percentage for portfolio and asset type."""
    if portfolio == "MAX":
        return MAX_BREAKEVEN_CRYPTO_PCT if is_crypto else MAX_BREAKEVEN_STOCK_PCT
    else:
        return BREAKEVEN_PCT


def get_partial_exit_pct(portfolio: str, is_crypto: bool) -> float:
    """Get partial exit trigger percentage for portfolio and asset type."""
    if portfolio == "MAX":
        return MAX_PARTIAL_EXIT_CRYPTO_PCT if is_crypto else MAX_PARTIAL_EXIT_STOCK_PCT
    else:
        return SMART_PARTIAL_EXIT_PCT


def get_tiered_thresholds(
    portfolio: str, is_crypto: bool
) -> Tuple[float, float, float, float]:
    """Get tiered trailing thresholds (t1_pct, t1_mult, t2_pct, t2_mult)."""
    if portfolio == "MAX":
        if is_crypto:
            return (
                MAX_TIERED_CRYPTO_T1_PCT,
                MAX_TIERED_CRYPTO_T1_MULT,
                MAX_TIERED_CRYPTO_T2_PCT,
                MAX_TIERED_CRYPTO_T2_MULT,
            )
        else:
            return (
                MAX_TIERED_STOCK_T1_PCT,
                MAX_TIERED_STOCK_T1_MULT,
                MAX_TIERED_STOCK_T2_PCT,
                MAX_TIERED_STOCK_T2_MULT,
            )
    else:
        return (
            TIERED_TIER1_PROFIT_PCT,
            TIERED_TIER1_MULTIPLIER,
            TIERED_TIER2_PROFIT_PCT,
            TIERED_TIER2_MULTIPLIER,
        )


def passes_entry_filter(
    signal: dict, portfolio: str, is_crypto: bool, regime: str
) -> bool:
    """Check if signal passes portfolio entry filters."""
    score = abs(signal["score"])
    quality = signal["quality"]
    rr_ratio = signal.get("rr_ratio", 1.0)
    direction = signal.get("direction", "long")

    # CRITICAL: Stocks are LONG-only (CPCV fix - shorts on stocks that went UP caused losses)
    if not is_crypto and direction == "short":
        return False

    if quality not in ["EXCELLENT", "GOOD"]:
        return False

    if portfolio == "MAX":
        if is_crypto:
            if score < MAX_CRYPTO_MIN_SCORE:
                return False
            # Relaxed R:R for crypto (CPCV used 1.5)
            if rr_ratio < 1.5:
                return False
        else:
            if score < MAX_STOCK_MIN_SCORE:
                return False
            # Relaxed R:R for stocks (CPCV used 1.5)
            if rr_ratio < 1.5:
                return False
    elif portfolio == "CONSERVATIVE":
        if score < CONSERVATIVE_MIN_SCORE:
            return False
    elif portfolio == "HYBRID":
        if score < HYBRID_MIN_SCORE:
            return False
    elif portfolio == "SMART":
        if score < SMART_MIN_SCORE:
            return False
    elif portfolio == "CARVER":
        if score < CARVER_MIN_SCORE:
            return False
        # CARVER checks regime
        if regime == "BEAR" and direction == "long":
            return False

    return True


def get_max_hold_bars(portfolio: str, is_crypto: bool) -> int:
    """Get max hold bars for time-based exit."""
    if portfolio == "MAX":
        return MAX_CRYPTO_HOLD_HOURS if is_crypto else MAX_STOCK_HOLD_HOURS
    elif portfolio in ["SMART", "HYBRID"]:
        return SMART_MAX_HOLD_HOURS
    else:
        return 999  # No time exit for CON/CARVER


# =============================================================================
# BACKTEST ENGINE
# =============================================================================


def fetch_data(symbols: List[str], months: int = 12) -> Dict[str, pd.DataFrame]:
    """Fetch OHLCV data for all symbols."""
    print(f"\nFetching data for {len(symbols)} symbols ({months} months)...")
    end_date = datetime.now()
    start_date = end_date - timedelta(days=months * 30)

    data = {}
    for symbol in symbols:
        try:
            # Use 1h for stocks, 4h for crypto (simulate via 4h resample)
            interval = "1h" if not is_crypto(symbol) else "1h"
            df = yf.download(
                symbol,
                start=start_date,
                end=end_date,
                interval=interval,
                progress=False,
            )
            if df.empty or len(df) < 100:
                print(f"  ⚠ {symbol}: Insufficient data ({len(df)} bars)")
                continue

            # Flatten MultiIndex if present
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = [col[0] for col in df.columns]

            # For crypto, resample to 4h
            if is_crypto(symbol):
                df = (
                    df.resample("4h")
                    .agg(
                        {
                            "Open": "first",
                            "High": "max",
                            "Low": "min",
                            "Close": "last",
                            "Volume": "sum",
                        }
                    )
                    .dropna()
                )

            df["ATR"] = calculate_atr(
                df["High"].values, df["Low"].values, df["Close"].values, 14
            )
            data[symbol] = df
            print(f"  OK {symbol}: {len(df)} bars")
        except Exception as e:
            print(f"  FAIL {symbol}: {e}")

    return data


def calculate_rsi(closes: np.ndarray, period: int = 14) -> np.ndarray:
    """Calculate RSI indicator."""
    deltas = np.diff(closes)
    gains = np.where(deltas > 0, deltas, 0)
    losses = np.where(deltas < 0, -deltas, 0)

    rsi = np.full(len(closes), np.nan)
    if len(closes) < period + 1:
        return rsi

    avg_gain = np.mean(gains[:period])
    avg_loss = np.mean(losses[:period])

    for i in range(period, len(closes) - 1):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

        if avg_loss == 0:
            rsi[i + 1] = 100
        else:
            rs = avg_gain / avg_loss
            rsi[i + 1] = 100 - (100 / (1 + rs))

    return rsi


def generate_signals(data: Dict[str, pd.DataFrame]) -> Dict[str, List[dict]]:
    """Generate signals using technical indicators (simplified for reliability)."""
    print("\nGenerating signals...")
    signals = {}

    for symbol, df in data.items():
        symbol_signals = []
        closes = df["Close"].values
        highs = df["High"].values
        lows = df["Low"].values
        volumes = df["Volume"].values
        atrs = df["ATR"].values

        # Calculate indicators
        sma20 = sma(closes, 20)
        sma50 = sma(closes, 50)
        rsi = calculate_rsi(closes, 14)

        for i in range(50, len(df)):
            if np.isnan(sma20[i]) or np.isnan(sma50[i]) or np.isnan(rsi[i]):
                continue

            atr = atrs[i] if not np.isnan(atrs[i]) else closes[i] * 0.02

            # Signal scoring based on technical indicators
            score = 0

            # Trend component (SMA alignment)
            if closes[i] > sma20[i] > sma50[i]:
                score += 30  # Strong uptrend
            elif closes[i] > sma20[i]:
                score += 15  # Weak uptrend
            elif closes[i] < sma20[i] < sma50[i]:
                score -= 30  # Strong downtrend
            elif closes[i] < sma20[i]:
                score -= 15  # Weak downtrend

            # Momentum component (RSI)
            if 40 < rsi[i] < 70:
                if closes[i] > sma20[i]:
                    score += 20  # Healthy momentum in uptrend
                else:
                    score -= 10
            elif rsi[i] >= 70:
                score -= 15  # Overbought
            elif rsi[i] <= 30:
                score += 15  # Oversold bounce potential

            # Volatility component (ATR relative)
            atr_pct = atr / closes[i] * 100
            if atr_pct < 3:
                score += 10  # Low volatility = safer entry
            elif atr_pct > 8:
                score -= 10  # High volatility penalty

            # Volume component
            avg_vol = np.mean(volumes[max(0, i - 20) : i]) if i > 20 else volumes[i]
            if volumes[i] > avg_vol * 1.3 and closes[i] > closes[i - 1]:
                score += 10  # Volume confirmation

            # Skip weak signals
            if abs(score) < 30:
                continue

            direction = "long" if score > 0 else "short"

            # Calculate stop/target - use variable R:R based on score strength
            # Higher scores get wider targets (R:R up to 4.0)
            abs_score = abs(score)
            if abs_score >= 60:
                target_mult = 4.0  # Strong signal -> wide target
            elif abs_score >= 45:
                target_mult = 3.0  # Medium signal -> standard target
            else:
                target_mult = 2.5  # Weak signal -> conservative target

            stop_mult = 2.0  # Fixed stop at 2x ATR

            stop_loss = (
                closes[i] - (stop_mult * atr)
                if direction == "long"
                else closes[i] + (stop_mult * atr)
            )
            target = (
                closes[i] + (target_mult * atr)
                if direction == "long"
                else closes[i] - (target_mult * atr)
            )

            rr_ratio = target_mult / stop_mult  # Now varies: 1.25 to 2.0

            # Determine quality
            abs_score = abs(score)
            if abs_score >= 60:
                quality = "EXCELLENT"
            elif abs_score >= 40:
                quality = "GOOD"
            elif abs_score >= 20:
                quality = "FAIR"
            else:
                quality = "POOR"

            symbol_signals.append(
                {
                    "bar": i,
                    "price": closes[i],
                    "score": score,
                    "quality": quality,
                    "direction": direction,
                    "stop_loss": stop_loss,
                    "target": target,
                    "atr": atr,
                    "rr_ratio": rr_ratio,
                }
            )

        signals[symbol] = symbol_signals
        print(f"  {symbol}: {len(symbol_signals)} signals")

    return signals


def run_backtest(
    data: Dict[str, pd.DataFrame], signals: Dict[str, List[dict]]
) -> Dict[str, PortfolioResult]:
    """Run backtest for all portfolios."""
    print("\nRunning backtest for all portfolios...")
    results = {p: PortfolioResult(name=p) for p in ALL_PORTFOLIOS}
    positions = {p: {} for p in ALL_PORTFOLIOS}  # symbol -> Position

    # Get all bars chronologically
    all_bars = []
    for symbol, df in data.items():
        for i in range(len(df)):
            all_bars.append((df.index[i], symbol, i))
    all_bars.sort(key=lambda x: x[0])

    # Build signal lookup
    signal_lookup = {}
    for symbol, sig_list in signals.items():
        for sig in sig_list:
            key = (symbol, sig["bar"])
            signal_lookup[key] = sig

    # Process each bar
    prev_date = None
    for timestamp, symbol, bar_idx in all_bars:
        df = data[symbol]
        if bar_idx >= len(df):
            continue

        current_price = df["Close"].iloc[bar_idx]
        high = df["High"].iloc[bar_idx]
        low = df["Low"].iloc[bar_idx]
        atr = (
            df["ATR"].iloc[bar_idx]
            if not np.isnan(df["ATR"].iloc[bar_idx])
            else current_price * 0.02
        )

        is_crypto_sym = is_crypto(symbol)
        is_lev = is_leveraged_etf(symbol)
        regime = detect_regime(df["Close"].iloc[: bar_idx + 1].values)

        # Track daily equity
        current_date = timestamp.date() if hasattr(timestamp, "date") else timestamp
        if prev_date is None or current_date != prev_date:
            for portfolio in ALL_PORTFOLIOS:
                open_pnl = sum(
                    pos.shares * (current_price - pos.entry_price)
                    if pos.direction == "long"
                    else pos.shares * (pos.entry_price - current_price)
                    for pos in positions[portfolio].values()
                )
                results[portfolio].daily_equity.append(
                    results[portfolio].equity + open_pnl
                )
            prev_date = current_date

        for portfolio in ALL_PORTFOLIOS:
            # Skip if disabled
            if portfolio == "MAX" and not MAX_ENABLED:
                continue

            # Update existing position
            if symbol in positions[portfolio]:
                pos = positions[portfolio][symbol]
                bars_held = bar_idx - pos.entry_bar

                # Check time exit
                max_hold = get_max_hold_bars(portfolio, is_crypto_sym)
                if bars_held >= max_hold:
                    exit_trade(
                        results[portfolio],
                        positions[portfolio],
                        symbol,
                        current_price,
                        bar_idx,
                        "TIME_EXIT",
                    )
                    continue

                # Calculate unrealized P&L
                unreal_pct = pos.unrealized_pct(current_price)

                # Get portfolio-specific thresholds
                be_pct = get_breakeven_pct(portfolio, is_crypto_sym)
                pe_pct = get_partial_exit_pct(portfolio, is_crypto_sym)
                trail_mult = get_trail_multiplier(portfolio, is_crypto_sym, is_lev)
                t1_pct, t1_mult, t2_pct, t2_mult = get_tiered_thresholds(
                    portfolio, is_crypto_sym
                )

                # Update trailing stop
                if pos.direction == "long":
                    new_trail = current_price - (trail_mult * atr)
                    # Tiered trailing
                    if unreal_pct >= t2_pct:
                        new_trail = current_price - (t2_mult * atr)
                    elif unreal_pct >= t1_pct:
                        new_trail = current_price - (t1_mult * atr)
                    pos.trailing_stop = max(pos.trailing_stop, new_trail)
                else:
                    new_trail = current_price + (trail_mult * atr)
                    if unreal_pct >= t2_pct:
                        new_trail = current_price + (t2_mult * atr)
                    elif unreal_pct >= t1_pct:
                        new_trail = current_price + (t1_mult * atr)
                    pos.trailing_stop = (
                        min(pos.trailing_stop, new_trail)
                        if pos.trailing_stop > 0
                        else new_trail
                    )

                # Breakeven
                if not pos.at_breakeven and unreal_pct >= (be_pct * 100):
                    pos.at_breakeven = True
                    if pos.direction == "long":
                        pos.stop_loss = pos.entry_price
                    else:
                        pos.stop_loss = pos.entry_price

                # Partial exit (SMART, HYBRID, MAX)
                if (
                    portfolio in ["SMART", "HYBRID", "MAX"]
                    and not pos.partial_exit_done
                ):
                    if unreal_pct >= (pe_pct * 100):
                        # Exit 50%
                        exit_shares = pos.shares * 0.5
                        if exit_shares >= SMART_MIN_PARTIAL_SHARES:
                            partial_pnl = (
                                exit_shares * (current_price - pos.entry_price)
                                if pos.direction == "long"
                                else exit_shares * (pos.entry_price - current_price)
                            )
                            fees = calculate_commission(
                                exit_shares,
                                current_price,
                                symbol,
                                is_crypto_sym,
                                is_lev,
                            )
                            results[portfolio].equity += partial_pnl - fees
                            results[portfolio].partial_exits += 1
                            pos.shares -= exit_shares
                            pos.partial_exit_done = True

                # Check exits
                exit_reason = None
                exit_price = current_price

                if pos.direction == "long":
                    if low <= pos.stop_loss:
                        exit_reason = "STOP_LOSS"
                        exit_price = pos.stop_loss
                    elif low <= pos.trailing_stop:
                        exit_reason = "TRAILING_STOP"
                        exit_price = pos.trailing_stop
                    elif high >= pos.target:
                        exit_reason = "TARGET"
                        exit_price = pos.target
                else:
                    if high >= pos.stop_loss:
                        exit_reason = "STOP_LOSS"
                        exit_price = pos.stop_loss
                    elif high >= pos.trailing_stop and pos.trailing_stop > 0:
                        exit_reason = "TRAILING_STOP"
                        exit_price = pos.trailing_stop
                    elif low <= pos.target:
                        exit_reason = "TARGET"
                        exit_price = pos.target

                if exit_reason:
                    exit_trade(
                        results[portfolio],
                        positions[portfolio],
                        symbol,
                        exit_price,
                        bar_idx,
                        exit_reason,
                    )

            # Check for new entry
            else:
                if len(positions[portfolio]) >= MAX_POSITIONS:
                    continue

                signal = signal_lookup.get((symbol, bar_idx))
                if not signal:
                    continue

                # Only LONG for stocks (CPCV fix)
                if not is_crypto_sym and signal["direction"] == "short":
                    continue

                if not passes_entry_filter(signal, portfolio, is_crypto_sym, regime):
                    continue

                # Position sizing
                shares = get_position_size(
                    results[portfolio].equity,
                    current_price,
                    atr,
                    portfolio,
                    results[portfolio].trades,
                    is_crypto_sym,
                )

                if shares <= 0 or shares * current_price < 100:
                    continue

                # Entry commission
                entry_fee = calculate_commission(
                    shares, current_price, symbol, is_crypto_sym, is_lev
                )
                results[portfolio].equity -= entry_fee

                # Create position
                trail_mult = get_trail_multiplier(portfolio, is_crypto_sym, is_lev)
                if signal["direction"] == "long":
                    trailing_stop = current_price - (trail_mult * atr)
                else:
                    trailing_stop = current_price + (trail_mult * atr)

                positions[portfolio][symbol] = Position(
                    symbol=symbol,
                    direction=signal["direction"],
                    entry_price=current_price,
                    entry_bar=bar_idx,
                    shares=shares,
                    initial_shares=shares,
                    stop_loss=signal["stop_loss"],
                    target=signal["target"],
                    portfolio=portfolio,
                    is_crypto=is_crypto_sym,
                    is_leveraged=is_lev,
                    trailing_stop=trailing_stop,
                    atr=atr,
                    signal_score=abs(signal["score"]),
                )

    # Close remaining positions
    for portfolio in ALL_PORTFOLIOS:
        for symbol in list(positions[portfolio].keys()):
            df = data[symbol]
            final_price = df["Close"].iloc[-1]
            exit_trade(
                results[portfolio],
                positions[portfolio],
                symbol,
                final_price,
                len(df) - 1,
                "END_OF_TEST",
            )

    return results


def exit_trade(
    result: PortfolioResult,
    positions: dict,
    symbol: str,
    exit_price: float,
    bar_idx: int,
    reason: str,
):
    """Execute trade exit and record."""
    if symbol not in positions:
        return

    pos = positions[symbol]
    bars_held = bar_idx - pos.entry_bar

    # Calculate P&L
    if pos.direction == "long":
        gross_pnl = pos.shares * (exit_price - pos.entry_price)
    else:
        gross_pnl = pos.shares * (pos.entry_price - exit_price)

    fees = calculate_commission(
        pos.shares, exit_price, symbol, pos.is_crypto, pos.is_leveraged
    )
    net_pnl = gross_pnl - fees
    pnl_pct = net_pnl / (pos.shares * pos.entry_price) * 100

    # Record trade
    trade = Trade(
        symbol=symbol,
        direction=pos.direction,
        entry_price=pos.entry_price,
        exit_price=exit_price,
        shares=pos.shares,
        gross_pnl=gross_pnl,
        fees=fees,
        net_pnl=net_pnl,
        pnl_pct=pnl_pct,
        bars_held=bars_held,
        exit_reason=reason,
        portfolio=pos.portfolio,
        is_crypto=pos.is_crypto,
        is_leveraged=pos.is_leveraged,
    )
    result.trades.append(trade)
    result.equity += net_pnl

    del positions[symbol]


def print_results(results: Dict[str, PortfolioResult]):
    """Print comprehensive results comparison."""
    print("\n" + "=" * 100)
    print("BACKTEST RESULTS - ALL PORTFOLIOS COMPARISON")
    print("=" * 100)

    # Summary table
    print(
        f"\n{'Portfolio':<12} {'Trades':>8} {'Net P&L':>12} {'WR':>8} {'PF':>8} {'Sharpe':>8} {'MaxDD':>8} {'Fees':>10}"
    )
    print("-" * 100)

    best_pnl = -float("inf")
    best_portfolio = None

    for name, res in results.items():
        if res.total_trades == 0:
            print(
                f"{name:<12} {'N/A':>8} {'N/A':>12} {'N/A':>8} {'N/A':>8} {'N/A':>8} {'N/A':>8} {'N/A':>10}"
            )
            continue

        net = res.net_pnl
        wr = res.win_rate()
        pf = res.profit_factor()
        sharpe = res.sharpe_ratio()
        maxdd = res.max_drawdown()
        fees = res.total_fees

        if net > best_pnl:
            best_pnl = net
            best_portfolio = name

        print(
            f"{name:<12} {res.total_trades:>8} ${net:>10,.2f} {wr:>7.1f}% {pf:>7.2f} {sharpe:>7.2f} {maxdd:>7.2f}% ${fees:>9,.2f}"
        )

    print("-" * 100)
    if best_portfolio:
        print(f"** Best Portfolio: {best_portfolio} (Net P&L: ${best_pnl:,.2f})")
    else:
        print("** No trades executed")

    # Detailed breakdown by asset class
    print("\n" + "=" * 100)
    print("BREAKDOWN BY ASSET CLASS")
    print("=" * 100)

    for name, res in results.items():
        if res.total_trades == 0:
            continue

        crypto_t = res.crypto_trades
        stock_t = res.stock_trades

        print(f"\n{name}:")
        print(
            f"  Crypto: {len(crypto_t):>3} trades | Net: ${sum(t.net_pnl for t in crypto_t):>8,.2f} | WR: {res.win_rate(crypto_t):>5.1f}% | PF: {res.profit_factor(crypto_t):>5.2f}"
        )
        print(
            f"  Stock:  {len(stock_t):>3} trades | Net: ${sum(t.net_pnl for t in stock_t):>8,.2f} | WR: {res.win_rate(stock_t):>5.1f}% | PF: {res.profit_factor(stock_t):>5.2f}"
        )

    # MAX vs others comparison
    if "MAX" in results and results["MAX"].total_trades > 0:
        print("\n" + "=" * 100)
        print("MAX PORTFOLIO vs OTHERS (CPCV Optimized)")
        print("=" * 100)
        max_pnl = results["MAX"].net_pnl

        for name, res in results.items():
            if name == "MAX" or res.total_trades == 0:
                continue
            diff = max_pnl - res.net_pnl
            pct_diff = (diff / abs(res.net_pnl) * 100) if res.net_pnl != 0 else 0
            arrow = "+" if diff > 0 else "-"
            print(
                f"  MAX vs {name:<12}: {arrow} ${abs(diff):>8,.2f} ({pct_diff:>+6.1f}%)"
            )


def main():
    parser = argparse.ArgumentParser(description="Backtest all portfolios comparison")
    parser.add_argument(
        "--months", type=int, default=12, help="Months of data (default: 12)"
    )
    parser.add_argument(
        "--quick", action="store_true", help="Quick mode (3 months, fewer symbols)"
    )
    args = parser.parse_args()

    if args.quick:
        print("QUICK MODE: 3 months, reduced symbols")
        months = 3
        symbols = CRYPTO_SYMBOLS[:4] + STOCK_SYMBOLS[:6]
    else:
        months = args.months
        symbols = CRYPTO_SYMBOLS + STOCK_SYMBOLS

    print(f"\n{'='*60}")
    print(f"INTENSIVE BACKTEST: {len(symbols)} symbols, {months} months")
    print(f"Portfolios: {', '.join(ALL_PORTFOLIOS)}")
    print(f"{'='*60}")

    # Fetch data
    data = fetch_data(symbols, months)
    if not data:
        print("ERROR: No data fetched!")
        return

    # Generate signals
    signals = generate_signals(data)
    total_signals = sum(len(s) for s in signals.values())
    print(f"\nTotal signals generated: {total_signals}")

    # Run backtest
    results = run_backtest(data, signals)

    # Print results
    print_results(results)

    # Save results
    output_path = Path(__file__).parent / "all_portfolios_results.json"
    output_data = {
        "timestamp": datetime.now().isoformat(),
        "months": months,
        "symbols": symbols,
        "results": {
            name: {
                "total_trades": res.total_trades,
                "net_pnl": res.net_pnl,
                "gross_pnl": res.gross_pnl,
                "total_fees": res.total_fees,
                "win_rate": res.win_rate(),
                "profit_factor": res.profit_factor(),
                "sharpe_ratio": res.sharpe_ratio(),
                "max_drawdown": res.max_drawdown(),
                "crypto_trades": len(res.crypto_trades),
                "stock_trades": len(res.stock_trades),
            }
            for name, res in results.items()
        },
    }
    with open(output_path, "w") as f:
        json.dump(output_data, f, indent=2)
    print(f"\nResults saved to: {output_path}")


if __name__ == "__main__":
    main()
