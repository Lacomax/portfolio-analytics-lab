# Trading Bot Architecture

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
    +------------------+          +------------------+          +------------------+
    | paper_trader_v3  |          | telegram_daemon  |          |  dashboard_app   |
    |   (4 portfolios) |          |   (monitoring)   |          |   (Streamlit)    |
    +--------+---------+          +--------+---------+          +--------+---------+
             |                             |                             |
             +-----------------------------+-----------------------------+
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
| `paper_trader_v3.py` | Main paper trader | CON, HYBRID, SMART, CARVER | `data/paper_trading_v3.json` |
| `paper_trader_v4.py` | Extended trader | + MAX (CPCV-optimized) | `data/paper_trading_v4.json` |
| `paper_trader_ib_live.py` | IB bracket orders | Independent | `data/paper_trading_ib_live.json` |
| `telegram_daemon.py` | Bot interface | N/A (monitoring) | N/A |
| `daemon_watchdog.py` | Process manager | N/A | `data/heartbeat_*.json` |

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
| `symbol_classifier.py` | Asset type classification (crypto, leveraged, regional) |

### Supporting Modules (src/)

| Module | Purpose | Used By |
|--------|---------|---------|
| `src/signals/` | UnifiedSignalScorer (-100 to +100) | All traders |
| `src/market_data/` | HybridFetcher (Yahoo primary, IBKR fallback) | All traders |
| `src/regime/` | Market regime detection (VIX, breadth) | Entry filters |
| `src/risk/` | CircuitBreaker (daily/weekly loss limits) | All traders |
| `src/calendar/` | Trading hours, market holidays | All traders |
| `src/config/` | Config loader + dataclass definitions | All modules |
| `src/utils/` | File I/O, notifications, retry logic | All modules |
| `src/dashboard/` | Streamlit data loaders | dashboard_app.py |

---

## Data Flow

### Signal to Entry

```
Watchlist (58 symbols)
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
+------------------+    +------------------+    +------------------+
| paper_trader_v3  |    | telegram_daemon  |    | dashboard_app    |
+------------------+    +------------------+    +------------------+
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
| `paper_trading_v3.json` | V3 portfolio state (positions, equity, trades) | FileLock protected |
| `paper_trading_v4.json` | V4 portfolio state (5 portfolios) | FileLock protected |
| `paper_trading_ib_live.json` | IB Live state | FileLock protected |
| `v3_signals.json` | Cached signal scan results | Refreshed every 5 min |
| `v3_decisions.jsonl` | Decision audit log (ENTER/SKIP/EXIT) | Append-only, rotated |
| `validated_watchlist.json` | 58 validated tradeable symbols | Weekly refresh |
| `heartbeat_v3.json` | Daemon health check | Updated every cycle |
| `circuit_breaker_state.json` | Risk limits state | Per circuit breaker |

### Databases

| File | Purpose | Engine |
|------|---------|--------|
| `data/market_data.db` | OHLCV cache | SQLite + WAL |

### Logs (logs/)

| File | Purpose | Rotation |
|------|---------|----------|
| `paper_trader_v3.log` | V3 trading activity | Configured |
| `paper_trader_v4.log` | V4 trading activity | Configured |
| `telegram_daemon.log` | Bot interactions | Configured |
| `paper_trader_ib_live.log` | IB execution logs | Needs rotation |

---

## Portfolio Strategies

| Portfolio | Entry Filter | Sizing | Key Feature |
|-----------|--------------|--------|-------------|
| **CONSERVATIVE** | Score > 40, quality GOOD+ | Standard (20% max) | All defensive filters |
| **HYBRID** | CARVER (stocks) + SMART (crypto) | Per asset type | Best of both |
| **SMART** | Score > 40 + A1-A5 enhancements | A5 volume-weighted | Partial exits at +1.5% |
| **CARVER** | Score > 40 + regime check | ATR + Half-Kelly | Volatility targeting |
| **MAX** | CPCV-optimized params | CPCV sizing | 22 symbols, crypto-focused |

---

## Circuit Breakers

| Trigger | Threshold | Action |
|---------|-----------|--------|
| Daily Loss | -2% | Halt new entries |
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

### Required for Dashboard

- `streamlit` - Web UI
- `plotly` - Interactive charts

### Required for IBKR (optional)

- `ib_insync` - Interactive Brokers API

---

## Key Principles

1. **Reliability**: FileLocks for state, circuit breakers for risk
2. **Maintainability**: Single types, config-driven, pure core
3. **Observability**: Decision logs, heartbeats, Telegram monitoring
4. **Testability**: 3,882 tests, 99.74% pass rate

---

*Last Updated: 2026-01-31*
*Architecture Score: 6.6/10 (see findings/ARCHITECTURE_REVIEW_20260130.md)*
