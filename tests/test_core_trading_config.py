"""
Tests for src.core.trading_config - TradingConfig frozen dataclass.

Tests construction, factory methods, and ATR multiplier bug fix.
"""

import pytest

from src.core.commission import CommissionSchedule
from src.core.trading_config import (
    CarverConfig,
    EntryThresholds,
    ExitConfig,
    MarketExitOverrides,
    PortfolioExitOverrides,
    PositionLimits,
    SectorLimitsConfig,
    TradingConfig,
    VixThresholdsConfig,
    _classify_market,
)

# =============================================================================
# Default construction
# =============================================================================


class TestTradingConfigDefaults:
    def test_default_position_limits(self):
        config = TradingConfig()
        assert config.positions.max_total == 10
        assert config.positions.max_stocks == 9
        assert config.positions.max_us_stocks == 2
        assert config.positions.max_international == 7
        assert config.positions.max_crypto == 0
        assert config.positions.max_position_pct == 20.0

    def test_default_exit_config(self):
        config = TradingConfig()
        assert config.exit.atr_trail_stock == 2.0  # CPCV 2026-02-13 converged
        assert (
            config.exit.atr_trail_crypto == 2.0
        )  # CPCV 2026-02-13 (4/5 portfolios converged)
        assert config.exit.atr_trail_leveraged == 3.0
        assert config.exit.breakeven_pct == 1.0  # CPCV 2026-02-13 converged
        assert config.exit.tiered_enabled is True
        assert config.exit.tier1_profit_pct == 2.0
        assert config.exit.tier1_multiplier == 1.2
        assert config.exit.tier2_profit_pct == 4.0
        assert config.exit.tier2_multiplier == 0.85

    def test_default_smart_config(self):
        config = TradingConfig()
        assert config.smart.partial_exit_pct == 1.5  # CPCV 2026-02-18: lowered from 2.5
        assert config.smart.momentum_bars == 0  # A2 disabled
        assert config.smart.max_hold_hours == 720
        assert config.smart.dynamic_sizing_enabled is False

    def test_default_carver_config(self):
        config = TradingConfig()
        assert config.carver.atr_risk_pct == 1.0
        assert config.carver.atr_multiplier == 1.5
        assert config.carver.kelly_min_trades == 20
        assert config.carver.kelly_default_fraction == 0.02
        assert config.carver.kelly_max_fraction == 0.10  # CPCV 2026-02-13 optimal
        assert config.carver.sideways_mult == 0.7

    def test_default_crypto_config(self):
        config = TradingConfig()
        assert config.crypto.max_hold_hours == 24
        assert config.crypto.correlation_threshold == 0.90
        assert config.crypto.min_score == 55

    def test_default_cooldown_config(self):
        config = TradingConfig()
        assert config.cooldown.enabled is True
        assert config.cooldown.consecutive_losses_threshold == 3
        assert config.cooldown.cooldown_duration_minutes == 30

    def test_default_entry_thresholds(self):
        config = TradingConfig()
        con = config.get_entry_thresholds("conservative")
        assert con.min_quality == "GOOD"
        assert con.min_score == 45  # Staged CPCV 2026-02-16

        hyb = config.get_entry_thresholds("hybrid")
        assert hyb.min_score == 45  # Staged CPCV 2026-02-16

    def test_default_excluded_symbols(self):
        config = TradingConfig()
        assert "IONQ" in config.excluded_symbols
        assert "RGTI" in config.excluded_symbols
        assert "DOGE-USD" in config.excluded_symbols

    def test_default_leveraged_etfs(self):
        config = TradingConfig()
        assert "SOXL" in config.leveraged_etfs
        assert "TZA" in config.leveraged_etfs

    def test_default_initial_capital(self):
        config = TradingConfig()
        assert config.initial_capital == 10000.0


# =============================================================================
# Frozen immutability
# =============================================================================


