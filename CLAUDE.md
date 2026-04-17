# Trading Bot - Claude Code Guidelines

## Project Overview

Python trading bot for paper trading with 5 portfolio strategies.
**Paper Trading V4**: 5 portfolios (CON/HYBRID/SMART/CARVER/MAX) - **PRODUCTION VERSION**
**2026-02-05**: V3 archived (individual files in `archive/`)

**Documentation**:
- `TODO.md` - Backlog and next sprint priorities
- `ROADMAP.md` - Project roadmap and strategic goals
- `docs/CHANGELOG.md` - Complete update history
- `docs/portfolios.md` - Detailed portfolio strategies
- `docs/configuration.md` - Complete config.yaml reference
- `docs/data_sources.md` - IBKR + Yahoo setup guide
- `docs/TROUBLESHOOTING.md` - **Quick diagnostics + IB troubleshooting**
- `docs/BUG_PREVENTION.md` - **190 recurring bug patterns + PR checklist**
- `DASHBOARD_README.md` - Real-time web dashboard docs

---

## Quick Commands

```bash
# V4 PAPER TRADING (PRODUCTION)
python paper_trader_v4.py                      # Run V4 (auto mode, 5min scan)
python paper_trader_v4.py --status             # Portfolio status
python paper_trader_v4.py --reset              # Reset all portfolios

# IB LIVE (unified — paper_trader_v4 with executor: both)
# Set executor: both in config.yaml for portfolios that should trade on IB
# paper_trader_v4.py auto-connects to IB and dispatches orders
# ib_live_v4.py ARCHIVED to archive/ (v3.108.0)

# TELEGRAM / DAEMON / DASHBOARD
python telegram_daemon.py                      # Start Telegram bot
python daemon_watchdog.py                      # Auto-restart daemons
python daemon_watchdog.py --restart-all        # Restart known PIDs (after code changes)
python daemon_watchdog.py --kill-zombies       # Kill ALL trading processes (after battery loss)
python daemon_watchdog.py --reset-portfolios   # Reset V4 paper portfolios to $10K
python scripts/serve_dashboard.py               # Dashboard server (http://localhost:8050)

# ANALYSIS & BACKTEST
python cli/scan.py simple                      # Quick signal scan
python cli/status.py --full                    # Full system status
python cli/stats.py                            # Full trade statistics
python cli/stats.py --summary                  # Portfolio comparison
python backtests/backtest_production_v2.py     # Full 4-portfolio backtest
python backtests/cpcv_multi_portfolio.py       # CPCV optimization (full run)
python backtests/cpcv_multi_portfolio.py --skip-download              # Reuse cached OHLCV
python backtests/cpcv_multi_portfolio.py --skip-download --skip-precompute  # Reuse all caches
python backtests/cpcv_multi_portfolio.py --skip-crypto               # Skip crypto symbols (~54 min saved)
python scripts/weekly_symbol_validator.py      # Validate symbols
python backtests/indicator_optimizer.py        # NSGA-II optimizer (20 params)
python backtests/indicator_optimizer.py --gpu  # NSGA-II with CuPy GPU acceleration

# TESTING
pytest                                         # Dev loop (<30s, skips slow)
pytest -m ""                                   # Full suite (~186s)
pytest -m slow                                 # Only NSGA-II optimizer tests
pytest -m "" -n auto                           # Full suite parallel (xdist)
python -m pytest tests/test_foo.py -x -q       # Single file

# IB CONNECTION (IBC v3.23.0 + TWS Offline 1037)
C:\IBC\StartTWS.bat                          # Start TWS via IBC (auto-login + 2FA)
C:\IBC\StartTWS.bat /INLINE                  # Start via Task Scheduler
C:\IBC\Stop.bat                              # Stop TWS via IBC
C:\IBC\Restart.bat                           # Restart TWS (no 2FA needed Mon-Sat 22:45)
C:\IBC\ReconnectData.bat                     # Reconnect market data
# IBC config: %USERPROFILE%\Documents\IBC\config.ini
# TWS Offline installed: C:\Jts\1037\ (self-updating C:\Jts\ NOT used by IBC)
# 2FA required: Sunday cold restart (10:00) + after power loss only

# WINDOWS DAEMON MANAGEMENT
# Start: Start-Process python -ArgumentList 'paper_trader_v4.py' -WindowStyle Hidden
# Stop:  python daemon_watchdog.py --stop-all
```

---

## Five Portfolio Architecture

| Portfolio | Quality | Score | Key Feature |
|-----------|---------|-------|-------------|
| **CONSERVATIVE** | EXCELLENT/GOOD | > 45 | All defensive filters, no quantum |
| **HYBRID** | EXCELLENT/GOOD | >= 45 | SMART entries (A3 volume) + CARVER sizing (ATR+Kelly+Regime) |
| **SMART** | EXCELLENT/GOOD | > 45 | CON filters + A1-A5 enhancements |
| **CARVER** | EXCELLENT/GOOD | > 45 | ATR sizing + Half-Kelly + Regime |
| **MAX** | EXCELLENT/GOOD | >= 40 (stock) / >= 45 (crypto) | CPCV-optimized, per-asset-class parameters |

