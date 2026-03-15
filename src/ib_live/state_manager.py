"""
IB Live V4 State Manager — Standalone Functions
=================================================

Extracted from IBLiveTraderV4 methods (ib_live_v4.py lines 445-756):
  - load_state
  - save_state
  - log_decision
  - write_heartbeat
  - process_close_requests
  - build_snapshot
  - count_positions

Each function takes explicit parameters instead of ``self``, making them
testable without instantiating the full trader class.

Created: 2026-02-11
"""

from __future__ import annotations

import json
import logging
import os
import shutil
from contextlib import nullcontext
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

# File locking for safe concurrent access with Telegram daemon
try:
    import filelock

    _FILE_LOCK_AVAILABLE = True
except ImportError:
    _FILE_LOCK_AVAILABLE = False

from src.core import PortfolioSnapshot, Trade
from src.core.symbol_registry import (
    get_fx_rate,
    is_asian,
    is_cfd_index,
    is_crypto,
    is_crypto_futures,
    is_emerging,
    is_european,
    is_forex,
    is_futures,
    is_leveraged_etf,
)
from src.ibkr.position_bridge import IBPositionBridge
from src.utils.file_io import append_jsonl, safe_read_json, safe_write_json

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

logger = logging.getLogger(__name__)


# =========================================================================
# LOAD STATE
# =========================================================================


def load_state(
    state_file: Path,
    positions: dict[str, IBPositionBridge],
    trades: list[Trade],
    recently_closed: dict[str, datetime],
    initial_capital: float,
    log: logging.Logger | None = None,
) -> dict[str, Any]:
    """Load persisted state from JSON file.

    Modifies ``positions``, ``trades``, and ``recently_closed`` in place
    by populating them from the state file.

    Args:
        state_file: Path to the ib_live_v4.json state file.
        positions: Dict to populate with deserialized IBPositionBridge objects.
        trades: List to populate with deserialized Trade objects.
        recently_closed: Dict to populate with symbol -> close_time.
        initial_capital: Default equity when state file has no value.
        log: Logger instance (falls back to module logger).

    Returns:
        Dict with scalar state values::

            {
                "equity": float,
                "cash": float,
                "total_commissions": float,
                "peak_equity": float,
                "consecutive_losses": int,
                "day_start_equity": float,
                "day_start_date": str,
            }

        Returns defaults (based on initial_capital) if the file is missing
        or empty.
    """
    _log = log or logger

    defaults = {
        "equity": initial_capital,
        "cash": initial_capital,
        "total_commissions": 0.0,
        "peak_equity": initial_capital,
        "consecutive_losses": 0,
        "day_start_equity": initial_capital,
        "day_start_date": datetime.now(tz=UTC).strftime("%Y-%m-%d"),
    }

    if not state_file.exists():
        _log.info("No state file found, starting fresh")
        return defaults

    try:
        state = safe_read_json(str(state_file))
        if not state:
            return defaults

        # Restore scalar equity fields
        result = {
            "equity": state.get("equity", initial_capital),
            "cash": state.get("cash", state.get("equity", initial_capital)),
            "total_commissions": state.get("total_commissions", 0.0),
            "peak_equity": state.get("peak_equity", state.get("equity", initial_capital)),
            "consecutive_losses": state.get("consecutive_losses", 0),
            "loss_times": [
                dt if (dt := datetime.fromisoformat(ts)).tzinfo else dt.replace(tzinfo=UTC)
                for ts in state.get("loss_times", [])
                if isinstance(ts, str)
            ],
            "day_start_equity": state.get("day_start_equity", state.get("equity", initial_capital)),
            "day_start_date": state.get(
                "day_start_date", datetime.now(tz=UTC).strftime("%Y-%m-%d")
            ),
            "state_portfolio": state.get("portfolio", ""),
        }

        # Restore positions
        for sym, bridge_data in state.get("positions", {}).items():
            try:
                positions[sym] = IBPositionBridge.from_dict(bridge_data)
            except Exception as e:
                _log.error("Failed to restore position %s: %s", sym, e)

        # Post-load price sanity check (Bug Prevention #40)
        for sym, bridge in positions.items():
            ep = bridge.position.entry_price
            try:
                fx = get_fx_rate(sym)
            except Exception as e:
                logger.debug("get_fx_rate(%s) failed, assuming 1.0: %s", sym, e)
                fx = 1.0
            if fx != 1.0 and ep > 10_000:
                _log.warning(
                    "[STATE] %s entry_price $%.2f seems high for non-USD instrument "
                    "(fx_rate=%.6f). May be unconverted local currency.",
                    sym,
                    ep,
                    fx,
                )

        # Equity sanity check: detect corrupted state (e.g. $663K vs real $9.5K)
        # Initial capital is ~$10K, so >$100K or <$0 is almost certainly corrupt.
        loaded_equity: float = float(result["equity"])  # pyright: ignore[reportArgumentType]
        if loaded_equity > 100_000 or loaded_equity < 0:
            recalc: float = float(result["cash"])  # pyright: ignore[reportArgumentType]
            for bridge in positions.values():
                pos = bridge.position
                d_sign = 1 if pos.direction == "long" else -1
                if pos.margin_cost > 0:
                    pnl = (
                        pos.shares * (pos.current_price - pos.entry_price) * pos.multiplier * d_sign
                    )
                    recalc += pos.margin_cost * pos.shares + pnl
                # For shorts: value = shares * (2*entry - current) * multiplier
                elif pos.direction == "short":
                    recalc += (
                        pos.shares * (2 * pos.entry_price - pos.current_price) * pos.multiplier
                    )
                else:
                    recalc += pos.shares * pos.current_price * pos.multiplier
            _log.warning(
                "[STATE] Equity $%.2f looks corrupted (>$100K or <$0) "
                "-- recalculating from cash + positions = $%.2f",
                loaded_equity,
                recalc,
            )
            result["equity"] = recalc
            # Also fix peak_equity if it was similarly corrupted
            peak_eq = float(result["peak_equity"])  # pyright: ignore[reportArgumentType]
            if peak_eq > 100_000 or peak_eq < 0:
                result["peak_equity"] = max(recalc, initial_capital)

        # Restore trades (Trade.from_dict handles unknown fields + datetimes)
        for trade_data in state.get("trades", []):
            try:
                trades.append(Trade.from_dict(trade_data))
            except Exception as e:
                _log.error("Failed to restore trade: %s", e)

        # Restore recently closed
        for sym, ts in state.get("recently_closed", {}).items():
            try:
                dt = datetime.fromisoformat(ts)
                recently_closed[sym] = dt if dt.tzinfo else dt.replace(tzinfo=UTC)
            except (ValueError, TypeError):
                _log.debug("Invalid recently_closed timestamp for %s: %s", sym, ts)

        _log.info(
            "State loaded: %s positions, %s trades, equity=$%s",
            len(positions),
            len(trades),
            f"{result['equity']:,.2f}",
        )

        return result

    except Exception as e:
        _log.error("Error loading state: %s", e, exc_info=True)
        return defaults


