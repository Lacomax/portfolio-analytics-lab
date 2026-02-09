# Trading Bot - Claude Code Guidelines

## Project Overview

Python trading bot for paper trading with 5 portfolio strategies.
**Paper Trading V4**: 5 portfolios (CON/HYBRID/SMART/CARVER/MAX) - **PRODUCTION VERSION**
**2026-02-05**: V3 archived to `archive/v3_deprecated_2026-02-05/`
**2026-01-22**: AGGRESSIVE and REDDIT eliminated based on performance analysis.

**Documentation**:
- `TODO.md` - **Backlog and next sprint priorities**
- `ROADMAP.md` - Project roadmap and strategic goals
- `docs/CHANGELOG.md` - Complete update history
- `docs/portfolios.md` - Detailed portfolio strategies
- `docs/configuration.md` - Complete config.yaml reference
- `docs/data_sources.md` - IBKR + Yahoo setup guide
- `docs/CLAUDE_BEST_PRACTICES_2026-01-20.md` - Claude collaboration tips
- `docs/REDDIT_RESEARCH_2026-01-24.md` - **Community research & trading quotes**
- `docs/CPCV_OPTIMIZATION_RESULTS_2026-01-27.md` - **CPCV full 864-combo optimization results**

---

## Quick Commands

```bash
# DASHBOARD (Real-time Web UI)
streamlit run dashboard_app.py                 # Start dashboard (http://localhost:8501)
start_dashboard.bat                            # Windows: Start dashboard
# Auto-refreshes every 60 seconds

# V4 PAPER TRADING (5 portfolios: CON/HYBRID/SMART/CARVER/MAX) - PRODUCTION
python paper_trader_v4.py                      # Run V4 (auto mode, 5min scan)
python paper_trader_v4.py --status             # Portfolio status
python paper_trader_v4.py --reset              # Reset all portfolios
python paper_trader_v4.py --capital 20000      # Custom capital
python paper_trader_v4.py --interval 60        # Custom scan interval
# Note: V4 uses shared src/core modules for backtest/production parity
# V3 archived to archive/v3_deprecated_2026-02-05/

# IB LIVE V4 TRADER (src/core integrated, 3-layer stop protection stocks+futures, software stops spot crypto)
python ib_live_v4.py                           # Run CARVER (default)
python ib_live_v4.py --portfolio SMART         # Run specific portfolio
python ib_live_v4.py --status                  # Show status
python ib_live_v4.py --dry-run                 # Log decisions, no orders
python ib_live_v4.py --capital 20000           # Custom virtual equity
python ib_live_v4.py --close-all               # Close all IB positions + reset
python ib_live_v4.py --reset                   # Reset state file only (no IB)

# IB LIVE INDEPENDENT TRADER — ARCHIVED (v3.36.0)
# Moved to archive/ib_live_legacy_2026-02-07/
# Superseded by ib_live_v4.py (3-layer stop protection)

# TELEGRAM BOT
python telegram_daemon.py                      # Start Telegram bot

# DAEMON MANAGEMENT
python daemon_watchdog.py                      # Auto-restart daemons
python daemon_watchdog.py --status             # Check status
python daemon_watchdog.py --stop-all           # Stop all
python daemon_watchdog.py --restart-all        # Restart all (after code changes)
python daemon_watchdog.py --kill-zombies       # Kill zombies (after battery loss)
python daemon_watchdog.py --health-check       # System health

# VALIDATION
python scripts/weekly_symbol_validator.py      # Validate symbols
python scripts/weekly_symbol_validator.py --notify  # With Telegram report

# ANALYSIS
python cli/scan.py simple                      # Quick signal scan
python cli/status.py --full                    # Full system status
python cli/status.py --health --fix            # Health check + auto-fix
python cli/stats.py                            # Full trade statistics
python cli/stats.py --summary                  # Portfolio comparison
python cli/stats.py --portfolio CON            # Single portfolio stats
python cli/stats.py --region                   # Region breakdown
python cli/stats.py --daily                    # Daily breakdown

# BACKTEST
python backtests/backtest_production_v2.py     # Full 4-portfolio backtest
python backtests/backtest_6portfolios.py       # Quick 3-month crypto (legacy)
python backtests/backtest_parametric.py --all  # Run all parametric tests
```

---

## Five Portfolio Architecture

| Portfolio | Quality | Score | Key Feature |
|-----------|---------|-------|-------------|
| **CONSERVATIVE** | EXCELLENT/GOOD | > 45 | All defensive filters, no quantum |
| **HYBRID** | EXCELLENT/GOOD | >= 40 | CARVER (stocks) + SMART (crypto) |
| **SMART** | EXCELLENT/GOOD | > 45 | CON filters + A1-A5 enhancements |
| **CARVER** | EXCELLENT/GOOD | > 45 | ATR sizing + Half-Kelly + Regime |
| **MAX** | EXCELLENT/GOOD | >= 40 | CPCV-optimized, 22 symbols, crypto-focused |

**Note**: AGGRESSIVE and REDDIT portfolios were eliminated on 2026-01-22. MAX portfolio added on 2026-01-27 with CPCV optimization.

**Shared features**: $10K capital, same fees, ATR trailing stops, correlation filter (0.70 stocks, 0.90 crypto), smart cooldown (3 losses > $3 = 30min pause), R:R >= 1.2

**Details**: See `docs/portfolios.md` for complete strategy descriptions.

---

## Trading Rules (Critical)

### Position Limits (Updated 2026-02-09)
- **Max total**: 10 positions per portfolio
- **Max stocks**: 9 positions total
- **Max US stocks**: 2 positions (limited due to 23.5% WR)
- **Max international**: 7 positions (prioritized: 55.8% WR, +$3,934)
- **Max crypto**: 4 positions (spot + crypto futures share same pool, all days)
- **Max futures**: 4 positions (CME index/commodity/volatility/rates, separate pool)
- **Max forex**: 3 positions (major pairs, separate pool)
- **Per position**: Max 20% of equity, min $200 value

