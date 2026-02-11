# JSON State File Schemas

Reference documentation for all shared JSON state files used by the trading bot daemons.

**Updated**: 2026-02-11 (v3.47.0)

---

## Overview

| File | Purpose | Written By | Read By | Update Freq |
|------|---------|-----------|---------|-------------|
| `paper_trading_v4.json` | 5-portfolio state | `state_manager.py` | telegram, dashboard | ~5min |
| `ib_live_v4.json` | IB Live state | `ib_live_v4.py` | telegram, dashboard | ~60s |
| `v4_signals.json` | Latest signals | `state_manager.py` | telegram `/signals` | ~5min |
| `validated_watchlist.json` | Symbol watchlist | `weekly_symbol_validator.py` | scanner, telegram | Weekly |
| `close_requests.json` | IPC close queue | telegram `/close` | `exit_pipeline.py` | On-demand |
| `heartbeat_v4.json` | Daemon health | `state_manager.py` | watchdog, telegram | ~5min |

**Design patterns**: ISO 8601 datetimes, `FileLock` for concurrent access, atomic write (temp+rename), backup rotation (last 5), `schema_version` for migration.

---

## 1. `data/paper_trading_v4.json`

Main state file for V4 paper trading (5 portfolios).

```jsonc
{
  "schema_version": 2,                    // int
  "version": "v4",                        // string
  "timestamp": "2026-02-11T11:56:16",     // ISO datetime - last save
  "portfolios": {
    "conservative": { /* Portfolio */ },
    "hybrid":       { /* Portfolio */ },
    "smart":        { /* Portfolio */ },
    "carver":       { /* Portfolio */ },
    "max":          { /* Portfolio */ }
  },
  "metadata": {
    "scan_count": 265,                    // int - total scan cycles
    "current_regime": "BULL",             // BULL/BEAR/SIDEWAYS/UNKNOWN
    "crypto_regime": "BEAR",              // string
    "current_vix": 18.2,                  // float
    "last_scan_time": "2026-02-11T11:56:07"  // ISO datetime or null
  }
}
```

### Portfolio Object

From `Portfolio.to_dict()` in `src/paper_trading/portfolio.py`:

```jsonc
{
  "name": "CONSERVATIVE",
  "initial_capital": 10000.0,
  "equity": 10033.19,
  "cash": 9500.0,
  "total_pnl": 33.19,
  "pnl_pct": 0.33,
  "total_trades": 15,
  "wins": 8,
  "losses": 7,
  "win_rate": 53.33,
  "max_drawdown": 5.2,
  "total_commissions": 12.50,
  "open_positions": 4,
  "consecutive_losses": 0,
  "cooling_until": null,                  // ISO datetime or null
  "peak_equity": 10050.0,
  "day_start_equity": 10000.0,
  "day_start_date": "2026-02-11",
  "position_details": [ /* Position[] */ ],
  "trades_history": [ /* Trade[] */ ],
  "recently_closed": {
    "AAPL": "2026-02-11T10:30:00"        // symbol -> ISO datetime
  }
}
```

### Position Object

```jsonc
{
  "symbol": "AAPL",
  "direction": "long",                   // "long" or "short"
  "entry_price": 150.50,
  "current_price": 152.30,
  "shares": 10.0,
  "pnl": 15.50,                          // net (incl commission)
  "pnl_pct": 1.20,
  "stop_loss": 148.00,
  "trailing_stop": 149.50,               // float or null
  "target": 155.00,
  "entry_time": "2026-02-11T09:30:00",   // ISO datetime or null
  "entry_commission": 0.50,
  "at_breakeven": false,
  "signal_quality": "EXCELLENT",          // EXCELLENT/GOOD/FAIR/POOR
  "signal_score": 65.5,
  "signal_price": 150.00,
  "atr": 2.50,
  "highest_price": 153.00,
  "lowest_price": 149.00,
  "partial_exit_done": false,
  "entry_volume_ratio": 1.0,
  "original_shares": 10.0,               // pre-partial exit
  "mae": -0.50,                          // Max Adverse Excursion %
  "mfe": 2.00,                           // Max Favorable Excursion %
  "trailing_resets": 0,                   // signal-aware V1 resets
  "trailing_holds": 0,                   // signal-aware V2 holds
  "last_reset_time": null,               // ISO datetime or null
  "multiplier": 1.0,                     // 1.0=stocks, 5.0=MES, etc
  "contract_month": "",                  // e.g. "202603" for futures
  "margin_cost": 0.0                     // per contract (0=use notional)
}
```

