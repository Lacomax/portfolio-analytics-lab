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
  max_us_stocks: 2            # Max US stock positions (23.5% WR - limited)
  max_international: 7        # Max international stock positions (55.8% WR - prioritized)
  max_crypto: 0               # Max crypto positions (EU IB: no spot crypto)
  max_futures: 4              # Max non-crypto futures positions (separate pool)
  max_forex: 0                # Max forex positions (IDEALPRO $25K min — disabled)
  max_cfds: 3                 # Max CFD index positions (separate pool)
  max_position_pct: 0.15      # Max 15% equity per position
  min_position_value: 200     # Skip entries with position value < $200
  commission_threshold_pct: 1.5  # Skip entry if round-trip commission > 1.5% of position value (0=disabled)
  min_profit_fee_ratio: 3.0     # Skip entry if expected target profit < Nx round-trip commission (0=disabled)
  max_risk_at_stop_pct: 5.0    # Skip entry if risk at stop > N% of equity (0=disabled)
```

### Scan Markets

Controls which market types are scanned for signals. Disabling a market skips all symbols of that type during scanning and hides them from Telegram `/signals`.

```yaml
scan_markets:
  us_stocks: true
  international: true
  crypto: false               # EU IB: no spot crypto trading
  futures: true
  forex: true
  cfd_indices: true
  leveraged_etfs: true
```

> **Config sync**: This section follows the 4-file sync pattern. Fields defined in `ScanMarkets` dataclass (`src/config/dataclasses.py`), loaded in `src/config/loader.py`, mapped in `src/core/trading_config.py`.

### Risk Management

```yaml
risk:
  daily_loss_limit_pct: -3.0            # Halt trading if daily loss exceeds -3% (B4)
  emergency_drawdown_pct: 10.0          # Create STOP_TRADING if DD exceeds 10% (B5)
  correlation_threshold_stock: 0.70     # Max correlation between stock positions (B1)
  min_correlation_data_points: 20       # Minimum bars for correlation calc
  min_correlation_combined: 10          # Minimum combined data points
  cooling_consecutive_losses: 3         # Number of consecutive losses to trigger cooling (B2)
  cooling_period_seconds: 7200          # 2 hours cooling period (legacy)
# Note: crypto correlation threshold (0.90) is in the crypto: section
# Note: min R:R (1.2) is in the entry: section as min_risk_reward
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
  enabled: true
  check_daily_loss: false       # DISABLED - B4 handles this per-portfolio (-3%)
  check_weekly_loss: false      # DISABLED - redundant with B4 daily checks
  check_max_drawdown: false     # DISABLED - B5 handles this per-portfolio (10%)
  check_vix: true               # ENABLED - VIX halt is global
  check_heat: true              # ENABLED - Portfolio heat per-portfolio
  daily_loss_pct: 2.0           # -2% daily loss halts entries (used if check_daily_loss=true)
  weekly_loss_pct: 5.0          # -5% weekly loss halts entries
  max_drawdown_pct: 10.0        # -10% drawdown halts indefinitely
  vix_halt_level: 35.0          # No entries when VIX > 35
  portfolio_heat_max_pct: 6.0   # Max 6% total risk (all stops)
  daily_reset_hour_utc: 14      # 14:00 UTC = 9:00 AM ET
  weekly_reset_day: 0           # Monday
  persist_state: true           # Survive restarts
```

**Portfolio Heat** = `Sum(|entry - stop| * shares) / equity * 100`

---

## Exit Rules

### Trailing Stop Configuration

```yaml
trailing_stop:
  stock: 2.0                  # 2.0x ATR for stocks (was 1.5 - wider to avoid whipsaws)
  crypto: 2.0                 # 2.0x ATR for crypto (CPCV 2026-02-13: 4/5 portfolios converge)
  leveraged: 3.0              # 3.0x ATR for leveraged ETFs

  # Tiered trailing (tightens as profit grows)
  tiered:
    enabled: true
    tier1_profit_pct: 2.0     # At +2.0% profit, use tier1 (relaxed from 1.5%)
    tier1_multiplier: 1.2     # 1.2x ATR (relaxed from 1.0x — let winners run)
    tier2_profit_pct: 4.0     # At +4% profit, use tier2 (relaxed from 3.0%)
    tier2_multiplier: 0.85    # 0.85x ATR (relaxed from 0.75x — protect gains)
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
exit:
  breakeven_pct: 1.0                   # Move to breakeven at +1.0% profit (global default)
  breakeven_buffer_multiplier: 1.2     # Buffer for dynamic breakeven (roundtrip_cost * 1.2)
  breakeven_ceiling_pct: 2.0           # Max breakeven threshold (cap at 2%)
  # Target: 3x ATR from entry (in unified scorer, not config)
  # Initial stop: 1.5-2.5x ATR (volatility-adaptive)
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
    trend: 0.25               # Trend component weight (25%)
    momentum: 0.25            # Momentum component weight (25%)
    volatility: 0.15          # Volatility component weight (15%)
    volume: 0.15              # Volume component weight (15%)
    reversion: 0.20           # Mean reversion weight (20% - increased for ranges)

  # Quality Thresholds
  quality_excellent: 60       # Score >= 60 = EXCELLENT
  quality_good: 40            # Score >= 40 = GOOD
  quality_fair: 20            # Score >= 20 = FAIR
  # Below 20 = POOR (no entry)

  # Forex-specific quality thresholds (ForexScorer, v3.116.1)
  # Forex scores are halved by TECHNICAL_SCALE (0.5x), so lower thresholds apply:
  # EXCELLENT: confidence >= 0.6 AND |score| >= 25  (vs stock 60)
  # GOOD:     confidence >= 0.4 AND |score| >= 15  (vs stock 40)
  # FAIR:     confidence >= 0.3 OR  |score| >= 10  (vs stock 20)
```

---

## Portfolio-Specific Settings

### SMART Portfolio (A1-A5)

```yaml
smart:
  partial_exit_pct: 1.5       # A1: Exit 50% at +1.5% profit (CPCV 2026-02-18: lowered from 2.5)
  momentum_bars: 0            # A2: DISABLED (backtest showed -$426)
  volume_multiplier: 1.3      # A3: Volume > 1.3x average
  max_hold_hours: 720         # A4: Extended (was 48h). Backtest: 720h needed for SMART profit

  # A5: Dynamic position sizing by score
  score_size_excellent: 80    # Score >= 80 → 100% size
  score_size_good: 60         # Score >= 60 → 75% size
  score_size_fair: 40         # Score >= 40 → 50% size
```

### CARVER Portfolio (Volatility Targeting)

```yaml
carver:
  atr_risk_pct: 1.0            # Risk 1% equity per trade
  atr_multiplier: 1.5         # Stop at 1.5x ATR (was 2.0 - tighter initial stops)
  max_position_pct: 0.2       # Max 20% of equity per position (same as default)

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
  primary: "yahoo"            # 'ibkr', 'yahoo', or 'auto'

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

