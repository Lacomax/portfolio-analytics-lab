#!/usr/bin/env python3
"""
Configuration loader for Trading Bot.
Loads settings from config.yaml with type hints and validation.
"""

import logging
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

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
    max_futures: int = 4
    max_forex: int = 3
    max_cfds: int = 3
    min_position_value: float = 200.0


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
    file_lock_timeout: int = 10  # Timeout for file lock operations
    thread_timeout: int = 10  # Timeout for thread/future operations
    correlation_cache_seconds: int = (
        600  # Cache TTL for correlation calculations (match config.yaml)
    )


@dataclass
class ConstantsConfig:
    trading_days_per_year: int
    # HIGH FIX: Added missing fields from config.yaml
    min_shares: float = 0.01  # Minimum shares for partial exits
    tick_size_default: float = 0.01  # Default tick size (US stocks/crypto)
    tick_size_european: float = 0.001  # Tick size for European stocks
    batch_timeout_seconds: int = 180  # Timeout for batch operations
    health_check_interval_seconds: int = 300  # Interval between health checks


@dataclass
class RiskConfig:
    """B1, B2, B4 & B5: Risk management settings."""

    daily_loss_limit_pct: (
        float  # B4: Halt trading if daily loss exceeds this (e.g., -3.0)
    )
    emergency_drawdown_pct: (
        float  # B5: Create STOP_TRADING if DD exceeds this (e.g., 10.0)
    )
    correlation_threshold_stock: float = (
        0.70  # B1: Max correlation between stock positions
    )
    cooling_consecutive_losses: int = 3  # B2: Consecutive losses to trigger cooling
    cooling_period_seconds: int = 7200  # B2: Cooling period duration (2 hours)
    # 2026-01-31: Added missing fields from config.yaml
    min_correlation_data_points: int = (
        20  # Minimum data points for correlation calculation
    )
    min_correlation_combined: int = 10  # Minimum combined data length for correlation


@dataclass
class VixThresholdsConfig:
    """VIX-based position sizing thresholds."""

    low: float = 15.0  # Below: Complacent market, normal trading
    moderate: float = 20.0  # 15-20: Mild volatility, normal trading
    elevated: float = 25.0  # 20-25: Elevated volatility, reduced sizing
    high: float = 30.0  # Above 30: HIGH FEAR - halt new positions
    panic: float = 35.0  # Above 35: PANIC - exit mode only


@dataclass
class CircuitBreakerConfig:
    """Unified circuit breaker configuration.

    All values loaded from config.yaml circuit_breakers section.
    Individual toggles allow disabling specific breakers (B4 handles daily per-portfolio).
    """

    enabled: bool
    # Thresholds (required - loaded from YAML)
    daily_loss_pct: float  # -X% daily loss -> halt until next day
    weekly_loss_pct: float  # -X% weekly loss -> halt until Monday
    max_drawdown_pct: float  # -X% from peak -> halt indefinitely
    vix_halt_level: float  # VIX > X -> no new entries
    portfolio_heat_max_pct: float  # Max total risk % if all stops hit
    daily_reset_hour_utc: int  # Hour (UTC) to reset daily tracking
    weekly_reset_day: int  # Day of week to reset weekly (0=Monday)
    persist_state: bool  # Save/restore state to JSON
    # Individual breaker toggles (optional - with defaults)
    # B4 handles daily loss per-portfolio, so we disable here to avoid duplication
    check_daily_loss: bool = False  # Disabled - B4 handles per-portfolio
    check_weekly_loss: bool = False  # Disabled - redundant with B4
    check_max_drawdown: bool = False  # Disabled - B5 handles per-portfolio
    check_vix: bool = True  # Enabled - global VIX halt useful
    check_heat: bool = True  # Enabled - portfolio heat per-portfolio
    # Dynamic VaR-based thresholds (adapts to market volatility)
    dynamic_var_mode: bool = False  # VaR-based dynamic thresholds
    var_confidence: float = 0.95
    var_lookback_days: int = 60
    var_multiplier: float = 2.0


# =============================================================================
# OVERNIGHT HOLDING CONFIG (2026-01-31)
# =============================================================================


@dataclass
class OvernightStockConfig:
    """Overnight holding settings for stocks."""

    hold_monday: bool = True
    hold_tuesday: bool = True
    hold_wednesday: bool = True
    hold_thursday: bool = True
    hold_friday: bool = False  # Never hold over weekend
    friday_close_time: str = "15:30"  # Close all stocks by 3:30 PM ET
    friday_close_minutes_before: int = 30  # Close N min before each market's close
    friday_close_times: dict = field(default_factory=lambda: {"default": "15:30"})


@dataclass
class OvernightCryptoConfig:
    """Overnight holding settings for crypto."""

    ignore_day_of_week: bool = True  # Crypto is 24/7, no day-based rules
    keep_existing_24h_max: bool = True  # Preserve existing 24h max hold time


@dataclass
class OvernightLossVolatilityConfig:
    """Protective close rule: close if losing + high volatility."""

    enabled: bool = False
    min_loss_pct: float = 0.0  # Position must be in loss (P&L < 0%)
    vix_threshold: float = 25.0  # VIX > 25 = high volatility
    atr_percentile: int = 80  # Or ATR > 80th percentile


@dataclass
class OvernightFlatPositionConfig:
    """Protective close rule: close flat positions."""

    enabled: bool = False
    max_movement_pct: float = 0.5  # Position moved < ±0.5%
    min_hold_hours: int = 4  # After holding 4+ hours


@dataclass
class OvernightProtectiveConfig:
    """Protective close rules for overnight holding."""

    enabled: bool = False
    loss_volatility: OvernightLossVolatilityConfig = None
    flat_position: OvernightFlatPositionConfig = None

    def __post_init__(self):
        if self.loss_volatility is None:
            self.loss_volatility = OvernightLossVolatilityConfig()
        if self.flat_position is None:
            self.flat_position = OvernightFlatPositionConfig()


@dataclass
class OvernightHoldingConfig:
    """Overnight holding strategy configuration.

    Captures overnight gains while maintaining protective rules:
    - Stocks: Hold Mon-Thu overnight, close Friday only
    - Crypto: Hold indefinitely (24/7 market)
    - Protective rules: Close losing+volatile or flat positions
    """

    enabled: bool = True
    stocks: OvernightStockConfig = None
    crypto: OvernightCryptoConfig = None
    protective_close: OvernightProtectiveConfig = None

    def __post_init__(self):
        if self.stocks is None:
            self.stocks = OvernightStockConfig()
        if self.crypto is None:
            self.crypto = OvernightCryptoConfig()
        if self.protective_close is None:
            self.protective_close = OvernightProtectiveConfig()


@dataclass
class MetFuturesConfig:
    """CME Micro Ether Futures (MET) settings."""

    enabled: bool = True
    multiplier: float = 0.1  # ETH per contract
    margin_per_contract: float = 500.0  # Approximate initial margin USD
    commission_per_contract: float = 0.25  # Per side commission
    commission_min: float = 0.50  # Minimum commission per order
    roll_days_before_expiry: int = 5  # Auto-roll N days before expiry


@dataclass
class FuturesConfig:
    """Futures configuration (all contracts)."""

    mode: str = "paper"  # "paper" or "live"
    max_hold_hours: int = 48  # Time exit for non-crypto futures
    met: MetFuturesConfig = None

    def __post_init__(self):
        if self.met is None:
            self.met = MetFuturesConfig()


