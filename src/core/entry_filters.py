"""
Entry Filters - Shared Entry Decision Logic.

Extracted from paper_trader_v3.py:2422-2896. Implements composable filter
functions that both production and backtests can use.

Architecture:
    Pure filters (no I/O):
        - check_quality()         - signal quality >= threshold
        - check_score()           - signal score >= threshold
        - check_neutral_guard()   - score != 0
        - check_position_limits() - max total/crypto/stock/US/intl
        - check_risk_reward()     - R:R >= minimum
        - check_efficiency_ratio()- ER >= minimum (Perry Kaufman)
        - check_excluded()        - symbol not in excluded set
        - check_leveraged_limit() - leveraged ETF count < max
        - check_sector_limit()    - sector count < max per sector
        - check_commission_viable() - round-trip fees < threshold % of value
        - check_momentum()        - A2: N consecutive bars
        - check_volume()          - A3: volume > Nx average

    I/O-dependent (production only, NOT in this module):
        - circuit breakers (reads state file)
        - correlation filter (fetches price data)
        - calendar filter (checks market hours)
        - sector regime (fetches sector data)
        - EOD check (current time vs market close)

    Portfolio decision functions:
        - can_enter_conservative() - composes pure filters
        - can_enter_hybrid()       - CARVER for stocks, MAX-style dynamic R:R + A2/A3 for crypto
        - can_enter_smart()        - CON base + A2 + A3
        - can_enter_carver()       - same as CON
        - can_enter_max()          - CPCV-optimized with dynamic R:R

Each filter returns (bool, str) where str is the rejection reason.
Composition example:
    for check in [check_quality, check_score, check_limits]:
        ok, reason = check(signal, config)
        if not ok:
            return False, reason
"""

import math
from dataclasses import dataclass
from typing import Any

import pandas as pd

from src.core.commission import calculate_commission
from src.core.symbol_registry import (
    is_asian,
    is_cfd_index,
    is_crypto,
    is_crypto_futures,
    is_emerging,
    is_european,
    is_forex,
    is_futures,
    is_leveraged_etf,
    is_us_stock,
)
from src.core.trading_config import (
    HybridCryptoConfig,
    HybridStockConfig,
    MaxEntryConfig,
    TradingConfig,
)
from src.core.types import PortfolioSnapshot

# Forex scores are halved by TECHNICAL_SCALE (0.5x) in forex_scorer.py.
# Entry min_score thresholds must scale proportionally.
FOREX_MIN_SCORE_SCALE = 0.5

# =============================================================================
# Quality Hierarchy (M3: full ordering)
# =============================================================================

QUALITY_ORDER: dict[str, int] = {
    "EXCELLENT": 4,
    "GOOD": 3,
    "FAIR": 2,
    "POOR": 1,
}


@dataclass
class EntryDecision:
    """Result of an entry filter check."""

    can_enter: bool
    reason: str
    direction: str = ""  # 'long' or 'short' (set by score check)
    volume_ratio: float = 0.0  # H1: from A3 volume filter (0.0 = not computed)


# =============================================================================
# Individual Pure Filters
# =============================================================================


def check_quality(
    signal: dict[str, Any],
    min_quality: str = "GOOD",
) -> tuple[bool, str]:
    """Check signal quality meets minimum threshold.

    Quality hierarchy: EXCELLENT > GOOD > FAIR > POOR
    M3: Supports the full hierarchy via numeric ordering.
    """
    quality = signal.get("entry_quality", "")
    if QUALITY_ORDER.get(quality, 0) < QUALITY_ORDER.get(min_quality, 0):
        return False, f"Quality {quality} below {min_quality}"
    return True, "OK"


def check_score(
    signal: dict[str, Any],
    min_score: int,
) -> tuple[bool, str]:
    """Check signal score meets minimum threshold."""
    score = abs(signal.get("score", 0))
    if score < min_score:
        return False, f"Score below {min_score}"
    return True, "OK"


def check_neutral_guard(signal: dict[str, Any]) -> tuple[bool, str]:
    """Guard against NEUTRAL signals (score=0)."""
    if signal.get("score", 0) == 0:
        return False, "NEUTRAL signal (score=0)"
    return True, "OK"


def get_direction(signal: dict[str, Any]) -> str:
    """Get trade direction from signal score.

    Returns "long" for positive scores, "short" for negative,
    and "long" for zero (neutral guard should block score=0 upstream).
    """
    score = signal.get("score", 0)
    if score >= 0:
        return "long"
    return "short"


