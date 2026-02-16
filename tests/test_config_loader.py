"""
Tests for src/config/loader.py — Config class property access and defaults.

Covers:
1. Every @property on Config returns the correct dataclass type with empty config
2. Every .get() fallback default matches the expected value
3. Override behavior: YAML values win over defaults
4. Validation: invalid values, missing file handling
"""

import tempfile
from pathlib import Path

import pytest
import yaml

from src.config.dataclasses import (
    ApiConfig,
    BacktestConfig,
    CarverConfig,
    CfdConfig,
    CircuitBreakerConfig,
    ConstantsConfig,
    CooldownConfig,
    CryptoConfig,
    CurrencyConfig,
    DaemonConfig,
    DataSourceConfig,
    DefaultsConfig,
    EntryConfig,
    ExcludedSymbolsConfig,
    ExitConfig,
    ForexConfig,
    FuturesConfig,
    HybridCryptoConfig,
    HybridStockConfig,
    IBLiveV4Config,
    IndicatorsConfig,
    LoggingConfig,
    MarketHoursConfig,
    MarketPriorityConfig,
    MaxConfig,
    OvernightHoldingConfig,
    ParquetCacheConfig,
    PositionConfig,
    RegimeConfig,
    RiskConfig,
    ScoreThresholdsConfig,
    ScoringConfig,
    SectorLimitsConfig,
    SignalAwareTrailingConfig,
    SignalAwareTrailingV2Config,
    SignalThresholdsConfig,
    SmartConfig,
    TelegramConfig,
    TimingConfig,
    VixThresholdsConfig,
)
from src.config.exceptions import ConfigValidationError
from src.config.loader import Config


# ---------------------------------------------------------------------------
# Helper: build a Config from a raw dict without touching the filesystem
# ---------------------------------------------------------------------------
def _config_from_dict(raw: dict) -> Config:
    """Create a Config instance backed by an in-memory dict.

    Bypasses file I/O and validation so we can test property defaults directly.
    """
    cfg = object.__new__(Config)
    cfg._raw = raw
    cfg._loaded = True
    cfg._strict = False
    cfg.config_path = Path("(in-memory)")
    return cfg


