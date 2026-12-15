"""
Entry Pipeline - Entry Orchestration for Paper Trading
=======================================================

Handles all entry-related operations:
  - _check_base_entry_criteria: I/O-dependent checks (circuit breakers,
    cooling, EOD, correlation, VIX, cash)
  - _can_enter_conservative / _can_enter_hybrid / _can_enter_smart /
    _can_enter_carver / _can_enter_max: Per-portfolio entry filters
    (I/O stage + core filter delegation)
  - _enter_position: Position creation with commission, sizing, rollback
  - get_dynamic_rr_threshold: MAX portfolio dynamic R:R

The actual entry filter logic is in src/core/entry_filters.py;
this module is the I/O wrapper that checks calendar, sector regime,
circuit breakers, etc. before calling core.

Extracted from paper_trader_v4.py (Phase 3 of Task #14).

Created: 2026-02-07
"""

from __future__ import annotations

import logging
import math
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, cast

from src.core import (
    BULL_ETFS,
    INVERSE_ETFS,
    SECTOR_MAP,
    Position,
    Trade,
    TradingConfig,
    calculate_carver_size,
    calculate_commission,
    calculate_smart_size,
    can_enter_carver,
    can_enter_conservative,
    can_enter_hybrid,
    can_enter_max,
    can_enter_smart,
    get_transition_multiplier,
    is_leveraged_etf,
)
from src.core.asset_class import AssetClass
from src.core.entry_filters import EntryDecision
from src.core.position_sizer import (
    calculate_cfd_size,
    calculate_forex_size,
    calculate_futures_size,
    round_shares_to_lot,
)
from src.core.symbol_registry import (
    get_cfd_spec,
    get_contract_spec,
    get_forex_spec,
    get_fx_rate,
    get_price_in_usd,
    get_registry,
)
from src.paper_trading.constants import (
    MAX_CRYPTO_DYNAMIC_RR,
    MAX_CRYPTO_MIN_RR,
    MAX_CRYPTO_RR_HIGH,
    MAX_CRYPTO_RR_LOW,
    MAX_CRYPTO_RR_NORMAL,
    MAX_LEVERAGED_ETFS,
    MAX_PER_SECTOR,
    MAX_STOCK_DYNAMIC_RR,
    MAX_STOCK_MIN_RR,
    MAX_STOCK_RR_HIGH,
    MAX_STOCK_RR_LOW,
    MAX_STOCK_RR_NORMAL,
    REOPEN_COOLDOWN_MINUTES,
    VOLUME_AVG_BARS,
)
from src.utils.notification_queue import (
    add_cooling_expired_notification,
    add_cooling_notification,
    add_entry_notification,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    import pandas as pd

    from src.core.types import SignalDict
    from src.paper_trading.portfolio import Portfolio
    from src.paper_trading.state_manager import StateManager

logger = logging.getLogger(__name__)


def _resolve_entry_price(signal: Mapping[str, Any]) -> float | None:
    """Resolve the live ``entry_price`` for a signal.

    Prefers ``signal["price"]`` (the live tick fetched by the scanner via
    ``get_current_price``) over ``signal["entry_price"]`` (the bar-close
    snapshot from the scorer). The live tick is closer to what the order
    will actually fill at, so using it as ``entry_price`` lets ``/slippage``
    measure the scan-to-entry drift against ``signal_price``.

    Falls back to the bar-close when the live tick is missing or zero (e.g.
    market closed, unavailable data source).

    Returns:
        The resolved entry price, or ``None`` when both fields are absent
        (legacy malformed dict) so the caller's existing None-guard still
        rejects the entry.
    """
    live = signal.get("price")
    if live is not None and live > 0:
        return float(live)
    bar_close = signal.get("entry_price")
    return float(bar_close) if bar_close is not None else None


class EntryPipeline:
    """Orchestrates entry decisions across all five portfolios.

    Performs I/O-dependent checks (circuit breakers, calendar, sector regime,
    correlation, VIX) then delegates to src/core entry_filters for pure logic.

    Args:
        config: Trading configuration.
        scanner: Scanner instance for correlation checks and price data.
        calendar: Trading calendar for market hours / EOD.
        sector_regime: Sector regime detector.
        circuit_breaker: Circuit breaker manager.
        state_manager: StateManager for decision logging.
        get_vix_adjustment: Callable returning VIX position multiplier.
        get_transition_state: Callable returning regime transition state.
        current_vix_getter: Callable returning current VIX level.
        current_regime_getter: Callable returning current market regime string.
        logger_instance: Logger to use.
    """

    def __init__(  # noqa: PLR0917
        self,
        config: TradingConfig,
        scanner: Any,
        calendar: Any,
        sector_regime: Any,
        circuit_breaker: Any,
        state_manager: StateManager,
        get_vix_adjustment: Callable[[], float],
        get_transition_state: Callable[[], str],
        current_vix_getter: Callable[[], float],
        current_regime_getter: Callable[[], str],
        logger_instance: logging.Logger | None = None,
    ):
        self.config = config
        self.scanner = scanner
        self.calendar = calendar
        self.sector_regime = sector_regime
        self.circuit_breaker = circuit_breaker
        self.state_manager = state_manager
        self._get_vix_adjustment = get_vix_adjustment
        self._get_transition_state = get_transition_state
        self._get_current_vix = current_vix_getter
        self._current_regime_ref = current_regime_getter
        self._logger = logger_instance or logger

        # Last reject reason from enter_position() — read by paper_trader_v4.py
        # to log SKIP decisions when the filter passed but sizing/validation failed.
        self.last_reject_reason: str = ""

        # Reference to infrastructure config for EOD minutes
        from src.config import get_config

        self._cfg = get_config()

    # =========================================================================
    # RISK CHECKS
    # =========================================================================

    def _check_cooling_period(self, portfolio: Portfolio) -> tuple[bool, str]:
        """Check if portfolio is in cooling period after consecutive losses."""
        if portfolio.cooling_until:
            now = datetime.now(tz=UTC)
            if now < portfolio.cooling_until:
                remaining = (portfolio.cooling_until - now).total_seconds() / 60
                return False, f"Cooling period ({remaining:.0f}min left)"
            portfolio.cooling_until = None
            portfolio.consecutive_losses = 0
            self._logger.info(f"[{portfolio.name}] Cooling period expired, trading resumed")
            try:
                add_cooling_expired_notification(portfolio.name)
            except Exception as e:
                self._logger.warning(f"Cooling expired notification error: {e}")
        return True, "OK"

    def update_cooling_period(self, portfolio: Portfolio, trade: Trade) -> None:
        """Update cooling period state after a trade closes.

        Uses a time-windowed approach: only losses within the last
        `loss_window_hours` (default 4h) count toward the threshold.
        Winning trades do NOT reset the window — only time expiration does.
        """
        cd = self.config.cooldown

        if not cd.enabled:
            return

        # EOD exits are forced closures, not failed trades — skip cooling
        if hasattr(trade, "exit_reason") and str(trade.exit_reason).startswith("EOD"):
            return

        if cd.exclude_breakeven and cd.breakeven_range_low <= trade.pnl <= cd.breakeven_range_high:
            return

        if trade.pnl < cd.min_loss_dollars:
            # Record loss timestamp
            now = datetime.now(tz=UTC)
            portfolio.loss_times.append(now)

            # Filter to losses within the configured time window
            window_start = now - timedelta(hours=cd.loss_window_hours)
            portfolio.loss_times = [t for t in portfolio.loss_times if t >= window_start]
            portfolio.consecutive_losses = len(portfolio.loss_times)

            if portfolio.consecutive_losses >= cd.consecutive_losses_threshold:
                portfolio.cooling_until = datetime.now(tz=UTC) + timedelta(
                    minutes=cd.cooldown_duration_minutes
                )
                self._logger.warning(
                    f"[{portfolio.name}] Cooling period activated: "
                    f"{portfolio.consecutive_losses} losses in {cd.loss_window_hours}h "
                    f"window (> ${cd.min_loss_dollars})"
                )
                try:
                    add_cooling_notification(
                        portfolio.name,
                        portfolio.consecutive_losses,
                        portfolio.cooling_until.isoformat(),
                    )
                except Exception as e:
                    self._logger.warning(f"Cooling notification error: {e}")
                # Clear loss_times after triggering cooling to avoid re-trigger
                portfolio.loss_times = []
        # Wins don't clear loss_times — time window handles expiration

    def _check_daily_loss_limit(self, portfolio: Portfolio) -> tuple[bool, str]:
        """Check B4: Daily loss limit (per-portfolio override aware)."""
        today = datetime.now(tz=UTC).strftime("%Y-%m-%d")
        if portfolio.day_start_date != today:
            portfolio.day_start_equity = portfolio.get_equity()
            portfolio.day_start_date = today

        equity = portfolio.get_equity()
        if portfolio.day_start_equity > 0:
            daily_pnl_pct = (
                (equity - portfolio.day_start_equity) / portfolio.day_start_equity
            ) * 100
        else:
            daily_pnl_pct = 0.0

        # Resolve the limit through TradingConfig so per-portfolio overrides
        # (e.g. HYBRID -5% to absorb CARVER-sized dollar swings) take effect.
        limit_pct = self.config.get_daily_loss_limit_pct(portfolio.name)
        if daily_pnl_pct <= limit_pct:
            return (
                False,
                f"Daily loss limit ({daily_pnl_pct:.1f}% <= {limit_pct}%)",
            )

        return True, "OK"

    def _check_emergency_halt(self, portfolio: Portfolio) -> tuple[bool, str]:
        """Check B5: Emergency drawdown halt.

        Respects drawdown overrides set by /resume — if user acknowledged
        the drawdown level, entries are allowed until it worsens by 5pp.
        """
        num_positions = len(portfolio.positions)

        if num_positions == 0 and portfolio.cash < portfolio.initial_capital * 0.7:
            self._logger.warning(
                f"[{portfolio.name}] Skipping emergency check: positions=0 but "
                f"cash=${portfolio.cash:.2f} << initial=${portfolio.initial_capital:.2f}"
            )
            return True, "Skipped (positions not loaded)"

        drawdown = portfolio.get_drawdown()
        if drawdown >= self.config.risk.emergency_drawdown_pct:
            # Check if user /resume acknowledged this drawdown level
            from src.utils.pause_manager import should_override_halt

            if should_override_halt(portfolio.name, drawdown):
                return True, "OK (drawdown override active)"
            return (
                False,
                f"Emergency halt (drawdown {drawdown:.1f}% >= {self.config.risk.emergency_drawdown_pct}%)",
            )
        return True, "OK"

    def check_emergency_halt(self, portfolio: Portfolio) -> tuple[bool, str]:
        """Public accessor for emergency halt check (used by run loop)."""
        return self._check_emergency_halt(portfolio)

    def _check_circuit_breakers(
        self,
        portfolio: Portfolio,
        signal: SignalDict | None = None,  # noqa: ARG002
    ) -> tuple[bool, str]:
        """Check circuit breakers using check_all API.

        Uses trailing_stop (current effective stop) for existing positions
        so breakeven/trailing adjustments are reflected in heat.
        """
        try:
            positions_dict = {
                sym: {
                    "entry_price": p.entry_price,
                    "stop_loss": p.stop_loss,
                    "trailing_stop": p.trailing_stop,
                    "shares": p.shares,
                    "multiplier": p.multiplier,
                }
                for sym, p in portfolio.positions.items()
            }
            can_trade, reason = self.circuit_breaker.check_all(
                equity=portfolio.get_equity(),
                vix=self._get_current_vix(),
                positions=positions_dict,
            )
            if not can_trade:
                return False, f"Circuit breaker: {reason}"
        except Exception as e:
            self._logger.warning(f"Circuit breaker check error (fail-close): {e}", exc_info=True)
            return False, "Circuit breaker error (fail-close)"
        return True, "OK"

    # =========================================================================
    # BASE ENTRY CRITERIA
    # =========================================================================

    def check_base_entry_criteria(
        self,
        signal: SignalDict,
        portfolio: Portfolio,
        cycle_entries: list[str] | None = None,
    ) -> tuple[bool, str]:
        """Check I/O-dependent base entry criteria (before core filter).

        Args:
            signal: Signal dict with symbol, entry_price, etc.
            portfolio: Portfolio to check against.
            cycle_entries: Symbols already accepted this scan cycle (for
                intra-cycle correlation filtering).
        """
        symbol = signal.get("symbol", "")

        # Circuit breakers (existing positions, trailing-stop-based heat)
        ok, reason = self._check_circuit_breakers(portfolio, signal=signal)
        if not ok:
            return False, reason

        # Cooling period
        ok, reason = self._check_cooling_period(portfolio)
        if not ok:
            return False, reason

        # Daily loss limit
        ok, reason = self._check_daily_loss_limit(portfolio)
        if not ok:
            return False, reason

        # Emergency halt
        ok, reason = self._check_emergency_halt(portfolio)
        if not ok:
            return False, reason

        # EOD check (I/O: calendar) — REJECT new entries near market close.
        # Semantically different from exit_pipeline's EOD check which CLOSES
        # existing positions.  Both use calendar.should_close_for_eod() but
        # entry also checks is_market_open() and live price availability.
        # CFDs are NOT exempt: they follow underlying exchange hours
        # (e.g., IBJP225-CFD follows TSE 09:00-15:00 JST). Bug fix v3.55.2.
        _eod_asset = AssetClass.for_symbol(symbol)
        _eod_exempt = _eod_asset.is_crypto_like or _eod_asset in (
            AssetClass.FUTURES,
            AssetClass.FOREX,
        )
        if not _eod_exempt:
            # Market-open guard (catches weekends, after-hours, holidays)
            if not self.calendar.is_market_open(symbol):
                return False, "Market closed"
            # Holiday detection: market hours pass but no fresh real-time data
            if self.scanner.get_current_price(symbol) is None:
                return False, "No live price (market may be on holiday)"

            try:
                eod_minutes = self._cfg.market_hours.eod_close_minutes
                should_close, eod_reason = self.calendar.should_close_for_eod(
                    symbol, minutes_before_close=eod_minutes
                )
                if should_close:
                    return False, f"EOD: {eod_reason}"
            except Exception as e:
                self._logger.warning(f"EOD entry check error: {e}")
                return False, "EOD check error (fail-close)"

        # Cooldown after recent close
        if symbol in portfolio.recently_closed:
            closed_time = portfolio.recently_closed[symbol]
            if datetime.now(tz=UTC) - closed_time < timedelta(minutes=REOPEN_COOLDOWN_MINUTES):
                remaining = (
                    REOPEN_COOLDOWN_MINUTES
                    - (datetime.now(tz=UTC) - closed_time).total_seconds() / 60
                )
                return False, f"Cooldown ({remaining:.0f}min)"

        # Correlation filter (I/O: fetches price data)
        # Pass cycle_entries for intra-cycle correlation check
        ok, reason = self.scanner.check_correlation(
            symbol, portfolio, additional_symbols=cycle_entries
        )
        if not ok:
            return False, reason

        # VIX check
        vix_mult = self._get_vix_adjustment()
        if vix_mult <= 0:
            return False, "VIX panic: no entries"

        # Cash check — minimum cost varies by instrument type:
        #   CFD:     margin deposit  = price * margin_pct/100 (e.g. 5%)
        #   Futures: fixed margin    = spec.margin_per_contract
        #   Forex:   min lot * price = ~$1K for 1000 units
        #   Stock/crypto: notional   = price * min_shares (1 or 0.01)
        # Then adds minimum commission to get total floor.
        price = signal.get("entry_price", signal.get("price", 0))
        if price > 0:
            cash_asset = AssetClass.for_symbol(symbol)
            is_crypto_sym = cash_asset == AssetClass.CRYPTO
            price_usd = get_price_in_usd(price, symbol)
            if cash_asset == AssetClass.CFD_INDEX:
                # CFDs: only need margin deposit, not full notional
                _cfd = get_cfd_spec(symbol)
                margin_pct = _cfd.margin_pct if _cfd and _cfd.margin_pct is not None else 5.0
                min_cost = price_usd * (margin_pct / 100)
            elif cash_asset in (AssetClass.FUTURES, AssetClass.CRYPTO_FUTURES):
                # Futures: fixed margin per contract
                if cash_asset == AssetClass.CRYPTO_FUTURES:
                    min_cost = self.config.met_futures.margin_per_contract
                else:
                    _fspec = get_contract_spec(symbol)
                    min_cost = (
                        _fspec.margin_per_contract
                        if _fspec and _fspec.margin_per_contract is not None
                        else price_usd
                    )
            elif cash_asset == AssetClass.FOREX:
                # Forex: margin-based cost for min lot.
                # For XXX/USD pairs (EURUSD), notional = price * min_lot.
                # For USD/XXX pairs (USDJPY), price is ~150 (JPY per USD),
                # so notional is min_lot USD (not price * min_lot which would be ~$150K).
                # Use min_lot as approximate notional in USD (base currency units ~= USD)
                # with a 3% margin estimate — conservative floor for cash check.
                _fxs = get_forex_spec(symbol)
                min_lot = _fxs.min_lot if _fxs and _fxs.min_lot is not None else 1000
                # Notional: min_lot units of base currency. For most pairs,
                # base currency value is close to 1 USD. Margin ~3% of notional.
                forex_margin_pct = 3.0
                min_cost = min_lot * (forex_margin_pct / 100)
            else:
                min_shares = 0.01 if is_crypto_sym else 1
                min_cost = price_usd * min_shares
            min_commission = calculate_commission(
                0.01 if is_crypto_sym else 1,
                price_usd,
                symbol,
                self.config.commissions,
                self.config.leveraged_etfs,
            )
            if portfolio.cash < min_cost + min_commission:
                return False, "Insufficient cash"

        return True, "OK"

    # =========================================================================
    # I/O CHECKS SHARED BY MULTIPLE PORTFOLIOS
    # =========================================================================

    def _io_checks_sector_calendar(self, symbol: str, score: float) -> tuple[bool, str]:
        """Sector regime + calendar checks (shared by all portfolios)."""
        direction = "long" if score > 0 else "short"

        # Sector/calendar checks apply to equities only (stocks + leveraged ETFs).
        # Crypto/futures/forex/CFD trade their own hours and have no sector.
        is_equity_only = AssetClass.for_symbol(symbol).is_equity_like

        if is_equity_only:
            try:
                can_trade, _, sector_reason = self.sector_regime.should_trade_with_sector(
                    symbol, direction
                )
                if not can_trade:
                    return False, f"Sector: {sector_reason}"
            except Exception as e:
                self._logger.warning(f"Sector regime check error for {symbol}: {e}")
                return False, "Sector check error (fail-close)"

        if is_equity_only:
            try:
                window = self.calendar.is_safe_to_trade(symbol)
                if hasattr(window, "can_trade") and not window.can_trade:
                    return False, f"Calendar: {window.reason}"
            except Exception as e:
                self._logger.warning(f"Calendar check error for {symbol}: {e}")
                return False, "Calendar check error (fail-close)"

        return True, "OK"

    def _get_leveraged_count(self, portfolio: Portfolio) -> int:
        """Count leveraged ETF positions in portfolio."""
        return sum(
            1 for s in portfolio.positions if is_leveraged_etf(s, self.config.leveraged_etfs)
        )

    # =========================================================================
    # PER-PORTFOLIO ENTRY FILTERS
    # =========================================================================

    def can_enter_conservative(
        self,
        signal: SignalDict,
        portfolio: Portfolio,
        cycle_entries: list[str] | None = None,
    ) -> EntryDecision:
        """CONSERVATIVE entry: I/O checks + core filter."""
        symbol = signal.get("symbol", "")

        ok, reason = self.check_base_entry_criteria(signal, portfolio, cycle_entries)
        if not ok:
            return EntryDecision(False, reason)

        ok, reason = self._io_checks_sector_calendar(symbol, signal.get("score", 0))
        if not ok:
            return EntryDecision(False, reason)

        snapshot = portfolio.to_snapshot(self.config)
        vix = self._get_current_vix()
        vix = vix if vix > 0 else 20.0
        return can_enter_conservative(
            signal=signal,
            snapshot=snapshot,
            config=self.config,
            current_regime=self._get_current_regime(),
            inverse_etfs=INVERSE_ETFS,
            bull_etfs=BULL_ETFS,
            sector_map=SECTOR_MAP,
            sector_counts=portfolio.get_sector_counts(),
            max_per_sector=MAX_PER_SECTOR,
            max_leveraged=MAX_LEVERAGED_ETFS,
            leveraged_count=self._get_leveraged_count(portfolio),
            vix_level=vix,
        )

    def can_enter_hybrid(
        self,
        signal: SignalDict,
        portfolio: Portfolio,
        df: pd.DataFrame | None = None,
        cycle_entries: list[str] | None = None,
    ) -> EntryDecision:
        """HYBRID entry: I/O checks + core filter."""
        symbol = signal.get("symbol", "")

        ok, reason = self.check_base_entry_criteria(signal, portfolio, cycle_entries)
        if not ok:
            return EntryDecision(False, reason)

        ok, reason = self._io_checks_sector_calendar(symbol, signal.get("score", 0))
        if not ok:
            return EntryDecision(False, reason)

        snapshot = portfolio.to_snapshot(self.config)
        vix = self._get_current_vix()
        vix = vix if vix > 0 else 20.0
        return can_enter_hybrid(
            signal=signal,
            snapshot=snapshot,
            config=self.config,
            df=df,
            current_regime=self._get_current_regime(),
            inverse_etfs=INVERSE_ETFS,
            bull_etfs=BULL_ETFS,
            sector_map=SECTOR_MAP,
            sector_counts=portfolio.get_sector_counts(),
            max_per_sector=MAX_PER_SECTOR,
            max_leveraged=MAX_LEVERAGED_ETFS,
            leveraged_count=self._get_leveraged_count(portfolio),
            volume_avg_bars=VOLUME_AVG_BARS,
            vix_level=vix,
        )

    def can_enter_smart(
        self,
        signal: SignalDict,
        portfolio: Portfolio,
        df: pd.DataFrame | None = None,
        cycle_entries: list[str] | None = None,
    ) -> EntryDecision:
        """SMART entry: I/O checks + core filter."""
        symbol = signal.get("symbol", "")

        ok, reason = self.check_base_entry_criteria(signal, portfolio, cycle_entries)
        if not ok:
            return EntryDecision(False, reason)

        ok, reason = self._io_checks_sector_calendar(symbol, signal.get("score", 0))
        if not ok:
            return EntryDecision(False, reason)

        snapshot = portfolio.to_snapshot(self.config)
        vix = self._get_current_vix()
        vix = vix if vix > 0 else 20.0
        return can_enter_smart(
            signal=signal,
            snapshot=snapshot,
            config=self.config,
            df=df,
            current_regime=self._get_current_regime(),
            inverse_etfs=INVERSE_ETFS,
            bull_etfs=BULL_ETFS,
            sector_map=SECTOR_MAP,
            sector_counts=portfolio.get_sector_counts(),
            max_per_sector=MAX_PER_SECTOR,
            max_leveraged=MAX_LEVERAGED_ETFS,
            leveraged_count=self._get_leveraged_count(portfolio),
            volume_avg_bars=VOLUME_AVG_BARS,
            vix_level=vix,
        )

    def can_enter_carver(
        self,
        signal: SignalDict,
        portfolio: Portfolio,
        cycle_entries: list[str] | None = None,
    ) -> EntryDecision:
        """CARVER entry: I/O checks + core filter."""
        symbol = signal.get("symbol", "")

        ok, reason = self.check_base_entry_criteria(signal, portfolio, cycle_entries)
        if not ok:
            return EntryDecision(False, reason)

        ok, reason = self._io_checks_sector_calendar(symbol, signal.get("score", 0))
        if not ok:
            return EntryDecision(False, reason)

        snapshot = portfolio.to_snapshot(self.config)
        vix = self._get_current_vix()
        vix = vix if vix > 0 else 20.0
        return can_enter_carver(
            signal=signal,
            snapshot=snapshot,
            config=self.config,
            current_regime=self._get_current_regime(),
            inverse_etfs=INVERSE_ETFS,
            bull_etfs=BULL_ETFS,
            sector_map=SECTOR_MAP,
            sector_counts=portfolio.get_sector_counts(),
            max_per_sector=MAX_PER_SECTOR,
            max_leveraged=MAX_LEVERAGED_ETFS,
            leveraged_count=self._get_leveraged_count(portfolio),
            vix_level=vix,
        )

    def can_enter_max(
        self,
        signal: SignalDict,
        portfolio: Portfolio,
        df: pd.DataFrame | None = None,
        cycle_entries: list[str] | None = None,
    ) -> EntryDecision:
        """MAX entry: I/O checks + core filter."""
        symbol = signal.get("symbol", "")

        ok, reason = self.check_base_entry_criteria(signal, portfolio, cycle_entries)
        if not ok:
            return EntryDecision(False, reason)

        ok, reason = self._io_checks_sector_calendar(symbol, signal.get("score", 0))
        if not ok:
            return EntryDecision(False, reason)

        snapshot = portfolio.to_snapshot(self.config)
        vix = self._get_current_vix()
        vix = vix if vix > 0 else 20.0
        return can_enter_max(
            signal=signal,
            snapshot=snapshot,
            config=self.config,
            df=df,
            current_regime=self._get_current_regime(),
            inverse_etfs=INVERSE_ETFS,
            bull_etfs=BULL_ETFS,
            sector_map=SECTOR_MAP,
            sector_counts=portfolio.get_sector_counts(),
            max_per_sector=MAX_PER_SECTOR,
            max_leveraged=MAX_LEVERAGED_ETFS,
            leveraged_count=self._get_leveraged_count(portfolio),
            vix_level=vix,
            volume_avg_bars=VOLUME_AVG_BARS,
        )

    def _get_current_regime(self) -> str:
        """Get current regime from parent trader via closure."""
        # This will be set by the parent PaperTraderV4 instance
        return self._current_regime_ref()

    # =========================================================================
    # DYNAMIC R:R (MAX portfolio)
    # =========================================================================

    def get_dynamic_rr_threshold(self, signal: SignalDict, is_crypto_sym: bool) -> float:
        """Calculate dynamic R:R threshold based on volatility regime."""
        vol_regime = signal.get("volatility_regime", "NORMAL")

        if is_crypto_sym:
            if not MAX_CRYPTO_DYNAMIC_RR:
                return float(MAX_CRYPTO_MIN_RR)
            if vol_regime == "HIGH":
                return float(MAX_CRYPTO_RR_HIGH)
            if vol_regime == "LOW":
                return float(MAX_CRYPTO_RR_LOW)
            return float(MAX_CRYPTO_RR_NORMAL)
        if not MAX_STOCK_DYNAMIC_RR:
            return float(MAX_STOCK_MIN_RR)
        vix = self._get_current_vix()
        vix = vix if vix > 0 else 20.0
        _vix_rr_high = self.config.vix.rr_high
        _vix_rr_low = self.config.vix.rr_low
        if vix > _vix_rr_high or vol_regime == "HIGH":
            return float(MAX_STOCK_RR_HIGH)
        if vix < _vix_rr_low or vol_regime == "LOW":
            return float(MAX_STOCK_RR_LOW)
        return float(MAX_STOCK_RR_NORMAL)

    # =========================================================================
    # ENTER POSITION
    # =========================================================================

    def enter_position(
        self,
        portfolio: Portfolio,
        signal: SignalDict,
        use_smart_sizing: bool = False,
        use_carver_sizing: bool = False,
        df: pd.DataFrame | None = None,  # noqa: ARG002 — caller passes df= by name
        entry_volume_ratio: float = 1.0,
    ) -> bool:
        """Enter a new position."""
        symbol = signal["symbol"]
        # Prefer the live tick (signal["price"]) over the bar-close snapshot
        # (signal["entry_price"]) so the Position records what we actually
        # entered at, not what the bar showed when the signal fired. This is
        # what /slippage diffs against signal_price.
        entry_price = _resolve_entry_price(signal)
        shares = signal.get("shares")

        self.last_reject_reason = ""  # Reset for this attempt

        if entry_price is None or shares is None:
            self.last_reject_reason = "Missing entry_price or shares"
            self._logger.error(
                f"Signal missing entry_price or shares for {symbol}. Keys: {list(signal.keys())}"
            )
            return False
        if shares <= 0 or entry_price <= 0 or math.isnan(entry_price) or math.isnan(shares):
            self._logger.warning(
                f"Invalid shares/price for {symbol}: shares={shares}, price={entry_price}"
            )
            return False

        score = signal.get("score", 0)
        if score == 0:
            self._logger.warning(f"NEUTRAL signal (score=0) for {symbol} - skipping")
            return False
        direction = "long" if score > 0 else "short"

        # Convert international stock prices from local currency to USD.
        # Uses get_fx_rate() (not get_price_in_usd()) because we need the
        # raw rate to convert multiple signal fields (entry, stop, target,
        # ATR, signal_price).  Exit pipeline uses get_price_in_usd() for a
        # single price — both use the same underlying FX rates.
        fx_rate = get_fx_rate(symbol)
        if fx_rate != 1.0:
            entry_price = entry_price * fx_rate
            # Copy signal to avoid mutating the original, convert all prices
            signal = cast("SignalDict", dict(signal))
            signal["entry_price"] = entry_price
            signal["stop_loss"] = signal["stop_loss"] * fx_rate
            signal["target"] = signal["target"] * fx_rate
            if signal.get("atr") is not None:  # Bug Monkey H1: 0.0 is falsy
                signal["atr"] = signal["atr"] * fx_rate
            _sig_price = signal.get("signal_price")
            if _sig_price:
                signal["signal_price"] = _sig_price * fx_rate

        # Stop ATR minimum floor (v3.56.0): Widen stop to per-portfolio minimum
        # if signal's stop distance is too tight. Recalculates target to maintain R:R.
        # Backtest validated: wider stops reduce premature stop-outs, +$3K-$9K P&L.
        stop_atr_min = self.config.get_stop_atr_minimum(portfolio.name, symbol)
        atr_val = signal.get("atr", 0)
        if stop_atr_min > 0 and atr_val > 0:
            current_stop_dist = abs(entry_price - signal["stop_loss"])
            min_stop_dist = stop_atr_min * atr_val
            if current_stop_dist < min_stop_dist:
                signal = cast("SignalDict", dict(signal))  # Copy to avoid mutating shared signal
                rr = signal.get("risk_reward", 1.5)
                if direction == "long":
                    signal["stop_loss"] = entry_price - min_stop_dist
                    signal["target"] = entry_price + rr * min_stop_dist
                else:
                    signal["stop_loss"] = entry_price + min_stop_dist
                    signal["target"] = entry_price - rr * min_stop_dist
                self._logger.debug(
                    f"[{portfolio.name}] Stop floor applied for {symbol}: "
                    f"{current_stop_dist / atr_val:.2f}x -> {stop_atr_min}x ATR "
                    f"(SL=${signal['stop_loss']:.4f}, TP=${signal['target']:.4f})"
                )

        # ── Reject if stop loss is on wrong side of entry (Bug #106) ──
        sl = signal.get("stop_loss", 0)
        if sl > 0 and entry_price > 0:
            if direction == "long" and sl >= entry_price:
                self.last_reject_reason = (
                    f"Stop ${sl:.2f} >= entry ${entry_price:.2f} (LONG, immediate trigger)"
                )
                self._logger.info(
                    "[%s] SKIP %s: %s", portfolio.name, symbol, self.last_reject_reason
                )
                return False
            if direction == "short" and sl <= entry_price:
                self.last_reject_reason = (
                    f"Stop ${sl:.2f} <= entry ${entry_price:.2f} (SHORT, immediate trigger)"
                )
                self._logger.info(
                    "[%s] SKIP %s: %s", portfolio.name, symbol, self.last_reject_reason
                )
                return False

        # Futures/Forex/CFD: integer contract sizing (overrides all other sizing)
        asset_class = AssetClass.for_symbol(symbol)
        is_futures_sym = asset_class in (AssetClass.FUTURES, AssetClass.CRYPTO_FUTURES)
        is_forex_sym = asset_class == AssetClass.FOREX
        is_cfd_sym = asset_class == AssetClass.CFD_INDEX
        is_spot_crypto = asset_class == AssetClass.CRYPTO

        # Determine multiplier for notional value calculations
        multiplier = 1.0  # default for stocks/crypto
        _futures_margin: float = 0.0  # captured for diagnostic logging
        if is_futures_sym:
            equity = portfolio.get_equity()
            if asset_class == AssetClass.CRYPTO_FUTURES:
                # MET-FUT: use MET-specific config
                met_cfg = self.config.met_futures
                multiplier = met_cfg.multiplier
                _futures_margin = met_cfg.margin_per_contract
                shares = calculate_futures_size(
                    equity=equity,
                    price=entry_price,
                    max_position_pct=self.config.positions.max_position_pct,
                    multiplier=met_cfg.multiplier,
                    margin_per_contract=met_cfg.margin_per_contract,
                )
            else:
                # All other futures: use registry
                spec = get_contract_spec(symbol)
                if spec and spec.multiplier is not None and spec.margin_per_contract is not None:
                    multiplier = spec.multiplier
                    _futures_margin = spec.margin_per_contract
                    shares = calculate_futures_size(
                        equity=equity,
                        price=entry_price,
                        max_position_pct=self.config.positions.max_position_pct,
                        multiplier=spec.multiplier,
                        margin_per_contract=spec.margin_per_contract,
                    )
                else:
                    self.last_reject_reason = f"No registry spec for {symbol}"
                    self._logger.warning(self.last_reject_reason)
                    return False
            if shares <= 0:
                _max_val = equity * (self.config.positions.max_position_pct / 100)
                self.last_reject_reason = (
                    f"Futures sizing=0 (margin ${_futures_margin:.0f} > "
                    f"max ${_max_val:.0f} = {self.config.positions.max_position_pct:.0f}% of ${equity:.0f})"
                )
                self._logger.info(
                    "[%s] %s: %s",
                    portfolio.name,
                    symbol,
                    self.last_reject_reason,
                )
                return False
        elif is_forex_sym:
            # Forex: pip-based sizing
            equity = portfolio.get_equity()
            fx_spec = get_forex_spec(symbol)
            if fx_spec and fx_spec.multiplier is not None:
                multiplier = fx_spec.multiplier
            atr = signal.get("atr", 0)
            if fx_spec and fx_spec.pip_size is not None and fx_spec.min_lot is not None and atr > 0:
                shares = calculate_forex_size(
                    equity=equity,
                    price=entry_price,
                    atr=atr,
                    pip_size=fx_spec.pip_size,
                    min_lot=fx_spec.min_lot,
                    symbol=symbol,
                )
            else:
                self.last_reject_reason = (
                    f"Forex sizing failed (spec={fx_spec is not None}, atr={atr})"
                )
                self._logger.warning("[%s] %s: %s", portfolio.name, symbol, self.last_reject_reason)
                return False
            if shares <= 0:
                self.last_reject_reason = f"Forex sizing=0 units for {symbol}"
                self._logger.warning("[%s] %s: %s", portfolio.name, symbol, self.last_reject_reason)
                return False
        elif is_cfd_sym:
            # CFD indices: margin-percentage sizing
            equity = portfolio.get_equity()
            cfd_spec = get_cfd_spec(symbol)
            if cfd_spec and cfd_spec.multiplier is not None and cfd_spec.margin_pct is not None:
                multiplier = cfd_spec.multiplier
                shares = calculate_cfd_size(
                    equity=equity,
                    price=entry_price,
                    max_position_pct=self.config.positions.max_position_pct,
                    margin_pct=cfd_spec.margin_pct,
                    max_notional_pct=self.config.cfd.max_notional_pct,
                )
            else:
                self.last_reject_reason = f"No registry spec for CFD {symbol}"
                self._logger.warning(self.last_reject_reason)
                return False
            if shares <= 0:
                self.last_reject_reason = f"CFD sizing=0 contracts for {symbol}"
                self._logger.warning("[%s] %s: %s", portfolio.name, symbol, self.last_reject_reason)
                return False

        # A5: Dynamic position sizing for SMART portfolio
        if use_smart_sizing and not is_futures_sym and not is_forex_sym and not is_cfd_sym:
            shares = calculate_smart_size(shares, score, self.config)
            # F006: SMART returns float (base * {0.25, 0.5, 0.75, 1.0}); stocks/ETFs
            # must round to int to match IB executor's int() cast (bug #6 pattern).
            # Crypto keeps fractional.
            if not is_spot_crypto:
                shares = float(int(shares))

        # CARVER: ATR-based volatility targeting + Kelly + Transition states
        if (
            use_carver_sizing
            and not is_futures_sym
            and not is_forex_sym
            and not is_cfd_sym
            and signal.get("atr", 0) > 0
        ):
            equity = portfolio.get_equity()
            pnl_list = [t.pnl for t in portfolio.trades]
            transition_mult = get_transition_multiplier(self._get_transition_state(), self.config)
            shares = calculate_carver_size(
                equity,
                entry_price,
                signal["atr"],
                pnl_list,
                self.config,
                transition_mult,
            )
            # F006: CARVER returns float; stocks/ETFs must match IB's int() cast.
            if not is_spot_crypto:
                shares = float(int(shares))
            if shares <= 0:
                self.last_reject_reason = (
                    f"CARVER sizing=0 shares (equity=${equity:.0f}, "
                    f"price=${entry_price:.2f}, atr={signal['atr']:.4f})"
                )
                self._logger.info("[%s] %s: %s", portfolio.name, symbol, self.last_reject_reason)
                return False

        # Compute per-contract margin cost (0 for stocks/crypto = use notional)
        margin_cost_unit = 0.0
        if is_cfd_sym:
            _cfd_spec = get_cfd_spec(symbol)
            if _cfd_spec and _cfd_spec.margin_pct is not None:
                margin_cost_unit = entry_price * multiplier * (_cfd_spec.margin_pct / 100)
        elif is_futures_sym:
            if asset_class == AssetClass.CRYPTO_FUTURES:
                margin_cost_unit = self.config.met_futures.margin_per_contract
            else:
                _fspec = get_contract_spec(symbol)
                if _fspec and _fspec.margin_per_contract is not None:
                    margin_cost_unit = _fspec.margin_per_contract

        # Cash cost per unit: margin for derivatives, notional for stocks/crypto
        cash_per_unit = margin_cost_unit if margin_cost_unit > 0 else entry_price * multiplier

        # Enforce max position size (20% of equity) as safety cap
        equity = portfolio.get_equity()
        max_position_value = equity * (self.config.positions.max_position_pct / 100)
        # For margin instruments, cap is on margin cost (sizing already enforced this)
        position_cost = shares * cash_per_unit
        if position_cost > max_position_value > 0:
            shares = max_position_value / cash_per_unit
            if is_futures_sym or is_cfd_sym or not is_spot_crypto:
                shares = int(shares)
            self._logger.info(
                f"Capped {symbol} to 20%% equity: {shares} units (${max_position_value:.0f})"
            )

        # Commission calculation
        commission = calculate_commission(
            shares,
            entry_price,
            symbol,
            self.config.commissions,
            self.config.leveraged_etfs,
        )

        total_cost = (shares * cash_per_unit) + commission

        # If not enough cash, reduce shares to fit
        if total_cost > portfolio.cash:
            available_for_shares = portfolio.cash * 0.98
            max_affordable_shares = available_for_shares / cash_per_unit

            if is_futures_sym or is_cfd_sym:
                shares = int(max_affordable_shares)
            elif is_spot_crypto:
                shares = max_affordable_shares
            else:
                shares = int(max_affordable_shares)

            if shares < (0.01 if is_spot_crypto and not is_futures_sym else 1):
                self._logger.debug(f"Insufficient cash for even 1 share of {symbol}")
                return False

            commission = calculate_commission(
                shares,
                entry_price,
                symbol,
                self.config.commissions,
                self.config.leveraged_etfs,
            )
            total_cost = (shares * cash_per_unit) + commission

            if total_cost > portfolio.cash:
                self._logger.debug(
                    f"Still insufficient cash after adjustment: ${total_cost:.0f} > ${portfolio.cash:.0f}"
                )
                return False

            self._logger.info(f"Adjusted {symbol} shares to fit cash: ${total_cost:.0f}")

        # Round DOWN to exchange lot size. TSE Japan requires lot_size=100
        # (IB error 461); most other exchanges are lot_size=1 (no-op). Applied
        # AFTER all equity/cash/cap adjustments so a valid pre-round position
        # isn't reinflated by later logic.
        if not is_futures_sym and not is_forex_sym and not is_cfd_sym and not is_spot_crypto:
            _entry = get_registry().get(symbol)
            _lot = _entry.lot_size if _entry else 1
            if _lot > 1:
                _pre = shares
                shares = round_shares_to_lot(shares, _lot)
                if shares == 0:
                    self._logger.info(
                        "[%s] %s: SKIP — %.0f shares < lot_size %d (insufficient budget)",
                        portfolio.name,
                        symbol,
                        _pre,
                        _lot,
                    )
                    return False
                if shares < _pre:
                    self._logger.debug(
                        "Rounded %s to lot %d: %.0f → %.0f", symbol, _lot, _pre, shares
                    )

        # Reject positions too small to overcome fees
        position_value = shares * entry_price * multiplier
        min_val = self.config.positions.min_position_value
        if position_value < min_val:
            self._logger.debug(
                f"Position too small for {symbol}: ${position_value:.0f} < ${min_val:.0f}"
            )
            return False

        # Reject if expected target profit < Nx round-trip commission
        profit_fee_ratio = self.config.positions.min_profit_fee_ratio
        if profit_fee_ratio > 0:
            target = signal.get("target", 0)
            if target and entry_price > 0:
                expected_profit = shares * abs(target - entry_price) * multiplier
                roundtrip_commission = commission * 2
                if (
                    roundtrip_commission > 0
                    and expected_profit < profit_fee_ratio * roundtrip_commission
                ):
                    actual_ratio = (
                        expected_profit / roundtrip_commission if roundtrip_commission > 0 else 0
                    )
                    self._logger.info(
                        f"[{portfolio.name}] SKIP {symbol}: profit/fee ratio too low "
                        f"(${expected_profit:.2f} profit vs ${roundtrip_commission:.2f} fees = "
                        f"{actual_ratio:.1f}x, need {profit_fee_ratio:.1f}x)"
                    )
                    return False

        # Reject if risk at stop exceeds max % of equity
        max_risk_pct = self.config.positions.max_risk_at_stop_pct
        if max_risk_pct > 0:
            stop_loss = signal.get("stop_loss", 0)
            if stop_loss > 0 and entry_price > 0:
                risk_at_stop = abs(entry_price - stop_loss) * shares * multiplier
                equity = portfolio.get_equity()
                max_risk_dollars = equity * (max_risk_pct / 100)
                if risk_at_stop > max_risk_dollars:
                    self._logger.info(
                        f"[{portfolio.name}] SKIP {symbol}: risk at stop "
                        f"${risk_at_stop:.0f} exceeds {max_risk_pct}% of "
                        f"equity ${equity:.0f} (max ${max_risk_dollars:.0f})"
                    )
                    return False

        # Record signal price for TCA (before any live price update)
        signal_price = signal.get("signal_price", signal.get("entry_price", 0))

        # Determine contract month for futures
        contract_month = ""
        if is_futures_sym:
            from src.core.futures_roll import get_front_month

            _spec = get_contract_spec(symbol)
            if _spec:
                contract_month = get_front_month(
                    datetime.now(tz=UTC).date(),
                    roll_days=_spec.roll_days,
                    cycle=_spec.cycle or "monthly",
                    expiry_rule=_spec.expiry_rule or "last_friday",
                )
            else:
                contract_month = get_front_month(datetime.now(tz=UTC).date())

        # Create position
        position = Position(
            symbol=symbol,
            direction=direction,
            entry_price=entry_price,
            shares=shares,
            stop_loss=signal["stop_loss"],
            target=signal["target"],
            entry_time=datetime.now(tz=UTC),
            entry_commission=commission,
            atr=signal.get("atr", 0),
            current_price=entry_price,
            highest_price=entry_price,
            lowest_price=entry_price,
            signal_quality=signal.get("entry_quality", ""),
            signal_score=signal.get("score", 0),
            signal_price=signal_price,
            partial_exit_done=False,
            entry_volume_ratio=entry_volume_ratio,
            original_shares=shares,
            contract_month=contract_month,
            multiplier=multiplier,
            margin_cost=margin_cost_unit,
        )

        # Atomic entry with rollback
        original_cash = portfolio.cash
        original_commissions = portfolio.total_commissions
        position_added = False

        try:
            portfolio.positions[symbol] = position
            position_added = True
            portfolio.cash -= total_cost
            portfolio.total_commissions += commission
        except Exception as e:
            self._logger.error(f"Error creating position for {symbol}: {e}", exc_info=True)
            if position_added and symbol in portfolio.positions:
                del portfolio.positions[symbol]
            portfolio.cash = original_cash
            portfolio.total_commissions = original_commissions
            return False

        # Log entry
        stop_loss = signal["stop_loss"]
        target = signal["target"]
        risk = abs(entry_price - stop_loss) if stop_loss else 0
        reward = abs(target - entry_price) if target else 0
        rr_ratio = reward / risk if risk > 0 else 0

        self._logger.info(
            f"[{portfolio.name}] ENTER {direction.upper()} {symbol} "
            f"@ ${entry_price:.4f} x {shares} shares "
            f"(SL=${stop_loss:.4f}, TP=${target:.4f}, R:R={rr_ratio:.1f}, "
            f"Commission=${commission:.2f})"
        )

        self.state_manager.log_decision(
            "ENTRY",
            portfolio.name,
            symbol,
            f"{direction} @ ${entry_price:.4f}",
            {
                "price": entry_price,
                "shares": shares,
                "stop_loss": stop_loss,
                "target": target,
                "score": score,
                "quality": signal.get("entry_quality", ""),
                "commission": commission,
                "rr_ratio": rr_ratio,
            },
        )

        # Notification
        try:
            add_entry_notification(
                portfolio.name,
                symbol,
                entry_price,
                shares,
                direction,
                stop_loss,
                target,
                score,
                rr_ratio,
                signal.get("entry_quality", ""),
                multiplier=multiplier,
                margin_cost=margin_cost_unit,
            )
        except Exception as e:
            self._logger.debug(f"Entry notification error: {e}")

        return True
