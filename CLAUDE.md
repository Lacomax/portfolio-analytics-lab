# Trading Bot - Claude Code Guidelines

## Project Overview

Python trading bot for paper trading with 5 portfolio strategies.
**Paper Trading V3**: 4 portfolios (CON/HYBRID/SMART/CARVER).
**Paper Trading V4**: 5 portfolios (adds MAX with CPCV-optimized params).
**2026-01-22**: AGGRESSIVE and REDDIT eliminated based on performance analysis.

**Documentation**:
- `TODO.md` - **Backlog and next sprint priorities**
- `ROADMAP.md` - Project roadmap and strategic goals
- `docs/CHANGELOG.md` - Complete update history
- `docs/portfolios.md` - Detailed portfolio strategies
- `docs/configuration.md` - Complete config.yaml reference
- `docs/data_sources.md` - IBKR + Yahoo setup guide
- `docs/CLAUDE_BEST_PRACTICES_2026-01-20.md` - Claude collaboration tips
- `docs/REDDIT_RESEARCH_2026-01-24.md` - **Community research & trading quotes**
- `docs/CPCV_OPTIMIZATION_RESULTS_2026-01-27.md` - **CPCV full 864-combo optimization results**

---

## Quick Commands

```bash
# DASHBOARD (Real-time Web UI)
streamlit run dashboard_app.py                 # Start dashboard (http://localhost:8501)
start_dashboard.bat                            # Windows: Start dashboard
# Auto-refreshes every 60 seconds

# V3 PAPER TRADING (4 portfolios: CON/HYBRID/SMART/CARVER)
python paper_trader_v3.py                      # Run V3 (auto mode, 5min scan)
python paper_trader_v3.py --status             # Portfolio status
python paper_trader_v3.py --reset              # Reset all portfolios
python paper_trader_v3.py --capital 20000      # Custom capital
python paper_trader_v3.py --interval 60        # Custom scan interval

# V4 PAPER TRADING (5 portfolios: adds MAX with CPCV-optimized params)
python paper_trader_v4.py                      # Run V4 (uses src/core modules)
python paper_trader_v4.py --status             # Portfolio status
python paper_trader_v4.py --reset              # Reset all portfolios
# Note: V4 uses shared src/core modules for backtest/production parity

# IB LIVE INDEPENDENT TRADER
python paper_trader_ib_live.py                 # Run IB trader
python paper_trader_ib_live.py --status        # Show status
python paper_trader_ib_live.py --dry-run       # Log without executing

# TELEGRAM BOT
python telegram_daemon.py                      # Start Telegram bot

# DAEMON MANAGEMENT
python daemon_watchdog.py                      # Auto-restart daemons
python daemon_watchdog.py --status             # Check status
python daemon_watchdog.py --stop-all           # Stop all
python daemon_watchdog.py --restart-all        # Restart all (after code changes)
python daemon_watchdog.py --kill-zombies       # Kill zombies (after battery loss)
python daemon_watchdog.py --health-check       # System health

# VALIDATION
python scripts/weekly_symbol_validator.py      # Validate symbols
python scripts/weekly_symbol_validator.py --notify  # With Telegram report

# ANALYSIS
python cli/scan.py simple                      # Quick signal scan
python cli/status.py --full                    # Full system status
python cli/status.py --health --fix            # Health check + auto-fix
python cli/stats.py                            # Full trade statistics
python cli/stats.py --summary                  # Portfolio comparison
python cli/stats.py --portfolio CON            # Single portfolio stats
python cli/stats.py --region                   # Region breakdown
python cli/stats.py --daily                    # Daily breakdown

# BACKTEST
python backtests/backtest_production_v2.py     # Full 4-portfolio backtest
python backtests/backtest_6portfolios.py       # Quick 3-month crypto (legacy)
python backtests/backtest_parametric.py --all  # Run all parametric tests
```

---

## Five Portfolio Architecture

| Portfolio | Quality | Score | Key Feature |
|-----------|---------|-------|-------------|
| **CONSERVATIVE** | EXCELLENT/GOOD | > 40 | All defensive filters, no quantum |
| **HYBRID** | EXCELLENT/GOOD | >= 40 | CARVER (stocks) + SMART (crypto) |
| **SMART** | EXCELLENT/GOOD | > 40 | CON filters + A1-A5 enhancements |
| **CARVER** | EXCELLENT/GOOD | > 40 | ATR sizing + Half-Kelly + Regime |
| **MAX** | EXCELLENT/GOOD | > 40 | CPCV-optimized, 22 symbols, crypto-focused |

