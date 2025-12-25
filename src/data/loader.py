"""
Data Loader Module

Comprehensive data loading from multiple sources:
- CSV/Parquet files
- Yahoo Finance
- Alpha Vantage
- Database (SQLite)
- In-memory cache

Provides standardized OHLCV DataFrames for all modules.
"""

import numpy as np
import pandas as pd
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Union, Callable, Any
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
import json
import sqlite3
import hashlib
import pickle
import os


class DataSource(Enum):
    """Supported data sources."""
    CSV = "csv"
    PARQUET = "parquet"
    YAHOO = "yahoo"
    ALPHA_VANTAGE = "alpha_vantage"
    DATABASE = "database"
    MEMORY = "memory"
    SYNTHETIC = "synthetic"


class Interval(Enum):
    """Data interval/timeframe."""
    MINUTE_1 = "1m"
    MINUTE_5 = "5m"
    MINUTE_15 = "15m"
    MINUTE_30 = "30m"
    HOUR_1 = "1h"
    HOUR_4 = "4h"
    DAILY = "1d"
    WEEKLY = "1w"
    MONTHLY = "1mo"


@dataclass
class DataConfig:
    """Configuration for data loading."""
    source: DataSource = DataSource.CSV
    interval: Interval = Interval.DAILY
    cache_enabled: bool = True
    cache_dir: str = ".cache/data"
    cache_ttl_hours: int = 24
    fill_missing: bool = True
    fill_method: str = "ffill"  # ffill, bfill, interpolate
    validate_data: bool = True
    adjust_splits: bool = True
    adjust_dividends: bool = True


@dataclass
class DataInfo:
    """Information about loaded data."""
    symbol: str
    source: DataSource
    interval: Interval
    start_date: datetime
    end_date: datetime
    n_rows: int
    n_missing: int
    columns: List[str]
    loaded_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "symbol": self.symbol,
            "source": self.source.value,
            "interval": self.interval.value,
            "start_date": self.start_date.isoformat(),
            "end_date": self.end_date.isoformat(),
            "n_rows": self.n_rows,
            "n_missing": self.n_missing,
            "columns": self.columns,
            "loaded_at": self.loaded_at.isoformat(),
        }


class DataCache:
    """In-memory and disk cache for market data."""

    def __init__(self, cache_dir: str = ".cache/data", ttl_hours: int = 24):
        self.cache_dir = Path(cache_dir)
        self.ttl_hours = ttl_hours
        self._memory_cache: Dict[str, Dict] = {}

        # Create cache directory
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _get_cache_key(self, symbol: str, interval: str, start: str, end: str) -> str:
        """Generate cache key."""
        key_str = f"{symbol}_{interval}_{start}_{end}"
        return hashlib.md5(key_str.encode()).hexdigest()

    def get(
        self,
        symbol: str,
        interval: str,
        start_date: datetime,
        end_date: datetime
    ) -> Optional[pd.DataFrame]:
        """Get data from cache."""
        key = self._get_cache_key(
            symbol, interval,
            start_date.strftime("%Y%m%d"),
            end_date.strftime("%Y%m%d")
        )

        # Check memory cache first
        if key in self._memory_cache:
            entry = self._memory_cache[key]
            if datetime.now() - entry["timestamp"] < timedelta(hours=self.ttl_hours):
                return entry["data"].copy()

        # Check disk cache
        cache_file = self.cache_dir / f"{key}.pkl"
        if cache_file.exists():
            try:
                with open(cache_file, "rb") as f:
                    entry = pickle.load(f)
                if datetime.now() - entry["timestamp"] < timedelta(hours=self.ttl_hours):
                    # Update memory cache
                    self._memory_cache[key] = entry
                    return entry["data"].copy()
            except Exception:
                pass

        return None

    def set(
        self,
        symbol: str,
        interval: str,
        start_date: datetime,
        end_date: datetime,
        data: pd.DataFrame
    ):
        """Store data in cache."""
        key = self._get_cache_key(
            symbol, interval,
            start_date.strftime("%Y%m%d"),
            end_date.strftime("%Y%m%d")
        )

        entry = {
            "data": data.copy(),
            "timestamp": datetime.now(),
        }

        # Store in memory
        self._memory_cache[key] = entry

        # Store on disk
        cache_file = self.cache_dir / f"{key}.pkl"
        try:
            with open(cache_file, "wb") as f:
                pickle.dump(entry, f)
        except Exception:
            pass

    def clear(self, symbol: Optional[str] = None):
        """Clear cache."""
        if symbol:
            # Clear specific symbol
            keys_to_remove = [
                k for k in self._memory_cache
                if symbol in str(self._memory_cache[k].get("data", {}).get("symbol", ""))
            ]
            for k in keys_to_remove:
                del self._memory_cache[k]
        else:
            # Clear all
            self._memory_cache.clear()

            # Clear disk cache
            for f in self.cache_dir.glob("*.pkl"):
                try:
                    f.unlink()
                except Exception:
                    pass


