# Configuration Reference - config.yaml

**SINGLE SOURCE OF TRUTH**: All configurable values MUST be centralized in `config.yaml`.

## Philosophy

- No magic numbers scattered across Python files
- Easy tuning without code changes
- Consistent defaults across all modules
- Clear documentation of all parameters

## Loading Configuration

```python
from src.config import get_config

_cfg = get_config()

# Access typed config sections
max_positions = _cfg.positions.max_total

# Access raw YAML for custom sections
_section_cfg = _cfg._raw.get('section_name', {})
value = _section_cfg.get('param_name', default_value)
```

---

## Core Trading Parameters

### Position Limits

```yaml
positions:
  max_total: 10               # Max total positions per portfolio
  max_stocks: 9               # Max stock positions
  max_crypto: 4               # Max crypto positions
  max_position_pct: 0.20      # Max 20% equity per position
  min_position_value: 200     # Skip entries with position value < $200
```

### Risk Management

```yaml
risk:
  min_correlation_data_points: 20       # Minimum bars for correlation calc
  min_correlation_combined: 10          # Minimum combined data points
  correlation_threshold: 0.70           # Max correlation for entry (B1)
  crypto_correlation_threshold: 0.90    # Higher threshold for crypto (B1b)
  min_rr_ratio: 1.2                     # Minimum Risk:Reward (relaxed from 1.5)
  max_rr_ratio: 10.0                    # Cap R:R to prevent unrealistic targets
```

### Commission Structure

```yaml
commissions:
  crypto:
    rate_pct: 0.0014          # 0.14% flat (Coinbase Pro tier)
    min_usd: 0.50             # Minimum $0.50
  stocks:
    per_share: 0.005          # $0.005/share (IBKR Pro)
    min_usd: 1.00             # Minimum $1.00 (confirmed via IB)
    max_pct: 0.01             # Maximum 1% of value
  leveraged_etfs:
    per_share: 0.005
    min_usd: 1.00
    max_pct: 0.01
```

### Slippage Model (Non-Linear)

```yaml
slippage:
  crypto:
    base_pct: 0.0002          # 0.02% base
    impact_factor: 0.0001     # For quadratic calculation
  stock:
    base_pct: 0.0002
    impact_factor: 0.0001
  leveraged_etf:
    base_pct: 0.0003          # Wider spreads
    impact_factor: 0.00015
  typical_trade_size: 2000.0  # Reference size for calculation
```

**Formula**: `slippage = value * (base_pct + (size_ratio^2) * impact_factor)`

Example $10,000 trade:
- size_ratio = 10000 / 2000 = 5
- slippage = 10000 * (0.0002 + 5^2 * 0.0001) = 10000 * 0.0027 = $27

---

## Circuit Breakers

```yaml
circuit_breakers:
  daily_loss_pct: -0.02       # -2% daily loss halts entries
  weekly_loss_pct: -0.05      # -5% weekly loss halts entries
  max_drawdown_pct: -0.10     # -10% drawdown halts indefinitely
  vix_halt_threshold: 35      # No entries when VIX > 35
  portfolio_heat_pct: 0.06    # Max 6% total risk (all stops)
  cooling_period_hours: 2     # After 3 consecutive losses
```

**Portfolio Heat** = `Sum(|entry - stop| * shares) / equity * 100`

---

## Exit Rules

### Trailing Stop Configuration

```yaml
trailing_stop:
  stock: 2.0                  # 2.0x ATR for stocks (was 1.5 - wider to avoid whipsaws)
  crypto: 1.5                 # 1.5x ATR for crypto (was 2.0 - tighter based on analysis)
  leveraged: 3.0              # 3.0x ATR for leveraged ETFs

  # Tiered trailing (tightens as profit grows)
  tiered:
    enabled: true
    tier1_profit_pct: 1.5     # At +1.5% profit, use tier1
    tier1_multiplier: 1.0     # 1.0x ATR (tighter)
    tier2_profit_pct: 3.0     # At +3% profit, use tier2
    tier2_multiplier: 0.75    # 0.75x ATR (tightest)
```

### Signal-Aware Trailing

```yaml
signal_aware_trailing:
  enabled: false              # DISABLED (V2 is enabled instead)
  portfolios: [hybrid, smart, carver]  # Not applied to CON/MAX
  max_resets_per_position: 2           # Prevent infinite loops
  cooldown_minutes: 30                 # Min time between resets
  min_score_for_reset: 20              # Min signal score to reset
```

