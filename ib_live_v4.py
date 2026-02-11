#!/usr/bin/env python3
"""
IB LIVE V4 TRADER — src/core Integrated IB Gateway Trader
==========================================================

Single-portfolio IB trader using src/core modules for backtest/production
parity. Fixes the three critical problems in paper_trader_ib_live.py:

    1. Stop orders become orphaned → 3-layer stop protection
    2. Client ID proliferation     → Fixed client ID with zombie wait
    3. No src/core usage           → Full integration for parity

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
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import signal
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

# ── IB Integration ──────────────────────────────────────────────────────────
from ibkr.connector import IBKRConnector
from ibkr.order_monitor import OrderMonitor
from ibkr.orders import OrderManager, OrderRequest, OrderType, TimeInForce
from ibkr.position_bridge import IBOrderState, IBPositionBridge
from ibkr.symbol_router import create_ib_contract, parse_symbol

# ── Utilities ───────────────────────────────────────────────────────────────
from src.config import get_config

# ── Core Trading Logic (shared with backtests) ──────────────────────────────
from src.core.commission import calculate_commission
from src.core.constants import (
    BULL_ETFS,
    INVERSE_ETFS,
    SECTOR_MAP,
)
from src.core.entry_filters import (
    EntryDecision,
    can_enter_carver,
    can_enter_conservative,
    can_enter_hybrid,
    can_enter_max,
    can_enter_smart,
)
from src.core.exit_engine import check_smart_partial_exit, evaluate_exit
from src.core.futures_roll import get_front_month, should_roll
from src.core.position_sizer import (
    calculate_carver_size,
    calculate_cfd_size,
    calculate_futures_size,
    calculate_smart_size,
    calculate_standard_size,
    get_transition_multiplier,
)
from src.core.symbol_classifier import (
    CORRELATED_PAIRS,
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
from src.core.trading_config import TradingConfig
from src.core.types import ExitDecision, PortfolioSnapshot, Position, Trade
from src.utils.currency import get_fx_rate, get_price_in_usd
from src.utils.file_io import append_jsonl, safe_read_json, safe_write_json

# ── Telegram Notifications (optional — never crash trader) ───────────────────
try:
    from src.utils.notification_queue import (
        add_entry_notification,
        add_exit_notification,
        add_notification,
        add_partial_exit_notification,
    )

    _NOTIFICATIONS_AVAILABLE = True
except ImportError:
    _NOTIFICATIONS_AVAILABLE = False

try:
    from src.signals.validation import validate_signal
except ImportError:
    validate_signal = None

try:
    from src.utils.validation import OHLCVValidator

    _ohlcv_validator = OHLCVValidator()
except ImportError:
    _ohlcv_validator = None

# ── Optional Dependencies (fail gracefully) ─────────────────────────────────
try:
    from src.calendar.trading_calendar import TradingCalendar
except ImportError:
    TradingCalendar = None

try:
    from src.market_data.hybrid_fetcher import HybridFetcher
except ImportError:
    HybridFetcher = None

try:
    from src.regime.market_regime import MarketRegimeDetector
except ImportError:
    MarketRegimeDetector = None

try:
    from src.regime.market_regime import SectorRegimeDetector
except ImportError:
    SectorRegimeDetector = None

try:
    from src.risk.circuit_breaker import CircuitBreakerManager
except ImportError:
    CircuitBreakerManager = None

try:
    from src.signals.unified_scorer import UnifiedSignalScorer
except ImportError:
    UnifiedSignalScorer = None

try:
    from src.utils.price_fetcher import PriceFetcher
except ImportError:
    PriceFetcher = None

# ── Logging ─────────────────────────────────────────────────────────────────
logger = logging.getLogger("ib_live_v4")

# Project root for file paths
PROJECT_ROOT = Path(__file__).parent

# ── Constants (from src.core.constants + src.utils.currency) ──────────────────
# INVERSE_ETFS, BULL_ETFS, SECTOR_MAP imported from src.core.constants.
# get_price_in_usd imported from src.utils.currency.

MAX_PER_SECTOR = 2
MAX_LEVERAGED_ETFS = 1
MIN_TREND_BARS = 50
BATCH_TIMEOUT = 180
REOPEN_COOLDOWN_MINUTES = 30

# Kill switch file - same as paper_trader_v4.py
KILL_SWITCH_FILE = Path("STOP_TRADING")


# =============================================================================
# MAIN TRADER CLASS
# =============================================================================


class IBLiveTraderV4:
    """IB Live Trader V4 — single portfolio with src/core parity.

    Uses dependency injection for all major components, following the
    same pattern as PaperTraderV4.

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
    ):
        self.portfolio_name = portfolio_name.upper()
        self.config = config
        self.logger = logger_instance or logger
        self.dry_run = dry_run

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

        # ── Equity ──────────────────────────────────────────────────────
        self.virtual_equity_mode = virtual_equity is not None
        self.initial_capital = virtual_equity or 10000.0
        self.equity = self.initial_capital
        self.cash = self.initial_capital
        self.total_commissions = 0.0
        self.peak_equity = self.initial_capital
        self.day_start_equity = self.initial_capital
        self.day_start_date = datetime.now().strftime("%Y-%m-%d")

        # ── Positions & Trades ──────────────────────────────────────────
        self.positions: dict[str, IBPositionBridge] = {}
        self.trades: list[Trade] = []
        self.recently_closed: dict[str, datetime] = {}
        self.consecutive_losses = 0
        self.cooling_until: datetime | None = None

        # ── Regime State ────────────────────────────────────────────────
        self.current_regime = "SIDEWAYS"
        self.current_vix = 20.0

        # ── Validated Symbols ──────────────────────────────────────────
        self.validated_symbols = self._load_validated_symbols()

        # ── Contract Cache ──────────────────────────────────────────────
        self._contract_cache: dict[str, object] = {}

        # ── Reconciliation: track consecutive mismatch counts ──────────
        self._recon_missing_counts: dict[str, int] = {}
        _RECON_AUTO_REMOVE_THRESHOLD = 3  # auto-remove after N consecutive misses
        self._recon_auto_remove_threshold = _RECON_AUTO_REMOVE_THRESHOLD

        # ── App Config (for I/O-dependent values not in TradingConfig) ──
        app_cfg = get_config()
        self._app_cfg = app_cfg  # For circuit_breakers, market_hours, etc.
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

        # ── Persistent Thread Pool (CLAUDE.md #8: no per-cycle creation) ─
        self._fetch_executor = ThreadPoolExecutor(max_workers=4)

        # ── Notification dedup (notify once per state change) ────────────
        self._cb_notified: bool = False  # True = already notified about active CB
        self._cb_reason: str = ""  # Current CB reason (for /status heartbeat)
        self._cooling_notified: bool = False  # True = already notified about cooling

        # ── Crypto auto-disable (session-level) ───────────────────────
        # Set to True after IB account-level rejection (EUR account, etc.)
        self._crypto_disabled: bool = False
        self._crypto_disable_reason: str = ""

        # ── Thread Safety ──────────────────────────────────────────────
        self._positions_lock = threading.Lock()

        # ── Shutdown ────────────────────────────────────────────────────
        self._shutdown_requested = False

        self.logger.info(
            "IBLiveTraderV4 initialized: portfolio=%s, dry_run=%s, equity=$%s",
            self.portfolio_name,
            self.dry_run,
            f"{self.initial_capital:,.2f}",
        )

    # =========================================================================
    # TELEGRAM NOTIFICATIONS
    # =========================================================================

    def _notify(
        self, message: str, notif_type: str = "SYSTEM", symbol: str = ""
    ) -> None:
        """Send a system-level notification to Telegram via the file queue.

        Wraps in try/except so a notification failure never crashes the trader.
        For trade entry/exit, use the typed helpers instead (add_entry_notification, etc.).
        """
        if not _NOTIFICATIONS_AVAILABLE:
            return
        try:
            add_notification(
                {
                    "type": notif_type,
                    "portfolio": f"IB_{self.portfolio_name}",
                    "symbol": symbol,
                    "message": message,
                }
            )
        except Exception:
            self.logger.debug("Notification error", exc_info=True)

    def _notify_entry(
        self,
        symbol: str,
        price: float,
        shares: float,
        direction: str,
        stop_loss: float,
        target: float = 0,
        score: float = 0,
        risk_reward: float = 0,
        quality: str = "",
        multiplier: float = 1.0,
        margin_cost: float = 0.0,
    ) -> None:
        """Send trade entry notification to Telegram."""
        if not _NOTIFICATIONS_AVAILABLE:
            return
        try:
            add_entry_notification(
                portfolio=f"IB_{self.portfolio_name}",
                symbol=symbol,
                price=price,
                shares=shares,
                direction=direction,
                stop_loss=stop_loss,
                target=target,
                score=score,
                risk_reward=risk_reward,
                quality=quality,
                multiplier=multiplier,
                margin_cost=margin_cost,
            )
        except Exception:
            self.logger.debug("Notification error", exc_info=True)

    def _notify_exit(
        self,
        symbol: str,
        pnl: float,
        pnl_pct: float,
        reason: str,
        entry_price: float,
        exit_price: float,
        direction: str = "long",
        entry_time: str = "",
    ) -> None:
        """Send trade exit notification to Telegram."""
        if not _NOTIFICATIONS_AVAILABLE:
            return
        try:
            add_exit_notification(
                portfolio=f"IB_{self.portfolio_name}",
                symbol=symbol,
                pnl=pnl,
                pnl_pct=pnl_pct,
                reason=reason,
                entry_price=entry_price,
                exit_price=exit_price,
                direction=direction,
                entry_time=entry_time,
            )
        except Exception:
            self.logger.debug("Notification error", exc_info=True)

    def _notify_partial_exit(
        self,
        symbol: str,
        pnl_pct: float,
        shares_closed_pct: float = 50.0,
        pnl: float = 0,
    ) -> None:
        """Send partial exit notification to Telegram."""
        if not _NOTIFICATIONS_AVAILABLE:
            return
        try:
            add_partial_exit_notification(
                portfolio=f"IB_{self.portfolio_name}",
                symbol=symbol,
                pnl_pct=pnl_pct,
                shares_closed_pct=shares_closed_pct,
                pnl=pnl,
            )
        except Exception:
            self.logger.debug("Notification error", exc_info=True)

    # =========================================================================
    # STATE MANAGEMENT
    # =========================================================================

    def load_state(self) -> None:
        """Load persisted state from JSON file."""
        if not self.state_file.exists():
            self.logger.info("No state file found, starting fresh")
            return

        try:
            state = safe_read_json(str(self.state_file))
            if not state:
                return

            # Restore equity
            self.equity = state.get("equity", self.initial_capital)
            self.cash = state.get("cash", self.equity)
            self.total_commissions = state.get("total_commissions", 0.0)
            self.peak_equity = state.get("peak_equity", self.equity)
            self.consecutive_losses = state.get("consecutive_losses", 0)
            self.day_start_equity = state.get("day_start_equity", self.equity)
            self.day_start_date = state.get(
                "day_start_date", datetime.now().strftime("%Y-%m-%d")
            )

            # Restore positions
            for sym, bridge_data in state.get("positions", {}).items():
                try:
                    self.positions[sym] = IBPositionBridge.from_dict(bridge_data)
                except Exception as e:
                    self.logger.error("Failed to restore position %s: %s", sym, e)

            # Restore trades (Trade.from_dict handles unknown fields + datetimes)
            for trade_data in state.get("trades", []):
                try:
                    self.trades.append(Trade.from_dict(trade_data))
                except Exception as e:
                    self.logger.error("Failed to restore trade: %s", e)

            # Restore recently closed
            for sym, ts in state.get("recently_closed", {}).items():
                try:
                    self.recently_closed[sym] = datetime.fromisoformat(ts)
                except (ValueError, TypeError):
                    self.logger.debug(
                        "Invalid recently_closed timestamp for %s: %s", sym, ts
                    )

            self.logger.info(
                "State loaded: %s positions, %s trades, equity=$%s",
                len(self.positions),
                len(self.trades),
                f"{self.equity:,.2f}",
            )

        except Exception as e:
            self.logger.error("Error loading state: %s", e, exc_info=True)

    def save_state(self) -> None:
        """Persist state to JSON file."""
        try:
            state = {
                "schema_version": 1,
                "version": "ib_live_v4",
                "portfolio": self.portfolio_name,
                "timestamp": datetime.now().isoformat(),
                "equity": self.equity,
                "cash": self.cash,
                "total_commissions": self.total_commissions,
                "peak_equity": self.peak_equity,
                "consecutive_losses": self.consecutive_losses,
                "day_start_equity": self.day_start_equity,
                "day_start_date": self.day_start_date,
                "positions": {
                    sym: bridge.to_dict() for sym, bridge in self.positions.items()
                },
                "trades": [
                    {
                        k: (v.isoformat() if isinstance(v, datetime) else v)
                        for k, v in {
                            "symbol": t.symbol,
                            "direction": t.direction,
                            "entry_price": t.entry_price,
                            "exit_price": t.exit_price,
                            "shares": t.shares,
                            "pnl": t.pnl,
                            "pnl_pct": t.pnl_pct,
                            "exit_reason": t.exit_reason,
                            "entry_time": t.entry_time,
                            "exit_time": t.exit_time,
                            "entry_commission": t.entry_commission,
                            "exit_commission": t.exit_commission,
                            "signal_quality": t.signal_quality,
                            "signal_score": t.signal_score,
                            "signal_price": t.signal_price,
                            "mae": t.mae,
                            "mfe": t.mfe,
                            "is_partial": t.is_partial,
                            "position_id": t.position_id,
                            "multiplier": t.multiplier,
                        }.items()
                    }
                    for t in self.trades[-100:]  # Keep last 100 trades
                ],
                "recently_closed": {
                    sym: ts.isoformat() for sym, ts in self.recently_closed.items()
                },
            }
            # Create timestamped backup (keep last 5)
            if self.state_file.exists():
                try:
                    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                    backup = self.state_file.parent / f"ib_live_v4.{ts}.backup"
                    shutil.copy2(self.state_file, backup)
                    backups = sorted(self.state_file.parent.glob("ib_live_v4.*.backup"))
                    for old in backups[:-5]:
                        old.unlink(missing_ok=True)
                except OSError as e:
                    self.logger.debug("Backup cleanup error: %s", e)

            safe_write_json(str(self.state_file), state)
        except Exception as e:
            self.logger.error("Error saving state: %s", e, exc_info=True)

    def _log_decision(
        self,
        dtype: str,
        symbol: str,
        reason: str,
        details: dict | None = None,
    ) -> None:
        """Append entry to decisions JSONL log."""
        record = {
            "timestamp": datetime.now().isoformat(),
            "type": dtype,
            "portfolio": self.portfolio_name,
            "symbol": symbol,
            "reason": reason,
        }
        if details:
            record["details"] = details
        try:
            # Rotate decisions file if > 10MB
            if (
                self.decisions_file.exists()
                and self.decisions_file.stat().st_size > 10 * 1024 * 1024
            ):
                backup = self.decisions_file.with_suffix(".jsonl.bak")
                shutil.copy2(str(self.decisions_file), str(backup))
                self.decisions_file.write_text("")
                self.logger.info("Rotated IB decisions file (>10MB)")

            append_jsonl(str(self.decisions_file), record)
        except Exception as e:
            self.logger.debug("Failed to log decision: %s", e)

    def _write_heartbeat(self, status: str = "running") -> None:
        """Write heartbeat file for watchdog monitoring.

        Args:
            status: Current daemon state. One of: running, connecting,
                    reconnecting, error. The watchdog can use this to
                    distinguish between a healthy daemon and one that is
                    stuck reconnecting.
        """
        try:
            hb_data = {
                "timestamp": datetime.now().isoformat(),
                "portfolio": self.portfolio_name,
                "positions": len(self.positions),
                "equity": round(self.equity, 2),
                "dry_run": self.dry_run,
                "status": status,
            }
            # Add active alerts for /status display
            if self._cb_notified:
                hb_data["circuit_breaker"] = self._cb_reason
            if self._cooling_notified and self.cooling_until:
                remaining = (self.cooling_until - datetime.now()).total_seconds() / 60
                hb_data["cooling_minutes"] = max(0, round(remaining))
            safe_write_json(str(self.heartbeat_file), hb_data)
        except Exception as e:
            self.logger.debug("Failed to write heartbeat: %s", e)

    # =========================================================================
    # CLOSE REQUEST PROCESSING (from Telegram /close SYM IB)
    # =========================================================================

    def _process_close_requests(self) -> None:
        """Process manual close requests from Telegram.

        Reads data/ib_close_requests.json, clears it immediately, then
        executes _execute_full_exit() for each matching position.
        """
        close_file = self.state_file.parent / "ib_close_requests.json"
        if not close_file.exists():
            return

        try:
            requests = safe_read_json(str(close_file))
            if not requests:
                return

            # Clear file immediately to prevent re-processing
            safe_write_json(str(close_file), [])

            for req in requests:
                symbol = req.get("symbol", "")
                if symbol in self.positions:
                    bridge = self.positions[symbol]
                    # Get current price for P&L calculation
                    current_price = bridge.position.current_price
                    if self.price_fetcher:
                        try:
                            fetched = self.price_fetcher.get_price(symbol)
                            if fetched and fetched > 0:
                                current_price = float(fetched)
                        except Exception as e:
                            self.logger.debug(
                                "Price fetch failed for %s: %s", symbol, e
                            )

                    self.logger.info(
                        "[MANUAL CLOSE] %s @ $%.2f (requested via Telegram: %s)",
                        symbol,
                        current_price,
                        req.get("reason", "MANUAL"),
                    )
                    closed = self._execute_full_exit(
                        bridge=bridge,
                        exit_reason="MANUAL_TELEGRAM",
                        exit_price=current_price,
                    )
                    if not closed:
                        self.logger.info(
                            "[MANUAL CLOSE] %s close order pending "
                            "(GTC — will fill when market opens)",
                            symbol,
                        )
                else:
                    self.logger.warning(
                        "[MANUAL CLOSE] %s not found in positions (available: %s)",
                        symbol,
                        list(self.positions.keys()),
                    )
        except Exception as e:
            self.logger.error("Error processing close requests: %s", e, exc_info=True)

    # =========================================================================
    # PORTFOLIO SNAPSHOT (for src/core pure functions)
    # =========================================================================

    def _build_snapshot(self) -> PortfolioSnapshot:
        """Build a PortfolioSnapshot for src/core entry filter functions."""
        counts = self._count_positions()
        daily_pnl = self.equity - self.day_start_equity

        return PortfolioSnapshot(
            name=self.portfolio_name,
            equity=self.equity,
            cash=self.cash,
            num_positions=len(self.positions),
            num_crypto=counts["crypto"],
            num_stocks=counts["stocks"],
            num_us_stocks=counts["us_stocks"],
            num_international=counts["international"],
            num_leveraged=counts["leveraged"],
            num_futures=counts["futures"],
            num_forex=counts["forex"],
            num_cfds=counts["cfds"],
            open_symbols=list(self.positions.keys()),
            recent_trades=self.trades[-20:],
            recently_closed_symbols=self.recently_closed,
            peak_equity=self.peak_equity,
            daily_pnl=daily_pnl,
            weekly_pnl=0.0,
            consecutive_losses=self.consecutive_losses,
            last_loss_time=None,
        )

    def _count_positions(self) -> dict[str, int]:
        """Count positions by market type using core classifiers.

        Matches Portfolio.count_by_type() in src/paper_trading/portfolio.py.
        """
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
        for bridge in self.positions.values():
            sym = bridge.symbol
            if is_crypto(sym) or is_crypto_futures(sym):
                counts["crypto"] += 1
            elif is_futures(sym):
                counts["futures"] += 1
            elif is_forex(sym):
                counts["forex"] += 1
            elif is_cfd_index(sym):
                counts["cfds"] += 1
            elif is_leveraged_etf(sym, leveraged_set=set(self.config.leveraged_etfs)):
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
    # WATCHLIST & HELPERS
    # =========================================================================

    def _load_validated_symbols(self) -> dict[str, str]:
        """Load validated symbols with their timeframes from watchlist JSON."""
        symbols: dict[str, str] = {}
        watchlist_path = PROJECT_ROOT / "data" / "validated_watchlist.json"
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
            self.logger.error("Error loading watchlist: %s", e)
        self.logger.info("Loaded %s validated symbols", len(symbols))
        return symbols

    def _prequalify_contracts(self) -> None:
        """Qualify all watchlist contracts once at startup.

        Removes symbols IB doesn't recognize from validated_symbols.
        Populates contract cache so the scanner never attempts unknown symbols.
        """
        if self.dry_run or not self.connector:
            return

        symbols = list(self.validated_symbols.keys())
        removed = []
        for symbol in symbols:
            contract = self._get_contract(symbol)
            if contract is None:
                removed.append(symbol)

        for sym in removed:
            del self.validated_symbols[sym]
            self._contract_cache.pop(sym, None)

        if removed:
            self.logger.warning(
                "[STARTUP] Removed %d unsupported symbols: %s",
                len(removed),
                ", ".join(removed[:15])
                + (f" (+{len(removed) - 15} more)" if len(removed) > 15 else ""),
            )
        self.logger.info(
            "[STARTUP] %d/%d symbols qualified on IB",
            len(symbols) - len(removed),
            len(symbols),
        )

    def _whatif_check(
        self, contract, action: str, quantity: float, tif: str
    ) -> tuple[bool, str]:
        """Pre-validate order via IB's whatIf mechanism.

        Returns (ok, reason). On failure, reason contains the warning text.
        Fails open (returns True) if the whatIf check itself errors,
        so we don't block entries when IB's whatIf endpoint is flaky.
        """
        if self.dry_run or not self.connector:
            return True, ""
        try:
            from ib_async import MarketOrder

            test = MarketOrder(action=action, totalQuantity=quantity)
            test.tif = tif
            test.whatIf = True
            trade = self.connector.ib.placeOrder(contract, test)
            self.connector.ib.sleep(1.5)
            state = trade.orderState
            if state and state.warningText:
                warn = state.warningText
                if any(k in warn.upper() for k in ("UNAVAILABLE", "MARGIN", "INVALID")):
                    return False, warn
            return True, ""
        except Exception as e:
            self.logger.debug("whatIf check failed: %s", e)
            return True, ""  # Fail open — let real order try

    def _get_timeframe(self, symbol: str) -> str:
        """Get appropriate timeframe for a symbol."""
        if symbol in self.validated_symbols:
            return self.validated_symbols[symbol]
        if is_crypto(symbol) or is_crypto_futures(symbol):
            return "4h"
        if is_futures(symbol):
            return "4h"
        if is_forex(symbol):
            return "4h"
        if is_cfd_index(symbol):
            return "4h"
        if is_european(symbol):
            return "4h"
        if is_asian(symbol):
            return "1h"
        return "5m"

    @staticmethod
    def _calculate_atr(df, period: int = 14) -> float:
        """Calculate Average True Range using Wilder smoothing."""
        if df is None or len(df) < period + 1:
            return 0.0
        try:
            high = df["high"].values if "high" in df.columns else df["High"].values
            low = df["low"].values if "low" in df.columns else df["Low"].values
            close = df["close"].values if "close" in df.columns else df["Close"].values

            tr_list = []
            for i in range(1, len(df)):
                tr_list.append(
                    max(
                        high[i] - low[i],
                        abs(high[i] - close[i - 1]),
                        abs(low[i] - close[i - 1]),
                    )
                )

            atr = sum(tr_list[:period]) / period
            for t in tr_list[period:]:
                atr = (atr * (period - 1) + t) / period
            return float(atr)
        except Exception as e:
            logging.getLogger(__name__).debug(
                "ATR calculation failed: %s", e, exc_info=True
            )
            return 0.0

    @staticmethod
    def _calculate_efficiency_ratio(df, period: int = 10) -> float:
        """Calculate Perry Kaufman Efficiency Ratio."""
        if df is None or len(df) < period + 1:
            return 0.5
        try:
            close = df["close"].values if "close" in df.columns else df["Close"].values
            direction = abs(float(close[-1]) - float(close[-period - 1]))
            volatility = sum(
                abs(float(close[i]) - float(close[i - 1])) for i in range(-period, 0)
            )
            if volatility == 0:
                return 0.5
            return direction / volatility
        except Exception as e:
            logging.getLogger(__name__).debug(
                "Efficiency ratio calc failed: %s", e, exc_info=True
            )
            return 0.5

    # =========================================================================
    # ENTRY LOGIC (delegates to src/core)
    # =========================================================================

    def _can_enter(self, signal: dict) -> EntryDecision:
        """Dispatch to the appropriate src/core entry filter.

        Passes all I/O-derived context (regime, sector counts, leveraged
        counts) that the pure entry filters need to make decisions.
        """
        snapshot = self._build_snapshot()

        # Build sector counts from current positions
        sector_counts: dict[str, int] = {}
        for bridge in self.positions.values():
            sector = SECTOR_MAP.get(bridge.symbol, "other")
            sector_counts[sector] = sector_counts.get(sector, 0) + 1

        leveraged_set = set(self.config.leveraged_etfs)
        leveraged_count = sum(
            1
            for b in self.positions.values()
            if is_leveraged_etf(b.symbol, leveraged_set=leveraged_set)
        )

        common_kw: dict = {
            "current_regime": self.current_regime,
            "inverse_etfs": frozenset(INVERSE_ETFS),
            "bull_etfs": frozenset(BULL_ETFS),
            "sector_map": SECTOR_MAP,
            "sector_counts": sector_counts,
            "max_per_sector": MAX_PER_SECTOR,
            "max_leveraged": MAX_LEVERAGED_ETFS,
            "leveraged_count": leveraged_count,
        }

        dispatch = {
            "CONSERVATIVE": can_enter_conservative,
            "SMART": can_enter_smart,
            "HYBRID": can_enter_hybrid,
            "CARVER": can_enter_carver,
            "MAX": can_enter_max,
        }
        func = dispatch.get(self.portfolio_name)
        if func is None:
            return EntryDecision(
                can_enter=False, reason=f"Unknown portfolio: {self.portfolio_name}"
            )

        # SMART/HYBRID/MAX need df for A2/A3 momentum/volume checks
        if self.portfolio_name in ("SMART", "HYBRID", "MAX"):
            common_kw["df"] = signal.get("df")
        if self.portfolio_name == "MAX":
            common_kw["vix_level"] = self.current_vix

        return func(signal, snapshot, self.config, **common_kw)

    def _calculate_shares(self, signal: dict) -> float:
        """Calculate position size using src/core sizer."""
        entry_price = signal.get("entry_price", signal.get("price", 0))
        atr = signal.get("atr", 0)
        symbol = signal.get("symbol", "")

        # Crypto futures: integer contract sizing
        if is_crypto_futures(symbol):
            return calculate_futures_size(
                equity=self.equity,
                eth_price=entry_price,
                max_position_pct=self.config.positions.max_position_pct,
                multiplier=self.config.met_futures.multiplier,
                margin_per_contract=self.config.met_futures.margin_per_contract,
            )

        # CFD indices: margin-percentage sizing with notional cap
        if is_cfd_index(symbol):
            from src.core.futures_registry import get_cfd_spec

            cfd_spec = get_cfd_spec(symbol)
            if cfd_spec:
                return calculate_cfd_size(
                    equity=self.equity,
                    price=entry_price,
                    max_position_pct=self.config.positions.max_position_pct,
                    margin_pct=cfd_spec.margin_pct,
                    max_notional_pct=self.config.cfd.max_notional_pct,
                )
            return 0

        # CME futures: margin-based sizing from registry
        if is_futures(symbol) and not is_crypto_futures(symbol):
            from src.core.futures_registry import get_contract_spec

            fut_spec = get_contract_spec(symbol)
            if fut_spec:
                return calculate_futures_size(
                    equity=self.equity,
                    eth_price=entry_price,
                    max_position_pct=self.config.positions.max_position_pct,
                    multiplier=fut_spec.multiplier,
                    margin_per_contract=fut_spec.margin_per_contract,
                )
            return 0

        # Forex: ATR-based pip sizing from registry
        if is_forex(symbol):
            from src.core.futures_registry import get_forex_spec
            from src.core.position_sizer import calculate_forex_size

            fx_spec = get_forex_spec(symbol)
            if fx_spec and atr > 0:
                return calculate_forex_size(
                    equity=self.equity,
                    entry_price=entry_price,
                    atr=atr,
                    max_position_pct=self.config.positions.max_position_pct,
                    pip_size=fx_spec.pip_size,
                    min_lot=fx_spec.min_lot,
                )
            return 0

        if self.portfolio_name == "CARVER":
            shares = calculate_carver_size(
                equity=self.equity,
                entry_price=entry_price,
                atr=atr,
                trades_pnl=[t.pnl for t in self.trades],
                config=self.config,
                transition_multiplier=get_transition_multiplier(
                    self.current_regime, self.config
                ),
            )
        elif self.portfolio_name == "SMART":
            base = calculate_standard_size(
                equity=self.equity,
                entry_price=entry_price,
                max_position_pct=self.config.positions.max_position_pct,
            )
            shares = calculate_smart_size(base, signal.get("score", 0), self.config)
        elif self.portfolio_name == "MAX":
            shares = calculate_carver_size(
                equity=self.equity,
                entry_price=entry_price,
                atr=atr,
                trades_pnl=[t.pnl for t in self.trades],
                config=self.config,
                transition_multiplier=get_transition_multiplier(
                    self.current_regime, self.config
                ),
            )
        else:
            shares = calculate_standard_size(
                equity=self.equity,
                entry_price=entry_price,
                max_position_pct=self.config.positions.max_position_pct,
            )

        return max(shares, 0)

    def _execute_entry(self, symbol: str, signal: dict) -> bool:
        """Execute entry: size position, place bracket order, create bridge.

        Returns True if entry was successful.
        """
        entry_price = signal.get("entry_price", signal.get("price", 0))
        if entry_price <= 0:
            return False

        direction = "long" if signal.get("score", 0) > 0 else "short"
        shares = self._calculate_shares(signal)
        if shares <= 0:
            self._log_decision("SKIP", symbol, "Shares = 0")
            return False

        # IB spot crypto: max 8 decimal places (Error 10286 prevention)
        # All others (stocks, ETFs, futures): integer (Error 10243 prevention)
        if is_crypto(symbol) and not is_crypto_futures(symbol):
            shares = round(shares, 8)
        else:
            shares = int(shares)

        stop_loss = signal.get("stop_loss", 0)
        target = signal.get("target", 0)
        atr = signal.get("atr", 0)

        # Determine multiplier for notional value calculations
        multiplier = 1.0
        if is_crypto_futures(symbol):
            multiplier = self.config.met_futures.multiplier
        elif is_futures(symbol):
            from src.core.futures_registry import get_contract_spec

            spec = get_contract_spec(symbol)
            multiplier = spec.multiplier if spec else 1.0
        elif is_cfd_index(symbol):
            from src.core.futures_registry import get_cfd_spec

            cfd_spec = get_cfd_spec(symbol)
            multiplier = cfd_spec.multiplier if cfd_spec else 1.0
        elif is_forex(symbol):
            from src.core.futures_registry import get_forex_spec

            fx_spec = get_forex_spec(symbol)
            multiplier = fx_spec.multiplier if fx_spec else 1.0

        # Commission estimate
        commission = calculate_commission(
            shares=shares,
            price=entry_price,
            symbol=symbol,
            schedule=self.config.commissions,
            leveraged_set=set(self.config.leveraged_etfs),
        )

        # Check cash (margin-based for derivatives, notional for stocks/crypto)
        margin_cost_unit = 0.0
        if is_cfd_index(symbol):
            from src.core.futures_registry import get_cfd_spec as _gcfd

            _cfd = _gcfd(symbol)
            _mpct = _cfd.margin_pct if _cfd else 5.0
            margin_cost_unit = entry_price * multiplier * (_mpct / 100)
            cost = shares * margin_cost_unit + commission
        elif is_futures(symbol):
            if is_crypto_futures(symbol):
                margin_cost_unit = self.config.met_futures.margin_per_contract
            else:
                from src.core.futures_registry import get_contract_spec as _gfut

                _fs = _gfut(symbol)
                margin_cost_unit = (
                    _fs.margin_per_contract if _fs else entry_price * multiplier
                )
            cost = shares * margin_cost_unit + commission
        else:
            cost = shares * entry_price * multiplier + commission
        if cost > self.cash:
            self._log_decision(
                "SKIP", symbol, f"Insufficient cash: ${cost:.2f} > ${self.cash:.2f}"
            )
            return False

        # Reject positions too small to overcome fees
        position_value = shares * entry_price * multiplier
        min_val = self.config.positions.min_position_value
        if position_value < min_val:
            self._log_decision(
                "SKIP",
                symbol,
                f"Position too small: ${position_value:.0f} < ${min_val:.0f}",
            )
            return False

        # ── Create core Position ────────────────────────────────────────
        position = Position(
            symbol=symbol,
            direction=direction,
            entry_price=entry_price,
            shares=shares,
            stop_loss=stop_loss,
            target=target,
            entry_time=datetime.now(),
            entry_commission=commission,
            atr=atr,
            signal_quality=signal.get("entry_quality", ""),
            signal_score=signal.get("score", 0),
            signal_price=signal.get("signal_price", entry_price),
            contract_month=(
                get_front_month(datetime.now().date())
                if is_crypto_futures(symbol)
                else ""
            ),
            multiplier=multiplier,
            margin_cost=margin_cost_unit,
        )

        # ── Place IB Bracket Order ──────────────────────────────────────
        parent_order_id = 0
        sl_order_id = None
        tp_order_id = None

        if not self.dry_run and self.order_manager:
            contract = self._get_contract(symbol)
            if contract is None:
                self._log_decision("SKIP", symbol, "Failed to create IB contract")
                return False

            action = "BUY" if direction == "long" else "SELL"
            # Crypto futures use DAY TIF (like stocks), spot crypto uses GTC
            is_spot_crypto = is_crypto(symbol) and not is_crypto_futures(symbol)
            tif = TimeInForce.GTC if is_spot_crypto else TimeInForce.DAY

            # Pre-validate via whatIf (catches margin/account issues without order spam)
            whatif_ok, whatif_reason = self._whatif_check(
                contract, action, shares, tif.value
            )
            if not whatif_ok:
                self._log_decision("SKIP", symbol, f"whatIf rejected: {whatif_reason}")
                if is_spot_crypto and not self._crypto_disabled:
                    self._crypto_disabled = True
                    self._crypto_disable_reason = whatif_reason
                    self.logger.warning(
                        "[CRYPTO] DISABLED for session (whatIf): %s",
                        self._crypto_disable_reason,
                    )
                    self._notify(
                        "CRYPTO DISABLED for session — account cannot trade crypto"
                    )
                return False

            # IB spot crypto BUY MKT requires cashQty (USD amount to spend)
            # Crypto futures use totalQuantity (integer contracts)
            cash_qty = None
            if is_spot_crypto and action == "BUY":
                cash_qty = shares * entry_price

            # ── Convert USD prices to contract's native currency ─────
            # Signal prices are in USD (converted by scanner via
            # get_price_in_usd). IB API interprets bracket order prices
            # in the contract's trading currency (EUR for .MC/.MI/.PA,
            # GBP for .L, JPY for .T, etc.). We must convert back.
            fx_rate = get_fx_rate(symbol)
            if fx_rate != 1.0 and fx_rate > 0:
                ib_stop_loss = stop_loss / fx_rate
                ib_target = target / fx_rate
            else:
                ib_stop_loss = stop_loss
                ib_target = target

            # Spot crypto: no bracket order (IB Error 10292 — stops not supported)
            # Crypto futures: USE bracket orders (CME regulated, hardware stops)
            if is_spot_crypto:
                order_req = OrderRequest(
                    contract=contract,
                    action=action,
                    quantity=shares,
                    order_type=OrderType.MARKET,
                    time_in_force=tif,
                    cash_qty=cash_qty,
                )
            else:
                order_req = OrderRequest(
                    contract=contract,
                    action=action,
                    quantity=shares,
                    order_type=OrderType.MARKET,
                    stop_loss=ib_stop_loss,
                    take_profit=ib_target,
                    time_in_force=tif,
                    cash_qty=cash_qty,
                )

            parent_order_id = self.order_manager.create_order(order_req)
            if not parent_order_id:
                self._log_decision("SKIP", symbol, "Order placement failed")
                return False

            # ── Wait for fill confirmation ─────────────────────────────
            # IB validates orders asynchronously (50-140ms). placeOrder()
            # returns an ID immediately but the order may be rejected.
            # We MUST confirm the parent is Filled before recording state.
            fill_ok = self.order_manager.wait_for_fill(
                parent_order_id, timeout=self.bracket_order_timeout
            )

            # If not filled yet, check if order is still alive (repricing, etc.)
            # IB Error 399 = exchange repriced the order (still live, may fill).
            # Give it one more timeout period before giving up.
            if not fill_ok:
                status_info = self.order_manager.get_order_status(parent_order_id)
                status_str = status_info.status if status_info else "Unknown"

                # "Submitted" / "PreSubmitted" = order still live at exchange
                if status_str in ("Submitted", "PreSubmitted"):
                    self.logger.warning(
                        "ENTRY WAIT: %s order %s still %s — "
                        "waiting %ds more (repricing/slow fill)",
                        symbol,
                        parent_order_id,
                        status_str,
                        self.bracket_order_timeout,
                    )
                    fill_ok = self.order_manager.wait_for_fill(
                        parent_order_id, timeout=self.bracket_order_timeout
                    )

            if not fill_ok:
                status_info = self.order_manager.get_order_status(parent_order_id)
                status_str = status_info.status if status_info else "Unknown"

                # Check for partial fill before cancelling
                if status_str == "PartiallyFilled":
                    filled_qty = (
                        status_info.filled if hasattr(status_info, "filled") else 0
                    )
                    self.logger.warning(
                        "[ENTRY] %s: Partial fill %s/%s -- cancelling remainder, "
                        "reconciliation will import partial position",
                        symbol,
                        filled_qty,
                        shares,
                    )

                reject_reason = self.order_manager.get_last_error(parent_order_id)
                self.logger.error(
                    "ENTRY REJECTED: %s parent order %s status=%s reason=%s "
                    "(not filled — aborting entry)",
                    symbol,
                    parent_order_id,
                    status_str,
                    reject_reason or "unknown",
                )
                self._log_decision(
                    "SKIP",
                    symbol,
                    f"Order not filled: status={status_str}, reason={reject_reason}",
                )
                # Cancel any lingering bracket orders
                try:
                    self.order_manager.cancel_order(parent_order_id)
                except Exception:
                    self.logger.warning(
                        "Failed to cancel lingering order %s for %s",
                        parent_order_id,
                        symbol,
                        exc_info=True,
                    )

                # Auto-disable spot crypto if account-level rejection
                # (Crypto futures trade on CME — not affected by spot restrictions)
                if is_spot_crypto and not self._crypto_disabled:
                    reject_upper = (reject_reason or "").upper()
                    if any(
                        k in reject_upper
                        for k in (
                            "UNAVAILABLE",
                            "INVALID ACCOUNT",
                            "MARGIN CALCULATION",
                        )
                    ):
                        self._crypto_disabled = True
                        self._crypto_disable_reason = reject_reason or status_str
                        self.logger.warning(
                            "[CRYPTO] DISABLED for session: %s",
                            self._crypto_disable_reason,
                        )
                        self._notify(
                            "CRYPTO DISABLED for session — account cannot trade crypto"
                        )

                return False

            # Bracket child IDs (stocks + crypto futures — spot crypto uses software stops)
            if not is_spot_crypto:
                bracket = self.order_manager.wait_for_bracket_ids(
                    parent_order_id, timeout=self.bracket_order_timeout
                )
                sl_order_id = bracket.get("sl_order_id")
                tp_order_id = bracket.get("tp_order_id")

                if sl_order_id is None:
                    self.logger.warning(
                        "SL order ID null for %s — placing protective stop",
                        symbol,
                    )
                    sl_order_id = self._place_protective_stop(
                        symbol, direction, shares, stop_loss
                    )

                # Track in order monitor
                if self.order_monitor and sl_order_id:
                    self.order_monitor.track(sl_order_id, symbol)
            else:
                self.logger.info(
                    "[ENTRY] %s: Software-managed stop @ $%.4f "
                    "(no IB bracket for spot crypto)",
                    symbol,
                    stop_loss,
                )

        # ── Create Bridge ───────────────────────────────────────────────
        bridge = IBPositionBridge(
            position=position,
            orders=IBOrderState(
                parent_order_id=parent_order_id,
                sl_order_id=sl_order_id,
                tp_order_id=tp_order_id,
                state="OPEN",
            ),
            last_ib_stop_price=stop_loss,
        )

        self.positions[symbol] = bridge
        self.cash -= cost
        self.total_commissions += commission

        self._log_decision(
            "ENTER",
            symbol,
            f"{direction} @ ${entry_price:.2f}",
            details={
                "shares": round(shares, 4),
                "stop_loss": round(stop_loss, 2),
                "target": round(target, 2),
                "commission": round(commission, 2),
                "score": signal.get("score", 0),
                "quality": signal.get("entry_quality", ""),
            },
        )

        self.logger.info(
            "ENTRY: %s %s x%.4f @ $%.2f (SL=$%.2f, TP=$%.2f)",
            symbol,
            direction.upper(),
            shares,
            entry_price,
            stop_loss,
            target,
        )

        # Telegram notification
        self._notify_entry(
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

        self.save_state()
        return True

    # =========================================================================
    # EXIT LOGIC (delegates to src/core)
    # =========================================================================

    def _update_all_positions(self) -> None:
        """Evaluate exits for all open positions using src/core exit engine."""
        for symbol in list(self.positions.keys()):
            bridge = self.positions.get(symbol)
            if bridge is None:
                continue

            # Check CLOSING positions for fill completion
            if bridge.orders.state == "CLOSING" and bridge.orders.parent_order_id:
                try:
                    status = self.order_manager.get_order_status(
                        bridge.orders.parent_order_id
                    )
                    if status and status.status == "Filled":
                        self.logger.info(
                            "[CLOSING] %s close order filled -- completing exit", symbol
                        )
                        exit_price = (
                            status.avg_fill_price
                            if status.avg_fill_price and status.avg_fill_price > 0
                            else bridge.position.current_price
                        )
                        self._complete_closing_exit(bridge, exit_price)
                except Exception as e:
                    self.logger.debug("CLOSING check error for %s: %s", symbol, e)
                continue

            if not bridge.is_open:
                continue

            try:
                self._update_position(bridge)
            except Exception as e:
                self.logger.error("Error updating %s: %s", symbol, e, exc_info=True)

    def _update_position(self, bridge: IBPositionBridge) -> None:
        """Update a single position: price tracking, exit evaluation, stop sync."""
        pos = bridge.position
        symbol = pos.symbol

        # ── Auto-roll futures before expiry ────────────────────────────
        if is_futures(symbol) and pos.contract_month:
            if is_crypto_futures(symbol):
                _roll_days = self.config.met_futures.roll_days_before_expiry
            else:
                from src.core.futures_registry import get_contract_spec as _gcs

                _fspec = _gcs(symbol)
                _roll_days = _fspec.roll_days if _fspec else 5
            roll_needed, next_month = should_roll(
                pos.contract_month,
                datetime.now().date(),
                _roll_days,
            )
            if roll_needed:
                self.logger.info(
                    "[ROLL] %s: Rolling %s → %s",
                    symbol,
                    pos.contract_month,
                    next_month,
                )
                self._roll_futures_position(bridge, next_month)
                return  # Skip normal exit eval this cycle

        # Fetch current price
        current_price = self._get_current_price(symbol)
        if current_price <= 0:
            return

        pos.update_price_tracking(current_price)

        # ── EOD check: close positions near market close ─────────────────
        # Exempt: crypto, crypto futures, CME futures, forex, CFD indices
        _eod_exempt = (
            is_crypto(symbol)
            or is_crypto_futures(symbol)
            or is_futures(symbol)
            or is_forex(symbol)
            or is_cfd_index(symbol)
        )
        if not _eod_exempt and self.calendar:
            try:
                eod_minutes = self._app_cfg.market_hours.eod_close_minutes
                should_close, eod_reason = self.calendar.should_close_for_eod(
                    symbol, minutes_before_close=eod_minutes
                )
                if should_close:
                    self.logger.info(
                        "[EOD] %s: Closing position — %s", symbol, eod_reason
                    )
                    reason = f"EOD_CLOSE ({eod_reason})"
                    closed = self._execute_full_exit(bridge, reason, current_price)
                    if not closed:
                        self.logger.info(
                            "[EOD] %s deferred — close order pending", symbol
                        )
                    return
            except Exception as e:
                self.logger.debug("EOD check error for %s: %s", symbol, e)

        # ── Protective close: loss + high VIX for overnight stocks ────────
        if not is_crypto(symbol) and not is_crypto_futures(symbol):
            oh_cfg = self._app_cfg._raw.get("overnight_holding", {})
            if oh_cfg.get("enabled", False):
                prot_cfg = oh_cfg.get("protective_close", {})
                if prot_cfg.get("enabled", True):
                    pnl_pct = (
                        pos.get_pnl_pct(current_price)
                        if hasattr(pos, "get_pnl_pct")
                        else 0
                    )
                    # Rule 1: Loss + High VIX
                    lv_cfg = prot_cfg.get("loss_volatility", {})
                    if lv_cfg.get("enabled", True):
                        min_loss = lv_cfg.get("min_loss_pct", 0.0)
                        vix_thr = lv_cfg.get("vix_threshold", 25.0)
                        if pnl_pct < min_loss and self.current_vix > vix_thr:
                            reason = f"PROTECTIVE_CLOSE (loss {pnl_pct:.2f}% + VIX={self.current_vix:.1f})"
                            self.logger.info("[PROTECT] %s: %s", symbol, reason)
                            self._execute_full_exit(bridge, reason, current_price)
                            return
                    # Rule 2: Flat position (held 4h+, < 0.5% move)
                    flat_cfg = prot_cfg.get("flat_position", {})
                    if flat_cfg.get("enabled", True) and pos.entry_time:
                        hold_h = (
                            datetime.now() - pos.entry_time
                        ).total_seconds() / 3600
                        min_h = flat_cfg.get("min_hold_hours", 4)
                        max_move = flat_cfg.get("max_movement_pct", 0.5)
                        if hold_h >= min_h and abs(pnl_pct) < max_move:
                            reason = (
                                f"PROTECTIVE_CLOSE (flat {hold_h:.1f}h, {pnl_pct:.2f}%)"
                            )
                            self.logger.info("[PROTECT] %s: %s", symbol, reason)
                            self._execute_full_exit(bridge, reason, current_price)
                            return

        # ── Portfolio-specific partial exits ─────────────────────────────
        if self.portfolio_name in ("SMART", "HYBRID", "CARVER", "MAX"):
            partial = check_smart_partial_exit(pos, current_price, self.config)
            if partial.should_exit and partial.is_partial:
                self._execute_partial_exit(bridge, partial, current_price)
                return  # Don't evaluate full exit this cycle

        # ── Main exit evaluation (src/core) ──────────────────────────────
        decision = evaluate_exit(
            position=pos,
            current_price=current_price,
            config=self.config,
            now=datetime.now(),
            portfolio_name=self.portfolio_name,
        )

        if decision.should_exit:
            exit_price = decision.exit_price or current_price
            # Signal-aware trailing: try reset/hold before exiting
            if "trailing" in (decision.exit_reason or "").lower():
                sa = self.config.signal_aware
                _pf_lower = self.portfolio_name.lower()
                _sa_pfs = [p.lower() for p in sa.portfolios]
                if (
                    sa.v1_enabled
                    and _pf_lower in _sa_pfs
                    and self._try_signal_aware_reset(pos, current_price)
                ):
                    return
                if (
                    sa.v2_enabled
                    and _pf_lower in _sa_pfs
                    and self._try_signal_aware_hold(pos, current_price)
                ):
                    return
            closed = self._execute_full_exit(bridge, decision.exit_reason, exit_price)
            if not closed:
                self.logger.info(
                    "[EXIT] %s deferred — close order pending, will retry next cycle",
                    symbol,
                )
            return

        # ── Sync trailing stop to IB ────────────────────────────────────
        if bridge.stop_needs_update():
            is_spot = is_crypto(symbol) and not is_crypto_futures(symbol)
            if is_spot:
                # Software-managed: track locally (exit_engine checks each cycle)
                bridge.last_ib_stop_price = bridge.effective_stop()
            else:
                # Stocks + crypto futures: sync hardware stop to IB
                self._sync_stop_to_ib(bridge)

    def _sync_stop_to_ib(self, bridge: IBPositionBridge) -> None:
        """Propagate core trailing stop to IB order."""
        new_stop = bridge.effective_stop()
        if new_stop <= 0:
            return

        if self.dry_run or not self.order_manager:
            bridge.last_ib_stop_price = new_stop
            bridge.reset_stop_failures()
            return

        if bridge.orders.sl_order_id is None:
            self.logger.warning(
                "[SYNC] %s: No SL order, placing protective", bridge.symbol
            )
            new_id = self._place_protective_stop(
                bridge.symbol,
                bridge.position.direction,
                bridge.position.shares,
                new_stop,
            )
            if new_id:
                bridge.orders.sl_order_id = new_id
                bridge.last_ib_stop_price = new_stop
                bridge.reset_stop_failures()
                if self.order_monitor:
                    self.order_monitor.track(new_id, bridge.symbol)
            return

        # Convert USD stop to native currency for IB
        fx_rate = get_fx_rate(bridge.symbol)
        ib_stop = new_stop / fx_rate if fx_rate > 0 and fx_rate != 1.0 else new_stop

        success = self.order_manager.modify_order(
            bridge.orders.sl_order_id, new_stop_price=ib_stop
        )

        if success:
            bridge.last_ib_stop_price = new_stop
            bridge.reset_stop_failures()
        else:
            count = bridge.record_stop_failure()
            self.logger.warning(
                "[SYNC] %s: Stop modify failed (%s/%s)",
                bridge.symbol,
                count,
                self.stop_max_failures,
            )
            if count >= self.stop_max_failures:
                self.logger.error(
                    "[SYNC] %s: Replacing stop order after %s failures",
                    bridge.symbol,
                    self.stop_max_failures,
                )
                # Cancel old order, then untrack and place new
                if bridge.orders.sl_order_id:
                    try:
                        self.order_manager.cancel_order(bridge.orders.sl_order_id)
                    except Exception:
                        self.logger.debug(
                            "Old stop %s cancel failed (may already be gone)",
                            bridge.orders.sl_order_id,
                        )
                if self.order_monitor and bridge.orders.sl_order_id:
                    self.order_monitor.untrack(bridge.orders.sl_order_id)

                new_id = self._place_protective_stop(
                    bridge.symbol,
                    bridge.position.direction,
                    bridge.position.shares,
                    new_stop,
                )
                if new_id:
                    bridge.orders.sl_order_id = new_id
                    bridge.last_ib_stop_price = new_stop
                    bridge.reset_stop_failures()
                    if self.order_monitor:
                        self.order_monitor.track(new_id, bridge.symbol)

    def _try_signal_aware_reset(self, pos: Position, current_price: float) -> bool:
        """Signal-aware V1: re-evaluate signal, reset trailing if still valid."""
        sa = self.config.signal_aware
        if pos.trailing_resets >= sa.v1_max_resets:
            return False
        if pos.last_reset_time:
            elapsed = (datetime.now() - pos.last_reset_time).total_seconds() / 60
            if elapsed < sa.v1_cooldown_minutes:
                return False
        # Re-evaluate signal
        try:
            from src.signals.unified_scorer import UnifiedSignalScorer

            scorer = UnifiedSignalScorer()
            result = scorer.score(pos.symbol)
            score = result.get("score", 0) if result else 0
        except Exception:
            return False
        still_valid = (pos.direction == "long" and score > 0) or (
            pos.direction == "short" and score < 0
        )
        if still_valid and abs(score) >= sa.v1_min_score:
            pos.trailing_resets += 1
            pos.last_reset_time = datetime.now()
            if pos.atr > 0:
                atr_mult = self.config.get_atr_trail_multiplier(pos.symbol)
                trail_distance = pos.atr * atr_mult
                if pos.direction == "long":
                    pos.trailing_stop = pos.highest_price - trail_distance
                else:
                    pos.trailing_stop = pos.lowest_price + trail_distance
            self.logger.info(
                "[SA-V1] %s: Reset trailing (reset #%d, score=%d)",
                pos.symbol,
                pos.trailing_resets,
                score,
            )
            return True
        return False

    def _try_signal_aware_hold(self, pos: Position, current_price: float) -> bool:
        """Signal-aware V2: hold unless opposing signal exists."""
        sa = self.config.signal_aware
        if pos.trailing_holds >= sa.v2_max_holds:
            return False
        if pos.last_reset_time:
            elapsed = (datetime.now() - pos.last_reset_time).total_seconds() / 60
            if elapsed < sa.v2_cooldown_minutes:
                return False
        try:
            from src.signals.unified_scorer import UnifiedSignalScorer

            scorer = UnifiedSignalScorer()
            result = scorer.score(pos.symbol)
            score = result.get("score", 0) if result else 0
        except Exception:
            return False
        is_opposing = (
            pos.direction == "long" and score < -sa.v2_min_opposing_score
        ) or (pos.direction == "short" and score > sa.v2_min_opposing_score)
        if not is_opposing:
            pos.trailing_holds += 1
            pos.last_reset_time = datetime.now()
            self.logger.info(
                "[SA-V2] %s: Hold position (hold #%d, score=%d)",
                pos.symbol,
                pos.trailing_holds,
                score,
            )
            return True
        return False

    def _execute_full_exit(
        self, bridge: IBPositionBridge, exit_reason: str, exit_price: float
    ) -> bool:
        """Execute full position exit: cancel bracket, market close, record trade.

        Returns:
            True if position was closed (fill confirmed or dry-run).
            False if close order is pending (market closed, GTC submitted).
        """
        pos = bridge.position
        symbol = pos.symbol
        actual_exit_price = exit_price  # May be overwritten by IB fill price

        # Cancel existing bracket orders
        if not self.dry_run and self.order_manager:
            if bridge.orders.sl_order_id:
                if self.order_monitor:
                    self.order_monitor.untrack(bridge.orders.sl_order_id)
                self.order_manager.cancel_order(bridge.orders.sl_order_id)
            if bridge.orders.tp_order_id:
                self.order_manager.cancel_order(bridge.orders.tp_order_id)

            # Place market close order
            contract = self._get_contract(symbol)
            if contract:
                close_action = "SELL" if pos.direction == "long" else "BUY"
                # IB spot crypto BUY MKT requires cashQty (closing short)
                is_spot = is_crypto(symbol) and not is_crypto_futures(symbol)
                cash_qty = None
                if is_spot and close_action == "BUY":
                    cash_qty = pos.shares * exit_price * 1.05  # 5% slippage buffer

                # Manual/roll/crypto closes use GTC so orders survive
                # market close; automatic exits use DAY
                is_manual = exit_reason in (
                    "MANUAL_TELEGRAM",
                    "MANUAL",
                    "ROLL",
                )
                tif = TimeInForce.GTC if is_spot or is_manual else TimeInForce.DAY

                close_req = OrderRequest(
                    contract=contract,
                    action=close_action,
                    quantity=pos.shares,
                    order_type=OrderType.MARKET,
                    cash_qty=cash_qty,
                    time_in_force=tif,
                )
                close_order_id = self.order_manager.create_order(close_req)

                if not close_order_id:
                    # Order placement failed entirely — keep position
                    self.logger.error(
                        "[EXIT] %s close order placement failed — "
                        "position stays in state",
                        symbol,
                    )
                    bridge.orders.state = "CLOSING"
                    self.save_state()
                    return False

                # ── Wait for fill confirmation ────────────────────────
                # Same pattern as entry (v3.39.6): confirm fill before
                # writing state to prevent phantom/zombie positions.
                fill_ok = self.order_manager.wait_for_fill(close_order_id, timeout=15.0)
                if fill_ok:
                    # Use actual IB fill price for accurate P&L
                    status_info = self.order_manager.get_order_status(close_order_id)
                    if (
                        status_info
                        and status_info.avg_fill_price
                        and status_info.avg_fill_price > 0
                    ):
                        actual_exit_price = status_info.avg_fill_price
                else:
                    # Order not filled — market likely closed
                    status_info = self.order_manager.get_order_status(close_order_id)
                    status_str = status_info.status if status_info else "Unknown"
                    self.logger.warning(
                        "[EXIT] %s close order %s NOT filled "
                        "(status=%s) — position stays in state",
                        symbol,
                        close_order_id,
                        status_str,
                    )
                    # Mark CLOSING to prevent duplicate orders next cycle
                    bridge.orders.state = "CLOSING"
                    self.save_state()
                    # Notify user that close is pending
                    self._notify(
                        f"CLOSE PENDING — MKT {tif.value} "
                        f"order #{close_order_id} not yet filled "
                        f"(status: {status_str}). "
                        f"Will fill when market opens.",
                        notif_type="WARNING",
                        symbol=symbol,
                    )
                    self._log_decision(
                        "EXIT_PENDING",
                        symbol,
                        exit_reason,
                        details={
                            "order_id": close_order_id,
                            "status": status_str,
                            "tif": tif.value,
                        },
                    )
                    return False

        # Commission (use actual fill price if available)
        exit_commission = calculate_commission(
            shares=pos.shares,
            price=actual_exit_price,
            symbol=symbol,
            schedule=self.config.commissions,
            leveraged_set=set(self.config.leveraged_etfs),
        )

        pnl = pos.get_pnl(actual_exit_price)
        net_pnl = pnl - pos.entry_commission - exit_commission
        pnl_pct = pos.get_pnl_pct(actual_exit_price)

        # Create Trade record
        trade = Trade(
            symbol=symbol,
            direction=pos.direction,
            entry_price=pos.entry_price,
            exit_price=actual_exit_price,
            shares=pos.shares,
            pnl=net_pnl,
            pnl_pct=pnl_pct,
            exit_reason=exit_reason,
            entry_time=pos.entry_time,
            exit_time=datetime.now(),
            entry_commission=pos.entry_commission,
            exit_commission=exit_commission,
            signal_quality=pos.signal_quality,
            signal_score=pos.signal_score,
            signal_price=pos.signal_price,
            mae=pos.mae,
            mfe=pos.mfe,
            multiplier=pos.multiplier,
        )
        self.trades.append(trade)

        # Update cash (margin-aware for CFDs/futures, notional for stocks/crypto)
        if pos.margin_cost > 0:
            # Margin instrument: release margin + realized P&L
            d_sign = 1 if getattr(pos, "direction", "long").lower() == "long" else -1
            pnl_cash = (
                pos.shares
                * (actual_exit_price - pos.entry_price)
                * pos.multiplier
                * d_sign
            )
            self.cash += pos.margin_cost * pos.shares + pnl_cash - exit_commission
        elif getattr(pos, "direction", "long").lower() == "short":
            self.cash += (
                pos.shares * (2 * pos.entry_price - actual_exit_price) * pos.multiplier
                - exit_commission
            )
        else:
            self.cash += (
                pos.shares * actual_exit_price * pos.multiplier - exit_commission
            )
        self.total_commissions += exit_commission
        self._recalculate_equity()

        # Update consecutive losses & cooling (matching paper trader logic)
        cd = self.config.cooldown
        is_eod = exit_reason.startswith("EOD")
        if is_eod or not cd.enabled:
            pass  # EOD exits are forced closures, not failures — skip cooling
        elif net_pnl < cd.min_loss_dollars:
            # Loss exceeds threshold (e.g., < -$3)
            self.consecutive_losses += 1
            if self.consecutive_losses >= cd.consecutive_losses_threshold:
                self.cooling_until = datetime.now() + timedelta(
                    minutes=cd.cooldown_duration_minutes
                )
                self._cooling_notified = False
                self.logger.warning(
                    "[COOLING] Activated: %d consecutive losses > $%s → %dmin pause",
                    self.consecutive_losses,
                    cd.min_loss_dollars,
                    cd.cooldown_duration_minutes,
                )
                self._notify(
                    f"COOLING ACTIVATED — {self.consecutive_losses} losses "
                    f"→ {cd.cooldown_duration_minutes}min pause"
                )
        elif not (
            cd.exclude_breakeven
            and cd.breakeven_range_low <= net_pnl <= cd.breakeven_range_high
        ):
            # Win or small loss outside breakeven range → reset streak
            self.consecutive_losses = 0

        # Track recently closed
        self.recently_closed[symbol] = datetime.now()

        # Remove position
        bridge.orders.state = "CLOSED"
        del self.positions[symbol]

        self._log_decision(
            "EXIT",
            symbol,
            exit_reason,
            details={
                "exit_price": round(actual_exit_price, 2),
                "pnl": round(net_pnl, 2),
                "pnl_pct": round(pnl_pct, 2),
            },
        )

        self.logger.info(
            "EXIT: %s @ $%.2f (%s) P&L: $%+.2f (%+.1f%%)",
            symbol,
            actual_exit_price,
            exit_reason,
            net_pnl,
            pnl_pct,
        )

        # Telegram notification
        self._notify_exit(
            symbol=symbol,
            pnl=net_pnl,
            pnl_pct=pnl_pct,
            reason=exit_reason,
            entry_price=pos.entry_price,
            exit_price=actual_exit_price,
            direction=pos.direction,
            entry_time=(pos.entry_time.isoformat() if pos.entry_time else ""),
        )

        self.save_state()
        return True

    def _complete_closing_exit(
        self, bridge: IBPositionBridge, exit_price: float
    ) -> None:
        """Complete a CLOSING position exit after fill confirmation.

        This handles the bookkeeping portion of _execute_full_exit() for
        positions whose close order was submitted in a previous cycle
        and has now been confirmed as filled.
        """
        pos = bridge.position
        symbol = pos.symbol

        # Convert fill price to USD if needed
        from src.utils.currency import get_price_in_usd

        actual_exit_price = get_price_in_usd(exit_price, symbol)

        exit_commission = calculate_commission(
            shares=pos.shares,
            price=actual_exit_price,
            symbol=symbol,
            schedule=self.config.commissions,
            leveraged_set=set(self.config.leveraged_etfs),
        )

        pnl = pos.get_pnl(actual_exit_price)
        net_pnl = pnl - pos.entry_commission - exit_commission
        pnl_pct = pos.get_pnl_pct(actual_exit_price)

        trade = Trade(
            symbol=symbol,
            direction=pos.direction,
            entry_price=pos.entry_price,
            exit_price=actual_exit_price,
            shares=pos.shares,
            pnl=net_pnl,
            pnl_pct=pnl_pct,
            exit_reason="CLOSING_FILLED",
            entry_time=pos.entry_time,
            exit_time=datetime.now(),
            entry_commission=pos.entry_commission,
            exit_commission=exit_commission,
            signal_quality=pos.signal_quality,
            signal_score=pos.signal_score,
            signal_price=pos.signal_price,
            mae=pos.mae,
            mfe=pos.mfe,
            multiplier=pos.multiplier,
        )
        self.trades.append(trade)

        # Update cash (margin-aware)
        if pos.margin_cost > 0:
            d_sign = 1 if getattr(pos, "direction", "long").lower() == "long" else -1
            pnl_cash = (
                pos.shares
                * (actual_exit_price - pos.entry_price)
                * pos.multiplier
                * d_sign
            )
            self.cash += pos.margin_cost * pos.shares + pnl_cash - exit_commission
        elif getattr(pos, "direction", "long").lower() == "short":
            self.cash += (
                pos.shares * (2 * pos.entry_price - actual_exit_price) * pos.multiplier
                - exit_commission
            )
        else:
            self.cash += (
                pos.shares * actual_exit_price * pos.multiplier - exit_commission
            )
        self.total_commissions += exit_commission
        self._recalculate_equity()

        self.recently_closed[symbol] = datetime.now()
        bridge.orders.state = "CLOSED"
        del self.positions[symbol]

        self.logger.info(
            "CLOSING FILLED: %s @ $%.2f P&L: $%+.2f (%+.1f%%)",
            symbol,
            actual_exit_price,
            net_pnl,
            pnl_pct,
        )

        self._notify_exit(
            symbol=symbol,
            pnl=net_pnl,
            pnl_pct=pnl_pct,
            reason="CLOSING_FILLED",
            entry_price=pos.entry_price,
            exit_price=actual_exit_price,
            direction=pos.direction,
            entry_time=(pos.entry_time.isoformat() if pos.entry_time else ""),
        )

        self.save_state()

    def _execute_partial_exit(
        self,
        bridge: IBPositionBridge,
        decision: ExitDecision,
        current_price: float,
    ) -> None:
        """Execute partial exit (SMART A1: 50% at threshold)."""
        pos = bridge.position
        symbol = pos.symbol
        partial_shares = decision.partial_shares

        if partial_shares <= 0:
            return

        exit_price = decision.exit_price or current_price

        # Place partial close order
        if not self.dry_run and self.order_manager:
            contract = self._get_contract(symbol)
            if contract:
                close_action = "SELL" if pos.direction == "long" else "BUY"
                # IB spot crypto BUY MKT requires cashQty (closing short)
                is_spot = is_crypto(symbol) and not is_crypto_futures(symbol)
                cash_qty = None
                if is_spot and close_action == "BUY":
                    cash_qty = partial_shares * exit_price * 1.05  # 5% slippage buffer
                close_req = OrderRequest(
                    contract=contract,
                    action=close_action,
                    quantity=partial_shares,
                    order_type=OrderType.MARKET,
                    cash_qty=cash_qty,
                    time_in_force=(TimeInForce.GTC if is_spot else TimeInForce.DAY),
                )
                close_order_id = self.order_manager.create_order(close_req)

                if not close_order_id:
                    self.logger.error(
                        "[PARTIAL] %s close order placement failed — "
                        "deferring to next cycle",
                        symbol,
                    )
                    return

                # ── Wait for fill confirmation (Bug Prevention #18) ───
                # Same pattern as _execute_full_exit(): confirm fill before
                # updating shares/state to prevent phantom partial exits.
                fill_ok = self.order_manager.wait_for_fill(
                    close_order_id, timeout=self.bracket_order_timeout
                )

                # Handle repriced orders (Error 399): order still live
                if not fill_ok:
                    status_info = self.order_manager.get_order_status(close_order_id)
                    status_str = status_info.status if status_info else "Unknown"
                    if status_str in ("Submitted", "PreSubmitted"):
                        self.logger.warning(
                            "PARTIAL WAIT: %s order %s still %s — "
                            "waiting %ds more (repricing/slow fill)",
                            symbol,
                            close_order_id,
                            status_str,
                            self.bracket_order_timeout,
                        )
                        fill_ok = self.order_manager.wait_for_fill(
                            close_order_id,
                            timeout=self.bracket_order_timeout,
                        )

                if not fill_ok:
                    status_info = self.order_manager.get_order_status(close_order_id)
                    status_str = status_info.status if status_info else "Unknown"
                    self.logger.warning(
                        "[PARTIAL] %s close order %s NOT filled "
                        "(status=%s) — skipping state update, "
                        "deferring to next cycle",
                        symbol,
                        close_order_id,
                        status_str,
                    )
                    # Cancel unfilled order to avoid double fills later
                    try:
                        self.order_manager.cancel_order(close_order_id)
                    except Exception:
                        self.logger.warning(
                            "Failed to cancel unfilled partial exit order %s",
                            close_order_id,
                            exc_info=True,
                        )
                    return

                # Fill confirmed — use actual IB fill price for accuracy
                actual_exit_price = exit_price
                status_info = self.order_manager.get_order_status(close_order_id)
                if (
                    status_info
                    and status_info.avg_fill_price
                    and status_info.avg_fill_price > 0
                ):
                    actual_exit_price = status_info.avg_fill_price
                exit_price = actual_exit_price

                # Modify SL/TP quantity for remaining shares (stocks + crypto futures)
                # Spot crypto has no IB stop/TP orders to modify
                if not is_spot:
                    remaining = pos.shares - partial_shares
                    if bridge.orders.sl_order_id:
                        self.order_manager.modify_order(
                            bridge.orders.sl_order_id, new_quantity=remaining
                        )
                    if bridge.orders.tp_order_id:
                        self.order_manager.modify_order(
                            bridge.orders.tp_order_id, new_quantity=remaining
                        )

        # Commission
        exit_commission = calculate_commission(
            shares=partial_shares,
            price=exit_price,
            symbol=symbol,
            schedule=self.config.commissions,
            leveraged_set=set(self.config.leveraged_etfs),
        )

        pnl = pos.get_pnl(exit_price) * (partial_shares / pos.shares)
        net_pnl = pnl - exit_commission
        pnl_pct = pos.get_pnl_pct(exit_price)

        # Record partial trade
        trade = Trade(
            symbol=symbol,
            direction=pos.direction,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            shares=partial_shares,
            pnl=net_pnl,
            pnl_pct=pnl_pct,
            exit_reason="PARTIAL_PROFIT",
            entry_time=pos.entry_time,
            exit_time=datetime.now(),
            entry_commission=0,
            exit_commission=exit_commission,
            signal_quality=pos.signal_quality,
            signal_score=pos.signal_score,
            signal_price=pos.signal_price,
            is_partial=True,
        )
        self.trades.append(trade)

        # Update position
        pos.shares -= partial_shares
        pos.partial_exit_done = True
        # Margin-aware cash (must match full exit at line ~1715 and paper trader)
        if pos.margin_cost > 0:
            d_sign = 1 if getattr(pos, "direction", "long").lower() == "long" else -1
            pnl_cash = (
                partial_shares
                * (exit_price - pos.entry_price)
                * pos.multiplier
                * d_sign
            )
            self.cash += pos.margin_cost * partial_shares + pnl_cash - exit_commission
        elif getattr(pos, "direction", "long").lower() == "short":
            self.cash += (
                partial_shares * (2 * pos.entry_price - exit_price) * pos.multiplier
                - exit_commission
            )
        else:
            self.cash += partial_shares * exit_price * pos.multiplier - exit_commission
        self.total_commissions += exit_commission
        self._recalculate_equity()

        bridge.orders.state = "PARTIAL"

        self.logger.info(
            "PARTIAL EXIT: %s x%.4f @ $%.2f P&L: $%+.2f (remaining: %.4f)",
            symbol,
            partial_shares,
            exit_price,
            net_pnl,
            pos.shares,
        )

        # Telegram notification
        # pos.shares was already reduced above, so reconstruct original
        original_shares = pos.shares + partial_shares
        shares_closed_pct = (
            (partial_shares / original_shares) * 100 if original_shares > 0 else 50.0
        )
        self._notify_partial_exit(
            symbol=symbol,
            pnl_pct=pnl_pct,
            shares_closed_pct=shares_closed_pct,
            pnl=net_pnl,
        )

        self.save_state()

    def _roll_futures_position(self, bridge: IBPositionBridge, next_month: str) -> None:
        """Roll a futures position to the next contract month.

        Closes the current contract and reopens in the next month at market price.
        The position retains its original entry stats (entry_price, stop_loss, etc.)
        but updates contract_month and gets a new IB order set.
        """
        pos = bridge.position
        symbol = pos.symbol
        current_price = self._get_current_price(symbol)
        if current_price <= 0:
            self.logger.warning("[ROLL] %s: Cannot get price, deferring roll", symbol)
            return

        # Step 1: Close the old contract
        if not self.dry_run and self.order_manager:
            # Cancel existing bracket orders
            if bridge.orders.sl_order_id:
                if self.order_monitor:
                    self.order_monitor.untrack(bridge.orders.sl_order_id)
                self.order_manager.cancel_order(bridge.orders.sl_order_id)
            if bridge.orders.tp_order_id:
                self.order_manager.cancel_order(bridge.orders.tp_order_id)

            # Close position on old contract
            contract = self._get_contract(symbol)
            if contract:
                close_action = "SELL" if pos.direction == "long" else "BUY"
                close_req = OrderRequest(
                    contract=contract,
                    action=close_action,
                    quantity=pos.shares,
                    order_type=OrderType.MARKET,
                    time_in_force=TimeInForce.DAY,
                )
                close_id = self.order_manager.create_order(close_req)
                if close_id:
                    self.order_manager.wait_for_fill(
                        close_id, timeout=self.bracket_order_timeout
                    )

        # Step 2: Invalidate contract cache (new month = new contract)
        self._contract_cache.pop(symbol, None)

        # Step 3: Update position to new contract month
        old_month = pos.contract_month
        pos.contract_month = next_month

        # Step 4: Reopen on the new contract
        if not self.dry_run and self.order_manager:
            contract = self._get_contract(symbol)
            if contract is None:
                self.logger.error(
                    "[ROLL] %s: Failed to create contract for %s", symbol, next_month
                )
                return

            action = "BUY" if pos.direction == "long" else "SELL"
            # Convert USD prices to native currency for IB bracket
            fx_rate = get_fx_rate(symbol)
            ib_stop = (
                pos.stop_loss / fx_rate
                if fx_rate > 0 and fx_rate != 1.0
                else pos.stop_loss
            )
            ib_target = (
                pos.target / fx_rate if fx_rate > 0 and fx_rate != 1.0 else pos.target
            )
            order_req = OrderRequest(
                contract=contract,
                action=action,
                quantity=pos.shares,
                order_type=OrderType.MARKET,
                stop_loss=ib_stop,
                take_profit=ib_target,
                time_in_force=TimeInForce.DAY,
            )
            parent_id = self.order_manager.create_order(order_req)
            if parent_id:
                fill_ok = self.order_manager.wait_for_fill(
                    parent_id, timeout=self.bracket_order_timeout
                )
                if fill_ok:
                    bracket = self.order_manager.wait_for_bracket_ids(
                        parent_id, timeout=self.bracket_order_timeout
                    )
                    bridge.orders.parent_order_id = parent_id
                    bridge.orders.sl_order_id = bracket.get("sl_order_id")
                    bridge.orders.tp_order_id = bracket.get("tp_order_id")
                    bridge.orders.state = "OPEN"

                    if bridge.orders.sl_order_id and self.order_monitor:
                        self.order_monitor.track(bridge.orders.sl_order_id, symbol)

                    self.logger.info(
                        "[ROLL] %s: Rolled %s → %s (parent=%s, sl=%s)",
                        symbol,
                        old_month,
                        next_month,
                        parent_id,
                        bridge.orders.sl_order_id,
                    )
                else:
                    self.logger.error("[ROLL] %s: New contract fill failed", symbol)
            else:
                self.logger.error("[ROLL] %s: New order placement failed", symbol)

        self._notify(
            f"ROLL {symbol}: {old_month} -> {next_month} "
            f"({pos.shares:.0f} contracts)"
        )
        self.save_state()

    # =========================================================================
    # IB ORDER HELPERS
    # =========================================================================

    def _get_contract(self, symbol: str) -> object | None:
        """Get or create an IB contract (cached)."""
        if symbol in self._contract_cache:
            return self._contract_cache[symbol]

        if not self.connector:
            return None

        contract = create_ib_contract(symbol, self.connector)
        if contract:
            self._contract_cache[symbol] = contract
        return contract

    def _place_protective_stop(
        self,
        symbol: str,
        direction: str,
        shares: float,
        stop_price: float,
    ) -> int | None:
        """Place a standalone protective stop order (recovery).

        Returns the new order ID, or None on failure.
        """
        if self.dry_run or not self.order_manager:
            return None

        contract = self._get_contract(symbol)
        if not contract:
            return None

        action = "SELL" if direction == "long" else "BUY"
        is_spot = is_crypto(symbol) and not is_crypto_futures(symbol)
        tif = TimeInForce.GTC if is_spot else TimeInForce.DAY

        # IB spot crypto: max 8 decimal places (Error 10286 prevention)
        qty = round(shares, 8) if is_spot else shares

        # Convert USD stop to native currency for IB
        fx_rate = get_fx_rate(symbol)
        ib_stop = stop_price / fx_rate if fx_rate > 0 and fx_rate != 1.0 else stop_price

        order_req = OrderRequest(
            contract=contract,
            action=action,
            quantity=qty,
            order_type=OrderType.STOP,
            stop_price=ib_stop,
            time_in_force=tif,
        )

        order_id = self.order_manager.create_order(order_req)
        if order_id:
            self.logger.info(
                "[PROTECT] Placed protective stop for %s: ID=%s @ $%.2f",
                symbol,
                order_id,
                stop_price,
            )
        else:
            self.logger.error("[PROTECT] FAILED to place stop for %s", symbol)
        return order_id

    def _get_current_price(self, symbol: str) -> float:
        """Get current price for a symbol, converted to USD."""
        if self.price_fetcher:
            try:
                price = self.price_fetcher.get_price(symbol)
                if price and price > 0:
                    from src.utils.currency import get_price_in_usd

                    return get_price_in_usd(float(price), symbol)
            except Exception as e:
                self.logger.debug("Price fetch failed for %s: %s", symbol, e)
        return 0.0

    def _recalculate_equity(self) -> None:
        """Recalculate equity from cash + open position values (multiplier-aware).

        For margin instruments (CFDs, futures, forex): cash was reduced by
        margin_cost (not notional), so positions_value must be margin + PnL
        to keep equity = initial_capital + total_PnL.

        For stocks/crypto: cash was reduced by full notional, so
        positions_value = full current notional is correct.
        """
        positions_value = 0.0
        for b in self.positions.values():
            if not b.is_open:
                continue
            p = b.position

            if p.margin_cost > 0:
                # Margin instrument (CFD/futures/forex):
                # value = margin_deposited + unrealized_PnL
                if p.direction == "long":
                    pnl = (p.current_price - p.entry_price) * p.shares * p.multiplier
                else:
                    pnl = (p.entry_price - p.current_price) * p.shares * p.multiplier
                positions_value += p.margin_cost * p.shares + pnl
            else:
                # Stock/crypto: full notional (cash was reduced by notional)
                if p.direction == "long":
                    positions_value += p.shares * p.current_price * p.multiplier
                else:
                    positions_value += (
                        p.shares * (2 * p.entry_price - p.current_price) * p.multiplier
                    )
        self.equity = self.cash + positions_value
        if self.equity > self.peak_equity:
            self.peak_equity = self.equity

    # =========================================================================
    # POSITION IMPORT (untracked IB positions)
    # =========================================================================

    def _ib_symbol_to_yahoo(self, ib_sym: str, pos_data: dict) -> str | None:
        """Map an IB symbol back to its Yahoo-format equivalent.

        Scans validated_symbols to find the one whose parse_symbol()
        output matches the given IB symbol.

        Args:
            ib_sym: IB-style symbol (e.g. "ENEL", "LLOY", "BTC")
            pos_data: Position data from IB (may contain currency, exchange hints)

        Returns:
            Yahoo-format symbol (e.g. "ENEL.MI") or None if not found.
        """
        for yahoo_sym in self.validated_symbols:
            params = parse_symbol(yahoo_sym)
            if params["symbol"] == ib_sym:
                return yahoo_sym
        # Check crypto: IB uses "BTC" but Yahoo uses "BTC-USD"
        crypto_candidate = f"{ib_sym}-USD"
        if crypto_candidate in self.validated_symbols:
            return crypto_candidate
        return None

    def _import_ib_position(self, yahoo_sym: str, pos_data: dict) -> None:
        """Import an untracked IB position into the bot's state.

        Creates Position + IBPositionBridge with a conservative stop loss.
        For stocks, places a protective IB stop order. For crypto, uses
        software-managed stops.

        Args:
            yahoo_sym: Yahoo-format symbol (e.g. "ENEL.MI")
            pos_data: IB position data dict with 'position', 'avg_cost', etc.
        """
        ib_qty = pos_data.get("position", 0)
        if ib_qty == 0:
            return

        direction = "long" if ib_qty > 0 else "short"
        shares = abs(ib_qty)
        avg_cost = pos_data.get("avg_cost", 0)
        if avg_cost <= 0:
            self.logger.warning("[IMPORT] %s: avg_cost=0, cannot import", yahoo_sym)
            return

        # Calculate a conservative stop loss (5% below entry, or 2x ATR if available)
        stop_loss = avg_cost * 0.95 if direction == "long" else avg_cost * 1.05

        # Try to get ATR for a better stop
        try:
            if self.data_fetcher:
                tf = self._get_timeframe(yahoo_sym)
                period = "60d" if tf in ("4h", "1h") else "5d"
                batch = self.data_fetcher.fetch_batch(
                    [yahoo_sym], interval=tf, period=period
                )
                df = batch.get(yahoo_sym)
                atr = self._calculate_atr(df)
                if atr > 0:
                    if direction == "long":
                        stop_loss = avg_cost - 2.0 * atr
                    else:
                        stop_loss = avg_cost + 2.0 * atr
        except Exception as e:
            self.logger.debug("[IMPORT] ATR fetch failed for %s: %s", yahoo_sym, e)

        # Commission estimate
        commission = calculate_commission(
            shares=shares,
            price=avg_cost,
            symbol=yahoo_sym,
            schedule=self.config.commissions,
            leveraged_set=set(self.config.leveraged_etfs),
        )

        # Determine margin_cost and multiplier for margin instruments
        margin_cost_unit = 0.0
        multiplier = 1.0
        if is_cfd_index(yahoo_sym):
            from src.core.futures_registry import get_cfd_spec as _gcfd_imp

            _cfd_imp = _gcfd_imp(yahoo_sym)
            if _cfd_imp:
                margin_cost_unit = (
                    avg_cost * _cfd_imp.multiplier * (_cfd_imp.margin_pct / 100)
                )
                multiplier = _cfd_imp.multiplier
        elif is_futures(yahoo_sym):
            if is_crypto_futures(yahoo_sym):
                margin_cost_unit = self.config.met_futures.margin_per_contract
                multiplier = self.config.met_futures.multiplier
            else:
                from src.core.futures_registry import get_contract_spec as _gfut_imp

                _fs_imp = _gfut_imp(yahoo_sym)
                if _fs_imp:
                    margin_cost_unit = _fs_imp.margin_per_contract
                    multiplier = _fs_imp.multiplier

        position = Position(
            symbol=yahoo_sym,
            direction=direction,
            entry_price=avg_cost,
            shares=shares,
            stop_loss=stop_loss,
            target=0,
            entry_time=datetime.now(),
            entry_commission=commission,
            atr=0,
            signal_quality="IMPORTED",
            signal_score=0,
            multiplier=multiplier,
            margin_cost=margin_cost_unit,
        )

        # Place protective stop for stocks + crypto futures; spot crypto uses software stops
        is_spot = is_crypto(yahoo_sym) and not is_crypto_futures(yahoo_sym)
        sl_order_id = None
        if not is_spot and not self.dry_run and self.order_manager:
            sl_order_id = self._place_protective_stop(
                yahoo_sym, direction, shares, stop_loss
            )

        bridge = IBPositionBridge(
            position=position,
            orders=IBOrderState(
                parent_order_id=0,
                sl_order_id=sl_order_id,
                tp_order_id=None,
                state="OPEN",
            ),
            last_ib_stop_price=stop_loss,
        )

        self.positions[yahoo_sym] = bridge
        # Margin-aware cash deduction (matching entry at line ~1078)
        if margin_cost_unit > 0:
            cost = shares * margin_cost_unit + commission
        else:
            cost = shares * avg_cost + commission
        self.cash -= cost
        self.total_commissions += commission
        self._recalculate_equity()

        # Track in order monitor
        if self.order_monitor and sl_order_id:
            self.order_monitor.track(sl_order_id, yahoo_sym)

        self.logger.info(
            "[IMPORT] %s: %s x%.4f @ $%.2f (SL=$%.2f, IB stop=%s)",
            yahoo_sym,
            direction.upper(),
            shares,
            avg_cost,
            stop_loss,
            sl_order_id or "SOFTWARE",
        )
        self._notify(
            f"IMPORTED {yahoo_sym} {direction.upper()} x{shares:.4f} "
            f"@ ${avg_cost:.2f} (SL=${stop_loss:.2f})"
        )
        self._log_decision(
            "IMPORT",
            yahoo_sym,
            f"Untracked IB position imported: {direction} x{shares:.4f} @ ${avg_cost:.2f}",
        )
        self.save_state()

    # =========================================================================
    # RECONCILIATION
    # =========================================================================

    def _periodic_reconciliation(self) -> None:
        """Compare state positions vs actual IB positions.

        Auto-removes phantom positions (in state but not in IB) after
        _recon_auto_remove_threshold consecutive detections.
        """
        if not self.connector or self.dry_run:
            return

        try:
            ib_positions = self.connector.get_positions()
            ib_symbols = {
                p["symbol"]: p for p in ib_positions if p.get("position", 0) != 0
            }

            state_symbols = set(self.positions.keys())
            phantoms_to_remove = []

            # Positions in state but NOT in IB
            for sym in state_symbols - set(ib_symbols.keys()):
                # Check if the yahoo symbol maps to a different IB symbol
                params = parse_symbol(sym)
                ib_sym = params["symbol"]
                if ib_sym in ib_symbols:
                    # Clear any prior mismatch count — symbol is fine
                    self._recon_missing_counts.pop(sym, None)
                    continue  # Symbol just has different format

                # Increment consecutive mismatch counter
                count = self._recon_missing_counts.get(sym, 0) + 1
                self._recon_missing_counts[sym] = count

                if count >= self._recon_auto_remove_threshold:
                    self.logger.error(
                        "[RECONCILE] %s in state but NOT in IB for %d "
                        "consecutive checks — AUTO-REMOVING phantom position",
                        sym,
                        count,
                    )
                    phantoms_to_remove.append(sym)
                else:
                    self.logger.warning(
                        "[RECONCILE] %s in state but not in IB (%d/%d) "
                        "(may have been closed in TWS)",
                        sym,
                        count,
                        self._recon_auto_remove_threshold,
                    )

            # Auto-remove confirmed phantoms
            for sym in phantoms_to_remove:
                bridge = self.positions.pop(sym, None)
                self._recon_missing_counts.pop(sym, None)
                if bridge:
                    # Untrack from order monitor
                    if self.order_monitor and bridge.orders.sl_order_id:
                        self.order_monitor.untrack(bridge.orders.sl_order_id)
                    # Restore cash (position was never real)
                    cost = bridge.position.shares * bridge.position.entry_price
                    self.cash += cost + bridge.position.entry_commission
                    self.total_commissions -= bridge.position.entry_commission
                    self.logger.info(
                        "[RECONCILE] Removed phantom %s, restored $%.2f cash",
                        sym,
                        cost,
                    )
                self._notify_exit(
                    symbol=sym,
                    pnl=0.0,
                    pnl_pct=0.0,
                    reason="RECONCILE_PHANTOM",
                    entry_price=bridge.position.entry_price if bridge else 0.0,
                    exit_price=0.0,
                )

            if phantoms_to_remove:
                self.save_state()

            # Clear counters for symbols no longer in state
            for sym in list(self._recon_missing_counts.keys()):
                if sym not in self.positions:
                    del self._recon_missing_counts[sym]

            # Positions in IB but NOT in state — attempt import
            for ib_sym, pos_data in ib_symbols.items():
                found = False
                for sym in state_symbols:
                    params = parse_symbol(sym)
                    if params["symbol"] == ib_sym:
                        found = True
                        break
                if not found and pos_data.get("position", 0) != 0:
                    yahoo_sym = self._ib_symbol_to_yahoo(ib_sym, pos_data)
                    if yahoo_sym and yahoo_sym not in self.positions:
                        # Guard: skip import if recently closed (race condition)
                        if yahoo_sym in self.recently_closed:
                            closed_ago = (
                                datetime.now() - self.recently_closed[yahoo_sym]
                            ).total_seconds()
                            if closed_ago < 300:  # 5 minutes
                                self.logger.info(
                                    "[RECONCILE] Skipping %s — recently closed "
                                    "%.0fs ago (waiting for IB to clear)",
                                    yahoo_sym,
                                    closed_ago,
                                )
                                continue

                        self.logger.info(
                            "[RECONCILE] %s in IB but not in state — importing as %s",
                            ib_sym,
                            yahoo_sym,
                        )
                        try:
                            self._import_ib_position(yahoo_sym, pos_data)
                        except Exception as e:
                            self.logger.error(
                                "[RECONCILE] Import failed for %s: %s",
                                yahoo_sym,
                                e,
                                exc_info=True,
                            )
                    elif not yahoo_sym:
                        self.logger.warning(
                            "[RECONCILE] %s in IB but not in state "
                            "(no Yahoo mapping found — may have been entered in TWS)",
                            ib_sym,
                        )

        except Exception as e:
            self.logger.error("[RECONCILE] Error: %s", e, exc_info=True)

    # =========================================================================
    # ORDER MONITOR CALLBACK (Layer 2+3 stop protection)
    # =========================================================================

    _MAX_ORPHAN_RETRIES = 5  # Stop trying after this many consecutive failures

    def _on_orphaned_order(self, order_id: int, symbol: str, reason: str) -> None:
        """Callback from OrderMonitor when a stop order becomes unhealthy.

        Wrapped in try/except because this runs from the OrderMonitor
        background thread — an unhandled exception here would kill the
        monitor thread silently.

        Limits recovery attempts to _MAX_ORPHAN_RETRIES to prevent
        infinite loops for positions that don't exist in IB.
        """
        try:
            bridge = self.positions.get(symbol)
            if not bridge or not bridge.is_open:
                # Untrack — position gone
                if self.order_monitor:
                    self.order_monitor.untrack(order_id)
                return

            # Check retry limit
            failures = bridge.record_stop_failure()
            if failures > self._MAX_ORPHAN_RETRIES:
                self.logger.error(
                    "[ORPHAN] %s: %d consecutive failures — "
                    "STOPPING recovery (likely phantom position). "
                    "Reconciliation will auto-remove if confirmed.",
                    symbol,
                    failures,
                )
                if self.order_monitor:
                    self.order_monitor.untrack(order_id)
                return

            self.logger.warning(
                "[ORPHAN] %s: %s — auto-recovering (attempt %d/%d)",
                symbol,
                reason,
                failures,
                self._MAX_ORPHAN_RETRIES,
            )

            # Place replacement stop
            new_id = self._place_protective_stop(
                symbol=symbol,
                direction=bridge.position.direction,
                shares=bridge.position.shares,
                stop_price=bridge.effective_stop(),
            )

            if new_id:
                # Untrack old, track new
                with self._positions_lock:
                    if self.order_monitor:
                        self.order_monitor.untrack(order_id)
                        self.order_monitor.track(new_id, symbol)
                    bridge.orders.sl_order_id = new_id
                    bridge.last_ib_stop_price = bridge.effective_stop()
                    bridge.reset_stop_failures()
                    self.save_state()
                self.logger.info(
                    "[ORPHAN] %s: Replaced stop %s → %s", symbol, order_id, new_id
                )
        except Exception:
            self.logger.error(
                "[ORPHAN] Recovery failed for %s (order_id=%s)",
                symbol,
                order_id,
                exc_info=True,
            )

    # =========================================================================
    # IB ERROR CALLBACK (Layer 3 stop protection)
    # =========================================================================

    def _on_ib_error(self, reqId, errorCode, errorString, contract=None):
        """IB error event handler — detect stop order cancellations."""
        critical_codes = {201, 202, 104, 105, 110, 161}
        if errorCode not in critical_codes:
            return

        for sym, bridge in self.positions.items():
            if bridge.orders.sl_order_id == reqId:
                self.logger.error(
                    "[IB_ERROR] Stop order %s for %s: %s — %s",
                    reqId,
                    sym,
                    errorCode,
                    errorString,
                )
                self._on_orphaned_order(reqId, sym, f"IB error {errorCode}")
                break

    # =========================================================================
    # CONNECTION & MONITOR HELPERS
    # =========================================================================

    def _connect_with_retry(self) -> bool:
        """Connect to IB with infinite retry. Only returns False on shutdown.

        Instead of giving up after N attempts (which kills the daemon),
        this loops forever with exponential backoff (30s, 60s, 90s, ...
        capped at 5 minutes). The watchdog can see the "connecting" status
        in the heartbeat file.
        """
        app_cfg = get_config()
        ib_cfg = app_cfg.ib_live_v4
        attempt = 0
        while not self._shutdown_requested:
            attempt += 1
            try:
                if self.connector.connect(
                    max_retries=ib_cfg.max_reconnect_attempts,
                    zombie_wait_seconds=ib_cfg.zombie_wait_seconds,
                ):
                    return True
            except Exception as e:
                self.logger.error("[CONNECT] Attempt %s error: %s", attempt, e)

            wait = min(30 * attempt, 300)  # 30s, 60s, 90s, ... cap 5min
            self.logger.warning("[CONNECT] Retry in %ss (attempt %s)...", wait, attempt)
            self._write_heartbeat(status="connecting")
            # Sleep in 1s increments for responsive shutdown
            for _ in range(wait):
                if self._shutdown_requested:
                    return False
                time.sleep(1)
        return False

    def _setup_order_manager(self) -> None:
        """Create OrderManager from connector if not injected."""
        if self.order_manager is None and self.connector and self.connector.ib:
            self.order_manager = OrderManager(
                self.connector.ib, self.connector.account_id
            )
        # Register IB error callback (Layer 3 stop protection)
        if self.connector and self.connector.ib:
            self.connector.on_error_callback = self._on_ib_error

    def _start_order_monitor(self) -> None:
        """Start or restart the OrderMonitor (Layer 2 stop protection)."""
        if self.dry_run or not self.order_manager:
            return

        app_cfg = get_config()
        ib_cfg = app_cfg.ib_live_v4
        self.order_monitor = OrderMonitor(
            order_manager=self.order_manager,
            check_interval=ib_cfg.order_monitor_interval,
        )
        self.order_monitor.on_orphaned = self._on_orphaned_order
        self.order_monitor.start()

        # Re-track existing stop orders
        for sym, bridge in self.positions.items():
            if bridge.orders.sl_order_id:
                self.order_monitor.track(bridge.orders.sl_order_id, sym)

    # =========================================================================
    # MAIN LOOP
    # =========================================================================

    def run(self) -> None:
        """Main daemon loop: scan → enter → update → reconcile → repeat.

        Resilience features:
        - Infinite retry on connection failure (never exits silently)
        - Each loop action wrapped in try/except (one failing won't crash all)
        - Periodic connection health check with auto-reconnect
        - OrderMonitor thread death detection and restart
        - Windows SIGBREAK support (SIGTERM not available on Windows)
        """
        self.logger.info("=" * 70)
        self.logger.info("IB LIVE V4 TRADER — %s portfolio", self.portfolio_name)
        self.logger.info(
            "Equity: $%s | Dry run: %s", f"{self.equity:,.2f}", self.dry_run
        )
        self.logger.info("=" * 70)

        # Load state
        self.load_state()

        # Connect to IB (infinite retry — only exits on shutdown signal)
        if not self.dry_run and self.connector:
            if not self._connect_with_retry():
                return  # Only reaches here on explicit shutdown signal

            self._setup_order_manager()
            self._prequalify_contracts()

        # Start order monitor (Layer 2)
        self._start_order_monitor()

        # Notify startup
        mode = "DRY RUN" if self.dry_run else "LIVE"
        self._notify(
            f"STARTED ({mode}) | Equity: ${self.equity:,.2f} | "
            f"Positions: {len(self.positions)}"
        )

        # Signal handlers for graceful shutdown
        def _handle_signal(signum, frame):
            self.logger.info("Signal %s received, shutting down...", signum)
            self._shutdown_requested = True

        signal.signal(signal.SIGINT, _handle_signal)
        # Windows uses SIGBREAK (Ctrl+Break); SIGTERM only works on Unix
        try:
            signal.signal(signal.SIGBREAK, _handle_signal)  # Windows
        except (AttributeError, ValueError):
            pass
        try:
            signal.signal(signal.SIGTERM, _handle_signal)  # Unix
        except (ValueError, OSError):
            pass

        # Read connection_check_cycles from config
        app_cfg = get_config()
        ib_cfg = app_cfg.ib_live_v4
        connection_check_cycles = ib_cfg.connection_check_cycles

        last_scan = 0
        last_trailing = 0
        last_reconcile = 0
        last_regime = 0
        cycle_count = 0
        kill_switch_notified = False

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
                        self._notify("KILL SWITCH — trading paused")
                        kill_switch_notified = True
                else:
                    if kill_switch_notified:
                        self._notify("Kill switch cleared — trading resumed")
                        kill_switch_notified = False

                # ── Day reset ────────────────────────────────────────
                today = datetime.now().strftime("%Y-%m-%d")
                if today != self.day_start_date:
                    self.day_start_equity = self.equity
                    self.day_start_date = today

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
                    and cycle_count % connection_check_cycles == 0
                    and not self.connector.is_connection_alive()
                ):
                    self.logger.warning("[HEALTH] IB connection lost, reconnecting...")
                    self._notify("IB CONNECTION LOST — reconnecting...")
                    if self.order_monitor:
                        self.order_monitor.stop()
                    if self._connect_with_retry():
                        self._setup_order_manager()
                        self._start_order_monitor()
                        self._notify("IB CONNECTION RESTORED")
                    else:
                        break  # Shutdown requested during reconnect

                # ── Monitor thread health ────────────────────────────
                if self.order_monitor and not self.order_monitor.is_running:
                    self.logger.error(
                        "[HEALTH] OrderMonitor thread died! Restarting..."
                    )
                    add_notification(
                        "IB_LIVE",
                        "WARNING: OrderMonitor thread died — restarting L2 stop protection",
                    )
                    self._start_order_monitor()

                # ── Process manual close requests (from Telegram) ─────
                try:
                    self._process_close_requests()
                except Exception:
                    self.logger.error("[CYCLE] Close request error", exc_info=True)

                # ── Update positions (trailing stops) ────────────────
                if now - last_trailing >= self.trailing_update_interval:
                    try:
                        self._update_all_positions()
                    except Exception:
                        self.logger.error(
                            "[CYCLE] Error updating positions", exc_info=True
                        )
                    last_trailing = now

                # ── Scan for signals (skip if kill switch active) ────
                if kill_switch_active:
                    self._write_heartbeat("paused_kill_switch")
                elif now - last_scan >= self.scan_interval:
                    try:
                        self._scan_and_enter()
                    except Exception:
                        self.logger.error(
                            "[CYCLE] Error scanning signals", exc_info=True
                        )
                    last_scan = now

                # ── Reconciliation ───────────────────────────────────
                if now - last_reconcile >= self.reconcile_interval:
                    try:
                        self._periodic_reconciliation()
                    except Exception:
                        self.logger.error(
                            "[CYCLE] Error in reconciliation", exc_info=True
                        )
                    last_reconcile = now

                # ── Heartbeat ────────────────────────────────────────
                try:
                    self._write_heartbeat()
                except Exception as e:
                    self.logger.debug("Heartbeat write failed: %s", e)

                # Sleep (check for shutdown every second)
                for _ in range(min(30, self.trailing_update_interval)):
                    if self._shutdown_requested:
                        break
                    time.sleep(1)

        except KeyboardInterrupt:
            self.logger.info("Keyboard interrupt received")
        finally:
            self._shutdown()

    # =========================================================================
    # REGIME & I/O ENTRY CHECKS
    # =========================================================================

    def _update_regime(self) -> None:
        """Update market regime and VIX (called every ~5min)."""
        if self.regime_detector:
            try:
                regime_state = self.regime_detector.get_full_regime()
                if regime_state:
                    self.current_regime = regime_state.trend_regime.value
            except Exception as e:
                self.logger.debug("Regime update error: %s", e)

        # VIX update via price fetcher
        if self.price_fetcher:
            try:
                vix = self.price_fetcher.get_price("^VIX")
                if vix and vix > 0:
                    self.current_vix = float(vix)
            except Exception as e:
                self.logger.warning("VIX fetch failed (fail-close to 50.0): %s", e)
                self.current_vix = (
                    50.0  # Fail-close: assume extreme VIX (above 35 halt threshold)
                )

    def _check_io_entry_criteria(self, signal: dict) -> tuple[bool, str]:
        """I/O-dependent entry checks (before pure core filter).

        Replicates paper_trader_v4.py's _check_base_entry_criteria():
        circuit breakers, cooling, VIX halt, EOD, cooldown, sector regime,
        calendar safety.
        """
        symbol = signal.get("symbol", "")
        direction = "long" if signal.get("score", 0) > 0 else "short"

        # Circuit breakers (include candidate position for heat estimate)
        if self.circuit_breaker:
            try:
                positions_dict = {
                    sym: {
                        "entry_price": b.position.entry_price,
                        "stop_loss": b.position.stop_loss,
                        "shares": b.position.shares,
                        "multiplier": b.position.multiplier,
                    }
                    for sym, b in self.positions.items()
                }
                # Include candidate position risk in heat check (min 1 share)
                cand_entry = signal.get("entry_price", 0)
                cand_stop = signal.get("stop_loss", 0)
                cand_mult = signal.get("multiplier", 1.0)
                if cand_entry > 0 and cand_stop > 0 and symbol not in positions_dict:
                    positions_dict[symbol] = {
                        "entry_price": cand_entry,
                        "stop_loss": cand_stop,
                        "shares": 1,
                        "multiplier": cand_mult,
                    }
                can_trade, cb_reason = self.circuit_breaker.check_all(
                    equity=self.equity,
                    vix=self.current_vix,
                    positions=positions_dict,
                )
                if not can_trade:
                    self._cb_reason = cb_reason
                    if not self._cb_notified:
                        self._notify(f"CIRCUIT BREAKER — {cb_reason}")
                        self._cb_notified = True
                    return False, f"Circuit breaker: {cb_reason}"
                else:
                    # CB cleared — notify once on recovery
                    if self._cb_notified:
                        self._notify("CIRCUIT BREAKER cleared — trading resumed")
                        self._cb_notified = False
                        self._cb_reason = ""
            except Exception as e:
                self.logger.warning("Circuit breaker check error (fail-close): %s", e)
                return False, "Circuit breaker error (fail-close)"

        # Cooling period (smart cooldown: 3 losses > $3 = 30min pause)
        if self.cooling_until and datetime.now() < self.cooling_until:
            remaining = (self.cooling_until - datetime.now()).total_seconds() / 60
            if not self._cooling_notified:
                self._notify(f"COOLING — {remaining:.0f}min pause (consecutive losses)")
                self._cooling_notified = True
            return False, f"Cooling ({remaining:.0f}min)"
        elif self.cooling_until:
            # Cooling period expired — reset state
            self.cooling_until = None
            self.consecutive_losses = 0
            self._cooling_notified = False
            self._notify("COOLING cleared — trading resumed")

        # VIX halt
        vix_threshold = self._app_cfg.circuit_breakers.vix_halt_level
        if self.current_vix > vix_threshold:
            return False, f"VIX {self.current_vix:.0f} > {vix_threshold}"

        # EOD check: don't enter near market close
        # Exempt: crypto, crypto futures, CME futures, forex, CFD indices
        _eod_exempt = (
            is_crypto(symbol)
            or is_crypto_futures(symbol)
            or is_futures(symbol)
            or is_forex(symbol)
            or is_cfd_index(symbol)
        )
        if not _eod_exempt and self.calendar:
            try:
                eod_minutes = self._app_cfg.market_hours.eod_close_minutes
                should_close, eod_reason = self.calendar.should_close_for_eod(
                    symbol, minutes_before_close=eod_minutes
                )
                if should_close:
                    return False, f"EOD: {eod_reason}"
            except Exception as e:
                self.logger.debug("EOD check error for %s: %s", symbol, e)

        # Recently closed cooldown
        if symbol in self.recently_closed:
            closed_time = self.recently_closed[symbol]
            elapsed = datetime.now() - closed_time
            if elapsed < timedelta(minutes=REOPEN_COOLDOWN_MINUTES):
                remaining = REOPEN_COOLDOWN_MINUTES - elapsed.total_seconds() / 60
                return False, f"Cooldown ({remaining:.0f}min)"

        # Sector regime: check sector momentum
        # Exempt: crypto, crypto futures, CME futures, forex, CFD indices
        if not _eod_exempt and self.sector_regime:
            try:
                can_trade, _, sector_reason = (
                    self.sector_regime.should_trade_with_sector(symbol, direction)
                )
                if not can_trade:
                    return False, f"Sector: {sector_reason}"
            except Exception as e:
                self.logger.warning("Sector regime check failed for %s: %s", symbol, e)

        # Calendar safety: FOMC, CPI, earnings, etc.
        # Exempt: crypto, crypto futures, CME futures, forex, CFD indices
        if not _eod_exempt and self.calendar:
            try:
                window = self.calendar.is_safe_to_trade(symbol)
                if hasattr(window, "can_trade") and not window.can_trade:
                    return False, f"Calendar: {window.reason}"
            except Exception as e:
                self.logger.warning(
                    "Calendar safety check failed for %s: %s", symbol, e
                )

        return True, "OK"

    def _check_intra_cycle_correlation(
        self, symbol: str, cycle_entries: list[str]
    ) -> bool:
        """Check correlation between candidate and existing positions + cycle entries.

        Returns True if OK (no correlation conflict), False if blocked.

        1. Hardcoded CORRELATED_PAIRS check (instant, no I/O) against both
           existing positions and cycle entries.
        2. Statistical correlation check (data fetch) against cycle entries only
           (existing positions were already checked at their own entry time).
        """
        # Build combined list: existing positions + symbols entered this cycle
        symbols_to_check = list(self.positions.keys()) + list(cycle_entries)
        if not symbols_to_check:
            return True

        # --- Stage 1: Hardcoded CORRELATED_PAIRS (no I/O, always checked) ---
        correlated_peers = CORRELATED_PAIRS.get(symbol, set())
        for peer in correlated_peers:
            if peer in symbols_to_check:
                self.logger.info("Hardcoded correlation block: %s <-> %s", symbol, peer)
                return False

        # --- Stage 2: Statistical correlation (cycle entries only) ---
        if not cycle_entries or not self.data_fetcher:
            return True

        threshold = (
            self.config.crypto.correlation_threshold
            if is_crypto(symbol) or is_crypto_futures(symbol)
            else self.config.risk.correlation_threshold_stock
        )

        try:
            import pandas as pd

            new_data = self.data_fetcher.fetch(symbol, period="30d", interval="1d")
            if new_data is None or len(new_data) < 20:
                return True  # Can't check, allow

            for other in cycle_entries:
                try:
                    other_data = self.data_fetcher.fetch(
                        other, period="30d", interval="1d"
                    )
                    if other_data is None or len(other_data) < 20:
                        continue
                    combined = pd.DataFrame(
                        {"new": new_data["close"], "other": other_data["close"]}
                    ).dropna()
                    if len(combined) < 10:
                        continue
                    corr = combined["new"].corr(combined["other"])
                    if abs(corr) >= threshold:
                        self.logger.info(
                            "Intra-cycle correlation: %s vs %s = %.2f (threshold %.2f)",
                            symbol,
                            other,
                            corr,
                            threshold,
                        )
                        return False
                except Exception as e:
                    self.logger.debug(
                        "Intra-cycle corr error %s vs %s: %s", symbol, other, e
                    )
        except Exception as e:
            self.logger.debug("Intra-cycle correlation check error: %s", e)

        return True

    # =========================================================================
    # SIGNAL SCANNING
    # =========================================================================

    def _scan_and_enter(self) -> None:
        """Scan all validated symbols for signals and attempt entries.

        Replicates paper_trader_v4.py scan_for_signals() pattern:
        1. Group symbols by timeframe
        2. Filter out closed markets (non-crypto)
        3. Batch fetch market data per timeframe (parallel)
        4. Score each symbol via UnifiedSignalScorer
        5. Validate signals, sort by |score|
        6. For each signal: I/O checks → core filter → execute entry
        """
        if not self.scorer or not self.data_fetcher:
            self.logger.debug("No scorer/fetcher available, skipping scan")
            return

        symbols = list(self.validated_symbols.keys())
        if not symbols:
            self.logger.warning("No validated symbols to scan")
            return

        # ── Group by timeframe ────────────────────────────────────────
        by_timeframe: dict[str, list[str]] = {}
        for symbol in symbols:
            tf = self._get_timeframe(symbol)
            by_timeframe.setdefault(tf, []).append(symbol)

        # ── Filter spot crypto if disabled for session ────────────────
        # (Crypto futures trade on CME, not affected by spot restrictions)
        if self._crypto_disabled:
            for tf in list(by_timeframe.keys()):
                by_timeframe[tf] = [
                    s
                    for s in by_timeframe[tf]
                    if not is_crypto(s) or is_crypto_futures(s)
                ]
                if not by_timeframe[tf]:
                    del by_timeframe[tf]

        # ── Filter closed markets (exempt: crypto, futures, forex, CFDs) ──
        if self.calendar:
            for tf in list(by_timeframe.keys()):
                by_timeframe[tf] = [
                    s
                    for s in by_timeframe[tf]
                    if is_crypto(s)
                    or is_crypto_futures(s)
                    or is_futures(s)
                    or is_forex(s)
                    or is_cfd_index(s)
                    or self.calendar.is_market_open(s)
                ]
                if not by_timeframe[tf]:
                    del by_timeframe[tf]

        total_symbols = sum(len(v) for v in by_timeframe.values())
        if total_symbols == 0:
            self.logger.debug("No markets open, skipping scan")
            return

        # ── Batch fetch & score (parallel per timeframe) ──────────────
        signals: list[dict] = []
        executor = self._fetch_executor
        fetch_tasks: dict[str, tuple] = {}
        for tf, tf_symbols in by_timeframe.items():
            period = "60d" if tf in ("4h", "1h") else "5d"
            self.logger.info("Batch fetching %s symbols (%s)", len(tf_symbols), tf)
            future = executor.submit(
                self.data_fetcher.fetch_batch,
                tf_symbols,
                interval=tf,
                period=period,
            )
            fetch_tasks[tf] = (future, tf_symbols)

        for tf, (future, tf_symbols) in fetch_tasks.items():
            try:
                batch_data = future.result(timeout=BATCH_TIMEOUT)
            except Exception as e:
                self.logger.error("Batch fetch FAILED (%s): %s", tf, e)
                continue

            for symbol in tf_symbols:
                try:
                    df = batch_data.get(symbol)
                    if df is None or len(df) < MIN_TREND_BARS:
                        continue

                    # Validate OHLCV data quality before scoring
                    if _ohlcv_validator is not None:
                        validation = _ohlcv_validator.validate(df, symbol)
                        if not validation.is_valid:
                            self.logger.warning(
                                "[OHLCV_REJECT] %s: %s", symbol, validation.errors
                            )
                            continue

                    signal_obj = self.scorer.generate_signal(df, symbol)
                    if signal_obj is None or signal_obj.score == 0:
                        continue

                    sig = {
                        "symbol": symbol,
                        "score": signal_obj.score,
                        "direction": signal_obj.direction,
                        "entry_quality": signal_obj.entry_quality,
                        "entry_price": signal_obj.price,
                        "stop_loss": signal_obj.stop_loss,
                        "target": signal_obj.target,
                        "risk_reward": signal_obj.risk_reward,
                        "efficiency_ratio": self._calculate_efficiency_ratio(df),
                        "atr": self._calculate_atr(df),
                        "df": df,  # For A2/A3 momentum/volume checks
                    }

                    # Convert Yahoo local-currency prices to USD for intl stocks
                    # (e.g., .JO=ZAR, .L=GBp, .T=JPY). No-op for US/crypto.
                    sig["entry_price"] = get_price_in_usd(sig["entry_price"], symbol)
                    sig["stop_loss"] = get_price_in_usd(sig["stop_loss"], symbol)
                    sig["target"] = get_price_in_usd(sig["target"], symbol)
                    sig["atr"] = get_price_in_usd(sig["atr"], symbol)

                    # Validate signal integrity
                    if validate_signal and not validate_signal(
                        sig, symbol=symbol, strict=True, log_rejections=True
                    ):
                        continue

                    # Capture signal price for TCA (before live price override)
                    sig["signal_price"] = sig["entry_price"]

                    # Use live price if available (convert to USD like signal prices)
                    price = self._get_current_price(symbol)
                    if price and price > 0:
                        sig["entry_price"] = get_price_in_usd(price, symbol)

                    signals.append(sig)
                except Exception as e:
                    self.logger.debug("Signal error %s: %s", symbol, e)

        # ── Sort by absolute score (strongest first) ──────────────────
        signals.sort(key=lambda s: abs(s.get("score", 0)), reverse=True)

        self.logger.info(
            "Scan complete: %s signals from %s symbols", len(signals), total_symbols
        )

        # ── Attempt entries (with intra-cycle correlation tracking) ────
        cycle_entries: list[str] = []

        for sig in signals:
            symbol = sig.get("symbol", "")

            # Skip symbols we already hold
            if symbol in self.positions:
                continue

            # Stage 1: I/O checks (circuit breakers, calendar, VIX, cooldown)
            ok, reason = self._check_io_entry_criteria(sig)
            if not ok:
                self._log_decision("SKIP", symbol, reason)
                continue

            # Correlation check: hardcoded pairs (vs positions + cycle) + statistical (vs cycle)
            corr_ok = self._check_intra_cycle_correlation(symbol, cycle_entries)
            if not corr_ok:
                self._log_decision("SKIP", symbol, "Correlation block")
                continue

            # Stage 2: Pure core filter (position limits, quality, R:R, sector)
            decision = self._can_enter(sig)
            if not decision.can_enter:
                self._log_decision("SKIP", symbol, decision.reason)
                continue

            # Stage 3: Execute entry (places IB bracket order)
            self.logger.info(
                "[SIGNAL] %s: score=%s, quality=%s, R:R=%.1f",
                symbol,
                sig["score"],
                sig.get("entry_quality"),
                sig.get("risk_reward", 0),
            )
            success = self._execute_entry(symbol, sig)
            if success:
                cycle_entries.append(symbol)
                self.logger.info("[ENTRY] %s executed successfully", symbol)

    def _shutdown(self) -> None:
        """Graceful shutdown: save state, stop monitors, disconnect."""
        self.logger.info("Shutting down...")
        self._notify(
            f"SHUTDOWN | Equity: ${self.equity:,.2f} | "
            f"Positions: {len(self.positions)}"
        )

        if self.order_monitor:
            self.order_monitor.stop()

        self._fetch_executor.shutdown(wait=False)

        self.save_state()

        if self.connector and not self.dry_run:
            self.connector.disconnect()

        self.logger.info("Shutdown complete")

    # =========================================================================
    # STATUS
    # =========================================================================

    def print_status(self) -> None:
        """Print current status summary."""
        self.load_state()

        print(f"\n{'=' * 60}")
        print(f"IB LIVE V4 — {self.portfolio_name} Portfolio")
        print(f"{'=' * 60}")
        print(f"  Equity:     ${self.equity:>10,.2f}")
        print(f"  Cash:       ${self.cash:>10,.2f}")
        print(f"  Positions:  {len(self.positions)}")
        print(f"  Trades:     {len(self.trades)}")
        print(f"  Commissions:${self.total_commissions:>10,.2f}")

        if self.trades:
            wins = sum(1 for t in self.trades if t.pnl > 0 and not t.is_partial)
            losses = sum(1 for t in self.trades if t.pnl <= 0 and not t.is_partial)
            total = wins + losses
            wr = (wins / total * 100) if total > 0 else 0
            total_pnl = sum(t.pnl for t in self.trades)
            print(f"  Win Rate:   {wr:.1f}% ({wins}W / {losses}L)")
            print(f"  Total P&L:  ${total_pnl:>+10,.2f}")

        if self.positions:
            print(f"\n{'─' * 60}")
            print("  Open Positions:")
            for sym, bridge in self.positions.items():
                pos = bridge.position
                pnl = pos.get_pnl(pos.current_price)
                pnl_pct = pos.get_pnl_pct(pos.current_price)
                sl_id = bridge.orders.sl_order_id or "NONE"
                print(
                    f"    {sym:>10s}  {pos.direction:>5s}  "
                    f"x{pos.shares:.4f}  "
                    f"P&L: ${pnl:>+8.2f} ({pnl_pct:>+5.1f}%)  "
                    f"SL: {sl_id}"
                )

        print(f"{'=' * 60}\n")