# ===========================================================================
# TestConfigEmptyDict: every property works with empty config
# ===========================================================================
class TestConfigEmptyDict:
    """Accessing any property on Config({}) must not crash and must
    return the correct dataclass type."""

    cfg = _config_from_dict({})

    def test_positions_type(self):
        assert isinstance(self.cfg.positions, PositionConfig)

    def test_exit_type(self):
        assert isinstance(self.cfg.exit, ExitConfig)

    def test_sector_limits_type(self):
        assert isinstance(self.cfg.sector_limits, SectorLimitsConfig)

    def test_timing_type(self):
        assert isinstance(self.cfg.timing, TimingConfig)

    def test_constants_type(self):
        assert isinstance(self.cfg.constants, ConstantsConfig)

    def test_risk_type(self):
        assert isinstance(self.cfg.risk, RiskConfig)

    def test_market_hours_type(self):
        assert isinstance(self.cfg.market_hours, MarketHoursConfig)

    def test_paths_type(self):
        from src.config.dataclasses import PathsConfig

        assert isinstance(self.cfg.paths, PathsConfig)

    def test_vix_thresholds_type(self):
        assert isinstance(self.cfg.vix_thresholds, VixThresholdsConfig)

    def test_circuit_breakers_type(self):
        assert isinstance(self.cfg.circuit_breakers, CircuitBreakerConfig)

    def test_indicators_type(self):
        assert isinstance(self.cfg.indicators, IndicatorsConfig)

    def test_scoring_type(self):
        assert isinstance(self.cfg.scoring, ScoringConfig)

    def test_regime_type(self):
        assert isinstance(self.cfg.regime, RegimeConfig)

    def test_telegram_type(self):
        assert isinstance(self.cfg.telegram, TelegramConfig)

    def test_daemon_type(self):
        assert isinstance(self.cfg.daemon, DaemonConfig)

    def test_logging_type(self):
        assert isinstance(self.cfg.logging, LoggingConfig)

    def test_data_source_type(self):
        assert isinstance(self.cfg.data_source, DataSourceConfig)

    def test_ib_live_v4_type(self):
        assert isinstance(self.cfg.ib_live_v4, IBLiveV4Config)

    def test_overnight_holding_type(self):
        assert isinstance(self.cfg.overnight_holding, OvernightHoldingConfig)

    def test_smart_type(self):
        assert isinstance(self.cfg.smart, SmartConfig)

    def test_carver_type(self):
        assert isinstance(self.cfg.carver, CarverConfig)

    def test_max_portfolio_type(self):
        assert isinstance(self.cfg.max_portfolio, MaxConfig)

    def test_cooldown_type(self):
        assert isinstance(self.cfg.cooldown, CooldownConfig)

    def test_crypto_type(self):
        assert isinstance(self.cfg.crypto, CryptoConfig)

    def test_score_thresholds_type(self):
        assert isinstance(self.cfg.score_thresholds, ScoreThresholdsConfig)

    def test_hybrid_crypto_type(self):
        assert isinstance(self.cfg.hybrid_crypto, HybridCryptoConfig)

    def test_hybrid_stock_type(self):
        assert isinstance(self.cfg.hybrid_stock, HybridStockConfig)

    def test_signal_thresholds_type(self):
        assert isinstance(self.cfg.signal_thresholds, SignalThresholdsConfig)

    def test_currency_type(self):
        assert isinstance(self.cfg.currency, CurrencyConfig)

    def test_futures_type(self):
        assert isinstance(self.cfg.futures, FuturesConfig)

    def test_forex_type(self):
        assert isinstance(self.cfg.forex, ForexConfig)

    def test_cfd_type(self):
        assert isinstance(self.cfg.cfd, CfdConfig)

    def test_api_type(self):
        assert isinstance(self.cfg.api, ApiConfig)

    def test_entry_type(self):
        assert isinstance(self.cfg.entry, EntryConfig)

    def test_market_priority_type(self):
        assert isinstance(self.cfg.market_priority, MarketPriorityConfig)

    def test_excluded_symbols_type(self):
        assert isinstance(self.cfg.excluded_symbols, ExcludedSymbolsConfig)

    def test_signal_aware_trailing_type(self):
        assert isinstance(self.cfg.signal_aware_trailing, SignalAwareTrailingConfig)

    def test_signal_aware_trailing_v2_type(self):
        assert isinstance(
            self.cfg.signal_aware_trailing_v2, SignalAwareTrailingV2Config
        )

    def test_parquet_cache_type(self):
        assert isinstance(self.cfg.parquet_cache, ParquetCacheConfig)

    def test_backtest_type(self):
        assert isinstance(self.cfg.backtest, BacktestConfig)

    def test_defaults_type(self):
        assert isinstance(self.cfg.defaults, DefaultsConfig)

    def test_leveraged_etfs_type(self):
        result = self.cfg.leveraged_etfs
        assert isinstance(result, list)
        assert "SOXL" in result

    def test_min_risk_reward_type(self):
        assert isinstance(self.cfg.min_risk_reward, float)

    def test_min_efficiency_ratio_type(self):
        assert isinstance(self.cfg.min_efficiency_ratio, float)

    def test_is_loaded(self):
        assert self.cfg.is_loaded is True

    def test_default_initial_capital_type(self):
        assert isinstance(self.cfg.default_initial_capital, float)

    def test_sector_move_threshold_type(self):
        assert isinstance(self.cfg.sector_move_threshold, float)

    def test_logging_decisions_max_size_mb_type(self):
        assert isinstance(self.cfg.logging_decisions_max_size_mb, int)

    def test_logging_decisions_backups_type(self):
        assert isinstance(self.cfg.logging_decisions_backups, int)


