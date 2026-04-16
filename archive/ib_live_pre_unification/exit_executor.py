"""
IB Live V4 Exit Executor — Standalone Functions
=================================================

Extracted from IBLiveTraderV4 methods (ib_live_v4.py lines 1383-2442):
  - update_all_positions
  - update_position
  - sync_stop_to_ib
  - try_signal_aware_reset
  - try_signal_aware_hold
  - execute_full_exit
  - complete_closing_exit
  - execute_partial_exit
  - roll_futures_position
  - place_protective_stop

Each function takes explicit parameters instead of ``self``, making them
testable without instantiating the full trader class.

Bug Prevention References:
  #18 — IB exit flow needs fill confirmation before state change
  #25 — IB repriced orders (Error 399) need extra wait
  #27 — IB partial exits need fill confirmation too
  #28 — IB bracket orders must use native currency (USD→local FX conversion)
  #32 — IB partial exit cash must match full exit for margin instruments

Created: 2026-02-11
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Protocol

from src.core import ExitDecision, Position, Trade
from src.core.commission import calculate_commission
from src.core.exit_engine import check_smart_partial_exit, evaluate_exit
from src.core.futures_roll import should_roll
from src.core.symbol_registry import (
    get_fx_rate,
    get_market_group,
    get_price_in_usd,
    get_usd_to_native,
    is_crypto,
    is_crypto_futures,
    is_forex,
    is_futures,
)
from src.ibkr.orders import (
    OrderManager,
    OrderRequest,
    OrderType,
    TimeInForce,
    get_tick_size,
    round_to_tick_size,
)
from src.ibkr.symbol_router import create_ib_contract

if TYPE_CHECKING:
    from src.core.trading_config import TradingConfig
    from src.ib_live.trader_state import TraderState
    from src.ibkr.connector import IBKRConnector
    from src.ibkr.order_monitor import OrderMonitor
    from src.ibkr.position_bridge import IBPositionBridge

logger = logging.getLogger(__name__)

# Per-market scorer cache: market group -> UnifiedSignalScorer instance.
# Same pattern as src/paper_trading/scanner.py._scorer_cache.
_scorer_cache: dict[str, Any] = {}


def _get_cached_scorer(symbol: str, config: TradingConfig) -> Any:
    """Return a cached UnifiedSignalScorer for the symbol's market group.

    Uses per-market CPCV-optimized indicator params from config when available,
    falling back to default scorer params.
    """
    from src.signals.unified_scorer import UnifiedSignalScorer

    market = get_market_group(symbol) if symbol else "us_stock"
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
                _scorer_cache[market] = UnifiedSignalScorer()
    return _scorer_cache[market]


def _rescore_symbol(symbol: str, config: TradingConfig, log: logging.Logger) -> int:
    """Re-score a symbol using cached scorer + fresh Yahoo data.

    Used by signal-aware V1/V2 to re-evaluate signals before exit.
    Fetches data via yfinance (lightweight, no IB dependency).

    Returns:
        Signal score (int). 0 on any failure (fail-safe: don't hold).
    """
    try:
        import yfinance as yf

        from src.core.symbol_registry import to_yahoo_ticker
        from src.utils.timeframe import get_timeframe
        from src.utils.timeout import run_with_timeout

        scorer = _get_cached_scorer(symbol, config)
        yahoo_sym = to_yahoo_ticker(symbol)
        tf = get_timeframe(symbol, {})  # No validated_symbols → classification fallback
        period = "60d" if tf in ("4h", "1h") else "5d"

        df = run_with_timeout(
            lambda: yf.Ticker(yahoo_sym).history(period=period, interval=tf),
            timeout=5.0,
            default=None,
            label=f"rescore({symbol})",
        )
        if df is None or len(df) < 10:
            return 0

        # Normalize column names (yfinance uses Title Case)
        df.columns = [c.lower() for c in df.columns]

        signal = scorer.generate_signal(df, symbol)
        return signal.score if signal else 0
    except Exception as e:
        log.warning("Re-score failed for %s: %s", symbol, e)
        return 0


# ── Type alias for callbacks the caller must supply ──────────────────────────


class _GetContractFn(Protocol):
    """Signature for the contract-cache lookup callback."""

    def __call__(self, symbol: str) -> object | None: ...


class _GetCurrentPriceFn(Protocol):
    """Signature for the price-fetcher callback."""

    def __call__(self, symbol: str) -> float: ...


class _SaveStateFn(Protocol):
    """Signature for the state-persistence callback."""

    def __call__(self) -> None: ...


class _NotifyFn(Protocol):
    """Signature for the system-notification callback."""

    def __call__(
        self,
        message: str,
        notif_type: str = ...,
        symbol: str = ...,
    ) -> None: ...


class _NotifyExitFn(Protocol):
    """Signature for the exit-notification callback."""

    def __call__(
        self,
        *,
        symbol: str,
        pnl: float,
        pnl_pct: float,
        reason: str,
        entry_price: float,
        exit_price: float,
        direction: str,
        entry_time: str,
    ) -> None: ...


class _NotifyPartialExitFn(Protocol):
    """Signature for the partial-exit-notification callback."""

    def __call__(
        self,
        *,
        symbol: str,
        pnl_pct: float,
        shares_closed_pct: float,
        pnl: float,
    ) -> None: ...


class _LogDecisionFn(Protocol):
    """Signature for the decision-logger callback."""

    def __call__(
        self,
        dtype: str,
        symbol: str,
        reason: str,
        details: dict[str, Any] | None = ...,
    ) -> None: ...


class _RecalcEquityFn(Protocol):
    """Signature for the equity-recalculation callback."""

    def __call__(self) -> None: ...


def _check_overnight_hold(
    pos: Position,
    app_cfg: Any | None,
    current_vix: float = 20.0,
    log: logging.Logger | None = None,  # noqa: ARG001
) -> bool:
    """Check if position should hold overnight instead of EOD close.

    Parity with paper trader ExitPipeline._should_hold_overnight().
    All conditions must be true:
    1. overnight_holding.enabled = true
    2. overnight_holding.stocks.allow_overnight_stocks = true
    3. Day is Mon-Thu (configurable per day)
    4. Position P&L > protective_close_loss_pct (default -2%)
    5. VIX < protective_close_vix (default 30)
    """
    if app_cfg is None:
        return False

    _raw: dict[str, Any] = app_cfg._raw if hasattr(app_cfg, "_raw") else {}
    oh_cfg: dict[str, Any] = _raw.get("overnight_holding", {})
    if not oh_cfg.get("enabled", False):
        return False

    stocks_cfg: dict[str, Any] = oh_cfg.get("stocks", {})
    if not stocks_cfg.get("allow_overnight_stocks", False):
        return False

    # Check day of week (0=Mon, 4=Fri)
    weekday = datetime.now(tz=UTC).weekday()
    day_keys = ["hold_monday", "hold_tuesday", "hold_wednesday", "hold_thursday", "hold_friday"]
    if weekday > 4 or not stocks_cfg.get(day_keys[weekday], False):
        return False

    # Protective close: loss too large
    loss_threshold: float = stocks_cfg.get("protective_close_loss_pct", -2.0)
    if pos.entry_price > 0 and pos.current_price is not None:
        pnl_pct = (pos.current_price - pos.entry_price) / pos.entry_price * 100
        if pos.direction == "short":
            pnl_pct = -pnl_pct
        if pnl_pct < loss_threshold:
            return False

    # Protective close: VIX too high
    vix_threshold: float = stocks_cfg.get("protective_close_vix", 30.0)
    return current_vix <= vix_threshold


# =========================================================================
# UPDATE ALL POSITIONS
# =========================================================================


def update_all_positions(
    positions: dict[str, IBPositionBridge],
    order_manager: OrderManager | None,
    config: TradingConfig,
    portfolio_name: str,
    *,
    # State containers (mutated in-place)
    trades: list[Trade],
    recently_closed: dict[str, datetime],
    state: TraderState,
    current_vix: float = 20.0,
    # Callbacks
    get_current_price: _GetCurrentPriceFn | None = None,
    get_contract: _GetContractFn | None = None,
    save_state: _SaveStateFn | None = None,
    notify: _NotifyFn | None = None,
    notify_exit: _NotifyExitFn | None = None,
    notify_partial_exit: _NotifyPartialExitFn | None = None,
    log_decision: _LogDecisionFn | None = None,
    recalculate_equity: _RecalcEquityFn | None = None,
    # Dependencies
    order_monitor: OrderMonitor | None = None,
    connector: IBKRConnector | None = None,
    contract_cache: dict[str, object] | None = None,
    calendar: Any | None = None,
    app_cfg: Any | None = None,
    dry_run: bool = False,
    stop_max_failures: int = 3,
    bracket_order_timeout: float = 30.0,
    log: logging.Logger | None = None,
) -> None:
    """Evaluate exits for all open positions using src/core exit engine.

    Iterates ``positions``, checks CLOSING fills, then delegates each open
    position to :func:`update_position`.

    Args:
        positions: Open positions dict (symbol -> IBPositionBridge).
            Mutated in-place (positions removed on exit).
        order_manager: IB OrderManager (may be None in dry-run).
        config: Frozen TradingConfig (from config.yaml).
        portfolio_name: Active portfolio name (e.g. "CARVER").
        trades: Trade history list (appended on exit).
        recently_closed: Recently closed dict (mutated on exit).
        state: TraderState holding mutable financial state.
        current_vix: Latest VIX value for protective close logic.
        get_current_price: Callback ``(symbol) -> float``.
        get_contract: Callback ``(symbol) -> contract | None``.
        save_state: Callback ``() -> None`` to persist state after changes.
        notify: Callback for system-level Telegram notifications.
        notify_exit: Callback for exit Telegram notifications.
        notify_partial_exit: Callback for partial exit Telegram notifications.
        log_decision: Callback for JSONL decision logging.
        recalculate_equity: Callback to recompute equity from cash + positions.
        order_monitor: IB OrderMonitor (Layer 2 stop protection).
        connector: IB connector (for contract creation).
        contract_cache: Mutable contract cache dict.
        calendar: TradingCalendar (for EOD close logic).
        app_cfg: Full app config (for market_hours, overnight_holding).
        dry_run: If True, skip IB order placement.
        stop_max_failures: Max stop-modify failures before replacement.
        bracket_order_timeout: Timeout for IB fill confirmation.
        log: Logger instance (falls back to module logger).
    """
    _log = log or logger

    for symbol in list(positions.keys()):
        bridge = positions.get(symbol)
        if bridge is None:
            continue

        # Check CLOSING positions for fill completion
        # v3.50.0: Use close_order_id (the actual close order) instead of
        # parent_order_id (entry order). Fall back to parent_order_id for
        # positions that entered CLOSING before this fix.
        if bridge.orders.state == "CLOSING":
            check_order_id = bridge.orders.close_order_id or bridge.orders.parent_order_id
            if check_order_id:
                try:
                    status = order_manager.get_order_status(  # type: ignore[union-attr]
                        check_order_id
                    )
                    if status and status.status == "Filled":
                        _log.info(
                            "[CLOSING] %s close order %s filled -- completing exit",
                            symbol,
                            check_order_id,
                        )
                        if status.avg_fill_price and status.avg_fill_price > 0:
                            # IB fill price is in native currency — convert to USD
                            exit_price = get_price_in_usd(status.avg_fill_price, symbol)
                            _log.debug(
                                "[FX] %s CLOSING exit: native_fill=%.4f → USD=%.4f (fx=%.6f)",
                                symbol,
                                status.avg_fill_price,
                                exit_price,
                                get_fx_rate(symbol),
                            )
                        else:
                            # current_price is already USD (set by helpers.get_current_price)
                            exit_price = bridge.position.current_price
                        complete_closing_exit(
                            bridge=bridge,
                            exit_price=exit_price,
                            positions=positions,
                            trades=trades,
                            recently_closed=recently_closed,
                            state=state,
                            config=config,
                            portfolio_name=portfolio_name,
                            recalculate_equity=recalculate_equity,
                            save_state=save_state,
                            notify_exit=notify_exit,
                            log=_log,
                        )
                    elif status and status.status in (
                        "Inactive",
                        "Cancelled",
                        "ApiCancelled",
                    ):
                        # Close order was rejected or cancelled -- reset to OPEN
                        # so the exit engine can re-attempt on the next cycle.
                        # v3.51.1: IB Error 201 (negative NLV) leaves order
                        # Inactive, causing CLOSING to stick forever.
                        _log.warning(
                            "[CLOSING] %s close order %s is %s -- resetting to OPEN for re-attempt",
                            symbol,
                            check_order_id,
                            status.status,
                        )
                        bridge.orders.state = "OPEN"
                        bridge.orders.close_order_id = None
                        if save_state:
                            save_state()
                    elif status is None and bridge.orders.close_order_id:
                        # v3.56.2: Close order ID exists but IB can't find it
                        # (expired after session disconnect, or day-order expired
                        # overnight). Reset to OPEN so exit engine re-attempts.
                        _log.warning(
                            "[CLOSING] %s close order %s not found on IB "
                            "-- resetting to OPEN for re-attempt",
                            symbol,
                            bridge.orders.close_order_id,
                        )
                        bridge.orders.state = "OPEN"
                        bridge.orders.close_order_id = None
                        if save_state:
                            save_state()
                    elif status is None and not bridge.orders.close_order_id:
                        # Legacy CLOSING with no close_order_id: re-attempt close
                        _log.warning(
                            "[CLOSING] %s has no close_order_id and parent order "
                            "status unavailable -- will re-attempt close next cycle",
                            symbol,
                        )
                        bridge.orders.state = "OPEN"
                        if save_state:
                            save_state()
                except Exception as e:
                    _log.debug("CLOSING check error for %s: %s", symbol, e)
            else:
                # No order ID at all -- reset to OPEN so exit is re-attempted
                _log.warning(
                    "[CLOSING] %s stuck with no order IDs -- resetting to OPEN",
                    symbol,
                )
                bridge.orders.state = "OPEN"
                if save_state:
                    save_state()
            continue

        if not bridge.is_open:
            continue

        try:
            update_position(
                bridge=bridge,
                positions=positions,
                config=config,
                portfolio_name=portfolio_name,
                trades=trades,
                recently_closed=recently_closed,
                state=state,
                current_vix=current_vix,
                get_current_price=get_current_price,
                get_contract=get_contract,
                save_state=save_state,
                notify=notify,
                notify_exit=notify_exit,
                notify_partial_exit=notify_partial_exit,
                log_decision=log_decision,
                recalculate_equity=recalculate_equity,
                order_manager=order_manager,
                order_monitor=order_monitor,
                connector=connector,
                contract_cache=contract_cache,
                calendar=calendar,
                app_cfg=app_cfg,
                dry_run=dry_run,
                stop_max_failures=stop_max_failures,
                bracket_order_timeout=bracket_order_timeout,
                log=_log,
            )
        except Exception as e:
            _log.error("Error updating %s: %s", symbol, e, exc_info=True)


# =========================================================================
# UPDATE SINGLE POSITION
# =========================================================================


def update_position(
    bridge: IBPositionBridge,
    positions: dict[str, IBPositionBridge],
    config: TradingConfig,
    portfolio_name: str,
    *,
    # State containers
    trades: list[Trade],
    recently_closed: dict[str, datetime],
    state: TraderState,
    current_vix: float = 20.0,
    # Callbacks
    get_current_price: _GetCurrentPriceFn | None = None,
    get_contract: _GetContractFn | None = None,
    save_state: _SaveStateFn | None = None,
    notify: _NotifyFn | None = None,
    notify_exit: _NotifyExitFn | None = None,
    notify_partial_exit: _NotifyPartialExitFn | None = None,
    log_decision: _LogDecisionFn | None = None,
    recalculate_equity: _RecalcEquityFn | None = None,
    # Dependencies
    order_manager: OrderManager | None = None,
    order_monitor: OrderMonitor | None = None,
    connector: IBKRConnector | None = None,
    contract_cache: dict[str, object] | None = None,
    calendar: Any | None = None,
    app_cfg: Any | None = None,
    dry_run: bool = False,
    stop_max_failures: int = 3,
    bracket_order_timeout: float = 30.0,
    log: logging.Logger | None = None,
) -> None:
    """Update a single position: price tracking, exit evaluation, stop sync.

    Handles:
      - Auto-roll futures before expiry
      - Current price fetch and update
      - EOD close for equity positions
      - Protective close (loss + high VIX, flat position)
      - Portfolio-specific partial exits (SMART/HYBRID/CARVER/MAX)
      - Main exit evaluation via ``evaluate_exit()`` from src/core
      - Signal-aware trailing stop reset/hold (V1/V2)
      - Trailing stop sync to IB (hardware stops for stocks/futures,
        software stops for spot crypto)

    Args:
        bridge: Position bridge to update.
        positions: Full open positions dict (mutated on exit).
        config: Frozen TradingConfig.
        portfolio_name: Active portfolio name.
        trades: Trade history (appended on exit).
        recently_closed: Recently closed dict (mutated on exit).
        state: TraderState holding mutable financial state.
        current_vix: Latest VIX value.
        get_current_price: ``(symbol) -> float`` callback.
        get_contract: ``(symbol) -> contract | None`` callback.
        save_state: Persist state callback.
        notify: System notification callback.
        notify_exit: Exit notification callback.
        notify_partial_exit: Partial exit notification callback.
        log_decision: Decision logging callback.
        recalculate_equity: Equity recalculation callback.
        order_manager: IB OrderManager.
        order_monitor: IB OrderMonitor.
        connector: IB connector.
        contract_cache: Mutable contract cache.
        calendar: TradingCalendar.
        app_cfg: Full app config.
        dry_run: Skip IB order placement.
        stop_max_failures: Max stop-modify failures before replacement.
        bracket_order_timeout: Timeout for IB fill confirmation.
        log: Logger instance.
    """
    _log = log or logger
    pos = bridge.position
    symbol = pos.symbol

    # ── Auto-roll futures before expiry ────────────────────────────
    if is_futures(symbol) and pos.contract_month:
        if is_crypto_futures(symbol):
            _roll_days = config.met_futures.roll_days_before_expiry
        else:
            from src.core.symbol_registry import get_contract_spec as _gcs

            _fspec = _gcs(symbol)
            _roll_days = _fspec.roll_days if _fspec else 5
        roll_needed, next_month = should_roll(
            pos.contract_month,
            datetime.now(tz=UTC).date(),
            _roll_days,
        )
        if roll_needed:
            _log.info(
                "[ROLL] %s: Rolling %s -> %s",
                symbol,
                pos.contract_month,
                next_month,
            )
            roll_futures_position(
                bridge=bridge,
                next_month=next_month,
                positions=positions,
                config=config,
                portfolio_name=portfolio_name,
                get_current_price=get_current_price,
                get_contract=get_contract,
                save_state=save_state,
                notify=notify,
                order_manager=order_manager,
                order_monitor=order_monitor,
                contract_cache=contract_cache,
                dry_run=dry_run,
                bracket_order_timeout=bracket_order_timeout,
                log=_log,
            )
            return  # Skip normal exit eval this cycle

    # ── EOD check: close positions near market close ─────────────────
    # MUST run BEFORE price guard — Yahoo may fail near market close,
    # but EOD close must still execute.  Bug fix 2026-02-16: .MI
    # positions stuck open because get_current_price() returned 0
    # → early return skipped EOD check entirely.
    # Exempt: crypto, crypto futures, CME futures, forex
    _eod_exempt = (
        is_crypto(symbol) or is_crypto_futures(symbol) or is_futures(symbol) or is_forex(symbol)
    )
    if not _eod_exempt and calendar:
        try:
            # Overnight hold check (parity with paper trader exit_pipeline)
            _should_hold = _check_overnight_hold(pos, app_cfg, current_vix, _log)
            if _should_hold:
                pnl_pct = pos.get_pnl_pct(pos.current_price) if pos.current_price else 0.0
                _log.info(
                    "[OVERNIGHT] %s: holding overnight (day=%s, pnl=%+.1f%%)",
                    symbol,
                    datetime.now(tz=UTC).strftime("%A"),
                    pnl_pct,
                )
                # Skip EOD close but still continue to normal exit evaluation
                # (trailing stops, time exits, etc. still apply)
            else:
                # Normal EOD close path
                eod_minutes = app_cfg.market_hours.eod_close_minutes if app_cfg else 15
                should_close, eod_reason = calendar.should_close_for_eod(
                    symbol, minutes_before_close=eod_minutes
                )
                if should_close:
                    # Don't send close orders to already-closed markets.
                    if "Market closed" in eod_reason:
                        _log.debug(
                            "[EOD] %s: market already closed, deferring to next session",
                            symbol,
                        )
                        return
                    # Fetch price; use entry_price as fallback if Yahoo fails
                    eod_price = 0.0
                    if get_current_price is not None:
                        eod_price = get_current_price(symbol)
                    if eod_price <= 0:
                        eod_price = pos.entry_price
                        _log.warning(
                            "[EOD] %s: Price fetch failed near close, "
                            "using entry_price %.4f as fallback",
                            symbol,
                            eod_price,
                        )
                    _log.info("[EOD] %s: Closing position -- %s", symbol, eod_reason)
                    reason = f"EOD_CLOSE ({eod_reason})"
                    closed = execute_full_exit(
                        bridge=bridge,
                        exit_reason=reason,
                        exit_price=eod_price,
                        positions=positions,
                        trades=trades,
                        recently_closed=recently_closed,
                        state=state,
                        config=config,
                        portfolio_name=portfolio_name,
                        get_contract=get_contract,
                        save_state=save_state,
                        notify=notify,
                        notify_exit=notify_exit,
                        log_decision=log_decision,
                        recalculate_equity=recalculate_equity,
                        order_manager=order_manager,
                        order_monitor=order_monitor,
                        dry_run=dry_run,
                        bracket_order_timeout=bracket_order_timeout,
                        log=_log,
                    )
                    if not closed:
                        _log.info("[EOD] %s deferred -- close order pending", symbol)
                    return
        except Exception as e:
            # Fail-close: EOD exceptions force exit (Bug Prevention #12)
            _log.warning("EOD check error for %s, forcing exit (fail-close): %s", symbol, e)
            eod_price = pos.entry_price
            if get_current_price is not None:
                fetched = get_current_price(symbol)
                if fetched > 0:
                    eod_price = fetched
            execute_full_exit(
                bridge=bridge,
                exit_reason=f"EOD_FAILCLOSE (error: {e})",
                exit_price=eod_price,
                positions=positions,
                trades=trades,
                recently_closed=recently_closed,
                state=state,
                config=config,
                portfolio_name=portfolio_name,
                get_contract=get_contract,
                save_state=save_state,
                notify=notify,
                notify_exit=notify_exit,
                log_decision=log_decision,
                recalculate_equity=recalculate_equity,
                order_manager=order_manager,
                order_monitor=order_monitor,
                dry_run=dry_run,
                bracket_order_timeout=bracket_order_timeout,
                log=_log,
            )
            return

    # Fetch current price (for normal exit evaluation — trailing, partials, etc.)
    if get_current_price is None:
        return
    current_price = get_current_price(symbol)
    if current_price <= 0:
        return

    pos.update_price_tracking(current_price)

    # ── Protective close: loss + high VIX for overnight stocks ────────
    if not is_crypto(symbol) and not is_crypto_futures(symbol):
        _raw: dict[str, Any] = app_cfg._raw if app_cfg else {}
        oh_cfg: dict[str, Any] = _raw.get("overnight_holding", {})
        if oh_cfg.get("enabled", False):
            prot_cfg: dict[str, Any] = oh_cfg.get("protective_close", {})
            if prot_cfg.get("enabled", True):
                pnl_pct = pos.get_pnl_pct(current_price) if hasattr(pos, "get_pnl_pct") else 0
                # Rule 1: Loss + High VIX
                lv_cfg: dict[str, Any] = prot_cfg.get("loss_volatility", {})
                if lv_cfg.get("enabled", True):
                    min_loss: float = lv_cfg.get("min_loss_pct", 0.0)
                    vix_thr: float = lv_cfg.get("vix_threshold", 25.0)
                    if pnl_pct < min_loss and current_vix > vix_thr:
                        reason = f"PROTECTIVE_CLOSE (loss {pnl_pct:.2f}% + VIX={current_vix:.1f})"
                        _log.info("[PROTECT] %s: %s", symbol, reason)
                        execute_full_exit(
                            bridge=bridge,
                            exit_reason=reason,
                            exit_price=current_price,
                            positions=positions,
                            trades=trades,
                            recently_closed=recently_closed,
                            state=state,
                            config=config,
                            portfolio_name=portfolio_name,
                            get_contract=get_contract,
                            save_state=save_state,
                            notify=notify,
                            notify_exit=notify_exit,
                            log_decision=log_decision,
                            recalculate_equity=recalculate_equity,
                            order_manager=order_manager,
                            order_monitor=order_monitor,
                            dry_run=dry_run,
                            bracket_order_timeout=bracket_order_timeout,
                            log=_log,
                        )
                        return
                # Rule 2: Flat position (held 4h+, < 0.5% move)
                flat_cfg: dict[str, Any] = prot_cfg.get("flat_position", {})
                if flat_cfg.get("enabled", True) and pos.entry_time:
                    hold_h = (datetime.now(tz=UTC) - pos.entry_time).total_seconds() / 3600
                    min_h: float = flat_cfg.get("min_hold_hours", 4)
                    max_move: float = flat_cfg.get("max_movement_pct", 0.5)
                    if hold_h >= min_h and abs(pnl_pct) < max_move:
                        reason = f"PROTECTIVE_CLOSE (flat {hold_h:.1f}h, {pnl_pct:.2f}%)"
                        _log.info("[PROTECT] %s: %s", symbol, reason)
                        execute_full_exit(
                            bridge=bridge,
                            exit_reason=reason,
                            exit_price=current_price,
                            positions=positions,
                            trades=trades,
                            recently_closed=recently_closed,
                            state=state,
                            config=config,
                            portfolio_name=portfolio_name,
                            get_contract=get_contract,
                            save_state=save_state,
                            notify=notify,
                            notify_exit=notify_exit,
                            log_decision=log_decision,
                            recalculate_equity=recalculate_equity,
                            order_manager=order_manager,
                            order_monitor=order_monitor,
                            dry_run=dry_run,
                            bracket_order_timeout=bracket_order_timeout,
                            log=_log,
                        )
                        return

    # ── Portfolio-specific partial exits ─────────────────────────────
    if portfolio_name in ("SMART", "HYBRID", "CARVER", "MAX"):
        partial = check_smart_partial_exit(pos, current_price, config)
        if partial.should_exit and partial.is_partial:
            execute_partial_exit(
                bridge=bridge,
                decision=partial,
                current_price=current_price,
                positions=positions,
                trades=trades,
                state=state,
                config=config,
                portfolio_name=portfolio_name,
                get_contract=get_contract,
                save_state=save_state,
                notify=notify,
                notify_partial_exit=notify_partial_exit,
                recalculate_equity=recalculate_equity,
                order_manager=order_manager,
                dry_run=dry_run,
                bracket_order_timeout=bracket_order_timeout,
                log=_log,
            )
            return  # Don't evaluate full exit this cycle

    # ── MAX portfolio time-exit (parity with paper trader) ───────────
    if portfolio_name == "MAX" and pos.entry_time:
        _is_crypto_sym = is_crypto(symbol) or is_crypto_futures(symbol)
        _max_hold = 24.0 if _is_crypto_sym else 48.0
        _hold_hours = (datetime.now(tz=UTC) - pos.entry_time).total_seconds() / 3600
        if _hold_hours > _max_hold:
            _pnl_pct = pos.get_pnl_pct(current_price)
            if _pnl_pct < 1.0:  # Only exit underperformers
                _log.info(
                    "[TIME_EXIT] %s: held %.1fh > %.0fh limit (pnl=%.1f%%)",
                    symbol,
                    _hold_hours,
                    _max_hold,
                    _pnl_pct,
                )
                execute_full_exit(
                    bridge=bridge,
                    exit_reason=f"TIME_EXIT ({_hold_hours:.0f}h > {_max_hold:.0f}h)",
                    exit_price=current_price,
                    positions=positions,
                    trades=trades,
                    recently_closed=recently_closed,
                    state=state,
                    config=config,
                    portfolio_name=portfolio_name,
                    get_contract=get_contract,
                    save_state=save_state,
                    notify=notify,
                    notify_exit=notify_exit,
                    log_decision=log_decision,
                    recalculate_equity=recalculate_equity,
                    order_manager=order_manager,
                    order_monitor=order_monitor,
                    dry_run=dry_run,
                    bracket_order_timeout=bracket_order_timeout,
                    log=_log,
                )
                return

    # ── Main exit evaluation (src/core) ──────────────────────────────
    decision = evaluate_exit(
        position=pos,
        current_price=current_price,
        config=config,
        now=datetime.now(tz=UTC),
        portfolio_name=portfolio_name,
    )

    if decision.should_exit:
        exit_price = decision.exit_price or current_price
        # Signal-aware trailing: try reset/hold before exiting
        if "trailing" in (decision.exit_reason or "").lower():
            sa = config.signal_aware
            _pf_lower = portfolio_name.lower()
            _sa_pfs = [p.lower() for p in sa.portfolios]
            if (
                sa.v1_enabled
                and _pf_lower in _sa_pfs
                and try_signal_aware_reset(pos, current_price, config, log=_log)
            ):
                return
            if (
                sa.v2_enabled
                and _pf_lower in _sa_pfs
                and try_signal_aware_hold(pos, current_price, config, log=_log)
            ):
                return
        closed = execute_full_exit(
            bridge=bridge,
            exit_reason=decision.exit_reason or "UNKNOWN",
            exit_price=exit_price,
            positions=positions,
            trades=trades,
            recently_closed=recently_closed,
            state=state,
            config=config,
            portfolio_name=portfolio_name,
            get_contract=get_contract,
            save_state=save_state,
            notify=notify,
            notify_exit=notify_exit,
            log_decision=log_decision,
            recalculate_equity=recalculate_equity,
            order_manager=order_manager,
            order_monitor=order_monitor,
            dry_run=dry_run,
            bracket_order_timeout=bracket_order_timeout,
            log=_log,
        )
        if not closed:
            _log.info(
                "[EXIT] %s deferred -- close order pending, will retry next cycle",
                symbol,
            )
        return

    # ── Sync trailing stop to IB ────────────────────────────────────
    is_spot = is_crypto(symbol) and not is_crypto_futures(symbol)
    use_software_stop = is_spot or bridge.orders.software_stop

    if bridge.orders.is_native_trailing and not use_software_stop:
        # Native trailing: IB handles real-time trailing.
        # We only intervene for tier changes and breakeven.
        _maybe_tighten_trailing(
            bridge,
            current_price,
            config=config,
            portfolio_name=portfolio_name,
            order_manager=order_manager,
            dry_run=dry_run,
            log=_log,
        )
        # Update tracking so dashboard/status reflects IB's approximate stop
        bridge.last_ib_stop_price = bridge.effective_stop()
    elif bridge.stop_needs_update():
        # C2 fix: positions flagged software_stop (e.g. Error 201 on .OL)
        # use software-managed stops like spot crypto — exit engine polls
        # and checks stop conditions each cycle.
        if use_software_stop:
            # Software-managed: track locally (exit_engine checks each cycle)
            bridge.last_ib_stop_price = bridge.effective_stop()
        else:
            # Stocks + crypto futures: sync hardware stop to IB
            sync_stop_to_ib(
                bridge=bridge,
                order_manager=order_manager,
                order_monitor=order_monitor,
                connector=connector,
                contract_cache=contract_cache,
                stop_max_failures=stop_max_failures,
                dry_run=dry_run,
                log=_log,
            )


# =========================================================================
# NATIVE TRAILING — TIER MANAGEMENT (Phase 2)
# =========================================================================


def _maybe_tighten_trailing(
    bridge: IBPositionBridge,
    current_price: float,
    *,
    config: TradingConfig,
    portfolio_name: str,
    order_manager: OrderManager | None = None,
    dry_run: bool = False,
    log: logging.Logger | None = None,
) -> None:
    """Check if native TRAIL order needs tier tightening or breakeven transition.

    Called every ~60s for native trailing positions. Only modifies the IB
    TRAIL order when a tier change is detected. IB handles real-time
    trailing between checks.

    On breakeven: if the TRAIL stop would be below entry price, we fall back
    to software-managed (set is_native_trailing=False). The existing
    sync_stop_to_ib path handles the stop from that point.

    On modification failure: fall back to software-managed stop.
    """
    _log = log or logger
    pos = bridge.position
    orders = bridge.orders

    if not orders.is_native_trailing or not orders.sl_order_id:
        return

    if pos.atr <= 0 or pos.entry_price <= 0:
        return

    # Compute what trail amount SHOULD be right now (mirrors evaluate_exit)
    atr_mult = config.get_atr_trail_multiplier(pos.symbol, portfolio_name)
    pnl_pct = ((current_price - pos.entry_price) / pos.entry_price) * 100

    # Apply tiered multiplier (mirrors evaluate_exit logic in exit_engine.py)
    ec = config.exit
    if ec.tiered_enabled:
        tier1_pct = config.get_tier1_profit_pct(portfolio_name)
        if pnl_pct >= ec.tier2_profit_pct:
            atr_mult = min(atr_mult, ec.tier2_multiplier)
        elif pnl_pct >= tier1_pct:
            atr_mult = min(atr_mult, ec.tier1_multiplier)

    new_trail_amount = pos.atr * atr_mult

    if new_trail_amount <= 0:
        return

    # --- Breakeven transition: TRAIL → software-managed ---
    # If breakeven triggered AND the IB TRAIL stop would be below entry,
    # we need a fixed STP at entry price. Fall back to software-managed
    # which will handle this via sync_stop_to_ib on the next cycle.
    if pos.at_breakeven:
        theoretical_stop = pos.highest_price - new_trail_amount
        if theoretical_stop < pos.entry_price:
            _log.info(
                "[TRAIL] %s: breakeven — TRAIL stop $%.2f < entry $%.2f, "
                "switching to software-managed",
                pos.symbol,
                theoretical_stop,
                pos.entry_price,
            )
            orders.is_native_trailing = False
            return

    # --- Tier change detection ---
    if abs(new_trail_amount - orders.current_trail_amount) > bridge.tick_size:
        if order_manager and not dry_run:
            success = order_manager.modify_trailing_amount(orders.sl_order_id, new_trail_amount)
            if success:
                _log.info(
                    "[TRAIL] %s: tier change — auxPrice $%.2f → $%.2f (pnl %.1f%%)",
                    pos.symbol,
                    orders.current_trail_amount,
                    new_trail_amount,
                    pnl_pct,
                )
                orders.current_trail_amount = new_trail_amount
            else:
                # Modification failed — fall back to software-managed
                _log.warning(
                    "[TRAIL] %s: modify failed — falling back to software-managed",
                    pos.symbol,
                )
                orders.is_native_trailing = False
                orders.software_stop = True
        else:
            # Dry-run or no order manager: just track
            orders.current_trail_amount = new_trail_amount


# =========================================================================
# SYNC STOP TO IB
# =========================================================================


def sync_stop_to_ib(
    bridge: IBPositionBridge,
    *,
    order_manager: OrderManager | None = None,
    order_monitor: OrderMonitor | None = None,
    connector: IBKRConnector | None = None,
    contract_cache: dict[str, object] | None = None,
    stop_max_failures: int = 3,
    dry_run: bool = False,
    log: logging.Logger | None = None,
) -> None:
    """Propagate core trailing stop to IB order.

    Implements 3-layer stop protection:
      - Tries to modify existing SL order
      - On failure, tracks consecutive failures
      - After ``stop_max_failures``, cancels old SL and places a new
        protective stop order

    Currency conversion (Bug Prevention #28): converts USD stop price to
    the instrument's native currency before sending to IB.

    Args:
        bridge: Position bridge whose stop needs syncing.
        order_manager: IB OrderManager for order modification.
        order_monitor: OrderMonitor for stop tracking.
        connector: IB connector (for contract creation in fallback).
        contract_cache: Mutable contract cache dict.
        stop_max_failures: Max modify failures before SL replacement.
        dry_run: If True, skip IB operations.
        log: Logger instance.
    """
    _log = log or logger
    new_stop = bridge.effective_stop()
    if new_stop <= 0:
        return

    if dry_run or not order_manager:
        bridge.last_ib_stop_price = new_stop
        bridge.reset_stop_failures()
        return

    if bridge.orders.sl_order_id is None:
        _log.warning("[SYNC] %s: No SL order, placing protective", bridge.symbol)
        new_id = place_protective_stop(
            symbol=bridge.symbol,
            direction=bridge.position.direction,
            shares=bridge.position.shares,
            stop_price=new_stop,
            order_manager=order_manager,
            connector=connector,
            contract_cache=contract_cache,
            dry_run=dry_run,
            log=_log,
        )
        if new_id:
            bridge.orders.sl_order_id = new_id
            bridge.last_ib_stop_price = new_stop
            bridge.reset_stop_failures()
            if order_monitor:
                order_monitor.track(new_id, bridge.symbol)
        return

    # Convert USD stop to native currency for IB (Bug Prevention #28)
    # Round to tick size to avoid Error 110 (min price variation)
    ib_stop = get_usd_to_native(new_stop, bridge.symbol)
    tick = get_tick_size(bridge.symbol, ib_stop)
    ib_stop = round_to_tick_size(ib_stop, tick_size=tick) or ib_stop

    success = order_manager.modify_order(
        bridge.orders.sl_order_id, new_stop_price=ib_stop, tick_size=tick
    )

    if success:
        bridge.last_ib_stop_price = new_stop
        bridge.reset_stop_failures()
    else:
        count = bridge.record_stop_failure()
        _log.warning(
            "[SYNC] %s: Stop modify failed (%s/%s)",
            bridge.symbol,
            count,
            stop_max_failures,
        )
        if count >= stop_max_failures:
            _log.error(
                "[SYNC] %s: Replacing stop order after %s failures",
                bridge.symbol,
                stop_max_failures,
            )
            # Cancel old order, then untrack and place new
            if bridge.orders.sl_order_id:
                try:
                    order_manager.cancel_order(bridge.orders.sl_order_id)
                except Exception:
                    _log.debug(
                        "Old stop %s cancel failed (may already be gone)",
                        bridge.orders.sl_order_id,
                    )
            if order_monitor and bridge.orders.sl_order_id:
                order_monitor.untrack(bridge.orders.sl_order_id)

            new_id = place_protective_stop(
                symbol=bridge.symbol,
                direction=bridge.position.direction,
                shares=bridge.position.shares,
                stop_price=new_stop,
                order_manager=order_manager,
                connector=connector,
                contract_cache=contract_cache,
                dry_run=dry_run,
                log=_log,
            )
            if new_id:
                bridge.orders.sl_order_id = new_id
                bridge.last_ib_stop_price = new_stop
                bridge.reset_stop_failures()
                if order_monitor:
                    order_monitor.track(new_id, bridge.symbol)


# =========================================================================
# SIGNAL-AWARE TRAILING RESET (V1)
# =========================================================================


def try_signal_aware_reset(
    pos: Position,
    _current_price: float,
    config: TradingConfig,
    *,
    log: logging.Logger | None = None,
) -> bool:
    """Signal-aware V1: re-evaluate signal, reset trailing if still valid.

    Checks whether the original entry signal is still valid. If so,
    resets the trailing stop to give the position more room. Limited
    by ``max_resets`` and ``cooldown_minutes`` from config.

    Args:
        pos: Position whose trailing stop triggered.
        current_price: Current market price (informational, not used).
        config: TradingConfig with ``signal_aware`` settings.
        log: Logger instance.

    Returns:
        True if trailing was reset (caller should skip exit).
        False if reset was not applied.
    """
    _log = log or logger
    sa = config.signal_aware
    if pos.trailing_resets >= sa.v1_max_resets:
        return False
    if pos.last_reset_time:
        _lrt = (
            pos.last_reset_time
            if pos.last_reset_time.tzinfo
            else pos.last_reset_time.replace(tzinfo=UTC)
        )
        elapsed = (datetime.now(tz=UTC) - _lrt).total_seconds() / 60
        if elapsed < sa.v1_cooldown_minutes:
            return False
    # Re-evaluate signal using per-market cached scorer + Yahoo data
    score: int = _rescore_symbol(pos.symbol, config, _log)
    if score == 0:
        return False  # Can't re-score, don't reset
    still_valid: bool = (pos.direction == "long" and score > 0) or (
        pos.direction == "short" and score < 0
    )
    if still_valid and abs(score) >= sa.v1_min_score:
        pos.trailing_resets += 1
        pos.last_reset_time = datetime.now(tz=UTC)
        if pos.atr > 0:
            atr_mult = config.get_atr_trail_multiplier(pos.symbol)
            trail_distance = pos.atr * atr_mult
            if pos.direction == "long":
                pos.trailing_stop = pos.highest_price - trail_distance
            else:
                pos.trailing_stop = pos.lowest_price + trail_distance
        _log.info(
            "[SA-V1] %s: Reset trailing (reset #%d, score=%d)",
            pos.symbol,
            pos.trailing_resets,
            score,
        )
        return True
    return False


# =========================================================================
# SIGNAL-AWARE HOLD (V2)
# =========================================================================


def try_signal_aware_hold(
    pos: Position,
    _current_price: float,
    config: TradingConfig,
    *,
    log: logging.Logger | None = None,
) -> bool:
    """Signal-aware V2: hold unless an opposing signal exists.

    Checks whether there is an active opposing signal. If NOT, holds
    the position (skips exit). Limited by ``max_holds`` and
    ``cooldown_minutes`` from config.

    Args:
        pos: Position whose trailing stop triggered.
        current_price: Current market price (informational, not used).
        config: TradingConfig with ``signal_aware`` V2 settings.
        log: Logger instance.

    Returns:
        True if position should be held (caller should skip exit).
        False if hold was not applied (opposing signal present or limits hit).
    """
    _log = log or logger
    sa = config.signal_aware
    if pos.trailing_holds >= sa.v2_max_holds:
        return False
    if pos.last_reset_time:
        _lrt = (
            pos.last_reset_time
            if pos.last_reset_time.tzinfo
            else pos.last_reset_time.replace(tzinfo=UTC)
        )
        elapsed = (datetime.now(tz=UTC) - _lrt).total_seconds() / 60
        if elapsed < sa.v2_cooldown_minutes:
            return False
    # Re-evaluate signal using per-market cached scorer + Yahoo data
    score: int = _rescore_symbol(pos.symbol, config, _log)
    is_opposing: bool = (pos.direction == "long" and score < -sa.v2_min_opposing_score) or (
        pos.direction == "short" and score > sa.v2_min_opposing_score
    )
    if not is_opposing:
        pos.trailing_holds += 1
        pos.last_reset_time = datetime.now(tz=UTC)
        _log.info(
            "[SA-V2] %s: Hold position (hold #%d, score=%d)",
            pos.symbol,
            pos.trailing_holds,
            score,
        )
        return True
    return False


# =========================================================================
# EXECUTE FULL EXIT
# =========================================================================


def execute_full_exit(
    bridge: IBPositionBridge,
    exit_reason: str,
    exit_price: float,
    *,
    # State containers (mutated in-place)
    positions: dict[str, IBPositionBridge],
    trades: list[Trade],
    recently_closed: dict[str, datetime],
    state: TraderState,
    # Config
    config: TradingConfig,
    portfolio_name: str,  # noqa: ARG001
    # Callbacks
    get_contract: _GetContractFn | None = None,
    save_state: _SaveStateFn | None = None,
    notify: _NotifyFn | None = None,
    notify_exit: _NotifyExitFn | None = None,
    log_decision: _LogDecisionFn | None = None,
    recalculate_equity: _RecalcEquityFn | None = None,
    # Dependencies
    order_manager: OrderManager | None = None,
    order_monitor: OrderMonitor | None = None,
    dry_run: bool = False,
    bracket_order_timeout: float = 30.0,
    log: logging.Logger | None = None,
) -> bool:
    """Execute full position exit: cancel bracket, market close, record trade.

    Bug Prevention #18: Waits for fill confirmation before writing state
    to prevent phantom/zombie positions.

    Bug Prevention #28: Converts USD prices to native currency for IB API.

    Returns:
        True if position was closed (fill confirmed or dry-run).
        False if close order is pending (market closed, GTC submitted).

    Args:
        bridge: Position bridge to close.
        exit_reason: Human-readable exit reason (e.g. "TRAILING_STOP").
        exit_price: Expected exit price in USD.
        positions: Open positions dict (position removed on success).
        trades: Trade history list (appended on exit).
        recently_closed: Recently closed dict (mutated on exit).
        state: TraderState holding mutable financial state.
        config: Frozen TradingConfig.
        portfolio_name: Active portfolio name.
        get_contract: ``(symbol) -> contract | None`` callback.
        save_state: Persist state callback.
        notify: System notification callback.
        notify_exit: Exit notification callback.
        log_decision: Decision logging callback.
        recalculate_equity: Equity recalculation callback.
        order_manager: IB OrderManager.
        order_monitor: IB OrderMonitor.
        dry_run: Skip IB order placement.
        bracket_order_timeout: Timeout for IB fill confirmation.
        log: Logger instance.
    """
    _log = log or logger
    pos = bridge.position
    symbol = pos.symbol
    actual_exit_price = exit_price  # May be overwritten by IB fill price

    # Cancel existing bracket orders
    if not dry_run and order_manager:
        if bridge.orders.sl_order_id:
            if order_monitor:
                order_monitor.untrack(bridge.orders.sl_order_id)
            order_manager.cancel_order(bridge.orders.sl_order_id)
        if bridge.orders.tp_order_id:
            order_manager.cancel_order(bridge.orders.tp_order_id)

        # Place market close order
        contract = get_contract(symbol) if get_contract else None
        if contract is None:
            _log.error(
                "[EXIT] %s: No contract available — cannot place close order",
                symbol,
            )
            return False
        if contract:
            close_action = "SELL" if pos.direction == "long" else "BUY"
            # IB spot crypto BUY MKT requires cashQty (closing short)
            is_spot = is_crypto(symbol) and not is_crypto_futures(symbol)
            cash_qty = None
            if is_spot and close_action == "BUY":
                cash_qty = round(pos.shares * exit_price * 1.05, 2)  # 5% slippage buffer

            # Bug Prevention #21: IB requires integer totalQuantity for
            # non-spot-crypto. Only spot crypto keeps decimals.
            close_qty = round(pos.shares, 8) if is_spot else int(pos.shares)

            # Manual/roll/crypto closes use GTC so orders survive
            # market close; automatic exits use DAY
            is_manual = exit_reason in (
                "MANUAL_TELEGRAM",
                "MANUAL",
                "ROLL",
            )
            tif = TimeInForce.GTC if is_spot or is_manual else TimeInForce.DAY

            close_req = OrderRequest(
                contract=contract,
                action=close_action,
                quantity=close_qty,
                order_type=OrderType.MARKET,
                cash_qty=cash_qty,
                time_in_force=tif,
            )
            close_order_id = order_manager.create_order(close_req)

            if not close_order_id:
                # Order placement failed entirely -- stay OPEN for
                # immediate retry next cycle (don't enter CLOSING with
                # no order to track, which wastes cycles).
                _log.error(
                    "[EXIT] %s: close order placement failed — will retry next cycle",
                    symbol,
                )
                if notify:
                    notify(
                        f"EXIT ORDER FAILED: {symbol} — close order "
                        f"placement failed (IB may be disconnected)",
                        symbol=symbol,
                    )
                # Don't set CLOSING — stay OPEN for immediate retry
                return False

            # ── Set CLOSING immediately (Bug Prevention #41) ────────
            # Race condition fix: if we wait until after wait_for_fill()
            # to set CLOSING, the orphan monitor thread can detect the
            # cancelled SL (line 1104 above) and place a REPLACEMENT
            # stop during the wait window (10-30s). For SHORT positions,
            # this means TWO BUY orders (close + replacement stop) sit
            # on IB overnight and both fill at market open, creating an
            # unwanted LONG position. Setting CLOSING here makes
            # bridge.is_open == False, which blocks orphan recovery.
            # v3.59.3 fix (TIT.MI phantom LONG incident 2026-02-19).
            bridge.orders.state = "CLOSING"
            bridge.orders.close_order_id = close_order_id
            if save_state:
                save_state()

            # ── Wait for fill confirmation (Bug Prevention #18) ────
            # Same pattern as entry (v3.39.6): confirm fill before
            # writing state to prevent phantom/zombie positions.
            fill_ok = order_manager.wait_for_fill(close_order_id, timeout=bracket_order_timeout)
            if not fill_ok:
                # Error 399 extra wait (Bug Prevention #25): repriced orders
                # stay alive at exchange with Submitted/PreSubmitted status.
                status_info = order_manager.get_order_status(close_order_id)
                if status_info and status_info.status in (
                    "Submitted",
                    "PreSubmitted",
                ):
                    _log.info(
                        "[EXIT] %s close order %s still %s -- waiting extra %ss for repriced fill",
                        symbol,
                        close_order_id,
                        status_info.status,
                        bracket_order_timeout,
                    )
                    fill_ok = order_manager.wait_for_fill(
                        close_order_id, timeout=bracket_order_timeout
                    )
            if fill_ok:
                # Use actual IB fill price for accurate P&L
                status_info = order_manager.get_order_status(close_order_id)
                if status_info and status_info.avg_fill_price and status_info.avg_fill_price > 0:
                    # IB returns fill price in native currency; convert to USD
                    # for consistent P&L (entry prices stored in USD). Bug fix v3.48.9.
                    actual_exit_price = get_price_in_usd(status_info.avg_fill_price, symbol)
                    _log.debug(
                        "[FX] %s exit: native_fill=%.4f → USD=%.4f (fx=%.6f)",
                        symbol,
                        status_info.avg_fill_price,
                        actual_exit_price,
                        get_fx_rate(symbol),
                    )
            else:
                # Order not filled -- market likely closed
                status_info = order_manager.get_order_status(close_order_id)
                status_str = status_info.status if status_info else "Unknown"
                _log.warning(
                    "[EXIT] %s close order %s NOT filled (status=%s) -- position stays in state",
                    symbol,
                    close_order_id,
                    status_str,
                )
                # CLOSING state + close_order_id already set above
                # (Bug Prevention #41). Just notify user.
                # Notify user that close is pending
                if notify:
                    notify(
                        f"CLOSE PENDING -- MKT {tif.value} "
                        f"order #{close_order_id} not yet filled "
                        f"(status: {status_str}). "
                        f"Will fill when market opens.",
                        notif_type="WARNING",
                        symbol=symbol,
                    )
                if log_decision:
                    log_decision(
                        "EXIT_PENDING",
                        symbol,
                        exit_reason,
                        details={
                            "order_id": close_order_id,
                            "status": status_str,
                            "tif": tif.value,
                        },
                    )
                return False

    # Commission (use actual fill price if available)
    exit_commission = calculate_commission(
        shares=pos.shares,
        price=actual_exit_price,
        symbol=symbol,
        schedule=config.commissions,
        leveraged_set=set(config.leveraged_etfs),
    )

    pnl = pos.get_pnl(actual_exit_price)
    net_pnl = pnl - pos.entry_commission - exit_commission
    pnl_pct = pos.get_pnl_pct(actual_exit_price)

    # Include exit price in MAE/MFE tracking (exit is a data point)
    pos.update_mae_mfe(actual_exit_price)

    # Create Trade record
    trade = Trade(
        symbol=symbol,
        direction=pos.direction,
        entry_price=pos.entry_price,
        exit_price=actual_exit_price,
        shares=pos.shares,
        pnl=net_pnl,
        pnl_pct=pnl_pct,
        exit_reason=exit_reason,
        entry_time=pos.entry_time,
        exit_time=datetime.now(tz=UTC),
        entry_commission=pos.entry_commission,
        exit_commission=exit_commission,
        signal_quality=pos.signal_quality,
        signal_score=pos.signal_score,
        signal_price=pos.signal_price,
        mae=pos.mae,
        mfe=pos.mfe,
        stop_loss=pos.stop_loss,
        target=pos.target,
        multiplier=pos.multiplier,
    )
    trades.append(trade)

    # Update cash (margin-aware for CFDs/futures, notional for stocks/crypto)
    # Bug Prevention #31, #32: margin instruments use margin + PnL, not notional
    if pos.margin_cost > 0:
        # Margin instrument: release margin + realized P&L
        d_sign = 1 if getattr(pos, "direction", "long").lower() == "long" else -1
        pnl_cash = pos.shares * (actual_exit_price - pos.entry_price) * pos.multiplier * d_sign
        state.cash += pos.margin_cost * pos.shares + pnl_cash - exit_commission
    elif getattr(pos, "direction", "long").lower() == "short":
        state.cash += (
            pos.shares * (2 * pos.entry_price - actual_exit_price) * pos.multiplier
            - exit_commission
        )
    else:
        state.cash += pos.shares * actual_exit_price * pos.multiplier - exit_commission
    state.total_commissions += exit_commission
    if recalculate_equity:
        recalculate_equity()

    # Update losses & cooling using time-windowed approach
    cd = config.cooldown
    is_eod = exit_reason.startswith("EOD")
    _lt = state.loss_times
    if is_eod or not cd.enabled:
        pass  # EOD exits are forced closures, not failures -- skip cooling
    elif net_pnl < cd.min_loss_dollars:
        # Loss exceeds threshold: record timestamp and check window
        now = datetime.now(tz=UTC)
        _lt.append(now)
        window_start = now - timedelta(hours=cd.loss_window_hours)
        _lt[:] = [t for t in _lt if (t if t.tzinfo else t.replace(tzinfo=UTC)) >= window_start]
        state.consecutive_losses = len(_lt)
        state.loss_times = _lt
        if state.consecutive_losses >= cd.consecutive_losses_threshold:
            state.cooling_until = datetime.now(tz=UTC) + timedelta(
                minutes=cd.cooldown_duration_minutes
            )
            _log.warning(
                "[COOLING] Activated: %d losses in %sh window > $%s -> %dmin pause",
                state.consecutive_losses,
                cd.loss_window_hours,
                cd.min_loss_dollars,
                cd.cooldown_duration_minutes,
            )
            if notify:
                notify(
                    f"COOLING ACTIVATED -- {state.consecutive_losses} losses "
                    f"in {cd.loss_window_hours}h -> {cd.cooldown_duration_minutes}min pause"
                )
            # Clear after triggering
            state.loss_times = []
    # Wins don't clear loss_times — time window handles expiration

    # Track recently closed
    recently_closed[symbol] = datetime.now(tz=UTC)

    # Remove position
    bridge.orders.state = "CLOSED"
    del positions[symbol]

    if log_decision:
        log_decision(
            "EXIT",
            symbol,
            exit_reason,
            details={
                "exit_price": round(actual_exit_price, 2),
                "pnl": round(net_pnl, 2),
                "pnl_pct": round(pnl_pct, 2),
            },
        )

    _log.info(
        "EXIT: %s @ $%.2f (%s) P&L: $%+.2f (%+.1f%%)",
        symbol,
        actual_exit_price,
        exit_reason,
        net_pnl,
        pnl_pct,
    )

    # Telegram notification
    if notify_exit:
        notify_exit(
            symbol=symbol,
            pnl=net_pnl,
            pnl_pct=pnl_pct,
            reason=exit_reason,
            entry_price=pos.entry_price,
            exit_price=actual_exit_price,
            direction=pos.direction,
            entry_time=(pos.entry_time.isoformat() if pos.entry_time else ""),
        )

    if save_state:
        save_state()
    return True


# =========================================================================
# COMPLETE CLOSING EXIT
# =========================================================================


def complete_closing_exit(
    bridge: IBPositionBridge,
    exit_price: float,
    *,
    # State containers
    positions: dict[str, IBPositionBridge],
    trades: list[Trade],
    recently_closed: dict[str, datetime],
    state: TraderState,
    # Config
    config: TradingConfig,
    portfolio_name: str,  # noqa: ARG001
    # Callbacks
    recalculate_equity: _RecalcEquityFn | None = None,
    save_state: _SaveStateFn | None = None,
    notify_exit: _NotifyExitFn | None = None,
    log: logging.Logger | None = None,
) -> None:
    """Complete a CLOSING position exit after fill confirmation.

    This handles the bookkeeping portion of :func:`execute_full_exit`
    for positions whose close order was submitted in a previous cycle
    and has now been confirmed as filled.

    The caller is responsible for converting IB fill prices to USD
    before calling this function (Bug Prevention #40).

    Args:
        bridge: Position bridge in CLOSING state.
        exit_price: Exit price in USD (caller handles currency conversion).
        positions: Open positions dict (position removed on success).
        trades: Trade history list (appended).
        recently_closed: Recently closed dict (mutated).
        state: TraderState holding mutable financial state.
        config: Frozen TradingConfig.
        portfolio_name: Active portfolio name (informational).
        recalculate_equity: Equity recalculation callback.
        save_state: Persist state callback.
        notify_exit: Exit notification callback.
        log: Logger instance.
    """
    _log = log or logger
    pos = bridge.position
    symbol = pos.symbol

    # exit_price is already in USD (caller converts at the source — Bug Prevention #40)
    actual_exit_price = exit_price

    exit_commission = calculate_commission(
        shares=pos.shares,
        price=actual_exit_price,
        symbol=symbol,
        schedule=config.commissions,
        leveraged_set=set(config.leveraged_etfs),
    )

    pnl = pos.get_pnl(actual_exit_price)
    net_pnl = pnl - pos.entry_commission - exit_commission
    pnl_pct = pos.get_pnl_pct(actual_exit_price)

    # Include exit price in MAE/MFE tracking (exit is a data point)
    pos.update_mae_mfe(actual_exit_price)

    trade = Trade(
        symbol=symbol,
        direction=pos.direction,
        entry_price=pos.entry_price,
        exit_price=actual_exit_price,
        shares=pos.shares,
        pnl=net_pnl,
        pnl_pct=pnl_pct,
        exit_reason="CLOSING_FILLED",
        entry_time=pos.entry_time,
        exit_time=datetime.now(tz=UTC),
        entry_commission=pos.entry_commission,
        exit_commission=exit_commission,
        signal_quality=pos.signal_quality,
        signal_score=pos.signal_score,
        signal_price=pos.signal_price,
        mae=pos.mae,
        mfe=pos.mfe,
        stop_loss=pos.stop_loss,
        target=pos.target,
        multiplier=pos.multiplier,
    )
    trades.append(trade)

    # Update cash (margin-aware — Bug Prevention #31, #32)
    if pos.margin_cost > 0:
        d_sign = 1 if getattr(pos, "direction", "long").lower() == "long" else -1
        pnl_cash = pos.shares * (actual_exit_price - pos.entry_price) * pos.multiplier * d_sign
        state.cash += pos.margin_cost * pos.shares + pnl_cash - exit_commission
    elif getattr(pos, "direction", "long").lower() == "short":
        state.cash += (
            pos.shares * (2 * pos.entry_price - actual_exit_price) * pos.multiplier
            - exit_commission
        )
    else:
        state.cash += pos.shares * actual_exit_price * pos.multiplier - exit_commission
    state.total_commissions += exit_commission
    if recalculate_equity:
        recalculate_equity()

    recently_closed[symbol] = datetime.now(tz=UTC)
    bridge.orders.state = "CLOSED"
    del positions[symbol]

    _log.info(
        "CLOSING FILLED: %s @ $%.2f P&L: $%+.2f (%+.1f%%)",
        symbol,
        actual_exit_price,
        net_pnl,
        pnl_pct,
    )

    if notify_exit:
        notify_exit(
            symbol=symbol,
            pnl=net_pnl,
            pnl_pct=pnl_pct,
            reason="CLOSING_FILLED",
            entry_price=pos.entry_price,
            exit_price=actual_exit_price,
            direction=pos.direction,
            entry_time=(pos.entry_time.isoformat() if pos.entry_time else ""),
        )

    if save_state:
        save_state()


# =========================================================================
# EXECUTE PARTIAL EXIT
# =========================================================================


def execute_partial_exit(
    bridge: IBPositionBridge,
    decision: ExitDecision,
    current_price: float,
    *,
    # State containers
    positions: dict[str, IBPositionBridge],  # noqa: ARG001
    trades: list[Trade],
    state: TraderState,
    # Config
    config: TradingConfig,
    portfolio_name: str,  # noqa: ARG001
    # Callbacks
    get_contract: _GetContractFn | None = None,
    save_state: _SaveStateFn | None = None,
    notify: _NotifyFn | None = None,
    notify_partial_exit: _NotifyPartialExitFn | None = None,
    recalculate_equity: _RecalcEquityFn | None = None,
    # Dependencies
    order_manager: OrderManager | None = None,
    dry_run: bool = False,
    bracket_order_timeout: float = 30.0,
    log: logging.Logger | None = None,
) -> None:
    """Execute partial exit (SMART A1: 50% at threshold).

    Bug Prevention #27: Waits for fill confirmation before reducing
    ``pos.shares`` to prevent phantom partial exits.

    Bug Prevention #32: Uses margin_cost for cash calculation on margin
    instruments (CFDs, futures, forex).

    Args:
        bridge: Position bridge to partially close.
        decision: ExitDecision from ``check_smart_partial_exit()``.
        current_price: Current market price.
        positions: Open positions dict (not removed — just shares reduced).
        trades: Trade history list (partial trade appended).
        state: TraderState holding mutable financial state.
        config: Frozen TradingConfig.
        portfolio_name: Active portfolio name (informational).
        get_contract: ``(symbol) -> contract | None`` callback.
        save_state: Persist state callback.
        notify_partial_exit: Partial exit notification callback.
        recalculate_equity: Equity recalculation callback.
        order_manager: IB OrderManager.
        dry_run: Skip IB order placement.
        bracket_order_timeout: Timeout for IB fill confirmation.
        log: Logger instance.
    """
    _log = log or logger
    pos = bridge.position
    symbol = pos.symbol
    partial_shares = decision.partial_shares

    if partial_shares <= 0:
        return

    # Bug Prevention #21: IB requires integer totalQuantity for non-crypto.
    # exit_engine calculates shares * fraction → float (e.g. 489*0.5=244.5).
    # Only spot crypto keeps decimals.
    is_spot = is_crypto(symbol) and not is_crypto_futures(symbol)
    if not is_spot:
        partial_shares = int(partial_shares)
        if partial_shares <= 0:
            return

    exit_price = decision.exit_price or current_price

    # Place partial close order
    if not dry_run and order_manager:
        contract = get_contract(symbol) if get_contract else None
        if contract:
            close_action = "SELL" if pos.direction == "long" else "BUY"
            # IB spot crypto BUY MKT requires cashQty (closing short)
            cash_qty = None
            if is_spot and close_action == "BUY":
                cash_qty = round(partial_shares * exit_price * 1.05, 2)  # 5% slippage buffer
            close_req = OrderRequest(
                contract=contract,
                action=close_action,
                quantity=partial_shares,
                order_type=OrderType.MARKET,
                cash_qty=cash_qty,
                time_in_force=(TimeInForce.GTC if is_spot else TimeInForce.DAY),
            )
            close_order_id = order_manager.create_order(close_req)

            if not close_order_id:
                _log.error(
                    "[PARTIAL] %s close order placement failed -- deferring to next cycle",
                    symbol,
                )
                if notify:
                    notify(
                        f"PARTIAL EXIT FAILED: {symbol} — close order "
                        f"placement failed (IB may be disconnected)",
                        symbol=symbol,
                    )
                return

            # ── Wait for fill confirmation (Bug Prevention #27) ───
            # Same pattern as _execute_full_exit(): confirm fill before
            # updating shares/state to prevent phantom partial exits.
            fill_ok = order_manager.wait_for_fill(close_order_id, timeout=bracket_order_timeout)

            # Handle repriced orders (Error 399): order still live
            # Bug Prevention #25
            if not fill_ok:
                status_info = order_manager.get_order_status(close_order_id)
                status_str = status_info.status if status_info else "Unknown"
                if status_str in ("Submitted", "PreSubmitted"):
                    _log.warning(
                        "PARTIAL WAIT: %s order %s still %s -- "
                        "waiting %ds more (repricing/slow fill)",
                        symbol,
                        close_order_id,
                        status_str,
                        bracket_order_timeout,
                    )
                    fill_ok = order_manager.wait_for_fill(
                        close_order_id,
                        timeout=bracket_order_timeout,
                    )

            if not fill_ok:
                status_info = order_manager.get_order_status(close_order_id)
                status_str = status_info.status if status_info else "Unknown"
                _log.warning(
                    "[PARTIAL] %s close order %s NOT filled "
                    "(status=%s) -- skipping state update, "
                    "deferring to next cycle",
                    symbol,
                    close_order_id,
                    status_str,
                )
                # Cancel unfilled order to avoid double fills later
                try:
                    order_manager.cancel_order(close_order_id)
                except Exception:
                    _log.warning(
                        "Failed to cancel unfilled partial exit order %s",
                        close_order_id,
                        exc_info=True,
                    )
                return

            # Fill confirmed -- use actual IB fill price for accuracy
            actual_exit_price = exit_price
            status_info = order_manager.get_order_status(close_order_id)
            if status_info and status_info.avg_fill_price and status_info.avg_fill_price > 0:
                # IB returns fill price in native currency; convert to USD
                # for consistent P&L (entry prices stored in USD). Bug fix v3.48.9.
                actual_exit_price = get_price_in_usd(status_info.avg_fill_price, symbol)
                _log.debug(
                    "[FX] %s partial exit: native_fill=%.4f → USD=%.4f (fx=%.6f)",
                    symbol,
                    status_info.avg_fill_price,
                    actual_exit_price,
                    get_fx_rate(symbol),
                )
            exit_price = actual_exit_price

            # Modify SL/TP quantity for remaining shares (stocks + crypto futures)
            # Spot crypto has no IB stop/TP orders to modify
            if not is_spot:
                remaining = pos.shares - partial_shares
                if bridge.orders.sl_order_id:
                    order_manager.modify_order(bridge.orders.sl_order_id, new_quantity=remaining)
                if bridge.orders.tp_order_id:
                    order_manager.modify_order(bridge.orders.tp_order_id, new_quantity=remaining)

    # Commission
    exit_commission = calculate_commission(
        shares=partial_shares,
        price=exit_price,
        symbol=symbol,
        schedule=config.commissions,
        leveraged_set=set(config.leveraged_etfs),
    )

    pnl = pos.get_pnl(exit_price) * (partial_shares / pos.shares)
    net_pnl = pnl - exit_commission
    pnl_pct = pos.get_pnl_pct(exit_price)

    # Record partial trade
    trade = Trade(
        symbol=symbol,
        direction=pos.direction,
        entry_price=pos.entry_price,
        exit_price=exit_price,
        shares=partial_shares,
        pnl=net_pnl,
        pnl_pct=pnl_pct,
        exit_reason="PARTIAL_PROFIT",
        entry_time=pos.entry_time,
        exit_time=datetime.now(tz=UTC),
        entry_commission=pos.entry_commission,
        exit_commission=exit_commission,
        signal_quality=pos.signal_quality,
        signal_score=pos.signal_score,
        signal_price=pos.signal_price,
        stop_loss=pos.stop_loss,
        target=pos.target,
        is_partial=True,
    )
    trades.append(trade)

    # Update position
    pos.shares -= partial_shares
    pos.partial_exit_done = True
    # Margin-aware cash (Bug Prevention #32)
    if pos.margin_cost > 0:
        d_sign = 1 if getattr(pos, "direction", "long").lower() == "long" else -1
        pnl_cash = partial_shares * (exit_price - pos.entry_price) * pos.multiplier * d_sign
        state.cash += pos.margin_cost * partial_shares + pnl_cash - exit_commission
    elif getattr(pos, "direction", "long").lower() == "short":
        state.cash += (
            partial_shares * (2 * pos.entry_price - exit_price) * pos.multiplier - exit_commission
        )
    else:
        state.cash += partial_shares * exit_price * pos.multiplier - exit_commission
    state.total_commissions += exit_commission
    if recalculate_equity:
        recalculate_equity()

    bridge.orders.state = "PARTIAL"

    _log.info(
        "PARTIAL EXIT: %s x%.4f @ $%.2f P&L: $%+.2f (remaining: %.4f)",
        symbol,
        partial_shares,
        exit_price,
        net_pnl,
        pos.shares,
    )

    # Telegram notification
    # pos.shares was already reduced above, so reconstruct original
    original_shares = pos.shares + partial_shares
    shares_closed_pct = (partial_shares / original_shares) * 100 if original_shares > 0 else 50.0
    if notify_partial_exit:
        notify_partial_exit(
            symbol=symbol,
            pnl_pct=pnl_pct,
            shares_closed_pct=shares_closed_pct,
            pnl=net_pnl,
        )

    if save_state:
        save_state()


# =========================================================================
# ROLL FUTURES POSITION
# =========================================================================


def roll_futures_position(
    bridge: IBPositionBridge,
    next_month: str,
    *,
    # State containers
    positions: dict[str, IBPositionBridge],  # noqa: ARG001
    config: TradingConfig,  # noqa: ARG001
    portfolio_name: str,  # noqa: ARG001
    # Callbacks
    get_current_price: _GetCurrentPriceFn | None = None,
    get_contract: _GetContractFn | None = None,
    save_state: _SaveStateFn | None = None,
    notify: _NotifyFn | None = None,
    # Dependencies
    order_manager: OrderManager | None = None,
    order_monitor: OrderMonitor | None = None,
    contract_cache: dict[str, object] | None = None,
    dry_run: bool = False,
    bracket_order_timeout: float = 30.0,
    log: logging.Logger | None = None,
) -> None:
    """Roll a futures position to the next contract month.

    Closes the current contract and reopens in the next month at market
    price. The position retains its original entry stats (entry_price,
    stop_loss, etc.) but updates ``contract_month`` and gets a new IB
    order set.

    Currency conversion (Bug Prevention #28): converts USD stop/target
    to native currency for IB bracket orders.

    Args:
        bridge: Position bridge to roll.
        next_month: Target contract month (e.g. "202604").
        positions: Open positions dict (for contract cache invalidation).
        config: Frozen TradingConfig.
        portfolio_name: Active portfolio name (informational).
        get_current_price: ``(symbol) -> float`` callback.
        get_contract: ``(symbol) -> contract | None`` callback.
        save_state: Persist state callback.
        notify: System notification callback.
        order_manager: IB OrderManager.
        order_monitor: IB OrderMonitor.
        contract_cache: Mutable contract cache dict.
        dry_run: Skip IB order placement.
        bracket_order_timeout: Timeout for IB fill confirmation.
        log: Logger instance.
    """
    _log = log or logger
    pos = bridge.position
    symbol = pos.symbol

    if get_current_price is None:
        _log.warning("[ROLL] %s: No price callback, deferring roll", symbol)
        return
    current_price = get_current_price(symbol)
    if current_price <= 0:
        _log.warning("[ROLL] %s: Cannot get price, deferring roll", symbol)
        return

    # Step 1: Close the old contract
    if not dry_run and order_manager:
        # Cancel existing bracket orders
        if bridge.orders.sl_order_id:
            if order_monitor:
                order_monitor.untrack(bridge.orders.sl_order_id)
            order_manager.cancel_order(bridge.orders.sl_order_id)
        if bridge.orders.tp_order_id:
            order_manager.cancel_order(bridge.orders.tp_order_id)

        # Close position on old contract
        contract = get_contract(symbol) if get_contract else None
        if contract:
            close_action = "SELL" if pos.direction == "long" else "BUY"
            # Bug Prevention #21: futures always use integer contracts
            roll_close_qty = int(pos.shares)
            close_req = OrderRequest(
                contract=contract,
                action=close_action,
                quantity=roll_close_qty,
                order_type=OrderType.MARKET,
                time_in_force=TimeInForce.DAY,
            )
            close_id = order_manager.create_order(close_req)
            if close_id:
                fill_ok = order_manager.wait_for_fill(close_id, timeout=bracket_order_timeout)
                if not fill_ok:
                    _log.error(
                        "[ROLL] %s: Close order %s NOT filled -- "
                        "aborting roll to prevent double position",
                        symbol,
                        close_id,
                    )
                    if notify:
                        notify(
                            f"ROLL ABORTED -- close order #{close_id} "
                            f"not filled. Manual intervention required.",
                            notif_type="WARNING",
                            symbol=symbol,
                        )
                    return
        else:
            _log.error("[ROLL] %s: No contract for close — aborting roll", symbol)
            return

    # Step 2: Invalidate contract cache (new month = new contract)
    if contract_cache is not None:
        contract_cache.pop(symbol, None)

    # Step 3: Update position to new contract month
    old_month = pos.contract_month
    pos.contract_month = next_month

    # Step 4: Reopen on the new contract
    if not dry_run and order_manager:
        contract = get_contract(symbol) if get_contract else None
        if contract is None:
            _log.error("[ROLL] %s: Failed to create contract for %s", symbol, next_month)
            return

        action = "BUY" if pos.direction == "long" else "SELL"
        # Bug Prevention #21: futures always use integer contracts
        roll_reopen_qty = int(pos.shares)
        # Convert USD prices to native currency for IB bracket (Bug Prevention #28)
        # Round to tick size to avoid Error 110 (min price variation)
        ib_stop = get_usd_to_native(pos.stop_loss, symbol)
        tick = get_tick_size(symbol, ib_stop)
        ib_stop = round_to_tick_size(ib_stop, tick_size=tick) or ib_stop
        ib_target = get_usd_to_native(pos.target, symbol)
        tick_tp = get_tick_size(symbol, ib_target)
        ib_target = round_to_tick_size(ib_target, tick_size=tick_tp) or ib_target
        order_req = OrderRequest(
            contract=contract,
            action=action,
            quantity=roll_reopen_qty,
            order_type=OrderType.MARKET,
            stop_loss=ib_stop,
            take_profit=ib_target,
            time_in_force=TimeInForce.DAY,
            symbol=symbol,
        )
        parent_id = order_manager.create_order(order_req)
        if parent_id:
            fill_ok = order_manager.wait_for_fill(parent_id, timeout=bracket_order_timeout)
            if fill_ok:
                bracket = order_manager.wait_for_bracket_ids(
                    parent_id, timeout=bracket_order_timeout
                )
                bridge.orders.parent_order_id = parent_id
                bridge.orders.sl_order_id = bracket.get("sl_order_id")
                bridge.orders.tp_order_id = bracket.get("tp_order_id")
                bridge.orders.state = "OPEN"

                if bridge.orders.sl_order_id and order_monitor:
                    order_monitor.track(bridge.orders.sl_order_id, symbol)

                _log.info(
                    "[ROLL] %s: Rolled %s -> %s (parent=%s, sl=%s)",
                    symbol,
                    old_month,
                    next_month,
                    parent_id,
                    bridge.orders.sl_order_id,
                )
            else:
                _log.error("[ROLL] %s: New contract fill failed", symbol)
                if notify:
                    notify(
                        f"ROLL FAILED: {symbol} — new contract fill "
                        f"failed ({old_month} -> {next_month})",
                        symbol=symbol,
                    )
        else:
            _log.error("[ROLL] %s: New order placement failed", symbol)
            if notify:
                notify(
                    f"ROLL FAILED: {symbol} — order placement failed ({old_month} -> {next_month})",
                    symbol=symbol,
                )

    if notify:
        notify(f"ROLL {symbol}: {old_month} -> {next_month} ({pos.shares:.0f} contracts)")
    if save_state:
        save_state()


# =========================================================================
# PLACE PROTECTIVE STOP
# =========================================================================


def place_protective_stop(
    symbol: str,
    direction: str,
    shares: float,
    stop_price: float,
    *,
    order_manager: OrderManager | None = None,
    connector: IBKRConnector | None = None,
    contract_cache: dict[str, object] | None = None,
    dry_run: bool = False,
    log: logging.Logger | None = None,
) -> int | None:
    """Place a standalone protective stop order (recovery).

    Used when a position has no stop order (e.g. after IB reconnection)
    or when the existing stop order needs replacement after repeated
    modification failures.

    Currency conversion (Bug Prevention #28): converts USD stop price
    to native currency before IB placement.

    Args:
        symbol: Trading symbol.
        direction: Position direction (``"long"`` or ``"short"``).
        shares: Number of shares/contracts.
        stop_price: Stop price in USD.
        order_manager: IB OrderManager for order creation.
        connector: IB connector for contract creation.
        contract_cache: Mutable contract cache dict.
        dry_run: If True, return None without placing.
        log: Logger instance.

    Returns:
        New order ID on success, None on failure or dry-run.
    """
    _log = log or logger

    if dry_run or not order_manager:
        return None

    # Get or create contract (uses cache)
    contract = None
    if contract_cache is not None and symbol in contract_cache:
        contract = contract_cache[symbol]
    elif connector:
        contract = create_ib_contract(symbol, connector)
        if contract and contract_cache is not None:
            contract_cache[symbol] = contract

    if not contract:
        _log.error("[PROTECT] No contract for %s", symbol)
        return None

    action = "SELL" if direction == "long" else "BUY"
    is_spot = is_crypto(symbol) and not is_crypto_futures(symbol)
    # GTC for spot crypto (no brackets) and futures (stops must survive sessions;
    # DAY stops rejected after pit close — M5 fix for MCL-FUT Error 110).
    tif = TimeInForce.GTC if is_spot or is_futures(symbol) else TimeInForce.DAY

    # IB spot crypto: max 8 decimal places (Error 10286 prevention)
    qty = round(shares, 8) if is_spot else shares

    # Convert USD stop to native currency for IB (Bug Prevention #28)
    # Round to tick size to avoid Error 110 (min price variation)
    ib_stop = get_usd_to_native(stop_price, symbol)
    tick = get_tick_size(symbol, ib_stop)
    ib_stop = round_to_tick_size(ib_stop, tick_size=tick) or ib_stop
    _log.debug(
        "[FX] %s: USD stop=%.4f → native=%.4f (fx=%.6f, tick=%.6f)",
        symbol,
        stop_price,
        ib_stop,
        get_fx_rate(symbol),
        tick,
    )

    order_req = OrderRequest(
        contract=contract,
        action=action,
        quantity=qty,
        order_type=OrderType.STOP,
        stop_price=ib_stop,
        time_in_force=tif,
        symbol=symbol,
    )

    order_id = order_manager.create_order(order_req)
    if order_id:
        _log.info(
            "[PROTECT] Placed protective stop for %s: ID=%s @ $%.2f",
            symbol,
            order_id,
            stop_price,
        )
    else:
        _log.error("[PROTECT] FAILED to place stop for %s", symbol)
    return order_id
