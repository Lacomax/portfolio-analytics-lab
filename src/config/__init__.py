"""
Configuration package for Trading Bot.

Split from monolithic src/config.py (2,747 LOC) into:
- dataclasses.py: All 78 config dataclass definitions
- validation.py: validate_config() fail-fast validation
- loader.py: Config class with @property methods + PROJECT_ROOT/CONFIG_FILE
- singleton.py: get_config() thread-safe singleton
- exceptions.py: ConfigValidationError

All symbols re-exported here for backward compatibility.
"""

# Constants
# All dataclasses (78 total)
from .dataclasses import (
    AdaptiveAtrConfig,
    # API & Defaults
    ApiConfig,
    AutoBlacklistConfig,
    BacktestConfig,
    # Backtest
    BacktestDecisionLoggingConfig,
    BacktestMonteCarloConfig,
    BacktestSlippageConfig,
    BacktestWalkForwardConfig,
    # Portfolio: CARVER
    CarverConfig,
    CfdConfig,
    CircuitBreakerConfig,
    CommissionRates,
    ConstantsConfig,
    CooldownConfig,
    CryptoConfig,
    # Crypto
    CryptoFiltersConfig,
    CurrencyConfig,
    DaemonConfig,
    DataSourceConfig,
    DefaultsConfig,
    EntryConfig,
    # Entry Config
    EntryPortfolioConfig,
    EntryThresholds,
    ExcludedSymbolsConfig,
    ExitConfig,
    ForexConfig,
    FuturesConfig,
    # Portfolio: HYBRID
    HybridCryptoConfig,
    HybridStockConfig,
    # Market Data & IB
    IBDataSourceConfig,
    IBKRConfig,
    # IB Live V4
    IBLiveV4Config,
    # Indicators & Scoring
    IndicatorsConfig,
    LoggingConfig,
    MarketHoursConfig,
    # Market Priority & Exclusions
    MarketPriorityConfig,
    MaxBreakevenConfig,
    MaxConfig,
    # Portfolio: MAX
    MaxEntryAssetConfig,
    MaxPartialExitConfig,
    MaxSizingConfig,
    MaxTieredAssetConfig,
    MaxTieredConfig,
    MaxTimeExitsConfig,
    MaxTrailingConfig,
    # Futures / Forex / CFD
    MetFuturesConfig,
    OvernightCryptoConfig,
    OvernightFlatPositionConfig,
    OvernightHoldingConfig,
    OvernightLossVolatilityConfig,
    OvernightProtectiveConfig,
    # Overnight Holding
    OvernightStockConfig,
    ParquetCacheConfig,
    ParquetRetentionConfig,
    # Cache
    ParquetStalenessConfig,
    PathsConfig,
    PerMarketIndicatorParams,
    # Per-portfolio exit overrides
    PortfolioExitOverrides,
    # Position & Sizing
    PositionConfig,
    RateLimitConfig,
    # Regime
    RegimeConfig,
    # Risk & Circuit Breakers
    RiskConfig,
    # Scan Markets
    ScanMarkets,
    ScoreThresholdsConfig,
    ScoringConfig,
    ScoringWeightsConfig,
    SectorLimitsConfig,
    # Signal-Aware Trailing
    SignalAwareTrailingConfig,
    SignalAwareTrailingV2Config,
    SignalThresholdsConfig,
    # Portfolio: SMART
    SmartConfig,
    # Telegram
    TelegramConfig,
    # Infrastructure
    TimingConfig,
    # Exit & Trailing
    TrailingStopConfig,
    USStocksEntryConfig,
    VixThresholdsConfig,
)

# Exceptions
from .exceptions import ConfigValidationError

# Core class
from .loader import CONFIG_FILE, PROJECT_ROOT, Config

# Singleton
from .singleton import get_config, reload_config

# Validation
from .validation import validate_config

__all__ = [
    # Constants
    "PROJECT_ROOT",
    "CONFIG_FILE",
    # Core
    "Config",
    "get_config",
    "reload_config",
    "ConfigValidationError",
    "validate_config",
    # Dataclasses
    "AutoBlacklistConfig",
    "PositionConfig",
    "EntryThresholds",
    "SectorLimitsConfig",
    "TrailingStopConfig",
    "AdaptiveAtrConfig",
    "ExitConfig",
    "RiskConfig",
    "VixThresholdsConfig",
    "CircuitBreakerConfig",
    "CooldownConfig",
    "OvernightStockConfig",
    "OvernightCryptoConfig",
    "OvernightLossVolatilityConfig",
    "OvernightFlatPositionConfig",
    "OvernightProtectiveConfig",
    "OvernightHoldingConfig",
    "SmartConfig",
    "CarverConfig",
    "MaxEntryAssetConfig",
    "MaxTrailingConfig",
    "MaxBreakevenConfig",
    "MaxPartialExitConfig",
    "MaxTieredAssetConfig",
    "MaxTieredConfig",
    "MaxSizingConfig",
    "MaxTimeExitsConfig",
    "MaxConfig",
    "PortfolioExitOverrides",
    "HybridCryptoConfig",
    "HybridStockConfig",
    "ScoreThresholdsConfig",
    "CryptoFiltersConfig",
    "CryptoConfig",
    "USStocksEntryConfig",
    "MetFuturesConfig",
    "FuturesConfig",
    "ForexConfig",
    "CfdConfig",
    "IBKRConfig",
    "RateLimitConfig",
    "DataSourceConfig",
    "MarketHoursConfig",
    "CurrencyConfig",
    "IndicatorsConfig",
    "PerMarketIndicatorParams",
    "ScoringWeightsConfig",
    "ScoringConfig",
    "SignalThresholdsConfig",
    "RegimeConfig",
    "TelegramConfig",
    "TimingConfig",
    "ConstantsConfig",
    "LoggingConfig",
    "DaemonConfig",
    "PathsConfig",
    "CommissionRates",
    "IBDataSourceConfig",
    "IBLiveV4Config",
    "SignalAwareTrailingConfig",
    "SignalAwareTrailingV2Config",
    "EntryPortfolioConfig",
    "EntryConfig",
    "MarketPriorityConfig",
    "ExcludedSymbolsConfig",
    "ParquetStalenessConfig",
    "ParquetRetentionConfig",
    "ParquetCacheConfig",
    "BacktestDecisionLoggingConfig",
    "BacktestSlippageConfig",
    "BacktestMonteCarloConfig",
    "BacktestWalkForwardConfig",
    "BacktestConfig",
    "ApiConfig",
    "DefaultsConfig",
    "ScanMarkets",
]
