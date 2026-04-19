"""
AssetClass — polymorphic asset classification.

Replaces the 139+ inline ``is_crypto(symbol)`` / ``is_forex(symbol)`` /
``is_cfd_index(symbol)`` dispatches scattered across entry_filters, exit_pipeline,
scanner, and backtests with a single polymorphic enum carrying per-asset
defaults and predicates.

**Migration status**: the enum + factory are in place; inline predicate
migration is deferred to follow-up commits (139 call sites — see task #5
in the 2026-04-19 critique and the ``still pending`` section of
``docs/plans/2026-04-19-config-consolidation.md``). The existing
``src/core/symbol_registry.py`` predicates (``is_crypto``, ``is_forex``, etc.)
remain canonical for now; this module sits on top of them.

Usage (the canonical pattern for new code):

    from src.core.asset_class import AssetClass

    cls = AssetClass.for_symbol("BTC-USD")  # AssetClass.CRYPTO
    if cls.is_crypto_like:
        ...
    max_hold = cls.default_max_hold_hours  # 96 for crypto

The anti-pattern to replace (existing sites will be migrated incrementally):

    if is_crypto(symbol):
        max_hold = 96
    elif is_forex(symbol):
        max_hold = 720
    elif is_cfd_index(symbol):
        max_hold = 720
    else:
        max_hold = 720  # stocks

Becomes::

    max_hold = AssetClass.for_symbol(symbol).default_max_hold_hours
"""

from __future__ import annotations

from enum import Enum

from src.core.symbol_registry import (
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


class AssetClass(Enum):
    """Polymorphic asset classification.

    The classification order matters: crypto-futures checked before
    futures; leveraged ETFs before us_stock. ``for_symbol`` implements
    that order.
    """

    CRYPTO = "crypto"
    CRYPTO_FUTURES = "crypto_futures"
    FUTURES = "futures"
    FOREX = "forex"
    CFD_INDEX = "cfd_index"
    LEVERAGED_ETF = "leveraged_etf"
    EUROPEAN_STOCK = "european_stock"
    ASIAN_STOCK = "asian_stock"
    EMERGING_STOCK = "emerging_stock"
    US_STOCK = "us_stock"

    # =========================================================================
    # FACTORY
    # =========================================================================

    @classmethod
    def for_symbol(cls, symbol: str) -> AssetClass:
        """Classify a symbol into its AssetClass.

        Classification precedence (most specific → most generic):
          1. crypto (spot)
          2. crypto-futures
          3. other futures
          4. forex (IDEALPRO)
          5. CFD index
          6. leveraged ETF (US stock that is a leveraged product)
          7. european stock
          8. asian stock
          9. emerging market stock
         10. US stock (default fallback)
        """
        if is_crypto(symbol):
            return cls.CRYPTO
        if is_crypto_futures(symbol):
            return cls.CRYPTO_FUTURES
        if is_futures(symbol):
            return cls.FUTURES
        if is_forex(symbol):
            return cls.FOREX
        if is_cfd_index(symbol):
            return cls.CFD_INDEX
        if is_leveraged_etf(symbol):
            return cls.LEVERAGED_ETF
        if is_european(symbol):
            return cls.EUROPEAN_STOCK
        if is_asian(symbol):
            return cls.ASIAN_STOCK
        if is_emerging(symbol):
            return cls.EMERGING_STOCK
        return cls.US_STOCK

    # =========================================================================
    # PREDICATES (replaces `is_X(symbol)` call-sites incrementally)
    # =========================================================================

    @property
    def is_crypto_like(self) -> bool:
        """True for spot crypto or crypto futures (MET). Both follow
        24/7 schedule and crypto-specific risk defaults.
        """
        return self in (AssetClass.CRYPTO, AssetClass.CRYPTO_FUTURES)

    @property
    def is_equity_like(self) -> bool:
        """True for any stock class (US / European / Asian / Emerging /
        Leveraged ETF). Equity risk defaults apply.
        """
        return self in (
            AssetClass.US_STOCK,
            AssetClass.EUROPEAN_STOCK,
            AssetClass.ASIAN_STOCK,
            AssetClass.EMERGING_STOCK,
            AssetClass.LEVERAGED_ETF,
        )

    @property
    def is_derivative(self) -> bool:
        """True for contract-based instruments (futures, forex, CFDs)."""
        return self in (
            AssetClass.FUTURES,
            AssetClass.CRYPTO_FUTURES,
            AssetClass.FOREX,
            AssetClass.CFD_INDEX,
        )

    @property
    def is_international(self) -> bool:
        """True for non-US equity markets."""
        return self in (
            AssetClass.EUROPEAN_STOCK,
            AssetClass.ASIAN_STOCK,
            AssetClass.EMERGING_STOCK,
        )

    # =========================================================================
    # ASSET-SPECIFIC DEFAULTS (polymorphic dispatch, replaces if/elif ladders)
    # =========================================================================

    @property
    def default_max_hold_hours(self) -> int:
        """Default time-exit horizon per asset class.

        Values mirror the existing config.yaml defaults so migration is
        value-preserving: crypto 96h, equities/derivatives 720h.
        """
        if self.is_crypto_like:
            return 96
        return 720  # stocks, futures, forex, cfds

    @property
    def default_min_rr_ratio(self) -> float:
        """Default minimum R:R per asset class.

        Stocks: 1.2 (from config.yaml entry.min_risk_reward).
        Crypto: 1.1 (from config.yaml crypto.filters.min_rr_ratio).
        Everything else: 1.2.
        """
        if self.is_crypto_like:
            return 1.1
        return 1.2

    @property
    def default_min_efficiency_ratio(self) -> float:
        """Default minimum efficiency ratio (Kaufman's ER) per asset class.

        Crypto: 0.30 (higher noise ⇒ stricter trend requirement).
        Stocks: 0.20.
        """
        if self.is_crypto_like:
            return 0.30
        return 0.20

    # =========================================================================
    # STRING FORMS
    # =========================================================================

    @property
    def market_category(self) -> str:
        """Market category string used by per-market config overrides
        (``portfolio_exit_overrides.market_overrides`` key). Matches the
        strings produced by the legacy ``_classify_market`` function in
        src/core/trading_config.py.
        """
        return {
            AssetClass.CRYPTO: "crypto",
            AssetClass.CRYPTO_FUTURES: "crypto",
            AssetClass.FUTURES: "futures",
            AssetClass.FOREX: "forex",
            AssetClass.CFD_INDEX: "cfd",
            AssetClass.LEVERAGED_ETF: "leveraged",
            AssetClass.EUROPEAN_STOCK: "european",
            AssetClass.ASIAN_STOCK: "asian",
            AssetClass.EMERGING_STOCK: "emerging",
            AssetClass.US_STOCK: "us_stock",
        }[self]