**Note**: AGGRESSIVE and REDDIT portfolios were eliminated on 2026-01-22. MAX portfolio added on 2026-01-27 with CPCV optimization.

**Shared features**: $10K capital, same fees, ATR trailing stops, correlation filter (0.70 stocks, 0.90 crypto), smart cooldown (3 losses > $3 = 30min pause), R:R >= 1.1

**Details**: See `docs/portfolios.md` for complete strategy descriptions.

---

## Trading Rules (Critical)

### Position Limits (Updated 2026-01-22)
- **Max total**: 10 positions per portfolio
- **Max stocks**: 9 positions total
- **Max US stocks**: 2 positions (limited due to 23.5% WR)
- **Max international**: 7 positions (prioritized: 55.8% WR, +$3,934)
- **Max crypto**: 2 positions (all days - weekend edge disproved)
- **Per position**: Max 20% of equity

### Market Priority (Scanner Order)
Based on performance analysis:
1. **International** (European/Asian) - Best performer
2. **Leveraged ETFs** - Profitable
3. **Crypto** - By tier (BTC/ETH first)
4. **US stocks** - Evaluated last (worst performer)

### Exit Rules
- **Stop Loss**: 2x ATR
- **Breakeven**: +0.75% profit → stop moves to entry
- **Trailing Stop**: 2.0x ATR (stocks), 1.5x ATR (crypto - tighter), 3.0x ATR (leveraged ETFs)
- **Tiered Trailing**: Tightens at +1.5% (1.0x ATR) and +3% (0.75x ATR)
- **Target**: 3x ATR from entry
- **Time Exit (Crypto)**: Auto-exit after 24 hours (analysis showed longer holds = larger losses)
- **Signal-Aware** (HYBRID/SMART/CARVER): Re-evaluates signal before exit, can reset trailing stop (max 2 resets)

### Circuit Breakers
- Daily loss -2% → Halt entries
- Weekly loss -5% → Halt entries
- Max drawdown -10% → Halt indefinitely
- VIX > 35 → No new entries
- Portfolio heat > 6% → No new entries

**Details**: See `docs/configuration.md` for all thresholds and config values.

---

## Real-Time Dashboard (NEW!)

**Web UI**: http://localhost:8501 (auto-refreshes every 60s)

### Features (Phase 1 MVP)

| Feature | Description |
|---------|-------------|
| **Portfolio Comparison** | Side-by-side metrics for all 5 portfolios |
| **Open Positions** | Real-time P&L, stop loss, breakeven status |
| **Equity Curves** | Interactive time-series charts (Plotly) |
| **Auto-Refresh** | Updates every 60 seconds automatically |

### Quick Start

```bash
# Install dependencies
pip install -r requirements-dashboard.txt

# Start dashboard
streamlit run dashboard_app.py       # Opens at http://localhost:8501

# Or use batch script (Windows)
start_dashboard.bat
```

### Dashboard Tabs (Phase 1)

- **Overview**: Portfolio comparison + equity curves + positions

**Coming in Phase 2-4**:
- Trade history with filters
- Signal monitoring (CHSK flags)
- Risk metrics (Sortino, VaR)
- Win rate heatmaps
- Region/symbol breakdown
- Alert banners (kill switch, circuit breakers)

**Full docs**: See `DASHBOARD_README.md`

---

## Key Files

### Main Executables
| File | Purpose |
|------|---------|
| `paper_trader_v3.py` | V3: 4-portfolio paper trader |
| `paper_trader_v4.py` | V4: 5-portfolio trader (adds MAX, uses src/core for backtest parity) |
| `paper_trader_ib_live.py` | Independent IB trader (bracket orders) |
| `telegram_daemon.py` | Telegram bot |
| `daemon_watchdog.py` | Daemon manager |
| `dashboard_app.py` | **NEW**: Real-time web dashboard (Streamlit) |