# ===========================================================================
# TestConfigDefaults: specific default values match expected config.yaml
# ===========================================================================
class TestConfigDefaults:
    """Verify the .get() fallback defaults in loader.py are correct.

    These are the values that matter when config.yaml is missing a key.
    Historically, mismatched defaults have caused production bugs.
    """

    cfg = _config_from_dict({})

    # -- Positions -----------------------------------------------------------
    def test_positions_max_total(self):
        assert self.cfg.positions.max_total == 10

    def test_positions_max_stocks(self):
        assert self.cfg.positions.max_stocks == 9

    def test_positions_max_crypto(self):
        assert self.cfg.positions.max_crypto == 0

    def test_positions_max_position_pct(self):
        assert self.cfg.positions.max_position_pct == 0.20

    def test_positions_max_us_stocks(self):
        assert self.cfg.positions.max_us_stocks == 2

    def test_positions_max_international(self):
        assert self.cfg.positions.max_international == 7

    def test_positions_max_futures(self):
        assert self.cfg.positions.max_futures == 4

    def test_positions_max_forex(self):
        assert self.cfg.positions.max_forex == 3

    def test_positions_max_cfds(self):
        assert self.cfg.positions.max_cfds == 3

    def test_positions_min_position_value(self):
        assert self.cfg.positions.min_position_value == 200.0

    # -- Exit ----------------------------------------------------------------
    def test_exit_breakeven_pct(self):
        """CPCV 2026-02-13: converged to 1.0 (majority consensus)."""
        assert self.cfg.exit.breakeven_pct == 1.0

    def test_exit_trailing_stop_stock(self):
        """CPCV 2026-02-13: converged to 2.0 (SMART/CARVER/MAX consensus)."""
        assert self.cfg.exit.trailing_stop.stock == 2.0

    def test_exit_trailing_stop_crypto(self):
        """CPCV 2026-02-13: converged to 2.0 (4/5 portfolios: CON/CARVER/HYBRID/MAX)."""
        assert self.cfg.exit.trailing_stop.crypto == 2.0

    def test_exit_trailing_stop_leveraged(self):
        """Was 2.5 in some versions, config.yaml says 3.0."""
        assert self.cfg.exit.trailing_stop.leveraged == 3.0

    def test_exit_breakeven_buffer_multiplier(self):
        assert self.cfg.exit.breakeven_buffer_multiplier == 1.2

    def test_exit_breakeven_ceiling_pct(self):
        assert self.cfg.exit.breakeven_ceiling_pct == 2.0

    # -- Risk ----------------------------------------------------------------
    def test_risk_daily_loss_limit_pct(self):
        assert self.cfg.risk.daily_loss_limit_pct == -3.0

    def test_risk_emergency_drawdown_pct(self):
        assert self.cfg.risk.emergency_drawdown_pct == 10.0

    def test_risk_correlation_threshold_stock(self):
        assert self.cfg.risk.correlation_threshold_stock == 0.70

    def test_risk_cooling_period_seconds(self):
        assert self.cfg.risk.cooling_period_seconds == 7200

    # -- Entry ---------------------------------------------------------------
    def test_min_risk_reward_default(self):
        """Was 1.1 historically, config.yaml says 1.2."""
        assert self.cfg.min_risk_reward == 1.2

    def test_min_efficiency_ratio_default(self):
        """Was 0.12 historically, config.yaml says 0.2."""
        assert self.cfg.min_efficiency_ratio == 0.2

    # -- Timing --------------------------------------------------------------
    def test_timing_scan_interval_seconds(self):
        assert self.cfg.timing.scan_interval_seconds == 60

    def test_timing_cooldown_minutes(self):
        assert self.cfg.timing.cooldown_minutes == 30

    def test_timing_file_lock_timeout(self):
        assert self.cfg.timing.file_lock_timeout == 10

    def test_timing_correlation_cache_seconds(self):
        assert self.cfg.timing.correlation_cache_seconds == 600

    # -- Sector limits -------------------------------------------------------
    def test_sector_limits_max_quantum(self):
        """Was 2 in early versions, config.yaml says 0 (disabled)."""
        assert self.cfg.sector_limits.max_quantum == 0

    # -- Circuit breakers ----------------------------------------------------
    def test_circuit_breakers_daily_loss_pct(self):
        assert self.cfg.circuit_breakers.daily_loss_pct == 2.0

    def test_circuit_breakers_weekly_loss_pct(self):
        assert self.cfg.circuit_breakers.weekly_loss_pct == 5.0

    def test_circuit_breakers_vix_halt_level(self):
        assert self.cfg.circuit_breakers.vix_halt_level == 35.0

    def test_circuit_breakers_portfolio_heat_max_pct(self):
        assert self.cfg.circuit_breakers.portfolio_heat_max_pct == 6.0

    # -- Cooldown ------------------------------------------------------------
    def test_cooldown_loss_window_hours(self):
        assert self.cfg.cooldown.loss_window_hours == 4.0

    def test_cooldown_min_loss_dollars(self):
        assert self.cfg.cooldown.min_loss_dollars == -3.0

    def test_cooldown_consecutive_losses_threshold(self):
        assert self.cfg.cooldown.consecutive_losses_threshold == 3

    # -- Crypto --------------------------------------------------------------
    def test_crypto_correlation_threshold(self):
        assert self.cfg.crypto.correlation_threshold == 0.90

    def test_crypto_max_hold_hours(self):
        assert self.cfg.crypto.max_hold_hours == 24

    def test_crypto_filters_min_score(self):
        assert self.cfg.crypto.filters.min_score == 55

    # -- VIX thresholds ------------------------------------------------------
    def test_vix_thresholds_ascending(self):
        v = self.cfg.vix_thresholds
        assert v.low < v.moderate < v.elevated < v.high < v.panic

    def test_vix_rr_thresholds(self):
        v = self.cfg.vix_thresholds
        assert v.rr_low == 15.0
        assert v.rr_high == 25.0

    # -- Daemon --------------------------------------------------------------
    def test_daemon_heartbeat_timeout(self):
        """Was 120 in early versions, config.yaml says 360."""
        assert self.cfg.daemon.heartbeat_timeout_seconds == 360

    def test_daemon_scan_interval(self):
        assert self.cfg.daemon.scan_interval_seconds == 300

    # -- IB Live V4 ----------------------------------------------------------
    def test_ib_live_v4_client_id(self):
        assert self.cfg.ib_live_v4.client_id == 10

    def test_ib_live_v4_portfolio(self):
        assert self.cfg.ib_live_v4.portfolio == "CARVER"

    def test_ib_live_v4_virtual_initial_capital(self):
        assert self.cfg.ib_live_v4.virtual_initial_capital == 10000.0

    # -- Futures / Forex / CFD -----------------------------------------------
    def test_futures_mode(self):
        assert self.cfg.futures.mode == "paper"

    def test_futures_met_margin(self):
        assert self.cfg.futures.met.margin_per_contract == 500.0

    def test_forex_commission_bps(self):
        assert self.cfg.forex.commission_bps == 0.20

    def test_cfd_margin_buffer(self):
        assert self.cfg.cfd.margin_buffer == 1.2

    def test_cfd_max_notional_pct(self):
        assert self.cfg.cfd.max_notional_pct == 100.0

    # -- Defaults convenience properties ------------------------------------
    def test_default_initial_capital(self):
        assert self.cfg.default_initial_capital == 10000.0

    def test_sector_move_threshold(self):
        assert self.cfg.sector_move_threshold == 1.5

    def test_logging_decisions_max_size_mb(self):
        assert self.cfg.logging_decisions_max_size_mb == 10

    def test_logging_decisions_backups(self):
        assert self.cfg.logging_decisions_backups == 3

    # -- Signal aware trailing -----------------------------------------------
    def test_signal_aware_trailing_v1_disabled(self):
        assert self.cfg.signal_aware_trailing.enabled is False

    def test_signal_aware_trailing_v2_enabled(self):
        assert self.cfg.signal_aware_trailing_v2.enabled is True

    def test_signal_aware_trailing_v2_portfolios(self):
        assert self.cfg.signal_aware_trailing_v2.portfolios == [
            "hybrid",
            "smart",
            "carver",
        ]

    # -- Market priority -----------------------------------------------------
    def test_market_priority_order(self):
        assert self.cfg.market_priority.order == [
            "international",
            "leveraged",
            "crypto",
            "us_stocks",
        ]

    # -- Excluded symbols ----------------------------------------------------
    def test_excluded_quantum(self):
        assert "IONQ" in self.cfg.excluded_symbols.quantum

    def test_excluded_crypto(self):
        assert "DOGE-USD" in self.cfg.excluded_symbols.crypto


