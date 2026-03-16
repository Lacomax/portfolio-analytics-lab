"""
IB Live V4 Entry Executor — Standalone Function
=================================================

Extracted from ``IBLiveTraderV4._execute_entry()`` (ib_live_v4.py lines
1002-1377).  Places IB bracket orders, waits for fill confirmation, creates
``IBPositionBridge``, and mutates the caller's positions / trades / scalars.

Key behaviours preserved:
    - Spot crypto: IOC + cashQty, no bracket orders (IB Error 10292)
    - Stocks/ETFs/futures/forex/CFDs: bracket orders (parent BUY + child STP
      + optional LMT target)
    - Currency conversion: USD prices -> native currency for IB (bug #28)
    - ``wait_for_fill()`` before writing state (bug #10)
    - Error 399 repricing: extra wait (bug #25)
    - Integer shares for non-crypto (bug #21)
    - Margin cost calculation for futures/forex/CFD
    - Auto-disable spot crypto on account-level rejection

Created: 2026-02-11
"""

from __future__ import annotations

import dataclasses
import math
import time as _time_mod_global
from collections.abc import Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Protocol

from src.core import Position
from src.core.commission import calculate_commission
from src.core.futures_roll import get_front_month
from src.core.symbol_registry import (
    get_cfd_spec,
    get_contract_spec,
    get_forex_spec,
    get_fx_rate,
    get_usd_to_native,
    is_cfd_index,
    is_crypto,
    is_crypto_futures,
    is_forex,
    is_futures,
)
from src.ib_live.helpers import get_contract, whatif_check
from src.ibkr.exceptions import IBKRInsufficientFundsError
from src.ibkr.orders import (
    OrderRequest,
    OrderType,
    TimeInForce,
    get_tick_size,
    round_to_tick_protective,
    round_to_tick_size,
)
from src.ibkr.position_bridge import IBOrderState, IBPositionBridge

if TYPE_CHECKING:
    import logging
    import threading

    from src.core.trading_config import TradingConfig
    from src.ib_live.trader_state import TraderState
    from src.ibkr.connector import IBKRConnector
    from src.ibkr.order_monitor import OrderMonitor
    from src.ibkr.orders import OrderManager
    from src.utils.price_fetcher import PriceFetcher


def _get_contract_front_month(symbol: str) -> str:
    """Get the front month for a futures contract using its registry parameters.

    Unlike a bare ``get_front_month(datetime.now(tz=UTC).date())`` call (which uses default
    cycle/expiry_rule), this looks up the contract spec from the futures
    registry so MGC-FUT gets ``bimonthly_even`` / ``third_last_biz_day``, etc.
    """
    spec = get_contract_spec(symbol)
    if spec:
        return get_front_month(
            datetime.now(tz=UTC).date(),
            roll_days=spec.roll_days,
            cycle=spec.cycle or "quarterly",
            expiry_rule=spec.expiry_rule or "third_friday",
        )
    # Fallback for unregistered symbols
    return get_front_month(datetime.now(tz=UTC).date())


# ---------------------------------------------------------------------------
# Type aliases for callback signatures
# ---------------------------------------------------------------------------

NotifyEntryFn = Callable[..., None]
"""``(symbol, price, shares, direction, stop_loss, target, score,
risk_reward, quality, multiplier, margin_cost) -> None``"""

LogDecisionFn = Callable[[str, str, str, dict[str, Any] | None], None]
"""``(dtype, symbol, reason, details=None) -> None``"""

SaveStateFn = Callable[[], None]
"""``() -> None``  — persists full state to disk."""

RecalcEquityFn = Callable[[], None]
"""``() -> None``  — recalculates equity from cash + open positions."""


class ContractCacheProto(Protocol):
    """Minimal protocol for a contract-cache mapping."""

    def __contains__(self, key: str) -> bool: ...
    def __getitem__(self, key: str) -> Any: ...
    def __setitem__(self, key: str, value: Any) -> None: ...