### Configuration
| File | Purpose |
|------|---------|
| `config.yaml` | **Single source of truth** - all constants |
| `src/config.py` | Config loader + dataclass definitions |

**⚠️ IMPORTANT**: When adding fields to `config.yaml`, also update the corresponding dataclass in `src/config.py`. The dataclasses (`PositionConfig`, `RiskConfig`, etc.) must have matching fields or the bot will crash with `AttributeError`.

### Data Files
| File | Purpose |
|------|---------|
| `data/paper_trading_v3.json` | V3 portfolio state |
| `data/paper_trading_v4.json` | V4 portfolio state (5 portfolios including MAX) |
| `data/paper_trading_ib_live.json` | IB Live state |
| `data/v3_signals.json` | Real-time scanned signals |
| `data/v3_decisions.jsonl` | V3 decisions log |
| `data/validated_watchlist.json` | Validated symbols (58 total) |
| `logs/paper_trader_v3.log` | V3 trading logs |
| `logs/paper_trader_v4.log` | V4 trading logs |

### CLI Tools
| Tool | Purpose |
|------|---------|
| `cli/scan.py` | Market scanning |
| `cli/status.py` | System status |
| `cli/trade.py` | Manual trading |
| `cli/symbols.py` | Symbol management |
| `cli/stats.py` | Trade statistics by portfolio/region/day |

### Dashboard (NEW)
| File | Purpose |
|------|---------|
| `dashboard_app.py` | Main Streamlit app |
| `src/dashboard/data_loader.py` | Data loading + caching utilities |
| `requirements-dashboard.txt` | Dashboard dependencies |
| `DASHBOARD_README.md` | Full dashboard documentation |

### Analysis & Backtest
| Tool | Purpose |
|------|---------|
| `analysis/performance.py` | Trade analysis |
| `backtests/backtest_production_v2.py` | Production backtest (4 portfolios) |
| `backtests/backtest_parametric.py` | Parametric testing |
| `scripts/profile_performance.py` | Performance profiling |
| `scripts/analyze_trade_patterns.py` | Pattern analysis |

---

## Telegram Commands

| Command | Description |
|---------|-------------|
| `/status` | 5 portfolio comparison |
| `/positions` | Open positions with P&L at stop |
| `/trades` | Trade history |
| `/signals` | Real-time signals (flags: CHSK) |
| `/regime` | Market regime + VIX + Sector momentum |
| `/metrics` | Unified metrics table (stats + alpha decay) |
| `/analyze SYM` | Full symbol analysis |
| `/calendar` | Market hours & events |
| `/close SYM` | Close position |
| `/pause` `/resume` | Kill switch |
| `/help` | Show commands |

**Signal Flags** (in `/signals` output):
- **UPPERCASE** (C/H/S/K) = Portfolio would enter this signal (passes all filters)
- **lowercase** (c/h/s/k) = Portfolio currently holds a position (shows portfolio ownership)
- **Hyphen** (-) = Portfolio does not pass entry criteria
- Legend: C=CON, H=HYB, S=SMART, K=CARVER

---

## Signal Scoring

**Score Range**: -100 to +100
- `+40 to +100` = STRONG_LONG
- `+15 to +39` = LONG
- `-14 to +14` = NEUTRAL
- `-39 to -15` = SHORT
- `-100 to -40` = STRONG_SHORT

**Entry Quality**: EXCELLENT (>=60) > GOOD (>=40) > FAIR (>=20) > POOR (<20)

---

## P&L Calculation (Important)

| Field | Formula | Description |
|-------|---------|-------------|
| **Realized** | Σ (exit - entry) × shares | GROSS from closed trades (price only) |
| **Unrealized** | Σ (current - entry) × shares | GROSS from open positions (price only) |
| **Fees** | All entry + exit + estimated | ALL broker fees |
| **Total** | Realized + Unrealized - Fees | NET P&L (includes estimated exit fees) |
| **Equity** | $10,000 + Total | Current equity |

**Note**: Total is already NET estimated P&L (includes estimated exit fees for open positions).

---

## Quick Diagnostics

### Is the bot running?
```bash
python daemon_watchdog.py --status
cat data/heartbeat_v3.json
```