## IB Live V4 Settings

### Order Execution

```yaml
ib_live_v4:
  # Adaptive algo orders (Phase 1, v3.94.0)
  # Uses IB Adaptive algo for better fill prices via spread working
  use_adaptive_orders: true       # Use Adaptive algo instead of MKT for non-crypto entries
  adaptive_priority: "Normal"     # Patient / Normal / Urgent
  adaptive_timeout: 45            # Seconds before fallback to MKT (longer than LMT)

  # Native trailing stops (Phase 2, v3.95.0)
  # Uses IB TRAIL orders instead of software-managed STP for stocks/ETFs/futures
  use_native_trailing: true       # IB TRAIL orders (tightened at profit tiers via modify_trailing_amount)

  # Real commissions & P&L streaming (Phase 3, v3.96.0)
  use_real_commissions: true      # Use IB commission reports from trade.fills[].commissionReport
  commission_report_timeout: 2    # Seconds to wait for IB commission report after fill
  ib_pnl_streaming: true          # Subscribe to IB reqPnL for account-level P&L
```

### Conditional Orders (Phase 4, v3.97.0)

```yaml
ib_live_v4:
  # Conditional orders for signals where price is far from entry level
  conditional_orders_enabled: false    # Place conditional orders for far-from-entry signals
  conditional_ttl_minutes: 30          # TTL for pending conditional orders
  max_conditional_per_portfolio: 5     # Max pending conditional orders
  conditional_trigger_pct: 0.3         # Price must be > 0.3% above entry to use conditional
```

### IB Scanner Integration (Phase 4A, v3.98.0)

```yaml
ib_live_v4:
  # Query IB scanner for intraday movers to supplement watchlist
  ib_scanner_enabled: false            # Query IB scanner for intraday movers
  ib_scanner_codes:                    # Scan codes to query
    - "TOP_PERC_GAIN"
    - "MOST_ACTIVE"
  ib_scanner_max_candidates: 10        # Max symbols to add per scan cycle
```

---

## Telegram Bot Settings

```yaml
telegram:
  max_signals_display: 10     # Max signals shown in /signals
  max_signals_nav: 10         # Max signals for navigation buttons
  max_trades_display: 8       # Max trades in /trades
  command_cooldown: 2.0       # Seconds between commands (rate limit)

  # Daily Summary
  daily_summary_hour: 18      # 18:00 Munich time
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

## Excluded Symbols (ALL portfolios)

```yaml
excluded_symbols:
  # Quantum stocks: High volatility, low win rate, high correlation
  quantum:
    - IONQ
    - RGTI
    - QBTS
    - ARQQ
    - QUBT
  # Poor performing cryptos (0% WR in backtest)
  crypto:
    - DOGE-USD
    - GALA-USD
    - ETC-USD
  # Poor performing UK stocks (43% WR, -$235 total in 90 trades)
  stocks:
    - BP.L        # -$86 in 3 trades
    - GSK.L       # -$72 in 4 trades
    - IAG.L       # -$41 in 5 trades
    - MKS.L       # -$30 in 5 trades
    - MRO.L       # -$35 in 10 trades
```

---

## Auto-Blacklist (Per-Symbol Rolling Performance Filter)

Automatically blocks symbols that consistently lose money. Uses a rolling lookback window per symbol and temporarily blacklists after consecutive losses or cumulative loss thresholds.

```yaml
auto_blacklist:
  enabled: true
  consecutive_losses: 4       # Block after 4 consecutive losses on same symbol
  loss_threshold: -100.0      # Block if cumulative loss > $100 on symbol in lookback
  lookback_trades: 20         # Only look at last 20 trades per symbol
  cooldown_hours: 168         # Block for 1 week (168h), then retry
```

**How it works:**
1. After each trade closes, check the symbol's recent history (last 20 trades)
2. If 4 consecutive losses on that symbol, or cumulative loss exceeds -$100, add to blacklist
3. Blacklisted symbols are skipped during signal scanning for 168 hours (1 week)
4. After cooldown expires, the symbol is retried. If it fails again, it re-enters blacklist

---

## European Priority Symbols

```yaml
european_symbols:
  # Get +1 position slot (max 6 vs 5)
  symbols:
    # UK (LSE) — 5 UK stocks excluded: BP.L, GSK.L, IAG.L, MKS.L, MRO.L
    - BA.L      # BAE Systems
    - RIO.L     # Rio Tinto
    - BARC.L    # Barclays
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

> **Note**: BP.L, GSK.L, IAG.L, MKS.L, MRO.L are excluded via `excluded_symbols.stocks` due to poor performance (43% WR, -$235 total in 90 trades).

---

## Crypto Priority Tiers

```yaml
crypto_priority:
  # IB-tradeable cryptos only (11 symbols)
  # Evaluation order matters due to high correlation
  tier1: [BTC-USD, ETH-USD]                              # Majors first
  tier2: [SOL-USD, AVAX-USD, ADA-USD, XRP-USD]           # Alt L1s
  tier3: [LINK-USD, AAVE-USD, LTC-USD, BCH-USD]          # DeFi + Legacy
  tier4: [DOGE-USD, SUI-USD]                             # Meme + L1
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

## Entry Thresholds (Per Portfolio)

Each portfolio defines its own minimum score and quality requirements. These are loaded from `config.yaml` under the `entry:` section and mapped to `EntryThresholds` dataclasses in `src/core/trading_config.py`.

```yaml
entry:
  # CONSERVATIVE: Defensive filters, no quantum stocks
  conservative:
    min_quality: "GOOD"          # EXCELLENT or GOOD required
    min_score: 45                # Staged CPCV 2026-02-16: all markets converge on 45
    executor: paper              # paper | ib | both (v3.103.0 unified executor)

  # HYBRID: CARVER (stocks) + SMART (crypto)
  hybrid:
    min_quality: "GOOD"
    min_score: 45                # Staged CPCV 2026-02-16: all markets converge on 45
    executor: paper              # paper | ib | both

  # SMART: CON filters + A1-A5 enhancements
  smart:
    min_quality: "GOOD"
    min_score: 45                # Staged CPCV 2026-02-16: all markets converge on 45
    executor: paper              # paper | ib | both

  # CARVER: ATR sizing + Half-Kelly + Regime
  carver:
    min_quality: "GOOD"
    min_score: 45                # Staged CPCV 2026-02-16: all markets converge on 45
    executor: paper              # paper | ib | both  (change to 'both' for IB execution)

  # Common filter for all portfolios
  min_risk_reward: 1.2           # Minimum Risk:Reward ratio (was 1.1, then 1.0)

  # Efficiency Ratio filter (Perry Kaufman) - filters choppy markets
  min_efficiency_ratio: 0.2      # Skip entry if ER < 0.2

  # US stocks stricter filters (due to poor 23.5% WR performance)
  us_stocks:
    min_score: 50                # Higher than default (40) - stronger signals
    min_efficiency_ratio: 0.20   # Stricter ER filter
    require_sector_regime: true  # Must have favorable sector regime
