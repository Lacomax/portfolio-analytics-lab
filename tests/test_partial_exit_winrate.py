"""
Tests for partial exit win rate calculation logic (v3.29.8 fix).

The fix ensures that when calculating win rates, partial exits and final exits
for the same position are COMBINED before determining win/loss status.

Before fix: Partial exit (+$50) + Final exit (-$100) = "1 win + 1 loss" (WRONG)
After fix:  Partial exit (+$50) + Final exit (-$100) = "1 loss" with -$50 net (CORRECT)

Test coverage:
- Single trade scenarios (no partials)
- Partial + final exit combinations
- Multiple positions with same symbol but different position_ids
- Backwards compatibility (trades without position_id)
- Edge cases (empty lists, breakeven trades, all wins, all losses)
"""

import pytest

from src.utils.trade_stats import (
    calc_closed_trades_stats,
    calc_profit_factor,
    calc_win_rate,
)

# =============================================================================
# Single Trade Scenarios (No Partials)
# =============================================================================


class TestSingleTrade:
    """Tests for single trades without partial exits."""

    def test_single_win(self):
        """Single winning trade counts as 1 win."""
        trades = [{"symbol": "AAPL", "pnl": 100, "position_id": "AAPL_2026-01-01"}]
        result = calc_closed_trades_stats(trades)

        assert result["win_count"] == 1
        assert result["loss_count"] == 0
        assert result["total_positions"] == 1
        assert result["realized_pnl_gross"] == 100.0
        assert result["avg_win"] == 100.0
        assert result["avg_loss"] == 0.0

    def test_single_loss(self):
        """Single losing trade counts as 1 loss."""
        trades = [{"symbol": "AAPL", "pnl": -75, "position_id": "AAPL_2026-01-01"}]
        result = calc_closed_trades_stats(trades)

        assert result["win_count"] == 0
        assert result["loss_count"] == 1
        assert result["total_positions"] == 1
        assert result["realized_pnl_gross"] == -75.0
        assert result["avg_win"] == 0.0
        assert result["avg_loss"] == -75.0

    def test_single_breakeven(self):
        """Breakeven trade (P&L = 0) counts as neither win nor loss."""
        trades = [{"symbol": "AAPL", "pnl": 0, "position_id": "AAPL_2026-01-01"}]
        result = calc_closed_trades_stats(trades)

        assert result["win_count"] == 0
        assert result["loss_count"] == 0
        assert result["breakeven_count"] == 1
        assert result["total_positions"] == 1
        assert result["realized_pnl_gross"] == 0.0

    def test_multiple_independent_trades(self):
        """Multiple trades with different position_ids are counted separately."""
        trades = [
            {"symbol": "AAPL", "pnl": 100, "position_id": "AAPL_2026-01-01"},
            {"symbol": "GOOGL", "pnl": -50, "position_id": "GOOGL_2026-01-02"},
            {"symbol": "MSFT", "pnl": 75, "position_id": "MSFT_2026-01-03"},
        ]
        result = calc_closed_trades_stats(trades)

        assert result["win_count"] == 2
        assert result["loss_count"] == 1
        assert result["total_positions"] == 3
        assert result["realized_pnl_gross"] == pytest.approx(125.0)
        assert result["avg_win"] == pytest.approx(87.5)  # (100 + 75) / 2
        assert result["avg_loss"] == -50.0


# =============================================================================
# Partial Exit Combinations
# =============================================================================


