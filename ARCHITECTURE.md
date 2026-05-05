# Trading Bot Architecture

**Last Updated**: 2026-05-05
**Architecture Grade**: A++ (verified by 18-agent audit + Deep Audit v8 + audit backlog closure v3.130.0)
**Version**: v3.139.0
**Tests**: 4,094+ passing (dev loop), 7 slow-deselected
**Type Checking**: ruff 0 (28 rule groups), mypy --strict 0, pyright strict 0
**Pre-commit**: 12 hooks | **CI/CD**: 4 jobs (ruff, mypy, pyright, pytest+coverage>=75% — recalibrated from 80% in v3.133.2; landed 75.12% on CI run 24762520697; COV-4 tracks 75 → 80 climb)

## System Overview

```
                                    +------------------+
                                    |   config.yaml    |
                                    |  (Single Source) |
                                    +--------+---------+
                                             |
              +------------------------------+------------------------------+
              |                              |                              |
              v                              v                              v
    +------------------+          +------------------+
    | paper_trader_v4  |          | telegram_daemon  |
    |   (5 portfolios) |          |   (monitoring)   |
    +--------+---------+          +--------+---------+
             |                             |
             +-----------------------------+
                                           |
                         +-----------------+-----------------+
                         |                                   |
                         v                                   v
              +------------------+                +------------------+
              |    src/core/     |                | src/market_data/ |
              | (Pure Logic)     |                | (HybridFetcher)  |
              | - types.py       |                | - Yahoo + IBKR   |
              | - entry_filters  |                +------------------+
              | - exit_engine    |
              | - position_sizer |
              +------------------+
                         |
         +---------------+---------------+
         |               |               |
         v               v               v
+-------------+  +-------------+  +-------------+
| src/signals |  | src/regime  |  |  src/risk   |
|   Scoring   |  |   Market    |  |   Circuit   |
| -100 to +100|  |   Regime    |  |   Breaker   |
+-------------+  +-------------+  +-------------+
```

---

## Component Descriptions

### Daemons (Root Directory)

| Daemon | Purpose | Portfolios | State File |
|--------|---------|------------|------------|
| `paper_trader_v4.py` | **PRIMARY** paper trader + unified executor | CON, HYBRID, SMART, CARVER, MAX | `data/paper_trading_v4.json` |
| `archive/ib_live_v4.py` | ARCHIVED (v3.108.0) — was deprecated v3.103.0 | — | `data/ib_live_v4.json` (legacy reads only) |
| `telegram_daemon.py` | Bot interface | N/A (monitoring) | N/A |
| `daemon_watchdog.py` | Process manager | N/A | `data/heartbeat_*.json` |

> **Note**: `ib_live_v4.py` was archived to `archive/` on v3.108.0. IB execution is now handled via the unified executor in `paper_trader_v4.py` (set `executor: both` per portfolio in config.yaml). V3 was archived (individual files in `archive/`).

### Core Modules (src/core/)

**Design Principle**: Pure functions with NO I/O (no network, filesystem, or logging).

| Module | Purpose |
|--------|---------|
| `types.py` | Canonical dataclasses: Position, Trade, PortfolioSnapshot, ExitDecision |
| `trading_config.py` | Frozen TradingConfig with factory methods |
| `entry_filters.py` | Entry decision logic per portfolio strategy |
| `exit_engine.py` | Exit logic: stops, trailing, breakeven, targets, time exits |
| `position_sizer.py` | Standard, SMART A5, and CARVER ATR+Kelly sizing |
| `kelly.py` | Half-Kelly fraction calculation |
| `commission.py` | Commission + spread + non-linear slippage model |
| `symbol_classifier.py` | Asset type classification (crypto, leveraged, regional) — deprecated |
| `symbol_registry.py` | Centralized symbol metadata (424 symbols, ~784 LOC) |
| `futures_registry.py` | Contract specs (45 futures + 39 forex + 10 CFDs) — deprecated, kept for generation script |
| `futures_roll.py` | Auto-roll logic (5 expiry rules incl. biz_day_before_15th) |
| `executor.py` | BaseExecutor protocol + ExecutorResult |
| `constants.py` | Shared constants (never duplicate locally) |

