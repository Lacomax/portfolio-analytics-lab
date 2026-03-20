"""
Tests for src.core.entry_filters - Entry filter pipeline.

Tests individual filter functions and portfolio-specific decision functions.
Consolidated from test_core_entry_filters + test_entry_filters_dynamic_rr
+ test_entry_filters_extended (v3.111.0).
"""

import pandas as pd
import pytest

from src.core.entry_filters import (
    FOREX_MIN_SCORE_SCALE,
    apply_vix_score_penalty,
    can_enter_carver,
    can_enter_conservative,
    can_enter_hybrid,
    can_enter_max,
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
    get_dynamic_rr,
    get_hybrid_dynamic_rr,
)
from src.core.trading_config import (
    CryptoConfig,
    HybridCryptoConfig,
    HybridStockConfig,
    MaxEntryConfig,
    PositionLimits,
    TradingConfig,
)
from src.core.types import PortfolioSnapshot
from tests.conftest import make_config, make_signal, make_snapshot

# Default VIX thresholds for dynamic R:R (matches config.yaml vix_thresholds.rr_high/rr_low)
VIX_RR_HIGH = 25.0
VIX_RR_LOW = 15.0


def make_config_crypto(**kwargs) -> TradingConfig:
    """Wrapper: allow crypto entries by default so R:R tests aren't blocked by max_crypto=0."""
    if "positions" not in kwargs:
        kwargs["positions"] = PositionLimits(max_crypto=4)
    return make_config(**kwargs)


def make_config_forex(**kwargs) -> TradingConfig:
    """Wrapper: allow forex entries by default so scoring tests aren't blocked by max_forex=0."""
    if "positions" not in kwargs:
        kwargs["positions"] = PositionLimits(max_forex=3)
    return make_config(**kwargs)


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

    def test_zero_score_long(self):
        """Zero → long (safe default; neutral guard blocks score=0 upstream)."""
        assert get_direction({"score": 0}) == "long"

    def test_missing_score_long(self):
        """Missing score defaults to 0 → long."""
        assert get_direction({}) == "long"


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
        """Negative scores get dampened toward zero (magnitude reduced)."""
        penalized, penalty = apply_vix_score_penalty(-50, vix_level=27.0)
        assert penalized == -40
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
        assert decision.can_enter, "High-quality signal should pass despite moderate VIX penalty"


# =============================================================================
# Dynamic R:R tests (merged from test_entry_filters_dynamic_rr.py)
# =============================================================================


