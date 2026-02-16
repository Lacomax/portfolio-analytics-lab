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

from dataclasses import dataclass
from typing import Any

import pandas as pd

from src.core.symbol_classifier import (
    is_asian,
    is_cfd_index,
    is_crypto,
    is_crypto_futures,
    is_emerging,
    is_european,
    is_forex,
    is_futures,
    is_leveraged_etf,
)
from src.core.trading_config import (
    HybridCryptoConfig,
    HybridStockConfig,
    MaxEntryConfig,
    TradingConfig,
)
from src.core.types import PortfolioSnapshot


@dataclass
class EntryDecision:
    """Result of an entry filter check."""

    can_enter: bool
    reason: str
    direction: str = ""  # 'long' or 'short' (set by score check)


# =============================================================================
# Individual Pure Filters
# =============================================================================


def check_quality(
    signal: dict[str, Any],
    min_quality: str = "GOOD",
) -> tuple[bool, str]:
    """Check signal quality meets minimum threshold.

    Quality hierarchy: EXCELLENT > GOOD > FAIR > POOR
    """
    quality = signal.get("entry_quality", "")
    accepted = {"EXCELLENT", "GOOD"} if min_quality == "GOOD" else {"EXCELLENT"}
    if quality not in accepted:
        return False, f"Not {'/'.join(sorted(accepted))} quality"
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
    """Get trade direction from signal score."""
    score = signal.get("score", 0)
    return "long" if score > 0 else "short"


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

    # ALL futures including crypto futures (MET-FUT) share the futures pool
    if is_futures(symbol) or is_crypto_futures(symbol):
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

    # US stocks limit
    from src.core.symbol_classifier import is_us_stock as _is_us

    if _is_us(symbol) and snapshot.num_us_stocks >= limits.max_us_stocks:
        return False, f"Max US stock positions ({limits.max_us_stocks})"

    # International limit
    if (
        is_european(symbol) or is_asian(symbol) or is_emerging(symbol)
    ) and snapshot.num_international >= limits.max_international:
        return False, f"Max international positions ({limits.max_international})"

    # Total stock limit (crypto, crypto futures, futures, forex don't count as stocks)
    if (
        not is_crypto(symbol)
        and not is_crypto_futures(symbol)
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
) -> tuple[bool, str]:
    """Check Perry Kaufman Efficiency Ratio (skip choppy markets)."""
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

    closes = df["close"].iloc[-(momentum_bars + 1) :].values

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

    avg_volume = df["volume"].iloc[-volume_avg_bars:-1].mean()
    current_volume = df["volume"].iloc[-1]
    volume_ratio = current_volume / avg_volume if avg_volume > 0 else 0

    # Guard: NaN volume_ratio (from NaN data) should fail filter, not pass
    if pd.isna(volume_ratio):
        return False, 0.0

    if volume_ratio < volume_multiplier:
        return False, volume_ratio
    return True, volume_ratio


