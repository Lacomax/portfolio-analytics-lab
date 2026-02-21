"""Tests for per-symbol auto-blacklist filter."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

from src.core.entry_filters import check_symbol_performance
from src.core.types import PortfolioSnapshot, Trade


def _make_trade(symbol: str, pnl: float, hours_ago: float = 1.0) -> Trade:
    """Create a Trade with the given P&L and exit time."""
    now = datetime.now(tz=UTC)
    entry_price = 100.0
    exit_price = entry_price + pnl
    pnl_pct = (pnl / entry_price) * 100 if entry_price else 0.0
    return Trade(
        symbol=symbol,
        direction="long",
        entry_price=entry_price,
        exit_price=exit_price,
        shares=1.0,
        pnl=pnl,
        pnl_pct=pnl_pct,
        entry_time=now - timedelta(hours=hours_ago + 1),
        exit_time=now - timedelta(hours=hours_ago),
        exit_reason="TRAILING_STOP",
        portfolio="TEST",
        entry_commission=1.0,
    )


def _make_config(
    enabled: bool = True,
    consecutive_losses: int = 4,
    loss_threshold: float = -100.0,
    lookback_trades: int = 20,
    cooldown_hours: float = 168.0,
) -> MagicMock:
    config = MagicMock()
    ab = MagicMock()
    ab.enabled = enabled
    ab.consecutive_losses = consecutive_losses
    ab.loss_threshold = loss_threshold
    ab.lookback_trades = lookback_trades
    ab.cooldown_hours = cooldown_hours
    config.auto_blacklist = ab
    return config


def _make_snapshot(trades: list[Trade]) -> PortfolioSnapshot:
    return PortfolioSnapshot(
        name="TEST",
        equity=10000.0,
        cash=10000.0,
        recent_trades=trades,
        num_positions=0,
    )


class TestCheckSymbolPerformance:
    def test_no_trades_allows_entry(self) -> None:
        config = _make_config()
        snapshot = _make_snapshot([])
        ok, _ = check_symbol_performance("AAPL", snapshot, config)
        assert ok is True

    def test_disabled_allows_entry(self) -> None:
        config = _make_config(enabled=False)
        trades = [_make_trade("AAPL", -50.0) for _ in range(5)]
        snapshot = _make_snapshot(trades)
        ok, _ = check_symbol_performance("AAPL", snapshot, config)
        assert ok is True

    def test_consecutive_losses_blocks(self) -> None:
        config = _make_config(consecutive_losses=4)
        trades = [_make_trade("AAPL", -10.0, hours_ago=i) for i in range(4)]
        snapshot = _make_snapshot(trades)
        ok, reason = check_symbol_performance("AAPL", snapshot, config)
        assert ok is False
        assert "AUTO_BLACKLIST" in reason
        assert "consecutive" in reason.lower()

    def test_win_breaks_consecutive_streak(self) -> None:
        config = _make_config(consecutive_losses=4)
        trades = [
            _make_trade("AAPL", -10.0, hours_ago=4),
            _make_trade("AAPL", -10.0, hours_ago=3),
            _make_trade("AAPL", 5.0, hours_ago=2),  # Win breaks streak
            _make_trade("AAPL", -10.0, hours_ago=1),
        ]
        snapshot = _make_snapshot(trades)
        ok, _ = check_symbol_performance("AAPL", snapshot, config)
        assert ok is True

    def test_cumulative_loss_blocks(self) -> None:
        config = _make_config(consecutive_losses=10, loss_threshold=-100.0)
        # 4 losses of -30 = -120, but only 3 consecutive (win breaks streak)
        trades = [
            _make_trade("AAPL", -30.0, hours_ago=5),
            _make_trade("AAPL", 5.0, hours_ago=4),  # Win breaks consecutive streak
            _make_trade("AAPL", -30.0, hours_ago=3),
            _make_trade("AAPL", -30.0, hours_ago=2),
            _make_trade("AAPL", -30.0, hours_ago=1),
        ]
        snapshot = _make_snapshot(trades)
        ok, reason = check_symbol_performance("AAPL", snapshot, config)
        assert ok is False
        assert "cum loss" in reason.lower()

    def test_different_symbol_not_affected(self) -> None:
        config = _make_config(consecutive_losses=4)
        trades = [_make_trade("AAPL", -10.0, hours_ago=i) for i in range(5)]
        snapshot = _make_snapshot(trades)
        ok, _ = check_symbol_performance("MSFT", snapshot, config)
        assert ok is True

    def test_cooldown_expiry_allows_retry(self) -> None:
        config = _make_config(consecutive_losses=4, cooldown_hours=1.0)
        trades = [_make_trade("AAPL", -10.0, hours_ago=2.0 + i) for i in range(4)]
        snapshot = _make_snapshot(trades)
        ok, _ = check_symbol_performance("AAPL", snapshot, config)
        assert ok is True

    def test_cooldown_active_blocks(self) -> None:
        config = _make_config(consecutive_losses=4, cooldown_hours=24.0)
        trades = [_make_trade("AAPL", -10.0, hours_ago=1.0 + i * 0.1) for i in range(4)]
        snapshot = _make_snapshot(trades)
        ok, _ = check_symbol_performance("AAPL", snapshot, config)
        assert ok is False

    def test_lookback_window(self) -> None:
        config = _make_config(lookback_trades=5, loss_threshold=-100.0)
        old_trades = [_make_trade("AAPL", -30.0, hours_ago=100 + i) for i in range(5)]
        recent_trades = [_make_trade("AAPL", 5.0, hours_ago=i) for i in range(5)]
        snapshot = _make_snapshot(old_trades + recent_trades)
        ok, _ = check_symbol_performance("AAPL", snapshot, config)
        assert ok is True

    def test_breakeven_trade_breaks_streak(self) -> None:
        """A breakeven trade (pnl=0.0) should break the consecutive loss streak."""
        config = _make_config(consecutive_losses=4)
        trades = [
            _make_trade("AAPL", -20.0, hours_ago=5),
            _make_trade("AAPL", -15.0, hours_ago=4),
            _make_trade("AAPL", 0.0, hours_ago=3),  # breakeven breaks streak
            _make_trade("AAPL", -10.0, hours_ago=2),
            _make_trade("AAPL", -10.0, hours_ago=1),  # only 2 consecutive, not 4
        ]
        snapshot = _make_snapshot(trades)
        ok, _ = check_symbol_performance("AAPL", snapshot, config)
        assert ok is True

    def test_mixed_symbols_only_checks_target(self) -> None:
        config = _make_config(consecutive_losses=3)
        trades = [
            _make_trade("AAPL", -10.0, hours_ago=3),
            _make_trade("MSFT", -10.0, hours_ago=2),
            _make_trade("AAPL", -10.0, hours_ago=1),
        ]
        snapshot = _make_snapshot(trades)
        ok, _ = check_symbol_performance("AAPL", snapshot, config)
        assert ok is True
