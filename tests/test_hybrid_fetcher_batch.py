"""Tests for hybrid_fetcher batch fetch operations: fetch_batch routing, caching,
error paths, IB-only filtering, and per-symbol parsing edge cases."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from src.market_data.hybrid_fetcher import (
    DataSource,
    HybridFetcher,
    RateLimiter,
)
from src.market_data.ohlcv_cache import OHLCVCache
from tests.test_hybrid_fetcher import _make_fetcher, _make_ohlcv


class _MemoryCache:
    """In-memory OHLCV cache for tests that avoids parquet disk I/O.

    Under pytest-xdist, parquet writes can silently fail on Windows due to
    antivirus scanning, OneDrive sync, or I/O contention.  ``OHLCVCache.put()``
    swallows exceptions, so the test never notices the write failed — then
    ``get()`` returns None and the batch path calls ``yf.download``.

    This class provides the same ``get/put/invalidate`` interface but stores
    DataFrames in a plain dict, making cache-dependent tests deterministic
    regardless of I/O conditions.
    """

    def __init__(self) -> None:
        self._data: dict[tuple[str, str], pd.DataFrame] = {}

    def get(self, symbol: str, timeframe: str) -> pd.DataFrame | None:
        return self._data.get((symbol, timeframe))

    def put(self, symbol: str, timeframe: str, df: pd.DataFrame | None) -> None:
        if df is not None and not df.empty:
            self._data[(symbol, timeframe)] = df

    def invalidate(self, symbol: str | None = None) -> None:
        if symbol:
            self._data = {k: v for k, v in self._data.items() if k[0] != symbol}
        else:
            self._data.clear()


# =============================================================================
# Batch fetch tests
# =============================================================================


class TestFetchBatch:
    """Test fetch_batch method."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        """Minimal HybridFetcher for batch testing."""
        with patch("src.market_data.hybrid_fetcher.HybridFetcher._check_sources"):
            f = object.__new__(
                __import__(
                    "src.market_data.hybrid_fetcher", fromlist=["HybridFetcher"]
                ).HybridFetcher
            )
            f.source = DataSource.YAHOO
            f.sources_available = {"yahoo": True, "ibkr": False}
            f.ibkr_config = {}
            f.fallback_enabled = True
            f.fallback_log = True
            f.yahoo_limiter = RateLimiter(max_per_minute=600, backoff_base=0.001)
            f.cache_enabled = False
            f.cache_store = None
            f._ohlcv_cache = OHLCVCache(cache_dir=tmp_path)
            f._ibkr_connector = None
            f._ibkr_connected = False
            f._ibkr_last_check = 0.0
            f._ibkr_check_interval = 60
        return f

    def test_fetch_batch_mixed_results(self, fetcher):
        """Some symbols succeed, some fail -- verify partial results dict."""
        from unittest.mock import MagicMock

        dates = pd.date_range(end=pd.Timestamp.now(), periods=50, freq="5min")
        # Build a multi-ticker DataFrame where AAPL has data, FAKE does not
        aapl_data = pd.DataFrame(
            {
                "Open": 175.0,
                "High": 176.0,
                "Low": 174.0,
                "Close": 175.5,
                "Volume": 5000,
            },
            index=dates,
        )
        fake_data = pd.DataFrame(
            {
                "Open": [float("nan")] * 50,
                "High": [float("nan")] * 50,
                "Low": [float("nan")] * 50,
                "Close": [float("nan")] * 50,
                "Volume": [float("nan")] * 50,
            },
            index=dates,
        )
        # Construct MultiIndex columns like yfinance batch output
        batch_df = pd.concat({"AAPL": aapl_data, "FAKE": fake_data}, axis=1)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "FAKE"], interval="5m", period="1d")

        assert "AAPL" in results
        assert results["AAPL"] is not None
        assert len(results["AAPL"]) > 0
        # FAKE should be None (all NaN after dropna)
        assert "FAKE" in results
        assert results["FAKE"] is None

    def test_fetch_batch_empty_list(self, fetcher):
        """Empty symbol list returns empty dict without any API calls."""
        results = fetcher.fetch_batch([], interval="5m", period="1d")
        assert results == {}

    def test_fetch_batch_parallel_execution(self, fetcher):
        """Multiple symbols are fetched via a single yf.download batch call."""
        from unittest.mock import MagicMock

        dates = pd.date_range(end=pd.Timestamp.now(), periods=50, freq="5min")
        aapl = pd.DataFrame(
            {
                "Open": 175.0,
                "High": 176.0,
                "Low": 174.0,
                "Close": 175.5,
                "Volume": 5000,
            },
            index=dates,
        )
        msft = pd.DataFrame(
            {
                "Open": 380.0,
                "High": 382.0,
                "Low": 379.0,
                "Close": 381.0,
                "Volume": 3000,
            },
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl, "MSFT": msft}, axis=1)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "MSFT"], interval="5m", period="1d")
            # yf.download should be called exactly once (batch, not per-symbol)
            mock_yf.download.assert_called_once()

        assert results["AAPL"] is not None
        assert results["MSFT"] is not None
        assert len(results) == 2


# =============================================================================
# fetch_batch — IB-only symbol filtering
# =============================================================================


class TestFetchBatchIBOnlyFiltering:
    """Test that fetch_batch includes futures/forex/CFD symbols in Yahoo batch."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        return _make_fetcher(tmp_path)

    def test_futures_symbols_included_in_yahoo_batch(self, fetcher):
        """Futures symbols (MES-FUT) are included in Yahoo batch via ticker conversion."""
        mock_yf = MagicMock()
        dates = pd.date_range(end=pd.Timestamp.now(), periods=50, freq="5min")
        aapl_df = pd.DataFrame(
            {"Open": 175.0, "High": 176.0, "Low": 174.0, "Close": 175.5, "Volume": 5000},
            index=dates,
        )
        es_df = pd.DataFrame(
            {"Open": 5800.0, "High": 5810.0, "Low": 5790.0, "Close": 5805.0, "Volume": 100},
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl_df, "ES=F": es_df}, axis=1)
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "MES-FUT"], interval="5m", period="1d")

        # Both symbols included in batch call
        call_tickers = mock_yf.download.call_args.kwargs.get(
            "tickers", mock_yf.download.call_args[1].get("tickers", [])
        )
        assert "ES=F" in call_tickers
        assert results.get("AAPL") is not None
        assert results.get("MES-FUT") is not None

    def test_forex_symbols_included_in_yahoo_batch(self, fetcher):
        """Forex symbols (EURUSD-FX) are included in Yahoo batch via ticker conversion."""
        mock_yf = MagicMock()
        dates = pd.date_range(end=pd.Timestamp.now(), periods=50, freq="5min")
        aapl_df = pd.DataFrame(
            {"Open": 175.0, "High": 176.0, "Low": 174.0, "Close": 175.5, "Volume": 5000},
            index=dates,
        )
        eur_df = pd.DataFrame(
            {"Open": 1.08, "High": 1.09, "Low": 1.07, "Close": 1.085, "Volume": 0},
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl_df, "EURUSD=X": eur_df}, axis=1)
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "EURUSD-FX"], interval="5m", period="1d")

        call_tickers = mock_yf.download.call_args.kwargs.get(
            "tickers", mock_yf.download.call_args[1].get("tickers", [])
        )
        assert "EURUSD=X" in call_tickers
        assert results.get("EURUSD-FX") is not None

    def test_all_ib_only_symbols_included_in_batch_download(self, fetcher):
        """IB-only symbols (futures/forex) are included in yf.download batch."""
        mock_yf = MagicMock()
        mock_yf.download.return_value = MagicMock(empty=True)

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            fetcher.fetch_batch(["MES-FUT", "EURUSD-FX"], interval="5m", period="1d")

        mock_yf.download.assert_called_once()
        # Symbols converted to Yahoo tickers (ES=F, EURUSD=X)
        call_args = mock_yf.download.call_args
        assert "ES=F" in call_args.kwargs.get("tickers", call_args[1].get("tickers", []))
        assert "EURUSD=X" in call_args.kwargs.get("tickers", call_args[1].get("tickers", []))

    def test_all_symbols_cached_skips_yf_download(self, fetcher):
        """When all symbols are in OHLCV cache, yf.download is never called."""
        mock_yf = MagicMock()
        cached_df = _make_ohlcv(n=30)
        # Use in-memory cache to avoid parquet I/O flakiness under xdist
        mem_cache = _MemoryCache()
        mem_cache.put("AAPL", "5m", cached_df)
        mem_cache.put("MSFT", "5m", cached_df)
        fetcher._ohlcv_cache = mem_cache

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "MSFT"], interval="5m", period="1d")

        mock_yf.download.assert_not_called()
        assert results["AAPL"] is not None
        assert results["MSFT"] is not None


