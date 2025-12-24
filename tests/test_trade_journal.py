"""
Tests for Trade Journal
=======================
Comprehensive tests for trade logging and analysis.
"""

import pytest
import json
import os
import tempfile
from datetime import datetime, timedelta

from src.journal.trade_journal import (
    TradeJournal,
    TradeRecord,
    TradeStats,
    TradeFilter,
    TradeSide,
    TradeStatus
)


@pytest.fixture
def journal():
    """Empty journal fixture"""
    return TradeJournal(initial_capital=100000.0)


@pytest.fixture
def trade():
    """Sample trade record"""
    return TradeRecord(
        trade_id="T000001",
        symbol="AAPL",
        side=TradeSide.LONG,
        entry_price=150.0,
        quantity=100,
        entry_time=datetime.now() - timedelta(hours=2),
        stop_loss=145.0,
        take_profit=165.0,
        strategy="momentum",
        setup_type="breakout"
    )


@pytest.fixture
def populated_journal():
    """Journal with sample trades"""
    journal = TradeJournal(initial_capital=100000.0)

    # Add winning trades
    t1 = journal.open_trade(
        symbol="AAPL", side="LONG", entry_price=150.0, quantity=100,
        entry_time=datetime.now() - timedelta(days=5),
        stop_loss=145.0, strategy="momentum"
    )
    journal.close_trade(t1.trade_id, exit_price=160.0, exit_reason="take_profit")

    t2 = journal.open_trade(
        symbol="MSFT", side="LONG", entry_price=300.0, quantity=50,
        entry_time=datetime.now() - timedelta(days=4),
        stop_loss=290.0, strategy="breakout"
    )
    journal.close_trade(t2.trade_id, exit_price=320.0, exit_reason="take_profit")

    # Add losing trade
    t3 = journal.open_trade(
        symbol="GOOGL", side="LONG", entry_price=140.0, quantity=75,
        entry_time=datetime.now() - timedelta(days=3),
        stop_loss=135.0, strategy="momentum"
    )
    journal.close_trade(t3.trade_id, exit_price=135.0, exit_reason="stop_loss")

    # Add short trade
    t4 = journal.open_trade(
        symbol="AMZN", side="SHORT", entry_price=180.0, quantity=60,
        entry_time=datetime.now() - timedelta(days=2),
        stop_loss=185.0, strategy="reversal"
    )
    journal.close_trade(t4.trade_id, exit_price=170.0, exit_reason="take_profit")

    # Open trade (not closed)
    journal.open_trade(
        symbol="META", side="LONG", entry_price=500.0, quantity=20,
        entry_time=datetime.now() - timedelta(hours=1),
        strategy="breakout"
    )

    return journal


class TestTradeSide:
    """Tests for TradeSide enum"""

    def test_long_value(self):
        assert TradeSide.LONG.value == "LONG"

    def test_short_value(self):
        assert TradeSide.SHORT.value == "SHORT"


class TestTradeStatus:
    """Tests for TradeStatus enum"""

    def test_all_statuses(self):
        assert TradeStatus.OPEN.value == "open"
        assert TradeStatus.CLOSED.value == "closed"
        assert TradeStatus.CANCELLED.value == "cancelled"