def apply_vix_score_penalty(
    score: int,
    vix_level: float,
    vix_high_threshold: float = 25.0,
    vix_very_high_threshold: float = 30.0,
) -> tuple[int, int]:
    """Apply graduated VIX penalty to signal score.

    Reduces signal score during elevated VIX periods (soft filter).
    Does NOT block entry - but makes it harder to pass quality threshold.

    Penalty Schedule:
        - VIX < 25: penalty = 0
        - VIX 25-30: penalty = -10
        - VIX 30-35: penalty = -20
        - VIX >= 35: penalty = 0 (hard halt handled by circuit breaker)

    Args:
        score: Original signal score
        vix_level: Current VIX level
        vix_high_threshold: Lower VIX threshold for penalty start (default 25)
        vix_very_high_threshold: VIX level where penalty increases (default 30)

    Returns:
        Tuple of (penalized_score, penalty_amount)
    """
    # VIX >= 35 is handled by circuit breaker hard halt, no penalty here
    if vix_level >= 35.0:
        return score, 0

    # No penalty if VIX below threshold
    if vix_level < vix_high_threshold:
        return score, 0

    # VIX 30-35: -20, VIX 25-30: -10 — dampen magnitude in BOTH directions
    penalty_abs = 20 if vix_level >= vix_very_high_threshold else 10
    if score > 0:
        penalized_score = score - penalty_abs
    elif score < 0:
        penalized_score = score + penalty_abs  # Reduce magnitude (toward zero)
    else:
        penalized_score = score
    return penalized_score, -penalty_abs


def check_excluded(
    symbol: str,
    excluded_symbols: frozenset[str],
    label: str = "",
) -> tuple[bool, str]:
    """Check if symbol is excluded from trading."""
    if symbol in excluded_symbols:
        prefix = f"{label}: " if label else ""
        return False, f"{prefix}Excluded symbol"
    return True, "OK"


def check_position_limits(
    symbol: str,
    snapshot: PortfolioSnapshot,
    config: TradingConfig,
) -> tuple[bool, str]:
    """Check all position limit constraints.

    Checks: max total, max crypto, max US stocks, max international,
    max total stocks. European symbols get +1 slot as priority.
    """
    limits = config.positions

    # Max total (European symbols get +1 slot)
    max_pos = limits.max_total + 1 if is_european(symbol) else limits.max_total
    if snapshot.num_positions >= max_pos:
        return False, "Max positions reached"

    # Spot crypto limit (crypto futures like MET-FUT use the futures pool)
    is_spot_crypto = is_crypto(symbol) and not is_crypto_futures(symbol)
    if is_spot_crypto and snapshot.num_crypto >= limits.max_crypto:
        return False, "Max crypto positions"

    # ALL futures including crypto futures share the futures pool
    # C4: is_futures() already covers is_crypto_futures() (both end in -FUT)
    if is_futures(symbol):
        if snapshot.num_futures >= limits.max_futures:
            return False, f"Max futures positions ({limits.max_futures})"
        return True, "OK"  # Futures don't count against stock pools

    # Forex limit (separate pool)
    if is_forex(symbol):
        if snapshot.num_forex >= limits.max_forex:
            return False, f"Max forex positions ({limits.max_forex})"
        return True, "OK"  # Forex doesn't count against stock pools

    # CFD index limit (separate pool)
    if is_cfd_index(symbol):
        if snapshot.num_cfds >= limits.max_cfds:
            return False, f"Max CFD positions ({limits.max_cfds})"
        return True, "OK"  # CFDs don't count against stock pools

    # US stocks limit (L2: using top-level import)
    if is_us_stock(symbol) and snapshot.num_us_stocks >= limits.max_us_stocks:
        return False, f"Max US stock positions ({limits.max_us_stocks})"

    # International limit
    if (
        is_european(symbol) or is_asian(symbol) or is_emerging(symbol)
    ) and snapshot.num_international >= limits.max_international:
        return False, f"Max international positions ({limits.max_international})"

    # Total stock limit (crypto, futures, forex, CFD don't count as stocks)
    if (
        not is_crypto(symbol)
        and not is_futures(symbol)
        and not is_leveraged_etf(symbol, config.leveraged_etfs)
        and snapshot.num_stocks >= limits.max_stocks
    ):
        return False, "Max total stock positions"

    return True, "OK"


def check_existing_position(
    symbol: str,
    open_symbols: list[str],
) -> tuple[bool, str]:
    """Check if we already have a position in this symbol."""
    if symbol in open_symbols:
        return False, "Already have position"
    return True, "OK"


def check_risk_reward(
    signal: dict[str, Any],
    min_rr: float,
    is_crypto_symbol: bool = False,
    crypto_min_rr: float = 1.1,
) -> tuple[bool, str]:
    """Check Risk:Reward ratio meets minimum.

    Uses relaxed threshold for crypto.
    """
    rr = signal.get("risk_reward", 0)
    threshold = crypto_min_rr if is_crypto_symbol else min_rr
    # Reject NaN R:R — IEEE 754 NaN bypasses all comparisons (Bug Monkey H7)
    if isinstance(rr, float) and math.isnan(rr):
        return False, "NaN R:R"
    # Reject R:R <= 0 (invalid: target at or behind entry)
    if rr <= 0:
        return False, f"Invalid R:R ({rr:.2f})"
    if rr < threshold:
        return False, f"Poor R:R ({rr:.2f} < {threshold})"
    return True, "OK"


def check_efficiency_ratio(
    signal: dict[str, Any],
    min_er: float,
    is_crypto_symbol: bool = False,
    crypto_min_er: float = 0.10,
    is_forex_symbol: bool = False,
) -> tuple[bool, str]:
    """Check Perry Kaufman Efficiency Ratio (skip choppy markets).

    Forex is bypassed: mean-reversion benefits from low ER (ranging markets).
    """
    if is_forex_symbol:
        return True, "OK"
    er = signal.get("efficiency_ratio", 0.5)
    threshold = crypto_min_er if is_crypto_symbol else min_er
    if er < threshold:
        return False, f"Choppy market (ER={er:.2f} < {threshold})"
    return True, "OK"


