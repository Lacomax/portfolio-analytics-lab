"""
State Manager - Persistence Layer for Paper Trading
===================================================

Handles all state save/load/backup operations:
  - _load_state / save_state / _save_state_internal
  - _load_positions / _load_trades / _load_recently_closed
  - _validate_portfolio_integrity
  - _save_signals / _log_decision / _rotate_decisions_file
  - _write_heartbeat / _cleanup_old_data

Uses file-locking for safe concurrent access (daemon + telegram).

Extracted from paper_trader_v4.py (Phase 5 of Task #14).

Created: 2026-02-07
"""

from __future__ import annotations

import json
import logging
import math
import os
import shutil
import time
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from src.core.types import Position, Trade
from src.paper_trading.constants import (
    CURRENT_SCHEMA_VERSION,
    FILE_LOCK_TIMEOUT,
)
from src.persistence.store import StateStore
from src.utils.file_io import append_jsonl, atomic_write_json

# StateStore namespace for portfolio state (Task #9 C1: shadow write).
# Legacy atomic_write_json to self.state_file remains primary; this adds a
# parallel write to data/state/portfolio/v4.json. Readers still use the
# legacy path — switchover happens in C2-C4 per
# docs/plans/2026-04-20-portfolio-statestore-migration.md.
_PORTFOLIO_STORE = StateStore()
_PORTFOLIO_NAMESPACE = "portfolio"
_PORTFOLIO_KEY = "v4"
_PORTFOLIO_SCHEMA_VERSION = 1

if TYPE_CHECKING:
    import threading
    from pathlib import Path

    from src.paper_trading.portfolio import Portfolio
    from src.persistence.trading_db import TradingDB
    from src.persistence.trading_db.dtos import PositionRow, SnapshotRow

# File locking for state file (REQUIRED for safe concurrent access)
try:
    import filelock

    FILE_LOCK_AVAILABLE = True
except ImportError:
    import types as _types

    filelock = _types.ModuleType("filelock")  # stub for type checker
    FILE_LOCK_AVAILABLE = False

logger = logging.getLogger(__name__)


