#!/usr/bin/env python3
"""
Paper Trader V4 - Multi-Portfolio Comparison (Core-Based)

Refactored from V3 to use src/core/ for ALL trading logic:
- Position/Trade types from src.core.types
- Commission calculation from src.core.commission
- Exit logic from src.core.exit_engine
- Entry filters from src.core.entry_filters
- Position sizing from src.core.position_sizer
- Kelly criterion from src.core.kelly
- Symbol classification from src.core.symbol_classifier
- Trading config from src.core.trading_config

V3 remains untouched in production. V4 uses separate data files.

Portfolios: CONSERVATIVE, HYBRID, SMART, CARVER
"""

import argparse
import atexit
import json
import logging
import os
import shutil
import signal
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from enum import Enum
from logging.handlers import RotatingFileHandler
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf  # Kept for edge cases (VIX, correlation) - main data uses HybridFetcher

# Load .env for Telegram credentials
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).parent / ".env")
except ImportError:
    pass  # dotenv not installed, assume env vars are set

# File locking for state file (REQUIRED for safe concurrent access)
try:
    import filelock

    FILE_LOCK_AVAILABLE = True
except ImportError:
    FILE_LOCK_AVAILABLE = False
    import warnings

    warnings.warn(
        "filelock package not installed! State file corruption may occur. "
        "Install with: pip install filelock",
        RuntimeWarning,
        stacklevel=2,
    )

# Core imports - ALL trading logic delegated to src.core
# Infrastructure imports (SAME as v3 - these handle I/O)
from src.calendar.trading_calendar import TradingCalendar
from src.config import get_config
from src.core import (
    PortfolioSnapshot,
    Position,
    Trade,
    TradingConfig,
    calculate_carver_size,
    calculate_commission,
    calculate_smart_size,
    can_enter_carver,
    can_enter_conservative,
    can_enter_hybrid,
    can_enter_smart,
    check_smart_partial_exit,
    evaluate_exit,
    get_transition_multiplier,
    is_asian,
    is_crypto,
    is_european,
    is_leveraged_etf,
    is_us_stock,
)
from src.core.symbol_classifier import is_emerging
from src.market_data.hybrid_fetcher import HybridFetcher, get_hybrid_fetcher
from src.regime.market_regime import MarketRegimeDetector, SectorRegimeDetector
from src.risk.circuit_breaker import BreakerTrip, CircuitBreakerManager
from src.signals.unified_scorer import UnifiedSignalScorer
from src.signals.validation import is_valid_signal, validate_signal
from src.utils.automation import ConfigWatcher, get_adaptive_atr_multiplier
from src.utils.file_io import append_jsonl, atomic_write_json, safe_write_json
from src.utils.notification_queue import (
    add_cooling_expired_notification,
    add_cooling_notification,
    add_entry_notification,
    add_exit_notification,
    add_manual_close_notification,
    add_partial_exit_notification,
)
from src.utils.price_fetcher import PriceFetcher, get_price_fetcher

# =============================================================================
# LOGGING SETUP (v4 log file)
# =============================================================================

Path("logs").mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# Rotating file handler - v4 uses its own log file
_log_file = "logs/paper_trader_v4.log"
_log_max_bytes = 5 * 1024 * 1024  # 5MB default
_log_backup_count = 3
try:
    from src.config import get_config as _get_log_config

    _log_cfg = _get_log_config()
    _log_max_bytes = _log_cfg.logging.max_size_mb * 1024 * 1024
    _log_backup_count = _log_cfg.logging.backup_count
except Exception as e:
    print(f"WARNING: Config load failed, using defaults: {e}")
    logging.warning(f"Config load failed, using defaults: {e}")

file_handler = RotatingFileHandler(
    _log_file, maxBytes=_log_max_bytes, backupCount=_log_backup_count, encoding="utf-8"
)
file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
logging.getLogger().addHandler(file_handler)

# =============================================================================
# NON-TRADING INFRASTRUCTURE CONSTANTS (paths, timing, symbol sets, daemon settings)
# =============================================================================
# WHY TWO CONFIG SOURCES?
# -----------------------
# 1. `_cfg` (get_config()) - Module-level, loaded at import time for:
#    - File paths (STATE_FILE, HEARTBEAT_FILE, etc.)
#    - Logging settings (loaded before class instantiation)
#    - Daemon/infrastructure settings (cleanup intervals, heartbeat, etc.)
#    - Symbol sets and constants needed before PaperTraderV4.__init__
#
# 2. `self.config` (TradingConfig) - Instance-level, type-safe config for:
#    - All TRADING logic (entry thresholds, exit rules, position limits)
#    - Used by src/core/* modules (exit_engine, entry_filters, position_sizer)
#    - Immutable/frozen dataclass for safety
#
# RULE: Inside methods, use self.config for trading decisions.
#       Use _cfg only for infrastructure (daemon, file I/O, logging).
# =============================================================================

_cfg = get_config()

# --- V4 FILE PATHS (separate from v3 for coexistence) ---
STATE_FILE = Path("data/paper_trading_v4.json")
HEARTBEAT_FILE = Path("data/heartbeat_v4.json")
DECISIONS_FILE = Path("data/v4_decisions.jsonl")
SIGNALS_FILE = Path("data/v4_signals.json")
KILL_SWITCH_FILE = _cfg.paths.kill_switch_file

# --- Timing / operational constants (not trading logic) ---
HEARTBEAT_INTERVAL = _cfg.daemon.heartbeat_interval_seconds
PRICE_CACHE_TTL = _cfg.timing.price_cache_seconds

_timing_cfg = _cfg._raw.get("timing", {})
FILE_LOCK_TIMEOUT = _timing_cfg.get("file_lock_timeout", 10)
THREAD_TIMEOUT = _timing_cfg.get("thread_timeout", 10)
CORRELATION_CACHE_TTL = _timing_cfg.get("correlation_cache_seconds", 300)

_constants_cfg = _cfg._raw.get("constants", {})
BATCH_TIMEOUT = _constants_cfg.get("batch_timeout_seconds", 180)

_indicators_cfg = _cfg._raw.get("indicators", {})
VOLUME_AVG_BARS = _indicators_cfg.get("volume_avg_bars", 21)
MIN_TREND_BARS = _indicators_cfg.get("min_trend_bars", 50)

# Sleep durations (from config)
KILL_SWITCH_SLEEP_SECONDS = _cfg.timing.kill_switch_sleep_seconds
EMERGENCY_HALT_SLEEP_SECONDS = _cfg.timing.emergency_halt_sleep_seconds

# Trading days per year
TRADING_DAYS_PER_YEAR = _cfg.constants.trading_days_per_year

# VIX position multipliers (operational, not entry logic)
_vix_cfg = _cfg._raw.get("vix_thresholds", {})
VIX_ELEVATED_POSITION_MULT = _vix_cfg.get("elevated_position_mult", 0.50)
VIX_HIGH_POSITION_MULT = _vix_cfg.get("high_position_mult", 0.25)

# Correlation filter settings (I/O-dependent, not in core)
_risk_cfg = _cfg._raw.get("risk", {})
MIN_CORRELATION_DATA_POINTS = _risk_cfg.get("min_correlation_data_points", 20)
MIN_CORRELATION_COMBINED = _risk_cfg.get("min_correlation_combined", 10)

# Schema versioning for state file migrations (P3-6)
# Increment when state file structure changes
CURRENT_SCHEMA_VERSION = 2

# Cooldown minutes (from config)
REOPEN_COOLDOWN_MINUTES = _cfg.timing.cooldown_minutes

# Sector limits (for passing to core entry_filters)
MAX_PER_SECTOR = _cfg.sector_limits.max_per_sector
MAX_QUANTUM = _cfg.sector_limits.max_quantum
MAX_LEVERAGED_ETFS = _cfg.sector_limits.max_leveraged

# =============================================================================
# SYMBOL CLASSIFICATIONS (shared constants, used by I/O wrappers)
# =============================================================================

INVERSE_ETFS = {"TZA", "SOXS", "LABD", "SPXS", "SDOW", "TECS", "FAZ", "ERY", "YANG"}
BULL_ETFS = {"LABU", "SOXL", "TQQQ", "SPXL", "UDOW", "TECL", "FAS", "YINN"}
LEVERAGED_ETFS = set(_cfg.leveraged_etfs)

_excluded_cfg = _cfg._raw.get("excluded_symbols", {})
EXCLUDED_QUANTUM = set(
    _excluded_cfg.get("quantum", ["IONQ", "RGTI", "QBTS", "ARQQ", "QUBT"])
)
EXCLUDED_CRYPTO = set(_excluded_cfg.get("crypto", ["DOGE-USD", "GALA-USD", "ETC-USD"]))
EXCLUDED_SYMBOLS = EXCLUDED_QUANTUM | EXCLUDED_CRYPTO
QUANTUM_SYMBOLS = EXCLUDED_QUANTUM  # Legacy alias

SECTOR_MAP = {
    "IONQ": "quantum",
    "RGTI": "quantum",
    "QBTS": "quantum",
    "ARQQ": "quantum",
    "QUBT": "quantum",
    "JDST": "gold_miners",
    "DUST": "gold_miners",
    "LABD": "biotech",
    "LABU": "biotech",
    "SOXS": "semiconductors",
    "SOXL": "semiconductors",
}

EUROPEAN_SYMBOLS = {
    "HSBA.L",
    "BA.L",
    "RIO.L",
    "BARC.L",
    "RR.L",
    "LLOY.L",
    "RWE.DE",
    "SAN.MC",
    "TEF.MC",
    "BBVA.MC",
    "IBE.MC",
    "BNP.PA",
    "ENEL.MI",
    "UCG.MI",
}
ASIAN_SYMBOLS = {"9988.HK", "0700.HK", "BABA", "JD", "PDD", "BIDU"}
EMERGING_SYMBOLS = {
    "GGAL.BA",
    "BMA.BA",
    "TXAR.BA",
    "GGAL",
    "YPF",
    "BMA",
    "SQM-B.SN",
    "COPEC.SN",
    "MTN.JO",
    "GOLD",
    "GFI",
    "HMY",
    "FMG.AX",
    "FMX",
    "NU",
    "VALE",
    "SCCO",
}

# =============================================================================
# CURRENCY CONVERSION FOR INTERNATIONAL STOCKS (2026-02-04)
# =============================================================================
# Yahoo Finance returns prices in local currency. We need to convert to USD
# for position sizing. These are approximate rates - updated periodically.
# Rates represent: 1 local currency unit = X USD

# Last updated: 2026-02-06. Review quarterly or when position sizing seems off.
CURRENCY_TO_USD = {
    # Japanese Yen (1 JPY ≈ 0.0067 USD at ~150 JPY/USD)
    ".T": 0.0067,
    # Hong Kong Dollar (1 HKD ≈ 0.128 USD at ~7.8 HKD/USD)
    ".HK": 0.128,
    # British Pence - .L stocks are in pence! (1 pence = 0.01 GBP ≈ 0.0127 USD)
    ".L": 0.0127,
    # Euro (1 EUR ≈ 1.08 USD)
    ".PA": 1.08,  # Paris
    ".DE": 1.08,  # Germany (Frankfurt)
    ".MI": 1.08,  # Milan
    ".MC": 1.08,  # Madrid
    ".AS": 1.08,  # Amsterdam
    # Swiss Franc (1 CHF ≈ 1.12 USD — distinct from EUR)
    ".SW": 1.12,
    # Singapore Dollar (1 SGD ≈ 0.74 USD)
    ".SI": 0.74,
    # Indian Rupee (1 INR ≈ 0.012 USD at ~83 INR/USD)
    ".NS": 0.012,
    # Korean Won (1 KRW ≈ 0.00077 USD at ~1300 KRW/USD)
    ".KS": 0.00077,
    # Australian Dollar (1 AUD ≈ 0.65 USD)
    ".AX": 0.65,
    # South African Rand (1 ZAR ≈ 0.055 USD at ~18 ZAR/USD)
    ".JO": 0.055,
    # Chilean Peso (1 CLP ≈ 0.0011 USD at ~900 CLP/USD)
    ".SN": 0.0011,
    # Argentine Peso (volatile - 1 ARS ≈ 0.001 USD)
    ".BA": 0.001,
}


def get_price_in_usd(price: float, symbol: str) -> float:
    """Convert local currency price to USD for position sizing.

    Args:
        price: Price in local currency (from Yahoo Finance)
        symbol: Stock symbol with exchange suffix (e.g., 8306.T, HSBA.L)

    Returns:
        Price converted to USD
    """
    # Find matching suffix
    for suffix, rate in CURRENCY_TO_USD.items():
        if symbol.endswith(suffix):
            return price * rate
    # Default: assume USD (US stocks, crypto, ADRs)
    return price


SECTOR_CORRELATIONS = {
    "JDST": {"underlying": "GLD", "correlation": -1, "sector": "gold_miners"},
    "DUST": {"underlying": "GLD", "correlation": -1, "sector": "gold_miners"},
    "LABD": {"underlying": "XBI", "correlation": -1, "sector": "biotech"},
    "LABU": {"underlying": "XBI", "correlation": 1, "sector": "biotech"},
    "SOXS": {"underlying": "SMH", "correlation": -1, "sector": "semiconductors"},
    "SOXL": {"underlying": "SMH", "correlation": 1, "sector": "semiconductors"},
}

FLOAT_EPSILON = 0.0001

# =============================================================================
# MAX PORTFOLIO SETTINGS (CPCV Optimized - differentiated crypto vs stock)
# =============================================================================
_max_cfg = _cfg._raw.get("max", {})
MAX_ENABLED = _max_cfg.get("enabled", True)
_max_entry = _max_cfg.get("entry", {})

# Crypto entry settings with dynamic R:R
_max_crypto_entry = _max_entry.get("crypto", {})
MAX_CRYPTO_MIN_SCORE = _max_crypto_entry.get("min_score", 45)
MAX_CRYPTO_DYNAMIC_RR = _max_crypto_entry.get("dynamic_rr", True)
MAX_CRYPTO_RR_HIGH = _max_crypto_entry.get("rr_high_vol", 2.0)
MAX_CRYPTO_RR_NORMAL = _max_crypto_entry.get("rr_normal_vol", 1.5)
MAX_CRYPTO_RR_LOW = _max_crypto_entry.get("rr_low_vol", 1.2)
MAX_CRYPTO_MIN_RR = _max_crypto_entry.get("min_rr_ratio", 1.2)  # Fallback

# Stock entry settings with dynamic R:R
_max_stock_entry = _max_entry.get("stock", {})
MAX_STOCK_MIN_SCORE = _max_stock_entry.get("min_score", 50)
MAX_STOCK_DYNAMIC_RR = _max_stock_entry.get("dynamic_rr", True)
MAX_STOCK_RR_HIGH = _max_stock_entry.get("rr_high_vol", 2.5)
MAX_STOCK_RR_NORMAL = _max_stock_entry.get("rr_normal_vol", 2.0)
MAX_STOCK_RR_LOW = _max_stock_entry.get("rr_low_vol", 1.5)
MAX_STOCK_MIN_RR = _max_stock_entry.get("min_rr_ratio", 1.5)  # Fallback
_max_trailing = _max_cfg.get("trailing", {})
MAX_ATR_TRAIL_CRYPTO = _max_trailing.get("crypto", 1.5)
MAX_ATR_TRAIL_STOCK = _max_trailing.get("stock", 2.5)
_max_be = _max_cfg.get("breakeven", {})
MAX_BREAKEVEN_CRYPTO = _max_be.get("crypto_pct", 1.25) / 100.0
MAX_BREAKEVEN_STOCK = _max_be.get("stock_pct", 1.25) / 100.0
_max_pe = _max_cfg.get("partial_exit", {})
MAX_PARTIAL_CRYPTO = _max_pe.get("crypto_pct", 2.0) / 100.0
MAX_PARTIAL_STOCK = _max_pe.get("stock_pct", 1.5) / 100.0
MAX_PARTIAL_FRACTION = _max_pe.get("exit_fraction", 0.5)
_max_time = _max_cfg.get("time_exit", {})
MAX_CRYPTO_HOLD_HOURS = _max_time.get("crypto_max_hold_hours", 24)
MAX_STOCK_HOLD_HOURS = _max_time.get("stock_max_hold_hours", 48)


def _reload_module_config() -> None:
    """Reload the module-level _cfg variable during config hot-reload.

    This is a module-level function (not a method) so that the `global _cfg`
    statement is valid. Python 3.11+ raises SyntaxError if `global` is used
    inside a class method for a name already referenced at module scope.
    """
    global _cfg
    _cfg = get_config(reload=True)


# =============================================================================
# ENUMS
# =============================================================================


class SignalQuality(Enum):
    """Signal quality levels for type-safe comparisons."""

    EXCELLENT = "EXCELLENT"
    GOOD = "GOOD"
    FAIR = "FAIR"
    POOR = "POOR"
    UNKNOWN = ""

    @classmethod
    def from_string(cls, value: str) -> "SignalQuality":
        """Convert string to SignalQuality, defaulting to UNKNOWN."""
        try:
            return cls(value.upper() if value else "")
        except ValueError:
            return cls.UNKNOWN


# =============================================================================
# PORTFOLIO CLASS (uses core Position/Trade types)
# =============================================================================


