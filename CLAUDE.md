# Trading Bot - Claude Code Guidelines

## Project Overview

Python trading bot with autonomous capabilities via Claude Code + MCP servers.
**Paper Trading V3**: Triple portfolio comparison (AGGRESSIVE vs CONSERVATIVE vs CRAZY).

## Quick Commands

```bash
# V3 PAPER TRADING (triple portfolio)
python paper_trader_v3.py                      # Run V3 (auto mode, 5min scan interval)
python paper_trader_v3.py --status             # Portfolio status
python paper_trader_v3.py --capital 20000      # Custom initial capital (default: $10,000)
python paper_trader_v3.py --interval 60        # Custom scan interval in seconds (default: 300)
python paper_trader_v3.py --reset              # Reset all 3 portfolios to initial state

# TELEGRAM BOT
python telegram_daemon.py                      # Start Telegram bot
# Commands: /status, /positions, /trades, /signals, /regime, /calendar, /help

# DAEMON MANAGEMENT
python daemon_watchdog.py                      # Auto-restart crashed daemons (monitoring loop)
python daemon_watchdog.py --status             # Check daemon status
python daemon_watchdog.py --start <name>       # Start specific daemon (paper_trader_v3, telegram_daemon)
python daemon_watchdog.py --stop <name>        # Stop specific daemon
python daemon_watchdog.py --stop-all           # Stop all daemons

# ANALYSIS & VALIDATION
python validation/walk_forward_validate.py AAPL        # Validate single symbol
python validation/walk_forward_validate.py --all       # Validate all symbols
python validation/walk_forward_validate.py --crypto    # Crypto only (4H)
python validation/walk_forward_validate.py --stocks    # Stocks only (5m)
python validation/walk_forward_validate.py --save      # Save results to JSON

# SCANNING & ANALYSIS
python cli/scan.py simple                      # Quick signal scan
python cli/scan.py market                      # Full market scan
python cli/scan.py gap                         # Gap scanner
python cli/status.py --full                    # Full system status
python cli/status.py --health --fix            # Health check with auto-fix
```

## V3 Triple Portfolio Architecture

V3 runs **three portfolios** simultaneously with different entry criteria:

| Portfolio | Quality | Score | Filters |
|-----------|---------|-------|---------|
| **AGGRESSIVE** | EXCELLENT only | > 35 | Basic position limits |
| **CONSERVATIVE** | EXCELLENT/GOOD | > 40 | + Regime + Calendar + Sector limits |
| **CRAZY** | Not POOR | >= 20 | Basic position limits (testing) |

All portfolios share:
- Same $10,000 initial capital
- Same fee calculations (commission + spread + slippage)
- Same ATR-based trailing stops
- Same position management

## Trading Rules (CRITICAL)

### Position Limits (per portfolio)
- **Max total**: 5 positions
- **Max stocks**: 3 positions
- **Max crypto**: 3 positions
- **Per position**: Max 20% of equity

### Exit Rules
- **Stop Loss**: ATR-based (2x ATR)
- **Breakeven**: Stop moves to entry at +0.75% profit (covers round-trip costs)
- **Trailing Stop**: ATR-based multipliers:
  - Stocks: 1.5x ATR
  - Crypto: 2.0x ATR
  - Leveraged ETFs: 2.5x ATR

### Commission Structure (Realistic)
| Asset Type | Commission | Example ($2000) |
|------------|------------|-----------------|
| **Crypto** | 0.14% flat | $2.80 |
| **Stocks** | $0.005/share + 0.04% | ~$1.80 |
| **Leveraged ETFs** | $0.005/share + 0.07% | ~$2.40 |

Round-trip cost: ~0.28% crypto, ~0.20% stocks

### Circuit Breakers
- **Kill Switch**: Create file `STOP_TRADING` in project root to halt all trading

### Sector Limits (CONSERVATIVE only)
- **Max 2 per sector** (quantum, miners, etc.)
- **Max 2 quantum stocks** (IONQ, RGTI, QBTS, ARQQ, QUBT)
- **Max 1 leveraged ETF**

### Calendar Filters (CONSERVATIVE only)
- **FOMC days**: No trading
- **CPI/NFP days**: Wait until 10:00 AM ET
- **Earnings**: No trades 3 days before/1 day after

