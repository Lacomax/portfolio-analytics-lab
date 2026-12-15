#!/usr/bin/env python3
"""
Paper Trader V4 - Multi-Portfolio Comparison (Core-Based)

Refactored from V3 to use src/core/ for ALL trading logic:
- Position/Trade types from src.core.types
- Commission calculation from src.core.commission
- Exit logic from src.core.exit_engine
- Entry filters from src.core.entry_filters
- Position sizing from src.core.position_sizer
- Kelly criterion from src.core.kelly
- Symbol classification from src.core.symbol_classifier
- Trading config from src.core.trading_config

V3 remains untouched in production. V4 uses separate data files.

Portfolios: CONSERVATIVE, HYBRID, SMART, CARVER, MAX

Decomposed into src/paper_trading/ modules (Task #14):
  - constants.py: Infrastructure/operational constants
  - state_manager.py: State persistence (save/load/backup)
  - scanner.py: Market scanning, signal evaluation
  - entry_pipeline.py: Entry orchestration
  - exit_pipeline.py: Exit orchestration
  - portfolio.py: Portfolio mutable state container

This file is the thin orchestrator: __init__, run_cycle, run, and main().
"""

import argparse
import atexit
import logging
import os
import signal
import time
from collections.abc import Callable
from contextlib import nullcontext
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

try:
    import filelock

    FILE_LOCK_AVAILABLE = True
except ImportError:
    filelock = None  # type: ignore[assignment]
    FILE_LOCK_AVAILABLE = False

import pandas as pd

# Load .env for Telegram credentials
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).parent / ".env")
except ImportError:
    pass  # dotenv not installed, assume env vars are set

# Core imports
from src.calendar.trading_calendar import TradingCalendar
from src.config import get_config
from src.core import TradingConfig
from src.core.asset_class import AssetClass

if TYPE_CHECKING:
    from src.core.types import SignalDict
from src.market_data.hybrid_fetcher import HybridFetcher, get_hybrid_fetcher

# Paper trading module imports
from src.paper_trading.constants import (
    DECISIONS_FILE,
    HEARTBEAT_INTERVAL,
    KILL_SWITCH_FILE,
    KILL_SWITCH_SLEEP_SECONDS,
    LEVERAGED_ETFS,
    PRICE_CACHE_TTL,
    SIGNALS_FILE,
    STATE_FILE,
)
from src.paper_trading.constants import (
    reload_module_config as _reload_module_config,
)
from src.paper_trading.entry_pipeline import EntryPipeline
from src.paper_trading.exit_pipeline import ExitPipeline
from src.paper_trading.portfolio import Portfolio
from src.paper_trading.scanner import Scanner
from src.paper_trading.state_manager import StateManager
from src.persistence.trading_db import TradingDB
from src.regime.market_regime import MarketRegimeDetector, SectorRegimeDetector
from src.risk.circuit_breaker import BreakerTrip, CircuitBreakerManager
from src.signals.unified_scorer import UnifiedSignalScorer
from src.utils.automation import ConfigWatcher
from src.utils.pause_manager import clear_drawdown_override as _clear_dd_override
from src.utils.pause_manager import is_paused as _is_portfolio_paused
from src.utils.pause_manager import pause_portfolio as _pause_portfolio
from src.utils.pause_manager import should_override_halt as _should_override_halt
from src.utils.price_fetcher import PriceFetcher, get_price_fetcher
from src.utils.watchlist import load_validated_symbols

# =============================================================================
# LOGGING SETUP (v4 log file)
# =============================================================================

Path("logs").mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# Rotating file handler - v4 uses its own log file
_log_file = "logs/paper_trader_v4.log"
_log_max_bytes = 5 * 1024 * 1024  # 5MB default
_log_backup_count = 3
_log_cfg = None
try:
    _log_cfg = get_config()
    _log_max_bytes = _log_cfg.logging.max_size_mb * 1024 * 1024
    _log_backup_count = _log_cfg.logging.backup_count
except Exception as e:
    logging.warning("Config load failed, using defaults: %s", e)  # noqa: LOG015

file_handler = RotatingFileHandler(
    _log_file, maxBytes=_log_max_bytes, backupCount=_log_backup_count, encoding="utf-8"
)
# L-07: Optional structured JSON logging
_log_formatter: logging.Formatter
try:
    _json_enabled = _log_cfg.logging.json_format if _log_cfg is not None else False
except Exception:
    logging.debug("JSON logging config not available, using text format")  # noqa: LOG015
    _json_enabled = False
if _json_enabled:
    from src.utils.json_formatter import JsonFormatter

    _log_formatter = JsonFormatter()
else:
    _log_formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
file_handler.setFormatter(_log_formatter)
logging.getLogger().addHandler(file_handler)

# Module-level config for infrastructure settings
_cfg = get_config()

# ---------------------------------------------------------------------------
# IBC supervisor parameters
# ---------------------------------------------------------------------------
# When the IB connection has been down for more than IBC_RESTART_AFTER_S, the
# main loop sends RESTART to IBC's CommandServer (port 7462). This is the
# escape hatch for the recurring "Unrecognized Username or Password" auth
# dialog that locks TWS for 25+ minutes during IBKR's daily server reset.
#
# IBC_RESET_WINDOW_*_UTC defines the hours during which the IBKR auth server
# is itself unstable; sending RESTART then can cascade into the very dialog
# we are trying to escape, so the supervisor refuses to fire inside it.
#
# IBC_RESTART_COOLDOWN_S is anti-spam: each IBC RESTART takes ~30-60 s to
# re-login, and back-to-back restarts produce a worse outage than the
# original disconnect. Thirty minutes is roughly four scan cycles —
# enough to observe whether the previous RESTART recovered.
IBC_RESTART_AFTER_S: float = 300.0  # 5 min
IBC_RESTART_COOLDOWN_S: float = 1800.0  # 30 min
IBC_RESET_WINDOW_START_UTC = (6, 55)  # 06:55 UTC inclusive
IBC_RESET_WINDOW_END_UTC = (7, 20)  # 07:20 UTC exclusive

# ---------------------------------------------------------------------------
# IBC hard-kill fallback (escalation when soft RESTART fails)
# ---------------------------------------------------------------------------
# When the CommandServer-based RESTART path fails (timeout, or "ERROR
# RESTART already in progress") and the disconnect is still going, the
# only thing that recovers IBC is killing the JVM at the OS level and
# re-launching StartTWS.bat. Empirical signature, incident 2026-05-05
# 06:52-07:59 UTC: AWT modal dialog ("Unrecognized Username or Password",
# IbcAlpha/IBC #345) wedged the event thread, CommandServer refused
# subsequent RESTART commands, only manual click un-stuck it.
#
# IBC_HARDKILL_AFTER_S is intentionally longer than IBC_RESTART_AFTER_S
# so the soft path always gets at least one attempt first. With the
# default 5-min RESTART threshold + 30-min RESTART cooldown, a single
# soft attempt + this 15-min hard-kill threshold means hard-kill fires
# at ~T+15 min on the worst-case path (RESTART tries at T+5 and fails).
IBC_HARDKILL_AFTER_S: float = 900.0  # 15 min
IBC_HARDKILL_COOLDOWN_S: float = 3600.0  # 60 min — TWS startup is ~30-60 s


def _in_reset_window(now_utc: datetime) -> bool:
    """True when ``now_utc`` falls inside the IBKR auth-server reset window.

    The window is [06:55, 07:20) UTC (start inclusive, end exclusive). During
    this window the supervisor refuses to send IBC RESTART — the disconnect
    is most likely caused by IBKR rejecting cached credentials, and bouncing
    TWS makes it worse. We let the next scan cycle re-evaluate.
    """
    start_h, start_m = IBC_RESET_WINDOW_START_UTC
    end_h, end_m = IBC_RESET_WINDOW_END_UTC
    start_minutes = start_h * 60 + start_m
    end_minutes = end_h * 60 + end_m
    now_minutes = now_utc.hour * 60 + now_utc.minute
    return start_minutes <= now_minutes < end_minutes


def _ib_connection_transition(
    last_notified: str | None,
    currently_usable: bool,
) -> str | None:
    """Decide which IB-status Telegram alert to emit, given user's last
    known state and current connection usability.

    Args:
        last_notified: ``"connected"``, ``"disconnected"``, or ``None`` if
            the bot has not yet sent any IB-status alert this run.
        currently_usable: Whether the connection is healthy *right now* —
            evaluated via ``ensure_connected`` (which short-circuits on
            ``is_connection_alive`` during cooldown).

    Returns:
        ``"disconnected"`` if a DISCONNECTED Telegram should fire,
        ``"reconnected"`` if a RECONNECTED Telegram should fire, ``None``
        when the user's mental model already matches reality.

    The function exists to fix the 2026-05-03 incident where the previous
    logic (``was_connected = is_connected``, ``now_connected = ensure_connected()``)
    fired three false DISCONNECTED alerts while the connection was alive
    and never fired the matching RECONNECTED, because ``is_connected`` is
    status-based and only flips on actual disconnect events — not on
    cooldown-blocked reconnect attempts.
    """
    if last_notified is None:
        # First observation establishes baseline. Caller initialises
        # ``last_notified`` from current state without notifying.
        return None
    if last_notified == "connected" and not currently_usable:
        return "disconnected"
    if last_notified == "disconnected" and currently_usable:
        return "reconnected"
    return None


def _should_attempt_ibc_restart(
    *,
    connector: Any,
    now_ts: float,
    last_restart_ts: float,
    in_reset_window: bool,
) -> bool:
    """Decide whether to send RESTART to IBC's CommandServer this cycle.

    Returns True only when ALL of the following hold:

    1. The connector reports an active disconnect (``disconnect_duration_s``
       is not None) — when connected, there is nothing to recover.
    2. The disconnect has lasted >= ``IBC_RESTART_AFTER_S``.
    3. We are not inside the IBKR daily reset window.
    4. The cooldown since the last attempted RESTART has elapsed.

    The function is pure (no I/O) so the supervisor can unit-test the
    decision logic without spinning up a connector or a clock.
    """
    duration = connector.disconnect_duration_s
    if duration is None:
        return False
    if duration < IBC_RESTART_AFTER_S:
        return False
    if in_reset_window:
        return False
    return (now_ts - last_restart_ts) >= IBC_RESTART_COOLDOWN_S


def _should_attempt_hard_kill(
    *,
    connector: Any,
    now_ts: float,
    last_hardkill_ts: float,
    soft_restart_failures: int,
    in_reset_window: bool,
) -> bool:
    """Decide whether to escalate to ``hard_kill_and_relaunch`` this cycle.

    Hard-kill is the last-resort recovery for the case where IBC's
    CommandServer cannot accept or execute a RESTART command (typical
    signature: timeout or "ERROR RESTART already in progress" because
    the JVM is wedged on a Java AWT modal dialog).

    Returns True only when ALL of the following hold:

    1. The connector reports an active disconnect (``disconnect_duration_s``
       is not None).
    2. The disconnect has lasted >= ``IBC_HARDKILL_AFTER_S`` (longer than
       the soft RESTART threshold so the gentler path runs first).
    3. The soft RESTART path has already failed at least once
       (``soft_restart_failures >= 1``) — we never skip the gentle path.
    4. We are not inside the IBKR daily reset window (same gate as
       ``_should_attempt_ibc_restart``).
    5. The hard-kill cooldown has elapsed (60 min default — TWS takes
       ~30-60 s to come back, the rest is observation buffer).

    Pure helper for unit-testability (no I/O, no clock reads inside).
    """
    duration = connector.disconnect_duration_s
    if duration is None:
        return False
    if duration < IBC_HARDKILL_AFTER_S:
        return False
    if soft_restart_failures < 1:
        return False
    if in_reset_window:
        return False
    return (now_ts - last_hardkill_ts) >= IBC_HARDKILL_COOLDOWN_S


