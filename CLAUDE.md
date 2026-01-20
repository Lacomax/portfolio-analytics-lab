# Trading Bot - Claude Code Guidelines

## Project Overview

Python trading bot for paper trading with 6 portfolio strategies.
**Paper Trading V3**: 6 portfolio comparison (AGGRESSIVE vs CONSERVATIVE vs HYBRID vs SMART vs CARVER vs REDDIT).

## Quick Commands

```bash
# V3 PAPER TRADING (6 portfolios: AGG/CON/HYBRID/SMART/CARVER/REDDIT)
python paper_trader_v3.py                      # Run V3 (auto mode, 5min scan interval)
python paper_trader_v3.py --status             # Portfolio status
python paper_trader_v3.py --capital 20000      # Custom initial capital (default: $10,000)
python paper_trader_v3.py --interval 60        # Custom scan interval in seconds (default: 300)
python paper_trader_v3.py --reset              # Reset all 6 portfolios to initial state

# IB LIVE INDEPENDENT TRADER (bracket orders + trailing stops)
python paper_trader_ib_live.py                 # Run independent IB trader (requires IB Gateway)
python paper_trader_ib_live.py --status        # Show IB Live status
python paper_trader_ib_live.py --dry-run       # Log actions without executing orders

# TELEGRAM BOT
python telegram_daemon.py                      # Start Telegram bot
# Commands: /status, /positions, /trades, /signals, /regime, /analytics, /calendar, /help

# DAEMON MANAGEMENT
python daemon_watchdog.py                      # Auto-restart crashed daemons (monitoring loop)
python daemon_watchdog.py --status             # Check daemon status
python daemon_watchdog.py --start <name>       # Start daemon (paper_trader_v3, paper_trader_ib_live, telegram_daemon)
python daemon_watchdog.py --stop <name>        # Stop specific daemon
python daemon_watchdog.py --stop-all           # Stop all daemons (aggressive, kills zombies)
python daemon_watchdog.py --restart <name>     # Restart specific daemon
python daemon_watchdog.py --restart-all        # Restart all daemons (preferred after code changes)
python daemon_watchdog.py --kill-zombies       # Kill ALL zombie trading processes (use after battery loss)
python daemon_watchdog.py --health-check      # System health check (disk, memory, heartbeat, logs)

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

## V3 Six Portfolio Architecture

V3 runs **six portfolios** simultaneously with different entry criteria:

| Portfolio | Quality | Score | Filters |
|-----------|---------|-------|---------|
| **AGGRESSIVE** | EXCELLENT only | > 35 | Basic + Correlation (B1) |
| **CONSERVATIVE** | EXCELLENT/GOOD | > 40 | + Regime + Calendar + Sector limits + No Quantum |
| **HYBRID** | EXCELLENT/GOOD | >= 40 | Uses CARVER for stocks, SMART for crypto |
| **SMART** | EXCELLENT/GOOD | > 40 | All CON filters + A1-A5 enhancements |
| **CARVER** | EXCELLENT/GOOD | > 40 | ATR volatility targeting + Half-Kelly sizing + Regime transitions |
| **REDDIT** | EXCELLENT/GOOD | > 30 | r/Daytrading techniques: ORB + SMA10+MACD + Market Structure |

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

### REDDIT Portfolio Features (r/Daytrading Experimental)

Based on research of 50+ posts from r/Daytrading with 4,400+ combined upvotes.
Uses **completely separate evaluation** from UnifiedScorer - pure price action.

| Technique | Source | Weight |
|-----------|--------|--------|
| **Opening Range Breakout (ORB)** | "This setup helped me quit my 9-5" (1,940 pts) | Primary (first 2h) |
| **SMA10 + MACD crossover** | "$300K Strategy" (4,417 pts) - MOST VOTED | Primary (rest of day) |
| **Market Structure (HH/HL/LH/LL)** | 134+ mentions - MOST MENTIONED | Confirmation filter |

**Entry Rules:**
1. **ORB Entry** (first 2 hours after open):
   - Breakout of Opening Range (first 15 min high/low)
   - Volume > 1.3x average
   - Market Structure confirms direction

2. **SMA10+MACD Entry** (rest of day):
   - Price crosses SMA(10) + MACD histogram confirms direction
   - Market Structure confirms trend (HH/HL for long, LH/LL for short)

**Configuration:**
```yaml
reddit:
  enabled: true
  opening_range:
    minutes: 15              # First 15 min define the range
    max_hours_active: 2.0    # ORB only active first 2 hours
  sma_macd:
    sma_period: 10           # Must be 10 per the strategy
  market_structure:
    swing_lookback: 5        # Bars for swing detection
    min_swings_for_trend: 2  # Minimum structures for confirmation
  min_score: 30              # Lower threshold (pre-validated)
  min_rr_ratio: 1.5          # Risk:Reward minimum
