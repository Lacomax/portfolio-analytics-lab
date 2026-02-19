# Trading Bot - Claude Code Guidelines

## Project Overview

Python trading bot for paper trading with 5 portfolio strategies.
**Paper Trading V4**: 5 portfolios (CON/HYBRID/SMART/CARVER/MAX) - **PRODUCTION VERSION**
**2026-02-05**: V3 archived to `archive/v3_deprecated_2026-02-05/`

**Documentation**:
- `TODO.md` - Backlog and next sprint priorities
- `ROADMAP.md` - Project roadmap and strategic goals
- `docs/CHANGELOG.md` - Complete update history
- `docs/portfolios.md` - Detailed portfolio strategies
- `docs/configuration.md` - Complete config.yaml reference
- `docs/data_sources.md` - IBKR + Yahoo setup guide
- `docs/TROUBLESHOOTING.md` - **Quick diagnostics + IB troubleshooting**
- `docs/BUG_PREVENTION.md` - **70 recurring bug patterns + PR checklist**
- `DASHBOARD_README.md` - Real-time web dashboard docs

---

## Quick Commands

```bash
# V4 PAPER TRADING (PRODUCTION)
python paper_trader_v4.py                      # Run V4 (auto mode, 5min scan)
python paper_trader_v4.py --status             # Portfolio status
python paper_trader_v4.py --reset              # Reset all portfolios

# IB LIVE V4 (3-layer stop protection stocks+futures, software stops spot crypto)
python ib_live_v4.py                           # Run CARVER (default)
python ib_live_v4.py --portfolio SMART         # Run specific portfolio
python ib_live_v4.py --status                  # Show status
python ib_live_v4.py --dry-run                 # Log decisions, no orders
python ib_live_v4.py --close-all               # Close all IB positions + reset
python ib_live_v4.py --reset                   # Reset state file only
python ib_live_v4.py --import-positions        # Import IB positions into state

# TELEGRAM / DAEMON / DASHBOARD
python telegram_daemon.py                      # Start Telegram bot
python daemon_watchdog.py                      # Auto-restart daemons
python daemon_watchdog.py --restart-all        # Restart all (after code changes)
python daemon_watchdog.py --kill-zombies       # Kill zombies (after battery loss)
python scripts/serve_dashboard.py               # Live HTML dashboard (http://localhost:8050)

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

# WINDOWS DAEMON MANAGEMENT
# Start: Start-Process python -ArgumentList 'paper_trader_v4.py' -WindowStyle Hidden
# Stop:  python daemon_watchdog.py --stop-all
```

---

## Five Portfolio Architecture

| Portfolio | Quality | Score | Key Feature |
|-----------|---------|-------|-------------|
| **CONSERVATIVE** | EXCELLENT/GOOD | > 45 | All defensive filters, no quantum |
| **HYBRID** | EXCELLENT/GOOD | >= 40 | CARVER (stocks) + SMART (crypto) |
| **SMART** | EXCELLENT/GOOD | > 45 | CON filters + A1-A5 enhancements |
| **CARVER** | EXCELLENT/GOOD | > 45 | ATR sizing + Half-Kelly + Regime |
| **MAX** | EXCELLENT/GOOD | >= 40 | CPCV-optimized, 22 symbols, crypto-focused |

**Shared features**: $10K capital, same fees, ATR trailing stops, correlation filter (0.70 stocks, 0.90 crypto), smart cooldown (3 losses > $3 = 30min pause), R:R >= 1.2. **Details**: `docs/portfolios.md`

---

## Trading Rules (Critical)

### Position Limits (Updated 2026-02-14)
- **Max total**: 10 positions per portfolio
- **Max stocks**: 9 (US: 2, International: 7)
- **Max crypto**: 4 (spot + crypto futures share same pool)
- **Max futures**: 4 (CME, separate pool)
- **Max forex**: 3 (major pairs, separate pool)
- **Max CFDs**: 3 (index CFDs, separate pool)
- **Per position**: Max 15% of equity, min $200 value

### Market Priority (Scanner Order)
1. **International** (European/Asian) - Best performer
2. **Leveraged ETFs** - Profitable
3. **Crypto** - By tier (BTC/ETH first)
4. **US stocks** - Evaluated last (worst performer)

### Exit Rules
- **Stop Loss**: 1.5-2.5x ATR (volatility-adaptive)
- **Breakeven**: +1.0% profit -> stop moves to entry
- **Trailing Stop**: 2.0x ATR (stocks), 1.5x ATR (crypto), 3.0x ATR (leveraged ETFs)
- **Tiered Trailing**: Tightens at +1.5% (1.0x ATR) and +3% (0.75x ATR)
- **Target**: 3x ATR from entry
- **Time Exit**: Crypto 24h, SMART stocks 48h
- **Signal-Aware** (HYBRID/SMART/CARVER): Re-evaluates signal before exit, max 2 resets