### Why no entries?
```bash
# Check positions, kill switch, regime
cat data/paper_trading_v3.json | python -m json.tool

# Check recent decisions
tail -20 data/v3_decisions.jsonl
grep '"type":"SKIP"' data/v3_decisions.jsonl | tail -5
```

### Performance check
```bash
python paper_trader_v3.py --status
# Or use Telegram: /status
```

### View decisions log
```bash
# All decisions
cat data/v3_decisions.jsonl

# Filter by type
grep '"type":"ENTER"' data/v3_decisions.jsonl
grep '"type":"SKIP"' data/v3_decisions.jsonl
grep '"type":"EXIT"' data/v3_decisions.jsonl

# Count by type
cat data/v3_decisions.jsonl | grep -o '"type":"[^"]*"' | sort | uniq -c
```

### Telegram not responding?
```bash
# Check if process exists
python daemon_watchdog.py --status

# Check logs for errors
tail -50 logs/telegram_daemon.log

# Common errors:
# - "NoneType can't be used in 'await'" → Scheduled job not async
# - "KILL SWITCH ACTIVE" → Delete STOP_TRADING file or /resume
```

### Signals stale (old scan time)?
```bash
# Check V3 logs for errors
tail -50 logs/paper_trader_v3.log

# Common causes:
# - "KILL SWITCH ACTIVE" → /resume or delete STOP_TRADING
# - "AttributeError" → Check src/config.py dataclass matches config.yaml
# - "CRITICAL: consecutive cycle errors" → Bot halted, needs restart
```

### IB Live stop orders missing?
```bash
# Check logs for "Order X not found" warnings
tail -100 logs/paper_trader_ib_live.log | grep "not found"

# Stop orders can become orphaned (exist in state but not in IB)
# Causes: Order expiry, corporate actions, manual cancellation in TWS

# To manually place replacement stops, use ib_async (NOT ib_insync):
python -c "
from ib_async import IB, Stock, Order
ib = IB()
ib.connect('127.0.0.1', 4002, clientId=99)  # Use clientId != 12 (daemon's ID)

# Example: Trailing stop for LONG position
contract = Stock('GOOGL', 'SMART', 'USD')
contract.primaryExchange = 'NASDAQ'
ib.qualifyContracts(contract)
order = Order(action='SELL', totalQuantity=6, orderType='TRAIL', auxPrice=1.50, tif='GTC')
trade = ib.placeOrder(contract, order)
print(f'Order {trade.order.orderId}: {trade.orderStatus.status}')
ib.disconnect()
"

# Order types:
# - orderType='STP' + auxPrice=340.0 → Fixed stop at $340
# - orderType='TRAIL' + auxPrice=1.50 → Trailing stop, $1.50 from price
# - action='SELL' for LONG positions, 'BUY' for SHORT positions
```

---

## Configuration Quick Reference

**See `docs/configuration.md` for complete reference.**

### Key Config Sections

```yaml
# Position limits
positions:
  max_total: 5
  max_position_pct: 0.20

# Risk management
risk:
  correlation_threshold: 0.70        # Stocks
  crypto_correlation_threshold: 0.90 # Crypto
  min_rr_ratio: 1.2

# Circuit breakers
circuit_breakers:
  daily_loss_pct: -0.02
  vix_halt_threshold: 35
  portfolio_heat_pct: 0.06

# VIX thresholds
vix_thresholds:
  complacent: 15
  elevated: 25
  panic: 35

# Data sources
data_source:
  primary: "auto"    # 'ibkr', 'yahoo', or 'auto'
  fallback:
    enabled: true
```

### Portfolio-Specific

```yaml
# SMART (A1-A5)
smart:
  partial_exit_pct: 0.015    # A1: 50% at +1.5%
  momentum_bars: 2           # A2: Confirmation
  volume_multiplier: 1.3     # A3: Volume filter
  max_hold_hours: 48         # A4: Time exit

# CARVER (Volatility Targeting)
carver:
  atr_risk_pct: 0.01        # Risk 1% per trade
  kelly_enabled: true
  kelly_min_trades: 20

# Note: REDDIT config removed (portfolio eliminated 2026-01-22)
```

---

## Data Sources

**See `docs/data_sources.md` for complete IBKR setup.**

### Priority Order
1. **IBKR** - Real-time (requires subscriptions)
2. **Yahoo Finance** - Free fallback (15-min delay stocks, real-time crypto)

