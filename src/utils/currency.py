"""
Currency Conversion for International Stock Symbols
====================================================
Config-driven currency conversion utility.

Primary rates come from config.yaml (currency.rates section).
Hardcoded FALLBACK_RATES are used if config is unavailable.

Usage:
    from src.utils.currency import get_price_in_usd, get_fx_rate, get_currency_for_symbol

    price_usd = get_price_in_usd(15000.0, "9984.T")  # JPY -> USD
    rate = get_fx_rate("HSBA.L")                       # GBP pence -> USD
    currency = get_currency_for_symbol("TEF.MC")       # "EUR"

Created: 2026-02-08
Purpose: Centralize FX conversion, replace hardcoded rates scattered across codebase.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

# =============================================================================
# FALLBACK RATES (used when config.yaml is unavailable)
# =============================================================================
# These MUST stay in sync with config.yaml currency.rates section.
# They exist as a safety net for when config loading fails.

FALLBACK_RATES: dict[str, float] = {
    ".T": 0.0067,  # Japanese Yen
    ".HK": 0.128,  # Hong Kong Dollar
    ".L": 0.0127,  # British Pence (NOT pounds -- .L stocks quote in pence)
    ".PA": 1.08,  # Euro - Paris
    ".DE": 1.08,  # Euro - Germany (Frankfurt)
    ".MI": 1.08,  # Euro - Milan
    ".MC": 1.08,  # Euro - Madrid
    ".AS": 1.08,  # Euro - Amsterdam
    ".SW": 1.12,  # Swiss Franc
    ".SI": 0.74,  # Singapore Dollar
    ".NS": 0.012,  # Indian Rupee
    ".KS": 0.00077,  # Korean Won
    ".AX": 0.65,  # Australian Dollar
    ".JO": 0.055,  # South African Rand
    ".SN": 0.0011,  # Chilean Peso
    ".BA": 0.001,  # Argentine Peso
}

# =============================================================================
# CURRENCY NAME MAPPING (suffix -> ISO currency code)
# =============================================================================
# Used by get_currency_for_symbol() for informational purposes.

SUFFIX_TO_CURRENCY: dict[str, str] = {
    ".T": "JPY",
    ".HK": "HKD",
    ".L": "GBP_PENCE",  # Special: .L stocks quote in pence, not pounds
    ".PA": "EUR",
    ".DE": "EUR",
    ".MI": "EUR",
    ".MC": "EUR",
    ".AS": "EUR",
    ".SW": "CHF",
    ".SI": "SGD",
    ".NS": "INR",
    ".KS": "KRW",
    ".AX": "AUD",
    ".JO": "ZAR",
    ".SN": "CLP",
    ".BA": "ARS",
    ".SA": "BRL",
    ".MX": "MXN",
}


def _get_rates() -> dict[str, float]:
    """Load currency rates from config.yaml, falling back to hardcoded rates.

    Returns:
        Dictionary mapping exchange suffix to USD conversion rate.
    """
    try:
        from src.config import get_config

        cfg = get_config()
        config_rates = cfg.currency.rates
        if config_rates and isinstance(config_rates, dict) and len(config_rates) > 0:
            return config_rates
    except ImportError as e:
        # F035: scope the except to ImportError so legitimate config load
        # failures (malformed YAML, missing section, dataclass validation)
        # are NOT silently masked. ImportError covers the only benign case
        # we want to tolerate (a circular-import edge at startup); any
        # other exception should surface so the operator sees the real
        # problem instead of silently running on FALLBACK_RATES that
        # "MUST stay in sync" per the module comment.
        logger.debug("Config unavailable for currency rates, using fallback: %s", e)
    return FALLBACK_RATES


def get_currency_for_symbol(symbol: str) -> str:
    """Get ISO currency code for a symbol based on its exchange suffix.

    Args:
        symbol: Trading symbol (e.g., '9984.T', 'HSBA.L', 'AAPL', 'BTC-USD')

    Returns:
        ISO currency code string (e.g., 'JPY', 'GBP_PENCE', 'USD').
        Returns 'USD' for US stocks, crypto, and ADRs.

    Examples:
        >>> get_currency_for_symbol('9984.T')
        'JPY'
        >>> get_currency_for_symbol('HSBA.L')
        'GBP_PENCE'
        >>> get_currency_for_symbol('AAPL')
        'USD'
        >>> get_currency_for_symbol('BTC-USD')
        'USD'
    """
    # CFD indices: look up currency from registry
    if symbol.upper().endswith("-CFD"):
        try:
            from src.core.symbol_registry import get_cfd_spec

            spec = get_cfd_spec(symbol)
            if spec:
                return spec.currency
        except ImportError:
            logger.error(
                "CRITICAL: Cannot import symbol_registry for %s currency lookup. "
                "Returning 'USD' — currency may be wrong!",
                symbol,
            )
        return "USD"

    for suffix, currency in SUFFIX_TO_CURRENCY.items():
        if symbol.endswith(suffix):
            return currency
    return "USD"


def _get_cfd_fx_rate(symbol: str) -> float:
    """Get USD conversion rate for a CFD index symbol from the registry.

    CFD symbols like IBJP225-CFD have a currency field (JPY, EUR, etc.)
    that doesn't match any exchange suffix. We look up the currency from
    the registry and map to the appropriate FX rate.

    Returns 1.0 for USD-denominated CFDs (IBUS500, IBUS30, IBUST100).
    """
    try:
        from src.core.symbol_registry import get_cfd_spec

        spec = get_cfd_spec(symbol)
        if not spec or spec.currency == "USD":
            return 1.0

        # Map CFD currency to the closest exchange suffix rate
        currency_to_suffix = {
            "JPY": ".T",
            "EUR": ".DE",  # Any Eurozone suffix works
            "GBP": ".L",  # Note: .L is pence (0.0127), but CFDs quote in points not pence
            "AUD": ".AX",
            "HKD": ".HK",
        }
        suffix = currency_to_suffix.get(spec.currency)
        if suffix:
            rates = _get_rates()
            rate = rates.get(suffix, 1.0)
            # Special case: .L rate is for pence (GBP/100). CFD indices like
            # IBGB100 quote in GBP points, not pence. Use pound rate instead.
            if spec.currency == "GBP":
                rate = rate * 100  # pence->USD to pounds->USD
            return rate
    except ImportError:
        logger.error(
            "CRITICAL: Cannot import symbol_registry for %s FX rate. "
            "Returning 1.0 — prices may be in wrong currency!",
            symbol,
        )
    return 1.0


def get_fx_rate(symbol: str) -> float:
    """Get the USD conversion rate for a symbol based on its exchange suffix.

    The rate represents: 1 local currency unit = X USD.
    Returns 1.0 for USD-denominated symbols (US stocks, crypto).

    Args:
        symbol: Trading symbol (e.g., '9984.T', 'HSBA.L', 'AAPL', 'IBJP225-CFD')

    Returns:
        Conversion rate to multiply local price by to get USD.

    Examples:
        >>> get_fx_rate('9984.T')    # JPY
        0.0067
        >>> get_fx_rate('HSBA.L')    # GBP pence
        0.0127
        >>> get_fx_rate('AAPL')      # USD
        1.0
        >>> get_fx_rate('IBJP225-CFD')  # JPY CFD
        0.0067
    """
    # CFD indices: look up currency from registry
    if symbol.upper().endswith("-CFD"):
        return _get_cfd_fx_rate(symbol)

    rates = _get_rates()
    for suffix, rate in rates.items():
        if symbol.endswith(suffix):
            return rate
    return 1.0


def get_price_in_usd(price: float, symbol: str) -> float:
    """Convert a local currency price to USD based on the symbol's exchange suffix.

    .. deprecated::
        Use ``src.core.symbol_registry.get_price_in_usd()`` instead.
        This module is kept for ``scripts/generate_symbol_registry.py`` and tests.

    Args:
        price: Price in local currency (as returned by Yahoo Finance)
        symbol: Stock symbol with exchange suffix (e.g., '8306.T', 'HSBA.L')

    Returns:
        Price converted to USD. Returns unchanged price for US stocks/crypto/ADRs.

    Examples:
        >>> get_price_in_usd(15000.0, '9984.T')   # 15000 JPY -> ~100.50 USD
        100.5
        >>> get_price_in_usd(1500.0, 'HSBA.L')    # 1500 pence -> ~19.05 USD
        19.05
        >>> get_price_in_usd(150.0, 'AAPL')       # Already USD
        150.0
    """
    rate = get_fx_rate(symbol)
    return price * rate


def get_usd_to_native(usd_price: float, symbol: str) -> float:
    """Convert a USD price to the instrument's native (trading) currency.

    .. deprecated::
        Use ``src.core.symbol_registry.get_usd_to_native()`` instead.
        This module is kept for ``scripts/generate_symbol_registry.py`` and tests.

    Inverse of get_price_in_usd(). Used when sending prices to IB API
    which expects native currency (Bug Prevention #28).

    Args:
        usd_price: Price in USD.
        symbol: Trading symbol (e.g., 'IBJP225-CFD', 'ENEL.MI', 'AAPL').

    Returns:
        Price in the instrument's native currency.
        Returns unchanged price for USD-denominated symbols.

    Examples:
        >>> get_usd_to_native(385.0, 'IBJP225-CFD')  # USD -> JPY
        57462.69
        >>> get_usd_to_native(150.0, 'AAPL')  # USD -> USD
        150.0
    """
    fx_rate = get_fx_rate(symbol)
    if fx_rate <= 0 or fx_rate == 1.0:
        return usd_price
    return usd_price / fx_rate
