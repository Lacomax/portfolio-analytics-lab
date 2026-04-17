"""IB Live V4 helper functions — extracted from IBLiveTraderV4 methods.

Standalone utility functions for:
- Watchlist loading and contract prequalification
- ATR / Efficiency Ratio calculation wrappers
- IB contract caching and current price lookup
- Equity recalculation (margin-aware, bug prevention #31)
- IB ↔ Yahoo symbol mapping

All functions are pure or side-effect-minimal (logging only).
I/O happens through injected dependencies (connector, price_fetcher, etc.).

Usage:
    from src.ib_live.helpers import (
        load_validated_symbols_for_ib,
        prequalify_contracts,
        whatif_check,
        get_timeframe,
        calculate_atr,
        calculate_efficiency_ratio,
        get_contract,
        get_current_price,
        recalculate_equity,
        ib_symbol_to_yahoo,
    )
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from src.core.symbol_registry import get_price_in_usd, parse_symbol
from src.ibkr.symbol_router import create_ib_contract
from src.ibkr.tick_sizing import cache_ib_tick_table
from src.indicators.core import atr_scalar, efficiency_ratio_from_df
from src.utils.timeframe import get_timeframe as _get_timeframe_shared
from src.utils.watchlist import load_validated_symbols

if TYPE_CHECKING:
    from collections.abc import Callable

    import pandas as pd

    from src.ibkr.connector import IBKRConnector

logger = logging.getLogger(__name__)


# =============================================================================
# WATCHLIST & CONTRACT QUALIFICATION
# =============================================================================


def load_validated_symbols_for_ib() -> dict[str, str]:
    """Load validated symbols with their timeframes from watchlist JSON.

    Delegates to ``src.utils.watchlist.load_validated_symbols()``.
    Filters out asset classes whose position limit is 0 in config
    (saves IB pacing budget and scan cycles).

    Returns:
        Dict mapping symbol -> timeframe (e.g., {"AAPL": "5m", "BTC-USD": "4h"}).
    """
    from src.config import get_config
    from src.core.symbol_registry import is_crypto, is_crypto_futures

    symbols = load_validated_symbols()
    total = len(symbols)

    # Skip crypto if max_crypto=0 and max_crypto_weekend=0
    cfg = get_config()
    pos_limits = cfg.positions
    if pos_limits.max_crypto <= 0 and pos_limits.max_crypto_weekend <= 0:
        crypto_syms = [s for s in symbols if is_crypto(s) or is_crypto_futures(s)]
        for s in crypto_syms:
            del symbols[s]
        if crypto_syms:
            logger.info("Excluded %d crypto symbols (max_crypto=0)", len(crypto_syms))

    logger.info("Loaded %s validated symbols (of %s total)", len(symbols), total)
    return symbols


def prequalify_contracts(
    validated_symbols: dict[str, str],
    connector: IBKRConnector | None,
    contract_cache: dict[str, Any],
    log: logging.Logger | None = None,
    *,
    dry_run: bool = False,
    heartbeat_fn: Callable[[], None] | None = None,
) -> None:
    """Qualify all watchlist contracts once at startup.

    Removes symbols IB doesn't recognize from *validated_symbols* (mutated
    in-place).  Populates *contract_cache* so the scanner never attempts
    unknown symbols.

    Args:
        validated_symbols: Mutable dict of symbol -> timeframe.
        connector: Connected IBKRConnector (or None for dry-run).
        contract_cache: Mutable dict of symbol -> IB contract.
        log: Logger instance (falls back to module logger).
        dry_run: Skip qualification when True.
    """
    _log = log or logger
    if dry_run or not connector:
        return

    import time as _time_mod

    from src.ib_live.constants import IB_EXCLUDE_SYMBOLS

    # Remove permanently excluded symbols before qualification
    excluded = [s for s in validated_symbols if s in IB_EXCLUDE_SYMBOLS]
    for sym in excluded:
        del validated_symbols[sym]
    if excluded:
        _log.info(
            "[STARTUP] Skipped %d IB-excluded symbols: %s",
            len(excluded),
            ", ".join(excluded),
        )

    symbols = list(validated_symbols.keys())
    failed: list[str] = []
    tick_cached = 0
    # Bug #113: If the first N symbols ALL fail, secdefil is likely down.
    # Abort early instead of waiting 10s x 386 symbols (~65 min).
    early_abort_threshold = 10
    aborted = False
    for i, symbol in enumerate(symbols):
        contract = get_contract(symbol, contract_cache, connector, _log)
        if contract is None:
            failed.append(symbol)
        elif connector and connector.ib and cache_ib_tick_table(symbol, contract, connector.ib):
            tick_cached += 1
        _time_mod.sleep(0.05)  # 50ms throttle to avoid IB pacing violations
        # Early abort: if first N symbols all failed, secdefil is down
        if i + 1 == early_abort_threshold and len(failed) == early_abort_threshold:
            _log.warning(
                "[STARTUP] First %d symbols ALL failed — secdefil likely down. "
                "Aborting qualification (remaining %d symbols skipped).",
                early_abort_threshold,
                len(symbols) - early_abort_threshold,
            )
            failed.extend(symbols[early_abort_threshold:])
            aborted = True
            break
        # Progress logging every 50 symbols (Bug #113)
        if (i + 1) % 50 == 0:
            _log.info(
                "[STARTUP] Qualification progress: %d/%d (failed so far: %d)",
                i + 1,
                len(symbols),
                len(failed),
            )
        # Mid-qualification heartbeat every 100 symbols (Bug #108)
        if heartbeat_fn and (i + 1) % 100 == 0:
            try:
                heartbeat_fn()
            except Exception:
                _log.debug("heartbeat write failed", exc_info=True)

    # Retry failed symbols once after 2s (handles transient IB timeouts)
    # Skip retry if we aborted early — secdefil is down, retrying is pointless
    if failed and not aborted:
        _log.info(
            "[STARTUP] Retrying %d failed qualifications in 2s...",
            len(failed),
        )
        _time_mod.sleep(2)
        still_failed: list[str] = []
        for symbol in failed:
            contract = get_contract(symbol, contract_cache, connector, _log)
            if contract is None:
                still_failed.append(symbol)
            _time_mod.sleep(0.05)  # 50ms throttle on retry too
        failed = still_failed

    for sym in failed:
        del validated_symbols[sym]
        contract_cache.pop(sym, None)

    if failed:
        _log.warning(
            "[STARTUP] Removed %d unsupported symbols: %s",
            len(failed),
            ", ".join(failed),
        )
    _log.info(
        "[STARTUP] %d/%d symbols qualified on IB (%d tick tables cached)",
        len(symbols) - len(failed),
        len(symbols),
        tick_cached,
    )


def whatif_check(
    connector: IBKRConnector | None,
    contract: Any,
    action: str,
    quantity: float,
    tif: str,
    log: logging.Logger | None = None,
    *,
    dry_run: bool = False,
) -> tuple[bool, str]:
    """Pre-validate order via IB's whatIf mechanism.

    Returns (ok, reason).  On failure, *reason* contains the warning text.
    Fails open (returns ``True``) if the whatIf check itself errors, so we
    don't block entries when IB's whatIf endpoint is flaky.

    Args:
        connector: Connected IBKRConnector (or None for dry-run).
        contract: Qualified IB contract object.
        action: "BUY" or "SELL".
        quantity: Order quantity.
        tif: Time-in-force string (e.g. "GTC", "DAY", "IOC").
        log: Logger instance (falls back to module logger).
        dry_run: Skip check when True.
    """
    _log = log or logger
    if dry_run or not connector:
        return True, ""
    try:
        from ib_async import MarketOrder

        test = MarketOrder(action=action, totalQuantity=quantity)
        test.tif = tif
        test.whatIf = True
        trade = connector.ib.placeOrder(contract, test)
        connector.ib.sleep(1.5)
        state = trade.orderState
        if state and state.warningText:
            warn = state.warningText
            if any(k in warn.upper() for k in ("UNAVAILABLE", "MARGIN", "INVALID", "CAP", "2161")):
                return False, warn
        return True, ""
    except Exception as e:
        _log.warning("whatIf check failed: %s", e)
        return True, ""  # Fail open -- let real order try


# =============================================================================
# TIMEFRAME / ATR / EFFICIENCY RATIO
# =============================================================================


def get_timeframe(symbol: str, validated_symbols: dict[str, str] | None = None) -> str:
    """Get appropriate data timeframe for a symbol.

    Delegates to ``src.utils.timeframe.get_timeframe()``.

    Args:
        symbol: Trading symbol (e.g. 'AAPL', 'BTC-USD', 'MES').
        validated_symbols: Optional dict of symbol -> timeframe for lookup.

    Returns:
        Timeframe string: '5m', '1h', or '4h'.
    """
    return _get_timeframe_shared(symbol, validated_symbols or {})


def calculate_atr(df: pd.DataFrame, period: int = 14) -> float:
    """Calculate Average True Range using Wilder smoothing.

    Thin wrapper around ``src.indicators.core.atr_scalar()``.

    Args:
        df: OHLCV DataFrame with high/low/close columns.
        period: ATR lookback period (default 14).

    Returns:
        Last non-NaN ATR value, or 0.0 if insufficient data.
    """
    return atr_scalar(df, period)


def calculate_efficiency_ratio(df: pd.DataFrame, period: int = 10) -> float:
    """Calculate Perry Kaufman Efficiency Ratio.

    Thin wrapper around ``src.indicators.core.efficiency_ratio_from_df()``.

    Args:
        df: OHLCV DataFrame with close column.
        period: ER lookback period (default 10).

    Returns:
        Efficiency ratio (0.0 to 1.0), or 0.0 on error.
    """
    return efficiency_ratio_from_df(df, period)


# =============================================================================
# IB CONTRACT CACHE & PRICE LOOKUP
# =============================================================================


def get_contract(
    symbol: str,
    contract_cache: dict[str, Any],
    connector: IBKRConnector | None,
    _log: logging.Logger | None = None,
    *,
    expiry_validation_cache: dict[str, bool] | None = None,
    notify_fn: Callable[[str], None] | None = None,
) -> Any | None:
    """Get or create an IB contract (cached).

    On first call for a symbol, creates and qualifies the contract via
    ``ibkr.symbol_router.create_ib_contract()`` and stores it in
    *contract_cache*.  Subsequent calls return the cached object.

    When *expiry_validation_cache* is provided, validates futures expiry
    dates against IB's actual ``lastTradeDateOrContractMonth`` and alerts
    via *notify_fn* if our calculated date diverges by >2 days.

    Args:
        symbol: Yahoo-format symbol (e.g. 'AAPL', 'BTC-USD', 'MES').
        contract_cache: Mutable dict of symbol -> IB contract.
        connector: Connected IBKRConnector (or None).
        _log: Logger instance (falls back to module logger).
        expiry_validation_cache: Optional dict for caching validated months.
        notify_fn: Optional Telegram callback for expiry mismatch alerts.

    Returns:
        Qualified IB contract, or None if creation/qualification failed.
    """
    if symbol in contract_cache:
        return contract_cache[symbol]

    if not connector:
        return None

    contract = create_ib_contract(symbol, connector)
    if contract:
        contract_cache[symbol] = contract
        # Validate futures expiry dates against IB's actual last trade date
        if expiry_validation_cache is not None:
            from src.ib_live.expiry_validator import validate_futures_expiry

            validate_futures_expiry(symbol, contract, expiry_validation_cache, _log, notify_fn)
    return contract


def get_current_price(
    symbol: str,
    price_fetcher: Any | None,
    log: logging.Logger | None = None,
) -> float:
    """Get current price for a symbol, converted to USD.

    Uses ``price_fetcher.get_price()`` and converts to USD via
    ``src.utils.currency.get_price_in_usd()`` for international symbols.

    Args:
        symbol: Trading symbol (e.g. 'AAPL', '8306.T', 'BTC-USD').
        price_fetcher: Object with ``get_price(symbol)`` method (or None).
        log: Logger instance (falls back to module logger).

    Returns:
        Current price in USD, or 0.0 on failure.
    """
    _log = log or logger
    if price_fetcher:
        try:
            price = price_fetcher.get_price(symbol)
            if price and price > 0:
                return get_price_in_usd(float(price), symbol)
        except Exception as e:
            _log.warning("Price fetch failed for %s: %s", symbol, e)
    return 0.0


# =============================================================================
# EQUITY RECALCULATION (margin-aware — bug prevention #31)
# =============================================================================


def recalculate_equity(
    positions: dict[str, Any],
    cash: float,
    total_commissions: float,  # noqa: ARG001
    initial_capital: float,  # noqa: ARG001
    log: logging.Logger | None = None,  # noqa: ARG001
) -> tuple[float, float]:
    """Recalculate equity from cash + open position values (multiplier-aware).

    For margin instruments (CFDs, futures, forex): cash was reduced by
    margin_cost (not notional), so positions_value must be margin + PnL
    to keep equity = initial_capital + total_PnL.

    For stocks/crypto: cash was reduced by full notional, so
    positions_value = full current notional is correct.

    Args:
        positions: Dict of symbol -> IBPositionBridge (or similar object with
            ``.is_open`` and ``.position`` attributes).
        cash: Current available cash.
        total_commissions: Not used in calculation but kept for API symmetry.
        initial_capital: Not used in calculation but kept for API symmetry.
        log: Logger instance (falls back to module logger).

    Returns:
        Tuple of (equity, equity) where the second value equals the first.
        Callers should update peak_equity separately:
        ``equity, _ = recalculate_equity(...); peak = max(peak, equity)``
    """
    positions_value = 0.0
    for b in positions.values():
        # Include CLOSING positions: close order submitted but not filled,
        # cash hasn't been returned yet so we must count the position value.
        # Bug fix: CLOSING HUBS short caused equity=-$7,683 (off by $17,522).
        if not b.is_open and b.orders.state != "CLOSING":
            continue
        p = b.position

        if p.margin_cost > 0:
            # Margin instrument (CFD/futures/forex):
            # value = margin_deposited + unrealized_PnL
            if p.direction == "long":
                pnl = (p.current_price - p.entry_price) * p.shares * p.multiplier
            else:
                pnl = (p.entry_price - p.current_price) * p.shares * p.multiplier
            positions_value += p.margin_cost * p.shares + pnl
        # Stock/crypto: full notional (cash was reduced by notional)
        elif p.direction == "long":
            positions_value += p.shares * p.current_price * p.multiplier
        else:
            positions_value += p.shares * (2 * p.entry_price - p.current_price) * p.multiplier

    equity = cash + positions_value
    return equity, equity


# =============================================================================
# IB ↔ YAHOO SYMBOL MAPPING
# =============================================================================


def ib_symbol_to_yahoo(
    ib_sym: str,
    _pos_data: dict[str, Any],
    validated_symbols: dict[str, str],
    _log: logging.Logger | None = None,
) -> str | None:
    """Map an IB symbol back to its Yahoo-format equivalent.

    Scans *validated_symbols* to find the one whose ``parse_symbol()``
    output matches the given IB symbol.

    Args:
        ib_sym: IB-style symbol (e.g. "ENEL", "LLOY", "BTC").
        pos_data: Position data from IB (may contain currency, exchange hints).
        validated_symbols: Dict of Yahoo-format symbol -> timeframe.
        log: Logger instance (falls back to module logger).

    Returns:
        Yahoo-format symbol (e.g. "ENEL.MI") or None if not found.
    """
    for yahoo_sym in validated_symbols:
        params = parse_symbol(yahoo_sym)
        if params["symbol"] == ib_sym:
            return yahoo_sym
    # Check crypto: IB uses "BTC" but Yahoo uses "BTC-USD"
    crypto_candidate = f"{ib_sym}-USD"
    if crypto_candidate in validated_symbols:
        return crypto_candidate
    return None
