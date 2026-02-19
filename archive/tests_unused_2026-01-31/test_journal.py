"""
Comprehensive tests for the Trade Journal module.
"""

import json
from datetime import datetime, timedelta

import pytest

from src.journal import (
    JournalEntry,
    Trade,
    TradeJournal,
    TradeSide,
    TradeStats,
    TradeStatus,
)


class TestJournalEntry:
    """Tests for JournalEntry dataclass."""

    def test_create_entry(self):
        """Test creating a journal entry."""
        entry = JournalEntry(
            timestamp=datetime.now(),
            content="Test note",
            entry_type="note",
        )
        assert entry.content == "Test note"
        assert entry.entry_type == "note"

    def test_entry_to_dict(self):
        """Test entry to_dict."""
        entry = JournalEntry(
            timestamp=datetime.now(),
            content="Market reversal signal",
            entry_type="exit_reason",
            metadata={"signal_strength": 0.8},
        )
        d = entry.to_dict()
        assert d["content"] == "Market reversal signal"
        assert d["entry_type"] == "exit_reason"
        assert "signal_strength" in d["metadata"]


class TestTrade:
    """Tests for Trade dataclass."""

    def test_create_trade(self):
        """Test creating a trade."""
        trade = Trade(
            trade_id="T001",
            symbol="AAPL",
            side=TradeSide.LONG,
        )
        assert trade.trade_id == "T001"
        assert trade.symbol == "AAPL"
        assert trade.side == TradeSide.LONG
        assert trade.status == TradeStatus.PENDING

    def test_trade_with_prices(self):
        """Test trade with entry/exit prices."""
        trade = Trade(
            trade_id="T001",
            symbol="AAPL",
            side=TradeSide.LONG,
            entry_price=150.0,
            entry_quantity=100,
            stop_loss=145.0,
            take_profit=160.0,
        )
        assert trade.entry_price == 150.0
        assert trade.stop_loss == 145.0
        assert trade.take_profit == 160.0

    def test_add_journal_entry(self):
        """Test adding journal entries."""
        trade = Trade(trade_id="T001", symbol="AAPL", side=TradeSide.LONG)
        trade.add_journal_entry("Entry signal detected", "entry_reason")
        assert len(trade.journal_entries) == 1
        assert trade.journal_entries[0].content == "Entry signal detected"

    def test_calculate_pnl_long_win(self):
        """Test P&L calculation for winning long trade."""
        trade = Trade(
            trade_id="T001",
            symbol="AAPL",
            side=TradeSide.LONG,
            entry_price=100.0,
            entry_quantity=100,
            exit_price=110.0,
            exit_quantity=100,
            status=TradeStatus.CLOSED,
        )
        pnl = trade.calculate_pnl()
        assert pnl == 1000.0  # (110-100) * 100

    def test_calculate_pnl_long_loss(self):
        """Test P&L calculation for losing long trade."""
        trade = Trade(
            trade_id="T001",
            symbol="AAPL",
            side=TradeSide.LONG,
            entry_price=100.0,
            entry_quantity=100,
            exit_price=95.0,
            exit_quantity=100,
            status=TradeStatus.CLOSED,
        )
        pnl = trade.calculate_pnl()
        assert pnl == -500.0

    def test_calculate_pnl_short_win(self):
        """Test P&L calculation for winning short trade."""
        trade = Trade(
            trade_id="T001",
            symbol="AAPL",
            side=TradeSide.SHORT,
            entry_price=100.0,
            entry_quantity=100,
            exit_price=90.0,
            exit_quantity=100,
            status=TradeStatus.CLOSED,
        )
        pnl = trade.calculate_pnl()
        assert pnl == 1000.0

    def test_calculate_pnl_with_commission(self):
        """Test P&L with commission."""
        trade = Trade(
            trade_id="T001",
            symbol="AAPL",
            side=TradeSide.LONG,
            entry_price=100.0,
            entry_quantity=100,
            exit_price=110.0,
            exit_quantity=100,
            commission=20.0,
            slippage=5.0,
            status=TradeStatus.CLOSED,
        )
        pnl = trade.calculate_pnl()
        assert pnl == 975.0  # 1000 - 20 - 5

    def test_duration(self):
        """Test trade duration calculation."""
        trade = Trade(
            trade_id="T001",
            symbol="AAPL",
            side=TradeSide.LONG,
            entry_time=datetime(2024, 1, 1, 10, 0, 0),
            exit_time=datetime(2024, 1, 1, 14, 30, 0),
        )
        duration = trade.duration()
        assert duration == timedelta(hours=4, minutes=30)

    def test_is_winner(self):
        """Test is_winner method."""
        trade = Trade(
            trade_id="T001",
            symbol="AAPL",
            side=TradeSide.LONG,
            pnl=100.0,
        )
        assert trade.is_winner() is True

        trade.pnl = -50.0
        assert trade.is_winner() is False

    def test_risk_reward_achieved(self):
        """Test risk/reward calculation."""
        trade = Trade(
            trade_id="T001",
            symbol="AAPL",
            side=TradeSide.LONG,
            entry_price=100.0,
            exit_price=110.0,
            stop_loss=95.0,
        )
        rr = trade.risk_reward_achieved()
        assert rr == pytest.approx(2.0)  # 10 reward / 5 risk

    def test_to_dict(self):
        """Test trade to_dict."""
        trade = Trade(
            trade_id="T001",
            symbol="AAPL",
            side=TradeSide.LONG,
            status=TradeStatus.CLOSED,
            entry_price=100.0,
            exit_price=110.0,
            pnl=1000.0,
        )
        d = trade.to_dict()
        assert d["trade_id"] == "T001"
        assert d["symbol"] == "AAPL"
        assert d["side"] == "long"
        assert d["status"] == "closed"