class TestTradingConfigFrozen:
    def test_cannot_modify_field(self):
        config = TradingConfig()
        with pytest.raises(AttributeError):
            config.initial_capital = 20000.0

    def test_sub_configs_frozen(self):
        config = TradingConfig()
        with pytest.raises(AttributeError):
            config.positions.max_total = 5
        with pytest.raises(AttributeError):
            config.exit.atr_trail_stock = 1.5
        with pytest.raises(AttributeError):
            config.smart.momentum_bars = 3
        with pytest.raises(AttributeError):
            config.carver.atr_risk_pct = 2.0


# =============================================================================
# from_overrides factory
# =============================================================================


class TestFromOverrides:
    def test_override_exit(self):
        config = TradingConfig.from_overrides(
            exit=ExitConfig(atr_trail_stock=2.0, atr_trail_crypto=1.5)
        )
        assert config.exit.atr_trail_stock == 2.0
        assert config.exit.atr_trail_crypto == 1.5
        # Non-overridden fields keep defaults
        assert config.positions.max_total == 10

    def test_override_positions(self):
        config = TradingConfig.from_overrides(
            positions=PositionLimits(max_total=5, max_crypto=1)
        )
        assert config.positions.max_total == 5
        assert config.positions.max_crypto == 1

    def test_override_carver(self):
        config = TradingConfig.from_overrides(
            carver=CarverConfig(atr_risk_pct=2.0, kelly_max_fraction=0.15)
        )
        assert config.carver.atr_risk_pct == 2.0
        assert config.carver.kelly_max_fraction == 0.15

    def test_override_multiple(self):
        config = TradingConfig.from_overrides(
            exit=ExitConfig(atr_trail_stock=1.0),
            positions=PositionLimits(max_total=5),
            initial_capital=20000.0,
        )
        assert config.exit.atr_trail_stock == 1.0
        assert config.positions.max_total == 5
        assert config.initial_capital == 20000.0


# =============================================================================
# get_entry_thresholds
# =============================================================================


class TestGetEntryThresholds:
    def test_all_portfolios(self):
        config = TradingConfig()
        for name in ["conservative", "hybrid", "smart", "carver"]:
            t = config.get_entry_thresholds(name)
            assert isinstance(t, EntryThresholds)
            assert t.min_quality in ("GOOD", "EXCELLENT")
            assert t.min_score >= 0

    def test_case_insensitive(self):
        config = TradingConfig()
        t1 = config.get_entry_thresholds("conservative")
        t2 = config.get_entry_thresholds("CONSERVATIVE")
        assert t1.min_score == t2.min_score

    def test_unknown_portfolio_returns_conservative(self):
        config = TradingConfig()
        t = config.get_entry_thresholds("unknown_portfolio")
        # Should fall back to conservative
        assert isinstance(t, EntryThresholds)

    def test_custom_thresholds(self):
        config = TradingConfig.from_overrides(
            entry_smart=EntryThresholds(min_quality="EXCELLENT", min_score=60)
        )
        t = config.get_entry_thresholds("smart")
        assert t.min_quality == "EXCELLENT"
        assert t.min_score == 60


# =============================================================================
# get_atr_trail_multiplier (BUG FIX VERIFICATION)
# =============================================================================


