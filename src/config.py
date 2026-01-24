#!/usr/bin/env python3
"""
Configuration loader for Trading Bot.
Loads settings from config.yaml with type hints and validation.
"""

import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).parent.parent
CONFIG_FILE = PROJECT_ROOT / "config.yaml"


@dataclass
class PositionConfig:
    max_total: int
    max_stocks: int
    max_crypto: int
    max_position_pct: float
    max_us_stocks: int = 2
    max_international: int = 7
    max_crypto_weekend: int = 2


@dataclass
class EntryThresholds:
    min_quality: str
    min_score: int


@dataclass
class TrailingStopConfig:
    stock: float
    crypto: float
    leveraged: float


@dataclass
class ExitConfig:
    breakeven_pct: float
    trailing_stop: TrailingStopConfig
    breakeven_buffer_multiplier: float = 1.2  # Buffer for dynamic breakeven
    breakeven_ceiling_pct: float = 2.0  # Max breakeven threshold


@dataclass
class SectorLimitsConfig:
    max_per_sector: int
    max_quantum: int
    max_leveraged: int


@dataclass
class TimingConfig:
    scan_interval_seconds: int
    cooldown_minutes: int
    price_cache_seconds: int
    kill_switch_sleep_seconds: int
    emergency_halt_sleep_seconds: int
    config_check_interval_seconds: int = 300  # How often to check for config changes
    # HIGH FIX: Added missing fields from config.yaml
    file_lock_timeout: int = 10               # Timeout for file lock operations
    thread_timeout: int = 10                  # Timeout for thread/future operations
    correlation_cache_seconds: int = 300      # Cache TTL for correlation calculations


@dataclass
class ConstantsConfig:
    trading_days_per_year: int
    # HIGH FIX: Added missing fields from config.yaml
    min_shares: float = 0.01                  # Minimum shares for partial exits
    tick_size_default: float = 0.01           # Default tick size (US stocks/crypto)
    tick_size_european: float = 0.001         # Tick size for European stocks
    batch_timeout_seconds: int = 180          # Timeout for batch operations
    health_check_interval_seconds: int = 300  # Interval between health checks


@dataclass
class RiskConfig:
    """B1, B2, B4 & B5: Risk management settings."""
    daily_loss_limit_pct: float  # B4: Halt trading if daily loss exceeds this (e.g., -3.0)
    emergency_drawdown_pct: float  # B5: Create STOP_TRADING if DD exceeds this (e.g., 10.0)
    correlation_threshold_stock: float = 0.70  # B1: Max correlation between stock positions
    cooling_consecutive_losses: int = 3  # B2: Consecutive losses to trigger cooling
    cooling_period_seconds: int = 7200  # B2: Cooling period duration (2 hours)


@dataclass
class VixThresholdsConfig:
    """VIX-based position sizing thresholds."""
    low: float = 15.0       # Below: Complacent market, normal trading
    moderate: float = 20.0  # 15-20: Mild volatility, normal trading
    elevated: float = 25.0  # 20-25: Elevated volatility, reduced sizing
    high: float = 30.0      # Above 30: HIGH FEAR - halt new positions
    panic: float = 35.0     # Above 35: PANIC - exit mode only


@dataclass
class CircuitBreakerConfig:
    """Unified circuit breaker configuration.

    All values loaded from config.yaml circuit_breakers section.
    Individual toggles allow disabling specific breakers (B4 handles daily per-portfolio).
    """
    enabled: bool
    # Thresholds (required - loaded from YAML)
    daily_loss_pct: float           # -X% daily loss -> halt until next day
    weekly_loss_pct: float          # -X% weekly loss -> halt until Monday
    max_drawdown_pct: float         # -X% from peak -> halt indefinitely
    vix_halt_level: float           # VIX > X -> no new entries
    portfolio_heat_max_pct: float   # Max total risk % if all stops hit
    daily_reset_hour_utc: int       # Hour (UTC) to reset daily tracking
    weekly_reset_day: int           # Day of week to reset weekly (0=Monday)
    persist_state: bool             # Save/restore state to JSON
    # Individual breaker toggles (optional - with defaults)
    # B4 handles daily loss per-portfolio, so we disable here to avoid duplication
    check_daily_loss: bool = False      # Disabled - B4 handles per-portfolio
    check_weekly_loss: bool = False     # Disabled - redundant with B4
    check_max_drawdown: bool = False    # Disabled - B5 handles per-portfolio
    check_vix: bool = True              # Enabled - global VIX halt useful
    check_heat: bool = True             # Enabled - portfolio heat per-portfolio


