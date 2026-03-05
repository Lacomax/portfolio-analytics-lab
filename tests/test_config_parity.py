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
import src.config.dataclasses as cfg_dataclasses

# ── src/core/trading_config.py (frozen dataclasses for backtest/core) ──
import src.core.trading_config as tc_module

# =============================================================================
# Helpers
# =============================================================================


def _field_names(cls) -> set[str]:
    """Return the set of field names for a dataclass."""
    return {f.name for f in dataclasses.fields(cls)}


# =============================================================================
# Excluded Fields
# =============================================================================
# Fields intentionally different between config systems.  Documented here so
# that adding a new field to only ONE side does not break CI -- but the field
# still needs to be added to this set with a reason.

# Fields only in trading_config.RiskConfig (backtest-oriented)
EXCLUDED_TC_RISK_FIELDS: set[str] = {
    "min_risk_reward",  # flattened from entry.min_risk_reward, not in src/config.RiskConfig
    "min_efficiency_ratio",  # flattened from entry.min_efficiency_ratio
    "correlation_threshold_stock",  # flattened from risk.correlation_threshold_stock
}

# Fields only in src/config.CryptoConfig that are nested sub-dataclasses
EXCLUDED_CFG_CRYPTO_FIELDS: set[str] = {
    "filters",  # CryptoFiltersConfig sub-dataclass, fields flattened into tc.CryptoConfig
}