### Trade Object

```jsonc
{
  "symbol": "TSLA",
  "direction": "long",
  "entry_price": 250.00,
  "exit_price": 255.00,
  "shares": 5.0,
  "pnl": 24.00,                          // net after commissions
  "pnl_pct": 2.00,
  "exit_reason": "TARGET",               // see Exit Reasons below
  "entry_time": "2026-02-10T14:00:00",
  "exit_time": "2026-02-11T11:00:00",
  "signal_quality": "GOOD",
  "signal_score": 55.0,
  "signal_price": 249.50,
  "entry_commission": 0.50,
  "exit_commission": 0.50,
  "mae": -1.20,
  "mfe": 3.50,
  "is_partial": false,                   // true for partial exits
  "position_id": "",                     // links partial+final exits
  "multiplier": 1.0,
  "contract_month": ""
}
```

**Exit Reasons**: `STOP_LOSS`, `TRAILING_STOP`, `TARGET`, `TIME_EXIT`, `PARTIAL_PROFIT`, `EOD_CLOSE`, `SIGNAL_EXIT`, `MANUAL`, `FRIDAY_CLOSE`, `PROTECTIVE_CLOSE`, `MANUAL_TELEGRAM`

---

## 2. `data/ib_live_v4.json`

IB Live V4 single-portfolio state.

```jsonc
{
  "schema_version": 1,
  "version": "ib_live_v4",
  "portfolio": "CARVER",
  "timestamp": "2026-02-11T09:05:00",
  "equity": 10150.50,
  "cash": 9500.00,
  "total_commissions": 25.00,
  "peak_equity": 10200.00,
  "consecutive_losses": 1,
  "day_start_equity": 10000.00,
  "day_start_date": "2026-02-11",
  "positions": {
    "AAPL": { /* IBPositionBridge */ }
  },
  "trades": [ /* Trade[] - last 100 only */ ],
  "recently_closed": {
    "TSLA": "2026-02-11T08:30:00"
  }
}
```

### IBPositionBridge Object

```jsonc
{
  "position": { /* Position object (same as paper trading) */ },
  "orders": {
    "entry_order_id": 123,               // int or null
    "stop_order_id": 124,                // int or null
    "target_order_id": 125,              // int or null
    "state": "FILLED",                   // FILLED/PENDING/CLOSING
    "consecutive_failures": 0,
    "last_stop_check": "2026-02-11T09:00:00",  // or null
    "ib_entry_commission": 1.25,
    "ib_exit_commission": 0.0
  },
  "last_ib_stop_price": 148.50
}
```

---

## 3. `data/v4_signals.json`

Latest signal scan results (consumed by Telegram `/signals`).

```jsonc
{
  "timestamp": "2026-02-11T11:56:07",
  "scan_count": 265,
  "total_scanned": 102,
  "regime": "BULL",
  "crypto_regime": "BEAR",
  "vix": 18.2,
  "signals": [
    {
      "symbol": "MGC-FUT",
      "score": 46.74,                    // -100 to +100
      "direction": "STRONG_LONG",        // STRONG_LONG/LONG/NEUTRAL/SHORT/STRONG_SHORT
      "entry_quality": "EXCELLENT",
      "entry_price": 5122.0,
      "stop_loss": 4988.26,
      "target": 5314.57,
      "risk_reward": 1.44,
      "efficiency_ratio": 0.105,
      "atr": 69.62,
      "shares": 1,
      "regime_ok": true,
      "sector_regime_ok": true,
      "momentum_ok": true,
      "momentum_bars_count": 4,
      "volume_mult": 0.402,              // float or null
      "con_ok": false,
      "hybrid_ok": true,
      "smart_ok": true,
      "carver_ok": true,
      "max_ok": false,
      "portfolio_flags": "#h..-"         // see flag legend below
    }
  ]
}
```

