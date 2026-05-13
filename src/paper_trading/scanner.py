"""
Scanner - Market Scanning and Signal Evaluation
================================================

Handles all market scanning operations:
  - scan_for_signals: Batch-fetch data, score signals, build portfolio flags
  - Signal evaluation helpers (_evaluate_signal, _get_signal_smart, etc.)
  - ATR / efficiency ratio calculations
  - Symbol classification wrappers
  - Correlation data pre-fetching
  - Price and data fetching with caching

This module does I/O (network fetches, cache reads/writes) and is part
of the daemon layer, not src/core/.

Extracted from paper_trader_v4.py (Phase 2 of Task #14).

Created: 2026-02-07
"""

from __future__ import annotations

import logging
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import pandas as pd

from src.core import (
    TradingConfig,
    is_leveraged_etf,
)
from src.core.asset_class import AssetClass
from src.core.entry_filters import (
    FOREX_MIN_SCORE_SCALE,
    get_dynamic_rr,
)
from src.core.symbol_registry import (
    CORRELATED_PAIRS,
    get_market_group,
    get_price_in_usd,
)
from src.ib_live.constants import IB_EXCLUDE_SYMBOLS
from src.indicators.core import atr_scalar, efficiency_ratio_from_df
from src.paper_trading.constants import (
    BATCH_TIMEOUT,
    CORRELATION_CACHE_TTL,
    MIN_CORRELATION_COMBINED,
    MIN_CORRELATION_DATA_POINTS,
    MIN_TREND_BARS,
    PRICE_CACHE_TTL,
)
from src.signals.unified_scorer import UnifiedSignalScorer
from src.signals.validation import is_valid_signal, validate_signal
from src.utils.timeframe import get_timeframe as _get_timeframe_shared
from src.utils.validation import OHLCVValidator

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.market_data.hybrid_fetcher import HybridFetcher
    from src.paper_trading.portfolio import Portfolio
    from src.paper_trading.state_manager import StateManager
    from src.utils.price_fetcher import PriceFetcher

logger = logging.getLogger(__name__)

# Per-market scorer cache: market group -> UnifiedSignalScorer instance
_scorer_cache: dict[str, UnifiedSignalScorer] = {}
_scorer_cache_lock = threading.Lock()


def _get_scorer_for_symbol(
    symbol: str, config: TradingConfig, fallback: UnifiedSignalScorer
) -> UnifiedSignalScorer:
    """Get or create a scorer with per-market indicator params.

    Caches one scorer per market group (e.g. crypto, us_stock, european)
    so that all symbols in the same market share the same instance.

    Args:
        symbol: Trading symbol to classify.
        config: TradingConfig with per-market indicator overrides.
        fallback: Default scorer to use when no per-market params exist.

    Returns:
        A UnifiedSignalScorer configured for the symbol's market group.
    """
    market = get_market_group(symbol)
    with _scorer_cache_lock:
        if market not in _scorer_cache:
            if market == "cfd":
                from src.signals.cfd_scorer import CfdIndexScorer

                _scorer_cache[market] = CfdIndexScorer()
            elif market == "forex":
                from src.signals.forex_scorer import ForexScorer

                _scorer_cache[market] = ForexScorer()
            else:
                try:
                    indicator_params = config.get_indicator_params(market)
                except (AttributeError, TypeError):
                    indicator_params = {}
                if indicator_params:
                    _scorer_cache[market] = UnifiedSignalScorer.from_params(indicator_params)
                else:
                    _scorer_cache[market] = fallback
        return _scorer_cache[market]


def _build_signal_dict_from_obj(symbol: str, signal_obj: Any) -> dict[str, Any]:
    """Build the signal dict that flows from scanner → entry pipeline.

    Records ``signal_price`` as an immutable snapshot of the bar close that
    triggered the signal. Downstream callers may mutate ``entry_price`` (FX
    conversion, stop-floor adjustments) but ``signal_price`` is preserved so
    ``/slippage`` can measure scan-to-entry drift.

    Args:
        symbol: Trading symbol the signal is for.
        signal_obj: The ``Signal`` instance produced by the scorer
            (must expose ``score``, ``direction``, ``entry_quality``,
            ``price``, ``stop_loss``, ``target``, ``risk_reward``).

    Returns:
        Signal dict with the standard keys plus ``signal_price`` snapshot.
    """
    return {
        "symbol": symbol,
        "score": signal_obj.score,
        "direction": signal_obj.direction,
        "entry_quality": signal_obj.entry_quality,
        "entry_price": signal_obj.price,
        "signal_price": signal_obj.price,  # Bar-close snapshot, immutable
        "stop_loss": signal_obj.stop_loss,
        "target": signal_obj.target,
        "risk_reward": signal_obj.risk_reward,
    }


