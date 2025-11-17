#!/usr/bin/env python3
"""
DATA FEED - Interactive Brokers Real-Time Data Feed
====================================================
Streaming de datos en tiempo real desde IB
"""

from typing import Optional, Dict, List, Callable
from datetime import datetime
import logging
import asyncio

try:
    from ib_async import IB, Contract
    IB_ASYNC_AVAILABLE = True
except ImportError:
    IB_ASYNC_AVAILABLE = False

logger = logging.getLogger(__name__)


class DataFeed:
    """Gestor de streaming de datos en tiempo real"""

    def __init__(self, ib: IB):
        if not IB_ASYNC_AVAILABLE:
            raise ImportError("ib-async required")

        self.ib = ib
        self.active_subscriptions: Dict[str, any] = {}  # symbol -> ticker
        self.data_callbacks: Dict[str, List[Callable]] = {}  # symbol -> [callbacks]

        logger.info("DataFeed initialized")

    def subscribe(self, contract: Contract, callback: Optional[Callable] = None) -> bool:
        """
        Subscribe a datos en tiempo real de un contrato

        Args:
            contract: Contrato a subscribir
            callback: Función a llamar cuando llegan datos nuevos
                     callback(ticker: Ticker)

        Returns:
            True si subscription exitosa
        """
        try:
            symbol = contract.symbol

            # Crear subscription
            ticker = self.ib.reqMktData(contract, snapshot=False)

            # Guardar ticker
            self.active_subscriptions[symbol] = ticker

            # Registrar callback si se proporciona
            if callback:
                if symbol not in self.data_callbacks:
                    self.data_callbacks[symbol] = []
                self.data_callbacks[symbol].append(callback)

                # Attach callback a ticker updates
                ticker.updateEvent += lambda tick: callback(tick)

            logger.info(f"✅ Subscribed to {symbol}")
            return True

        except Exception as e:
            logger.error(f"❌ Error subscribing to {contract.symbol}: {e}")
            return False

    def unsubscribe(self, symbol: str):
        """Cancela subscription a un símbolo"""
        if symbol in self.active_subscriptions:
            ticker = self.active_subscriptions[symbol]
            self.ib.cancelMktData(ticker.contract)
            del self.active_subscriptions[symbol]

            if symbol in self.data_callbacks:
                del self.data_callbacks[symbol]

            logger.info(f"✅ Unsubscribed from {symbol}")

    def get_latest_data(self, symbol: str) -> Optional[Dict]:
        """Obtiene últimos datos de un símbolo"""
        if symbol not in self.active_subscriptions:
            logger.warning(f"Not subscribed to {symbol}")
            return None

        ticker = self.active_subscriptions[symbol]

        return {
            'symbol': symbol,
            'bid': ticker.bid,
            'ask': ticker.ask,
            'last': ticker.last,
            'close': ticker.close,
            'volume': ticker.volume,
            'high': ticker.high,
            'low': ticker.low,
            'timestamp': datetime.now()
        }

    def get_all_subscriptions(self) -> List[str]:
        """Lista de símbolos subscritos"""
        return list(self.active_subscriptions.keys())

    def unsubscribe_all(self):
        """Cancela todas las subscriptions"""
        for symbol in list(self.active_subscriptions.keys()):
            self.unsubscribe(symbol)

        logger.info("✅ All subscriptions cancelled")

    def __repr__(self):
        return f"DataFeed(active_subscriptions={len(self.active_subscriptions)})"