### Supporting Modules (src/)

| Module | Purpose | Used By |
|--------|---------|---------|
| `src/signals/` | UnifiedSignalScorer (-100 to +100) + macro_scorer | All traders |
| `src/market_data/` | HybridFetcher (Yahoo primary, IBKR fallback) | All traders |
| `src/regime/` | Market regime detection (VIX, breadth) | Entry filters |
| `src/risk/` | CircuitBreaker + VaR/CVaR calculator | All traders |
| `src/calendar/` | Trading hours, market holidays | All traders |
| `src/config/` | Config loader + 78 dataclass definitions | All modules |
| `src/utils/` | File I/O, notifications, retry, timeout wrapper | All modules |
| `src/analytics/` | Alpha decay detection (TCA inlined into unified executor since v3.103.0) | Backtests, Telegram |
| `src/paper_trading/` | V4 paper trading extracted modules (8 .py files) | paper_trader_v4.py |
| `src/ib_live/` | IB Live V4 extracted modules (6 .py files incl. ib_executor + reconciler + helpers + expiry_validator; remainder archived v3.129.0) | paper_trader_v4.py (unified executor) |
| `src/telegram/` | Telegram bot extracted modules (7 modules) | telegram_daemon.py |
| `scripts/dashboard_static/` | Dashboard static assets (app.js, index.html, style.css) | serve_dashboard.py |
| `scripts/serve_dashboard.py` | Dashboard server (port 8050, static + JSON API) | Browser |

---

## Data Flow

### Signal to Entry

```
Watchlist (416 active symbols)
        |
        v
+------------------+
| HybridFetcher    |  Fetch OHLCV data
| (Yahoo/IBKR)     |
+--------+---------+
         |
         v
+------------------+
| UnifiedScorer    |  Calculate signal score
| (-100 to +100)   |
+--------+---------+
         |
         v
+------------------+
| Entry Filters    |  Check: quality, R:R, regime, correlation
| (per portfolio)  |
+--------+---------+
         |
         v
+------------------+
| Position Sizer   |  Calculate shares based on equity, ATR, Kelly
+--------+---------+
         |
         v
+------------------+
| Execute Entry    |  Log to decisions, update state
+------------------+
```

### Position Management to Exit

```
Open Position
        |
        v
+------------------+
| Exit Engine      |  Check: stop loss, trailing, target, time exit
| (evaluate_exit)  |
+--------+---------+
         |
    +----+----+
    |         |
    v         v
 HOLD       EXIT
    |         |
    v         v
Update     Close Position
Stop       Calculate P&L
Levels     Log Trade
```

---

## Key Architectural Decisions

### 1. Single Source of Truth for Types

**Decision**: All Position/Trade/PortfolioSnapshot types MUST come from `src/core/types.py`.

**Rationale**: Before this, there were 40+ divergent Position definitions causing backtest/production mismatches. Changes now propagate everywhere automatically.

### 2. Pure Core, Impure Shell

**Decision**: `src/core/` contains pure functions with no I/O. Daemons handle all I/O.

**Rationale**: Enables deterministic testing of core logic. Backtests and production share identical decision code.

### 3. Config-Driven Constants

**Decision**: All constants live in `config.yaml`, never hardcoded.

**Rationale**: Enables parameter tuning without code changes. Supports different environments (dev/paper/live).

### 4. Portfolio Strategy Pattern

**Decision**: Each portfolio (CON, HYBRID, SMART, CARVER, MAX) has its own entry filter and sizing logic.

**Rationale**: Different strategies can be tested in parallel with same market conditions. Easy A/B comparison.

### 5. Hybrid Data Fetching

**Decision**: Yahoo Finance primary (free), IBKR fallback (real-time, requires subscription).

