"""
Exit Engine - Shared Exit Logic for Production and Backtests.

Extracted from paper_trader_v3.py:3623-3741 (_update_position) and
3743-3841 (_check_smart_exits, _check_hybrid_exits).

Implements ALL exit conditions as pure functions:
    1. Stop loss check
    2. Breakeven (dynamic, cost-based)
    3. ATR trailing stop (stock/crypto/leveraged with CORRECT multipliers)
    4. Tiered trailing (Tier1 +1.5% -> 1.0x ATR, Tier2 +3.0% -> 0.75x ATR)
    5. Target exit
    6. Time exit (crypto 24h, SMART A4 48h)
    7. Partial exit (SMART A1: 50% at +2.5%)

BUG FIXES vs backtests:
    - ATR trail: stock=2.0, crypto=1.5 (several backtests had these INVERTED)
    - ATR formula: uses Wilder smoothing (not arithmetic mean)
    - MAX_POSITIONS: reads from config (not hardcoded 5)

Design:
    - Pure functions: no I/O, no network, no logging in hot path
    - Position is mutated in place (same as production)
    - Returns ExitDecision with reason and price
    - Side effects (Telegram, logging, state save) handled by caller
"""

import math
from datetime import UTC, datetime

from src.core.commission import calculate_commission
from src.core.symbol_registry import (
    is_crypto,
    is_crypto_futures,
    is_forex,
    is_futures,
)
from src.core.trading_config import TradingConfig
from src.core.types import ExitDecision, ExitReason, Position

# SEC-1 (2026-04-17): minimum trail distance as fraction of entry price.
# Floors trail distance in _update_trailing_stop() to prevent stops tighter
# than typical bid-ask spreads on low-ATR instruments. 5 bps (0.05%) sits
# below most major spreads (forex majors ~1bp, US blue-chips ~2bps) and
# above pathological CFD/low-vol cases (~10-50bps), so only the tier-2
# trailing on instruments with genuinely low ATR gets floored.
_MIN_TRAIL_DISTANCE_PCT = 0.0005