# =========================================================================
# SAVE STATE
# =========================================================================


def save_state(
    state_file: Path,
    portfolio_name: str,
    equity: float,
    cash: float,
    total_commissions: float,
    peak_equity: float,
    consecutive_losses: int,
    day_start_equity: float,
    day_start_date: str,
    positions: dict[str, IBPositionBridge],
    trades: list[Trade],
    recently_closed: dict[str, datetime],
    log: logging.Logger | None = None,
    loss_times: list[datetime] | None = None,
) -> None:
    """Persist state to JSON file.

    Creates a timestamped backup (keeps last 5) before overwriting.

    Args:
        state_file: Path to the ib_live_v4.json state file.
        portfolio_name: Name of the portfolio (e.g. "CARVER").
        equity: Current equity value.
        cash: Current cash value.
        total_commissions: Cumulative commissions paid.
        peak_equity: High-water mark for drawdown tracking.
        consecutive_losses: Number of consecutive losing trades.
        day_start_equity: Equity at start of current trading day.
        day_start_date: Date string (YYYY-MM-DD) for day_start_equity.
        positions: Open positions dict (symbol -> IBPositionBridge).
        trades: Completed trade history.
        recently_closed: Recently closed symbols (symbol -> close time).
        log: Logger instance (falls back to module logger).
        loss_times: Timestamps of recent losses for windowed cooling.
    """
    _log = log or logger

    try:
        # H9: Single FileLock acquisition for entire read+write to prevent TOCTOU.
        # Use raw file I/O (not safe_read_json/safe_write_json) to avoid nested locks.
        lock = (
            filelock.FileLock(str(state_file) + ".lock", timeout=10)  # pyright: ignore[reportPossiblyUnboundVariable]
            if _FILE_LOCK_AVAILABLE
            else nullcontext()
        )

        with lock:
            # Preserve initial_capital from existing state (set by --reset)
            _existing_initial = 10000.0
            if state_file.exists():
                try:
                    raw = state_file.read_text(encoding="utf-8").strip()
                    _old = json.loads(raw) if raw else {}
                    if _old:
                        _existing_initial = _old.get("initial_capital", 10000.0)
                except Exception:
                    logger.debug("Initial capital read error", exc_info=True)

            state = {
                "schema_version": 1,
                "version": "ib_live_v4",
                "portfolio": portfolio_name,
                "timestamp": datetime.now(tz=UTC).isoformat(),
                "initial_capital": _existing_initial,
                "equity": equity,
                "cash": cash,
                "total_commissions": total_commissions,
                "peak_equity": peak_equity,
                "consecutive_losses": consecutive_losses,
                "loss_times": [dt.isoformat() for dt in (loss_times or [])],
                "day_start_equity": day_start_equity,
                "day_start_date": day_start_date,
                "positions": {sym: bridge.to_dict() for sym, bridge in positions.items()},
                "trades": [t.to_dict() for t in trades[-500:]],
                "recently_closed": {sym: ts.isoformat() for sym, ts in recently_closed.items()},
            }

            # Create timestamped backup (keep last 5)
            if state_file.exists():
                try:
                    ts = datetime.now(tz=UTC).strftime("%Y%m%d_%H%M%S")
                    backup = state_file.parent / f"ib_live_v4.{ts}.backup"
                    shutil.copy2(state_file, backup)
                    backups = sorted(state_file.parent.glob("ib_live_v4.*.backup"))
                    for old in backups[:-5]:
                        old.unlink(missing_ok=True)
                except OSError as e:
                    _log.debug("Backup cleanup error: %s", e)

            # Write atomically within the same lock
            state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")
    except Exception as e:
        _log.error("Error saving state: %s", e, exc_info=True)


