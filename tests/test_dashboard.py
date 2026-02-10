"""
Tests for the dashboard data loader.
"""

import pandas as pd
import pytest

from src.dashboard.data_loader import (
    calculate_sharpe,
    classify_symbol,
    get_all_positions,
    get_all_trades,
    get_equity_curves,
    get_portfolio_summary,
    load_portfolio_state,
)

# =============================================================================
# FIXTURES
# =============================================================================


@pytest.fixture
def mock_portfolio_state():
    """Create mock portfolio state for testing without external file dependency."""
    return {
        "conservative": {
            "equity": 10250.50,
            "total_pnl": 250.50,
            "initial_capital": 10000,
            "open_positions": 2,
            "total_trades": 5,
            "win_rate": 60.0,
            "max_drawdown": 0.015,  # 1.5%
            "position_details": [
                {
                    "symbol": "AAPL",
                    "direction": "long",
                    "entry_price": 150.0,
                    "current_price": 155.0,
                    "shares": 10,
                    "pnl": 50.0,
                    "pnl_pct": 3.33,
                    "stop_loss": 145.0,
                    "at_breakeven": False,
                    "signal_quality": "GOOD",
                    "signal_score": 45,
                    "entry_time": "2026-01-15T10:30:00",
                    "entry_commission": 1.0,
                },
                {
                    "symbol": "BTC-USD",
                    "direction": "long",
                    "entry_price": 42000.0,
                    "current_price": 42500.0,
                    "shares": 0.1,
                    "pnl": 50.0,
                    "pnl_pct": 1.19,
                    "stop_loss": 40000.0,
                    "at_breakeven": True,
                    "signal_quality": "EXCELLENT",
                    "signal_score": 65,
                    "entry_time": "2026-01-14T14:00:00",
                    "entry_commission": 2.0,
                },
            ],
            "trades_history": [
                {
                    "symbol": "MSFT",
                    "direction": "long",
                    "entry_price": 380.0,
                    "exit_price": 395.0,
                    "shares": 5,
                    "pnl": 75.0,
                    "pnl_pct": 3.95,
                    "exit_reason": "target",
                    "entry_time": "2026-01-10T09:30:00",
                    "exit_time": "2026-01-12T15:00:00",
                    "holding_hours": 53.5,
                },
                {
                    "symbol": "GOOGL",
                    "direction": "long",
                    "entry_price": 140.0,
                    "exit_price": 135.0,
                    "shares": 10,
                    "pnl": -50.0,
                    "pnl_pct": -3.57,
                    "exit_reason": "stop_loss",
                    "entry_time": "2026-01-08T10:00:00",
                    "exit_time": "2026-01-09T11:30:00",
                    "holding_hours": 25.5,
                },
                {
                    "symbol": "NVDA",
                    "direction": "long",
                    "entry_price": 480.0,
                    "exit_price": 510.0,
                    "shares": 3,
                    "pnl": 90.0,
                    "pnl_pct": 6.25,
                    "exit_reason": "target",
                    "entry_time": "2026-01-05T11:00:00",
                    "exit_time": "2026-01-07T14:00:00",
                    "holding_hours": 51.0,
                },
                {
                    "symbol": "TSLA",
                    "direction": "long",
                    "entry_price": 250.0,
                    "exit_price": 260.0,
                    "shares": 4,
                    "pnl": 40.0,
                    "pnl_pct": 4.0,
                    "exit_reason": "target",
                    "entry_time": "2026-01-03T09:45:00",
                    "exit_time": "2026-01-04T16:00:00",
                    "holding_hours": 30.25,
                },
                {
                    "symbol": "AMD",
                    "direction": "long",
                    "entry_price": 120.0,
                    "exit_price": 115.0,
                    "shares": 8,
                    "pnl": -40.0,
                    "pnl_pct": -4.17,
                    "exit_reason": "stop_loss",
                    "entry_time": "2026-01-02T10:00:00",
                    "exit_time": "2026-01-02T15:00:00",
                    "holding_hours": 5.0,
                },
            ],
        },
        "hybrid": {
            "equity": 10150.25,
            "total_pnl": 150.25,
            "initial_capital": 10000,
            "open_positions": 1,
            "total_trades": 3,
            "win_rate": 66.67,
            "max_drawdown": 0.012,
            "position_details": [
                {
                    "symbol": "BA.L",
                    "direction": "long",
                    "entry_price": 180.0,
                    "current_price": 185.0,
                    "shares": 20,
                    "pnl": 100.0,
                    "pnl_pct": 2.78,
                    "stop_loss": 175.0,
                    "at_breakeven": False,
                    "signal_quality": "GOOD",
                    "signal_score": 50,
                    "entry_time": "2026-01-16T08:00:00",
                    "entry_commission": 1.5,
                },
            ],
            "trades_history": [
                {
                    "symbol": "ETH-USD",
                    "direction": "long",
                    "entry_price": 2200.0,
                    "exit_price": 2280.0,
                    "shares": 0.5,
                    "pnl": 40.0,
                    "pnl_pct": 3.64,
                    "exit_reason": "target",
                    "entry_time": "2026-01-11T12:00:00",
                    "exit_time": "2026-01-13T08:00:00",
                    "holding_hours": 44.0,
                },
                {
                    "symbol": "PLTR",
                    "direction": "long",
                    "entry_price": 22.0,
                    "exit_price": 23.5,
                    "shares": 100,
                    "pnl": 150.0,
                    "pnl_pct": 6.82,
                    "exit_reason": "target",
                    "entry_time": "2026-01-06T10:30:00",
                    "exit_time": "2026-01-08T11:00:00",
                    "holding_hours": 48.5,
                },
                {
                    "symbol": "IONQ",
                    "direction": "long",
                    "entry_price": 10.0,
                    "exit_price": 9.5,
                    "shares": 50,
                    "pnl": -25.0,
                    "pnl_pct": -5.0,
                    "exit_reason": "stop_loss",
                    "entry_time": "2026-01-04T09:30:00",
                    "exit_time": "2026-01-04T14:30:00",
                    "holding_hours": 5.0,
                },
            ],
        },
        "smart": {
            "equity": 10320.00,
            "total_pnl": 320.00,
            "initial_capital": 10000,
            "open_positions": 1,
            "total_trades": 4,
            "win_rate": 75.0,
            "max_drawdown": 0.008,
            "position_details": [
                {
                    "symbol": "SOL-USD",
                    "direction": "long",
                    "entry_price": 95.0,
                    "current_price": 100.0,
                    "shares": 5,
                    "pnl": 25.0,
                    "pnl_pct": 5.26,
                    "stop_loss": 90.0,
                    "at_breakeven": True,
                    "signal_quality": "EXCELLENT",
                    "signal_score": 70,
                    "entry_time": "2026-01-15T16:00:00",
                    "entry_commission": 0.5,
                },
            ],
            "trades_history": [
                {
                    "symbol": "9432.T",
                    "direction": "long",
                    "entry_price": 3500.0,
                    "exit_price": 3650.0,
                    "shares": 2,
                    "pnl": 300.0,
                    "pnl_pct": 4.29,
                    "exit_reason": "target",
                    "entry_time": "2026-01-09T01:00:00",
                    "exit_time": "2026-01-11T03:00:00",
                    "holding_hours": 50.0,
                },
                {
                    "symbol": "RKLB",
                    "direction": "long",
                    "entry_price": 5.0,
                    "exit_price": 5.4,
                    "shares": 200,
                    "pnl": 80.0,
                    "pnl_pct": 8.0,
                    "exit_reason": "target",
                    "entry_time": "2026-01-07T09:30:00",
                    "exit_time": "2026-01-08T10:00:00",
                    "holding_hours": 24.5,
                },
                {
                    "symbol": "HOOD",
                    "direction": "long",
                    "entry_price": 15.0,
                    "exit_price": 15.6,
                    "shares": 50,
                    "pnl": 30.0,
                    "pnl_pct": 4.0,
                    "exit_reason": "target",
                    "entry_time": "2026-01-05T10:00:00",
                    "exit_time": "2026-01-06T11:00:00",
                    "holding_hours": 25.0,
                },
                {
                    "symbol": "QBTS",
                    "direction": "long",
                    "entry_price": 3.0,
                    "exit_price": 2.8,
                    "shares": 100,
                    "pnl": -20.0,
                    "pnl_pct": -6.67,
                    "exit_reason": "stop_loss",
                    "entry_time": "2026-01-03T09:30:00",
                    "exit_time": "2026-01-03T12:00:00",
                    "holding_hours": 2.5,
                },
            ],
        },
        "carver": {
            "equity": 10180.00,
            "total_pnl": 180.00,
            "initial_capital": 10000,
            "open_positions": 0,
            "total_trades": 3,
            "win_rate": 66.67,
            "max_drawdown": 0.010,
            "position_details": [],
            "trades_history": [
                {
                    "symbol": "TEF.MC",
                    "direction": "long",
                    "entry_price": 4.0,
                    "exit_price": 4.2,
                    "shares": 500,
                    "pnl": 100.0,
                    "pnl_pct": 5.0,
                    "exit_reason": "target",
                    "entry_time": "2026-01-12T09:00:00",
                    "exit_time": "2026-01-14T10:00:00",
                    "holding_hours": 49.0,
                },
                {
                    "symbol": "SAP.DE",
                    "direction": "long",
                    "entry_price": 180.0,
                    "exit_price": 188.0,
                    "shares": 10,
                    "pnl": 80.0,
                    "pnl_pct": 4.44,
                    "exit_reason": "target",
                    "entry_time": "2026-01-08T08:30:00",
                    "exit_time": "2026-01-10T09:30:00",
                    "holding_hours": 49.0,
                },
                {
                    "symbol": "D05.SI",
                    "direction": "long",
                    "entry_price": 35.0,
                    "exit_price": 34.0,
                    "shares": 50,
                    "pnl": -50.0,
                    "pnl_pct": -2.86,
                    "exit_reason": "stop_loss",
                    "entry_time": "2026-01-05T01:00:00",
                    "exit_time": "2026-01-05T05:00:00",
                    "holding_hours": 4.0,
                },
            ],
        },
    }