### Stop Loss & Targets

```yaml
stops:
  initial_stop_atr_multiplier: 2.0     # Initial stop at 2x ATR
  target_atr_multiplier: 3.0           # Target at 3x ATR
  breakeven_profit_pct: 0.0075         # Move to breakeven at +0.75%
```

---

## VIX Thresholds & Position Sizing

```yaml
vix_thresholds:
  complacent: 15              # < 15 = complacent (normal trading)
  mild: 20                    # 15-20 = mild (normal)
  elevated: 25                # 20-25 = elevated (reduce size)
  high: 30                    # 25-30 = high (conservative only)
  panic: 35                   # > 35 = panic (halt entries)

  # Dynamic R:R VIX thresholds (MAX/HYBRID entry R:R decisions)
  rr_high: 25                 # VIX > 25: use rr_high_vol (tighter R:R)
  rr_low: 15                  # VIX < 15: use rr_low_vol (relaxed R:R)

  # Position size multipliers
  elevated_position_mult: 0.50   # 50% size when VIX > elevated
  high_position_mult: 0.25       # 25% size when VIX > high
```

---

## Timing Settings

```yaml
timing:
  file_lock_timeout: 10               # Seconds to wait for file locks
  thread_timeout: 10                  # Seconds for thread operations
  correlation_cache_seconds: 600      # Cache TTL for correlations (10 min)
  opening_volatility_minutes: 30      # Avoid first 30 min after open
  closing_volatility_minutes: 30      # Avoid last 30 min before close
  heartbeat_interval: 60              # Daemon heartbeat every 60s
  max_heartbeat_age: 300              # Consider daemon dead after 5 min
```

---

## Indicator Settings

```yaml
indicators:
  # Trend Indicators
  ema_fast: 9
  ema_medium: 21
  ema_trend: 50
  sma_short: 20
  sma_long: 200

  # Momentum Indicators
  macd_fast: 12
  macd_slow: 26
  macd_signal: 9
  rsi_period: 14
  rsi_oversold: 30
  rsi_overbought: 70

  # Volatility Indicators
  bollinger_period: 20
  bollinger_std: 2.0
  atr_period: 14

  # Volume & Other
  volume_avg_bars: 21         # For volume confirmation
  roc_period: 10              # Rate of Change
  obv_enabled: true           # On-Balance Volume
  kama_period: 10             # Kaufman Adaptive Moving Average
  adx_period: 14              # Average Directional Index
  adx_threshold: 25           # Min ADX for trend

  # Efficiency Ratio (Perry Kaufman)
  efficiency_ratio_min: 0.15  # Skip choppy markets
  min_trend_bars: 50          # Min bars for trend analysis
```

---

## Signal Scoring Weights

```yaml
scoring:
  # Trending Market Weights
  weights_trending:
    trend: 0.35               # Trend alignment
    momentum: 0.30            # Momentum strength
    volume: 0.15              # Volume confirmation
    reversion: 0.05           # Mean reversion (low in trending)
    volatility: 0.15          # Volatility context

  # Ranging Market Weights
  weights_ranging:
    trend: 0.10               # Less important in range
    momentum: 0.20
    volume: 0.15
    reversion: 0.20           # Higher in ranging markets
    volatility: 0.35          # Very important in choppy markets

  # Quality Thresholds
  quality_excellent: 60       # Score >= 60 = EXCELLENT
  quality_good: 40            # Score >= 40 = GOOD
  quality_fair: 20            # Score >= 20 = FAIR
  # Below 20 = POOR (no entry)
```

---

## Portfolio-Specific Settings

### SMART Portfolio (A1-A5)

```yaml
smart:
  partial_exit_pct: 2.5       # A1: Exit 50% at +2.5% profit
  momentum_bars: 0            # A2: DISABLED (backtest showed -$426)
  volume_multiplier: 1.3      # A3: Volume > 1.3x average
  max_hold_hours: 48          # A4: Max hold time before forced exit

  # A5: Dynamic position sizing by score
  score_size_excellent: 80    # Score >= 80 → 100% size
  score_size_good: 60         # Score >= 60 → 75% size
  score_size_fair: 40         # Score >= 40 → 50% size
```

### CARVER Portfolio (Volatility Targeting)