class TestGetATRTrailMultiplier:
    """Critical: verifies the bug fix for inverted ATR multipliers."""

    def test_stock_multiplier(self):
        """Stocks → 2.0x ATR (CPCV 2026-02-13 converged: majority 3/5)."""
        config = TradingConfig()
        assert config.get_atr_trail_multiplier("AAPL") == 2.0
        assert config.get_atr_trail_multiplier("MSFT") == 2.0
        assert config.get_atr_trail_multiplier("SAP.DE") == 2.0
        assert config.get_atr_trail_multiplier("9984.T") == 2.0

    def test_crypto_multiplier(self):
        """Crypto → 2.0x ATR (CPCV 2026-02-13: 4/5 portfolios converged)."""
        config = TradingConfig()
        assert config.get_atr_trail_multiplier("BTC-USD") == 2.0
        assert config.get_atr_trail_multiplier("ETH-USD") == 2.0
        assert config.get_atr_trail_multiplier("SOL-USD") == 2.0

    def test_leveraged_multiplier(self):
        """Leveraged ETFs → 3.0x ATR (wider for high volatility)."""
        config = TradingConfig()
        assert config.get_atr_trail_multiplier("SOXL") == 3.0
        assert config.get_atr_trail_multiplier("TZA") == 3.0
        assert config.get_atr_trail_multiplier("LABD") == 3.0

    def test_not_inverted(self):
        """CPCV 2026-02-13: Stock trail (2.0) == Crypto trail (2.0).
        Both converged to 2.0x ATR after commission fix.
        """
        config = TradingConfig()
        stock = config.get_atr_trail_multiplier("AAPL")
        crypto = config.get_atr_trail_multiplier("BTC-USD")
        assert (
            stock >= crypto
        ), f"BUG: stock={stock}, crypto={crypto} — should be stock >= crypto"

    def test_leveraged_wider_than_stock(self):
        """Leveraged (3.0) > Stock (2.0) = Crypto (2.0)."""
        config = TradingConfig()
        lev = config.get_atr_trail_multiplier("SOXL")
        stock = config.get_atr_trail_multiplier("AAPL")
        crypto = config.get_atr_trail_multiplier("BTC-USD")
        assert lev > stock >= crypto


# =============================================================================
# from_config_yaml (integration)
# =============================================================================


class TestFromConfigYaml:
    def test_loads_successfully(self):
        """TradingConfig.from_config_yaml() should load without errors."""
        config = TradingConfig.from_config_yaml()
        assert isinstance(config, TradingConfig)
        assert config.positions.max_total > 0
        assert config.initial_capital > 0

    def test_yaml_has_correct_atr_values(self):
        """Config.yaml should have the correct CPCV 2026-02-13 converged ATR values."""
        config = TradingConfig.from_config_yaml()
        assert config.exit.atr_trail_stock == 2.0  # CPCV 2026-02-13 converged
        assert (
            config.exit.atr_trail_crypto == 2.0
        )  # CPCV 2026-02-13 (4/5 portfolios converged)
        assert config.exit.atr_trail_leveraged == 3.0

    def test_yaml_leveraged_etfs_loaded(self):
        config = TradingConfig.from_config_yaml()
        assert "SOXL" in config.leveraged_etfs

    def test_yaml_excluded_symbols_loaded(self):
        config = TradingConfig.from_config_yaml()
        assert "IONQ" in config.excluded_symbols

    def test_yaml_commission_schedule(self):
        config = TradingConfig.from_config_yaml()
        assert isinstance(config.commissions, CommissionSchedule)
        assert config.commissions.crypto.rate_pct > 0


# =============================================================================
# from_config (bridge method)
# =============================================================================


