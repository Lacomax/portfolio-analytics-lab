# Trading Bot v3.118.6

Paper trading bot with **5-portfolio comparison system** and IBKR + Yahoo hybrid data.

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Tests: 3779](https://img.shields.io/badge/tests-3779%20passing-brightgreen.svg)](CLAUDE.md)

---

## Features

- **V4 Portfolio System** - 5 portfolios (CON/HYBRID/SMART/CARVER/MAX) after 2026-01-22 reduction + MAX added 2026-01-27
- **HybridFetcher** - IBKR real-time primary + Yahoo fallback with exponential backoff
- **Alpha Decay Monitor** - Detect strategy degradation (30d vs 6m comparison)
- **Telegram Bot** - 15 commands for mobile monitoring (/status, /positions, /signals, etc.)
- **Risk Management** - Correlation filter, signal-aware trailing, circuit breakers, regime detection
- **424 Validated Symbols** - US, European, Asian, Emerging stocks + Crypto + 44 Futures + 39 Forex + 10 CFD Indices + 11 UCITS ETFs
- **Unified Executor** - Paper + IB execution via `executor: paper | ib | both` per portfolio (v3.103.0)
- **Cross-Asset Macro Scorer** - BHP+copper+VIX composite z-score for AUDUSD-FX
- **Pre-commit Hooks** - 12 checks (ruff, mypy strict, pyright strict, pytest, formatting)
- **CI/CD Pipeline** - 4 jobs (ruff, mypy --strict, pyright strict, pytest+coverage>=75%)
- **3,779 Tests** - 100% pass rate, ~78% coverage, strict type checking (ruff 0, mypy 0, pyright 0)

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

## Validated Symbols (424 Total, 416 Active)

| Category | Count | Examples |
|----------|-------|----------|
| US Stocks | 110+4 ADRs | BA, GE, MRNA, HUBS, INFY |
| Crypto | 9 | BTC-USD, ETH-USD, SOL-USD |
| European | 154 | BA.L, RIO.L, TEF.MC, ENEL.MI |
| Asian | 73 | 9984.T, D05.SI, 1810.HK |
| Emerging | 3 | GGAL.BA, BMA.BA, MTN.JO |
| Futures | 44 | MES, MNQ, MCL, MGC |
| Forex | 39 | EURUSD, GBPUSD, USDJPY |
| CFD Indices | 10 | IBUS500, IBDE40, IBJP225 |
| UCITS ETFs | 11 | VUSA.L, EQQQ.DE |

Full list: `data/validated_watchlist.json` and `data/symbol_registry.json`

---

## Configuration

All parameters in `config.yaml`:

```yaml
positions:
  max_total: 10          # Max 10 positions per portfolio
  max_stocks: 9          # Max 9 stock positions
  max_crypto: 0          # Max 0 crypto (EU IB: no spot crypto)
  max_position_pct: 0.15 # Max 15% per position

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

# Dev loop (3,779 tests, ~98s, skips @pytest.mark.slow)
pytest

# Full suite including slow tests
pytest -m ""

# Parallel execution
pytest -m "" -n auto

# With coverage (75% minimum enforced)
pytest --cov=src --cov-report=html --cov-fail-under=75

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
| [docs/BUG_PREVENTION.md](docs/BUG_PREVENTION.md) | 162 recurring bug patterns |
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

- **v3.118.6** (2026-03-18): IB FAILED entries excluded from IB P&L column
- **v3.118.5** (2026-03-17): IB fill price normalization + /slippage corrupted data filter + 6 IB execution fixes
- **v3.118.2** (2026-03-16): IB exit defers when market closed + /status unifies IB+paper symbols
- **v3.118.0** (2026-03-15): Drawdown circuit breaker uses realized equity from initial_capital
- **v3.117.5** (2026-03-10): IB always visible — show last-known data when stale
- **v3.116.0** (2026-03-09): Per-portfolio kill switches — emergency halt isolates one portfolio
- **v3.115.0** (2026-03-09): IB display parity — 6 bug fixes across all Telegram commands
- **v3.103.0** (2026-03-02): Unified Executor Architecture — paper_trader_v4 is sole decision engine
- **v3.81.0** (2026-02-22): Security Audit — 96 fixes (10 HIGH), NaN guards, TOCTOU, fail-close
- **v3.79.0** (2026-02-21): Full strict linting (ruff 28 rules, mypy strict, pyright strict, 3,411 tests)
- **v3.38.0** (2026-02-07): V4 architecture, 5-portfolio system, IB Live V4

Full history in [docs/CHANGELOG.md](docs/CHANGELOG.md).