# Fields only in src/config.RiskConfig (daemon-side, not needed in backtest)
EXCLUDED_CFG_RISK_FIELDS: set[str] = {
    "cooling_period_seconds",  # handled by CooldownConfig in trading_config
    "correlation_threshold_stock",  # in tc.RiskConfig under same name
    "daily_loss_limit_pct",  # in tc.RiskConfig under same name
    "emergency_drawdown_pct",  # in tc.RiskConfig under same name
}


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
        """Every runtime SmartConfig field -> frozen SmartConfig."""
        for f in self.CFG_FIELDS:
            assert f in self.TC_FIELDS, (
                f"SmartConfig (src/config).{f} missing from SmartConfig (trading_config). Add it."
            )

    def test_tc_fields_in_cfg(self):
        """Every frozen SmartConfig field -> runtime SmartConfig."""
        for f in self.TC_FIELDS:
            assert f in self.CFG_FIELDS, (
                f"SmartConfig (trading_config).{f} missing from SmartConfig (src/config). Add it."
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
        """Shared scalar fields exist in both config systems."""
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
        """Flattened crypto fields present in trading_config."""
        for f in self.EXPECTED_TC_FIELDS:
            assert f in self.TC_FIELDS, (
                f"CryptoConfig (trading_config) missing expected field '{f}'."
            )

    def test_no_unexpected_fields(self):
        """No untracked fields in frozen CryptoConfig."""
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
        """Runtime VIX fields -> frozen VIX config."""
        for f in self.CFG_FIELDS:
            assert f in self.TC_FIELDS, (
                f"VixThresholdsConfig (src/config).{f} missing from trading_config."
            )

    def test_tc_shared_fields_in_cfg(self):
        """All trading_config VIX fields (except known TC-only) must exist in src/config."""
        for f in self.TC_FIELDS:
            if f in self.TC_ONLY_FIELDS:
                continue
            assert f in self.CFG_FIELDS, (
                f"VixThresholdsConfig (trading_config).{f} missing from src/config."
            )

    def test_tc_only_fields_documented(self):
        """TC-only fields should actually exist in trading_config."""
        for f in self.TC_ONLY_FIELDS:
            assert f in self.TC_FIELDS, (
                f"TC_ONLY_FIELDS lists '{f}' but it doesn't exist in trading_config."
            )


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
        """Core risk fields present in frozen RiskConfig."""
        for f in self.EXPECTED_TC_FIELDS:
            assert f in self.TC_FIELDS, f"RiskConfig (trading_config) missing expected field '{f}'."


# =============================================================================
# 9.  SectorLimitsConfig parity
# =============================================================================


class TestSectorLimitsParity:
    """SectorLimitsConfig must match between both config systems."""

    CFG_FIELDS = _field_names(cfg_module.SectorLimitsConfig)
    TC_FIELDS = _field_names(tc_module.SectorLimitsConfig)

    def test_cfg_in_tc(self):
        """Runtime sector limits -> frozen sector limits."""
        for f in self.CFG_FIELDS:
            assert f in self.TC_FIELDS, (
                f"SectorLimitsConfig (src/config).{f} missing from trading_config."
            )

    def test_tc_in_cfg(self):
        """Frozen sector limits -> runtime sector limits."""
        for f in self.TC_FIELDS:
            assert f in self.CFG_FIELDS, (
                f"SectorLimitsConfig (trading_config).{f} missing from src/config."
            )


# =============================================================================
# 10.  MaxConfig field-level coverage
# =============================================================================


class TestMaxConfigParity:
    """MaxConfig in trading_config must cover all src/config MAX sub-dataclasses."""

    TC_FIELDS = _field_names(tc_module.MaxConfig)

    def test_enabled_field(self):
        """MAX portfolio toggle exists."""
        assert "enabled" in self.TC_FIELDS

    def test_entry_fields(self):
        """MAX has separate crypto/stock entry configs."""
        assert "entry_crypto" in self.TC_FIELDS
        assert "entry_stock" in self.TC_FIELDS

    def test_trailing_fields(self):
        """MAX has per-asset trailing stop multipliers."""
        assert "trailing_crypto" in self.TC_FIELDS
        assert "trailing_stock" in self.TC_FIELDS
        assert "trailing_leveraged" in self.TC_FIELDS

    def test_breakeven_fields(self):
        """MAX has separate crypto/stock breakeven thresholds."""
        assert "breakeven_crypto_pct" in self.TC_FIELDS
        assert "breakeven_stock_pct" in self.TC_FIELDS

    def test_partial_exit_fields(self):
        """MAX has per-asset partial exit thresholds + fraction."""
        assert "partial_exit_crypto_pct" in self.TC_FIELDS
        assert "partial_exit_stock_pct" in self.TC_FIELDS
        assert "partial_exit_fraction" in self.TC_FIELDS

    def test_time_exit_fields(self):
        """MAX has per-asset hold hour limits."""
        assert "crypto_max_hold_hours" in self.TC_FIELDS
        assert "stock_max_hold_hours" in self.TC_FIELDS

    def test_sizing_field(self):
        """MAX can optionally use Carver-style ATR sizing."""
        assert "use_carver_sizing" in self.TC_FIELDS


# =============================================================================
# 11.  MaxEntryConfig parity
# =============================================================================


class TestMaxEntryConfigParity:
    """MaxEntryConfig in trading_config must match MaxEntryAssetConfig in src/config."""

    CFG_FIELDS = _field_names(cfg_module.MaxEntryAssetConfig)
    TC_FIELDS = _field_names(tc_module.MaxEntryConfig)

    def test_cfg_in_tc(self):
        """Runtime MAX entry fields -> frozen MaxEntryConfig."""
        for f in self.CFG_FIELDS:
            assert f in self.TC_FIELDS, (
                f"MaxEntryAssetConfig.{f} missing from MaxEntryConfig (trading_config)."
            )

    def test_tc_in_cfg(self):
        """Frozen MaxEntryConfig fields -> runtime MaxEntryAssetConfig."""
        for f in self.TC_FIELDS:
            assert f in self.CFG_FIELDS, (
                f"MaxEntryConfig.{f} missing from MaxEntryAssetConfig (src/config)."
            )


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
        assert trading_config.positions.max_us_stocks == app_config.positions.max_us_stocks

    def test_max_international(self, trading_config, app_config):
        assert trading_config.positions.max_international == app_config.positions.max_international

    def test_max_crypto(self, trading_config, app_config):
        assert trading_config.positions.max_crypto == app_config.positions.max_crypto

    def test_max_position_pct(self, trading_config, app_config):
        """TradingConfig stores as percentage (20.0), Config stores as decimal (0.20)."""
        assert trading_config.positions.max_position_pct == pytest.approx(
            app_config.positions.max_position_pct * 100
        )

    def test_min_position_value(self, trading_config, app_config):
        assert (
            trading_config.positions.min_position_value == app_config.positions.min_position_value
        )

    def test_min_profit_fee_ratio(self, trading_config, app_config):
        assert (
            trading_config.positions.min_profit_fee_ratio
            == app_config.positions.min_profit_fee_ratio
        )

    # -- Exit config --

    def test_atr_trail_stock(self, trading_config, app_config):
        assert trading_config.exit.atr_trail_stock == app_config.exit.trailing_stop.stock

    def test_atr_trail_crypto(self, trading_config, app_config):
        assert trading_config.exit.atr_trail_crypto == app_config.exit.trailing_stop.crypto

    def test_atr_trail_leveraged(self, trading_config, app_config):
        assert trading_config.exit.atr_trail_leveraged == app_config.exit.trailing_stop.leveraged

    def test_breakeven_pct(self, trading_config, app_config):
        assert trading_config.exit.breakeven_pct == app_config.exit.breakeven_pct

    # -- Smart config --

    def test_smart_partial_exit_pct(self, trading_config, app_config):
        assert trading_config.smart.partial_exit_pct == app_config.smart.partial_exit_pct

    def test_smart_volume_multiplier(self, trading_config, app_config):
        assert trading_config.smart.volume_multiplier == app_config.smart.volume_multiplier

    def test_smart_max_hold_hours(self, trading_config, app_config):
        assert trading_config.smart.max_hold_hours == app_config.smart.max_hold_hours

    # -- Carver config --

    def test_carver_atr_risk_pct(self, trading_config, app_config):
        assert trading_config.carver.atr_risk_pct == app_config.carver.atr_risk_pct

    def test_carver_kelly_min_trades(self, trading_config, app_config):
        assert trading_config.carver.kelly_min_trades == app_config.carver.kelly_min_trades

    # -- Crypto config --

    def test_crypto_max_hold_hours(self, trading_config, app_config):
        assert trading_config.crypto.max_hold_hours == app_config.crypto.max_hold_hours

    def test_crypto_correlation_threshold(self, trading_config, app_config):
        assert (
            trading_config.crypto.correlation_threshold == app_config.crypto.correlation_threshold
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
        assert trading_config.entry_hybrid.min_quality == app_config.score_thresholds.hybrid_quality

    def test_entry_hybrid_score(self, trading_config, app_config):
        assert trading_config.entry_hybrid.min_score == app_config.score_thresholds.hybrid_score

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
        """Mutation raises FrozenInstanceError on top-level TradingConfig."""
        cfg = tc_module.TradingConfig.from_overrides()
        with pytest.raises(dataclasses.FrozenInstanceError):
            cfg.initial_capital = 99999

    def test_position_limits_frozen(self):
        """Mutation raises FrozenInstanceError on PositionLimits."""
        pl = tc_module.PositionLimits()
        with pytest.raises(dataclasses.FrozenInstanceError):
            pl.max_total = 99

    def test_exit_config_frozen(self):
        """Mutation raises FrozenInstanceError on ExitConfig."""
        ec = tc_module.ExitConfig()
        with pytest.raises(dataclasses.FrozenInstanceError):
            ec.atr_trail_stock = 99.0

    def test_smart_config_frozen(self):
        """Mutation raises FrozenInstanceError on SmartConfig."""
        sc = tc_module.SmartConfig()
        with pytest.raises(dataclasses.FrozenInstanceError):
            sc.partial_exit_pct = 99.0

    def test_carver_config_frozen(self):
        """Mutation raises FrozenInstanceError on CarverConfig."""
        cc = tc_module.CarverConfig()
        with pytest.raises(dataclasses.FrozenInstanceError):
            cc.atr_risk_pct = 99.0


# =============================================================================
# 15.  New typed dataclasses: Config properties match config.yaml keys
# =============================================================================


class TestNewTypedDataclasses:
    """Verify new typed dataclasses load correctly from config.yaml
    and expose all expected fields with correct default values."""

    @pytest.fixture(scope="class")
    def cfg(self):
        return cfg_module.get_config()

    # -- EntryConfig --

    def test_entry_config_exists(self, cfg):
        entry = cfg.entry
        assert isinstance(entry, cfg_module.EntryConfig)

    def test_entry_conservative(self, cfg):
        assert cfg.entry.conservative.min_quality == "GOOD"
        assert cfg.entry.conservative.min_score == 45  # Staged CPCV 2026-02-16

    def test_entry_hybrid(self, cfg):
        assert cfg.entry.hybrid.min_quality == "GOOD"
        assert cfg.entry.hybrid.min_score == 45  # Staged CPCV 2026-02-16

    def test_entry_smart(self, cfg):
        assert cfg.entry.smart.min_quality == "GOOD"
        assert cfg.entry.smart.min_score == 45  # Staged CPCV 2026-02-16

    def test_entry_carver(self, cfg):
        assert cfg.entry.carver.min_quality == "GOOD"
        assert cfg.entry.carver.min_score == 45  # Staged CPCV 2026-02-16

    def test_entry_hybrid_crypto(self, cfg):
        hc = cfg.entry.hybrid_crypto
        assert isinstance(hc, cfg_module.HybridCryptoConfig)
        assert hc.min_score == 45  # Staged CPCV 2026-02-16
        assert hc.dynamic_rr is True

    def test_entry_hybrid_stock(self, cfg):
        hs = cfg.entry.hybrid_stock
        assert isinstance(hs, cfg_module.HybridStockConfig)
        assert hs.min_score == 45  # CPCV 2026-02-11: raised
        assert hs.dynamic_rr is True

    def test_entry_us_stocks(self, cfg):
        us = cfg.entry.us_stocks
        assert isinstance(us, cfg_module.USStocksEntryConfig)
        assert us.min_score == 50
        assert us.require_sector_regime is True

    def test_entry_common_filters(self, cfg):
        assert cfg.entry.min_risk_reward == 1.2
        assert cfg.entry.min_efficiency_ratio == 0.2

    def test_entry_frozen(self, cfg):
        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
            cfg.entry.min_risk_reward = 99.0

    # -- Backward compatibility: old properties still work --

    def test_entry_backward_compat_score_thresholds(self, cfg):
        """score_thresholds property should still work."""
        st = cfg.score_thresholds
        assert st.conservative_score == cfg.entry.conservative.min_score
        assert st.hybrid_score == cfg.entry.hybrid.min_score

    def test_entry_backward_compat_hybrid_crypto(self, cfg):
        """Old hybrid_crypto property should still work."""
        old = cfg.hybrid_crypto
        new = cfg.entry.hybrid_crypto
        assert old.min_score == new.min_score

    def test_entry_backward_compat_min_risk_reward(self, cfg):
        """Old min_risk_reward property should still work."""
        assert cfg.min_risk_reward == cfg.entry.min_risk_reward

    # -- MarketPriorityConfig --

    def test_market_priority_exists(self, cfg):
        mp = cfg.market_priority
        assert isinstance(mp, cfg_module.MarketPriorityConfig)

    def test_market_priority_order(self, cfg):
        order = cfg.market_priority.order
        assert isinstance(order, list)
        assert len(order) == 4
        assert order[0] == "international"
        assert order[-1] == "us_stocks"

    def test_market_priority_frozen(self, cfg):
        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
            cfg.market_priority.order = []

    # -- ExcludedSymbolsConfig --

    def test_excluded_symbols_exists(self, cfg):
        es = cfg.excluded_symbols
        assert isinstance(es, cfg_module.ExcludedSymbolsConfig)

    def test_excluded_symbols_quantum(self, cfg):
        assert "IONQ" in cfg.excluded_symbols.quantum
        assert "RGTI" in cfg.excluded_symbols.quantum
        assert len(cfg.excluded_symbols.quantum) == 5

    def test_excluded_symbols_crypto(self, cfg):
        assert "DOGE-USD" in cfg.excluded_symbols.crypto
        assert len(cfg.excluded_symbols.crypto) == 3

    def test_excluded_symbols_stocks(self, cfg):
        assert "BP.L" in cfg.excluded_symbols.stocks
        assert len(cfg.excluded_symbols.stocks) == 5

    def test_excluded_symbols_all_excluded(self, cfg):
        all_excl = cfg.excluded_symbols.all_excluded
        assert len(all_excl) == 13  # 5 quantum + 3 crypto + 5 stocks
        assert "IONQ" in all_excl
        assert "DOGE-USD" in all_excl
        assert "BP.L" in all_excl

    def test_excluded_symbols_frozen(self, cfg):
        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
            cfg.excluded_symbols.quantum = []

    # -- SignalAwareTrailingConfig --

    def test_signal_aware_trailing_exists(self, cfg):
        sa = cfg.signal_aware_trailing
        assert isinstance(sa, cfg_module.SignalAwareTrailingConfig)

    def test_signal_aware_trailing_values(self, cfg):
        sa = cfg.signal_aware_trailing
        assert sa.enabled is False  # Disabled in config.yaml
        assert sa.max_resets_per_position == 2
        assert sa.cooldown_minutes == 30
        assert sa.min_score_for_reset == 20
        assert "hybrid" in sa.portfolios

    def test_signal_aware_trailing_frozen(self, cfg):
        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
            cfg.signal_aware_trailing.enabled = True

    # -- SignalAwareTrailingV2Config --

    def test_signal_aware_trailing_v2_exists(self, cfg):
        sa2 = cfg.signal_aware_trailing_v2
        assert isinstance(sa2, cfg_module.SignalAwareTrailingV2Config)

    def test_signal_aware_trailing_v2_values(self, cfg):
        sa2 = cfg.signal_aware_trailing_v2
        assert sa2.enabled is True  # Enabled in config.yaml
        assert sa2.max_holds_per_position == 3
        assert sa2.cooldown_minutes == 30
        assert sa2.min_opposing_score == 25
        assert "carver" in sa2.portfolios

    def test_signal_aware_trailing_v2_frozen(self, cfg):
        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
            cfg.signal_aware_trailing_v2.enabled = False

    # -- ParquetCacheConfig --

    def test_parquet_cache_exists(self, cfg):
        pc = cfg.parquet_cache
        assert isinstance(pc, cfg_module.ParquetCacheConfig)

    def test_parquet_cache_values(self, cfg):
        pc = cfg.parquet_cache
        assert pc.enabled is True
        assert pc.cache_dir == "data/cache"
        assert pc.compression == "snappy"
        assert pc.row_group_size == 50000

    def test_parquet_cache_staleness(self, cfg):
        s = cfg.parquet_cache.staleness
        assert isinstance(s, cfg_module.ParquetStalenessConfig)
        assert s.intraday == 300
        assert s.daily == 3600

    def test_parquet_cache_retention(self, cfg):
        r = cfg.parquet_cache.retention_days
        assert isinstance(r, cfg_module.ParquetRetentionConfig)
        assert r.intraday == 60
        assert r.daily == 730

    def test_parquet_cache_frozen(self, cfg):
        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
            cfg.parquet_cache.enabled = False

    # -- BacktestConfig --

    def test_backtest_config_exists(self, cfg):
        bt = cfg.backtest
        assert isinstance(bt, cfg_module.BacktestConfig)

    def test_backtest_top_level_values(self, cfg):
        bt = cfg.backtest
        assert bt.initial_capital == 10000.0
        assert bt.position_size_pct == 0.20
        assert bt.max_positions == 5
        assert bt.stop_loss_pct == 0.08
        assert bt.take_profit_pct == 0.15
        assert bt.max_bars_held == 50
        assert bt.commission_pct == 0.0014
        assert bt.pyramiding == 1

    def test_backtest_decision_logging(self, cfg):
        dl = cfg.backtest.decision_logging
        assert isinstance(dl, cfg_module.BacktestDecisionLoggingConfig)
        assert dl.enabled is True
        assert dl.output_dir == "backtests/logs"
        assert dl.max_size_mb == 100

    def test_backtest_slippage(self, cfg):
        slip = cfg.backtest.slippage
        assert isinstance(slip, cfg_module.BacktestSlippageConfig)
        assert slip.model == "non_linear"
        assert slip.base_pct == 0.0002
        assert slip.max_slippage_pct == 0.01

    def test_backtest_monte_carlo(self, cfg):
        mc = cfg.backtest.monte_carlo
        assert isinstance(mc, cfg_module.BacktestMonteCarloConfig)
        assert mc.enabled is True
        assert mc.num_simulations == 5000
        assert mc.confidence_level == 0.95

    def test_backtest_walk_forward(self, cfg):
        wf = cfg.backtest.walk_forward
        assert isinstance(wf, cfg_module.BacktestWalkForwardConfig)
        assert wf.enabled is False
        assert wf.train_months == 3
        assert wf.test_months == 1

    def test_backtest_frozen(self, cfg):
        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
            cfg.backtest.initial_capital = 99999.0

    # -- DefaultsConfig --

    def test_defaults_config_exists(self, cfg):
        d = cfg.defaults
        assert isinstance(d, cfg_module.DefaultsConfig)

    def test_defaults_values(self, cfg):
        d = cfg.defaults
        assert d.initial_capital == 10000.0
        assert d.sector_move_threshold == 1.5
        assert d.sector_exit_min_profit_pct == 2.0

    def test_defaults_backward_compat(self, cfg):
        """Old default_initial_capital property should match new defaults.initial_capital."""
        assert cfg.default_initial_capital == cfg.defaults.initial_capital

    def test_defaults_frozen(self, cfg):
        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
            cfg.defaults.initial_capital = 99999.0

    # -- ScanMarkets --

    def test_scan_markets_exists(self, cfg):
        sm = cfg.scan_markets
        assert isinstance(sm, cfg_module.ScanMarkets)

    def test_scan_markets_defaults_match_yaml(self, cfg):
        """ScanMarkets defaults must match config.yaml values."""
        sm = cfg.scan_markets
        assert sm.us_stocks is True
        assert sm.international is True
        assert sm.crypto is False  # config.yaml: false (EU IB: no spot crypto)
        assert sm.futures is True
        assert sm.forex is True
        assert sm.cfd_indices is True
        assert sm.leveraged_etfs is True

    def test_scan_markets_all_fields(self, cfg):
        """ScanMarkets must have exactly 7 boolean fields."""
        sm = cfg.scan_markets
        field_names = {f.name for f in dataclasses.fields(sm)}
        expected = {
            "us_stocks",
            "international",
            "crypto",
            "futures",
            "forex",
            "cfd_indices",
            "leveraged_etfs",
        }
        assert field_names == expected

    def test_scan_markets_in_trading_config(self):
        """TradingConfig must include scan_markets field."""
        tc = tc_module.TradingConfig.from_config_yaml()
        sm = tc.scan_markets
        assert isinstance(sm, cfg_module.ScanMarkets)
        # Verify it reads the same values as Config
        app_cfg = cfg_module.get_config()
        assert sm.us_stocks == app_cfg.scan_markets.us_stocks
        assert sm.crypto == app_cfg.scan_markets.crypto
        assert sm.futures == app_cfg.scan_markets.futures
        assert sm.forex == app_cfg.scan_markets.forex
        assert sm.cfd_indices == app_cfg.scan_markets.cfd_indices
        assert sm.leveraged_etfs == app_cfg.scan_markets.leveraged_etfs
        assert sm.international == app_cfg.scan_markets.international


# =============================================================================
# 16.  Config.yaml section coverage: every section has a typed property
# =============================================================================


class TestConfigYamlSectionCoverage:
    """Verify that every config.yaml top-level section has a typed property
    (not just raw dict access)."""

    SECTIONS_WITH_TYPED_PROPERTIES = {
        "positions": "positions",
        "entry": "entry",
        "market_priority": "market_priority",
        "smart": "smart",
        "carver": "carver",
        "exit": "exit",
        "sector_limits": "sector_limits",
        "excluded_symbols": "excluded_symbols",
        "risk": "risk",
        "cooldown": "cooldown",
        "circuit_breakers": "circuit_breakers",
        "crypto": "crypto",
        "timing": "timing",
        "constants": "constants",
        "paths": "paths",
        "logging": "logging",
        "defaults": "defaults",
        "data_source": "data_source",
        "indicators": "indicators",
        "scoring": "scoring",
        "regime": "regime",
        "telegram": "telegram",
        "daemon": "daemon",
        "vix_thresholds": "vix_thresholds",
        "signal_thresholds": "signal_thresholds",
        "market_hours": "market_hours",
        "overnight_holding": "overnight_holding",
        "ib_live_v4": "ib_live_v4",
        "currency": "currency",
        "api": "api",
        "max": "max_portfolio",
        "signal_aware_trailing": "signal_aware_trailing",
        "signal_aware_trailing_v2": "signal_aware_trailing_v2",
        "parquet_cache": "parquet_cache",
        "backtest": "backtest",
        "leveraged_etfs": "leveraged_etfs",
        "scan_markets": "scan_markets",
    }

    @pytest.fixture(scope="class")
    def cfg(self):
        return cfg_module.get_config()

    @pytest.mark.parametrize(
        "yaml_section,property_name",
        SECTIONS_WITH_TYPED_PROPERTIES.items(),
        ids=lambda x: x,
    )
    def test_section_has_typed_property(self, cfg, yaml_section, property_name):
        """Each config.yaml section should be accessible as a typed property."""
        assert hasattr(cfg, property_name), (
            f"Config class missing property '{property_name}' "
            f"for config.yaml section '{yaml_section}'."
        )
        result = getattr(cfg, property_name)
        assert result is not None, (
            f"Config.{property_name} returned None for config.yaml section '{yaml_section}'."
        )


# =============================================================================
# IB Executor Config — 4-file sync validation
# =============================================================================
# IBExecutorConfig lives in 3 places:
#   1. src/config/dataclasses.py   → IBExecutorConfig dataclass
#   2. src/config/loader.py        → Config.ib_executor property
#   3. src/core/trading_config.py  → TradingConfig.ib_executor_* fields
# These tests ensure all 3 stay in sync.


class TestIBExecutorConfigParity:
    """Every IBExecutorConfig field must exist in TradingConfig with matching name."""

    def test_dataclass_fields_map_to_trading_config(self):
        """IBExecutorConfig fields must have ib_executor_<name> in TradingConfig."""
        ib_fields = _field_names(cfg_dataclasses.IBExecutorConfig)
        tc_fields = _field_names(tc_module.TradingConfig)
        for field_name in ib_fields:
            tc_name = f"ib_executor_{field_name}"
            assert tc_name in tc_fields, (
                f"IBExecutorConfig.{field_name} has no matching "
                f"TradingConfig.{tc_name}. Add it to trading_config.py."
            )

    def test_trading_config_ib_fields_map_back(self):
        """All TradingConfig.ib_executor_* fields must exist in IBExecutorConfig."""
        ib_fields = _field_names(cfg_dataclasses.IBExecutorConfig)
        tc_fields = _field_names(tc_module.TradingConfig)
        tc_ib_fields = {f for f in tc_fields if f.startswith("ib_executor_")}
        for tc_name in tc_ib_fields:
            dataclass_name = tc_name.removeprefix("ib_executor_")
            assert dataclass_name in ib_fields, (
                f"TradingConfig.{tc_name} has no matching "
                f"IBExecutorConfig.{dataclass_name}. Add it to dataclasses.py."
            )

    def test_field_count_matches(self):
        """IBExecutorConfig and TradingConfig IB fields must have same count."""
        ib_count = len(_field_names(cfg_dataclasses.IBExecutorConfig))
        tc_ib_count = len(
            {f for f in _field_names(tc_module.TradingConfig) if f.startswith("ib_executor_")}
        )
        assert ib_count == tc_ib_count, (
            f"Field count mismatch: IBExecutorConfig has {ib_count}, "
            f"TradingConfig has {tc_ib_count} ib_executor_* fields."
        )


class TestIBExecutorConfigValues:
    """Load config via both paths and compare field values."""

    @pytest.fixture(scope="class")
    def cfg(self):
        return cfg_module.get_config()

    @pytest.fixture(scope="class")
    def tc(self):
        return tc_module.TradingConfig.from_config_yaml()

    @pytest.fixture(scope="class")
    def ib_fields(self):
        return [f.name for f in dataclasses.fields(cfg_dataclasses.IBExecutorConfig)]

    def test_values_match_per_field(self, cfg, tc, ib_fields):
        """Each IBExecutorConfig field value must match TradingConfig."""
        ib_cfg = cfg.ib_executor
        for field_name in ib_fields:
            cfg_val = getattr(ib_cfg, field_name)
            tc_val = getattr(tc, f"ib_executor_{field_name}")
            assert cfg_val == tc_val, (
                f"IBExecutorConfig.{field_name}={cfg_val!r} != "
                f"TradingConfig.ib_executor_{field_name}={tc_val!r}"
            )


class TestIBExecutorDefaultsMatch:
    """When config.yaml has no ib_executor section, both paths produce identical defaults."""

    def test_defaults_match(self):
        """IBExecutorConfig() defaults must match TradingConfig defaults."""
        ib_defaults = cfg_dataclasses.IBExecutorConfig()
        tc_defaults = tc_module.TradingConfig()
        for f in dataclasses.fields(cfg_dataclasses.IBExecutorConfig):
            ib_val = getattr(ib_defaults, f.name)
            tc_val = getattr(tc_defaults, f"ib_executor_{f.name}")
            assert ib_val == tc_val, (
                f"Default mismatch: IBExecutorConfig.{f.name}={ib_val!r} != "
                f"TradingConfig.ib_executor_{f.name}={tc_val!r}"
            )
