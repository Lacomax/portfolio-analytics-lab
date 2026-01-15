"""
Alpaca Markets connector for trading and market data.

Provides connection to Alpaca's Trading API with support for:
- Paper and live trading
- Historical data fetching (IEX or SIP feed)
- Account information
- Market hours/status
"""

import logging
import os
from datetime import datetime, timedelta
from typing import Dict, Optional

import pandas as pd

logger = logging.getLogger(__name__)

# Try to import alpaca-py SDK
try:
    from alpaca.trading.client import TradingClient
    from alpaca.data.historical import StockHistoricalDataClient
    from alpaca.data.requests import StockBarsRequest, StockLatestQuoteRequest
    from alpaca.data.timeframe import TimeFrame, TimeFrameUnit
    ALPACA_AVAILABLE = True
except ImportError:
    logger.warning("alpaca-py not installed. Run: pip install alpaca-py")
    ALPACA_AVAILABLE = False
    TradingClient = None
    StockHistoricalDataClient = None


class AlpacaConnector:
    """
    Alpaca Markets connector for trading and market data.

    Features:
    - $0 commissions for US stocks
    - Paper trading support
    - REST API (more stable than IBKR WebSocket)
    - Real-time (SIP) or 15-min delayed (IEX) data

    Usage:
        connector = AlpacaConnector(paper=True)
        if connector.is_connected():
            df = connector.get_bars("AAPL", "1d", 30)
            account = connector.get_account()
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        paper: bool = True,
        data_feed: str = "iex"
    ):
        """
        Initialize Alpaca connector.

        Args:
            api_key: Alpaca API key (or from ALPACA_API_KEY env var)
            secret_key: Alpaca secret key (or from ALPACA_SECRET_KEY env var)
            paper: True for paper trading, False for live
            data_feed: 'iex' (free, 15-min delay) or 'sip' (paid, real-time)
        """
        self.paper = paper
        self.data_feed = data_feed
        self._connected = False

        # Get credentials from environment if not provided
        self.api_key = api_key or os.environ.get("ALPACA_API_KEY", "")
        self.secret_key = secret_key or os.environ.get("ALPACA_SECRET_KEY", "")

        # Initialize clients
        self.trading_client: Optional[TradingClient] = None
        self.data_client: Optional[StockHistoricalDataClient] = None

        if not ALPACA_AVAILABLE:
            logger.error("Alpaca SDK not available. Install with: pip install alpaca-py")
            return

        if not self.api_key or not self.secret_key:
            logger.warning("Alpaca credentials not configured. Set ALPACA_API_KEY and ALPACA_SECRET_KEY")
            return

        self._connect()

    def _connect(self) -> bool:
        """Establish connection to Alpaca API."""
        if not ALPACA_AVAILABLE:
            return False

        try:
            # Trading client (for orders, positions, account)
            self.trading_client = TradingClient(
                api_key=self.api_key,
                secret_key=self.secret_key,
                paper=self.paper
            )

            # Data client (for historical bars, quotes)
            self.data_client = StockHistoricalDataClient(
                api_key=self.api_key,
                secret_key=self.secret_key
            )

            # Verify connection by getting account
            account = self.trading_client.get_account()
            self._connected = True

            mode = "PAPER" if self.paper else "LIVE"
            logger.info(f"Alpaca connected ({mode}): ${float(account.equity):,.2f} equity")
            return True

        except Exception as e:
            logger.error(f"Failed to connect to Alpaca: {e}")
            self._connected = False
            return False

    def is_connected(self) -> bool:
        """Check if connected to Alpaca API."""
        return self._connected and self.trading_client is not None

    def get_account(self) -> Dict:
        """
        Get account information.

        Returns:
            dict with equity, buying_power, cash, portfolio_value
        """
        if not self.is_connected():
            raise ConnectionError("Not connected to Alpaca")

        account = self.trading_client.get_account()
        return {
            'equity': float(account.equity),
            'buying_power': float(account.buying_power),
            'cash': float(account.cash),
            'portfolio_value': float(account.portfolio_value),
            'day_trade_count': account.daytrade_count,
            'pattern_day_trader': account.pattern_day_trader,
            'trading_blocked': account.trading_blocked,
            'account_blocked': account.account_blocked,
        }

    def get_bars(
        self,
        symbol: str,
        timeframe: str,
        limit: int = 100,
        end: Optional[datetime] = None
    ) -> pd.DataFrame:
        """
        Get historical OHLCV bars.

        Args:
            symbol: Stock symbol (e.g., 'AAPL')
            timeframe: '1m', '5m', '15m', '1h', '1d'
            limit: Number of bars to fetch
            end: End datetime (default: now)

        Returns:
            DataFrame with open, high, low, close, volume columns
        """
        if not self.is_connected():
            raise ConnectionError("Not connected to Alpaca")

        # Map timeframe string to Alpaca TimeFrame
        tf_map = {
            '1m': TimeFrame(1, TimeFrameUnit.Minute),
            '5m': TimeFrame(5, TimeFrameUnit.Minute),
            '15m': TimeFrame(15, TimeFrameUnit.Minute),
            '30m': TimeFrame(30, TimeFrameUnit.Minute),
            '1h': TimeFrame(1, TimeFrameUnit.Hour),
            '4h': TimeFrame(4, TimeFrameUnit.Hour),
            '1d': TimeFrame(1, TimeFrameUnit.Day),
        }

        alpaca_tf = tf_map.get(timeframe.lower())
        if alpaca_tf is None:
            raise ValueError(f"Unsupported timeframe: {timeframe}. Use: {list(tf_map.keys())}")

        # Calculate start time based on limit
        if end is None:
            end = datetime.now()

        # Estimate start time (add buffer for weekends/holidays)
        if 'd' in timeframe:
            start = end - timedelta(days=limit * 2)  # 2x buffer for holidays
        elif 'h' in timeframe:
            hours = int(timeframe.replace('h', '')) * limit
            start = end - timedelta(hours=hours * 2)
        else:
            minutes = int(timeframe.replace('m', '')) * limit
            start = end - timedelta(minutes=minutes * 2)

        try:
            request = StockBarsRequest(
                symbol_or_symbols=symbol,
                timeframe=alpaca_tf,
                start=start,
                end=end,
                limit=limit,
                feed=self.data_feed
            )

            bars = self.data_client.get_stock_bars(request)

            # Convert to DataFrame
            if symbol in bars.data:
                df = bars.df
                # Reset index to get timestamp as column
                if isinstance(df.index, pd.MultiIndex):
                    df = df.reset_index(level='symbol', drop=True)

                # Standardize column names to lowercase
                df.columns = [c.lower() for c in df.columns]

                # Ensure index is datetime
                df.index = pd.to_datetime(df.index)

                return df.tail(limit)
            else:
                logger.warning(f"No data returned for {symbol}")
                return pd.DataFrame()

        except Exception as e:
            logger.error(f"Error fetching bars for {symbol}: {e}")
            raise

    def get_latest_quote(self, symbol: str) -> Dict:
        """
        Get latest quote (bid/ask).

        Args:
            symbol: Stock symbol

        Returns:
            dict with bid, ask, bid_size, ask_size, timestamp
        """
        if not self.is_connected():
            raise ConnectionError("Not connected to Alpaca")

        try:
            request = StockLatestQuoteRequest(symbol_or_symbols=symbol)
            quotes = self.data_client.get_stock_latest_quote(request)

            if symbol in quotes:
                q = quotes[symbol]
                return {
                    'bid': float(q.bid_price),
                    'ask': float(q.ask_price),
                    'bid_size': int(q.bid_size),
                    'ask_size': int(q.ask_size),
                    'timestamp': q.timestamp,
                }
            return {}

        except Exception as e:
            logger.error(f"Error fetching quote for {symbol}: {e}")
            return {}

    def is_market_open(self) -> bool:
        """Check if US market is currently open."""
        if not self.is_connected():
            return False

        try:
            clock = self.trading_client.get_clock()
            return clock.is_open
        except Exception as e:
            logger.error(f"Error checking market hours: {e}")
            return False

    def get_market_hours(self) -> Dict:
        """
        Get market hours for today.

        Returns:
            dict with is_open, next_open, next_close
        """
        if not self.is_connected():
            return {}

        try:
            clock = self.trading_client.get_clock()
            return {
                'is_open': clock.is_open,
                'next_open': clock.next_open,
                'next_close': clock.next_close,
            }
        except Exception as e:
            logger.error(f"Error getting market hours: {e}")
            return {}

    def disconnect(self):
        """Disconnect from Alpaca API."""
        self._connected = False
        self.trading_client = None
        self.data_client = None
        logger.info("Alpaca disconnected")


# Singleton instance
_alpaca_connector: Optional[AlpacaConnector] = None


def get_alpaca_connector(
    paper: bool = True,
    data_feed: str = "iex",
    force_new: bool = False
) -> AlpacaConnector:
    """
    Get singleton Alpaca connector instance.

    Args:
        paper: True for paper trading
        data_feed: 'iex' or 'sip'
        force_new: Force create new instance

    Returns:
        AlpacaConnector instance
    """
    global _alpaca_connector

    if _alpaca_connector is None or force_new:
        _alpaca_connector = AlpacaConnector(paper=paper, data_feed=data_feed)

    return _alpaca_connector