**Shared features**: $10K capital, same fees, ATR trailing stops, correlation filter (0.70 stocks, 0.90 crypto), smart cooldown (3 losses > $3 = 30min pause), R:R >= 1.2. **Details**: `docs/portfolios.md`

---

## Trading Rules (Critical)

### Position Limits (Updated 2026-03-25)
- **Max total**: 12 positions per portfolio
- **Max stocks**: 9 (US: 2, International: 7)
- **Max crypto**: 0 (EU IB: no spot crypto trading)
- **Max futures**: 4 (CME, separate pool)
- **Max forex**: 0 (IDEALPRO requires $25K minimum order — disabled for $10K portfolios)
- **Max CFDs**: 3 (index CFDs, separate pool)
- **Per position**: Max 20% of equity, min $200 value
- **Min profit/fee ratio**: `min_profit_fee_ratio: 3.0` — expected target profit must be >= 3x round-trip commission
- **Max risk at stop**: `max_risk_at_stop_pct: 5.0` — abs(entry - stop) * shares * multiplier must be <= 5% of equity

### Market Priority (Scanner Order)
1. **International** (European/Asian) - Best performer
2. **Leveraged ETFs** - Profitable
3. **Crypto** - By tier (BTC/ETH first)
4. **US stocks** - Evaluated last (worst performer)

### Exit Rules
- **Stop Loss**: 1.5-2.5x ATR (volatility-adaptive)
- **Breakeven**: +1.0% profit -> stop moves to entry
- **Trailing Stop**: 2.0x ATR (stocks), 2.0x ATR (crypto), 3.0x ATR (leveraged ETFs)
- **Tiered Trailing**: Tightens at +2.0% (1.2x ATR) and +4% (0.85x ATR)
- **Target**: 3x ATR from entry
- **Time Exit**: Crypto 96h (MAX 24h), stocks 720h (MAX 48h)
- **Signal-Aware** (HYBRID/SMART/CARVER): Re-evaluates signal before exit, max 2 resets

### Circuit Breakers
- Daily loss -3% / Weekly loss -5% / Max drawdown -10% (realized from initial_capital, not peak equity) -> Halt entries
- VIX > 35 / Portfolio heat > 6% -> No new entries

**Full config reference**: `docs/configuration.md`

---

## Key Files

| File | Purpose |
|------|---------|
| `paper_trader_v4.py` | V4: 5-portfolio trader (PRODUCTION) |
| `archive/ib_live_v4.py` | ARCHIVED (v3.108.0) — was deprecated v3.103.0 |
| `telegram_daemon.py` | Telegram bot |
| `src/core/executor.py` | BaseExecutor protocol + ExecutorResult |
| `src/ib_live/ib_executor.py` | IBExecutor adapter (IB API behind BaseExecutor) |
| `src/paper_trading/paper_executor.py` | PaperExecutor adapter (JSON state behind BaseExecutor) |
| `src/ib_live/reconciler.py` | Startup IB <-> paper position reconciliation |
| `src/utils/ib_status.py` | **Shared IB heartbeat status reader** (single source of truth) |
| `src/utils/pause_manager.py` | **Per-portfolio pause state** (data/paused_portfolios.json) |
| `daemon_watchdog.py` | Daemon manager |
| `scripts/serve_dashboard.py` | Dashboard server (static + JSON API, port 8050) |
| `scripts/dashboard_static/index.html` | Static HTML shell (client-side rendering) |
| `scripts/dashboard_static/app.js` | Client-side dashboard renderer (~1,850 LOC) |
| `config.yaml` | **Single source of truth** - all constants |
| `src/config/` | Config package (78 dataclasses + loader + validation) |
| `data/paper_trading_v4.json` | V4 portfolio state |
| `data/ib_live_v4.json` | IB Live V4 state (DEPRECATED -- legacy reads only) |
| `data/v4_signals.json` | Real-time scanned signals |
| `data/v4_decisions.jsonl` | V4 decisions log |
| `data/validated_watchlist.json` | Validated symbols (424 total) |
| `data/symbol_registry.json` | **Centralized symbol metadata** (424 symbols, all fields) |
| `src/core/symbol_registry.py` | **Symbol registry loader** (~784 LOC, replaces 7 old modules) |
| `data/telegram_sent.log` | Telegram message debug log |
| `src/ib_live/` | IB Live V4 extracted modules (15 modules, incl ib_executor + reconciler) |
| `src/core/futures_registry.py` | Contract specs (45 futures + 39 forex + 10 CFDs) — deprecated, kept for generation script |
| `src/core/futures_roll.py` | Auto-roll logic (8 expiry rules + named delivery cycles) |
| `src/signals/macro_scorer.py` | Cross-asset macro scorer (AUDUSD-FX only, ±20) |
| `src/signals/carry_scorer.py` | Forex carry + cross-asset momentum scorer (±30, all 39 pairs) |
| `src/signals/forex_scorer.py` | Forex scorer (Template Method, carry overlay + 0.5x technical) |
| `src/signals/cfd_scorer.py` | CFD index scorer (Template Method, 3 hooks over UnifiedSignalScorer) |
| `src/risk/var_calculator.py` | VaR/CVaR calculator |
| `backtests/indicator_optimizer.py` | NSGA-II per-market indicator optimizer (20 params, Spearman + GPU) |
| `backtests/indicator_optimizer_config.py` | 20-param ranges, constraints, market groups |