```

**Why separate from UnifiedScorer:**
- r/Daytrading consensus: "Price action > indicators"
- Tests whether simple price-action beats complex multi-indicator scoring
- Serves as experimental control group for A/B testing

**Production Backtest Results (2026-01-19):**

Full 6-portfolio comparison with production features (SMART A1-A5, CARVER Kelly, regime filters, signal-aware trailing):

| Portfolio | Trades | Win Rate | P&L | Crypto P&L | Stock P&L |
|-----------|--------|----------|-----|------------|-----------|
| **REDDIT** | 655 | 47.2% | **+$2,076** | +$2,089 | -$13 |
| **SMART** | 447 | **67.6%** | +$1,874 | +$1,494 | +$380 |
| **HYBRID** | 484 | 58.5% | +$1,348 | +$1,494 | -$146 |
| CARVER | 469 | 43.5% | -$211 | -$117 | -$94 |
| CONSERVATIVE | 602 | 44.4% | -$213 | -$41 | -$171 |
| AGGRESSIVE | 595 | 44.0% | -$752 | -$529 | -$223 |

**Key Findings:**
1. **REDDIT wins on total P&L** - Simple price-action outperformed complex multi-indicator approaches
2. **SMART wins on win rate** - 67.6% (highest) but fewer trades due to strict filters
3. **HYBRID delegation verified** - Crypto results match SMART exactly (280 trades, $1,494 each)
4. **Crypto > Stocks** - All portfolios except REDDIT performed better on crypto

**Conclusion:** REDDIT's r/Daytrading techniques (ORB + SMA10/MACD + Market Structure) outperformed complex scoring.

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

### Signal-Aware Trailing Stops (HYBRID, SMART, CARVER)

Instead of immediately exiting when a trailing stop is hit, these portfolios **re-evaluate the signal**:

```
Trailing stop hit → Is signal still favorable?
                    ├─ YES → Reset trailing stop, continue holding
                    └─ NO → Exit as normal
```

**Why?** Prevents premature exits during temporary pullbacks in strong trends.

| Parameter | Value | Description |
|-----------|-------|-------------|
| `max_resets_per_position` | 2 | Max times trailing can reset (prevents infinite loops) |
| `cooldown_minutes` | 30 | Minimum time between resets |
| `min_score_for_reset` | 20 | Minimum signal score to allow reset |

**Reset criteria:**
- Signal direction matches position (bullish for long, bearish for short)
- Signal score ≥ 20 (moderately strong)
- Signal quality ≥ FAIR
- Resets < 2 for this position
- Last reset was > 30 minutes ago

**NOT applied to:** AGGRESSIVE, CONSERVATIVE (they use pure price-based exits)

Config in `config.yaml`:
```yaml
signal_aware_trailing:
  enabled: true
  portfolios: [hybrid, smart, carver]
  max_resets_per_position: 2
  cooldown_minutes: 30
  min_score_for_reset: 20
```

**Monitoring:**
```bash
# View trailing resets
grep '"type":"TRAILING_RESET"' data/v3_decisions.jsonl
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
| `paper_trader_v3.py` | V3: 6-portfolio paper trader (AGG/CON/HYBRID/SMART/CARVER/REDDIT) |
| `paper_trader_ib_live.py` | Independent IB trader with bracket orders + trailing stops |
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
| `backtests/backtest_6portfolios.py` | Simplified 6-portfolio comparison |
| `backtests/backtest_production_v2.py` | Full production backtest (all 6 portfolios with production features) |
| `backtests/backtest_reddit.py` | REDDIT vs UNIFIED direct comparison |

