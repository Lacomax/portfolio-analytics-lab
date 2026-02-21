"""
Commission Calculation - Shared between Production and Backtests.

Extracted from paper_trader_v3.py:1871-1925. Implements the non-linear
slippage model from Reddit research:

    slippage = base + (position_size / typical_trade)^2 * impact_factor

This replaces 18 different commission implementations across backtests
with a single canonical function.

Pure function: no I/O, no config access. All parameters passed in.
"""

from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Any

from src.core.symbol_registry import (
    get_cfd_spec,
    get_contract_spec,
    get_forex_spec,
    is_cfd_index,
    is_crypto,
    is_forex,
    is_futures,
    is_leveraged_etf,
)

# NOTE: trading_config imports commission (circular), so MetFuturesLimits
# must stay as a lazy import inside calculate_commission().


@dataclass(frozen=True)
class CommissionConfig:
    """Commission parameters for a single asset class.

    Frozen dataclass to prevent accidental mutation.
    """

    # Percentage-based (crypto)
    rate_pct: float = 0.0
    # Per-share (stocks)
    per_share: float = 0.0
    # Bounds
    min_usd: float = 0.0
    max_pct: float = 1.0
    # Spread + slippage
    spread_pct: float = 0.0
    slippage_pct: float = 0.0


@dataclass(frozen=True)
class CommissionSchedule:
    """Complete commission schedule for all asset types.

    Factory methods provide standard configurations.
    """

    crypto: CommissionConfig
    stocks: CommissionConfig
    leveraged_etfs: CommissionConfig
    # Non-linear slippage settings
    typical_trade_size: float = 2000.0
    quadratic_impact_factor: float = 0.0001

    @classmethod
    def from_production(cls) -> "CommissionSchedule":
        """Standard production schedule matching config.yaml defaults.

        This is the CANONICAL commission structure. If you change config.yaml,
        update these defaults too (or better: use from_config_yaml()).
        """
        return cls(
            crypto=CommissionConfig(
                rate_pct=0.0014,  # 0.14% flat (Coinbase Pro tier)
                min_usd=0.50,
            ),
            stocks=CommissionConfig(
                per_share=0.005,  # $0.005/share (IBKR Pro)
                min_usd=1.00,
                max_pct=0.01,  # 1% cap
                spread_pct=0.0001,  # 0.01%
                slippage_pct=0.0001,  # 0.01%
            ),
            leveraged_etfs=CommissionConfig(
                per_share=0.005,
                min_usd=1.00,
                max_pct=0.01,
                spread_pct=0.0002,  # 0.02% (wider)
                slippage_pct=0.0002,  # 0.02% (wider)
            ),
        )

    @classmethod
    def from_config_dict(cls, raw: dict[str, Any]) -> "CommissionSchedule":
        """Build from config.yaml 'commissions' section dict.

        Args:
            raw: The 'commissions' dict from config.yaml

        Returns:
            CommissionSchedule with values from config
        """
        crypto_raw = raw.get("crypto", {})
        stock_raw = raw.get("stocks", {})
        lev_raw = raw.get("leveraged_etfs", {})

        return cls(
            crypto=CommissionConfig(
                rate_pct=crypto_raw.get("rate_pct", 0.0014),
                min_usd=crypto_raw.get("min_usd", 0.50),
            ),
            stocks=CommissionConfig(
                per_share=stock_raw.get("per_share", 0.005),
                min_usd=stock_raw.get("min_usd", 1.00),
                max_pct=stock_raw.get("max_pct", 0.01),
                spread_pct=stock_raw.get("spread_pct", 0.0001),
                slippage_pct=stock_raw.get("slippage_pct", 0.0001),
            ),
            leveraged_etfs=CommissionConfig(
                per_share=lev_raw.get("per_share", 0.005),
                min_usd=lev_raw.get("min_usd", 1.00),
                max_pct=lev_raw.get("max_pct", 0.01),
                spread_pct=lev_raw.get("spread_pct", 0.0002),
                slippage_pct=lev_raw.get("slippage_pct", 0.0002),
            ),
        )

    @classmethod
    def simple_pct(cls, pct: float = 0.0014) -> "CommissionSchedule":
        """Flat percentage commission for all asset types.

        Useful for quick backtests that don't need the full model.

        Args:
            pct: Commission rate as decimal (0.0014 = 0.14%)
        """
        config = CommissionConfig(rate_pct=pct)
        return cls(crypto=config, stocks=config, leveraged_etfs=config)


