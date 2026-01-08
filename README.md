# Trading Bot v2.59.0

Autonomous trading bot with Claude AI integration via MCP (Model Context Protocol).
Supports paper trading, IB Gateway, 7 validated strategies, and 36 MCP tools.

[![Python 3.8+](https://img.shields.io/badge/python-3.8+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

---

## Features

- **Autonomous Trading** with Claude Opus 4.5 via MCP
- **7 Validated Strategies** (SuperTrend, MACD Triple, Ichimoku, ADX, RSI-Bollinger, Linda Raschke, Gap)
- **Paper Trading** with realistic commission/slippage models
- **IB Gateway Integration** for real-time data
- **Telegram Bot** for mobile monitoring (/status, /positions, /pnl)
- **Risk Management** with circuit breakers, trailing stops, drawdown protection
- **Trade Memory** with vector search for similar historical setups

---

## Quick Start

### 1. Installation

```bash
git clone https://github.com/Lacomax/tradebot.git
cd tradebot
pip install -r requirements.txt
```

### 2. Configure Environment

```bash
cp .env.example .env
# Edit .env with your API keys:
# - ANTHROPIC_API_KEY (required for autonomous mode)
# - TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID (optional)
```

### 3. Start Paper Trading

```bash
# Start signal scanner daemon (24/7, $0 cost)
python cli/trader.py daemon --profile 24_7 &

# Start paper trader (auto-executes signals)
python paper_trader.py --auto
```

### 4. Monitor via Telegram

```bash
python telegram_daemon.py
```

Commands: `/status`, `/positions`, `/pnl`, `/trades`, `/signals`

---

## CLI Tools

| Command | Purpose |
|---------|---------|
| `python cli/scan.py SPY AAPL` | Scan for signals |
| `python cli/trader.py daemon` | 24/7 signal scanner |
| `python cli/trade.py check AAPL long` | Pre-trade validation |
| `python cli/status.py` | System status |
| `python cli/portfolio.py` | Portfolio management |
| `python cli/report.py --daily` | Performance reports |
| `python paper_trader.py --auto` | Paper trading |
| `python review_signals.py --actionable` | Review signals |

Full reference: `python cli/all_tools.py`

---

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                   USER INTERFACES                    │
│   CLI Tools  │  Paper Trader  │  Telegram  │  MCP   │
└──────────────────────┬──────────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────────┐
│              SIGNAL GENERATION                       │
│  UnifiedSignalScorer  │  Strategy Ensemble (7)      │
└──────────────────────┬──────────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────────┐
│              RISK MANAGEMENT                         │
│  Position Validator  │  Drawdown Protector          │
│  Trailing Stops      │  Circuit Breakers            │
└──────────────────────┬──────────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────────┐
│              EXECUTION                               │
│  Paper Portfolio  │  IB Gateway  │  Commission/Slip │
└─────────────────────────────────────────────────────┘
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for details.

---

## Validated Symbols

**16 US Stocks (5m)** + **16 Crypto (4H)** validated after realistic transaction costs.

Top performers:

| Symbol | Category | Alpha | Win Rate |
|--------|----------|-------|----------|
| LAZR | Lidar | +114.84% | 66.2% |
| QUBT | Quantum | +63.22% | 75.1% |
| IONQ | Quantum | +53.72% | 74.6% |
| ATOM-USD | Crypto | - | 80% |

**Full list:** See [CLAUDE.md](CLAUDE.md#validated-symbols)

---

## Configuration

### Trading Parameters (config/trading_config.yaml)

```yaml
max_position_pct: 20    # Max 20% per position
max_positions: 5        # Max 5 concurrent (max 3 stocks OR max 3 crypto)
stop_loss_pct: 8        # -8% stop loss
target_gain_pct: 12     # +12% target
max_daily_loss_pct: 5   # Circuit breaker at -5%
```

### Environment Variables

```bash
# Required for autonomous mode
ANTHROPIC_API_KEY=sk-...

# Optional - Telegram
TELEGRAM_BOT_TOKEN=123456:ABC...
TELEGRAM_CHAT_ID=000000000

# Optional - IB Gateway
IB_HOST=127.0.0.1
IB_PORT=7497  # 7497=paper, 7496=live
```

---

## Testing

```bash
# Run all tests
python -m pytest tests/ -v

# With coverage
python -m pytest tests/ --cov=src --cov-report=html
```

---

## Documentation

| Document | Description |
|----------|-------------|
| [ARCHITECTURE.md](ARCHITECTURE.md) | System architecture and data flow |
| [CLAUDE.md](CLAUDE.md) | Complete guidelines, MCP tools, trading rules |
| `python cli/all_tools.py` | CLI tools reference |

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

- **v2.59.0** (2026-01-08): FASES 1-6 implementation, documentation consolidation
- **v2.58.0** (2026-01-07): V1 vs V2 comparison, Telegram V2 commands
- **v2.57.0** (2026-01-07): Major cleanup - removed 104 deprecated files, consolidated CLI
- **v2.56.0**: Trading infrastructure & workflow tools
- **v2.55.0**: Signal optimization & risk management

Full history in [docs/CHANGELOG.md](docs/CHANGELOG.md).