**Rationale**: Sufficient for swing trading (4H signals). Real-time data only needed for live execution.

---

## Module Dependency Diagram

```
                         +------------------+
                         |   config.yaml    |
                         +--------+---------+
                                  |
                         +--------v---------+
                         |   src/config/    |
                         | TradingConfig    |
                         +--------+---------+
                                  |
          +-----------------------+-----------------------+
          |                       |                       |
          v                       v                       v
+------------------+    +------------------+    +------------------+
|   src/core/      |    | src/market_data/ |    |   src/regime/    |
| types, filters,  |    | HybridFetcher    |    | MarketRegime     |
| exit, sizing     |    +------------------+    +------------------+
+--------+---------+              |                       |
         |                        |                       |
         +------------------------+-----------------------+
                                  |
                         +--------v---------+
                         |   src/signals/   |
                         | UnifiedScorer    |
                         +--------+---------+
                                  |
          +-----------------------+-----------------------+
          |                       |                       |
          v                       v                       v
+------------------+    +------------------+
| paper_trader_v4  |    | telegram_daemon  |
| (5 portfolios)   |    +------------------+
+------------------+
          |
          v
+------------------+
|   src/risk/      |
| CircuitBreaker   |
+------------------+
```

### Import Rules

```python
# CORRECT - Package imports after pip install -e .
from src.core import Position, Trade, PortfolioSnapshot
from src.signals.unified_scorer import UnifiedSignalScorer

# WRONG - Never use sys.path manipulation
import sys
sys.path.insert(0, ...)  # PROHIBITED
```

---

## Data Files

### State Files (data/)

| File | Purpose | Persistence |
|------|---------|-------------|
| `paper_trading_v4.json` | V4 portfolio state (5 portfolios: CON, HYB, SMART, CARVER, MAX) — legacy dual-write shadow post-v3.135.0 cutover; `data/trading.db` is now authoritative | FileLock protected |
| `ib_live_v4.json` | IB Live V4 state (legacy reads only) | FileLock protected |
| `data/state/signals/v4.json` | Cached signal scan results (v3.133.0 migration) | Refreshed every 5 min |
| `v4_decisions.jsonl` | Decision audit log (ENTER/SKIP/EXIT) | Append-only, rotated |
| `validated_watchlist.json` | 424 validated tradeable symbols (421 active) | Weekly refresh |
| `symbol_registry.json` | Centralized symbol metadata (424 symbols, all fields) | Regenerated on change |
| `data/state/heartbeat/paper_v4.json` | Daemon health check (v3.133.0 migration; also `telegram.json`, `dashboard.json`) | Updated every cycle |
| `data/state/breakers/circuit_breaker_state.json` | Risk limits state (v3.133.0 migration) | Per circuit breaker |
| `data/state/pause/` | Per-portfolio pause + drawdown overrides (v3.133.0 migration) | FileLock protected |
| `data/state/cache/sector.json` | Sector regime TTL cache (v3.133.0 migration) | TTL 10 min |
| `data/state/ipc_queue/` | Telegram IPC queues — `close_paper.json`, `close_ib.json`, `pending.json` (v3.133.0 migration) | FileLock protected |

### Databases

| File | Purpose | Engine |
|------|---------|--------|
| `data/trading.db` | V4-DB: authoritative trade store (positions, trades, snapshots, decisions, signals, breaker_events — v3.135.0+) | SQLite + WAL |
| `data/market_data.db` | OHLCV cache | SQLite + WAL |

### Logs (logs/)

| File | Purpose | Rotation |
|------|---------|----------|
| `paper_trader_v4.log` | V4 trading activity | RotatingFileHandler (10MB, 5 backups) |
| `telegram_daemon.log` | Bot interactions | RotatingFileHandler |
| `ib_live_v4.log` | IB Live V4 execution logs | RotatingFileHandler (10MB, 5 backups) |

---

## Portfolio Strategies

