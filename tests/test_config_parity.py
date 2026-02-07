#!/usr/bin/env python3
"""
Config Parity Tests
====================
Verifies that src/config.py dataclasses and src/core/trading_config.py frozen
dataclasses stay in sync.  When a field is added to one but not the other the
bot crashes at runtime with AttributeError.  These tests catch that drift at
CI time.

Coverage:
- PositionConfig  <-> PositionLimits
- ExitConfig      <-> ExitConfig (trading_config)
- SmartConfig     <-> SmartConfig (trading_config)
- CarverConfig    <-> CarverConfig (trading_config)
- CooldownConfig  <-> CooldownConfig (trading_config)
- CryptoConfig    <-> CryptoConfig (trading_config)
- VixThresholdsConfig <-> VixThresholdsConfig (trading_config)
- RiskConfig      <-> RiskConfig (trading_config)
- SectorLimitsConfig <-> SectorLimitsConfig (trading_config)
- MaxConfig       <-> MaxConfig (trading_config) field-level mapping
- TradingConfig.from_config_yaml() produces values matching Config access
"""

from __future__ import annotations

import dataclasses

import pytest

# ── src/config.py (runtime Config class, mutable dataclasses) ──
import src.config as cfg_module

# ── src/core/trading_config.py (frozen dataclasses for backtest/core) ──
import src.core.trading_config as tc_module

# =============================================================================
# Helpers
# =============================================================================


def _field_names(cls) -> set[str]:
    """Return the set of field names for a dataclass."""
    return {f.name for f in dataclasses.fields(cls)}


# =============================================================================
# 1.  PositionConfig (src/config) <-> PositionLimits (src/core/trading_config)
# =============================================================================


class TestPositionParity:
    """Every position limit field must exist in both config systems."""

    CFG_FIELDS = _field_names(cfg_module.PositionConfig)
    TC_FIELDS = _field_names(tc_module.PositionLimits)

    def test_cfg_fields_present_in_trading_config(self):
        """All PositionConfig fields should have a matching PositionLimits field."""
        for f in self.CFG_FIELDS:
            assert f in self.TC_FIELDS, (
                f"PositionConfig.{f} has no matching field in "
                f"PositionLimits. Add it to src/core/trading_config.py."
            )

    def test_tc_fields_present_in_cfg(self):
        """All PositionLimits fields should have a matching PositionConfig field."""
        for f in self.TC_FIELDS:
            assert f in self.CFG_FIELDS, (
                f"PositionLimits.{f} has no matching field in "
                f"PositionConfig. Add it to src/config.py."
            )


# =============================================================================
# 2.  ExitConfig parity
# =============================================================================


class TestExitConfigParity:
    """ExitConfig in trading_config maps trailing_stop + breakeven fields."""

    TC_EXIT_FIELDS = _field_names(tc_module.ExitConfig)

    # Fields that are composed from ExitConfig + TrailingStopConfig in src/config.py
    # ExitConfig(cfg) has breakeven_pct, trailing_stop (sub-dataclass), breakeven_buffer, etc.
    # ExitConfig(tc) flattens those into atr_trail_stock/crypto/leveraged + breakeven_* + tiered_*

    EXPECTED_TC_FIELDS = {
        "atr_trail_stock",
        "atr_trail_crypto",
        "atr_trail_leveraged",
        "breakeven_pct",
        "breakeven_buffer_multiplier",
        "breakeven_ceiling_pct",
        "tiered_enabled",
        "tier1_profit_pct",
        "tier1_multiplier",
        "tier2_profit_pct",
        "tier2_multiplier",
    }

    def test_all_expected_fields_exist(self):
        """Verify all expected flattened exit fields exist in trading_config ExitConfig."""
        for f in self.EXPECTED_TC_FIELDS:
            assert f in self.TC_EXIT_FIELDS, (
                f"ExitConfig (trading_config) missing field '{f}'. "
                f"Add it to src/core/trading_config.py ExitConfig."
            )

    def test_no_unexpected_fields(self):
        """No extra fields should sneak in without a mapping."""
        for f in self.TC_EXIT_FIELDS:
            assert f in self.EXPECTED_TC_FIELDS, (
                f"ExitConfig (trading_config) has unexpected field '{f}'. "
                f"Update this test and ensure _from_raw_dict maps it."
            )


# =============================================================================
# 3.  SmartConfig parity
# =============================================================================