class DataLoader:
    """
    Comprehensive data loader for market data.

    Loads data from multiple sources and provides standardized
    OHLCV DataFrames for all trading modules.
    """

    # Standard column names
    STANDARD_COLUMNS = ['open', 'high', 'low', 'close', 'volume']

    def __init__(self, config: DataConfig = None):
        """
        Initialize data loader.

        Args:
            config: Data loading configuration
        """
        self.config = config or DataConfig()
        self.cache = DataCache(
            cache_dir=self.config.cache_dir,
            ttl_hours=self.config.cache_ttl_hours
        ) if self.config.cache_enabled else None

        # Database connection pool
        self._db_connections: Dict[str, sqlite3.Connection] = {}

        # Custom data sources
        self._custom_loaders: Dict[str, Callable] = {}

    def load(
        self,
        symbol: str,
        start_date: Optional[Union[str, datetime]] = None,
        end_date: Optional[Union[str, datetime]] = None,
        source: Optional[DataSource] = None,
        interval: Optional[Interval] = None,
        **kwargs
    ) -> pd.DataFrame:
        """
        Load market data for a symbol.

        Args:
            symbol: Ticker symbol
            start_date: Start date (default: 1 year ago)
            end_date: End date (default: today)
            source: Data source (default: from config)
            interval: Data interval (default: from config)
            **kwargs: Additional source-specific parameters

        Returns:
            DataFrame with OHLCV data
        """
        # Parse dates
        if start_date is None:
            start_date = datetime.now() - timedelta(days=365)
        elif isinstance(start_date, str):
            start_date = pd.to_datetime(start_date)

        if end_date is None:
            end_date = datetime.now()
        elif isinstance(end_date, str):
            end_date = pd.to_datetime(end_date)

        source = source or self.config.source
        interval = interval or self.config.interval

        # Check cache
        if self.cache:
            cached = self.cache.get(symbol, interval.value, start_date, end_date)
            if cached is not None:
                return cached

        # Load from source
        if source == DataSource.CSV:
            df = self._load_csv(symbol, start_date, end_date, **kwargs)
        elif source == DataSource.PARQUET:
            df = self._load_parquet(symbol, start_date, end_date, **kwargs)
        elif source == DataSource.YAHOO:
            df = self._load_yahoo(symbol, start_date, end_date, interval, **kwargs)
        elif source == DataSource.ALPHA_VANTAGE:
            df = self._load_alpha_vantage(symbol, start_date, end_date, interval, **kwargs)
        elif source == DataSource.DATABASE:
            df = self._load_database(symbol, start_date, end_date, interval, **kwargs)
        elif source == DataSource.MEMORY:
            df = self._load_memory(symbol, **kwargs)
        elif source == DataSource.SYNTHETIC:
            df = self._generate_synthetic(symbol, start_date, end_date, interval, **kwargs)
        else:
            raise ValueError(f"Unsupported data source: {source}")

        # Standardize columns
        df = self._standardize_columns(df)

        # Filter date range
        if isinstance(df.index, pd.DatetimeIndex):
            df = df[(df.index >= start_date) & (df.index <= end_date)]

        # Handle missing data
        if self.config.fill_missing:
            df = self._fill_missing(df)

        # Validate data
        if self.config.validate_data:
            self._validate_data(df, symbol)

        # Cache result
        if self.cache:
            self.cache.set(symbol, interval.value, start_date, end_date, df)

        return df

    def load_multiple(
        self,
        symbols: List[str],
        start_date: Optional[Union[str, datetime]] = None,
        end_date: Optional[Union[str, datetime]] = None,
        **kwargs
    ) -> Dict[str, pd.DataFrame]:
        """
        Load data for multiple symbols.

        Args:
            symbols: List of ticker symbols
            start_date: Start date
            end_date: End date
            **kwargs: Additional parameters

        Returns:
            Dictionary mapping symbols to DataFrames
        """
        result = {}
        for symbol in symbols:
            try:
                df = self.load(symbol, start_date, end_date, **kwargs)
                result[symbol] = df
            except Exception as e:
                print(f"Warning: Failed to load {symbol}: {e}")
        return result

    def load_combined(
        self,
        symbols: List[str],
        column: str = "close",
        start_date: Optional[Union[str, datetime]] = None,
        end_date: Optional[Union[str, datetime]] = None,
        **kwargs
    ) -> pd.DataFrame:
        """
        Load and combine data for multiple symbols.

        Args:
            symbols: List of ticker symbols
            column: Column to extract (default: close)
            start_date: Start date
            end_date: End date
            **kwargs: Additional parameters

        Returns:
            DataFrame with symbols as columns
        """
        data = {}
        for symbol in symbols:
            try:
                df = self.load(symbol, start_date, end_date, **kwargs)
                if column in df.columns:
                    data[symbol] = df[column]
            except Exception as e:
                print(f"Warning: Failed to load {symbol}: {e}")

        if not data:
            return pd.DataFrame()

        combined = pd.DataFrame(data)
        return combined

    def _load_csv(
        self,
        symbol: str,
        start_date: datetime,
        end_date: datetime,
        filepath: Optional[str] = None,
        **kwargs
    ) -> pd.DataFrame:
        """Load data from CSV file."""
        if filepath is None:
            # Look for common patterns
            patterns = [
                f"{symbol}.csv",
                f"data/{symbol}.csv",
                f"data/stocks/{symbol}.csv",
            ]
            for pattern in patterns:
                if os.path.exists(pattern):
                    filepath = pattern
                    break

        if filepath is None or not os.path.exists(filepath):
            raise FileNotFoundError(f"CSV file not found for {symbol}")

        # Read CSV with date parsing
        df = pd.read_csv(filepath, parse_dates=True, index_col=0)
        return df

    def _load_parquet(
        self,
        symbol: str,
        start_date: datetime,
        end_date: datetime,
        filepath: Optional[str] = None,
        **kwargs
    ) -> pd.DataFrame:
        """Load data from Parquet file."""
        if filepath is None:
            patterns = [
                f"{symbol}.parquet",
                f"data/{symbol}.parquet",
            ]
            for pattern in patterns:
                if os.path.exists(pattern):
                    filepath = pattern
                    break

        if filepath is None or not os.path.exists(filepath):
            raise FileNotFoundError(f"Parquet file not found for {symbol}")

        df = pd.read_parquet(filepath)
        return df

    def _load_yahoo(
        self,
        symbol: str,
        start_date: datetime,
        end_date: datetime,
        interval: Interval,
        **kwargs
    ) -> pd.DataFrame:
        """Load data from Yahoo Finance."""
        try:
            import yfinance as yf
        except ImportError:
            raise ImportError("yfinance not installed. Run: pip install yfinance")

        # Map interval to yfinance format
        interval_map = {
            Interval.MINUTE_1: "1m",
            Interval.MINUTE_5: "5m",
            Interval.MINUTE_15: "15m",
            Interval.MINUTE_30: "30m",
            Interval.HOUR_1: "1h",
            Interval.DAILY: "1d",
            Interval.WEEKLY: "1wk",
            Interval.MONTHLY: "1mo",
        }

        ticker = yf.Ticker(symbol)
        df = ticker.history(
            start=start_date,
            end=end_date,
            interval=interval_map.get(interval, "1d"),
            auto_adjust=self.config.adjust_splits,
        )

        return df

    def _load_alpha_vantage(
        self,
        symbol: str,
        start_date: datetime,
        end_date: datetime,
        interval: Interval,
        api_key: Optional[str] = None,
        **kwargs
    ) -> pd.DataFrame:
        """Load data from Alpha Vantage API."""
        api_key = api_key or os.getenv("ALPHA_VANTAGE_API_KEY")
        if not api_key:
            raise ValueError("Alpha Vantage API key required")

        try:
            import requests
        except ImportError:
            raise ImportError("requests not installed. Run: pip install requests")

        # Determine function based on interval
        if interval == Interval.DAILY:
            function = "TIME_SERIES_DAILY_ADJUSTED"
            key = "Time Series (Daily)"
        elif interval in [Interval.MINUTE_1, Interval.MINUTE_5, Interval.MINUTE_15,
                          Interval.MINUTE_30, Interval.HOUR_1]:
            function = "TIME_SERIES_INTRADAY"
            key = f"Time Series ({interval.value})"
        else:
            function = "TIME_SERIES_WEEKLY_ADJUSTED"
            key = "Weekly Adjusted Time Series"

        url = (
            f"https://www.alphavantage.co/query?"
            f"function={function}&symbol={symbol}&apikey={api_key}&outputsize=full"
        )
        if function == "TIME_SERIES_INTRADAY":
            url += f"&interval={interval.value}"

        response = requests.get(url)
        data = response.json()

        if key not in data:
            raise ValueError(f"Failed to load data from Alpha Vantage: {data}")

        # Parse response
        df = pd.DataFrame.from_dict(data[key], orient="index")
        df.index = pd.to_datetime(df.index)
        df = df.sort_index()

        # Rename columns
        column_map = {
            "1. open": "open",
            "2. high": "high",
            "3. low": "low",
            "4. close": "close",
            "5. adjusted close": "adj_close",
            "5. volume": "volume",
            "6. volume": "volume",
        }
        df = df.rename(columns=column_map)

        # Convert to numeric
        for col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        return df

    def _load_database(
        self,
        symbol: str,
        start_date: datetime,
        end_date: datetime,
        interval: Interval,
        db_path: str = "market_data.db",
        table: str = "ohlcv",
        **kwargs
    ) -> pd.DataFrame:
        """Load data from SQLite database."""
        if db_path not in self._db_connections:
            self._db_connections[db_path] = sqlite3.connect(db_path)

        conn = self._db_connections[db_path]

        query = f"""
        SELECT date, open, high, low, close, volume
        FROM {table}
        WHERE symbol = ? AND date >= ? AND date <= ?
        ORDER BY date
        """

        df = pd.read_sql_query(
            query,
            conn,
            params=(symbol, start_date.isoformat(), end_date.isoformat()),
            parse_dates=["date"],
            index_col="date",
        )

        return df

    def _load_memory(self, symbol: str, data: pd.DataFrame = None, **kwargs) -> pd.DataFrame:
        """Load data from memory (passed directly)."""
        if data is None:
            raise ValueError("Data must be provided for memory source")
        return data.copy()

    def _generate_synthetic(
        self,
        symbol: str,
        start_date: datetime,
        end_date: datetime,
        interval: Interval,
        initial_price: float = 100.0,
        volatility: float = 0.02,
        drift: float = 0.0001,
        seed: Optional[int] = None,
        **kwargs
    ) -> pd.DataFrame:
        """Generate synthetic OHLCV data."""
        if seed is not None:
            np.random.seed(seed)

        # Determine frequency
        freq_map = {
            Interval.MINUTE_1: "1min",
            Interval.MINUTE_5: "5min",
            Interval.MINUTE_15: "15min",
            Interval.MINUTE_30: "30min",
            Interval.HOUR_1: "1H",
            Interval.HOUR_4: "4H",
            Interval.DAILY: "1D",
            Interval.WEEKLY: "1W",
            Interval.MONTHLY: "1M",
        }

        dates = pd.date_range(start=start_date, end=end_date, freq=freq_map.get(interval, "1D"))
        n = len(dates)

        # Generate prices using geometric Brownian motion
        returns = np.random.normal(drift, volatility, n)
        prices = initial_price * np.exp(np.cumsum(returns))

        # Generate OHLC from close prices
        close = prices
        noise = np.abs(np.random.normal(0, volatility / 2, n))
        high = close * (1 + noise)
        low = close * (1 - noise)
        open_price = np.roll(close, 1)
        open_price[0] = initial_price

        # Generate volume
        volume = np.random.randint(100000, 10000000, n)

        df = pd.DataFrame({
            "open": open_price,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
        }, index=dates)

        return df

    def _standardize_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """Standardize column names to lowercase."""
        df = df.copy()
        df.columns = df.columns.str.lower()

        # Common column name mappings
        column_map = {
            "adj close": "adj_close",
            "adjusted close": "adj_close",
            "adj_close": "adj_close",
        }
        df = df.rename(columns=column_map)

        return df

    def _fill_missing(self, df: pd.DataFrame) -> pd.DataFrame:
        """Fill missing data."""
        if self.config.fill_method == "ffill":
            df = df.ffill()
        elif self.config.fill_method == "bfill":
            df = df.bfill()
        elif self.config.fill_method == "interpolate":
            df = df.interpolate(method="linear")

        # Fill any remaining NaN at the start
        df = df.bfill()

        return df

    def _validate_data(self, df: pd.DataFrame, symbol: str):
        """Validate data quality."""
        if df.empty:
            raise ValueError(f"No data loaded for {symbol}")

        # Check for required columns
        required = ["close"]
        missing = [col for col in required if col not in df.columns]
        if missing:
            raise ValueError(f"Missing required columns: {missing}")

        # Check for reasonable values
        if "close" in df.columns:
            if (df["close"] <= 0).any():
                raise ValueError(f"Invalid price values for {symbol}")

        if "high" in df.columns and "low" in df.columns:
            if (df["high"] < df["low"]).any():
                raise ValueError(f"High < Low detected for {symbol}")

    def get_info(self, df: pd.DataFrame, symbol: str = "UNKNOWN") -> DataInfo:
        """Get information about loaded data."""
        return DataInfo(
            symbol=symbol,
            source=self.config.source,
            interval=self.config.interval,
            start_date=df.index.min() if isinstance(df.index, pd.DatetimeIndex) else datetime.now(),
            end_date=df.index.max() if isinstance(df.index, pd.DatetimeIndex) else datetime.now(),
            n_rows=len(df),
            n_missing=int(df.isna().sum().sum()),
            columns=list(df.columns),
        )

    def register_source(self, name: str, loader: Callable):
        """Register a custom data source loader."""
        self._custom_loaders[name] = loader

    def clear_cache(self, symbol: Optional[str] = None):
        """Clear the cache."""
        if self.cache:
            self.cache.clear(symbol)

    def save_to_csv(self, df: pd.DataFrame, filepath: str):
        """Save data to CSV."""
        df.to_csv(filepath)

    def save_to_parquet(self, df: pd.DataFrame, filepath: str):
        """Save data to Parquet."""
        df.to_parquet(filepath)

    def save_to_database(
        self,
        df: pd.DataFrame,
        symbol: str,
        db_path: str = "market_data.db",
        table: str = "ohlcv",
        if_exists: str = "append",
    ):
        """Save data to SQLite database."""
        if db_path not in self._db_connections:
            self._db_connections[db_path] = sqlite3.connect(db_path)

        conn = self._db_connections[db_path]

        # Add symbol column
        df_save = df.copy()
        df_save["symbol"] = symbol

        df_save.to_sql(table, conn, if_exists=if_exists, index=True, index_label="date")

    def resample(
        self,
        df: pd.DataFrame,
        target_interval: Interval
    ) -> pd.DataFrame:
        """Resample data to a different interval."""
        freq_map = {
            Interval.MINUTE_5: "5min",
            Interval.MINUTE_15: "15min",
            Interval.MINUTE_30: "30min",
            Interval.HOUR_1: "1H",
            Interval.HOUR_4: "4H",
            Interval.DAILY: "1D",
            Interval.WEEKLY: "1W",
            Interval.MONTHLY: "1M",
        }

        freq = freq_map.get(target_interval)
        if freq is None:
            raise ValueError(f"Unsupported target interval: {target_interval}")

        resampled = df.resample(freq).agg({
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "volume": "sum",
        })

        return resampled.dropna()

    def calculate_returns(
        self,
        df: pd.DataFrame,
        column: str = "close",
        method: str = "simple"
    ) -> pd.Series:
        """Calculate returns from price data."""
        prices = df[column]

        if method == "simple":
            returns = prices.pct_change()
        elif method == "log":
            returns = np.log(prices / prices.shift(1))
        else:
            raise ValueError(f"Unknown method: {method}")

        return returns

    def __del__(self):
        """Cleanup database connections."""
        for conn in self._db_connections.values():
            try:
                conn.close()
            except Exception:
                pass
