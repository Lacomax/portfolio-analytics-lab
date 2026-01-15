# Trading Bot Architecture

## Overview

Python trading bot with autonomous Claude AI integration via MCP (Model Context Protocol).
**Paper Trading V3**: 5-portfolio comparison system (AGGRESSIVE vs CONSERVATIVE vs HYBRID vs SMART vs CARVER).

**Version:** 3.0.0
**Python:** 3.8+
**License:** MIT

---

## V3 Five Portfolio Architecture

V3 runs **five portfolios** simultaneously with different entry criteria:

| Portfolio | Quality | Score | Key Features |
|-----------|---------|-------|--------------|
| **AGGRESSIVE** | EXCELLENT only | > 35 | Basic + Correlation filter |
| **CONSERVATIVE** | EXCELLENT/GOOD | > 40 | + Regime + Calendar + Sector limits |
| **HYBRID** | EXCELLENT/GOOD | >= 40 | CARVER for stocks, SMART for crypto |
| **SMART** | EXCELLENT/GOOD | > 40 | All CON filters + A1-A5 enhancements |
| **CARVER** | EXCELLENT/GOOD | > 40 | ATR volatility targeting + Half-Kelly |

All portfolios share:
- Same $10,000 initial capital
- Same fee calculations (commission + spread + slippage)
- Same ATR-based trailing stops
- B1 Correlation filter (0.70 stocks, 0.90 crypto)
- B2 Cooling period (3 losses = 2h pause)

---