### Current Setup (Paper Trading)
```yaml
# config.yaml
data_source:
  primary: "yahoo"    # Free, sufficient for swing trading
  fallback:
    enabled: false
```

### Future (Live Trading)
- **Option 1**: IBKR subscriptions (~$12/month US+crypto)
- **Option 2**: QuantConnect (~$40/month includes data + execution)

---

## Validated Symbols (58 Total)

**US Stocks (5m)**: IONQ, RGTI, QBTS, ARQQ, QUBT, SOXS, LABD, TZA, HOOD, RKLB, PLTR, etc.

**Crypto (4H)**: BTC-USD, ETH-USD, SOL-USD, ATOM-USD, NEAR-USD, DOT-USD, AVAX-USD, LINK-USD, etc.

**European (4H)**: BA.L, RIO.L, BARC.L, TEF.MC, SAN.MC, BNP.PA, ENEL.MI, SAP.DE, etc.

**Asian (1H)**: 9432.T, 9984.T, D05.SI, U11.SI, 1810.HK, TCS.NS, etc.

**Full list**: See `data/validated_watchlist.json`

---

## Environment Variables

```bash
TELEGRAM_BOT_TOKEN=your-token
TELEGRAM_CHAT_ID=your-chat-id
```

---

## Windows Daemon Management

```powershell
# Start (hidden)
Start-Process python -ArgumentList 'paper_trader_v3.py' -WindowStyle Hidden
Start-Process python -ArgumentList 'telegram_daemon.py' -WindowStyle Hidden

# Stop
python daemon_watchdog.py --stop-all

# Restart after code changes
python daemon_watchdog.py --restart-all
```

---

## Recent Major Updates

**2026-02-04**: Telegram UI polish (v3.28.23) - QTY fix, 3-letter exit codes, emerging markets time, centralized regime helper, /daily command
**2026-01-30**: Architecture refactor - removed 108 sys.path.insert hacks, V3 now uses src/core types, added requirements.lock, archived 3 unused modules
**2026-01-27**: CPCV optimizer accelerated (65h→10min), full 864-combo sweep completed, findings documented
**2026-01-24**: 3rd exhaustive audit v3.14.3 (10 agents), config dataclass fixes (PositionConfig/TimingConfig/ConstantsConfig)
**2026-01-24**: Daemon stability fixes (telegram async job, config dataclass sync, V3 AttributeError)
**2026-01-22**: Portfolio reduction (6→4), smart cooldown, dynamic crypto limits, timezone fixes
**2026-01-20**: 10-agent exhaustive audit, 162 tests created, 61+ issues fixed, config migration
**2026-01-19**: Reddit research, alpha decay detection, IBKR retry logic, REDDIT portfolio
**2026-01-18**: Opening Range Breakout, Market Structure, SMA10+MACD strategy
**2026-01-16**: Signal-aware trailing stops, 7 utility scripts, health checks
**2026-01-15**: Code reviews, tiered trailing, circuit breakers, regional regime

**Full history**: See `docs/CHANGELOG.md`

---

## Best Practices

**See `docs/CLAUDE_BEST_PRACTICES_2026-01-20.md` for collaboration tips.**

### Development Workflow
1. **Read before editing** - Always use Read tool before Edit/Write
2. **Config-driven** - All constants in `config.yaml`, never hardcode
3. **Test coverage** - 3,882 tests, maintain 100% pass rate
4. **Parallel agents** - Use multiple agents for independent tasks
5. **Commit frequently** - Document changes, use co-authored commits

### Monitoring
1. **Daily**: Check `/status`, review logs for errors
2. **Weekly**: Run `/metrics` (includes alpha decay), symbol validation
3. **Monthly**: Full backtest, parameter optimization
4. **Quarterly**: Code audit, strategy refresh

### Safety
- **Never skip tests** - Run pytest before deploy
- **Restart after changes** - `daemon_watchdog.py --restart-all`
- **Monitor heartbeat** - Check `data/heartbeat_v3.json` regularly
- **Use kill switch** - `/pause` if unexpected behavior

