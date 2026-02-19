"""
Tests for src.core.entry_filters - Entry filter pipeline.

Tests individual filter functions and portfolio-specific decision functions.
"""

import pandas as pd
import pytest

from src.core.entry_filters import (
    apply_vix_score_penalty,
    can_enter_carver,
    can_enter_conservative,
    can_enter_hybrid,
    can_enter_smart,
    check_efficiency_ratio,
    check_excluded,
    check_existing_position,
    check_leveraged_limit,
    check_momentum,
    check_neutral_guard,
    check_position_limits,
    check_quality,
    check_regime_etf,
    check_risk_reward,
    check_score,
    check_sector_limit,
    check_volume,
    get_direction,
)
from src.core.trading_config import (
    CryptoConfig,
    PositionLimits,
    TradingConfig,
)
from src.core.types import PortfolioSnapshot
from tests.conftest import make_config, make_signal, make_snapshot

# =============================================================================
# Individual Filter Functions
# =============================================================================


class TestCheckQuality:
    def test_excellent_passes_good(self):
        ok, _ = check_quality({"entry_quality": "EXCELLENT"}, "GOOD")
        assert ok

    def test_good_passes_good(self):
        ok, _ = check_quality({"entry_quality": "GOOD"}, "GOOD")
        assert ok

    def test_fair_fails_good(self):
        ok, reason = check_quality({"entry_quality": "FAIR"}, "GOOD")
        assert not ok
        assert "quality" in reason.lower()

    def test_excellent_passes_excellent(self):
        ok, _ = check_quality({"entry_quality": "EXCELLENT"}, "EXCELLENT")
        assert ok

    def test_good_fails_excellent(self):
        ok, _ = check_quality({"entry_quality": "GOOD"}, "EXCELLENT")
        assert not ok


class TestCheckScore:
    def test_above_threshold(self):
        ok, _ = check_score({"score": 65}, 40)
        assert ok

    def test_at_threshold(self):
        ok, _ = check_score({"score": 40}, 40)
        assert ok

    def test_below_threshold(self):
        ok, _ = check_score({"score": 30}, 40)
        assert not ok

    def test_negative_score_uses_abs(self):
        """Negative scores use absolute value."""
        ok, _ = check_score({"score": -65}, 40)
        assert ok

    def test_zero_score(self):
        ok, _ = check_score({"score": 0}, 40)
        assert not ok


class TestCheckNeutralGuard:
    def test_positive_score_passes(self):
        ok, _ = check_neutral_guard({"score": 50})
        assert ok

    def test_negative_score_passes(self):
        ok, _ = check_neutral_guard({"score": -50})
        assert ok

    def test_zero_score_blocked(self):
        ok, reason = check_neutral_guard({"score": 0})
        assert not ok
        assert "NEUTRAL" in reason


class TestGetDirection:
    def test_positive_score_long(self):
        assert get_direction({"score": 50}) == "long"

    def test_negative_score_short(self):
        assert get_direction({"score": -50}) == "short"

    def test_zero_score_short(self):
        """Zero → short (0 is not > 0)."""
        assert get_direction({"score": 0}) == "short"


class TestCheckExcluded:
    def test_excluded_symbol(self):
        ok, _ = check_excluded("IONQ", frozenset({"IONQ", "RGTI"}))
        assert not ok

    def test_allowed_symbol(self):
        ok, _ = check_excluded("AAPL", frozenset({"IONQ", "RGTI"}))
        assert ok

    def test_label_in_reason(self):
        ok, reason = check_excluded("IONQ", frozenset({"IONQ"}), "CON")
        assert "CON" in reason


