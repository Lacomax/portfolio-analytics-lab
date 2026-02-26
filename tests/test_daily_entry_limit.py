"""Tests for daily entry limit per portfolio."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

from src.core.entry_filters import check_daily_entry_limit
from src.core.types import PortfolioSnapshot, Position, Trade


def _make_config(max_entries: int | None = 6) -> MagicMock:
    config = MagicMock()
    config.get_max_entries_per_day.return_value = max_entries
    return config


def _make_trade_today(symbol: str = "AAPL") -> Trade:
    now = datetime.now(tz=UTC)
    return Trade(
        symbol=symbol,
        direction="long",
        entry_price=100.0,
        exit_price=105.0,
        shares=10.0,
        pnl=50.0,
        pnl_pct=5.0,
        entry_time=now - timedelta(hours=1),
        exit_time=now,
        exit_reason="TRAILING_STOP",
        portfolio="TEST",
        entry_commission=0.5,
        exit_commission=0.5,
    )


def _make_position_today(symbol: str = "MSFT") -> Position:
    now = datetime.now(tz=UTC)
    return Position(
        symbol=symbol,
        direction="long",
        entry_price=300.0,
        current_price=310.0,
        shares=5.0,
        entry_time=now - timedelta(hours=2),
        stop_loss=290.0,
        target=330.0,
        trailing_stop=295.0,
        atr=5.0,
        portfolio="TEST",
    )


def _make_snapshot(
    trades: list[Trade] | None = None,
    positions: list[Position] | None = None,
) -> PortfolioSnapshot:
    t = trades or []
    p = positions or []
    return PortfolioSnapshot(
        name="TEST",
        equity=10000.0,
        cash=10000.0,
        open_positions=p,
        recent_trades=t,
        open_symbols=[pos.symbol for pos in p],
        num_positions=len(p),
        num_crypto=0,
        num_stocks=0,
        num_us_stocks=0,
        num_international=0,
        num_futures=0,
        num_forex=0,
        num_cfds=0,
    )


class TestCheckDailyEntryLimit:
    def test_no_limit_allows_entry(self) -> None:
        config = _make_config(max_entries=None)
        snapshot = _make_snapshot()
        ok, _ = check_daily_entry_limit(snapshot, config, "SMART")
        assert ok is True

    def test_under_limit_allows_entry(self) -> None:
        config = _make_config(max_entries=6)
        trades = [_make_trade_today(f"SYM{i}") for i in range(3)]
        snapshot = _make_snapshot(trades=trades)
        ok, _ = check_daily_entry_limit(snapshot, config, "SMART")
        assert ok is True

    def test_at_limit_blocks_entry(self) -> None:
        config = _make_config(max_entries=6)
        trades = [_make_trade_today(f"SYM{i}") for i in range(6)]
        snapshot = _make_snapshot(trades=trades)
        ok, reason = check_daily_entry_limit(snapshot, config, "SMART")
        assert ok is False
        assert "DAILY_LIMIT" in reason

    def test_counts_open_positions_entered_today(self) -> None:
        config = _make_config(max_entries=6)
        trades = [_make_trade_today(f"SYM{i}") for i in range(4)]
        positions = [_make_position_today("POS1"), _make_position_today("POS2")]
        snapshot = _make_snapshot(trades=trades, positions=positions)
        ok, reason = check_daily_entry_limit(snapshot, config, "SMART")
        assert ok is False  # 4 trades + 2 positions = 6 >= limit

    def test_yesterday_trades_not_counted(self) -> None:
        config = _make_config(max_entries=6)
        yesterday = datetime.now(tz=UTC) - timedelta(days=1)
        trades = []
        for i in range(10):
            t = _make_trade_today(f"SYM{i}")
            t.entry_time = yesterday
            trades.append(t)
        snapshot = _make_snapshot(trades=trades)
        ok, _ = check_daily_entry_limit(snapshot, config, "SMART")
        assert ok is True

    def test_reason_shows_count(self) -> None:
        config = _make_config(max_entries=3)
        trades = [_make_trade_today(f"SYM{i}") for i in range(5)]
        snapshot = _make_snapshot(trades=trades)
        ok, reason = check_daily_entry_limit(snapshot, config, "SMART")
        assert "5/3" in reason
