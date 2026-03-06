"""
src.core - Shared Trading Logic (Production + Backtests)
========================================================

Pure-function modules with NO I/O, NO network, NO filesystem access.
All state is passed in via parameters; all config via TradingConfig.

Modules:
    types           - Position, Trade, PortfolioSnapshot dataclasses
    constants       - INVERSE_ETFS, BULL_ETFS, SECTOR_MAP, CURRENCY_TO_USD_FALLBACK
    symbol_registry  - Asset type classification (crypto, leveraged, regional)
    commission      - Commission + spread + slippage calculation
    trading_config  - TradingConfig frozen dataclass with factory methods
    exit_engine     - Trailing stop, breakeven, tiered, target, time exits
    entry_filters   - Entry filter pipeline per portfolio
    position_sizer  - Standard, SMART A5, CARVER ATR+Kelly sizing
    kelly           - Half-Kelly fraction calculation

Created: 2026-01-27
Purpose: Eliminate divergence between production and backtest trading logic.
"""

from src.core.commission import (
    CommissionSchedule,
    calculate_commission,
    calculate_dynamic_breakeven_pct,
)
from src.core.constants import (
    ALL_LEVERAGED_ETFS,
    BULL_ETFS,
    CURRENCY_TO_USD_FALLBACK,
    INVERSE_ETFS,
    SECTOR_CORRELATIONS,
    SECTOR_MAP,
    validate_currency_rates,
)
from src.core.entry_filters import (
    EntryDecision,
    apply_vix_score_penalty,
    can_enter_carver,
    can_enter_conservative,
    can_enter_hybrid,
    can_enter_max,
    can_enter_smart,
)
from src.core.exit_engine import check_smart_partial_exit, evaluate_exit
from src.core.kelly import calculate_kelly_fraction, calculate_kelly_from_trades
from src.core.position_sizer import (
    calculate_carver_size,
    calculate_cfd_size,
    calculate_forex_size,
    calculate_futures_size,
    calculate_smart_size,
    calculate_standard_size,
    get_transition_multiplier,
)
from src.core.symbol_registry import (
    AssetType,
    classify_asset,
    get_price_in_usd,
    get_region,
    is_asian,
    is_crypto,
    is_european,
    is_leveraged_etf,
    is_us_stock,
    validate_correlated_pairs,
)
from src.core.trading_config import TradingConfig
from src.core.types import ExitDecision, PortfolioSnapshot, Position, Trade

__all__ = [
    "ALL_LEVERAGED_ETFS",
    "BULL_ETFS",
    "CURRENCY_TO_USD_FALLBACK",
    # Constants
    "INVERSE_ETFS",
    "SECTOR_CORRELATIONS",
    "SECTOR_MAP",
    "AssetType",
    "CommissionSchedule",
    "EntryDecision",
    "ExitDecision",
    "PortfolioSnapshot",
    # Types
    "Position",
    "Trade",
    # Config
    "TradingConfig",
    # Entry Filters
    "apply_vix_score_penalty",
    "calculate_carver_size",
    "calculate_cfd_size",
    # Commission
    "calculate_commission",
    "calculate_dynamic_breakeven_pct",
    "calculate_forex_size",
    "calculate_futures_size",
    # Kelly
    "calculate_kelly_fraction",
    "calculate_kelly_from_trades",
    "calculate_smart_size",
    # Position Sizing
    "calculate_standard_size",
    "can_enter_carver",
    "can_enter_conservative",
    "can_enter_hybrid",
    "can_enter_max",
    "can_enter_smart",
    "check_smart_partial_exit",
    # Classification
    "classify_asset",
    # Exit Engine
    "evaluate_exit",
    "get_price_in_usd",
    "get_region",
    "get_transition_multiplier",
    "is_asian",
    "is_crypto",
    "is_european",
    "is_leveraged_etf",
    "is_us_stock",
    "validate_correlated_pairs",
    "validate_currency_rates",
]