### Market Priority (Scanner Order)
Based on performance analysis:
1. **International** (European/Asian) - Best performer
2. **Leveraged ETFs** - Profitable
3. **Crypto** - By tier (BTC/ETH first)
4. **US stocks** - Evaluated last (worst performer)

### Exit Rules
- **Stop Loss**: 1.5-2.5x ATR (volatility-adaptive)
- **Breakeven**: +0.75% profit → stop moves to entry
- **Trailing Stop**: 2.0x ATR (stocks), 1.5x ATR (crypto - tighter), 3.0x ATR (leveraged ETFs) (per config.yaml)
- **Tiered Trailing**: Tightens at +1.5% (1.0x ATR) and +3% (0.75x ATR)
- **Target**: 3x ATR from entry
- **Time Exit (Crypto)**: Auto-exit after 24 hours (analysis showed longer holds = larger losses)
- **Signal-Aware** (HYBRID/SMART/CARVER): Re-evaluates signal before exit, can reset trailing stop (max 2 resets)

### Circuit Breakers
- Daily loss -2% → Halt entries
- Weekly loss -5% → Halt entries
- Max drawdown -10% → Halt indefinitely
- VIX > 35 → No new entries
- Portfolio heat > 6% → No new entries

**Details**: See `docs/configuration.md` for all thresholds and config values.

---

## Real-Time Dashboard (NEW!)

**Web UI**: http://localhost:8501 (auto-refreshes every 60s)

### Features (Phase 1 MVP)

| Feature | Description |
|---------|-------------|
| **Portfolio Comparison** | Side-by-side metrics for all 5 portfolios |
| **Open Positions** | Real-time P&L, stop loss, breakeven status |
| **Equity Curves** | Interactive time-series charts (Plotly) |
| **Auto-Refresh** | Updates every 60 seconds automatically |

### Quick Start

```bash
# Install dependencies
pip install -r requirements-dashboard.txt

# Start dashboard
streamlit run dashboard_app.py       # Opens at http://localhost:8501

# Or use batch script (Windows)
start_dashboard.bat
```

### Dashboard Tabs (Phase 1)

- **Overview**: Portfolio comparison + equity curves + positions

**Coming in Phase 2-4**:
- Trade history with filters
- Signal monitoring (CHSK flags)
- Risk metrics (Sortino, VaR)
- Win rate heatmaps
- Region/symbol breakdown
- Alert banners (kill switch, circuit breakers)

**Full docs**: See `DASHBOARD_README.md`

---

## Key Files

### Main Executables
| File | Purpose |
|------|---------|
| `paper_trader_v4.py` | V4: 5-portfolio trader (PRODUCTION, uses src/core for backtest parity) |
| `ib_live_v4.py` | **IB Live V4**: src/core integrated, 3-layer stop protection |
| ~~`paper_trader_ib_live.py`~~ | Archived to `archive/ib_live_legacy_2026-02-07/` |
| `telegram_daemon.py` | Telegram bot |
| `daemon_watchdog.py` | Daemon manager |
| `dashboard_app.py` | **NEW**: Real-time web dashboard (Streamlit) |

### Configuration
| File | Purpose |
|------|---------|
| `config.yaml` | **Single source of truth** - all constants |
| `src/config.py` | Config loader + dataclass definitions |

**⚠️ IMPORTANT**: When adding fields to `config.yaml`, also update the corresponding dataclass in `src/config.py`. The dataclasses (`PositionConfig`, `RiskConfig`, etc.) must have matching fields or the bot will crash with `AttributeError`.

### Data Files
| File | Purpose |
|------|---------|
| `data/paper_trading_v4.json` | V4 portfolio state (5 portfolios including MAX) |
| `data/paper_trading_v3.json` | V3 portfolio state (historical reference) |
| `data/paper_trading_ib_live.json` | IB Live state (legacy) |
| `data/ib_live_v4.json` | IB Live V4 state |
| `data/v4_signals.json` | Real-time scanned signals |
| `data/v4_decisions.jsonl` | V4 decisions log |
| `data/v3_signals.json` | V3 signals (historical reference) |
| `data/v3_decisions.jsonl` | V3 decisions log (historical reference) |
| `data/validated_watchlist.json` | Validated symbols (79 total) |
| `logs/paper_trader_v4.log` | V4 trading logs |
| `logs/paper_trader_v3.log` | V3 trading logs (historical reference) |

### CLI Tools
| Tool | Purpose |
|------|---------|
| `cli/scan.py` | Market scanning |
| `cli/status.py` | System status |
| `cli/trade.py` | Manual trading |
| `cli/symbols.py` | Symbol management |
| `cli/stats.py` | Trade statistics by portfolio/region/day |

### Dashboard (NEW)
| File | Purpose |
|------|---------|
| `dashboard_app.py` | Main Streamlit app |
| `src/dashboard/data_loader.py` | Data loading + caching utilities |
| `requirements-dashboard.txt` | Dashboard dependencies |
| `DASHBOARD_README.md` | Full dashboard documentation |

### Analysis & Backtest
| Tool | Purpose |
|------|---------|
| `backtests/backtest_production_v2.py` | Production backtest (4 portfolios) |
| `backtests/backtest_parametric.py` | Parametric testing |
| `scripts/profile_performance.py` | Performance profiling |
| `scripts/analyze_trade_patterns.py` | Pattern analysis |

### Analytics & Risk (v3.42.0)
| Module | Purpose |
|--------|---------|
| `src/analytics/tca.py` | Transaction cost analysis (slippage calculations) |
| `src/risk/var_calculator.py` | VaR/CVaR calculator (dynamic risk thresholds) |