def evaluate_exit(
    position: Position,
    current_price: float,
    config: TradingConfig,
    *,
    # Time context (production passes current time, backtests pass bar index)
    now: datetime | None = None,
    current_bar: int | None = None,
    # Adaptive ATR multiplier (from automation module, defaults to 1.0x)
    adaptive_atr_multiplier: float = 1.0,
    # Portfolio name for SMART/HYBRID-specific exits
    portfolio_name: str = "",
    # Hours per bar for backtest mode (varies by symbol timeframe)
    bar_size_hours: float = 4.0,
) -> ExitDecision:
    """Evaluate whether a position should be exited.

    This is the MAIN exit function that replaces _update_position() in
    paper_trader_v3.py. It checks all exit conditions in priority order
    and mutates the position's trailing stop / breakeven state.

    Args:
        position: Open position (mutated in place for trailing stop updates)
        current_price: Current market price
        config: Trading configuration
        now: Current datetime (production). None for backtests using bars.
        current_bar: Current bar index (backtests). None for production.
        adaptive_atr_multiplier: ATR multiplier from automation (F1), default 1.0
        portfolio_name: Portfolio name for SMART/HYBRID-specific exits
        bar_size_hours: Hours per bar for backtest mode (e.g. 1.0 for 1h, 4.0 for 4h).
            Used to convert bar count to approximate hours for time-based exits.
            Only relevant when using current_bar (ignored when using now).

    Returns:
        ExitDecision with should_exit, exit_reason, exit_price
    """
    ec = config.exit

    # --- Guard: reject invalid prices (bad data / API failure) ---
    # IEEE 754: NaN <= 0 returns False, so NaN bypasses a plain <= 0 check
    # and corrupts position tracking via update_price_tracking.
    if math.isnan(current_price) or current_price <= 0:
        return ExitDecision(should_exit=False)

    # --- Update price tracking ---
    position.update_price_tracking(current_price)

    pnl_pct = position.get_pnl_pct(current_price)
    sym = position.symbol

    # --- 1. Check stop loss / trailing stop hit ---
    # Checked FIRST (before time exits) so that a position below its stop
    # is correctly recorded as STOP_LOSS, not TIME_EXIT.  The stop is
    # evaluated at its PREVIOUS-cycle level; trailing-stop updates (steps
    # 5-7) happen after this check, which is correct.
    # F004: A NaN trailing_stop must fall through to stop_loss rather than
    # silently skip the stop check. IEEE 754 makes `NaN > 0` return False, so
    # without the isnan check a corrupt trailing_stop disables the stop.
    _ts = position.trailing_stop
    stop = _ts if _ts is not None and not math.isnan(_ts) else position.stop_loss
    # Guard: only check stop if we have a valid stop price (> 0 and not NaN)
    if stop is not None and not math.isnan(stop) and stop > 0:
        stop_result = _check_stop_hit(position, current_price, stop)
        if stop_result:
            return stop_result

    # --- 2. Time-based exit for crypto + crypto futures (ALL portfolios) ---
    crypto_max_hold = config.crypto.max_hold_hours
    if (
        (is_crypto(sym) or is_crypto_futures(sym))
        and crypto_max_hold > 0
        and _check_time_exit(
            position,
            crypto_max_hold,
            now,
            current_bar,
            bar_size_hours=bar_size_hours,
        )
    ):
        return ExitDecision(
            should_exit=True,
            exit_reason=f"{ExitReason.TIME_EXIT} (crypto >{crypto_max_hold}h)",
            exit_price=current_price,
        )

    # --- 2b. Time-based exit for forex (ALL portfolios) ---
    if (
        is_forex(sym)
        and config.forex.max_hold_hours > 0
        and _check_time_exit(
            position, config.forex.max_hold_hours, now, current_bar, bar_size_hours
        )
    ):
        return ExitDecision(
            should_exit=True,
            exit_reason=f"{ExitReason.TIME_EXIT} (forex >{config.forex.max_hold_hours}h)",
            exit_price=current_price,
        )

    # --- 2c. Time-based exit for non-crypto futures (config-driven) ---
    if is_futures(sym) and not is_crypto_futures(sym):
        futures_max_hold = config.met_futures.max_hold_hours
        if _check_time_exit(position, futures_max_hold, now, current_bar, bar_size_hours):
            return ExitDecision(
                should_exit=True,
                exit_reason=f"{ExitReason.TIME_EXIT} (futures >{futures_max_hold}h)",
                exit_price=current_price,
            )

    # --- 3. SMART A4: Time-based exit after max hold hours ---
    if portfolio_name.lower() in ("smart", "hybrid"):
        smart_time_exit = _check_smart_time_exit(
            position,
            current_price,
            config,
            now,
            current_bar,
            portfolio_name,
            bar_size_hours=bar_size_hours,
        )
        if smart_time_exit:
            return smart_time_exit

    # --- 4. Determine ATR multiplier (portfolio-aware, CPCV 2026-02-13) ---
    base_mult = config.get_atr_trail_multiplier(sym, portfolio_name)
    atr_mult = base_mult * adaptive_atr_multiplier

    # --- 5. Tiered trailing: tighten multiplier as profit grows ---
    if ec.tiered_enabled:
        tier1_pct = config.get_tier1_profit_pct(portfolio_name)
        if pnl_pct >= ec.tier2_profit_pct:
            atr_mult = min(atr_mult, ec.tier2_multiplier)
        elif pnl_pct >= tier1_pct:
            atr_mult = min(atr_mult, ec.tier1_multiplier)

    # --- 6. Dynamic breakeven (portfolio-aware) ---
    dynamic_breakeven_pct = _calculate_dynamic_breakeven_pct(position, config, portfolio_name)

    if pnl_pct >= (dynamic_breakeven_pct - config.float_epsilon) and not position.at_breakeven:
        _move_to_breakeven(position)

    # --- 7. ATR-based trailing stop ---
    if position.at_breakeven:
        _update_trailing_stop(position, atr_mult)

    # --- 8. Check target ---
    target_result = _check_target_hit(position, current_price)
    if target_result:
        return target_result

    # No exit
    return ExitDecision(should_exit=False)