```

> **Forex min_score scaling (v3.116.2)**: Forex scores are halved by `TECHNICAL_SCALE = 0.5` in `ForexScorer`. To compensate, entry filters apply `FOREX_MIN_SCORE_SCALE = 0.5` to all portfolio `min_score` thresholds for forex symbols. Effective forex min_score: CON/HYBRID/SMART/CARVER = 22, MAX stock = 20. Constant defined in `src/core/entry_filters.py`.

**Accessing in Python** (via `TradingConfig`):

```python
from src.core.trading_config import TradingConfig

config = TradingConfig.from_config_yaml()

# Get thresholds for any portfolio
thresholds = config.get_entry_thresholds("conservative")
print(thresholds.min_score)    # 45
print(thresholds.min_quality)  # "GOOD"

# US stocks stricter filters
print(config.us_stocks.min_score)              # 50
print(config.us_stocks.require_sector_regime)  # True
```

**Note**: MAX portfolio uses per-asset-class entry thresholds instead of the unified `EntryThresholds`. See the [MAX Portfolio Configuration](#max-portfolio-configuration) section below.

---

## Portfolio Exit Overrides

**Added in v3.52.0 (CPCV 2026-02-13)**. When CPCV optimization finds that a specific portfolio performs better with different exit parameters than the global defaults, those overrides are stored in the `portfolio_exit_overrides` section. Any field not overridden uses the global `exit:` settings.

```yaml
# Global exit defaults (used when no per-portfolio override exists)
exit:
  breakeven_pct: 1.0             # Global default
  trailing_stop:
    stock: 2.0                   # Global default
    crypto: 2.0                  # Global default
    tiered:
      tier1_profit_pct: 2.0      # Global default (relaxed from 1.5%)
      tier1_multiplier: 1.2      # Relaxed from 1.0x ATR
      tier2_profit_pct: 4.0      # Global default (relaxed from 3.0%)
      tier2_multiplier: 0.85     # Relaxed from 0.75x ATR

# Per-portfolio overrides (only non-default values listed)
portfolio_exit_overrides:
  conservative:
    breakeven_pct: 0.75          # CPCV: CON optimal (tighter than 1.0)
    partial_exit_pct: 1.5        # CPCV 2026-02-16: confirmed
    stop_atr_minimum: 4.5        # CPCV 2026-02-16: confirmed (us_stock/futures optimal)
    market_overrides:
      crypto:
        stop_atr_minimum: 3.0    # CPCV 2026-02-16: crypto wants tighter floor
      cfd:
        stop_atr_minimum: 6.0    # CPCV 2026-02-16: CFDs want widest stops

  hybrid:
    trailing_stock: 1.5          # CPCV 2026-02-16: tighter stock trail
    breakeven_pct: 0.5           # CPCV 2026-02-16: confirmed (eu/futures/forex/cfd optimal)
    partial_exit_pct: 2.0        # CPCV 2026-02-16: confirmed (us/european optimal)
    stop_atr_minimum: 3.0        # CPCV 2026-02-16: confirmed
    market_overrides:
      us_stock:
        breakeven_pct: 0.75      # CPCV 2026-02-16: US stocks want later breakeven
        stop_atr_minimum: 4.5    # CPCV 2026-02-22: wider floor for US stocks
      crypto:
        breakeven_pct: 1.25      # CPCV 2026-02-16: crypto wants latest breakeven
      futures:
        partial_exit_pct: 1.5    # CPCV 2026-02-16: earlier partials for futures
      cfd:
        stop_atr_minimum: 6.0    # CPCV 2026-02-22: CFDs want widest stops

  smart:
    trailing_stock: 2.5          # CPCV: SMART wants wider stock trail
    trailing_crypto: 1.0         # CPCV: SMART wants tighter crypto trail
    breakeven_pct: 0.75          # CPCV: SMART optimal
    stop_atr_minimum: 3.0        # CPCV 2026-02-16: lowered from 4.5
    max_entries_per_day: 6       # Perf analysis: was 11/day, commission drag $279
    market_overrides:
      futures:
        stop_atr_minimum: 6.0    # CPCV 2026-02-22: futures wants widest floor (was 4.5)
      us_stock:
        stop_atr_minimum: 4.5    # CPCV 2026-02-18: us_stock needs wider floor (confirmed 2026-02-22)
      european:
        stop_atr_minimum: 4.5    # CPCV 2026-02-22: european needs wider floor

  carver:
    breakeven_pct: 0.75          # CPCV 2026-02-16: confirmed (crypto/european optimal)
    partial_exit_pct: 2.0        # CPCV 2026-02-16: confirmed (us/eu/futures/cfd optimal)
    stop_atr_minimum: 4.5        # CPCV 2026-02-16: confirmed (us/futures/cfd optimal)
    max_entries_per_day: 6       # Perf analysis: was 11/day, commission drag $292
    market_overrides:
      crypto:
        partial_exit_pct: 3.0    # CPCV 2026-02-16: crypto wants later partials (paused: EU IB)
        stop_atr_minimum: 6.0    # CPCV 2026-02-16: crypto wants widest stops (paused: EU IB)
      us_stock:
        breakeven_pct: 1.0       # CPCV 2026-02-16: US stocks want later breakeven
      european:
        stop_atr_minimum: 4.5    # CPCV 2026-02-22: European wants wider floor (was 3.0, reversed)
      cfd:
        stop_atr_minimum: 6.0    # CPCV 2026-02-22: CFDs want widest stops

  max:
    breakeven_pct: 0.5           # CPCV 2026-02-16: lowered from 0.75
    stop_atr_minimum: 3.0        # CPCV 2026-02-16: confirmed
    market_overrides:
      futures:
        stop_atr_minimum: 6.0    # CPCV 2026-02-22: futures wants widest floor
      cfd:
        stop_atr_minimum: 4.5    # CPCV 2026-02-22: CFDs reduced from 6.0 (was overfit)
```

**Override resolution order** (implemented in `TradingConfig.get_atr_trail_multiplier()`, `get_breakeven_pct()`, `get_tier1_profit_pct()`):

1. Check `portfolio_exit_overrides[portfolio_name]` for the specific field
2. If MAX, use MAX-specific dedicated config
3. Fall back to global `exit:` defaults

**Dataclass** (`src/core/trading_config.py`):

```python
@dataclass(frozen=True)
class PortfolioExitOverrides:
    """Per-portfolio exit parameter overrides. None = use global default."""
    trailing_stock: float | None = None
    trailing_crypto: float | None = None
    breakeven_pct: float | None = None
    tier1_profit_pct: float | None = None
    partial_exit_pct: float | None = None
    stop_atr_minimum: float | None = None
    er_stock: float | None = None
    er_crypto: float | None = None
    max_entries_per_day: int | None = None   # Daily entry cap (v3.78.0)
    market_overrides: dict | None = None     # Per-market overrides (v3.78.0)