### Futures & Forex Support (v3.44.0)
| Module | Purpose |
|--------|---------|
| `src/core/futures_registry.py` | Contract specs registry (11 futures + 4 forex), single source of truth |
| `src/core/futures_roll.py` | Pure auto-roll logic (4 expiry rules, monthly + quarterly cycles) |

---

## Telegram Commands

| Command | Description |
|---------|-------------|
| `/status` | 6 portfolio comparison (incl IB Live) |
| `/positions` | Open positions with P&L at stop |
| `/trades` | Trade history |
| `/signals` | Real-time signals (flags: CHSK) |
| `/regime` | Market regime + VIX + Sector momentum |
| `/metrics` | Unified metrics table (stats + alpha decay, incl IB) |
| `/daily [N]` | Daily P&L breakdown (incl IB) |
| `/slippage` | Transaction cost analysis (slippage by portfolio/symbol/hour) |
| `/analyze SYM` | Full symbol analysis |
| `/calendar` | Market hours & events |
| `/close SYM` | Close position |
| `/close SYM IB` | Close IB Live position |
| `/pause` `/resume` | Kill switch |
| `/help` | Show commands |

**Signal Flags** (in `/signals` output):
- **lowercase** (c/h/s/k/m) = Portfolio currently holds a position
- **.** = Passes scan checks (entry pipeline will attempt on next cycle)
- **-** = Signal too weak / no entry criteria met
- **!** = Correlation block
- **\*** = Max positions reached
- **EUR** = Insufficient cash
- **#** = Risk halt (circuit breaker or VIX halt)
- **~** = Temporal pause (cooling period or EOD near close)
- Legend: c=CON, h=HYB, s=SMART, k=CARVER, m=MAX

---

## Signal Scoring

**Score Range**: -100 to +100
- `+40 to +100` = STRONG_LONG
- `+15 to +39` = LONG
- `-14 to +14` = NEUTRAL
- `-39 to -15` = SHORT
- `-100 to -40` = STRONG_SHORT

**Entry Quality**: EXCELLENT (>=60) > GOOD (>=40) > FAIR (>=20) > POOR (<20)

---

## P&L Calculation (Important)

| Field | Formula | Description |
|-------|---------|-------------|
| **Realized** | Σ (exit - entry) × shares | GROSS from closed trades (price only) |
| **Unrealized** | Σ (current - entry) × shares | GROSS from open positions (price only) |
| **Fees** | All entry + exit + estimated | ALL broker fees |
| **Total** | Realized + Unrealized - Fees | NET P&L (includes estimated exit fees) |
| **Equity** | $10,000 + Total | Current equity |

**Note**: Total is already NET estimated P&L (includes estimated exit fees for open positions).

---

## Quick Diagnostics

### Is the bot running?
```bash
python daemon_watchdog.py --status
cat data/heartbeat_v4.json
```

### Why no entries?
```bash
# Check positions, kill switch, regime
cat data/paper_trading_v4.json | python -m json.tool

# Check recent decisions
tail -20 data/v4_decisions.jsonl
grep '"type":"SKIP"' data/v4_decisions.jsonl | tail -5
```

### Performance check
```bash
python paper_trader_v4.py --status
# Or use Telegram: /status
```

### View decisions log
```bash
# All decisions
cat data/v4_decisions.jsonl

# Filter by type
grep '"type":"ENTER"' data/v4_decisions.jsonl
grep '"type":"SKIP"' data/v4_decisions.jsonl
grep '"type":"EXIT"' data/v4_decisions.jsonl

# Count by type
cat data/v4_decisions.jsonl | grep -o '"type":"[^"]*"' | sort | uniq -c
```

### Telegram not responding?
```bash
# Check if process exists
python daemon_watchdog.py --status

# Check logs for errors
tail -50 logs/telegram_daemon.log

# Common errors:
# - "NoneType can't be used in 'await'" → Scheduled job not async
# - "KILL SWITCH ACTIVE" → Delete STOP_TRADING file or /resume
```

### Signals stale (old scan time)?
```bash
# Check V4 logs for errors
tail -50 logs/paper_trader_v4.log

# Common causes:
# - "KILL SWITCH ACTIVE" → /resume or delete STOP_TRADING
# - "AttributeError" → Check src/config.py dataclass matches config.yaml
# - "CRITICAL: consecutive cycle errors" → Bot halted, needs restart
```

### IB Live stop orders missing?
```bash
# IB Live V4 has 3-layer automatic stop protection for STOCKS/ETFs + phantom defense:
# L1: Immediate recovery on modify failure (60s)
# L2: OrderMonitor background health checks (120s, max 5 retries)
# L3: IB error event callbacks (~1s)
# L4: Reconciliation auto-removes phantom positions after 3 consecutive misses
# No stock/ETF position is ever unprotected for more than 2 minutes.
#
# SPOT CRYPTO uses SOFTWARE-MANAGED stops (v3.40.0):
# - IB does NOT support bracket orders for spot crypto (Error 10292)
# - Exit engine checks position.stop_loss vs current_price every ~60s cycle
# - If ib_live_v4.py crashes, spot crypto positions are UNPROTECTED
# - Use Telegram /close SYM IB or IB Client Portal to manually close spot crypto
#
# CRYPTO FUTURES (MET-FUT) use HARDWARE STOPS (v3.43.0):
# - CME regulated futures support IB bracket orders (no Error 10292)
# - Same 3-layer stop protection as stocks/ETFs (L1/L2/L3)
# - EU clients can trade ETH exposure via CME Micro Ether with full stop protection

# Check V4 logs for stop recovery events:
tail -100 logs/ib_live_v4.log | grep "ORPHAN\|PROTECT\|SYNC"

# Legacy paper_trader_ib_live.py archived to archive/ib_live_legacy_2026-02-07/

# Manual replacement stops (use ib_async, NOT ib_insync):
python -c "
from ib_async import IB, Stock, Order
ib = IB()
ib.connect('127.0.0.1', 4002, clientId=99)  # Use clientId != 10 (V4's ID)

# Example: Trailing stop for LONG position
contract = Stock('GOOGL', 'SMART', 'USD')
contract.primaryExchange = 'NASDAQ'
ib.qualifyContracts(contract)
order = Order(action='SELL', totalQuantity=6, orderType='TRAIL', auxPrice=1.50, tif='GTC')
trade = ib.placeOrder(contract, order)
print(f'Order {trade.order.orderId}: {trade.orderStatus.status}')
ib.disconnect()
"

# Order types:
# - orderType='STP' + auxPrice=340.0 → Fixed stop at $340
# - orderType='TRAIL' + auxPrice=1.50 → Trailing stop, $1.50 from price
# - action='SELL' for LONG positions, 'BUY' for SHORT positions
```

