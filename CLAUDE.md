# Trading Bot - Claude Code Guidelines

## Project Overview

Python trading bot for paper trading with 5 portfolio strategies.
**Paper Trading V3**: 5 portfolio comparison (AGGRESSIVE vs CONSERVATIVE vs HYBRID vs SMART vs CARVER).

## Quick Commands

```bash
# V3 PAPER TRADING (5 portfolios: AGG/CON/HYBRID/SMART/CARVER)
python paper_trader_v3.py                      # Run V3 (auto mode, 5min scan interval)
python paper_trader_v3.py --status             # Portfolio status
python paper_trader_v3.py --capital 20000      # Custom initial capital (default: $10,000)
python paper_trader_v3.py --interval 60        # Custom scan interval in seconds (default: 300)
python paper_trader_v3.py --reset              # Reset all 5 portfolios to initial state

# IB LIVE INDEPENDENT TRADER (bracket orders + trailing stops)
python paper_trader_ib_live.py                 # Run independent IB trader (requires IB Gateway)
python paper_trader_ib_live.py --status        # Show IB Live status
python paper_trader_ib_live.py --dry-run       # Log actions without executing orders

# IB MIRROR (copies V3 HYBRID to IB)
python paper_trader_ib.py                      # Run mirror daemon
python paper_trader_ib.py --status             # Show mirror status
python paper_trader_ib.py --comparison         # Show V3 vs IB comparison

# TELEGRAM BOT
python telegram_daemon.py                      # Start Telegram bot
# Commands: /status, /positions, /trades, /signals, /regime, /sectors, /analytics, /help

# DAEMON MANAGEMENT
python daemon_watchdog.py                      # Auto-restart crashed daemons (monitoring loop)
python daemon_watchdog.py --status             # Check daemon status
python daemon_watchdog.py --start <name>       # Start daemon (paper_trader_v3, paper_trader_ib_live, telegram_daemon)
python daemon_watchdog.py --stop <name>        # Stop specific daemon
python daemon_watchdog.py --stop-all           # Stop all daemons
python daemon_watchdog.py --restart <name>     # Restart specific daemon
python daemon_watchdog.py --restart-all        # Restart all daemons (preferred after code changes)

# ANALYSIS & VALIDATION
python validation/walk_forward_validate.py AAPL        # Validate single symbol
python validation/walk_forward_validate.py --all       # Validate all symbols
python validation/walk_forward_validate.py --crypto    # Crypto only (4H)
python validation/walk_forward_validate.py --stocks    # Stocks only (5m)
python validation/walk_forward_validate.py --save      # Save results to JSON

# WEEKLY SYMBOL VALIDATION (scheduled or manual)
python scripts/weekly_symbol_validator.py              # Validate new symbols from all watchlists
python scripts/weekly_symbol_validator.py --revalidate-all  # Re-validate all symbols
python scripts/weekly_symbol_validator.py --market crypto   # Only crypto symbols
python scripts/weekly_symbol_validator.py --dry-run    # Preview without updating files
python scripts/weekly_symbol_validator.py --notify     # Send Telegram report
python scripts/weekly_symbol_validator.py --summary    # Show per-portfolio validation summary
python scripts/weekly_symbol_validator.py --portfolio SMART  # Filter results for specific portfolio

# SCANNING & ANALYSIS
python cli/scan.py simple                      # Quick signal scan
python cli/scan.py market                      # Full market scan
python cli/scan.py gap                         # Gap scanner
python cli/status.py --full                    # Full system status
python cli/status.py --health --fix            # Health check with auto-fix
```

## V3 Five Portfolio Architecture

V3 runs **five portfolios** simultaneously with different entry criteria:

| Portfolio | Quality | Score | Filters |
|-----------|---------|-------|---------|
| **AGGRESSIVE** | EXCELLENT only | > 35 | Basic + Correlation (B1) |
| **CONSERVATIVE** | EXCELLENT/GOOD | > 40 | + Regime + Calendar + Sector limits + No Quantum |
| **HYBRID** | EXCELLENT/GOOD | >= 40 | Uses CARVER for stocks, SMART for crypto |
| **SMART** | EXCELLENT/GOOD | > 40 | All CON filters + A1-A5 enhancements |
| **CARVER** | EXCELLENT/GOOD | > 40 | ATR volatility targeting + Half-Kelly sizing + Regime transitions |

All portfolios share:
- Same $10,000 initial capital
- Same fee calculations (commission + spread + slippage)
- Same ATR-based trailing stops
- Same position management
- **Calendar-based exits (EOD_CLOSE)** - All portfolios close positions before market close
- B1 Correlation filter (no entry if correlation > 0.70 with existing position)
- B1b Crypto correlation uses 0.90 threshold (cryptos are highly correlated)
- B2 Cooling period (3 consecutive losses = 2h pause)
- B5 Risk:Reward filter (no entry if R:R < 1.2, relaxed from 1.5 to allow more trades)
- Cash availability check (prevents silent failures)

### Crypto Priority Evaluation

All cryptos correlate highly (>0.85), so evaluation order matters. Configured in `config.yaml`:

| Tier | Cryptos | Rationale |
|------|---------|-----------|
| 1 | BTC-USD, ETH-USD | Majors - evaluated first, become "base" position |
| 2 | SOL, AVAX, DOT, NEAR, ATOM | Alt L1s |
| 3 | LINK, UNI, AAVE, LTC, BCH, XRP, ADA, MATIC | DeFi/Utility/Legacy |
| 4 | FET, RENDER, AXS, MANA, SAND | AI/Emerging/Metaverse |
| 5 | ETC, BNB | Others |
| 6 | DOGE, SHIB | Memecoins - evaluated last |

This prevents memecoins from blocking entry of majors due to correlation.

### SMART Portfolio Features (A1-A5)

| Feature | Description | Config |
|---------|-------------|--------|
| **A1** | Partial exits - Take 50% profit at threshold | `partial_exit_pct: 1.5%` |
| **A2** | Momentum confirmation - N consecutive bars | `momentum_bars: 2` |
| **A3** | Volume filter - Volume > Nx average | `volume_multiplier: 1.3` |
| **A4** | Time-based exit - Exit after N hours | `max_hold_hours: 48` |
| **A5** | Dynamic sizing - Larger positions on strong signals | Score-based |

SMART includes ALL Conservative defensive filters plus these enhancements.

### CARVER Portfolio Features (Volatility Targeting)

Named after Rob Carver's systematic trading approach. Uses volatility-adjusted position sizing.

| Feature | Description | Config |
|---------|-------------|--------|
| **ATR Risk** | Risk 1% of equity per trade | `atr_risk_pct: 1.0` |
| **ATR Stop** | Stop at 2x ATR distance | `atr_multiplier: 2.0` |
| **Max Position** | Max 15% of equity (lower than 20%) | `max_position_pct: 0.15` |
| **Half-Kelly** | Kelly criterion with 0.5x multiplier | `kelly_max_fraction: 0.10` |
| **Regime Transitions** | Adjust size based on market phase | See multipliers below |

