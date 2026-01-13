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


@dataclass
class ConstantsConfig:
    trading_days_per_year: int


@dataclass
class RiskConfig:
    """B4 & B5: Circuit breaker risk limits."""
    daily_loss_limit_pct: float  # B4: Halt trading if daily loss exceeds this (e.g., -3.0)
    emergency_drawdown_pct: float  # B5: Create STOP_TRADING if DD exceeds this (e.g., 10.0)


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
    port: int = 7497  # 7497=TWS Paper, 7496=TWS Live, 4002=Gateway Paper, 4001=Gateway Live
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
            "logging", "defaults", "data_source", "smart", "carver",
            "crypto", "vix_thresholds", "signal_thresholds", "market_hours",
            "sector_regime_proxy"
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
            max_position_pct=p.get("max_position_pct", 0.20)
        )

    @property
    def exit(self) -> ExitConfig:
        e = self._raw.get("exit", {})
        ts = e.get("trailing_stop", {})
        return ExitConfig(
            breakeven_pct=e.get("breakeven_pct", 0.75),
            trailing_stop=TrailingStopConfig(
                stock=ts.get("stock", 1.5),
                crypto=ts.get("crypto", 2.0),
                leveraged=ts.get("leveraged", 2.5)
            )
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
            emergency_halt_sleep_seconds=t.get("emergency_halt_sleep_seconds", 60)
        )

    @property
    def constants(self) -> ConstantsConfig:
        c = self._raw.get("constants", {})
        return ConstantsConfig(
            trading_days_per_year=c.get("trading_days_per_year", 252)
        )

    @property
    def risk(self) -> RiskConfig:
        """B4 & B5: Circuit breaker risk limits."""
        r = self._raw.get("risk", {})
        return RiskConfig(
            daily_loss_limit_pct=r.get("daily_loss_limit_pct", -3.0),
            emergency_drawdown_pct=r.get("emergency_drawdown_pct", 10.0)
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
        """Minimum Risk:Reward ratio for trade entry (Carver: >= 1.5 for momentum)."""
        return self._raw.get("entry", {}).get("min_risk_reward", 1.5)

    @property
    def min_efficiency_ratio(self) -> float:
        """Minimum Efficiency Ratio for trade entry (Perry Kaufman).

        ER < 0.15 = choppy market, skip entry
        ER > 0.30 = strong trend, full size
        """
        return self._raw.get("entry", {}).get("min_efficiency_ratio", 0.15)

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
                port=ibkr_cfg.get("port", 7497),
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