class TestTradeStats:
    """Tests for TradeStats dataclass."""

    def test_default_stats(self):
        """Test default stats values."""
        stats = TradeStats()
        assert stats.total_trades == 0
        assert stats.win_rate == 0.0
        assert stats.profit_factor == 0.0

    def test_stats_to_dict(self):
        """Test stats to_dict."""
        stats = TradeStats(
            total_trades=100,
            winning_trades=60,
            win_rate=0.6,
            total_pnl=5000.0,
        )
        d = stats.to_dict()
        assert d["total_trades"] == 100
        assert d["win_rate"] == 0.6


class TestTradeJournalCreation:
    """Tests for TradeJournal creation."""

    def test_create_default(self):
        """Test creating with defaults."""
        journal = TradeJournal()
        assert journal.initial_capital == 100000.0
        assert journal.current_capital == 100000.0

    def test_create_with_capital(self):
        """Test creating with custom capital."""
        journal = TradeJournal(initial_capital=50000.0)
        assert journal.initial_capital == 50000.0


class TestTradeCreation:
    """Tests for creating trades."""

    @pytest.fixture
    def journal(self):
        return TradeJournal(initial_capital=100000.0)

    def test_create_trade(self, journal):
        """Test creating a basic trade."""
        trade = journal.create_trade(
            symbol="AAPL",
            side=TradeSide.LONG,
        )
        assert trade.symbol == "AAPL"
        assert trade.side == TradeSide.LONG
        assert trade.status == TradeStatus.PENDING

    def test_create_trade_with_details(self, journal):
        """Test creating trade with full details."""
        trade = journal.create_trade(
            symbol="MSFT",
            side=TradeSide.SHORT,
            entry_price=380.0,
            entry_quantity=50,
            stop_loss=390.0,
            take_profit=360.0,
            strategy="momentum",
            entry_reason="RSI overbought",
            tags=["tech", "short"],
        )
        assert trade.entry_price == 380.0
        assert trade.strategy == "momentum"
        assert "tech" in trade.tags

    def test_create_trade_generates_id(self, journal):
        """Test trade ID generation."""
        trade1 = journal.create_trade(symbol="AAPL", side=TradeSide.LONG)
        trade2 = journal.create_trade(symbol="MSFT", side=TradeSide.LONG)
        assert trade1.trade_id != trade2.trade_id

    def test_create_trade_custom_id(self, journal):
        """Test custom trade ID."""
        trade = journal.create_trade(
            symbol="AAPL",
            side=TradeSide.LONG,
            trade_id="CUSTOM001",
        )
        assert trade.trade_id == "CUSTOM001"

    def test_duplicate_id_raises(self, journal):
        """Test duplicate ID raises error."""
        journal.create_trade(symbol="AAPL", side=TradeSide.LONG, trade_id="T001")
        with pytest.raises(ValueError, match="already exists"):
            journal.create_trade(symbol="MSFT", side=TradeSide.LONG, trade_id="T001")


