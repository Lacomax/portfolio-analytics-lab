# Trading Bot Upgrade Plan - Claude_Prophet Integration

## Overview

This document outlines the comprehensive upgrade plan to incorporate proven strategies from the successful Reddit experiment "Claude_Prophet" which achieved **7.6% returns vs market's 4.52%** in one month with $100k paper trading.

---

## Current Architecture Analysis

### Existing Components (Working)
1. **Trading Engine** (`engine/trading_engine.py`)
   - TradingMode: BACKTEST, PAPER, LIVE, NOTIFY_ONLY
   - ExecutionMode: AUTOMATIC, MANUAL_APPROVAL, NOTIFY_ONLY
   - Integration with IBKR connector and Telegram

2. **Consolidated Bot** (`tradebot_consolidated.py`)
   - Complete backtesting system
   - 6 strategies: Bollinger Bands, Mean Reversion, Momentum, Gap Trading, VWAP, SMA Crossover
   - Ensemble signal generation
   - Real-time predictor

3. **Advanced Strategies** (`strategies/`)
   - MACD Triple, Ichimoku, ADX Trend, SuperTrend
   - RSI Bollinger, Linda Raschke MACD, Gap Trading

4. **IBKR Integration** (`ibkr/`)
   - IBKRConnector: Connection management with auto-reconnect
   - OrderManager, PositionManager, DataFeed

5. **Notifications** (`notifications/telegram_bot.py`)
   - Full Telegram bot with interactive commands
   - NotificationManager sync wrapper

6. **Utilities**
   - TradingLogger with loguru (multi-file logging)
   - Config loader from YAML

### Gap Analysis - What Claude_Prophet Has That We Don't

| Feature | Current Status | Priority |
|---------|----------------|----------|
| Vector Database for Trade Memory | **MISSING** | HIGH |
| MCP Server with 6 Tools | **MISSING** | HIGH |
| Autonomous Trading with Claude | **MISSING** | HIGH |
| Similarity Search for Setups | **MISSING** | HIGH |
| wait() Tool for Token Efficiency | **MISSING** | HIGH |
| Trade Decision Embeddings | **MISSING** | MEDIUM |
| Memory Feedback Loop | **MISSING** | HIGH |

---

## Implementation Plan

### Phase 1: Vector Database System (Priority 1)

**Files to Create:**
- `src/memory/__init__.py`
- `src/memory/schema.sql`
- `src/memory/memory_manager.py`
- `tests/test_memory_manager.py`

**Key Features:**
- SQLite database with trade decision storage
- Vector embeddings for market conditions + reasoning
- Cosine similarity search for similar historical setups
- Success rate tracking by symbol/strategy
- Outcome tracking (actual P&L vs expected)

**Database Schema:**
```sql
-- trade_memory: Core decision storage
CREATE TABLE trade_memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    symbol VARCHAR(20) NOT NULL,
    action VARCHAR(10) NOT NULL,  -- BUY, SELL, SKIP
    quantity INTEGER,
    price FLOAT,
    -- Market conditions at decision time
    rsi FLOAT,
    volume_ratio FLOAT,
    price_vs_vwap FLOAT,
    macd FLOAT,
    bollinger_position FLOAT,
    market_sentiment VARCHAR(20),
    -- Decision context
    reasoning TEXT NOT NULL,
    expected_outcome TEXT,
    confidence_score FLOAT,
    -- Results (updated after exit)
    actual_pnl FLOAT,
    actual_return_pct FLOAT,
    exit_timestamp DATETIME,
    success BOOLEAN,
    -- Vector embedding for similarity search
    embedding_vector BLOB,
    -- Metadata
    strategy_used VARCHAR(50),
    model_version VARCHAR(20) DEFAULT 'opus-4.5'
);

-- market_conditions_log: Historical snapshots
CREATE TABLE market_conditions_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    symbol VARCHAR(20),
    data_json TEXT
);

-- Indexes for fast lookups
CREATE INDEX idx_symbol ON trade_memory(symbol);
CREATE INDEX idx_success ON trade_memory(success);
CREATE INDEX idx_timestamp ON trade_memory(timestamp);
CREATE INDEX idx_strategy ON trade_memory(strategy_used);
```

