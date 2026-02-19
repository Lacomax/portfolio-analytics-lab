"""
Tests for src/utils/pnl_calculator.py - Unified P&L Calculator.

All functions are PURE: no I/O, no state, no network.
Tests are fast and deterministic.
"""

import pytest

from src.utils.pnl_calculator import (
    calc_portfolio_pnl,
    calc_position_pnl,
    calc_position_pnl_from_dict,
    calc_position_pnl_net,
    calc_trade_pnl,
)

# =========================================================================
# calc_position_pnl (scalar interface)
# =========================================================================


class TestCalcPositionPnl:
    """Tests for calc_position_pnl() with scalar arguments."""

    def test_long_profit(self):
        result = calc_position_pnl(
            entry_price=100.0, current_price=110.0, shares=10, direction="long"
        )
        assert result == pytest.approx(100.0)

    def test_long_loss(self):
        result = calc_position_pnl(
            entry_price=100.0, current_price=90.0, shares=10, direction="long"
        )
        assert result == pytest.approx(-100.0)

    def test_short_profit(self):
        result = calc_position_pnl(
            entry_price=100.0, current_price=90.0, shares=10, direction="short"
        )
        assert result == pytest.approx(100.0)

    def test_short_loss(self):
        result = calc_position_pnl(
            entry_price=100.0, current_price=110.0, shares=10, direction="short"
        )
        assert result == pytest.approx(-100.0)

    def test_breakeven(self):
        result = calc_position_pnl(
            entry_price=50.0, current_price=50.0, shares=5, direction="long"
        )
        assert result == pytest.approx(0.0)

    def test_direction_case_insensitive_upper(self):
        result = calc_position_pnl(
            entry_price=100.0, current_price=110.0, shares=10, direction="LONG"
        )
        assert result == pytest.approx(100.0)

    def test_direction_case_insensitive_short(self):
        result = calc_position_pnl(
            entry_price=100.0, current_price=90.0, shares=10, direction="SHORT"
        )
        assert result == pytest.approx(100.0)

    def test_fractional_shares(self):
        """Crypto positions often have fractional shares."""
        result = calc_position_pnl(
            entry_price=42000.0, current_price=42500.0, shares=0.1, direction="long"
        )
        assert result == pytest.approx(50.0)

    def test_zero_shares(self):
        result = calc_position_pnl(
            entry_price=100.0, current_price=110.0, shares=0, direction="long"
        )
        assert result == pytest.approx(0.0)

    def test_default_direction_is_long(self):
        result = calc_position_pnl(entry_price=100.0, current_price=110.0, shares=10)
        assert result == pytest.approx(100.0)


# =========================================================================
# calc_position_pnl_from_dict (dict interface, backward compatible)
# =========================================================================


class TestCalcPositionPnlFromDict:
    """Tests for calc_position_pnl_from_dict() with position dicts."""

    def test_long_profit(self):
        pos = {"entry_price": 100, "shares": 10, "direction": "long"}
        assert calc_position_pnl_from_dict(pos, 110) == pytest.approx(100.0)

    def test_long_loss(self):
        pos = {"entry_price": 100, "shares": 10, "direction": "long"}
        assert calc_position_pnl_from_dict(pos, 90) == pytest.approx(-100.0)

    def test_short_profit(self):
        pos = {"entry_price": 100, "shares": 10, "direction": "short"}
        assert calc_position_pnl_from_dict(pos, 90) == pytest.approx(100.0)

    def test_short_loss(self):
        pos = {"entry_price": 100, "shares": 10, "direction": "short"}
        assert calc_position_pnl_from_dict(pos, 110) == pytest.approx(-100.0)

    def test_missing_fields_default(self):
        pos = {}
        assert calc_position_pnl_from_dict(pos, 100) == pytest.approx(0.0)

    def test_direction_case_insensitive(self):
        pos = {"entry_price": 100, "shares": 10, "direction": "LONG"}
        assert calc_position_pnl_from_dict(pos, 110) == pytest.approx(100.0)

    def test_direction_defaults_to_long(self):
        pos = {"entry_price": 100, "shares": 10}
        assert calc_position_pnl_from_dict(pos, 110) == pytest.approx(100.0)


# =========================================================================
# calc_position_pnl_net
# =========================================================================


class TestCalcPositionPnlNet:
    """Tests for calc_position_pnl_net() with commissions."""

    def test_net_with_fees(self):
        result = calc_position_pnl_net(
            entry_price=100.0,
            current_price=110.0,
            shares=10,
            direction="long",
            entry_commission=5.0,
            exit_commission_estimate=5.0,
        )
        # Gross = 100, net = 100 - 5 - 5 = 90
        assert result == pytest.approx(90.0)

    def test_net_zero_fees(self):
        result = calc_position_pnl_net(
            entry_price=100.0,
            current_price=110.0,
            shares=10,
            direction="long",
        )
        assert result == pytest.approx(100.0)

    def test_net_loss_with_fees(self):
        result = calc_position_pnl_net(
            entry_price=100.0,
            current_price=95.0,
            shares=10,
            direction="long",
            entry_commission=2.0,
            exit_commission_estimate=2.0,
        )
        # Gross = -50, net = -50 - 2 - 2 = -54
        assert result == pytest.approx(-54.0)

    def test_net_short_with_fees(self):
        result = calc_position_pnl_net(
            entry_price=100.0,
            current_price=90.0,
            shares=10,
            direction="short",
            entry_commission=3.0,
            exit_commission_estimate=3.0,
        )
        # Gross = 100, net = 100 - 3 - 3 = 94
        assert result == pytest.approx(94.0)


# =========================================================================
# calc_trade_pnl
# =========================================================================