class TestTradeRecord:
    """Tests for TradeRecord dataclass"""

    def test_creation(self, trade):
        """Create trade record"""
        assert trade.trade_id == "T000001"
        assert trade.symbol == "AAPL"
        assert trade.side == TradeSide.LONG
        assert trade.quantity == 100

    def test_is_open(self, trade):
        """Trade is open by default"""
        assert trade.is_open is True
        assert trade.is_closed is False

    def test_pnl_unclosed(self, trade):
        """P&L for unclosed trade"""
        assert trade.pnl == 0.0

    def test_pnl_long_winner(self, trade):
        """P&L for winning long trade"""
        trade.exit_price = 160.0
        assert trade.pnl == 1000.0  # (160 - 150) * 100

    def test_pnl_long_loser(self, trade):
        """P&L for losing long trade"""
        trade.exit_price = 145.0
        assert trade.pnl == -500.0  # (145 - 150) * 100

    def test_pnl_short_winner(self):
        """P&L for winning short trade"""
        trade = TradeRecord(
            trade_id="T000002",
            symbol="SPY",
            side=TradeSide.SHORT,
            entry_price=100.0,
            quantity=50,
            entry_time=datetime.now()
        )
        trade.exit_price = 95.0
        assert trade.pnl == 250.0  # (100 - 95) * 50

    def test_pnl_short_loser(self):
        """P&L for losing short trade"""
        trade = TradeRecord(
            trade_id="T000002",
            symbol="SPY",
            side=TradeSide.SHORT,
            entry_price=100.0,
            quantity=50,
            entry_time=datetime.now()
        )
        trade.exit_price = 105.0
        assert trade.pnl == -250.0  # (100 - 105) * 50

    def test_net_pnl(self, trade):
        """Net P&L after costs"""
        trade.exit_price = 160.0
        trade.commission = 10.0
        trade.slippage = 5.0
        assert trade.net_pnl == 985.0  # 1000 - 10 - 5

    def test_pnl_percent(self, trade):
        """P&L as percentage"""
        trade.exit_price = 160.0
        expected = (1000.0 / 15000.0) * 100  # ~6.67%
        assert abs(trade.pnl_percent - expected) < 0.01

    def test_r_multiple(self, trade):
        """R-multiple calculation"""
        trade.exit_price = 160.0
        # Risk = 150 - 145 = 5 per share, total risk = 500
        # Profit = 1000
        # R = 1000 / 500 = 2.0
        assert trade.r_multiple == 2.0

    def test_is_winner_loser(self, trade):
        """Winner/loser detection"""
        trade.exit_price = 160.0
        assert trade.is_winner is True
        assert trade.is_loser is False

        trade.exit_price = 145.0
        assert trade.is_winner is False
        assert trade.is_loser is True

    def test_duration(self, trade):
        """Duration calculation"""
        trade.exit_time = trade.entry_time + timedelta(hours=2)
        assert trade.duration_minutes == 120

    def test_close_method(self, trade):
        """Close trade method"""
        trade.close(exit_price=160.0, exit_reason="take_profit")

        assert trade.is_closed is True
        assert trade.exit_price == 160.0
        assert trade.exit_reason == "take_profit"
        assert trade.exit_time is not None

    def test_to_dict(self, trade):
        """Convert to dictionary"""
        trade.close(exit_price=160.0, exit_reason="manual")
        d = trade.to_dict()

        assert d["symbol"] == "AAPL"
        assert d["side"] == "LONG"
        assert d["pnl"] == 1000.0
        assert d["status"] == "closed"

    def test_from_dict(self):
        """Create from dictionary"""
        data = {
            "trade_id": "T000001",
            "symbol": "AAPL",
            "side": "LONG",
            "entry_price": 150.0,
            "quantity": 100,
            "entry_time": datetime.now().isoformat(),
            "exit_price": 160.0,
            "exit_time": datetime.now().isoformat(),
            "status": "closed"
        }
        trade = TradeRecord.from_dict(data)

        assert trade.symbol == "AAPL"
        assert trade.side == TradeSide.LONG
        assert trade.status == TradeStatus.CLOSED


class TestTradeFilter:
    """Tests for TradeFilter"""

    def test_filter_by_symbol(self, trade):
        """Filter by symbol"""
        f = TradeFilter(symbols=["AAPL"])
        assert f.matches(trade) is True

        f = TradeFilter(symbols=["MSFT"])
        assert f.matches(trade) is False

    def test_filter_by_side(self, trade):
        """Filter by side"""
        f = TradeFilter(sides=[TradeSide.LONG])
        assert f.matches(trade) is True

        f = TradeFilter(sides=[TradeSide.SHORT])
        assert f.matches(trade) is False

    def test_filter_by_strategy(self, trade):
        """Filter by strategy"""
        f = TradeFilter(strategies=["momentum"])
        assert f.matches(trade) is True

        f = TradeFilter(strategies=["breakout"])
        assert f.matches(trade) is False

    def test_filter_winners_only(self, trade):
        """Filter winners only"""
        trade.exit_price = 160.0
        f = TradeFilter(winners_only=True)
        assert f.matches(trade) is True

        trade.exit_price = 145.0
        assert f.matches(trade) is False

    def test_filter_losers_only(self, trade):
        """Filter losers only"""
        trade.exit_price = 145.0
        f = TradeFilter(losers_only=True)
        assert f.matches(trade) is True

    def test_filter_by_pnl_range(self, trade):
        """Filter by P&L range"""
        trade.exit_price = 160.0  # P&L = 1000
        f = TradeFilter(min_pnl=500, max_pnl=1500)
        assert f.matches(trade) is True

        f = TradeFilter(min_pnl=2000)
        assert f.matches(trade) is False

    def test_filter_by_date_range(self, trade):
        """Filter by date range"""
        f = TradeFilter(
            start_date=datetime.now() - timedelta(days=1),
            end_date=datetime.now() + timedelta(days=1)
        )
        assert f.matches(trade) is True

        f = TradeFilter(start_date=datetime.now() + timedelta(days=1))
        assert f.matches(trade) is False

    def test_filter_by_tags(self, trade):
        """Filter by tags"""
        trade.tags = ["high_conviction", "earnings"]

        f = TradeFilter(tags=["high_conviction"])
        assert f.matches(trade) is True

        f = TradeFilter(tags=["other_tag"])
        assert f.matches(trade) is False