class TestPartialExitCombinations:
    """Tests for combining partial and final exits."""

    def test_partial_plus_final_combined_win(self):
        """Partial exit (+$50) + final exit (+$30) = 1 WIN with $80 total."""
        trades = [
            {
                "symbol": "AAPL",
                "pnl": 50,
                "position_id": "AAPL_2026-01-01",
                "is_partial": True,
            },
            {
                "symbol": "AAPL",
                "pnl": 30,
                "position_id": "AAPL_2026-01-01",
                "is_partial": False,
            },
        ]
        result = calc_closed_trades_stats(trades)

        assert result["win_count"] == 1
        assert result["loss_count"] == 0
        assert result["total_positions"] == 1
        assert result["realized_pnl_gross"] == pytest.approx(80.0)
        assert result["avg_win"] == pytest.approx(80.0)

    def test_partial_plus_final_combined_loss(self):
        """Partial exit (+$50) + final exit (-$100) = 1 LOSS with -$50 total."""
        trades = [
            {
                "symbol": "AAPL",
                "pnl": 50,
                "position_id": "AAPL_2026-01-01",
                "is_partial": True,
            },
            {
                "symbol": "AAPL",
                "pnl": -100,
                "position_id": "AAPL_2026-01-01",
                "is_partial": False,
            },
        ]
        result = calc_closed_trades_stats(trades)

        assert result["win_count"] == 0
        assert result["loss_count"] == 1
        assert result["total_positions"] == 1
        assert result["realized_pnl_gross"] == pytest.approx(-50.0)
        assert result["avg_loss"] == pytest.approx(-50.0)

    def test_partial_plus_final_net_breakeven(self):
        """Partial exit (+$100) + final exit (-$100) = breakeven."""
        trades = [
            {
                "symbol": "AAPL",
                "pnl": 100,
                "position_id": "AAPL_2026-01-01",
                "is_partial": True,
            },
            {
                "symbol": "AAPL",
                "pnl": -100,
                "position_id": "AAPL_2026-01-01",
                "is_partial": False,
            },
        ]
        result = calc_closed_trades_stats(trades)

        assert result["win_count"] == 0
        assert result["loss_count"] == 0
        assert result["breakeven_count"] == 1
        assert result["total_positions"] == 1
        assert result["realized_pnl_gross"] == pytest.approx(0.0)

    def test_multiple_partials_before_final(self):
        """Multiple partial exits before final exit are all combined."""
        trades = [
            {
                "symbol": "AAPL",
                "pnl": 30,
                "position_id": "AAPL_2026-01-01",
                "is_partial": True,
            },
            {
                "symbol": "AAPL",
                "pnl": 25,
                "position_id": "AAPL_2026-01-01",
                "is_partial": True,
            },
            {
                "symbol": "AAPL",
                "pnl": -40,
                "position_id": "AAPL_2026-01-01",
                "is_partial": False,
            },
        ]
        result = calc_closed_trades_stats(trades)

        # Net: 30 + 25 - 40 = +15 -> WIN
        assert result["win_count"] == 1
        assert result["loss_count"] == 0
        assert result["total_positions"] == 1
        assert result["realized_pnl_gross"] == pytest.approx(15.0)

    def test_partial_exit_with_large_final_loss(self):
        """Profitable partial cannot save a large final loss."""
        trades = [
            {
                "symbol": "BTC-USD",
                "pnl": 500,
                "position_id": "BTC_2026-01-01",
                "is_partial": True,
            },
            {
                "symbol": "BTC-USD",
                "pnl": -800,
                "position_id": "BTC_2026-01-01",
                "is_partial": False,
            },
        ]
        result = calc_closed_trades_stats(trades)

        # Net: 500 - 800 = -300 -> LOSS
        assert result["win_count"] == 0
        assert result["loss_count"] == 1
        assert result["realized_pnl_gross"] == pytest.approx(-300.0)


# =============================================================================
# Same Symbol, Different Positions
# =============================================================================


class TestSameSymbolDifferentPositions:
    """Tests for multiple positions on same symbol with different position_ids."""

    def test_same_symbol_two_positions(self):
        """Two positions on AAPL with different IDs are counted separately."""
        trades = [
            {"symbol": "AAPL", "pnl": 100, "position_id": "AAPL_2026-01-01_09:30"},
            {"symbol": "AAPL", "pnl": -50, "position_id": "AAPL_2026-01-02_14:00"},
        ]
        result = calc_closed_trades_stats(trades)

        assert result["win_count"] == 1
        assert result["loss_count"] == 1
        assert result["total_positions"] == 2
        assert result["realized_pnl_gross"] == pytest.approx(50.0)

    def test_same_symbol_partials_different_positions(self):
        """Partial exits only combine within same position_id."""
        trades = [
            # Position 1: partial (+30) + final (-10) = WIN (+20)
            {
                "symbol": "AAPL",
                "pnl": 30,
                "position_id": "AAPL_pos1",
                "is_partial": True,
            },
            {
                "symbol": "AAPL",
                "pnl": -10,
                "position_id": "AAPL_pos1",
                "is_partial": False,
            },
            # Position 2: partial (+20) + final (-50) = LOSS (-30)
            {
                "symbol": "AAPL",
                "pnl": 20,
                "position_id": "AAPL_pos2",
                "is_partial": True,
            },
            {
                "symbol": "AAPL",
                "pnl": -50,
                "position_id": "AAPL_pos2",
                "is_partial": False,
            },
        ]
        result = calc_closed_trades_stats(trades)

        assert result["win_count"] == 1  # Position 1
        assert result["loss_count"] == 1  # Position 2
        assert result["total_positions"] == 2
        assert result["realized_pnl_gross"] == pytest.approx(-10.0)  # 20 - 30

    def test_interleaved_trades_from_different_positions(self):
        """Trades can be interleaved in time but still group by position_id."""
        trades = [
            {
                "symbol": "AAPL",
                "pnl": 30,
                "position_id": "AAPL_morning",
                "is_partial": True,
            },
            {
                "symbol": "AAPL",
                "pnl": 40,
                "position_id": "AAPL_afternoon",
                "is_partial": True,
            },
            {
                "symbol": "AAPL",
                "pnl": 20,
                "position_id": "AAPL_morning",
                "is_partial": False,
            },
            {
                "symbol": "AAPL",
                "pnl": -100,
                "position_id": "AAPL_afternoon",
                "is_partial": False,
            },
        ]
        result = calc_closed_trades_stats(trades)

        # morning: 30 + 20 = 50 -> WIN
        # afternoon: 40 - 100 = -60 -> LOSS
        assert result["win_count"] == 1
        assert result["loss_count"] == 1
        assert result["total_positions"] == 2
        assert result["realized_pnl_gross"] == pytest.approx(-10.0)