class StateManager:
    """Manages persistence for PaperTraderV4 state.

    Handles save/load of portfolio state to JSON files, decision logging
    to JSONL, signal saving, heartbeat writing, and periodic cleanup.

    Heartbeats are written via ``src.utils.heartbeats.write_heartbeat`` —
    StateStore-backed, no filesystem path needed at this layer.

    Args:
        state_file: Path to main state JSON file.
        decisions_file: Path to decisions JSONL file.
        signals_file: Path to signals JSON file.
        logger_instance: Logger to use (defaults to module logger).
    """

    def __init__(
        self,
        state_file: Path,
        decisions_file: Path,
        signals_file: Path,
        logger_instance: logging.Logger | None = None,
        trading_db: TradingDB | None = None,
    ):
        self.state_file = state_file
        self.decisions_file = decisions_file
        self.signals_file = signals_file
        self._logger = logger_instance or logger
        self._last_rotation_check: float = 0.0
        self._db = trading_db

    # =========================================================================
    # PARSING HELPERS
    # =========================================================================

    @staticmethod
    def parse_datetime(value: Any) -> datetime | None:
        """Parse datetime from string or return None."""
        if value is None:
            return None
        if isinstance(value, datetime):
            return value
        try:
            return datetime.fromisoformat(str(value))
        except (ValueError, TypeError):
            return None

    @staticmethod
    def safe_float(value: Any, default: float = 0.0) -> float:
        """Safely convert value to float. Returns default for NaN (Bug Monkey C8)."""
        try:
            result = float(value) if value is not None else default
            return default if math.isnan(result) else result
        except (ValueError, TypeError):
            return default

    # =========================================================================
    # LOAD STATE
    # =========================================================================

    def load_state(
        self,
        portfolios: dict[str, Portfolio],
        initial_capital: float,
    ) -> dict[str, Any]:
        """Load state into portfolios, branching on V4-DB vs legacy JSON.

        When ``trading_db`` was supplied at construction, portfolio objects are
        populated from the SQLite DB (V4-DB path). Otherwise the legacy JSON
        file is read (unchanged behaviour for callers that pass no DB).

        Args:
            portfolios: Dict of portfolio_key -> Portfolio to populate.
            initial_capital: Default initial capital.

        Returns:
            Metadata dict with scan_count, current_regime, crypto_regime, current_vix.
        """
        if self._db is not None:
            return self._load_state_from_db(portfolios, initial_capital)
        return self._load_state_from_json(portfolios, initial_capital)

    def _load_state_from_db(
        self,
        portfolios: dict[str, Portfolio],
        initial_capital: float,
    ) -> dict[str, Any]:
        """Populate Portfolio objects from V4-DB, mirroring the JSON path's
        mutation-based contract.  Metadata fields (scan_count etc.) are
        defaulted to zeros/UNKNOWN — they live in the snapshots table and
        will be wired up in Task 6 (save_state atomic).
        """
        assert self._db is not None
        metadata: dict[str, Any] = {
            "scan_count": 0,
            "current_regime": "UNKNOWN",
            "crypto_regime": "UNKNOWN",
            "current_vix": 0.0,
        }

        try:
            cash_sums = self._db.cash_events.sum_by_portfolio()

            for portfolio in portfolios.values():
                name = portfolio.name  # e.g. "CONSERVATIVE"
                positions = self._db.positions.for_portfolio(name)
                latest = self._db.snapshots.latest(name)

                portfolio.cash = cash_sums.get(name, initial_capital)
                portfolio.initial_capital = initial_capital
                portfolio.peak_equity = (
                    latest.peak_equity if latest else cash_sums.get(name, initial_capital)
                )
                portfolio.total_commissions = latest.total_commissions if latest else 0.0
                portfolio.consecutive_losses = latest.consecutive_losses if latest else 0
                portfolio.cooling_until = (
                    self.parse_datetime(latest.cooling_until) if latest else None
                )

                # Reconstruct Position objects from PositionRow
                portfolio.positions = {}
                for row in positions:
                    try:
                        pos_dict = self._position_row_to_dict(row)
                        position = Position.from_dict(pos_dict)
                        # trailing_stop falls back to stop_loss if absent (mirrors JSON path)
                        position.trailing_stop = float(
                            pos_dict.get("trailing_stop") or position.stop_loss
                        )
                        position.at_breakeven = bool(pos_dict.get("at_breakeven", False))
                        portfolio.positions[row.symbol] = position
                    except (ValueError, TypeError, KeyError) as e:
                        self._logger.warning(
                            f"[{name}] Skipping position {row.symbol} from DB: {e}"
                        )

                # Populate trades for CARVER Kelly sizing continuity (Task 6).
                # TradeRow.pnl_gross → Trade.pnl (gross);
                # TradeRow.fees     → Trade.exit_commission (keeps net computable).
                portfolio.trades = []
                trade_rows = self._db.trades.get_closed(portfolio=name)
                for tr in trade_rows:
                    try:
                        entry_dt = datetime.fromisoformat(tr.entry_ts)
                        exit_dt = datetime.fromisoformat(tr.exit_ts)
                        if tr.entry_price <= 0 or tr.shares <= 0:
                            continue
                        pnl_pct = (
                            (tr.exit_price - tr.entry_price) / tr.entry_price * 100
                            if tr.direction == "long"
                            else (tr.entry_price - tr.exit_price) / tr.entry_price * 100
                        )
                        portfolio.trades.append(
                            Trade(
                                symbol=tr.symbol,
                                direction=tr.direction,
                                entry_price=tr.entry_price,
                                exit_price=tr.exit_price,
                                shares=tr.shares,
                                pnl=tr.pnl_gross,
                                pnl_pct=pnl_pct,
                                exit_reason=tr.exit_reason,
                                entry_time=entry_dt,
                                exit_time=exit_dt,
                                exit_commission=tr.fees,
                                mae=tr.mae or 0.0,
                                mfe=tr.mfe or 0.0,
                                signal_score=tr.signal_score or 0.0,
                                signal_quality=tr.signal_quality or "",
                                multiplier=tr.multiplier,
                                # Preserve IB execution metadata so the dashboard
                                # can filter for IB-side fills (CARVER + others
                                # configured with ``executor: both``). Without
                                # this, ``ib_trades`` derived from
                                # ``trades_history`` is always empty after a
                                # post-cutover restart and the IB equity curve
                                # renders flat at $10K (incident 2026-05-08).
                                ib_execution=tr.ib_execution,
                            )
                        )
                    except (ValueError, TypeError) as e:
                        self._logger.warning(f"[{name}] Skipping trade {tr.symbol} from DB: {e}")

                # JSON shadow fallback for trade history (Phase 2 migration bridge):
                # cutover_v4db.py --apply migrates positions + cash + snapshot but NOT
                # trades_history. Until per-trade DB writes land (future PR), the
                # legacy JSON shadow is the source of truth for closed-trade history.
                # Without this fallback, every restart loses all trade history (the
                # 2026-04-28 incident: 363 trades wiped after the third restart).
                if not portfolio.trades:
                    json_trades = self._read_trades_from_json_for_portfolio(name)
                    if json_trades:
                        portfolio.trades = json_trades
                        self._logger.info(
                            "[%s] DB.trades empty; loaded %d trades from JSON "
                            "shadow as fallback (cutover bridge)",
                            name,
                            len(json_trades),
                        )

                self._validate_portfolio_integrity(portfolio)

            self._logger.info("State loaded from V4-DB")

        except Exception as e:
            self._logger.error(f"Error loading state from V4-DB: {e}")
            self._logger.info("Starting with fresh state (DB read failed)")

        return metadata

    def _position_row_to_dict(self, p: PositionRow) -> dict[str, Any]:
        """Convert a PositionRow DTO to the dict shape expected by Position.from_dict.

        Coerces nullable numeric fields to safe defaults: ``Position.from_dict``
        bypasses dataclass defaults when keys are explicitly present, so passing
        a ``None`` here would set the field to ``None`` on the Position.  Any
        downstream comparison like ``pos.margin_cost > 0`` then crashes with
        ``TypeError: '>' not supported between instances of 'NoneType' and 'int'``.
        Surfaced post-cutover 2026-04-27 in ``_validate_portfolio_integrity``
        + ``Position.__post_init__`` paths.

        Coerce rules:
        - ``current_price``        -> entry_price (best estimate at load time)
        - ``highest_price``        -> entry_price (init seed used by exit_engine)
        - ``lowest_price``         -> entry_price (same)
        - ``signal_score``         -> 0.0 (neutral)
        - ``atr``                  -> 0.0 (no volatility info known)
        - ``mae`` / ``mfe``        -> 0.0 (no excursion observed yet)
        - ``margin_cost``          -> 0.0 (use notional sizing, not margin)
        - ``trailing_stop``        -> kept as None; caller falls back to stop_loss
          via the existing pattern at the load site (``trailing_stop or stop_loss``).
        """
        return {
            "symbol": p.symbol,
            "direction": p.direction,
            "entry_time": p.entry_time,
            "entry_price": p.entry_price,
            "current_price": p.current_price if p.current_price is not None else p.entry_price,
            "shares": p.shares,
            "original_shares": p.original_shares,
            "stop_loss": p.stop_loss,
            "trailing_stop": p.trailing_stop,  # caller coerces via `or stop_loss`
            "target": p.target,
            "entry_commission": p.entry_commission,
            "at_breakeven": p.at_breakeven,
            "signal_quality": p.signal_quality,
            "signal_score": p.signal_score if p.signal_score is not None else 0.0,
            "atr": p.atr if p.atr is not None else 0.0,
            "highest_price": p.highest_price if p.highest_price is not None else p.entry_price,
            "lowest_price": p.lowest_price if p.lowest_price is not None else p.entry_price,
            "partial_exit_done": p.partial_exit_done,
            "mae": p.mae if p.mae is not None else 0.0,
            "mfe": p.mfe if p.mfe is not None else 0.0,
            "trailing_resets": p.trailing_resets,
            "multiplier": p.multiplier,
            "contract_month": p.contract_month,
            "margin_cost": p.margin_cost if p.margin_cost is not None else 0.0,
            "ib_execution": p.ib_execution,
            "updated_at": p.updated_at,
        }

    def _read_trades_from_json_for_portfolio(self, portfolio_name: str) -> list[Trade]:
        """Read ``trades_history`` for a portfolio from the legacy JSON state file.

        Used by ``_load_state_from_db`` as a fallback when the DB has zero
        rows in the ``trades`` table for a portfolio (e.g., post-cutover where
        ``cutover_v4db.py --apply`` migrated positions but not trades).

        Returns an empty list if the file is missing, malformed, or the
        portfolio key is absent. Per-trade parse errors are logged and the
        trade is skipped — partial recovery is preferred over total loss.
        """
        if not self.state_file.exists():
            return []
        try:
            with self.state_file.open(encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            self._logger.warning(
                "[%s] Could not read JSON shadow for trade fallback: %s",
                portfolio_name,
                e,
            )
            return []

        # Portfolio keys in the JSON shadow are lowercase
        # (see Task 12 hotfix and ``_extract_portfolios``).
        portfolios_dict = data.get("portfolios", data)
        if not isinstance(portfolios_dict, dict):
            return []
        p_data = portfolios_dict.get(portfolio_name.lower(), {})
        if not isinstance(p_data, dict):
            return []

        trade_dicts = p_data.get("trades_history", [])
        if not isinstance(trade_dicts, list):
            return []

        trades: list[Trade] = []
        for td in trade_dicts:
            if not isinstance(td, dict):
                continue
            try:
                trades.append(Trade.from_dict(td))
            except (ValueError, TypeError, KeyError) as e:
                self._logger.warning(
                    "[%s] Skipping JSON trade during fallback: %s",
                    portfolio_name,
                    e,
                )
        return trades

    def _load_state_from_json(
        self,
        portfolios: dict[str, Portfolio],
        initial_capital: float,
    ) -> dict[str, Any]:
        """Load state from JSON file into portfolios (legacy path, unchanged).

        Args:
            portfolios: Dict of portfolio_key -> Portfolio to populate.
            initial_capital: Default initial capital.

        Returns:
            Metadata dict with scan_count, current_regime, crypto_regime, current_vix.
        """
        metadata = {
            "scan_count": 0,
            "current_regime": "UNKNOWN",
            "crypto_regime": "UNKNOWN",
            "current_vix": 0.0,
        }

        if not self.state_file.exists():
            self._logger.info("No existing state file, starting fresh")
            return metadata

        try:
            # Use FileLock for read consistency (matches save_state's lock)
            from contextlib import nullcontext

            lock = (
                filelock.FileLock(str(self.state_file) + ".lock", timeout=FILE_LOCK_TIMEOUT)
                if FILE_LOCK_AVAILABLE
                else nullcontext()
            )

            with lock, self.state_file.open(encoding="utf-8") as f:
                state = json.load(f)

            # P3-6: Check schema version and migrate if needed
            schema_version = state.get("schema_version", 1)
            if schema_version < CURRENT_SCHEMA_VERSION:
                self._logger.warning(
                    f"Loading old state format v{schema_version}, "
                    f"current is v{CURRENT_SCHEMA_VERSION}. "
                    "Applying migrations."
                )
                state = self._migrate_state(state, schema_version)

            # Load each portfolio
            for key, portfolio in portfolios.items():
                pdata = state.get("portfolios", {}).get(key, {})
                if not pdata:
                    continue

                portfolio.cash = self.safe_float(pdata.get("cash"), initial_capital)
                portfolio.initial_capital = self.safe_float(
                    pdata.get("initial_capital"), initial_capital
                )
                portfolio.peak_equity = self.safe_float(pdata.get("peak_equity"), initial_capital)
                portfolio.total_commissions = self.safe_float(pdata.get("total_commissions"))
                portfolio.consecutive_losses = int(pdata.get("consecutive_losses", 0))
                portfolio.cooling_until = self.parse_datetime(pdata.get("cooling_until"))
                # Restore time-windowed loss timestamps
                portfolio.loss_times = [
                    dt
                    for ts in pdata.get("loss_times", [])
                    if (dt := self.parse_datetime(ts)) is not None
                ]
                portfolio.day_start_equity = self.safe_float(
                    pdata.get("day_start_equity"), initial_capital
                )
                # Default to empty sentinel so a missing key always triggers a
                # reset on the first scan (Portfolio.__init__ does the same).
                portfolio.day_start_date = pdata.get("day_start_date", "")

                # Load positions using core Position type
                self._load_positions(portfolio, pdata.get("position_details", []))

                # Load trades using core Trade type
                self._load_trades(portfolio, pdata.get("trades_history", []))

                # Load recently closed
                self._load_recently_closed(portfolio, pdata.get("recently_closed", {}))

            # P1-7 FIX (2026-01-31): Validate portfolio integrity after loading
            for portfolio in portfolios.values():
                self._validate_portfolio_integrity(portfolio)

            # Load metadata
            meta = state.get("metadata", {})
            metadata["scan_count"] = meta.get("scan_count", 0)
            metadata["current_regime"] = meta.get("current_regime", "SIDEWAYS")
            metadata["crypto_regime"] = meta.get("crypto_regime", "UNKNOWN")
            metadata["current_vix"] = self.safe_float(meta.get("current_vix"))

            self._logger.info(f"State loaded from {self.state_file}")

        except Exception as e:
            self._logger.error(f"Error loading state: {e}")
            self._logger.info("Starting with fresh state")

        return metadata

    def _migrate_state(self, state: dict[str, Any], from_version: int) -> dict[str, Any]:
        """Apply state schema migrations from from_version to CURRENT_SCHEMA_VERSION.

        Each migration function transforms the state dict in place.
        Add new migrations as schema evolves.
        """
        if from_version < 2:
            # v1 → v2: Added 'max' portfolio key, metadata fields
            portfolios = state.get("portfolios", {})
            if "max" not in portfolios:
                self._logger.info("Migration v1→v2: Adding 'max' portfolio stub")
                # Don't create full portfolio, just ensure key exists
            state["schema_version"] = 2

        # Future migrations go here:
        # if from_version < 3:
        #     ...
        #     state["schema_version"] = 3

        self._logger.info(f"State migrated from v{from_version} to v{CURRENT_SCHEMA_VERSION}")
        return state

    def _load_positions(self, portfolio: Portfolio, positions_data: list[Any]) -> None:
        """Load positions from list into portfolio using core Position type.

        Matches v3 JSON schema: position_details is a list of dicts.
        """
        if not isinstance(positions_data, list):
            self._logger.warning(f"Invalid positions data for {portfolio.name}: not a list")
            return

        for pdata in positions_data:
            try:
                if not isinstance(pdata, dict):
                    self._logger.warning("Skipping invalid position: not a dict")
                    continue

                # Validate required fields
                required = [
                    "symbol",
                    "direction",
                    "entry_price",
                    "shares",
                    "entry_time",
                ]
                missing = [k for k in required if k not in pdata]
                if missing:
                    self._logger.warning(f"Skipping position missing fields: {missing}")
                    continue

                # Validate values
                if float(pdata["entry_price"]) <= 0 or float(pdata["shares"]) <= 0:
                    self._logger.warning(
                        f"Skipping position with invalid price/shares: {pdata['symbol']}"
                    )
                    continue

                if pdata["direction"] not in ["long", "short"]:
                    self._logger.warning(
                        f"Skipping position with invalid direction: {pdata['direction']}"
                    )
                    continue

                entry_time = self.parse_datetime(pdata["entry_time"])
                if entry_time is None:
                    self._logger.warning(
                        f"Skipping position with invalid entry_time: {pdata['symbol']}"
                    )
                    continue

                symbol = str(pdata["symbol"])
                position = Position.from_dict(pdata)
                # trailing_stop defaults to stop_loss if absent/null
                position.trailing_stop = float(pdata.get("trailing_stop") or position.stop_loss)
                position.at_breakeven = bool(pdata.get("at_breakeven", False))
                portfolio.positions[symbol] = position

            except (ValueError, TypeError, KeyError) as e:
                self._logger.warning(f"Error loading position: {e}")

    def _load_trades(self, portfolio: Portfolio, trades_data: list[Any]) -> None:
        """Load trades from list into portfolio using core Trade type.

        Matches v3 JSON schema: trades_history is a list of dicts.
        """
        if not isinstance(trades_data, list):
            return

        for tdata in trades_data:
            try:
                if not isinstance(tdata, dict):
                    continue

                trade = Trade.from_dict(tdata)
                # Validate required datetimes
                if trade.entry_time is None or trade.exit_time is None:
                    self._logger.warning(
                        f"Skipping trade with invalid datetime: {tdata.get('symbol', 'unknown')}"
                    )
                    continue
                portfolio.trades.append(trade)
            except (ValueError, TypeError, KeyError) as e:
                self._logger.warning(f"Error loading trade: {e}")

    def _load_recently_closed(
        self, portfolio: Portfolio, recently_closed_data: dict[str, Any]
    ) -> None:
        """Load recently closed symbols."""
        for symbol, dt_str in recently_closed_data.items():
            dt = self.parse_datetime(dt_str)
            if dt:
                portfolio.recently_closed[symbol] = dt

    def _validate_portfolio_integrity(self, portfolio: Portfolio) -> None:
        """P1-7 FIX (2026-01-31): Validate portfolio state integrity after loading.

        Checks:
        1. Cash must be non-negative (negative cash indicates corruption)
        2. Equity = cash + sum(position values) must be consistent
        3. Peak equity should be >= current equity
        """
        # Check 1: Cash must be non-negative (bug #194 structural fix — v3.135.0)
        if portfolio.cash < 0:
            clipped_amount = abs(portfolio.cash)
            n_open = len(portfolio.positions)
            sum_entry_cost = sum(
                (
                    pos.margin_cost * pos.shares
                    if pos.margin_cost > 0
                    else pos.shares * pos.entry_price * pos.multiplier
                )
                + pos.entry_commission
                for pos in portfolio.positions.values()
            )
            realized = sum(getattr(t, "pnl", 0.0) for t in portfolio.trades)
            total_fees = portfolio.total_commissions
            peak_eq = portfolio.peak_equity
            last_trades = [
                f"{t.symbol}({t.pnl:+.2f}/{t.exit_reason[:12]})" for t in portfolio.trades[-5:]
            ]
            self._logger.error(
                "[%s] NEGATIVE CASH DETECTED (bug #194) — cash=$%.2f "
                "(DRIFT $%.2f). "
                "Open positions: %d (entry cost locked: $%.2f). "
                "Realized: $%+.2f (fees $%.2f). Peak equity: $%.2f. "
                "Last 5 trades: %s. "
                "INVESTIGATE: this is a paper-trading accounting bug, not a real loss. "
                "See docs/BUG_PREVENTION.md #194 for reproduction checklist.",
                portfolio.name,
                portfolio.cash,
                clipped_amount,
                n_open,
                sum_entry_cost,
                realized,
                total_fees,
                peak_eq,
                last_trades,
            )
            raise ValueError(
                f"{portfolio.name}: negative cash {portfolio.cash:.2f}. "
                "Refusing silent clip (bug #194 structural fix). "
                "Inspect decisions log + cash_events table to find the drift."
            )

        # Check 2: Validate equity consistency
        # Must use IDENTICAL formula as Portfolio.get_equity() to avoid false warnings
        position_value = 0.0
        for pos in portfolio.positions.values():
            if pos.margin_cost > 0:
                # Margin instrument (futures/CFDs): locked margin + P&L
                d_sign = 1 if pos.direction == "long" else -1
                pnl = pos.shares * (pos.current_price - pos.entry_price) * pos.multiplier * d_sign
                position_value += pos.margin_cost * pos.shares + pnl
            elif pos.direction == "long":
                position_value += pos.shares * pos.current_price * pos.multiplier
            else:
                # Short: value = shares * (2*entry - current) * multiplier
                position_value += (
                    pos.shares * (2 * pos.entry_price - pos.current_price) * pos.multiplier
                )

        calculated_equity = portfolio.cash + position_value
        reported_equity = portfolio.get_equity()

        tolerance = 0.01 * portfolio.initial_capital
        equity_diff = abs(calculated_equity - reported_equity)

        if equity_diff > tolerance:
            self._logger.warning(
                f"[{portfolio.name}] INTEGRITY WARNING: Equity mismatch. "
                f"Calculated: ${calculated_equity:.2f}, "
                f"Reported: ${reported_equity:.2f}, "
                f"Diff: ${equity_diff:.2f}"
            )

        # Check 3: Peak equity should be >= current equity
        if portfolio.peak_equity < reported_equity:
            self._logger.info(
                f"[{portfolio.name}] Updating peak_equity from "
                f"${portfolio.peak_equity:.2f} to ${reported_equity:.2f}"
            )
            portfolio.peak_equity = reported_equity

    # =========================================================================
    # SAVE STATE
    # =========================================================================

    def save_state(
        self,
        portfolios: dict[str, Portfolio],
        scan_count: int = 0,
        current_regime: str = "UNKNOWN",
        crypto_regime: str = "UNKNOWN",
        current_vix: float = 0.0,
        last_scan_time: datetime | None = None,
        max_retries: int = 3,
        ib_executor: Any = None,
    ) -> bool:
        """Save state with retry logic for I/O failures.

        When a ``trading_db`` was supplied at construction the DB branch
        writes an atomic snapshot+positions record via ``db.transaction()``
        first.  The JSON path always runs afterward (shadow / rollback safety).

        NaN or non-finite equity in any portfolio raises ``ValueError``
        immediately, before any I/O attempt.

        Args:
            portfolios: All portfolio objects.
            scan_count: Current scan count.
            current_regime: Current market regime string.
            crypto_regime: Current crypto regime string.
            current_vix: Current VIX level.
            last_scan_time: Last scan timestamp.
            max_retries: Maximum number of retry attempts (default: 3).

        Returns:
            True if state was saved successfully, False otherwise.
        """
        # DB branch: atomic snapshot + positions write. Raises ValueError on
        # non-finite equity before touching the JSON path.
        if self._db is not None:
            self._save_state_to_db(portfolios)
            # IB snapshot — best-effort, isolated from the paper transaction
            # so an ib_executor hiccup never breaks paper state persistence.
            if ib_executor is not None:
                try:
                    self._save_ib_snapshot(ib_executor)
                except Exception as exc:
                    self._logger.debug("IB snapshot write skipped: %s", exc, exc_info=True)

        for attempt in range(max_retries):
            try:
                self._save_state_internal(
                    portfolios=portfolios,
                    scan_count=scan_count,
                    current_regime=current_regime,
                    crypto_regime=crypto_regime,
                    current_vix=current_vix,
                    last_scan_time=last_scan_time,
                )
                return True
            except (OSError, PermissionError) as e:
                if attempt < max_retries - 1:
                    wait_time = 2**attempt  # 1, 2, 4 seconds
                    self._logger.warning(
                        f"State save failed (attempt {attempt + 1}/{max_retries}), "
                        f"retrying in {wait_time}s: {e}"
                    )
                    time.sleep(wait_time)
                else:
                    self._logger.error(f"State save failed after {max_retries} attempts: {e}")
                    return False
            except Exception as e:
                # Handle filelock.Timeout specifically if available
                if FILE_LOCK_AVAILABLE and isinstance(e, filelock.Timeout):
                    if attempt < max_retries - 1:
                        wait_time = 2**attempt
                        self._logger.warning(
                            f"File lock timeout (attempt {attempt + 1}/{max_retries}), "
                            f"retrying in {wait_time}s"
                        )
                        time.sleep(wait_time)
                    else:
                        self._logger.error(
                            f"Could not acquire file lock after {max_retries} attempts"
                        )
                        return False
                else:
                    self._logger.error(f"Unexpected error saving state: {type(e).__name__}: {e}")
                    return False
        return False

    def _save_state_internal(
        self,
        portfolios: dict[str, Portfolio],
        scan_count: int,
        current_regime: str,
        crypto_regime: str,
        current_vix: float,
        last_scan_time: datetime | None,
    ) -> None:
        """Save current state to JSON file with backup and rotation (internal implementation)."""
        state = {
            "schema_version": CURRENT_SCHEMA_VERSION,
            "version": "v4",
            "timestamp": datetime.now(tz=UTC).isoformat(),
            "portfolios": {key: portfolio.to_dict() for key, portfolio in portfolios.items()},
            "metadata": {
                "scan_count": scan_count,
                "current_regime": current_regime,
                "crypto_regime": crypto_regime,
                "current_vix": current_vix,
                "last_scan_time": last_scan_time.isoformat() if last_scan_time else None,
            },
        }

        # Use file lock if available
        from contextlib import nullcontext

        lock = (
            filelock.FileLock(str(self.state_file) + ".lock", timeout=FILE_LOCK_TIMEOUT)
            if FILE_LOCK_AVAILABLE
            else nullcontext()
        )

        with lock:
            if self.state_file.exists():
                # Daily snapshot: one backup per day, kept for 30 days
                # (Bug #188: rapid rotation lost data before recovery was possible)
                today = datetime.now(tz=UTC).strftime("%Y%m%d")
                daily_backup = self.state_file.parent / f"paper_trading_v4.{today}.daily"
                if not daily_backup.exists():
                    shutil.copy2(self.state_file, daily_backup)
                    # Clean daily backups older than 30 days
                    dailies = sorted(self.state_file.parent.glob("paper_trading_v4.*.daily"))
                    for old_daily in dailies[:-30]:
                        try:
                            old_daily.unlink()
                        except OSError:
                            pass

                # Rapid backup: last 5 saves for crash recovery
                timestamp = datetime.now(tz=UTC).strftime("%Y%m%d_%H%M%S")
                backup_file = self.state_file.parent / f"paper_trading_v4.{timestamp}.backup"
                shutil.copy2(self.state_file, backup_file)

                backups = sorted(self.state_file.parent.glob("paper_trading_v4.*.backup"))
                for old_backup in backups[:-5]:
                    try:
                        old_backup.unlink()
                    except OSError:
                        pass

            atomic_write_json(str(self.state_file), state)

        # Task #9 C1: parallel shadow write to StateStore. Legacy file
        # above remains primary until readers migrate in C2-C4. Failures
        # here are logged but must NEVER break the save — the legacy file
        # already holds authoritative state.
        try:
            _PORTFOLIO_STORE.write(
                _PORTFOLIO_NAMESPACE,
                _PORTFOLIO_KEY,
                state,
                schema_version=_PORTFOLIO_SCHEMA_VERSION,
            )
        except Exception as e:
            self._logger.warning("StateStore shadow write failed (legacy save succeeded): %s", e)

    # =========================================================================
    # DB SAVE HELPERS
    # =========================================================================

    def _save_state_to_db(self, portfolios: dict[str, Portfolio]) -> None:
        """Write snapshot + position diffs + cash reconcile per portfolio atomically.

        Maintains the three V4-DB invariants checked by ``ReconcileService``:

        1. ``cash``: ``SUM(cash_events) == latest_snapshot.cash``.
           Each save computes ``delta = portfolio.cash - SUM(cash_events_so_far)``
           and writes a single ``RECONCILE`` cash_event when ``|delta| > 0.01``.

        2. ``position``: per (portfolio, symbol),
           ``SUM(position_events.delta_shares) == positions.shares``.
           Each save diffs DB positions vs current portfolio.positions:
           - new symbol -> ``ENTRY`` event (delta=+shares, signed by direction)
           - removed symbol -> ``EXIT`` event (delta=-prev_shares, signed)
             then ``positions.delete()`` removes the closed row.

        3. ``trade_linkage``: every closed trade has a linked cash_event.
           Trade row writes are deferred to a future PR; for now the
           RECONCILE cash_event covers the realized-P&L delta from closed
           trades implicitly.

        Raises ``ValueError`` if any portfolio has a non-finite equity or cash
        value — this must propagate out to callers so they know the save was
        rejected; the retry loop in ``save_state`` intentionally does NOT
        catch it.
        """
        assert self._db is not None
        now_iso = datetime.now(UTC).isoformat()

        # Validate before touching the DB — reject the whole batch on any NaN.
        for p in portfolios.values():
            equity = p.get_equity()
            if not math.isfinite(equity) or not math.isfinite(p.cash):
                raise ValueError(
                    f"{p.name}: non-finite equity ({equity}) or cash ({p.cash}); refusing DB save"
                )

        # Read cash sums BEFORE the transaction; the reconcile delta we will
        # write inside the transaction is portfolio.cash - this baseline.
        cash_sums_before = self._db.cash_events.sum_by_portfolio()

        # Read DB positions BEFORE the transaction for diff against current state.
        # (positions repo doesn't expose a per-portfolio query inside a txn proxy,
        # and we need this BEFORE we mutate so we can detect closures vs additions.)
        db_positions_by_portfolio = {
            p.name: self._db.positions.for_portfolio(p.name) for p in portfolios.values()
        }

        with self._db.transaction() as txn:
            for p in portfolios.values():
                # 1. Snapshot row
                txn.snapshots.insert(self._portfolio_to_snapshot_row(p.name, p, now_iso))

                # 2. Compute symbol-level diff (DB vs current portfolio)
                db_positions = db_positions_by_portfolio[p.name]
                db_by_sym = {row.symbol: row for row in db_positions}
                current_symbols = set(p.positions.keys())
                db_symbols = set(db_by_sym.keys())

                # 3. FULL_EXIT events for closed positions + delete the rows.
                #
                # ``positions.shares`` is stored as a POSITIVE absolute value
                # (direction is a separate column).  ``check_position_invariant``
                # compares ``SUM(events.delta_shares)`` to ``SUM(positions.shares)``
                # raw, so events MUST use the same sign convention: positive
                # for entries, negative for exits, regardless of long/short.
                for sym in db_symbols - current_symbols:
                    row = db_by_sym[sym]
                    exit_price = (
                        row.current_price if row.current_price is not None else row.entry_price
                    )
                    txn.position_events.record(
                        portfolio=p.name,
                        symbol=sym,
                        event_type="FULL_EXIT",
                        delta_shares=-row.shares,
                        price=exit_price,
                    )
                    txn.positions.delete(p.name, sym, row.entry_time)

                # 4. ENTRY events for new positions (not yet in DB).
                for sym in current_symbols - db_symbols:
                    pos = p.positions[sym]
                    txn.position_events.record(
                        portfolio=p.name,
                        symbol=sym,
                        event_type="ENTRY",
                        delta_shares=pos.shares,
                        price=pos.entry_price,
                    )

                # 4b. PARTIAL_EXIT / pyramiding events for share-count changes
                # within an existing position.  Bug #7 (2026-04-28): without
                # this, a partial exit reduced shares silently and the
                # eventual FULL_EXIT only zero'd the *remaining* shares,
                # leaving SUM(events) > 0 and breaking position_invariant.
                # Example: ENTRY +433, partial to 217 (silent), FULL_EXIT
                # -217 -> net +216 -> daemon crashed at startup reconcile.
                for sym in current_symbols & db_symbols:
                    pos = p.positions[sym]
                    db_row = db_by_sym[sym]
                    if abs(pos.shares - db_row.shares) < 0.0001:
                        continue  # no share-count change
                    delta = pos.shares - db_row.shares
                    if delta < 0:
                        # Partial exit: shares decreased
                        txn.position_events.record(
                            portfolio=p.name,
                            symbol=sym,
                            event_type="PARTIAL_EXIT",
                            delta_shares=delta,
                            price=pos.current_price or pos.entry_price,
                        )
                    else:
                        # Pyramiding: additional shares (treat as ENTRY event)
                        txn.position_events.record(
                            portfolio=p.name,
                            symbol=sym,
                            event_type="ENTRY",
                            delta_shares=delta,
                            price=pos.entry_price,
                        )

                # 5. Upsert all current positions (covers new + price/stop updates)
                for sym in current_symbols:
                    txn.positions.upsert(
                        self._position_to_row(p.name, sym, p.positions[sym], now_iso)
                    )

                # 6. Reconcile cash_events sum to match snapshot.cash (invariant #1)
                cash_baseline = cash_sums_before.get(p.name, 0.0)
                cash_delta = p.cash - cash_baseline
                if abs(cash_delta) > 0.01:
                    txn.cash_events.record(
                        portfolio=p.name,
                        delta_cash=cash_delta,
                        reason="RECONCILE",
                    )

    def _portfolio_to_snapshot_row(self, name: str, p: Portfolio, now_iso: str) -> SnapshotRow:
        """Build a ``SnapshotRow`` from a live ``Portfolio`` object."""
        from src.persistence.trading_db.dtos import SnapshotRow as _SnapshotRow

        equity = p.get_equity()
        realized = p.get_realized_equity() - p.initial_capital
        unrealized = equity - p.get_realized_equity()
        drawdown_pct = p.get_drawdown()

        # Exclude partial exits from win/loss counts (mirrors Portfolio.to_dict)
        full_trades = [t for t in p.trades if not getattr(t, "is_partial", False)]
        wins = sum(1 for t in full_trades if t.pnl >= 0)
        losses = len(full_trades) - wins

        cooling: str | None = None
        if p.cooling_until is not None:
            cooling = (
                p.cooling_until.isoformat()
                if hasattr(p.cooling_until, "isoformat")
                else str(p.cooling_until)
            )

        return _SnapshotRow(
            id=None,
            portfolio=name,
            ts=now_iso,
            equity=float(equity),
            cash=float(p.cash),
            realized_pnl=float(realized),
            unrealized_pnl=float(unrealized),
            fees_total=float(p.total_commissions),
            open_positions=len(p.positions),
            heat_pct=0.0,  # computed upstream; not available here
            peak_equity=float(p.peak_equity),
            drawdown_pct=float(drawdown_pct),
            vix=None,
            consecutive_losses=int(p.consecutive_losses),
            cooling_until=cooling,
            total_trades=len(full_trades),
            wins=wins,
            losses=losses,
            total_commissions=float(p.total_commissions),
        )

    def _save_ib_snapshot(self, ib_executor: Any) -> None:
        """Persist an IB_LIVE snapshot row from live broker account data.

        Maps the IB account summary into the existing ``snapshots`` table
        with portfolio="IB_LIVE":
          - ``equity`` = ``net_liquidation`` (canonical broker equity)
          - ``cash`` = ``total_cash``
          - ``unrealized_pnl`` = sum of open IB positions' unrealized P&L
          - ``realized_pnl`` = 0.0 (not computable broker-side without
            knowing the account's initial funding; the dashboard derives
            "closed equity" from ``equity - unrealized`` for IB instead)

        Invariant note: IB_LIVE rows do NOT honor the paper-side invariant
        ``equity ≈ initial_capital + realized + unrealized`` because the
        broker's initial funding is unknown to this codebase. Any future
        reconcile check must skip portfolio="IB_LIVE" or special-case it.

        Skips writing when net_liquidation <= 0 (no live IB connection or
        empty account). Called from save_state() inside its own try/except
        so any IB hiccup is fully isolated from paper persistence.
        """
        assert self._db is not None
        try:
            account = ib_executor.get_ib_account_summary()
        except Exception as exc:
            self._logger.debug("IB account summary unavailable: %s", exc, exc_info=True)
            return
        if not account:
            return
        net_liq = float(account.get("net_liquidation") or 0.0)
        if net_liq <= 0:
            return  # no live IB connection / empty account

        # Unrealized P&L: sum across open IB positions.
        try:
            positions = ib_executor.get_ib_positions() or []
        except Exception as exc:
            self._logger.debug("IB positions unavailable: %s", exc, exc_info=True)
            positions = []
        unrealized = 0.0
        for p in positions:
            if not isinstance(p, dict):
                continue
            try:
                unrealized += float(p.get("unrealized_pnl") or 0.0)
            except (TypeError, ValueError):
                continue

        from src.persistence.trading_db.dtos import SnapshotRow as _SnapshotRow

        row = _SnapshotRow(
            id=None,
            portfolio="IB_LIVE",
            ts=datetime.now(UTC).isoformat(),
            equity=net_liq,
            cash=float(account.get("total_cash") or 0.0),
            realized_pnl=0.0,
            unrealized_pnl=unrealized,
            fees_total=0.0,
            open_positions=len(positions),
            heat_pct=0.0,
            peak_equity=net_liq,
            drawdown_pct=0.0,
            vix=None,
            consecutive_losses=0,
            cooling_until=None,
            total_trades=0,
            wins=0,
            losses=0,
            total_commissions=0.0,
        )
        self._db.snapshots.insert(row)

    def _position_to_row(
        self, portfolio: str, symbol: str, pos: Position, now_iso: str
    ) -> PositionRow:
        """Build a ``PositionRow`` from a live ``Position`` object."""
        from src.persistence.trading_db.dtos import PositionRow as _PositionRow

        entry_iso = (
            pos.entry_time.isoformat()
            if pos.entry_time is not None and hasattr(pos.entry_time, "isoformat")
            else str(pos.entry_time or now_iso)
        )
        return _PositionRow(
            portfolio=portfolio,
            symbol=symbol,
            entry_time=entry_iso,
            direction=pos.direction,
            entry_price=float(pos.entry_price),
            current_price=float(pos.current_price) if pos.current_price else float(pos.entry_price),
            shares=float(pos.shares),
            original_shares=float(pos.original_shares),
            stop_loss=float(pos.stop_loss),
            trailing_stop=float(pos.trailing_stop) if pos.trailing_stop is not None else None,
            target=float(pos.target),
            entry_commission=float(pos.entry_commission),
            at_breakeven=bool(pos.at_breakeven),
            signal_quality=pos.signal_quality or None,
            signal_score=float(pos.signal_score),
            atr=float(pos.atr) if pos.atr else None,
            highest_price=float(pos.highest_price) if pos.highest_price else None,
            lowest_price=float(pos.lowest_price) if pos.lowest_price else None,
            partial_exit_done=bool(pos.partial_exit_done),
            mae=float(pos.mae) if pos.mae else None,
            mfe=float(pos.mfe) if pos.mfe else None,
            trailing_resets=int(pos.trailing_resets),
            multiplier=float(pos.multiplier),
            contract_month=pos.contract_month or "",
            margin_cost=float(pos.margin_cost) if pos.margin_cost else None,
            ib_execution=pos.ib_execution,
            updated_at=now_iso,
        )

    # =========================================================================
    # SIGNALS & DECISIONS
    # =========================================================================

    def save_signals(
        self,
        signals: list[dict[str, Any]],
        scan_count: int,
        current_regime: str,
        crypto_regime: str,
        current_vix: float,
        total_scanned: int = 0,
    ) -> None:
        """Save scanned signals (StateStore ``signals/v4``)."""
        from dataclasses import dataclass

        from src.persistence.store import StateStore

        # DB branch (Phase 2): write to V4-DB signals repo
        if self._db is not None:

            @dataclass
            class _SignalAdapter:
                """Adapter to make dict[str, Any] compatible with SignalLike."""

                symbol: str
                score: float
                direction: str
                price: float
                stop_loss: float
                target: float
                risk_reward: float
                timestamp: Any
                confidence: float
                entry_quality: str
                recommendation: str

            # Fields that belong directly on the SignalLike object.
            # Everything else (extra scanner keys) goes to components.
            _signal_like_fields = {
                "symbol",
                "score",
                "direction",
                "price",
                "stop_loss",
                "target",
                "risk_reward",
                "timestamp",
                "confidence",
                "entry_quality",
                "recommendation",
            }

            now_iso = datetime.now(tz=UTC).isoformat()

            for sig_dict in signals:
                try:
                    # Field rename: scanner emits "entry_price"; SignalLike uses "price".
                    price = sig_dict.get("price", sig_dict.get("entry_price", 0.0))
                    score = float(sig_dict.get("score", 0.0))

                    # Derive confidence from score if absent (score ∈ [-100, 100]).
                    raw_confidence = sig_dict.get("confidence")
                    confidence = (
                        min(1.0, abs(score) / 100.0)
                        if raw_confidence is None
                        else float(raw_confidence)
                    )

                    # Derive recommendation from score if absent.
                    raw_recommendation = sig_dict.get("recommendation")
                    if raw_recommendation is None:
                        if score >= 40:
                            recommendation = "ENTER"
                        elif score >= 0:
                            recommendation = "SKIP"
                        else:
                            recommendation = "AVOID"
                    else:
                        recommendation = str(raw_recommendation)

                    sig_obj = _SignalAdapter(
                        symbol=str(sig_dict.get("symbol", "")),
                        score=score,
                        direction=str(sig_dict.get("direction", "")),
                        price=float(price),
                        stop_loss=float(sig_dict.get("stop_loss", 0.0)),
                        target=float(sig_dict.get("target", 0.0)),
                        risk_reward=float(sig_dict.get("risk_reward", 0.0)),
                        timestamp=str(sig_dict.get("timestamp", now_iso)),
                        confidence=confidence,
                        entry_quality=str(sig_dict.get("entry_quality", "POOR")),
                        recommendation=recommendation,
                    )

                    # Route extras to components; strip private cache keys (_*).
                    components = {
                        k: v
                        for k, v in sig_dict.items()
                        if k not in _signal_like_fields
                        and k != "entry_price"  # already mapped to price
                        and not k.startswith("_")  # exclude private cache keys
                    }
                    self._db.signals.save(sig_obj, components=components or None)
                except Exception as e:
                    symbol_for_log = sig_dict.get("symbol", "?")
                    self._logger.warning(
                        "Failed to save signal %s to DB: %s: %s",
                        symbol_for_log,
                        type(e).__name__,
                        e,
                        exc_info=True,
                    )

        # Existing legacy path (unchanged):
        try:
            data = {
                "timestamp": datetime.now(tz=UTC).isoformat(),
                "scan_count": scan_count,
                "total_scanned": total_scanned,
                "regime": current_regime,
                "crypto_regime": crypto_regime,
                "vix": current_vix,
                "signals": signals,
            }
            StateStore().write("signals", "v4", data, schema_version=1)
            # One-shot cleanup of the legacy path on any successful write.
            if self.signals_file.exists():
                try:
                    self.signals_file.unlink()
                except OSError:
                    pass
        except Exception as e:
            self._logger.error(f"Error saving signals: {e}")

    def log_decision(
        self,
        decision_type: str,
        portfolio_name: str,
        symbol: str,
        reason: str = "",
        details: dict[str, Any] | None = None,
    ) -> None:
        """Log a trading decision to DB (if configured) and JSONL file.

        When trading_db is set, decisions are written to db.decisions with
        Python-layer validation. Invalid type/subtype raises ValueError;
        we log and continue to JSONL (legacy shadow write for rollback safety).
        """
        # DB branch: Write to SQLite if configured
        if self._db is not None:
            try:
                # Extract subtype from details if present
                subtype = None
                if details and "subtype" in details:
                    subtype = details["subtype"]

                # Normalize empty portfolio/symbol to None for SCAN decisions
                portfolio = portfolio_name or None
                sym = symbol or None

                self._db.decisions.log(
                    type=decision_type,
                    portfolio=portfolio,
                    symbol=sym,
                    reason=reason or None,
                    subtype=subtype,
                    details=details,
                )
            except ValueError as e:
                # VALID_TYPES/VALID_SUBTYPES validation failed.
                # Legacy behavior: log decision and continue to JSONL.
                self._logger.warning(f"Decision not written to DB: {e}")

        # Legacy JSONL append (shadow write for rollback safety)
        try:
            # P2-12 FIX: Rotate before logging to prevent unbounded growth
            self._rotate_decisions_file()

            entry = {
                "timestamp": datetime.now(tz=UTC).isoformat(),
                "type": decision_type,
                "portfolio": portfolio_name,
                "symbol": symbol,
                "reason": reason,
            }
            if details:
                entry.update(details)
            append_jsonl(str(self.decisions_file), entry)
        except Exception as e:
            self._logger.error(f"Error logging decision: {e}")

    def persist_trade(self, trade: Trade, portfolio_name: str) -> None:
        """Persist a closed ``Trade`` to V4-DB ``trades`` table.

        No-op when ``trading_db`` was not supplied at construction
        (paper trader running pre-cutover or in pure-JSON mode). The
        legacy JSON shadow via ``Portfolio.trades.append`` is the
        responsibility of the caller and runs in either path so
        ``persist_trade`` is purely additive.

        Per project contract: ``Trade.pnl == pnl_gross`` (memory:
        ``feedback_trade_pnl_contract.md``, recurred 3+ times). ``fees``
        is summed from ``entry_commission + exit_commission``;
        ``pnl_net = pnl_gross - fees``. Never store net P&L in the
        ``pnl_gross`` column.

        Errors are caught and logged at WARNING — DB persistence
        failures must NOT break the live trading loop. The JSON shadow
        still captures the trade through ``Portfolio.trades``.
        """
        if self._db is None:
            return
        from src.persistence.trading_db.dtos import TradeRow as _TradeRow

        try:
            entry_ts = trade.entry_time.isoformat() if trade.entry_time else ""
            exit_ts = trade.exit_time.isoformat() if trade.exit_time else ""
            duration_hours = 0.0
            if trade.entry_time and trade.exit_time:
                duration_hours = (trade.exit_time - trade.entry_time).total_seconds() / 3600.0
            fees = trade.entry_commission + trade.exit_commission
            pnl_gross = trade.pnl  # contract: Trade.pnl is GROSS
            pnl_net = pnl_gross - fees
            row = _TradeRow(
                id=None,
                portfolio=portfolio_name,
                symbol=trade.symbol,
                direction=trade.direction,
                entry_ts=entry_ts,
                exit_ts=exit_ts,
                duration_hours=duration_hours,
                entry_price=trade.entry_price,
                exit_price=trade.exit_price,
                shares=trade.shares,
                pnl_gross=pnl_gross,
                fees=fees,
                pnl_net=pnl_net,
                exit_reason=str(trade.exit_reason),
                mae=trade.mae or None,
                mfe=trade.mfe or None,
                signal_score=trade.signal_score or None,
                signal_quality=trade.signal_quality or None,
                multiplier=trade.multiplier or 1.0,
                ib_execution=trade.ib_execution,
                signal_id=None,  # not currently linked; future PR can wire
                created_at=None,
            )
            trade_id = self._db.trades.insert(row)
            # Linkage marker for ``check_trade_linkage`` reconcile invariant.
            # The actual cash flow for this trade lifecycle is captured by
            # the bulk RECONCILE cash_event in ``_save_state_to_db`` (which
            # runs once per save_state and absorbs all deltas at once). The
            # invariant only requires that every trades row trace back to
            # SOME cash_events row with matching source_id; a 0-delta marker
            # satisfies that without double-counting cash. Future PR can
            # split the bulk RECONCILE into per-trade ENTRY_FILL/EXIT_FILL
            # if sub-portfolio audit granularity is needed.
            self._db.cash_events.record(
                portfolio=portfolio_name,
                delta_cash=0.0,
                reason="EXIT_FILL",
                source_table="trades",
                source_id=trade_id,
                metadata={
                    "linkage_marker": True,
                    "note": "cash flow captured by save_state RECONCILE delta",
                },
            )
        except Exception as e:
            self._logger.warning(f"persist_trade failed for {portfolio_name}/{trade.symbol}: {e}")

    def _rotate_decisions_file(self) -> None:
        """Rotate decisions file if too large (>10MB). Throttled to check every 5min."""
        now = time.time()
        if now - self._last_rotation_check < 300:
            return
        self._last_rotation_check = now

        try:
            if (
                self.decisions_file.exists()
                and self.decisions_file.stat().st_size > 10 * 1024 * 1024
            ):
                # Use FileLock to prevent race with append_jsonl
                from contextlib import nullcontext

                lock = (
                    filelock.FileLock(
                        str(self.decisions_file) + ".lock",
                        timeout=FILE_LOCK_TIMEOUT,
                    )
                    if FILE_LOCK_AVAILABLE
                    else nullcontext()
                )
                with lock:
                    backup = self.decisions_file.with_suffix(".jsonl.bak")
                    shutil.copy2(str(self.decisions_file), str(backup))
                    self.decisions_file.write_text("")
                self._logger.info("Rotated decisions file")
        except Exception as e:
            self._logger.error(f"Error rotating decisions file: {e}")

    # =========================================================================
    # HEARTBEAT
    # =========================================================================

    def write_heartbeat(
        self,
        status: str,
        portfolios: dict[str, Portfolio],
        ib_executor: Any = None,
        ib_configured: bool = False,
        ib_metrics: dict[str, Any] | None = None,
    ) -> None:
        """Write heartbeat file.

        ``ib_metrics`` (optional) is merged into the ``ib_executor`` block
        when present. Expected keys (from
        ``PaperTraderV4._compute_ib_metrics``): ``last_disconnect_at``,
        ``last_reconnect_at``, ``disconnects_24h``, ``downtime_today_s``,
        ``tws_process_alive``, ``tws_pid``, ``port_open``,
        ``disabled_since``. Any subset is accepted — missing keys just
        don't appear in the heartbeat.
        """
        try:
            data: dict[str, object] = {
                "daemon": "paper_trader_v4",
                "status": status,
                "timestamp": datetime.now(tz=UTC).isoformat(),
                "pid": os.getpid(),
            }
            # Per-portfolio pause state for /status display
            from src.utils.pause_manager import get_paused_portfolios

            paused_map = get_paused_portfolios()

            for name, portfolio in portfolios.items():
                pf_data: dict[str, object] = {
                    "positions": len(portfolio.positions),
                    "equity": portfolio.get_equity(),
                }
                if name in paused_map:
                    pf_data["paused"] = True
                    pf_data["pause_reason"] = paused_map[name].get("reason", "")
                data[name] = pf_data
            # IB executor status + live positions + account data for Telegram/Dashboard
            # Bug #35 fix: write ib_executor section when configured, even if
            # connection failed (TWS not running). Historical trades + equity
            # must remain visible in /status and dashboard.
            if ib_executor is not None:
                ib_positions: list[dict[str, object]] = []
                try:
                    ib_positions = ib_executor.get_ib_positions()
                except Exception:
                    self._logger.debug("Failed to fetch IB positions for heartbeat", exc_info=True)
                ib_account: dict[str, float] = {}
                try:
                    ib_account = ib_executor.get_ib_account_summary()
                except Exception:
                    self._logger.debug(
                        "Failed to fetch IB account summary for heartbeat", exc_info=True
                    )
                ib_block: dict[str, object] = {
                    "connected": ib_executor.is_connected,
                    "dry_run": getattr(ib_executor, "_dry_run", False),
                    "positions": ib_positions,
                    "account": ib_account,
                }
                if ib_metrics:
                    # Merge diagnostic metrics (disconnect history,
                    # downtime today, TWS process probe). Keys land at
                    # the same level as ``connected`` so dashboard and
                    # Telegram consumers can read them with a single
                    # ``ib_executor.*`` lookup.
                    ib_block.update(ib_metrics)
                data["ib_executor"] = ib_block
            elif ib_configured:
                # IB configured but connection failed — preserve last-known
                # positions/account from previous heartbeat so Telegram/Dashboard
                # can display historical IB data with a staleness indicator.
                from src.utils.heartbeats import read_heartbeat

                prev_positions: list[dict[str, object]] = []
                prev_account: dict[str, object] = {}
                try:
                    prev_hb = read_heartbeat("paper_v4")
                    if prev_hb and isinstance(prev_hb.get("ib_executor"), dict):
                        prev_ib = prev_hb["ib_executor"]
                        prev_positions = prev_ib.get("positions", [])
                        prev_account = prev_ib.get("account", {})
                except Exception:
                    self._logger.debug(
                        "Could not read previous heartbeat for IB data", exc_info=True
                    )
                ib_block_fallback: dict[str, object] = {
                    "connected": False,
                    "dry_run": False,
                    "positions": prev_positions,
                    "account": prev_account,
                }
                if ib_metrics:
                    # Even when the executor is down, the metrics block
                    # carries the *why* (tws_pid=None ⇒ TWS crashed,
                    # disabled_since=... ⇒ cold-start gap in progress)
                    # which is exactly what /status needs to surface.
                    ib_block_fallback.update(ib_metrics)
                data["ib_executor"] = ib_block_fallback
            from src.utils.heartbeats import write_heartbeat

            write_heartbeat("paper_v4", data)
        except Exception as e:
            self._logger.error(f"Error writing heartbeat: {type(e).__name__}: {e}")

    # =========================================================================
    # CLEANUP
    # =========================================================================

    def cleanup_old_data(
        self,
        portfolios: dict[str, Portfolio],
        cleanup_hours: float,
        correlation_cache: dict[str, Any],
        correlation_cache_lock: threading.Lock,
        correlation_cache_ttl: float,
        signal_cache: dict[str, Any],
        signal_cache_lock: threading.RLock,
    ) -> None:
        """Clean up old data to prevent memory leaks.

        Args:
            portfolios: All portfolio objects.
            cleanup_hours: Hours before recently_closed entries expire.
            correlation_cache: The correlation cache dict.
            correlation_cache_lock: Lock for correlation cache.
            correlation_cache_ttl: TTL for correlation cache entries.
            signal_cache: The signal cache dict.
            signal_cache_lock: Lock for signal cache.
        """
        now = datetime.now(tz=UTC)
        cleanup_threshold = timedelta(hours=cleanup_hours)

        total_cleaned = 0
        for portfolio in portfolios.values():
            old_entries = [
                symbol
                for symbol, close_time in portfolio.recently_closed.items()
                if now - close_time > cleanup_threshold
            ]
            for symbol in old_entries:
                del portfolio.recently_closed[symbol]
            total_cleaned += len(old_entries)

        if total_cleaned > 0:
            self._logger.info(f"Cleaned up {total_cleaned} old recently_closed entries")

        # FIX (2026-02-01): H1 - Trim trades_history to prevent unbounded growth
        max_trades_history = 500
        trades_trimmed = 0
        for portfolio in portfolios.values():
            if len(portfolio.trades) > max_trades_history:
                excess = len(portfolio.trades) - max_trades_history
                portfolio.trades = portfolio.trades[-max_trades_history:]
                trades_trimmed += excess

        if trades_trimmed > 0:
            self._logger.info(
                f"Trimmed {trades_trimmed} old trades from history "
                f"(keeping last {max_trades_history} per portfolio)"
            )

        # FIX (2026-02-01): Clean up stale correlation cache entries
        cache_cleaned = 0
        current_time = time.time()
        with correlation_cache_lock:
            stale_keys = [
                key
                for key, (_, cached_time) in correlation_cache.items()
                if current_time - cached_time > correlation_cache_ttl * 2
            ]
            for key in stale_keys:
                del correlation_cache[key]
                cache_cleaned += 1

        if cache_cleaned > 0:
            self._logger.info(f"Cleaned up {cache_cleaned} stale correlation cache entries")

        # Also clean signal cache (stale signals after 10 minutes)
        signal_cache_max_age = 600  # 10 minutes
        signal_cleaned = 0
        with signal_cache_lock:
            stale_signals = [
                key
                for key, sig in signal_cache.items()
                if current_time - sig.get("_cache_time", 0) > signal_cache_max_age
            ]
            for key in stale_signals:
                del signal_cache[key]
                signal_cleaned += 1

        if signal_cleaned > 0:
            self._logger.info(f"Cleaned up {signal_cleaned} stale signal cache entries")