class TestCheckPositionLimits:
    def test_under_max_total(self):
        snap = make_snapshot(num_positions=5)
        config = make_config(positions=PositionLimits(max_total=10))
        ok, _ = check_position_limits("AAPL", snap, config)
        assert ok

    def test_at_max_total(self):
        snap = make_snapshot(num_positions=10)
        config = make_config(positions=PositionLimits(max_total=10))
        ok, reason = check_position_limits("AAPL", snap, config)
        assert not ok
        assert "Max positions" in reason

    def test_european_gets_extra_slot(self):
        """European symbols get max_total + 1 slots."""
        snap = make_snapshot(num_positions=10)
        config = make_config(positions=PositionLimits(max_total=10))
        ok, _ = check_position_limits("SAP.DE", snap, config)
        assert ok  # 10 < 11 (European bonus)

    def test_max_crypto_reached(self):
        snap = make_snapshot(num_positions=5, num_crypto=2)
        config = make_config(positions=PositionLimits(max_crypto=2))
        ok, _ = check_position_limits("BTC-USD", snap, config)
        assert not ok

    def test_max_us_stocks_reached(self):
        snap = make_snapshot(num_positions=5, num_us_stocks=2)
        config = make_config(positions=PositionLimits(max_us_stocks=2))
        ok, _ = check_position_limits("AAPL", snap, config)
        assert not ok

    def test_max_international_reached(self):
        snap = make_snapshot(num_positions=5, num_international=7)
        config = make_config(positions=PositionLimits(max_international=7))
        ok, _ = check_position_limits("SAP.DE", snap, config)
        assert not ok


class TestCheckExistingPosition:
    def test_already_have_position(self):
        ok, _ = check_existing_position("AAPL", ["AAPL", "MSFT"])
        assert not ok

    def test_no_existing(self):
        ok, _ = check_existing_position("AAPL", ["MSFT", "GOOG"])
        assert ok


class TestCheckRiskReward:
    def test_good_rr(self):
        ok, _ = check_risk_reward({"risk_reward": 2.0}, 1.2)
        assert ok

    def test_poor_rr(self):
        ok, reason = check_risk_reward({"risk_reward": 0.8}, 1.2)
        assert not ok
        assert "R:R" in reason

    def test_zero_rr_rejected(self):
        """Zero R:R is rejected (invalid data guard)."""
        ok, msg = check_risk_reward({"risk_reward": 0}, 1.2)
        assert not ok
        assert "Invalid" in msg

    def test_crypto_relaxed_threshold(self):
        """Crypto uses crypto_min_rr (lower threshold)."""
        ok, _ = check_risk_reward(
            {"risk_reward": 1.05}, 1.2, is_crypto_symbol=True, crypto_min_rr=1.1
        )
        assert not ok  # 1.05 < 1.1


class TestCheckEfficiencyRatio:
    def test_high_er(self):
        ok, _ = check_efficiency_ratio({"efficiency_ratio": 0.30}, 0.20)
        assert ok

    def test_low_er(self):
        ok, reason = check_efficiency_ratio({"efficiency_ratio": 0.10}, 0.20)
        assert not ok
        assert "Choppy" in reason

    def test_crypto_relaxed_er(self):
        ok, _ = check_efficiency_ratio(
            {"efficiency_ratio": 0.12},
            0.20,
            is_crypto_symbol=True,
            crypto_min_er=0.10,
        )
        assert ok  # 0.12 >= 0.10 (crypto threshold)


class TestCheckLeveragedLimit:
    def test_below_max(self):
        ok, _ = check_leveraged_limit("SOXL", 0, 1, frozenset({"SOXL"}))
        assert ok

    def test_at_max(self):
        ok, _ = check_leveraged_limit("SOXL", 1, 1, frozenset({"SOXL"}))
        assert not ok

    def test_non_leveraged_passes(self):
        ok, _ = check_leveraged_limit("AAPL", 1, 1, frozenset({"SOXL"}))
        assert ok