class Portfolio:
    """Manages a single portfolio with positions and trades.

    Uses src.core.types.Position and src.core.types.Trade directly.
    No inline dataclasses - all types come from core.
    """

    def __init__(self, name: str, initial_capital: float = 10000.0):
        if initial_capital <= 0:
            raise ValueError(f"Initial capital must be positive, got {initial_capital}")
        self.name = name
        self.initial_capital = initial_capital
        self.cash = initial_capital
        self.positions: dict[str, Position] = {}
        self.trades: list[Trade] = []
        self.peak_equity = initial_capital
        self.total_commissions = 0.0
        self.recently_closed: dict[str, datetime] = {}
        # Cooling period after consecutive losses (B2 risk management)
        self.consecutive_losses: int = 0
        self.cooling_until: datetime | None = None
        # B4: Daily loss limit tracking
        self.day_start_equity: float = initial_capital
        self.day_start_date: str = datetime.now().strftime("%Y-%m-%d")

    def get_equity(self) -> float:
        """Calculate total equity including position P&L."""
        positions_value = 0.0
        for p in self.positions.values():
            if p.direction == "long":
                positions_value += p.shares * p.current_price
            else:
                positions_value += p.shares * (2 * p.entry_price - p.current_price)
        return self.cash + positions_value

    def get_drawdown(self) -> float:
        equity = self.get_equity()
        if equity > self.peak_equity:
            self.peak_equity = equity
        if self.peak_equity > 0:
            return ((self.peak_equity - equity) / self.peak_equity) * 100
        return 0.0

    def count_by_type(self) -> dict[str, int]:
        """Count positions by market type using core classifiers."""
        counts = {
            "stock": 0,
            "crypto": 0,
            "leveraged": 0,
            "us_stock": 0,
            "international": 0,
        }
        for symbol in self.positions:
            if is_crypto(symbol):
                counts["crypto"] += 1
            elif is_leveraged_etf(symbol, LEVERAGED_ETFS):
                counts["leveraged"] += 1
            elif (
                symbol in EUROPEAN_SYMBOLS
                or symbol in ASIAN_SYMBOLS
                or symbol in EMERGING_SYMBOLS
                or any(symbol.endswith(ext) for ext in [".BA", ".SN", ".JO", ".AX"])
            ):
                counts["international"] += 1
                counts["stock"] += 1
            else:
                counts["us_stock"] += 1
                counts["stock"] += 1
        return counts

    def get_sector_counts(self) -> dict[str, int]:
        counts = {}
        for symbol in self.positions:
            sector = SECTOR_MAP.get(symbol, "other")
            counts[sector] = counts.get(sector, 0) + 1
        return counts

    def to_dict(self) -> dict:
        """Convert to dict - IDENTICAL JSON schema as v3 for compatibility."""
        equity = self.get_equity()
        total_pnl = equity - self.initial_capital
        # Exclude partial exits from win/loss count to avoid inflating win rate
        full_trades = [t for t in self.trades if not getattr(t, "is_partial", False)]
        wins = sum(1 for t in full_trades if t.pnl >= 0)

        return {
            "name": self.name,
            "initial_capital": self.initial_capital,
            "equity": equity,
            "cash": self.cash,
            "total_pnl": total_pnl,
            "pnl_pct": (total_pnl / self.initial_capital) * 100
            if self.initial_capital
            else 0,
            "total_trades": len(self.trades),
            "wins": wins,
            "losses": len(full_trades) - wins,
            "win_rate": (wins / len(full_trades) * 100) if full_trades else 0,
            "max_drawdown": self.get_drawdown(),
            "total_commissions": self.total_commissions,
            "open_positions": len(self.positions),
            "consecutive_losses": self.consecutive_losses,
            "cooling_until": self.cooling_until.isoformat()
            if self.cooling_until
            else None,
            "peak_equity": self.peak_equity,
            "day_start_equity": self.day_start_equity,
            "day_start_date": self.day_start_date,
            "position_details": [
                {
                    "symbol": p.symbol,
                    "direction": p.direction,
                    "entry_price": p.entry_price,
                    "current_price": p.current_price,
                    "shares": p.shares,
                    "pnl": p.get_pnl(p.current_price) - p.entry_commission,
                    "pnl_pct": p.get_pnl_pct(p.current_price),
                    "stop_loss": p.stop_loss,
                    "trailing_stop": p.trailing_stop,
                    "target": p.target,
                    "entry_time": p.entry_time.isoformat() if p.entry_time else None,
                    "entry_commission": p.entry_commission,
                    "at_breakeven": p.at_breakeven,
                    "signal_quality": p.signal_quality,
                    "signal_score": p.signal_score,
                    "atr": p.atr,
                    "highest_price": p.highest_price,
                    "lowest_price": p.lowest_price,
                    "partial_exit_done": p.partial_exit_done,
                    "entry_volume_ratio": p.entry_volume_ratio,
                    "original_shares": p.original_shares,
                    "mae": p.mae,
                    "mfe": p.mfe,
                    "trailing_resets": p.trailing_resets,
                    "trailing_holds": p.trailing_holds,
                    "last_reset_time": p.last_reset_time.isoformat()
                    if p.last_reset_time
                    else None,
                }
                for p in self.positions.values()
            ],
            "trades_history": [
                {
                    "symbol": t.symbol,
                    "direction": t.direction,
                    "entry_price": t.entry_price,
                    "exit_price": t.exit_price,
                    "shares": t.shares,
                    "pnl": t.pnl,
                    "pnl_pct": t.pnl_pct,
                    "exit_reason": t.exit_reason,
                    "entry_time": t.entry_time.isoformat() if t.entry_time else None,
                    "exit_time": t.exit_time.isoformat() if t.exit_time else None,
                    "signal_quality": t.signal_quality,
                    "signal_score": t.signal_score,
                    "entry_commission": t.entry_commission,
                    "exit_commission": t.exit_commission,
                    "mae": t.mae,
                    "mfe": t.mfe,
                    "is_partial": t.is_partial,
                    "position_id": t.position_id,
                }
                for t in self.trades
            ],
            "recently_closed": {
                symbol: dt.isoformat() for symbol, dt in self.recently_closed.items()
            },
        }

    def to_snapshot(self, config: TradingConfig) -> PortfolioSnapshot:
        """Create a PortfolioSnapshot for passing to core entry filter functions."""
        counts = self.count_by_type()
        return PortfolioSnapshot(
            name=self.name,
            equity=self.get_equity(),
            cash=self.cash,
            num_positions=len(self.positions),
            num_crypto=counts.get("crypto", 0),
            num_stocks=counts.get("stock", 0),
            num_us_stocks=counts.get("us_stock", 0),
            num_international=counts.get("international", 0),
            num_leveraged=counts.get("leveraged", 0),
            open_symbols=list(self.positions.keys()),
            recent_trades=list(self.trades),
            recently_closed_symbols=dict(self.recently_closed.items()),
            peak_equity=self.peak_equity,
            consecutive_losses=self.consecutive_losses,
        )


# =============================================================================
# PAPER TRADER V4 CLASS
# =============================================================================


