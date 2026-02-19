#!/usr/bin/env python3
"""
MAX Portfolio Backtest - Combining Best Elements from 4 Portfolios
===================================================================

MAX Portfolio Design Philosophy:
--------------------------------
Combines the best-performing elements from each portfolio based on analysis:

ENTRY RULES:
- From SMART: Momentum confirmation (A2) - validates entry timing
- From SMART: Volume filter (A3) - confirms institutional interest
- From CONSERVATIVE: Regime + sector filters - defensive gate-keeping
- From CARVER: ATR-based stop placement (tighter 1.5x ATR) - risk control

EXIT RULES:
- From SMART: Partial exit at +2.5% (A1) - lock in early profits
- From SMART: Time-based exit 48h (A4) - prevent stale positions
- From CARVER: Tiered trailing stops - protect gains dynamically
- From HYBRID: Signal-aware V2 - avoid whipsaw exits

POSITION SIZING:
- From CARVER: ATR volatility targeting - size by volatility
- From CARVER: Half-Kelly criterion - data-driven sizing
- From CARVER: Regime transition multipliers - reduce in late cycles
- From SMART: Score-based sizing (A5) - larger on better signals

REGIONAL ALLOCATION:
- Priority: International > Crypto (tier 1) > US Stocks (filtered)
- Crypto: Max 2 positions, 24h time exit, BTC/ETH first
- US Stocks: Stricter filters (score >= 50, ER >= 0.20)

Implementation Options Tested:
A) Consensus: Enter only when 3+ portfolios agree
B) Best-of: Use best rules per asset class (THIS FILE)
C) Ensemble: Average scores across portfolios
D) Adaptive: Switch rules based on regime

This backtest implements Option B (Best-of).
"""

import argparse
import logging
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timedelta

warnings.filterwarnings("ignore")

logger = logging.getLogger(__name__)

import numpy as np
import pandas as pd
import yfinance as yf

# Load shared config
from backtests.shared_config import (
    ATR_TRAIL_CRYPTO,
    ATR_TRAIL_STOCK,
    BREAKEVEN_PCT,
    CARVER_ATR_MULTIPLIER,
    CARVER_ATR_RISK_PCT,
    CARVER_KELLY_MAX,
    CARVER_KELLY_MIN_TRADES,
    CARVER_MAX_POSITION_PCT,
    COMMISSION_CRYPTO,
    COMMISSION_STOCK,
    INITIAL_CAPITAL,
    MAX_POSITION_PCT,
    MAX_POSITIONS,
    QUANTUM_SYMBOLS,
    SMART_PARTIAL_EXIT_PCT,
    SMART_SCORE_EXCELLENT,
    SMART_SCORE_GOOD,
    SMART_VOLUME_MULTIPLIER,
    TIERED_ENABLED,
    TIERED_TIER1_MULTIPLIER,
    TIERED_TIER1_PROFIT_PCT,
    TIERED_TIER2_MULTIPLIER,
    TIERED_TIER2_PROFIT_PCT,
)
from backtests.shared_config import (
    CARVER_KELLY_DEFAULT as CARVER_KELLY_FRACTION,
)
from backtests.shared_config import (
    SMART_MAX_HOLD_HOURS as SMART_MAX_HOLD_BARS,
)
from src.indicators.core import atr as calculate_atr
from src.indicators.core import sma
from src.signals.unified_scorer import UnifiedSignalScorer

# Symbol lists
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
STOCK_SYMBOLS = ["NVDA", "AMD", "AAPL", "MSFT", "GOOGL", "AMZN", "META", "TSLA", "COIN"]

# MAX-specific settings (combining best from each)
MAX_CRYPTO_POSITIONS = 2
MAX_CRYPTO_HOLD_HOURS = 24  # From crypto analysis
MAX_US_STOCK_POSITIONS = 2  # Limited due to poor performance
US_STOCK_MIN_SCORE = 50  # Stricter for US
US_STOCK_MIN_ER = 0.20  # Stricter efficiency ratio

# MAX_AGGRESSIVE: Slightly relaxed for more returns
MAX_AGG_CRYPTO_POSITIONS = 3
MAX_AGG_US_STOCK_MIN_SCORE = 45  # Slightly relaxed
MAX_AGG_POSITION_MULTIPLIER = 1.15  # 15% larger positions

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
    entry_volume_ratio: float = 1.0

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
    portfolio: str
    is_crypto: bool


