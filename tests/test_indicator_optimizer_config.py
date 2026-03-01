"""Test indicator optimizer configuration."""

from backtests.indicator_optimizer_config import (
    INDICATOR_PARAMS,
    check_constraints,
    load_market_groups,
)


class TestParamRanges:
    def test_twenty_params_defined(self):
        assert len(INDICATOR_PARAMS) == 20

    def test_all_have_valid_types(self):
        for p in INDICATOR_PARAMS:
            assert p.type in ("int", "float")

    def test_ranges_valid(self):
        for p in INDICATOR_PARAMS:
            assert p.low < p.high
            assert p.low <= p.default <= p.high

    def test_defaults_satisfy_constraints(self):
        defaults = {p.name: p.default for p in INDICATOR_PARAMS}
        assert check_constraints(defaults)


class TestConstraints:
    def test_valid_params(self):
        params = {
            "ema_fast": 9,
            "ema_medium": 21,
            "ema_trend": 50,
            "macd_fast": 12,
            "macd_slow": 26,
        }
        assert check_constraints(params) is True

    def test_ema_order_violated(self):
        params = {"ema_fast": 20, "ema_medium": 15, "ema_trend": 50}
        assert check_constraints(params) is False

    def test_macd_order_violated(self):
        params = {"macd_fast": 30, "macd_slow": 20}
        assert check_constraints(params) is False

    def test_roc_order_violated(self):
        params = {"roc_short": 15, "roc_medium": 10, "roc_long": 20}
        assert check_constraints(params) is False

    def test_kama_order_violated(self):
        params = {"kama_fast": 30, "kama_slow": 10}
        assert check_constraints(params) is False

    def test_roc_and_kama_valid(self):
        params = {"roc_short": 5, "roc_medium": 10, "roc_long": 20, "kama_fast": 2, "kama_slow": 30}
        assert check_constraints(params) is True

    def test_missing_keys_ignored(self):
        assert check_constraints({}) is True


class TestMarketGroups:
    def test_load_returns_dict(self):
        groups = load_market_groups()
        assert isinstance(groups, dict)

    def test_expected_markets_present(self):
        groups = load_market_groups()
        if groups:  # Only if watchlist exists
            # At minimum crypto and some stock market should exist
            assert len(groups) >= 2