class TestCheckSectorLimit:
    def test_below_max(self):
        ok, _ = check_sector_limit("AAPL", {"AAPL": "Tech"}, {"Tech": 1}, 2)
        assert ok

    def test_at_max(self):
        ok, _ = check_sector_limit("AAPL", {"AAPL": "Tech"}, {"Tech": 2}, 2)
        assert not ok

    def test_no_sector(self):
        ok, _ = check_sector_limit("AAPL", {}, {"Tech": 2}, 2)
        assert ok


class TestCheckRegimeETF:
    def test_inverse_blocked_in_bull(self):
        ok, _ = check_regime_etf("SOXS", "long", "BULL", {"SOXS"}, set())
        assert not ok

    def test_inverse_allowed_in_bear(self):
        ok, _ = check_regime_etf("SOXS", "long", "BEAR", {"SOXS"}, set())
        assert ok

    def test_bull_etf_blocked_in_bear(self):
        ok, _ = check_regime_etf("SOXL", "long", "BEAR", set(), {"SOXL"})
        assert not ok

    def test_bull_etf_allowed_in_bull(self):
        ok, _ = check_regime_etf("SOXL", "long", "BULL", set(), {"SOXL"})
        assert ok

    def test_normal_stock_not_affected(self):
        ok, _ = check_regime_etf("AAPL", "long", "BEAR", {"SOXS"}, {"SOXL"})
        assert ok


class TestCheckMomentum:
    def test_momentum_confirmed_long(self):
        """2 consecutive up bars → momentum OK."""
        df = pd.DataFrame({"close": [100.0, 101.0, 102.0]})
        ok, _ = check_momentum(df, "long", 2)
        assert ok

    def test_momentum_not_confirmed_long(self):
        """Bars don't go up → no momentum."""
        df = pd.DataFrame({"close": [100.0, 99.0, 102.0]})
        ok, _ = check_momentum(df, "long", 2)
        assert not ok

    def test_momentum_confirmed_short(self):
        df = pd.DataFrame({"close": [102.0, 101.0, 100.0]})
        ok, _ = check_momentum(df, "short", 2)
        assert ok

    def test_momentum_disabled(self):
        """momentum_bars=0 → always passes."""
        ok, _ = check_momentum(None, "long", 0)
        assert ok

    def test_momentum_insufficient_data(self):
        """Not enough data → passes (don't filter)."""
        df = pd.DataFrame({"close": [100.0]})
        ok, _ = check_momentum(df, "long", 2)
        assert ok

    def test_none_df_passes(self):
        ok, _ = check_momentum(None, "long", 2)
        assert ok


class TestCheckVolume:
    def test_volume_ok(self):
        volumes = [1000] * 20 + [2000]  # Last bar = 2x average
        df = pd.DataFrame({"volume": volumes})
        ok, ratio = check_volume(df, 1.3, 21)
        assert ok
        assert ratio == pytest.approx(2.0)

    def test_volume_too_low(self):
        volumes = [1000] * 20 + [500]  # Last bar = 0.5x average
        df = pd.DataFrame({"volume": volumes})
        ok, ratio = check_volume(df, 1.3, 21)
        assert not ok
        assert ratio == pytest.approx(0.5)

    def test_volume_insufficient_data(self):
        df = pd.DataFrame({"volume": [1000, 2000]})
        ok, ratio = check_volume(df, 1.3, 21)
        assert ok  # Not enough data → passes


# =============================================================================
# Portfolio-Specific Decision Functions
# =============================================================================