class TestTradeLifecycle:
    """Tests for trade lifecycle (pending -> open -> closed)."""

    @pytest.fixture
    def journal(self):
        return TradeJournal(initial_capital=100000.0)

    def test_open_trade(self, journal):
        """Test opening a trade."""
        trade = journal.create_trade(symbol="AAPL", side=TradeSide.LONG)
        opened = journal.open_trade(
            trade.trade_id,
            entry_price=150.0,
            entry_quantity=100,
        )
        assert opened.status == TradeStatus.OPEN
        assert opened.entry_price == 150.0

    def test_close_trade(self, journal):
        """Test closing a trade."""
        trade = journal.create_trade(
            symbol="AAPL",
            side=TradeSide.LONG,
            entry_price=150.0,
            entry_quantity=100,
        )
        journal.open_trade(trade.trade_id)
        closed = journal.close_trade(
            trade.trade_id,
            exit_price=160.0,
        )
        assert closed.status == TradeStatus.CLOSED
        assert closed.pnl == 1000.0  # (160-150) * 100

    def test_close_updates_capital(self, journal):
        """Test closing trade updates capital."""
        trade = journal.create_trade(
            symbol="AAPL",
            side=TradeSide.LONG,
            entry_price=100.0,
            entry_quantity=100,
        )
        journal.open_trade(trade.trade_id)
        journal.close_trade(trade.trade_id, exit_price=110.0)
        assert journal.current_capital == 101000.0

    def test_cancel_trade(self, journal):
        """Test cancelling a trade."""
        trade = journal.create_trade(symbol="AAPL", side=TradeSide.LONG)
        cancelled = journal.cancel_trade(trade.trade_id, "Market moved")
        assert cancelled.status == TradeStatus.CANCELLED

    def test_open_nonexistent_raises(self, journal):
        """Test opening nonexistent trade raises error."""
        with pytest.raises(ValueError, match="not found"):
            journal.open_trade("NONEXISTENT")

    def test_close_pending_raises(self, journal):
        """Test closing pending trade raises error."""
        trade = journal.create_trade(symbol="AAPL", side=TradeSide.LONG)
        with pytest.raises(ValueError, match="not open"):
            journal.close_trade(trade.trade_id, exit_price=100.0)


class TestTradeQueries:
    """Tests for querying trades."""

    @pytest.fixture
    def journal(self):
        journal = TradeJournal()
        # Create various trades
        for i in range(10):
            trade = journal.create_trade(
                symbol="AAPL" if i % 2 == 0 else "MSFT",
                side=TradeSide.LONG if i % 3 == 0 else TradeSide.SHORT,
                strategy="momentum" if i < 5 else "mean_reversion",
                tags=["tech"] if i < 7 else ["finance"],
                entry_price=100.0,
                entry_quantity=100,
            )
            journal.open_trade(trade.trade_id)
            if i < 8:
                journal.close_trade(
                    trade.trade_id,
                    exit_price=110.0 if i % 2 == 0 else 95.0,
                )
        return journal

    def test_get_trade(self, journal):
        """Test getting a single trade."""
        trade = journal.get_trade("T000001")
        assert trade is not None

    def test_get_nonexistent_trade(self, journal):
        """Test getting nonexistent trade."""
        trade = journal.get_trade("NONEXISTENT")
        assert trade is None

    def test_get_trades_by_status(self, journal):
        """Test getting trades by status."""
        closed = journal.get_trades(status=TradeStatus.CLOSED)
        assert len(closed) == 8
        for trade in closed:
            assert trade.status == TradeStatus.CLOSED

    def test_get_trades_by_symbol(self, journal):
        """Test getting trades by symbol."""
        aapl = journal.get_trades(symbol="AAPL")
        for trade in aapl:
            assert trade.symbol == "AAPL"

    def test_get_trades_by_strategy(self, journal):
        """Test getting trades by strategy."""
        momentum = journal.get_trades(strategy="momentum")
        for trade in momentum:
            assert trade.strategy == "momentum"

    def test_get_trades_by_tag(self, journal):
        """Test getting trades by tag."""
        tech = journal.get_trades(tags=["tech"])
        for trade in tech:
            assert "tech" in trade.tags

    def test_get_open_trades(self, journal):
        """Test getting open trades."""
        open_trades = journal.get_open_trades()
        assert len(open_trades) == 2


