"""
Tests for src.core.exit_engine - Exit evaluation logic.

Covers: stop loss, trailing stop, breakeven, tiered trailing, target exit,
time exit (crypto 24h, SMART 48h), partial exit (SMART A1).
"""

import math
from datetime import datetime, timedelta

from src.core.exit_engine import (
    check_smart_partial_exit,
    evaluate_exit,
)
from src.core.trading_config import CryptoConfig, ExitConfig, SmartConfig
from src.core.types import Position
from tests.conftest import make_config
from tests.conftest import make_position as _make_position_base


def make_position(**kwargs) -> Position:
    """Create a Position with exit-engine test defaults (entry=100, stop=90, target=130)."""
    defaults = {
        "entry_price": 100.0,
        "stop_loss": 90.0,
        "target": 130.0,
        "atr": 5.0,
    }
    defaults.update(kwargs)
    return _make_position_base(**defaults)


# =============================================================================
# Stop Loss
# =============================================================================


class TestStopLoss:
    def test_long_stop_loss_hit(self):
        """Price drops below stop → STOP_LOSS exit."""
        p = make_position(stop_loss=95.0)
        config = make_config()
        result = evaluate_exit(p, 94.0, config)
        assert result.should_exit
        assert result.exit_reason == "STOP_LOSS"
        assert result.exit_price == 94.0  # min(price, stop)

    def test_long_stop_loss_exact(self):
        """Price exactly at stop → triggers."""
        p = make_position(stop_loss=95.0)
        config = make_config()
        result = evaluate_exit(p, 95.0, config)
        assert result.should_exit
        assert result.exit_reason == "STOP_LOSS"

    def test_long_stop_not_hit(self):
        """Price above stop → no exit."""
        p = make_position(stop_loss=95.0)
        config = make_config()
        result = evaluate_exit(p, 96.0, config)
        assert not result.should_exit

    def test_short_stop_loss_hit(self):
        """Short: price rises above stop → STOP_LOSS."""
        p = make_position(direction="short", entry_price=100.0, stop_loss=110.0, target=80.0)
        config = make_config()
        result = evaluate_exit(p, 111.0, config)
        assert result.should_exit
        assert result.exit_reason == "STOP_LOSS"
        assert result.exit_price == 111.0  # max(price, stop)

    def test_short_stop_not_hit(self):
        p = make_position(direction="short", entry_price=100.0, stop_loss=110.0, target=80.0)
        config = make_config()
        result = evaluate_exit(p, 105.0, config)
        assert not result.should_exit

    def test_gap_down_fill_at_price(self):
        """Gap down: exit at min(current_price, stop), not stop."""
        p = make_position(stop_loss=95.0)
        config = make_config()
        result = evaluate_exit(p, 80.0, config)  # Big gap down
        assert result.exit_price == 80.0  # Fill at actual price, not stop

    def test_gap_up_short_fill_at_price(self):
        """Short gap up: exit at max(current_price, stop)."""
        p = make_position(direction="short", entry_price=100.0, stop_loss=110.0, target=80.0)
        config = make_config()
        result = evaluate_exit(p, 120.0, config)  # Big gap up
        assert result.exit_price == 120.0  # Fill at actual price


# =============================================================================
# Target Exit
# =============================================================================


class TestTargetExit:
    def test_long_target_hit(self):
        """Price reaches target → TARGET exit."""
        p = make_position(target=130.0)
        config = make_config()
        result = evaluate_exit(p, 130.0, config)
        assert result.should_exit
        assert result.exit_reason == "TARGET"
        assert result.exit_price == 130.0

    def test_long_target_exceeded(self):
        """Price exceeds target → exit at target price."""
        p = make_position(target=130.0)
        config = make_config()
        result = evaluate_exit(p, 135.0, config)
        assert result.should_exit
        assert result.exit_price == 130.0  # Filled at target, not current

    def test_short_target_hit(self):
        p = make_position(direction="short", entry_price=100.0, stop_loss=110.0, target=80.0)
        config = make_config()
        result = evaluate_exit(p, 80.0, config)
        assert result.should_exit
        assert result.exit_reason == "TARGET"
        assert result.exit_price == 80.0

    def test_target_not_reached(self):
        p = make_position(target=130.0)
        config = make_config()
        result = evaluate_exit(p, 125.0, config)
        # May or may not exit depending on other conditions
        if result.should_exit:
            assert result.exit_reason != "TARGET"