def _place_protective_stop(
    symbol: str,
    direction: str,
    shares: float,
    stop_price: float,
    dry_run: bool,
    order_manager: OrderManager | None,
    connector: IBKRConnector | None,
    contract_cache: dict[str, Any],
    logger: logging.Logger,
) -> int | None:
    """Place a standalone protective stop order (recovery).

    Returns the new order ID, or ``None`` on failure.
    """
    if dry_run or not order_manager:
        return None

    contract = get_contract(symbol, contract_cache, connector, logger)
    if not contract:
        return None

    action = "SELL" if direction == "long" else "BUY"
    is_spot = is_crypto(symbol) and not is_crypto_futures(symbol)
    tif = TimeInForce.GTC if is_spot else TimeInForce.DAY

    # IB spot crypto: max 8 decimal places (Error 10286 prevention)
    qty = round(shares, 8) if is_spot else shares

    # Convert USD stop to native currency for IB (Bug Prevention #28)
    # Round to tick size to avoid Error 110 (min price variation)
    # Use protective rounding (stop direction-aware)
    ib_stop = get_usd_to_native(stop_price, symbol)
    tick = get_tick_size(symbol, ib_stop)
    ib_stop = round_to_tick_protective(ib_stop, tick, direction, "stop_loss")
    fx_rate = get_fx_rate(symbol)
    logger.debug(
        "[FX] %s: USD stop=%.4f → native=%.4f (fx=%.6f, tick=%.6f)",
        symbol,
        stop_price,
        ib_stop,
        fx_rate,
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
        logger.info(
            "[PROTECT] Placed protective stop for %s: ID=%s @ $%.2f (native=%.4f, tick=%.6f)",
            symbol,
            order_id,
            stop_price,
            ib_stop,
            tick,
        )
    else:
        logger.error("[PROTECT] FAILED to place stop for %s", symbol)
    return order_id


# ---------------------------------------------------------------------------
# Main entry executor
# ---------------------------------------------------------------------------


def execute_entry(
    symbol: str,
    signal: dict[str, Any],
    shares: float,
    positions: dict[str, IBPositionBridge],
    trades: list[Any],  # noqa: ARG001
    state: TraderState,
    config: TradingConfig,
    connector: IBKRConnector | None,
    order_manager: OrderManager | None,
    order_monitor: OrderMonitor | None,
    contract_cache: dict[str, Any],
    portfolio_name: str,
    dry_run: bool,
    positions_lock: threading.Lock | None,
    recently_closed: dict[str, datetime],  # noqa: ARG001
    price_fetcher: PriceFetcher | None,  # noqa: ARG001
    bracket_order_timeout: int,
    crypto_disabled_info: tuple[bool, str],
    notify_entry_fn: NotifyEntryFn | None,
    notify_fn: Callable[[str], None] | None,
    log_decision_fn: LogDecisionFn,
    save_state_fn: SaveStateFn,
    recalculate_equity_fn: RecalcEquityFn,  # noqa: ARG001
    logger: logging.Logger,
    use_limit_orders: bool = True,
    limit_order_timeout: int = 60,
    use_adaptive_orders: bool = False,
    adaptive_timeout: int = 45,
    use_native_trailing: bool = False,
    use_real_commissions: bool = False,
    commission_report_timeout: int = 2,
) -> tuple[bool, tuple[bool, str] | None]:
    """Execute an entry: size, place IB bracket order, create bridge.

    This is a standalone equivalent of ``IBLiveTraderV4._execute_entry()``.
    It mutates *positions* in place (adds the new bridge) and updates
    ``state.cash`` / ``state.total_commissions`` on success.

    Parameters
    ----------
    symbol:
        Trading symbol (e.g. ``"AAPL"``, ``"BTC"``, ``"MES"``).
    signal:
        Signal dict with keys: ``entry_price``/``price``, ``score``,
        ``stop_loss``, ``target``, ``atr``, ``entry_quality``,
        ``signal_price``, ``risk_reward``.
    shares:
        Pre-calculated position size (from ``_calculate_shares``).
    positions:
        Mutable dict of open positions (symbol -> IBPositionBridge).
    trades:
        Mutable list of completed trades (unused here, reserved for
        future roll-in).
    state:
        Mutable ``TraderState`` — reads ``equity``, ``cash``,
        ``total_commissions``; mutates ``cash`` and
        ``total_commissions`` on success.
    config:
        Frozen ``TradingConfig`` instance.
    connector:
        IB connector (``None`` in dry-run mode).
    order_manager:
        IB order manager (``None`` in dry-run mode).
    order_monitor:
        IB order monitor for stop health tracking (``None`` in dry-run).
    contract_cache:
        Mutable dict for caching IB contracts.
    portfolio_name:
        E.g. ``"CARVER"``.
    dry_run:
        If ``True``, log decisions but skip IB order placement.
    positions_lock:
        Threading lock protecting ``positions`` dict (``None`` if
        single-threaded).
    recently_closed:
        Recently closed symbols (informational, unused here).
    price_fetcher:
        Optional ``PriceFetcher`` instance (unused in entry, reserved).
    bracket_order_timeout:
        Seconds to wait for IB fill confirmation.
    crypto_disabled_info:
        Tuple ``(is_disabled, reason)`` — current crypto disable state.
    notify_entry_fn:
        Callback to send Telegram entry notification, or ``None``.
    notify_fn:
        General system notification callback ``(message) -> None``,
        used for IB error alerts.  ``None`` to skip.
    log_decision_fn:
        Callback ``(dtype, symbol, reason, details)`` to append to
        decisions JSONL.
    save_state_fn:
        Callback ``()`` to persist state to disk.
    recalculate_equity_fn:
        Callback ``()`` to recalculate equity from cash + positions.
    logger:
        Logger instance.
    use_limit_orders:
        If ``True`` (default), place a LMT order at mid-price first for
        non-spot-crypto instruments.  If it doesn't fill within
        ``limit_order_timeout`` seconds, cancel it and fall back to MKT.
        Spot crypto always uses MKT+cashQty+IOC regardless of this flag.
    limit_order_timeout:
        Seconds to wait for the LMT order to fill before switching to
        MKT fallback (default 60).

    Returns
    -------
    tuple of:
        - **success** (``bool``): ``True`` if entry was placed and filled.
          On success, ``state.cash`` and ``state.total_commissions`` are
          already updated.
        - **crypto_disabled_update** (``tuple[bool, str] | None``):
          If spot crypto was auto-disabled during this call, returns
          ``(True, reason)``.  ``None`` means no change.
    """
    crypto_disabled, _crypto_disable_reason = crypto_disabled_info
    crypto_update: tuple[bool, str] | None = None

    # Local aliases for readability (state is mutated only on success)
    cash = state.cash
    total_commissions = state.total_commissions

    # ── Validate entry price ──────────────────────────────────────────
    entry_price = signal.get("entry_price", signal.get("price", 0))
    if entry_price <= 0 or math.isnan(entry_price):
        return False, None

    # Sanity check: detect unconverted local-currency prices
    # Nikkei ~38000 JPY, KOSPI ~2800 KRW — USD price should be < $150K
    # Most expensive: BTC ~$100K
    max_sane_usd_price = 150_000
    if entry_price > max_sane_usd_price:
        logger.error(
            "[ENTRY] %s price $%.2f exceeds sanity limit $%d — "
            "possible unconverted local currency price. Skipping entry.",
            symbol,
            entry_price,
            max_sane_usd_price,
        )
        return False, None

    # Sanity check: detect double-converted prices (bug #61 prevention)
    # signal_price is captured BEFORE live price override, so if live
    # override has a currency bug, signal_price stays correct.
    signal_price = signal.get("signal_price", 0)
    if signal_price > 0:
        ratio = entry_price / signal_price
        if ratio < 0.2 or ratio > 5.0:
            logger.error(
                "[ENTRY] %s entry $%.4f diverges from signal $%.4f "
                "(ratio %.3f) — possible double currency conversion. "
                "Skipping entry.",
                symbol,
                entry_price,
                signal_price,
                ratio,
            )
            return False, None

    direction = "long" if signal.get("score", 0) > 0 else "short"

    if shares <= 0:
        log_decision_fn("SKIP", symbol, "Shares = 0", None)
        return False, None

    # IB spot crypto: max 8 decimal places (Error 10286 prevention)
    # All others (stocks, ETFs, futures): integer (Error 10243 prevention)
    is_spot_crypto = is_crypto(symbol) and not is_crypto_futures(symbol)
    shares = round(shares, 8) if is_spot_crypto else int(shares)

    # TSE (.T) requires 100-share board lots (JPX standard since Oct 2018).
    # HKEX (.HK) varies per stock but most use 1,000-share lots.
    # Round UP to lot size; skip if one lot exceeds max position value.
    board_lot = 0
    if symbol.endswith(".T"):
        board_lot = 100
    elif symbol.endswith(".HK"):
        board_lot = 1000  # most HKEX stocks; some are 100/200/2000

    if board_lot > 0:
        original_shares = shares
        if shares > 0:
            shares = max(board_lot, (int(shares) // board_lot) * board_lot)
            if original_shares < board_lot:
                shares = board_lot
            max_position_value = state.equity * (config.positions.max_position_pct / 100)
            if shares * entry_price > max_position_value:
                log_decision_fn(
                    "SKIP",
                    symbol,
                    f"Board lot {board_lot} x ${entry_price:.2f} = "
                    f"${board_lot * entry_price:.0f} > max ${max_position_value:.0f}",
                    None,
                )
                # Cache rejection — this will fail every cycle until price drops
                from src.ib_live.scanner import entry_rejection_cache

                entry_rejection_cache[symbol] = _time_mod_global.time()
                logger.info(
                    "[REJECT_CACHE] %s: board lot too expensive, cached for 24h",
                    symbol,
                )
                return False, None
            if shares != original_shares:
                logger.info(
                    "[LOT_SIZE] %s: rounded %d -> %d (board lot %d)",
                    symbol,
                    original_shares,
                    shares,
                    board_lot,
                )

    stop_loss = signal.get("stop_loss", 0)
    target = signal.get("target", 0)
    atr = signal.get("atr", 0)

    # ── Reject if stop loss is on wrong side of entry (Bug #106) ──────
    # A LONG with SL >= entry creates a bracket SELL STP that triggers
    # immediately (market already below stop), closing the position
    # and potentially creating an unintended SHORT.
    if stop_loss > 0 and entry_price > 0:
        if direction == "long" and stop_loss >= entry_price:
            log_decision_fn(
                "SKIP",
                symbol,
                f"Stop loss ${stop_loss:.2f} >= entry ${entry_price:.2f} for LONG "
                f"(would trigger immediately)",
                None,
            )
            return False, None
        if direction == "short" and stop_loss <= entry_price:
            log_decision_fn(
                "SKIP",
                symbol,
                f"Stop loss ${stop_loss:.2f} <= entry ${entry_price:.2f} for SHORT "
                f"(would trigger immediately)",
                None,
            )
            return False, None

    # ── Determine multiplier for notional value calculations ──────────
    multiplier = 1.0
    if is_crypto_futures(symbol):
        multiplier = config.met_futures.multiplier
    elif is_futures(symbol):
        spec = get_contract_spec(symbol)
        multiplier = spec.multiplier if spec and spec.multiplier is not None else 1.0
    elif is_cfd_index(symbol):
        cfd_spec = get_cfd_spec(symbol)
        multiplier = cfd_spec.multiplier if cfd_spec and cfd_spec.multiplier is not None else 1.0
    elif is_forex(symbol):
        fx_spec = get_forex_spec(symbol)
        multiplier = fx_spec.multiplier if fx_spec and fx_spec.multiplier is not None else 1.0

    # ── Commission estimate ───────────────────────────────────────────
    commission = calculate_commission(
        shares=shares,
        price=entry_price,
        symbol=symbol,
        schedule=config.commissions,
        leveraged_set=set(config.leveraged_etfs),
    )

    # ── Check cash (margin-based for derivatives, notional for stocks) ─
    margin_cost_unit = 0.0
    if is_cfd_index(symbol):
        _cfd = get_cfd_spec(symbol)
        _mpct = _cfd.margin_pct if _cfd and _cfd.margin_pct is not None else 5.0
        margin_cost_unit = entry_price * multiplier * (_mpct / 100)
        cost = shares * margin_cost_unit + commission
    elif is_futures(symbol):
        if is_crypto_futures(symbol):
            margin_cost_unit = config.met_futures.margin_per_contract
        else:
            _fs = get_contract_spec(symbol)
            margin_cost_unit = (
                _fs.margin_per_contract
                if _fs and _fs.margin_per_contract is not None
                else entry_price * multiplier
            )
        cost = shares * margin_cost_unit + commission
    else:
        cost = shares * entry_price * multiplier + commission

    if cost > cash:
        log_decision_fn("SKIP", symbol, f"Insufficient cash: ${cost:.2f} > ${cash:.2f}", None)
        return False, None

    # ── Reject positions too small to overcome fees ───────────────────
    position_value = shares * entry_price * multiplier
    min_val = config.positions.min_position_value
    if position_value < min_val:
        log_decision_fn(
            "SKIP",
            symbol,
            f"Position too small: ${position_value:.0f} < ${min_val:.0f}",
            None,
        )
        return False, None

    # ── Reject if expected target profit < Nx round-trip commission ──
    profit_fee_ratio = getattr(config.positions, "min_profit_fee_ratio", 3.0)
    if (
        isinstance(profit_fee_ratio, (int, float))
        and profit_fee_ratio > 0
        and target
        and entry_price > 0
    ):
        expected_profit = shares * abs(target - entry_price) * multiplier
        roundtrip_commission = commission * 2
        if roundtrip_commission > 0 and expected_profit < profit_fee_ratio * roundtrip_commission:
            actual_ratio = expected_profit / roundtrip_commission
            log_decision_fn(
                "SKIP",
                symbol,
                f"Profit/fee ratio too low: ${expected_profit:.2f} vs "
                f"${roundtrip_commission:.2f} fees = {actual_ratio:.1f}x (need {profit_fee_ratio:.1f}x)",
                None,
            )
            return False, None

    # ── Create core Position ──────────────────────────────────────────
    position = Position(
        symbol=symbol,
        direction=direction,
        entry_price=entry_price,
        shares=shares,
        stop_loss=stop_loss,
        target=target,
        entry_time=datetime.now(tz=UTC),
        entry_commission=commission,
        atr=atr,
        signal_quality=signal.get("entry_quality", ""),
        signal_score=signal.get("score", 0),
        signal_price=signal.get("signal_price", entry_price),
        contract_month=(
            _get_contract_front_month(symbol)
            if is_crypto_futures(symbol) or is_futures(symbol)
            else ""
        ),
        multiplier=multiplier,
        margin_cost=margin_cost_unit,
    )

    # ── Place IB Bracket Order ────────────────────────────────────────
    parent_order_id: int | None = 0
    sl_order_id: int | None = None
    tp_order_id: int | None = None
    trailing_amount: float | None = None

    if not dry_run and order_manager:
        contract = get_contract(symbol, contract_cache, connector, logger)
        if contract is None:
            log_decision_fn("SKIP", symbol, "Failed to create IB contract", None)
            # Cache rejection (likely Error 200: no security definition)
            # so scanner skips this symbol for 24h instead of retrying every cycle
            from src.ib_live.scanner import entry_rejection_cache

            entry_rejection_cache[symbol] = _time_mod_global.time()
            logger.info("[REJECT_CACHE] %s: cached contract failure for 24h", symbol)
            return False, None

        action = "BUY" if direction == "long" else "SELL"
        # GTC for crypto + European stocks (LSE/EU reject DAY MarketOrders with Warning 2161)
        # DAY for US stocks and derivatives
        _eu_suffixes = (
            ".L",
            ".DE",
            ".PA",
            ".MI",
            ".AS",
            ".HE",
            ".OL",
            ".AT",
            ".LS",
            ".BR",
            ".ZU",
            ".ST",
            ".VI",
        )
        is_european_stock = symbol.endswith(_eu_suffixes)
        tif = TimeInForce.GTC if (is_spot_crypto or is_european_stock) else TimeInForce.DAY

        # Pre-validate via whatIf (catches margin/account issues)
        whatif_ok, whatif_reason = whatif_check(
            connector, contract, action, shares, tif.value, logger, dry_run=dry_run
        )
        if not whatif_ok:
            log_decision_fn("SKIP", symbol, f"whatIf rejected: {whatif_reason}", None)
            if is_spot_crypto and not crypto_disabled:
                crypto_update = (True, whatif_reason)
                logger.warning("[CRYPTO] DISABLED for session (whatIf): %s", whatif_reason)
                # Notification is caller's responsibility; we signal via return
            return False, crypto_update

        # IB spot crypto BUY MKT requires cashQty (USD amount to spend)
        # Crypto futures use totalQuantity (integer contracts)
        cash_qty = None
        if is_spot_crypto and action == "BUY":
            # Round to 2 decimals — IB Error 10317: cashQty 0.01 min variation
            cash_qty = round(shares * entry_price, 2)

        # ── Convert USD prices to contract's native currency ──────────
        # Signal prices are in USD (converted by scanner via
        # get_price_in_usd). IB API interprets bracket order prices
        # in the contract's trading currency (EUR for .MC/.MI/.PA,
        # GBP for .L, JPY for .T, etc.). We must convert back.
        ib_stop_loss = get_usd_to_native(stop_loss, symbol)
        ib_target = get_usd_to_native(target, symbol)
        fx_rate = get_fx_rate(symbol)
        if fx_rate != 1.0:
            logger.debug(
                "[FX] %s entry: USD stop=%.4f → native=%.4f, "
                "USD target=%.4f → native=%.4f (fx=%.6f)",
                symbol,
                stop_loss,
                ib_stop_loss,
                target,
                ib_target,
                fx_rate,
            )
        # Round to tick size to avoid Error 110 (min price variation)
        # Use protective rounding: SL rounds toward more-protective side,
        # TP rounds toward conservative (easier-to-fill) side.
        tick = get_tick_size(symbol, ib_stop_loss or 0)
        ib_stop_loss = round_to_tick_protective(ib_stop_loss, tick, direction, "stop_loss")
        tick_tp = get_tick_size(symbol, ib_target or 0)
        ib_target = round_to_tick_protective(ib_target, tick_tp, direction, "target")
        if fx_rate != 1.0:
            logger.debug(
                "[TICK] %s: SL tick=%.6f → native=%.4f, TP tick=%.6f → native=%.4f",
                symbol,
                tick,
                ib_stop_loss,
                tick_tp,
                ib_target,
            )

        # ── Build order request ───────────────────────────────────────
        # Spot crypto: no bracket order (IB Error 10292)
        # Crypto futures: USE bracket orders (CME regulated, hardware stops)
        # Non-crypto: optionally try LMT at mid-price first, then MKT fallback

        # Calculate mid-price for LMT (native currency, rounded to tick)
        # Mid = (bid + ask) / 2. Since we don't have live bid/ask here, we use
        # the signal entry_price as a reasonable mid-price approximation.
        # The signal entry_price is already a current-market close price which
        # closely approximates mid during normal market conditions.
        ib_entry_price = get_usd_to_native(entry_price, symbol)
        tick_entry = get_tick_size(symbol, ib_entry_price or 0)
        ib_lmt_price = round_to_tick_size(ib_entry_price, tick_size=tick_entry) or ib_entry_price

        # Compute trailing amount for native IB TRAIL bracket (Phase 2)
        if use_native_trailing and not is_spot_crypto and atr > 0:
            atr_mult = config.get_atr_trail_multiplier(symbol, portfolio_name)
            trailing_amount = atr * atr_mult

        if is_spot_crypto:
            order_req = OrderRequest(
                contract=contract,
                action=action,
                quantity=shares,
                order_type=OrderType.MARKET,
                time_in_force=tif,
                cash_qty=cash_qty,
                symbol=symbol,
            )
        # For stocks/ETFs/futures/CFDs: ADAPTIVE > LMT > MKT
        elif use_adaptive_orders:
            order_req = OrderRequest(
                contract=contract,
                action=action,
                quantity=shares,
                order_type=OrderType.ADAPTIVE,
                limit_price=ib_lmt_price,
                stop_loss=ib_stop_loss,
                take_profit=ib_target,
                trailing_amount=trailing_amount,
                time_in_force=tif,
                symbol=symbol,
            )
        elif use_limit_orders:
            order_req = OrderRequest(
                contract=contract,
                action=action,
                quantity=shares,
                order_type=OrderType.LIMIT,
                limit_price=ib_lmt_price,
                stop_loss=ib_stop_loss,
                take_profit=ib_target,
                trailing_amount=trailing_amount,
                time_in_force=tif,
                symbol=symbol,
            )
        else:
            order_req = OrderRequest(
                contract=contract,
                action=action,
                quantity=shares,
                order_type=OrderType.MARKET,
                stop_loss=ib_stop_loss,
                take_profit=ib_target,
                trailing_amount=trailing_amount,
                time_in_force=tif,
                symbol=symbol,
            )

        def _place_and_retry(req: OrderRequest) -> int | None:
            """Place order, retry once after 3s on None return.

            IBKRInsufficientFundsError propagates uncaught — buying power
            won't change in 3s, so retrying is pointless.  The caller
            catches and caches the rejection.
            """
            import time as _time_mod

            oid = order_manager.create_order(req)
            if not oid:
                logger.warning("[ENTRY] %s: Order failed, retrying in 3s...", symbol)
                _time_mod.sleep(3)
                oid = order_manager.create_order(req)
            return oid

        try:
            parent_order_id = _place_and_retry(order_req)
        except IBKRInsufficientFundsError as e:
            req_amt = e.required if e.required is not None else 0.0
            avail_amt = e.available if e.available is not None else 0.0
            log_decision_fn(
                "SKIP",
                symbol,
                f"IB buying power rejected: need ${req_amt:.0f}, have ${avail_amt:.0f}",
                None,
            )
            from src.ib_live.scanner import entry_rejection_cache

            entry_rejection_cache[symbol] = _time_mod_global.time()
            logger.info(
                "[REJECT_CACHE] %s: cached buying power rejection for 24h",
                symbol,
            )
            return False, crypto_update
        if not parent_order_id:
            log_decision_fn("SKIP", symbol, "Order placement failed (after retry)", None)
            if notify_fn:
                notify_fn(
                    f"ENTRY ORDER FAILED: {symbol} — order placement "
                    f"failed after retry (IB may be disconnected)"
                )
            return False, crypto_update

        # ── Wait for fill confirmation ────────────────────────────────
        # IB validates orders asynchronously (50-140ms). placeOrder()
        # returns an ID immediately but the order may be rejected.
        # We MUST confirm the parent is Filled before recording state.

        if (use_adaptive_orders or use_limit_orders) and not is_spot_crypto:
            # LMT/Adaptive path: wait for fill with appropriate timeout
            effective_timeout = adaptive_timeout if use_adaptive_orders else limit_order_timeout
            order_label = "ADAPTIVE" if use_adaptive_orders else "LMT"
            logger.info(
                "[ENTRY] %s: %s order #%s at $%.4f (native), waiting %ds...",
                symbol,
                order_label,
                parent_order_id,
                ib_lmt_price,
                effective_timeout,
            )
            fill_ok = order_manager.wait_for_fill(parent_order_id, timeout=effective_timeout)

            if fill_ok:
                logger.info(
                    "[ENTRY] %s: %s order #%s filled at $%.4f",
                    symbol,
                    order_label,
                    parent_order_id,
                    ib_lmt_price,
                )
            else:
                # LMT/Adaptive timed out — cancel and fall back to MKT
                prev_status_info = order_manager.get_order_status(parent_order_id)
                prev_status = prev_status_info.status if prev_status_info else "Unknown"
                logger.warning(
                    "[ENTRY] %s: %s order #%s not filled after %ds "
                    "(status=%s) — cancelling, switching to MKT",
                    symbol,
                    order_label,
                    parent_order_id,
                    effective_timeout,
                    prev_status,
                )
                try:
                    order_manager.cancel_order(parent_order_id)
                except Exception:
                    logger.warning(
                        "[ENTRY] %s: Failed to cancel %s order %s",
                        symbol,
                        order_label,
                        parent_order_id,
                        exc_info=True,
                    )

                # Place MKT fallback (same bracket structure)
                mkt_req = OrderRequest(
                    contract=contract,
                    action=action,
                    quantity=shares,
                    order_type=OrderType.MARKET,
                    stop_loss=ib_stop_loss,
                    take_profit=ib_target,
                    time_in_force=tif,
                    symbol=symbol,
                )
                mkt_order_id = _place_and_retry(mkt_req)
                if not mkt_order_id:
                    log_decision_fn(
                        "SKIP",
                        symbol,
                        f"MKT fallback order placement failed (after {order_label} timeout)",
                        None,
                    )
                    if notify_fn:
                        notify_fn(
                            f"ENTRY MKT FALLBACK FAILED: {symbol} — "
                            f"{order_label} timeout + MKT placement failed"
                        )
                    return False, crypto_update

                parent_order_id = mkt_order_id
                logger.info(
                    "[ENTRY] %s: MKT fallback order #%s placed",
                    symbol,
                    parent_order_id,
                )
                fill_ok = order_manager.wait_for_fill(
                    parent_order_id, timeout=bracket_order_timeout
                )
        else:
            # MKT path (crypto or use_limit_orders=False)
            fill_ok = order_manager.wait_for_fill(parent_order_id, timeout=bracket_order_timeout)

        # If not filled yet, check if order is still alive (repricing, etc.)
        # IB Error 399 = exchange repriced the order (still live, may fill).
        # Give it one more timeout period before giving up.
        if not fill_ok:
            status_info = order_manager.get_order_status(parent_order_id)
            status_str = status_info.status if status_info else "Unknown"

            # "Submitted" / "PreSubmitted" = order still live at exchange
            if status_str in ("Submitted", "PreSubmitted"):
                logger.warning(
                    "ENTRY WAIT: %s order %s still %s — waiting %ds more (repricing/slow fill)",
                    symbol,
                    parent_order_id,
                    status_str,
                    bracket_order_timeout,
                )
                fill_ok = order_manager.wait_for_fill(
                    parent_order_id, timeout=bracket_order_timeout
                )

        if not fill_ok:
            status_info = order_manager.get_order_status(parent_order_id)
            status_str = status_info.status if status_info else "Unknown"

            # Check for partial fill before cancelling
            if status_str == "PartiallyFilled":
                filled_qty = status_info.filled_quantity if status_info else 0
                logger.warning(
                    "[ENTRY] %s: Partial fill %s/%s -- cancelling remainder, "
                    "reconciliation will import partial position",
                    symbol,
                    filled_qty,
                    shares,
                )

            reject_reason = order_manager.get_last_error(parent_order_id)
            logger.error(
                "ENTRY REJECTED: %s parent order %s status=%s reason=%s "
                "(not filled — aborting entry)",
                symbol,
                parent_order_id,
                status_str,
                reject_reason or "unknown",
            )
            log_decision_fn(
                "SKIP",
                symbol,
                f"Order not filled: status={status_str}, reason={reject_reason}",
                None,
            )

            # Cache persistent rejections (Error 200/388) for 24h cooldown
            # so the scanner doesn't re-attempt every 5-min cycle.
            _reject_str = (reject_reason or "").upper()
            if any(code in _reject_str for code in ("200", "388", "LOT SIZE", "NO SECURITY DEF")):
                from src.ib_live.scanner import entry_rejection_cache

                entry_rejection_cache[symbol] = _time_mod_global.time()
                logger.info(
                    "[REJECT_CACHE] %s: cached IB rejection for 24h (%s)",
                    symbol,
                    reject_reason,
                )

            # Cancel any lingering bracket orders
            try:
                order_manager.cancel_order(parent_order_id)
            except Exception:
                logger.warning(
                    "Failed to cancel lingering order %s for %s",
                    parent_order_id,
                    symbol,
                    exc_info=True,
                )

            # Auto-disable spot crypto if account-level rejection
            # (Crypto futures trade on CME -- not affected by spot restrictions)
            if is_spot_crypto and not crypto_disabled:
                reject_upper = (reject_reason or "").upper()
                if any(
                    k in reject_upper
                    for k in (
                        "UNAVAILABLE",
                        "INVALID ACCOUNT",
                        "MARGIN CALCULATION",
                    )
                ):
                    crypto_update = (True, reject_reason or status_str)
                    logger.warning(
                        "[CRYPTO] DISABLED for session: %s",
                        reject_reason or status_str,
                    )

            return False, crypto_update

        # Bracket child IDs (stocks + crypto futures -- spot crypto uses software stops)
        if not is_spot_crypto:
            bracket = order_manager.wait_for_bracket_ids(
                parent_order_id, timeout=bracket_order_timeout
            )
            sl_order_id = bracket.get("sl_order_id")
            tp_order_id = bracket.get("tp_order_id")

            if sl_order_id is None:
                logger.warning(
                    "SL order ID null for %s — placing protective stop",
                    symbol,
                )
                sl_order_id = _place_protective_stop(
                    symbol,
                    direction,
                    shares,
                    stop_loss,
                    dry_run,
                    order_manager,
                    connector,
                    contract_cache,
                    logger,
                )

            # Track in order monitor
            if order_monitor and sl_order_id:
                order_monitor.track(sl_order_id, symbol)
        else:
            logger.info(
                "[ENTRY] %s: Software-managed stop @ $%.4f (no IB bracket for spot crypto)",
                symbol,
                stop_loss,
            )

    # ── Real commission (overwrite estimate if available) ─────────────
    if not dry_run and order_manager and use_real_commissions and parent_order_id:
        real_comm = order_manager.get_real_commission(
            parent_order_id,
            timeout=commission_report_timeout,
        )
        if real_comm is not None:
            logger.info(
                "[ENTRY] %s: Real commission $%.4f (est: $%.4f)",
                symbol,
                real_comm,
                commission,
            )
            commission = real_comm
            position = dataclasses.replace(position, entry_commission=real_comm)

    # ── Create Bridge ─────────────────────────────────────────────────
    bridge = IBPositionBridge(
        position=position,
        orders=IBOrderState(
            parent_order_id=parent_order_id,  # type: ignore[arg-type]
            sl_order_id=sl_order_id,
            tp_order_id=tp_order_id,
            state="OPEN",
            current_trail_amount=trailing_amount or 0.0,
            is_native_trailing=trailing_amount is not None and sl_order_id is not None,
            ib_entry_commission=commission if (not dry_run and order_manager) else 0.0,
        ),
        last_ib_stop_price=stop_loss,
    )

    if positions_lock is not None:
        with positions_lock:
            positions[symbol] = bridge
    else:
        positions[symbol] = bridge
    state.cash = cash - cost
    state.total_commissions = total_commissions + commission

    log_decision_fn(
        "ENTER",
        symbol,
        f"{direction} @ ${entry_price:.2f}",
        {
            "shares": round(shares, 4),
            "stop_loss": round(stop_loss, 2),
            "target": round(target, 2),
            "commission": round(commission, 2),
            "score": signal.get("score", 0),
            "quality": signal.get("entry_quality", ""),
        },
    )

    logger.info(
        "ENTRY: %s %s x%.4f @ $%.2f (SL=$%.2f, TP=$%.2f)",
        symbol,
        direction.upper(),
        shares,
        entry_price,
        stop_loss,
        target,
    )

    # Telegram notification
    if notify_entry_fn is not None:
        notify_entry_fn(
            symbol=symbol,
            price=entry_price,
            shares=shares,
            direction=direction,
            stop_loss=stop_loss,
            target=target,
            score=signal.get("score", 0),
            risk_reward=signal.get("risk_reward", 0),
            quality=signal.get("entry_quality", ""),
            multiplier=multiplier,
            margin_cost=margin_cost_unit,
        )

    save_state_fn()
    return True, crypto_update
