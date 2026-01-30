#!/usr/bin/env python3
"""
Improved MAX Portfolio Backtest - Full Universe with International Stocks
=========================================================================

Improvements over backtest_max_portfolio.py:
1. 27 symbols (vs 17): Added 8 European + 2 Asian = 10 international stocks
2. 12 months of data (vs 3-6): Captures multiple market regimes
3. SMART uses ACTUAL config: A1 only, A2/A5 disabled (momentum_bars=0, dynamic_sizing=false)
4. Region-level P&L breakdown: Crypto / US / European / Asian
5. Proper commission model: crypto 0.14% flat, stocks $0.005/share with $1 min
6. Per-portfolio entry thresholds from config.yaml (CON=45, HYBRID=40, SMART=45, CARVER=45)

Portfolios tested:
- CONSERVATIVE: min_quality GOOD, min_score 45, regime+quantum filters
- HYBRID: CARVER logic for stocks, SMART logic for crypto
- SMART: A1 partial exit only (2.5%), A2/A5 disabled per config
- CARVER: ATR sizing + Half-Kelly (0.5 default) + regime transitions
- MAX: Best-of-breed combination of all portfolios

Symbol universe (27 total):
- Crypto 4H (8):  BTC-USD, ETH-USD, SOL-USD, AVAX-USD, LINK-USD, ATOM-USD, DOT-USD, ADA-USD
- US Stocks 1H (9): NVDA, AMD, AAPL, MSFT, GOOGL, PLTR, HOOD, COIN, TSLA
- European 4H (8): BA.L, RIO.L, BARC.L, TEF.MC, SAN.MC, BNP.PA, ENEL.MI, SAP.DE
- Asian 1H (2): 9984.T, D05.SI
"""

import argparse
import time
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import yfinance as yf