### Documentation
When fixing bugs or adding features:
1. **CHANGELOG.md** - Add entry with semantic version (patch for bugfixes, minor for features)
2. **Diagnostics** - If bug can recur, add troubleshooting steps to Quick Diagnostics section
3. **Warnings** - Document lessons learned as warnings (e.g., "sync dataclass with config.yaml")
4. **Config sync** - When adding to `config.yaml`, update corresponding dataclass in `src/config.py`

---

## Architectural Principles (2026-01-30)

### 1. Single Source of Truth for Types

**All Position/Trade/PortfolioSnapshot types MUST come from `src/core/types.py`.**

```python
# CORRECT - Import from src/core
from src.core import Position, Trade, PortfolioSnapshot

# WRONG - Never define Position/Trade locally
@dataclass
class Position:  # NO! This creates divergence
    ...
```

This ensures:
- Backtest and production use identical types
- Changes to Position fields propagate everywhere
- No "works in backtest but fails in production" bugs

### 2. Production/Logic Separation

| Layer | Location | I/O Allowed? | Examples |
|-------|----------|--------------|----------|
| **Pure Logic** | `src/core/` | NO | entry_filters, exit_engine, position_sizer |
| **Daemons** | Root | YES | paper_trader_v3.py, telegram_daemon.py |
| **Backtests** | `backtests/` | File only | backtest_production_v2.py |

**`src/core/` is PURE**: No network, no filesystem, no logging side-effects.
All state is passed in via parameters; all config via TradingConfig.

### 3. Module Import Rules

```python
# CORRECT - Use package imports after pip install -e .
from src.core import Position
from src.signals.unified_scorer import UnifiedSignalScorer
from backtests.backtest_parametric import TestConfig

# WRONG - Never use sys.path.insert
import sys
sys.path.insert(0, ...)  # NEVER DO THIS
```

Run `pip install -e .` once after cloning, then imports work everywhere.

### 4. Modules Used in Production

**Core modules** (used by paper_trader_v3.py, telegram_daemon.py, dashboard_app.py):
- `src/calendar` - Trading calendar, market hours
- `src/config` - Configuration loader
- `src/core` - Types, entry filters, exit engine, sizing
- `src/dashboard` - Streamlit data loaders
- `src/market_data` - HybridFetcher (Yahoo/IBKR)
- `src/regime` - Market regime detection
- `src/risk` - Circuit breaker
- `src/signals` - UnifiedSignalScorer
- `src/utils` - File I/O, notifications, price fetcher

**Extended modules** (used by backtests/tests):
- `src/indicators`, `src/volatility`, `src/correlation`, etc.

**Archived modules** (in `archive/src_unused_*/`):
- monitoring, pnl, sizing (no longer imported anywhere)

---

## Naming Conventions

| Element | Style | Example |
|---------|-------|---------|
| Files | snake_case | `paper_trader_v3.py` |
| Classes | PascalCase | `PortfolioSnapshot` |
| Functions | snake_case | `calculate_atr()` |
| Constants | UPPER_SNAKE | `MAX_POSITIONS` |
| Private | _underscore | `_load_config()` |
| Type aliases | PascalCase | `SignalDict = Dict[str, Any]` |

---

## Design Patterns

### Required Patterns

1. **Dataclasses for DTOs**: Position, Trade, Config, etc.
2. **Factory methods**: `TradingConfig.from_yaml()`, `Position.from_dict()`
3. **Dependency injection**: Pass config/dependencies, don't use globals

### Prohibited Patterns

1. **God Classes**: Max ~500 LOC per file (except paper_trader_v3.py legacy)
2. **sys.path.insert**: Use `pip install -e .` instead
3. **Generic catches**: Use specific exceptions, not `except Exception:`
4. **Duplicate types**: Only one Position class (in src/core/types.py)

---

## Golden Rules (DO NOT VIOLATE)

1. **Read before Edit**: ALWAYS read a file before modifying it
2. **Test before Deploy**: ALWAYS `pytest tests/ -v` before commit
3. **Config sync**: Change in config.yaml → update dataclass in src/config.py
4. **One Position class**: Only in src/core/types.py, nowhere else
5. **Pure core**: src/core/ must have NO I/O (network, filesystem, logging)
6. **Restart after changes**: `daemon_watchdog.py --restart-all`
7. **Lock dependencies**: Use `requirements.lock` for reproducible installs
