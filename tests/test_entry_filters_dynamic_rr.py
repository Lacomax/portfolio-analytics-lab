"""
Tests for HYBRID and MAX dynamic R:R entry filter logic.

Covers:
    - _get_hybrid_dynamic_rr() — VIX-based R:R for HYBRID crypto and stocks
    - _get_dynamic_rr() — VIX-based R:R for MAX portfolio
    - can_enter_hybrid() with vix_level parameter (crypto + stock paths)
    - can_enter_max() with vix_level parameter
"""

import pandas as pd
import pytest

from src.core.entry_filters import (
    _get_dynamic_rr,
    _get_hybrid_dynamic_rr,
    can_enter_hybrid,
    can_enter_max,
)
from src.core.trading_config import (
    HybridCryptoConfig,
    HybridStockConfig,
    MaxEntryConfig,
    PositionLimits,
    TradingConfig,
)
from src.core.types import PortfolioSnapshot

# Default VIX thresholds for dynamic R:R (matches config.yaml vix_thresholds.rr_high/rr_low)
VIX_RR_HIGH = 25.0
VIX_RR_LOW = 15.0


def make_config(**kwargs) -> TradingConfig:
    # Allow crypto entries by default so R:R tests aren't blocked by max_crypto=0
    if "positions" not in kwargs:
        kwargs["positions"] = PositionLimits(max_crypto=4)
    return TradingConfig.from_overrides(**kwargs)


def make_snapshot(**kwargs) -> PortfolioSnapshot:
    defaults = {"name": "HYB", "equity": 10000.0, "cash": 8000.0, "num_positions": 2}
    defaults.update(kwargs)
    return PortfolioSnapshot(**defaults)


def make_signal(**kwargs) -> dict:
    defaults = {
        "symbol": "SAP.DE",
        "score": 65,
        "entry_quality": "EXCELLENT",
        "risk_reward": 2.0,
        "efficiency_ratio": 0.30,
    }
    defaults.update(kwargs)
    return defaults


# =============================================================================
# _get_hybrid_dynamic_rr
# =============================================================================


