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
    from ibkr.connector import IBKRConnector

    connector = IBKRConnector(
        host='127.0.0.1',
        port=7497,  # Paper trading
        client_id=1
    )

    if connector.connect():
        account_info = connector.get_account_summary()
        print(f"Net Liquidation: ${account_info['NetLiquidation']}")
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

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
    # Create dummy classes for type hints

    class IB:
        pass

    class Contract:
        pass

    class Stock:
        pass

    class Future:
        pass

    class Crypto:
        pass

    class Order:
        pass

    class MarketOrder:
        pass

    class LimitOrder:
        pass

    class StopOrder:
        pass

    print("WARNING: ib-async not installed. Install with: pip install ib-async")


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

    def to_dict(self) -> dict:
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
            raise ImportError(
                "ib-async is required. Install with: pip install ib-async"
            )

        self.host = host
        self.port = port
        self.client_id = client_id
        self.timeout = timeout
        self.auto_reconnect = auto_reconnect
        self.max_reconnect_attempts = max_reconnect_attempts
        self.readonly = readonly
        self.account_id = account_id

        # IB object
        self.ib: IB | None = None
        self.status = ConnectionStatus.DISCONNECTED
        self.reconnect_attempts = 0
        self._reconnecting = False  # Prevents recursive reconnect loops

        # Callbacks
        self.on_connected_callback: Callable | None = None
        self.on_disconnected_callback: Callable | None = None
        self.on_error_callback: Callable | None = None

        # Farm status tracking (set by IB info codes 2104/2108)
        self.market_data_farm_ok: bool = False

        # Note: self.account_id already set from constructor parameter (line 134)

        logger.info(f"IBKRConnector initialized: {host}:{port} (client_id={client_id})")

        # Determinar tipo de cuenta
        if port in [7497, 4002]:
            self.account_type = "PAPER"
            logger.info("🧪 PAPER TRADING MODE")
        else:
            self.account_type = "LIVE"
            logger.warning("💰 LIVE TRADING MODE - Real money at risk!")

    def connect(
        self,
        max_retries: int | None = None,
        zombie_wait_seconds: int = 30,
    ) -> bool:
        """
        Connect to TWS/IB Gateway with exponential backoff retry.

        Uses a fixed client ID. When the same client ID is already in use
        (zombie from a previous crash), waits for it to expire rather than
        switching to a random ID (which would create ghost clients).

        Args:
            max_retries: Override max attempts (uses self.max_reconnect_attempts if None)
            zombie_wait_seconds: Base wait time when client ID is in use (escalates)

        Returns:
            True if connection successful, False if failed

        Improvement (2026-02-06):
            - Fixed client ID with zombie wait (no more random IDs)
            - Progressive zombie waits: 30s, 60s, 120s
            - Exponential backoff for other errors: 1s, 2s, 4s, 8s, 16s
        """
        from ibkr.exceptions import IBKRConnectionError

        max_attempts = (
            max_retries if max_retries is not None else self.max_reconnect_attempts
        )

        for attempt in range(max_attempts):
            try:
                if attempt > 0:
                    # Exponential backoff: 1s, 2s, 4s, 8s, 16s (max 16s)
                    wait_time = min(2**attempt, 16)
                    logger.info(
                        f"Retry attempt {attempt + 1}/{max_attempts} in {wait_time}s..."
                    )
                    time.sleep(wait_time)

                logger.info(
                    f"Connecting to IB at {self.host}:{self.port} "
                    f"(client_id={self.client_id}, attempt {attempt + 1}/{max_attempts})..."
                )
                self.status = ConnectionStatus.CONNECTING

                # Create IB instance if needed
                if self.ib is None:
                    self.ib = IB()

                    # Event handlers
                    self.ib.connectedEvent += self._on_connected
                    self.ib.disconnectedEvent += self._on_disconnected
                    self.ib.errorEvent += self._on_error

                # Connect with fixed client ID (never random)
                self.ib.connect(
                    host=self.host,
                    port=self.port,
                    clientId=self.client_id,
                    timeout=self.timeout,
                    readonly=self.readonly,
                )

                # Verify connection
                if self.ib.isConnected():
                    self.status = ConnectionStatus.CONNECTED
                    self.reconnect_attempts = 0

                    # Get managed accounts
                    accounts = self.ib.managedAccounts()
                    if accounts:
                        self.account_id = accounts[0]
                        logger.info(
                            f"[OK] Connected to account: {self.account_id} "
                            f"(client_id={self.client_id}, attempt {attempt + 1})"
                        )
                    else:
                        logger.warning("[WARN] No managed accounts found")

                    return True
                else:
                    logger.warning(f"[WARN] Connection failed on attempt {attempt + 1}")
                    if attempt < max_attempts - 1:
                        continue  # Try again
                    else:
                        self.status = ConnectionStatus.ERROR
                        return False

            except Exception as e:
                error_msg = str(e).lower()

                # Detect "client ID already in use" (zombie connection)
                if "clientid" in error_msg or "already in use" in error_msg:
                    # Progressive zombie wait: 30s, 60s, 120s
                    wait = zombie_wait_seconds * (2**attempt)
                    wait = min(wait, 120)  # Cap at 2 minutes
                    logger.warning(
                        f"[ZOMBIE] Client ID {self.client_id} already in use. "
                        f"Waiting {wait}s for zombie to expire "
                        f"(attempt {attempt + 1}/{max_attempts})..."
                    )
                    # Reset IB instance so we get a fresh socket
                    self.ib = None
                    time.sleep(wait)

                    if attempt >= max_attempts - 1:
                        self.status = ConnectionStatus.ERROR
                        raise IBKRConnectionError(
                            f"Client ID {self.client_id} still in use after "
                            f"{max_attempts} attempts. Restart IB Gateway or "
                            f"use a different client_id in config.yaml.",
                            host=self.host,
                            port=self.port,
                            last_error=str(e),
                        ) from e
                    continue

                logger.error(f"[ERR] Connection error (attempt {attempt + 1}): {e}")

                if attempt < max_attempts - 1:
                    continue  # Try again
                else:
                    # Final attempt failed
                    self.status = ConnectionStatus.ERROR
                    raise IBKRConnectionError(
                        f"Failed to connect after {max_attempts} attempts",
                        host=self.host,
                        port=self.port,
                        last_error=str(e),
                    ) from e

        return False

    def disconnect(self):
        """Desconecta de IB"""
        if self.ib and self.ib.isConnected():
            logger.info("Disconnecting from IB...")
            self.ib.disconnect()
            self.status = ConnectionStatus.DISCONNECTED
            logger.info("✅ Disconnected")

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
                logger.debug(
                    f"[OK] Heartbeat check passed (server time: {current_time})"
                )
                return True
            else:
                logger.warning("[WARN] Heartbeat failed - no response")
                return False

        except Exception as e:
            logger.warning(f"[WARN] Heartbeat error: {e}")
            return False

    def ensure_connected(self) -> bool:
        """
        Ensure connection is alive, reconnect if needed.

        Improvement (2026-01-20):
            - Auto-reconnect on stale connections
            - Prevents manual intervention
            - Critical for unattended trading

        Returns:
            True if connected (or reconnected successfully)
        """
        from ibkr.exceptions import IBKRConnectionError

        # First check if connection is alive
        if self.is_connection_alive():
            return True

        logger.warning("[WARN] Connection not alive, attempting reconnect...")

        # Disconnect cleanly first
        try:
            if self.ib:
                self.ib.disconnect()
        except Exception:
            pass  # Ignore disconnect errors during reconnect

        # Reset state
        self.ib = None
        self.status = ConnectionStatus.DISCONNECTED

        # Try to reconnect
        try:
            return self.connect()
        except IBKRConnectionError as e:
            logger.error(f"[ERR] Reconnection failed: {e}")
            return False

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
            logger.error(
                f"Max reconnection attempts ({self.max_reconnect_attempts}) reached"
            )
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
            account_values = self.ib.accountSummary(self.account_id)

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
                account_id=self.account_id,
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

    def get_positions(self) -> list[dict]:
        """
        Obtiene todas las posiciones abiertas

        Returns:
            Lista de posiciones
        """
        if not self.is_connected():
            logger.error("Not connected to IB")
            return []

        try:
            positions = self.ib.positions(self.account_id)

            result = []
            for pos in positions:
                result.append(
                    {
                        "contract": pos.contract,
                        "symbol": pos.contract.symbol,
                        "position": pos.position,
                        "avg_cost": pos.avgCost,
                        "market_price": pos.marketPrice
                        if hasattr(pos, "marketPrice")
                        else None,
                        "market_value": pos.marketValue
                        if hasattr(pos, "marketValue")
                        else None,
                        "unrealized_pnl": pos.unrealizedPNL
                        if hasattr(pos, "unrealizedPNL")
                        else None,
                        "realized_pnl": pos.realizedPNL
                        if hasattr(pos, "realizedPNL")
                        else None,
                    }
                )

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
    ) -> Contract:
        """
        Crea un contrato para operar

        Args:
            symbol: Símbolo del instrumento (e.g., 'FDAX', 'AAPL')
            security_type: Tipo (STK, FUT, OPT, etc.)
            exchange: Exchange (SMART, DTB, EUREX, etc.)
            currency: Moneda (USD, EUR, etc.)

        Returns:
            Contract object
        """
        if security_type == "STK":
            contract = Stock(symbol, exchange, currency)
        elif security_type == "FUT":
            contract = Future(symbol, exchange=exchange, currency=currency)
        elif security_type == "CRYPTO":
            # Crypto contracts require specific exchange (PAXOS or ZEROHASH)
            from ib_async import Crypto

            contract = Crypto(symbol, exchange, currency)
        else:
            # Contrato genérico
            contract = Contract()
            contract.symbol = symbol
            contract.secType = security_type
            contract.exchange = exchange
            contract.currency = currency

        # Cualificar contrato
        if self.is_connected():
            self.ib.qualifyContracts(contract)

        return contract

    def get_market_data(
        self,
        symbol: str,
        security_type: str = "STK",
        exchange: str = "SMART",
        currency: str = "USD",
    ) -> dict | None:
        """
        Obtiene datos de mercado en tiempo real

        Returns:
            Dict con bid, ask, last, volume, etc.
        """
        if not self.is_connected():
            logger.error("Not connected to IB")
            return None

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
                "bid": ticker.bid if ticker.bid else None,
                "ask": ticker.ask if ticker.ask else None,
                "last": ticker.last if ticker.last else None,
                "close": ticker.close if ticker.close else None,
                "volume": ticker.volume if ticker.volume else None,
                "high": ticker.high if ticker.high else None,
                "low": ticker.low if ticker.low else None,
                "timestamp": datetime.now(),
            }

            return market_data

        except Exception as e:
            logger.error(f"Error getting market data: {e}")
            return None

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
    ) -> list[dict] | None:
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
            result = []
            for bar in bars:
                result.append(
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
                )

            logger.info(f"Retrieved {len(result)} historical bars for {symbol}")
            return result

        except Exception as e:
            logger.error(f"Error getting historical data: {e}")
            return None

    def check_connection_health(self) -> dict:
        """
        Verifica el estado de la conexión

        Returns:
            Dict con información de salud de la conexión
        """
        health = {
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

    def _on_connected(self):
        """Handler cuando se conecta"""
        logger.info("✅ IB Connected event")
        if self.on_connected_callback:
            self.on_connected_callback()

    def _on_disconnected(self):
        """Handler cuando se desconecta"""
        logger.warning("IB Disconnected event")
        self.status = ConnectionStatus.DISCONNECTED

        if self.on_disconnected_callback:
            self.on_disconnected_callback()

        # Auto-reconectar si está habilitado (but not if we're already reconnecting)
        if self.auto_reconnect and not self._reconnecting:
            logger.info("Auto-reconnect enabled, attempting to reconnect...")
            self.reconnect()

    def _on_error(self, reqId, errorCode, errorString, contract):
        """Handler de errores.

        IB sends many informational "error" codes that are really just farm
        status updates (e.g., 2108 = "inactive:ushmds"). These are logged at
        INFO level and do NOT trigger reconnection or error callbacks.
        """
        # Informational farm status messages (not real errors)
        # 2104: Market data farm connection is OK
        # 2106: HMDS data farm connection is OK
        # 2107: HMDS data farm connection is inactive
        # 2108: Market data farm connection is inactive (e.g., ushmds)
        # 2119: Market data farm is connecting
        # 2158: Sec-def data farm connection is OK
        info_codes = {2104, 2106, 2107, 2108, 2119, 2158}
        if errorCode in info_codes:
            logger.info(f"IB Farm Status {errorCode}: {errorString}")
            # Track farm health for main loop awareness
            if errorCode in (2104, 2106, 2158):
                self.market_data_farm_ok = True
            elif errorCode in (2107, 2108):
                self.market_data_farm_ok = False
            return

        logger.error(f"IB Error {errorCode}: {errorString} (reqId={reqId})")

        # Errores críticos que requieren reconexión
        critical_errors = [504, 1100, 1101, 1102]
        if errorCode in critical_errors:
            logger.error("Critical error detected, attempting reconnection...")
            if self.auto_reconnect and not self._reconnecting:
                self.reconnect()

        if self.on_error_callback:
            self.on_error_callback(reqId, errorCode, errorString)

    # ===========================================================================
    # CONTEXT MANAGER
    # ===========================================================================

    def __enter__(self):
        """Soporte para 'with' statement"""
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Cleanup cuando sale del 'with' statement"""
        self.disconnect()

    def __repr__(self):
        status_emoji = "✅" if self.is_connected() else "❌"
        return f"IBKRConnector({status_emoji} {self.host}:{self.port}, {self.account_type})"


# ==============================================================================
# EJEMPLO DE USO
# ==============================================================================

if __name__ == "__main__":
    # Configurar logging
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s | %(levelname)-8s | %(message)s"
    )

    print("=" * 70)
    print("IBKR CONNECTOR - Test")
    print("=" * 70)

    if not IB_ASYNC_AVAILABLE:
        print("\n❌ ib-async not installed")
        print("   Install with: pip install ib-async")
        print("\nAlso ensure TWS or IB Gateway is running and API is enabled.")
        exit(1)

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