# =============================================================================
# Backwards Compatibility (No position_id)
# =============================================================================


class TestBackwardsCompatibility:
    """Tests for trades without position_id field (old trade records)."""

    def test_trades_without_position_id_use_fallback(self):
        """Trades without position_id generate fallback from symbol + entry_time."""
        trades = [
            {"symbol": "AAPL", "pnl": 100, "entry_time": "2026-01-01T09:30:00"},
            {"symbol": "GOOGL", "pnl": -50, "entry_time": "2026-01-01T10:00:00"},
        ]
        result = calc_closed_trades_stats(trades)

        assert result["win_count"] == 1
        assert result["loss_count"] == 1
        assert result["total_positions"] == 2

    def test_trades_without_position_id_same_symbol_different_times(self):
        """Same symbol at different times creates different positions."""
        trades = [
            {"symbol": "AAPL", "pnl": 100, "entry_time": "2026-01-01T09:30:00"},
            {"symbol": "AAPL", "pnl": -50, "entry_time": "2026-01-02T09:30:00"},
        ]
        result = calc_closed_trades_stats(trades)

        assert result["total_positions"] == 2
        assert result["win_count"] == 1
        assert result["loss_count"] == 1

    def test_trades_without_position_id_same_symbol_same_time_combine(self):
        """Same symbol + same entry_time will combine (edge case)."""
        trades = [
            {"symbol": "AAPL", "pnl": 50, "entry_time": "2026-01-01T09:30:00"},
            {"symbol": "AAPL", "pnl": 30, "entry_time": "2026-01-01T09:30:00"},
        ]
        result = calc_closed_trades_stats(trades)

        # Both trades have same fallback position_id -> combined
        assert result["total_positions"] == 1
        assert result["win_count"] == 1
        assert result["realized_pnl_gross"] == pytest.approx(80.0)

    def test_mixed_trades_with_and_without_position_id(self):
        """Mix of new trades (with position_id) and old trades (without)."""
        trades = [
            # New style with position_id
            {"symbol": "AAPL", "pnl": 100, "position_id": "AAPL_new_style"},
            # Old style without position_id
            {"symbol": "GOOGL", "pnl": -50, "entry_time": "2026-01-01T10:00:00"},
        ]
        result = calc_closed_trades_stats(trades)

        assert result["total_positions"] == 2
        assert result["win_count"] == 1
        assert result["loss_count"] == 1

    def test_trade_without_position_id_or_entry_time(self):
        """Trade with only symbol uses symbol as fallback position_id."""
        trades = [
            {"symbol": "AAPL", "pnl": 100},
            {"symbol": "GOOGL", "pnl": -50},
        ]
        result = calc_closed_trades_stats(trades)

        assert result["total_positions"] == 2
        assert result["win_count"] == 1
        assert result["loss_count"] == 1


# =============================================================================
# Edge Cases
# =============================================================================


