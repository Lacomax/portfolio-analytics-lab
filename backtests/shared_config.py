"""
Shared Configuration for Backtests

Loads all backtest constants from main config.yaml to ensure consistency
between backtests and live trading.

NEW (2026-01-27): Also re-exports from src.core for backtests migrating to
the unified architecture. New backtests should import from src.core directly:

    from src.core import TradingConfig, Position, Trade, evaluate_exit
    from src.core.commission import calculate_commission

Legacy backtests can continue importing from this module:

    from backtests.shared_config import (
        INITIAL_CAPITAL, MAX_POSITIONS, MAX_POSITION_PCT,
        COMMISSION_CRYPTO, COMMISSION_STOCK, BREAKEVEN_PCT,
        SMART_PARTIAL_EXIT_PCT, ATR_TRAIL_STOCK, ATR_TRAIL_CRYPTO,
        get_entry_threshold
    )

Created: 2026-01-23 (Audit fix - eliminate hardcoded values in backtests)
Updated: 2026-01-27 (Re-export from src.core for unified architecture)
"""

import sys
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import get_config

# =============================================================================
# NEW: Re-exports from src.core (unified architecture)
# =============================================================================
# Backtests migrating to the unified engine should use these:
from src.core.trading_config import TradingConfig
from src.core.types import Position as CorePosition, Trade as CoreTrade, ExitDecision
from src.core.commission import calculate_commission as core_calculate_commission, CommissionSchedule
from src.core.exit_engine import evaluate_exit, check_smart_partial_exit
from src.core.kelly import calculate_kelly_fraction
from src.core.entry_filters import (
    can_enter_conservative, can_enter_smart, can_enter_hybrid, can_enter_carver,
)
from src.core.position_sizer import calculate_standard_size, calculate_carver_size

# Get config instance
_cfg = get_config()

# =============================================================================
# CAPITAL & POSITION LIMITS (from config.yaml positions section)
# =============================================================================
INITIAL_CAPITAL = float(_cfg.default_initial_capital)  # defaults.initial_capital
MAX_POSITIONS = int(_cfg.positions.max_total)
MAX_POSITION_PCT = float(_cfg.positions.max_position_pct)
MAX_CRYPTO = int(_cfg.positions.max_crypto)
MAX_STOCKS = int(_cfg.positions.max_stocks)
# These are in config.yaml but not in PositionConfig dataclass - access via _raw
_pos_raw = _cfg._raw.get('positions', {})
MAX_US_STOCKS = int(_pos_raw.get('max_us_stocks', 2))
MAX_INTERNATIONAL = int(_pos_raw.get('max_international', 7))

# =============================================================================
# COMMISSIONS (from config.yaml commissions section)
# =============================================================================
_comm_crypto = _cfg.get_commission_config('crypto')
_comm_stock = _cfg.get_commission_config('stocks')

COMMISSION_CRYPTO = float(_comm_crypto.rate_pct)  # 0.0014 (0.14%)
COMMISSION_STOCK = float(_comm_stock.per_share)  # $0.005 per share
COMMISSION_STOCK_MIN = float(_comm_stock.min_usd)  # $1.00 minimum
COMMISSION_STOCK_MAX_PCT = float(_comm_stock.max_pct)  # 1% max
SPREAD_PCT_STOCK = float(_comm_stock.spread_pct)  # 0.01%
SLIPPAGE_PCT_STOCK = float(_comm_stock.slippage_pct)  # 0.01%

# =============================================================================
# EXIT SETTINGS (from config.yaml exit section)
# =============================================================================
# NOTE: Config uses percentage (0.75 = 0.75%), backtests need decimal (0.0075)
BREAKEVEN_PCT = float(_cfg.exit.breakeven_pct) / 100.0  # Convert to decimal

ATR_TRAIL_STOCK = float(_cfg.exit.trailing_stop.stock)  # 2.0
ATR_TRAIL_CRYPTO = float(_cfg.exit.trailing_stop.crypto)  # 1.5
ATR_TRAIL_LEVERAGED = float(_cfg.exit.trailing_stop.leveraged)  # 3.0

# Tiered trailing stop settings
_tiered = _cfg._raw.get('exit', {}).get('trailing_stop', {}).get('tiered', {})
TIERED_ENABLED = bool(_tiered.get('enabled', False))
TIERED_TIER1_PROFIT_PCT = float(_tiered.get('tier1_profit_pct', 1.5))
TIERED_TIER1_MULTIPLIER = float(_tiered.get('tier1_multiplier', 1.0))
TIERED_TIER2_PROFIT_PCT = float(_tiered.get('tier2_profit_pct', 3.0))
TIERED_TIER2_MULTIPLIER = float(_tiered.get('tier2_multiplier', 0.75))