# =============================================================================
# TESTS
# =============================================================================


def test_load_portfolio_state():
    """Test loading portfolio state from JSON file."""
    state = load_portfolio_state()

    # V4 state structure has portfolios nested under 'portfolios' key
    assert isinstance(state, dict)

    # Handle both V3 (flat) and V4 (nested) structures
    if "portfolios" in state:
        # V4 structure: state['portfolios']['conservative']
        portfolios = state["portfolios"]
    else:
        # V3 structure: state['conservative'] or empty
        portfolios = state

    assert (
        "conservative" in portfolios or len(portfolios) == 0
    )  # Empty if file doesn't exist

    if portfolios and "conservative" in portfolios:
        # Check structure
        for portfolio_name in ["conservative", "hybrid", "smart", "carver"]:
            if portfolio_name in portfolios:
                p = portfolios[portfolio_name]
                assert "equity" in p
                assert "total_pnl" in p
                assert "open_positions" in p
                assert "position_details" in p


def test_get_portfolio_summary(mock_portfolio_state):
    """Test portfolio summary generation."""
    summary = get_portfolio_summary(mock_portfolio_state)

    # Should be a DataFrame
    assert isinstance(summary, pd.DataFrame)

    # Check columns
    expected_columns = [
        "Portfolio",
        "Equity",
        "Total P&L",
        "P&L %",
        "Unrealized",
        "Open Positions",
        "Total Trades",
        "Win Rate",
        "Max DD",
        "Sharpe",
    ]
    for col in expected_columns:
        assert col in summary.columns

    # Should have 4 portfolios
    assert len(summary) == 4


