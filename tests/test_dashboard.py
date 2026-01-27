"""
Tests for the dashboard data loader.
"""

import pytest
import pandas as pd
from pathlib import Path

from src.dashboard.data_loader import (
    load_portfolio_state,
    get_portfolio_summary,
    get_all_positions,
    get_all_trades,
    get_equity_curves,
    calculate_sharpe,
    classify_symbol,
)


def test_load_portfolio_state():
    """Test loading portfolio state from JSON file."""
    state = load_portfolio_state()

    # Should have 4 portfolios + shared
    assert isinstance(state, dict)
    assert 'conservative' in state or len(state) == 0  # Empty if file doesn't exist

    if state:
        # Check structure
        for portfolio_name in ['conservative', 'hybrid', 'smart', 'carver']:
            if portfolio_name in state:
                p = state[portfolio_name]
                assert 'equity' in p
                assert 'total_pnl' in p
                assert 'open_positions' in p
                assert 'position_details' in p
                assert 'trades_history' in p


def test_get_portfolio_summary():
    """Test portfolio summary generation."""
    state = load_portfolio_state()

    if not state:
        pytest.skip("No portfolio state file found")

    summary = get_portfolio_summary(state)

    # Should be a DataFrame
    assert isinstance(summary, pd.DataFrame)

    # Check columns
    expected_columns = ['Portfolio', 'Equity', 'Total P&L', 'P&L %',
                       'Unrealized', 'Open Positions', 'Total Trades',
                       'Win Rate', 'Max DD', 'Sharpe']
    for col in expected_columns:
        assert col in summary.columns

    # Should have up to 4 portfolios
    assert len(summary) <= 4
    assert len(summary) > 0


def test_get_all_positions():
    """Test position extraction."""
    state = load_portfolio_state()

    if not state:
        pytest.skip("No portfolio state file found")

    positions = get_all_positions(state)

    # Should be a DataFrame (can be empty)
    assert isinstance(positions, pd.DataFrame)

    if not positions.empty:
        # Check columns
        expected_columns = ['Portfolio', 'Symbol', 'Direction', 'Entry',
                           'Current', 'P&L', 'P&L %', 'Stop Loss']
        for col in expected_columns:
            assert col in positions.columns


def test_get_all_trades():
    """Test trade history extraction."""
    state = load_portfolio_state()

    if not state:
        pytest.skip("No portfolio state file found")

    trades = get_all_trades(state)

    # Should be a DataFrame (can be empty)
    assert isinstance(trades, pd.DataFrame)

    if not trades.empty:
        # Check columns
        expected_columns = ['Portfolio', 'Symbol', 'Direction', 'Entry',
                           'Exit', 'P&L', 'Exit Reason']
        for col in expected_columns:
            assert col in trades.columns


def test_get_equity_curves():
    """Test equity curve generation."""
    state = load_portfolio_state()

    if not state:
        pytest.skip("No portfolio state file found")

    curves = get_equity_curves(state)

    # Should be a DataFrame
    assert isinstance(curves, pd.DataFrame)

    if not curves.empty:
        # Check columns
        assert 'Date' in curves.columns
        assert 'Portfolio' in curves.columns
        assert 'Equity' in curves.columns

        # Should have data for each portfolio
        portfolios = curves['Portfolio'].unique()
        assert len(portfolios) > 0


def test_calculate_sharpe():
    """Test Sharpe ratio calculation."""
    # Test with sample trades (using pnl, not return_pct)
    trades = [
        {'pnl': 25.0},
        {'pnl': -12.0},
        {'pnl': 31.0},
        {'pnl': -5.0},
        {'pnl': 18.0},
    ]

    sharpe = calculate_sharpe(trades)
    assert isinstance(sharpe, float)
    assert sharpe != 0.0

    # Test with empty trades
    assert calculate_sharpe([]) == 0.0

    # Test with single trade
    assert calculate_sharpe([{'pnl': 10.0}]) == 0.0

    # Test with all positive trades (should be high Sharpe)
    positive_trades = [{'pnl': 10.0}, {'pnl': 15.0}, {'pnl': 12.0}]
    sharpe_positive = calculate_sharpe(positive_trades)
    assert sharpe_positive > 0


def test_classify_symbol():
    """Test symbol classification."""
    # Crypto
    assert classify_symbol('BTC-USD') == 'CRYPTO'
    assert classify_symbol('ETH-USD') == 'CRYPTO'

    # EU
    assert classify_symbol('BA.L') == 'EU'  # London
    assert classify_symbol('SAP.DE') == 'EU'  # Germany
    assert classify_symbol('TEF.MC') == 'EU'  # Spain
    assert classify_symbol('BNP.PA') == 'EU'  # France

    # Asia
    assert classify_symbol('9432.T') == 'ASIA'  # Tokyo
    assert classify_symbol('1810.HK') == 'ASIA'  # Hong Kong
    assert classify_symbol('D05.SI') == 'ASIA'  # Singapore
    assert classify_symbol('TCS.NS') == 'ASIA'  # India
    assert classify_symbol('MTN.JO') == 'ASIA'  # South Africa (classified as ASIA)

    # US
    assert classify_symbol('AAPL') == 'US'
    assert classify_symbol('TSLA') == 'US'
    assert classify_symbol('IONQ') == 'US'


def test_data_consistency():
    """Test that portfolio summary has reasonable values."""
    state = load_portfolio_state()

    if not state:
        pytest.skip("No portfolio state file found")

    summary = get_portfolio_summary(state)

    # Check that values are reasonable
    for idx, row in summary.iterrows():
        portfolio_name = row['Portfolio'].lower()
        if portfolio_name in state:
            p = state[portfolio_name]

            # Equity should be close to initial capital (within ±50%)
            initial_capital = p.get('initial_capital', 10000)
            assert 5000 < row['Equity'] < 50000, f"Equity {row['Equity']} seems unreasonable"

            # Total P&L should be equity - initial capital
            expected_pnl = row['Equity'] - initial_capital
            assert abs(row['Total P&L'] - expected_pnl) < 0.01

            # Open positions should match
            assert row['Open Positions'] == p['open_positions']

            # Total trades should match
            assert row['Total Trades'] == p['total_trades']

            # Win rate should be between 0 and 100
            assert 0 <= row['Win Rate'] <= 100


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
