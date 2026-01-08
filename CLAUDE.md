# Trading Bot - Claude Code Guidelines

## Project Overview

Python trading bot with autonomous capabilities via Claude Code + MCP servers.
Two paper trading systems: **V1** (daemon-based) and **V2** (integrated).
Vector memory system inspired by Reddit "Claude_Prophet" ($100k paper trading → 7.6% return).

## V1 vs V2 Comparison

| Feature | V1 (Agresivo) | V2 (Conservador) |
|---------|---------------|------------------|
| **Architecture** | Separate daemon + executor | Single integrated system |
| **Signal Source** | trader_daemon.py → paper_trader.py | Built-in UnifiedSignalScorer |
| **State File** | paper_trading.db (SQLite) | paper_trading_v2.json |
| **State Persistence** | Automatic (SQLite) | `_load_state()` on startup |

### Filtros de Entrada

| Filtro | V1 | V2 |
|--------|----|----|
| Régimen de mercado | ❌ No tiene | ✅ BULL/BEAR/SIDEWAYS |
| Sentimiento (Fear & Greed) | ❌ No tiene | ✅ Bloquea Extreme Greed |
| Calendario (FOMC, CPI, NFP) | ❌ Básico | ✅ Completo |
| Calidad de señal | Cualquier LONG/SHORT | Solo EXCELLENT/GOOD |
| Score mínimo | ≥40 | ≥40 |
| **Stocks fuera de horario** | ✅ Entra siempre | ❌ Solo market hours (9:30-16:00 ET) |
| **ETFs inversos en BULL** | ✅ Entra (JDST, SOXS, TZA) | ❌ Bloqueados |
| **ETFs bull en BEAR** | ✅ Entra (SOXL, LABU) | ❌ Bloqueados |

### Gestión de Posiciones

| Aspecto | V1 | V2 |
|---------|----|----|
| Position Limits | 3 crypto + 3 stocks | 3 crypto + 3 stocks |
| Sector Limits | ❌ No | ✅ Max 2 quantum, max 2/sector |
| Commissions | IBKR tiered ($0.005/share) | IBKR tiered ($0.005/share) |
| Slippage | 0.05% | ✅ Dynamic (0.02-0.15% by volume) |
| Spread | 0.02% | ✅ Dynamic (0.02-0.20% by volatility) |
| Trailing Stops | At 2% profit | ✅ ATR-based (at 2.5% profit) |
| Breakeven Stop | At 1.5% profit | At 1.85% profit |
| Memory System | ❌ No | ✅ TradeMemoryManager |
| Metrics Tracking | ❌ No | ✅ By quality/category |
| Kill Switch | ❌ No | ✅ File-based (STOP_TRADING) |
| Heartbeat | ❌ No | ✅ data/heartbeat_v2.json |

### Expectativas de Rendimiento

- **V1**: Más trades, más exposición, más volatilidad, potencialmente más P&L pero más riesgo
- **V2**: Menos trades, más selectivo, mejor win rate esperado, menos drawdown

### ETFs Especiales (V2)

```python
# ETFs Inversos - solo permitidos en BEAR/SIDEWAYS
INVERSE_ETFS = {'TZA', 'SOXS', 'DUST', 'JDST', 'LABD'}

# ETFs Bull - solo permitidos en BULL
BULL_ETFS = {'LABU', 'SOXL'}
```

### V2 Advanced Features (2026-01-08)

**Sector Concentration Limits**:
```python
MAX_QUANTUM_STOCKS = 2    # Max quantum stocks: IONQ, RGTI, QBTS, ARQQ, QUBT
MAX_PER_SECTOR = 2        # Max per sector: quantum, semiconductor, biotech, crypto
```

**Dynamic Costs**:
- **Spread**: 0.02% (low vol) to 0.20% (high vol) based on ATR
- **Slippage**: 0.02% (high volume) to 0.15% (low volume) based on relative volume

**ATR-Based Trailing Stop**:
- Stocks: 1.5x ATR trail distance
- Crypto: 2.0x ATR trail distance
- Leveraged ETFs: 2.5x ATR trail distance
- Activation: At +2.5% profit

**Operational Robustness**:
- **Kill Switch**: Create `STOP_TRADING` file to pause trading
- **Heartbeat**: `data/heartbeat_v2.json` updated every cycle
- **Logging**: Logs to `logs/paper_trader_v2.log`

**Metrics Tracking**:
```bash
python paper_trader_v2.py --metrics       # Show detailed metrics
python paper_trader_v2.py --save-metrics  # Save to JSON
```
Tracks: win rate by quality (EXCELLENT/GOOD), by asset type, by sector, MFE/MAE

