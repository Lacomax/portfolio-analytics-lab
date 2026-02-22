"""
Extended tests for src.core.entry_filters — Coverage for can_enter_max,
get_dynamic_rr, get_hybrid_dynamic_rr, and edge cases not in base test file.

Complements test_core_entry_filters.py (which covers CON/SMART/HYBRID/CARVER
and individual filter functions).
"""

import pandas as pd

from src.core.entry_filters import (
    can_enter_max,
    check_position_limits,
    check_risk_reward,
    get_dynamic_rr,
    get_hybrid_dynamic_rr,
)
from src.core.trading_config import (
    HybridCryptoConfig,
    MaxEntryConfig,
    PositionLimits,
    TradingConfig,
)
from src.core.types import PortfolioSnapshot


def make_config(**kwargs) -> TradingConfig:
    # Allow crypto entries by default so MAX tests aren't blocked by max_crypto=0
    if "positions" not in kwargs:
        kwargs["positions"] = PositionLimits(max_crypto=4)
    return TradingConfig.from_overrides(**kwargs)


def make_snapshot(**kwargs) -> PortfolioSnapshot:
    defaults = {"name": "MAX", "equity": 10000.0, "cash": 8000.0, "num_positions": 2}
    defaults.update(kwargs)
    return PortfolioSnapshot(**defaults)


def make_signal(**kwargs) -> dict:
    defaults = {
        "symbol": "SAP.DE",
        "score": 65,
        "entry_quality": "EXCELLENT",
        "risk_reward": 2.0,
        "efficiency_ratio": 0.30,
        "price": 150.0,
    }
    defaults.update(kwargs)
    return defaults


# =============================================================================
# get_dynamic_rr (MAX portfolio R:R calculation)
# =============================================================================


class TestGetDynamicRR:
    """Test MAX portfolio dynamic R:R based on VIX."""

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
            get_dynamic_rr(
                cfg, vix_level=30.0, vix_high_threshold=25, vix_low_threshold=15
            )
            == 2.5
        )

    def test_low_vix_returns_low_rr(self):
        cfg = self._make_entry_cfg()
        assert (
            get_dynamic_rr(
                cfg, vix_level=12.0, vix_high_threshold=25, vix_low_threshold=15
            )
            == 1.5
        )

    def test_normal_vix_returns_normal_rr(self):
        cfg = self._make_entry_cfg()
        assert (
            get_dynamic_rr(
                cfg, vix_level=20.0, vix_high_threshold=25, vix_low_threshold=15
            )
            == 1.7
        )

    def test_vix_at_high_boundary(self):
        """VIX exactly at high threshold is NORMAL (not high)."""
        cfg = self._make_entry_cfg()
        assert (
            get_dynamic_rr(
                cfg, vix_level=25.0, vix_high_threshold=25, vix_low_threshold=15
            )
            == 1.7
        )

    def test_vix_at_low_boundary(self):
        """VIX exactly at low threshold is NORMAL (not low)."""
        cfg = self._make_entry_cfg()
        assert (
            get_dynamic_rr(
                cfg, vix_level=15.0, vix_high_threshold=25, vix_low_threshold=15
            )
            == 1.7
        )

    def test_dynamic_rr_disabled_returns_normal(self):
        cfg = self._make_entry_cfg(dynamic_rr=False)
        assert (
            get_dynamic_rr(
                cfg, vix_level=50.0, vix_high_threshold=25, vix_low_threshold=15
            )
            == 1.7
        )


# =============================================================================
# get_hybrid_dynamic_rr
# =============================================================================


class TestGetHybridDynamicRR:
    """Test HYBRID portfolio dynamic R:R."""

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
            get_hybrid_dynamic_rr(
                cfg, vix_level=30.0, vix_high_threshold=25, vix_low_threshold=15
            )
            == 2.0
        )

    def test_low_vix_returns_low(self):
        cfg = self._make_entry_cfg()
        assert (
            get_hybrid_dynamic_rr(
                cfg, vix_level=10.0, vix_high_threshold=25, vix_low_threshold=15
            )
            == 1.2
        )

    def test_normal_vix_returns_normal(self):
        cfg = self._make_entry_cfg()
        assert (
            get_hybrid_dynamic_rr(
                cfg, vix_level=20.0, vix_high_threshold=25, vix_low_threshold=15
            )
            == 1.3
        )

    def test_dynamic_disabled(self):
        cfg = self._make_entry_cfg(dynamic_rr=False)
        assert (
            get_hybrid_dynamic_rr(
                cfg, vix_level=50.0, vix_high_threshold=25, vix_low_threshold=15
            )
            == 1.3
        )


