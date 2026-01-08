# Trading Bot Architecture

## Overview

Python trading bot with autonomous Claude AI integration via MCP (Model Context Protocol).
Two paper trading systems: **V1** (daemon-based) and **V2** (integrated with advanced features).

**Version:** 2.59.0
**Python:** 3.8+
**License:** MIT

---

## V1 vs V2 Paper Trading Systems

| Feature | V1 (trader_daemon + paper_trader) | V2 (paper_trader_v2) |
|---------|-----------------------------------|----------------------|
| **Architecture** | Separate daemon + executor | Single integrated system |
| **Signal Source** | trader_daemon.py signals | Built-in UnifiedSignalScorer |
| **State File** | paper_trading.db (SQLite) | paper_trading_v2.json |
| **Entry Filters** | Any LONG/SHORT | EXCELLENT/GOOD quality only |
| **Market Regime** | No | BULL/BEAR/SIDEWAYS filter |
| **Sentiment** | No | Fear & Greed Index |
| **Calendar** | Basic | FOMC, CPI, NFP filters |
| **Sector Limits** | No | Max 2 quantum, max 2/sector |
| **Dynamic Costs** | Fixed 0.05% | Dynamic spread/slippage |
| **Trailing Stops** | Fixed 3% | ATR-based (1.5x-2.5x) |
| **Kill Switch** | No | File-based (STOP_TRADING) |
| **Heartbeat** | No | data/heartbeat_v2.json |
| **Metrics** | Basic | By quality/category/sector |
| **Memory System** | No | TradeMemoryManager |

---

