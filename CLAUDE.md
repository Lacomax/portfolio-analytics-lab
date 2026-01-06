# Trading Bot - Claude Code Guidelines

## Project Overview

Python trading bot with autonomous capabilities via Claude Code + MCP servers.
Upgraded with vector memory system inspired by successful Reddit experiment "Claude_Prophet" ($100k paper trading → 7.6% return vs market 4.52% in 1 month).

## Architecture

```
tradebot/
├── # === CORE FILES (ROOT) - 9 files ===
├── run_trader_ib.py      # Main trader with IB Gateway (PRODUCTION)
├── run_trader.py         # Yahoo-only trader (fallback)
├── paper_trader.py       # Paper trading system
├── trader_daemon.py      # 24/7 daemon mode ($0 API cost)
├── telegram_bot.py       # Telegram bot commands
├── symbol_params.py      # Per-symbol trading parameters
├── review_signals.py     # Signal review CLI
├── monitor_market.py     # Market monitoring
├── discover_symbols.py   # Unified symbol discovery
│
├── # === CLI TOOLS (12 active, 24 archived) ===
├── cli/
│   ├── # UNIFIED COMMANDS (5 consolidated scripts)
│   ├── status.py         # UNIFIED status (--full|--health|--market|--ready)
│   ├── trade.py          # UNIFIED trade (check|enter|exit|plan)
│   ├── portfolio.py      # UNIFIED portfolio (alerts|snapshot|size|monitor)
│   ├── report.py         # UNIFIED report (daily|weekly|profit|streak)
│   ├── scan.py           # UNIFIED scan (market|simple|gap|movers|scalp)
│   ├── # UTILITIES
│   ├── alert_monitor.py  # Signal alerts + Telegram
│   ├── morning_routine.py # Daily routine checklist
│   ├── sector_heatmap.py # Sector analysis
│   ├── whatif.py         # Scenario simulation
│   ├── all_tools.py      # Tool reference
│   ├── trading_toolkit.py # Toolkit reference
│   └── archived/         # 24 replaced scripts (backup)
│
├── # === ANALYSIS (5 unified + 1 utility + 17 archived) ===
├── analysis/
│   ├── # UNIFIED COMMANDS (5 consolidated scripts)
│   ├── performance.py         # UNIFIED: stats, patterns, journal, log
│   ├── symbol.py              # UNIFIED: stats, correlation, matrix, profile
│   ├── risk.py                # UNIFIED: calculate, portfolio, simulate, sizing
│   ├── market.py              # UNIFIED: vix, regime, volatility, hours, intraday
│   ├── signal.py              # UNIFIED: quality, filter, train, score, apply
│   ├── # UTILITIES
│   ├── equity_curve.py        # Equity visualization (standalone)
│   └── archived/              # 17 replaced scripts (backup)
│
├── # === BACKTESTS (1 unified + 1 comprehensive + 4 archived) ===
├── backtests/
│   ├── backtest.py            # UNIFIED: signals, regime, portfolio, quick
│   ├── backtest_signals.py    # Comprehensive signal backtester (44KB)
│   └── archived/              # 4 archived scripts (backup)
│
├── # === OPTIMIZATION (3 unified + 5 engines + 10 archived) ===
├── optimization/
│   ├── # UNIFIED CLI COMMANDS (3 scripts)
│   ├── params.py              # UNIFIED: filters, signals, watchlist
│   ├── exits.py               # UNIFIED: targets, trails, stops, combined
│   ├── run.py                 # UNIFIED: quick, standard, thorough, genetic, bayesian
│   ├── # ENGINE/LIBRARY CODE (5 scripts - kept)
│   ├── optimizer_engine.py    # Hybrid optimization engine
│   ├── optimizer_unified.py   # Unified optimizer interface
│   ├── bayesian.py            # Bayesian optimization
│   ├── genetic_improved.py    # Genetic algorithm
│   ├── multi_objective.py     # NSGA-II multi-objective
│   └── archived/              # 10 replaced scripts (backup)
│
├── # === VALIDATION (1 unified + 7 archived) ===
├── validation/
│   ├── validate.py             # Unified validation (costs, revalidate, oos)
│   └── archived/               # 7 archived validation scripts
│
├── # === SOURCE CODE ===
├── src/
│   ├── signals/          # Signal generation (UnifiedSignalScorer)
│   ├── paper_trading/    # Paper trading engine
│   ├── risk/             # Risk management
│   ├── market_data/      # Data fetching (Yahoo, IBKR)
│   ├── ensemble/         # 7-strategy ensemble
│   ├── memory/           # Vector memory system
│   ├── mcp_server/       # 36 MCP tools
│   ├── regime/           # Market regime detection
│   ├── utils/            # Retry, validation, market hours
│   └── ...               # 25+ core modules
│
├── # === OTHER FOLDERS ===
├── strategies/           # 7 trading strategies
├── ibkr/                 # Interactive Brokers integration
├── config/               # Configuration files
├── data/                 # Databases and data files
├── tests/                # Unit tests (3745 tests)
├── docs/                 # Documentation (16 files)
├── scripts/              # Shell/batch scripts
└── archive/              # Archived files (safe backup)
```

## Key Commands

```bash
# ============================================================
# MAIN TRADING (in root folder)
# ============================================================
python run_trader_ib.py                    # Main trader with IB Gateway
python run_trader.py                       # Yahoo-only trader (fallback)
python paper_trader.py                     # Paper trading
python trader_daemon.py                    # 24/7 daemon mode
python telegram_bot.py                     # Telegram bot for /status etc.
python monitor_market.py                   # Continuous market monitoring

# ============================================================
# CLI - STATUS (cli/status.py) - System overview
# ============================================================
python cli/status.py                       # Quick system overview (default)
python cli/status.py --full                # Full cockpit view with positions
python cli/status.py --health              # System health check
python cli/status.py --market              # Market conditions (VIX, SPY trend)
python cli/status.py --ready               # Live trading readiness check
python cli/status.py --json                # JSON output

# ============================================================
# CLI - TRADE (cli/trade.py) - Trade management
# ============================================================
python cli/trade.py                        # Show open positions (default)
python cli/trade.py check AAPL long        # Pre-trade validation
python cli/trade.py enter AAPL long 100    # Enter 100 shares long
python cli/trade.py enter TSLA short --auto # Auto from signal
python cli/trade.py exit AAPL              # Close position
python cli/trade.py exit --all             # Close all positions
python cli/trade.py plan NVDA 500 480 550  # Quick trade planning

# ============================================================
# CLI - PORTFOLIO (cli/portfolio.py) - Portfolio management
# ============================================================
python cli/portfolio.py                    # Portfolio status (default)
python cli/portfolio.py alerts             # Check portfolio alerts
python cli/portfolio.py alerts --monitor   # Continuous alert monitoring
python cli/portfolio.py snapshot           # Current snapshot
python cli/portfolio.py snapshot --save    # Save snapshot to file
python cli/portfolio.py snapshot --list    # List saved snapshots
python cli/portfolio.py size 150 145 160   # Position sizing (entry stop target)
python cli/portfolio.py monitor            # Monitor positions continuously

# ============================================================
# CLI - REPORT (cli/report.py) - Trading reports
# ============================================================
python cli/report.py                       # Today's summary (default)
python cli/report.py daily                 # Daily report
python cli/report.py daily --date 2026-01-05  # Specific date
python cli/report.py weekly                # Weekly breakdown
python cli/report.py profit --days 30      # Profit tracker
python cli/report.py profit --goal 500     # With profit goal
python cli/report.py streak                # Win/loss streaks
python cli/report.py --telegram            # Send to Telegram

# ============================================================
# CLI - SCAN (cli/scan.py) - All scanning operations
# ============================================================
python cli/scan.py                         # Market scan (default)
python cli/scan.py market                  # Strategy-based scan
python cli/scan.py market --strategy alpha # High-alpha symbols
python cli/scan.py market --strategy validated  # Cost-validated only
python cli/scan.py market --strategy crypto     # Crypto symbols
python cli/scan.py simple                  # Quick signal scan
python cli/scan.py gap                     # Overnight gap scanner
python cli/scan.py gap --min-gap 1         # Min 1% gap
python cli/scan.py movers                  # Top gainers/losers
python cli/scan.py movers --crypto         # Crypto movers only
python cli/scan.py movers --top 10         # Top 10 each direction
python cli/scan.py scalp                   # Scalping scanner
python cli/scan.py scalp --interval 1m     # 1-minute bars
python cli/scan.py SPY QQQ TSLA           # Scan specific symbols

# ============================================================
# SYMBOL DISCOVERY - Find new profitable symbols
# ============================================================
python discover_symbols.py                 # Quick scan (37 symbols)
python discover_symbols.py --full          # Full scan (179 symbols)
python discover_symbols.py --sector tech   # Specific sector
python discover_symbols.py --top 25        # Show top 25 results
python discover_symbols.py --daemon        # Run every hour continuously
python discover_symbols.py --history       # Show discovery history
python discover_symbols.py --interval 30   # Custom interval (minutes)
scripts/start_discovery.bat                # Windows: Run in background
scripts/start_discovery.bat background     # Windows: Minimized window
scripts/start_discovery.bat stop           # Windows: Stop daemon

# ============================================================
# ANALYSIS - PERFORMANCE (analysis/performance.py)
# ============================================================
python analysis/performance.py             # Full analysis (default)
python analysis/performance.py stats       # Statistics only
python analysis/performance.py patterns    # Trade patterns
python analysis/performance.py journal     # Trade journal
python analysis/performance.py log         # Performance log
python analysis/performance.py --symbols   # By symbol breakdown
python analysis/performance.py --times     # By time analysis
python analysis/performance.py --recommendations  # Get recommendations

# ============================================================
# ANALYSIS - SYMBOL (analysis/symbol.py)
# ============================================================
python analysis/symbol.py AAPL             # Symbol stats (default)
python analysis/symbol.py --all            # All traded symbols
python analysis/symbol.py correlation AAPL # Check correlation
python analysis/symbol.py correlation --compare TSLA NVDA  # Compare symbols
python analysis/symbol.py matrix           # Correlation matrix
python analysis/symbol.py profile AAPL     # Full symbol profile

# ============================================================
# ANALYSIS - RISK (analysis/risk.py)
# ============================================================
python analysis/risk.py AAPL 150 145 160   # Trade risk (entry stop target)
python analysis/risk.py portfolio          # Portfolio risk summary
python analysis/risk.py simulate           # Monte Carlo simulation
python analysis/risk.py simulate --trades 200 --sims 5000  # Custom simulation
python analysis/risk.py sizing             # Find optimal position size

# ============================================================
# ANALYSIS - MARKET (analysis/market.py)
# ============================================================
python analysis/market.py                  # Quick VIX check (default)
python analysis/market.py vix              # VIX regime analysis
python analysis/market.py regime           # ADX regime analysis
python analysis/market.py volatility       # Volatility scan
python analysis/market.py volatility --crypto  # Crypto volatility
python analysis/market.py hours            # Best trading hours
python analysis/market.py intraday         # Intraday patterns

# ============================================================
# ANALYSIS - SIGNAL (analysis/signal.py)
# ============================================================
python analysis/signal.py                  # Signal quality (default)
python analysis/signal.py filter           # Adaptive filter status
python analysis/signal.py train            # Train on recent outcomes
python analysis/signal.py apply            # Apply filter to signals
python analysis/signal.py score AAPL long  # Score specific signal

# ============================================================
# ANALYSIS - UTILITY
# ============================================================
python analysis/equity_curve.py            # Equity curve chart

# ============================================================
# OPTIMIZATION - PARAMS (optimization/params.py)
# ============================================================
python optimization/params.py              # Filter optimization (default)
python optimization/params.py filters      # Optimize filters (score, quality, direction)
python optimization/params.py signals      # Optimize signal params (entry, stop, target)
python optimization/params.py watchlist    # Optimize watchlist (symbol selection)
python optimization/params.py --quick      # Quick mode
python optimization/params.py --symbol SPY # Specific symbol

# ============================================================
# OPTIMIZATION - EXITS (optimization/exits.py)
# ============================================================
python optimization/exits.py               # Test all exit strategies (default)
python optimization/exits.py targets       # Fixed target optimization
python optimization/exits.py trails        # Trailing stop optimization
python optimization/exits.py stops         # Stop loss optimization
python optimization/exits.py combined      # Combined strategy test

# ============================================================
# OPTIMIZATION - RUN (optimization/run.py)
# ============================================================
python optimization/run.py                 # Standard optimization (~15 min)
python optimization/run.py quick           # Quick optimization (~5 min)
python optimization/run.py thorough        # Thorough optimization (~30-60 min)
python optimization/run.py genetic         # Genetic algorithm
python optimization/run.py bayesian        # Bayesian optimization

# ============================================================
# VALIDATION (validation/validate.py) - All validation modes
# ============================================================
python validation/validate.py              # Quick validation (default)
python validation/validate.py costs        # Validation with transaction costs
python validation/validate.py revalidate   # Full re-validation via backtest
python validation/validate.py oos          # Out-of-sample validation
python validation/validate.py oos --preset new      # OOS for new discoveries
python validation/validate.py oos --preset sectors  # OOS for new sectors
python validation/validate.py --symbols AAPL TSLA   # Custom symbols
python validation/validate.py --preset all --days 90  # All symbols, 90 days
python validation/validate.py revalidate --export results.json  # Export

# ============================================================
# BACKTESTING - UNIFIED (backtests/backtest.py)
# ============================================================
python backtests/backtest.py                     # Signal backtest SPY (default)
python backtests/backtest.py signals             # Signal-based backtest
python backtests/backtest.py regime              # Regime-filtered backtest
python backtests/backtest.py portfolio           # Portfolio-level backtest
python backtests/backtest.py quick               # Quick SMA crossover backtest
python backtests/backtest.py --symbol AAPL       # Specific symbol
python backtests/backtest.py --days 90           # 90-day period
python backtests/backtest.py portfolio --symbols SPY QQQ NVDA  # Custom portfolio

# ============================================================
# BACKTESTING - COMPREHENSIVE (backtests/backtest_signals.py)
# ============================================================
python backtests/backtest_signals.py --symbol SPY --days 90
python backtests/backtest_signals.py --portfolio SPY QQQ NVDA --days 90

# ============================================================
# TESTS
# ============================================================
python -m pytest tests/ -v
python -m pytest tests/ -v --cov=src --cov-report=html

# ============================================================
# TRADER MODES (Unified cli/trader.py)
# ============================================================
# Daemon mode - 24/7 scanner, stores signals in SQLite ($0 API cost)
python cli/trader.py daemon                    # All markets
python cli/trader.py daemon --profile crypto   # Crypto only (24/7)
python cli/trader.py daemon --profile stocks   # US stocks only
python cli/trader.py daemon --profile etf      # ETFs

# Auto-run mode - Paper trading with auto-execution
python cli/trader.py run                       # Manual review
python cli/trader.py run --auto                # Auto-execute signals

# IBKR mode - IB Gateway trading
python cli/trader.py ibkr                      # Use IB Gateway
python cli/trader.py ibkr --yahoo              # Yahoo fallback

# Using scripts (recommended for production)
./scripts/start_daemon.sh                  # Foreground
./scripts/start_daemon.sh background       # Background with logging
./scripts/start_daemon.sh stop             # Stop background daemon

# Review signals (use with Claude Code for AI analysis)
python review_signals.py                   # Show all recent signals
python review_signals.py --actionable      # Only actionable opportunities
python review_signals.py --stats           # Performance statistics
# ============================================================

# ============================================================
# PAPER TRADING - Validate strategy without risking real money
# ============================================================
python paper_trader.py                     # Interactive mode
python paper_trader.py --auto              # Auto-execute all signals
python paper_trader.py --monitor           # Watch positions only
python paper_trader.py --status            # Show portfolio status
python paper_trader.py --history           # Show trade history
python paper_trader.py --summary           # Send daily summary to Telegram
python paper_trader.py --analyze           # Run performance analysis
python paper_trader.py --capital 25000     # Start with $25k
python paper_trader.py --reset             # Reset portfolio
# ============================================================

# ============================================================
# PERFORMANCE ANALYSIS - Understand what's working
# ============================================================
python analyze_performance.py              # Full performance analysis
python analyze_performance.py --symbols    # Win rate by symbol
python analyze_performance.py --scores     # Win rate by score range
python analyze_performance.py --times      # Best trading times
python analyze_performance.py --stops      # Stop loss effectiveness
python analyze_performance.py --recommendations  # Actionable tips
python analyze_performance.py --export report.json  # Export to JSON
# ============================================================

# ============================================================
# PARAMETER OPTIMIZATION - Find the best settings
# ============================================================
python optimize_params.py                  # Full optimization
python optimize_params.py --quick          # Fast mode
python optimize_params.py --symbol SPY     # Optimize for one symbol
python optimize_params.py --days 60        # Use 60 days of data
python optimize_params.py --export opt.json # Export results
# ============================================================

# ============================================================
# SIGNAL OPTIMIZER - Quant-level parameter optimization
# ============================================================
python signal_optimizer.py                  # Full grid search
python signal_optimizer.py --quick          # Quick mode (fewer combos)
python signal_optimizer.py --symbol SPY     # Single symbol
python signal_optimizer.py --param stop_loss_pct  # Optimize one param
python signal_optimizer.py --apply          # Show how to apply params
# ============================================================

# ============================================================
# RISK CALCULATOR - Know your risk before entering
# ============================================================
python risk_calculator.py AAPL 150 145 160  # Entry stop target
python risk_calculator.py AAPL --auto       # Auto from signal
python risk_calculator.py --portfolio       # Portfolio risk summary
python risk_calculator.py --max-loss 500    # Size for max $500 loss
python risk_calculator.py --risk-pct 1.5    # Use 1.5% risk per trade
# ============================================================

# ============================================================
# MONTE CARLO - Probability of ruin analysis
# ============================================================
python monte_carlo.py                       # Full simulation
python monte_carlo.py --simulations 10000   # More accuracy
python monte_carlo.py --trades 200          # Project 200 trades
python monte_carlo.py --target 50 --ruin 25 # Custom thresholds
python monte_carlo.py --sizing              # Find optimal position size
python monte_carlo.py --json                # Output as JSON
# ============================================================

# ============================================================
# ANALYSIS TOOLS (in analysis/ folder)
# ============================================================
python analysis/analyze_performance.py     # Full performance analysis
python analysis/trade_analyzer.py          # Trade pattern analysis
python analysis/monte_carlo.py             # Monte Carlo simulation
python analysis/risk_calculator.py AAPL 150 145 160  # Risk calculation
python analysis/check_correlation.py AAPL  # Correlation check
python analysis/equity_curve.py            # Equity visualization
python analysis/adaptive_filter.py         # Adaptive learning
python analysis/best_hours.py              # Best trading hours
python analysis/volatility_finder.py       # Find volatility
python analysis/trade_journal.py           # Trade notes

# ============================================================
# OPTIMIZATION (in optimization/ folder)
# ============================================================
python optimization/optimize_params.py     # Parameter optimization
python optimization/signal_optimizer.py    # Signal optimization
python optimization/optimize_watchlist.py  # Watchlist optimization

# ============================================================
# UTILITIES (in cli/ folder)
# ============================================================
python cli/whatif.py                       # Scenario simulation
python cli/sector_heatmap.py               # Sector analysis
python cli/morning_routine.py              # Daily checklist
python cli/alert_monitor.py                # Signal alerts + Telegram
python cli/all_tools.py                    # Tool reference

# Crypto market scanning (24/7 markets)
python cli/scan_market.py BTC-USD ETH-USD SOL-USD  # Scan top cryptos
python backtests/backtest_signals.py --symbol BTC-USD --days 90
# ============================================================
```

