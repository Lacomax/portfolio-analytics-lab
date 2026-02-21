"""
IB Live V4 Reconciliation — Standalone Functions
==================================================

Extracted from IBLiveTraderV4 methods (ib_live_v4.py):
  - _import_ib_position  (line 2519) -> import_ib_position
  - _periodic_reconciliation (line 2668) -> periodic_reconciliation

Each function takes explicit parameters instead of ``self``, making them
testable without instantiating the full trader class.

Key design notes:
  - ``import_ib_position`` handles futures/forex/CFD margin calculation
    (bug prevention #32: ``_import_ib_position`` must set margin_cost
    and multiplier from registry).
  - ``periodic_reconciliation`` uses ``positions_lock`` for thread safety
    and tracks consecutive mismatches via ``recon_missing_counts`` dict.
  - Protective stop placement is inlined for stocks/crypto-futures;
    spot crypto uses software-managed stops (no IB bracket orders).

Created: 2026-02-11
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

from src.calendar.trading_calendar import TradingCalendar
from src.core.commission import calculate_commission
from src.core.symbol_registry import (
    get_cfd_spec,
    get_contract_spec,
    get_fx_rate,
    get_price_in_usd,
    get_usd_to_native,
    is_cfd_index,
    is_crypto,
    is_crypto_futures,
    is_futures,
    parse_symbol,
)
from src.core.trading_config import TradingConfig
from src.core.types import Position, Trade
from src.ibkr.orders import (
    OrderManager,
    OrderRequest,
    OrderType,
    TimeInForce,
    get_tick_size,
    round_to_tick_size,
)
from src.ibkr.position_bridge import IBOrderState, IBPositionBridge

from .helpers import (
    calculate_atr,
    get_contract,
    get_timeframe,
    ib_symbol_to_yahoo,
)

if TYPE_CHECKING:
    from src.ibkr.connector import IBKRConnector
    from src.ibkr.order_monitor import OrderMonitor

logger = logging.getLogger(__name__)

# ── Import position defaults (ATR-based stop/target) ────────────────────
IMPORT_STOP_ATR_MULT = 2.0  # Stop = 2x ATR from entry
IMPORT_TARGET_ATR_MULT = 3.0  # Target = 3x ATR from entry (matches NORMAL_VOL)
IMPORT_FALLBACK_PCT = 0.05  # 5% fallback when ATR unavailable


# =========================================================================
# PLACE PROTECTIVE STOP (internal helper)
# =========================================================================


def _place_protective_stop(
    symbol: str,
    direction: str,
    shares: float,
    stop_price: float,
    order_manager: OrderManager | None,
    contract_cache: dict[str, Any],
    connector: IBKRConnector | None,
    *,
    dry_run: bool = False,
    log: logging.Logger | None = None,
) -> int | None:
    """Place a standalone protective stop order.

    Returns the new order ID, or None on failure.

    For spot crypto, the caller should NOT call this function; spot crypto
    uses software-managed stops (IB Error 10292 prevention).

    Args:
        symbol: Yahoo-format symbol (e.g. "AAPL", "MES", "BTC-USD").
        direction: ``"long"`` or ``"short"``.
        shares: Position size (contracts / shares).
        stop_price: Stop price in USD.
        order_manager: IB OrderManager instance (or None in dry-run).
        contract_cache: Mutable dict of symbol -> IB contract.
        connector: Connected IBKRConnector (for contract creation).
        dry_run: If True, skip order placement.
        log: Logger instance (falls back to module logger).

    Returns:
        IB order ID for the stop order, or None if placement failed or
        skipped (dry-run / no order_manager).
    """
    _log = log or logger
    if dry_run or not order_manager:
        return None

    contract = get_contract(symbol, contract_cache, connector, _log)
    if not contract:
        return None

    action = "SELL" if direction == "long" else "BUY"
    is_spot = is_crypto(symbol) and not is_crypto_futures(symbol)
    tif = TimeInForce.GTC if is_spot else TimeInForce.DAY

    # IB spot crypto: max 8 decimal places (Error 10286 prevention)
    qty = round(shares, 8) if is_spot else shares

    # Convert USD stop to native currency for IB (bug prevention #28)
    # Round to tick size to avoid Error 110 (min price variation)
    ib_stop = get_usd_to_native(stop_price, symbol)
    tick = get_tick_size(symbol, ib_stop)
    ib_stop = round_to_tick_size(ib_stop, tick_size=tick) or ib_stop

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


# =========================================================================
# IMPORT IB POSITION
# =========================================================================


def import_ib_position(
    yahoo_sym: str,
    pos_data: dict[str, Any],
    positions: dict[str, IBPositionBridge],
    trades: list[Trade],
    equity: float,
    cash: float,
    config: TradingConfig,
    connector: IBKRConnector | None,
    order_manager: OrderManager | None,
    contract_cache: dict[str, Any],
    price_fetcher: Any | None,
    portfolio_name: str,
    notify_fn: Callable[[str], None],
    log: logging.Logger | None = None,
    *,
    data_fetcher: Any | None = None,
    validated_symbols: dict[str, str] | None = None,
    order_monitor: OrderMonitor | None = None,
    dry_run: bool = False,
    save_state_fn: Callable[[], None] | None = None,
    log_decision_fn: Callable[[str, str, str], None] | None = None,
    total_commissions: float = 0.0,
    recalculate_equity_fn: Callable[[], None] | None = None,
) -> tuple[float, float, float]:
    """Import an untracked IB position into the bot's state.

    Creates a ``Position`` + ``IBPositionBridge`` with a conservative stop
    loss. For stocks and crypto futures, places a protective IB stop order.
    For spot crypto, uses software-managed stops.

    This function mutates ``positions`` in place (adds the new bridge) and
    returns updated ``(equity, cash, total_commissions)`` scalars so the
    caller can update its own state.

    Args:
        yahoo_sym: Yahoo-format symbol (e.g. ``"ENEL.MI"``).
        pos_data: IB position data dict with ``'position'``, ``'avg_cost'``, etc.
        positions: Mutable dict of symbol -> IBPositionBridge.
        trades: Trade history list (not modified here, kept for API symmetry).
        equity: Current equity value.
        cash: Current cash value.
        config: Frozen TradingConfig (for commissions, leveraged_etfs, met_futures).
        connector: Connected IBKRConnector (or None for dry-run).
        order_manager: IB OrderManager (or None for dry-run).
        contract_cache: Mutable dict of symbol -> IB contract.
        price_fetcher: Object with ``get_price(symbol)`` method (or None).
        portfolio_name: Portfolio name for notifications/logging.
        notify_fn: Callable that sends a system notification string.
        log: Logger instance (falls back to module logger).
        data_fetcher: Optional HybridFetcher for ATR calculation.
        validated_symbols: Dict of symbol -> timeframe (for ATR timeframe lookup).
        order_monitor: Optional OrderMonitor for stop tracking.
        dry_run: If True, skip IB order placement.
        save_state_fn: Optional callback to persist state after import.
        log_decision_fn: Optional callback ``(dtype, symbol, reason)`` for
            decisions JSONL log.
        total_commissions: Current cumulative commissions (will be updated).
        recalculate_equity_fn: Optional callback to recalculate equity
            after modifying positions and cash. If provided, the returned
            equity/cash values are informational only (the callback
            modifies the caller's state directly).

    Returns:
        Tuple of ``(equity, cash, total_commissions)`` reflecting the
        updated values after the import. If ``recalculate_equity_fn`` is
        provided, equity is recalculated via the callback and the returned
        equity value is the pre-callback estimate.
    """
    _log = log or logger

    ib_qty = pos_data.get("position", 0)
    if ib_qty == 0:
        return equity, cash, total_commissions

    direction = "long" if ib_qty > 0 else "short"
    shares = abs(ib_qty)
    avg_cost_native = pos_data.get("avg_cost", 0)
    if avg_cost_native <= 0:
        _log.warning("[IMPORT] %s: avg_cost=0, cannot import", yahoo_sym)
        return equity, cash, total_commissions

    # IB-2: Check if market is open for this symbol (skip import if closed).
    # This prevents importing positions that can't be closed immediately
    # due to market hours (e.g. TIT.MI at 17:40 when .MI closes at 17:30).
    # Exception: Crypto and CFDs trade extended hours or 24/7, so they're exempt.
    is_spot_crypto = is_crypto(yahoo_sym) and not is_crypto_futures(yahoo_sym)
    if not is_spot_crypto and not is_cfd_index(yahoo_sym):
        calendar = TradingCalendar()
        if not calendar.is_market_open(yahoo_sym):
            _log.warning(
                "[IMPORT] Skipping %s — market closed. Position will be imported "
                "on next cycle when market reopens.",
                yahoo_sym,
            )
            return equity, cash, total_commissions

    # Bug prevention #66: IB reports .L stocks in GBP (pounds) but
    # get_price_in_usd() expects Yahoo convention (GBp = pence).
    # Must multiply by 100 to align before USD conversion.
    ib_currency = pos_data.get("currency", "")
    if ib_currency == "GBP" and yahoo_sym.endswith(".L"):
        avg_cost_native *= 100  # GBP pounds -> GBp pence
        _log.info(
            "[IMPORT] %s: IB currency=GBP, Yahoo uses pence → "
            "adjusted avg_cost %.2f GBP -> %.2f GBp",
            yahoo_sym,
            avg_cost_native / 100,
            avg_cost_native,
        )

    # Convert IB's avg_cost from native currency to USD (bug prevention #37).
    # IB reports avg_cost in the contract's trading currency (JPY for IBJP225-CFD,
    # EUR for IBDE40-CFD, etc.). All internal prices must be USD to match
    # entry_executor.py and equity recalculation.
    raw_avg_cost = avg_cost_native  # Save for error message
    avg_cost = get_price_in_usd(avg_cost_native, yahoo_sym)
    if avg_cost <= 0:
        _log.warning(
            "[IMPORT] %s: FX conversion to USD failed (native=%.2f)",
            yahoo_sym,
            avg_cost_native,
        )
        return equity, cash, total_commissions
    fx_rate = get_fx_rate(yahoo_sym)
    if fx_rate != 1.0:
        _log.info(
            "[IMPORT] %s: converted %.2f native -> $%.2f USD (fx=%.6f)",
            yahoo_sym,
            avg_cost_native,
            avg_cost,
            fx_rate,
        )

    # Sanity: verify converted price is reasonable (Bug Prevention #40)
    if avg_cost > 150_000 or avg_cost < 0.001:
        _log.error(
            "[IMPORT] %s converted price $%.4f is out of range — "
            "possible FX rate failure (raw avg_cost=%.4f, fx=%.6f). Skipping import.",
            yahoo_sym,
            avg_cost,
            raw_avg_cost,
            fx_rate,
        )
        return equity, cash, total_commissions

    # Calculate stop loss and target using ATR if available, else 5% fallback.
    # ATR comes from Yahoo OHLCV (native currency), so convert to USD.
    atr = 0.0
    try:
        if data_fetcher:
            tf = get_timeframe(yahoo_sym, validated_symbols)
            period = "60d" if tf in ("4h", "1h") else "5d"
            batch = data_fetcher.fetch_batch([yahoo_sym], interval=tf, period=period)
            df = batch.get(yahoo_sym)
            if df is None or len(df) == 0:
                _log.warning(
                    "[IMPORT] %s: No OHLCV data for ATR — using fallback stop",
                    yahoo_sym,
                )
            else:
                atr_native = calculate_atr(df)
                if atr_native > 0:
                    atr = atr_native * fx_rate  # Convert ATR to USD
    except Exception as e:
        _log.debug("[IMPORT] ATR fetch failed for %s: %s", yahoo_sym, e)

    if atr > 0:
        if direction == "long":
            stop_loss = avg_cost - IMPORT_STOP_ATR_MULT * atr
            target = avg_cost + IMPORT_TARGET_ATR_MULT * atr
        else:
            stop_loss = avg_cost + IMPORT_STOP_ATR_MULT * atr
            target = avg_cost - IMPORT_TARGET_ATR_MULT * atr
    else:
        if direction == "long":
            stop_loss = avg_cost * (1 - IMPORT_FALLBACK_PCT)
            target = avg_cost * (1 + IMPORT_FALLBACK_PCT)
        else:
            stop_loss = avg_cost * (1 + IMPORT_FALLBACK_PCT)
            target = avg_cost * (1 - IMPORT_FALLBACK_PCT)

    # Commission estimate
    commission = calculate_commission(
        shares=shares,
        price=avg_cost,
        symbol=yahoo_sym,
        schedule=config.commissions,
        leveraged_set=set(config.leveraged_etfs),
    )

    # Determine margin_cost and multiplier for margin instruments
    # (bug prevention #32: import must set margin_cost and multiplier from registry)
    margin_cost_unit = 0.0
    multiplier = 1.0
    if is_cfd_index(yahoo_sym):
        _cfd_imp = get_cfd_spec(yahoo_sym)
        if (
            _cfd_imp
            and _cfd_imp.multiplier is not None
            and _cfd_imp.margin_pct is not None
        ):
            margin_cost_unit = (
                avg_cost * _cfd_imp.multiplier * (_cfd_imp.margin_pct / 100)
            )
            multiplier = _cfd_imp.multiplier
    elif is_futures(yahoo_sym):
        if is_crypto_futures(yahoo_sym):
            margin_cost_unit = config.met_futures.margin_per_contract
            multiplier = config.met_futures.multiplier
        else:
            _fs_imp = get_contract_spec(yahoo_sym)
            if (
                _fs_imp
                and _fs_imp.margin_per_contract is not None
                and _fs_imp.multiplier is not None
            ):
                margin_cost_unit = _fs_imp.margin_per_contract
                multiplier = _fs_imp.multiplier

    # Bug prevention #40: IB's avgCost for futures = price × multiplier.
    # We store entry_price as per-unit price (matching Yahoo OHLCV format).
    # Without this, equity recalculation multiplies by multiplier AGAIN,
    # producing phantom PnL (e.g. MCL $66 stored as $6606 → $653K phantom).
    if is_futures(yahoo_sym) and multiplier > 1:
        _log.info(
            "[IMPORT] %s: dividing IB avgCost $%.2f by multiplier %.0f "
            "→ per-unit price $%.4f",
            yahoo_sym,
            avg_cost,
            multiplier,
            avg_cost / multiplier,
        )
        avg_cost /= multiplier
        # Recalculate stop_loss + target with corrected per-unit price.
        # ATR is already per-unit (Yahoo OHLCV), no ATR division needed.
        if atr > 0:
            if direction == "long":
                stop_loss = avg_cost - IMPORT_STOP_ATR_MULT * atr
                target = avg_cost + IMPORT_TARGET_ATR_MULT * atr
            else:
                stop_loss = avg_cost + IMPORT_STOP_ATR_MULT * atr
                target = avg_cost - IMPORT_TARGET_ATR_MULT * atr
        else:
            if direction == "long":
                stop_loss = avg_cost * (1 - IMPORT_FALLBACK_PCT)
                target = avg_cost * (1 + IMPORT_FALLBACK_PCT)
            else:
                stop_loss = avg_cost * (1 + IMPORT_FALLBACK_PCT)
                target = avg_cost * (1 - IMPORT_FALLBACK_PCT)

    position = Position(
        symbol=yahoo_sym,
        direction=direction,
        entry_price=avg_cost,
        shares=shares,
        stop_loss=stop_loss,
        target=target,
        entry_time=datetime.now(),
        entry_commission=commission,
        atr=atr,
        signal_quality="IMPORTED",
        signal_score=0,
        multiplier=multiplier,
        margin_cost=margin_cost_unit,
    )

    # Place protective stop for stocks + crypto futures; spot crypto uses software stops
    is_spot = is_crypto(yahoo_sym) and not is_crypto_futures(yahoo_sym)
    sl_order_id = None
    if not is_spot and not dry_run and order_manager:
        sl_order_id = _place_protective_stop(
            yahoo_sym,
            direction,
            shares,
            stop_loss,
            order_manager,
            contract_cache,
            connector,
            dry_run=dry_run,
            log=_log,
        )

    bridge = IBPositionBridge(
        position=position,
        orders=IBOrderState(
            parent_order_id=0,
            sl_order_id=sl_order_id,
            tp_order_id=None,
            state="OPEN",
        ),
        last_ib_stop_price=stop_loss,
    )

    positions[yahoo_sym] = bridge

    # Margin-aware cash deduction (matching entry at line ~1078)
    if margin_cost_unit > 0:
        cost = shares * margin_cost_unit + commission
    else:
        cost = shares * avg_cost + commission
    cash -= cost
    total_commissions += commission

    # Recalculate equity if callback provided
    if recalculate_equity_fn:
        recalculate_equity_fn()

    # Track in order monitor
    if order_monitor and sl_order_id:
        order_monitor.track(sl_order_id, yahoo_sym)

    atr_info = f"ATR=${atr:.4f}" if atr > 0 else "ATR=fallback"
    _log.info(
        "[IMPORT] %s: %s x%.4f @ $%.2f (SL=$%.2f, TP=$%.2f, %s, IB stop=%s)",
        yahoo_sym,
        direction.upper(),
        shares,
        avg_cost,
        stop_loss,
        target,
        atr_info,
        sl_order_id or "SOFTWARE",
    )
    try:
        notify_fn(
            f"IMPORTED {yahoo_sym} {direction.upper()} x{shares:.4f} "
            f"@ ${avg_cost:.2f} (SL=${stop_loss:.2f} TP=${target:.2f})"
        )
    except Exception:
        _log.warning("Notification error during import", exc_info=True)

    if log_decision_fn:
        try:
            log_decision_fn(
                "IMPORT",
                yahoo_sym,
                f"Untracked IB position imported: {direction} x{shares:.4f} @ ${avg_cost:.2f}",
            )
        except Exception:
            _log.warning("Decision log error during import", exc_info=True)

    if save_state_fn:
        try:
            save_state_fn()
        except Exception:
            _log.warning("Save state error during import", exc_info=True)

    return equity, cash, total_commissions


# =========================================================================
# PERIODIC RECONCILIATION
# =========================================================================


def periodic_reconciliation(
    positions: dict[str, IBPositionBridge],
    connector: IBKRConnector | None,
    order_manager: OrderManager | None,
    config: TradingConfig,
    contract_cache: dict[str, Any],
    price_fetcher: Any | None,
    portfolio_name: str,
    equity: float,
    cash: float,
    trades: list[Trade],
    recon_missing_counts: dict[str, int],
    recon_auto_remove_threshold: int,
    positions_lock: threading.Lock,
    notify_fn: Callable[[str], None],
    save_state_fn: Callable[[], None],
    recalculate_equity_fn: Callable[[], None],
    log: logging.Logger | None = None,
    *,
    validated_symbols: dict[str, str] | None = None,
    recently_closed: dict[str, datetime] | None = None,
    order_monitor: OrderMonitor | None = None,
    dry_run: bool = False,
    data_fetcher: Any | None = None,
    notify_exit_fn: Callable[..., None] | None = None,
    log_decision_fn: Callable[[str, str, str], None] | None = None,
    total_commissions: float = 0.0,
) -> tuple[float, float]:
    """Compare state positions vs actual IB positions.

    Auto-removes phantom positions (in state but not in IB) after
    ``recon_auto_remove_threshold`` consecutive detections. Imports
    untracked IB positions into the bot's state.

    This function is designed to be called periodically from the main
    trading loop. It uses ``positions_lock`` for thread safety when
    modifying the ``positions`` dict.

    Args:
        positions: Mutable dict of symbol -> IBPositionBridge.
        connector: Connected IBKRConnector (or None for dry-run).
        order_manager: IB OrderManager (or None for dry-run).
        config: Frozen TradingConfig.
        contract_cache: Mutable dict of symbol -> IB contract.
        price_fetcher: Object with ``get_price(symbol)`` method (or None).
        portfolio_name: Portfolio name for notifications/logging.
        equity: Current equity value.
        cash: Current cash value.
        trades: Trade history list (passed to ``import_ib_position``).
        recon_missing_counts: Mutable dict tracking consecutive mismatches
            per symbol. Keys are Yahoo-format symbols; values are miss counts.
        recon_auto_remove_threshold: Number of consecutive misses before
            auto-removing a phantom position (typically 3).
        positions_lock: Threading lock for safe mutation of ``positions``.
        notify_fn: Callable that sends a system notification string.
        save_state_fn: Callback to persist state after changes.
        recalculate_equity_fn: Callback to recalculate equity after changes.
        log: Logger instance (falls back to module logger).
        validated_symbols: Dict of symbol -> timeframe (for import).
        recently_closed: Dict of symbol -> close time (for import race guard).
        order_monitor: Optional OrderMonitor for stop tracking/untracking.
        dry_run: If True, skip IB order placement.
        data_fetcher: Optional HybridFetcher for ATR calculation during import.
        notify_exit_fn: Optional callback for exit notifications during
            phantom removal. Signature: ``(symbol=, pnl=, pnl_pct=, reason=,
            entry_price=, exit_price=)``.
        log_decision_fn: Optional callback ``(dtype, symbol, reason)`` for
            decisions JSONL log.
        total_commissions: Current cumulative commissions.

    Returns:
        Tuple of ``(cash, total_commissions)`` reflecting any changes from
        phantom removal or position imports.
    """
    _log = log or logger

    if not connector or dry_run:
        return cash, total_commissions

    try:
        ib_positions = connector.get_positions()
        ib_symbols: dict[str, dict[str, Any]] = {
            p["symbol"]: p for p in ib_positions if p.get("position", 0) != 0
        }

        state_symbols = set(positions.keys())
        phantoms_to_remove: list[str] = []

        # -----------------------------------------------------------------
        # Positions in state but NOT in IB -> potential phantoms
        # -----------------------------------------------------------------
        for sym in state_symbols - set(ib_symbols.keys()):
            # Check if the yahoo symbol maps to a different IB symbol
            params = parse_symbol(sym)
            ib_sym = params["symbol"]
            if ib_sym in ib_symbols:
                # Clear any prior mismatch count -- symbol is fine
                recon_missing_counts.pop(sym, None)
                continue  # Symbol just has different format

            # Increment consecutive mismatch counter
            count = recon_missing_counts.get(sym, 0) + 1
            recon_missing_counts[sym] = count

            if count >= recon_auto_remove_threshold:
                _log.error(
                    "[RECONCILE] %s in state but NOT in IB for %d "
                    "consecutive checks -- AUTO-REMOVING phantom position",
                    sym,
                    count,
                )
                phantoms_to_remove.append(sym)
            else:
                _log.warning(
                    "[RECONCILE] %s in state but not in IB (%d/%d) "
                    "(may have been closed in TWS)",
                    sym,
                    count,
                    recon_auto_remove_threshold,
                )

        # -----------------------------------------------------------------
        # Auto-remove confirmed phantoms
        # -----------------------------------------------------------------
        for sym in phantoms_to_remove:
            with positions_lock:
                bridge = positions.pop(sym, None)
            recon_missing_counts.pop(sym, None)
            if bridge:
                # Cancel orphaned stop orders on IB, THEN untrack
                # (bug prevention #55: untrack alone leaves stops alive
                # on IB — can trigger unwanted short positions)
                sl_id = bridge.orders.sl_order_id
                close_id = bridge.orders.close_order_id
                for oid, label in [(sl_id, "stop"), (close_id, "close")]:
                    if oid and order_manager and not dry_run:
                        try:
                            order_manager.cancel_order(oid)
                            _log.info(
                                "[RECONCILE] Cancelled orphaned %s order %s "
                                "for phantom %s",
                                label,
                                oid,
                                sym,
                            )
                        except Exception:
                            _log.debug(
                                "Failed to cancel %s order %s for %s",
                                label,
                                oid,
                                sym,
                                exc_info=True,
                            )
                if order_monitor and sl_id:
                    order_monitor.untrack(sl_id)
                # Restore cash (position was never real).
                # Must match import deduction: margin instruments deducted
                # margin_cost * shares, NOT full notional (bug prevention #40).
                pos = bridge.position
                if pos.margin_cost > 0:
                    cost = pos.margin_cost * pos.shares
                else:
                    cost = (
                        pos.shares * pos.entry_price * getattr(pos, "multiplier", 1.0)
                    )
                cash += cost + pos.entry_commission
                total_commissions -= bridge.position.entry_commission
                _log.info(
                    "[RECONCILE] Removed phantom %s, restored $%.2f cash",
                    sym,
                    cost,
                )
            if notify_exit_fn:
                try:
                    notify_exit_fn(
                        symbol=sym,
                        pnl=0.0,
                        pnl_pct=0.0,
                        reason="RECONCILE_PHANTOM",
                        entry_price=bridge.position.entry_price if bridge else 0.0,
                        exit_price=0.0,
                        direction=bridge.position.direction if bridge else "long",
                        entry_time=bridge.position.entry_time.isoformat()
                        if bridge and bridge.position.entry_time
                        else "",
                    )
                except Exception:
                    _log.debug(
                        "Notification error during phantom removal", exc_info=True
                    )

        if phantoms_to_remove:
            try:
                save_state_fn()
            except Exception:
                _log.debug("Save state error after phantom removal", exc_info=True)

        # Clear counters for symbols no longer in state
        for sym in list(recon_missing_counts.keys()):
            if sym not in positions:
                del recon_missing_counts[sym]

        # -----------------------------------------------------------------
        # Positions in IB but NOT in state -> attempt import
        # -----------------------------------------------------------------
        _validated = validated_symbols or {}
        _recently_closed = recently_closed or {}

        for ib_sym, pos_data in ib_symbols.items():
            found = False
            for sym in state_symbols:
                params = parse_symbol(sym)
                if params["symbol"] == ib_sym:
                    found = True
                    break
            if not found and pos_data.get("position", 0) != 0:
                yahoo_sym = ib_symbol_to_yahoo(ib_sym, pos_data, _validated, _log)
                if yahoo_sym and yahoo_sym not in positions:
                    # Guard: skip import if recently closed (race condition)
                    if yahoo_sym in _recently_closed:
                        closed_ago = (
                            datetime.now() - _recently_closed[yahoo_sym]
                        ).total_seconds()
                        if closed_ago < 300:  # 5 minutes
                            _log.info(
                                "[RECONCILE] Skipping %s -- recently closed "
                                "%.0fs ago (waiting for IB to clear)",
                                yahoo_sym,
                                closed_ago,
                            )
                            continue

                    _log.info(
                        "[RECONCILE] %s in IB but not in state -- importing as %s",
                        ib_sym,
                        yahoo_sym,
                    )
                    try:
                        _eq, cash, total_commissions = import_ib_position(
                            yahoo_sym=yahoo_sym,
                            pos_data=pos_data,
                            positions=positions,
                            trades=trades,
                            equity=equity,
                            cash=cash,
                            config=config,
                            connector=connector,
                            order_manager=order_manager,
                            contract_cache=contract_cache,
                            price_fetcher=price_fetcher,
                            portfolio_name=portfolio_name,
                            notify_fn=notify_fn,
                            log=_log,
                            data_fetcher=data_fetcher,
                            validated_symbols=_validated,
                            order_monitor=order_monitor,
                            dry_run=dry_run,
                            save_state_fn=save_state_fn,
                            log_decision_fn=log_decision_fn,
                            total_commissions=total_commissions,
                            recalculate_equity_fn=recalculate_equity_fn,
                        )
                    except Exception as e:
                        _log.error(
                            "[RECONCILE] Import failed for %s: %s",
                            yahoo_sym,
                            e,
                            exc_info=True,
                        )
                elif not yahoo_sym:
                    _log.warning(
                        "[RECONCILE] %s in IB but not in state "
                        "(no Yahoo mapping found -- may have been entered in TWS)",
                        ib_sym,
                    )

    except Exception as e:
        _log.error("[RECONCILE] Error: %s", e, exc_info=True)

    return cash, total_commissions