class TestStatistics:
    """Tests for statistics calculation."""

    @pytest.fixture
    def journal(self):
        journal = TradeJournal(initial_capital=100000.0)
        # Create winning and losing trades
        for i in range(20):
            trade = journal.create_trade(
                symbol="AAPL",
                side=TradeSide.LONG,
                entry_price=100.0,
                entry_quantity=100,
            )
            journal.open_trade(trade.trade_id, entry_time=datetime.now())
            # 12 winners, 8 losers
            if i < 12:
                journal.close_trade(
                    trade.trade_id, exit_price=110.0, exit_time=datetime.now()
                )
            else:
                journal.close_trade(
                    trade.trade_id, exit_price=95.0, exit_time=datetime.now()
                )
        return journal

    def test_calculate_stats(self, journal):
        """Test basic stats calculation."""
        stats = journal.calculate_stats()
        assert stats.total_trades == 20
        assert stats.winning_trades == 12
        assert stats.losing_trades == 8

    def test_win_rate(self, journal):
        """Test win rate calculation."""
        stats = journal.calculate_stats()
        assert stats.win_rate == pytest.approx(0.6)

    def test_profit_factor(self, journal):
        """Test profit factor calculation."""
        stats = journal.calculate_stats()
        # Gross profit: 12 * 1000 = 12000
        # Gross loss: 8 * 500 = 4000
        assert stats.profit_factor == pytest.approx(3.0)

    def test_average_win_loss(self, journal):
        """Test average win/loss calculation."""
        stats = journal.calculate_stats()
        assert stats.avg_win == pytest.approx(1000.0)
        assert stats.avg_loss == pytest.approx(-500.0)

    def test_total_pnl(self, journal):
        """Test total P&L."""
        stats = journal.calculate_stats()
        # 12 * 1000 - 8 * 500 = 8000
        assert stats.total_pnl == pytest.approx(8000.0)

    def test_expectancy(self, journal):
        """Test expectancy calculation."""
        stats = journal.calculate_stats()
        # 0.6 * 1000 + 0.4 * (-500) = 400
        assert stats.expectancy == pytest.approx(400.0)

    def test_payoff_ratio(self, journal):
        """Test payoff ratio."""
        stats = journal.calculate_stats()
        # 1000 / 500 = 2
        assert stats.payoff_ratio == pytest.approx(2.0)


class TestPerformanceAnalysis:
    """Tests for performance analysis by various dimensions."""

    @pytest.fixture
    def journal(self):
        journal = TradeJournal()
        # Create trades with different symbols, strategies, times
        symbols = ["AAPL", "MSFT", "GOOGL"]
        strategies = ["momentum", "mean_reversion"]

        for i in range(30):
            trade = journal.create_trade(
                symbol=symbols[i % 3],
                side=TradeSide.LONG,
                strategy=strategies[i % 2],
                tags=["tech"] if i < 20 else ["other"],
                entry_price=100.0,
                entry_quantity=100,
            )
            entry_time = datetime(2024, 1, 1 + i % 5, 9 + i % 8, 0)
            journal.open_trade(trade.trade_id, entry_time=entry_time)
            journal.close_trade(
                trade.trade_id,
                exit_price=110.0 if i % 3 == 0 else 95.0,
                exit_time=entry_time + timedelta(hours=2),
            )
        return journal

    def test_performance_by_symbol(self, journal):
        """Test performance by symbol."""
        by_symbol = journal.get_performance_by_symbol()
        assert "AAPL" in by_symbol
        assert "MSFT" in by_symbol
        assert "GOOGL" in by_symbol

    def test_performance_by_strategy(self, journal):
        """Test performance by strategy."""
        by_strategy = journal.get_performance_by_strategy()
        assert "momentum" in by_strategy
        assert "mean_reversion" in by_strategy

    def test_performance_by_day(self, journal):
        """Test performance by day of week."""
        by_day = journal.get_performance_by_day_of_week()
        assert len(by_day) > 0

    def test_performance_by_hour(self, journal):
        """Test performance by hour."""
        by_hour = journal.get_performance_by_hour()
        assert len(by_hour) > 0

    def test_performance_by_tag(self, journal):
        """Test performance by tag."""
        by_tag = journal.get_performance_by_tag()
        assert "tech" in by_tag