**Regime Transition Multipliers:**
- Bull Early/Established: 100% size
- Bull Late: 50% size (potential reversal)
- Bear Early: 100% size (for shorts)
- Bear Late: 50% size
- Sideways: 70% size (choppy markets)

CARVER requires minimum 20 trades before using Kelly sizing (uses 2% default before).

## Trading Rules (CRITICAL)

### Position Limits (per portfolio)
- **Max total**: 5 positions
- **Max stocks**: 3 positions
- **Max crypto**: 3 positions
- **Per position**: Max 20% of equity

### Exit Rules
- **Stop Loss**: ATR-based (2x ATR)
- **Breakeven**: Stop moves to entry at +0.75% profit (covers round-trip costs)
- **Trailing Stop**: ATR-based multipliers:
  - Stocks: 1.5x ATR
  - Crypto: 2.0x ATR
  - Leveraged ETFs: 2.5x ATR
- **Target (Max TP)**: ~3x ATR from entry (fixed at entry time)

### Exit Flow (All Portfolios)

1. **Initial**: Stop at 2x ATR, target at 3x ATR
2. **Breakeven**: At +0.75% profit, stop moves to entry + fees
3. **Trailing**: After breakeven, stop follows price at 1.5-2.5x ATR
4. **Tiered Trailing**: Tightens as profit grows (see below)
5. **Exit**: Whichever hits first - trailing stop or target

### Tiered Trailing Stop (Profit Protection)

As profit increases, the trailing stop tightens to protect gains:

| Profit Level | ATR Multiplier | Effect |
|--------------|----------------|--------|
| < 1.5% | Base (1.5x stock, 2.0x crypto) | Normal trailing |
| 1.5% - 3% | **1.0x ATR** | Tighter stop, protects gains |
| > 3% | **0.75x ATR** | Tightest, locks in most profit |

**Example** (stock at $100, ATR=$2):
- At +1% profit: trail at $97 (1.5x ATR = $3)
- At +2% profit: trail at $98 (1.0x ATR = $2) ← tightens
- At +4% profit: trail at $98.50 (0.75x ATR = $1.50) ← tightest

Config in `config.yaml`:
```yaml
trailing_stop:
  tiered:
    enabled: true
    tier1_profit_pct: 1.5   # At +1.5%, use tier1
    tier1_multiplier: 1.0   # 1.0x ATR
    tier2_profit_pct: 3.0   # At +3%, use tier2
    tier2_multiplier: 0.75  # 0.75x ATR
```

### Commission Structure (Realistic)
| Asset Type | Commission | Example ($2000) |
|------------|------------|-----------------|
| **Crypto** | 0.14% flat | $2.80 |
| **Stocks** | $0.005/share + 0.04% | ~$1.80 |
| **Leveraged ETFs** | $0.005/share + 0.07% | ~$2.40 |

Round-trip cost: ~0.28% crypto, ~0.20% stocks

### P&L Calculation (IMPORTANT)

The `/status` command shows P&L breakdown. Here's how each value is calculated:

| Field | Formula | Description |
|-------|---------|-------------|
| **Realized** | Σ (exit_price - entry_price) × shares | GROSS P&L from closed trades (price diff only, no fees) |
| **Unrealized** | Σ (current_price - entry_price) × shares | GROSS P&L from open positions (price diff only, no fees) |
| **Fees** | entry_fees + exit_fees + estimated_exit_fees | ALL broker fees (closed + open + pending) |
| **Total** | Realized + Unrealized - Fees | NET P&L after all costs |

**Key points:**
- `Realized` and `Unrealized` are **GROSS** (pure price difference × shares)
- `Fees` includes: closed trade fees (entry+exit) + open position entry fees + estimated exit fees
- `Unrealized` matches the sum of individual position P&Ls shown in the positions table
- `Equity` = Initial Capital ($10,000) + Total P&L