@dataclass
class ForexConfig:
    """Forex configuration."""

    mode: str = "paper"  # "paper" or "live"
    commission_bps: float = 0.20  # Basis points on notional
    commission_min: float = 2.00  # Minimum commission per order ($)
    max_hold_hours: int = 48  # Time exit for forex positions
    trailing_atr_multiplier: float = 2.0  # ATR trailing stop multiplier


@dataclass
class CfdConfig:
    """CFD index configuration."""

    mode: str = "paper"  # "paper" or "live"
    max_hold_hours: int = 48  # Time exit for CFD positions
    margin_buffer: float = 1.2  # Buffer multiplier for margin
    trailing_atr_multiplier: float = 2.0  # ATR trailing stop multiplier
    max_notional_pct: float = 100.0  # Cap notional at 100% of equity


@dataclass
class MarketHoursConfig:
    """Market hours and volatility window settings."""

    us_open: str = "09:30"
    us_close: str = "16:00"
    avoid_opening_minutes: int = 30
    avoid_closing_minutes: int = 30
    eod_close_minutes: int = 15  # Close positions N min before market close
    avoid_lunch_start: str = "12:00"
    avoid_lunch_end: str = "13:00"
    friday_early_close: str = "14:00"


@dataclass
class SmartConfig:
    """SMART portfolio settings (A1-A5 advanced trading features)."""

    partial_exit_pct: float = 2.5  # A1: Take 50% profit at +2.5%
    momentum_bars: int = 0  # A2: DISABLED (late entries miss moves)
    volume_multiplier: float = 1.3  # A3: Volume > N x average
    max_hold_hours: int = 48  # A4: Exit after N hours
    min_partial_exit_shares: float = 0.01  # Minimum shares for partial exits
    time_exit_min_profit_pct: float = 1.0  # Min profit % to hold past max_hold_hours
    dynamic_sizing_enabled: bool = (
        False  # A5: DISABLED (score-size correlation non-linear)
    )
    score_size_excellent: int = 80  # Score >= 80: 100% of base size
    score_size_good: int = 60  # Score >= 60: 75% of base size
    score_size_fair: int = 40  # Score >= 40: 50% of base size


@dataclass
class CarverConfig:
    """CARVER portfolio settings (Volatility Targeting + Kelly + Transitions)."""

    # ATR-based position sizing
    atr_risk_pct: float = 1.0  # Risk 1% of equity per trade
    atr_multiplier: float = 1.5  # Stop at 1.5x ATR distance
    max_position_pct: float = 0.2  # Max 20% of equity per position
    # Half-Kelly criterion
    kelly_min_trades: int = 20  # Minimum trades before using Kelly
    kelly_default_fraction: float = 0.02  # Default 2% if not enough trades
    kelly_max_fraction: float = 0.10  # Cap Kelly at 10% max
    # Transition state multipliers
    bull_early_multiplier: float = 1.0
    bull_established_multiplier: float = 1.0
    bull_late_multiplier: float = 0.5
    bear_early_multiplier: float = 1.0
    bear_established_multiplier: float = 1.0
    bear_late_multiplier: float = 0.5
    sideways_multiplier: float = 0.7
    # Transition detection thresholds
    early_transition_days: int = 5
    late_bull_rsi: int = 70
    late_bear_rsi: int = 30
    late_bull_sma_extension: float = 1.05
    late_bear_sma_extension: float = 0.95


@dataclass
class MaxEntryAssetConfig:
    """MAX portfolio entry thresholds for a single asset class."""

    min_quality: str = "GOOD"
    min_score: int = 45
    dynamic_rr: bool = True
    rr_high_vol: float = 2.0
    rr_normal_vol: float = 1.5
    rr_low_vol: float = 1.2
    min_rr_ratio: float = 1.2


@dataclass
class MaxTrailingConfig:
    """MAX portfolio trailing stop ATR multipliers."""

    crypto: float = 1.5
    stock: float = 2.5
    leveraged: float = 3.0


@dataclass
class MaxBreakevenConfig:
    """MAX portfolio breakeven thresholds by asset class."""

    crypto_pct: float = 1.25
    stock_pct: float = 1.25


@dataclass
class MaxPartialExitConfig:
    """MAX portfolio partial exit settings."""

    crypto_pct: float = 2.0
    stock_pct: float = 1.5
    exit_fraction: float = 0.5


@dataclass
class MaxTieredAssetConfig:
    """MAX portfolio tiered trailing for a single asset class."""

    tier1_profit_pct: float = 1.5
    tier1_multiplier: float = 1.0
    tier2_profit_pct: float = 3.0
    tier2_multiplier: float = 0.75


@dataclass
class MaxTieredConfig:
    """MAX portfolio tiered trailing settings."""

    enabled: bool = True
    crypto: MaxTieredAssetConfig = None
    stock: MaxTieredAssetConfig = None

    def __post_init__(self):
        if self.crypto is None:
            self.crypto = MaxTieredAssetConfig(
                tier1_profit_pct=2.0, tier2_profit_pct=4.0
            )
        if self.stock is None:
            self.stock = MaxTieredAssetConfig()


@dataclass
class MaxSizingConfig:
    """MAX portfolio position sizing settings."""

    use_carver: bool = True
    atr_risk_pct: float = 1.0
    kelly_enabled: bool = True
    kelly_min_trades: int = 20
    kelly_default: float = 0.02
    kelly_max: float = 0.10


@dataclass
class MaxTimeExitsConfig:
    """MAX portfolio time exit settings."""

    crypto_max_hold_hours: int = 24
    stock_max_hold_hours: int = 48


@dataclass
class MaxConfig:
    """MAX portfolio settings (CPCV-optimized parameters)."""

    enabled: bool = True
    entry_crypto: MaxEntryAssetConfig = None
    entry_stock: MaxEntryAssetConfig = None
    trailing: MaxTrailingConfig = None
    breakeven: MaxBreakevenConfig = None
    partial_exit: MaxPartialExitConfig = None
    tiered: MaxTieredConfig = None
    sizing: MaxSizingConfig = None
    time_exits: MaxTimeExitsConfig = None

    def __post_init__(self):
        if self.entry_crypto is None:
            self.entry_crypto = MaxEntryAssetConfig(
                min_score=45,
                rr_high_vol=2.0,
                rr_normal_vol=1.5,
                rr_low_vol=1.2,
                min_rr_ratio=1.2,
            )
        if self.entry_stock is None:
            self.entry_stock = MaxEntryAssetConfig(
                min_score=50,
                rr_high_vol=2.5,
                rr_normal_vol=2.0,
                rr_low_vol=1.5,
                min_rr_ratio=1.5,
            )
        if self.trailing is None:
            self.trailing = MaxTrailingConfig()
        if self.breakeven is None:
            self.breakeven = MaxBreakevenConfig()
        if self.partial_exit is None:
            self.partial_exit = MaxPartialExitConfig()
        if self.tiered is None:
            self.tiered = MaxTieredConfig()
        if self.sizing is None:
            self.sizing = MaxSizingConfig()
        if self.time_exits is None:
            self.time_exits = MaxTimeExitsConfig()


@dataclass
class CooldownConfig:
    """Smart cooldown system settings (Enhanced B2)."""

    enabled: bool = True
    consecutive_losses_threshold: int = 3
    min_loss_dollars: float = -3.0
    cooldown_duration_minutes: int = 30
    exclude_breakeven: bool = True
    breakeven_range: list[float] = None

    def __post_init__(self):
        if self.breakeven_range is None:
            self.breakeven_range = [-0.50, 0.50]