```

**Accessing in Python**:

```python
config = TradingConfig.from_config_yaml()

# Get ATR trail multiplier for SMART portfolio (stock)
trail = config.get_atr_trail_multiplier("AAPL", portfolio_name="smart")
# Returns 2.5 (override), not 2.0 (global)

# Get breakeven for CONSERVATIVE portfolio
be = config.get_breakeven_pct(portfolio_name="conservative")
# Returns 0.75 (override), not 1.0 (global)

# Get daily entry cap for SMART portfolio
max_entries = config.get_max_entries_per_day(portfolio_name="smart")
# Returns 6 (override), or None if uncapped
```

**Config sync warning**: When adding a new override field, update ALL FOUR sync points: `config.yaml`, `src/config/dataclasses.py` (`PortfolioExitOverrides`), `src/config/loader.py`, and `src/core/trading_config.py` (`PortfolioExitOverrides` + `_from_raw_dict()`).

---

## Dynamic R:R Configuration

HYBRID and MAX portfolios use VIX-based dynamic Risk:Reward thresholds instead of a static minimum. This adapts entry selectivity to current market volatility.

### How Dynamic R:R Works

The system selects a minimum R:R ratio based on the current VIX level:

| VIX Level | Condition | R:R Used | Rationale |
|-----------|-----------|----------|-----------|
| High | VIX > `rr_high` (25) | `rr_high_vol` | More range available, tighter R:R acceptable |
| Normal | `rr_low` <= VIX <= `rr_high` | `rr_normal_vol` | Standard conditions |
| Low | VIX < `rr_low` (15) | `rr_low_vol` | Less range, accept lower R:R |

The VIX thresholds `rr_high` and `rr_low` are defined globally in the `vix_thresholds:` section:

```yaml
vix_thresholds:
  rr_high: 25                   # VIX > 25: use rr_high_vol
  rr_low: 15                    # VIX < 15: use rr_low_vol
```

### HYBRID Dynamic R:R

HYBRID uses separate configs for crypto and stock paths:

```yaml
entry:
  # HYBRID crypto path (same strategy as MAX crypto)
  hybrid_crypto:
    min_score: 45                # Staged CPCV 2026-02-16
    dynamic_rr: true             # VIX-based dynamic R:R
    rr_high_vol: 2.0             # VIX > 25: tighter R:R
    rr_normal_vol: 1.7           # CPCV 2026-02-14: raised from 1.3
    rr_low_vol: 1.2              # VIX < 15: relaxed R:R

  # HYBRID stock path (CARVER filters + dynamic R:R)
  hybrid_stock:
    min_score: 45                # CPCV 2026-02-11: raised from 40
    dynamic_rr: true             # VIX-based dynamic R:R
    rr_high_vol: 2.0             # VIX > 25
    rr_normal_vol: 1.7           # 2026-02-20: lowered from 1.9 (was blocking EU stocks)
    rr_low_vol: 1.2              # VIX < 15
```

### MAX Dynamic R:R

MAX differentiates crypto and stock entry thresholds under the `max:` section:

```yaml
max:
  entry:
    crypto:
      dynamic_rr: true
      rr_high_vol: 2.0           # VIX > 25
      rr_normal_vol: 1.7         # CPCV 2026-02-14: raised from 1.5
      rr_low_vol: 1.2            # VIX < 15
      min_rr_ratio: 1.2          # Absolute minimum (fallback)

    stock:
      dynamic_rr: true
      rr_high_vol: 2.5           # VIX > 25 (stricter for stocks)
      rr_normal_vol: 1.9         # Staged CPCV 2026-02-16: confirmed optimal
      rr_low_vol: 1.5            # VIX < 15 (still higher than crypto)
      min_rr_ratio: 1.5          # Absolute minimum (fallback)
```

**Dataclasses** (`src/core/trading_config.py`):

```python
@dataclass(frozen=True)
class HybridCryptoConfig:
    min_score: int = 45
    dynamic_rr: bool = True
    rr_high_vol: float = 2.0
    rr_normal_vol: float = 1.7
    rr_low_vol: float = 1.2

@dataclass(frozen=True)
class HybridStockConfig:
    min_score: int = 45
    dynamic_rr: bool = True
    rr_high_vol: float = 2.0
    rr_normal_vol: float = 1.7
    rr_low_vol: float = 1.2
```

---

## Futures Configuration

Futures are traded via CME micro contracts on IBKR. All contract specifications live in a single registry: `src/core/futures_registry.py`.

### Registry Pattern

Instead of scattering contract parameters across config/commission/sizing/routing, the project uses a frozen dataclass registry as the single source of truth:

```python
# src/core/futures_registry.py
@dataclass(frozen=True)
class FuturesContractSpec:
    symbol: str               # Internal: "MES-FUT"
    yahoo_ticker: str         # Yahoo: "ES=F"
    ib_symbol: str            # IB API: "MES"
    ib_exchange: str          # "CME", "COMEX", "NYMEX", "CFE", "EUREX", "CBOT"
    currency: str             # "USD" or "EUR"
    multiplier: float         # Contract multiplier
    margin_per_contract: float  # Approximate initial margin USD
    commission_per_side: float  # Flat commission per contract per side
    cycle: str                # "monthly" or "quarterly"
    expiry_rule: str          # "third_friday", "third_wednesday", etc.
    roll_days: int = 5        # Days before expiry to trigger auto-roll (15 for physical delivery futures)
    asset_subclass: str = ""  # "equity_index", "commodity", "volatility", etc.
