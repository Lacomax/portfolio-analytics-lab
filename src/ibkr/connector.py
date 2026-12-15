#!/usr/bin/env python3
"""
IBKR CONNECTOR - Interactive Brokers Connection Handler
========================================================
Implementación completa del conector con Interactive Brokers usando ib_async

Features:
- Conexión a TWS/IB Gateway
- Gestión de reconexión automática
- Manejo de errores robusto
- Paper trading y live trading
- Monitoreo de cuenta
- Subscripción a datos en tiempo real

Requirements:
    pip install ib-async

Usage:
    from src.ibkr.connector import IBKRConnector

    connector = IBKRConnector(
        host='127.0.0.1',
        port=7497,  # Paper trading
        client_id=1
    )

    if connector.connect():
        account_info = connector.get_account_summary()
        print(f"Net Liquidation: ${account_info['NetLiquidation']}")
"""

from __future__ import annotations

import atexit
import logging
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

try:
    from ib_async import (
        IB,
        Contract,
        Crypto,
        Future,
        LimitOrder,
        MarketOrder,
        Order,
        Stock,
        StopOrder,
        util,  # noqa: F401 - Used for IBKR utilities
    )

    IB_ASYNC_AVAILABLE = True
except ImportError:
    IB_ASYNC_AVAILABLE = False
    # Fallback: use Any so pyright doesn't complain about attribute access
    IB: Any = object  # type: ignore[no-redef]
    Contract: Any = object  # type: ignore[no-redef]
    Stock: Any = object  # type: ignore[no-redef]
    Future: Any = object  # type: ignore[no-redef]
    Crypto: Any = object  # type: ignore[no-redef]
    Order: Any = object  # type: ignore[no-redef]
    MarketOrder: Any = object  # type: ignore[no-redef]
    LimitOrder: Any = object  # type: ignore[no-redef]
    StopOrder: Any = object  # type: ignore[no-redef]

    logging.getLogger(__name__).warning(
        "ib-async not installed. Install with: pip install ib-async"
    )


# Setup logging
logger = logging.getLogger(__name__)


class ConnectionStatus(Enum):
    """Estados de conexión"""

    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    RECONNECTING = "reconnecting"
    ERROR = "error"


@dataclass
class AccountInfo:
    """Información de cuenta IB"""

    account_id: str
    net_liquidation: float
    total_cash: float
    buying_power: float
    gross_position_value: float
    maintenance_margin: float
    available_funds: float
    excess_liquidity: float

    def to_dict(self) -> dict[str, object]:
        return {
            "account_id": self.account_id,
            "net_liquidation": self.net_liquidation,
            "total_cash": self.total_cash,
            "buying_power": self.buying_power,
            "gross_position_value": self.gross_position_value,
            "maintenance_margin": self.maintenance_margin,
            "available_funds": self.available_funds,
            "excess_liquidity": self.excess_liquidity,
        }