class TestSmartConfigParity:
    """SmartConfig fields must match between both config systems."""

    CFG_FIELDS = _field_names(cfg_module.SmartConfig)
    TC_FIELDS = _field_names(tc_module.SmartConfig)

    def test_cfg_fields_in_tc(self):
        for f in self.CFG_FIELDS:
            assert f in self.TC_FIELDS, (
                f"SmartConfig (src/config).{f} missing from "
                f"SmartConfig (trading_config). Add it."
            )

    def test_tc_fields_in_cfg(self):
        for f in self.TC_FIELDS:
            assert f in self.CFG_FIELDS, (
                f"SmartConfig (trading_config).{f} missing from "
                f"SmartConfig (src/config). Add it."
            )


# =============================================================================
# 4.  CarverConfig parity
# =============================================================================


class TestCarverConfigParity:
    """CarverConfig fields must match between both config systems.

    Note: src/config.py uses _multiplier suffix while trading_config uses _mult.
    The field *names* differ but there must be a 1:1 mapping.
    """

    CFG_FIELDS = _field_names(cfg_module.CarverConfig)
    TC_FIELDS = _field_names(tc_module.CarverConfig)

    # Mapping from src/config field name -> trading_config field name
    # Where names differ we document the equivalence here.
    KNOWN_RENAMES = {
        "bull_early_multiplier": "bull_early_mult",
        "bull_established_multiplier": "bull_established_mult",
        "bull_late_multiplier": "bull_late_mult",
        "bear_early_multiplier": "bear_early_mult",
        "bear_established_multiplier": "bear_established_mult",
        "bear_late_multiplier": "bear_late_mult",
        "sideways_multiplier": "sideways_mult",
    }

    def test_cfg_fields_mapped_to_tc(self):
        """Every CarverConfig (src/config) field must map to a trading_config field."""
        for f in self.CFG_FIELDS:
            tc_name = self.KNOWN_RENAMES.get(f, f)
            assert tc_name in self.TC_FIELDS, (
                f"CarverConfig (src/config).{f} (mapped to '{tc_name}') "
                f"is missing from CarverConfig (trading_config)."
            )

    def test_tc_fields_mapped_to_cfg(self):
        """Every CarverConfig (trading_config) field must map back to src/config."""
        reverse_map = {v: k for k, v in self.KNOWN_RENAMES.items()}
        for f in self.TC_FIELDS:
            cfg_name = reverse_map.get(f, f)
            assert cfg_name in self.CFG_FIELDS, (
                f"CarverConfig (trading_config).{f} (mapped to '{cfg_name}') "
                f"is missing from CarverConfig (src/config)."
            )


# =============================================================================
# 5.  CooldownConfig parity
# =============================================================================


class TestCooldownConfigParity:
    """CooldownConfig fields must match between both config systems.

    Note: src/config uses breakeven_range (list), trading_config splits into
    breakeven_range_low and breakeven_range_high.
    """

    CFG_FIELDS = _field_names(cfg_module.CooldownConfig)
    TC_FIELDS = _field_names(tc_module.CooldownConfig)

    # breakeven_range in cfg -> breakeven_range_low + breakeven_range_high in tc
    SHARED_FIELDS = {
        "enabled",
        "consecutive_losses_threshold",
        "min_loss_dollars",
        "cooldown_duration_minutes",
        "exclude_breakeven",
    }

    def test_shared_fields_present_in_both(self):
        for f in self.SHARED_FIELDS:
            assert f in self.CFG_FIELDS, f"CooldownConfig (src/config) missing '{f}'"
            assert f in self.TC_FIELDS, f"CooldownConfig (trading_config) missing '{f}'"

    def test_breakeven_range_mapping(self):
        """cfg.breakeven_range -> tc.breakeven_range_low + tc.breakeven_range_high."""
        assert "breakeven_range" in self.CFG_FIELDS
        assert "breakeven_range_low" in self.TC_FIELDS
        assert "breakeven_range_high" in self.TC_FIELDS


# =============================================================================
# 6.  CryptoConfig parity
# =============================================================================