**Config sync warning (FOUR files!)**: When adding fields to `config.yaml`, also update: (1) `src/config/dataclasses.py` dataclass defaults, (2) `src/config/loader.py` `.get()` fallback defaults, (3) `src/core/trading_config.py` frozen class defaults + `_from_raw_dict()`. See bug prevention #1 in `docs/BUG_PREVENTION.md`.

**Python version sync (FIVE files!)**: When changing Python version, update: (1) `pyproject.toml` `requires-python`, (2) `pyproject.toml` `[tool.ruff] target-version`, (3) `pyproject.toml` `[tool.mypy] python_version`, (4) `pyrightconfig.json` `pythonVersion`, (5) `.github/workflows/ci.yml` `python-version`. After upgrade, reinstall C-extension packages: `pip install --force-reinstall numpy pandas pyarrow yfinance mypy`.

---

## Telegram Commands

| Command | Description |
|---------|-------------|
| `/status` | 6 portfolio comparison (incl IB Live) |
| `/positions` | Open positions with P&L at stop |
| `/trades` | Trade history |
| `/signals` | Real-time signals (flags: CHSKM) |
| `/regime` | Market regime + VIX + Sector momentum |
| `/metrics` | Unified metrics table (stats + alpha decay) |
| `/daily [N]` | Daily P&L breakdown |
| `/slippage` | Transaction cost analysis |
| `/close SYM` | Close paper position |
| `/close SYM IB` | Close IB Live position |
| `/pause [ALL\|CON\|SMT\|...]` | Pause all or per-portfolio |
| `/resume [ALL\|CON\|SMT\|...]` | Resume all or per-portfolio |

**Signal Flags**: lowercase (c/h/s/k/m) = holding. `.` = passes checks. `-` = no signal. `!` = correlation. `€` = no cash. `*` = max positions. `#` = risk halt. `~` = cool/EOD.

---

## Signal Scoring

**Score Range**: -100 to +100. Entry Quality: EXCELLENT (>=60) > GOOD (>=40) > FAIR (>=20) > POOR (<20)
- `+40 to +100` = STRONG_LONG, `+15 to +39` = LONG, `-14 to +14` = NEUTRAL
- **AUDUSD-FX macro modifier**: ±20 additive (BHP+copper+VIX composite z-score). See `src/signals/macro_scorer.py`.
- **Forex quality thresholds** (v3.116.1): ForexScorer overrides `_classify_quality()` — EXCELLENT >= 25, GOOD >= 15, FAIR >= 10/0.3 (vs default 40/25/15). Forex uses 0.5x TECHNICAL_SCALE so raw scores are lower.
- **Forex min_score scaling** (v3.116.2): `FOREX_MIN_SCORE_SCALE = 0.5` in `entry_filters.py`. Entry `min_score` (45) scaled to 22 for forex symbols. Scanner pre-fetch, UI flags, and `/analyze` verdict also scaled.

---

## P&L Calculation

| Field | Formula | Description |
|-------|---------|-------------|
| **Realized** | sum(exit - entry) * shares | GROSS from closed trades |
| **Unrealized** | sum(current - entry) * shares | GROSS from open positions |
| **Fees** | All entry + exit + estimated | ALL broker fees |
| **Total** | Realized + Unrealized - Fees | NET P&L |
| **Equity** | $10,000 + Total | Current equity |
| **Realized Equity** | initial_capital + Realized - Fees | For drawdown circuit breaker (excludes unrealized) |

