#!/usr/bin/env python3
# DEPRECATED (v3.103.0): Use paper_trader_v4.py with executor: both
# Kept as fallback. Will be removed in v3.104.0.
"""
IB LIVE V4 TRADER — Thin Orchestrator
======================================

Single-portfolio IB trader using src/core modules for backtest/production
parity. Business logic lives in src/ib_live/ modules; this file is the
state holder, closure factory, and main loop.

Architecture:
    - Uses src/core for ALL trading logic (entry/exit/sizing/commission)
    - IBPositionBridge wraps Position + IB order IDs (composition)
    - OrderMonitor provides continuous stop order health checks
    - Fixed client ID with graceful reconnection

Usage:
    python ib_live_v4.py                          # Run CARVER (default)
    python ib_live_v4.py --portfolio SMART         # Run SMART portfolio
    python ib_live_v4.py --status                  # Show status
    python ib_live_v4.py --dry-run                 # Log decisions, no orders
    python ib_live_v4.py --capital 20000           # Custom virtual equity
    python ib_live_v4.py --close-all               # Close all IB positions + reset
    python ib_live_v4.py --reset                   # Reset state file only (no IB)
    python ib_live_v4.py --import-positions         # Import IB positions into state
"""

from __future__ import annotations

import argparse
import logging
import signal
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import TYPE_CHECKING

# ── Config ──────────────────────────────────────────────────────────────────
from src.config import get_config
from src.core.trading_config import TradingConfig

# ── Extracted Modules ───────────────────────────────────────────────────────
from src.ib_live import (
    connection_manager,
    entry_executor,
    exit_executor,
    helpers,
    notifications,
    reconciliation,
    scanner,
    state_manager,
    status_printer,
)
from src.ib_live.constants import KILL_SWITCH_FILE, PROJECT_ROOT
from src.ib_live.trader_state import TraderState

# ── IB Integration ──────────────────────────────────────────────────────────
from src.ibkr.connector import IBKRConnector

if TYPE_CHECKING:
    from src.core.types import Trade
    from src.ib_live.conditional_tracker import ConditionalTracker
    from src.ibkr.order_monitor import OrderMonitor
    from src.ibkr.orders import OrderManager
    from src.ibkr.position_bridge import IBPositionBridge


# ── Optional Dependencies (fail gracefully) ─────────────────────────────────
def _optional_import(module: str, name: str):
    """Import *name* from *module*, returning None on ImportError."""
    try:
        from importlib import import_module

        mod = import_module(module)
        return getattr(mod, name)
    except ImportError:
        return None


TradingCalendar = _optional_import("src.calendar.trading_calendar", "TradingCalendar")
HybridFetcher = _optional_import("src.market_data.hybrid_fetcher", "HybridFetcher")
IBDataFetcher = _optional_import("src.ib_live.ib_data_fetcher", "IBDataFetcher")
MarketRegimeDetector = _optional_import("src.regime.market_regime", "MarketRegimeDetector")
SectorRegimeDetector = _optional_import("src.regime.market_regime", "SectorRegimeDetector")
CircuitBreakerManager = _optional_import("src.risk.circuit_breaker", "CircuitBreakerManager")
UnifiedSignalScorer = _optional_import("src.signals.unified_scorer", "UnifiedSignalScorer")
PriceFetcher = _optional_import("src.utils.price_fetcher", "PriceFetcher")

# ── Logging ─────────────────────────────────────────────────────────────────
logger = logging.getLogger("ib_live_v4")


# =============================================================================
# MAIN TRADER CLASS
# =============================================================================