**TradeMemoryManager Class:**
```python
class TradeMemoryManager:
    def __init__(self, db_path: str)
    def store_trade_decision(self, decision: TradeDecision) -> int
    def update_trade_outcome(self, trade_id: int, pnl: float, exit_price: float)
    def find_similar_setups(self, conditions: MarketConditions, reasoning: str, limit: int = 10) -> List[SimilarSetup]
    def get_success_rate(self, symbol: str = None, strategy: str = None) -> SuccessStats
    def _create_embedding(self, conditions: MarketConditions, reasoning: str) -> np.ndarray
    def _cosine_similarity(self, vec1: np.ndarray, vec2: np.ndarray) -> float
```

---

### Phase 2: MCP Server (Priority 1)

**Files to Create:**
- `src/mcp_server/__init__.py`
- `src/mcp_server/server.py`
- `tests/test_mcp_server.py`

**6 Required MCP Tools:**

1. **wait_and_check_time(seconds: int)**
   - Purpose: Token efficiency - Claude can pause without burning context
   - Returns: current_time, market_status, minutes_until_close
   - Implementation: asyncio.sleep() + market hours check

2. **get_market_snapshot(symbols: List[str])**
   - Purpose: Compact market data (not full historical)
   - Returns: For each symbol: price, change_pct, volume_ratio, rsi, signal
   - Calculates: RSI (14), VWAP, volume vs 60min avg
   - Generates: STRONG_BUY/BUY/HOLD/SELL/STRONG_SELL signal

3. **find_similar_historical_setups(conditions: dict, reasoning: str)**
   - Purpose: Query TradeMemoryManager for similar trades
   - Returns: count, success_rate, avg_return, most_similar trade
   - Recommendation: PROCEED if >60% success, else CAUTION

4. **execute_trade(symbol: str, action: str, quantity: int, reasoning: str)**
   - Purpose: Execute with pre-flight risk checks
   - Risk checks:
     - Max 20% portfolio per position
     - Max 3 concurrent positions
     - Check daily loss limit
   - Returns: execution_status, trade_id, fill_price

5. **get_portfolio_status()**
   - Purpose: Compact portfolio summary
   - Returns: total_value, cash, day_pnl, positions list
   - Each position: symbol, side, quantity, avg_cost, unrealized_pnl

6. **save_decision_to_memory(trade_data: dict)**
   - Purpose: Store decision in vector database
   - Called automatically by execute_trade
   - Also call manually for SKIPPED setups (document reasoning)

**Integration with Anthropic API:**
```python
def _convert_mcp_tools_to_anthropic_format() -> List[Dict]:
    """Convert MCP tools to Anthropic tool format for Claude API"""
```

---

### Phase 3: Autonomous Trading System (Priority 1)

**Files to Create:**
- `src/autonomous_trader.py`
- `prompts/autonomous_trading.md`
- `config/trading_config.yaml`
- `tests/test_autonomous_trader.py`

**AutonomousTrader Class:**
```python
class AutonomousTrader:
    def __init__(self, broker_api_key: str, anthropic_api_key: str, use_opus: bool = True)

    async def run_trading_session(
        self,
        strategy: str,
        symbols: List[str],
        end_time: str = "16:01",
        max_daily_loss_pct: float = 0.05
    ) -> SessionSummary

    def _convert_mcp_tools_to_anthropic_format(self) -> List[Dict]
    def _check_should_stop(self) -> Tuple[bool, str]
    def _generate_session_summary(self) -> Dict
```

**Autonomous Trading Flow:**
1. Load prompt template with variables
2. Initialize Anthropic client with MCP tools
3. Enter conversation loop:
   - Send message to Claude
   - Process tool calls
   - Check stop conditions (time, loss limit, circuit breaker)
   - Continue until end_time or circuit breaker
4. Generate session summary
5. Log all decisions

**Prompt Template Variables:**
- {{DATE}}, {{START_TIME}}, {{END_TIME}}
- {{STRATEGY_NAME}}, {{SYMBOLS}}
- {{PORTFOLIO_VALUE}}, {{MAX_LOSS}}
- {{MODEL}} (Claude Opus 4.5)

---

### Phase 4: Configuration & Integration

**Files to Create/Modify:**
- `config/trading_config.yaml` (new autonomous config)
- Modify `config.yaml` to include memory settings
- Modify main entry points for integration