# Dispatch table for per-portfolio entry logic (replaces 95-line if/elif chain).
# "method": which can_enter_* to call on EntryPipeline
# "use_df": whether to pass df= kwarg to filter + enter_position
# "smart"/"carver": sizing flags — True/False or sentinel "crypto"/"stock" for HYBRID
_PORTFOLIO_ENTRY_CONFIG: dict[str, dict[str, Any]] = {
    "conservative": {
        "method": "can_enter_conservative",
        "use_df": False,
        "smart": False,
        "carver": False,
    },
    "hybrid": {
        "method": "can_enter_hybrid",
        "use_df": True,
        "smart": False,
        "carver": True,
    },
    "smart": {
        "method": "can_enter_smart",
        "use_df": True,
        "smart": True,
        "carver": False,
    },
    "carver": {
        "method": "can_enter_carver",
        "use_df": False,
        "smart": False,
        "carver": True,
    },
    "max": {"method": "can_enter_max", "use_df": True, "smart": False, "carver": True},
}


def _should_init_ib(config: TradingConfig, portfolio_names: list[str]) -> bool:
    """Check if any portfolio requires IB executor.

    Returns True if ib_executor_enabled is True AND at least one portfolio
    has executor set to 'ib' or 'both'.
    """
    if not config.ib_executor_enabled:
        return False
    return any(config.get_executor(p) in ("ib", "both") for p in portfolio_names)


def _connect_ib_with_backoff(
    *,
    host: str,
    port: int,
    client_id: int,
    logger: logging.Logger,
    max_wait_sec: int = 600,
    sleep_fn: Callable[[float], None] | None = None,
) -> tuple[Any, int, int]:
    """Connect to IB with exponential backoff. Returns (connector, attempts, elapsed).

    Connector is None when all retry budget is exhausted.

    Backoff schedule: 5s, 10s, 20s, 40s, then 60s cap. Total budget defaults
    to 10 minutes. Handles cold-start race when TWS GUI loads before its API
    socket is ready (login + market data subs + secdef cache can take 2-5
    minutes on a cold restart). Without this loop, the daemon would abandon
    after IBKRConnector's internal 5-round attempt (~2 minutes) and run
    paper-only until manual restart.

    Args:
        host: IB API host (typically 127.0.0.1).
        port: IB API port (7497 paper, 7496 live).
        client_id: client_id to advertise.
        logger: logger for retry messages.
        max_wait_sec: total seconds before abandoning. Default 600 (10 min).
        sleep_fn: injected sleep function; defaults to time.sleep. Use a noop
            in tests to avoid real waits.

    Returns:
        (connector_or_None, attempts_made, elapsed_seconds).
    """
    from src.ibkr.connector import IBKRConnector
    from src.utils.system_probe import categorize_failure, probe_summary

    # Pre-flight probe: surface the system state that the connect call
    # would otherwise hide. A "ConnectionRefusedError" with no further
    # context is ambiguous (TWS dead? port firewalled? network down?);
    # the probe answers the "what is broken" question up front so the
    # log carries that into incident triage. See feedback memory
    # `feedback_ibc_supervisor_startup_gap.md` for the 2026-05-15
    # ~7h outage this addresses.
    logger.info("IB pre-connect probe: %s", probe_summary(host, port))

    sleep = sleep_fn if sleep_fn is not None else time.sleep
    elapsed = 0
    attempt = 0
    connector: Any = None
    while elapsed < max_wait_sec:
        attempt += 1
        connector = IBKRConnector(host=host, port=port, client_id=client_id)
        if connector.connect():
            logger.info("IB connected on attempt %d (after %ds)", attempt, elapsed)
            return connector, attempt, elapsed
        # Backoff schedule: 5, 10, 20, 40, then cap at 60
        backoff = min(5 * (2 ** (attempt - 1)), 60)
        # Don't sleep past the budget
        backoff = min(backoff, max_wait_sec - elapsed)
        if backoff <= 0:
            break
        logger.info(
            "IB connect attempt %d failed; retrying in %ds (elapsed=%ds, budget=%ds)",
            attempt,
            backoff,
            elapsed,
            max_wait_sec,
        )
        sleep(backoff)
        elapsed += backoff
    # Post-failure diagnostic: re-probe so the "abandoned" log line
    # captures the exact end state. ``categorize_failure`` boils the
    # state into one of PROCESS_CRASH / API_NOT_READY / UPLINK_LOSS /
    # OK / UNKNOWN — grep-friendly for incident review.
    logger.warning(
        "IB connection ABANDONED after %d attempts (%ds). category=%s state=%s — "
        "_ib_executor will be None until cold-start retry or daemon restart",
        attempt,
        elapsed,
        categorize_failure(host, port),
        probe_summary(host, port),
    )
    return None, attempt, elapsed


def _open_trading_db() -> Any:
    """Open ``data/trading.db`` for the production paper_trader_v4 daemon.

    Returns ``None`` when the file does not yet exist (pre-cutover
    environments) so PaperTraderV4 falls back to the legacy JSON path.

    This is the wiring point that connects v3.135.0's V4-DB integration
    (StateManager.load_state / save_state DB branch + reconcile invariants)
    to the production daemon. Without this, ``PaperTraderV4()`` defaults
    ``trading_db=None`` and the entire DB integration sits dormant — the
    cause of the "DB zombie post-cutover" pattern observed 2026-04-27/28.
    """
    from src.persistence.trading_db import TradingDB

    db_path = Path("data/trading.db")
    if not db_path.exists():
        return None
    return TradingDB(path=db_path)


# =============================================================================
# PAPER TRADER V4 CLASS (Thin Orchestrator)
# =============================================================================