```yaml
carver:
  atr_risk_pct: 0.01          # Risk 1% equity per trade
  atr_multiplier: 1.5         # Stop at 1.5x ATR (was 2.0 - tighter initial stops)
  max_position_pct: 0.20      # Max 20% of equity per position (same as default)

  # Half-Kelly sizing
  kelly_enabled: true
  kelly_min_trades: 20        # Need 20+ trades before using Kelly
  kelly_max_fraction: 0.10    # Cap Kelly at 10%
  kelly_multiplier: 0.5       # Use half Kelly for safety

  # Regime-based position sizing
  regime_sizing:
    bull_early: 1.0           # 100% size in bull early
    bull_established: 1.0
    bull_late: 0.5            # 50% size near reversal
    bear_early: 1.0
    bear_established: 1.0
    bear_late: 0.5
    sideways: 0.7             # 70% size in choppy markets
```

### REDDIT Portfolio (r/Daytrading)

> **⚠️ ARCHIVED (2026-01-22)**: REDDIT portfolio was eliminated based on performance analysis.
> This configuration section is kept for historical reference only.

```yaml
reddit:
  enabled: false              # ARCHIVED - portfolio eliminated
  min_score: 30               # Lower threshold (pre-validated)
  min_rr_ratio: 1.5           # Risk:Reward minimum

  # Opening Range Breakout
  opening_range:
    enabled: true
    minutes: 15               # First 15 min define range
    max_hours_active: 2.0     # ORB only active first 2 hours
    volume_multiplier: 1.3    # Volume confirmation
    orb_score: 35             # Base score for ORB signal
    breakout_bonus: 10        # Bonus for confirmed breakout

  # SMA10 + MACD
  sma_macd:
    enabled: true
    sma_period: 10            # Must be 10 per strategy
    price_above_score: 15     # Score when price > SMA10
    crossover_bonus: 15       # Bonus for fresh crossover
    macd_histogram_min: 0.0   # Min MACD histogram value

  # Market Structure
  market_structure:
    enabled: true
    swing_lookback: 5         # Bars for swing detection
    min_swings_for_trend: 2   # Min swings to confirm trend
    confirm_boost: 1.3        # 1.3x multiplier when confirms
    contradict_penalty: 0.6   # 0.6x penalty when contradicts
```

---

## Data Sources

### IBKR Configuration

```yaml
data_source:
  primary: "auto"             # 'ibkr', 'yahoo', or 'auto'

  ibkr:
    host: "127.0.0.1"
    port: 4002                # 4002=Gateway Paper, 4001=Live, 7497=TWS Paper, 7496=Live
    client_id: 1              # 1-32, must be unique
    timeout: 30
    retry_attempts: 3
    retry_delay: 1.0          # Exponential backoff: 1s, 2s, 4s, 8s

  fallback:
    enabled: true             # Auto-fallback to Yahoo if IBKR fails

  rate_limit:
    yahoo_max_per_minute: 30
    ibkr_max_per_second: 50
```

### Bad Tick Detection

```yaml
data_cleaning:
  bad_tick_detection:
    enabled: true
    lookback_bars: 20         # Use 20-bar median
    threshold_pct: 0.10       # Remove outliers >10% from median
```

---

## Telegram Bot Settings

```yaml
telegram:
  max_signals_display: 10     # Max signals shown in /signals
  max_signals_nav: 10         # Max signals for navigation buttons
  max_trades_display: 20      # Max trades in /trades
  command_cooldown: 2.0       # Seconds between commands (rate limit)

  # Daily Summary
  daily_summary_hour: 22      # 22:00 Munich time
  daily_summary_minute: 0

  # Analytics
  analytics_lookback_days: 30
  analytics_min_trades: 5     # Min trades needed for analytics

  # Notifications
  notify_entries: true
  notify_exits: true
  notify_trailing_reset: true # Notify when trailing stop resets
  notify_circuit_breaker: true
```

---

## Multi-Timeframe Analysis (Optional)

```yaml
multi_timeframe:
  enabled: false              # Disabled by default (experimental)

  # Timeframe hierarchy
  base_timeframe: "5m"        # Primary trading timeframe
  confirmation_timeframe: "15m"  # Higher TF for confirmation

  # Adjustment multipliers
  confirm_boost: 1.3          # Boost score if 15m confirms 5m
  contradict_penalty: 0.7     # Reduce if 15m contradicts

  # Fallback behavior
  fallback_if_missing: true   # Continue if higher TF unavailable
```

---

## Advanced Modules

### Alpha Decay Monitoring