def check_leveraged_limit(
    symbol: str,
    leveraged_count: int,
    max_leveraged: int,
    leveraged_set: frozenset[str],
) -> tuple[bool, str]:
    """Check leveraged ETF count limit."""
    if is_leveraged_etf(symbol, leveraged_set) and leveraged_count >= max_leveraged:
        return False, "Max leveraged ETF positions"
    return True, "OK"


def check_sector_limit(
    symbol: str,
    sector_map: dict[str, str],
    sector_counts: dict[str, int],
    max_per_sector: int,
) -> tuple[bool, str]:
    """Check sector concentration limit."""
    sector = sector_map.get(symbol)
    if sector and sector_counts.get(sector, 0) >= max_per_sector:
        return False, f"Max {sector} positions"
    return True, "OK"


def check_commission_viable(
    signal: dict[str, Any],
    position_value: float,
    symbol: str,
    config: TradingConfig,
) -> tuple[bool, str]:
    """Skip entry if round-trip commission exceeds threshold % of position value."""
    threshold_pct = config.commission_threshold_pct
    if threshold_pct <= 0:
        return True, "OK"

    price = signal.get("entry_price", signal.get("price", 0))
    if price <= 0 or position_value <= 0:
        return False, "Invalid price/value for commission check"

    shares = position_value / price
    entry_comm = calculate_commission(
        shares, price, symbol, config.commissions, config.leveraged_etfs
    )
    roundtrip = entry_comm * 2

    threshold = threshold_pct / 100
    comm_pct = roundtrip / position_value
    if comm_pct > threshold:
        return False, f"COMMISSION_HIGH ({comm_pct:.1%} > {threshold:.1%})"

    return True, "OK"


def check_symbol_performance(
    symbol: str,
    portfolio: PortfolioSnapshot,
    config: TradingConfig,
) -> tuple[bool, str]:
    """Auto-blacklist symbols with poor rolling performance.

    Checks:
    1. Consecutive losses >= threshold -> block (with cooldown expiry)
    2. Cumulative P&L < loss_threshold -> block
    """
    ab = config.auto_blacklist
    if not ab.enabled:
        return True, "OK"

    recent = [t for t in portfolio.recent_trades[-ab.lookback_trades :] if t.symbol == symbol]
    if not recent:
        return True, "OK"

    # Check consecutive losses (from most recent backward)
    consecutive = 0
    for t in reversed(recent):
        if t.pnl < 0:
            consecutive += 1
        else:
            break

    if consecutive >= ab.consecutive_losses:
        last_trade = recent[-1]
        if last_trade.exit_time is not None:
            from datetime import UTC, datetime

            exit_time = last_trade.exit_time
            # Normalize naive datetimes to UTC (Bug Prevention: tz-aware comparison)
            if exit_time.tzinfo is None:
                exit_time = exit_time.replace(tzinfo=UTC)
            hours_since = (datetime.now(tz=UTC) - exit_time).total_seconds() / 3600
            if hours_since < ab.cooldown_hours:
                return False, (
                    f"AUTO_BLACKLIST ({consecutive} consecutive losses, "
                    f"{hours_since:.0f}h/{ab.cooldown_hours:.0f}h cooldown)"
                )

    # Check cumulative loss
    cum_pnl = sum(t.pnl for t in recent)
    if cum_pnl < ab.loss_threshold:
        return False, (f"AUTO_BLACKLIST (cum loss ${cum_pnl:.0f} < ${ab.loss_threshold:.0f})")

    return True, "OK"


def check_daily_entry_limit(
    portfolio: PortfolioSnapshot,
    config: TradingConfig,
    portfolio_name: str,
) -> tuple[bool, str]:
    """Block entries if portfolio exceeded daily limit.

    Counts both closed trades entered today AND open positions entered today.
    """
    from datetime import UTC, datetime

    limit = config.get_max_entries_per_day(portfolio_name)
    if limit is None:
        return True, "OK"

    today = datetime.now(tz=UTC).date()
    today_entries = sum(
        1 for t in portfolio.recent_trades if t.entry_time and t.entry_time.date() == today
    )
    today_entries += sum(
        1 for p in portfolio.open_positions if p.entry_time and p.entry_time.date() == today
    )

    if today_entries >= limit:
        return False, f"DAILY_LIMIT ({today_entries}/{limit})"
    return True, "OK"


def check_regime_etf(
    symbol: str,
    direction: str,
    current_regime: str,
    inverse_etfs: frozenset[str],
    bull_etfs: frozenset[str],
) -> tuple[bool, str]:
    """Check regime filter for leveraged ETFs.

    Blocks:
        - Inverse ETFs going long in BULL
        - Bull ETFs going long in non-BULL
    """
    if symbol in inverse_etfs:
        if current_regime == "BULL" and direction == "long":
            return False, "Inverse ETF blocked in BULL"
    elif symbol in bull_etfs and current_regime != "BULL" and direction == "long":
        return False, f"Bull ETF blocked in {current_regime}"
    return True, "OK"