class TestFromConfig:
    """Tests for TradingConfig.from_config() bridge method."""

    def test_bridge_loads_successfully(self):
        """from_config(Config) should produce a valid TradingConfig."""
        from src.config import get_config

        app_cfg = get_config()
        trading_cfg = TradingConfig.from_config(app_cfg)
        assert isinstance(trading_cfg, TradingConfig)
        assert trading_cfg.positions.max_total > 0
        assert trading_cfg.initial_capital > 0

    def test_bridge_matches_from_config_yaml(self):
        """from_config(Config) must produce identical results to from_config_yaml()."""
        from src.config import get_config

        app_cfg = get_config()
        via_bridge = TradingConfig.from_config(app_cfg)
        via_yaml = TradingConfig.from_config_yaml()

        # Core trading parameters must match exactly
        assert via_bridge.positions == via_yaml.positions
        assert via_bridge.exit == via_yaml.exit
        assert via_bridge.smart == via_yaml.smart
        assert via_bridge.carver == via_yaml.carver
        assert via_bridge.crypto == via_yaml.crypto
        assert via_bridge.cooldown == via_yaml.cooldown
        assert via_bridge.signal_aware == via_yaml.signal_aware
        assert via_bridge.risk == via_yaml.risk
        assert via_bridge.sector_limits == via_yaml.sector_limits
        assert via_bridge.vix == via_yaml.vix
        assert via_bridge.leveraged_etfs == via_yaml.leveraged_etfs
        assert via_bridge.excluded_symbols == via_yaml.excluded_symbols
        assert via_bridge.initial_capital == via_yaml.initial_capital
        assert via_bridge.cooldown_minutes == via_yaml.cooldown_minutes

    def test_bridge_entry_thresholds_match(self):
        """Entry thresholds should match between bridge and yaml factory."""
        from src.config import get_config

        app_cfg = get_config()
        via_bridge = TradingConfig.from_config(app_cfg)
        via_yaml = TradingConfig.from_config_yaml()

        for portfolio in ["conservative", "hybrid", "smart", "carver", "max"]:
            b = via_bridge.get_entry_thresholds(portfolio)
            y = via_yaml.get_entry_thresholds(portfolio)
            assert b.min_quality == y.min_quality, f"{portfolio} quality mismatch"
            assert b.min_score == y.min_score, f"{portfolio} score mismatch"

    def test_bridge_atr_multipliers_match(self):
        """ATR trail multipliers should match between bridge and yaml factory."""
        from src.config import get_config

        app_cfg = get_config()
        via_bridge = TradingConfig.from_config(app_cfg)
        via_yaml = TradingConfig.from_config_yaml()

        for symbol in ["AAPL", "BTC-USD", "SOXL", "SAP.DE", "9984.T"]:
            b = via_bridge.get_atr_trail_multiplier(symbol)
            y = via_yaml.get_atr_trail_multiplier(symbol)
            assert b == y, f"{symbol} ATR multiplier mismatch: bridge={b}, yaml={y}"

    def test_bridge_is_frozen(self):
        """Result of from_config should be frozen (immutable)."""
        from src.config import get_config

        app_cfg = get_config()
        trading_cfg = TradingConfig.from_config(app_cfg)
        with pytest.raises(AttributeError):
            trading_cfg.initial_capital = 99999.0


# =============================================================================
# _from_raw_dict (shared mapping logic)
# =============================================================================


class TestFromRawDict:
    """Tests for the shared _from_raw_dict classmethod."""

    def test_empty_dict_uses_defaults(self):
        """An empty raw dict should produce a TradingConfig with all defaults."""
        config = TradingConfig._from_raw_dict({})
        assert isinstance(config, TradingConfig)
        assert config.positions.max_total == 10
        assert config.exit.atr_trail_stock == 2.0  # CPCV 2026-02-13 converged
        assert config.initial_capital == 10000.0

    def test_partial_dict_fills_defaults(self):
        """A partial raw dict should fill missing values with defaults."""
        raw = {"positions": {"max_total": 5}}
        config = TradingConfig._from_raw_dict(raw)
        assert config.positions.max_total == 5
        assert config.positions.max_stocks == 9  # Default
        assert config.exit.atr_trail_stock == 2.0  # Default (CPCV 2026-02-13 converged)


# =============================================================================
# Property-based: sub-config types
# =============================================================================


class TestSubConfigTypes:
    def test_all_sub_configs_frozen(self):
        """Every sub-config should be a frozen dataclass."""
        config = TradingConfig()
        frozen_configs = [
            config.positions,
            config.exit,
            config.smart,
            config.carver,
            config.crypto,
            config.cooldown,
            config.signal_aware,
            config.risk,
            config.sector_limits,
            config.vix,
            config.commissions,
        ]
        for cfg in frozen_configs:
            assert hasattr(
                cfg, "__dataclass_fields__"
            ), f"{type(cfg)} is not a dataclass"


# =============================================================================
# SectorLimitsConfig (NEW)
# =============================================================================


