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
import json
import logging
import os
import signal
import time
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

import yfinance as yf  # Kept for VIX fetch

# Load .env for Telegram credentials
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).parent / ".env")
except ImportError:
    pass  # dotenv not installed, assume env vars are set

# Core imports
from src.calendar.trading_calendar import TradingCalendar
from src.config import get_config
from src.core import (
    TradingConfig,
    is_crypto,
)
from src.market_data.hybrid_fetcher import HybridFetcher, get_hybrid_fetcher

# Paper trading module imports
from src.paper_trading.constants import (
    DECISIONS_FILE,
    EMERGENCY_HALT_SLEEP_SECONDS,
    HEARTBEAT_FILE,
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
from src.regime.market_regime import MarketRegimeDetector, SectorRegimeDetector
from src.risk.circuit_breaker import BreakerTrip, CircuitBreakerManager
from src.signals.unified_scorer import UnifiedSignalScorer
from src.utils.automation import ConfigWatcher
from src.utils.file_io import safe_write_json
from src.utils.price_fetcher import PriceFetcher, get_price_fetcher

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
try:
    from src.config import get_config as _get_log_config

    _log_cfg = _get_log_config()
    _log_max_bytes = _log_cfg.logging.max_size_mb * 1024 * 1024
    _log_backup_count = _log_cfg.logging.backup_count
except Exception as e:
    logging.warning("Config load failed, using defaults: %s", e)

file_handler = RotatingFileHandler(
    _log_file, maxBytes=_log_max_bytes, backupCount=_log_backup_count, encoding="utf-8"
)
# L-07: Optional structured JSON logging
_log_formatter: logging.Formatter
try:
    _json_enabled = _log_cfg.logging.json_format  # type: ignore[union-attr]
except Exception:
    logging.debug("JSON logging config not available, using text format")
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

    def __init__(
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

        self.initial_capital = initial_capital

        # V4 state files (separate from v3)
        self.state_file = STATE_FILE
        self.heartbeat_file = HEARTBEAT_FILE
        self.decisions_file = DECISIONS_FILE
        self.signals_file = SIGNALS_FILE

        # 5 portfolios (CON, HYB, SMART, CARVER, MAX)
        self.portfolios: dict[str, Portfolio] = {
            "conservative": Portfolio(
                "CONSERVATIVE", initial_capital, leveraged_etfs=LEVERAGED_ETFS
            ),
            "hybrid": Portfolio(
                "HYBRID", initial_capital, leveraged_etfs=LEVERAGED_ETFS
            ),
            "smart": Portfolio("SMART", initial_capital, leveraged_etfs=LEVERAGED_ETFS),
            "carver": Portfolio(
                "CARVER", initial_capital, leveraged_etfs=LEVERAGED_ETFS
            ),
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
        self.last_scan_time = None
        self.last_scan_total = 0
        self.last_regime_check = None
        self.current_regime = "UNKNOWN"
        self.current_vix = 0.0
        self.crypto_regime = "UNKNOWN"
        self.scan_count = 0
        self.cycle_errors = 0
        self.max_consecutive_errors = 5

        # Close requests are read from data/close_requests.json by exit_pipeline

        # Use shared thread-safe price fetcher
        self._price_fetcher: PriceFetcher = price_fetcher or get_price_fetcher(
            PRICE_CACHE_TTL
        )

        # Hybrid data fetcher
        self._data_fetcher: HybridFetcher = data_fetcher or get_hybrid_fetcher()
        self._logger.info("Data source: %s", self._data_fetcher)

        # Signal store for intelligent signal caching
        try:
            from src.persistence.signal_store import SignalStore

            self.signal_store = SignalStore()
            self._logger.info("Signal store initialized for smart caching")
        except Exception as e:
            self._logger.warning("Could not initialize signal store: %s", e)
            self.signal_store = None

        # --- Composed modules ---

        # State Manager (Phase 5)
        self._state_manager = StateManager(
            state_file=STATE_FILE,
            heartbeat_file=HEARTBEAT_FILE,
            decisions_file=DECISIONS_FILE,
            signals_file=SIGNALS_FILE,
            logger_instance=self._logger,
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
            cb_state_file = (
                Path(__file__).parent / "data" / "circuit_breaker_state.json"
            )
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
            logger_instance=self._logger,
        )
        # Wire up the regime reference
        self._entry_pipeline._current_regime_ref = lambda: self.current_regime

        # Exit Pipeline (Phase 4)
        self._exit_pipeline = ExitPipeline(
            config=self.config,
            scanner=self._scanner,
            calendar=self.calendar,
            entry_pipeline=self._entry_pipeline,
            state_manager=self._state_manager,
            portfolios=self.portfolios,
            logger_instance=self._logger,
        )

        cb_enabled = (
            self.circuit_breaker.config.enabled
            if hasattr(self.circuit_breaker, "config")
            else True
        )
        self._logger.info(
            "PaperTraderV4 initialized with $%s per portfolio (core-based)",
            f"{initial_capital:,.2f}",
        )
        self._logger.info("Loaded %s validated symbols", len(self.validated_symbols))
        self._logger.info(
            "Circuit breakers: %s", "enabled" if cb_enabled else "disabled"
        )

    def _load_validated_symbols(self) -> dict[str, str]:
        """Load validated symbols with their timeframes."""
        symbols = {}
        watchlist_path = Path(__file__).parent / "data" / "validated_watchlist.json"
        try:
            with open(watchlist_path, encoding="utf-8") as f:
                data = json.load(f)
                for sym in data.get("validated", []):
                    symbols[sym] = "5m"
                for sym in data.get("validated_4h", []):
                    symbols[sym] = "4h"
                for sym in data.get("validated_europe_4h", []):
                    symbols[sym] = "4h"
                for sym in data.get("validated_asia_1h", []):
                    symbols[sym] = "1h"
                for sym in data.get("validated_emerging_1h", []):
                    symbols[sym] = "1h"
                for sym in data.get("validated_futures_4h", []):
                    symbols[sym] = "4h"
                for sym in data.get("validated_forex_4h", []):
                    symbols[sym] = "4h"
                for sym in data.get("validated_cfds_4h", []):
                    symbols[sym] = "4h"
        except Exception as e:
            self._logger.error("Error loading watchlist: %s", e)
        return symbols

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
            time_diff = trip.resume_time - datetime.now()
            hours = int(time_diff.total_seconds() // 3600)
            mins = int((time_diff.total_seconds() % 3600) // 60)
            if hours > 0:
                resume_str = f"\nResumes: {trip.resume_time.strftime('%Y-%m-%d %H:%M')} ({hours}h {mins}m)"
            else:
                resume_str = (
                    f"\nResumes: {trip.resume_time.strftime('%H:%M')} ({mins}m)"
                )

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
        )

    def _log_decision(
        self,
        decision_type: str,
        portfolio_name: str,
        symbol: str,
        reason: str = "",
        details: dict = None,
    ) -> None:
        """Log a trading decision - delegates to StateManager."""
        self._state_manager.log_decision(
            decision_type=decision_type,
            portfolio_name=portfolio_name,
            symbol=symbol,
            reason=reason,
            details=details,
        )

    def _write_heartbeat(self, status: str) -> None:
        """Write heartbeat file - delegates to StateManager."""
        self._state_manager.write_heartbeat(status=status, portfolios=self.portfolios)

    def scan_for_signals(self) -> list[dict]:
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
                    positions=positions_dict,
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

    def _get_vix_level(self) -> float:
        """Get current VIX level."""
        try:
            vix_data = yf.Ticker("^VIX").history(period="1d")
            if not vix_data.empty and len(vix_data) >= 1:
                import pandas as pd

                vix = float(vix_data["Close"].iloc[-1])
                if not pd.isna(vix) and vix > 0:
                    self.current_vix = vix
                    return self.current_vix
            self._logger.debug("VIX data empty, using default 20.0")
            self.current_vix = 20.0
            return 20.0
        except Exception as e:
            self._logger.warning("VIX fetch error (using fail-close 30.0): %s", e)
            self.current_vix = 30.0
            return 30.0

    def _get_vix_adjustment(self) -> float:
        """Get position size multiplier based on VIX level."""
        vix = self.current_vix
        if vix <= 0:
            return 1.0
        return self.config.get_vix_position_multiplier(vix)

    def _get_transition_state(self) -> str:
        """Get current regime transition state for CARVER sizing."""
        regime = self.current_regime
        if regime == "BULL":
            return "BULL_ESTABLISHED"
        elif regime == "BEAR":
            return "BEAR_ESTABLISHED"
        return "SIDEWAYS"

    # =========================================================================
    # MAIN CYCLE + RUN
    # =========================================================================

    def run_cycle(self) -> None:
        """Run one trading cycle: update positions, scan, enter new."""
        self.scan_count += 1
        cycle_start = time.time()

        self._logger.info("--- Cycle %s ---", self.scan_count)

        try:
            # Update regime periodically
            now = datetime.now()
            if (
                self.last_regime_check is None
                or (now - self.last_regime_check).total_seconds() > 300
            ):
                try:
                    regime_state = self.regime_detector.get_full_regime()
                    if regime_state:
                        self.current_regime = regime_state.trend_regime.value

                    try:
                        crypto_regime_obj, _ = self.sector_regime.get_sector_regime(
                            "BTC-USD"
                        )
                        self.crypto_regime = crypto_regime_obj.value
                    except Exception as ce:
                        self._logger.debug("Crypto regime check error: %s", ce)

                    self._get_vix_level()
                    self.last_regime_check = now
                except Exception as e:
                    self._logger.debug("Regime check error: %s", e)

            # Process close requests from Telegram
            self._exit_pipeline.process_close_requests()

            # Update all positions
            self._exit_pipeline.update_all_positions()

            # Check sector movements
            self._exit_pipeline.check_sector_movements()

            # Scan for new signals
            signals = self.scan_for_signals()
            self.last_scan_time = datetime.now()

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
            cycle_entries: dict[str, list[str]] = {
                pname: [] for pname in self.portfolios
            }

            for signal_item in signals:
                symbol = signal_item.get("symbol", "")
                df = signal_item.get("_df")

                for pname, portfolio in self.portfolios.items():
                    try:
                        pf_cycle = cycle_entries[pname]

                        if pname == "conservative":
                            can, reason = self._entry_pipeline.can_enter_conservative(
                                signal_item, portfolio, cycle_entries=pf_cycle
                            )
                            if can:
                                entered = self._entry_pipeline.enter_position(
                                    portfolio, signal_item
                                )
                                if entered:
                                    pf_cycle.append(symbol)
                                self.save_state()
                            else:
                                self._log_decision(
                                    "SKIP", pname.upper(), symbol, reason
                                )

                        elif pname == "hybrid":
                            can, reason = self._entry_pipeline.can_enter_hybrid(
                                signal_item, portfolio, df=df, cycle_entries=pf_cycle
                            )
                            if can:
                                use_smart = is_crypto(symbol)
                                use_carver = not is_crypto(symbol)
                                entered = self._entry_pipeline.enter_position(
                                    portfolio,
                                    signal_item,
                                    use_smart_sizing=use_smart,
                                    use_carver_sizing=use_carver,
                                    df=df,
                                )
                                if entered:
                                    pf_cycle.append(symbol)
                                self.save_state()
                            else:
                                self._log_decision(
                                    "SKIP", pname.upper(), symbol, reason
                                )

                        elif pname == "smart":
                            can, reason = self._entry_pipeline.can_enter_smart(
                                signal_item, portfolio, df=df, cycle_entries=pf_cycle
                            )
                            if can:
                                entered = self._entry_pipeline.enter_position(
                                    portfolio, signal_item, use_smart_sizing=True, df=df
                                )
                                if entered:
                                    pf_cycle.append(symbol)
                                self.save_state()
                            else:
                                self._log_decision(
                                    "SKIP", pname.upper(), symbol, reason
                                )

                        elif pname == "carver":
                            can, reason = self._entry_pipeline.can_enter_carver(
                                signal_item, portfolio, cycle_entries=pf_cycle
                            )
                            if can:
                                entered = self._entry_pipeline.enter_position(
                                    portfolio,
                                    signal_item,
                                    use_carver_sizing=True,
                                    df=df,
                                )
                                if entered:
                                    pf_cycle.append(symbol)
                                self.save_state()
                            else:
                                self._log_decision(
                                    "SKIP", pname.upper(), symbol, reason
                                )

                        elif pname == "max":
                            can, reason = self._entry_pipeline.can_enter_max(
                                signal_item, portfolio, df=df, cycle_entries=pf_cycle
                            )
                            if can:
                                entered = self._entry_pipeline.enter_position(
                                    portfolio,
                                    signal_item,
                                    use_carver_sizing=True,
                                    df=df,
                                )
                                if entered:
                                    pf_cycle.append(symbol)
                                self.save_state()
                            else:
                                self._log_decision(
                                    "SKIP", pname.upper(), symbol, reason
                                )

                    except Exception as e:
                        self._logger.error(
                            "[%s] Entry error for %s: %s",
                            pname,
                            symbol,
                            e,
                            exc_info=True,
                        )

            # Save state
            self.save_state()

            # Reset error counter on success
            self.cycle_errors = 0

            cycle_time = time.time() - cycle_start
            self._logger.info("Cycle %s complete in %.1fs", self.scan_count, cycle_time)

        except Exception as e:
            self.cycle_errors += 1
            self._logger.error(
                "Cycle error (%s/%s): %s",
                self.cycle_errors,
                self.max_consecutive_errors,
                e,
                exc_info=True,
            )
            if self.cycle_errors >= self.max_consecutive_errors:
                self._logger.critical(
                    "CRITICAL: %s consecutive cycle errors, halting", self.cycle_errors
                )
                raise

    def print_status(self) -> None:
        """Print current portfolio status."""
        print("\n" + "=" * 80)
        print(f"  Paper Trader V4 - Status (Cycle {self.scan_count})")
        print(f"  Regime: {self.current_regime} | VIX: {self.current_vix:.1f}")
        print(f"  Last scan: {self.last_scan_time}")
        print("=" * 80)

        for _pname, portfolio in self.portfolios.items():
            equity = portfolio.get_equity()
            total_pnl = equity - portfolio.initial_capital
            pnl_pct = (total_pnl / portfolio.initial_capital) * 100
            wins = sum(1 for t in portfolio.trades if t.pnl >= 0)
            wr = (wins / len(portfolio.trades) * 100) if portfolio.trades else 0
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

        def handle_shutdown(signum, frame):
            sig_name = signal.Signals(signum).name
            self._logger.info("Received %s, initiating graceful shutdown...", sig_name)
            self._shutdown_requested = True

        signal.signal(signal.SIGTERM, handle_shutdown)
        signal.signal(signal.SIGINT, handle_shutdown)

        def cleanup():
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
        CONFIG_CHECK_INTERVAL = _cfg.timing.config_check_interval_seconds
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
                elif getattr(self, "_kill_switch_notified", False):
                    self._kill_switch_notified = False

                # Emergency drawdown halt check
                if self.scan_count > 0:
                    emergency_triggered = False
                    for pname, portfolio in self.portfolios.items():
                        ok, reason = self._entry_pipeline.check_emergency_halt(
                            portfolio
                        )
                        if not ok:
                            self._logger.warning(
                                "Emergency halt: %s - %s", pname, reason
                            )
                            KILL_SWITCH_FILE.write_text(
                                f"EMERGENCY HALT: {pname} - {reason}"
                            )
                            self.telegram.send(f"EMERGENCY HALT: {pname}\n{reason}")
                            emergency_triggered = True
                            break
                    if emergency_triggered:
                        self._write_heartbeat("emergency_halt")
                        time.sleep(EMERGENCY_HALT_SLEEP_SECONDS)
                        continue

                # Config hot-reload
                if time_module.time() - last_config_check >= CONFIG_CHECK_INTERVAL:
                    try:
                        if config_watcher.check_and_reload():
                            self.config = TradingConfig.from_config_yaml()
                            _reload_module_config()
                            self._logger.info("Config reloaded (TradingConfig + _cfg)")
                    except Exception as e:
                        self._logger.error("Config reload error: %s", e)
                    last_config_check = time_module.time()

                # Run cycle
                try:
                    self._logger.debug("Starting cycle %s...", cycle_count)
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

                # Heartbeat
                if time_module.time() - last_heartbeat >= HEARTBEAT_INTERVAL:
                    self._write_heartbeat("running")
                    last_heartbeat = time_module.time()

                # Periodic cleanup
                cleanup_interval = _cfg.daemon.cleanup_interval_seconds
                if time_module.time() - last_cleanup >= cleanup_interval:
                    self._state_manager.cleanup_old_data(
                        portfolios=self.portfolios,
                        cleanup_hours=_cfg.daemon.cleanup_threshold_hours,
                        correlation_cache=self._scanner._correlation_cache,
                        correlation_cache_lock=self._scanner._correlation_cache_lock,
                        correlation_cache_ttl=self._scanner._CORRELATION_CACHE_TTL,
                        signal_cache=self._scanner._signal_cache,
                        signal_cache_lock=self._scanner._signal_cache_lock,
                    )
                    last_cleanup = time_module.time()

                # Hourly log
                hourly_cycles = max(1, 3600 // interval)
                if cycle_count % hourly_cycles == 0:
                    equities = " ".join(
                        f"{n.upper()[:3]}=${p.get_equity():,.2f}"
                        for n, p in self.portfolios.items()
                    )
                    self._logger.info("Hourly: %s", equities)

                # Sleep in small increments for faster shutdown response
                for _ in range(interval):
                    if self._shutdown_requested:
                        break
                    time.sleep(1)

        except KeyboardInterrupt:
            self._logger.info("KeyboardInterrupt received")

        finally:
            self._logger.info("Performing graceful shutdown...")
            self._cleanup_done = True
            self.save_state()
            self._scanner.shutdown()
            self._write_heartbeat("stopped")
            self.telegram.send("<b>TRADEBOT V4 STOPPED</b>")
            self._logger.info("Shutdown complete")


# =============================================================================
# HELPERS
# =============================================================================


class TelegramNotifier:
    """Simple Telegram notification sender."""

    def __init__(self):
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
            return resp.ok
        except Exception as e:
            logger.debug("Telegram send error: %s", e)
            return False


def check_kill_switch() -> bool:
    """Check if kill switch file exists."""
    return Path(KILL_SWITCH_FILE).exists()


def write_heartbeat_standalone() -> None:
    """Write heartbeat file (standalone function for daemon_watchdog)."""
    try:
        data = {
            "timestamp": datetime.now().isoformat(),
            "version": "v4",
            "status": "running",
        }
        safe_write_json(str(HEARTBEAT_FILE), data)
    except Exception as e:
        logger.debug("Heartbeat standalone write error: %s", e)


# =============================================================================
# MAIN
# =============================================================================


def main():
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
    parser.add_argument(
        "--status", action="store_true", help="Show portfolio status and exit"
    )
    parser.add_argument("--reset", action="store_true", help="Reset all portfolios")
    parser.add_argument(
        "--dry-run", action="store_true", help="Log signals without executing trades"
    )

    args = parser.parse_args()

    # Status mode
    if args.status:
        trader = PaperTraderV4(initial_capital=args.capital)
        trader.print_status()
        return

    # Reset mode
    if args.reset:
        confirm = input("Reset all V4 portfolios? This deletes all state. (yes/no): ")
        if confirm.lower() == "yes":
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
    trader = PaperTraderV4(initial_capital=args.capital)
    # Uses _cfg for default scan interval
    interval = args.interval or _cfg.timing.scan_interval_seconds
    trader.run(interval=interval)


if __name__ == "__main__":
    main()