## Architecture

```
tradebot/
├── paper_trader.py       # V1: Paper trading executor
├── trader_daemon.py      # V1: 24/7 signal daemon
├── paper_trader_v2.py    # V2: Integrated paper trader
├── telegram_daemon.py    # Telegram bot (/status, /statusv2, etc.)
├── show_status.py        # Compare V1 and V2 side by side
├── discover_symbols.py   # Symbol discovery daemon
├── run_trader_ib.py      # IB Gateway trader (PRODUCTION)
├── cli/                  # CLI tools (status, trade, portfolio, report, scan)
├── analysis/             # Analysis tools (performance, symbol, risk, market, signal)
├── backtests/            # Backtest tools
├── optimization/         # Optimization tools
├── validation/           # Validation tools
├── src/                  # Core modules (signals, paper_trading, risk, etc.)
├── strategies/           # 7 trading strategies
├── data/                 # Databases and data files
└── tests/                # Unit tests
```

## Quick Commands

```bash
# V1 PAPER TRADING (daemon-based, more aggressive)
python trader_daemon.py --profile all       # Signal scanner daemon (stocks + crypto)
python paper_trader.py --auto               # Auto-executor (reads from daemon)
python paper_trader.py --status             # V1 portfolio status

# V2 PAPER TRADING (integrated, conservative)
python paper_trader_v2.py                   # V2 auto mode (integrated scanner + executor)
python paper_trader_v2.py --status          # V2 status
python paper_trader_v2.py --metrics         # Detailed metrics by quality/category
python paper_trader_v2.py --save-metrics    # Save metrics to JSON

# COMPARE V1 vs V2
python show_status.py                       # Side-by-side comparison with live prices

# TELEGRAM BOT
python telegram_daemon.py                   # Start Telegram bot
# Commands: /status, /positions, /pnl, /trades, /signals
#           /statusv2, /positionsv2, /pnlv2, /tradesv2, /regime

# STATUS & MONITORING
python cli/status.py                        # Quick system status
python cli/status.py --full                 # Full cockpit

# SCANNING
python cli/scan.py                          # Market scan
python cli/scan.py simple                   # Quick signal scan
python discover_symbols.py --daemon         # Symbol discovery daemon

# TRADING (manual)
python cli/trade.py check AAPL long         # Pre-trade check
python cli/trade.py enter AAPL long 100     # Enter position
python cli/trade.py exit AAPL               # Exit position

# ANALYSIS
python analysis/performance.py              # Performance analysis
python analysis/risk.py AAPL 150 145 160    # Risk calculation

# BACKTESTING
python backtests/backtest.py --symbol SPY --days 90

# WALK-FORWARD VALIDATION (anti-overfitting)
python validation/walk_forward_validate.py AAPL          # Single symbol
python validation/walk_forward_validate.py --all         # All validated symbols
python validation/walk_forward_validate.py --crypto      # Crypto only (4h)
python validation/walk_forward_validate.py --stocks      # Stocks only (5m)
python validation/walk_forward_validate.py --save        # Save results to JSON

# DAEMON MANAGEMENT
python daemon_watchdog.py                   # Auto-restart crashed daemons
python daemon_watchdog.py --status          # Check daemon status
python daemon_watchdog.py --stop-all        # Stop all daemons
```

## Trading Rules (CRITICAL)

### Position Limits
- **V1**: 3 stocks + 3 crypto = 6 max concurrent
- **V2**: 3 stocks + 3 crypto = 6 max concurrent
- **Per position**: Max 20% of equity

### Entry Rules
- **V1**: Any LONG/SHORT signal from UnifiedSignalScorer
- **V2**: Only EXCELLENT/GOOD quality + score > 40

### Exit Rules
- **Stop Loss**: -8% (moves to breakeven at +1.5%)
- **Target**: +10-15%
- **Trailing Stop**: Activates at +2% profit (3% trail distance)
- **Time Stop**: 4 hours (optional)

### Circuit Breakers
- -5% daily loss = STOP ALL trading
- 3 consecutive losses = PAUSE

### Calendar Filters (V2 only)
- **FOMC days**: No trading
- **CPI/NFP days**: Wait until after 10:00 AM ET
- **Earnings**: No trades 3 days before/1 day after

### Market Hours (stocks only)
- Trading: 9:30 AM - 4:00 PM ET
- Avoid: 9:30-10:00 (opening volatility)
- Avoid: 12:00-13:00 (lunch, low liquidity)
- Avoid: 15:45-16:00 (closing volatility)
- Avoid: Friday after 14:00 (weekend risk)