```bash
# Run parametric backtests
python backtests/backtest_parametric.py --test A   # Score threshold (35 vs 40)
python backtests/backtest_parametric.py --test B   # Trailing stop (1.5x vs 2.0x ATR)
python backtests/backtest_parametric.py --test C   # Quantum impact (with vs without)
python backtests/backtest_parametric.py --test D   # Region comparison (US/Crypto/Europe)
python backtests/backtest_parametric.py --test E   # Signal-aware trailing (with vs without)
python backtests/backtest_parametric.py --all      # Run all tests

# Run 6-portfolio backtests
python backtests/backtest_6portfolios.py           # Quick 6-portfolio comparison (3 months crypto)
python backtests/backtest_6portfolios.py --quick   # 1-month quick test
python backtests/backtest_6portfolios.py --stocks  # US stocks (1h interval)
python backtests/backtest_production_v2.py         # Full production backtest (crypto + stocks)
```

### Utility Scripts
| Script | Purpose |
|--------|---------|
| `scripts/profile_performance.py` | Profile execution time of UnifiedScorer, HybridFetcher, I/O |
| `scripts/analyze_trade_patterns.py` | Analyze win rate by hour, day, portfolio, asset type |
| `scripts/optimize_parameters.py` | Test and recommend optimal trading parameters |
| `scripts/backup_state.py` | Backup state files with automatic rotation (7 days) |
| `scripts/generate_dashboard.py` | Generate HTML dashboard with equity curves |
| `scripts/compare_paper_live.py` | Compare V3 paper trades with IB Live (slippage analysis) |
| `scripts/multi_timeframe_analysis.py` | Analyze signals across 5m/15m/1h/4h timeframes |

```bash
# Utility script examples
python scripts/profile_performance.py             # Profile system performance
python scripts/analyze_trade_patterns.py          # Generate trade pattern analysis
python scripts/backup_state.py --dry-run          # Preview backup without writing
python scripts/backup_state.py --list             # List existing backups
python scripts/generate_dashboard.py              # Generate HTML dashboard
python scripts/compare_paper_live.py --summary    # Quick paper vs live comparison
python scripts/multi_timeframe_analysis.py --crypto  # Multi-TF analysis for crypto
```

## Telegram Commands

| Command | Description |
|---------|-------------|
| `/status` | 6 portfolio comparison with V3 paused/IB status indicators |
| `/positions` | Open positions with P&L at stop `[+12]` or `[-15]` |
| `/trades` | Trade history with qty and exit time (HH:MM) |
| `/signals` | Real-time signals with count per market, filters to flagged if >6 |
| `/regime` | Market regime (SPY + BTC) + VIX level + SECTOR MOMENTUM ranking |
| `/analytics` | Per-portfolio stats: Long/Short P&L, top symbols, best/worst trades |
| `/alpha` | Alpha decay monitor: 30d vs 6m Sharpe/WR/PF comparison |
| `/analyze SYM` | Full symbol analysis with market, name, portfolio positions |
| `/calendar` | Market hours & events for CON (Munich timezone) |
| `/close SYM` | Close position (or `/close ALL AGG` to close entire portfolio) |
| `/pause` `/resume` | Kill switch - pause/resume trading |
| `/help` | Show commands (`/help full` for detailed explanations) |

### Signal Flags in `/signals`
- `A` = Suitable for AGGRESSIVE
- `C` = Suitable for CONSERVATIVE
- `H` = Suitable for HYBRID
- `S` = Suitable for SMART
- `K` = Suitable for CARVER
- `R` = Suitable for REDDIT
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

See `docs/CHANGELOG.md` for full history.

**2026-01-20:**
- **10-Agent Audit** - Exhaustive code review (400K tokens, 11 audit reports, 5,000 lines)
- **8 Critical Bugs Fixed** - Undefined methods, crashes, infinite loops all resolved
- **162 Tests Created** - test_alpha_decay (60), test_multi_timeframe (49), test_reddit_strategy (53)
- **Config Migration** - 18 hardcoded values → config.yaml (indicators, scoring sections)
- **Symbol Validation** - 87/88 symbols validated (COMI.CA removed, all others OK)
- **Test Coverage** - 100% of new modules now have comprehensive tests (3,560 total tests)
- **Second 10-Agent Audit** - Found 61+ issues (8 HIGH, 18 MEDIUM, 35+ LOW)
- **All 61+ Issues Fixed** - Race conditions, error handling, duplication, edge cases
- **New Utilities** - symbol_utils.py (classification), file_io.py (safe locking)