def check_momentum(
    df: pd.DataFrame | None,
    direction: str,
    momentum_bars: int,
) -> tuple[bool, str]:
    """A2: Momentum confirmation - N consecutive bars in direction.

    Args:
        df: OHLCV DataFrame with 'close' column
        direction: 'long' or 'short'
        momentum_bars: Number of consecutive bars required

    Returns:
        (True, "OK") if momentum confirmed or not enough data
    """
    if momentum_bars <= 0:
        return True, "OK"  # A2 disabled when bars=0

    if df is None or len(df) < momentum_bars + 1:
        return True, "OK"  # Not enough data, don't filter

    close_col = "close" if "close" in df.columns else "Close"
    closes = df[close_col].iloc[-(momentum_bars + 1) :].values

    if direction == "long":
        momentum_ok = all(closes[i] > closes[i - 1] for i in range(1, len(closes)))
    else:
        momentum_ok = all(closes[i] < closes[i - 1] for i in range(1, len(closes)))

    if not momentum_ok:
        return False, f"No {momentum_bars}-bar momentum"
    return True, "OK"


def check_volume(
    df: pd.DataFrame | None,
    volume_multiplier: float,
    volume_avg_bars: int = 21,
) -> tuple[bool, float]:
    """A3: Volume filter - current volume > Nx average.

    Args:
        df: OHLCV DataFrame with 'volume' column
        volume_multiplier: Minimum volume ratio
        volume_avg_bars: Bars for average calculation

    Returns:
        (True, volume_ratio) if volume OK, or (False, volume_ratio) if too low
    """
    if df is None or len(df) < volume_avg_bars:
        return True, 1.0  # Not enough data, don't filter

    vol_col = "volume" if "volume" in df.columns else "Volume"
    avg_volume = df[vol_col].iloc[-volume_avg_bars:-1].mean()
    current_volume = df[vol_col].iloc[-1]
    volume_ratio = current_volume / avg_volume if avg_volume > 0 else 0

    # Guard: NaN volume_ratio (from NaN data) should fail filter, not pass
    if pd.isna(volume_ratio):
        return False, 0.0

    if volume_ratio < volume_multiplier:
        return False, volume_ratio
    return True, volume_ratio


# =============================================================================
# Shared Helper Functions (H4: reduces ~400 LOC of duplication)
# =============================================================================


def _fmt(label: str, reason: str) -> str:
    """Prefix reason with portfolio label if provided."""
    return f"{label}: {reason}" if label else reason


def _common_entry_checks(
    signal: dict[str, Any],
    snapshot: PortfolioSnapshot,
    config: TradingConfig,
    label: str,
    *,
    min_quality: str = "GOOD",
    min_score: int = 45,
    vix_level: float = 0.0,
) -> EntryDecision | None:
    """Run checks common to all portfolios.

    Checks: quality, score, neutral guard, existing position, position limits,
    excluded symbols. Applies VIX penalty to score before quality check.

    Returns:
        EntryDecision on rejection, None if all checks pass.
    """
    symbol = signal.get("symbol", "")
    original_score = signal.get("score", 0)

    # Apply VIX penalty to score (soft filter)
    # Use fixed thresholds for VIX penalty: 25 (start) and 30 (increase)
    penalized_score, penalty = apply_vix_score_penalty(
        original_score, vix_level, vix_high_threshold=25.0, vix_very_high_threshold=30.0
    )

    ok, reason = check_quality(signal, min_quality)
    if not ok:
        return EntryDecision(False, _fmt(label, reason))

    # Forex scores are halved by TECHNICAL_SCALE (0.5x) — scale threshold down
    effective_min_score = int(min_score * FOREX_MIN_SCORE_SCALE) if is_forex(symbol) else min_score

    # Check score against penalized version
    if abs(penalized_score) < effective_min_score:
        penalty_msg = f" (VIX penalty: {penalty})" if penalty != 0 else ""
        return EntryDecision(
            False,
            _fmt(label, f"Score {abs(penalized_score)} below {effective_min_score}{penalty_msg}"),
        )

    ok, reason = check_neutral_guard(signal)
    if not ok:
        return EntryDecision(False, _fmt(label, reason))

    ok, reason = check_existing_position(symbol, snapshot.open_symbols)
    if not ok:
        return EntryDecision(False, reason)

    ok, reason = check_position_limits(symbol, snapshot, config)
    if not ok:
        return EntryDecision(False, reason)

    # Commission viability check
    if hasattr(config, "commission_threshold_pct") and config.commission_threshold_pct > 0:
        max_pct = config.positions.max_position_pct / 100  # stored as 15.0 = 15%
        estimated_value = snapshot.equity * max_pct
        ok, reason = check_commission_viable(signal, estimated_value, symbol, config)
        if not ok:
            return EntryDecision(False, _fmt(label, reason))

    # Per-symbol auto-blacklist check
    if hasattr(config, "auto_blacklist") and config.auto_blacklist.enabled:
        ok, reason = check_symbol_performance(symbol, snapshot, config)
        if not ok:
            return EntryDecision(False, _fmt(label, reason))

    # Daily entry limit check (use snapshot.name for portfolio, label may be empty)
    ok, reason = check_daily_entry_limit(snapshot, config, snapshot.name)
    if not ok:
        return EntryDecision(False, _fmt(label, reason))

    ok, reason = check_excluded(symbol, config.excluded_symbols, label)
    if not ok:
        return EntryDecision(False, reason)

    return None