class PaperTraderV4:
    """Paper trader using src/core/ for all trading logic.

    Key difference from V3: all trading math (commission, exits, entry filters,
    position sizing, Kelly) is delegated to src.core modules. V4 only handles
    I/O, orchestration, and side effects (notifications, logging, state).

    Composed of extracted modules:
      - StateManager: save/load/backup/heartbeat/cleanup
      - Scanner: market scanning, signal evaluation, data fetching
      - EntryPipeline: entry orchestration (I/O checks + core filters)
      - ExitPipeline: exit orchestration (position updates, exits)
    """

    def __init__(  # noqa: PLR0917
        self,
        initial_capital: float = 10000.0,
        config: TradingConfig | None = None,
        strategy: UnifiedSignalScorer | None = None,
        notifier: "TelegramNotifier | None" = None,
        logger_instance: logging.Logger | None = None,
        data_fetcher: HybridFetcher | None = None,
        price_fetcher: PriceFetcher | None = None,
        regime_detector: MarketRegimeDetector | None = None,
        sector_regime: SectorRegimeDetector | None = None,
        calendar: TradingCalendar | None = None,
        circuit_breaker: CircuitBreakerManager | None = None,
        trading_db: TradingDB | None = None,
    ):
        """Initialize PaperTraderV4.

        All dependencies use constructor injection with sensible defaults.
        This improves testability by allowing mocks to be passed in tests.

        Args:
            initial_capital: Starting capital per portfolio
            config: TradingConfig instance (loads from config.yaml if None)
            strategy: Signal scoring strategy (defaults to UnifiedSignalScorer)
            notifier: Telegram notifier (defaults to TelegramNotifier)
            logger_instance: Logger for this trader (defaults to module logger)
            data_fetcher: HybridFetcher for market data (defaults to singleton)
            price_fetcher: PriceFetcher for price lookups (defaults to singleton)
            regime_detector: Market regime detector (defaults to new instance)
            sector_regime: Sector regime detector (defaults to new instance)
            calendar: Trading calendar (defaults to new instance)
            circuit_breaker: Circuit breaker manager (defaults to new instance)
        """
        # Dependency injection with defaults
        self.config = config or TradingConfig.from_config_yaml()
        self._logger = logger_instance or logger
        self._db = trading_db

        self.initial_capital = initial_capital

        # V4 state files (separate from v3). Heartbeat is StateStore-backed
        # via src.utils.heartbeats.write_heartbeat("paper_v4", ...) — no
        # filesystem path is needed at this layer.
        self.state_file = STATE_FILE
        self.decisions_file = DECISIONS_FILE
        self.signals_file = SIGNALS_FILE

        # 5 portfolios (CON, HYB, SMART, CARVER, MAX)
        self.portfolios: dict[str, Portfolio] = {
            "conservative": Portfolio(
                "CONSERVATIVE", initial_capital, leveraged_etfs=LEVERAGED_ETFS
            ),
            "hybrid": Portfolio("HYBRID", initial_capital, leveraged_etfs=LEVERAGED_ETFS),
            "smart": Portfolio("SMART", initial_capital, leveraged_etfs=LEVERAGED_ETFS),
            "carver": Portfolio("CARVER", initial_capital, leveraged_etfs=LEVERAGED_ETFS),
            "max": Portfolio("MAX", initial_capital, leveraged_etfs=LEVERAGED_ETFS),
        }

        # Shared components
        self.strategy = strategy or UnifiedSignalScorer()
        self.regime_detector = regime_detector or MarketRegimeDetector()
        self.sector_regime = sector_regime or SectorRegimeDetector()
        self.calendar = calendar or TradingCalendar()

        # Load validated symbols
        self.validated_symbols = self._load_validated_symbols()

        # Telegram notifier
        self.telegram = notifier or TelegramNotifier()

        # State
        self.last_scan_time: datetime | None = None
        self.last_scan_total = 0
        self.last_regime_check: datetime | None = None
        self.current_regime = "UNKNOWN"
        self.current_vix = 0.0
        self.crypto_regime = "UNKNOWN"
        self.scan_count = 0
        self.max_consecutive_errors = 5
        self._last_ib_reconciliation: datetime | None = None

        # Close requests are read from data/close_requests.json by exit_pipeline

        # Use shared thread-safe price fetcher
        self._price_fetcher: PriceFetcher = price_fetcher or get_price_fetcher(PRICE_CACHE_TTL)

        # Hybrid data fetcher
        self._data_fetcher: HybridFetcher = data_fetcher or get_hybrid_fetcher()
        self._logger.info("Data source: %s", self._data_fetcher)

        # --- Composed modules ---

        # State Manager (Phase 5)
        self._state_manager = StateManager(
            state_file=STATE_FILE,
            decisions_file=DECISIONS_FILE,
            signals_file=SIGNALS_FILE,
            logger_instance=self._logger,
            trading_db=self._db,
        )

        # Scanner (Phase 2)
        self._scanner = Scanner(
            config=self.config,
            strategy=self.strategy,
            data_fetcher=self._data_fetcher,
            price_fetcher=self._price_fetcher,
            calendar=self.calendar,
            sector_regime=self.sector_regime,
            validated_symbols=self.validated_symbols,
            portfolios=self.portfolios,
            state_manager=self._state_manager,
            logger_instance=self._logger,
        )

        # Load previous state
        metadata = self._state_manager.load_state(
            portfolios=self.portfolios,
            initial_capital=initial_capital,
        )
        self.scan_count = metadata["scan_count"]
        self.current_regime = metadata["current_regime"]
        self.crypto_regime = metadata["crypto_regime"]
        self.current_vix = metadata["current_vix"]

        # Circuit breaker manager
        if circuit_breaker is not None:
            self.circuit_breaker = circuit_breaker
        else:
            cb_config = _cfg.circuit_breakers
            cb_state_file = Path(__file__).parent / "data" / "circuit_breaker_state.json"
            self.circuit_breaker = CircuitBreakerManager(
                config=cb_config,
                initial_capital=initial_capital,
                state_file=cb_state_file,
                on_trip=self._on_circuit_breaker_trip,
            )

        # Entry Pipeline (Phase 3)
        self._entry_pipeline = EntryPipeline(
            config=self.config,
            scanner=self._scanner,
            calendar=self.calendar,
            sector_regime=self.sector_regime,
            circuit_breaker=self.circuit_breaker,
            state_manager=self._state_manager,
            get_vix_adjustment=self._get_vix_adjustment,
            get_transition_state=self._get_transition_state,
            current_vix_getter=lambda: self.current_vix,
            current_regime_getter=lambda: self.current_regime,
            logger_instance=self._logger,
        )

        # Exit Pipeline (Phase 4)
        self._exit_pipeline = ExitPipeline(
            config=self.config,
            scanner=self._scanner,
            calendar=self.calendar,
            entry_pipeline=self._entry_pipeline,
            state_manager=self._state_manager,
            portfolios=self.portfolios,
            logger_instance=self._logger,
            current_vix_getter=lambda: self.current_vix,
        )

        cb_enabled = (
            self.circuit_breaker.config.enabled if hasattr(self.circuit_breaker, "config") else True
        )
        self._logger.info(
            "PaperTraderV4 initialized with $%s per portfolio (core-based)",
            f"{initial_capital:,.2f}",
        )
        self._logger.info("Loaded %s validated symbols", len(self.validated_symbols))
        self._logger.info("Circuit breakers: %s", "enabled" if cb_enabled else "disabled")

        # Executor dispatch (unified executor support)
        self._ib_executor: Any = None
        self._ib_configured = _should_init_ib(self.config, list(self.portfolios.keys()))
        if self._ib_configured:
            self._init_ib_connection()

        # IBC supervisor — Unix timestamp of the last IBC RESTART attempt.
        # Re-zeroed on process start; the cooldown only protects the running
        # process. After an actual IBC RESTART, TWS comes back fresh and the
        # bot reconnects on the next cycle.
        self._last_ibc_restart_ts: float = 0.0

        # IBC supervisor — escalation state for the hard-kill fallback.
        # `_ibc_softrestart_failures` increments each time `restart_ibc()`
        # returns False; reset to 0 on a successful soft RESTART or after
        # a successful reconnect (handled in run_cycle). `_last_hardkill_ts`
        # gates the hard-kill cooldown.
        self._ibc_softrestart_failures: int = 0
        self._last_hardkill_ts: float = 0.0

        # IB-status notification state-tracker. ``None`` until the first
        # cycle establishes a baseline; after that it stays in sync with
        # what the user has been told. Drives `_ib_connection_transition`.
        self._ib_last_notified_state: str | None = None

        # V4-DB reconciliation counters + startup check (spec §7.2)
        self._cycles_since_reconcile = 0
        self._reconcile_interval_cycles = 12
        if self._db is not None:
            self._reconcile_startup()

        # Cold-start retry — closes the gap documented in feedback memory
        # `feedback_ibc_supervisor_startup_gap.md`. When `_init_ib_connection`
        # exhausts its 10-min budget at boot (TWS not up yet, network down,
        # API still warming) the daemon would otherwise stay paper-only
        # FOREVER until human restart. We retry every
        # `_ib_retry_interval_s` wall-clock seconds so a temporary
        # boot-time problem heals itself in ~5 min regardless of how
        # slow the scan cycle currently is (cycle 1 post-restart can
        # take >10 min on a cold cache — the original cycle-count
        # threshold made that case worst-case ~30 min to recover).
        self._ib_retry_interval_s: float = 300.0
        self._last_ib_retry_attempt_ts: float = time.time()
        # Track first retry time so the warning log makes the impact
        # ("still disabled, X minutes elapsed") visible to incident triage.
        self._ib_disabled_since_ts: float | None = None
        if self._ib_executor is None and _should_init_ib(self.config, list(self.portfolios.keys())):
            self._ib_disabled_since_ts = time.time()

        # IB disconnect history (UTC unix timestamps) — fed by run_cycle
        # transitions. Used by `_write_heartbeat` to surface a 24h
        # disconnect count + last event so Telegram /status and the
        # dashboard can show the stability trend without parsing logs.
        # Sliding 24h window: anything older is discarded at write time.
        self._ib_disconnect_history: list[float] = []
        self._ib_last_disconnect_ts: float | None = None
        self._ib_last_reconnect_ts: float | None = None
        # Cumulative downtime seconds today (UTC day). Reset on day rollover
        # so /status can show "down 12 min today" rather than the lifetime
        # value which is meaningless for daily review.
        self._ib_downtime_today_s: float = 0.0
        self._ib_downtime_day: str | None = None

    def _init_ib_connection(self) -> None:
        """Initialize IB connection for portfolios with executor: both/ib.

        Uses exponential backoff (up to 10 min) to absorb the cold-start race
        when TWS API server is not yet ready. See _connect_ib_with_backoff.
        """
        try:
            from src.ib_live.ib_executor import IBExecutor

            connector, _, _ = _connect_ib_with_backoff(
                host=self.config.ib_executor_host,
                port=self.config.ib_executor_port,
                client_id=self.config.ib_executor_client_id,
                logger=self._logger,
            )
            if connector is None:
                return  # Helper already logged the abandonment

            self._ib_executor = IBExecutor(
                connector=connector,
                order_manager=None,  # Will be set up in Phase 2
                order_monitor=None,  # Will be set up in Phase 2
                contract_cache={},
                config=self.config,
                portfolio_name="",  # Set per-entry
                dry_run=self.config.ib_executor_dry_run,
                notify_fn=self.telegram.send,
            )
            self._logger.info(
                "IB executor initialized (host=%s, port=%d)",
                self.config.ib_executor_host,
                self.config.ib_executor_port,
            )
            # Wire IB executor into exit pipeline for IB-backed exits
            self._exit_pipeline._ib_executor = self._ib_executor

            # Reconcile IB positions against paper state
            try:
                from src.ib_live.helpers import ib_symbol_to_yahoo

                ib_positions: dict[str, dict[str, Any]] = {}
                for ib_pos in connector.ib.positions():
                    ib_sym = ib_pos.contract.symbol
                    pos_data = {
                        "shares": float(ib_pos.position),
                        "avg_cost": float(ib_pos.avgCost),
                    }
                    yahoo_sym = ib_symbol_to_yahoo(
                        ib_sym, pos_data, self.validated_symbols, self._logger
                    )
                    key = yahoo_sym or ib_sym
                    ib_positions[key] = pos_data

                from src.ib_live.reconciler import reconcile_positions

                reconciled_any = False
                all_orphans: list[tuple[str, str]] = []  # (symbol, portfolio)
                for pname, portfolio in self.portfolios.items():
                    if self.config.get_executor(pname.upper()) in ("ib", "both"):
                        # Include ALL positions (not just ib_execution ones)
                        # to handle serialization loss from v3.103.0 bug
                        ib_backed = dict(portfolio.positions)
                        actions = reconcile_positions(ib_backed, ib_positions)
                        for action in actions:
                            self._logger.info(
                                "Reconcile [%s] %s: %s — %s",
                                pname,
                                action.symbol,
                                action.action,
                                action.details,
                            )
                            if action.action == "ORPHAN_IB":
                                all_orphans.append((action.symbol, pname))
                            # IB closed offline — close paper position to match
                            if action.action == "CLOSE_PAPER":
                                pos = portfolio.positions.get(action.symbol)
                                if pos:
                                    self._exit_pipeline.exit_position(
                                        portfolio,
                                        action.symbol,
                                        "RECONCILE_CLOSE",
                                        exit_price_override=pos.current_price or pos.entry_price,
                                    )
                                    reconciled_any = True
                                    self._logger.info(
                                        "CLOSE_PAPER: closed %s [%s] (IB position gone)",
                                        action.symbol,
                                        pname,
                                    )
                            # Restore ib_execution for SYNC'd positions that lost it
                            if action.action == "SYNC" and action.symbol in portfolio.positions:
                                pos = portfolio.positions[action.symbol]
                                if pos.ib_execution is None:
                                    ib_data = ib_positions.get(action.symbol, {})
                                    # Use paper entry_price for reconciled fill estimate.
                                    # IB avg_cost is unreliable: includes multiplier for futures
                                    # (bug #51: M2K 2523*5=12646) and is in local currency for
                                    # international stocks (bug #14: SHEL.L in GBp not USD).
                                    # Real IB fills are captured from avgFillPrice in _execute_entry.
                                    pos.ib_execution = {
                                        "fill_price": pos.entry_price,
                                        "fill_shares": int(ib_data.get("shares", 0)),
                                        "status": "OPEN",
                                        "order_ids": {},
                                        "reconciled": True,
                                    }
                                    reconciled_any = True
                                    self._logger.info(
                                        "Restored ib_execution for %s [%s] "
                                        "(avg_cost=%.2f, shares=%d)",
                                        action.symbol,
                                        pname,
                                        ib_data.get("avg_cost", 0),
                                        int(ib_data.get("shares", 0)),
                                    )
                if reconciled_any:
                    self.save_state()
                    self._logger.info("Saved restored ib_execution data to disk")

                # Auto-queue orphan IB positions for close + Telegram alert
                if all_orphans:
                    # Deduplicate: same IB position appears as orphan in each portfolio
                    seen: set[str] = set()
                    orphan_close_reqs: list[dict[str, Any]] = []
                    lines = ["<b>IB ORPHAN POSITIONS</b>\n"]
                    lines.append("Positions in TWS not tracked by paper trader:")
                    for sym, _pname in all_orphans:
                        if sym in seen:
                            continue
                        seen.add(sym)
                        ib_data = ib_positions.get(sym, {})
                        shares = ib_data.get("shares", "?")
                        avg = ib_data.get("avg_cost", 0)
                        lines.append(f"  {sym}: {shares} shares @ {avg:.2f}")
                        # Auto-queue close request (Bug #180)
                        from src.core.symbol_registry import parse_symbol

                        try:
                            ib_sym = parse_symbol(sym).get("symbol", sym)
                        except Exception:
                            ib_sym = sym.split(".")[0].split("-")[0]
                        orphan_close_reqs.append(
                            {
                                "symbol": ib_sym,
                                "shares": float(shares) if isinstance(shares, (int, float)) else 0,
                                "requested_at": datetime.now(tz=UTC).isoformat(),
                                "reason": "DEFERRED_ORPHAN",
                                "retry_count": 0,
                            }
                        )
                    lines.append("\nAuto-closing orphans when markets open.")
                    self.telegram.send("\n".join(lines))

                    # Write close requests (dedup by symbol inside append_ib_close_requests)
                    if orphan_close_reqs:
                        from src.utils.close_queue import append_ib_close_requests

                        append_ib_close_requests(orphan_close_reqs)
                        self._logger.info(
                            "Auto-queued %d orphan close requests", len(orphan_close_reqs)
                        )
            except Exception as e:
                self._logger.warning("IB reconciliation failed: %s", e)

        except ImportError:
            self._logger.info("IB modules not available -- IB executor disabled")
        except Exception as e:
            self._logger.error("Failed to init IB executor: %s", e, exc_info=True)
            self._ib_executor = None

    def _maybe_retry_ib_init(self, in_reset_window: bool) -> None:
        """Periodic cold-start retry for ``_init_ib_connection``.

        Called from ``run_cycle`` every cycle. When the boot-time
        ``_init_ib_connection`` exhausted its budget (TWS not running
        yet, network glitch, etc.) the daemon would otherwise stay
        paper-only forever — see ``feedback_ibc_supervisor_startup_gap``.
        This method retries every ``_ib_retry_interval_s`` wall-clock
        seconds until success.

        Wall-clock — not cycle count — because cycle 1 post-restart
        regularly takes 10+ min with cold caches (full universe scan,
        sector regime fetch, correlation pre-fetch). A cycle-count
        threshold of 10 made the worst case ~30 min to first retry;
        a 5-min wall-clock floor is bounded regardless.

        Skipped when ``in_reset_window`` is True (IBKR auth-server reset
        06:55-07:20 UTC) to avoid triggering the "Unrecognized Username
        or Password" wedge from issue #345. Also skipped when the
        config no longer requests IB execution (operator disabled it
        after boot via Telegram or config reload).
        """
        if self._ib_executor is not None:
            # Healthy — clear the disabled marker so the heartbeat
            # stops reporting a cold-start gap. The retry-timestamp
            # stays untouched (irrelevant once executor exists).
            self._ib_disabled_since_ts = None
            return
        if in_reset_window:
            return
        if not _should_init_ib(self.config, list(self.portfolios.keys())):
            return
        now = time.time()
        if now - self._last_ib_retry_attempt_ts < self._ib_retry_interval_s:
            return

        from src.utils.system_probe import categorize_failure, probe_summary

        disabled_minutes = (
            int((now - self._ib_disabled_since_ts) / 60.0)
            if self._ib_disabled_since_ts is not None
            else 0
        )
        category = categorize_failure(self.config.ib_executor_host, self.config.ib_executor_port)
        self._logger.warning(
            "IB executor disabled for %d min — retrying init (category=%s, %s)",
            disabled_minutes,
            category,
            probe_summary(self.config.ib_executor_host, self.config.ib_executor_port),
        )
        # Stamp the attempt BEFORE running init so a partial / slow
        # _connect_ib_with_backoff doesn't lock us out of the next
        # retry slot. ``_init_ib_connection`` itself can take up to
        # 10 min (its own internal budget).
        self._last_ib_retry_attempt_ts = now
        self._init_ib_connection()
        if self._ib_executor is not None:
            self._logger.info(
                "IB executor recovered via cold-start retry (after %d min)", disabled_minutes
            )
            self.telegram.send(
                f"<b>IB RECONNECTED</b>\n\nCold-start retry succeeded after {disabled_minutes} min."
            )
            self._ib_disabled_since_ts = None
            # Reset the notification baseline so the supervisor block
            # doesn't immediately fire a phantom DISCONNECTED on the
            # next cycle (state-tracker still holds the boot baseline).
            self._ib_last_notified_state = "connected"

    def _load_validated_symbols(self) -> dict[str, str]:
        """Load validated symbols with their timeframes (crypto excluded)."""
        return load_validated_symbols(skip_crypto=True)

    # -------------------------------------------------------------------------
    # V4-DB reconciliation (spec §7.2)
    # -------------------------------------------------------------------------

    def _reconcile_startup(self) -> None:
        """Run all three reconciliation checks on startup. Fail-closed on drift."""
        assert self._db is not None
        drifts = self._db.reconcile.check_cash_invariant()  # raises ReconciliationError on drift
        self._db.reconcile.check_position_invariant()
        self._db.reconcile.check_trade_linkage()
        self._logger.info(
            "V4-DB startup reconcile OK. Drifts: %s",
            {k: f"{v:+.4f}" for k, v in drifts.items()},
        )

    def _reconcile_periodic(self) -> None:
        """Called every N scan cycles from run(). Halts daemon on drift."""
        if self._db is None:
            return
        self._cycles_since_reconcile += 1
        if self._cycles_since_reconcile < self._reconcile_interval_cycles:
            return
        self._db.reconcile.check_cash_invariant()
        self._db.reconcile.check_position_invariant()
        self._db.reconcile.check_trade_linkage()
        self._cycles_since_reconcile = 0

    def _on_circuit_breaker_trip(self, trip: BreakerTrip) -> None:
        """Callback when a circuit breaker trips. Sends Telegram notification."""
        breaker_names = {
            "DAILY_LOSS": "Daily Loss Limit",
            "WEEKLY_LOSS": "Weekly Loss Limit",
            "MAX_DRAWDOWN": "Max Drawdown",
            "VIX_HALT": "VIX Fear Level",
            "PORTFOLIO_HEAT": "Portfolio Heat",
        }
        breaker_name = breaker_names.get(trip.breaker_type.name, trip.breaker_type.name)

        resume_str = ""
        if trip.resume_time:
            time_diff = trip.resume_time - datetime.now(tz=UTC)
            hours = int(time_diff.total_seconds() // 3600)
            mins = int((time_diff.total_seconds() % 3600) // 60)
            if hours > 0:
                resume_str = (
                    f"\nResumes: {trip.resume_time.strftime('%Y-%m-%d %H:%M')} ({hours}h {mins}m)"
                )
            else:
                resume_str = f"\nResumes: {trip.resume_time.strftime('%H:%M')} ({mins}m)"

        self.telegram.send(
            f"<b>CIRCUIT BREAKER TRIPPED</b>\n\n"
            f"Type: {breaker_name}\n"
            f"Value: {trip.value:.2f}%\n"
            f"Threshold: {trip.threshold:.2f}%\n"
            f"Message: {trip.message}"
            f"{resume_str}"
        )
        self._logger.warning(
            "Circuit breaker tripped: %s - %s", trip.breaker_type.name, trip.message
        )

    def _on_ib_orphan(self, order_id: int, symbol: str, reason: str) -> None:
        """Handle IB orphaned/filled orders -- sync to paper positions."""
        if "Filled" in reason and self._ib_executor is not None:
            for portfolio in self.portfolios.values():
                if symbol in portfolio.positions:
                    pos = portfolio.positions[symbol]
                    self._ib_executor.on_bracket_filled(
                        symbol,
                        pos.current_price or pos.entry_price,
                        reason,
                        portfolio.positions,
                    )
                    break
        self._logger.info("IB orphan event: order=%d symbol=%s reason=%s", order_id, symbol, reason)

    def _on_ib_error(self, *args: object) -> None:
        """Handle IB error events."""
        self._logger.warning("IB error: %s", args)

    def _maybe_restart_ibc_via_command_server(self) -> None:
        """Escalate to IBC RESTART when the API has been disconnected too long.

        ``ensure_connected`` handles the common case (transient drop, server
        reset cooldown). When it fails for more than ``IBC_RESTART_AFTER_S``
        the most likely cause is TWS sitting on the "Unrecognized Username
        or Password" dialog after IBKR's auth-server reset — IBC has no
        handler for that dialog and only an external RESTART recovers it.
        """
        if self._ib_executor is None:
            return
        connector = getattr(self._ib_executor, "_connector", None)
        if connector is None:
            return

        now_utc = datetime.now(tz=UTC)
        if not _should_attempt_ibc_restart(
            connector=connector,
            now_ts=time.time(),
            last_restart_ts=self._last_ibc_restart_ts,
            in_reset_window=_in_reset_window(now_utc),
        ):
            return

        from src.utils.ibc_command import restart_ibc

        duration = connector.disconnect_duration_s or 0.0
        self._logger.warning(
            "[IBC SUPERVISOR] IB disconnected for %.0fs — sending RESTART to IBC", duration
        )
        ok, msg = restart_ibc()
        self._last_ibc_restart_ts = time.time()

        if ok:
            self._logger.info("[IBC SUPERVISOR] RESTART accepted: %s", msg)
            # Soft path worked → reset the failure counter so the next
            # outage starts a fresh escalation budget.
            self._ibc_softrestart_failures = 0
            self.telegram.send(
                f"<b>IBC RESTART triggered</b>\n\n"
                f"IB disconnected for {duration / 60:.1f} min — bot sent RESTART to IBC.\n"
                f"Response: <code>{msg}</code>\n"
                f"TWS will be back in ~30-60 s; bot reconnects on next cycle."
            )
        else:
            self._logger.error("[IBC SUPERVISOR] RESTART failed: %s", msg)
            self._ibc_softrestart_failures += 1
            self.telegram.send(
                f"<b>IBC RESTART FAILED</b>\n\n"
                f"IB disconnected for {duration / 60:.1f} min, but IBC CommandServer "
                f"did not accept the restart.\nReason: <code>{msg}</code>\n"
                f"Hard-kill fallback will fire if disconnect lasts "
                f">{IBC_HARDKILL_AFTER_S / 60:.0f} min."
            )

    def _maybe_hard_kill_ibc(self) -> None:
        """Escalate to OS-level kill when soft RESTART has failed.

        Last-resort recovery for the case where IBC's CommandServer cannot
        accept or execute a RESTART (timeout, or "ERROR RESTART already in
        progress"). Trigger conditions live in ``_should_attempt_hard_kill``;
        the actual kill+relaunch lives in ``src.utils.ibc_hardkill``.
        """
        if self._ib_executor is None:
            return
        connector = getattr(self._ib_executor, "_connector", None)
        if connector is None:
            return

        now_utc = datetime.now(tz=UTC)
        if not _should_attempt_hard_kill(
            connector=connector,
            now_ts=time.time(),
            last_hardkill_ts=self._last_hardkill_ts,
            soft_restart_failures=self._ibc_softrestart_failures,
            in_reset_window=_in_reset_window(now_utc),
        ):
            return

        from src.utils.ibc_hardkill import hard_kill_and_relaunch

        duration = connector.disconnect_duration_s or 0.0
        self._logger.error(
            "[IBC SUPERVISOR] IB disconnected for %.0fs and soft RESTART failed %dx — "
            "escalating to hard-kill",
            duration,
            self._ibc_softrestart_failures,
        )
        ok, killed, msg = hard_kill_and_relaunch()
        self._last_hardkill_ts = time.time()
        # Reset soft-restart counter regardless of outcome — this is a
        # reset of the escalation ladder, not a sign of soft success.
        self._ibc_softrestart_failures = 0

        if ok:
            self._logger.warning("[IBC SUPERVISOR] HARD-KILL succeeded: %s", msg)
            self.telegram.send(
                f"<b>IBC HARD-KILL triggered</b>\n\n"
                f"IB disconnected for {duration / 60:.1f} min and soft RESTART "
                f"failed.\n"
                f"Bot killed {killed} TWS/IBC process(es) and re-launched IBC.\n"
                f"TWS will come back in ~30-60 s."
            )
        else:
            self._logger.critical("[IBC SUPERVISOR] HARD-KILL failed: %s", msg)
            self.telegram.send(
                f"<b>IBC HARD-KILL FAILED</b>\n\n"
                f"IB disconnected for {duration / 60:.1f} min, soft RESTART "
                f"failed, hard-kill could not recover.\n"
                f"Reason: <code>{msg}</code>\n"
                f"<b>MANUAL INTERVENTION REQUIRED.</b>"
            )

    # =========================================================================
    # DELEGATED METHODS (backward compatibility)
    # =========================================================================

    def save_state(self, max_retries: int = 3) -> bool:
        """Save state - delegates to StateManager."""
        return self._state_manager.save_state(
            portfolios=self.portfolios,
            scan_count=self.scan_count,
            current_regime=self.current_regime,
            crypto_regime=self.crypto_regime,
            current_vix=self.current_vix,
            last_scan_time=self.last_scan_time,
            max_retries=max_retries,
            ib_executor=self._ib_executor,
        )

    def _log_decision(
        self,
        decision_type: str,
        portfolio_name: str,
        symbol: str,
        reason: str = "",
        details: dict[str, Any] | None = None,
    ) -> None:
        """Log a trading decision - delegates to StateManager."""
        self._state_manager.log_decision(
            decision_type=decision_type,
            portfolio_name=portfolio_name,
            symbol=symbol,
            reason=reason,
            details=details,
        )

    def _compute_ib_metrics(self) -> dict[str, Any]:
        """Snapshot IB connection metrics for the enriched heartbeat.

        Maintains the 24h sliding window of disconnect timestamps and a
        per-UTC-day downtime counter so the dashboard can show
        "disconnects today" / "downtime today" trends without parsing
        logs. The cheapest part of the snapshot (system probe) is
        skipped if psutil is unavailable so the heartbeat never breaks.

        Returns a dict that is merged into ``data["ib_executor"]`` by
        ``StateManager.write_heartbeat``. ``None`` fields render as
        JSON ``null`` (consumers must treat absence as "no event yet"
        rather than "0").
        """
        now_ts = time.time()
        cutoff_24h = now_ts - 86_400.0
        # Trim the sliding window in place — bounded by ~hundreds of
        # entries even on a pathologically flapping day.
        self._ib_disconnect_history = [ts for ts in self._ib_disconnect_history if ts >= cutoff_24h]
        # Day-rollover guard: reset the downtime counter at UTC midnight
        # so /status reflects today's stability, not lifetime drift.
        today_utc = datetime.now(tz=UTC).strftime("%Y-%m-%d")
        if self._ib_downtime_day != today_utc:
            self._ib_downtime_today_s = 0.0
            self._ib_downtime_day = today_utc

        last_disc_iso: str | None = None
        if self._ib_last_disconnect_ts is not None:
            last_disc_iso = datetime.fromtimestamp(self._ib_last_disconnect_ts, tz=UTC).isoformat()
        last_reco_iso: str | None = None
        if self._ib_last_reconnect_ts is not None:
            last_reco_iso = datetime.fromtimestamp(self._ib_last_reconnect_ts, tz=UTC).isoformat()
        disabled_since_iso: str | None = None
        if self._ib_disabled_since_ts is not None and self._ib_executor is None:
            disabled_since_iso = datetime.fromtimestamp(
                self._ib_disabled_since_ts, tz=UTC
            ).isoformat()

        # Probe is cheap (~1 ms on the local socket + a single
        # psutil pass) but defensively guarded — heartbeat write must
        # never fail because the probe had a bad day.
        tws_pid: int | None = None
        port_open: bool | None = None
        try:
            from src.utils.system_probe import probe_full

            probe = probe_full(self.config.ib_executor_host, self.config.ib_executor_port)
            tws_pid = probe.tws_pid
            port_open = probe.port_open
        except Exception:
            self._logger.debug("IB heartbeat probe failed", exc_info=True)

        # Auto-capture IB baseline NLV the first time we see a valid
        # broker reading. The baseline lets /status compute
        # ``Tot_IB = Eq - baseline`` so the IB column satisfies the
        # same ``Eq = initial + Tot`` invariant the paper portfolios
        # do. Idempotent — subsequent calls return the existing value
        # and never overwrite it (operator must use a future
        # ``/baseline reset`` to rewrite).
        baseline_nlv: float | None = None
        if self._ib_executor is not None:
            try:
                from src.utils.ib_baseline import ensure_baseline_captured

                ib_acc = self._ib_executor.get_ib_account_summary()
                nlv = float(ib_acc.get("net_liquidation") or 0.0)
                if nlv > 0:
                    baseline_nlv = ensure_baseline_captured(nlv)
            except Exception:
                self._logger.debug("IB baseline auto-capture failed", exc_info=True)

        return {
            "last_disconnect_at": last_disc_iso,
            "last_reconnect_at": last_reco_iso,
            "disconnects_24h": len(self._ib_disconnect_history),
            "downtime_today_s": round(self._ib_downtime_today_s, 1),
            "tws_process_alive": tws_pid is not None,
            "tws_pid": tws_pid,
            "port_open": port_open,
            "disabled_since": disabled_since_iso,
            "baseline_nlv": baseline_nlv,
        }

    def _write_heartbeat(self, status: str) -> None:
        """Write heartbeat file - delegates to StateManager."""
        self._state_manager.write_heartbeat(
            status=status,
            portfolios=self.portfolios,
            ib_executor=self._ib_executor,
            ib_configured=self._ib_configured,
            ib_metrics=self._compute_ib_metrics(),
        )

    def scan_for_signals(self) -> list[dict[str, Any]]:
        """Scan all symbols - delegates to Scanner.

        Before scanning, checks circuit breakers per-portfolio to populate
        halted_portfolios dict for accurate '#' flag display.
        """
        # Check circuit breakers per-portfolio for flag display
        halted: dict[str, str] = {}
        for pname, portfolio in self.portfolios.items():
            try:
                positions_dict = {
                    sym: {
                        "entry_price": p.entry_price,
                        "stop_loss": p.stop_loss,
                        "shares": p.shares,
                    }
                    for sym, p in portfolio.positions.items()
                }
                can_trade, reason = self.circuit_breaker.check_all(
                    equity=portfolio.get_equity(),
                    vix=self.current_vix,
                    positions=positions_dict,  # type: ignore[arg-type]
                )
                if not can_trade:
                    halted[pname] = reason
            except Exception as e:
                self._logger.debug("CB check for %s flag: %s", pname, e)
                halted[pname] = f"CB check error (fail-close): {e}"
        self._scanner.halted_portfolios = halted

        return self._scanner.scan_for_signals(
            current_regime=self.current_regime,
            crypto_regime=self.crypto_regime,
            current_vix=self.current_vix,
            scan_count=self.scan_count,
            get_vix_adjustment=self._get_vix_adjustment,
        )

    # =========================================================================
    # VIX / REGIME (kept in orchestrator - they set instance state)
    # =========================================================================

    def _update_vix(self) -> None:
        """Fetch current VIX and update self.current_vix."""
        try:
            import yfinance as yf  # Lazy import: heavy library only needed here

            vix_data = yf.Ticker("^VIX").history(period="1d")
            if not vix_data.empty and len(vix_data) >= 1:
                vix = float(vix_data["Close"].iloc[-1])
                if not pd.isna(vix) and vix > 0:
                    self.current_vix = vix
                    return
            self._logger.debug("VIX data empty, using default 20.0")
            self.current_vix = 20.0
        except Exception as e:
            self._logger.warning("VIX fetch error (using fail-close 30.0): %s", e)
            self.current_vix = 30.0

    def _get_vix_adjustment(self) -> float:
        """Get position size multiplier based on VIX level."""
        vix = self.current_vix
        if vix <= 0:
            return 1.0
        return self.config.get_vix_position_multiplier(vix)

    def _get_transition_state(self) -> str:
        """Get current regime transition state for CARVER sizing.

        Intentionally maps regime 1:1 to an "ESTABLISHED" state without
        tracking real transitions (e.g. BULL->BEAR timing). The scanner
        already applies regime-specific entry filtering, so by the time
        CARVER sizing queries this, the regime is treated as a stable
        state rather than a transition event. True transition tracking
        (with timestamps and decay) would add complexity with no
        measurable sizing benefit at the current 5-min scan cadence.
        """
        regime = self.current_regime
        if regime == "BULL":
            return "BULL_ESTABLISHED"
        if regime == "BEAR":
            return "BEAR_ESTABLISHED"
        return "SIDEWAYS"

    # =========================================================================
    # IB PERIODIC RECONCILIATION
    # =========================================================================

    def _periodic_ib_reconciliation(self) -> None:
        """Detect IB vs paper position drift at runtime (not just startup).

        Compares IB portfolio() vs paper positions every 30 min.
        - ORPHAN_IB: IB has position, paper doesn't → queue auto-close
        - CLOSE_PAPER: Paper has IB-backed position, IB doesn't → close paper
        """
        if self._ib_executor is None or not self._ib_executor.is_connected:
            return

        now = datetime.now(tz=UTC)
        if (
            self._last_ib_reconciliation is not None
            and (now - self._last_ib_reconciliation).total_seconds() < 1800
        ):
            return
        self._last_ib_reconciliation = now

        try:
            from src.ib_live.helpers import ib_symbol_to_yahoo
            from src.ib_live.reconciler import reconcile_positions

            # Build IB position map (same logic as _init_ib_connection)
            ib_positions: dict[str, dict[str, Any]] = {}
            for ib_pos in self._ib_executor._connector.ib.positions():
                if abs(float(ib_pos.position)) < 1e-9:
                    continue
                ib_sym = ib_pos.contract.symbol
                pos_data = {
                    "shares": float(ib_pos.position),
                    "avg_cost": float(ib_pos.avgCost),
                }
                yahoo_sym = ib_symbol_to_yahoo(
                    ib_sym, pos_data, self.validated_symbols, self._logger
                )
                key = yahoo_sym or ib_sym
                ib_positions[key] = pos_data

            # Reconcile across all IB-enabled portfolios
            new_orphans: list[tuple[str, dict[str, Any]]] = []
            closed_paper: list[str] = []
            seen_paper: set[str] = set()
            state_changed = False
            for pname, portfolio in self.portfolios.items():
                if self.config.get_executor(pname.upper()) not in ("ib", "both"):
                    continue
                ib_backed = dict(portfolio.positions)
                actions = reconcile_positions(ib_backed, ib_positions)
                for action in actions:
                    if action.action == "ORPHAN_IB" and action.symbol not in seen_paper:
                        new_orphans.append((action.symbol, ib_positions[action.symbol]))
                    elif action.action == "CLOSE_PAPER":
                        # IB position gone — close paper to match (same as startup)
                        pos = portfolio.positions.get(action.symbol)
                        if pos:
                            self._exit_pipeline.exit_position(
                                portfolio,
                                action.symbol,
                                "RECONCILE_CLOSE",
                                exit_price_override=pos.current_price or pos.entry_price,
                            )
                            closed_paper.append(f"{action.symbol} [{pname.upper()}]")
                            state_changed = True
                            self._logger.info(
                                "Periodic CLOSE_PAPER: closed %s [%s] (IB position gone)",
                                action.symbol,
                                pname,
                            )
                seen_paper.update(ib_backed.keys())

            if state_changed:
                self.save_state()

            # Notify closed paper positions
            if closed_paper:
                lines = ["<b>IB RECONCILE (runtime)</b>\n"]
                lines.append("Paper positions closed (IB position gone):")
                lines.extend(f"  {s}" for s in closed_paper)
                self.telegram.send("\n".join(lines))

            # Queue orphan IB closes
            if not new_orphans:
                return

            from src.core.symbol_registry import parse_symbol
            from src.utils.close_queue import append_ib_close_requests

            new_requests: list[dict[str, Any]] = []
            lines = ["<b>IB ORPHAN (runtime)</b>\n"]
            for sym, ib_data in new_orphans:
                try:
                    ib_sym = parse_symbol(sym).get("symbol", sym)
                except Exception:
                    ib_sym = sym.split(".")[0].split("-")[0]
                shares = ib_data.get("shares", 0)
                new_requests.append(
                    {
                        "symbol": ib_sym,
                        "shares": float(shares),
                        "requested_at": now.isoformat(),
                        "reason": "DEFERRED_ORPHAN",
                        "retry_count": 0,
                    }
                )
                lines.append(f"  {sym}: {shares} shares (auto-close queued)")

            if new_requests:
                append_ib_close_requests(new_requests)  # dedup by symbol is built-in
                self.telegram.send("\n".join(lines))
                self._logger.warning(
                    "Periodic reconciliation: %d orphan(s) queued for close",
                    len(new_requests),
                )
        except Exception as e:
            self._logger.debug("Periodic IB reconciliation error: %s", e, exc_info=True)

    # =========================================================================
    # IB CLOSE REQUESTS
    # =========================================================================

    def _is_market_open_for_close(self, symbol: str) -> bool:
        """Check if the market is open for a symbol (derivatives always True)."""
        asset_class = AssetClass.for_symbol(symbol)
        if asset_class.is_crypto_like or asset_class.is_derivative:
            return True
        return bool(self.calendar.is_market_open(symbol))

    def _process_ib_close_requests(self) -> None:
        """Process IB-specific close requests from Telegram.

        Drains the ``ipc_queue/close_ib`` StateStore queue (written by
        /close SYM IB or /close ALL IB), calls IBExecutor.flatten_position()
        for each, and sends a Telegram notification with results.
        """
        from src.utils.close_queue import drain_ib_close_requests

        try:
            # Atomic read + clear via StateStore.transact (no TOCTOU)
            requests: list[dict[str, Any]] = drain_ib_close_requests()
            if not requests:
                return

            # Filter stale requests (1h manual, 24h deferred)
            now = datetime.now(tz=UTC)
            fresh: list[dict[str, Any]] = []
            for req in requests:
                req_at = req.get("requested_at", "")
                if req_at:
                    try:
                        age = (now - datetime.fromisoformat(req_at)).total_seconds()
                        is_deferred_req = "DEFERRED_" in req.get("reason", "")
                        ttl = 86400 if is_deferred_req else 3600  # 24h vs 1h
                        if age > ttl:
                            self._logger.debug(
                                "Skipping stale IB close request: %s (age %.0fs)", req, age
                            )
                            continue
                    except (ValueError, TypeError):
                        pass
                fresh.append(req)

            results: list[str] = []
            deferred: list[dict[str, Any]] = []
            for req in fresh:
                symbol = req.get("symbol", "")
                if not symbol:
                    continue
                # Skip deferred exits if market is still closed
                is_deferred = "DEFERRED_" in req.get("reason", "")
                if is_deferred:
                    # Close requests use IB symbols (BHP) but calendar needs
                    # Yahoo symbols (BHP.AX). Try Yahoo lookup first; if not
                    # found, skip market check and let flatten handle it
                    # (GTC orders queue as PreSubmitted when market is closed).
                    yahoo_sym = req.get("yahoo_symbol", "")
                    if not yahoo_sym:
                        # Try reverse lookup: IB symbol → Yahoo
                        from src.ib_live.helpers import ib_symbol_to_yahoo

                        yahoo_sym = (
                            ib_symbol_to_yahoo(symbol, {}, self.validated_symbols, self._logger)
                            or symbol
                        )
                    if not self._is_market_open_for_close(yahoo_sym):
                        req["requested_at"] = now.isoformat()
                        deferred.append(req)
                        continue
                # Read IB position BEFORE flatten (gone afterwards)
                _ib_pre: dict[str, Any] = {}
                try:
                    for item in self._ib_executor._connector.ib.portfolio():
                        if abs(float(item.position)) < 1e-9:
                            continue
                        if item.contract.symbol in symbol or symbol.startswith(
                            item.contract.symbol
                        ):
                            _ib_pre = {
                                "entry": item.averageCost,
                                "shares": abs(float(item.position)),
                                "direction": "long" if float(item.position) > 0 else "short",
                            }
                            break
                except Exception:
                    pass

                ok, msg = self._ib_executor.flatten_position(symbol)
                # PreSubmitted = exchange closed, GTC order left active for next session.
                # Do NOT retry — the GTC order will fill automatically when the
                # exchange opens. Retrying creates duplicate orders + spam.
                if not ok and "PreSubmitted" in msg:
                    status = "QUEUED"
                    results.append(f"{symbol}: {status} — {msg}")
                    self._logger.info("IB close request %s: QUEUED — %s", symbol, msg)
                    continue
                status = "OK" if ok else "FAIL"
                results.append(f"{symbol}: {status} — {msg}")
                self._logger.info("IB close request %s: %s — %s", symbol, status, msg)

                # Auto re-queue ANY failed close for retry (not just "order cancelled")
                # (Bug #180: ASX orphans stuck 12+ days because no retry)
                # (Bug #181: only "order cancelled" matched — other failures silently dropped)
                if not ok:
                    retries = req.get("retry_count", 0)
                    if retries < 5:
                        reason = req.get("reason", "MANUAL_TELEGRAM")
                        if not reason.startswith("DEFERRED_"):
                            reason = f"DEFERRED_{reason}"
                        deferred.append(
                            {
                                "symbol": symbol,
                                "shares": req.get("shares", 0),
                                "requested_at": now.isoformat(),
                                "reason": reason,
                                "retry_count": retries + 1,
                            }
                        )
                        self._logger.info(
                            "IB close %s: re-queued as DEFERRED (retry %d/5, error: %s)",
                            symbol,
                            retries + 1,
                            msg,
                        )
                    else:
                        self._logger.warning(
                            "IB close %s: max retries (5) reached, giving up (last error: %s)",
                            symbol,
                            msg,
                        )
                        try:
                            from src.utils.notification_queue import add_notification

                            add_notification(
                                {
                                    "type": "SYSTEM",
                                    "portfolio": "IB CLOSE",
                                    "message": (
                                        f"FAILED to close {symbol} after 5 retries.\n"
                                        f"Last error: {msg}\n"
                                        "Manual intervention required."
                                    ),
                                }
                            )
                        except Exception:
                            pass

                # Rich exit notification with P&L
                if ok and "Filled @" in msg and _ib_pre:
                    try:
                        from src.utils.notification_queue import add_exit_notification

                        fill_price = float(msg.split("Filled @ ")[1].split(" ")[0])
                        ib_entry = _ib_pre["entry"]
                        ib_shares = _ib_pre["shares"]
                        direction = _ib_pre["direction"]
                        reason = req.get("reason", "MANUAL_CLOSE")
                        if "long" in direction:
                            pnl = (fill_price - ib_entry) * ib_shares
                        else:
                            pnl = (ib_entry - fill_price) * ib_shares
                        pnl_pct = (pnl / (ib_entry * ib_shares) * 100) if ib_entry else 0
                        add_exit_notification(
                            "IB", symbol, pnl, pnl_pct, reason, ib_entry, fill_price, direction
                        )
                    except Exception as e:
                        self._logger.debug("IB close rich notification failed: %s", e)

            # Re-queue deferred requests that still can't execute
            if deferred:
                from src.utils.close_queue import append_ib_close_requests

                append_ib_close_requests(deferred)

            # Notify via Telegram
            if results:
                from src.utils.notification_queue import add_notification

                add_notification(
                    {
                        "type": "SYSTEM",
                        "portfolio": "IB CLOSE",
                        "message": "\n".join(results),
                    }
                )
        except Exception as e:
            self._logger.error("Error processing IB close requests: %s", e)

    # =========================================================================
    # MAIN CYCLE + RUN
    # =========================================================================

    def run_cycle(self) -> None:
        """Run one trading cycle: update positions, scan, enter new."""
        self.scan_count += 1
        cycle_start = time.time()

        try:
            self._logger.info("--- Cycle %s ---", self.scan_count)

            # IBC supervisor: skip reconnect attempts inside IBKR's daily
            # auth-server reset window (06:55-07:20 UTC). Reconnecting then
            # often triggers the "Unrecognized Username or Password" dialog
            # that gets stuck for 25+ minutes. Bug #66 cooldown + PR #39
            # backoff handle the rest of the day fine; the window itself is
            # the only time a proactive skip helps.
            now_utc = datetime.now(tz=UTC)
            in_reset_window = _in_reset_window(now_utc)

            # IB auto-reconnect check (once per cycle, skip during reset window)
            # Bug #66: ensure_connected() has built-in 1100 cooldown (5 min) to
            # avoid reconnecting during TWS instability post-reset. The cooldown
            # lives in the connector so ALL callers (here + IB entry dispatch)
            # respect it. If cooldown is active and the connection is alive
            # (1102 already arrived), ensure_connected() short-circuits and
            # returns True — no phantom DISCONNECTED alerts.
            if self._ib_executor is not None and not in_reset_window:
                currently_usable = self._ib_executor.ensure_connected()
                # Initialise notification baseline on the first cycle.
                if self._ib_last_notified_state is None:
                    self._ib_last_notified_state = (
                        "connected" if currently_usable else "disconnected"
                    )
                else:
                    transition = _ib_connection_transition(
                        last_notified=self._ib_last_notified_state,
                        currently_usable=currently_usable,
                    )
                    if transition == "disconnected":
                        # Record the event in the 24h sliding history that
                        # feeds the enriched heartbeat. The reconnect arm
                        # (below) consumes ``_ib_last_disconnect_ts`` to
                        # compute the outage duration and accumulate
                        # downtime — keep both timestamps in sync.
                        now_ts = time.time()
                        self._ib_disconnect_history.append(now_ts)
                        self._ib_last_disconnect_ts = now_ts
                        self._logger.warning(
                            "IB disconnected — entries will be paper-only this cycle"
                        )
                        # Pull TWS launcher + IBC log tails into the bot
                        # log so the cause of the disconnect (TWS crash,
                        # IBC RESTART, stuck auth dialog) is captured at
                        # the moment of detection. Runs out here (not in
                        # the connector's _on_disconnected callback) so
                        # file I/O can't block ib_async's event loop.
                        try:
                            from src.utils.system_probe import (
                                categorize_failure,
                                probe_summary,
                            )
                            from src.utils.tws_log_reader import (
                                format_disconnect_context,
                            )

                            self._logger.info(
                                "IB disconnect probe: category=%s %s",
                                categorize_failure(
                                    self.config.ib_executor_host,
                                    self.config.ib_executor_port,
                                ),
                                probe_summary(
                                    self.config.ib_executor_host,
                                    self.config.ib_executor_port,
                                ),
                            )
                            self._logger.info(
                                "TWS/IBC log tail at disconnect:\n%s",
                                format_disconnect_context(max_lines=10),
                            )
                        except Exception:
                            # Diagnostic scrape must never break the
                            # disconnect path itself.
                            self._logger.debug("Disconnect diagnostic scrape failed", exc_info=True)
                        self.telegram.send(
                            "<b>IB DISCONNECTED</b>\n\n"
                            "Entries will be paper-only until reconnected.\n"
                            "Check TWS is running and API port is open."
                        )
                        self._ib_last_notified_state = "disconnected"
                    elif transition == "reconnected":
                        # Accumulate downtime for the daily counter. The
                        # day rollover guard inside the heartbeat write
                        # resets `_ib_downtime_today_s` at UTC midnight.
                        now_ts = time.time()
                        if self._ib_last_disconnect_ts is not None:
                            outage_s = now_ts - self._ib_last_disconnect_ts
                            self._ib_downtime_today_s += max(0.0, outage_s)
                            self._logger.info(
                                "IB reconnected successfully (outage=%ds)", int(outage_s)
                            )
                        else:
                            self._logger.info("IB reconnected successfully")
                        self._ib_last_reconnect_ts = now_ts
                        self.telegram.send("<b>IB RECONNECTED</b>")
                        self._ib_last_notified_state = "connected"
                        # On any reconnect, reset the escalation ladder —
                        # next outage starts fresh.
                        self._ibc_softrestart_failures = 0

                # Escalation tier 1: send RESTART to IBC's CommandServer
                # after IBC_RESTART_AFTER_S. Recovers from most stuck states.
                self._maybe_restart_ibc_via_command_server()
                # Escalation tier 2: if soft RESTART failed and disconnect
                # is now >IBC_HARDKILL_AFTER_S, OS-kill TWS and re-launch
                # via StartTWS.bat. Last-resort recovery for AWT modal
                # wedges (IbcAlpha/IBC #345 — "Unrecognized Username or
                # Password" dialog where CommandServer becomes unresponsive).
                self._maybe_hard_kill_ibc()

            # Cold-start retry: if `_init_ib_connection` failed at boot
            # and `_ib_executor is None`, retry every
            # `_ib_retry_interval_s` wall-clock seconds so a transient
            # boot-time problem doesn't leave the daemon paper-only
            # forever. Runs independently of the supervisor block
            # above (which is only reachable when an executor exists).
            self._maybe_retry_ib_init(in_reset_window)

            # Update regime periodically
            now = datetime.now(tz=UTC)
            if (
                self.last_regime_check is None
                or (now - self.last_regime_check).total_seconds() > 300
            ):
                try:
                    regime_state = self.regime_detector.get_full_regime()
                    if regime_state:
                        self.current_regime = regime_state.trend_regime.value

                    try:
                        crypto_regime_obj, _ = self.sector_regime.get_sector_regime("BTC-USD")
                        self.crypto_regime = crypto_regime_obj.value
                    except Exception as ce:
                        self._logger.debug("Crypto regime check error: %s", ce)

                    self._update_vix()
                    self.last_regime_check = now
                except Exception as e:
                    self._logger.debug("Regime check error: %s", e)

            # Periodic IB reconciliation — detect runtime orphans (every 30 min)
            self._periodic_ib_reconciliation()

            # Process close requests from Telegram
            self._exit_pipeline.process_close_requests()

            # Process IB close requests from Telegram
            if self._ib_executor and self._ib_executor.is_connected:
                self._process_ib_close_requests()

            # Update all positions
            self._exit_pipeline.update_all_positions()

            # Check sector movements
            self._exit_pipeline.check_sector_movements()

            # Flush state after exits so Telegram /status sees fresh data
            # (scan_for_signals below takes 5-10 min, delaying the final save_state)
            self.save_state()

            # Mid-cycle heartbeat: scan takes ~10min, watchdog timeout is 15min.
            # Without this, heartbeat goes stale and watchdog reports STOPPED.
            self._write_heartbeat("running")

            # Scan for new signals
            signals = self.scan_for_signals()
            self.last_scan_time = datetime.now(tz=UTC)

            # Post-scan heartbeat: scan takes 3-5 min, keep heartbeat fresh
            # before entry evaluation which takes another 5+ min (Bug #22)
            self._write_heartbeat("running")

            # Sort signals by absolute score
            signals = sorted(
                signals,
                key=lambda x: (-abs(x.get("score", 0)), x.get("_sector_rank", 999)),
            )
            self._logger.debug(
                "Signals prioritized by score: %s",
                [(s["symbol"], s.get("score", 0)) for s in signals[:5]],
            )

            # Try to enter positions
            # Track entries per portfolio this cycle for intra-cycle correlation
            cycle_entries: dict[str, list[str]] = {pname: [] for pname in self.portfolios}

            _signal_count = 0
            for signal_item in signals:
                symbol = signal_item.get("symbol", "")
                df = signal_item.get("_df")

                # Mid-entry heartbeat every 50 signals (~2 min) to prevent
                # staleness during 200+ signal evaluation (Bug #22)
                _signal_count += 1
                if _signal_count % 50 == 0:
                    self._write_heartbeat("running")

                for pname, portfolio in self.portfolios.items():
                    try:
                        # Skip entries for paused portfolios (per-portfolio kill switch)
                        if _is_portfolio_paused(pname):
                            continue

                        pf_cycle = cycle_entries[pname]
                        pcfg = _PORTFOLIO_ENTRY_CONFIG[pname]

                        # Call the portfolio-specific can_enter_* method
                        filter_method = getattr(self._entry_pipeline, pcfg["method"])
                        kwargs: dict[str, Any] = {"cycle_entries": pf_cycle}
                        if pcfg["use_df"]:
                            kwargs["df"] = df
                        decision = filter_method(signal_item, portfolio, **kwargs)

                        if decision.can_enter:
                            # Resolve sizing flags (HYBRID uses sentinel strings)
                            smart_flag = pcfg["smart"]
                            carver_flag = pcfg["carver"]
                            crypto = AssetClass.for_symbol(symbol) is AssetClass.CRYPTO
                            use_smart = smart_flag is True or (smart_flag == "crypto" and crypto)
                            use_carver = carver_flag is True or (
                                carver_flag == "stock" and not crypto
                            )

                            entered = self._entry_pipeline.enter_position(
                                portfolio,
                                cast("SignalDict", signal_item),
                                use_smart_sizing=use_smart,
                                use_carver_sizing=use_carver,
                                df=df if pcfg["use_df"] else None,
                                entry_volume_ratio=decision.volume_ratio,
                            )
                            if entered:
                                pf_cycle.append(symbol)
                                self.save_state()  # Persist immediately — protects against process kill

                                # IB executor dispatch for dual-tracking portfolios
                                # Skip if IB is paused via per-portfolio kill switch
                                if (
                                    self._ib_executor is not None
                                    and not _is_portfolio_paused("_ib")
                                    and self.config.get_executor(pname.upper()) in ("ib", "both")
                                ):
                                    # Reconnect if connection dropped during scan (Bug #39)
                                    if not self._ib_executor.ensure_connected():
                                        pos = portfolio.positions.get(symbol)
                                        if pos:
                                            pos.ib_execution = {
                                                "status": "FAILED",
                                                "error": "IB disconnected at entry time",
                                            }
                                        self._logger.warning(
                                            "IB not connected at entry time for %s"
                                            " (paper position stands)",
                                            symbol,
                                        )
                                        self.telegram.send(
                                            f"<b>IB ENTRY FAILED</b>\n\n"
                                            f"{symbol} ({pname}): IB disconnected at entry time.\n"
                                            f"Paper position stands — no IB order placed."
                                        )
                                    else:
                                        # Use paper position values (sized, FX-converted)
                                        # not raw signal values (Audit v8 CRIT-03)
                                        _pos = portfolio.positions.get(symbol)
                                        _ib_shares = (
                                            _pos.shares if _pos else signal_item.get("shares", 0)
                                        )
                                        _ib_entry = (
                                            _pos.entry_price
                                            if _pos
                                            else signal_item.get("entry_price", 0.0)
                                        )
                                        _ib_stop = (
                                            _pos.stop_loss
                                            if _pos
                                            else signal_item.get("stop_loss", 0.0)
                                        )
                                        _ib_target = (
                                            _pos.target if _pos else signal_item.get("target", 0.0)
                                        )
                                        # Use paper position direction (always "long"/"short")
                                        # NOT signal direction (STRONG_LONG/LONG/SHORT etc.)
                                        _ib_direction = (
                                            _pos.direction
                                            if _pos
                                            else signal_item.get("direction", "long")
                                        )
                                        ib_result = self._ib_executor.enter(
                                            symbol=symbol,
                                            direction=_ib_direction,
                                            shares=_ib_shares,
                                            entry_price=_ib_entry,
                                            stop_loss=_ib_stop,
                                            target=_ib_target,
                                            signal=signal_item,
                                        )
                                        pos = _pos
                                        if pos and ib_result.success:
                                            pos.ib_execution = {
                                                "fill_price": ib_result.fill_price,
                                                "entry_paper_price": _ib_entry,
                                                "fill_shares": ib_result.fill_shares,
                                                "commission": ib_result.commission,
                                                "parent_order_id": (ib_result.order_ids or {}).get(
                                                    "parent"
                                                ),
                                                "stop_order_id": (ib_result.order_ids or {}).get(
                                                    "sl"
                                                ),
                                                "target_order_id": (ib_result.order_ids or {}).get(
                                                    "tp"
                                                ),
                                                "current_stop": _ib_stop,
                                                "status": "OPEN",
                                            }
                                            # Notify IB entry success
                                            _slip = (ib_result.fill_price or _ib_entry) - _ib_entry
                                            _comm = ib_result.commission or 0
                                            self.telegram.send(
                                                f"<b>IB ENTRY</b> {symbol}\n\n"
                                                f"Portfolio: {pname.upper()}\n"
                                                f"Direction: {_ib_direction.upper()}\n"
                                                f"Shares: {ib_result.fill_shares or _ib_shares}\n"
                                                f"Fill: ${ib_result.fill_price or _ib_entry:.4f}"
                                                f" (paper ${_ib_entry:.4f},"
                                                f" slip ${_slip:+.4f})\n"
                                                f"Commission: ${_comm:.2f}\n"
                                                f"Stop: ${_ib_stop:.4f}\n"
                                                f"Target: ${_ib_target:.4f}"
                                            )
                                        elif pos and not ib_result.success:
                                            pos.ib_execution = {
                                                "status": "FAILED",
                                                "error": ib_result.error,
                                            }
                                            self._logger.warning(
                                                "IB entry failed for %s: %s"
                                                " (paper position stands)",
                                                symbol,
                                                ib_result.error,
                                            )
                                            self.telegram.send(
                                                f"<b>IB ENTRY FAILED</b>\n\n"
                                                f"{symbol} ({pname.upper()}): "
                                                f"{ib_result.error}\n"
                                                f"Paper position stands — no IB order."
                                            )
                                        # Persist IB execution data immediately (Bug Prevention #37)
                                        self.save_state()
                            else:
                                # Filter passed but enter_position() failed (sizing/validation)
                                _reject = (
                                    self._entry_pipeline.last_reject_reason
                                    or "ENTER_FAILED (sizing/validation)"
                                )
                                self._log_decision("SKIP", pname.upper(), symbol, _reject)
                        else:
                            self._log_decision("SKIP", pname.upper(), symbol, decision.reason)

                    except Exception as e:
                        self._logger.error(
                            "[%s] Entry error for %s: %s",
                            pname,
                            symbol,
                            e,
                            exc_info=True,
                        )

            # Keep watchdog happy after entry processing
            self._write_heartbeat("running")

            # Save state
            self.save_state()

            cycle_time = time.time() - cycle_start
            self._logger.info("Cycle %s complete in %.1fs", self.scan_count, cycle_time)
        finally:
            try:
                self.save_state()
            except Exception as e:
                self._logger.error(f"Emergency save_state failed: {e}")

    def print_status(self) -> None:
        """Print current portfolio status."""
        print("\n" + "=" * 80)
        print(f"  Paper Trader V4 - Status (Cycle {self.scan_count})")
        print(f"  Regime: {self.current_regime} | VIX: {self.current_vix:.1f}")
        print(f"  Last scan: {self.last_scan_time}")
        print("=" * 80)

        for portfolio in self.portfolios.values():
            equity = portfolio.get_equity()
            total_pnl = equity - portfolio.initial_capital
            pnl_pct = (total_pnl / portfolio.initial_capital) * 100
            wins = sum(1 for t in portfolio.trades if t.pnl >= 0)
            wr = (wins / len(portfolio.trades) * 100) if portfolio.trades else 0
            portfolio.update_peak_equity()
            dd = portfolio.get_drawdown()

            print(f"\n  [{portfolio.name}]")
            print(f"    Equity: ${equity:.2f} ({pnl_pct:+.1f}%)")
            print(f"    Trades: {len(portfolio.trades)} (WR: {wr:.0f}%)")
            print(f"    Drawdown: {dd:.1f}%")
            print(f"    Positions: {len(portfolio.positions)}")
            print(f"    Commissions: ${portfolio.total_commissions:.2f}")

            for sym, pos in portfolio.positions.items():
                pnl = pos.get_pnl(pos.current_price)
                pnl_pct_pos = pos.get_pnl_pct(pos.current_price)
                print(
                    f"      {sym}: {pos.direction} @ ${pos.entry_price:.2f} "
                    f"(P&L: ${pnl:.2f} / {pnl_pct_pos:.1f}%)"
                )

        print("\n" + "=" * 80)

    def run(self, interval: int = 300) -> None:
        """Main trading loop with graceful shutdown handling."""
        import time as time_module

        self._shutdown_requested = False

        def handle_shutdown(signum: int, _frame: Any) -> None:
            sig_name = signal.Signals(signum).name
            self._logger.info("Received %s, initiating graceful shutdown...", sig_name)
            self._shutdown_requested = True

        signal.signal(signal.SIGTERM, handle_shutdown)
        signal.signal(signal.SIGINT, handle_shutdown)

        def cleanup() -> None:
            if hasattr(self, "_cleanup_done") and self._cleanup_done:
                return
            self._logger.info("Atexit cleanup running...")
            self.save_state()
            self._write_heartbeat("stopped")

        atexit.register(cleanup)

        self._logger.info("=" * 50)
        self._logger.info("PAPER TRADER V4 STARTING (core-based)")
        self._logger.info("=" * 50)
        self._logger.info("Scan interval: %ss", interval)
        self._logger.info("Kill switch: %s", KILL_SWITCH_FILE)
        self._logger.info("=" * 50)

        self.telegram.send(
            "<b>TRADEBOT V4 STARTED</b>\n\nFive portfolios: CON vs HYB vs SMART vs CARVER vs MAX\n(core-based)"
        )

        # Initial heartbeat
        self._write_heartbeat("starting")

        last_heartbeat = time_module.time()
        last_cleanup = time_module.time()
        cycle_count = 0
        consecutive_errors = 0

        # Config watcher for hot-reload
        config_watcher = ConfigWatcher()
        config_check_interval = _cfg.timing.config_check_interval_seconds
        last_config_check = time_module.time()

        try:
            while not self._shutdown_requested:
                cycle_count += 1

                # Kill switch check (one-time Telegram notification)
                if KILL_SWITCH_FILE.exists():
                    if not getattr(self, "_kill_switch_notified", False):
                        self._logger.warning("KILL SWITCH ACTIVE — notifying Telegram")
                        self.telegram.send("<b>KILL SWITCH</b> — Paper trading paused")
                        self._kill_switch_notified = True
                    self._write_heartbeat("paused")
                    time.sleep(KILL_SWITCH_SLEEP_SECONDS)
                    continue
                if getattr(self, "_kill_switch_notified", False):
                    self._kill_switch_notified = False

                # Emergency drawdown halt check (per-portfolio, not global)
                if self.scan_count > 0:
                    try:
                        for pname, portfolio in self.portfolios.items():
                            if _is_portfolio_paused(pname):
                                continue  # Already paused, skip check
                            ok, reason = self._entry_pipeline.check_emergency_halt(portfolio)
                            if not ok:
                                # Check if user /resume'd and acknowledged this drawdown
                                current_dd = portfolio.get_drawdown()
                                if _should_override_halt(pname, current_dd):
                                    continue  # User acknowledged — don't re-pause
                                self._logger.warning(
                                    "Emergency halt: %s - %s (pausing portfolio only)",
                                    pname,
                                    reason,
                                )
                                _clear_dd_override(pname)  # Consumed by new halt
                                _pause_portfolio(pname, reason)
                                self.telegram.send(
                                    f"<b>EMERGENCY HALT: {pname.upper()}</b>\n"
                                    f"{reason}\n\n"
                                    f"Only {pname.upper()} paused. Other portfolios continue.\n"
                                    f"Use /resume {pname.upper()} to restart."
                                )
                            else:
                                # Only clear override if drawdown truly recovered
                                # (not just masked by override returning ok=True)
                                current_dd = portfolio.get_drawdown()
                                if current_dd < self.config.risk.emergency_drawdown_pct:
                                    _clear_dd_override(pname)
                    except Exception as e:
                        self._logger.error("Emergency halt check error: %s", e, exc_info=True)

                # Config hot-reload
                if time_module.time() - last_config_check >= config_check_interval:
                    try:
                        if config_watcher.check_and_reload():
                            self.config = TradingConfig.from_config_yaml()
                            _reload_module_config()
                            # Propagate new config to sub-components (v3.113.1)
                            self._entry_pipeline.config = self.config
                            self._exit_pipeline.config = self.config
                            self._logger.info("Config reloaded (TradingConfig + _cfg + pipelines)")
                    except Exception as e:
                        self._logger.error("Config reload error: %s", e)
                    last_config_check = time_module.time()

                # Run cycle
                try:
                    self._logger.debug("Starting cycle %s...", cycle_count)
                    # Write heartbeat BEFORE scan (cycle takes ~10min,
                    # watchdog timeout is 120s — stale heartbeat mid-cycle)
                    self._write_heartbeat("running")
                    last_heartbeat = time_module.time()
                    self.run_cycle()
                    self._logger.debug("Cycle %s completed", cycle_count)
                    consecutive_errors = 0
                except Exception as e:
                    self._logger.error("Cycle error: %s", e, exc_info=True)
                    consecutive_errors += 1

                    if consecutive_errors >= self.max_consecutive_errors:
                        error_msg = (
                            f"CRITICAL: {self.max_consecutive_errors} consecutive cycle errors!\n"
                            f"Last error: {type(e).__name__}: {e}\n"
                            f"Trading halted. Manual intervention required."
                        )
                        self._logger.critical(error_msg)
                        self.telegram.send(f"<b>CRITICAL ERROR</b>\n\n{error_msg}")
                        self._write_heartbeat("error_halt")
                        KILL_SWITCH_FILE.touch()
                        break

                # V4-DB periodic reconcile — fail-closed: ReconciliationError propagates
                # out of the while loop through the finally cleanup, halting the daemon.
                # Placed OUTSIDE run_cycle try/except so drift is never silently tolerated.
                self._reconcile_periodic()

                # Heartbeat
                if time_module.time() - last_heartbeat >= HEARTBEAT_INTERVAL:
                    self._write_heartbeat("running")
                    last_heartbeat = time_module.time()

                # Periodic cleanup
                cleanup_interval = _cfg.daemon.cleanup_interval_seconds
                if time_module.time() - last_cleanup >= cleanup_interval:
                    try:
                        self._state_manager.cleanup_old_data(
                            portfolios=self.portfolios,
                            cleanup_hours=_cfg.daemon.cleanup_threshold_hours,
                            correlation_cache=self._scanner._correlation_cache,
                            correlation_cache_lock=self._scanner._correlation_cache_lock,
                            correlation_cache_ttl=self._scanner._CORRELATION_CACHE_TTL,
                            signal_cache=self._scanner._signal_cache,
                            signal_cache_lock=self._scanner._signal_cache_lock,
                        )
                    except Exception as e:
                        self._logger.error("Cleanup error: %s", e, exc_info=True)
                    last_cleanup = time_module.time()

                # Hourly log
                hourly_cycles = max(1, 3600 // interval)
                if cycle_count % hourly_cycles == 0:
                    equities = " ".join(
                        f"{n.upper()[:3]}=${p.get_equity():,.2f}"
                        for n, p in self.portfolios.items()
                    )
                    self._logger.info("Hourly: %s", equities)

                # Sleep in small increments, checking for shutdown and IB close requests
                for _tick in range(interval):
                    if self._shutdown_requested:
                        break
                    # Poll IB close requests every 10s for fast response
                    if _tick % 10 == 0 and self._ib_executor and self._ib_executor.is_connected:
                        self._process_ib_close_requests()
                    time.sleep(1)

        except KeyboardInterrupt:
            self._logger.info("KeyboardInterrupt received")

        finally:
            self._logger.info("Performing graceful shutdown...")
            self._cleanup_done = True
            try:
                self.save_state()
            except Exception as e:
                self._logger.error("Shutdown save_state error: %s", e, exc_info=True)
            try:
                self._scanner.shutdown()
            except Exception as e:
                self._logger.error("Scanner shutdown error: %s", e, exc_info=True)
            self._write_heartbeat("stopped")
            self.telegram.send("<b>TRADEBOT V4 STOPPED</b>")
            self._logger.info("Shutdown complete")


# =============================================================================
# HELPERS
# =============================================================================


class TelegramNotifier:
    """Simple Telegram notification sender."""

    def __init__(self) -> None:
        self.token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        self.chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
        self.enabled = bool(self.token and self.chat_id)

    def send(self, message: str) -> bool:
        if not self.enabled:
            return False
        try:
            import requests

            url = f"https://api.telegram.org/bot{self.token}/sendMessage"
            resp = requests.post(
                url,
                json={
                    "chat_id": self.chat_id,
                    "text": message,
                    "parse_mode": "HTML",
                },
                timeout=10,
            )
            return bool(resp.ok)
        except Exception as e:
            logger.debug("Telegram send error: %s", e)
            return False


# =============================================================================
# MAIN
# =============================================================================


def main() -> None:
    parser = argparse.ArgumentParser(description="Paper Trader V4 (Core-Based)")
    parser.add_argument(
        "--capital",
        type=float,
        default=10000.0,
        help="Initial capital per portfolio (default: 10000)",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=None,
        help="Scan interval in seconds (overrides config)",
    )
    parser.add_argument("--status", action="store_true", help="Show portfolio status and exit")
    parser.add_argument("--reset", action="store_true", help="Reset all portfolios")
    parser.add_argument(
        "--dry-run", action="store_true", help="Log signals without executing trades"
    )

    args = parser.parse_args()

    # Status mode
    if args.status:
        trader = PaperTraderV4(initial_capital=args.capital, trading_db=_open_trading_db())
        trader.print_status()
        return

    # Reset mode
    if args.reset:
        confirm = input("Reset all V4 portfolios? This deletes all state. (yes/no): ")
        if confirm.lower() == "yes":
            lock = (
                filelock.FileLock(str(STATE_FILE) + ".lock", timeout=10)
                if FILE_LOCK_AVAILABLE and filelock is not None
                else nullcontext()
            )
            with lock:
                if STATE_FILE.exists():
                    STATE_FILE.unlink()
                    print("V4 state file deleted.")
                if DECISIONS_FILE.exists():
                    DECISIONS_FILE.unlink()
                    print("V4 decisions file deleted.")
            print("V4 portfolios reset.")
        else:
            print("Reset cancelled.")
        return

    # Create and run trader
    try:
        trader = PaperTraderV4(initial_capital=args.capital, trading_db=_open_trading_db())
        # Uses _cfg for default scan interval
        interval = args.interval or _cfg.timing.scan_interval_seconds
        trader.run(interval=interval)
    except Exception:
        logger.critical("FATAL: Unhandled exception in paper_trader_v4", exc_info=True)
        raise


if __name__ == "__main__":
    main()