### IB Live V4 daemon not running / keeps dying?
```bash
# v3.30.1 resilience: The daemon should NEVER die silently.
# - Infinite retry on IB connection failure (exponential backoff, no max attempts)
# - Connection health check every 10 cycles (configurable: connection_check_cycles)
# - OrderMonitor thread death detection + automatic restart
# - Each main loop action wrapped in individual try/except (one failure won't crash all)
# - Windows SIGBREAK support (SIGTERM does not work on Windows)
# - Heartbeat reports status: running / connecting / reconnecting / error

# Check heartbeat status:
cat data/heartbeat_ib_live_v4.json

# Check for reconnection events:
tail -200 logs/ib_live_v4.log | grep "CONNECT\|HEALTH\|reconnect"

# Check for OrderMonitor thread restarts:
tail -200 logs/ib_live_v4.log | grep "OrderMonitor thread died"

# Check for frozen OrderMonitor (alive but not checking):
# The order_monitor.seconds_since_last_check property detects this.
tail -200 logs/ib_live_v4.log | grep "MONITOR"

# IB farm status messages (2104/2106/2107/2108/2119/2158) are now INFO, not ERROR.
# These are normal IB Gateway messages and do NOT indicate a problem.
tail -100 logs/ib_live_v4.log | grep "Farm Status"
```

### IB paper account has stale positions?
```bash
# Option 1: Programmatic close + reset (recommended)
python ib_live_v4.py --close-all

# Option 2: Reset state only (if IB account already clean)
python ib_live_v4.py --reset

# Option 3: IB Client Portal reset (nuclear - resets entire paper account)
# Login → Settings → Paper Trading → Reset Account
```

### IB Live phantom positions (in state but not in IB)?
```bash
# v3.39.6: Phantom positions are now auto-detected and auto-removed.
# A phantom occurs when an order is rejected by IB but the bot recorded
# state before confirming the fill (fixed: wait_for_fill now required).

# Reconciliation checks every cycle and auto-removes after 3 consecutive misses:
tail -100 logs/ib_live_v4.log | grep "RECONCILE\|phantom"

# Orphan recovery stops after 5 failures per position:
tail -100 logs/ib_live_v4.log | grep "ORPHAN.*STOPPING"

# Manual check: compare state vs IB positions
python ib_live_v4.py --status

# Note: Only 8 cryptos work on IB: AAVE, ADA, AVAX, BCH, BTC, LINK, LTC, SOL
# BNB-USD is NOT available. EUR-based paper accounts may not support crypto at all.
```

### IB Gateway Required Settings

Configure these in Gateway UI (Edit → Configuration → API → Settings):

1. **Enable "ActiveX and Socket Clients"** — allows API connections
2. **Disable "Read-Only API"** — allows order placement
3. **Check ALL "Bypass Order Precautions for API orders"** — prevents precaution popups blocking orders
4. **Socket port**: 4002 (paper) / 4001 (live)
5. **Allocate 4000 MB memory** (Edit → Configuration → Lock and Exit → Memory Allocation)
6. **Disable "Auto-Logoff" timer** (Edit → Configuration → Lock and Exit)
7. **Optional (TWS 10.28+)**: Enable "Maintain and resubmit orders when connection is restored"

For automated Gateway startup via IBC, see `ibc/config.ini.template` and `start_gateway_ibc.bat`.

---

## Configuration Quick Reference

**See `docs/configuration.md` for complete reference.**

### Key Config Sections

```yaml
# Position limits
positions:
  max_total: 10
  max_position_pct: 0.20
  min_position_value: 200       # Reject positions < $200

# Risk management
risk:
  correlation_threshold: 0.70        # Stocks
  crypto_correlation_threshold: 0.90 # Crypto
  min_rr_ratio: 1.2

# Circuit breakers
circuit_breakers:
  daily_loss_pct: -0.02
  vix_halt_threshold: 35
  portfolio_heat_pct: 0.06

# VIX thresholds
vix_thresholds:
  complacent: 15
  elevated: 25
  panic: 35

# Data sources
data_source:
  primary: "auto"    # 'ibkr', 'yahoo', or 'auto'
  fallback:
    enabled: true
```

### Portfolio-Specific

```yaml
# SMART (A1-A5)
smart:
  partial_exit_pct: 2.5      # A1: 50% at +2.5%
  momentum_bars: 0           # A2: DISABLED (backtest showed -$426)
  volume_multiplier: 1.3     # A3: Volume filter
  max_hold_hours: 48         # A4: Time exit

# CARVER (Volatility Targeting)
carver:
  atr_risk_pct: 0.01        # Risk 1% per trade
  kelly_enabled: true
  kelly_min_trades: 20

# Note: REDDIT config removed (portfolio eliminated 2026-01-22)
```

---

## Data Sources

**See `docs/data_sources.md` for complete IBKR setup.**

### Priority Order
1. **IBKR** - Real-time (requires subscriptions)
2. **Yahoo Finance** - Free fallback (15-min delay stocks, real-time crypto)

### Current Setup (Paper Trading)
```yaml
# config.yaml
data_source:
  primary: "yahoo"    # Free, sufficient for swing trading
  fallback:
    enabled: false
```