def _stock_filters(
    symbol: str,
    direction: str,
    config: TradingConfig,
    label: str = "",
    *,
    current_regime: str = "SIDEWAYS",
    inverse_etfs: frozenset[str] = frozenset(),
    bull_etfs: frozenset[str] = frozenset(),
    sector_map: dict[str, str] | None = None,
    sector_counts: dict[str, int] | None = None,
    max_per_sector: int = 2,
    max_leveraged: int = 1,
    leveraged_count: int = 0,
) -> EntryDecision | None:
    """Regime + sector + leveraged checks for stock-like instruments.

    Returns:
        EntryDecision on rejection, None if all checks pass.
    """
    ok, reason = check_regime_etf(symbol, direction, current_regime, inverse_etfs, bull_etfs)
    if not ok:
        return EntryDecision(False, _fmt(label, reason))

    if sector_map and sector_counts:
        ok, reason = check_sector_limit(symbol, sector_map, sector_counts, max_per_sector)
        if not ok:
            return EntryDecision(False, _fmt(label, reason))

    ok, reason = check_leveraged_limit(
        symbol, leveraged_count, max_leveraged, config.leveraged_etfs
    )
    if not ok:
        return EntryDecision(False, _fmt(label, reason))

    return None


def _check_a2_a3(
    df: pd.DataFrame | None,
    direction: str,
    is_c: bool,
    config: TradingConfig,
    label: str = "",
    volume_avg_bars: int = 21,
) -> tuple[EntryDecision | None, float]:
    """A2 momentum + A3 volume filters.

    Returns:
        (EntryDecision on rejection or None, volume_ratio)
    """
    momentum_bars = config.crypto.momentum_bars if is_c else config.smart.momentum_bars
    volume_mult = config.crypto.volume_multiplier if is_c else config.smart.volume_multiplier

    ok, reason = check_momentum(df, direction, momentum_bars)
    if not ok:
        return EntryDecision(False, _fmt(label, reason)), 0.0

    vol_ok, volume_ratio = check_volume(df, volume_mult, volume_avg_bars)
    if not vol_ok:
        return (
            EntryDecision(
                False,
                _fmt(label, f"Low volume ({volume_ratio:.1f}x < {volume_mult}x)"),
            ),
            0.0,
        )

    return None, volume_ratio


def _check_dynamic_rr(
    signal: dict[str, Any],
    min_rr: float,
    label: str = "",
    vix_level: float = 0.0,
) -> EntryDecision | None:
    """Check dynamic R:R with rr<=0 guard (C1 fix).

    Returns EntryDecision on rejection, None if R:R is acceptable.
    """
    rr = signal.get("risk_reward", 0)
    # C1 FIX: reject R:R <= 0 (invalid: target at or behind entry)
    if rr <= 0:
        return EntryDecision(False, _fmt(label, f"Invalid R:R ({rr:.2f})"))
    if rr < min_rr:
        vix_str = f" (VIX={vix_level:.1f})" if vix_level > 0 else ""
        return EntryDecision(False, _fmt(label, f"R:R {rr:.2f} < {min_rr:.2f}{vix_str}"))
    return None


# =============================================================================
# Dynamic R:R Helpers (VIX-based thresholds for HYBRID and MAX)
# =============================================================================


def get_hybrid_dynamic_rr(
    cfg: HybridCryptoConfig | HybridStockConfig,
    vix_level: float,
    vix_high_threshold: float,
    vix_low_threshold: float,
) -> float:
    """Calculate dynamic R:R threshold for HYBRID based on VIX.

    Used for both crypto and stock paths (each with different thresholds).

    VIX Regimes:
        - HIGH (>vix_high_threshold): rr_high_vol
        - NORMAL (vix_low..vix_high): rr_normal_vol
        - LOW (<vix_low_threshold): rr_low_vol

    Args:
        cfg: Config with rr_high_vol, rr_normal_vol, rr_low_vol, dynamic_rr
        vix_level: Current VIX level
        vix_high_threshold: VIX level above which high-vol R:R applies (default 25)
        vix_low_threshold: VIX level below which low-vol R:R applies (default 15)

    Returns:
        Dynamic R:R threshold based on volatility regime
    """
    if not cfg.dynamic_rr:
        return cfg.rr_normal_vol

    if vix_level > vix_high_threshold:
        return cfg.rr_high_vol
    if vix_level < vix_low_threshold:
        return cfg.rr_low_vol
    return cfg.rr_normal_vol


def get_dynamic_rr(
    entry_config: MaxEntryConfig,
    vix_level: float,
    vix_high_threshold: float,
    vix_low_threshold: float,
) -> float:
    """
    Calculate dynamic R:R threshold based on VIX level.

    VIX Regimes:
        - HIGH (>vix_high_threshold): Require higher R:R due to volatility
        - NORMAL (vix_low..vix_high): Standard R:R requirement
        - LOW (<vix_low_threshold): Can accept lower R:R in calm markets

    Args:
        entry_config: MaxEntryConfig with rr_high_vol, rr_normal_vol, rr_low_vol
        vix_level: Current VIX level
        vix_high_threshold: VIX level above which high-vol R:R applies (default 25)
        vix_low_threshold: VIX level below which low-vol R:R applies (default 15)

    Returns:
        Dynamic R:R threshold based on volatility regime
    """
    if not entry_config.dynamic_rr:
        return entry_config.rr_normal_vol

    if vix_level > vix_high_threshold:
        return entry_config.rr_high_vol
    if vix_level < vix_low_threshold:
        return entry_config.rr_low_vol
    return entry_config.rr_normal_vol