class TestEdgeCases:
    """Tests for edge cases and boundary conditions."""

    def test_empty_trades_list(self):
        """Empty trades list returns zero stats."""
        result = calc_closed_trades_stats([])

        assert result["win_count"] == 0
        assert result["loss_count"] == 0
        assert result["total_positions"] == 0
        assert result["realized_pnl_gross"] == 0.0
        assert result["avg_win"] == 0.0
        assert result["avg_loss"] == 0.0
        assert result["breakeven_count"] == 0

    def test_all_wins(self):
        """All trades are winners."""
        trades = [
            {"symbol": "AAPL", "pnl": 100, "position_id": "p1"},
            {"symbol": "GOOGL", "pnl": 200, "position_id": "p2"},
            {"symbol": "MSFT", "pnl": 50, "position_id": "p3"},
        ]
        result = calc_closed_trades_stats(trades)

        assert result["win_count"] == 3
        assert result["loss_count"] == 0
        assert result["realized_pnl_gross"] == pytest.approx(350.0)
        assert result["avg_win"] == pytest.approx(116.67, rel=0.01)

    def test_all_losses(self):
        """All trades are losers."""
        trades = [
            {"symbol": "AAPL", "pnl": -100, "position_id": "p1"},
            {"symbol": "GOOGL", "pnl": -50, "position_id": "p2"},
            {"symbol": "MSFT", "pnl": -75, "position_id": "p3"},
        ]
        result = calc_closed_trades_stats(trades)

        assert result["win_count"] == 0
        assert result["loss_count"] == 3
        assert result["realized_pnl_gross"] == pytest.approx(-225.0)
        assert result["avg_loss"] == pytest.approx(-75.0)

    def test_all_breakeven(self):
        """All trades are breakeven."""
        trades = [
            {"symbol": "AAPL", "pnl": 0, "position_id": "p1"},
            {"symbol": "GOOGL", "pnl": 0, "position_id": "p2"},
        ]
        result = calc_closed_trades_stats(trades)

        assert result["win_count"] == 0
        assert result["loss_count"] == 0
        assert result["breakeven_count"] == 2
        assert result["total_positions"] == 2

    def test_very_small_pnl_values(self):
        """Handle very small P&L values (near zero but not zero)."""
        trades = [
            {"symbol": "AAPL", "pnl": 0.001, "position_id": "p1"},  # Tiny win
            {"symbol": "GOOGL", "pnl": -0.001, "position_id": "p2"},  # Tiny loss
        ]
        result = calc_closed_trades_stats(trades)

        assert result["win_count"] == 1
        assert result["loss_count"] == 1

    def test_large_pnl_values(self):
        """Handle large P&L values."""
        trades = [
            {"symbol": "BTC-USD", "pnl": 50000, "position_id": "btc1"},
            {"symbol": "ETH-USD", "pnl": -30000, "position_id": "eth1"},
        ]
        result = calc_closed_trades_stats(trades)

        assert result["win_count"] == 1
        assert result["loss_count"] == 1
        assert result["realized_pnl_gross"] == pytest.approx(20000.0)

    def test_missing_pnl_field_defaults_to_zero(self):
        """Trade without pnl field defaults to 0."""
        trades = [{"symbol": "AAPL", "position_id": "p1"}]  # No pnl field
        result = calc_closed_trades_stats(trades)

        assert result["breakeven_count"] == 1
        assert result["realized_pnl_gross"] == 0.0


# =============================================================================
# Win Rate Calculation
# =============================================================================


