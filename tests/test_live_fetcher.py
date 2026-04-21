"""Tests for src/market_data/live_fetcher.py (COV-2, bug prevention #193 era).

Covers the public surface:
- ``LiveMarketFetcher.get_intraday_data / get_daily_data``
- ``get_quote / get_batch_quotes``
- ``get_market_momentum / scan_momentum``
- ``scan_live_market`` utility
- cache eviction (``_enforce_*_cache_limit``)

All yfinance interactions are mocked via ``unittest.mock.patch``. No
network I/O. The fixture ``fetcher_no_cache`` instantiates with a 0s
TTL so cache-hit paths can be exercised deliberately with a fresh
instance per test.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

from src.market_data.live_fetcher import LiveMarketFetcher, MarketQuote, scan_live_market

# =============================================================================
# FIXTURES
# =============================================================================


@pytest.fixture
def fetcher() -> LiveMarketFetcher:
    """Fresh fetcher with default 60s cache."""
    return LiveMarketFetcher(cache_seconds=60)


@pytest.fixture
def fetcher_short_cache() -> LiveMarketFetcher:
    """Fetcher with 0s cache — every call bypasses cache."""
    return LiveMarketFetcher(cache_seconds=0)


def _ohlcv_df(n: int = 30, start: float = 100.0) -> pd.DataFrame:
    """Build a PascalCase OHLCV DataFrame (the raw shape yfinance returns)."""
    rng = np.random.default_rng(42)
    closes = start + rng.normal(0, 1.0, n).cumsum()
    return pd.DataFrame(
        {
            "Open": closes + rng.normal(0, 0.1, n),
            "High": closes + abs(rng.normal(0, 0.3, n)),
            "Low": closes - abs(rng.normal(0, 0.3, n)),
            "Close": closes,
            "Volume": rng.integers(1_000_000, 10_000_000, n),
        },
        index=pd.date_range("2026-01-01", periods=n, freq="5min"),
    )


# =============================================================================
# INIT + CACHE LIMITS
# =============================================================================


class TestInit:
    def test_default_cache_seconds(self) -> None:
        f = LiveMarketFetcher()
        assert f.cache_seconds == 60
        assert f._quote_cache == {}
        assert f._data_cache == {}

    def test_custom_cache_seconds(self) -> None:
        f = LiveMarketFetcher(cache_seconds=30)
        assert f.cache_seconds == 30


class TestCacheLimits:
    def test_quote_cache_evicts_oldest(self, fetcher: LiveMarketFetcher) -> None:
        """When _quote_cache exceeds MAX_QUOTE_CACHE_SIZE, oldest entries drop."""
        now = datetime.now(tz=UTC)
        # Seed 502 entries (2 over the 500 limit) with ascending timestamps
        for i in range(502):
            fetcher._quote_cache[f"SYM{i}"] = (
                now + timedelta(seconds=i),
                MagicMock(spec=MarketQuote),
            )
        fetcher._enforce_quote_cache_limit()
        assert len(fetcher._quote_cache) == 500
        # Oldest (SYM0, SYM1) evicted; newest kept
        assert "SYM0" not in fetcher._quote_cache
        assert "SYM501" in fetcher._quote_cache

    def test_quote_cache_no_op_below_limit(self, fetcher: LiveMarketFetcher) -> None:
        now = datetime.now(tz=UTC)
        for i in range(100):
            fetcher._quote_cache[f"SYM{i}"] = (now, MagicMock(spec=MarketQuote))
        fetcher._enforce_quote_cache_limit()
        assert len(fetcher._quote_cache) == 100

    def test_data_cache_evicts_oldest(self, fetcher: LiveMarketFetcher) -> None:
        now = datetime.now(tz=UTC)
        for i in range(205):
            fetcher._data_cache[f"K{i}"] = (now + timedelta(seconds=i), pd.DataFrame())
        fetcher._enforce_data_cache_limit()
        assert len(fetcher._data_cache) == 200
        assert "K0" not in fetcher._data_cache
        assert "K204" in fetcher._data_cache


# =============================================================================
# GET_INTRADAY_DATA
# =============================================================================


class TestGetIntradayData:
    def test_returns_normalized_ohlcv(self, fetcher: LiveMarketFetcher) -> None:
        ticker = MagicMock()
        ticker.history.return_value = _ohlcv_df(30)
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=ticker):
            df = fetcher.get_intraday_data("AAPL", interval="5m", days=5)
        assert list(df.columns) == ["open", "high", "low", "close", "volume"]
        assert len(df) == 30
        assert (df["close"] > 0).all()

    def test_cache_hit_skips_yfinance(self, fetcher: LiveMarketFetcher) -> None:
        """Second call within cache_seconds must not call yfinance again."""
        ticker = MagicMock()
        ticker.history.return_value = _ohlcv_df(10)
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=ticker) as mock_ticker:
            fetcher.get_intraday_data("AAPL", interval="5m", days=5)
            fetcher.get_intraday_data("AAPL", interval="5m", days=5)
        assert mock_ticker.call_count == 1  # yfinance only called once

    def test_cache_miss_after_ttl(self, fetcher_short_cache: LiveMarketFetcher) -> None:
        ticker = MagicMock()
        ticker.history.return_value = _ohlcv_df(10)
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=ticker) as mock_ticker:
            fetcher_short_cache.get_intraday_data("AAPL", interval="5m", days=5)
            fetcher_short_cache.get_intraday_data("AAPL", interval="5m", days=5)
        assert mock_ticker.call_count == 2

    def test_1m_interval_capped_to_7d(self, fetcher: LiveMarketFetcher) -> None:
        """period must be clamped to <=7d for 1m/2m intervals (yfinance limit)."""
        ticker = MagicMock()
        ticker.history.return_value = _ohlcv_df(10)
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=ticker):
            fetcher.get_intraday_data("AAPL", interval="1m", days=30)
        # ticker.history called with period="7d" (clamped)
        call = ticker.history.call_args
        assert call.kwargs["period"] == "7d"

    def test_5m_interval_capped_to_60d(self, fetcher: LiveMarketFetcher) -> None:
        ticker = MagicMock()
        ticker.history.return_value = _ohlcv_df(10)
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=ticker):
            fetcher.get_intraday_data("AAPL", interval="5m", days=365)
        assert ticker.history.call_args.kwargs["period"] == "60d"

    def test_daily_interval_uses_raw_days(self, fetcher: LiveMarketFetcher) -> None:
        ticker = MagicMock()
        ticker.history.return_value = _ohlcv_df(10)
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=ticker):
            fetcher.get_intraday_data("AAPL", interval="1d", days=252)
        assert ticker.history.call_args.kwargs["period"] == "252d"

    def test_empty_dataframe_returns_empty(self, fetcher: LiveMarketFetcher) -> None:
        ticker = MagicMock()
        ticker.history.return_value = pd.DataFrame()
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=ticker):
            df = fetcher.get_intraday_data("XXXXX", interval="5m")
        assert df.empty

    def test_none_returned_handles_gracefully(self, fetcher: LiveMarketFetcher) -> None:
        """run_with_timeout may return None on timeout — should degrade to empty."""
        with patch("src.market_data.live_fetcher.run_with_timeout", return_value=None):
            df = fetcher.get_intraday_data("AAPL", interval="5m")
        assert df.empty

    def test_exception_returns_empty(self, fetcher: LiveMarketFetcher) -> None:
        with patch(
            "src.market_data.live_fetcher.yf.Ticker",
            side_effect=RuntimeError("network down"),
        ):
            df = fetcher.get_intraday_data("AAPL", interval="5m")
        assert df.empty

    def test_drops_zero_and_nan_close(self, fetcher: LiveMarketFetcher) -> None:
        """M20 guard: zero/negative/NaN close rows must be dropped."""
        df = _ohlcv_df(10)
        df.iloc[0, df.columns.get_loc("Close")] = 0.0
        df.iloc[1, df.columns.get_loc("Close")] = np.nan
        df.iloc[2, df.columns.get_loc("Close")] = -5.0
        ticker = MagicMock()
        ticker.history.return_value = df
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=ticker):
            out = fetcher.get_intraday_data("AAPL", interval="5m")
        assert len(out) == 7  # 3 bad rows removed
        assert (out["close"] > 0).all()


class TestGetDailyData:
    def test_delegates_to_intraday(self, fetcher: LiveMarketFetcher) -> None:
        ticker = MagicMock()
        ticker.history.return_value = _ohlcv_df(10)
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=ticker):
            fetcher.get_daily_data("AAPL", days=100)
        assert ticker.history.call_args.kwargs["interval"] == "1d"
        assert ticker.history.call_args.kwargs["period"] == "100d"


# =============================================================================
# GET_QUOTE
# =============================================================================


def _quote_ticker(
    *, last_price: float = 150.0, bid: float = 149.9, ask: float = 150.1
) -> MagicMock:
    """Build a MagicMock yf.Ticker with fast_info + 2-day history."""
    ticker = MagicMock()
    info = MagicMock()
    info.last_price = last_price
    info.average_volume = 5_000_000
    info.bid = bid
    info.ask = ask
    ticker.fast_info = info
    # 2-day daily hist
    hist = pd.DataFrame(
        {
            "Open": [148.0, 150.0],
            "High": [151.0, 151.5],
            "Low": [147.5, 149.5],
            "Close": [149.0, last_price],
            "Volume": [4_000_000, 5_500_000],
        },
        index=pd.date_range("2026-01-01", periods=2, freq="1D"),
    )
    ticker.history.return_value = hist
    return ticker


class TestGetQuote:
    def test_returns_populated_quote(self, fetcher: LiveMarketFetcher) -> None:
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=_quote_ticker()):
            q = fetcher.get_quote("AAPL")
        assert q is not None
        assert q.symbol == "AAPL"
        assert q.price == 150.0
        assert q.prev_close == 149.0
        assert q.change == pytest.approx(1.0)
        assert q.change_pct == pytest.approx(0.671, abs=0.01)
        assert q.spread_pct > 0

    def test_cache_hit_skips_yfinance(self, fetcher: LiveMarketFetcher) -> None:
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=_quote_ticker()) as mt:
            fetcher.get_quote("AAPL")
            fetcher.get_quote("AAPL")
        assert mt.call_count == 1

    def test_empty_history_returns_none(self, fetcher: LiveMarketFetcher) -> None:
        ticker = MagicMock()
        ticker.history.return_value = pd.DataFrame()
        ticker.fast_info = MagicMock(last_price=150.0)
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=ticker):
            assert fetcher.get_quote("XXX") is None

    def test_zero_prev_close_returns_none(self, fetcher: LiveMarketFetcher) -> None:
        """F023: prev_close <= 0 or NaN must not produce a quote."""
        ticker = MagicMock()
        hist = pd.DataFrame(
            {
                "Open": [0.0, 150.0],
                "High": [0.0, 151.0],
                "Low": [0.0, 149.0],
                "Close": [0.0, 150.0],
                "Volume": [0, 1000],
            },
            index=pd.date_range("2026-01-01", periods=2, freq="1D"),
        )
        ticker.history.return_value = hist
        info = MagicMock()
        info.last_price = 150.0
        info.average_volume = 1000
        ticker.fast_info = info
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=ticker):
            assert fetcher.get_quote("AAPL") is None

    def test_nan_prev_close_returns_none(self, fetcher: LiveMarketFetcher) -> None:
        ticker = MagicMock()
        hist = pd.DataFrame(
            {
                "Open": [np.nan, 150.0],
                "High": [np.nan, 151.0],
                "Low": [np.nan, 149.0],
                "Close": [np.nan, 150.0],
                "Volume": [0, 1000],
            },
            index=pd.date_range("2026-01-01", periods=2, freq="1D"),
        )
        ticker.history.return_value = hist
        info = MagicMock()
        info.last_price = 150.0
        info.average_volume = 1000
        ticker.fast_info = info
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=ticker):
            assert fetcher.get_quote("AAPL") is None

    def test_no_bid_ask_uses_current_price(self, fetcher: LiveMarketFetcher) -> None:
        ticker = _quote_ticker()
        ticker.fast_info.bid = 0
        ticker.fast_info.ask = 0
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=ticker):
            q = fetcher.get_quote("AAPL")
        assert q is not None
        assert q.bid == q.price
        assert q.ask == q.price
        assert q.spread_pct == 0.0  # Not calculated when bid/ask fall back to price

    def test_exception_returns_none(self, fetcher: LiveMarketFetcher) -> None:
        with patch(
            "src.market_data.live_fetcher.yf.Ticker",
            side_effect=RuntimeError("boom"),
        ):
            assert fetcher.get_quote("AAPL") is None

    def test_none_history_returns_none(self, fetcher: LiveMarketFetcher) -> None:
        with patch("src.market_data.live_fetcher.run_with_timeout", return_value=None):
            assert fetcher.get_quote("AAPL") is None


class TestGetBatchQuotes:
    def test_returns_dict_only_for_successful(self, fetcher: LiveMarketFetcher) -> None:
        """Symbols that return None are silently dropped from the batch result."""
        call_count = {"n": 0}

        def side_effect(sym: str) -> MagicMock:
            call_count["n"] += 1
            # AAPL succeeds, BAD returns empty history
            ticker = _quote_ticker() if sym == "AAPL" else MagicMock()
            if sym != "AAPL":
                ticker.history.return_value = pd.DataFrame()
                ticker.fast_info = MagicMock(last_price=150.0)
            return ticker

        with patch("src.market_data.live_fetcher.yf.Ticker", side_effect=side_effect):
            out = fetcher.get_batch_quotes(["AAPL", "BAD"])
        assert "AAPL" in out
        assert "BAD" not in out

    def test_empty_list(self, fetcher: LiveMarketFetcher) -> None:
        assert fetcher.get_batch_quotes([]) == {}


# =============================================================================
# GET_MARKET_MOMENTUM
# =============================================================================


class TestGetMarketMomentum:
    def test_insufficient_data_returns_error(self, fetcher: LiveMarketFetcher) -> None:
        ticker = MagicMock()
        ticker.history.return_value = _ohlcv_df(5)  # Only 5 bars, lookback=20
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=ticker):
            result = fetcher.get_market_momentum("AAPL", lookback=20)
        assert result == {"error": "Insufficient data"}

    def test_normal_calculation(self, fetcher: LiveMarketFetcher) -> None:
        ticker = MagicMock()
        ticker.history.return_value = _ohlcv_df(50)
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=ticker):
            result = fetcher.get_market_momentum("AAPL", lookback=20)
        assert result["symbol"] == "AAPL"
        assert "momentum_score" in result
        assert result["direction"] in ("BULLISH", "BEARISH", "NEUTRAL")
        assert result["strength"] in ("STRONG", "MODERATE", "WEAK")
        assert 0 <= result["rsi"] <= 100

    def test_rsi_all_gains_returns_100(self, fetcher: LiveMarketFetcher) -> None:
        """avg_loss=0 and avg_gain>0 → RSI=100 (overbought). Focus on RSI only;
        direction depends on momentum_score vs +10 threshold which is edge-sensitive.
        """
        # Monotonically increasing close → all gains, no losses
        df = _ohlcv_df(30)
        df["Close"] = np.arange(100.0, 130.0)
        df["Open"] = df["Close"] - 0.5
        df["High"] = df["Close"] + 0.5
        df["Low"] = df["Close"] - 1.0
        ticker = MagicMock()
        ticker.history.return_value = df
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=ticker):
            result = fetcher.get_market_momentum("AAPL", lookback=20)
        assert result["rsi"] == 100.0

    def test_rsi_no_movement_returns_50(self, fetcher: LiveMarketFetcher) -> None:
        """avg_gain=avg_loss=0 → RSI=50 (no movement)."""
        df = _ohlcv_df(30)
        df["Close"] = 100.0
        df["Open"] = 100.0
        df["High"] = 100.0
        df["Low"] = 100.0
        ticker = MagicMock()
        ticker.history.return_value = df
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=ticker):
            result = fetcher.get_market_momentum("AAPL", lookback=20)
        assert result["rsi"] == 50.0

    def test_zero_volume_avg_defaults_ratio_one(self, fetcher: LiveMarketFetcher) -> None:
        df = _ohlcv_df(30)
        df["Volume"] = 0
        ticker = MagicMock()
        ticker.history.return_value = df
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=ticker):
            result = fetcher.get_market_momentum("AAPL", lookback=20)
        assert result["volume_ratio"] == 1.0


class TestScanMomentum:
    def test_filters_below_min_threshold(self, fetcher: LiveMarketFetcher) -> None:
        """Symbols with |momentum| < min_momentum are dropped."""
        # All-flat data → momentum=0 → below any positive threshold
        df = _ohlcv_df(30)
        df["Close"] = 100.0
        ticker = MagicMock()
        ticker.history.return_value = df
        with patch("src.market_data.live_fetcher.yf.Ticker", return_value=ticker):
            result = fetcher.scan_momentum(["AAPL", "MSFT"], min_momentum=10.0)
        assert result == []

    def test_sorts_by_abs_momentum_desc(self, fetcher: LiveMarketFetcher) -> None:
        """Result ordered by absolute momentum, highest first."""
        with patch.object(fetcher, "get_market_momentum") as m:
            m.side_effect = [
                {"momentum_score": 15.0, "symbol": "A"},
                {"momentum_score": -30.0, "symbol": "B"},
                {"momentum_score": 5.0, "symbol": "C"},  # Dropped, below 10
                {"momentum_score": 20.0, "symbol": "D"},
            ]
            result = fetcher.scan_momentum(["A", "B", "C", "D"], min_momentum=10.0)
        assert [r["symbol"] for r in result] == ["B", "D", "A"]  # |30|, |20|, |15|

    def test_handles_exceptions_gracefully(self, fetcher: LiveMarketFetcher) -> None:
        """Per-symbol exceptions don't abort the scan."""
        with patch.object(fetcher, "get_market_momentum") as m:
            m.side_effect = [
                {"momentum_score": 20.0, "symbol": "A"},
                RuntimeError("transient"),
                {"momentum_score": 15.0, "symbol": "C"},
            ]
            result = fetcher.scan_momentum(["A", "B", "C"], min_momentum=10.0)
        assert len(result) == 2  # A and C survive, B error is swallowed