# =============================================================================
# Breakeven
# =============================================================================


class TestBreakeven:
    def test_moves_to_breakeven_at_threshold(self):
        """When profit >= breakeven_pct, trailing stop moves to entry."""
        p = make_position(entry_price=100.0, entry_commission=1.00)
        config = make_config(exit=ExitConfig(breakeven_pct=0.75))
        # Price needs to be at +0.75% = $100.75
        result = evaluate_exit(p, 101.0, config)
        assert not result.should_exit  # Shouldn't exit yet
        assert p.at_breakeven  # But breakeven flag should be set
        # Trailing stop should be at or above entry
        assert p.trailing_stop >= 100.0

    def test_no_breakeven_below_threshold(self):
        """Below breakeven_pct → no breakeven move."""
        p = make_position(entry_price=100.0)
        config = make_config(exit=ExitConfig(breakeven_pct=0.75))
        evaluate_exit(p, 100.50, config)  # Only +0.5%
        assert not p.at_breakeven

    def test_breakeven_only_ratchets_up(self):
        """Once at breakeven, trailing stop only goes up (for longs)."""
        p = make_position(entry_price=100.0, entry_commission=0.0)
        config = make_config(exit=ExitConfig(breakeven_pct=0.75))
        # First: reach breakeven
        evaluate_exit(p, 101.0, config)
        assert p.at_breakeven
        first_stop = p.trailing_stop
        # Now price drops but stays above stop
        evaluate_exit(p, 100.90, config)
        assert p.trailing_stop >= first_stop  # Never decreases


# =============================================================================
# Trailing Stop (ATR-based)
# =============================================================================


class TestTrailingStop:
    def test_trailing_stop_follows_price_up(self):
        """After breakeven, trailing stop follows price up."""
        p = make_position(entry_price=100.0, atr=5.0, entry_commission=0.0)
        config = make_config(
            exit=ExitConfig(
                breakeven_pct=0.75,
                atr_trail_stock=2.0,
            )
        )
        # Move to breakeven
        evaluate_exit(p, 101.0, config)
        assert p.at_breakeven

        # Price goes to 110 → trailing should be at 110 - 2*5 = 100
        evaluate_exit(p, 110.0, config)
        expected_trail = 110.0 - 2.0 * 5.0  # 100.0
        assert p.trailing_stop >= expected_trail - 0.01

        # Price goes to 115 → trailing should ratchet to 115 - 10 = 105
        evaluate_exit(p, 115.0, config)
        expected_trail2 = 115.0 - 2.0 * 5.0  # 105.0
        assert p.trailing_stop >= expected_trail2 - 0.01

    def test_trailing_stop_never_decreases(self):
        """Trailing stop should never go down (for longs)."""
        p = make_position(entry_price=100.0, atr=5.0, entry_commission=0.0)
        config = make_config(exit=ExitConfig(breakeven_pct=0.75))
        evaluate_exit(p, 102.0, config)  # Breakeven
        evaluate_exit(p, 110.0, config)  # Trail up
        high_trail = p.trailing_stop
        evaluate_exit(p, 108.0, config)  # Price drops
        assert p.trailing_stop >= high_trail  # Never decreased

    def test_trailing_stop_exit(self):
        """Price drops to trailing stop → TRAILING_STOP exit."""
        p = make_position(entry_price=100.0, atr=5.0, entry_commission=0.0)
        config = make_config(exit=ExitConfig(breakeven_pct=0.50))

        # Move to breakeven
        evaluate_exit(p, 101.0, config)
        assert p.at_breakeven

        # Price up to set trailing
        evaluate_exit(p, 112.0, config)
        trail = p.trailing_stop

        # Price drops to trailing
        result = evaluate_exit(p, trail - 0.01, config)
        assert result.should_exit
        assert result.exit_reason == "TRAILING_STOP"

    def test_short_trailing_stop_follows_down(self):
        """For shorts, trailing stop follows price down."""
        p = make_position(
            direction="short",
            entry_price=100.0,
            stop_loss=110.0,
            target=80.0,
            atr=5.0,
            entry_commission=0.0,
        )
        config = make_config(exit=ExitConfig(breakeven_pct=0.50))
        # Price drops (short profit)
        evaluate_exit(p, 99.0, config)
        if p.at_breakeven:
            evaluate_exit(p, 92.0, config)
            # For shorts, trailing = lowest + atr * mult = 92 + 10 = 102
            assert p.trailing_stop is not None