@dataclass
class CryptoFiltersConfig:
    """Crypto-specific filter overrides."""

    min_score: int = 55
    min_rr_ratio: float = 1.1
    momentum_bars: int = 1
    volume_multiplier: float = 1.3
    use_regime_filter: bool = False
    min_efficiency_ratio: float = 0.30


@dataclass
class CryptoConfig:
    """Crypto evaluation settings."""

    correlation_threshold: float = 0.90
    max_hold_hours: int = 24
    priority: list[str] = None
    filters: CryptoFiltersConfig = None

    def __post_init__(self):
        if self.priority is None:
            self.priority = [
                "BTC-USD",
                "ETH-USD",
                "SOL-USD",
                "AVAX-USD",
                "DOT-USD",
                "NEAR-USD",
                "ATOM-USD",
                "LINK-USD",
                "UNI-USD",
                "AAVE-USD",
                "LTC-USD",
                "BCH-USD",
                "XRP-USD",
                "ADA-USD",
                "MATIC-USD",
                "FET-USD",
                "RENDER-USD",
                "AXS-USD",
                "SAND-USD",
                "MANA-USD",
                "BNB-USD",
                "SHIB-USD",
            ]
        if self.filters is None:
            self.filters = CryptoFiltersConfig()


@dataclass
class HybridCryptoConfig:
    """HYBRID portfolio crypto path: same strategy as MAX crypto."""

    min_score: int = 45
    dynamic_rr: bool = True
    rr_high_vol: float = 2.0  # Same as MAX crypto
    rr_normal_vol: float = 1.5  # Same as MAX crypto
    rr_low_vol: float = 1.2  # Same as MAX crypto


@dataclass
class HybridStockConfig:
    """HYBRID portfolio stock path: CARVER filters + dynamic R:R."""

    min_score: int = 40
    dynamic_rr: bool = True
    rr_high_vol: float = 2.0  # VIX > 25
    rr_normal_vol: float = 1.6  # VIX 15-25
    rr_low_vol: float = 1.4  # VIX < 15


@dataclass
class ScoreThresholdsConfig:
    """Entry score thresholds per portfolio."""

    conservative_quality: str = "GOOD"
    conservative_score: int = 45
    hybrid_quality: str = "GOOD"
    hybrid_score: int = 40
    smart_quality: str = "GOOD"
    smart_score: int = 45
    carver_quality: str = "GOOD"
    carver_score: int = 45
    min_risk_reward: float = 1.2
    min_efficiency_ratio: float = 0.2


@dataclass
class USStocksEntryConfig:
    """US stocks stricter entry filters."""

    min_score: int = 50
    min_efficiency_ratio: float = 0.20
    require_sector_regime: bool = True


@dataclass
class SignalThresholdsConfig:
    """Signal scoring thresholds (score range -100 to +100)."""

    strong_long: int = 40
    long: int = 15
    neutral_low: int = -14
    short: int = -39
    strong_short: int = -40


@dataclass
class ApiConfig:
    """REST API server settings."""

    port: int = 8080
    host: str = "127.0.0.1"
    rate_limit_requests: int = 100
    rate_limit_window_seconds: int = 60
    max_request_size_mb: int = 10
    request_timeout_seconds: int = 30
    simulation_initial_capital: float = 10000.0
    simulation_commission_pct: float = 0.0014
    simulation_slippage_pct: float = 0.0002


@dataclass
class CommissionRates:
    rate_pct: float | None = None
    per_share: float | None = None
    min_usd: float = 1.0
    max_pct: float | None = None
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
    drawdown_alert_thresholds: list[int] = None  # [2, 5, 10]
    drawdown_check_interval_seconds: int = 900  # 15 minutes
    notification_check_interval_seconds: int = 30
    startup_delay_seconds: int = 3
    daily_summary_hour: int = 18
    max_positions_per_portfolio: int = 5
    max_positions_summary: int = 3
    max_trades_display: int = 8
    # 2026-01-31: Fixed default to match config.yaml (was 5, now 6)
    max_signals_per_market: int = 6
    send_timeout_seconds: int = 10
    # 2026-01-31: Added missing fields from config.yaml
    max_signals_nav: int = 10  # Max signals in nav callback
    max_sectors_display: int = 10  # Max sectors in /sectors command
    file_timeout_seconds: int = 10  # Timeout for file read operations
    drawdown_first_check_seconds: int = 60  # First drawdown check after startup
    notification_first_check_seconds: int = 10  # First notification check after startup
    analysis_days: int = 45  # Days of data for /check analysis
    min_bars_analysis: int = 100  # Minimum bars required for analysis
    # 2026-01-31: Added performance tuning fields
    state_cache_ttl_seconds: int = 5  # State cache freshness
    rate_limit_cleanup_seconds: int = 3600  # Rate limit cache cleanup interval
    button_callback_timeout_seconds: int = 30  # Button callback processing timeout

    def __post_init__(self):
        if self.drawdown_alert_thresholds is None:
            self.drawdown_alert_thresholds = [2, 5, 10]


@dataclass
class LoggingConfig:
    """Logging settings."""

    level: str = "INFO"
    file: str = "logs/paper_trader_v4.log"
    format: str = "%(asctime)s [%(levelname)s] %(message)s"
    json_format: bool = False  # Structured JSON logging (machine-parseable)
    max_size_mb: int = 5  # Rotate main log at this size
    backup_count: int = 3  # Number of backup files to keep
    decisions_max_size_mb: int = 10  # Rotate decisions.jsonl at this size
    decisions_backups: int = 3  # Number of decision backups


@dataclass
class DaemonConfig:
    """Daemon watchdog and paper trader settings."""

    check_interval_seconds: int = 30
    heartbeat_timeout_seconds: int = 360  # M-CFG FIX: Align with config.yaml (was 120)
    restart_delay_seconds: int = 5
    # Paper trader daemon settings
    cleanup_interval_seconds: int = 3600  # Periodic cleanup interval (1 hour)
    cleanup_threshold_hours: int = 24  # Remove data older than this
    scan_interval_seconds: int = 300  # Default scan interval (5 minutes)
    heartbeat_interval_seconds: int = 60  # Heartbeat update interval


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


@dataclass
class IBLiveV4Config:
    """IBKR Live V4 trader settings (ib_live_v4.py)."""

    enabled: bool = True
    portfolio: str = "CARVER"
    host: str = "127.0.0.1"
    port: int = 4002
    client_id: int = 10
    timeout: int = 30
    use_virtual_equity: bool = True
    virtual_initial_capital: float = 10000.0
    scan_interval: int = 300
    trailing_update_interval: int = 60
    order_monitor_interval: int = 60
    reconcile_interval: int = 300
    bracket_order_timeout: int = 10
    stop_max_failures: int = 3
    order_max_retries: int = 3
    fill_timeout_seconds: int = 30
    max_reconnect_attempts: int = 5
    zombie_wait_seconds: int = 30
    connection_check_cycles: int = 10
    state_file: str = "data/ib_live_v4.json"
    decisions_file: str = "data/ib_live_v4_decisions.jsonl"
    heartbeat_file: str = "data/heartbeat_ib_live_v4.json"