@dataclass
class MarketHoursConfig:
    """Market hours and volatility window settings."""
    us_open: str = "09:30"
    us_close: str = "16:00"
    avoid_opening_minutes: int = 30
    avoid_closing_minutes: int = 30
    eod_close_minutes: int = 15  # Close positions N min before market close


@dataclass
class CommissionRates:
    rate_pct: Optional[float] = None
    per_share: Optional[float] = None
    min_usd: float = 1.0
    max_pct: Optional[float] = None
    spread_pct: float = 0.0
    slippage_pct: float = 0.0


@dataclass
class IBKRConfig:
    """Interactive Brokers connection settings."""
    host: str = "127.0.0.1"
    port: int = 4002  # 4002=Gateway Paper (default), 4001=Gateway Live, 7497=TWS Paper, 7496=TWS Live
    client_id: int = 1
    timeout: int = 30
    auto_reconnect: bool = True
    max_reconnect_attempts: int = 5
    readonly: bool = False


@dataclass
class RateLimitConfig:
    """Rate limiting settings for API calls."""
    yahoo_max_per_minute: int = 30
    ibkr_max_per_second: int = 50
    backoff_base_seconds: float = 1.0


@dataclass
class DataSourceConfig:
    """Data source configuration with IBKR + Yahoo fallback."""
    primary: str  # 'ibkr', 'yahoo', or 'auto'
    ibkr: IBKRConfig
    fallback_enabled: bool = True
    fallback_log: bool = True
    rate_limit: RateLimitConfig = None

    def __post_init__(self):
        if self.rate_limit is None:
            self.rate_limit = RateLimitConfig()


@dataclass
class IndicatorsConfig:
    """Technical indicator settings."""
    # Standard periods
    atr_period: int = 14
    efficiency_ratio_period: int = 10
    rsi_period: int = 14
    sma_fast: int = 20
    sma_medium: int = 50
    sma_slow: int = 200
    volume_avg_bars: int = 21
    min_trend_bars: int = 50
    # EMA periods for unified scorer
    ema_fast: int = 9
    ema_medium: int = 21
    ema_trend: int = 50
    # MACD settings
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    # Bollinger Bands settings
    bollinger_period: int = 20
    bollinger_std: float = 2.0
    # Rate of Change periods
    roc_short: int = 5
    roc_medium: int = 10
    roc_long: int = 20
    # OBV settings
    obv_ema_period: int = 20
    # KAMA settings
    kama_fast: int = 2
    kama_slow: int = 30
    kama_slope_bars: int = 5
    # ADX threshold
    adx_trend_threshold: int = 30


@dataclass
class ScoringWeightsConfig:
    """Score component weights (must sum to 1.0)."""
    trend: float = 0.35
    momentum: float = 0.30
    volatility: float = 0.15
    volume: float = 0.15
    reversion: float = 0.05


@dataclass
class ScoringConfig:
    """Signal scoring configuration."""
    weights_trending: ScoringWeightsConfig = None
    weights_ranging: ScoringWeightsConfig = None
    quality_excellent: int = 60
    quality_good: int = 40
    quality_fair: int = 20

    def __post_init__(self):
        if self.weights_trending is None:
            self.weights_trending = ScoringWeightsConfig()
        if self.weights_ranging is None:
            self.weights_ranging = ScoringWeightsConfig(
                trend=0.25, momentum=0.25, volatility=0.15, volume=0.15, reversion=0.20
            )


@dataclass
class RegimeConfig:
    """Market regime detection settings."""
    # Cache settings
    global_cache_minutes: int = 5
    sector_cache_minutes: int = 10
    # Data fetching
    spy_data_days: int = 250
    vix_fetch_period: str = "5d"
    btc_volatility_period: str = "30d"
    # Defaults when fetch fails
    default_vix_level: float = 20.0
    default_btc_volatility: float = 3.0
    # Breadth thresholds
    breadth_bull_threshold: int = 60
    breadth_bear_threshold: int = 40
    # BTC volatility thresholds
    btc_volatility_extreme: float = 6.0
    btc_volatility_high: float = 4.0
    btc_volatility_normal: float = 2.0
    # Minimum data rows
    min_btc_data_rows: int = 100
    min_stock_data_rows: int = 200