class TestWinRateCalculation:
    """Tests for win rate calculation."""

    def test_win_rate_fifty_percent(self):
        """50% win rate from 1 win, 1 loss."""
        trades = [
            {"symbol": "AAPL", "pnl": 100, "position_id": "p1"},
            {"symbol": "GOOGL", "pnl": -50, "position_id": "p2"},
        ]
        assert calc_win_rate(trades) == pytest.approx(50.0)

    def test_win_rate_hundred_percent(self):
        """100% win rate from all wins."""
        trades = [
            {"symbol": "AAPL", "pnl": 100, "position_id": "p1"},
            {"symbol": "GOOGL", "pnl": 50, "position_id": "p2"},
        ]
        assert calc_win_rate(trades) == pytest.approx(100.0)

    def test_win_rate_zero_percent(self):
        """0% win rate from all losses."""
        trades = [
            {"symbol": "AAPL", "pnl": -100, "position_id": "p1"},
            {"symbol": "GOOGL", "pnl": -50, "position_id": "p2"},
        ]
        assert calc_win_rate(trades) == pytest.approx(0.0)

    def test_win_rate_empty_trades(self):
        """0% win rate from empty list."""
        assert calc_win_rate([]) == 0.0

    def test_win_rate_all_breakeven(self):
        """0% win rate when all trades are breakeven (no wins or losses)."""
        trades = [
            {"symbol": "AAPL", "pnl": 0, "position_id": "p1"},
            {"symbol": "GOOGL", "pnl": 0, "position_id": "p2"},
        ]
        assert calc_win_rate(trades) == 0.0

    def test_win_rate_with_partial_exits_combined(self):
        """Win rate correctly handles partial exits."""
        trades = [
            # Position 1: partial + final = WIN (+80)
            {"symbol": "AAPL", "pnl": 50, "position_id": "p1", "is_partial": True},
            {"symbol": "AAPL", "pnl": 30, "position_id": "p1", "is_partial": False},
            # Position 2: partial + final = LOSS (-50)
            {"symbol": "GOOGL", "pnl": 50, "position_id": "p2", "is_partial": True},
            {"symbol": "GOOGL", "pnl": -100, "position_id": "p2", "is_partial": False},
        ]
        # 1 win, 1 loss = 50%
        assert calc_win_rate(trades) == pytest.approx(50.0)


# =============================================================================
# Profit Factor Calculation
# =============================================================================


class TestProfitFactor:
    """Tests for profit factor calculation."""

    def test_profit_factor_two_to_one(self):
        """Profit factor of 2.0 when wins = 2x losses."""
        trades = [
            {"symbol": "AAPL", "pnl": 200, "position_id": "p1"},
            {"symbol": "GOOGL", "pnl": -100, "position_id": "p2"},
        ]
        assert calc_profit_factor(trades) == pytest.approx(2.0)

    def test_profit_factor_no_losses(self):
        """Profit factor is infinity when no losses."""
        trades = [
            {"symbol": "AAPL", "pnl": 100, "position_id": "p1"},
            {"symbol": "GOOGL", "pnl": 50, "position_id": "p2"},
        ]
        assert calc_profit_factor(trades) == float("inf")

    def test_profit_factor_no_wins(self):
        """Profit factor is 0 when no wins."""
        trades = [
            {"symbol": "AAPL", "pnl": -100, "position_id": "p1"},
            {"symbol": "GOOGL", "pnl": -50, "position_id": "p2"},
        ]
        assert calc_profit_factor(trades) == 0.0

    def test_profit_factor_empty_trades(self):
        """Profit factor is 0 for empty trades."""
        assert calc_profit_factor([]) == 0.0


# =============================================================================
# Real-World Scenarios
# =============================================================================


