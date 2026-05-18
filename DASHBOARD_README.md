# Trading Dashboard - Real-Time Web UI

Web-based dashboard for monitoring the 5-portfolio trading bot (CON/HYB/SMA/CAR/MAX) in real-time.

**Current Version**: v3.140.9

## Quick Start

### Launch Dashboard

```bash
python scripts/serve_dashboard.py
python scripts/serve_dashboard.py --port 9000   # custom port
python scripts/serve_dashboard.py --no-browser   # don't auto-open browser
```

**Access**: http://localhost:8050

## Architecture

### Client-Side Rendering (v3.74.0)

The dashboard uses a **client-side rendering** architecture. The server sends a static HTML shell on page load, then JavaScript fetches `/api/data` (JSON) and renders all sections in the browser.

**Data flow**:
1. Browser loads `index.html` (static shell with empty `<section>` containers)
2. `app.js` calls `GET /api/data` on load and every 60 seconds
3. Server reads state files, fetches live Yahoo prices, returns JSON (~15-50 KB)
4. JavaScript renders all 9 dashboard sections from the JSON payload

**Previous architecture** (pre-v3.74.0): Server generated full HTML on every request (~556 KB per refresh). The rewrite reduced per-refresh payload by 90%+ and moved rendering logic to the browser.

### File Structure

```
tradebot/
  scripts/
    serve_dashboard.py                  # HTTP server + /api/data endpoint (638 LOC)
    dashboard_static/
      index.html                        # Static HTML shell (60 LOC, semantic HTML, CSP, ARIA)
      app.js                            # Client-side renderer (~1,800 LOC)
      style.css                         # Styles: dynamic classes, pagination, a11y (147 LOC)
  data/
    trading.db                          # V4-DB: authoritative (positions, trades, snapshots, decisions — v3.135.0+)
    paper_trading_v4.json               # V4 portfolio state (legacy dual-write shadow post-cutover; Phase 3a removal pending)
    ib_live_v4.json                     # IB Live portfolio state (legacy)
    state/signals/v4.json               # Real-time scanned signals (v3.133.0 StateStore)
    state/heartbeat/paper_v4.json       # Daemon heartbeat (v3.133.0 StateStore)
    state/portfolio/v4.json             # Portfolio shadow (v3.133.0 C1 dual-write)
    v4_ohlcv_cache.json                 # (legacy, now fetched live by server)
    symbol_names.json                   # Human-readable symbol names
```

### Technology Stack

| Layer | Technology | Purpose |
|-------|-----------|---------|
| Server | Python `http.server` | Static files + JSON API (port 8050) |
| Charts | Chart.js 4.x | Equity curves, analytics (donut, bar) |
| Candlesticks | Lightweight Charts 4.x | OHLCV candlestick charts per position |
| Rendering | Vanilla JavaScript | No framework dependencies |
| Data | JSON API (`/api/data`) | 60-second polling via `fetch()` |

## API Endpoint

### `GET /api/data`

Returns a JSON object with all dashboard data. Called on page load and every 60 seconds.

**Response fields**:

| Field | Type | Description |
|-------|------|-------------|
| `portfolios` | object | Per-portfolio state (equity, positions, trades, metrics) |
| `all_positions` | array | Aggregated open positions with computed P&L |
| `all_trades` | array | Aggregated trade history across all portfolios |
| `signals` | object | Real-time signal scanner results |
| `ohlcv` | object | OHLCV candle data per open-position symbol (5-min cache) |
| `symbol_names` | object | Human-readable names for symbols |
| `version` | string | Git version tag |
| `config_meta` | object | Config values needed by JS (heat threshold) |
| `tz_offset` | number | Local timezone offset in seconds (for chart labels) |
| `metadata` | object | State file metadata (last scan time, etc.) |
| `now` | string | Server timestamp |

## Dashboard Sections

The dashboard renders 9 sections, each in its own `<section>` element with ARIA labels:

### 1. Portfolio Overview
- Side-by-side cards for 6 portfolios (CON, HYBRID, SMART, CARVER, MAX, IB Live)
- Key metrics: Equity, Total P&L, Win Rate, Sharpe Ratio, Max Drawdown
- Color-coded performance (green = profit, red = loss)
- Portfolio heat percentage