### Future (Live Trading)
- **Option 1**: IBKR subscriptions (~$12/month US+crypto)
- **Option 2**: QuantConnect (~$40/month includes data + execution)

---

## Validated Symbols (91 Total)

**US Stocks (5m)**: BA, BBAI, CTEV, GE, HUBS, HUT, LC, MRNA, NUAI, OSCR, QBTS, RGTI, UPST, etc.

**Crypto (4H)**: BTC-USD, ETH-USD, SOL-USD, ATOM-USD, NEAR-USD, DOT-USD, AVAX-USD, LINK-USD, etc.

**Crypto Futures (4H)**: MET-FUT (CME Micro Ether, 0.1 ETH/contract)

**CME Futures (4H)**: MES-FUT, MNQ-FUT, MGC-FUT, MCL-FUT, VX-FUT, SIL-FUT, NG-FUT, FESX-FUT, 10Y-FUT

**Forex (4H)**: EURUSD-FX, GBPUSD-FX, USDJPY-FX, AUDUSD-FX

**European (4H)**: BA.L, RIO.L, BARC.L, TEF.MC, SAN.MC, BNP.PA, ENEL.MI, SAP.DE, etc.

**Asian (1H)**: 9432.T, 9984.T, D05.SI, U11.SI, 1810.HK, TCS.NS, etc.

**Full list**: See `data/validated_watchlist.json`

---

## Environment Variables

```bash
TELEGRAM_BOT_TOKEN=your-token
TELEGRAM_CHAT_ID=your-chat-id
```

---

## Windows Daemon Management

```powershell
# Start (hidden)
Start-Process python -ArgumentList 'paper_trader_v4.py' -WindowStyle Hidden
Start-Process python -ArgumentList 'telegram_daemon.py' -WindowStyle Hidden

# Stop
python daemon_watchdog.py --stop-all

# Restart after code changes
python daemon_watchdog.py --restart-all
```

---

## Recent Major Updates

**2026-02-09**: IB Live entry retry + futures/forex loading (v3.44.7) — `_execute_entry()` now waits one extra `bracket_order_timeout` for repriced orders (Error 399, status "Submitted"/"PreSubmitted") before cancelling, `_load_validated_symbols()` loads `validated_futures_4h` + `validated_forex_4h` (same fix as paper_trader_v4.py v3.44.5)
**2026-02-09**: Futures margin-based sizing (v3.44.6) — `calculate_futures_size()` now compares margin (not notional) against equity cap, fixes MGC/MES/MCL/10Y/MET all showing 0 contracts at $10K equity (was comparing $29K notional vs $2K cap = 0, now $2K/$1.5K margin = 1 contract), Telegram sent log at `data/telegram_sent.log` for debugging
**2026-02-09**: Scanner + IB Live 5-bug fix (v3.44.5) — Scanner now loads `validated_futures_4h` (9 CME) + `validated_forex_4h` (4 forex), `/signals` shows FUTUROS CME + FOREX sections, SHORT signals no longer show misleading "." flag, IB fractional shares Error 10243 fixed (`int(shares)` for all non-crypto), IB international stock prices converted to USD before order placement, closed markets hidden from `/signals`
**2026-02-09**: M2K-FUT removal + currency conversion fix (v3.44.3) — M2K-FUT removed from watchlist (notional $13,358 > 20% cap at current equity), CORRELATED_PAIRS simplified to 2-way MES↔MNQ, international stock prices now converted from local currency to USD via `get_fx_rate()` in entry/exit pipelines (fixes MTN.JO 18501 ZAR treated as $18501 USD), 91 symbols
**2026-02-09**: Futures multiplier fix + heat equity sync (v3.44.2) — `multiplier: float = 1.0` field on Position/Trade dataclasses, all `shares * price` calculations now `shares * price * multiplier` (fixes MET-FUT showing $10,208 instead of $1,021), Telegram heat uses stored equity from state file (fixes 5.9% vs 6.0% discrepancy causing false `#` flags), affects entry cost/exit cash/P&L/equity/heat/caps/notifications across 9 files
**2026-02-09**: IB Live V4 exit fill confirmation (v3.44.1) — `_execute_full_exit()` returns bool + `wait_for_fill(15s)`, actual IB fill price for P&L, new CLOSING state prevents duplicate close orders, GTC TIF for manual/roll/crypto closes, reconciliation skips recently closed (300s), unfilled closes kept in state with Telegram notification
**2026-02-09**: 10 CME Futures + 4 Forex Pairs (v3.44.0) — `futures_registry.py` contract specs, `FuturesContractSpec`/`ForexPairSpec` frozen dataclasses, `AssetType.FUTURES`/`FOREX`, separate position pools (max_futures:4, max_forex:3), generalized roll (4 expiry rules + quarterly HMUZ), overnight market hours fix, pip-based forex sizing, registry-based commissions, correlation clusters (MES↔MNQ↔M2K, MGC↔SIL), TZA→M2K-FUT, 92 symbols, FUTURES_MODE/FOREX_MODE=paper, 2,249 tests (+96)
**2026-02-09**: CME Micro Ether Futures (v3.43.0) — MET-FUT as new `CRYPTO_FUTURES` asset type, auto-roll 5d before expiry, bracket orders (hardware stops for EU clients), hardcoded MET-FUT↔ETH-USD correlation blocking, `futures_roll.py` pure module, 3-file config sync, Yahoo MET=F translation, IB `Future('MET','CME')` routing, `is_spot_crypto` pattern in IB Live V4, Telegram FU prefix + contract month display, 2,153 tests (+59)
**2026-02-08**: Safety, TCA, Dynamic Risk (v3.42.0) — Intra-cycle correlation filter (prevents BTC+ETH same-cycle), OHLCV validation in scanner, TCA module + /slippage command, VaR/CVaR dynamic circuit breakers, 2,094 tests (+102)
**2026-02-08**: IB Live V4 robustness overhaul (v3.41.0) — Crypto auto-disable after account rejection (EUR account), contract pre-qualification at startup, whatIf pre-validation, import untracked IB positions, 50ms bracket delay (Error 10006), IBC Gateway template
**2026-02-08**: IB Live V4 software-managed crypto stops (v3.40.0) — Crypto uses exit engine polling (~60s) instead of IB bracket orders (Error 10292). Stocks/ETFs retain 3-layer hardware protection. Crypto positions unprotected if daemon crashes.
**2026-02-08**: IB Live V4 phantom fix (v3.39.6) — Fill confirmation before state write, crypto cashQty/rounding, reconciliation auto-removal (3 misses), orphan retry limit (5), qualifyContracts validation, PAXOS/ZEROHASH split routing
**2026-02-08**: Deep Audit v3 consolidation (v3.39.0) — 2,094 tests (+358), P&L calculator, currency utility, 16 typed config dataclasses, Position/Trade.from_dict(), backtest V2 parity refactor, dashboard formula unification
**2026-02-08**: Deep Audit v3 safety fixes (v3.38.0) — ~170 findings: kill switch bypass, circuit breaker fail-open, non-atomic writes, ~20 silent exceptions, R:R=0 passthrough
**2026-02-07**: IB Live as 6th portfolio (v3.36.0) — `/status`, `/metrics`, `/daily` show IB as full column. Removed `/ib` command. Deleted `commands_ib.py`.
**2026-02-06**: Minimum position value floor (v3.32.4) — Positions below $200 are rejected (config: `positions.min_position_value`)
**2026-02-06**: IB Live V4 close-all + reset (v3.32.3) — `--close-all` (cancel orders, market-close positions, reset state) and `--reset` (local state reset, no IB needed)
**2026-02-06**: IB Live V4 full signal scanning (v3.31.0) — `_scan_and_enter()` fully implemented: batch fetch by timeframe, UnifiedSignalScorer, I/O checks (circuit breakers, VIX, EOD, sector regime, calendar), core filters, execute entry
**2026-02-06**: IB Live V4 resilience (v3.30.1) — 11 crash vectors fixed: infinite connection retry, connection health checks, OrderMonitor thread restart, SIGBREAK, heartbeat status, IB farm codes downgraded to INFO
**2026-02-06**: IB Live V4 — New `ib_live_v4.py` with src/core integration, 3-layer stop protection, fixed client ID, IBPositionBridge, OrderMonitor, symbol_router
**2026-02-05**: V3 archived - V4 is now production, archived paper_trader_v3.py and related V3-specific files
**2026-02-04**: Telegram UI polish (v3.28.23) - QTY fix, 3-letter exit codes, emerging markets time, centralized regime helper, /daily command
**2026-01-30**: Architecture refactor - removed 108 sys.path.insert hacks, V3 now uses src/core types, added requirements.lock, archived 3 unused modules
**2026-01-27**: CPCV optimizer accelerated (65h→10min), full 864-combo sweep completed, findings documented
**2026-01-24**: 3rd exhaustive audit v3.14.3 (10 agents), config dataclass fixes (PositionConfig/TimingConfig/ConstantsConfig)
**2026-01-24**: Daemon stability fixes (telegram async job, config dataclass sync, V3 AttributeError)
**2026-01-22**: Portfolio reduction (6→4), smart cooldown, dynamic crypto limits, timezone fixes
**2026-01-20**: 10-agent exhaustive audit, 162 tests created, 61+ issues fixed, config migration
**2026-01-19**: Reddit research, alpha decay detection, IBKR retry logic, REDDIT portfolio
**2026-01-18**: Opening Range Breakout, Market Structure, SMA10+MACD strategy
**2026-01-16**: Signal-aware trailing stops, 7 utility scripts, health checks
**2026-01-15**: Code reviews, tiered trailing, circuit breakers, regional regime