class TestCalcTradePnl:
    """Tests for calc_trade_pnl() for closed trades."""

    def test_long_winning_trade(self):
        result = calc_trade_pnl(
            entry_price=100.0, exit_price=120.0, shares=10, direction="long"
        )
        assert result == pytest.approx(200.0)

    def test_long_losing_trade(self):
        result = calc_trade_pnl(
            entry_price=100.0, exit_price=80.0, shares=10, direction="long"
        )
        assert result == pytest.approx(-200.0)

    def test_short_winning_trade(self):
        result = calc_trade_pnl(
            entry_price=100.0, exit_price=80.0, shares=10, direction="short"
        )
        assert result == pytest.approx(200.0)

    def test_short_losing_trade(self):
        result = calc_trade_pnl(
            entry_price=100.0, exit_price=120.0, shares=10, direction="short"
        )
        assert result == pytest.approx(-200.0)

    def test_breakeven_trade(self):
        result = calc_trade_pnl(
            entry_price=50.0, exit_price=50.0, shares=100, direction="long"
        )
        assert result == pytest.approx(0.0)


# =========================================================================
# calc_portfolio_pnl
# =========================================================================


class TestCalcPortfolioPnl:
    """Tests for calc_portfolio_pnl() portfolio-level calculation."""

    def test_basic_portfolio(self):
        positions = [
            {
                "entry_price": 100,
                "current_price": 110,
                "shares": 10,
                "direction": "long",
            },
        ]
        trades = [
            {"pnl": 50},
            {"pnl": -20},
        ]
        result = calc_portfolio_pnl(positions=positions, trades=trades)

        assert result["realized"] == pytest.approx(30.0)
        assert result["unrealized"] == pytest.approx(100.0)
        assert result["total"] == pytest.approx(130.0)
        assert result["equity"] == pytest.approx(10130.0)

    def test_empty_portfolio(self):
        result = calc_portfolio_pnl(positions=[], trades=[])
        assert result["realized"] == pytest.approx(0.0)
        assert result["unrealized"] == pytest.approx(0.0)
        assert result["fees"] == pytest.approx(0.0)
        assert result["total"] == pytest.approx(0.0)
        assert result["equity"] == pytest.approx(10000.0)

    def test_portfolio_with_commissions(self):
        positions = [
            {
                "entry_price": 100,
                "current_price": 110,
                "shares": 10,
                "direction": "long",
                "entry_commission": 5.0,
            },
        ]
        trades = [{"pnl": 50}]
        result = calc_portfolio_pnl(positions=positions, trades=trades)

        # entry_commission=5, estimated exit=5, total fees=10
        assert result["fees"] == pytest.approx(10.0)
        assert result["unrealized"] == pytest.approx(100.0)
        assert result["realized"] == pytest.approx(50.0)
        # total = 50 + 100 - 10 = 140
        assert result["total"] == pytest.approx(140.0)

    def test_portfolio_with_explicit_commissions(self):
        positions = [
            {
                "entry_price": 100,
                "current_price": 110,
                "shares": 10,
                "direction": "long",
            },
        ]
        trades = [{"pnl": 50}]
        result = calc_portfolio_pnl(
            positions=positions, trades=trades, total_commissions=15.0
        )

        assert result["fees"] == pytest.approx(15.0)
        # total = 50 + 100 - 15 = 135
        assert result["total"] == pytest.approx(135.0)

    def test_portfolio_mixed_directions(self):
        positions = [
            {
                "entry_price": 100,
                "current_price": 110,
                "shares": 10,
                "direction": "long",
            },
            {
                "entry_price": 200,
                "current_price": 190,
                "shares": 5,
                "direction": "short",
            },
        ]
        trades = []
        result = calc_portfolio_pnl(positions=positions, trades=trades)

        # Long: (110-100)*10 = 100
        # Short: (200-190)*5 = 50
        assert result["unrealized"] == pytest.approx(150.0)

    def test_portfolio_uses_current_price_fallback(self):
        """When current_price is missing, falls back to entry_price."""
        positions = [
            {"entry_price": 100, "shares": 10, "direction": "long"},
        ]
        trades = []
        result = calc_portfolio_pnl(positions=positions, trades=trades)
        # Fallback: current_price = entry_price = 100, so unrealized = 0
        assert result["unrealized"] == pytest.approx(0.0)


# =========================================================================
# Consistency: dict interface matches scalar interface
# =========================================================================


class TestConsistency:
    """Verify that dict wrapper produces same results as scalar function."""

    def test_dict_matches_scalar_long(self):
        pos = {"entry_price": 150.0, "shares": 20, "direction": "long"}
        live_price = 160.0

        scalar_result = calc_position_pnl(
            entry_price=150.0, current_price=160.0, shares=20, direction="long"
        )
        dict_result = calc_position_pnl_from_dict(pos, live_price)

        assert scalar_result == pytest.approx(dict_result)

    def test_dict_matches_scalar_short(self):
        pos = {"entry_price": 200.0, "shares": 5, "direction": "short"}
        live_price = 180.0

        scalar_result = calc_position_pnl(
            entry_price=200.0, current_price=180.0, shares=5, direction="short"
        )
        dict_result = calc_position_pnl_from_dict(pos, live_price)

        assert scalar_result == pytest.approx(dict_result)

    def test_trade_pnl_matches_position_pnl(self):
        """calc_trade_pnl should produce same result as calc_position_pnl with exit=current."""
        entry = 100.0
        exit_price = 115.0
        shares = 10
        direction = "long"

        trade_result = calc_trade_pnl(
            entry_price=entry, exit_price=exit_price, shares=shares, direction=direction
        )
        position_result = calc_position_pnl(
            entry_price=entry,
            current_price=exit_price,
            shares=shares,
            direction=direction,
        )

        assert trade_result == pytest.approx(position_result)