class Scanner:
    """Handles market scanning, signal evaluation, and data fetching.

    Encapsulates all the I/O-heavy scanning logic: batch data fetching,
    signal scoring, correlation pre-fetching, and portfolio flag generation.

    Args:
        config: Trading configuration.
        strategy: Signal scoring strategy.
        data_fetcher: HybridFetcher for market data.
        price_fetcher: PriceFetcher for price lookups.
        calendar: Trading calendar for market hours.
        sector_regime: Sector regime detector.
        validated_symbols: Dict of symbol -> timeframe.
        portfolios: Dict of portfolio_key -> Portfolio.
        state_manager: StateManager for signal/decision persistence.
        logger_instance: Logger to use.
    """

    def __init__(
        self,
        config: TradingConfig,
        strategy: UnifiedSignalScorer,
        data_fetcher: HybridFetcher,
        price_fetcher: PriceFetcher,
        calendar: Any,
        sector_regime: Any,
        validated_symbols: dict[str, str],
        portfolios: dict[str, Portfolio],
        state_manager: StateManager,
        logger_instance: logging.Logger | None = None,
    ):
        self.config = config
        self.strategy = strategy
        self._data_fetcher = data_fetcher
        self._price_fetcher = price_fetcher
        self.calendar = calendar
        self.sector_regime = sector_regime
        self.validated_symbols = validated_symbols
        self.portfolios = portfolios
        self.state_manager = state_manager
        self._logger = logger_instance or logger

        # Portfolio halt state (set by caller before scan)
        # Keys: portfolio name → reason string (e.g. "Portfolio heat: 6.1%")
        # Used by _build_portfolio_flags() to show '#' flag
        self.halted_portfolios: dict[str, str] = {}

        # Thread-safe price cache
        self._MAX_STALE_CACHE_SECONDS = 600  # 10 min max for fallback
        self._price_cache: dict[str, tuple[float, float]] = {}
        self._price_cache_lock = threading.RLock()

        # Thread-safe signal cache
        self._signal_cache: dict[str, dict[str, Any]] = {}
        self._signal_cache_lock = threading.RLock()

        # Thread-safe correlation cache
        self._correlation_cache: dict[str, tuple[pd.DataFrame, float]] = {}
        self._correlation_cache_lock = threading.Lock()
        self._CORRELATION_CACHE_TTL = CORRELATION_CACHE_TTL

        # Persistent ThreadPoolExecutor to avoid thread churn
        self._scan_executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="scan")

        # OHLCV data validator (catches bad data before scoring)
        self._ohlcv_validator = OHLCVValidator()

    def shutdown(self) -> None:
        """Shutdown the persistent scan executor."""
        self._scan_executor.shutdown(wait=False)
        self._logger.debug("Scan executor shutdown")

    # =========================================================================
    # PRICE AND DATA FETCHING
    # =========================================================================

    def get_current_price(self, symbol: str) -> float | None:
        """Get current price with caching (thread-safe)."""
        now = time.time()

        with self._price_cache_lock:
            if symbol in self._price_cache:
                cached_price, cached_time = self._price_cache[symbol]
                if now - cached_time < PRICE_CACHE_TTL:
                    return cached_price

        # Network fetch outside lock
        try:
            price = self._price_fetcher.get_price(symbol)
            if price and price > 0:
                with self._price_cache_lock:
                    self._price_cache[symbol] = (price, now)
                return price
        except Exception as e:
            self._logger.warning(f"Price fetch failed for {symbol}: {e}")

        # Return cached price if available, but only within max staleness window
        with self._price_cache_lock:
            if symbol in self._price_cache:
                cached_price, cached_time = self._price_cache[symbol]
                if now - cached_time < self._MAX_STALE_CACHE_SECONDS:
                    return cached_price
                self._logger.debug(
                    "Stale cache for %s (%d min old) - discarding",
                    symbol,
                    (now - cached_time) / 60,
                )

        return None

    def fetch_data(
        self, symbol: str, period: str = "60d", interval: str = "1h"
    ) -> pd.DataFrame | None:
        """Fetch OHLCV data for a symbol."""
        try:
            df = self._data_fetcher.fetch(symbol, period=period, interval=interval)
            if df is not None and len(df) > 0:
                return df
        except Exception as e:
            self._logger.warning(f"Data fetch failed for {symbol}: {e}")
        return None

    def get_cached_price_data(
        self, symbol: str, period: str = "30d", interval: str = "1d"
    ) -> pd.DataFrame | None:
        """Fetch price data with correlation cache TTL."""
        cache_key = f"{symbol}_{period}_{interval}"
        now = time.time()

        with self._correlation_cache_lock:
            if cache_key in self._correlation_cache:
                cached_df, cached_time = self._correlation_cache[cache_key]
                if now - cached_time < self._CORRELATION_CACHE_TTL:
                    return cached_df.copy()

        try:
            df = self.fetch_data(symbol, period=period, interval=interval)
            if df is not None and not df.empty:
                with self._correlation_cache_lock:
                    self._correlation_cache[cache_key] = (df, now)
                    self._logger.debug(f"CORR_CACHE STORED: {cache_key} ({len(df)} rows)")
            return df
        except Exception as e:
            self._logger.debug(f"Price data fetch error for {symbol}: {e}")
            return None

    # =========================================================================
    # SIGNAL EVALUATION
    # =========================================================================

    def evaluate_signal(self, symbol: str, df: pd.DataFrame | None = None) -> dict[str, Any] | None:
        """Evaluate trading signal for a symbol."""
        try:
            if df is None:
                timeframe = self.get_timeframe(symbol)
                df = self.fetch_data(symbol, period="60d", interval=timeframe)
                if df is None:
                    return None

            scorer = _get_scorer_for_symbol(symbol, self.config, self.strategy)
            signal_obj = scorer.generate_signal(df, symbol)
            if signal_obj is None:
                return None

            signal = _build_signal_dict_from_obj(symbol, signal_obj)
            er = self.calculate_efficiency_ratio(df)
            signal["efficiency_ratio"] = er
            atr = self.calculate_atr(df)
            signal["atr"] = atr
            return signal
        except Exception as e:
            self._logger.warning(f"Signal evaluation failed for {symbol}: {e}")
        return None

    def get_signal_smart(self, symbol: str) -> dict[str, Any] | None:
        """Get signal with smart caching (thread-safe)."""
        cache_key = symbol
        now = time.time()

        with self._signal_cache_lock:
            if cache_key in self._signal_cache:
                cached = self._signal_cache[cache_key]
                cache_time = cached.get("_cache_time", 0)
                if now - cache_time < PRICE_CACHE_TTL * 2:
                    if is_valid_signal(cached, log_rejections=False):
                        return cached
                    self._logger.warning(
                        f"[CACHE_INVALID] {symbol} - Cached signal failed validation, regenerating"
                    )
                    del self._signal_cache[cache_key]

        signal = self.evaluate_signal(symbol)
        if signal:
            if validate_signal(signal, symbol=symbol, strict=True, log_rejections=True):
                signal["_cache_time"] = now
                with self._signal_cache_lock:
                    self._signal_cache[cache_key] = signal
            else:
                self._logger.warning(
                    f"[SIGNAL_REJECT] {symbol} - Fresh signal failed validation, not caching"
                )
                return None

        return signal

    def generate_fresh_signal(self, symbol: str) -> dict[str, Any] | None:
        """Generate a fresh signal (bypass cache)."""
        return self.evaluate_signal(symbol)

    # =========================================================================
    # CALCULATIONS
    # =========================================================================

    @staticmethod
    def calculate_atr(df: pd.DataFrame, period: int = 14) -> float:
        """Calculate Average True Range using Wilder smoothing."""
        return atr_scalar(df, period)

    @staticmethod
    def calculate_efficiency_ratio(df: pd.DataFrame, period: int = 10) -> float:
        """Calculate Perry Kaufman Efficiency Ratio."""
        return efficiency_ratio_from_df(df, period)

    # =========================================================================
    # SYMBOL CLASSIFICATION
    # =========================================================================

    def get_timeframe(self, symbol: str) -> str:
        """Get appropriate timeframe for a symbol from validated_symbols dict."""
        return _get_timeframe_shared(symbol, self.validated_symbols)

    @staticmethod
    def _is_international(symbol: str) -> bool:
        """Check if symbol is an international (non-US) stock."""
        return AssetClass.for_symbol(symbol).is_international

    def sort_symbols_by_priority(self, symbols: list[str]) -> list[str]:
        """Sort symbols by market priority: international > leveraged > crypto > US."""
        leveraged_etfs = self.config.leveraged_etfs

        def priority(s: str) -> int:
            if self._is_international(s):
                return 0
            if is_leveraged_etf(s, leveraged_etfs):
                return 1
            if AssetClass.for_symbol(s) == AssetClass.CRYPTO:
                return 2
            return 3

        return sorted(symbols, key=priority)

    # =========================================================================
    # CORRELATION CHECKS
    # =========================================================================

    def check_correlation(
        self,
        symbol: str,
        portfolio: Portfolio,
        additional_symbols: list[str] | None = None,
    ) -> tuple[bool, str]:
        """Check if new position would be too correlated with existing positions.

        Args:
            symbol: Candidate symbol to check.
            portfolio: Portfolio with existing positions.
            additional_symbols: Extra symbols accepted this scan cycle (not yet
                in portfolio.positions) to check against. Prevents correlated
                pairs (e.g. BTC + ETH) from both entering in the same cycle.
        """
        symbols_to_check = list(portfolio.positions.keys())
        if additional_symbols:
            symbols_to_check.extend(additional_symbols)

        if not symbols_to_check:
            return True, "No existing positions"

        # Hardcoded correlation pairs — always blocked
        correlated_peers = CORRELATED_PAIRS.get(symbol, set())
        for peer in correlated_peers:
            if peer in symbols_to_check:
                return False, f"Hardcoded correlation: {symbol} ↔ {peer}"

        try:
            threshold = (
                self.config.crypto.correlation_threshold
                if AssetClass.for_symbol(symbol).is_crypto_like
                else self.config.risk.correlation_threshold_stock
            )

            new_data = self.get_cached_price_data(symbol)
            if new_data is None or len(new_data) < MIN_CORRELATION_DATA_POINTS:
                return True, "Not enough data for correlation check"

            for existing_symbol in symbols_to_check:
                try:
                    existing_data = self.get_cached_price_data(existing_symbol)
                    if existing_data is None or len(existing_data) < MIN_CORRELATION_DATA_POINTS:
                        continue

                    combined = pd.DataFrame(
                        {"new": new_data["close"], "existing": existing_data["close"]}
                    ).dropna()

                    if len(combined) < MIN_CORRELATION_COMBINED:
                        continue

                    corr = combined["new"].corr(combined["existing"])  # pyright: ignore[reportArgumentType]
                    # Bug Monkey M8: NaN correlation (zero-variance) must not pass
                    if isinstance(corr, float) and math.isnan(corr):
                        continue
                    if abs(corr) >= threshold:
                        return (
                            False,
                            f"High correlation with {existing_symbol} ({corr:.2f})",
                        )

                except Exception as e:
                    self._logger.debug(
                        f"Correlation pair error ({symbol} vs {existing_symbol}): {e}"
                    )
                    continue

            return True, "OK"

        except Exception as e:
            self._logger.debug(f"Correlation check error for {symbol}: {e}")
            return False, "Correlation check error (fail-close)"

    def check_correlation_cached_only(
        self, symbol: str, portfolio: Portfolio
    ) -> tuple[bool | None, str]:
        """Check correlation using ONLY cached data (no I/O).

        Returns:
            (True, "OK") - No correlation conflict
            (False, "reason") - Correlation conflict detected
            (None, "") - Cannot determine (no cached data)
        """
        if not portfolio.positions:
            return True, "No existing positions"

        try:
            threshold = (
                self.config.crypto.correlation_threshold
                if AssetClass.for_symbol(symbol) == AssetClass.CRYPTO
                else self.config.risk.correlation_threshold_stock
            )

            cache_key = f"{symbol}_30d_1d"
            with self._correlation_cache_lock:
                if cache_key not in self._correlation_cache:
                    return None, ""
                new_data, _ = self._correlation_cache[cache_key]

            if new_data is None or len(new_data) < MIN_CORRELATION_DATA_POINTS:
                return None, ""

            for existing_symbol in portfolio.positions:
                pos_cache_key = f"{existing_symbol}_30d_1d"
                with self._correlation_cache_lock:
                    if pos_cache_key not in self._correlation_cache:
                        continue
                    existing_data, _ = self._correlation_cache[pos_cache_key]

                if existing_data is None or len(existing_data) < MIN_CORRELATION_DATA_POINTS:
                    continue

                try:
                    combined = pd.DataFrame(
                        {"new": new_data["close"], "existing": existing_data["close"]}
                    ).dropna()
                    if len(combined) < MIN_CORRELATION_COMBINED:
                        continue
                    corr = combined["new"].corr(combined["existing"])  # pyright: ignore[reportArgumentType]
                    if isinstance(corr, float) and math.isnan(corr):  # Bug Monkey M8
                        continue
                    if abs(corr) >= threshold:
                        return False, f"Correlation with {existing_symbol} ({corr:.2f})"
                except Exception as e:
                    self._logger.debug(f"Correlation calc error for {existing_symbol}: {e}")
                    continue

            return True, "OK"

        except Exception as e:
            self._logger.debug(f"Correlation batch check error: {e}", exc_info=True)
            return False, "Correlation check error (fail-close)"

    # =========================================================================
    # MAIN SCAN
    # =========================================================================

    def scan_for_signals(
        self,
        current_regime: str,
        crypto_regime: str,
        current_vix: float,
        scan_count: int,
        get_vix_adjustment: Callable[[], float],
    ) -> list[dict[str, Any]]:
        """Scan all symbols for trading signals using batch fetching.

        Args:
            current_regime: Current market regime (BULL/BEAR/SIDEWAYS).
            crypto_regime: Current crypto regime.
            current_vix: Current VIX level.
            scan_count: Current scan count for logging.
            get_vix_adjustment: Callable that returns VIX position multiplier.

        Returns:
            List of signal dicts sorted by absolute score.
        """
        symbols = list(self.validated_symbols.keys())

        # IB parity: exclude symbols that IB Live can't trade
        symbols = [s for s in symbols if s not in IB_EXCLUDE_SYMBOLS]

        # Skip crypto entirely when max_crypto=0 (EU IB: no spot crypto)
        if self.config.positions.max_crypto <= 0:
            symbols = [s for s in symbols if AssetClass.for_symbol(s) != AssetClass.CRYPTO]

        # Skip forex entirely when max_forex=0 (IDEALPRO $25K minimum too high)
        if self.config.positions.max_forex <= 0:
            symbols = [s for s in symbols if AssetClass.for_symbol(s) != AssetClass.FOREX]

        if not symbols:
            self._logger.warning("No symbols in validated_symbols")
            return []

        signals = []
        errors = 0

        # Group symbols by timeframe
        by_timeframe: dict[str, list[str]] = {}
        for symbol in symbols:
            tf = self.get_timeframe(symbol)
            by_timeframe.setdefault(tf, []).append(symbol)

        # BATCH FETCH: Launch all timeframe fetches in parallel
        fetch_tasks = {}
        actually_scanned = 0

        with ThreadPoolExecutor(max_workers=4) as executor:
            for timeframe, tf_symbols in by_timeframe.items():
                sorted_symbols = self.sort_symbols_by_priority(tf_symbols)

                # Filter by market hours
                symbols_to_fetch = []
                for symbol in sorted_symbols:
                    # Crypto 24/7, CME/Forex/CFDs ~23h/day — skip stock hours check.
                    # Equities (US/international/leveraged) respect market hours.
                    if AssetClass.for_symbol(
                        symbol
                    ).is_equity_like and not self.calendar.is_market_open(symbol):
                        continue
                    symbols_to_fetch.append(symbol)

                if not symbols_to_fetch:
                    continue
                actually_scanned += len(symbols_to_fetch)

                period = "60d" if timeframe in ["4h", "1h"] else "5d"

                self._logger.info(f"Batch fetching {len(symbols_to_fetch)} symbols ({timeframe})")
                future = executor.submit(
                    self._data_fetcher.fetch_batch,
                    symbols_to_fetch,
                    interval=timeframe,
                    period=period,
                )
                fetch_tasks[timeframe] = (future, symbols_to_fetch, period)

            # Process results
            for timeframe, (future, symbols_to_fetch, _period) in fetch_tasks.items():
                try:
                    batch_data = future.result(timeout=BATCH_TIMEOUT)
                    successful = sum(1 for v in batch_data.values() if v is not None)
                    self._logger.info(
                        f"Batch complete ({timeframe}): {successful}/{len(symbols_to_fetch)} OK"
                    )
                except Exception as e:
                    self._logger.error(
                        "Batch fetch FAILED for %s: %s: %s",
                        timeframe,
                        type(e).__name__,
                        str(e) or "(no message)",
                    )
                    batch_data = dict.fromkeys(symbols_to_fetch)

                for symbol in symbols_to_fetch:
                    try:
                        df = batch_data.get(symbol)
                        if df is None or len(df) < MIN_TREND_BARS:
                            continue

                        # Validate OHLCV data quality before scoring
                        validation = self._ohlcv_validator.validate(df, symbol)
                        if not validation.is_valid:
                            self._logger.warning("[OHLCV_REJECT] %s: %s", symbol, validation.errors)
                            continue

                        scorer = _get_scorer_for_symbol(symbol, self.config, self.strategy)
                        signal_obj = scorer.generate_signal(df, symbol)
                        if signal_obj is None or signal_obj.score == 0:
                            continue

                        signal = _build_signal_dict_from_obj(symbol, signal_obj)

                        er = self.calculate_efficiency_ratio(df)
                        signal["efficiency_ratio"] = er
                        atr = self.calculate_atr(df)
                        signal["atr"] = atr

                        if not validate_signal(
                            signal, symbol=symbol, strict=True, log_rejections=True
                        ):
                            self._logger.warning(
                                f"[SCAN_REJECT] {symbol} - Signal failed validation, skipping"
                            )
                            continue

                        signal["_cache_time"] = time.time()
                        with self._signal_cache_lock:
                            self._signal_cache[symbol] = signal

                        price = self.get_current_price(symbol)
                        if price:
                            signal["price"] = price
                            # The scorer computed stop_loss/target relative to
                            # the bar close (signal["entry_price"]). When the
                            # live tick has drifted past the original setup —
                            # a long below its own stop, or a short above its
                            # own stop — the geometry breaks and entering at
                            # the live tick would be a guaranteed-loss trade.
                            # Drop the signal here so it never reaches the
                            # entry pipeline or the DB validator (which would
                            # log a STORE_REJECT every scan otherwise).
                            stop_loss = float(signal["stop_loss"])
                            target = float(signal["target"])
                            geom_score = float(signal.get("score", 0))
                            broken_long = geom_score > 0 and (stop_loss >= price or target <= price)
                            broken_short = geom_score < 0 and (
                                stop_loss <= price or target >= price
                            )
                            if broken_long or broken_short:
                                side = "long" if geom_score > 0 else "short"
                                self._logger.debug(
                                    "[STALE_GEOM] %s %s but stop=%.2f / price=%.2f / target=%.2f — bar close drifted, dropping",
                                    symbol,
                                    side,
                                    stop_loss,
                                    price,
                                    target,
                                )
                                continue

                        # Calculate shares (max_position_pct is stored as 20.0 = 20%)
                        # Futures/forex/CFDs use margin-based sizing in entry_pipeline,
                        # so scanner provides placeholder shares=1 to pass the early check.
                        asset_class = AssetClass.for_symbol(symbol)
                        if asset_class.is_derivative:
                            # Margin instruments: entry_pipeline recalculates proper size
                            signal["shares"] = 1
                        else:
                            equity = min(p.get_equity() for p in self.portfolios.values())
                            max_position_pct = self.config.positions.max_position_pct
                            vix_adjustment = get_vix_adjustment()
                            max_position = equity * (max_position_pct / 100) * vix_adjustment
                            signal_price = price or signal_obj.price
                            if signal_price > 0:
                                price_usd = get_price_in_usd(signal_price, symbol)
                                shares = max_position / price_usd
                                is_crypto_sym = asset_class is AssetClass.CRYPTO
                                if not is_crypto_sym:
                                    shares = int(shares)
                                # TSE (.T) requires 100-share board lots (IB Error 388)
                                if symbol.endswith(".T") and shares > 0:
                                    shares = max(100, (shares // 100) * 100)
                                    if shares * price_usd > max_position:
                                        shares = 0  # One board lot exceeds max position
                                # F005: HKEX (.HK) requires 1000-share board lots (IB Error 10318/388)
                                elif symbol.endswith(".HK") and shares > 0:
                                    shares = max(1000, (shares // 1000) * 1000)
                                    if shares * price_usd > max_position:
                                        shares = 0  # One board lot exceeds max position
                                signal["shares"] = (
                                    shares if shares >= (0.01 if is_crypto_sym else 1) else 0
                                )
                            else:
                                signal["shares"] = 0

                            # Drop unsizeable signals at the scanner. shares=0
                            # means either a single share / board lot exceeds
                            # max_position, or signal_price is 0. Letting it
                            # propagate triggers a per-symbol "Invalid
                            # shares/price for X: shares=0" warning on every
                            # scan in entry_pipeline (Bug #193 — TSE stocks
                            # accounted for ~700 such warnings/day before
                            # this guard).
                            if signal["shares"] == 0:
                                self._logger.debug(
                                    "[UNSIZEABLE] %s: shares=0 (max_position=$%.0f, signal_price=%s), dropping",
                                    symbol,
                                    max_position,
                                    f"${signal_price:.2f}" if signal_price > 0 else "0",
                                )
                                continue

                        signal["_df"] = df
                        signals.append(signal)
                    except Exception as e:
                        self._logger.debug(f"Scan error for {symbol}: {e}")
                        errors += 1

        # Sort by absolute score
        signals.sort(key=lambda s: abs(s.get("score", 0)), reverse=True)

        # Pre-fetch correlation data
        symbols_to_prefetch: set[str] = set()
        for portfolio in self.portfolios.values():
            symbols_to_prefetch.update(portfolio.positions.keys())

        for sig in signals:
            sym = str(sig.get("symbol", ""))
            sig_class = AssetClass.for_symbol(sym)
            is_crypto_sym = sig_class is AssetClass.CRYPTO
            direction = sig.get("direction", "")
            quality = sig.get("entry_quality", "POOR")
            _raw_score = sig.get("score", 0)
            score: float = abs(float(_raw_score))
            _raw_rr = sig.get("risk_reward", 0)
            rr: float = float(_raw_rr)

            if is_crypto_sym:
                regime_ok = True
            else:
                is_long = direction in ["LONG", "STRONG_LONG"]
                regime = current_regime
                if direction == "NEUTRAL":
                    regime_ok = False
                elif is_long:
                    regime_ok = regime in ["BULL", "SIDEWAYS"]
                else:
                    regime_ok = regime in ["BEAR", "SIDEWAYS"]

            _prefetch_min = 20 if sig_class is AssetClass.FOREX else 40
            if (
                regime_ok
                and quality in ("EXCELLENT", "GOOD")
                and score >= _prefetch_min
                and rr >= 1.1
            ):
                symbols_to_prefetch.add(str(sym))

        symbols_to_prefetch.discard("")

        if symbols_to_prefetch:
            self._logger.info(
                f"Pre-fetching correlation data for {len(symbols_to_prefetch)} symbols (parallel)"
            )
            fetch_start = time.time()
            futures = []
            for sym in symbols_to_prefetch:
                future = self._scan_executor.submit(self.get_cached_price_data, sym)  # type: ignore[arg-type]
                futures.append((sym, future))
            for _sym, future in futures:
                try:
                    future.result(timeout=10)
                except Exception as e:
                    self._logger.debug(f"Correlation pre-fetch failed for {_sym}: {e}")
            self._logger.info(
                f"Correlation pre-fetch completed in {time.time() - fetch_start:.1f}s"
            )

        # Build portfolio entry flags
        self._build_portfolio_flags(signals, current_regime, crypto_regime, current_vix)

        self._logger.info(
            f"Scan complete: {len(signals)} signals from {len(symbols)} symbols ({errors} errors)"
        )

        # Save signals
        self.state_manager.save_signals(
            signals=signals,
            scan_count=scan_count,
            current_regime=current_regime,
            crypto_regime=crypto_regime,
            current_vix=current_vix,
            total_scanned=actually_scanned,
        )

        return signals

    def _build_portfolio_flags(
        self,
        signals: list[dict[str, Any]],
        current_regime: str,
        crypto_regime: str,
        current_vix: float,
    ) -> None:
        """Build portfolio entry flags for each signal (V3 parity)."""
        for sig in signals:
            sym = sig.get("symbol", "")
            df = sig.pop("_df", None)
            asset_class = AssetClass.for_symbol(sym)
            is_crypto_sym = asset_class == AssetClass.CRYPTO
            direction = sig.get("direction", "")
            is_long = direction in ["LONG", "STRONG_LONG"]

            # Regime check — futures, forex, CFDs skip SPY regime (they ARE the market)
            is_futures_sym = asset_class == AssetClass.FUTURES  # excludes CRYPTO_FUTURES
            is_forex_sym = asset_class == AssetClass.FOREX
            is_cfd_sym = asset_class == AssetClass.CFD_INDEX
            regime = crypto_regime if is_crypto_sym else current_regime
            if direction == "NEUTRAL":
                regime_ok = False
            elif asset_class.is_crypto_like or is_futures_sym or is_forex_sym or is_cfd_sym:
                regime_ok = True  # Crypto/futures/forex/CFDs: always pass regime
            elif is_long:
                regime_ok = regime in ["BULL", "SIDEWAYS"]
            else:
                regime_ok = regime in ["BEAR", "SIDEWAYS"]

            # Sector regime check — skip for crypto only (matches entry_pipeline)
            sector_regime_ok = True
            if direction != "NEUTRAL" and self.sector_regime is not None and not is_crypto_sym:
                try:
                    can_trade, _, _ = self.sector_regime.should_trade_with_sector(
                        sym, "long" if is_long else "short"
                    )
                    sector_regime_ok = can_trade
                except Exception as e:
                    self._logger.debug(f"Sector regime check error for {sym}: {e}")
                    sector_regime_ok = False

            # Momentum and volume (UI flags only — not used in entry logic)
            momentum_ok = False
            momentum_bars_count = 0
            volume_mult = None
            if df is not None and len(df) >= 5:
                try:
                    close_col = "close" if "close" in df.columns else "Close"
                    closes = df[close_col].values
                    # Count consecutive bars moving in signal direction,
                    # working backwards from the second-to-last bar (index -2)
                    # to avoid the current incomplete bar (-1). Breaks on
                    # first reversal to measure unbroken momentum streak.
                    for i in range(2, min(12, len(closes))):
                        if is_long:
                            if closes[-i] > closes[-i - 1]:
                                momentum_bars_count += 1
                            else:
                                break
                        elif closes[-i] < closes[-i - 1]:
                            momentum_bars_count += 1
                        else:
                            break
                    momentum_ok = momentum_bars_count >= 2

                    vol_col = "volume" if "volume" in df.columns else "Volume"
                    if vol_col in df.columns:
                        vol = df[vol_col].values
                        valid_vol = vol[-21:-1] if len(vol) >= 21 else vol[:-1]
                        valid_vol = valid_vol[valid_vol > 0]
                        if len(valid_vol) >= 5:
                            avg_vol = valid_vol.mean()
                            last_vol = vol[-1]
                            if avg_vol > 0 and last_vol > 0:
                                volume_mult = last_vol / avg_vol
                except Exception as e:
                    self._logger.debug(f"Momentum/volume calc error for {sym}: {e}")

            sig["regime_ok"] = regime_ok
            sig["sector_regime_ok"] = sector_regime_ok
            sig["momentum_ok"] = momentum_ok
            sig["momentum_bars_count"] = momentum_bars_count
            sig["volume_mult"] = volume_mult

            # Check each portfolio
            flags = []
            con_ok = hybrid_ok = smart_ok = carver_ok = max_ok = False
            flag_letters = {
                "conservative": "c",
                "hybrid": "h",
                "smart": "s",
                "carver": "k",
                "max": "m",
            }

            score = sig.get("score", 0)
            quality = sig.get("entry_quality", "POOR")
            rr = sig.get("risk_reward", 0)

            # Pre-compute per-portfolio signal criteria (UI flags only).
            # These approximate core can_enter_*() checks for the /signals
            # Telegram display.  The AUTHORITATIVE entry gate is in
            # entry_pipeline → core entry_filters; these flags may diverge
            # slightly (e.g. no cash/correlation/cooldown checks here).
            _portfolio_criteria: dict[str, bool] = {}
            _base_ok = regime_ok and sector_regime_ok and quality in ("EXCELLENT", "GOOD")
            _is_fx = is_forex_sym
            for _pn in self.portfolios:
                if not _base_ok:
                    _portfolio_criteria[_pn] = False
                    continue
                if _pn == "max":
                    max_cfg = self.config.max_portfolio
                    entry_cfg = max_cfg.entry_crypto if is_crypto_sym else max_cfg.entry_stock
                    if entry_cfg is None:
                        _portfolio_criteria[_pn] = False
                        continue
                    _ms = (
                        int(entry_cfg.min_score * FOREX_MIN_SCORE_SCALE)
                        if _is_fx
                        else entry_cfg.min_score
                    )
                    if abs(score) < _ms:
                        _portfolio_criteria[_pn] = False
                        continue
                    vix = current_vix or 20.0
                    _min_rr = get_dynamic_rr(
                        entry_cfg, vix, self.config.vix.rr_high, self.config.vix.rr_low
                    )
                    if rr > 0 and rr < _min_rr:
                        _portfolio_criteria[_pn] = False
                        continue
                else:
                    thresholds = self.config.get_entry_thresholds(_pn)
                    _ms = (
                        int(thresholds.min_score * FOREX_MIN_SCORE_SCALE)
                        if _is_fx
                        else thresholds.min_score
                    )
                    if abs(score) < _ms:
                        _portfolio_criteria[_pn] = False
                        continue
                    if rr > 0 and rr < self.config.risk.min_risk_reward:
                        _portfolio_criteria[_pn] = False
                        continue
                _portfolio_criteria[_pn] = True

            # Timestamps and thresholds for halt/cooling flags
            now = datetime.now(tz=UTC)
            vix_halt_level = 35.0
            try:
                vix_halt_level = self.config.circuit_breakers.vix_halt_level  # type: ignore[attr-defined]
            except (AttributeError, TypeError):
                pass
            vix_halted = current_vix > vix_halt_level

            def get_flag_symbol(can: bool, reason: str, signal_ok: bool) -> str:
                r"""Determine flag symbol for non-holding positions.

                Flag meanings:
                  lowercase (c/h/s/k/m) = currently holding (set before this)
                  '#' = risk halt (circuit breaker, VIX halt)
                  '~' = temporal pause (cooling, EOD near close)
                  '-' = signal too weak / no entry criteria met
                  '.' = passes scan checks (entry pipeline will attempt)
                  '!' = correlation block
                  '*' = max positions reached
                  '\u20ac' = insufficient cash
                """
                if not signal_ok:
                    return "-"
                reason_lower = reason.lower()
                if "correlation" in reason_lower:
                    return "!"
                if reason.startswith("Max ") and "position" in reason_lower:
                    return "*"
                if "insufficient cash" in reason_lower:
                    return "\u20ac"
                if can:
                    return "."
                return "-"

            for pname, portfolio in self.portfolios.items():
                letter = flag_letters.get(pname, "-")

                if sym in portfolio.positions:
                    flags.append(letter)  # lowercase = holding
                    if pname == "conservative":
                        con_ok = True
                    elif pname == "hybrid":
                        hybrid_ok = True
                    elif pname == "smart":
                        smart_ok = True
                    elif pname == "carver":
                        carver_ok = True
                    elif pname == "max":
                        max_ok = True
                else:
                    # Check infrastructure halts FIRST (before basic checks)
                    # '#' = risk halt (circuit breaker or VIX halt)
                    if pname in self.halted_portfolios:
                        flags.append("#")
                        continue
                    if vix_halted:
                        flags.append("#")
                        continue

                    # '~' = temporal pause (cooling or EOD near close)
                    if portfolio.cooling_until and now < portfolio.cooling_until:
                        flags.append("~")
                        continue
                    if not is_crypto_sym and self.calendar:
                        try:
                            eod_close, _ = self.calendar.should_close_for_eod(sym)
                            if eod_close:
                                flags.append("~")
                                continue
                        except Exception:
                            self._logger.debug("EOD check error for %s", sym, exc_info=True)

                    can = False
                    reason = ""
                    snapshot = portfolio.to_snapshot(self.config)
                    limits = self.config.positions

                    if not _portfolio_criteria.get(pname, False):
                        reason = "Signal criteria not met"
                    elif portfolio.positions:
                        corr_ok, corr_reason = self.check_correlation(sym, portfolio)
                        if not corr_ok:
                            reason = f"Correlation: {corr_reason}"

                    if not reason:
                        if snapshot.num_positions >= limits.max_total:
                            reason = "Max positions reached"
                        elif (
                            asset_class == AssetClass.CRYPTO
                            and snapshot.num_crypto >= limits.max_crypto
                        ):
                            reason = "Max crypto positions"
                        elif (
                            asset_class == AssetClass.CRYPTO_FUTURES
                            and snapshot.num_futures >= limits.max_futures
                        ):
                            reason = "Max futures positions"
                        elif (
                            asset_class == AssetClass.CFD_INDEX
                            and snapshot.num_cfds >= limits.max_cfds
                        ):
                            reason = "Max CFD positions"

                    if not reason and portfolio.cash < 100:
                        reason = "Insufficient cash"

                    if not reason:
                        can = True
                        reason = "OK"

                    if pname == "conservative":
                        con_ok = can
                    elif pname == "hybrid":
                        hybrid_ok = can
                    elif pname == "smart":
                        smart_ok = can
                    elif pname == "carver":
                        carver_ok = can
                    elif pname == "max":
                        max_ok = can

                    flags.append(
                        get_flag_symbol(
                            can,
                            reason,
                            _portfolio_criteria.get(pname, False),
                        )
                    )

            sig["con_ok"] = con_ok
            sig["hybrid_ok"] = hybrid_ok
            sig["smart_ok"] = smart_ok
            sig["carver_ok"] = carver_ok
            sig["max_ok"] = max_ok
            sig["portfolio_flags"] = "".join(flags)