### Circuit Breakers
- Daily loss -2% / Weekly loss -5% / Max drawdown -10% -> Halt entries
- VIX > 35 / Portfolio heat > 6% -> No new entries

**Full config reference**: `docs/configuration.md`

---

## Key Files

| File | Purpose |
|------|---------|
| `paper_trader_v4.py` | V4: 5-portfolio trader (PRODUCTION) |
| `ib_live_v4.py` | IB Live V4: 3-layer stop protection |
| `telegram_daemon.py` | Telegram bot |
| `daemon_watchdog.py` | Daemon manager |
| `scripts/serve_dashboard.py` | Live HTML dashboard (F5 refresh, port 8050) |
| `config.yaml` | **Single source of truth** - all constants |
| `src/config/` | Config package (78 dataclasses + loader + validation) |
| `data/paper_trading_v4.json` | V4 portfolio state |
| `data/ib_live_v4.json` | IB Live V4 state |
| `data/v4_signals.json` | Real-time scanned signals |
| `data/v4_decisions.jsonl` | V4 decisions log |
| `data/validated_watchlist.json` | Validated symbols (154 total) |
| `data/telegram_sent.log` | Telegram message debug log |
| `src/ib_live/` | IB Live V4 extracted modules (11 modules) |
| `src/core/futures_registry.py` | Contract specs (11 futures + 4 forex + 10 CFDs) |
| `src/core/futures_roll.py` | Auto-roll logic (4 expiry rules) |
| `src/signals/macro_scorer.py` | Cross-asset macro scorer (AUDUSD-FX only, ±20) |
| `src/analytics/tca.py` | Transaction cost analysis |
| `src/risk/var_calculator.py` | VaR/CVaR calculator |
| `backtests/indicator_optimizer.py` | NSGA-II per-market indicator optimizer |
| `backtests/indicator_optimizer_config.py` | Param ranges, constraints, market groups |

**Config sync warning (FOUR files!)**: When adding fields to `config.yaml`, also update: (1) `src/config/dataclasses.py` dataclass defaults, (2) `src/config/loader.py` `.get()` fallback defaults, (3) `src/core/trading_config.py` frozen class defaults + `_from_raw_dict()`. See bug prevention #1 in `docs/BUG_PREVENTION.md`.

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
| `/pause` `/resume` | Kill switch |

**Signal Flags**: lowercase (c/h/s/k/m) = holding. `.` = passes checks. `-` = no signal. `!` = correlation. `€` = no cash. `*` = max positions. `#` = risk halt. `~` = cool/EOD.

---

## Signal Scoring

**Score Range**: -100 to +100. Entry Quality: EXCELLENT (>=60) > GOOD (>=40) > FAIR (>=20) > POOR (<20)
- `+40 to +100` = STRONG_LONG, `+15 to +39` = LONG, `-14 to +14` = NEUTRAL
- **AUDUSD-FX macro modifier**: ±20 additive (BHP+copper+VIX composite z-score). See `src/signals/macro_scorer.py`.

---

## P&L Calculation

| Field | Formula | Description |
|-------|---------|-------------|
| **Realized** | sum(exit - entry) * shares | GROSS from closed trades |
| **Unrealized** | sum(current - entry) * shares | GROSS from open positions |
| **Fees** | All entry + exit + estimated | ALL broker fees |
| **Total** | Realized + Unrealized - Fees | NET P&L |
| **Equity** | $10,000 + Total | Current equity |

---

## Environment Variables

```bash
TELEGRAM_BOT_TOKEN=your-token
TELEGRAM_CHAT_ID=your-chat-id
```

---

## Validated Symbols (154 Total)

US Stocks (38), Crypto (9), Crypto Futures (MET-FUT), CME Futures (M2K/MGC/MCL), Forex (EURUSD/GBPUSD/USDJPY/AUDUSD), CFD Indices (10), European (67: .L/.MC/.PA/.MI/.DE/.AS/.SW/.OL/.AT/.LS/.HE), Asian (20: .T/.SI/.HK/.NS/.AX/.TW), Emerging (3: .BA/.JO). **Full list**: `data/validated_watchlist.json`

---

## Quick Diagnostics

**Full troubleshooting guide**: `docs/TROUBLESHOOTING.md`

```bash
# Is it running?
python daemon_watchdog.py --status && cat data/heartbeat_v4.json

# Why no entries?
tail -20 data/v4_decisions.jsonl
grep '"type":"SKIP"' data/v4_decisions.jsonl | tail -5

# IB Live stop issues?
tail -100 logs/ib_live_v4.log | grep "ORPHAN\|PROTECT\|SYNC"

# Telegram debug (what was sent)?
tail -50 data/telegram_sent.log
```

---

## Recent Major Updates

