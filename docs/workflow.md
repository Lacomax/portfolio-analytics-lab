# System Workflow & Architecture

## System Overview

The trading bot runs as 3 independent daemons coordinated through file-based IPC, plus an optional HTML dashboard. IB execution is handled via the unified executor in `paper_trader_v4.py` (set `executor: both` per portfolio in config.yaml). `ib_live_v4.py` was archived in v3.108.0.

```
+---------------------+                                  +---------------------+
|  paper_trader_v4.py |                                  |  telegram_daemon.py |
|  (5-min scan cycle) |                                  |  (Telegram bot)     |
|                     |                                  |                     |
| CON/HYB/SMT/CVR/MAX|                                  | /status /signals    |
| Paper + IB executor |                                  | /close /pause       |
+----------+----------+                                  +----------+----------+
           |                           |                            |
           |    File-based IPC (JSON)  |                            |
           +--------+------------------+----------------------------+
                    |
    +---------------+-------------------------------------------+
    |               data/                                       |
    |                                                           |
    |  paper_trading_v4.json  -- 5-portfolio state (authoritative;|
    |                            v3.133.0 shadow at state/portfolio/v4.json) |
    |  ib_live_v4.json        -- IB Live state (legacy reads)    |
    |  v4_decisions.jsonl     -- decision audit log (append)    |
    |  telegram_sent.log      -- Telegram debug log             |
    |  circuit_breaker_ib_carver.json -- IB CB state (legacy)    |
    |                                                           |
    |  data/state/  (v3.133.0 StateStore — Task #6/#9 migration) |
    |    portfolio/v4.json    -- portfolio shadow (C1 dual-write)|
    |    signals/v4.json      -- scanned signals                 |
    |    heartbeat/paper_v4.json, telegram.json, dashboard.json |
    |    breakers/circuit_breaker_state.json                    |
    |    pause/portfolios.json, drawdown_overrides.json         |
    |    cache/sector.json                                      |
    |    ipc_queue/close_paper.json, close_ib.json, pending.json |
    |                                                           |
    +-----------------------------------------------------------+
                    |
    +---------------+----------------+
    |  daemon_watchdog.py            |
    |  Auto-restart manager          |
    |  Monitors all 3 daemons        |
    +--------------------------------+

    +--------------------------------+
    |  scripts/serve_dashboard.py    |
    |  HTML dashboard (port 8050)    |
    |  Reads state JSON, serves HTML |
    +--------------------------------+
```

---

## Daemon Responsibilities

| Daemon | Script | Purpose | Cycle |
|--------|--------|---------|-------|
| **Paper Trader** | `paper_trader_v4.py` | 5-portfolio paper trading + unified IB executor | Every 5 min |
| **IB Live** | ~~`ib_live_v4.py`~~ | ARCHIVED (v3.108.0) — IB execution now via unified executor in paper_trader_v4.py | — |
| **Telegram** | `telegram_daemon.py` | Monitoring + commands | Event-driven |
| **Watchdog** | `daemon_watchdog.py` | Auto-restart crashed daemons | Every 30 sec |
| **Dashboard** | `scripts/serve_dashboard.py` | HTML dashboard (F5 refresh) | On request |

---

## Data Flow (Paper Trading)

```
Yahoo Finance API
    |
    v
HybridFetcher (src/market_data/hybrid_fetcher.py)
    |  - Fetches OHLCV data for all 416 active symbols (424 validated)
    |  - Automatic retry with exponential backoff
    |  - Thread-pool batch fetching (parallel downloads)
    |
    v
OHLCVCache (src/market_data/ohlcv_cache.py)
    |  - TTL-based disk cache (data/ohlcv_cache/)
    |  - Avoids redundant API calls within cache window
    |
    v
Scanner (src/paper_trading/scanner.py)
    |  - Calculates ATR, efficiency ratio per symbol
    |  - Converts international prices to USD
    |  - Pre-fetches correlation data
    |
    v
UnifiedSignalScorer (src/signals/unified_scorer.py)
    |  - Scores each symbol (-100 to +100)
    |  - Combines: trend, momentum, volume, volatility, mean-reversion
    |  - Per-asset-class weight profiles (stock/crypto/futures/forex)
    |
    v
EntryPipeline (src/paper_trading/entry_pipeline.py)
    |  - Per-portfolio filter chain (quality, score, regime, correlation)
    |  - Position sizing (equity %, ATR-based, Kelly, margin-based)
    |  - Intra-cycle correlation check
    |
    v
ExitPipeline (src/paper_trading/exit_pipeline.py)
    |  - Stop loss (1.5-2.5x ATR, volatility-adaptive)
    |  - Breakeven move (+1.0% profit)
    |  - Tiered trailing stops (tighten at +1.5%, +3%)
    |  - Partial exits (configurable per portfolio)
    |  - Time exits (crypto 24h, SMART stocks 48h)
    |  - Target exits (3x ATR)
    |  - Signal-aware re-evaluation (HYBRID/SMART/CARVER)
    |
    v
StateManager (src/paper_trading/state_manager.py)
    |  - Atomic JSON writes with FileLock
    |  - Periodic backups
    |  - Heartbeat updates
    |
    v
data/paper_trading_v4.json  (5 portfolio states)
data/v4_signals.json        (signal flags for Telegram)
data/v4_decisions.jsonl     (audit trail)
```