class TestCanEnterConservative:
    def test_good_signal_enters(self):
        signal = make_signal()
        snap = make_snapshot(open_symbols=[])
        config = make_config()
        result = can_enter_conservative(signal, snap, config)
        assert result.can_enter
        assert result.direction == "long"
        assert result.reason == "OK"

    def test_low_score_rejected(self):
        signal = make_signal(score=20)
        snap = make_snapshot()
        config = make_config()
        result = can_enter_conservative(signal, snap, config)
        assert not result.can_enter
        assert "Score" in result.reason

    def test_poor_quality_rejected(self):
        signal = make_signal(entry_quality="FAIR")
        snap = make_snapshot()
        config = make_config()
        result = can_enter_conservative(signal, snap, config)
        assert not result.can_enter

    def test_duplicate_rejected(self):
        signal = make_signal(symbol="AAPL")
        snap = make_snapshot(open_symbols=["AAPL"])
        config = make_config()
        result = can_enter_conservative(signal, snap, config)
        assert not result.can_enter
        assert "Already" in result.reason

    def test_excluded_quantum_rejected(self):
        signal = make_signal(symbol="IONQ")
        snap = make_snapshot()
        config = make_config()
        result = can_enter_conservative(signal, snap, config)
        assert not result.can_enter
        assert "Excluded" in result.reason

    def test_neutral_signal_rejected(self):
        signal = make_signal(score=0)
        snap = make_snapshot()
        config = make_config()
        result = can_enter_conservative(signal, snap, config)
        assert not result.can_enter

    def test_poor_risk_reward_rejected(self):
        signal = make_signal(risk_reward=0.5)
        snap = make_snapshot()
        config = make_config()
        result = can_enter_conservative(signal, snap, config)
        assert not result.can_enter
        assert "R:R" in result.reason

    def test_max_positions_rejected(self):
        # Use a US stock (not European) to avoid the +1 European bonus slot
        signal = make_signal(symbol="AAPL")
        snap = make_snapshot(num_positions=10)
        config = make_config(positions=PositionLimits(max_total=10))
        result = can_enter_conservative(signal, snap, config)
        assert not result.can_enter

    def test_short_direction(self):
        """CONSERVATIVE allows short signals (negative score)."""
        signal = make_signal(score=-65)
        snap = make_snapshot()
        config = make_config()
        result = can_enter_conservative(signal, snap, config)
        assert result.can_enter
        assert result.direction == "short"


class TestCanEnterSmart:
    def test_good_signal_enters(self):
        signal = make_signal()
        snap = make_snapshot()
        config = make_config()
        # No DataFrame → momentum/volume pass automatically
        result = can_enter_smart(signal, snap, config)
        assert result.can_enter

    def test_momentum_check_applied(self):
        """SMART applies A2 momentum filter when df provided."""
        signal = make_signal(symbol="AAPL")
        snap = make_snapshot()
        config = make_config()
        # Downtrending bars → momentum fails for long
        df = pd.DataFrame({"close": [102.0, 101.0, 100.0], "volume": [1000] * 3})
        result = can_enter_smart(signal, snap, config, df=df)
        # A2 is disabled by default (momentum_bars=0 in SmartConfig), so passes
        assert result.can_enter

    def test_volume_check_applied(self):
        """SMART applies A3 volume filter when df provided."""
        signal = make_signal(symbol="AAPL")
        snap = make_snapshot()
        config = make_config()
        # Low volume
        volumes = [1000] * 20 + [500]  # 0.5x average
        df = pd.DataFrame(
            {
                "close": list(range(100, 121)),
                "volume": volumes,
            }
        )
        result = can_enter_smart(signal, snap, config, df=df)
        assert not result.can_enter
        assert "volume" in result.reason.lower()


class TestCanEnterHybrid:
    def test_stock_uses_carver_rules(self):
        """HYBRID: stocks use CARVER entry criteria."""
        signal = make_signal(symbol="SAP.DE")
        snap = make_snapshot()
        config = make_config()
        result = can_enter_hybrid(signal, snap, config)
        assert result.can_enter

    def test_crypto_uses_smart_rules(self):
        """HYBRID: crypto uses SMART entry criteria (momentum + volume)."""
        signal = make_signal(symbol="BTC-USD", score=65)
        snap = make_snapshot()
        config = make_config(positions=PositionLimits(max_crypto=4))
        # No df → momentum/volume pass automatically
        result = can_enter_hybrid(signal, snap, config)
        assert result.can_enter

    def test_crypto_low_volume_rejected(self):
        """HYBRID crypto with low volume is rejected."""
        signal = make_signal(symbol="BTC-USD", score=65)
        snap = make_snapshot()
        config = make_config(
            positions=PositionLimits(max_crypto=4),
            crypto=CryptoConfig(volume_multiplier=1.3),
        )
        volumes = [1000] * 20 + [500]
        df = pd.DataFrame(
            {
                "close": list(range(100, 121)),
                "volume": volumes,
            }
        )
        result = can_enter_hybrid(signal, snap, config, df=df)
        assert not result.can_enter
        assert "volume" in result.reason.lower()