def test_get_all_positions(mock_portfolio_state):
    """Test position extraction."""
    positions = get_all_positions(mock_portfolio_state)

    # Should be a DataFrame
    assert isinstance(positions, pd.DataFrame)

    # Mock data has 4 open positions (2 CON, 1 HYB, 1 SMA, 0 CAR)
    assert len(positions) == 4

    # Check columns
    expected_columns = [
        "Portfolio",
        "Symbol",
        "Direction",
        "Entry",
        "Current",
        "P&L",
        "P&L %",
        "Stop Loss",
    ]
    for col in expected_columns:
        assert col in positions.columns

    # Verify specific position data
    aapl_pos = positions[positions["Symbol"] == "AAPL"]
    assert len(aapl_pos) == 1
    assert aapl_pos.iloc[0]["Entry"] == 150.0
    assert aapl_pos.iloc[0]["Current"] == 155.0


def test_get_all_trades(mock_portfolio_state):
    """Test trade history extraction."""
    trades = get_all_trades(mock_portfolio_state)

    # Should be a DataFrame
    assert isinstance(trades, pd.DataFrame)

    # Mock data has 15 trades total (5 CON, 3 HYB, 4 SMA, 3 CAR)
    assert len(trades) == 15

    # Check columns
    expected_columns = [
        "Portfolio",
        "Symbol",
        "Direction",
        "Entry",
        "Exit",
        "P&L",
        "Exit Reason",
    ]
    for col in expected_columns:
        assert col in trades.columns

    # Verify specific trade data
    msft_trade = trades[trades["Symbol"] == "MSFT"]
    assert len(msft_trade) == 1
    assert msft_trade.iloc[0]["Entry"] == 380.0
    assert msft_trade.iloc[0]["Exit"] == 395.0
    assert msft_trade.iloc[0]["P&L"] == 75.0