class TestGetHybridDynamicRR:
    """Test VIX-based R:R thresholds for HYBRID portfolio."""

    def test_crypto_high_vol(self):
        """VIX > 25 -> rr_high_vol (2.0 for crypto)."""
        cfg = HybridCryptoConfig()
        assert get_hybrid_dynamic_rr(cfg, 30.0, VIX_RR_HIGH, VIX_RR_LOW) == 2.0

    def test_crypto_normal_vol(self):
        """VIX 15-25 -> rr_normal_vol (1.7 for crypto, CPCV 2026-02-14)."""
        cfg = HybridCryptoConfig()
        assert get_hybrid_dynamic_rr(cfg, 20.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7

    def test_crypto_low_vol(self):
        """VIX < 15 -> rr_low_vol (1.2 for crypto)."""
        cfg = HybridCryptoConfig()
        assert get_hybrid_dynamic_rr(cfg, 12.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.2

    def test_crypto_boundary_25(self):
        """VIX == 25 -> normal (boundary: > 25 triggers high)."""
        cfg = HybridCryptoConfig()
        assert get_hybrid_dynamic_rr(cfg, 25.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7

    def test_crypto_boundary_15(self):
        """VIX == 15 -> normal (boundary: < 15 triggers low)."""
        cfg = HybridCryptoConfig()
        assert get_hybrid_dynamic_rr(cfg, 15.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7

    def test_stock_high_vol(self):
        """Stock path: VIX > 25 -> rr_high_vol (2.0)."""
        cfg = HybridStockConfig()
        assert get_hybrid_dynamic_rr(cfg, 30.0, VIX_RR_HIGH, VIX_RR_LOW) == 2.0

    def test_stock_normal_vol(self):
        """Stock path: VIX 15-25 -> rr_normal_vol (1.7, CPCV 2026-02-14)."""
        cfg = HybridStockConfig()
        assert get_hybrid_dynamic_rr(cfg, 20.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7

    def test_stock_low_vol(self):
        """Stock path: VIX < 15 -> rr_low_vol (1.2)."""
        cfg = HybridStockConfig()
        assert get_hybrid_dynamic_rr(cfg, 10.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.2

    def test_dynamic_rr_disabled_returns_normal(self):
        """dynamic_rr=False -> always returns rr_normal_vol regardless of VIX."""
        cfg = HybridCryptoConfig(dynamic_rr=False)
        assert get_hybrid_dynamic_rr(cfg, 30.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7
        assert get_hybrid_dynamic_rr(cfg, 10.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7

    def test_extreme_vix_high(self):
        """Very high VIX (50+) still returns high_vol threshold."""
        cfg = HybridCryptoConfig()
        assert get_hybrid_dynamic_rr(cfg, 50.0, VIX_RR_HIGH, VIX_RR_LOW) == 2.0

    def test_extreme_vix_low(self):
        """Very low VIX (5) still returns low_vol threshold."""
        cfg = HybridStockConfig()
        assert get_hybrid_dynamic_rr(cfg, 5.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.2


class TestGetDynamicRR:
    """Test VIX-based R:R thresholds for MAX portfolio."""

    def test_max_high_vol(self):
        cfg = MaxEntryConfig()
        assert get_dynamic_rr(cfg, 30.0, VIX_RR_HIGH, VIX_RR_LOW) == 2.0

    def test_max_normal_vol(self):
        cfg = MaxEntryConfig()
        assert get_dynamic_rr(cfg, 20.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7

    def test_max_low_vol(self):
        cfg = MaxEntryConfig()
        assert get_dynamic_rr(cfg, 10.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.2

    def test_max_boundary_25(self):
        cfg = MaxEntryConfig()
        assert get_dynamic_rr(cfg, 25.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7

    def test_max_boundary_15(self):
        cfg = MaxEntryConfig()
        assert get_dynamic_rr(cfg, 15.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7

    def test_max_disabled(self):
        """dynamic_rr=False -> always normal_vol."""
        cfg = MaxEntryConfig(dynamic_rr=False)
        assert get_dynamic_rr(cfg, 30.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7
        assert get_dynamic_rr(cfg, 10.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7

    def test_custom_thresholds(self):
        """Custom R:R values are respected."""
        cfg = MaxEntryConfig(rr_high_vol=3.0, rr_normal_vol=2.0, rr_low_vol=1.0)
        assert get_dynamic_rr(cfg, 30.0, VIX_RR_HIGH, VIX_RR_LOW) == 3.0
        assert get_dynamic_rr(cfg, 20.0, VIX_RR_HIGH, VIX_RR_LOW) == 2.0
        assert get_dynamic_rr(cfg, 10.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.0


class TestCanEnterHybridDynamicRR:
    """Test HYBRID entry decisions with VIX-aware R:R thresholds."""

    def test_crypto_high_vix_good_rr_enters(self):
        signal = make_signal(symbol="BTC-USD", risk_reward=2.5)
        snap = make_snapshot()
        config = make_config_crypto()
        result = can_enter_hybrid(signal, snap, config, vix_level=30.0)
        assert result.can_enter

    def test_crypto_high_vix_low_rr_rejected(self):
        signal = make_signal(symbol="BTC-USD", risk_reward=1.5)
        snap = make_snapshot()
        config = make_config_crypto()
        result = can_enter_hybrid(signal, snap, config, vix_level=30.0)
        assert not result.can_enter
        assert "R:R" in result.reason
        assert "VIX" in result.reason

    def test_crypto_low_vix_relaxed_rr(self):
        signal = make_signal(symbol="BTC-USD", risk_reward=1.3)
        snap = make_snapshot()
        config = make_config_crypto()
        result = can_enter_hybrid(signal, snap, config, vix_level=12.0)
        assert result.can_enter

    def test_crypto_normal_vix_moderate_rr(self):
        signal = make_signal(symbol="BTC-USD", risk_reward=1.8)
        snap = make_snapshot()
        config = make_config_crypto()
        result = can_enter_hybrid(signal, snap, config, vix_level=20.0)
        assert result.can_enter

    def test_crypto_normal_vix_insufficient_rr(self):
        signal = make_signal(symbol="BTC-USD", risk_reward=1.5)
        snap = make_snapshot()
        config = make_config_crypto()
        result = can_enter_hybrid(signal, snap, config, vix_level=20.0)
        assert not result.can_enter
        assert "R:R" in result.reason

    def test_stock_high_vix_good_rr_enters(self):
        signal = make_signal(symbol="SAP.DE", risk_reward=2.5)
        snap = make_snapshot()
        config = make_config_crypto()
        result = can_enter_hybrid(signal, snap, config, vix_level=30.0)
        assert result.can_enter

    def test_stock_high_vix_low_rr_rejected(self):
        signal = make_signal(symbol="SAP.DE", risk_reward=1.5)
        snap = make_snapshot()
        config = make_config_crypto()
        result = can_enter_hybrid(signal, snap, config, vix_level=30.0)
        assert not result.can_enter
        assert "R:R" in result.reason

    def test_stock_normal_vix_moderate_rr(self):
        signal = make_signal(symbol="SAP.DE", risk_reward=1.8)
        snap = make_snapshot()
        config = make_config_crypto()
        result = can_enter_hybrid(signal, snap, config, vix_level=20.0)
        assert result.can_enter

    def test_stock_low_vix_relaxed_rr(self):
        signal = make_signal(symbol="SAP.DE", risk_reward=1.5)
        snap = make_snapshot()
        config = make_config_crypto()
        result = can_enter_hybrid(signal, snap, config, vix_level=12.0)
        assert result.can_enter

    def test_stock_low_vix_insufficient_rr(self):
        signal = make_signal(symbol="SAP.DE", risk_reward=1.1)
        snap = make_snapshot()
        config = make_config_crypto()
        result = can_enter_hybrid(signal, snap, config, vix_level=12.0)
        assert not result.can_enter

    def test_zero_rr_rejected(self):
        """C1 FIX: R:R=0 is now rejected."""
        signal = make_signal(symbol="BTC-USD", risk_reward=0)
        snap = make_snapshot()
        config = make_config_crypto()
        result = can_enter_hybrid(signal, snap, config, vix_level=30.0)
        assert not result.can_enter
        assert "R:R" in result.reason

    def test_default_vix_level(self):
        """Default vix_level=20.0 uses normal_vol thresholds."""
        signal = make_signal(symbol="BTC-USD", risk_reward=1.8)
        snap = make_snapshot()
        config = make_config_crypto()
        result = can_enter_hybrid(signal, snap, config)
        assert result.can_enter

    def test_crypto_excluded_symbols_check(self):
        signal = make_signal(symbol="IONQ-USD", risk_reward=3.0, score=65)
        snap = make_snapshot()
        config = make_config_crypto()
        result = can_enter_hybrid(signal, snap, config, vix_level=20.0)
        assert result.can_enter


class TestCanEnterMaxDynamicRR:
    """Test MAX entry decisions with VIX-aware R:R thresholds."""

    def test_crypto_high_vix_good_rr(self):
        signal = make_signal(symbol="BTC-USD", risk_reward=2.5, score=70)
        snap = make_snapshot(name="MAX")
        config = make_config_crypto()
        result = can_enter_max(signal, snap, config, vix_level=30.0)
        assert result.can_enter

    def test_crypto_high_vix_low_rr(self):
        signal = make_signal(symbol="BTC-USD", risk_reward=1.5, score=70)
        snap = make_snapshot(name="MAX")
        config = make_config_crypto()
        result = can_enter_max(signal, snap, config, vix_level=30.0)
        assert not result.can_enter
        assert "MAX: R:R" in result.reason

    def test_stock_normal_vix(self):
        signal = make_signal(symbol="SAP.DE", risk_reward=2.1, score=55)
        snap = make_snapshot(name="MAX")
        config = make_config_crypto()
        result = can_enter_max(signal, snap, config, vix_level=20.0)
        assert result.can_enter

    def test_low_vix_relaxed(self):
        signal = make_signal(symbol="BTC-USD", risk_reward=1.3, score=50)
        snap = make_snapshot(name="MAX")
        config = make_config_crypto()
        result = can_enter_max(signal, snap, config, vix_level=10.0)
        assert result.can_enter

    def test_zero_rr_rejected(self):
        signal = make_signal(symbol="BTC-USD", risk_reward=0, score=70)
        snap = make_snapshot(name="MAX")
        config = make_config_crypto()
        result = can_enter_max(signal, snap, config, vix_level=30.0)
        assert not result.can_enter
        assert "R:R" in result.reason

    def test_volume_ratio_set_on_success(self):
        signal = make_signal(symbol="BTC-USD", risk_reward=2.5, score=50)
        snap = make_snapshot(name="MAX")
        config = make_config_crypto()
        volumes = [1000] * 20 + [2000]
        df = pd.DataFrame({"close": list(range(100, 121)), "volume": volumes})
        result = can_enter_max(signal, snap, config, df=df, vix_level=20.0)
        assert result.can_enter
        assert result.volume_ratio == pytest.approx(2.0)
        assert "volume_ratio" not in signal

    def test_low_volume_rejected(self):
        signal = make_signal(symbol="BTC-USD", risk_reward=2.5, score=50)
        snap = make_snapshot(name="MAX")
        config = make_config_crypto()
        volumes = [1000] * 20 + [500]
        df = pd.DataFrame({"close": list(range(100, 121)), "volume": volumes})
        result = can_enter_max(signal, snap, config, df=df, vix_level=20.0)
        assert not result.can_enter
        assert "volume" in result.reason.lower()


class TestDynamicRRProperties:
    """Property-based tests for dynamic R:R logic."""

    def test_higher_vix_means_higher_rr_requirement(self):
        cfg = HybridCryptoConfig()
        low = get_hybrid_dynamic_rr(cfg, 10.0, VIX_RR_HIGH, VIX_RR_LOW)
        normal = get_hybrid_dynamic_rr(cfg, 20.0, VIX_RR_HIGH, VIX_RR_LOW)
        high = get_hybrid_dynamic_rr(cfg, 30.0, VIX_RR_HIGH, VIX_RR_LOW)
        assert low <= normal <= high

    def test_stock_higher_rr_than_crypto_at_same_vix(self):
        crypto_cfg = HybridCryptoConfig()
        stock_cfg = HybridStockConfig()
        assert get_hybrid_dynamic_rr(
            stock_cfg, 20.0, VIX_RR_HIGH, VIX_RR_LOW
        ) >= get_hybrid_dynamic_rr(crypto_cfg, 20.0, VIX_RR_HIGH, VIX_RR_LOW)
        assert get_hybrid_dynamic_rr(
            stock_cfg, 10.0, VIX_RR_HIGH, VIX_RR_LOW
        ) >= get_hybrid_dynamic_rr(crypto_cfg, 10.0, VIX_RR_HIGH, VIX_RR_LOW)

    def test_both_use_same_high_vol_threshold(self):
        crypto_cfg = HybridCryptoConfig()
        stock_cfg = HybridStockConfig()
        assert get_hybrid_dynamic_rr(
            crypto_cfg, 30.0, VIX_RR_HIGH, VIX_RR_LOW
        ) == get_hybrid_dynamic_rr(stock_cfg, 30.0, VIX_RR_HIGH, VIX_RR_LOW)


# =============================================================================
# Extended tests (merged from test_entry_filters_extended.py)
# Renamed: TestGetDynamicRR -> TestGetDynamicRRCustomValues
#          TestGetHybridDynamicRR -> TestGetHybridDynamicRRCustomValues
# =============================================================================


class TestGetDynamicRRCustomValues:
    """Test MAX portfolio dynamic R:R with custom config values."""

    def _make_entry_cfg(self, **kwargs) -> MaxEntryConfig:
        defaults = {
            "min_quality": "GOOD",
            "min_score": 40,
            "dynamic_rr": True,
            "rr_high_vol": 2.5,
            "rr_normal_vol": 1.7,
            "rr_low_vol": 1.5,
            "min_rr_ratio": 1.2,
        }
        defaults.update(kwargs)
        return MaxEntryConfig(**defaults)

    def test_high_vix_returns_high_rr(self):
        cfg = self._make_entry_cfg()
        assert (
            get_dynamic_rr(cfg, vix_level=30.0, vix_high_threshold=25, vix_low_threshold=15) == 2.5
        )

    def test_low_vix_returns_low_rr(self):
        cfg = self._make_entry_cfg()
        assert (
            get_dynamic_rr(cfg, vix_level=12.0, vix_high_threshold=25, vix_low_threshold=15) == 1.5
        )

    def test_normal_vix_returns_normal_rr(self):
        cfg = self._make_entry_cfg()
        assert (
            get_dynamic_rr(cfg, vix_level=20.0, vix_high_threshold=25, vix_low_threshold=15) == 1.7
        )

    def test_vix_at_high_boundary(self):
        """VIX exactly at high threshold is NORMAL (not high)."""
        cfg = self._make_entry_cfg()
        assert (
            get_dynamic_rr(cfg, vix_level=25.0, vix_high_threshold=25, vix_low_threshold=15) == 1.7
        )

    def test_vix_at_low_boundary(self):
        """VIX exactly at low threshold is NORMAL (not low)."""
        cfg = self._make_entry_cfg()
        assert (
            get_dynamic_rr(cfg, vix_level=15.0, vix_high_threshold=25, vix_low_threshold=15) == 1.7
        )

    def test_dynamic_rr_disabled_returns_normal(self):
        cfg = self._make_entry_cfg(dynamic_rr=False)
        assert (
            get_dynamic_rr(cfg, vix_level=50.0, vix_high_threshold=25, vix_low_threshold=15) == 1.7
        )


class TestGetHybridDynamicRRCustomValues:
    """Test HYBRID portfolio dynamic R:R with custom config values."""

    def _make_entry_cfg(self, **kwargs) -> HybridCryptoConfig:
        defaults = {
            "min_score": 50,
            "dynamic_rr": True,
            "rr_high_vol": 2.0,
            "rr_normal_vol": 1.3,
            "rr_low_vol": 1.2,
        }
        defaults.update(kwargs)
        return HybridCryptoConfig(**defaults)

    def test_high_vix_returns_high(self):
        cfg = self._make_entry_cfg()
        assert (
            get_hybrid_dynamic_rr(cfg, vix_level=30.0, vix_high_threshold=25, vix_low_threshold=15)
            == 2.0
        )

    def test_low_vix_returns_low(self):
        cfg = self._make_entry_cfg()
        assert (
            get_hybrid_dynamic_rr(cfg, vix_level=10.0, vix_high_threshold=25, vix_low_threshold=15)
            == 1.2
        )

    def test_normal_vix_returns_normal(self):
        cfg = self._make_entry_cfg()
        assert (
            get_hybrid_dynamic_rr(cfg, vix_level=20.0, vix_high_threshold=25, vix_low_threshold=15)
            == 1.3
        )

    def test_dynamic_disabled(self):
        cfg = self._make_entry_cfg(dynamic_rr=False)
        assert (
            get_hybrid_dynamic_rr(cfg, vix_level=50.0, vix_high_threshold=25, vix_low_threshold=15)
            == 1.3
        )


class TestCanEnterMaxExtended:
    """Test MAX portfolio entry filter — extended scenarios."""

    def test_good_stock_signal_enters(self):
        signal = make_signal(symbol="SAP.DE", score=65, risk_reward=2.0)
        snap = make_snapshot(name="MAX", open_symbols=[])
        config = make_config_crypto()
        result = can_enter_max(signal, snap, config, vix_level=20.0)
        assert result.can_enter
        assert result.direction == "long"

    def test_good_crypto_signal_enters(self):
        signal = make_signal(symbol="BTC-USD", score=65, risk_reward=2.0)
        snap = make_snapshot(name="MAX", open_symbols=[])
        config = make_config_crypto()
        result = can_enter_max(signal, snap, config, vix_level=20.0)
        assert result.can_enter

    def test_crypto_low_score_rejected(self):
        signal = make_signal(symbol="BTC-USD", score=40)
        snap = make_snapshot(name="MAX")
        config = make_config_crypto()
        result = can_enter_max(signal, snap, config)
        assert not result.can_enter
        assert "Score" in result.reason

    def test_crypto_at_min_score_passes(self):
        signal = make_signal(symbol="BTC-USD", score=45, risk_reward=2.0)
        snap = make_snapshot(name="MAX", open_symbols=[])
        config = make_config_crypto()
        result = can_enter_max(signal, snap, config, vix_level=20.0)
        assert result.can_enter

    def test_stock_low_score_rejected(self):
        signal = make_signal(symbol="AAPL", score=40)
        snap = make_snapshot(name="MAX")
        config = make_config_crypto()
        result = can_enter_max(signal, snap, config)
        assert not result.can_enter
        assert "Score" in result.reason

    def test_stock_high_vix_rr_filter(self):
        signal = make_signal(symbol="AAPL", score=80, risk_reward=1.8)
        snap = make_snapshot(name="MAX", open_symbols=[])
        config = make_config_crypto()
        result = can_enter_max(signal, snap, config, vix_level=30.0)
        assert not result.can_enter
        assert "R:R" in result.reason

    def test_stock_low_vix_relaxed_rr(self):
        signal = make_signal(symbol="AAPL", score=65, risk_reward=1.6)
        snap = make_snapshot(name="MAX", open_symbols=[])
        config = make_config_crypto()
        result = can_enter_max(signal, snap, config, vix_level=12.0)
        assert result.can_enter

    def test_poor_quality_rejected(self):
        signal = make_signal(entry_quality="POOR")
        snap = make_snapshot(name="MAX")
        config = make_config_crypto()
        result = can_enter_max(signal, snap, config)
        assert not result.can_enter

    def test_duplicate_symbol_rejected(self):
        signal = make_signal(symbol="AAPL")
        snap = make_snapshot(name="MAX", open_symbols=["AAPL"])
        config = make_config_crypto()
        result = can_enter_max(signal, snap, config)
        assert not result.can_enter

    def test_excluded_symbol_rejected(self):
        signal = make_signal(symbol="IONQ")
        snap = make_snapshot(name="MAX")
        config = make_config_crypto()
        result = can_enter_max(signal, snap, config)
        assert not result.can_enter
        assert "Excluded" in result.reason

    def test_neutral_signal_rejected(self):
        signal = make_signal(score=0)
        snap = make_snapshot(name="MAX")
        config = make_config_crypto()
        result = can_enter_max(signal, snap, config)
        assert not result.can_enter

    def test_low_efficiency_ratio_rejected(self):
        signal = make_signal(efficiency_ratio=0.05)
        snap = make_snapshot(name="MAX", open_symbols=[])
        config = make_config_crypto()
        result = can_enter_max(signal, snap, config)
        assert not result.can_enter
        assert "Choppy" in result.reason

    def test_short_direction(self):
        signal = make_signal(score=-65, risk_reward=2.0)
        snap = make_snapshot(name="MAX", open_symbols=[])
        config = make_config_crypto()
        result = can_enter_max(signal, snap, config)
        assert result.can_enter
        assert result.direction == "short"

    def test_volume_check_with_df(self):
        signal = make_signal(symbol="AAPL", score=65, risk_reward=2.0)
        snap = make_snapshot(name="MAX", open_symbols=[])
        config = make_config_crypto()
        volumes = [1000] * 20 + [500]
        df = pd.DataFrame({"close": list(range(100, 121)), "volume": volumes})
        result = can_enter_max(signal, snap, config, df=df, vix_level=20.0)
        assert not result.can_enter
        assert "volume" in result.reason.lower()

    def test_volume_passes_with_good_volume(self):
        signal = make_signal(symbol="AAPL", score=65, risk_reward=2.0)
        snap = make_snapshot(name="MAX", open_symbols=[])
        config = make_config_crypto()
        volumes = [1000] * 20 + [2000]
        df = pd.DataFrame({"close": list(range(100, 121)), "volume": volumes})
        result = can_enter_max(signal, snap, config, df=df, vix_level=20.0)
        assert result.can_enter


class TestPositionLimitsExtended:
    """Edge cases for position limits not covered in base tests."""

    def test_max_futures_reached(self):
        snap = make_snapshot(num_positions=5, num_futures=4)
        config = make_config_crypto(positions=PositionLimits(max_futures=4))
        ok, reason = check_position_limits("MES-FUT", snap, config)
        assert not ok
        assert "futures" in reason.lower()

    def test_max_forex_reached(self):
        snap = make_snapshot(num_positions=5, num_forex=3)
        config = make_config_crypto(positions=PositionLimits(max_forex=3))
        ok, reason = check_position_limits("EURUSD-FX", snap, config)
        assert not ok
        assert "forex" in reason.lower()

    def test_max_cfds_reached(self):
        snap = make_snapshot(num_positions=5, num_cfds=3)
        config = make_config_crypto(positions=PositionLimits(max_cfds=3))
        ok, reason = check_position_limits("IBUS500-CFD", snap, config)
        assert not ok
        assert "cfd" in reason.lower()

    def test_crypto_futures_counts_as_futures(self):
        """MET-FUT should be counted as futures, not crypto."""
        snap = make_snapshot(num_positions=5, num_futures=4)
        config = make_config_crypto(positions=PositionLimits(max_futures=4))
        ok, reason = check_position_limits("MET-FUT", snap, config)
        assert not ok
        assert "futures" in reason.lower()

        snap2 = make_snapshot(num_positions=5, num_crypto=4, num_futures=0)
        config2 = make_config_crypto(positions=PositionLimits(max_crypto=4, max_futures=4))
        ok2, _ = check_position_limits("MET-FUT", snap2, config2)
        assert ok2, "MET-FUT should not be blocked by full crypto pool"


class TestRiskRewardExtended:
    def test_negative_rr_rejected(self):
        ok, msg = check_risk_reward({"risk_reward": -1.0}, 1.2)
        assert not ok
        assert "Invalid" in msg

    def test_very_high_rr_passes(self):
        ok, _ = check_risk_reward({"risk_reward": 10.0}, 1.2)
        assert ok

    def test_at_exact_threshold_passes(self):
        ok, _ = check_risk_reward({"risk_reward": 1.2}, 1.2)
        assert ok

    def test_just_below_threshold_fails(self):
        ok, _ = check_risk_reward({"risk_reward": 1.19}, 1.2)
        assert not ok


class TestAllPortfoliosMaxPositions:
    """Verify MAX portfolio filter respects max_total position limit."""

    def test_max_rejects_at_limit(self):
        signal = make_signal(symbol="AAPL")
        snap = make_snapshot(name="MAX", num_positions=10)
        config = make_config_crypto(positions=PositionLimits(max_total=10))
        result = can_enter_max(signal, snap, config)
        assert not result.can_enter

    def test_max_allows_european_bonus(self):
        """European symbol gets +1 bonus slot."""
        signal = make_signal(symbol="SAP.DE", risk_reward=2.0)
        snap = make_snapshot(name="MAX", num_positions=10, open_symbols=[])
        config = make_config_crypto(positions=PositionLimits(max_total=10))
        result = can_enter_max(signal, snap, config)
        assert result.can_enter


# =============================================================================
# Forex Min Score Scaling (v3.116.2)
# =============================================================================


class TestForexMinScoreScaling:
    """Forex scores are halved by TECHNICAL_SCALE (0.5x).
    Entry min_score thresholds must scale proportionally."""

    def test_scale_constant_is_half(self):
        assert FOREX_MIN_SCORE_SCALE == 0.5

    def test_forex_score_23_passes_con(self):
        """Forex score=23 should pass CON (min_score=45, scaled to 22)."""
        signal = make_signal(symbol="EURUSD-FX", score=23, risk_reward=2.0, efficiency_ratio=0.35)
        snap = make_snapshot(open_symbols=[])
        config = make_config_forex()
        result = can_enter_conservative(signal, snap, config)
        assert result.can_enter

    def test_forex_score_21_rejected_con(self):
        """Forex score=21 should fail CON (min_score=45, scaled to 22)."""
        signal = make_signal(symbol="EURUSD-FX", score=21, risk_reward=2.0, efficiency_ratio=0.35)
        snap = make_snapshot(open_symbols=[])
        config = make_config_forex()
        result = can_enter_conservative(signal, snap, config)
        assert not result.can_enter

    def test_stock_score_23_rejected_con(self):
        """Stock score=23 should still fail CON (min_score=45, no scaling)."""
        signal = make_signal(symbol="SAP.DE", score=23, risk_reward=2.0)
        snap = make_snapshot(open_symbols=[])
        config = make_config()
        result = can_enter_conservative(signal, snap, config)
        assert not result.can_enter

    def test_forex_score_23_passes_smart(self):
        """Forex score=23 should pass SMART (min_score=45, scaled to 22)."""
        signal = make_signal(symbol="GBPUSD-FX", score=23, risk_reward=2.0, efficiency_ratio=0.35)
        snap = make_snapshot(open_symbols=[])
        config = make_config_forex()
        result = can_enter_smart(signal, snap, config)
        assert result.can_enter

    def test_forex_score_23_passes_carver(self):
        """Forex score=23 should pass CARVER (min_score=45, scaled to 22)."""
        signal = make_signal(symbol="USDJPY-FX", score=23, risk_reward=2.0, efficiency_ratio=0.35)
        snap = make_snapshot(open_symbols=[])
        config = make_config_forex()
        result = can_enter_carver(signal, snap, config)
        assert result.can_enter