# =============================================================================
# CLI HELPERS — reset / close-all
# =============================================================================


def _reset_state_files(portfolio_name: str, initial_capital: float) -> None:
    """Reset state file and circuit breaker to clean initial state."""
    now = datetime.now().isoformat()
    today = datetime.now().strftime("%Y-%m-%d")

    # ── Reset ib_live_v4.json ──────────────────────────────────────────
    state_file = PROJECT_ROOT / "data" / "ib_live_v4.json"
    clean_state = {
        "schema_version": 1,
        "version": "ib_live_v4",
        "portfolio": portfolio_name.upper(),
        "timestamp": now,
        "equity": initial_capital,
        "cash": initial_capital,
        "total_commissions": 0.0,
        "peak_equity": initial_capital,
        "consecutive_losses": 0,
        "day_start_equity": initial_capital,
        "day_start_date": today,
        "positions": {},
        "trades": [],
        "recently_closed": {},
    }
    safe_write_json(str(state_file), clean_state)
    print(
        f"  [OK] Reset {state_file.name}: equity=${initial_capital:,.0f}, 0 positions"
    )

    # ── Reset circuit breaker ──────────────────────────────────────────
    cb_file = (
        PROJECT_ROOT / "data" / f"circuit_breaker_ib_{portfolio_name.lower()}.json"
    )
    clean_cb = {
        "day_start_equity": initial_capital,
        "week_start_equity": initial_capital,
        "peak_equity": initial_capital,
        "day_start_timestamp": now,
        "week_start_timestamp": now,
        "halted_until": None,
        "halt_reason": "",
        "halt_breaker": None,
        "trip_history": [],
        "saved_at": now,
    }
    safe_write_json(str(cb_file), clean_cb)
    print(f"  [OK] Reset {cb_file.name}: peak=${initial_capital:,.0f}, no halts")