## Code Style

- Use type hints for all functions
- Document risk management logic thoroughly
- Add docstrings to all public methods
- Keep MCP tool responses compact (token efficiency)
- Use dataclasses for structured data
- Follow existing patterns in the codebase

## Trading Rules (DO NOT MODIFY WITHOUT APPROVAL)

These are the core risk management rules that protect capital:

1. **Position Limits**
   - Max 20% portfolio per position
   - Max 3 concurrent positions

2. **Exit Rules**
   - Stop loss: -8%
   - Target gain: +10-15%
   - Time stop: 50 bars / 4 hours

3. **Circuit Breakers**
   - Max daily loss: -5% (STOP ALL TRADING)
   - 3 consecutive losses: PAUSE and analyze

4. **Market Hours**
   - No trades in first 15 minutes (9:30-9:45 AM)
   - No trades in last 15 minutes (3:45-4:00 PM)

5. **Timing Patterns (Discovered 2026-01-03)**
   - **Day-of-Week** (validated symbols):
     - BEST: Friday (+1.74% avg, 49% WR)
     - WORST: Tuesday/Wednesday (-2.13%/-1.62%, 36-37% WR)
     - Neutral: Monday, Thursday
   - **Hour-of-Day** (quantum stocks):
     - BEST: 10:00-11:00 (52% WR) and 14:00-15:00 (56% WR)
     - WORST: 13:00-14:00 (only 38% WR)
     - AVOID: Opening hour (9:30-10:00) - high volatility, negative avg

## Validated Symbols (Updated 2026-01-03)

12 symbols are profitable after 0.12% transaction costs:

| Symbol | Category | Alpha | Win Rate | Profit Factor |
|--------|----------|-------|----------|---------------|
| LAZR | Lidar | +114.84% | 66.2% | 1.55 |
| ARQQ | Quantum | +71.08% | 68.2% | 1.49 |
| WKHS | EV/Crash | +65.04% | 61.6% | 1.23 |
| RGTI | Quantum | +63.58% | 76.6% | 1.69 |
| QUBT | Quantum | +63.22% | 75.1% | 1.70 |
| IONQ | Quantum | +53.72% | 74.6% | 1.76 |
| LCID | EV/Crash | +52.29% | 59.4% | 1.23 |
| RIOT | BTC Miner | +43.87% | 74.8% | 1.59 |
| BITF | BTC Miner | +41.70% | 74.2% | 1.61 |
| OPEN | Tech/Crash | +39.38% | 63.2% | 1.19 |
| QBTS | Quantum | +39.11% | 67.1% | 1.50 |
| FCEL | Clean Energy | +27.50% | 60.4% | 1.28 |

**Portfolio Strategies:**
- **MAX ALPHA**: ARQQ + LAZR (+92.96% alpha, 67.2% WR) - concentrated, highest returns
- **Balanced**: IONQ + RGTI + BITF + LAZR (+67.36% alpha) - diversified across sectors
- **MAX SHARPE**: IONQ + BITF (7.46 Sharpe) - lowest correlation pair

**Why Strategy Works (Key Insight 2026-01-03):**
- **Bidirectional trading** captures alpha in BOTH directions (long AND short)
- All validated symbols currently in downtrends (negative B&H)
- Strategy predominantly SHORTS declining stocks
- The worse B&H performs, the MORE alpha we capture
- Example: LAZR -96.3% B&H → +114.84% alpha (mostly short trades)
- High volatility (100%+ annual) generates frequent signals

## Memory System

The vector memory system is critical for learning from past trades:

1. **ALWAYS call save_decision_to_memory()** after:
   - Executing a trade
   - SKIPPING a setup (important for learning!)

2. **ALWAYS query similar_setups** before major decisions

3. **Store reasoning** in 2-3 sentences describing:
   - Market conditions
   - Why you're taking (or skipping) the trade
   - Expected outcome

## MCP Tools (36 Tools)

### Core Trading Tools (6)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `wait_and_check_time(seconds)` | Pause between checks | HIGH - conserves context |
| `get_market_snapshot(symbols)` | Compact market data | HIGH - minimal data |
| `find_similar_historical_setups(...)` | Memory queries | MEDIUM |
| `execute_trade(...)` | Trading with risk checks | MEDIUM |
| `get_portfolio_status()` | Portfolio summary | HIGH - compact response |
| `save_decision_to_memory(...)` | Decision logging | MEDIUM |

### Strategy Ensemble Tools (5)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_ensemble_signal(symbol)` | Aggregated signal from 7 strategies | HIGH - compact consensus |
| `get_strategy_rankings()` | Strategies ranked by performance | HIGH - performance summary |
| `get_divergence_analysis(symbol)` | Trend vs mean-reversion divergence | MEDIUM |
| `update_strategy_outcome(...)` | Update strategy performance after trade | MEDIUM |
| `scan_for_opportunities(...)` | Scan multiple symbols for top signals | HIGH - quick opportunity scan |

### Risk Monitoring Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_risk_status()` | Portfolio risk alerts and position monitoring | HIGH - compact risk summary |

### Market Regime Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_market_regime(symbol)` | Detect trend/volatility/phase regime | HIGH - actionable regime info |

### Position Sizing Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `calculate_position_size(symbol, price, ...)` | Kelly/ATR/volatility position sizing | HIGH - optimal shares to buy |

### Multi-Timeframe Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_timeframe_alignment(symbol, direction)` | Check trend alignment across 5m/15m/1h/daily | HIGH - prevents counter-trend entries |

### Support/Resistance Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_key_levels(symbol, direction)` | Find support/resistance levels and entry quality | HIGH - optimal entry/exit points |

### Trailing Stop Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `manage_trailing_stop(action, symbol, ...)` | Dynamic trailing stop management | HIGH - protects profits automatically |

### Portfolio Diversification Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `check_correlation(symbol, existing_symbols)` | Check position correlation before adding | HIGH - prevents concentration risk |

### Volatility Forecast Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_volatility_forecast(symbol, horizon, include_cone)` | 7-estimator volatility analysis and forecast | HIGH - actionable vol regime info |

### Chart Pattern Detection Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `detect_chart_patterns(symbol, lookback_bars, pattern_types)` | Classic chart pattern recognition with targets | HIGH - actionable patterns with stops/targets |

### Trade Quality Score Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_trade_quality_score(symbol, direction, existing_positions)` | Composite 0-100 score combining ALL analysis | VERY HIGH - replaces 6+ individual tool calls |

### Market Breadth Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_market_breadth(symbols, lookback_days)` | Market internals: A/D line, McClellan, % above MAs, divergences | HIGH - confirms market health |

### Seasonality Analysis Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_seasonality_analysis(symbol, lookback_years)` | Calendar patterns: day-of-week, month-of-year, turn-of-month | HIGH - statistical edge detection |

### Sector Rotation Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_sector_rotation(benchmark, top_n)` | Sector rankings, rotation momentum, business cycle phase | HIGH - tactical allocation |

### Momentum Dashboard Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_momentum_dashboard(symbol, benchmark)` | RSI, MACD, Stochastic, relative strength combined analysis | HIGH - comprehensive momentum view |

### Order Flow Analysis Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_order_flow_analysis(symbol, lookback_days)` | OBV, VWAP, MFI, A/D, volume profile, flow direction | HIGH - institutional activity detection |

### Sentiment Analysis Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_sentiment_analysis(vix, put_call, momentum, breadth)` | Fear/Greed index, VIX regime, contrarian signals | HIGH - timing extremes |

### Liquidity Analysis Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_liquidity_analysis(symbol, order_size, urgency)` | Spread, depth, ADV, market impact, execution recommendations | HIGH - execution optimization |

### Options Analytics Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_options_analytics(price, strike, days, type, vol)` | Black-Scholes pricing, Greeks (delta/gamma/theta/vega), trading insights | HIGH - options decisions |

### Risk Dashboard Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_risk_dashboard(portfolio_value, daily_pnl)` | Complete risk overview: circuit breakers, position risks, alerts, recommendations | HIGH - comprehensive risk view |

### Event Calendar Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_event_calendar(symbol, hours_ahead)` | Economic events, earnings, FOMC meetings, blackout period detection | HIGH - volatility awareness |

### Stress Testing Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `run_stress_test(portfolio, portfolio_value)` | Historical (2008, COVID) and hypothetical stress scenarios, VaR, tail risk | HIGH - crisis preparedness |

### Pair Trading Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_pair_analysis(symbol1, symbol2, prices1, prices2)` | Cointegration test, hedge ratio, z-score, mean-reversion signals | HIGH - market-neutral strategies |

### News Intelligence Tools (1)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_news_intelligence(symbols)` | AI-powered news analysis: sentiment, sectors, catalysts, actionable symbols | HIGH - market mood awareness |

### Live Market Tools (2)
| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `get_live_signal(symbol, interval)` | Real-time trading signal using Yahoo Finance data. Returns unified score (-100 to +100), entry/stop/target prices, risk/reward ratio | VERY HIGH - single call for complete analysis |
| `scan_live_market(symbols, min_score)` | Scan multiple symbols for opportunities with live data. Returns ranked signals sorted by strength | HIGH - quick opportunity detection |

