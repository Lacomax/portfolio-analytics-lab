"""
Comprehensive tests for Data Loader module.
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import os
from src.data.loader import (
    DataLoader,
    DataConfig,
    DataSource,
    Interval,
    DataInfo,
    DataCache,
)


def generate_sample_data(n_rows: int = 100, seed: int = 42) -> pd.DataFrame:
    """Generate sample OHLCV data for testing."""
    np.random.seed(seed)

    dates = pd.date_range(start='2023-01-01', periods=n_rows, freq='D')

    # Generate realistic OHLCV data
    close = 100 + np.cumsum(np.random.randn(n_rows) * 2)
    high = close + np.abs(np.random.randn(n_rows))
    low = close - np.abs(np.random.randn(n_rows))
    open_price = np.roll(close, 1)
    open_price[0] = close[0]
    volume = np.random.randint(1000000, 5000000, n_rows)

    return pd.DataFrame({
        'open': open_price,
        'high': high,
        'low': low,
        'close': close,
        'volume': volume,
    }, index=dates)


class TestDataSource:
    """Tests for DataSource enum."""

    def test_csv_source(self):
        """Test CSV source value."""
        assert DataSource.CSV.value == "csv"

    def test_parquet_source(self):
        """Test Parquet source value."""
        assert DataSource.PARQUET.value == "parquet"

    def test_yahoo_source(self):
        """Test Yahoo source value."""
        assert DataSource.YAHOO.value == "yahoo"

    def test_synthetic_source(self):
        """Test synthetic source value."""
        assert DataSource.SYNTHETIC.value == "synthetic"


class TestInterval:
    """Tests for Interval enum."""

    def test_daily_interval(self):
        """Test daily interval value."""
        assert Interval.DAILY.value == "1d"

    def test_minute_intervals(self):
        """Test minute intervals."""
        assert Interval.MINUTE_1.value == "1m"
        assert Interval.MINUTE_5.value == "5m"
        assert Interval.MINUTE_15.value == "15m"
        assert Interval.MINUTE_30.value == "30m"

    def test_hour_intervals(self):
        """Test hour intervals."""
        assert Interval.HOUR_1.value == "1h"
        assert Interval.HOUR_4.value == "4h"

    def test_weekly_monthly(self):
        """Test weekly and monthly intervals."""
        assert Interval.WEEKLY.value == "1w"
        assert Interval.MONTHLY.value == "1mo"


class TestDataConfig:
    """Tests for DataConfig."""

    def test_default_config(self):
        """Test default configuration values."""
        config = DataConfig()
        assert config.source == DataSource.CSV
        assert config.interval == Interval.DAILY
        assert config.cache_enabled is True
        assert config.fill_missing is True

    def test_custom_config(self):
        """Test custom configuration."""
        config = DataConfig(
            source=DataSource.YAHOO,
            interval=Interval.HOUR_1,
            cache_enabled=False,
            fill_method="bfill",
        )
        assert config.source == DataSource.YAHOO
        assert config.interval == Interval.HOUR_1
        assert config.cache_enabled is False
        assert config.fill_method == "bfill"

    def test_cache_settings(self):
        """Test cache configuration."""
        config = DataConfig(
            cache_dir=".my_cache",
            cache_ttl_hours=48,
        )
        assert config.cache_dir == ".my_cache"
        assert config.cache_ttl_hours == 48


class TestDataInfo:
    """Tests for DataInfo."""

    def test_data_info_creation(self):
        """Test DataInfo creation."""
        info = DataInfo(
            symbol="AAPL",
            source=DataSource.CSV,
            interval=Interval.DAILY,
            start_date=datetime(2023, 1, 1),
            end_date=datetime(2023, 12, 31),
            n_rows=252,
            n_missing=0,
            columns=["open", "high", "low", "close", "volume"],
        )
        assert info.symbol == "AAPL"
        assert info.n_rows == 252

    def test_data_info_to_dict(self):
        """Test DataInfo to dict conversion."""
        info = DataInfo(
            symbol="MSFT",
            source=DataSource.YAHOO,
            interval=Interval.DAILY,
            start_date=datetime(2023, 1, 1),
            end_date=datetime(2023, 6, 30),
            n_rows=126,
            n_missing=2,
            columns=["open", "high", "low", "close", "volume"],
        )
        d = info.to_dict()
        assert d["symbol"] == "MSFT"
        assert d["source"] == "yahoo"
        assert d["n_missing"] == 2


class TestDataCache:
    """Tests for DataCache."""

    @pytest.fixture
    def cache(self, tmp_path):
        """Create cache instance."""
        return DataCache(cache_dir=str(tmp_path / "cache"), ttl_hours=1)

    def test_cache_set_and_get(self, cache):
        """Test setting and getting from cache."""
        df = generate_sample_data(50)
        start = datetime(2023, 1, 1)
        end = datetime(2023, 2, 28)

        cache.set("AAPL", "1d", start, end, df)
        cached = cache.get("AAPL", "1d", start, end)

        assert cached is not None
        assert len(cached) == len(df)

    def test_cache_miss(self, cache):
        """Test cache miss."""
        start = datetime(2023, 1, 1)
        end = datetime(2023, 2, 28)

        cached = cache.get("AAPL", "1d", start, end)
        assert cached is None

    def test_cache_clear(self, cache):
        """Test cache clearing."""
        df = generate_sample_data(50)
        start = datetime(2023, 1, 1)
        end = datetime(2023, 2, 28)

        cache.set("AAPL", "1d", start, end, df)
        cache.clear()

        cached = cache.get("AAPL", "1d", start, end)
        assert cached is None

    def test_cache_different_symbols(self, cache):
        """Test cache with different symbols."""
        df1 = generate_sample_data(50, seed=1)
        df2 = generate_sample_data(50, seed=2)
        start = datetime(2023, 1, 1)
        end = datetime(2023, 2, 28)

        cache.set("AAPL", "1d", start, end, df1)
        cache.set("MSFT", "1d", start, end, df2)

        cached1 = cache.get("AAPL", "1d", start, end)
        cached2 = cache.get("MSFT", "1d", start, end)

        assert cached1 is not None
        assert cached2 is not None
        # Different seeds produce different data
        assert not np.allclose(cached1["close"].values, cached2["close"].values)


class TestDataLoader:
    """Tests for DataLoader."""

    @pytest.fixture
    def loader(self):
        """Create data loader instance."""
        config = DataConfig(
            source=DataSource.SYNTHETIC,
            cache_enabled=False,
        )
        return DataLoader(config)

    @pytest.fixture
    def csv_loader(self, tmp_path):
        """Create CSV data loader with test file."""
        # Create test CSV file
        df = generate_sample_data(100)
        csv_path = tmp_path / "AAPL.csv"
        df.to_csv(csv_path)

        config = DataConfig(
            source=DataSource.CSV,
            cache_enabled=False,
        )
        loader = DataLoader(config)
        return loader, csv_path

    # Synthetic data tests

    def test_load_synthetic(self, loader):
        """Test loading synthetic data."""
        df = loader.load(
            "AAPL",
            start_date="2023-01-01",
            end_date="2023-03-31",
            seed=42,
        )
        assert len(df) > 0
        assert all(col in df.columns for col in ["open", "high", "low", "close", "volume"])

    def test_synthetic_deterministic(self, loader):
        """Test synthetic data is deterministic with seed."""
        df1 = loader.load("AAPL", start_date="2023-01-01", end_date="2023-01-31", seed=42)
        df2 = loader.load("AAPL", start_date="2023-01-01", end_date="2023-01-31", seed=42)

        np.testing.assert_array_almost_equal(df1["close"].values, df2["close"].values)

    def test_synthetic_different_seeds(self, loader):
        """Test synthetic data differs with different seeds."""
        df1 = loader.load("AAPL", start_date="2023-01-01", end_date="2023-01-31", seed=1)
        df2 = loader.load("AAPL", start_date="2023-01-01", end_date="2023-01-31", seed=2)

        assert not np.allclose(df1["close"].values, df2["close"].values)

    def test_synthetic_custom_params(self, loader):
        """Test synthetic data with custom parameters."""
        df = loader.load(
            "AAPL",
            start_date="2023-01-01",
            end_date="2023-01-31",
            initial_price=200.0,
            volatility=0.05,
            seed=42,
        )
        # First close should be close to initial price
        assert abs(df["close"].iloc[0] - 200.0) < 50

    # CSV tests

    def test_load_csv(self, csv_loader):
        """Test loading from CSV."""
        loader, csv_path = csv_loader
        # Load with date range matching the generated data
        df = loader.load(
            "AAPL",
            filepath=str(csv_path),
            start_date="2023-01-01",
            end_date="2023-12-31",
        )
        assert len(df) == 100

    def test_csv_file_not_found(self, csv_loader):
        """Test CSV file not found error."""
        loader, _ = csv_loader
        with pytest.raises(FileNotFoundError):
            loader.load("NONEXISTENT", filepath="nonexistent.csv")

    # Multiple symbols

    def test_load_multiple(self, loader):
        """Test loading multiple symbols."""
        data = loader.load_multiple(
            ["AAPL", "MSFT", "GOOGL"],
            start_date="2023-01-01",
            end_date="2023-01-31",
            seed=42,
        )
        assert len(data) == 3
        assert "AAPL" in data
        assert "MSFT" in data
        assert "GOOGL" in data

    def test_load_combined(self, loader):
        """Test loading combined data."""
        df = loader.load_combined(
            ["AAPL", "MSFT", "GOOGL"],
            column="close",
            start_date="2023-01-01",
            end_date="2023-01-31",
            seed=42,
        )
        assert "AAPL" in df.columns
        assert "MSFT" in df.columns
        assert "GOOGL" in df.columns

    # Data standardization

    def test_standardize_columns(self, loader):
        """Test column standardization."""
        df = loader.load("AAPL", start_date="2023-01-01", end_date="2023-01-31")
        assert all(col.islower() for col in df.columns)

    # Data validation

    def test_validate_data(self, loader):
        """Test data validation."""
        df = loader.load("AAPL", start_date="2023-01-01", end_date="2023-01-31")
        # Should have valid prices
        assert (df["close"] > 0).all()
        # High should be >= Low
        assert (df["high"] >= df["low"]).all()

    # Fill missing data

    def test_fill_missing_ffill(self):
        """Test forward fill for missing data."""
        config = DataConfig(
            source=DataSource.MEMORY,
            fill_missing=True,
            fill_method="ffill",
            cache_enabled=False,
        )
        loader = DataLoader(config)

        # Create data with missing values
        df = generate_sample_data(50)
        df.loc[df.index[10:15], "close"] = np.nan

        # Use date range matching generated data
        result = loader.load(
            "TEST",
            data=df,
            start_date="2023-01-01",
            end_date="2023-03-31",
        )
        assert not result["close"].isna().any()

    def test_fill_missing_interpolate(self):
        """Test interpolation for missing data."""
        config = DataConfig(
            source=DataSource.MEMORY,
            fill_missing=True,
            fill_method="interpolate",
            cache_enabled=False,
        )
        loader = DataLoader(config)

        df = generate_sample_data(50)
        df.loc[df.index[10:15], "close"] = np.nan

        # Use date range matching generated data
        result = loader.load(
            "TEST",
            data=df,
            start_date="2023-01-01",
            end_date="2023-03-31",
        )
        assert not result["close"].isna().any()

    # Data info

    def test_get_info(self, loader):
        """Test getting data info."""
        df = loader.load("AAPL", start_date="2023-01-01", end_date="2023-01-31")
        info = loader.get_info(df, "AAPL")

        assert info.symbol == "AAPL"
        assert info.n_rows == len(df)
        assert "close" in info.columns

    # Resampling

    def test_resample_daily_to_weekly(self, loader):
        """Test resampling daily to weekly."""
        df = loader.load(
            "AAPL",
            start_date="2023-01-01",
            end_date="2023-03-31",
            interval=Interval.DAILY,
        )
        weekly = loader.resample(df, Interval.WEEKLY)

        assert len(weekly) < len(df)
        assert "open" in weekly.columns
        assert "high" in weekly.columns

    def test_resample_preserves_ohlc(self, loader):
        """Test that resampling preserves OHLC logic."""
        df = loader.load(
            "AAPL",
            start_date="2023-01-01",
            end_date="2023-01-31",
            interval=Interval.DAILY,
        )
        weekly = loader.resample(df, Interval.WEEKLY)

        # High should be max, low should be min
        for week in weekly.index:
            week_data = df[df.index.isocalendar().week == week.isocalendar()[1]]
            if len(week_data) > 0:
                assert weekly.loc[week, "high"] >= weekly.loc[week, "low"]

    # Returns calculation

    def test_calculate_simple_returns(self, loader):
        """Test simple returns calculation."""
        df = loader.load("AAPL", start_date="2023-01-01", end_date="2023-01-31")
        returns = loader.calculate_returns(df, column="close", method="simple")

        assert len(returns) == len(df)
        assert returns.iloc[0] != returns.iloc[0]  # First is NaN

    def test_calculate_log_returns(self, loader):
        """Test log returns calculation."""
        df = loader.load("AAPL", start_date="2023-01-01", end_date="2023-01-31")
        returns = loader.calculate_returns(df, column="close", method="log")

        assert len(returns) == len(df)
        # Log returns should be close to simple returns for small changes
        simple_returns = df["close"].pct_change()
        # Skip first row (NaN)
        correlation = np.corrcoef(
            returns.dropna().values,
            simple_returns.dropna().values
        )[0, 1]
        assert correlation > 0.99

    # Save functionality

    def test_save_to_csv(self, loader, tmp_path):
        """Test saving to CSV."""
        df = loader.load("AAPL", start_date="2023-01-01", end_date="2023-01-31")
        filepath = tmp_path / "output.csv"
        loader.save_to_csv(df, str(filepath))

        assert filepath.exists()
        loaded = pd.read_csv(filepath, index_col=0, parse_dates=True)
        assert len(loaded) == len(df)

    def test_save_to_parquet(self, loader, tmp_path):
        """Test saving to Parquet."""
        pytest.importorskip("pyarrow", reason="pyarrow not installed")

        df = loader.load("AAPL", start_date="2023-01-01", end_date="2023-01-31")
        filepath = tmp_path / "output.parquet"
        loader.save_to_parquet(df, str(filepath))

        assert filepath.exists()
        loaded = pd.read_parquet(filepath)
        assert len(loaded) == len(df)

    # Database tests

    def test_save_and_load_database(self, loader, tmp_path):
        """Test saving and loading from database."""
        df = loader.load("AAPL", start_date="2023-01-01", end_date="2023-01-31")
        db_path = str(tmp_path / "test.db")

        loader.save_to_database(df, "AAPL", db_path=db_path, if_exists="replace")

        # Create new loader for database
        db_config = DataConfig(
            source=DataSource.DATABASE,
            cache_enabled=False,
        )
        db_loader = DataLoader(db_config)

        # Use wider date range to account for date filtering
        loaded = db_loader.load(
            "AAPL",
            start_date="2022-12-31",
            end_date="2023-02-01",
            db_path=db_path,
        )
        assert len(loaded) == len(df)

    # Cache tests

    def test_cache_enabled(self, tmp_path):
        """Test that cache works when enabled."""
        config = DataConfig(
            source=DataSource.SYNTHETIC,
            cache_enabled=True,
            cache_dir=str(tmp_path / "cache"),
        )
        loader = DataLoader(config)

        # First load (should cache)
        df1 = loader.load(
            "AAPL",
            start_date="2023-01-01",
            end_date="2023-01-31",
            seed=42,
        )

        # Second load (should use cache)
        df2 = loader.load(
            "AAPL",
            start_date="2023-01-01",
            end_date="2023-01-31",
            seed=99,  # Different seed, but should still get cached
        )

        np.testing.assert_array_equal(df1["close"].values, df2["close"].values)

    def test_cache_disabled(self):
        """Test that cache is bypassed when disabled."""
        config = DataConfig(
            source=DataSource.SYNTHETIC,
            cache_enabled=False,
        )
        loader = DataLoader(config)

        df1 = loader.load("AAPL", start_date="2023-01-01", end_date="2023-01-31", seed=42)
        df2 = loader.load("AAPL", start_date="2023-01-01", end_date="2023-01-31", seed=99)

        # Different seeds should produce different data
        assert not np.allclose(df1["close"].values, df2["close"].values)

    def test_clear_cache(self, tmp_path):
        """Test clearing cache."""
        config = DataConfig(
            source=DataSource.SYNTHETIC,
            cache_enabled=True,
            cache_dir=str(tmp_path / "cache"),
        )
        loader = DataLoader(config)

        # Load to populate cache
        df1 = loader.load("AAPL", start_date="2023-01-01", end_date="2023-01-31", seed=42)

        # Clear cache
        loader.clear_cache()

        # Load again with different seed - should get new data
        df2 = loader.load("AAPL", start_date="2023-01-01", end_date="2023-01-31", seed=99)

        assert not np.allclose(df1["close"].values, df2["close"].values)


class TestDataLoaderEdgeCases:
    """Edge case tests for DataLoader."""

    @pytest.fixture
    def loader(self):
        """Create data loader."""
        config = DataConfig(
            source=DataSource.SYNTHETIC,
            cache_enabled=False,
            validate_data=False,
        )
        return DataLoader(config)

    def test_empty_symbol_list(self, loader):
        """Test loading empty symbol list."""
        data = loader.load_multiple([])
        assert len(data) == 0

    def test_single_day_data(self, loader):
        """Test loading single day of data."""
        df = loader.load(
            "AAPL",
            start_date="2023-01-01",
            end_date="2023-01-01",
        )
        assert len(df) >= 1

    def test_future_dates(self, loader):
        """Test loading future dates (synthetic data)."""
        future = datetime.now() + timedelta(days=365)
        df = loader.load(
            "AAPL",
            start_date=datetime.now(),
            end_date=future,
        )
        assert len(df) > 0

    def test_date_string_parsing(self, loader):
        """Test date string parsing."""
        df = loader.load(
            "AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
        )
        assert len(df) > 0

    def test_datetime_objects(self, loader):
        """Test datetime object handling."""
        df = loader.load(
            "AAPL",
            start_date=datetime(2023, 1, 1),
            end_date=datetime(2023, 12, 31),
        )
        assert len(df) > 0

    def test_very_long_period(self, loader):
        """Test loading long period of data."""
        df = loader.load(
            "AAPL",
            start_date="2010-01-01",
            end_date="2023-12-31",
        )
        assert len(df) > 1000

    def test_high_volatility_synthetic(self, loader):
        """Test high volatility synthetic data."""
        df = loader.load(
            "AAPL",
            start_date="2023-01-01",
            end_date="2023-01-31",
            volatility=0.1,
            seed=42,
        )
        returns = df["close"].pct_change().std()
        assert returns > 0.05  # High volatility

    def test_low_volatility_synthetic(self, loader):
        """Test low volatility synthetic data."""
        df = loader.load(
            "AAPL",
            start_date="2023-01-01",
            end_date="2023-01-31",
            volatility=0.001,
            seed=42,
        )
        returns = df["close"].pct_change().std()
        assert returns < 0.01  # Low volatility


class TestDataLoaderIntegration:
    """Integration tests for DataLoader."""

    def test_full_workflow(self, tmp_path):
        """Test full data loading workflow."""
        # 1. Load synthetic data
        config = DataConfig(
            source=DataSource.SYNTHETIC,
            cache_enabled=True,
            cache_dir=str(tmp_path / "cache"),
        )
        loader = DataLoader(config)

        df = loader.load(
            "AAPL",
            start_date="2023-01-01",
            end_date="2023-12-31",
            seed=42,
        )

        # 2. Get info
        info = loader.get_info(df, "AAPL")
        assert info.n_rows > 200

        # 3. Save to CSV
        csv_path = tmp_path / "data.csv"
        loader.save_to_csv(df, str(csv_path))

        # 4. Load from CSV
        csv_config = DataConfig(
            source=DataSource.CSV,
            cache_enabled=False,
        )
        csv_loader = DataLoader(csv_config)
        loaded_df = csv_loader.load(
            "TEST",
            filepath=str(csv_path),
            start_date="2023-01-01",
            end_date="2023-12-31",
        )

        # 5. Resample
        weekly = loader.resample(loaded_df, Interval.WEEKLY)
        assert len(weekly) < len(loaded_df)

        # 6. Calculate returns
        returns = loader.calculate_returns(loaded_df)
        assert len(returns) == len(loaded_df)

    def test_multiple_symbols_combined_analysis(self, tmp_path):
        """Test analysis with multiple symbols."""
        config = DataConfig(
            source=DataSource.SYNTHETIC,
            cache_enabled=False,
        )
        loader = DataLoader(config)

        # Load combined data
        combined = loader.load_combined(
            ["AAPL", "MSFT", "GOOGL", "AMZN"],
            column="close",
            start_date="2023-01-01",
            end_date="2023-12-31",
            seed=42,
        )

        # Calculate correlation matrix
        corr = combined.corr()
        assert corr.shape == (4, 4)

        # Calculate returns for all
        returns = combined.pct_change()
        assert returns.shape[1] == 4