# =============================================================================
# SMART PORTFOLIO (from config.yaml smart section)
# =============================================================================
_smart = _cfg._raw.get('smart', {})
SMART_PARTIAL_EXIT_PCT = float(_smart.get('partial_exit_pct', 2.5)) / 100.0  # Convert to decimal
SMART_MOMENTUM_BARS = int(_smart.get('momentum_bars', 2))
SMART_VOLUME_MULTIPLIER = float(_smart.get('volume_multiplier', 1.3))
SMART_MAX_HOLD_HOURS = int(_smart.get('max_hold_hours', 48))
SMART_SCORE_EXCELLENT = int(_smart.get('score_size_excellent', 80))
SMART_SCORE_GOOD = int(_smart.get('score_size_good', 60))
SMART_MIN_PARTIAL_SHARES = float(_smart.get('min_partial_exit_shares', 0.01))

# =============================================================================
# CARVER PORTFOLIO (from config.yaml carver section)
# =============================================================================
_carver = _cfg._raw.get('carver', {})
CARVER_ATR_RISK_PCT = float(_carver.get('atr_risk_pct', 1.0)) / 100.0  # Convert to decimal
CARVER_ATR_MULTIPLIER = float(_carver.get('atr_multiplier', 1.5))
CARVER_MAX_POSITION_PCT = float(_carver.get('max_position_pct', 0.15))
CARVER_KELLY_MIN_TRADES = int(_carver.get('kelly_min_trades', 20))
CARVER_KELLY_DEFAULT = float(_carver.get('kelly_default_fraction', 0.02))
CARVER_KELLY_MAX = float(_carver.get('kelly_max_fraction', 0.10))

# =============================================================================
# ENTRY THRESHOLDS (from config.yaml entry section)
# =============================================================================
def get_entry_threshold(portfolio: str) -> tuple:
    """
    Get (min_quality, min_score) for a portfolio.

    Args:
        portfolio: Portfolio name (conservative, hybrid, smart, carver)

    Returns:
        Tuple of (min_quality: str, min_score: int)
    """
    return _cfg.get_entry_threshold(portfolio)

# Pre-loaded thresholds for convenience
CONSERVATIVE_MIN_QUALITY, CONSERVATIVE_MIN_SCORE = get_entry_threshold('conservative')
HYBRID_MIN_QUALITY, HYBRID_MIN_SCORE = get_entry_threshold('hybrid')
SMART_MIN_QUALITY, SMART_MIN_SCORE = get_entry_threshold('smart')
CARVER_MIN_QUALITY, CARVER_MIN_SCORE = get_entry_threshold('carver')

# Common entry filters (from entry section via _raw)
_entry_raw = _cfg._raw.get('entry', {})
MIN_RISK_REWARD = float(_entry_raw.get('min_risk_reward', 1.1))
MIN_EFFICIENCY_RATIO = float(_entry_raw.get('min_efficiency_ratio', 0.12))

# =============================================================================
# RISK SETTINGS (from config.yaml risk section)
# =============================================================================
_risk_raw = _cfg._raw.get('risk', {})
CORRELATION_THRESHOLD_STOCK = float(_risk_raw.get('correlation_threshold', 0.70))
CORRELATION_THRESHOLD_CRYPTO = float(_risk_raw.get('crypto_correlation_threshold', 0.90))

# =============================================================================
# EXCLUDED SYMBOLS (from config.yaml)
# =============================================================================
_excluded = _cfg._raw.get('excluded_symbols', {})
EXCLUDED_QUANTUM = set(_excluded.get('quantum', []))
EXCLUDED_CRYPTO = set(_excluded.get('crypto', []))

# =============================================================================
# SYMBOL SETS (commonly used in backtests)
# =============================================================================
QUANTUM_SYMBOLS = EXCLUDED_QUANTUM  # Quantum symbols = excluded quantum
LEVERAGED_ETFS = set(_cfg._raw.get('leveraged_etfs', []))

# =============================================================================
# VIX THRESHOLDS (from config.yaml vix_thresholds section)
# =============================================================================
_vix = _cfg._raw.get('vix_thresholds', {})
VIX_LOW = float(_vix.get('low', 12))
VIX_MODERATE = float(_vix.get('moderate', 15))
VIX_ELEVATED = float(_vix.get('elevated', 25))
VIX_HIGH = float(_vix.get('high', 30))
VIX_PANIC = float(_vix.get('panic', 35))

# =============================================================================
# CIRCUIT BREAKERS (from config.yaml)
# =============================================================================
_cb = _cfg._raw.get('circuit_breakers', {})
DAILY_LOSS_LIMIT_PCT = float(_cb.get('daily_loss_pct', -0.02))  # -2%
WEEKLY_LOSS_LIMIT_PCT = float(_cb.get('weekly_loss_pct', -0.05))  # -5%
MAX_DRAWDOWN_PCT = float(_cb.get('max_drawdown_pct', -0.10))  # -10%
VIX_HALT_THRESHOLD = float(_cb.get('vix_halt_threshold', 35))
PORTFOLIO_HEAT_PCT = float(_cb.get('portfolio_heat_pct', 0.06))  # 6%

