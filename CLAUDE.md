# Trading Bot - Claude Code Guidelines

## Project Overview

Python trading bot with autonomous capabilities via Claude Code + MCP servers.
Upgraded with vector memory system inspired by successful Reddit experiment "Claude_Prophet" ($100k paper trading → 7.6% return vs market 4.52% in 1 month).

## Architecture

```
tradebot/
├── src/
│   ├── memory/           # Vector-based trade memory system
│   │   ├── schema.sql    # Database schema
│   │   └── memory_manager.py  # TradeMemoryManager
│   ├── mcp_server/       # MCP server with 6 tools
│   │   └── server.py     # TradingMCPServer
│   └── autonomous_trader.py   # Autonomous trading engine
├── prompts/
│   └── autonomous_trading.md  # Agent prompt template
├── config/
│   └── trading_config.yaml    # Trading parameters
├── strategies/           # Trading strategies
├── ibkr/                 # Interactive Brokers integration
├── notifications/        # Telegram notifications
├── tests/                # Test suite
└── engine/               # Trading engine core
```

## Key Commands

```bash
# Run all tests
python -m pytest tests/ -v

# Run tests with coverage
python -m pytest tests/ -v --cov=src --cov-report=html

# Run memory manager tests only
python -m pytest tests/test_memory_manager.py -v

# Run MCP server tests only
python -m pytest tests/test_mcp_server.py -v

# Start autonomous trading (requires API key)
export ANTHROPIC_API_KEY=your-key
python -m src.autonomous_trader

# Run backtest
python tradebot_consolidated.py --mode backtest

# Run prediction mode
python tradebot_consolidated.py --mode predict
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

## MCP Tools (6 Tools)

| Tool | Purpose | Token Efficiency |
|------|---------|------------------|
| `wait_and_check_time(seconds)` | Pause between checks | HIGH - conserves context |
| `get_market_snapshot(symbols)` | Compact market data | HIGH - minimal data |
| `find_similar_historical_setups(...)` | Memory queries | MEDIUM |
| `execute_trade(...)` | Trading with risk checks | MEDIUM |
| `get_portfolio_status()` | Portfolio summary | HIGH - compact response |
| `save_decision_to_memory(...)` | Decision logging | MEDIUM |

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

| File | Description |
|------|-------------|
| `src/memory/memory_manager.py` | Trade memory with vector search |
| `src/mcp_server/server.py` | 6 MCP tools for Claude |
| `src/autonomous_trader.py` | Autonomous trading engine |
| `prompts/autonomous_trading.md` | Agent prompt template |
| `config/trading_config.yaml` | Trading parameters |
| `config.yaml` | Main bot configuration |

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

## Critical Notes

1. **Paper trading fills are unrealistic** - expect worse slippage in production
2. **Opus 4.5 provides best decision quality** - use claude-opus-4-5-20251101
3. **Use wait() tool** to conserve tokens between market checks
4. **Always play both sides** - look for bullish AND bearish setups
5. **Don't be overly conservative** - Claude tends to be cautious, prompt for action
6. **Emotions = 0** - Claude has no emotions, pure strategy execution

## Reference

- GitHub: https://github.com/JakeNesler/Claude_Prophet
- Reddit: r/ClaudeCode - "Claude code 100k options trading"
- User: Quiet_Pudding8805

## Version History

- v2.0.0 (2025-12-23): Reddit upgrade with memory system, MCP tools, autonomous trading
- v1.0.0: Original trading bot with strategies and backtesting