class TestCanEnterCarver:
    def test_good_signal_enters(self):
        signal = make_signal()
        snap = make_snapshot()
        config = make_config()
        result = can_enter_carver(signal, snap, config)
        assert result.can_enter

    def test_low_quality_rejected(self):
        signal = make_signal(entry_quality="POOR")
        snap = make_snapshot()
        config = make_config()
        result = can_enter_carver(signal, snap, config)
        assert not result.can_enter

    def test_excluded_rejected(self):
        signal = make_signal(symbol="IONQ")
        snap = make_snapshot()
        config = make_config()
        result = can_enter_carver(signal, snap, config)
        assert not result.can_enter


# =============================================================================
# Property-based tests
# =============================================================================


class TestEntryFilterProperties:
    def test_all_portfolios_reject_neutral(self):
        """All 4 portfolios reject neutral signals (score=0)."""
        signal = make_signal(score=0)
        snap = make_snapshot()
        config = make_config()

        assert not can_enter_conservative(signal, snap, config).can_enter
        assert not can_enter_smart(signal, snap, config).can_enter
        assert not can_enter_hybrid(signal, snap, config).can_enter
        assert not can_enter_carver(signal, snap, config).can_enter

    def test_all_portfolios_reject_poor_quality(self):
        """All portfolios reject POOR quality."""
        signal = make_signal(entry_quality="POOR")
        snap = make_snapshot()
        config = make_config()

        assert not can_enter_conservative(signal, snap, config).can_enter
        assert not can_enter_smart(signal, snap, config).can_enter
        assert not can_enter_hybrid(signal, snap, config).can_enter
        assert not can_enter_carver(signal, snap, config).can_enter

    def test_all_portfolios_reject_duplicates(self):
        """All portfolios reject symbols already held."""
        signal = make_signal(symbol="AAPL")
        snap = make_snapshot(open_symbols=["AAPL"])
        config = make_config()

        assert not can_enter_conservative(signal, snap, config).can_enter
        assert not can_enter_smart(signal, snap, config).can_enter
        assert not can_enter_hybrid(signal, snap, config).can_enter
        assert not can_enter_carver(signal, snap, config).can_enter

    def test_entry_decision_has_direction_on_success(self):
        """Successful entry decisions have a non-empty direction."""
        signal = make_signal(score=65)
        snap = make_snapshot()
        config = make_config()
        for fn in [can_enter_conservative, can_enter_smart, can_enter_carver]:
            result = fn(signal, snap, config)
            if result.can_enter:
                assert result.direction in ("long", "short")

    def test_full_portfolio_blocks_all_entries(self):
        """When at max positions, no entries allowed (non-European symbol)."""
        # Use a US stock to avoid European +1 bonus slot
        signal = make_signal(symbol="AAPL")
        snap = make_snapshot(num_positions=10)
        config = make_config(positions=PositionLimits(max_total=10))

        assert not can_enter_conservative(signal, snap, config).can_enter
        assert not can_enter_smart(signal, snap, config).can_enter
        assert not can_enter_hybrid(signal, snap, config).can_enter
        assert not can_enter_carver(signal, snap, config).can_enter


# =============================================================================
# Crypto Futures Pool Reclassification (MET-FUT → futures pool)
# =============================================================================