### 2. Equity Curves
- Interactive time-series chart (Chart.js)
- All 6 portfolio curves overlaid
- $10K initial capital reference line
- Toggle portfolios on/off via legend
- **Drill-down view (v3.138.0)**: per-portfolio chip row (`[All][CON][HYBRID][SMART][CARVER][MAX][IB]`). Selecting one portfolio renders total (solid) + closed (dashed) + shaded fill between them (green = open winners floating, red = open losers floating). Header stats row shows `TOTAL / CLOSED / FLOATING`.
- **IB curve methodology (v3.140.4–8, "Option B")**: the IB equity curve is derived from CARVER's snapshot history with two execution-cost offsets applied per day:

      IB_eq(d) = CARVER_eq(d) − Σ_to_d(fee_delta) − Σ_to_d(missed_pnl)

  where `fee_delta = real_IB_commission − paper_estimator` per executed trade, and `missed_pnl` is the paper-side P&L of trades CARVER executed but IB skipped (TWS disconnect, rejected order, etc.). Walking trades alone was missing ~$1,300 of P&L that CARVER captures through daily snapshot accounting (partial exits, tiered trailing realizations, mark-to-market on futures). The IB card values (`equity`, `total_pnl`, `pnl_pct`) match the curve endpoint by construction; `Real + Unrl − Fees = Tot` is enforced by deriving `ib_realized = IB_Tot + ib_fees − ib_unrealized` (paper-portfolio convention).
- **IB baseline anchor (v3.140.1–2)**: `src/utils/ib_baseline.py` persists the first observed `net_liquidation` under StateStore namespace `ib`, key `baseline`. The dashboard reads `ib_executor.baseline_nlv` from the heartbeat and renders `Tot_IB = NLV_now − baseline` so the IB card satisfies `Eq = initial + Tot` like the paper portfolios. Pre-cutover history is anchored at the baseline (curve renders flat at baseline through pre-snapshot dates, then joins the first real snapshot at the same value — no jump at the v3.138.0 cutover).

### 3. Candlestick Charts
- Individual chart per open position (Lightweight Charts)
- 15-minute OHLCV candles (5-day lookback, 5-min server cache)
- Entry price, stop loss, and target price markers
- Portfolio filter with localStorage persistence

### 4. Open Positions Table
- PaginatedTable with 50 rows per page
- Columns: Portfolio, Symbol, Direction, Entry Price, Current Price, Shares, P&L, P&L %, Stop, Target, Quality, Score, Duration
- Sortable by any column, filterable by portfolio/region/quality
- Real-time P&L updates

### 5. Trade History
- PaginatedTable with 50 rows per page
- Columns: Portfolio, Symbol, Entry, Exit, P&L, P&L %, Fees, Duration, Exit Reason
- Multi-value column filters with localStorage persistence
- Column sum totals in table footer for numeric columns

### 6. Signal Scanner
- PaginatedTable showing current scanned signals
- Columns: Symbol, Region, Score, Quality, Signal, R:R
- Color-coded quality badges

### 7. Risk Dashboard
- Portfolio heat gauge (percentage of equity at risk)
- Heat threshold from config (default 6%)
- Per-portfolio risk breakdown

### 8. Daily P&L Heatmap
- Calendar-style P&L visualization
- Portfolio filter dropdown
- Color intensity proportional to daily P&L

### 9. Analytics
- Win rate by exit reason (bar chart)
- Exit reason distribution (donut chart)
- Portfolio heat comparison (bar chart)

## Features

### PaginatedTable

Reusable table component used by Positions, Trades, and Signals sections.

- **50 rows per page** with page navigation
- **Data-level filter**: Click column header filter icon to select/deselect values
- **Data-level sort**: Click column header to sort ascending/descending
- **localStorage persistence**: Filter selections survive page refreshes
- **Column sum totals**: Footer row for numeric columns (P&L, fees)
- **ARIA attributes**: `aria-sort`, `aria-rowcount` for screen readers

### Auto-Refresh

- **60-second interval**: JSON fetch (~15-50 KB), no full page reload
- **Countdown badge**: Shows seconds until next refresh in the header
- **Pause/Resume**: Click pause button or press `P` to toggle
- **Manual refresh**: Click refresh button or press `R`
- **Connection loss**: Red banner with timestamp of last successful data

### Error Handling

- **Red banner** (`role="alert"`, `aria-live="assertive"`) on connection loss
- **Full-screen retry**: If initial load fails, shows centered error with Retry button
- **Graceful degradation**: On refresh failure, keeps showing last successful data

### Keyboard Shortcuts

| Key | Action |
|-----|--------|
| `R` | Manual refresh |
| `P` | Pause / resume auto-refresh |
| `Escape` | Close open filter dropdowns |

### Accessibility (ARIA)

- `aria-sort` on sorted table columns
- `aria-rowcount` on paginated tables
- `role="alert"` + `aria-live="assertive"` on error banner
- `role="img"` + `aria-label` on Chart.js canvases
- `aria-label` on all `<section>` and `<nav>` elements
- Semantic HTML: `<header>`, `<nav>`, `<main>`, `<section>`, `<footer>`

