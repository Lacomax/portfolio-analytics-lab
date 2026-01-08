# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.59.0] - 2026-01-08 - V2 FASE 1-6 & Documentation Consolidation

### Added (V2 Paper Trader)
- **FASE 1 - Realistic Costs**: Breakeven 1.85%, dynamic spread (0.02-0.20%), dynamic slippage (0.02-0.15%)
- **FASE 2 - Sector Limits**: MAX_QUANTUM_STOCKS=2, MAX_PER_SECTOR=2, SECTOR_MAP
- **FASE 3 - Walk-Forward Validation**: validation/walk_forward_validate.py, WalkForwardValidator class
- **FASE 4 - Operational Robustness**: Kill switch (STOP_TRADING file), heartbeat, file logging
- **FASE 5 - ATR Trailing Stops**: 1.5x stocks, 2.0x crypto, 2.5x leveraged ETFs
- **FASE 6 - Metrics Tracking**: MetricsTracker class, win rate by quality/asset/sector, MFE/MAE

### Changed
- **Documentation Consolidation**: Reduced from 22 .md files to 7
  - Kept: CLAUDE.md, README.md, ARCHITECTURE.md, CHANGELOG.md, IB_GATEWAY_SETUP.md, QUICK_START_IB.md, HISTORICAL_2024.md
  - Deleted: 16 obsolete/duplicate documentation files
- **ARCHITECTURE.md**: Added V1 vs V2 comparison table, version history
- **CLAUDE.md**: Simplified, now references ARCHITECTURE.md for system details

### Fixed
- **FutureWarning**: pandas Series handling in get_batch_prices()

## [2.58.0] - 2026-01-07 - V1 vs V2 Comparison & Bug Fixes

### Added
- **show_status.py**: Side-by-side comparison of V1 and V2 with live prices
- **V2 Telegram commands**: `/statusv2`, `/positionsv2`, `/pnlv2`, `/tradesv2`, `/regime`
- **V2 position_details**: Full position info in paper_trading_v2.json
- **IBKR commissions in V2**: $0.005/share, min $1, max 0.5%

### Fixed
- **Timezone bug**: trading_calendar.py now uses US/Eastern (pytz)
- **V2 current_positions bug**: Changed dict to list format for portfolio check
- **Bare except statements**: Fixed in 3 files for Python guideline compliance

### Changed
- **CLAUDE.md**: Comprehensive documentation update
  - V1 vs V2 comparison table
  - Trading rules with full details
  - All Telegram commands
  - V2 filters explained
  - Updated file descriptions

## [2.57.0] - 2026-01-07 - Major Cleanup

### Removed
- 104 deprecated files removed from codebase
- Consolidated CLI tools

### Added
- ARCHITECTURE.md documentation

## [2.0.0] - 2025-12-23 - Reddit Upgrade (Claude_Prophet)

### Added - Inspired by Claude_Prophet Experiment

This major release adds autonomous trading capabilities inspired by the successful Reddit experiment "Claude_Prophet" which achieved 7.6% returns vs market's 4.52% in one month with $100k paper trading.

#### Vector Database Trade Memory System
- **New**: `src/memory/memory_manager.py` - TradeMemoryManager class
- **New**: `src/memory/schema.sql` - SQLite database schema
- Trade decision storage with full market context
- Vector embeddings for similarity search
- Cosine similarity for finding similar historical setups
- Success rate tracking by symbol and strategy
- Session management and outcome tracking

#### MCP Server with 6 Trading Tools
- **New**: `src/mcp_server/server.py` - TradingMCPServer class
- `wait_and_check_time(seconds)` - Token efficiency between checks
- `get_market_snapshot(symbols)` - Compact market data with signals
- `find_similar_historical_setups(conditions, reasoning)` - Memory queries
- `execute_trade(symbol, action, quantity, reasoning)` - Trading with risk checks
- `get_portfolio_status()` - Portfolio summary
- `save_decision_to_memory(trade_data)` - Decision logging

#### Autonomous Trading Engine
- **New**: `src/autonomous_trader.py` - AutonomousTrader class
- Integration with Anthropic Claude API (Opus 4.5)
- Conversation loop with tool execution
- Circuit breakers and risk management
- Session summary generation
- Predefined strategies: Mean Reversion, Momentum, Scalping

#### Configuration & Templates
- **New**: `config/trading_config.yaml` - Autonomous trading parameters
- **New**: `prompts/autonomous_trading.md` - Agent prompt template
- Risk management configuration
- Memory system settings
- Model selection (Opus 4.5 primary)

#### Documentation
- **New**: `CLAUDE.md` - Claude Code guidelines for this project
- **New**: `CHANGELOG.md` - This changelog
- **New**: `PLAN.md` - Implementation plan
- Updated README with new features

#### Testing
- **New**: `tests/test_memory_manager.py` - 15+ tests for memory system
- **New**: `tests/test_mcp_server.py` - Tests for all 6 MCP tools
- **New**: `tests/test_autonomous_trader.py` - Integration tests

### Technical Details

#### Memory System Architecture
- SQLite database with 3 main tables:
  - `trade_memory` - Trade decisions with embeddings
  - `market_conditions_log` - Historical snapshots
  - `trading_sessions` - Session tracking
- 16-dimensional embedding vectors (8 market + 8 text features)
- Cosine similarity for setup matching
- Configurable similarity threshold (default 0.7)

#### MCP Tools Design
- All tools return compact JSON for token efficiency
- Pre-flight risk checks on every trade
- Automatic memory logging
- Market status detection (OPEN, PRE_MARKET, POST_MARKET, etc.)

#### Risk Management
- Max 20% portfolio per position
- Max 3 concurrent positions
- -8% stop loss
- +12% target gain
- -5% daily loss circuit breaker
- 3 consecutive losses pause

### Performance Targets (Based on Claude_Prophet)

| Metric | Target | Claude_Prophet Result |
|--------|--------|----------------------|
| Monthly Return | >5% | 7.6% |
| vs Market | Beat by >2% | +3.08% |
| Max Drawdown | <15% | ~11% |
| Win Rate | >55% | - |

### References

- GitHub: https://github.com/JakeNesler/Claude_Prophet
- Reddit: r/ClaudeCode - "Claude code 100k options trading"
- User: Quiet_Pudding8805
- Model: Claude Opus 4.5 (claude-opus-4-5-20251101)

---

## [1.0.0] - Previous Release

### Features
- Multiple trading strategies (Bollinger Bands, Mean Reversion, Momentum, VWAP, SMA Crossover)
- Advanced strategies (MACD Triple, Ichimoku, ADX Trend, SuperTrend)
- Comprehensive backtesting engine
- Walk-forward analysis
- Parameter optimization (Grid, Random, Genetic, Bayesian)
- Interactive Brokers integration
- Telegram notifications
- Professional logging with loguru

### Strategies
- Bollinger Bands - Mean reversion at bands
- Mean Reversion - RSI + SMA deviation
- Momentum Breakout - Trend following
- Gap Trading - Opening gap strategies
- VWAP Reversion - Price vs VWAP
- SMA Crossover - Moving average crosses
- MACD Triple - MACD + RSI + Stochastic
- Linda Raschke MACD - 3-10-16 configuration
- RSI Bollinger - Combined indicator strategy
- SuperTrend - ATR-based trend following

### Risk Management
- ATR-based position sizing
- Stop loss and take profit levels
- Maximum drawdown monitoring
- Daily loss limits
