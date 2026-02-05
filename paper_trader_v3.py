#!/usr/bin/env python3
"""
Paper Trader V3 - Multi-Portfolio Comparison

Runs FIVE portfolios simultaneously with different entry strategies:
- CONSERVATIVE: EXCELLENT/GOOD, score > 40, regime + calendar + sector filters
- HYBRID: CARVER rules for stocks, SMART rules for crypto
- SMART: Momentum-based entries with partial exits (A1-A5 features)
- CARVER: Trend-following with ATR sizing + Half-Kelly + Regime filters

- MAX: CPCV-optimized with differentiated crypto/stock parameters (2026-01-29)
Note: AGGRESSIVE and REDDIT portfolios were eliminated on 2026-01-22 based on
performance analysis. Historical data archived in data/archive/.

All portfolios use identical:
- Fee calculations (commission + spread + slippage)
- Trailing stop logic (ATR-based)
- Market close handling
- Position management

This allows fair comparison of entry strategies.
"""

import argparse
import atexit
import json
import logging
import os
import shutil
import signal
import sys
import time
from datetime import datetime, timedelta
from enum import Enum
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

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

# Local imports
from src.calendar.trading_calendar import TradingCalendar
from src.config import get_config
from src.core import Position, Trade  # Canonical types from src/core
from src.market_data.hybrid_fetcher import HybridFetcher, get_hybrid_fetcher
from src.regime.market_regime import MarketRegimeDetector, SectorRegimeDetector
from src.regime.sector_ranking import get_sector_ranker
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

# Ensure logs directory exists
Path("logs").mkdir(exist_ok=True)

# Configure logging with rotation (max 5MB per file, keep 3 backups)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# Rotating file handler - add to ROOT logger so all modules log here
# Config is loaded below, use defaults here (will be overridden if config loads successfully)
_log_file = "logs/paper_trader_v3.log"
_log_max_bytes = 5 * 1024 * 1024  # 5MB default
_log_backup_count = 3
try:
    from src.config import get_config as _get_log_config

    _log_cfg = _get_log_config()
    _log_file = _log_cfg.logging.file
    _log_max_bytes = _log_cfg.logging.max_size_mb * 1024 * 1024
    _log_backup_count = _log_cfg.logging.backup_count
except Exception as e:
    # HIGH-3 FIX (2026-01-20): Log warning when config fails to load
    print(f"WARNING: Config load failed, using defaults: {e}")
    logging.warning(f"Config load failed, using defaults: {e}")
file_handler = RotatingFileHandler(
    _log_file, maxBytes=_log_max_bytes, backupCount=_log_backup_count, encoding="utf-8"
)
file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
logging.getLogger().addHandler(
    file_handler
)  # Add to ROOT logger, not just this module's logger

# =============================================================================
# CONFIGURATION (loaded from config.yaml)
# =============================================================================
#
# FUTURE REFACTORING NOTE (Dependency Injection):
# Currently, config is loaded at module level into global constants (e.g.,
# MAX_POSITIONS, SMART_MOMENTUM_BARS). This pattern works reliably in
# production but makes unit testing harder because:
#   1. Config is read once at import time - cannot be overridden per test
#   2. Module-level globals create implicit dependencies
#   3. Mocking requires patching each constant individually
#
# Recommended future approach (when stability allows):
#   - Create a TradingConfig dataclass that holds all resolved values
#   - Pass TradingConfig to PaperTraderV3.__init__ instead of reading globals
#   - Tests can then construct TradingConfig with custom values directly
#   - Keep the module-level loading as the default factory for production
#
# This refactoring should be done ONLY during a dedicated sprint with full
# regression testing, as it touches every method that reads these globals.
# =============================================================================

# Load config
_cfg = get_config()

# Position limits (same for both portfolios)
MAX_POSITIONS = _cfg.positions.max_total
MAX_STOCK_POSITIONS = _cfg.positions.max_stocks
MAX_CRYPTO_POSITIONS = _cfg.positions.max_crypto
MAX_US_STOCK_POSITIONS = _cfg._raw.get("positions", {}).get(
    "max_us_stocks", 2
)  # 2026-01-22: Limited due to 23.5% WR
MAX_INTERNATIONAL_POSITIONS = _cfg._raw.get("positions", {}).get(
    "max_international", 7
)  # 2026-01-22: Best performer
MAX_POSITION_PCT = _cfg.positions.max_position_pct * 100  # Convert from 0.20 to 20

# Entry thresholds (5 portfolios: CON, HYB, SMT, CVR)
# REMOVED (2026-01-22): AGGRESSIVE and REDDIT portfolios eliminated
_, CONSERVATIVE_MIN_SCORE = _cfg.get_entry_threshold("conservative")
_, HYBRID_MIN_SCORE = _cfg.get_entry_threshold("hybrid")
_, SMART_MIN_SCORE = _cfg.get_entry_threshold("smart")
_, CARVER_MIN_SCORE = _cfg.get_entry_threshold("carver")
MIN_RISK_REWARD = _cfg.min_risk_reward  # Minimum R:R ratio (Carver: >= 1.5)
MIN_EFFICIENCY_RATIO = (
    _cfg.min_efficiency_ratio
)  # Perry Kaufman ER - skip choppy markets

# Crypto-specific filter overrides (relaxed for 24/7 market dynamics)
_crypto_filters = _cfg._raw.get("crypto", {}).get("filters", {})
CRYPTO_MIN_RR = _crypto_filters.get("min_rr_ratio", 0.8)
CRYPTO_MOMENTUM_BARS = _crypto_filters.get("momentum_bars", 1)
CRYPTO_VOLUME_MULTIPLIER = _crypto_filters.get("volume_multiplier", 0.8)
CRYPTO_USE_REGIME_FILTER = _crypto_filters.get("use_regime_filter", False)
CRYPTO_MIN_EFFICIENCY_RATIO = _crypto_filters.get("min_efficiency_ratio", 0.10)

# SMART portfolio settings (A1-A5) - defaults match config.yaml
_smart_cfg = _cfg._raw.get("smart", {})
SMART_PARTIAL_EXIT_PCT = _smart_cfg.get("partial_exit_pct", 2.5)
SMART_MOMENTUM_BARS = _smart_cfg.get("momentum_bars", 2)
SMART_VOLUME_MULTIPLIER = _smart_cfg.get("volume_multiplier", 1.3)
SMART_MAX_HOLD_HOURS = _smart_cfg.get("max_hold_hours", 48)
# A5: Dynamic sizing (disabled by default - backtest showed -$388)
SMART_DYNAMIC_SIZING = _smart_cfg.get("dynamic_sizing_enabled", False)
SMART_SCORE_EXCELLENT = _smart_cfg.get("score_size_excellent", 80)
SMART_SCORE_GOOD = _smart_cfg.get("score_size_good", 60)
SMART_SCORE_FAIR = _smart_cfg.get("score_size_fair", 40)

# CARVER portfolio settings (Volatility Targeting + Kelly + Transitions)
_carver_cfg = _cfg._raw.get("carver", {})
CARVER_ATR_RISK_PCT = _carver_cfg.get("atr_risk_pct", 1.0)
CARVER_ATR_MULTIPLIER = _carver_cfg.get("atr_multiplier", 2.0)
CARVER_MAX_POSITION_PCT = (
    _carver_cfg.get("max_position_pct", 0.15) * 100
)  # Convert to %
CARVER_KELLY_MIN_TRADES = _carver_cfg.get("kelly_min_trades", 20)
CARVER_KELLY_DEFAULT = _carver_cfg.get("kelly_default_fraction", 0.02)
CARVER_KELLY_MAX = _carver_cfg.get("kelly_max_fraction", 0.10)
CARVER_BULL_EARLY_MULT = _carver_cfg.get("bull_early_multiplier", 1.0)
CARVER_BULL_ESTABLISHED_MULT = _carver_cfg.get("bull_established_multiplier", 1.0)
CARVER_BULL_LATE_MULT = _carver_cfg.get("bull_late_multiplier", 0.5)
CARVER_BEAR_EARLY_MULT = _carver_cfg.get("bear_early_multiplier", 1.0)
CARVER_BEAR_ESTABLISHED_MULT = _carver_cfg.get("bear_established_multiplier", 1.0)
CARVER_BEAR_LATE_MULT = _carver_cfg.get("bear_late_multiplier", 0.5)
CARVER_SIDEWAYS_MULT = _carver_cfg.get("sideways_multiplier", 0.7)

# MAX portfolio settings (CPCV Optimized - differentiated crypto vs stock)
_max_cfg = _cfg._raw.get("max", {})
MAX_ENABLED = _max_cfg.get("enabled", False)
_max_entry = _max_cfg.get("entry", {})
MAX_CRYPTO_MIN_SCORE = _max_entry.get("crypto", {}).get("min_score", 45)
MAX_STOCK_MIN_SCORE = _max_entry.get("stock", {}).get("min_score", 50)

# Dynamic R:R settings (2026-01-30: replaces static R:R=3.0 which filtered 100% of signals)
_max_crypto_entry = _max_entry.get("crypto", {})
MAX_CRYPTO_DYNAMIC_RR = _max_crypto_entry.get("dynamic_rr", True)
MAX_CRYPTO_RR_HIGH = _max_crypto_entry.get("rr_high_vol", 2.0)
MAX_CRYPTO_RR_NORMAL = _max_crypto_entry.get("rr_normal_vol", 1.5)
MAX_CRYPTO_RR_LOW = _max_crypto_entry.get("rr_low_vol", 1.2)
MAX_CRYPTO_MIN_RR = _max_crypto_entry.get("min_rr_ratio", 1.2)  # Fallback

_max_stock_entry = _max_entry.get("stock", {})
MAX_STOCK_DYNAMIC_RR = _max_stock_entry.get("dynamic_rr", True)
MAX_STOCK_RR_HIGH = _max_stock_entry.get("rr_high_vol", 2.5)
MAX_STOCK_RR_NORMAL = _max_stock_entry.get("rr_normal_vol", 2.0)
MAX_STOCK_RR_LOW = _max_stock_entry.get("rr_low_vol", 1.5)
MAX_STOCK_MIN_RR = _max_stock_entry.get("min_rr_ratio", 1.5)  # Fallback
_max_trailing = _max_cfg.get("trailing", {})
MAX_ATR_TRAIL_CRYPTO = _max_trailing.get("crypto", 1.5)
MAX_ATR_TRAIL_STOCK = _max_trailing.get("stock", 2.5)
MAX_ATR_TRAIL_LEVERAGED = 3.0  # Same as default
_max_be = _max_cfg.get("breakeven", {})
MAX_BREAKEVEN_CRYPTO = _max_be.get("crypto_pct", 1.25) / 100.0
MAX_BREAKEVEN_STOCK = _max_be.get("stock_pct", 1.25) / 100.0
_max_pe = _max_cfg.get("partial_exit", {})
MAX_PARTIAL_CRYPTO = _max_pe.get("crypto_pct", 2.0) / 100.0
MAX_PARTIAL_STOCK = _max_pe.get("stock_pct", 1.5) / 100.0
MAX_PARTIAL_FRACTION = _max_pe.get("exit_fraction", 0.5)
_max_tiered = _max_cfg.get("tiered", {})
MAX_TIERED_ENABLED = _max_tiered.get("enabled", True)
_max_tiered_crypto = _max_tiered.get("crypto", {})
MAX_TIERED_CRYPTO_T1_PCT = _max_tiered_crypto.get("tier1_profit_pct", 2.0)
MAX_TIERED_CRYPTO_T1_MULT = _max_tiered_crypto.get("tier1_multiplier", 1.0)
MAX_TIERED_CRYPTO_T2_PCT = _max_tiered_crypto.get("tier2_profit_pct", 4.0)
MAX_TIERED_CRYPTO_T2_MULT = _max_tiered_crypto.get("tier2_multiplier", 0.75)
_max_tiered_stock = _max_tiered.get("stock", {})
MAX_TIERED_STOCK_T1_PCT = _max_tiered_stock.get("tier1_profit_pct", 1.5)
MAX_TIERED_STOCK_T1_MULT = _max_tiered_stock.get("tier1_multiplier", 1.0)
MAX_TIERED_STOCK_T2_PCT = _max_tiered_stock.get("tier2_profit_pct", 3.0)
MAX_TIERED_STOCK_T2_MULT = _max_tiered_stock.get("tier2_multiplier", 0.75)
_max_time = _max_cfg.get("time_exits", {})
MAX_CRYPTO_HOLD_HOURS = _max_time.get("crypto_max_hold_hours", 24)
MAX_STOCK_HOLD_HOURS = _max_time.get("stock_max_hold_hours", 48)
# MAX sizing settings (uses CARVER-style ATR sizing)
_max_sizing = _max_cfg.get("sizing", {})
MAX_USE_CARVER_SIZING = _max_sizing.get("use_carver", True)
MAX_ATR_RISK_PCT = _max_sizing.get("atr_risk_pct", 1.0)
MAX_KELLY_ENABLED = _max_sizing.get("kelly_enabled", True)
MAX_KELLY_MIN_TRADES = _max_sizing.get("kelly_min_trades", 20)
MAX_KELLY_DEFAULT = _max_sizing.get("kelly_default", 0.02)
MAX_KELLY_MAX = _max_sizing.get("kelly_max", 0.10)

# Exit settings
BREAKEVEN_PCT = _cfg.exit.breakeven_pct
ATR_TRAIL_STOCK = _cfg.exit.trailing_stop.stock
ATR_TRAIL_CRYPTO = _cfg.exit.trailing_stop.crypto
ATR_TRAIL_LEVERAGED = _cfg.exit.trailing_stop.leveraged

# Crypto-specific settings (2026-01-22: based on crypto vs stocks analysis)
# Analysis showed: avg hold 17h for crypto vs 3.1h stocks, longer holds = larger losses
_crypto_cfg = _cfg._raw.get("crypto", {})
CRYPTO_MAX_HOLD_HOURS = _crypto_cfg.get("max_hold_hours", 24)  # Force exit after 24h

# Tiered trailing stop config (tightens as profit grows)
_tiered_cfg = _cfg._raw.get("exit", {}).get("trailing_stop", {}).get("tiered", {})
TIERED_TRAILING_ENABLED = _tiered_cfg.get("enabled", False)
TIERED_TIER1_PROFIT_PCT = _tiered_cfg.get("tier1_profit_pct", 1.5)
TIERED_TIER1_MULTIPLIER = _tiered_cfg.get("tier1_multiplier", 1.0)
TIERED_TIER2_PROFIT_PCT = _tiered_cfg.get("tier2_profit_pct", 3.0)
TIERED_TIER2_MULTIPLIER = _tiered_cfg.get("tier2_multiplier", 0.75)

# Signal-aware trailing stop V1 config (HYBRID, SMART, CARVER only)
# Instead of exiting on trailing stop, re-evaluate signal and reset if still favorable
# E2E I2 DOCUMENTATION (2026-01-20): Signal-aware trailing is intentionally selective.
# Only HYBRID/SMART/CARVER use it. AGG uses pure price-based exits, CON avoids experimental
# features, and REDDIT uses pure price-action techniques from r/Daytrading.
_signal_aware_cfg = _cfg._raw.get("signal_aware_trailing", {})
SIGNAL_AWARE_TRAILING_ENABLED = _signal_aware_cfg.get("enabled", False)
SIGNAL_AWARE_PORTFOLIOS = set(
    _signal_aware_cfg.get("portfolios", ["hybrid", "smart", "carver"])
)
SIGNAL_AWARE_MAX_RESETS = _signal_aware_cfg.get("max_resets_per_position", 2)
SIGNAL_AWARE_COOLDOWN_MINUTES = _signal_aware_cfg.get("cooldown_minutes", 30)
SIGNAL_AWARE_MIN_SCORE = _signal_aware_cfg.get("min_score_for_reset", 20)

# Signal-aware trailing stop V2 config (HYBRID, SMART, CARVER only)
# Inverse logic: Hold position unless there's an OPPOSING signal (more defensive)
_signal_aware_v2_cfg = _cfg._raw.get("signal_aware_trailing_v2", {})
SIGNAL_AWARE_V2_ENABLED = _signal_aware_v2_cfg.get("enabled", False)
SIGNAL_AWARE_V2_PORTFOLIOS = set(
    _signal_aware_v2_cfg.get("portfolios", ["hybrid", "smart", "carver"])
)
SIGNAL_AWARE_V2_MAX_HOLDS = _signal_aware_v2_cfg.get("max_holds_per_position", 3)
SIGNAL_AWARE_V2_COOLDOWN_MINUTES = _signal_aware_v2_cfg.get("cooldown_minutes", 30)
SIGNAL_AWARE_V2_MIN_OPPOSING_SCORE = _signal_aware_v2_cfg.get("min_opposing_score", 25)

# Sector limits (conservative only)
MAX_PER_SECTOR = _cfg.sector_limits.max_per_sector
MAX_QUANTUM = _cfg.sector_limits.max_quantum
MAX_LEVERAGED_ETFS = _cfg.sector_limits.max_leveraged

# Cooldown
REOPEN_COOLDOWN_MINUTES = _cfg.timing.cooldown_minutes

# Sleep durations (from config)
KILL_SWITCH_SLEEP_SECONDS = _cfg.timing.kill_switch_sleep_seconds
EMERGENCY_HALT_SLEEP_SECONDS = _cfg.timing.emergency_halt_sleep_seconds

# Trading constants
TRADING_DAYS_PER_YEAR = _cfg.constants.trading_days_per_year

# Paths from config
# BUG FIX (2026-01-21): Use heartbeat_interval_seconds (60s) instead of scan_interval_seconds (300s)
# Previously used scan_interval_seconds which caused watchdog to report [STOPPED] incorrectly
# because heartbeat updates (every 5min) exceeded watchdog timeout (2min)
HEARTBEAT_INTERVAL = _cfg.daemon.heartbeat_interval_seconds
HEARTBEAT_FILE = _cfg.paths.heartbeat_file
STATE_FILE = _cfg.paths.state_file
KILL_SWITCH_FILE = _cfg.paths.kill_switch_file
DECISIONS_FILE = _cfg.paths.decisions_file
PRICE_CACHE_TTL = _cfg.timing.price_cache_seconds

# Timing settings from config
_timing_cfg = _cfg._raw.get("timing", {})
FILE_LOCK_TIMEOUT = _timing_cfg.get("file_lock_timeout", 10)
THREAD_TIMEOUT = _timing_cfg.get("thread_timeout", 10)
CORRELATION_CACHE_TTL = _timing_cfg.get("correlation_cache_seconds", 300)

# Constants from config (LOW FIX: were hardcoded)
_constants_cfg = _cfg._raw.get("constants", {})
BATCH_TIMEOUT = _constants_cfg.get("batch_timeout_seconds", 180)

# Indicator settings from config
_indicators_cfg = _cfg._raw.get("indicators", {})
VOLUME_AVG_BARS = _indicators_cfg.get("volume_avg_bars", 21)
MIN_TREND_BARS = _indicators_cfg.get("min_trend_bars", 50)

# VIX position multipliers from config
_vix_cfg = _cfg._raw.get("vix_thresholds", {})
VIX_ELEVATED_POSITION_MULT = _vix_cfg.get("elevated_position_mult", 0.50)
VIX_HIGH_POSITION_MULT = _vix_cfg.get("high_position_mult", 0.25)

# B1: Correlation filter settings from config
_risk_cfg = _cfg._raw.get("risk", {})
MIN_CORRELATION_DATA_POINTS = _risk_cfg.get("min_correlation_data_points", 20)
MIN_CORRELATION_COMBINED = _risk_cfg.get("min_correlation_combined", 10)

# Schema versioning for state file migrations (P3-6)
# Increment when state file structure changes
CURRENT_SCHEMA_VERSION = 2

# B4 & B5: Circuit breaker risk limits
DAILY_LOSS_LIMIT_PCT = _cfg.risk.daily_loss_limit_pct  # -3.0% default
EMERGENCY_DRAWDOWN_PCT = _cfg.risk.emergency_drawdown_pct  # 10.0% default

# =============================================================================
# SYMBOL CLASSIFICATIONS
# =============================================================================

# HIGH-5 FIX (2026-01-20): Load leveraged ETFs from config.yaml as single source of truth
# Inverse ETFs (bet against market) - kept for regime filtering
INVERSE_ETFS = {"TZA", "SOXS", "LABD", "SPXS", "SDOW", "TECS", "FAZ", "ERY", "YANG"}
# Bull ETFs (bet with market) - kept for regime filtering
BULL_ETFS = {"LABU", "SOXL", "TQQQ", "SPXL", "UDOW", "TECL", "FAS", "YINN"}
# All leveraged ETFs from config (single source of truth)
LEVERAGED_ETFS = set(_cfg.leveraged_etfs)

# Excluded symbols from config (ALL portfolios) - based on backtest results
_excluded_cfg = _cfg._raw.get("excluded_symbols", {})
EXCLUDED_QUANTUM = set(
    _excluded_cfg.get("quantum", ["IONQ", "RGTI", "QBTS", "ARQQ", "QUBT"])
)
EXCLUDED_CRYPTO = set(_excluded_cfg.get("crypto", ["DOGE-USD", "GALA-USD", "ETC-USD"]))
EXCLUDED_SYMBOLS = EXCLUDED_QUANTUM | EXCLUDED_CRYPTO

# Legacy alias for backward compatibility
QUANTUM_SYMBOLS = EXCLUDED_QUANTUM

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

# European symbols - validated, high win rate (prioritized for extra position slot)
EUROPEAN_SYMBOLS = {
    "HSBA.L",
    "BA.L",
    "RIO.L",
    "BARC.L",
    "RR.L",
    "LLOY.L",  # UK
    "RWE.DE",  # Germany
    "SAN.MC",
    "TEF.MC",
    "BBVA.MC",
    "IBE.MC",  # Spain
    "BNP.PA",  # France
    "ENEL.MI",
    "UCG.MI",  # Italy
}
ASIAN_SYMBOLS = {"9988.HK", "0700.HK", "BABA", "JD", "PDD", "BIDU"}
# FIX (2026-01-23): Expanded emerging markets - Chilean, Argentine, South African, Australian, Mexican, Brazilian ADRs
EMERGING_SYMBOLS = {
    # Argentine (.BA suffix OR US-listed ADRs)
    "GGAL.BA",
    "BMA.BA",
    "TXAR.BA",
    "GGAL",
    "YPF",
    "BMA",
    # Chilean (.SN suffix)
    "SQM-B.SN",
    "COPEC.SN",
    # South African (.JO suffix OR US-listed)
    "MTN.JO",
    "GOLD",
    "GFI",
    "HMY",
    # Australian (.AX suffix)
    "FMG.AX",
    # Mexican
    "FMX",
    # Brazilian
    "NU",
    "VALE",
    # Peruvian
    "SCCO",
}

# Sector correlation for early exit
SECTOR_CORRELATIONS = {
    "JDST": {"underlying": "GLD", "correlation": -1, "sector": "gold_miners"},
    "DUST": {"underlying": "GLD", "correlation": -1, "sector": "gold_miners"},
    "LABD": {"underlying": "XBI", "correlation": -1, "sector": "biotech"},
    "LABU": {"underlying": "XBI", "correlation": 1, "sector": "biotech"},
    "SOXS": {"underlying": "SMH", "correlation": -1, "sector": "semiconductors"},
    "SOXL": {"underlying": "SMH", "correlation": 1, "sector": "semiconductors"},
}
# SECTOR_MOVE_THRESHOLD now loaded from config in _check_sector_early_exit()

# Epsilon for floating point comparisons
FLOAT_EPSILON = 0.0001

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
# DATA CLASSES - Now imported from src/core (Position, Trade, PortfolioSnapshot)
# =============================================================================
# NOTE: Position and Trade classes are now imported from src.core.types
# This ensures parity between paper_trader_v3.py and backtests.
# See src/core/types.py for the canonical definitions.

# =============================================================================
# PORTFOLIO CLASS
# =============================================================================


class Portfolio:
    """Manages a single portfolio with positions and trades."""

    def __init__(self, name: str, initial_capital: float = 10000.0):
        # M5: Validate capital is positive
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
                # Long: we own shares worth current_price
                positions_value += p.shares * p.current_price
            else:
                # Short: we owe shares, but received entry_price proceeds
                # Value = entry_proceeds - current_liability = (entry - current) * shares
                # Since cash already had entry_price*shares deducted wrongly on entry,
                # we need to add back the entry value and subtract current liability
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
        """Count positions by market type.

        Returns dict with:
        - stock: All stocks (legacy, includes US + international)
        - crypto: Crypto positions
        - leveraged: Leveraged ETFs
        - us_stock: US stocks only (2026-01-22: limited to 2 due to poor WR)
        - international: European + Asian stocks (best performers)
        """
        counts = {
            "stock": 0,
            "crypto": 0,
            "leveraged": 0,
            "us_stock": 0,
            "international": 0,
        }
        for symbol in self.positions:
            if symbol.endswith("-USD"):
                counts["crypto"] += 1
            elif symbol in LEVERAGED_ETFS:
                counts["leveraged"] += 1
            # FIX (2026-01-23): Include emerging markets in international count
            elif (
                symbol in EUROPEAN_SYMBOLS
                or symbol in ASIAN_SYMBOLS
                or symbol in EMERGING_SYMBOLS
                or any(symbol.endswith(ext) for ext in [".BA", ".SN", ".JO", ".AX"])
            ):
                counts["international"] += 1
                counts["stock"] += 1  # Also count toward total stock limit
            else:
                # US stocks (not crypto, not leveraged, not international)
                counts["us_stock"] += 1
                counts["stock"] += 1  # Also count toward total stock limit
        return counts

    def get_sector_counts(self) -> dict[str, int]:
        counts = {}
        for symbol in self.positions:
            sector = SECTOR_MAP.get(symbol, "other")
            counts[sector] = counts.get(sector, 0) + 1
        return counts

    def to_dict(self) -> dict:
        equity = self.get_equity()
        total_pnl = equity - self.initial_capital
        wins = sum(1 for t in self.trades if t.pnl >= 0)  # Breakeven counts as win

        return {
            "name": self.name,
            # FIX: Persist initial_capital so telegram_daemon can read correct value
            "initial_capital": self.initial_capital,
            "equity": equity,
            "cash": self.cash,
            "total_pnl": total_pnl,
            "pnl_pct": (total_pnl / self.initial_capital) * 100
            if self.initial_capital
            else 0,
            "total_trades": len(self.trades),
            "wins": wins,
            "losses": len(self.trades) - wins,
            "win_rate": (wins / len(self.trades) * 100) if self.trades else 0,
            "max_drawdown": self.get_drawdown(),
            "total_commissions": self.total_commissions,
            "open_positions": len(self.positions),
            # B2: Cooling period state
            "consecutive_losses": self.consecutive_losses,
            "cooling_until": self.cooling_until.isoformat()
            if self.cooling_until
            else None,
            # B4: Daily loss limit tracking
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
                    "entry_time": p.entry_time.isoformat(),
                    "entry_commission": p.entry_commission,
                    "at_breakeven": p.at_breakeven,
                    "signal_quality": p.signal_quality,
                    "signal_score": p.signal_score,
                    # FIX: Add missing Position fields for persistence across restarts
                    "atr": p.atr,
                    "highest_price": p.highest_price,
                    "lowest_price": p.lowest_price,
                    "partial_exit_done": p.partial_exit_done,
                    "entry_volume_ratio": p.entry_volume_ratio,
                    "original_shares": p.original_shares,
                    "mae": p.mae,
                    "mfe": p.mfe,
                    # Signal-aware trailing stop fields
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
                    "entry_time": t.entry_time.isoformat(),
                    "exit_time": t.exit_time.isoformat(),
                    "signal_quality": t.signal_quality,
                    "signal_score": t.signal_score,
                    "entry_commission": t.entry_commission,
                    "exit_commission": t.exit_commission,
                    # FIX: Persist MAE/MFE for post-trade analysis (Ralph Vince metrics)
                    "mae": t.mae,
                    "mfe": t.mfe,
                }
                for t in self.trades  # FIX: Save ALL trades (was [-50:] causing silent PnL desync)
            ],
            # BUG FIX: Persist recently_closed for cooldown tracking
            "recently_closed": {
                symbol: close_time.isoformat()
                for symbol, close_time in self.recently_closed.items()
            },
        }


# =============================================================================
# PAPER TRADER V3
# =============================================================================