---

## IB Live Data Cascade

> **Note (v3.103.0+)**: IB execution is now handled via the unified executor in `paper_trader_v4.py`. The data cascade below describes the IB data fetching layer used by the executor.

IB Live uses a 3-tier data fetcher that wraps HybridFetcher with IB-native data sources:

```
IBDataFetcher (src/ib_live/ib_data_fetcher.py)
    |
    +-- Tier 1: IB Realtime (reqHistoricalData, live market data)
    |   - Lowest latency, most accurate
    |   - Requires active IB market data subscription
    |
    +-- Tier 2: IB Delayed (reqHistoricalData, delayed mode)
    |   - Falls back if realtime fails
    |   - 15-minute delay, free with IB account
    |
    +-- Tier 3: Yahoo Finance (HybridFetcher fallback)
        - Falls back if both IB tiers fail
        - Same fetcher as paper trading
        - Currently the default (config: prefer_ib: false)
```

**Configuration** (`config.yaml`):

```yaml
data_source:
  primary: "yahoo"          # "yahoo", "ibkr", or "auto"
  ibkr:
    host: "127.0.0.1"
    port: 4002              # 7497=TWS Paper, 7496=TWS Live, 4002=Gateway Paper
    client_id: 1

ib_executor:
  enabled: true
  use_native_trailing: false  # Use IB TRAIL orders for stops
```

**IB Order Features** (helpers still live in `src/ibkr/` — may be re-wired via `ib_executor:` config in future):

| Feature | Helper | Description |
|---------|--------|-------------|
| Native IB trailing stops | `ib_executor.use_native_trailing` | Entry creates `TRAIL` bracket; exit engine tightens via `modify_trailing_amount()` instead of software polling |
| Adaptive algo entries | `OrderManager.create_order(ADAPTIVE)` | `algoStrategy='Adaptive'` on LMT for better fills; available in `src/ibkr/orders.py` |
| Real commissions | `OrderManager.get_real_commission()` | Reads `trade.fills[].commissionReport` with 2s timeout |
| IB PnL streaming | `IBConnector.subscribe_pnl()` | `reqPnL` streams account-level P&L |
| Conditional orders | `OrderManager.place_conditional_order()` | `PriceCondition`-gated orders in `src/ibkr/orders.py` |

**IB Stop Protection** (stocks/ETFs/futures):

```
L1: Modify existing TRAIL/bracket stop order on IB
    |
    +-- fails -->  L2: OrderMonitor detects unhealthy stop
                       |
                       +-- fails -->  L3: IB error callback triggers emergency close
```

Spot crypto uses **software-managed stops** (no IB bracket support, Error 10292).
The exit engine polls every ~60 seconds and manages stops in-process.

---

## Scan Cycle (Paper Trader)

`paper_trader_v4.py` runs a 5-minute scan cycle. Each cycle:

```
1. UPDATE REGIME (every 5 min)
   - Market regime (bull/bear/neutral)
   - Crypto sector regime
   - VIX level

2. IB PERIODIC RECONCILIATION (every 30 min, v3.126.0)
   - Compare ib.positions() vs paper portfolios
   - New orphans auto-queued to data/state/ipc_queue/close_ib.json as DEFERRED_ORPHAN (v3.133.0: StateStore)
   - Telegram alert for each new orphan detected

3. PROCESS CLOSE REQUESTS
   - Read data/state/ipc_queue/close_paper.json (from Telegram /close command; v3.133.0+)
   - Read data/state/ipc_queue/close_ib.json (Telegram + deferred retries + orphan auto-close; v3.133.0+)
   - Execute closes, auto-retry failures (max 5, 24h TTL), clear processed requests

4. EXIT PIPELINE
   - Update all open positions (fetch current prices)
   - Check stop losses, trailing stops, breakeven moves
   - Execute time exits, target exits, partial exits
   - Signal-aware re-evaluation (delay exit if signal still strong)
   - Check sector movements (sector rotation exits)

4. SAVE STATE (mid-cycle flush)
   - Write paper_trading_v4.json so Telegram /status is fresh
   - (Scan below takes 1-3 min, would delay final save)

5. SCAN FOR SIGNALS
   - Batch-fetch OHLCV for all 416 active symbols via HybridFetcher
   - Score each symbol with UnifiedSignalScorer (v3.133.0: IndicatorPipeline extracted)
   - Build signal flags per portfolio (for Telegram /signals)
   - Write data/state/signals/v4.json (v3.133.0 StateStore path)

6. SORT SIGNALS
   - Priority: highest absolute score first
   - Secondary: sector rank

7. ENTRY PIPELINE (per signal, per portfolio)
   - Quality filter (EXCELLENT/GOOD required)
   - Score threshold (varies by portfolio: 40-45)
   - Regime filter (CONSERVATIVE skips bear markets)
   - Correlation filter (0.70 stocks, 0.90 crypto)
   - Intra-cycle correlation (no BTC+ETH same cycle)
   - Commission viability filter (v3.78.0)
   - Auto-blacklist check (block losing symbols, v3.78.0)
   - Daily entry limit per portfolio (v3.78.0)
   - Circuit breaker check (daily/weekly/drawdown limits)
   - Position sizing (equity %, ATR, Kelly, margin)
   - Execute entry, record decision

8. SAVE STATE (final)
   - Write data/trading.db (authoritative v3.135.0+) + paper_trading_v4.json (legacy dual-write shadow)
   - Write data/state/heartbeat/paper_v4.json (v3.133.0 StateStore path)
   - Append decisions to v4_decisions.jsonl

9. SLEEP (5 min - cycle_duration)
```

**Market scanning order** (priority):

1. International stocks (European/Asian) -- best performer (v3.141.0: European entries now blocked by 0.70% commission gate; scan order unchanged)
2. Leveraged ETFs -- profitable
3. Crypto -- by tier (BTC/ETH first)
4. US stocks -- evaluated last

---

## File-Based IPC

All daemons are **separate OS processes** communicating exclusively through JSON files in `data/`. This architecture:

- Prevents shared-state concurrency bugs
- Allows independent restarts without affecting other daemons
- Makes state inspectable (just read the JSON files)
- Uses `FileLock` for atomic writes (prevents corruption during concurrent access)

**Trade-off**: State updates are **eventual**. A Telegram `/close` command writes to `state/ipc_queue/close_paper.json` (v3.133.0 StateStore path), which the paper trader reads on its next cycle (up to 5 minutes later).

### IPC File Map

**v3.133.0 note**: 6 of 7 state namespaces migrated to StateStore (`data/state/`). Legacy paths below are shown in parentheses for grep-ability. **v3.135.0 cutover**: `data/trading.db` is now authoritative for positions/trades/snapshots/decisions; `paper_trading_v4.json` is a legacy dual-write shadow (Phase 3a removal pending).

