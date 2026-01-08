# Trading Bot - Claude Code Guidelines

## Project Overview

Python trading bot with autonomous capabilities via Claude Code + MCP servers.
Two paper trading systems: **V1** (daemon-based) and **V2** (integrated with advanced features).

**For system architecture and V1 vs V2 comparison, see `ARCHITECTURE.md`**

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
python daemon_watchdog.py                   # Auto-restart crashed daemons (monitoring loop)
python daemon_watchdog.py --status          # Check daemon status
python daemon_watchdog.py --start <name>    # Start specific daemon (trader_daemon, paper_trader, paper_trader_v2, telegram_daemon)
python daemon_watchdog.py --stop <name>     # Stop specific daemon
python daemon_watchdog.py --stop-all        # Stop all daemons
```

## Trading Rules (CRITICAL)

### Position Limits
- **V1**: Max 5 total (max 3 stocks, max 3 crypto)
- **V2**: Max 5 total (max 3 stocks, max 3 crypto)
- **Per position**: Max 20% of equity

### Entry Rules
- **V1**: Any LONG/SHORT signal from UnifiedSignalScorer
- **V2**: Only EXCELLENT/GOOD quality + score > 40

### Exit Rules
- **Stop Loss**: ATR-based (2x ATR), minimum 8%
- **Breakeven**: Stop moves to entry price at **+1.85%** profit (covers real costs)
- **Target**: +10-15%
- **Trailing Stop (V2)**: ATR-based multipliers by asset type:
  - Stocks: 1.5x ATR
  - Crypto: 2.0x ATR
  - Leveraged ETFs: 2.5x ATR
- **Time Stop**: 4 hours (optional)

### Circuit Breakers
- -5% daily loss = STOP ALL trading
- 3 consecutive losses = PAUSE
- **Kill Switch (V2)**: Create file `STOP_TRADING` in project root to halt all trading

### Calendar Filters (V2 only)
- **FOMC days**: No trading
- **CPI/NFP days**: Wait until after 10:00 AM ET
- **Earnings**: No trades 3 days before/1 day after

### Sector Limits (V2 only)
- **Max 2 per sector** (quantum, miners, EV, etc.)
- **Max 2 quantum stocks** (IONQ, RGTI, QBTS, ARQQ, QUBT - correlation ~0.85)
- **Max 1 leveraged ETF** (high risk)

### Market Hours (stocks only)
- Trading: 9:30 AM - 4:00 PM ET
- **BLOCK**: 9:30-10:00 (opening volatility)
- **BLOCK**: 12:00-13:00 (lunch, low liquidity)
- **BLOCK**: 15:45-16:00 (closing volatility)
- **BLOCK**: Friday after 14:00 (weekend risk)

### Commission Structure (V2 Realistic Costs)
- **Base**: $0.005/share (min $1, max 0.5%)
- **Spread**: Dynamic 0.01-0.50% (based on symbol liquidity and type)
- **Slippage**: Dynamic 0.01-1.00% (based on volume and ATR volatility)
- **Total estimated**: 0.15-1.50% per round-trip trade (depends on liquidity)

## Validated Symbols (57 Total)

**US Stocks (5m interval)**: 16 symbols with 55-68% win rate
- Quantum: IONQ, RGTI, QBTS, ARQQ, QUBT
- Leveraged: SOXS, LABD, TZA
- Others: HOOD, UPST, SPCE, etc.

**Crypto (4H interval)**: 16 symbols with 61-80% win rate
- ATOM-USD, AVAX-USD, NEAR-USD, SOL-USD, BTC-USD
- LINK-USD, DOT-USD, SAND-USD, AAVE-USD, etc.

**European Stocks (4H interval)**: 14 symbols with 53-79% win rate
- UK: HSBA.L, BA.L, RIO.L, BARC.L, RR.L, LLOY.L
- Spain: SAN.MC, TEF.MC (79% WR!), BBVA.MC, IBE.MC
- France: BNP.PA
- Germany: RWE.DE
- Italy: ENEL.MI (75% WR), UCG.MI

**Asian Stocks (1H interval)**: 11 symbols with 63-94% win rate
- Japan (4): 9432.T (NTT, 94.1% WR!), 9984.T, 6861.T, 8306.T
- Singapore (3): D05.SI, U11.SI (90% WR), O39.SI
- Hong Kong (3): 1810.HK, 1211.HK, 3690.HK
- India (1): TCS.NS (78.6% WR)

## European Market Hours

| Exchange | Local Hours | ET Hours | Symbols |
|----------|-------------|----------|---------|
| LSE (London) | 08:00-16:30 | 03:00-11:30 | HSBA.L, BA.L, RIO.L, etc. |
| XETRA (Frankfurt) | 09:00-17:30 | 03:00-11:30 | RWE.DE |
| BME (Madrid) | 09:00-17:30 | 03:00-11:30 | SAN.MC, TEF.MC, etc. |
| Euronext (Paris) | 09:00-17:30 | 03:00-11:30 | BNP.PA |
| Borsa (Milan) | 09:00-17:30 | 03:00-11:30 | ENEL.MI, UCG.MI |

**Trading Schedule (24h coverage)**:
- 00:00-03:00 ET: Crypto (4H) + Asia (1H)
- 03:00-09:30 ET: Europe (4H)
- 09:30-16:00 ET: US Stocks (5m)
- 16:00-00:00 ET: Crypto (4H) + Asia (1H)

## Asian Market Hours

| Exchange | Local Hours | ET Hours | Symbols | Note |
|----------|-------------|----------|---------|------|
| TSE (Japan) | 09:00-15:00 JST | 19:00-01:00 | 9432.T, 9984.T, 6861.T, 8306.T | Lunch: 21:30-22:30 ET |
| SGX (Singapore) | 09:00-17:00 SGT | 20:00-04:00 | D05.SI, U11.SI, O39.SI | Safe: 20:30-03:30 ET |
| HKEX (Hong Kong) | 09:30-16:00 HKT | 21:30-04:00 | 1810.HK, 1211.HK, 3690.HK | Lunch: 00:00-01:00 ET |
| NSE (India) | 09:15-15:30 IST | 22:45-05:00 | TCS.NS | Safe: 23:15-04:30 ET |

**CRITICAL**: Asian markets trade during US NIGHT. Max 3 Asian positions.

## European Trading Rules

**CRITICAL**: European stocks MUST use 4H timeframe (5m has high WR but poor PF on out-of-sample test).

**Validation Commands**:
```bash
python validation/european_oos_validation.py --interval 4h --save  # Validate EU symbols
python analysis/european_4h_analysis.py --save                      # Run 4H backtest
python analysis/european_market_analysis.py --all --save            # Full EU analysis
```

**Top European Performers (by OOS profit factor)**:
| Symbol | Name | WR | PF | Sector |
|--------|------|-----|-----|--------|
| TEF.MC | Telefonica | 78.6% | 3.04 | Telecom |
| BA.L | BAE Systems | 64.3% | 2.56 | Defense |
| RIO.L | Rio Tinto | 63.6% | 2.43 | Mining |
| ENEL.MI | Enel | 75.0% | 2.14 | Utilities |
| RR.L | Rolls-Royce | 66.7% | 2.10 | Aerospace |
| SAN.MC | Santander | 57.1% | 1.56 | Banking |

## Asian Trading Rules

**CRITICAL**: Asian stocks use 1H timeframe. Markets trade during US night (19:00-05:00 ET).

**Position Limits**:
- Max 3 Asian positions
- Auto-close 10 min before each market closes
- Max 2 per sector (e.g., max 2 Singapore banks)

**Top Asian Performers (by profit factor)**:
| Symbol | Name | WR | PF | Market | Hours ET |
|--------|------|-----|-----|--------|----------|
| 9432.T | NTT | **94.1%** | **4.89** | TSE | 19:00-01:00 |
| U11.SI | UOB | **90.0%** | **2.51** | SGX | 20:00-04:00 |
| O39.SI | OCBC Bank | 88.9% | 1.46 | SGX | 20:00-04:00 |
| D05.SI | DBS Bank | 88.2% | 1.70 | SGX | 20:00-04:00 |
| TCS.NS | TCS | 78.6% | 1.20 | NSE | 22:45-05:00 |
| 1810.HK | Xiaomi | 64.0% | 1.72 | HKEX | 21:30-04:00 |
| 1211.HK | BYD | 66.7% | 1.70 | HKEX | 21:30-04:00 |
| 9984.T | SoftBank | 67.5% | 1.46 | TSE | 19:00-01:00 |
| 6861.T | Keyence | 73.9% | 1.55 | TSE | 19:00-01:00 |
| 8306.T | Mitsubishi UFJ | 76.9% | 1.29 | TSE | 19:00-01:00 |
| 3690.HK | Meituan | 63.0% | 1.29 | HKEX | 21:30-04:00 |

**Lunch Breaks**:
- **Japan (TSE)**: 21:30-22:30 ET - No trading
- **Hong Kong (HKEX)**: 00:00-01:00 ET - No trading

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
- European stocks: 4H interval required (53-79% WR)
- validated_watchlist.json has `validated` (5m), `validated_4h` (crypto), `validated_europe_4h` (European)

## Recent Updates

- **2026-01-08**: Added 11 Asian symbols (Japan, Singapore, Hong Kong, India) on 1H timeframe (63-94% WR)
- **2026-01-08**: Real breakeven: stop moves to entry when net P&L >= $0 (after commissions)
- **2026-01-08**: Skip close if same direction signal pending (avoids double commission)
- **2026-01-08**: Auto-close positions 10 min before market close (EU + Asia)
- **2026-01-08**: Added VALE (Brazil) as emerging market ADR on 1H
- **2026-01-08**: Enhanced Telegram `/positions` display: status badges (🔒 trailing, ✅ BE, ⚡ warning), targets, EU/US split
- **2026-01-08**: Improved daemon_watchdog: added `--start`/`--stop` for individual daemons, now manages paper_trader.py
- **2026-01-08**: Fixed V2 realized P&L calculation (now uses trades_history)
- **2026-01-08**: Added 14 European symbols validated on 4H timeframe (53-79% WR)
- **2026-01-08**: Created european_oos_validation.py for European symbol validation
- **2026-01-08**: European market analysis: UK, Germany, Spain, France, Italy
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

## Metrics Tracking (V2 only)

```bash
python paper_trader_v2.py --metrics        # Ver métricas en terminal
python paper_trader_v2.py --save-metrics   # Guardar a JSON
```

**Métricas disponibles:**
| Dimensión | Qué mide |
|-----------|----------|
| By Quality | Win rate para EXCELLENT vs GOOD vs FAIR |
| By Category | Win rate para stocks vs crypto vs leveraged |
| By Sector | Win rate para quantum vs miners vs EV |
| MFE/MAE | Maximum Favorable/Adverse Excursion |

**Archivo de datos:** `data/metrics_v2.json`

## Quick Diagnostics

### "¿El bot está corriendo?"
```bash
python daemon_watchdog.py --status
cat data/heartbeat_v2.json
```

### "¿Por qué no entra trades?"
```bash
python paper_trader_v2.py --status
# Verificar: Positions (¿Ya tiene 6?), Kill switch, Regime, Health
```

### "¿Cómo va el performance?"
```bash
python paper_trader_v2.py --metrics
python show_status.py                      # V1 vs V2 comparison
```

### "¿Mis símbolos tienen overfitting?"
```bash
python validation/walk_forward_validate.py --all --save
```

## Known Issues & Gotchas

### Comportamientos Esperados (NO son bugs)

| Comportamiento | Explicación |
|----------------|-------------|
| "Sector limit reached" | Normal, máximo 2 posiciones por sector |
| "Kill switch active" | Archivo `STOP_TRADING` existe en project root |
| "Regime filter: SIDEWAYS" | V2 reduce tamaño en mercado lateral |
| "Calendar filter: FOMC" | V2 no tradea en días FOMC |
| Pocas entradas en V2 | Normal, V2 solo acepta EXCELLENT/GOOD |
| "Max stock positions" | V1/V2 tienen límites separados (3+3) |
| "Asian market closed" | Normal, cada mercado asiático tiene horario diferente |
| "Skip close - signal pending" | Normal, evita doble comisión si hay señal para reabrir |

### Límites Hardcodeados (NO modificar sin backtest)

| Constante | Valor | Por qué |
|-----------|-------|---------|
| `BREAKEVEN` | Real BE | Stop a entry cuando P&L neto >= $0 (después de comisiones) |
| `MAX_POSITIONS` | 5 | Max 3 stocks, max 3 crypto |
| `MAX_PER_SECTOR` | 2 | Evita correlación |
| `MAX_QUANTUM_STOCKS` | 2 | Correlación ~0.85 entre quantum stocks |
| `MAX_LEVERAGED_ETFS` | 1 | Alto riesgo (3x apalancamiento) |
| `MAX_EUROPEAN_POSITIONS` | 3 | Límite separado para Europa (4H) |
| `MAX_ASIAN_POSITIONS` | 3 | Límite separado para Asia (1H) |
| `MAX_EMERGING_POSITIONS` | 1 | Solo VALE por ahora |
| `MIN_SCORE` | 40 | Filtro de calidad |

### Troubleshooting Rápido

| Síntoma | Diagnóstico | Solución |
|---------|-------------|----------|
| Bot no entra trades | Kill switch activo | `rm STOP_TRADING` |
| Bot no entra trades | Regime SIDEWAYS | Esperar cambio de régimen |
| Bot no entra trades | Ya tiene 5 posiciones | Esperar que cierren |
| "Error fetching data" | yfinance rate limit | Esperar 1 min, reintenta auto |
| Telegram no responde | Daemon caído | `python telegram_daemon.py` |