**2026-01-19:**
- **Reddit Research** - 3-round investigation of 15 trading subreddits (130+ searches, 4,842 lines)
- **Alpha Decay Detection** - Monitor strategy degradation (30d vs 6m Sharpe/WR/PF comparison)
- **IBKR Exponential Backoff** - Retry with 1s, 2s, 4s, 8s delays (90% socket errors resolve)
- **Non-Linear Slippage** - Quadratic model: slippage = base + (size_ratio)^2 * impact
- **Multi-Timeframe Confirmation** - Validate 5m signals against 15m trend (±30% multiplier)
- **Entry Notification Fix** - save_state() BEFORE notification (instant /status visibility)
- **REDDIT Portfolio Fixes** - Column names lowercase, correlation args, KeyError crash, MTF fallback

**2026-01-18:**
- **REDDIT Portfolio (6th)** - New experimental portfolio based on r/Daytrading techniques (4,400+ upvotes)
- **Opening Range Breakout (ORB)** - New indicator: first 15 min high/low, breakout detection, stop at opposite side
- **Market Structure (HH/HL/LH/LL)** - New indicator: swing point detection, trend classification, structure multipliers
- **SMA10+MACD Strategy** - The "$300K strategy": price crosses SMA(10) with MACD histogram confirmation
- **RedditStrategy Module** - Combines ORB (first 2h) and SMA+MACD (rest of day) with Market Structure confirmation
- **Unit Tests** - `test_opening_range.py` (11 tests) + `test_market_structure.py` (15 tests)

**2026-01-16:**
- **Signal-Aware Trailing Stops** - HYBRID/SMART/CARVER re-evaluate signal before exit; reset stop if signal still valid
- **Backtest Test E** - Parametric backtest for signal-aware trailing comparison
- **21 New Unit Tests** - `tests/test_signal_aware_trailing.py` for trailing reset logic
- **Health Check Command** - `daemon_watchdog.py --health-check` for disk, memory, heartbeat, logs
- **Telegram Trailing Alerts** - Notifications when trailing stops are reset
- **7 New Utility Scripts** - Dashboard, profiling, pattern analysis, backup, paper vs live, multi-TF
- **Zombie Process Cleanup** - New `--kill-zombies` command for watchdog
- **Reset Fix** - `--reset` now uses `--stop-all` to prevent race conditions
- **Improved `--restart-all`** - 3-pass kill with verification before starting new daemons
- **Battery Loss Recovery** - Watchdog aggressively kills zombie processes after unexpected shutdown

**2026-01-15:**
- **IB Live Code Review** - 19 fixes applied (5 CRITICAL, 7 HIGH). Report: `docs/ib_live_code_review_complete.md`
- **V3 Code Review** - 18 fixes applied (120 issues found). Report: `docs/v3_code_review_complete.md`
- **paper_trader_ib.py REMOVED** - Mirror trader deprecated, only `paper_trader_ib_live.py` remains
- **Tiered Trailing Stop** - Tightens stops as profit grows (+1.5%→1.0x ATR, +3%→0.75x ATR)
- **Circuit Breakers** - VIX halt (>35), Portfolio Heat (>6%). Config: `circuit_breakers:`
- **Regional Regime** - EU uses ^STOXX50E, Asia uses ^N225, US uses SPY

**2026-01-14:**
- **Config refactor** - All hardcoded values moved to `config.yaml`
- **`/calendar` redesigned** - Compact table with State/Next/Start/Stop columns
- **R:R threshold** - Relaxed from 1.5 to 1.2

**2026-01-13:**
- **IBKR Full Integration** - HybridFetcher with IBKR primary + Yahoo fallback
- **Efficiency Ratio** - Perry Kaufman ER filter (min 0.15)
- **Unit Tests** - 28 tests for core functions

**2026-01-12:**
- **CARVER portfolio** - Volatility targeting, Half-Kelly, regime transitions
- **Bug fixes** - 66 issues fixed across 12 files
