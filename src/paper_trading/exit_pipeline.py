"""
Exit Pipeline - Exit Orchestration for Paper Trading
=====================================================

Handles all exit-related operations:
  - _update_all_positions: Main position update loop
  - _update_position: Core evaluate_exit delegation + EOD checks
  - _exit_position / _partial_exit_position: Position closure
  - _check_smart_exits / _check_hybrid_exits / _check_carver_exits / _check_max_exits
  - Signal-aware trailing stop logic (V1 reset, V2 hold)
  - Protective close checks
  - EOD / sector movement checks

The actual exit math is in src/core/exit_engine.py; this module is the
I/O wrapper that checks calendar, fetches prices, and handles notifications.

Extracted from paper_trader_v4.py (Phase 4 of Task #14).

Created: 2026-02-07
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from src.config import get_config
from src.core import (
    SECTOR_CORRELATIONS,
    Position,
    Trade,
    TradingConfig,
    calculate_commission,
    check_smart_partial_exit,
    evaluate_exit,
)
from src.core.asset_class import AssetClass
from src.core.symbol_registry import get_price_in_usd
from src.utils.automation import get_adaptive_atr_multiplier
from src.utils.notification_queue import (
    add_exit_notification,
    add_partial_exit_notification,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.paper_trading.portfolio import Portfolio
    from src.paper_trading.state_manager import StateManager

logger = logging.getLogger(__name__)


def _resolve_recorded_commissions(
    position: Position,
    paper_entry_estimate: float,
    paper_exit_estimate: float,
) -> tuple[float, float]:
    """Pick real IB commissions when ``ib_execution`` carries them, paper
    estimates otherwise. Used at Trade-record creation time so the historical
    record reflects what IB actually charged us, while the paper estimator
    keeps running for decision-time logic (sizing, ``calculate_dynamic_breakeven_pct``,
    ``min_profit_fee_ratio`` filter).

    Convention:
    - ``ib_execution.commission`` (set at entry-fill success in
      ``paper_trader_v4.py:_process_ib_entry``) → entry fee
    - ``ib_execution.exit_commission`` (set in ``_sync_ib_exit`` on success) → exit fee
    - Either may be missing (paper-only positions, IB exit not yet completed,
      or commission report dropped). ``is not None`` keeps a real ``0.0`` from
      being treated as "no data" (genuine zero-fee fills exist on certain
      promotional accounts and exchange-cleared products).

    Recorded commission diverging from ``portfolio.total_commissions``
    (still tracked in paper-estimate terms after PR #51) is intentional —
    the trade-record is the historical truth, the accumulator is the paper
    operating budget. /metrics IB row uses trade fields directly so its
    output gets more accurate immediately; /status's equity-derived realised
    keeps using the paper accumulator. See audit 2026-04-30.
    """
    ib = position.ib_execution
    if ib is None:
        return paper_entry_estimate, paper_exit_estimate
    real_entry = ib.get("commission")
    real_exit = ib.get("exit_commission")
    entry = float(real_entry) if real_entry is not None else paper_entry_estimate
    exit_ = float(real_exit) if real_exit is not None else paper_exit_estimate
    return entry, exit_


class ExitPipeline:
    """Orchestrates exit decisions and position updates across all portfolios.

    Performs I/O-dependent checks (EOD, price updates, sector movements)
    then delegates to src/core/exit_engine for pure exit logic.

    Args:
        config: Trading configuration.
        scanner: Scanner instance for price/data fetching and signal checks.
        calendar: Trading calendar for market hours / EOD.
        entry_pipeline: EntryPipeline for cooling period updates.
        state_manager: StateManager for decision logging.
        portfolios: Dict of portfolio_key -> Portfolio.
        logger_instance: Logger to use.
    """

    def __init__(
        self,
        config: TradingConfig,
        scanner: Any,
        calendar: Any,
        entry_pipeline: Any,
        state_manager: StateManager,
        portfolios: dict[str, Portfolio],
        logger_instance: logging.Logger | None = None,
        current_vix_getter: Callable[[], float] | None = None,
        ib_executor: Any = None,
    ):
        self.config = config
        self.scanner = scanner
        self.calendar = calendar
        self.entry_pipeline = entry_pipeline
        self.state_manager = state_manager
        self.portfolios = portfolios
        self._logger = logger_instance or logger
        self._current_vix_getter = current_vix_getter
        self._ib_executor = ib_executor

        self._cfg = get_config()

    # =========================================================================
    # IB SYNC HELPERS
    # =========================================================================

    def _sync_ib_stop(self, symbol: str, position: Position) -> None:
        """Sync trailing stop to IB bracket if position is IB-backed."""
        if (
            self._ib_executor is None
            or position.ib_execution is None
            or position.ib_execution.get("status") != "OPEN"
        ):
            return

        # Bug #66: Skip IB stop sync if connection is down.
        # During TWS instability, is_connected can flip rapidly.
        # modify_stop() has its own guard, but checking here avoids
        # unnecessary log noise from the OrderManager.
        if not self._ib_executor.is_connected:
            return

        current_ib_stop = position.ib_execution.get("current_stop", 0.0)
        if abs(position.stop_loss - current_ib_stop) > 0.01:
            success = self._ib_executor.modify_stop(symbol, position.stop_loss)
            if success:
                position.ib_execution["current_stop"] = position.stop_loss
                self._logger.debug("IB stop synced: %s -> %.2f", symbol, position.stop_loss)

    def _sync_ib_exit(
        self,
        symbol: str,
        position: Position,
        reason: str,
        exit_price: float,
        portfolio_name: str = "",
    ) -> None:
        """Notify IB executor when an IB-backed position is closed.

        If the symbol's market is closed, queues the exit to
        ``data/ib_close_requests.json`` for deferred processing at next open.
        """
        if (
            self._ib_executor is None
            or position.ib_execution is None
            or position.ib_execution.get("status") != "OPEN"
        ):
            return

        # Check market hours — derivatives (futures/forex/CFD) trade ~23h, skip check
        # Bug Monkey C6: CFDs also trade ~23h, must skip calendar check
        if (
            self.calendar
            and AssetClass.for_symbol(symbol).is_equity_like
            and not self.calendar.is_market_open(symbol)
        ):
            self._queue_ib_close_request(symbol, reason)
            position.ib_execution["status"] = "PENDING_EXIT"
            self._logger.warning(
                "IB exit deferred: %s market closed, queued for next open (reason=%s)",
                symbol,
                reason,
            )
            return

        ib_result = self._ib_executor.exit(symbol, position.shares, reason, exit_price)
        if ib_result.success:
            position.ib_execution["status"] = "CLOSED"
            position.ib_execution["exit_fill_price"] = ib_result.fill_price
            position.ib_execution["exit_paper_price"] = exit_price
            position.ib_execution["exit_commission"] = ib_result.commission
            position.ib_execution["exit_reason"] = reason
            _slip = (ib_result.fill_price or exit_price) - exit_price
            self._logger.info(
                "IB exit synced: %s reason=%s ib_fill=%.4f paper=%.4f slippage=%.4f",
                symbol,
                reason,
                ib_result.fill_price or 0.0,
                exit_price,
                _slip,
            )
            # Notify IB exit via Telegram
            try:
                _ib_entry = position.ib_execution.get("fill_price", position.entry_price)
                _ib_pnl = (
                    ((ib_result.fill_price or exit_price) - _ib_entry)
                    * position.shares
                    * position.multiplier
                )
                if position.direction == "short":
                    _ib_pnl = -_ib_pnl
                add_exit_notification(
                    f"IB {portfolio_name}" if portfolio_name else "IB",
                    symbol,
                    _ib_pnl,
                    (_ib_pnl / (position.entry_price * position.shares * position.multiplier) * 100)
                    if position.entry_price > 0
                    else 0,
                    reason,
                    _ib_entry,
                    ib_result.fill_price or exit_price,
                    position.direction,
                    entry_time=position.entry_time.isoformat() if position.entry_time else "",
                )
            except Exception as e:
                self._logger.debug("IB exit notification error: %s", e)
        else:
            self._logger.warning(
                "IB exit failed for %s: %s (paper exit proceeds, queuing retry)",
                symbol,
                ib_result.error,
            )
            # Queue retry so the IB position doesn't become an orphan
            self._queue_ib_close_request(symbol, reason)
            # Notify IB exit failure via Telegram
            try:
                add_exit_notification(
                    f"IB {portfolio_name}" if portfolio_name else "IB",
                    symbol,
                    0,
                    0,
                    f"IB EXIT FAILED: {ib_result.error} (retry queued)",
                    position.entry_price,
                    exit_price,
                    position.direction,
                )
            except Exception as e:
                self._logger.debug("IB exit failure notification error: %s", e)

    def _sync_ib_partial_exit(
        self, symbol: str, position: Position, shares_to_close: float, reason: str
    ) -> None:
        """Sync a partial exit to IB — close matching shares on broker side.

        Tracks partial exits in ib_execution["partial_exits"] list and updates
        remaining IB shares so the final exit only closes what's left.
        """
        if self._ib_executor is None:
            return

        ib_result = self._ib_executor.exit(symbol, shares_to_close, reason, position.current_price)
        if ib_result.success:
            ib_exec = position.ib_execution
            if ib_exec is None:
                return
            # Track partial exit history
            ib_exec.setdefault("partial_exits", []).append(
                {
                    "shares": ib_result.fill_shares or shares_to_close,
                    "fill_price": ib_result.fill_price,
                    "commission": ib_result.commission,
                    "reason": reason,
                }
            )
            # Update remaining IB shares for accurate final exit
            orig = float(ib_exec.get("fill_shares") or 0)
            closed = ib_result.fill_shares or shares_to_close
            ib_exec["remaining_ib_shares"] = max(0, orig - closed)
            self._logger.info(
                "IB partial exit synced: %s -%s shares (remaining IB: %s)",
                symbol,
                closed,
                ib_exec["remaining_ib_shares"],
            )
            # Telegram notification
            self._send_ib_exit_notification(
                symbol, ib_result, reason, position.entry_price, position.direction, partial=True
            )
        else:
            # F043: partial-exit failure used to log-and-forget, leaving
            # paper at reduced shares while IB retained the full position.
            # Match _sync_ib_exit behaviour: queue a retry via the IB close
            # request file and notify the user. The reconciler then has the
            # info it needs to distinguish a failed partial from a fresh
            # IB-only position.
            self._logger.warning(
                "IB partial exit FAILED for %s: %s (queueing retry)",
                symbol,
                ib_result.error,
            )
            self._queue_ib_close_request(symbol, f"DEFERRED_PARTIAL:{reason}")
            try:
                add_exit_notification(
                    "IB",
                    symbol,
                    0,
                    0,
                    f"IB PARTIAL EXIT FAILED: {ib_result.error} (retry queued)",
                    position.entry_price,
                    position.current_price,
                    position.direction,
                )
            except Exception as e:
                self._logger.debug("IB partial-exit failure notification error: %s", e)

    def _send_ib_exit_notification(
        self,
        symbol: str,
        ib_result: Any,
        reason: str,
        entry_price: float,
        direction: str,
        partial: bool = False,
    ) -> None:
        """Send Telegram notification for IB exit (partial or full)."""
        try:
            fill = ib_result.fill_price or entry_price
            label = "IB PARTIAL" if partial else "IB"
            pnl = (fill - entry_price) * (ib_result.fill_shares or 0)
            if "short" in direction.lower():
                pnl = -pnl
            add_exit_notification(label, symbol, pnl, 0, reason, entry_price, fill, direction)
        except Exception as e:
            self._logger.debug("IB exit notification error: %s", e)

    def _queue_ib_close_request(self, symbol: str, reason: str) -> None:
        """Queue a deferred IB close request (dedup by symbol)."""
        from src.utils.close_queue import append_ib_close_requests

        try:
            append_ib_close_requests(
                [
                    {
                        "symbol": symbol,
                        "requested_at": datetime.now(tz=UTC).isoformat(),
                        "reason": f"DEFERRED_{reason}",
                        "retry_count": 0,
                    }
                ]
            )
        except Exception as e:
            self._logger.debug("Failed to queue IB close request: %s", e, exc_info=True)

    # =========================================================================
    # FULL POSITION EXIT
    # =========================================================================

    def exit_position(
        self,
        portfolio: Portfolio,
        symbol: str,
        reason: str,
        exit_price_override: float | None = None,
    ) -> bool:
        """Exit a full position."""
        if symbol not in portfolio.positions:
            return False

        position = portfolio.positions[symbol]
        price = exit_price_override if exit_price_override is not None else position.current_price

        if price is None or price <= 0:
            self._logger.error(f"Invalid exit price {price} for {symbol}, skipping exit")
            return False

        # Sync IB exit for ALL exit paths (ROLL, SECTOR_MOVE, MANUAL, etc.)
        self._sync_ib_exit(symbol, position, reason, price, portfolio.name)

        # Commission using core (paper estimate)
        commission = calculate_commission(
            position.shares,
            price,
            symbol,
            self.config.commissions,
            self.config.leveraged_etfs,
        )
        # NOTE: do NOT add ``ib_execution.exit_commission`` to
        # ``portfolio.total_commissions`` here — line ~432 below already adds
        # the paper-estimated ``commission`` for the same exit, and a second
        # increment would double-count the fee in the accumulator. The real IB
        # exit commission stays on ``ib_execution.exit_commission`` for TCA /
        # ``/slippage`` analysis. See incident 2026-04-29: pre-fix CARVER
        # ``total_commissions`` was inflated by ~$250 over ~56 IB exits, which
        # propagated into ``/status``'s back-computed ``Realized``.

        # P&L (multiplier-aware for futures/forex)
        if position.direction == "long":
            pnl = (price - position.entry_price) * position.shares * position.multiplier
        else:
            pnl = (position.entry_price - price) * position.shares * position.multiplier

        pnl_pct = position.get_pnl_pct(price)

        # Net P&L after commission
        net_pnl = pnl - commission - position.entry_commission

        # Include exit price in MAE/MFE tracking (exit is a data point)
        position.update_mae_mfe(price)

        # Generate position ID for linking partial + final trades
        pos_id = (
            f"{symbol}_{position.entry_time.isoformat()}"
            if position.entry_time
            else f"{symbol}_{id(position)}"
        )

        # Use real IB commissions in the trade record when available, paper
        # estimates otherwise. The estimator already ran at decision time
        # (sizing/breakeven); now we record what IB actually charged.
        recorded_entry_comm, recorded_exit_comm = _resolve_recorded_commissions(
            position, position.entry_commission, commission
        )

        # Create trade record using core Trade type
        trade = Trade(
            symbol=symbol,
            direction=position.direction,
            entry_price=position.entry_price,
            exit_price=price,
            shares=position.shares,
            pnl=pnl,
            pnl_pct=pnl_pct,
            exit_reason=reason,
            entry_time=position.entry_time,
            exit_time=datetime.now(tz=UTC),
            entry_commission=recorded_entry_comm,
            exit_commission=recorded_exit_comm,
            signal_quality=position.signal_quality,
            signal_score=position.signal_score,
            signal_price=position.signal_price,
            mae=position.mae,
            mfe=position.mfe,
            stop_loss=position.stop_loss,
            target=position.target,
            is_partial=False,
            position_id=pos_id,
            ib_execution=dict(position.ib_execution) if position.ib_execution else None,
            multiplier=position.multiplier,
            contract_month=position.contract_month,
        )

        portfolio.trades.append(trade)
        # Persist to V4-DB ``trades`` table when ``trading_db`` was wired.
        # No-op when DB is unavailable; JSON shadow above is canonical
        # in either path. Only full closes are persisted — partials would
        # over-count in ``aggregate_counters`` since the DB schema has no
        # ``is_partial`` column. Future PR can extend schema if partial
        # cash-flow analytics are needed.
        self.state_manager.persist_trade(trade, portfolio.name)

        # Update cash (margin-aware for CFDs/futures, notional for stocks/crypto)
        if position.margin_cost > 0:
            # Margin instrument: release margin + realized P&L
            d_sign = 1 if position.direction == "long" else -1
            pnl_cash = (
                position.shares * (price - position.entry_price) * position.multiplier * d_sign
            )
            portfolio.cash += position.margin_cost * position.shares + pnl_cash - commission
        elif position.direction == "long":
            portfolio.cash += position.shares * price * position.multiplier - commission
        else:
            portfolio.cash += (
                position.shares * (2 * position.entry_price - price) * position.multiplier
                - commission
            )
        portfolio.total_commissions += commission

        # Recently closed tracking
        portfolio.recently_closed[symbol] = datetime.now(tz=UTC)

        # Remove position
        del portfolio.positions[symbol]

        # Update cooling period
        self.entry_pipeline.update_cooling_period(portfolio, trade)

        self._logger.info(
            f"[{portfolio.name}] EXIT {symbol} @ ${price:.2f} "
            f"(P&L=${pnl:.2f} / {pnl_pct:.1f}%, Net=${net_pnl:.2f}, "
            f"Reason={reason})"
        )

        self.state_manager.log_decision(
            "EXIT",
            portfolio.name,
            symbol,
            reason,
            {
                "price": price,
                "pnl": pnl,
                "pnl_pct": pnl_pct,
                "net_pnl": net_pnl,
                "commission": commission,
                "hold_time": str(
                    datetime.now(tz=UTC)
                    - (
                        position.entry_time
                        if position.entry_time.tzinfo
                        else position.entry_time.replace(tzinfo=UTC)
                    )
                )
                if position.entry_time
                else "unknown",
            },
        )

        try:
            add_exit_notification(
                portfolio.name,
                symbol,
                pnl,
                pnl_pct,
                reason,
                position.entry_price,
                price,
                position.direction,
                entry_time=position.entry_time.isoformat() if position.entry_time else "",
            )
        except Exception as e:
            self._logger.warning(f"Exit notification error: {e}")

        return True

    # =========================================================================
    # PARTIAL EXIT
    # =========================================================================

    def partial_exit_position(
        self, portfolio: Portfolio, symbol: str, shares_to_close: float, reason: str
    ) -> bool:
        """Execute a partial exit (SMART A1)."""
        if symbol not in portfolio.positions:
            return False

        position = portfolio.positions[symbol]
        price = position.current_price

        if shares_to_close >= position.shares:
            return self.exit_position(portfolio, symbol, reason)

        # Sync partial exit to IB (closes matching shares on IB side)
        if (
            self._ib_executor is not None
            and position.ib_execution is not None
            and position.ib_execution.get("status") == "OPEN"
        ):
            self._sync_ib_partial_exit(symbol, position, shares_to_close, reason)

        # Commission using core
        exit_commission = calculate_commission(
            shares_to_close,
            price,
            symbol,
            self.config.commissions,
            self.config.leveraged_etfs,
        )

        # P&L for partial (multiplier-aware for futures/forex)
        if position.direction == "long":
            gross_pnl = (price - position.entry_price) * shares_to_close * position.multiplier
        else:
            gross_pnl = (position.entry_price - price) * shares_to_close * position.multiplier

        # Pro-rate entry commission
        original = position.original_shares if position.original_shares > 0 else position.shares
        entry_commission_portion = (
            position.entry_commission * (shares_to_close / original) if original > 0 else 0
        )

        pnl = gross_pnl  # GROSS, consistent with full exit (fees tracked separately)
        pnl_pct = position.get_pnl_pct(price)

        # Include exit price in MAE/MFE tracking (exit is a data point)
        position.update_mae_mfe(price)

        pos_id = (
            f"{symbol}_{position.entry_time.isoformat()}"
            if position.entry_time
            else f"{symbol}_{id(position)}"
        )

        trade = Trade(
            symbol=symbol,
            direction=position.direction,
            entry_price=position.entry_price,
            exit_price=price,
            shares=shares_to_close,
            pnl=pnl,
            pnl_pct=pnl_pct,
            exit_reason=reason,
            entry_time=position.entry_time,
            exit_time=datetime.now(tz=UTC),
            entry_commission=entry_commission_portion,
            exit_commission=exit_commission,
            signal_quality=position.signal_quality,
            signal_score=position.signal_score,
            signal_price=position.signal_price,
            mae=position.mae,
            mfe=position.mfe,
            stop_loss=position.stop_loss,
            target=position.target,
            is_partial=True,
            position_id=pos_id,
            ib_execution=dict(position.ib_execution) if position.ib_execution else None,
            multiplier=position.multiplier,
            contract_month=position.contract_month,
        )

        portfolio.trades.append(trade)

        # Update cash (margin-aware for CFDs/futures, notional for stocks/crypto)
        if position.margin_cost > 0:
            d_sign = 1 if position.direction == "long" else -1
            pnl_cash = (
                shares_to_close * (price - position.entry_price) * position.multiplier * d_sign
            )
            portfolio.cash += position.margin_cost * shares_to_close + pnl_cash - exit_commission
        elif position.direction == "long":
            portfolio.cash += shares_to_close * price * position.multiplier - exit_commission
        else:
            portfolio.cash += (
                shares_to_close * (2 * position.entry_price - price) * position.multiplier
                - exit_commission
            )
        portfolio.total_commissions += exit_commission

        # Reduce position (shares AND proportional entry commission)
        position.shares -= shares_to_close
        position.entry_commission = max(0.0, position.entry_commission - entry_commission_portion)
        position.partial_exit_done = True

        self._logger.info(
            f"[{portfolio.name}] PARTIAL EXIT {symbol} "
            f"x{shares_to_close:.4f} @ ${price:.2f} "
            f"(P&L=${pnl:.2f}, Reason={reason})"
        )

        self.state_manager.log_decision(
            "PARTIAL_EXIT",
            portfolio.name,
            symbol,
            reason,
            {
                "shares_closed": shares_to_close,
                "shares_remaining": position.shares,
                "price": price,
                "pnl": pnl,
            },
        )

        try:
            shares_closed_pct = (shares_to_close / original) * 100 if original > 0 else 50.0
            add_partial_exit_notification(portfolio.name, symbol, pnl_pct, shares_closed_pct, pnl)
        except Exception as e:
            self._logger.warning(f"Partial exit notification error: {e}")

        return True

    # =========================================================================
    # OVERNIGHT HOLD OVERRIDE
    # =========================================================================

    def _should_hold_overnight(
        self, _symbol: str, position: Position, current_vix: float | None = None
    ) -> bool:
        """Check if position should hold overnight instead of EOD close.

        All conditions must be true:
        1. overnight_holding.enabled = true
        2. overnight_holding.stocks.allow_overnight_stocks = true
        3. Day is Mon-Thu (configurable per day)
        4. Position P&L > protective_close_loss_pct (default -2%)
        5. VIX < protective_close_vix (default 30)
        """
        oh_cfg = self._cfg._raw.get("overnight_holding", {})
        if not oh_cfg.get("enabled", False):
            return False

        stocks_cfg = oh_cfg.get("stocks", {})
        if not stocks_cfg.get("allow_overnight_stocks", False):
            return False

        # Check day of week (0=Mon, 4=Fri)
        weekday = datetime.now(tz=UTC).weekday()
        day_keys = [
            "hold_monday",
            "hold_tuesday",
            "hold_wednesday",
            "hold_thursday",
            "hold_friday",
        ]
        if weekday > 4 or not stocks_cfg.get(day_keys[weekday], False):
            return False

        # Protective close: loss too large
        loss_threshold = stocks_cfg.get("protective_close_loss_pct", -2.0)
        if position.entry_price > 0 and position.current_price is not None:
            pnl_pct = (position.current_price - position.entry_price) / position.entry_price * 100
            if position.direction == "short":
                pnl_pct = -pnl_pct
            if pnl_pct < loss_threshold:
                return False

        # Protective close: VIX too high
        vix_threshold: float = stocks_cfg.get("protective_close_vix", 30.0)
        if current_vix is None:
            try:
                if self._current_vix_getter:
                    current_vix = self._current_vix_getter()
                else:
                    current_vix = 35.0  # fail-close: no getter = assume high
            except Exception as e:
                logger.debug("VIX getter failed (fail-close): %s", e)
                current_vix = 35.0  # fail-close: getter error = assume high
        return current_vix <= vix_threshold

    # =========================================================================
    # POSITION UPDATE (core exit delegation)
    # =========================================================================

    def update_position(
        self, portfolio_name: str, symbol: str, position: Position, price: float
    ) -> tuple[str | None, float | None]:
        """Update position and check exits. Delegates to core evaluate_exit().

        Returns:
            (exit_reason, exit_price) or (None, None) if no exit.
        """
        portfolio = self.portfolios.get(portfolio_name.lower())
        if not portfolio:
            return None, None

        # EOD check (I/O: calendar) — CLOSE positions near market close.
        # Semantically different from entry_pipeline's EOD check which
        # REJECTS new entries. CFDs/equities follow exchange hours; crypto/
        # futures/forex trade ~23h-24h and are exempt from EOD close.
        _eod_ac = AssetClass.for_symbol(symbol)
        _eod_exempt_for_close = _eod_ac.is_crypto_like or _eod_ac in (
            AssetClass.FUTURES,
            AssetClass.FOREX,
        )

        # Market-hours gate (incident 2026-04-29):
        # If the equity exchange is currently CLOSED, do not evaluate any exit.
        # Trail-stops and stop-losses based on the last (stale) price would
        # otherwise fire and close paper at a price IB cannot execute on a
        # shut exchange — creating an orphan IB position. Position holds
        # overnight; exits are re-evaluated on the next open with fresh ticks.
        if not _eod_exempt_for_close and self.calendar and not self.calendar.is_market_open(symbol):
            return None, None

        if not _eod_exempt_for_close:
            # Check if we should hold overnight instead of EOD close
            should_hold = self._should_hold_overnight(symbol, position)

            if should_hold:
                pnl_pct = position.get_pnl_pct(price) if position.current_price else 0.0
                self._logger.info(
                    f"Overnight hold: {symbol} "
                    f"(day={datetime.now(tz=UTC).strftime('%A')}, pnl={pnl_pct:+.1f}%)"
                )
            else:
                try:
                    eod_minutes = self._cfg.market_hours.eod_close_minutes
                    should_close, eod_reason = self.calendar.should_close_for_eod(
                        symbol, minutes_before_close=eod_minutes
                    )
                    if should_close:
                        return f"EOD_CLOSE ({eod_reason})", price
                except Exception as e:
                    self._logger.warning(f"EOD check error for {symbol}: {e}")

            # Friday pre-weekend close check (ALWAYS runs regardless of overnight hold)
            try:
                oh_cfg = self._cfg._raw.get("overnight_holding", {})
                friday_config = oh_cfg.get("stocks", {})
                is_friday, friday_reason = self.calendar.is_friday_close_window(
                    symbol, config=friday_config
                )
                if is_friday:
                    return f"FRIDAY_CLOSE ({friday_reason})", price
            except Exception as e:
                self._logger.warning(f"Friday close check error for {symbol}: {e}")

        # Get adaptive ATR multiplier (MED-02: config-driven, portfolio-aware)
        atr_mult = 1.0
        aa_cfg = self._cfg.exit.adaptive_atr
        if aa_cfg.enabled:
            try:
                # Use TradingConfig for portfolio-aware base multiplier
                base_mult = self.config.get_atr_trail_multiplier(symbol, portfolio_name)
                atr_mult = (
                    get_adaptive_atr_multiplier(
                        symbol,
                        base_mult,
                        recent_window=aa_cfg.recent_window,
                        historical_window=aa_cfg.historical_window,
                        high_vol_ratio=aa_cfg.high_vol_ratio,
                        high_vol_adjustment=aa_cfg.high_vol_adjustment,
                        low_vol_ratio=aa_cfg.low_vol_ratio,
                        low_vol_adjustment=aa_cfg.low_vol_adjustment,
                    )
                    / base_mult
                )  # Normalize: evaluate_exit applies its own base multiplier
            except Exception as e:
                self._logger.debug(f"ATR multiplier fetch error: {e}")
                atr_mult = 1.0

        # DELEGATE to core evaluate_exit
        decision = evaluate_exit(
            position=position,
            current_price=price,
            config=self.config,
            now=datetime.now(tz=UTC),
            adaptive_atr_multiplier=atr_mult,
            portfolio_name=portfolio_name,
        )

        if decision.should_exit:
            return decision.exit_reason, decision.exit_price

        return None, None

    # =========================================================================
    # PORTFOLIO-SPECIFIC EXIT CHECKS
    # =========================================================================

    def check_smart_exits(
        self,
        portfolio: Portfolio,
        symbol: str,
        position: Position,
        current_price: float,
    ) -> None:
        """Check SMART-specific exits (A1 partial profit). Delegates to core."""
        partial_decision = check_smart_partial_exit(position, current_price, self.config)
        if partial_decision.should_exit and partial_decision.is_partial:
            self.partial_exit_position(
                portfolio,
                symbol,
                partial_decision.partial_shares,
                partial_decision.exit_reason or "SMART_PARTIAL",
            )
            if symbol in portfolio.positions:
                pos = portfolio.positions[symbol]
                pos.at_breakeven = True
                if pos.direction == "long":
                    pos.trailing_stop = max(pos.trailing_stop or 0, pos.entry_price)
                else:
                    pos.trailing_stop = min(
                        pos.trailing_stop or pos.entry_price * 2, pos.entry_price
                    )

    def check_hybrid_exits(
        self,
        portfolio: Portfolio,
        symbol: str,
        position: Position,
        current_price: float,
    ) -> None:
        """HYBRID v2: SMART partial exits for all instruments."""
        self.check_smart_exits(portfolio, symbol, position, current_price)

    def check_carver_exits(
        self,
        portfolio: Portfolio,
        symbol: str,
        position: Position,
        current_price: float,
    ) -> None:
        """Check CARVER-specific exits (A1 partial profit)."""
        partial_decision = check_smart_partial_exit(position, current_price, self.config)
        if partial_decision.should_exit and partial_decision.is_partial:
            self.partial_exit_position(
                portfolio,
                symbol,
                partial_decision.partial_shares,
                partial_decision.exit_reason or "CARVER_PARTIAL",
            )
            if symbol in portfolio.positions:
                pos = portfolio.positions[symbol]
                pos.at_breakeven = True
                if pos.direction == "long":
                    pos.trailing_stop = max(pos.trailing_stop or 0, pos.entry_price)
                else:
                    pos.trailing_stop = min(
                        pos.trailing_stop or pos.entry_price * 2, pos.entry_price
                    )

    def check_max_exits(
        self,
        portfolio: Portfolio,
        symbol: str,
        position: Position,
        current_price: float,
    ) -> str | None:
        """Check MAX-specific exit conditions: partial profit + time exit.

        Partial exit delegates to core ``check_smart_partial_exit()`` with
        portfolio_name="MAX", matching SMART/CARVER behavior and what the
        backtest/CPCV optimizer uses. Post-partial breakeven follows the
        standard pattern (move trailing_stop to entry_price).

        Time exits read from config.max_portfolio.crypto_max_hold_hours /
        stock_max_hold_hours.

        Returns exit reason if should close, None otherwise.
        """
        is_crypto_sym = AssetClass.for_symbol(symbol).is_crypto_like
        position.current_price = current_price

        # --- Partial Profit Taking (delegates to core) ---
        partial_decision = check_smart_partial_exit(
            position, current_price, self.config, portfolio_name="MAX"
        )
        if partial_decision.should_exit and partial_decision.is_partial:
            self.partial_exit_position(
                portfolio,
                symbol,
                partial_decision.partial_shares,
                partial_decision.exit_reason or "PARTIAL_PROFIT",
            )
            if symbol in portfolio.positions:
                pos = portfolio.positions[symbol]
                pos.at_breakeven = True
                if pos.direction == "long":
                    pos.trailing_stop = max(pos.trailing_stop or 0, pos.entry_price)
                else:
                    pos.trailing_stop = min(
                        pos.trailing_stop or pos.entry_price * 2, pos.entry_price
                    )

        # --- Time-Based Exit ---
        if position.entry_time is None:
            return None

        if is_crypto_sym:
            max_hold_hours = self.config.max_portfolio.crypto_max_hold_hours
        else:
            max_hold_hours = self.config.max_portfolio.stock_max_hold_hours

        entry_time = (
            position.entry_time
            if position.entry_time.tzinfo
            else position.entry_time.replace(tzinfo=UTC)
        )
        now = datetime.now(tz=UTC)
        hold_time = now - entry_time
        hold_hours = hold_time.total_seconds() / 3600
        # Bug Monkey M-IB6: Subtract weekend hours for stocks to avoid
        # premature Monday exits (Friday 3pm + 48h wall-clock = Sunday 3pm)
        if not is_crypto_sym:
            # Count full weekend days (Sat=5, Sun=6) in the hold period
            weekend_days = 0
            day = entry_time.date()
            end_day = now.date()
            while day <= end_day:
                if day.weekday() in (5, 6):
                    weekend_days += 1
                day += timedelta(days=1)
            hold_hours -= weekend_days * 24
        time_exit_min_profit = 1.0
        if hold_hours > max_hold_hours:
            pnl_pct = position.get_pnl_pct(current_price)
            if pnl_pct < time_exit_min_profit:
                return "TIME_EXIT"

        return None

    # =========================================================================
    # PROTECTIVE CLOSE
    # =========================================================================

    def check_protective_close(
        self, position: Position, price: float
    ) -> tuple[str | None, float | None]:
        """Check protective close rules for overnight holding strategy."""
        if AssetClass.for_symbol(position.symbol) == AssetClass.CRYPTO:
            return (None, None)

        oh_cfg = self._cfg._raw.get("overnight_holding", {})
        if not oh_cfg.get("enabled", False):
            return (None, None)

        prot_cfg = oh_cfg.get("protective_close", {})
        if not prot_cfg.get("enabled", True):
            return (None, None)

        pnl_pct = position.get_pnl_pct(price)

        # Rule 1: Loss + High Volatility
        loss_vol_cfg = prot_cfg.get("loss_volatility", {})
        if loss_vol_cfg.get("enabled", True):
            min_loss_pct = loss_vol_cfg.get("min_loss_pct", 0.0)
            vix_threshold = loss_vol_cfg.get("vix_threshold", 25.0)

            is_losing = pnl_pct < min_loss_pct
            # Use VIX from main cycle cache (avoids blocking network call)
            if self._current_vix_getter:
                current_vix = self._current_vix_getter()
                if current_vix <= 0:
                    current_vix = 30.0  # fail-close default
            else:
                current_vix = 30.0  # fail-close if getter not provided
            is_high_vol = current_vix > vix_threshold

            if is_losing and is_high_vol:
                self._logger.info(
                    f"PROTECTIVE_CLOSE: {position.symbol} - Loss ({pnl_pct:.2f}%) + "
                    f"High VIX ({current_vix:.1f}>{vix_threshold})"
                )
                return (
                    f"PROTECTIVE_CLOSE (loss + VIX={current_vix:.1f})",
                    price,
                )

        # Rule 2: Flat Position
        flat_cfg = prot_cfg.get("flat_position", {})
        if flat_cfg.get("enabled", True) and position.entry_time is not None:
            min_hold_hours = flat_cfg.get("min_hold_hours", 4)
            max_movement_pct = flat_cfg.get("max_movement_pct", 0.5)

            _entry = (
                position.entry_time
                if position.entry_time.tzinfo
                else position.entry_time.replace(tzinfo=UTC)
            )
            hold_hours = (datetime.now(tz=UTC) - _entry).total_seconds() / 3600

            if hold_hours >= min_hold_hours:
                price_movement_pct = abs(pnl_pct)
                if price_movement_pct < max_movement_pct:
                    self._logger.info(
                        f"PROTECTIVE_CLOSE: {position.symbol} - Flat position "
                        f"({pnl_pct:.2f}%, held {hold_hours:.1f}h)"
                    )
                    return (
                        f"PROTECTIVE_CLOSE (flat {hold_hours:.1f}h, {pnl_pct:.2f}%)",
                        price,
                    )

        return (None, None)

    # =========================================================================
    # SIGNAL-AWARE TRAILING
    # =========================================================================

    def _check_signal_still_valid(self, symbol: str, direction: str) -> tuple[bool, float]:
        """Check if current signal still supports position direction."""
        try:
            signal = self.scanner.get_signal_smart(symbol)
            if signal is None:
                return True, 0

            score = signal.get("score", 0)
            if direction == "long":
                return score > 0, score
            return score < 0, score

        except Exception as e:
            self._logger.warning(f"Signal re-evaluation error: {e}")
            return True, 0

    def try_signal_aware_reset(
        self, portfolio_name: str, symbol: str, position: Position, _current_price: float
    ) -> bool:
        """Signal-aware V1: Try to reset trailing stop instead of exiting.

        State coupling: mutates ``position.trailing_resets``,
        ``position.last_reset_time``, and ``position.trailing_stop`` directly.
        These fields live on ``Position`` (src/core/types.py). Changes to
        reset limits or cooldown logic here require matching Position fields.
        IB Live has an independent copy in ``src/ib_live/exit_executor.py``.
        """
        sa = self.config.signal_aware

        if not sa.v1.enabled:
            return False

        if portfolio_name.lower() not in sa.v1.portfolios:
            return False

        if position.trailing_resets >= sa.v1.max_resets_per_position:
            return False

        if position.last_reset_time:
            _lrt = (
                position.last_reset_time
                if position.last_reset_time.tzinfo
                else position.last_reset_time.replace(tzinfo=UTC)
            )
            elapsed = (datetime.now(tz=UTC) - _lrt).total_seconds() / 60
            if elapsed < sa.v1.cooldown_minutes:
                return False

        still_valid, score = self._check_signal_still_valid(symbol, position.direction)
        if still_valid and abs(score) >= sa.v1.min_score_for_reset:
            position.trailing_resets += 1
            position.last_reset_time = datetime.now(tz=UTC)

            if position.atr > 0:
                atr_mult = self.config.get_atr_trail_multiplier(symbol, portfolio_name)
                trail_distance = position.atr * atr_mult
                if position.direction == "long":
                    position.trailing_stop = position.highest_price - trail_distance
                else:
                    position.trailing_stop = position.lowest_price + trail_distance

            self._logger.info(
                f"[{portfolio_name}] Signal-aware RESET trailing for {symbol} "
                f"(reset #{position.trailing_resets}, score={score})"
            )
            return True

        return False

    def try_signal_aware_hold_v2(
        self, portfolio_name: str, symbol: str, position: Position, _current_price: float
    ) -> bool:
        """Signal-aware V2: Hold unless opposing signal exists."""
        sa = self.config.signal_aware

        if not sa.v2.enabled:
            return False

        if portfolio_name.lower() not in sa.v2.portfolios:
            return False

        if position.trailing_holds >= sa.v2.max_holds_per_position:
            return False

        if position.last_reset_time:
            _lrt = (
                position.last_reset_time
                if position.last_reset_time.tzinfo
                else position.last_reset_time.replace(tzinfo=UTC)
            )
            elapsed = (datetime.now(tz=UTC) - _lrt).total_seconds() / 60
            if elapsed < sa.v2.cooldown_minutes:
                return False

        _, score = self._check_signal_still_valid(symbol, position.direction)

        is_opposing = (position.direction == "long" and score < -sa.v2.min_opposing_score) or (
            position.direction == "short" and score > sa.v2.min_opposing_score
        )

        if not is_opposing:
            position.trailing_holds += 1
            position.last_reset_time = datetime.now(tz=UTC)
            self._logger.info(
                f"[{portfolio_name}] Signal-aware V2 HOLD {symbol} "
                f"(hold #{position.trailing_holds}, score={score})"
            )
            return True

        return False

    # =========================================================================
    # UPDATE ALL POSITIONS
    # =========================================================================

    def update_all_positions(self) -> None:
        """Update all positions across all portfolios."""
        for pname, portfolio in self.portfolios.items():
            symbols_to_exit = []

            for symbol, position in list(portfolio.positions.items()):
                try:
                    # Auto-roll futures positions before expiry (crypto + other futures)
                    _is_future = AssetClass.for_symbol(symbol) in (
                        AssetClass.FUTURES,
                        AssetClass.CRYPTO_FUTURES,
                    )
                    if _is_future and position.contract_month:
                        from src.core.futures_roll import should_roll
                        from src.core.symbol_registry import get_contract_spec

                        spec = get_contract_spec(symbol)
                        roll_days = (
                            spec.roll_days
                            if spec
                            else self.config.met_futures.roll_days_before_expiry
                        )
                        expiry_rule = (spec.expiry_rule or "last_friday") if spec else "last_friday"
                        cycle = (spec.cycle or "monthly") if spec else "monthly"

                        needs_roll, next_month = should_roll(
                            position.contract_month,
                            datetime.now(tz=UTC).date(),
                            roll_days,
                            expiry_rule=expiry_rule,
                            cycle=cycle,
                        )
                        if needs_roll:
                            logger.info(
                                f"ROLL {symbol} from {position.contract_month} → {next_month}"
                            )
                            # Close current position at market, reopen with next month
                            roll_price = self.scanner.get_current_price(symbol)
                            if roll_price and roll_price > 0:
                                self.exit_position(portfolio, symbol, "ROLL", roll_price)
                                # Re-entry will happen in next scan cycle with new contract_month
                                continue

                    price = self.scanner.get_current_price(symbol)
                    if price is None or price <= 0:
                        continue

                    # Convert international stock prices to USD
                    price = get_price_in_usd(price, symbol)

                    position.current_price = price
                    position.update_mae_mfe(price)

                    # Protective close check
                    protective_reason, protective_price = self.check_protective_close(
                        position, price
                    )
                    if protective_reason:
                        symbols_to_exit.append((symbol, protective_reason, protective_price))
                        continue

                    # Portfolio-specific exits
                    if pname == "smart":
                        self.check_smart_exits(portfolio, symbol, position, price)
                        if symbol not in portfolio.positions:
                            continue
                    elif pname == "hybrid":
                        self.check_hybrid_exits(portfolio, symbol, position, price)
                        if symbol not in portfolio.positions:
                            continue
                    elif pname == "carver":
                        self.check_carver_exits(portfolio, symbol, position, price)
                        if symbol not in portfolio.positions:
                            continue
                    elif pname == "max":
                        exit_reason = self.check_max_exits(portfolio, symbol, position, price)
                        if symbol not in portfolio.positions:
                            continue
                        if exit_reason:
                            symbols_to_exit.append((symbol, exit_reason, price))
                            continue

                    # Main exit check via core
                    exit_reason, exit_price = self.update_position(pname, symbol, position, price)

                    # Sync trailing stop to IB bracket
                    self._sync_ib_stop(symbol, position)

                    if exit_reason:
                        # Signal-aware trailing check
                        if "TRAILING_STOP" in str(exit_reason):
                            _trail_ac = AssetClass.for_symbol(symbol)
                            market_open = (
                                _trail_ac.is_crypto_like
                                or _trail_ac in (AssetClass.FUTURES, AssetClass.FOREX)
                                or self.calendar.is_market_open(symbol)
                            )
                            if market_open:
                                if self.try_signal_aware_reset(pname, symbol, position, price):
                                    continue
                                if self.try_signal_aware_hold_v2(pname, symbol, position, price):
                                    continue

                        symbols_to_exit.append((symbol, exit_reason, exit_price))

                except Exception as e:
                    self._logger.error(f"[{pname}] Error updating {symbol}: {e}", exc_info=True)

            # Execute exits (exit_position handles IB sync internally)
            for symbol, reason, exit_price in symbols_to_exit:
                self.exit_position(portfolio, symbol, reason, exit_price)

    # =========================================================================
    # SECTOR MOVEMENTS & CLOSE REQUESTS
    # =========================================================================

    def check_sector_movements(self) -> None:
        """Check sector movements for early exit signals."""
        for pname, portfolio in self.portfolios.items():
            for symbol in list(portfolio.positions.keys()):
                if symbol in SECTOR_CORRELATIONS:
                    try:
                        sector_info = SECTOR_CORRELATIONS[symbol]
                        underlying = sector_info["underlying"]
                        corr: float = sector_info["correlation"]  # type: ignore[assignment]

                        ul_data = self.scanner.fetch_data(underlying, period="5d", interval="1h")
                        if ul_data is None or len(ul_data) < 5:
                            continue

                        recent_change = (
                            ul_data["close"].iloc[-1] - ul_data["close"].iloc[-5]
                        ) / ul_data["close"].iloc[-5]

                        position = portfolio.positions[symbol]
                        threshold = self._cfg.sector_move_threshold / 100  # convert pct to decimal

                        if position.direction == "long":
                            if corr > 0 and recent_change < -threshold:
                                self._logger.info(
                                    f"[{pname}] Sector move exit: {underlying} down {recent_change:.1%}"
                                )
                                self.exit_position(
                                    portfolio,
                                    symbol,
                                    f"SECTOR_MOVE ({underlying} {recent_change:.1%})",
                                )
                            elif corr < 0 and recent_change > threshold:
                                self._logger.info(
                                    f"[{pname}] Sector move exit: {underlying} up {recent_change:.1%}"
                                )
                                self.exit_position(
                                    portfolio,
                                    symbol,
                                    f"SECTOR_MOVE ({underlying} {recent_change:.1%})",
                                )

                    except Exception as e:
                        self._logger.debug(f"Sector check error for {symbol}: {e}")

    def process_close_requests(self) -> None:
        """Process manual close requests from Telegram via StateStore.

        The Telegram /close command queues requests under ipc_queue/close_paper.
        Each request has: {symbol, portfolio, requested_at, reason}.
        If portfolio is specified, close from that portfolio only.
        Otherwise, close from all portfolios.
        """
        from src.utils.close_queue import drain_paper_close_requests

        try:
            # Atomic read+clear via StateStore.transact (no TOCTOU)
            requests = drain_paper_close_requests()
            if not requests:
                return

            # Filter out stale requests (older than 1 hour) — guards against
            # OneDrive sync conflicts or crashes restoring old file contents
            now = datetime.now(tz=UTC)
            fresh_requests: list[dict[str, Any]] = []
            for req in requests:
                requested_at = req.get("requested_at", "")
                if requested_at:
                    try:
                        req_time = datetime.fromisoformat(requested_at)
                        age_seconds = (now - req_time).total_seconds()
                        if age_seconds > 3600:
                            self._logger.info(
                                "Ignoring stale close request for %s (age: %.0fh)",
                                req.get("symbol", "?"),
                                age_seconds / 3600,
                            )
                            continue
                    except (ValueError, TypeError):
                        pass  # Unparseable timestamp — process anyway
                fresh_requests.append(req)

            if not fresh_requests:
                return

            for req in fresh_requests:
                symbol = req.get("symbol")
                portfolio_name = req.get("portfolio")

                if not symbol:
                    continue

                # Fetch current price BEFORE exit so P&L uses live price
                # (position.current_price may be stale if close happens between
                # update cycles — Bug #2: CFD manual close showed $0 P&L)
                exit_price = None
                try:
                    raw_price = self.scanner.get_current_price(symbol)
                    if raw_price and raw_price > 0:
                        from src.core.symbol_registry import get_price_in_usd

                        exit_price = get_price_in_usd(raw_price, symbol)
                except Exception as e:
                    self._logger.debug("Could not fetch price for manual close %s: %s", symbol, e)

                if portfolio_name and portfolio_name in self.portfolios:
                    # Portfolio-specific close
                    portfolio = self.portfolios[portfolio_name]
                    if symbol in portfolio.positions:
                        # exit_position already sends exit notification
                        self.exit_position(
                            portfolio,
                            symbol,
                            "MANUAL_TELEGRAM",
                            exit_price_override=exit_price,
                        )
                        self._logger.info("Manual close: %s from %s", symbol, portfolio_name)
                    else:
                        self._logger.warning(
                            "Manual close: %s not found in %s (may have been closed by stop)",
                            symbol,
                            portfolio_name,
                        )
                else:
                    # No portfolio specified — close from all portfolios
                    closed_any = False
                    for pname, portfolio in self.portfolios.items():
                        if symbol in portfolio.positions:
                            self.exit_position(
                                portfolio,
                                symbol,
                                "MANUAL_TELEGRAM",
                                exit_price_override=exit_price,
                            )
                            self._logger.info("Manual close: %s from %s", symbol, pname)
                            closed_any = True

                    if not closed_any:
                        self._logger.warning(
                            "Manual close: %s not found in any portfolio",
                            symbol,
                        )

        except Exception as e:
            self._logger.error("Error processing close requests: %s", e)
