-- src/persistence/trading_db/migrations/001_initial_schema.sql
-- V4-DB initial schema. See spec decisions D1-D10.
--
-- Volume estimates (5 portfolios, 5-min scan cadence, 252 trading days/year):
--   snapshots:       ~525K rows/year
--   decisions:       ~750K rows/year
--   cash_events:     ~50K rows/year (entry+exit+fee × trades)
--   position_events: ~25K rows/year (entry+exit unthrottled; trails throttled >0.5%)
--   trades:          ~5K rows/year
--   positions:       <50 rows at any time
--   signals:         ~20K rows/year
--   breaker_events:  <1K rows/year

CREATE TABLE IF NOT EXISTS schema_migrations (
    version     INTEGER PRIMARY KEY,
    applied_at  TEXT NOT NULL DEFAULT (datetime('now')),
    description TEXT NOT NULL
);

-- (1) positions: open position state (DELETE on FULL_EXIT; closed rows do not persist here)
CREATE TABLE IF NOT EXISTS positions (
    portfolio         TEXT NOT NULL,
    symbol            TEXT NOT NULL,
    entry_time        TEXT NOT NULL,
    direction         TEXT NOT NULL CHECK (direction IN ('long','short')),
    entry_price       REAL NOT NULL,
    current_price     REAL,
    shares            REAL NOT NULL,
    original_shares   REAL NOT NULL,
    stop_loss         REAL NOT NULL,
    trailing_stop     REAL,
    target            REAL NOT NULL,
    entry_commission  REAL NOT NULL,
    at_breakeven      INTEGER NOT NULL DEFAULT 0,
    signal_quality    TEXT,
    signal_score      REAL,
    atr               REAL,
    highest_price     REAL,
    lowest_price      REAL,
    partial_exit_done INTEGER NOT NULL DEFAULT 0,
    mae               REAL,
    mfe               REAL,
    trailing_resets   INTEGER NOT NULL DEFAULT 0,
    multiplier        REAL NOT NULL DEFAULT 1.0,
    contract_month    TEXT,
    margin_cost       REAL,
    ib_execution      TEXT,
    updated_at        TEXT NOT NULL,
    PRIMARY KEY (portfolio, symbol, entry_time)
);
CREATE INDEX IF NOT EXISTS idx_positions_symbol ON positions(symbol);
CREATE INDEX IF NOT EXISTS idx_positions_portfolio ON positions(portfolio);

-- (2) trades: closed-trade history
CREATE TABLE IF NOT EXISTS trades (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    portfolio       TEXT NOT NULL,
    symbol          TEXT NOT NULL,
    direction       TEXT NOT NULL,
    entry_ts        TEXT NOT NULL,
    exit_ts         TEXT NOT NULL,
    duration_hours  REAL NOT NULL,
    entry_price     REAL NOT NULL,
    exit_price      REAL NOT NULL,
    shares          REAL NOT NULL,
    pnl_gross       REAL NOT NULL,
    fees            REAL NOT NULL,
    pnl_net         REAL NOT NULL,
    exit_reason     TEXT NOT NULL,
    mae             REAL,
    mfe             REAL,
    signal_score    REAL,
    signal_quality  TEXT,
    multiplier      REAL NOT NULL DEFAULT 1.0,
    ib_execution    TEXT,
    signal_id       INTEGER,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_trades_portfolio_ts ON trades(portfolio, entry_ts DESC);
CREATE INDEX IF NOT EXISTS idx_trades_symbol_ts ON trades(symbol, entry_ts DESC);
CREATE INDEX IF NOT EXISTS idx_trades_exit_ts ON trades(exit_ts DESC);

-- (3) snapshots: equity/cash time-series (also holds bootstrapped aggregates post-cutover)
CREATE TABLE IF NOT EXISTS snapshots (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    portfolio          TEXT NOT NULL,
    ts                 TEXT NOT NULL,
    equity             REAL NOT NULL,
    cash               REAL NOT NULL,
    realized_pnl       REAL NOT NULL,
    unrealized_pnl     REAL NOT NULL,
    fees_total         REAL NOT NULL,
    open_positions     INTEGER NOT NULL,
    heat_pct            REAL NOT NULL,
    peak_equity        REAL NOT NULL,
    drawdown_pct       REAL NOT NULL,
    vix                REAL,
    consecutive_losses INTEGER NOT NULL DEFAULT 0,
    cooling_until      TEXT,
    total_trades       INTEGER NOT NULL DEFAULT 0,
    wins               INTEGER NOT NULL DEFAULT 0,
    losses             INTEGER NOT NULL DEFAULT 0,
    total_commissions  REAL NOT NULL DEFAULT 0.0
);
CREATE INDEX IF NOT EXISTS idx_snapshots_portfolio_ts ON snapshots(portfolio, ts DESC);

-- (4) decisions: SCAN/SKIP/ENTRY/EXIT/PARTIAL_EXIT/REJECTED (append-only; no SQL CHECK on type/subtype — validated in Python, see decisions.py VALID_TYPES)
CREATE TABLE IF NOT EXISTS decisions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ts              TEXT NOT NULL,
    portfolio       TEXT,
    symbol          TEXT,
    type            TEXT NOT NULL,
    subtype         TEXT,
    reason          TEXT,
    details         TEXT,
    signal_score    REAL,
    signal_quality  TEXT,
    threshold_value REAL,
    actual_value    REAL
);
CREATE INDEX IF NOT EXISTS idx_decisions_portfolio_ts ON decisions(portfolio, ts DESC);
CREATE INDEX IF NOT EXISTS idx_decisions_type_ts ON decisions(type, ts DESC);
CREATE INDEX IF NOT EXISTS idx_decisions_symbol_ts ON decisions(symbol, ts DESC);
CREATE INDEX IF NOT EXISTS idx_decisions_subtype ON decisions(subtype);

