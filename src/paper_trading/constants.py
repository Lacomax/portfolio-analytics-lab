"""
Paper Trading Constants - Infrastructure and Operational Settings
================================================================

Module-level constants loaded from config.yaml that are specific to the
paper trading daemon layer. These are NOT trading logic constants (those
live in TradingConfig / src/core/). These are:
  - File paths (state, heartbeat, decisions, signals)
  - Timing/operational settings (heartbeat interval, cache TTL, etc.)
  - Symbol classification sets
  - MAX portfolio CPCV-optimized parameters

Extracted from paper_trader_v4.py (Phase 7 of Task #14).

Created: 2026-02-07
"""

from __future__ import annotations

from pathlib import Path

from src.config import get_config

# =============================================================================
# MODULE-LEVEL CONFIG (infrastructure, not trading logic)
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
BATCH_TIMEOUT = _constants_cfg.get("batch_timeout_seconds", 300)

_indicators_cfg = _cfg._raw.get("indicators", {})
VOLUME_AVG_BARS = _indicators_cfg.get("volume_avg_bars", 21)
MIN_TREND_BARS = _indicators_cfg.get("min_trend_bars", 50)

# Sleep durations (from config)
KILL_SWITCH_SLEEP_SECONDS = _cfg.timing.kill_switch_sleep_seconds
EMERGENCY_HALT_SLEEP_SECONDS = _cfg.timing.emergency_halt_sleep_seconds

# Trading days per year
TRADING_DAYS_PER_YEAR = _cfg.constants.trading_days_per_year

# VIX position multipliers (operational, not entry logic)
# Lazy-loaded to avoid module-level config reads (LOW-A3)
# Depends on get_config() singleton — returns empty defaults if called before config is loaded.
_VIX_ELEVATED_POSITION_MULT: float | None = None
_VIX_HIGH_POSITION_MULT: float | None = None


def get_vix_elevated_position_mult() -> float:
    """Lazily load VIX elevated position multiplier from config."""
    global _VIX_ELEVATED_POSITION_MULT
    if _VIX_ELEVATED_POSITION_MULT is None:
        vix_cfg = get_config()._raw.get("vix_thresholds", {})
        _VIX_ELEVATED_POSITION_MULT = vix_cfg.get("elevated_position_mult", 0.50)
    result = _VIX_ELEVATED_POSITION_MULT
    assert result is not None
    return result


def get_vix_high_position_mult() -> float:
    """Lazily load VIX high position multiplier from config."""
    global _VIX_HIGH_POSITION_MULT
    if _VIX_HIGH_POSITION_MULT is None:
        vix_cfg = get_config()._raw.get("vix_thresholds", {})
        _VIX_HIGH_POSITION_MULT = vix_cfg.get("high_position_mult", 0.25)
    result = _VIX_HIGH_POSITION_MULT
    assert result is not None
    return result


# Correlation filter settings (I/O-dependent, not in core)
_risk_cfg = _cfg._raw.get("risk", {})
MIN_CORRELATION_DATA_POINTS = _risk_cfg.get("min_correlation_data_points", 20)
MIN_CORRELATION_COMBINED = _risk_cfg.get("min_correlation_combined", 10)

# Schema versioning for state file migrations (P3-6)
CURRENT_SCHEMA_VERSION = 2

# Cooldown minutes (from config)
REOPEN_COOLDOWN_MINUTES = _cfg.timing.cooldown_minutes

# Sector limits (for passing to core entry_filters)
MAX_PER_SECTOR = _cfg.sector_limits.max_per_sector
MAX_QUANTUM = _cfg.sector_limits.max_quantum
MAX_LEVERAGED_ETFS = _cfg.sector_limits.max_leveraged

# =============================================================================
# SYMBOL CLASSIFICATIONS
# =============================================================================

LEVERAGED_ETFS = set(_cfg.leveraged_etfs)

_excluded_cfg = _cfg._raw.get("excluded_symbols", {})
EXCLUDED_QUANTUM = set(
    _excluded_cfg.get("quantum", ["IONQ", "RGTI", "QBTS", "ARQQ", "QUBT"])
)
EXCLUDED_CRYPTO = set(_excluded_cfg.get("crypto", ["DOGE-USD", "GALA-USD", "ETC-USD"]))
EXCLUDED_SYMBOLS = EXCLUDED_QUANTUM | EXCLUDED_CRYPTO
QUANTUM_SYMBOLS = EXCLUDED_QUANTUM  # Legacy alias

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
    "GGAL",
    "YPF",
    "BMA",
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
MAX_PARTIAL_CRYPTO = _max_pe.get("crypto_pct", 1.5) / 100.0
MAX_PARTIAL_STOCK = _max_pe.get("stock_pct", 1.5) / 100.0
MAX_PARTIAL_FRACTION = _max_pe.get("exit_fraction", 0.5)

_max_time = _max_cfg.get("time_exits", {})
MAX_CRYPTO_HOLD_HOURS = _max_time.get("crypto_max_hold_hours", 24)
MAX_STOCK_HOLD_HOURS = _max_time.get("stock_max_hold_hours", 48)


def reload_module_config() -> None:
    """Reload the module-level _cfg variable during config hot-reload.

    This is a module-level function (not a method) so that the `global _cfg`
    statement is valid. Python 3.11+ raises SyntaxError if `global` is used
    inside a class method for a name already referenced at module scope.
    """
    global _cfg, _VIX_ELEVATED_POSITION_MULT, _VIX_HIGH_POSITION_MULT
    _cfg = get_config(reload=True)
    # Reset lazy-loaded VIX multipliers so they re-read from new config
    _VIX_ELEVATED_POSITION_MULT = None
    _VIX_HIGH_POSITION_MULT = None
