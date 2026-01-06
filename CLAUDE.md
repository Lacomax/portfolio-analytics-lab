# Trading Bot - Claude Code Guidelines

## Project Overview

Python trading bot with autonomous capabilities via Claude Code + MCP servers.
Vector memory system inspired by Reddit "Claude_Prophet" ($100k paper trading → 7.6% return).

## Architecture

```
tradebot/
├── run_trader_ib.py      # Main trader with IB Gateway (PRODUCTION)
├── paper_trader.py       # Paper trading system
├── trader_daemon.py      # 24/7 daemon mode ($0 API cost)
├── telegram_daemon.py    # Telegram bot for /status etc.
├── discover_symbols.py   # Symbol discovery daemon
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
# MAIN TRADING
python paper_trader.py --auto              # Auto paper trading
python trader_daemon.py                    # 24/7 daemon
python telegram_daemon.py                  # Telegram bot

# STATUS & MONITORING
python cli/status.py                       # Quick status
python cli/status.py --full                # Full cockpit
python paper_trader.py --status            # Portfolio status

# SCANNING
python cli/scan.py                         # Market scan
python cli/scan.py simple                  # Quick signal scan
python discover_symbols.py --daemon        # Discovery daemon

# TRADING
python cli/trade.py check AAPL long        # Pre-trade check
python cli/trade.py enter AAPL long 100    # Enter position
python cli/trade.py exit AAPL              # Exit position

# ANALYSIS
python analysis/performance.py             # Performance analysis
python analysis/risk.py AAPL 150 145 160   # Risk calculation

# BACKTESTING
python backtests/backtest.py --symbol SPY --days 90
```

## Trading Rules (CRITICAL)

1. **Position Limits**: Max 20% per position, max 3 concurrent
2. **Exit Rules**: Stop -8%, Target +10-15%, Time stop 4 hours
3. **Circuit Breakers**: -5% daily loss = STOP ALL, 3 losses = PAUSE
4. **Market Hours**: No trades 9:30-9:45 or 3:45-4:00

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

| File | Purpose |
|------|---------|
| `paper_trader.py` | Paper trading with auto-execute |
| `trader_daemon.py` | 24/7 signal scanner |
| `telegram_daemon.py` | Telegram interactive commands |
| `src/signals/unified_scorer.py` | Signal scoring engine |
| `src/paper_trading/portfolio.py` | Portfolio management |
| `data/validated_watchlist.json` | Validated symbols list |
| `data/paper_trading.db` | Paper trading database |
| `data/signals.db` | Signal history database |

## Environment Variables

```bash
ANTHROPIC_API_KEY=your-key           # For AI features
TELEGRAM_BOT_TOKEN=your-token        # Telegram bot
TELEGRAM_CHAT_ID=your-chat-id        # Telegram chat
IB_HOST=127.0.0.1                    # IBKR host
IB_PORT=7497                         # IBKR paper trading port
```

## Timeframe Discovery (2026-01-06)

**Critical Finding**: Crypto on 4H timeframe = 61-80% win rate vs 31% on 5m!
- US stocks: 5m interval works (55-68% WR)
- Crypto: 4H interval required (61-80% WR)
- validated_watchlist.json has both `validated` (5m) and `validated_4h` (4H crypto)

## Recent Updates

- **2026-01-06**: Fixed drawdown calculation bug (was using cash instead of equity)
- **2026-01-06**: Added crypto 4H to paper trader validated symbols
- **2026-01-06**: Created telegram_daemon.py for interactive commands
- **2026-01-05**: Discovered 4H timeframe superiority for crypto (61-80% WR)
- **2026-01-05**: Added interval parameter to unified scorer