class TestEquityCurve:
    """Tests for equity curve tracking."""

    @pytest.fixture
    def journal(self):
        journal = TradeJournal(initial_capital=100000.0)
        for i in range(5):
            trade = journal.create_trade(
                symbol="AAPL",
                side=TradeSide.LONG,
                entry_price=100.0,
                entry_quantity=100,
            )
            journal.open_trade(trade.trade_id)
            journal.close_trade(trade.trade_id, exit_price=110.0 if i < 3 else 95.0)
        return journal

    def test_equity_curve_tracked(self, journal):
        """Test equity curve is tracked."""
        curve = journal.get_equity_curve()
        assert len(curve) > 1
        # Should start at initial capital
        assert curve[0][1] == 100000.0

    def test_daily_pnl_tracked(self, journal):
        """Test daily P&L is tracked."""
        daily = journal.get_daily_pnl()
        assert len(daily) > 0


class TestCallbacks:
    """Tests for callback functionality."""

    @pytest.fixture
    def journal(self):
        return TradeJournal()

    def test_callback_on_create(self, journal):
        """Test callback on trade creation."""
        events = []
        journal.add_callback(lambda e, t: events.append((e, t)))

        journal.create_trade(symbol="AAPL", side=TradeSide.LONG)

        assert len(events) == 1
        assert events[0][0] == "created"

    def test_callback_on_open(self, journal):
        """Test callback on trade open."""
        events = []
        journal.add_callback(lambda e, t: events.append((e, t)))

        trade = journal.create_trade(
            symbol="AAPL",
            side=TradeSide.LONG,
            entry_price=100.0,
            entry_quantity=100,
        )
        journal.open_trade(trade.trade_id)

        assert len([e for e in events if e[0] == "opened"]) == 1

    def test_callback_on_close(self, journal):
        """Test callback on trade close."""
        events = []
        journal.add_callback(lambda e, t: events.append((e, t)))

        trade = journal.create_trade(
            symbol="AAPL",
            side=TradeSide.LONG,
            entry_price=100.0,
            entry_quantity=100,
        )
        journal.open_trade(trade.trade_id)
        journal.close_trade(trade.trade_id, exit_price=110.0)

        assert len([e for e in events if e[0] == "closed"]) == 1

    def test_remove_callback(self, journal):
        """Test removing callback."""
        events = []

        def callback(e, t):
            return events.append((e, t))

        journal.add_callback(callback)
        journal.remove_callback(callback)

        journal.create_trade(symbol="AAPL", side=TradeSide.LONG)
        assert len(events) == 0


class TestExport:
    """Tests for trade export."""

    @pytest.fixture
    def journal(self):
        journal = TradeJournal()
        for _i in range(3):
            trade = journal.create_trade(
                symbol="AAPL",
                side=TradeSide.LONG,
                entry_price=100.0,
                entry_quantity=100,
                strategy="test",
            )
            journal.open_trade(trade.trade_id)
            journal.close_trade(trade.trade_id, exit_price=110.0)
        return journal

    def test_export_json(self, journal):
        """Test JSON export."""
        exported = journal.export_trades(format="json")
        data = json.loads(exported)
        assert len(data) == 3
        assert data[0]["symbol"] == "AAPL"

    def test_export_csv(self, journal):
        """Test CSV export."""
        exported = journal.export_trades(format="csv")
        lines = exported.split("\n")
        assert len(lines) == 4  # Header + 3 trades
        assert "trade_id" in lines[0]

    def test_export_invalid_format(self, journal):
        """Test invalid export format."""
        with pytest.raises(ValueError, match="Unknown format"):
            journal.export_trades(format="xml")


class TestToDict:
    """Tests for to_dict serialization."""

    @pytest.fixture
    def journal(self):
        journal = TradeJournal(initial_capital=100000.0)
        trade = journal.create_trade(
            symbol="AAPL",
            side=TradeSide.LONG,
            entry_price=100.0,
            entry_quantity=100,
        )
        journal.open_trade(trade.trade_id)
        journal.close_trade(trade.trade_id, exit_price=110.0)
        return journal

    def test_to_dict(self, journal):
        """Test journal to_dict."""
        d = journal.to_dict()
        assert d["initial_capital"] == 100000.0
        assert d["total_trades"] == 1
        assert d["closed_trades"] == 1
        assert "win_rate" in d