@dataclass
class CurrencyConfig:
    """Currency conversion rates for international stocks.

    Maps exchange suffix (e.g. '.T', '.L') to USD conversion rate.
    Rates represent: 1 local currency unit = X USD.
    """

    rates: dict[str, float] = None

    def __post_init__(self):
        if self.rates is None:
            # Fallback defaults matching config.yaml
            self.rates = {
                ".T": 0.0067,
                ".HK": 0.128,
                ".L": 0.0127,
                ".PA": 1.08,
                ".DE": 1.08,
                ".MI": 1.08,
                ".MC": 1.08,
                ".AS": 1.08,
                ".SW": 1.12,
                ".SI": 0.74,
                ".NS": 0.012,
                ".KS": 0.00077,
                ".AX": 0.65,
                ".JO": 0.055,
                ".SN": 0.0011,
                ".BA": 0.001,
            }


# =============================================================================
# ENTRY CONFIG (Consolidated entry thresholds + sub-configs)
# =============================================================================


@dataclass(frozen=True)
class EntryPortfolioConfig:
    """Entry thresholds for a single portfolio."""

    min_quality: str = "GOOD"
    min_score: int = 45


@dataclass(frozen=True)
class EntryConfig:
    """Consolidated entry configuration for all portfolios.

    Groups per-portfolio thresholds, hybrid crypto/stock dynamic R:R,
    US stocks stricter filters, and common filters.
    """

    conservative: EntryPortfolioConfig = None
    hybrid: EntryPortfolioConfig = None
    smart: EntryPortfolioConfig = None
    carver: EntryPortfolioConfig = None
    hybrid_crypto: HybridCryptoConfig = None
    hybrid_stock: HybridStockConfig = None
    us_stocks: USStocksEntryConfig = None
    min_risk_reward: float = 1.2
    min_efficiency_ratio: float = 0.2

    def __post_init__(self):
        if self.conservative is None:
            object.__setattr__(self, "conservative", EntryPortfolioConfig(min_score=45))
        if self.hybrid is None:
            object.__setattr__(self, "hybrid", EntryPortfolioConfig(min_score=40))
        if self.smart is None:
            object.__setattr__(self, "smart", EntryPortfolioConfig(min_score=45))
        if self.carver is None:
            object.__setattr__(self, "carver", EntryPortfolioConfig(min_score=45))
        if self.hybrid_crypto is None:
            object.__setattr__(self, "hybrid_crypto", HybridCryptoConfig())
        if self.hybrid_stock is None:
            object.__setattr__(self, "hybrid_stock", HybridStockConfig())
        if self.us_stocks is None:
            object.__setattr__(self, "us_stocks", USStocksEntryConfig())


# =============================================================================
# MARKET PRIORITY CONFIG
# =============================================================================


@dataclass(frozen=True)
class MarketPriorityConfig:
    """Market scanning priority order based on performance analysis."""

    order: list[str] = None

    def __post_init__(self):
        if self.order is None:
            object.__setattr__(
                self,
                "order",
                ["international", "leveraged", "crypto", "us_stocks"],
            )


# =============================================================================
# EXCLUDED SYMBOLS CONFIG
# =============================================================================


@dataclass(frozen=True)
class ExcludedSymbolsConfig:
    """Symbols excluded from trading based on backtest results."""

    quantum: list[str] = None
    crypto: list[str] = None

    def __post_init__(self):
        if self.quantum is None:
            object.__setattr__(
                self, "quantum", ["IONQ", "RGTI", "QBTS", "ARQQ", "QUBT"]
            )
        if self.crypto is None:
            object.__setattr__(self, "crypto", ["DOGE-USD", "GALA-USD", "ETC-USD"])

    @property
    def all_excluded(self) -> list[str]:
        """Return all excluded symbols as a flat list."""
        return list(self.quantum) + list(self.crypto)


# =============================================================================
# SIGNAL-AWARE TRAILING CONFIG (V1 + V2)
# =============================================================================


@dataclass(frozen=True)
class SignalAwareTrailingConfig:
    """Signal-aware trailing stop settings (V1 - disabled by default)."""

    enabled: bool = False
    portfolios: list[str] = None
    max_resets_per_position: int = 2
    cooldown_minutes: int = 30
    min_score_for_reset: int = 20

    def __post_init__(self):
        if self.portfolios is None:
            object.__setattr__(self, "portfolios", ["hybrid", "smart", "carver"])


@dataclass(frozen=True)
class SignalAwareTrailingV2Config:
    """Signal-aware trailing V2: exit only if opposing signal exists."""

    enabled: bool = True
    portfolios: list[str] = None
    max_holds_per_position: int = 3
    cooldown_minutes: int = 30
    min_opposing_score: int = 25

    def __post_init__(self):
        if self.portfolios is None:
            object.__setattr__(self, "portfolios", ["hybrid", "smart", "carver"])


# =============================================================================
# PARQUET CACHE CONFIG
# =============================================================================


@dataclass(frozen=True)
class ParquetStalenessConfig:
    """Staleness thresholds for parquet cache (seconds before re-fetch)."""

    intraday: int = 300
    daily: int = 3600


@dataclass(frozen=True)
class ParquetRetentionConfig:
    """Data retention for parquet cache (days to keep)."""

    intraday: int = 60
    daily: int = 730


@dataclass(frozen=True)
class ParquetCacheConfig:
    """Parquet-based historical data cache settings."""

    enabled: bool = True
    cache_dir: str = "data/cache"
    staleness: ParquetStalenessConfig = None
    retention_days: ParquetRetentionConfig = None
    compression: str = "snappy"
    row_group_size: int = 50000

    def __post_init__(self):
        if self.staleness is None:
            object.__setattr__(self, "staleness", ParquetStalenessConfig())
        if self.retention_days is None:
            object.__setattr__(self, "retention_days", ParquetRetentionConfig())


# =============================================================================
# BACKTEST CONFIG
# =============================================================================


@dataclass(frozen=True)
class BacktestDecisionLoggingConfig:
    """Backtest decision logging settings."""

    enabled: bool = True
    output_dir: str = "backtests/logs"
    max_size_mb: int = 100


@dataclass(frozen=True)
class BacktestSlippageConfig:
    """Non-linear slippage model for backtests."""

    model: str = "non_linear"
    base_pct: float = 0.0002
    impact_multiplier: float = 0.1
    size_threshold: float = 0.01
    crypto_penalty: float = 0.0002
    leveraged_penalty: float = 0.0001
    max_slippage_pct: float = 0.01


@dataclass(frozen=True)
class BacktestMonteCarloConfig:
    """Monte Carlo risk analysis settings for backtests."""

    enabled: bool = True
    num_simulations: int = 5000
    confidence_level: float = 0.95
    min_trades_required: int = 10


@dataclass(frozen=True)
class BacktestWalkForwardConfig:
    """Walk-forward validation settings for backtests."""

    enabled: bool = False
    train_months: int = 3
    test_months: int = 1
    step_months: int = 1
    min_train_trades: int = 20
    min_test_trades: int = 10
    max_overfitting_pct: int = 20


@dataclass(frozen=True)
class BacktestConfig:
    """Backtest engine settings."""

    initial_capital: float = 10000.0
    position_size_pct: float = 0.20
    max_positions: int = 5
    stop_loss_pct: float = 0.08
    take_profit_pct: float = 0.15
    max_bars_held: int = 50
    use_percentage_commission: bool = True
    commission_pct: float = 0.0014
    slippage_pct: float = 0.0002
    pyramiding: int = 1
    decision_logging: BacktestDecisionLoggingConfig = None
    slippage: BacktestSlippageConfig = None
    monte_carlo: BacktestMonteCarloConfig = None
    walk_forward: BacktestWalkForwardConfig = None

    def __post_init__(self):
        if self.decision_logging is None:
            object.__setattr__(
                self, "decision_logging", BacktestDecisionLoggingConfig()
            )
        if self.slippage is None:
            object.__setattr__(self, "slippage", BacktestSlippageConfig())
        if self.monte_carlo is None:
            object.__setattr__(self, "monte_carlo", BacktestMonteCarloConfig())
        if self.walk_forward is None:
            object.__setattr__(self, "walk_forward", BacktestWalkForwardConfig())


