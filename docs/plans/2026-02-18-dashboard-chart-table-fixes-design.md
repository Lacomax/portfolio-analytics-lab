# Dashboard Chart & Table Fixes — Design Document

**Date**: 2026-02-18
**Scope**: 6 fixes across 2 files (serve_dashboard.py, script.js)
**Risk**: Low — dashboard rendering only, no trading logic affected

---

## Problem Summary

1. Candlestick chart Y-axis shows native currency (GBP/EUR/JPY) instead of USD
2. Chart X-axis timestamps are 1h early (UTC labels vs CET entry times)
3. Chart portfolio tabs (MAX/CVR/SMT/HYB/CON) reset every 60s on auto-refresh
4. Chart Y-axis range too wide — stop/target markers stretch axis, candles appear squashed
5. MAE/MFE columns show only dollar values, missing percentage
6. Multi-value column filters and sum rows disappear after first auto-refresh

---

## Fix 1: Multi-filters + Sum Rows Surviving Refresh

**Root cause**: `refreshNow()` in script.js calls `restoreFilters()` (single-select only) instead of `initTableFeatures()` (which also calls `restoreMultiFilters()` + `addSumRow()`).

**Change**: `script.js:30` — replace `restoreFilters()` with `initTableFeatures()`.

**Impact**: 1 line change. Multi-select column header filters, tfoot sum rows, and single-select dropdown filters all persist correctly across AJAX refresh.

---

## Fix 2: Chart Portfolio Tabs Persist Across Refresh

**Root cause**: Portfolio pill buttons on the candlestick chart are rendered inline. On 60s AJAX refresh, the entire `#dash-content` is replaced, losing the active pill state.

**Change**: In script.js, save active chart portfolio to `localStorage` key `df_chart_pf` when user clicks a pill. After AJAX refresh + inline script re-execution, read and re-apply the saved selection.

**Scope**: ~15 lines in script.js.

---

## Fix 3: MAE/MFE Show Both Dollar and Percentage

**Current**: Cells show `$45` only.
**New**: Cells show `$45 (3.1%)`.

**Change**: serve_dashboard.py lines ~1109-1118 (positions table) and ~1215 (trades table). The `mae`/`mfe` fields are already stored as percentages — append `(X.X%)` to the existing dollar display.

---

## Fix 4: Candlestick Chart Y-Axis in USD

**Root cause**: Yahoo OHLCV data arrives in native currency (GBP for .L, EUR for .MI, etc.). Position prices are stored in USD. The dashboard computes `fx_native = latest_candle_close / current_price_usd` and multiplies entry/stop/target by it to overlay on native-currency candles.

**New approach**: Reverse the conversion — divide candle OHLCV values by `fx_native` to convert them to USD. Entry/stop/target remain in USD (remove `* fx_native` multiplication).

**Changes**:
- serve_dashboard.py:201-211 — divide candle O/H/L/C by `fx_native`
- serve_dashboard.py:915-918 — remove `* fx_native` from entry/stop/target/trailing/atr markers

**Tradeoff**: Uses current FX rate for all historical candles (last 5 days). Acceptable approximation for 15-minute chart display.

---

## Fix 5: X-Axis Shows Local Time (CET)

**Root cause**: Yahoo candle timestamps use UTC. Entry times are stored as naive local datetimes (CET = UTC+1). Python `.timestamp()` correctly converts both to UTC epoch, so they align correctly. But Lightweight Charts X-axis labels show UTC, which appears 1h early from the user's perspective.

**Change**: Add local timezone offset to ALL timestamps:
```python
import time
_tz_offset = -time.timezone  # +3600 for CET

# Candles: ts_val = int(idx.timestamp()) + _tz_offset
# Entry:   entry_ts = int(dt.timestamp()) + _tz_offset
```

Both candle and entry timestamps shift identically, preserving alignment. X-axis labels now show CET.

---

## Fix 6: Y-Axis Auto-fit to Candles Only

**Root cause**: An invisible `bg` line series uses `autoscaleInfoProvider` to force the Y-axis range to include all markers (entry/stop/target/trailing from ALL portfolios). When stop loss is far from current price, the axis stretches and candles appear compressed.

**Change**: Remove the `autoscaleInfoProvider` callback. Let Lightweight Charts auto-scale from candlestick data only. Entry/stop/target price lines still render at their correct price — they may fall outside the visible Y-range but the user can zoom/scroll.

---

## Files Modified

| File | Fixes |
|------|-------|
| `scripts/dashboard_static/script.js` | #1 (1 line), #2 (~15 lines) |
| `scripts/serve_dashboard.py` | #3 (~6 lines), #4 (~8 lines), #5 (~4 lines), #6 (~10 lines removed) |

## Testing

- Manual verification: load dashboard, check all 6 fixes
- Wait 60s for auto-refresh, verify filter/tab/sum persistence
- Test with international stock (.L, .MI) to verify USD conversion and timezone
- No pytest changes needed (dashboard is standalone HTTP server)