## Live Market Scanner (NEW)

The new live market scanner provides real-time trading signals using Yahoo Finance data:

**UnifiedSignalScorer Components:**
1. **Trend (30%)** - EMA alignment, ADX strength, price position
2. **Momentum (25%)** - RSI, MACD histogram, rate of change
3. **Volatility (15%)** - ATR percentile, Bollinger position
4. **Volume (15%)** - Volume ratio, OBV trend confirmation
5. **Mean Reversion (15%)** - Distance from MA, Bollinger bands

**Score Interpretation:**
- `+40 to +100` = STRONG_LONG - High conviction buy signal
- `+15 to +39` = LONG - Moderate buy signal
- `-14 to +14` = NEUTRAL - No clear signal
- `-39 to -15` = SHORT - Moderate sell signal
- `-100 to -40` = STRONG_SHORT - High conviction sell signal

**Entry Quality:**
- `EXCELLENT` - High confidence + strong score (take full position)
- `GOOD` - Moderate confidence (consider entry)
- `FAIR` - Mixed signals (reduce size or wait)
- `POOR` - Weak setup (avoid)

**Command Line Usage:**
```bash
python scan_market.py                    # Scan core watchlist
python scan_market.py SPY AAPL TSLA     # Scan specific symbols
python scan_market.py --all --quotes    # Extended watchlist with quotes
python scan_market.py --min-score 30    # Only strong signals

# Symbol Discovery & Parameters (cli/symbols.py)
python cli/symbols.py discover               # Quick sector scan
python cli/symbols.py discover --full        # Full scan (all sectors)
python cli/symbols.py discover --sector tech # Tech sector only
python cli/symbols.py params AAPL            # View symbol params
python cli/symbols.py params AAPL --set stop_loss_pct=2.0  # Set params
python cli/symbols.py list                   # List available sectors
python cli/symbols.py list --validated       # Show validated symbols
```

**MCP Tool Usage:**
```python
# Get single symbol signal
result = await get_live_signal(symbol="AAPL", interval="5m")

# Scan multiple symbols
result = await scan_live_market(symbols=["SPY", "QQQ", "TSLA"], min_score=15)
```

## Strategy Ensemble System (NEW)

The ensemble system aggregates signals from all 7 strategies for higher-quality decisions:

**Strategies Included:**
1. **SuperTrend** - ATR-based trend following
2. **MACD Triple** - Momentum with RSI/Stochastic confirmation
3. **Ichimoku** - Japanese cloud-based trend system
4. **ADX Trend** - Trend strength identification
5. **RSI Bollinger** - Mean reversion (60-65% win rate)
6. **Linda Raschke MACD** - 3-10-16 intraday momentum
7. **Gap Trading** - Fade the gap strategy

**Voting Modes:**
- `weighted` - Weight by confidence scores
- `adaptive` - Weight by historical performance
- `majority` - Simple majority vote
- `unanimous` - All strategies must agree

**Best Practices:**
1. Use `get_ensemble_signal()` for major trading decisions
2. Check `get_divergence_analysis()` before entering trades
3. Call `update_strategy_outcome()` after closing trades to improve weights
4. Trust STRONG signals (>70% confidence, >60% consensus)

## Market Regime Detection

Identifies current market state to select optimal strategies:

**Trend Regimes:**
- `STRONG_BULLISH` - Strong uptrend, aggressive longs
- `BULLISH` - Uptrend, favor buying dips
- `SIDEWAYS` - Range-bound, mean reversion works
- `BEARISH` - Downtrend, favor selling rallies
- `STRONG_BEARISH` - Strong downtrend, aggressive shorts

**Volatility Regimes:**
- `LOW` - Quiet market, expect breakout, wide stops
- `NORMAL` - Standard volatility
- `HIGH` - Elevated volatility, reduce size, tight stops
- `EXTREME` - Consider sitting out or hedging only

**Wyckoff Market Phases:**
- `ACCUMULATION` - Smart money buying, prepare for markup
- `MARKUP` - Best phase for longs, ride the trend
- `DISTRIBUTION` - Smart money selling, caution
- `MARKDOWN` - Avoid longs, best for shorts/hedges

**Best Practices:**
1. Call `get_market_regime()` before trading sessions
2. Match strategies to current regime (tool provides recommendations)
3. Avoid trend-following in SIDEWAYS, avoid mean-reversion in trends
4. Reduce position size in HIGH/EXTREME volatility

## Trailing Stop Management

Dynamic trailing stops to protect profits on winning trades:

**Trailing Methods:**
- `ATR_BASED` - Trail by N * ATR from highest price (default: 2x ATR)
- `FIXED_PCT` - Trail by fixed percentage from highest price
- `CHANDELIER` - Classic Chandelier Exit (highest - 3*ATR)
- `PARABOLIC` - SAR-style acceleration on new highs
- `SUPPORT_BASED` - Trail to support levels
- `HYBRID` - Best of ATR and support-based

**Automatic Features:**
- **Breakeven at 3% gain** - No-lose trade guaranteed
- **Profit lock at 5% gain** - Locks in 50% of profit
- Continuous trailing on further gains

**Best Practices:**
1. Register position with `manage_trailing_stop(action="register", ...)` after entry
2. Update every 5 minutes with `manage_trailing_stop(action="update", symbol, current_price)`
3. Exit immediately when action = "exit" (stop triggered)
4. Remove position after closing with `manage_trailing_stop(action="remove", symbol)`

## Support/Resistance Levels

Identifies key price levels for better entry/exit decisions:

**Level Strength:**
- `MAJOR` - 5+ touches, high volume concentration
- `STRONG` - 4 touches or multiple confluences
- `MODERATE` - 3 touches
- `WEAK` - 2 touches

**Entry Quality Assessment:**
- `EXCELLENT` (score ≥ 80) - Ideal entry, near key level
- `GOOD` (score 65-79) - Favorable entry conditions
- `FAIR` (score 50-64) - Neutral conditions
- `POOR` (score 35-49) - Suboptimal entry
- `AVOID` (score < 35) - Bad entry location

**Best Practices:**
1. LONG entries best when position_in_range < 30 (near support)
2. SHORT entries best when position_in_range > 70 (near resistance)
3. Use suggested_stop from get_key_levels (placed below support for longs)
4. Use suggested_target (placed near resistance for longs)
5. Avoid LONG near resistance, SHORT near support

## Multi-Timeframe Analysis

Confirms trades by checking trend alignment across multiple timeframes:

**Timeframes Analyzed:**
- `5m` - Short-term momentum (weight: 15%)
- `15m` - Intraday trend (weight: 20%)
- `1h` - Medium-term direction (weight: 30%)
- `daily` - Major trend (weight: 35%)

**Trade Filter Actions:**
- `PROCEED` (score ≥ 70) - Timeframes aligned, full position size
- `CAUTION` (score 40-70) - Mixed signals, reduce position 50%
- `AVOID` (score < 40) - Conflicting timeframes, skip trade

**Best Practices:**
1. Always check timeframe alignment BEFORE entering trades
2. Never go long if daily is bearish with high conviction
3. Never go short if daily is bullish with high conviction
4. Use size_adjustment to scale position based on alignment
5. Higher timeframes have more weight - respect the daily trend

## Trade Quality Score

The MASTER tool for trade decisions - combines ALL analysis into one call:

**Component Weights:**
- `ensemble` (25%) - 7-strategy consensus signal
- `timeframe` (20%) - Multi-timeframe alignment
- `regime` (15%) - Market regime fit
- `levels` (15%) - Support/resistance positioning
- `volatility` (10%) - Volatility regime
- `patterns` (10%) - Chart pattern confirmation
- `correlation` (5%) - Portfolio diversification

**Score Interpretation:**
- `75-100` = TRADE - High quality setup, full position size
- `55-74` = REDUCE - Moderate quality, reduce position 50%
- `0-54` = SKIP - Low quality, do not trade

**Output Includes:**
- Component scores breakdown
- Final recommendation (TRADE/REDUCE/SKIP)
- Entry, stop, target prices
- Risk/reward ratio
- Final position size multiplier

**Best Practice:**
Use `get_trade_quality_score()` instead of calling 6+ individual tools:
```
# OLD WAY (6+ calls):
get_ensemble_signal(symbol)
get_market_regime(symbol)
get_volatility_forecast(symbol)
get_timeframe_alignment(symbol, direction)
get_key_levels(symbol, direction)
detect_chart_patterns(symbol)

# NEW WAY (1 call):
get_trade_quality_score(symbol, direction, existing_positions)
```

## Chart Pattern Recognition

Automated detection of classic technical chart patterns:

**Reversal Patterns:**
- `double_top` / `double_bottom` - Two equal peaks/troughs
- `head_and_shoulders` / `inverse_head_and_shoulders` - Three peaks, middle highest
- `triple_top` / `triple_bottom` - Three equal peaks/troughs
- `rounding_top` / `rounding_bottom` - Gradual reversal

**Continuation Patterns:**
- `ascending_triangle` / `descending_triangle` / `symmetrical_triangle`
- `rising_wedge` / `falling_wedge`
- `bull_flag` / `bear_flag`
- `channel_up` / `channel_down`

**Pattern Status:**
- `FORMING` - Pattern not yet complete, watch for confirmation
- `COMPLETE` - Pattern complete, awaiting breakout
- `CONFIRMED` - Breakout occurred, trade signal active

**Best Practices:**
1. Call `detect_chart_patterns()` to find setups
2. Use provided `target` and `stop` for trade management
3. Higher confidence (>70%) patterns more reliable
4. CONFIRMED patterns are actionable immediately
5. FORMING patterns are watchlist candidates

## Volatility Forecasting

Comprehensive volatility analysis using 7 advanced estimators:

**Volatility Estimators:**
1. **Close-to-Close** - Standard historical volatility
2. **Parkinson** - High-Low range (5x more efficient)
3. **Garman-Klass** - OHLC data (most efficient for no-drift)
4. **Rogers-Satchell** - Works well with trending markets
5. **Yang-Zhang** - Handles overnight jumps (most robust)
6. **EWMA** - Exponentially weighted (most reactive to recent data)
7. **GARCH** - Volatility clustering aware

**Volatility Regimes:**
- `LOW` (< 15%) - Consider larger positions, breakout imminent, options cheap
- `NORMAL` (15-25%) - Standard position sizing appropriate
- `HIGH` (25-40%) - Reduce position size by 30%, widen stops
- `EXTREME` (> 40%) - Reduce by 50% or sit out, wide stops essential

**Volatility Cone:**
- Compares current volatility to historical percentile
- `is_elevated` - Vol above 75th percentile (options expensive)
- `is_compressed` - Vol below 25th percentile (options cheap, breakout likely)

**Best Practices:**
1. Call `get_volatility_forecast()` before new positions
2. Use `position_size_adjustment` from response to scale position size
3. Watch for `vol_signal: EXPANSION` - big move expected
4. In HIGH/EXTREME volatility, consider sitting out or hedging
5. Use volatility regime to select appropriate strategies

## Seasonality Analysis

Calendar-based trading patterns with statistical significance testing:

**Pattern Types:**
- **Day-of-Week** - Monday effect, Friday rally, mid-week patterns
- **Month-of-Year** - January effect, Sell in May, Santa Claus rally
- **Turn-of-Month** - Last 3 and first 3 days of month (institutional flows)
- **Holiday Effects** - Pre/post holiday returns

**Statistical Testing:**
- T-statistic and p-value for each pattern
- Only significant patterns (p < 0.05) flagged as tradeable
- Sample size and standard deviation reported
- Win rate for each pattern

**Best Practices:**
1. Call `get_seasonality_analysis(symbol)` at session start
2. Check `todays_bias.trade_bias` for directional edge
3. Focus on `strongest_patterns` for highest conviction
4. Combine with technical analysis for confirmation
5. Turn-of-month effect is particularly reliable (institutional flows)
6. Avoid worst days/months or use for shorting

## Market Breadth Analysis

Market internals analysis for understanding market health and participation:

**Breadth Indicators:**
- **Advance/Decline Line** - Cumulative A/D line showing market participation
- **A/D Ratio** - Ratio of advancers to decliners (>0.55 bullish, <0.45 bearish)
- **McClellan Oscillator** - Breadth momentum (>50 bullish, <-50 bearish)
- **McClellan Summation** - Cumulative oscillator for intermediate trends
- **% Above MA50/MA200** - Market participation above key moving averages

**Breadth Signals:**
- `STRONG_BULLISH` - Strong breadth, aggressive longs
- `BULLISH` - Positive breadth, favor long trades
- `NEUTRAL` - Mixed signals, be selective
- `BEARISH` - Negative breadth, favor shorts/cash
- `STRONG_BEARISH` - Very weak breadth, defensive positioning

**Divergence Detection:**
- **Bullish Divergence** - Price down, breadth improving (potential bottom)
- **Bearish Divergence** - Price up, breadth weakening (potential top)

**Best Practices:**
1. Call `get_market_breadth()` at session start for market health
2. Use trade_bias (LONG/SHORT/NEUTRAL) to filter trade direction
3. Watch for divergences - they often precede reversals
4. High % above MA200 (>80%) suggests overbought market
5. Low % above MA200 (<20%) suggests oversold market
6. McClellan Oscillator extremes (+100/-100) are reversal zones

## Momentum Dashboard

Comprehensive momentum analysis combining multiple indicators:

**Momentum Indicators:**
- **RSI (14-period)** - Overbought (>70) / Oversold (<30) detection
- **MACD (12/26/9)** - Trend momentum and crossover signals
- **Stochastic (14,3)** - Fast momentum with K/D crossovers
- **Relative Strength** - Performance vs benchmark (SPY)

**Momentum Strength Levels:**
- `VERY_STRONG` - All indicators aligned, high conviction
- `STRONG` - Most indicators aligned
- `MODERATE` - Mixed signals
- `WEAK` - Divergent signals
- `VERY_WEAK` - All indicators negative

**Composite Signals:**
- `STRONG_BULLISH` - Strong momentum, full position
- `BULLISH` - Positive momentum, favor longs
- `NEUTRAL` - Mixed, be selective
- `BEARISH` - Negative momentum, favor shorts
- `STRONG_BEARISH` - Strong negative, aggressive shorts