class TestCryptoConfigParity:
    """CryptoConfig mapping: src/config nests filters; trading_config is flat."""

    TC_FIELDS = _field_names(tc_module.CryptoConfig)

    # The trading_config CryptoConfig flattens correlation_threshold,
    # max_hold_hours (from CryptoConfig top-level) and filter fields
    # (from CryptoFiltersConfig).
    EXPECTED_TC_FIELDS = {
        "max_hold_hours",
        "correlation_threshold",
        "min_score",
        "min_rr_ratio",
        "momentum_bars",
        "volume_multiplier",
        "use_regime_filter",
        "min_efficiency_ratio",
    }

    def test_all_expected_fields(self):
        for f in self.EXPECTED_TC_FIELDS:
            assert (
                f in self.TC_FIELDS
            ), f"CryptoConfig (trading_config) missing expected field '{f}'."

    def test_no_unexpected_fields(self):
        for f in self.TC_FIELDS:
            assert f in self.EXPECTED_TC_FIELDS, (
                f"CryptoConfig (trading_config) has unexpected field '{f}'. "
                f"Update this test if intentional."
            )


# =============================================================================
# 7.  VixThresholdsConfig parity
# =============================================================================


class TestVixThresholdsParity:
    """VixThresholdsConfig must match between both config systems.

    Note: trading_config has additional fields for position size multipliers
    (elevated_position_mult, high_position_mult) that are used in
    TradingConfig.get_vix_position_multiplier(). src/config.py does not
    have these because the daemon reads them directly from config.yaml.
    """

    CFG_FIELDS = _field_names(cfg_module.VixThresholdsConfig)
    TC_FIELDS = _field_names(tc_module.VixThresholdsConfig)

    # Fields that are only in trading_config (by design)
    TC_ONLY_FIELDS = {"elevated_position_mult", "high_position_mult"}

    def test_cfg_in_tc(self):
        for f in self.CFG_FIELDS:
            assert (
                f in self.TC_FIELDS
            ), f"VixThresholdsConfig (src/config).{f} missing from trading_config."

    def test_tc_shared_fields_in_cfg(self):
        """All trading_config VIX fields (except known TC-only) must exist in src/config."""
        for f in self.TC_FIELDS:
            if f in self.TC_ONLY_FIELDS:
                continue
            assert (
                f in self.CFG_FIELDS
            ), f"VixThresholdsConfig (trading_config).{f} missing from src/config."

    def test_tc_only_fields_documented(self):
        """TC-only fields should actually exist in trading_config."""
        for f in self.TC_ONLY_FIELDS:
            assert (
                f in self.TC_FIELDS
            ), f"TC_ONLY_FIELDS lists '{f}' but it doesn't exist in trading_config."


# =============================================================================
# 8.  RiskConfig parity
# =============================================================================


class TestRiskConfigParity:
    """RiskConfig fields present in trading_config.

    Note: src/config.RiskConfig has cooling_* fields that are handled by
    CooldownConfig in trading_config, so we only check the overlapping fields.
    """

    TC_FIELDS = _field_names(tc_module.RiskConfig)

    EXPECTED_TC_FIELDS = {
        "min_risk_reward",
        "min_efficiency_ratio",
        "correlation_threshold_stock",
        "daily_loss_limit_pct",
        "emergency_drawdown_pct",
    }

    def test_all_expected_fields(self):
        for f in self.EXPECTED_TC_FIELDS:
            assert (
                f in self.TC_FIELDS
            ), f"RiskConfig (trading_config) missing expected field '{f}'."


# =============================================================================
# 9.  SectorLimitsConfig parity
# =============================================================================


class TestSectorLimitsParity:
    """SectorLimitsConfig must match between both config systems."""

    CFG_FIELDS = _field_names(cfg_module.SectorLimitsConfig)
    TC_FIELDS = _field_names(tc_module.SectorLimitsConfig)

    def test_cfg_in_tc(self):
        for f in self.CFG_FIELDS:
            assert (
                f in self.TC_FIELDS
            ), f"SectorLimitsConfig (src/config).{f} missing from trading_config."

    def test_tc_in_cfg(self):
        for f in self.TC_FIELDS:
            assert (
                f in self.CFG_FIELDS
            ), f"SectorLimitsConfig (trading_config).{f} missing from src/config."


# =============================================================================
# 10.  MaxConfig field-level coverage
# =============================================================================