### Sector Regime (CONSERVATIVE only)
- Each symbol mapped to sector proxy (IONQ→SOXX, BTC-USD→BTC, etc.)
- Global (SPY) + Sector regime combined for entry decision
- **Sector VETO**: If sector BEAR, no LONG even if SPY BULL
- Decision table:
  - BULL+BULL → LONG 100%
  - BULL+BEAR → SKIP (sector diverges)
  - BULL+SIDE → LONG 50%
  - BEAR+BEAR → SHORT 100%
  - SIDE+BULL → LONG 70%

## Validated Symbols (58 Total)

**US Stocks (5m)**: IONQ, RGTI, QBTS, ARQQ, QUBT, SOXS, LABD, TZA, HOOD, etc.
**Crypto (4H)**: BTC-USD, ETH-USD, SOL-USD, ATOM-USD, NEAR-USD, DOT-USD, etc.
**European (4H)**: BA.L, RIO.L, BARC.L, TEF.MC, SAN.MC, BNP.PA, ENEL.MI, etc.
**Asian (1H)**: 9432.T, 9984.T, D05.SI, U11.SI, 1810.HK, TCS.NS, etc.

## Key Files

### Main Executables
| File | Purpose |
|------|---------|
| `paper_trader_v3.py` | V3: Triple portfolio paper trader |
| `telegram_daemon.py` | Telegram bot (V3 commands) |
| `daemon_watchdog.py` | Auto-restart daemons |

### Configuration
| File | Purpose |
|------|---------|
| `config.yaml` | All constants (positions, commissions, timing) |
| `src/config.py` | Config loader with typed dataclasses |

### Data Files
| File | Purpose |
|------|---------|
| `data/paper_trading_v3.json` | V3 portfolio state |
| `data/v3_signals.json` | Real-time scanned signals |
| `data/v3_decisions.jsonl` | Decisions log (SIGNAL/SKIP/ENTER/EXIT) |
| `data/heartbeat_v3.json` | V3 daemon heartbeat |
| `data/validated_watchlist.json` | Validated symbols |
| `logs/paper_trader_v3.log` | V3 trading logs |

### CLI Tools
| Tool | Purpose |
|------|---------|
| `cli/scan.py` | Market scanning (simple, market, gap, movers, scalp) |
| `cli/status.py` | System status (`--full`, `--health`, `--market`, `--fix`) |
| `cli/trade.py` | Manual trading (check, enter, exit, positions) |
| `cli/symbols.py` | Symbol discovery and watchlist management |

### Analysis Tools
| Tool | Purpose |
|------|---------|
| `analysis/performance.py` | Trade performance analysis |
| `analysis/risk.py` | Risk calculations, position sizing, Monte Carlo |
| `analysis/market.py` | Market conditions (VIX, breadth, volatility) |
| `analysis/equity_curve.py` | Equity curve visualization |

## Telegram Commands

| Command | Description |
|---------|-------------|
| `/status` | Triple portfolio comparison (AGG vs CON vs CRAZY) |
| `/positions` | Open positions for all 3 portfolios |
| `/trades` | Trade history for all 3 portfolios |
| `/signals` | Real-time signals with acceptance flags |
| `/regime` | Current market regime (global + sectors) |
| `/calendar` | Market hours & events for CON (Munich timezone) |
| `/help` | Show available commands |
| `/start` | Initialize bot |

**Aliases (backward compat):** `/statusv3`, `/positionsv3`, `/tradesv3`, `/signalsv3`

## Signal Scoring

**Score Range**: -100 to +100
- `+40 to +100` = STRONG_LONG
- `+15 to +39` = LONG
- `-14 to +14` = NEUTRAL
- `-39 to -15` = SHORT
- `-100 to -40` = STRONG_SHORT

**Entry Quality**: EXCELLENT > GOOD > FAIR > POOR

## Key Assumptions & Thresholds

All configurable values are in `config.yaml`. Key assumptions:

### VIX (Market Fear) Thresholds
| VIX Level | Regime | Action |
|-----------|--------|--------|
| < 15 | COMPLACENT | Normal trading, full position sizes |
| 15-20 | MILD | Normal trading |
| 20-25 | ELEVATED | Reduced position sizes |
| 25-30 | HIGH | Conservative only, 50% size |
| > 30 | PANIC | No new positions, exits only |

### Commission Assumptions
Based on typical retail broker rates:
- **Crypto**: Coinbase Pro tier (~0.14% taker fee)
- **Stocks**: IBKR Pro tier ($0.005/share + regulatory fees)
- **Slippage**: 0.02% stocks, 0.03% leveraged ETFs (wider spreads)

### Market Regime Detection
Uses multiple indicators:
- SMA crossovers (20/50/200)
- Price position vs SMAs
- VIX levels
- 20-day price momentum

### Position Sizing
- 20% max per position
- Adjusted by volatility regime
- Further reduced in elevated VIX

## Decisions Log

V3 logs all trading decisions to `data/v3_decisions.jsonl`:

```bash
# View all decisions
cat data/v3_decisions.jsonl

# Filter by type
grep '"type":"ENTER"' data/v3_decisions.jsonl
grep '"type":"SKIP"' data/v3_decisions.jsonl

# Count by type
cat data/v3_decisions.jsonl | grep -o '"type":"[^"]*"' | sort | uniq -c
```

**Decision types**:
- `SIGNAL`: Signal detected
- `SKIP`: Entry rejected (with reason)
- `ENTER`: Position opened
- `EXIT`: Position closed

## Quick Diagnostics

### "Is the bot running?"
```bash
python daemon_watchdog.py --status
cat data/heartbeat_v3.json
```

### "Why isn't it entering trades?"
```bash
# Check positions (max 5?), kill switch, regime
cat data/paper_trading_v3.json | python -m json.tool
# Check recent decisions
tail -20 data/v3_decisions.jsonl
```

### "How's the performance?"
```bash
python paper_trader_v3.py --status
```

## Environment Variables

```bash
TELEGRAM_BOT_TOKEN=your-token        # Telegram bot
TELEGRAM_CHAT_ID=your-chat-id        # Telegram chat
```

## Windows Tips

**Starting daemons**:
```powershell
Start-Process python -ArgumentList 'paper_trader_v3.py' -WindowStyle Hidden
Start-Process python -ArgumentList 'telegram_daemon.py' -WindowStyle Hidden
```

**Stopping daemons**:
```bash
python daemon_watchdog.py --stop-all
```

## Recent Updates

- **2026-01-10**: Major codebase cleanup: deleted 15+ obsolete files, archived 9 unused modules
- **2026-01-10**: Fixed bugs: live_fetcher cache TTL, drawdown recovery calculation
- **2026-01-10**: Documented VIX thresholds and commission assumptions in config.yaml
- **2026-01-10**: Standardized signal scoring display (-100 to +100 range)
- **2026-01-09**: `/calendar` command - market hours in Munich timezone, FOMC/CPI/NFP events
- **2026-01-09**: V3 backtest engine (`backtests/backtest_v3_portfolios.py`)
- **2026-01-09**: Documentation: Added full CLI options, Telegram aliases, CLI/Analysis tools
- **2026-01-09**: Code quality refactor (exception handling, type hints, DI, price cache)
- **2026-01-09**: Added config.yaml + src/config.py for centralized configuration
- **2026-01-09**: Fixed commission structure (crypto 0.14%, stocks ~0.10%), breakeven 0.75%
- **2026-01-09**: Sector regime for CONSERVATIVE (`src/regime/sector_mapping.py`)
- **2026-01-09**: `/regime` command shows global + sector regimes
- **2026-01-09**: Removed V1/V2 completely (files, telegram, data)
- **2026-01-09**: Telegram commands simplified (/status instead of /statusv3)
- **2026-01-09**: V3 - Triple portfolio (AGG/CON/CRAZY)
- **2026-01-09**: Added decisions log (`v3_decisions.jsonl`)
- **2026-01-09**: Fixed signal.price attribute bug
- **2026-01-09**: Fixed TradingCalendar API (is_safe_to_trade)
- **2026-01-09**: Fixed P&L calculation for SHORT positions in Telegram