class IBLiveTraderV4:
    """IB Live Trader V4 — single portfolio with src/core parity.

    Thin orchestrator that delegates business logic to src.ib_live.* modules.
    Holds all mutable state and creates closures for cross-module callbacks.

    Args:
        portfolio_name: One of CONSERVATIVE, HYBRID, SMART, CARVER, MAX
        config: TradingConfig (frozen, from config.yaml)
        logger_instance: Logger for this trader
        connector: IBKRConnector (manages IB Gateway connection)
        order_manager: OrderManager (places/modifies/cancels orders)
        data_fetcher: HybridFetcher (Yahoo/IBKR market data)
        price_fetcher: PriceFetcher (cached current prices)
        regime_detector: MarketRegimeDetector (SPY trend)
        sector_regime: SectorRegimeDetector (sector momentum)
        calendar: TradingCalendar (market hours)
        circuit_breaker: CircuitBreakerManager (risk halts)
        virtual_equity: If set, use virtual equity tracking (default $10K)
        dry_run: If True, log decisions but don't place orders
        force: If True, allow starting with mismatched portfolio state
    """

    def __init__(
        self,
        portfolio_name: str,
        config: TradingConfig,
        *,
        logger_instance: logging.Logger | None = None,
        connector: IBKRConnector | None = None,
        order_manager: OrderManager | None = None,
        data_fetcher=None,
        price_fetcher=None,
        regime_detector=None,
        sector_regime=None,
        calendar=None,
        circuit_breaker=None,
        scorer=None,
        virtual_equity: float | None = None,
        dry_run: bool = False,
        force: bool = False,
    ):
        self.portfolio_name = portfolio_name.upper()
        self.config = config
        self.logger = logger_instance or logger
        self.dry_run = dry_run
        self.force = force

        # ── IB Connection ───────────────────────────────────────────────
        self.connector = connector
        self.order_manager = order_manager

        # ── Data & Signals ──────────────────────────────────────────────
        self.data_fetcher = data_fetcher
        self.price_fetcher = price_fetcher
        self.scorer = scorer
        self.regime_detector = regime_detector
        self.sector_regime = sector_regime
        self.calendar = calendar
        self.circuit_breaker = circuit_breaker

        # ── Mandatory dependencies for live mode ──────────────────────
        if not dry_run:
            if circuit_breaker is None:
                raise RuntimeError(
                    "CircuitBreakerManager is required for live mode (use --dry-run to skip)"
                )
            if scorer is None:
                raise RuntimeError(
                    "UnifiedSignalScorer is required for live mode (use --dry-run to skip)"
                )

        # ── Equity ──────────────────────────────────────────────────────
        self.virtual_equity_mode = virtual_equity is not None
        self.initial_capital = virtual_equity or 10000.0

        # ── Mutable financial state (shared by reference with modules) ──
        self.state = TraderState(
            cash=self.initial_capital,
            equity=self.initial_capital,
            peak_equity=self.initial_capital,
            day_start_equity=self.initial_capital,
            day_start_date=datetime.now(tz=UTC).strftime("%Y-%m-%d"),
        )

        # ── Positions & Trades ──────────────────────────────────────────
        self.positions: dict[str, IBPositionBridge] = {}
        self.trades: list[Trade] = []
        self.recently_closed: dict[str, datetime] = {}

        # ── Regime State ────────────────────────────────────────────────
        self.current_regime = "SIDEWAYS"
        self.current_vix = 20.0

        # ── Validated Symbols ──────────────────────────────────────────
        self.validated_symbols = helpers.load_validated_symbols_for_ib()

        # ── Contract Cache ──────────────────────────────────────────────
        self._contract_cache: dict[str, object] = {}

        # ── Reconciliation: track consecutive mismatch counts ──────────
        self._recon_missing_counts: dict[str, int] = {}
        self._recon_auto_remove_threshold = 3

        # ── App Config (for I/O-dependent values not in TradingConfig) ──
        app_cfg = get_config()
        self._app_cfg = app_cfg
        ib_cfg = app_cfg.ib_live_v4
        self.state_file = PROJECT_ROOT / ib_cfg.state_file
        self.decisions_file = PROJECT_ROOT / ib_cfg.decisions_file
        self.heartbeat_file = PROJECT_ROOT / ib_cfg.heartbeat_file

        # ── Order Monitor (Layer 2 stop protection) ─────────────────────
        self.order_monitor: OrderMonitor | None = None

        # ── Intervals ───────────────────────────────────────────────────
        self.scan_interval = ib_cfg.scan_interval
        self.trailing_update_interval = ib_cfg.trailing_update_interval
        self.reconcile_interval = ib_cfg.reconcile_interval
        self.stop_max_failures = ib_cfg.stop_max_failures
        self.bracket_order_timeout = ib_cfg.bracket_order_timeout
        self.use_limit_orders = ib_cfg.use_limit_orders
        self.limit_order_timeout = ib_cfg.limit_order_timeout
        self.use_adaptive_orders = ib_cfg.use_adaptive_orders
        self.adaptive_timeout = ib_cfg.adaptive_timeout
        self.use_native_trailing = ib_cfg.use_native_trailing
        self.use_real_commissions = ib_cfg.use_real_commissions
        self.commission_report_timeout = ib_cfg.commission_report_timeout
        self.ib_pnl_streaming = ib_cfg.ib_pnl_streaming
        self.ib_scanner_enabled = ib_cfg.ib_scanner_enabled
        self.ib_scanner_codes = ib_cfg.ib_scanner_codes
        self.ib_scanner_max_candidates = ib_cfg.ib_scanner_max_candidates
        self.conditional_orders_enabled = ib_cfg.conditional_orders_enabled
        self.conditional_ttl_minutes = ib_cfg.conditional_ttl_minutes
        self.max_conditional_per_portfolio = ib_cfg.max_conditional_per_portfolio
        self.conditional_trigger_pct = ib_cfg.conditional_trigger_pct

        # ── Conditional Order Tracker (Phase 4B) ──────────────────────
        self.conditional_tracker: ConditionalTracker | None = None

        # ── Persistent Thread Pool ──────────────────────────────────────
        self._fetch_executor = ThreadPoolExecutor(max_workers=4)

        # ── Notification dedup ──────────────────────────────────────────
        self._cb_notified: bool = False
        self._cb_reason: str = ""
        self._cooling_notified: bool = False

        # ── Crypto auto-disable ─────────────────────────────────────────
        self._crypto_disabled: bool = False
        self._crypto_disable_reason: str = ""

        # ── Thread Safety ───────────────────────────────────────────────
        self._positions_lock = threading.Lock()

        # ── Reconnect state ────────────────────────────────────────────
        self._needs_requalify = False  # Bug #111: deferred requalify flag

        # ── Shutdown ────────────────────────────────────────────────────
        self._shutdown_requested = False

        # ── Cached Closures (LOW-A10: avoid re-creating on every callback) ──
        self._place_stop_fn = self._make_place_stop_fn()
        self._on_orphaned_order_fn = self._make_on_orphaned_order_fn()
        self._on_ib_error_fn = self._make_on_ib_error_fn()
        self._execute_entry_fn = self._make_execute_entry_fn()
        self._execute_conditional_fn = self._make_execute_conditional_fn()
        self._execute_full_exit_fn = self._make_execute_full_exit_fn()

        # ── Connection health check interval (from config) ────────────
        self._connection_check_cycles = ib_cfg.connection_check_cycles

        self.logger.info(
            "IBLiveTraderV4 initialized: portfolio=%s, dry_run=%s, equity=$%s",
            self.portfolio_name,
            self.dry_run,
            f"{self.initial_capital:,.2f}",
        )

    # =========================================================================
    # NOTIFICATIONS (thin delegation to src.ib_live.notifications)
    # =========================================================================

    def _notify(self, message: str, notif_type: str = "SYSTEM", symbol: str = "") -> None:
        notifications.notify(self.logger, self.portfolio_name, message, notif_type, symbol)

    def _notify_ib_error(self, message: str) -> None:
        """Send rate-limited IB error notification to Telegram.

        Extracts the error category from the message prefix (e.g.
        ``"ENTRY ORDER FAILED: ..."`` -> ``"ENTRY_ORDER_FAILED"``).
        """
        # Derive category from prefix before first ':'
        category = message.split(":")[0].replace(" ", "_") if ":" in message else "IB_ERROR"
        notifications.notify_ib_error(self.logger, self.portfolio_name, category, message)

    def _on_ib_disconnected(self) -> None:
        """Callback fired by IBKRConnector when IB connection drops."""
        notifications.notify_ib_error(
            self.logger,
            self.portfolio_name,
            "DISCONNECTED",
            "IB DISCONNECTED — orders will fail until reconnected",
        )

    def _on_ib_reconnected(self) -> None:
        """Callback fired by IBKRConnector when IB reconnects.

        Clears stale contract cache and rejection cache, then re-qualifies
        all contracts on the new connection. Old conIds from the previous
        session are not valid after reconnect (causes Error 200).
        """
        # Clear stale contract cache — old conIds invalid on new connection
        stale_count = len(self._contract_cache)
        self._contract_cache.clear()
        self.logger.info("[RECONNECT] Cleared %d stale contracts from cache", stale_count)

        # Clear rejection cache — symbols may have failed due to disconnection
        from src.ib_live.scanner import entry_rejection_cache

        if entry_rejection_cache:
            self.logger.info(
                "[RECONNECT] Cleared %d entries from rejection cache",
                len(entry_rejection_cache),
            )
            entry_rejection_cache.clear()

        # Defer re-qualification to main loop (Bug #111: cannot call
        # qualifyContracts() inside ib_async event callback — the event
        # loop is already running and run_until_complete() will fail).
        self._needs_requalify = True
        self.logger.info("[RECONNECT] Deferred contract re-qualification to main loop")

        notifications.notify_ib_error(
            self.logger,
            self.portfolio_name,
            "RECONNECTED",
            "IB RECONNECTED",
            cooldown=0.0,  # always send reconnect notifications
        )

    def _notify_entry(self, **kwargs) -> None:
        notifications.notify_entry(self.logger, self.portfolio_name, **kwargs)

    def _notify_exit(self, **kwargs) -> None:
        notifications.notify_exit(self.logger, self.portfolio_name, **kwargs)

    def _notify_partial_exit(self, **kwargs) -> None:
        notifications.notify_partial_exit(self.logger, self.portfolio_name, **kwargs)

    # =========================================================================
    # STATE MANAGEMENT (thin delegation to src.ib_live.state_manager)
    # =========================================================================

    def load_state(self) -> None:
        """Load persisted state and apply scalars to self.state."""
        result = state_manager.load_state(
            self.state_file,
            self.positions,
            self.trades,
            self.recently_closed,
            self.initial_capital,
            self.logger,
        )
        self.state.equity = result["equity"]
        self.state.cash = result["cash"]
        self.state.total_commissions = result["total_commissions"]
        self.state.peak_equity = result["peak_equity"]
        self.state.consecutive_losses = result["consecutive_losses"]
        self.state.loss_times = result.get("loss_times", [])
        self.state.day_start_equity = result["day_start_equity"]
        self.state.day_start_date = result["day_start_date"]
        self._state_portfolio = result.get("state_portfolio", "")

    def save_state(self) -> None:
        """Persist current state to JSON."""
        with self.state.lock:
            state_manager.save_state(
                self.state_file,
                self.portfolio_name,
                self.state.equity,
                self.state.cash,
                self.state.total_commissions,
                self.state.peak_equity,
                self.state.consecutive_losses,
                self.state.day_start_equity,
                self.state.day_start_date,
                self.positions,
                self.trades,
                self.recently_closed,
                self.logger,
                loss_times=self.state.loss_times,
            )

    def _log_decision(
        self,
        dtype: str,
        symbol: str,
        reason: str,
        details: dict | None = None,
    ) -> None:
        state_manager.log_decision(
            self.decisions_file,
            self.portfolio_name,
            dtype,
            symbol,
            reason,
            details,
            self.logger,
        )

    def _write_heartbeat(self, status: str = "running") -> None:
        state_manager.write_heartbeat(
            self.heartbeat_file,
            self.portfolio_name,
            self.state.equity,
            self.positions,
            self.dry_run,
            status,
            self._cb_notified,
            self._cb_reason,
            self._cooling_notified,
            self.state.cooling_until,
            self.logger,
        )

    def _process_close_requests(self) -> None:
        state_manager.process_close_requests(
            self.state_file,
            self.positions,
            self.price_fetcher,
            self._execute_full_exit_fn,
            self.logger,
        )

    # =========================================================================
    # CONNECTION (thin delegation to src.ib_live.connection_manager)
    # =========================================================================

    def _connect_with_retry(self) -> bool:
        return connection_manager.connect_with_retry(
            self.connector,  # type: ignore[arg-type]
            lambda: self._shutdown_requested,
            lambda status: self._write_heartbeat(status),
            self.logger,
            notify_fn=self._notify,
        )

    def _setup_order_manager(self) -> None:
        self.order_manager = connection_manager.setup_order_manager(
            self.connector,  # type: ignore[arg-type]
            self.order_manager,
            self._on_ib_error_fn,
            self.logger,
        )

    def _start_order_monitor(self) -> None:
        self.order_monitor = connection_manager.start_order_monitor(
            self.order_manager,
            self.positions,
            self._on_orphaned_order_fn,
            self.dry_run,
            self.logger,
        )

    # =========================================================================
    # HELPERS (thin delegation to src.ib_live.helpers)
    # =========================================================================

    def _prequalify_contracts(self) -> None:
        if self.connector:
            helpers.prequalify_contracts(
                self.validated_symbols,
                self.connector,
                self._contract_cache,
                self.logger,
                heartbeat_fn=lambda: self._write_heartbeat("qualifying"),
            )

    def _get_contract(self, symbol: str) -> object | None:
        return helpers.get_contract(symbol, self._contract_cache, self.connector, self.logger)

    def _get_current_price(self, symbol: str) -> float:
        return helpers.get_current_price(
            symbol,
            self.price_fetcher,
            self.logger,
        )

    def _recalculate_equity(self) -> None:
        equity, peak = helpers.recalculate_equity(
            self.positions,
            self.state.cash,
            self.state.total_commissions,
            self.initial_capital,
            self.logger,
        )
        self.state.equity = equity
        self.state.peak_equity = max(self.state.peak_equity, peak)

    # =========================================================================
    # TRADING — REGIME & SCANNER (src.ib_live.scanner)
    # =========================================================================

    def _update_regime(self) -> None:
        self.current_regime, self.current_vix = scanner.update_regime(
            self.regime_detector,
            self.price_fetcher,
            self.current_regime,
            self.current_vix,
            self.logger,
        )

    def _scan_and_enter(self) -> None:
        """Scan for signals and attempt entries, applying state updates."""
        if not self.scorer or not self.data_fetcher:
            self.logger.debug("No scorer/fetcher available, skipping scan")
            return

        # ── IB Scanner candidates (Phase 4A) ─────────────────────────
        ib_candidates: list[str] = []
        if self.ib_scanner_enabled and self.connector and not self.dry_run:
            ib_candidates = scanner.fetch_ib_scanner_candidates(
                self.connector,
                scan_codes=self.ib_scanner_codes,
                max_candidates=self.ib_scanner_max_candidates,
                log=self.logger,
            )

        ctx = scanner.ScanContext(
            scorer=self.scorer,
            data_fetcher=self.data_fetcher,
            validated_symbols=self.validated_symbols,
            config=self.config,
            portfolio_name=self.portfolio_name,
            positions=self.positions,
            trades=self.trades,
            recently_closed=self.recently_closed,
            equity=self.state.equity,
            cash=self.state.cash,
            peak_equity=self.state.peak_equity,
            day_start_equity=self.state.day_start_equity,
            consecutive_losses=self.state.consecutive_losses,
            current_regime=self.current_regime,
            current_vix=self.current_vix,
            cooling_until=self.state.cooling_until,
            circuit_breaker=self.circuit_breaker,
            calendar=self.calendar,
            sector_regime=self.sector_regime,
            vix_halt_level=self._app_cfg.circuit_breakers.vix_halt_level,
            eod_close_minutes=self._app_cfg.market_hours.eod_close_minutes,
            crypto_disabled=self._crypto_disabled,
            notify_fn=lambda msg: self._notify(msg),
            log_decision_fn=self._log_decision,
            execute_entry_fn=self._execute_entry_fn,
            fetch_executor=self._fetch_executor,
            get_current_price_fn=self._get_current_price,
            cb_notified=self._cb_notified,
            cooling_notified=self._cooling_notified,
            heartbeat_fn=lambda: self._write_heartbeat(),
            ib_scanner_candidates=ib_candidates,
            execute_conditional_fn=self._execute_conditional_fn,
            conditional_enabled=self.conditional_orders_enabled
            and self.conditional_tracker is not None,
            conditional_trigger_pct=self.conditional_trigger_pct,
            log=self.logger,
        )
        result = scanner.scan_and_enter(ctx)

        # Log IB PnL divergence for monitoring (no behavior change)
        if self.state.ib_daily_pnl is not None and self.state.day_start_equity > 0:
            our_daily = self.state.equity - self.state.day_start_equity
            ib_daily = self.state.ib_daily_pnl
            if abs(our_daily) > 10 and abs(our_daily - ib_daily) / abs(our_daily) > 0.20:
                self.logger.warning(
                    "[PNL_DIVERGENCE] Our daily=$%.2f vs IB daily=$%.2f (%.0f%% diff)",
                    our_daily,
                    ib_daily,
                    abs(our_daily - ib_daily) / abs(our_daily) * 100,
                )

        # Apply state updates from scanner
        self._cb_notified = result["cb_notified"]
        self._cb_reason = result.get("cb_reason", "")
        self._cooling_notified = result["cooling_notified"]
        self.state.cooling_until = result["cooling_until"]
        self.state.consecutive_losses = result["consecutive_losses"]
        self.save_state()

    # =========================================================================
    # TRADING — AUTO-HEAL IMPORTED POSITIONS
    # =========================================================================

    def _heal_imported_positions(self) -> None:
        """Back-fill ATR and target for imported positions missing them.

        Runs before exit evaluation each cycle. Idempotent: positions with
        ``atr > 0`` or ``target > 0`` are skipped (zero overhead in steady
        state). The fallback path sets target without ATR, so checking
        target > 0 prevents repeated heal attempts when ATR is unavailable.
        """
        if not self.data_fetcher:
            return

        from src.core.symbol_registry import get_fx_rate
        from src.ib_live.reconciliation import (
            IMPORT_FALLBACK_PCT,
            IMPORT_TARGET_ATR_MULT,
        )

        healed_any = False
        for sym, bridge in list(self.positions.items()):
            pos = bridge.position
            if pos.signal_quality != "IMPORTED":
                continue
            if pos.atr > 0 or pos.target > 0:
                continue

            try:
                tf = helpers.get_timeframe(sym, self.validated_symbols)
                period = "60d" if tf in ("4h", "1h") else "5d"
                batch = self.data_fetcher.fetch_batch([sym], interval=tf, period=period)
                df = batch.get(sym)
                atr_native = helpers.calculate_atr(df)
                fx = get_fx_rate(sym)
                atr = atr_native * fx if atr_native > 0 else 0.0

                if atr > 0:
                    pos.atr = atr
                    if pos.direction == "long":
                        pos.target = pos.entry_price + IMPORT_TARGET_ATR_MULT * atr
                    else:
                        pos.target = pos.entry_price - IMPORT_TARGET_ATR_MULT * atr
                    self.logger.info(
                        "[HEAL] %s: ATR=$%.4f, target=$%.2f (was 0)",
                        sym,
                        atr,
                        pos.target,
                    )
                else:
                    # Fallback: set target from percentage
                    if pos.direction == "long":
                        pos.target = pos.entry_price * (1 + IMPORT_FALLBACK_PCT)
                    else:
                        pos.target = pos.entry_price * (1 - IMPORT_FALLBACK_PCT)
                    self.logger.info(
                        "[HEAL] %s: ATR unavailable, fallback target=$%.2f",
                        sym,
                        pos.target,
                    )

                healed_any = True
            except Exception:
                self.logger.debug("[HEAL] Failed to heal %s", sym, exc_info=True)

        if healed_any:
            self.save_state()

    # =========================================================================
    # TRADING — EXIT (src.ib_live.exit_executor)
    # =========================================================================

    def _update_all_positions(self) -> None:
        """Evaluate exits for all open positions."""
        exit_executor.update_all_positions(
            self.positions,
            self.order_manager,
            self.config,
            self.portfolio_name,
            trades=self.trades,
            recently_closed=self.recently_closed,
            state=self.state,
            current_vix=self.current_vix,
            get_current_price=self._get_current_price,
            get_contract=self._get_contract,
            save_state=self.save_state,
            notify=self._notify,
            notify_exit=self._notify_exit,
            notify_partial_exit=self._notify_partial_exit,
            log_decision=self._log_decision,
            recalculate_equity=self._recalculate_equity,
            order_monitor=self.order_monitor,
            connector=self.connector,
            contract_cache=self._contract_cache,
            calendar=self.calendar,
            app_cfg=self._app_cfg,
            dry_run=self.dry_run,
            stop_max_failures=self.stop_max_failures,
            bracket_order_timeout=self.bracket_order_timeout,
            log=self.logger,
        )

    # =========================================================================
    # TRADING — RECONCILIATION (src.ib_live.reconciliation)
    # =========================================================================

    def _periodic_reconciliation(self) -> None:
        cash, commissions = reconciliation.periodic_reconciliation(
            positions=self.positions,
            connector=self.connector,
            order_manager=self.order_manager,
            config=self.config,
            contract_cache=self._contract_cache,
            price_fetcher=self.price_fetcher,
            portfolio_name=self.portfolio_name,
            equity=self.state.equity,
            cash=self.state.cash,
            trades=self.trades,
            recon_missing_counts=self._recon_missing_counts,
            recon_auto_remove_threshold=self._recon_auto_remove_threshold,
            positions_lock=self._positions_lock,
            notify_fn=lambda msg: self._notify(msg),
            save_state_fn=self.save_state,
            recalculate_equity_fn=self._recalculate_equity,
            log=self.logger,
            validated_symbols=self.validated_symbols,
            recently_closed=self.recently_closed,
            order_monitor=self.order_monitor,
            dry_run=self.dry_run,
            data_fetcher=self.data_fetcher,
            notify_exit_fn=self._notify_exit,
            log_decision_fn=self._log_decision,
            total_commissions=self.state.total_commissions,
        )
        self.state.cash = cash
        self.state.total_commissions = commissions
        # Re-calculate equity AFTER updating state.cash (bug fix v3.55.2:
        # reconciliation.py calls recalculate_equity_fn() internally before
        # the wrapper assigns state.cash, so state.equity was computed with
        # stale cash -- e.g. $10K instead of $2.6K after import deduction)
        self._recalculate_equity()

    # =========================================================================
    # SHUTDOWN (src.ib_live.connection_manager)
    # =========================================================================

    def _shutdown(self) -> None:
        connection_manager.shutdown(
            self.connector,
            self.order_monitor,
            self._fetch_executor,
            self.positions,
            self.save_state,
            self.dry_run,
            self.state.equity,
            lambda msg: self._notify(msg),
            self.logger,
        )

    # =========================================================================
    # CLOSURE FACTORIES — Create callbacks for cross-module delegation
    # =========================================================================

    def _make_execute_entry_fn(self):
        """Create execute_entry closure for scanner callback.

        The scanner calls ``fn(symbol, signal) -> bool``. This closure
        calculates shares, delegates to entry_executor (which mutates
        ``self.state`` on success), then applies crypto-disable updates.
        """

        def fn(symbol: str, signal_dict: dict) -> bool:
            shares = scanner.calculate_shares(
                signal=signal_dict,
                equity=self.state.equity,
                portfolio_name=self.portfolio_name,
                config=self.config,
                trades=self.trades,
                current_regime=self.current_regime,
                current_vix=self.current_vix,
                log=self.logger,
            )
            success, crypto_update = entry_executor.execute_entry(
                symbol=symbol,
                signal=signal_dict,
                shares=shares,
                positions=self.positions,
                trades=self.trades,
                state=self.state,
                config=self.config,
                connector=self.connector,
                order_manager=self.order_manager,
                order_monitor=self.order_monitor,
                contract_cache=self._contract_cache,
                portfolio_name=self.portfolio_name,
                dry_run=self.dry_run,
                positions_lock=self._positions_lock,
                recently_closed=self.recently_closed,
                price_fetcher=self.price_fetcher,
                bracket_order_timeout=self.bracket_order_timeout,
                crypto_disabled_info=(
                    self._crypto_disabled,
                    self._crypto_disable_reason,
                ),
                notify_entry_fn=self._notify_entry,
                notify_fn=self._notify_ib_error,
                log_decision_fn=self._log_decision,
                save_state_fn=self.save_state,
                recalculate_equity_fn=self._recalculate_equity,
                logger=self.logger,
                use_limit_orders=self.use_limit_orders,
                limit_order_timeout=self.limit_order_timeout,
                use_adaptive_orders=self.use_adaptive_orders,
                adaptive_timeout=self.adaptive_timeout,
                use_native_trailing=self.use_native_trailing,
                use_real_commissions=self.use_real_commissions,
                commission_report_timeout=self.commission_report_timeout,
            )
            if success:
                self._recalculate_equity()
            if crypto_update:
                self._crypto_disabled = crypto_update[0]
                self._crypto_disable_reason = crypto_update[1]
            return success

        return fn

    def _make_execute_conditional_fn(self):
        """Create conditional order placement closure for scanner callback.

        Returns fn(symbol, signal) -> bool. Places a PriceCondition LMT
        order in IB and tracks it via ConditionalTracker.
        """

        def fn(symbol: str, signal_dict: dict) -> bool:
            if not self.conditional_tracker or not self.conditional_tracker.can_place():
                return False
            if not self.order_manager or not self.connector:
                return False

            # Calculate shares
            shares = scanner.calculate_shares(
                signal=signal_dict,
                equity=self.state.equity,
                portfolio_name=self.portfolio_name,
                config=self.config,
                trades=self.trades,
                current_regime=self.current_regime,
                current_vix=self.current_vix,
                log=self.logger,
            )
            if shares <= 0:
                return False

            # Get qualified contract
            contract = self._contract_cache.get(symbol)
            if not contract:
                contract = helpers.qualify_contract(
                    symbol, self.connector, self._contract_cache, self.logger
                )
            if not contract:
                return False

            entry_price = signal_dict.get("entry_price", 0)
            stop_loss = signal_dict.get("stop_loss", 0)
            target = signal_dict.get("target", entry_price * 1.03)
            direction = signal_dict.get("direction", "long")
            action = "BUY" if direction == "long" else "SELL"

            # Trigger price: the current price level we expect to cross
            # For LONG: trigger when price drops to entry
            # For SHORT: trigger when price rises to entry
            trigger_price = entry_price

            from src.ibkr.orders import OrderRequest, OrderType, TimeInForce

            order_req = OrderRequest(
                contract=contract,
                action=action,
                quantity=shares,
                order_type=OrderType.LIMIT,
                limit_price=entry_price,
                stop_loss=stop_loss if stop_loss else None,
                take_profit=target if target else None,
                time_in_force=TimeInForce.GTC,
                price_condition=trigger_price,
                symbol=symbol,
            )
            order_id = self.order_manager.create_conditional_order(order_req)
            if not order_id:
                return False

            import time as _time_mod

            from src.ib_live.conditional_tracker import PendingConditional

            now = _time_mod.time()
            pending = PendingConditional(
                symbol=symbol,
                order_id=order_id,
                trigger_price=trigger_price,
                entry_price=entry_price,
                direction=direction,
                shares=shares,
                stop_loss=stop_loss,
                target=target,
                signal=signal_dict,
                placed_at=now,
                expires_at=now + self.conditional_ttl_minutes * 60,
                portfolio_name=self.portfolio_name,
            )
            return self.conditional_tracker.place(pending)

        return fn

    def _make_execute_full_exit_fn(self):
        """Create execute_full_exit closure for process_close_requests."""

        def _do_exit(bridge, reason, price) -> bool:
            return exit_executor.execute_full_exit(
                bridge=bridge,
                exit_reason=reason,
                exit_price=price,
                positions=self.positions,
                trades=self.trades,
                recently_closed=self.recently_closed,
                state=self.state,
                config=self.config,
                portfolio_name=self.portfolio_name,
                get_contract=self._get_contract,
                save_state=self.save_state,
                notify=self._notify,
                notify_exit=self._notify_exit,
                log_decision=self._log_decision,
                recalculate_equity=self._recalculate_equity,
                order_manager=self.order_manager,
                order_monitor=self.order_monitor,
                dry_run=self.dry_run,
                bracket_order_timeout=self.bracket_order_timeout,
                log=self.logger,
            )

        return _do_exit

    def _make_on_ib_error_fn(self):
        """Create IB error callback for connector registration.

        Cached as self._on_ib_error_fn at init (LOW-A10).
        """

        def fn(reqId, errorCode, errorString, contract=None):
            connection_manager.on_ib_error(
                reqId,
                errorCode,
                errorString,
                self.positions,
                self._on_orphaned_order_fn,
                self.logger,
                contract,
            )

        return fn

    def _make_on_orphaned_order_fn(self):
        """Create orphaned order callback for OrderMonitor.

        Cached as self._on_orphaned_order_fn at init (LOW-A10).
        """

        def fn(order_id: int, symbol: str, reason: str) -> None:
            connection_manager.on_orphaned_order(
                order_id,
                symbol,
                reason,
                self.order_monitor,
                self.positions,
                self._positions_lock,
                self._place_stop_fn,
                self.save_state,
                self.logger,
                order_manager=self.order_manager,
            )

        return fn

    def _make_place_stop_fn(self):
        """Create place_protective_stop closure for orphan recovery.

        Cached as self._place_stop_fn at init (LOW-A10).
        """

        def fn(symbol: str, direction: str, shares: float, stop_price: float) -> int | None:
            return exit_executor.place_protective_stop(
                symbol,
                direction,
                shares,
                stop_price,
                order_manager=self.order_manager,
                connector=self.connector,
                contract_cache=self._contract_cache,
                dry_run=self.dry_run,
                log=self.logger,
            )

        return fn

    # =========================================================================
    # MAIN DAEMON LOOP
    # =========================================================================

    def run(self) -> None:
        """Main daemon loop: scan -> enter -> update -> reconcile -> repeat."""
        self.logger.info("=" * 70)
        self.logger.info("IB LIVE V4 TRADER — %s portfolio", self.portfolio_name)
        self.logger.info("Equity: $%s | Dry run: %s", f"{self.state.equity:,.2f}", self.dry_run)
        self.logger.info("=" * 70)

        # Load state
        self.load_state()

        # Check portfolio mismatch: state file may have positions from a
        # different portfolio.  Using wrong exit parameters (breakeven,
        # trailing, partial-exit) can cause unexpected behaviour.
        state_portfolio = getattr(self, "_state_portfolio", "")
        if state_portfolio and state_portfolio != self.portfolio_name and self.positions:
            if not self.force:
                raise SystemExit(
                    f"[FATAL] State has {state_portfolio} positions but starting "
                    f"{self.portfolio_name}. "
                    f"Use --reset to clear or --force to override."
                )
            self.logger.warning(
                "PORTFOLIO MISMATCH (--force): %d open positions from %s "
                "but starting with %s. Exit rules will use %s parameters.",
                len(self.positions),
                state_portfolio,
                self.portfolio_name,
                self.portfolio_name,
            )

        # Connect to IB (infinite retry — only exits on shutdown signal)
        if not self.dry_run and self.connector:
            if not self._connect_with_retry():
                return
            self._setup_order_manager()
            # Wire disconnect/reconnect Telegram notifications
            self.connector.on_disconnected_callback = self._on_ib_disconnected
            self.connector.on_connected_callback = self._on_ib_reconnected
            self._write_heartbeat("qualifying")
            self._prequalify_contracts()

        # Start order monitor (Layer 2)
        self._start_order_monitor()

        # PnL streaming (reqPnL for account-level daily/unrealized/realized P&L)
        if not self.dry_run and self.connector and self.ib_pnl_streaming:
            connection_manager.setup_pnl_streaming(self.connector, self.state, log=self.logger)

        # Conditional order tracker (Phase 4B)
        if self.conditional_orders_enabled and self.order_manager and not self.dry_run:
            from src.ib_live.conditional_tracker import ConditionalTracker

            self.conditional_tracker = ConditionalTracker(
                order_manager=self.order_manager,
                ttl_minutes=self.conditional_ttl_minutes,
                max_pending=self.max_conditional_per_portfolio,
            )
            self.logger.info(
                "[CONDITIONAL] Tracker initialized: TTL=%dm, max=%d",
                self.conditional_ttl_minutes,
                self.max_conditional_per_portfolio,
            )

        # Immediate reconciliation: verify state matches actual IB positions
        # before displaying startup message (fixes stale equity/positions on restart)
        if not self.dry_run and self.connector:
            try:
                self.logger.info("[STARTUP] Running immediate reconciliation with IB...")
                self._periodic_reconciliation()
                self.logger.info(
                    "[STARTUP] Reconciliation done: equity=$%.2f, %d positions",
                    self.state.equity,
                    len(self.positions),
                )
            except Exception:
                self.logger.warning(
                    "[STARTUP] Reconciliation failed, using state file values",
                    exc_info=True,
                )

        # Notify startup (equity/positions are now reconciled with IB)
        mode = "DRY RUN" if self.dry_run else "LIVE"
        self._notify(
            f"STARTED ({mode}) | Equity: ${self.state.equity:,.2f} | "
            f"Positions: {len(self.positions)}"
        )

        # Signal handlers for graceful shutdown
        def _handle_signal(signum, _frame):
            self.logger.info("Signal %s received, shutting down...", signum)
            self._shutdown_requested = True

        signal.signal(signal.SIGINT, _handle_signal)
        try:
            signal.signal(signal.SIGBREAK, _handle_signal)  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
        try:
            signal.signal(signal.SIGTERM, _handle_signal)
        except (ValueError, OSError):
            pass

        last_scan: float = 0
        last_trailing: float = 0
        last_reconcile: float = 0
        last_regime: float = 0
        cycle_count = 0
        kill_switch_notified = False
        consecutive_trailing_errors = 0
        max_consecutive_errors = 10

        try:
            while not self._shutdown_requested:
                now = time.time()
                cycle_count += 1

                # ── Kill switch check ─────────────────────────────────
                kill_switch_active = KILL_SWITCH_FILE.exists()
                if kill_switch_active:
                    self.logger.warning(
                        "[KILL SWITCH] STOP_TRADING file detected — "
                        "pausing entries (positions still monitored)"
                    )
                    if not kill_switch_notified:
                        # Cancel all pending orders atomically
                        if self.order_manager:
                            try:
                                self.order_manager.cancel_all_orders()
                            except Exception:
                                self.logger.warning(
                                    "[KILL SWITCH] Failed to cancel all orders",
                                    exc_info=True,
                                )
                        # Cancel all pending conditional orders
                        if self.conditional_tracker:
                            n = self.conditional_tracker.cancel_all()
                            if n:
                                self.logger.info("[KILL SWITCH] Cancelled %d conditional orders", n)
                        self._notify("KILL SWITCH — trading paused, orders cancelled")
                        kill_switch_notified = True
                elif kill_switch_notified:
                    self._notify("Kill switch cleared — trading resumed")
                    kill_switch_notified = False

                # ── Day reset ────────────────────────────────────────
                today = datetime.now(tz=UTC).strftime("%Y-%m-%d")
                if today != self.state.day_start_date:
                    self.state.day_start_equity = self.state.equity
                    self.state.day_start_date = today

                # ── Regime update (every 5min) ────────────────────────
                if now - last_regime >= 300:
                    try:
                        self._update_regime()
                    except Exception:
                        self.logger.error("[CYCLE] Regime update error", exc_info=True)
                    last_regime = now

                # ── Connection health check ──────────────────────────
                if (
                    not self.dry_run
                    and self.connector
                    and cycle_count % self._connection_check_cycles == 0
                    and not self.connector.is_connection_alive()
                ):
                    self.logger.warning("[HEALTH] IB connection lost, reconnecting...")
                    self._notify("IB CONNECTION LOST — reconnecting...")
                    if self.order_monitor:
                        self.order_monitor.stop()
                    if self._connect_with_retry():
                        self._setup_order_manager()
                        self._start_order_monitor()
                        self._prequalify_contracts()
                        self._needs_requalify = False  # handled
                        self._notify("IB CONNECTION RESTORED")
                    else:
                        break

                # ── Deferred contract re-qualification (Bug #111) ───
                if self._needs_requalify and not self.dry_run and self.connector:
                    self.logger.info("[RECONNECT] Running deferred contract re-qualification")
                    self._prequalify_contracts()
                    self._needs_requalify = False

                # ── Secdefil recovery re-qualification (Bug #113) ────
                # When secdefil was down during startup, 0 symbols qualified.
                # When Error 2158 arrives (secdefil OK), re-qualify.
                if (
                    not self.dry_run
                    and self.connector
                    and self.connector.secdefil_recovered
                    and not self.validated_symbols
                ):
                    self.connector.secdefil_recovered = False
                    self.logger.info(
                        "[SECDEFIL] secdefil recovered — reloading watchlist and re-qualifying"
                    )
                    self.validated_symbols = helpers.load_validated_symbols_for_ib()
                    self._contract_cache.clear()
                    self._prequalify_contracts()

                # ── Monitor thread health ────────────────────────────
                if self.order_monitor and not self.order_monitor.is_running:
                    self.logger.error("[HEALTH] OrderMonitor thread died! Restarting...")
                    notifications.notify(
                        self.logger,
                        self.portfolio_name,
                        "WARNING: OrderMonitor thread died — restarting L2 stop protection",
                    )
                    self._start_order_monitor()

                # ── Process manual close requests (from Telegram) ─────
                try:
                    self._process_close_requests()
                except Exception:
                    self.logger.error("[CYCLE] Close request error", exc_info=True)

                # ── Auto-heal imported positions (ATR/target) ────────
                try:
                    self._heal_imported_positions()
                except Exception:
                    self.logger.error("[CYCLE] Error healing imported positions", exc_info=True)

                # ── Update positions (trailing stops) ────────────────
                if now - last_trailing >= self.trailing_update_interval:
                    try:
                        self._update_all_positions()
                        consecutive_trailing_errors = 0
                    except Exception:
                        consecutive_trailing_errors += 1
                        self.logger.error(
                            "[CYCLE] Error updating positions (%d/%d)",
                            consecutive_trailing_errors,
                            max_consecutive_errors,
                            exc_info=True,
                        )
                        if consecutive_trailing_errors >= max_consecutive_errors:
                            self._notify(
                                f"CRITICAL: Position updates failed "
                                f"{max_consecutive_errors}x consecutively — "
                                f"activating kill switch. "
                                f"Crypto positions may be UNPROTECTED."
                            )
                            KILL_SWITCH_FILE.touch()
                            self.logger.critical(
                                "[HEALTH] Kill switch activated after %d "
                                "consecutive trailing stop failures",
                                max_consecutive_errors,
                            )
                    last_trailing = now

                # ── Scan for signals (skip if kill switch active) ────
                if kill_switch_active:
                    self._write_heartbeat("paused_kill_switch")
                elif now - last_scan >= self.scan_interval:
                    # Write heartbeat BEFORE scan — scan takes 8-9 min for
                    # 190+ symbols, which exceeds the 300s heartbeat timeout
                    # and causes Telegram to show false "IB off" (Bug #108).
                    try:
                        self._write_heartbeat()
                    except Exception:
                        pass
                    try:
                        self._scan_and_enter()
                    except Exception:
                        self.logger.error("[CYCLE] Error scanning signals", exc_info=True)
                    last_scan = now

                # ── Check pending conditional orders (Phase 4B) ────
                if self.conditional_tracker and self.conditional_tracker.count > 0:
                    try:
                        filled = self.conditional_tracker.check_and_process()
                        for cond in filled:
                            self.logger.info(
                                "[CONDITIONAL] %s FILLED — creating position",
                                cond.symbol,
                            )
                            # Re-use the standard entry flow with the original signal
                            self._execute_entry_fn(cond.symbol, cond.signal)
                    except Exception:
                        self.logger.error(
                            "[CYCLE] Error checking conditional orders", exc_info=True
                        )

                # ── Reconciliation ───────────────────────────────────
                if now - last_reconcile >= self.reconcile_interval:
                    try:
                        self._periodic_reconciliation()
                    except Exception:
                        self.logger.error("[CYCLE] Error in reconciliation", exc_info=True)
                    last_reconcile = now

                # ── Heartbeat ────────────────────────────────────────
                try:
                    self._write_heartbeat()
                except Exception as e:
                    self.logger.debug("Heartbeat write failed: %s", e)

                # Cap at 30s to stay responsive to shutdown signals and
                # orphan-recovery callbacks from OrderMonitor thread.
                for _ in range(min(30, self.trailing_update_interval)):
                    if self._shutdown_requested:
                        break
                    time.sleep(1)

        except KeyboardInterrupt:
            self.logger.info("Keyboard interrupt received")
        finally:
            self._shutdown()

    # =========================================================================
    # STATUS
    # =========================================================================

    def print_status(self) -> None:
        """Print current status summary."""
        self.load_state()
        status_printer.print_status(
            self.portfolio_name,
            self.state.equity,
            self.state.cash,
            self.positions,
            self.trades,
            self.state.total_commissions,
        )

    def import_positions(self) -> None:
        """Connect to IB, import untracked positions into state, and exit.

        One-shot CLI operation (``--import-positions``).  Connects to IB
        Gateway, loads persisted state, runs a single reconciliation pass
        (which imports any IB positions not yet tracked), saves state,
        prints a summary, and disconnects.
        """
        self.load_state()

        pos_before = set(self.positions.keys())

        # Connect to IB
        if not self.connector:
            print("ERROR: No IB connector (dry-run mode?)")
            return
        if not self.connector.connect():
            print("ERROR: Failed to connect to IB Gateway")
            return

        try:
            # Set up order manager so protective stops can be placed
            self._setup_order_manager()

            # Run reconciliation (imports untracked IB positions)
            self._periodic_reconciliation()

            # Recalculate equity after imports
            self._recalculate_equity()

            # Save final state
            self.save_state()

            # Report results
            pos_after = set(self.positions.keys())
            imported = pos_after - pos_before
            if imported:
                print(f"\nImported {len(imported)} position(s):")
                for sym in sorted(imported):
                    bridge = self.positions[sym]
                    p = bridge.position
                    atr_str = f"ATR=${p.atr:.4f}" if p.atr > 0 else "ATR=fallback"
                    print(
                        f"  {sym}: {p.direction.upper()} x{p.shares:.4f} "
                        f"@ ${p.entry_price:.2f} (SL=${p.stop_loss:.2f} "
                        f"TP=${p.target:.2f} {atr_str})"
                    )
            else:
                print("\nNo new positions to import (state already in sync).")

            print(f"\nEquity: ${self.state.equity:,.2f} | Cash: ${self.state.cash:,.2f}")
            print(f"Total positions: {len(self.positions)}")
        finally:
            self.connector.disconnect()