# =============================================================================
# SCAN_LIVE_MARKET utility
# =============================================================================


class TestScanLiveMarket:
    def test_returns_none_when_no_signals(self, capsys: pytest.CaptureFixture[str]) -> None:
        with patch(
            "src.market_data.live_fetcher.LiveMarketFetcher.scan_momentum",
            return_value=[],
        ):
            out = scan_live_market(symbols=["AAPL"])
        assert out is None
        captured = capsys.readouterr()
        assert "No symbols meet the momentum threshold" in captured.out

    def test_returns_results_and_prints_summary(self, capsys: pytest.CaptureFixture[str]) -> None:
        fake = [
            {
                "symbol": "AAPL",
                "price": 150.0,
                "change_pct": 2.5,
                "momentum_score": 40.0,
                "rsi": 65.0,
                "direction": "BULLISH",
                "strength": "STRONG",
            }
        ]
        with patch(
            "src.market_data.live_fetcher.LiveMarketFetcher.scan_momentum",
            return_value=fake,
        ):
            out = scan_live_market(symbols=["AAPL"], min_momentum=5.0)
        assert out == fake
        captured = capsys.readouterr()
        assert "AAPL" in captured.out
        assert "STRONG BULLISH" in captured.out

    def test_default_symbols_used_when_none(self, capsys: pytest.CaptureFixture[str]) -> None:
        """symbols=None triggers the default ETF/stock list."""
        with patch(
            "src.market_data.live_fetcher.LiveMarketFetcher.scan_momentum",
            return_value=[],
        ) as m:
            scan_live_market(symbols=None)
        called_syms = m.call_args[0][0]
        assert "SPY" in called_syms
        assert "AAPL" in called_syms
