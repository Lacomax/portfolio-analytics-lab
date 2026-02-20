"""
Futures, Forex & CFD Index Contract Registry — Pure, No I/O.

Single source of truth for all futures contract specifications, forex pair
definitions, and CFD index specifications. Used by commission, sizing, roll,
data fetch, and IB routing modules.

Contract specs include:
- Yahoo ticker translation (for HybridFetcher)
- IB routing parameters (symbol, exchange, currency)
- Contract multiplier and margin (for position sizing)
- Expiry rules and roll schedule (for auto-roll)

Forex specs include:
- Yahoo ticker translation
- IB CASH contract parameters
- Pip size and minimum lot (for position sizing)
- Commission model parameters

CFD index specs include:
- Yahoo ticker translation (index tickers like ^GSPC)
- IB CFD contract parameters (symbol, exchange, currency)
- Margin percentage (typically ~5% of notional)
- Spread cost in basis points (for commission model)

All dataclasses are frozen (immutable) to prevent accidental mutation.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FuturesContractSpec:
    """Specification for a single futures contract."""

    symbol: str  # Internal: "MES-FUT"
    yahoo_ticker: str  # Yahoo: "ES=F" or "^STOXX50E"
    ib_symbol: str  # IB: "MES"
    ib_exchange: str  # "CME", "COMEX", "NYMEX", "CFE", "EUREX", "CBOT"
    currency: str  # "USD" or "EUR"
    multiplier: float  # Contract multiplier (e.g. 5.0 for MES)
    margin_per_contract: float  # Approximate initial margin
    commission_per_side: float  # Flat commission per contract per side
    cycle: str  # "monthly" or "quarterly"
    expiry_rule: (
        str  # "third_friday", "third_wednesday", "last_business_day", "last_friday"
    )
    roll_days: int = 5  # Days before expiry to trigger roll
    asset_subclass: str = (
        ""  # "equity_index", "commodity", "volatility", "rates", "crypto"
    )
    trading_class: str = ""  # IB tradingClass for disambiguation (VX, FESX)


@dataclass(frozen=True)
class ForexPairSpec:
    """Specification for a single forex pair."""

    symbol: str  # "EURUSD-FX"
    yahoo_ticker: str  # "EURUSD=X"
    ib_base: str  # "EUR"
    ib_quote: str  # "USD"
    pip_size: float  # 0.0001 (or 0.01 for JPY pairs)
    min_lot: int  # 1000 (paper trading minimum)
    commission_bps: float  # 0.20 basis points
    commission_min: float  # $2.00 minimum
    multiplier: float = 1.0  # Forex always 1:1 (no leverage multiplier)


@dataclass(frozen=True)
class CfdIndexSpec:
    """Specification for a single CFD index contract.

    CFD indices provide broad market exposure with:
    - No expiry/roll complexity (unlike futures)
    - Tight spreads (~0.5-2 bps)
    - Low margin (~5% of notional)
    - Bracket order support (like stocks/futures, unlike spot crypto)
    """

    symbol: str  # Internal: "IBUS500-CFD"
    yahoo_ticker: str  # Yahoo: "^GSPC" (index ticker for data)
    ib_symbol: str  # IB: "IBUS500"
    ib_exchange: str  # "SMART"
    currency: str  # "USD", "EUR", "GBP", "AUD", "JPY", "HKD"
    multiplier: float  # Always 1.0 for CFD indices
    margin_pct: float  # Margin as % of notional (e.g. 5.0 = 5%)
    spread_bps: float  # Typical spread in basis points
    region: str  # "us", "eu", "asia"
    market: str  # MARKET_HOURS key: "US", "EU", "UK", "JP", "HK", "AU"


# =============================================================================
# FUTURES REGISTRY — All 11 contracts (MET + 10 new)
# =============================================================================

FUTURES_REGISTRY: dict[str, FuturesContractSpec] = {
    # --- Crypto futures (existing) ---
    "MET-FUT": FuturesContractSpec(
        symbol="MET-FUT",
        yahoo_ticker="ETH=F",  # Proxy: MET=F has no Yahoo data; ETH=F is same underlying
        ib_symbol="MET",
        ib_exchange="CME",
        currency="USD",
        multiplier=0.1,
        margin_per_contract=500.0,
        commission_per_side=0.25,
        cycle="monthly",
        expiry_rule="last_friday",
        roll_days=5,
        asset_subclass="crypto",
    ),
    # --- Equity index micro futures ---
    "MES-FUT": FuturesContractSpec(
        symbol="MES-FUT",
        yahoo_ticker="ES=F",
        ib_symbol="MES",
        ib_exchange="CME",
        currency="USD",
        multiplier=5.0,
        margin_per_contract=1800.0,
        commission_per_side=0.62,
        cycle="quarterly",
        expiry_rule="third_friday",
        roll_days=5,
        asset_subclass="equity_index",
    ),
    "MNQ-FUT": FuturesContractSpec(
        symbol="MNQ-FUT",
        yahoo_ticker="NQ=F",
        ib_symbol="MNQ",
        ib_exchange="CME",
        currency="USD",
        multiplier=2.0,
        margin_per_contract=2200.0,
        commission_per_side=0.62,
        cycle="quarterly",
        expiry_rule="third_friday",
        roll_days=5,
        asset_subclass="equity_index",
    ),
    "M2K-FUT": FuturesContractSpec(
        symbol="M2K-FUT",
        yahoo_ticker="RTY=F",
        ib_symbol="M2K",
        ib_exchange="CME",
        currency="USD",
        multiplier=5.0,
        margin_per_contract=800.0,
        commission_per_side=0.62,
        cycle="quarterly",
        expiry_rule="third_friday",
        roll_days=5,
        asset_subclass="equity_index",
    ),
    # --- Commodity micro futures ---
    "MGC-FUT": FuturesContractSpec(
        symbol="MGC-FUT",
        yahoo_ticker="MGC=F",
        ib_symbol="MGC",
        ib_exchange="COMEX",
        currency="USD",
        multiplier=10.0,
        margin_per_contract=1500.0,
        commission_per_side=0.62,
        cycle="bimonthly_even",  # COMEX gold: Feb/Apr/Jun/Aug/Oct/Dec
        expiry_rule="third_last_biz_day",  # COMEX: 3rd-to-last biz day
        roll_days=5,
        asset_subclass="commodity",
    ),
    "MCL-FUT": FuturesContractSpec(
        symbol="MCL-FUT",
        yahoo_ticker="MCL=F",
        ib_symbol="MCL",
        ib_exchange="NYMEX",
        currency="USD",
        multiplier=100.0,
        margin_per_contract=1000.0,
        commission_per_side=0.62,
        cycle="monthly",
        expiry_rule="three_biz_before_25th_prior",  # NYMEX crude: 3 biz before 25th of prior month
        roll_days=5,
        asset_subclass="commodity",
    ),
    # NOTE: Full-size silver (5000 oz). Requires equity > $60K for 1 contract
    # at 20% max position. Position sizer returns 0 at lower equity levels.
    "SIL-FUT": FuturesContractSpec(
        symbol="SIL-FUT",
        yahoo_ticker="SI=F",
        ib_symbol="SIL",
        ib_exchange="COMEX",
        currency="USD",
        multiplier=5000.0,
        margin_per_contract=12000.0,
        commission_per_side=1.50,
        cycle="bimonthly_even",  # COMEX silver: Feb/Apr/Jun/Aug/Oct/Dec (like gold)
        expiry_rule="third_last_biz_day",  # COMEX: 3rd-to-last biz day
        roll_days=5,
        asset_subclass="commodity",
    ),
    # NOTE: Full-size natural gas (10,000 MMBtu). Margin $2,500 allows 1
    # contract at $12.5K+ equity. High notional exposure -- dual-cap sizing
    # limits this.
    "NG-FUT": FuturesContractSpec(
        symbol="NG-FUT",
        yahoo_ticker="NG=F",
        ib_symbol="NG",
        ib_exchange="NYMEX",
        currency="USD",
        multiplier=10000.0,
        margin_per_contract=2500.0,
        commission_per_side=1.50,
        cycle="monthly",
        expiry_rule="three_biz_before_first",  # NYMEX gas: 3 biz before 1st of contract month
        roll_days=5,
        asset_subclass="commodity",
    ),
    # --- Volatility futures ---
    "VX-FUT": FuturesContractSpec(
        symbol="VX-FUT",
        yahoo_ticker="^VIX",  # Proxy: VX=F not on Yahoo; ^VIX is the VIX index
        ib_symbol="VIX",
        ib_exchange="CFE",
        currency="USD",
        multiplier=1000.0,
        margin_per_contract=10000.0,
        commission_per_side=1.32,
        cycle="monthly",
        expiry_rule="third_wednesday",
        roll_days=5,
        asset_subclass="volatility",
        trading_class="VX",  # Disambiguate VX monthly from VX weekly
    ),
    # --- European equity index futures ---
    "FESX-FUT": FuturesContractSpec(
        symbol="FESX-FUT",
        yahoo_ticker="^STOXX50E",
        ib_symbol="ESTX50",
        ib_exchange="EUREX",
        currency="EUR",
        multiplier=10.0,
        margin_per_contract=2500.0,
        commission_per_side=0.50,
        cycle="quarterly",
        expiry_rule="third_friday",
        roll_days=5,
        asset_subclass="equity_index",
        trading_class="FESX",  # Disambiguate FESX (mult=10) from FSXE micro (mult=1)
    ),
    # --- Rates (bonds) ---
    "10Y-FUT": FuturesContractSpec(
        symbol="10Y-FUT",
        yahoo_ticker="ZN=F",
        ib_symbol="ZN",
        ib_exchange="CBOT",
        currency="USD",
        multiplier=1000.0,
        margin_per_contract=2000.0,
        commission_per_side=0.85,
        cycle="quarterly",
        expiry_rule="seventh_last_biz_day",  # CBOT: 7th biz day before last biz day
        roll_days=5,
        asset_subclass="rates",
    ),
}


# =============================================================================
# FOREX REGISTRY — 4 major pairs
# =============================================================================

FOREX_REGISTRY: dict[str, ForexPairSpec] = {
    "EURUSD-FX": ForexPairSpec(
        symbol="EURUSD-FX",
        yahoo_ticker="EURUSD=X",
        ib_base="EUR",
        ib_quote="USD",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "GBPUSD-FX": ForexPairSpec(
        symbol="GBPUSD-FX",
        yahoo_ticker="GBPUSD=X",
        ib_base="GBP",
        ib_quote="USD",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "USDJPY-FX": ForexPairSpec(
        symbol="USDJPY-FX",
        yahoo_ticker="USDJPY=X",
        ib_base="USD",
        ib_quote="JPY",
        pip_size=0.01,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "AUDUSD-FX": ForexPairSpec(
        symbol="AUDUSD-FX",
        yahoo_ticker="AUDUSD=X",
        ib_base="AUD",
        ib_quote="USD",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
}


# =============================================================================
# CFD INDEX REGISTRY — 10 global indices
# =============================================================================

CFD_REGISTRY: dict[str, CfdIndexSpec] = {
    # --- US indices ---
    "IBUS500-CFD": CfdIndexSpec(
        symbol="IBUS500-CFD",
        yahoo_ticker="^GSPC",
        ib_symbol="IBUS500",
        ib_exchange="SMART",
        currency="USD",
        multiplier=1.0,
        margin_pct=5.0,
        spread_bps=0.5,
        region="us",
        market="US",
    ),
    "IBUS30-CFD": CfdIndexSpec(
        symbol="IBUS30-CFD",
        yahoo_ticker="^DJI",
        ib_symbol="IBUS30",
        ib_exchange="SMART",
        currency="USD",
        multiplier=1.0,
        margin_pct=5.0,
        spread_bps=1.0,
        region="us",
        market="US",
    ),
    "IBUST100-CFD": CfdIndexSpec(
        symbol="IBUST100-CFD",
        yahoo_ticker="^NDX",
        ib_symbol="IBUST100",
        ib_exchange="SMART",
        currency="USD",
        multiplier=1.0,
        margin_pct=5.0,
        spread_bps=1.0,
        region="us",
        market="US",
    ),
    # --- European indices ---
    "IBDE40-CFD": CfdIndexSpec(
        symbol="IBDE40-CFD",
        yahoo_ticker="^GDAXI",
        ib_symbol="IBDE40",
        ib_exchange="SMART",
        currency="EUR",
        multiplier=1.0,
        margin_pct=5.0,
        spread_bps=1.0,
        region="eu",
        market="EU",
    ),
    "IBGB100-CFD": CfdIndexSpec(
        symbol="IBGB100-CFD",
        yahoo_ticker="^FTSE",
        ib_symbol="IBGB100",
        ib_exchange="SMART",
        currency="GBP",
        multiplier=1.0,
        margin_pct=5.0,
        spread_bps=1.0,
        region="eu",
        market="UK",
    ),
    "IBFR40-CFD": CfdIndexSpec(
        symbol="IBFR40-CFD",
        yahoo_ticker="^FCHI",
        ib_symbol="IBFR40",
        ib_exchange="SMART",
        currency="EUR",
        multiplier=1.0,
        margin_pct=5.0,
        spread_bps=1.5,
        region="eu",
        market="EU",
    ),
    "IBES35-CFD": CfdIndexSpec(
        symbol="IBES35-CFD",
        yahoo_ticker="^IBEX",
        ib_symbol="IBES35",
        ib_exchange="SMART",
        currency="EUR",
        multiplier=1.0,
        margin_pct=5.0,
        spread_bps=2.0,
        region="eu",
        market="EU",
    ),
    # --- Asia-Pacific indices ---
    "IBAU200-CFD": CfdIndexSpec(
        symbol="IBAU200-CFD",
        yahoo_ticker="^AXJO",
        ib_symbol="IBAU200",
        ib_exchange="SMART",
        currency="AUD",
        multiplier=1.0,
        margin_pct=5.0,
        spread_bps=1.5,
        region="asia",
        market="AU",
    ),
    "IBJP225-CFD": CfdIndexSpec(
        symbol="IBJP225-CFD",
        yahoo_ticker="^N225",
        ib_symbol="IBJP225",
        ib_exchange="SMART",
        currency="JPY",
        multiplier=1.0,
        margin_pct=5.0,
        spread_bps=2.0,
        region="asia",
        market="JP",
    ),
    "IBHK50-CFD": CfdIndexSpec(
        symbol="IBHK50-CFD",
        yahoo_ticker="^HSI",
        ib_symbol="IBHK50",
        ib_exchange="SMART",
        currency="HKD",
        multiplier=1.0,
        margin_pct=5.0,
        spread_bps=2.0,
        region="asia",
        market="HK",
    ),
}


# =============================================================================
# LOOKUP FUNCTIONS
# =============================================================================


def get_contract_spec(symbol: str) -> FuturesContractSpec | None:
    """Look up a futures contract spec by internal symbol.

    Args:
        symbol: Internal symbol (e.g., "MES-FUT", "MET-FUT")

    Returns:
        FuturesContractSpec or None if not found
    """
    return FUTURES_REGISTRY.get(symbol.upper())


def get_all_futures_symbols() -> set[str]:
    """Get all registered futures symbols.

    Returns:
        Set of all internal futures symbol strings
    """
    return set(FUTURES_REGISTRY.keys())


def get_forex_spec(symbol: str) -> ForexPairSpec | None:
    """Look up a forex pair spec by internal symbol.

    Args:
        symbol: Internal symbol (e.g., "EURUSD-FX")

    Returns:
        ForexPairSpec or None if not found
    """
    return FOREX_REGISTRY.get(symbol.upper())


def get_all_forex_symbols() -> set[str]:
    """Get all registered forex symbols.

    Returns:
        Set of all internal forex symbol strings
    """
    return set(FOREX_REGISTRY.keys())


def get_cfd_spec(symbol: str) -> CfdIndexSpec | None:
    """Look up a CFD index spec by internal symbol.

    Args:
        symbol: Internal symbol (e.g., "IBUS500-CFD", "IBDE40-CFD")

    Returns:
        CfdIndexSpec or None if not found
    """
    return CFD_REGISTRY.get(symbol.upper())


def get_all_cfd_symbols() -> set[str]:
    """Get all registered CFD index symbols.

    Returns:
        Set of all internal CFD symbol strings
    """
    return set(CFD_REGISTRY.keys())
