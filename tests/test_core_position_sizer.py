"""
Tests for src.core.position_sizer - Standard, SMART A5, and CARVER sizing.

Golden values computed by hand from paper_trader_v3.py formulas.
"""

import pytest

from src.core.position_sizer import (
    calculate_carver_size,
    calculate_forex_size,
    calculate_smart_size,
    calculate_standard_size,
    get_transition_multiplier,
)
from src.core.trading_config import CarverConfig, SmartConfig, TradingConfig


def make_config(**kwargs) -> TradingConfig:
    return TradingConfig.from_overrides(**kwargs)


# =============================================================================
# Standard Sizing (Golden Values)
# =============================================================================


class TestStandardSize:
    @pytest.mark.parametrize(
        "equity,price,pct,expected",
        [
            # equity * (pct/100) / price
            (10000, 100.0, 20.0, 20.0),  # 10000*0.20/100 = 20
            (10000, 50.0, 20.0, 40.0),  # 10000*0.20/50 = 40
            (10000, 200.0, 20.0, 10.0),  # 10000*0.20/200 = 10
            (10000, 50000.0, 20.0, 0.04),  # BTC: 10000*0.20/50000 = 0.04
            (10000, 100.0, 15.0, 15.0),  # 15% position: 10000*0.15/100 = 15
            (20000, 100.0, 20.0, 40.0),  # 20K equity: 20000*0.20/100 = 40
            (5000, 25.0, 20.0, 40.0),  # 5K equity: 5000*0.20/25 = 40
        ],
    )
    def test_standard_golden(self, equity, price, pct, expected):
        result = calculate_standard_size(equity, price, pct)
        assert result == pytest.approx(expected)

    def test_zero_equity(self):
        assert calculate_standard_size(0, 100.0) == 0.0

    def test_zero_price(self):
        assert calculate_standard_size(10000, 0.0) == 0.0

    def test_negative_equity(self):
        assert calculate_standard_size(-1000, 100.0) == 0.0

    def test_negative_price(self):
        assert calculate_standard_size(10000, -100.0) == 0.0


# =============================================================================
# SMART A5 Sizing
# =============================================================================


class TestSmartSize:
    def test_disabled_returns_base(self):
        """When A5 is disabled (default), returns base_shares unchanged."""
        config = make_config(smart=SmartConfig(dynamic_sizing_enabled=False))
        result = calculate_smart_size(100.0, 90.0, config)
        assert result == 100.0

    def test_enabled_excellent_score(self):
        """Score >= 80 (excellent) → 100% of base."""
        config = make_config(
            smart=SmartConfig(
                dynamic_sizing_enabled=True,
                score_size_excellent=80,
                score_size_good=60,
                score_size_fair=40,
            )
        )
        result = calculate_smart_size(100.0, 85.0, config)
        assert result == pytest.approx(100.0)

    def test_enabled_good_score(self):
        """Score >= 60 but < 80 → 75% of base."""
        config = make_config(
            smart=SmartConfig(
                dynamic_sizing_enabled=True,
                score_size_excellent=80,
                score_size_good=60,
                score_size_fair=40,
            )
        )
        result = calculate_smart_size(100.0, 65.0, config)
        assert result == pytest.approx(75.0)

    def test_enabled_fair_score(self):
        """Score >= 40 but < 60 → 50% of base."""
        config = make_config(
            smart=SmartConfig(
                dynamic_sizing_enabled=True,
                score_size_excellent=80,
                score_size_good=60,
                score_size_fair=40,
            )
        )
        result = calculate_smart_size(100.0, 45.0, config)
        assert result == pytest.approx(50.0)

    def test_enabled_low_score(self):
        """Score < 40 → 25% of base."""
        config = make_config(
            smart=SmartConfig(
                dynamic_sizing_enabled=True,
                score_size_excellent=80,
                score_size_good=60,
                score_size_fair=40,
            )
        )
        result = calculate_smart_size(100.0, 30.0, config)
        assert result == pytest.approx(25.0)

    def test_negative_score_uses_abs(self):
        """Negative scores are converted to absolute value."""
        config = make_config(
            smart=SmartConfig(
                dynamic_sizing_enabled=True,
                score_size_excellent=80,
                score_size_good=60,
                score_size_fair=40,
            )
        )
        result = calculate_smart_size(100.0, -85.0, config)
        assert result == pytest.approx(100.0)  # abs(-85) >= 80

    def test_negative_base_shares_returns_zero(self):
        """Negative base_shares should return 0.0 (safety guard)."""
        config = make_config(smart=SmartConfig(dynamic_sizing_enabled=True))
        assert calculate_smart_size(-10.0, 85.0, config) == 0.0

    def test_zero_base_shares_returns_zero(self):
        """Zero base_shares should return 0.0."""
        config = make_config(smart=SmartConfig(dynamic_sizing_enabled=True))
        assert calculate_smart_size(0.0, 85.0, config) == 0.0