```

### Contract Specifications (11 contracts)

| Symbol | IB Symbol | Exchange | Multiplier | Margin | Commission | Cycle | Expiry Rule |
|--------|-----------|----------|------------|--------|------------|-------|-------------|
| MET-FUT | MET | CME | 0.1 | $500 | $0.25 | Monthly | Last Friday |
| MES-FUT | MES | CME | 5.0 | $1,800 | $0.62 | Quarterly | Third Friday |
| MNQ-FUT | MNQ | CME | 2.0 | $2,200 | $0.62 | Quarterly | Third Friday |
| M2K-FUT | M2K | CME | 5.0 | $800 | $0.62 | Quarterly | Third Friday |
| MGC-FUT | MGC | COMEX | 10.0 | $1,500 | $0.62 | Monthly | Last Business Day |
| MCL-FUT | MCL | NYMEX | 100.0 | $1,000 | $0.62 | Monthly | Last Business Day |
| SIL-FUT | SIL | COMEX | 5,000.0 | $12,000 | $1.50 | Monthly | Last Business Day |
| NG-FUT | NG | NYMEX | 10,000.0 | $2,500 | $1.50 | Monthly | Last Business Day |
| VX-FUT | VIX | CFE | 1,000.0 | $10,000 | $1.32 | Monthly | Third Wednesday |
| FESX-FUT | ESTX50 | EUREX | 10.0 | $2,500 | $0.50 | Quarterly | Third Friday |
| 10Y-FUT | ZN | CBOT | 1,000.0 | $2,000 | $0.85 | Quarterly | Last Business Day |

### config.yaml Futures Section

```yaml
futures:
  mode: "paper"                   # "paper" or "live"
  met:
    enabled: true
    multiplier: 0.1               # ETH per contract
    margin_per_contract: 500.0    # Approximate initial margin USD
    commission_per_contract: 0.25 # CME MET commission per side
    commission_min: 0.50          # Minimum commission per order
    roll_days_before_expiry: 5    # Auto-roll N days before expiry (15 for physical delivery futures)
  max_hold_hours: 720             # Extended (was 48h). Premature time exits destroy futures profits
```

### Sizing: Margin-Based (Not Notional)

Futures sizing uses margin, not notional value. The formula is:

```
max_value = equity * max_position_pct  (e.g., $10,000 * 0.20 = $2,000)
contracts = floor(max_value / margin_per_contract)
```

At $10K equity with 20% max position ($2,000 available):
- MES: $2,000 / $1,800 = 1 contract
- M2K: $2,000 / $800 = 2 contracts
- SIL: $2,000 / $12,000 = 0 contracts (too expensive)

**Warning**: Do NOT use `max_value / (price * multiplier)` for futures. That calculates notional exposure, not margin cost. See Bug Prevention #23 in `docs/BUG_PREVENTION.md`.

### Lookup Functions

```python
from src.core.futures_registry import get_contract_spec, get_all_futures_symbols

spec = get_contract_spec("MES-FUT")
print(spec.margin_per_contract)  # 1800.0
print(spec.ib_exchange)          # "CME"

all_symbols = get_all_futures_symbols()
# {'MET-FUT', 'MES-FUT', 'MNQ-FUT', 'M2K-FUT', 'MGC-FUT', ...}
```

---

## Forex Configuration

Four major pairs are supported via IB CASH contracts. All specifications live in `FOREX_REGISTRY` in `src/core/futures_registry.py`.

### Pair Specifications

| Symbol | Yahoo Ticker | Base/Quote | Pip Size | Min Lot | Commission |
|--------|-------------|------------|----------|---------|------------|
| EURUSD-FX | EURUSD=X | EUR/USD | 0.0001 | 1,000 | 0.20 bps ($2 min) |
| GBPUSD-FX | GBPUSD=X | GBP/USD | 0.0001 | 1,000 | 0.20 bps ($2 min) |
| USDJPY-FX | USDJPY=X | USD/JPY | 0.01 | 1,000 | 0.20 bps ($2 min) |
| AUDUSD-FX | AUDUSD=X | AUD/USD | 0.0001 | 1,000 | 0.20 bps ($2 min) |

**Note**: JPY pairs use pip size 0.01 (not 0.0001).

### config.yaml Forex Section

```yaml
forex:
  mode: "paper"                   # "paper" or "live"
  commission_bps: 0.20            # Basis points on notional value
  commission_min: 2.00            # Minimum commission per order ($2)
  max_hold_hours: 720             # Extended (was 48h). Premature time exits destroy forex profits
  trailing_atr_multiplier: 2.0    # ATR trailing stop multiplier
```

### Dataclass

```python
# src/core/futures_registry.py
@dataclass(frozen=True)
class ForexPairSpec:
    symbol: str          # "EURUSD-FX"
    yahoo_ticker: str    # "EURUSD=X"
    ib_base: str         # "EUR"
    ib_quote: str        # "USD"
    pip_size: float      # 0.0001 (or 0.01 for JPY pairs)
    min_lot: int         # 1000
    commission_bps: float  # 0.20
    commission_min: float  # $2.00
    multiplier: float = 1.0  # Forex always 1:1
```

### Lookup Functions

```python
from src.core.futures_registry import get_forex_spec, get_all_forex_symbols

spec = get_forex_spec("EURUSD-FX")
print(spec.pip_size)        # 0.0001
print(spec.ib_base)         # "EUR"

all_fx = get_all_forex_symbols()
# {'EURUSD-FX', 'GBPUSD-FX', 'USDJPY-FX', 'AUDUSD-FX'}
```

---

## CFD Index Configuration

Ten global index CFDs provide broad market exposure with no expiry/roll complexity, tight spreads, and low margin. All specifications live in `CFD_REGISTRY` in `src/core/futures_registry.py`.

### Index Specifications

| Symbol | Index | IB Symbol | Currency | Margin | Spread | Region | Market |
|--------|-------|-----------|----------|--------|--------|--------|--------|
| IBUS500-CFD | S&P 500 | IBUS500 | USD | 5% | 0.5 bps | US | US |
| IBUS30-CFD | Dow Jones 30 | IBUS30 | USD | 5% | 1.0 bps | US | US |
| IBUST100-CFD | Nasdaq 100 | IBUST100 | USD | 5% | 1.0 bps | US | US |
| IBDE40-CFD | DAX 40 | IBDE40 | EUR | 5% | 1.0 bps | EU | EU |
| IBGB100-CFD | FTSE 100 | IBGB100 | GBP | 5% | 1.0 bps | EU | UK |
| IBFR40-CFD | CAC 40 | IBFR40 | EUR | 5% | 1.5 bps | EU | EU |
| IBES35-CFD | IBEX 35 | IBES35 | EUR | 5% | 2.0 bps | EU | EU |
| IBAU200-CFD | ASX 200 | IBAU200 | AUD | 5% | 1.5 bps | Asia | AU |
| IBJP225-CFD | Nikkei 225 | IBJP225 | JPY | 5% | 2.0 bps | Asia | JP |
| IBHK50-CFD | Hang Seng 50 | IBHK50 | HKD | 5% | 2.0 bps | Asia | HK |

### config.yaml CFD Section

```yaml
cfd:
  mode: "paper"                   # "paper" or "live"
  max_hold_hours: 720             # Extended (was 48h). Premature time exits destroy CFD profits
  margin_buffer: 1.2              # Buffer multiplier for margin calculations
  trailing_atr_multiplier: 2.0    # ATR trailing stop multiplier for CFDs
  max_notional_pct: 100.0         # Cap notional exposure at 100% of equity