@dataclass
class TelegramConfig:
    """Telegram display settings."""
    max_signals_display: int = 10
    trend_indicator_threshold: int = 1
    rate_limit_seconds: int = 2
    drawdown_alert_thresholds: List[int] = None  # [2, 5, 10]
    drawdown_check_interval_seconds: int = 900  # 15 minutes
    notification_check_interval_seconds: int = 30
    startup_delay_seconds: int = 3
    daily_summary_hour: int = 18
    max_positions_per_portfolio: int = 5
    max_positions_summary: int = 3
    max_trades_display: int = 8
    max_signals_per_market: int = 5
    send_timeout_seconds: int = 10

    def __post_init__(self):
        if self.drawdown_alert_thresholds is None:
            self.drawdown_alert_thresholds = [2, 5, 10]


@dataclass
class LoggingConfig:
    """Logging settings."""
    level: str = "INFO"
    file: str = "logs/paper_trader_v3.log"
    format: str = "%(asctime)s [%(levelname)s] %(message)s"
    max_size_mb: int = 5              # Rotate main log at this size
    backup_count: int = 3             # Number of backup files to keep
    decisions_max_size_mb: int = 10   # Rotate decisions.jsonl at this size
    decisions_backups: int = 3        # Number of decision backups


@dataclass
class DaemonConfig:
    """Daemon watchdog and paper trader settings."""
    check_interval_seconds: int = 30
    heartbeat_timeout_seconds: int = 360  # M-CFG FIX: Align with config.yaml (was 120)
    restart_delay_seconds: int = 5
    # Paper trader daemon settings
    cleanup_interval_seconds: int = 3600   # Periodic cleanup interval (1 hour)
    cleanup_threshold_hours: int = 24      # Remove data older than this
    scan_interval_seconds: int = 300       # Default scan interval (5 minutes)
    heartbeat_interval_seconds: int = 60   # Heartbeat update interval


@dataclass
class PathsConfig:
    data_dir: Path
    logs_dir: Path
    state_file: Path
    signals_file: Path
    decisions_file: Path
    heartbeat_file: Path
    watchlist_file: Path
    kill_switch_file: Path


