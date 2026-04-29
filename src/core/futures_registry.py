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
    expiry_rule: str  # "third_friday", "third_wednesday", "last_business_day", "last_friday"
    roll_days: int = 5  # Days before expiry to trigger roll
    asset_subclass: str = ""  # "equity_index", "commodity", "volatility", "rates", "crypto"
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
        roll_days=15,
        asset_subclass="commodity",
    ),
    "MCL-FUT": FuturesContractSpec(
        symbol="MCL-FUT",
        yahoo_ticker="CL=F",
        ib_symbol="MCL",
        ib_exchange="NYMEX",
        currency="USD",
        multiplier=100.0,
        margin_per_contract=1000.0,
        commission_per_side=0.62,
        cycle="monthly",
        # MCL terminates 1 biz day BEFORE the corresponding-month CL contract
        # (CME spec). Using the CL rule directly was off by ~1 month for the
        # contract-month label IB returns. See incident 2026-04-29 (MCLM6 LTD
        # 2026-05-18 vs our calc 2026-04-21, delta=27d).
        expiry_rule="mcl_expiry",
        roll_days=15,
        asset_subclass="commodity",
    ),
    # NOTE: Full-size silver (5000 oz). Requires equity > $60K for 1 contract
    # at 20% max position. Position sizer returns 0 at lower equity levels.
    "SIL-FUT": FuturesContractSpec(
        symbol="SIL-FUT",
        yahoo_ticker="SI=F",
        ib_symbol="SI",  # IB uses SI + tradingClass=SIL (Micro Silver 1000oz)
        ib_exchange="COMEX",
        currency="USD",
        multiplier=1000.0,  # Micro Silver = 1/5th of full Silver (5000oz)
        margin_per_contract=2400.0,  # ~1/5th of full Silver margin
        commission_per_side=1.50,
        cycle="bimonthly_even",  # COMEX silver: Feb/Apr/Jun/Aug/Oct/Dec (like gold)
        expiry_rule="third_last_biz_day",  # COMEX: 3rd-to-last biz day
        roll_days=15,
        asset_subclass="commodity",
        trading_class="SIL",  # Disambiguate Micro Silver from full Silver (SI)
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
        roll_days=15,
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
        expiry_rule="seventh_last_biz_day",
        roll_days=15,
        asset_subclass="rates",
    ),
    # =================================================================
    # NEW FUTURES (v3.69.0) — Full-size contracts + additional micros
    # =================================================================
    # --- US Equity Index (full-size) ---
    "ES-FUT": FuturesContractSpec(
        symbol="ES-FUT",
        yahoo_ticker="ES=F",
        ib_symbol="ES",
        ib_exchange="CME",
        currency="USD",
        multiplier=50.0,
        margin_per_contract=15100.0,
        commission_per_side=1.24,
        cycle="quarterly",
        expiry_rule="third_friday",
        roll_days=5,
        asset_subclass="equity_index",
    ),
    "NQ-FUT": FuturesContractSpec(
        symbol="NQ-FUT",
        yahoo_ticker="NQ=F",
        ib_symbol="NQ",
        ib_exchange="CME",
        currency="USD",
        multiplier=20.0,
        margin_per_contract=21000.0,
        commission_per_side=1.24,
        cycle="quarterly",
        expiry_rule="third_friday",
        roll_days=5,
        asset_subclass="equity_index",
    ),
    "YM-FUT": FuturesContractSpec(
        symbol="YM-FUT",
        yahoo_ticker="YM=F",
        ib_symbol="YM",
        ib_exchange="CBOT",
        currency="USD",
        multiplier=5.0,
        margin_per_contract=10000.0,
        commission_per_side=1.24,
        cycle="quarterly",
        expiry_rule="third_friday",
        roll_days=5,
        asset_subclass="equity_index",
    ),
    "MYM-FUT": FuturesContractSpec(
        symbol="MYM-FUT",
        yahoo_ticker="YM=F",
        ib_symbol="MYM",
        ib_exchange="CBOT",
        currency="USD",
        multiplier=0.5,
        margin_per_contract=1000.0,
        commission_per_side=0.62,
        cycle="quarterly",
        expiry_rule="third_friday",
        roll_days=5,
        asset_subclass="equity_index",
    ),
    "RTY-FUT": FuturesContractSpec(
        symbol="RTY-FUT",
        yahoo_ticker="RTY=F",
        ib_symbol="RTY",
        ib_exchange="CME",
        currency="USD",
        multiplier=50.0,
        margin_per_contract=7500.0,
        commission_per_side=1.24,
        cycle="quarterly",
        expiry_rule="third_friday",
        roll_days=5,
        asset_subclass="equity_index",
    ),
    # --- Asian equity index ---
    "NKD-FUT": FuturesContractSpec(
        symbol="NKD-FUT",
        yahoo_ticker="NKD=F",
        ib_symbol="NKD",
        ib_exchange="CME",
        currency="USD",
        multiplier=5.0,
        margin_per_contract=7000.0,
        commission_per_side=1.60,
        cycle="quarterly",
        expiry_rule="third_friday",
        roll_days=5,
        asset_subclass="equity_index",
    ),
    # --- Energy ---
    "CL-FUT": FuturesContractSpec(
        symbol="CL-FUT",
        yahoo_ticker="CL=F",
        ib_symbol="CL",
        ib_exchange="NYMEX",
        currency="USD",
        multiplier=1000.0,
        margin_per_contract=8000.0,
        commission_per_side=1.50,
        cycle="monthly",
        expiry_rule="three_biz_before_25th_prior",
        roll_days=15,
        asset_subclass="commodity",
    ),
    "BZ-FUT": FuturesContractSpec(
        symbol="BZ-FUT",
        yahoo_ticker="BZ=F",
        ib_symbol="BZ",  # NYMEX Brent Last Day Financial (paper acct; BRN on ICEEU needs permissions)
        ib_exchange="NYMEX",
        currency="USD",
        multiplier=1000.0,
        margin_per_contract=8000.0,
        commission_per_side=1.50,
        cycle="monthly",
        expiry_rule="three_biz_before_25th_prior",  # BZ settles in prior month like MCL
        roll_days=15,
        asset_subclass="commodity",
    ),
    "RB-FUT": FuturesContractSpec(
        symbol="RB-FUT",
        yahoo_ticker="RB=F",
        ib_symbol="RB",
        ib_exchange="NYMEX",
        currency="USD",
        multiplier=42000.0,
        margin_per_contract=7500.0,
        commission_per_side=1.50,
        cycle="monthly",
        expiry_rule="last_business_day",
        roll_days=15,
        asset_subclass="commodity",
    ),
    "HO-FUT": FuturesContractSpec(
        symbol="HO-FUT",
        yahoo_ticker="HO=F",
        ib_symbol="HO",
        ib_exchange="NYMEX",
        currency="USD",
        multiplier=42000.0,
        margin_per_contract=7500.0,
        commission_per_side=1.50,
        cycle="monthly",
        expiry_rule="last_business_day",
        roll_days=15,
        asset_subclass="commodity",
    ),
    # --- Metals ---
    "GC-FUT": FuturesContractSpec(
        symbol="GC-FUT",
        yahoo_ticker="GC=F",
        ib_symbol="GC",
        ib_exchange="COMEX",
        currency="USD",
        multiplier=100.0,
        margin_per_contract=11500.0,
        commission_per_side=1.50,
        cycle="bimonthly_even",
        expiry_rule="third_last_biz_day",
        roll_days=15,
        asset_subclass="commodity",
    ),
    "SI-FUT": FuturesContractSpec(
        symbol="SI-FUT",
        yahoo_ticker="SI=F",
        ib_symbol="SI",
        ib_exchange="COMEX",
        currency="USD",
        multiplier=5000.0,
        margin_per_contract=12000.0,
        commission_per_side=1.50,
        cycle="bimonthly_even",
        expiry_rule="third_last_biz_day",
        roll_days=15,
        asset_subclass="commodity",
        trading_class="SI",  # Disambiguate full Silver from Micro Silver (SIL)
    ),
    "PL-FUT": FuturesContractSpec(
        symbol="PL-FUT",
        yahoo_ticker="PL=F",
        ib_symbol="PL",
        ib_exchange="NYMEX",
        currency="USD",
        multiplier=50.0,
        margin_per_contract=4000.0,
        commission_per_side=1.50,
        cycle="quarterly",
        expiry_rule="last_business_day",
        roll_days=15,
        asset_subclass="commodity",
    ),
    "HG-FUT": FuturesContractSpec(
        symbol="HG-FUT",
        yahoo_ticker="HG=F",
        ib_symbol="HG",
        ib_exchange="COMEX",
        currency="USD",
        multiplier=25000.0,
        margin_per_contract=6000.0,
        commission_per_side=1.50,
        cycle="monthly",
        expiry_rule="third_last_biz_day",
        roll_days=15,
        asset_subclass="commodity",
    ),
    # --- Agriculture ---
    "ZC-FUT": FuturesContractSpec(
        symbol="ZC-FUT",
        yahoo_ticker="ZC=F",
        ib_symbol="ZC",
        ib_exchange="CBOT",
        currency="USD",
        multiplier=50.0,
        margin_per_contract=1500.0,
        commission_per_side=1.50,
        cycle="cbot_grain",
        expiry_rule="biz_day_before_15th",
        # roll_days=25 (NOT 15): cbot grains are physical-deliverable, so IB
        # liquidates positions ~5-7 days BEFORE first notice day (last biz day
        # of the month prior to delivery), not before expiry. Example: May
        # 2026 contract, expiry=2026-05-14, first_notice=~2026-04-30. With
        # roll_days=15 the roll_date=2026-04-29 — TWS already warned by
        # 2026-04-28. Bumping to 25 rolls ~10 days before first notice.
        # See docs/incidents/2026-04-28-v4-db-stabilization-day.md (bug #4).
        roll_days=25,
        asset_subclass="commodity",
    ),
    "ZS-FUT": FuturesContractSpec(
        symbol="ZS-FUT",
        yahoo_ticker="ZS=F",
        ib_symbol="ZS",
        ib_exchange="CBOT",
        currency="USD",
        multiplier=50.0,
        margin_per_contract=2500.0,
        commission_per_side=1.50,
        cycle="cbot_soybean",
        expiry_rule="biz_day_before_15th",
        roll_days=25,  # physical delivery — see ZC-FUT comment above
        asset_subclass="commodity",
    ),
    "ZW-FUT": FuturesContractSpec(
        symbol="ZW-FUT",
        yahoo_ticker="ZW=F",
        ib_symbol="ZW",
        ib_exchange="CBOT",
        currency="USD",
        multiplier=50.0,
        margin_per_contract=1500.0,
        commission_per_side=1.50,
        cycle="cbot_grain",
        expiry_rule="biz_day_before_15th",
        roll_days=25,  # physical delivery — see ZC-FUT comment above
        asset_subclass="commodity",
    ),
    "SB-FUT": FuturesContractSpec(
        symbol="SB-FUT",
        yahoo_ticker="SB=F",
        ib_symbol="SB",
        ib_exchange="NYBOT",
        currency="USD",
        multiplier=1120.0,
        margin_per_contract=1200.0,
        commission_per_side=1.50,
        cycle="quarterly",
        expiry_rule="last_business_day",
        roll_days=15,
        asset_subclass="commodity",
    ),
    "KC-FUT": FuturesContractSpec(
        symbol="KC-FUT",
        yahoo_ticker="KC=F",
        ib_symbol="KC",
        ib_exchange="NYBOT",
        currency="USD",
        multiplier=375.0,
        margin_per_contract=8000.0,
        commission_per_side=1.50,
        cycle="quarterly",
        expiry_rule="last_business_day",
        roll_days=15,
        asset_subclass="commodity",
    ),
    "CT-FUT": FuturesContractSpec(
        symbol="CT-FUT",
        yahoo_ticker="CT=F",
        ib_symbol="CT",
        ib_exchange="NYBOT",
        currency="USD",
        multiplier=500.0,
        margin_per_contract=3000.0,
        commission_per_side=1.50,
        cycle="quarterly",
        expiry_rule="last_business_day",
        roll_days=15,
        asset_subclass="commodity",
    ),
    "CC-FUT": FuturesContractSpec(
        symbol="CC-FUT",
        yahoo_ticker="CC=F",
        ib_symbol="CC",
        ib_exchange="NYBOT",
        currency="USD",
        multiplier=10.0,
        margin_per_contract=10000.0,
        commission_per_side=1.50,
        cycle="quarterly",
        expiry_rule="last_business_day",
        roll_days=15,
        asset_subclass="commodity",
    ),
    # --- Livestock ---
    "LE-FUT": FuturesContractSpec(
        symbol="LE-FUT",
        yahoo_ticker="LE=F",
        ib_symbol="LE",
        ib_exchange="CME",
        currency="USD",
        multiplier=400.0,
        margin_per_contract=2000.0,
        commission_per_side=1.50,
        cycle="bimonthly_even",
        expiry_rule="last_business_day",
        roll_days=15,
        asset_subclass="commodity",
    ),
    "HE-FUT": FuturesContractSpec(
        symbol="HE-FUT",
        yahoo_ticker="HE=F",
        ib_symbol="HE",
        ib_exchange="CME",
        currency="USD",
        multiplier=400.0,
        margin_per_contract=1500.0,
        commission_per_side=1.50,
        cycle="bimonthly_even",
        expiry_rule="last_business_day",
        roll_days=15,
        asset_subclass="commodity",
    ),
    # --- Bonds ---
    "ZN-FUT": FuturesContractSpec(
        symbol="ZN-FUT",
        yahoo_ticker="ZN=F",
        ib_symbol="ZN",
        ib_exchange="CBOT",
        currency="USD",
        multiplier=1000.0,
        margin_per_contract=2000.0,
        commission_per_side=0.85,
        cycle="quarterly",
        expiry_rule="seventh_last_biz_day",
        roll_days=15,
        asset_subclass="rates",
    ),
    "ZB-FUT": FuturesContractSpec(
        symbol="ZB-FUT",
        yahoo_ticker="ZB=F",
        ib_symbol="ZB",
        ib_exchange="CBOT",
        currency="USD",
        multiplier=1000.0,
        margin_per_contract=3500.0,
        commission_per_side=0.85,
        cycle="quarterly",
        expiry_rule="seventh_last_biz_day",
        roll_days=15,
        asset_subclass="rates",
    ),
    "ZF-FUT": FuturesContractSpec(
        symbol="ZF-FUT",
        yahoo_ticker="ZF=F",
        ib_symbol="ZF",
        ib_exchange="CBOT",
        currency="USD",
        multiplier=1000.0,
        margin_per_contract=1200.0,
        commission_per_side=0.85,
        cycle="quarterly",
        expiry_rule="seventh_last_biz_day",
        roll_days=15,
        asset_subclass="rates",
    ),
    "ZT-FUT": FuturesContractSpec(
        symbol="ZT-FUT",
        yahoo_ticker="ZT=F",
        ib_symbol="ZT",
        ib_exchange="CBOT",
        currency="USD",
        multiplier=2000.0,
        margin_per_contract=800.0,
        commission_per_side=0.85,
        cycle="quarterly",
        expiry_rule="seventh_last_biz_day",
        roll_days=15,
        asset_subclass="rates",
    ),
    # --- FX Futures (currency futures on CME) ---
    "6E-FUT": FuturesContractSpec(
        symbol="6E-FUT",
        yahoo_ticker="6E=F",
        ib_symbol="EUR",  # IBKR uses base currency symbol
        ib_exchange="CME",
        currency="USD",
        multiplier=125000.0,
        margin_per_contract=3000.0,
        commission_per_side=1.24,
        cycle="quarterly",
        expiry_rule="third_wednesday",
        roll_days=5,
        asset_subclass="rates",
    ),
    "6J-FUT": FuturesContractSpec(
        symbol="6J-FUT",
        yahoo_ticker="6J=F",
        ib_symbol="JPY",
        ib_exchange="CME",
        currency="USD",
        multiplier=12500000.0,
        margin_per_contract=3500.0,
        commission_per_side=1.24,
        cycle="quarterly",
        expiry_rule="third_wednesday",
        roll_days=5,
        asset_subclass="rates",
    ),
    "6B-FUT": FuturesContractSpec(
        symbol="6B-FUT",
        yahoo_ticker="6B=F",
        ib_symbol="GBP",
        ib_exchange="CME",
        currency="USD",
        multiplier=62500.0,
        margin_per_contract=2500.0,
        commission_per_side=1.24,
        cycle="quarterly",
        expiry_rule="third_wednesday",
        roll_days=5,
        asset_subclass="rates",
    ),
    "6S-FUT": FuturesContractSpec(
        symbol="6S-FUT",
        yahoo_ticker="6S=F",
        ib_symbol="CHF",
        ib_exchange="CME",
        currency="USD",
        multiplier=125000.0,
        margin_per_contract=3000.0,
        commission_per_side=1.24,
        cycle="quarterly",
        expiry_rule="third_wednesday",
        roll_days=5,
        asset_subclass="rates",
    ),
    "6A-FUT": FuturesContractSpec(
        symbol="6A-FUT",
        yahoo_ticker="6A=F",
        ib_symbol="AUD",
        ib_exchange="CME",
        currency="USD",
        multiplier=100000.0,
        margin_per_contract=2000.0,
        commission_per_side=1.24,
        cycle="quarterly",
        expiry_rule="third_wednesday",
        roll_days=5,
        asset_subclass="rates",
    ),
    "6C-FUT": FuturesContractSpec(
        symbol="6C-FUT",
        yahoo_ticker="6C=F",
        ib_symbol="CAD",
        ib_exchange="CME",
        currency="USD",
        multiplier=100000.0,
        margin_per_contract=1500.0,
        commission_per_side=1.24,
        cycle="quarterly",
        expiry_rule="third_wednesday",
        roll_days=5,
        asset_subclass="rates",
    ),
    "M6E-FUT": FuturesContractSpec(
        symbol="M6E-FUT",
        yahoo_ticker="6E=F",  # Proxy: M6E uses same underlying as 6E
        ib_symbol="M6E",
        ib_exchange="CME",
        currency="USD",
        multiplier=12500.0,
        margin_per_contract=300.0,
        commission_per_side=0.62,
        cycle="quarterly",
        expiry_rule="third_wednesday",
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
    # --- Majors (new) ---
    "USDCHF-FX": ForexPairSpec(
        symbol="USDCHF-FX",
        yahoo_ticker="USDCHF=X",
        ib_base="USD",
        ib_quote="CHF",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "USDCAD-FX": ForexPairSpec(
        symbol="USDCAD-FX",
        yahoo_ticker="USDCAD=X",
        ib_base="USD",
        ib_quote="CAD",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "NZDUSD-FX": ForexPairSpec(
        symbol="NZDUSD-FX",
        yahoo_ticker="NZDUSD=X",
        ib_base="NZD",
        ib_quote="USD",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    # --- EUR crosses ---
    "EURGBP-FX": ForexPairSpec(
        symbol="EURGBP-FX",
        yahoo_ticker="EURGBP=X",
        ib_base="EUR",
        ib_quote="GBP",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "EURJPY-FX": ForexPairSpec(
        symbol="EURJPY-FX",
        yahoo_ticker="EURJPY=X",
        ib_base="EUR",
        ib_quote="JPY",
        pip_size=0.01,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "EURCHF-FX": ForexPairSpec(
        symbol="EURCHF-FX",
        yahoo_ticker="EURCHF=X",
        ib_base="EUR",
        ib_quote="CHF",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "EURAUD-FX": ForexPairSpec(
        symbol="EURAUD-FX",
        yahoo_ticker="EURAUD=X",
        ib_base="EUR",
        ib_quote="AUD",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "EURCAD-FX": ForexPairSpec(
        symbol="EURCAD-FX",
        yahoo_ticker="EURCAD=X",
        ib_base="EUR",
        ib_quote="CAD",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "EURNZD-FX": ForexPairSpec(
        symbol="EURNZD-FX",
        yahoo_ticker="EURNZD=X",
        ib_base="EUR",
        ib_quote="NZD",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "EURSEK-FX": ForexPairSpec(
        symbol="EURSEK-FX",
        yahoo_ticker="EURSEK=X",
        ib_base="EUR",
        ib_quote="SEK",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "EURNOK-FX": ForexPairSpec(
        symbol="EURNOK-FX",
        yahoo_ticker="EURNOK=X",
        ib_base="EUR",
        ib_quote="NOK",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    # --- Other crosses ---
    "GBPJPY-FX": ForexPairSpec(
        symbol="GBPJPY-FX",
        yahoo_ticker="GBPJPY=X",
        ib_base="GBP",
        ib_quote="JPY",
        pip_size=0.01,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "GBPCHF-FX": ForexPairSpec(
        symbol="GBPCHF-FX",
        yahoo_ticker="GBPCHF=X",
        ib_base="GBP",
        ib_quote="CHF",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "GBPAUD-FX": ForexPairSpec(
        symbol="GBPAUD-FX",
        yahoo_ticker="GBPAUD=X",
        ib_base="GBP",
        ib_quote="AUD",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "AUDJPY-FX": ForexPairSpec(
        symbol="AUDJPY-FX",
        yahoo_ticker="AUDJPY=X",
        ib_base="AUD",
        ib_quote="JPY",
        pip_size=0.01,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "AUDNZD-FX": ForexPairSpec(
        symbol="AUDNZD-FX",
        yahoo_ticker="AUDNZD=X",
        ib_base="AUD",
        ib_quote="NZD",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "CADJPY-FX": ForexPairSpec(
        symbol="CADJPY-FX",
        yahoo_ticker="CADJPY=X",
        ib_base="CAD",
        ib_quote="JPY",
        pip_size=0.01,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "CHFJPY-FX": ForexPairSpec(
        symbol="CHFJPY-FX",
        yahoo_ticker="CHFJPY=X",
        ib_base="CHF",
        ib_quote="JPY",
        pip_size=0.01,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "NZDJPY-FX": ForexPairSpec(
        symbol="NZDJPY-FX",
        yahoo_ticker="NZDJPY=X",
        ib_base="NZD",
        ib_quote="JPY",
        pip_size=0.01,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    # --- Exotics ---
    "USDMXN-FX": ForexPairSpec(
        symbol="USDMXN-FX",
        yahoo_ticker="USDMXN=X",
        ib_base="USD",
        ib_quote="MXN",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "USDZAR-FX": ForexPairSpec(
        symbol="USDZAR-FX",
        yahoo_ticker="USDZAR=X",
        ib_base="USD",
        ib_quote="ZAR",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "USDTRY-FX": ForexPairSpec(
        symbol="USDTRY-FX",
        yahoo_ticker="USDTRY=X",
        ib_base="USD",
        ib_quote="TRY",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "USDSGD-FX": ForexPairSpec(
        symbol="USDSGD-FX",
        yahoo_ticker="USDSGD=X",
        ib_base="USD",
        ib_quote="SGD",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "USDHKD-FX": ForexPairSpec(
        symbol="USDHKD-FX",
        yahoo_ticker="USDHKD=X",
        ib_base="USD",
        ib_quote="HKD",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "USDCNH-FX": ForexPairSpec(
        symbol="USDCNH-FX",
        yahoo_ticker="USDCNH=X",
        ib_base="USD",
        ib_quote="CNH",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "USDPLN-FX": ForexPairSpec(
        symbol="USDPLN-FX",
        yahoo_ticker="USDPLN=X",
        ib_base="USD",
        ib_quote="PLN",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "USDCZK-FX": ForexPairSpec(
        symbol="USDCZK-FX",
        yahoo_ticker="USDCZK=X",
        ib_base="USD",
        ib_quote="CZK",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "USDHUF-FX": ForexPairSpec(
        symbol="USDHUF-FX",
        yahoo_ticker="USDHUF=X",
        ib_base="USD",
        ib_quote="HUF",
        pip_size=0.01,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "USDSEK-FX": ForexPairSpec(
        symbol="USDSEK-FX",
        yahoo_ticker="USDSEK=X",
        ib_base="USD",
        ib_quote="SEK",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "USDNOK-FX": ForexPairSpec(
        symbol="USDNOK-FX",
        yahoo_ticker="USDNOK=X",
        ib_base="USD",
        ib_quote="NOK",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "USDDKK-FX": ForexPairSpec(
        symbol="USDDKK-FX",
        yahoo_ticker="USDDKK=X",
        ib_base="USD",
        ib_quote="DKK",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "USDILS-FX": ForexPairSpec(
        symbol="USDILS-FX",
        yahoo_ticker="USDILS=X",
        ib_base="USD",
        ib_quote="ILS",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "EURPLN-FX": ForexPairSpec(
        symbol="EURPLN-FX",
        yahoo_ticker="EURPLN=X",
        ib_base="EUR",
        ib_quote="PLN",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "EURCZK-FX": ForexPairSpec(
        symbol="EURCZK-FX",
        yahoo_ticker="EURCZK=X",
        ib_base="EUR",
        ib_quote="CZK",
        pip_size=0.0001,
        min_lot=1000,
        commission_bps=0.20,
        commission_min=2.00,
    ),
    "EURHUF-FX": ForexPairSpec(
        symbol="EURHUF-FX",
        yahoo_ticker="EURHUF=X",
        ib_base="EUR",
        ib_quote="HUF",
        pip_size=0.01,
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