class TestUpdateTrade:
    """Tests for updating trades."""

    @pytest.fixture
    def journal(self):
        journal = TradeJournal()
        trade = journal.create_trade(
            symbol="AAPL",
            side=TradeSide.LONG,
            stop_loss=95.0,
        )
        journal.open_trade(trade.trade_id, entry_price=100.0, entry_quantity=100)
        return journal, trade.trade_id

    def test_update_stop_loss(self, journal):
        """Test updating stop loss."""
        j, trade_id = journal
        updated = j.update_trade(trade_id, stop_loss=96.0)
        assert updated.stop_loss == 96.0

    def test_update_take_profit(self, journal):
        """Test updating take profit."""
        j, trade_id = journal
        updated = j.update_trade(trade_id, take_profit=115.0)
        assert updated.take_profit == 115.0

    def test_add_tags(self, journal):
        """Test adding tags."""
        j, trade_id = journal
        updated = j.update_trade(trade_id, tags=["trailing_stop", "breakout"])
        assert "trailing_stop" in updated.tags


class TestThreadSafety:
    """Tests for thread safety."""

    def test_concurrent_trade_creation(self):
        """Test concurrent trade creation."""
        import threading

        journal = TradeJournal()
        errors = []

        def create_trades(n):
            try:
                for _i in range(50):
                    journal.create_trade(symbol="AAPL", side=TradeSide.LONG)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=create_trades, args=(i,)) for i in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(errors) == 0


class TestEdgeCases:
    """Tests for edge cases."""

    def test_empty_stats(self):
        """Test stats with no trades."""
        journal = TradeJournal()
        stats = journal.calculate_stats()
        assert stats.total_trades == 0
        assert stats.win_rate == 0.0

    def test_all_winners(self):
        """Test stats with all winning trades."""
        journal = TradeJournal()
        for _i in range(5):
            trade = journal.create_trade(
                symbol="AAPL",
                side=TradeSide.LONG,
                entry_price=100.0,
                entry_quantity=100,
            )
            journal.open_trade(trade.trade_id)
            journal.close_trade(trade.trade_id, exit_price=110.0)

        stats = journal.calculate_stats()
        assert stats.win_rate == 1.0
        assert stats.losing_trades == 0

    def test_all_losers(self):
        """Test stats with all losing trades."""
        journal = TradeJournal()
        for _i in range(5):
            trade = journal.create_trade(
                symbol="AAPL",
                side=TradeSide.LONG,
                entry_price=100.0,
                entry_quantity=100,
            )
            journal.open_trade(trade.trade_id)
            journal.close_trade(trade.trade_id, exit_price=90.0)

        stats = journal.calculate_stats()
        assert stats.win_rate == 0.0
        assert stats.profit_factor == 0.0

    def test_break_even_trades(self):
        """Test break-even trades."""
        journal = TradeJournal()
        trade = journal.create_trade(
            symbol="AAPL",
            side=TradeSide.LONG,
            entry_price=100.0,
            entry_quantity=100,
        )
        journal.open_trade(trade.trade_id)
        journal.close_trade(trade.trade_id, exit_price=100.0)

        stats = journal.calculate_stats()
        assert stats.break_even_trades == 1


class TestIntegration:
    """Integration tests."""

    def test_full_trading_session(self):
        """Test a complete trading session."""
        journal = TradeJournal(initial_capital=100000.0)

        # Morning trades
        for i in range(5):
            trade = journal.create_trade(
                symbol=["AAPL", "MSFT", "GOOGL"][i % 3],
                side=TradeSide.LONG if i % 2 == 0 else TradeSide.SHORT,
                entry_price=100.0 + i * 10,
                entry_quantity=50,
                strategy="momentum",
                entry_reason=f"Signal {i}",
                tags=["morning", "tech"],
            )
            trade.add_journal_entry("Entry confirmation", "entry_reason")
            journal.open_trade(trade.trade_id, entry_time=datetime.now())

        # Check open positions
        open_trades = journal.get_open_trades()
        assert len(open_trades) == 5

        # Close some trades
        for trade in open_trades[:3]:
            journal.close_trade(
                trade.trade_id,
                exit_price=trade.entry_price * 1.05,
                exit_reason="Target hit",
            )

        # Get stats
        stats = journal.calculate_stats()
        assert stats.total_trades == 3

        # Export
        json_export = journal.export_trades(format="json")
        assert len(json.loads(json_export)) == 5

        # Get performance by symbol
        by_symbol = journal.get_performance_by_symbol()
        assert len(by_symbol) > 0

        # Check equity curve
        curve = journal.get_equity_curve()
        assert len(curve) > 1