class TestMaxConfigParity:
    """MaxConfig in trading_config must cover all src/config MAX sub-dataclasses."""

    TC_FIELDS = _field_names(tc_module.MaxConfig)

    def test_enabled_field(self):
        assert "enabled" in self.TC_FIELDS

    def test_entry_fields(self):
        assert "entry_crypto" in self.TC_FIELDS
        assert "entry_stock" in self.TC_FIELDS

    def test_trailing_fields(self):
        assert "trailing_crypto" in self.TC_FIELDS
        assert "trailing_stock" in self.TC_FIELDS
        assert "trailing_leveraged" in self.TC_FIELDS

    def test_breakeven_fields(self):
        assert "breakeven_crypto_pct" in self.TC_FIELDS
        assert "breakeven_stock_pct" in self.TC_FIELDS

    def test_partial_exit_fields(self):
        assert "partial_exit_crypto_pct" in self.TC_FIELDS
        assert "partial_exit_stock_pct" in self.TC_FIELDS
        assert "partial_exit_fraction" in self.TC_FIELDS

    def test_time_exit_fields(self):
        assert "crypto_max_hold_hours" in self.TC_FIELDS
        assert "stock_max_hold_hours" in self.TC_FIELDS

    def test_sizing_field(self):
        assert "use_carver_sizing" in self.TC_FIELDS


# =============================================================================
# 11.  MaxEntryConfig parity
# =============================================================================


class TestMaxEntryConfigParity:
    """MaxEntryConfig in trading_config must match MaxEntryAssetConfig in src/config."""

    CFG_FIELDS = _field_names(cfg_module.MaxEntryAssetConfig)
    TC_FIELDS = _field_names(tc_module.MaxEntryConfig)

    def test_cfg_in_tc(self):
        for f in self.CFG_FIELDS:
            assert (
                f in self.TC_FIELDS
            ), f"MaxEntryAssetConfig.{f} missing from MaxEntryConfig (trading_config)."

    def test_tc_in_cfg(self):
        for f in self.TC_FIELDS:
            assert (
                f in self.CFG_FIELDS
            ), f"MaxEntryConfig.{f} missing from MaxEntryAssetConfig (src/config)."


# =============================================================================
# 12.  TradingConfig.from_config_yaml() produces sane values
# =============================================================================


class TestFromConfigYamlValues:
    """TradingConfig.from_config_yaml() should produce values matching config.yaml."""

    @pytest.fixture(scope="class")
    def trading_config(self):
        return tc_module.TradingConfig.from_config_yaml()

    @pytest.fixture(scope="class")
    def app_config(self):
        return cfg_module.get_config()

    # -- Position limits --

    def test_max_total(self, trading_config, app_config):
        assert trading_config.positions.max_total == app_config.positions.max_total

    def test_max_stocks(self, trading_config, app_config):
        assert trading_config.positions.max_stocks == app_config.positions.max_stocks

    def test_max_us_stocks(self, trading_config, app_config):
        assert (
            trading_config.positions.max_us_stocks == app_config.positions.max_us_stocks
        )

    def test_max_international(self, trading_config, app_config):
        assert (
            trading_config.positions.max_international
            == app_config.positions.max_international
        )

    def test_max_crypto(self, trading_config, app_config):
        assert trading_config.positions.max_crypto == app_config.positions.max_crypto

    def test_max_position_pct(self, trading_config, app_config):
        """TradingConfig stores as percentage (20.0), Config stores as decimal (0.20)."""
        assert trading_config.positions.max_position_pct == pytest.approx(
            app_config.positions.max_position_pct * 100
        )

    def test_min_position_value(self, trading_config, app_config):
        assert (
            trading_config.positions.min_position_value
            == app_config.positions.min_position_value
        )

    # -- Exit config --

    def test_atr_trail_stock(self, trading_config, app_config):
        assert (
            trading_config.exit.atr_trail_stock == app_config.exit.trailing_stop.stock
        )

    def test_atr_trail_crypto(self, trading_config, app_config):
        assert (
            trading_config.exit.atr_trail_crypto == app_config.exit.trailing_stop.crypto
        )

    def test_atr_trail_leveraged(self, trading_config, app_config):
        assert (
            trading_config.exit.atr_trail_leveraged
            == app_config.exit.trailing_stop.leveraged
        )

    def test_breakeven_pct(self, trading_config, app_config):
        assert trading_config.exit.breakeven_pct == app_config.exit.breakeven_pct

    # -- Smart config --

    def test_smart_partial_exit_pct(self, trading_config, app_config):
        assert (
            trading_config.smart.partial_exit_pct == app_config.smart.partial_exit_pct
        )

    def test_smart_volume_multiplier(self, trading_config, app_config):
        assert (
            trading_config.smart.volume_multiplier == app_config.smart.volume_multiplier
        )

    def test_smart_max_hold_hours(self, trading_config, app_config):
        assert trading_config.smart.max_hold_hours == app_config.smart.max_hold_hours

    # -- Carver config --

    def test_carver_atr_risk_pct(self, trading_config, app_config):
        assert trading_config.carver.atr_risk_pct == app_config.carver.atr_risk_pct

    def test_carver_kelly_min_trades(self, trading_config, app_config):
        assert (
            trading_config.carver.kelly_min_trades == app_config.carver.kelly_min_trades
        )

    # -- Crypto config --

    def test_crypto_max_hold_hours(self, trading_config, app_config):
        assert trading_config.crypto.max_hold_hours == app_config.crypto.max_hold_hours

    def test_crypto_correlation_threshold(self, trading_config, app_config):
        assert (
            trading_config.crypto.correlation_threshold
            == app_config.crypto.correlation_threshold
        )

    # -- Entry thresholds (via score_thresholds property) --

    def test_entry_conservative_quality(self, trading_config, app_config):
        assert (
            trading_config.entry_conservative.min_quality
            == app_config.score_thresholds.conservative_quality
        )

    def test_entry_conservative_score(self, trading_config, app_config):
        assert (
            trading_config.entry_conservative.min_score
            == app_config.score_thresholds.conservative_score
        )

    def test_entry_hybrid_quality(self, trading_config, app_config):
        assert (
            trading_config.entry_hybrid.min_quality
            == app_config.score_thresholds.hybrid_quality
        )

    def test_entry_hybrid_score(self, trading_config, app_config):
        assert (
            trading_config.entry_hybrid.min_score
            == app_config.score_thresholds.hybrid_score
        )

    # -- Cooldown --

    def test_cooldown_enabled(self, trading_config, app_config):
        assert trading_config.cooldown.enabled == app_config.cooldown.enabled

    def test_cooldown_threshold(self, trading_config, app_config):
        assert (
            trading_config.cooldown.consecutive_losses_threshold
            == app_config.cooldown.consecutive_losses_threshold
        )

    # -- VIX --

    def test_vix_panic(self, trading_config, app_config):
        assert trading_config.vix.panic == app_config.vix_thresholds.panic

    def test_vix_elevated(self, trading_config, app_config):
        assert trading_config.vix.elevated == app_config.vix_thresholds.elevated