# =============================================================================
# CARVER Sizing (Golden Values)
# =============================================================================


class TestCarverSize:
    def test_default_kelly_no_trades(self):
        """
        No trade history → default Kelly fraction → base sizing.

        equity=10000, price=100, atr=5, no trades → kelly=0.02 (default)
            risk_amount = 10000 * (1.0/100) = 100
            stop_distance = 5 * 1.5 = 7.5
            base_shares = 100 / 7.5 = 13.333
            adjusted = 13.333 * (0.02 / 0.02) = 13.333
            final = 13.333 * 1.0 = 13.333
            max_shares = 10000 * (20/100) / 100 = 20
            result = min(13.333, 20) = 13.333
        """
        config = make_config()
        result = calculate_carver_size(
            equity=10000,
            entry_price=100.0,
            atr=5.0,
            trades_pnl=[],
            config=config,
        )
        assert result == pytest.approx(13.333, abs=0.01)

    def test_high_kelly_increases_size(self):
        """
        With many winning trades → higher Kelly → bigger position.

        60% WR, avg_win=100, avg_loss=50 → Kelly caps at 0.10
            adjusted = base * (0.10/0.02) = base * 5
        """
        config = make_config()
        pnl = [100] * 12 + [-50] * 8
        result_with_kelly = calculate_carver_size(
            equity=10000,
            entry_price=100.0,
            atr=5.0,
            trades_pnl=pnl,
            config=config,
        )
        result_no_kelly = calculate_carver_size(
            equity=10000,
            entry_price=100.0,
            atr=5.0,
            trades_pnl=[],
            config=config,
        )
        assert result_with_kelly > result_no_kelly

    def test_transition_multiplier(self):
        """
        Transition multiplier scales position size.

        Same as no-trades case but with 0.5x multiplier:
            base = 13.333
            final = 13.333 * 0.5 = 6.667
        """
        config = make_config()
        result = calculate_carver_size(
            equity=10000,
            entry_price=100.0,
            atr=5.0,
            trades_pnl=[],
            config=config,
            transition_multiplier=0.5,
        )
        assert result == pytest.approx(6.667, abs=0.01)

    def test_capped_at_max_position(self):
        """Position size capped at max_position_pct of equity."""
        config = make_config(
            carver=CarverConfig(
                atr_risk_pct=5.0,  # Very aggressive → large position
                atr_multiplier=0.5,  # Tight stop → more shares
                max_position_pct=20.0,
            )
        )
        result = calculate_carver_size(
            equity=10000,
            entry_price=100.0,
            atr=5.0,
            trades_pnl=[],
            config=config,
        )
        max_shares = 10000 * 0.20 / 100.0  # 20 shares
        assert result <= max_shares + 0.01

    def test_zero_atr(self):
        config = make_config()
        assert calculate_carver_size(10000, 100.0, 0.0, [], config) == 0.0

    def test_zero_equity(self):
        config = make_config()
        assert calculate_carver_size(0, 100.0, 5.0, [], config) == 0.0

    def test_zero_price(self):
        config = make_config()
        assert calculate_carver_size(10000, 0.0, 5.0, [], config) == 0.0

    def test_high_atr_reduces_size(self):
        """Higher ATR (more volatile) → fewer shares."""
        config = make_config()
        size_low_atr = calculate_carver_size(10000, 100.0, 2.0, [], config)
        size_high_atr = calculate_carver_size(10000, 100.0, 10.0, [], config)
        assert size_low_atr > size_high_atr


