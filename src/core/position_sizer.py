"""
Position Sizing - Shared between Production and Backtests.

Extracted from paper_trader_v3.py:2805-2825 (SMART A5) and
3180-3228 (CARVER ATR+Kelly+Transitions).

Three sizing methods:
    1. Standard: equity * max_position_pct / entry_price
    2. SMART A5: Dynamic sizing based on signal score (disabled by default)
    3. CARVER: ATR volatility targeting + Half-Kelly + Regime transitions

Pure functions: no I/O, no logging. All parameters passed in.
"""

from src.core.kelly import calculate_kelly_fraction
from src.core.trading_config import TradingConfig


def calculate_standard_size(
    equity: float,
    entry_price: float,
    max_position_pct: float = 20.0,
) -> float:
    """Calculate standard position size as percentage of equity.

    Args:
        equity: Current portfolio equity
        entry_price: Entry price per share
        max_position_pct: Max position as % of equity (e.g., 20 = 20%)

    Returns:
        Number of shares (may be fractional for crypto)
    """
    if entry_price <= 0 or equity <= 0:
        return 0.0

    max_value = equity * (max_position_pct / 100)
    return max_value / entry_price


def calculate_smart_size(
    base_shares: float,
    signal_score: float,
    config: TradingConfig,
) -> float:
    """A5: Dynamic position sizing based on signal score.

    Higher scores get larger positions:
        - Score >= excellent (80): 100% of base
        - Score >= good (60):      75% of base
        - Score >= fair (40):      50% of base
        - Score < fair:            25% of base

    Args:
        base_shares: Base position size (from standard sizing)
        signal_score: Absolute signal score
        config: Trading configuration

    Returns:
        Adjusted shares (may be smaller than base)
    """
    if not config.smart.dynamic_sizing_enabled:
        return base_shares

    score = abs(signal_score)
    smart = config.smart

    if score >= smart.score_size_excellent:
        multiplier = 1.0
    elif score >= smart.score_size_good:
        multiplier = 0.75
    elif score >= smart.score_size_fair:
        multiplier = 0.5
    else:
        multiplier = 0.25

    return base_shares * multiplier


def calculate_carver_size(
    equity: float,
    entry_price: float,
    atr: float,
    trades_pnl: list[float],
    config: TradingConfig,
    transition_multiplier: float = 1.0,
) -> float:
    """CARVER: ATR volatility targeting + Half-Kelly + Regime transitions.

    Formula: shares = (risk_amount * kelly_ratio * trans_mult) / stop_distance

    Args:
        equity: Current portfolio equity
        entry_price: Entry price per share
        atr: Average True Range
        trades_pnl: List of historical P&L values (for Kelly calc)
        config: Trading configuration
        transition_multiplier: Regime transition multiplier (from _get_transition_multiplier)

    Returns:
        Number of shares (capped at max_position_pct)
    """
    carver = config.carver

    if entry_price <= 0 or atr <= 0 or equity <= 0:
        return 0.0

    # Step 1: Calculate Kelly fraction
    kelly_fraction = calculate_kelly_fraction(
        trades_pnl,
        min_trades=carver.kelly_min_trades,
        default_fraction=carver.kelly_default_fraction,
        max_fraction=carver.kelly_max_fraction,
    )

    # Step 2: ATR-based position sizing
    risk_amount = equity * (carver.atr_risk_pct / 100)
    stop_distance = atr * carver.atr_multiplier

    if stop_distance <= 0:
        return 0.0

    # Base shares from ATR risk
    base_shares = risk_amount / stop_distance

    # Apply Kelly fraction (relative to default)
    # Guard against division by zero if kelly_default_fraction is misconfigured
    if carver.kelly_default_fraction <= 0:
        adjusted_shares = base_shares
    else:
        adjusted_shares = base_shares * (kelly_fraction / carver.kelly_default_fraction)

    # Apply transition multiplier
    final_shares = adjusted_shares * transition_multiplier

    # Cap at max position size
    max_value = equity * (carver.max_position_pct / 100)
    max_shares = max_value / entry_price

    return min(final_shares, max_shares)


def get_transition_multiplier(
    transition_state: str,
    config: TradingConfig,
) -> float:
    """Get position size multiplier for a regime transition state.

    States: BULL_EARLY, BULL_ESTABLISHED, BULL_LATE,
            BEAR_EARLY, BEAR_ESTABLISHED, BEAR_LATE, SIDEWAYS

    Args:
        transition_state: Regime transition state string
        config: Trading configuration

    Returns:
        Position size multiplier (0.0 to 1.0)
    """
    carver = config.carver
    multipliers = {
        "BULL_EARLY": carver.bull_early_mult,
        "BULL_ESTABLISHED": carver.bull_established_mult,
        "BULL_LATE": carver.bull_late_mult,
        "BEAR_EARLY": carver.bear_early_mult,
        "BEAR_ESTABLISHED": carver.bear_established_mult,
        "BEAR_LATE": carver.bear_late_mult,
        "SIDEWAYS": carver.sideways_mult,
    }
    return multipliers.get(transition_state, 1.0)
