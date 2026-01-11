-- Trade Memory Database Schema
-- Inspired by Claude_Prophet's vector database for trade decision memory

-- Core trade memory table
CREATE TABLE IF NOT EXISTS trade_memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,

    -- Trade details
    symbol VARCHAR(20) NOT NULL,
    action VARCHAR(10) NOT NULL,  -- BUY, SELL, SHORT, COVER, SKIP
    quantity INTEGER,
    price FLOAT,

    -- Market conditions at decision time
    rsi FLOAT,
    volume_ratio FLOAT,
    price_vs_vwap FLOAT,
    macd FLOAT,
    macd_signal FLOAT,
    macd_histogram FLOAT,
    bollinger_position FLOAT,
    sma_20 FLOAT,
    sma_50 FLOAT,
    atr FLOAT,
    market_sentiment VARCHAR(20),  -- BULLISH, BEARISH, NEUTRAL

    -- Decision context
    reasoning TEXT NOT NULL,
    expected_outcome TEXT,
    confidence_score FLOAT,

    -- Results (updated after exit)
    actual_pnl FLOAT,
    actual_return_pct FLOAT,
    exit_timestamp DATETIME,
    exit_price FLOAT,
    exit_reason VARCHAR(50),  -- TAKE_PROFIT, STOP_LOSS, TIME_STOP, SIGNAL, MANUAL
    success BOOLEAN,

    -- Vector embedding for similarity search (stored as binary blob)
    embedding_vector BLOB,

    -- Metadata
    strategy_used VARCHAR(50),
    model_version VARCHAR(50) DEFAULT 'claude-opus-4-5-20251101',
    session_id VARCHAR(50),

    -- Risk metrics at entry
    portfolio_value_at_entry FLOAT,
    position_size_pct FLOAT,
    risk_amount FLOAT
);

-- Market conditions log for historical snapshots
CREATE TABLE IF NOT EXISTS market_conditions_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    symbol VARCHAR(20) NOT NULL,
    data_json TEXT NOT NULL,

    -- Quick access fields
    price FLOAT,
    rsi FLOAT,
    volume_ratio FLOAT
);

-- Trading sessions tracking
CREATE TABLE IF NOT EXISTS trading_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id VARCHAR(50) UNIQUE NOT NULL,
    start_time DATETIME DEFAULT CURRENT_TIMESTAMP,
    end_time DATETIME,

    -- Session configuration
    strategy VARCHAR(50),
    symbols TEXT,  -- JSON array
    initial_portfolio_value FLOAT,

    -- Session results
    final_portfolio_value FLOAT,
    total_pnl FLOAT,
    total_trades INTEGER DEFAULT 0,
    winning_trades INTEGER DEFAULT 0,
    losing_trades INTEGER DEFAULT 0,

    -- Session status
    status VARCHAR(20) DEFAULT 'ACTIVE',  -- ACTIVE, COMPLETED, STOPPED, ERROR
    stop_reason TEXT,

    -- Model used
    model_version VARCHAR(50)
);

-- Performance metrics by symbol and strategy
CREATE TABLE IF NOT EXISTS performance_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol VARCHAR(20),
    strategy VARCHAR(50),
    period VARCHAR(20),  -- DAILY, WEEKLY, MONTHLY, ALL_TIME

    -- Metrics
    total_trades INTEGER,
    winning_trades INTEGER,
    losing_trades INTEGER,
    win_rate FLOAT,
    avg_win FLOAT,
    avg_loss FLOAT,
    profit_factor FLOAT,
    total_pnl FLOAT,
    sharpe_ratio FLOAT,
    max_drawdown FLOAT,

    -- Timestamps
    period_start DATETIME,
    period_end DATETIME,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- Indexes for fast lookups
CREATE INDEX IF NOT EXISTS idx_trade_symbol ON trade_memory(symbol);
CREATE INDEX IF NOT EXISTS idx_trade_success ON trade_memory(success);
CREATE INDEX IF NOT EXISTS idx_trade_timestamp ON trade_memory(timestamp);
CREATE INDEX IF NOT EXISTS idx_trade_strategy ON trade_memory(strategy_used);
CREATE INDEX IF NOT EXISTS idx_trade_session ON trade_memory(session_id);
CREATE INDEX IF NOT EXISTS idx_trade_action ON trade_memory(action);

CREATE INDEX IF NOT EXISTS idx_conditions_symbol_time ON market_conditions_log(symbol, timestamp);
CREATE INDEX IF NOT EXISTS idx_session_status ON trading_sessions(status);
CREATE INDEX IF NOT EXISTS idx_metrics_symbol ON performance_metrics(symbol, strategy, period);