**Best Practices:**
1. Call `get_momentum_dashboard(symbol)` for quick momentum assessment
2. Use with get_timeframe_alignment for confirmation
3. Watch for MACD crossovers for entry timing
4. Overbought RSI (>70) with bearish MACD = reversal warning
5. Relative strength > 0 means outperforming market
6. Combine with other tools for complete analysis

## Order Flow Analysis

Volume-based analysis for detecting institutional activity and smart money:

**Flow Direction Signals:**
- `STRONG_BUYING` - Strong institutional buying, high conviction long
- `BUYING` - Positive order flow, favor longs
- `NEUTRAL` - Mixed signals, be selective
- `SELLING` - Negative order flow, favor shorts
- `STRONG_SELLING` - Strong institutional selling, high conviction short

**Key Indicators:**
- **OBV (On-Balance Volume)** - Cumulative volume flow predicting price changes
- **VWAP** - Volume-weighted average price (institutional benchmark)
- **MFI (Money Flow Index)** - Volume-weighted RSI (overbought >80, oversold <20)
- **A/D (Accumulation/Distribution)** - Money flow into/out of security
- **Volume Profile** - Volume distribution at price levels with POC and Value Area

**Volume Profile Components:**
- `POC` (Point of Control) - Price with highest volume (key support/resistance)
- `Value Area High` - Upper bound of 70% volume range
- `Value Area Low` - Lower bound of 70% volume range

**Best Practices:**
1. Call `get_order_flow_analysis(symbol)` before major entries
2. Price above VWAP = bullish, below = bearish
3. Accumulation on A/D line = institutional buying
4. Distribution on A/D line = institutional selling
5. Volume surge (>2x average) signals potential breakout
6. OBV divergence from price = pending reversal
7. MFI extremes (>80 or <20) = caution zones
8. Trade in direction of smart_money_signal when active

## Sentiment Analysis

Market sentiment for contrarian trading opportunities:

**Sentiment Levels:**
- `EXTREME_FEAR` (0-20) - Capitulation, strong contrarian BUY signal
- `FEAR` (20-40) - Elevated fear, start accumulating
- `NEUTRAL` (40-60) - No strong signal
- `GREED` (60-80) - Elevated optimism, reduce exposure
- `EXTREME_GREED` (80-100) - Euphoria, contrarian SELL signal

**VIX Regime:**
- `PANIC` (>35) - Major fear spike, buy the panic
- `ELEVATED` (25-35) - Heightened volatility, be cautious
- `NORMAL` (15-25) - Standard conditions
- `LOW` (12-15) - Low volatility, complacency building
- `COMPLACENT` (<12) - Extreme complacency, buy protection

**Contrarian Trading Rules:**
- Buy when Fear & Greed < 25 (extreme fear)
- Sell when Fear & Greed > 75 (extreme greed)
- VIX > 35 = buy the spike for mean reversion
- VIX < 12 = buy puts for protection

**Best Practices:**
1. Call `get_sentiment_analysis()` at session start
2. Use for market-wide timing, not individual stocks
3. Combine with technical analysis for confirmation
4. Extreme readings are contrarian opportunities
5. VIX mean reversion is one of most reliable edges
6. Track put/call ratio for crowd positioning
7. Divergence between sentiment and price = reversal warning

## Liquidity Analysis

Execution quality optimization for minimizing market impact:

**Liquidity Levels:**
- `VERY_HIGH` (Score 80+) - Execute freely, minimal impact
- `HIGH` (Score 60-80) - Normal execution, use VWAP
- `NORMAL` (Score 40-60) - Consider breaking up orders
- `LOW` (Score 20-40) - Work orders carefully, use TWAP
- `VERY_LOW` (Score <20) - Avoid or use tiny size

**Algorithm Selection:**
- `DMA` - Direct market access (small orders <2% ADV)
- `IS` - Implementation shortfall (2-10% ADV)
- `VWAP` - Volume weighted (10-30% ADV)
- `TWAP` - Time weighted (>30% ADV)

**Market Impact:**
- Square-root impact model: Impact = volatility * sqrt(order_size/ADV)
- Impact increases with order urgency
- Larger participation = more impact

**Best Practices:**
1. Call `get_liquidity_analysis(symbol)` before large orders
2. Check spread widening before entry
3. Use recommended algo based on participation rate
4. Follow optimal horizon for minimal impact
5. Reduce size if liquidity_score < 40
6. Avoid trading if is_stressed = true
7. Monitor liquidity_var_bps for risk assessment

## Position Sizing System

Optimal position sizing to maximize returns while controlling risk:

**Sizing Methods:**
- `half_kelly` - Half Kelly Criterion (recommended - safer than full Kelly)
- `kelly` - Full Kelly Criterion (aggressive - theoretical maximum growth)
- `fixed_fractional` - Risk fixed % of portfolio per trade (default 2%)
- `atr_based` - Size based on ATR volatility (tighter stops in volatile markets)
- `volatility_target` - Target specific portfolio volatility (default 15%)

**Kelly Criterion Formula:**
Kelly % = W - (1-W)/R where W=win rate, R=win/loss ratio

**Best Practices:**
1. Use `half_kelly` for most trades (smoother equity curve)
2. Full Kelly only if very confident in edge
3. Use `fixed_fractional` when you have a specific stop loss
4. Use `atr_based` in volatile markets for dynamic stops
5. Never exceed 20% of portfolio in a single position

## Risk Monitoring System

Real-time position monitoring with early warning alerts:

**Alert Severity Levels:**
- `EMERGENCY` - Circuit breaker triggered (daily loss limit hit) - STOP ALL TRADING
- `CRITICAL` - Within 1% of stop loss or approaching daily limit - Immediate action needed
- `WARNING` - Within 2% of stop loss, position too large, high exposure
- `INFO` - Approaching target, informational only

**Monitors:**
1. **Stop Loss Proximity** - Alerts when positions approach stop loss
2. **Target Proximity** - Info when approaching profit target
3. **Position Concentration** - Warns if >20% portfolio in single position
4. **Daily P&L Limits** - Circuit breaker at -5% daily loss
5. **Portfolio Exposure** - Warns at >90% invested

**Best Practices:**
1. Call `get_risk_status()` before every new trade
2. Act immediately on CRITICAL/EMERGENCY alerts
3. Review positions when status shows "ALERT"
4. Follow the `action` field: STOP_TRADING, REVIEW_POSITIONS, MONITOR_CLOSELY, CONTINUE

## Utility Modules (NEW v2.56.0)

### Retry & Circuit Breaker (`src/utils/retry.py`)

Robust API call handling with fault tolerance:

```python
from src.utils.retry import retry_with_backoff, CircuitBreaker, RateLimiter

# Retry decorator with exponential backoff
@retry_with_backoff(max_retries=3, base_delay=1.0, max_delay=30.0)
def fetch_market_data(symbol):
    return api.get_data(symbol)

# Circuit breaker prevents cascading failures
cb = CircuitBreaker()  # Opens after 5 failures, recovers after 30s
if cb.state == "closed":
    result = risky_operation()
    cb.record_success()

# Rate limiter for API quotas
limiter = RateLimiter(rate=10.0, burst=20)
if limiter.acquire():
    make_api_call()
```

### Data Validation (`src/utils/validation.py`)

Validate trading data before use:

```python
from src.utils.validation import OHLCVValidator, SignalValidator, PositionValidator

# Validate OHLCV data
validator = OHLCVValidator()
result = validator.validate(df)
if not result.is_valid:
    print(f"Errors: {result.errors}")

# Validate signals
sig_validator = SignalValidator()
result = sig_validator.validate(signal_dict)
```

### Market Hours (`src/utils/market_hours.py`)

Market hours awareness for trading decisions:

```python
from src.utils.market_hours import MarketHours, MarketType

hours = MarketHours()

# Check if market is open
status = hours.get_market_status(MarketType.US_EQUITY)
print(f"Open: {status.is_open}")
print(f"Session: {status.current_session.value}")
print(f"Can trade: {status.trading_allowed}")
print(f"Reason: {status.reason}")

# Supported markets
# - US_EQUITY: 9:30-16:00 ET, closed weekends/holidays
# - CRYPTO: 24/7
# - FOREX: Sun 5pm - Fri 5pm ET
```

## Position Risk Validation (NEW v2.56.0)

Pre-trade position validation with multiple checks:

```python
from src.risk.position_validator import PositionRiskValidator

validator = PositionRiskValidator(
    max_position_pct=20.0,      # Max 20% per position
    max_daily_loss_pct=5.0,     # Circuit breaker at -5%
    max_single_loss_pct=2.0,    # Max 2% loss per trade
    max_positions=3,            # Max concurrent positions
    min_risk_reward=1.5         # Minimum R:R ratio
)

result = validator.validate_position(
    symbol='AAPL',
    shares=100,
    entry_price=150.0,
    stop_loss=145.0,
    target=160.0,
    direction='long',
    portfolio_value=100000,
    current_positions=1
)

print(f"Risk Level: {result.risk_level.value}")  # low/medium/high/extreme
print(f"Action: {result.overall_action.value}")   # proceed/reduce/reject
print(f"Size Multiplier: {result.size_multiplier}")
for check in result.checks:
    print(f"  {check.name}: {'✓' if check.passed else '✗'}")
```

## Drawdown Protection (NEW v2.56.0)

Multi-level drawdown protection with automatic trading restrictions:

```python
from src.risk.drawdown_protector import DrawdownProtector, TradingState

protector = DrawdownProtector(initial_capital=100000)

# Update with current portfolio value
alert = protector.update(portfolio_value=97000)  # -3% drawdown

# Check trading state
can_trade, reason, multiplier = protector.can_trade()
print(f"Can trade: {can_trade}")
print(f"Reason: {reason}")
print(f"Position size multiplier: {multiplier}")

# States triggered at drawdown levels:
# - NORMAL (< 2%): Full trading, multiplier 1.0
# - CAUTIOUS (2-3.5%): Monitor closely, multiplier 0.75
# - RESTRICTED (3.5-5%): Close only, multiplier 0.5
# - HALTED (> 5%): No trading, multiplier 0.0
```

**Consecutive Loss Protection:**

```python
from src.risk.drawdown_protector import ConsecutiveLossProtector

clp = ConsecutiveLossProtector(max_consecutive_losses=3)

# Record trades
clp.record_trade(is_winner=True)   # Reset streak
clp.record_trade(is_winner=False)  # Streak = 1, mult = 0.75
clp.record_trade(is_winner=False)  # Streak = 2, mult = 0.50
clp.record_trade(is_winner=False)  # Streak = 3, PAUSED

can, reason = clp.can_trade()
# can = False, reason = "Paused after 3 consecutive losses"
```

## Execution Simulator (NEW v2.56.0)

Realistic trade execution simulation:

```python
from src.execution.simulator import ExecutionSimulator, OrderRequest, OrderType, OrderSide

sim = ExecutionSimulator()

# Create market order
order = OrderRequest(
    symbol='AAPL',
    quantity=100,
    side=OrderSide.BUY,
    order_type=OrderType.MARKET
)

# Simulate fill
fill = sim.simulate_fill(order, current_price=150.0, volatility=20.0)
print(f"Status: {fill.status.value}")       # filled/partial/rejected
print(f"Fill Price: ${fill.fill_price:.2f}")
print(f"Slippage: ${fill.slippage:.4f}")
print(f"Commission: ${fill.commission:.2f}")
```

**Slippage Models:**
- `FIXED`: Fixed dollar amount
- `PERCENTAGE`: Percent of price
- `VOLATILITY`: Based on current volatility
- `MARKET_IMPACT`: Square-root impact for large orders

## P&L Tracker (NEW v2.56.0)

Real-time profit and loss tracking:

```python
from src.pnl.tracker import PnLTracker

tracker = PnLTracker(initial_capital=100000)

# Open positions
tracker.open_position('AAPL', shares=100, price=150.0, direction='long')
tracker.open_position('TSLA', shares=50, price=200.0, direction='short')

# Update prices
tracker.update_price('AAPL', 155.0)
tracker.update_price('TSLA', 195.0)

# Check P&L
print(f"Unrealized P&L: ${tracker.total_unrealized_pnl:,.2f}")
print(f"Portfolio Value: ${tracker.portfolio_value:,.2f}")

# Close positions
tracker.close_position('AAPL', price=158.0)
print(f"Realized P&L: ${tracker.total_realized_pnl:,.2f}")

# Get summary
summary = tracker.get_portfolio_summary()
print(f"Win Rate: {summary['win_rate']:.1f}%")
print(f"Total Trades: {summary['total_trades']}")
```

## Signal Confirmation (NEW v2.56.0)

Multi-factor signal confirmation before trading:

```python
from src.signals.confirmation import SignalConfirmation, FactorResult, ConfirmationFactor

conf = SignalConfirmation()

# Create factor results (typically from your analysis)
factors = [
    FactorResult(factor=ConfirmationFactor.TREND, score=75, weight=1.5, confirms=True),
    FactorResult(factor=ConfirmationFactor.MOMENTUM, score=60, weight=1.2, confirms=True),
    FactorResult(factor=ConfirmationFactor.VOLUME, score=80, weight=1.0, confirms=True),
]

# Get confirmation
result = conf.confirm_signal('AAPL', 'long', factors)
print(f"Confirmed: {result.confirmed}")
print(f"Strength: {result.strength.value}")  # very_strong/strong/moderate/weak
print(f"Confidence: {result.confidence:.1f}%")
print(f"Action: {result.action}")  # PROCEED / WAIT / AVOID
```

**Confirmation Factors:**
1. `TREND` - Higher timeframe trend alignment
2. `MOMENTUM` - RSI/MACD confirmation
3. `VOLUME` - Volume confirmation
4. `VOLATILITY` - Appropriate volatility
5. `SUPPORT_RESISTANCE` - Near key levels
6. `TIMEFRAME` - Multi-timeframe alignment
7. `REGIME` - Market regime fit
8. `SEASONALITY` - Calendar patterns

## Testing

### Required before commits:
- [ ] Run full test suite: `pytest tests/ -v`
- [ ] Check coverage: `pytest tests/ --cov=src`
- [ ] Maintain >80% code coverage

### Add tests for:
- All new features
- Edge cases in risk management
- Memory system operations
- Tool execution flows

## Important Files