**Fees breakdown (what's included):**
| Component | Description |
|-----------|-------------|
| `closed_fees` | Entry + Exit commissions from closed trades |
| `open_entry_fees` | Entry commissions from open positions |
| `open_exit_fees` | **Estimated** exit fees (≈ entry fees) for open positions |

**Total is already NET estimated P&L** - it includes the estimated exit fees for open positions, so it represents what you'd have if you closed all positions now.

**Example:**
```
Realized  $   +50   ← closed trades made $50 gross
Unrealzd  $   -20   ← open positions down $20 gross
Fees      $   -15   ← paid $15 in broker fees
─────────────────────
Total     $   +15   ← net: 50 + (-20) - 15 = +15
Equity    $10,015   ← 10000 + 15
```

### Circuit Breakers

Unified risk protection via `CircuitBreakerManager` (config in `circuit_breakers:` section):

| Breaker | Threshold | Action | Reset |
|---------|-----------|--------|-------|
| **Daily Loss** | -2% | Halt entries | Next trading day |
| **Weekly Loss** | -5% | Halt entries | Monday |
| **Max Drawdown** | -10% | Halt indefinitely | Manual review |
| **VIX Halt** | > 35 | No new entries | When VIX < 35 |
| **Portfolio Heat** | > 6% | No new entries | When heat < 6% |

**Portfolio Heat** = Total $ at risk if ALL stops hit. Formula: `Sum(|entry - stop| * shares) / equity * 100`

- **Kill Switch**: Create file `STOP_TRADING` in project root to halt all trading

### Sector Limits (CONSERVATIVE only)
- **Max 2 per sector** (miners, biotech, etc.)
- **Quantum stocks EXCLUDED** (IONQ, RGTI, QBTS, ARQQ, QUBT) - backtest showed 49% WR with quantum vs 64% without
- **Max 1 leveraged ETF**

### European Priority (ALL portfolios)
- **European symbols get +1 position slot** (max 6 vs 5 normal)
- Backtest showed Europe: 70% WR, 1.5% max drawdown, 8.6+ profit factor
- European symbols: BA.L, RIO.L, TEF.MC, ENEL.MI, etc. (14 total)

### Calendar Filters (CONSERVATIVE only)
- **FOMC days**: No trading
- **CPI/NFP days**: Wait until 10:00 AM ET
- **Earnings**: No trades 3 days before/1 day after

### Sector Regime (CONSERVATIVE only)
- **Regional Global Proxies** (2026-01-15):
  - **US stocks**: Global=SPY (S&P 500)
  - **EU stocks**: Global=^STOXX50E (Euro Stoxx 50)
  - **Asia stocks**: Global=^N225 (Nikkei 225)
  - **Crypto**: Global=BTC-USD
- **Sector Proxy**: ETF proxy (IONQ→SOXX, HOOD→XLF, BA.L→ITA)
- **Sector VETO**: If sector BEAR, no LONG even if global BULL

| Global | Sector | LONG | SHORT | Size |
|--------|--------|------|-------|------|
| BULL | BULL | ✓ | ✗ | 100% |
| BULL | BEAR | ✗ | ✗ | SKIP |
| BULL | SIDE | ✓ | ✗ | 50% |
| BEAR | BEAR | ✗ | ✓ | 100% |
| BEAR | SIDE | ✗ | ✓ | 50% |
| SIDE | BULL | ✓ | ✗ | 70% |
| SIDE | BEAR | ✗ | ✓ | 70% |
| SIDE | SIDE | ✓ | ✓ | 50% |

## Validated Symbols (58 Total)

**US Stocks (5m)**: IONQ, RGTI, QBTS, ARQQ, QUBT, SOXS, LABD, TZA, HOOD, etc.
**Crypto (4H)**: BTC-USD, ETH-USD, SOL-USD, ATOM-USD, NEAR-USD, DOT-USD, etc.
**European (4H)**: BA.L, RIO.L, BARC.L, TEF.MC, SAN.MC, BNP.PA, ENEL.MI, etc.
**Asian (1H)**: 9432.T, 9984.T, D05.SI, U11.SI, 1810.HK, TCS.NS, etc.

## Key Files

### Main Executables
| File | Purpose |
|------|---------|
| `paper_trader_v3.py` | V3: 5-portfolio paper trader (AGG/CON/HYBRID/SMART/CARVER) |
| `paper_trader_ib_live.py` | Independent IB trader with bracket orders + trailing stops |
| `paper_trader_ib.py` | IB Mirror - copies V3 HYBRID positions to IB |
| `telegram_daemon.py` | Telegram bot (V3 commands) |
| `daemon_watchdog.py` | Auto-restart daemons |

### Configuration
| File | Purpose |
|------|---------|
| `config.yaml` | All constants (positions, commissions, timing) |
| `src/config.py` | Config loader with typed dataclasses |

### Data Files
| File | Purpose |
|------|---------|
| `data/paper_trading_v3.json` | V3 portfolio state |
| `data/paper_trading_ib_live.json` | IB Live trader state |
| `data/paper_trading_ibkr.json` | IB Mirror state |
| `data/ib_live_decisions.jsonl` | IB Live decisions log |
| `data/v3_signals.json` | Real-time scanned signals |
| `data/v3_decisions.jsonl` | V3 decisions log (SIGNAL/SKIP/ENTER/EXIT) |
| `data/heartbeat_v3.json` | V3 daemon heartbeat |
| `data/heartbeat_ib_live.json` | IB Live daemon heartbeat |
| `data/validated_watchlist.json` | Validated symbols |
| `logs/paper_trader_v3.log` | V3 trading logs |
| `logs/paper_trader_ib_live.log` | IB Live trading logs |

### CLI Tools
| Tool | Purpose |
|------|---------|
| `cli/scan.py` | Market scanning (simple, market, gap, movers, scalp) |
| `cli/status.py` | System status (`--full`, `--health`, `--market`, `--fix`) |
| `cli/trade.py` | Manual trading (check, enter, exit, positions) |
| `cli/symbols.py` | Symbol discovery and watchlist management |

### Analysis Tools
| Tool | Purpose |
|------|---------|
| `analysis/performance.py` | Trade performance analysis |
| `analysis/risk.py` | Risk calculations, position sizing, Monte Carlo |
| `analysis/market.py` | Market conditions (VIX, breadth, volatility) |
| `analysis/equity_curve.py` | Equity curve visualization |

### Backtest Tools
| Tool | Purpose |
|------|---------|
| `backtests/backtest_v3_portfolios.py` | V3 triple portfolio backtest (crypto) |
| `backtests/backtest_parametric.py` | Parametric backtests with different configs |

```bash
# Run parametric backtests
python backtests/backtest_parametric.py --test A   # Score threshold (35 vs 40)
python backtests/backtest_parametric.py --test B   # Trailing stop (1.5x vs 2.0x ATR)
python backtests/backtest_parametric.py --test C   # Quantum impact (with vs without)
python backtests/backtest_parametric.py --test D   # Region comparison (US/Crypto/Europe)
python backtests/backtest_parametric.py --all      # Run all tests
```

## Telegram Commands

| Command | Description |
|---------|-------------|
| `/status` | 5 portfolio comparison (AGG vs CON vs HYBRID vs SMART vs CARVER) with positions |
| `/positions` | Open positions for all 5 portfolios |
| `/trades` | Trade history for all 5 portfolios |
| `/signals` | Real-time signals with acceptance flags (A/C/H/S/K or -) |
| `/regime` | Current market regime (SPY + BTC) |
| `/sectors` | Sector momentum ranking (D1) |
| `/analytics` | Trade analytics and performance stats (E1-E3) |
| `/calendar` | Market hours & events for CON (Munich timezone) |
| `/help` | Show available commands |
| `/start` | Initialize bot |

### Signal Flags in `/signals`
- `A` = Suitable for AGGRESSIVE
- `C` = Suitable for CONSERVATIVE
- `H` = Suitable for HYBRID
- `S` = Suitable for SMART
- `K` = Suitable for CARVER
- `-` = Not suitable (quality/score threshold not met)

**Note**: Flags show theoretical suitability. Actual entry depends on: cash, correlation, cooling period.

## Signal Scoring

**Score Range**: -100 to +100
- `+40 to +100` = STRONG_LONG
- `+15 to +39` = LONG
- `-14 to +14` = NEUTRAL
- `-39 to -15` = SHORT
- `-100 to -40` = STRONG_SHORT

**Entry Quality**: EXCELLENT > GOOD > FAIR > POOR

## Key Assumptions & Thresholds

All configurable values are in `config.yaml`. Key assumptions:

### VIX (Market Fear) Thresholds
| VIX Level | Regime | Action |
|-----------|--------|--------|
| < 15 | COMPLACENT | Normal trading, full position sizes |
| 15-20 | MILD | Normal trading |
| 20-25 | ELEVATED | Reduced position sizes |
| 25-30 | HIGH | Conservative only, 50% size |
| > 30 | PANIC | No new positions, exits only |

### Commission Assumptions
Based on typical retail broker rates:
- **Crypto**: Coinbase Pro tier (~0.14% taker fee)
- **Stocks**: IBKR Pro tier ($0.005/share + regulatory fees)
- **Slippage**: 0.02% stocks, 0.03% leveraged ETFs (wider spreads)

### Market Regime Detection
Uses multiple indicators:
- SMA crossovers (20/50/200)
- Price position vs SMAs
- VIX levels
- 20-day price momentum

### Data Source (IBKR + Yahoo)
Two data sources with automatic fallback:

| Source | Delay | Cost | Best For |
|--------|-------|------|----------|
| **IBKR** | Real-time | ~$10/month | Scalping US stocks |
| **Yahoo** | 15 min (stocks), Real-time (crypto) | Free | Swing trading, crypto |

Configuration in `config.yaml`:
```yaml
data_source:
  primary: "auto"   # 'ibkr', 'yahoo', or 'auto'
  ibkr:
    host: "127.0.0.1"
    port: 7497      # 7497=TWS Paper, 7496=TWS Live
    client_id: 1
  fallback:
    enabled: true   # If IBKR fails, use Yahoo
  rate_limit:
    yahoo_max_per_minute: 30
```

### Perry Kaufman Efficiency Ratio
Filters choppy markets where momentum signals are unreliable:

| ER Value | Market Type | Action |
|----------|-------------|--------|
| < 0.15 | Choppy | SKIP entry |
| 0.15 - 0.30 | Moderate trend | Enter with reduced size |
| > 0.30 | Strong trend | Full momentum trading |

Formula: `ER = |Total Price Change| / Sum(|Daily Changes|)`

### Position Sizing
- 20% max per position
- Adjusted by volatility regime
- Further reduced in elevated VIX

## Config.yaml Reference

**SINGLE SOURCE OF TRUTH**: All configurable values MUST be centralized in `config.yaml`. This ensures:
- No magic numbers scattered across Python files
- Easy tuning without code changes
- Consistent defaults across all modules
- Clear documentation of all parameters

**Rule**: If you add a new configurable parameter, add it to `config.yaml` first, then load it in Python using:
```python
from src.config import get_config
_cfg = get_config()
_section_cfg = _cfg._raw.get('section_name', {})
value = _section_cfg.get('param_name', default_value)
```

Here's the complete reference:

### Timing Settings
```yaml
timing:
  file_lock_timeout: 10        # Seconds to wait for file locks
  thread_timeout: 10           # Seconds to wait for thread operations
  correlation_cache_seconds: 300  # Cache TTL for correlation calculations
  opening_volatility_minutes: 30  # Minutes after open to avoid
  closing_volatility_minutes: 30  # Minutes before close to avoid
```

### Risk Management
```yaml
risk:
  min_correlation_data_points: 20  # Minimum bars for correlation calc
  min_correlation_combined: 10     # Minimum combined data points
  correlation_threshold: 0.70      # Max correlation for entry (B1)
  crypto_correlation_threshold: 0.90  # Higher threshold for crypto (B1b)
```

### VIX Position Multipliers
```yaml
vix_thresholds:
  complacent: 15
  mild: 20
  elevated: 25               # Position size reduced to 50%
  high: 30                   # Position size reduced to 25%
  elevated_position_mult: 0.50  # Multiplier when VIX > elevated
  high_position_mult: 0.25     # Multiplier when VIX > high
```

### Indicator Settings
```yaml
indicators:
  volume_avg_bars: 21        # Bars for volume average calculation
  min_trend_bars: 50         # Minimum bars for trend analysis
```

### SMART Portfolio (A1-A5)
```yaml
smart:
  partial_exit_pct: 0.015    # A1: Take 50% profit at 1.5%
  momentum_bars: 2           # A2: Consecutive bars for momentum
  volume_multiplier: 1.3     # A3: Volume must be 1.3x average
  max_hold_hours: 48         # A4: Max hold time before exit
  score_size_excellent: 80   # A5: 100% size if score >= 80
  score_size_good: 60        # A5: 75% size if score >= 60
  score_size_fair: 40        # A5: 50% size if score >= 40
```

### Telegram Display
```yaml
telegram:
  max_signals_display: 10    # Max signals in /signals
  max_signals_nav: 10        # Max signals for navigation
  max_trades_display: 20     # Max trades in /trades
  command_cooldown: 2.0      # Seconds between commands
  daily_summary_hour: 22     # Hour (Munich TZ) for daily summary
  daily_summary_minute: 0
  analytics_lookback_days: 30   # Days for analytics
  analytics_min_trades: 5       # Min trades for analytics
```

### Advanced Modules Configuration

These sections configure optional/advanced modules. All use the single source of truth pattern.

```yaml
# Trade Analytics (src/analytics/trade_analytics.py)
analytics:
  risk_free_rate: 0.05           # Annual risk-free rate for Sharpe/Sortino
  default_initial_capital: 10000  # Default capital for analysis

# REST API Server (src/api/api_server.py)
api:
  host: "0.0.0.0"
  port: 8080
  rate_limit_requests: 100       # Max requests per window
  rate_limit_window_seconds: 60
  max_request_size_mb: 10
  request_timeout_seconds: 30

# Backtesting Engine (src/backtest/engine.py)
backtest:
  initial_capital: 10000.0
  position_size_pct: 0.20
  max_positions: 5
  stop_loss_pct: 0.08
  take_profit_pct: 0.15
  max_bars_held: 50
  commission_pct: 0.0014
  slippage_pct: 0.0002
  pyramiding: 1

# Multi-Strategy Allocator (src/allocator/allocator.py)
allocator:
  total_capital: 100000.0
  rebalance_threshold: 0.05      # 5% drift triggers rebalance
  min_rebalance_interval_hours: 1
  max_strategies: 20
  risk_free_rate: 0.05
  lookback_days: 60
  correlation_lookback: 30

# Alpha Model (src/alpha/alpha_model.py)
alpha_model:
  normalize_scores: true
  default_signal_expiry: 3600    # 1 hour in seconds
  min_signals_required: 1
  decay_enabled: true
  correlation_threshold: 0.8     # Signal redundancy threshold
  update_weights_period: 1000    # Update weights every N signals

# Correlation Analyzer (src/correlation/analyzer.py)
correlation_analyzer:
  default_period: 252            # Trading days lookback

# Market Breadth (src/breadth/analyzer.py)
breadth:
  mcclellan:
    fast_period: 19              # ~10% smoothing
    slow_period: 39              # ~5% smoothing
  signal_generator:
    thrust_threshold: 0.8
    divergence_lookback: 20
    oversold_threshold: -100
    overbought_threshold: 100

# Alert Manager (src/alerts/alert_manager.py)
alerts:
  default_cooldown_seconds: 0
  max_alerts_per_hour: 100
```

### IBKR Mirror Trading

The IB mirror (`paper_trader_ib.py`) mirrors V3 HYBRID portfolio (stocks only) to Interactive Brokers for real execution comparison.

```yaml
ibkr_mirror:
  enabled: false
  client_id: 10
  sync_interval: 10          # Seconds between syncs
  connect_timeout: 15        # Connection timeout
  order_fill_timeout: 30     # Wait for order fill
  error_sleep_seconds: 30    # Sleep after error
  file_lock_timeout: 10      # File lock timeout
```

**How it works:**
1. Reads V3 HYBRID portfolio state every `sync_interval` seconds
2. Detects new entries/exits by comparing current vs previous snapshot
3. Gets current price from IB (with fallback chain)
4. Executes market orders on IBKR via SMART routing
5. Tracks slippage, latency, and commission for V3 vs real execution comparison

**Price Fetching (Fallback Chain):**
```
IB Real-time → IB Delayed → V3 entry_price
```
- **Step 1**: Try IB real-time market data (`reqMarketDataType(1)`)
- **Step 2**: If no subscription (Error 354), try IB delayed data (`reqMarketDataType(3)`)
- **Step 3**: If still no data, fall back to V3 entry_price

This tests actual IB platform communication, delays, and data quality - the key purpose of the mirror trader.

**Key Design Decisions:**
- **IB price priority**: Prefers actual IB market data for accurate position sizing and slippage comparison.
- **Graceful fallback**: V3 entry_price as last resort ensures trading continues even without data subscription.
- **SMART routing for all**: European stocks (LSE, Euronext, XETRA) route via SMART to avoid Error 10311 (direct routing fees).

**State Persistence:**
- `prev_v3_positions` is now persisted to `data/paper_trading_ibkr.json`
- On restart, the mirror restores previous state and runs `_reconcile_on_startup()`
- Reconciliation compares V3 positions vs IB positions and opens any missing

**Symbol Format Conversion:**
| Yahoo Symbol | IBKR Symbol | Exchange | Notes |
|--------------|-------------|----------|-------|
| `BP.L` | `BP.` | SMART | LSE needs trailing period |
| `BA.L` | `BA.` | SMART | BAE Systems |
| `HSBA.L` | `HSBA` | SMART | Most LSE work directly |
| `RWE.DE` | `RWE` | SMART | Germany/XETRA |
| `INGA.AS` | `INGA` | SMART | Amsterdam/Euronext |
| `TEF.MC` | `TEF` | SMART | Madrid |
| `ENEL.MI` | `ENEL` | SMART | Milan |
| `RIO.L` | `RIO` | SMART | Rio Tinto |
| `GFI` | `GFI` | SMART | US stocks unchanged |

**Note:** All European stocks now route via SMART (IB's smart order routing) to avoid Error 10311 direct routing restrictions.

**Commands:**
```bash
python paper_trader_ib.py              # Run mirror daemon
python paper_trader_ib.py --status     # Show IBKR status
python paper_trader_ib.py --comparison # Show V3 vs IBKR comparison
python paper_trader_ib.py --dry-run    # Log actions without executing
```

### IBKR Live Independent Trader

The IB Live trader (`paper_trader_ib_live.py`) is a **fully independent** trader that:
- Generates its own signals using IB historical data (not V3)
- Executes bracket orders (entry + SL + TP) on IB Gateway
- Manages trailing stops by modifying SL orders each cycle
- Implements partial exits (A1) for crypto
- Uses HYBRID strategy (CARVER for stocks, SMART for crypto)

```yaml
ibkr_live:
  enabled: true
  client_id: 11                   # Different from mirror (10)
  scan_interval: 300              # 5 min between scans
  trailing_update_interval: 60    # 1 min for trailing stop updates
  max_positions: 5
  daily_loss_limit_pct: -3.0
  compare_with_v3: true           # Optional V3 comparison tracking
```

**Architecture:**
```
┌─────────────────────────────────────────────────────────────┐
│                  paper_trader_ib_live.py                     │
├─────────────────────────────────────────────────────────────┤
│  1. Signal Generation (IB historical data + UnifiedScorer)  │
│  2. Entry: Bracket Order (MARKET + SL + TP)                  │
│  3. Trailing: Modify SL order each 60s                       │
│  4. Partial Exit A1: Close 50% crypto at +1.5%               │
│  5. State Machine: PENDING → OPEN → PARTIAL → CLOSED         │
└─────────────────────────────────────────────────────────────┘
```

**Key Differences from Mirror:**
| Feature | Mirror (`paper_trader_ib.py`) | Live (`paper_trader_ib_live.py`) |
|---------|-------------------------------|----------------------------------|
| Signal source | Reads V3 positions | Generates own signals from IB data |
| Order type | Market orders only | Bracket orders (entry + SL + TP) |
| Stop management | None (V3 manages) | Active trailing via `modify_order()` |
| Partial exits | None | A1 for crypto (50% at +1.5%) |
| Client ID | 10 | 11 |

**IB Historical Data:**
- Stocks: Uses `whatToShow='TRADES'`
- Crypto: Uses `whatToShow='AGGTRADES'` (required by IB, auto-detected)

**State File:** `data/paper_trading_ib_live.json`

**Commands:**
```bash
python paper_trader_ib_live.py              # Run independent trader
python paper_trader_ib_live.py --status     # Show status
python paper_trader_ib_live.py --dry-run    # Log without executing
```

**Note:** Crypto requires IB market data subscriptions (PAXOS ~$1/month, ZEROHASH ~$1/month).

## Decisions Log

V3 logs all trading decisions to `data/v3_decisions.jsonl`:

```bash
# View all decisions
cat data/v3_decisions.jsonl

# Filter by type
grep '"type":"ENTER"' data/v3_decisions.jsonl
grep '"type":"SKIP"' data/v3_decisions.jsonl

# Count by type
cat data/v3_decisions.jsonl | grep -o '"type":"[^"]*"' | sort | uniq -c
```

**Decision types**:
- `SIGNAL`: Signal detected
- `SKIP`: Entry rejected (with reason)
- `ENTER`: Position opened
- `EXIT`: Position closed

## Quick Diagnostics

### "Is the bot running?"
```bash
python daemon_watchdog.py --status
cat data/heartbeat_v3.json
```

### "Why isn't it entering trades?"
```bash
# Check positions (max 5?), kill switch, regime
cat data/paper_trading_v3.json | python -m json.tool
# Check recent decisions
tail -20 data/v3_decisions.jsonl
```

### "How's the performance?"
```bash
python paper_trader_v3.py --status
```

## Environment Variables

```bash
TELEGRAM_BOT_TOKEN=your-token        # Telegram bot
TELEGRAM_CHAT_ID=your-chat-id        # Telegram chat
```

## Windows Tips

**Starting daemons**:
```powershell
Start-Process python -ArgumentList 'paper_trader_v3.py' -WindowStyle Hidden
Start-Process python -ArgumentList 'telegram_daemon.py' -WindowStyle Hidden
```

**Stopping daemons**:
```bash
python daemon_watchdog.py --stop-all
```

## Backtest Results (2026-01-11)

Parametric backtests validated the following optimizations:

### Test A: Score Threshold (AGG 35 vs 40)
- **Result**: No significant difference (EMPATE)
- **Recommendation**: Keep score 35 for AGG

### Test B: Trailing Stop (1.5x vs 2.0x ATR)
- **Result**: 1.5x ATR wins (+$356 vs +$179)
- **Recommendation**: Keep 1.5x ATR for stocks

### Test C: Quantum Stocks Impact
| Metric | With Quantum | Without Quantum |
|--------|--------------|-----------------|
| CON Win Rate | 49% | **64%** |
| CON P&L | +$825 | **+$1,168** |
- **Recommendation**: Exclude quantum from CONSERVATIVE (implemented)

### Test D: Region Comparison
| Region | Win Rate | Max Drawdown | Profit Factor |
|--------|----------|--------------|---------------|
| US | 49-62% | 10.3-10.5% | 1.5-3.1 |
| Crypto | 53-54% | 11.5-16.2% | 1.04-1.05 |
| **Europe** | **68-72%** | **1.5-1.6%** | **8.6-549** |
- **Recommendation**: Prioritize Europe with +1 position slot (implemented)

## Data Sources (IBKR + Yahoo)

The bot uses a **HybridFetcher** (`src/market_data/hybrid_fetcher.py`) that automatically selects the best data source:

### Priority Order
1. **IBKR** (Interactive Brokers) - Real-time data, requires TWS/Gateway running
2. **Yahoo Finance** - Free fallback, 15-min delay for stocks (crypto is real-time)

### IBKR Configuration

```yaml
# config.yaml
data_source:
  primary: "auto"           # auto, ibkr, or yahoo
  ibkr:
    host: "127.0.0.1"
    port: 4002              # 4002=Gateway Paper, 4001=Gateway Live, 7497=TWS Paper, 7496=TWS Live
    client_id: 1            # 1-32, must be unique per connection
    timeout: 30
```

### Symbol Mapping (Yahoo → IBKR)

The HybridFetcher automatically converts Yahoo symbols to IBKR format:

| Yahoo Symbol | IBKR Symbol | Exchange | Notes |
|--------------|-------------|----------|-------|
| `AAPL` | `AAPL` | SMART | US stocks work directly |
| `BP.L` | `BP.` | LSE | Some LSE symbols need trailing period |
| `BA.L` | `BA.` | LSE | BAE Systems needs period |
| `HSBA.L` | `HSBA` | LSE | Most LSE symbols work without period |
| `TEF.MC` | `TEF` | SMART | Madrid routed via SMART |
| `ENEL.MI` | `ENEL` | SMART | Milan routed via SMART |
| `9984.T` | `9984` | TSEJ | Tokyo (needs TSEJ subscription) |
| `D05.SI` | `D05` | SGX | Singapore |
| `1810.HK` | `1810` | SEHK | Hong Kong |
| `BTC-USD` | `BTC` | PAXOS | Original cryptos |
| `DOGE-USD` | `DOGE` | ZEROHASH | New cryptos (Mar 2025) |
| `SOL-USD` | `SOL` | ZEROHASH | Available on both PAXOS and ZEROHASH |

### LSE Symbols Requiring Period Suffix

These London Stock Exchange symbols need a trailing `.` in IBKR:
- `BP`, `BA`, `RR`, `NG`, `VOD`, `BT`

### Crypto Exchanges in IBKR

| Exchange | Cryptos | Subscription |
|----------|---------|--------------|
| **PAXOS** | BTC, ETH, LTC, BCH | ~$1/month |
| **ZEROHASH** | DOGE, SOL, ADA, XRP, AVAX, LINK, SUI | ~$1/month |

**Note**: SOL and LINK are available on both exchanges.

### Market Data Subscriptions Required

| Market | Subscription | Cost |
|--------|--------------|------|
| US Stocks | US Securities Snapshot Bundle | ~$10/month |
| UK (LSE) | LSE Level 1 | ~£4/month |
| Europe (SMART) | Usually included | - |
| Japan (TSEJ) | Tokyo Stock Exchange | ~$5/month |
| Singapore (SGX) | SGX Level 1 | ~$2/month |
| Hong Kong (SEHK) | SEHK Level 1 | ~$5/month |
| Crypto PAXOS | Paxos Crypto | ~$1/month |
| Crypto ZEROHASH | Zero Hash Crypto | ~$1/month |

### Fallback Behavior

If IBKR fails for any symbol (no subscription, wrong mapping, connection lost):
1. Logs warning: `"IBKR failed for {symbol}, falling back to Yahoo"`
2. Fetches from Yahoo Finance automatically
3. Trading continues without interruption

### Testing IBKR Connection

```bash
# Test if IBKR is available
python -c "
from src.market_data.hybrid_fetcher import HybridFetcher
f = HybridFetcher()
print(f'IBKR available: {f.is_ibkr_available()}')
print(f'Sources: {f.sources_available}')
"
```

## Recent Updates

- **2026-01-15**: **V3 Code Review - 18 fixes applied** - Comprehensive code review by 3 Opus 4.5 agents found 120 issues. Key fixes: (1) Race condition in position entry - atomic operation with full rollback, (2) Class-level correlation cache - moved to instance with thread lock, (3) Shares/price validation - added `shares <= 0` and NaN/inf checks, (4) VIX caching - cycle-level cache prevents multiple fetches, (5) DataFrame caching - stored in signal dict (`_df`) to avoid re-fetches, (6) Rate limiting - correlation now uses HybridFetcher, (7) Type hints - added to 8+ key functions. Full report: `docs/v3_code_review_complete.md`.
- **2026-01-15**: **Tiered Trailing Stop** - New feature that tightens trailing stops as profit grows. At +1.5% profit uses 1.0x ATR (vs base 1.5x), at +3%+ profit uses 0.75x ATR. Protects gains without exiting prematurely. Config: `exit.trailing_stop.tiered`. Applies to ALL portfolios.
- **2026-01-15**: **IB Live position reconciliation** - Added `_reconcile_ib_positions()` that syncs state file with actual IB positions on startup. Prevents duplicate entries after restart. Reconciliation: (1) removes state positions not in IB, (2) adds IB positions not in state with conservative defaults. Called after `_load_state()` in `run()`.
- **2026-01-15**: **IB Live virtual equity fix** - IB Live now uses `IBKR_INITIAL_EQUITY = 10000` (from config) for position sizing instead of actual IB account value (~$1M). Position sizes now match V3 HYBRID (~$2,000 per position at 20% max). Fixed duplicate position bug caused by not persisting state correctly.
- **2026-01-15**: **IB Live state serialization fix** - Fixed `datetime` and `float('inf')` JSON serialization errors in `_save_state()`. Custom encoder converts datetime to ISO string and infinity to 999999999.0. State file now saves correctly to `data/paper_trading_ib_live.json`.
- **2026-01-15**: **IB Live price rounding** - Added `round(price, 2)` for stop_loss, target, and trailing stop prices. Fixes IB Error 110 "price does not conform to minimum price variation" for prices like $320.2814285.
- **2026-01-15**: **IB Live signal attribute fix** - Changed `signal.quality` to `signal.entry_quality` (lines 726, 732, 772). TradingSignal uses `entry_quality` not `quality`.
- **2026-01-15**: **V3 Telegram notifications fix** - Added `load_dotenv()` to `paper_trader_v3.py` (lines 42-46). Previously ENTRY/EXIT notifications weren't sent because `.env` credentials weren't loaded. Now V3 sends notifications like `[V3-HYBRID] ENTER RWE.DE LONG @ $50.44`.
- **2026-01-15**: **IB crypto AGGTRADES fix** - Added auto-detection in `ibkr/connector.py:get_historical_data()`. IB crypto requires `whatToShow='AGGTRADES'` instead of `'TRADES'` (Error 10299). Now auto-detects based on `security_type='CRYPTO'`.
- **2026-01-15**: **IBKR Live Independent Trader** - New `paper_trader_ib_live.py` (~1600 lines). Fully independent trader using IB data + UnifiedScorer for signals. Features: bracket orders (entry+SL+TP), trailing stops via `modify_order()`, partial exits A1 for crypto, HYBRID strategy. Config: `ibkr_live:` section with `client_id: 11`. State: `data/paper_trading_ib_live.json`. Added to `daemon_watchdog.py`.
- **2026-01-15**: **FLAGS reflect ALL filters** - `/signals` FLAGS (ACHSK) now show which portfolios would accept the signal after ALL filters pass: R:R≥1.2, ER≥0.15, Regime OK, and for SMART: momentum+volume. Previously only checked quality/score.
- **2026-01-15**: **ER column in /signals** - New Efficiency Ratio column shows Perry Kaufman ER value. `!0.1` prefix indicates below 0.15 threshold (choppy market). Header shows `ER>=0.15` requirement.
- **2026-01-15**: **Timezone in volatility messages** - Calendar messages now include timezone: `Opening volatility (09:30-10:00 EST)` instead of ambiguous times. Supports EST, CET, GMT, JST, etc.
- **2026-01-15**: **EMERGENTES market category** - New market grouping in `/signals` for Argentina (.BA), South Africa (.JO), Chile (.SN), Australia (.AX). Prevents confusing "US closed" message when emerging markets are closed.
- **2026-01-15**: **Canada (.CA) market mapping** - Explicitly mapped to US market (same ET timezone and hours). Previously fell to US by default.
- **2026-01-15**: **Circuit breaker refactored** - Disabled redundant daily/weekly/drawdown checks (B4 already handles per-portfolio). Only VIX halt (>35) and Portfolio Heat (>6%) remain active. New config toggles: `check_daily_loss`, `check_weekly_loss`, `check_max_drawdown`, `check_vix`, `check_heat`.
- **2026-01-15**: **Single source of truth for config** - All hardcoded values in advanced modules now load from `config.yaml`. Updated files: `trade_analytics.py`, `backtest/engine.py`, `api_server.py`, `allocator.py`, `alpha_model.py`, `correlation/analyzer.py`, `breadth/analyzer.py`, `alert_manager.py`, `config.py`. New sections in config.yaml: `analytics`, `api`, `backtest`, `allocator`, `alpha_model`, `correlation_analyzer`, `breadth`, `alerts`. Pattern: `_cfg._raw.get('section', {}).get('param', default)`.
- **2026-01-15**: **Regional regime detection** - EU stocks now use ^STOXX50E (Euro Stoxx 50) as global regime instead of SPY. Asia stocks use ^N225 (Nikkei 225). US stocks still use SPY. Crypto uses BTC-USD. New helpers: `get_region()`, `is_european()`, `is_asian()`, `get_global_proxy_for_region()` in `sector_mapping.py`.
- **2026-01-15**: **IB Mirror entry latency tracking** - Added `entry_latency_ms` field to `PositionMapping`. Now properly tracks order submit-to-fill time and stores it in `TradeComparison`.
- **2026-01-15**: **IB Mirror order retry** - New `_execute_order_with_retry()` with exponential backoff (2s, 4s, 8s). Both entry and exit orders retry up to 3 times. Config: `order_max_retries`, `order_backoff_base`.
- **2026-01-15**: **Portfolio Heat in /status** - Shows heat percentage (total risk if all stops hit) for each portfolio.
- **2026-01-15**: **CPI/NFP visibility in /signals** - Shows calendar event warnings when FOMC/CPI/NFP days affect trading.
- **2026-01-15**: **IB Mirror price fetching** - Implemented IB price fallback chain: IB Real-time → IB Delayed → V3 entry_price. Uses `reqMarketDataType(1)` for real-time, then `reqMarketDataType(3)` for delayed data. Falls back to V3 entry_price only if IB data unavailable. Purpose: test actual IB platform communication, delays, and data quality. SMART routing for all European exchanges (LSE, Euronext, XETRA) avoids Error 10311 direct routing restrictions.
- **2026-01-15**: **Circuit Breakers (unified risk protection)** - New `CircuitBreakerManager` in `src/risk/circuit_breaker.py` with 5 breakers: daily loss (-2%), weekly loss (-5%), max drawdown (-10%), VIX halt (>35), portfolio heat (>6%). Integrated into `_check_base_entry_criteria()`. Config in `config.yaml` under `circuit_breakers:`. Telegram notifications on trip.
- **2026-01-15**: **Portfolio Heat calculation** - Answers "what's my max loss if ALL stops hit?" Formula: `Sum(|entry - stop| * shares) / equity * 100`. Max 6% default.
- **2026-01-15**: **Alpaca Markets connector** - New `alpaca/` package with `connector.py`, `orders.py`, `positions.py`. $0 commissions alternative to IBKR. Integrated into HybridFetcher as 3rd data source. Config: `data_source.alpaca`. Requires `pip install alpaca-py` and env vars `ALPACA_API_KEY`, `ALPACA_SECRET_KEY`.
- **2026-01-14**: **IB Mirror state persistence fix** - Fixed critical bug where `prev_v3_positions` was lost on restart, causing positions opened during downtime to never be mirrored. Now persists to `paper_trading_ibkr.json`. Added `_reconcile_on_startup()` that compares V3 HYBRID vs IB positions and opens any missing positions. Added symbol format conversion (Yahoo ↔ IBKR) for European stocks (BP.L → BP., TEF.MC → TEF).
- **2026-01-14**: **Full config.yaml refactor** - Moved all hardcoded values from `telegram_daemon.py`, `paper_trader_ib.py`, and `paper_trader_v3.py` to `config.yaml`. New sections: timing (file_lock, thread timeout, cache TTL), risk (correlation data points), indicators (volume_avg_bars, min_trend_bars), VIX multipliers, SMART score sizing thresholds, telegram display settings, IBKR mirror settings. Added comprehensive "Config.yaml Reference" section to CLAUDE.md.
- **2026-01-14**: **`/signals` enhanced** - Added MOM (momentum OK/!!/--) and VOL (volume multiplier x1.3) columns. Header shows VOL≥1.3x requirement from config.
- **2026-01-14**: **`/calendar` redesigned** - New compact table format showing all markets with State (OPEN/WAIT/CLSD), Next event countdown, Start/Stop trading times in Munich TZ. Fits Telegram width (~37 chars).
- **2026-01-14**: **daemon_watchdog async fix** - `restart_daemons()` and `get_daemon_status()` now use `asyncio.create_subprocess_exec()` instead of blocking `subprocess.run()`.
- **2026-01-14**: **R:R threshold from config** - telegram_daemon.py now loads `min_risk_reward` from config.yaml instead of hardcoding. Both paper_trader_v3 and Telegram display use same value.
- **2026-01-14**: **B5 R:R threshold relaxed to 1.2** - Changed from 1.5 to 1.2 to allow more trades. Previous threshold was blocking ~35% of signals including EXCELLENT quality setups.
- **2026-01-13**: **IBKR Full Integration** - Complete HybridFetcher with IBKR primary + Yahoo fallback. Symbol mapping for LSE (BP., BA.), crypto exchanges (PAXOS vs ZEROHASH), Asian markets (TSEJ, SGX, SEHK, NSE). Port 4002 for IB Gateway Paper. See "Data Sources" section above.
- **2026-01-13**: **ZEROHASH Crypto Support** - DOGE, SOL, ADA, XRP, AVAX, LINK, SUI now routed to ZEROHASH exchange (added by IBKR March-April 2025). BTC, ETH, LTC, BCH remain on PAXOS.
- **2026-01-13**: **Dynamic Breakeven** - Per-symbol breakeven calculation based on actual round-trip costs instead of fixed 0.75%. Crypto ~0.34%, stocks vary by position size.
- **2026-01-13**: **Sector Proxy Config** - Full sector→proxy mapping in config.yaml (IONQ→SOXX, MSTR→BTC-USD, etc.) with Python fallback in sector_mapping.py.
- **2026-01-13**: **Unit Tests** - Added 28 tests covering Kelly fraction, Efficiency Ratio, dynamic breakeven, trailing stops, correlation filter, sector proxy, commissions.
- **2026-01-13**: **Efficiency Ratio filter (Perry Kaufman)** - Rejects entries in choppy markets (ER < 0.15). ER measures price efficiency vs noise. Config: `entry.min_efficiency_ratio`.
- **2026-01-13**: **Rate limiting for Yahoo Finance** - Exponential backoff with configurable max calls per minute (default 30). Prevents API bans during heavy scanning.
- **2026-01-13**: **Per-portfolio symbol validation** - Weekly validator now validates each symbol for ALL 5 portfolios (AGGRESSIVE, CONSERVATIVE, HYBRID, SMART, CARVER) with portfolio-specific criteria. New flags: `--summary` (show per-portfolio results), `--portfolio SMART` (filter by portfolio). Results stored in `validated_watchlist.json` under `per_portfolio` section.
- **2026-01-13**: **`/calendar` improved** - FILTROS ACTIVOS compact format (`en 24m (16:00) open voltlty`), PROXIMO TRADING countdown first, CPI/NFP times in Munich timezone
- **2026-01-13**: **Cooling notification** - Telegram notifies when B2 cooling period activates (3 consecutive losses = 2h pause)
- **2026-01-13**: **B5 Risk:Reward filter** - Added R:R filter for entries (now 1.2 min). Fixes issue where low-volatility stocks had tiny targets but large stops
- **2026-01-12**: **Notification format improved** - ENTRY shows direction (LONG/SHORT), EXIT shows direction, no emojis, cleaner format
- **2026-01-12**: **Daily summary includes all 5 portfolios** - Tabular format with AGG/CON/HYBRID/SMART/CARVER
- **2026-01-12**: **Shares formatting fixed** - Now handles decimals for crypto (0.02 BTC instead of "0 shares")
- **2026-01-12**: **SMART momentum_bars reduced** - From 3 to 2 bars (was blocking too many EU stocks)
- **2026-01-12**: **P&L calculation fixed** - Realized/Unrealized now show GROSS (price diff only), Fees shows all broker costs, Total = R + U - Fees
- **2026-01-12**: **Volatility windows configurable** - Opening/closing volatility (30min) now in config.yaml
- **2026-01-12**: **`/close` command fixed** - Regex handler for symbols with dots (ENEL.MI), close request processing added to paper_trader_v3
- **2026-01-12**: **`/positions` shows shares** - Compact format: x119.2M, x25.9K, x215, x0.94
- **2026-01-12**: **Kill switch now works** - `/pause` and `/resume` properly check STOP_TRADING file
- **2026-01-12**: **EXIT notifications fixed** - Smart P&L formatting for small amounts, proper $ sign
- **2026-01-12**: **CARVER portfolio** - 5th portfolio using Rob Carver's volatility targeting, ATR-based sizing, Half-Kelly criterion, regime transition multipliers
- **2026-01-12**: **Crypto priority evaluation** - BTC/ETH evaluated first, memecoins last; 0.90 correlation threshold for crypto-crypto
- **2026-01-12**: **Comprehensive bug fixes** - 18 CRITICAL, 29 HIGH, 11 MEDIUM, 8 LOW issues fixed across 12 files
- **2026-01-12**: **Sharpe/Sortino formulas fixed** - Proper annualization (√252), correct semi-deviation for Sortino
- **2026-01-12**: **Telegram /close fixed** - Command was completely broken (wrong data structure)
- **2026-01-12**: **Indicator caching** - UnifiedScorer now caches calculations for ~30% performance boost
- **2026-01-12**: **Rate limiting** - Telegram bot now has 2s cooldown between commands
- **2026-01-12**: **Configurable constants** - Magic numbers moved to config.yaml (trading_days, sleep times)
- **2026-01-12**: **Code quality** - Removed unused imports, sorted imports, IOError→OSError, f-string fixes
- **2026-01-11**: **SMART portfolio** - New advanced strategy with A1-A5 features (partial exits, momentum, volume, time exit, dynamic sizing)
- **2026-01-11**: **Risk Management B1-B3** - Correlation filter (0.70 threshold), cooling period (3 losses = 2h pause), dynamic stops
- **2026-01-11**: **Analytics E1-E3** - Win rate tracking, drawdown alerts (2%/5%/10%), portfolio comparison
- **2026-01-11**: **Telegram UX overhaul** - Redesigned /status with 4-column table, removed buttons, added /sectors and /analytics
- **2026-01-11**: **Bug fixes** - Cash check prevents silent failures, FET-USD sector mapping, /regime duplicate fix
- **2026-01-11**: **Signal flags** - Changed from "YA NC" to "A - Z S" format (letter=suitable, dash=not)
- **2026-01-11**: Removed /compare command (redundant with /status)
- **2026-01-11**: Fixed crypto regime - now uses BTC as global instead of SPY (independent markets)
- **2026-01-11**: Parametric backtest engine (`backtests/backtest_parametric.py`)
- **2026-01-11**: Quantum stocks excluded from CONSERVATIVE (backtest: 49% vs 64% WR)
- **2026-01-11**: European symbols get +1 position slot (backtest: 70% WR, 1.5% DD)
- **2026-01-10**: Major codebase cleanup: deleted 15+ obsolete files, archived 9 unused modules
- **2026-01-10**: Fixed bugs: live_fetcher cache TTL, drawdown recovery calculation
- **2026-01-10**: Documented VIX thresholds and commission assumptions in config.yaml
- **2026-01-10**: Standardized signal scoring display (-100 to +100 range)
- **2026-01-09**: `/calendar` command - market hours in Munich timezone, FOMC/CPI/NFP events
- **2026-01-09**: V3 backtest engine (`backtests/backtest_v3_portfolios.py`)
- **2026-01-09**: Documentation: Added full CLI options, Telegram aliases, CLI/Analysis tools
- **2026-01-09**: Code quality refactor (exception handling, type hints, DI, price cache)
- **2026-01-09**: Added config.yaml + src/config.py for centralized configuration
- **2026-01-09**: Fixed commission structure (crypto 0.14%, stocks ~0.10%), breakeven 0.75%
- **2026-01-09**: Sector regime for CONSERVATIVE (`src/regime/sector_mapping.py`)
- **2026-01-09**: `/regime` command shows global + sector regimes
- **2026-01-09**: Removed V1/V2 completely (files, telegram, data)
- **2026-01-09**: Telegram commands simplified (/status instead of /statusv3)
- **2026-01-09**: V3 - Triple portfolio (AGG/CON/HYBRID)
- **2026-01-09**: Added decisions log (`v3_decisions.jsonl`)
- **2026-01-09**: Fixed signal.price attribute bug
- **2026-01-09**: Fixed TradingCalendar API (is_safe_to_trade)
- **2026-01-09**: Fixed P&L calculation for SHORT positions in Telegram