# =========================================================================
# LOG DECISION
# =========================================================================


def log_decision(
    decisions_file: Path,
    portfolio_name: str,
    dtype: str,
    symbol: str,
    reason: str,
    details: dict[str, Any] | None = None,
    log: logging.Logger | None = None,
) -> None:
    """Append entry to decisions JSONL log.

    Rotates the file if it exceeds 10 MB.

    Args:
        decisions_file: Path to the IB decisions JSONL file.
        portfolio_name: Name of the portfolio (e.g. "CARVER").
        dtype: Decision type (e.g. "ENTRY", "EXIT", "SKIP").
        symbol: Trading symbol.
        reason: Human-readable reason string.
        details: Optional dict with additional context.
        log: Logger instance (falls back to module logger).
    """
    _log = log or logger

    record: dict[str, object] = {
        "timestamp": datetime.now(tz=UTC).isoformat(),
        "type": dtype,
        "portfolio": portfolio_name,
        "symbol": symbol,
        "reason": reason,
    }
    if details:
        record["details"] = details

    try:
        # Rotate decisions file if > 10MB
        if decisions_file.exists() and decisions_file.stat().st_size > 10 * 1024 * 1024:
            backup = decisions_file.with_suffix(".jsonl.bak")
            shutil.copy2(str(decisions_file), str(backup))
            decisions_file.write_text("")
            _log.info("Rotated IB decisions file (>10MB)")

        append_jsonl(str(decisions_file), record)
    except Exception as e:
        _log.warning("Failed to log decision: %s", e)


# =========================================================================
# WRITE HEARTBEAT
# =========================================================================


def write_heartbeat(
    heartbeat_file: Path,
    portfolio_name: str,
    equity: float,
    positions: dict[str, IBPositionBridge],
    dry_run: bool,
    status: str = "running",
    cb_notified: bool = False,
    cb_reason: str = "",
    cooling_notified: bool = False,
    cooling_until: datetime | None = None,
    log: logging.Logger | None = None,
) -> None:
    """Write heartbeat file for watchdog monitoring.

    Args:
        heartbeat_file: Path to the heartbeat JSON file.
        portfolio_name: Name of the portfolio (e.g. "CARVER").
        equity: Current equity value.
        positions: Open positions dict (for count).
        dry_run: Whether running in dry-run mode.
        status: Current daemon state. One of: running, connecting,
                reconnecting, error.
        cb_notified: True if circuit breaker is currently active.
        cb_reason: Current circuit breaker reason text.
        cooling_notified: True if cooling period is active.
        cooling_until: Datetime when cooling period ends (if active).
        log: Logger instance (falls back to module logger).
    """
    _log = log or logger

    try:
        hb_data: dict[str, Any] = {
            "timestamp": datetime.now(tz=UTC).isoformat(),
            "portfolio": portfolio_name,
            "positions": len(positions),
            "equity": round(equity, 2),
            "dry_run": dry_run,
            "status": status,
            "pid": os.getpid(),
        }
        # Add active alerts for /status display
        if cb_notified:
            hb_data["circuit_breaker"] = cb_reason
        if cooling_notified and cooling_until:
            _cu = cooling_until if cooling_until.tzinfo else cooling_until.replace(tzinfo=UTC)
            remaining = (_cu - datetime.now(tz=UTC)).total_seconds() / 60
            hb_data["cooling_minutes"] = max(0, round(remaining))
        safe_write_json(str(heartbeat_file), hb_data)
    except Exception as e:
        _log.warning("Failed to write heartbeat: %s", e)


