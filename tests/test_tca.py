"""
Tests for Transaction Cost Analysis (TCA) module (Sprint 2, v3.42.0).

Covers:
  - calculate_slippage: per-trade slippage, direction-aware, edge cases
  - slippage_by_symbol: grouping by symbol
  - slippage_by_portfolio: grouping by portfolio
  - slippage_by_hour: grouping by hour-of-day
  - implementation_shortfall: total execution cost
"""

from datetime import datetime

from src.analytics.tca import (
    calculate_slippage,
    implementation_shortfall,
    slippage_by_hour,
    slippage_by_portfolio,
    slippage_by_symbol,
)

# =============================================================================
# Helpers
# =============================================================================


def _make_trade(
    symbol: str = "AAPL",
    signal_price: float = 100.0,
    entry_price: float = 100.5,
    shares: float = 10,
    direction: str = "long",
    portfolio: str = "conservative",
    entry_time: str | datetime | None = None,
) -> dict:
    """Create a minimal trade dict for TCA testing."""
    trade = {
        "symbol": symbol,
        "signal_price": signal_price,
        "entry_price": entry_price,
        "shares": shares,
        "direction": direction,
        "portfolio": portfolio,
    }
    if entry_time is not None:
        trade["entry_time"] = entry_time
    return trade


# =============================================================================
# calculate_slippage
# =============================================================================


class TestCalculateSlippage:
    def test_long_positive_slippage(self):
        """Long trade where fill > signal = positive (bad) slippage."""
        trades = [_make_trade(signal_price=100.0, entry_price=100.5, shares=10)]
        result = calculate_slippage(trades)
        assert result["avg_slippage_pct"] > 0
        assert result["num_trades_with_signal_price"] == 1
        # (100.5 - 100) / 100 * 100 = 0.5%
        assert abs(result["avg_slippage_pct"] - 0.5) < 0.01

    def test_long_negative_slippage(self):
        """Long trade where fill < signal = negative (good) slippage."""
        trades = [_make_trade(signal_price=100.0, entry_price=99.5, shares=10)]
        result = calculate_slippage(trades)
        assert result["avg_slippage_pct"] < 0
        # (99.5 - 100) / 100 * 100 = -0.5%
        assert abs(result["avg_slippage_pct"] - (-0.5)) < 0.01

    def test_short_slippage(self):
        """Short trade slippage is direction-aware."""
        trades = [
            _make_trade(
                signal_price=100.0, entry_price=99.5, shares=10, direction="short"
            )
        ]
        result = calculate_slippage(trades)
        # For short: (signal - entry) / signal * 100 = (100 - 99.5) / 100 * 100 = 0.5%
        # Positive = bad for shorts (entered too low = less room to profit)
        assert abs(result["avg_slippage_pct"] - 0.5) < 0.01

    def test_zero_slippage(self):
        """No slippage when signal = entry."""
        trades = [_make_trade(signal_price=100.0, entry_price=100.0)]
        result = calculate_slippage(trades)
        assert result["avg_slippage_pct"] == 0.0

    def test_empty_trades(self):
        """Empty trade list returns zeros."""
        result = calculate_slippage([])
        assert result["avg_slippage_pct"] == 0.0
        assert result["median_slippage_pct"] == 0.0
        assert result["total_slippage_usd"] == 0.0
        assert result["num_trades_with_signal_price"] == 0

    def test_skip_zero_signal_price(self):
        """Trades with signal_price=0 are skipped."""
        trades = [_make_trade(signal_price=0, entry_price=100)]
        result = calculate_slippage(trades)
        assert result["num_trades_with_signal_price"] == 0

    def test_skip_zero_entry_price(self):
        """Trades with entry_price=0 are skipped."""
        trades = [_make_trade(signal_price=100, entry_price=0)]
        result = calculate_slippage(trades)
        assert result["num_trades_with_signal_price"] == 0

    def test_multiple_trades_average(self):
        """Average slippage across multiple trades."""
        trades = [
            _make_trade(signal_price=100.0, entry_price=101.0, shares=10),  # +1%
            _make_trade(signal_price=50.0, entry_price=50.0, shares=20),  # 0%
        ]
        result = calculate_slippage(trades)
        assert result["num_trades_with_signal_price"] == 2
        assert abs(result["avg_slippage_pct"] - 0.5) < 0.01  # (1.0 + 0.0) / 2

    def test_total_slippage_usd(self):
        """Total slippage in USD is correct."""
        trades = [_make_trade(signal_price=100.0, entry_price=100.5, shares=10)]
        result = calculate_slippage(trades)
        # (100.5 - 100.0) * 10 = $5.00
        assert result["total_slippage_usd"] == 5.0

    def test_median_single_trade(self):
        """Median with single trade = that trade's slippage."""
        trades = [_make_trade(signal_price=100.0, entry_price=100.5)]
        result = calculate_slippage(trades)
        assert result["median_slippage_pct"] == result["avg_slippage_pct"]

    def test_median_even_trades(self):
        """Median with even number of trades averages middle two."""
        trades = [
            _make_trade(signal_price=100.0, entry_price=100.0),  # 0%
            _make_trade(signal_price=100.0, entry_price=101.0),  # 1%
        ]
        result = calculate_slippage(trades)
        assert abs(result["median_slippage_pct"] - 0.5) < 0.01

    def test_works_with_trade_objects(self):
        """Works with objects that have attributes (not just dicts)."""
        from src.core.types import Trade

        trade = Trade(
            symbol="AAPL",
            entry_price=100.5,
            exit_price=105.0,
            shares=10,
            direction="long",
            portfolio="conservative",
            signal_price=100.0,
            pnl=45.0,
            pnl_pct=4.48,
            exit_reason="target",
        )
        result = calculate_slippage([trade])
        assert result["num_trades_with_signal_price"] == 1
        assert result["avg_slippage_pct"] > 0