# =============================================================================
# MAX PORTFOLIO (CPCV Optimized - from config.yaml max section)
# =============================================================================
_max = _cfg._raw.get('max', {})
MAX_ENABLED = bool(_max.get('enabled', False))

# MAX entry thresholds (per asset class)
_max_entry = _max.get('entry', {})
_max_entry_crypto = _max_entry.get('crypto', {})
_max_entry_stock = _max_entry.get('stock', {})

MAX_CRYPTO_MIN_SCORE = int(_max_entry_crypto.get('min_score', 45))
MAX_CRYPTO_MIN_RR = float(_max_entry_crypto.get('min_rr_ratio', 3.0))
MAX_STOCK_MIN_SCORE = int(_max_entry_stock.get('min_score', 50))
MAX_STOCK_MIN_RR = float(_max_entry_stock.get('min_rr_ratio', 2.0))

# MAX trailing stops (per asset class)
_max_trailing = _max.get('trailing', {})
MAX_ATR_TRAIL_CRYPTO = float(_max_trailing.get('crypto', 1.5))
MAX_ATR_TRAIL_STOCK = float(_max_trailing.get('stock', 2.5))
MAX_ATR_TRAIL_LEVERAGED = float(_max_trailing.get('leveraged', 3.0))

# MAX breakeven thresholds (per asset class)
_max_be = _max.get('breakeven', {})
MAX_BREAKEVEN_CRYPTO_PCT = float(_max_be.get('crypto_pct', 1.25)) / 100.0  # Convert to decimal
MAX_BREAKEVEN_STOCK_PCT = float(_max_be.get('stock_pct', 1.25)) / 100.0  # Convert to decimal

# MAX partial exit settings (per asset class)
_max_pe = _max.get('partial_exit', {})
MAX_PARTIAL_EXIT_CRYPTO_PCT = float(_max_pe.get('crypto_pct', 2.0)) / 100.0  # Convert to decimal
MAX_PARTIAL_EXIT_STOCK_PCT = float(_max_pe.get('stock_pct', 1.5)) / 100.0  # Convert to decimal
MAX_PARTIAL_EXIT_FRACTION = float(_max_pe.get('exit_fraction', 0.5))

# MAX tiered trailing (per asset class)
_max_tiered = _max.get('tiered', {})
MAX_TIERED_ENABLED = bool(_max_tiered.get('enabled', True))

_max_tiered_crypto = _max_tiered.get('crypto', {})
MAX_TIERED_CRYPTO_T1_PCT = float(_max_tiered_crypto.get('tier1_profit_pct', 2.0))
MAX_TIERED_CRYPTO_T1_MULT = float(_max_tiered_crypto.get('tier1_multiplier', 1.0))
MAX_TIERED_CRYPTO_T2_PCT = float(_max_tiered_crypto.get('tier2_profit_pct', 4.0))
MAX_TIERED_CRYPTO_T2_MULT = float(_max_tiered_crypto.get('tier2_multiplier', 0.75))

_max_tiered_stock = _max_tiered.get('stock', {})
MAX_TIERED_STOCK_T1_PCT = float(_max_tiered_stock.get('tier1_profit_pct', 1.5))
MAX_TIERED_STOCK_T1_MULT = float(_max_tiered_stock.get('tier1_multiplier', 1.0))
MAX_TIERED_STOCK_T2_PCT = float(_max_tiered_stock.get('tier2_profit_pct', 3.0))
MAX_TIERED_STOCK_T2_MULT = float(_max_tiered_stock.get('tier2_multiplier', 0.75))

# MAX sizing (CARVER-style)
_max_sizing = _max.get('sizing', {})
MAX_USE_CARVER_SIZING = bool(_max_sizing.get('use_carver', True))
MAX_ATR_RISK_PCT = float(_max_sizing.get('atr_risk_pct', 1.0)) / 100.0
MAX_KELLY_ENABLED = bool(_max_sizing.get('kelly_enabled', True))
MAX_KELLY_MIN_TRADES = int(_max_sizing.get('kelly_min_trades', 20))
MAX_KELLY_DEFAULT = float(_max_sizing.get('kelly_default', 0.02))
MAX_KELLY_MAX = float(_max_sizing.get('kelly_max', 0.10))

# MAX time exits
_max_time = _max.get('time_exits', {})
MAX_CRYPTO_HOLD_HOURS = int(_max_time.get('crypto_max_hold_hours', 24))
MAX_STOCK_HOLD_HOURS = int(_max_time.get('stock_max_hold_hours', 48))