**Full history**: See `docs/CHANGELOG.md`

---

## Best Practices

**See `docs/CLAUDE_BEST_PRACTICES_2026-01-20.md` for collaboration tips.**

### Development Workflow
1. **Read before editing** - Always use Read tool before Edit/Write
2. **Config-driven** - All constants in `config.yaml`, never hardcode
3. **Test coverage** - 2,249 tests, maintain 100% pass rate
4. **Parallel agents** - Use multiple agents for independent tasks
5. **Commit frequently** - Document changes, use co-authored commits

### Monitoring
1. **Daily**: Check `/status`, review logs for errors
2. **Weekly**: Run `/metrics` (includes alpha decay), symbol validation
3. **Monthly**: Full backtest, parameter optimization
4. **Quarterly**: Code audit, strategy refresh

### Safety
- **Never skip tests** - Run pytest before deploy
- **Restart after changes** - `daemon_watchdog.py --restart-all`
- **Monitor heartbeat** - Check `data/heartbeat_v4.json` regularly
- **Use kill switch** - `/pause` if unexpected behavior

### Documentation
When fixing bugs or adding features:
1. **CHANGELOG.md** - Add entry with semantic version (patch for bugfixes, minor for features)
2. **Diagnostics** - If bug can recur, add troubleshooting steps to Quick Diagnostics section
3. **Warnings** - Document lessons learned as warnings (e.g., "sync dataclass with config.yaml")
4. **Config sync** - When adding to `config.yaml`, update corresponding dataclass in `src/config.py`

---

## Architectural Principles (2026-01-30)

### 1. Single Source of Truth for Types

**All Position/Trade/PortfolioSnapshot types MUST come from `src/core/types.py`.**

```python
# CORRECT - Import from src/core
from src.core import Position, Trade, PortfolioSnapshot

# WRONG - Never define Position/Trade locally
@dataclass
class Position:  # NO! This creates divergence
    ...
```

This ensures:
- Backtest and production use identical types
- Changes to Position fields propagate everywhere
- No "works in backtest but fails in production" bugs