## System Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                         USER INTERFACES                              │
├──────────────┬──────────────┬──────────────┬──────────────┬─────────┤
│   CLI Tools  │ Paper Trader │   Telegram   │  IB Gateway  │   MCP   │
│  (cli/*.py)  │  (auto/ib)   │   (daemon)   │  (real-time) │ (Claude)│
└──────┬───────┴──────┬───────┴──────┬───────┴──────┬───────┴────┬────┘
       │              │              │              │            │
       ▼              ▼              ▼              ▼            ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      SIGNAL GENERATION LAYER                         │
├─────────────────────────────────────────────────────────────────────┤
│  UnifiedSignalScorer  │  Strategy Ensemble (7)  │  Signal Store     │
│  - Trend (30%)        │  - SuperTrend           │  - SQLite persist │
│  - Momentum (25%)     │  - MACD Triple          │  - History track  │
│  - Volatility (15%)   │  - Ichimoku             │  - Trade results  │
│  - Volume (15%)       │  - ADX Trend            │                   │
│  - Mean Reversion(15%)│  - RSI Bollinger        │                   │
│                       │  - Linda Raschke        │                   │
│                       │  - Gap Trading          │                   │
└──────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      ANALYSIS & CONFIRMATION                         │
├──────────────┬──────────────┬──────────────┬──────────────┬─────────┤
│   Regime     │  Timeframe   │   Levels     │  Volatility  │ Patterns│
│  Detection   │   Analysis   │  Detection   │   Forecast   │  Detect │
├──────────────┼──────────────┼──────────────┼──────────────┼─────────┤
│   Breadth    │  Seasonality │   Momentum   │  Order Flow  │Sentiment│
│   Analysis   │   Analysis   │   Dashboard  │   Analysis   │ Analysis│
└──────────────┴──────────────┴──────────────┴──────────────┴─────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      RISK MANAGEMENT LAYER                           │
├─────────────────────────────────────────────────────────────────────┤
│  Position Validator    │  Drawdown Protector   │  Risk Monitor      │
│  - Max position 20%    │  - Circuit breaker 5% │  - Stop proximity  │
│  - Max positions 5     │  - Multi-level stops  │  - Daily limits    │
│  - Min R:R 1.5         │  - Auto size reduce   │  - Concentration   │
├─────────────────────────────────────────────────────────────────────┤
│  Position Sizer        │  Trailing Stops       │  Correlation Check │
│  - Kelly Criterion     │  - ATR-based          │  - Portfolio       │
│  - ATR-based           │  - Breakeven auto     │  - Sector exposure │
│  - Volatility target   │  - Profit lock        │                    │
└─────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      EXECUTION LAYER                                 │
├─────────────────────────────────────────────────────────────────────┤
│  Paper Portfolio       │  Execution Simulator  │  IB Connector      │
│  - Virtual capital     │  - Slippage models    │  - Real-time data  │
│  - P&L tracking        │  - Commission models  │  - Order routing   │
│  - Trade history       │  - Market impact      │  - Account mgmt    │
└─────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      DATA LAYER                                      │
├─────────────────────────────────────────────────────────────────────┤
│  Yahoo Finance (free)  │  IB Gateway (real-time) │  SQLite Storage  │
│  - 15min delay stocks  │  - Live quotes          │  - signals.db    │
│  - Real-time crypto    │  - Historical data      │  - paper_trading │
│  - OHLCV data          │  - Account info         │  - memory.db     │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Directory Structure

```
tradebot/
├── cli/                    # Command-line interface tools
│   ├── scan.py            # Signal scanning
│   ├── trade.py           # Trade operations (check/enter/exit)
│   ├── trader.py          # Daemon and auto-trader
│   ├── status.py          # System status
│   ├── portfolio.py       # Portfolio management
│   ├── report.py          # Performance reports
│   ├── symbols.py         # Symbol management
│   └── ...                # Other CLI tools
│
├── src/                    # Core modules (60+ packages)
│   ├── mcp_server/        # MCP server with 36 tools
│   ├── signals/           # Signal generation & scoring
│   ├── ensemble/          # 7-strategy ensemble
│   ├── risk/              # Risk management
│   ├── paper_trading/     # Virtual portfolio
│   ├── memory/            # Trade memory (vector search)
│   ├── regime/            # Market regime detection
│   ├── market_data/       # Live data fetching
│   └── ...                # Many analysis modules
│
├── strategies/             # Trading strategies
│   ├── supertrend.py
│   ├── macd_triple.py
│   ├── ichimoku.py
│   ├── adx_trend.py
│   ├── rsi_bollinger.py
│   ├── linda_raschke_macd.py
│   └── gap_trading.py
│
├── optimization/           # Parameter optimization
├── backtests/             # Backtesting engine
├── analysis/              # Trade analysis
├── tests/                 # Unit tests (72 files)
├── config/                # Configuration files
├── data/                  # SQLite databases
├── logs/                  # Operation logs
└── scripts/               # Shell scripts
```

---

## Core Modules

### 1. Signal Generation (`src/signals/`)

**UnifiedSignalScorer** - Combines 5 technical components:

| Component | Weight | Indicators |
|-----------|--------|------------|
| Trend | 30% | EMA alignment, ADX, price position |
| Momentum | 25% | RSI, MACD histogram, ROC |
| Volatility | 15% | ATR percentile, Bollinger position |
| Volume | 15% | Volume ratio, OBV trend |
| Mean Reversion | 15% | Distance from MA, Bollinger bands |

**Score Range:** -100 to +100
- `+40 to +100`: STRONG_LONG
- `+15 to +39`: LONG
- `-14 to +14`: NEUTRAL
- `-39 to -15`: SHORT
- `-100 to -40`: STRONG_SHORT

### 2. Strategy Ensemble (`src/ensemble/`)

7 strategies with voting modes:
- **weighted** - Weight by confidence scores
- **adaptive** - Weight by historical performance
- **majority** - Simple majority vote
- **unanimous** - All strategies must agree

### 3. Risk Management (`src/risk/`)

| Module | Purpose |
|--------|---------|
| `monitor.py` | Real-time position monitoring |
| `position_validator.py` | Pre-trade validation |
| `drawdown_protector.py` | Circuit breakers |

**Circuit Breaker Levels:**
- Normal: < 2% drawdown
- Cautious: 2-3.5% (reduce size 25%)
- Restricted: 3.5-5% (close only)
- Halted: > 5% (stop all trading)

### 4. Paper Trading

**V1** (`src/paper_trading/portfolio.py` + `paper_trader.py`):
- Commission: 0.15% crypto, $0.005/share stocks
- Slippage: 0.05% fixed
- Spread: 0.02% fixed
- Breakeven at 1.5% profit
- Trailing: 3% fixed

**V2** (`paper_trader_v2.py`) - FASE 1-6 improvements:
- Commission: $0.005/share (min $1, max 0.5%)
- Slippage: **Dynamic 0.01-1.00%** (volume + ATR-based)
- Spread: **Dynamic 0.01-0.50%** (liquidity-based)
- Breakeven at **1.85%** profit (covers real costs)
- Trailing: **ATR-based** (1.5x stocks, 2.0x crypto, 2.5x leveraged)
- Sector limits: Max 2 per sector
- Kill switch: `STOP_TRADING` file (project root)
- Metrics: By quality, category, sector

### 5. MCP Server (`src/mcp_server/`)

36 tools for Claude integration:
- Market data & signals
- Trade execution
- Portfolio management
- Risk analysis
- Memory queries

---

## Data Flow

### Signal Generation Flow

```
Yahoo/IB Data
     │
     ▼
┌─────────────────┐
│ LiveMarketFetcher│
│ - OHLCV data    │
│ - Volume        │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│ UnifiedSignalScorer │
│ - 5 components  │
│ - Score -100/+100│
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│ SignalConfirmation│
│ - 8 factors     │
│ - Entry quality │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│ SignalStore     │
│ - SQLite persist│
│ - History track │
└─────────────────┘
```

### Trade Execution Flow

```
Signal (score > 40)
         │
         ▼
┌─────────────────┐
│ PositionValidator│
│ - Risk checks   │
│ - Size limits   │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│ PositionSizer   │
│ - Kelly/ATR     │
│ - Max 20%       │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│ PaperPortfolio  │
│ - Open position │
│ - Set stops     │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│ TrailingManager │
│ - Monitor       │
│ - Auto-adjust   │
└─────────────────┘
```

---

## Configuration

### Trading Parameters (`config/trading_config.yaml`)

```yaml
# Position limits
max_position_pct: 20      # Max 20% per position
max_positions: 5          # Max 5 concurrent (max 3 stocks OR max 3 crypto)

# Exit rules
stop_loss_pct: 8          # -8% stop loss
target_gain_pct: 12       # +12% target
time_stop_bars: 50        # Exit after 50 bars

# Circuit breakers
max_daily_loss_pct: 5     # Stop at -5% daily
max_consecutive_losses: 3 # Pause after 3 losses
```

### Environment Variables

```bash
# Required
ANTHROPIC_API_KEY=sk-...

# Optional - Telegram
TELEGRAM_BOT_TOKEN=123456:ABC...
TELEGRAM_CHAT_ID=000000000

# Optional - IB Gateway
IB_HOST=127.0.0.1
IB_PORT=7497  # 7497=paper, 7496=live
```

---

## Validated Symbols

**16 US Stocks (5m)** + **16 Crypto (4H)** validated after realistic transaction costs.

See `CLAUDE.md` for complete list of validated symbols with win rates.

---

## Testing

```bash
# Run all tests
python -m pytest tests/ -v

# With coverage
python -m pytest tests/ --cov=src --cov-report=html

# Specific module
python -m pytest tests/test_ensemble.py -v
```

**Test Coverage Target:** 80%

---

## Deployment Modes

### 1. Paper Trading (Recommended Start)

```bash
# Start daemon + paper trader
python cli/trader.py daemon --profile 24_7 &
python paper_trader.py --auto
```

### 2. IB Gateway Integration

```bash
# Start IB Gateway first, then:
python paper_trader_ib.py --auto
```

### 3. Telegram Monitoring

```bash
# Start Telegram daemon
python telegram_daemon.py
```

Commands: `/status`, `/positions`, `/pnl`, `/trades`, `/signals`

---

## Future Consolidation (Recommended)

The `src/` directory has 62 subdirectories. Recommended consolidation:

| Current | Merge Into | Reason |
|---------|------------|--------|
| correlation, correlation_dynamics | correlation | Same domain |
| execution, execution_analysis | execution | Same domain |
| drawdown, montecarlo, stress | risk | All risk-related |
| allocator, rebalance, construction | portfolio | All portfolio-related |
| orders, router | execution | Order handling |
| alpha, attribution | reports | Performance reporting |

This would reduce from 62 to ~25 modules.

---

## Version History

**Current:** v2.59.0 (2026-01-08)

### Recent Changes
- **2026-01-08**: V2 FASE 1-6 improvements
  - FASE 1: Realistic costs (breakeven 1.85%, dynamic spread/slippage)
  - FASE 2: Sector limits (max 2 quantum, max 2/sector)
  - FASE 3: Walk-forward validation
  - FASE 4: Operational robustness (kill switch, heartbeat, logging)
  - FASE 5: ATR-based trailing stops
  - FASE 6: Metrics tracking by quality/category
- **2026-01-07**: V1 vs V2 comparison, Telegram commands
- **2026-01-06**: Crypto 4H timeframe discovery (61-80% WR)
- **2026-01-05**: V2 paper trader created

See `docs/CHANGELOG.md` for complete history.