# =============================================================================
# Portfolio-Specific Entry Decision Functions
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
    symbol = signal.get("symbol", "")
    thresholds = config.get_entry_thresholds("conservative")

    # Quality
    ok, reason = check_quality(signal, thresholds.min_quality)
    if not ok:
        return EntryDecision(False, reason)

    # Score
    ok, reason = check_score(signal, thresholds.min_score)
    if not ok:
        return EntryDecision(False, reason)

    # Neutral guard
    ok, reason = check_neutral_guard(signal)
    if not ok:
        return EntryDecision(False, reason)

    direction = get_direction(signal)

    # Existing position
    ok, reason = check_existing_position(symbol, snapshot.open_symbols)
    if not ok:
        return EntryDecision(False, reason)

    # Position limits
    ok, reason = check_position_limits(symbol, snapshot, config)
    if not ok:
        return EntryDecision(False, reason)

    # Excluded symbols (quantum)
    ok, reason = check_excluded(symbol, config.excluded_symbols, "CON")
    if not ok:
        return EntryDecision(False, reason)

    # R:R and ER
    is_c = is_crypto(symbol) and not is_crypto_futures(symbol)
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
    )
    if not ok:
        return EntryDecision(False, reason)

    # Regime filter for leveraged ETFs
    ok, reason = check_regime_etf(
        symbol, direction, current_regime, inverse_etfs, bull_etfs
    )
    if not ok:
        return EntryDecision(False, reason)

    # Sector concentration
    if sector_map and sector_counts:
        ok, reason = check_sector_limit(
            symbol, sector_map, sector_counts, max_per_sector
        )
        if not ok:
            return EntryDecision(False, reason)

    # Leveraged limit
    ok, reason = check_leveraged_limit(
        symbol, leveraged_count, max_leveraged, config.leveraged_etfs
    )
    if not ok:
        return EntryDecision(False, reason)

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
) -> EntryDecision:
    """SMART entry decision: CON base + A2 momentum + A3 volume.

    Adds SMART-specific filters on top of CONSERVATIVE base.
    """
    symbol = signal.get("symbol", "")
    thresholds = config.get_entry_thresholds("smart")

    # Quality
    ok, reason = check_quality(signal, thresholds.min_quality)
    if not ok:
        return EntryDecision(False, reason)

    # Score
    ok, reason = check_score(signal, thresholds.min_score)
    if not ok:
        return EntryDecision(False, reason)

    # Neutral guard
    ok, reason = check_neutral_guard(signal)
    if not ok:
        return EntryDecision(False, reason)

    direction = get_direction(signal)

    # Existing position
    ok, reason = check_existing_position(symbol, snapshot.open_symbols)
    if not ok:
        return EntryDecision(False, reason)

    # Position limits
    ok, reason = check_position_limits(symbol, snapshot, config)
    if not ok:
        return EntryDecision(False, reason)

    # Excluded
    ok, reason = check_excluded(symbol, config.excluded_symbols, "SMART")
    if not ok:
        return EntryDecision(False, reason)

    # R:R and ER
    is_c = is_crypto(symbol) and not is_crypto_futures(symbol)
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
    )
    if not ok:
        return EntryDecision(False, reason)

    # Regime filter for leveraged ETFs
    ok, reason = check_regime_etf(
        symbol, direction, current_regime, inverse_etfs, bull_etfs
    )
    if not ok:
        return EntryDecision(False, reason)

    # Sector concentration
    if sector_map and sector_counts:
        ok, reason = check_sector_limit(
            symbol, sector_map, sector_counts, max_per_sector
        )
        if not ok:
            return EntryDecision(False, reason)

    # Leveraged limit
    ok, reason = check_leveraged_limit(
        symbol, leveraged_count, max_leveraged, config.leveraged_etfs
    )
    if not ok:
        return EntryDecision(False, reason)

    # ===== SMART ADDITIONS (A2, A3) =====
    # Use crypto-specific relaxed parameters
    momentum_bars = config.crypto.momentum_bars if is_c else config.smart.momentum_bars
    volume_mult = (
        config.crypto.volume_multiplier if is_c else config.smart.volume_multiplier
    )

    # A2: Momentum confirmation
    ok, reason = check_momentum(df, direction, momentum_bars)
    if not ok:
        return EntryDecision(False, reason)

    # A3: Volume filter
    vol_ok, volume_ratio = check_volume(df, volume_mult, volume_avg_bars)
    if not vol_ok:
        return EntryDecision(
            False, f"Low volume ({volume_ratio:.1f}x < {volume_mult}x)"
        )

    # Note: signal dict mutation is intentional — carries volume_ratio to _enter_position
    signal["volume_ratio"] = volume_ratio

    return EntryDecision(True, "OK", direction)