def _close_all_positions(
    connector: IBKRConnector,
    portfolio_name: str,
    initial_capital: float,
) -> None:
    """Cancel all orders, close all IB positions, then reset state files."""
    logger = logging.getLogger("ib_live_v4.close_all")

    # ── Step 1: Cancel ALL open orders (including ghosts) ──────────────
    print("\n[1/4] Cancelling all open orders...")
    connector.ib.reqGlobalCancel()
    time.sleep(2)  # Let IB process cancellations
    print("  [OK] Global cancel sent")

    # ── Step 2: Get real IB positions ──────────────────────────────────
    print("\n[2/4] Fetching IB positions...")
    positions = connector.get_positions()
    # Filter out zero-quantity positions (fully closed)
    positions = [p for p in positions if p["position"] != 0]

    if not positions:
        print("  No open positions found in IB account")
        print("\n[3/4] Skipping (no positions to close)")
        print("\n[4/4] Resetting state files...")
        _reset_state_files(
            portfolio_name=portfolio_name, initial_capital=initial_capital
        )
        print("\nDone! Account is clean.")
        return

    print(f"  Found {len(positions)} positions:")
    for p in positions:
        direction = "LONG" if p["position"] > 0 else "SHORT"
        print(
            f"    {p['symbol']}: {direction} {abs(p['position']):.4g} @ avg ${p['avg_cost']:.2f}"
        )

    # ── Step 3: Place market close orders ──────────────────────────────
    print(f"\n[3/4] Placing {len(positions)} market close orders...")
    order_mgr = OrderManager(ib=connector.ib, account_id=connector.account_id)
    order_ids = []

    for p in positions:
        action = "SELL" if p["position"] > 0 else "BUY"
        qty = abs(p["position"])
        req = OrderRequest(
            contract=p["contract"],  # Already qualified by IB
            action=action,
            quantity=qty,
            order_type=OrderType.MARKET,
            time_in_force=TimeInForce.GTC,
        )
        order_id = order_mgr.create_order(req)
        if order_id is not None:
            order_ids.append((order_id, p["symbol"]))
            print(f"  Sent: {action} {qty:.4g} {p['symbol']} (order #{order_id})")
        else:
            logger.error("Failed to place close order for %s", p["symbol"])
            print(f"  FAILED: {p['symbol']} — could not place order")

    if not order_ids:
        print("\n  ERROR: No close orders placed. State NOT reset (safety).")
        return

    # ── Step 4: Wait for fills ─────────────────────────────────────────
    print(f"\n[4/4] Waiting for {len(order_ids)} fills (30s timeout)...")
    timeout = 30
    start = time.time()
    filled = set()

    while time.time() - start < timeout and len(filled) < len(order_ids):
        # Let IB process events
        try:
            connector.ib.sleep(0.5)
        except Exception:
            time.sleep(0.5)  # Fallback when IB event loop unavailable

        for oid, sym in order_ids:
            if oid in filled:
                continue
            info = order_mgr.get_order_status(oid)
            if info and info.status == "Filled":
                filled.add(oid)
                fill_price = info.avg_fill_price or 0
                print(f"  Filled: {sym} @ ${fill_price:.2f}")

    # ── Result ─────────────────────────────────────────────────────────
    if len(filled) == len(order_ids):
        print(f"\n  All {len(filled)} positions closed!")
        print("\nResetting state files...")
        _reset_state_files(
            portfolio_name=portfolio_name, initial_capital=initial_capital
        )
        print("\nDone! Account is clean.")
    else:
        unfilled = [sym for oid, sym in order_ids if oid not in filled]
        print(f"\n  WARNING: {len(unfilled)} orders not filled: {', '.join(unfilled)}")
        print("  State NOT reset (safety). Check IB Gateway manually.")
        logger.warning("Close-all incomplete: unfilled orders for %s", unfilled)


