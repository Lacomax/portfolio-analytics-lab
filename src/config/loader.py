"""
Config class: loads and provides typed access to config.yaml settings.
"""

import logging
from pathlib import Path
from typing import Any

import yaml

from .dataclasses import (
    AdaptiveAtrConfig,
    ApiConfig,
    AutoBlacklistConfig,
    BacktestConfig,
    BacktestDecisionLoggingConfig,
    BacktestMonteCarloConfig,
    BacktestSlippageConfig,
    BacktestWalkForwardConfig,
    CarverConfig,
    CfdConfig,
    CircuitBreakerConfig,
    CommissionRates,
    ConstantsConfig,
    CooldownConfig,
    CryptoConfig,
    CryptoFiltersConfig,
    CurrencyConfig,
    DaemonConfig,
    DataSourceConfig,
    DefaultsConfig,
    EntryConfig,
    EntryPortfolioConfig,
    ExcludedSymbolsConfig,
    ExitConfig,
    ForexConfig,
    FuturesConfig,
    HybridCryptoConfig,
    HybridStockConfig,
    IBDataSourceConfig,
    IBExecutorConfig,
    IBKRConfig,
    IBLiveV4Config,
    IndicatorsConfig,
    LoggingConfig,
    MarketExitOverrides,
    MarketHoursConfig,
    MarketPriorityConfig,
    MaxBreakevenConfig,
    MaxConfig,
    MaxEntryAssetConfig,
    MaxPartialExitConfig,
    MaxSizingConfig,
    MaxTieredAssetConfig,
    MaxTieredConfig,
    MaxTimeExitsConfig,
    MaxTrailingConfig,
    MetFuturesConfig,
    OvernightCryptoConfig,
    OvernightFinancingConfig,
    OvernightFlatPositionConfig,
    OvernightHoldingConfig,
    OvernightLossVolatilityConfig,
    OvernightProtectiveConfig,
    OvernightStockConfig,
    ParquetCacheConfig,
    ParquetRetentionConfig,
    ParquetStalenessConfig,
    PathsConfig,
    PortfolioExitOverrides,
    PositionConfig,
    RateLimitConfig,
    RegimeConfig,
    RiskConfig,
    ScanMarkets,
    ScoreThresholdsConfig,
    ScoringConfig,
    ScoringWeightsConfig,
    SectorLimitsConfig,
    SignalAwareTrailingConfig,
    SignalAwareTrailingV2Config,
    SignalThresholdsConfig,
    SmartConfig,
    TelegramConfig,
    TimingConfig,
    TrailingStopConfig,
    USStocksEntryConfig,
    VixThresholdsConfig,
)
from .exceptions import ConfigValidationError
from .validation import validate_config

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).parent.parent.parent
CONFIG_FILE = PROJECT_ROOT / "config.yaml"