# =============================================================================
# Portfolio-Specific Entry Decision Functions (H4: using shared helpers)
# =============================================================================


def can_enter_conservative(
    signal: dict[str, Any],
    snapshot: PortfolioSnapshot,
    config: TradingConfig,
    *,
    # I/O-dependent context (passed by production, ignored by backtests)
    current_regime: str = "SIDEWAYS",
    inverse_etfs: frozenset[str] = frozenset(),
    bull_etfs: frozenset[str] = frozenset(),
    sector_map: dict[str, str] | None = None,
    sector_counts: dict[str, int] | None = None,
    max_per_sector: int = 2,
    max_leveraged: int = 1,
    leveraged_count: int = 0,
    vix_level: float = 0.0,
) -> EntryDecision:
    """CONSERVATIVE entry decision: quality + score + regime + sector.

    Pure version of _can_enter_conservative(). Does NOT check:
    - Circuit breakers (I/O)
    - Correlation (I/O)
    - Calendar (I/O)
    - Sector regime (I/O)
    - EOD (I/O)

    Production wraps this function with I/O checks before calling.
    Backtests call this directly (optionally adding regime/sector context).
    """
    thresholds = config.get_entry_thresholds("conservative")

    # Common checks: quality, score, neutral, existing, limits, excluded
    reject = _common_entry_checks(
        signal,
        snapshot,
        config,
        "",
        min_quality=thresholds.min_quality,
        min_score=thresholds.min_score,
        vix_level=vix_level,
    )
    if reject:
        return reject

    symbol = signal.get("symbol", "")
    direction = get_direction(signal)
    is_c = is_crypto(symbol) and not is_crypto_futures(symbol)

    # R:R and ER
    ok, reason = check_risk_reward(
        signal, config.risk.min_risk_reward, is_c, config.crypto.min_rr_ratio
    )
    if not ok:
        return EntryDecision(False, reason)
    ok, reason = check_efficiency_ratio(
        signal,
        config.get_er("conservative", False),
        is_c,
        config.get_er("conservative", True),
        is_forex_symbol=is_forex(symbol),
    )
    if not ok:
        return EntryDecision(False, reason)

    # Stock filters: regime, sector, leveraged
    reject = _stock_filters(
        symbol,
        direction,
        config,
        "",
        current_regime=current_regime,
        inverse_etfs=inverse_etfs,
        bull_etfs=bull_etfs,
        sector_map=sector_map,
        sector_counts=sector_counts,
        max_per_sector=max_per_sector,
        max_leveraged=max_leveraged,
        leveraged_count=leveraged_count,
    )
    if reject:
        return reject

    return EntryDecision(True, "OK", direction)


def can_enter_smart(
    signal: dict[str, Any],
    snapshot: PortfolioSnapshot,
    config: TradingConfig,
    *,
    df: pd.DataFrame | None = None,
    current_regime: str = "SIDEWAYS",
    inverse_etfs: frozenset[str] = frozenset(),
    bull_etfs: frozenset[str] = frozenset(),
    sector_map: dict[str, str] | None = None,
    sector_counts: dict[str, int] | None = None,
    max_per_sector: int = 2,
    max_leveraged: int = 1,
    leveraged_count: int = 0,
    volume_avg_bars: int = 21,
    vix_level: float = 0.0,
) -> EntryDecision:
    """SMART entry decision: CON base + A2 momentum + A3 volume.

    Adds SMART-specific filters on top of CONSERVATIVE base.
    """
    thresholds = config.get_entry_thresholds("smart")

    # Common checks
    reject = _common_entry_checks(
        signal,
        snapshot,
        config,
        "",
        min_quality=thresholds.min_quality,
        min_score=thresholds.min_score,
        vix_level=vix_level,
    )
    if reject:
        return reject

    symbol = signal.get("symbol", "")
    direction = get_direction(signal)
    is_c = is_crypto(symbol) and not is_crypto_futures(symbol)

    # R:R and ER
    ok, reason = check_risk_reward(
        signal, config.risk.min_risk_reward, is_c, config.crypto.min_rr_ratio
    )
    if not ok:
        return EntryDecision(False, reason)
    ok, reason = check_efficiency_ratio(
        signal,
        config.get_er("smart", False),
        is_c,
        config.get_er("smart", True),
        is_forex_symbol=is_forex(symbol),
    )
    if not ok:
        return EntryDecision(False, reason)

    # Stock filters
    reject = _stock_filters(
        symbol,
        direction,
        config,
        "",
        current_regime=current_regime,
        inverse_etfs=inverse_etfs,
        bull_etfs=bull_etfs,
        sector_map=sector_map,
        sector_counts=sector_counts,
        max_per_sector=max_per_sector,
        max_leveraged=max_leveraged,
        leveraged_count=leveraged_count,
    )
    if reject:
        return reject

    # SMART additions: A2 + A3
    a2a3_reject, volume_ratio = _check_a2_a3(df, direction, is_c, config, "", volume_avg_bars)
    if a2a3_reject:
        return a2a3_reject

    # H1: return volume_ratio via EntryDecision, not signal mutation
    return EntryDecision(True, "OK", direction, volume_ratio)