class TestTradeStats:
    """Tests for TradeStats"""

    def test_to_dict(self):
        """Convert stats to dict"""
        stats = TradeStats(
            total_trades=10,
            winning_trades=6,
            losing_trades=4,
            win_rate=60.0,
            profit_factor=1.5,
            net_profit=1000.0
        )
        d = stats.to_dict()

        assert d["total_trades"] == 10
        assert d["win_rate"] == 60.0
        assert d["profit_factor"] == 1.5


class TestTradeJournal:
    """Tests for TradeJournal"""

    def test_initialization(self, journal):
        """Journal initializes correctly"""
        assert journal.initial_capital == 100000.0
        assert len(journal.trades) == 0

    def test_generate_id(self, journal):
        """Generate unique IDs"""
        id1 = journal.generate_id()
        id2 = journal.generate_id()

        assert id1 == "T000001"
        assert id2 == "T000002"

    def test_open_trade(self, journal):
        """Open a trade"""
        trade = journal.open_trade(
            symbol="AAPL",
            side="LONG",
            entry_price=150.0,
            quantity=100
        )

        assert trade.symbol == "AAPL"
        assert trade.is_open is True
        assert trade.trade_id in journal.trades

    def test_close_trade(self, journal):
        """Close a trade"""
        trade = journal.open_trade(
            symbol="AAPL", side="LONG",
            entry_price=150.0, quantity=100
        )
        closed = journal.close_trade(trade.trade_id, exit_price=160.0)

        assert closed.is_closed is True
        assert closed.exit_price == 160.0
        assert closed.pnl == 1000.0

    def test_cancel_trade(self, journal):
        """Cancel a trade"""
        trade = journal.open_trade(
            symbol="AAPL", side="LONG",
            entry_price=150.0, quantity=100
        )
        cancelled = journal.cancel_trade(trade.trade_id)

        assert cancelled.status == TradeStatus.CANCELLED

    def test_get_trade(self, journal):
        """Get trade by ID"""
        trade = journal.open_trade(
            symbol="AAPL", side="LONG",
            entry_price=150.0, quantity=100
        )
        retrieved = journal.get_trade(trade.trade_id)

        assert retrieved.trade_id == trade.trade_id

    def test_update_trade(self, journal):
        """Update trade fields"""
        trade = journal.open_trade(
            symbol="AAPL", side="LONG",
            entry_price=150.0, quantity=100
        )
        updated = journal.update_trade(trade.trade_id, notes="Updated note")

        assert updated.notes == "Updated note"

    def test_get_open_trades(self, populated_journal):
        """Get open trades"""
        open_trades = populated_journal.get_open_trades()
        assert len(open_trades) == 1
        assert open_trades[0].symbol == "META"

    def test_get_closed_trades(self, populated_journal):
        """Get closed trades"""
        closed = populated_journal.get_closed_trades()
        assert len(closed) == 4

    def test_query_with_filter(self, populated_journal):
        """Query with filter"""
        f = TradeFilter(strategies=["momentum"])
        results = populated_journal.query(f)

        assert len(results) == 2
        assert all(t.strategy == "momentum" for t in results)