# =============================================================================
# Transition Multiplier
# =============================================================================


class TestTransitionMultiplier:
    def test_all_states(self):
        config = make_config()
        expected = {
            "BULL_EARLY": 1.0,
            "BULL_ESTABLISHED": 1.0,
            "BULL_LATE": 0.5,
            "BEAR_EARLY": 1.0,
            "BEAR_ESTABLISHED": 1.0,
            "BEAR_LATE": 0.5,
            "SIDEWAYS": 0.7,
        }
        for state, expected_mult in expected.items():
            result = get_transition_multiplier(state, config)
            assert result == pytest.approx(expected_mult), f"Failed for {state}"

    def test_unknown_state_defaults_to_1(self):
        config = make_config()
        assert get_transition_multiplier("UNKNOWN", config) == 1.0

    def test_empty_string_defaults_to_1(self):
        config = make_config()
        assert get_transition_multiplier("", config) == 1.0

    def test_custom_multipliers(self):
        config = make_config(
            carver=CarverConfig(
                bull_early_multiplier=0.8,
                sideways_multiplier=0.5,
            )
        )
        assert get_transition_multiplier("BULL_EARLY", config) == 0.8
        assert get_transition_multiplier("SIDEWAYS", config) == 0.5


# =============================================================================
# Property-based tests
# =============================================================================


