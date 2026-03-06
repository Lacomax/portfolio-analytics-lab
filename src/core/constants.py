"""
Shared Trading Constants - Single Source of Truth.

Pure data constants used across production, backtests, and IB live trading.
No I/O, no network, no logging, no side-effects.

Constants:
    INVERSE_ETFS        - Inverse leveraged ETF symbols
    BULL_ETFS           - Bull leveraged ETF symbols
    SECTOR_MAP          - Symbol-to-sector mapping for concentration limits
    SECTOR_CORRELATIONS - Leveraged ETF sector correlation data
    CURRENCY_TO_USD_FALLBACK - Exchange suffix to USD conversion rates (stale fallback)

Functions:
    get_price_in_usd()  - Convert local currency price to USD

Created: 2026-02-07
Purpose: Eliminate duplicated constants across 5-8 files (Task #18).
"""

# =============================================================================
# LEVERAGED ETF SETS
# =============================================================================
# Most complete version: from paper_trader_v4.py / ib_live_v4.py (9 inverse, 8 bull)

INVERSE_ETFS: frozenset[str] = frozenset(
    {
        "TZA",
        "SOXS",
        "LABD",
        "SPXS",
        "SDOW",
        "TECS",
        "FAZ",
        "ERY",
        "YANG",
        # Additional from paper_trader_ib_live.py
        "SQQQ",
        "JDST",
        "DUST",
    }
)

BULL_ETFS: frozenset[str] = frozenset(
    {
        "LABU",
        "SOXL",
        "TQQQ",
        "SPXL",
        "UDOW",
        "TECL",
        "FAS",
        "YINN",
        # Additional from paper_trader_ib_live.py
        "BOIL",
    }
)

# Complete leveraged ETF set (inverse + bull) for broad classification/regime
# filtering. NOTE: This is a superset of symbol_classifier.DEFAULT_LEVERAGED_ETFS
# and TradingConfig.leveraged_etfs, which only contain the TRADED subset (11 symbols
# loaded from config.yaml). Use ALL_LEVERAGED_ETFS for "is this any leveraged ETF?"
# classification; use config.leveraged_etfs for "is this in our trading universe?".
ALL_LEVERAGED_ETFS: frozenset[str] = INVERSE_ETFS | BULL_ETFS


# =============================================================================
# SECTOR MAPPING (for concentration limits)
# =============================================================================
# Merged from production (paper_trader_v4.py) + backtest (unified_backtest_engine.py)
# Used to enforce max-per-sector limits during entry filtering.

SECTOR_MAP: dict[str, str] = {
    # Quantum computing
    "IONQ": "quantum",
    "RGTI": "quantum",
    "QBTS": "quantum",
    "ARQQ": "quantum",
    "QUBT": "quantum",
    # Gold miners (leveraged)
    "JDST": "gold_miners",
    "DUST": "gold_miners",
    # Biotech (leveraged)
    "LABD": "biotech",
    "LABU": "biotech",
    # Semiconductors (leveraged)
    "SOXS": "semiconductor",
    "SOXL": "semiconductor",
    # Big-cap tech (from backtest engines)
    "NVDA": "semiconductor",
    "AMD": "semiconductor",
    "INTC": "semiconductor",
    "AAPL": "tech",
    "MSFT": "tech",
    "GOOGL": "tech",
    "META": "tech",
    "AMZN": "retail",
    "TSLA": "auto",
    "COIN": "crypto_stock",
    # European (from cpcv_parameter_optimizer.py)
    "BA.L": "aerospace",
    "RR.L": "aerospace",
    "TEF.MC": "telecom",
    "RIO.L": "mining",
    "HSBA.L": "financials",
    "SAN.MC": "financials",
    "AZN.L": "healthcare",
    "INGA.AS": "financials",
    "BNP.PA": "financials",
    # Healthcare / Industrials
    "MRNA": "healthcare",
    "UPST": "financials",
    "GE": "industrials",
}


# =============================================================================
# SECTOR CORRELATIONS (leveraged ETF underlying relationships)
# =============================================================================