**Portfolio Flags**: `c/h/s/k/m` = holding, `.` = passes checks, `-` = no signal, `!` = correlation, `*` = max positions, `#` = risk halt, `~` = temporal pause, `€` = no cash.

---

## 4. `data/validated_watchlist.json`

Validated trading symbols with performance metrics (~21KB, 1001 lines).

```jsonc
{
  // Primary watchlists (key = timeframe group)
  "validated": ["BA", "BBAI", ...],               // US stocks (5m)
  "validated_4h": ["BTC-USD", "SOL-USD", ...],    // Crypto (4h)
  "validated_futures_4h": ["MES-FUT", ...],        // CME futures (4h)
  "validated_forex_4h": ["EURUSD-FX", ...],        // Forex (4h)
  "validated_cfds_4h": ["IBUS500-CFD", ...],       // CFD indices (4h)
  "validated_europe_4h": ["HSBA.L", ...],          // European (4h)
  "validated_asia_1h": ["TCS.NS", ...],            // Asian (1h)
  "validated_emerging_1h": ["GGAL.BA", ...],       // Emerging (1h)

  // Quality tiers per group
  "excellent": [],
  "excellent_4h": [],
  "excellent_europe_4h": ["RIO.L", "RR.L"],
  "good": ["CTEV", "MRNA", ...],
  "good_4h": [],

  // Sector classification
  "by_sector": {
    "quantum": ["QBTS", "RGTI"],
    "futures_equity_index": ["MES-FUT", "MNQ-FUT"],
    "crypto_layer1": ["DOT-USD", "ADA-USD", ...]
    // ... 30+ sectors
  },

  // Performance data
  "performance_summary": {
    "HUHU": {
      "win_rate": 65.95,
      "profit_factor": 34.73,
      "timeframe": "5m",
      "cpcv_rank": 1,
      "composite": 0.876
    }
  },

  // Trading profiles and market hours
  "trading_profiles": { ... },
  "market_hours_reference": { ... },

  "last_updated": "2026-02-09T12:00:00",
  "symbols": 91
}
```

---

## 5. `data/close_requests.json`

File-based IPC for manual close requests (Telegram -> paper_trader_v4).

```jsonc
[
  {
    "symbol": "AAPL",
    "portfolio": "conservative",          // optional - omit to close from all
    "requested_at": "2026-02-11T10:30:00",
    "reason": "MANUAL_TELEGRAM"
  }
]
```

Empty state: `[]`. File is atomically read-and-cleared after processing. Uses `FileLock`.

Related: `data/ib_close_requests.json` has identical schema, routes to IB Live V4.

---

## 6. `data/heartbeat_v4.json`

Daemon health monitoring.

```jsonc
{
  "daemon": "paper_trader_v4",
  "status": "running",                   // running/paused/error
  "timestamp": "2026-02-11T11:56:16",
  "conservative": { "positions": 4, "equity": 10033.19 },
  "hybrid":       { "positions": 1, "equity": 9972.79 },
  "smart":        { "positions": 4, "equity": 10007.31 },
  "carver":       { "positions": 4, "equity": 10007.02 },
  "max":          { "positions": 0, "equity": 10000.0 }
}
```

**Related heartbeats**:
- `data/heartbeat_ib_live_v4.json` — adds `"portfolio"`, `"dry_run"`, `"circuit_breaker"` fields
- `data/heartbeat_telegram.json` — simple `{"daemon": "telegram", "status": "running", "timestamp": "..."}`