def check_smart_partial_exit(
    position: Position,
    current_price: float,
    config: TradingConfig,
    *,
    portfolio_name: str = "SMART",
) -> ExitDecision:
    """Check A1: Partial profit taking at configured threshold.

    Supports SMART, MAX, CARVER, and HYBRID-crypto portfolios with
    portfolio-specific thresholds and exit fractions.

    Returns ExitDecision with is_partial=True and partial_shares if
    the position qualifies for a partial exit.

    The caller is responsible for:
    - Actually executing the partial exit (reducing shares, creating trade)
    - Setting position.partial_exit_done = True
    - Moving stop to breakeven
    - Notifications and logging

    Args:
        position: Open position
        current_price: Current market price
        config: Trading configuration
        portfolio_name: Portfolio name for threshold selection
    """
    if position.partial_exit_done:
        return ExitDecision(should_exit=False)

    pnl_pct = position.get_pnl_pct(current_price)

    # Portfolio-aware threshold and fraction
    pf = portfolio_name.upper()

    if pf == "MAX":
        if is_crypto(position.symbol) or is_crypto_futures(position.symbol):
            threshold = config.max_portfolio.partial_exit_crypto_pct
        else:
            threshold = config.max_portfolio.partial_exit_stock_pct
        exit_fraction = config.max_portfolio.partial_exit_fraction
    else:
        # Per-portfolio threshold (overrides fall back to SMART global)
        threshold = config.get_partial_exit_pct(portfolio_name, position.symbol)
        exit_fraction = config.smart.partial_exit_fraction

    if pnl_pct >= threshold:
        shares_to_close = position.shares * exit_fraction
        # L4 fix: Integer shares for non-crypto instruments
        if not (is_crypto(position.symbol) or is_crypto_futures(position.symbol)):
            shares_to_close = int(shares_to_close)
            if shares_to_close < 1:
                return ExitDecision(should_exit=False)
        min_shares = config.smart.min_partial_exit_shares
        if shares_to_close > min_shares:
            return ExitDecision(
                should_exit=True,
                exit_reason=ExitReason.PARTIAL_PROFIT,
                exit_price=current_price,
                is_partial=True,
                partial_shares=shares_to_close,
            )

    return ExitDecision(should_exit=False)


# =============================================================================
# Internal helper functions
# =============================================================================


def _check_time_exit(
    position: Position,
    max_hold_hours: int,
    now: datetime | None,
    current_bar: int | None,
    bar_size_hours: float = 4.0,
) -> bool:
    """Check if position has exceeded maximum hold time.

    Args:
        bar_size_hours: Hours per bar for backtest mode (default 4.0 for crypto 4H).
    """
    if now is not None and position.entry_time is not None:
        entry = position.entry_time
        # Normalize tz awareness: both must be aware or both naive
        if now.tzinfo is not None and entry.tzinfo is None:
            entry = entry.replace(tzinfo=UTC)
        elif now.tzinfo is None and entry.tzinfo is not None:
            now = now.replace(tzinfo=UTC)
        hold_hours = (now - entry).total_seconds() / 3600
        return hold_hours >= max_hold_hours
    if current_bar is not None and position.entry_bar is not None:
        bars_held = current_bar - position.entry_bar
        approx_hours = bars_held * bar_size_hours
        return approx_hours >= max_hold_hours
    return False


def _check_smart_time_exit(
    position: Position,
    current_price: float,
    config: TradingConfig,
    now: datetime | None,
    current_bar: int | None,
    portfolio_name: str,  # noqa: ARG001 - SMART/HYBRID share same max_hold_hours intentionally
    bar_size_hours: float = 4.0,
) -> ExitDecision | None:
    """Check SMART A4 time-based exit for stocks held beyond max_hold_hours.

    Both SMART and HYBRID portfolios intentionally share the same
    ``config.smart.max_hold_hours`` and ``time_exit_min_profit_pct`` params.
    The ``portfolio_name`` argument is accepted (but unused) so the caller
    signature stays uniform and per-portfolio overrides can be added later
    without changing every call site.
    """
    max_hold = config.smart.max_hold_hours
    min_profit = config.smart.time_exit_min_profit_pct

    exceeded = False
    if now is not None and position.entry_time is not None:
        entry = position.entry_time
        _now = now
        if _now.tzinfo is not None and entry.tzinfo is None:
            entry = entry.replace(tzinfo=UTC)
        elif _now.tzinfo is None and entry.tzinfo is not None:
            _now = _now.replace(tzinfo=UTC)
        hold_hours = (_now - entry).total_seconds() / 3600
        exceeded = hold_hours >= max_hold
    elif current_bar is not None and position.entry_bar is not None:
        bars_held = current_bar - position.entry_bar
        approx_hours = bars_held * bar_size_hours
        exceeded = approx_hours >= max_hold

    if exceeded:
        pnl_pct = position.get_pnl_pct(current_price)
        if pnl_pct < min_profit:
            return ExitDecision(
                should_exit=True,
                exit_reason=ExitReason.TIME_EXIT,
                exit_price=current_price,
            )

    return None