# =============================================================================
# can_enter_max
# =============================================================================


class TestCanEnterMax:
    """Test MAX portfolio entry filter."""

    def test_good_stock_signal_enters(self):
        signal = make_signal(symbol="SAP.DE", score=65, risk_reward=2.0)
        snap = make_snapshot(open_symbols=[])
        config = make_config()
        result = can_enter_max(signal, snap, config, vix_level=20.0)
        assert result.can_enter
        assert result.direction == "long"

    def test_good_crypto_signal_enters(self):
        signal = make_signal(symbol="BTC-USD", score=65, risk_reward=2.0)
        snap = make_snapshot(open_symbols=[])
        config = make_config()
        result = can_enter_max(signal, snap, config, vix_level=20.0)
        assert result.can_enter

    def test_crypto_low_score_rejected(self):
        """MAX crypto min_score is 45 (Staged CPCV 2026-02-16)."""
        signal = make_signal(symbol="BTC-USD", score=40)
        snap = make_snapshot()
        config = make_config()
        result = can_enter_max(signal, snap, config)
        assert not result.can_enter
        assert "Score" in result.reason

    def test_crypto_at_min_score_passes(self):
        signal = make_signal(symbol="BTC-USD", score=45, risk_reward=2.0)
        snap = make_snapshot(open_symbols=[])
        config = make_config()
        result = can_enter_max(signal, snap, config, vix_level=20.0)
        assert result.can_enter

    def test_stock_low_score_rejected(self):
        """MAX stock min_score is 45 (Staged CPCV 2026-02-16)."""
        signal = make_signal(symbol="AAPL", score=40)
        snap = make_snapshot()
        config = make_config()
        result = can_enter_max(signal, snap, config)
        assert not result.can_enter
        assert "Score" in result.reason

    def test_stock_high_vix_rr_filter(self):
        """High VIX requires higher R:R for stocks."""
        # score=80 because VIX 30 applies -20 penalty → effective 60 (passes score check)
        signal = make_signal(symbol="AAPL", score=80, risk_reward=1.8)
        snap = make_snapshot(open_symbols=[])
        config = make_config()
        # VIX=30 → stock rr_high_vol = 2.5, so 1.8 is rejected
        result = can_enter_max(signal, snap, config, vix_level=30.0)
        assert not result.can_enter
        assert "R:R" in result.reason

    def test_stock_low_vix_relaxed_rr(self):
        """Low VIX allows lower R:R."""
        signal = make_signal(symbol="AAPL", score=65, risk_reward=1.6)
        snap = make_snapshot(open_symbols=[])
        config = make_config()
        # VIX=12 → stock rr_low_vol = 1.5, so 1.6 passes
        result = can_enter_max(signal, snap, config, vix_level=12.0)
        assert result.can_enter

    def test_poor_quality_rejected(self):
        signal = make_signal(entry_quality="POOR")
        snap = make_snapshot()
        config = make_config()
        result = can_enter_max(signal, snap, config)
        assert not result.can_enter

    def test_duplicate_symbol_rejected(self):
        signal = make_signal(symbol="AAPL")
        snap = make_snapshot(open_symbols=["AAPL"])
        config = make_config()
        result = can_enter_max(signal, snap, config)
        assert not result.can_enter

    def test_excluded_symbol_rejected(self):
        signal = make_signal(symbol="IONQ")
        snap = make_snapshot()
        config = make_config()
        result = can_enter_max(signal, snap, config)
        assert not result.can_enter
        assert "Excluded" in result.reason

    def test_neutral_signal_rejected(self):
        signal = make_signal(score=0)
        snap = make_snapshot()
        config = make_config()
        result = can_enter_max(signal, snap, config)
        assert not result.can_enter

    def test_low_efficiency_ratio_rejected(self):
        signal = make_signal(efficiency_ratio=0.05)
        snap = make_snapshot(open_symbols=[])
        config = make_config()
        result = can_enter_max(signal, snap, config)
        assert not result.can_enter
        assert "Choppy" in result.reason

    def test_short_direction(self):
        signal = make_signal(score=-65, risk_reward=2.0)
        snap = make_snapshot(open_symbols=[])
        config = make_config()
        result = can_enter_max(signal, snap, config)
        assert result.can_enter
        assert result.direction == "short"

    def test_volume_check_with_df(self):
        """MAX applies volume filter when df is provided."""
        signal = make_signal(symbol="AAPL", score=65, risk_reward=2.0)
        snap = make_snapshot(open_symbols=[])
        config = make_config()
        # Low volume df
        volumes = [1000] * 20 + [500]
        df = pd.DataFrame({"close": list(range(100, 121)), "volume": volumes})
        result = can_enter_max(signal, snap, config, df=df, vix_level=20.0)
        assert not result.can_enter
        assert "volume" in result.reason.lower()

    def test_volume_passes_with_good_volume(self):
        signal = make_signal(symbol="AAPL", score=65, risk_reward=2.0)
        snap = make_snapshot(open_symbols=[])
        config = make_config()
        volumes = [1000] * 20 + [2000]
        df = pd.DataFrame({"close": list(range(100, 121)), "volume": volumes})
        result = can_enter_max(signal, snap, config, df=df, vix_level=20.0)
        assert result.can_enter