def _get_hybrid_dynamic_rr(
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
    elif vix_level < vix_low_threshold:
        return cfg.rr_low_vol
    else:
        return cfg.rr_normal_vol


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
    thresholds = config.get_entry_thresholds("hybrid")

    # Quality (both paths)
    ok, reason = check_quality(signal, thresholds.min_quality)
    if not ok:
        return EntryDecision(False, f"HYBRID: {reason}")

    # Neutral guard
    ok, reason = check_neutral_guard(signal)
    if not ok:
        return EntryDecision(False, f"HYBRID: {reason}")

    direction = get_direction(signal)

    # Existing position
    ok, reason = check_existing_position(symbol, snapshot.open_symbols)
    if not ok:
        return EntryDecision(False, reason)

    # Position limits
    ok, reason = check_position_limits(symbol, snapshot, config)
    if not ok:
        return EntryDecision(False, reason)

    is_c = is_crypto(symbol) and not is_crypto_futures(symbol)

    # Excluded symbols (applies to both crypto and stocks)
    ok, reason = check_excluded(symbol, config.excluded_symbols, "HYBRID")
    if not ok:
        return EntryDecision(False, reason)

    if is_c:
        # ===== SAME AS MAX FOR CRYPTO =====
        hc_cfg = config.hybrid_crypto

        # Asset-class-specific score threshold
        ok, reason = check_score(signal, hc_cfg.min_score)
        if not ok:
            return EntryDecision(False, f"HYBRID: {reason}")

        # Dynamic R:R based on VIX (same as MAX crypto)
        min_rr = _get_hybrid_dynamic_rr(
            hc_cfg, vix_level, config.vix.rr_high, config.vix.rr_low
        )
        rr = signal.get("risk_reward", 0)
        if rr > 0 and rr < min_rr:
            return EntryDecision(
                False,
                f"HYBRID: R:R {rr:.2f} < {min_rr:.2f} (VIX={vix_level:.1f})",
            )

        # Efficiency ratio
        ok, reason = check_efficiency_ratio(
            signal,
            config.get_er("hybrid", False),
            is_c,
            config.get_er("hybrid", True),
        )
        if not ok:
            return EntryDecision(False, f"HYBRID: {reason}")

        # A2: Momentum (crypto-relaxed, retained from SMART path)
        ok, reason = check_momentum(df, direction, config.crypto.momentum_bars)
        if not ok:
            return EntryDecision(False, f"HYBRID: {reason} (crypto)")

        # A3: Volume (crypto-relaxed, retained from SMART path)
        vol_ok, vol_ratio = check_volume(
            df, config.crypto.volume_multiplier, volume_avg_bars
        )
        if not vol_ok:
            return EntryDecision(
                False,
                f"HYBRID: Low volume ({vol_ratio:.1f}x < {config.crypto.volume_multiplier}x)",
            )
        # Note: signal dict mutation is intentional -- carries volume_ratio to _enter_position
        signal["volume_ratio"] = vol_ratio

    else:
        # ===== CARVER CRITERIA FOR STOCKS + DYNAMIC R:R =====
        hs_cfg = config.hybrid_stock

        # Score (hybrid stock threshold)
        ok, reason = check_score(signal, hs_cfg.min_score)
        if not ok:
            return EntryDecision(False, f"HYBRID: {reason}")

        # Dynamic R:R based on VIX (2.0/1.7/1.4)
        min_rr = _get_hybrid_dynamic_rr(
            hs_cfg, vix_level, config.vix.rr_high, config.vix.rr_low
        )
        rr = signal.get("risk_reward", 0)
        if rr > 0 and rr < min_rr:
            return EntryDecision(
                False,
                f"HYBRID: R:R {rr:.2f} < {min_rr:.2f} (VIX={vix_level:.1f})",
            )

        # Efficiency ratio
        ok, reason = check_efficiency_ratio(
            signal,
            config.get_er("hybrid", False),
            is_c,
            config.get_er("hybrid", True),
        )
        if not ok:
            return EntryDecision(False, f"HYBRID: {reason}")

        # Regime filter for leveraged ETFs
        ok, reason = check_regime_etf(
            symbol, direction, current_regime, inverse_etfs, bull_etfs
        )
        if not ok:
            return EntryDecision(False, f"HYBRID: {reason}")

        # Sector concentration
        if sector_map and sector_counts:
            ok, reason = check_sector_limit(
                symbol, sector_map, sector_counts, max_per_sector
            )
            if not ok:
                return EntryDecision(False, f"HYBRID: {reason}")

        # Leveraged limit
        ok, reason = check_leveraged_limit(
            symbol, leveraged_count, max_leveraged, config.leveraged_etfs
        )
        if not ok:
            return EntryDecision(False, f"HYBRID: {reason}")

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
) -> EntryDecision:
    """CARVER entry decision: same filters as CONSERVATIVE.

    Position sizing (ATR + Kelly + transitions) is handled separately
    by the position sizer, not the entry filter.
    """
    symbol = signal.get("symbol", "")
    thresholds = config.get_entry_thresholds("carver")

    # Quality
    ok, reason = check_quality(signal, thresholds.min_quality)
    if not ok:
        return EntryDecision(False, reason)

    # Score
    ok, reason = check_score(signal, thresholds.min_score)
    if not ok:
        return EntryDecision(False, reason)

    # Neutral guard
    ok, reason = check_neutral_guard(signal)
    if not ok:
        return EntryDecision(False, f"CARVER: {reason}")

    direction = get_direction(signal)

    # Existing position
    ok, reason = check_existing_position(symbol, snapshot.open_symbols)
    if not ok:
        return EntryDecision(False, reason)

    # Position limits
    ok, reason = check_position_limits(symbol, snapshot, config)
    if not ok:
        return EntryDecision(False, reason)

    # Excluded
    ok, reason = check_excluded(symbol, config.excluded_symbols, "CARVER")
    if not ok:
        return EntryDecision(False, reason)

    # R:R and ER
    is_c = is_crypto(symbol) and not is_crypto_futures(symbol)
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
    )
    if not ok:
        return EntryDecision(False, reason)

    # Regime filter for leveraged ETFs
    ok, reason = check_regime_etf(
        symbol, direction, current_regime, inverse_etfs, bull_etfs
    )
    if not ok:
        return EntryDecision(False, reason)

    # Sector concentration
    if sector_map and sector_counts:
        ok, reason = check_sector_limit(
            symbol, sector_map, sector_counts, max_per_sector
        )
        if not ok:
            return EntryDecision(False, reason)

    # Leveraged limit
    ok, reason = check_leveraged_limit(
        symbol, leveraged_count, max_leveraged, config.leveraged_etfs
    )
    if not ok:
        return EntryDecision(False, reason)

    return EntryDecision(True, "OK", direction)