def calculate_commission(
    shares: float,
    price: float,
    symbol: str,
    schedule: CommissionSchedule | None = None,
    leveraged_set: AbstractSet[str] | None = None,
) -> float:
    """Calculate realistic commission including spread and non-linear slippage.

    Exact replica of paper_trader_v3.py:1871-1925 logic.

    Args:
        shares: Number of shares/units
        price: Price per share/unit
        symbol: Trading symbol (used for asset type classification)
        schedule: Commission schedule. If None, uses production defaults.
        leveraged_set: Set of leveraged ETF symbols. If None, uses default.

    Returns:
        Total commission in USD (always >= 0)
    """
    if schedule is None:
        schedule = CommissionSchedule.from_production()

    value = shares * price
    if value <= 0:
        return 0.0

    # Position size relative to typical retail trade
    # Guard against division by zero if typical_trade_size is misconfigured
    if schedule.typical_trade_size <= 0:
        size_ratio = 1.0
    else:
        size_ratio = value / schedule.typical_trade_size

    if is_futures(symbol):
        # All futures: flat per-contract commission from registry
        spec = get_contract_spec(symbol)
        if spec and spec.commission_per_side is not None:
            comm = shares * spec.commission_per_side
            comm_floor = (
                spec.commission_min
                if spec.commission_min is not None
                else spec.commission_per_side
            )
            return max(comm_floor, comm)
        # Fallback for unknown futures (shouldn't happen with registry)
        from src.core.trading_config import MetFuturesLimits

        met = MetFuturesLimits()
        return max(met.commission_min, shares * met.commission_per_contract)

    if is_forex(symbol):
        # Forex: basis-point commission on notional value
        forex_spec = get_forex_spec(symbol)
        if (
            forex_spec
            and forex_spec.commission_bps is not None
            and forex_spec.commission_min is not None
        ):
            comm = value * (forex_spec.commission_bps / 10000)
            return max(forex_spec.commission_min, comm)
        return max(2.00, value * 0.00002)  # fallback: 0.20 bps, $2 min

    if is_cfd_index(symbol):
        # CFD indices: spread-based cost (no explicit IBKR commission)
        cfd_spec = get_cfd_spec(symbol)
        if cfd_spec and cfd_spec.spread_bps is not None:
            return value * (cfd_spec.spread_bps / 10000)
        return value * 0.0001  # fallback: 1 bps

    if is_crypto(symbol):
        # Crypto: flat percentage
        cfg = schedule.crypto
        if cfg.rate_pct > 0:
            return max(cfg.min_usd, value * cfg.rate_pct)
        return cfg.min_usd

    if is_leveraged_etf(symbol, leveraged_set):
        # Leveraged ETFs: IBKR rate + wider spread + non-linear slippage
        cfg = schedule.leveraged_etfs
    else:
        # Stocks: IBKR rate + spread + non-linear slippage
        cfg = schedule.stocks

    # Base commission: per-share with min/max bounds
    if cfg.per_share > 0:
        base = max(cfg.min_usd, min(shares * cfg.per_share, value * cfg.max_pct))
    elif cfg.rate_pct > 0:
        base = max(cfg.min_usd, value * cfg.rate_pct)
    else:
        base = cfg.min_usd

    # Spread cost
    spread = value * cfg.spread_pct

    # Non-linear slippage: base + quadratic impact
    slippage = value * (
        cfg.slippage_pct + (size_ratio**2) * schedule.quadratic_impact_factor
    )

    return base + spread + slippage


def calculate_roundtrip_commission(
    shares: float,
    entry_price: float,
    exit_price: float,
    symbol: str,
    schedule: CommissionSchedule | None = None,
    leveraged_set: AbstractSet[str] | None = None,
) -> float:
    """Calculate total round-trip commission (entry + exit).

    Convenience function for backtests that need total cost.

    Args:
        shares: Number of shares/units
        entry_price: Entry price per share
        exit_price: Exit price per share
        symbol: Trading symbol
        schedule: Commission schedule
        leveraged_set: Set of leveraged ETF symbols

    Returns:
        Total round-trip commission in USD
    """
    entry_comm = calculate_commission(
        shares, entry_price, symbol, schedule, leveraged_set
    )
    exit_comm = calculate_commission(
        shares, exit_price, symbol, schedule, leveraged_set
    )
    return entry_comm + exit_comm


def calculate_dynamic_breakeven_pct(
    symbol: str,
    entry_price: float,
    shares: float,
    schedule: CommissionSchedule | None = None,
    leveraged_set: AbstractSet[str] | None = None,
    buffer_multiplier: float = 1.2,
    ceiling_pct: float = 2.0,
) -> float:
    """Calculate minimum profit % needed to breakeven after round-trip costs.

    Matches paper_trader_v3.py _calculate_dynamic_breakeven_pct() logic.

    Args:
        symbol: Trading symbol
        entry_price: Entry price
        shares: Number of shares
        schedule: Commission schedule
        leveraged_set: Leveraged ETF symbols
        buffer_multiplier: Safety buffer (1.2 = 20% above cost)
        ceiling_pct: Maximum breakeven threshold (%)

    Returns:
        Breakeven percentage (e.g., 0.75 means +0.75%)
    """
    if entry_price <= 0 or shares <= 0:
        return 0.75  # Default fallback

    # Round-trip commission
    entry_comm = calculate_commission(
        shares, entry_price, symbol, schedule, leveraged_set
    )
    exit_comm = entry_comm  # Approximate exit as same as entry
    total_cost = entry_comm + exit_comm

    # Convert to percentage of position value
    position_value = shares * entry_price
    cost_pct = (total_cost / position_value) * 100

    # Apply buffer and cap
    breakeven = cost_pct * buffer_multiplier
    return min(breakeven, ceiling_pct)