SECTOR_CORRELATIONS: dict[str, dict[str, str | int]] = {
    "JDST": {"underlying": "GLD", "correlation": -1, "sector": "gold_miners"},
    "DUST": {"underlying": "GLD", "correlation": -1, "sector": "gold_miners"},
    "LABD": {"underlying": "XBI", "correlation": -1, "sector": "biotech"},
    "LABU": {"underlying": "XBI", "correlation": 1, "sector": "biotech"},
    "SOXS": {"underlying": "SMH", "correlation": -1, "sector": "semiconductor"},
    "SOXL": {"underlying": "SMH", "correlation": 1, "sector": "semiconductor"},
}


# =============================================================================
# CURRENCY CONVERSION FOR INTERNATIONAL STOCKS
# =============================================================================
# Yahoo Finance returns prices in local currency. We need to convert to USD
# for position sizing. These are approximate rates - updated periodically.
# Rates represent: 1 local currency unit = X USD
#
# Last updated: 2026-02-06. Review quarterly or when position sizing seems off.
# Most complete version: from paper_trader_v4.py (includes .JO, .SN, .BA)

# Fallback rates — stale, use live FX when available
CURRENCY_TO_USD_FALLBACK: dict[str, float] = {
    # Japanese Yen (1 JPY ~ 0.0067 USD at ~150 JPY/USD)
    ".T": 0.0067,
    # Hong Kong Dollar (1 HKD ~ 0.128 USD at ~7.8 HKD/USD)
    ".HK": 0.128,
    # British Pence - .L stocks are in pence! (1 pence = 0.01 GBP ~ 0.0127 USD)
    ".L": 0.0127,
    # Euro (1 EUR ~ 1.08 USD)
    ".PA": 1.08,  # Paris
    ".DE": 1.08,  # Germany (Frankfurt)
    ".MI": 1.08,  # Milan
    ".MC": 1.08,  # Madrid
    ".AS": 1.08,  # Amsterdam
    # Swiss Franc (1 CHF ~ 1.12 USD - distinct from EUR)
    ".SW": 1.12,
    # Singapore Dollar (1 SGD ~ 0.74 USD)
    ".SI": 0.74,
    # Indian Rupee (1 INR ~ 0.012 USD at ~83 INR/USD)
    ".NS": 0.012,
    # Korean Won (1 KRW ~ 0.00077 USD at ~1300 KRW/USD)
    ".KS": 0.00077,
    # Australian Dollar (1 AUD ~ 0.65 USD)
    ".AX": 0.65,
    # South African Rand (1 ZAR ~ 0.055 USD at ~18 ZAR/USD)
    ".JO": 0.055,
    # Chilean Peso (1 CLP ~ 0.0011 USD at ~900 CLP/USD)
    ".SN": 0.0011,
    # Argentine Peso (volatile - 1 ARS ~ 0.001 USD)
    ".BA": 0.001,
}


# NOTE: get_price_in_usd() was removed from this module (v3.47.0).
# Use the canonical version from src.utils.currency which supports config-driven
# rates, CFD registry lookup, and proper fallback. Re-exported via src.core.__init__.


def validate_currency_rates(live_rates: dict[str, float], threshold_pct: float = 5.0) -> list[str]:
    """Compare static CURRENCY_TO_USD_FALLBACK rates against live rates.

    Pure function (no I/O). Caller is responsible for fetching live rates.

    Args:
        live_rates: Dict mapping exchange suffix (e.g. ".T") to live USD rate.
        threshold_pct: Drift percentage above which a warning is emitted.

    Returns:
        List of warning strings for any rates drifting beyond threshold.
    """
    warnings: list[str] = []
    for suffix, static_rate in CURRENCY_TO_USD_FALLBACK.items():
        if suffix in live_rates:
            live = live_rates[suffix]
            if static_rate <= 0:
                continue
            drift_pct = abs(live - static_rate) / static_rate * 100
            if drift_pct > threshold_pct:
                warnings.append(
                    f"{suffix}: static={static_rate}, live={live}, drift={drift_pct:.1f}%"
                )
    return warnings