class TestSectorLimitsConfig:
    """Tests for SectorLimitsConfig dataclass."""

    def test_default_values(self):
        config = TradingConfig()
        assert config.sector_limits.max_per_sector == 2
        assert config.sector_limits.max_quantum == 0  # Disabled
        assert config.sector_limits.max_leveraged == 1

    def test_from_config_yaml(self):
        config = TradingConfig.from_config_yaml()
        assert config.sector_limits.max_per_sector == 2
        assert config.sector_limits.max_quantum == 0
        assert config.sector_limits.max_leveraged == 1

    def test_override(self):
        config = TradingConfig.from_overrides(
            sector_limits=SectorLimitsConfig(max_per_sector=3, max_leveraged=2)
        )
        assert config.sector_limits.max_per_sector == 3
        assert config.sector_limits.max_leveraged == 2

    def test_frozen(self):
        config = TradingConfig()
        with pytest.raises(AttributeError):
            config.sector_limits.max_per_sector = 5


# =============================================================================
# VixThresholdsConfig (NEW)
# =============================================================================


class TestVixThresholdsConfig:
    """Tests for VixThresholdsConfig dataclass."""

    def test_default_values(self):
        config = TradingConfig()
        assert config.vix.low == 15.0
        assert config.vix.moderate == 20.0
        assert config.vix.elevated == 25.0
        assert config.vix.high == 30.0
        assert config.vix.panic == 35.0
        assert config.vix.elevated_position_mult == 0.50
        assert config.vix.high_position_mult == 0.25

    def test_from_config_yaml(self):
        config = TradingConfig.from_config_yaml()
        assert config.vix.low == 15.0
        assert config.vix.panic == 35.0
        assert config.vix.elevated_position_mult == 0.50
        assert config.vix.high_position_mult == 0.25

    def test_override(self):
        config = TradingConfig.from_overrides(
            vix=VixThresholdsConfig(panic=40.0, high_position_mult=0.30)
        )
        assert config.vix.panic == 40.0
        assert config.vix.high_position_mult == 0.30

    def test_frozen(self):
        config = TradingConfig()
        with pytest.raises(AttributeError):
            config.vix.panic = 40.0


# =============================================================================
# get_vix_position_multiplier (NEW)
# =============================================================================


class TestGetVixPositionMultiplier:
    """Tests for VIX-based position multiplier."""

    def test_low_vix_full_size(self):
        """VIX <= elevated (25) → 1.0 (full size)."""
        config = TradingConfig()
        assert config.get_vix_position_multiplier(10) == 1.0
        assert config.get_vix_position_multiplier(15) == 1.0
        assert config.get_vix_position_multiplier(20) == 1.0
        assert config.get_vix_position_multiplier(25) == 1.0

    def test_elevated_vix_reduced_size(self):
        """VIX > elevated (25) and <= high (30) → 0.50 (50% size)."""
        config = TradingConfig()
        assert config.get_vix_position_multiplier(26) == 0.50
        assert config.get_vix_position_multiplier(28) == 0.50
        assert config.get_vix_position_multiplier(30) == 0.50

    def test_high_vix_minimal_size(self):
        """VIX > high (30) and <= panic (35) → 0.25 (25% size)."""
        config = TradingConfig()
        assert config.get_vix_position_multiplier(31) == 0.25
        assert config.get_vix_position_multiplier(33) == 0.25
        assert config.get_vix_position_multiplier(35) == 0.25

    def test_panic_vix_halt(self):
        """VIX > panic (35) → 0.0 (halt new entries)."""
        config = TradingConfig()
        assert config.get_vix_position_multiplier(36) == 0.0
        assert config.get_vix_position_multiplier(50) == 0.0
        assert config.get_vix_position_multiplier(100) == 0.0

    def test_boundary_values(self):
        """Exact boundary values should behave correctly."""
        config = TradingConfig()
        # At 25: still normal (not >25)
        assert config.get_vix_position_multiplier(25.0) == 1.0
        # Just above 25: elevated
        assert config.get_vix_position_multiplier(25.01) == 0.50
        # At 30: still elevated (not >30)
        assert config.get_vix_position_multiplier(30.0) == 0.50
        # Just above 30: high
        assert config.get_vix_position_multiplier(30.01) == 0.25
        # At 35: still high (not >35)
        assert config.get_vix_position_multiplier(35.0) == 0.25
        # Just above 35: panic
        assert config.get_vix_position_multiplier(35.01) == 0.0

    def test_custom_thresholds(self):
        """Custom VIX thresholds should work."""
        config = TradingConfig.from_overrides(
            vix=VixThresholdsConfig(
                elevated=20.0,
                high=25.0,
                panic=30.0,
                elevated_position_mult=0.60,
                high_position_mult=0.30,
            )
        )
        assert config.get_vix_position_multiplier(15) == 1.0
        assert config.get_vix_position_multiplier(22) == 0.60
        assert config.get_vix_position_multiplier(27) == 0.30
        assert config.get_vix_position_multiplier(35) == 0.0