@dataclass
class PortfolioResult:
    name: str
    trades: list[Trade] = field(default_factory=list)
    equity: float = INITIAL_CAPITAL
    partial_exits: int = 0
    trailing_resets: int = 0

    @property
    def crypto_trades(self) -> list[Trade]:
        return [t for t in self.trades if t.is_crypto]

    @property
    def stock_trades(self) -> list[Trade]:
        return [t for t in self.trades if not t.is_crypto]

    @property
    def total_pnl(self) -> float:
        return sum(t.pnl for t in self.trades)

    @property
    def crypto_pnl(self) -> float:
        return sum(t.pnl for t in self.crypto_trades)

    @property
    def stock_pnl(self) -> float:
        return sum(t.pnl for t in self.stock_trades)

    def win_rate(self, trades: list[Trade] = None) -> float:
        t = trades or self.trades
        if not t:
            return 0.0
        return sum(1 for x in t if x.pnl > 0) / len(t) * 100

    def profit_factor(self, trades: list[Trade] = None) -> float:
        t = trades or self.trades
        wins = sum(x.pnl for x in t if x.pnl > 0)
        losses = abs(sum(x.pnl for x in t if x.pnl < 0))
        return wins / losses if losses > 0 else float("inf")

    def max_drawdown(self, trades: list[Trade] = None) -> float:
        t = trades or self.trades
        if not t:
            return 0.0
        curve = [INITIAL_CAPITAL]
        for trade in t:
            curve.append(curve[-1] + trade.pnl)
        peak = curve[0]
        max_dd = 0.0
        for eq in curve:
            peak = max(peak, eq)
            dd = (peak - eq) / peak * 100
            max_dd = max(max_dd, dd)
        return max_dd

    def sharpe_ratio(self, risk_free: float = 0.05) -> float:
        """Annualized Sharpe ratio."""
        if len(self.trades) < 2:
            return 0.0
        returns = [t.pnl_pct for t in self.trades]
        mean_ret = np.mean(returns)
        std_ret = np.std(returns)
        if std_ret <= 0:
            return 0.0
        # Assume ~252 trading days, ~6 trades per day = 1512 trades per year
        trades_per_year = 252 * 6
        excess = mean_ret - (risk_free / trades_per_year)
        return (excess / std_ret) * np.sqrt(trades_per_year)


def detect_regime(closes: np.ndarray) -> str:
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


def calculate_efficiency_ratio(closes: np.ndarray, period: int = 10) -> float:
    """Perry Kaufman Efficiency Ratio - measures trendiness."""
    if len(closes) < period + 1:
        return 0.5
    change = abs(closes[-1] - closes[-period])
    volatility = sum(abs(closes[i] - closes[i - 1]) for i in range(-period, 0))
    return change / volatility if volatility > 0 else 0.5


# =============================================================================
# MAX PORTFOLIO BACKTEST ENGINE
# =============================================================================


