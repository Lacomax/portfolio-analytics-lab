"""
Unified Cross-Symbol Timeline Simulation Engine.

Replicates ALL production features of paper_trader_v4.py:
  - Cross-symbol circuit breakers (daily loss, drawdown, heat)
  - Smart cooldown (3 losses > $3 within window = pause)
  - EOD close (market-hours-aware)
  - Position limits + correlation blocking (CORRELATED_PAIRS)
  - Per-market sizing (notional/margin/kelly/forex)
  - Per-market entry/exit params via MarketParams
  - Partial exits (A1)
  - Tiered trailing stops
  - Time-based exits

Architecture:
  1. Merge ALL symbols' bar events into one chronological timeline
  2. Walk timeline event-by-event
  3. For each event: check exits first, then check entries
  4. Uses production's pure functions directly (evaluate_exit, entry_filters,
     position_sizer, commission)

Usage:
    # Production backtest
    simulator = UnifiedSimulator()
    trades = simulator.simulate(symbol_data_list, sim_config, "HYBRID")

    # CPCV fold simulation
    trades = simulator.simulate(fold_data, fold_config, "HYBRID")
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import numpy as np

from backtests.market_params import MarketParams, SimConfig
from src.calendar.trading_calendar import (
    _is_exchange_holiday,
    get_market_for_symbol,
)
from src.core.asset_class import AssetClass
from src.core.commission import calculate_commission

# Lazy imports moved to module level (were inside function bodies)
from src.core.entry_filters import FOREX_MIN_SCORE_SCALE, check_position_limits
from src.core.exit_engine import check_smart_partial_exit, evaluate_exit
from src.core.position_sizer import calculate_cfd_size, calculate_forex_size
from src.core.symbol_registry import (
    CORRELATED_PAIRS,
    get_cfd_spec,
    get_contract_spec,
    is_leveraged_etf,
)
from src.core.trading_config import (
    PortfolioExitOverrides,
    TradingConfig,
)
from src.core.types import ExitDecision, PortfolioSnapshot, Position, Trade

# Constants matching production
INITIAL_CAPITAL = 10_000.0
MIN_POSITION_VALUE = 200.0


# =============================================================================
# Data Structures
# =============================================================================


@dataclass
class SymbolData:
    """Preprocessed OHLCV + signals for one symbol."""

    symbol: str
    interval: str  # "1h" or "4h"
    category: str  # "crypto", "us_stock", "european", "futures", etc.
    timestamps: list[datetime]  # Bar timestamps (timezone-aware or naive)
    closes: np.ndarray
    highs: np.ndarray
    lows: np.ndarray
    atr_values: np.ndarray
    volumes: np.ndarray
    fx_rate: float = 1.0  # Local currency → USD conversion
    # Sparse signal map: bar_index -> signal dict
    # Signal dict keys: score, entry_quality, direction, efficiency_ratio,
    #   risk_reward, vix_level, stop_atr_mult, portfolio_flags
    signals: dict[int, dict[str, Any]] = field(default_factory=dict)
    is_crypto: bool = False


@dataclass
class TimelineEvent:
    """One bar-close event in the merged timeline."""

    timestamp: datetime
    symbol_idx: int  # Index into symbol_data_list
    bar_index: int  # Index into SymbolData arrays


@dataclass
class SimPosition:
    """Open position in the simulation."""

    position: Position  # From src/core/types.py
    entry_bar: int
    entry_timestamp: datetime
    symbol_idx: int
    shares: float
    entry_commission: float
    margin_cost: float = 0.0  # Per-contract margin for futures/CFD
    multiplier: float = 1.0
    trailing_resets: int = 0  # Signal-aware: count of trailing stop resets (max 2)


@dataclass
class SimulationState:
    """Full cross-symbol portfolio state during simulation."""

    equity: float = INITIAL_CAPITAL
    cash: float = INITIAL_CAPITAL
    peak_equity: float = INITIAL_CAPITAL
    daily_pnl: dict[str, float] = field(default_factory=dict)
    weekly_pnl: float = 0.0
    open_positions: list[SimPosition] = field(default_factory=list)
    trades: list[Trade] = field(default_factory=list)

    # Cooldown tracking
    recent_losses: list[tuple[datetime, float]] = field(default_factory=list)
    cooling_until: datetime | None = None

    # Per-symbol reopen cooldown (matches production REOPEN_COOLDOWN_MINUTES)
    recently_closed: dict[str, datetime] = field(default_factory=dict)

    # Position counters
    num_positions: int = 0
    num_crypto: int = 0
    num_stocks: int = 0
    num_us_stocks: int = 0
    num_international: int = 0
    num_futures: int = 0
    num_forex: int = 0
    num_cfds: int = 0
    num_leveraged: int = 0
    sector_counts: dict[str, int] = field(default_factory=dict)
    open_symbols: set[str] = field(default_factory=set)

    def to_portfolio_snapshot(self, name: str = "") -> PortfolioSnapshot:
        """Convert to PortfolioSnapshot for entry filter functions."""
        return PortfolioSnapshot(
            name=name,
            equity=self.equity,
            cash=self.cash,
            num_positions=self.num_positions,
            num_crypto=self.num_crypto,
            num_stocks=self.num_stocks,
            num_us_stocks=self.num_us_stocks,
            num_international=self.num_international,
            num_leveraged=self.num_leveraged,
            num_futures=self.num_futures,
            num_forex=self.num_forex,
            num_cfds=self.num_cfds,
            open_symbols=list(self.open_symbols),
            peak_equity=self.peak_equity,
            daily_pnl=sum(self.daily_pnl.values()),
        )

    def _update_counters_for_open(
        self,
        symbol: str,
        leveraged_etfs: frozenset[str],  # noqa: ARG002 — kept for API parity
    ) -> None:
        """Increment position counters when opening a position."""
        self.num_positions += 1
        self.open_symbols.add(symbol)
        asset_class = AssetClass.for_symbol(symbol)

        if asset_class == AssetClass.CRYPTO:  # spot only
            self.num_crypto += 1
        elif asset_class in (AssetClass.FUTURES, AssetClass.CRYPTO_FUTURES):
            self.num_futures += 1
        elif asset_class == AssetClass.FOREX:
            self.num_forex += 1
        elif asset_class == AssetClass.CFD_INDEX:
            self.num_cfds += 1
        elif asset_class == AssetClass.LEVERAGED_ETF:
            self.num_leveraged += 1
        else:
            self.num_stocks += 1
            if asset_class == AssetClass.US_STOCK:
                self.num_us_stocks += 1
            elif asset_class == AssetClass.EUROPEAN_STOCK or _is_intl(symbol):
                self.num_international += 1

    def _update_counters_for_close(
        self,
        symbol: str,
        leveraged_etfs: frozenset[str],  # noqa: ARG002 — kept for API parity
    ) -> None:
        """Decrement position counters when closing a position."""
        self.num_positions = max(0, self.num_positions - 1)
        self.open_symbols.discard(symbol)
        asset_class = AssetClass.for_symbol(symbol)

        if asset_class == AssetClass.CRYPTO:
            self.num_crypto = max(0, self.num_crypto - 1)
        elif asset_class in (AssetClass.FUTURES, AssetClass.CRYPTO_FUTURES):
            self.num_futures = max(0, self.num_futures - 1)
        elif asset_class == AssetClass.FOREX:
            self.num_forex = max(0, self.num_forex - 1)
        elif asset_class == AssetClass.CFD_INDEX:
            self.num_cfds = max(0, self.num_cfds - 1)
        elif asset_class == AssetClass.LEVERAGED_ETF:
            self.num_leveraged = max(0, self.num_leveraged - 1)
        else:
            self.num_stocks = max(0, self.num_stocks - 1)
            if asset_class == AssetClass.US_STOCK:
                self.num_us_stocks = max(0, self.num_us_stocks - 1)
            elif asset_class == AssetClass.EUROPEAN_STOCK or _is_intl(symbol):
                self.num_international = max(0, self.num_international - 1)


def _is_intl(symbol: str) -> bool:
    """Check if symbol is international (non-US stock)."""
    return AssetClass.for_symbol(symbol).is_international


# =============================================================================
# Unified Simulator
# =============================================================================


class UnifiedSimulator:
    """Cross-symbol timeline simulation engine.

    Replicates production's paper_trader_v4.py scan cycle:
    1. For each bar-close event (sorted chronologically):
       a. Check exits for all open positions of that symbol
       b. Check entry if a signal exists at that bar
    2. Cross-symbol features (circuit breakers, cooldown, correlation)
       operate on shared portfolio state.
    """

    def simulate(
        self,
        symbol_data_list: list[SymbolData],
        sim_config: SimConfig,
        portfolio_name: str,
    ) -> list[Trade]:
        """Run cross-symbol timeline simulation.

        Args:
            symbol_data_list: Preprocessed OHLCV + signals per symbol.
            sim_config: Full simulation config with per-market params.
            portfolio_name: Portfolio to simulate (HYBRID, MAX, etc.).

        Returns:
            List of closed Trade objects.
        """
        timeline = self._build_timeline(symbol_data_list)
        return self._simulate_with_timeline(symbol_data_list, timeline, sim_config, portfolio_name)

    def simulate_batch(
        self,
        symbol_data_list: list[SymbolData],
        configs: list[SimConfig],
        portfolio_name: str,
        early_termination_threshold: float = -0.5,
    ) -> list[tuple[float, float, int]]:
        """Run N simulations reusing one timeline build.

        Builds the timeline once and runs each config against it.
        Returns lightweight metrics instead of full Trade lists to save memory.

        Args:
            symbol_data_list: Preprocessed OHLCV + signals per symbol.
            configs: List of SimConfig to evaluate.
            portfolio_name: Portfolio to simulate.
            early_termination_threshold: Not used here (applied at fold level
                in CPCV). Reserved for future per-combo pruning.

        Returns:
            List of (sharpe, net_pnl, trade_count) per config.
        """
        timeline = self._build_timeline(symbol_data_list)
        results: list[tuple[float, float, int]] = []
        for config in configs:
            trades = self._simulate_with_timeline(
                symbol_data_list, timeline, config, portfolio_name
            )
            results.append(self._compute_metrics(trades))
        return results

    @staticmethod
    def _compute_metrics(trades: list[Trade]) -> tuple[float, float, int]:
        """Compute (sharpe, net_pnl, trade_count) from a list of trades."""
        n = len(trades)
        if n < 2:
            return (0.0, 0.0, n)
        returns = [t.pnl_pct / 100 for t in trades if t.pnl_pct is not None]
        if len(returns) < 2:
            return (0.0, 0.0, n)
        arr = np.array(returns)
        mean_r = float(arr.mean())
        std_r = float(arr.std(ddof=1))
        sharpe = mean_r / std_r if std_r > 0 else 0.0
        net_pnl = sum(t.pnl for t in trades)
        return (sharpe, net_pnl, n)

    def _simulate_with_timeline(
        self,
        symbol_data_list: list[SymbolData],
        timeline: list[TimelineEvent],
        sim_config: SimConfig,
        portfolio_name: str,
    ) -> list[Trade]:
        """Core simulation loop using a pre-built timeline.

        Separated from simulate() so that simulate_batch() can reuse
        the same timeline across multiple configs.
        """
        # Initialize state
        state = SimulationState(
            equity=sim_config.initial_capital,
            cash=sim_config.initial_capital,
            peak_equity=sim_config.initial_capital,
        )

        # Build base TradingConfig for evaluate_exit()
        base_config = self._build_base_trading_config(sim_config, portfolio_name)

        # Pre-cache excluded symbols set for O(1) lookup
        excluded = base_config.excluded_symbols

        # Walk timeline event by event
        open_symbols = state.open_symbols  # Direct reference for speed
        # Track symbols entered at the same timestamp to prevent correlated
        # entries within a single scan cycle (Bug #13: intra-cycle correlation).
        # Production scans all symbols simultaneously, so BTC entry blocks ETH
        # in the same cycle. Without this, timeline processing lets both enter.
        cycle_entries: set[str] = set()
        prev_timestamp: datetime | None = None
        for event in timeline:
            # Reset cycle entries when timestamp changes (new scan cycle)
            if event.timestamp != prev_timestamp:
                cycle_entries = set()
                prev_timestamp = event.timestamp
            sym_idx = event.symbol_idx
            bar_idx = event.bar_index
            sym_data = symbol_data_list[sym_idx]
            symbol = sym_data.symbol

            # Fast skip: no open position for this symbol AND no actionable signal
            if symbol not in open_symbols:
                signal = sym_data.signals.get(bar_idx)
                if signal is None:
                    continue
                # Pre-filter: skip signals that can never pass entry pipeline
                # (shorts, low quality, excluded symbols)
                if (
                    signal.get("direction") == "short"
                    or signal.get("entry_quality") not in ("EXCELLENT", "GOOD")
                    or symbol in excluded
                ):
                    continue
            else:
                signal = sym_data.signals.get(bar_idx)

            current_price = float(sym_data.closes[bar_idx])
            if current_price <= 0 or np.isnan(current_price):
                continue

            market_params = sim_config.get_params(symbol)

            # Phase A: Check exits for ALL open positions of this symbol
            if symbol in open_symbols:
                self._process_exits(
                    event,
                    sym_data,
                    state,
                    market_params,
                    base_config,
                    portfolio_name,
                    sim_config,
                )

            # Phase B: Check entry if signal exists at this bar
            if signal is not None:
                self._process_entry(
                    event,
                    sym_data,
                    signal,
                    state,
                    market_params,
                    sim_config,
                    portfolio_name,
                    base_config,
                    cycle_entries,
                )

        # Close remaining positions at end of period
        self._close_all_remaining(state, symbol_data_list, sim_config, base_config)

        return state.trades

    # =========================================================================
    # Timeline Building
    # =========================================================================

    def _build_timeline(self, symbol_data_list: list[SymbolData]) -> list[TimelineEvent]:
        """Merge all symbols' bar events into chronological order."""
        events: list[TimelineEvent] = []
        for sym_idx, sym_data in enumerate(symbol_data_list):
            for bar_idx, ts in enumerate(sym_data.timestamps):
                events.append(
                    TimelineEvent(
                        timestamp=ts,
                        symbol_idx=sym_idx,
                        bar_index=bar_idx,
                    )
                )
        # Sort by timestamp, then by symbol index for deterministic order
        events.sort(key=lambda e: (e.timestamp, e.symbol_idx))
        return events

    # =========================================================================
    # Exit Processing
    # =========================================================================

    def _process_exits(
        self,
        event: TimelineEvent,
        sym_data: SymbolData,
        state: SimulationState,
        market_params: MarketParams,
        base_config: TradingConfig,
        portfolio_name: str,
        sim_config: SimConfig,
    ) -> None:
        """Check exits for all open positions of this symbol."""
        fx = sym_data.fx_rate if sym_data.fx_rate > 0 else 1.0
        current_price = float(sym_data.closes[event.bar_index]) * fx  # Convert to USD
        symbol = sym_data.symbol

        # Build config overlay with per-market exit params
        config_overlay = self._make_config_overlay(market_params, base_config, portfolio_name)

        bar_hours = 1.0 if sym_data.interval == "1h" else 4.0

        # Iterate over positions (copy list since we may remove)
        positions_to_check = [p for p in state.open_positions if p.position.symbol == symbol]
        for sim_pos in positions_to_check:
            # Check partial exit first (A1)
            if portfolio_name.lower() in ("smart", "max", "carver", "hybrid"):
                partial = check_smart_partial_exit(
                    sim_pos.position,
                    current_price,
                    config_overlay,
                    portfolio_name=portfolio_name,
                )
                if partial.should_exit and partial.is_partial and partial.partial_shares > 0:
                    self._execute_partial_exit(
                        sim_pos,
                        current_price,
                        partial.partial_shares,
                        state,
                        sym_data,
                        event,
                        sim_config,
                    )

            # Check full exit via production evaluate_exit()
            exit_decision = evaluate_exit(
                sim_pos.position,
                current_price,
                config_overlay,
                now=event.timestamp,
                current_bar=event.bar_index,
                portfolio_name=portfolio_name,
                bar_size_hours=bar_hours,
            )
            if exit_decision.should_exit:
                # Signal-aware trailing: check if signal still supports direction
                if (
                    exit_decision.exit_reason
                    and "TRAILING_STOP" in str(exit_decision.exit_reason)
                    and portfolio_name.lower() in base_config.signal_aware.v1.portfolios
                    and sim_pos.trailing_resets
                    < base_config.signal_aware.v1.max_resets_per_position
                ):
                    sig = self._get_nearest_signal(sym_data, event.bar_index)
                    if (
                        sig
                        and abs(sig.get("score", 0))
                        >= base_config.signal_aware.v1.min_score_for_reset
                    ):
                        sig_dir = sig.get("direction", "")
                        pos_dir = sim_pos.position.direction
                        if (pos_dir == "long" and sig_dir in ("STRONG_LONG", "LONG")) or (
                            pos_dir == "short" and sig_dir in ("STRONG_SHORT", "SHORT")
                        ):
                            # Reset trailing stop instead of exiting
                            sim_pos.trailing_resets += 1
                            atr_val = float(sym_data.atr_values[event.bar_index]) * fx
                            atr_mult = market_params.trail_atr_mult
                            if pos_dir == "long":
                                sim_pos.position.trailing_stop = current_price - atr_val * atr_mult
                            else:
                                sim_pos.position.trailing_stop = current_price + atr_val * atr_mult
                            continue

                self._close_position(
                    sim_pos,
                    exit_decision,
                    event,
                    state,
                    sym_data,
                    sim_config,
                )

    def _execute_partial_exit(
        self,
        sim_pos: SimPosition,
        current_price: float,
        partial_shares: float,
        state: SimulationState,
        sym_data: SymbolData,
        event: TimelineEvent,
        sim_config: SimConfig,
    ) -> None:
        """Execute a partial exit (A1: 50% at profit threshold)."""
        pos = sim_pos.position
        exit_comm = calculate_commission(
            partial_shares,
            current_price,
            pos.symbol,
        )

        # Calculate P&L for partial
        if pos.direction == "long":
            gross_pnl = (current_price - pos.entry_price) * partial_shares * sim_pos.multiplier
        else:
            gross_pnl = (pos.entry_price - current_price) * partial_shares * sim_pos.multiplier

        # Cash back: margin instruments return margin + PnL
        if sim_pos.margin_cost > 0:
            cash_back = sim_pos.margin_cost * partial_shares + gross_pnl - exit_comm
        else:
            # Standard instruments: return shares * exit_price - commission
            cash_back = partial_shares * current_price - exit_comm

        pnl_pct = pos.get_pnl_pct(current_price)

        # Prorate entry commission for the partial exit
        prorated_entry_comm = (
            sim_pos.entry_commission * partial_shares / sim_pos.shares
            if sim_pos.shares > 0
            else 0.0
        )

        # Record partial trade (include prorated entry commission in PnL)
        state.trades.append(
            Trade(
                symbol=pos.symbol,
                direction=pos.direction,
                entry_price=pos.entry_price,
                exit_price=current_price,
                shares=partial_shares,
                pnl=gross_pnl - prorated_entry_comm - exit_comm,
                pnl_pct=pnl_pct,
                exit_reason="PARTIAL_PROFIT",
                entry_time=sim_pos.entry_timestamp,
                exit_time=event.timestamp,
                entry_commission=prorated_entry_comm,
                exit_commission=exit_comm,
                is_partial=True,
                portfolio=sim_pos.position.portfolio,
                multiplier=sim_pos.multiplier,
                is_crypto=sym_data.is_crypto,
                region=sym_data.category,
            )
        )

        # Reduce remaining entry commission to avoid double-charging on full close
        sim_pos.entry_commission -= prorated_entry_comm

        # Update position
        sim_pos.shares -= partial_shares
        pos.shares -= partial_shares
        pos.partial_exit_done = True
        pos.at_breakeven = True  # Move stop to breakeven after partial
        state.cash += max(0, cash_back)

        # Update equity
        self._recalculate_equity(state, symbol_data_list=None)

    def _close_position(
        self,
        sim_pos: SimPosition,
        exit_decision: ExitDecision,
        event: TimelineEvent,
        state: SimulationState,
        sym_data: SymbolData,
        sim_config: SimConfig,
    ) -> None:
        """Close a position fully."""
        pos = sim_pos.position
        fx = sym_data.fx_rate if sym_data.fx_rate > 0 else 1.0
        # exit_decision.exit_price comes from evaluate_exit() which received USD prices,
        # so it's already in USD. Fallback to raw OHLCV close needs FX conversion.
        exit_price = exit_decision.exit_price or (float(sym_data.closes[event.bar_index]) * fx)
        exit_reason = exit_decision.exit_reason or "UNKNOWN"

        exit_comm = calculate_commission(
            sim_pos.shares,
            exit_price,
            pos.symbol,
        )

        # P&L
        if pos.direction == "long":
            gross_pnl = (exit_price - pos.entry_price) * sim_pos.shares * sim_pos.multiplier
        else:
            gross_pnl = (pos.entry_price - exit_price) * sim_pos.shares * sim_pos.multiplier

        net_pnl = gross_pnl - sim_pos.entry_commission - exit_comm
        pnl_pct = pos.get_pnl_pct(exit_price)

        # Cash back
        if sim_pos.margin_cost > 0:
            cash_back = sim_pos.margin_cost * sim_pos.shares + gross_pnl - exit_comm
        else:
            cash_back = sim_pos.shares * exit_price - exit_comm

        # Record trade
        state.trades.append(
            Trade(
                symbol=pos.symbol,
                direction=pos.direction,
                entry_price=pos.entry_price,
                exit_price=exit_price,
                shares=sim_pos.shares,
                pnl=net_pnl,
                pnl_pct=pnl_pct,
                exit_reason=exit_reason,
                entry_time=sim_pos.entry_timestamp,
                exit_time=event.timestamp,
                entry_commission=sim_pos.entry_commission,
                exit_commission=exit_comm,
                portfolio=pos.portfolio,
                multiplier=sim_pos.multiplier,
                is_crypto=sym_data.is_crypto,
                region=sym_data.category,
            )
        )

        # Update state
        state.cash += max(0, cash_back)
        state.open_positions.remove(sim_pos)
        state._update_counters_for_close(pos.symbol, sim_config.leveraged_etfs)

        # Record close time for per-symbol reopen cooldown
        state.recently_closed[pos.symbol] = event.timestamp

        # Track daily P&L
        day_key = event.timestamp.strftime("%Y-%m-%d")
        state.daily_pnl[day_key] = state.daily_pnl.get(day_key, 0.0) + net_pnl

        # Update equity
        self._recalculate_equity_after_trade(state, net_pnl)

        # Track losses for cooldown
        if net_pnl < -sim_config.cooldown_loss_min_usd:
            state.recent_losses.append((event.timestamp, net_pnl))

    # =========================================================================
    # Entry Processing
    # =========================================================================

    def _process_entry(
        self,
        event: TimelineEvent,
        sym_data: SymbolData,
        signal: dict[str, Any],
        state: SimulationState,
        market_params: MarketParams,
        sim_config: SimConfig,
        portfolio_name: str,
        base_config: TradingConfig,
        cycle_entries: set[str] | None = None,
    ) -> None:
        """Process a potential entry signal."""
        symbol = sym_data.symbol
        bar_idx = event.bar_index
        fx = sym_data.fx_rate if sym_data.fx_rate > 0 else 1.0
        entry_price = float(sym_data.closes[bar_idx]) * fx  # Convert to USD
        atr_val = (
            float(sym_data.atr_values[bar_idx]) * fx if bar_idx < len(sym_data.atr_values) else 0.0
        )

        if entry_price <= 0 or atr_val <= 0 or np.isnan(atr_val):
            return

        # Skip regime-blocked signals (VIX > panic)
        vix_level = signal.get("vix_level", 20.0)
        if vix_level > sim_config.vix_panic:
            return

        # Skip calendar-blocked (weekends for non-crypto)
        if signal.get("calendar_blocked", False):
            return

        # Skip exchange holidays (v3.136.0 PR #56 / Bug #208). Production
        # blocks entries on local-market holidays even when Yahoo OHLCV has
        # bars on those dates. Crypto trades 24/7 — exempt.
        if AssetClass.for_symbol(symbol) is not AssetClass.CRYPTO:
            market = get_market_for_symbol(symbol)
            if _is_exchange_holiday(market, event.timestamp):
                return

        # B1. Circuit breakers
        if not self._check_circuit_breakers(state, sim_config, event.timestamp, portfolio_name):
            return

        # B2. Cooldown
        if not self._check_cooldown(state, sim_config, event.timestamp):
            return

        # B2b. Excluded symbols (quantum, bad crypto, etc.)
        if symbol in base_config.excluded_symbols:
            return

        # B3. Already have position in this symbol
        if symbol in state.open_symbols:
            return

        # B3b. Per-symbol reopen cooldown (production: 30 min)
        if symbol in state.recently_closed:
            closed_time = state.recently_closed[symbol]
            if (
                event.timestamp - closed_time
            ).total_seconds() < sim_config.reopen_cooldown_minutes * 60:
                return

        # B4. Correlation check (CORRELATED_PAIRS + intra-cycle entries)
        correlated = CORRELATED_PAIRS.get(symbol, set())
        if correlated:
            # Check both existing positions AND symbols entered this cycle
            blocked_by = correlated & state.open_symbols
            if cycle_entries is not None:
                blocked_by |= correlated & cycle_entries
            if blocked_by:
                return

        # B5. Quality filter
        quality = signal.get("entry_quality", "")
        if quality not in ("EXCELLENT", "GOOD"):
            return

        # B6. Score filter (forex: scale min_score by 0.5x to match TECHNICAL_SCALE)
        score = abs(signal.get("score", 0))
        _is_fx = AssetClass.for_symbol(symbol) is AssetClass.FOREX
        effective_min_score = (
            int(market_params.min_score * FOREX_MIN_SCORE_SCALE)
            if _is_fx
            else market_params.min_score
        )
        if score < effective_min_score:
            return

        # B7. R:R filter (dynamic for HYBRID/MAX)
        rr = signal.get("risk_reward", 0)
        if rr <= 0:
            return
        if market_params.dynamic_rr:
            if vix_level > sim_config.vix_rr_high:
                min_rr = market_params.rr_high_vol
            elif vix_level < sim_config.vix_rr_low:
                min_rr = market_params.rr_low_vol
            else:
                min_rr = market_params.rr_normal_vol
        else:
            min_rr = market_params.min_rr
        if rr < min_rr:
            return

        # B8. Efficiency ratio filter
        er = signal.get("efficiency_ratio", 0.5)
        if er < market_params.min_er:
            return

        # B8b. A2: Momentum confirmation (SMART/MAX/HYBRID)
        # check_momentum() requires N consecutive bars in direction
        momentum_bars = market_params.momentum_bars
        if momentum_bars > 0 and bar_idx > momentum_bars:
            closes_slice = sym_data.closes[bar_idx - momentum_bars : bar_idx + 1]
            momentum_ok = all(
                closes_slice[i] > closes_slice[i - 1] for i in range(1, len(closes_slice))
            )
            if not momentum_ok:
                return

        # B8c. A3: Volume filter (SMART/MAX/HYBRID)
        # check_volume() requires current volume > Nx 21-bar average
        vol_mult = market_params.volume_multiplier
        vol_avg_bars = 21
        if vol_mult > 0 and bar_idx > vol_avg_bars:
            avg_vol = float(np.mean(sym_data.volumes[bar_idx - vol_avg_bars : bar_idx]))
            cur_vol = float(sym_data.volumes[bar_idx])
            if avg_vol > 0 and cur_vol / avg_vol < vol_mult:
                return

        # B9. Position limits (using PortfolioSnapshot)
        snapshot = state.to_portfolio_snapshot(portfolio_name)
        ok, _ = check_position_limits(symbol, snapshot, base_config)
        if not ok:
            return

        # B9b. Leveraged ETF limit (max 1 in production)
        if is_leveraged_etf(symbol, sim_config.leveraged_etfs) and state.num_leveraged >= 1:
            return

        # B10. Position sizing
        shares, margin_cost, multiplier = self._calculate_size(
            sym_data, signal, state, market_params, sim_config, entry_price, atr_val
        )
        if shares <= 0:
            return

        # B11. Commission and cash check
        entry_comm = calculate_commission(shares, entry_price, symbol)
        if margin_cost > 0:
            cost = margin_cost * shares + entry_comm
        else:
            cost = shares * entry_price + entry_comm

        if cost > state.cash:
            return

        # Min position value check (entry_price already USD-converted)
        position_value = shares * entry_price
        if position_value < MIN_POSITION_VALUE:
            return

        # Open position
        self._open_position(
            signal,
            event,
            sym_data,
            state,
            shares,
            margin_cost,
            multiplier,
            entry_comm,
            market_params,
            sim_config,
            portfolio_name,
            entry_price,
            atr_val,
        )

        # Track this entry for intra-cycle correlation blocking
        if cycle_entries is not None:
            cycle_entries.add(symbol)

    # =========================================================================
    # Circuit Breakers & Cooldown
    # =========================================================================

    def _check_circuit_breakers(
        self,
        state: SimulationState,
        sim_config: SimConfig,
        now: datetime,
        portfolio_name: str,
    ) -> bool:
        """Check all circuit breaker conditions.

        Per-portfolio daily-loss override + ``initial_capital``-anchored
        drawdown reference match production semantics (CLAUDE.md Golden
        Rule #13 / Bug #57 + v3.136.0 PR #54 / Bug #206).
        """
        # Daily loss check — per-portfolio override (HYBRID/CARVER/MAX = -5%,
        # else fall back to ``cb_daily_loss_pct``).
        day_key = now.strftime("%Y-%m-%d")
        daily = state.daily_pnl.get(day_key, 0.0)
        daily_pct = (daily / state.equity * 100) if state.equity > 0 else 0.0
        daily_limit = sim_config.cb_daily_loss_pct_overrides.get(
            portfolio_name.upper(), sim_config.cb_daily_loss_pct
        )
        if daily_pct <= daily_limit:
            return False

        # Drawdown check — anchored on ``initial_capital`` and realized
        # P&L (CLAUDE.md Golden Rule #13 / Bug #57). Production excludes
        # unrealized P&L because peak_equity ratchets during a winning
        # streak and never reports DD vs the original capital again.
        if sim_config.initial_capital > 0:
            realized_pnl = sum(t.pnl for t in state.trades)
            total_fees = sum(t.entry_commission + t.exit_commission for t in state.trades)
            realized_equity = sim_config.initial_capital + realized_pnl - total_fees
            dd_pct = (
                (realized_equity - sim_config.initial_capital) / sim_config.initial_capital * 100
            )
            if dd_pct <= sim_config.cb_max_drawdown_pct:
                return False

        # Heat check (total risk at stop as % of equity)
        total_risk = 0.0
        for sp in state.open_positions:
            pos = sp.position
            stop = pos.trailing_stop if pos.trailing_stop else pos.stop_loss
            if stop and stop > 0 and pos.entry_price > 0:
                if pos.direction == "long":
                    risk = (pos.entry_price - stop) * sp.shares * sp.multiplier
                else:
                    risk = (stop - pos.entry_price) * sp.shares * sp.multiplier
                total_risk += max(0, risk)
        heat_pct = (total_risk / state.equity * 100) if state.equity > 0 else 0.0
        if heat_pct >= sim_config.cb_max_heat_pct:
            return False

        return True

    def _check_cooldown(self, state: SimulationState, sim_config: SimConfig, now: datetime) -> bool:
        """Check smart cooldown (3 losses > $3 within window = pause)."""
        if state.cooling_until and now < state.cooling_until:
            return False

        # Clean old losses outside window
        window = timedelta(hours=sim_config.cooldown_window_hours)
        state.recent_losses = [(t, pnl) for t, pnl in state.recent_losses if now - t <= window]

        if len(state.recent_losses) >= sim_config.cooldown_loss_count:
            state.cooling_until = now + timedelta(minutes=sim_config.cooldown_pause_minutes)
            state.recent_losses.clear()
            return False

        return True

    # =========================================================================
    # Position Sizing
    # =========================================================================

    def _calculate_size(
        self,
        sym_data: SymbolData,
        signal: dict[str, Any],
        state: SimulationState,
        market_params: MarketParams,
        sim_config: SimConfig,
        entry_price: float,
        atr_val: float,
    ) -> tuple[float, float, float]:
        """Calculate position size (shares, margin_cost, multiplier).

        Returns:
            (shares, margin_cost_per_contract, multiplier)
        """
        symbol = sym_data.symbol
        equity = state.equity

        # VIX position sizing adjustment (matches production scanner.py:633)
        vix_level = signal.get("vix_level", 20.0)
        if vix_level >= sim_config.vix_panic:
            vix_mult = 0.0  # Panic: no entries (already blocked by B1 but safety)
        elif vix_level >= sim_config.vix_rr_high:
            vix_mult = 0.5  # Elevated VIX: half-size positions
        else:
            vix_mult = 1.0  # Normal

        max_value = equity * (market_params.position_size_pct / 100) * vix_mult
        if max_value <= 0:
            return (0.0, 0.0, 1.0)

        # entry_price is already USD-converted by caller
        usd_price = entry_price

        # Futures (non-crypto): margin-based sizing
        if AssetClass.for_symbol(symbol) == AssetClass.FUTURES:
            spec = get_contract_spec(symbol)
            if spec and spec.margin_per_contract > 0:
                contracts = int(max_value / spec.margin_per_contract)
                return (
                    float(max(0, contracts)),
                    spec.margin_per_contract,
                    spec.multiplier,
                )
            return (0.0, 0.0, 1.0)

        asset_class = AssetClass.for_symbol(symbol)
        # CFD: dual-cap sizing (margin + notional)
        if asset_class is AssetClass.CFD_INDEX:
            spec = get_cfd_spec(symbol)
            if spec:
                contracts = calculate_cfd_size(
                    equity,
                    usd_price,
                    market_params.position_size_pct,
                    spec.margin_pct,
                    100.0,
                )
                margin_per = usd_price * (spec.margin_pct / 100)
                return (float(contracts), margin_per, 1.0)
            return (0.0, 0.0, 1.0)

        # Forex: ATR-based sizing
        if asset_class is AssetClass.FOREX:
            units = calculate_forex_size(
                equity,
                entry_price,
                atr_val,
                risk_pct=1.0,
                pip_size=0.01 if "JPY" in symbol.upper() else 0.0001,
                min_lot=1000,
                symbol=symbol,
            )
            return (float(units), 0.0, 1.0)

        # Standard sizing (stocks, crypto, leveraged ETFs)
        shares = max_value / usd_price if usd_price > 0 else 0.0

        # Integer shares for non-crypto
        if not AssetClass.for_symbol(symbol).is_crypto_like:
            shares = float(int(shares))

        return (shares, 0.0, 1.0)

    # =========================================================================
    # Open / Close Helpers
    # =========================================================================

    def _open_position(
        self,
        signal: dict[str, Any],
        event: TimelineEvent,
        sym_data: SymbolData,
        state: SimulationState,
        shares: float,
        margin_cost: float,
        multiplier: float,
        entry_comm: float,
        market_params: MarketParams,
        sim_config: SimConfig,
        portfolio_name: str,
        entry_price: float,
        atr_val: float,
    ) -> None:
        """Open a new position."""
        direction = signal.get("direction", "long")

        # Stop distance: use override if set, otherwise signal's value
        stop_atr_mult = (
            market_params.stop_atr_override
            if market_params.stop_atr_override > 0
            else signal.get("stop_atr_mult", 2.0)
        )

        # Apply stop_atr_minimum floor (v3.56.0, matches production entry_pipeline.py)
        if market_params.stop_atr_minimum > 0 and stop_atr_mult < market_params.stop_atr_minimum:
            stop_atr_mult = market_params.stop_atr_minimum

        # Target R:R: use override if set, otherwise signal's value
        rr = (
            market_params.target_rr_override
            if market_params.target_rr_override > 0
            else signal.get("risk_reward", 2.0)
        )

        if direction == "long":
            stop_loss = entry_price - stop_atr_mult * atr_val
            target = entry_price + rr * stop_atr_mult * atr_val
        else:
            stop_loss = entry_price + stop_atr_mult * atr_val
            target = entry_price - rr * stop_atr_mult * atr_val

        pos = Position(
            symbol=sym_data.symbol,
            direction=direction,
            entry_price=entry_price,
            shares=shares,
            initial_shares=shares,
            stop_loss=stop_loss,
            trailing_stop=stop_loss,
            target=target,
            entry_time=event.timestamp,
            entry_bar=event.bar_index,
            entry_commission=entry_comm,
            atr=atr_val,
            signal_quality=signal.get("entry_quality", ""),
            signal_score=signal.get("score", 0.0),
            portfolio=portfolio_name,
            is_crypto=sym_data.is_crypto,
            region=sym_data.category,
            multiplier=multiplier,
            margin_cost=margin_cost,
        )

        sim_pos = SimPosition(
            position=pos,
            entry_bar=event.bar_index,
            entry_timestamp=event.timestamp,
            symbol_idx=event.symbol_idx,
            shares=shares,
            entry_commission=entry_comm,
            margin_cost=margin_cost,
            multiplier=multiplier,
        )

        state.open_positions.append(sim_pos)
        state._update_counters_for_open(sym_data.symbol, sim_config.leveraged_etfs)

        # Deduct cash
        if margin_cost > 0:
            state.cash -= margin_cost * shares + entry_comm
        else:
            state.cash -= shares * entry_price + entry_comm

    def _close_all_remaining(
        self,
        state: SimulationState,
        symbol_data_list: list[SymbolData],
        sim_config: SimConfig,
        base_config: TradingConfig,
    ) -> None:
        """Close all remaining positions at end of simulation period."""
        for sim_pos in list(state.open_positions):
            sym_data = symbol_data_list[sim_pos.symbol_idx]
            fx = sym_data.fx_rate if sym_data.fx_rate > 0 else 1.0
            last_price = float(sym_data.closes[-1]) * fx  # Convert to USD
            last_ts = sym_data.timestamps[-1]

            exit_decision = ExitDecision(
                should_exit=True,
                exit_reason="END_OF_PERIOD",
                exit_price=last_price,
            )
            fake_event = TimelineEvent(
                timestamp=last_ts,
                symbol_idx=sim_pos.symbol_idx,
                bar_index=len(sym_data.closes) - 1,
            )
            self._close_position(
                sim_pos,
                exit_decision,
                fake_event,
                state,
                sym_data,
                sim_config,
            )

    # =========================================================================
    # Equity Tracking
    # =========================================================================

    def _recalculate_equity_after_trade(self, state: SimulationState, net_pnl: float) -> None:
        """Update equity after a trade closes.

        Uses entry_price for open positions (cost basis) since we don't
        track live market prices for positions in other symbols.
        """
        state.equity = state.cash
        for sp in state.open_positions:
            if sp.margin_cost > 0:
                state.equity += sp.margin_cost * sp.shares
            else:
                state.equity += sp.shares * sp.position.entry_price

        # Update peak
        if state.equity > state.peak_equity:
            state.peak_equity = state.equity

    def _recalculate_equity(
        self,
        state: SimulationState,
        symbol_data_list: list[SymbolData] | None = None,
    ) -> None:
        """Recalculate equity from cash + open position values."""
        state.equity = state.cash
        for sp in state.open_positions:
            if sp.margin_cost > 0:
                state.equity += sp.margin_cost * sp.shares
            else:
                state.equity += sp.shares * sp.position.entry_price

        if state.equity > state.peak_equity:
            state.peak_equity = state.equity

    # =========================================================================
    # TradingConfig Overlay
    # =========================================================================

    def _build_base_trading_config(
        self, sim_config: SimConfig, portfolio_name: str
    ) -> TradingConfig:
        """Build base TradingConfig from production config.yaml."""
        try:
            return TradingConfig.from_config_yaml()
        except Exception:
            return TradingConfig()

    @staticmethod
    def _get_nearest_signal(sym_data: SymbolData, bar_index: int) -> dict[str, Any] | None:
        """Find the nearest precomputed signal at or before bar_index.

        Signals are sparse (every Nth bar). Walk backwards to find
        the most recent signal that covers this bar.
        """
        signals = sym_data.signals
        if not signals:
            return None
        # Direct hit
        if bar_index in signals:
            return signals[bar_index]
        # Walk backwards (max 10 bars — beyond that, signal is stale)
        for offset in range(1, 11):
            idx = bar_index - offset
            if idx in signals:
                return signals[idx]
        return None

    def _make_config_overlay(
        self,
        market_params: MarketParams,
        base_config: TradingConfig,
        portfolio_name: str,
    ) -> TradingConfig:
        """Create a TradingConfig with per-market exit params overlaid.

        The exit engine reads parameters from different config paths depending
        on both the portfolio AND the symbol type:
          - MAX portfolio: reads from config.max_portfolio.*
          - Non-MAX portfolios: reads from portfolio_exit_overrides, then fallback
          - Forex: reads from config.forex.trailing_atr_multiplier
          - CFD: reads from config.cfd.trailing_atr_multiplier
          - Leveraged: reads from config.exit.atr_trail_leveraged
          - Crypto time: reads from config.crypto.max_hold_hours
          - SMART time: reads from config.smart.max_hold_hours

        Since market_params is per-market (one symbol type), we set ALL paths
        to the same values. The exit engine reads only the one matching the
        current symbol type, so there's no conflict.
        """
        pf = portfolio_name.lower()
        # time_exit_hours=0 means DISABLED. Use a large sentinel so we don't fall
        # back to base_config values (which may re-enable time exits).
        time_hours = (
            int(market_params.time_exit_hours) if market_params.time_exit_hours > 0 else 99999
        )

        # 1. ExitConfig (global fallback for trailing, breakeven, tiered)
        new_exit = dataclasses.replace(
            base_config.exit,
            breakeven_pct=market_params.breakeven_pct,
            tier1_profit_pct=market_params.tiered_tier1_pct,
            atr_trail_stock=market_params.trail_atr_mult,
            atr_trail_crypto=market_params.trail_atr_mult,
            atr_trail_leveraged=market_params.trail_atr_mult,
        )

        # 2. MaxConfig (MAX portfolio reads trailing/breakeven/partial from here)
        new_max = dataclasses.replace(
            base_config.max_portfolio,
            trailing_crypto=market_params.trail_atr_mult,
            trailing_stock=market_params.trail_atr_mult,
            trailing_leveraged=market_params.trail_atr_mult,
            breakeven_crypto_pct=market_params.breakeven_pct,
            breakeven_stock_pct=market_params.breakeven_pct,
            partial_exit_crypto_pct=market_params.partial_exit_pct,
            partial_exit_stock_pct=market_params.partial_exit_pct,
            crypto_max_hold_hours=time_hours,
        )

        # 3. SmartConfig (non-MAX partial exit + SMART time exit)
        new_smart = dataclasses.replace(
            base_config.smart,
            partial_exit_pct=market_params.partial_exit_pct,
            max_hold_hours=time_hours,
        )

        # 4. CryptoConfig (crypto time exit for ALL portfolios)
        new_crypto = dataclasses.replace(
            base_config.crypto,
            max_hold_hours=time_hours,
        )

        # 5. ForexLimits (forex trailing)
        new_forex = dataclasses.replace(
            base_config.forex,
            trailing_atr_multiplier=market_params.trail_atr_mult,
        )

        # 6. CfdLimits (CFD trailing)
        new_cfd = dataclasses.replace(
            base_config.cfd,
            trailing_atr_multiplier=market_params.trail_atr_mult,
        )

        # 7. Portfolio exit overrides (non-MAX portfolios read these)
        new_overrides = dict(base_config.portfolio_exit_overrides)
        new_overrides[pf] = PortfolioExitOverrides(
            trailing_stock=market_params.trail_atr_mult,
            trailing_crypto=market_params.trail_atr_mult,
            breakeven_pct=market_params.breakeven_pct,
            tier1_profit_pct=market_params.tiered_tier1_pct,
            partial_exit_pct=market_params.partial_exit_pct,
        )

        return dataclasses.replace(
            base_config,
            exit=new_exit,
            max_portfolio=new_max,
            smart=new_smart,
            crypto=new_crypto,
            forex=new_forex,
            cfd=new_cfd,
            portfolio_exit_overrides=new_overrides,
        )