### 2. Production/Logic Separation

| Layer | Location | I/O Allowed? | Examples |
|-------|----------|--------------|----------|
| **Pure Logic** | `src/core/` | NO | entry_filters, exit_engine, position_sizer |
| **Daemons** | Root | YES | paper_trader_v4.py, telegram_daemon.py |
| **Backtests** | `backtests/` | File only | backtest_production_v2.py |

**`src/core/` is PURE**: No network, no filesystem, no logging side-effects.
All state is passed in via parameters; all config via TradingConfig.

### 3. Module Import Rules

```python
# CORRECT - Use package imports after pip install -e .
from src.core import Position
from src.signals.unified_scorer import UnifiedSignalScorer
from backtests.backtest_parametric import TestConfig

# WRONG - Never use sys.path.insert
import sys
sys.path.insert(0, ...)  # NEVER DO THIS
```

Run `pip install -e .` once after cloning, then imports work everywhere.

### 4. Modules Used in Production

**Core modules** (used by paper_trader_v4.py, telegram_daemon.py, dashboard_app.py):
- `src/calendar` - Trading calendar, market hours
- `src/config` - Configuration loader
- `src/core` - Types, entry filters, exit engine, sizing
- `src/dashboard` - Streamlit data loaders
- `src/market_data` - HybridFetcher (Yahoo/IBKR)
- `src/regime` - Market regime detection
- `src/risk` - Circuit breaker
- `src/signals` - UnifiedSignalScorer
- `src/utils` - File I/O, notifications, price fetcher

**Extended modules** (used by backtests/tests):
- `src/indicators`, `src/volatility`, `src/correlation`, etc.

**Archived modules** (in `archive/src_unused_*/`):
- monitoring, pnl, sizing (no longer imported anywhere)

---

## Naming Conventions

| Element | Style | Example |
|---------|-------|---------|
| Files | snake_case | `paper_trader_v4.py` |
| Classes | PascalCase | `PortfolioSnapshot` |
| Functions | snake_case | `calculate_atr()` |
| Constants | UPPER_SNAKE | `MAX_POSITIONS` |
| Private | _underscore | `_load_config()` |
| Type aliases | PascalCase | `SignalDict = Dict[str, Any]` |

---

## Design Patterns

### Required Patterns

1. **Dataclasses for DTOs**: Position, Trade, Config, etc.
2. **Factory methods**: `TradingConfig.from_yaml()`, `Position.from_dict()`
3. **Dependency injection**: Pass config/dependencies, don't use globals

### Prohibited Patterns

1. **God Classes**: Max ~500 LOC per file (except paper_trader_v4.py and telegram_daemon.py)
2. **sys.path.insert**: Use `pip install -e .` instead
3. **Generic catches**: Use specific exceptions, not `except Exception:`
4. **Duplicate types**: Only one Position class (in src/core/types.py)

---

## Golden Rules (DO NOT VIOLATE)

1. **Read before Edit**: ALWAYS read a file before modifying it
2. **Test before Deploy**: ALWAYS `pytest tests/ -v` before commit
3. **Config sync**: Change in config.yaml → update dataclass in src/config.py
4. **One Position class**: Only in src/core/types.py, nowhere else
5. **Pure core**: src/core/ must have NO I/O (network, filesystem, logging)
6. **Restart after changes**: `daemon_watchdog.py --restart-all`
7. **Lock dependencies**: Use `requirements.lock` for reproducible installs

---

## Recurring Bug Prevention (Lessons from CHANGELOG)

Based on analysis of 50+ bug fixes, these patterns recur frequently. **Avoid them proactively.**

### 1. Function Argument Mismatches (5+ occurrences)
- **Pattern**: Wrong argument order in notification calls
- **Examples**: v3.28.18, v3.28.7 - entry/exit notification args wrong order
- **Prevention**: Use **keyword arguments** for functions with 4+ parameters
- **Bad**: `add_notification(portfolio, symbol, price, shares, direction, stop)`
- **Good**: `add_notification(portfolio=p, symbol=s, price=pr, direction=d)`

### 2. V3/V4 Data Structure Differences (4+ occurrences)
- **Pattern**: V3 `{"con": {...}}` vs V4 `{"portfolios": {"conservative": {...}}}`
- **Examples**: v3.28.14, v3.28.21 - Telegram reading wrong structure
- **Prevention**: Always use `_extract_portfolios(state)` helper when reading state

### 3. Case-Sensitivity in DataFrame Columns (3+ occurrences)
- **Pattern**: `df["Close"]` fails when HybridFetcher returns `df["close"]`
- **Examples**: v3.29.11, v3.28.22 - MO/VL columns showing "--"
- **Prevention**: Use case-insensitive access:
  ```python
  close_col = "close" if "close" in df.columns else "Close"
  ```

### 4. Dataclass vs Dict Access Confusion (3+ occurrences)
- **Pattern**: `obj.get("field")` on dataclass (should be `obj.field`)
- **Examples**: v3.28.7 - MarketHours treated as dict
- **Prevention**: Check type annotation before access

### 5. Silent Exception Handlers (34+ occurrences)
- **Pattern**: `except Exception: pass` hides bugs
- **Examples**: v3.28.0, v3.28.11 - 34 silent handlers found
- **Prevention**: Always log at DEBUG level:
  ```python
  except Exception:
      logger.debug("Context: %s", context, exc_info=True)
  ```

### 6. Missing Currency Conversion (3+ occurrences)
- **Pattern**: International stocks use local currency (JPY, GBP pence)
- **Examples**: v3.28.16, v3.28.20 - Cash check failed for .T, .L stocks
- **Prevention**: Always use `get_price_in_usd(price, symbol)` for comparisons