class MaxPortfolioBacktester:
    """
    MAX Portfolio: Best-of-breed combining top features from each portfolio.
    """

    def __init__(self, months: int = 3):
        self.months = months
        self.unified = UnifiedSignalScorer()

        # Create results for MAX variants and comparison portfolios
        self.results = {
            name: PortfolioResult(name=name)
            for name in [
                "MAX",
                "MAX_CONSENSUS",
                "CONSERVATIVE",
                "HYBRID",
                "SMART",
                "CARVER",
            ]
        }

        self.positions: dict[str, dict[str, Position]] = {
            name: {} for name in self.results
        }

        self.equity = dict.fromkeys(self.results.keys(), INITIAL_CAPITAL)

        # Kelly tracking for MAX variants and CARVER
        self.kelly_stats = {
            name: {"wins": 0, "losses": 0, "avg_win": 0.0, "avg_loss": 0.0}
            for name in ["MAX", "MAX_CONSENSUS", "CARVER"]
        }

        self.cooling_until = dict.fromkeys(self.results.keys(), 0)

    def _fetch_data(self, symbol: str, interval: str) -> pd.DataFrame | None:
        try:
            end = datetime.now()
            start = end - timedelta(days=self.months * 30 + 10)
            df = yf.Ticker(symbol).history(start=start, end=end, interval=interval)
            if df.empty or len(df) < 60:
                return None
            return df
        except Exception as e:
            logger.debug(f"Error fetching data for {symbol}: {e}")
            return None

    def _get_commission(self, symbol: str) -> float:
        return COMMISSION_CRYPTO if "-USD" in symbol else COMMISSION_STOCK

    def _get_trail_mult(self, symbol: str) -> float:
        return ATR_TRAIL_CRYPTO if "-USD" in symbol else ATR_TRAIL_STOCK

    # =========================================================================
    # MAX PORTFOLIO ENTRY LOGIC
    # =========================================================================

    def _check_entry_max(
        self,
        signal,
        symbol: str,
        df: pd.DataFrame,
        regime: str,
        atr_val: float,
        is_crypto: bool,
    ) -> tuple[bool, str, float]:
        """
        MAX Entry: Combines best filters from all portfolios.

        Features:
        - Quality: EXCELLENT/GOOD only
        - Score: >= 40 (or >= 50 for US stocks)
        - Regime: Must match direction (SMART/CON)
        - Momentum: 2 consecutive bars (SMART A2)
        - Volume: 1.3x average (SMART A3)
        - Efficiency Ratio: >= 0.12 (skip choppy)
        - Quantum: Excluded (CON)
        - Position sizing: CARVER ATR + Kelly + Transition
        """
        if not signal:
            return False, None, 1.0

        # Quality gate (EXCELLENT/GOOD only)
        if signal.entry_quality not in ["EXCELLENT", "GOOD"]:
            return False, None, 1.0

        # Score thresholds
        abs_score = abs(signal.score)
        min_score = 40
        if not is_crypto:
            # Stricter for US stocks
            min_score = US_STOCK_MIN_SCORE

        if abs_score < min_score:
            return False, None, 1.0

        direction = "long" if signal.score > 0 else "short"

        # Regime filter (from CON/SMART)
        if not is_crypto:  # Stocks need regime alignment
            if direction == "long" and regime == "BEAR":
                return False, None, 1.0
            if direction == "short" and regime == "BULL":
                return False, None, 1.0

        # Quantum exclusion (from CON)
        if symbol in QUANTUM_SYMBOLS:
            return False, None, 1.0

        # A2: Momentum confirmation (from SMART)
        momentum_bars = 1 if is_crypto else 2  # Relaxed for crypto
        if len(df) >= momentum_bars + 2:
            closes = df["Close"].values
            if direction == "long":
                momentum_ok = all(
                    closes[-(i + 1)] > closes[-(i + 2)] for i in range(momentum_bars)
                )
            else:
                momentum_ok = all(
                    closes[-(i + 1)] < closes[-(i + 2)] for i in range(momentum_bars)
                )
            if not momentum_ok:
                return False, None, 1.0

        # A3: Volume filter (from SMART)
        volume_mult = 0.8 if is_crypto else 1.3  # Relaxed for crypto
        if "Volume" in df.columns and len(df) >= 21:
            vol = df["Volume"].values
            if vol[-1] < np.mean(vol[-21:-1]) * volume_mult:
                return False, None, 1.0

        # Efficiency Ratio filter (skip choppy markets)
        er = calculate_efficiency_ratio(df["Close"].values)
        min_er = 0.10 if is_crypto else 0.12
        if not is_crypto and er < US_STOCK_MIN_ER or is_crypto and er < min_er:
            return False, None, 1.0

        # Position sizing: CARVER ATR + Kelly + Transition + SMART score scaling
        # A5: Score-based sizing (from SMART)
        if abs_score >= SMART_SCORE_EXCELLENT:
            score_mult = 1.0
        elif abs_score >= SMART_SCORE_GOOD:
            score_mult = 0.85
        else:
            score_mult = 0.7

        # Regime transition multiplier (from CARVER)
        if regime == "NEUTRAL":
            regime_mult = 0.7
        elif "LATE" in self._detect_transition_state(df, regime):
            regime_mult = 0.5
        else:
            regime_mult = 1.0

        size_mult = score_mult * regime_mult

        return True, direction, size_mult

    def _detect_transition_state(self, df: pd.DataFrame, regime: str) -> str:
        """Detect if we're in EARLY, ESTABLISHED, or LATE phase of regime."""
        if len(df) < 50:
            return f"{regime}_ESTABLISHED"

        try:
            close = df["Close"].iloc[-1]
            sma20 = df["Close"].rolling(20).mean().iloc[-1]

            # RSI calculation
            delta = df["Close"].diff()
            gain = delta.where(delta > 0, 0).rolling(14).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
            loss = loss.replace(0, np.nan)
            rs = gain / loss
            rsi = (100 - (100 / (1 + rs))).iloc[-1]

            if pd.isna(rsi):
                rsi = 50

            if regime == "BULL":
                if rsi > 70 or close > sma20 * 1.05:
                    return "BULL_LATE"
            elif regime == "BEAR" and (rsi < 30 or close < sma20 * 0.95):
                return "BEAR_LATE"

            return f"{regime}_ESTABLISHED"
        except Exception as e:
            logger.debug(f"Error detecting regime transition: {e}")
            return f"{regime}_ESTABLISHED"

    # =========================================================================
    # COMPARISON PORTFOLIO ENTRIES (same as production backtest)
    # =========================================================================

    def _check_entry_conservative(
        self, signal, symbol: str, regime: str
    ) -> tuple[bool, str, float]:
        if not signal or symbol in QUANTUM_SYMBOLS:
            return False, None, 1.0
        if signal.entry_quality not in ["EXCELLENT", "GOOD"] or abs(signal.score) <= 40:
            return False, None, 1.0
        direction = "long" if signal.score > 0 else "short"
        if (direction == "long" and regime == "BEAR") or (
            direction == "short" and regime == "BULL"
        ):
            return False, None, 1.0
        return True, direction, 0.7 if regime == "NEUTRAL" else 1.0

    def _check_entry_smart(
        self, signal, df: pd.DataFrame, regime: str, is_crypto: bool
    ) -> tuple[bool, str, float]:
        if (
            not signal
            or signal.entry_quality not in ["EXCELLENT", "GOOD"]
            or abs(signal.score) <= 40
        ):
            return False, None, 1.0

        direction = "long" if signal.score > 0 else "short"

        if (direction == "long" and regime == "BEAR") or (
            direction == "short" and regime == "BULL"
        ):
            return False, None, 1.0

        # A2: Momentum
        momentum_bars = 1 if is_crypto else 2
        if len(df) >= momentum_bars + 2:
            closes = df["Close"].values
            if direction == "long" and not all(
                closes[-(i + 1)] > closes[-(i + 2)] for i in range(momentum_bars)
            ):
                return False, None, 1.0
            if direction == "short" and not all(
                closes[-(i + 1)] < closes[-(i + 2)] for i in range(momentum_bars)
            ):
                return False, None, 1.0

        # A3: Volume
        volume_mult = 0.8 if is_crypto else SMART_VOLUME_MULTIPLIER
        if "Volume" in df.columns and len(df) >= 21:
            vol = df["Volume"].values
            if vol[-1] < np.mean(vol[-21:-1]) * volume_mult:
                return False, None, 1.0

        # A5: Dynamic sizing
        abs_score = abs(signal.score)
        if abs_score >= SMART_SCORE_EXCELLENT:
            size_mult = 1.0
        elif abs_score >= SMART_SCORE_GOOD:
            size_mult = 0.75
        else:
            size_mult = 0.5

        if regime == "NEUTRAL":
            size_mult *= 0.7

        return True, direction, size_mult

    def _check_entry_carver(self, signal, regime: str) -> tuple[bool, str, float]:
        if (
            not signal
            or signal.entry_quality not in ["EXCELLENT", "GOOD"]
            or abs(signal.score) <= 40
        ):
            return False, None, 1.0

        direction = "long" if signal.score > 0 else "short"

        if (direction == "long" and regime == "BEAR") or (
            direction == "short" and regime == "BULL"
        ):
            return False, None, 1.0

        # Half-Kelly sizing (placeholder - use stats)
        size_mult = 0.5
        if regime == "NEUTRAL":
            size_mult *= 0.7

        return True, direction, max(0.3, min(size_mult, 1.0))

    def _check_entry_hybrid(
        self, signal, df: pd.DataFrame, regime: str, is_crypto: bool
    ) -> tuple[bool, str, float]:
        """HYBRID: SMART for crypto, CARVER for stocks."""
        if is_crypto:
            return self._check_entry_smart(signal, df, regime, is_crypto)
        else:
            return self._check_entry_carver(signal, regime)

    def _check_entry_max_consensus(
        self,
        signal,
        symbol: str,
        df: pd.DataFrame,
        regime: str,
        atr_val: float,
        is_crypto: bool,
    ) -> tuple[bool, str, float]:
        """
        MAX_CONSENSUS Entry: Only enter when 3+ portfolios would agree.

        Checks if CON, HYBRID, SMART, and CARVER would all enter.
        Requires at least 3 to agree on direction.
        """
        if not signal:
            return False, None, 1.0

        if signal.entry_quality not in ["EXCELLENT", "GOOD"]:
            return False, None, 1.0

        abs_score = abs(signal.score)
        if abs_score < 40:
            return False, None, 1.0

        direction = "long" if signal.score > 0 else "short"

        # Count how many portfolios would enter
        votes = 0

        # CON vote
        con_ok, _, _ = self._check_entry_conservative(signal, symbol, regime)
        if con_ok:
            votes += 1

        # SMART vote
        smart_ok, _, _ = self._check_entry_smart(signal, df, regime, is_crypto)
        if smart_ok:
            votes += 1

        # CARVER vote
        carver_ok, _, _ = self._check_entry_carver(signal, regime)
        if carver_ok:
            votes += 1

        # HYBRID vote
        hybrid_ok, _, _ = self._check_entry_hybrid(signal, df, regime, is_crypto)
        if hybrid_ok:
            votes += 1

        # Need 3+ votes to enter
        if votes < 3:
            return False, None, 1.0

        # High conviction - use larger positions
        if votes == 4:
            size_mult = 1.2  # All agree - full conviction
        else:
            size_mult = 1.0  # 3 agree - standard size

        # Apply regime adjustment
        if regime == "NEUTRAL":
            size_mult *= 0.8
        elif "LATE" in self._detect_transition_state(df, regime):
            size_mult *= 0.6

        return True, direction, size_mult

    def _check_entry(
        self,
        pf_name: str,
        signal,
        symbol: str,
        df: pd.DataFrame,
        regime: str,
        atr_val: float,
        is_crypto: bool,
    ) -> tuple[bool, str, float]:
        """Route to appropriate entry check."""
        if pf_name == "MAX":
            return self._check_entry_max(signal, symbol, df, regime, atr_val, is_crypto)
        elif pf_name == "MAX_CONSENSUS":
            return self._check_entry_max_consensus(
                signal, symbol, df, regime, atr_val, is_crypto
            )
        elif pf_name == "CONSERVATIVE":
            return self._check_entry_conservative(signal, symbol, regime)
        elif pf_name == "SMART":
            return self._check_entry_smart(signal, df, regime, is_crypto)
        elif pf_name == "CARVER":
            return self._check_entry_carver(signal, regime)
        elif pf_name == "HYBRID":
            return self._check_entry_hybrid(signal, df, regime, is_crypto)
        return False, None, 1.0

    # =========================================================================
    # EXIT LOGIC - MAX combines best exit rules
    # =========================================================================

    def _should_do_partial_exit(self, pos: Position) -> bool:
        """Check if position should do A1 partial exit."""
        # MAX, SMART, and HYBRID-crypto use partial exits
        if pos.portfolio == "MAX":
            return True
        if pos.portfolio == "SMART":
            return True
        return bool(pos.portfolio == "HYBRID" and pos.is_crypto)

    def _check_exit(
        self, pos: Position, price: float, bar: int, atr_val: float, signal=None
    ) -> tuple[bool, str, float, float]:
        pnl_pct = pos.unrealized_pct(price)
        trail_mult = self._get_trail_mult(pos.symbol)
        partial_shares = 0.0

        # A1: Partial exit (MAX, SMART and HYBRID-crypto)
        if self._should_do_partial_exit(pos) and not pos.partial_exit_done:
            if pnl_pct >= SMART_PARTIAL_EXIT_PCT * 100:
                partial_shares = pos.shares * 0.5
                pos.shares -= partial_shares
                pos.partial_exit_done = True
                self.results[pos.portfolio].partial_exits += 1

        # A4: Time exit (MAX, SMART and HYBRID-crypto)
        # For crypto: 24h max hold (from analysis)
        max_hold = (
            MAX_CRYPTO_HOLD_HOURS
            if (pos.portfolio == "MAX" and pos.is_crypto)
            else SMART_MAX_HOLD_BARS
        )
        if (
            pos.portfolio in ["MAX", "SMART"]
            or (pos.portfolio == "HYBRID" and pos.is_crypto)
        ) and (bar - pos.entry_bar) >= max_hold:
            return True, "time_exit", price, partial_shares

        # Breakeven
        if not pos.at_breakeven and pnl_pct >= BREAKEVEN_PCT * 100:
            pos.at_breakeven = True
            pos.trailing_stop = pos.entry_price

        # Tiered trailing (from CARVER/config)
        if pos.at_breakeven:
            if TIERED_ENABLED:
                if pnl_pct >= TIERED_TIER2_PROFIT_PCT:
                    mult = TIERED_TIER2_MULTIPLIER
                elif pnl_pct >= TIERED_TIER1_PROFIT_PCT:
                    mult = TIERED_TIER1_MULTIPLIER
                else:
                    mult = trail_mult
            else:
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
                return True, "stop_loss", pos.stop_loss, partial_shares
            if pos.at_breakeven and price <= pos.trailing_stop:
                # Signal-aware V2 for MAX, HYBRID, SMART, CARVER
                if (
                    (
                        pos.portfolio in ["MAX", "HYBRID", "SMART", "CARVER"]
                        and pos.trailing_resets < 2
                    )
                    and bar - pos.last_reset_bar >= 6
                    and signal
                    and signal.score >= 20
                ):
                    pos.trailing_resets += 1
                    pos.last_reset_bar = bar
                    pos.trailing_stop = price - (atr_val * trail_mult)
                    self.results[pos.portfolio].trailing_resets += 1
                    return False, "", 0.0, partial_shares
                return True, "trailing", pos.trailing_stop, partial_shares
            if price >= pos.target:
                return True, "target", pos.target, partial_shares
        else:
            if price >= pos.stop_loss:
                return True, "stop_loss", pos.stop_loss, partial_shares
            if pos.at_breakeven and price >= pos.trailing_stop:
                if (
                    (
                        pos.portfolio in ["MAX", "HYBRID", "SMART", "CARVER"]
                        and pos.trailing_resets < 2
                    )
                    and bar - pos.last_reset_bar >= 6
                    and signal
                    and signal.score <= -20
                ):
                    pos.trailing_resets += 1
                    pos.last_reset_bar = bar
                    pos.trailing_stop = price + (atr_val * trail_mult)
                    self.results[pos.portfolio].trailing_resets += 1
                    return False, "", 0.0, partial_shares
                return True, "trailing", pos.trailing_stop, partial_shares
            if price <= pos.target:
                return True, "target", pos.target, partial_shares

        return False, "", 0.0, partial_shares

    def _close_position(
        self,
        pos: Position,
        exit_price: float,
        bar: int,
        reason: str,
        partial_shares: float = 0.0,
    ):
        shares = partial_shares if partial_shares > 0 else pos.shares
        commission = self._get_commission(pos.symbol)

        if pos.direction == "long":
            gross = (exit_price - pos.entry_price) * shares
        else:
            gross = (pos.entry_price - exit_price) * shares

        fees = (pos.entry_price + exit_price) * shares * commission
        net_pnl = gross - fees

        trade = Trade(
            symbol=pos.symbol,
            direction=pos.direction,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            shares=shares,
            pnl=net_pnl,
            pnl_pct=net_pnl / (pos.entry_price * shares) * 100
            if pos.entry_price * shares > 0
            else 0,
            bars_held=bar - pos.entry_bar,
            exit_reason=reason,
            portfolio=pos.portfolio,
            is_crypto=pos.is_crypto,
        )

        self.equity[pos.portfolio] += net_pnl
        self.results[pos.portfolio].trades.append(trade)

        # Update Kelly stats for MAX and CARVER
        if pos.portfolio in ["MAX", "CARVER"]:
            stats = self.kelly_stats[pos.portfolio]
            if net_pnl > 0:
                stats["wins"] += 1
                stats["avg_win"] = (
                    stats["avg_win"] * (stats["wins"] - 1) + net_pnl
                ) / stats["wins"]
            else:
                stats["losses"] += 1
                if stats["losses"] > 0:
                    stats["avg_loss"] = (
                        stats["avg_loss"] * (stats["losses"] - 1) + net_pnl
                    ) / stats["losses"]

    def _calculate_kelly(self, portfolio_name: str) -> float:
        """Calculate Half-Kelly fraction for sizing."""
        stats = self.kelly_stats.get(portfolio_name)
        if not stats:
            return CARVER_KELLY_FRACTION

        total = stats["wins"] + stats["losses"]
        if total < CARVER_KELLY_MIN_TRADES:
            return CARVER_KELLY_FRACTION

        if stats["wins"] == 0 or stats["losses"] == 0:
            return CARVER_KELLY_FRACTION

        win_rate = stats["wins"] / total
        avg_loss = abs(stats["avg_loss"])
        if avg_loss <= 0:
            return CARVER_KELLY_FRACTION

        b = stats["avg_win"] / avg_loss
        b = min(b, 20.0)  # Cap extreme ratios

        kelly = (win_rate * b - (1 - win_rate)) / b
        half_kelly = kelly / 2

        return max(CARVER_KELLY_FRACTION, min(CARVER_KELLY_MAX, half_kelly))

    def _run_symbol(self, symbol: str, interval: str):
        df = self._fetch_data(symbol, interval)
        if df is None:
            return

        is_crypto = "-USD" in symbol
        print(f"  {symbol} ({'CRYPTO' if is_crypto else 'STOCK'}): {len(df)} bars")

        atr_values = calculate_atr(
            df["High"].values, df["Low"].values, df["Close"].values, 14
        )

        for i in range(50, len(df)):
            price = df["Close"].iloc[i]
            atr_val = (
                atr_values[i]
                if i < len(atr_values) and not np.isnan(atr_values[i])
                else (df["High"].iloc[i] - df["Low"].iloc[i])
            )
            df_slice = df.iloc[: i + 1].copy()
            regime = detect_regime(df_slice["Close"].values)

            # Generate signal
            unified_signal = None
            try:
                unified_signal = self.unified.generate_signal(df_slice, symbol)
            except Exception as e:
                logger.debug(f"Error generating signal for {symbol} at bar {i}: {e}")

            # Check exits
            for _pf_name, pf_positions in self.positions.items():
                if symbol in pf_positions:
                    pos = pf_positions[symbol]
                    should_exit, reason, exit_price, partial = self._check_exit(
                        pos, price, i, atr_val, unified_signal
                    )

                    if partial > 0:
                        self._close_position(pos, price, i, "partial_a1", partial)

                    if should_exit:
                        self._close_position(pos, exit_price, i, reason)
                        del pf_positions[symbol]

            # Check entries
            for pf_name in self.results:
                if symbol in self.positions[pf_name]:
                    continue
                if len(self.positions[pf_name]) >= MAX_POSITIONS:
                    continue
                if i < self.cooling_until[pf_name]:
                    continue

                # Check crypto position limits for MAX variants
                if pf_name == "MAX" and is_crypto:
                    crypto_count = sum(
                        1 for s in self.positions[pf_name] if "-USD" in s
                    )
                    if crypto_count >= MAX_CRYPTO_POSITIONS:
                        continue
                if pf_name == "MAX_CONSENSUS" and is_crypto:
                    crypto_count = sum(
                        1 for s in self.positions[pf_name] if "-USD" in s
                    )
                    if crypto_count >= MAX_CRYPTO_POSITIONS:
                        continue

                can_enter, direction, size_mult = self._check_entry(
                    pf_name,
                    unified_signal,
                    symbol,
                    df_slice,
                    regime,
                    atr_val,
                    is_crypto,
                )

                if can_enter and direction:
                    # Position sizing
                    if pf_name in ["MAX", "MAX_CONSENSUS", "CARVER"]:
                        # CARVER ATR-based sizing
                        kelly = self._calculate_kelly(pf_name)
                        risk_amount = self.equity[pf_name] * (CARVER_ATR_RISK_PCT / 100)
                        stop_distance = atr_val * CARVER_ATR_MULTIPLIER
                        if stop_distance > 0:
                            base_shares = risk_amount / stop_distance
                            shares = (
                                base_shares
                                * (kelly / CARVER_KELLY_FRACTION)
                                * size_mult
                            )
                            # Cap at max position
                            max_val = self.equity[pf_name] * CARVER_MAX_POSITION_PCT
                            shares = min(shares, max_val / price)
                        else:
                            shares = 0
                    else:
                        base_pct = MAX_POSITION_PCT
                        shares = (self.equity[pf_name] * base_pct * size_mult) / price

                    if shares <= 0:
                        continue

                    # ATR-based stop and target
                    atr_mult = (
                        CARVER_ATR_MULTIPLIER
                        if pf_name in ["MAX", "MAX_CONSENSUS", "CARVER"]
                        else 2.0
                    )
                    stop = (
                        price - (atr_mult * atr_val)
                        if direction == "long"
                        else price + (atr_mult * atr_val)
                    )
                    target = (
                        price + (3 * atr_val)
                        if direction == "long"
                        else price - (3 * atr_val)
                    )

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
                        is_crypto=is_crypto,
                        trailing_stop=stop,
                    )

        # Close remaining
        last_price = df["Close"].iloc[-1]
        last_bar = len(df) - 1
        for _pf_name, pf_positions in self.positions.items():
            if symbol in pf_positions:
                self._close_position(pf_positions[symbol], last_price, last_bar, "end")
                del pf_positions[symbol]

    def run(self):
        print(f"\n{'='*90}")
        print("MAX PORTFOLIO BACKTEST - Best-of-Breed Combination")
        print(f"{'='*90}")
        print(
            f"Crypto: {len(CRYPTO_SYMBOLS)} symbols (4h) | Stocks: {len(STOCK_SYMBOLS)} symbols (1h)"
        )
        print(f"Period: {self.months} months")
        print(f"{'='*90}\n")

        # Run crypto (4h)
        print("CRYPTO (4h interval):")
        for symbol in CRYPTO_SYMBOLS:
            self._run_symbol(symbol, "4h")

        # Run stocks (1h)
        print("\nSTOCKS (1h interval):")
        for symbol in STOCK_SYMBOLS:
            self._run_symbol(symbol, "1h")

        for name, result in self.results.items():
            result.equity = self.equity[name]

    def print_results(self):
        print(f"\n{'='*120}")
        print("BACKTEST RESULTS - MAX vs Individual Portfolios")
        print(f"{'='*120}\n")

        header = f"{'Portfolio':<12} {'Total':>6} {'Crypto':>6} {'Stock':>5} {'WR%':>7} {'P&L':>10} {'CryptoP&L':>10} {'StockP&L':>10} {'MaxDD':>7} {'Sharpe':>7} {'PF':>6}"
        print(header)
        print("-" * 120)

        sorted_results = sorted(
            self.results.values(), key=lambda x: x.total_pnl, reverse=True
        )

        for r in sorted_results:
            ct = len(r.crypto_trades)
            st = len(r.stock_trades)
            sharpe = r.sharpe_ratio()
            pf = r.profit_factor()
            pf_str = f"{pf:.2f}" if pf != float("inf") else "Inf"
            print(
                f"{r.name:<12} {len(r.trades):>6} {ct:>6} {st:>5} {r.win_rate():>6.1f}% ${r.total_pnl:>9,.0f} ${r.crypto_pnl:>9,.0f} ${r.stock_pnl:>9,.0f} {r.max_drawdown():>6.1f}% {sharpe:>7.2f} {pf_str:>6}"
            )

        print(f"\n{'='*120}")
        winner = sorted_results[0]
        print(f"WINNER: {winner.name} with ${winner.total_pnl:,.2f} total P&L")

        # MAX-specific analysis
        max_result = self.results["MAX"]
        print(f"\n{'='*120}")
        print("MAX PORTFOLIO ANALYSIS")
        print(f"{'='*120}")
        print(f"Total Trades: {len(max_result.trades)}")
        print(
            f"  Crypto: {len(max_result.crypto_trades)} trades, ${max_result.crypto_pnl:,.2f} P&L"
        )
        print(
            f"  Stocks: {len(max_result.stock_trades)} trades, ${max_result.stock_pnl:,.2f} P&L"
        )
        print(f"Win Rate: {max_result.win_rate():.1f}%")
        print(f"Max Drawdown: {max_result.max_drawdown():.1f}%")
        print(f"Sharpe Ratio: {max_result.sharpe_ratio():.2f}")
        print(f"Profit Factor: {max_result.profit_factor():.2f}")
        print(f"Partial Exits (A1): {max_result.partial_exits}")
        print(f"Trailing Resets (V2): {max_result.trailing_resets}")

        # Compare to best individual
        smart = self.results["SMART"]
        print("\nMAX vs SMART (Best Individual):")
        print(f"  P&L Difference: ${max_result.total_pnl - smart.total_pnl:+,.2f}")
        print(f"  WR Difference: {max_result.win_rate() - smart.win_rate():+.1f}%")
        print(
            f"  Sharpe Difference: {max_result.sharpe_ratio() - smart.sharpe_ratio():+.2f}"
        )
        print(f"{'='*120}\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--months", type=int, default=3)
    parser.add_argument("--quick", action="store_true")
    args = parser.parse_args()

    months = 1 if args.quick else args.months

    bt = MaxPortfolioBacktester(months=months)
    bt.run()
    bt.print_results()


if __name__ == "__main__":
    main()