# =============================================================================
# slippage_by_symbol
# =============================================================================


class TestSlippageBySymbol:
    def test_single_symbol(self):
        """Single symbol grouping."""
        trades = [_make_trade(symbol="AAPL", signal_price=100, entry_price=100.5)]
        result = slippage_by_symbol(trades)
        assert "AAPL" in result
        assert result["AAPL"]["count"] == 1

    def test_multiple_symbols(self):
        """Multiple symbols are grouped separately."""
        trades = [
            _make_trade(symbol="AAPL", signal_price=100, entry_price=100.5),
            _make_trade(symbol="GOOGL", signal_price=200, entry_price=201.0),
            _make_trade(symbol="AAPL", signal_price=100, entry_price=99.5),
        ]
        result = slippage_by_symbol(trades)
        assert len(result) == 2
        assert result["AAPL"]["count"] == 2
        assert result["GOOGL"]["count"] == 1

    def test_sorted_by_worst(self):
        """Symbols sorted by absolute slippage (worst first)."""
        trades = [
            _make_trade(symbol="LOW", signal_price=100, entry_price=100.1),  # 0.1%
            _make_trade(symbol="HIGH", signal_price=100, entry_price=102.0),  # 2.0%
        ]
        result = slippage_by_symbol(trades)
        keys = list(result.keys())
        assert keys[0] == "HIGH"  # Worst first

    def test_empty_trades(self):
        """Empty trade list returns empty dict."""
        assert slippage_by_symbol([]) == {}


# =============================================================================
# slippage_by_portfolio
# =============================================================================


class TestSlippageByPortfolio:
    def test_single_portfolio(self):
        """Single portfolio grouping."""
        trades = [_make_trade(portfolio="smart", signal_price=100, entry_price=100.5)]
        result = slippage_by_portfolio(trades)
        assert "smart" in result
        assert result["smart"]["count"] == 1

    def test_multiple_portfolios(self):
        """Multiple portfolios are grouped."""
        trades = [
            _make_trade(portfolio="smart", signal_price=100, entry_price=100.5),
            _make_trade(portfolio="carver", signal_price=200, entry_price=201.0),
        ]
        result = slippage_by_portfolio(trades)
        assert len(result) == 2
        assert "smart" in result
        assert "carver" in result

    def test_empty_trades(self):
        """Empty trade list returns empty dict."""
        assert slippage_by_portfolio([]) == {}