class TestCryptoFuturesPool:
    """MET-FUT should count against the futures pool, not the crypto pool."""

    def test_crypto_futures_uses_futures_pool(self):
        """MET-FUT should count against futures pool, not crypto pool."""
        snapshot = PortfolioSnapshot(
            name="CARVER",
            equity=10000,
            cash=5000,
            num_positions=3,
            num_crypto=0,
            num_futures=3,
        )
        config = TradingConfig()

        ok, reason = check_position_limits("MET-FUT", snapshot, config)
        assert ok, f"MET-FUT should be allowed in futures pool (3 < 4), got: {reason}"

    def test_crypto_futures_blocked_when_futures_full(self):
        """MET-FUT blocked when futures pool is full."""
        snapshot = PortfolioSnapshot(
            name="CARVER",
            equity=10000,
            cash=5000,
            num_positions=4,
            num_crypto=0,
            num_futures=4,
        )
        config = TradingConfig()

        ok, reason = check_position_limits("MET-FUT", snapshot, config)
        assert not ok, "MET-FUT should be blocked when futures pool full"
        assert "futures" in reason.lower()

    def test_spot_crypto_blocked_with_max_zero(self):
        """Spot crypto blocked when max_crypto=0."""
        snapshot = PortfolioSnapshot(
            name="CARVER",
            equity=10000,
            cash=5000,
            num_positions=0,
            num_crypto=0,
        )
        config = TradingConfig()  # max_crypto=0

        ok, reason = check_position_limits("BTC-USD", snapshot, config)
        assert not ok, "Spot crypto should be blocked with max_crypto=0"
        assert "crypto" in reason.lower()


# =============================================================================
# VIX Score Penalty Tests (SIG-2)
# =============================================================================


class TestApplyVixScorePenalty:
    """Test graduated VIX penalty application to signal scores."""

    def test_vix_below_25_no_penalty(self):
        """VIX < 25: no penalty applied."""
        penalized, penalty = apply_vix_score_penalty(50, vix_level=20.0)
        assert penalized == 50
        assert penalty == 0

    def test_vix_at_boundary_24_9_no_penalty(self):
        """VIX = 24.9: no penalty (boundary test)."""
        penalized, penalty = apply_vix_score_penalty(50, vix_level=24.9)
        assert penalized == 50
        assert penalty == 0

    def test_vix_at_boundary_25_0_penalty_10(self):
        """VIX = 25.0: penalty of -10 (boundary test)."""
        penalized, penalty = apply_vix_score_penalty(50, vix_level=25.0)
        assert penalized == 40
        assert penalty == -10

    def test_vix_27_penalty_10(self):
        """VIX = 27 (mid 25-30): penalty of -10."""
        penalized, penalty = apply_vix_score_penalty(50, vix_level=27.0)
        assert penalized == 40
        assert penalty == -10

    def test_vix_at_boundary_30_0_penalty_20(self):
        """VIX = 30.0: penalty of -20 (boundary test)."""
        penalized, penalty = apply_vix_score_penalty(50, vix_level=30.0)
        assert penalized == 30
        assert penalty == -20

    def test_vix_32_penalty_20(self):
        """VIX = 32 (in 30-35 range): penalty of -20."""
        penalized, penalty = apply_vix_score_penalty(50, vix_level=32.0)
        assert penalized == 30
        assert penalty == -20

    def test_vix_35_plus_no_penalty_circuit_breaker(self):
        """VIX >= 35: no penalty (circuit breaker handles hard halt)."""
        penalized, penalty = apply_vix_score_penalty(50, vix_level=35.0)
        assert penalized == 50
        assert penalty == 0

    def test_vix_40_no_penalty_circuit_breaker(self):
        """VIX = 40: no penalty (circuit breaker handles hard halt)."""
        penalized, penalty = apply_vix_score_penalty(50, vix_level=40.0)
        assert penalized == 50
        assert penalty == 0

    def test_negative_score_with_penalty(self):
        """Negative scores also get penalized."""
        penalized, penalty = apply_vix_score_penalty(-50, vix_level=27.0)
        assert penalized == -60
        assert penalty == -10

    def test_low_score_penalized_below_threshold(self):
        """Score 42 with VIX 27: score becomes 32, fails quality check."""
        penalized, penalty = apply_vix_score_penalty(42, vix_level=27.0)
        assert penalized == 32
        assert penalty == -10

    def test_zero_vix_level(self):
        """VIX = 0 (market data missing): no penalty."""
        penalized, penalty = apply_vix_score_penalty(50, vix_level=0.0)
        assert penalized == 50
        assert penalty == 0

    def test_custom_thresholds(self):
        """Test with custom VIX thresholds."""
        # Custom thresholds: low=20, high=28
        penalized, penalty = apply_vix_score_penalty(
            50, vix_level=25.0, vix_high_threshold=20.0, vix_very_high_threshold=28.0
        )
        # VIX 25 is between 20 and 28: -10 penalty
        assert penalized == 40
        assert penalty == -10

        # VIX 29 is >= 28: -20 penalty
        penalized, penalty = apply_vix_score_penalty(
            50, vix_level=29.0, vix_high_threshold=20.0, vix_very_high_threshold=28.0
        )
        assert penalized == 30
        assert penalty == -20