class PaperTraderV3:
    """Five-portfolio paper trader for strategy comparison."""

    def __init__(
        self,
        initial_capital: float = 10000.0,
        strategy: Optional["UnifiedSignalScorer"] = None,
        notifier: Optional["TelegramNotifier"] = None,
    ):
        # Five portfolios (2026-01-29: Added MAX portfolio with CPCV-optimized parameters)
        # CON: Best P&L ($1,456), CVR: Best WR (66%), HYB: Balanced, SMT: Advanced features
        # MAX: CPCV-optimized differentiated crypto/stock params (2026-01-27)
        self.conservative = Portfolio("conservative", initial_capital)
        self.hybrid = Portfolio(
            "hybrid", initial_capital
        )  # CARVER for stocks, SMART for crypto
        self.smart = Portfolio("smart", initial_capital)  # Advanced trading (A1-A5)
        self.carver = Portfolio(
            "carver", initial_capital
        )  # Volatility targeting + Kelly + Transitions
        self.max = Portfolio(
            "max", initial_capital
        )  # CPCV-optimized differentiated params

        # Shared components (dependency injection for testability)
        self.strategy = strategy or UnifiedSignalScorer()
        self.regime_detector = MarketRegimeDetector()
        self.sector_regime = SectorRegimeDetector()
        self.calendar = TradingCalendar()

        # Load validated symbols
        self.validated_symbols = self._load_validated_symbols()

        # Telegram notifier (injectable for testing)
        self.telegram = notifier or TelegramNotifier()

        # State
        self.last_scan_time = None
        self.current_regime = "UNKNOWN"  # SPY regime
        self.crypto_regime = "UNKNOWN"  # BTC regime (independent)

        # Use shared thread-safe price fetcher
        self._price_fetcher: PriceFetcher = get_price_fetcher(PRICE_CACHE_TTL)

        # Hybrid data fetcher (IBKR with Yahoo fallback)
        self._data_fetcher: HybridFetcher = get_hybrid_fetcher()
        logger.info(f"Data source: {self._data_fetcher}")

        # IMPROVEMENT (2026-01-20): Signal store for intelligent signal caching
        # Used to cache signals for 4h/1d timeframes (reduces 98% recalculation)
        try:
            from src.persistence.signal_store import SignalStore

            self.signal_store = SignalStore()
            logger.info("Signal store initialized for smart caching")
        except Exception as e:
            logger.warning(f"Could not initialize signal store: {e}")
            self.signal_store = None

        # BUG FIX #2: Instance-level correlation cache (was class-level = memory leak + stale data)
        # ARCH FIX #3: Thread-safe correlation cache with lock
        import threading

        self._correlation_cache: dict[str, tuple[pd.Series, float]] = {}
        self._correlation_cache_lock = threading.Lock()
        self._CORRELATION_CACHE_TTL = CORRELATION_CACHE_TTL  # from config

        # PERF FIX #3: Cycle-level VIX cache (cleared at start of each cycle)
        # HIGH-V3-NEW-1 FIX: Thread-safe VIX cache with lock
        self._cycle_vix_cache: float | None = None
        self._vix_cache_lock = threading.Lock()

        # Load previous state
        self._load_state()

        # Circuit breaker manager (unified risk protection)
        cb_config = _cfg.circuit_breakers
        cb_state_file = Path(__file__).parent / "data" / "circuit_breaker_state.json"
        self.circuit_breaker = CircuitBreakerManager(
            config=cb_config,
            initial_capital=initial_capital,
            state_file=cb_state_file,
            on_trip=self._on_circuit_breaker_trip,
        )

        logger.info(
            f"PaperTraderV3 initialized with ${initial_capital:,.2f} per portfolio"
        )
        logger.info(f"Loaded {len(self.validated_symbols)} validated symbols")
        logger.info(
            f"Circuit breakers: {'enabled' if cb_config.enabled else 'disabled'}"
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
            logger.error(f"Error loading watchlist: {e}")
        return symbols

    def _load_state(self) -> None:
        """Load state from JSON file with validation and file locking."""
        try:
            if not STATE_FILE.exists():
                return
        except (PermissionError, OSError) as e:
            logger.error(f"Cannot check state file existence: {e}")
            return

        try:
            # Use file locking if available (same as save_state)
            lock_file = STATE_FILE.with_suffix(".json.lock")
            from contextlib import nullcontext

            lock = (
                filelock.FileLock(lock_file, timeout=FILE_LOCK_TIMEOUT)
                if FILE_LOCK_AVAILABLE
                else nullcontext()
            )

            with lock, open(STATE_FILE, encoding="utf-8") as f:
                data = json.load(f)

            # Validate top-level structure
            if not isinstance(data, dict):
                logger.error("Invalid state file: not a dict")
                return

            # P3-6: Check schema version for migration compatibility
            schema_version = data.get("schema_version", 1)
            if schema_version < CURRENT_SCHEMA_VERSION:
                logger.warning(
                    f"Loading old state format v{schema_version}, "
                    f"current is v{CURRENT_SCHEMA_VERSION}. "
                    "State will be upgraded on next save."
                )

            # REMOVED (2026-01-22): Aggressive portfolio eliminated
            # Data preserved in data/archive/agg_reddit_backup_*.json

            # Load conservative portfolio
            con_data = data.get("conservative", {})
            if isinstance(con_data, dict):
                self.conservative.cash = float(
                    con_data.get("cash", self.conservative.initial_capital)
                )
                self.conservative.total_commissions = float(
                    con_data.get("total_commissions", 0)
                )
                self._load_positions(
                    self.conservative, con_data.get("position_details", [])
                )
                self._load_trades(self.conservative, con_data.get("trades_history", []))
                self._load_cooling_period(self.conservative, con_data)
                self._load_daily_loss_state(self.conservative, con_data)
                self._load_recently_closed(self.conservative, con_data)

            # Load hybrid portfolio
            hybrid_data = data.get("hybrid", {})
            if isinstance(hybrid_data, dict):
                self.hybrid.cash = float(
                    hybrid_data.get("cash", self.hybrid.initial_capital)
                )
                self.hybrid.total_commissions = float(
                    hybrid_data.get("total_commissions", 0)
                )
                self._load_positions(
                    self.hybrid, hybrid_data.get("position_details", [])
                )
                self._load_trades(self.hybrid, hybrid_data.get("trades_history", []))
                self._load_cooling_period(self.hybrid, hybrid_data)
                self._load_daily_loss_state(self.hybrid, hybrid_data)
                self._load_recently_closed(self.hybrid, hybrid_data)

            # Load smart portfolio
            smart_data = data.get("smart", {})
            if isinstance(smart_data, dict):
                self.smart.cash = float(
                    smart_data.get("cash", self.smart.initial_capital)
                )
                self.smart.total_commissions = float(
                    smart_data.get("total_commissions", 0)
                )
                self._load_positions(self.smart, smart_data.get("position_details", []))
                self._load_trades(self.smart, smart_data.get("trades_history", []))
                self._load_cooling_period(self.smart, smart_data)
                self._load_daily_loss_state(self.smart, smart_data)
                self._load_recently_closed(self.smart, smart_data)

            # Load carver portfolio
            carver_data = data.get("carver", {})
            if isinstance(carver_data, dict):
                self.carver.cash = float(
                    carver_data.get("cash", self.carver.initial_capital)
                )
                self.carver.total_commissions = float(
                    carver_data.get("total_commissions", 0)
                )
                self._load_positions(
                    self.carver, carver_data.get("position_details", [])
                )
                self._load_trades(self.carver, carver_data.get("trades_history", []))
                self._load_cooling_period(self.carver, carver_data)
                self._load_daily_loss_state(self.carver, carver_data)
                self._load_recently_closed(self.carver, carver_data)

            # Load max portfolio (2026-01-29: CPCV-optimized parameters)
            max_data = data.get("max", {})
            if isinstance(max_data, dict):
                self.max.cash = float(max_data.get("cash", self.max.initial_capital))
                self.max.total_commissions = float(max_data.get("total_commissions", 0))
                self._load_positions(self.max, max_data.get("position_details", []))
                self._load_trades(self.max, max_data.get("trades_history", []))
                self._load_cooling_period(self.max, max_data)
                self._load_daily_loss_state(self.max, max_data)
                self._load_recently_closed(self.max, max_data)

            # REMOVED (2026-01-22): Reddit portfolio eliminated
            # Data preserved in data/archive/agg_reddit_backup_*.json

            # P1-7 FIX (2026-01-31): Validate portfolio integrity after loading
            for portfolio in [
                self.conservative,
                self.hybrid,
                self.smart,
                self.carver,
                self.max,
            ]:
                self._validate_portfolio_integrity(portfolio)

            logger.info(
                f"Loaded state: CON {len(self.conservative.positions)} pos, HYB {len(self.hybrid.positions)} pos, SMT {len(self.smart.positions)} pos, CVR {len(self.carver.positions)} pos, MAX {len(self.max.positions)} pos"
            )

        except json.JSONDecodeError as e:
            # Error Handling FIX (2026-01-20): Add exc_info for better debugging
            logger.error(f"Invalid JSON in state file: {e}", exc_info=True)
        except (ValueError, TypeError) as e:
            logger.error(f"Invalid data types in state file: {e}", exc_info=True)
        except Exception as e:
            # Handle filelock.Timeout specifically if available
            if FILE_LOCK_AVAILABLE and isinstance(e, filelock.Timeout):
                logger.error("Could not acquire file lock for state file (read)")
            else:
                logger.error(
                    f"Error loading state: {type(e).__name__}: {e}", exc_info=True
                )

    def _load_positions(self, portfolio: Portfolio, positions_data: list[dict]):
        """Load positions into portfolio with validation."""
        if not isinstance(positions_data, list):
            logger.warning(f"Invalid positions data for {portfolio.name}: not a list")
            return

        for p in positions_data:
            try:
                # Validate required fields
                if not isinstance(p, dict):
                    logger.warning("Skipping invalid position: not a dict")
                    continue

                required = [
                    "symbol",
                    "direction",
                    "entry_price",
                    "shares",
                    "entry_time",
                ]
                missing = [k for k in required if k not in p]
                if missing:
                    logger.warning(f"Skipping position missing fields: {missing}")
                    continue

                # Validate values
                if p["entry_price"] <= 0 or p["shares"] <= 0:
                    logger.warning(
                        f"Skipping position with invalid price/shares: {p['symbol']}"
                    )
                    continue

                # ARCH FIX #5: Validate NaN/inf in numeric fields
                if not np.isfinite(float(p["entry_price"])) or not np.isfinite(
                    float(p["shares"])
                ):
                    logger.warning(
                        f"Skipping position with NaN/inf values: {p['symbol']}"
                    )
                    continue

                if p["direction"] not in ["long", "short"]:
                    logger.warning(
                        f"Skipping position with invalid direction: {p['direction']}"
                    )
                    continue

                # Safe datetime parsing
                entry_time = self._parse_datetime(p["entry_time"])
                if entry_time is None:
                    logger.warning(
                        f"Skipping position with invalid entry_time: {p['symbol']}"
                    )
                    continue

                pos = Position(
                    symbol=str(p["symbol"]),
                    direction=p["direction"],
                    entry_price=float(p["entry_price"]),
                    shares=float(p["shares"]),
                    stop_loss=float(p.get("stop_loss", 0)),
                    target=float(p.get("target", 0)),
                    entry_time=entry_time,
                    entry_commission=float(p.get("entry_commission", 0)),
                    current_price=float(p.get("current_price", p["entry_price"])),
                    signal_quality=str(p.get("signal_quality", "")),
                    signal_score=float(p.get("signal_score", 0)),
                    # FIX: Restore additional Position fields from state
                    atr=float(p.get("atr", 0)),
                    highest_price=float(p.get("highest_price", p["entry_price"])),
                    lowest_price=float(p.get("lowest_price", p["entry_price"])),
                    partial_exit_done=bool(p.get("partial_exit_done", False)),
                    entry_volume_ratio=float(p.get("entry_volume_ratio", 1.0)),
                    original_shares=float(p.get("original_shares", p["shares"])),
                    mae=float(p.get("mae", 0)),
                    mfe=float(p.get("mfe", 0)),
                    # Signal-aware trailing stop fields
                    trailing_resets=int(p.get("trailing_resets", 0)),
                    trailing_holds=int(p.get("trailing_holds", 0)),
                    last_reset_time=self._parse_datetime(p.get("last_reset_time")),
                )
                pos.trailing_stop = float(p.get("trailing_stop") or pos.stop_loss)
                pos.at_breakeven = bool(p.get("at_breakeven", False))
                portfolio.positions[pos.symbol] = pos

            except (ValueError, TypeError, KeyError) as e:
                logger.warning(f"Error loading position: {e}")

    def _parse_datetime(self, value: str) -> datetime | None:
        """Safely parse ISO datetime string, returning None on failure."""
        if not value:
            return None
        try:
            # Handle various ISO formats
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except (ValueError, AttributeError) as e:
            logger.warning(f"Invalid datetime format '{value}': {e}")
            return None

    def _safe_float(self, value) -> float:
        """Convert value to float, handling NaN by returning 0.0."""
        try:
            f = float(value)
            # Check if value is NaN and convert to 0.0
            if f != f:  # NaN != NaN is True
                return 0.0
            return f
        except (ValueError, TypeError):
            return 0.0

    def _load_trades(self, portfolio: Portfolio, trades_data: list[dict]) -> None:
        """Load trades into portfolio with validation."""
        if not isinstance(trades_data, list):
            return

        for t in trades_data:
            try:
                # Validate required fields
                if not isinstance(t, dict):
                    continue

                # Safe datetime parsing
                entry_time = self._parse_datetime(t.get("entry_time", ""))
                exit_time = self._parse_datetime(t.get("exit_time", ""))
                if entry_time is None or exit_time is None:
                    logger.warning(
                        f"Skipping trade with invalid datetime: {t.get('symbol', 'unknown')}"
                    )
                    continue

                trade = Trade(
                    symbol=t["symbol"],
                    direction=t["direction"],
                    entry_price=float(t["entry_price"]),
                    exit_price=float(t["exit_price"]),
                    shares=float(t["shares"]),
                    entry_time=entry_time,
                    exit_time=exit_time,
                    pnl=float(t["pnl"]),
                    pnl_pct=float(t.get("pnl_pct", 0)),
                    exit_reason=str(t.get("exit_reason", "")),
                    entry_commission=float(t.get("entry_commission", 0)),
                    exit_commission=float(t.get("exit_commission", 0)),
                    signal_quality=str(t.get("signal_quality", "")),
                    signal_score=float(t.get("signal_score", 0)),
                    # FIX: Load MAE/MFE if available (backward compatible with existing data)
                    mae=float(t.get("mae", 0)),
                    mfe=float(t.get("mfe", 0)),
                )
                portfolio.trades.append(trade)
            except (ValueError, TypeError, KeyError) as e:
                logger.warning(f"Error loading trade: {e}")

    def _load_cooling_period(self, portfolio: Portfolio, portfolio_data: dict) -> None:
        """Load B2 cooling period state from saved data."""
        try:
            portfolio.consecutive_losses = int(
                portfolio_data.get("consecutive_losses", 0)
            )
            cooling_str = portfolio_data.get("cooling_until")
            if cooling_str:
                portfolio.cooling_until = self._parse_datetime(cooling_str)
            else:
                portfolio.cooling_until = None
        except (ValueError, TypeError) as e:
            logger.warning(f"Error loading cooling period for {portfolio.name}: {e}")
            portfolio.consecutive_losses = 0
            portfolio.cooling_until = None

    def _load_daily_loss_state(
        self, portfolio: Portfolio, portfolio_data: dict
    ) -> None:
        """Load B4 daily loss limit state from saved data."""
        try:
            today = datetime.now().strftime("%Y-%m-%d")
            saved_date = portfolio_data.get("day_start_date", "")

            if saved_date == today:
                # Same day - restore saved day_start_equity
                portfolio.day_start_equity = float(
                    portfolio_data.get("day_start_equity", portfolio.get_equity())
                )
                portfolio.day_start_date = saved_date
            else:
                # New day - reset day_start_equity to current equity
                portfolio.day_start_equity = portfolio.get_equity()
                portfolio.day_start_date = today
                logger.info(
                    f"[{portfolio.name}] New day - reset day_start_equity to ${portfolio.day_start_equity:.2f}"
                )
        except (ValueError, TypeError) as e:
            logger.warning(f"Error loading daily loss state for {portfolio.name}: {e}")
            portfolio.day_start_equity = portfolio.get_equity()
            portfolio.day_start_date = datetime.now().strftime("%Y-%m-%d")

    def _load_recently_closed(self, portfolio: Portfolio, portfolio_data: dict) -> None:
        """BUG FIX: Load recently_closed state from saved data for cooldown tracking."""
        try:
            recently_closed_data = portfolio_data.get("recently_closed", {})
            if isinstance(recently_closed_data, dict):
                for symbol, close_time_str in recently_closed_data.items():
                    parsed_time = self._parse_datetime(close_time_str)
                    if parsed_time:
                        portfolio.recently_closed[symbol] = parsed_time
        except (ValueError, TypeError) as e:
            logger.warning(f"Error loading recently_closed for {portfolio.name}: {e}")

    def _validate_portfolio_integrity(self, portfolio: Portfolio) -> None:
        """P1-7 FIX (2026-01-31): Validate portfolio state integrity after loading.

        Checks:
        1. Cash must be non-negative (negative cash indicates corruption)
        2. Equity = cash + sum(position values) must be consistent

        If validation fails, logs error and resets cash to initial capital.
        """
        # Check 1: Cash must be non-negative
        if portfolio.cash < 0:
            logger.error(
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
            logger.warning(
                f"[{portfolio.name}] INTEGRITY WARNING: Equity mismatch. "
                f"Calculated: ${calculated_equity:.2f}, "
                f"Reported: ${reported_equity:.2f}, "
                f"Diff: ${equity_diff:.2f}"
            )

        # Check 3: Peak equity should be >= current equity (sanity check)
        if portfolio.peak_equity < reported_equity:
            logger.info(
                f"[{portfolio.name}] Updating peak_equity from "
                f"${portfolio.peak_equity:.2f} to ${reported_equity:.2f}"
            )
            portfolio.peak_equity = reported_equity

    def _check_daily_loss_limit(self, portfolio: Portfolio) -> tuple[bool, str]:
        """B4: Check if portfolio has exceeded daily loss limit.

        Returns:
            Tuple[bool, str]: (can_trade, reason)
        """
        today = datetime.now().strftime("%Y-%m-%d")

        # Check if it's a new day - reset tracking
        if portfolio.day_start_date != today:
            portfolio.day_start_equity = portfolio.get_equity()
            portfolio.day_start_date = today
            logger.info(
                f"[{portfolio.name}] New day - reset day_start_equity to ${portfolio.day_start_equity:.2f}"
            )

        current_equity = portfolio.get_equity()
        if portfolio.day_start_equity > 0:
            daily_pnl_pct = (
                (current_equity - portfolio.day_start_equity)
                / portfolio.day_start_equity
            ) * 100
        else:
            daily_pnl_pct = 0.0

        if daily_pnl_pct < DAILY_LOSS_LIMIT_PCT:
            return (
                False,
                f"Daily loss limit ({daily_pnl_pct:.1f}% < {DAILY_LOSS_LIMIT_PCT}%)",
            )
        return True, "OK"

    def _check_emergency_halt(self) -> bool:
        """B5: Check if any portfolio has exceeded emergency drawdown threshold.

        Creates STOP_TRADING file and sends Telegram alert if triggered.

        Returns:
            bool: True if emergency halt was triggered
        """
        for portfolio in [
            self.conservative,
            self.hybrid,
            self.smart,
            self.carver,
            self.max,
        ]:
            dd = portfolio.get_drawdown()
            if dd > EMERGENCY_DRAWDOWN_PCT:
                # Create kill switch file
                halt_msg = (
                    f"EMERGENCY HALT: {portfolio.name} drawdown {dd:.1f}%\n"
                    f"Threshold: {EMERGENCY_DRAWDOWN_PCT}%\n"
                    f"Time: {datetime.now()}\n"
                    f"Manual review required before resuming."
                )
                KILL_SWITCH_FILE.write_text(halt_msg)

                # Send Telegram alert
                self.telegram.send(
                    f"🚨 <b>EMERGENCY HALT</b>\n\n"
                    f"Portfolio: {portfolio.name.upper()}\n"
                    f"Drawdown: {dd:.1f}% (limit: {EMERGENCY_DRAWDOWN_PCT}%)\n\n"
                    f"Trading STOPPED. Delete STOP_TRADING to resume."
                )

                logger.critical(
                    f"EMERGENCY HALT: {portfolio.name} drawdown {dd:.1f}% exceeds {EMERGENCY_DRAWDOWN_PCT}%"
                )
                return True
        return False

    def _on_circuit_breaker_trip(self, trip: BreakerTrip) -> None:
        """
        Callback when a circuit breaker trips.
        Sends Telegram notification with details.
        """
        # Map breaker types to display names
        breaker_names = {
            "DAILY_LOSS": "Daily Loss Limit",
            "WEEKLY_LOSS": "Weekly Loss Limit",
            "MAX_DRAWDOWN": "Max Drawdown",
            "VIX_HALT": "VIX Fear Level",
            "PORTFOLIO_HEAT": "Portfolio Heat",
        }
        breaker_name = breaker_names.get(trip.breaker_type.name, trip.breaker_type.name)

        # Format resume time if available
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

        # Send Telegram notification
        self.telegram.send(
            f"<b>CIRCUIT BREAKER TRIPPED</b>\n\n"
            f"Type: {breaker_name}\n"
            f"Value: {trip.value:.2f}%\n"
            f"Threshold: {trip.threshold:.2f}%\n"
            f"Message: {trip.message}"
            f"{resume_str}"
        )

        logger.warning(
            f"Circuit breaker tripped: {trip.breaker_type.name} - {trip.message}"
        )

    def _check_circuit_breakers(self, portfolio: Portfolio) -> tuple[bool, str]:
        """
        Check all circuit breakers for a portfolio.

        Uses the unified CircuitBreakerManager to check:
        - Daily loss limit
        - Weekly loss limit
        - Max drawdown
        - VIX halt level
        - Portfolio heat

        Returns:
            Tuple[bool, str]: (can_trade, reason)
        """
        # Skip if circuit breakers disabled
        if not self.circuit_breaker.config.enabled:
            return True, "OK"

        # Get current VIX level
        vix = self._get_vix_level()

        # Build positions dict for portfolio heat calculation
        positions_dict = {}
        for symbol, pos in portfolio.positions.items():
            positions_dict[symbol] = {
                "entry_price": pos.entry_price,
                "stop_loss": pos.stop_loss,
                "shares": pos.shares,
            }

        # Check all circuit breakers
        can_trade, reason = self.circuit_breaker.check_all(
            equity=portfolio.get_equity(), vix=vix, positions=positions_dict
        )

        if not can_trade:
            logger.info(f"[{portfolio.name}] Circuit breaker blocked entry: {reason}")

        return can_trade, reason

    def save_state(self, max_retries: int = 3) -> bool:
        """Save state with retry logic for I/O failures.

        Args:
            max_retries: Maximum number of retry attempts (default: 3)

        Returns:
            True if state was saved successfully, False otherwise
        """
        for attempt in range(max_retries):
            try:
                success = self._save_state_internal()
                if success:
                    return True
                # If _save_state_internal returned False, treat as failure
                raise OSError("Internal save returned False")
            except (OSError, PermissionError) as e:
                if attempt < max_retries - 1:
                    wait_time = 2**attempt  # 1, 2, 4 seconds
                    logger.warning(
                        f"State save failed (attempt {attempt + 1}/{max_retries}), "
                        f"retrying in {wait_time}s: {e}"
                    )
                    time.sleep(wait_time)
                else:
                    logger.error(f"State save failed after {max_retries} attempts: {e}")
                    return False
            except Exception as e:
                # Handle filelock.Timeout specifically if available
                if FILE_LOCK_AVAILABLE and isinstance(e, filelock.Timeout):
                    if attempt < max_retries - 1:
                        wait_time = 2**attempt
                        logger.warning(
                            f"File lock timeout (attempt {attempt + 1}/{max_retries}), "
                            f"retrying in {wait_time}s"
                        )
                        time.sleep(wait_time)
                    else:
                        logger.error(
                            f"Could not acquire file lock after {max_retries} attempts"
                        )
                        return False
                else:
                    logger.error(
                        f"Unexpected error saving state: {type(e).__name__}: {e}"
                    )
                    return False
        return False

    def _save_state_internal(self) -> bool:
        """Save state to JSON file with backup and file locking (internal implementation)."""
        # 5 portfolios (2026-01-29: Added MAX portfolio)
        state = {
            "schema_version": CURRENT_SCHEMA_VERSION,  # P3-6: Schema versioning for migrations
            "conservative": self.conservative.to_dict(),
            "hybrid": self.hybrid.to_dict(),
            "smart": self.smart.to_dict(),
            "carver": self.carver.to_dict(),
            "max": self.max.to_dict(),
            "shared": {
                "regime": self.current_regime,
                "crypto_regime": self.crypto_regime,
                "last_scan": datetime.now().isoformat(),
            },
        }

        def json_serializer(obj):
            """Custom JSON serializer for numpy types and datetime."""
            if isinstance(obj, (np.integer, np.int64, np.int32)):
                return int(obj)
            elif isinstance(obj, (np.floating, np.float64, np.float32)):
                return float(obj)
            elif isinstance(obj, np.ndarray):
                return obj.tolist()
            elif isinstance(obj, datetime):
                return obj.isoformat()
            return str(obj)

        # Use file locking if available
        lock_file = STATE_FILE.with_suffix(".json.lock")

        # Use contextlib.nullcontext as fallback when filelock unavailable
        from contextlib import nullcontext

        lock = (
            filelock.FileLock(lock_file, timeout=FILE_LOCK_TIMEOUT)
            if FILE_LOCK_AVAILABLE
            else nullcontext()
        )

        with lock:
            # Create timestamped backup of existing state (keep last 3)
            if STATE_FILE.exists():
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                backup_file = STATE_FILE.parent / f"paper_trading_v3.{timestamp}.backup"
                shutil.copy2(STATE_FILE, backup_file)

                # Clean old backups (keep last 3)
                backups = sorted(STATE_FILE.parent.glob("paper_trading_v3.*.backup"))
                for old_backup in backups[:-3]:
                    try:
                        old_backup.unlink()
                    except OSError:
                        pass

            # Write to temp file first, then rename (atomic on most systems)
            temp_file = STATE_FILE.with_suffix(".json.tmp")
            with open(temp_file, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2, default=json_serializer)

            # Atomic rename
            temp_file.replace(STATE_FILE)
        return True

    def _save_signals(self, signals: list[dict]):
        """Save scanned signals for Telegram display."""
        signals_file = Path(__file__).parent / "data" / "v3_signals.json"
        try:
            # Get all existing positions across all portfolios for correlation check
            all_positions = set()
            for portfolio in [
                self.conservative,
                self.hybrid,
                self.smart,
                self.carver,
                self.max,
            ]:
                all_positions.update(portfolio.positions.keys())

            # Determine which portfolios would accept each signal
            enriched = []
            for s in signals:
                symbol = s["symbol"]
                score = s.get("score", 0)
                quality = s.get("entry_quality", "")
                direction = s.get("direction", "LONG" if score > 0 else "SHORT")

                # Calculate momentum and volume metrics for display
                momentum_ok = None  # None = no data
                volume_mult = None
                is_crypto_symbol = self._is_crypto(
                    symbol
                )  # Check early for filter selection
                momentum_bars = (
                    CRYPTO_MOMENTUM_BARS if is_crypto_symbol else SMART_MOMENTUM_BARS
                )
                try:
                    # PERF FIX #5: Use cached DataFrame from signal instead of re-fetching
                    df = s.get("_df")
                    if df is None:
                        timeframe = self._get_timeframe(symbol)
                        df = self._data_fetcher.fetch(
                            symbol, interval=timeframe, period="5d"
                        )
                    if df is not None and len(df) >= momentum_bars + 1:
                        # A2: Momentum - N consecutive bars in direction (1 for crypto, 2 for stocks)
                        closes = df["close"].iloc[-(momentum_bars + 1) :].values
                        is_long = direction in ["LONG", "STRONG_LONG"]
                        if is_long:
                            momentum_ok = all(
                                closes[i] > closes[i - 1] for i in range(1, len(closes))
                            )
                        else:
                            momentum_ok = all(
                                closes[i] < closes[i - 1] for i in range(1, len(closes))
                            )

                    if df is not None and len(df) >= 21:
                        # A3: Volume ratio - current vs 20-bar average
                        avg_volume = df["volume"].iloc[-VOLUME_AVG_BARS:-1].mean()
                        current_volume = df["volume"].iloc[-1]
                        if avg_volume > 0:
                            volume_mult = current_volume / avg_volume
                except Exception as e:
                    logger.warning(
                        f"Error calculating momentum/volume for {symbol}: {e}"
                    )

                # Calculate R:R and ER for display and flag checks
                entry_price = float(s.get("entry_price", 0))
                stop_loss = float(s.get("stop_loss", 0))
                target = float(s.get("target", 0))
                risk_reward = float(s.get("risk_reward", 0))
                atr = float(s.get("atr", 0))
                efficiency_ratio = float(s.get("efficiency_ratio", 0))

                # REG: Check if direction matches regime
                # is_crypto_symbol already calculated above for momentum/volume filters
                is_crypto = is_crypto_symbol  # Reuse for consistency
                regime = self.crypto_regime if is_crypto else self.current_regime
                is_long = direction in ["LONG", "STRONG_LONG"]

                # Regime match logic (global regime - used by AGG only)
                if direction == "NEUTRAL":
                    regime_ok = False  # Neutral signals shouldn't trade
                elif is_crypto and not CRYPTO_USE_REGIME_FILTER:
                    regime_ok = (
                        True  # Crypto: regime filter disabled (decoupled from SPY)
                    )
                elif is_long:
                    regime_ok = regime in [
                        "BULL",
                        "SIDEWAYS",
                    ]  # LONG OK in BULL/SIDEWAYS
                else:  # SHORT
                    regime_ok = regime in [
                        "BEAR",
                        "SIDEWAYS",
                    ]  # SHORT OK in BEAR/SIDEWAYS

                # Sector regime check (used by CON/HYBRID/SMART/CARVER)
                # This checks the specific sector proxy (e.g., BTC-USD for crypto)
                sector_regime_ok = True  # Default to True
                if direction != "NEUTRAL" and self.sector_regime is not None:
                    try:
                        can_trade_sector, _, _ = (
                            self.sector_regime.should_trade_with_sector(
                                symbol, "long" if is_long else "short"
                            )
                        )
                        sector_regime_ok = can_trade_sector
                    except Exception as e:
                        # HIGH-4 FIX (2026-01-20): Block trade on error (conservative)
                        logger.warning(f"Sector regime check failed for {symbol}: {e}")
                        sector_regime_ok = False  # On error, block trade (conservative)

                # Common filters - use crypto-specific values for crypto symbols
                if is_crypto:
                    rr_ok = risk_reward >= CRYPTO_MIN_RR
                    er_ok = efficiency_ratio >= CRYPTO_MIN_EFFICIENCY_RATIO
                else:
                    rr_ok = risk_reward >= MIN_RISK_REWARD
                    er_ok = efficiency_ratio >= MIN_EFFICIENCY_RATIO

                # Check entry criteria with ALL filters (explicit bool() to avoid numpy bool issues)
                # SMART filters (calculated first, needed for HYBRID crypto)
                # Use crypto-specific thresholds for crypto symbols
                # FIX (2026-01-21): Volume must exist AND meet threshold for SMART/HYBRID (A3 requirement)
                # Previously allowed None (no data) to pass, causing CRO-USD to show flags without volume
                if is_crypto:
                    vol_ok = (
                        volume_mult is not None
                        and volume_mult >= CRYPTO_VOLUME_MULTIPLIER
                    )
                else:
                    vol_ok = (
                        volume_mult is not None
                        and volume_mult >= SMART_VOLUME_MULTIPLIER
                    )
                mom_ok = momentum_ok is True  # Must be explicitly True

                # REMOVED (2026-01-22): AGG portfolio eliminated
                # CON: EXCELLENT/GOOD + score > 40 + common filters + SECTOR REGIME
                con_ok = bool(
                    quality in ["EXCELLENT", "GOOD"]
                    and abs(score) > CONSERVATIVE_MIN_SCORE
                    and rr_ok
                    and er_ok
                    and regime_ok
                    and sector_regime_ok
                )
                # SMART: + momentum + volume filters + SECTOR REGIME
                smart_ok = bool(
                    quality in ["EXCELLENT", "GOOD"]
                    and abs(score) > SMART_MIN_SCORE
                    and rr_ok
                    and er_ok
                    and regime_ok
                    and sector_regime_ok
                    and mom_ok
                    and vol_ok
                )
                # HYBRID: CARVER for stocks, SMART for crypto + SECTOR REGIME
                # Crypto must pass SMART criteria (includes momentum + volume)
                if is_crypto:
                    hybrid_ok = smart_ok  # Already includes sector_regime_ok
                else:
                    hybrid_ok = bool(
                        quality in ["EXCELLENT", "GOOD"]
                        and abs(score) > HYBRID_MIN_SCORE
                        and rr_ok
                        and er_ok
                        and regime_ok
                        and sector_regime_ok
                    )
                # CARVER: same filters as CON + SECTOR REGIME
                carver_ok = bool(
                    quality in ["EXCELLENT", "GOOD"]
                    and abs(score) > CARVER_MIN_SCORE
                    and rr_ok
                    and er_ok
                    and regime_ok
                    and sector_regime_ok
                )
                # MAX: CPCV-optimized with differentiated crypto/stock thresholds
                # 2026-01-30: R:R is now DYNAMIC based on volatility regime
                vol_regime = s.get("volatility_regime", "NORMAL")
                if is_crypto:
                    max_score_ok = abs(score) >= MAX_CRYPTO_MIN_SCORE
                    # Dynamic R:R for crypto based on volatility
                    if MAX_CRYPTO_DYNAMIC_RR:
                        if vol_regime == "HIGH":
                            max_min_rr = MAX_CRYPTO_RR_HIGH
                        elif vol_regime == "LOW":
                            max_min_rr = MAX_CRYPTO_RR_LOW
                        else:
                            max_min_rr = MAX_CRYPTO_RR_NORMAL
                    else:
                        max_min_rr = MAX_CRYPTO_MIN_RR
                    max_rr_ok = risk_reward >= max_min_rr
                else:
                    max_score_ok = abs(score) >= MAX_STOCK_MIN_SCORE
                    # Dynamic R:R for stocks based on VIX + volatility
                    if MAX_STOCK_DYNAMIC_RR:
                        vix = (
                            self.vix_store.get_vix()
                            if hasattr(self, "vix_store")
                            else 20.0
                        )
                        if vix > 25 or vol_regime == "HIGH":
                            max_min_rr = MAX_STOCK_RR_HIGH
                        elif vix < 15 or vol_regime == "LOW":
                            max_min_rr = MAX_STOCK_RR_LOW
                        else:
                            max_min_rr = MAX_STOCK_RR_NORMAL
                    else:
                        max_min_rr = MAX_STOCK_MIN_RR
                    max_rr_ok = risk_reward >= max_min_rr
                max_ok = bool(
                    quality in ["EXCELLENT", "GOOD"]
                    and max_score_ok
                    and max_rr_ok
                    and regime_ok
                    and sector_regime_ok
                )
                # REMOVED (2026-01-22): REDDIT portfolio eliminated

                # COR: Check for potential correlation conflicts
                correlation_with = None
                if all_positions:
                    if is_crypto:
                        # Crypto correlates with any other crypto position
                        crypto_positions = [
                            p for p in all_positions if self._is_crypto(p)
                        ]
                        if crypto_positions:
                            correlation_with = crypto_positions[
                                0
                            ]  # Show first conflict
                    else:
                        # Stock might correlate with same sector
                        symbol_sector = SECTOR_MAP.get(symbol)
                        if symbol_sector:
                            for pos in all_positions:
                                if SECTOR_MAP.get(pos) == symbol_sector:
                                    correlation_with = pos
                                    break

                enriched.append(
                    {
                        "symbol": symbol,
                        "score": float(score),
                        "direction": direction,
                        "entry_quality": quality,
                        "entry_price": entry_price,
                        "stop_loss": stop_loss,
                        "target": target,
                        "risk_reward": risk_reward,
                        "atr": atr,
                        "efficiency_ratio": self._safe_float(
                            s.get("efficiency_ratio", 0)
                        ),  # Perry Kaufman ER (NaN-safe)
                        # 5 portfolios (2026-01-29: Added MAX after CARVER)
                        "con_ok": con_ok,
                        "hybrid_ok": hybrid_ok,
                        "smart_ok": smart_ok,
                        "carver_ok": carver_ok,
                        "max_ok": max_ok,
                        "regime_ok": regime_ok,
                        "sector_regime_ok": sector_regime_ok,  # Sector-specific regime check
                        "correlation_with": correlation_with,
                        "momentum_ok": momentum_ok,  # A2: True if N consecutive bars in direction
                        "volume_mult": volume_mult,  # A3: Current volume / 20-bar average
                    }
                )

            data = {
                "signals": enriched,
                "total_scanned": self.last_scan_total,  # Total symbols scanned (filtered by market hours) - FIX (2026-01-23)
                "timestamp": datetime.now().isoformat(),
                "regime": self.current_regime,
                "crypto_regime": self.crypto_regime,
            }
            # HIGH-1 FIX: Use safe_write_json for atomic write with file locking
            # Prevents race condition when telegram_daemon reads while we write
            safe_write_json(signals_file, data, timeout=FILE_LOCK_TIMEOUT)
        except Exception as e:
            logger.warning(f"Error saving signals: {e}")

    def _rotate_decisions_file(self):
        """Rotate decisions file if it exceeds size limit (from config)."""
        try:
            decisions_path = Path(DECISIONS_FILE)
            if not decisions_path.exists():
                return

            # Check file size (from config, default 10MB)
            max_size_mb = _cfg.logging_decisions_max_size_mb
            max_size = max_size_mb * 1024 * 1024
            if decisions_path.stat().st_size < max_size:
                return

            # Rotate: keep last N backups (from config)
            num_backups = _cfg.logging_decisions_backups
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_path = decisions_path.with_suffix(f".{timestamp}.backup")
            decisions_path.rename(backup_path)
            logger.info(f"Rotated decisions file to {backup_path}")

            # Clean old backups (keep last N)
            backups = sorted(decisions_path.parent.glob("v3_decisions.*.backup"))
            for old_backup in backups[:-num_backups]:
                try:
                    old_backup.unlink()
                    logger.debug(f"Removed old backup: {old_backup}")
                except OSError:
                    pass
        except Exception as e:
            logger.warning(f"Error rotating decisions file: {e}")

    def _log_decision(self, decision_type: str, portfolio: str, symbol: str, **kwargs):
        """Log a trading decision to JSONL file for analysis."""
        try:
            # Rotate if needed (check every write - file check is fast)
            self._rotate_decisions_file()

            entry = {
                "timestamp": datetime.now().isoformat(),
                "type": decision_type,  # SIGNAL, SKIP, ENTER, EXIT, TRAILING_RESET
                "portfolio": portfolio,  # AGG, CON, HYBRID, SMART, CARVER, REDDIT
                "symbol": symbol,
                "regime": self.current_regime,
            }
            entry.update(kwargs)

            # FIX (2026-01-23): Use append_jsonl with file locking to prevent race conditions
            append_jsonl(DECISIONS_FILE, entry)
        except Exception as e:
            logger.warning(f"Error logging decision: {e}")

    # =========================================================================
    # PRICE AND DATA FETCHING
    # =========================================================================

    def _get_current_price(self, symbol: str) -> float | None:
        """Get current price for a symbol using shared thread-safe fetcher."""
        return self._price_fetcher.get_price(symbol)

    def _fetch_data(
        self, symbol: str, period: str = "5d", interval: str = "5m"
    ) -> pd.DataFrame | None:
        """Fetch OHLCV data for a symbol using HybridFetcher (IBKR with Yahoo fallback)."""
        try:
            # Use HybridFetcher for automatic source selection and fallback
            df = self._data_fetcher.fetch(symbol, interval=interval, period=period)
            if df is None or df.empty:
                return None
            # Handle MultiIndex columns (from yfinance with multiple tickers)
            if hasattr(df.columns, "nlevels") and df.columns.nlevels > 1:
                df.columns = df.columns.get_level_values(0)
            # Ensure columns are lowercase
            df.columns = [c.lower() for c in df.columns]
            return df
        except ConnectionError as e:
            logger.warning(f"Network error fetching {symbol}: {e}")
        except ValueError as e:
            logger.warning(f"Invalid data for {symbol}: {e}")
        except Exception as e:
            logger.warning(f"Error fetching {symbol}: {type(e).__name__}: {e}")
        return None

    def _calculate_atr(self, df: pd.DataFrame, period: int = None) -> float:
        """Calculate ATR. Uses config default period if not specified.

        FIX (2026-01-23): Drop NaN rows before calculation. This is necessary because
        batch fetches for mixed-symbol groups (crypto + European) create DataFrames
        with NaN values for timestamps when a market was closed.
        """
        if period is None:
            period = _cfg.indicators.atr_period

        # FIX (2026-01-23): Drop NaN rows to handle mixed-symbol batch data
        df_clean = df[["high", "low", "close"]].dropna()

        if len(df_clean) < period:
            return 0.0
        high = df_clean["high"]
        low = df_clean["low"]
        close = df_clean["close"]
        tr1 = high - low
        tr2 = abs(high - close.shift())
        tr3 = abs(low - close.shift())
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        atr_value = tr.rolling(period).mean().iloc[-1]
        if pd.isna(atr_value):
            return 0.0
        return float(atr_value)

    def _calculate_efficiency_ratio(
        self, df: pd.DataFrame, period: int = None
    ) -> float:
        """Calculate Efficiency Ratio (Perry Kaufman).

        Uses config default period if not specified.
        ER measures how efficiently price moves in one direction.
        ER = |Total Change| / Sum(|Daily Changes|)

        Interpretation:
        - ER > 0.3: Strong trend, good for momentum trading
        - ER < 0.15: Choppy market, skip entry (too noisy)
        - 0.15-0.3: Moderate trend, reduced position size

        Args:
            df: DataFrame with 'close' column
            period: Lookback period (uses config default if not specified)

        Returns:
            Efficiency Ratio between 0 and 1
        """
        if period is None:
            period = _cfg.indicators.efficiency_ratio_period

        # FIX (2026-01-23): Drop NaN rows before calculation
        # Batch fetches for mixed-symbol groups create DataFrames with NaN
        close_series = df["close"].dropna()

        if len(close_series) < period + 1:
            return 0.5  # Default to neutral if insufficient data

        close = close_series.values

        # FIX (2026-01-23): Handle edge case where prices are identical or nearly identical
        # This commonly happens with international stocks with sparse data (e.g., Europe 4H)
        # In such cases, return a moderate ER (0.25) instead of 0.0
        # This prevents flagging legitimate low-activity periods as broken data
        total_change = abs(close[-1] - close[-period])

        # Sum of all individual bar changes (volatility)
        daily_changes = np.abs(np.diff(close[-period - 1 :]))
        volatility = np.sum(daily_changes)

        if volatility == 0:
            return 1.0  # Perfect efficiency (no volatility means pure trend)

        er = total_change / volatility

        # FIX (2026-01-23): Handle extremely low ER values for international markets
        # These occur when there's high intrabar volatility but low directional movement
        # (common in Europe 4H, Asia 1H with sparse trading)
        # Instead of showing 0.0 (confusing), return a minimum useful value
        if er < 0.05:  # ER below 5% is essentially noise
            logger.debug(
                f"Very low ER detected: {er:.4f} for close={close[-1]:.4f}, returning 0.05 minimum"
            )
            return 0.05  # Minimum ER to indicate "choppy but not broken"

        return float(np.clip(er, 0, 1))

    # =========================================================================
    # SIGNAL EVALUATION HELPERS (BUG FIX 2026-01-19)
    # =========================================================================

    def _evaluate_signal(self, symbol: str, df: pd.DataFrame) -> dict | None:
        """
        Evaluate signal for a symbol using the UnifiedScorer strategy.

        BUG FIX (2026-01-19): This method was missing, causing AttributeError
        in _check_signal_still_valid() at line 2488.

        Args:
            symbol: Trading symbol
            df: DataFrame with OHLCV data (lowercase columns)

        Returns:
            Dict with signal data (score, direction, entry_quality, etc.) or None if invalid
        """
        try:
            signal = self.strategy.generate_signal(df, symbol)
            if signal is None:
                return None

            # Convert TradingSignal dataclass to dict for compatibility
            return {
                "score": signal.score,
                "direction": signal.direction,
                "entry_quality": signal.entry_quality,
                "confidence": signal.confidence,
                "price": signal.price,
                "stop_loss": signal.stop_loss,
                "target": signal.target,
                "risk_reward": signal.risk_reward,
            }
        except Exception as e:
            logger.warning(f"Error evaluating signal for {symbol}: {e}")
            return None

    def _generate_fresh_signal(
        self, symbol: str, save_to_store: bool = True
    ) -> dict | None:
        """
        Fetch fresh data and generate a signal for a symbol.

        BUG FIX (2026-01-19): This method was missing, causing AttributeError
        in _try_signal_aware_hold_v2() at line 2665.

        IMPROVEMENT (2026-01-20): Optionally save to signal_store for caching

        Used by signal-aware trailing V2 to check for opposing signals.

        Args:
            symbol: Trading symbol
            save_to_store: If True, save signal to SignalStore for reuse

        Returns:
            Dict with signal data (score, direction, etc.) or None if unable to generate
        """
        try:
            # Fetch fresh data
            df = self._fetch_data(symbol)
            if df is None or len(df) < MIN_TREND_BARS:
                return None

            # Generate signal using strategy
            signal_obj = self.strategy.generate_signal(df, symbol)
            if signal_obj is None:
                return None

            # Save to signal store for future reuse (if enabled)
            if save_to_store and self.signal_store:
                try:
                    # Extract components if available
                    components = getattr(signal_obj, "components", None)
                    self.signal_store.save_signal(signal_obj, components=components)
                except Exception as e:
                    logger.debug(f"Could not save signal to store: {e}")

            # Convert to dict for compatibility
            signal_dict = {
                "score": signal_obj.score,
                "direction": signal_obj.direction,
                "entry_quality": signal_obj.entry_quality,
                "confidence": signal_obj.confidence,
                "price": signal_obj.price,
                "stop_loss": signal_obj.stop_loss,
                "target": signal_obj.target,
                "risk_reward": signal_obj.risk_reward,
            }

            # FIX (2026-02-05): Validate signal before returning to reject NaN/bad data
            if not validate_signal(
                signal_dict, symbol=symbol, strict=True, log_rejections=True
            ):
                logger.warning(
                    f"[FRESH_SIGNAL_REJECT] {symbol} - Generated signal failed validation"
                )
                return None

            return signal_dict

        except Exception as e:
            logger.warning(f"Error generating fresh signal for {symbol}: {e}")
            return None

    def _get_signal_smart(
        self, symbol: str, interval: str = "5m", df: pd.DataFrame = None
    ) -> dict | None:
        """
        Get signal with intelligent caching (hybrid approach).

        IMPROVEMENT (2026-01-20): Timeframe-aware signal caching
        - For 5m/15m/1h: Always generate fresh (bars change every scan)
        - For 4h/1d: Reuse cached signal if still fresh (same bar, many scans)
        - TTL based on signal quality (EXCELLENT lasts longer)

        Why this matters:
          Crypto 4h scans every 5 min, but bars update every 4 hours
          48 scans per bar × same calculation = 98% waste!

          With caching: 1 calculation per bar (98% CPU savings)

        Args:
            symbol: Trading symbol
            interval: Timeframe interval (5m, 4h, 1d, etc.)
            df: Optional DataFrame with current price data for recalculation

        Returns:
            Dict with signal data or None
        """
        # Load signal caching config
        cache_cfg = _cfg._raw.get("signal_caching", {})
        cache_enabled = cache_cfg.get("enabled", True)  # Default enabled
        apply_to = cache_cfg.get("apply_to_intervals", ["4h", "1d"])
        ttl_by_quality = cache_cfg.get(
            "ttl_by_quality", {"EXCELLENT": 180, "GOOD": 90, "FAIR": 30, "POOR": 0}
        )
        max_ttl = cache_cfg.get("max_ttl_minutes", 240)
        log_hits = cache_cfg.get("log_cache_hits", True)
        log_misses = cache_cfg.get("log_cache_misses", True)

        # For short timeframes: always fresh (bars change every scan)
        # FIX (2026-01-23): When caching is disabled, use the passed df directly
        # instead of re-fetching with default parameters (which caused 4h symbols
        # to be fetched as 5m, producing NaN scores for European symbols)
        if not cache_enabled or interval not in apply_to:
            if log_misses and interval in apply_to:
                logger.debug(f"Signal cache disabled, generating fresh: {symbol}")
            # Use the passed df if available, otherwise fall back to fresh fetch
            if df is not None and len(df) >= MIN_TREND_BARS:
                signal_obj = self.strategy.generate_signal(df, symbol)
                if signal_obj:
                    fresh_signal = {
                        "score": signal_obj.score,
                        "direction": signal_obj.direction,
                        "entry_quality": signal_obj.entry_quality,
                        "price": signal_obj.price,
                        "stop_loss": signal_obj.stop_loss,
                        "target": signal_obj.target,
                        "risk_reward": signal_obj.risk_reward,
                        "cached": False,
                    }
                    # FIX (2026-02-05): Validate signal before returning
                    if validate_signal(
                        fresh_signal, symbol=symbol, strict=True, log_rejections=True
                    ):
                        return fresh_signal
                    else:
                        logger.warning(
                            f"[NOCACHE_SIGNAL_REJECT] {symbol} - Fresh signal failed validation"
                        )
                        return None
                return None
            return self._generate_fresh_signal(symbol)

        # For long timeframes: check cache first
        try:
            # Try to get latest cached signal from SignalStore
            if hasattr(self, "signal_store") and self.signal_store:
                cached = self.signal_store.get_latest_signal(symbol)

                if cached:
                    # Calculate age
                    from datetime import datetime

                    cached_ts = (
                        datetime.fromisoformat(cached["timestamp"])
                        if isinstance(cached["timestamp"], str)
                        else cached["timestamp"]
                    )
                    age_seconds = (datetime.now() - cached_ts).total_seconds()
                    age_minutes = age_seconds / 60

                    # Determine TTL based on quality
                    quality = cached.get("entry_quality", "UNKNOWN")
                    ttl_minutes = ttl_by_quality.get(quality, 0)

                    # Safety: never exceed max TTL
                    ttl_minutes = min(ttl_minutes, max_ttl)

                    # Check if still fresh
                    if age_minutes < ttl_minutes:
                        if log_hits:
                            logger.debug(
                                f"[SIGNAL_CACHE_HIT] {symbol} ({quality}, age={age_minutes:.1f}m, "
                                f"TTL={ttl_minutes}m) - Saved {interval} recalculation"
                            )

                        # FIX (2026-01-21): Recalculate price/stop/target dynamically using current data
                        # Cache stores stable values (score/direction/quality)
                        # Recalculate volatile values (price/stop/target) from df parameter
                        if df is not None and len(df) > 0:
                            try:
                                # FIX (2026-01-23): Handle both 'Close' and 'close' column names
                                close_col = (
                                    "Close" if "Close" in df.columns else "close"
                                )
                                current_price = df[close_col].iloc[-1]
                                # Try ATR column, then fallback to estimate
                                atr_col = (
                                    "atr"
                                    if "atr" in df.columns
                                    else ("ATR" if "ATR" in df.columns else None)
                                )
                                current_atr = (
                                    df[atr_col].iloc[-1]
                                    if atr_col
                                    else current_price * 0.02
                                )

                                # Use same multipliers as unified_scorer for consistency
                                # Normal volatility: 2.0x ATR stop, 3.0x ATR target
                                # These match NORMAL_VOL_STOP_MULT/TARGET_MULT in unified_scorer.py
                                stop_multiplier = 2.0
                                target_multiplier = 3.0

                                direction = cached.get("direction", "")
                                if "LONG" in direction:
                                    stop_loss = current_price - (
                                        stop_multiplier * current_atr
                                    )
                                    target = current_price + (
                                        target_multiplier * current_atr
                                    )
                                else:  # SHORT
                                    stop_loss = current_price + (
                                        stop_multiplier * current_atr
                                    )
                                    target = current_price - (
                                        target_multiplier * current_atr
                                    )

                                risk = abs(current_price - stop_loss)
                                reward = abs(target - current_price)
                                risk_reward = reward / risk if risk > 0 else 0

                                logger.debug(
                                    f"[CACHE_RECALC] {symbol}: price=${current_price:.2f}, "
                                    f"stop=${stop_loss:.2f}, target=${target:.2f}, RR={risk_reward:.3f}"
                                )

                                # FIX (2026-02-05): Use centralized validation instead of just NaN check
                                # Build the result signal first, then validate
                                result_signal = {
                                    "score": cached.get("score"),
                                    "direction": cached.get("direction"),
                                    "entry_quality": quality,
                                    "confidence": cached.get("confidence"),
                                    "price": current_price,
                                    "stop_loss": stop_loss,
                                    "target": target,
                                    "risk_reward": risk_reward,
                                    "cached": True,
                                    "cache_age_minutes": age_minutes,
                                }

                                # Validate the assembled signal
                                if not is_valid_signal(
                                    result_signal, log_rejections=False
                                ):
                                    logger.warning(
                                        f"[CACHE_INVALID] {symbol} - Cached signal failed validation, regenerating"
                                    )
                                    return self._generate_fresh_signal(symbol)

                                return result_signal
                            except Exception as e:
                                logger.warning(
                                    f"Error recalculating {symbol} from cache: {e}, generating fresh"
                                )
                                return self._generate_fresh_signal(symbol)
                        else:
                            # No df provided: generate fresh signal
                            logger.debug(
                                f"[CACHE_BYPASS] {symbol} - No df provided, generating fresh"
                            )
                            return self._generate_fresh_signal(symbol)
                    else:
                        if log_misses:
                            logger.debug(
                                f"[SIGNAL_CACHE_MISS] {symbol} - Stale "
                                f"(age={age_minutes:.1f}m > TTL={ttl_minutes}m)"
                            )

        except Exception as e:
            logger.warning(f"Error checking signal cache for {symbol}: {e}")

        # Cache miss or error: generate fresh
        # FIX (2026-01-23): Use the passed df if available instead of re-fetching
        # This is critical for 4h symbols (crypto/Europe) where re-fetch would use wrong interval
        if log_misses:
            logger.debug(f"[SIGNAL_CACHE_MISS] {symbol} - Generating fresh signal")

        # Try to use passed df first (it has the correct interval data)
        if df is not None and len(df) >= MIN_TREND_BARS:
            try:
                signal_obj = self.strategy.generate_signal(df, symbol)
                if signal_obj:
                    fresh_signal = {
                        "score": signal_obj.score,
                        "direction": signal_obj.direction,
                        "entry_quality": signal_obj.entry_quality,
                        "price": signal_obj.price,
                        "stop_loss": signal_obj.stop_loss,
                        "target": signal_obj.target,
                        "risk_reward": signal_obj.risk_reward,
                        "cached": False,
                    }
                    # FIX (2026-02-05): Validate signal before returning
                    if validate_signal(
                        fresh_signal, symbol=symbol, strict=True, log_rejections=True
                    ):
                        return fresh_signal
                    else:
                        logger.warning(
                            f"[SMART_SIGNAL_REJECT] {symbol} - Fresh signal from df failed validation"
                        )
                        # Fall through to _generate_fresh_signal as last resort
            except Exception as e:
                logger.warning(f"Error generating signal from df for {symbol}: {e}")

        # Last resort: re-fetch data (may use wrong interval for some symbols)
        return self._generate_fresh_signal(symbol)

    # =========================================================================
    # COMMISSION CALCULATION
    # =========================================================================

    def _calculate_commission(self, shares: float, price: float, symbol: str) -> float:
        """Calculate realistic commission including spread and slippage.

        BUG FIX: Uses config values from _cfg.get_commission_config() instead of hardcoded values.

        IMPROVEMENT (Reddit research): Non-linear slippage model.
        Reality: slippage = base + (position_size)^2 * impact_factor
        Large positions have quadratically higher slippage.
        """
        value = shares * price

        # Non-linear slippage model based on position size relative to typical retail trade
        # $2,000 is approximately median retail trade size per SEC/FINRA data
        # Larger positions have quadratically higher market impact (price movement)
        typical_trade_size = 2000.0
        size_ratio = value / typical_trade_size

        if symbol.endswith("-USD"):
            # Crypto: flat percentage (like Binance/IBKR crypto)
            crypto_cfg = _cfg.get_commission_config("crypto")
            rate_pct = crypto_cfg.rate_pct or 0.0014  # Default 0.14%
            min_usd = crypto_cfg.min_usd or 0.50
            return max(min_usd, value * rate_pct)
        elif symbol in LEVERAGED_ETFS:
            # Leveraged ETFs: IBKR rate + wider spread + non-linear slippage
            lev_cfg = _cfg.get_commission_config("leveraged_etfs")
            per_share = lev_cfg.per_share or 0.005
            min_usd = lev_cfg.min_usd or 1.0
            max_pct = lev_cfg.max_pct or 0.01
            spread_pct = lev_cfg.spread_pct or 0.0004
            base_slippage_pct = lev_cfg.slippage_pct or 0.0003

            base = max(min_usd, min(shares * per_share, value * max_pct))
            spread = value * spread_pct

            # Non-linear slippage: base + quadratic impact
            # 0.0001 (0.01%) quadratic factor - empirically calibrated for leveraged ETFs
            # At 2x typical size, adds ~0.04%; at 3x typical size, adds ~0.09%
            slippage = value * (base_slippage_pct + (size_ratio**2) * 0.0001)

            return base + spread + slippage
        else:
            # Stocks: IBKR rate ($0.005/share, min $1, max 1%) + non-linear slippage
            stock_cfg = _cfg.get_commission_config("stocks")
            per_share = stock_cfg.per_share or 0.005
            min_usd = stock_cfg.min_usd or 1.0
            max_pct = stock_cfg.max_pct or 0.01
            spread_pct = stock_cfg.spread_pct or 0.0002
            base_slippage_pct = stock_cfg.slippage_pct or 0.0002

            base = max(min_usd, min(shares * per_share, value * max_pct))
            spread = value * spread_pct

            # Non-linear slippage: base + quadratic impact
            # Larger trades relative to typical size have exponentially higher slippage
            # 0.0001 (0.01%) quadratic factor - empirically calibrated for stock market impact
            slippage = value * (base_slippage_pct + (size_ratio**2) * 0.0001)

            return base + spread + slippage

    def _calculate_dynamic_breakeven_pct(
        self, symbol: str, entry_price: float, shares: float
    ) -> float:
        """Calculate minimum profit % needed to breakeven after round-trip costs.

        Dynamic breakeven is better than fixed 0.75% because:
        - Low-volume stocks have higher spreads (need ~0.5-1%)
        - Crypto has flat fees (need ~0.28%)
        - Leveraged ETFs have wider spreads (need ~0.4-0.8%)

        Args:
            symbol: The symbol to calculate for
            entry_price: Entry price per share
            shares: Number of shares

        Returns:
            Minimum profit percentage to breakeven (e.g., 0.5 = 0.5%)
        """
        if shares <= 0 or entry_price <= 0:
            return BREAKEVEN_PCT  # Fallback to default

        position_value = shares * entry_price

        # Calculate round-trip costs (entry + exit)
        entry_cost = self._calculate_commission(shares, entry_price, symbol)
        exit_cost = self._calculate_commission(
            shares, entry_price, symbol
        )  # Approximate
        total_cost = entry_cost + exit_cost

        # FIX: Guard against division by zero (should never happen with valid input)
        if position_value <= 0:
            logger.warning(
                f"Invalid position_value {position_value} for {symbol}, using default breakeven"
            )
            return BREAKEVEN_PCT

        # Minimum profit needed to cover costs
        min_profit_pct = (total_cost / position_value) * 100

        # Add a small buffer for safety (configurable)
        buffer_mult = _cfg.exit.breakeven_buffer_multiplier
        dynamic_breakeven = min_profit_pct * buffer_mult

        # Floor at static breakeven, ceiling at configured max
        ceiling_pct = _cfg.exit.breakeven_ceiling_pct
        return max(BREAKEVEN_PCT, min(dynamic_breakeven, ceiling_pct))

    # =========================================================================
    # SYMBOL CLASSIFICATION
    # =========================================================================

    def _is_crypto(self, symbol: str) -> bool:
        return symbol.endswith("-USD")

    def _is_european(self, symbol: str) -> bool:
        # Check explicit set first
        if symbol in EUROPEAN_SYMBOLS:
            return True
        # Also check by suffix (.L = London, .MC = Madrid, .PA = Paris, .DE = Germany, .MI = Milan, .AS = Amsterdam, .SW = Swiss)
        return bool(
            any(
                symbol.endswith(ext)
                for ext in [".L", ".MC", ".PA", ".DE", ".MI", ".AS", ".SW"]
            )
        )

    def _is_asian(self, symbol: str) -> bool:
        # Check explicit set first
        if symbol in ASIAN_SYMBOLS:
            return True
        # Also check by suffix (.T = Tokyo, .HK = Hong Kong, .SI = Singapore, .NS = India, .KS = Korea)
        return bool(
            any(symbol.endswith(ext) for ext in [".T", ".HK", ".SI", ".NS", ".KS"])
        )

    def _is_emerging(self, symbol: str) -> bool:
        """Check if symbol is from emerging markets (Argentina, Chile, South Africa, Australia, etc.)."""
        # Check explicit set first
        if symbol in EMERGING_SYMBOLS:
            return True
        # Also check by suffix (.BA = Argentina, .SN = Chile, .JO = South Africa, .AX = Australia)
        return bool(any(symbol.endswith(ext) for ext in [".BA", ".SN", ".JO", ".AX"]))

    def _is_us_stock(self, symbol: str) -> bool:
        if self._is_crypto(symbol):
            return False
        if self._is_european(symbol):
            return False
        if self._is_asian(symbol):
            return False
        # FIX (2026-01-23): Exclude emerging markets from US stock classification
        return not self._is_emerging(symbol)

    def _get_timeframe(self, symbol: str) -> str:
        return self.validated_symbols.get(
            symbol, "4h" if self._is_crypto(symbol) else "5m"
        )

    def _sort_symbols_by_priority(
        self, symbols: list[str], crypto_priority: list[str]
    ) -> list[str]:
        """
        Sort symbols for scanning by market performance priority.

        Priority order (based on 2026-01-22 analysis):
        1. International (European/Asian): +$3,934, 55.8% WR - Best performer
        2. Leveraged ETFs: +$78, 100% WR - Profitable (few trades)
        3. Crypto: -$58, 74.2% WR - By tier (BTC/ETH first, memecoins last)
        4. US stocks: -$358, 23.5% WR - Worst performer (evaluated last)

        Args:
            symbols: List of symbols to sort
            crypto_priority: Priority order for crypto (from config.yaml)

        Returns:
            Sorted list with best-performing markets first
        """

        def sort_key(symbol: str) -> tuple:
            # Priority 0: International (European/Asian/Emerging) - BEST performers
            if (
                self._is_european(symbol)
                or self._is_asian(symbol)
                or self._is_emerging(symbol)
            ):
                return (0, 0, symbol)

            # Priority 1: Leveraged ETFs - Profitable
            if symbol in LEVERAGED_ETFS:
                return (1, 0, symbol)

            # Priority 2: Crypto - By tier (BTC/ETH first)
            if self._is_crypto(symbol):
                if crypto_priority:
                    try:
                        priority_idx = crypto_priority.index(symbol)
                    except ValueError:
                        priority_idx = 999  # Not in priority list, evaluate last
                else:
                    priority_idx = 0
                return (2, priority_idx, symbol)

            # Priority 3: US stocks - WORST performers (evaluated last)
            return (3, 0, symbol)

        return sorted(symbols, key=sort_key)

    # =========================================================================
    # RISK MANAGEMENT (B1, B2, B3)
    # =========================================================================

    # NOTE: _correlation_cache is now initialized in __init__ as instance variable (BUG FIX #2)

    def _get_cached_price_data(self, symbol: str) -> pd.Series | None:
        """
        Get price data from cache or fetch if expired/missing.
        PERF FIX #4: Uses HybridFetcher with rate limiting instead of raw yfinance.
        ARCH FIX #3: Thread-safe cache access with lock.
        M-MEM FIX: Cleanup expired entries to prevent memory leak.
        """
        now = time.time()

        # M-MEM FIX: Periodically clean up expired entries to prevent memory leak
        # Only clean when cache exceeds threshold (avoid overhead on every call)
        MAX_CACHE_SIZE = 100
        with self._correlation_cache_lock:
            if len(self._correlation_cache) > MAX_CACHE_SIZE:
                expired_keys = [
                    k
                    for k, (_, ts) in self._correlation_cache.items()
                    if now - ts >= self._CORRELATION_CACHE_TTL
                ]
                for k in expired_keys:
                    del self._correlation_cache[k]
                if expired_keys:
                    logger.debug(
                        f"Cleaned {len(expired_keys)} expired correlation cache entries"
                    )

        # ARCH FIX #3: Thread-safe cache read
        with self._correlation_cache_lock:
            if symbol in self._correlation_cache:
                data, timestamp = self._correlation_cache[symbol]
                if now - timestamp < self._CORRELATION_CACHE_TTL:
                    return data

        # PERF FIX #4: Use HybridFetcher instead of raw yfinance (has rate limiting)
        try:
            df = self._data_fetcher.fetch(symbol, interval="1d", period="1mo")
            if df is not None and "close" in df.columns:
                data = df["close"]
                # ARCH FIX #3: Thread-safe cache write
                with self._correlation_cache_lock:
                    self._correlation_cache[symbol] = (data, now)
                return data
            elif df is not None and "Close" in df.columns:
                # Fallback for different column naming
                data = df["Close"]
                with self._correlation_cache_lock:
                    self._correlation_cache[symbol] = (data, now)
                return data
        except (ConnectionError, TimeoutError) as e:
            logger.warning(f"Timeout fetching correlation data for {symbol}: {e}")
        except Exception as e:
            logger.warning(f"Error fetching correlation data for {symbol}: {e}")
        return None

    def _check_correlation(self, symbol: str, portfolio: Portfolio) -> tuple[bool, str]:
        """
        B1: Correlation Filter.
        Check if new symbol has high correlation with any existing position.
        Uses dynamic threshold:
        - Crypto vs Crypto: 0.90 (from config, default 0.90)
        - Other assets: 0.70 (from config)
        Returns (True, "OK") if OK to trade, (False, reason) if should skip.

        Uses cached price data with TTL to avoid blocking API calls.
        """
        if not portfolio.positions:
            return True, "OK"

        # Get correlation thresholds from config
        default_threshold = _cfg.risk.correlation_threshold_stock
        crypto_threshold = _cfg._raw.get("crypto", {}).get(
            "correlation_threshold", 0.90
        )

        try:
            # Get cached price data for the new symbol
            new_data = self._get_cached_price_data(symbol)
            if new_data is None or len(new_data) < MIN_CORRELATION_DATA_POINTS:
                return True, "OK"  # Not enough data, allow trade

            new_is_crypto = self._is_crypto(symbol)

            for existing_symbol in portfolio.positions:
                try:
                    # Get cached price data for existing position
                    existing_data = self._get_cached_price_data(existing_symbol)
                    if (
                        existing_data is None
                        or len(existing_data) < MIN_CORRELATION_DATA_POINTS
                    ):
                        continue

                    # Align and calculate correlation
                    combined = pd.concat([new_data, existing_data], axis=1).dropna()
                    if len(combined) < MIN_CORRELATION_COMBINED:
                        continue

                    corr = combined.iloc[:, 0].corr(combined.iloc[:, 1])

                    # Handle NaN correlation result
                    if pd.isna(corr):
                        logger.debug(
                            f"NaN correlation between {symbol} and {existing_symbol}"
                        )
                        continue

                    # Use dynamic threshold: higher for crypto vs crypto
                    existing_is_crypto = self._is_crypto(existing_symbol)
                    if new_is_crypto and existing_is_crypto:
                        threshold = crypto_threshold
                    else:
                        threshold = default_threshold

                    if abs(corr) > threshold:
                        logger.info(
                            f"SKIP {symbol}: High correlation ({corr:.2f}) with {existing_symbol} (threshold: {threshold})"
                        )
                        return (
                            False,
                            f"High correlation ({corr:.2f}) with {existing_symbol}",
                        )

                except Exception as e:
                    logger.debug(
                        f"Error checking correlation with {existing_symbol}: {e}"
                    )
                    continue

            return True, "OK"

        except Exception as e:
            logger.warning(f"Error checking correlation for {symbol}: {e}")
            return True, "OK"  # On error, allow trade

    def _check_cooling_period(self, portfolio: Portfolio) -> tuple[bool, str]:
        """
        B2: Cooling Period Check.
        Return (True, "OK") if OK to trade (not in cooling period).
        Return (False, reason) if portfolio is in cooling period.
        """
        if portfolio.cooling_until:
            if datetime.now() < portfolio.cooling_until:
                # Still in cooling period
                remaining = (
                    portfolio.cooling_until - datetime.now()
                ).total_seconds() / 60
                reason = f"Cooling period ({remaining:.0f}min remaining)"
                logger.info(
                    f"Portfolio {portfolio.name} in cooling period until {portfolio.cooling_until}"
                )
                return False, reason
            else:
                # Cooling period just expired - notify and clear
                logger.info(
                    f"[{portfolio.name.upper()}] Cooling period expired - can trade again"
                )
                add_cooling_expired_notification(portfolio.name)
                portfolio.cooling_until = None
                # Note: consecutive_losses stays until a win resets it
        return True, "OK"

    def _update_cooling_period(self, portfolio: Portfolio, trade: Trade) -> None:
        """
        B2 Enhanced: Smart cooling period based on trade result.

        New logic (2026-01-22):
        - Only significant losses (> min_loss_dollars) count toward cooldown
        - Breakeven trades (within breakeven_range) don't break win streak
        - Duration reduced to 30 minutes (configurable)
        - Each portfolio maintains its own independent counter

        Config keys (cooldown section):
        - consecutive_losses_threshold: Number of significant losses to trigger (default: 3)
        - min_loss_dollars: Minimum loss to count (default: -3.0, meaning < -$3)
        - cooldown_duration_minutes: Duration in minutes (default: 30)
        - breakeven_range: [min, max] range for breakeven (default: [-0.5, 0.5])
        """
        # Load config
        cooldown_cfg = _cfg._raw.get("cooldown", {})
        if not cooldown_cfg.get("enabled", True):
            # Fallback to legacy behavior if disabled
            if trade.pnl < 0:
                portfolio.consecutive_losses += 1
                if portfolio.consecutive_losses >= 3:
                    portfolio.cooling_until = datetime.now() + timedelta(hours=2)
                    logger.warning(
                        f"[{portfolio.name.upper()}] 3 consecutive losses - cooling until {portfolio.cooling_until}"
                    )
                    add_cooling_notification(
                        portfolio.name,
                        portfolio.consecutive_losses,
                        portfolio.cooling_until.isoformat(),
                    )
            else:
                if portfolio.consecutive_losses > 0:
                    logger.info(
                        f"[{portfolio.name.upper()}] Win resets consecutive losses (was {portfolio.consecutive_losses})"
                    )
                portfolio.consecutive_losses = 0
                portfolio.cooling_until = None
            return

        # Smart cooldown logic
        threshold = cooldown_cfg.get("consecutive_losses_threshold", 3)
        min_loss = cooldown_cfg.get(
            "min_loss_dollars", -3.0
        )  # Losses must be more negative than this
        duration_min = cooldown_cfg.get("cooldown_duration_minutes", 30)
        be_range = cooldown_cfg.get("breakeven_range", [-0.5, 0.5])
        exclude_be = cooldown_cfg.get("exclude_breakeven", True)

        pnl = trade.pnl

        # Check if breakeven (within range)
        is_breakeven = exclude_be and be_range[0] <= pnl <= be_range[1]

        if is_breakeven:
            # Breakeven doesn't break win streak but also doesn't count as loss
            logger.debug(
                f"[{portfolio.name.upper()}] Trade ${pnl:.2f} is breakeven - no streak change"
            )
            return

        # Check if significant loss (more negative than min_loss)
        is_significant_loss = pnl < min_loss

        if is_significant_loss:
            # Significant loss - increment counter
            portfolio.consecutive_losses += 1
            logger.info(
                f"[{portfolio.name.upper()}] Significant loss ${pnl:.2f} - consecutive: {portfolio.consecutive_losses}"
            )

            if portfolio.consecutive_losses >= threshold:
                portfolio.cooling_until = datetime.now() + timedelta(
                    minutes=duration_min
                )
                logger.warning(
                    f"[{portfolio.name.upper()}] {threshold} consecutive significant losses - cooling {duration_min}min until {portfolio.cooling_until.strftime('%H:%M')}"
                )
                add_cooling_notification(
                    portfolio.name,
                    portfolio.consecutive_losses,
                    portfolio.cooling_until.isoformat(),
                )
        elif pnl < 0:
            # Small loss (e.g., -$2) - doesn't count toward consecutive losses
            logger.debug(
                f"[{portfolio.name.upper()}] Small loss ${pnl:.2f} ignored (threshold: ${min_loss})"
            )
        else:
            # Win - reset counter
            if portfolio.consecutive_losses > 0:
                logger.info(
                    f"[{portfolio.name.upper()}] Win ${pnl:.2f} resets consecutive losses (was {portfolio.consecutive_losses})"
                )
            portfolio.consecutive_losses = 0
            portfolio.cooling_until = None

    def _get_vix_level(self) -> float:
        """
        Get current VIX level for circuit breaker checks.
        Returns VIX value (default 20.0 on error - neutral level).
        Uses threading with timeout to prevent blocking.

        PERF FIX #3: Uses cycle-level cache to avoid multiple fetches per cycle.
        HIGH-V3-NEW-1 FIX: Thread-safe access with lock.
        """
        # HIGH-V3-NEW-1 FIX: Thread-safe cache access
        with self._vix_cache_lock:
            # PERF FIX #3: Return cached value if available
            if self._cycle_vix_cache is not None:
                return self._cycle_vix_cache

            import concurrent.futures

            try:
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                    future = executor.submit(
                        yf.download, "^VIX", period="1d", progress=False
                    )
                    vix_data = future.result(timeout=THREAD_TIMEOUT)

                if vix_data is None or vix_data.empty:
                    self._cycle_vix_cache = 20.0
                    return 20.0

                # H3-V3 FIX: Verify row count before iloc access
                if len(vix_data) < 1:
                    self._cycle_vix_cache = 20.0
                    return 20.0

                if (
                    hasattr(vix_data.columns, "nlevels")
                    and vix_data.columns.nlevels > 1
                ):
                    vix = float(vix_data["Close"].iloc[-1].iloc[0])
                else:
                    vix = float(vix_data["Close"].iloc[-1])

                result = vix if not pd.isna(vix) else 20.0
                self._cycle_vix_cache = result
                return result

            except concurrent.futures.TimeoutError:
                logger.warning("Timeout fetching VIX for circuit breaker")
                # FIX (2026-01-23): Fail-close approach - use elevated VIX on error
                # This prevents trading when we can't verify market fear levels
                # 30.0 = elevated fear (triggers 50% position sizing) but not panic (35+)
                self._cycle_vix_cache = 30.0
                return 30.0
            except Exception as e:
                logger.warning(f"Error fetching VIX: {e}")
                # FIX (2026-01-23): Fail-close approach - use elevated VIX on error
                # 30.0 = elevated fear (triggers 50% position sizing) but not panic (35+)
                self._cycle_vix_cache = 30.0
                return 30.0

    def _get_vix_adjustment(self) -> float:
        """
        B3: VIX-Based Position Sizing.
        Return position size multiplier based on VIX level.
        - VIX > 30: reduce to 25%
        - VIX > 25: reduce to 50%
        - Otherwise: 100%

        Uses threading with timeout to prevent blocking.
        """
        vix = self._get_vix_level()

        vix_cfg = _cfg.vix_thresholds
        if vix > vix_cfg.high:
            logger.info(
                f"VIX={vix:.1f} > {vix_cfg.high} - Reducing position to {VIX_HIGH_POSITION_MULT*100:.0f}%"
            )
            return VIX_HIGH_POSITION_MULT
        elif vix > vix_cfg.elevated:
            logger.info(
                f"VIX={vix:.1f} > {vix_cfg.elevated} - Reducing position to {VIX_ELEVATED_POSITION_MULT*100:.0f}%"
            )
            return VIX_ELEVATED_POSITION_MULT
        return 1.0

    # =========================================================================
    # MARKET HOURS
    # =========================================================================

    def _is_us_market_open(self) -> bool:
        """
        Check if US market is open.

        Returns False (fail-close) on error to avoid trading when unsure.
        """
        try:
            import pytz

            et = pytz.timezone("US/Eastern")
            now_et = datetime.now(et)
            # weekday(): 0=Mon, 1=Tue, ..., 5=Sat, 6=Sun
            if now_et.weekday() >= 5:  # Saturday or Sunday
                return False
            time_decimal = now_et.hour + now_et.minute / 60
            # US market hours: 9:30 AM (9.5) to 4:00 PM (16.0) Eastern Time
            return 9.5 <= time_decimal <= 16.0
        except ImportError:
            logger.warning("pytz not installed - cannot check market hours")
            return False  # Fail-close: don't trade if we can't verify
        except Exception as e:
            logger.error(f"Error checking market hours: {e}")
            return False  # Fail-close: don't trade if we can't verify

    def _should_close_us_positions(self) -> bool:
        """
        Check if we should close stock positions (multi-market aware).

        With overnight holding enabled (2026-01-31):
        - Mon-Thu: Don't close any market (overnight holding)
        - Friday: Close each market at its configured time
        - Weekend: Close any leftover positions

        With overnight holding disabled (legacy):
        - Close in the 3:50-4:00 PM ET window (US only)

        Returns False on error (safe default - don't force close).
        """
        try:
            import pytz

            et = pytz.timezone("US/Eastern")
            now_et = datetime.now(et)

            # Check if overnight holding is enabled
            oh_cfg = _cfg._raw.get("overnight_holding", {})
            if oh_cfg.get("enabled", False):
                # New overnight holding logic (multi-market)
                weekday = now_et.weekday()  # 0=Mon, 4=Fri, 5=Sat, 6=Sun

                # Mon-Thu: Don't close any market (overnight holding)
                if weekday < 4:
                    return False

                # Friday: Use calendar's market-aware is_friday_close_window()
                # This function will be called per-position in _close_us_positions()
                # Here we just check if it's Friday anywhere
                if weekday == 4:
                    # Check if US market is in close window as a proxy
                    # Individual position closing is handled by _close_stock_positions()
                    friday_times = oh_cfg.get("stocks", {}).get(
                        "friday_close_times", {}
                    )
                    us_close_time = friday_times.get("US", "15:30")
                    try:
                        close_hour, close_min = map(int, us_close_time.split(":"))
                    except (ValueError, AttributeError):
                        close_hour, close_min = 15, 30

                    current_minutes = now_et.hour * 60 + now_et.minute
                    close_minutes = close_hour * 60 + close_min
                    return current_minutes >= close_minutes

                # Weekend: close any leftover positions
                return True

            # Legacy behavior: close in 3:50-4:00 PM ET window
            time_decimal = now_et.hour + now_et.minute / 60
            return 15.833 <= time_decimal <= 16.0

        except ImportError:
            logger.warning("pytz not installed - cannot check closing time")
            return False
        except Exception as e:
            logger.error(f"Error checking closing time: {e}")
            return False

    def _should_close_position_friday(self, symbol: str) -> tuple[bool, str]:
        """
        Check if a specific position should close on Friday (multi-market aware).

        Uses TradingCalendar.is_friday_close_window() which respects each
        market's timezone and configured close time.

        Returns:
            (should_close, reason)
        """
        oh_cfg = _cfg._raw.get("overnight_holding", {})
        if not oh_cfg.get("enabled", False):
            # Legacy: handled by _should_close_us_positions
            return False, ""

        # Use calendar's market-aware check
        return self.calendar.is_friday_close_window(symbol, config=oh_cfg)

    def _get_max_crypto_positions(self) -> int:
        """
        Get dynamic max crypto positions based on day of week.

        Returns:
            Weekdays (Mon-Fri): max_crypto (default 2)
            Weekends (Sat-Sun): max_crypto_weekend (default 5)

        2026-01-22: Added to allow more crypto positions on weekends
        when stock markets are closed.
        """
        weekday = datetime.now().weekday()  # 0=Mon, 1=Tue, ..., 5=Sat, 6=Sun

        if weekday >= 5:  # Saturday or Sunday
            # Weekend: allow more crypto positions
            return getattr(_cfg.positions, "max_crypto_weekend", MAX_CRYPTO_POSITIONS)
        else:
            # Weekday: normal limit
            return MAX_CRYPTO_POSITIONS

    # =========================================================================
    # ENTRY CRITERIA
    # =========================================================================

    def _check_base_entry_criteria(
        self, signal: dict, portfolio: Portfolio
    ) -> tuple[bool, str]:
        """
        Common entry checks for ALL portfolios:
        - Circuit breakers (unified risk protection)
        - Cooling period (B2)
        - No existing position
        - Cooldown check
        - Position limits (total, crypto, stock)
        - EOD check (no entries near market close)
        - Correlation filter (B1)
        - Cash availability check
        """
        symbol = signal["symbol"]

        # Circuit breakers check (unified: daily/weekly loss, drawdown, VIX, heat)
        can_trade, reason = self._check_circuit_breakers(portfolio)
        if not can_trade:
            return False, reason

        # B2: Cooling period check (after 3 consecutive losses)
        can_trade, reason = self._check_cooling_period(portfolio)
        if not can_trade:
            return False, reason

        # B4: Daily loss limit check
        can_trade, reason = self._check_daily_loss_limit(portfolio)
        if not can_trade:
            return False, reason

        # EOD check - don't enter if market is about to close (avoid overnight positions)
        should_close_eod, eod_reason = self.calendar.should_close_for_eod(
            symbol, minutes_before_close=30
        )
        if should_close_eod:
            return False, f"EOD: {eod_reason}"

        # Risk:Reward filter - use relaxed thresholds for crypto
        risk_reward = signal.get("risk_reward", 0)
        is_crypto = self._is_crypto(symbol)
        min_rr = CRYPTO_MIN_RR if is_crypto else MIN_RISK_REWARD
        if risk_reward > 0 and risk_reward < min_rr:
            return False, f"Poor R:R ({risk_reward:.2f} < {min_rr})"

        # Efficiency Ratio filter (Perry Kaufman: skip choppy markets) - relaxed for crypto
        efficiency_ratio = signal.get("efficiency_ratio", 0.5)
        min_er = CRYPTO_MIN_EFFICIENCY_RATIO if is_crypto else MIN_EFFICIENCY_RATIO
        if efficiency_ratio < min_er:
            return False, f"Choppy market (ER={efficiency_ratio:.2f} < {min_er})"

        # Already have position
        if symbol in portfolio.positions:
            return False, "Already have position"

        # Cooldown check
        if symbol in portfolio.recently_closed:
            cooldown_end = portfolio.recently_closed[symbol] + timedelta(
                minutes=REOPEN_COOLDOWN_MINUTES
            )
            if datetime.now() < cooldown_end:
                return False, "Cooldown active"

        # Position limits (European symbols get +1 slot as priority)
        max_pos = MAX_POSITIONS + 1 if self._is_european(symbol) else MAX_POSITIONS
        if len(portfolio.positions) >= max_pos:
            return False, "Max positions reached"

        counts = portfolio.count_by_type()

        # Crypto limit (dynamic based on day of week)
        max_crypto = self._get_max_crypto_positions()
        if self._is_crypto(symbol) and counts["crypto"] >= max_crypto:
            return False, "Max crypto positions"

        # US stocks limit (2026-01-22: strict limit due to 23.5% WR)
        if self._is_us_stock(symbol) and counts["us_stock"] >= MAX_US_STOCK_POSITIONS:
            return False, f"Max US stock positions ({MAX_US_STOCK_POSITIONS})"

        # International limit (European/Asian/Emerging - best performers)
        if (
            self._is_european(symbol)
            or self._is_asian(symbol)
            or self._is_emerging(symbol)
        ) and counts["international"] >= MAX_INTERNATIONAL_POSITIONS:
            return False, f"Max international positions ({MAX_INTERNATIONAL_POSITIONS})"

        # Total stock limit (legacy, for overall balance)
        if (
            not self._is_crypto(symbol)
            and symbol not in LEVERAGED_ETFS
            and counts["stock"] >= MAX_STOCK_POSITIONS
        ):
            return False, "Max total stock positions"

        # B1: Correlation filter (check correlation with existing positions)
        can_trade, reason = self._check_correlation(symbol, portfolio)
        if not can_trade:
            return False, reason

        # Cash check - only reject if we can't afford even 1 share (adjustment in _enter_position)
        entry_price = signal.get("entry_price", 0)
        shares = signal.get("shares", 0)
        if entry_price > 0 and shares > 0:
            # Only reject if we can't afford even 1 share (crypto: 0.01)
            # 0.01 minimum for crypto allows $1 positions at $100/coin (fractional trading)
            is_crypto = self._is_crypto(symbol)
            min_shares = 0.01 if is_crypto else 1
            min_cost = (min_shares * entry_price) + self._calculate_commission(
                min_shares, entry_price, symbol
            )
            if min_cost > portfolio.cash:
                return (
                    False,
                    f"Insufficient cash for even 1 share (${portfolio.cash:.0f}/${min_cost:.0f})",
                )

        return True, "OK"

    # REMOVED (2026-01-22): _can_enter_aggressive method - portfolio eliminated

    def _can_enter_conservative(
        self, signal: dict, portfolio: Portfolio
    ) -> tuple[bool, str]:
        """CONSERVATIVE: EXCELLENT/GOOD, score > 40, regime + calendar + sector filters."""
        # Base checks (position limits, cooldown)
        can_enter, reason = self._check_base_entry_criteria(signal, portfolio)
        if not can_enter:
            return False, reason

        symbol = signal["symbol"]

        # Quality: EXCELLENT or GOOD
        if signal.get("entry_quality") not in ["EXCELLENT", "GOOD"]:
            return False, "Not EXCELLENT/GOOD quality"

        # Score threshold
        if abs(signal.get("score", 0)) < CONSERVATIVE_MIN_SCORE:
            return False, f"Score below {CONSERVATIVE_MIN_SCORE}"

        # Guard: NEUTRAL signals (score=0) should not trade
        score = signal.get("score", 0)
        if score == 0:
            return False, "NEUTRAL signal (score=0)"
        direction = "long" if score > 0 else "short"

        # Regime filter for leveraged ETFs
        trend = self.current_regime
        if symbol in INVERSE_ETFS:
            if trend == "BULL" and direction == "long":
                return False, "Inverse ETF blocked in BULL"
        elif symbol in BULL_ETFS and trend != "BULL" and direction == "long":
            return False, f"Bull ETF blocked in {trend}"

        # Sector regime filter
        can_trade, _, sector_reason = self.sector_regime.should_trade_with_sector(
            symbol, direction
        )
        if not can_trade:
            return False, f"Sector: {sector_reason}"

        # Calendar filter (stocks only)
        if not self._is_crypto(symbol):
            window = self.calendar.is_safe_to_trade(symbol)
            if not window.can_trade:
                return False, f"Calendar: {window.reason}"

        # Sector concentration limits
        sector = SECTOR_MAP.get(symbol)
        if sector:
            sector_counts = portfolio.get_sector_counts()
            if sector_counts.get(sector, 0) >= MAX_PER_SECTOR:
                return False, f"Max {sector} positions"

        # Quantum stocks excluded from CONSERVATIVE (backtest shows 49% WR with quantum vs 64% without)
        if symbol in QUANTUM_SYMBOLS:
            return False, "Quantum excluded from CON"

        # Leveraged ETF limit
        if symbol in LEVERAGED_ETFS:
            lev_count = sum(1 for s in portfolio.positions if s in LEVERAGED_ETFS)
            if lev_count >= MAX_LEVERAGED_ETFS:
                return False, "Max leveraged ETF positions"

        return True, "OK"

    def _can_enter_hybrid(
        self, signal: dict, portfolio: Portfolio, df: pd.DataFrame | None = None
    ) -> tuple[bool, str]:
        """
        HYBRID: CARVER rules for stocks, SMART rules for crypto.

        For STOCKS (symbols NOT ending in -USD):
        - Use CARVER criteria (quality + regime + calendar + sector filters)
        - ATR-based position sizing applied in _enter_position

        For CRYPTO (symbols ending in -USD):
        - Use SMART criteria (quality + momentum + volume filters)
        - Partial exit at +1.5% (A1) and time-based exit after 48h (A4)
        """
        # Base checks (position limits, cooldown)
        can_enter, reason = self._check_base_entry_criteria(signal, portfolio)
        if not can_enter:
            return False, reason

        symbol = signal["symbol"]
        is_crypto = symbol.endswith("-USD")

        # Quality: EXCELLENT or GOOD for both crypto and stocks
        if signal.get("entry_quality") not in ["EXCELLENT", "GOOD"]:
            return False, "HYBRID: Not EXCELLENT/GOOD quality"

        # Score threshold
        if abs(signal.get("score", 0)) < HYBRID_MIN_SCORE:
            return False, f"HYBRID: Score below {HYBRID_MIN_SCORE}"

        # Guard: NEUTRAL signals (score=0) should not trade
        score = signal.get("score", 0)
        if score == 0:
            return False, "HYBRID: NEUTRAL signal (score=0)"
        direction = "long" if score > 0 else "short"

        if is_crypto:
            # ===== SMART CRITERIA FOR CRYPTO =====

            # Sector regime filter
            can_trade, _, sector_reason = self.sector_regime.should_trade_with_sector(
                symbol, direction
            )
            if not can_trade:
                return False, f"HYBRID: Sector: {sector_reason}"

            # A2: Momentum confirmation - use CRYPTO_MOMENTUM_BARS for crypto (relaxed: 1 bar vs 2)
            if df is not None and len(df) >= CRYPTO_MOMENTUM_BARS + 1:
                closes = df["close"].iloc[-(CRYPTO_MOMENTUM_BARS + 1) :].values

                if direction == "long":
                    momentum_ok = all(
                        closes[i] > closes[i - 1] for i in range(1, len(closes))
                    )
                else:
                    momentum_ok = all(
                        closes[i] < closes[i - 1] for i in range(1, len(closes))
                    )

                if not momentum_ok:
                    return (
                        False,
                        f"HYBRID: No {CRYPTO_MOMENTUM_BARS}-bar momentum (crypto)",
                    )

            # A3: Volume filter - use CRYPTO_VOLUME_MULTIPLIER for crypto (relaxed: 0.8x vs 1.3x)
            if df is not None and len(df) >= 21:
                avg_volume = df["volume"].iloc[-VOLUME_AVG_BARS:-1].mean()
                current_volume = df["volume"].iloc[-1]
                volume_ratio = current_volume / avg_volume if avg_volume > 0 else 0

                if volume_ratio < CRYPTO_VOLUME_MULTIPLIER:
                    return (
                        False,
                        f"HYBRID: Low volume ({volume_ratio:.1f}x < {CRYPTO_VOLUME_MULTIPLIER}x)",
                    )

                # Store volume ratio for position tracking
                signal["volume_ratio"] = volume_ratio

        else:
            # ===== CARVER CRITERIA FOR STOCKS =====

            # Regime filter for leveraged ETFs
            trend = self.current_regime
            if symbol in INVERSE_ETFS and trend == "BULL" and direction == "long":
                return False, "HYBRID: Inverse ETF blocked in BULL"
            elif symbol in BULL_ETFS and trend != "BULL" and direction == "long":
                return False, f"HYBRID: Bull ETF blocked in {trend}"

            # Sector regime filter
            can_trade, _, sector_reason = self.sector_regime.should_trade_with_sector(
                symbol, direction
            )
            if not can_trade:
                return False, f"HYBRID: Sector: {sector_reason}"

            # Calendar filter (stocks only)
            window = self.calendar.is_safe_to_trade(symbol)
            if not window.can_trade:
                return False, f"HYBRID: Calendar: {window.reason}"

            # Sector concentration limits
            sector = SECTOR_MAP.get(symbol)
            if sector:
                sector_counts = portfolio.get_sector_counts()
                if sector_counts.get(sector, 0) >= MAX_PER_SECTOR:
                    return False, f"HYBRID: Max {sector} positions"

            # Quantum stocks excluded
            if symbol in QUANTUM_SYMBOLS:
                return False, "HYBRID: Quantum excluded"

            # Leveraged ETF limit
            if symbol in LEVERAGED_ETFS:
                lev_count = sum(1 for s in portfolio.positions if s in LEVERAGED_ETFS)
                if lev_count >= MAX_LEVERAGED_ETFS:
                    return False, "HYBRID: Max leveraged ETF positions"

        return True, "OK"

    def _can_enter_smart(
        self, signal: dict, portfolio: Portfolio, df: pd.DataFrame | None = None
    ) -> tuple[bool, str]:
        """
        SMART: CONSERVATIVE base + A2 momentum + A3 volume filters.

        CONSERVATIVE filters (defensive):
        - Regime filter for leveraged ETFs
        - Sector regime filter
        - Calendar filter (stocks only)
        - Sector concentration limits
        - Quantum stocks exclusion
        - Leveraged ETF limits

        SMART additions (A1-A5):
        - A2: Momentum confirmation (3 consecutive bars in same direction)
        - A3: Volume filter (current volume > 1.5x 20-bar average)
        - A5: Dynamic position sizing (applied in _enter_position)
        - A1: Partial profit taking (applied in position management)
        - A4: Time-based exit (applied in exit logic)
        """
        # Base checks (position limits, cooldown)
        can_enter, reason = self._check_base_entry_criteria(signal, portfolio)
        if not can_enter:
            return False, reason

        symbol = signal["symbol"]

        # Quality: EXCELLENT or GOOD (same as conservative)
        if signal.get("entry_quality") not in ["EXCELLENT", "GOOD"]:
            return False, "Not EXCELLENT/GOOD quality"

        # Score threshold (same as conservative)
        if abs(signal.get("score", 0)) < SMART_MIN_SCORE:
            return False, f"Score below {SMART_MIN_SCORE}"

        # Guard: NEUTRAL signals (score=0) should not trade
        score = signal.get("score", 0)
        if score == 0:
            return False, "SMART: NEUTRAL signal (score=0)"
        direction = "long" if score > 0 else "short"

        # ===== CONSERVATIVE FILTERS (Defensive) =====

        # Regime filter for leveraged ETFs
        trend = self.current_regime
        if symbol in INVERSE_ETFS:
            if trend == "BULL" and direction == "long":
                return False, "Inverse ETF blocked in BULL"
        elif symbol in BULL_ETFS and trend != "BULL" and direction == "long":
            return False, f"Bull ETF blocked in {trend}"

        # Sector regime filter
        can_trade, _, sector_reason = self.sector_regime.should_trade_with_sector(
            symbol, direction
        )
        if not can_trade:
            return False, f"Sector: {sector_reason}"

        # Calendar filter (stocks only)
        if not self._is_crypto(symbol):
            window = self.calendar.is_safe_to_trade(symbol)
            if not window.can_trade:
                return False, f"Calendar: {window.reason}"

        # Sector concentration limits
        sector = SECTOR_MAP.get(symbol)
        if sector:
            sector_counts = portfolio.get_sector_counts()
            if sector_counts.get(sector, 0) >= MAX_PER_SECTOR:
                return False, f"Max {sector} positions"

        # Quantum stocks excluded (backtest shows 49% WR with quantum vs 64% without)
        if symbol in QUANTUM_SYMBOLS:
            return False, "Quantum excluded from SMART"

        # Leveraged ETF limit
        if symbol in LEVERAGED_ETFS:
            lev_count = sum(1 for s in portfolio.positions if s in LEVERAGED_ETFS)
            if lev_count >= MAX_LEVERAGED_ETFS:
                return False, "Max leveraged ETF positions"

        # ===== SMART ADDITIONS (A2, A3) =====
        # Use crypto-specific relaxed filters for crypto symbols
        is_crypto = self._is_crypto(symbol)
        momentum_bars = CRYPTO_MOMENTUM_BARS if is_crypto else SMART_MOMENTUM_BARS
        volume_mult = CRYPTO_VOLUME_MULTIPLIER if is_crypto else SMART_VOLUME_MULTIPLIER

        # A2: Momentum confirmation - need DataFrame
        if df is not None and len(df) >= momentum_bars + 1:
            # Use pre-computed direction (already validated for score=0)
            direction = "long" if score > 0 else "short"
            closes = df["close"].iloc[-(momentum_bars + 1) :].values

            if direction == "long":
                # All bars should close higher than previous
                momentum_ok = all(
                    closes[i] > closes[i - 1] for i in range(1, len(closes))
                )
            else:
                # All bars should close lower than previous
                momentum_ok = all(
                    closes[i] < closes[i - 1] for i in range(1, len(closes))
                )

            if not momentum_ok:
                return False, f"No {momentum_bars}-bar momentum"

        # A3: Volume filter - need DataFrame
        if df is not None and len(df) >= 21:
            avg_volume = df["volume"].iloc[-VOLUME_AVG_BARS:-1].mean()
            current_volume = df["volume"].iloc[-1]
            volume_ratio = current_volume / avg_volume if avg_volume > 0 else 0

            if volume_ratio < volume_mult:
                return False, f"Low volume ({volume_ratio:.1f}x < {volume_mult}x)"

            # Store volume ratio for position tracking
            signal["volume_ratio"] = volume_ratio

        return True, "OK"

    def _calculate_smart_position_size(self, signal: dict, base_size: float) -> float:
        """
        A5: Dynamic position sizing based on signal score.
        Higher scores get larger positions. Thresholds from config.yaml.
        - Score >= SMART_SCORE_EXCELLENT: 100% of base size
        - Score >= SMART_SCORE_GOOD: 75% of base size
        - Score >= SMART_SCORE_FAIR: 50% of base size
        - Score < SMART_SCORE_FAIR: 25% of base size
        """
        score = abs(signal.get("score", 0))

        if score >= SMART_SCORE_EXCELLENT:
            multiplier = 1.0
        elif score >= SMART_SCORE_GOOD:
            multiplier = 0.75
        elif score >= SMART_SCORE_FAIR:
            multiplier = 0.5
        else:
            multiplier = 0.25

        return base_size * multiplier

    def _can_enter_carver(
        self, signal: dict, portfolio: Portfolio, df: pd.DataFrame | None = None
    ) -> tuple[bool, str]:
        """
        CARVER: Advanced volatility-targeted sizing with Kelly and transition states.

        Entry criteria same as CONSERVATIVE, but position sizing uses:
        - ATR-based volatility targeting (Carver)
        - Half-Kelly criterion based on trade history
        - Transition state multipliers (reduce size in BULL_LATE, etc.)
        """
        # Base checks (position limits, cooldown)
        can_enter, reason = self._check_base_entry_criteria(signal, portfolio)
        if not can_enter:
            return False, reason

        symbol = signal["symbol"]

        # Quality: EXCELLENT or GOOD (same as conservative)
        if signal.get("entry_quality") not in ["EXCELLENT", "GOOD"]:
            return False, "Not EXCELLENT/GOOD quality"

        # Score threshold
        if abs(signal.get("score", 0)) < CARVER_MIN_SCORE:
            return False, f"Score below {CARVER_MIN_SCORE}"

        # Guard: NEUTRAL signals (score=0) should not trade
        score = signal.get("score", 0)
        if score == 0:
            return False, "CARVER: NEUTRAL signal (score=0)"
        direction = "long" if score > 0 else "short"

        # ===== CONSERVATIVE FILTERS (Defensive) =====

        # Regime filter for leveraged ETFs
        trend = self.current_regime
        if symbol in INVERSE_ETFS:
            if trend == "BULL" and direction == "long":
                return False, "Inverse ETF blocked in BULL"
        elif symbol in BULL_ETFS and trend != "BULL" and direction == "long":
            return False, f"Bull ETF blocked in {trend}"

        # Sector regime filter
        can_trade, _, sector_reason = self.sector_regime.should_trade_with_sector(
            symbol, direction
        )
        if not can_trade:
            return False, f"Sector: {sector_reason}"

        # Calendar filter (stocks only)
        if not self._is_crypto(symbol):
            window = self.calendar.is_safe_to_trade(symbol)
            if not window.can_trade:
                return False, f"Calendar: {window.reason}"

        # Sector concentration limits
        sector = SECTOR_MAP.get(symbol)
        if sector:
            sector_counts = portfolio.get_sector_counts()
            if sector_counts.get(sector, 0) >= MAX_PER_SECTOR:
                return False, f"Max {sector} positions"

        # Quantum stocks excluded
        if symbol in QUANTUM_SYMBOLS:
            return False, "Quantum excluded from CARVER"

        # Leveraged ETF limit
        if symbol in LEVERAGED_ETFS:
            lev_count = sum(1 for s in portfolio.positions if s in LEVERAGED_ETFS)
            if lev_count >= MAX_LEVERAGED_ETFS:
                return False, "Max leveraged ETF positions"

        return True, "OK"

    # REMOVED (2026-01-22): _can_enter_reddit method - portfolio eliminated
    # RedditStrategy code preserved in src/strategies/reddit_strategy.py for future reference

    def _get_dynamic_rr_threshold(self, signal: dict, is_crypto: bool) -> float:
        """
        Calculate dynamic R:R threshold based on volatility regime.

        2026-01-30: Static R:R=3.0 for crypto was filtering 100% of signals.
        Market conditions changed - signals now have R:R ~1.2-1.7.
        Dynamic R:R adapts to current volatility.

        Args:
            signal: Signal dict with volatility_regime
            is_crypto: True if crypto asset

        Returns:
            Dynamic R:R threshold based on volatility
        """
        # Get volatility regime from signal (HIGH/NORMAL/LOW)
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
            vix = self.vix_store.get_vix() if hasattr(self, "vix_store") else 20.0

            if vix > 25 or vol_regime == "HIGH":
                return MAX_STOCK_RR_HIGH  # 2.5 - elevated volatility
            elif vix < 15 or vol_regime == "LOW":
                return MAX_STOCK_RR_LOW  # 1.5 - complacent market
            else:
                return MAX_STOCK_RR_NORMAL  # 2.0 - normal conditions

    def _can_enter_max(
        self, signal: dict, portfolio: Portfolio, df: pd.DataFrame | None = None
    ) -> tuple[bool, str]:
        """
        MAX: CPCV-optimized portfolio with differentiated crypto vs stock parameters.

        Entry criteria:
        - Crypto: min_score=45, dynamic R:R based on volatility (1.2-2.0)
        - Stock: min_score=50, dynamic R:R based on VIX (1.5-2.5), sector regime required

        2026-01-30: R:R is now DYNAMIC based on volatility regime.
        Static R:R=3.0 was filtering 100% of crypto signals.

        Uses CARVER-style ATR sizing with Kelly criterion.
        Exit handling: Differentiated trailing stops, breakeven, partial exits, time exits.
        """
        # Base checks (position limits, cooldown)
        can_enter, reason = self._check_base_entry_criteria(signal, portfolio)
        if not can_enter:
            return False, reason

        symbol = signal["symbol"]
        is_crypto = self._is_crypto(symbol)

        # Quality: EXCELLENT or GOOD (same as other portfolios)
        if signal.get("entry_quality") not in ["EXCELLENT", "GOOD"]:
            return False, "Not EXCELLENT/GOOD quality"

        # Guard: NEUTRAL signals (score=0) should not trade
        score = signal.get("score", 0)
        if score == 0:
            return False, "MAX: NEUTRAL signal (score=0)"
        direction = "long" if score > 0 else "short"

        # Differentiated score threshold
        min_score = MAX_CRYPTO_MIN_SCORE if is_crypto else MAX_STOCK_MIN_SCORE

        # Score threshold (differentiated)
        if abs(score) < min_score:
            asset_type = "crypto" if is_crypto else "stock"
            return False, f"MAX {asset_type}: Score {abs(score):.0f} < {min_score}"

        # Dynamic R:R threshold based on volatility (2026-01-30)
        min_rr = self._get_dynamic_rr_threshold(signal, is_crypto)
        vol_regime = signal.get("volatility_regime", "NORMAL")

        # R:R threshold (dynamic) - use signal's R:R if available
        signal_rr = signal.get("risk_reward", 0)
        if signal_rr > 0 and signal_rr < min_rr:
            asset_type = "crypto" if is_crypto else "stock"
            return (
                False,
                f"MAX {asset_type}: R:R {signal_rr:.1f} < {min_rr:.1f} (vol={vol_regime})",
            )

        # STOCK-SPECIFIC FILTERS
        if not is_crypto:
            # Regime filter for leveraged ETFs
            trend = self.current_regime
            if symbol in INVERSE_ETFS and trend == "BULL" and direction == "long":
                return False, "MAX: Inverse ETF blocked in BULL"
            elif symbol in BULL_ETFS and trend != "BULL" and direction == "long":
                return False, f"MAX: Bull ETF blocked in {trend}"

            # Sector regime filter (required for stocks)
            can_trade, _, sector_reason = self.sector_regime.should_trade_with_sector(
                symbol, direction
            )
            if not can_trade:
                return False, f"MAX Sector: {sector_reason}"

            # Calendar filter (stocks only)
            window = self.calendar.is_safe_to_trade(symbol)
            if not window.can_trade:
                return False, f"MAX Calendar: {window.reason}"

            # Sector concentration limits
            sector = SECTOR_MAP.get(symbol)
            if sector:
                sector_counts = portfolio.get_sector_counts()
                if sector_counts.get(sector, 0) >= MAX_PER_SECTOR:
                    return False, f"MAX: Max {sector} positions"

            # Quantum stocks excluded
            if symbol in QUANTUM_SYMBOLS:
                return False, "MAX: Quantum stock excluded"

            # Leveraged ETF limit
            if symbol in LEVERAGED_ETFS:
                counts = portfolio.count_by_type()
                lev_count = counts.get("leveraged", 0)
                if lev_count >= MAX_LEVERAGED_ETFS:
                    return False, "MAX: Max leveraged ETF positions"

        return True, "OK"

    def _check_signal_still_valid(
        self, symbol: str, position: Position, portfolio_name: str
    ) -> tuple[bool, str, float | None]:
        """
        Check if the current signal still supports holding the position.

        Used by signal-aware trailing stops to decide whether to reset the trailing
        stop instead of exiting. Only called when trailing stop is hit.

        Returns:
            (is_valid, reason, new_score): Tuple with:
                - is_valid: True if signal still supports position direction
                - reason: Description of why valid/invalid
                - new_score: Current signal score (for logging)
        """
        try:
            # Fetch fresh data
            df = self._fetch_data(symbol)
            if df is None or len(df) < 20:
                return False, "Unable to fetch fresh data", None

            # Evaluate current signal
            signal = self._evaluate_signal(symbol, df)
            if not signal:
                return False, "Unable to evaluate signal", None

            score = signal.get("score", 0)
            quality = signal.get("entry_quality", "POOR")

            # Check direction alignment
            if position.direction == "long":
                if score <= 0:
                    return False, f"Signal no longer bullish (score={score})", score
            else:  # short
                if score >= 0:
                    return False, f"Signal no longer bearish (score={score})", score

            # Check minimum score requirement
            abs_score = abs(score)
            if abs_score < SIGNAL_AWARE_MIN_SCORE:
                return (
                    False,
                    f"Score too weak ({abs_score} < {SIGNAL_AWARE_MIN_SCORE})",
                    score,
                )

            # Check quality - at least FAIR for reset
            if quality in ["POOR", "UNKNOWN"]:
                return False, f"Quality too low ({quality})", score

            # Portfolio-specific validation (simplified - just check direction and score)
            # We don't need full entry criteria since we're already in the position
            # and just validating that the signal still supports holding

            return True, f"Signal valid (score={score}, quality={quality})", score

        except Exception as e:
            logger.warning(f"Error checking signal validity for {symbol}: {e}")
            return False, f"Error: {e}", None

    def _try_signal_aware_reset(
        self, portfolio: Portfolio, symbol: str, position: Position, exit_reason: str
    ) -> bool:
        """
        Attempt to reset trailing stop instead of exiting if signal still valid.

        Signal-aware trailing stops: When trailing stop is hit, check if the signal
        still supports the position direction. If yes, reset the trailing stop back
        to the initial stop loss level instead of exiting.

        Returns:
            True if trailing stop was reset (don't exit)
            False if should proceed with exit
        """
        # Only apply to TRAILING_STOP exits
        if exit_reason != "TRAILING_STOP":
            return False

        # Only for configured portfolios (HYBRID, SMART, CARVER)
        portfolio_lower = portfolio.name.lower()
        if portfolio_lower not in SIGNAL_AWARE_PORTFOLIOS:
            return False

        # Feature must be enabled
        if not SIGNAL_AWARE_TRAILING_ENABLED:
            return False

        # Check max resets
        if position.trailing_resets >= SIGNAL_AWARE_MAX_RESETS:
            logger.info(
                f"[{portfolio.name.upper()}] {symbol}: Max trailing resets reached ({position.trailing_resets}/{SIGNAL_AWARE_MAX_RESETS})"
            )
            return False

        # Check cooldown
        now = datetime.now()
        if position.last_reset_time is not None:
            cooldown_delta = timedelta(minutes=SIGNAL_AWARE_COOLDOWN_MINUTES)
            if now - position.last_reset_time < cooldown_delta:
                minutes_since = (now - position.last_reset_time).total_seconds() / 60
                logger.debug(
                    f"[{portfolio.name.upper()}] {symbol}: Reset cooldown active ({minutes_since:.1f}/{SIGNAL_AWARE_COOLDOWN_MINUTES} min)"
                )
                return False

        # Check if signal still supports the position
        signal_valid, reason, new_score = self._check_signal_still_valid(
            symbol, position, portfolio.name
        )

        if not signal_valid:
            logger.info(
                f"[{portfolio.name.upper()}] {symbol}: Signal no longer valid - {reason}"
            )
            return False

        # Signal is valid - RESET the trailing stop!
        old_stop = position.trailing_stop
        position.trailing_stop = position.stop_loss  # Reset to initial stop
        position.at_breakeven = False  # Allow breakeven logic to re-trigger
        position.trailing_resets += 1
        position.last_reset_time = now

        # Log the reset
        tag = self._get_portfolio_tag(portfolio)
        logger.info(
            f"[{tag}] TRAILING RESET {symbol}: Signal still valid "
            f"(score={new_score}). Stop reset ${old_stop:.2f} → ${position.stop_loss:.2f} "
            f"[{position.trailing_resets}/{SIGNAL_AWARE_MAX_RESETS}]"
        )

        # Log decision
        self._log_decision(
            "TRAILING_RESET",
            tag,
            symbol,
            reason=reason,
            old_stop=old_stop,
            new_stop=position.stop_loss,
            score=new_score,
            resets_count=position.trailing_resets,
            max_resets=SIGNAL_AWARE_MAX_RESETS,
        )

        # Save state immediately after reset
        self.save_state()

        # Send Telegram notification for trailing reset
        try:
            self.telegram.send(
                f"🔄 <b>TRAILING RESET</b>\n"
                f"<code>{symbol}</code> [{tag}]\n"
                f"Signal still valid (score={new_score})\n"
                f"Stop reset: ${old_stop:.2f} → ${position.stop_loss:.2f}\n"
                f"Resets: {position.trailing_resets}/{SIGNAL_AWARE_MAX_RESETS}"
            )
        except Exception as e:
            logger.warning(f"Failed to send trailing reset notification: {e}")

        return True  # Signal to NOT exit

    def _try_signal_aware_hold_v2(
        self, portfolio: Portfolio, symbol: str, position: Position, exit_reason: str
    ) -> bool:
        """
        Signal-Aware V2: Hold position unless there's a clear OPPOSING signal.

        Inverse logic from V1: Instead of resetting when signal supports,
        we simply DON'T EXIT unless there's a confirmed reversal signal.

        This is more defensive: "no clear signal = keep holding"

        Returns:
            True if should HOLD (don't exit)
            False if should proceed with exit
        """
        # Only apply to TRAILING_STOP exits
        if exit_reason != "TRAILING_STOP":
            return False

        # Only for configured portfolios (HYBRID, SMART, CARVER)
        portfolio_lower = portfolio.name.lower()
        if portfolio_lower not in SIGNAL_AWARE_V2_PORTFOLIOS:
            return False

        # Feature must be enabled
        if not SIGNAL_AWARE_V2_ENABLED:
            return False

        # Check max holds
        trailing_holds = getattr(position, "trailing_holds", 0)
        if trailing_holds >= SIGNAL_AWARE_V2_MAX_HOLDS:
            logger.info(
                f"[{portfolio.name.upper()}] {symbol}: Max trailing holds reached ({trailing_holds}/{SIGNAL_AWARE_V2_MAX_HOLDS})"
            )
            return False

        # Check cooldown using last_reset_time (shared with V1)
        now = datetime.now()
        if position.last_reset_time is not None:
            cooldown_delta = timedelta(minutes=SIGNAL_AWARE_V2_COOLDOWN_MINUTES)
            if now - position.last_reset_time < cooldown_delta:
                minutes_since = (now - position.last_reset_time).total_seconds() / 60
                logger.debug(
                    f"[{portfolio.name.upper()}] {symbol}: Hold cooldown active ({minutes_since:.1f}/{SIGNAL_AWARE_V2_COOLDOWN_MINUTES} min)"
                )
                return False

        # Get current signal
        try:
            signal = self._generate_fresh_signal(symbol)

            if signal is None:
                # No signal = no opposing signal = HOLD
                logger.info(
                    f"[{portfolio.name.upper()}] {symbol}: V2 HOLD - No signal (keeping position)"
                )
                self._record_v2_hold(
                    portfolio, symbol, position, now, None, "No signal"
                )
                return True

            score = signal.get("score", 0)

            # Check for OPPOSING signal
            # For LONG position: opposing = SHORT with strong negative score
            # For SHORT position: opposing = LONG with strong positive score
            min_opp = SIGNAL_AWARE_V2_MIN_OPPOSING_SCORE

            if position.direction == "long":
                if score <= -min_opp:  # Strong short signal = OPPOSING
                    logger.info(
                        f"[{portfolio.name.upper()}] {symbol}: V2 EXIT - Opposing SHORT signal (score={score})"
                    )
                    return False  # Exit - clear opposing signal
                else:
                    logger.info(
                        f"[{portfolio.name.upper()}] {symbol}: V2 HOLD - No opposing signal (score={score})"
                    )
                    self._record_v2_hold(
                        portfolio,
                        symbol,
                        position,
                        now,
                        score,
                        f"No opposing (score={score})",
                    )
                    return True  # Hold - no clear opposing
            else:  # short position
                if score >= min_opp:  # Strong long signal = OPPOSING
                    logger.info(
                        f"[{portfolio.name.upper()}] {symbol}: V2 EXIT - Opposing LONG signal (score={score})"
                    )
                    return False  # Exit - clear opposing signal
                else:
                    logger.info(
                        f"[{portfolio.name.upper()}] {symbol}: V2 HOLD - No opposing signal (score={score})"
                    )
                    self._record_v2_hold(
                        portfolio,
                        symbol,
                        position,
                        now,
                        score,
                        f"No opposing (score={score})",
                    )
                    return True  # Hold - no clear opposing

        except Exception as e:
            logger.warning(f"Error in V2 hold check for {symbol}: {e}")
            return False  # On error, default to exiting (safer)

    def _record_v2_hold(
        self,
        portfolio: Portfolio,
        symbol: str,
        position: Position,
        now: datetime,
        score: float | None,
        reason: str,
    ):
        """Record a V2 hold event and update position state."""
        # Update position tracking
        if not hasattr(position, "trailing_holds"):
            position.trailing_holds = 0
        position.trailing_holds += 1
        position.last_reset_time = now  # Use same cooldown as V1

        # Log decision
        tag = self._get_portfolio_tag(portfolio)
        self._log_decision(
            "TRAILING_HOLD_V2",
            tag,
            symbol,
            reason=reason,
            score=score,
            holds_count=position.trailing_holds,
            max_holds=SIGNAL_AWARE_V2_MAX_HOLDS,
        )

        # Save state
        self.save_state()

        # Send Telegram notification
        try:
            score_str = f"{score:.0f}" if score is not None else "N/A"
            self.telegram.send(
                f"⏸️ <b>TRAIL HOLD</b> | {tag}\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"<b>{symbol}</b> mantiene posición\n"
                f"📊 Score: {score_str} (no revierte)\n"
                f"🔄 Holds: {position.trailing_holds}/{SIGNAL_AWARE_V2_MAX_HOLDS}"
            )
        except Exception as e:
            logger.warning(f"Failed to send V2 hold notification: {e}")

    def _calculate_carver_position_size(
        self,
        portfolio: Portfolio,
        entry_price: float,
        atr: float,
        df: pd.DataFrame | None = None,
    ) -> float:
        """
        Calculate position size using Carver volatility targeting + Kelly + Transition states.

        Formula: shares = (risk_amount * kelly_fraction * transition_mult) / (ATR * atr_multiplier)
        """
        equity = portfolio.get_equity()

        # Step 1: Calculate Kelly fraction from trade history
        kelly_fraction = self._calculate_kelly_fraction(portfolio.trades)

        # Step 2: Get transition state multiplier
        transition_mult = self._get_transition_multiplier(df)

        # Step 3: ATR-based position sizing
        risk_amount = equity * (CARVER_ATR_RISK_PCT / 100)  # 1% risk per trade
        stop_distance = atr * CARVER_ATR_MULTIPLIER  # 2x ATR stop

        if stop_distance <= 0:
            logger.warning(f"Invalid stop distance: {stop_distance}")
            return 0

        # Base shares from ATR risk
        base_shares = risk_amount / stop_distance

        # Apply Kelly fraction
        adjusted_shares = base_shares * (kelly_fraction / CARVER_KELLY_DEFAULT)

        # Apply transition multiplier
        final_shares = adjusted_shares * transition_mult

        # Cap at max position size
        max_value = equity * (CARVER_MAX_POSITION_PCT / 100)
        max_shares = max_value / entry_price if entry_price > 0 else 0

        result = min(final_shares, max_shares)

        logger.debug(
            f"CARVER sizing: base={base_shares:.2f}, kelly={kelly_fraction:.3f}, "
            f"trans_mult={transition_mult:.2f}, final={result:.2f}"
        )

        return result

    def _calculate_kelly_fraction(self, trades: list[Trade]) -> float:
        """
        Calculate Half-Kelly fraction from trade history.

        Kelly formula: f* = (p*b - q) / b
        where p=win_rate, q=1-p, b=avg_win/avg_loss

        Returns Half-Kelly for safety.
        """
        if len(trades) < CARVER_KELLY_MIN_TRADES:
            return CARVER_KELLY_DEFAULT  # Default 2% if not enough data

        wins = [t for t in trades if t.pnl > 0]
        losses = [t for t in trades if t.pnl <= 0]

        if not wins or not losses:
            return CARVER_KELLY_DEFAULT

        win_rate = len(wins) / len(trades)
        avg_win = sum(t.pnl for t in wins) / len(wins)
        avg_loss = abs(sum(t.pnl for t in losses) / len(losses))

        if avg_loss <= 0:
            return CARVER_KELLY_DEFAULT

        # Kelly formula: f* = (p*b - q) / b
        b = avg_win / avg_loss

        # FIX: Guard against division by zero when avg_win == 0 (all wins were breakeven)
        if b <= 0:
            return CARVER_KELLY_DEFAULT

        # H1-V3 FIX: Clamp b to prevent extreme Kelly values from small losses
        # If avg_loss is very small (e.g., $0.01), b could be huge (e.g., 1000)
        b = min(b, 20.0)  # Cap at 20:1 win/loss ratio

        q = 1 - win_rate
        kelly = (win_rate * b - q) / b

        # Use HALF-Kelly for safety
        half_kelly = kelly / 2

        # Clamp to min/max
        result = max(CARVER_KELLY_DEFAULT, min(CARVER_KELLY_MAX, half_kelly))

        logger.debug(
            f"Kelly calc: WR={win_rate:.2f}, b={b:.2f}, full={kelly:.3f}, half={half_kelly:.3f}, used={result:.3f}"
        )

        return result

    def _get_regime_transition_state(self, df: pd.DataFrame | None = None) -> str:
        """
        Detect detailed regime transition state.

        States:
        - BULL_EARLY: Just crossed above SMA, momentum strong
        - BULL_ESTABLISHED: Trend mature, stable
        - BULL_LATE: RSI divergence or extended, possible reversal
        - SIDEWAYS: No clear trend
        - BEAR_EARLY, BEAR_ESTABLISHED, BEAR_LATE: Similar for bearish
        """
        base_regime = self.current_regime  # BULL, BEAR, SIDEWAYS

        if base_regime == "SIDEWAYS":
            return "SIDEWAYS"

        if df is None or len(df) < MIN_TREND_BARS:
            return f"{base_regime}_ESTABLISHED"

        try:
            close = df["close"].iloc[-1]
            sma20 = df["close"].rolling(20).mean().iloc[-1]
            # BUG FIX: Check for NaN SMA20
            if pd.isna(sma20):
                return f"{base_regime}_ESTABLISHED"

            # Calculate RSI
            delta = df["close"].diff()
            gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
            # H2-V3 FIX: Replace both zeros and near-zeros to prevent extreme RS values
            loss_raw = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
            loss = loss_raw.where(loss_raw.abs() > 1e-8, np.nan)  # Near-zero → NaN
            rs = gain / loss
            rsi = 100 - (100 / (1 + rs))
            current_rsi = rsi.iloc[-1]
            # BUG FIX: Check for NaN RSI - default to neutral 50
            if pd.isna(current_rsi):
                current_rsi = 50

            # Days since SMA cross
            sma_cross = (
                (df["close"] > df["close"].rolling(50).mean()).astype(int).diff()
            )
            cross_indices = sma_cross[sma_cross != 0].index
            if len(cross_indices) > 0:
                # BUG FIX: Handle get_loc() returning slice or array
                loc_result = df.index.get_loc(cross_indices[-1])
                if isinstance(loc_result, slice):
                    days_since_cross = len(df) - loc_result.start
                elif isinstance(loc_result, np.ndarray):
                    days_since_cross = len(df) - loc_result[0]
                else:
                    days_since_cross = len(df) - loc_result
            else:
                days_since_cross = 50  # No recent cross

            # Get thresholds from config
            carver_cfg = _cfg._raw.get("carver", {})
            early_days = carver_cfg.get("early_transition_days", 5)
            late_bull_rsi = carver_cfg.get("late_bull_rsi", 70)
            late_bear_rsi = carver_cfg.get("late_bear_rsi", 30)
            late_bull_ext = carver_cfg.get("late_bull_sma_extension", 1.05)
            late_bear_ext = carver_cfg.get("late_bear_sma_extension", 0.95)

            if base_regime == "BULL":
                if days_since_cross < early_days:
                    return "BULL_EARLY"
                elif current_rsi > late_bull_rsi or (close > sma20 * late_bull_ext):
                    return "BULL_LATE"
                else:
                    return "BULL_ESTABLISHED"
            else:  # BEAR
                if days_since_cross < early_days:
                    return "BEAR_EARLY"
                elif current_rsi < late_bear_rsi or (close < sma20 * late_bear_ext):
                    return "BEAR_LATE"
                else:
                    return "BEAR_ESTABLISHED"

        except Exception as e:
            logger.warning(f"Transition state calc error: {e}")
            return f"{base_regime}_ESTABLISHED"

    def _get_transition_multiplier(self, df: pd.DataFrame | None = None) -> float:
        """
        Get position size multiplier based on regime transition state.
        """
        state = self._get_regime_transition_state(df)

        multipliers = {
            "BULL_EARLY": CARVER_BULL_EARLY_MULT,
            "BULL_ESTABLISHED": CARVER_BULL_ESTABLISHED_MULT,
            "BULL_LATE": CARVER_BULL_LATE_MULT,
            "BEAR_EARLY": CARVER_BEAR_EARLY_MULT,
            "BEAR_ESTABLISHED": CARVER_BEAR_ESTABLISHED_MULT,  # Full size for shorts
            "BEAR_LATE": CARVER_BEAR_LATE_MULT,
            "SIDEWAYS": CARVER_SIDEWAYS_MULT,
        }

        mult = multipliers.get(state, 1.0)
        logger.debug(f"Transition state: {state}, multiplier: {mult}")
        return mult

    # =========================================================================
    # POSITION MANAGEMENT
    # =========================================================================

    def _enter_position(
        self,
        portfolio: Portfolio,
        signal: dict,
        use_smart_sizing: bool = False,
        use_carver_sizing: bool = False,
        df: pd.DataFrame | None = None,
    ) -> Position | None:
        """Enter a position in a portfolio."""
        symbol = signal["symbol"]
        entry_price = signal.get("entry_price")
        shares = signal.get("shares")

        # BUG FIX: Validate required fields exist
        if entry_price is None or shares is None:
            logger.error(
                f"Signal missing entry_price or shares for {symbol}. Keys: {list(signal.keys())}"
            )
            return None

        # BUG FIX #3: Validate shares before proceeding
        if shares <= 0:
            logger.warning(f"Invalid shares for {symbol}: {shares}")
            return None

        # BUG FIX #3: Validate entry price
        if entry_price <= 0:
            logger.warning(f"Invalid entry price for {symbol}: {entry_price}")
            return None

        # Guard against NEUTRAL signals (score=0 should not trade)
        score = signal.get("score", 0)
        if score == 0:
            logger.warning(f"NEUTRAL signal (score=0) for {symbol} - skipping")
            return None
        direction = "long" if score > 0 else "short"

        # A5: Dynamic position sizing for SMART portfolio
        if use_smart_sizing:
            shares = self._calculate_smart_position_size(signal, shares)

        # CARVER: ATR-based volatility targeting + Kelly + Transition states
        if use_carver_sizing and signal.get("atr", 0) > 0:
            shares = self._calculate_carver_position_size(
                portfolio, entry_price, signal["atr"], df
            )
            if shares <= 0:
                logger.warning(f"CARVER sizing returned 0 shares for {symbol}")
                return None

        # Calculate commission
        commission = self._calculate_commission(shares, entry_price, symbol)
        total_cost = (shares * entry_price) + commission

        # FIX: If not enough cash, reduce shares to fit (instead of skipping)
        if total_cost > portfolio.cash:
            # Calculate max affordable shares (leaving room for commission)
            is_crypto = self._is_crypto(symbol)
            # Leave 2% buffer for round-trip commissions (entry + exit fees)
            # 0.98 = 100% - 2% buffer; typical round-trip cost is 0.2-0.5%
            available_for_shares = portfolio.cash * 0.98
            max_affordable_shares = available_for_shares / entry_price

            # Crypto: fractional shares OK; Stocks: must be whole shares
            shares = max_affordable_shares if is_crypto else int(max_affordable_shares)

            # Minimum tradeable quantity: 0.01 for crypto (fractional), 1 for stocks
            if shares < (0.01 if is_crypto else 1):
                logger.debug(f"Insufficient cash for even 1 share of {symbol}")
                return None

            # Recalculate with adjusted shares
            commission = self._calculate_commission(shares, entry_price, symbol)
            total_cost = (shares * entry_price) + commission

            # Final validation
            if total_cost > portfolio.cash:
                logger.debug(
                    f"Still insufficient cash after adjustment: ${total_cost:.0f} > ${portfolio.cash:.0f}"
                )
                return None

            logger.info(
                f"Adjusted {symbol} shares to fit cash: ${total_cost:.0f} (was over by ${total_cost - portfolio.cash:.0f})"
            )

        # Create position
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
            # SMART-specific fields
            partial_exit_done=False,
            entry_volume_ratio=signal.get("volume_ratio", 1.0),
            original_shares=shares,
        )

        # BUG FIX #1: Atomic position entry with full rollback
        # Store original values for rollback
        original_cash = portfolio.cash
        original_commissions = portfolio.total_commissions
        position_added = False

        try:
            # Step 1: Add position
            portfolio.positions[symbol] = position
            position_added = True

            # Step 2: Deduct cash (already validated total_cost <= cash above)
            portfolio.cash -= total_cost

            # Step 3: Add commission
            portfolio.total_commissions += commission

        except Exception as e:
            # Full rollback: restore ALL state to original
            # Error Handling FIX (2026-01-20): Add exc_info for better debugging
            logger.error(f"Error creating position for {symbol}: {e}", exc_info=True)
            if position_added and symbol in portfolio.positions:
                del portfolio.positions[symbol]
            portfolio.cash = original_cash
            portfolio.total_commissions = original_commissions
            return None

        return position

    def _partial_exit_position(
        self, portfolio: Portfolio, symbol: str, shares_to_close: float, reason: str
    ) -> Trade | None:
        """
        A1: Execute partial exit for SMART portfolio.
        Closes part of the position and returns a trade record for the closed portion.
        """
        if symbol not in portfolio.positions:
            return None

        position = portfolio.positions[symbol]
        if shares_to_close >= position.shares:
            return self._exit_position(portfolio, symbol, reason)

        exit_price = position.current_price
        exit_time = datetime.now()

        # Calculate commission for partial exit
        exit_commission = self._calculate_commission(
            shares_to_close, exit_price, symbol
        )

        # Calculate P&L for closed portion
        if position.direction == "long":
            gross_pnl = (exit_price - position.entry_price) * shares_to_close
            pnl_pct = (
                ((exit_price - position.entry_price) / position.entry_price) * 100
                if position.entry_price > 0
                else 0
            )
        else:
            gross_pnl = (position.entry_price - exit_price) * shares_to_close
            pnl_pct = (
                ((position.entry_price - exit_price) / position.entry_price) * 100
                if position.entry_price > 0
                else 0
            )

        # Pro-rate entry commission based on shares closed
        original = (
            position.original_shares
            if position.original_shares > 0
            else position.shares
        )
        entry_commission_portion = position.entry_commission * (
            shares_to_close / original
        )
        pnl = gross_pnl - entry_commission_portion - exit_commission

        # Generate position ID for linking partial + final trades
        pos_id = (
            f"{symbol}_{position.entry_time.isoformat()}"
            if position.entry_time
            else f"{symbol}_{id(position)}"
        )

        # Create trade record for partial exit
        trade = Trade(
            symbol=symbol,
            direction=position.direction,
            entry_price=position.entry_price,
            exit_price=exit_price,
            shares=shares_to_close,
            entry_time=position.entry_time,
            exit_time=exit_time,
            pnl=pnl,
            pnl_pct=pnl_pct,
            exit_reason=reason,
            entry_commission=entry_commission_portion,
            exit_commission=exit_commission,
            signal_quality=position.signal_quality,
            signal_score=position.signal_score,
            is_partial=True,  # FIX: Mark as partial for accurate WR
            position_id=pos_id,  # FIX: Link to final exit
        )

        # Return cash for closed portion
        if position.direction == "long":
            portfolio.cash += (shares_to_close * exit_price) - exit_commission
        else:
            portfolio.cash += (
                (shares_to_close * position.entry_price) + gross_pnl - exit_commission
            )

        portfolio.total_commissions += exit_commission
        portfolio.trades.append(trade)

        # Update position with remaining shares
        position.shares -= shares_to_close
        position.entry_commission -= entry_commission_portion

        logger.info(
            f"[SMART] PARTIAL EXIT {symbol}: closed {shares_to_close:.2f} shares, {position.shares:.2f} remaining"
        )

        return trade

    def _exit_position(
        self,
        portfolio: Portfolio,
        symbol: str,
        reason: str,
        exit_price_override: float | None = None,
    ) -> Trade | None:
        """Exit a position from a portfolio.

        Args:
            portfolio: The portfolio containing the position
            symbol: Symbol to exit
            reason: Exit reason (STOP_LOSS, TRAILING_STOP, TARGET, etc.)
            exit_price_override: If provided, use this price instead of current_price
                                (used for stop/target exits to ensure execution at limit price)
        """
        if symbol not in portfolio.positions:
            return None

        position = portfolio.positions[symbol]
        # Use override price for stop/target exits, otherwise use current market price
        exit_price = (
            exit_price_override
            if exit_price_override is not None
            else position.current_price
        )
        exit_time = datetime.now()

        # Calculate commission
        exit_commission = self._calculate_commission(
            position.shares, exit_price, symbol
        )

        # Calculate P&L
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

        pnl = gross_pnl - position.entry_commission - exit_commission

        # Generate position ID for linking partial + final trades
        pos_id = (
            f"{symbol}_{position.entry_time.isoformat()}"
            if position.entry_time
            else f"{symbol}_{id(position)}"
        )

        # Create trade record
        trade = Trade(
            symbol=symbol,
            direction=position.direction,
            entry_price=position.entry_price,
            exit_price=exit_price,
            shares=position.shares,
            entry_time=position.entry_time,
            exit_time=exit_time,
            pnl=pnl,
            pnl_pct=pnl_pct,
            exit_reason=reason,
            entry_commission=position.entry_commission,
            exit_commission=exit_commission,
            signal_quality=position.signal_quality,
            signal_score=position.signal_score,
            mae=position.mae,
            mfe=position.mfe,
            is_partial=False,  # FIX: Final exit (not partial)
            position_id=pos_id,  # FIX: Link to any partial exits
        )

        # Return cash
        # BUG FIX #5 NOTE: Short position accounting model explanation:
        # - Entry deducts: shares * entry_price (as "collateral placeholder")
        # - Exit returns: shares * entry_price + gross_pnl (collateral ± P&L)
        # - Net result is correct: gross_pnl - total_commissions = net_pnl
        # This simplified model yields identical P&L to traditional margin accounts
        if position.direction == "long":
            portfolio.cash += (position.shares * exit_price) - exit_commission
        else:
            portfolio.cash += (
                (position.shares * position.entry_price) + gross_pnl - exit_commission
            )

        portfolio.total_commissions += exit_commission
        portfolio.trades.append(trade)
        portfolio.recently_closed[symbol] = exit_time

        del portfolio.positions[symbol]

        return trade

    def _update_position(
        self, position: Position, price: float, use_calendar: bool = False
    ) -> tuple[str | None, float | None]:
        """Update position with new price. Returns (exit_reason, exit_price) if should close."""
        position.current_price = price

        # Protective close check (2026-01-31): Close losing+volatile or flat positions
        # This runs before EOD checks to protect overnight positions proactively
        protective_reason, protective_price = self._check_protective_close(
            position, price
        )
        if protective_reason:
            return (protective_reason, protective_price)

        # Check for EOD close (avoid overnight positions for non-crypto) - CONSERVATIVE only
        # With overnight holding enabled, this only triggers on Fridays
        if use_calendar:
            eod_minutes = _cfg.market_hours.eod_close_minutes
            should_close_eod, eod_reason = self.calendar.should_close_for_eod(
                position.symbol, minutes_before_close=eod_minutes
            )
            if should_close_eod:
                return (f"EOD_CLOSE ({eod_reason})", price)

        # Time-based exit for crypto (2026-01-22): Analysis showed longer holds = larger losses
        # This applies to ALL portfolios (not just SMART/HYBRID) for crypto positions
        if self._is_crypto(position.symbol) and CRYPTO_MAX_HOLD_HOURS > 0:
            hold_time = datetime.now() - position.entry_time
            hold_hours = hold_time.total_seconds() / 3600
            if hold_hours >= CRYPTO_MAX_HOLD_HOURS:
                return (f"TIME_EXIT (crypto >{CRYPTO_MAX_HOLD_HOURS}h)", price)

        # Track high/low and MAE/MFE
        if price > position.highest_price:
            position.highest_price = price
        if price < position.lowest_price:
            position.lowest_price = price
        position.update_mae_mfe(price)

        pnl_pct = position.get_pnl_pct(price)

        # Determine ATR multiplier for trailing
        if position.symbol in LEVERAGED_ETFS:
            base_mult = ATR_TRAIL_LEVERAGED
        elif self._is_crypto(position.symbol):
            base_mult = ATR_TRAIL_CRYPTO
        else:
            base_mult = ATR_TRAIL_STOCK

        # F1: Apply adaptive ATR multiplier based on recent volatility
        atr_mult = get_adaptive_atr_multiplier(position.symbol, base_mult)

        # Tiered trailing: tighten ATR multiplier as profit grows (protects gains)
        # FIX (2026-01-23): Apply based on profit level, not breakeven status
        # This allows immediate protection when price gaps to high profit
        if TIERED_TRAILING_ENABLED:
            if pnl_pct >= TIERED_TIER2_PROFIT_PCT:
                # Tier 2: highest profit, tightest stop (e.g., 0.75x ATR at +3%)
                atr_mult = min(atr_mult, TIERED_TIER2_MULTIPLIER)
            elif pnl_pct >= TIERED_TIER1_PROFIT_PCT:
                # Tier 1: moderate profit, tighter stop (e.g., 1.0x ATR at +1.5%)
                atr_mult = min(atr_mult, TIERED_TIER1_MULTIPLIER)
            # Below tier1: use original atr_mult (base multiplier)

        # Move to breakeven if profit > threshold (with epsilon tolerance to avoid toggling)
        # Dynamic breakeven: calculate based on actual costs per symbol
        dynamic_breakeven_pct = self._calculate_dynamic_breakeven_pct(
            position.symbol, position.entry_price, position.shares
        )

        # Breakeven price covers entry + estimated exit commissions
        if (
            pnl_pct >= (dynamic_breakeven_pct - FLOAT_EPSILON)
            and not position.at_breakeven
        ):
            # Calculate true breakeven price that covers round-trip commissions
            exit_commission_estimate = position.entry_commission  # Approximate
            total_commissions = position.entry_commission + exit_commission_estimate
            commission_per_share = (
                total_commissions / position.shares if position.shares > 0 else 0
            )

            if position.direction == "long":
                breakeven_price = position.entry_price + commission_per_share
                position.trailing_stop = max(
                    position.trailing_stop or 0, breakeven_price
                )
            else:
                breakeven_price = position.entry_price - commission_per_share
                # For shorts, use entry_price as fallback if no trailing_stop yet
                current_stop = (
                    position.trailing_stop
                    if position.trailing_stop
                    else position.entry_price
                )
                position.trailing_stop = min(current_stop, breakeven_price)
            position.at_breakeven = True

        # ATR-based trailing stop
        # FIX (2026-01-23): Add fallback when ATR is invalid
        if position.at_breakeven:
            if position.atr > 0:
                trail_distance = position.atr * atr_mult
            else:
                # Fallback to 2% trailing when ATR unavailable
                # 2% is industry standard trailing stop for moderate volatility assets
                trail_distance = position.entry_price * 0.02
                # H5-V3 FIX: Use position.symbol instead of undefined 'symbol'
                logger.debug(
                    f"{position.symbol}: Using 2% fallback trailing (ATR={position.atr})"
                )

            if position.direction == "long":
                new_trail = position.highest_price - trail_distance
                if position.trailing_stop is None or new_trail > position.trailing_stop:
                    position.trailing_stop = new_trail
            else:
                new_trail = position.lowest_price + trail_distance
                if position.trailing_stop is None or new_trail < position.trailing_stop:
                    position.trailing_stop = new_trail

        # Check stop loss
        # FIX (2026-01-23): Use worst-case fill price to simulate gap scenarios
        stop = position.trailing_stop or position.stop_loss
        if position.direction == "long":
            if price <= stop:
                reason = "STOP_LOSS" if not position.at_breakeven else "TRAILING_STOP"
                # Use min(price, stop) for realistic gap-down fills
                exit_price = min(price, stop)
                return (reason, exit_price)
        else:
            if price >= stop:
                reason = "STOP_LOSS" if not position.at_breakeven else "TRAILING_STOP"
                # Use max(price, stop) for realistic gap-up fills
                exit_price = max(price, stop)
                return (reason, exit_price)

        # Check target - use target price as exit price
        if position.direction == "long":
            if price >= position.target:
                return ("TARGET", position.target)
        else:
            if price <= position.target:
                return ("TARGET", position.target)

        return (None, None)

    def _check_smart_exits(
        self, symbol: str, position: Position, current_price: float
    ) -> str | None:
        """
        Check SMART-specific exit conditions (A1, A4).
        Returns exit reason if should close, None otherwise.
        Handles partial exits internally.
        """
        # FIX (2026-02-02): Update position.current_price BEFORE partial exit
        # to ensure trade record uses fresh price, not stale price from previous scan
        position.current_price = current_price

        # Get config values for SMART thresholds
        smart_cfg = _cfg._raw.get("smart", {})
        min_partial_shares = smart_cfg.get("min_partial_exit_shares", 0.01)
        time_exit_min_profit = smart_cfg.get("time_exit_min_profit_pct", 1.0)

        # A1: Partial Profit Taking at +1.5%
        if not position.partial_exit_done:
            pnl_pct = position.get_pnl_pct(current_price)
            if pnl_pct >= SMART_PARTIAL_EXIT_PCT:
                # Close 50% of position
                shares_to_close = position.shares / 2
                if shares_to_close > min_partial_shares:
                    trade = self._partial_exit_position(
                        self.smart, symbol, shares_to_close, "PARTIAL_PROFIT"
                    )
                    if trade:
                        position.partial_exit_done = True
                        # FIX (2026-01-23): Calculate true breakeven including commissions
                        original_shares = (
                            position.original_shares
                            if position.original_shares > 0
                            else position.shares * 2
                        )
                        commission_per_share = (
                            position.entry_commission / original_shares
                        ) * 2  # Round-trip
                        if position.direction == "long":
                            true_breakeven = position.entry_price + commission_per_share
                        else:
                            true_breakeven = position.entry_price - commission_per_share
                        position.stop_loss = true_breakeven
                        position.trailing_stop = true_breakeven
                        position.at_breakeven = True
                        add_partial_exit_notification("SMART", symbol, pnl_pct)
                        self._log_decision(
                            "PARTIAL_EXIT",
                            "SMART",
                            symbol,
                            pnl=trade.pnl,
                            pnl_pct=trade.pnl_pct,
                            shares_closed=shares_to_close,
                            shares_remaining=position.shares,
                        )

        # A4: Time-Based Exit after max hold hours
        hold_time = datetime.now() - position.entry_time
        hold_hours = hold_time.total_seconds() / 3600
        if hold_hours > SMART_MAX_HOLD_HOURS:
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
            # FIX (2026-02-02): Use _get_vix_level() instead of non-existent self.current_vix
            current_vix = self._get_vix_level()
            is_high_vol = current_vix > vix_threshold

            if is_losing and is_high_vol:
                logger.info(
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
                    logger.info(
                        f"PROTECTIVE_CLOSE: {position.symbol} - Flat position "
                        f"({pnl_pct:.2f}%, held {hold_hours:.1f}h)"
                    )
                    return (
                        f"PROTECTIVE_CLOSE (flat {hold_hours:.1f}h, {pnl_pct:.2f}%)",
                        price,
                    )

        return (None, None)

    def _check_hybrid_exits(
        self, symbol: str, position: Position, current_price: float
    ) -> str | None:
        """
        Check HYBRID-specific exit conditions for CRYPTO positions.
        Uses SMART exit logic (A1: partial profit, A4: time-based) for crypto.
        Stock positions use standard CARVER trailing stops (no special exits).

        Returns exit reason if should close, None otherwise.
        Handles partial exits internally.
        """
        # Only apply SMART exits to crypto positions in HYBRID
        is_crypto = symbol.endswith("-USD")
        if not is_crypto:
            return None  # Stocks use standard CARVER trailing stops

        # FIX (2026-02-02): Update position.current_price BEFORE partial exit
        # to ensure trade record uses fresh price, not stale price from previous scan
        position.current_price = current_price

        # Get config values for SMART thresholds (reused for HYBRID crypto)
        smart_cfg = _cfg._raw.get("smart", {})
        min_partial_shares = smart_cfg.get("min_partial_exit_shares", 0.01)
        time_exit_min_profit = smart_cfg.get("time_exit_min_profit_pct", 1.0)

        # A1: Partial Profit Taking at +1.5%
        if not position.partial_exit_done:
            pnl_pct = position.get_pnl_pct(current_price)
            if pnl_pct >= SMART_PARTIAL_EXIT_PCT:
                # Close 50% of position
                shares_to_close = position.shares / 2
                if shares_to_close > min_partial_shares:
                    trade = self._partial_exit_position(
                        self.hybrid, symbol, shares_to_close, "PARTIAL_PROFIT"
                    )
                    if trade:
                        position.partial_exit_done = True
                        # FIX (2026-01-23): Calculate true breakeven including commissions
                        original_shares = (
                            position.original_shares
                            if position.original_shares > 0
                            else position.shares * 2
                        )
                        commission_per_share = (
                            position.entry_commission / original_shares
                        ) * 2  # Round-trip
                        if position.direction == "long":
                            true_breakeven = position.entry_price + commission_per_share
                        else:
                            true_breakeven = position.entry_price - commission_per_share
                        position.stop_loss = true_breakeven
                        position.trailing_stop = true_breakeven
                        position.at_breakeven = True
                        add_partial_exit_notification("HYBRID", symbol, pnl_pct)
                        self._log_decision(
                            "PARTIAL_EXIT",
                            "HYBRID",
                            symbol,
                            pnl=trade.pnl,
                            pnl_pct=trade.pnl_pct,
                            shares_closed=shares_to_close,
                            shares_remaining=position.shares,
                        )

        # A4: Time-Based Exit after max hold hours (crypto only)
        hold_time = datetime.now() - position.entry_time
        hold_hours = hold_time.total_seconds() / 3600
        if hold_hours > SMART_MAX_HOLD_HOURS:
            pnl_pct = position.get_pnl_pct(current_price)
            if pnl_pct < time_exit_min_profit:  # Not profitable enough to hold longer
                return "TIME_EXIT"

    def _check_max_exits(
        self, symbol: str, position: Position, current_price: float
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
        is_crypto = symbol.endswith("-USD")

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
        max_cfg = _cfg._raw.get("max", {})
        min_partial_shares = max_cfg.get("partial_exit", {}).get("min_shares", 0.01)
        time_exit_min_profit = 1.0  # Minimum 1% profit to hold past max_hold_hours

        # Partial Profit Taking (differentiated threshold)
        if not position.partial_exit_done:
            pnl_pct = position.get_pnl_pct(current_price)
            if pnl_pct >= (partial_pct * 100):  # Convert from decimal to percentage
                # Close 50% of position
                shares_to_close = position.shares * MAX_PARTIAL_FRACTION
                if shares_to_close > min_partial_shares:
                    trade = self._partial_exit_position(
                        self.max, symbol, shares_to_close, "PARTIAL_PROFIT"
                    )
                    if trade:
                        position.partial_exit_done = True
                        # Calculate true breakeven including commissions
                        original_shares = (
                            position.original_shares
                            if position.original_shares > 0
                            else position.shares / MAX_PARTIAL_FRACTION
                        )
                        commission_per_share = (
                            position.entry_commission / original_shares
                        ) * 2  # Round-trip
                        if position.direction == "long":
                            true_breakeven = position.entry_price + commission_per_share
                        else:
                            true_breakeven = position.entry_price - commission_per_share
                        position.stop_loss = true_breakeven
                        position.trailing_stop = true_breakeven
                        position.at_breakeven = True
                        asset_type = "crypto" if is_crypto else "stock"
                        add_partial_exit_notification("MAX", symbol, pnl_pct)
                        self._log_decision(
                            "PARTIAL_EXIT",
                            "MAX",
                            symbol,
                            pnl=trade.pnl,
                            pnl_pct=trade.pnl_pct,
                            shares_closed=shares_to_close,
                            shares_remaining=position.shares,
                            asset_type=asset_type,
                        )

        # Time-Based Exit (differentiated hold hours)
        hold_time = datetime.now() - position.entry_time
        hold_hours = hold_time.total_seconds() / 3600
        if hold_hours > max_hold_hours:
            pnl_pct = position.get_pnl_pct(current_price)
            if pnl_pct < time_exit_min_profit:  # Not profitable enough to hold longer
                return "TIME_EXIT"

        return None

        return None

    # =========================================================================
    # SCANNING
    # =========================================================================

    def scan_for_signals(self):
        """
        Scan all validated symbols for signals with BULK PARALLEL BATCH DOWNLOAD + STREAMING.

        OPTIMIZATION (2026-01-23):
        - Fetches all timeframes IN PARALLEL (5m, 4h, 1h at same time)
        - Uses true bulk queries to Yahoo Finance (up to 408 symbols total)
        - Streams signals as generated (don't wait for all downloads)

        Yields:
            Dict with signal data (same format as before)
        """
        # FIX (2026-01-23): Declare time as global to avoid scope conflicts with imports
        import time as time_module

        # HEARTBEAT FIX (2026-01-21): Track last heartbeat time during long scans
        scan_heartbeat_time = time_module.time()
        scan_heartbeat_interval = HEARTBEAT_INTERVAL  # 60 seconds

        # Track total symbols scanned (for /signals display) - FIX (2026-01-23)
        self.last_scan_total = 0

        # B3: Get VIX adjustment for position sizing (fetch once per scan cycle)
        vix_adjustment = self._get_vix_adjustment()

        # Get crypto priority order from config (majors first, memecoins last)
        crypto_priority = _cfg._raw.get("crypto", {}).get("priority", [])

        # Group by timeframe
        by_timeframe = {}
        for symbol, tf in self.validated_symbols.items():
            by_timeframe.setdefault(tf, []).append(symbol)

        # PARALLEL BULK FETCH: Launch all timeframe fetches simultaneously (2026-01-23)
        from concurrent.futures import ThreadPoolExecutor

        # Prepare all fetch tasks
        fetch_tasks = {}  # timeframe -> (future, symbols, period)

        with ThreadPoolExecutor(max_workers=4) as executor:
            # Submit all timeframe fetches in parallel
            for timeframe, symbols in by_timeframe.items():
                # Sort symbols: prioritize cryptos by config order, then alphabetically
                symbols = self._sort_symbols_by_priority(symbols, crypto_priority)

                # Filter symbols by market hours BEFORE batch fetch
                symbols_to_fetch = []
                for symbol in symbols:
                    if not self._is_crypto(symbol) and not self.calendar.is_market_open(
                        symbol
                    ):
                        continue
                    symbols_to_fetch.append(symbol)

                if not symbols_to_fetch:
                    continue  # No symbols to fetch for this timeframe

                # Track total symbols being scanned
                self.last_scan_total += len(symbols_to_fetch)

                # Set data period based on timeframe
                period = "60d" if timeframe in ["4h", "1h"] else "5d"

                # Submit fetch task to thread pool (PARALLEL!)
                logger.info(
                    f"⚡ Batch fetching {len(symbols_to_fetch)} symbols ({timeframe}) - PARALLEL"
                )
                future = executor.submit(
                    self._data_fetcher.fetch_batch,
                    symbols_to_fetch,
                    interval=timeframe,
                    period=period,
                )
                fetch_tasks[timeframe] = (future, symbols_to_fetch, period)

            # Process results as they complete (streaming approach)
            for timeframe, (future, symbols_to_fetch, _period) in fetch_tasks.items():
                try:
                    # Wait for this timeframe's fetch to complete
                    batch_data = future.result(
                        timeout=BATCH_TIMEOUT
                    )  # Config timeout per timeframe
                    logger.info(
                        f"✓ Batch fetch complete ({timeframe}): {sum(1 for v in batch_data.values() if v is not None)}/{len(symbols_to_fetch)} successful"
                    )
                except Exception as e:
                    logger.error(f"✗ Batch fetch FAILED for {timeframe}: {e}")
                    batch_data = dict.fromkeys(symbols_to_fetch)

                # STREAMING: Process signals from this timeframe
                for symbol in symbols_to_fetch:
                    # HEARTBEAT FIX: Update heartbeat during processing
                    if (
                        time_module.time() - scan_heartbeat_time
                        >= scan_heartbeat_interval
                    ):
                        write_heartbeat(
                            "scanning",
                            self.conservative,
                            self.hybrid,
                            self.smart,
                            self.carver,
                            self.max,
                        )
                        scan_heartbeat_time = time_module.time()

                    try:
                        df = batch_data.get(symbol)
                        if df is None or len(df) < MIN_TREND_BARS:
                            # FIX (2026-01-23): Log missing/small data for debugging
                            if df is not None and len(df) > 0:
                                logger.debug(
                                    f"Insufficient data for {symbol}: {len(df)} bars < {MIN_TREND_BARS} required (timeframe={timeframe})"
                                )
                            continue

                        # IMPROVEMENT (2026-01-20): Use smart signal caching
                        # For 4h/1d: Reuse cached signals (98% CPU savings)
                        # For 5m/15m/1h: Always fresh (bars change rapidly)
                        signal_dict = self._get_signal_smart(
                            symbol, interval=timeframe, df=df
                        )

                        # If we got a cached signal (dict), convert it to TradingSignal format
                        if signal_dict and signal_dict.get("cached", False):
                            signal = type("obj", (object,), signal_dict)()
                        else:
                            signal = self.strategy.generate_signal(df, symbol)

                        if signal is None:
                            continue

                        # Validate signal fields
                        if signal.price is None or signal.price <= 0:
                            logger.warning(
                                f"Invalid price for {symbol}: {signal.price}"
                            )
                            continue

                        if signal.stop_loss is None or signal.stop_loss <= 0:
                            logger.warning(
                                f"Invalid stop_loss for {symbol}: {signal.stop_loss}"
                            )
                            continue

                        if signal.target is None or signal.target <= 0:
                            logger.warning(
                                f"Invalid target for {symbol}: {signal.target}"
                            )
                            continue

                        if signal.score is None or not (-100 <= signal.score <= 100):
                            logger.warning(
                                f"Invalid score for {symbol}: {signal.score}"
                            )
                            continue

                        # ARCH FIX #5: Validate NaN/inf in signal fields
                        if (
                            not np.isfinite(signal.price)
                            or not np.isfinite(signal.stop_loss)
                            or not np.isfinite(signal.target)
                        ):
                            logger.warning(
                                f"NaN/inf values in signal for {symbol}: price={signal.price}, stop={signal.stop_loss}, target={signal.target}"
                            )
                            continue

                        # Calculate position size
                        if signal.price <= 0:
                            logger.warning(
                                f"Invalid price for {symbol}: {signal.price}"
                            )
                            continue
                        equity = min(
                            self.conservative.get_equity(),
                            self.hybrid.get_equity(),
                            self.smart.get_equity(),
                            self.carver.get_equity(),
                        )
                        max_position = equity * (MAX_POSITION_PCT / 100)
                        max_position *= vix_adjustment
                        shares = max_position / signal.price

                        # Round down to whole shares for stocks (brokers don't allow fractional)
                        # Crypto can have fractional shares
                        is_crypto_symbol = self._is_crypto(symbol)
                        if not is_crypto_symbol:
                            shares = int(shares)
                            if shares < 1:
                                logger.debug(
                                    f"Skip {symbol}: Position too small for 1 share"
                                )
                                continue

                        # Calculate ATR and Efficiency Ratio
                        atr = self._calculate_atr(df)
                        efficiency_ratio = self._calculate_efficiency_ratio(df)

                        # OPTIMIZATION #2: YIELD immediately (streaming)
                        yield {
                            "symbol": symbol,
                            "score": signal.score,
                            "direction": signal.direction,
                            "entry_quality": signal.entry_quality,
                            "entry_price": signal.price,
                            "stop_loss": signal.stop_loss,
                            "target": signal.target,
                            "risk_reward": signal.risk_reward,
                            "shares": shares,
                            "atr": atr,
                            "efficiency_ratio": efficiency_ratio,
                            "timeframe": timeframe,
                            "vix_adjustment": vix_adjustment,
                            "_df": df,
                        }

                    except (ConnectionError, TimeoutError) as e:
                        logger.warning(f"Network error scanning {symbol}: {e}")
                    except (ValueError, KeyError, IndexError) as e:
                        logger.warning(f"Data error scanning {symbol}: {e}")
                    except Exception as e:
                        logger.error(
                            f"Unexpected error scanning {symbol}: {type(e).__name__}: {e}"
                        )

    # =========================================================================
    # MAIN CYCLE
    # =========================================================================

    def run_cycle(self) -> None:
        """Run one trading cycle."""
        # PERF FIX #3: Clear VIX cache at start of cycle
        # HIGH-V3-NEW-1 FIX: Thread-safe cache reset
        with self._vix_cache_lock:
            self._cycle_vix_cache = None

        # Update regime (SPY global)
        regime = self.regime_detector.get_full_regime()
        self.current_regime = regime.trend_regime.value  # BULL, BEAR, SIDEWAYS

        # Update crypto regime (BTC - independent from SPY)
        try:
            crypto_regime, _ = self.sector_regime.get_sector_regime("BTC-USD")
            self.crypto_regime = crypto_regime.value
        except Exception as e:
            logger.warning(f"Error getting crypto regime: {e}")
            self.crypto_regime = "N/A"

        # Close US positions before market close
        if self._should_close_us_positions():
            self._close_us_positions()

        # Check sector movements
        self._check_sector_movements()

        # Process manual close requests from Telegram
        self._process_close_requests()

        # Update existing positions (both portfolios)
        self._update_all_positions()

        # Check kill switch - if paused, skip new entries but still manage positions
        if check_kill_switch():
            logger.info(
                "Kill switch active (STOP_TRADING file exists) - skipping new entries"
            )
            self.save_state()
            return

        # Scan for new signals (STREAMING: processes as generated)
        # Collect signals from generator for prioritization and display
        signals = list(self.scan_for_signals())
        logger.info(f"⚡ Scan complete: {len(signals)} signals generated")

        # D1: Prioritize signals by score first, then sector momentum as tiebreaker
        # FIX (2026-01-22): Score-first sorting ensures strongest signals (NNDM +72) get
        # processed before weaker ones (TRX +2), preventing missed opportunities
        if signals:
            sector_ranker = get_sector_ranker()
            # Add _sector_rank to each signal (but don't use its sorting)
            for sig in signals:
                sig["_sector_rank"] = sector_ranker.get_sector_rank(sig["symbol"])
            # Sort by: abs(score) descending, then sector_rank ascending (as tiebreaker)
            signals = sorted(
                signals,
                key=lambda x: (-abs(x.get("score", 0)), x.get("_sector_rank", 999)),
            )
            logger.debug(
                f"Signals prioritized by score (sector tiebreaker): {[(s['symbol'], s.get('score', 0)) for s in signals[:5]]}"
            )

        # Save scanned signals for Telegram display
        self._save_signals(signals)

        # Process signals for all portfolios
        for sig in signals:
            symbol = sig["symbol"]
            score = sig.get("score", 0)
            quality = sig.get("entry_quality", "")
            direction = sig.get("direction", "long")

            # Log the signal
            self._log_decision(
                "SIGNAL",
                "BOTH",
                symbol,
                score=score,
                quality=quality,
                direction=direction,
                price=sig.get("entry_price", 0),
            )

            # REMOVED (2026-01-22): AGGRESSIVE entry - portfolio eliminated

            # Try conservative entry
            can_con, reason_con = self._can_enter_conservative(sig, self.conservative)
            if can_con:
                pos = self._enter_position(self.conservative, sig)
                if pos:
                    logger.info(
                        f"[CON] ENTER {symbol} {pos.direction.upper()} @ ${pos.entry_price:.4f}"
                    )
                    # Save state BEFORE notification so /status shows current data
                    self.save_state()
                    add_entry_notification(
                        "CONSERVATIVE",
                        symbol,
                        pos.entry_price,
                        pos.shares,
                        pos.direction,
                        pos.stop_loss,
                        target=pos.target,
                        score=score,
                        risk_reward=sig.get("risk_reward", 0),
                    )
                    self._log_decision(
                        "ENTER",
                        "CON",
                        symbol,
                        score=score,
                        quality=quality,
                        direction=direction,
                        price=pos.entry_price,
                        shares=pos.shares,
                        stop_loss=pos.stop_loss,
                        target=pos.target,
                    )
            else:
                self._log_decision(
                    "SKIP",
                    "CON",
                    symbol,
                    score=score,
                    quality=quality,
                    reason=reason_con,
                )

            # PERF FIX #1: Use cached DataFrame from scanning (stored as '_df')
            df = sig.get("_df")
            if df is None:
                # Fallback: fetch if not cached (shouldn't happen normally)
                timeframe = sig.get("timeframe", "5m")
                period = "60d" if timeframe in ["4h", "1h"] else "5d"
                df = self._fetch_data(symbol, period=period, interval=timeframe)
                logger.debug(
                    f"Had to re-fetch DataFrame for {symbol} - missing from signal cache"
                )

            # Try HYBRID entry (CARVER for stocks, SMART for crypto)
            is_crypto = symbol.endswith("-USD")
            can_hybrid, reason_hybrid = self._can_enter_hybrid(sig, self.hybrid, df)
            if can_hybrid:
                # Use CARVER sizing for stocks (ATR-based), SMART sizing for crypto
                if is_crypto:
                    pos = self._enter_position(
                        self.hybrid, sig, use_smart_sizing=SMART_DYNAMIC_SIZING
                    )
                else:
                    pos = self._enter_position(
                        self.hybrid, sig, use_carver_sizing=True, df=df
                    )
                if pos:
                    sizing_type = "SMART" if is_crypto else "CARVER"
                    logger.info(
                        f"[HYBRID] ENTER {symbol} {pos.direction.upper()} @ ${pos.entry_price:.4f} ({sizing_type})"
                    )
                    # Save state BEFORE notification so /status shows current data
                    self.save_state()
                    add_entry_notification(
                        "HYBRID",
                        symbol,
                        pos.entry_price,
                        pos.shares,
                        pos.direction,
                        pos.stop_loss,
                        target=pos.target,
                        score=score,
                        risk_reward=sig.get("risk_reward", 0),
                    )
                    self._log_decision(
                        "ENTER",
                        "HYBRID",
                        symbol,
                        score=score,
                        quality=quality,
                        direction=direction,
                        price=pos.entry_price,
                        shares=pos.shares,
                        stop_loss=pos.stop_loss,
                        target=pos.target,
                        sizing_type=sizing_type,
                    )
            else:
                self._log_decision(
                    "SKIP",
                    "HYBRID",
                    symbol,
                    score=score,
                    quality=quality,
                    reason=reason_hybrid,
                )

            can_smart, reason_smart = self._can_enter_smart(sig, self.smart, df)
            if can_smart:
                # A5: Dynamic position sizing (config-driven, disabled by default)
                pos = self._enter_position(
                    self.smart, sig, use_smart_sizing=SMART_DYNAMIC_SIZING
                )
                if pos:
                    logger.info(
                        f"[SMART] ENTER {symbol} {pos.direction.upper()} @ ${pos.entry_price:.4f} (score={score})"
                    )
                    # Save state BEFORE notification so /status shows current data
                    self.save_state()
                    add_entry_notification(
                        "SMART",
                        symbol,
                        pos.entry_price,
                        pos.shares,
                        pos.direction,
                        pos.stop_loss,
                        target=pos.target,
                        score=score,
                        risk_reward=sig.get("risk_reward", 0),
                    )
                    self._log_decision(
                        "ENTER",
                        "SMART",
                        symbol,
                        score=score,
                        quality=quality,
                        direction=direction,
                        price=pos.entry_price,
                        shares=pos.shares,
                        stop_loss=pos.stop_loss,
                        target=pos.target,
                        volume_ratio=sig.get("volume_ratio", 1.0),
                    )
            else:
                self._log_decision(
                    "SKIP",
                    "SMART",
                    symbol,
                    score=score,
                    quality=quality,
                    reason=reason_smart,
                )

            # Try CARVER entry (volatility targeting + Kelly + transitions)
            can_carver, reason_carver = self._can_enter_carver(sig, self.carver, df)
            if can_carver:
                # Use CARVER sizing: ATR-based + Kelly + Transition multipliers
                pos = self._enter_position(
                    self.carver, sig, use_carver_sizing=True, df=df
                )
                if pos:
                    trans_state = self._get_regime_transition_state(df)
                    kelly = self._calculate_kelly_fraction(self.carver.trades)
                    logger.info(
                        f"[CARVER] ENTER {symbol} {pos.direction.upper()} @ ${pos.entry_price:.4f} (kelly={kelly:.3f}, state={trans_state})"
                    )
                    # Save state BEFORE notification so /status shows current data
                    self.save_state()
                    add_entry_notification(
                        "CARVER",
                        symbol,
                        pos.entry_price,
                        pos.shares,
                        pos.direction,
                        pos.stop_loss,
                        target=pos.target,
                        score=score,
                        risk_reward=sig.get("risk_reward", 0),
                    )
                    self._log_decision(
                        "ENTER",
                        "CARVER",
                        symbol,
                        score=score,
                        quality=quality,
                        direction=direction,
                        price=pos.entry_price,
                        shares=pos.shares,
                        stop_loss=pos.stop_loss,
                        target=pos.target,
                        kelly_fraction=kelly,
                        transition_state=trans_state,
                    )
            else:
                self._log_decision(
                    "SKIP",
                    "CARVER",
                    symbol,
                    score=score,
                    quality=quality,
                    reason=reason_carver,
                )

            # Try MAX entry (CPCV-optimized differentiated crypto/stock parameters)
            can_max, reason_max = self._can_enter_max(sig, self.max, df)
            if can_max:
                # Use CARVER sizing for MAX (ATR-based + Kelly)
                pos = self._enter_position(self.max, sig, use_carver_sizing=True, df=df)
                if pos:
                    kelly = self._calculate_kelly_fraction(self.max.trades)
                    asset_type = "crypto" if symbol.endswith("-USD") else "stock"
                    logger.info(
                        f"[MAX] ENTER {symbol} {pos.direction.upper()} @ ${pos.entry_price:.4f} (kelly={kelly:.3f}, {asset_type})"
                    )
                    # Save state BEFORE notification so /status shows current data
                    self.save_state()
                    add_entry_notification(
                        "MAX",
                        symbol,
                        pos.entry_price,
                        pos.shares,
                        pos.direction,
                        pos.stop_loss,
                        target=pos.target,
                        score=score,
                        risk_reward=sig.get("risk_reward", 0),
                    )
                    self._log_decision(
                        "ENTER",
                        "MAX",
                        symbol,
                        score=score,
                        quality=quality,
                        direction=direction,
                        price=pos.entry_price,
                        shares=pos.shares,
                        stop_loss=pos.stop_loss,
                        target=pos.target,
                        kelly_fraction=kelly,
                        asset_type=asset_type,
                    )
            else:
                self._log_decision(
                    "SKIP",
                    "MAX",
                    symbol,
                    score=score,
                    quality=quality,
                    reason=reason_max,
                )
            # REMOVED (2026-01-22): REDDIT entry - portfolio eliminated

        # Save state
        self.save_state()
        self.last_scan_time = datetime.now()

    def _get_portfolio_tag(self, portfolio: Portfolio) -> str:
        """Get short tag for portfolio name."""
        return {
            "conservative": "CON",
            "hybrid": "HYB",
            "smart": "SMT",
            "carver": "CVR",
            "max": "MAX",
        }.get(portfolio.name, portfolio.name.upper())

    def _process_close_requests(self) -> None:
        """Process manual close requests from Telegram with file locking."""
        close_file = Path(__file__).parent / "data" / "close_requests.json"
        if not close_file.exists():
            return

        try:
            # Use file locking to prevent race with Telegram daemon
            lock_file = close_file.with_suffix(".json.lock")
            from contextlib import nullcontext

            lock = (
                filelock.FileLock(lock_file, timeout=5)
                if FILE_LOCK_AVAILABLE
                else nullcontext()
            )

            with lock:
                requests = json.loads(close_file.read_text(encoding="utf-8"))
                if not requests:
                    return

                processed = []
                # 5 portfolios (2026-01-22: AGG and REDDIT eliminated)
                portfolio_map = {
                    "conservative": self.conservative,
                    "hybrid": self.hybrid,
                    "smart": self.smart,
                    "carver": self.carver,
                }

                for req in requests:
                    symbol = req.get("symbol")
                    portfolio_name = req.get("portfolio")
                    portfolio = portfolio_map.get(portfolio_name)

                    if not portfolio or not symbol:
                        processed.append(req)  # Invalid request, remove it
                        continue

                    if symbol in portfolio.positions:
                        price = self._get_current_price(symbol)
                        if price is not None:  # HIGH-V3-H3 FIX: handle price=0.0
                            trade = self._exit_position(
                                portfolio, symbol, "MANUAL_TELEGRAM", price
                            )
                            if trade:
                                tag = self._get_portfolio_tag(portfolio)
                                emoji = "WIN" if trade.pnl > 0 else "LOSS"
                                logger.info(
                                    f"[{tag}] MANUAL CLOSE {symbol} - ${trade.pnl:+.2f} ({emoji})"
                                )
                                add_manual_close_notification(tag, symbol, trade.pnl)
                                self._log_decision(
                                    "EXIT",
                                    tag,
                                    symbol,
                                    reason="MANUAL_TELEGRAM",
                                    pnl=trade.pnl,
                                    pnl_pct=trade.pnl_pct,
                                    entry_price=trade.entry_price,
                                    exit_price=trade.exit_price,
                                )
                    else:
                        # MEDIUM-3 FIX (2026-01-20): Log when position not found (may have been closed by stop)
                        tag = self._get_portfolio_tag(portfolio)
                        logger.warning(
                            f"[{tag}] Close request for {symbol} but position not found (may have been closed by stop)"
                        )
                    processed.append(req)

                # Clear processed requests
                remaining = [r for r in requests if r not in processed]
                close_file.write_text(json.dumps(remaining, indent=2), encoding="utf-8")

        except Exception as e:
            if FILE_LOCK_AVAILABLE and isinstance(e, filelock.Timeout):
                logger.warning(
                    "Could not acquire lock for close_requests.json - will retry next cycle"
                )
            else:
                logger.error(f"Error processing close requests: {e}")

    def _update_all_positions(self) -> None:
        """Update all positions in all portfolios."""
        # BUG FIX: Exclude self.smart and self.hybrid from first loop - they have dedicated processing below
        for portfolio in [self.conservative, self.carver]:
            # ALL portfolios use calendar-based exits (EOD_CLOSE)
            use_calendar = True
            for symbol in list(portfolio.positions.keys()):
                price = self._get_current_price(symbol)
                if price is None:
                    continue

                position = portfolio.positions[symbol]
                exit_reason, exit_price = self._update_position(
                    position, price, use_calendar=use_calendar
                )

                if exit_reason:
                    # Signal-aware trailing V1: Try to reset instead of exit
                    if self._try_signal_aware_reset(
                        portfolio, symbol, position, exit_reason
                    ):
                        continue  # V1 reset succeeded, don't exit
                    # Signal-aware trailing V2: Try to hold (no opposing signal)
                    if self._try_signal_aware_hold_v2(
                        portfolio, symbol, position, exit_reason
                    ):
                        continue  # V2 hold succeeded, don't exit

                    trade = self._exit_position(
                        portfolio, symbol, exit_reason, exit_price
                    )
                    if trade:
                        # B2: Update cooling period based on trade result
                        self._update_cooling_period(portfolio, trade)
                        tag = self._get_portfolio_tag(portfolio)
                        emoji = "WIN" if trade.pnl > 0 else "LOSS"
                        logger.info(
                            f"[{tag}] EXIT {symbol} - {exit_reason} - ${trade.pnl:+.2f} ({emoji})"
                        )
                        # Save state BEFORE notification so /status shows current data
                        self.save_state()
                        add_exit_notification(
                            portfolio.name.upper(),
                            symbol,
                            trade.pnl,
                            trade.pnl_pct,
                            exit_reason,
                            trade.entry_price,
                            trade.exit_price,
                            trade.direction,
                            entry_time=trade.entry_time.isoformat()
                            if trade.entry_time
                            else "",
                        )
                        self._log_decision(
                            "EXIT",
                            tag,
                            symbol,
                            reason=exit_reason,
                            pnl=trade.pnl,
                            pnl_pct=trade.pnl_pct,
                            entry_price=trade.entry_price,
                            exit_price=trade.exit_price,
                            duration_mins=int(
                                (trade.exit_time - trade.entry_time).total_seconds()
                                / 60
                            ),
                        )

        # Update HYBRID portfolio with special exit logic (SMART exits for crypto only)
        for symbol in list(self.hybrid.positions.keys()):
            if symbol not in self.hybrid.positions:
                continue

            price = self._get_current_price(symbol)
            if price is None:
                continue

            position = self.hybrid.positions[symbol]

            # Check HYBRID-specific exits (A1/A4 for crypto positions only)
            hybrid_exit = self._check_hybrid_exits(symbol, position, price)
            if hybrid_exit:
                trade = self._exit_position(self.hybrid, symbol, hybrid_exit)
                if trade:
                    self._update_cooling_period(self.hybrid, trade)
                    emoji = "WIN" if trade.pnl > 0 else "LOSS"
                    logger.info(
                        f"[HYBRID] EXIT {symbol} - {hybrid_exit} - ${trade.pnl:+.2f} ({emoji})"
                    )
                    # Save state BEFORE notification so /status shows current data
                    self.save_state()
                    add_exit_notification(
                        "HYBRID",
                        symbol,
                        trade.pnl,
                        trade.pnl_pct,
                        hybrid_exit,
                        trade.entry_price,
                        trade.exit_price,
                        trade.direction,
                        entry_time=trade.entry_time.isoformat()
                        if trade.entry_time
                        else "",
                    )
                    self._log_decision(
                        "EXIT",
                        "HYBRID",
                        symbol,
                        reason=hybrid_exit,
                        pnl=trade.pnl,
                        pnl_pct=trade.pnl_pct,
                        entry_price=trade.entry_price,
                        exit_price=trade.exit_price,
                        duration_mins=int(
                            (trade.exit_time - trade.entry_time).total_seconds() / 60
                        ),
                    )
                continue

            # Standard position update (stop loss, trailing, target)
            # HYBRID uses calendar-based exits
            exit_reason, exit_price = self._update_position(
                position, price, use_calendar=True
            )
            if exit_reason:
                # Signal-aware trailing V1: Try to reset instead of exit
                if self._try_signal_aware_reset(
                    self.hybrid, symbol, position, exit_reason
                ):
                    continue  # V1 reset succeeded, don't exit
                # Signal-aware trailing V2: Try to hold (no opposing signal)
                if self._try_signal_aware_hold_v2(
                    self.hybrid, symbol, position, exit_reason
                ):
                    continue  # V2 hold succeeded, don't exit

                trade = self._exit_position(
                    self.hybrid, symbol, exit_reason, exit_price
                )
                if trade:
                    self._update_cooling_period(self.hybrid, trade)
                    emoji = "WIN" if trade.pnl > 0 else "LOSS"
                    logger.info(
                        f"[HYBRID] EXIT {symbol} - {exit_reason} - ${trade.pnl:+.2f} ({emoji})"
                    )
                    # Save state BEFORE notification so /status shows current data
                    self.save_state()
                    add_exit_notification(
                        "HYBRID",
                        symbol,
                        trade.pnl,
                        trade.pnl_pct,
                        exit_reason,
                        trade.entry_price,
                        trade.exit_price,
                        trade.direction,
                        entry_time=trade.entry_time.isoformat()
                        if trade.entry_time
                        else "",
                    )
                    self._log_decision(
                        "EXIT",
                        "HYBRID",
                        symbol,
                        reason=exit_reason,
                        pnl=trade.pnl,
                        pnl_pct=trade.pnl_pct,
                        entry_price=trade.entry_price,
                        exit_price=trade.exit_price,
                        duration_mins=int(
                            (trade.exit_time - trade.entry_time).total_seconds() / 60
                        ),
                    )

        # Update SMART portfolio with A1/A4 special exit logic
        for symbol in list(self.smart.positions.keys()):
            # BUG FIX: Check if position still exists (may have been exited in first loop)
            if symbol not in self.smart.positions:
                continue

            price = self._get_current_price(symbol)
            if price is None:
                continue

            position = self.smart.positions[symbol]

            # First check SMART-specific exits (A1: partial profit, A4: time exit)
            smart_exit = self._check_smart_exits(symbol, position, price)
            if smart_exit:
                trade = self._exit_position(self.smart, symbol, smart_exit)
                if trade:
                    self._update_cooling_period(self.smart, trade)
                    emoji = "WIN" if trade.pnl > 0 else "LOSS"
                    logger.info(
                        f"[SMART] EXIT {symbol} - {smart_exit} - ${trade.pnl:+.2f} ({emoji})"
                    )
                    # Save state BEFORE notification so /status shows current data
                    self.save_state()
                    add_exit_notification(
                        "SMART",
                        symbol,
                        trade.pnl,
                        trade.pnl_pct,
                        smart_exit,
                        trade.entry_price,
                        trade.exit_price,
                        trade.direction,
                        entry_time=trade.entry_time.isoformat()
                        if trade.entry_time
                        else "",
                    )
                    self._log_decision(
                        "EXIT",
                        "SMART",
                        symbol,
                        reason=smart_exit,
                        pnl=trade.pnl,
                        pnl_pct=trade.pnl_pct,
                        entry_price=trade.entry_price,
                        exit_price=trade.exit_price,
                        duration_mins=int(
                            (trade.exit_time - trade.entry_time).total_seconds() / 60
                        ),
                    )
                continue

            # Standard position update (stop loss, trailing, target)
            # SMART uses calendar-based exits like CONSERVATIVE
            exit_reason, exit_price = self._update_position(
                position, price, use_calendar=True
            )
            if exit_reason:
                # Signal-aware trailing V1: Try to reset instead of exit
                if self._try_signal_aware_reset(
                    self.smart, symbol, position, exit_reason
                ):
                    continue  # V1 reset succeeded, don't exit
                # Signal-aware trailing V2: Try to hold (no opposing signal)
                if self._try_signal_aware_hold_v2(
                    self.smart, symbol, position, exit_reason
                ):
                    continue  # V2 hold succeeded, don't exit

                trade = self._exit_position(self.smart, symbol, exit_reason, exit_price)
                if trade:
                    self._update_cooling_period(self.smart, trade)
                    emoji = "WIN" if trade.pnl > 0 else "LOSS"
                    logger.info(
                        f"[SMART] EXIT {symbol} - {exit_reason} - ${trade.pnl:+.2f} ({emoji})"
                    )
                    # Save state BEFORE notification so /status shows current data
                    self.save_state()
                    add_exit_notification(
                        "SMART",
                        symbol,
                        trade.pnl,
                        trade.pnl_pct,
                        exit_reason,
                        trade.entry_price,
                        trade.exit_price,
                        trade.direction,
                        entry_time=trade.entry_time.isoformat()
                        if trade.entry_time
                        else "",
                    )
                    self._log_decision(
                        "EXIT",
                        "SMART",
                        symbol,
                        reason=exit_reason,
                        pnl=trade.pnl,
                        pnl_pct=trade.pnl_pct,
                        entry_price=trade.entry_price,
                        exit_price=trade.exit_price,
                        duration_mins=int(
                            (trade.exit_time - trade.entry_time).total_seconds() / 60
                        ),
                    )

        # Update MAX portfolio with differentiated crypto/stock exit logic
        for symbol in list(self.max.positions.keys()):
            # Check if position still exists (may have been exited in first loop)
            if symbol not in self.max.positions:
                continue

            price = self._get_current_price(symbol)
            if price is None:
                continue

            position = self.max.positions[symbol]

            # First check MAX-specific exits (partial profit, time exit - differentiated)
            max_exit = self._check_max_exits(symbol, position, price)
            if max_exit:
                trade = self._exit_position(self.max, symbol, max_exit)
                if trade:
                    self._update_cooling_period(self.max, trade)
                    emoji = "WIN" if trade.pnl > 0 else "LOSS"
                    logger.info(
                        f"[MAX] EXIT {symbol} - {max_exit} - ${trade.pnl:+.2f} ({emoji})"
                    )
                    # Save state BEFORE notification so /status shows current data
                    self.save_state()
                    add_exit_notification(
                        "MAX",
                        symbol,
                        trade.pnl,
                        trade.pnl_pct,
                        max_exit,
                        trade.entry_price,
                        trade.exit_price,
                        trade.direction,
                        entry_time=trade.entry_time.isoformat()
                        if trade.entry_time
                        else "",
                    )
                    self._log_decision(
                        "EXIT",
                        "MAX",
                        symbol,
                        reason=max_exit,
                        pnl=trade.pnl,
                        pnl_pct=trade.pnl_pct,
                        entry_price=trade.entry_price,
                        exit_price=trade.exit_price,
                        duration_mins=int(
                            (trade.exit_time - trade.entry_time).total_seconds() / 60
                        ),
                    )
                continue

            # Standard position update (stop loss, trailing, target)
            # MAX uses calendar-based exits
            exit_reason, exit_price = self._update_position(
                position, price, use_calendar=True
            )
            if exit_reason:
                # Signal-aware trailing V1: Try to reset instead of exit
                if self._try_signal_aware_reset(
                    self.max, symbol, position, exit_reason
                ):
                    continue  # V1 reset succeeded, don't exit
                # Signal-aware trailing V2: Try to hold (no opposing signal)
                if self._try_signal_aware_hold_v2(
                    self.max, symbol, position, exit_reason
                ):
                    continue  # V2 hold succeeded, don't exit

                trade = self._exit_position(self.max, symbol, exit_reason, exit_price)
                if trade:
                    self._update_cooling_period(self.max, trade)
                    emoji = "WIN" if trade.pnl > 0 else "LOSS"
                    logger.info(
                        f"[MAX] EXIT {symbol} - {exit_reason} - ${trade.pnl:+.2f} ({emoji})"
                    )
                    # Save state BEFORE notification so /status shows current data
                    self.save_state()
                    add_exit_notification(
                        "MAX",
                        symbol,
                        trade.pnl,
                        trade.pnl_pct,
                        exit_reason,
                        trade.entry_price,
                        trade.exit_price,
                        trade.direction,
                        entry_time=trade.entry_time.isoformat()
                        if trade.entry_time
                        else "",
                    )
                    self._log_decision(
                        "EXIT",
                        "MAX",
                        symbol,
                        reason=exit_reason,
                        pnl=trade.pnl,
                        pnl_pct=trade.pnl_pct,
                        entry_price=trade.entry_price,
                        exit_price=trade.exit_price,
                        duration_mins=int(
                            (trade.exit_time - trade.entry_time).total_seconds() / 60
                        ),
                    )

    def _close_us_positions(self) -> None:
        """Close stock positions before market close (multi-market aware).

        M-DOC FIX (2026-01-24): Updated for 4-portfolio architecture.
        Update (2026-01-31): Now multi-market aware for overnight holding.

        With overnight holding enabled (2026-01-31):
        - Friday only: Close stocks when their market's close window is reached
        - Uses FRIDAY_CLOSE exit reason
        - Each market has its own close time (US 15:30, UK 16:00, etc.)
        - Mon-Thu: All stocks held overnight

        With overnight holding disabled (legacy):
        - Daily: Close US stocks at 3:50 PM ET
        - Uses US_MARKET_CLOSE exit reason

        The other portfolios (HYBRID/CARVER) get EOD_CLOSE via _update_position().
        """
        oh_cfg = _cfg._raw.get("overnight_holding", {})
        overnight_enabled = oh_cfg.get("enabled", False)

        # CONSERVATIVE, SMART, and MAX use proactive exits
        for portfolio in [self.conservative, self.smart, self.max]:
            for symbol in list(portfolio.positions.keys()):
                # Skip crypto (handled separately)
                if self._is_crypto(symbol):
                    continue

                should_close = False
                exit_reason = "US_MARKET_CLOSE"  # Default legacy

                if overnight_enabled:
                    # Multi-market Friday close check
                    should_close, reason = self._should_close_position_friday(symbol)
                    if should_close:
                        exit_reason = "FRIDAY_CLOSE"
                else:
                    # Legacy: Only close US stocks
                    should_close = self._is_us_stock(symbol)

                if should_close:
                    trade = self._exit_position(portfolio, symbol, exit_reason)
                    if trade:
                        # B2: Update cooling period based on trade result
                        self._update_cooling_period(portfolio, trade)
                        tag = self._get_portfolio_tag(portfolio)
                        logger.info(
                            f"[{tag}] {exit_reason} {symbol} - ${trade.pnl:+.2f}"
                        )
                        add_exit_notification(
                            portfolio.name.upper(),
                            symbol,
                            trade.pnl,
                            trade.pnl_pct,
                            exit_reason,
                            trade.entry_price,
                            trade.exit_price,
                            trade.direction,
                            entry_time=trade.entry_time.isoformat()
                            if trade.entry_time
                            else "",
                        )
                        self._log_decision(
                            "EXIT",
                            tag,
                            symbol,
                            reason=exit_reason,
                            pnl=trade.pnl,
                            pnl_pct=trade.pnl_pct,
                            entry_price=trade.entry_price,
                            exit_price=trade.exit_price,
                        )

    def _check_sector_movements(self) -> None:
        """Check for sector movements and exit early if needed.

        Uses HybridFetcher for consistent timeout handling.
        """
        # Config: sector exit min profit (default 2.0%)
        sector_exit_min_profit = _cfg._raw.get("defaults", {}).get(
            "sector_exit_min_profit_pct", 2.0
        )

        for portfolio in [
            self.conservative,
            self.hybrid,
            self.smart,
            self.carver,
            self.max,
        ]:
            for symbol in list(portfolio.positions.keys()):
                if symbol not in SECTOR_CORRELATIONS:
                    continue

                position = portfolio.positions[symbol]
                sector_info = SECTOR_CORRELATIONS[symbol]
                underlying = sector_info["underlying"]
                correlation = sector_info["correlation"]

                try:
                    # Use HybridFetcher instead of direct yf.Ticker for consistent timeout
                    hist = self._data_fetcher.fetch(
                        underlying, interval="5m", period="1d"
                    )
                    if hist is None or hist.empty:
                        continue

                    # H4-V3 FIX: Verify at least 2 rows exist before iloc access
                    if len(hist) < 2:
                        continue

                    # Handle column names (lowercase from HybridFetcher)
                    open_col = "open" if "open" in hist.columns else "Open"
                    close_col = "close" if "close" in hist.columns else "Close"

                    open_price = float(hist[open_col].iloc[0])
                    current_price = float(hist[close_col].iloc[-1])

                    # Validate prices before division
                    if open_price <= 0:
                        logger.warning(
                            f"Invalid open price for {underlying}: {open_price}"
                        )
                        continue

                    change_pct = ((current_price - open_price) / open_price) * 100

                    # Check if sector moving against us
                    is_long = position.direction == "long"
                    threshold = _cfg.sector_move_threshold
                    move_against = (
                        (is_long and correlation == -1 and change_pct > threshold)
                        or (is_long and correlation == 1 and change_pct < -threshold)
                        or (
                            not is_long
                            and correlation == -1
                            and change_pct < -threshold
                        )
                        or (not is_long and correlation == 1 and change_pct > threshold)
                    )

                    if move_against:
                        pnl_pct = position.get_pnl_pct(position.current_price)
                        if pnl_pct < sector_exit_min_profit:
                            trade = self._exit_position(
                                portfolio, symbol, f"SECTOR_MOVE:{underlying}"
                            )
                            if trade:
                                # B2: Update cooling period based on trade result
                                self._update_cooling_period(portfolio, trade)
                                tag = self._get_portfolio_tag(portfolio)
                                logger.warning(
                                    f"[{tag}] SECTOR EXIT {symbol} - {underlying} {change_pct:+.1f}%"
                                )
                                add_exit_notification(
                                    portfolio.name.upper(),
                                    symbol,
                                    trade.pnl,
                                    trade.pnl_pct,
                                    f"SECTOR_MOVE:{underlying}",
                                    trade.entry_price,
                                    trade.exit_price,
                                    trade.direction,
                                    entry_time=trade.entry_time.isoformat()
                                    if trade.entry_time
                                    else "",
                                )
                                self._log_decision(
                                    "EXIT",
                                    tag,
                                    symbol,
                                    reason=f"SECTOR_MOVE:{underlying}",
                                    sector_change_pct=change_pct,
                                    pnl=trade.pnl,
                                    pnl_pct=trade.pnl_pct,
                                )

                except (ConnectionError, TimeoutError) as e:
                    logger.warning(f"Network error checking sector {underlying}: {e}")
                except (ValueError, KeyError, IndexError) as e:
                    logger.warning(f"Data error checking sector {underlying}: {e}")
                except Exception as e:
                    logger.error(
                        f"Unexpected error checking sector {underlying}: {type(e).__name__}: {e}"
                    )

    # =========================================================================
    # STATUS
    # =========================================================================

    def print_status(self) -> None:
        """Print status of all portfolios."""
        print("\n" + "=" * 70)
        print("PAPER TRADER V3 - FOUR PORTFOLIO STATUS")
        print("=" * 70)

        for portfolio in [
            self.conservative,
            self.hybrid,
            self.smart,
            self.carver,
            self.max,
        ]:
            data = portfolio.to_dict()
            name = {
                "conservative": "CONSERVATIVE",
                "hybrid": "HYBRID",
                "smart": "SMART",
                "carver": "CARVER",
                "max": "MAX",
            }.get(portfolio.name, portfolio.name.upper())

            print(f"\n[{name}]")
            print(f"  Equity: ${data['equity']:,.2f}")
            print(f"  Cash: ${data['cash']:,.2f}")
            print(f"  P&L: ${data['total_pnl']:+,.2f} ({data['pnl_pct']:+.2f}%)")
            print(
                f"  Trades: {data['total_trades']} (W:{data['wins']} L:{data['losses']})"
            )
            print(f"  Win Rate: {data['win_rate']:.1f}%")
            print(f"  Positions: {data['open_positions']}")
            for p in data["position_details"]:
                print(
                    f"    {p['symbol']}: {p['direction'].upper()} @ ${p['entry_price']:.4f} -> ${p['current_price']:.4f} (${p['pnl']:+.2f})"
                )

        print(f"\nRegime: {self.current_regime}")
        print("=" * 70)

    # =========================================================================
    # MAIN LOOP
    # =========================================================================

    def run(self, interval: int = 300) -> None:
        """Main trading loop with graceful shutdown handling."""
        # Global declarations for config hot-reload
        global \
            _cfg, \
            MAX_POSITIONS, \
            MAX_STOCK_POSITIONS, \
            MAX_CRYPTO_POSITIONS, \
            MAX_US_STOCK_POSITIONS, \
            MAX_INTERNATIONAL_POSITIONS
        global \
            MAX_POSITION_PCT, \
            BREAKEVEN_PCT, \
            ATR_TRAIL_STOCK, \
            ATR_TRAIL_CRYPTO, \
            ATR_TRAIL_LEVERAGED, \
            CRYPTO_MAX_HOLD_HOURS
        global DAILY_LOSS_LIMIT_PCT, EMERGENCY_DRAWDOWN_PCT
        global \
            SIGNAL_AWARE_TRAILING_ENABLED, \
            SIGNAL_AWARE_PORTFOLIOS, \
            SIGNAL_AWARE_MAX_RESETS
        global SIGNAL_AWARE_COOLDOWN_MINUTES, SIGNAL_AWARE_MIN_SCORE
        # Tiered trailing globals (for hot-reload)
        global \
            TIERED_TRAILING_ENABLED, \
            TIERED_TIER1_PROFIT_PCT, \
            TIERED_TIER1_MULTIPLIER, \
            TIERED_TIER2_PROFIT_PCT, \
            TIERED_TIER2_MULTIPLIER
        # Signal-aware V2 globals (for hot-reload)
        global \
            SIGNAL_AWARE_V2_ENABLED, \
            SIGNAL_AWARE_V2_PORTFOLIOS, \
            SIGNAL_AWARE_V2_MAX_HOLDS, \
            SIGNAL_AWARE_V2_COOLDOWN_MINUTES, \
            SIGNAL_AWARE_V2_MIN_OPPOSING_SCORE

        # Shutdown flag for graceful termination
        self._shutdown_requested = False

        def handle_shutdown(signum, frame):
            """Handle SIGTERM/SIGINT for graceful shutdown."""
            sig_name = signal.Signals(signum).name
            logger.info(f"Received {sig_name}, initiating graceful shutdown...")
            self._shutdown_requested = True

        # Register signal handlers
        signal.signal(signal.SIGTERM, handle_shutdown)
        signal.signal(signal.SIGINT, handle_shutdown)

        # Register atexit handler for extra safety
        def cleanup():
            if hasattr(self, "_cleanup_done") and self._cleanup_done:
                return
            logger.info("Atexit cleanup running...")
            self.save_state()
            write_heartbeat(
                "stopped",
                self.conservative,
                self.hybrid,
                self.smart,
                self.carver,
                self.max,
            )

        atexit.register(cleanup)

        logger.info("=" * 50)
        logger.info("PAPER TRADER V3 STARTING")
        logger.info("=" * 50)
        logger.info(f"Scan interval: {interval}s")
        logger.info(f"Kill switch: {KILL_SWITCH_FILE}")
        logger.info("=" * 50)

        self.telegram.send(
            "<b>TRADEBOT V3 STARTED</b>\n\nFive portfolios: CONSERVATIVE vs HYBRID vs SMART vs CARVER vs MAX"
        )

        # FIX (2026-01-23): Use time_module to avoid scope conflicts
        import time as time_module

        # Initial heartbeat
        write_heartbeat(
            "starting",
            self.conservative,
            self.hybrid,
            self.smart,
            self.carver,
            self.max,
        )

        last_heartbeat = time_module.time()
        last_cleanup = time_module.time()
        last_config_check = time_module.time()
        cycle_count = 0

        # BUG FIX (2026-01-19): Circuit breaker for consecutive errors
        # If too many errors occur in a row, halt and alert
        consecutive_errors = 0
        MAX_CONSECUTIVE_ERRORS = 5

        # F2: Initialize config watcher for hot-reload
        config_watcher = ConfigWatcher()
        CONFIG_CHECK_INTERVAL = (
            _cfg.timing.config_check_interval_seconds
        )  # From config.yaml

        try:
            while not self._shutdown_requested:
                cycle_count += 1

                # Kill switch check
                if KILL_SWITCH_FILE.exists():
                    logger.warning("KILL SWITCH ACTIVE")
                    write_heartbeat(
                        "paused",
                        self.conservative,
                        self.hybrid,
                        self.smart,
                        self.carver,
                        self.max,
                    )
                    time.sleep(KILL_SWITCH_SLEEP_SECONDS)
                    continue

                # B5: Emergency drawdown halt check
                if self._check_emergency_halt():
                    logger.warning(
                        "Emergency halt triggered - waiting for manual intervention"
                    )
                    write_heartbeat(
                        "emergency_halt",
                        self.conservative,
                        self.hybrid,
                        self.smart,
                        self.carver,
                        self.max,
                    )
                    time.sleep(EMERGENCY_HALT_SLEEP_SECONDS)
                    continue

                # F2: Check for config changes every 5 minutes
                if time_module.time() - last_config_check >= CONFIG_CHECK_INTERVAL:
                    if config_watcher.check_and_reload():
                        logger.info("Config reloaded - new settings active")
                        # Update module-level config references (globals declared at function start)
                        _cfg = get_config(reload=True)
                        MAX_POSITIONS = _cfg.positions.max_total
                        MAX_STOCK_POSITIONS = _cfg.positions.max_stocks
                        MAX_CRYPTO_POSITIONS = _cfg.positions.max_crypto
                        MAX_US_STOCK_POSITIONS = _cfg._raw.get("positions", {}).get(
                            "max_us_stocks", 2
                        )
                        MAX_INTERNATIONAL_POSITIONS = _cfg._raw.get(
                            "positions", {}
                        ).get("max_international", 7)
                        MAX_POSITION_PCT = _cfg.positions.max_position_pct * 100
                        BREAKEVEN_PCT = _cfg.exit.breakeven_pct
                        ATR_TRAIL_STOCK = _cfg.exit.trailing_stop.stock
                        ATR_TRAIL_CRYPTO = _cfg.exit.trailing_stop.crypto
                        ATR_TRAIL_LEVERAGED = _cfg.exit.trailing_stop.leveraged
                        # Crypto max hold hours (hot-reload)
                        _crypto_cfg = _cfg._raw.get("crypto", {})
                        CRYPTO_MAX_HOLD_HOURS = _crypto_cfg.get("max_hold_hours", 24)
                        # Tiered trailing (hot-reload)
                        _tiered_cfg = (
                            _cfg._raw.get("exit", {})
                            .get("trailing_stop", {})
                            .get("tiered", {})
                        )
                        TIERED_TRAILING_ENABLED = _tiered_cfg.get("enabled", False)
                        TIERED_TIER1_PROFIT_PCT = _tiered_cfg.get(
                            "tier1_profit_pct", 1.5
                        )
                        TIERED_TIER1_MULTIPLIER = _tiered_cfg.get(
                            "tier1_multiplier", 1.0
                        )
                        TIERED_TIER2_PROFIT_PCT = _tiered_cfg.get(
                            "tier2_profit_pct", 3.0
                        )
                        TIERED_TIER2_MULTIPLIER = _tiered_cfg.get(
                            "tier2_multiplier", 0.75
                        )
                        # Signal-aware trailing V1 (hot-reload)
                        _signal_aware_cfg = _cfg._raw.get("signal_aware_trailing", {})
                        SIGNAL_AWARE_TRAILING_ENABLED = _signal_aware_cfg.get(
                            "enabled", False
                        )
                        SIGNAL_AWARE_PORTFOLIOS = set(
                            _signal_aware_cfg.get(
                                "portfolios", ["hybrid", "smart", "carver"]
                            )
                        )
                        SIGNAL_AWARE_MAX_RESETS = _signal_aware_cfg.get(
                            "max_resets_per_position", 2
                        )
                        SIGNAL_AWARE_COOLDOWN_MINUTES = _signal_aware_cfg.get(
                            "cooldown_minutes", 30
                        )
                        SIGNAL_AWARE_MIN_SCORE = _signal_aware_cfg.get(
                            "min_score_for_reset", 20
                        )
                        # Signal-aware trailing V2 (hot-reload)
                        _signal_aware_v2_cfg = _cfg._raw.get(
                            "signal_aware_trailing_v2", {}
                        )
                        SIGNAL_AWARE_V2_ENABLED = _signal_aware_v2_cfg.get(
                            "enabled", False
                        )
                        SIGNAL_AWARE_V2_PORTFOLIOS = set(
                            _signal_aware_v2_cfg.get(
                                "portfolios", ["hybrid", "smart", "carver"]
                            )
                        )
                        SIGNAL_AWARE_V2_MAX_HOLDS = _signal_aware_v2_cfg.get(
                            "max_holds_per_position", 3
                        )
                        SIGNAL_AWARE_V2_COOLDOWN_MINUTES = _signal_aware_v2_cfg.get(
                            "cooldown_minutes", 30
                        )
                        SIGNAL_AWARE_V2_MIN_OPPOSING_SCORE = _signal_aware_v2_cfg.get(
                            "min_opposing_score", 25
                        )
                        # B4 & B5: Risk limits
                        DAILY_LOSS_LIMIT_PCT = _cfg.risk.daily_loss_limit_pct
                        EMERGENCY_DRAWDOWN_PCT = _cfg.risk.emergency_drawdown_pct
                    last_config_check = time_module.time()

                # Run cycle
                try:
                    logger.debug(f"Starting cycle {cycle_count}...")
                    self.run_cycle()
                    logger.debug(f"Cycle {cycle_count} completed")
                    # Reset error counter on successful cycle
                    consecutive_errors = 0
                except Exception as e:
                    logger.error(f"Cycle error: {e}", exc_info=True)
                    consecutive_errors += 1

                    # BUG FIX (2026-01-19): Circuit breaker - halt after too many consecutive errors
                    if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                        error_msg = (
                            f"CRITICAL: {MAX_CONSECUTIVE_ERRORS} consecutive cycle errors detected!\n"
                            f"Last error: {type(e).__name__}: {e}\n"
                            f"Trading halted. Manual intervention required."
                        )
                        logger.critical(error_msg)
                        self.telegram.send(f"<b>CRITICAL ERROR</b>\n\n{error_msg}")
                        write_heartbeat(
                            "error_halt",
                            self.conservative,
                            self.hybrid,
                            self.smart,
                            self.carver,
                            self.max,
                        )
                        # Create kill switch file to prevent restart by watchdog
                        KILL_SWITCH_FILE.touch()
                        break  # Exit main loop

                # Heartbeat
                if time_module.time() - last_heartbeat >= HEARTBEAT_INTERVAL:
                    write_heartbeat(
                        "running",
                        self.conservative,
                        self.hybrid,
                        self.smart,
                        self.carver,
                        self.max,
                    )
                    last_heartbeat = time_module.time()

                # Periodic cleanup (configurable interval)
                cleanup_interval = _cfg.daemon.cleanup_interval_seconds
                if time_module.time() - last_cleanup >= cleanup_interval:
                    self._cleanup_old_data()
                    last_cleanup = time.time()

                # Hourly log (calculate cycles based on interval)
                hourly_cycles = max(1, 3600 // interval)  # 3600s = 1 hour
                if cycle_count % hourly_cycles == 0:
                    con_eq = self.conservative.get_equity()
                    hyb_eq = self.hybrid.get_equity()
                    smt_eq = self.smart.get_equity()
                    crv_eq = self.carver.get_equity()
                    logger.info(
                        f"Hourly: CON=${con_eq:,.2f} HYB=${hyb_eq:,.2f} SMT=${smt_eq:,.2f} CVR=${crv_eq:,.2f}"
                    )

                # Sleep in small increments to respond faster to shutdown
                for _ in range(interval):
                    if self._shutdown_requested:
                        break
                    time.sleep(1)

        except KeyboardInterrupt:
            logger.info("KeyboardInterrupt received")

        finally:
            logger.info("Performing graceful shutdown...")
            self._cleanup_done = True
            self.save_state()
            write_heartbeat(
                "stopped",
                self.conservative,
                self.hybrid,
                self.smart,
                self.carver,
                self.max,
            )
            self.telegram.send("<b>TRADEBOT V3 STOPPED</b>")
            logger.info("Shutdown complete")

    def _cleanup_old_data(self) -> None:
        """Clean up old data to prevent memory leaks."""
        now = datetime.now()
        cleanup_hours = _cfg.daemon.cleanup_threshold_hours
        cleanup_threshold = timedelta(hours=cleanup_hours)

        # BUG FIX: Accumulate total_cleaned across ALL portfolios
        total_cleaned = 0

        # Clean up recently_closed entries older than configured hours
        for portfolio in [
            self.conservative,
            self.hybrid,
            self.smart,
            self.carver,
            self.max,
        ]:
            old_entries = [
                symbol
                for symbol, close_time in portfolio.recently_closed.items()
                if now - close_time > cleanup_threshold
            ]
            for symbol in old_entries:
                del portfolio.recently_closed[symbol]
            total_cleaned += len(old_entries)

        if total_cleaned > 0:
            logger.info(f"Cleaned up {total_cleaned} old recently_closed entries")

        # FIX (2026-02-01): H1 - Trim trades_history to prevent unbounded growth
        # Keep last 500 trades per portfolio (configurable via max_trades_history if added)
        MAX_TRADES_HISTORY = 500
        trades_trimmed = 0
        for portfolio in [
            self.conservative,
            self.hybrid,
            self.smart,
            self.carver,
            self.max,
        ]:
            if len(portfolio.trades) > MAX_TRADES_HISTORY:
                excess = len(portfolio.trades) - MAX_TRADES_HISTORY
                portfolio.trades = portfolio.trades[-MAX_TRADES_HISTORY:]
                trades_trimmed += excess

        if trades_trimmed > 0:
            logger.info(
                f"Trimmed {trades_trimmed} old trades from history (keeping last {MAX_TRADES_HISTORY} per portfolio)"
            )


# =============================================================================
# HELPERS
# =============================================================================


class TelegramNotifier:
    """Simple Telegram notifier with proper error logging."""

    def __init__(self):
        self.token = os.environ.get("TELEGRAM_BOT_TOKEN")
        self.chat_id = os.environ.get("TELEGRAM_CHAT_ID")
        self.enabled = bool(self.token and self.chat_id)

    def send(self, message: str) -> bool:
        """Send message to Telegram. Returns True if successful."""
        if not self.enabled:
            return False
        try:
            import requests

            url = f"https://api.telegram.org/bot{self.token}/sendMessage"
            send_timeout = _cfg.telegram.send_timeout_seconds
            response = requests.post(
                url,
                data={"chat_id": self.chat_id, "text": message, "parse_mode": "HTML"},
                timeout=send_timeout,
            )
            response.raise_for_status()
            return True
        except requests.Timeout:
            logger.warning("Telegram send timeout")
        except requests.ConnectionError as e:
            logger.warning(f"Telegram connection error: {e}")
        except requests.HTTPError as e:
            logger.error(f"Telegram HTTP error: {e.response.status_code}")
        except Exception as e:
            logger.error(f"Telegram send error: {type(e).__name__}: {e}")
        return False


def write_heartbeat(
    status: str,
    conservative: Portfolio,
    hybrid: Portfolio = None,
    smart: Portfolio = None,
    carver: Portfolio = None,
    max_portfolio: Portfolio = None,
) -> bool:
    """Write heartbeat file. Returns True if successful.
    Updated 2026-01-29: Added MAX portfolio (5 portfolios total).
    """
    try:
        data = {
            "daemon": "paper_trader_v3",
            "status": status,
            "timestamp": datetime.now().isoformat(),
            "conservative": {
                "positions": len(conservative.positions),
                "equity": conservative.get_equity(),
            },
        }
        if hybrid:
            data["hybrid"] = {
                "positions": len(hybrid.positions),
                "equity": hybrid.get_equity(),
            }
        if smart:
            data["smart"] = {
                "positions": len(smart.positions),
                "equity": smart.get_equity(),
            }
        if carver:
            data["carver"] = {
                "positions": len(carver.positions),
                "equity": carver.get_equity(),
            }
        if max_portfolio:
            data["max"] = {
                "positions": len(max_portfolio.positions),
                "equity": max_portfolio.get_equity(),
            }
        # Use atomic write for heartbeat file safety
        atomic_write_json(HEARTBEAT_FILE, data)
        return True
    except PermissionError as e:
        logger.error(f"Permission denied writing heartbeat: {e}")
    except OSError as e:
        logger.error(f"IO error writing heartbeat: {e}")
    except Exception as e:
        logger.error(f"Error writing heartbeat: {type(e).__name__}: {e}")
    return False


def check_kill_switch() -> bool:
    return KILL_SWITCH_FILE.exists()


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(description="Paper Trader V3 - Dual Portfolio")
    parser.add_argument(
        "--capital", type=float, default=10000, help="Initial capital per portfolio"
    )
    parser.add_argument("--status", action="store_true", help="Show status")
    parser.add_argument(
        "--interval", type=int, default=300, help="Scan interval (seconds)"
    )
    parser.add_argument(
        "--reset", action="store_true", help="Reset all portfolios to initial capital"
    )
    parser.add_argument(
        "--pause",
        action="store_true",
        help="With --reset: activate kill switch to prevent immediate trading",
    )

    args = parser.parse_args()

    # M5: Validate capital is positive
    if args.capital <= 0:
        print(f"Error: Initial capital must be positive, got {args.capital}")
        sys.exit(1)

    if args.reset:
        import glob
        import subprocess
        import time

        print("Resetting portfolios...")

        # 1. Stop ALL running daemons to prevent race conditions (not just paper_trader_v3)
        # This prevents old daemons with data in memory from overwriting the fresh state
        print("  - Stopping all daemons...")
        try:
            result = subprocess.run(
                [sys.executable, "daemon_watchdog.py", "--stop-all"],
                capture_output=True,
                text=True,
                timeout=30,
                cwd=Path(__file__).parent,
            )
            if "Stopped" in result.stdout or "stopped" in result.stdout.lower():
                # Count how many were stopped
                stopped_count = result.stdout.lower().count("stopped")
                print(f"  - Stopped {stopped_count} daemon(s)")
            else:
                print("  - No daemons were running")
        except Exception as e:
            print(f"  - Warning: Could not stop daemons: {e}")

        # 2. Verify no paper_trader processes are running (Windows-specific)
        print("  - Verifying processes are stopped...")
        time.sleep(2)  # Give processes time to terminate

        # Double-check by trying to stop again
        try:
            result = subprocess.run(
                [sys.executable, "daemon_watchdog.py", "--status"],
                capture_output=True,
                text=True,
                timeout=10,
                cwd=Path(__file__).parent,
            )
            if "paper_trader_v3" in result.stdout and "[OK]" in result.stdout:
                print("  - WARNING: Daemon still running, attempting force stop...")
                subprocess.run(
                    [sys.executable, "daemon_watchdog.py", "--stop", "paper_trader_v3"],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    cwd=Path(__file__).parent,
                )
                time.sleep(2)
        except Exception as e:
            # P2-11 FIX: Log daemon stop failures instead of silent pass
            print(f"  - Note: Could not stop daemon: {e}")

        # 3. Delete old state files and backups
        state_files = glob.glob(str(STATE_FILE.parent / "paper_trading_v3*"))
        deleted_count = 0
        for f in state_files:
            try:
                Path(f).unlink()
                deleted_count += 1
            except Exception as e:
                # M3 FIX (2026-01-20): Log state file deletion errors instead of silent pass
                logger.warning(f"Could not delete state file {f}: {e}")
        print(f"  - Deleted {deleted_count}/{len(state_files)} state file(s)")

        # 4. Create fresh state file with initial capital
        trader = PaperTraderV3(initial_capital=args.capital)
        trader.save_state()
        print(f"  - Created fresh state with ${args.capital:,.0f} per portfolio")

        # 5. Activate kill switch (ALWAYS activate on reset to prevent immediate trading)
        # User must explicitly use /resume or --no-pause to start trading
        kill_switch = Path(__file__).parent / "STOP_TRADING"
        if args.pause:
            kill_switch.touch()
            print(
                "  - Kill switch ACTIVATED (use /resume in Telegram to start trading)"
            )
        else:
            if kill_switch.exists():
                kill_switch.unlink()
            print("  - Kill switch OFF (trading will start immediately)")

        # 6. Restart daemons
        print("  - Restarting daemons...")
        try:
            result = subprocess.run(
                [sys.executable, "daemon_watchdog.py", "--start", "paper_trader_v3"],
                capture_output=True,
                text=True,
                timeout=30,
                cwd=Path(__file__).parent,
            )
            if "Started" in result.stdout:
                print("  - Started paper_trader_v3")
        except Exception:
            print(
                "  - Note: Start daemon manually with: python daemon_watchdog.py --start paper_trader_v3"
            )

        try:
            result = subprocess.run(
                [sys.executable, "daemon_watchdog.py", "--start", "telegram_daemon"],
                capture_output=True,
                text=True,
                timeout=30,
                cwd=Path(__file__).parent,
            )
            if "Started" in result.stdout:
                print("  - Started telegram_daemon")
        except Exception as e:
            # P2-11 FIX: Log telegram start failures
            print(f"  - Note: Could not start telegram_daemon: {e}")

        print("\nReset complete!")
        print("TIP: Use --reset --pause to keep kill switch active after reset")
        return

    trader = PaperTraderV3(initial_capital=args.capital)

    if args.status:
        trader.print_status()
    else:
        trader.run(interval=args.interval)


if __name__ == "__main__":
    main()
