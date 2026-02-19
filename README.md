# Trading Bot v3.63.0

Paper trading bot with **5-portfolio comparison system** and IBKR + Yahoo hybrid data.

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Tests: 3227](https://img.shields.io/badge/tests-3227%20passing-brightgreen.svg)](CLAUDE.md)

---

## Features

- **V4 Portfolio System** - 5 portfolios (CON/HYBRID/SMART/CARVER/MAX) after 2026-01-22 reduction + MAX added 2026-01-27
- **HybridFetcher** - IBKR real-time primary + Yahoo fallback with exponential backoff
- **Alpha Decay Monitor** - Detect strategy degradation (30d vs 6m comparison)
- **Telegram Bot** - 12 commands for mobile monitoring (/status, /positions, /alpha, etc.)
- **Risk Management** - Correlation filter, signal-aware trailing, circuit breakers, regime detection
- **154 Validated Symbols** - US, European, Asian, Emerging stocks + Crypto + 11 CME Futures + 4 Forex + 10 CFD Indices
- **Cross-Asset Macro Scorer** - BHP+copper+VIX composite z-score for AUDUSD-FX
- **3,227 Tests** - 100% pass rate, ~78% coverage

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
| **HYBRID** | EXCELLENT/GOOD, score >= 40 | CARVER for stocks, SMART for crypto |
| **SMART** | EXCELLENT/GOOD, score > 45 | All CON + A1-A5 enhancements |
| **CARVER** | EXCELLENT/GOOD, score > 45 | ATR volatility targeting + Half-Kelly + Regime transitions |
| **MAX** | EXCELLENT/GOOD, score >= 40 | CPCV-optimized, 22 symbols, crypto-focused |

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

## Validated Symbols (79 Total)

| Category | Count | Examples |
|----------|-------|----------|
| US Stocks (5m) | 16 | BA, GE, MRNA, HUBS, TZA |
| Crypto (4H) | 12 | BTC-USD, ETH-USD, SOL-USD |
| European (4H) | 22 | BA.L, RIO.L, TEF.MC, ENEL.MI |
| Asian (1H) | 14 | 9984.T, D05.SI, 1810.HK |
| Emerging (1H) | 3 | GGAL.BA, BMA.BA, MTN.JO |

Full list: See [CLAUDE.md](CLAUDE.md#validated-symbols)

---

## Configuration

All parameters in `config.yaml`:

```yaml
positions:
  max_total: 10          # Max 10 positions per portfolio
  max_stocks: 9          # Max 9 stock positions
  max_crypto: 4          # Max 4 crypto positions
  max_position_pct: 0.20 # Max 20% per position

exit:
  breakeven_pct: 0.75    # Move stop to entry at +0.75%
  trailing_stop:
    stock: 2.0           # 2.0x ATR for stocks
    crypto: 1.5          # 1.5x ATR for crypto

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

## Testing

```bash
# Install dev dependencies first
pip install -r requirements-dev.txt

# Run all tests (1,632 tests)
pytest tests/ -v

# With coverage
pytest tests/ --cov=src --cov-report=html

# Linting
ruff check .

# Type checking
mypy src/
```

---

## Documentation

| Document | Description |
|----------|-------------|
| [ARCHITECTURE.md](ARCHITECTURE.md) | System architecture, data flow, modules |
| [CLAUDE.md](CLAUDE.md) | Complete guidelines, trading rules, config reference |
| [docs/CHANGELOG.md](docs/CHANGELOG.md) | Version history |
| [docs/TODO_EXHAUSTIVO_STATUS.md](docs/TODO_EXHAUSTIVO_STATUS.md) | Implementation status |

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

- **v3.38.0** (2026-02-07): V4 architecture, 5-portfolio system (CON/HYB/SMART/CARVER/MAX), IB Live V4
- **v3.0.0** (2026-01-13): V3 architecture, IBKR HybridFetcher, 4-portfolio system
- **v2.59.0** (2026-01-08): FASES 1-6 implementation
- **v2.57.0** (2026-01-07): Major cleanup - removed deprecated files

Full history in [docs/CHANGELOG.md](docs/CHANGELOG.md).