def can_enter_hybrid(
    signal: dict[str, Any],
    snapshot: PortfolioSnapshot,
    config: TradingConfig,
    *,
    df: pd.DataFrame | None = None,
    current_regime: str = "SIDEWAYS",
    inverse_etfs: frozenset[str] = frozenset(),
    bull_etfs: frozenset[str] = frozenset(),
    sector_map: dict[str, str] | None = None,
    sector_counts: dict[str, int] | None = None,
    max_per_sector: int = 2,
    max_leveraged: int = 1,
    leveraged_count: int = 0,
    volume_avg_bars: int = 21,
    vix_level: float = 20.0,
) -> EntryDecision:
    """HYBRID entry decision: dynamic R:R for both crypto and stocks.

    Crypto path: same as MAX (dynamic R:R 2.0/1.5/1.2 + A2/A3 filters).
    Stocks path: CARVER filters + dynamic R:R (2.0/1.7/1.4).
    """
    symbol = signal.get("symbol", "")
    is_c = is_crypto(symbol) and not is_crypto_futures(symbol)

    # Common checks: quality uses global threshold, score is per-asset (below)
    thresholds = config.get_entry_thresholds("hybrid")
    reject = _common_entry_checks(
        signal,
        snapshot,
        config,
        "HYBRID",
        min_quality=thresholds.min_quality,
        # Score: use per-asset threshold from hybrid config
        min_score=(config.hybrid_crypto.min_score if is_c else config.hybrid_stock.min_score),
        vix_level=vix_level,
    )
    if reject:
        return reject

    direction = get_direction(signal)

    if is_c:
        # ===== SAME AS MAX FOR CRYPTO =====
        hc_cfg = config.hybrid_crypto

        # C1 FIX: Dynamic R:R with rr<=0 guard
        min_rr = get_hybrid_dynamic_rr(hc_cfg, vix_level, config.vix.rr_high, config.vix.rr_low)
        rr_reject = _check_dynamic_rr(signal, min_rr, "HYBRID", vix_level)
        if rr_reject:
            return rr_reject

        # Efficiency ratio
        ok, reason = check_efficiency_ratio(
            signal,
            config.get_er("hybrid", False),
            is_c,
            config.get_er("hybrid", True),
            is_forex_symbol=is_forex(symbol),
        )
        if not ok:
            return EntryDecision(False, _fmt("HYBRID", reason))

        # A2 + A3 (crypto-relaxed)
        a2a3_reject, volume_ratio = _check_a2_a3(
            df, direction, is_c, config, "HYBRID", volume_avg_bars
        )
        if a2a3_reject:
            return a2a3_reject

        return EntryDecision(True, "OK", direction, volume_ratio)

    # ===== CARVER CRITERIA FOR STOCKS + DYNAMIC R:R =====
    hs_cfg = config.hybrid_stock

    # C1 FIX: Dynamic R:R with rr<=0 guard
    min_rr = get_hybrid_dynamic_rr(hs_cfg, vix_level, config.vix.rr_high, config.vix.rr_low)
    rr_reject = _check_dynamic_rr(signal, min_rr, "HYBRID", vix_level)
    if rr_reject:
        return rr_reject

    # Efficiency ratio
    ok, reason = check_efficiency_ratio(
        signal,
        config.get_er("hybrid", False),
        is_c,
        config.get_er("hybrid", True),
        is_forex_symbol=is_forex(symbol),
    )
    if not ok:
        return EntryDecision(False, _fmt("HYBRID", reason))

    # Stock filters
    reject = _stock_filters(
        symbol,
        direction,
        config,
        "HYBRID",
        current_regime=current_regime,
        inverse_etfs=inverse_etfs,
        bull_etfs=bull_etfs,
        sector_map=sector_map,
        sector_counts=sector_counts,
        max_per_sector=max_per_sector,
        max_leveraged=max_leveraged,
        leveraged_count=leveraged_count,
    )
    if reject:
        return reject

    return EntryDecision(True, "OK", direction)


