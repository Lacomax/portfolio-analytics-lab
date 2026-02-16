# Project Improvements Design — 2026-02-16

## Overview

Five improvement blocks to increase IB Live fidelity, achieve paper/IB parity,
and modernize the dashboard.

| Block | Area | Complexity | Impact |
|-------|------|-----------|--------|
| **A** | IB Signal Data (3-tier fallback) | L | High — broker-grade signals |
| **B** | Crypto=0 + MET-FUT reclassification | S | Medium — paper/IB parity |
| **C** | Portfolio switching validation | S | Low — already works, add guards |
| **D** | Dashboard AJAX + UX improvements | M | High — no-blink refresh + UX |
| **E** | Delete Streamlit dashboard | S | Low — cleanup ~1,660 LOC |

---

## Block A: IB Signal Data — 3-Tier Fallback

### Problem

IB Live uses Yahoo Finance for all OHLCV historical data (signal generation).
This means:
- Signal prices may differ from IB's actual prices (Yahoo vs IB feed)
- No testing of IB data subscriptions, latency, or error handling
- Failures in IB data only discovered at order placement time

### Solution: `src/ib_live/ib_data_fetcher.py` (NEW)

3-tier priority chain per symbol:

```
Tier 1: IB reqHistoricalData (realtime subscription)
  → Fresh OHLCV bars, current partial bar, sub-second latency
  → Requires market data subscription per exchange

Tier 2: IB reqHistoricalData (delayed/free)
  → Same bars but 15-20 min delayed
  → Available without paid subscription on most exchanges
  → IB returns delayed data automatically when realtime not subscribed

Tier 3: Yahoo Finance (current approach)
  → Free, no subscription needed
  → Used when IB connection fails or rate-limited
```

### Architecture

```python
class IBDataFetcher:
    """3-tier OHLCV fetcher: IB Realtime → IB Delayed → Yahoo."""

    def __init__(self, ib_connector, yahoo_fetcher, logger):
        self._ib = ib_connector          # ib_insync IB() instance
        self._yahoo = yahoo_fetcher      # Existing HybridFetcher
        self._cache: dict[tuple, CacheEntry] = {}  # (symbol, interval) → data
        self._cache_ttl = 300            # 5 min cache
        self._tier_stats: dict[str, TierStats] = {}  # Per-symbol tier tracking
        self._pacing_window: deque = deque()  # Track IB request timestamps

    def fetch_batch(
        self,
        symbols: list[str],
        interval: str,
        period: str = "60d",
    ) -> dict[str, pd.DataFrame]:
        """Fetch OHLCV for multiple symbols with 3-tier fallback."""
        results = {}
        for symbol in symbols:
            # Check cache first
            cached = self._get_cached(symbol, interval)
            if cached is not None:
                results[symbol] = cached
                continue

            # Try IB (Tier 1/2)
            df = self._fetch_ib_historical(symbol, interval, period)
            if df is not None and len(df) >= 60:
                results[symbol] = df
                self._cache_put(symbol, interval, df)
                continue

            # Fallback to Yahoo (Tier 3)
            df = self._fetch_yahoo(symbol, interval, period)
            if df is not None and len(df) >= 60:
                results[symbol] = df
                self._cache_put(symbol, interval, df)

        return results
```

### IB Rate Limit Handling

IB enforces "pacing violations" — max ~60 historical data requests per 10 minutes.
With 80+ symbols across 3 timeframes, naive requests would hit this immediately.

Strategy:
- **5-minute OHLCV cache**: Only refetch when cache expires (scan cycle = 5 min)
- **Batch by timeframe**: Group symbols by interval, fetch sequentially within group
- **Pacing tracker**: Count requests in sliding 10-min window, pause when approaching limit
- **Priority queue**: Fetch open-position symbols first (need fresh exit data), then scan symbols

```python
def _check_pacing(self) -> bool:
    """Check if we can make another IB request without pacing violation."""
    now = time.time()
    # Remove requests older than 10 minutes
    while self._pacing_window and self._pacing_window[0] < now - 600:
        self._pacing_window.popleft()
    return len(self._pacing_window) < 55  # Leave margin (limit ~60)
```

### Tier Detection Logic

IB doesn't have a "check subscription" API. Detection works by analyzing the response:

```python
def _fetch_ib_historical(self, symbol, interval, period) -> pd.DataFrame | None:
    contract = self._make_contract(symbol)
    try:
        bars = self._ib.reqHistoricalData(
            contract,
            endDateTime='',
            durationStr=self._period_to_ib_duration(period),
            barSizeSetting=self._interval_to_ib_bar(interval),
            whatToShow='TRADES',  # or 'MIDPOINT' for forex
            useRTH=False,
            timeout=15,
        )
        if not bars:
            self._record_tier(symbol, "YAHOO_FALLBACK", "empty response")
            return None

        # Check if data is delayed (IB sets marketDataType)
        is_delayed = getattr(bars[-1], 'barCount', 0) == 0  # heuristic
        tier = "IB_REALTIME" if not is_delayed else "IB_DELAYED"
        self._record_tier(symbol, tier)

        return self._bars_to_dataframe(bars)

    except Exception as e:
        self._record_tier(symbol, "YAHOO_FALLBACK", str(e))
        return None
```

### Metrics & Logging

Every scan cycle logs a summary:

```
[IB Data] Scan cycle #42:
  Tier 1 (Realtime): 45 symbols (avg 120ms)
  Tier 2 (Delayed):  12 symbols (avg 180ms)
  Tier 3 (Yahoo):    24 symbols (avg 350ms)
  Cache hits:        20 symbols
  Pacing remaining:  38/60 requests
  Errors: AAPL (timeout 15s), 9984.T (no subscription)
```

### Contract Mapping

IB uses different contract specs than Yahoo symbols. Need mapping:

| Yahoo Symbol | IB Contract | Exchange | Currency |
|-------------|-------------|----------|----------|
| `AAPL` | Stock("AAPL", "SMART", "USD") | SMART | USD |
| `HSBA.L` | Stock("HSBA", "LSE", "GBP") | LSE | GBP |
| `9984.T` | Stock("9984", "TSE", "JPY") | TSE | JPY |
| `BTC-USD` | Crypto("BTC", "PAXOS", "USD") | PAXOS | USD |
| `MES-FUT` | Future("MES", ..., "GLOBEX") | GLOBEX | USD |
| `EURUSD-FX` | Forex("EUR", "USD") | IDEALPRO | USD |
| `IBUS500-CFD` | CFD("IBUS500", "SMART", "USD") | SMART | USD |

This mapping already partially exists in `src/ib_live/entry_executor.py` for order placement.
Extract to shared utility: `src/ib_live/contract_mapper.py`.

### Files Modified/Created

| File | Action | LOC |
|------|--------|-----|
| `src/ib_live/ib_data_fetcher.py` | NEW | ~300 |
| `src/ib_live/contract_mapper.py` | NEW | ~120 |
| `src/ib_live/scanner.py` | MODIFY | ~30 (swap fetcher) |
| `ib_live_v4.py` | MODIFY | ~15 (init new fetcher) |
| `config.yaml` | ADD | ~10 (ib_data section) |

### Config

```yaml
ib_live_v4:
  data_source:
    prefer_ib: true              # Enable IB data fetcher (false = Yahoo only)
    cache_ttl_seconds: 300       # OHLCV cache duration
    ib_timeout_seconds: 15       # Per-request timeout
    pacing_limit: 55             # Max IB requests per 10 min (IB limit ~60)
    log_tier_stats: true         # Log per-symbol tier usage
```

---

## Block B: Crypto=0 + MET-FUT Reclassification

### Problem

1. EU IB accounts cannot trade spot crypto → paper trader still trades crypto → results diverge
2. MET-FUT (Micro Ether Futures) shares crypto pool → with max_crypto=0, MET-FUT blocked too

### Solution

1. **config.yaml**: Set `max_crypto: 0` permanently
2. **Reclassify MET-FUT**: Change `is_crypto_futures()` so MET-FUT counts against `max_futures` pool instead of `max_crypto`

### Changes

**config.yaml:**
```yaml
max_crypto: 0          # EU IB parity — no spot crypto
# MET-FUT now counts against max_futures (4), not max_crypto
```

**src/core/entry_filters.py** — Change position counting:
```python
# BEFORE: crypto futures share crypto pool
is_crypto_like = is_crypto(symbol) or is_crypto_futures(symbol)
if is_crypto_like and snapshot.num_crypto >= limits.max_crypto:
    return False, "Max crypto positions"

# AFTER: crypto futures share futures pool
if is_crypto(symbol) and not is_crypto_futures(symbol):
    if snapshot.num_crypto >= limits.max_crypto:
        return False, "Max crypto positions"
if is_crypto_futures(symbol):
    if snapshot.num_futures >= limits.max_futures:
        return False, "Max futures positions"
```