| StateStore path | Writer | Reader | Purpose |
|-----------------|--------|--------|---------|
| `paper_trading_v4.json` (+ `state/portfolio/v4.json` shadow) | paper_trader | telegram, dashboard | Portfolio state (C1 dual-write) |
| `ib_live_v4.json` | (legacy) | telegram, dashboard | IB Live state (legacy reads only) |
| `state/signals/v4.json` (was `v4_signals.json`) | paper_trader | telegram | Signal flags for `/signals` |
| `state/ipc_queue/close_paper.json` (was `close_requests.json`) | telegram | paper_trader | Paper close commands |
| `state/ipc_queue/close_ib.json` (was `ib_close_requests.json`) | telegram, paper_trader, exit_pipeline | paper_trader (unified executor) | IB close + deferred retries + orphan auto-close |
| `state/ipc_queue/pending.json` (was `notification_queue.json`) | paper_trader, ib_executor | telegram_daemon | Outbound Telegram queue |
| `state/heartbeat/paper_v4.json` (was `heartbeat_v4.json`) | paper_trader | watchdog, telegram | Liveness check |
| `state/heartbeat/telegram.json` | telegram | watchdog | Liveness check |
| `state/heartbeat/dashboard.json` | dashboard | watchdog | Liveness check |
| `state/breakers/circuit_breaker_state.json` | paper_trader | paper_trader | CB halt state |
| `state/pause/portfolios.json` (was `paused_portfolios.json`) | telegram_daemon | paper_trader | Per-portfolio pause toggles |
| `state/pause/drawdown_overrides.json` | telegram_daemon | paper_trader | Drawdown override state |
| `state/cache/sector.json` (was `sector_cache.json`) | paper_trader | paper_trader | Regime cache (TTL 10 min) |
| `v4_decisions.jsonl` | paper_trader | (audit) | Decision log (append-only — NOT migrated) |
| `telegram_sent.log` | telegram | (debug) | Outgoing message log |
| `circuit_breaker_ib_carver.json` | (legacy) | (legacy) | IB CB halt state (legacy) |

---

## Daily Operations Workflow

### Startup

```bash
# Start all daemons (watchdog auto-restarts crashed ones)
python daemon_watchdog.py

# Or start individually
python paper_trader_v4.py &
python telegram_daemon.py &
python scripts/serve_dashboard.py &
```

**Windows (PowerShell)**:

```powershell
# Start hidden (no console window)
Start-Process python -ArgumentList 'paper_trader_v4.py' -WindowStyle Hidden
Start-Process python -ArgumentList 'telegram_daemon.py' -WindowStyle Hidden

# Or use watchdog (recommended)
python daemon_watchdog.py
```

### Monitoring (Telegram)

| Command | What it shows |
|---------|---------------|
| `/status` | 6-portfolio comparison (5 paper + IB Live) |
| `/positions` | Open positions with P&L and stop levels |
| `/signals` | Real-time signal flags (CHSKM) for all symbols |
| `/regime` | Market regime + VIX + sector momentum |

### P&L Review

| Command | What it shows |
|---------|---------------|
| `/daily [N]` | Daily P&L breakdown (last N days) |
| `/metrics` | Win rate, Sharpe, alpha decay per portfolio |
| `/trades` | Recent trade history |
| `/slippage` | Transaction cost analysis |

### Manual Actions

| Command | Effect |
|---------|--------|
| `/close SYM` | Close paper position (next scan cycle) |
| `/close SYM IB` | Close IB Live position |
| `/pause` | Kill switch -- halt all new entries |
| `/resume` | Resume entries |

### Shutdown

```bash
# Graceful shutdown (all daemons)
python daemon_watchdog.py --stop-all

# Restart all (after code changes)
python daemon_watchdog.py --restart-all

# Kill zombie processes (after battery loss / crash)
python daemon_watchdog.py --kill-zombies
```

### Quick Diagnostics

```bash
# Is it running?
python daemon_watchdog.py --status

# Check heartbeats
cat data/state/heartbeat/paper_v4.json   # v3.133.0+ StateStore path

# Why no entries?
tail -20 data/v4_decisions.jsonl
grep '"type":"SKIP"' data/v4_decisions.jsonl | tail -5

# IB stop/orphan issues?
tail -100 logs/paper_trader_v4.log | grep "ORPHAN\|PROTECT\|SYNC\|reconciliation\|DEFERRED"

# What did Telegram send?
tail -50 data/telegram_sent.log
```

**Full troubleshooting guide**: `docs/TROUBLESHOOTING.md`

---

## Backtest / CPCV Workflow

### Single Backtest

```bash
# Full backtest (all 416 active symbols, 4 portfolios)
python backtests/backtest_production_v2.py

# Skip crypto symbols (~54 min saved)
python backtests/backtest_production_v2.py --skip-crypto
```

### CPCV Optimization (Combinatorial Purged Cross-Validation)

```bash
# Full run (~40 min, 80,514 combinations)
python backtests/cpcv_multi_portfolio.py

# Reuse cached OHLCV data (skip download)
python backtests/cpcv_multi_portfolio.py --skip-download

# Reuse all caches (skip download + precomputed indicators)
python backtests/cpcv_multi_portfolio.py --skip-download --skip-precompute

# Skip crypto symbols
python backtests/cpcv_multi_portfolio.py --skip-crypto
```