# ===========================================================================
# TestConfigOverrides: YAML values beat defaults
# ===========================================================================
class TestConfigOverrides:
    """When the YAML dict has values, they must win over the .get() defaults."""

    def test_positions_override(self):
        cfg = _config_from_dict({"positions": {"max_total": 15, "max_crypto": 6}})
        assert cfg.positions.max_total == 15
        assert cfg.positions.max_crypto == 6
        # Non-overridden fields keep their defaults
        assert cfg.positions.max_stocks == 9

    def test_exit_trailing_stop_override(self):
        cfg = _config_from_dict(
            {"exit": {"trailing_stop": {"stock": 3.5, "crypto": 2.5, "leveraged": 4.0}}}
        )
        assert cfg.exit.trailing_stop.stock == 3.5
        assert cfg.exit.trailing_stop.crypto == 2.5
        assert cfg.exit.trailing_stop.leveraged == 4.0

    def test_exit_breakeven_pct_override(self):
        cfg = _config_from_dict({"exit": {"breakeven_pct": 0.75}})
        assert cfg.exit.breakeven_pct == 0.75

    def test_risk_override(self):
        cfg = _config_from_dict(
            {"risk": {"daily_loss_limit_pct": -5.0, "emergency_drawdown_pct": 15.0}}
        )
        assert cfg.risk.daily_loss_limit_pct == -5.0
        assert cfg.risk.emergency_drawdown_pct == 15.0

    def test_min_risk_reward_override(self):
        cfg = _config_from_dict({"entry": {"min_risk_reward": 1.5}})
        assert cfg.min_risk_reward == 1.5

    def test_timing_override(self):
        cfg = _config_from_dict(
            {"timing": {"scan_interval_seconds": 120, "file_lock_timeout": 20}}
        )
        assert cfg.timing.scan_interval_seconds == 120
        assert cfg.timing.file_lock_timeout == 20
        # Non-overridden keeps default
        assert cfg.timing.cooldown_minutes == 30

    def test_circuit_breaker_override(self):
        cfg = _config_from_dict(
            {"circuit_breakers": {"daily_loss_pct": 3.0, "vix_halt_level": 40.0}}
        )
        assert cfg.circuit_breakers.daily_loss_pct == 3.0
        assert cfg.circuit_breakers.vix_halt_level == 40.0

    def test_cooldown_override(self):
        cfg = _config_from_dict(
            {"cooldown": {"loss_window_hours": 8.0, "cooldown_duration_minutes": 60}}
        )
        assert cfg.cooldown.loss_window_hours == 8.0
        assert cfg.cooldown.cooldown_duration_minutes == 60

    def test_smart_override(self):
        cfg = _config_from_dict(
            {"smart": {"partial_exit_pct": 2.5, "max_hold_hours": 72}}
        )
        assert cfg.smart.partial_exit_pct == 2.5
        assert cfg.smart.max_hold_hours == 72

    def test_carver_override(self):
        cfg = _config_from_dict(
            {"carver": {"atr_risk_pct": 0.5, "kelly_max_fraction": 0.03}}
        )
        assert cfg.carver.atr_risk_pct == 0.5
        assert cfg.carver.kelly_max_fraction == 0.03

    def test_max_portfolio_override(self):
        cfg = _config_from_dict(
            {
                "max": {
                    "entry": {"crypto": {"min_score": 60}},
                    "trailing": {"crypto": 3.0},
                    "time_exits": {"crypto_max_hold_hours": 12},
                }
            }
        )
        assert cfg.max_portfolio.entry_crypto.min_score == 60
        assert cfg.max_portfolio.trailing.crypto == 3.0
        assert cfg.max_portfolio.time_exits.crypto_max_hold_hours == 12

    def test_vix_thresholds_override(self):
        cfg = _config_from_dict({"vix_thresholds": {"low": 10.0, "panic": 40.0}})
        assert cfg.vix_thresholds.low == 10.0
        assert cfg.vix_thresholds.panic == 40.0

    def test_crypto_override(self):
        cfg = _config_from_dict(
            {"crypto": {"correlation_threshold": 0.85, "filters": {"min_score": 60}}}
        )
        assert cfg.crypto.correlation_threshold == 0.85
        assert cfg.crypto.filters.min_score == 60

    def test_futures_override(self):
        cfg = _config_from_dict(
            {"futures": {"mode": "live", "met": {"margin_per_contract": 600.0}}}
        )
        assert cfg.futures.mode == "live"
        assert cfg.futures.met.margin_per_contract == 600.0

    def test_forex_override(self):
        cfg = _config_from_dict(
            {"forex": {"commission_bps": 0.30, "max_hold_hours": 24}}
        )
        assert cfg.forex.commission_bps == 0.30
        assert cfg.forex.max_hold_hours == 24

    def test_cfd_override(self):
        cfg = _config_from_dict(
            {"cfd": {"margin_buffer": 1.5, "max_notional_pct": 80.0}}
        )
        assert cfg.cfd.margin_buffer == 1.5
        assert cfg.cfd.max_notional_pct == 80.0

    def test_leveraged_etfs_override(self):
        cfg = _config_from_dict({"leveraged_etfs": ["TQQQ", "SQQQ"]})
        assert cfg.leveraged_etfs == ["TQQQ", "SQQQ"]

    def test_excluded_symbols_override(self):
        cfg = _config_from_dict(
            {"excluded_symbols": {"quantum": ["IONQ"], "crypto": []}}
        )
        assert cfg.excluded_symbols.quantum == ["IONQ"]
        assert cfg.excluded_symbols.crypto == []

    def test_hybrid_crypto_override(self):
        cfg = _config_from_dict(
            {"entry": {"hybrid_crypto": {"min_score": 55, "rr_high_vol": 2.5}}}
        )
        assert cfg.hybrid_crypto.min_score == 55
        assert cfg.hybrid_crypto.rr_high_vol == 2.5

    def test_hybrid_stock_override(self):
        cfg = _config_from_dict(
            {"entry": {"hybrid_stock": {"min_score": 50, "rr_low_vol": 1.5}}}
        )
        assert cfg.hybrid_stock.min_score == 50
        assert cfg.hybrid_stock.rr_low_vol == 1.5

    def test_currency_override(self):
        cfg = _config_from_dict({"currency": {"rates": {".T": 0.007, ".L": 0.013}}})
        assert cfg.currency.rates[".T"] == 0.007
        assert cfg.currency.rates[".L"] == 0.013

    def test_ib_live_v4_override(self):
        cfg = _config_from_dict({"ib_live_v4": {"portfolio": "SMART", "client_id": 20}})
        assert cfg.ib_live_v4.portfolio == "SMART"
        assert cfg.ib_live_v4.client_id == 20

    def test_parquet_cache_override(self):
        cfg = _config_from_dict(
            {"parquet_cache": {"enabled": False, "staleness": {"intraday": 600}}}
        )
        assert cfg.parquet_cache.enabled is False
        assert cfg.parquet_cache.staleness.intraday == 600