**src/paper_trading/scanner.py** — Same pool reclassification.

**src/core/types.py** — `PortfolioSnapshot.num_crypto` should exclude crypto futures.
`PortfolioSnapshot.num_futures` should include crypto futures.

**backtests/unified_engine.py** — Same reclassification in SimulationState counters.

### Impact

- Spot crypto (21 symbols): Never enters any portfolio
- MET-FUT: Enters under futures pool (max 4, alongside MES/MNQ/etc.)
- Paper and IB now have identical symbol universes
- CPCV/backtest automatically respect max_crypto=0

### Files Modified

| File | Change |
|------|--------|
| `config.yaml` | max_crypto: 0 |
| `src/core/entry_filters.py` | Reclassify crypto futures to futures pool |
| `src/paper_trading/scanner.py` | Same reclassification |
| `backtests/unified_engine.py` | Same reclassification in SimulationState |
| `src/core/types.py` | Update PortfolioSnapshot counter logic |
| `tests/test_entry_filters.py` | Update tests for new pool assignment |

---

## Block C: Portfolio Switching Validation

### Current State

Already works via CLI: `python ib_live_v4.py --portfolio HYBRID`

Portfolio dispatching in `scanner.py:can_enter()` correctly routes to
`can_enter_conservative/hybrid/smart/carver/max`.

### Additions

1. **Startup validation**: If state file has positions from portfolio X but
   user starts with portfolio Y, log warning:
   ```
   WARNING: 3 open positions from CARVER but starting with HYBRID.
   Exit rules will use HYBRID parameters. Use --portfolio CARVER to match.
   ```

2. **State file records portfolio**: Already stores `portfolio_name` in state.
   Just add the comparison check at startup.

### Files Modified

| File | Change |
|------|--------|
| `ib_live_v4.py` | ~10 LOC: startup portfolio mismatch warning |

---

## Block D: Dashboard HTML Improvements

### D1: AJAX Refresh (No Blink)

**Current**: `location.reload()` every 60s → full page regeneration, all DOM destroyed and rebuilt. Filters lost, charts re-rendered, visible blink.

**New Architecture**:

```
Server:
  GET /           → Full HTML page (initial load only)
  GET /api/data   → JSON with all dashboard data (AJAX endpoint)

Client JS:
  - Initial: full page load (GET /)
  - Every 60s: fetch('/api/data') → JSON
  - Diff DOM: update only changed elements
  - Filters preserved in localStorage
  - Charts update data without re-creating
```

**Server changes** (`serve_dashboard.py`):
```python
class DashboardHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            # Full HTML (initial load)
            data = collect_data()
            html = build_html(data)
            self._send_html(html)

        elif self.path == "/api/data":
            # JSON data (AJAX refresh)
            data = collect_data()
            json_data = json.dumps(data, default=str)
            self._send_json(json_data)
```

**Client JS changes**:
```javascript
// Replace location.reload() with AJAX
async function refreshData() {
    const resp = await fetch('/api/data');
    const data = await resp.json();
    updatePortfolioCards(data.portfolios);
    updatePositionsTable(data.all_positions);
    updateTradesTable(data.all_trades);
    updateSignalsTable(data.signals);
    updateEquityCurve(data.portfolios);
    updateCandlestickPrices(data);
    updateRiskCards(data.portfolios);
    restoreFilters();  // Re-apply from localStorage
}
setInterval(refreshData, 60000);
```

### D2: Persistent Filters