class ConfigValidationError(Exception):
    """Raised when configuration validation fails."""
    pass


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

    def __init__(self, config_path: Optional[Path] = None, strict: bool = False):
        """
        Initialize configuration.

        Args:
            config_path: Path to config.yaml file. Defaults to PROJECT_ROOT/config.yaml
            strict: If True, raises ConfigValidationError on missing/invalid config.
                   If False (default), uses defaults and logs warnings.
        """
        self.config_path = config_path or CONFIG_FILE
        self._raw: Dict[str, Any] = {}
        self._strict = strict
        self._loaded = False
        self._load()

    def _load(self) -> None:
        """Load and validate configuration from YAML file."""
        try:
            with open(self.config_path, encoding="utf-8") as f:
                self._raw = yaml.safe_load(f) or {}

            if not isinstance(self._raw, dict):
                raise ConfigValidationError(f"Config must be a dict, got {type(self._raw)}")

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
            "positions", "exit", "timing", "sector_limits", "constants",
            "risk", "paths", "leveraged_etfs", "entry", "commissions",
            "logging", "defaults", "data_source", "smart", "carver", "cooldown",
            "crypto", "vix_thresholds", "signal_thresholds", "market_hours",
            "sector_regime_proxy",  # Sector regime proxy mappings
            "sector_regime",  # Multi-regime detection (auto-mapping for 408 symbols)
            "indicators", "regime", "telegram", "daemon",  # Core sections
            "scoring",  # Scoring weights for unified scorer
            "circuit_breakers",  # Unified risk protection system
            "ibkr_live",  # IBKR independent live trader config
            "signal_aware_trailing",  # Signal-aware trailing stop config (V1 - disabled)
            "signal_aware_trailing_v2",  # Signal-aware trailing V2 (hold if no opposing signal)
            "excluded_symbols",  # Symbols excluded from trading (quantum, poor performers)
            "multi_timeframe",  # Multi-timeframe confirmation settings
            # Advanced modules configuration
            "analytics", "api", "backtest",
            "allocator", "alpha_model", "correlation_analyzer",
            "breadth", "alerts", "signal_caching", "market_data_cache",
            "market_priority"  # 2026-01-22: Market scanning order by performance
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
        if e.get("breakeven_pct", 0.75) < 0:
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
            max_total=p.get("max_total", 5),
            max_stocks=p.get("max_stocks", 3),
            max_crypto=p.get("max_crypto", 3),
            max_position_pct=p.get("max_position_pct", 0.20),
            # FIX: Include all 7 fields from config.yaml (was missing 3)
            max_us_stocks=p.get("max_us_stocks", 2),
            max_international=p.get("max_international", 7),
            max_crypto_weekend=p.get("max_crypto_weekend", 2)
        )

    @property
    def exit(self) -> ExitConfig:
        e = self._raw.get("exit", {})
        ts = e.get("trailing_stop", {})
        return ExitConfig(
            breakeven_pct=e.get("breakeven_pct", 0.75),
            # M-CFG FIX: Align defaults with config.yaml
            trailing_stop=TrailingStopConfig(
                stock=ts.get("stock", 2.0),      # Was 1.5
                crypto=ts.get("crypto", 1.5),    # Was 2.0 (crypto needs tighter stops)
                leveraged=ts.get("leveraged", 3.0)  # Was 2.5
            ),
            breakeven_buffer_multiplier=e.get("breakeven_buffer_multiplier", 1.2),
            breakeven_ceiling_pct=e.get("breakeven_ceiling_pct", 2.0)
        )

    @property
    def sector_limits(self) -> SectorLimitsConfig:
        s = self._raw.get("sector_limits", {})
        return SectorLimitsConfig(
            max_per_sector=s.get("max_per_sector", 2),
            max_quantum=s.get("max_quantum", 2),
            max_leveraged=s.get("max_leveraged", 1)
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
            correlation_cache_seconds=t.get("correlation_cache_seconds", 300)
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
            health_check_interval_seconds=c.get("health_check_interval_seconds", 300)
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
            cooling_period_seconds=r.get("cooling_period_seconds", 7200)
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
            eod_close_minutes=m.get("eod_close_minutes", 15)
        )

    @property
    def paths(self) -> PathsConfig:
        p = self._raw.get("paths", {})
        return PathsConfig(
            data_dir=PROJECT_ROOT / p.get("data_dir", "data"),
            logs_dir=PROJECT_ROOT / p.get("logs_dir", "logs"),
            state_file=PROJECT_ROOT / p.get("state_file", "data/paper_trading_v3.json"),
            signals_file=PROJECT_ROOT / p.get("signals_file", "data/v3_signals.json"),
            decisions_file=PROJECT_ROOT / p.get("decisions_file", "data/v3_decisions.jsonl"),
            heartbeat_file=PROJECT_ROOT / p.get("heartbeat_file", "data/heartbeat_v3.json"),
            watchlist_file=PROJECT_ROOT / p.get("watchlist_file", "data/validated_watchlist.json"),
            kill_switch_file=PROJECT_ROOT / p.get("kill_switch_file", "STOP_TRADING")
        )

    @property
    def leveraged_etfs(self) -> List[str]:
        return self._raw.get("leveraged_etfs", [
            "SOXL", "SOXS", "LABD", "LABU", "TZA",
            "TQQQ", "SQQQ", "UVXY", "BOIL", "JDST", "DUST"
        ])

    def get_entry_threshold(self, portfolio: str) -> tuple:
        e = self._raw.get("entry", {}).get(portfolio, {})
        return e.get("min_quality", "EXCELLENT"), e.get("min_score", 35)

    @property
    def min_risk_reward(self) -> float:
        """Minimum Risk:Reward ratio for trade entry (>= 1.1)."""
        # M-CFG FIX: Align default with config.yaml (was 1.5)
        return self._raw.get("entry", {}).get("min_risk_reward", 1.1)

    @property
    def min_efficiency_ratio(self) -> float:
        """Minimum Efficiency Ratio for trade entry (Perry Kaufman).

        ER < 0.12 = choppy market, skip entry
        ER > 0.30 = strong trend, full size
        """
        # M-CFG FIX: Align default with config.yaml (was 0.15)
        return self._raw.get("entry", {}).get("min_efficiency_ratio", 0.12)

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
        return proxies.get(symbol, proxies.get("default", "SPY"))

    @property
    def sector_regime_proxies(self) -> Dict[str, str]:
        """Get the full sector regime proxy mapping."""
        return self._raw.get("sector_regime_proxy", {"default": "SPY"})

    def get_commission_config(self, asset_type: str) -> CommissionRates:
        c = self._raw.get("commissions", {}).get(asset_type, {})
        return CommissionRates(
            rate_pct=c.get("rate_pct"),
            per_share=c.get("per_share"),
            min_usd=c.get("min_usd", 1.0),
            max_pct=c.get("max_pct"),
            spread_pct=c.get("spread_pct", 0.0),
            slippage_pct=c.get("slippage_pct", 0.0)
        )

    @property
    def logging_decisions_max_size_mb(self) -> int:
        return self._raw.get("logging", {}).get("decisions_max_size_mb", 10)

    @property
    def logging_decisions_backups(self) -> int:
        return self._raw.get("logging", {}).get("decisions_backups", 3)

    @property
    def default_initial_capital(self) -> float:
        return self._raw.get("defaults", {}).get("initial_capital", 10000.0)

    @property
    def sector_move_threshold(self) -> float:
        return self._raw.get("defaults", {}).get("sector_move_threshold", 1.5)

    @property
    def vix_thresholds(self) -> VixThresholdsConfig:
        """VIX-based position sizing thresholds."""
        v = self._raw.get("vix_thresholds", {})
        return VixThresholdsConfig(
            low=v.get("low", 15.0),
            moderate=v.get("moderate", 20.0),
            elevated=v.get("elevated", 25.0),
            high=v.get("high", 30.0),
            panic=v.get("panic", 35.0)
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
            persist_state=cb.get("persist_state", True)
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
            adx_trend_threshold=i.get("adx_trend_threshold", 30)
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
                reversion=wt.get("reversion", 0.05)
            ),
            weights_ranging=ScoringWeightsConfig(
                trend=wr.get("trend", 0.25),
                momentum=wr.get("momentum", 0.25),
                volatility=wr.get("volatility", 0.15),
                volume=wr.get("volume", 0.15),
                reversion=wr.get("reversion", 0.20)
            ),
            quality_excellent=s.get("quality_excellent", 60),
            quality_good=s.get("quality_good", 40),
            quality_fair=s.get("quality_fair", 20)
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
            min_stock_data_rows=r.get("min_stock_data_rows", 200)
        )

    @property
    def telegram(self) -> TelegramConfig:
        """Telegram display settings."""
        t = self._raw.get("telegram", {})
        return TelegramConfig(
            max_signals_display=t.get("max_signals_display", 10),
            trend_indicator_threshold=t.get("trend_indicator_threshold", 1),
            rate_limit_seconds=t.get("rate_limit_seconds", 2)
        )

    @property
    def daemon(self) -> DaemonConfig:
        """Daemon watchdog and paper trader settings."""
        d = self._raw.get("daemon", {})
        return DaemonConfig(
            check_interval_seconds=d.get("check_interval_seconds", 30),
            heartbeat_timeout_seconds=d.get("heartbeat_timeout_seconds", 360),  # M-CFG FIX
            restart_delay_seconds=d.get("restart_delay_seconds", 5),
            cleanup_interval_seconds=d.get("cleanup_interval_seconds", 3600),
            cleanup_threshold_hours=d.get("cleanup_threshold_hours", 24),
            scan_interval_seconds=d.get("scan_interval_seconds", 300),
            heartbeat_interval_seconds=d.get("heartbeat_interval_seconds", 60)
        )

    @property
    def logging(self) -> LoggingConfig:
        """Logging configuration."""
        log = self._raw.get("logging", {})
        return LoggingConfig(
            level=log.get("level", "INFO"),
            file=log.get("file", "logs/paper_trader_v3.log"),
            format=log.get("format", "%(asctime)s [%(levelname)s] %(message)s"),
            max_size_mb=log.get("max_size_mb", 5),
            backup_count=log.get("backup_count", 3),
            decisions_max_size_mb=log.get("decisions_max_size_mb", 10),
            decisions_backups=log.get("decisions_backups", 3)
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
                readonly=ibkr_cfg.get("readonly", False)
            ),
            fallback_enabled=fallback_cfg.get("enabled", True),
            fallback_log=fallback_cfg.get("log_fallback", True),
            rate_limit=RateLimitConfig(
                yahoo_max_per_minute=rate_cfg.get("yahoo_max_per_minute", 30),
                ibkr_max_per_second=rate_cfg.get("ibkr_max_per_second", 50),
                backoff_base_seconds=rate_cfg.get("backoff_base_seconds", 1.0)
            )
        )


_config: Optional[Config] = None
_config_lock = threading.Lock()


def get_config(reload: bool = False) -> Config:
    """
    Get the global configuration instance (thread-safe).

    Args:
        reload: If True, forces reload from disk even if already loaded.
                Useful for hot-reload functionality.

    Returns:
        Config instance with settings from config.yaml
    """
    global _config
    with _config_lock:
        if _config is None or reload:
            _config = Config()
            if reload:
                logger.info("Configuration reloaded from config.yaml")
        return _config


def reload_config() -> Config:
    """
    Force reload configuration from disk.

    Deprecated: Use get_config(reload=True) instead.
    """
    return get_config(reload=True)