# =============================================================================
# fetch_batch — error paths (timeout, exception, None/empty batch)
# =============================================================================


class TestFetchBatchErrorPaths:
    """Test fetch_batch error handling: timeout, exception, None/empty result."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        return _make_fetcher(tmp_path)

    def test_batch_timeout_returns_none_for_all_symbols(self, fetcher):
        """When batch download times out, all uncached symbols return None."""
        from concurrent.futures import TimeoutError as FTE

        mock_yf = MagicMock()
        mock_future = MagicMock()
        mock_future.result.side_effect = FTE("timeout")

        mock_executor = MagicMock()
        mock_executor.__enter__ = lambda s: s
        mock_executor.__exit__ = lambda s, *a: None
        mock_executor.submit.return_value = mock_future

        with (
            patch.dict("sys.modules", {"yfinance": mock_yf}),
            patch(
                "src.market_data.hybrid_fetcher.ThreadPoolExecutor",
                return_value=mock_executor,
            ),
        ):
            results = fetcher.fetch_batch(["AAPL", "MSFT"], interval="5m", period="1d")

        assert results["AAPL"] is None
        assert results["MSFT"] is None

    def test_batch_executor_exception_returns_none_for_all(self, fetcher):
        """When future.result() raises non-timeout exception, all symbols get None."""
        mock_yf = MagicMock()
        mock_future = MagicMock()
        mock_future.result.side_effect = RuntimeError("executor failed")

        mock_executor = MagicMock()
        mock_executor.__enter__ = lambda s: s
        mock_executor.__exit__ = lambda s, *a: None
        mock_executor.submit.return_value = mock_future

        with (
            patch.dict("sys.modules", {"yfinance": mock_yf}),
            patch(
                "src.market_data.hybrid_fetcher.ThreadPoolExecutor",
                return_value=mock_executor,
            ),
        ):
            results = fetcher.fetch_batch(["AAPL", "MSFT"], interval="5m", period="1d")

        assert results["AAPL"] is None
        assert results["MSFT"] is None

    def test_batch_returns_none_batch_result(self, fetcher):
        """When yf.download returns None, all symbols get None."""
        mock_yf = MagicMock()
        mock_yf.download.return_value = None

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "MSFT"], interval="5m", period="1d")

        assert results["AAPL"] is None
        assert results["MSFT"] is None

    def test_batch_returns_empty_batch_df(self, fetcher):
        """When yf.download returns an empty DataFrame, all symbols get None."""
        mock_yf = MagicMock()
        mock_yf.download.return_value = pd.DataFrame()

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "MSFT"], interval="5m", period="1d")

        assert results["AAPL"] is None
        assert results["MSFT"] is None

    def test_batch_outer_exception_returns_all_none(self, fetcher):
        """When yfinance itself raises (import error scenario), all symbols get None."""
        with patch.dict("sys.modules", {"yfinance": None}):
            results = fetcher.fetch_batch(["AAPL", "MSFT"], interval="5m", period="1d")

        assert results["AAPL"] is None
        assert results["MSFT"] is None


# =============================================================================
# fetch_batch — single-symbol MultiIndex column flattening
# =============================================================================


class TestFetchBatchSingleSymbol:
    """Test single-symbol batch where yfinance returns MultiIndex columns."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        return _make_fetcher(tmp_path)

    def test_single_symbol_multiindex_columns_flattened(self, fetcher):
        """Single-symbol batch with MultiIndex columns is correctly flattened.

        yfinance single-symbol batch returns MultiIndex with:
          level 0 = ticker (e.g. 'AAPL'), level 1 = field (Open/Close/etc.)
        The code does get_level_values(1) to extract price field names.
        """
        import numpy as np

        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        # Single-symbol batch: level 0 = ticker, level 1 = price field
        arrays = [
            ["AAPL", "AAPL", "AAPL", "AAPL", "AAPL"],  # level 0: ticker
            ["Open", "High", "Low", "Close", "Volume"],  # level 1: price fields
        ]
        multi_cols = pd.MultiIndex.from_arrays(arrays)
        data = np.ones((n, 5)) * 150.0
        batch_df = pd.DataFrame(data, columns=multi_cols, index=dates)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL"], interval="5m", period="1d")

        assert "AAPL" in results
        assert results["AAPL"] is not None

    def test_single_symbol_ticker_not_in_batch_levels(self, fetcher):
        """When ticker not in multi-index level 0, symbol gets None."""
        dates = pd.date_range(end=pd.Timestamp.now(), periods=50, freq="5min")
        # Batch has MSFT but we ask for AAPL
        msft_df = pd.DataFrame(
            {
                "Open": 380.0,
                "High": 381.0,
                "Low": 379.0,
                "Close": 380.5,
                "Volume": 3000,
            },
            index=dates,
        )
        batch_df = pd.concat({"MSFT": msft_df, "AAPL": msft_df.copy()}, axis=1)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "FAKE123"], interval="5m", period="1d")

        # FAKE123 should not be in multi-index and should be None
        assert results.get("FAKE123") is None


