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
    if base_shares <= 0:
        return 0.0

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

    # Cap at max position size — take the *more restrictive* of CarverConfig
    # and global PositionLimits (bug #191: CarverConfig alone allowed sizing
    # to exceed the global cap when max_position_pct was tuned low in CPCV).
    carver_cap_pct = carver.max_position_pct
    global_cap_pct = config.positions.max_position_pct
    effective_cap_pct = min(carver_cap_pct, global_cap_pct)
    max_value = equity * (effective_cap_pct / 100)
    max_shares = max_value / entry_price

    return min(final_shares, max_shares)


def calculate_futures_size(
    equity: float,
    price: float = 0.0,
    max_position_pct: float = 20.0,
    multiplier: float = 0.1,  # noqa: ARG001
    margin_per_contract: float = 500.0,
) -> int:
    """Calculate futures position size in whole contracts.

    Position sizing uses notional value (not margin) to compare
    with equity-based limits. Works for all futures contracts via
    multiplier and margin_per_contract parameters.

    Args:
        equity: Current portfolio equity
        price: Current underlying price in USD (or EUR for FESX)
        max_position_pct: Max position as % of equity (e.g., 20 = 20%)
        multiplier: Units per contract (0.1 for MET, 5.0 for MES, etc.)
        margin_per_contract: Approximate initial margin per contract

    Returns:
        Number of contracts (integer, >= 0)
    """
    # NOTE: price is not used in margin-based sizing (we use margin_per_contract),
    # but the price > 0 guard validates that market data is available.
    if equity <= 0 or price <= 0:
        return 0

    # Max dollar value we can allocate to margin
    max_value = equity * (max_position_pct / 100)

    if margin_per_contract <= 0:
        return 0

    # Futures sizing is margin-based (you deposit margin, not notional).
    # Notional is the implicit exposure but you don't pay it upfront.
    contracts = int(max_value / margin_per_contract)

    return max(0, contracts)


def calculate_cfd_size(
    equity: float,
    price: float,
    max_position_pct: float = 20.0,
    margin_pct: float = 5.0,
    max_notional_pct: float = 100.0,
) -> int:
    """Calculate CFD index position size in whole contracts.

    Dual cap: limits BOTH margin deposited AND notional exposure.
    - Margin cap: max_position_pct of equity allocated to margin deposit
    - Notional cap: max_notional_pct of equity as total exposure
    The tighter constraint wins.

    With 5% margin and 20% max_position_pct, margin-only sizing gives 20x
    leverage (e.g. 103 contracts of Nikkei on $10K). The notional cap at 100%
    of equity limits exposure to ~1x equity, giving ~25 contracts instead.

    Args:
        equity: Current portfolio equity
        price: Current index price in USD (e.g. 386 for Nikkei in USD)
        max_position_pct: Max margin as % of equity (e.g., 20 = 20%)
        margin_pct: Margin requirement as % of notional (e.g., 5 = 5%)
        max_notional_pct: Max notional exposure as % of equity (e.g., 100 = 100%)

    Returns:
        Number of contracts (integer, >= 0)
    """
    if equity <= 0 or price <= 0 or margin_pct <= 0:
        return 0

    # Cap 1: margin deposited
    max_margin = equity * (max_position_pct / 100)
    margin_per_contract = price * (margin_pct / 100)
    margin_contracts = int(max_margin / margin_per_contract) if margin_per_contract > 0 else 0

    # Cap 2: notional exposure
    max_notional = equity * (max_notional_pct / 100)
    notional_contracts = int(max_notional / price) if price > 0 else 0

    contracts = min(margin_contracts, notional_contracts)
    return max(0, contracts)


def calculate_forex_size(
    equity: float,
    price: float,
    atr: float,
    risk_pct: float = 1.0,
    pip_size: float = 0.0001,
    min_lot: int = 1000,
    symbol: str = "",
) -> int:
    """Calculate forex position size in units (rounded to lot increments).

    Uses ATR-based risk sizing: risk_amount / (pip_value * stop_pips).

    For XXX/USD pairs (EURUSD, GBPUSD, AUDUSD): pip_value = pip_size * lot_size
    For USD/JPY: pip_value = (pip_size / price) * lot_size (converted to USD)

    Args:
        equity: Current portfolio equity in USD
        price: Current exchange rate (e.g., 1.0845 for EURUSD)
        atr: Average True Range of the pair
        risk_pct: Risk percentage per trade (1.0 = 1% of equity)
        pip_size: Pip size (0.0001 for most pairs, 0.01 for JPY)
        min_lot: Minimum lot size (1000 for micro lots)
        symbol: Forex pair symbol for explicit JPY detection (e.g., 'USDJPY')

    Returns:
        Position size in units, rounded down to min_lot increments (>= 0)
    """
    if equity <= 0 or price <= 0 or atr <= 0:
        return 0

    risk_amount = equity * (risk_pct / 100)
    stop_pips = atr / pip_size

    if stop_pips <= 0:
        return 0

    # Pip value: XXX/USD = pip_size; USD/JPY = pip_size / rate (convert to USD)
    # Explicit JPY check via symbol (preferred) or pip_size heuristic (fallback)
    # Strip -FX suffix first: "USDJPY-FX" -> "USDJPY" so endswith("JPY") works
    clean_symbol = symbol.upper().replace("-FX", "") if symbol else ""
    # F014: `in` would match base-JPY pairs (e.g. JPYKRW) where the pip
    # formula below — pip_size / price — is NOT valid. Only XXX/JPY (JPY
    # as quote) needs the price-scaled pip value.
    is_jpy = clean_symbol.endswith("JPY") if clean_symbol else pip_size >= 0.01
    pip_value_per_unit = pip_size / price if is_jpy else pip_size

    units = risk_amount / (pip_value_per_unit * stop_pips)

    # Round down to lot increments
    if min_lot > 0:
        units = int(units / min_lot) * min_lot

    return max(0, int(units))


def round_shares_to_lot(shares: float, lot_size: int) -> float:
    """Round shares DOWN to a multiple of ``lot_size``.

    TSE Japan stocks require lot_size=100 (IB error 461 otherwise).
    Most other exchanges use lot_size=1 (no effect). Returns 0.0 when the
    calculated shares are below a single lot — caller should skip the entry.
    """
    if lot_size <= 1:
        return shares
    lots = int(shares) // lot_size
    return float(lots * lot_size)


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
        "BULL_EARLY": carver.bull_early_multiplier,
        "BULL_ESTABLISHED": carver.bull_established_multiplier,
        "BULL_LATE": carver.bull_late_multiplier,
        "BEAR_EARLY": carver.bear_early_multiplier,
        "BEAR_ESTABLISHED": carver.bear_established_multiplier,
        "BEAR_LATE": carver.bear_late_multiplier,
        "SIDEWAYS": carver.sideways_multiplier,
    }
    return multipliers.get(transition_state, 1.0)