class IBKRConnector:
    """
    Conector principal para Interactive Brokers

    Gestiona toda la comunicación con TWS/IB Gateway
    """

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 4002,  # FIX: Changed default from 7497 (TWS) to 4002 (Gateway paper) to match config.yaml
        client_id: int = 1,
        timeout: int = 30,
        auto_reconnect: bool = True,
        max_reconnect_attempts: int = 5,
        readonly: bool = False,
        account_id: str | None = None,
    ):
        """
        Inicializa el conector IBKR

        Args:
            host: IP de TWS/Gateway (default: localhost)
            port: Puerto (4002=Gateway paper (default), 4001=Gateway live, 7497=TWS paper, 7496=TWS live)
            client_id: ID único del cliente (1-32)
            timeout: Timeout de conexión en segundos
            auto_reconnect: Reconectar automáticamente si se pierde conexión
            max_reconnect_attempts: Máximo número de intentos de reconexión
            readonly: Si True, no permite ejecutar órdenes (modo lectura)
            account_id: ID de cuenta (opcional, se detecta automáticamente si no se especifica)
        """
        if not IB_ASYNC_AVAILABLE:
            raise ImportError("ib-async is required. Install with: pip install ib-async")

        self.host = host
        self.port = port
        self.base_client_id = client_id  # Preferred client ID
        self.client_id = client_id  # Actual connected client ID (may differ after fallback)
        self.max_client_id_offset = 5  # Try base_id through base_id+5
        self.timeout = timeout
        self.auto_reconnect = auto_reconnect
        self.max_reconnect_attempts = max_reconnect_attempts
        self.readonly = readonly
        self.account_id = account_id

        # IB object
        self.ib: Any = None
        self.status = ConnectionStatus.DISCONNECTED
        self.reconnect_attempts = 0
        self._reconnecting = False  # Prevents recursive reconnect loops

        # Callbacks
        self.on_connected_callback: Callable[[], None] | None = None
        self.on_disconnected_callback: Callable[[], None] | None = None
        self.on_error_callback: Callable[[int, int, str], None] | None = None

        # Farm status tracking (set by IB info codes 2104/2108)
        self.market_data_farm_ok: bool = False
        # Bug #113: secdefil recovery flag — set when 2158 arrives after being down
        self.secdefil_recovered: bool = False

        # Error 326 tracking: set by _on_error callback, checked by connect() loop
        self._error_326_seen: bool = False
        # Suppress auto-reconnect during initial connect() loop
        self._initial_connecting: bool = False
        # Deferred reconnect flag: set by _on_error() for critical errors,
        # checked by ensure_connected() on the next scan cycle. This avoids
        # calling blocking reconnect() from within the ib_async event loop
        # callback, which causes "This event loop is already running" (v3.59.2).
        self._needs_reconnect: bool = False
        # Data-loss awareness: 1101 = data lost, 1102 = data maintained
        self._data_lost_on_reconnect: bool = False
        # Bug #66: Timestamp of last Error 1100 — used by callers to enforce
        # a cooldown before reconnecting (TWS server reset can cause rapid
        # 1100 cycling for 5-10 min after the nightly window ends).
        self._last_error_1100_time: float = 0.0
        # Disconnect duration tracking — stamped on the first disconnectedEvent,
        # cleared on connectedEvent. The supervisor (paper_trader_v4 main loop)
        # reads disconnect_duration_s to decide when to escalate to an IBC
        # CommandServer RESTART (>5 min outage = TWS likely stuck on auth dialog).
        self._disconnect_started_at: float | None = None

        # PnL streaming (reqPnL)
        self._pnl_callback: Callable[..., None] | None = None
        self._pnl_req_id: int | None = None

        # Register cleanup on process exit
        self._register_cleanup()

        logger.info(f"IBKRConnector initialized: {host}:{port} (client_id={client_id})")

        # Determinar tipo de cuenta
        if port in [7497, 4002]:
            self.account_type = "PAPER"
            logger.info("🧪 PAPER TRADING MODE")
        else:
            self.account_type = "LIVE"
            logger.warning("💰 LIVE TRADING MODE - Real money at risk!")

    def _clear_stale_session(self, cid: int) -> None:
        """Try to clear a stale IB session by quick connect+disconnect.

        When a previous instance crashed without disconnecting, the IB Gateway
        holds the client ID for ~30-60s. A quick connect+disconnect forces
        the stale session to release sooner.

        Args:
            cid: Client ID to clear
        """
        try:
            temp_ib = IB()
            temp_ib.connect(
                host=self.host,
                port=self.port,
                clientId=cid,
                timeout=5,
                readonly=True,
            )
            temp_ib.disconnect()
            time.sleep(1)  # Brief pause for Gateway to process disconnect
            logger.info(f"[STALE] Cleared stale session for client_id={cid}")
        except Exception as e:
            logger.debug("[STALE] Clear failed for client_id=%d: %s", cid, e)

    def _try_connect_with_id(self, cid: int, connect_timeout: int | None = None) -> bool:
        """Attempt connection with a specific client ID.

        Args:
            cid: Client ID to use
            connect_timeout: Override timeout for this attempt (uses self.timeout if None)

        Returns:
            True if connected successfully
        """
        timeout = connect_timeout if connect_timeout is not None else self.timeout

        # Create fresh IB instance
        if self.ib is None:
            self.ib = IB()
            # F042: bug #29 fixed qualifyContracts only (via a per-call timeout
            # override that reverts). Hot-path calls ib.portfolio(), placeOrder,
            # reqCurrentTime still ran with the default RequestTimeout=0
            # (infinite) and could hang main loop on `secdefil` outage. Set a
            # 30s persistent timeout covering ALL synchronous requests.
            # Event-based subscriptions (tickers, orderStatus streaming) are
            # unaffected per ib_async docs — RequestTimeout applies to
            # `run_until_done` helpers and blocking one-shot requests only.
            self.ib.RequestTimeout = 30
            self.ib.connectedEvent += self._on_connected
            self.ib.disconnectedEvent += self._on_disconnected
            self.ib.errorEvent += self._on_error

        self.ib.connect(
            host=self.host,
            port=self.port,
            clientId=cid,
            timeout=timeout,
            readonly=self.readonly,
        )

        if self.ib.isConnected():
            self.client_id = cid
            self.status = ConnectionStatus.CONNECTED
            self.reconnect_attempts = 0

            accounts = self.ib.managedAccounts()
            if accounts:
                self.account_id = accounts[0]
                logger.info(f"[OK] Connected to account: {self.account_id} (client_id={cid})")
            else:
                logger.warning("[WARN] No managed accounts found")
            return True

        return False

    def _register_cleanup(self) -> None:
        """Register atexit handler to ensure IB disconnects on process exit."""

        def _cleanup() -> None:
            if self.ib and self.ib.isConnected():
                try:
                    self.ib.disconnect()
                    logger.info("IB disconnected (atexit cleanup)")
                except Exception:
                    logger.debug("atexit cleanup failed", exc_info=True)

        atexit.register(_cleanup)

    def connect(
        self,
        max_retries: int | None = None,
        zombie_wait_seconds: int = 30,
    ) -> bool:
        """
        Connect to TWS/IB Gateway with stale session clearing and ID fallback.

        Connection strategy (per retry attempt):
        1. Clear stale session on base_client_id (quick connect+disconnect)
        2. Try base_client_id
        3. If Error 326 (ID in use), try base_id+1, +2, ..., +5
        4. If all IDs exhausted, wait and retry the whole sequence

        Args:
            max_retries: Override max attempts (uses self.max_reconnect_attempts if None)
            zombie_wait_seconds: Wait time between retry rounds when all IDs fail

        Returns:
            True if connection successful, False if failed

        Improvement (2026-02-06):
            - Stale session clearing (quick connect+disconnect)
            - Client ID fallback: base_id through base_id+5
            - atexit cleanup to prevent future zombie sessions
            - Exponential backoff between retry rounds
        """
        from src.ibkr.exceptions import IBKRConnectionError

        max_attempts = max_retries if max_retries is not None else self.max_reconnect_attempts

        self._initial_connecting = True
        try:
            for attempt in range(max_attempts):
                if attempt > 0:
                    # Exponential backoff between retry rounds: 5s, 10s, 20s, 30s (max)
                    wait_time = min(5 * (2 ** (attempt - 1)), zombie_wait_seconds)
                    logger.info(f"Retry round {attempt + 1}/{max_attempts} in {wait_time}s...")
                    time.sleep(wait_time)

                self.status = ConnectionStatus.CONNECTING

                # Step 1: Try to clear stale session on base ID
                self._clear_stale_session(self.base_client_id)

                # Step 2: Try base_client_id, then fallback IDs
                for offset in range(self.max_client_id_offset + 1):
                    cid = self.base_client_id + offset

                    # Reset Error 326 flag before each ID attempt
                    self._error_326_seen = False

                    try:
                        # Reset IB instance for each ID attempt
                        self.ib = None

                        # Use shorter timeout for fallback IDs (Error 326 comes in <2s)
                        connect_timeout = self.timeout if offset == 0 else 10

                        logger.info(
                            f"Connecting to IB at {self.host}:{self.port} "
                            f"(client_id={cid}, round {attempt + 1}/{max_attempts})..."
                        )

                        if self._try_connect_with_id(cid, connect_timeout=connect_timeout):
                            return True

                        # Connected but isConnected() returned False
                        logger.warning(f"[WARN] Connection to client_id={cid} did not verify")

                    except Exception as e:
                        # Check Error 326 flag (set by _on_error callback)
                        # This is the primary detection: ib_async fires Error 326 via
                        # callback, then the blocking connect() eventually times out
                        # with an empty TimeoutError — so string matching doesn't work.
                        if self._error_326_seen:
                            logger.warning(f"[ZOMBIE] client_id={cid} in use, trying next...")
                            self.ib = None
                            continue  # Try next client ID

                        # Fallback: also check exception string
                        error_msg = str(e).lower()
                        if "clientid" in error_msg or "already in use" in error_msg:
                            logger.warning(f"[ZOMBIE] client_id={cid} in use, trying next...")
                            self.ib = None
                            continue  # Try next client ID

                        # Other connection error — don't try more IDs, go to next retry round
                        logger.error(f"[ERR] Connection error with client_id={cid}: {e}")
                        self.ib = None
                        break  # Exit ID loop, go to next retry round

                # All IDs exhausted for this round
                if attempt >= max_attempts - 1:
                    self.status = ConnectionStatus.ERROR
                    raise IBKRConnectionError(
                        f"Failed to connect after {max_attempts} rounds "
                        f"(tried client_ids {self.base_client_id}-"
                        f"{self.base_client_id + self.max_client_id_offset}). "
                        f"Restart IB Gateway or check config.",
                        host=self.host,
                        port=self.port,
                    )
        finally:
            self._initial_connecting = False

        self.status = ConnectionStatus.ERROR
        return False

    def _cancel_active_subscriptions(self) -> None:
        """Cancel active IB subscriptions before disconnect/reconnect.

        Prevents IB Error 322 (duplicate ticker ID) when reconnecting,
        which occurs because old account summary subscriptions linger on
        TWS/Gateway if not explicitly cancelled.
        """
        if not self.ib:
            return
        try:
            # Cancel account summary subscription via the low-level client.
            # ib_async's reqAccountSummary() uses an auto-incremented reqId
            # stored in wrapper._futures.  We cancel all known reqIds that
            # look like account summary requests.  The safest approach is
            # to use reqGlobalCancel() which cancels all open orders AND
            # subscriptions — but that is too aggressive (kills stop orders).
            # Instead, iterate wrapper pending requests and cancel summaries.
            client = getattr(self.ib, "client", None)
            wrapper = getattr(self.ib, "wrapper", None)
            if client and wrapper:
                # Cancel all pending futures (account summary, etc.)
                # The wrapper._futures dict holds reqId -> Future for active requests
                pending_req_ids = list(getattr(wrapper, "_futures", {}).keys())
                for req_id in pending_req_ids:
                    try:
                        client.cancelAccountSummary(req_id)
                    except Exception as e:
                        logger.debug("Best-effort cancel of req %s failed: %s", req_id, e)
                if pending_req_ids:
                    logger.debug(
                        "[DISCONNECT] Cancelled %d pending subscriptions",
                        len(pending_req_ids),
                    )
        except Exception as e:
            logger.debug("[DISCONNECT] Subscription cleanup error: %s", e)

    def disconnect(self) -> None:
        """Desconecta de IB"""
        if self.ib and self.ib.isConnected():
            logger.info("Disconnecting from IB...")
            self._cancel_active_subscriptions()
            self.ib.disconnect()
            self.status = ConnectionStatus.DISCONNECTED
            logger.info("Disconnected")

    def is_connected(self) -> bool:
        """Verifica si está conectado"""
        return self.ib is not None and self.ib.isConnected()

    def is_connection_alive(self) -> bool:
        """
        Check if connection is still alive and responsive.

        Improvement (2026-01-20):
            - Heartbeat monitoring
            - Tests connection with lightweight request
            - Detects stale/zombie connections

        Returns:
            True if connected and responsive, False otherwise
        """
        if not self.is_connected():
            return False

        try:
            # Test connection with lightweight request
            # reqCurrentTime() is fast and doesn't require subscriptions
            current_time = self.ib.reqCurrentTime()
            if current_time:
                logger.debug(f"[OK] Heartbeat check passed (server time: {current_time})")
                return True
            logger.warning("[WARN] Heartbeat failed - no response")
            return False

        except Exception as e:
            logger.warning(f"[WARN] Heartbeat error: {e}")
            return False

    def ensure_connected(self, cooldown_seconds: float = 300.0) -> bool:
        """
        Ensure connection is alive, reconnect if needed.

        Also checks the ``_needs_reconnect`` flag set by ``_on_error()``
        when a critical IB error (504/1100/1101) occurs inside the
        ib_async event loop callback (where blocking reconnect is not
        possible).

        Bug #66: After Error 1100 (TWS connectivity lost), enforces a
        cooldown before attempting reconnection. TWS server resets can
        cause rapid 1100 cycling for 5-10 min; reconnecting during this
        window leads to unstable connections and potential main loop hangs.

        Args:
            cooldown_seconds: Minimum seconds to wait after last 1100 before
                reconnecting. Default 300s (5 min). Callers can override.

        Returns:
            True if connected (or reconnected successfully)
        """
        from src.ibkr.exceptions import IBKRConnectionError

        # Check deferred reconnect flag from _on_error() callback
        if self._needs_reconnect:
            # Bug #66: Enforce cooldown after Error 1100 to let TWS stabilize.
            # Without this, reconnecting into an unstable TWS causes rapid
            # connect/disconnect cycling that can deadlock the main loop.
            since_last_1100 = time.time() - self._last_error_1100_time
            if self._last_error_1100_time > 0 and since_last_1100 < cooldown_seconds:
                # Defense-in-depth against the 1102-clears-cooldown logic in
                # _on_error: even if the 1102 event has not landed in this
                # callback yet, ``is_connection_alive`` sends a heartbeat
                # round-trip to TWS — if it succeeds, the disconnect was
                # transient and recovery is already complete. Treat that
                # exactly like a 1102 arrival: clear cooldown + reconnect
                # flag and report alive, so the main loop does not emit
                # phantom "IB DISCONNECTED" Telegram alerts (incident
                # 2026-05-03).
                if self.is_connection_alive():
                    logger.info(
                        "[RECONNECT] Cooldown active but connection alive — "
                        "treating as recovered (clearing cooldown)."
                    )
                    self._needs_reconnect = False
                    self._last_error_1100_time = 0.0
                    return True

                remaining = cooldown_seconds - since_last_1100
                logger.info(
                    "[RECONNECT] Error 1100 cooldown: %.0fs remaining (%.0fs/%.0fs elapsed). "
                    "Skipping reconnect this cycle.",
                    remaining,
                    since_last_1100,
                    cooldown_seconds,
                )
                # DON'T clear _needs_reconnect — retry next cycle
                return False

            logger.warning("[RECONNECT] Deferred reconnect flag set — forcing reconnection...")
            self._needs_reconnect = False
            # Clear the 1100 timestamp now that we're attempting reconnection
            self._last_error_1100_time = 0.0
            # Fall through to the reconnect logic below

        # First check if connection is alive
        elif self.is_connection_alive():
            return True

        logger.warning("[WARN] Connection not alive, attempting reconnect...")

        # Set _reconnecting to suppress _on_disconnected from re-setting
        # _needs_reconnect during the disconnect+reconnect cycle
        self._reconnecting = True
        try:
            # Disconnect cleanly first (cancel subscriptions to avoid Error 322)
            try:
                if self.ib:
                    self._cancel_active_subscriptions()
                    self.ib.disconnect()
            except Exception as e:
                logger.debug("Disconnect error during reconnect: %s", e)

            # Reset state
            self.ib = None
            self.status = ConnectionStatus.DISCONNECTED

            # Try to reconnect
            try:
                result = self.connect()
                if result and self._data_lost_on_reconnect:
                    logger.warning(
                        "[RECONNECT] Data lost (1101/504) — callers should re-verify orders"
                    )
                self._data_lost_on_reconnect = False  # Reset after reconnect attempt
                return result
            except IBKRConnectionError as e:
                logger.error(f"[ERR] Reconnection failed: {e}")
                return False
        finally:
            self._reconnecting = False

    def reconnect(self) -> bool:
        """
        Intenta reconectar

        Returns:
            True si reconexión exitosa
        """
        # Prevent recursive reconnect loops
        if self._reconnecting:
            logger.debug("Already in reconnect cycle, skipping")
            return False

        if self.reconnect_attempts >= self.max_reconnect_attempts:
            logger.error(f"Max reconnection attempts ({self.max_reconnect_attempts}) reached")
            return False

        try:
            self._reconnecting = True
            self.reconnect_attempts += 1
            logger.info(
                f"Reconnecting... (attempt {self.reconnect_attempts}/{self.max_reconnect_attempts})"
            )
            self.status = ConnectionStatus.RECONNECTING

            # Desconectar primero si está conectado (with flag set, won't trigger callback loop)
            if self.is_connected():
                self.disconnect()

            # Pequeña pausa antes de reconectar
            import time

            time.sleep(2)

            # Intentar conectar
            return self.connect()
        finally:
            self._reconnecting = False

    @property
    def data_lost_on_reconnect(self) -> bool:
        """True if last reconnect was 1101/504 (data lost), False if 1102 (maintained)."""
        return self._data_lost_on_reconnect

    # =========================================================================
    # PnL STREAMING
    # =========================================================================

    def subscribe_pnl(self, on_pnl_update: Callable[..., None] | None = None) -> int | None:
        """Subscribe to account-level PnL streaming via reqPnL.

        IB streams ``(dailyPnL, unrealizedPnL, realizedPnL)`` in real time.

        Args:
            on_pnl_update: Callback ``(daily, unrealized, realized) -> None``.

        Returns:
            Request ID for cancellation, or None on failure.
        """
        if not self.is_connected():
            logger.error("Cannot subscribe PnL: not connected")
            return None
        try:
            self._pnl_callback = on_pnl_update
            self._pnl_req_id = self.ib.client.getReqId()
            account = self.account_id or ""
            self.ib.reqPnL(account, "")
            self.ib.pnlEvent += self._on_pnl_update
            logger.info("PnL streaming subscribed for account %s", account)
            return self._pnl_req_id
        except Exception:
            logger.warning("Failed to subscribe PnL", exc_info=True)
            return None

    def _on_pnl_update(self, entry: Any) -> None:
        """Callback for reqPnL updates from IB."""
        try:
            daily = getattr(entry, "dailyPnL", None)
            unrealized = getattr(entry, "unrealizedPnL", None)
            realized = getattr(entry, "realizedPnL", None)
            if self._pnl_callback:
                self._pnl_callback(daily, unrealized, realized)
        except Exception:
            logger.debug("PnL update error", exc_info=True)

    # =========================================================================
    # IB SCANNER
    # =========================================================================

    def query_scanner(
        self,
        scan_code: str = "TOP_PERC_GAIN",
        location: str = "STK.US.MAJOR",
        instrument: str = "STK",
        above_price: float = 5.0,
        below_price: float = 500.0,
        above_volume: int = 500_000,
        max_results: int = 10,
    ) -> list[str]:
        """Query IB scanner for top movers (one-shot, not subscription).

        Returns list of symbol strings (e.g. ``["AAPL", "TSLA"]``).
        Empty list on failure — never raises.

        Args:
            scan_code: IB scan code (TOP_PERC_GAIN, MOST_ACTIVE, etc.).
            location: Market location (STK.US.MAJOR, STK.EU, etc.).
            instrument: Instrument type (STK, FUT, etc.).
            above_price: Minimum price filter.
            below_price: Maximum price filter.
            above_volume: Minimum volume filter.
            max_results: Maximum symbols to return.
        """
        if not self.is_connected():
            logger.warning("Cannot query scanner: not connected")
            return []
        try:
            from ib_async import ScannerSubscription

            sub = ScannerSubscription(
                instrument=instrument,
                locationCode=location,
                scanCode=scan_code,
            )
            sub.abovePrice = Decimal(str(above_price))
            sub.belowPrice = Decimal(str(below_price))
            sub.aboveVolume = above_volume
            sub.numberOfRows = max_results
            results = self.ib.reqScannerData(sub)
            symbols: list[str] = []
            for item in results:
                cd = getattr(item, "contractDetails", None)
                if cd and hasattr(cd, "contract") and cd.contract.symbol:
                    symbols.append(cd.contract.symbol)
            logger.info("IB Scanner [%s]: %d results", scan_code, len(symbols))
            return symbols[:max_results]
        except Exception:
            logger.warning("IB Scanner query failed [%s]", scan_code, exc_info=True)
            return []

    def get_account_summary(self) -> AccountInfo | None:
        """
        Obtiene resumen de cuenta

        Returns:
            AccountInfo con información de cuenta
        """
        if not self.is_connected():
            logger.error("Not connected to IB")
            return None

        try:
            # Solicitar resumen de cuenta
            account_values = self.ib.accountSummary(self.account_id or "")
            # Parsear valores (skip non-numeric values like 'INDIVIDUAL')
            values = {}
            for av in account_values:
                try:
                    values[av.tag] = float(av.value) if av.value else 0.0
                except (ValueError, TypeError):
                    # Skip non-numeric values like AccountType='INDIVIDUAL'
                    pass

            # Crear AccountInfo
            account_info = AccountInfo(
                account_id=self.account_id or "",
                net_liquidation=values.get("NetLiquidation", 0.0),
                total_cash=values.get("TotalCashValue", 0.0),
                buying_power=values.get("BuyingPower", 0.0),
                gross_position_value=values.get("GrossPositionValue", 0.0),
                maintenance_margin=values.get("MaintMarginReq", 0.0),
                available_funds=values.get("AvailableFunds", 0.0),
                excess_liquidity=values.get("ExcessLiquidity", 0.0),
            )

            return account_info

        except Exception as e:
            logger.error(f"Error getting account summary: {e}")
            return None

    def get_positions(self) -> list[dict[str, Any]]:
        """
        Obtiene todas las posiciones abiertas

        Returns:
            Lista de posiciones
        """
        if not self.is_connected():
            logger.error("Not connected to IB")
            return []

        try:
            positions = self.ib.positions(self.account_id or "")
            result = []
            for pos in positions:
                pos_data: dict[str, Any] = {
                    "contract": pos.contract,
                    "symbol": pos.contract.symbol,
                    "currency": getattr(pos.contract, "currency", ""),
                    "position": pos.position,
                    "avg_cost": pos.avgCost,
                    "market_price": getattr(pos, "marketPrice", None),
                    "market_value": getattr(pos, "marketValue", None),
                    "unrealized_pnl": getattr(pos, "unrealizedPNL", None),
                    "realized_pnl": getattr(pos, "realizedPNL", None),
                }
                result.append(pos_data)

            return result

        except Exception as e:
            logger.error(f"Error getting positions: {e}")
            return []

    def create_contract(
        self,
        symbol: str,
        security_type: str = "STK",
        exchange: str = "SMART",
        currency: str = "USD",
        last_trade_date: str = "",
        trading_class: str = "",
    ) -> Any:
        """
        Create a contract for trading.

        Args:
            symbol: Instrument symbol (e.g., 'FDAX', 'AAPL', 'MET')
            security_type: Type (STK, FUT, OPT, CRYPTO, etc.)
            exchange: Exchange (SMART, DTB, CME, etc.)
            currency: Currency (USD, EUR, etc.)
            last_trade_date: Contract month for futures ("YYYYMM")

        Returns:
            Contract object, or None if qualification fails
        """
        contract: Any
        if security_type == "STK":
            # International stocks: use SMART routing + primaryExchange
            # Setting exchange directly (e.g. 'TSEJ') fails on paper accounts
            # that lack direct exchange routing permissions (Error 200).
            if exchange != "SMART":
                contract = Stock(symbol, "SMART", currency, primaryExchange=exchange)
            else:
                contract = Stock(symbol, exchange, currency)
        elif security_type == "FUT":
            contract = Future(
                symbol,
                exchange=exchange,
                currency=currency,
                lastTradeDateOrContractMonth=last_trade_date,
            )
            if trading_class:
                contract.tradingClass = trading_class
        elif security_type == "CRYPTO":
            # Crypto contracts require specific exchange (PAXOS or ZEROHASH)
            contract = Crypto(symbol, exchange, currency)
        elif security_type == "CFD":
            # CFD index contracts (IBUS500, IBDE40, etc.)
            from ib_async import CFD as IB_CFD

            contract = IB_CFD(symbol, exchange, currency)
        elif security_type == "CASH":
            # Forex pairs (EUR/CHF, GBP/USD, etc.)
            # Forex() first positional arg is `pair` (6-char like "EURCHF"),
            # NOT `symbol`. Build pair string from base+quote (Bug #109).
            from ib_async import Forex

            pair = f"{symbol}{currency}"  # e.g. "EUR" + "USD" -> "EURUSD"
            contract = Forex(pair=pair, exchange=exchange)
        else:
            # Contrato genérico
            contract = Contract()
            contract.symbol = symbol
            contract.secType = security_type
            contract.exchange = exchange
            contract.currency = currency

        # Cualificar contrato — verify IB recognizes it
        if self.is_connected():
            # Bug #113: Temporarily set RequestTimeout so qualifyContracts()
            # doesn't hang indefinitely when secdefil is disconnected.
            # Restore original timeout after the call (default=0 means infinite).
            saved_timeout = self.ib.RequestTimeout
            self.ib.RequestTimeout = 10
            try:
                qualified = self.ib.qualifyContracts(contract)
            except TimeoutError:
                # Bug #113: RequestTimeout fires when secdefil is down
                logger.warning(
                    "Contract qualification timed out for %s "
                    "(%s/%s/%s) — secdefil may be disconnected",
                    symbol,
                    security_type,
                    exchange,
                    currency,
                )
                return None
            finally:
                self.ib.RequestTimeout = saved_timeout
            if not qualified or not hasattr(qualified[0], "conId") or qualified[0].conId == 0:
                logger.error(
                    f"Contract qualification failed for {symbol} "
                    f"({security_type}/{exchange}/{currency}) — "
                    "not available on IB"
                )
                return None

        return contract

    def get_market_data(
        self,
        symbol: str,
        security_type: str = "STK",
        exchange: str = "SMART",
        currency: str = "USD",
    ) -> dict[str, Any] | None:
        """
        Obtiene datos de mercado en tiempo real

        Returns:
            Dict con bid, ask, last, volume, etc.
        """
        if not self.is_connected():
            logger.error("Not connected to IB")
            return None

        contract = None
        try:
            # Crear contrato
            contract = self.create_contract(symbol, security_type, exchange, currency)

            # Solicitar datos de mercado
            ticker = self.ib.reqMktData(contract, snapshot=False)
            # Esperar un poco para recibir datos
            self.ib.sleep(1)
            # Extraer datos
            market_data = {
                "symbol": symbol,
                "bid": ticker.bid or None,
                "ask": ticker.ask or None,
                "last": ticker.last or None,
                "close": ticker.close or None,
                "volume": ticker.volume or None,
                "high": ticker.high or None,
                "low": ticker.low or None,
                "timestamp": datetime.now(tz=UTC),
            }

            return market_data

        except Exception as e:
            logger.error(f"Error getting market data: {e}")
            return None
        finally:
            if contract is not None:
                try:
                    self.ib.cancelMktData(contract)
                except Exception as e:
                    logger.debug("cancelMktData cleanup failed: %s", e)

    def get_historical_data(
        self,
        symbol: str,
        duration: str = "1 D",
        bar_size: str = "1 min",
        security_type: str = "STK",
        exchange: str = "SMART",
        currency: str = "USD",
        use_rth: bool = True,
        what_to_show: str | None = None,
    ) -> list[dict[str, Any]] | None:
        """
        Obtiene datos históricos

        Args:
            symbol: Símbolo
            duration: Duración ("1 D", "1 W", "1 M", etc.)
            bar_size: Tamaño de barra ("1 min", "5 mins", "1 hour", etc.)
            security_type: Tipo de contrato
            exchange: Exchange
            currency: Moneda
            use_rth: Use Regular Trading Hours only. Set False for crypto/extended hours.
            what_to_show: Data type to show. Auto-detected if None:
                         - CRYPTO: 'AGGTRADES' (required by IB)
                         - Others: 'TRADES'

        Returns:
            Lista de barras OHLCV
        """
        if not self.is_connected():
            logger.error("Not connected to IB")
            return None

        try:
            # Crear contrato
            contract = self.create_contract(symbol, security_type, exchange, currency)

            # Auto-detect whatToShow based on security type
            # IB crypto requires AGGTRADES instead of TRADES (Error 10299)
            if what_to_show is None:
                what_to_show = "AGGTRADES" if security_type == "CRYPTO" else "TRADES"

            # Solicitar datos históricos
            bars = self.ib.reqHistoricalData(
                contract,
                endDateTime="",
                durationStr=duration,
                barSizeSetting=bar_size,
                whatToShow=what_to_show,
                useRTH=use_rth,  # Regular Trading Hours (False for crypto/extended hours)
                formatDate=1,
            )

            # Convertir a lista de dicts
            result = [
                {
                    "time": bar.date,
                    "open": bar.open,
                    "high": bar.high,
                    "low": bar.low,
                    "close": bar.close,
                    "volume": bar.volume,
                    "average": bar.average if hasattr(bar, "average") else None,
                    "barCount": bar.barCount if hasattr(bar, "barCount") else None,
                }
                for bar in bars
            ]

            logger.info(f"Retrieved {len(result)} historical bars for {symbol}")
            return result

        except Exception as e:
            logger.error(f"Error getting historical data: {e}")
            return None

    def check_connection_health(self) -> dict[str, Any]:
        """
        Verifica el estado de la conexión

        Returns:
            Dict con información de salud de la conexión
        """
        health: dict[str, Any] = {
            "connected": self.is_connected(),
            "status": self.status.value,
            "account_id": self.account_id,
            "account_type": self.account_type,
            "host": self.host,
            "port": self.port,
            "client_id": self.client_id,
            "reconnect_attempts": self.reconnect_attempts,
        }

        if self.is_connected():
            # Obtener info adicional
            try:
                account_info = self.get_account_summary()
                if account_info:
                    health["net_liquidation"] = account_info.net_liquidation
                    health["buying_power"] = account_info.buying_power
            except (AttributeError, KeyError):
                pass

        return health

    # ===========================================================================
    # EVENT HANDLERS
    # ===========================================================================

    def _on_connected(self) -> None:
        """Handler cuando se conecta"""
        logger.info("✅ IB Connected event")
        # Clear the disconnect timestamp — outage is over.
        self._disconnect_started_at = None
        if self.on_connected_callback:
            self.on_connected_callback()

    def _on_disconnected(self) -> None:
        """Handler cuando se desconecta"""
        logger.warning("IB Disconnected event")
        self.status = ConnectionStatus.DISCONNECTED

        # Stamp the start of the outage on the FIRST disconnect event only.
        # Repeated disconnect events during a single outage must not reset the
        # clock, otherwise rapid flapping would hide a long stuck-dialog state.
        if self._disconnect_started_at is None:
            self._disconnect_started_at = time.time()

        if self.on_disconnected_callback:
            self.on_disconnected_callback()

        # Auto-reconectar si está habilitado (but not during initial connect or reconnect)
        # Use deferred flag — this callback runs inside ib_async's event loop.
        if self.auto_reconnect and not self._reconnecting and not self._initial_connecting:
            self._needs_reconnect = True
            logger.info(
                "Auto-reconnect: deferred flag set (will reconnect on next ensure_connected())"
            )

    @property
    def disconnect_duration_s(self) -> float | None:
        """Seconds elapsed since IB disconnected, or ``None`` if connected.

        Used by the supervisor flow in ``paper_trader_v4`` to decide when to
        escalate from passive reconnect attempts (handled by ``ensure_connected``)
        to an active IBC CommandServer ``RESTART`` (>5 min usually means TWS
        is stuck on the "Unrecognized Username or Password" auth dialog and
        cannot recover on its own).
        """
        if self._disconnect_started_at is None:
            return None
        return time.time() - self._disconnect_started_at

    def _on_error(self, reqId: int, errorCode: int, errorString: str, contract: Any) -> None:
        """Handler de errores.

        IB sends many informational "error" codes that are really just farm
        status updates (e.g., 2108 = "inactive:ushmds"). These are logged at
        INFO level and do NOT trigger reconnection or error callbacks.
        """
        # Informational farm status messages (not real errors)
        # 1102: Connectivity between IB and TWS has been restored (NOT critical)
        # 2103: Market data farm connection is broken
        # 2104: Market data farm connection is OK
        # 2105: HMDS data farm connection is broken
        # 2106: HMDS data farm connection is OK
        # 2107: HMDS data farm connection is inactive
        # 2108: Market data farm connection is inactive (e.g., ushmds)
        # 2119: Market data farm is connecting
        # 2158: Sec-def data farm connection is OK
        info_codes = {1102, 2103, 2104, 2105, 2106, 2107, 2108, 2119, 2158}
        if errorCode in info_codes:
            logger.info(f"IB Farm Status {errorCode}: {errorString}")
            # Track farm health for main loop awareness
            if errorCode in (2104, 2106, 2158):
                self.market_data_farm_ok = True
                # Bug #113: secdefil recovered — signal main loop to re-qualify
                if errorCode == 2158:
                    self.secdefil_recovered = True
            elif errorCode in (2103, 2105, 2107, 2108):
                self.market_data_farm_ok = False
            # 1102: Connectivity restored, data MAINTAINED. IBKR is telling us
            # the connection is fine — clear all recovery state so the next
            # cycle does not (a) re-trigger a forced reconnect or (b) report
            # a phantom disconnect because the Bug #66 cooldown is still
            # blocking ensure_connected. Real-world incident: 2026-05-03
            # 06:21-06:29 UTC, three false "IB DISCONNECTED" Telegrams sent
            # while the connection was already healthy.
            if errorCode == 1102:
                self._data_lost_on_reconnect = False
                self._last_error_1100_time = 0.0
                self._needs_reconnect = False
            return

        # Error 326: client ID already in use — set flag for connect() loop
        if errorCode == 326:
            self._error_326_seen = True
            logger.warning(f"IB Error 326: Client ID already in use (reqId={reqId})")
            return  # Not a real error, handled by connect() fallback

        logger.error(f"IB Error {errorCode}: {errorString} (reqId={reqId})")

        # Errores críticos que requieren reconexión.
        # Set deferred flag instead of calling reconnect() directly — this
        # callback runs inside ib_async's event loop, and blocking
        # reconnect() → connect() → ib.connect() uses run_until_complete()
        # which raises "This event loop is already running" (v3.59.2 fix).
        # ensure_connected() checks _needs_reconnect on the next scan cycle.
        critical_errors = [504, 1100, 1101]
        if errorCode in critical_errors and self.auto_reconnect and not self._reconnecting:
            self._needs_reconnect = True
            # 1101 = data lost (must re-verify orders), 1100/504 = assume data lost
            self._data_lost_on_reconnect = errorCode in (1101, 504)
            # Bug #66: Track last 1100 time for cooldown enforcement.
            # Rate-limit the diagnostic probe to once per 30 s so a
            # 1100 burst (seen 7x in 31 min on 2026-05-18 06:25-06:56)
            # doesn't generate 7 redundant process scans.
            probe_diagnostic = ""
            if errorCode == 1100:
                now = time.time()
                if now - self._last_error_1100_time > 30.0:
                    try:
                        from src.utils.system_probe import (
                            categorize_failure,
                            probe_summary,
                        )

                        probe_diagnostic = (
                            f" probe=[category={categorize_failure(self.host, self.port)} "
                            f"{probe_summary(self.host, self.port)}]"
                        )
                    except Exception:
                        # Probe must never break the error path.
                        logger.debug("Error 1100 probe failed", exc_info=True)
                self._last_error_1100_time = now
            logger.error(
                "Critical error %d detected — deferred reconnect "
                "flag set (data_lost=%s, will reconnect on next ensure_connected())%s",
                errorCode,
                self._data_lost_on_reconnect,
                probe_diagnostic,
            )

        if self.on_error_callback:
            self.on_error_callback(reqId, errorCode, errorString)

    # ===========================================================================
    # CONTEXT MANAGER
    # ===========================================================================

    def __enter__(self) -> IBKRConnector:
        """Soporte para 'with' statement"""
        self.connect()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """Cleanup cuando sale del 'with' statement"""
        self.disconnect()

    def __repr__(self) -> str:
        status_emoji = "\u2705" if self.is_connected() else "\u274c"
        return f"IBKRConnector({status_emoji} {self.host}:{self.port}, {self.account_type})"