# -----------------------------------------------------------------------------
# MAX Portfolio Entry Filter (CPCV-Optimized)
# -----------------------------------------------------------------------------


def _get_dynamic_rr(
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
    elif vix_level < vix_low_threshold:
        return entry_config.rr_low_vol
    else:
        return entry_config.rr_normal_vol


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
    if is_c:
        entry_cfg = config.max_portfolio.entry_crypto
    else:
        entry_cfg = config.max_portfolio.entry_stock

    if entry_cfg is None:
        return EntryDecision(False, "MAX: missing entry config for asset class")

    # Quality
    ok, reason = check_quality(signal, entry_cfg.min_quality)
    if not ok:
        return EntryDecision(False, f"MAX: {reason}")

    # Asset-class-specific score threshold
    ok, reason = check_score(signal, entry_cfg.min_score)
    if not ok:
        return EntryDecision(False, f"MAX: {reason}")

    # Neutral guard
    ok, reason = check_neutral_guard(signal)
    if not ok:
        return EntryDecision(False, f"MAX: {reason}")

    direction = get_direction(signal)

    # Existing position
    ok, reason = check_existing_position(symbol, snapshot.open_symbols)
    if not ok:
        return EntryDecision(False, reason)

    # Position limits
    ok, reason = check_position_limits(symbol, snapshot, config)
    if not ok:
        return EntryDecision(False, reason)

    # Excluded symbols
    ok, reason = check_excluded(symbol, config.excluded_symbols, "MAX")
    if not ok:
        return EntryDecision(False, reason)

    # Dynamic R:R based on VIX
    min_rr = _get_dynamic_rr(
        entry_cfg, vix_level, config.vix.rr_high, config.vix.rr_low
    )
    rr = signal.get("risk_reward", 0)
    if rr > 0 and rr < min_rr:
        return EntryDecision(
            False,
            f"MAX: R:R {rr:.2f} < {min_rr:.2f} (VIX={vix_level:.1f})",
        )

    # Efficiency ratio
    ok, reason = check_efficiency_ratio(
        signal,
        config.get_er("max", False),
        is_c,
        config.get_er("max", True),
    )
    if not ok:
        return EntryDecision(False, f"MAX: {reason}")

    # Regime filter for leveraged ETFs
    ok, reason = check_regime_etf(
        symbol, direction, current_regime, inverse_etfs, bull_etfs
    )
    if not ok:
        return EntryDecision(False, f"MAX: {reason}")

    # Sector concentration
    if sector_map and sector_counts:
        ok, reason = check_sector_limit(
            symbol, sector_map, sector_counts, max_per_sector
        )
        if not ok:
            return EntryDecision(False, f"MAX: {reason}")

    # Leveraged limit
    ok, reason = check_leveraged_limit(
        symbol, leveraged_count, max_leveraged, config.leveraged_etfs
    )
    if not ok:
        return EntryDecision(False, f"MAX: {reason}")

    # ===== MAX ADDITIONS (SMART-style A2, A3) =====
    # Use crypto-specific relaxed parameters
    momentum_bars = config.crypto.momentum_bars if is_c else config.smart.momentum_bars
    volume_mult = (
        config.crypto.volume_multiplier if is_c else config.smart.volume_multiplier
    )

    # A2: Momentum confirmation
    ok, reason = check_momentum(df, direction, momentum_bars)
    if not ok:
        return EntryDecision(False, f"MAX: {reason}")

    # A3: Volume filter
    vol_ok, volume_ratio = check_volume(df, volume_mult, volume_avg_bars)
    if not vol_ok:
        return EntryDecision(
            False, f"MAX: Low volume ({volume_ratio:.1f}x < {volume_mult}x)"
        )

    # Note: signal dict mutation is intentional — carries volume_ratio to _enter_position
    signal["volume_ratio"] = volume_ratio

    return EntryDecision(True, "OK", direction)