class TestTradeJournalStats:
    """Tests for journal statistics"""

    def test_calculate_stats(self, populated_journal):
        """Calculate basic stats"""
        stats = populated_journal.calculate_stats()

        assert stats.total_trades == 4
        assert stats.winning_trades == 3
        assert stats.losing_trades == 1

    def test_win_rate(self, populated_journal):
        """Calculate win rate"""
        stats = populated_journal.calculate_stats()
        assert stats.win_rate == 75.0  # 3/4 = 75%

    def test_profit_factor(self, populated_journal):
        """Calculate profit factor"""
        stats = populated_journal.calculate_stats()
        # Profits: 1000 + 1000 + 600 = 2600
        # Losses: 375
        # PF = 2600 / 375 = ~6.93
        assert stats.profit_factor > 1.0

    def test_avg_win_loss(self, populated_journal):
        """Calculate average win/loss"""
        stats = populated_journal.calculate_stats()

        assert stats.avg_win > 0
        assert stats.avg_loss > 0

    def test_largest_win_loss(self, populated_journal):
        """Track largest win/loss"""
        stats = populated_journal.calculate_stats()

        assert stats.largest_win > 0
        assert stats.largest_loss < 0

    def test_max_drawdown(self, populated_journal):
        """Calculate max drawdown"""
        stats = populated_journal.calculate_stats()
        assert stats.max_drawdown >= 0

    def test_empty_stats(self, journal):
        """Stats for empty journal"""
        stats = journal.calculate_stats()
        assert stats.total_trades == 0
        assert stats.win_rate == 0


class TestTradeJournalGrouping:
    """Tests for grouping statistics"""

    def test_by_symbol(self, populated_journal):
        """Stats by symbol"""
        by_symbol = populated_journal.get_by_symbol()

        assert "AAPL" in by_symbol
        assert "MSFT" in by_symbol

    def test_by_strategy(self, populated_journal):
        """Stats by strategy"""
        by_strategy = populated_journal.get_by_strategy()

        assert "momentum" in by_strategy
        assert "breakout" in by_strategy
        assert "reversal" in by_strategy

    def test_by_exit_reason(self, populated_journal):
        """Stats by exit reason"""
        by_reason = populated_journal.get_by_exit_reason()

        assert "take_profit" in by_reason
        assert "stop_loss" in by_reason


class TestTradeJournalEquity:
    """Tests for equity tracking"""

    def test_equity_curve(self, populated_journal):
        """Track equity curve"""
        curve = populated_journal.get_equity_curve()

        # Should have entries for closed trades
        assert len(curve) > 0
        assert all("timestamp" in p and "equity" in p for p in curve)

    def test_daily_pnl(self, populated_journal):
        """Get daily P&L"""
        daily = populated_journal.get_daily_pnl()

        assert isinstance(daily, dict)


class TestTradeJournalExport:
    """Tests for export functionality"""

    def test_export_json(self, populated_journal):
        """Export to JSON"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            filepath = f.name

        try:
            populated_journal.export_json(filepath)

            with open(filepath, 'r') as f:
                data = json.load(f)

            assert "trades" in data
            assert "stats" in data
            assert len(data["trades"]) == 5
        finally:
            os.unlink(filepath)

    def test_export_csv(self, populated_journal):
        """Export to CSV"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False) as f:
            filepath = f.name

        try:
            populated_journal.export_csv(filepath)

            with open(filepath, 'r') as f:
                lines = f.readlines()

            assert len(lines) == 6  # Header + 5 trades
        finally:
            os.unlink(filepath)

    def test_import_json(self, journal, populated_journal):
        """Import from JSON"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            filepath = f.name

        try:
            populated_journal.export_json(filepath)
            journal.import_json(filepath)

            assert len(journal.trades) == 5
        finally:
            os.unlink(filepath)


class TestTradeJournalSummary:
    """Tests for summary functionality"""

    def test_summary(self, populated_journal):
        """Get journal summary"""
        summary = populated_journal.summary()

        assert "total_trades" in summary
        assert "open_trades" in summary
        assert "closed_trades" in summary
        assert "net_profit" in summary
        assert "win_rate" in summary

        assert summary["total_trades"] == 5
        assert summary["open_trades"] == 1
        assert summary["closed_trades"] == 4

    def test_summary_empty(self, journal):
        """Summary for empty journal"""
        summary = journal.summary()

        assert summary["total_trades"] == 0
        assert summary["net_profit"] == 0


class TestTradeJournalStreaks:
    """Tests for streak calculation"""

    def test_consecutive_wins(self):
        """Track consecutive wins"""
        journal = TradeJournal()

        for i in range(5):
            t = journal.open_trade(
                symbol="SPY", side="LONG",
                entry_price=100.0, quantity=10,
                entry_time=datetime.now() + timedelta(hours=i)
            )
            journal.close_trade(t.trade_id, exit_price=110.0)  # Winner

        stats = journal.calculate_stats()
        assert stats.max_consecutive_wins == 5
        assert stats.current_streak == 5

    def test_consecutive_losses(self):
        """Track consecutive losses"""
        journal = TradeJournal()

        for i in range(3):
            t = journal.open_trade(
                symbol="SPY", side="LONG",
                entry_price=100.0, quantity=10,
                entry_time=datetime.now() + timedelta(hours=i)
            )
            journal.close_trade(t.trade_id, exit_price=90.0)  # Loser

        stats = journal.calculate_stats()
        assert stats.max_consecutive_losses == 3
        assert stats.current_streak == -3


class TestTradeJournalEdgeCases:
    """Edge case tests"""

    def test_close_nonexistent_trade(self, journal):
        """Close trade that doesn't exist"""
        result = journal.close_trade("INVALID", exit_price=100.0)
        assert result is None

    def test_close_already_closed(self, journal):
        """Close already closed trade"""
        trade = journal.open_trade(
            symbol="AAPL", side="LONG",
            entry_price=150.0, quantity=100
        )
        journal.close_trade(trade.trade_id, exit_price=160.0)
        result = journal.close_trade(trade.trade_id, exit_price=170.0)

        assert result.exit_price == 160.0  # Original exit price

    def test_clear_journal(self, populated_journal):
        """Clear all trades"""
        populated_journal.clear()

        assert len(populated_journal.trades) == 0
        assert len(populated_journal.equity_curve) == 0

    def test_query_empty_journal(self, journal):
        """Query empty journal"""
        results = journal.query()
        assert results == []

    def test_zero_quantity_trade(self, journal):
        """Handle zero quantity"""
        trade = journal.open_trade(
            symbol="AAPL", side="LONG",
            entry_price=150.0, quantity=0
        )
        trade.exit_price = 160.0

        assert trade.pnl == 0.0
        assert trade.pnl_percent == 0.0