CREATE TRIGGER IF NOT EXISTS tr_decisions_no_update BEFORE UPDATE ON decisions
    BEGIN SELECT RAISE(FAIL, 'decisions is append-only'); END;
CREATE TRIGGER IF NOT EXISTS tr_decisions_no_delete BEFORE DELETE ON decisions
    BEGIN SELECT RAISE(FAIL, 'decisions is append-only'); END;

-- (5) cash_events: APPEND-ONLY audit of cash mutations
CREATE TABLE IF NOT EXISTS cash_events (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ts           TEXT NOT NULL,
    portfolio    TEXT NOT NULL,
    delta_cash   REAL NOT NULL,
    reason       TEXT NOT NULL,
    source_table TEXT,
    source_id    INTEGER,
    metadata     TEXT
);
CREATE INDEX IF NOT EXISTS idx_cash_events_portfolio_ts ON cash_events(portfolio, ts DESC);

CREATE TRIGGER IF NOT EXISTS tr_cash_events_no_update BEFORE UPDATE ON cash_events
    BEGIN SELECT RAISE(FAIL, 'cash_events is append-only'); END;
CREATE TRIGGER IF NOT EXISTS tr_cash_events_no_delete BEFORE DELETE ON cash_events
    BEGIN SELECT RAISE(FAIL, 'cash_events is append-only'); END;

-- (6) position_events: APPEND-ONLY audit of position mutations
CREATE TABLE IF NOT EXISTS position_events (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ts           TEXT NOT NULL,
    portfolio    TEXT NOT NULL,
    symbol       TEXT NOT NULL,
    event_type   TEXT NOT NULL,
    delta_shares REAL NOT NULL,
    price        REAL NOT NULL,
    stop_before  REAL,
    stop_after   REAL,
    metadata     TEXT
);
CREATE INDEX IF NOT EXISTS idx_position_events_portfolio_symbol_ts
    ON position_events(portfolio, symbol, ts DESC);

CREATE TRIGGER IF NOT EXISTS tr_position_events_no_update BEFORE UPDATE ON position_events
    BEGIN SELECT RAISE(FAIL, 'position_events is append-only'); END;
CREATE TRIGGER IF NOT EXISTS tr_position_events_no_delete BEFORE DELETE ON position_events
    BEGIN SELECT RAISE(FAIL, 'position_events is append-only'); END;

-- (7) signals: absorbs signals.db main table
CREATE TABLE IF NOT EXISTS signals (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol          TEXT NOT NULL,
    timestamp       TEXT NOT NULL,
    score           REAL NOT NULL,
    direction       TEXT NOT NULL,
    confidence      REAL NOT NULL,
    entry_quality   TEXT NOT NULL,
    price           REAL NOT NULL,
    stop_loss       REAL NOT NULL,
    target          REAL NOT NULL,
    risk_reward     REAL NOT NULL,
    recommendation  TEXT,
    components      TEXT,
    status          TEXT DEFAULT 'new',
    notes           TEXT,
    trade_result    REAL,
    created_at      TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_signals_symbol ON signals(symbol);
CREATE INDEX IF NOT EXISTS idx_signals_timestamp ON signals(timestamp);
CREATE INDEX IF NOT EXISTS idx_signals_status ON signals(status);

-- (8) breaker_events: APPEND-ONLY audit of circuit breaker transitions
CREATE TABLE IF NOT EXISTS breaker_events (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ts           TEXT NOT NULL,
    portfolio    TEXT NOT NULL,
    breaker_type TEXT NOT NULL,
    state        TEXT NOT NULL CHECK (state IN ('TRIPPED','RESET')),
    reason       TEXT NOT NULL,
    metadata     TEXT
);
CREATE INDEX IF NOT EXISTS idx_breaker_events_portfolio_ts
    ON breaker_events(portfolio, ts DESC);

CREATE TRIGGER IF NOT EXISTS tr_breaker_events_no_update BEFORE UPDATE ON breaker_events
    BEGIN SELECT RAISE(FAIL, 'breaker_events is append-only'); END;
CREATE TRIGGER IF NOT EXISTS tr_breaker_events_no_delete BEFORE DELETE ON breaker_events
    BEGIN SELECT RAISE(FAIL, 'breaker_events is append-only'); END;