```

### Sizing: Dual-Cap (Margin + Notional)

CFD sizing uses a dual-cap to prevent excessive leverage. With 5% margin and 20% max position, the raw margin-based calculation would allow 20:1 leverage, which saturates the circuit breaker (6% heat limit). The fix uses:

```
margin_contracts = floor(max_value / (price * margin_pct/100 * margin_buffer))
notional_contracts = floor(equity * max_notional_pct/100 / price)
contracts = min(margin_contracts, notional_contracts)
```

The `max_notional_pct: 100.0` caps notional exposure at 100% of equity regardless of how much margin is available. See Bug Prevention #33 in `docs/BUG_PREVENTION.md`.

### Dataclass

```python
# src/core/futures_registry.py
@dataclass(frozen=True)
class CfdIndexSpec:
    symbol: str          # "IBUS500-CFD"
    yahoo_ticker: str    # "^GSPC" (index ticker for data)
    ib_symbol: str       # "IBUS500"
    ib_exchange: str     # "SMART"
    currency: str        # "USD", "EUR", "GBP", "AUD", "JPY", "HKD"
    multiplier: float    # Always 1.0 for CFD indices
    margin_pct: float    # Margin as % of notional (e.g. 5.0 = 5%)
    spread_bps: float    # Typical spread in basis points
    region: str          # "us", "eu", "asia"
    market: str          # Market hours key: "US", "EU", "UK", "JP", "HK", "AU"
```

### Commission Model

CFD commissions are spread-based (not per-share or per-contract):

```
commission = notional_value * (spread_bps / 10000)
```

For example, 1 contract of IBUS500-CFD at $5,200 with 0.5 bps spread = $5,200 * 0.00005 = $0.26 per side.

### Lookup Functions

```python
from src.core.futures_registry import get_cfd_spec, get_all_cfd_symbols

spec = get_cfd_spec("IBUS500-CFD")
print(spec.margin_pct)     # 5.0
print(spec.currency)       # "USD"

all_cfds = get_all_cfd_symbols()
# {'IBUS500-CFD', 'IBUS30-CFD', 'IBUST100-CFD', 'IBDE40-CFD', ...}
```

**Currency warning**: CFD symbols use the `-CFD` suffix and do NOT encode their trading currency. Always use `CfdIndexSpec.currency` from the registry, not exchange-suffix matching. See Bug Prevention #30.

---

## Adaptive ATR Configuration

The adaptive ATR system adjusts trailing stops based on recent vs. historical volatility. When recent volatility is elevated, stops widen to avoid premature exits; when volatility is low, stops tighten to lock in more profit.

```yaml
exit:
  trailing_stop:
    adaptive:
      enabled: true
      recent_window: 5            # Days for recent volatility (ATR)
      historical_window: 20       # Days for historical volatility (ATR)
      high_vol_ratio: 1.5         # If recent/historical > 1.5, widen stop
      high_vol_adjustment: 1.3    # Multiply base ATR by 1.3x when high vol
      low_vol_ratio: 0.7          # If recent/historical < 0.7, tighten stop
      low_vol_adjustment: 0.85    # Multiply base ATR by 0.85x when low vol
```

### How It Works

1. Calculate `ratio = ATR(recent_window) / ATR(historical_window)`
2. If `ratio > high_vol_ratio` (1.5): multiply the base ATR trail by `high_vol_adjustment` (1.3x, wider stop)
3. If `ratio < low_vol_ratio` (0.7): multiply the base ATR trail by `low_vol_adjustment` (0.85x, tighter stop)
4. Otherwise: use the base ATR trail unchanged

**Example**: Base trail = 2.0x ATR. Recent ATR = 3.5, Historical ATR = 2.0. Ratio = 1.75 > 1.5 (high vol). Adjusted trail = 2.0 * 1.3 = 2.6x ATR. The wider stop prevents whipsaw exits during volatile periods.

### Dataclass

```python
# src/config/dataclasses.py
@dataclass
class AdaptiveAtrConfig:
    enabled: bool = True
    recent_window: int = 5
    historical_window: int = 20
    high_vol_ratio: float = 1.5
    high_vol_adjustment: float = 1.3
    low_vol_ratio: float = 0.7
    low_vol_adjustment: float = 0.85
```

---

## Overnight Holding Strategy

Controls whether positions are held overnight or closed at end-of-day.

```yaml
overnight_holding:
  enabled: true

  stocks:
    hold_monday: true                # Hold Mon night -> Tue open
    hold_tuesday: true               # Hold Tue night -> Wed open
    hold_wednesday: true             # Hold Wed night -> Thu open
    hold_thursday: true              # Hold Thu night -> Fri open
    hold_friday: false               # NEVER hold over weekend (gap risk)

    # EOD overnight hold override (v3.78.0)
    allow_overnight_stocks: true     # Skip EOD close Mon-Thu (let stocks run overnight)
    protective_close_loss_pct: -2.0  # Force EOD close if unrealized loss > 2%
    protective_close_vix: 30         # Force EOD close if VIX > 30

    friday_close_minutes_before: 30  # Close 30 min before each market's close
    friday_close_times:
      US: "15:30"                    # NYSE/NASDAQ
      UK: "16:00"                    # LSE
      EU: "17:00"                    # Euronext
      JP: "14:30"                    # TSE
      HK: "15:30"                    # HKEX
      SG: "16:30"                    # SGX
      IN: "15:00"                    # NSE
      AU: "15:30"                    # ASX

  crypto:
    ignore_day_of_week: true         # 24/7 market, no day rules
    keep_existing_24h_max: true      # Keep existing max hold time

  # Estimated overnight financing costs (bps per day on notional value)
  # IB charges: benchmark rate (~4.3%) + spread (1.5%) = ~5.8% p.a. = ~1.6 bps/day
  # These are ESTIMATES for display purposes — actual IB charges may vary
  overnight_financing:
    stocks_bps: 1.6                  # ~5.8% p.a. (benchmark + 1.5%, margin positions)
    futures_bps: 0.0                 # No swap (daily settlement)
    forex_bps: 1.0                   # Average swap estimate (pair-dependent)
    cfd_bps: 1.6                     # Same as stocks (benchmark + 1.5%)
    crypto_bps: 3.0                  # Exchange financing estimate

  protective_close:
    enabled: false                   # DISABLED — backtest showed -$4,607 impact