**`get_realized_equity()`**: Used by drawdown circuit breaker. Returns `initial_capital + sum(closed trade P&L) - sum(fees)`. Excludes unrealized P&L to avoid peak equity ratchet trap (see bug #57).

---

## Environment Variables

```bash
TELEGRAM_BOT_TOKEN=your-token
TELEGRAM_CHAT_ID=your-chat-id
```

**IBC config**: `%USERPROFILE%\Documents\IBC\config.ini` (TWS credentials, auto-restart schedule, command server port 7462)

---

## Validated Symbols (424 Total, 414 Active)

US Stocks (110+4 ADRs), Crypto (9), Crypto Futures (MET-FUT), Futures (42: CME/NYMEX/COMEX/CBOT/CFE/ICEEU/NYBOT), Forex (39 pairs: majors/crosses/exotics), CFD Indices (10), UCITS ETFs (11: .L/.DE), European, Asian, Emerging. v3.85.0: 21 removed (Nordic/Korean). v3.92.0: 11 removed (10 .NS India + 6861.T), 4 India ADRs added (INFY/HDB/IBN/WIT). v3.130.0: ZT-FUT/ZF-FUT deactivated (ATR too low for R:R validation). **Full list**: `data/validated_watchlist.json` (414 active, 8 crypto + 39 forex excluded from paper trader scan)

---

## Quick Diagnostics

**Full troubleshooting guide**: `docs/TROUBLESHOOTING.md`

```bash
# Is it running?
python daemon_watchdog.py --status && cat data/heartbeat_v4.json

# Why no entries?
tail -20 data/v4_decisions.jsonl
grep '"type":"SKIP"' data/v4_decisions.jsonl | tail -5

# IB Live/sync issues?
tail -100 logs/paper_trader_v4.log | grep "ORPHAN\|PROTECT\|SYNC\|reconcile"

# Telegram debug (what was sent)?
tail -50 data/telegram_sent.log

# IBC logs (TWS auto-login, restart, 2FA)?
type C:\IBC\Logs\ibc-3.23.0_tws-1037_*.txt
```

---

## Recent Major Updates (latest 3 — full history in `docs/CHANGELOG.md`)

**2026-04-16**: v3.128.0 — Fix main loop hang during TWS server reset. 5-min cooldown after Error 1100 prevents reconnect cycling. `isConnected()` guards in `modify_order()`/`modify_trailing_amount()`. `_sync_ib_stop()` connection check.
**2026-04-17**: v3.129.0 — Audit cleanup Phases 1–3b (37/64 findings). CRIT NaN-price bypass + 12 HIGH + 24 MED/LOW fixes. −9,209 LOC (archived 7 ib_live legacy modules + ParquetCache). `CircuitBreakerConfigLike` / `SignalLike` Protocols. `exclude: "^archive/"` at pre-commit top level.
**2026-04-17**: v3.130.0 — Audit cleanup complete (64/64 findings). IB executor hot-path (F016-F018, F037: `is_connected()` guards, authoritative fill_shares via `trade.orderStatus.filled`, `_last_flatten_result` dict replaces free-text). Plus market_regime cast(pd.Series) + signal_store `_coerce_finite` polish.
**Bug prevention**: #190 (IB close request dedup: queue + re-queue paths must dedup by symbol to prevent unbounded growth).

---

## Architectural Principles

### 1. Single Source of Truth for Types

**All Position/Trade/PortfolioSnapshot types MUST come from `src/core/types.py`.**

```python
# CORRECT
from src.core import Position, Trade, PortfolioSnapshot

# WRONG - Never define Position/Trade locally
@dataclass
class Position:  # NO! This creates divergence
    ...
```

### 2. Production/Logic Separation

| Layer | Location | I/O Allowed? | Examples |
|-------|----------|--------------|----------|
| **Pure Logic** | `src/core/` | NO | entry_filters, exit_engine, position_sizer |
| **Daemons** | Root | YES | paper_trader_v4.py, telegram_daemon.py |
| **Backtests** | `backtests/` | File only | backtest_production_v2.py |

**`src/core/` is PURE**: No network, no filesystem, no logging side-effects.

### 3. Module Import Rules

```python
# CORRECT - Use package imports after pip install -e .
from src.core import Position
from src.signals.unified_scorer import UnifiedSignalScorer

# WRONG - Never use sys.path.insert
sys.path.insert(0, ...)  # NEVER DO THIS
```

### 4. Core Modules (Production)

`src/calendar`, `src/config`, `src/core`, `src/dashboard`, `src/ib_live`, `src/market_data`, `src/regime`, `src/risk`, `src/signals`, `src/utils`

---

## Naming Conventions

| Element | Style | Example |
|---------|-------|---------|
| Files | snake_case | `paper_trader_v4.py` |
| Classes | PascalCase | `PortfolioSnapshot` |
| Functions | snake_case | `calculate_atr()` |
| Constants | UPPER_SNAKE | `MAX_POSITIONS` |

---

## Design Patterns

**Required**: Dataclasses for DTOs, Factory methods (`TradingConfig.from_yaml()`), Dependency injection, Strategy pattern (`BaseExecutor` protocol for paper/IB execution)
**Prohibited**: God classes (>500 LOC), `sys.path.insert`, Generic `except Exception: pass`, Duplicate types

---

## Code quality standards

All checks enforced by `.pre-commit-config.yaml` + `.github/workflows/ci.yml`:

| Tool | Config | Status |
|------|--------|--------|
| **ruff** | 40+ rule groups in `pyproject.toml [tool.ruff.lint]` with justified ignore list — do NOT migrate to `select = ["ALL"]` without a team decision | `ruff check src/ cli/ scripts/` must exit clean |
| **mypy** | `strict = true` + `warn_return_any`, `disallow_any_generics`, `disallow_untyped_defs`, `disallow_untyped_calls`, `disallow_incomplete_defs`, `check_untyped_defs`, `no_implicit_optional`, `warn_redundant_casts`, `warn_unused_ignores`, `warn_no_return` | `mypy src/ --strict` must report 0 errors |
| **pyright** | strict mode on `src/` | `pyright src/` must report 0 errors |
| **pytest** | `-m "not slow" -n auto` by default | `pytest -q` must pass; CI enforces `--cov-fail-under=80` |

**Type safety guidance**: prefer `Protocol` over `Any` for duck-typed arguments. See `CircuitBreakerConfigLike` (src/risk/circuit_breaker.py) and `SignalLike` (src/persistence/signal_store.py) as examples.

**Archive policy**: `archive/` is excluded from pre-commit (top-level `exclude: "^archive/"`). Pre-unification modules stay there as-is — never edit them unless resurrecting.

See `CONTRIBUTING.md` for local setup + PR checklist.

---

## Golden Rules (DO NOT VIOLATE)

1. **Read before Edit**: ALWAYS read a file before modifying it
2. **Test before Deploy**: ALWAYS `pytest tests/ -v` before commit
3. **Config sync (4 files!)**: Change in config.yaml -> update src/config/dataclasses.py + src/config/loader.py + src/core/trading_config.py
4. **One Position class**: Only in src/core/types.py, nowhere else
5. **Pure core**: src/core/ must have NO I/O (network, filesystem, logging)
6. **Restart after changes**: `daemon_watchdog.py --restart-all`
7. **Session start: check git status**: At the START of every session, run `git status` and alert the user if there are uncommitted changes from prior sessions. Do NOT start new work until prior changes are committed or discarded.
8. **Commit ALL changed files**: Use `git add -A --ignore-errors` (NOT file-by-file) when committing, but ALWAYS exclude: `.env`, `data/*.json`, `data/*.log`, `logs/`. Review staged files with `git diff --cached --name-only` before committing.
9. **Format before staging**: Run `ruff format <files>` BEFORE `git add`. The pre-commit hook uses `--check` (verify-only) so it won't auto-fix. If commit fails due to pre-commit hooks, fix the issue and re-commit. NEVER move on to other work leaving a failed commit behind.

---

## Bug Prevention (Condensed)

**Full 189-item guide + PR checklist**: `docs/BUG_PREVENTION.md`

**Top recurring patterns**:
1. **Config sync (FOUR files!)**: config.yaml + src/config/dataclasses.py + src/config/loader.py + src/core/trading_config.py
2. **Silent try/except**: Always log at minimum `logger.debug()` with exc_info
3. **DataFrame columns**: Case-insensitive access (`"close" if "close" in df else "Close"`)
4. **Currency conversion**: International stocks (.T/.L/.JO) return local currency prices
5. **IB orders are async**: ALWAYS `wait_for_fill()` before writing state (entry AND exit)
6. **IB fractional shares**: `int(shares)` for stocks/ETFs/futures (only crypto keeps decimals)
7. **Futures sizing**: Margin-based, NOT notional. `max_value / margin_per_contract`
8. **Watchlist keys**: New instrument type -> update loader + `/signals` grouping + watchlist JSON
9. **max_position_pct stored as 15.0**: Always divide by 100 when using as multiplier
10. **IB partial/full exit cash parity**: Margin instruments must return `margin_cost * shares + PnL`, not notional
11. **NaN price guards**: `math.isnan(price)` before position creation — IEEE 754 makes `NaN <= 0` return False, bypassing guards (v3.81.0)
12. **Fail-close, not fail-open**: Entry filter exceptions must REJECT (return False), never silently pass. EOD/sector/calendar checks defaulted to pass-on-error before v3.81.0
13. **TOCTOU on state files**: Read-then-write must be under a SINGLE FileLock acquisition. Separate lock/unlock between read and write creates race windows (v3.81.0: daemon_watchdog, IB state_manager, paper_trader --reset)
14. **LSE GBP vs GBp**: UCITS ETFs (IBTM.L, VWRL.L) trade in GBP pounds, need fx_rate=1.27 not 0.0127 (pence rate). Check Yahoo `fast_info.currency` when adding .L symbols (v3.85.0)
15. **Cent-quoted futures multiplier (v3.86.0)**: ZC/ZW/ZS/CT/KC/SB/HE/LE Yahoo quotes cents. Registry multiplier = point_value (contract_size ÷ 100), NOT raw contract size. 100x P&L error cascades to equity → sizing → peak_equity.
16. **CBOT grain market hours (v3.87.0)**: ZC/ZW/ZS have 5h40m afternoon gap. Don't blanket-exempt futures from `is_market_open()` — verify per-exchange hours.
17. **IB tick cache priority (v3.88.0)**: `get_tick_size()` hardcoded tables MUST be checked before IB tick cache. IB `reqMarketRule()` returns exchange-level rules too fine for specific contracts (CBOT 0.01 vs ZC/ZW 0.25).
18. **Physical delivery roll_days (v3.90.0)**: Commodities/treasuries/metals need `roll_days: 15` (not 5) in symbol_registry. FND is 10-14 days before expiry. Cash-settled (ES/NQ/VIX/forex) keep 5.
19. **Telegram /analyze Yahoo ticker (v3.90.0)**: `cmd_analyze` must use `to_yahoo_ticker()` before `LiveMarketFetcher`. Yahoo doesn't support 4h — fetch 1h and resample.
20. **Bracket stop wrong side of entry (v3.91.0)**: LONG stop must be < entry, SHORT stop must be > entry. Stale signal stop_loss from prior chart level can be above entry, creating immediate bracket fill + phantom SHORT.
21. **OrderMonitor must fire callback on fill (v3.91.0)**: Filled stops MUST fire `on_orphaned` with "Filled" reason to mark CLOSING. Silent untrack leaves position "OPEN" → exit engine places duplicate close → phantom position.
22. **IB heartbeat stale during long operations (v3.91.0)**: Scan (8-9 min) and qualification (3+ min) block main loop. Must write heartbeat pre-scan, mid-scan, and mid-qualification (every 100 symbols) via `heartbeat_fn` callbacks.
23. **Forex(symbol=, currency=) fails qualifyContracts (v3.92.0)**: Use `Forex(pair="EURUSD", exchange="IDEALPRO")` — NOT `Forex(symbol="EUR", currency="USD")`. The `symbol+currency` kwarg approach silently fails. See also Bug #72.
24. **NSE stocks restricted to Indian residents (v3.92.0)**: SEBI restricts. Use NYSE ADRs instead (INFY, HDB, IBN, WIT). Verify exchange jurisdiction before adding international stocks.
25. **Buying power rejection not cached (v3.93.0)**: `create_order()` generic `except Exception` swallowed `IBKRInsufficientFundsError` → returned `None` → scanner retried every 5 min (262 errors/6h). Fix: propagate exception, cache in `entry_rejection_cache` (24h TTL). Rule: specific persistent-condition exceptions must propagate, never be swallowed by generic handlers.
26. **UTC timestamps in user-facing notifications (v3.100.7)**: `cooldown_until` and other timestamps stored as UTC must be converted to `Europe/Berlin` (CET/CEST) before display in Telegram messages. Raw UTC confuses users (e.g., "until 14:30" when local time is 15:30). Rule: all user-facing times go through `tz_convert("Europe/Berlin")` or equivalent.
27. **/daily GROSS P&L double-counting fees (v3.100.6)**: `Trade.pnl` is already GROSS (exit - entry) * shares. Subtracting fees again in `/daily` aggregation double-counts. Rule: when summing `Trade.pnl`, that IS the gross figure — subtract `Trade.fees` separately for NET, never adjust gross.
28. **Event loop crash on IB reconnect (v3.99.0)**: `_on_ib_reconnected()` called `qualifyContracts()` inside ib_async `connectedEvent` callback → "event loop already running" → 0 symbols qualified → bot dead until restart. Fix: deferred `_needs_requalify` flag, main loop qualifies outside event loop. Rule: NEVER call sync ib_async methods from event callbacks.
29. **qualifyContracts infinite hang on secdefil outage (v3.100.0)**: `ib_async.IB.RequestTimeout=0` (default, no timeout). When `secdefil` disconnected (Error 2157), each `reqContractDetails()` blocks forever. ~386 symbols = hours-long hang. Fix: `RequestTimeout=10` + `TimeoutError` catch. Rule: always set non-zero `RequestTimeout` on `ib_async.IB()` objects.
30. **Config vs TradingConfig (v3.104.0)**: `telegram_daemon._cfg` is `Config` (no `get_executor()`). Use `_cfg._raw.get("entry", {}).get(pname, {}).get("executor", "paper")` for executor lookup. Only `paper_trader_v4` has `TradingConfig`.
31. **IB equity = gross_position_value (v3.107.0)**: NOT `net_liquidation` (full account) or `abs(market_value)` (futures notional). `accountSummary().gross_position_value` is margin-aware. Also: when adding fields to heartbeat, verify ALL downstream readers pass them through. Also: `ib.portfolio()` contracts lack `exchange` field — set `SMART` (stocks) or `primaryExchange` (futures) before `placeOrder()` (Error 321).
32. **Test IPC file isolation (v3.108.0)**: Tests writing IPC files (e.g. `ib_close_requests.json`) must patch `PROJECT_ROOT` to `tmp_path`. Without isolation, phantom AAPL/NVDA close requests written during tests leak into production data directory and trigger real IB close orders.
33. **IB cash includes realized P&L (v3.108.0)**: `cash = 10K + realized - fees - open_position_cost`, NOT just `10K - open_position_cost`. Omitting realized P&L causes cash to go negative after profitable closes, blocking new entries incorrectly.
34. **IBExecutor.is_connected must delegate to connector (v3.109.0)**: `self._connector is not None` is always True — must call `connector.is_connected()` for real TCP socket check. Heartbeat inherits this property for status display.
35. **"Configured" vs "connected" gate (v3.109.0)**: IB column/portfolio must show when `ib_executor` exists in heartbeat (configured), not just when `connected: true`. Historical data (trades, P&L, win rate) doesn't need live connection. Same pattern existed in Telegram, dashboard API, and equity curve JS.
36. **EOD check must respect overnight flag (v3.110.0)**: `should_close_for_eod()` naive `t >= close_time` marks overnight markets (CME, FOREX, CBOT, etc.) as closed during active sessions. Must check `market_hours.overnight` and use `in_session = (t >= open_time) or (t < close_time)`. Any new time-of-day check must mirror `is_market_open()` logic.
37. **Persist state after each entry, not cycle end (v3.110.1)**: `save_state()` only at cycle end means entries are lost if process killed mid-scan. Watchdog kill after 4h hang → restart loads stale state → duplicate entries. Always `save_state()` immediately after each successful entry.
38. **IB heartbeat status must use shared module (v3.111.0)**: All code reading `heartbeat_v4.json` for IB status MUST use `check_ib_heartbeat()` from `src/utils/ib_status`. Never inline heartbeat parsing — duplicated logic caused 5 bugs (dashboard missing staleness check, telegram/dashboard/JS all divergent).
39. **IB connection drops during long scans (v3.112.0)**: `ensure_connected()` at cycle start doesn't survive 3-10 min Yahoo scan. Must re-verify connection before IB entry dispatch. Also: `is_operational` must check live socket (`connector.is_connected()`), not just object refs. Reconciler must emit `PAPER_ONLY` (not `CLOSE_PAPER`) for positions with `ib_execution is None` or `status == "FAILED"`.
40. **NaN in Position dataclass (v3.113.0)**: `Position.__post_init__` must `math.isnan()` guard `entry_price` and `shares`. IEEE 754 NaN bypasses all `<= 0` guards. Corrupt NaN propagates to equity, P&L, sizing.
41. **VIX penalty direction (v3.113.0)**: `apply_vix_score_penalty()` must dampen magnitude toward zero in BOTH directions. Subtracting from negative scores amplifies them. Test with positive AND negative inputs.
42. **Falsy checks on optional numerics (v3.113.0)**: `if x:` treats `0.0` as False. Use `if x is not None:` for price, stop_loss, target, trailing_stop, exit_price_override, risk_reward.
43. **is_operational over-gating (v3.114.1)**: `is_operational` checked `order_manager is not None` but enter()/exit() don't need it. Blocked all IB entries with live connection. Fix: only check connector + socket.
44. **IB direction inversion (v3.114.3)**: Unified scorer uses `STRONG_LONG`/`LONG`/`SHORT`/`STRONG_SHORT` but `_execute_entry()` matched exact `"long"`/`"buy"`. `"strong_long"` fell through to SELL. Fix: substring match `"long" in direction.lower()`. Always use paper position direction (`_pos.direction`) not raw signal direction.
45. **IB Inactive orders = success (v3.114.3)**: `Inactive`/`Cancelled` orders returned `success=True`. Fix: check status after `sleep()`, return `success=False` for rejection statuses.
46. **flatten_position Yahoo vs IB symbol (v3.114.4)**: `flatten_position()` receives Yahoo symbol (`ZC-FUT`, `GLEN.L`) but IB portfolio uses raw (`ZC`, `GLEN`). Only US stocks matched. Fix: `parse_symbol()` to convert before matching.
47. **_sync_ib_exit must be inside exit_position (v3.114.4)**: Was only called from `check_exits`. ROLL, SECTOR_MOVE, MANUAL_TELEGRAM exits skipped IB sync → orphan IB positions. Fix: call inside `exit_position()` for ALL exit paths.
48. **Trade.ib_execution not copied on exit (v3.114.4)**: `exit_position()` created Trade without `ib_execution`. IB equity calculation filtered by `t.get("ib_execution")` → all unified trades invisible. Fix: copy from Position to Trade.
49. **IB TCA slippage not tracked (v3.114.5)**: `_sync_ib_exit()` discarded IB fill price. Fix: store `exit_fill_price`/`exit_paper_price`/`exit_commission` in `ib_execution` dict. Entry stores `entry_paper_price`. Rule: persist all ExecutorResult fields for TCA.
50. **Trade() missing Position fields (v3.115.0)**: `exit_pipeline.py` created `Trade()` without `multiplier=position.multiplier` or `contract_month`. All trades defaulted to 1.0. Cascaded to wrong MFE/MAE $, overnight notional, slippage in all Telegram commands. Rule: always pass ALL derivative-specific fields when creating Trade from Position.
51. **IB avg_cost includes multiplier for futures (v3.115.0)**: IB `avg_cost` for futures = price x multiplier (e.g. M2K 2523 x 5 = 12646). Never use directly as entry price or position cost. Normalize: `real_price = avg_cost / registry.multiplier`.
52. **Forex score scale mismatch (v3.116.1-v3.116.2)**: Forex uses 0.5x `TECHNICAL_SCALE` so raw scores ~half of stocks. Quality thresholds AND `min_score` entry filter must both be scaled. Forgetting either blocks all forex entries (too-high min_score) or misclassifies quality. Rule: when adding asset-class-specific score scaling, update BOTH `_classify_quality()` in the scorer AND `FOREX_MIN_SCORE_SCALE` in `entry_filters.py`.
53. **CBOT grain wrong expiry rule (v3.117.1)**: ZW/ZC/ZS expiry = biz day before 15th (NOT last_business_day). Wrong expiry → wrong roll date → IB Error 201 near FND. Always verify futures expiry against exchange rulebook.
54. **Drawdown override feedback loop (v3.117.1)**: Override makes entry_pipeline return ok=True → caller clears override → re-halt. Don't clear overrides based on "ok" status; check underlying condition directly.
55. **IB entry failure silent (v3.117.1)**: `executor: both` IB rejection only logged WARNING, no Telegram. User finds discrepancy days later. Any dual-execution divergence MUST notify user immediately.
56. **IB disconnected heartbeat data loss (v3.117.6)**: `state_manager` overwrote last-known IB data with empty on fresh+disconnected write. `ib_status` only preserved data for stale/connected, not disconnected. When preserving data across connection states, handle ALL transitions (connected->stale AND connected->disconnected). Test all three states.
57. **Peak equity ratchet trap (v3.118.0)**: Drawdown must use initial_capital reference, not peak_equity. Realized equity = initial_capital + sum(closed trade P&L - fees). Unrealized P&L excluded. Peak equity ratchet causes profitable portfolios to hit -10% drawdown halt after a winning streak correction, even when still above initial capital.
58. **IB FAILED trades in IB P&L column (v3.118.6)**: `t.get("ib_execution")` is truthy for `{"status": "FAILED"}`. All IB trade collectors must add `and t["ib_execution"].get("status") != "FAILED"`. The heat check correctly used `status == "OPEN"` but P&L/trade counts didn't.
59. **CBOT grain wrong delivery cycle (v3.120.0)**: ZC/ZW/ZS had `expiry_cycle: monthly` but only deliver in specific months (grains: HKNUZ, soybeans: FHKNQUX). `get_front_month()` returned phantom months (e.g., April ZC) → IB Error 200. Always verify delivery months on exchange website when adding futures.
60. **IB GTC order timeout creates orphans (v3.124.0)**: `wait_for_fill()` abandoned GTC orders after 10s, but SNAP entries filled minutes later → untracked IB position. Fix: 4-phase verification (10s fast poll + 20s extended + `ib.positions()` check + cancel order + final verify). Never abandon a GTC order without cancelling AND verifying no position was created.
61. **/close SYM IB must convert Yahoo→IB symbol (v3.124.0)**: `/close FMG.AX IB` failed because heartbeat uses IB symbols (`FMG`). Apply `parse_symbol()` before matching. See also Bug #46 (same pattern in `flatten_position`).
62. **IB PreSubmitted status is not failure (v3.124.0)**: Orders submitted when market is closed enter `PreSubmitted` state. Treating as FAIL creates orphans when market opens and order fills. Return `QUEUED`, not `FAILED`. Only `Inactive`/`Cancelled` are true rejections. See also Bug #45 (inverse mistake).
63. **TSE 100-share board lot (v3.124.1)**: TSE requires 100-share board lots. Scanner must round .T shares to 100 min and skip if one lot exceeds max_position. IB executor pre-rejects <100 before `placeOrder()`. Pattern was in archived `entry_executor.py` but wasn't ported to `ib_executor.py`.
64. **IB close not retried after market-closed cancel (v3.125.0)**: `flatten_position()` cancels when market closed, close request consumed and never retried. Orphan ASX stuck 12+ days. Fix: auto re-queue as DEFERRED (max 5, 24h TTL). Reconciler auto-queues ORPHAN_IB for close. Dedup against existing requests.
65. **IB orphan lifecycle gaps (v3.126.0)**: Five combined issues caused orphan accumulation: (a) close retry only matched exact `"order cancelled"` string — other failures silently dropped; (b) deferred TTL expired before market open (no timestamp renewal); (c) `_sync_ib_exit` live-market failure created orphan without retry; (d) no runtime reconciliation (only at startup); (e) `_queue_ib_close_request` missing `retry_count`. Fix: retry ALL failures, renew TTL on re-queue, queue retry on exit failure, periodic reconciliation every 30min with ORPHAN_IB + CLOSE_PAPER handling.
66. **Main loop hang after TWS server reset (v3.128.0)**: TWS reset extends past 07:00 CET, `ensure_connected()` reconnects into unstable TWS, rapid 1100 cycling deadlocks main loop. Fix: 5-min cooldown after 1100, `isConnected()` guard in `modify_order()`/`_sync_ib_stop()` before `ib.sleep()`/`placeOrder()`. Rule: never reconnect immediately after 1100, always guard ib_async calls with isConnected().

---

## After Fixing Bugs / Adding Features

1. **CHANGELOG.md** — Add entry with semantic version
2. **BUG_PREVENTION.md** — If bug can recur, add pattern
3. **Config sync** — If config.yaml changed, update all 4 files (see Golden Rule #3)
4. **Trading_Bot_Workflow_Reference.md** — Update `docs/Trading_Bot_Workflow_Reference.md` if any trading logic, config values, portfolio behavior, or pipeline flow changed