**CPCV validates robustness by**:

1. Splitting data into 5 folds (purged to prevent lookahead)
2. Running in-sample (IS) optimization on each fold combination
3. Testing on out-of-sample (OOS) fold
4. Comparing IS vs OOS Sharpe ratios
5. Computing overfit probability (IS >> OOS = overfit)
6. Testing consistency (% of folds with positive OOS Sharpe)

**Recommended**: Run quarterly, or after significant config changes.

### Backtest vs Production Differences

| Aspect | Production | Backtest |
|--------|-----------|----------|
| Symbol processing | All 416 active symbols simultaneously per 5-min cycle | All bars of symbol A, then all bars of symbol B (sequential) |
| State resets | Continuous across symbols | Per-symbol (cooldown, consecutive losses, peak equity) |
| Data source | Live Yahoo/IB API | Cached OHLCV files |
| Circuit breakers | Cross-symbol drawdown tracking | Per-symbol only (known limitation) |

---

## Configuration

All configurable values live in `config.yaml` (single source of truth).

**Full reference**: `docs/configuration.md`

### Key Config Sections

```yaml
positions:          # Position limits (max_total, max_stocks, max_crypto, etc.)
risk:               # Correlation thresholds, R:R minimums
scoring:            # Signal quality thresholds per portfolio
stops:              # ATR multipliers, breakeven thresholds, trailing tiers
portfolio_exit_overrides:  # Per-portfolio stop/exit overrides
ib_executor:        # IB connection, data source, fill timeouts (unified executor)
scan_markets:       # Enable/disable market groups (us, international, crypto, etc.)
circuit_breaker:    # Daily/weekly/drawdown halt thresholds
```

### Config Sync Pattern (4 Files)

When adding a new config field, update ALL four files:

```
config.yaml                      # Add the YAML key + value
src/config/dataclasses.py        # Add field to the relevant dataclass
src/config/loader.py             # Add .get() fallback default in property
src/core/trading_config.py       # Add to frozen class + _from_raw_dict()
```

**This is the #1 recurring bug pattern.** See `docs/BUG_PREVENTION.md` for details.

---

## Module Architecture