# =============================================================================
# Position limits edge cases
# =============================================================================


class TestPositionLimitsExtended:
    """Edge cases for position limits not covered in base test."""

    def test_max_futures_reached(self):
        snap = make_snapshot(num_positions=5, num_futures=4)
        config = make_config(positions=PositionLimits(max_futures=4))
        ok, reason = check_position_limits("MES-FUT", snap, config)
        assert not ok
        assert "futures" in reason.lower()

    def test_max_forex_reached(self):
        snap = make_snapshot(num_positions=5, num_forex=3)
        config = make_config(positions=PositionLimits(max_forex=3))
        ok, reason = check_position_limits("EURUSD-FX", snap, config)
        assert not ok
        assert "forex" in reason.lower()

    def test_max_cfds_reached(self):
        snap = make_snapshot(num_positions=5, num_cfds=3)
        config = make_config(positions=PositionLimits(max_cfds=3))
        ok, reason = check_position_limits("IBUS500-CFD", snap, config)
        assert not ok
        assert "cfd" in reason.lower()

    def test_crypto_futures_counts_as_futures(self):
        """MET-FUT should be counted as futures, not crypto."""
        # MET-FUT with full futures pool should be blocked
        snap = make_snapshot(num_positions=5, num_futures=4)
        config = make_config(positions=PositionLimits(max_futures=4))
        ok, reason = check_position_limits("MET-FUT", snap, config)
        assert not ok
        assert "futures" in reason.lower()

        # MET-FUT with full crypto pool should NOT be blocked
        snap2 = make_snapshot(num_positions=5, num_crypto=4, num_futures=0)
        config2 = make_config(positions=PositionLimits(max_crypto=4, max_futures=4))
        ok2, _ = check_position_limits("MET-FUT", snap2, config2)
        assert ok2, "MET-FUT should not be blocked by full crypto pool"


# =============================================================================
# Risk:Reward edge cases
# =============================================================================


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


# =============================================================================
# Cross-portfolio property: all 5 reject max positions (US stock)
# =============================================================================


class TestAllPortfoliosMaxPositions:
    """Verify all 5 portfolio filters respect max_total position limit."""

    def test_max_rejects_at_limit(self):
        signal = make_signal(symbol="AAPL")
        snap = make_snapshot(num_positions=10)
        config = make_config(positions=PositionLimits(max_total=10))
        result = can_enter_max(signal, snap, config)
        assert not result.can_enter

    def test_max_allows_european_bonus(self):
        """European symbol gets +1 bonus slot."""
        signal = make_signal(symbol="SAP.DE", risk_reward=2.0)
        snap = make_snapshot(num_positions=10, open_symbols=[])
        config = make_config(positions=PositionLimits(max_total=10))
        result = can_enter_max(signal, snap, config)
        assert result.can_enter  # 10 < 11 (bonus)