**New trading_config.yaml:**
```yaml
trading:
  strategy: mean_reversion
  symbols: [SPY, QQQ, IWM]

  risk_management:
    max_position_pct: 0.20
    max_positions: 3
    target_gain_pct: 0.12
    stop_loss_pct: 0.08
    max_daily_loss_pct: 0.05

  timing:
    check_interval_seconds: 300
    position_review_interval_seconds: 1800
    market_start_buffer_minutes: 15
    market_end_buffer_minutes: 15

  memory:
    similarity_threshold: 0.7
    lookback_trades: 1000
    min_similar_trades: 3

models:
  primary: claude-opus-4-5-20251101
  fallback: claude-sonnet-4-5-20251120
```

---

### Phase 5: Testing & Validation

**Test Files:**
- `tests/test_memory_manager.py` (10+ tests)
- `tests/test_mcp_server.py` (6+ tests per tool)
- `tests/test_autonomous_trader.py` (integration tests)

**Test Scenarios:**
1. Database initialization and CRUD operations
2. Vector embedding creation and storage
3. Similarity search accuracy
4. MCP tool responses (format, error handling)
5. Risk limit enforcement
6. Circuit breaker triggers
7. Full autonomous session with mock broker

**Commands:**
```bash
pytest tests/ -v --cov=src --cov-report=html
```

---

### Phase 6: Documentation

**Files to Create/Update:**
- `README.md` - Add Reddit upgrade section
- `CLAUDE.md` - Claude Code guidelines for this project
- `CHANGELOG.md` - Document v2.0.0 changes

---

## File Structure After Upgrade

```
tradebot/
├── src/
│   ├── memory/
│   │   ├── __init__.py
│   │   ├── schema.sql
│   │   └── memory_manager.py
│   ├── mcp_server/
│   │   ├── __init__.py
│   │   └── server.py
│   └── autonomous_trader.py
├── prompts/
│   └── autonomous_trading.md
├── config/
│   └── trading_config.yaml
├── tests/
│   ├── test_memory_manager.py
│   ├── test_mcp_server.py
│   └── test_autonomous_trader.py
├── PLAN.md (this file)
├── CLAUDE.md (new)
├── CHANGELOG.md (new)
└── README.md (updated)
```

---

## Key Insights from Claude_Prophet

1. **Token Efficiency**: Use wait() tool to pause between checks
2. **Memory Matters**: Vector DB helps find similar setups for better decisions
3. **Both Sides**: Play bullish AND bearish setups
4. **Avoid Conservatism**: Claude tends to be conservative - prompt for aggression
5. **Emotional Discipline**: "My biggest downfall was emotions" → Claude eliminates this
6. **Paper Trading Caveat**: Real slippage will be worse than paper fills
7. **Opus 4.5 Boost**: Performance improved when Opus 4.5 released

---

## Risk Management (NEVER VIOLATE)

1. **Hard Limits:**
   - No trades in first/last 15 minutes of market day
   - Max daily loss: -5% of portfolio → STOP all trading
   - After 3 consecutive losses → PAUSE, analyze pattern
   - Position sizing: Never exceed 20% per trade
   - Max 3 concurrent positions

2. **Circuit Breakers:**
   - Daily loss > -5%: STOP TRADING
   - 3 consecutive losses: PAUSE
   - Position loss > -8%: IMMEDIATE EXIT

---

## Success Metrics

Target based on Claude_Prophet results:
- **Monthly Return**: >5% (vs market benchmark)
- **Max Drawdown**: <15%
- **Win Rate**: >55%
- **Profit Factor**: >1.5
- **Sharpe Ratio**: >1.5

---

## Implementation Order

1. **Day 1**: Memory System (Phase 1)
2. **Day 1**: MCP Server (Phase 2)
3. **Day 1**: Autonomous Trader (Phase 3)
4. **Day 1**: Configuration & Integration (Phase 4)
5. **Day 1**: Testing (Phase 5)
6. **Day 1**: Documentation (Phase 6)

All phases will be completed in a single autonomous session.

---

*Plan created: 2025-12-23*
*Based on: Claude_Prophet Reddit experiment*
*Reference: https://github.com/JakeNesler/Claude_Prophet*