# Load shared config from config.yaml
from backtests.shared_config import (
    ATR_TRAIL_CRYPTO,
    ATR_TRAIL_STOCK,
    BREAKEVEN_PCT,
    CARVER_ATR_MULTIPLIER,
    CARVER_ATR_RISK_PCT,
    CARVER_KELLY_MAX,
    CARVER_KELLY_MIN_TRADES,
    CARVER_MAX_POSITION_PCT,
    CARVER_MIN_SCORE,
    COMMISSION_CRYPTO,
    COMMISSION_STOCK,
    COMMISSION_STOCK_MIN,
    CONSERVATIVE_MIN_SCORE,
    HYBRID_MIN_SCORE,
    INITIAL_CAPITAL,
    MAX_POSITION_PCT,
    MAX_POSITIONS,
    MIN_EFFICIENCY_RATIO,
    QUANTUM_SYMBOLS,
    SMART_MIN_SCORE,
    SMART_MOMENTUM_BARS,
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

# =============================================================================
# SYMBOL UNIVERSE - 27 symbols across 4 regions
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
US_STOCK_SYMBOLS = [
    "NVDA",
    "AMD",
    "AAPL",
    "MSFT",
    "GOOGL",
    "PLTR",
    "HOOD",
    "COIN",
    "TSLA",
]
EU_STOCK_SYMBOLS = [
    "BA.L",
    "RIO.L",
    "BARC.L",
    "TEF.MC",
    "SAN.MC",
    "BNP.PA",
    "ENEL.MI",
    "SAP.DE",
]
ASIAN_STOCK_SYMBOLS = ["9984.T", "D05.SI"]


# Region classification
def get_region(symbol: str) -> str:
    if "-USD" in symbol:
        return "CRYPTO"
    if symbol in US_STOCK_SYMBOLS:
        return "US"
    if symbol in EU_STOCK_SYMBOLS:
        return "EUROPE"
    if symbol in ASIAN_STOCK_SYMBOLS:
        return "ASIA"
    return "OTHER"


# MAX portfolio limits from live config
MAX_CRYPTO_POSITIONS = 2
MAX_CRYPTO_HOLD_HOURS = 24  # Crypto 24h time exit
MAX_US_STOCK_POSITIONS = 2  # Limited due to poor performance
US_STOCK_MIN_SCORE = 50  # Stricter for US
US_STOCK_MIN_ER = 0.20  # Stricter efficiency ratio for US

# SMART config: A2 disabled (momentum_bars=0), A5 disabled (dynamic_sizing=false)
SMART_A2_MOMENTUM_BARS = SMART_MOMENTUM_BARS  # From config: 0 (disabled)
SMART_A5_DYNAMIC_SIZING = False  # From config: false (disabled)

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
    region: str = "US"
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
    region: str = "US"


@dataclass
class PortfolioResult:
    name: str
    trades: List[Trade] = field(default_factory=list)
    equity: float = INITIAL_CAPITAL
    partial_exits: int = 0
    trailing_resets: int = 0

    def trades_by_region(self, region: str) -> List[Trade]:
        return [t for t in self.trades if t.region == region]

    @property
    def crypto_trades(self) -> List[Trade]:
        return [t for t in self.trades if t.is_crypto]

    @property
    def stock_trades(self) -> List[Trade]:
        return [t for t in self.trades if not t.is_crypto]

    @property
    def us_trades(self) -> List[Trade]:
        return self.trades_by_region("US")

    @property
    def eu_trades(self) -> List[Trade]:
        return self.trades_by_region("EUROPE")

    @property
    def asia_trades(self) -> List[Trade]:
        return self.trades_by_region("ASIA")

    @property
    def intl_trades(self) -> List[Trade]:
        return self.eu_trades + self.asia_trades

    @property
    def total_pnl(self) -> float:
        return sum(t.pnl for t in self.trades)

    @property
    def crypto_pnl(self) -> float:
        return sum(t.pnl for t in self.crypto_trades)

    @property
    def us_pnl(self) -> float:
        return sum(t.pnl for t in self.us_trades)

    @property
    def intl_pnl(self) -> float:
        return sum(t.pnl for t in self.intl_trades)

    def win_rate(self, trades: List[Trade] = None) -> float:
        t = trades or self.trades
        if not t:
            return 0.0
        return sum(1 for x in t if x.pnl > 0) / len(t) * 100

    def profit_factor(self, trades: List[Trade] = None) -> float:
        t = trades or self.trades
        wins = sum(x.pnl for x in t if x.pnl > 0)
        losses = abs(sum(x.pnl for x in t if x.pnl < 0))
        return wins / losses if losses > 0 else float("inf")

    def max_drawdown(self, trades: List[Trade] = None) -> float:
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
        # Estimate trades per year based on actual data
        trades_per_year = max(len(self.trades) * 2, 100)  # Conservative estimate
        excess = mean_ret - (risk_free / trades_per_year)
        return (excess / std_ret) * np.sqrt(trades_per_year)

    def avg_trade(self) -> float:
        if not self.trades:
            return 0.0
        return self.total_pnl / len(self.trades)

    def avg_win(self) -> float:
        wins = [t.pnl for t in self.trades if t.pnl > 0]
        return np.mean(wins) if wins else 0.0

    def avg_loss(self) -> float:
        losses = [t.pnl for t in self.trades if t.pnl < 0]
        return np.mean(losses) if losses else 0.0


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================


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
    """Perry Kaufman Efficiency Ratio - measures trendiness (0 to 1)."""
    if len(closes) < period + 1:
        return 0.5
    change = abs(closes[-1] - closes[-period])
    volatility = sum(abs(closes[i] - closes[i - 1]) for i in range(-period, 0))
    return change / volatility if volatility > 0 else 0.5


def get_commission_cost(symbol: str, price: float, shares: float) -> float:
    """Calculate realistic commission cost."""
    if "-USD" in symbol:
        # Crypto: 0.14% of notional
        return max(0.50, price * shares * COMMISSION_CRYPTO)
    else:
        # Stocks: $0.005/share, $1 min, 1% max
        cost = shares * COMMISSION_STOCK
        cost = max(COMMISSION_STOCK_MIN, cost)
        cost = min(price * shares * 0.01, cost)  # 1% cap
        return cost


# =============================================================================
# BACKTEST ENGINE
# =============================================================================


class ImprovedMaxBacktester:
    """
    Improved MAX Portfolio Backtest with full international universe.
    Tests 5 portfolios: CON, HYBRID, SMART, CARVER, MAX.
    """

    PORTFOLIO_NAMES = ["CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"]

    def __init__(self, months: int = 12):
        self.months = months
        self.unified = UnifiedSignalScorer()

        self.results = {
            name: PortfolioResult(name=name) for name in self.PORTFOLIO_NAMES
        }
        self.positions: Dict[str, Dict[str, Position]] = {
            name: {} for name in self.PORTFOLIO_NAMES
        }
        self.equity = dict.fromkeys(self.PORTFOLIO_NAMES, INITIAL_CAPITAL)

        # Kelly tracking for CARVER and MAX
        self.kelly_stats = {
            name: {"wins": 0, "losses": 0, "avg_win": 0.0, "avg_loss": 0.0}
            for name in ["MAX", "CARVER"]
        }

        self.cooling_until = dict.fromkeys(self.PORTFOLIO_NAMES, 0)

        # Track data download stats
        self.symbols_loaded = 0
        self.symbols_failed = []

    # =========================================================================
    # DATA FETCHING
    # =========================================================================

    def _fetch_data(self, symbol: str, interval: str) -> Optional[pd.DataFrame]:
        """Fetch historical data with yfinance. Uses period param for longer data."""
        try:
            # yfinance max data by interval:
            # 1h: 730 days, 4h: not natively supported (use 1h and resample, or use 1d)
            # For 4h: yfinance supports it via interval='1h' up to 730 days
            # Actually yfinance does NOT support 4h directly for > 60 days
            # So we fetch 1h and resample to 4h for crypto/EU
            ticker = yf.Ticker(symbol)

            if interval == "4h":
                # Fetch 1h data (max 730 days) and resample to 4h
                end = datetime.now()
                start = end - timedelta(days=min(self.months * 30 + 30, 729))
                df = ticker.history(start=start, end=end, interval="1h")
                if df.empty or len(df) < 60:
                    # Fallback: try daily
                    df = ticker.history(start=start, end=end, interval="1d")
                    if df.empty or len(df) < 60:
                        return None
                    return df

                # Resample 1h to 4h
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

                if len(df) < 60:
                    return None
                return df
            else:
                # 1h data directly
                end = datetime.now()
                start = end - timedelta(days=min(self.months * 30 + 30, 729))
                df = ticker.history(start=start, end=end, interval=interval)
                if df.empty or len(df) < 60:
                    return None
                return df
        except Exception:
            return None

    def _get_trail_mult(self, symbol: str) -> float:
        return ATR_TRAIL_CRYPTO if "-USD" in symbol else ATR_TRAIL_STOCK

    # =========================================================================
    # ENTRY THRESHOLDS (per portfolio, from config.yaml)
    # =========================================================================

    def _get_min_score(self, pf_name: str) -> int:
        """Get minimum score from config.yaml entry thresholds."""
        scores = {
            "CONSERVATIVE": CONSERVATIVE_MIN_SCORE,
            "HYBRID": HYBRID_MIN_SCORE,
            "SMART": SMART_MIN_SCORE,
            "CARVER": CARVER_MIN_SCORE,
            "MAX": 40,  # MAX uses own threshold
        }
        return scores.get(pf_name, 40)

    # =========================================================================
    # CONSERVATIVE ENTRY
    # =========================================================================

    def _check_entry_conservative(
        self, signal, symbol: str, regime: str, is_crypto: bool
    ) -> Tuple[bool, str, float]:
        """CON: Quality GOOD+, score >= 45, regime filter, quantum exclusion."""
        if not signal or symbol in QUANTUM_SYMBOLS:
            return False, None, 1.0
        if signal.entry_quality not in ["EXCELLENT", "GOOD"]:
            return False, None, 1.0
        if abs(signal.score) < CONSERVATIVE_MIN_SCORE:
            return False, None, 1.0

        direction = "long" if signal.score > 0 else "short"

        # Regime filter (stocks only)
        if not is_crypto:
            if direction == "long" and regime == "BEAR":
                return False, None, 1.0
            if direction == "short" and regime == "BULL":
                return False, None, 1.0

        return True, direction, 0.7 if regime == "NEUTRAL" else 1.0

    # =========================================================================
    # SMART ENTRY (A1 only, A2/A5 disabled per config)
    # =========================================================================

    def _check_entry_smart(
        self, signal, df: pd.DataFrame, regime: str, is_crypto: bool
    ) -> Tuple[bool, str, float]:
        """
        SMART: Quality GOOD+, score >= 45, regime filter.
        A2 (momentum): DISABLED (momentum_bars=0 in config)
        A3 (volume): ENABLED (volume_multiplier=1.3)
        A5 (dynamic sizing): DISABLED (dynamic_sizing_enabled=false in config)
        A1 (partial exit): ENABLED at exit stage
        """
        if not signal or signal.entry_quality not in ["EXCELLENT", "GOOD"]:
            return False, None, 1.0
        if abs(signal.score) < SMART_MIN_SCORE:
            return False, None, 1.0

        direction = "long" if signal.score > 0 else "short"

        # Regime filter
        if not is_crypto:
            if direction == "long" and regime == "BEAR":
                return False, None, 1.0
            if direction == "short" and regime == "BULL":
                return False, None, 1.0

        # A2: Momentum confirmation - DISABLED when momentum_bars=0
        if SMART_A2_MOMENTUM_BARS > 0 and len(df) >= SMART_A2_MOMENTUM_BARS + 2:
            closes = df["Close"].values
            if direction == "long":
                momentum_ok = all(
                    closes[-(i + 1)] > closes[-(i + 2)]
                    for i in range(SMART_A2_MOMENTUM_BARS)
                )
            else:
                momentum_ok = all(
                    closes[-(i + 1)] < closes[-(i + 2)]
                    for i in range(SMART_A2_MOMENTUM_BARS)
                )
            if not momentum_ok:
                return False, None, 1.0

        # A3: Volume filter (still enabled)
        vol_mult = 0.8 if is_crypto else SMART_VOLUME_MULTIPLIER
        if "Volume" in df.columns and len(df) >= 21:
            vol = df["Volume"].values
            avg_vol = np.mean(vol[-21:-1])
            if avg_vol > 0 and vol[-1] < avg_vol * vol_mult:
                return False, None, 1.0

        # A5: Dynamic sizing - DISABLED per config
        # When disabled, use flat 1.0 multiplier
        if SMART_A5_DYNAMIC_SIZING:
            abs_score = abs(signal.score)
            if abs_score >= SMART_SCORE_EXCELLENT:
                size_mult = 1.0
            elif abs_score >= SMART_SCORE_GOOD:
                size_mult = 0.75
            else:
                size_mult = 0.5
        else:
            size_mult = 1.0  # Flat sizing when A5 is disabled

        if regime == "NEUTRAL":
            size_mult *= 0.7

        return True, direction, size_mult

    # =========================================================================
    # CARVER ENTRY (ATR sizing + Half-Kelly + Regime transitions)
    # =========================================================================

    def _check_entry_carver(
        self, signal, df: pd.DataFrame, regime: str, is_crypto: bool
    ) -> Tuple[bool, str, float]:
        """CARVER: Quality GOOD+, score >= 45, Half-Kelly sizing, regime transitions."""
        if not signal or signal.entry_quality not in ["EXCELLENT", "GOOD"]:
            return False, None, 1.0
        if abs(signal.score) < CARVER_MIN_SCORE:
            return False, None, 1.0

        direction = "long" if signal.score > 0 else "short"

        if not is_crypto:
            if direction == "long" and regime == "BEAR":
                return False, None, 1.0
            if direction == "short" and regime == "BULL":
                return False, None, 1.0

        # Half-Kelly sizing
        kelly = self._calculate_kelly("CARVER")
        size_mult = kelly / CARVER_KELLY_FRACTION if CARVER_KELLY_FRACTION > 0 else 0.5

        # Regime transition multiplier
        transition = self._detect_transition_state(df, regime)
        if "LATE" in transition:
            size_mult *= 0.5
        elif regime == "NEUTRAL":
            size_mult *= 0.7

        return True, direction, max(0.3, min(size_mult, 1.0))

    # =========================================================================
    # HYBRID ENTRY (CARVER for stocks, SMART for crypto)
    # =========================================================================

    def _check_entry_hybrid(
        self, signal, df: pd.DataFrame, regime: str, is_crypto: bool
    ) -> Tuple[bool, str, float]:
        """HYBRID: SMART for crypto, CARVER for stocks. Score >= 40."""
        if not signal or signal.entry_quality not in ["EXCELLENT", "GOOD"]:
            return False, None, 1.0
        if abs(signal.score) < HYBRID_MIN_SCORE:
            return False, None, 1.0

        if is_crypto:
            # Use SMART logic for crypto (but with HYBRID's lower min_score)
            ok, direction, mult = self._check_entry_smart(signal, df, regime, is_crypto)
            if not ok:
                return False, None, 1.0
            return True, direction, mult
        else:
            # Use CARVER logic for stocks (but with HYBRID's lower min_score)
            ok, direction, mult = self._check_entry_carver(
                signal, df, regime, is_crypto
            )
            if not ok:
                return False, None, 1.0
            return True, direction, mult

    # =========================================================================
    # MAX ENTRY (Best-of-breed combination)
    # =========================================================================

    def _check_entry_max(
        self,
        signal,
        symbol: str,
        df: pd.DataFrame,
        regime: str,
        atr_val: float,
        is_crypto: bool,
    ) -> Tuple[bool, str, float]:
        """
        MAX Entry: Combines best features.
        - Quality: EXCELLENT/GOOD
        - Score: >= 40 (>= 50 for US stocks)
        - Regime: Must match direction
        - Volume filter from SMART A3
        - Efficiency Ratio filter
        - Quantum exclusion from CON
        - Position sizing: CARVER ATR + Kelly + transitions
        """
        if not signal:
            return False, None, 1.0

        if signal.entry_quality not in ["EXCELLENT", "GOOD"]:
            return False, None, 1.0

        abs_score = abs(signal.score)
        region = get_region(symbol)

        # Score thresholds vary by region
        if region == "US":
            min_score = US_STOCK_MIN_SCORE  # 50
        else:
            min_score = 40  # Default for crypto and international

        if abs_score < min_score:
            return False, None, 1.0

        direction = "long" if signal.score > 0 else "short"

        # Regime filter (stocks only)
        if not is_crypto:
            if direction == "long" and regime == "BEAR":
                return False, None, 1.0
            if direction == "short" and regime == "BULL":
                return False, None, 1.0

        # Quantum exclusion (from CON)
        if symbol in QUANTUM_SYMBOLS:
            return False, None, 1.0

        # Volume filter (from SMART A3)
        vol_mult = 0.8 if is_crypto else 1.3
        if "Volume" in df.columns and len(df) >= 21:
            vol = df["Volume"].values
            avg_vol = np.mean(vol[-21:-1])
            if avg_vol > 0 and vol[-1] < avg_vol * vol_mult:
                return False, None, 1.0

        # Efficiency Ratio filter
        er = calculate_efficiency_ratio(df["Close"].values)
        if (
            region == "US"
            and er < US_STOCK_MIN_ER
            or is_crypto
            and er < 0.10
            or er < MIN_EFFICIENCY_RATIO
        ):
            return False, None, 1.0

        # Position sizing: CARVER Kelly + regime transitions
        kelly = self._calculate_kelly("MAX")
        size_mult = kelly / CARVER_KELLY_FRACTION if CARVER_KELLY_FRACTION > 0 else 1.0

        # Regime transition
        transition = self._detect_transition_state(df, regime)
        if "LATE" in transition:
            size_mult *= 0.5
        elif regime == "NEUTRAL":
            size_mult *= 0.7

        return True, direction, max(0.3, min(size_mult, 1.2))

    # =========================================================================
    # UNIFIED ENTRY DISPATCH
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
    ) -> Tuple[bool, str, float]:
        if pf_name == "CONSERVATIVE":
            return self._check_entry_conservative(signal, symbol, regime, is_crypto)
        elif pf_name == "HYBRID":
            return self._check_entry_hybrid(signal, df, regime, is_crypto)
        elif pf_name == "SMART":
            return self._check_entry_smart(signal, df, regime, is_crypto)
        elif pf_name == "CARVER":
            return self._check_entry_carver(signal, df, regime, is_crypto)
        elif pf_name == "MAX":
            return self._check_entry_max(signal, symbol, df, regime, atr_val, is_crypto)
        return False, None, 1.0

    # =========================================================================
    # TRANSITION DETECTION
    # =========================================================================

    def _detect_transition_state(self, df: pd.DataFrame, regime: str) -> str:
        if len(df) < 50:
            return f"{regime}_ESTABLISHED"
        try:
            close = df["Close"].iloc[-1]
            sma20 = df["Close"].rolling(20).mean().iloc[-1]

            delta = df["Close"].diff()
            gain = delta.where(delta > 0, 0).rolling(14).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
            loss_clean = loss.replace(0, np.nan)
            rs = gain / loss_clean
            rsi = (100 - (100 / (1 + rs))).iloc[-1]

            if pd.isna(rsi):
                rsi = 50

            if regime == "BULL":
                if rsi > 70 or close > sma20 * 1.05:
                    return "BULL_LATE"
            elif regime == "BEAR" and (rsi < 30 or close < sma20 * 0.95):
                return "BEAR_LATE"

            return f"{regime}_ESTABLISHED"
        except Exception:
            return f"{regime}_ESTABLISHED"

    # =========================================================================
    # KELLY CALCULATION
    # =========================================================================

    def _calculate_kelly(self, portfolio_name: str) -> float:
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
        b = min(b, 20.0)

        kelly = (win_rate * b - (1 - win_rate)) / b
        half_kelly = kelly / 2

        return max(CARVER_KELLY_FRACTION, min(CARVER_KELLY_MAX, half_kelly))

    # =========================================================================
    # EXIT LOGIC
    # =========================================================================

    def _should_do_partial_exit(self, pos: Position) -> bool:
        """A1 partial exit: SMART, MAX, and HYBRID-crypto."""
        if pos.portfolio in ["SMART", "MAX"]:
            return True
        return bool(pos.portfolio == "HYBRID" and pos.is_crypto)

    def _check_exit(
        self, pos: Position, price: float, bar: int, atr_val: float, signal=None
    ) -> Tuple[bool, str, float, float]:
        pnl_pct = pos.unrealized_pct(price)
        trail_mult = self._get_trail_mult(pos.symbol)
        partial_shares = 0.0

        # A1: Partial exit
        if self._should_do_partial_exit(pos) and not pos.partial_exit_done:
            if pnl_pct >= SMART_PARTIAL_EXIT_PCT * 100:
                partial_shares = pos.shares * 0.5
                pos.shares -= partial_shares
                pos.partial_exit_done = True
                self.results[pos.portfolio].partial_exits += 1

        # A4: Time exit for SMART, MAX-crypto, and HYBRID-crypto
        if pos.portfolio == "MAX" and pos.is_crypto:
            max_hold = MAX_CRYPTO_HOLD_HOURS
        else:
            max_hold = SMART_MAX_HOLD_BARS

        if (
            pos.portfolio in ["SMART", "MAX"]
            or (pos.portfolio == "HYBRID" and pos.is_crypto)
        ) and (bar - pos.entry_bar) >= max_hold:
            return True, "time_exit", price, partial_shares

        # Breakeven
        if not pos.at_breakeven and pnl_pct >= BREAKEVEN_PCT * 100:
            pos.at_breakeven = True
            pos.trailing_stop = pos.entry_price

        # Tiered trailing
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
                # Signal-aware trailing for HYBRID, SMART, CARVER, MAX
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

    # =========================================================================
    # CLOSE POSITION
    # =========================================================================

    def _close_position(
        self,
        pos: Position,
        exit_price: float,
        bar: int,
        reason: str,
        partial_shares: float = 0.0,
    ):
        shares = partial_shares if partial_shares > 0 else pos.shares

        if pos.direction == "long":
            gross = (exit_price - pos.entry_price) * shares
        else:
            gross = (pos.entry_price - exit_price) * shares

        # Realistic commission
        entry_comm = get_commission_cost(pos.symbol, pos.entry_price, shares)
        exit_comm = get_commission_cost(pos.symbol, exit_price, shares)
        fees = entry_comm + exit_comm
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
            region=pos.region,
        )

        self.equity[pos.portfolio] += net_pnl
        self.results[pos.portfolio].trades.append(trade)

        # Update Kelly stats for MAX and CARVER
        if pos.portfolio in self.kelly_stats:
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

    # =========================================================================
    # RUN SYMBOL
    # =========================================================================

    def _run_symbol(self, symbol: str, interval: str):
        df = self._fetch_data(symbol, interval)
        if df is None:
            self.symbols_failed.append(symbol)
            print(f"  {symbol}: FAILED to fetch data")
            return

        is_crypto = "-USD" in symbol
        region = get_region(symbol)
        self.symbols_loaded += 1
        print(f"  {symbol} ({region}): {len(df)} bars, interval={interval}")

        atr_values = calculate_atr(
            df["High"].values, df["Low"].values, df["Close"].values, 14
        )

        for i in range(50, len(df)):
            price = df["Close"].iloc[i]
            if np.isnan(price) or price <= 0:
                continue

            atr_val = (
                atr_values[i]
                if i < len(atr_values) and not np.isnan(atr_values[i])
                else (df["High"].iloc[i] - df["Low"].iloc[i])
            )
            if atr_val <= 0:
                atr_val = price * 0.02  # Fallback: 2% of price

            df_slice = df.iloc[: i + 1].copy()
            regime = detect_regime(df_slice["Close"].values)

            # Generate signal
            unified_signal = None
            try:
                unified_signal = self.unified.generate_signal(df_slice, symbol)
            except Exception:
                pass

            # Check exits first
            for pf_name in self.PORTFOLIO_NAMES:
                pf_positions = self.positions[pf_name]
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
            for pf_name in self.PORTFOLIO_NAMES:
                if symbol in self.positions[pf_name]:
                    continue
                if len(self.positions[pf_name]) >= MAX_POSITIONS:
                    continue
                if i < self.cooling_until[pf_name]:
                    continue

                # Position limits for MAX
                if pf_name == "MAX":
                    if is_crypto:
                        crypto_count = sum(
                            1 for s in self.positions[pf_name] if "-USD" in s
                        )
                        if crypto_count >= MAX_CRYPTO_POSITIONS:
                            continue
                    if region == "US":
                        us_count = sum(
                            1 for s in self.positions[pf_name] if get_region(s) == "US"
                        )
                        if us_count >= MAX_US_STOCK_POSITIONS:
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
                    if pf_name in ["MAX", "CARVER"]:
                        # CARVER ATR-based sizing
                        risk_amount = self.equity[pf_name] * CARVER_ATR_RISK_PCT
                        stop_distance = atr_val * CARVER_ATR_MULTIPLIER
                        if stop_distance > 0:
                            base_shares = risk_amount / stop_distance
                            kelly = self._calculate_kelly(pf_name)
                            shares = (
                                base_shares
                                * (kelly / CARVER_KELLY_FRACTION)
                                * size_mult
                            )
                            max_val = self.equity[pf_name] * CARVER_MAX_POSITION_PCT
                            shares = min(shares, max_val / price)
                        else:
                            shares = 0
                    else:
                        base_pct = MAX_POSITION_PCT
                        shares = (self.equity[pf_name] * base_pct * size_mult) / price

                    if shares <= 0 or shares * price < 10:  # Minimum $10 position
                        continue

                    # ATR-based stop and target
                    atr_mult = (
                        CARVER_ATR_MULTIPLIER if pf_name in ["MAX", "CARVER"] else 2.0
                    )
                    if direction == "long":
                        stop = price - (atr_mult * atr_val)
                        target = price + (3 * atr_val)
                    else:
                        stop = price + (atr_mult * atr_val)
                        target = price - (3 * atr_val)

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
                        region=region,
                        trailing_stop=stop,
                    )

        # Close remaining positions at end
        last_price = df["Close"].iloc[-1]
        last_bar = len(df) - 1
        for pf_name in self.PORTFOLIO_NAMES:
            if symbol in self.positions[pf_name]:
                self._close_position(
                    self.positions[pf_name][symbol], last_price, last_bar, "end"
                )
                del self.positions[pf_name][symbol]

    # =========================================================================
    # RUN ALL
    # =========================================================================

    def run(self):
        start_time = time.time()

        print(f"\n{'='*100}")
        print(
            "IMPROVED MAX PORTFOLIO BACKTEST - Full Universe with International Stocks"
        )
        print(f"{'='*100}")
        print(f"Crypto: {len(CRYPTO_SYMBOLS)} symbols (4H)")
        print(f"US Stocks: {len(US_STOCK_SYMBOLS)} symbols (1H)")
        print(f"European: {len(EU_STOCK_SYMBOLS)} symbols (4H)")
        print(f"Asian: {len(ASIAN_STOCK_SYMBOLS)} symbols (1H)")
        total = (
            len(CRYPTO_SYMBOLS)
            + len(US_STOCK_SYMBOLS)
            + len(EU_STOCK_SYMBOLS)
            + len(ASIAN_STOCK_SYMBOLS)
        )
        print(f"Total: {total} symbols | Period: {self.months} months")
        print(f"Portfolios: {', '.join(self.PORTFOLIO_NAMES)}")
        print(
            f"Config: CON score>={CONSERVATIVE_MIN_SCORE}, HYB>={HYBRID_MIN_SCORE}, "
            f"SMART>={SMART_MIN_SCORE}, CARVER>={CARVER_MIN_SCORE}"
        )
        print(
            f"SMART A2 (momentum_bars): {SMART_A2_MOMENTUM_BARS} {'(disabled)' if SMART_A2_MOMENTUM_BARS == 0 else '(enabled)'}"
        )
        print(f"SMART A5 (dynamic_sizing): {SMART_A5_DYNAMIC_SIZING}")
        print(f"{'='*100}\n")

        # Run crypto (4H)
        print("--- CRYPTO (4H) ---")
        for symbol in CRYPTO_SYMBOLS:
            self._run_symbol(symbol, "4h")

        # Run US stocks (1H)
        print("\n--- US STOCKS (1H) ---")
        for symbol in US_STOCK_SYMBOLS:
            self._run_symbol(symbol, "1h")

        # Run European stocks (4H)
        print("\n--- EUROPEAN STOCKS (4H) ---")
        for symbol in EU_STOCK_SYMBOLS:
            self._run_symbol(symbol, "4h")

        # Run Asian stocks (1H)
        print("\n--- ASIAN STOCKS (1H) ---")
        for symbol in ASIAN_STOCK_SYMBOLS:
            self._run_symbol(symbol, "1h")

        # Update final equity
        for name, result in self.results.items():
            result.equity = self.equity[name]

        elapsed = time.time() - start_time
        print(f"\nBacktest completed in {elapsed:.1f}s")
        print(f"Symbols loaded: {self.symbols_loaded}/{total}")
        if self.symbols_failed:
            print(f"Failed: {', '.join(self.symbols_failed)}")

    # =========================================================================
    # RESULTS PRINTING
    # =========================================================================

    def print_results(self):
        print(f"\n{'='*130}")
        print("BACKTEST RESULTS - 5 PORTFOLIO COMPARISON")
        print(f"{'='*130}\n")

        # Main summary table
        header = (
            f"{'Portfolio':<14} {'Trades':>6} {'WR%':>7} {'P&L':>10} "
            f"{'AvgTrade':>9} {'AvgWin':>9} {'AvgLoss':>9} "
            f"{'MaxDD':>7} {'Sharpe':>7} {'PF':>6} {'Equity':>10}"
        )
        print(header)
        print("-" * 130)

        sorted_results = sorted(
            self.results.values(), key=lambda x: x.total_pnl, reverse=True
        )

        for r in sorted_results:
            sharpe = r.sharpe_ratio()
            pf = r.profit_factor()
            pf_str = f"{pf:.2f}" if pf != float("inf") else "Inf"
            print(
                f"{r.name:<14} {len(r.trades):>6} {r.win_rate():>6.1f}% ${r.total_pnl:>9,.0f} "
                f"${r.avg_trade():>8,.1f} ${r.avg_win():>8,.1f} ${r.avg_loss():>8,.1f} "
                f"{r.max_drawdown():>6.1f}% {sharpe:>7.2f} {pf_str:>6} ${r.equity:>9,.0f}"
            )

        # Region breakdown
        print(f"\n{'='*130}")
        print("REGION BREAKDOWN")
        print(f"{'='*130}\n")

        regions = ["CRYPTO", "US", "EUROPE", "ASIA"]
        f"{'Portfolio':<14} " + " | ".join(
            f"{'Trades':>5} {'WR%':>5} {'P&L':>8}" for _ in regions
        )
        region_labels = "              " + " | ".join(f"  {r:^16}" for r in regions)
        print(region_labels)
        print(
            f"{'Portfolio':<14} "
            + " | ".join(f"{'#':>5} {'WR%':>5} {'P&L':>8}" for _ in regions)
        )
        print("-" * 130)

        for r in sorted_results:
            parts = []
            for region in regions:
                trades = r.trades_by_region(region)
                n = len(trades)
                wr = r.win_rate(trades) if trades else 0.0
                pnl = sum(t.pnl for t in trades)
                parts.append(f"{n:>5} {wr:>4.0f}% ${pnl:>7,.0f}")
            print(f"{r.name:<14} " + " | ".join(parts))

        # International vs US comparison
        print(f"\n{'='*130}")
        print("INTERNATIONAL vs US STOCKS COMPARISON")
        print(f"{'='*130}\n")

        print(
            f"{'Portfolio':<14} {'IntlTrades':>10} {'IntlWR%':>8} {'IntlP&L':>10} "
            f"{'USTrades':>9} {'USWR%':>7} {'USP&L':>9} {'Intl-US':>10}"
        )
        print("-" * 100)

        for r in sorted_results:
            intl = r.intl_trades
            us = r.us_trades
            intl_n = len(intl)
            us_n = len(us)
            intl_wr = r.win_rate(intl) if intl else 0.0
            us_wr = r.win_rate(us) if us else 0.0
            intl_pnl = sum(t.pnl for t in intl)
            us_pnl = sum(t.pnl for t in us)
            diff = intl_pnl - us_pnl
            print(
                f"{r.name:<14} {intl_n:>10} {intl_wr:>7.1f}% ${intl_pnl:>9,.0f} "
                f"{us_n:>9} {us_wr:>6.1f}% ${us_pnl:>8,.0f} ${diff:>9,.0f}"
            )

        # Exit reason breakdown
        print(f"\n{'='*130}")
        print("EXIT REASON BREAKDOWN")
        print(f"{'='*130}\n")

        for r in sorted_results:
            if not r.trades:
                continue
            reasons = {}
            for t in r.trades:
                reasons[t.exit_reason] = reasons.get(t.exit_reason, 0) + 1
            reason_str = ", ".join(
                f"{k}={v}" for k, v in sorted(reasons.items(), key=lambda x: -x[1])
            )
            print(f"  {r.name:<14} {reason_str}")

        # Feature usage
        print(f"\n{'='*130}")
        print("FEATURE USAGE")
        print(f"{'='*130}\n")

        for r in sorted_results:
            print(
                f"  {r.name:<14} Partial exits (A1): {r.partial_exits}, "
                f"Trailing resets (signal-aware): {r.trailing_resets}"
            )

        # Winner
        print(f"\n{'='*130}")
        winner = sorted_results[0]
        print(
            f"WINNER: {winner.name} with ${winner.total_pnl:,.2f} P&L, "
            f"{winner.win_rate():.1f}% WR, {winner.max_drawdown():.1f}% MaxDD"
        )
        print(f"{'='*130}\n")

        # Config reminder
        print("CONFIG USED:")
        print(f"  Initial capital: ${INITIAL_CAPITAL:,.0f} per portfolio")
        print(f"  Max positions: {MAX_POSITIONS}")
        print(f"  Breakeven: {BREAKEVEN_PCT*100:.2f}%")
        print(f"  ATR trailing: stocks={ATR_TRAIL_STOCK}x, crypto={ATR_TRAIL_CRYPTO}x")
        print(
            f"  Tiered trailing: {'ENABLED' if TIERED_ENABLED else 'DISABLED'} "
            f"(tier1={TIERED_TIER1_PROFIT_PCT}%/{TIERED_TIER1_MULTIPLIER}x, "
            f"tier2={TIERED_TIER2_PROFIT_PCT}%/{TIERED_TIER2_MULTIPLIER}x)"
        )
        print(
            f"  Commission: crypto={COMMISSION_CRYPTO*100:.2f}%, "
            f"stocks=${COMMISSION_STOCK}/share (min ${COMMISSION_STOCK_MIN})"
        )
        print(
            f"  CARVER ATR risk: {CARVER_ATR_RISK_PCT*100:.2f}%, "
            f"ATR mult: {CARVER_ATR_MULTIPLIER}x, Kelly default: {CARVER_KELLY_FRACTION}"
        )
        print(
            f"  SMART: A1={SMART_PARTIAL_EXIT_PCT*100:.1f}% partial, "
            f"A2={SMART_A2_MOMENTUM_BARS} bars (0=off), A5={'ON' if SMART_A5_DYNAMIC_SIZING else 'OFF'}"
        )


def main():
    parser = argparse.ArgumentParser(description="Improved MAX Portfolio Backtest")
    parser.add_argument(
        "--months",
        type=int,
        default=12,
        help="Months of data to backtest (default: 12)",
    )
    parser.add_argument("--quick", action="store_true", help="Quick test with 3 months")
    args = parser.parse_args()

    months = 3 if args.quick else args.months

    bt = ImprovedMaxBacktester(months=months)
    bt.run()
    bt.print_results()


if __name__ == "__main__":
    main()