### 7. Market Hours/Timezone Bugs (5+ occurrences)
- **Pattern**: EOD close only checked US, missing EU/Asia markets
- **Examples**: v3.28.6, v3.28.20 - European stocks not closing at EOD
- **Prevention**: Use `should_close_for_eod(symbol)` which detects market from suffix

### 8. Threading/Cache Issues (4+ occurrences)
- **Pattern**: Race conditions, cache not working, memory leaks
- **Examples**: v3.28.0 - correlation cache never used, ThreadPoolExecutor leak
- **Prevention**:
  - Use persistent thread pools (create once in `__init__`)
  - Set cache TTL > max cycle time
  - Use locks around shared dict access

### 9. Portfolio Letter Collision
- **Pattern**: `pname[0]` fails when multiple portfolios start with same letter
- **Example**: v3.28.15 - CONSERVATIVE and CARVER both 'c'
- **Prevention**: Use explicit mapping: `flag_letters = {"conservative": "C", "carver": "K"}`

### 10. Partial Exit Tracking (3+ occurrences)
- **Pattern**: Partial exits counted separately inflate win rate
- **Examples**: v3.29.8, v3.28.1, v3.29.11
- **Prevention**: Link via `position_id`, combine for WR calculation

### 11. Telegram Message Truncation
- **Pattern**: Messages >4096 chars cause BadRequest
- **Example**: v3.28.0
- **Prevention**: Always truncate before send: `msg[:4000] + "..." if len(msg) > 4000 else msg`

### 12. Hardcoded Values (12+ CRITICAL fixes)
- **Pattern**: Magic numbers instead of config.yaml
- **Examples**: v3.25.0 - 12 CRITICAL hardcoded value fixes
- **Prevention**: NEVER hardcode. Always: `cfg.risk.min_rr_ratio`

### 13. IB Async Order Rejection (Phantom Positions)
- **Pattern**: `placeOrder()` returns an ID immediately, but IB rejects the order 50-200ms later
- **Example**: v3.39.6 — 4 phantom crypto SHORT positions, 211 orphan recovery loops
- **Prevention**: ALWAYS call `wait_for_fill()` after `create_order()` before writing state
- **Also**: Use `qualifyContracts()` validation (conId > 0) to catch unsupported instruments early

### 14. IB Exit Flow Needs Same Fill Confirmation as Entry
- **Pattern**: `_execute_full_exit()` assumes close order fills immediately, removes position from state, but IB may reject or delay the fill (market closed, insufficient margin, etc.)
- **Example**: v3.44.1 — position removed from state but close order not filled; IB position orphaned with no stop protection and no bot tracking
- **Prevention**: Exit flow MUST mirror entry flow: call `wait_for_fill()` after `create_order()`. On failure, set `orders.state = "CLOSING"` (prevents duplicate orders) and keep position in state for retry next cycle. Use `TIF=GTC` for manual/roll/crypto closes so orders survive market close.
- **General rule**: Any time an IB order is placed (entry, exit, modify), confirm the outcome before mutating local state. The async nature of IB applies equally to all order types.

### 15. Watchlist Keys Must ALL Be Loaded
- **Pattern**: Scanner `_load_validated_symbols()` only loads some watchlist keys, not all instrument types
- **Example**: v3.44.5 — `validated_futures_4h` (9 CME) and `validated_forex_4h` (4 pairs) were in the watchlist but never loaded → 13 symbols invisible to scanner for days
- **Prevention**: When adding new instrument types, update THREE places: watchlist JSON, `_load_validated_symbols()` loader, and `/signals` market grouping (markets dict + headers + loop + market_hours mapping)

### 16. SHORT Signals Must Check Direction
- **Pattern**: Scanner `_build_portfolio_flags()` checks regime/quality/score but not signal direction
- **Example**: v3.44.5 — STRONG_SHORT signals showed "." flag (passes scan checks), but entry pipeline silently rejected them because no portfolio trades shorts
- **Prevention**: Include `is_long` in `_base_ok` computation. Only bullish signals should show "." flag.

### 17. IB Fractional Shares Rejected (Error 10243)
- **Pattern**: Position sizers return floats, IB requires integers for non-crypto
- **Example**: v3.44.5 — ALL stock/ETF/futures entries blocked with "Fractional-sized order cannot be placed via API"
- **Prevention**: ALWAYS `int(shares)` for stocks/ETFs/futures. Only spot crypto keeps decimals. Pattern: `if spot_crypto: round(shares, 8) else: int(shares)`

### 18. Futures Sizing Is Margin-Based, Not Notional
- **Pattern**: Stocks/crypto sizing compares notional value (shares * price) against equity %. Futures sizing was incorrectly comparing notional instead of margin.
- **Example**: v3.44.6 — MGC-FUT at $2,900 * 10 multiplier = $29,000 notional vs $2,000 cap (20% of $10K) = 0 contracts. But futures only require $1,500 margin deposit → should allow 1 contract.
- **Prevention**: `calculate_futures_size()` uses `max_value / margin_per_contract`, NOT `max_value / (price * multiplier)`. Notional is implicit exposure, margin is actual capital requirement. At $10K equity with 20% cap = $2K, most CME micros allow 0-2 contracts based on margin.

### 19. Telegram Sent Log for Debugging
- **Pattern**: Debugging what the user sees requires Telegram access or log reconstruction
- **Example**: v3.44.5 — Added `data/telegram_sent.log` with RotatingFileHandler (512KB, 2 backups) logging every outgoing message (HTML stripped, timestamped, source-tagged)
- **Prevention**: Read `telegram_sent.log` to see exactly what was sent to user. Enables debugging without Telegram client or bot token.

### Quick Checklist Before PR
- [ ] Function calls with 4+ args use keyword arguments?
- [ ] DataFrame columns accessed case-insensitively?
- [ ] All exceptions logged (not silently caught)?
- [ ] Currency conversion for international symbols?
- [ ] Cache TTL > max cycle time?
- [ ] Telegram messages truncated?
- [ ] All constants from config.yaml?
