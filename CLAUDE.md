# Trading Bot - Claude Code Guidelines

## Project Overview

Python trading bot for paper trading with 5 portfolio strategies.
**Paper Trading V4**: 5 portfolios (CON/HYBRID/SMART/CARVER/MAX) - **PRODUCTION VERSION**

**Documentation**:
- `TODO.md` - Backlog and next sprint priorities
- `ROADMAP.md` - Project roadmap and strategic goals
- `docs/CHANGELOG.md` - Complete update history
- `docs/portfolios.md` - Detailed portfolio strategies
- `docs/configuration.md` - Complete config.yaml reference
- `docs/data_sources.md` - IBKR + Yahoo setup guide
- `docs/TROUBLESHOOTING.md` - **Quick diagnostics + IB troubleshooting**
- `docs/BUG_PREVENTION.md` - **219+ recurring bug patterns + PR checklist**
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
C:\IBC\Restart.bat                           # Restart TWS (manual; bot can also send RESTART via port 7462)
C:\IBC\ReconnectData.bat                     # Reconnect market data
# IBC config: %USERPROFILE%\Documents\IBC\config.ini
# TWS Offline installed: C:\Jts\1037\ (self-updating C:\Jts\ NOT used by IBC)
# Restart schedule (v3.137.0): AutoRestartTime= BLANK (token re-login broken on paper accounts — IbcAlpha/IBC #345).
#   Daily ColdRestartTime=10:00 (full credentials, no 2FA on paper accounts).
#   Bot supervisor sends RESTART to IBC CommandServer (port 7462) when disconnect > 5 min outside reset window.
# 2FA required: live accounts only (paper accounts skip 2FA after power loss)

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
- **Min profit/fee ratio**: `min_profit_fee_ratio: 10.0` — expected target profit must be >= 10x round-trip commission (v3.141.0: was 3.0, which blocked zero entries — only 11% of trades reach the 3xATR target the gate assumes)
- **Commission viability**: `commission_threshold_pct: 0.70` — round-trip commission must be <= 0.70% of position value (v3.141.0: was 1.5, which passed every EU entry; EU RT is ~1.02% → EU stocks now blocked by design)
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
| `src/utils/ibc_command.py` | **IBC CommandServer client** — `restart_ibc()` over loopback port 7462 (v3.137.0) |
| `src/utils/system_probe.py` | **TWS/network diagnostic probe** — `probe_summary()` + `categorize_failure()` (PROCESS_CRASH/API_NOT_READY/UPLINK_LOSS/OK) (v3.140.0) |
| `src/utils/tws_log_reader.py` | **TWS + IBC log tail on disconnect** — `tail_disconnect_context()` reads `C:\Jts\launcher.log` + latest `C:\IBC\Logs\IBC-*.txt` (v3.140.0) |
| `src/utils/ib_baseline.py` | **First-observed NLV anchor** — StateStore `ib/baseline`, used by `/status` IB column + dashboard for `Tot_IB = NLV_now - baseline` (v3.140.1) |
| `src/utils/pause_manager.py` | **Per-portfolio pause state** (StateStore `pause/` namespace — v3.133.0) |
| `daemon_watchdog.py` | Daemon manager |
| `scripts/serve_dashboard.py` | Dashboard server (static + JSON API, port 8050) |
| `scripts/dashboard_static/index.html` | Static HTML shell (client-side rendering) |
| `scripts/dashboard_static/app.js` | Client-side dashboard renderer (~1,850 LOC) |
| `config.yaml` | **Single source of truth** - all constants |
| `src/config/` | Config package (78 dataclasses + loader + validation) |
| `data/trading.db` | **V4-DB: authoritative trade database** (positions, trades, snapshots, decisions, signals, breaker_events — DB-authoritative since v3.135.0 cutover) |
| `data/paper_trading_v4.json` | V4 portfolio state (legacy dual-write shadow post-v3.135.0 cutover; will be archived in Phase 3) |
| `scripts/cutover_v4db.py` | DB cutover tool (`--dry-run` / `--apply` / `--verify` / `--migrate-breakers`) |
| `scripts/backup_trading_db.py` | Hot SQLite backup via `sqlite3.Connection.backup()` + gzip + retention |
| `src/telegram/_db_helpers.py` | Shared DB helpers for Telegram handlers (`get_trading_db`, `trade_row_to_dict`, `signal_row_to_dict`) |
| `src/persistence/trading_db/` | TradingDB subpackage (8 repos + facade + ReconcileService + migrations — v3.134.0) |
| `data/ib_live_v4.json` | IB Live V4 state (DEPRECATED -- legacy reads only) |
| `data/state/signals/v4.json` | Real-time scanned signals (migrated from `data/v4_signals.json` in v3.133.0) |
| `data/state/heartbeat/` | Per-daemon heartbeats (`paper_v4.json`, `telegram.json`, `dashboard.json`) — migrated from `data/heartbeat_*.json` in v3.133.0 |
| `data/state/pause/` | Per-portfolio pause + drawdown overrides (migrated in v3.133.0) |
| `data/state/breakers/` | Circuit breaker state (migrated from `data/circuit_breaker_state.json` in v3.133.0) |
| `data/state/cache/sector.json` | Sector regime TTL cache (migrated in v3.133.0) |
| `data/state/ipc_queue/` | Telegram IPC: `close_paper.json`, `close_ib.json`, `pending.json` (migrated in v3.133.0) |
| `data/v4_decisions.jsonl` | V4 decisions log (append-only — NOT migrated to StateStore) |
| `src/persistence/store.py` | **StateStore**: namespace-partitioned JSON state + schema versioning + atomic RMW |
| `src/signals/indicator_pipeline.py` | **IndicatorPipeline**: extracted from UnifiedSignalScorer (Task #7, v3.133.0) |
| `data/validated_watchlist.json` | Validated symbols (424 total, 421 active) |
| `data/symbol_registry.json` | **Centralized symbol metadata** (424 symbols, 421 active) |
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

**Config sync warning (2 files since v3.132.5)**: When adding fields to `config.yaml`, also update `src/config/dataclasses.py` (canonical frozen DTOs). `src/config/loader.py` bridges YAML → DTO automatically; `src/core/trading_config.py` re-imports. See Golden Rule #3 + bug prevention #1 in `docs/BUG_PREVENTION.md`.

**Deleting a config section (v3.140.10 lesson)**: When a section is REMOVED from `config.yaml` (or renamed during a cutover), also delete the literal section name from the `expected_sections` set in `src/config/loader.py` (~line 180-216). Orphan entries cause permanent `Missing config sections (using defaults): {...}` warnings in daemon stderr — silent but cumulative. See bug prevention #219.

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

## Validated Symbols (424 Total, 421 Active)

US Stocks (110+4 ADRs), Crypto (9), Crypto Futures (MET-FUT), Futures (43 active: CME/NYMEX/COMEX/CBOT/CFE/ICEEU/NYBOT; 42 in watchlist after ZT-FUT/ZF-FUT deactivation, excluding MET-FUT), Forex (39 pairs: majors/crosses/exotics), CFD Indices (10), UCITS ETFs (11: .L/.DE), European, Asian, Emerging. v3.85.0: 21 removed (Nordic/Korean). v3.92.0: 11 removed (10 .NS India + 6861.T), 4 India ADRs added (INFY/HDB/IBN/WIT). v3.130.0: ZT-FUT/ZF-FUT deactivated (ATR too low for R:R validation). Inactive: ALPHA.AT, ZT-FUT, ZF-FUT. **Full list**: `data/validated_watchlist.json` (421 active in registry, 8 crypto + 39 forex excluded from paper trader scan)

---

## Quick Diagnostics

**Full troubleshooting guide**: `docs/TROUBLESHOOTING.md`

```bash
# Is it running?
python daemon_watchdog.py --status && cat data/state/heartbeat/paper_v4.json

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

**2026-07-03**: v3.141.0 — Tier-1 strategy recalibration from loss post-mortem. Autopsy of 892 trades (2026-04-15→05-27, all 5 portfolios negative, -$8,133 total, $4,229 fees): (1) `commission_threshold_pct` 1.5→0.70 — EU round-trip ~1.02% on the $2K estimation basis meant the gate passed every structurally unviable EU entry (EU pool -$5,116 net); EU stocks now blocked by design. (2) `min_profit_fee_ratio` 3.0→10.0 — gate benchmarks the 3xATR target but only 11% of trades exit at TARGET; at 3.0 it blocked zero entries. (3) Breakeven arming: `breakeven_buffer_multiplier` 1.2→1.0 + CARVER european `breakeven_pct` 1.0→0.5 — losers' median MFE +0.80% sat just under the inflated trigger (145 losers reached +0.5-1.0% then took the full stop). NOT shipped (owner decision pending): `max_risk_at_stop_pct` 5.0→2.0 (would de facto disable all non-MET futures incl MES-FUT +$1,407); Tier-2 code fixes (forming-bar drop in scanner, auto-blacklist resurrection, Friday entry gate, backtest EOD/fill honesty) tracked in the post-mortem plan.
**2026-05-18**: v3.140.0 — IB observability + cold-start retry (#217). New `src/utils/system_probe.py` (probe_summary returns `tws_pid=N, port_7497=open, net=ok` + `categorize_failure` → PROCESS_CRASH/API_NOT_READY/UPLINK_LOSS/OK/UNKNOWN). New `src/utils/tws_log_reader.py` tails `C:\Jts\launcher.log` + latest `C:\IBC\Logs\IBC-*.txt` on disconnect. `_connect_ib_with_backoff` logs probe at start + abandonment; `IBKRConnector._on_error` distinguishes TWS-crash vs broker-uplink-loss on Error 1100 (rate-limited 30 s). `PaperTraderV4._maybe_retry_ib_init` retries `_init_ib_connection` every 10 cycles when `_ib_executor is None` — closes the 2026-05-15 ~7h paper-only outage pattern documented in `feedback_ibc_supervisor_startup_gap`. Heartbeat enriched: `last_disconnect_at`, `last_reconnect_at`, `disconnects_24h`, `downtime_today_s`, `tws_process_alive`, `tws_pid`, `port_open`, `disabled_since`.
**2026-05-18**: v3.140.1–9 — IB display coherence cluster (#218 + iterative tightening). v3.140.1 ships `src/utils/ib_baseline.py` (StateStore `ib/baseline` persists first-observed NLV) and fixes 3 currency-naive `unrealized_pnl` sums in `src/telegram/commands_basic.py` (multiply by per-position `fx_rate` from heartbeat); `/status` now computes `Tot_IB = NLV_now - baseline` so `Eq = initial + Tot` holds. v3.140.2 wires `baseline_nlv` into `scripts/serve_dashboard.py`. v3.140.3 fixes `fmtMoney` to emit `-` prefix on negatives in `app.js`. v3.140.4–7 iterate the IB equity curve, settling on **Option B**: walk = CARVER snapshot shape + cumulative `(real_IB_commission − paper_estimator)` fee-delta + cumulative missed-trade-pnl (paper-executed, IB-skipped). v3.140.8 ports the Option B formula into Telegram `/status` so card values match the dashboard. v3.140.9 fixes a `"total_pnl"` → `"total"` key typo (`_calc_portfolio_stats` returns `"total"`, no `_pnl` suffix).
**Latest bug-prevention rules**: #219 (deprecated config section left in `expected_sections` floods daemon stderr — when DELETING a YAML section, also remove it from the validator set in `src/config/loader.py`). #218 (multi-currency sums + phantom baselines in IB-aware displays — FX-normalise per row, anchor broker-NLV columns to a baseline so `Eq = initial + Tot` holds). #217 (cold-start IB init must periodic-retry — one-shot is wrong for any silently-degrading resource). #216 (state-tracking invariants must exclude non-event-sourced portfolios). #215 (scanner must drop unsizeable signals at source). #214 (hard-kill respawn — env strip AND DEVNULL stdio must be paired).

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

`src/calendar`, `src/config`, `src/core`, `src/ib_live`, `src/market_data`, `src/regime`, `src/risk`, `src/signals`, `src/utils`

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
**Prohibited**: Mixed-concern modules (enums + DTOs + logic all in one file — see `archive/findings/LOC_AUDIT_2026-04-17.md`), `sys.path.insert`, Generic `except Exception: pass`, Duplicate types
**Soft signal**: Files > 1,000 LOC should be reviewed for cohesion; decompose only when distinct concerns coexist (not size alone)

---

## Code quality standards

All checks enforced by `.pre-commit-config.yaml` + `.github/workflows/ci.yml`:

| Tool | Config | Status |
|------|--------|--------|
| **ruff** | 40+ rule groups in `pyproject.toml [tool.ruff.lint]` with justified ignore list — do NOT migrate to `select = ["ALL"]` without a team decision | `ruff check src/ cli/ scripts/` must exit clean |
| **mypy** | `strict = true` + `warn_return_any`, `disallow_any_generics`, `disallow_untyped_defs`, `disallow_untyped_calls`, `disallow_incomplete_defs`, `check_untyped_defs`, `no_implicit_optional`, `warn_redundant_casts`, `warn_unused_ignores`, `warn_no_return` | `mypy src/ --strict` must report 0 errors |
| **pyright** | strict mode on `src/` | `pyright src/` must report 0 errors |
| **pytest** | `-m "not slow" -n auto` by default | `pytest -q` must pass; CI gate = 75% (`pyproject.toml fail_under = 75` — single source) |

**Type safety guidance**: prefer `Protocol` over `Any` for duck-typed arguments. See `CircuitBreakerConfigLike` (src/risk/circuit_breaker.py) and `SignalLike` (src/persistence/signal_store.py) as examples.

**Archive policy**: `archive/` is excluded from pre-commit (top-level `exclude: "^archive/"`). Pre-unification modules stay there as-is — never edit them unless resurrecting.

See `CONTRIBUTING.md` for local setup + PR checklist.

---

## Golden Rules (DO NOT VIOLATE)

1. **Read before Edit**: ALWAYS read a file before modifying it
2. **Test before Deploy**: ALWAYS `pytest tests/ -v` before commit
3. **Config sync (2 files)**: Change in `config.yaml` → update `src/config/dataclasses.py` (canonical frozen DTOs). `src/config/loader.py` bridges YAML → DTO. `src/core/trading_config.py` just re-imports (v3.132.5: 4-file sync deuda pagada en Phase 1c cleanup).
4. **One Position class**: Only in src/core/types.py, nowhere else
5. **Pure core**: src/core/ must have NO I/O (network, filesystem, logging)
6. **Restart after changes**: `daemon_watchdog.py --restart-all`
7. **Session start: check git status**: At the START of every session, run `git status` and alert the user if there are uncommitted changes from prior sessions. Do NOT start new work until prior changes are committed or discarded.
8. **Commit ALL changed files**: Use `git add -A --ignore-errors` (NOT file-by-file) when committing, but ALWAYS exclude: `.env`, `data/*.json`, `data/*.log`, `logs/`. Review staged files with `git diff --cached --name-only` before committing.
9. **Format before staging**: Run `ruff format <files>` BEFORE `git add`. The pre-commit hook uses `--check` (verify-only) so it won't auto-fix. If commit fails due to pre-commit hooks, fix the issue and re-commit. NEVER move on to other work leaving a failed commit behind.

---

## Bug Prevention (Top 15 — full guide in `docs/BUG_PREVENTION.md`)

1. **Config sync (2 files)**: config.yaml + src/config/dataclasses.py. Loader bridges; trading_config re-imports (v3.132.5).
2. **Silent try/except**: Always log at minimum `logger.debug()` with exc_info
3. **NaN price guards**: `math.isnan(price)` before position creation — IEEE 754 makes `NaN <= 0` return False
4. **Fail-close, not fail-open**: Entry filter exceptions must REJECT (return False), never silently pass
5. **TOCTOU on state files**: Read-then-write must be under a SINGLE FileLock acquisition
6. **IB orders are async**: ALWAYS `wait_for_fill()` before writing state (entry AND exit)
7. **Falsy checks on optional numerics**: `if x:` treats `0.0` as False — use `if x is not None:` for prices/stops/targets
8. **Cent-quoted futures multiplier**: ZC/ZW/ZS/CT/KC/SB/HE/LE — registry multiplier = point_value (contract_size ÷ 100), NOT raw size
9. **IB symbol vs Yahoo symbol**: `flatten_position()` / `/close SYM IB` must convert Yahoo→IB via `parse_symbol()` before matching
10. **Test IPC file isolation**: Tests writing IPC files must patch `PROJECT_ROOT` to `tmp_path` — phantom entries leak into production
11. **IB heartbeat status via shared module**: ALL heartbeat readers MUST use `check_ib_heartbeat()` from `src/utils/ib_status`
12. **EOD check must respect overnight flag**: `is_market_open()` logic for overnight markets (CME/FOREX/CBOT) — never use naive `t >= close_time`
13. **Peak equity ratchet trap**: Drawdown uses `initial_capital` reference, NOT peak_equity. Excludes unrealized P&L
14. **IB close request dedup**: Queue + re-queue paths must dedup by symbol to prevent unbounded growth (#190)
15. **Error 1102 must cancel Bug #66 cooldown** (#210, v3.137.1): When TWS recovers, `_on_error` must clear `_last_error_1100_time` + `_needs_reconnect`, otherwise `ensure_connected()` keeps blocking and the main loop emits phantom DISCONNECTED Telegrams. Notification gating must use a state-tracker (`_ib_last_notified_state`), not `is_connected` — status flags don't flip during a 1100/1102 flap (#211).

---

## After Fixing Bugs / Adding Features

1. **CHANGELOG.md** — Add entry with semantic version
2. **BUG_PREVENTION.md** — If bug can recur, add pattern. **If the pattern reaches 2+ occurrences, next fix is BLOCKED until `docs/templates/post_mortem.md` is filled with the architectural root cause and a canonical one-site fix.** See CONTRIBUTING.md "Recurring-bug post-mortem rule".
3. **Config sync** — If config.yaml changed, update all 4 files (see Golden Rule #3). **Note**: the config trinity is slated for consolidation (#1 in 2026-04-19 critique) — the 4-file sync is technical debt, not a permanent contract.
4. **Trading_Bot_Workflow_Reference.md** — Update `docs/Trading_Bot_Workflow_Reference.md` if any trading logic, config values, portfolio behavior, or pipeline flow changed

---

## Process Rules (2026-04-19) — audit moratorium + PR net-negative

Following the critical review of 2026-04-19, two process rules are now in force:

1. **Audit moratorium**: `findings/` is closed to new entries. Previous 37 audits moved to `archive/findings/`. No new `AGENT_0X.md`, `AUDIT_YYYY-MM-DD.md`, or phase-report markdowns. If you run a review, the output is a refactor PR, not a document. See `findings/README.md`.
2. **PR net-negative**: until `src_LOC:test_LOC` drops from 1.7:1 to 1:1 by **elimination** (not by adding tests), every maintenance PR must delete more LOC than it adds. New-feature PRs exempt but still delete-first for the code they touch.

Lift conditions and full policy in `CONTRIBUTING.md`.

<!-- Contexto importado de claude.ai -->
@claude-web/PROYECTO.md