def can_enter_carver(
    signal: dict[str, Any],
    snapshot: PortfolioSnapshot,
    config: TradingConfig,
    *,
    current_regime: str = "SIDEWAYS",
    inverse_etfs: frozenset[str] = frozenset(),
    bull_etfs: frozenset[str] = frozenset(),
    sector_map: dict[str, str] | None = None,
    sector_counts: dict[str, int] | None = None,
    max_per_sector: int = 2,
    max_leveraged: int = 1,
    leveraged_count: int = 0,
    vix_level: float = 0.0,
) -> EntryDecision:
    """CARVER entry decision: same filters as CONSERVATIVE.

    Position sizing (ATR + Kelly + transitions) is handled separately
    by the position sizer, not the entry filter.
    """
    thresholds = config.get_entry_thresholds("carver")

    # Common checks
    reject = _common_entry_checks(
        signal,
        snapshot,
        config,
        "",
        min_quality=thresholds.min_quality,
        min_score=thresholds.min_score,
        vix_level=vix_level,
    )
    if reject:
        return reject

    symbol = signal.get("symbol", "")
    direction = get_direction(signal)
    is_c = is_crypto(symbol) and not is_crypto_futures(symbol)

    # R:R and ER
    ok, reason = check_risk_reward(
        signal, config.risk.min_risk_reward, is_c, config.crypto.min_rr_ratio
    )
    if not ok:
        return EntryDecision(False, reason)
    ok, reason = check_efficiency_ratio(
        signal,
        config.get_er("carver", False),
        is_c,
        config.get_er("carver", True),
        is_forex_symbol=is_forex(symbol),
    )
    if not ok:
        return EntryDecision(False, reason)

    # Stock filters
    reject = _stock_filters(
        symbol,
        direction,
        config,
        "",
        current_regime=current_regime,
        inverse_etfs=inverse_etfs,
        bull_etfs=bull_etfs,
        sector_map=sector_map,
        sector_counts=sector_counts,
        max_per_sector=max_per_sector,
        max_leveraged=max_leveraged,
        leveraged_count=leveraged_count,
    )
    if reject:
        return reject

    return EntryDecision(True, "OK", direction)


# -----------------------------------------------------------------------------
# MAX Portfolio Entry Filter (CPCV-Optimized)
# -----------------------------------------------------------------------------


def can_enter_max(
    signal: dict[str, Any],
    snapshot: PortfolioSnapshot,
    config: TradingConfig,
    *,
    df: pd.DataFrame | None = None,
    current_regime: str = "SIDEWAYS",
    inverse_etfs: frozenset[str] = frozenset(),
    bull_etfs: frozenset[str] = frozenset(),
    sector_map: dict[str, str] | None = None,
    sector_counts: dict[str, int] | None = None,
    max_per_sector: int = 2,
    max_leveraged: int = 1,
    leveraged_count: int = 0,
    vix_level: float = 20.0,
    volume_avg_bars: int = 21,
) -> EntryDecision:
    """MAX portfolio entry: CPCV-optimized with dynamic R:R.

    Features:
        - Asset-class-specific thresholds (crypto: 45, stocks: 50)
        - Dynamic R:R based on VIX (higher R:R in volatile markets)
        - SMART-style A2 (momentum) and A3 (volume) filters
        - All CONSERVATIVE defensive filters

    Args:
        signal: Signal dict with symbol, quality, score, direction, risk_reward
        snapshot: PortfolioSnapshot with open positions and equity
        config: TradingConfig with max_portfolio settings
        df: OHLCV DataFrame for momentum/volume checks
        current_regime: Market regime (BULLISH, BEARISH, SIDEWAYS, etc.)
        inverse_etfs: Set of inverse ETF symbols
        bull_etfs: Set of bullish ETF symbols
        sector_map: Symbol -> sector mapping
        sector_counts: Current positions per sector
        max_per_sector: Max positions per sector
        max_leveraged: Max leveraged ETF positions
        leveraged_count: Current leveraged ETF positions
        vix_level: Current VIX level for dynamic R:R
        volume_avg_bars: Bars for volume average calculation

    Returns:
        EntryDecision with allowed status, reason, and direction
    """
    symbol = signal.get("symbol", "")
    is_c = is_crypto(symbol) and not is_crypto_futures(symbol)

    # Get asset-class-specific config
    entry_cfg = config.max_portfolio.entry_crypto if is_c else config.max_portfolio.entry_stock
    # Common checks with per-asset-class thresholds
    reject = _common_entry_checks(
        signal,
        snapshot,
        config,
        "MAX",
        min_quality=entry_cfg.min_quality,
        min_score=entry_cfg.min_score,
        vix_level=vix_level,
    )
    if reject:
        return reject

    direction = get_direction(signal)

    # C1 FIX: Dynamic R:R with rr<=0 guard
    min_rr = get_dynamic_rr(entry_cfg, vix_level, config.vix.rr_high, config.vix.rr_low)
    rr_reject = _check_dynamic_rr(signal, min_rr, "MAX", vix_level)
    if rr_reject:
        return rr_reject

    # Efficiency ratio
    ok, reason = check_efficiency_ratio(
        signal,
        config.get_er("max", False),
        is_c,
        config.get_er("max", True),
        is_forex_symbol=is_forex(symbol),
    )
    if not ok:
        return EntryDecision(False, _fmt("MAX", reason))

    # Stock filters
    reject = _stock_filters(
        symbol,
        direction,
        config,
        "MAX",
        current_regime=current_regime,
        inverse_etfs=inverse_etfs,
        bull_etfs=bull_etfs,
        sector_map=sector_map,
        sector_counts=sector_counts,
        max_per_sector=max_per_sector,
        max_leveraged=max_leveraged,
        leveraged_count=leveraged_count,
    )
    if reject:
        return reject

    # MAX additions: A2 + A3
    a2a3_reject, volume_ratio = _check_a2_a3(df, direction, is_c, config, "MAX", volume_avg_bars)
    if a2a3_reject:
        return a2a3_reject

    # H1: return volume_ratio via EntryDecision, not signal mutation
    return EntryDecision(True, "OK", direction, volume_ratio)
