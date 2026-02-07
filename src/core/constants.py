"""
Shared Trading Constants - Single Source of Truth.

Pure data constants used across production, backtests, and IB live trading.
No I/O, no network, no logging, no side-effects.

Constants:
    INVERSE_ETFS        - Inverse leveraged ETF symbols
    BULL_ETFS           - Bull leveraged ETF symbols
    SECTOR_MAP          - Symbol-to-sector mapping for concentration limits
    SECTOR_CORRELATIONS - Leveraged ETF sector correlation data
    CURRENCY_TO_USD     - Exchange suffix to USD conversion rates

Functions:
    get_price_in_usd()  - Convert local currency price to USD

Created: 2026-02-07
Purpose: Eliminate duplicated constants across 5-8 files (Task #18).
"""

from __future__ import annotations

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
    "SOXS": "semiconductors",
    "SOXL": "semiconductors",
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

SECTOR_CORRELATIONS: dict[str, dict] = {
    "JDST": {"underlying": "GLD", "correlation": -1, "sector": "gold_miners"},
    "DUST": {"underlying": "GLD", "correlation": -1, "sector": "gold_miners"},
    "LABD": {"underlying": "XBI", "correlation": -1, "sector": "biotech"},
    "LABU": {"underlying": "XBI", "correlation": 1, "sector": "biotech"},
    "SOXS": {"underlying": "SMH", "correlation": -1, "sector": "semiconductors"},
    "SOXL": {"underlying": "SMH", "correlation": 1, "sector": "semiconductors"},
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

CURRENCY_TO_USD: dict[str, float] = {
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


def get_price_in_usd(price: float, symbol: str) -> float:
    """Convert local currency price to USD for position sizing.

    Args:
        price: Price in local currency (from Yahoo Finance)
        symbol: Stock symbol with exchange suffix (e.g., 8306.T, HSBA.L)

    Returns:
        Price converted to USD. Returns unchanged price for US stocks/crypto/ADRs.
    """
    for suffix, rate in CURRENCY_TO_USD.items():
        if symbol.endswith(suffix):
            return price * rate
    # Default: assume USD (US stocks, crypto, ADRs)
    return price