# =============================================================================
# DEFAULTS CONFIG
# =============================================================================


@dataclass(frozen=True)
class DefaultsConfig:
    """Default values for the trading bot."""

    initial_capital: float = 10000.0
    sector_move_threshold: float = 1.5
    sector_exit_min_profit_pct: float = 2.0


class ConfigValidationError(Exception):
    """Raised when configuration validation fails."""

    pass


def validate_config(config: dict[str, Any]) -> None:
    """
    Validate config values have correct types and ranges.

    This function performs fail-fast validation:
    - Type validation: Ensures numeric values are numbers, not strings
    - Range validation: Ensures values are within acceptable bounds
    - Order validation: Ensures ordered thresholds are in correct sequence

    Args:
        config: Raw config dictionary loaded from YAML

    Raises:
        ConfigValidationError: If any validation check fails

    Examples of issues caught:
        - timing.scan_interval_seconds = 0 (would cause infinite loop)
        - indicators.atr_period = 0 (would cause division by zero)
        - positions.max_position_pct = 1.5 (should be 0-1)
        - vix_thresholds not in ascending order
    """
    errors: list[str] = []

    # =========================================================================
    # TIMING VALIDATION (Critical: prevents infinite loops)
    # =========================================================================
    timing = config.get("timing", {})

    scan_interval = timing.get("scan_interval_seconds", 60)
    if not isinstance(scan_interval, (int, float)):
        errors.append(
            f"timing.scan_interval_seconds must be a number, got {type(scan_interval).__name__}: {scan_interval}"
        )
    elif scan_interval <= 0:
        errors.append(
            f"timing.scan_interval_seconds must be > 0 to avoid infinite loop, got {scan_interval}"
        )

    cooldown_minutes = timing.get("cooldown_minutes", 30)
    if not isinstance(cooldown_minutes, (int, float)):
        errors.append(
            f"timing.cooldown_minutes must be a number, got {type(cooldown_minutes).__name__}: {cooldown_minutes}"
        )
    elif cooldown_minutes < 0:
        errors.append(f"timing.cooldown_minutes must be >= 0, got {cooldown_minutes}")

    price_cache = timing.get("price_cache_seconds", 30)
    if not isinstance(price_cache, (int, float)):
        errors.append(
            f"timing.price_cache_seconds must be a number, got {type(price_cache).__name__}: {price_cache}"
        )
    elif price_cache < 0:
        errors.append(f"timing.price_cache_seconds must be >= 0, got {price_cache}")

    # =========================================================================
    # INDICATORS VALIDATION (Critical: prevents division by zero)
    # =========================================================================
    indicators = config.get("indicators", {})

    atr_period = indicators.get("atr_period", 14)
    if not isinstance(atr_period, int):
        errors.append(
            f"indicators.atr_period must be an int, got {type(atr_period).__name__}: {atr_period}"
        )
    elif atr_period <= 0:
        errors.append(
            f"indicators.atr_period must be > 0 to avoid division by zero, got {atr_period}"
        )

    rsi_period = indicators.get("rsi_period", 14)
    if not isinstance(rsi_period, int):
        errors.append(
            f"indicators.rsi_period must be an int, got {type(rsi_period).__name__}: {rsi_period}"
        )
    elif rsi_period <= 0:
        errors.append(f"indicators.rsi_period must be > 0, got {rsi_period}")

    # Other indicator periods that must be positive integers
    for period_name in [
        "sma_fast",
        "sma_medium",
        "sma_slow",
        "ema_fast",
        "ema_medium",
        "ema_trend",
        "macd_fast",
        "macd_slow",
        "macd_signal",
        "bollinger_period",
        "volume_avg_bars",
        "efficiency_ratio_period",
    ]:
        period_value = indicators.get(period_name)
        if period_value is not None:
            if not isinstance(period_value, int):
                errors.append(
                    f"indicators.{period_name} must be an int, got {type(period_value).__name__}: {period_value}"
                )
            elif period_value <= 0:
                errors.append(
                    f"indicators.{period_name} must be > 0, got {period_value}"
                )

    bollinger_std = indicators.get("bollinger_std", 2.0)
    if not isinstance(bollinger_std, (int, float)):
        errors.append(
            f"indicators.bollinger_std must be a number, got {type(bollinger_std).__name__}: {bollinger_std}"
        )
    elif bollinger_std <= 0:
        errors.append(f"indicators.bollinger_std must be > 0, got {bollinger_std}")

    # =========================================================================
    # PERCENTAGE RANGE VALIDATION (0 to 1)
    # =========================================================================
    percentage_fields = [
        (
            "positions.max_position_pct",
            config.get("positions", {}).get("max_position_pct"),
        ),
        (
            "risk.correlation_threshold_stock",
            config.get("risk", {}).get("correlation_threshold_stock"),
        ),
        (
            "crypto.correlation_threshold",
            config.get("crypto", {}).get("correlation_threshold"),
        ),
        ("carver.atr_risk_pct", config.get("carver", {}).get("atr_risk_pct")),
        ("carver.max_position_pct", config.get("carver", {}).get("max_position_pct")),
        (
            "entry.min_efficiency_ratio",
            config.get("entry", {}).get("min_efficiency_ratio"),
        ),
    ]

    for path, value in percentage_fields:
        if value is not None:
            if not isinstance(value, (int, float)):
                errors.append(
                    f"{path} must be a number, got {type(value).__name__}: {value}"
                )
            elif not 0 <= value <= 1:
                errors.append(f"{path} must be between 0 and 1, got {value}")

    # =========================================================================
    # VIX THRESHOLDS ORDER VALIDATION (must be ascending)
    # =========================================================================
    vix = config.get("vix_thresholds", {})
    if vix:
        vix_low = vix.get("low", 15)
        vix_moderate = vix.get("moderate", 20)
        vix_elevated = vix.get("elevated", 25)
        vix_high = vix.get("high", 30)
        vix_panic = vix.get("panic", 35)

        # Type validation
        for name, val in [
            ("low", vix_low),
            ("moderate", vix_moderate),
            ("elevated", vix_elevated),
            ("high", vix_high),
            ("panic", vix_panic),
        ]:
            if not isinstance(val, (int, float)):
                errors.append(
                    f"vix_thresholds.{name} must be a number, got {type(val).__name__}: {val}"
                )

        # Order validation
        thresholds = [vix_low, vix_moderate, vix_elevated, vix_high, vix_panic]
        if all(isinstance(t, int | float) for t in thresholds) and thresholds != sorted(
            thresholds
        ):
            errors.append(
                f"vix_thresholds must be in ascending order (low < moderate < elevated < high < panic), got: {thresholds}"
            )

    # =========================================================================
    # POSITIONS VALIDATION
    # =========================================================================
    positions = config.get("positions", {})

    max_total = positions.get("max_total", 10)
    if not isinstance(max_total, int):
        errors.append(
            f"positions.max_total must be an int, got {type(max_total).__name__}: {max_total}"
        )
    elif max_total < 1:
        errors.append(f"positions.max_total must be >= 1, got {max_total}")

    max_stocks = positions.get("max_stocks", 9)
    if not isinstance(max_stocks, int):
        errors.append(
            f"positions.max_stocks must be an int, got {type(max_stocks).__name__}: {max_stocks}"
        )
    elif max_stocks < 0:
        errors.append(f"positions.max_stocks must be >= 0, got {max_stocks}")

    max_crypto = positions.get("max_crypto", 4)
    if not isinstance(max_crypto, int):
        errors.append(
            f"positions.max_crypto must be an int, got {type(max_crypto).__name__}: {max_crypto}"
        )
    elif max_crypto < 0:
        errors.append(f"positions.max_crypto must be >= 0, got {max_crypto}")

    # =========================================================================
    # EXIT VALIDATION
    # =========================================================================
    exit_config = config.get("exit", {})

    breakeven_pct = exit_config.get("breakeven_pct", 0.75)
    if not isinstance(breakeven_pct, (int, float)):
        errors.append(
            f"exit.breakeven_pct must be a number, got {type(breakeven_pct).__name__}: {breakeven_pct}"
        )
    elif breakeven_pct < 0:
        errors.append(f"exit.breakeven_pct must be >= 0, got {breakeven_pct}")

    trailing_stop = exit_config.get("trailing_stop", {})
    for asset_type in ["stock", "crypto", "leveraged"]:
        ts_value = trailing_stop.get(asset_type)
        if ts_value is not None:
            if not isinstance(ts_value, (int, float)):
                errors.append(
                    f"exit.trailing_stop.{asset_type} must be a number, got {type(ts_value).__name__}: {ts_value}"
                )
            elif ts_value <= 0:
                errors.append(
                    f"exit.trailing_stop.{asset_type} must be > 0, got {ts_value}"
                )

    # =========================================================================
    # CIRCUIT BREAKERS VALIDATION
    # =========================================================================
    cb = config.get("circuit_breakers", {})
    if cb:
        daily_loss = cb.get("daily_loss_pct", 2.0)
        if not isinstance(daily_loss, (int, float)):
            errors.append(
                f"circuit_breakers.daily_loss_pct must be a number, got {type(daily_loss).__name__}: {daily_loss}"
            )
        elif daily_loss <= 0:
            errors.append(
                f"circuit_breakers.daily_loss_pct must be > 0, got {daily_loss}"
            )

        weekly_loss = cb.get("weekly_loss_pct", 5.0)
        if not isinstance(weekly_loss, (int, float)):
            errors.append(
                f"circuit_breakers.weekly_loss_pct must be a number, got {type(weekly_loss).__name__}: {weekly_loss}"
            )
        elif weekly_loss <= 0:
            errors.append(
                f"circuit_breakers.weekly_loss_pct must be > 0, got {weekly_loss}"
            )

        max_dd = cb.get("max_drawdown_pct", 10.0)
        if not isinstance(max_dd, (int, float)):
            errors.append(
                f"circuit_breakers.max_drawdown_pct must be a number, got {type(max_dd).__name__}: {max_dd}"
            )
        elif max_dd <= 0:
            errors.append(
                f"circuit_breakers.max_drawdown_pct must be > 0, got {max_dd}"
            )

        # Circuit breaker thresholds should be in ascending order
        if all(
            isinstance(v, int | float) for v in [daily_loss, weekly_loss, max_dd]
        ) and not (daily_loss <= weekly_loss <= max_dd):
            errors.append(
                f"circuit_breakers thresholds should be in ascending order (daily <= weekly <= max_drawdown), got: daily={daily_loss}, weekly={weekly_loss}, max_dd={max_dd}"
            )

        vix_halt = cb.get("vix_halt_level", 35.0)
        if not isinstance(vix_halt, (int, float)):
            errors.append(
                f"circuit_breakers.vix_halt_level must be a number, got {type(vix_halt).__name__}: {vix_halt}"
            )
        elif vix_halt <= 0:
            errors.append(
                f"circuit_breakers.vix_halt_level must be > 0, got {vix_halt}"
            )

        portfolio_heat = cb.get("portfolio_heat_max_pct", 6.0)
        if not isinstance(portfolio_heat, (int, float)):
            errors.append(
                f"circuit_breakers.portfolio_heat_max_pct must be a number, got {type(portfolio_heat).__name__}: {portfolio_heat}"
            )
        elif portfolio_heat <= 0 or portfolio_heat > 100:
            errors.append(
                f"circuit_breakers.portfolio_heat_max_pct must be between 0 and 100, got {portfolio_heat}"
            )

    # =========================================================================
    # RISK VALIDATION
    # =========================================================================
    risk = config.get("risk", {})

    daily_loss_limit = risk.get("daily_loss_limit_pct", -3.0)
    if not isinstance(daily_loss_limit, (int, float)):
        errors.append(
            f"risk.daily_loss_limit_pct must be a number, got {type(daily_loss_limit).__name__}: {daily_loss_limit}"
        )
    elif daily_loss_limit > 0:
        errors.append(
            f"risk.daily_loss_limit_pct should be negative (loss limit), got {daily_loss_limit}"
        )

    emergency_dd = risk.get("emergency_drawdown_pct", 10.0)
    if not isinstance(emergency_dd, (int, float)):
        errors.append(
            f"risk.emergency_drawdown_pct must be a number, got {type(emergency_dd).__name__}: {emergency_dd}"
        )
    elif emergency_dd <= 0 or emergency_dd > 100:
        errors.append(
            f"risk.emergency_drawdown_pct must be between 0 and 100, got {emergency_dd}"
        )

    # =========================================================================
    # ENTRY VALIDATION
    # =========================================================================
    entry = config.get("entry", {})

    min_rr = entry.get("min_risk_reward", 1.1)
    if not isinstance(min_rr, (int, float)):
        errors.append(
            f"entry.min_risk_reward must be a number, got {type(min_rr).__name__}: {min_rr}"
        )
    elif min_rr <= 0:
        errors.append(f"entry.min_risk_reward must be > 0, got {min_rr}")

    # =========================================================================
    # DAEMON VALIDATION
    # =========================================================================
    daemon = config.get("daemon", {})

    heartbeat_timeout = daemon.get("heartbeat_timeout_seconds", 360)
    if not isinstance(heartbeat_timeout, (int, float)):
        errors.append(
            f"daemon.heartbeat_timeout_seconds must be a number, got {type(heartbeat_timeout).__name__}: {heartbeat_timeout}"
        )
    elif heartbeat_timeout <= 0:
        errors.append(
            f"daemon.heartbeat_timeout_seconds must be > 0, got {heartbeat_timeout}"
        )

    daemon_scan_interval = daemon.get("scan_interval_seconds", 300)
    if not isinstance(daemon_scan_interval, (int, float)):
        errors.append(
            f"daemon.scan_interval_seconds must be a number, got {type(daemon_scan_interval).__name__}: {daemon_scan_interval}"
        )
    elif daemon_scan_interval <= 0:
        errors.append(
            f"daemon.scan_interval_seconds must be > 0, got {daemon_scan_interval}"
        )

    # =========================================================================
    # SCORING WEIGHTS VALIDATION (must sum to ~1.0)
    # =========================================================================
    scoring = config.get("scoring", {})

    for weights_key in ["weights_trending", "weights_ranging"]:
        weights = scoring.get(weights_key, {})
        if weights:
            weight_values = []
            for component in ["trend", "momentum", "volatility", "volume", "reversion"]:
                w = weights.get(component, 0)
                if not isinstance(w, (int, float)):
                    errors.append(
                        f"scoring.{weights_key}.{component} must be a number, got {type(w).__name__}: {w}"
                    )
                elif w < 0 or w > 1:
                    errors.append(
                        f"scoring.{weights_key}.{component} must be between 0 and 1, got {w}"
                    )
                else:
                    weight_values.append(w)

            if len(weight_values) == 5:
                total = sum(weight_values)
                if not 0.99 <= total <= 1.01:  # Allow small floating point tolerance
                    errors.append(
                        f"scoring.{weights_key} weights must sum to 1.0, got {total:.4f}"
                    )

    # =========================================================================
    # CARVER VALIDATION
    # =========================================================================
    carver = config.get("carver", {})

    atr_multiplier = carver.get("atr_multiplier", 1.5)
    if atr_multiplier is not None:
        if not isinstance(atr_multiplier, (int, float)):
            errors.append(
                f"carver.atr_multiplier must be a number, got {type(atr_multiplier).__name__}: {atr_multiplier}"
            )
        elif atr_multiplier <= 0:
            errors.append(f"carver.atr_multiplier must be > 0, got {atr_multiplier}")

    kelly_max = carver.get("kelly_max_fraction", 0.10)
    if kelly_max is not None:
        if not isinstance(kelly_max, (int, float)):
            errors.append(
                f"carver.kelly_max_fraction must be a number, got {type(kelly_max).__name__}: {kelly_max}"
            )
        elif kelly_max <= 0 or kelly_max > 1:
            errors.append(
                f"carver.kelly_max_fraction must be between 0 and 1, got {kelly_max}"
            )

    # =========================================================================
    # CONSTANTS VALIDATION
    # =========================================================================
    constants = config.get("constants", {})

    trading_days = constants.get("trading_days_per_year", 252)
    if not isinstance(trading_days, int):
        errors.append(
            f"constants.trading_days_per_year must be an int, got {type(trading_days).__name__}: {trading_days}"
        )
    elif trading_days <= 0:
        errors.append(
            f"constants.trading_days_per_year must be > 0, got {trading_days}"
        )

    # =========================================================================
    # DATA SOURCE VALIDATION
    # =========================================================================
    data_source = config.get("data_source", {})

    primary = data_source.get("primary", "auto")
    if primary not in ["auto", "ibkr", "yahoo"]:
        errors.append(
            f"data_source.primary must be 'auto', 'ibkr', or 'yahoo', got '{primary}'"
        )

    ibkr = data_source.get("ibkr", {})
    ibkr_port = ibkr.get("port", 4002)
    if not isinstance(ibkr_port, int):
        errors.append(
            f"data_source.ibkr.port must be an int, got {type(ibkr_port).__name__}: {ibkr_port}"
        )
    elif ibkr_port <= 0 or ibkr_port > 65535:
        errors.append(
            f"data_source.ibkr.port must be between 1 and 65535, got {ibkr_port}"
        )

    # =========================================================================
    # RAISE IF ERRORS
    # =========================================================================
    if errors:
        raise ConfigValidationError(
            "Config validation failed:\n" + "\n".join(f"  - {e}" for e in errors)
        )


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
            with open(self.config_path, encoding="utf-8") as f:
                self._raw = yaml.safe_load(f) or {}

            if not isinstance(self._raw, dict):
                raise ConfigValidationError(
                    f"Config must be a dict, got {type(self._raw)}"
                )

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
        }
        actual_sections = set(self._raw.keys())
        missing_sections = expected_sections - actual_sections
        unknown_sections = actual_sections - expected_sections

        if missing_sections:
            warnings.append(
                f"Missing config sections (using defaults): {missing_sections}"
            )
        if unknown_sections:
            warnings.append(
                f"Unknown config sections (possible typos): {unknown_sections}"
            )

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
            error_msg = "Config validation errors:\n" + "\n".join(
                f"  - {e}" for e in errors
            )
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
            max_crypto=p.get("max_crypto", 4),
            max_position_pct=p.get("max_position_pct", 0.20),
            max_us_stocks=p.get("max_us_stocks", 2),
            max_international=p.get("max_international", 7),
            max_crypto_weekend=p.get("max_crypto_weekend", 2),
            max_futures=p.get("max_futures", 4),
            max_forex=p.get("max_forex", 3),
            max_cfds=p.get("max_cfds", 3),
            min_position_value=p.get("min_position_value", 200.0),
        )

    @property
    def exit(self) -> ExitConfig:
        e = self._raw.get("exit", {})
        ts = e.get("trailing_stop", {})
        return ExitConfig(
            breakeven_pct=e.get("breakeven_pct", 0.75),
            # M-CFG FIX: Align defaults with config.yaml
            trailing_stop=TrailingStopConfig(
                stock=ts.get("stock", 2.0),  # Was 1.5
                crypto=ts.get("crypto", 1.5),  # Was 2.0 (crypto needs tighter stops)
                leveraged=ts.get("leveraged", 3.0),  # Was 2.5
            ),
            breakeven_buffer_multiplier=e.get("breakeven_buffer_multiplier", 1.2),
            breakeven_ceiling_pct=e.get("breakeven_ceiling_pct", 2.0),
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
            correlation_cache_seconds=t.get("correlation_cache_seconds", 300),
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
            decisions_file=PROJECT_ROOT
            / p.get("decisions_file", "data/v4_decisions.jsonl"),
            heartbeat_file=PROJECT_ROOT
            / p.get("heartbeat_file", "data/heartbeat_v4.json"),
            watchlist_file=PROJECT_ROOT
            / p.get("watchlist_file", "data/validated_watchlist.json"),
            kill_switch_file=PROJECT_ROOT / p.get("kill_switch_file", "STOP_TRADING"),
        )

    @property
    def leveraged_etfs(self) -> list[str]:
        return self._raw.get(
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

    def get_entry_threshold(self, portfolio: str) -> tuple:
        e = self._raw.get("entry", {}).get(portfolio, {})
        return e.get("min_quality", "EXCELLENT"), e.get("min_score", 35)

    @property
    def min_risk_reward(self) -> float:
        """Minimum Risk:Reward ratio for trade entry (>= 1.2)."""
        # 2026-01-31: Fixed default to match config.yaml (was 1.1, now 1.2)
        return self._raw.get("entry", {}).get("min_risk_reward", 1.2)

    @property
    def min_efficiency_ratio(self) -> float:
        """Minimum Efficiency Ratio for trade entry (Perry Kaufman).

        ER < 0.2 = choppy market, skip entry
        ER > 0.30 = strong trend, full size
        """
        # 2026-01-31: Fixed default to match config.yaml (was 0.12, now 0.2)
        return self._raw.get("entry", {}).get("min_efficiency_ratio", 0.2)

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
    def sector_regime_proxies(self) -> dict[str, str]:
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
            slippage_pct=c.get("slippage_pct", 0.0),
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
            panic=v.get("panic", 35.0),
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
            drawdown_check_interval_seconds=t.get(
                "drawdown_check_interval_seconds", 900
            ),
            notification_check_interval_seconds=t.get(
                "notification_check_interval_seconds", 30
            ),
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
            notification_first_check_seconds=t.get(
                "notification_first_check_seconds", 10
            ),
            analysis_days=t.get("analysis_days", 45),
            min_bars_analysis=t.get("min_bars_analysis", 100),
            state_cache_ttl_seconds=t.get("state_cache_ttl_seconds", 5),
            rate_limit_cleanup_seconds=t.get("rate_limit_cleanup_seconds", 3600),
            button_callback_timeout_seconds=t.get(
                "button_callback_timeout_seconds", 30
            ),
        )

    @property
    def daemon(self) -> DaemonConfig:
        """Daemon watchdog and paper trader settings."""
        d = self._raw.get("daemon", {})
        return DaemonConfig(
            check_interval_seconds=d.get("check_interval_seconds", 30),
            heartbeat_timeout_seconds=d.get(
                "heartbeat_timeout_seconds", 360
            ),  # M-CFG FIX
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
        return IBLiveV4Config(
            enabled=c.get("enabled", True),
            portfolio=c.get("portfolio", "CARVER"),
            host=c.get("host", "127.0.0.1"),
            port=c.get("port", 4002),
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
                friday_close_minutes_before=stocks_cfg.get(
                    "friday_close_minutes_before", 30
                ),
                friday_close_times=stocks_cfg.get(
                    "friday_close_times", {"default": "15:30"}
                ),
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
        )

    @property
    def smart(self) -> SmartConfig:
        """SMART portfolio settings (A1-A5 advanced trading features)."""
        s = self._raw.get("smart", {})
        return SmartConfig(
            partial_exit_pct=s.get("partial_exit_pct", 2.5),
            momentum_bars=s.get("momentum_bars", 0),
            volume_multiplier=s.get("volume_multiplier", 1.3),
            max_hold_hours=s.get("max_hold_hours", 48),
            min_partial_exit_shares=s.get("min_partial_exit_shares", 0.01),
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
            max_position_pct=c.get("max_position_pct", 0.2),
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
                min_score=entry_crypto.get("min_score", 45),
                dynamic_rr=entry_crypto.get("dynamic_rr", True),
                rr_high_vol=entry_crypto.get("rr_high_vol", 2.0),
                rr_normal_vol=entry_crypto.get("rr_normal_vol", 1.5),
                rr_low_vol=entry_crypto.get("rr_low_vol", 1.2),
                min_rr_ratio=entry_crypto.get("min_rr_ratio", 1.2),
            ),
            entry_stock=MaxEntryAssetConfig(
                min_quality=entry_stock.get("min_quality", "GOOD"),
                min_score=entry_stock.get("min_score", 50),
                dynamic_rr=entry_stock.get("dynamic_rr", True),
                rr_high_vol=entry_stock.get("rr_high_vol", 2.5),
                rr_normal_vol=entry_stock.get("rr_normal_vol", 2.0),
                rr_low_vol=entry_stock.get("rr_low_vol", 1.5),
                min_rr_ratio=entry_stock.get("min_rr_ratio", 1.5),
            ),
            trailing=MaxTrailingConfig(
                crypto=trailing.get("crypto", 1.5),
                stock=trailing.get("stock", 2.5),
                leveraged=trailing.get("leveraged", 3.0),
            ),
            breakeven=MaxBreakevenConfig(
                crypto_pct=breakeven.get("crypto_pct", 1.25),
                stock_pct=breakeven.get("stock_pct", 1.25),
            ),
            partial_exit=MaxPartialExitConfig(
                crypto_pct=partial_exit.get("crypto_pct", 2.0),
                stock_pct=partial_exit.get("stock_pct", 1.5),
                exit_fraction=partial_exit.get("exit_fraction", 0.5),
            ),
            tiered=MaxTieredConfig(
                enabled=tiered.get("enabled", True),
                crypto=MaxTieredAssetConfig(
                    tier1_profit_pct=tiered_crypto.get("tier1_profit_pct", 2.0),
                    tier1_multiplier=tiered_crypto.get("tier1_multiplier", 1.0),
                    tier2_profit_pct=tiered_crypto.get("tier2_profit_pct", 4.0),
                    tier2_multiplier=tiered_crypto.get("tier2_multiplier", 0.75),
                ),
                stock=MaxTieredAssetConfig(
                    tier1_profit_pct=tiered_stock.get("tier1_profit_pct", 1.5),
                    tier1_multiplier=tiered_stock.get("tier1_multiplier", 1.0),
                    tier2_profit_pct=tiered_stock.get("tier2_profit_pct", 3.0),
                    tier2_multiplier=tiered_stock.get("tier2_multiplier", 0.75),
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
        )

    @property
    def crypto(self) -> CryptoConfig:
        """Crypto evaluation settings."""
        cr = self._raw.get("crypto", {})
        f = cr.get("filters", {})
        return CryptoConfig(
            correlation_threshold=cr.get("correlation_threshold", 0.90),
            max_hold_hours=cr.get("max_hold_hours", 24),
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
            hybrid_score=hyb.get("min_score", 40),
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
            min_score=hc.get("min_score", 45),
            dynamic_rr=hc.get("dynamic_rr", True),
            rr_high_vol=hc.get("rr_high_vol", 2.0),
            rr_normal_vol=hc.get("rr_normal_vol", 1.5),
            rr_low_vol=hc.get("rr_low_vol", 1.2),
        )

    @property
    def hybrid_stock(self) -> HybridStockConfig:
        """HYBRID portfolio stock path: CARVER filters + dynamic R:R."""
        hs = self._raw.get("entry", {}).get("hybrid_stock", {})
        return HybridStockConfig(
            min_score=hs.get("min_score", 40),
            dynamic_rr=hs.get("dynamic_rr", True),
            rr_high_vol=hs.get("rr_high_vol", 2.0),
            rr_normal_vol=hs.get("rr_normal_vol", 1.6),
            rr_low_vol=hs.get("rr_low_vol", 1.4),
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
            max_hold_hours=f.get("max_hold_hours", 48),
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
            max_hold_hours=f.get("max_hold_hours", 48),
            trailing_atr_multiplier=f.get("trailing_atr_multiplier", 2.0),
        )

    @property
    def cfd(self) -> CfdConfig:
        """CFD index configuration."""
        c = self._raw.get("cfd", {})
        return CfdConfig(
            mode=c.get("mode", "paper"),
            max_hold_hours=c.get("max_hold_hours", 48),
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
                min_score=hyb.get("min_score", 40),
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
                min_score=hc.get("min_score", 45),
                dynamic_rr=hc.get("dynamic_rr", True),
                rr_high_vol=hc.get("rr_high_vol", 2.0),
                rr_normal_vol=hc.get("rr_normal_vol", 1.5),
                rr_low_vol=hc.get("rr_low_vol", 1.2),
            ),
            hybrid_stock=HybridStockConfig(
                min_score=hs.get("min_score", 40),
                dynamic_rr=hs.get("dynamic_rr", True),
                rr_high_vol=hs.get("rr_high_vol", 2.0),
                rr_normal_vol=hs.get("rr_normal_vol", 1.6),
                rr_low_vol=hs.get("rr_low_vol", 1.4),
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
            order=mp.get(
                "order", ["international", "leveraged", "crypto", "us_stocks"]
            ),
        )

    @property
    def excluded_symbols(self) -> ExcludedSymbolsConfig:
        """Symbols excluded from trading."""
        es = self._raw.get("excluded_symbols", {})
        return ExcludedSymbolsConfig(
            quantum=es.get("quantum", ["IONQ", "RGTI", "QBTS", "ARQQ", "QUBT"]),
            crypto=es.get("crypto", ["DOGE-USD", "GALA-USD", "ETC-USD"]),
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


_config: Config | None = None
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
