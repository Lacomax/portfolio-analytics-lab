# Trading Bot v3.140.9

Paper trading bot with **5-portfolio comparison system** and IBKR + Yahoo hybrid data.

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Tests: 4100+](https://img.shields.io/badge/tests-4100%2B%20passing-brightgreen.svg)](CLAUDE.md)

---

## Features

- **V4 Portfolio System** - 5 portfolios (CON/HYBRID/SMART/CARVER/MAX) after 2026-01-22 reduction + MAX added 2026-01-27
- **HybridFetcher** - IBKR real-time primary + Yahoo fallback with exponential backoff
- **Alpha Decay Monitor** - Detect strategy degradation (30d vs 6m comparison)
- **Telegram Bot** - 15 commands for mobile monitoring (/status, /positions, /signals, etc.)
- **Risk Management** - Correlation filter, signal-aware trailing, circuit breakers, regime detection
- **424 Validated Symbols** - US, European, Asian, Emerging stocks + Crypto + 42 Futures + 39 Forex + 10 CFD Indices + 11 UCITS ETFs
- **Unified Executor** - Paper + IB execution via `executor: paper | ib | both` per portfolio (v3.103.0)
- **Cross-Asset Macro Scorer** - BHP+copper+VIX composite z-score for AUDUSD-FX
- **Pre-commit Hooks** - 12 checks (ruff, mypy strict, pyright strict, pytest, formatting)
- **SQLite Trade Database** - `data/trading.db` authoritative since v3.135.0 (DB cutover 2026-04-27); legacy JSON dual-write shadow preserved for Phase 3 removal
- **CI/CD Pipeline** - 4 jobs (ruff, mypy --strict, pyright strict, pytest+coverage>=75%; single source = `pyproject.toml`)
- **4,100+ Tests** - 100% pass rate (4,100+ dev-loop + 7 slow-deselected; + 26 Hypothesis property invariants; v3.140.0 added 32 system_probe + tws_log_reader tests, v3.140.1 added 7 ib_baseline tests), **75.12% coverage** (gate = 75, COV-4 tracks climb to 80), strict type checking (ruff 0, mypy 0, pyright 0)

---

## Quick Start

### 1. Installation

```bash
git clone https://github.com/Lacomax/tradebot.git
cd tradebot

# Production only (running the bot)
pip install -r requirements.txt

# Development (includes testing and linting tools)
pip install -r requirements.txt
pip install -r requirements-dev.txt
```

### 2. Configure Environment

```bash
cp .env.example .env
# Edit .env with your API keys:
# - TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID (for notifications)
```

### 3. Start V4 Paper Trading

```bash
# Start V4 paper trader (5 portfolios: CON/HYB/SMART/CARVER/MAX, 5min intervals)
python paper_trader_v4.py

# Or with custom settings
python paper_trader_v4.py --capital 20000 --interval 60

# Check status
python paper_trader_v4.py --status
```

### 4. Monitor via Telegram

```bash
python telegram_daemon.py
```

Commands: `/status`, `/positions`, `/trades`, `/signals`, `/regime`, `/sectors`, `/analytics`

### 5. Auto-Restart with Watchdog

```bash
# Start watchdog (auto-restarts crashed daemons)
python daemon_watchdog.py

# Or manage manually
python daemon_watchdog.py --restart-all
```

---

## V4 Portfolio System

V4 runs **five portfolios simultaneously** to compare different trading strategies:

| Portfolio | Entry Criteria | Key Features |
|-----------|----------------|--------------|
| **CONSERVATIVE** | EXCELLENT/GOOD, score > 45 | Regime + Calendar + Sector limits + No Quantum |
| **HYBRID** | EXCELLENT/GOOD, score >= 45 | SMART entries (A3 volume) + CARVER sizing (ATR+Kelly+Regime) |
| **SMART** | EXCELLENT/GOOD, score > 45 | All CON + A1-A5 enhancements |
| **CARVER** | EXCELLENT/GOOD, score > 45 | ATR volatility targeting + Half-Kelly + Regime transitions |
| **MAX** | EXCELLENT/GOOD, score >= 40 (stock) / >= 45 (crypto) | CPCV-optimized, per-asset-class parameters |

*Note: AGGRESSIVE and REDDIT portfolios were eliminated 2026-01-22 based on performance analysis. MAX portfolio added 2026-01-27.*

All portfolios:
- Start with $10,000 capital
- Use same fee calculations (commission + spread + slippage)
- Share ATR-based trailing stops
- Have correlation filter (0.70 stocks, 0.90 crypto)

---

## Data Sources (IBKR + Yahoo)

The HybridFetcher automatically selects the best data source:

| Source | Priority | Delay | Cost |
|--------|----------|-------|------|
| **IBKR** | Primary | Real-time | ~$10/mo subscriptions |
| **Yahoo** | Fallback | 15min stocks, real-time crypto | Free |

Supported markets: US, LSE, European (SMART), Hong Kong, Singapore, Japan, India, Crypto (PAXOS + ZEROHASH)

```yaml
# config.yaml
data_source:
  primary: "auto"           # auto, ibkr, or yahoo
  ibkr:
    host: "127.0.0.1"
    port: 4002              # IB Gateway Paper
    client_id: 1
```

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     USER INTERFACES                          │
│      CLI Tools   │   Paper Trader V4   │   Telegram         │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│                     DATA LAYER                               │
│  HybridFetcher: IBKR (Primary) + Yahoo (Fallback)           │
│  Rate Limiting: 30/min Yahoo, 50/sec IBKR                   │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│                  SIGNAL GENERATION                           │
│  UnifiedSignalScorer  │  7-Strategy Ensemble                │
│  Efficiency Ratio     │  Regime Detection                   │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│                  RISK MANAGEMENT                             │
│  Correlation Filter (B1)  │  Cooling Period (B2)            │
│  Trailing Stops           │  Circuit Breakers               │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│                  EXECUTION (5 Portfolios)                    │
│  CONSERVATIVE │ HYBRID │ SMART │ CARVER │ MAX                │
└─────────────────────────────────────────────────────────────┘
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for detailed documentation.

---

## CLI Tools

| Command | Purpose |
|---------|---------|
| `python paper_trader_v4.py` | V4 paper trading (5 portfolios) |
| `python paper_trader_v4.py --status` | Portfolio status |
| `python paper_trader_v4.py --reset` | Reset all portfolios |
| `python telegram_daemon.py` | Telegram bot |
| `python daemon_watchdog.py` | Auto-restart daemons |
| `python cli/scan.py simple` | Quick signal scan |
| `python cli/status.py --full` | System status |

---

## Validated Symbols (424 Total, 421 Active)

| Category | Count | Examples |
|----------|-------|----------|
| US Stocks | 110+4 ADRs | BA, GE, MRNA, HUBS, INFY |
| Crypto | 9 | BTC-USD, ETH-USD, SOL-USD |
| European | 154 | BA.L, RIO.L, TEF.MC, ENEL.MI |
| Asian | 73 | 9984.T, D05.SI, 1810.HK |
| Emerging | 3 | GGAL.BA, BMA.BA, MTN.JO |
| Futures | 42 active (44 total, ZT/ZF-FUT deactivated v3.130.0) | MES, MNQ, MCL, MGC |
| Forex | 39 | EURUSD, GBPUSD, USDJPY |
| CFD Indices | 10 | IBUS500, IBDE40, IBJP225 |
| UCITS ETFs | 11 | VUSA.L, EQQQ.DE |

Full list: `data/validated_watchlist.json` and `data/symbol_registry.json`

---

## Configuration

All parameters in `config.yaml`:

```yaml
positions:
  max_total: 12          # Max 12 positions per portfolio
  max_stocks: 9          # Max 9 stock positions
  max_crypto: 0          # Max 0 crypto (EU IB: no spot crypto)
  max_position_pct: 0.20 # Max 20% per position

exit:
  breakeven_pct: 1.0     # Move stop to entry at +1.0%
  trailing_stop:
    stock: 2.0           # 2.0x ATR for stocks
    crypto: 2.0          # 2.0x ATR for crypto

risk:
  daily_loss_limit_pct: -3.0
  emergency_drawdown_pct: 10.0
```

### Environment Variables

```bash
TELEGRAM_BOT_TOKEN=123456:ABC...
TELEGRAM_CHAT_ID=000000000
```

---

## Testing & Code Quality

```bash
# Install dev dependencies first
pip install -r requirements-dev.txt

# Dev loop (~4,050 tests, ~50s, skips @pytest.mark.slow)
pytest

# Full suite including slow tests (4,057 total)
pytest -m ""

# Parallel execution
pytest -m "" -n auto

# With coverage (75% gate enforced — single source of truth: pyproject.toml [tool.coverage.report])
pytest --cov=src --cov-report=html

# Linting (28 rule groups)
ruff check .

# Type checking (strict mode, full project)
mypy --strict src/
pyright src/

# Pre-commit hooks (12 checks: ruff, mypy, pyright, pytest, formatting)
pre-commit run --all-files
```

---

## Documentation

| Document | Description |
|----------|-------------|
| [ARCHITECTURE.md](ARCHITECTURE.md) | System architecture, data flow, modules |
| [CLAUDE.md](CLAUDE.md) | Complete guidelines, trading rules, config reference |
| [docs/CHANGELOG.md](docs/CHANGELOG.md) | Version history |
| [TODO.md](TODO.md) | Backlog and sprint priorities |
| [ROADMAP.md](ROADMAP.md) | Project roadmap and strategic goals |
| [docs/portfolios.md](docs/portfolios.md) | Detailed portfolio strategies |
| [docs/configuration.md](docs/configuration.md) | Complete config.yaml reference |
| [docs/BUG_PREVENTION.md](docs/BUG_PREVENTION.md) | 218+ recurring bug patterns (latest: #218 multi-currency sums + phantom baselines in IB-aware displays; #217 cold-start IB init must periodic-retry; #216 state-tracking invariants must exclude non-event-sourced portfolios; #215 scanner must drop unsizeable signals at source — see CHANGELOG for full release map) |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Quick diagnostics |

---

## Risk Warning

**DISCLAIMER:**
- Trading involves significant risk of loss
- Past performance does not guarantee future results
- Only trade with money you can afford to lose
- This software is for educational purposes
- Always test thoroughly before live trading

---

## License

MIT License - See [LICENSE](LICENSE) for details.

---

## Version History

- **v3.140.0–v3.140.9** (2026-05-18): IB observability + display coherence cluster. v3.140.0 ships `src/utils/system_probe.py` + `src/utils/tws_log_reader.py` + cold-start retry (`_maybe_retry_ib_init`); heartbeat enriched with `last_disconnect_at`, `disconnects_24h`, `downtime_today_s`, `tws_process_alive`, `tws_pid`, `port_open`, `disabled_since` (Bug #217 — closes the 2026-05-15 ~7h paper-only outage pattern). v3.140.1 adds `src/utils/ib_baseline.py` (StateStore-persisted first-observed NLV) + FX-correct IB unrealized sums in `/status` (Bug #218). v3.140.2 wires `baseline_nlv` into the dashboard. v3.140.3 fixes `fmtMoney` sign on negatives. v3.140.4–7 settle the IB equity-curve methodology on Option B (CARVER snapshot shape + cumulative fee-delta + cumulative missed-trade-pnl offsets). v3.140.8 brings the Telegram `/status` IB column under the same Option B formula. v3.140.9 fixes a `"total_pnl"` → `"total"` key typo so /status matches dashboard exactly.
- **v3.139.0** (2026-05-05): V4-DB Phase 3a-1 — caller migrations (PR-A1 / PR #62). New `src/paper_trading/_legacy_adapters.py` (3 helpers: `portfolio_to_legacy_dict`, `portfolios_to_legacy_state`, `load_legacy_state_via_sm`); 5 JSON readers (cli/status, cli/stats, Telegram /status /positions /close paper, Dashboard /api/data) migrated to `state_manager.load_state` (DB-first via TradingDB facade). JSON dual-write still active — PR-A2 (dual-write removal, gated 7-day stable) is the next step. Net +86 LOC offset by stack-net negative (PR-A2 ~-50, PR-A3 ~-450). 4,094 dev-loop / ~4,097 total tests.
- **v3.137.1** (2026-05-03): IB 1102 cooldown + notification fix (PR #58). Production incident 06:21-06:29 UTC sent three false "IB DISCONNECTED" Telegrams during a 1100→1102 flap with no matching RECONNECTED. `_on_error` clears `_last_error_1100_time` and `_needs_reconnect` on Error 1102; `ensure_connected()` short-circuits when cooldown is active but heartbeat round-trip succeeds; new `_ib_last_notified_state` state-tracker + pure helper `_ib_connection_transition()` replace the (was_connected, now_connected) status comparison. New Bug patterns #210, #211. ~12 new tests, 4,089 total.
- **v3.137.0** (2026-05-02): IBC supervisor recovery (PR #57). New `src/utils/ibc_command.py` (`restart_ibc()` over IBC CommandServer port 7462), `IBKRConnector.disconnect_duration_s` property, main loop `_maybe_restart_ibc_via_command_server()` fires when disconnect ≥ 5 min outside the 06:55-07:20 UTC IBKR reset window with a 30-min anti-spam cooldown. Reset-window block restored (supersedes the v3.135.2 disable — backoff alone could not recover from a TWS-level UI block). IBC config: `AutoRestartTime=` blank (paper-account token re-login broken — IbcAlpha/IBC #345); daily `ColdRestartTime=10:00`. New Bug pattern #209. ~20 new tests, 4,077 total.
- **v3.136.0** (2026-04-30): Post-cutover stabilization cluster (4 PRs). PR #53: three sub-bugs unified (calendar EOD fallback, trail-stops on stale ticks, queue dedup mixing Yahoo+IB) — IB orphans root-caused, 17 new tests. PR #54: per-portfolio `daily_loss_limit_overrides` (HYBRID/CARVER/MAX → -5.0%, others -3.0%) so CARVER-sized swings stop tripping the SMART-calibrated cap, 5 new tests. PR #55: real IB commissions on Trade record when `ib_execution` available; estimator stays for decision time + accumulator stays paper for cash consistency, 4 new tests + 1 updated. PR #56: `MARKET_HOLIDAYS_2026` table covering 12 markets — URGENT for Friday 2026-05-01 Labour Day across EU, 3 new tests. New Bug patterns #205-#208. 4,050 dev-loop / 4,057 total tests.
- **v3.135.2** (2026-04-29): cbot_grain auto-roll fix (Bug #4 from stabilization day, PR #46) — `roll_days` 15→25 for ZC-FUT/ZW-FUT/ZS-FUT covers IB's first-notice-day liquidation window (~5-7 days before first notice). IB nightly pause (04-07 CET API disconnect) DISABLED — connector-side cooldowns (10-min backoff + 5-min Error 1100) handle the TWS reset window. New Bug pattern #203. 6 new tests.
- **v3.135.1** (2026-04-28): V4-DB stabilization day — 5 latent bugs fixed (PRs #39/#41/#42/#43/#44) after cutover activated the DB path in production. Bugs: IB cold-start race (#198), PositionRow nullable coercion (#199), main() DB wiring gap (#200), event-source aggregate-only write (#201), JSON shadow trades wipe from cutover migration gap (#202). 2 data-loss incidents recovered from auto-backup. Phase 3a T+7 reset to 2026-04-28. ~21 new tests.
- **v3.135.0** (2026-04-24): V4-DB Phase 2 — paper_trader_v4, Telegram, dashboard, CLI now read/write `data/trading.db`. Cutover script (`scripts/cutover_v4db.py`) + hot backup (`scripts/backup_trading_db.py`) + daily watchdog hook at 02:00. Bug #194 structurally fixed (`_validate_portfolio_integrity` raises `ValueError` instead of silently clipping cash). Telegram `_db_helpers.py` extracted (PR #36). ~130 new tests.
- **v3.134.0** (2026-04-23): V4-DB Phase 1 — `src/persistence/trading_db/` subpackage landed (8 repos + TradingDB facade + ReconcileService + Hypothesis property tests). No daemon wiring yet.
- **v3.133.2** (2026-04-22): Coverage sprint Fase 3 CLOSED (+110 tests). CI gate recalibrated 80 → 75. Coverage landed at **75.12%**. Bug #194 diagnostic added (true fix landed in v3.135.0).
- **v3.133.1** (2026-04-21): TSE lot_size fix (bug #193 — IB error 461 on Japan stocks, 18 TSEJ symbols). Coverage sprint Fase 1+2 (+306 tests). StateStore atomic-write 3-retry on Windows WinError 5.
- **v3.133.0** (2026-04-20): StateStore migrations — 6 of 7 namespaces under `data/state/`. Signal-scorer decomposition (IndicatorPipeline). +26 Hypothesis property tests.
- **v3.132.x** (2026-04-19): Config trinity Phase 1a-1c closed (4-file sync → 2), AssetClass polymorphic enum, −1,086 LOC parity tests replaced by property invariants
- **v3.130.0** (2026-04-17): Audit cleanup complete — 64/64 findings fixed, IB executor hot-path guards, NaN/falsy data-path hardening
- **v3.128.0** (2026-04-16): Fix main loop hang during TWS server reset — 5-min cooldown after Error 1100, `isConnected()` guards
- **v3.127.0** (2026-04-14): HYBRID redesign — SMART entries (A3 volume) + CARVER sizing (ATR+Kelly+Regime), unified path
- **v3.118.0** (2026-03-15): Drawdown circuit breaker uses realized equity from initial_capital (not peak equity)
- **v3.116.0** (2026-03-09): Per-portfolio kill switches — emergency halt isolates one portfolio via `/pause`/`/resume`
- **v3.103.0** (2026-03-02): Unified Executor Architecture — paper_trader_v4 is sole decision engine, IB via `executor: both`
- **v3.92.0** (2026-02-25): NSE stocks removed (SEBI restriction), 4 India ADRs added (INFY/HDB/IBN/WIT)
- **v3.85.0** (2026-02-23): Symbol registry unification — `data/symbol_registry.json` single source of truth (424 symbols)
- **v3.81.0** (2026-02-22): Security Audit — 96 fixes (10 HIGH), NaN guards, TOCTOU, fail-close
- **v3.79.0** (2026-02-21): Full strict linting (ruff 28 rules, mypy strict, pyright strict)

Full history in [docs/CHANGELOG.md](docs/CHANGELOG.md).