class TestPositionSizerProperties:
    def test_standard_size_always_non_negative(self):
        """Position size is always >= 0."""
        for equity in [0, 1000, 10000, 100000]:
            for price in [0, 1, 100, 50000]:
                result = calculate_standard_size(float(equity), float(price))
                assert result >= 0

    def test_standard_size_scales_with_equity(self):
        """Doubling equity doubles position size."""
        s1 = calculate_standard_size(10000, 100.0)
        s2 = calculate_standard_size(20000, 100.0)
        assert s2 == pytest.approx(s1 * 2)

    def test_standard_size_inversely_proportional_to_price(self):
        """Doubling price halves number of shares."""
        s1 = calculate_standard_size(10000, 100.0)
        s2 = calculate_standard_size(10000, 200.0)
        assert s2 == pytest.approx(s1 / 2)

    def test_carver_size_always_non_negative(self):
        """CARVER position size always >= 0."""
        config = make_config()
        for atr in [0, 1, 5, 20]:
            result = calculate_carver_size(10000, 100.0, float(atr), [], config)
            assert result >= 0

    def test_carver_size_never_exceeds_cap(self):
        """CARVER never exceeds max_position_pct."""
        config = make_config(carver=CarverConfig(max_position_pct=20.0))
        # Even with extreme Kelly, should be capped
        pnl = [1000] * 16 + [-10] * 4  # Extreme win rate
        result = calculate_carver_size(10000, 100.0, 5.0, pnl, config)
        max_shares = 10000 * 0.20 / 100.0  # 20 shares
        assert result <= max_shares + 0.01

    def test_smart_size_never_exceeds_base(self):
        """SMART A5 never gives MORE than base (only reduces)."""
        config = make_config(smart=SmartConfig(dynamic_sizing_enabled=True))
        for score in range(0, 101, 10):
            result = calculate_smart_size(100.0, float(score), config)
            assert result <= 100.0

    def test_forex_size_jpy_detection_with_fx_suffix(self):
        """USDJPY-FX format (ends with -FX, not JPY) must still detect JPY.

        Bug: endswith("JPY") fails for "USDJPY-FX". Fix: "JPY" in symbol.
        With JPY pairs, pip_value = pip_size / price (converted to USD).

        equity=10000, price=155.0, atr=1.5, risk_pct=1.0
            risk_amount = 10000 * 0.01 = 100 USD
            pip_size = 0.01 (JPY), stop_pips = 1.5 / 0.01 = 150
            pip_value_per_unit = 0.01 / 155.0 = 0.0000645
            units = 100 / (0.0000645 * 150) = 10,333
            Rounded to 1000-lot: 10,000
        """
        result = calculate_forex_size(
            equity=10000,
            price=155.0,
            atr=1.5,
            risk_pct=1.0,
            pip_size=0.01,
            min_lot=1000,
            symbol="USDJPY-FX",
        )
        assert result == 10000

    def test_forex_size_jpy_without_suffix(self):
        """Plain USDJPY (no -FX suffix) also works."""
        result = calculate_forex_size(
            equity=10000,
            price=155.0,
            atr=1.5,
            risk_pct=1.0,
            pip_size=0.01,
            min_lot=1000,
            symbol="USDJPY",
        )
        assert result == 10000

    def test_forex_size_non_jpy_pair(self):
        """EURUSD-FX: pip_value = pip_size (no JPY conversion).

        equity=10000, price=1.08, atr=0.0080, risk_pct=1.0
            risk_amount = 100, stop_pips = 0.0080/0.0001 = 80
            pip_value_per_unit = 0.0001
            units = 100 / (0.0001 * 80) = 12,500
            Rounded to 1000-lot: 12,000
        """
        result = calculate_forex_size(
            equity=10000,
            price=1.08,
            atr=0.0080,
            risk_pct=1.0,
            pip_size=0.0001,
            min_lot=1000,
            symbol="EURUSD-FX",
        )
        assert result == 12000

    def test_forex_size_zero_atr(self):
        assert calculate_forex_size(10000, 1.08, 0.0, symbol="EURUSD-FX") == 0

    def test_forex_size_zero_equity(self):
        assert calculate_forex_size(0, 1.08, 0.008, symbol="EURUSD-FX") == 0

    def test_forex_size_gbpjpy_jpy_detection(self):
        """GBPJPY-FX: Another JPY pair (cross-pair) also detected correctly.

        equity=10000, price=180.0, atr=2.0, risk_pct=1.0
            risk_amount = 100, stop_pips = 2.0/0.01 = 200
            pip_value_per_unit = 0.01 / 180.0 = 0.0000556
            units = 100 / (0.0000556 * 200) = 9,000
            Rounded to 1000-lot: 9,000
        """
        result = calculate_forex_size(
            equity=10000,
            price=180.0,
            atr=2.0,
            risk_pct=1.0,
            pip_size=0.01,
            min_lot=1000,
            symbol="GBPJPY-FX",
        )
        assert result == 9000

    def test_forex_size_audusd_non_jpy(self):
        """AUDUSD-FX: Non-JPY pair (another USD pair) uses standard pip value.

        equity=10000, price=0.66, atr=0.0060, risk_pct=1.0
            risk_amount = 100, stop_pips = 0.0060/0.0001 = 60
            pip_value_per_unit = 0.0001 (no JPY conversion)
            units = 100 / (0.0001 * 60) = 16,667
            Rounded to 1000-lot: 16,000
        """
        result = calculate_forex_size(
            equity=10000,
            price=0.66,
            atr=0.0060,
            risk_pct=1.0,
            pip_size=0.0001,
            min_lot=1000,
            symbol="AUDUSD-FX",
        )
        assert result == 16000

    def test_transition_multipliers_between_0_and_1(self):
        """All transition multipliers are in [0, 1]."""
        config = make_config()
        for state in [
            "BULL_EARLY",
            "BULL_ESTABLISHED",
            "BULL_LATE",
            "BEAR_EARLY",
            "BEAR_ESTABLISHED",
            "BEAR_LATE",
            "SIDEWAYS",
        ]:
            mult = get_transition_multiplier(state, config)
            assert 0.0 <= mult <= 1.0
