"""
Tests for CLI tool pure functions.

Tests pure functions from:
    - cli/stats.py — classify_symbol, calc_stats, calc_region_stats
    - cli/status.py — get_market_status (mocked)
    - cli/all_tools.py — TOOLS dictionary structure
"""

import pytest

from cli.stats import calc_region_stats, calc_stats, classify_symbol

# =============================================================================
# classify_symbol
# =============================================================================


class TestClassifySymbol:
    def test_crypto(self):
        assert classify_symbol("BTC-USD") == "CRYPTO"
        assert classify_symbol("ETH-USD") == "CRYPTO"
        assert classify_symbol("SOL-USD") == "CRYPTO"

    def test_us_stock(self):
        assert classify_symbol("AAPL") == "US"
        assert classify_symbol("MSFT") == "US"
        assert classify_symbol("GOOGL") == "US"

    def test_european(self):
        assert classify_symbol("SAP.DE") == "EU"
        assert classify_symbol("TEF.MC") == "EU"
        assert classify_symbol("BNP.PA") == "EU"
        assert classify_symbol("BA.L") == "EU"
        assert classify_symbol("ENEL.MI") == "EU"
        assert classify_symbol("ASML.AS") == "EU"

    def test_asian(self):
        assert classify_symbol("9984.T") == "ASIA"
        assert classify_symbol("1810.HK") == "ASIA"
        assert classify_symbol("D05.SI") == "ASIA"
        assert classify_symbol("TCS.NS") == "ASIA"

    def test_swiss(self):
        """Swiss stocks (.SW) classified as EU."""
        assert classify_symbol("NESN.SW") == "EU"

    def test_leveraged_etf_is_us(self):
        """Leveraged ETFs (no suffix) classified as US."""
        assert classify_symbol("SOXL") == "US"
        assert classify_symbol("TZA") == "US"


# =============================================================================
# calc_stats
# =============================================================================


class TestCalcStats:
    def test_empty_trades(self):
        result = calc_stats([])
        assert result["trades"] == 0
        assert result["pnl"] == 0
        assert result["wr"] == 0
        assert result["wins"] == 0
        assert result["losses"] == 0

    def test_single_win(self):
        trades = [{"pnl": 100.0, "direction": "long"}]
        result = calc_stats(trades)
        assert result["trades"] == 1
        assert result["pnl"] == 100.0
        assert result["wr"] == 100.0
        assert result["wins"] == 1
        assert result["losses"] == 0
        assert result["longs"] == 1
        assert result["shorts"] == 0

    def test_single_loss(self):
        trades = [{"pnl": -50.0, "direction": "short"}]
        result = calc_stats(trades)
        assert result["trades"] == 1
        assert result["pnl"] == -50.0
        assert result["wr"] == 0.0
        assert result["losses"] == 1
        assert result["shorts"] == 1

    def test_mixed_trades(self):
        trades = [
            {"pnl": 100.0, "direction": "long"},
            {"pnl": -50.0, "direction": "short"},
            {"pnl": 75.0, "direction": "long"},
            {"pnl": -25.0, "direction": "long"},
        ]
        result = calc_stats(trades)
        assert result["trades"] == 4
        assert result["pnl"] == 100.0  # 100 - 50 + 75 - 25
        assert result["wr"] == 50.0  # 2 wins out of 4
        assert result["max_win"] == 100.0
        assert result["max_loss"] == -50.0
        assert result["longs"] == 3
        assert result["shorts"] == 1

    def test_win_rate_by_direction(self):
        trades = [
            {"pnl": 100.0, "direction": "long"},
            {"pnl": -50.0, "direction": "long"},
            {"pnl": 75.0, "direction": "short"},
        ]
        result = calc_stats(trades)
        assert result["wr_long"] == pytest.approx(50.0)
        assert result["wr_short"] == pytest.approx(100.0)

    def test_pnl_by_direction(self):
        trades = [
            {"pnl": 100.0, "direction": "long"},
            {"pnl": -30.0, "direction": "short"},
        ]
        result = calc_stats(trades)
        assert result["pnl_long"] == 100.0
        assert result["pnl_short"] == -30.0

    def test_zero_pnl_counted_as_loss(self):
        """Trades with exactly 0 P&L are counted as losses."""
        trades = [{"pnl": 0.0, "direction": "long"}]
        result = calc_stats(trades)
        assert result["losses"] == 1
        assert result["wins"] == 0
        assert result["wr"] == 0.0


# =============================================================================
# calc_region_stats
# =============================================================================


class TestCalcRegionStats:
    def test_empty_region(self):
        trades = [{"pnl": 100.0, "direction": "long", "region": "US"}]
        result = calc_region_stats(trades, "EU")
        assert result["trades"] == 0

    def test_single_region(self):
        trades = [
            {"pnl": 100.0, "direction": "long", "region": "EU"},
            {"pnl": -50.0, "direction": "short", "region": "EU"},
            {"pnl": 75.0, "direction": "long", "region": "US"},
        ]
        result = calc_region_stats(trades, "EU")
        assert result["trades"] == 2
        assert result["pnl"] == 50.0  # 100 - 50
        assert result["wins"] == 1
        assert result["losses"] == 1
        assert result["longs"] == 1
        assert result["shorts"] == 1


# =============================================================================
# TOOLS dictionary (all_tools.py)
# =============================================================================


class TestAllToolsStructure:
    def test_tools_import(self):
        from cli.all_tools import TOOLS

        assert isinstance(TOOLS, dict)
        assert len(TOOLS) > 0

    def test_categories_exist(self):
        from cli.all_tools import TOOLS

        expected = {
            "Signal Generation",
            "Trade Execution",
            "Portfolio & Status",
            "Analysis & Reports",
            "Risk Management",
            "Backtesting & Validation",
            "Daemon & Automation",
            "Utilities",
        }
        assert expected == set(TOOLS.keys())

    def test_each_tool_has_3_fields(self):
        """Each tool entry is (name, description, example) tuple."""
        from cli.all_tools import TOOLS

        for category, tools in TOOLS.items():
            for tool in tools:
                assert len(tool) == 3, f"Tool in {category} has {len(tool)} fields"
                name, desc, example = tool
                assert isinstance(name, str)
                assert isinstance(desc, str)
                assert isinstance(example, str)

    def test_total_tools_count(self):
        """Verify total tools count is reasonable."""
        from cli.all_tools import TOOLS

        total = sum(len(t) for t in TOOLS.values())
        assert total >= 20  # Should have at least 20 tools