**2026-02-19**: v3.61.0 — Cross-asset macro scorer for AUDUSD-FX: BHP+copper+VIX composite z-score (±20 modifier) integrated into UnifiedSignalScorer. 15-min TTL cache, graceful degradation. 17 new tests (42/42 passing).
**2026-02-19**: v3.59.4 — IB Live: EOD close+orphan race fix (#69, TIT.MI phantom), Yahoo batch filter (4,334 errors/day eliminated), partial exit int(), stop floor 2%→0.5% (#70, 9432.T R:R fix). 3,134 tests.
**2026-02-19**: v3.59.2 — IB Live: MiFID II tick size from IB tick tables, orphan recovery infinite loop fix, reconnect async flag. 3,134 tests.
**2026-02-18**: v3.60.0 — NSGA-II indicator optimizer: per-market signal param optimization (pymoo). 8 markets × 9 params × 3 objectives. UnifiedSignalScorer refactored to accept custom params + from_params() factory. Per-market scorer caching in all scanners. 3,118 tests.
**2026-02-18**: v3.59.1 — Dashboard: yf.download() thread-safety fix (sequential Ticker.history()), chart data→JSON tags, heatmap portfolio filter, signal multi-filters, removed redundant analytics charts. 3,016 tests.
**2026-02-18**: v3.59.0 — Telegram column compaction (5-6 char columns, merged /signals table, scan_markets config). Dashboard: multi-value filters, column sums, IB equity + equity curve fixes. OHLCV parquet cache with TTL. Watchlist: -7 untradeable futures. Backtest --skip-crypto. docs/workflow.md. 3,016 tests.

**Full history**: `docs/CHANGELOG.md`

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

**Required**: Dataclasses for DTOs, Factory methods (`TradingConfig.from_yaml()`), Dependency injection
**Prohibited**: God classes (>500 LOC), `sys.path.insert`, Generic `except Exception: pass`, Duplicate types

---

## Golden Rules (DO NOT VIOLATE)

1. **Read before Edit**: ALWAYS read a file before modifying it
2. **Test before Deploy**: ALWAYS `pytest tests/ -v` before commit
3. **Config sync**: Change in config.yaml -> update dataclass in src/config/dataclasses.py AND trading_config.py
4. **One Position class**: Only in src/core/types.py, nowhere else
5. **Pure core**: src/core/ must have NO I/O (network, filesystem, logging)
6. **Restart after changes**: `daemon_watchdog.py --restart-all`
7. **Session start: check git status**: At the START of every session, run `git status` and alert the user if there are uncommitted changes from prior sessions. Do NOT start new work until prior changes are committed or discarded.
8. **Commit ALL changed files**: Use `git add -A --ignore-errors` (NOT file-by-file) when committing, but ALWAYS exclude: `.env`, `data/*.json`, `data/*.log`, `logs/`. Review staged files with `git diff --cached --name-only` before committing.
9. **Pre-commit failure = fix immediately**: If `git commit` fails due to pre-commit hooks (ruff, ruff-format), either fix the lint issues OR use `--no-verify` with user permission. NEVER move on to other work leaving a failed commit behind.

---

## Bug Prevention (Condensed)

**Full 70-item guide + PR checklist**: `docs/BUG_PREVENTION.md`

**Top recurring patterns**:
1. **Config sync (FOUR files!)**: config.yaml + src/config/dataclasses.py + src/config/loader.py + src/core/trading_config.py
2. **Silent try/except**: Always log at minimum `logger.debug()` with exc_info
3. **DataFrame columns**: Case-insensitive access (`"close" if "close" in df else "Close"`)
4. **Currency conversion**: International stocks (.T/.L/.JO) return local currency prices
5. **IB orders are async**: ALWAYS `wait_for_fill()` before writing state (entry AND exit)
6. **IB fractional shares**: `int(shares)` for stocks/ETFs/futures (only crypto keeps decimals)
7. **Futures sizing**: Margin-based, NOT notional. `max_value / margin_per_contract`
8. **Watchlist keys**: New instrument type -> update loader + `/signals` grouping + watchlist JSON
9. **max_position_pct stored as 20.0**: Always divide by 100 when using as multiplier
10. **IB partial/full exit cash parity**: Margin instruments must return `margin_cost * shares + PnL`, not notional

---

## Best Practices

### Development Workflow
1. **Read before editing** - Always use Read tool before Edit/Write
2. **Config-driven** - All constants in `config.yaml`, never hardcode
3. **Test coverage** - 3,134 tests, maintain 100% pass rate
4. **Commit frequently** - Document changes in `docs/CHANGELOG.md`

### Documentation (When Fixing Bugs/Adding Features)
1. **CHANGELOG.md** - Add entry with semantic version
2. **BUG_PREVENTION.md** - If bug can recur, add pattern
3. **Config sync** - When adding to config.yaml, update dataclass