# ===========================================================================
# TestConfigMethods: non-property methods
# ===========================================================================
class TestConfigMethods:
    """Test get_entry_threshold, get_sector_proxy, get_commission_config."""

    def test_get_entry_threshold_default(self):
        cfg = _config_from_dict({})
        quality, score = cfg.get_entry_threshold("conservative")
        assert quality == "GOOD"
        assert score == 45  # Staged CPCV 2026-02-16

    def test_get_entry_threshold_override(self):
        cfg = _config_from_dict(
            {"entry": {"conservative": {"min_quality": "GOOD", "min_score": 40}}}
        )
        quality, score = cfg.get_entry_threshold("conservative")
        assert quality == "GOOD"
        assert score == 40

    def test_get_entry_threshold_unknown_portfolio(self):
        cfg = _config_from_dict({})
        quality, score = cfg.get_entry_threshold("nonexistent")
        assert quality == "GOOD"
        assert score == 45  # Staged CPCV 2026-02-16: default fallback

    def test_get_sector_proxy_default(self):
        cfg = _config_from_dict({})
        assert cfg.get_sector_proxy("AAPL") == "SPY"

    def test_get_sector_proxy_with_mapping(self):
        cfg = _config_from_dict(
            {"sector_regime_proxy": {"IONQ": "SOXX", "default": "SPY"}}
        )
        assert cfg.get_sector_proxy("IONQ") == "SOXX"
        assert cfg.get_sector_proxy("AAPL") == "SPY"

    def test_sector_regime_proxies_default(self):
        cfg = _config_from_dict({})
        assert cfg.sector_regime_proxies == {"default": "SPY"}

    def test_get_commission_config_empty(self):
        cfg = _config_from_dict({})
        cr = cfg.get_commission_config("stock")
        assert cr.rate_pct is None
        assert cr.per_share is None
        assert cr.min_usd == 1.0
        assert cr.spread_pct == 0.0

    def test_get_commission_config_with_data(self):
        cfg = _config_from_dict(
            {"commissions": {"stock": {"per_share": 0.005, "min_usd": 1.50}}}
        )
        cr = cfg.get_commission_config("stock")
        assert cr.per_share == 0.005
        assert cr.min_usd == 1.50