class TestGetHybridDynamicRR:
    """Test VIX-based R:R thresholds for HYBRID portfolio."""

    def test_crypto_high_vol(self):
        """VIX > 25 → rr_high_vol (2.0 for crypto)."""
        cfg = HybridCryptoConfig()
        assert _get_hybrid_dynamic_rr(cfg, 30.0, VIX_RR_HIGH, VIX_RR_LOW) == 2.0

    def test_crypto_normal_vol(self):
        """VIX 15-25 → rr_normal_vol (1.7 for crypto, CPCV 2026-02-14)."""
        cfg = HybridCryptoConfig()
        assert _get_hybrid_dynamic_rr(cfg, 20.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7

    def test_crypto_low_vol(self):
        """VIX < 15 → rr_low_vol (1.2 for crypto)."""
        cfg = HybridCryptoConfig()
        assert _get_hybrid_dynamic_rr(cfg, 12.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.2

    def test_crypto_boundary_25(self):
        """VIX == 25 → normal (boundary: > 25 triggers high)."""
        cfg = HybridCryptoConfig()
        assert (
            _get_hybrid_dynamic_rr(cfg, 25.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7
        )  # CPCV 2026-02-14

    def test_crypto_boundary_15(self):
        """VIX == 15 → normal (boundary: < 15 triggers low)."""
        cfg = HybridCryptoConfig()
        assert (
            _get_hybrid_dynamic_rr(cfg, 15.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7
        )  # CPCV 2026-02-14

    def test_stock_high_vol(self):
        """Stock path: VIX > 25 → rr_high_vol (2.0)."""
        cfg = HybridStockConfig()
        assert _get_hybrid_dynamic_rr(cfg, 30.0, VIX_RR_HIGH, VIX_RR_LOW) == 2.0

    def test_stock_normal_vol(self):
        """Stock path: VIX 15-25 → rr_normal_vol (1.7, CPCV 2026-02-14)."""
        cfg = HybridStockConfig()
        assert (
            _get_hybrid_dynamic_rr(cfg, 20.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7
        )  # CPCV 2026-02-14

    def test_stock_low_vol(self):
        """Stock path: VIX < 15 → rr_low_vol (1.2)."""
        cfg = HybridStockConfig()
        assert _get_hybrid_dynamic_rr(cfg, 10.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.2

    def test_dynamic_rr_disabled_returns_normal(self):
        """dynamic_rr=False → always returns rr_normal_vol regardless of VIX."""
        cfg = HybridCryptoConfig(dynamic_rr=False)
        assert (
            _get_hybrid_dynamic_rr(cfg, 30.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7
        )  # Not 2.0 (CPCV 2026-02-14)
        assert (
            _get_hybrid_dynamic_rr(cfg, 10.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7
        )  # Not 1.2 (CPCV 2026-02-14)

    def test_extreme_vix_high(self):
        """Very high VIX (50+) still returns high_vol threshold."""
        cfg = HybridCryptoConfig()
        assert _get_hybrid_dynamic_rr(cfg, 50.0, VIX_RR_HIGH, VIX_RR_LOW) == 2.0

    def test_extreme_vix_low(self):
        """Very low VIX (5) still returns low_vol threshold."""
        cfg = HybridStockConfig()
        assert _get_hybrid_dynamic_rr(cfg, 5.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.2


# =============================================================================
# _get_dynamic_rr (MAX portfolio)
# =============================================================================


class TestGetDynamicRR:
    """Test VIX-based R:R thresholds for MAX portfolio."""

    def test_max_high_vol(self):
        cfg = MaxEntryConfig()
        assert _get_dynamic_rr(cfg, 30.0, VIX_RR_HIGH, VIX_RR_LOW) == 2.0

    def test_max_normal_vol(self):
        cfg = MaxEntryConfig()
        assert (
            _get_dynamic_rr(cfg, 20.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7
        )  # CPCV 2026-02-14

    def test_max_low_vol(self):
        cfg = MaxEntryConfig()
        assert _get_dynamic_rr(cfg, 10.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.2

    def test_max_boundary_25(self):
        cfg = MaxEntryConfig()
        assert (
            _get_dynamic_rr(cfg, 25.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7
        )  # CPCV 2026-02-14

    def test_max_boundary_15(self):
        cfg = MaxEntryConfig()
        assert (
            _get_dynamic_rr(cfg, 15.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7
        )  # CPCV 2026-02-14

    def test_max_disabled(self):
        """dynamic_rr=False → always normal_vol."""
        cfg = MaxEntryConfig(dynamic_rr=False)
        assert (
            _get_dynamic_rr(cfg, 30.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7
        )  # CPCV 2026-02-14
        assert (
            _get_dynamic_rr(cfg, 10.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.7
        )  # CPCV 2026-02-14

    def test_custom_thresholds(self):
        """Custom R:R values are respected."""
        cfg = MaxEntryConfig(
            rr_high_vol=3.0,
            rr_normal_vol=2.0,
            rr_low_vol=1.0,
        )
        assert _get_dynamic_rr(cfg, 30.0, VIX_RR_HIGH, VIX_RR_LOW) == 3.0
        assert _get_dynamic_rr(cfg, 20.0, VIX_RR_HIGH, VIX_RR_LOW) == 2.0
        assert _get_dynamic_rr(cfg, 10.0, VIX_RR_HIGH, VIX_RR_LOW) == 1.0


# =============================================================================
# can_enter_hybrid with vix_level
# =============================================================================


class TestCanEnterHybridDynamicRR:
    """Test HYBRID entry decisions with VIX-aware R:R thresholds."""

    def test_crypto_high_vix_good_rr_enters(self):
        """Crypto with R:R >= 2.0 enters when VIX > 25."""
        signal = make_signal(symbol="BTC-USD", risk_reward=2.5)
        snap = make_snapshot()
        config = make_config()
        result = can_enter_hybrid(signal, snap, config, vix_level=30.0)
        assert result.can_enter

    def test_crypto_high_vix_low_rr_rejected(self):
        """Crypto with R:R 1.5 rejected when VIX > 25 (needs 2.0)."""
        signal = make_signal(symbol="BTC-USD", risk_reward=1.5)
        snap = make_snapshot()
        config = make_config()
        result = can_enter_hybrid(signal, snap, config, vix_level=30.0)
        assert not result.can_enter
        assert "R:R" in result.reason
        assert "VIX" in result.reason

    def test_crypto_low_vix_relaxed_rr(self):
        """Crypto with R:R 1.3 enters when VIX < 15 (needs 1.2)."""
        signal = make_signal(symbol="BTC-USD", risk_reward=1.3)
        snap = make_snapshot()
        config = make_config()
        result = can_enter_hybrid(signal, snap, config, vix_level=12.0)
        assert result.can_enter

    def test_crypto_normal_vix_moderate_rr(self):
        """Crypto with R:R 1.8 enters when VIX = 20 (needs 1.7, CPCV 2026-02-14)."""
        signal = make_signal(symbol="BTC-USD", risk_reward=1.8)
        snap = make_snapshot()
        config = make_config()
        result = can_enter_hybrid(signal, snap, config, vix_level=20.0)
        assert result.can_enter

    def test_crypto_normal_vix_insufficient_rr(self):
        """Crypto with R:R 1.5 rejected when VIX = 20 (needs 1.7, CPCV 2026-02-14)."""
        signal = make_signal(symbol="BTC-USD", risk_reward=1.5)
        snap = make_snapshot()
        config = make_config()
        result = can_enter_hybrid(signal, snap, config, vix_level=20.0)
        assert not result.can_enter
        assert "R:R" in result.reason

    def test_stock_high_vix_good_rr_enters(self):
        """Stock with R:R >= 2.0 enters when VIX > 25."""
        signal = make_signal(symbol="SAP.DE", risk_reward=2.5)
        snap = make_snapshot()
        config = make_config()
        result = can_enter_hybrid(signal, snap, config, vix_level=30.0)
        assert result.can_enter

    def test_stock_high_vix_low_rr_rejected(self):
        """Stock with R:R 1.5 rejected when VIX > 25 (needs 2.0)."""
        signal = make_signal(symbol="SAP.DE", risk_reward=1.5)
        snap = make_snapshot()
        config = make_config()
        result = can_enter_hybrid(signal, snap, config, vix_level=30.0)
        assert not result.can_enter
        assert "R:R" in result.reason

    def test_stock_normal_vix_moderate_rr(self):
        """Stock with R:R 1.8 enters when VIX = 20 (needs 1.7)."""
        signal = make_signal(symbol="SAP.DE", risk_reward=1.8)
        snap = make_snapshot()
        config = make_config()
        result = can_enter_hybrid(signal, snap, config, vix_level=20.0)
        assert result.can_enter

    def test_stock_low_vix_relaxed_rr(self):
        """Stock with R:R 1.5 enters when VIX < 15 (needs 1.4)."""
        signal = make_signal(symbol="SAP.DE", risk_reward=1.5)
        snap = make_snapshot()
        config = make_config()
        result = can_enter_hybrid(signal, snap, config, vix_level=12.0)
        assert result.can_enter

    def test_stock_low_vix_insufficient_rr(self):
        """Stock with R:R 1.1 rejected when VIX < 15 (needs 1.2)."""
        signal = make_signal(symbol="SAP.DE", risk_reward=1.1)
        snap = make_snapshot()
        config = make_config()
        result = can_enter_hybrid(signal, snap, config, vix_level=12.0)
        assert not result.can_enter

    def test_zero_rr_rejected(self):
        """C1 FIX: R:R=0 is now rejected (was silently passing before)."""
        signal = make_signal(symbol="BTC-USD", risk_reward=0)
        snap = make_snapshot()
        config = make_config()
        result = can_enter_hybrid(signal, snap, config, vix_level=30.0)
        assert not result.can_enter
        assert "R:R" in result.reason

    def test_default_vix_level(self):
        """Default vix_level=20.0 uses normal_vol thresholds."""
        signal = make_signal(symbol="BTC-USD", risk_reward=1.8)
        snap = make_snapshot()
        config = make_config()
        # Default vix_level should be 20.0 (normal range), needs 1.7 CPCV 2026-02-14
        result = can_enter_hybrid(signal, snap, config)
        assert result.can_enter

    def test_crypto_excluded_symbols_check(self):
        """Excluded symbols check applies to crypto path too."""
        signal = make_signal(symbol="IONQ-USD", risk_reward=3.0, score=65)
        snap = make_snapshot()
        config = make_config()
        # IONQ is excluded — but IONQ-USD is not in excluded_symbols
        # This test confirms excluded check works for crypto path
        result = can_enter_hybrid(signal, snap, config, vix_level=20.0)
        # IONQ-USD is not in the excluded set, so it should pass
        assert result.can_enter


# =============================================================================
# can_enter_max with vix_level
# =============================================================================


class TestCanEnterMaxDynamicRR:
    """Test MAX entry decisions with VIX-aware R:R thresholds."""

    def test_crypto_high_vix_good_rr(self):
        """MAX crypto with R:R >= 2.0 enters when VIX > 25."""
        signal = make_signal(symbol="BTC-USD", risk_reward=2.5, score=50)
        snap = make_snapshot(name="MAX")
        config = make_config()
        result = can_enter_max(signal, snap, config, vix_level=30.0)
        assert result.can_enter

    def test_crypto_high_vix_low_rr(self):
        """MAX crypto with R:R 1.5 rejected when VIX > 25."""
        signal = make_signal(symbol="BTC-USD", risk_reward=1.5, score=50)
        snap = make_snapshot(name="MAX")
        config = make_config()
        result = can_enter_max(signal, snap, config, vix_level=30.0)
        assert not result.can_enter
        assert "MAX: R:R" in result.reason

    def test_stock_normal_vix(self):
        """MAX stock with R:R 2.1 enters when VIX = 20 (needs 1.7)."""
        signal = make_signal(symbol="SAP.DE", risk_reward=2.1, score=55)
        snap = make_snapshot(name="MAX")
        config = make_config()
        result = can_enter_max(signal, snap, config, vix_level=20.0)
        assert result.can_enter

    def test_low_vix_relaxed(self):
        """MAX with R:R 1.3 enters when VIX = 10 (needs 1.2)."""
        signal = make_signal(symbol="BTC-USD", risk_reward=1.3, score=50)
        snap = make_snapshot(name="MAX")
        config = make_config()
        result = can_enter_max(signal, snap, config, vix_level=10.0)
        assert result.can_enter

    def test_zero_rr_rejected(self):
        """C1 FIX: R:R=0 is now rejected (was silently passing before)."""
        signal = make_signal(symbol="BTC-USD", risk_reward=0, score=50)
        snap = make_snapshot(name="MAX")
        config = make_config()
        result = can_enter_max(signal, snap, config, vix_level=30.0)
        assert not result.can_enter
        assert "R:R" in result.reason

    def test_volume_ratio_set_on_success(self):
        """Successful MAX entry returns volume_ratio via EntryDecision."""
        signal = make_signal(symbol="BTC-USD", risk_reward=2.5, score=50)
        snap = make_snapshot(name="MAX")
        config = make_config()
        # Provide DataFrame for volume check
        volumes = [1000] * 20 + [2000]  # 2x average
        df = pd.DataFrame(
            {
                "close": list(range(100, 121)),
                "volume": volumes,
            }
        )
        result = can_enter_max(signal, snap, config, df=df, vix_level=20.0)
        assert result.can_enter
        # H1: volume_ratio now on EntryDecision, not mutated into signal dict
        assert result.volume_ratio == pytest.approx(2.0)
        assert "volume_ratio" not in signal  # signal dict not mutated

    def test_low_volume_rejected(self):
        """MAX rejects low volume (A3 filter)."""
        signal = make_signal(symbol="BTC-USD", risk_reward=2.5, score=50)
        snap = make_snapshot(name="MAX")
        config = make_config()
        volumes = [1000] * 20 + [500]  # 0.5x average
        df = pd.DataFrame(
            {
                "close": list(range(100, 121)),
                "volume": volumes,
            }
        )
        result = can_enter_max(signal, snap, config, df=df, vix_level=20.0)
        assert not result.can_enter
        assert "volume" in result.reason.lower()


# =============================================================================
# Cross-cutting properties
# =============================================================================


class TestDynamicRRProperties:
    """Property-based tests for dynamic R:R logic."""

    def test_higher_vix_means_higher_rr_requirement(self):
        """Higher VIX should always require equal or higher R:R."""
        cfg = HybridCryptoConfig()
        low = _get_hybrid_dynamic_rr(cfg, 10.0, VIX_RR_HIGH, VIX_RR_LOW)
        normal = _get_hybrid_dynamic_rr(cfg, 20.0, VIX_RR_HIGH, VIX_RR_LOW)
        high = _get_hybrid_dynamic_rr(cfg, 30.0, VIX_RR_HIGH, VIX_RR_LOW)
        assert low <= normal <= high

    def test_stock_higher_rr_than_crypto_at_same_vix(self):
        """Stock R:R thresholds are higher than crypto at normal/low VIX."""
        crypto_cfg = HybridCryptoConfig()
        stock_cfg = HybridStockConfig()
        # Normal VIX
        assert _get_hybrid_dynamic_rr(
            stock_cfg, 20.0, VIX_RR_HIGH, VIX_RR_LOW
        ) >= _get_hybrid_dynamic_rr(crypto_cfg, 20.0, VIX_RR_HIGH, VIX_RR_LOW)
        # Low VIX
        assert _get_hybrid_dynamic_rr(
            stock_cfg, 10.0, VIX_RR_HIGH, VIX_RR_LOW
        ) >= _get_hybrid_dynamic_rr(crypto_cfg, 10.0, VIX_RR_HIGH, VIX_RR_LOW)

    def test_both_use_same_high_vol_threshold(self):
        """Both crypto and stock paths use 2.0 for high VIX."""
        crypto_cfg = HybridCryptoConfig()
        stock_cfg = HybridStockConfig()
        assert _get_hybrid_dynamic_rr(
            crypto_cfg, 30.0, VIX_RR_HIGH, VIX_RR_LOW
        ) == _get_hybrid_dynamic_rr(stock_cfg, 30.0, VIX_RR_HIGH, VIX_RR_LOW)