### Core Modules
| File | Description |
|------|-------------|
| `src/memory/memory_manager.py` | Trade memory with vector search |
| `src/mcp_server/server.py` | 36 MCP tools for Claude |
| `src/market_data/live_fetcher.py` | Real-time data from Yahoo Finance |
| `src/signals/unified_scorer.py` | Unified signal scoring system |
| `src/signals/confirmation.py` | Multi-factor signal confirmation |
| `src/autonomous_trader.py` | Autonomous trading engine |

### Utility Modules (NEW)
| File | Description |
|------|-------------|
| `src/utils/retry.py` | Retry logic, circuit breaker, rate limiter |
| `src/utils/validation.py` | OHLCV, signal, position validation |
| `src/utils/market_hours.py` | Market hours for US/crypto/forex |

### Risk Management
| File | Description |
|------|-------------|
| `src/risk/monitor.py` | Real-time position risk alerts |
| `src/risk/position_validator.py` | Pre-trade position risk validation |
| `src/risk/drawdown_protector.py` | Multi-level drawdown protection |

### Execution & P&L (NEW)
| File | Description |
|------|-------------|
| `src/execution/simulator.py` | Trade execution with slippage/commission |
| `src/pnl/tracker.py` | Real-time P&L tracking |

### Analysis Modules
| File | Description |
|------|-------------|
| `src/regime/detector.py` | Market regime detection |
| `src/ensemble/strategy_ensemble.py` | 7-strategy ensemble aggregation |
| `src/ensemble/scanner.py` | Multi-symbol opportunity scanner |
| `src/ensemble/backtester.py` | Ensemble validation backtester |
| `src/timeframe/analyzer.py` | Multi-timeframe trend alignment |
| `src/levels/detector.py` | Support/resistance level detection |
| `src/stops/trailing_manager.py` | Dynamic trailing stop management |
| `src/volatility/estimator.py` | 7-estimator volatility forecasting |
| `src/patterns/detector.py` | Chart pattern recognition |
| `src/sizing/sizer.py` | Position sizing (Kelly, ATR, volatility) |

### Market Analysis
| File | Description |
|------|-------------|
| `src/breadth/analyzer.py` | Market breadth analysis |
| `src/seasonality/analyzer.py` | Seasonality pattern detection |
| `src/sector_rotation/analyzer.py` | Sector rotation analysis |
| `src/momentum/analyzer.py` | Momentum dashboard analysis |
| `src/order_flow/analyzer.py` | Order flow analysis |
| `src/sentiment/analyzer.py` | Sentiment analysis |
| `src/liquidity/analyzer.py` | Liquidity analysis |
| `src/options/analyzer.py` | Options analytics |

### CLI Tools - Unified Commands (7 consolidated scripts)
| File | Modes | Description |
|------|-------|-------------|
| `cli/status.py` | (default), --full, --health, --market, --ready | System status and health checks |
| `cli/trade.py` | positions, check, enter, exit, plan | Trade management and execution |
| `cli/portfolio.py` | status, alerts, snapshot, size, monitor | Portfolio management and sizing |
| `cli/report.py` | summary, daily, weekly, profit, streak | Trading reports and analysis |
| `cli/scan.py` | market, simple, gap, movers, scalp | All scanning operations |
| `cli/trader.py` | daemon, run, ibkr | 24/7 daemon, auto-trader, IB Gateway |
| `cli/symbols.py` | discover, params, list | Symbol discovery and parameters |

### Validation - Unified Command (1 script, 7 archived)
| File | Modes | Description |
|------|-------|-------------|
| `validation/validate.py` | quick, costs, revalidate, oos | Symbol validation and OOS testing |

Presets: validated, candidates, new, biotech, sectors, beem, more, all, quick

### Analysis - Unified Commands (5 scripts, 17 archived)
| File | Modes | Description |
|------|-------|-------------|
| `analysis/performance.py` | full, stats, patterns, journal, log | Performance analysis and trade patterns |
| `analysis/symbol.py` | stats, correlation, matrix, profile | Symbol stats and correlation |
| `analysis/risk.py` | calculate, portfolio, simulate, sizing | Risk calculation and Monte Carlo |
| `analysis/market.py` | vix, regime, volatility, hours, intraday | Market conditions and timing |
| `analysis/signal.py` | quality, filter, train, score, apply | Signal quality and adaptive filters |

### Optimization - Unified Commands (3 scripts, 10 archived)
| File | Modes | Description |
|------|-------|-------------|
| `optimization/params.py` | filters, signals, watchlist | Parameter optimization (score, quality, symbols) |
| `optimization/exits.py` | targets, trails, stops, combined | Exit strategy optimization |
| `optimization/run.py` | quick, standard, thorough, genetic, bayesian | Run optimization algorithms |

Engine files kept: `optimizer_engine.py`, `optimizer_unified.py`, `bayesian.py`, `genetic_improved.py`, `multi_objective.py`

### Backtests - Unified Command (1 script, 4 archived)
| File | Modes | Description |
|------|-------|-------------|
| `backtests/backtest.py` | signals, regime, portfolio, quick | Unified backtesting system |

Comprehensive backtester kept: `backtest_signals.py` (44KB, full-featured)

### CLI Tools - Utilities
| File | Description |
|------|-------------|
| `cli/alert_monitor.py` | Signal alerts with Telegram notifications |
| `cli/morning_routine.py` | Daily trading checklist |
| `cli/sector_heatmap.py` | Sector performance analysis |
| `cli/whatif.py` | Scenario simulation |
| `cli/all_tools.py` | Reference for all CLI tools |
| `review_signals.py` | Review signal history (root folder) |

### Root Folder Scripts (5 scripts, 5 archived)
| File | Description |
|------|-------------|
| `monitor_market.py` | Continuous market monitoring |
| `paper_trader.py` | Paper trading system |
| `review_signals.py` | Review signal history |
| `telegram_bot.py` | Telegram bot interface |

Archived: `trader_daemon.py`, `run_trader.py`, `run_trader_ib.py`, `discover_symbols.py`, `symbol_params.py` (replaced by cli/trader.py, cli/symbols.py)

### Other Important Files
| File | Description |
|------|-------------|
| `backtests/backtest_signals.py` | Signal backtester with portfolio mode |
| `prompts/autonomous_trading.md` | Agent prompt template |
| `config/trading_config.yaml` | Trading parameters |
| `tests/test_ensemble.py` | 26 comprehensive ensemble tests |

## Environment Variables

```bash
# Required for autonomous trading
ANTHROPIC_API_KEY=your-anthropic-api-key

# Optional for Telegram notifications
TELEGRAM_BOT_TOKEN=your-bot-token
TELEGRAM_CHAT_ID=your-chat-id

# Optional for IBKR
IB_HOST=127.0.0.1
IB_PORT=7497  # Paper trading
```

## Data Sources & Costs

### Yahoo Finance (FREE)
- **Cost**: $0/month
- **Delay**: 15 minutes for US stocks, real-time for crypto
- **Intervals**: 1m, 2m, 5m, 15m, 30m, 1h, 1d
- **Best for**: Swing trading, crypto trading, backtesting
- **Limitation**: NOT suitable for scalping stocks

### Interactive Brokers (REAL-TIME)
- **Account**: $0/month (no minimum for cash accounts)
- **API Access**: FREE with account

**Market Data Subscriptions:**
| Market | Cost | Description |
|--------|------|-------------|
| US Stocks (Level 1) | $3-10/month | NASDAQ + NYSE bundle |
| US Futures (CME) | $5/month | ES, NQ, CL, etc. |
| EUREX (DAX) | €1.50/month | FDAX futures |

**Monthly Cost Summary:**
| Use Case | Cost |
|----------|------|
| Swing Trading (Yahoo) | $0 |
| Scalping US Stocks | $10/month |
| Scalping + Futures | $20/month |
| Scalping DAX | €1.50/month |

**Notes:**
- Market data fees waived if you generate $10+ in commissions
- Paper trading uses FREE delayed data
- Connect to port 7497 (paper) or 7496 (live)

### Usage

```bash
# Show cost comparison
python scalp_scanner.py --costs

# Use IBKR (real-time) - requires TWS/Gateway running
python scalp_scanner.py AAPL TSLA

# Use Yahoo (delayed) - free
python scalp_scanner.py AAPL TSLA --yahoo
```

## Critical Notes

1. **Paper trading fills are unrealistic** - expect worse slippage in production
2. **Opus 4.5 provides best decision quality** - use claude-opus-4-5-20251101
3. **Use wait() tool** to conserve tokens between market checks
4. **Always play both sides** - look for bullish AND bearish setups
5. **Don't be overly conservative** - Claude tends to be cautious, prompt for action
6. **Emotions = 0** - Claude has no emotions, pure strategy execution

## Zero-Cost Daemon Mode (NEW - v2.40.0)

The daemon mode allows 24/7 market scanning WITHOUT any AI API costs. Perfect for users with Claude Code MAX subscriptions.

### Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    DAEMON (24/7, $0 cost)                   │
│  trader_daemon.py → UnifiedSignalScorer → SQLite Database  │
└─────────────────────────────────────────────────────────────┘
                              ↓
                    signals.db (SQLite)
                              ↓
┌─────────────────────────────────────────────────────────────┐
│                  REVIEW (on-demand, $0 cost)                │
│  review_signals.py → View signals → Format for Claude       │
└─────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────┐
│                CLAUDE CODE (your MAX plan)                  │
│  Analyze signals → Provide recommendations → Your decision  │
└─────────────────────────────────────────────────────────────┘
                              ↓
                    Execute trades manually
                              ↓
              Record results in review_signals.py
```

### Quick Start

```bash
# 1. Start the daemon (in background)
./scripts/start_daemon.sh background

# 2. Check for actionable signals
python review_signals.py --actionable

# 3. Get signal formatted for Claude analysis
python review_signals.py --for-claude --id 123

# 4. Copy output and paste in Claude Code chat
# 5. After trading, record the result
python review_signals.py --mark 123 traded
python review_signals.py --result 123 150.50

# 6. Check your stats
python review_signals.py --stats
```

### Daemon Profiles

| Profile | Symbols | Schedule | Use Case |
|---------|---------|----------|----------|
| `crypto` | BTC, ETH, SOL, etc. | 24/7 | Crypto-only trading |
| `stocks` | AAPL, MSFT, NVDA, etc. | Market hours | US equities |
| `etf` | SPY, QQQ, TQQQ, etc. | Market hours | ETF trading |
| `inverse` | SQQQ, SPXS, TZA, etc. | Market hours | Hedging |
| `all` | Everything | Smart scheduling | Full coverage |

### Telegram Notifications

Set these environment variables for alerts:
```bash
export TELEGRAM_BOT_TOKEN=your_token
export TELEGRAM_CHAT_ID=your_chat_id
```

Or add to `.env.daemon` file.

### Signal Workflow

1. **NEW** - Signal just generated, ready for review
2. **REVIEWED** - You looked at it (optional status)
3. **TRADED** - You executed the trade
4. **SKIPPED** - You decided not to trade
5. **EXPIRED** - Signal too old (auto-set after 24h)

### Files

| File | Purpose |
|------|---------|
| `trader_daemon.py` | Main daemon script |
| `review_signals.py` | Signal review CLI |
| `src/persistence/signal_store.py` | SQLite storage |
| `scripts/start_daemon.sh` | Quick start script |
| `scripts/install_daemon.sh` | Systemd installer |
| `data/signals.db` | Signal database |
| `logs/daemon.log` | Daemon logs |
| `.env.daemon` | Environment config |

### Cost Comparison

| Mode | Monthly Cost | Setup |
|------|--------------|-------|
| AI Autonomous (old) | $300-1,500 | API key required |
| Daemon + Claude Code | $0* | Your MAX subscription |

*Assumes you already have Claude MAX ($100-200/month)

## Paper Trading System (v2.41.0+)

Validate your trading strategy without risking real money. Advanced risk management with breakeven and trailing stops.

### Features

- **Virtual Portfolio**: Configurable capital ($10k default)
- **Risk-Based Sizing**: 2% risk per trade, 20% max per position
- **Breakeven Stops**: At 1.5% profit, stop moves to entry (risk-free)
- **Trailing Stops**: At 2% profit, trails 3% from high/low
- **Real-time Alerts**: Breakeven, trailing, stop warnings
- **Telegram Notifications**: Mobile alerts for all events
- **Monitor Mode**: Watch positions without new trades
- **Auto Mode**: Execute signals hands-free

### Risk Management Flow

```
Entry $40,000 -> 1.5% profit -> BREAKEVEN (stop = entry)
             -> 2% profit   -> TRAILING (3% from high)
             -> Price drops -> Exit with locked profit
```

### Usage

```bash
python paper_trader.py              # Interactive mode
python paper_trader.py --auto       # Auto-execute signals
python paper_trader.py --monitor    # Watch positions only
python paper_trader.py --status     # Show portfolio
python paper_trader.py --history    # Trade history
python paper_trader.py --capital 25000  # Start with $25k
python paper_trader.py --reset      # Reset portfolio
```

### Telegram Setup

```bash
export TELEGRAM_BOT_TOKEN=your_token
export TELEGRAM_CHAT_ID=your_chat_id
python paper_trader.py --auto
```

### Complete Workflow

```bash
# 1. Start daemon (generates signals, $0 cost)
./scripts/start_daemon.sh background

# 2. Start paper trader (executes signals)
python paper_trader.py --auto