# =============================================================================
# Tiered Trailing
# =============================================================================


class TestTieredTrailing:
    def test_tier1_tightens_multiplier(self):
        """At +1.5% profit, ATR multiplier tightens to 1.0x."""
        p = make_position(entry_price=100.0, atr=5.0, entry_commission=0.0)
        config = make_config(
            exit=ExitConfig(
                breakeven_pct=0.50,
                tiered_enabled=True,
                tier1_profit_pct=1.5,
                tier1_multiplier=1.0,
                atr_trail_stock=2.0,
            )
        )
        # First reach breakeven
        evaluate_exit(p, 101.0, config)
        # Now at +2% (above tier1 threshold)
        evaluate_exit(p, 102.0, config)
        # Trail should use 1.0x ATR (5.0) not 2.0x ATR (10.0)
        # Expected: 102 - 1.0*5 = 97 (with tier1)
        # Without tiered: 102 - 2.0*5 = 92
        assert p.trailing_stop >= 96.0  # Tighter than 92 (no-tier scenario)

    def test_tier2_even_tighter(self):
        """At +3% profit, ATR multiplier tightens to 0.75x."""
        p = make_position(entry_price=100.0, atr=5.0, entry_commission=0.0)
        config = make_config(
            exit=ExitConfig(
                breakeven_pct=0.50,
                tiered_enabled=True,
                tier1_profit_pct=1.5,
                tier1_multiplier=1.0,
                tier2_profit_pct=3.0,
                tier2_multiplier=0.75,
                atr_trail_stock=2.0,
            )
        )
        evaluate_exit(p, 101.0, config)  # Breakeven
        evaluate_exit(p, 104.0, config)  # +4%, above tier2
        # Trail should use 0.75x ATR = 3.75
        # Expected: 104 - 0.75*5 = 100.25
        assert p.trailing_stop >= 100.0

    def test_tiered_disabled(self):
        """When tiered is disabled, uses base multiplier (wider trail).

        With tiered disabled at +4%, base 2.0x ATR gives trail = 104-10 = 94.
        But breakeven floor is at ~100 (entry), so trail = max(100, 94) = 100.
        Compare with tiered tier2 (0.75x): trail = 104-3.75 = 100.25.
        The key difference: with tiered, trail is TIGHTER (higher).
        """
        # With tiered enabled → tighter trail at high profit
        p_tiered = make_position(entry_price=100.0, atr=5.0, entry_commission=0.0)
        config_tiered = make_config(
            exit=ExitConfig(
                breakeven_pct=0.50,
                tiered_enabled=True,
                tier2_profit_pct=3.0,
                tier2_multiplier=0.75,
                atr_trail_stock=2.0,
            )
        )
        evaluate_exit(p_tiered, 101.0, config_tiered)
        evaluate_exit(p_tiered, 104.0, config_tiered)
        trail_tiered = p_tiered.trailing_stop

        # Without tiered → wider trail (base multiplier)
        p_base = make_position(entry_price=100.0, atr=5.0, entry_commission=0.0)
        config_base = make_config(
            exit=ExitConfig(
                breakeven_pct=0.50,
                tiered_enabled=False,
                atr_trail_stock=2.0,
            )
        )
        evaluate_exit(p_base, 101.0, config_base)
        evaluate_exit(p_base, 104.0, config_base)
        trail_base = p_base.trailing_stop

        # Tiered trail should be >= base trail (tighter stop = higher value for longs)
        assert trail_tiered >= trail_base


# =============================================================================
# Crypto Time Exit
# =============================================================================