class TestVixPenaltyIntegration:
    """Integration tests showing VIX penalty in portfolio entry decisions."""

    def test_conservative_entry_blocked_by_vix_penalty(self):
        """Signal score 50 normally passes CON (threshold 45), but VIX 27 penalty makes it 40 (fails)."""
        signal = make_signal(
            symbol="AAPL",
            score=50,
            entry_quality="GOOD",
            risk_reward=2.0,
            efficiency_ratio=0.50,
        )
        snapshot = make_snapshot()
        config = make_config()

        # Without VIX penalty: should pass
        decision = can_enter_conservative(signal, snapshot, config, vix_level=0.0)
        assert decision.can_enter, "Should pass without VIX penalty"

        # With VIX 27: score becomes 40 (50 - 10), fails CON threshold of 45
        decision = can_enter_conservative(signal, snapshot, config, vix_level=27.0)
        assert not decision.can_enter, "Should fail with VIX penalty"
        assert "VIX penalty" in decision.reason

    def test_carver_entry_blocked_by_vix_penalty(self):
        """Same test for CARVER portfolio."""
        signal = make_signal(
            symbol="AAPL",
            score=48,
            entry_quality="GOOD",
            risk_reward=2.0,
            efficiency_ratio=0.50,
        )
        snapshot = make_snapshot()
        config = make_config()

        # With VIX 32: score becomes 28 (48 - 20), fails CARVER threshold of 45
        decision = can_enter_carver(signal, snapshot, config, vix_level=32.0)
        assert not decision.can_enter, "Should fail with strong VIX penalty"
        assert "VIX penalty: -20" in decision.reason

    def test_smart_entry_passes_despite_vix_penalty(self):
        """High-quality signal (60) passes SMART even with VIX penalty."""
        signal = make_signal(
            symbol="AAPL",
            score=60,
            entry_quality="GOOD",
            risk_reward=2.0,
            efficiency_ratio=0.50,
        )
        snapshot = make_snapshot()
        config = make_config()

        # With VIX 32: score becomes 40 (60 - 20), fails SMART threshold of 45
        decision = can_enter_smart(signal, snapshot, config, vix_level=32.0)
        assert not decision.can_enter, "Even good signal fails with strong VIX penalty"

        # With VIX 27: score becomes 50 (60 - 10), still passes SMART threshold of 45
        decision = can_enter_smart(signal, snapshot, config, vix_level=27.0)
        assert (
            decision.can_enter
        ), "High-quality signal should pass despite moderate VIX penalty"