class Config:
    """
    Main configuration class with all trading bot settings.

    Loads settings from config.yaml with validation and type safety.
    If config file is missing or invalid, raises ConfigValidationError
    in strict mode, or logs a warning and uses defaults in lenient mode.

    Usage:
        config = Config()  # Load from default path
        config = Config(Path("custom_config.yaml"))  # Custom path

        # Access typed configuration
        max_pos = config.positions.max_total
        breakeven = config.exit.breakeven_pct
    """

    def __init__(self, config_path: Path | None = None, strict: bool = False):
        """
        Initialize configuration.

        Args:
            config_path: Path to config.yaml file. Defaults to PROJECT_ROOT/config.yaml
            strict: If True, raises ConfigValidationError on missing/invalid config.
                   If False (default), uses defaults and logs warnings.
        """
        self.config_path = config_path or CONFIG_FILE
        self._raw: dict[str, Any] = {}
        self._strict = strict
        self._loaded = False
        self._load()

    def _load(self) -> None:
        """Load and validate configuration from YAML file."""
        try:
            with self.config_path.open(encoding="utf-8") as f:
                self._raw = yaml.safe_load(f) or {}

            if not isinstance(self._raw, dict):
                raise ConfigValidationError(f"Config must be a dict, got {type(self._raw)}")

            # Fail-fast validation: type checking and range validation
            validate_config(self._raw)

            self._validate()
            self._loaded = True
            logger.info(f"Config loaded from {self.config_path}")

        except FileNotFoundError as e:
            msg = f"Config file not found: {self.config_path}"
            if self._strict:
                raise ConfigValidationError(msg) from e
            logger.warning(f"{msg} - using defaults")
            self._raw = {}

        except yaml.YAMLError as e:
            msg = f"Config parse error: {e}"
            if self._strict:
                raise ConfigValidationError(msg) from e
            logger.error(f"{msg} - using defaults")
            self._raw = {}

        except ConfigValidationError:
            raise

        except Exception as e:
            msg = f"Unexpected error loading config: {e}"
            if self._strict:
                raise ConfigValidationError(msg) from e
            logger.error(f"{msg} - using defaults")
            self._raw = {}

    def _validate(self) -> None:
        """Validate configuration values are within acceptable ranges."""
        errors = []
        warnings = []

        # Expected top-level sections (warn if missing, typo detection)
        expected_sections = {
            "positions",
            "exit",
            "timing",
            "sector_limits",
            "constants",
            "risk",
            "paths",
            "leveraged_etfs",
            "entry",
            "commissions",
            "logging",
            "defaults",
            "data_source",
            "smart",
            "carver",
            "cooldown",
            "crypto",
            "vix_thresholds",
            "signal_thresholds",
            "market_hours",
            "sector_regime_proxy",  # Sector regime proxy mappings
            "sector_regime",  # Multi-regime detection (auto-mapping for 408 symbols)
            "indicators",
            "regime",
            "telegram",
            "daemon",  # Core sections
            "scoring",  # Scoring weights for unified scorer
            "circuit_breakers",  # Unified risk protection system
            "ibkr_live",  # IBKR independent live trader config
            "signal_aware_trailing",  # Signal-aware trailing stop config (V1 - disabled)
            "signal_aware_trailing_v2",  # Signal-aware trailing V2 (hold if no opposing signal)
            "excluded_symbols",  # Symbols excluded from trading (quantum, poor performers)
            "multi_timeframe",  # Multi-timeframe confirmation settings
            # Advanced modules configuration
            "analytics",
            "api",
            "backtest",
            "allocator",
            "alpha_model",
            "correlation_analyzer",
            "breadth",
            "alerts",
            "signal_caching",
            "market_data_cache",
            "parquet_cache",  # 2026-02-08: Parquet-based historical data cache
            "market_priority",  # 2026-01-22: Market scanning order by performance
            "max",  # 2026-01-27: MAX portfolio with CPCV-optimized params
            "core_modules",  # 2026-01-27: Feature flag for src/core/ module integration
            "overnight_holding",  # 2026-01-31: Overnight holding strategy
            "ib_live_v4",  # 2026-02-06: IB Live V4 src/core-integrated trader
            "currency",  # 2026-02-08: Currency conversion rates for international stocks
            "futures",  # 2026-02-08: CME crypto futures (MET), v3.44.0: 11 contracts
            "forex",  # 2026-02-09: Forex spot pairs (EURUSD, GBPUSD, USDJPY, AUDUSD)
            "cfd",  # 2026-02-09: CFD index trading (10 global indices, v3.45.0)
            "portfolio_exit_overrides",  # 2026-02-13: Per-portfolio exit param overrides (v3.52.0)
            "scan_markets",  # 2026-02-18: Which markets to scan for signals (v3.59.0)
            "auto_blacklist",  # 2026-02-21: Per-symbol rolling performance filter
            "ib_executor",  # 2026-03-02: Unified IB executor integration (v3.103.0)
        }
        actual_sections = set(self._raw.keys())
        missing_sections = expected_sections - actual_sections
        unknown_sections = actual_sections - expected_sections

        if missing_sections:
            warnings.append(f"Missing config sections (using defaults): {missing_sections}")
        if unknown_sections:
            warnings.append(f"Unknown config sections (possible typos): {unknown_sections}")

        # Validate positions (always validate, not just when section exists)
        p = self._raw.get("positions", {})
        if p.get("max_total", 5) < 1:
            errors.append("positions.max_total must be >= 1")
        if p.get("max_position_pct", 0.2) <= 0 or p.get("max_position_pct", 0.2) > 1:
            errors.append("positions.max_position_pct must be between 0 and 1")

        # Validate exit settings (always validate)
        e = self._raw.get("exit", {})
        if e.get("breakeven_pct", 1.0) < 0:
            errors.append("exit.breakeven_pct must be >= 0")

        # Validate timing (always validate)
        t = self._raw.get("timing", {})
        if t.get("scan_interval_seconds", 60) < 10:
            errors.append("timing.scan_interval_seconds must be >= 10")

        # Log warnings for missing/unknown sections
        for w in warnings:
            logger.warning(w)

        if errors:
            error_msg = "Config validation errors:\n" + "\n".join(f"  - {e}" for e in errors)
            if self._strict:
                raise ConfigValidationError(error_msg)
            logger.warning(error_msg)

    @property
    def is_loaded(self) -> bool:
        """Returns True if config was successfully loaded from file."""
        return self._loaded

    @property
    def positions(self) -> PositionConfig:
        p = self._raw.get("positions", {})
        return PositionConfig(
            # 2026-01-31: Fixed defaults to match config.yaml
            max_total=p.get("max_total", 10),  # Was 5, config.yaml says 10
            max_stocks=p.get("max_stocks", 9),  # Was 3, config.yaml says 9
            max_crypto=p.get("max_crypto", 0),
            max_position_pct=p.get("max_position_pct", 0.15),
            max_us_stocks=p.get("max_us_stocks", 2),
            max_international=p.get("max_international", 7),
            max_crypto_weekend=p.get("max_crypto_weekend", 0),
            max_futures=p.get("max_futures", 4),
            max_forex=p.get("max_forex", 3),
            max_cfds=p.get("max_cfds", 3),
            min_position_value=p.get("min_position_value", 200.0),
            commission_threshold_pct=p.get("commission_threshold_pct", 1.5),
            min_profit_fee_ratio=p.get("min_profit_fee_ratio", 3.0),
            max_risk_at_stop_pct=p.get("max_risk_at_stop_pct", 5.0),
        )

    @property
    def exit(self) -> ExitConfig:
        e = self._raw.get("exit", {})
        ts = e.get("trailing_stop", {})
        aa = ts.get("adaptive", {})
        return ExitConfig(
            breakeven_pct=e.get("breakeven_pct", 1.0),
            # CPCV 2026-02-13 converged: globals updated to majority consensus
            trailing_stop=TrailingStopConfig(
                stock=ts.get("stock", 2.0),  # CPCV converged: SMART/CARVER/MAX=2.0
                crypto=ts.get("crypto", 2.0),  # CPCV 2026-02-13 rerun: 4/5 converge
                leveraged=ts.get("leveraged", 3.0),
            ),
            breakeven_buffer_multiplier=e.get("breakeven_buffer_multiplier", 1.2),
            breakeven_ceiling_pct=e.get("breakeven_ceiling_pct", 2.0),
            adaptive_atr=AdaptiveAtrConfig(
                enabled=aa.get("enabled", True),
                recent_window=aa.get("recent_window", 5),
                historical_window=aa.get("historical_window", 20),
                high_vol_ratio=aa.get("high_vol_ratio", 1.5),
                high_vol_adjustment=aa.get("high_vol_adjustment", 1.3),
                low_vol_ratio=aa.get("low_vol_ratio", 0.7),
                low_vol_adjustment=aa.get("low_vol_adjustment", 0.85),
            ),
        )

    @property
    def sector_limits(self) -> SectorLimitsConfig:
        s = self._raw.get("sector_limits", {})
        return SectorLimitsConfig(
            max_per_sector=s.get("max_per_sector", 2),
            # 2026-01-31: Fixed default to match config.yaml (quantum disabled per backtest)
            max_quantum=s.get("max_quantum", 0),  # Was 2, config.yaml says 0 (DISABLED)
            max_leveraged=s.get("max_leveraged", 1),
        )

    @property
    def timing(self) -> TimingConfig:
        t = self._raw.get("timing", {})
        return TimingConfig(
            scan_interval_seconds=t.get("scan_interval_seconds", 60),
            cooldown_minutes=t.get("cooldown_minutes", 30),
            price_cache_seconds=t.get("price_cache_seconds", 30),
            kill_switch_sleep_seconds=t.get("kill_switch_sleep_seconds", 30),
            emergency_halt_sleep_seconds=t.get("emergency_halt_sleep_seconds", 60),
            config_check_interval_seconds=t.get("config_check_interval_seconds", 300),
            # HIGH FIX: Include all fields from config.yaml
            file_lock_timeout=t.get("file_lock_timeout", 10),
            thread_timeout=t.get("thread_timeout", 10),
            correlation_cache_seconds=t.get("correlation_cache_seconds", 600),
        )

    @property
    def constants(self) -> ConstantsConfig:
        c = self._raw.get("constants", {})
        return ConstantsConfig(
            trading_days_per_year=c.get("trading_days_per_year", 252),
            # HIGH FIX: Include all fields from config.yaml
            min_shares=c.get("min_shares", 0.01),
            tick_size_default=c.get("tick_size_default", 0.01),
            tick_size_european=c.get("tick_size_european", 0.001),
            batch_timeout_seconds=c.get("batch_timeout_seconds", 180),
            health_check_interval_seconds=c.get("health_check_interval_seconds", 300),
        )

    @property
    def risk(self) -> RiskConfig:
        """B1, B2, B4 & B5: Risk management settings."""
        r = self._raw.get("risk", {})
        return RiskConfig(
            daily_loss_limit_pct=r.get("daily_loss_limit_pct", -3.0),
            emergency_drawdown_pct=r.get("emergency_drawdown_pct", 10.0),
            correlation_threshold_stock=r.get("correlation_threshold_stock", 0.70),
            cooling_consecutive_losses=r.get("cooling_consecutive_losses", 3),
            cooling_period_seconds=r.get("cooling_period_seconds", 7200),
            # 2026-01-31: Added missing fields from config.yaml
            min_correlation_data_points=r.get("min_correlation_data_points", 20),
            min_correlation_combined=r.get("min_correlation_combined", 10),
        )

    @property
    def market_hours(self) -> MarketHoursConfig:
        """Market hours and volatility window settings."""
        m = self._raw.get("market_hours", {})
        return MarketHoursConfig(
            us_open=m.get("us_open", "09:30"),
            us_close=m.get("us_close", "16:00"),
            avoid_opening_minutes=m.get("avoid_opening_minutes", 30),
            avoid_closing_minutes=m.get("avoid_closing_minutes", 30),
            eod_close_minutes=m.get("eod_close_minutes", 15),
            avoid_lunch_start=m.get("avoid_lunch_start", "12:00"),
            avoid_lunch_end=m.get("avoid_lunch_end", "13:00"),
            friday_early_close=m.get("friday_early_close", "14:00"),
        )

    @property
    def paths(self) -> PathsConfig:
        p = self._raw.get("paths", {})
        return PathsConfig(
            data_dir=PROJECT_ROOT / p.get("data_dir", "data"),
            logs_dir=PROJECT_ROOT / p.get("logs_dir", "logs"),
            state_file=PROJECT_ROOT / p.get("state_file", "data/paper_trading_v4.json"),
            signals_file=PROJECT_ROOT / p.get("signals_file", "data/v4_signals.json"),
            decisions_file=PROJECT_ROOT / p.get("decisions_file", "data/v4_decisions.jsonl"),
            heartbeat_file=PROJECT_ROOT / p.get("heartbeat_file", "data/heartbeat_v4.json"),
            watchlist_file=PROJECT_ROOT / p.get("watchlist_file", "data/validated_watchlist.json"),
            kill_switch_file=PROJECT_ROOT / p.get("kill_switch_file", "STOP_TRADING"),
        )

    @property
    def leveraged_etfs(self) -> list[str]:
        result: list[str] = self._raw.get(
            "leveraged_etfs",
            [
                "SOXL",
                "SOXS",
                "LABD",
                "LABU",
                "TZA",
                "TQQQ",
                "SQQQ",
                "UVXY",
                "BOIL",
                "JDST",
                "DUST",
            ],
        )
        return result

    def get_entry_threshold(self, portfolio: str) -> tuple[str, int]:
        e = self._raw.get("entry", {}).get(portfolio, {})
        return e.get("min_quality", "GOOD"), e.get("min_score", 45)

    @property
    def min_risk_reward(self) -> float:
        """Minimum Risk:Reward ratio for trade entry (>= 1.2)."""
        # 2026-01-31: Fixed default to match config.yaml (was 1.1, now 1.2)
        return float(self._raw.get("entry", {}).get("min_risk_reward", 1.2))

    @property
    def min_efficiency_ratio(self) -> float:
        """Minimum Efficiency Ratio for trade entry (Perry Kaufman).

        ER < 0.2 = choppy market, skip entry
        ER > 0.30 = strong trend, full size
        """
        # 2026-01-31: Fixed default to match config.yaml (was 0.12, now 0.2)
        return float(self._raw.get("entry", {}).get("min_efficiency_ratio", 0.2))

    def get_sector_proxy(self, symbol: str) -> str:
        """Get the sector regime proxy for a symbol.

        Each asset class follows its own market:
        - Quantum stocks -> SOXX (semiconductors)
        - Crypto-stocks -> BTC-USD
        - Biotech -> XBI
        - Gold miners -> GLD
        - Default -> SPY
        """
        proxies = self._raw.get("sector_regime_proxy", {})
        return str(proxies.get(symbol, proxies.get("default", "SPY")))

    @property
    def sector_regime_proxies(self) -> dict[str, str]:
        """Get the full sector regime proxy mapping."""
        result: dict[str, str] = self._raw.get("sector_regime_proxy", {"default": "SPY"})
        return result

    def get_commission_config(self, asset_type: str) -> CommissionRates:
        c = self._raw.get("commissions", {}).get(asset_type, {})
        return CommissionRates(
            rate_pct=c.get("rate_pct"),
            per_share=c.get("per_share"),
            min_usd=c.get("min_usd", 1.0),
            max_pct=c.get("max_pct"),
            spread_pct=c.get("spread_pct", 0.0),
            slippage_pct=c.get("slippage_pct", 0.0),
        )

    @property
    def logging_decisions_max_size_mb(self) -> int:
        return int(self._raw.get("logging", {}).get("decisions_max_size_mb", 10))

    @property
    def logging_decisions_backups(self) -> int:
        return int(self._raw.get("logging", {}).get("decisions_backups", 3))

    @property
    def default_initial_capital(self) -> float:
        return float(self._raw.get("defaults", {}).get("initial_capital", 10000.0))

    @property
    def sector_move_threshold(self) -> float:
        return float(self._raw.get("defaults", {}).get("sector_move_threshold", 1.5))

    @property
    def vix_thresholds(self) -> VixThresholdsConfig:
        """VIX-based position sizing thresholds."""
        v = self._raw.get("vix_thresholds", {})
        return VixThresholdsConfig(
            low=v.get("low", 15.0),
            moderate=v.get("moderate", 20.0),
            elevated=v.get("elevated", 25.0),
            high=v.get("high", 30.0),
            panic=v.get("panic", 35.0),
            rr_high=v.get("rr_high", 25.0),
            rr_low=v.get("rr_low", 15.0),
            elevated_position_mult=v.get("elevated_position_mult", 0.50),
            high_position_mult=v.get("high_position_mult", 0.25),
        )

    @property
    def circuit_breakers(self) -> CircuitBreakerConfig:
        """Unified circuit breaker configuration.

        All values from config.yaml - raises KeyError if section missing.
        """
        cb = self._raw.get("circuit_breakers", {})
        return CircuitBreakerConfig(
            enabled=cb.get("enabled", True),
            daily_loss_pct=cb.get("daily_loss_pct", 2.0),
            weekly_loss_pct=cb.get("weekly_loss_pct", 5.0),
            max_drawdown_pct=cb.get("max_drawdown_pct", 10.0),
            vix_halt_level=cb.get("vix_halt_level", 35.0),
            portfolio_heat_max_pct=cb.get("portfolio_heat_max_pct", 6.0),
            daily_reset_hour_utc=cb.get("daily_reset_hour_utc", 14),
            weekly_reset_day=cb.get("weekly_reset_day", 0),
            persist_state=cb.get("persist_state", True),
        )

    @property
    def indicators(self) -> IndicatorsConfig:
        """Technical indicator settings."""
        i = self._raw.get("indicators", {})
        return IndicatorsConfig(
            # Standard periods
            atr_period=i.get("atr_period", 14),
            efficiency_ratio_period=i.get("efficiency_ratio_period", 10),
            rsi_period=i.get("rsi_period", 14),
            sma_fast=i.get("sma_fast", 20),
            sma_medium=i.get("sma_medium", 50),
            sma_slow=i.get("sma_slow", 200),
            volume_avg_bars=i.get("volume_avg_bars", 21),
            min_trend_bars=i.get("min_trend_bars", 50),
            # EMA periods for unified scorer
            ema_fast=i.get("ema_fast", 9),
            ema_medium=i.get("ema_medium", 21),
            ema_trend=i.get("ema_trend", 50),
            # MACD settings
            macd_fast=i.get("macd_fast", 12),
            macd_slow=i.get("macd_slow", 26),
            macd_signal=i.get("macd_signal", 9),
            # Bollinger Bands settings
            bollinger_period=i.get("bollinger_period", 20),
            bollinger_std=i.get("bollinger_std", 2.0),
            # Rate of Change periods
            roc_short=i.get("roc_short", 5),
            roc_medium=i.get("roc_medium", 10),
            roc_long=i.get("roc_long", 20),
            # OBV settings
            obv_ema_period=i.get("obv_ema_period", 20),
            # KAMA settings
            kama_fast=i.get("kama_fast", 2),
            kama_slow=i.get("kama_slow", 30),
            kama_slope_bars=i.get("kama_slope_bars", 5),
            # ADX threshold
            adx_trend_threshold=i.get("adx_trend_threshold", 30),
        )

    @property
    def scoring(self) -> ScoringConfig:
        """Signal scoring configuration."""
        s = self._raw.get("scoring", {})
        wt = s.get("weights_trending", {})
        wr = s.get("weights_ranging", {})
        return ScoringConfig(
            weights_trending=ScoringWeightsConfig(
                trend=wt.get("trend", 0.35),
                momentum=wt.get("momentum", 0.30),
                volatility=wt.get("volatility", 0.15),
                volume=wt.get("volume", 0.15),
                reversion=wt.get("reversion", 0.05),
            ),
            weights_ranging=ScoringWeightsConfig(
                trend=wr.get("trend", 0.25),
                momentum=wr.get("momentum", 0.25),
                volatility=wr.get("volatility", 0.15),
                volume=wr.get("volume", 0.15),
                reversion=wr.get("reversion", 0.20),
            ),
            quality_excellent=s.get("quality_excellent", 60),
            quality_good=s.get("quality_good", 40),
            quality_fair=s.get("quality_fair", 20),
        )

    @property
    def regime(self) -> RegimeConfig:
        """Market regime detection settings."""
        r = self._raw.get("regime", {})
        return RegimeConfig(
            global_cache_minutes=r.get("global_cache_minutes", 5),
            sector_cache_minutes=r.get("sector_cache_minutes", 10),
            spy_data_days=r.get("spy_data_days", 250),
            vix_fetch_period=r.get("vix_fetch_period", "5d"),
            btc_volatility_period=r.get("btc_volatility_period", "30d"),
            default_vix_level=r.get("default_vix_level", 20.0),
            default_btc_volatility=r.get("default_btc_volatility", 3.0),
            breadth_bull_threshold=r.get("breadth_bull_threshold", 60),
            breadth_bear_threshold=r.get("breadth_bear_threshold", 40),
            btc_volatility_extreme=r.get("btc_volatility_extreme", 6.0),
            btc_volatility_high=r.get("btc_volatility_high", 4.0),
            btc_volatility_normal=r.get("btc_volatility_normal", 2.0),
            min_btc_data_rows=r.get("min_btc_data_rows", 100),
            min_stock_data_rows=r.get("min_stock_data_rows", 200),
        )

    @property
    def telegram(self) -> TelegramConfig:
        """Telegram display settings."""
        t = self._raw.get("telegram", {})
        return TelegramConfig(
            max_signals_display=t.get("max_signals_display", 10),
            trend_indicator_threshold=t.get("trend_indicator_threshold", 1),
            rate_limit_seconds=t.get("rate_limit_seconds", 2),
            drawdown_alert_thresholds=t.get("drawdown_alert_thresholds", [2, 5, 10]),
            drawdown_check_interval_seconds=t.get("drawdown_check_interval_seconds", 900),
            notification_check_interval_seconds=t.get("notification_check_interval_seconds", 30),
            startup_delay_seconds=t.get("startup_delay_seconds", 3),
            daily_summary_hour=t.get("daily_summary_hour", 18),
            max_positions_per_portfolio=t.get("max_positions_per_portfolio", 5),
            max_positions_summary=t.get("max_positions_summary", 3),
            max_trades_display=t.get("max_trades_display", 8),
            max_signals_per_market=t.get("max_signals_per_market", 6),
            send_timeout_seconds=t.get("send_timeout_seconds", 10),
            max_signals_nav=t.get("max_signals_nav", 10),
            max_sectors_display=t.get("max_sectors_display", 10),
            file_timeout_seconds=t.get("file_timeout_seconds", 10),
            drawdown_first_check_seconds=t.get("drawdown_first_check_seconds", 60),
            notification_first_check_seconds=t.get("notification_first_check_seconds", 10),
            analysis_days=t.get("analysis_days", 45),
            min_bars_analysis=t.get("min_bars_analysis", 100),
            state_cache_ttl_seconds=t.get("state_cache_ttl_seconds", 5),
            rate_limit_cleanup_seconds=t.get("rate_limit_cleanup_seconds", 3600),
            button_callback_timeout_seconds=t.get("button_callback_timeout_seconds", 30),
        )

    @property
    def daemon(self) -> DaemonConfig:
        """Daemon watchdog and paper trader settings."""
        d = self._raw.get("daemon", {})
        return DaemonConfig(
            check_interval_seconds=d.get("check_interval_seconds", 30),
            heartbeat_timeout_seconds=d.get("heartbeat_timeout_seconds", 900),
            restart_delay_seconds=d.get("restart_delay_seconds", 5),
            cleanup_interval_seconds=d.get("cleanup_interval_seconds", 3600),
            cleanup_threshold_hours=d.get("cleanup_threshold_hours", 24),
            scan_interval_seconds=d.get("scan_interval_seconds", 300),
            heartbeat_interval_seconds=d.get("heartbeat_interval_seconds", 60),
        )

    @property
    def logging(self) -> LoggingConfig:
        """Logging configuration."""
        log = self._raw.get("logging", {})
        return LoggingConfig(
            level=log.get("level", "INFO"),
            file=log.get("file", "logs/paper_trader_v4.log"),
            format=log.get("format", "%(asctime)s [%(levelname)s] %(message)s"),
            json_format=log.get("json_format", False),
            max_size_mb=log.get("max_size_mb", 5),
            backup_count=log.get("backup_count", 3),
            decisions_max_size_mb=log.get("decisions_max_size_mb", 10),
            decisions_backups=log.get("decisions_backups", 3),
        )

    @property
    def data_source(self) -> DataSourceConfig:
        """Data source configuration with IBKR + Yahoo fallback."""
        ds = self._raw.get("data_source", {})
        ibkr_cfg = ds.get("ibkr", {})
        fallback_cfg = ds.get("fallback", {})
        rate_cfg = ds.get("rate_limit", {})

        return DataSourceConfig(
            primary=ds.get("primary", "auto"),
            ibkr=IBKRConfig(
                host=ibkr_cfg.get("host", "127.0.0.1"),
                port=ibkr_cfg.get("port", 4002),  # Default to Gateway Paper
                client_id=ibkr_cfg.get("client_id", 1),
                timeout=ibkr_cfg.get("timeout", 30),
                auto_reconnect=ibkr_cfg.get("auto_reconnect", True),
                max_reconnect_attempts=ibkr_cfg.get("max_reconnect_attempts", 5),
                readonly=ibkr_cfg.get("readonly", False),
            ),
            fallback_enabled=fallback_cfg.get("enabled", True),
            fallback_log=fallback_cfg.get("log_fallback", True),
            rate_limit=RateLimitConfig(
                yahoo_max_per_minute=rate_cfg.get("yahoo_max_per_minute", 30),
                ibkr_max_per_second=rate_cfg.get("ibkr_max_per_second", 50),
                backoff_base_seconds=rate_cfg.get("backoff_base_seconds", 1.0),
            ),
        )

    @property
    def ib_live_v4(self) -> IBLiveV4Config:
        """IB Live V4 trader configuration."""
        c = self._raw.get("ib_live_v4", {})
        ds = c.get("data_source", {})
        return IBLiveV4Config(
            enabled=c.get("enabled", True),
            portfolio=c.get("portfolio", "CARVER"),
            host=c.get("host", "127.0.0.1"),
            port=c.get("port", 7497),
            client_id=c.get("client_id", 10),
            timeout=c.get("timeout", 30),
            use_virtual_equity=c.get("use_virtual_equity", True),
            virtual_initial_capital=c.get("virtual_initial_capital", 10000.0),
            scan_interval=c.get("scan_interval", 300),
            trailing_update_interval=c.get("trailing_update_interval", 60),
            order_monitor_interval=c.get("order_monitor_interval", 60),
            reconcile_interval=c.get("reconcile_interval", 300),
            bracket_order_timeout=c.get("bracket_order_timeout", 10),
            stop_max_failures=c.get("stop_max_failures", 3),
            order_max_retries=c.get("order_max_retries", 3),
            fill_timeout_seconds=c.get("fill_timeout_seconds", 30),
            max_reconnect_attempts=c.get("max_reconnect_attempts", 5),
            zombie_wait_seconds=c.get("zombie_wait_seconds", 30),
            connection_check_cycles=c.get("connection_check_cycles", 10),
            state_file=c.get("state_file", "data/ib_live_v4.json"),
            decisions_file=c.get("decisions_file", "data/ib_live_v4_decisions.jsonl"),
            heartbeat_file=c.get("heartbeat_file", "data/heartbeat_ib_live_v4.json"),
            use_limit_orders=c.get("use_limit_orders", True),
            limit_order_timeout=c.get("limit_order_timeout", 60),
            use_adaptive_orders=c.get("use_adaptive_orders", True),
            adaptive_priority=c.get("adaptive_priority", "Normal"),
            adaptive_timeout=c.get("adaptive_timeout", 45),
            use_native_trailing=c.get("use_native_trailing", True),
            use_real_commissions=c.get("use_real_commissions", True),
            commission_report_timeout=c.get("commission_report_timeout", 2),
            ib_pnl_streaming=c.get("ib_pnl_streaming", True),
            ib_scanner_enabled=c.get("ib_scanner_enabled", False),
            ib_scanner_codes=c.get("ib_scanner_codes", ["TOP_PERC_GAIN", "MOST_ACTIVE"]),
            ib_scanner_max_candidates=c.get("ib_scanner_max_candidates", 10),
            conditional_orders_enabled=c.get("conditional_orders_enabled", False),
            conditional_ttl_minutes=c.get("conditional_ttl_minutes", 30),
            max_conditional_per_portfolio=c.get("max_conditional_per_portfolio", 5),
            conditional_trigger_pct=c.get("conditional_trigger_pct", 0.3),
            data_source=IBDataSourceConfig(
                prefer_ib=ds.get("prefer_ib", False),
                cache_ttl_seconds=ds.get("cache_ttl_seconds", 300),
                ib_timeout_seconds=ds.get("ib_timeout_seconds", 15),
                pacing_limit=ds.get("pacing_limit", 55),
            ),
        )

    @property
    def ib_executor(self) -> IBExecutorConfig:
        """IB executor configuration (v3.103.0 unified executor)."""
        c = self._raw.get("ib_executor", {})
        return IBExecutorConfig(
            enabled=c.get("enabled", False),
            host=c.get("host", "127.0.0.1"),
            port=c.get("port", 7497),
            client_id=c.get("client_id", 10),
            bracket_order_timeout=c.get("bracket_order_timeout", 30),
            contract_cache_ttl=c.get("contract_cache_ttl", 86400),
            use_native_trailing=c.get("use_native_trailing", False),
            dry_run=c.get("dry_run", False),
        )

    @property
    def overnight_holding(self) -> OvernightHoldingConfig:
        """Overnight holding strategy configuration.

        Controls whether positions are held overnight:
        - Stocks: Hold Mon-Thu, close Friday only
        - Crypto: Hold indefinitely (24/7 market)
        - Protective rules: Close losing+volatile or flat positions
        """
        oh = self._raw.get("overnight_holding", {})
        stocks_cfg = oh.get("stocks", {})
        crypto_cfg = oh.get("crypto", {})
        prot_cfg = oh.get("protective_close", {})
        fin_cfg = oh.get("overnight_financing", {})
        loss_vol_cfg = prot_cfg.get("loss_volatility", {})
        flat_cfg = prot_cfg.get("flat_position", {})

        return OvernightHoldingConfig(
            enabled=oh.get("enabled", True),
            stocks=OvernightStockConfig(
                hold_monday=stocks_cfg.get("hold_monday", True),
                hold_tuesday=stocks_cfg.get("hold_tuesday", True),
                hold_wednesday=stocks_cfg.get("hold_wednesday", True),
                hold_thursday=stocks_cfg.get("hold_thursday", True),
                hold_friday=stocks_cfg.get("hold_friday", False),
                friday_close_time=stocks_cfg.get("friday_close_time", "15:30"),
                friday_close_minutes_before=stocks_cfg.get("friday_close_minutes_before", 30),
                friday_close_times=stocks_cfg.get("friday_close_times", {"default": "15:30"}),
                allow_overnight_stocks=stocks_cfg.get("allow_overnight_stocks", True),
                protective_close_loss_pct=stocks_cfg.get("protective_close_loss_pct", -2.0),
                protective_close_vix=stocks_cfg.get("protective_close_vix", 30.0),
            ),
            crypto=OvernightCryptoConfig(
                ignore_day_of_week=crypto_cfg.get("ignore_day_of_week", True),
                keep_existing_24h_max=crypto_cfg.get("keep_existing_24h_max", True),
            ),
            protective_close=OvernightProtectiveConfig(
                enabled=prot_cfg.get("enabled", False),
                loss_volatility=OvernightLossVolatilityConfig(
                    enabled=loss_vol_cfg.get("enabled", False),
                    min_loss_pct=loss_vol_cfg.get("min_loss_pct", 0.0),
                    vix_threshold=loss_vol_cfg.get("vix_threshold", 25.0),
                    atr_percentile=loss_vol_cfg.get("atr_percentile", 80),
                ),
                flat_position=OvernightFlatPositionConfig(
                    enabled=flat_cfg.get("enabled", False),
                    max_movement_pct=flat_cfg.get("max_movement_pct", 0.5),
                    min_hold_hours=flat_cfg.get("min_hold_hours", 4),
                ),
            ),
            financing=OvernightFinancingConfig(
                stocks_bps=fin_cfg.get("stocks_bps", 1.6),
                futures_bps=fin_cfg.get("futures_bps", 0.0),
                forex_bps=fin_cfg.get("forex_bps", 1.0),
                cfd_bps=fin_cfg.get("cfd_bps", 1.6),
                crypto_bps=fin_cfg.get("crypto_bps", 3.0),
            ),
        )

    @property
    def smart(self) -> SmartConfig:
        """SMART portfolio settings (A1-A5 advanced trading features)."""
        s = self._raw.get("smart", {})
        return SmartConfig(
            partial_exit_pct=s.get("partial_exit_pct", 1.5),
            momentum_bars=s.get("momentum_bars", 0),
            volume_multiplier=s.get("volume_multiplier", 1.3),
            max_hold_hours=s.get("max_hold_hours", 720),
            min_partial_exit_shares=s.get("min_partial_exit_shares", 0.01),
            partial_exit_fraction=s.get("partial_exit_fraction", 0.5),
            time_exit_min_profit_pct=s.get("time_exit_min_profit_pct", 1.0),
            dynamic_sizing_enabled=s.get("dynamic_sizing_enabled", False),
            score_size_excellent=s.get("score_size_excellent", 80),
            score_size_good=s.get("score_size_good", 60),
            score_size_fair=s.get("score_size_fair", 40),
        )

    @property
    def carver(self) -> CarverConfig:
        """CARVER portfolio settings (Volatility Targeting + Kelly + Transitions)."""
        c = self._raw.get("carver", {})
        return CarverConfig(
            atr_risk_pct=c.get("atr_risk_pct", 1.0),
            atr_multiplier=c.get("atr_multiplier", 1.5),
            max_position_pct=c.get("max_position_pct", 0.15),
            kelly_min_trades=c.get("kelly_min_trades", 20),
            kelly_default_fraction=c.get("kelly_default_fraction", 0.02),
            kelly_max_fraction=c.get("kelly_max_fraction", 0.10),
            bull_early_multiplier=c.get("bull_early_multiplier", 1.0),
            bull_established_multiplier=c.get("bull_established_multiplier", 1.0),
            bull_late_multiplier=c.get("bull_late_multiplier", 0.5),
            bear_early_multiplier=c.get("bear_early_multiplier", 1.0),
            bear_established_multiplier=c.get("bear_established_multiplier", 1.0),
            bear_late_multiplier=c.get("bear_late_multiplier", 0.5),
            sideways_multiplier=c.get("sideways_multiplier", 0.7),
            early_transition_days=c.get("early_transition_days", 5),
            late_bull_rsi=c.get("late_bull_rsi", 70),
            late_bear_rsi=c.get("late_bear_rsi", 30),
            late_bull_sma_extension=c.get("late_bull_sma_extension", 1.05),
            late_bear_sma_extension=c.get("late_bear_sma_extension", 0.95),
        )

    @property
    def max_portfolio(self) -> MaxConfig:
        """MAX portfolio settings (CPCV-optimized parameters).

        Named max_portfolio to avoid shadowing built-in max().
        """
        m = self._raw.get("max", {})
        entry_crypto = m.get("entry", {}).get("crypto", {})
        entry_stock = m.get("entry", {}).get("stock", {})
        trailing = m.get("trailing", {})
        breakeven = m.get("breakeven", {})
        partial_exit = m.get("partial_exit", {})
        tiered = m.get("tiered", {})
        tiered_crypto = tiered.get("crypto", {})
        tiered_stock = tiered.get("stock", {})
        sizing = m.get("sizing", {})
        time_exits = m.get("time_exits", {})

        return MaxConfig(
            enabled=m.get("enabled", True),
            entry_crypto=MaxEntryAssetConfig(
                min_quality=entry_crypto.get("min_quality", "GOOD"),
                min_score=entry_crypto.get("min_score", 45),  # Staged CPCV 2026-02-16
                dynamic_rr=entry_crypto.get("dynamic_rr", True),
                rr_high_vol=entry_crypto.get("rr_high_vol", 2.0),
                rr_normal_vol=entry_crypto.get("rr_normal_vol", 1.7),  # CPCV 2026-02-14
                rr_low_vol=entry_crypto.get("rr_low_vol", 1.2),
                min_rr_ratio=entry_crypto.get("min_rr_ratio", 1.2),
            ),
            entry_stock=MaxEntryAssetConfig(
                min_quality=entry_stock.get("min_quality", "GOOD"),
                min_score=entry_stock.get("min_score", 45),  # Staged CPCV 2026-02-16
                dynamic_rr=entry_stock.get("dynamic_rr", True),
                rr_high_vol=entry_stock.get("rr_high_vol", 2.5),
                rr_normal_vol=entry_stock.get("rr_normal_vol", 1.9),  # Staged CPCV 2026-02-16
                rr_low_vol=entry_stock.get("rr_low_vol", 1.5),
                min_rr_ratio=entry_stock.get("min_rr_ratio", 1.5),
            ),
            trailing=MaxTrailingConfig(
                crypto=trailing.get("crypto", 2.0),
                stock=trailing.get("stock", 2.5),  # CPCV 2026-02-14: widened
                leveraged=trailing.get("leveraged", 3.0),
            ),
            breakeven=MaxBreakevenConfig(
                crypto_pct=breakeven.get("crypto_pct", 1.25),  # Staged CPCV 2026-02-16
                stock_pct=breakeven.get("stock_pct", 0.5),  # CPCV 2026-02-16
            ),
            partial_exit=MaxPartialExitConfig(
                crypto_pct=partial_exit.get("crypto_pct", 1.5),  # Staged CPCV 2026-02-16
                stock_pct=partial_exit.get("stock_pct", 2.0),  # CPCV 2026-02-13 rerun
                exit_fraction=partial_exit.get("exit_fraction", 0.5),
            ),
            tiered=MaxTieredConfig(
                enabled=tiered.get("enabled", True),
                crypto=MaxTieredAssetConfig(
                    tier1_profit_pct=tiered_crypto.get("tier1_profit_pct", 2.0),
                    tier1_multiplier=tiered_crypto.get("tier1_multiplier", 1.2),
                    tier2_profit_pct=tiered_crypto.get("tier2_profit_pct", 4.0),
                    tier2_multiplier=tiered_crypto.get("tier2_multiplier", 0.85),
                ),
                stock=MaxTieredAssetConfig(
                    tier1_profit_pct=tiered_stock.get("tier1_profit_pct", 2.0),
                    tier1_multiplier=tiered_stock.get("tier1_multiplier", 1.2),
                    tier2_profit_pct=tiered_stock.get("tier2_profit_pct", 4.0),
                    tier2_multiplier=tiered_stock.get("tier2_multiplier", 0.85),
                ),
            ),
            sizing=MaxSizingConfig(
                use_carver=sizing.get("use_carver", True),
                atr_risk_pct=sizing.get("atr_risk_pct", 1.0),
                kelly_enabled=sizing.get("kelly_enabled", True),
                kelly_min_trades=sizing.get("kelly_min_trades", 20),
                kelly_default=sizing.get("kelly_default", 0.02),
                kelly_max=sizing.get("kelly_max", 0.10),
            ),
            time_exits=MaxTimeExitsConfig(
                crypto_max_hold_hours=time_exits.get("crypto_max_hold_hours", 24),
                stock_max_hold_hours=time_exits.get("stock_max_hold_hours", 48),
            ),
        )

    @property
    def cooldown(self) -> CooldownConfig:
        """Smart cooldown system settings (Enhanced B2)."""
        c = self._raw.get("cooldown", {})
        return CooldownConfig(
            enabled=c.get("enabled", True),
            consecutive_losses_threshold=c.get("consecutive_losses_threshold", 3),
            min_loss_dollars=c.get("min_loss_dollars", -3.0),
            cooldown_duration_minutes=c.get("cooldown_duration_minutes", 30),
            exclude_breakeven=c.get("exclude_breakeven", True),
            breakeven_range=c.get("breakeven_range", [-0.50, 0.50]),
            loss_window_hours=c.get("loss_window_hours", 4.0),
        )

    @property
    def portfolio_exit_overrides(self) -> dict[str, PortfolioExitOverrides]:
        """Per-portfolio exit parameter overrides (CPCV 2026-02-13)."""
        raw = self._raw.get("portfolio_exit_overrides", {})
        result: dict[str, PortfolioExitOverrides] = {}
        for pf_name, pf_raw in raw.items():
            if isinstance(pf_raw, dict):
                market_ov: dict[str, MarketExitOverrides] = {}
                for mkt_name, mkt_vals in pf_raw.get("market_overrides", {}).items():
                    if isinstance(mkt_vals, dict):
                        market_ov[mkt_name] = MarketExitOverrides(
                            breakeven_pct=mkt_vals.get("breakeven_pct"),
                            stop_atr_minimum=mkt_vals.get("stop_atr_minimum"),
                            partial_exit_pct=mkt_vals.get("partial_exit_pct"),
                        )
                result[pf_name] = PortfolioExitOverrides(
                    trailing_stock=pf_raw.get("trailing_stock"),
                    trailing_crypto=pf_raw.get("trailing_crypto"),
                    breakeven_pct=pf_raw.get("breakeven_pct"),
                    tier1_profit_pct=pf_raw.get("tier1_profit_pct"),
                    partial_exit_pct=pf_raw.get("partial_exit_pct"),
                    er_stock=pf_raw.get("er_stock"),
                    er_crypto=pf_raw.get("er_crypto"),
                    stop_atr_minimum=pf_raw.get("stop_atr_minimum"),
                    max_entries_per_day=pf_raw.get("max_entries_per_day"),
                    market_overrides=market_ov,
                )
        return result

    @property
    def crypto(self) -> CryptoConfig:
        """Crypto evaluation settings."""
        cr = self._raw.get("crypto", {})
        f = cr.get("filters", {})
        return CryptoConfig(
            correlation_threshold=cr.get("correlation_threshold", 0.90),
            max_hold_hours=cr.get("max_hold_hours", 96),
            priority=cr.get("priority", None),  # Uses default list in __post_init__
            filters=CryptoFiltersConfig(
                min_score=f.get("min_score", 55),
                min_rr_ratio=f.get("min_rr_ratio", 1.1),
                momentum_bars=f.get("momentum_bars", 1),
                volume_multiplier=f.get("volume_multiplier", 1.3),
                use_regime_filter=f.get("use_regime_filter", False),
                min_efficiency_ratio=f.get("min_efficiency_ratio", 0.30),
            ),
        )

    @property
    def score_thresholds(self) -> ScoreThresholdsConfig:
        """Entry score thresholds per portfolio (from entry section)."""
        e = self._raw.get("entry", {})
        con = e.get("conservative", {})
        hyb = e.get("hybrid", {})
        smt = e.get("smart", {})
        crv = e.get("carver", {})
        return ScoreThresholdsConfig(
            conservative_quality=con.get("min_quality", "GOOD"),
            conservative_score=con.get("min_score", 45),
            hybrid_quality=hyb.get("min_quality", "GOOD"),
            hybrid_score=hyb.get("min_score", 45),
            smart_quality=smt.get("min_quality", "GOOD"),
            smart_score=smt.get("min_score", 45),
            carver_quality=crv.get("min_quality", "GOOD"),
            carver_score=crv.get("min_score", 45),
            min_risk_reward=e.get("min_risk_reward", 1.2),
            min_efficiency_ratio=e.get("min_efficiency_ratio", 0.2),
        )

    @property
    def hybrid_crypto(self) -> HybridCryptoConfig:
        """HYBRID portfolio crypto path: same as MAX crypto."""
        hc = self._raw.get("entry", {}).get("hybrid_crypto", {})
        return HybridCryptoConfig(
            min_score=hc.get("min_score", 45),  # Staged CPCV 2026-02-16
            dynamic_rr=hc.get("dynamic_rr", True),
            rr_high_vol=hc.get("rr_high_vol", 2.0),
            rr_normal_vol=hc.get("rr_normal_vol", 1.7),  # CPCV 2026-02-14
            rr_low_vol=hc.get("rr_low_vol", 1.2),
        )

    @property
    def hybrid_stock(self) -> HybridStockConfig:
        """HYBRID portfolio stock path: CARVER filters + dynamic R:R."""
        hs = self._raw.get("entry", {}).get("hybrid_stock", {})
        return HybridStockConfig(
            min_score=hs.get("min_score", 45),
            dynamic_rr=hs.get("dynamic_rr", True),
            rr_high_vol=hs.get("rr_high_vol", 2.0),
            rr_normal_vol=hs.get("rr_normal_vol", 1.7),  # User override from CPCV 1.9
            rr_low_vol=hs.get("rr_low_vol", 1.2),
        )

    @property
    def us_stocks_entry(self) -> USStocksEntryConfig:
        """US stocks stricter entry filters."""
        us = self._raw.get("entry", {}).get("us_stocks", {})
        return USStocksEntryConfig(
            min_score=us.get("min_score", 50),
            min_efficiency_ratio=us.get("min_efficiency_ratio", 0.20),
            require_sector_regime=us.get("require_sector_regime", True),
        )

    @property
    def signal_thresholds(self) -> SignalThresholdsConfig:
        """Signal scoring thresholds (score range -100 to +100)."""
        st = self._raw.get("signal_thresholds", {})
        return SignalThresholdsConfig(
            strong_long=st.get("strong_long", 40),
            long=st.get("long", 15),
            neutral_low=st.get("neutral_low", -14),
            short=st.get("short", -39),
            strong_short=st.get("strong_short", -40),
        )

    @property
    def currency(self) -> CurrencyConfig:
        """Currency conversion rates for international stocks."""
        c = self._raw.get("currency", {})
        raw_rates = c.get("rates", None)
        if raw_rates and isinstance(raw_rates, dict):
            # Ensure all keys are strings and values are floats
            rates = {str(k): float(v) for k, v in raw_rates.items()}
            return CurrencyConfig(rates=rates)
        return CurrencyConfig()  # Uses defaults from __post_init__

    @property
    def futures(self) -> FuturesConfig:
        """Futures configuration (all contracts)."""
        f = self._raw.get("futures", {})
        met_raw = f.get("met", {})
        met = MetFuturesConfig(
            enabled=met_raw.get("enabled", True),
            multiplier=met_raw.get("multiplier", 0.1),
            margin_per_contract=met_raw.get("margin_per_contract", 500.0),
            commission_per_contract=met_raw.get("commission_per_contract", 0.25),
            commission_min=met_raw.get("commission_min", 0.50),
            roll_days_before_expiry=met_raw.get("roll_days_before_expiry", 5),
        )
        return FuturesConfig(
            mode=f.get("mode", "paper"),
            max_hold_hours=f.get("max_hold_hours", 720),
            met=met,
        )

    @property
    def forex(self) -> ForexConfig:
        """Forex configuration."""
        f = self._raw.get("forex", {})
        return ForexConfig(
            mode=f.get("mode", "paper"),
            commission_bps=f.get("commission_bps", 0.20),
            commission_min=f.get("commission_min", 2.00),
            max_hold_hours=f.get("max_hold_hours", 720),
            trailing_atr_multiplier=f.get("trailing_atr_multiplier", 2.0),
        )

    @property
    def cfd(self) -> CfdConfig:
        """CFD index configuration."""
        c = self._raw.get("cfd", {})
        return CfdConfig(
            mode=c.get("mode", "paper"),
            max_hold_hours=c.get("max_hold_hours", 720),
            margin_buffer=c.get("margin_buffer", 1.2),
            trailing_atr_multiplier=c.get("trailing_atr_multiplier", 2.0),
            max_notional_pct=c.get("max_notional_pct", 100.0),
        )

    @property
    def api(self) -> ApiConfig:
        """REST API server settings."""
        a = self._raw.get("api", {})
        return ApiConfig(
            port=a.get("port", 8080),
            host=a.get("host", "127.0.0.1"),
            rate_limit_requests=a.get("rate_limit_requests", 100),
            rate_limit_window_seconds=a.get("rate_limit_window_seconds", 60),
            max_request_size_mb=a.get("max_request_size_mb", 10),
            request_timeout_seconds=a.get("request_timeout_seconds", 30),
            simulation_initial_capital=a.get("simulation_initial_capital", 10000.0),
            simulation_commission_pct=a.get("simulation_commission_pct", 0.0014),
            simulation_slippage_pct=a.get("simulation_slippage_pct", 0.0002),
        )

    @property
    def entry(self) -> EntryConfig:
        """Consolidated entry configuration for all portfolios."""
        e = self._raw.get("entry", {})
        con = e.get("conservative", {})
        hyb = e.get("hybrid", {})
        smt = e.get("smart", {})
        crv = e.get("carver", {})
        hc = e.get("hybrid_crypto", {})
        hs = e.get("hybrid_stock", {})
        us = e.get("us_stocks", {})
        return EntryConfig(
            conservative=EntryPortfolioConfig(
                min_quality=con.get("min_quality", "GOOD"),
                min_score=con.get("min_score", 45),
            ),
            hybrid=EntryPortfolioConfig(
                min_quality=hyb.get("min_quality", "GOOD"),
                min_score=hyb.get("min_score", 45),  # Staged CPCV 2026-02-16
            ),
            smart=EntryPortfolioConfig(
                min_quality=smt.get("min_quality", "GOOD"),
                min_score=smt.get("min_score", 45),
            ),
            carver=EntryPortfolioConfig(
                min_quality=crv.get("min_quality", "GOOD"),
                min_score=crv.get("min_score", 45),
            ),
            hybrid_crypto=HybridCryptoConfig(
                min_score=hc.get("min_score", 45),  # Staged CPCV 2026-02-16
                dynamic_rr=hc.get("dynamic_rr", True),
                rr_high_vol=hc.get("rr_high_vol", 2.0),
                rr_normal_vol=hc.get("rr_normal_vol", 1.7),  # CPCV 2026-02-14
                rr_low_vol=hc.get("rr_low_vol", 1.2),
            ),
            hybrid_stock=HybridStockConfig(
                min_score=hs.get("min_score", 45),
                dynamic_rr=hs.get("dynamic_rr", True),
                rr_high_vol=hs.get("rr_high_vol", 2.0),
                rr_normal_vol=hs.get("rr_normal_vol", 1.7),  # User override from CPCV 1.9
                rr_low_vol=hs.get("rr_low_vol", 1.2),
            ),
            us_stocks=USStocksEntryConfig(
                min_score=us.get("min_score", 50),
                min_efficiency_ratio=us.get("min_efficiency_ratio", 0.20),
                require_sector_regime=us.get("require_sector_regime", True),
            ),
            min_risk_reward=e.get("min_risk_reward", 1.2),
            min_efficiency_ratio=e.get("min_efficiency_ratio", 0.2),
        )

    @property
    def market_priority(self) -> MarketPriorityConfig:
        """Market scanning priority order."""
        mp = self._raw.get("market_priority", {})
        return MarketPriorityConfig(
            order=mp.get("order", ["international", "leveraged", "crypto", "us_stocks"]),
        )

    @property
    def excluded_symbols(self) -> ExcludedSymbolsConfig:
        """Symbols excluded from trading."""
        es = self._raw.get("excluded_symbols", {})
        return ExcludedSymbolsConfig(
            quantum=es.get("quantum", ["IONQ", "RGTI", "QBTS", "ARQQ", "QUBT"]),
            crypto=es.get("crypto", ["DOGE-USD", "GALA-USD", "ETC-USD"]),
            stocks=es.get("stocks", ["BP.L", "GSK.L", "IAG.L", "MKS.L", "MRO.L"]),
        )

    @property
    def auto_blacklist(self) -> AutoBlacklistConfig:
        """Per-symbol auto-blacklist rolling performance filter."""
        ab = self._raw.get("auto_blacklist", {})
        return AutoBlacklistConfig(
            enabled=ab.get("enabled", True),
            consecutive_losses=ab.get("consecutive_losses", 4),
            loss_threshold=ab.get("loss_threshold", -100.0),
            lookback_trades=ab.get("lookback_trades", 20),
            cooldown_hours=ab.get("cooldown_hours", 168.0),
        )

    @property
    def signal_aware_trailing(self) -> SignalAwareTrailingConfig:
        """Signal-aware trailing stop settings (V1 - disabled by default)."""
        sa = self._raw.get("signal_aware_trailing", {})
        return SignalAwareTrailingConfig(
            enabled=sa.get("enabled", False),
            portfolios=sa.get("portfolios", ["hybrid", "smart", "carver"]),
            max_resets_per_position=sa.get("max_resets_per_position", 2),
            cooldown_minutes=sa.get("cooldown_minutes", 30),
            min_score_for_reset=sa.get("min_score_for_reset", 20),
        )

    @property
    def signal_aware_trailing_v2(self) -> SignalAwareTrailingV2Config:
        """Signal-aware trailing V2: exit only if opposing signal exists."""
        sa2 = self._raw.get("signal_aware_trailing_v2", {})
        return SignalAwareTrailingV2Config(
            enabled=sa2.get("enabled", True),
            portfolios=sa2.get("portfolios", ["hybrid", "smart", "carver"]),
            max_holds_per_position=sa2.get("max_holds_per_position", 3),
            cooldown_minutes=sa2.get("cooldown_minutes", 30),
            min_opposing_score=sa2.get("min_opposing_score", 25),
        )

    @property
    def parquet_cache(self) -> ParquetCacheConfig:
        """Parquet-based historical data cache settings."""
        pc = self._raw.get("parquet_cache", {})
        stale = pc.get("staleness", {})
        ret = pc.get("retention_days", {})
        return ParquetCacheConfig(
            enabled=pc.get("enabled", True),
            cache_dir=pc.get("cache_dir", "data/cache"),
            staleness=ParquetStalenessConfig(
                intraday=stale.get("intraday", 300),
                daily=stale.get("daily", 3600),
            ),
            retention_days=ParquetRetentionConfig(
                intraday=ret.get("intraday", 60),
                daily=ret.get("daily", 730),
            ),
            compression=pc.get("compression", "snappy"),
            row_group_size=pc.get("row_group_size", 50000),
        )

    @property
    def backtest(self) -> BacktestConfig:
        """Backtest engine settings."""
        bt = self._raw.get("backtest", {})
        dl = bt.get("decision_logging", {})
        slip = bt.get("slippage", {})
        mc = bt.get("monte_carlo", {})
        wf = bt.get("walk_forward", {})
        return BacktestConfig(
            initial_capital=bt.get("initial_capital", 10000.0),
            position_size_pct=bt.get("position_size_pct", 0.20),
            max_positions=bt.get("max_positions", 5),
            stop_loss_pct=bt.get("stop_loss_pct", 0.08),
            take_profit_pct=bt.get("take_profit_pct", 0.15),
            max_bars_held=bt.get("max_bars_held", 50),
            use_percentage_commission=bt.get("use_percentage_commission", True),
            commission_pct=bt.get("commission_pct", 0.0014),
            slippage_pct=bt.get("slippage_pct", 0.0002),
            pyramiding=bt.get("pyramiding", 1),
            decision_logging=BacktestDecisionLoggingConfig(
                enabled=dl.get("enabled", True),
                output_dir=dl.get("output_dir", "backtests/logs"),
                max_size_mb=dl.get("max_size_mb", 100),
            ),
            slippage=BacktestSlippageConfig(
                model=slip.get("model", "non_linear"),
                base_pct=slip.get("base_pct", 0.0002),
                impact_multiplier=slip.get("impact_multiplier", 0.1),
                size_threshold=slip.get("size_threshold", 0.01),
                crypto_penalty=slip.get("crypto_penalty", 0.0002),
                leveraged_penalty=slip.get("leveraged_penalty", 0.0001),
                max_slippage_pct=slip.get("max_slippage_pct", 0.01),
            ),
            monte_carlo=BacktestMonteCarloConfig(
                enabled=mc.get("enabled", True),
                num_simulations=mc.get("num_simulations", 5000),
                confidence_level=mc.get("confidence_level", 0.95),
                min_trades_required=mc.get("min_trades_required", 10),
            ),
            walk_forward=BacktestWalkForwardConfig(
                enabled=wf.get("enabled", False),
                train_months=wf.get("train_months", 3),
                test_months=wf.get("test_months", 1),
                step_months=wf.get("step_months", 1),
                min_train_trades=wf.get("min_train_trades", 20),
                min_test_trades=wf.get("min_test_trades", 10),
                max_overfitting_pct=wf.get("max_overfitting_pct", 20),
            ),
        )

    @property
    def defaults(self) -> DefaultsConfig:
        """Default values for the trading bot."""
        d = self._raw.get("defaults", {})
        return DefaultsConfig(
            initial_capital=d.get("initial_capital", 10000.0),
            sector_move_threshold=d.get("sector_move_threshold", 1.5),
            sector_exit_min_profit_pct=d.get("sector_exit_min_profit_pct", 2.0),
        )

    @property
    def scan_markets(self) -> ScanMarkets:
        """Which markets to scan for signals."""
        raw = self._raw.get("scan_markets", {})
        return ScanMarkets(
            us_stocks=raw.get("us_stocks", True),
            international=raw.get("international", True),
            crypto=raw.get("crypto", False),
            futures=raw.get("futures", True),
            forex=raw.get("forex", True),
            cfd_indices=raw.get("cfd_indices", True),
            leveraged_etfs=raw.get("leveraged_etfs", True),
        )

    def get_indicator_params_for_market(self, market: str) -> dict[str, Any]:
        """Return merged indicator params for a specific market.

        Per-market overrides from config.yaml indicators.per_market section
        are merged on top of global defaults. None values are excluded.
        """
        ind = self._raw.get("indicators", {})
        global_params = {
            "ema_fast": ind.get("ema_fast", 9),
            "ema_medium": ind.get("ema_medium", 21),
            "ema_trend": ind.get("ema_trend", 50),
            "macd_fast": ind.get("macd_fast", 12),
            "macd_slow": ind.get("macd_slow", 26),
            "macd_signal": ind.get("macd_signal", 9),
            "rsi_period": ind.get("rsi_period", 14),
            "bollinger_period": ind.get("bollinger_period", 20),
            "bollinger_std": ind.get("bollinger_std", 2.0),
            "roc_short": ind.get("roc_short", 5),
            "roc_medium": ind.get("roc_medium", 10),
            "roc_long": ind.get("roc_long", 20),
            "obv_ema_period": ind.get("obv_ema_period", 20),
            "volume_avg_bars": ind.get("volume_avg_bars", 21),
            "er_period": ind.get("efficiency_ratio_period", 10),
            "kama_fast": ind.get("kama_fast", 2),
            "kama_slow": ind.get("kama_slow", 30),
            "kama_slope_bars": ind.get("kama_slope_bars", 5),
        }
        per_market = ind.get("per_market", {}).get(market, {})
        global_params.update({k: v for k, v in per_market.items() if v is not None})
        return global_params