# =========================================================================
# CLOSE REQUEST PROCESSING (from Telegram /close SYM IB)
# =========================================================================


def process_close_requests(
    state_file: Path,
    positions: dict[str, IBPositionBridge],
    price_fetcher: Any | None,
    execute_full_exit: Callable[[IBPositionBridge, str, float], bool],
    log: logging.Logger | None = None,
) -> None:
    """Process manual close requests from Telegram.

    Reads ``data/ib_close_requests.json``, clears it immediately, then
    calls ``execute_full_exit`` for each matching position.

    Args:
        state_file: Path to the ib_live_v4.json state file (used to
            locate ``ib_close_requests.json`` in the same directory).
        positions: Open positions dict (symbol -> IBPositionBridge).
        price_fetcher: Optional PriceFetcher for current price lookup.
        execute_full_exit: Callback ``(bridge, exit_reason, exit_price) -> bool``.
            Returns True if position was closed, False if pending.
        log: Logger instance (falls back to module logger).
    """
    _log = log or logger

    close_file = state_file.parent / "ib_close_requests.json"
    if not close_file.exists():
        return

    try:
        # Use file lock to prevent race with Telegram _locked_json_update.
        # Read + clear inside a SINGLE lock acquisition so Telegram cannot
        # insert a request between read and clear (which would be lost).
        # We use raw file I/O here (not safe_read_json/safe_write_json)
        # because those acquire their own locks internally -> deadlock.
        lock = (
            filelock.FileLock(str(close_file) + ".lock", timeout=5)  # pyright: ignore[reportPossiblyUnboundVariable]
            if _FILE_LOCK_AVAILABLE
            else nullcontext()
        )

        with lock:
            try:
                raw = close_file.read_text(encoding="utf-8").strip()
                requests = json.loads(raw) if raw else []
            except (json.JSONDecodeError, OSError):
                requests = []

            if not requests:
                return

            # Filter out stale requests (older than 1 hour) — guards against
            # OneDrive sync conflicts or crashes restoring old file contents
            now = datetime.now(tz=UTC)
            fresh: list[dict[str, Any]] = []
            for req in requests:
                requested_at = req.get("requested_at", "")
                if requested_at:
                    try:
                        req_time = datetime.fromisoformat(requested_at)
                        age_seconds = (now - req_time).total_seconds()
                        if age_seconds > 3600:
                            _log.info(
                                "[MANUAL CLOSE] Ignoring stale request for %s (age: %.0fh)",
                                req.get("symbol", "?"),
                                age_seconds / 3600,
                            )
                            continue
                    except (ValueError, TypeError):
                        pass  # Unparseable timestamp — process anyway
                fresh.append(req)
            requests = fresh

            # Clear file immediately to prevent re-processing
            close_file.write_text("[]", encoding="utf-8")

        if not requests:
            return

        for req in requests:
            symbol = req.get("symbol", "")
            if symbol not in positions:
                _log.warning(
                    "[MANUAL CLOSE] %s not found in positions (available: %s)",
                    symbol,
                    list(positions.keys()),
                )
                continue

            # Per-position try/except: one failure must NOT kill remaining closes
            try:
                bridge = positions[symbol]
                # Get current price for P&L calculation
                current_price = bridge.position.current_price
                if price_fetcher:
                    try:
                        fetched = price_fetcher.get_price(symbol)
                        if fetched and fetched > 0:
                            current_price = float(fetched)
                    except Exception as e:
                        _log.debug("Price fetch failed for %s: %s", symbol, e)

                _log.info(
                    "[MANUAL CLOSE] %s @ $%.2f (requested via Telegram: %s)",
                    symbol,
                    current_price,
                    req.get("reason", "MANUAL"),
                )
                closed = execute_full_exit(
                    bridge,
                    "MANUAL_TELEGRAM",
                    current_price,
                )
                if not closed:
                    _log.info(
                        "[MANUAL CLOSE] %s close order pending (GTC — will fill when market opens)",
                        symbol,
                    )
            except Exception as e:
                _log.error(
                    "[MANUAL CLOSE] %s failed: %s — continuing with next",
                    symbol,
                    e,
                    exc_info=True,
                )
    except Exception as e:
        _log.error("Error processing close requests: %s", e, exc_info=True)