class TestRealWorldScenarios:
    """Tests based on realistic trading scenarios."""

    def test_smart_portfolio_partial_exit_a1_rule(self):
        """SMART portfolio A1: 50% exit at +1.5%, final at stop loss.

        Scenario: Enter 100 shares at $100. A1 exits 50 shares at +1.5%.
        Price then reverses and hits stop loss.
        """
        trades = [
            # A1 partial: 50 shares * ($101.50 - $100) = +$75
            {
                "symbol": "AAPL",
                "pnl": 75,
                "position_id": "AAPL_2026-02-05_10:00",
                "is_partial": True,
                "exit_reason": "PARTIAL_PROFIT",
            },
            # Stop loss: 50 shares * ($98 - $100) = -$100
            {
                "symbol": "AAPL",
                "pnl": -100,
                "position_id": "AAPL_2026-02-05_10:00",
                "is_partial": False,
                "exit_reason": "STOP_LOSS",
            },
        ]
        result = calc_closed_trades_stats(trades)

        # Net: +75 - 100 = -25 -> LOSS
        assert result["win_count"] == 0
        assert result["loss_count"] == 1
        assert result["total_positions"] == 1
        assert result["realized_pnl_gross"] == pytest.approx(-25.0)

    def test_smart_portfolio_partial_exit_both_profitable(self):
        """SMART portfolio: Both partial and final are profitable.

        Scenario: A1 exits 50% at +1.5%, trailing stop exits rest at +3%.
        """
        trades = [
            # A1 partial: +$75 (50 shares * $1.50)
            {
                "symbol": "AAPL",
                "pnl": 75,
                "position_id": "AAPL_2026-02-05_10:00",
                "is_partial": True,
                "exit_reason": "PARTIAL_PROFIT",
            },
            # Trailing stop: +$150 (50 shares * $3.00)
            {
                "symbol": "AAPL",
                "pnl": 150,
                "position_id": "AAPL_2026-02-05_10:00",
                "is_partial": False,
                "exit_reason": "TRAILING_STOP",
            },
        ]
        result = calc_closed_trades_stats(trades)

        # Net: +75 + 150 = +225 -> WIN
        assert result["win_count"] == 1
        assert result["loss_count"] == 0
        assert result["realized_pnl_gross"] == pytest.approx(225.0)

    def test_mixed_portfolio_day(self):
        """Typical trading day with multiple portfolios and partial exits."""
        trades = [
            # CON: Simple win
            {"symbol": "AAPL", "pnl": 120, "position_id": "CON_AAPL_1"},
            # SMART: Partial exit strategy
            {
                "symbol": "GOOGL",
                "pnl": 50,
                "position_id": "SMART_GOOGL_1",
                "is_partial": True,
            },
            {
                "symbol": "GOOGL",
                "pnl": -80,
                "position_id": "SMART_GOOGL_1",
                "is_partial": False,
            },
            # CARVER: Simple loss
            {"symbol": "MSFT", "pnl": -60, "position_id": "CARVER_MSFT_1"},
            # HYBRID: Two trades, one win one loss
            {"symbol": "BTC-USD", "pnl": 200, "position_id": "HYBRID_BTC_1"},
            {"symbol": "ETH-USD", "pnl": -100, "position_id": "HYBRID_ETH_1"},
        ]
        result = calc_closed_trades_stats(trades)

        # Positions: CON_AAPL (win), SMART_GOOGL (loss: -30), CARVER_MSFT (loss),
        #            HYBRID_BTC (win), HYBRID_ETH (loss)
        assert result["total_positions"] == 5
        assert result["win_count"] == 2  # CON_AAPL, HYBRID_BTC
        assert result["loss_count"] == 3  # SMART_GOOGL, CARVER_MSFT, HYBRID_ETH
        assert result["realized_pnl_gross"] == pytest.approx(
            130.0
        )  # 120 + 50 - 80 - 60 + 200 - 100

    def test_crypto_weekend_trading(self):
        """Crypto trading over weekend with multiple partials."""
        trades = [
            # BTC position with 3 partial exits
            {
                "symbol": "BTC-USD",
                "pnl": 150,
                "position_id": "BTC_weekend_1",
                "is_partial": True,
            },
            {
                "symbol": "BTC-USD",
                "pnl": 100,
                "position_id": "BTC_weekend_1",
                "is_partial": True,
            },
            {
                "symbol": "BTC-USD",
                "pnl": 50,
                "position_id": "BTC_weekend_1",
                "is_partial": False,
            },
            # ETH position - all loss
            {"symbol": "ETH-USD", "pnl": -200, "position_id": "ETH_weekend_1"},
        ]
        result = calc_closed_trades_stats(trades)

        # BTC: 150 + 100 + 50 = 300 -> WIN
        # ETH: -200 -> LOSS
        assert result["win_count"] == 1
        assert result["loss_count"] == 1
        assert result["realized_pnl_gross"] == pytest.approx(100.0)


# =============================================================================
# Error path tests
# =============================================================================


class TestErrorPaths:
    """Error handling and edge cases for trade stats functions."""

    def test_empty_list_win_rate_returns_zero(self):
        """calc_win_rate with empty list returns 0.0 (no division error)."""
        assert calc_win_rate([]) == 0.0

    def test_empty_list_profit_factor_returns_zero(self):
        """calc_profit_factor with empty list returns 0.0."""
        assert calc_profit_factor([]) == 0.0

    def test_trades_with_none_pnl_raises_type_error(self):
        """Trades where pnl is explicitly None raise TypeError (None != missing key)."""
        trades = [
            {"symbol": "AAPL", "pnl": None, "position_id": "p1"},
        ]
        # dict.get("pnl", 0) returns None when key exists with None value
        with pytest.raises(TypeError):
            calc_closed_trades_stats(trades)

    def test_trades_missing_symbol_still_groups(self):
        """Trade without symbol field still generates a fallback position_id."""
        trades = [
            {"pnl": 50},
            {"pnl": -30},
        ]
        result = calc_closed_trades_stats(trades)
        # Both trades have same fallback "_" → combined into 1 position
        assert result["total_positions"] == 1
        assert result["realized_pnl_gross"] == pytest.approx(20.0)