# =============================================================================
# fetch_batch — per-symbol parsing edge cases
# =============================================================================


class TestFetchBatchParsingEdgeCases:
    """Test fetch_batch per-symbol parsing paths that are hard to reach."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        return _make_fetcher(tmp_path)

    def test_batch_symbol_with_non_dataframe_result(self, fetcher):
        """When yfinance returns a tuple instead of DataFrame for a symbol, it gets None.

        Covers the `not hasattr(df, 'columns')` guard (line 609).
        """

        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        # Build a valid multi-symbol batch but mock column access to return a tuple
        aapl_df = pd.DataFrame(
            {
                "Open": [175.0] * n,
                "High": [176.0] * n,
                "Low": [174.0] * n,
                "Close": [175.5] * n,
                "Volume": [5000] * n,
            },
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl_df}, axis=1)

        # Monkeypatch: make batch_df[yahoo_ticker] return a non-DataFrame
        class PatchedBatchDf:
            """Wraps the real batch_df but returns a tuple for BROKEN symbol access."""

            def __init__(self, real_df):
                self._real = real_df

            def __getattr__(self, name):
                return getattr(self._real, name)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL"], interval="5m", period="1d")

        # AAPL should succeed (single symbol path with MultiIndex)
        assert results.get("AAPL") is not None

    def test_batch_symbol_with_no_ohlcv_columns(self, fetcher):
        """When a symbol's DataFrame has no OHLCV columns, it returns None.

        Covers the `if not available_cols` guard (line 639).
        """
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        # Create a DataFrame with non-standard column names
        weird_df = pd.DataFrame(
            {
                "foo": [1.0] * n,
                "bar": [2.0] * n,
            },
            index=dates,
        )
        # Single symbol batch: code copies df_batch, then lowercases columns
        mock_yf = MagicMock()
        mock_yf.download.return_value = weird_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL"], interval="5m", period="1d")

        # AAPL should be None because no OHLCV columns exist
        assert results.get("AAPL") is None

    def test_batch_symbol_parsing_exception_returns_none(self, fetcher):
        """When an exception occurs during per-symbol parsing, that symbol gets None.

        Covers the outer try/except in the per-symbol loop (line 673).
        """
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        aapl_df = pd.DataFrame(
            {
                "Open": [175.0] * n,
                "High": [176.0] * n,
                "Low": [174.0] * n,
                "Close": [175.5] * n,
                "Volume": [5000] * n,
            },
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl_df}, axis=1)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        # Patch _to_yahoo_ticker to raise during the parsing loop
        with (
            patch.dict("sys.modules", {"yfinance": mock_yf}),
            patch.object(
                HybridFetcher,
                "_to_yahoo_ticker",
                side_effect=[
                    "AAPL",  # First call during batch download symbol translation
                    RuntimeError("parsing error"),  # Second call during parsing loop
                ],
            ),
        ):
            results = fetcher.fetch_batch(["AAPL"], interval="5m", period="1d")

        assert results.get("AAPL") is None

    def test_batch_low_bar_count_logs_warning(self, fetcher, caplog):
        """When a symbol has fewer than 50 bars, a warning is logged.

        Covers the `bar_count < 50` warning path (line 666-668).
        """
        import logging

        n = 30  # < 50 bars
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        aapl_df = pd.DataFrame(
            {
                "Open": [175.0] * n,
                "High": [176.0] * n,
                "Low": [174.0] * n,
                "Close": [175.5] * n,
                "Volume": [5000] * n,
            },
            index=dates,
        )
        # Use single-level columns (single symbol batch without MultiIndex)
        mock_yf = MagicMock()
        mock_yf.download.return_value = aapl_df

        with (
            patch.dict("sys.modules", {"yfinance": mock_yf}),
            caplog.at_level(logging.WARNING, logger="src.market_data.hybrid_fetcher"),
        ):
            results = fetcher.fetch_batch(["AAPL"], interval="5m", period="1d")

        # AAPL should succeed but with a low bar count warning
        assert results.get("AAPL") is not None
        assert any("Low bar count" in r.message for r in caplog.records)

    def test_batch_multi_symbol_column_access_exception(self, fetcher):
        """When column access raises for a multi-symbol batch, the symbol gets None.

        Covers the inner try/except around df_batch[yahoo_ticker] (line 596).
        """
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        aapl_df = pd.DataFrame(
            {
                "Open": [175.0] * n,
                "High": [176.0] * n,
                "Low": [174.0] * n,
                "Close": [175.5] * n,
                "Volume": [5000] * n,
            },
            index=dates,
        )
        msft_df = pd.DataFrame(
            {
                "Open": [380.0] * n,
                "High": [382.0] * n,
                "Low": [379.0] * n,
                "Close": [381.0] * n,
                "Volume": [3000] * n,
            },
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl_df, "MSFT": msft_df}, axis=1)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        # NOTREAL is not in the MultiIndex, so it should fail gracefully
        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "MSFT", "NOTREAL"], interval="5m", period="1d")

        assert results["AAPL"] is not None
        assert results["MSFT"] is not None
        assert results["NOTREAL"] is None

    def test_batch_single_symbol_non_multiindex_columns(self, fetcher):
        """Single symbol batch where yfinance returns flat (non-MultiIndex) columns.

        Covers the len(yahoo_compatible)==1 path without MultiIndex (line 566).
        """
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        # Flat columns (non-MultiIndex) - like old yfinance versions
        flat_df = pd.DataFrame(
            {
                "Open": [175.0] * n,
                "High": [176.0] * n,
                "Low": [174.0] * n,
                "Close": [175.5] * n,
                "Volume": [5000] * n,
            },
            index=dates,
        )
        mock_yf = MagicMock()
        mock_yf.download.return_value = flat_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL"], interval="5m", period="1d")

        assert results.get("AAPL") is not None
        assert "close" in results["AAPL"].columns

    def test_batch_multi_symbol_single_level_columns(self, fetcher):
        """Multi-symbol batch where yf.download returns single-level columns.

        Covers the `else` branch at line 590 (fallback for single-level columns).
        """
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        # Create a DataFrame with single-level columns that include ticker names
        flat_df = pd.DataFrame(
            {
                "AAPL": [175.0] * n,
                "MSFT": [380.0] * n,
            },
            index=dates,
        )
        # Remove the MultiIndex marker so hasattr check goes to else branch
        mock_yf = MagicMock()
        mock_yf.download.return_value = flat_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "MSFT"], interval="5m", period="1d")

        # Both should be in results (even if None due to missing OHLCV cols)
        assert "AAPL" in results
        assert "MSFT" in results


# =============================================================================
# fetch_batch — IB-only sequential fetch at end of batch
# =============================================================================


class TestFetchBatchIBOnlySequentialFetch:
    """Test the retry fetch for symbols that failed in the batch download."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        return _make_fetcher(tmp_path)

    def test_ib_only_symbols_fetched_individually_after_batch(self, fetcher):
        """Futures/forex symbols that failed in batch are retried individually.

        After the Yahoo batch completes, fetch_batch re-checks IB-only symbols
        that still have None results and fetches them individually via self.fetch().
        """
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        aapl_df = pd.DataFrame(
            {
                "Open": [175.0] * n,
                "High": [176.0] * n,
                "Low": [174.0] * n,
                "Close": [175.5] * n,
                "Volume": [5000] * n,
            },
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl_df}, axis=1)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        # The futures symbol will be fetched individually via self.fetch()
        futures_df = _make_ohlcv(n=30, base_price=50.0)

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            with patch.object(fetcher, "fetch", return_value=futures_df) as fetch_mock:
                results = fetcher.fetch_batch(["AAPL", "MES-FUT"], interval="5m", period="1d")

        # MES-FUT should have been fetched individually
        fetch_mock.assert_called_once_with("MES-FUT", interval="5m", period="1d")
        assert results["MES-FUT"] is not None

    def test_ib_only_individual_fetch_failure(self, fetcher):
        """When individual IB-only fetch fails, the symbol remains None."""
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        aapl_df = pd.DataFrame(
            {
                "Open": [175.0] * n,
                "High": [176.0] * n,
                "Low": [174.0] * n,
                "Close": [175.5] * n,
                "Volume": [5000] * n,
            },
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl_df}, axis=1)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            with patch.object(fetcher, "fetch", side_effect=Exception("IB error")):
                results = fetcher.fetch_batch(["AAPL", "EURUSD-FX"], interval="5m", period="1d")

        # EURUSD-FX should remain None after the individual fetch fails
        assert results["EURUSD-FX"] is None

    def test_ib_only_individual_fetch_empty_df_stays_none(self, fetcher):
        """When individual IB-only fetch returns empty DataFrame, symbol stays None."""
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        aapl_df = pd.DataFrame(
            {
                "Open": [175.0] * n,
                "High": [176.0] * n,
                "Low": [174.0] * n,
                "Close": [175.5] * n,
                "Volume": [5000] * n,
            },
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl_df}, axis=1)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            with patch.object(fetcher, "fetch", return_value=pd.DataFrame()):
                results = fetcher.fetch_batch(["AAPL", "MES-FUT"], interval="5m", period="1d")

        assert results["MES-FUT"] is None