### Navigation

- **Sticky nav bar** with section links (Portfolios, Equity, Charts, Positions, Trades, Signals, Risk, Heatmap, Analytics)
- **Scroll spy**: Highlights active section in nav as user scrolls (IntersectionObserver)
- **Back-to-top button**: Appears after scrolling 400px down
- **Smooth scroll**: Section links scroll smoothly to target

### Security Headers

- **Content Security Policy (CSP)**: Restricts script/style/connect sources (both HTML meta tag and server header)
- **X-Content-Type-Options**: `nosniff` on all responses
- **Path traversal protection**: Static file handler rejects `..` in paths
- **Localhost only**: Server binds to `127.0.0.1`

## Color Scheme

| Portfolio | Color | Hex |
|-----------|-------|-----|
| CONSERVATIVE | Blue | `#3b82f6` |
| HYBRID | Purple | `#8b5cf6` |
| SMART | Cyan | `#06b6d4` |
| CARVER | Amber | `#f59e0b` |
| MAX | Red | `#ef4444` |
| IB Live | Green | `#10b981` |

## Data Sources

The dashboard reads from:
- `data/trading.db` - V4 portfolio state (positions, trades, snapshots, decisions — authoritative since v3.135.0 cutover 2026-04-27)
- `data/paper_trading_v4.json` - V4 portfolio state (legacy dual-write shadow, pending removal in Phase 3a)
- `data/ib_live_v4.json` - IB Live portfolio state (legacy, read-only for historical equity curve)
- `data/state/signals/v4.json` - Real-time signal scanner results (v3.133.0 StateStore path; was `data/v4_signals.json`)
- `data/symbol_names.json` - Human-readable symbol names
- `data/state/heartbeat/paper_v4.json` - IB executor connection status + account data (v3.103.0+; v3.133.0 StateStore path)

Live OHLCV candles are fetched from Yahoo Finance by the server (15-min interval, 5-day lookback, 5-min cache per symbol).

**Note**: The trading bot (`paper_trader_v4.py`) must be running to generate data. IB execution is handled via `executor: both` in config.yaml (standalone `ib_live_v4.py` was archived in v3.108.0). TWS lifecycle (startup, login, daily restarts) is managed by IBC — see `docs/TROUBLESHOOTING.md`.

## Performance

| Metric | Value |
|--------|-------|
| Initial page load | < 1 second (static HTML shell) |
| Refresh payload | ~15-50 KB JSON (was ~556 KB HTML) |
| Gzip compressed | ~90 KB total (was 472 KB uncompressed) |
| Refresh interval | 60 seconds |
| OHLCV cache TTL | 5 minutes (server-side, per symbol) |
| Data sources | JSON files (no database) |

### Compression & Caching (v3.76.0)

- **Gzip**: Static files (.html, .js, .css) and `/api/data` JSON are gzip-compressed (compresslevel=6) when `Accept-Encoding: gzip` is present
- **ETag**: `/api/data` responses include an ETag header (MD5 hash of JSON content). Subsequent requests with matching `If-None-Match` receive HTTP 304 (Not Modified) with no body
- **Cache-Control**: `no-cache` on `/api/data` (forces revalidation via ETag, no stale data)

## Troubleshooting

### Dashboard won't start
```bash
# Check Python version (3.11+ recommended)
python --version

# Run directly
python scripts/serve_dashboard.py
```

### No data showing
- **Error**: "Failed to load dashboard data"
- **Fix**: Make sure `paper_trader_v4.py` is running (IB execution via `executor: both` in config.yaml)
- **Check**: `cat data/paper_trading_v4.json`

### Stale data (not refreshing)
- Check the countdown badge in the header (should count down from 60)
- Press `R` to force a manual refresh
- Check browser console (F12) for JavaScript errors
- Verify data files are updating: `ls -lh data/*.json`

### Connection lost banner
- Server may have stopped. Restart: `python scripts/serve_dashboard.py`
- The dashboard will keep displaying the last successful data until reconnected

### Port already in use
```bash
# Dashboard default port is 8050
# Kill existing process:
python daemon_watchdog.py --stop-all

# Or manually find and kill:
# Windows: netstat -ano | findstr :8050
# Linux/Mac: lsof -i :8050
```

## Notes

- Dashboard is **read-only** - does not modify trading bot state
- Runs independently of trading bot (can restart dashboard without affecting trades)
- Safe to run during active trading
- No authentication required (localhost only, binds to 127.0.0.1)
- Heartbeat file written every 30s for `daemon_watchdog.py` detection

---

**Version**: v3.140.9
**Last Updated**: 2026-05-19