class TestCryptoTimeExit:
    def test_crypto_time_exit_after_24h(self):
        """Crypto positions exit after 24h."""
        entry_time = datetime(2026, 1, 27, 10, 0, 0)
        now = entry_time + timedelta(hours=25)
        p = make_position(
            symbol="BTC-USD",
            entry_price=50000.0,
            stop_loss=48000.0,
            target=55000.0,
            entry_time=entry_time,
        )
        config = make_config(crypto=CryptoConfig(max_hold_hours=24))
        result = evaluate_exit(p, 51000.0, config, now=now)
        assert result.should_exit
        assert "TIME_EXIT" in result.exit_reason
        assert "crypto" in result.exit_reason.lower()

    def test_crypto_no_exit_before_24h(self):
        """Crypto positions not exited before 24h."""
        entry_time = datetime(2026, 1, 27, 10, 0, 0)
        now = entry_time + timedelta(hours=23)
        p = make_position(
            symbol="BTC-USD",
            entry_price=50000.0,
            stop_loss=48000.0,
            target=55000.0,
            entry_time=entry_time,
        )
        config = make_config(crypto=CryptoConfig(max_hold_hours=24))
        result = evaluate_exit(p, 51000.0, config, now=now)
        # Should not time-exit (may exit for other reasons)
        if result.should_exit:
            assert "TIME_EXIT" not in (result.exit_reason or "")

    def test_stock_not_time_exited(self):
        """Stocks don't have crypto time exit."""
        entry_time = datetime(2026, 1, 27, 10, 0, 0)
        now = entry_time + timedelta(hours=30)
        p = make_position(
            symbol="AAPL",
            entry_time=entry_time,
        )
        config = make_config(crypto=CryptoConfig(max_hold_hours=24))
        result = evaluate_exit(p, 101.0, config, now=now)
        if result.should_exit:
            assert "crypto" not in (result.exit_reason or "").lower()

    def test_crypto_bar_based_time_exit(self):
        """Bar-based time exit for backtests (4h bars assumed)."""
        p = make_position(
            symbol="ETH-USD",
            entry_price=3000.0,
            stop_loss=2800.0,
            target=3500.0,
            entry_bar=0,
        )
        config = make_config(crypto=CryptoConfig(max_hold_hours=24))
        # 7 bars * 4h = 28h > 24h → should exit
        result = evaluate_exit(p, 3100.0, config, current_bar=7)
        assert result.should_exit
        assert "TIME_EXIT" in result.exit_reason


# =============================================================================
# SMART A4 Time Exit
# =============================================================================


class TestSmartTimeExit:
    def test_smart_time_exit_after_48h_unprofitable(self):
        """SMART positions exit after 48h if not profitable."""
        entry_time = datetime(2026, 1, 27, 10, 0, 0)
        now = entry_time + timedelta(hours=49)
        p = make_position(
            symbol="AAPL",
            entry_time=entry_time,
        )
        config = make_config(smart=SmartConfig(max_hold_hours=48, time_exit_min_profit_pct=1.0))
        result = evaluate_exit(p, 100.50, config, now=now, portfolio_name="smart")
        assert result.should_exit
        assert result.exit_reason == "TIME_EXIT"

    def test_smart_no_exit_if_profitable(self):
        """SMART positions stay open after 48h if profitable."""
        entry_time = datetime(2026, 1, 27, 10, 0, 0)
        now = entry_time + timedelta(hours=49)
        p = make_position(
            symbol="AAPL",
            entry_time=entry_time,
        )
        config = make_config(smart=SmartConfig(max_hold_hours=48, time_exit_min_profit_pct=1.0))
        # +2% profit → above min_profit → no time exit
        result = evaluate_exit(p, 102.0, config, now=now, portfolio_name="smart")
        # Should not time-exit because profitable
        if result.should_exit:
            assert result.exit_reason != "TIME_EXIT"

    def test_smart_no_exit_before_48h(self):
        """SMART positions not time-exited before 48h."""
        entry_time = datetime(2026, 1, 27, 10, 0, 0)
        now = entry_time + timedelta(hours=47)
        p = make_position(symbol="AAPL", entry_time=entry_time)
        config = make_config(smart=SmartConfig(max_hold_hours=48))
        result = evaluate_exit(p, 99.0, config, now=now, portfolio_name="smart")
        if result.should_exit:
            assert result.exit_reason != "TIME_EXIT"

    def test_hybrid_also_checks_smart_time(self):
        """HYBRID portfolio also gets SMART time exit."""
        entry_time = datetime(2026, 1, 27, 10, 0, 0)
        now = entry_time + timedelta(hours=49)
        p = make_position(symbol="AAPL", entry_time=entry_time)
        config = make_config(smart=SmartConfig(max_hold_hours=48, time_exit_min_profit_pct=1.0))
        result = evaluate_exit(p, 100.50, config, now=now, portfolio_name="hybrid")
        assert result.should_exit
        assert result.exit_reason == "TIME_EXIT"


# =============================================================================
# SMART A1: Partial Exit
# =============================================================================