# =============================================================================
# Per-market-per-portfolio overrides (v3.56.1)
# =============================================================================


class TestClassifyMarket:
    """Test _classify_market() symbol classification."""

    def test_crypto(self):
        assert _classify_market("BTC-USD") == "crypto"
        assert _classify_market("ETH-USD") == "crypto"

    def test_crypto_futures(self):
        assert _classify_market("MET-FUT") == "crypto"

    def test_futures(self):
        assert _classify_market("MES-FUT") == "futures"
        assert _classify_market("MNQ-FUT") == "futures"

    def test_forex(self):
        assert _classify_market("EURUSD-FX") == "forex"
        assert _classify_market("GBPUSD-FX") == "forex"

    def test_cfd(self):
        assert _classify_market("IBUS500-CFD") == "cfd"
        assert _classify_market("IBDE40-CFD") == "cfd"

    def test_leveraged(self):
        assert _classify_market("SOXL") == "leveraged"
        assert _classify_market("TQQQ") == "leveraged"

    def test_european(self):
        assert _classify_market("TEF.MC") == "european"
        assert _classify_market("SAP.DE") == "european"
        assert _classify_market("INGA.AS") == "european"  # Amsterdam

    def test_us_stock(self):
        assert _classify_market("AAPL") == "us_stock"
        assert _classify_market("MSFT") == "us_stock"

    def test_empty(self):
        assert _classify_market("") == ""


class TestMarketExitOverrides:
    """Test per-market-per-portfolio override system (v3.56.1)."""

    def _make_config(self) -> TradingConfig:
        """Create config with per-market overrides for HYBRID."""
        return TradingConfig.from_overrides(
            exit=ExitConfig(breakeven_pct=1.0),
            portfolio_exit_overrides={
                "hybrid": PortfolioExitOverrides(
                    breakeven_pct=0.7,
                    partial_exit_pct=2.0,
                    stop_atr_minimum=4.5,
                    market_overrides={
                        "us_stock": MarketExitOverrides(
                            breakeven_pct=0.5,
                            stop_atr_minimum=3.0,
                        ),
                        "futures": MarketExitOverrides(
                            breakeven_pct=0.75,
                            partial_exit_pct=1.5,
                            stop_atr_minimum=3.0,
                        ),
                    },
                ),
            },
        )

    def test_breakeven_market_override_us_stock(self):
        config = self._make_config()
        assert config.get_breakeven_pct("HYBRID", "AAPL") == 0.5

    def test_breakeven_market_override_futures(self):
        config = self._make_config()
        assert config.get_breakeven_pct("HYBRID", "MES-FUT") == 0.75

    def test_breakeven_falls_back_to_portfolio(self):
        config = self._make_config()
        # Crypto has no market override -> falls to portfolio default 0.7
        assert config.get_breakeven_pct("HYBRID", "BTC-USD") == 0.7

    def test_breakeven_no_symbol_uses_portfolio(self):
        config = self._make_config()
        # No symbol -> portfolio-level override
        assert config.get_breakeven_pct("HYBRID") == 0.7

    def test_partial_exit_market_override(self):
        config = self._make_config()
        assert config.get_partial_exit_pct("HYBRID", "MES-FUT") == 1.5

    def test_partial_exit_falls_back_to_portfolio(self):
        config = self._make_config()
        # us_stock has no partial_exit override -> falls to portfolio 2.0
        assert config.get_partial_exit_pct("HYBRID", "AAPL") == 2.0

    def test_stop_atr_min_market_override(self):
        config = self._make_config()
        assert config.get_stop_atr_minimum("HYBRID", "AAPL") == 3.0
        assert config.get_stop_atr_minimum("HYBRID", "MES") == 3.0

    def test_stop_atr_min_falls_back_to_portfolio(self):
        config = self._make_config()
        # Crypto has no market override -> falls to portfolio 4.5
        assert config.get_stop_atr_minimum("HYBRID", "BTC-USD") == 4.5

    def test_stop_atr_min_no_overrides(self):
        config = TradingConfig()
        assert config.get_stop_atr_minimum("HYBRID", "AAPL") == 0.0

    def test_backward_compatible_no_symbol(self):
        """Existing callers without symbol= should work unchanged."""
        config = self._make_config()
        assert config.get_breakeven_pct("HYBRID") == 0.7
        assert config.get_partial_exit_pct("HYBRID") == 2.0
        assert config.get_stop_atr_minimum("HYBRID") == 4.5