### Commission Structure (IBKR Tiered)
- $0.005/share (min $1, max 0.5% of trade value)
- Applied on both entry and exit

## Validated Symbols

**US Stocks (5m interval)**: 16 symbols with 55-68% win rate
- Quantum: IONQ, RGTI, QBTS, ARQQ, QUBT
- Leveraged: SOXS, LABD, TZA
- Others: LAZR, HOOD, etc.

**Crypto (4H interval)**: 16 symbols with 61-80% win rate
- ATOM-USD, AVAX-USD, NEAR-USD, SOL-USD, ETH-USD, BTC-USD
- LINK-USD, DOT-USD, SAND-USD, AAVE-USD, etc.

## MCP Tools (36 Total)

| Category | Tools |
|----------|-------|
| Core Trading | wait_and_check_time, get_market_snapshot, execute_trade, get_portfolio_status |
| Signals | get_live_signal, scan_live_market, get_ensemble_signal, scan_for_opportunities |
| Risk | get_risk_status, get_risk_dashboard, calculate_position_size |
| Analysis | get_market_regime, get_volatility_forecast, get_trade_quality_score |
| Levels | get_key_levels, get_timeframe_alignment, detect_chart_patterns |
| Stops | manage_trailing_stop, check_correlation |
| Market | get_market_breadth, get_seasonality_analysis, get_sector_rotation |
| Flow | get_momentum_dashboard, get_order_flow_analysis, get_sentiment_analysis |
| Execution | get_liquidity_analysis, get_options_analytics |
| Events | get_event_calendar, run_stress_test, get_pair_analysis |
| News | get_news_intelligence |
| Memory | find_similar_historical_setups, save_decision_to_memory |

## Signal Scoring

**Score Range**: -100 to +100
- `+40 to +100` = STRONG_LONG
- `+15 to +39` = LONG
- `-14 to +14` = NEUTRAL
- `-39 to -15` = SHORT
- `-100 to -40` = STRONG_SHORT

**Entry Quality**: EXCELLENT > GOOD > FAIR > POOR

## Key Files

### Main Executables
| File | Purpose |
|------|---------|
| `trader_daemon.py` | V1: 24/7 signal scanner daemon |
| `paper_trader.py` | V1: Paper trading executor |
| `paper_trader_v2.py` | V2: Integrated paper trader (with metrics, kill switch, heartbeat) |
| `telegram_daemon.py` | Telegram bot (V1 + V2 commands) |
| `daemon_watchdog.py` | Auto-restart daemons, heartbeat monitoring |
| `show_status.py` | Compare V1 vs V2 side-by-side |
| `discover_symbols.py` | Symbol discovery daemon |
| `run_trader_ib.py` | IB Gateway trader (production) |
| `validation/walk_forward_validate.py` | Walk-forward validation for overfitting prevention |

### Core Modules
| File | Purpose |
|------|---------|
| `src/signals/unified_scorer.py` | Signal scoring engine (used by both V1 & V2) |
| `src/paper_trading/portfolio.py` | V1 portfolio management |
| `src/regime/market_regime.py` | V2: Market regime detection |
| `src/calendar/trading_calendar.py` | V2: Calendar filters (FOMC, CPI, NFP) |
| `src/data/alternative_data.py` | V2: Sentiment (Fear & Greed) |
| `src/monitoring/strategy_monitor.py` | V2: Strategy health monitoring |
| `src/backtest/backtest_engine_v2.py` | Walk-forward validation engine |

### Data Files
| File | Purpose |
|------|---------|
| `data/validated_watchlist.json` | Validated symbols (stocks + crypto) |
| `data/paper_trading.db` | V1: Paper trading database |
| `data/paper_trading_v2.json` | V2: Paper trading state |
| `data/signals.db` | Signal history database |
| `data/heartbeat_v2.json` | V2: Daemon heartbeat status |
| `data/heartbeat_trader.json` | V1: Trader daemon heartbeat |
| `data/heartbeat_telegram.json` | Telegram daemon heartbeat |
| `data/walk_forward_results.json` | Walk-forward validation results |
| `logs/paper_trader_v2.log` | V2: Trading logs |

## Environment Variables

```bash
ANTHROPIC_API_KEY=your-key           # For AI features
TELEGRAM_BOT_TOKEN=your-token        # Telegram bot
TELEGRAM_CHAT_ID=your-chat-id        # Telegram chat
IB_HOST=127.0.0.1                    # IBKR host
IB_PORT=7497                         # IBKR paper trading port
```