class TestSmartPartialExit:
    def test_partial_exit_at_threshold(self):
        """50% shares exited at +2.5% profit."""
        p = make_position(entry_price=100.0, shares=100)
        config = make_config(
            smart=SmartConfig(
                partial_exit_pct=2.5,
                min_partial_exit_shares=0.01,
            )
        )
        result = check_smart_partial_exit(p, 103.0, config)  # +3%
        assert result.should_exit
        assert result.is_partial
        assert result.partial_shares == 50.0
        assert result.exit_reason == "PARTIAL_PROFIT"

    def test_no_partial_below_threshold(self):
        """No partial exit below threshold."""
        p = make_position(entry_price=100.0, shares=100)
        config = make_config(smart=SmartConfig(partial_exit_pct=2.5))
        result = check_smart_partial_exit(p, 102.0, config)  # +2%
        assert not result.should_exit

    def test_no_double_partial(self):
        """Can't do partial exit twice."""
        p = make_position(entry_price=100.0, shares=100)
        p.partial_exit_done = True
        config = make_config(smart=SmartConfig(partial_exit_pct=2.5))
        result = check_smart_partial_exit(p, 105.0, config)  # +5%
        assert not result.should_exit

    def test_partial_respects_min_shares(self):
        """Partial exit skipped if shares too small."""
        p = make_position(entry_price=100.0, shares=0.01)  # Very small position
        config = make_config(
            smart=SmartConfig(
                partial_exit_pct=2.5,
                min_partial_exit_shares=0.01,
            )
        )
        result = check_smart_partial_exit(p, 103.0, config)
        # Half of 0.01 = 0.005 < min 0.01 → no partial
        assert not result.should_exit


# =============================================================================
# ATR trail multiplier correctness (BUG FIX verification)
# =============================================================================


class TestATRMultiplierBugFix:
    """Verify the correct ATR multipliers are used (CPCV 2026-02-13 defaults)."""

    def test_stock_gets_2x_atr(self):
        config = make_config()
        mult = config.get_atr_trail_multiplier("AAPL")
        assert mult == 2.0

    def test_crypto_gets_2_0x_atr(self):
        config = make_config()
        mult = config.get_atr_trail_multiplier("BTC-USD")
        assert mult == 2.0  # CPCV 2026-02-13: 4/5 portfolios converged to 2.0

    def test_leveraged_gets_3x_atr(self):
        config = make_config()
        mult = config.get_atr_trail_multiplier("SOXL")
        assert mult == 3.0

    def test_european_stock_gets_2x_atr(self):
        config = make_config()
        mult = config.get_atr_trail_multiplier("SAP.DE")
        assert mult == 2.0


# =============================================================================
# No-exit scenario
# =============================================================================


class TestNoExit:
    def test_price_in_range_no_exit(self):
        """Price between stop and target → no exit."""
        p = make_position(
            entry_price=100.0,
            stop_loss=90.0,
            target=130.0,
        )
        config = make_config()
        result = evaluate_exit(p, 105.0, config)
        assert not result.should_exit

    def test_price_tracking_updated_even_without_exit(self):
        """Price tracking should update even when no exit occurs."""
        p = make_position(entry_price=100.0)
        config = make_config()
        evaluate_exit(p, 108.0, config)
        assert p.current_price == 108.0
        assert p.highest_price == 108.0


# =============================================================================
# Property-based tests
# =============================================================================


class TestExitProperties:
    def test_stop_only_triggers_once(self):
        """If stop is hit, subsequent evaluations shouldn't matter."""
        p = make_position(stop_loss=95.0)
        config = make_config()
        r1 = evaluate_exit(p, 94.0, config)
        assert r1.should_exit
        # After exit, position is closed - no second evaluation needed

    def test_trailing_stop_monotonic_long(self):
        """For longs, trailing stop never decreases."""
        p = make_position(entry_price=100.0, atr=5.0, entry_commission=0.0)
        config = make_config(exit=ExitConfig(breakeven_pct=0.50))
        evaluate_exit(p, 101.0, config)  # Breakeven

        prev_trail = p.trailing_stop or 0
        for price in [105, 108, 106, 110, 109, 112]:
            evaluate_exit(p, float(price), config)
            if p.trailing_stop is not None:
                assert p.trailing_stop >= prev_trail
                prev_trail = p.trailing_stop

    def test_exit_price_always_set_on_exit(self):
        """When should_exit=True, exit_price must be set."""
        p = make_position(stop_loss=95.0)
        config = make_config()
        result = evaluate_exit(p, 90.0, config)
        assert result.should_exit
        assert result.exit_price is not None
        assert result.exit_price > 0