```
tradebot/
|
+-- paper_trader_v4.py          # Thin orchestrator (1,776 LOC)
+-- archive/ib_live_v4.py        # ARCHIVED (v3.108.0)
+-- telegram_daemon.py          # Telegram bot (2,098 LOC)
+-- daemon_watchdog.py          # Auto-restart manager
|
+-- src/
|   +-- core/                   # PURE logic (NO I/O)
|   |   +-- types.py            # Position, Trade, PortfolioSnapshot
|   |   +-- entry_filters.py    # All entry filter logic
|   |   +-- exit_engine.py      # Stop/trailing/target logic
|   |   +-- position_sizer.py   # Equity %, ATR, Kelly, margin sizing
|   |   +-- commission.py       # Fee calculations
|   |   +-- trading_config.py   # Frozen config (TradingConfig)
|   |   +-- symbol_registry.py  # Symbol registry loader (424 symbols, replaces old modules)
|   |   +-- symbol_classifier.py # is_crypto(), is_futures() (deprecated, kept for compat)
|   |   +-- futures_registry.py # Contract specs (deprecated, kept for generation script)
|   |   +-- futures_roll.py     # Auto-roll logic
|   |
|   +-- config/                 # Config loading + validation
|   |   +-- dataclasses.py      # 78 typed dataclasses
|   |   +-- loader.py           # Config class + YAML loader
|   |   +-- validation.py       # validate_config()
|   |   +-- singleton.py        # get_config() thread-safe
|   |
|   +-- paper_trading/          # Paper trader modules
|   |   +-- scanner.py          # Market scanning + signal evaluation
|   |   +-- entry_pipeline.py   # Entry orchestration
|   |   +-- exit_pipeline.py    # Exit orchestration
|   |   +-- state_manager.py    # Save/load/backup state
|   |   +-- portfolio.py        # Portfolio state container
|   |   +-- constants.py        # Infrastructure constants
|   |
|   +-- ibkr/                  # IB API wrappers (unified executor hot-path)
|   |   +-- connector.py        # IBConnector (connect/reconnect, subscribe_pnl)
|   |   +-- orders.py           # OrderManager + create_order/place_conditional_order/get_real_commission
|   |   +-- order_types.py      # OrderType/OrderSide/TimeInForce + OrderRequest/OrderInfo (DTOs)
|   |   +-- tick_sizing.py      # Exchange tick tables + round_to_tick helpers
|   |
|   +-- ib_live/                # IB Live modules (15 files)
|   |   +-- scanner.py          # Signal scanning + entry orchestration (IB Scanner v3.97)
|   |   +-- entry_executor.py   # IB order placement + sizing (Adaptive v3.94, TRAIL v3.95, real commissions v3.96)
|   |   +-- exit_executor.py    # Trailing stops, exits, partials
|   |   +-- connection_manager.py # IB connect/reconnect + PnL streaming (v3.96)
|   |   +-- reconciler.py       # Position sync with IB broker (startup + periodic)
|   |   +-- state_manager.py    # Load/save/heartbeat
|   |   +-- helpers.py          # Price, ATR, contract cache
|   |   +-- notifications.py    # Telegram notification wrappers
|   |   +-- ib_data_fetcher.py  # 3-tier data cascade
|   |   +-- status_printer.py   # CLI status output
|   |   +-- constants.py        # Paths, intervals
|   |   +-- trader_state.py     # TraderState dataclass + IB PnL fields (v3.96)
|   |   +-- contract_mapper.py  # Contract qualification helpers
|   |   +-- conditional_tracker.py # Pending conditional orders with TTL (v3.98)
|   |
|   +-- signals/                # Signal scoring
|   |   +-- unified_scorer.py   # UnifiedSignalScorer (-100 to +100)
|   |   +-- macro_scorer.py     # Cross-asset macro scorer (AUDUSD-FX, +/-20)
|   |
|   +-- market_data/            # Data fetching
|   |   +-- hybrid_fetcher.py   # Yahoo + IB with retry/fallback
|   |   +-- live_fetcher.py     # LiveMarketFetcher (uses run_with_timeout)
|   |   +-- ohlcv_cache.py      # TTL disk cache
|   |
|   +-- regime/                 # Market regime detection
|   +-- risk/                   # VaR/CVaR calculator
|   +-- analytics/              # Transaction cost analysis
|   +-- calendar/               # Trading calendar (holidays, EOD)
|   +-- telegram/               # Telegram command handlers
|   +-- dashboard/              # Dashboard data formatters
|   +-- utils/                  # Shared utilities
|       +-- currency.py         # FX conversion
|       +-- pnl_calculator.py   # Unified P&L
|       +-- file_io.py          # safe_write_json / safe_read_json
|       +-- timeframe.py        # Timeframe utilities
|       +-- watchlist.py        # Watchlist loading
|       +-- timeout.py          # run_with_timeout() for blocking calls
|       +-- trade_stats.py      # Trade statistics (win rate, PF, etc.)
|       +-- market_hours.py     # Market hours utilities
|
+-- config.yaml                 # Single source of truth
+-- data/                       # Runtime state (JSON files)
+-- logs/                       # Rotating log files
+-- backtests/                  # Backtest scripts
+-- tests/                      # 3,817 tests
+-- docs/                       # Documentation
```

### Layer Rules

| Layer | Location | I/O Allowed? |
|-------|----------|--------------|
| **Pure Logic** | `src/core/` | NO (no network, filesystem, or logging) |
| **Daemons** | Root (`*.py`) | YES (full I/O) |
| **Modules** | `src/paper_trading/`, `src/ib_live/` | YES (daemon support) |
| **Backtests** | `backtests/` | File I/O only |

---

## Related Documentation

| Document | Contents |
|----------|----------|
| `docs/configuration.md` | Complete config.yaml parameter reference |
| `docs/portfolios.md` | Detailed portfolio strategy documentation |
| `docs/data_sources.md` | IBKR + Yahoo setup guide |
| `docs/BUG_PREVENTION.md` | 155 recurring bug patterns + PR checklist |
| `docs/TROUBLESHOOTING.md` | Quick diagnostics + IB troubleshooting |
| `docs/signal_scoring.md` | Signal scoring methodology |
| `docs/analytics.md` | Alpha decay + TCA + VaR/CVaR documentation |
| `DASHBOARD_README.md` | Real-time web dashboard docs |
| `CLAUDE.md` | Development guidelines + golden rules |