```javascript
// Save filter state on change
function filterTbl(tableId, colIdx, value) {
    // ... existing filter logic ...
    localStorage.setItem(`filter_${tableId}_${colIdx}`, value);
}

// Restore on page load and after AJAX refresh
function restoreFilters() {
    for (const key of Object.keys(localStorage)) {
        if (key.startsWith('filter_')) {
            const [_, tableId, colIdx] = key.split('_');
            const value = localStorage.getItem(key);
            const select = document.querySelector(
                `#${tableId} .filter-sel:nth-of-type(${parseInt(colIdx)+1})`
            );
            if (select) { select.value = value; filterTbl(tableId, colIdx, value); }
        }
    }
}
```

### D3: Candlestick Z-Order (Candles Foreground, TP/SL Background)

lightweight-charts doesn't have z-index on price lines. But we can control visual layering:

```javascript
// Create price lines BEFORE the candlestick series data
// This makes candles render on top visually
const stopLine = cs.createPriceLine({
    price: stop_loss,
    color: 'rgba(248, 81, 73, 0.4)',  // Semi-transparent (was 1.0)
    lineWidth: 1,
    lineStyle: 2,  // Dashed
    axisLabelVisible: true,
});

// Entry marker text rendered via setMarkers (always on top of candles)
// Portfolio labels: use series markers with text property
```

Alternative approach: Use **two series** — a LineSeries for TP/SL (renders behind)
and CandlestickSeries (renders on top by order of creation).

### D4: PnL Below Portfolio Filter Buttons

Current buttons: `[CON] [HYB] [SMART] [CARVER] [MAX]`

New: Each button shows PnL underneath:
```html
<button class="pf-btn" data-pf="conservative">
    <span class="pf-name">CON</span>
    <span class="pf-pnl positive">+$234</span>
</button>
```

CSS:
```css
.pf-btn { display: flex; flex-direction: column; align-items: center; gap: 2px; }
.pf-pnl { font-size: 0.65rem; font-variant-numeric: tabular-nums; }
.pf-pnl.positive { color: var(--green); }
.pf-pnl.negative { color: var(--red); }
```

### D5: Manual Refresh Button

Add a "Refresh Now" button next to the pause button:
```html
<button class="refresh-btn" onclick="refreshData()" title="Refresh now">&#8635;</button>
```

### Files Modified

| File | Change | LOC |
|------|--------|-----|
| `scripts/serve_dashboard.py` | `/api/data` endpoint + AJAX JS + all D1-D5 changes | ~200 |

---

## Block E: Delete Streamlit Dashboard

### Files to Delete

| File | LOC | Reason |
|------|-----|--------|
| `dashboard_app.py` | ~800 | Unused, only HTML dashboard (8050) in use |
| `src/dashboard/data_loader.py` | ~860 | Only used by Streamlit dashboard |
| `src/dashboard/__init__.py` | ~5 | Package file for deleted module |

### Files to Update

| File | Change |
|------|--------|
| `DASHBOARD_README.md` | Remove Streamlit references, update to HTML-only |
| `CLAUDE.md` | Remove `streamlit run dashboard_app.py` from Quick Commands |
| `pyproject.toml` | Remove `[dashboard]` optional dep group (streamlit, plotly) |
| `requirements.txt` | Remove streamlit, plotly if only used by dashboard |

### Verification

- `src/dashboard/data_loader.py` is imported ONLY by `dashboard_app.py` (confirmed by grep)
- HTML dashboard uses its own `collect_data()` in `serve_dashboard.py`
- No telegram or paper_trader code imports from `src/dashboard/`

---

## Implementation Order

```
Phase 1 (Independent, can parallelize):
  B: Crypto=0 + MET-FUT reclassification    [S, ~2h]
  C: Portfolio switching validation           [S, ~30min]
  E: Delete Streamlit dashboard               [S, ~1h]

Phase 2 (After Phase 1):
  D: Dashboard AJAX + UX improvements        [M, ~4h]

Phase 3 (After Phase 2 — needs running IB):
  A: IB Signal Data 3-tier fallback          [L, ~6h]
```

Rationale:
- Phase 1 items are independent, low-risk, high-value (parity fix)
- Phase 2 dashboard needs testing but no IB dependency
- Phase 3 IB data fetcher is the largest item and needs live IB connection for testing

---

## Success Criteria

1. **Block A**: IB Live logs show Tier 1/2 usage for >50% of symbols. Yahoo fallback works for the rest. No pacing violations.
2. **Block B**: `pytest tests/ -x` passes. Paper trader produces 0 crypto entries. MET-FUT enters under futures pool.
3. **Block C**: Starting with `--portfolio HYBRID` when CARVER positions exist shows warning.
4. **Block D**: Dashboard refreshes without blink. Filters persist across refreshes. PnL visible on portfolio buttons.
5. **Block E**: `dashboard_app.py` deleted. No import errors. HTML dashboard still works.