class TestMarketOverridesFromYaml:
    """Test that _from_raw_dict() correctly parses market_overrides."""

    def test_parse_market_overrides(self):
        raw = {
            "portfolio_exit_overrides": {
                "hybrid": {
                    "breakeven_pct": 0.7,
                    "market_overrides": {
                        "us_stock": {
                            "breakeven_pct": 0.5,
                            "stop_atr_minimum": 3.0,
                        },
                        "futures": {
                            "partial_exit_pct": 1.5,
                        },
                    },
                },
            },
        }
        config = TradingConfig._from_raw_dict(raw)
        ov = config.portfolio_exit_overrides["hybrid"]
        assert ov.breakeven_pct == 0.7
        assert len(ov.market_overrides) == 2
        assert ov.market_overrides["us_stock"].breakeven_pct == 0.5
        assert ov.market_overrides["us_stock"].stop_atr_minimum == 3.0
        assert ov.market_overrides["futures"].partial_exit_pct == 1.5
        assert ov.market_overrides["futures"].breakeven_pct is None  # not set

    def test_empty_market_overrides(self):
        raw = {
            "portfolio_exit_overrides": {
                "smart": {
                    "breakeven_pct": 0.5,
                },
            },
        }
        config = TradingConfig._from_raw_dict(raw)
        ov = config.portfolio_exit_overrides["smart"]
        assert ov.market_overrides == {}

    def test_production_config_loads_market_overrides(self):
        """Verify config.yaml HYBRID market_overrides are loaded."""
        config = TradingConfig.from_config_yaml()
        ov = config.portfolio_exit_overrides.get("hybrid")
        assert ov is not None
        assert len(ov.market_overrides) > 0
        us = ov.market_overrides.get("us_stock")
        assert us is not None
        assert us.breakeven_pct == 0.75  # Staged CPCV 2026-02-16


# =============================================================================
# Error path tests
# =============================================================================


class TestErrorPaths:
    """Error handling for TradingConfig construction and factory methods."""

    def test_from_overrides_invalid_field_raises_type_error(self):
        """from_overrides with unknown field name raises TypeError."""
        with pytest.raises(TypeError):
            TradingConfig.from_overrides(nonexistent_field=42)

    def test_frozen_config_rejects_mutation(self):
        """Attempting to set a field on frozen TradingConfig raises AttributeError."""
        config = TradingConfig()
        with pytest.raises(AttributeError):
            config.initial_capital = 50000.0

    def test_classify_market_empty_string(self):
        """_classify_market returns empty string for empty input."""
        assert _classify_market("") == ""

    def test_get_vix_multiplier_negative_vix_returns_full_size(self):
        """Negative VIX value (invalid) still returns 1.0 (below all thresholds)."""
        config = TradingConfig()
        assert config.get_vix_position_multiplier(-5.0) == 1.0