# ===========================================================================
# TestConfigFileLoading: actual file I/O behavior
# ===========================================================================
class TestConfigFileLoading:
    """Test Config with real YAML files on disk."""

    def test_load_from_valid_yaml(self):
        minimal = {
            "positions": {"max_total": 10, "max_stocks": 9, "max_crypto": 4},
            "exit": {"breakeven_pct": 1.0},
            "timing": {
                "scan_interval_seconds": 60,
                "cooldown_minutes": 30,
                "price_cache_seconds": 30,
            },
        }
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            yaml.dump(minimal, f)
            f.flush()
            cfg = Config(Path(f.name))
        assert cfg.is_loaded is True
        assert cfg.positions.max_total == 10

    def test_missing_file_lenient(self):
        """Lenient mode (default): missing file falls back to defaults."""
        cfg = Config(Path("/nonexistent/config.yaml"), strict=False)
        assert cfg.is_loaded is False
        # Properties still return valid defaults
        assert cfg.positions.max_total == 10

    def test_missing_file_strict(self):
        """Strict mode: missing file raises ConfigValidationError."""
        with pytest.raises(ConfigValidationError, match="not found"):
            Config(Path("/nonexistent/config.yaml"), strict=True)

    def test_invalid_yaml_lenient(self):
        """Lenient mode: invalid YAML falls back to defaults."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write("{{{{invalid yaml")
            f.flush()
            cfg = Config(Path(f.name))
        assert cfg.is_loaded is False
        assert cfg.positions.max_total == 10

    def test_invalid_yaml_strict(self):
        """Strict mode: invalid YAML raises ConfigValidationError."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write("{{{{invalid yaml")
            f.flush()
            with pytest.raises(ConfigValidationError, match="parse error"):
                Config(Path(f.name), strict=True)

    def test_non_dict_yaml_strict(self):
        """Strict mode: YAML list instead of dict raises error."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            yaml.dump([1, 2, 3], f)
            f.flush()
            with pytest.raises(ConfigValidationError, match="must be a dict"):
                Config(Path(f.name), strict=True)


# ===========================================================================
# TestConfigValidation: validate_config catches bad values
# ===========================================================================
class TestConfigValidation:
    """Validation catches type errors and range violations."""

    def test_validation_catches_zero_scan_interval(self):
        bad = {"timing": {"scan_interval_seconds": 0}}
        with pytest.raises(ConfigValidationError, match="scan_interval_seconds"):
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".yaml", delete=False
            ) as f:
                yaml.dump(bad, f)
                f.flush()
                Config(Path(f.name), strict=True)

    def test_validation_catches_string_atr_period(self):
        bad = {"indicators": {"atr_period": "fourteen"}}
        with pytest.raises(ConfigValidationError, match="atr_period"):
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".yaml", delete=False
            ) as f:
                yaml.dump(bad, f)
                f.flush()
                Config(Path(f.name), strict=True)

    def test_validation_catches_out_of_range_position_pct(self):
        bad = {"positions": {"max_position_pct": 1.5}}
        with pytest.raises(ConfigValidationError, match="max_position_pct"):
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".yaml", delete=False
            ) as f:
                yaml.dump(bad, f)
                f.flush()
                Config(Path(f.name), strict=True)

    def test_validation_catches_positive_daily_loss(self):
        bad = {"risk": {"daily_loss_limit_pct": 3.0}}
        with pytest.raises(ConfigValidationError, match="daily_loss_limit_pct"):
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".yaml", delete=False
            ) as f:
                yaml.dump(bad, f)
                f.flush()
                Config(Path(f.name), strict=True)

    def test_validation_catches_invalid_data_source_primary(self):
        bad = {"data_source": {"primary": "invalid"}}
        with pytest.raises(ConfigValidationError, match="data_source.primary"):
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".yaml", delete=False
            ) as f:
                yaml.dump(bad, f)
                f.flush()
                Config(Path(f.name), strict=True)

    def test_validation_catches_vix_wrong_order(self):
        bad = {
            "vix_thresholds": {
                "low": 35.0,
                "moderate": 30.0,
                "elevated": 25.0,
                "high": 20.0,
                "panic": 15.0,
            }
        }
        with pytest.raises(ConfigValidationError, match="ascending order"):
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".yaml", delete=False
            ) as f:
                yaml.dump(bad, f)
                f.flush()
                Config(Path(f.name), strict=True)

    def test_validation_passes_with_empty_config(self):
        """Empty config should pass validation (all defaults are valid)."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            yaml.dump({}, f)
            f.flush()
            cfg = Config(Path(f.name), strict=True)
        assert cfg.is_loaded is True


# ===========================================================================
# TestConfigAdaptiveAtr: nested exit.adaptive_atr defaults
# ===========================================================================
class TestConfigAdaptiveAtr:
    """Adaptive ATR is deeply nested under exit.trailing_stop.adaptive."""

    cfg = _config_from_dict({})

    def test_adaptive_atr_enabled(self):
        assert self.cfg.exit.adaptive_atr.enabled is True

    def test_adaptive_atr_recent_window(self):
        assert self.cfg.exit.adaptive_atr.recent_window == 5

    def test_adaptive_atr_historical_window(self):
        assert self.cfg.exit.adaptive_atr.historical_window == 20

    def test_adaptive_atr_high_vol_ratio(self):
        assert self.cfg.exit.adaptive_atr.high_vol_ratio == 1.5

    def test_adaptive_atr_override(self):
        cfg = _config_from_dict(
            {"exit": {"trailing_stop": {"adaptive": {"recent_window": 10}}}}
        )
        assert cfg.exit.adaptive_atr.recent_window == 10
        # Non-overridden keeps default
        assert cfg.exit.adaptive_atr.historical_window == 20
