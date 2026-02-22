"""Tests for commission-aware entry filter."""

from unittest.mock import MagicMock

from src.core.entry_filters import check_commission_viable


class TestCheckCommissionViable:
    """Test commission viability filter."""

    def _make_config(self, threshold_pct: float = 1.5) -> MagicMock:
        config = MagicMock()
        config.commission_threshold_pct = threshold_pct
        config.commissions = None  # Uses production defaults
        config.leveraged_etfs = frozenset()
        return config

    def test_allows_normal_stock_trade(self):
        """$1000 position in AAPL: commission ~$1 = 0.1% < 1.5%."""
        config = self._make_config()
        ok, reason = check_commission_viable(
            signal={"price": 200.0},
            position_value=1000.0,
            symbol="AAPL",
            config=config,
        )
        assert ok is True

    def test_blocks_tiny_position(self):
        """$50 position: $1 min commission = 2% > 1.5%."""
        config = self._make_config()
        ok, reason = check_commission_viable(
            signal={"price": 50.0},
            position_value=50.0,
            symbol="SMALL",
            config=config,
        )
        assert ok is False
        assert "COMMISSION_HIGH" in reason

    def test_zero_price_blocks_entry(self):
        """L7 fix: zero price is invalid, fail-close instead of fail-open."""
        config = self._make_config()
        ok, reason = check_commission_viable(
            signal={"price": 0.0},
            position_value=1000.0,
            symbol="AAPL",
            config=config,
        )
        assert ok is False
        assert "Invalid price/value" in reason

    def test_zero_position_value_blocks_entry(self):
        """L7 fix: zero position value is invalid, fail-close instead of fail-open."""
        config = self._make_config()
        ok, reason = check_commission_viable(
            signal={"price": 100.0},
            position_value=0.0,
            symbol="AAPL",
            config=config,
        )
        assert ok is False
        assert "Invalid price/value" in reason

    def test_threshold_zero_disables_filter(self):
        """threshold=0 means disabled -- always allows."""
        config = self._make_config(threshold_pct=0.0)
        ok, _ = check_commission_viable(
            signal={"price": 50.0},
            position_value=50.0,
            symbol="SMALL",
            config=config,
        )
        assert ok is True

    def test_crypto_commission(self):
        """BTC-USD $200 position: 0.14% * 2 = 0.28% < 1.5%."""
        config = self._make_config()
        ok, _ = check_commission_viable(
            signal={"price": 50000.0},
            position_value=200.0,
            symbol="BTC-USD",
            config=config,
        )
        assert ok is True

    def test_reason_includes_percentages(self):
        config = self._make_config(threshold_pct=0.5)
        ok, reason = check_commission_viable(
            signal={"price": 50.0},
            position_value=50.0,
            symbol="TINY",
            config=config,
        )
        assert ok is False
        assert ">" in reason

    def test_leveraged_etf(self):
        config = self._make_config()
        config.leveraged_etfs = frozenset(["SOXL"])
        ok, _ = check_commission_viable(
            signal={"price": 25.0},
            position_value=500.0,
            symbol="SOXL",
            config=config,
        )
        assert ok is True

    def test_borderline_at_threshold(self):
        config = self._make_config(threshold_pct=100.0)
        ok, _ = check_commission_viable(
            signal={"price": 1.0},
            position_value=10.0,
            symbol="PENNY",
            config=config,
        )
        assert ok is True

    def test_missing_price_key_blocks_entry(self):
        """L7 fix: missing price defaults to 0, which is invalid -> fail-close."""
        config = self._make_config()
        ok, reason = check_commission_viable(
            signal={},
            position_value=1000.0,
            symbol="AAPL",
            config=config,
        )
        assert ok is False
        assert "Invalid price/value" in reason
