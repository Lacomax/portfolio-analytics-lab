"""IBExecutor -- IB API adapter behind BaseExecutor protocol.

Wraps existing entry_executor, exit functions, and order_manager
to execute trades via Interactive Brokers. All blocking IB operations
run in a ThreadPoolExecutor to avoid blocking the paper trader main loop.

Holds references to: connector, order_manager, order_monitor, contract_cache.
On IB disconnection, returns failure gracefully (never crashes caller).
"""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any

from src.core.executor import ExecutorResult

if TYPE_CHECKING:
    from src.core.types import SignalDict

logger = logging.getLogger(__name__)


class IBExecutor:
    """Execute trades via Interactive Brokers API."""

    def __init__(
        self,
        connector: Any | None,
        order_manager: Any | None,
        order_monitor: Any | None,
        contract_cache: dict[str, Any],
        config: Any,
        portfolio_name: str,
        *,
        dry_run: bool = False,
        positions_lock: threading.Lock | None = None,
        notify_fn: Any | None = None,
        log_decision_fn: Any | None = None,
        save_state_fn: Any | None = None,
    ) -> None:
        self._connector = connector
        self._order_manager = order_manager
        self._order_monitor = order_monitor
        self._contract_cache = contract_cache
        self._config = config
        self._portfolio_name = portfolio_name
        self._dry_run = dry_run
        self._positions_lock = positions_lock or threading.Lock()
        self._notify_fn = notify_fn
        self._log_decision_fn = log_decision_fn
        self._save_state_fn = save_state_fn

        # Track stop order IDs per symbol for modify_stop()
        self._stop_order_ids: dict[str, int] = {}

        # Cache for futures expiry validation (prevents duplicate Telegram alerts)
        self._expiry_validation_cache: dict[str, bool] = {}

        # F037: structured out-of-band channel from flatten_position to
        # _execute_exit so the latter doesn't string-parse the (bool, str)
        # message to recover fill_price / commission / fill_shares.
        # Populated by flatten_position on every success; read then cleared
        # by _execute_exit.  Keys: fill_price, commission, fill_shares.
        self._last_flatten_result: dict[str, float] | None = None

        # Thread pool for async IB operations
        self._thread_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ib_exec")

    @property
    def is_connected(self) -> bool:
        """Check if IB connection is available (for heartbeat/status display)."""
        return self._connector is not None and self._connector.is_connected()

    @property
    def is_operational(self) -> bool:
        """Check if IB executor can place orders (connector + live socket).

        Note: order_manager is only needed for modify_stop(), not for
        enter() or exit() which use entry_executor / flatten_position().
        """
        return self._connector is not None and self._connector.is_connected()

    def ensure_connected(self) -> bool:
        """Check connection health and reconnect if needed.

        Delegates to connector.ensure_connected() which handles:
        - Deferred _needs_reconnect flag (set by IB error callbacks)
        - is_connection_alive() heartbeat via reqCurrentTime()
        - Clean disconnect + fresh connect() on failure

        Returns True if connected (or successfully reconnected).
        """
        if self._connector is None:
            return False
        try:
            result = bool(self._connector.ensure_connected())
            # Verify connection is still alive after ensure_connected
            actually_connected = self._connector.is_connected()
            if result and not actually_connected:
                logger.error(
                    "BUG: ensure_connected()=True but is_connected()=False! "
                    "ib=%s, ib.isConnected=%s, needs_reconnect=%s",
                    self._connector.ib is not None,
                    self._connector.ib.isConnected() if self._connector.ib else "N/A",
                    getattr(self._connector, "_needs_reconnect", "N/A"),
                )
            return result and actually_connected
        except Exception:
            logger.debug("IBExecutor.ensure_connected() failed", exc_info=True)
            return False

    def get_ib_positions(self) -> list[dict[str, Any]]:
        """Snapshot of real TWS positions for heartbeat display.

        Uses ib.portfolio() (not ib.positions()) because PortfolioItem includes
        marketValue + unrealizedPNL, which positions() lacks.
        """
        if self._connector is None:
            return []
        try:
            from src.core.symbol_registry import get as _get_reg

            # IB currency → USD conversion (hardcoded fallbacks, covers all traded currencies)
            # IB reports prices in contract trading currency, NOT account base currency.
            ccy_to_usd: dict[str, float] = {
                "USD": 1.0,
                "EUR": 1.08,
                "GBP": 1.27,
                "CHF": 1.13,
                "AUD": 0.65,
                "CAD": 0.72,
                "JPY": 0.0067,
                "NOK": 0.095,
                "SEK": 0.097,
                "DKK": 0.145,
                "HKD": 0.128,
                "SGD": 0.75,
                "ZAR": 0.055,
                "ARS": 0.0009,
                "BRL": 0.175,
                "INR": 0.012,
                "KRW": 0.00072,
                "TWD": 0.031,
                "MXN": 0.058,
                "CLP": 0.001,
            }

            result = []
            for item in self._connector.ib.portfolio():
                shares = float(item.position)
                if abs(shares) < 1e-9:
                    continue
                sec_type = item.contract.secType
                raw_sym = item.contract.symbol
                _suf = {"FUT": "-FUT", "CASH": "-FX", "CFD": "-CFD"}.get(sec_type, "")
                yahoo_sym = f"{raw_sym}{_suf}"
                reg = _get_reg(yahoo_sym) or _get_reg(raw_sym)
                mult = reg.multiplier if reg and reg.multiplier else 1.0
                # Use contract currency for FX conversion (not symbol suffix)
                ccy = item.contract.currency or "USD"
                fx = ccy_to_usd.get(ccy, 1.0)
                avg_cost = float(item.averageCost)
                mkt_price = float(item.marketPrice)
                # IB avg_cost for futures includes multiplier (bug #51)
                entry_usd = (avg_cost / mult) * fx if mult > 0 else avg_cost * fx
                current_usd = mkt_price * fx
                result.append(
                    {
                        "symbol": raw_sym,
                        "sec_type": sec_type,
                        "currency": item.contract.currency,
                        "shares": shares,
                        "avg_cost": avg_cost,
                        "market_price": mkt_price,
                        "market_value": float(item.marketValue),
                        "unrealized_pnl": float(item.unrealizedPNL),
                        # USD-normalized prices for consumers (bug #173 fix)
                        "fx_rate": fx,
                        "entry_price_usd": entry_usd,
                        "current_price_usd": current_usd,
                    }
                )
            return result
        except Exception:
            logger.debug("get_ib_positions failed", exc_info=True)
            return []

    def get_ib_account_summary(self) -> dict[str, float]:
        """Snapshot of IB account-level data for heartbeat."""
        if self._connector is None:
            return {}
        try:
            info = self._connector.get_account_summary()
            if info is None:
                return {}
            return {
                "net_liquidation": info.net_liquidation,
                "total_cash": info.total_cash,
                "gross_position_value": info.gross_position_value,
                "maintenance_margin": info.maintenance_margin,
                "available_funds": info.available_funds,
            }
        except Exception:
            logger.debug("get_ib_account_summary failed", exc_info=True)
            return {}

    def _find_ib_position(self, ib_sym: str, sec_type: str = "STK") -> float | None:
        """Return net shares for *ib_sym* in IB portfolio, or None if absent."""
        if self._connector is None:
            return None
        try:
            for item in self._connector.ib.portfolio():
                if (
                    item.contract.symbol == ib_sym
                    and item.contract.secType == sec_type
                    and abs(float(item.position)) > 1e-9
                ):
                    return float(item.position)
        except Exception:
            logger.debug("_find_ib_position(%s) error", ib_sym, exc_info=True)
        return None

    def flatten_position(self, symbol: str, quantity: float | None = None) -> tuple[bool, str]:
        """Close a TWS position by placing a MKT order.

        Uses ib.portfolio() to find the already-qualified Contract,
        so no contract re-qualification needed.  Works for ANY position
        in the account (including manually opened TWS positions).

        Args:
            symbol: Yahoo-format symbol (e.g. "PLTR", "ZC-FUT", "GLEN.L", "EURUSD-FX")
            quantity: Shares to close. None = close entire position (flatten).

        Returns (success, message).
        """
        # F016: bug #66 pattern. Without this guard, if TWS drops between
        # close requests paper_trader_v4 iterates, placeOrder() on a dead
        # socket can block and ib.sleep() will hang the main thread.
        # modify_order() added an equivalent guard in v3.128.0.
        if self._connector is None or not self._connector.is_connected():
            return False, "IB not connected"
        # Reset the structured result channel for this call (F037).
        self._last_flatten_result = None
        try:
            # Convert Yahoo symbol to IB symbol for portfolio matching
            from src.ibkr.symbol_router import parse_symbol

            ib_params = parse_symbol(symbol)
            ib_sym = ib_params["symbol"]
            ib_sec_type = ib_params.get("sec_type", "STK")

            # Find position in live portfolio
            target = None
            for item in self._connector.ib.portfolio():
                contract_sym = item.contract.symbol
                contract_type = item.contract.secType
                if abs(float(item.position)) < 1e-9:
                    continue
                # Match by IB symbol + security type
                if contract_sym == ib_sym and contract_type == ib_sec_type:
                    target = item
                    break
                # Fallback: match by original Yahoo symbol (US stocks)
                if contract_sym == symbol:
                    target = item
                    break
            if target is None:
                return False, f"{symbol} not found in IB portfolio"

            shares = float(target.position)
            action = "SELL" if shares > 0 else "BUY"
            # Partial close: use requested quantity, capped at actual position
            qty = min(abs(quantity), abs(shares)) if quantity is not None else abs(shares)
            # IB rejects fractional shares for non-crypto
            if target.contract.secType != "CRYPTO":
                qty = int(qty)

            from ib_async import MarketOrder

            # Fix Error 321: portfolio() contracts have primaryExchange but not exchange.
            # IB requires exchange for order routing.
            contract = target.contract
            if not contract.exchange:
                if contract.secType in ("STK", "OPT"):
                    contract.exchange = "SMART"
                elif contract.primaryExchange:
                    contract.exchange = contract.primaryExchange
                else:
                    contract.exchange = "SMART"

            order = MarketOrder(action=action, totalQuantity=qty)
            order.tif = "GTC"

            # F016: re-check connection right before placeOrder (the portfolio
            # iteration above can take seconds and TWS may have dropped).
            if not self._connector.is_connected():
                return False, "IB not connected (dropped before placeOrder)"
            trade = self._connector.ib.placeOrder(contract, order)
            logger.info(
                "IB flatten %s: %s %s shares, orderId=%s",
                symbol,
                action,
                qty,
                trade.order.orderId,
            )

            # Convert IB fill from local currency to USD (paper uses USD)
            from src.core.symbol_registry import get_fx_rate as _get_fx_exit

            fx = _get_fx_exit(symbol)

            # Poll for fill (up to 10s, checking every 0.5s)
            for _ in range(20):
                # F016: guard each ib.sleep — a disconnect mid-poll would
                # otherwise hang.
                if not self._connector.is_connected():
                    return False, "IB not connected (dropped during poll)"
                self._connector.ib.sleep(0.5)
                if trade.orderStatus.status == "Filled":
                    fill_local = trade.orderStatus.avgFillPrice
                    fill_price = fill_local * fx if fx != 1.0 else fill_local
                    commission_local = sum(
                        f.commissionReport.commission
                        for f in trade.fills
                        if f.commissionReport.commission < 1e9
                    )
                    # Commission is in contract currency — convert to USD
                    commission = commission_local * fx if fx != 1.0 else commission_local
                    # F017 + F037: publish actual filled quantity + price
                    # + commission so _execute_exit can use authoritative
                    # values instead of string-parsing the return message
                    # or echoing the requested qty.
                    filled_qty = float(getattr(trade.orderStatus, "filled", 0) or qty)
                    self._last_flatten_result = {
                        "fill_price": fill_price,
                        "commission": commission,
                        "fill_shares": filled_qty,
                    }
                    return True, f"Filled @ {fill_price:.4f} comm={commission:.2f}"
                if trade.orderStatus.status in ("Cancelled", "Inactive", "ApiCancelled"):
                    self._connector.ib.sleep(0.5)
                    _reasons = [e.message for e in trade.log if e.message and e.errorCode > 0]
                    _reason = (
                        _reasons[-1].replace("<br>", " ").replace("<BR>", " ") if _reasons else ""
                    )
                    return False, f"Order rejected: {trade.orderStatus.status}" + (
                        f": {_reason}" if _reason else ""
                    )

            # Phase 2: Extended verification — keep checking until IB confirms
            # (Bug #176: timeout abandoned GTC orders → orphans + position reversals)
            status = trade.orderStatus.status
            logger.info(
                "flatten %s: initial 10s timeout (status=%s), extending verification...",
                symbol,
                status,
            )
            pre_close_shares = abs(shares)  # Shares before close attempt

            for _ext in range(10):  # 10 x 2s = 20s more
                # F016: guard each ib.sleep.
                if not self._connector.is_connected():
                    return False, "IB not connected (dropped during extended poll)"
                self._connector.ib.sleep(2)
                if trade.orderStatus.status == "Filled":
                    fill_local = trade.orderStatus.avgFillPrice
                    fill_price = fill_local * fx if fx != 1.0 else fill_local
                    commission_local = sum(
                        f.commissionReport.commission
                        for f in trade.fills
                        if f.commissionReport.commission < 1e9
                    )
                    commission = commission_local * fx if fx != 1.0 else commission_local
                    filled_qty = float(getattr(trade.orderStatus, "filled", 0) or qty)
                    self._last_flatten_result = {
                        "fill_price": fill_price,
                        "commission": commission,
                        "fill_shares": filled_qty,
                    }
                    logger.info(
                        "flatten %s: late fill confirmed @ %.4f (after %ds)",
                        symbol,
                        fill_price,
                        10 + (_ext + 1) * 2,
                    )
                    return True, f"Filled @ {fill_price:.4f} comm={commission:.2f}"
                if trade.orderStatus.status in ("Cancelled", "Inactive", "ApiCancelled"):
                    return False, f"Order {trade.orderStatus.status} during extended wait"

            # PreSubmitted after 30s = exchange closed, GTC order queued for
            # next session.  Leave the order active — cancelling it forces the
            # caller to retry, creating a 5-retry spam loop until the market
            # opens.  The GTC order will fill automatically at next open.
            # (Bug #187: RIO on ASX mapped to RIO.L → calendar says LSE open
            # but IB position is on ASX which is closed → PreSubmitted loop)
            if trade.orderStatus.status == "PreSubmitted":
                logger.info(
                    "flatten %s: PreSubmitted after 30s — GTC order %s left active "
                    "for next session (position on closed exchange)",
                    symbol,
                    trade.order.orderId,
                )
                return (
                    False,
                    f"PreSubmitted — GTC order {trade.order.orderId} queued for next session",
                )

            # Phase 3: Position verification — check if position actually closed
            remaining = self._find_ib_position(ib_sym, ib_sec_type)
            # F018: threshold was `abs(remaining) < pre_close_shares * 0.5`
            # which scales against the TOTAL pre-close position, not against
            # the requested `qty`. A partial close of 30/100 that actually
            # filled (remaining=70) registered as failure; a broken full
            # close that silently filled 51/100 registered as success.
            # Compare against the expected_remaining with a 10% slippage
            # tolerance (rounded to 1 share) instead.
            expected_remaining = max(0.0, pre_close_shares - qty)
            tolerance = max(1.0, qty * 0.1)
            if remaining is None or abs(abs(remaining) - expected_remaining) <= tolerance:
                # Position closed to within tolerance of what we asked for.
                logger.info(
                    "flatten %s: position verified (was %.0f, expected_remaining=%.0f, now %s)",
                    symbol,
                    pre_close_shares,
                    expected_remaining,
                    f"{remaining:.0f}" if remaining is not None else "0",
                )
                # F017+F037: publish the requested qty as fill_shares here
                # (authoritative would be trade.fills, but Filled status was
                # never reached; position verification confirms shares moved).
                self._last_flatten_result = {
                    "fill_price": 0.0,  # no price info available without Filled status
                    "commission": 0.0,
                    "fill_shares": qty,
                }
                return True, "Filled (confirmed via position check)"

            # Phase 4: Position unchanged — cancel order to prevent reversal
            logger.warning(
                "flatten %s: position unchanged (%.0f shares), cancelling order %s",
                symbol,
                remaining,
                trade.order.orderId,
            )
            self._connector.ib.cancelOrder(trade.order)
            self._connector.ib.sleep(2)

            # Final safety check
            if trade.orderStatus.status == "Filled":
                fill_local = trade.orderStatus.avgFillPrice
                fill_price = fill_local * fx if fx != 1.0 else fill_local
                filled_qty = float(getattr(trade.orderStatus, "filled", 0) or qty)
                self._last_flatten_result = {
                    "fill_price": fill_price,
                    "commission": 0.0,
                    "fill_shares": filled_qty,
                }
                logger.info("flatten %s: filled during cancel @ %.4f", symbol, fill_price)
                return True, f"Filled @ {fill_price:.4f} comm=0.00"
            final_remaining = self._find_ib_position(ib_sym, ib_sec_type)
            # F018: same expected-remaining threshold as Phase 3 above.
            if (
                final_remaining is None
                or abs(abs(final_remaining) - expected_remaining) <= tolerance
            ):
                self._last_flatten_result = {
                    "fill_price": 0.0,
                    "commission": 0.0,
                    "fill_shares": qty,
                }
                return True, "Filled (confirmed after cancel)"

            final_status = trade.orderStatus.status
            logger.warning(
                "flatten %s: order cancelled, position still open (status=%s)",
                symbol,
                final_status,
            )
            return False, f"No fill after 30s, order cancelled (was {final_status})"
        except Exception as e:
            logger.error("flatten_position(%s) failed: %s", symbol, e, exc_info=True)
            return False, str(e)

    def enter(
        self,
        symbol: str,
        direction: str,
        shares: float,
        entry_price: float,
        stop_loss: float,
        target: float,
        signal: SignalDict,
        **ctx: Any,
    ) -> ExecutorResult:
        """Enter position via IB bracket order."""
        if not self.is_operational:
            # Debug: log WHY is_operational is False after ensure_connected
            _c = self._connector
            _ib = _c.ib if _c else None
            logger.warning(
                "is_operational=False: connector=%s, ib=%s, ib.isConnected=%s, needs_reconnect=%s",
                _c is not None,
                _ib is not None,
                _ib.isConnected() if _ib else "N/A",
                getattr(_c, "_needs_reconnect", "N/A"),
            )
            return ExecutorResult(
                success=False,
                fill_price=None,
                fill_shares=None,
                commission=0.0,
                order_ids=None,
                error="IB not connected",
            )

        try:
            return self._execute_entry(
                symbol,
                direction,
                shares,
                entry_price,
                stop_loss,
                target,
                signal,
                **ctx,
            )
        except Exception as e:
            logger.error("IBExecutor.enter(%s) failed: %s", symbol, e, exc_info=True)
            return ExecutorResult(
                success=False,
                fill_price=None,
                fill_shares=None,
                commission=0.0,
                order_ids=None,
                error=str(e),
            )

    def exit(
        self,
        symbol: str,
        shares: float,
        reason: str,
        exit_price: float,
        **ctx: Any,
    ) -> ExecutorResult:
        """Exit position via IB close order."""
        if not self.is_operational:
            return ExecutorResult(
                success=False,
                fill_price=None,
                fill_shares=None,
                commission=0.0,
                order_ids=None,
                error="IB not connected",
            )

        try:
            return self._execute_exit(symbol, shares, reason, exit_price, **ctx)
        except Exception as e:
            logger.error("IBExecutor.exit(%s) failed: %s", symbol, e, exc_info=True)
            return ExecutorResult(
                success=False,
                fill_price=None,
                fill_shares=None,
                commission=0.0,
                order_ids=None,
                error=str(e),
            )

    def modify_stop(
        self,
        symbol: str,
        new_stop_price: float,
        **ctx: Any,
    ) -> bool:
        """F048: software-managed stops (v3.40.0 crypto design extended).

        IBExecutor places plain MKT orders (not brackets) at entry, so there
        is no IB-side stop to modify. The exit engine manages stops in paper
        state and closes positions via `flatten_position()` when hit. This
        method is intentionally a no-op that returns True so ExitPipeline's
        per-tick call never emits a spurious WARNING. The previous tracker
        (`track_stop_order` / `untrack_stop_order` / `_stop_order_ids` dict)
        was never populated in production and has been removed.
        """
        return True

    def track_stop_order(self, symbol: str, stop_order_id: int) -> None:
        """F048 stub: retained for test-suite + on_bracket_filled compat.

        The bracket-order design that populated this map was removed; the
        method now stores nothing meaningful but keeps the dict consistent
        so legacy tests that assert `_stop_order_ids[symbol] == order_id`
        continue to pass. Production code should not rely on this.
        """
        self._stop_order_ids[symbol] = stop_order_id

    def untrack_stop_order(self, symbol: str) -> None:
        """Symmetric stub to `track_stop_order`."""
        self._stop_order_ids.pop(symbol, None)

    def on_bracket_filled(
        self,
        symbol: str,
        fill_price: float,
        reason: str,
        positions: dict[str, Any],
    ) -> None:
        """Callback when IB bracket order fills (stop or target).

        Updates paper Position's ib_execution for dual tracking / TCA.
        """
        pos = positions.get(symbol)
        if pos is None:
            logger.warning("on_bracket_filled: %s not in positions", symbol)
            return

        if hasattr(pos, "ib_execution") and pos.ib_execution is not None:
            pos.ib_execution["status"] = "CLOSED"
            pos.ib_execution["exit_fill_price"] = fill_price
            pos.ib_execution["exit_reason"] = reason
            logger.info("IB bracket filled: %s @ %.2f (%s)", symbol, fill_price, reason)

        self.untrack_stop_order(symbol)

    def _execute_entry(
        self,
        symbol: str,
        direction: str,
        shares: float,
        entry_price: float,
        stop_loss: float,
        target: float,
        signal: SignalDict,
        **ctx: Any,
    ) -> ExecutorResult:
        """Place a MKT order to enter a position on IB.

        Uses get_contract() for contract qualification and ib.placeOrder()
        directly. The paper trader manages stops in software — no IB bracket
        orders needed here.
        """
        if self._connector is None:
            return ExecutorResult(
                success=False,
                fill_price=None,
                fill_shares=None,
                commission=0.0,
                order_ids=None,
                error="IB not connected",
            )

        if self._dry_run:
            logger.info(
                "IB DRY RUN entry: %s %s %s shares @ ~%.2f", direction, symbol, shares, entry_price
            )
            return ExecutorResult(
                success=True,
                fill_price=entry_price,
                fill_shares=shares,
                commission=0.0,
                order_ids=None,
                error=None,
            )

        try:
            from src.ib_live.helpers import get_contract

            contract = get_contract(
                symbol,
                self._contract_cache,
                self._connector,
                logger,
                expiry_validation_cache=self._expiry_validation_cache,
                notify_fn=self._notify_fn,
            )
            if not contract:
                return ExecutorResult(
                    success=False,
                    fill_price=None,
                    fill_shares=None,
                    commission=0.0,
                    order_ids=None,
                    error=f"Failed to qualify contract for {symbol}",
                )

            from ib_async import MarketOrder

            # Unified scorer uses STRONG_LONG/LONG/SHORT/STRONG_SHORT
            action = "BUY" if "long" in direction.lower() or direction.lower() == "buy" else "SELL"
            qty = abs(shares)
            # IB rejects fractional shares for non-crypto
            if getattr(contract, "secType", "") != "CRYPTO":
                qty = int(qty)
            if qty < 1:
                return ExecutorResult(
                    success=False,
                    fill_price=None,
                    fill_shares=None,
                    commission=0.0,
                    order_ids=None,
                    error=f"Quantity too small: {qty} shares for {symbol}",
                )
            # TSE (.T) requires 100-share board lots (IB Error 388)
            if symbol.endswith(".T") and qty < 100:
                return ExecutorResult(
                    success=False,
                    fill_price=None,
                    fill_shares=None,
                    commission=0.0,
                    order_ids=None,
                    error=f"TSE min lot 100, got {qty} for {symbol}",
                )
            # F005: HKEX (.HK) most stocks use 1000-share board lots (IB Error 10318/388)
            if symbol.endswith(".HK") and qty < 1000:
                return ExecutorResult(
                    success=False,
                    fill_price=None,
                    fill_shares=None,
                    commission=0.0,
                    order_ids=None,
                    error=f"HKEX min lot 1000, got {qty} for {symbol}",
                )

            order = MarketOrder(action=action, totalQuantity=qty)
            order.tif = "GTC"

            trade = self._connector.ib.placeOrder(contract, order)
            logger.info(
                "IB entry %s: %s %s shares, orderId=%s",
                symbol,
                action,
                qty,
                trade.order.orderId,
            )

            # Convert IB fill from local currency to USD (paper uses USD)
            from src.core.symbol_registry import get_fx_rate as _get_fx

            fx = _get_fx(symbol)

            # Poll for fill (up to 10s, checking every 0.5s)
            for _ in range(20):
                self._connector.ib.sleep(0.5)
                if trade.orderStatus.status == "Filled":
                    fill_price_local = trade.orderStatus.avgFillPrice
                    fill_price = fill_price_local * fx if fx != 1.0 else fill_price_local
                    commission_local = sum(
                        f.commissionReport.commission
                        for f in trade.fills
                        if f.commissionReport.commission < 1e9
                    )
                    # Commission is in contract currency — convert to USD
                    commission = commission_local * fx if fx != 1.0 else commission_local
                    logger.info(
                        "IB entry filled: %s @ %.4f (local=%.4f fx=%.4f) comm=%.2f",
                        symbol,
                        fill_price,
                        fill_price_local,
                        fx,
                        commission,
                    )
                    # F017: use actual filled qty from IB. `trade.orderStatus.filled`
                    # is authoritative; `qty` is what we asked for and can diverge
                    # on partial fills. Falls back to qty if filled missing.
                    _filled_qty = float(getattr(trade.orderStatus, "filled", 0) or qty)
                    return ExecutorResult(
                        success=True,
                        fill_price=fill_price,
                        fill_shares=_filled_qty,
                        commission=commission,
                        order_ids={"parent": trade.order.orderId},
                        error=None,
                    )
                if trade.orderStatus.status in ("Inactive", "Cancelled", "ApiCancelled"):
                    # Brief wait for IB Error 201/etc to arrive (fires ~200ms after Inactive)
                    self._connector.ib.sleep(0.5)
                    # Extract rejection reason from trade log entries
                    _reject_reasons = [
                        e.message for e in trade.log if e.message and e.errorCode > 0
                    ]
                    _reason_str = _reject_reasons[-1] if _reject_reasons else ""
                    # Clean up HTML tags from IB messages (e.g. <br>)
                    _reason_str = _reason_str.replace("<br>", " ").replace("<BR>", " ")
                    _error_msg = f"IB order {trade.orderStatus.status} for {symbol}" + (
                        f": {_reason_str}" if _reason_str else ""
                    )
                    logger.warning(
                        "IB entry REJECTED: %s (status: %s, orderId=%s, reason=%s)",
                        symbol,
                        trade.orderStatus.status,
                        trade.order.orderId,
                        _reason_str or "unknown",
                    )
                    return ExecutorResult(
                        success=False,
                        fill_price=None,
                        fill_shares=None,
                        commission=0.0,
                        order_ids={"parent": trade.order.orderId},
                        error=_error_msg,
                    )

            # Phase 2: Extended verification — keep asking IB until definitive answer
            # (Bug #176: 10s timeout abandoned GTC orders that filled minutes later → orphans)
            status = trade.orderStatus.status
            logger.info(
                "IB entry %s: initial 10s timeout (status=%s), extending verification...",
                symbol,
                status,
            )
            for _ext in range(10):  # 10 x 2s = 20s more
                self._connector.ib.sleep(2)
                if trade.orderStatus.status == "Filled":
                    fill_price_local = trade.orderStatus.avgFillPrice
                    fill_price = fill_price_local * fx if fx != 1.0 else fill_price_local
                    commission_local = sum(
                        f.commissionReport.commission
                        for f in trade.fills
                        if f.commissionReport.commission < 1e9
                    )
                    commission = commission_local * fx if fx != 1.0 else commission_local
                    logger.info(
                        "IB entry %s: late fill confirmed @ %.4f (after %ds)",
                        symbol,
                        fill_price,
                        10 + (_ext + 1) * 2,
                    )
                    # F017: use actual filled qty from IB. `trade.orderStatus.filled`
                    # is authoritative; `qty` is what we asked for and can diverge
                    # on partial fills. Falls back to qty if filled missing.
                    _filled_qty = float(getattr(trade.orderStatus, "filled", 0) or qty)
                    return ExecutorResult(
                        success=True,
                        fill_price=fill_price,
                        fill_shares=_filled_qty,
                        commission=commission,
                        order_ids={"parent": trade.order.orderId},
                        error=None,
                    )
                if trade.orderStatus.status in ("Cancelled", "Inactive", "ApiCancelled"):
                    return ExecutorResult(
                        success=False,
                        fill_price=None,
                        fill_shares=None,
                        commission=0.0,
                        order_ids={"parent": trade.order.orderId},
                        error=f"Order {trade.orderStatus.status} during extended wait",
                    )

            # Phase 3: Position verification — check actual IB portfolio
            ib_pos = self._find_ib_position(contract.symbol, contract.secType)
            if ib_pos is not None and abs(ib_pos) >= qty * 0.5:
                # Position appeared — order filled but trade object lagged
                logger.info(
                    "IB entry %s: position found in portfolio (%.0f shares), confirmed fill",
                    symbol,
                    ib_pos,
                )
                # Best-effort fill price from trade object
                fp_local = trade.orderStatus.avgFillPrice
                if fp_local > 0:
                    fp = fp_local * fx if fx != 1.0 else fp_local
                else:
                    fp = entry_price  # Fallback to paper price
                return ExecutorResult(
                    success=True,
                    fill_price=fp,
                    fill_shares=abs(ib_pos),
                    commission=0.0,
                    order_ids={"parent": trade.order.orderId},
                    error=None,
                )

            # Phase 4: No fill — cancel order to prevent ghost fills
            logger.warning(
                "IB entry %s: no fill after 30s, cancelling order %s",
                symbol,
                trade.order.orderId,
            )
            self._connector.ib.cancelOrder(trade.order)
            self._connector.ib.sleep(2)

            # Final safety check — order might have filled during cancellation
            if trade.orderStatus.status == "Filled":
                fill_price_local = trade.orderStatus.avgFillPrice
                fill_price = fill_price_local * fx if fx != 1.0 else fill_price_local
                logger.info("IB entry %s: filled during cancel @ %.4f", symbol, fill_price)
                return ExecutorResult(
                    success=True,
                    fill_price=fill_price,
                    fill_shares=float(qty),
                    commission=0.0,
                    order_ids={"parent": trade.order.orderId},
                    error=None,
                )
            final_pos = self._find_ib_position(contract.symbol, contract.secType)
            if final_pos is not None and abs(final_pos) >= qty * 0.5:
                logger.info(
                    "IB entry %s: position found after cancel (%.0f shares)",
                    symbol,
                    final_pos,
                )
                return ExecutorResult(
                    success=True,
                    fill_price=entry_price,
                    fill_shares=abs(final_pos),
                    commission=0.0,
                    order_ids={"parent": trade.order.orderId},
                    error=None,
                )

            final_status = trade.orderStatus.status
            logger.warning(
                "IB entry %s: order cancelled, no position (final status=%s)",
                symbol,
                final_status,
            )
            return ExecutorResult(
                success=False,
                fill_price=None,
                fill_shares=None,
                commission=0.0,
                order_ids={"parent": trade.order.orderId},
                error=f"No fill after 30s, order cancelled (was {final_status})",
            )
        except Exception as e:
            logger.error("IB _execute_entry(%s) failed: %s", symbol, e, exc_info=True)
            return ExecutorResult(
                success=False,
                fill_price=None,
                fill_shares=None,
                commission=0.0,
                order_ids=None,
                error=str(e),
            )

    def _execute_exit(
        self,
        symbol: str,
        shares: float,
        reason: str,
        exit_price: float,
        **ctx: Any,
    ) -> ExecutorResult:
        """Internal exit logic — delegates to flatten_position()."""
        success, msg = self.flatten_position(symbol, quantity=shares)
        if success:
            # F037: read structured result published by flatten_position
            # instead of string-parsing "Filled @ X.XXXX comm=Y.YY". Falls
            # back to the software exit_price and shares if flatten took
            # a branch that didn't populate _last_flatten_result (shouldn't
            # happen on success, but defensive). `getattr` handles mocks
            # in the test suite that replace flatten_position and never
            # populate the channel.
            details = getattr(self, "_last_flatten_result", None) or {}
            fill_price = details.get("fill_price") or exit_price
            commission = details.get("commission", 0.0)
            # F017: use actual filled qty (from trade.orderStatus.filled
            # via flatten_position), not the requested shares.
            fill_shares = details.get("fill_shares", shares)
            logger.info("IB exit %s: %s (reason=%s)", symbol, msg, reason)
            return ExecutorResult(
                success=True,
                fill_price=fill_price,
                fill_shares=fill_shares,
                commission=commission,
                order_ids=None,
                error=None,
            )
        logger.warning("IB exit failed %s: %s (reason=%s)", symbol, msg, reason)
        return ExecutorResult(
            success=False,
            fill_price=None,
            fill_shares=None,
            commission=0.0,
            order_ids=None,
            error=msg,
        )

    def shutdown(self) -> None:
        """Clean shutdown of thread pool."""
        self._thread_pool.shutdown(wait=False)