def test_get_equity_curves(mock_portfolio_state):
    """Test equity curve generation."""
    curves = get_equity_curves(mock_portfolio_state)

    # Should be a DataFrame
    assert isinstance(curves, pd.DataFrame)

    # Check columns
    assert "Date" in curves.columns
    assert "Portfolio" in curves.columns
    assert "Equity" in curves.columns

    # Should have data for all 4 portfolios
    portfolios = curves["Portfolio"].unique()
    assert len(portfolios) == 4
    assert "CONSERVATIVE" in portfolios
    assert "HYBRID" in portfolios
    assert "SMART" in portfolios
    assert "CARVER" in portfolios


def test_calculate_sharpe():
    """Test Sharpe ratio calculation (uses pnl_pct, annualized, 5% risk-free)."""
    # Test with sample trades using pnl_pct (percentage returns)
    trades = [
        {"pnl_pct": 2.5},
        {"pnl_pct": -1.2},
        {"pnl_pct": 3.1},
        {"pnl_pct": -0.5},
        {"pnl_pct": 1.8},
    ]

    sharpe = calculate_sharpe(trades)
    assert isinstance(sharpe, float)
    assert sharpe != 0.0

    # Test with empty trades
    assert calculate_sharpe([]) == 0.0

    # Test with single trade
    assert calculate_sharpe([{"pnl_pct": 1.0}]) == 0.0

    # Test with all positive trades (should be high Sharpe)
    positive_trades = [{"pnl_pct": 1.0}, {"pnl_pct": 1.5}, {"pnl_pct": 1.2}]
    sharpe_positive = calculate_sharpe(positive_trades)
    assert sharpe_positive > 0

    # Test that trades without pnl_pct fall back to 0 (low/zero Sharpe)
    no_pct_trades = [{"pnl": 25.0}, {"pnl": -12.0}, {"pnl": 31.0}]
    sharpe_no_pct = calculate_sharpe(no_pct_trades)
    assert sharpe_no_pct == 0.0  # All pnl_pct default to 0, so std=0 -> Sharpe=0


def test_classify_symbol():
    """Test symbol classification."""
    # Crypto
    assert classify_symbol("BTC-USD") == "CRYPTO"
    assert classify_symbol("ETH-USD") == "CRYPTO"

    # EU
    assert classify_symbol("BA.L") == "EU"  # London
    assert classify_symbol("SAP.DE") == "EU"  # Germany
    assert classify_symbol("TEF.MC") == "EU"  # Spain
    assert classify_symbol("BNP.PA") == "EU"  # France

    # Asia
    assert classify_symbol("9432.T") == "ASIA"  # Tokyo
    assert classify_symbol("1810.HK") == "ASIA"  # Hong Kong
    assert classify_symbol("D05.SI") == "ASIA"  # Singapore
    assert classify_symbol("TCS.NS") == "ASIA"  # India
    assert classify_symbol("MTN.JO") == "EMERGING"  # South Africa (emerging market)

    # Futures
    assert classify_symbol("MES-FUT") == "FUTURES"
    assert classify_symbol("MNQ-FUT") == "FUTURES"

    # Forex
    assert classify_symbol("EURUSD-FX") == "FOREX"
    assert classify_symbol("GBPUSD-FX") == "FOREX"

    # CFDs
    assert classify_symbol("IBUS500-CFD") == "CFD"
    assert classify_symbol("IBDE40-CFD") == "CFD"

    # US
    assert classify_symbol("AAPL") == "US"
    assert classify_symbol("TSLA") == "US"
    assert classify_symbol("IONQ") == "US"


def test_data_consistency(mock_portfolio_state):
    """Test that portfolio summary has reasonable values."""
    summary = get_portfolio_summary(mock_portfolio_state)

    # Check that values are reasonable
    for idx, row in summary.iterrows():
        portfolio_name = row["Portfolio"].lower()
        if portfolio_name in mock_portfolio_state:
            p = mock_portfolio_state[portfolio_name]

            # Equity should be close to initial capital (within +/-50%)
            assert (
                5000 < row["Equity"] < 50000
            ), f"Equity {row['Equity']} seems unreasonable"

            # Open positions should match
            assert row["Open Positions"] == p["open_positions"]

            # Total trades should match
            assert row["Total Trades"] == p["total_trades"]

            # Win rate should be between 0 and 100
            assert 0 <= row["Win Rate"] <= 100


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