def _calculate_dynamic_breakeven_pct(
    position: Position,
    config: TradingConfig,
    portfolio_name: str = "",
) -> float:
    """Calculate minimum profit % needed to cover round-trip costs."""
    base_pct = config.get_breakeven_pct(portfolio_name, position.symbol)

    if position.entry_price <= 0 or position.shares <= 0:
        return base_pct

    value = position.shares * position.entry_price * position.multiplier
    if value <= 0:
        return base_pct

    # Round-trip commission
    entry_cost = calculate_commission(
        position.shares,
        position.entry_price,
        position.symbol,
        config.commissions,
        config.leveraged_etfs,
    )
    exit_cost = entry_cost  # Approximate
    total_cost = entry_cost + exit_cost

    # Convert to percentage
    cost_pct = (total_cost / value) * 100

    # Apply buffer and cap
    dynamic = cost_pct * config.exit.breakeven_buffer_multiplier
    return max(base_pct, min(dynamic, config.exit.breakeven_ceiling_pct))


def _move_to_breakeven(position: Position) -> None:
    """Move trailing stop to breakeven price (covers round-trip commissions)."""
    exit_commission_estimate = position.entry_commission
    total_commissions = position.entry_commission + exit_commission_estimate
    effective_units = position.shares * position.multiplier
    commission_per_price_unit = total_commissions / effective_units if effective_units > 0 else 0

    if position.direction == "long":
        breakeven_price = position.entry_price + commission_per_price_unit
        position.trailing_stop = max(
            position.trailing_stop if position.trailing_stop is not None else 0, breakeven_price
        )
    else:
        breakeven_price = position.entry_price - commission_per_price_unit
        current_stop = (
            position.trailing_stop if position.trailing_stop is not None else position.entry_price
        )
        position.trailing_stop = min(current_stop, breakeven_price)

    position.at_breakeven = True


def _update_trailing_stop(position: Position, atr_mult: float) -> None:
    """Update ATR-based trailing stop.

    SEC-1 (2026-04-17): trail distance is floored at
    ``_MIN_TRAIL_DISTANCE_PCT`` of entry price to prevent stops tighter
    than typical bid-ask spreads on low-ATR instruments (deferred from
    v3.81.0 audit S5-L6). Without this floor, tier-2 trailing
    (0.85x ATR) on very low-ATR CFDs or blue-chips could produce a
    trail below the bid-ask spread and exit immediately on a normal
    quote update.
    """
    if position.atr > 0:
        trail_distance = position.atr * atr_mult
    else:
        # Fallback to 2% trailing when ATR unavailable.
        # Stops are in price units, NOT notional — do NOT divide by multiplier.
        # Bug fix v3.48.9: MCL (mult=100) was getting $0.014 trail → instant exit.
        trail_distance = position.entry_price * 0.02

    # SEC-1: floor trail distance to avoid stops tighter than spread.
    min_distance = position.entry_price * _MIN_TRAIL_DISTANCE_PCT
    trail_distance = max(trail_distance, min_distance)

    if position.direction == "long":
        new_trail = position.highest_price - trail_distance
        if position.trailing_stop is None or new_trail > position.trailing_stop:
            position.trailing_stop = new_trail
    else:
        new_trail = position.lowest_price + trail_distance
        if position.trailing_stop is None or new_trail < position.trailing_stop:
            position.trailing_stop = new_trail


def _check_stop_hit(
    position: Position,
    current_price: float,
    stop: float,
) -> ExitDecision | None:
    """Check if stop loss or trailing stop has been hit."""
    if position.direction == "long":
        if current_price <= stop:
            reason = ExitReason.TRAILING_STOP if position.at_breakeven else ExitReason.STOP_LOSS
            # Use min(price, stop) for realistic gap-down fills
            exit_price = min(current_price, stop)
            return ExitDecision(
                should_exit=True,
                exit_reason=reason,
                exit_price=exit_price,
            )
    elif current_price >= stop:
        reason = ExitReason.TRAILING_STOP if position.at_breakeven else ExitReason.STOP_LOSS
        # Use max(price, stop) for realistic gap-up fills
        exit_price = max(current_price, stop)
        return ExitDecision(
            should_exit=True,
            exit_reason=reason,
            exit_price=exit_price,
        )

    return None


def _check_target_hit(
    position: Position,
    current_price: float,
) -> ExitDecision | None:
    """Check if target price has been reached."""
    # Guard: skip target check if target is not set, non-positive, or NaN.
    # F003: Plain `<= 0` returns False for NaN; make intent explicit so future
    # refactors cannot regress the latent IEEE 754 cascade that currently
    # makes `current_price >= NaN` coincidentally False.
    if position.target is None or math.isnan(position.target) or position.target <= 0:
        return None

    if position.direction == "long":
        if current_price >= position.target:
            return ExitDecision(
                should_exit=True,
                exit_reason=ExitReason.TARGET,
                exit_price=position.target,
            )
    elif current_price <= position.target:
        return ExitDecision(
            should_exit=True,
            exit_reason=ExitReason.TARGET,
            exit_price=position.target,
        )

    return None