# =========================================================================
# COUNT POSITIONS BY TYPE
# =========================================================================


def count_positions(
    positions: dict[str, IBPositionBridge],
    leveraged_etfs: set[str] | list[str] | None = None,
) -> dict[str, int]:
    """Count positions by market type using core classifiers.

    Matches ``Portfolio.count_by_type()`` in src/paper_trading/portfolio.py
    and ``_count_positions()`` in ib_live_v4.py.

    Args:
        positions: Open positions dict (symbol -> IBPositionBridge).
        leveraged_etfs: Set/list of leveraged ETF symbols for classification.

    Returns:
        Dict with keys: crypto, stocks, us_stocks, international,
        leveraged, futures, forex, cfds.
    """
    leveraged_set = set(leveraged_etfs) if leveraged_etfs else set()
    counts = {
        "crypto": 0,
        "stocks": 0,
        "us_stocks": 0,
        "international": 0,
        "leveraged": 0,
        "futures": 0,
        "forex": 0,
        "cfds": 0,
    }
    for bridge in positions.values():
        sym = bridge.symbol
        if is_crypto(sym) or is_crypto_futures(sym):
            counts["crypto"] += 1
        elif is_futures(sym):
            counts["futures"] += 1
        elif is_forex(sym):
            counts["forex"] += 1
        elif is_cfd_index(sym):
            counts["cfds"] += 1
        elif is_leveraged_etf(sym, leveraged_set=leveraged_set):
            counts["leveraged"] += 1
            counts["stocks"] += 1
        elif is_european(sym) or is_asian(sym) or is_emerging(sym):
            counts["international"] += 1
            counts["stocks"] += 1
        else:
            counts["us_stocks"] += 1
            counts["stocks"] += 1
    return counts


# =========================================================================
# PORTFOLIO SNAPSHOT (for src/core pure functions)
# =========================================================================


def build_snapshot(
    portfolio_name: str,
    equity: float,
    cash: float,
    positions: dict[str, IBPositionBridge],
    trades: list[Trade],
    recently_closed: dict[str, datetime],
    peak_equity: float,
    day_start_equity: float,
    consecutive_losses: int,
    leveraged_etfs: set[str] | list[str] | None = None,
) -> PortfolioSnapshot:
    """Build a PortfolioSnapshot for src/core entry filter functions.

    Args:
        portfolio_name: Name of the portfolio (e.g. "CARVER").
        equity: Current equity value.
        cash: Current cash value.
        positions: Open positions dict (symbol -> IBPositionBridge).
        trades: Completed trade history.
        recently_closed: Recently closed symbols (symbol -> close time).
        peak_equity: High-water mark for drawdown tracking.
        day_start_equity: Equity at start of current trading day.
        consecutive_losses: Number of consecutive losing trades.
        leveraged_etfs: Set/list of leveraged ETF symbols for classification.

    Returns:
        PortfolioSnapshot dataclass suitable for passing to
        ``can_enter_*()`` and other src/core pure functions.
    """
    counts = count_positions(positions, leveraged_etfs=leveraged_etfs)
    daily_pnl = equity - day_start_equity

    return PortfolioSnapshot(
        name=portfolio_name,
        equity=equity,
        cash=cash,
        num_positions=len(positions),
        num_crypto=counts["crypto"],
        num_stocks=counts["stocks"],
        num_us_stocks=counts["us_stocks"],
        num_international=counts["international"],
        num_leveraged=counts["leveraged"],
        num_futures=counts["futures"],
        num_forex=counts["forex"],
        num_cfds=counts["cfds"],
        open_symbols=list(positions.keys()),
        open_positions=[b.position for b in positions.values()],
        recent_trades=trades[-50:],
        recently_closed_symbols=recently_closed,
        peak_equity=peak_equity,
        daily_pnl=daily_pnl,
        weekly_pnl=0.0,
        consecutive_losses=consecutive_losses,
        last_loss_time=None,
    )