# ==============================================================================
# EJEMPLO DE USO
# ==============================================================================

if __name__ == "__main__":
    # Configurar logging
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-8s | %(message)s")

    print("=" * 70)
    print("IBKR CONNECTOR - Test")
    print("=" * 70)

    if not IB_ASYNC_AVAILABLE:
        print("\n❌ ib-async not installed")
        print("   Install with: pip install ib-async")
        print("\nAlso ensure TWS or IB Gateway is running and API is enabled.")
        sys.exit(1)

    # Crear connector para paper trading
    connector = IBKRConnector(
        host="127.0.0.1",
        port=7497,  # Paper trading TWS
        client_id=1,
        auto_reconnect=True,
    )

    print(f"\n{connector}")

    # Intentar conectar
    print("\n🔌 Attempting to connect...")
    print("   (Make sure TWS/Gateway is running with API enabled)")

    if connector.connect():
        print("\n✅ Connection successful!")

        # Obtener info de cuenta
        print("\n💼 Account Information:")
        account_info = connector.get_account_summary()
        if account_info:
            for key, value in account_info.to_dict().items():
                print(f"   {key}: {value}")

        # Obtener posiciones
        print("\n📊 Current Positions:")
        positions = connector.get_positions()
        if positions:
            for pos in positions:
                print(f"   {pos['symbol']}: {pos['position']} @ ${pos['avg_cost']:.2f}")
        else:
            print("   No open positions")

        # Verificar salud de conexión
        print("\n🏥 Connection Health:")
        health = connector.check_connection_health()
        for key, value in health.items():
            print(f"   {key}: {value}")

        # Desconectar
        connector.disconnect()

    else:
        print("\n❌ Failed to connect")
        print("\nTroubleshooting:")
        print("1. Make sure TWS or IB Gateway is running")
        print("2. Enable API in TWS: File → Global Configuration → API → Settings")
        print("3. Add 127.0.0.1 to Trusted IPs")
        print("4. Check port number (7497 for paper, 7496 for live)")

    print("\n" + "=" * 70)