```

**Overnight Financing Estimates** (v3.100.6):
- Computed by `count_overnights()` and `calculate_overnight_fee()` in `src/core/commission.py`
- `count_overnights()` counts weekday market closes between entry time and current time (weekends excluded)
- `calculate_overnight_fee()` = `notional_value * (bps / 10000) * number_of_overnights`
- Rates are per-asset-type estimates; actual IB charges may vary by account, currency, and benchmark rate
- Displayed in Telegram: `ON:$X` in `/trades` bracket, `ON` row in `/status`, `ON` row in `/daily`
- Futures rate is 0.0 bps because futures use daily mark-to-market settlement (no swap/financing)

**EOD Overnight Override Logic** (v3.78.0):
- Mon-Thu: International stocks are allowed to hold overnight (`allow_overnight_stocks: true`)
- Protective conditions force same-day close even when overnight holding is allowed:
  - Position has unrealized loss > 2% (`protective_close_loss_pct: -2.0`)
  - VIX is above 30 (`protective_close_vix: 30`)
- Friday: All stock positions close regardless (weekend gap risk)
- Crypto: Unaffected (24/7 market with separate max hold rules)

---

## CARVER-Specific Settings

CARVER uses Robert Carver's volatility-targeting methodology combined with Half-Kelly position sizing and market regime awareness. It is the most sophisticated position sizing strategy in the system.

### config.yaml CARVER Section

```yaml
carver:
  # ATR-based position sizing (volatility targeting)
  atr_risk_pct: 1.0              # Risk 1% of equity per trade
  atr_multiplier: 1.5            # Stop at 1.5x ATR distance (tighter initial stops)
  max_position_pct: 0.2          # Max 20% of equity per position

  # Half-Kelly criterion
  kelly_min_trades: 20           # Min trades before using Kelly (use default before)
  kelly_default_fraction: 0.02   # Default 2% if not enough trades
  kelly_max_fraction: 0.10       # Cap Kelly at 10% (CPCV 2026-02-13 rerun)

  # Transition state adjustments (regime-based sizing)
  bull_early_multiplier: 1.0     # Full size in early bull
  bull_established_multiplier: 1.0
  bull_late_multiplier: 0.5      # 50% size in late bull (potential reversal)
  bear_early_multiplier: 1.0     # Full size in early bear
  bear_established_multiplier: 1.0
  bear_late_multiplier: 0.5      # 50% size in late bear
  sideways_multiplier: 0.7       # 70% size in sideways (choppy)

  # Transition detection thresholds
  early_transition_days: 5       # Days since SMA cross for EARLY state
  late_bull_rsi: 70              # RSI threshold for LATE bull
  late_bear_rsi: 30              # RSI threshold for LATE bear
  late_bull_sma_extension: 1.05  # Close > SMA20 * 1.05 = LATE bull
  late_bear_sma_extension: 0.95  # Close < SMA20 * 0.95 = LATE bear
```

### Half-Kelly Sizing

The Kelly criterion determines optimal position size based on historical win rate and payoff ratio:

```
full_kelly = win_rate - (1 - win_rate) / payoff_ratio
half_kelly = full_kelly * kelly_multiplier (0.5)
```

- Requires `kelly_min_trades` (20) completed trades before activating
- Before enough trades: uses `kelly_default_fraction` (2%)
- Capped at `kelly_max_fraction` (10%) to prevent oversizing
- Uses Half-Kelly (0.5x) for safety margin

### Regime Transition Detection

CARVER detects 7 market states and adjusts position size accordingly:

| State | Detection Logic | Size Multiplier |
|-------|----------------|-----------------|
| Bull Early | SMA cross < 5 days ago, RSI < 70 | 1.0x |
| Bull Established | SMA cross > 5 days ago, RSI < 70 | 1.0x |
| Bull Late | RSI > 70 OR close > SMA20 * 1.05 | 0.5x |
| Bear Early | SMA cross < 5 days ago, RSI > 30 | 1.0x |
| Bear Established | SMA cross > 5 days ago, RSI > 30 | 1.0x |
| Bear Late | RSI < 30 OR close < SMA20 * 0.95 | 0.5x |
| Sideways | No clear trend (ADX low) | 0.7x |

### Dataclass

```python
# src/core/trading_config.py
@dataclass(frozen=True)
class CarverConfig:
    atr_risk_pct: float = 1.0
    atr_multiplier: float = 1.5
    max_position_pct: float = 20.0   # Stored as 20.0, divide by 100 when using
    kelly_min_trades: int = 20
    kelly_default_fraction: float = 0.02
    kelly_max_fraction: float = 0.10
    bull_early_mult: float = 1.0
    bull_established_mult: float = 1.0
    bull_late_mult: float = 0.5
    bear_early_mult: float = 1.0
    bear_established_mult: float = 1.0
    bear_late_mult: float = 0.5
    sideways_mult: float = 0.7
    early_transition_days: int = 5
    late_bull_rsi: float = 70.0
    late_bear_rsi: float = 30.0
    late_bull_sma_extension: float = 1.05
    late_bear_sma_extension: float = 0.95
```

---

## MAX Portfolio Configuration

MAX is the CPCV-optimized portfolio with differentiated parameters for crypto vs. stocks. It uses the most aggressively tuned parameters based on combinatorial purged cross-validation with 22 symbols.

### config.yaml MAX Section

```yaml
max:
  enabled: true
  executor: paper                     # paper | ib | both (v3.103.0 unified executor)

  # Entry thresholds (per asset class)
  entry:
    crypto:
      min_quality: "GOOD"
      min_score: 45              # Staged CPCV 2026-02-16: all markets converge on 45
      dynamic_rr: true           # VIX-based dynamic R:R
      rr_high_vol: 2.0           # VIX > 25
      rr_normal_vol: 1.7         # CPCV 2026-02-14: raised from 1.5
      rr_low_vol: 1.2            # VIX < 15
      min_rr_ratio: 1.2          # Absolute minimum (fallback)
    stock:
      min_quality: "GOOD"
      min_score: 40              # Relaxed from 45 (v3.114.7): no crypto in EU IB, stocks need wider funnel
      dynamic_rr: true
      rr_high_vol: 2.0           # Relaxed from 2.5 (v3.114.7): align with crypto R:R (no crypto available)
      rr_normal_vol: 1.9         # Staged CPCV 2026-02-16: confirmed optimal
      rr_low_vol: 1.5            # Higher floor than crypto
      min_rr_ratio: 1.5          # Absolute minimum (fallback)

  # Trailing stops (ATR multipliers)
  trailing:
    crypto: 2.0                  # CPCV 2026-02-14: matches global 2.0
    stock: 2.5                   # CPCV 2026-02-14: wider stock trail (was 2.0)
    leveraged: 3.0               # Same as default

  # Breakeven thresholds (per asset class)
  breakeven:
    crypto_pct: 1.25             # Staged CPCV 2026-02-16: raised from 0.75 (let crypto run)
    stock_pct: 0.5               # CPCV 2026-02-16: lowered from 0.75 (5/7 markets agree)

  # Partial exit settings
  partial_exit:
    crypto_pct: 1.5              # Staged CPCV 2026-02-16: lowered from 2.0
    stock_pct: 2.0               # Staged CPCV 2026-02-16: confirmed
    exit_fraction: 0.5           # Exit 50% of position

  # Tiered trailing (per asset class)
  tiered:
    enabled: true
    crypto:
      tier1_profit_pct: 2.0      # Relaxed from 1.5 — let winners run longer
      tier1_multiplier: 1.2
      tier2_profit_pct: 4.0      # At +4% profit, tighten to 0.85x ATR
      tier2_multiplier: 0.85
    stock:
      tier1_profit_pct: 2.0      # Relaxed from 1.5 — let winners run longer
      tier1_multiplier: 1.2
      tier2_profit_pct: 4.0      # At +4% profit, tighten to 0.85x ATR
      tier2_multiplier: 0.85

  # Position sizing (uses CARVER methodology)
  sizing:
    use_carver: true             # ATR-based sizing like CARVER
    atr_risk_pct: 1.0            # Risk 1% of equity per trade
    kelly_enabled: true          # Use Kelly criterion
    kelly_min_trades: 20
    kelly_default: 0.02
    kelly_max: 0.10

  # Time exits
  time_exits:
    crypto_max_hold_hours: 24    # Auto-exit crypto after 24h
    stock_max_hold_hours: 48     # Auto-exit stocks after 48h
