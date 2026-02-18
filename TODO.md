# Trading Bot - TODO & Backlog

**Updated**: 2026-02-18 - v3.59.1

---

## Open Items

### Backtest/CPCV Improvements

| ID | Priority | Description |
|----|----------|-------------|
| LAYER-A1 | LOW | **Dynamic Pearson Correlation in Unified Engine** — Compute actual pairwise correlation from OHLCV instead of hardcoded `CORRELATED_PAIRS`. ~50 LOC + numpy. High effort, low marginal impact over static pairs. |
| LAYER-A2 | LOW | **Market Hours Enforcement in Backtest** — Port calendar logic to `unified_engine.py` (currently only `calendar_blocked` flag). Large effort, low impact since Yahoo data is mostly during market hours. |

### Code Quality

| ID | Priority | Description |
|----|----------|-------------|
| LOW-B4 | LOW | `daemon_watchdog.py` uses direct `json.load` in 5+ places — migrate to `safe_read_json` |
| LOW-B7 | LOW | `src/utils/watchlist.py:53` uses direct `json.load` — migrate to `safe_read_json` |
| LOW-B8 | LOW | Multiple `cli/` files use direct `json.load` for watchlist reading |

---

## Feature Backlog

### IB Live Enhancements
- **Async Scanner**: Concurrent symbol fetching via `asyncio.gather` (~200 LOC)
- **Limit Orders with Timeout**: Zero-slippage entry, 60s timeout, MKT fallback (~1 day)
- **Multi-Portfolio or Best-Of Rotation**: Regime-aware portfolio selection (CARVER in bear, MAX in bull)

### Test Coverage
- `hybrid_fetcher.py` (32%): mock-based tests (~300 LOC)

### CPCV Re-run (Quarterly)
- **Last run**: 2026-02-15 (102 symbols, 5-fold, staged cross-symbol engine)
- **Next due**: ~2026-05-15

### Infrastructure
- **SQLite Cache WAL Growth**: WAL file grew to 52GB before being disabled. Investigate WAL checkpoint strategy, periodic cleanup.

---

## Suggested Improvements

### Dashboard
- ~~Chart Y-axis: convert candles to USD~~ DONE (v3.59.1: sequential yf.Ticker().history() + JSON data tags)
- Chart X-axis: show CET timestamps instead of UTC
- ~~Chart Y-axis: auto-fit to candle range~~ DONE (v3.59.0: removed autoscaleInfoProvider)
- ~~Chart portfolio tab persistence across AJAX refresh~~ DONE (v3.59.0: localStorage)
- ~~MAE/MFE: show both dollar and percentage~~ DONE (v3.59.0)
- ~~Multi-value filters + sum rows surviving AJAX refresh~~ DONE (v3.59.0 + v3.59.1: signal scanner multi-filters)

### Forex Backtest Zero-Trades Issue
- Signal scorer produces R:R 0.28-0.40 for forex pairs, below 1.2 minimum
- `calculate_forex_size()` has JPY detection bug (`endswith("JPY")` fails for `"USDJPY-FX"`)
- Investigate whether forex needs separate scoring parameters or sizing fix

### IB Reconciliation Post-EOD Import
- Reconciliation can import positions after EOD close time (e.g. TIT.MI imported at 17:40, .MI closes 17:30)
- Imported position enters CLOSING but can't fill until next market open
- Consider: skip reconciliation import if market is closed for that symbol