class TestTradeJournalIntegration:
    """Integration tests"""

    def test_full_workflow(self):
        """Complete trading workflow"""
        journal = TradeJournal(initial_capital=50000.0)

        # Day 1: Win
        t1 = journal.open_trade(
            symbol="AAPL", side="LONG", entry_price=150.0, quantity=100,
            stop_loss=145.0, take_profit=165.0, strategy="momentum",
            thesis="Strong earnings momentum"
        )
        journal.close_trade(t1.trade_id, exit_price=160.0, exit_reason="take_profit")

        # Day 2: Loss
        t2 = journal.open_trade(
            symbol="MSFT", side="LONG", entry_price=300.0, quantity=30,
            stop_loss=290.0, strategy="breakout"
        )
        journal.close_trade(t2.trade_id, exit_price=290.0, exit_reason="stop_loss")

        # Day 3: Still open
        t3 = journal.open_trade(
            symbol="GOOGL", side="SHORT", entry_price=140.0, quantity=50,
            stop_loss=145.0, strategy="reversal"
        )

        # Check summary
        summary = journal.summary()
        assert summary["total_trades"] == 3
        assert summary["closed_trades"] == 2
        assert summary["open_trades"] == 1

        # Check stats
        stats = journal.calculate_stats()
        assert stats.total_trades == 2
        assert stats.winning_trades == 1
        assert stats.losing_trades == 1
        assert stats.win_rate == 50.0

        # Check grouping
        by_strategy = journal.get_by_strategy()
        assert "momentum" in by_strategy
        assert "breakout" in by_strategy

    def test_export_import_roundtrip(self):
        """Export and import preserves data"""
        journal1 = TradeJournal(initial_capital=100000.0)

        # Add trades
        for i in range(10):
            t = journal1.open_trade(
                symbol=f"SYM{i}", side="LONG",
                entry_price=100.0 + i, quantity=10,
                strategy="test"
            )
            if i < 8:  # Close most trades
                journal1.close_trade(t.trade_id, exit_price=110.0 + i)

        # Export
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            filepath = f.name

        try:
            journal1.export_json(filepath)

            # Import into new journal
            journal2 = TradeJournal()
            journal2.import_json(filepath)

            assert len(journal2.trades) == 10
            assert journal2.initial_capital == 100000.0

            # Stats should match
            stats1 = journal1.calculate_stats()
            stats2 = journal2.calculate_stats()
            assert stats1.total_trades == stats2.total_trades
        finally:
            os.unlink(filepath)