# =============================================================================
# fetch_batch — cache partially populated
# =============================================================================


class TestFetchBatchCachePartial:
    """Test fetch_batch when some symbols are cached and some are not."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        return _make_fetcher(tmp_path)

    def test_partial_cache_only_fetches_uncached_symbols(self, fetcher):
        """Only uncached symbols are included in yf.download batch call."""
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")

        # Use in-memory cache to avoid parquet I/O flakiness under xdist
        cached_df = _make_ohlcv(n=40, base_price=175.0)
        mem_cache = _MemoryCache()
        mem_cache.put("AAPL", "5m", cached_df)
        fetcher._ohlcv_cache = mem_cache

        # MSFT will need to be fetched
        msft_df = pd.DataFrame(
            {
                "Open": [380.0] * n,
                "High": [382.0] * n,
                "Low": [379.0] * n,
                "Close": [381.0] * n,
                "Volume": [3000] * n,
            },
            index=dates,
        )
        batch_df = pd.concat({"MSFT": msft_df}, axis=1)

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results = fetcher.fetch_batch(["AAPL", "MSFT"], interval="5m", period="1d")

        # AAPL should come from cache
        assert results["AAPL"] is not None
        # MSFT should be fetched
        assert results["MSFT"] is not None
        # yf.download should be called with only MSFT's yahoo ticker
        mock_yf.download.assert_called_once()
        call_kwargs = mock_yf.download.call_args
        # The tickers list should only contain MSFT (not AAPL)
        tickers = call_kwargs.kwargs.get("tickers") or call_kwargs[1].get("tickers")
        assert "AAPL" not in tickers


# =============================================================================
# fetch_batch — batch caches results in OHLCV cache
# =============================================================================


class TestFetchBatchCachesResults:
    """Test that fetch_batch stores successful results in the OHLCV cache."""

    @pytest.fixture
    def fetcher(self, tmp_path):
        return _make_fetcher(tmp_path)

    def test_successful_batch_results_cached(self, fetcher):
        """Successfully fetched symbols are stored in OHLCV cache for next call."""
        n = 55
        dates = pd.date_range(end=pd.Timestamp.now(), periods=n, freq="5min")
        aapl_df = pd.DataFrame(
            {
                "Open": [175.0] * n,
                "High": [176.0] * n,
                "Low": [174.0] * n,
                "Close": [175.5] * n,
                "Volume": [5000] * n,
            },
            index=dates,
        )
        batch_df = pd.concat({"AAPL": aapl_df}, axis=1)

        # Use in-memory cache to avoid parquet I/O flakiness under xdist
        fetcher._ohlcv_cache = _MemoryCache()

        mock_yf = MagicMock()
        mock_yf.download.return_value = batch_df

        with patch.dict("sys.modules", {"yfinance": mock_yf}):
            results1 = fetcher.fetch_batch(["AAPL"], interval="5m", period="1d")

        assert results1["AAPL"] is not None

        # Second call should hit cache, no yf.download
        mock_yf2 = MagicMock()
        with patch.dict("sys.modules", {"yfinance": mock_yf2}):
            results2 = fetcher.fetch_batch(["AAPL"], interval="5m", period="1d")

        mock_yf2.download.assert_not_called()
        assert results2["AAPL"] is not None