# =============================================================================
# 13.  TradingConfig.from_config() vs from_config_yaml() consistency
# =============================================================================


class TestFromConfigBridgeConsistency:
    """TradingConfig.from_config(cfg) should produce identical results to from_config_yaml()."""

    def test_bridge_matches_yaml(self):
        cfg = cfg_module.get_config()
        from_yaml = tc_module.TradingConfig.from_config_yaml()
        from_bridge = tc_module.TradingConfig.from_config(cfg)

        # Compare all top-level sub-configs
        assert from_yaml.positions == from_bridge.positions
        assert from_yaml.exit == from_bridge.exit
        assert from_yaml.smart == from_bridge.smart
        assert from_yaml.carver == from_bridge.carver
        assert from_yaml.crypto == from_bridge.crypto
        assert from_yaml.cooldown == from_bridge.cooldown
        assert from_yaml.vix == from_bridge.vix
        assert from_yaml.risk == from_bridge.risk
        assert from_yaml.sector_limits == from_bridge.sector_limits
        assert from_yaml.leveraged_etfs == from_bridge.leveraged_etfs
        assert from_yaml.excluded_symbols == from_bridge.excluded_symbols
        assert from_yaml.cooldown_minutes == from_bridge.cooldown_minutes
        assert from_yaml.initial_capital == from_bridge.initial_capital


# =============================================================================
# 14.  TradingConfig frozen immutability
# =============================================================================


class TestTradingConfigImmutability:
    """TradingConfig and sub-configs must be frozen (immutable)."""

    def test_trading_config_frozen(self):
        cfg = tc_module.TradingConfig.from_overrides()
        with pytest.raises(dataclasses.FrozenInstanceError):
            cfg.initial_capital = 99999

    def test_position_limits_frozen(self):
        pl = tc_module.PositionLimits()
        with pytest.raises(dataclasses.FrozenInstanceError):
            pl.max_total = 99

    def test_exit_config_frozen(self):
        ec = tc_module.ExitConfig()
        with pytest.raises(dataclasses.FrozenInstanceError):
            ec.atr_trail_stock = 99.0

    def test_smart_config_frozen(self):
        sc = tc_module.SmartConfig()
        with pytest.raises(dataclasses.FrozenInstanceError):
            sc.partial_exit_pct = 99.0

    def test_carver_config_frozen(self):
        cc = tc_module.CarverConfig()
        with pytest.raises(dataclasses.FrozenInstanceError):
            cc.atr_risk_pct = 99.0