# =============================================================================
# CLI ENTRY POINT
# =============================================================================


def main():
    # ── Windows UTF-8 Fix (must be before any logging) ─────────────────
    import io
    import sys

    if sys.platform == "win32":
        if hasattr(sys.stdout, "buffer"):
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        if hasattr(sys.stderr, "buffer"):
            sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="IB Live V4 Trader — src/core integrated")
    parser.add_argument(
        "--portfolio",
        default=None,
        help="Portfolio: CONSERVATIVE, HYBRID, SMART, CARVER, MAX",
    )
    parser.add_argument(
        "--capital",
        type=float,
        default=None,
        help="Virtual initial capital (default: from config)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Log decisions but don't place orders",
    )
    parser.add_argument("--status", action="store_true", help="Show current status and exit")
    parser.add_argument(
        "--interval",
        type=int,
        default=None,
        help="Scan interval in seconds",
    )
    parser.add_argument(
        "--close-all",
        action="store_true",
        help="Close all IB positions, cancel orders, reset state",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Reset state file and circuit breaker (no IB connection)",
    )
    parser.add_argument(
        "--import-positions",
        action="store_true",
        help="Connect to IB, import untracked positions into state, and exit",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force start even with portfolio mismatch",
    )
    args = parser.parse_args()

    # ── Logging Setup ───────────────────────────────────────────────────
    log_file = PROJECT_ROOT / "logs" / "ib_live_v4.log"
    log_file.parent.mkdir(exist_ok=True)

    from logging.handlers import RotatingFileHandler

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            RotatingFileHandler(
                str(log_file),
                maxBytes=20_971_520,  # 20 MB
                backupCount=5,
                encoding="utf-8",
            ),
            logging.StreamHandler(),
        ],
    )

    # Suppress ib_async.Decoder ERROR-level noise (stale reqId KeyErrors
    # during reconnection — library race condition, not a bot bug)
    logging.getLogger("ib_async.Decoder").setLevel(logging.CRITICAL)

    # ── Config ──────────────────────────────────────────────────────────
    app_cfg = get_config()
    ib_cfg = app_cfg.ib_live_v4

    portfolio_name = args.portfolio or ib_cfg.portfolio
    virtual_equity = args.capital or (
        ib_cfg.virtual_initial_capital if ib_cfg.use_virtual_equity else None
    )

    # ── Early exit: --reset (no IB connection needed) ────────────────
    if args.reset:
        capital = virtual_equity or 10000.0
        print(f"Resetting IB Live V4 state for {portfolio_name}...")
        status_printer.reset_state_files(portfolio_name=portfolio_name, initial_capital=capital)
        print("\nDone!")
        return

    # ── Early exit: --close-all (needs IB only) ───────────────────────
    if args.close_all:
        capital = virtual_equity or 10000.0
        print(f"Close-all for IB Live V4 ({portfolio_name})...")
        connector = IBKRConnector(
            host=ib_cfg.host,
            port=ib_cfg.port,
            client_id=ib_cfg.client_id,
            timeout=ib_cfg.timeout,
            max_reconnect_attempts=ib_cfg.max_reconnect_attempts,
        )
        if not connector.connect():
            print("ERROR: Failed to connect to IB Gateway")
            return
        try:
            # Cancel ALL pending orders atomically before closing positions
            from src.ibkr.orders import OrderManager

            try:
                om = OrderManager(ib=connector.ib, account_id=connector.account_id)
                om.cancel_all_orders()
            except Exception:
                logging.getLogger(__name__).warning(
                    "Failed to cancel all orders via reqGlobalCancel", exc_info=True
                )
            status_printer.close_all_positions(
                connector=connector,
                portfolio_name=portfolio_name,
                initial_capital=capital,
            )
        finally:
            connector.disconnect()
        return

    # Load TradingConfig (frozen, for src/core)
    trading_config = TradingConfig.from_config_yaml()

    # ── Create Trader ───────────────────────────────────────────────────
    connector: IBKRConnector | None = None  # type: ignore[no-redef]
    if (not args.dry_run and not args.status) or args.import_positions:
        connector = IBKRConnector(
            host=ib_cfg.host,
            port=ib_cfg.port,
            client_id=ib_cfg.client_id,
            timeout=ib_cfg.timeout,
            max_reconnect_attempts=ib_cfg.max_reconnect_attempts,
        )

    # Optional dependencies (best-effort)
    def _try_init(cls, *args, **kwargs):
        """Instantiate *cls* if not None, returning None on failure."""
        if cls is None:
            return None
        try:
            return cls(*args, **kwargs)
        except Exception as e:
            logger.warning("Failed to init %s: %s", cls.__name__, e)
            return None

    data_fetcher = _try_init(HybridFetcher)

    # Wrap Yahoo fetcher with IB 3-tier data fetcher if configured
    ds_cfg = ib_cfg.data_source
    if ds_cfg.prefer_ib and IBDataFetcher is not None and data_fetcher is not None:
        try:
            data_fetcher = IBDataFetcher(
                connector=connector,
                yahoo_fetcher=data_fetcher,
                log=logger,
                cache_ttl=ds_cfg.cache_ttl_seconds,
                pacing_limit=ds_cfg.pacing_limit,
                ib_timeout=ds_cfg.ib_timeout_seconds,
                prefer_ib=True,
            )
            logger.info("IB Data Fetcher enabled (3-tier: IB realtime -> delayed -> Yahoo)")
        except Exception as e:
            logger.warning("Failed to init IBDataFetcher, using Yahoo only: %s", e)

    price_fetcher = _try_init(PriceFetcher)
    regime_detector = _try_init(MarketRegimeDetector)
    sector_regime = _try_init(SectorRegimeDetector)
    calendar = _try_init(TradingCalendar)
    circuit_breaker = _try_init(
        CircuitBreakerManager,
        config=app_cfg.circuit_breakers,
        initial_capital=virtual_equity or 10000.0,
        state_file=PROJECT_ROOT / "data" / f"circuit_breaker_ib_{portfolio_name.lower()}.json",
    )
    scorer = _try_init(UnifiedSignalScorer)

    trader = IBLiveTraderV4(
        portfolio_name=portfolio_name,
        config=trading_config,
        connector=connector,
        data_fetcher=data_fetcher,
        price_fetcher=price_fetcher,
        regime_detector=regime_detector,
        sector_regime=sector_regime,
        calendar=calendar,
        circuit_breaker=circuit_breaker,
        scorer=scorer,
        virtual_equity=virtual_equity,
        dry_run=args.dry_run or args.status,
        force=args.force,
    )

    if args.interval:
        trader.scan_interval = args.interval

    # ── Execute ─────────────────────────────────────────────────────────
    if args.import_positions:
        trader.import_positions()
    elif args.status:
        trader.print_status()
    else:
        trader.run()


if __name__ == "__main__":
    main()