# =============================================================================
# CLI ENTRY POINT
# =============================================================================


def main():
    # ── Windows UTF-8 Fix (must be before any logging) ─────────────────
    # Windows console defaults to cp1252, which can't encode emoji (🧪, etc.)
    # Wrap stdout/stderr with UTF-8 to prevent UnicodeEncodeError
    import io
    import sys

    if sys.platform == "win32":
        if hasattr(sys.stdout, "buffer"):
            sys.stdout = io.TextIOWrapper(
                sys.stdout.buffer, encoding="utf-8", errors="replace"
            )
        if hasattr(sys.stderr, "buffer"):
            sys.stderr = io.TextIOWrapper(
                sys.stderr.buffer, encoding="utf-8", errors="replace"
            )

    parser = argparse.ArgumentParser(
        description="IB Live V4 Trader — src/core integrated"
    )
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
    parser.add_argument(
        "--status", action="store_true", help="Show current status and exit"
    )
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
    args = parser.parse_args()

    # ── Logging Setup ───────────────────────────────────────────────────
    log_file = PROJECT_ROOT / "logs" / "ib_live_v4.log"
    log_file.parent.mkdir(exist_ok=True)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(str(log_file), encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )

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
        _reset_state_files(portfolio_name=portfolio_name, initial_capital=capital)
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
            _close_all_positions(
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
    connector = None
    if not args.dry_run and not args.status:
        connector = IBKRConnector(
            host=ib_cfg.host,
            port=ib_cfg.port,
            client_id=ib_cfg.client_id,
            timeout=ib_cfg.timeout,
            max_reconnect_attempts=ib_cfg.max_reconnect_attempts,
        )

    # Optional dependencies (best-effort)
    data_fetcher = None
    price_fetcher = None
    regime_detector = None
    sector_regime = None
    calendar = None
    circuit_breaker = None
    scorer = None

    if HybridFetcher:
        try:
            data_fetcher = HybridFetcher()
        except Exception as e:
            logger.warning("Failed to init HybridFetcher: %s", e)

    if PriceFetcher:
        try:
            price_fetcher = PriceFetcher(data_fetcher=data_fetcher)
        except Exception as e:
            logger.warning("Failed to init PriceFetcher: %s", e)

    if MarketRegimeDetector:
        try:
            regime_detector = MarketRegimeDetector()
        except Exception as e:
            logger.warning("Failed to init MarketRegimeDetector: %s", e)

    if SectorRegimeDetector:
        try:
            sector_regime = SectorRegimeDetector()
        except Exception as e:
            logger.warning("Failed to init SectorRegimeDetector: %s", e)

    if TradingCalendar:
        try:
            calendar = TradingCalendar()
        except Exception as e:
            logger.warning("Failed to init TradingCalendar: %s", e)

    if CircuitBreakerManager:
        try:
            circuit_breaker = CircuitBreakerManager(
                config=app_cfg.circuit_breakers,
                initial_capital=virtual_equity or 10000.0,
                state_file=PROJECT_ROOT
                / "data"
                / f"circuit_breaker_ib_{portfolio_name.lower()}.json",
            )
        except Exception as e:
            logger.warning("Failed to init CircuitBreakerManager: %s", e)

    if UnifiedSignalScorer:
        try:
            scorer = UnifiedSignalScorer()
        except Exception as e:
            logger.warning("Failed to init UnifiedSignalScorer: %s", e)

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
    )

    if args.interval:
        trader.scan_interval = args.interval

    # ── Execute ─────────────────────────────────────────────────────────
    if args.status:
        trader.print_status()
    else:
        trader.run()


if __name__ == "__main__":
    main()