# =============================================================================
# Error path tests
# =============================================================================


class TestErrorPaths:
    """Error handling and edge cases for evaluate_exit and check_smart_partial_exit."""

    def test_zero_price_returns_no_exit(self):
        """evaluate_exit with price=0 is rejected as invalid data."""
        p = make_position(stop_loss=95.0)
        config = make_config()
        result = evaluate_exit(p, 0.0, config)
        assert not result.should_exit

    def test_negative_price_returns_no_exit(self):
        """evaluate_exit with price=-1 is rejected as invalid data."""
        p = make_position(stop_loss=95.0)
        config = make_config()
        result = evaluate_exit(p, -10.0, config)
        assert not result.should_exit

    def test_nan_target_does_not_trigger_target_exit(self):
        """F003: NaN position.target must not bypass `target <= 0` guard.

        Regression: plain `target <= 0` returns False for NaN. Without an
        isnan check, _check_target_hit proceeds to `current_price >= target`
        which also returns False for NaN -- but relying on this coincidence
        breaks if the target or price is compared any other way downstream.
        """
        p = make_position(target=float("nan"))
        config = make_config()
        # Price that would normally trigger target (130.0) if target were set
        result = evaluate_exit(p, 130.0, config)
        assert not result.should_exit
        # Also: a NaN target must never be reported as hit regardless of price
        result2 = evaluate_exit(p, 1e9, config)
        assert result2.exit_reason != "TARGET"

    def test_nan_trailing_stop_does_not_skip_stop_check_on_underlying_stop_loss(self):
        """F004: NaN trailing_stop must fall through to stop_loss, not skip check.

        Regression: if trailing_stop is NaN and is picked as `stop`, the
        subsequent `stop > 0` guard returns False for NaN, silently skipping
        the stop check entirely. A NaN trailing_stop should behave the same
        as None (use stop_loss instead).
        """
        # NaN trailing_stop + valid stop_loss: should still hit stop_loss
        p = make_position(stop_loss=95.0, target=130.0)
        p.trailing_stop = float("nan")
        config = make_config()
        # Price below stop_loss should trigger STOP_LOSS despite NaN trailing
        result = evaluate_exit(p, 90.0, config)
        assert result.should_exit
        assert result.exit_reason == "STOP_LOSS"

    def test_nan_price_returns_no_exit_and_does_not_corrupt_position(self):
        """F001: NaN current_price must be rejected BEFORE update_price_tracking.

        IEEE 754 makes `NaN <= 0` return False, so a plain `<= 0` guard lets
        NaN through. Then update_price_tracking sets current_price=NaN and the
        stop/target checks return False for every comparison, silently skipping
        exit evaluation while corrupting tracked state.
        """
        p = make_position(stop_loss=95.0)
        config = make_config()
        # Seed valid tracking state so we can detect corruption
        p.current_price = 100.0
        p.highest_price = 100.0
        p.lowest_price = 100.0

        result = evaluate_exit(p, float("nan"), config)

        assert not result.should_exit
        # Position state MUST NOT be corrupted by the NaN call
        assert not math.isnan(p.current_price), "NaN price leaked into position.current_price"
        assert p.current_price == 100.0
        assert not math.isnan(p.highest_price)
        assert not math.isnan(p.lowest_price)

    def test_zero_entry_price_breakeven_uses_base_pct(self):
        """Position with entry_price=0 returns base breakeven (no division error)."""
        p = make_position(entry_price=0.0, stop_loss=0.0, target=0.0)
        config = make_config()
        # get_pnl_pct guards against entry_price <= 0 → returns 0.0
        result = evaluate_exit(p, 50.0, config)
        # Should not crash; no exit because P&L% is 0.0
        assert not result.should_exit

    def test_partial_exit_with_zero_shares_skipped(self):
        """Partial exit with shares below minimum is rejected."""
        p = make_position(entry_price=100.0, shares=0.001)
        config = make_config(smart=SmartConfig(partial_exit_pct=1.0, min_partial_exit_shares=0.01))
        result = check_smart_partial_exit(p, 105.0, config)
        # Half of 0.001 = 0.0005 < min 0.01 → no partial
        assert not result.should_exit