class PaperTraderV4:
    """Paper trader using src/core/ for all trading logic.

    Key difference from V3: all trading math (commission, exits, entry filters,
    position sizing, Kelly) is delegated to src.core modules. V4 only handles
    I/O, orchestration, and side effects (notifications, logging, state).
    """

    def __init__(
        self,
        initial_capital: float = 10000.0,
        config: TradingConfig | None = None,
        strategy: UnifiedSignalScorer | None = None,
        notifier: "TelegramNotifier | None" = None,
        logger_instance: logging.Logger | None = None,
        data_fetcher: HybridFetcher | None = None,
        price_fetcher: PriceFetcher | None = None,
        regime_detector: MarketRegimeDetector | None = None,
        sector_regime: SectorRegimeDetector | None = None,
        calendar: TradingCalendar | None = None,
        circuit_breaker: CircuitBreakerManager | None = None,
    ):
        """Initialize PaperTraderV4.

        All dependencies use constructor injection with sensible defaults.
        This improves testability by allowing mocks to be passed in tests.

        Args:
            initial_capital: Starting capital per portfolio
            config: TradingConfig instance (loads from config.yaml if None)
            strategy: Signal scoring strategy (defaults to UnifiedSignalScorer)
            notifier: Telegram notifier (defaults to TelegramNotifier)
            logger_instance: Logger for this trader (defaults to module logger)
            data_fetcher: HybridFetcher for market data (defaults to singleton)
            price_fetcher: PriceFetcher for price lookups (defaults to singleton)
            regime_detector: Market regime detector (defaults to new instance)
            sector_regime: Sector regime detector (defaults to new instance)
            calendar: Trading calendar (defaults to new instance)
            circuit_breaker: Circuit breaker manager (defaults to new instance)
        """
        # Dependency injection with defaults - all major dependencies are injectable
        self.config = config or TradingConfig.from_config_yaml()
        self._logger = logger_instance or logger  # Use injected or module-level logger

        self.initial_capital = initial_capital

        # V4 state files (separate from v3)
        self.state_file = STATE_FILE
        self.heartbeat_file = HEARTBEAT_FILE
        self.decisions_file = DECISIONS_FILE
        self.signals_file = SIGNALS_FILE

        # 5 portfolios (CON, HYB, SMART, CARVER, MAX)
        self.portfolios: dict[str, Portfolio] = {
            "conservative": Portfolio("CONSERVATIVE", initial_capital),
            "hybrid": Portfolio("HYBRID", initial_capital),
            "smart": Portfolio("SMART", initial_capital),
            "carver": Portfolio("CARVER", initial_capital),
            "max": Portfolio(
                "MAX", initial_capital
            ),  # CPCV-optimized differentiated params
        }

        # Shared components (dependency injection for testability)
        self.strategy = strategy or UnifiedSignalScorer()
        self.regime_detector = regime_detector or MarketRegimeDetector()
        self.sector_regime = sector_regime or SectorRegimeDetector()
        self.calendar = calendar or TradingCalendar()

        # Load validated symbols
        self.validated_symbols = self._load_validated_symbols()

        # Telegram notifier (injectable for testing)
        self.telegram = notifier or TelegramNotifier()

        # State
        self.last_scan_time = None
        self.last_scan_total = 0
        self.last_regime_check = None  # Throttle regime updates (5min)
        self.current_regime = "UNKNOWN"  # SPY regime
        self.current_vix = 0.0  # VIX level (updated each cycle)
        self.crypto_regime = "UNKNOWN"  # BTC regime (independent)
        self.scan_count = 0
        self.cycle_errors = 0
        # Max consecutive errors before halting - prevents infinite error loops
        # 5 errors = ~25 minutes of failures at 5-min scan interval before halt
        self.max_consecutive_errors = 5

        # Close requests (from Telegram /close command)
        self.close_requests: dict[str, str] = {}
        self._close_lock = threading.Lock()

        # Use shared thread-safe price fetcher (injectable or singleton)
        self._price_fetcher: PriceFetcher = price_fetcher or get_price_fetcher(
            PRICE_CACHE_TTL
        )

        # Hybrid data fetcher (IBKR with Yahoo fallback) - injectable or singleton
        self._data_fetcher: HybridFetcher = data_fetcher or get_hybrid_fetcher()
        self._logger.info(f"Data source: {self._data_fetcher}")

        # Signal store for intelligent signal caching
        try:
            from src.persistence.signal_store import SignalStore

            self.signal_store = SignalStore()
            self._logger.info("Signal store initialized for smart caching")
        except Exception as e:
            self._logger.warning(f"Could not initialize signal store: {e}")
            self.signal_store = None

        # Thread-safe correlation cache with lock
        # FIX (2026-02-01): Changed from pd.Series to pd.DataFrame for full OHLCV caching
        self._correlation_cache: dict[str, tuple[pd.DataFrame, float]] = {}
        self._correlation_cache_lock = threading.Lock()
        self._CORRELATION_CACHE_TTL = CORRELATION_CACHE_TTL

        # Cycle-level VIX cache (thread-safe)
        self._cycle_vix_cache: float | None = None
        self._vix_cache_lock = threading.Lock()

        # FIX (2026-01-29): Missing caches that were causing AttributeError
        self._price_cache: dict[
            str, tuple[float, float]
        ] = {}  # symbol -> (price, timestamp)
        self._price_cache_lock = threading.RLock()  # P2-19 FIX: Thread-safe price cache
        self._signal_cache: dict[str, dict] = {}  # cache_key -> signal_dict
        self._signal_cache_lock = (
            threading.RLock()
        )  # P2-20 FIX: Thread-safe signal cache

        # FIX (2026-02-01): Persistent ThreadPoolExecutor to avoid thread churn
        # Creating/destroying threads each scan cycle caused memory pressure
        # FIX (2026-02-01 v2): Increased from 4 to 8 workers - 4 was too slow for 78 symbols
        self._scan_executor = ThreadPoolExecutor(
            max_workers=8, thread_name_prefix="scan"
        )

        # Load previous state
        self._load_state()

        # Circuit breaker manager (unified risk protection)
        # Injectable for testing, defaults to new instance with infrastructure config
        if circuit_breaker is not None:
            self.circuit_breaker = circuit_breaker
        else:
            cb_config = _cfg.circuit_breakers
            cb_state_file = (
                Path(__file__).parent / "data" / "circuit_breaker_state.json"
            )
            self.circuit_breaker = CircuitBreakerManager(
                config=cb_config,
                initial_capital=initial_capital,
                state_file=cb_state_file,
                on_trip=self._on_circuit_breaker_trip,
            )

        cb_enabled = (
            self.circuit_breaker.config.enabled
            if hasattr(self.circuit_breaker, "config")
            else True
        )
        self._logger.info(
            f"PaperTraderV4 initialized with ${initial_capital:,.2f} per portfolio (core-based)"
        )
        self._logger.info(f"Loaded {len(self.validated_symbols)} validated symbols")
        self._logger.info(
            f"Circuit breakers: {'enabled' if cb_enabled else 'disabled'}"
        )

    def _load_validated_symbols(self) -> dict[str, str]:
        """Load validated symbols with their timeframes."""
        symbols = {}
        watchlist_path = Path(__file__).parent / "data" / "validated_watchlist.json"
        try:
            with open(watchlist_path, encoding="utf-8") as f:
                data = json.load(f)
                for sym in data.get("validated", []):
                    symbols[sym] = "5m"
                for sym in data.get("validated_4h", []):
                    symbols[sym] = "4h"
                for sym in data.get("validated_europe_4h", []):
                    symbols[sym] = "4h"
                for sym in data.get("validated_asia_1h", []):
                    symbols[sym] = "1h"
                for sym in data.get("validated_emerging_1h", []):
                    symbols[sym] = "1h"
        except Exception as e:
            self._logger.error(f"Error loading watchlist: {e}")
        return symbols

    def _on_circuit_breaker_trip(self, trip: BreakerTrip) -> None:
        """Callback when a circuit breaker trips. Sends Telegram notification."""
        breaker_names = {
            "DAILY_LOSS": "Daily Loss Limit",
            "WEEKLY_LOSS": "Weekly Loss Limit",
            "MAX_DRAWDOWN": "Max Drawdown",
            "VIX_HALT": "VIX Fear Level",
            "PORTFOLIO_HEAT": "Portfolio Heat",
        }
        breaker_name = breaker_names.get(trip.breaker_type.name, trip.breaker_type.name)

        resume_str = ""
        if trip.resume_time:
            time_diff = trip.resume_time - datetime.now()
            hours = int(time_diff.total_seconds() // 3600)
            mins = int((time_diff.total_seconds() % 3600) // 60)
            if hours > 0:
                resume_str = f"\nResumes: {trip.resume_time.strftime('%Y-%m-%d %H:%M')} ({hours}h {mins}m)"
            else:
                resume_str = (
                    f"\nResumes: {trip.resume_time.strftime('%H:%M')} ({mins}m)"
                )

        self.telegram.send(
            f"<b>CIRCUIT BREAKER TRIPPED</b>\n\n"
            f"Type: {breaker_name}\n"
            f"Value: {trip.value:.2f}%\n"
            f"Threshold: {trip.threshold:.2f}%\n"
            f"Message: {trip.message}"
            f"{resume_str}"
        )
        self._logger.warning(
            f"Circuit breaker tripped: {trip.breaker_type.name} - {trip.message}"
        )

    # =========================================================================
    # STATE PERSISTENCE (Section 6)
    # =========================================================================

    def _parse_datetime(self, value) -> datetime | None:
        """Parse datetime from string or return None."""
        if value is None:
            return None
        if isinstance(value, datetime):
            return value
        try:
            return datetime.fromisoformat(str(value))
        except (ValueError, TypeError):
            return None

    def _safe_float(self, value, default: float = 0.0) -> float:
        """Safely convert value to float."""
        try:
            return float(value) if value is not None else default
        except (ValueError, TypeError):
            return default

    def _load_state(self) -> None:
        """Load state from JSON file."""
        if not self.state_file.exists():
            self._logger.info("No existing state file, starting fresh")
            return

        try:
            with open(self.state_file, encoding="utf-8") as f:
                state = json.load(f)

            # P3-6: Check schema version for migration compatibility
            schema_version = state.get("schema_version", 1)
            if schema_version < CURRENT_SCHEMA_VERSION:
                self._logger.warning(
                    f"Loading old state format v{schema_version}, "
                    f"current is v{CURRENT_SCHEMA_VERSION}. "
                    "State will be upgraded on next save."
                )

            # Load each portfolio
            for key, portfolio in self.portfolios.items():
                pdata = state.get("portfolios", {}).get(key, {})
                if not pdata:
                    continue

                portfolio.cash = self._safe_float(
                    pdata.get("cash"), self.initial_capital
                )
                portfolio.initial_capital = self._safe_float(
                    pdata.get("initial_capital"), self.initial_capital
                )
                portfolio.peak_equity = self._safe_float(
                    pdata.get("peak_equity"), self.initial_capital
                )
                portfolio.total_commissions = self._safe_float(
                    pdata.get("total_commissions")
                )
                portfolio.consecutive_losses = int(pdata.get("consecutive_losses", 0))
                portfolio.cooling_until = self._parse_datetime(
                    pdata.get("cooling_until")
                )
                portfolio.day_start_equity = self._safe_float(
                    pdata.get("day_start_equity"), self.initial_capital
                )
                portfolio.day_start_date = pdata.get(
                    "day_start_date", datetime.now().strftime("%Y-%m-%d")
                )

                # Load positions using core Position type
                self._load_positions(portfolio, pdata.get("position_details", []))

                # Load trades using core Trade type
                self._load_trades(portfolio, pdata.get("trades_history", []))

                # Load recently closed
                self._load_recently_closed(portfolio, pdata.get("recently_closed", {}))

            # P1-7 FIX (2026-01-31): Validate portfolio integrity after loading
            for portfolio in self.portfolios.values():
                self._validate_portfolio_integrity(portfolio)

            # Load metadata
            meta = state.get("metadata", {})
            self.scan_count = meta.get("scan_count", 0)
            self.current_regime = meta.get("current_regime", "SIDEWAYS")
            self.crypto_regime = meta.get(
                "crypto_regime", "UNKNOWN"
            )  # 2026-02-04: Added
            self.current_vix = self._safe_float(meta.get("current_vix"))

            self._logger.info(f"State loaded from {self.state_file}")

        except Exception as e:
            self._logger.error(f"Error loading state: {e}")
            self._logger.info("Starting with fresh state")

    def _load_positions(self, portfolio: Portfolio, positions_data: list) -> None:
        """Load positions from list into portfolio using core Position type.

        Matches v3 JSON schema: position_details is a list of dicts.
        """
        if not isinstance(positions_data, list):
            self._logger.warning(
                f"Invalid positions data for {portfolio.name}: not a list"
            )
            return

        for pdata in positions_data:
            try:
                if not isinstance(pdata, dict):
                    self._logger.warning("Skipping invalid position: not a dict")
                    continue

                # Validate required fields
                required = [
                    "symbol",
                    "direction",
                    "entry_price",
                    "shares",
                    "entry_time",
                ]
                missing = [k for k in required if k not in pdata]
                if missing:
                    self._logger.warning(f"Skipping position missing fields: {missing}")
                    continue

                # Validate values
                if float(pdata["entry_price"]) <= 0 or float(pdata["shares"]) <= 0:
                    self._logger.warning(
                        f"Skipping position with invalid price/shares: {pdata['symbol']}"
                    )
                    continue

                if pdata["direction"] not in ["long", "short"]:
                    self._logger.warning(
                        f"Skipping position with invalid direction: {pdata['direction']}"
                    )
                    continue

                entry_time = self._parse_datetime(pdata["entry_time"])
                if entry_time is None:
                    self._logger.warning(
                        f"Skipping position with invalid entry_time: {pdata['symbol']}"
                    )
                    continue

                symbol = str(pdata["symbol"])
                position = Position(
                    symbol=symbol,
                    direction=pdata["direction"],
                    entry_price=float(pdata["entry_price"]),
                    shares=float(pdata["shares"]),
                    stop_loss=float(pdata.get("stop_loss", 0)),
                    target=float(pdata.get("target", 0)),
                    entry_time=entry_time,
                    entry_commission=float(pdata.get("entry_commission", 0)),
                    atr=float(pdata.get("atr", 0)),
                    current_price=float(
                        pdata.get("current_price", pdata["entry_price"])
                    ),
                    highest_price=float(
                        pdata.get("highest_price", pdata["entry_price"])
                    ),
                    lowest_price=float(pdata.get("lowest_price", pdata["entry_price"])),
                    signal_quality=str(pdata.get("signal_quality", "")),
                    signal_score=float(pdata.get("signal_score", 0)),
                    partial_exit_done=bool(pdata.get("partial_exit_done", False)),
                    entry_volume_ratio=float(pdata.get("entry_volume_ratio", 1.0)),
                    original_shares=float(
                        pdata.get("original_shares", pdata["shares"])
                    ),
                    mae=float(pdata.get("mae", 0)),
                    mfe=float(pdata.get("mfe", 0)),
                    trailing_resets=int(pdata.get("trailing_resets", 0)),
                    trailing_holds=int(pdata.get("trailing_holds", 0)),
                    last_reset_time=self._parse_datetime(pdata.get("last_reset_time")),
                )
                # Set trailing_stop and at_breakeven after creation
                position.trailing_stop = float(
                    pdata.get("trailing_stop") or position.stop_loss
                )
                position.at_breakeven = bool(pdata.get("at_breakeven", False))
                portfolio.positions[symbol] = position

            except (ValueError, TypeError, KeyError) as e:
                self._logger.warning(f"Error loading position: {e}")

    def _load_trades(self, portfolio: Portfolio, trades_data: list) -> None:
        """Load trades from list into portfolio using core Trade type.

        Matches v3 JSON schema: trades_history is a list of dicts.
        """
        if not isinstance(trades_data, list):
            return

        for tdata in trades_data:
            try:
                if not isinstance(tdata, dict):
                    continue

                # Safe datetime parsing
                entry_time = self._parse_datetime(tdata.get("entry_time", ""))
                exit_time = self._parse_datetime(tdata.get("exit_time", ""))
                if entry_time is None or exit_time is None:
                    self._logger.warning(
                        f"Skipping trade with invalid datetime: {tdata.get('symbol', 'unknown')}"
                    )
                    continue

                trade = Trade(
                    symbol=tdata["symbol"],
                    direction=tdata["direction"],
                    entry_price=float(tdata["entry_price"]),
                    exit_price=float(tdata["exit_price"]),
                    shares=float(tdata["shares"]),
                    entry_time=entry_time,
                    exit_time=exit_time,
                    pnl=float(tdata["pnl"]),
                    pnl_pct=float(tdata.get("pnl_pct", 0)),
                    exit_reason=str(tdata.get("exit_reason", "")),
                    entry_commission=float(tdata.get("entry_commission", 0)),
                    exit_commission=float(tdata.get("exit_commission", 0)),
                    signal_quality=str(tdata.get("signal_quality", "")),
                    signal_score=float(tdata.get("signal_score", 0)),
                    mae=float(tdata.get("mae", 0)),
                    mfe=float(tdata.get("mfe", 0)),
                    is_partial=bool(tdata.get("is_partial", False)),
                    position_id=str(tdata.get("position_id", "")),
                )
                portfolio.trades.append(trade)
            except (ValueError, TypeError, KeyError) as e:
                self._logger.warning(f"Error loading trade: {e}")

    def _load_recently_closed(
        self, portfolio: Portfolio, recently_closed_data: dict
    ) -> None:
        """Load recently closed symbols."""
        for symbol, dt_str in recently_closed_data.items():
            dt = self._parse_datetime(dt_str)
            if dt:
                portfolio.recently_closed[symbol] = dt

    def _validate_portfolio_integrity(self, portfolio: Portfolio) -> None:
        """P1-7 FIX (2026-01-31): Validate portfolio state integrity after loading.

        Checks:
        1. Cash must be non-negative (negative cash indicates corruption)
        2. Equity = cash + sum(position values) must be consistent

        If validation fails, logs error and resets cash to initial capital.
        """
        # Check 1: Cash must be non-negative
        if portfolio.cash < 0:
            self._logger.error(
                f"[{portfolio.name}] INTEGRITY ERROR: Negative cash detected: "
                f"${portfolio.cash:.2f}. Resetting to initial capital "
                f"${portfolio.initial_capital:.2f}"
            )
            portfolio.cash = portfolio.initial_capital

        # Check 2: Validate equity consistency
        # Calculate expected equity: cash + sum of position values
        position_value = 0.0
        for pos in portfolio.positions.values():
            # Use entry_price * shares as base value (conservative estimate)
            position_value += pos.entry_price * pos.shares

        calculated_equity = portfolio.cash + position_value
        reported_equity = portfolio.get_equity()

        # Allow small tolerance for floating point differences
        # 1% of initial capital tolerates accumulated floating point errors from
        # multiple trades without triggering false positive integrity warnings
        tolerance = 0.01 * portfolio.initial_capital
        equity_diff = abs(calculated_equity - reported_equity)

        if equity_diff > tolerance:
            self._logger.warning(
                f"[{portfolio.name}] INTEGRITY WARNING: Equity mismatch. "
                f"Calculated: ${calculated_equity:.2f}, "
                f"Reported: ${reported_equity:.2f}, "
                f"Diff: ${equity_diff:.2f}"
            )

        # Check 3: Peak equity should be >= current equity (sanity check)
        if portfolio.peak_equity < reported_equity:
            self._logger.info(
                f"[{portfolio.name}] Updating peak_equity from "
                f"${portfolio.peak_equity:.2f} to ${reported_equity:.2f}"
            )
            portfolio.peak_equity = reported_equity

    def save_state(self, max_retries: int = 3) -> bool:
        """Save state with retry logic for I/O failures.

        Args:
            max_retries: Maximum number of retry attempts (default: 3)

        Returns:
            True if state was saved successfully, False otherwise
        """
        for attempt in range(max_retries):
            try:
                self._save_state_internal()
                return True
            except (OSError, PermissionError) as e:
                if attempt < max_retries - 1:
                    wait_time = 2**attempt  # 1, 2, 4 seconds
                    self._logger.warning(
                        f"State save failed (attempt {attempt + 1}/{max_retries}), "
                        f"retrying in {wait_time}s: {e}"
                    )
                    time.sleep(wait_time)
                else:
                    self._logger.error(
                        f"State save failed after {max_retries} attempts: {e}"
                    )
                    return False
            except Exception as e:
                # Handle filelock.Timeout specifically if available
                if FILE_LOCK_AVAILABLE and isinstance(e, filelock.Timeout):
                    if attempt < max_retries - 1:
                        wait_time = 2**attempt
                        self._logger.warning(
                            f"File lock timeout (attempt {attempt + 1}/{max_retries}), "
                            f"retrying in {wait_time}s"
                        )
                        time.sleep(wait_time)
                    else:
                        self._logger.error(
                            f"Could not acquire file lock after {max_retries} attempts"
                        )
                        return False
                else:
                    self._logger.error(
                        f"Unexpected error saving state: {type(e).__name__}: {e}"
                    )
                    return False
        return False

    def _save_state_internal(self) -> None:
        """Save current state to JSON file with backup and rotation (internal implementation)."""
        state = {
            "schema_version": CURRENT_SCHEMA_VERSION,  # P3-6: Schema versioning for migrations
            "version": "v4",
            "timestamp": datetime.now().isoformat(),
            "portfolios": {
                key: portfolio.to_dict() for key, portfolio in self.portfolios.items()
            },
            "metadata": {
                "scan_count": self.scan_count,
                "current_regime": self.current_regime,
                "crypto_regime": self.crypto_regime,  # 2026-02-04: Added
                "current_vix": self.current_vix,
                "last_scan_time": self.last_scan_time.isoformat()
                if self.last_scan_time
                else None,
            },
        }

        # Use file lock if available
        from contextlib import nullcontext

        lock = (
            filelock.FileLock(str(self.state_file) + ".lock", timeout=FILE_LOCK_TIMEOUT)
            if FILE_LOCK_AVAILABLE
            else nullcontext()
        )

        with lock:
            # Create timestamped backup of existing state (keep last 5)
            if self.state_file.exists():
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                backup_file = (
                    self.state_file.parent / f"paper_trading_v4.{timestamp}.backup"
                )
                shutil.copy2(self.state_file, backup_file)

                # Clean old backups (keep last 5)
                backups = sorted(
                    self.state_file.parent.glob("paper_trading_v4.*.backup")
                )
                for old_backup in backups[:-5]:
                    try:
                        old_backup.unlink()
                    except OSError:
                        pass

            atomic_write_json(str(self.state_file), state)

    def _save_signals(self, signals: list[dict]) -> None:
        """Save scanned signals to JSON file (v4 separate file)."""
        try:
            data = {
                "timestamp": datetime.now().isoformat(),
                "scan_count": self.scan_count,
                "regime": self.current_regime,
                "crypto_regime": self.crypto_regime,  # 2026-02-04: Added for Telegram display
                "vix": self.current_vix,
                "signals": signals,
            }
            safe_write_json(str(self.signals_file), data)
        except Exception as e:
            self._logger.error(f"Error saving signals: {e}")

    def _log_decision(
        self,
        decision_type: str,
        portfolio_name: str,
        symbol: str,
        reason: str = "",
        details: dict = None,
    ) -> None:
        """Log a trading decision to JSONL file."""
        try:
            # P2-12 FIX: Rotate before logging to prevent unbounded growth
            self._rotate_decisions_file()

            entry = {
                "timestamp": datetime.now().isoformat(),
                "type": decision_type,
                "portfolio": portfolio_name,
                "symbol": symbol,
                "reason": reason,
            }
            if details:
                entry.update(details)
            append_jsonl(str(self.decisions_file), entry)
        except Exception as e:
            self._logger.error(f"Error logging decision: {e}")

    def _rotate_decisions_file(self) -> None:
        """Rotate decisions file if too large (>10MB)."""
        try:
            if (
                self.decisions_file.exists()
                and self.decisions_file.stat().st_size > 10 * 1024 * 1024
            ):
                backup = self.decisions_file.with_suffix(".jsonl.bak")
                shutil.copy2(str(self.decisions_file), str(backup))
                self.decisions_file.write_text("")
                self._logger.info("Rotated decisions file")
        except Exception as e:
            self._logger.error(f"Error rotating decisions file: {e}")

    # =========================================================================
    # PRICE AND DATA FETCHING (Section 7)
    # =========================================================================

    def _get_current_price(self, symbol: str) -> float | None:
        """Get current price with caching (thread-safe)."""
        now = time.time()

        # P2-19 FIX: Thread-safe cache access
        with self._price_cache_lock:
            if symbol in self._price_cache:
                cached_price, cached_time = self._price_cache[symbol]
                if now - cached_time < PRICE_CACHE_TTL:
                    return cached_price

        # Network fetch outside lock (avoid holding lock during I/O)
        try:
            price = self._price_fetcher.get_price(symbol)
            if price and price > 0:
                with self._price_cache_lock:
                    self._price_cache[symbol] = (price, now)
                return price
        except Exception as e:
            self._logger.debug(f"Price fetch failed for {symbol}: {e}")

        # Return cached price if available (stale is better than nothing)
        with self._price_cache_lock:
            if symbol in self._price_cache:
                return self._price_cache[symbol][0]

        return None

    def _fetch_data(
        self, symbol: str, period: str = "60d", interval: str = "1h"
    ) -> pd.DataFrame | None:
        """Fetch OHLCV data for a symbol."""
        try:
            df = self._data_fetcher.fetch(symbol, period=period, interval=interval)
            if df is not None and len(df) > 0:
                return df
        except Exception as e:
            self._logger.debug(f"Data fetch failed for {symbol}: {e}")
        return None

    def _evaluate_signal(self, symbol: str, df: pd.DataFrame = None) -> dict | None:
        """Evaluate trading signal for a symbol."""
        try:
            if df is None:
                timeframe = self._get_timeframe(symbol)
                df = self._fetch_data(symbol, period="60d", interval=timeframe)
                if df is None:
                    return None

            # FIX (2026-01-29): Use generate_signal() not score()
            signal_obj = self.strategy.generate_signal(df, symbol)
            if signal_obj is None:
                return None

            # Convert TradingSignal to dict
            signal = {
                "symbol": symbol,
                "score": signal_obj.score,
                "direction": signal_obj.direction,
                "entry_quality": signal_obj.entry_quality,
                "entry_price": signal_obj.price,
                "stop_loss": signal_obj.stop_loss,
                "target": signal_obj.target,
                "risk_reward": signal_obj.risk_reward,
            }
            # Add efficiency ratio
            er = self._calculate_efficiency_ratio(df)
            signal["efficiency_ratio"] = er
            # Add ATR
            atr = self._calculate_atr(df)
            signal["atr"] = atr
            return signal
        except Exception as e:
            self._logger.debug(f"Signal evaluation failed for {symbol}: {e}")
        return None

    def _calculate_atr(self, df: pd.DataFrame, period: int = 14) -> float:
        """Calculate Average True Range using Wilder smoothing."""
        if df is None or len(df) < period + 1:
            return 0.0

        try:
            high = df["high"].values
            low = df["low"].values
            close = df["close"].values

            tr = np.maximum(
                high[1:] - low[1:],
                np.maximum(np.abs(high[1:] - close[:-1]), np.abs(low[1:] - close[:-1])),
            )

            # Wilder smoothing
            atr = np.mean(tr[:period])
            for i in range(period, len(tr)):
                atr = (atr * (period - 1) + tr[i]) / period

            return float(atr)
        except Exception as e:
            self._logger.debug(f"ATR calculation error: {e}")
            return 0.0

    def _calculate_efficiency_ratio(self, df: pd.DataFrame, period: int = 10) -> float:
        """Calculate Perry Kaufman Efficiency Ratio."""
        if df is None or len(df) < period + 1:
            return 0.5

        try:
            close = df["close"].values
            if len(close) < period + 1:
                return 0.5

            direction = abs(close[-1] - close[-period - 1])
            volatility = sum(abs(close[i] - close[i - 1]) for i in range(-period, 0))

            if volatility == 0:
                return 0.5

            return direction / volatility
        except Exception as e:
            self._logger.debug(f"Efficiency ratio calculation error: {e}")
            return 0.5

    def _get_signal_smart(self, symbol: str) -> dict | None:
        """Get signal with smart caching (thread-safe).

        FIX (2026-02-05): Added validation when reading/writing cache to reject bad data.
        """
        cache_key = symbol
        now = time.time()

        # P2-20 FIX: Thread-safe cache access
        with self._signal_cache_lock:
            if cache_key in self._signal_cache:
                cached = self._signal_cache[cache_key]
                cache_time = cached.get("_cache_time", 0)
                if now - cache_time < PRICE_CACHE_TTL * 2:
                    # FIX (2026-02-05): Validate cached signal before returning
                    if is_valid_signal(cached, log_rejections=False):
                        return cached
                    else:
                        # Invalid cached data - remove and regenerate
                        self._logger.warning(
                            f"[CACHE_INVALID] {symbol} - Cached signal failed validation, regenerating"
                        )
                        del self._signal_cache[cache_key]

        # Signal evaluation outside lock (may involve I/O)
        signal = self._evaluate_signal(symbol)
        if signal:
            # FIX (2026-02-05): Validate signal before caching
            if validate_signal(signal, symbol=symbol, strict=True, log_rejections=True):
                signal["_cache_time"] = now
                with self._signal_cache_lock:
                    self._signal_cache[cache_key] = signal
            else:
                # Signal failed validation - don't cache, return None
                self._logger.warning(
                    f"[SIGNAL_REJECT] {symbol} - Fresh signal failed validation, not caching"
                )
                return None

        return signal

    def _generate_fresh_signal(self, symbol: str) -> dict | None:
        """Generate a fresh signal (bypass cache)."""
        return self._evaluate_signal(symbol)

    # =========================================================================
    # SYMBOL CLASSIFICATION (Section 8) - delegates to core
    # =========================================================================

    def _is_crypto(self, symbol: str) -> bool:
        return is_crypto(symbol)

    def _is_european(self, symbol: str) -> bool:
        return is_european(symbol)

    def _is_asian(self, symbol: str) -> bool:
        return is_asian(symbol)

    def _is_leveraged_etf(self, symbol: str) -> bool:
        return is_leveraged_etf(symbol, self.config.leveraged_etfs)

    def _is_us_stock(self, symbol: str) -> bool:
        return is_us_stock(symbol)

    def _is_international(self, symbol: str) -> bool:
        return (
            is_european(symbol)
            or is_asian(symbol)
            or is_emerging(symbol)
            or any(symbol.endswith(ext) for ext in [".BA", ".SN", ".JO", ".AX"])
        )

    def _get_timeframe(self, symbol: str) -> str:
        """Get appropriate timeframe for a symbol from validated_symbols dict."""
        # Use pre-loaded timeframe from validated_watchlist.json
        if symbol in self.validated_symbols:
            return self.validated_symbols[symbol]
        # Fallback to classification-based timeframe
        if self._is_crypto(symbol):
            return "4h"
        if self._is_european(symbol):
            return "4h"
        if self._is_asian(symbol):
            return "1h"
        if self._is_international(symbol):
            return "4h"
        return "5m"

    def _sort_symbols_by_priority(self, symbols: list[str]) -> list[str]:
        """Sort symbols by market priority: international > leveraged > crypto > US."""

        def priority(s):
            if self._is_international(s):
                return 0
            if self._is_leveraged_etf(s):
                return 1
            if self._is_crypto(s):
                return 2
            return 3

        return sorted(symbols, key=priority)

    # =========================================================================
    # RISK MANAGEMENT (Section 9)
    # =========================================================================

    def _get_cached_price_data(
        self, symbol: str, period: str = "30d", interval: str = "1d"
    ) -> pd.DataFrame | None:
        """Fetch price data with correlation cache TTL.

        FIX (2026-02-01): Actually use _correlation_cache to avoid 105+ fetches/cycle.
        Previously this just passed through to _fetch_data() ignoring the cache entirely!
        Cache key includes period+interval for safety.
        """
        cache_key = f"{symbol}_{period}_{interval}"
        now = time.time()

        # Check cache with lock (thread-safe)
        with self._correlation_cache_lock:
            if cache_key in self._correlation_cache:
                cached_df, cached_time = self._correlation_cache[cache_key]
                if now - cached_time < self._CORRELATION_CACHE_TTL:
                    return cached_df.copy()  # Return copy to avoid mutation

        # Cache miss - fetch from network
        try:
            df = self._fetch_data(symbol, period=period, interval=interval)
            if df is not None and not df.empty:
                with self._correlation_cache_lock:
                    self._correlation_cache[cache_key] = (df, now)
                    self._logger.debug(
                        f"CORR_CACHE STORED: {cache_key} ({len(df)} rows)"
                    )
            return df
        except Exception as e:
            self._logger.debug(f"Price data fetch error for {symbol}: {e}")
            return None

    def _check_correlation_cached_only(
        self, symbol: str, portfolio: Portfolio
    ) -> tuple[bool | None, str]:
        """Check correlation using ONLY cached data (no I/O).

        Returns:
            (True, "OK") - No correlation conflict
            (False, "reason") - Correlation conflict detected
            (None, "") - Cannot determine (no cached data)
        """
        if not portfolio.positions:
            return True, "No existing positions"

        try:
            threshold = (
                self.config.crypto.correlation_threshold
                if self._is_crypto(symbol)
                else self.config.risk.correlation_threshold_stock
            )

            # Check cache for signal symbol (no fetch)
            cache_key = f"{symbol}_30d_1d"
            with self._correlation_cache_lock:
                if cache_key not in self._correlation_cache:
                    return None, ""  # No cached data
                new_data, _ = self._correlation_cache[cache_key]

            if new_data is None or len(new_data) < MIN_CORRELATION_DATA_POINTS:
                return None, ""

            for existing_symbol in portfolio.positions:
                pos_cache_key = f"{existing_symbol}_30d_1d"
                with self._correlation_cache_lock:
                    if pos_cache_key not in self._correlation_cache:
                        continue  # Skip if no cached data
                    existing_data, _ = self._correlation_cache[pos_cache_key]

                if (
                    existing_data is None
                    or len(existing_data) < MIN_CORRELATION_DATA_POINTS
                ):
                    continue

                try:
                    combined = pd.DataFrame(
                        {"new": new_data["close"], "existing": existing_data["close"]}
                    ).dropna()
                    if len(combined) < MIN_CORRELATION_COMBINED:
                        continue
                    corr = combined["new"].corr(combined["existing"])
                    if abs(corr) >= threshold:
                        return False, f"Correlation with {existing_symbol} ({corr:.2f})"
                except Exception as e:
                    self._logger.debug(
                        f"Correlation calc error for {existing_symbol}: {e}"
                    )
                    continue

            return True, "OK"

        except Exception as e:
            self._logger.debug(f"Correlation batch check error: {e}", exc_info=True)
            return True, "Correlation check error (fail-open)"

    def _check_correlation(self, symbol: str, portfolio: Portfolio) -> tuple[bool, str]:
        """Check if new position would be too correlated with existing positions."""
        if not portfolio.positions:
            return True, "No existing positions"

        try:
            # Get correlation threshold
            threshold = (
                self.config.crypto.correlation_threshold
                if self._is_crypto(symbol)
                else self.config.risk.correlation_threshold_stock
            )

            # Fetch data for new symbol
            new_data = self._get_cached_price_data(symbol)
            if new_data is None or len(new_data) < MIN_CORRELATION_DATA_POINTS:
                return True, "Not enough data for correlation check"

            for existing_symbol in portfolio.positions:
                try:
                    existing_data = self._get_cached_price_data(existing_symbol)
                    if (
                        existing_data is None
                        or len(existing_data) < MIN_CORRELATION_DATA_POINTS
                    ):
                        continue

                    # Align dates and calculate correlation
                    combined = pd.DataFrame(
                        {"new": new_data["close"], "existing": existing_data["close"]}
                    ).dropna()

                    if len(combined) < MIN_CORRELATION_COMBINED:
                        continue

                    corr = combined["new"].corr(combined["existing"])
                    if abs(corr) >= threshold:
                        return (
                            False,
                            f"High correlation with {existing_symbol} ({corr:.2f})",
                        )

                except Exception as e:
                    self._logger.debug(
                        f"Correlation pair error ({symbol} vs {existing_symbol}): {e}"
                    )
                    continue

            return True, "OK"

        except Exception as e:
            self._logger.debug(f"Correlation check error for {symbol}: {e}")
            return True, "Correlation check failed, allowing entry"

    def _check_cooling_period(self, portfolio: Portfolio) -> tuple[bool, str]:
        """Check if portfolio is in cooling period after consecutive losses."""
        if portfolio.cooling_until:
            now = datetime.now()
            if now < portfolio.cooling_until:
                remaining = (portfolio.cooling_until - now).total_seconds() / 60
                return False, f"Cooling period ({remaining:.0f}min left)"
            else:
                # Cooling expired
                portfolio.cooling_until = None
                portfolio.consecutive_losses = 0
                self._logger.info(
                    f"[{portfolio.name}] Cooling period expired, trading resumed"
                )
                try:
                    add_cooling_expired_notification(portfolio.name)
                except Exception as e:
                    self._logger.debug(f"Cooling expired notification error: {e}")
        return True, "OK"

    def _update_cooling_period(self, portfolio: Portfolio, trade: Trade) -> None:
        """Update cooling period state after a trade closes."""
        cd = self.config.cooldown

        if not cd.enabled:
            return

        # Check if trade is breakeven (exclude from loss count)
        if (
            cd.exclude_breakeven
            and cd.breakeven_range_low <= trade.pnl <= cd.breakeven_range_high
        ):
            return

        if trade.pnl < cd.min_loss_dollars:
            portfolio.consecutive_losses += 1
            if portfolio.consecutive_losses >= cd.consecutive_losses_threshold:
                portfolio.cooling_until = datetime.now() + timedelta(
                    minutes=cd.cooldown_duration_minutes
                )
                self._logger.warning(
                    f"[{portfolio.name}] Cooling period activated: "
                    f"{portfolio.consecutive_losses} consecutive losses > ${cd.min_loss_dollars}"
                )
                # FIX (2026-02-04): Pass ISO datetime string, not integer minutes
                try:
                    add_cooling_notification(
                        portfolio.name,
                        portfolio.consecutive_losses,
                        portfolio.cooling_until.isoformat(),
                    )
                except Exception as e:
                    self._logger.debug(f"Cooling notification error: {e}")
        else:
            # Reset on non-loss
            portfolio.consecutive_losses = 0

    def _get_vix_level(self) -> float:
        """Get current VIX level.

        FIX (2026-02-02): Fail-close approach - use elevated VIX on error.
        Returns 30.0 on error to prevent trading when we can't verify market fear.
        30.0 = elevated fear (triggers 50% position sizing) but not panic (35+).
        """
        try:
            vix_data = yf.Ticker("^VIX").history(period="1d")
            if not vix_data.empty and len(vix_data) >= 1:
                vix = float(vix_data["Close"].iloc[-1])
                if not pd.isna(vix) and vix > 0:
                    self.current_vix = vix
                    return self.current_vix
            # Empty data - use default neutral value
            self._logger.debug("VIX data empty, using default 20.0")
            self.current_vix = 20.0
            return 20.0
        except Exception as e:
            self._logger.warning(f"VIX fetch error (using fail-close 30.0): {e}")
            # Fail-close: use elevated VIX when fetch fails
            self.current_vix = 30.0
            return 30.0

    def _get_vix_adjustment(self) -> float:
        """Get position size multiplier based on VIX level.

        Uses self.config.vix (TradingConfig) for trading logic thresholds.
        """
        vix = self.current_vix
        if vix <= 0:
            return 1.0

        # Use TradingConfig for trading logic (not _cfg)
        return self.config.get_vix_position_multiplier(vix)

    def _is_us_market_open(self) -> bool:
        """Check if US market is currently open."""
        try:
            return self.calendar.is_market_open("US")
        except Exception as e:
            self._logger.debug(f"Market open check error: {e}")
            # Fallback: check hours
            now = datetime.now()
            # US market: 9:30-16:00 ET (approximate)
            if now.weekday() >= 5:
                return False
            hour = now.hour
            return 14 <= hour <= 22  # Approximate ET to local

    def _should_close_us_positions(self) -> bool:
        """Check if US positions should be closed (end of day)."""
        try:
            return self.calendar.should_close_positions("US")
        except Exception as e:
            self._logger.debug(f"US close check error: {e}")
            return False

    def _get_max_crypto_positions(self) -> int:
        """Get max crypto positions (may vary by day/time)."""
        return self.config.positions.max_crypto

    def _check_daily_loss_limit(self, portfolio: Portfolio) -> tuple[bool, str]:
        """Check B4: Daily loss limit."""
        today = datetime.now().strftime("%Y-%m-%d")
        if portfolio.day_start_date != today:
            portfolio.day_start_equity = portfolio.get_equity()
            portfolio.day_start_date = today

        equity = portfolio.get_equity()
        # Guard against division by zero (corrupt state or initial load)
        if portfolio.day_start_equity > 0:
            daily_pnl_pct = (
                (equity - portfolio.day_start_equity) / portfolio.day_start_equity
            ) * 100
        else:
            daily_pnl_pct = 0.0

        if daily_pnl_pct <= self.config.risk.daily_loss_limit_pct:
            return (
                False,
                f"Daily loss limit ({daily_pnl_pct:.1f}% <= {self.config.risk.daily_loss_limit_pct}%)",
            )

        return True, "OK"

    def _check_emergency_halt(self, portfolio: Portfolio) -> tuple[bool, str]:
        """Check B5: Emergency drawdown halt."""
        # FIX (2026-02-01): Skip emergency check if positions not loaded
        # This prevents false 39.7% drawdown when equity = cash only
        num_positions = len(portfolio.positions)

        # Sanity check: if cash is much less than peak but no positions loaded,
        # something is wrong - skip the emergency check
        if num_positions == 0 and portfolio.cash < portfolio.peak_equity * 0.7:
            self._logger.warning(
                f"[{portfolio.name}] Skipping emergency check: positions=0 but "
                f"cash=${portfolio.cash:.2f} << peak=${portfolio.peak_equity:.2f}"
            )
            return True, "Skipped (positions not loaded)"

        drawdown = portfolio.get_drawdown()
        if drawdown >= self.config.risk.emergency_drawdown_pct:
            return (
                False,
                f"Emergency halt (drawdown {drawdown:.1f}% >= {self.config.risk.emergency_drawdown_pct}%)",
            )
        return True, "OK"

    def _check_circuit_breakers(self, portfolio: Portfolio) -> tuple[bool, str]:
        """Check circuit breakers using check_all API."""
        try:
            positions_dict = {
                p.symbol: {
                    "entry_price": p.entry_price,
                    "stop_loss": p.stop_loss,
                    "shares": p.shares,
                }
                for p in portfolio.positions
            }
            can_trade, reason = self.circuit_breaker.check_all(
                equity=portfolio.get_equity(),
                vix=self.current_vix,
                positions=positions_dict,
            )
            if not can_trade:
                return False, f"Circuit breaker: {reason}"
        except Exception as e:
            self._logger.warning(f"Circuit breaker check error: {e}")
        return True, "OK"

    # =========================================================================
    # ENTRY PIPELINE (Section 10) - I/O wrapper + core filter delegation
    # =========================================================================

    def _check_base_entry_criteria(
        self, signal: dict, portfolio: Portfolio
    ) -> tuple[bool, str]:
        """Check I/O-dependent base entry criteria (before core filter)."""
        symbol = signal.get("symbol", "")

        # Circuit breakers
        ok, reason = self._check_circuit_breakers(portfolio)
        if not ok:
            return False, reason

        # Cooling period
        ok, reason = self._check_cooling_period(portfolio)
        if not ok:
            return False, reason

        # Daily loss limit
        ok, reason = self._check_daily_loss_limit(portfolio)
        if not ok:
            return False, reason

        # Emergency halt
        ok, reason = self._check_emergency_halt(portfolio)
        if not ok:
            return False, reason

        # EOD check (I/O: calendar)
        # FIX (2026-02-02): Use symbol-specific EOD check like V3, not just US
        if not self._is_crypto(symbol):
            try:
                eod_minutes = _cfg.market_hours.eod_close_minutes
                should_close, eod_reason = self.calendar.should_close_for_eod(
                    symbol, minutes_before_close=eod_minutes
                )
                if should_close:
                    return False, f"EOD: {eod_reason}"
            except Exception as e:
                self._logger.debug(f"EOD entry check error: {e}")

        # Cooldown after recent close
        if symbol in portfolio.recently_closed:
            closed_time = portfolio.recently_closed[symbol]
            if datetime.now() - closed_time < timedelta(
                minutes=REOPEN_COOLDOWN_MINUTES
            ):
                remaining = (
                    REOPEN_COOLDOWN_MINUTES
                    - (datetime.now() - closed_time).total_seconds() / 60
                )
                return False, f"Cooldown ({remaining:.0f}min)"

        # Correlation filter (I/O: fetches price data)
        ok, reason = self._check_correlation(symbol, portfolio)
        if not ok:
            return False, reason

        # VIX check
        vix_mult = self._get_vix_adjustment()
        if vix_mult <= 0:
            return False, "VIX panic: no entries"

        # Cash check: ensure enough cash for minimum position
        # FIX (2026-02-04): For crypto, check if we can buy at least 0.01 fractional share
        # FIX (2026-02-04): Convert international stock prices to USD before cash check
        price = signal.get("entry_price", signal.get("price", 0))
        if price > 0:
            is_crypto = symbol.endswith("-USD")
            # Convert to USD for international stocks (prices from Yahoo are in local currency)
            price_usd = get_price_in_usd(price, symbol)
            # Minimum shares: 1 for stocks, 0.01 for crypto
            min_shares = 0.01 if is_crypto else 1
            min_cost = price_usd * min_shares
            min_commission = calculate_commission(
                min_shares,
                price_usd,
                symbol,
                self.config.commissions,
                self.config.leveraged_etfs,
            )
            if portfolio.cash < min_cost + min_commission:
                return False, "Insufficient cash"

        return True, "OK"

    def _can_enter_conservative(
        self, signal: dict, portfolio: Portfolio
    ) -> tuple[bool, str]:
        """CONSERVATIVE entry: I/O checks + core filter."""
        symbol = signal.get("symbol", "")

        # Stage 1: I/O checks
        ok, reason = self._check_base_entry_criteria(signal, portfolio)
        if not ok:
            return False, reason

        # Determine direction from signal score (needed for sector regime)
        score = signal.get("score", 0)
        direction = "long" if score > 0 else "short"

        # Sector regime (I/O) - FIX: pass direction correctly
        if not self._is_crypto(symbol):
            try:
                can_trade, _, sector_reason = (
                    self.sector_regime.should_trade_with_sector(symbol, direction)
                )
                if not can_trade:
                    return False, f"Sector: {sector_reason}"
            except Exception as e:
                self._logger.debug(f"Sector regime check error for {symbol}: {e}")

        # Calendar (I/O)
        if not self._is_crypto(symbol):
            try:
                window = self.calendar.is_safe_to_trade(symbol)
                if hasattr(window, "can_trade") and not window.can_trade:
                    return False, f"Calendar: {window.reason}"
            except Exception as e:
                self._logger.debug(f"Calendar check error for {symbol}: {e}")

        # Stage 2: Pure filter (core)
        snapshot = portfolio.to_snapshot(self.config)
        decision = can_enter_conservative(
            signal=signal,
            snapshot=snapshot,
            config=self.config,
            current_regime=self.current_regime,
            inverse_etfs=INVERSE_ETFS,
            bull_etfs=BULL_ETFS,
            sector_map=SECTOR_MAP,
            sector_counts=portfolio.get_sector_counts(),
            max_per_sector=MAX_PER_SECTOR,
            max_leveraged=MAX_LEVERAGED_ETFS,
            leveraged_count=sum(
                1
                for s in portfolio.positions
                if is_leveraged_etf(s, self.config.leveraged_etfs)
            ),
        )
        return decision.can_enter, decision.reason

    def _can_enter_hybrid(
        self, signal: dict, portfolio: Portfolio, df=None
    ) -> tuple[bool, str]:
        """HYBRID entry: I/O checks + core filter."""
        symbol = signal.get("symbol", "")

        # Stage 1: I/O checks
        ok, reason = self._check_base_entry_criteria(signal, portfolio)
        if not ok:
            return False, reason

        # Determine direction from signal score
        score = signal.get("score", 0)
        direction = "long" if score > 0 else "short"

        # Sector regime (I/O) - stocks only - FIX: pass direction correctly
        if not self._is_crypto(symbol):
            try:
                can_trade, _, sector_reason = (
                    self.sector_regime.should_trade_with_sector(symbol, direction)
                )
                if not can_trade:
                    return False, f"Sector: {sector_reason}"
            except Exception as e:
                self._logger.debug(f"Sector regime check error for {symbol}: {e}")

        # Calendar (I/O)
        if not self._is_crypto(symbol):
            try:
                window = self.calendar.is_safe_to_trade(symbol)
                if hasattr(window, "can_trade") and not window.can_trade:
                    return False, f"Calendar: {window.reason}"
            except Exception as e:
                self._logger.debug(f"Calendar check error for {symbol}: {e}")

        # Stage 2: Pure filter (core)
        snapshot = portfolio.to_snapshot(self.config)
        decision = can_enter_hybrid(
            signal=signal,
            snapshot=snapshot,
            config=self.config,
            df=df,
            current_regime=self.current_regime,
            inverse_etfs=INVERSE_ETFS,
            bull_etfs=BULL_ETFS,
            sector_map=SECTOR_MAP,
            sector_counts=portfolio.get_sector_counts(),
            max_per_sector=MAX_PER_SECTOR,
            max_leveraged=MAX_LEVERAGED_ETFS,
            leveraged_count=sum(
                1
                for s in portfolio.positions
                if is_leveraged_etf(s, self.config.leveraged_etfs)
            ),
            volume_avg_bars=VOLUME_AVG_BARS,
        )
        return decision.can_enter, decision.reason

    def _can_enter_smart(
        self, signal: dict, portfolio: Portfolio, df=None
    ) -> tuple[bool, str]:
        """SMART entry: I/O checks + core filter."""
        symbol = signal.get("symbol", "")

        # Stage 1: I/O checks
        ok, reason = self._check_base_entry_criteria(signal, portfolio)
        if not ok:
            return False, reason

        # Determine direction from signal score
        score = signal.get("score", 0)
        direction = "long" if score > 0 else "short"

        # Sector regime (I/O) - FIX: pass direction correctly
        if not self._is_crypto(symbol):
            try:
                can_trade, _, sector_reason = (
                    self.sector_regime.should_trade_with_sector(symbol, direction)
                )
                if not can_trade:
                    return False, f"Sector: {sector_reason}"
            except Exception as e:
                self._logger.debug(f"Sector regime check error for {symbol}: {e}")

        # Calendar (I/O)
        if not self._is_crypto(symbol):
            try:
                window = self.calendar.is_safe_to_trade(symbol)
                if hasattr(window, "can_trade") and not window.can_trade:
                    return False, f"Calendar: {window.reason}"
            except Exception as e:
                self._logger.debug(f"Calendar check error for {symbol}: {e}")

        # Stage 2: Pure filter (core)
        snapshot = portfolio.to_snapshot(self.config)
        decision = can_enter_smart(
            signal=signal,
            snapshot=snapshot,
            config=self.config,
            df=df,
            current_regime=self.current_regime,
            inverse_etfs=INVERSE_ETFS,
            bull_etfs=BULL_ETFS,
            sector_map=SECTOR_MAP,
            sector_counts=portfolio.get_sector_counts(),
            max_per_sector=MAX_PER_SECTOR,
            max_leveraged=MAX_LEVERAGED_ETFS,
            leveraged_count=sum(
                1
                for s in portfolio.positions
                if is_leveraged_etf(s, self.config.leveraged_etfs)
            ),
            volume_avg_bars=VOLUME_AVG_BARS,
        )
        return decision.can_enter, decision.reason

    def _can_enter_carver(self, signal: dict, portfolio: Portfolio) -> tuple[bool, str]:
        """CARVER entry: I/O checks + core filter."""
        symbol = signal.get("symbol", "")

        # Stage 1: I/O checks
        ok, reason = self._check_base_entry_criteria(signal, portfolio)
        if not ok:
            return False, reason

        # Determine direction from signal score
        score = signal.get("score", 0)
        direction = "long" if score > 0 else "short"

        # Sector regime (I/O) - FIX: pass direction correctly
        if not self._is_crypto(symbol):
            try:
                can_trade, _, sector_reason = (
                    self.sector_regime.should_trade_with_sector(symbol, direction)
                )
                if not can_trade:
                    return False, f"Sector: {sector_reason}"
            except Exception as e:
                self._logger.debug(f"Sector regime check error for {symbol}: {e}")

        # Calendar (I/O)
        if not self._is_crypto(symbol):
            try:
                window = self.calendar.is_safe_to_trade(symbol)
                if hasattr(window, "can_trade") and not window.can_trade:
                    return False, f"Calendar: {window.reason}"
            except Exception as e:
                self._logger.debug(f"Calendar check error for {symbol}: {e}")

        # Stage 2: Pure filter (core)
        snapshot = portfolio.to_snapshot(self.config)
        decision = can_enter_carver(
            signal=signal,
            snapshot=snapshot,
            config=self.config,
            current_regime=self.current_regime,
            inverse_etfs=INVERSE_ETFS,
            bull_etfs=BULL_ETFS,
            sector_map=SECTOR_MAP,
            sector_counts=portfolio.get_sector_counts(),
            max_per_sector=MAX_PER_SECTOR,
            max_leveraged=MAX_LEVERAGED_ETFS,
            leveraged_count=sum(
                1
                for s in portfolio.positions
                if is_leveraged_etf(s, self.config.leveraged_etfs)
            ),
        )
        return decision.can_enter, decision.reason

    def _get_dynamic_rr_threshold(self, signal: dict, is_crypto: bool) -> float:
        """
        Calculate dynamic R:R threshold based on volatility regime.

        2026-01-30 FIX: Static R:R=3.0 for crypto was filtering 100% of signals.
        Market conditions changed - signals now have R:R ~1.2-1.7.
        Dynamic R:R adapts to current volatility.

        Args:
            signal: Signal dict with volatility_regime
            is_crypto: True if crypto asset

        Returns:
            Dynamic R:R threshold based on volatility
        """
        vol_regime = signal.get("volatility_regime", "NORMAL")

        if is_crypto:
            if not MAX_CRYPTO_DYNAMIC_RR:
                return MAX_CRYPTO_MIN_RR

            if vol_regime == "HIGH":
                return MAX_CRYPTO_RR_HIGH  # 2.0 - more range available
            elif vol_regime == "LOW":
                return MAX_CRYPTO_RR_LOW  # 1.2 - less range
            else:
                return MAX_CRYPTO_RR_NORMAL  # 1.5 - balanced
        else:
            if not MAX_STOCK_DYNAMIC_RR:
                return MAX_STOCK_MIN_RR

            # For stocks, also consider VIX
            vix = self.current_vix if self.current_vix > 0 else 20.0

            if vix > 25 or vol_regime == "HIGH":
                return MAX_STOCK_RR_HIGH  # 2.5 - elevated volatility
            elif vix < 15 or vol_regime == "LOW":
                return MAX_STOCK_RR_LOW  # 1.5 - complacent market
            else:
                return MAX_STOCK_RR_NORMAL  # 2.0 - normal conditions

    def _can_enter_max(
        self, signal: dict, portfolio: Portfolio, df: pd.DataFrame = None
    ) -> tuple[bool, str]:
        """
        MAX: CPCV-optimized portfolio with differentiated crypto vs stock parameters.

        Entry criteria:
        - Crypto: min_score=45, dynamic R:R based on volatility (1.2-2.0)
        - Stock: min_score=50, dynamic R:R based on VIX/volatility (1.5-2.5)

        Uses CARVER-style ATR sizing with Kelly criterion.
        Note: MAX has relaxed position limits compared to other portfolios.
        """
        symbol = signal.get("symbol", "")
        is_crypto = self._is_crypto(symbol)

        # Stage 1: Base checks (cooldown, VIX, correlation, etc.)
        ok, reason = self._check_base_entry_criteria(signal, portfolio)
        if not ok:
            return False, reason

        # Quality: EXCELLENT or GOOD (same as other portfolios)
        if signal.get("entry_quality") not in ["EXCELLENT", "GOOD"]:
            return False, "Not EXCELLENT/GOOD quality"

        # Guard: NEUTRAL signals (score=0) should not trade
        score = signal.get("score", 0)
        if score == 0:
            return False, "MAX: NEUTRAL signal (score=0)"
        direction = "long" if score > 0 else "short"

        # Get dynamic R:R threshold based on volatility regime
        min_rr = self._get_dynamic_rr_threshold(signal, is_crypto)
        vol_regime = signal.get("volatility_regime", "NORMAL")

        # Differentiated score threshold
        min_score = MAX_CRYPTO_MIN_SCORE if is_crypto else MAX_STOCK_MIN_SCORE

        # Score threshold (differentiated)
        if abs(score) < min_score:
            asset_type = "crypto" if is_crypto else "stock"
            return False, f"MAX {asset_type}: Score {abs(score):.0f} < {min_score}"

        # R:R threshold (dynamic based on volatility)
        signal_rr = signal.get("risk_reward", 0)
        if signal_rr > 0 and signal_rr < min_rr:
            asset_type = "crypto" if is_crypto else "stock"
            return (
                False,
                f"MAX {asset_type}: R:R {signal_rr:.1f} < {min_rr:.1f} (vol={vol_regime})",
            )

        # CRYPTO-SPECIFIC FILTERS
        if is_crypto:
            # Crypto limit check
            crypto_count = sum(1 for s in portfolio.positions if self._is_crypto(s))
            max_crypto = self.config.positions.max_crypto
            if crypto_count >= max_crypto:
                return False, f"Max crypto positions ({crypto_count}/{max_crypto})"

        # STOCK-SPECIFIC FILTERS
        if not is_crypto:
            # Regime filter for leveraged ETFs
            trend = self.current_regime
            if symbol in INVERSE_ETFS and trend == "BULL" and direction == "long":
                return False, "MAX: Inverse ETF blocked in BULL"
            elif symbol in BULL_ETFS and trend != "BULL" and direction == "long":
                return False, f"MAX: Bull ETF blocked in {trend}"

            # Sector regime filter (required for stocks) - FIX: pass direction
            try:
                can_trade, _, sector_reason = (
                    self.sector_regime.should_trade_with_sector(symbol, direction)
                )
                if not can_trade:
                    return False, f"MAX Sector: {sector_reason}"
            except Exception as e:
                self._logger.debug(f"MAX sector regime check error for {symbol}: {e}")

            # Calendar filter (stocks only)
            try:
                window = self.calendar.is_safe_to_trade(symbol)
                if hasattr(window, "can_trade") and not window.can_trade:
                    return False, f"MAX Calendar: {window.reason}"
            except Exception as e:
                self._logger.debug(f"MAX calendar check error for {symbol}: {e}")

            # Sector concentration limits
            sector = SECTOR_MAP.get(symbol)
            if sector:
                sector_counts = portfolio.get_sector_counts()
                if sector_counts.get(sector, 0) >= MAX_PER_SECTOR:
                    return False, f"Max {sector} positions"

            # Quantum stocks excluded
            if symbol in QUANTUM_SYMBOLS:
                return False, "MAX: Quantum stock excluded"

            # Leveraged ETF limit
            if symbol in LEVERAGED_ETFS:
                lev_count = sum(1 for s in portfolio.positions if s in LEVERAGED_ETFS)
                if lev_count >= MAX_LEVERAGED_ETFS:
                    return False, "Max leveraged ETF positions"

        return True, "OK"

    # =========================================================================
    # POSITION MANAGEMENT (Section 11) - delegates sizing/commission to core
    # =========================================================================

    def _enter_position(
        self,
        portfolio: Portfolio,
        signal: dict,
        use_smart_sizing: bool = False,
        use_carver_sizing: bool = False,
        df: pd.DataFrame = None,
    ) -> bool:
        """Enter a new position."""
        symbol = signal["symbol"]
        entry_price = signal.get("entry_price")
        shares = signal.get("shares")

        # Validate required fields
        if entry_price is None or shares is None:
            self._logger.error(
                f"Signal missing entry_price or shares for {symbol}. Keys: {list(signal.keys())}"
            )
            return False
        if shares <= 0 or entry_price <= 0:
            self._logger.warning(
                f"Invalid shares/price for {symbol}: shares={shares}, price={entry_price}"
            )
            return False

        score = signal.get("score", 0)
        if score == 0:
            self._logger.warning(f"NEUTRAL signal (score=0) for {symbol} - skipping")
            return False
        direction = "long" if score > 0 else "short"

        # A5: Dynamic position sizing for SMART portfolio → core
        if use_smart_sizing:
            shares = calculate_smart_size(shares, score, self.config)

        # CARVER: ATR-based volatility targeting + Kelly + Transition states → core
        if use_carver_sizing and signal.get("atr", 0) > 0:
            equity = portfolio.get_equity()
            pnl_list = [t.pnl for t in portfolio.trades]
            transition_mult = get_transition_multiplier(
                self._get_transition_state(), self.config
            )
            shares = calculate_carver_size(
                equity,
                entry_price,
                signal["atr"],
                pnl_list,
                self.config,
                transition_mult,
            )
            if shares <= 0:
                self._logger.warning(f"CARVER sizing returned 0 shares for {symbol}")
                return False

        # Commission calculation → core
        commission = calculate_commission(
            shares,
            entry_price,
            symbol,
            self.config.commissions,
            self.config.leveraged_etfs,
        )

        total_cost = (shares * entry_price) + commission

        # FIX (2026-01-30): If not enough cash, reduce shares to fit (instead of skipping)
        if total_cost > portfolio.cash:
            is_crypto = self._is_crypto(symbol)
            available_for_shares = (
                portfolio.cash * 0.98
            )  # Leave 2% buffer for commission
            max_affordable_shares = available_for_shares / entry_price

            shares = max_affordable_shares if is_crypto else int(max_affordable_shares)

            if shares < (0.01 if is_crypto else 1):
                self._logger.debug(f"Insufficient cash for even 1 share of {symbol}")
                return False

            # Recalculate with adjusted shares
            commission = calculate_commission(
                shares,
                entry_price,
                symbol,
                self.config.commissions,
                self.config.leveraged_etfs,
            )
            total_cost = (shares * entry_price) + commission

            if total_cost > portfolio.cash:
                self._logger.debug(
                    f"Still insufficient cash after adjustment: ${total_cost:.0f} > ${portfolio.cash:.0f}"
                )
                return False

            self._logger.info(
                f"Adjusted {symbol} shares to fit cash: ${total_cost:.0f}"
            )

        # Reject positions too small to overcome fees
        position_value = shares * entry_price
        min_val = self.config.positions.min_position_value
        if position_value < min_val:
            self._logger.debug(
                f"Position too small for {symbol}: ${position_value:.0f} < ${min_val:.0f}"
            )
            return False

        # Create position using core Position type
        position = Position(
            symbol=symbol,
            direction=direction,
            entry_price=entry_price,
            shares=shares,
            stop_loss=signal["stop_loss"],
            target=signal["target"],
            entry_time=datetime.now(),
            entry_commission=commission,
            atr=signal.get("atr", 0),
            current_price=entry_price,
            highest_price=entry_price,
            lowest_price=entry_price,
            signal_quality=signal.get("entry_quality", ""),
            signal_score=signal.get("score", 0),
            partial_exit_done=False,
            entry_volume_ratio=signal.get("volume_ratio", 1.0),
            original_shares=shares,
        )

        # Atomic entry with rollback
        original_cash = portfolio.cash
        original_commissions = portfolio.total_commissions
        position_added = False

        try:
            portfolio.positions[symbol] = position
            position_added = True
            portfolio.cash -= total_cost
            portfolio.total_commissions += commission
        except Exception as e:
            self._logger.error(
                f"Error creating position for {symbol}: {e}", exc_info=True
            )
            if position_added and symbol in portfolio.positions:
                del portfolio.positions[symbol]
            portfolio.cash = original_cash
            portfolio.total_commissions = original_commissions
            return False

        # Log entry
        stop_loss = signal["stop_loss"]
        target = signal["target"]
        risk = abs(entry_price - stop_loss) if stop_loss else 0
        reward = abs(target - entry_price) if target else 0
        rr_ratio = reward / risk if risk > 0 else 0

        self._logger.info(
            f"[{portfolio.name}] ENTER {direction.upper()} {symbol} "
            f"@ ${entry_price:.4f} x {shares} shares "
            f"(SL=${stop_loss:.4f}, TP=${target:.4f}, R:R={rr_ratio:.1f}, "
            f"Commission=${commission:.2f})"
        )

        # Decision log
        self._log_decision(
            "ENTER",
            portfolio.name,
            symbol,
            f"{direction} @ ${entry_price:.4f}",
            {
                "price": entry_price,
                "shares": shares,
                "stop_loss": stop_loss,
                "target": target,
                "score": score,
                "quality": signal.get("entry_quality", ""),
                "commission": commission,
                "rr_ratio": rr_ratio,
            },
        )

        # Notification
        # FIX (2026-02-04): Correct argument order for add_entry_notification
        # Signature: (portfolio, symbol, price, shares, direction, stop_loss, target, score, risk_reward, quality)
        try:
            add_entry_notification(
                portfolio.name,
                symbol,
                entry_price,
                shares,
                direction,
                stop_loss,
                target,
                score,
                rr_ratio,
                signal.get("entry_quality", ""),  # 2026-02-04: Added quality
            )
        except Exception as e:
            self._logger.debug(f"Entry notification error: {e}")

        self.save_state()
        return True

    def _partial_exit_position(
        self, portfolio: Portfolio, symbol: str, shares_to_close: float, reason: str
    ) -> bool:
        """Execute a partial exit (SMART A1)."""
        if symbol not in portfolio.positions:
            return False

        position = portfolio.positions[symbol]
        price = position.current_price

        if shares_to_close >= position.shares:
            return self._exit_position(portfolio, symbol, reason)

        # Commission using core
        exit_commission = calculate_commission(
            shares_to_close,
            price,
            symbol,
            self.config.commissions,
            self.config.leveraged_etfs,
        )

        # P&L for partial - FIX (2026-02-02): Calculate NET P&L including commissions
        if position.direction == "long":
            gross_pnl = (price - position.entry_price) * shares_to_close
        else:
            gross_pnl = (position.entry_price - price) * shares_to_close

        # Pro-rate entry commission based on shares closed (matches V3 logic)
        original = (
            position.original_shares
            if position.original_shares > 0
            else position.shares
        )
        entry_commission_portion = (
            position.entry_commission * (shares_to_close / original)
            if original > 0
            else 0
        )

        # Net P&L = gross - entry_commission_portion - exit_commission
        pnl = gross_pnl - entry_commission_portion - exit_commission

        pnl_pct = position.get_pnl_pct(price)

        # Generate position ID for linking partial + final trades
        pos_id = (
            f"{symbol}_{position.entry_time.isoformat()}"
            if position.entry_time
            else f"{symbol}_{id(position)}"
        )

        # Create trade record using core Trade type
        trade = Trade(
            symbol=symbol,
            direction=position.direction,
            entry_price=position.entry_price,
            exit_price=price,
            shares=shares_to_close,
            pnl=pnl,
            pnl_pct=pnl_pct,
            exit_reason=reason,
            entry_time=position.entry_time,
            exit_time=datetime.now(),
            entry_commission=entry_commission_portion,
            exit_commission=exit_commission,
            signal_quality=position.signal_quality,
            signal_score=position.signal_score,
            mae=position.mae,
            mfe=position.mfe,
            is_partial=True,  # FIX: Mark as partial for accurate WR
            position_id=pos_id,  # FIX: Link to final exit
        )

        portfolio.trades.append(trade)

        # Update cash
        if position.direction == "long":
            portfolio.cash += shares_to_close * price - exit_commission
        else:
            portfolio.cash += (
                shares_to_close * (2 * position.entry_price - price) - exit_commission
            )
        portfolio.total_commissions += exit_commission

        # Reduce position
        position.shares -= shares_to_close
        position.partial_exit_done = True

        self._logger.info(
            f"[{portfolio.name}] PARTIAL EXIT {symbol} "
            f"x{shares_to_close:.4f} @ ${price:.2f} "
            f"(P&L=${pnl:.2f}, Reason={reason})"
        )

        self._log_decision(
            "PARTIAL_EXIT",
            portfolio.name,
            symbol,
            reason,
            {
                "shares_closed": shares_to_close,
                "shares_remaining": position.shares,
                "price": price,
                "pnl": pnl,
            },
        )

        # FIX (2026-02-04): Correct arguments for add_partial_exit_notification
        # Signature: (portfolio, symbol, pnl_pct, shares_closed_pct=50.0, pnl=0)
        try:
            # Calculate shares closed percentage (using original shares)
            shares_closed_pct = (
                (shares_to_close / original) * 100 if original > 0 else 50.0
            )
            add_partial_exit_notification(
                portfolio.name, symbol, pnl_pct, shares_closed_pct, pnl
            )
        except Exception as e:
            self._logger.debug(f"Partial exit notification error: {e}")

        self.save_state()
        return True

    def _exit_position(
        self,
        portfolio: Portfolio,
        symbol: str,
        reason: str,
        exit_price_override: float = None,
    ) -> bool:
        """Exit a full position."""
        if symbol not in portfolio.positions:
            return False

        position = portfolio.positions[symbol]
        price = exit_price_override if exit_price_override else position.current_price

        # Commission using core
        commission = calculate_commission(
            position.shares,
            price,
            symbol,
            self.config.commissions,
            self.config.leveraged_etfs,
        )

        # P&L
        if position.direction == "long":
            pnl = (price - position.entry_price) * position.shares
        else:
            pnl = (position.entry_price - price) * position.shares

        pnl_pct = position.get_pnl_pct(price)

        # Net P&L after commission
        net_pnl = pnl - commission - position.entry_commission

        # Generate position ID for linking partial + final trades
        pos_id = (
            f"{symbol}_{position.entry_time.isoformat()}"
            if position.entry_time
            else f"{symbol}_{id(position)}"
        )

        # Create trade record using core Trade type
        trade = Trade(
            symbol=symbol,
            direction=position.direction,
            entry_price=position.entry_price,
            exit_price=price,
            shares=position.shares,
            pnl=pnl,
            pnl_pct=pnl_pct,
            exit_reason=reason,
            entry_time=position.entry_time,
            exit_time=datetime.now(),
            entry_commission=position.entry_commission,
            exit_commission=commission,
            signal_quality=position.signal_quality,
            signal_score=position.signal_score,
            mae=position.mae,
            mfe=position.mfe,
            is_partial=False,  # FIX: Final exit (not partial)
            position_id=pos_id,  # FIX: Link to any partial exits
        )

        portfolio.trades.append(trade)

        # Update cash
        if position.direction == "long":
            portfolio.cash += position.shares * price - commission
        else:
            portfolio.cash += (
                position.shares * (2 * position.entry_price - price) - commission
            )
        portfolio.total_commissions += commission

        # Recently closed tracking
        portfolio.recently_closed[symbol] = datetime.now()

        # Remove position
        del portfolio.positions[symbol]

        # Update cooling period
        self._update_cooling_period(portfolio, trade)

        self._logger.info(
            f"[{portfolio.name}] EXIT {symbol} @ ${price:.2f} "
            f"(P&L=${pnl:.2f} / {pnl_pct:.1f}%, Net=${net_pnl:.2f}, "
            f"Reason={reason})"
        )

        self._log_decision(
            "EXIT",
            portfolio.name,
            symbol,
            reason,
            {
                "price": price,
                "pnl": pnl,
                "pnl_pct": pnl_pct,
                "net_pnl": net_pnl,
                "commission": commission,
                "hold_time": str(datetime.now() - position.entry_time)
                if position.entry_time
                else "unknown",
            },
        )

        try:
            # FIX (2026-02-02): Correct argument order for add_exit_notification
            # Signature: (portfolio, symbol, pnl, pnl_pct, reason, entry_price, exit_price, direction, entry_time)
            add_exit_notification(
                portfolio.name,
                symbol,
                pnl,
                pnl_pct,
                reason,
                position.entry_price,
                price,
                position.direction,
                entry_time=position.entry_time.isoformat()
                if position.entry_time
                else "",
            )
        except Exception as e:
            self._logger.debug(f"Exit notification error: {e}")

        self.save_state()
        return True

    def _update_position(
        self, portfolio_name: str, symbol: str, position: Position, price: float
    ) -> tuple[str | None, float | None]:
        """Update position and check exits. Delegates to core evaluate_exit().

        Returns:
            (exit_reason, exit_price) or (None, None) if no exit.
        """
        portfolio = self.portfolios.get(portfolio_name.lower())
        if not portfolio:
            return None, None

        # EOD check (I/O: calendar) - stays in v4
        # FIX (2026-02-02): Use symbol-specific EOD check like V3, not just US
        # This ensures European/Asian stocks close at their market's EOD
        if not self._is_crypto(symbol):
            try:
                eod_minutes = _cfg.market_hours.eod_close_minutes
                should_close, eod_reason = self.calendar.should_close_for_eod(
                    symbol, minutes_before_close=eod_minutes
                )
                if should_close:
                    return f"EOD_CLOSE ({eod_reason})", price
            except Exception as e:
                self._logger.debug(f"EOD check error for {symbol}: {e}")

        # Get adaptive ATR multiplier (I/O: automation module)
        try:
            atr_mult = get_adaptive_atr_multiplier()
        except Exception as e:
            self._logger.debug(f"ATR multiplier fetch error: {e}")
            atr_mult = 1.0

        # DELEGATE to core evaluate_exit
        decision = evaluate_exit(
            position=position,
            current_price=price,
            config=self.config,
            now=datetime.now(),
            adaptive_atr_multiplier=atr_mult,
            portfolio_name=portfolio_name,
        )

        if decision.should_exit:
            return decision.exit_reason, decision.exit_price

        return None, None

    def _check_smart_exits(
        self,
        portfolio: Portfolio,
        symbol: str,
        position: Position,
        current_price: float,
    ) -> None:
        """Check SMART-specific exits (A1 partial profit). Delegates to core."""
        # A1: Partial exit check via core
        partial_decision = check_smart_partial_exit(
            position, current_price, self.config
        )
        if partial_decision.should_exit and partial_decision.is_partial:
            self._partial_exit_position(
                portfolio,
                symbol,
                partial_decision.partial_shares,
                partial_decision.exit_reason,
            )
            # Move to breakeven after partial
            if symbol in portfolio.positions:
                pos = portfolio.positions[symbol]
                pos.at_breakeven = True
                if pos.direction == "long":
                    pos.trailing_stop = max(pos.trailing_stop or 0, pos.entry_price)
                else:
                    pos.trailing_stop = min(
                        pos.trailing_stop or pos.entry_price * 2, pos.entry_price
                    )

    def _check_hybrid_exits(
        self,
        portfolio: Portfolio,
        symbol: str,
        position: Position,
        current_price: float,
    ) -> None:
        """Check HYBRID-specific exits (A1 for crypto only)."""
        if self._is_crypto(symbol):
            self._check_smart_exits(portfolio, symbol, position, current_price)

    def _check_carver_exits(
        self,
        portfolio: Portfolio,
        symbol: str,
        position: Position,
        current_price: float,
    ) -> None:
        """
        Check CARVER-specific exits (A1 partial profit).

        2026-02-04: Added based on backtest analysis showing +$151 improvement
        when CARVER uses partial exit (WR improved from 42% to 56.8%).

        CARVER uses same partial exit logic as SMART:
        - Partial exit at +1.5% for stocks, +2.5% for crypto
        - Moves stop to breakeven after partial
        """
        # A1: Partial exit check via core (same as SMART)
        partial_decision = check_smart_partial_exit(
            position, current_price, self.config
        )
        if partial_decision.should_exit and partial_decision.is_partial:
            self._partial_exit_position(
                portfolio,
                symbol,
                partial_decision.partial_shares,
                partial_decision.exit_reason,
            )
            # Move to breakeven after partial
            if symbol in portfolio.positions:
                pos = portfolio.positions[symbol]
                pos.at_breakeven = True
                if pos.direction == "long":
                    pos.trailing_stop = max(pos.trailing_stop or 0, pos.entry_price)
                else:
                    pos.trailing_stop = min(
                        pos.trailing_stop or pos.entry_price * 2, pos.entry_price
                    )

    def _check_max_exits(
        self,
        portfolio: Portfolio,
        symbol: str,
        position: Position,
        current_price: float,
    ) -> str | None:
        """
        Check MAX-specific exit conditions with differentiated crypto vs stock parameters.

        CRYPTO:
        - Partial profit at +2.0% (vs SMART's +2.5%)
        - Time exit after 24h (if profit < 1%)
        - Tiered trailing at +2.0% (tier1) and +4.0% (tier2)

        STOCKS:
        - Partial profit at +1.5% (lower than crypto)
        - Time exit after 48h (if profit < 1%)
        - Tiered trailing at +1.5% (tier1) and +3.0% (tier2)

        Returns exit reason if should close, None otherwise.
        Handles partial exits internally.
        """
        is_crypto = self._is_crypto(symbol)

        # FIX (2026-02-02): Update position.current_price BEFORE partial exit
        # to ensure trade record uses fresh price, not stale price from previous scan
        position.current_price = current_price

        # Get differentiated parameters
        if is_crypto:
            partial_pct = MAX_PARTIAL_CRYPTO
            max_hold_hours = MAX_CRYPTO_HOLD_HOURS
        else:
            partial_pct = MAX_PARTIAL_STOCK
            max_hold_hours = MAX_STOCK_HOLD_HOURS

        # Get config values
        min_partial_shares = 0.01 if is_crypto else 1
        time_exit_min_profit = 1.0  # Minimum 1% profit to hold past max_hold_hours

        # Partial Profit Taking (differentiated threshold)
        if not position.partial_exit_done:
            pnl_pct = position.get_pnl_pct(current_price)
            if pnl_pct >= (partial_pct * 100):  # Convert from decimal to percentage
                # Close 50% of position
                shares_to_close = position.shares * MAX_PARTIAL_FRACTION
                if shares_to_close > min_partial_shares and self._partial_exit_position(
                    portfolio, symbol, shares_to_close, "PARTIAL_PROFIT"
                ):
                    position.partial_exit_done = True
                    # Calculate true breakeven including commissions
                    original_shares = (
                        position.original_shares
                        if position.original_shares > 0
                        else (
                            position.shares / MAX_PARTIAL_FRACTION
                            if MAX_PARTIAL_FRACTION > 0
                            else position.shares
                        )
                    )
                    commission_per_share = (
                        (position.entry_commission / original_shares)
                        if original_shares > 0
                        else 0
                    ) * 2  # Round-trip
                    if position.direction == "long":
                        true_breakeven = position.entry_price + commission_per_share
                    else:
                        true_breakeven = position.entry_price - commission_per_share
                    position.stop_loss = true_breakeven
                    position.trailing_stop = true_breakeven
                    position.at_breakeven = True
                    asset_type = "crypto" if is_crypto else "stock"
                    self._log_decision(
                        "PARTIAL_EXIT",
                        "MAX",
                        symbol,
                        reason=f"PARTIAL_PROFIT pnl={pnl_pct:.1f}%",
                        details={
                            "pnl_pct": pnl_pct,
                            "shares_closed": shares_to_close,
                            "shares_remaining": position.shares,
                            "asset_type": asset_type,
                        },
                    )

        # Time-Based Exit (differentiated hold hours)
        if position.entry_time is None:
            return None
        hold_time = datetime.now() - position.entry_time
        hold_hours = hold_time.total_seconds() / 3600
        if hold_hours > max_hold_hours:
            pnl_pct = position.get_pnl_pct(current_price)
            if pnl_pct < time_exit_min_profit:  # Not profitable enough to hold longer
                return "TIME_EXIT"

        return None

    def _check_protective_close(
        self, position: Position, price: float
    ) -> tuple[str | None, float | None]:
        """
        Check protective close rules for overnight holding strategy (2026-01-31).

        Rules:
        1. Loss + High Volatility: Close if position is losing AND VIX > 25
           (avoid holding losing positions into volatile overnight session)
        2. Flat Position: Close if position hasn't moved much after 4+ hours
           (opportunity cost, position not working as expected)

        Only applies to stocks, not crypto (crypto has 24h max hold).

        Returns:
            (exit_reason, exit_price) if should close, (None, None) otherwise
        """
        # Skip for crypto (handled separately with 24h max hold)
        if self._is_crypto(position.symbol):
            return (None, None)

        # Get overnight holding config
        oh_cfg = _cfg._raw.get("overnight_holding", {})

        # Check if overnight holding is enabled
        if not oh_cfg.get("enabled", False):
            return (None, None)

        # Check if protective close is enabled
        prot_cfg = oh_cfg.get("protective_close", {})
        if not prot_cfg.get("enabled", True):
            return (None, None)

        pnl_pct = position.get_pnl_pct(price)

        # Rule 1: Loss + High Volatility
        loss_vol_cfg = prot_cfg.get("loss_volatility", {})
        if loss_vol_cfg.get("enabled", True):
            min_loss_pct = loss_vol_cfg.get("min_loss_pct", 0.0)
            vix_threshold = loss_vol_cfg.get("vix_threshold", 25.0)

            is_losing = pnl_pct < min_loss_pct
            # Use _get_vix_level() to get current VIX (fail-close at 30.0)
            current_vix = self._get_vix_level()
            is_high_vol = current_vix > vix_threshold

            if is_losing and is_high_vol:
                self._logger.info(
                    f"PROTECTIVE_CLOSE: {position.symbol} - Loss ({pnl_pct:.2f}%) + "
                    f"High VIX ({current_vix:.1f}>{vix_threshold})"
                )
                return (
                    f"PROTECTIVE_CLOSE (loss + VIX={current_vix:.1f})",
                    price,
                )

        # Rule 2: Flat Position (no progress after N hours)
        flat_cfg = prot_cfg.get("flat_position", {})
        if flat_cfg.get("enabled", True):
            min_hold_hours = flat_cfg.get("min_hold_hours", 4)
            max_movement_pct = flat_cfg.get("max_movement_pct", 0.5)

            hold_hours = (datetime.now() - position.entry_time).total_seconds() / 3600

            if hold_hours >= min_hold_hours:
                price_movement_pct = abs(pnl_pct)
                if price_movement_pct < max_movement_pct:
                    self._logger.info(
                        f"PROTECTIVE_CLOSE: {position.symbol} - Flat position "
                        f"({pnl_pct:.2f}%, held {hold_hours:.1f}h)"
                    )
                    return (
                        f"PROTECTIVE_CLOSE (flat {hold_hours:.1f}h, {pnl_pct:.2f}%)",
                        price,
                    )

        return (None, None)

    # =========================================================================
    # SIGNAL-AWARE TRAILING (Section 12)
    # =========================================================================

    def _check_signal_still_valid(
        self, symbol: str, direction: str
    ) -> tuple[bool, float]:
        """Check if current signal still supports position direction.

        FIX (2026-02-01): Use cached signal from scan instead of fresh fetch.
        This avoids ~14 extra API calls per cycle (one per open position).
        """
        try:
            # Use cached signal (populated during scan) instead of fresh fetch
            signal = self._get_signal_smart(symbol)
            if signal is None:
                return True, 0  # No signal = don't exit (conservative)

            score = signal.get("score", 0)
            if direction == "long":
                return score > 0, score
            else:
                return score < 0, score

        except Exception as e:
            self._logger.debug(f"Signal re-evaluation error: {e}")
            return True, 0

    def _try_signal_aware_reset(
        self, portfolio_name: str, symbol: str, position: Position, current_price: float
    ) -> bool:
        """Signal-aware V1: Try to reset trailing stop instead of exiting.

        Returns True if position should be HELD (trailing reset), False if should exit.
        """
        sa = self.config.signal_aware

        if not sa.v1_enabled:
            return False

        if portfolio_name.lower() not in sa.portfolios:
            return False

        if position.trailing_resets >= sa.v1_max_resets:
            return False

        # Cooldown check
        if position.last_reset_time:
            elapsed = (datetime.now() - position.last_reset_time).total_seconds() / 60
            if elapsed < sa.v1_cooldown_minutes:
                return False

        # Check signal
        still_valid, score = self._check_signal_still_valid(symbol, position.direction)
        if still_valid and abs(score) >= sa.v1_min_score:
            # Reset trailing stop
            position.trailing_resets += 1
            position.last_reset_time = datetime.now()

            # Reset trailing to current ATR-based level
            if position.atr > 0:
                atr_mult = self.config.get_atr_trail_multiplier(symbol)
                trail_distance = position.atr * atr_mult
                if position.direction == "long":
                    position.trailing_stop = position.highest_price - trail_distance
                else:
                    position.trailing_stop = position.lowest_price + trail_distance

            self._logger.info(
                f"[{portfolio_name}] Signal-aware RESET trailing for {symbol} "
                f"(reset #{position.trailing_resets}, score={score})"
            )
            return True

        return False

    def _try_signal_aware_hold_v2(
        self, portfolio_name: str, symbol: str, position: Position, current_price: float
    ) -> bool:
        """Signal-aware V2: Hold unless opposing signal exists.

        Returns True if position should be HELD, False if should exit.
        """
        sa = self.config.signal_aware

        if not sa.v2_enabled:
            return False

        if portfolio_name.lower() not in sa.portfolios:
            return False

        if position.trailing_holds >= sa.v2_max_holds:
            return False

        # Cooldown check
        if position.last_reset_time:
            elapsed = (datetime.now() - position.last_reset_time).total_seconds() / 60
            if elapsed < sa.v2_cooldown_minutes:
                return False

        # Check for opposing signal
        _, score = self._check_signal_still_valid(symbol, position.direction)

        # Only exit if there's a strong opposing signal
        is_opposing = False
        if (
            position.direction == "long"
            and score < -sa.v2_min_opposing_score
            or position.direction == "short"
            and score > sa.v2_min_opposing_score
        ):
            is_opposing = True

        if not is_opposing:
            # Hold position
            self._record_v2_hold(portfolio_name, symbol, position, score)
            return True

        return False

    def _record_v2_hold(
        self, portfolio_name: str, symbol: str, position: Position, score: float
    ) -> None:
        """Record a V2 hold event."""
        position.trailing_holds += 1
        position.last_reset_time = datetime.now()

        self._logger.info(
            f"[{portfolio_name}] Signal-aware V2 HOLD {symbol} "
            f"(hold #{position.trailing_holds}, score={score})"
        )

    # =========================================================================
    # REGIME TRANSITIONS (for CARVER sizing)
    # =========================================================================

    def _get_transition_state(self) -> str:
        """Get current regime transition state for CARVER sizing."""
        regime = self.current_regime
        if regime == "BULL":
            return "BULL_ESTABLISHED"
        elif regime == "BEAR":
            return "BEAR_ESTABLISHED"
        return "SIDEWAYS"

    # =========================================================================
    # SCANNING (Section 13)
    # =========================================================================

    def scan_for_signals(self) -> list[dict]:
        """Scan all symbols for trading signals using batch fetching (like V3).

        FIX (2026-02-01): Ported batch fetching from V3 for 10-20x faster scans.
        Instead of 78 individual API calls, we now do ~4 batch calls (one per timeframe).
        """
        symbols = list(self.validated_symbols.keys())

        if not symbols:
            self._logger.warning("No symbols in validated_symbols")
            return []

        signals = []
        errors = 0

        # Group symbols by timeframe (like V3)
        by_timeframe: dict[str, list[str]] = {}
        for symbol in symbols:
            tf = self._get_timeframe(symbol)
            by_timeframe.setdefault(tf, []).append(symbol)

        # BATCH FETCH: Launch all timeframe fetches in parallel (ported from V3)
        fetch_tasks = {}  # timeframe -> (future, symbols, period)

        with ThreadPoolExecutor(max_workers=4) as executor:
            # Submit all timeframe fetches in parallel
            for timeframe, tf_symbols in by_timeframe.items():
                # Sort symbols by priority
                tf_symbols = self._sort_symbols_by_priority(tf_symbols)

                # Filter symbols by market hours (skip closed markets)
                symbols_to_fetch = []
                for symbol in tf_symbols:
                    if not self._is_crypto(symbol) and not self.calendar.is_market_open(
                        symbol
                    ):
                        continue
                    symbols_to_fetch.append(symbol)

                if not symbols_to_fetch:
                    continue

                # Set period based on timeframe
                period = "60d" if timeframe in ["4h", "1h"] else "5d"

                # Submit batch fetch (PARALLEL!)
                self._logger.info(
                    f"Batch fetching {len(symbols_to_fetch)} symbols ({timeframe})"
                )
                future = executor.submit(
                    self._data_fetcher.fetch_batch,
                    symbols_to_fetch,
                    interval=timeframe,
                    period=period,
                )
                fetch_tasks[timeframe] = (future, symbols_to_fetch, period)

            # Process results as they complete
            for timeframe, (future, symbols_to_fetch, _period) in fetch_tasks.items():
                try:
                    batch_data = future.result(timeout=BATCH_TIMEOUT)
                    successful = sum(1 for v in batch_data.values() if v is not None)
                    self._logger.info(
                        f"Batch complete ({timeframe}): {successful}/{len(symbols_to_fetch)} OK"
                    )
                except Exception as e:
                    self._logger.error(f"Batch fetch FAILED for {timeframe}: {e}")
                    batch_data = dict.fromkeys(symbols_to_fetch)

                # Process signals from this timeframe's batch
                for symbol in symbols_to_fetch:
                    try:
                        df = batch_data.get(symbol)
                        if df is None or len(df) < MIN_TREND_BARS:
                            continue

                        signal_obj = self.strategy.generate_signal(df, symbol)
                        if signal_obj is None or signal_obj.score == 0:
                            continue

                        # Convert TradingSignal to dict (same as V3)
                        signal = {
                            "symbol": symbol,
                            "score": signal_obj.score,
                            "direction": signal_obj.direction,
                            "entry_quality": signal_obj.entry_quality,
                            "entry_price": signal_obj.price,
                            "stop_loss": signal_obj.stop_loss,
                            "target": signal_obj.target,
                            "risk_reward": signal_obj.risk_reward,
                        }

                        er = self._calculate_efficiency_ratio(df)
                        signal["efficiency_ratio"] = er
                        atr = self._calculate_atr(df)
                        signal["atr"] = atr

                        # FIX (2026-02-05): Validate signal before caching to reject NaN/bad data
                        if not validate_signal(
                            signal, symbol=symbol, strict=True, log_rejections=True
                        ):
                            self._logger.warning(
                                f"[SCAN_REJECT] {symbol} - Signal failed validation, skipping"
                            )
                            continue

                        # FIX (2026-02-01): Cache signal for signal-aware trailing stop
                        signal["_cache_time"] = time.time()
                        with self._signal_cache_lock:  # P2-20 FIX
                            self._signal_cache[symbol] = signal

                        price = self._get_current_price(symbol)
                        if price:
                            signal["price"] = price

                        # Calculate shares (required for _enter_position)
                        equity = min(
                            self.portfolios["conservative"].get_equity(),
                            self.portfolios["hybrid"].get_equity(),
                            self.portfolios["smart"].get_equity(),
                            self.portfolios["carver"].get_equity(),
                            self.portfolios["max"].get_equity(),
                        )
                        max_position_pct = (
                            self.config.positions.max_position_pct
                        )  # already a fraction (0.20 = 20%)
                        vix_adjustment = self._get_vix_adjustment()
                        max_position = equity * max_position_pct * vix_adjustment
                        signal_price = price if price else signal_obj.price
                        if signal_price > 0:
                            # Convert to USD for position sizing (international stocks)
                            price_usd = get_price_in_usd(signal_price, symbol)
                            shares = max_position / price_usd
                            is_crypto = self._is_crypto(symbol)
                            if not is_crypto:
                                shares = int(shares)
                            signal["shares"] = (
                                shares if shares >= (0.01 if is_crypto else 1) else 0
                            )
                        else:
                            signal["shares"] = 0

                        # Store df reference for momentum/volume checks
                        signal["_df"] = df

                        signals.append(signal)
                    except Exception as e:
                        self._logger.debug(f"Scan error for {symbol}: {e}")
                        errors += 1

        # Sort by absolute score (highest first)
        signals.sort(key=lambda s: abs(s.get("score", 0)), reverse=True)

        # 2026-02-05 v8: Pre-fetch correlation data for positions + qualifying signals
        # Use PARALLEL fetch to avoid sequential 10s delays
        symbols_to_prefetch: set[str] = set()

        # Add all open position symbols
        for portfolio in self.portfolios.values():
            symbols_to_prefetch.update(portfolio.positions.keys())

        # Add signals that pass criteria (will need correlation check)
        for sig in signals:
            sym = sig.get("symbol", "")
            is_crypto = self._is_crypto(sym)
            direction = sig.get("direction", "")
            quality = sig.get("entry_quality", "POOR")
            score = abs(sig.get("score", 0))
            rr = sig.get("risk_reward", 0)

            # Check if signal passes basic criteria
            if is_crypto:
                regime_ok = True  # Crypto allows both directions
            else:
                is_long = direction in ["LONG", "STRONG_LONG"]
                regime = self.current_regime
                if direction == "NEUTRAL":
                    regime_ok = False
                elif is_long:
                    regime_ok = regime in ["BULL", "SIDEWAYS"]
                else:
                    regime_ok = regime in ["BEAR", "SIDEWAYS"]

            if (
                regime_ok
                and quality in ("EXCELLENT", "GOOD")
                and score >= 40
                and rr >= 1.1
            ):
                symbols_to_prefetch.add(sym)

        symbols_to_prefetch.discard("")

        if symbols_to_prefetch:
            self._logger.info(
                f"Pre-fetching correlation data for {len(symbols_to_prefetch)} symbols (parallel)"
            )
            fetch_start = time.time()
            futures = []
            for sym in symbols_to_prefetch:
                future = self._scan_executor.submit(self._get_cached_price_data, sym)
                futures.append((sym, future))
            # Wait for all with short timeout (don't block too long)
            for _sym, future in futures:
                try:
                    future.result(timeout=10)
                except Exception as e:
                    self._logger.debug(f"Correlation pre-fetch failed for {_sym}: {e}")
            self._logger.info(
                f"Correlation pre-fetch completed in {time.time() - fetch_start:.1f}s"
            )

        # Build portfolio entry flags for each signal (V3 parity - 2026-02-03)
        for sig in signals:
            sym = sig.get("symbol", "")
            df = sig.pop("_df", None)
            # MO/VL calculation uses df from _df key (set during scan)
            is_crypto = self._is_crypto(sym)
            direction = sig.get("direction", "")
            is_long = direction in ["LONG", "STRONG_LONG"]

            # Regime check (V3 parity)
            regime = self.crypto_regime if is_crypto else self.current_regime
            if direction == "NEUTRAL":
                regime_ok = False
            elif is_crypto:
                # Crypto: allow both directions (decoupled from SPY regime)
                regime_ok = True
            elif is_long:
                regime_ok = regime in ["BULL", "SIDEWAYS"]
            else:  # SHORT
                regime_ok = regime in ["BEAR", "SIDEWAYS"]

            # Sector regime check
            sector_regime_ok = True
            if direction != "NEUTRAL" and self.sector_regime is not None:
                try:
                    can_trade, _, _ = self.sector_regime.should_trade_with_sector(
                        sym, "long" if is_long else "short"
                    )
                    sector_regime_ok = can_trade
                except Exception as e:
                    self._logger.debug(f"Sector regime check error for {sym}: {e}")
                    sector_regime_ok = False

            # Momentum and volume (from df if available)
            # FIX (2026-02-04): Calculate momentum_bars_count for display
            # FIX (2026-02-04): Start from bar -2 (skip most recent bar which may be noise)
            momentum_ok = False
            momentum_bars_count = 0
            volume_mult = None
            if df is not None and len(df) >= 5:
                try:
                    # FIX (2026-02-05): HybridFetcher returns lowercase column names
                    close_col = "close" if "close" in df.columns else "Close"
                    closes = df[close_col].values
                    # Count consecutive momentum bars starting from -2 (skip last bar)
                    # This is more forgiving as the last bar might be a retracement
                    for i in range(2, min(12, len(closes))):
                        if is_long:
                            if closes[-i] > closes[-i - 1]:
                                momentum_bars_count += 1
                            else:
                                break
                        else:
                            if closes[-i] < closes[-i - 1]:
                                momentum_bars_count += 1
                            else:
                                break
                    # Momentum OK if at least 2 consecutive bars
                    momentum_ok = momentum_bars_count >= 2

                    # Volume multiplier - compare last bar to 20-bar average
                    # FIX (2026-02-05): HybridFetcher returns lowercase column names
                    vol_col = "volume" if "volume" in df.columns else "Volume"
                    if vol_col in df.columns:
                        vol = df[vol_col].values
                        # Filter out zero volumes before calculating average
                        valid_vol = vol[-21:-1] if len(vol) >= 21 else vol[:-1]
                        valid_vol = valid_vol[valid_vol > 0]
                        if len(valid_vol) >= 5:  # Need enough data
                            avg_vol = valid_vol.mean()
                            last_vol = vol[-1]
                            if avg_vol > 0 and last_vol > 0:
                                volume_mult = last_vol / avg_vol
                except Exception as e:
                    self._logger.debug(f"Momentum/volume calc error for {sym}: {e}")

            # Store regime fields (V3 parity)
            sig["regime_ok"] = regime_ok
            sig["sector_regime_ok"] = sector_regime_ok
            sig["momentum_ok"] = momentum_ok
            sig["momentum_bars_count"] = momentum_bars_count
            sig["volume_mult"] = volume_mult

            # Check each portfolio and store individual flags
            # 2026-02-04 FIX: New flag logic:
            # - UPPERCASE = would enter (passes all filters)
            # - lowercase = holding position
            # - "-" = signal doesn't pass criteria (VX!!, SC!!, bad quality/score/RR)
            # - "€" = signal passes ALL criteria but no cash
            # - "!" = signal passes ALL criteria but correlation conflict
            # - "*" = signal passes ALL criteria but max positions reached
            flags = []
            con_ok = hybrid_ok = smart_ok = carver_ok = max_ok = False
            flag_letters = {
                "conservative": "c",
                "hybrid": "h",
                "smart": "s",
                "carver": "k",
                "max": "m",
            }

            # Extract signal fields for per-portfolio criteria check
            score = sig.get("score", 0)
            quality = sig.get("entry_quality", "POOR")
            rr = sig.get("risk_reward", 0)
            er = sig.get("efficiency_ratio", 0)

            # Pre-compute per-portfolio signal criteria (avoids B023 closure lint)
            _portfolio_criteria: dict[str, bool] = {}
            _base_ok = (
                regime_ok and sector_regime_ok and quality in ("EXCELLENT", "GOOD")
            )
            for _pn in self.portfolios:
                if not _base_ok:
                    _portfolio_criteria[_pn] = False
                    continue
                if _pn == "max":
                    max_cfg = self.config.max_portfolio
                    entry_cfg = (
                        max_cfg.entry_crypto if is_crypto else max_cfg.entry_stock
                    )
                    if abs(score) < entry_cfg.min_score:
                        _portfolio_criteria[_pn] = False
                        continue
                    # Dynamic R:R based on VIX
                    if entry_cfg.dynamic_rr:
                        vix = self.current_vix or 20.0
                        if vix > 25:
                            _min_rr = entry_cfg.rr_high_vol
                        elif vix < 15:
                            _min_rr = entry_cfg.rr_low_vol
                        else:
                            _min_rr = entry_cfg.rr_normal_vol
                    else:
                        _min_rr = entry_cfg.min_rr_ratio
                    if rr > 0 and rr < _min_rr:
                        _portfolio_criteria[_pn] = False
                        continue
                else:
                    thresholds = self.config.get_entry_thresholds(_pn)
                    if abs(score) < thresholds.min_score:
                        _portfolio_criteria[_pn] = False
                        continue
                    if rr > 0 and rr < self.config.risk.min_risk_reward:
                        _portfolio_criteria[_pn] = False
                        continue
                _portfolio_criteria[_pn] = True

            def get_flag_symbol(
                can: bool, reason: str, letter: str, signal_ok: bool
            ) -> str:
                r"""Determine flag symbol based on entry result and reason.

                2026-02-06: Per-portfolio criteria with UPPERCASE distinction:
                1. Pass criteria? No → "-"
                2. Correlation conflict? Yes → "!"
                3. Max positions? Yes → "*"
                4. No cash? Yes → "€"
                5. Would enter? Yes → UPPERCASE letter
                """
                # 1. If signal doesn't pass basic criteria, always show "-"
                if not signal_ok:
                    return "-"

                # Signal passes criteria - check blocking reasons in order
                reason_lower = reason.lower()

                # 2. Correlation conflict
                if "correlation" in reason_lower:
                    return "!"

                # 3. Max positions (only actual position limit messages)
                if reason.startswith("Max ") and "position" in reason_lower:
                    return "*"

                # 4. No cash
                if "insufficient cash" in reason_lower:
                    return "€"

                # 5. Would enter - show UPPERCASE letter
                if can:
                    return letter.upper()

                # Other blocking reasons (signal criteria not fully met)
                return "-"

            # 2026-02-05 v8: Correlation data pre-fetched in parallel above
            # No per-signal fetch here - use cached data only

            # 2026-02-05 FIX v8: Flag generation with cached correlation
            # Order: 1.criteria → 2.correlation (cached) → 3.max positions → 4.cash → 5.letter
            for pname, portfolio in self.portfolios.items():
                letter = flag_letters.get(pname, "-")

                # Check if portfolio already holds this symbol
                if sym in portfolio.positions:
                    flags.append(letter)  # lowercase = holding
                    if pname == "conservative":
                        con_ok = True
                    elif pname == "hybrid":
                        hybrid_ok = True
                    elif pname == "smart":
                        smart_ok = True
                    elif pname == "carver":
                        carver_ok = True
                    elif pname == "max":
                        max_ok = True
                else:
                    can = False
                    reason = ""
                    snapshot = portfolio.to_snapshot(self.config)
                    limits = self.config.positions

                    # 1. Signal must pass portfolio-specific criteria
                    if not _portfolio_criteria.get(pname, False):
                        reason = "Signal criteria not met"

                    # 2. Correlation check (cached only - no I/O)
                    elif portfolio.positions:
                        corr_ok, corr_reason = self._check_correlation_cached_only(
                            sym, portfolio
                        )
                        if corr_ok is False:  # Explicit False = correlation conflict
                            reason = f"Correlation: {corr_reason}"
                        # corr_ok=None means no cached data, skip to next check

                    # 3. Max positions check
                    if not reason:
                        if snapshot.num_positions >= limits.max_total:
                            reason = "Max positions reached"
                        elif is_crypto and snapshot.num_crypto >= limits.max_crypto:
                            reason = "Max crypto positions"

                    # 4. Cash check
                    if not reason and portfolio.cash < 100:
                        reason = "Insufficient cash"

                    # 5. All checks passed - would likely enter
                    if not reason:
                        can = True
                        reason = "OK"

                    # Set _ok flags
                    if pname == "conservative":
                        con_ok = can
                    elif pname == "hybrid":
                        hybrid_ok = can
                    elif pname == "smart":
                        smart_ok = can
                    elif pname == "carver":
                        carver_ok = can
                    elif pname == "max":
                        max_ok = can

                    flags.append(
                        get_flag_symbol(
                            can,
                            reason,
                            letter,
                            _portfolio_criteria.get(pname, False),
                        )
                    )

            # Store individual portfolio flags (V3 parity)
            sig["con_ok"] = con_ok
            sig["hybrid_ok"] = hybrid_ok
            sig["smart_ok"] = smart_ok
            sig["carver_ok"] = carver_ok
            sig["max_ok"] = max_ok
            sig["portfolio_flags"] = "".join(flags)

        self._logger.info(
            f"Scan complete: {len(signals)} signals from {len(symbols)} symbols ({errors} errors)"
        )

        # Save signals
        self._save_signals(signals)

        return signals

    # =========================================================================
    # MAIN CYCLE + RUN (Section 14)
    # =========================================================================

    def _update_all_positions(self) -> None:
        """Update all positions across all portfolios."""
        for pname, portfolio in self.portfolios.items():
            symbols_to_exit = []

            for symbol, position in list(portfolio.positions.items()):
                try:
                    price = self._get_current_price(symbol)
                    if price is None or price <= 0:
                        continue

                    # Update price tracking (core handles this in evaluate_exit)
                    position.current_price = price
                    # FIX (2026-02-04): Track MAE/MFE for trade analysis
                    position.update_mae_mfe(price)

                    # Protective close check (2026-01-31): Close losing+volatile or flat positions
                    # This runs before other exit checks to protect overnight positions proactively
                    protective_reason, protective_price = self._check_protective_close(
                        position, price
                    )
                    if protective_reason:
                        symbols_to_exit.append(
                            (symbol, protective_reason, protective_price)
                        )
                        continue

                    # Check SMART/HYBRID/CARVER/MAX specific exits first
                    if pname == "smart":
                        self._check_smart_exits(portfolio, symbol, position, price)
                        if symbol not in portfolio.positions:
                            continue  # Partial exit might have removed it
                    elif pname == "hybrid":
                        self._check_hybrid_exits(portfolio, symbol, position, price)
                        if symbol not in portfolio.positions:
                            continue
                    elif pname == "carver":
                        # 2026-02-04: Added partial exit for CARVER (backtest showed +$151 improvement)
                        self._check_carver_exits(portfolio, symbol, position, price)
                        if symbol not in portfolio.positions:
                            continue  # Partial exit might have removed it
                    elif pname == "max":
                        # FIX (2026-02-02): Add missing MAX exit checks
                        exit_reason = self._check_max_exits(
                            portfolio, symbol, position, price
                        )
                        if symbol not in portfolio.positions:
                            continue  # Partial exit might have removed it
                        if exit_reason:
                            # Time exit from MAX-specific logic
                            symbols_to_exit.append((symbol, exit_reason, price))
                            continue

                    # Main exit check via core
                    exit_reason, exit_price = self._update_position(
                        pname, symbol, position, price
                    )

                    if exit_reason:
                        # Signal-aware trailing check (V1 and V2)
                        if "TRAILING_STOP" in str(exit_reason):
                            # FIX (2026-02-01): Skip signal-aware for closed markets
                            # Avoids individual data fetches for stocks during weekends
                            market_open = self._is_crypto(
                                symbol
                            ) or self.calendar.is_market_open(symbol)
                            if market_open:
                                # Try V1 reset first
                                if self._try_signal_aware_reset(
                                    pname, symbol, position, price
                                ):
                                    continue
                                # Try V2 hold
                                if self._try_signal_aware_hold_v2(
                                    pname, symbol, position, price
                                ):
                                    continue

                        symbols_to_exit.append((symbol, exit_reason, exit_price))

                except Exception as e:
                    self._logger.error(f"[{pname}] Error updating {symbol}: {e}")

            # Execute exits
            for symbol, reason, exit_price in symbols_to_exit:
                self._exit_position(portfolio, symbol, reason, exit_price)

    def _close_us_positions(self) -> None:
        """Close US stock positions at end of day."""
        if not self._should_close_us_positions():
            return

        for _pname, portfolio in self.portfolios.items():
            for symbol in list(portfolio.positions.keys()):
                if (
                    not self._is_crypto(symbol)
                    and not self._is_leveraged_etf(symbol)
                    and self._is_us_stock(symbol)
                ):
                    self._exit_position(portfolio, symbol, "EOD_CLOSE")

    def _check_sector_movements(self) -> None:
        """Check sector movements for early exit signals."""
        for pname, portfolio in self.portfolios.items():
            for symbol in list(portfolio.positions.keys()):
                if symbol in SECTOR_CORRELATIONS:
                    try:
                        sector_info = SECTOR_CORRELATIONS[symbol]
                        underlying = sector_info["underlying"]
                        corr = sector_info["correlation"]

                        # Fetch underlying data
                        ul_data = self._fetch_data(
                            underlying, period="5d", interval="1h"
                        )
                        if ul_data is None or len(ul_data) < 5:
                            continue

                        # Check for significant move against position
                        recent_change = (
                            ul_data["close"].iloc[-1] - ul_data["close"].iloc[-5]
                        ) / ul_data["close"].iloc[-5]

                        position = portfolio.positions[symbol]
                        # Use TradingConfig property (defined in src/config.py)
                        threshold = _cfg.sector_move_threshold

                        # If correlated and underlying moved significantly against us
                        if position.direction == "long":
                            if corr > 0 and recent_change < -threshold:
                                self._logger.info(
                                    f"[{pname}] Sector move exit: {underlying} down {recent_change:.1%}"
                                )
                                self._exit_position(
                                    portfolio,
                                    symbol,
                                    f"SECTOR_MOVE ({underlying} {recent_change:.1%})",
                                )
                            elif corr < 0 and recent_change > threshold:
                                self._logger.info(
                                    f"[{pname}] Sector move exit: {underlying} up {recent_change:.1%}"
                                )
                                self._exit_position(
                                    portfolio,
                                    symbol,
                                    f"SECTOR_MOVE ({underlying} {recent_change:.1%})",
                                )

                    except Exception as e:
                        self._logger.debug(f"Sector check error for {symbol}: {e}")

    def _process_close_requests(self) -> None:
        """Process manual close requests from Telegram."""
        with self._close_lock:
            requests = dict(self.close_requests)
            self.close_requests.clear()

        for symbol, requester in requests.items():
            closed = False
            for _pname, portfolio in self.portfolios.items():
                if symbol in portfolio.positions:
                    self._exit_position(portfolio, symbol, f"MANUAL ({requester})")
                    closed = True

            if closed:
                self._logger.info(f"Manual close: {symbol} (requested by {requester})")
                try:
                    add_manual_close_notification(symbol, requester)
                except Exception as e:
                    self._logger.debug(f"Manual close notification error: {e}")
            else:
                self._logger.warning(
                    f"Manual close failed: {symbol} not found in any portfolio"
                )

    def run_cycle(self) -> None:
        """Run one trading cycle: update positions, scan, enter new."""
        self.scan_count += 1
        cycle_start = time.time()

        self._logger.info(f"--- Cycle {self.scan_count} ---")

        try:
            # Update regime periodically
            now = datetime.now()
            if (
                self.last_regime_check is None
                or (now - self.last_regime_check).total_seconds() > 300
            ):
                try:
                    # FIX (2026-01-29): Use get_full_regime() not detect() - detect() doesn't exist!
                    regime_state = self.regime_detector.get_full_regime()
                    if regime_state:
                        self.current_regime = (
                            regime_state.trend_regime.value
                        )  # BULL, BEAR, SIDEWAYS

                    # FIX (2026-02-04): Also update crypto regime using BTC-USD
                    try:
                        crypto_regime_obj, _ = self.sector_regime.get_sector_regime(
                            "BTC-USD"
                        )
                        self.crypto_regime = crypto_regime_obj.value
                    except Exception as ce:
                        self._logger.debug(f"Crypto regime check error: {ce}")

                    self._get_vix_level()
                    self.last_regime_check = now
                except Exception as e:
                    self._logger.debug(f"Regime check error: {e}")

            # Process close requests
            self._process_close_requests()

            # Update all positions
            self._update_all_positions()

            # Check sector movements
            self._check_sector_movements()

            # Scan for new signals
            signals = self.scan_for_signals()
            self.last_scan_time = datetime.now()

            # FIX (2026-02-02): Sort signals by absolute score (highest first)
            # This ensures strongest signals get priority for position allocation
            # Matches V3 behavior at line 5185
            signals = sorted(
                signals,
                key=lambda x: (-abs(x.get("score", 0)), x.get("_sector_rank", 999)),
            )
            self._logger.debug(
                f"Signals prioritized by score: {[(s['symbol'], s.get('score', 0)) for s in signals[:5]]}"
            )

            # Try to enter positions
            for signal in signals:
                symbol = signal.get("symbol", "")
                df = signal.get("_df")

                for pname, portfolio in self.portfolios.items():
                    try:
                        if pname == "conservative":
                            can, reason = self._can_enter_conservative(
                                signal, portfolio
                            )
                            if can:
                                self._enter_position(portfolio, signal)
                            else:
                                self._log_decision(
                                    "SKIP", pname.upper(), symbol, reason
                                )

                        elif pname == "hybrid":
                            can, reason = self._can_enter_hybrid(
                                signal, portfolio, df=df
                            )
                            if can:
                                # Use SMART sizing for crypto, standard for stocks
                                use_smart = self._is_crypto(symbol)
                                use_carver = not self._is_crypto(symbol)
                                self._enter_position(
                                    portfolio,
                                    signal,
                                    use_smart_sizing=use_smart,
                                    use_carver_sizing=use_carver,
                                    df=df,
                                )
                            else:
                                self._log_decision(
                                    "SKIP", pname.upper(), symbol, reason
                                )

                        elif pname == "smart":
                            can, reason = self._can_enter_smart(
                                signal, portfolio, df=df
                            )
                            if can:
                                self._enter_position(
                                    portfolio, signal, use_smart_sizing=True, df=df
                                )
                            else:
                                self._log_decision(
                                    "SKIP", pname.upper(), symbol, reason
                                )

                        elif pname == "carver":
                            can, reason = self._can_enter_carver(signal, portfolio)
                            if can:
                                self._enter_position(
                                    portfolio, signal, use_carver_sizing=True, df=df
                                )
                            else:
                                self._log_decision(
                                    "SKIP", pname.upper(), symbol, reason
                                )

                        elif pname == "max":
                            # MAX: CPCV-optimized with differentiated crypto/stock params
                            can, reason = self._can_enter_max(signal, portfolio, df=df)
                            if can:
                                # Use CARVER sizing for MAX (ATR-based + Kelly)
                                self._enter_position(
                                    portfolio, signal, use_carver_sizing=True, df=df
                                )
                            else:
                                self._log_decision(
                                    "SKIP", pname.upper(), symbol, reason
                                )

                    except Exception as e:
                        self._logger.error(f"[{pname}] Entry error for {symbol}: {e}")

            # Save state
            self.save_state()

            # Reset error counter on success
            self.cycle_errors = 0

            cycle_time = time.time() - cycle_start
            self._logger.info(f"Cycle {self.scan_count} complete in {cycle_time:.1f}s")

        except Exception as e:
            self.cycle_errors += 1
            self._logger.error(
                f"Cycle error ({self.cycle_errors}/{self.max_consecutive_errors}): {e}"
            )
            if self.cycle_errors >= self.max_consecutive_errors:
                self._logger.critical(
                    f"CRITICAL: {self.cycle_errors} consecutive cycle errors, halting"
                )
                raise

    def print_status(self) -> None:
        """Print current portfolio status."""
        print("\n" + "=" * 80)
        print(f"  Paper Trader V4 - Status (Cycle {self.scan_count})")
        print(f"  Regime: {self.current_regime} | VIX: {self.current_vix:.1f}")
        print(f"  Last scan: {self.last_scan_time}")
        print("=" * 80)

        for _pname, portfolio in self.portfolios.items():
            equity = portfolio.get_equity()
            total_pnl = equity - portfolio.initial_capital
            pnl_pct = (total_pnl / portfolio.initial_capital) * 100
            wins = sum(1 for t in portfolio.trades if t.pnl >= 0)
            wr = (wins / len(portfolio.trades) * 100) if portfolio.trades else 0
            dd = portfolio.get_drawdown()

            print(f"\n  [{portfolio.name}]")
            print(f"    Equity: ${equity:.2f} ({pnl_pct:+.1f}%)")
            print(f"    Trades: {len(portfolio.trades)} (WR: {wr:.0f}%)")
            print(f"    Drawdown: {dd:.1f}%")
            print(f"    Positions: {len(portfolio.positions)}")
            print(f"    Commissions: ${portfolio.total_commissions:.2f}")

            for sym, pos in portfolio.positions.items():
                pnl = pos.get_pnl(pos.current_price)
                pnl_pct_pos = pos.get_pnl_pct(pos.current_price)
                print(
                    f"      {sym}: {pos.direction} @ ${pos.entry_price:.2f} "
                    f"(P&L: ${pnl:.2f} / {pnl_pct_pos:.1f}%)"
                )

        print("\n" + "=" * 80)

    def run(self, interval: int = 300) -> None:
        """Main trading loop with graceful shutdown handling."""
        import time as time_module

        self._shutdown_requested = False

        def handle_shutdown(signum, frame):
            sig_name = signal.Signals(signum).name
            self._logger.info(f"Received {sig_name}, initiating graceful shutdown...")
            self._shutdown_requested = True

        signal.signal(signal.SIGTERM, handle_shutdown)
        signal.signal(signal.SIGINT, handle_shutdown)

        def cleanup():
            if hasattr(self, "_cleanup_done") and self._cleanup_done:
                return
            self._logger.info("Atexit cleanup running...")
            self.save_state()
            self._write_heartbeat("stopped")

        atexit.register(cleanup)

        self._logger.info("=" * 50)
        self._logger.info("PAPER TRADER V4 STARTING (core-based)")
        self._logger.info("=" * 50)
        self._logger.info(f"Scan interval: {interval}s")
        self._logger.info(f"Kill switch: {KILL_SWITCH_FILE}")
        self._logger.info("=" * 50)

        self.telegram.send(
            "<b>TRADEBOT V4 STARTED</b>\n\nFive portfolios: CON vs HYB vs SMART vs CARVER vs MAX\n(core-based)"
        )

        # Initial heartbeat
        self._write_heartbeat("starting")

        last_heartbeat = time_module.time()
        last_cleanup = time_module.time()
        cycle_count = 0
        consecutive_errors = 0

        # Config watcher for hot-reload
        # NOTE: Uses _cfg for infrastructure timing (daemon intervals, not trading logic)
        config_watcher = ConfigWatcher()
        CONFIG_CHECK_INTERVAL = _cfg.timing.config_check_interval_seconds
        last_config_check = time_module.time()

        try:
            while not self._shutdown_requested:
                cycle_count += 1

                # Kill switch check
                if KILL_SWITCH_FILE.exists():
                    self._logger.warning("KILL SWITCH ACTIVE")
                    self._write_heartbeat("paused")
                    time.sleep(KILL_SWITCH_SLEEP_SECONDS)
                    continue

                # Emergency drawdown halt check (any portfolio >= threshold)
                # FIX (2026-02-01): Skip emergency check on first cycle after sync
                # The positions may not have updated prices yet, causing false drawdown
                if self.scan_count > 0:  # Only check after first cycle
                    emergency_triggered = False
                    for pname, portfolio in self.portfolios.items():
                        ok, reason = self._check_emergency_halt(portfolio)
                        if not ok:
                            self._logger.warning(f"Emergency halt: {pname} - {reason}")
                            KILL_SWITCH_FILE.write_text(
                                f"EMERGENCY HALT: {pname} - {reason}"
                            )
                            self.telegram.send(f"🚨 EMERGENCY HALT: {pname}\n{reason}")
                            emergency_triggered = True
                            break
                    if emergency_triggered:
                        self._write_heartbeat("emergency_halt")
                        time.sleep(EMERGENCY_HALT_SLEEP_SECONDS)
                        continue

                # Config hot-reload (SIMPLIFIED vs v3: 2 lines vs 90!)
                if time_module.time() - last_config_check >= CONFIG_CHECK_INTERVAL:
                    try:
                        if config_watcher.check_and_reload():
                            self.config = TradingConfig.from_config_yaml()
                            _reload_module_config()
                            self._logger.info("Config reloaded (TradingConfig + _cfg)")
                    except Exception as e:
                        self._logger.error(f"Config reload error: {e}")
                    last_config_check = time_module.time()

                # Run cycle
                try:
                    self._logger.debug(f"Starting cycle {cycle_count}...")
                    self.run_cycle()
                    self._logger.debug(f"Cycle {cycle_count} completed")
                    consecutive_errors = 0
                except Exception as e:
                    self._logger.error(f"Cycle error: {e}", exc_info=True)
                    consecutive_errors += 1

                    if consecutive_errors >= self.max_consecutive_errors:
                        error_msg = (
                            f"CRITICAL: {self.max_consecutive_errors} consecutive cycle errors!\n"
                            f"Last error: {type(e).__name__}: {e}\n"
                            f"Trading halted. Manual intervention required."
                        )
                        self._logger.critical(error_msg)
                        self.telegram.send(f"<b>CRITICAL ERROR</b>\n\n{error_msg}")
                        self._write_heartbeat("error_halt")
                        KILL_SWITCH_FILE.touch()
                        break

                # Heartbeat
                if time_module.time() - last_heartbeat >= HEARTBEAT_INTERVAL:
                    self._write_heartbeat("running")
                    last_heartbeat = time_module.time()

                # Periodic cleanup (uses _cfg for daemon infrastructure timing)
                cleanup_interval = _cfg.daemon.cleanup_interval_seconds
                if time_module.time() - last_cleanup >= cleanup_interval:
                    self._cleanup_old_data()
                    last_cleanup = time_module.time()

                # Hourly log
                hourly_cycles = max(1, 3600 // interval)
                if cycle_count % hourly_cycles == 0:
                    equities = " ".join(
                        f"{n.upper()[:3]}=${p.get_equity():,.2f}"
                        for n, p in self.portfolios.items()
                    )
                    self._logger.info(f"Hourly: {equities}")

                # Sleep in small increments for faster shutdown response
                for _ in range(interval):
                    if self._shutdown_requested:
                        break
                    time.sleep(1)

        except KeyboardInterrupt:
            self._logger.info("KeyboardInterrupt received")

        finally:
            self._logger.info("Performing graceful shutdown...")
            self._cleanup_done = True
            self.save_state()
            # FIX (2026-02-01): Shutdown persistent executor
            if hasattr(self, "_scan_executor"):
                self._scan_executor.shutdown(wait=False)
                self._logger.debug("Scan executor shutdown")
            self._write_heartbeat("stopped")
            self.telegram.send("<b>TRADEBOT V4 STOPPED</b>")
            self._logger.info("Shutdown complete")

    def _write_heartbeat(self, status: str) -> None:
        """Write heartbeat file."""
        try:
            data = {
                "daemon": "paper_trader_v4",
                "status": status,
                "timestamp": datetime.now().isoformat(),
            }
            for name, portfolio in self.portfolios.items():
                data[name] = {
                    "positions": len(portfolio.positions),
                    "equity": portfolio.get_equity(),
                }
            atomic_write_json(str(HEARTBEAT_FILE), data)
        except Exception as e:
            self._logger.error(f"Error writing heartbeat: {type(e).__name__}: {e}")

    def _cleanup_old_data(self) -> None:
        """Clean up old data to prevent memory leaks."""
        now = datetime.now()
        # Uses _cfg for daemon infrastructure timing (not trading logic)
        cleanup_hours = _cfg.daemon.cleanup_threshold_hours
        cleanup_threshold = timedelta(hours=cleanup_hours)

        total_cleaned = 0
        for portfolio in self.portfolios.values():
            old_entries = [
                symbol
                for symbol, close_time in portfolio.recently_closed.items()
                if now - close_time > cleanup_threshold
            ]
            for symbol in old_entries:
                del portfolio.recently_closed[symbol]
            total_cleaned += len(old_entries)

        if total_cleaned > 0:
            self._logger.info(f"Cleaned up {total_cleaned} old recently_closed entries")

        # FIX (2026-02-01): H1 - Trim trades_history to prevent unbounded growth
        MAX_TRADES_HISTORY = 500
        trades_trimmed = 0
        for portfolio in self.portfolios.values():
            if len(portfolio.trades) > MAX_TRADES_HISTORY:
                excess = len(portfolio.trades) - MAX_TRADES_HISTORY
                portfolio.trades = portfolio.trades[-MAX_TRADES_HISTORY:]
                trades_trimmed += excess

        if trades_trimmed > 0:
            self._logger.info(
                f"Trimmed {trades_trimmed} old trades from history "
                f"(keeping last {MAX_TRADES_HISTORY} per portfolio)"
            )

        # FIX (2026-02-01): Clean up stale correlation cache entries
        cache_cleaned = 0
        current_time = time.time()
        with self._correlation_cache_lock:
            stale_keys = [
                key
                for key, (_, cached_time) in self._correlation_cache.items()
                if current_time - cached_time > self._CORRELATION_CACHE_TTL * 2
            ]
            for key in stale_keys:
                del self._correlation_cache[key]
                cache_cleaned += 1

        if cache_cleaned > 0:
            self._logger.info(
                f"Cleaned up {cache_cleaned} stale correlation cache entries"
            )

        # Also clean signal cache (stale signals after 10 minutes)
        SIGNAL_CACHE_MAX_AGE = 600  # 10 minutes
        signal_cleaned = 0
        # P2-20 FIX: Thread-safe cleanup
        with self._signal_cache_lock:
            stale_signals = [
                key
                for key, sig in self._signal_cache.items()
                if current_time - sig.get("_cache_time", 0) > SIGNAL_CACHE_MAX_AGE
            ]
            for key in stale_signals:
                del self._signal_cache[key]
                signal_cleaned += 1

        if signal_cleaned > 0:
            self._logger.info(f"Cleaned up {signal_cleaned} stale signal cache entries")


# =============================================================================
# HELPERS (Section 15)
# =============================================================================


class TelegramNotifier:
    """Simple Telegram notification sender."""

    def __init__(self):
        self.token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        self.chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
        self.enabled = bool(self.token and self.chat_id)

    def send(self, message: str) -> bool:
        if not self.enabled:
            return False
        try:
            import requests

            url = f"https://api.telegram.org/bot{self.token}/sendMessage"
            resp = requests.post(
                url,
                json={
                    "chat_id": self.chat_id,
                    "text": message,
                    "parse_mode": "HTML",
                },
                timeout=10,
            )
            return resp.ok
        except Exception as e:
            logger.debug(f"Telegram send error: {e}")
            return False


def check_kill_switch() -> bool:
    """Check if kill switch file exists."""
    return Path(KILL_SWITCH_FILE).exists()


def write_heartbeat_standalone() -> None:
    """Write heartbeat file (standalone function for daemon_watchdog)."""
    try:
        data = {
            "timestamp": datetime.now().isoformat(),
            "version": "v4",
            "status": "running",
        }
        safe_write_json(str(HEARTBEAT_FILE), data)
    except Exception as e:
        logger.debug(f"Heartbeat standalone write error: {e}")


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(description="Paper Trader V4 (Core-Based)")
    parser.add_argument(
        "--capital",
        type=float,
        default=10000.0,
        help="Initial capital per portfolio (default: 10000)",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=None,
        help="Scan interval in seconds (overrides config)",
    )
    parser.add_argument(
        "--status", action="store_true", help="Show portfolio status and exit"
    )
    parser.add_argument("--reset", action="store_true", help="Reset all portfolios")
    parser.add_argument(
        "--dry-run", action="store_true", help="Log signals without executing trades"
    )

    args = parser.parse_args()

    # Status mode
    if args.status:
        trader = PaperTraderV4(initial_capital=args.capital)
        trader.print_status()
        return

    # Reset mode
    if args.reset:
        confirm = input("Reset all V4 portfolios? This deletes all state. (yes/no): ")
        if confirm.lower() == "yes":
            if STATE_FILE.exists():
                STATE_FILE.unlink()
                print("V4 state file deleted.")
            if DECISIONS_FILE.exists():
                DECISIONS_FILE.unlink()
                print("V4 decisions file deleted.")
            print("V4 portfolios reset.")
        else:
            print("Reset cancelled.")
        return

    # Create and run trader
    trader = PaperTraderV4(initial_capital=args.capital)
    # Uses _cfg for default scan interval (daemon timing, not trading logic)
    interval = args.interval or _cfg.timing.scan_interval_seconds
    trader.run(interval=interval)


if __name__ == "__main__":
    main()