```

### Key Differences from Other Portfolios

| Feature | CON/SMART/CARVER | MAX |
|---------|-----------------|-----|
| Entry thresholds | Single `min_score` | Per-asset (crypto 45, stock 45) |
| R:R requirement | Static `min_rr_ratio: 1.2` | Dynamic VIX-based (1.2-2.5) |
| Breakeven | Global default | Per-asset (crypto 1.25%, stock 0.5%) |
| Partial exit | Single threshold | Per-asset (crypto 1.5%, stock 2.0%) |
| Tiered trailing | Global tier1/tier2 | Per-asset (crypto 2.0%/4%, stock 2.0%/4%) |
| Sizing | Varies by portfolio | CARVER methodology with Kelly |

### Dataclass Hierarchy

MAX uses a rich dataclass hierarchy to support per-asset differentiation:

```python
# src/core/trading_config.py
@dataclass(frozen=True)
class MaxEntryConfig:
    min_quality: str = "GOOD"
    min_score: int = 45
    dynamic_rr: bool = True
    rr_high_vol: float = 2.0
    rr_normal_vol: float = 1.7
    rr_low_vol: float = 1.2
    min_rr_ratio: float = 1.2

@dataclass(frozen=True)
class MaxConfig:
    enabled: bool = True
    entry_crypto: MaxEntryConfig | None = None   # Defaults in __post_init__
    entry_stock: MaxEntryConfig | None = None     # Defaults in __post_init__
    trailing_crypto: float = 2.0
    trailing_stock: float = 2.5
    trailing_leveraged: float = 3.0
    breakeven_crypto_pct: float = 1.25
    breakeven_stock_pct: float = 0.5
    partial_exit_crypto_pct: float = 1.5
    partial_exit_stock_pct: float = 2.0
    partial_exit_fraction: float = 0.5
    crypto_max_hold_hours: int = 24
    stock_max_hold_hours: int = 48
    use_carver_sizing: bool = True
```

---

## Unified IB Executor (v3.103.0)

Controls whether portfolios route entries and exits through Interactive Brokers. The unified executor replaces the standalone `ib_live_v4.py` daemon with per-portfolio execution routing inside `paper_trader_v4.py`.

### Per-Portfolio Executor Field

Each portfolio has an `executor` field in its `entry:` section (or `max:` section for MAX):

| Value | Behavior |
|-------|----------|
| `paper` | Paper trading only (default). Entries/exits update JSON state file. |
| `ib` | IB execution only. Orders placed via IB API; paper state not updated. |
| `both` | Dual tracking. Paper state updated AND IB orders placed. Enables TCA comparison. |

### ib_executor Section

```yaml
ib_executor:
  enabled: false                      # Master switch for IB execution
  host: "127.0.0.1"                   # IB TWS/Gateway host
  port: 7497                          # 7497=TWS Paper, 7496=TWS Live, 4002=Gateway Paper
  client_id: 10                       # IB client ID (fixed, with zombie wait)
  bracket_order_timeout: 30           # Seconds to wait for bracket child IDs
  contract_cache_ttl: 86400           # Cache qualified contracts for 24h
  use_native_trailing: false          # Use IB TRAIL orders for stops
  dry_run: false                      # Log decisions but don't place orders
```

**Important**: Even if a portfolio has `executor: both`, orders are only placed if `ib_executor.enabled: true`. The master switch takes precedence.

### Dataclass

```python
# src/config/dataclasses.py
@dataclass(frozen=True)
class IBExecutorConfig:
    enabled: bool = False
    host: str = "127.0.0.1"
    port: int = 7497
    client_id: int = 10
    bracket_order_timeout: int = 30
    contract_cache_ttl: int = 86400
    use_native_trailing: bool = False
    dry_run: bool = False
```

### Architecture

The unified executor uses the **Strategy pattern** via `BaseExecutor` protocol (`src/core/executor.py`):

| Component | File | Responsibility |
|-----------|------|----------------|
| `BaseExecutor` | `src/core/executor.py` | Protocol: `enter()`, `exit()`, `modify_stop()` |
| `ExecutorResult` | `src/core/executor.py` | Standardized return: fill_price, fill_shares, commission, order_ids |
| `PaperExecutor` | `src/paper_trading/paper_executor.py` | JSON state file updates |
| `IBExecutor` | `src/ib_live/ib_executor.py` | IB API order placement + bracket orders |
| `reconciler` | `src/ib_live/reconciler.py` | Startup + periodic IB vs paper position reconciliation |

When `executor: both`, `paper_trader_v4.py` calls `PaperExecutor.enter()` first (paper state), then `IBExecutor.enter()` (IB API). The `ib_execution` dict on the Position records real IB fill prices and order IDs for TCA comparison.

### Reconciliation (Startup + Periodic)

On startup with `ib_executor.enabled: true`, the reconciler compares paper positions against IB positions. Since v3.126.0, reconciliation also runs periodically every 30 minutes at runtime via `_periodic_ib_reconciliation()`.

| State | Paper | IB | Action |
|-------|-------|-----|--------|
| SYNC | Has position | Has position | Normal — verify sizes match |
| CLOSE_PAPER | Has position | No position | Close paper position (IB already exited) |
| PAPER_ONLY | Has position (no IB execution) | No position | Leave as paper-only, no action needed |
| ORPHAN_IB | No position | Has position | Auto-queue to `ib_close_requests.json` as `DEFERRED_ORPHAN` (v3.125.0) |

**IB Close Request Lifecycle (v3.125.0+)**: Failed close attempts are auto-retried (max 5, 24h TTL). Market-closed re-queues renew TTL. Telegram alert on max retries exhausted.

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