# =============================================================================
# slippage_by_hour
# =============================================================================


class TestSlippageByHour:
    def test_datetime_entry_time(self):
        """Works with datetime objects."""
        trades = [
            _make_trade(
                signal_price=100,
                entry_price=100.5,
                entry_time=datetime(2026, 2, 8, 14, 30),
            )
        ]
        result = slippage_by_hour(trades)
        assert 14 in result
        assert result[14]["count"] == 1

    def test_isoformat_entry_time(self):
        """Works with ISO format strings."""
        trades = [
            _make_trade(
                signal_price=100, entry_price=100.5, entry_time="2026-02-08T09:30:00"
            )
        ]
        result = slippage_by_hour(trades)
        assert 9 in result
        assert result[9]["count"] == 1

    def test_no_entry_time_skipped(self):
        """Trades without entry_time are skipped."""
        trades = [_make_trade(signal_price=100, entry_price=100.5)]
        result = slippage_by_hour(trades)
        assert len(result) == 0

    def test_multiple_hours(self):
        """Trades at different hours are grouped separately."""
        trades = [
            _make_trade(
                signal_price=100,
                entry_price=100.5,
                entry_time=datetime(2026, 2, 8, 9, 0),
            ),
            _make_trade(
                signal_price=100,
                entry_price=101.0,
                entry_time=datetime(2026, 2, 8, 15, 0),
            ),
            _make_trade(
                signal_price=100,
                entry_price=100.2,
                entry_time=datetime(2026, 2, 8, 9, 30),
            ),
        ]
        result = slippage_by_hour(trades)
        assert 9 in result
        assert 15 in result
        assert result[9]["count"] == 2
        assert result[15]["count"] == 1

    def test_sorted_by_hour(self):
        """Hours are sorted numerically."""
        trades = [
            _make_trade(
                signal_price=100,
                entry_price=100.5,
                entry_time=datetime(2026, 2, 8, 15, 0),
            ),
            _make_trade(
                signal_price=100,
                entry_price=100.5,
                entry_time=datetime(2026, 2, 8, 9, 0),
            ),
        ]
        result = slippage_by_hour(trades)
        hours = list(result.keys())
        assert hours == sorted(hours)

    def test_empty_trades(self):
        """Empty trade list returns empty dict."""
        assert slippage_by_hour([]) == {}


# =============================================================================
# implementation_shortfall
# =============================================================================


class TestImplementationShortfall:
    def test_long_positive_shortfall(self):
        """Paid more than signal for longs = positive shortfall."""
        trades = [_make_trade(signal_price=100.0, entry_price=100.5, shares=10)]
        result = implementation_shortfall(trades)
        assert result == 5.0  # (100.5 - 100.0) * 10

    def test_long_negative_shortfall(self):
        """Paid less than signal for longs = negative shortfall (good)."""
        trades = [_make_trade(signal_price=100.0, entry_price=99.5, shares=10)]
        result = implementation_shortfall(trades)
        assert result == -5.0

    def test_zero_shortfall(self):
        """No shortfall when prices match."""
        trades = [_make_trade(signal_price=100.0, entry_price=100.0, shares=10)]
        assert implementation_shortfall(trades) == 0.0

    def test_multiple_trades(self):
        """Sum across multiple trades."""
        trades = [
            _make_trade(signal_price=100.0, entry_price=100.5, shares=10),  # +$5
            _make_trade(signal_price=50.0, entry_price=49.0, shares=20),  # -$20
        ]
        result = implementation_shortfall(trades)
        assert result == -15.0  # 5 + (-20)

    def test_empty_trades(self):
        """Empty trade list returns 0.0."""
        assert implementation_shortfall([]) == 0.0

    def test_skip_invalid(self):
        """Trades with zero signal_price are skipped."""
        trades = [
            _make_trade(signal_price=0, entry_price=100, shares=10),
            _make_trade(signal_price=100, entry_price=100.5, shares=10),
        ]
        result = implementation_shortfall(trades)
        assert result == 5.0  # Only second trade counted