## System Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                         USER INTERFACES                              │
├──────────────┬──────────────┬──────────────┬──────────────┬─────────┤
│   CLI Tools  │ Paper Trader │   Telegram   │     MCP      │ Watchdog│
│  (cli/*.py)  │    V3        │   (daemon)   │   (Claude)   │ (auto)  │
└──────┬───────┴──────┬───────┴──────┬───────┴──────┬───────┴────┬────┘
       │              │              │              │            │
       ▼              ▼              ▼              ▼            ▼
┌─────────────────────────────────────────────────────────────────────┐
│                         DATA LAYER                                   │
├─────────────────────────────────────────────────────────────────────┤
│                      HybridFetcher                                   │
│  ┌─────────────────────┐    ┌─────────────────────┐                 │
│  │   IBKR (Primary)    │ -> │  Yahoo (Fallback)   │                 │
│  │   - Real-time       │    │  - 15min delay      │                 │
│  │   - Port 4002       │    │  - Free             │                 │
│  │   - PAXOS/ZEROHASH  │    │  - All symbols      │                 │
│  └─────────────────────┘    └─────────────────────┘                 │
│                                                                      │
│  Rate Limiting: 30/min Yahoo, 50/sec IBKR, exponential backoff      │
└──────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      SIGNAL GENERATION LAYER                         │
├─────────────────────────────────────────────────────────────────────┤
│  UnifiedSignalScorer  │  Strategy Ensemble (7)  │  Efficiency Ratio │
│  - Trend (30%)        │  - SuperTrend           │  - Perry Kaufman  │
│  - Momentum (25%)     │  - MACD Triple          │  - ER > 0.15      │
│  - Volatility (15%)   │  - Ichimoku             │  - Skip choppy    │
│  - Volume (15%)       │  - ADX Trend            │                   │
│  - Mean Reversion(15%)│  - RSI Bollinger        │                   │
│                       │  - Linda Raschke        │                   │
│                       │  - Gap Trading          │                   │
└──────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      REGIME & SECTOR ANALYSIS                        │
├─────────────────────────────────────────────────────────────────────┤
│  Global Regime        │  Sector Regime Proxy    │  Calendar Filter  │
│  - SPY for stocks     │  - IONQ → SOXX          │  - FOMC days      │
│  - BTC for crypto     │  - MSTR → BTC-USD       │  - CPI/NFP times  │
│  - BULL/BEAR/SIDEWAYS │  - LABU → XBI           │  - Earnings       │
│                       │  - Default → SPY        │                   │
└──────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      RISK MANAGEMENT LAYER                           │
├─────────────────────────────────────────────────────────────────────┤
│  Position Limits      │  Correlation Filter     │  Circuit Breakers │
│  - Max 5 total        │  - 0.70 stocks          │  - Daily loss -3% │
│  - Max 3 stocks       │  - 0.90 crypto          │  - DD > 10% halt  │
│  - Max 3 crypto       │  - Skip if > threshold  │  - 3 loss cooling │
│  - Max 20% per pos    │                         │                   │
├─────────────────────────────────────────────────────────────────────┤
│  Position Sizing      │  Trailing Stops         │  R:R Filter       │
│  - Kelly Criterion    │  - ATR-based            │  - Min 1.5 R:R    │
│  - ATR volatility     │  - Breakeven dynamic    │  - Per Carver     │
│  - Regime multipliers │  - Chandelier Exit      │                   │
└─────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      EXECUTION LAYER                                 │
├─────────────────────────────────────────────────────────────────────┤
│  5 Paper Portfolios   │  Execution Simulator    │  State Manager    │
│  - AGGRESSIVE         │  - Commission models    │  - JSON persist   │
│  - CONSERVATIVE       │  - Slippage models      │  - File locking   │
│  - HYBRID             │  - Spread models        │  - Backup         │
│  - SMART              │  - Market impact        │  - Decisions log  │
│  - CARVER             │                         │                   │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Data Sources

### HybridFetcher (`src/market_data/hybrid_fetcher.py`)

Automatic data source selection with fallback:

| Source | Priority | Delay | Cost | Symbols |
|--------|----------|-------|------|---------|
| **IBKR** | Primary | Real-time | ~$10/mo | US, EU, Asia, Crypto |
| **Yahoo** | Fallback | 15min stocks | Free | All |

### IBKR Symbol Mapping

The HybridFetcher automatically converts Yahoo symbols to IBKR format:

| Category | Yahoo → IBKR | Exchange | Notes |
|----------|--------------|----------|-------|
| US Stocks | `AAPL` → `AAPL` | SMART | |
| LSE (period) | `BP.L` → `BP.` | SMART | Needs trailing period |
| LSE (normal) | `HSBA.L` → `HSBA` | SMART | |
| Germany | `RWE.DE` → `RWE` | SMART | XETRA stocks |
| Amsterdam | `INGA.AS` → `INGA` | SMART | Euronext stocks |
| Madrid | `TEF.MC` → `TEF` | SMART | |
| Tokyo | `9984.T` → `9984` | TSEJ | |
| Hong Kong | `1810.HK` → `1810` | SEHK | |
| Crypto PAXOS | `BTC-USD` → `BTC` | PAXOS | |
| Crypto ZEROHASH | `DOGE-USD` → `DOGE` | ZEROHASH | |

**Note:** All European stocks (LSE, XETRA, Euronext) now route via SMART to avoid Error 10311 direct routing restrictions.

### IBKR Configuration

```yaml
# config.yaml
data_source:
  primary: "auto"           # auto, ibkr, or yahoo
  ibkr:
    host: "127.0.0.1"
    port: 4002              # IB Gateway Paper
    client_id: 1
    timeout: 30
  rate_limit:
    yahoo_max_per_minute: 30
    ibkr_max_per_second: 50
    backoff_base_seconds: 1
```

---

## Directory Structure

```
tradebot/
├── paper_trader_v3.py      # Main V3 paper trader (5 portfolios)
├── paper_trader_ib.py      # IBKR mirror trader (HYBRID → real execution)
├── telegram_daemon.py      # Telegram bot interface
├── daemon_watchdog.py      # Auto-restart daemons
├── config.yaml             # All configuration
│
├── cli/                    # Command-line tools
│   ├── scan.py            # Signal scanning
│   ├── trade.py           # Trade operations
│   ├── status.py          # System status
│   └── symbols.py         # Symbol management
│
├── src/
│   ├── config.py          # Configuration loader
│   ├── market_data/
│   │   └── hybrid_fetcher.py  # IBKR + Yahoo fetcher
│   ├── regime/
│   │   └── sector_mapping.py  # Sector → Proxy mapping
│   ├── signals/           # Signal generation
│   ├── ensemble/          # 7-strategy ensemble
│   └── risk/              # Risk management
│
├── tests/
│   └── test_paper_trader_v3.py  # 28 unit tests
│
├── data/
│   ├── paper_trading_v3.json    # V3 state
│   ├── v3_signals.json          # Current signals
│   ├── v3_decisions.jsonl       # Decisions log
│   └── validated_watchlist.json # Validated symbols
│
├── logs/
│   └── paper_trader_v3.log
│
└── docs/
    ├── CLAUDE.md               # Full guidelines
    ├── TODO_EXHAUSTIVO_STATUS.md # Implementation status
    └── CHANGELOG.md
```

---

## IB Mirror Trading

The `paper_trader_ib.py` mirrors V3 HYBRID portfolio to Interactive Brokers for real execution comparison.

### How It Works

```
┌─────────────────────┐      ┌─────────────────────┐      ┌─────────────────────┐
│   paper_trader_v3   │ ---> │   paper_trader_ib   │ ---> │    IB Gateway       │
│   (HYBRID portfolio)│      │   (mirror daemon)   │      │    (real orders)    │
│   - Simulated       │      │   - IB price fetch  │      │    - Market orders  │
│   - $10K capital    │      │   - Proportional    │      │    - SMART routing  │
└─────────────────────┘      └─────────────────────┘      └─────────────────────┘
```

### Price Fetching (Fallback Chain)

```
IB Real-time  →  IB Delayed  →  V3 entry_price
     ↓               ↓               ↓
reqMktDataType(1)  reqMktDataType(3)  (fallback)
```

**Purpose**: Test actual IB platform communication, delays, and data quality.

### Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| **IB price priority** | Actual IB data for accurate sizing and slippage comparison |
| **Fallback to V3** | V3 entry_price as last resort ensures trading continues |
| **SMART routing** | Avoids Error 10311 (direct routing fees) for European stocks |
| **Proportional sizing** | Scales V3 position % to IBKR account equity |
| **State persistence** | Survives restarts via `paper_trading_ibkr.json` |

### Configuration

```yaml
ibkr_mirror:
  enabled: false
  client_id: 10
  sync_interval: 10      # Seconds between syncs
  order_fill_timeout: 30 # Wait for order fill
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

### 2. Efficiency Ratio Filter (Perry Kaufman)

```python
ER = |Price Change| / Sum(|Daily Changes|)
```

- **ER > 0.30**: Strong trend → full size
- **ER 0.15-0.30**: Moderate trend → normal size
- **ER < 0.15**: Choppy market → **SKIP ENTRY**

### 3. Risk Management (`src/risk/`)

| Feature | Description |
|---------|-------------|
| Correlation Filter | No entry if corr > 0.70 (0.90 crypto) with existing |
| Cooling Period | 3 consecutive losses = 2h pause |
| Daily Loss Limit | -3% daily → halt trading |
| Emergency Drawdown | 10% DD → create STOP_TRADING |
| R:R Filter | Min 1.5 Risk:Reward ratio |

### 4. Position Sizing

**CARVER Portfolio (Volatility Targeting)**:
```python
position_size = (equity * risk_pct) / (ATR * atr_multiplier)
```

**Half-Kelly Criterion**:
```python
kelly = (win_rate * avg_win - (1-win_rate) * avg_loss) / avg_win
size = kelly * 0.5  # Half-Kelly for safety
```

### 5. Trailing Stops

| Asset Type | ATR Multiplier |
|------------|----------------|
| Stocks | 1.5x |
| Crypto | 2.0x |
| Leveraged ETFs | 2.5x |

**Dynamic Breakeven**: Moves stop to entry when profit covers round-trip costs (~0.34% crypto, ~0.20% stocks).

---

## Configuration Files

### config.yaml

All trading parameters in one place:

```yaml
positions:
  max_total: 5
  max_stocks: 3
  max_crypto: 3
  max_position_pct: 0.20

entry:
  min_risk_reward: 1.5
  min_efficiency_ratio: 0.15

exit:
  breakeven_pct: 0.75
  trailing_stop:
    stock: 1.5
    crypto: 2.0
    leveraged: 2.5

risk:
  daily_loss_limit_pct: -3.0
  emergency_drawdown_pct: 10.0

sector_regime_proxy:
  IONQ: SOXX
  MSTR: BTC-USD
  LABU: XBI
  default: SPY
```

---

## Deployment

### Start Paper Trading

```bash
# Start V3 paper trader (5 portfolios)
python paper_trader_v3.py

# Start Telegram bot
python telegram_daemon.py

# Or use watchdog for auto-restart
python daemon_watchdog.py
```

### Telegram Commands

| Command | Description |
|---------|-------------|
| `/status` | 5-portfolio comparison |
| `/positions` | Open positions |
| `/trades` | Trade history |
| `/signals` | Current signals |
| `/regime` | Market regime |
| `/analytics` | Performance stats |

---

## Testing

```bash
# Run all V3 tests
pytest tests/test_paper_trader_v3.py -v

# With coverage
pytest tests/ --cov=src --cov-report=html
```

**Current:** 28 tests, 100% passing

---

## Version History

**Current:** v3.0.0 (2026-01-13)

### Recent Changes
- **2026-01-13**: IBKR full integration with HybridFetcher
- **2026-01-13**: ZEROHASH crypto support (DOGE, SOL, ADA, XRP, AVAX, LINK)
- **2026-01-13**: Dynamic breakeven, Efficiency Ratio filter
- **2026-01-13**: 28 unit tests added
- **2026-01-12**: CARVER portfolio, crypto priority evaluation
- **2026-01-11**: SMART portfolio with A1-A5 features
- **2026-01-09**: V3 triple portfolio system

See `docs/CHANGELOG.md` for complete history.