## Windows Tips

**Starting background processes**: Use PowerShell `Start-Process`, NOT `start /B`:
```powershell
# CORRECT - PowerShell
Start-Process -FilePath python -ArgumentList 'script.py' -WorkingDirectory 'C:\path\to\dir' -WindowStyle Hidden

# WRONG - bash interprets /B as drive B:/
start /B python script.py
```

**Stopping daemons**: Use the watchdog:
```bash
python daemon_watchdog.py --stop-all   # Stop all daemons
python daemon_watchdog.py --status     # Check status
```

## Timeframe Discovery (2026-01-06)

**Critical Finding**: Crypto on 4H timeframe = 61-80% win rate vs 31% on 5m!
- US stocks: 5m interval works (55-68% WR)
- Crypto: 4H interval required (61-80% WR)
- validated_watchlist.json has both `validated` (5m) and `validated_4h` (4H crypto)

## Recent Updates

- **2026-01-08**: FASE 6 - Added MetricsTracker for detailed trading analytics
- **2026-01-08**: FASE 5 - ATR-based trailing stops (1.5x stocks, 2.0x crypto, 2.5x leveraged)
- **2026-01-08**: FASE 4 - Kill switch (STOP_TRADING file), heartbeat, logging
- **2026-01-08**: FASE 3 - Walk-forward validation (validation/walk_forward_validate.py)
- **2026-01-08**: FASE 2 - Sector limits (max 2 quantum, max 2/sector)
- **2026-01-08**: FASE 1 - Realistic costs (breakeven 1.85%, dynamic spread/slippage)
- **2026-01-08**: Added `_load_state()` to V2 - positions now persist across restarts
- **2026-01-08**: Fixed `/signals` to show all recent signals (not just status='new')
- **2026-01-08**: Added entry_time to V2 positions and Telegram commands
- **2026-01-08**: Added memory system integration to V2 (TradeMemoryManager)
- **2026-01-08**: Created daemon_watchdog.py for auto-restart of daemons
- **2026-01-07**: Added V2 position_details to show_status.py for comparison
- **2026-01-07**: Fixed V2 current_positions bug (dict → list)
- **2026-01-07**: Added IBKR commission structure to V2 ($0.005/share)
- **2026-01-07**: Added V2 commands to telegram_daemon.py (/statusv2, /positionsv2, etc.)
- **2026-01-07**: Fixed timezone bug in trading_calendar.py (uses ET now)
- **2026-01-07**: Created show_status.py for V1 vs V2 comparison
- **2026-01-07**: Fixed bare `except:` statements (Python guideline compliance)
- **2026-01-06**: Fixed drawdown calculation bug (was using cash instead of equity)
- **2026-01-06**: Added crypto 4H to paper trader validated symbols
- **2026-01-06**: Created telegram_daemon.py for interactive commands
- **2026-01-05**: Discovered 4H timeframe superiority for crypto (61-80% WR)
- **2026-01-05**: Added interval parameter to unified scorer

## Telegram Commands

### V1 Commands
| Command | Description |
|---------|-------------|
| `/status` | V1 portfolio status (equity, P&L, positions) |
| `/positions` | V1 open positions list |
| `/pnl` | V1 P&L summary |
| `/trades` | V1 recent trades |
| `/signals` | Latest signals from scanner |

### V2 Commands
| Command | Description |
|---------|-------------|
| `/statusv2` | V2 portfolio status |
| `/positionsv2` | V2 open positions |
| `/pnlv2` | V2 P&L summary |
| `/tradesv2` | V2 recent trades |
| `/regime` | Current market regime |

## V2 Filters Explained

V2 uses multiple filters to avoid bad trades:

1. **Market Regime** (src/regime/market_regime.py)
   - BULL: Long positions allowed
   - BEAR: Short positions allowed
   - SIDEWAYS: Reduced position size

2. **Sentiment Filter** (src/data/alternative_data.py)
   - Fear & Greed Index (CNN)
   - Blocks trades at Extreme Greed/Fear
   - Separate crypto fear/greed index

3. **Calendar Filter** (src/calendar/trading_calendar.py)
   - FOMC days: Block all trading
   - CPI/NFP days: Wait until 10:00 AM ET
   - Earnings: Block 3 days before, 1 day after

4. **Strategy Health** (src/monitoring/strategy_monitor.py)
   - Monitors recent win rate
   - Reduces size during drawdown
   - Pauses after consecutive losses

5. **Signal Quality**
   - Only EXCELLENT or GOOD quality
   - Minimum score: |40|