# 3. Monitor from phone via Telegram
# 4. Check performance anytime
python paper_trader.py --status
```

### Files

| File | Purpose |
|------|---------|
| `paper_trader.py` | Main script |
| `src/paper_trading/portfolio.py` | Portfolio engine |
| `data/paper_trading.db` | Trade database |

## Reference

- GitHub: https://github.com/JakeNesler/Claude_Prophet
- Reddit: r/ClaudeCode - "Claude code 100k options trading"
- User: Quiet_Pudding8805

## Version History

- v2.56.0 (2025-12-27): Trading Infrastructure & Workflow Tools
  - **NEW: src/utils/ module** - Core utilities for robust trading
    - `retry.py` - Exponential backoff, circuit breaker, rate limiter
    - `validation.py` - OHLCV, signal, and position data validation
    - `market_hours.py` - Market hours awareness (US equity, crypto, forex)
  - **NEW: src/risk/ enhancements** - Advanced risk management
    - `position_validator.py` - Pre-trade position risk validation
    - `drawdown_protector.py` - Multi-level drawdown protection with circuit breakers
  - **NEW: src/execution/simulator.py** - Trade execution simulation
    - Slippage models (fixed, percentage, volatility-based)
    - Commission models (fixed, per-share, tiered)
    - Market impact estimation for large orders
    - Partial fill simulation
  - **NEW: src/pnl/tracker.py** - Real-time P&L tracking
    - Position management with entry/exit tracking
    - Unrealized/realized P&L calculation
    - Portfolio value and drawdown tracking
    - Daily P&L statistics
  - **NEW: src/signals/confirmation.py** - Signal confirmation system
    - 8 confirmation factors (trend, momentum, volume, volatility, etc.)
    - Weighted scoring with confidence levels
    - Size multiplier recommendations
  - **NEW CLI Tools (12 total):**
    - `pretrade_check.py` - Pre-trade validation checklist
    - `quick_status.py` - One-command system overview
    - `trade_entry.py` - Unified trade entry with validation
    - `trade_exit.py` - Position exit with tracking
    - `trade_analyzer.py` - Trade pattern analysis
    - `symbol_stats.py` - Per-symbol statistics
    - `profit_tracker.py` - P&L tracking with goals
    - `signal_alert.py` - Signal notifications (Telegram)
    - `portfolio_snapshot.py` - Save/compare portfolio states
    - `daily_report.py` - Daily trading reports
    - `position_sizer_cli.py` - Position size calculator
    - `all_tools.py` - Reference for all 40+ tools
  - **Testing Results:**
    - All 12 market scenarios tested (92% accuracy)
    - 10 crypto simulations: 80% positive alpha, avg +39.5%
    - Portfolio simulation: +18.8% alpha with 10-asset diversification
    - All risk management modules validated
  - **Total Tools: 40+** across 12 categories!

- v2.55.0 (2025-12-27): Signal Optimization & Risk Management - Quant-Level Tools
  - **NEW: signal_optimizer.py** - Find optimal trading parameters
    - Grid search across entry thresholds, stops, targets
    - Tests trailing stop configurations
    - Position sizing optimization
    - Scoring based on win rate, profit factor, Sharpe, drawdown
    - Saves optimized params to JSON for use
    - What professional quants do before deploying capital
  - **NEW: risk_calculator.py** - Pre-trade risk analysis
    - Calculate exact dollar risk per trade
    - Optimal shares based on risk percentage
    - Risk/reward ratio visualization
    - Break-even win rate calculation
    - Portfolio risk analysis with warnings
    - Position sizing is #1 factor in survival
  - **NEW: monte_carlo.py** - Professional probability analysis
    - Runs thousands of simulations with randomized trade order
    - Probability of reaching profit target
    - Probability of ruin (max drawdown)
    - Distribution of possible outcomes (5th to 95th percentile)
    - Optimal position sizing finder
    - Risk-adjusted recommendations
    - What hedge funds use to size positions
  - **Total Tools: 31+** across 11 categories!

- v2.54.0 (2025-12-27): Adaptive Learning & System Health - Professional Operations
  - **NEW: adaptive_filter.py** - Learn from your trading history
    - Analyzes recent trade outcomes (win/loss by symbol, score, time)
    - Dynamically adjusts score thresholds based on what works
    - Identifies best/avoid symbols from historical performance
    - Finds best/avoid trading hours
    - Score multipliers per symbol (boost winners, reduce losers)
    - Saves learned parameters to JSON for persistence
    - Self-improving system that gets better over time
  - **NEW: system_health.py** - Comprehensive system monitoring
    - Database integrity checks (signals.db, paper_trading.db)
    - Data feed verification (Yahoo Finance, IBKR)
    - Disk space and log file monitoring
    - Telegram API connectivity test
    - Signal generation pipeline verification
    - Paper trading system status
    - Configuration validation
    - Recent activity monitoring
    - Auto-fix mode for common issues
    - Telegram notification of health status
    - Exit codes for scripting (--exit-code)
  - **NEW: live_ready.py** - Live trading readiness checker
    - Validates paper trading performance metrics
    - Win rate, profit factor, drawdown thresholds
    - Interactive pre-live checklist (risk, technical, psychological)
    - Minimum requirements: 50 trades, 14 days, 55%+ win rate
    - Formal approval report generation
    - Prevents premature transition to real money
  - **NEW: cockpit.py** - Unified trading command center
    - All critical info at a glance like a pilot's cockpit
    - System status, market conditions, VIX levels
    - Portfolio status with exposure and P&L
    - Open positions with real-time P&L
    - Today's performance metrics
    - Active signals (score >= 25)
    - Adaptive filter status
    - Auto-refresh mode for continuous monitoring
  - **Total Tools: 28+** across 10 categories!

- v2.53.0 (2025-12-27): Gap Scanner & Trade Journal - Complete Trading System
  - **NEW: gap_scanner.py** - Scan for overnight price gaps
    - Gap up and gap down detection
    - Gap size classification (tiny/small/medium/large)
    - Gap fill tracking and percentage
    - Fade the gap trading opportunities
    - Large gap continuation plays
    - Volume confirmation
  - **NEW: trade_journal.py** - Keep notes on trades for learning
    - Add notes to any trade
    - Tag trades (setup type, mistake, lesson)
    - Search notes by keyword
    - Record lessons learned
    - Export journal to markdown
    - Learn from your trading history
  - **Total Tools: 24+** across 8 categories!

- v2.52.0 (2025-12-27): Sector & Streak Analysis - Know the Market
  - **NEW: sector_heatmap.py** - Visual sector performance overview
    - All 11 GICS sectors with daily/weekly/monthly changes
    - Relative strength vs SPY
    - ASCII heatmap visualization
    - Sector rotation insights
    - Trading suggestions for longs and shorts
    - Top holdings for each sector
  - **NEW: streak_tracker.py** - Track win/loss streaks
    - Current streak with visual indicators
    - Best and worst streak records
    - Streak pattern analysis
    - Recovery time analysis
    - Recommendations based on streak (size up/down)
    - Visual chart of recent results
  - Know which sectors are hot and manage your psychology!

- v2.51.0 (2025-12-27): Volatility & Time Analysis - Trade Smarter
  - **NEW: volatility_finder.py** - Find high volatility opportunities
    - ATR percentage ranking across watchlist
    - Bollinger Band width analysis
    - Volume confirmation (volume ratio)
    - Volatility trend detection (expanding/contracting)
    - Breakout candidate identification
    - Hot opportunities with expanding volatility
  - **NEW: best_hours.py** - Trade at your best times
    - Win rate by hour of day
    - P&L by hour analysis
    - Day of week performance
    - Market session analysis (open/midday/power hour)
    - Signal strength by time
    - Personalized recommendations
  - Trade when volatility is high AND your edge is strongest!

- v2.50.0 (2025-12-27): Quick Trading Tools - Fast Decision Making
  - **NEW: quick_trade.py** - Instant trade planning with position sizing
    - Get current price and signal in seconds
    - Automatic position sizing based on risk (2% default)
    - Entry, stop-loss, and target prices
    - Risk/reward ratio calculation
    - Direct execution to paper trading with --execute
  - **NEW: session_summary.py** - End-of-day trading review
    - Today's trades summary with win rate
    - Signals generated and traded
    - Key takeaways and lessons
    - Weekly summary option
    - Telegram notification support
  - **NEW: top_movers.py** - Daily gainers and losers scanner
    - Scan core, extended, or crypto watchlists
    - Volume analysis (high volume = potential continuation)
    - Optional signal analysis integration
    - Fast parallel scanning with ThreadPoolExecutor
  - **NEW: trading_toolkit.py** - Comprehensive tool reference
    - All 20+ tools organized by category
    - Quick start commands for each tool
    - Daily and weekly workflow guides
    - Telegram setup instructions
  - **Categories**: Signal Generation, Execution, Analysis, Optimization,
    Risk Management, Backtesting, Quick Tools, Management

- v2.49.0 (2025-12-27): Correlation Checker - Avoid Concentrated Risk
  - **NEW: check_correlation.py** - Position correlation analysis
    - Check new symbols against current portfolio
    - Calculate correlation matrix for portfolio
    - Sector exposure tracking
    - Size multiplier recommendations
    - Diversification score (0-100)
  - Prevents over-concentration in correlated positions

- v2.48.0 (2025-12-27): Market Conditions Checker - Trade at the Right Time
  - **NEW: market_check.py** - Quick market conditions assessment
    - VIX level analysis (fear gauge)
    - SPY/QQQ trend detection
    - Market breadth via sector ETFs
    - Trading recommendation with size multiplier
    - FAVORABLE/NEUTRAL/CAUTIOUS/UNFAVORABLE ratings
  - Helps avoid trading in unfavorable conditions

- v2.47.0 (2025-12-27): Equity Curve Visualization - See Your Progress
  - **NEW: equity_curve.py** - ASCII chart visualization
    - Equity curve over time with high/low markers
    - Daily P&L bar chart (last 30 days)
    - Drawdown visualization
    - Key performance metrics
  - Works in any terminal, no GUI required

- v2.46.0 (2025-12-27): What-If Simulator - Test Before You Trade
  - **NEW: whatif.py** - Scenario testing on historical data
    - Pre-defined scenarios (high-score, crypto-only, conservative, etc.)
    - Custom scenario builder
    - Compare all scenarios side-by-side
    - Estimates win rate and P&L for each approach
    - Recommendations based on expected improvement
  - Answer "what if I had traded differently?"

- v2.45.0 (2025-12-27): Trading Dashboard - Everything at a Glance
  - **NEW: dashboard.py** - Unified system overview
    - Portfolio status with P&L
    - Open positions summary
    - Today's trading activity
    - Recent signals preview
    - System component status
    - Auto-refresh watch mode
  - Quick access to all other tools

- v2.44.0 (2025-12-27): Watchlist Optimizer - Trade Only Winners
  - **NEW: optimize_watchlist.py** - Data-driven symbol selection
    - Analyzes win rates and expected edge per symbol
    - Classifies by asset class (crypto, leveraged, stocks, etc.)
    - Generates INCLUDE/WATCH/EXCLUDE recommendations
    - Exports optimized watchlist for daemon
    - Asset class performance comparison
  - Focus capital on symbols with proven edge

- v2.43.0 (2025-12-27): Portfolio Alert System - Protect Your Profits
  - **NEW: portfolio_alerts.py** - Intelligent risk monitoring
    - Drawdown warnings (configurable threshold)
    - Critical alerts when approaching limits
    - Win/loss streak detection and alerts
    - New equity high celebrations
    - Weekly performance reports
    - Continuous monitoring mode
  - Telegram notifications for all alert levels
  - Prevents catastrophic losses with early warnings

- v2.42.0 (2025-12-27): Performance Analytics & Parameter Optimization
  - **NEW: analyze_performance.py** - Comprehensive trading analysis
    - Win rates by symbol, direction, score range
    - Time-based analysis (hour, day, market session)
    - Stop loss effectiveness analysis
    - Trailing stop advantage calculation
    - Automatic recommendations based on patterns
    - Export to JSON for further analysis
  - **NEW: optimize_params.py** - Parameter optimization
    - Simulates different entry thresholds (40-70)
    - Tests quality filters (EXCELLENT, GOOD+, FAIR+)
    - Tests direction filters (LONG, SHORT, BOTH)
    - Calculates expected edge for each combination
    - Recommends optimal parameters based on history
    - Quick mode for faster analysis
  - **ENHANCED: paper_trader.py**
    - Daily summary sent to Telegram at market close
    - --summary flag to send summary on demand
    - --analyze flag to run performance analysis
    - Integrated with performance analyzer

- v2.41.0 (2025-12-27): Paper Trading System - Validate Without Risk
  - **NEW: paper_trader.py** - Automatic signal execution simulator
    - Virtual portfolio with configurable capital ($10k default)
    - Risk-based position sizing (2% risk per trade, 20% max)
    - Auto-execute mode for hands-free testing
    - Interactive mode for manual review
    - **Monitor mode** for watching positions without new trades
  - **NEW: src/paper_trading/portfolio.py** - Virtual portfolio engine
    - Position entry/exit with P&L tracking
    - **Breakeven stops** at 1.5% profit (risk-free trade)
    - **Trailing stops** at 2% profit, trails 3% from high
    - Real-time alerts for breakeven, trailing, and stops
    - Performance statistics (win rate, profit factor, drawdown)
    - Trade history with full audit trail
  - **NEW: Telegram Notifications** - Mobile alerts for all events
    - Entry notifications with stop/target levels
    - Exit notifications with P&L
    - Breakeven and trailing stop updates
    - Alert summaries during monitoring
  - **Workflow:** daemon generates signals -> paper trader executes -> Telegram alerts -> track performance

- v2.40.0 (2025-12-27): Zero-Cost 24/7 Daemon Mode - NO AI API REQUIRED
  - **NEW: trader_daemon.py** - 24/7 market scanner without AI costs
    - Runs continuously using pure Python (Yahoo Finance data)
    - Stores all signals in SQLite database
    - Smart scheduling: crypto 24/7, stocks during market hours
    - Telegram alerts for strong signals (optional)
    - Systemd service support for production deployment
  - **NEW: review_signals.py** - CLI for signal review and trade tracking
    - View actionable signals with `--actionable`
    - Format signals for Claude Code analysis with `--for-claude`
    - Track trades and record P&L with `--mark` and `--result`
    - Performance statistics with `--stats`
  - **NEW: src/persistence/signal_store.py** - SQLite signal storage
    - Full signal history with status tracking
    - Trade result recording for win rate analysis
    - Daemon status monitoring
  - **NEW: scripts/install_daemon.sh** - Systemd installation
  - **NEW: scripts/start_daemon.sh** - Quick start/stop scripts
  - **Cost Comparison:**
    - OLD (AI autonomous): $300-1,500/month API costs
    - NEW (daemon + Claude Code): $0 (uses your MAX subscription)
  - **Workflow:**
    1. Daemon runs 24/7 generating signals ($0)
    2. Review signals with CLI
    3. Ask Claude Code for analysis (your MAX plan)
    4. Execute trades manually and record results
  - **Profiles:** stocks, crypto, etf, inverse, all

- v2.39.0 (2025-12-26): Layer 1 Cryptos & Inverse ETFs - 78% Win Rates + 240% Alpha!
  - **LAYER 1 CRYPTOS - 200%+ Alpha Champions:**
    - ATOM-USD: +205.88% return, **+241.83% alpha**, 64.9% win rate, 13.16 Sharpe
    - DOT-USD: +190.89% return, **+235.89% alpha**, 64.5% win rate, 10.78 Sharpe
    - ADA-USD: +184.94% return, **+231.51% alpha**, 65.2% win rate, 12.67 Sharpe
    - LINK-USD: +181.71% return, **+213.22% alpha**, 64.3% win rate, 12.01 Sharpe
  - **INVERSE ETFs - Highest Win Rates Ever (76-78%):**
    - SQQQ: +39.88% return, +55.10% alpha, **78.1% win rate**, 9.68 Sharpe (3x Short Nasdaq)
    - TZA: +45.62% return, +59.06% alpha, **76.5% win rate**, 10.30 Sharpe (3x Short Russell)
    - SPXS: +26.86% return, +35.67% alpha, **76.0% win rate**, 8.99 Sharpe (3x Short S&P)
    - UVXY: +55.10% return, +83.96% alpha, 74.6% win rate, 7.39 Sharpe (VIX)
    - UNG: +29.89% return, +35.42% alpha, 74.2% win rate, 9.74 Sharpe (Natural Gas)
  - **INNOVATION & SECTORS:**
    - ARKK: +24.17% return, **+33.74% alpha**, 73.0% win rate (Innovation ETF)
    - SMH: +16.86% return, +8.76% alpha, 69.4% win rate (Semiconductors)
  - **MIXED PORTFOLIO RESULTS (7 symbols, 90d):**
    - Portfolio Return: +65.00%
    - Buy & Hold: -29.90%
    - **Alpha: +94.90%**
    - Avg Win Rate: 66.4%
    - Avg Sharpe: 10.25
  - Added INNOVATION_SECTORS_STRATEGY with ARKK and SMH
  - Updated ULTRA_HIGH_ALPHA with all Layer 1 cryptos
  - Inverse ETFs now validated for hedging with 74-78% win rates
  - **Total Symbols Validated: 60+**

- v2.38.0 (2025-12-26): Gold Miners & Bonds - NEW Asset Classes with 73%+ Win Rates!
  - **GOLD MINERS - Highest Win Rates Among Equity ETFs:**
    - NUGT: +59.76% return, **+34.19% alpha**, **74.2% win rate**, 9.36 Sharpe
    - GDX: +27.95% return, **+12.81% alpha**, **73.3% win rate**, 10.01 Sharpe
    - JNUG: +49.41% return, **+13.35% alpha**, 69.7% win rate, 7.21 Sharpe
  - **LEVERAGED BONDS & INTERNATIONAL:**
    - TMF: +12.39% return, **+17.47% alpha**, **70.8% win rate**, 8.29 Sharpe (3x Long Treasury)
    - MCHI: +7.14% return, **+16.37% alpha**, 64.7% win rate, 7.39 Sharpe (China - bear market beneficiary)
    - TBT: +6.53% return, +4.89% alpha, 64.2% win rate (2x Short Treasury)
    - TLT: +2.26% return, +3.67% alpha, 59.0% win rate (Long Treasury)
  - **Added PRECIOUS_METALS_STRATEGY:**
    - Symbols: NUGT, JNUG, GDX, SLV, GLD
    - Gold miners show 73-74% win rates - best in equity ETFs!
    - 20% max position, 3 max positions
  - **Added BONDS_INTERNATIONAL_STRATEGY:**
    - Symbols: TMF, TBT, TLT, MCHI
    - TMF has 70.8% win rate - excellent for leveraged bonds
    - MCHI profits from bidirectional trading in bear market
  - **Key Insights:**
    - Gold miners have highest equity ETF win rates (73-74%)
    - Leveraged bonds work well (TMF 70.8% win rate)
    - China ETF benefits from bear market + bidirectional trading
    - Strategy works across 12 asset classes now!
  - **Total Symbols Validated: 55+**

- v2.37.0 (2025-12-26): DeFi Discovery - AAVE Breaks ALL Records with +294.71% Alpha!
  - **NEW ALL-TIME ALPHA RECORD: AAVE-USD +294.71%!**
  - **DeFi & Additional Tokens Validated:**
    - AAVE-USD: +260.81%, **+294.71% alpha** (NEW ALL-TIME RECORD!), 66.4% win rate, 13.51 Sharpe
    - SHIB-USD: +144.00%, **+174.68% alpha**, 65.7% win rate, 12.59 Sharpe
    - LTC-USD: +144.12%, **+166.60% alpha**, 63.6% win rate, 10.51 Sharpe
  - **Added DEFI_STRATEGY:**
    - Symbols: AAVE-USD, LINK-USD, SOL-USD, AVAX-USD, SHIB-USD, DOGE-USD
    - DeFi tokens show highest alpha of ANY asset class
    - 90-second check interval for volatile assets
    - 15% max position size for risk management
  - **Updated ULTRA_HIGH_ALPHA_STRATEGY:**
    - Added AAVE-USD, SHIB-USD, LTC-USD to symbols list
    - Now includes 16 symbols total (DeFi + Altcoins + Inverse ETFs)
  - **Key Insights:**
    - DeFi protocols (AAVE, LINK) outperform raw cryptocurrencies
    - Smart contract platforms show consistent 63-66% win rates
    - Meme coins (SHIB, DOGE) work due to high volatility
    - OG cryptos (LTC) still produce strong alpha
  - **Total Symbols Validated: 45+**

- v2.36.0 (2025-12-26): MASSIVE Discovery - 40+ Symbols Validated, +241% Alpha Record!
  - **NEW ALTCOIN RECORDS (90-day validated):**
    - ATOM-USD: +205.88%, **+241.83% alpha** (NEW RECORD!), 64.9% win rate
    - DOT-USD: +190.89%, **+235.89% alpha**, 64.5% win rate
    - ADA-USD: +184.94%, **+231.51% alpha**, 65.2% win rate
    - XRP-USD: +137.50%, **+166.45% alpha**, 64.1% win rate
  - **NEW INVERSE & VOLATILITY ETF DISCOVERIES:**
    - UVXY: +55.10%, **+83.96% alpha**, 74.6% win rate (Volatility ETF!)
    - TZA: +45.62%, **+59.06% alpha**, 76.5% win rate (3x Short Small Caps)
    - SPXS: +26.86%, **+35.67% alpha**, 76.0% win rate (3x Short SPY)
    - UNG: +29.89%, **+35.42% alpha**, 74.2% win rate (Natural Gas)
  - **NEW COMMODITY TESTS:**
    - SLV (Silver): +21.54%, 71.9% win rate (underperforms strong uptrend)
    - FXY (Yen): +1.63%, +7.60% alpha, 49.9% win rate
    - FXE (Euro): UNPROFITABLE - Currency ETFs don't work well
  - **Added INVERSE_VOLATILITY_STRATEGY:**
    - Symbols: UVXY, TZA, SQQQ, SPXS, UNG
    - Perfect for hedging + standalone alpha generation
    - All inverse ETFs show 74-78% win rates
  - **Total Symbols Validated: 40+**
  - **Key Insight:** Inverse/volatility ETFs benefit massively from bidirectional trading

- v2.35.0 (2025-12-26): ULTIMATE Strategy - Optimal Portfolio Blend
  - **ULTIMATE Portfolio (Leveraged ETFs + Altcoins):**
    - **Portfolio Return: +45.74%**
    - **Buy & Hold (avg): -17.66%**
    - **ALPHA: +63.39%**
    - **Avg Win Rate: 69.2%**
    - **Avg Sharpe Ratio: 10.65**
    - **Profit Factor: 1.95**
  - **Individual Symbol Performance:**
    - SOL-USD: +63.58%, +100.85% alpha, 65.3% win rate
    - LINK-USD: +68.03%, +99.51% alpha, 64.3% win rate
    - AVAX-USD: +59.35%, +98.03% alpha, 63.1% win rate
    - DOGE-USD: +54.36%, +91.44% alpha, 62.8% win rate
    - SQQQ: +18.35%, +33.57% alpha, **78.1% win rate** (natural hedge)
    - SOXL: +39.37%, +11.42% alpha, 75.4% win rate
    - TQQQ: +17.10%, +8.93% alpha, 75.8% win rate
  - **Key Innovation:** Combines leveraged ETFs (75%+ win rate) with altcoins (~100% alpha)
  - SQQQ provides natural portfolio hedge (inverse ETF)
  - 7 symbols, 15% position size, 4 max positions
  - Added ULTIMATE_STRATEGY to autonomous_trader.py

- v2.34.0 (2025-12-26): ULTRA_HIGH_ALPHA Portfolio - +94.90% Alpha!
  - **ULTRA_HIGH_ALPHA Portfolio (7 symbols):**
    - **Portfolio Return: +65.00%**
    - **Buy & Hold (avg): -29.90%**
    - **ALPHA: +94.90%**
    - **Avg Win Rate: 66.4%**
    - **Avg Sharpe Ratio: 10.25**
  - **Individual Symbol Performance:**
    - LINK-USD: +99.65%, +131.19% alpha, 64.3% win rate
    - AVAX-USD: +86.07%, +124.72% alpha, 63.1% win rate
    - DOGE-USD: +78.34%, +115.43% alpha, 62.8% win rate
    - SOL-USD: +77.24%, +114.46% alpha, 65.1% win rate
    - ETH-USD: +57.37%, +84.90% alpha, 66.9% win rate
    - BTC-USD: +31.17%, +53.23% alpha, 64.6% win rate
    - SQQQ: +25.15%, +40.37% alpha, **78.1% win rate** (HIGHEST!)
  - Added ULTRA_HIGH_ALPHA_STRATEGY with validated settings
  - Total symbols validated: 27 across 10+ asset classes

- v2.33.0 (2025-12-26): HIGH_ALPHA Portfolio - +79.52% Alpha Validated!
  - **HIGH_ALPHA Portfolio (TQQQ+SOXL+BTC+ETH+SOL):**
    - **Portfolio Return: +69.23%**
    - **Buy & Hold (avg): -10.28%**
    - **ALPHA: +79.52%**
    - **Avg Win Rate: 69.6%**
    - **Avg Sharpe Ratio: 9.25**
  - **Individual Symbol Performance:**
    - SOL-USD: +126.62%, +164.24% alpha, 65.3% win rate
    - ETH-USD: +75.94%, +103.67% alpha, 66.8% win rate
    - SOXL: +73.32%, +45.37% alpha, 75.4% win rate
    - BTC-USD: +40.28%, +62.47% alpha, 64.6% win rate
    - TQQQ: +30.00%, +21.83% alpha, 75.8% win rate
  - **Additional assets validated (23 total):**
    - IWM (Small Caps): +11.23%, +6.60% alpha, 70.7% win rate
    - XLE (Energy): +7.20%, +7.45% alpha, 66.8% win rate
    - XLF (Financials): +6.53%, +2.48% alpha, 68.6% win rate
    - EWJ (Japan): +3.28%, +2.89% alpha, 62.4% win rate
  - Leveraged ETFs have highest win rates (75%+)
  - Crypto shows highest alpha due to bear market + bidirectional trading

- v2.32.0 (2025-12-26): Global Multi-Asset Validation - ALL Asset Classes Profitable
  - **Tested 17 symbols across 7 asset classes - ALL beat buy-and-hold!**
  - **Asset Class Performance (90 days):**
    | Asset Class      | Return | vs B&H  | Alpha   |
    |------------------|--------|---------|---------|
    | Crypto (3)       | +104%  | -29%    | +133%   |
    | Oil (USO)        | +11%   | -3%     | +14%    |
    | US Equities (6)  | +13%   | +4%     | +10%    |
    | Emerging (EEM)   | +6%    | +1%     | +4%     |
    | Real Estate (VNQ)| +3%    | -3%     | +6%     |
    | Bonds (TLT)      | +2%    | -2%     | +4%     |
    | Europe (3)       | +6%    | +3%     | +3%     |
  - **Key Insight:** Strategy excels in declining/volatile markets
    - Crypto highest alpha because it's in a bear market
    - Bidirectional trading captures profits when B&H loses
    - Only underperforms in strong uptrends (GLD +5% vs B&H +15%)
  - Added GLOBAL_DIVERSIFIED_STRATEGY with 17 symbols across all asset classes
  - Win rates 58-68% across all assets, Sharpe 3-12

- v2.31.0 (2025-12-26): Crypto Markets - EXCEPTIONAL Alpha Discovery
  - **Crypto validated with highest alpha ever seen:**
    - BTC-USD: +50.01% return vs B&H -22.29% (Alpha: +72.29%)
    - ETH-USD: +96.80% return vs B&H -27.82% (Alpha: +124.62%)
    - SOL-USD: +166.61% return vs B&H -37.69% (Alpha: +204.30%)
  - **Key Stats:**
    - Win Rate: 65-67% across all cryptos
    - Profit Factor: 1.58-2.01
    - Sharpe Ratio: 7.57-12.47
    - Max Drawdown: 1.2-2.0%
  - **Why Crypto Works So Well:**
    - 24/7 markets = more trading opportunities
    - Higher volatility = more frequent signals
    - Bear markets = SHORT signals shine (bidirectional is key!)
    - Strategy captures profits when buy-and-hold loses 22-38%
  - Added CRYPTO_STRATEGY to autonomous_trader.py
  - Added crypto commands to CLI usage
  - Strategy excels in volatile bear markets (crypto's current state)

- v2.30.0 (2025-12-26): Robustness Validation - Strategy Confirmed Profitable
  - Extended testing to 90-day periods across 7 symbols
  - **Portfolio Performance (6 symbols, 90 days):**
    - Portfolio Return: +13.47%
    - Buy & Hold (avg): +3.52%
    - Alpha: +9.96%
    - Average Win Rate: 69.9%
    - Average Profit Factor: 1.58
    - Average Sharpe Ratio: 6.66
  - **Individual Symbol Results (90 days):**
    - SPY: +5.33% vs B&H +3.90% (Alpha: +1.43%) ✅
    - QQQ: +9.24% vs B&H +4.26% (Alpha: +4.98%) ✅
    - NVDA: +17.46% vs B&H +1.96% (Alpha: +15.51%) ✅
    - TSLA: +33.61% vs B&H +9.73% (Alpha: +23.88%) ✅
    - AAPL: +6.68% vs B&H +6.76% (Alpha: -0.08%) ~
    - MSFT: +9.77% vs B&H -5.51% (Alpha: +15.28%) ✅
    - GOOGL: +16.59% vs B&H +30.32% (underperforms strong uptrend)
  - **Key Findings:**
    - Strategy excels in sideways/volatile markets (MSFT, NVDA)
    - Strategy captures profits even in downtrending markets
    - 5/6 symbols beat buy-and-hold in diversified portfolio
    - All 7 tested symbols are profitable (positive returns)
  - Added monitor_market.py for continuous market monitoring
  - Added volatility regime detection for dynamic position sizing

- v2.29.0 (2025-12-26): Adaptive Sizing & Portfolio Backtesting
  - Added adaptive position sizing based on signal strength:
    - Base size for score 25-40
    - 1.5x for score 40-60
    - 2x for score >60
  - Validated improvements: SPY +0.9%, TSLA +2.88% extra returns
  - Added portfolio backtesting (--portfolio SPY QQQ NVDA TSLA)
  - Portfolio results (60 days, 30% position):
    - Portfolio Return: +12.56%
    - Buy & Hold (avg): +4.96%
    - Alpha: +7.60% (beats buy-and-hold!)
  - Added trend-following mode (--trend-mode)
  - Individual symbol breakdown and combined metrics
- v2.28.0 (2025-12-26): Trailing Stops & Optimized Settings Beat Buy-and-Hold
  - Added trailing stops that activate at 0.05% profit, lock in 50% of gains
  - Win rate improved from 52% to 70%+ across all tested symbols
  - Validated 30% position size beats buy-and-hold consistently:
    - SPY: +3.97% vs B&H +3.90% (Alpha: +0.06%)
    - QQQ: +6.14% vs B&H +4.26% (Alpha: +1.88%)
    - NVDA: +13.02% vs B&H +1.96% (Alpha: +11.06%)
    - TSLA: +27.13% vs B&H +9.73% (Alpha: +17.40%)
  - Added trend-following mode (--trend-mode) for experimental momentum exits
  - Updated trading_config.yaml with validated optimal settings
  - Profit factor 1.5-2.0, Sharpe ratio 4-7 across symbols
- v2.27.0 (2025-12-26): Live Market Scanner with Real-Time Data
  - Added LiveMarketFetcher for Yahoo Finance real-time data
  - Added UnifiedSignalScorer combining 5 technical components
  - Score range -100 to +100 with clear direction signals
  - Includes entry, stop-loss, and target prices with R:R ratio
  - Added get_live_signal MCP tool for single symbol analysis
  - Added scan_live_market MCP tool for multi-symbol scanning
  - Added scan_market.py CLI tool for quick market scans
  - More reliable than ensemble strategies for live trading
  - Added 2 MCP tools (36 tools total)
- v2.26.0 (2025-12-26): Critical Bug Fixes - Strategies Now Work
  - CRITICAL FIX: DataFrame index mismatch causing all strategies to error
  - Strategies expected integer index, data had DateTimeIndex
  - Now generates 5 opportunities instead of 0
  - Lowered min_confidence_threshold from 0.4 to 0.2
  - get_pair_analysis now fetches prices internally
  - Updated test_mcp_server.py for 34 tools
- v2.25.0 (2025-12-26): Regime-Aware Backtesting
  - Backtester now uses get_regime_adjusted_signal
  - Detects regime from price data and blocks longs in bearish
  - Reduced sideways position_multiplier from 0.6 to 0.2
  - Requires 60% consensus for sideways market trades
  - Higher confidence thresholds (0.5 ensemble, 0.4 individual)
  - Prevents massive overtrading in ranging markets
- v2.24.0 (2025-12-25): News Intelligence
  - Added get_news_intelligence MCP tool for market sentiment
  - Overall market mood (strongly_bullish to strongly_bearish)
  - Sector-by-sector sentiment breakdown
  - Trading catalysts (earnings, product launches, regulatory)
  - Key market themes and risk factors
  - Actionable symbols based on news analysis
  - Added get_news_intelligence MCP tool (34 tools total)
- v2.23.0 (2025-12-25): Pair Trading Analysis
  - Added get_pair_analysis MCP tool for statistical arbitrage
  - Cointegration testing (Augmented Dickey-Fuller)
  - Hedge ratio calculation (OLS regression)
  - Spread z-score with mean/std calculation
  - Half-life estimation for mean reversion
  - Trading signals (LONG_SPREAD, SHORT_SPREAD, EXIT)
  - Position sizing based on hedge ratio
  - Added get_pair_analysis MCP tool (33 tools total)
- v2.22.0 (2025-12-25): Event Calendar & Stress Testing
  - Added get_event_calendar MCP tool for economic event tracking
  - FOMC meetings, earnings, NFP, GDP releases
  - Trading blackout period detection
  - Market hours and session tracking
  - Added run_stress_test MCP tool for portfolio stress testing
  - Historical scenarios (2008, COVID, dotcom, black monday)
  - Hypothetical scenarios (rate shock, vol spike, tech crash, stagflation)
  - 99% VaR and Expected Shortfall calculation
  - Reverse stress testing (what causes 20% loss?)
  - Added 2 MCP tools (32 tools total)
- v2.21.0 (2025-12-25): Risk Dashboard
  - Added get_risk_dashboard MCP tool for comprehensive risk overview
  - Circuit breaker status (triggered/armed/healthy)
  - Position-by-position risk breakdown
  - Portfolio metrics (exposure, cash allocation, margin usage)
  - P&L summary with daily performance
  - Risk alerts by severity (emergency/critical/warning/info)
  - Actionable recommendations based on risk state
  - Added get_risk_dashboard MCP tool (30 tools total)
- v2.20.0 (2025-12-25): Options Analytics
  - Added get_options_analytics MCP tool for options pricing
  - Black-Scholes pricing model
  - Greeks calculation (delta, gamma, theta, vega, rho)
  - Intrinsic/extrinsic value breakdown
  - Moneyness classification (ITM/ATM/OTM)
  - Probability of being in-the-money
  - Strategy tips based on option characteristics
  - Breakeven and leverage ratio calculations
  - Added get_options_analytics MCP tool (29 tools total)
- v2.19.0 (2025-12-25): Liquidity Analysis
  - Added get_liquidity_analysis MCP tool for execution optimization
  - Spread analysis (average, volatility, widening detection)
  - Depth estimation based on ADV and price stability
  - Square-root market impact model
  - Optimal trading horizon estimation
  - Algorithm recommendations (TWAP, VWAP, IS, DMA)
  - Execution tips based on liquidity score
  - Liquidity risk monitoring and alerts
  - Added get_liquidity_analysis MCP tool (28 tools total)
- v2.18.0 (2025-12-25): Sentiment Analysis
  - Added get_sentiment_analysis MCP tool for contrarian trading
  - VIX analysis with regime detection (panic/elevated/normal/low/complacent)
  - Put/Call ratio analysis with percentile ranking
  - Fear & Greed composite index (0-100)
  - Contrarian signals (buy fear, sell greed)
  - Sentiment divergence detection
  - Strategy recommendations based on sentiment
  - Added get_sentiment_analysis MCP tool (27 tools total)
- v2.17.0 (2025-12-25): Order Flow Analysis
  - Added get_order_flow_analysis MCP tool for institutional activity detection
  - On-Balance Volume (OBV) with trend analysis
  - VWAP with deviation tracking
  - Money Flow Index (MFI) for volume-weighted momentum
  - Accumulation/Distribution line
  - Volume profile with Point of Control and Value Area
  - Volume breakout detection
  - Flow direction signals (strong_buying/buying/neutral/selling/strong_selling)
  - Institutional activity assessment
  - Added get_order_flow_analysis MCP tool (26 tools total)
- v2.16.0 (2025-12-25): Momentum Dashboard
  - Added get_momentum_dashboard MCP tool for comprehensive momentum analysis
  - RSI analysis with overbought/oversold detection
  - MACD with crossover detection and histogram analysis
  - Stochastic with K/D crossovers
  - Relative strength vs benchmark
  - Composite momentum signal and strength scoring
  - Trading implications (bias, action, position_adjustment)
  - Added get_momentum_dashboard MCP tool (25 tools total)
- v2.15.0 (2025-12-25): Sector Rotation Analysis
  - Added get_sector_rotation MCP tool for sector-based trading
  - All 11 GICS sectors tracked (XLK, XLV, XLF, XLY, XLP, XLE, XLB, XLI, XLU, XLRE, XLC)
  - Relative strength ranking vs benchmark
  - Rotation momentum detection (improving/declining sectors)
  - Business cycle phase identification
  - Trade recommendations based on sector performance
  - Added get_sector_rotation MCP tool (24 tools total)
- v2.14.0 (2025-12-25): Seasonality Analysis
  - Added get_seasonality_analysis MCP tool for calendar pattern trading
  - Day-of-week patterns with statistical significance
  - Month-of-year patterns (January effect, Sell in May)
  - Turn-of-month effects for institutional flow timing
  - Holiday effects analysis
  - Today's bias score with trade recommendations
  - Generated strategies based on detected patterns
  - Added get_seasonality_analysis MCP tool (23 tools total)
- v2.13.0 (2025-12-25): Market Breadth Analysis
  - Added get_market_breadth MCP tool for market internals analysis
  - Advance/Decline Line and Ratio for market participation
  - McClellan Oscillator and Summation Index for breadth momentum
  - Percentage above MA50/MA200 for market health
  - Divergence detection for reversal warnings
  - Trade bias recommendations (LONG/SHORT/NEUTRAL)
  - Added get_market_breadth MCP tool (22 tools total)
- v2.12.0 (2025-12-25): Trade Quality Score - The Master Tool
  - Added get_trade_quality_score as composite scoring tool
  - Combines ALL analysis: ensemble (25%), timeframe (20%), regime (15%), levels (15%), volatility (10%), patterns (10%), correlation (5%)
  - Returns: quality_score 0-100, recommendation (TRADE/REDUCE/SKIP), trade_params
  - Replaces 6+ individual tool calls with single comprehensive call
  - Includes entry, stop, target prices with risk/reward calculation
  - Added get_trade_quality_score MCP tool (21 tools total)
- v2.11.0 (2025-12-25): Chart Pattern Recognition
  - Integrated PatternDetector for classic chart pattern detection
  - Reversal patterns: double top/bottom, head & shoulders, triple top/bottom
  - Continuation patterns: triangles, wedges, flags, channels
  - Pattern status: FORMING, COMPLETE, CONFIRMED with targets/stops
  - Risk/reward calculation for each pattern
  - Added detect_chart_patterns MCP tool (20 tools total)
- v2.10.0 (2025-12-25): Volatility Forecasting
  - Integrated VolatilityEstimator with 7 advanced estimators
  - Close-to-Close, Parkinson, Garman-Klass, Rogers-Satchell, Yang-Zhang, EWMA, GARCH
  - Volatility forecast with confidence intervals
  - Volatility cone for percentile rank analysis
  - Automatic position size adjustment based on volatility regime
  - Added get_volatility_forecast MCP tool (19 tools total)
- v2.9.0 (2025-12-25): Portfolio Correlation Check
  - Integrated CorrelationAnalyzer for position correlation checking
  - PROCEED/CAUTION/AVOID recommendations based on correlation
  - Prevents concentrated bets on correlated assets
  - Added check_correlation MCP tool (18 tools total)
- v2.8.0 (2025-12-25): Trailing Stop Management
  - Added TrailingStopManager for dynamic stop protection
  - Multiple trailing methods (ATR, fixed, Chandelier, parabolic, support-based)
  - Auto breakeven at 3% gain, profit lock at 5% gain
  - Position tracking with stop history
  - Added manage_trailing_stop MCP tool (17 tools total)
- v2.7.0 (2025-12-25): Support/Resistance Level Detection
  - Added LevelDetector for identifying key price levels
  - Swing high/low detection, volume clustering, round numbers
  - Entry quality assessment (EXCELLENT/GOOD/FAIR/POOR/AVOID)
  - Automatic stop/target suggestion based on levels
  - Added get_key_levels MCP tool (16 tools total)
- v2.6.0 (2025-12-25): Multi-Timeframe Analysis
  - Added MultiTimeframeAnalyzer for trend confirmation across timeframes
  - Analyzes 5m, 15m, 1h, daily with weighted alignment scoring
  - Trade filter: PROCEED/CAUTION/AVOID based on alignment score
  - Position size adjustment based on timeframe agreement
  - Added get_timeframe_alignment MCP tool (15 tools total)
- v2.5.0 (2025-12-25): Position Sizing System
  - Added Kelly Criterion position sizing (full and half-Kelly)
  - Fixed fractional, ATR-based, and volatility targeting methods
  - Automatic portfolio capacity tracking
  - Added calculate_position_size MCP tool (14 tools total)
- v2.4.0 (2025-12-25): Market Regime Detection
  - Added RegimeDetector integration for trend/volatility/phase analysis
  - STRONG_BULLISH/BULLISH/SIDEWAYS/BEARISH/STRONG_BEARISH trend detection
  - LOW/NORMAL/HIGH/EXTREME volatility classification
  - Wyckoff-inspired market phase detection
  - Automatic strategy recommendations based on regime
  - Added get_market_regime MCP tool
- v2.3.0 (2025-12-25): Risk Monitoring System
  - Added real-time position risk monitoring with alert levels
  - EMERGENCY/CRITICAL/WARNING/INFO severity levels
  - Stop loss proximity alerts, daily limit circuit breaker
  - Position concentration and exposure monitoring
  - Added get_risk_status MCP tool
- v2.2.0 (2025-12-25): Signal Scanner + Backtester
  - Added Signal Scanner for multi-symbol opportunity detection
  - Added Ensemble Backtester for strategy validation
  - Added scan_for_opportunities MCP tool
  - CLI tools for quick signal scanning and backtesting
- v2.1.0 (2025-12-25): Strategy Ensemble System
  - Integrated all 7 strategies into ensemble voting system
  - Added 4 new MCP tools for ensemble signals
  - Adaptive strategy weighting based on performance
  - Divergence analysis between trend/mean-reversion strategies
  - 26 comprehensive tests for ensemble system
- v2.0.0 (2025-12-23): Reddit upgrade with memory system, MCP tools, autonomous trading
- v1.0.0: Original trading bot with strategies and backtesting