```yaml
alpha_decay:
  enabled: true
  lookback_30d: 30            # Short-term window (days)
  lookback_6m: 180            # Long-term window (days)
  sharpe_threshold: 0.70      # Alert if 30d Sharpe < 70% of 6m
  min_trades_30d: 10          # Min trades in 30d for analysis
  min_trades_6m: 30           # Min trades in 6m
```

### Sector Regime (CONSERVATIVE only)

```yaml
sector_regime:
  enabled: true

  # Global proxies by region
  global_proxies:
    us: "SPY"                 # S&P 500
    eu: "^STOXX50E"           # Euro Stoxx 50
    asia: "^N225"             # Nikkei 225
    crypto: "BTC-USD"

  # Sector ETF proxies
  sector_proxies:
    # Tech
    IONQ: "SOXX"              # Semiconductors
    RGTI: "SOXX"
    # Finance
    HOOD: "XLF"
    JPM: "XLF"
    # Aerospace
    "BA.L": "ITA"             # UK Aerospace
    # ... (see full list in config.yaml)
```

### Calendar Filters (CONSERVATIVE only)

```yaml
calendar:
  fomc_days:
    enabled: true
    skip_trading: true        # No trading on FOMC days

  cpi_nfp_days:
    enabled: true
    wait_until_time: "10:00"  # Wait until 10:00 AM ET

  earnings:
    enabled: true
    days_before: 3            # No trades 3 days before earnings
    days_after: 1             # No trades 1 day after
```

---

## Leveraged ETFs List

```yaml
leveraged_etfs:
  symbols:
    # 3x Bull
    - TQQQ      # Nasdaq 3x
    - SOXL      # Semiconductors 3x
    - UPRO      # S&P 500 3x
    # 3x Bear
    - SOXS      # Semiconductors -3x
    - TZA       # Russell 2000 -3x
    - LABD      # Biotech -3x
    # 2x Bull/Bear
    - SSO       # S&P 500 2x
    - SDS       # S&P 500 -2x
```

---

## Quantum Stocks Exclusion (CONSERVATIVE only)

```yaml
quantum_stocks:
  # Excluded due to poor backtest results (49% WR vs 64% without)
  excluded_symbols:
    - IONQ
    - RGTI
    - QBTS
    - ARQQ
    - QUBT
```

---

## European Priority Symbols

```yaml
european_symbols:
  # Get +1 position slot (max 6 vs 5)
  symbols:
    # UK (LSE)
    - BA.L      # BAE Systems
    - RIO.L     # Rio Tinto
    - BARC.L    # Barclays
    - BP.L      # BP
    - HSBA.L    # HSBC
    # Spain (MC)
    - TEF.MC    # Telefonica
    - SAN.MC    # Santander
    # France (PA)
    - BNP.PA    # BNP Paribas
    - OR.PA     # L'Oreal
    # Italy (MI)
    - ENEL.MI   # Enel
    # Germany (DE)
    - SAP.DE    # SAP
    - SIE.DE    # Siemens
```

**Rationale**: Backtest showed 70% WR, 1.5% max drawdown, 8.6+ profit factor for European stocks.

---

## Crypto Priority Tiers

```yaml
crypto_priority:
  # Evaluation order matters due to high correlation
  tier1: [BTC-USD, ETH-USD]                              # Majors first
  tier2: [SOL-USD, AVAX-USD, DOT-USD, NEAR-USD, ATOM-USD]  # Alt L1s
  tier3: [LINK-USD, UNI-USD, AAVE-USD, LTC-USD, BCH-USD, XRP-USD, ADA-USD, MATIC-USD]
  tier4: [FET-USD, RENDER-USD, AXS-USD, MANA-USD, SAND-USD]
  tier5: [ETC-USD, BNB-USD]
  tier6: [DOGE-USD, SHIB-USD]                            # Memecoins last
```

---

## Logging Configuration

```yaml
logging:
  level: "INFO"               # DEBUG, INFO, WARNING, ERROR
  file_path: "logs/paper_trader_v4.log"
  max_bytes: 10485760         # 10 MB per log file
  backup_count: 5             # Keep 5 rotated logs
  format: "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
```

---

## Adding New Parameters

**Rule**: Always add to `config.yaml` first, then load in Python.

```python
# Bad (hardcoded)
MAX_RETRIES = 3

# Good (config-driven)
from src.config import get_config
_cfg = get_config()
_section = _cfg._raw.get('my_module', {})
MAX_RETRIES = _section.get('max_retries', 3)
```

```yaml
# config.yaml
my_module:
  max_retries: 3
  timeout: 30
```