| Portfolio | Entry Filter | Sizing | Key Feature |
|-----------|--------------|--------|-------------|
| **CONSERVATIVE** | Score > 45, quality GOOD+ | Standard (15% max) | All defensive filters |
| **HYBRID** | SMART entries (A3 volume, static R:R) | CARVER ATR+Kelly+Regime | Best of both |
| **SMART** | Score > 45 + A1-A5 enhancements | A5 volume-weighted | Partial exits at +1.5% |
| **CARVER** | Score > 45 + regime check | ATR + Half-Kelly | Volatility targeting |
| **MAX** | CPCV-optimized params | CPCV sizing | Per-asset-class parameters |

---

## Circuit Breakers

| Trigger | Threshold | Action |
|---------|-----------|--------|
| Daily Loss | -3% | Halt new entries |
| Weekly Loss | -5% | Halt new entries |
| Max Drawdown | -10% | Halt indefinitely |
| VIX Panic | > 35 | No new entries |
| Portfolio Heat | > 6% | No new entries |

---

## External Dependencies

### Required for Production

- `numpy`, `pandas` - Data processing
- `yfinance` - Yahoo Finance data
- `python-telegram-bot` - Telegram interface
- `filelock` - Safe state persistence
- `pyyaml` - Config parsing

### Required for IBKR (optional)

- `ib_async` - Interactive Brokers API

---

## Key Principles

1. **Reliability**: FileLocks for state, circuit breakers for risk
2. **Maintainability**: Single types, config-driven, pure core
3. **Observability**: Decision logs, heartbeats, Telegram monitoring
4. **Testability**: 4,094+ tests passing (dev-loop), 7 slow-deselected, strict type checking (ruff 28 rules, mypy --strict, pyright strict)

---

## Architecture Improvements (2026-02-06)

### Type Consolidation
- **Before**: 40+ duplicate Position/Trade definitions across backtests
- **After**: Single source of truth in `src/core/types.py`
- **Renamed conflicts**: IBPosition, MonitoredPosition, ERTrade, SweepTrade, SignalBacktestTrade

### Code Organization
- Archived 40+ orphan modules to `archive/src_unused_2026-02-05/`
- Archived V3 paper trader (individual files in `archive/`)
- Consolidated regime detectors (kept MarketRegimeDetector, archived RegimeDetector)

### Dependency Injection (V4)
```python
PaperTraderV4(
    config=...,
    logger_instance=...,
    data_fetcher=...,
    price_fetcher=...,
    regime_detector=...,
    sector_regime=...,
    calendar=...,
    circuit_breaker=...
)
```

### Test Coverage
- Added 354 new tests (circuit_breaker, drawdown_protector, market_hours, position_validator, utils_validation)
- Risk modules now at 95%+ coverage

### God File Decomposition (DONE)
- `paper_trader_v4.py`: 4,100 -> 961 LOC, extracted to `src/paper_trading/` (6 modules)
- `telegram_daemon.py`: 5,100 -> 2,098 LOC, extracted to `src/telegram/` (7 modules)
- `ib_live_v4.py`: 4,003 -> 1,155 LOC, extracted to `src/ib_live/` (15 modules)
- `src/config.py`: 2,747 LOC -> `src/config/` package (6 modules)

### Code Quality (v3.79.0)
- **Pre-commit hooks**: 12 checks (ruff check+format, trailing-whitespace, end-of-file, check-yaml, check-json, large-files, merge-conflicts, private-key, mypy strict, pyright strict, pytest)
- **CI/CD**: GitHub Actions with 4 jobs (ruff, mypy --strict, pyright strict, pytest+coverage>=75% — recalibrated from 80% in v3.133.2; single source = `pyproject.toml`)
- **Ruff**: 28 rule groups, line-length 100, target py3.11
- **Mypy**: strict=true for full project (100 source files clean)
- **Pyright**: strict mode, 0 errors

---

*Last Updated: 2026-04-21*
*Architecture Grade: A++*
