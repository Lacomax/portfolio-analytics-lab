#!/usr/bin/env python3
"""
Production Backtest V2 - Combined Crypto + Stocks + International
=================================================================
Runs ALL 79 validated symbols across 5 regions so HYBRID properly delegates:
- Crypto symbols → SMART logic (including A1-A5)
- Stock symbols → CARVER logic (including Kelly)

This is the correct way to test all 5 portfolios (CON/HYBRID/SMART/CARVER/MAX).

REGIONS & TIMEFRAMES:
- US stocks (16): 1h (yfinance 5m limited to 60 days)
- Crypto (21): 4h
- Europe (22): 4h
- Asia (14): 1h
- Emerging (6): 1h

LIVE TRADING PARITY (2026-02-04):
- TIME_EXIT: Crypto 24h (6 bars @ 4h), SMART/MAX 48h
- EOD_CLOSE: Market-aware exit before close
- PROTECTIVE_CLOSE: Flat positions after 4h
- MAX portfolio: CPCV-optimized parameters
"""

import argparse
import json
import logging
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

warnings.filterwarnings("ignore")

logger = logging.getLogger(__name__)

import numpy as np
import pandas as pd
import yfinance as yf

# NOTE: RedditStrategy removed 2026-01-22 (portfolio eliminated)
# =============================================================================
# CONSTANTS (loaded from config.yaml via shared_config)
# =============================================================================
# FIX (2026-01-23): Load from config.yaml instead of hardcoding
from backtests.shared_config import (
    ATR_TRAIL_CRYPTO,
    ATR_TRAIL_STOCK,
    BREAKEVEN_PCT,
    CARVER_MAX_POSITION_PCT,
    COMMISSION_CRYPTO,
    COMMISSION_STOCK,
    INITIAL_CAPITAL,
    MAX_BREAKEVEN_CRYPTO_PCT,
    MAX_BREAKEVEN_STOCK_PCT,
    MAX_CRYPTO_HOLD_HOURS,
    MAX_CRYPTO_MIN_SCORE,
    MAX_KELLY_DEFAULT,
    MAX_KELLY_MAX,
    MAX_KELLY_MIN_TRADES,
    MAX_PARTIAL_EXIT_CRYPTO_PCT,
    MAX_PARTIAL_EXIT_FRACTION,
    MAX_PARTIAL_EXIT_STOCK_PCT,
    MAX_POSITION_PCT,
    MAX_POSITIONS,
    MAX_STOCK_HOLD_HOURS,
    MAX_STOCK_MIN_SCORE,
    QUANTUM_SYMBOLS,
    SMART_PARTIAL_EXIT_PCT,
    SMART_SCORE_EXCELLENT,
    SMART_SCORE_GOOD,
    SMART_VOLUME_MULTIPLIER,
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

# =============================================================================
# SYMBOL LOADING FROM VALIDATED WATCHLIST
# =============================================================================


def _load_validated_watchlist() -> dict[str, list[str]]:
    """
    Load all 79 validated symbols from data/validated_watchlist.json.

    Returns dict with keys:
        - us_stocks: 16 US stocks (1h interval)
        - crypto: 21 crypto symbols (4h interval)
        - europe: 22 European stocks (4h interval)
        - asia: 14 Asian stocks (1h interval)
        - emerging: 6 Emerging market stocks (1h interval)
    """
    watchlist_path = Path(__file__).parent.parent / "data" / "validated_watchlist.json"

    if not watchlist_path.exists():
        logger.warning(f"Watchlist not found at {watchlist_path}, using defaults")
        return {
            "us_stocks": ["NVDA", "AMD", "AAPL", "MSFT", "GOOGL", "AMZN"],
            "crypto": ["BTC-USD", "ETH-USD", "SOL-USD", "AVAX-USD"],
            "europe": [],
            "asia": [],
            "emerging": [],
        }

    with open(watchlist_path) as f:
        data = json.load(f)

    return {
        "us_stocks": data.get("validated", []),  # 16 US stocks
        "crypto": data.get("validated_4h", []),  # 21 crypto
        "europe": data.get("validated_europe_4h", []),  # 22 European
        "asia": data.get("validated_asia_1h", []),  # 14 Asian
        "emerging": data.get("validated_emerging_1h", []),  # 6 Emerging
    }


def _get_region_for_symbol(symbol: str) -> str:
    """Determine region based on symbol suffix."""
    if "-USD" in symbol:
        return "crypto"
    elif symbol.endswith((".L", ".DE", ".PA", ".AS", ".MC", ".MI", ".SW")):
        return "europe"
    elif symbol.endswith((".T", ".HK", ".SI", ".NS", ".AX", ".KS")):
        return "asia"
    elif symbol.endswith((".BA", ".JO", ".SN")):
        return "emerging"
    else:
        return "us"


def _get_market_for_symbol(symbol: str) -> str:
    """
    Get market identifier for EOD close timing.

    Returns market code with approximate close times (in hours from midnight UTC):
    - LSE: 16:30 GMT
    - XETRA/EPA/BME/MIL: 17:30 CET (16:30 UTC winter, 15:30 UTC summer)
    - TSE: 15:00 JST (06:00 UTC)
    - HKEX: 16:00 HKT (08:00 UTC)
    - SGX: 17:00 SGT (09:00 UTC)
    - NSE: 15:30 IST (10:00 UTC)
    - NYSE/NASDAQ: 16:00 ET (21:00 UTC winter, 20:00 UTC summer)
    - Crypto: 24/7 (no EOD)
    """
    if "-USD" in symbol:
        return "CRYPTO"  # No EOD for crypto
    elif symbol.endswith(".L"):
        return "LSE"
    elif symbol.endswith(".DE"):
        return "XETRA"
    elif symbol.endswith(".PA"):
        return "EPA"
    elif symbol.endswith(".AS"):
        return "AMS"
    elif symbol.endswith(".MC"):
        return "BME"
    elif symbol.endswith(".MI"):
        return "MIL"
    elif symbol.endswith(".SW"):
        return "SWX"
    elif symbol.endswith(".T"):
        return "TSE"
    elif symbol.endswith(".HK"):
        return "HKEX"
    elif symbol.endswith(".SI"):
        return "SGX"
    elif symbol.endswith(".NS"):
        return "NSE"
    elif symbol.endswith(".AX"):
        return "ASX"
    elif symbol.endswith(".KS"):
        return "KRX"
    elif symbol.endswith((".BA", ".JO", ".SN")):
        return "EMERGING"
    else:
        return "NYSE"  # Default US


# Fallback symbol lists (used if watchlist not found)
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
    # Added for parity with src/core/types.py
    entry_time: datetime | None = None
    atr: float = 0.0
    region: str = "us"

    def unrealized_pct(self, price: float) -> float:
        mult = 1 if self.direction == "long" else -1
        return mult * (price - self.entry_price) / self.entry_price * 100

    def hours_held(self, current_bar: int, interval_hours: float = 1.0) -> float:
        """Calculate hours held based on bars and interval."""
        return (current_bar - self.entry_bar) * interval_hours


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
    region: str = "us"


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

    def trades_by_region(self, region: str) -> list[Trade]:
        return [t for t in self.trades if t.region == region]

    @property
    def us_trades(self) -> list[Trade]:
        return self.trades_by_region("us")

    @property
    def europe_trades(self) -> list[Trade]:
        return self.trades_by_region("europe")

    @property
    def asia_trades(self) -> list[Trade]:
        return self.trades_by_region("asia")

    @property
    def emerging_trades(self) -> list[Trade]:
        return self.trades_by_region("emerging")

    @property
    def total_pnl(self) -> float:
        return sum(t.pnl for t in self.trades)

    @property
    def crypto_pnl(self) -> float:
        return sum(t.pnl for t in self.crypto_trades)

    @property
    def stock_pnl(self) -> float:
        return sum(t.pnl for t in self.stock_trades)

    def pnl_by_region(self, region: str) -> float:
        return sum(t.pnl for t in self.trades_by_region(region))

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

    def exit_reason_counts(self) -> dict[str, int]:
        """Count trades by exit reason."""
        counts: dict[str, int] = {}
        for t in self.trades:
            counts[t.exit_reason] = counts.get(t.exit_reason, 0) + 1
        return counts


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


# =============================================================================
# BACKTEST ENGINE
# =============================================================================


class ProductionBacktesterV2:
    # Portfolio names (5 portfolios - MAX added 2026-01-27)
    PORTFOLIOS = ["CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"]

    def __init__(self, months: int = 3):
        self.months = months

        # Load validated symbols from watchlist
        self.symbols = _load_validated_watchlist()

        # All 5 portfolios use unified scorer (AGGRESSIVE/REDDIT eliminated 2026-01-22)
        self.unified = UnifiedSignalScorer()

        self.results = {name: PortfolioResult(name=name) for name in self.PORTFOLIOS}

        self.positions: dict[str, dict[str, Position]] = {
            name: {} for name in self.results
        }

        self.equity = dict.fromkeys(self.results.keys(), INITIAL_CAPITAL)

        # CARVER Kelly tracking
        self.carver_wins = 0
        self.carver_losses = 0
        self.carver_avg_win = 0.0
        self.carver_avg_loss = 0.0

        # MAX Kelly tracking (similar to CARVER)
        self.max_wins = 0
        self.max_losses = 0
        self.max_avg_win = 0.0
        self.max_avg_loss = 0.0

        self.cooling_until = dict.fromkeys(self.results.keys(), 0)
        self.consecutive_losses = dict.fromkeys(self.results.keys(), 0)

        # Track interval per symbol for time calculations
        self.symbol_interval_hours: dict[str, float] = {}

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
    # ENTRY CHECKS - Now with proper HYBRID delegation
    # =========================================================================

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
        """
        Unified entry check that properly handles HYBRID delegation.
        5 portfolios (AGGRESSIVE/REDDIT eliminated 2026-01-22, MAX added 2026-01-27).
        """
        if pf_name == "CONSERVATIVE":
            return self._conservative_entry(signal, symbol, regime)
        elif pf_name == "SMART":
            return self._smart_entry(signal, df, regime)
        elif pf_name == "CARVER":
            return self._carver_entry(signal, regime)
        elif pf_name == "HYBRID":
            # KEY: HYBRID delegates based on asset type
            if is_crypto:
                return self._smart_entry(signal, df, regime)  # Use SMART for crypto
            else:
                return self._carver_entry(signal, regime)  # Use CARVER for stocks
        elif pf_name == "MAX":
            return self._max_entry(signal, df, regime, atr_val, is_crypto)
        return False, None, 1.0

    def _conservative_entry(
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

    def _smart_entry(
        self, signal, df: pd.DataFrame, regime: str
    ) -> tuple[bool, str, float]:
        if (
            not signal
            or signal.entry_quality not in ["EXCELLENT", "GOOD"]
            or abs(signal.score) <= 40
        ):
            return False, None, 1.0

        direction = "long" if signal.score > 0 else "short"

        # Regime filter
        if (direction == "long" and regime == "BEAR") or (
            direction == "short" and regime == "BULL"
        ):
            return False, None, 1.0

        # A2: Momentum (2 consecutive bars)
        if len(df) >= 3:
            closes = df["Close"].values
            if direction == "long" and not (closes[-1] > closes[-2] > closes[-3]):
                return False, None, 1.0
            if direction == "short" and not (closes[-1] < closes[-2] < closes[-3]):
                return False, None, 1.0

        # A3: Volume filter
        if "Volume" in df.columns and len(df) >= 21:
            vol = df["Volume"].values
            if vol[-1] < np.mean(vol[-21:-1]) * SMART_VOLUME_MULTIPLIER:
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

    def _carver_entry(self, signal, regime: str) -> tuple[bool, str, float]:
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

        # Half-Kelly sizing
        total = self.carver_wins + self.carver_losses
        if total >= 20 and self.carver_avg_loss != 0:
            wr = self.carver_wins / total
            wlr = (
                abs(self.carver_avg_win / self.carver_avg_loss)
                if self.carver_avg_loss != 0
                else 1
            )
            kelly = max(0, min((wr - (1 - wr) / wlr) * CARVER_KELLY_FRACTION, 0.10))
            size_mult = kelly / MAX_POSITION_PCT
        else:
            size_mult = 0.5

        if regime == "NEUTRAL":
            size_mult *= 0.7

        return True, direction, max(0.3, min(size_mult, 1.0))

    def _max_entry(
        self, signal, df: pd.DataFrame, regime: str, atr_val: float, is_crypto: bool
    ) -> tuple[bool, str, float]:
        """
        MAX portfolio entry - CPCV optimized parameters.
        Differentiates between crypto and stocks with specific thresholds.
        """
        if not signal or signal.entry_quality not in ["EXCELLENT", "GOOD"]:
            return False, None, 1.0

        # Differentiated score thresholds
        min_score = MAX_CRYPTO_MIN_SCORE if is_crypto else MAX_STOCK_MIN_SCORE
        if abs(signal.score) < min_score:
            return False, None, 1.0

        direction = "long" if signal.score > 0 else "short"

        # Regime filter (same as other portfolios)
        if (direction == "long" and regime == "BEAR") or (
            direction == "short" and regime == "BULL"
        ):
            return False, None, 1.0

        # A2: Momentum filter (2 consecutive bars)
        if len(df) >= 3:
            closes = df["Close"].values
            if direction == "long" and not (closes[-1] > closes[-2] > closes[-3]):
                return False, None, 1.0
            if direction == "short" and not (closes[-1] < closes[-2] < closes[-3]):
                return False, None, 1.0

        # A3: Volume filter (crypto-focused, slightly relaxed for stocks)
        if "Volume" in df.columns and len(df) >= 21:
            vol = df["Volume"].values
            vol_mult = 1.2 if is_crypto else 1.1  # Slightly easier for stocks
            if vol[-1] < np.mean(vol[-21:-1]) * vol_mult:
                return False, None, 1.0

        # Kelly sizing (same structure as CARVER)
        total = self.max_wins + self.max_losses
        if total >= MAX_KELLY_MIN_TRADES and self.max_avg_loss != 0:
            wr = self.max_wins / total
            wlr = (
                abs(self.max_avg_win / self.max_avg_loss)
                if self.max_avg_loss != 0
                else 1
            )
            kelly = max(
                0, min((wr - (1 - wr) / wlr) * MAX_KELLY_DEFAULT, MAX_KELLY_MAX)
            )
            size_mult = kelly / MAX_POSITION_PCT
        else:
            size_mult = 0.6  # Slightly higher default than CARVER

        # Score-based sizing
        abs_score = abs(signal.score)
        if abs_score >= 70:
            size_mult *= 1.0
        elif abs_score >= 55:
            size_mult *= 0.8
        else:
            size_mult *= 0.6

        if regime == "NEUTRAL":
            size_mult *= 0.7

        return True, direction, max(0.3, min(size_mult, 1.0))

    # =========================================================================
    # EXIT LOGIC - Proper A1 for SMART/HYBRID-crypto/MAX + Live Trading Exits
    # =========================================================================

    def _should_do_partial_exit(self, pos: Position) -> bool:
        """Check if position should do A1 partial exit."""
        # A1 applies to SMART, MAX, CARVER, and HYBRID when trading crypto
        # 2026-02-04: Added CARVER based on user request
        if pos.portfolio in ["SMART", "MAX", "CARVER"]:
            return True
        return bool(pos.portfolio == "HYBRID" and pos.is_crypto)

    def _get_partial_exit_threshold(self, pos: Position) -> float:
        """Get the profit threshold for partial exit based on portfolio and asset."""
        if pos.portfolio == "MAX":
            # MAX has differentiated thresholds
            return (
                MAX_PARTIAL_EXIT_CRYPTO_PCT
                if pos.is_crypto
                else MAX_PARTIAL_EXIT_STOCK_PCT
            )
        # Default for SMART/HYBRID
        return SMART_PARTIAL_EXIT_PCT

    def _check_time_exit(self, pos: Position, bar: int) -> tuple[bool, str]:
        """
        Check for TIME_EXIT based on position age.

        Live trading rules:
        - Crypto: Exit after 24h (6 bars @ 4h interval)
        - SMART/HYBRID-crypto: Exit after 48h (SMART_MAX_HOLD_BARS)
        - MAX: Crypto=24h, Stocks=48h
        """
        interval_hours = self.symbol_interval_hours.get(pos.symbol, 1.0)
        hours_held = pos.hours_held(bar, interval_hours)

        # Crypto 24h rule (applies to all portfolios)
        if pos.is_crypto:
            if pos.portfolio == "MAX":
                max_hours = MAX_CRYPTO_HOLD_HOURS
            else:
                max_hours = 24  # Universal crypto 24h rule
            if hours_held >= max_hours:
                return True, f"TIME_EXIT (crypto >{max_hours}h)"

        # SMART/HYBRID-crypto/MAX time exits for stocks
        if pos.portfolio == "SMART" or (pos.portfolio == "HYBRID" and pos.is_crypto):
            if (bar - pos.entry_bar) >= SMART_MAX_HOLD_BARS:
                return True, "TIME_EXIT (SMART 48h)"
        elif pos.portfolio == "MAX" and not pos.is_crypto:
            max_hours = MAX_STOCK_HOLD_HOURS
            if hours_held >= max_hours:
                return True, f"TIME_EXIT (MAX stock >{max_hours}h)"

        return False, ""

    def _should_close_for_eod(
        self, pos: Position, bar: int, total_bars: int
    ) -> tuple[bool, str]:
        """
        Simulate EOD_CLOSE for non-crypto positions.

        In backtest, we approximate EOD as the last ~2% of bars in a day.
        Since we don't have exact timestamps, this is a simplification.

        In production:
        - Exit 15 min before market close
        - Different close times per market
        """
        # Crypto trades 24/7, no EOD
        if pos.is_crypto:
            return False, ""

        market = _get_market_for_symbol(pos.symbol)

        # For backtest approximation: close positions near end of data
        # This simulates EOD behavior - in production this would be time-based
        bars_from_end = total_bars - bar
        interval_hours = self.symbol_interval_hours.get(pos.symbol, 1.0)

        # For 4h bars, last bar is ~4h before end of day
        # For 1h bars, last 2 bars are ~2h before end of day
        if interval_hours >= 4:
            eod_threshold = 1  # Last bar
        else:
            eod_threshold = 2  # Last 2 bars

        # Only trigger EOD on positions held > 4h to avoid over-trading
        hours_held = pos.hours_held(bar, interval_hours)
        if hours_held >= 4 and bars_from_end <= eod_threshold:
            return True, f"EOD_CLOSE ({market})"

        return False, ""

    def _check_protective_close(
        self, pos: Position, price: float, bar: int
    ) -> tuple[bool, str]:
        """
        Check for PROTECTIVE_CLOSE (flat positions after 4+ hours).

        Live trading rule:
        - Position flat (abs(pnl) < 0.5%) after 4+ hours → close
        - Prevents capital lock-up in non-moving positions

        2026-02-04: DISABLED based on backtest analysis showing -$4,607 impact.
        The 8.2% win rate indicates this exit is cutting winners too early.
        """
        # DISABLED: Backtest showed PROTECTIVE_CLOSE hurts performance
        # With 548 trades at 8.2% WR, it caused -$4,607 in losses
        # Recommendation: Let positions run or tighten stops instead
        return False, ""

        # Original logic (disabled):
        # interval_hours = self.symbol_interval_hours.get(pos.symbol, 1.0)
        # hours_held = pos.hours_held(bar, interval_hours)
        # if hours_held < 4:
        #     return False, ""
        # pnl_pct = pos.unrealized_pct(price)
        # if abs(pnl_pct) < 0.5:
        #     return True, "PROTECTIVE_CLOSE (flat)"
        # return False, ""

    def _check_exit(
        self,
        pos: Position,
        price: float,
        bar: int,
        atr_val: float,
        signal=None,
        total_bars: int = 0,
    ) -> tuple[bool, str, float, float]:
        pnl_pct = pos.unrealized_pct(price)
        trail_mult = self._get_trail_mult(pos.symbol)
        partial_shares = 0.0

        # Determine partial exit threshold based on portfolio/asset
        partial_threshold = self._get_partial_exit_threshold(pos)

        # A1: Partial exit (SMART, MAX, and HYBRID-crypto)
        if self._should_do_partial_exit(pos) and not pos.partial_exit_done:
            if pnl_pct >= partial_threshold * 100:
                exit_fraction = (
                    MAX_PARTIAL_EXIT_FRACTION if pos.portfolio == "MAX" else 0.5
                )
                partial_shares = pos.shares * exit_fraction
                pos.shares -= partial_shares
                pos.partial_exit_done = True
                self.results[pos.portfolio].partial_exits += 1

        # TIME_EXIT (crypto 24h, SMART/MAX time exits)
        should_time_exit, time_reason = self._check_time_exit(pos, bar)
        if should_time_exit:
            return True, time_reason, price, partial_shares

        # PROTECTIVE_CLOSE (flat positions after 4h)
        should_protect, protect_reason = self._check_protective_close(pos, price, bar)
        if should_protect:
            return True, protect_reason, price, partial_shares

        # EOD_CLOSE (non-crypto, near market close)
        if total_bars > 0:
            should_eod, eod_reason = self._should_close_for_eod(pos, bar, total_bars)
            if should_eod:
                return True, eod_reason, price, partial_shares

        # Breakeven - differentiated for MAX
        if pos.portfolio == "MAX":
            be_threshold = (
                MAX_BREAKEVEN_CRYPTO_PCT if pos.is_crypto else MAX_BREAKEVEN_STOCK_PCT
            )
        else:
            be_threshold = BREAKEVEN_PCT

        if not pos.at_breakeven and pnl_pct >= be_threshold * 100:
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
                return True, "stop_loss", pos.stop_loss, partial_shares
            if pos.at_breakeven and price <= pos.trailing_stop:
                # Signal-aware trailing for HYBRID, SMART, CARVER, MAX
                if (
                    (
                        pos.portfolio in ["HYBRID", "SMART", "CARVER", "MAX"]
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
                        pos.portfolio in ["HYBRID", "SMART", "CARVER", "MAX"]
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
            pnl_pct=net_pnl / (pos.entry_price * shares) * 100,
            bars_held=bar - pos.entry_bar,
            exit_reason=reason,
            portfolio=pos.portfolio,
            is_crypto=pos.is_crypto,
            region=pos.region,
        )

        self.equity[pos.portfolio] += net_pnl
        self.results[pos.portfolio].trades.append(trade)

        # CARVER Kelly update
        if pos.portfolio == "CARVER":
            if net_pnl > 0:
                self.carver_wins += 1
                self.carver_avg_win = (
                    self.carver_avg_win * (self.carver_wins - 1) + net_pnl
                ) / self.carver_wins
            else:
                self.carver_losses += 1
                if self.carver_losses > 0:
                    self.carver_avg_loss = (
                        self.carver_avg_loss * (self.carver_losses - 1) + net_pnl
                    ) / self.carver_losses

        # MAX Kelly update (same structure as CARVER)
        elif pos.portfolio == "MAX":
            if net_pnl > 0:
                self.max_wins += 1
                self.max_avg_win = (
                    self.max_avg_win * (self.max_wins - 1) + net_pnl
                ) / self.max_wins
            else:
                self.max_losses += 1
                if self.max_losses > 0:
                    self.max_avg_loss = (
                        self.max_avg_loss * (self.max_losses - 1) + net_pnl
                    ) / self.max_losses

    def _run_symbol(self, symbol: str, interval: str):
        df = self._fetch_data(symbol, interval)
        if df is None:
            return

        is_crypto = "-USD" in symbol
        region = _get_region_for_symbol(symbol)
        print(f"  {symbol} ({region.upper()}): {len(df)} bars")

        # Store interval hours for time calculations
        interval_hours = {"1h": 1.0, "4h": 4.0, "1d": 24.0, "5m": 5 / 60}.get(
            interval, 1.0
        )
        self.symbol_interval_hours[symbol] = interval_hours

        atr_values = calculate_atr(
            df["High"].values, df["Low"].values, df["Close"].values, 14
        )

        total_bars = len(df)

        for i in range(50, len(df)):
            price = df["Close"].iloc[i]
            atr_val = (
                atr_values[i]
                if i < len(atr_values) and not np.isnan(atr_values[i])
                else (df["High"].iloc[i] - df["Low"].iloc[i])
            )
            df_slice = df.iloc[: i + 1].copy()
            regime = detect_regime(df_slice["Close"].values)

            # Generate signal (all 5 portfolios use unified scorer)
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
                        pos, price, i, atr_val, unified_signal, total_bars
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
                    base_pct = (
                        CARVER_MAX_POSITION_PCT
                        if pf_name in ["CARVER", "MAX"]
                        else MAX_POSITION_PCT
                    )
                    shares = (self.equity[pf_name] * base_pct * size_mult) / price

                    # ATR-based stop and target for all portfolios
                    stop = (
                        price - (2 * atr_val)
                        if direction == "long"
                        else price + (2 * atr_val)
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
                        atr=atr_val,
                        region=region,
                    )

        # Close remaining
        last_price = df["Close"].iloc[-1]
        last_bar = len(df) - 1
        for _pf_name, pf_positions in self.positions.items():
            if symbol in pf_positions:
                self._close_position(pf_positions[symbol], last_price, last_bar, "end")
                del pf_positions[symbol]

    def run(self):
        # Calculate total symbols
        total_symbols = sum(len(v) for v in self.symbols.values())

        print(f"\n{'='*90}")
        print("PRODUCTION BACKTEST V2 - ALL REGIONS (79 SYMBOLS)")
        print(f"{'='*90}")
        print(f"Symbols: {total_symbols} total across 5 regions")
        print(
            f"  Crypto: {len(self.symbols['crypto'])} (4h) | "
            f"US: {len(self.symbols['us_stocks'])} (1h) | "
            f"EU: {len(self.symbols['europe'])} (4h)"
        )
        print(
            f"  Asia: {len(self.symbols['asia'])} (1h) | "
            f"Emerging: {len(self.symbols['emerging'])} (1h)"
        )
        print(f"Period: {self.months} months | 5 portfolios (CON/HYB/SMART/CARVER/MAX)")
        print(f"{'='*90}\n")

        # Run crypto (4h)
        if self.symbols["crypto"]:
            print("CRYPTO (4h interval):")
            for symbol in self.symbols["crypto"]:
                self._run_symbol(symbol, "4h")

        # Run US stocks (1h - yfinance 5m limited to 60 days)
        if self.symbols["us_stocks"]:
            print("\nUS STOCKS (1h interval):")
            for symbol in self.symbols["us_stocks"]:
                self._run_symbol(symbol, "1h")

        # Run European stocks (4h)
        if self.symbols["europe"]:
            print("\nEUROPE (4h interval):")
            for symbol in self.symbols["europe"]:
                self._run_symbol(symbol, "4h")

        # Run Asian stocks (1h)
        if self.symbols["asia"]:
            print("\nASIA (1h interval):")
            for symbol in self.symbols["asia"]:
                self._run_symbol(symbol, "1h")

        # Run Emerging markets (1h)
        if self.symbols["emerging"]:
            print("\nEMERGING MARKETS (1h interval):")
            for symbol in self.symbols["emerging"]:
                self._run_symbol(symbol, "1h")

        for name, result in self.results.items():
            result.equity = self.equity[name]

    def print_results(self):
        print(f"\n{'='*110}")
        print("COMBINED RESULTS - ALL 5 PORTFOLIOS (79 Symbols, 5 Regions)")
        print(f"{'='*110}\n")

        header = f"{'Portfolio':<12} {'Total':>6} {'Crypt':>5} {'US':>4} {'EU':>4} {'Asia':>4} {'Emrg':>4} {'WR%':>6} {'P&L':>10} {'MaxDD':>6}"
        print(header)
        print("-" * 110)

        sorted_results = sorted(
            self.results.values(), key=lambda x: x.total_pnl, reverse=True
        )

        for r in sorted_results:
            ct = len(r.crypto_trades)
            us = len(r.us_trades)
            eu = len(r.europe_trades)
            asia = len(r.asia_trades)
            emrg = len(r.emerging_trades)
            print(
                f"{r.name:<12} {len(r.trades):>6} {ct:>5} {us:>4} {eu:>4} {asia:>4} {emrg:>4} "
                f"{r.win_rate():>5.1f}% ${r.total_pnl:>9,.0f} {r.max_drawdown():>5.1f}%"
            )

        # Regional P&L breakdown
        print(f"\n{'='*110}")
        print("P&L BY REGION")
        print(f"{'='*110}")
        header = f"{'Portfolio':<12} {'Crypto':>10} {'US':>10} {'Europe':>10} {'Asia':>10} {'Emerging':>10}"
        print(header)
        print("-" * 70)
        for r in sorted_results:
            print(
                f"{r.name:<12} ${r.crypto_pnl:>9,.0f} ${r.pnl_by_region('us'):>9,.0f} "
                f"${r.pnl_by_region('europe'):>9,.0f} ${r.pnl_by_region('asia'):>9,.0f} "
                f"${r.pnl_by_region('emerging'):>9,.0f}"
            )

        # Exit reason analysis
        print(f"\n{'='*110}")
        print("EXIT REASONS (Live Trading Parity)")
        print(f"{'='*110}")

        all_exit_counts: dict[str, int] = {}
        for r in self.results.values():
            for reason, count in r.exit_reason_counts().items():
                all_exit_counts[reason] = all_exit_counts.get(reason, 0) + count

        for reason, count in sorted(
            all_exit_counts.items(), key=lambda x: x[1], reverse=True
        ):
            print(f"  {reason:<25} {count:>6} trades")

        # Verification: HYBRID crypto should match SMART crypto
        print(f"\n{'='*110}")
        print("VERIFICATION: HYBRID Delegation")
        print(f"{'='*110}")

        hybrid = self.results["HYBRID"]
        smart = self.results["SMART"]
        carver = self.results["CARVER"]
        max_pf = self.results["MAX"]

        print("\nCRYPTO comparison (HYBRID should use SMART logic):")
        print(
            f"  HYBRID crypto: {len(hybrid.crypto_trades)} trades, ${hybrid.crypto_pnl:,.0f} P&L"
        )
        print(
            f"  SMART crypto:  {len(smart.crypto_trades)} trades, ${smart.crypto_pnl:,.0f} P&L"
        )
        print(
            f"  MAX crypto:    {len(max_pf.crypto_trades)} trades, ${max_pf.crypto_pnl:,.0f} P&L"
        )

        print("\nSTOCKS comparison (HYBRID should use CARVER logic):")
        print(
            f"  HYBRID stocks: {len(hybrid.stock_trades)} trades, ${hybrid.stock_pnl:,.0f} P&L"
        )
        print(
            f"  CARVER stocks: {len(carver.stock_trades)} trades, ${carver.stock_pnl:,.0f} P&L"
        )
        print(
            f"  MAX stocks:    {len(max_pf.stock_trades)} trades, ${max_pf.stock_pnl:,.0f} P&L"
        )

        print(f"\n{'='*110}")
        winner = sorted_results[0]
        print(f"WINNER: {winner.name} with ${winner.total_pnl:,.2f} total P&L")
        print(f"{'='*110}\n")

    def print_detailed_analysis(self):
        """Print detailed per-symbol analysis for optimization."""
        print(f"\n{'='*110}")
        print("DETAILED SYMBOL ANALYSIS (Best Portfolio: SMART)")
        print(f"{'='*110}\n")

        # Focus on best portfolio for optimization
        best_pf = self.results["SMART"]

        # Aggregate by symbol
        symbol_stats: dict[str, dict] = {}
        for trade in best_pf.trades:
            if trade.symbol not in symbol_stats:
                symbol_stats[trade.symbol] = {
                    "trades": 0,
                    "wins": 0,
                    "pnl": 0.0,
                    "gross_wins": 0.0,
                    "gross_losses": 0.0,
                    "region": trade.region,
                    "is_crypto": trade.is_crypto,
                    "exit_reasons": {},
                }
            stats = symbol_stats[trade.symbol]
            stats["trades"] += 1
            stats["pnl"] += trade.pnl
            if trade.pnl > 0:
                stats["wins"] += 1
                stats["gross_wins"] += trade.pnl
            else:
                stats["gross_losses"] += abs(trade.pnl)
            stats["exit_reasons"][trade.exit_reason] = (
                stats["exit_reasons"].get(trade.exit_reason, 0) + 1
            )

        # Sort by P&L
        sorted_symbols = sorted(
            symbol_stats.items(), key=lambda x: x[1]["pnl"], reverse=True
        )

        # Top performers
        print("TOP 15 SYMBOLS (by P&L):")
        print(
            f"{'Symbol':<12} {'Region':<8} {'Trades':>6} {'WR%':>6} {'PF':>6} {'P&L':>10}"
        )
        print("-" * 60)
        for symbol, stats in sorted_symbols[:15]:
            wr = stats["wins"] / stats["trades"] * 100 if stats["trades"] > 0 else 0
            pf = (
                stats["gross_wins"] / stats["gross_losses"]
                if stats["gross_losses"] > 0
                else float("inf")
            )
            pf_str = f"{pf:.2f}" if pf < 100 else "∞"
            print(
                f"{symbol:<12} {stats['region']:<8} {stats['trades']:>6} {wr:>5.1f}% {pf_str:>6} ${stats['pnl']:>9,.0f}"
            )

        # Bottom performers
        print("\nBOTTOM 15 SYMBOLS (by P&L):")
        print(
            f"{'Symbol':<12} {'Region':<8} {'Trades':>6} {'WR%':>6} {'PF':>6} {'P&L':>10}"
        )
        print("-" * 60)
        for symbol, stats in sorted_symbols[-15:]:
            wr = stats["wins"] / stats["trades"] * 100 if stats["trades"] > 0 else 0
            pf = (
                stats["gross_wins"] / stats["gross_losses"]
                if stats["gross_losses"] > 0
                else float("inf")
            )
            pf_str = f"{pf:.2f}" if pf < 100 else "∞"
            print(
                f"{symbol:<12} {stats['region']:<8} {stats['trades']:>6} {wr:>5.1f}% {pf_str:>6} ${stats['pnl']:>9,.0f}"
            )

        # Exit reason effectiveness
        print(f"\n{'='*110}")
        print("EXIT REASON EFFECTIVENESS (SMART portfolio)")
        print(f"{'='*110}\n")

        exit_stats: dict[str, dict] = {}
        for trade in best_pf.trades:
            reason = trade.exit_reason
            if reason not in exit_stats:
                exit_stats[reason] = {"trades": 0, "pnl": 0.0, "wins": 0}
            exit_stats[reason]["trades"] += 1
            exit_stats[reason]["pnl"] += trade.pnl
            if trade.pnl > 0:
                exit_stats[reason]["wins"] += 1

        print(
            f"{'Exit Reason':<25} {'Trades':>7} {'WR%':>7} {'Avg P&L':>10} {'Total P&L':>12}"
        )
        print("-" * 70)
        for reason, stats in sorted(
            exit_stats.items(), key=lambda x: x[1]["pnl"], reverse=True
        ):
            wr = stats["wins"] / stats["trades"] * 100 if stats["trades"] > 0 else 0
            avg = stats["pnl"] / stats["trades"] if stats["trades"] > 0 else 0
            print(
                f"{reason:<25} {stats['trades']:>7} {wr:>6.1f}% ${avg:>9,.2f} ${stats['pnl']:>11,.0f}"
            )

        # Portfolio comparison with more detail
        print(f"\n{'='*110}")
        print("PORTFOLIO STRATEGY COMPARISON")
        print(f"{'='*110}\n")

        print(
            f"{'Portfolio':<12} {'Trades':>7} {'WR%':>7} {'PF':>7} {'AvgWin':>9} {'AvgLoss':>9} {'Expectancy':>10}"
        )
        print("-" * 80)

        for pf in sorted(
            self.results.values(), key=lambda x: x.total_pnl, reverse=True
        ):
            trades = pf.trades
            if not trades:
                continue
            wins = [t for t in trades if t.pnl > 0]
            losses = [t for t in trades if t.pnl <= 0]
            wr = len(wins) / len(trades) * 100 if trades else 0
            avg_win = sum(t.pnl for t in wins) / len(wins) if wins else 0
            avg_loss = sum(t.pnl for t in losses) / len(losses) if losses else 0
            gross_wins = sum(t.pnl for t in wins)
            gross_losses = abs(sum(t.pnl for t in losses))
            pf_ratio = gross_wins / gross_losses if gross_losses > 0 else float("inf")
            expectancy = (wr / 100 * avg_win) + ((1 - wr / 100) * avg_loss)

            pf_str = f"{pf_ratio:.2f}" if pf_ratio < 100 else "∞"
            print(
                f"{pf.name:<12} {len(trades):>7} {wr:>6.1f}% {pf_str:>7} ${avg_win:>8,.0f} ${avg_loss:>8,.0f} ${expectancy:>9,.2f}"
            )

        # Regional analysis across all portfolios
        print(f"\n{'='*110}")
        print("REGIONAL PERFORMANCE (All Portfolios Combined)")
        print(f"{'='*110}\n")

        region_stats: dict[str, dict] = {}
        for pf in self.results.values():
            for trade in pf.trades:
                region = trade.region
                if region not in region_stats:
                    region_stats[region] = {"trades": 0, "pnl": 0.0, "wins": 0}
                region_stats[region]["trades"] += 1
                region_stats[region]["pnl"] += trade.pnl
                if trade.pnl > 0:
                    region_stats[region]["wins"] += 1

        print(f"{'Region':<12} {'Trades':>8} {'WR%':>8} {'P&L':>12} {'Avg P&L':>10}")
        print("-" * 55)
        for region, stats in sorted(
            region_stats.items(), key=lambda x: x[1]["pnl"], reverse=True
        ):
            wr = stats["wins"] / stats["trades"] * 100 if stats["trades"] > 0 else 0
            avg = stats["pnl"] / stats["trades"] if stats["trades"] > 0 else 0
            print(
                f"{region:<12} {stats['trades']:>8} {wr:>7.1f}% ${stats['pnl']:>11,.0f} ${avg:>9,.2f}"
            )

        # Recommendations
        print(f"\n{'='*110}")
        print("OPTIMIZATION RECOMMENDATIONS")
        print(f"{'='*110}\n")

        # Find symbols to potentially remove (consistent losers)
        losers = [
            s for s, st in sorted_symbols if st["pnl"] < -100 and st["trades"] >= 3
        ]
        if losers:
            print(f"[!] Consider REMOVING ({len(losers)} symbols with P&L < -$100):")
            for sym in losers[:10]:
                stats = symbol_stats[sym]
                print(f"    {sym}: ${stats['pnl']:.0f} ({stats['trades']} trades)")

        # Find top performers to potentially increase allocation
        winners = [
            s for s, st in sorted_symbols if st["pnl"] > 100 and st["trades"] >= 3
        ]
        if winners:
            print(
                f"\n[+] Consider INCREASING allocation ({len(winners)} symbols with P&L > +$100):"
            )
            for sym in winners[:10]:
                stats = symbol_stats[sym]
                wr = stats["wins"] / stats["trades"] * 100
                print(
                    f"    {sym}: ${stats['pnl']:.0f} ({stats['trades']} trades, {wr:.0f}% WR)"
                )

        # Exit strategy recommendations
        print("\n[*] Exit Strategy Analysis:")
        target_trades = exit_stats.get("target", {})
        stop_trades = exit_stats.get("stop_loss", {})
        if target_trades and stop_trades:
            print(
                f"    Target exits: {target_trades.get('trades', 0)} trades, ${target_trades.get('pnl', 0):,.0f}"
            )
            print(
                f"    Stop loss exits: {stop_trades.get('trades', 0)} trades, ${stop_trades.get('pnl', 0):,.0f}"
            )

            if target_trades.get("pnl", 0) > 0 and stop_trades.get("pnl", 0) < -1000:
                print("    --> Consider tightening stops or widening targets")

        protective = exit_stats.get("PROTECTIVE_CLOSE (flat)", {})
        if protective.get("trades", 0) > 100:
            avg_protective = protective.get("pnl", 0) / protective.get("trades", 1)
            print(
                f"\n    PROTECTIVE_CLOSE: {protective.get('trades', 0)} trades, avg ${avg_protective:.2f}"
            )
            if avg_protective < -5:
                print(
                    "    --> PROTECTIVE_CLOSE is HURTING performance, consider DISABLING or raising threshold to 1%"
                )
            elif avg_protective > 0:
                print("    --> PROTECTIVE_CLOSE is helping, keep as is")

        time_exit = exit_stats.get("TIME_EXIT (crypto >24h)", {})
        if time_exit.get("trades", 0) > 50:
            avg_time = time_exit.get("pnl", 0) / time_exit.get("trades", 1)
            print(
                f"\n    TIME_EXIT (crypto 24h): {time_exit.get('trades', 0)} trades, avg ${avg_time:.2f}"
            )
            if avg_time < -5:
                print(
                    "    --> TIME_EXIT hurting crypto, consider extending to 36h or 48h"
                )

        print(f"\n{'='*110}\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--months", type=int, default=3)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument(
        "--analyze", action="store_true", help="Include detailed analysis"
    )
    args = parser.parse_args()

    months = 1 if args.quick else args.months

    bt = ProductionBacktesterV2(months=months)
    bt.run()
    bt.print_results()

    if args.analyze:
        bt.print_detailed_analysis()


if __name__ == "__main__":
    main()
