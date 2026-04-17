# Project Improvements Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Achieve IB/paper parity (crypto=0, MET-FUT reclassification), add IB 3-tier data fallback, modernize dashboard with AJAX refresh, delete Streamlit dashboard.

**Architecture:** 3 phases — Phase 1 (B+C+E) fixes parity and cleans up dead code in parallel. Phase 2 (D) modernizes the HTML dashboard with AJAX. Phase 3 (A) adds the IB historical data fetcher with 3-tier fallback.

**Tech Stack:** Python 3.11, ib_insync, lightweight-charts (JS), vanilla JS (fetch API), config.yaml

---

## Phase 1: Parity & Cleanup (B + C + E — parallel)

---

### Task 1: Block B — Set max_crypto=0 in config.yaml

**Files:**
- Modify: `config.yaml:12`
- Modify: `src/config/dataclasses.py` (PositionConfig.max_crypto default)
- Modify: `src/core/trading_config.py` (_from_raw_dict max_crypto)
- Modify: `tests/test_config_parity.py` (update expected value)
- Modify: `tests/test_core_trading_config.py` (update expected value)

**Step 1: Change config.yaml**

```yaml
# Line 12 — change from:
  max_crypto: 1
# to:
  max_crypto: 0              # EU IB parity — no spot crypto
```

**Step 2: Update dataclass default in `src/config/dataclasses.py`**

Find the `PositionConfig` class, change `max_crypto` default from `1` to `0`.

**Step 3: Update trading_config.py**

In `TradingConfig._from_raw_dict()`, find where `max_crypto` is read and ensure the fallback default is `0`.

**Step 4: Update test expected values**

In `tests/test_config_parity.py` and `tests/test_core_trading_config.py`, change any assertion that expects `max_crypto == 1` to `max_crypto == 0`.

**Step 5: Run tests**

Run: `pytest tests/test_config_parity.py tests/test_core_trading_config.py -v`
Expected: All PASS

**Step 6: Commit**

```bash
git add config.yaml src/config/dataclasses.py src/core/trading_config.py tests/test_config_parity.py tests/test_core_trading_config.py
git commit -m "feat: set max_crypto=0 for EU IB parity (no spot crypto)"
```

---

### Task 2: Block B — Reclassify MET-FUT from crypto pool to futures pool

**Files:**
- Modify: `src/core/entry_filters.py:150-159` (check_position_limits)
- Modify: `src/core/entry_filters.py:419,515,659,823,947` (can_enter_* functions, `is_c` variable)
- Modify: `backtests/unified_engine.py:174-189` (_update_counters_for_open)
- Modify: `backtests/unified_engine.py:198-213` (_update_counters_for_close)
- Modify: `src/paper_trading/scanner.py:984-987` (_build_portfolio_flags)
- Test: `tests/test_entry_filters.py`

**Step 1: Write failing test**

Add to `tests/test_entry_filters.py`:

```python
def test_crypto_futures_uses_futures_pool():
    """MET-FUT should count against futures pool, not crypto pool."""
    from src.core.entry_filters import check_position_limits
    from src.core.types import PortfolioSnapshot

    # Snapshot: 0 crypto, 3 futures (approaching max_futures=4)
    snapshot = PortfolioSnapshot(
        name="CARVER", equity=10000, cash=5000,
        num_positions=3, num_crypto=0, num_futures=3,
    )
    config = TradingConfig.from_overrides()

    # MET-FUT should check futures pool (3 < 4 = OK), NOT crypto pool (0 < 0 = blocked)
    ok, reason = check_position_limits("MET-FUT", snapshot, config)
    assert ok, f"MET-FUT should be allowed in futures pool, got: {reason}"


def test_crypto_futures_blocked_when_futures_full():
    """MET-FUT blocked when futures pool is full (4/4)."""
    from src.core.entry_filters import check_position_limits
    from src.core.types import PortfolioSnapshot

    snapshot = PortfolioSnapshot(
        name="CARVER", equity=10000, cash=5000,
        num_positions=4, num_crypto=0, num_futures=4,
    )
    config = TradingConfig.from_overrides()

    ok, reason = check_position_limits("MET-FUT", snapshot, config)
    assert not ok, "MET-FUT should be blocked when futures pool full"


def test_spot_crypto_blocked_with_max_zero():
    """Spot crypto (BTC-USD) blocked when max_crypto=0."""
    from src.core.entry_filters import check_position_limits
    from src.core.types import PortfolioSnapshot

    snapshot = PortfolioSnapshot(
        name="CARVER", equity=10000, cash=5000,
        num_positions=0, num_crypto=0,
    )
    config = TradingConfig.from_overrides()  # max_crypto=0 from config

    ok, reason = check_position_limits("BTC-USD", snapshot, config)
    assert not ok, "Spot crypto should be blocked with max_crypto=0"
```

**Step 2: Run test to verify failure**

Run: `pytest tests/test_entry_filters.py::test_crypto_futures_uses_futures_pool -v`
Expected: FAIL (MET-FUT currently counts against crypto pool which is 0)

**Step 3: Fix `check_position_limits` in `src/core/entry_filters.py`**

Change lines 150-159 from:
```python
    is_crypto_like = is_crypto(symbol) or is_crypto_futures(symbol)
    if is_crypto_like and snapshot.num_crypto >= limits.max_crypto:
        return False, "Max crypto positions"

    if is_futures(symbol) and not is_crypto_futures(symbol):
        if snapshot.num_futures >= limits.max_futures:
```

To:
```python
    # Spot crypto: check crypto pool
    if is_crypto(symbol) and not is_crypto_futures(symbol):
        if snapshot.num_crypto >= limits.max_crypto:
            return False, "Max crypto positions"

    # ALL futures (including crypto futures like MET-FUT): check futures pool
    if is_futures(symbol) or is_crypto_futures(symbol):
        if snapshot.num_futures >= limits.max_futures:
```

**Step 4: Fix `is_c` variable in ALL `can_enter_*` functions**

At lines 419, 515, 659, 823, 947 — change:
```python
is_c = is_crypto(symbol) or is_crypto_futures(symbol)
```
To:
```python
is_c = is_crypto(symbol) and not is_crypto_futures(symbol)
```

This ensures crypto futures use stock/futures trading rules (ER thresholds, time exits)
but count against the futures position pool.

**Step 5: Fix unified_engine.py counters**

In `_update_counters_for_open()` (lines 174-189), change:
```python
        if is_crypto(symbol) or is_crypto_futures(symbol):
            self.num_crypto += 1
        elif is_futures(symbol) and not is_crypto_futures(symbol):
            self.num_futures += 1
```
To:
```python
        if is_crypto(symbol) and not is_crypto_futures(symbol):
            self.num_crypto += 1
        elif is_futures(symbol) or is_crypto_futures(symbol):
            self.num_futures += 1
```

Same pattern in `_update_counters_for_close()` (lines 198-213).

**Step 6: Fix paper_trading/scanner.py**

At line 984, check `is_crypto_sym and not is_crypto_futures(sym)`:
```python
elif is_crypto_sym and not is_crypto_futures(sym) and snapshot.num_crypto >= limits.max_crypto:
    reason = "Max crypto positions"
```

Add after CFD check:
```python
elif is_crypto_futures(sym) and snapshot.num_futures >= limits.max_futures:
    reason = "Max futures positions"
```

**Step 7: Run all tests**

Run: `pytest tests/test_entry_filters.py -v`
Expected: All PASS including 3 new tests

Run: `pytest tests/ -x -q`
Expected: All PASS

**Step 8: Commit**

```bash
git add src/core/entry_filters.py backtests/unified_engine.py src/paper_trading/scanner.py tests/test_entry_filters.py
git commit -m "feat: reclassify MET-FUT from crypto pool to futures pool"
```

---

### Task 3: Block C — Portfolio switching startup validation

**Files:**
- Modify: `ib_live_v4.py` (~line 200, after state load)

**Step 1: Find state loading point**

In `ib_live_v4.py`, find where `load_state_file()` is called and where `self.portfolio_name` is set. Add validation after both are available.

**Step 2: Add portfolio mismatch warning**

After state is loaded, add:
```python
# Check for portfolio mismatch with existing positions
if self._positions:
    existing_portfolios = {
        pos.portfolio for pos in self._positions.values()
        if hasattr(pos, 'portfolio') and pos.portfolio
    }
    if existing_portfolios and self.portfolio_name not in existing_portfolios:
        _log.warning(
            "PORTFOLIO MISMATCH: %d open positions from %s but starting with %s. "
            "Exit rules will use %s parameters. Use --portfolio %s to match.",
            len(self._positions),
            "/".join(existing_portfolios),
            self.portfolio_name,
            self.portfolio_name,
            next(iter(existing_portfolios)),
        )
```

**Step 3: Verify by code review**

No automated test needed — this is a startup warning only. Verify by reading the code.

**Step 4: Commit**

```bash
git add ib_live_v4.py
git commit -m "feat: add portfolio mismatch warning at IB Live startup"
```

---

### Task 4: Block E — Delete Streamlit dashboard

**Files:**
- Delete: `dashboard_app.py` (895 LOC)
- Delete: `src/dashboard/data_loader.py` (796 LOC)
- Delete: `src/dashboard/__init__.py` (5 LOC)
- Delete: `tests/test_dashboard.py` (576 LOC)
- Modify: `DASHBOARD_README.md` (remove Streamlit references)
- Modify: `CLAUDE.md` (remove `streamlit run dashboard_app.py`)
- Modify: `pyproject.toml` (remove `[dashboard]` optional deps)

**Step 1: Verify no other imports**

Run:
```bash
grep -r "from src.dashboard" --include="*.py" | grep -v test_dashboard | grep -v dashboard_app
grep -r "import.*data_loader" --include="*.py" | grep -v test_dashboard | grep -v dashboard_app
```
Expected: No results (only dashboard_app.py and test_dashboard.py import it)

**Step 2: Delete files**

```bash
rm dashboard_app.py
rm src/dashboard/data_loader.py
rm src/dashboard/__init__.py
rm tests/test_dashboard.py
rmdir src/dashboard  # Remove empty directory
```

**Step 3: Update DASHBOARD_README.md**

Remove all Streamlit sections. Keep only HTML dashboard (port 8050) instructions.
Remove references to `streamlit run dashboard_app.py`, port 8501, `st_autorefresh`.

**Step 4: Update CLAUDE.md**

Remove these lines from Quick Commands:
```
streamlit run dashboard_app.py                 # Streamlit dashboard (http://localhost:8501)
```

Remove from Key Files table:
```
| `dashboard_app.py` | Real-time web dashboard (Streamlit) |
```

**Step 5: Update pyproject.toml**

Remove the `[dashboard]` optional dependency group:
```toml
# DELETE these lines:
dashboard = [
    "streamlit>=1.30.0",
    "plotly>=5.18.0",
    "streamlit-autorefresh>=0.0.1",
]
```

**Step 6: Run tests to verify nothing broke**

Run: `pytest tests/ -x -q`
Expected: All PASS (test_dashboard.py deleted, no other impact)

**Step 7: Commit**

```bash
git add -A  # Stages deletions + modifications
git commit -m "chore: delete Streamlit dashboard — HTML dashboard (port 8050) is the only dashboard"
```

---

## Phase 2: Dashboard AJAX + UX (Block D)

---

### Task 5: Block D1 — Add `/api/data` JSON endpoint to server

**Files:**
- Modify: `scripts/serve_dashboard.py` (DashboardHandler.do_GET, lines 1510-1528)

**Step 1: Add JSON endpoint**

In `DashboardHandler.do_GET()`, add `/api/data` handler:

```python
def do_GET(self):
    if self.path == "/" or self.path == "/index.html":
        try:
            data = collect_data()
            html_content = build_html(data)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.end_headers()
            self.wfile.write(html_content.encode("utf-8"))
        except Exception as e:
            self.send_response(500)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(f"Error generating dashboard: {e}".encode())

    elif self.path == "/api/data":
        try:
            data = collect_data()
            # Convert datetime objects to strings for JSON serialization
            json_bytes = json.dumps(data, default=str).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(json_bytes)
        except Exception as e:
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(e)}).encode())

    else:
        self.send_response(404)
        self.end_headers()
```

Also add `import json` at top if not already imported.

**Step 2: Verify endpoint works**

Start server: `python scripts/serve_dashboard.py`
Test: `curl http://localhost:8050/api/data | python -m json.tool | head -20`
Expected: Valid JSON with portfolios, positions, trades, signals keys

**Step 3: Commit**

```bash
git add scripts/serve_dashboard.py
git commit -m "feat: add /api/data JSON endpoint for AJAX dashboard refresh"
```

---

### Task 6: Block D1 — Replace location.reload() with AJAX fetch

**Files:**
- Modify: `scripts/serve_dashboard.py` (JS in `_scripts()` function, lines ~1478-1485)

**Step 1: Replace the auto-refresh JS**

Find the current refresh code (lines 1478-1485):
```javascript
let refreshSecs=60,refreshPaused=false;
const cdEl=document.getElementById('refresh-cd'),btnEl=document.getElementById('refresh-btn');
setInterval(()=>{if(refreshPaused)return;refreshSecs--;if(cdEl)cdEl.textContent=refreshSecs+'s';
if(refreshSecs<=0)location.reload()},1000);
function toggleRefresh(){refreshPaused=!refreshPaused;
if(btnEl)btnEl.innerHTML=refreshPaused?'&#9654;':'&#10074;&#10074;';
if(cdEl)cdEl.textContent=refreshPaused?'paused':refreshSecs+'s'}
```

Replace with:
```javascript
let refreshSecs=60,refreshPaused=false,refreshing=false;
const cdEl=document.getElementById('refresh-cd'),
      btnEl=document.getElementById('refresh-btn'),
      manualBtn=document.getElementById('refresh-manual');

async function refreshData(){
  if(refreshing)return;
  refreshing=true;
  try{
    const r=await fetch('/api/data');
    if(!r.ok)throw new Error(r.statusText);
    const d=await r.json();
    updatePortfolioCards(d);
    updatePositionsTable(d);
    updateTradesTable(d);
    updateSignalsTable(d);
    updateRiskSection(d);
    updateHeatmap(d);
    updateTimestamp(d);
    restoreFilters();
  }catch(e){console.error('Refresh failed:',e)}
  finally{refreshing=false;refreshSecs=60}
}

setInterval(()=>{
  if(refreshPaused)return;
  refreshSecs--;
  if(cdEl)cdEl.textContent=refreshSecs+'s';
  if(refreshSecs<=0)refreshData();
},1000);

function toggleRefresh(){
  refreshPaused=!refreshPaused;
  if(btnEl)btnEl.innerHTML=refreshPaused?'&#9654;':'&#10074;&#10074;';
  if(cdEl)cdEl.textContent=refreshPaused?'paused':refreshSecs+'s';
}
if(manualBtn)manualBtn.onclick=()=>{refreshData();refreshSecs=60};
```

**Step 2: Add DOM update functions**

Add JS functions that update each section by replacing innerHTML of container elements. Each section of the dashboard needs an `id` attribute on its container for targeted updates.

The key update functions:
- `updatePortfolioCards(data)` — rebuild portfolio card HTML from JSON
- `updatePositionsTable(data)` — rebuild positions table tbody
- `updateTradesTable(data)` — rebuild trades table tbody
- `updateSignalsTable(data)` — rebuild signals table
- `updateRiskSection(data)` — rebuild risk cards
- `updateHeatmap(data)` — rebuild heatmap (or skip — expensive)
- `updateTimestamp(data)` — update the "Generated at" footer text

Each function should:
1. Find the container element by `id`
2. Generate new HTML from the JSON data
3. Set `innerHTML` to new HTML

**Important**: The equity curve chart (Chart.js) and candlestick chart (lightweight-charts) should NOT be rebuilt on each refresh — only update their data. This prevents chart flicker. For initial implementation, skip chart updates during AJAX refresh (they update on full page load only). Can enhance later.

**Step 3: Add `id` attributes to HTML section containers**

In the `build_html()` function, ensure each section's wrapping `<div>` has an `id`:
- `id="pf-cards"` on portfolio cards container
- `id="pos-tbl"` on positions table (likely already exists)
- `id="trades-tbl"` on trades table
- `id="signals-section"` on signals section
- `id="risk-section"` on risk section
- `id="heatmap-section"` on heatmap
- `id="footer-ts"` on timestamp span

**Step 4: Add manual refresh button to header**

In the header HTML (line ~724), add a manual refresh button:
```html
<button class="refresh-btn" id="refresh-manual" title="Refresh now">&#8635;</button>
```

**Step 5: Test AJAX refresh**

1. Open `http://localhost:8050` in browser
2. Wait 60s — page should update without blink
3. Check browser console for errors
4. Verify positions/trades tables update with new data

**Step 6: Commit**

```bash
git add scripts/serve_dashboard.py
git commit -m "feat: AJAX auto-refresh — no page blink, 60s interval + manual button"
```

---

### Task 7: Block D2 — Persistent filters via localStorage

**Files:**
- Modify: `scripts/serve_dashboard.py` (JS filter functions)

**Step 1: Modify filterTbl to save state**

Find the existing `filterTbl()` function in `_scripts()`. Add localStorage save:
```javascript
function filterTbl(tblId,colIdx,val){
  // ... existing row-hiding logic ...
  localStorage.setItem('f_'+tblId+'_'+colIdx, val);
}
```

**Step 2: Add restoreFilters function**

```javascript
function restoreFilters(){
  document.querySelectorAll('.filter-sel').forEach(sel=>{
    const tbl=sel.closest('table')||sel.closest('.section');
    if(!tbl)return;
    const tblId=tbl.id;
    const idx=[...sel.parentElement.querySelectorAll('.filter-sel')].indexOf(sel);
    const saved=localStorage.getItem('f_'+tblId+'_'+idx);
    if(saved){sel.value=saved;filterTbl(tblId,idx,saved)}
  });
}
```

**Step 3: Call restoreFilters on page load**

Add at end of `_scripts()`:
```javascript
document.addEventListener('DOMContentLoaded', restoreFilters);
```

**Step 4: Test filter persistence**

1. Open dashboard, set a portfolio filter on positions table
2. Press F5 (full reload) — filter should be restored
3. Wait for AJAX refresh — filter should persist

**Step 5: Commit**

```bash
git add scripts/serve_dashboard.py
git commit -m "feat: persistent dashboard filters via localStorage"
```

---

### Task 8: Block D3 — Candlestick z-order (candles foreground, TP/SL background)

**Files:**
- Modify: `scripts/serve_dashboard.py` (candlestick chart JS in `_candlestick_section`)

**Step 1: Find the price line creation code**

In the candlestick JS section, find where `createPriceLine` is called for stop/target/entry.

**Step 2: Make TP/SL lines semi-transparent**

Change line colors to use `rgba()` with lower alpha:
```javascript
// Stop loss — semi-transparent red
cs.createPriceLine({price:sl, color:'rgba(248,81,73,0.35)', lineWidth:1, lineStyle:2});
// Target — semi-transparent green
cs.createPriceLine({price:tp, color:'rgba(63,185,80,0.35)', lineWidth:1, lineStyle:2});
// Trailing stop — semi-transparent orange
cs.createPriceLine({price:trail, color:'rgba(210,153,34,0.35)', lineWidth:1, lineStyle:1});
// Entry — keep solid but thin
cs.createPriceLine({price:entry, color:pfColor, lineWidth:1, lineStyle:0});
```

The candlestick series itself renders with full opacity (default), so it naturally appears "in front" of the semi-transparent lines.

**Step 3: Ensure markers (portfolio text) stay on top**

`setMarkers()` already renders on top of all series. No change needed — markers with portfolio names (CON, HYB, etc.) are already foreground.

**Step 4: Test visually**

Open dashboard with open positions. Verify:
- Candle bodies are clearly visible over TP/SL lines
- Portfolio entry arrows and text are prominent
- TP/SL/trailing lines visible but not dominant

**Step 5: Commit**

```bash
git add scripts/serve_dashboard.py
git commit -m "feat: candlestick z-order — candles foreground, TP/SL semi-transparent"
```

---

### Task 9: Block D4 — PnL below portfolio filter buttons

**Files:**
- Modify: `scripts/serve_dashboard.py` (candlestick section — portfolio buttons HTML + CSS)

**Step 1: Find portfolio filter buttons**

In `_candlestick_section()`, find the portfolio toggle buttons (CON, HYB, SMART, CARVER, MAX).

**Step 2: Add PnL to button HTML**

Modify button generation to include PnL beneath each label:
```python
# In Python HTML generation:
for pf_name, pf_data in portfolios.items():
    pnl = pf_data.get("total_pnl", 0)
    pnl_class = "positive" if pnl >= 0 else "negative"
    pnl_str = f"+${pnl:,.0f}" if pnl >= 0 else f"-${abs(pnl):,.0f}"
    short_name = {"conservative":"CON","hybrid":"HYB","smart":"SMART","carver":"CARVER","max":"MAX"}[pf_name.lower()]
    html += f'''<button class="pf-btn" data-pf="{pf_name.lower()}" onclick="togglePf(this)">
        <span class="pf-name">{short_name}</span>
        <span class="pf-pnl {pnl_class}">{pnl_str}</span>
    </button>'''
```

**Step 3: Add CSS**

```css
.pf-btn{display:flex;flex-direction:column;align-items:center;gap:1px;padding:4px 10px}
.pf-pnl{font-size:.6rem;font-variant-numeric:tabular-nums;opacity:.85}
.pf-pnl.positive{color:var(--green,#3fb950)}
.pf-pnl.negative{color:var(--red,#f85149)}
```

**Step 4: Test**

Open dashboard with trades. Verify each portfolio button shows PnL underneath.

**Step 5: Commit**

```bash
git add scripts/serve_dashboard.py
git commit -m "feat: show PnL below each portfolio filter button in candlestick chart"
```

---

## Phase 3: IB Signal Data (Block A)

---

### Task 10: Block A — Extract contract mapper to shared module

**Files:**
- Create: `src/ib_live/contract_mapper.py`
- Modify: `src/ib_live/helpers.py:259` (use new mapper)
- Test: Verify existing tests still pass

**Step 1: Create `src/ib_live/contract_mapper.py`**

Extract the Yahoo→IB contract creation logic that currently lives in
`src/ibkr/symbol_router.py:create_ib_contract()`. The new module provides:

```python
"""Yahoo symbol → IB contract mapping for historical data requests.

Reuses src.ibkr.symbol_router.create_ib_contract() for qualified contracts
(order placement) and adds unqualified contract creation for historical
data requests (reqHistoricalData doesn't need qualification).
"""
from __future__ import annotations

from src.core.symbol_classifier import (
    is_cfd_index,
    is_crypto,
    is_crypto_futures,
    is_forex,
    is_futures,
)
from src.core.futures_registry import FUTURES_SPECS, CFD_SPECS


def make_historical_contract(symbol: str) -> object | None:
    """Create an unqualified IB contract for reqHistoricalData.

    Unlike order placement, historical data requests don't require
    contract qualification (qualifyContracts). We build the minimal
    Contract object that IB can resolve.

    Returns None if symbol type is unrecognized.
    """
    try:
        from ib_insync import Stock, Crypto, Future, Forex, CFD
    except ImportError:
        return None

    sym_upper = symbol.upper()

    # Forex: EURUSD-FX → Forex("EUR", "USD")
    if is_forex(symbol):
        base = sym_upper.replace("-FX", "")
        return Forex(pair=base[:3] + base[3:])  # e.g., "EURUSD"

    # Spot crypto: BTC-USD → Crypto("BTC", "PAXOS", "USD")
    if is_crypto(symbol) and not is_crypto_futures(symbol):
        ticker = sym_upper.split("-")[0]
        return Crypto(ticker, "PAXOS", "USD")

    # Crypto futures + regular futures
    if is_futures(symbol) or is_crypto_futures(symbol):
        base = sym_upper.replace("-FUT", "")
        spec = FUTURES_SPECS.get(base)
        if spec:
            return Future(
                symbol=spec.ib_symbol,
                exchange=spec.exchange,
                currency=spec.currency,
            )
        return None

    # CFD indices: IBUS500-CFD → CFD("IBUS500", "SMART", "USD")
    if is_cfd_index(symbol):
        base = sym_upper.replace("-CFD", "")
        spec = CFD_SPECS.get(base)
        if spec:
            return CFD(base, "SMART", spec.currency)
        return None

    # Stocks: handle international suffixes (.L, .T, .MI, etc.)
    if "." in symbol:
        # International stock: e.g., "HSBA.L" → Stock("HSBA", "LSE", "GBP")
        parts = symbol.split(".")
        ticker = parts[0]
        suffix = parts[1].upper()
        exchange_map = {
            "L": ("LSE", "GBP"), "DE": ("IBIS", "EUR"),
            "PA": ("SBF", "EUR"), "MI": ("BVME", "EUR"),
            "MC": ("BM", "EUR"), "AS": ("AEB", "EUR"),
            "T": ("TSE", "JPY"), "HK": ("SEHK", "HKD"),
            "SI": ("SGX", "SGD"), "NS": ("NSE", "INR"),
            "SW": ("EBS", "CHF"), "LS": ("BVL", "EUR"),
            "OL": ("OSE", "NOK"), "HE": ("HEX", "EUR"),
            "AT": ("ATH", "EUR"), "AX": ("ASX", "AUD"),
        }
        if suffix in exchange_map:
            exchange, currency = exchange_map[suffix]
            return Stock(ticker, exchange, currency)

    # US stock
    return Stock(symbol, "SMART", "USD")


def what_to_show(symbol: str) -> str:
    """Return the appropriate 'whatToShow' parameter for reqHistoricalData."""
    if is_forex(symbol):
        return "MIDPOINT"
    if is_crypto(symbol) and not is_crypto_futures(symbol):
        return "TRADES"  # AGGTRADES for crypto on some exchanges
    return "TRADES"
```

**Step 2: Run existing tests**

Run: `pytest tests/ -x -q`
Expected: All PASS (new module not yet imported anywhere)

**Step 3: Commit**

```bash
git add src/ib_live/contract_mapper.py
git commit -m "feat: add contract_mapper.py — Yahoo symbol → IB contract for historical data"
```

---

### Task 11: Block A — Create IBDataFetcher with 3-tier fallback

**Files:**
- Create: `src/ib_live/ib_data_fetcher.py` (~300 LOC)
- Modify: `config.yaml` (add ib_data_source section)

**Step 1: Create `src/ib_live/ib_data_fetcher.py`**

```python
"""3-tier OHLCV data fetcher: IB Realtime → IB Delayed → Yahoo.

Usage:
    fetcher = IBDataFetcher(ib_connector, yahoo_fetcher, logger)
    ohlcv = fetcher.fetch_batch(["AAPL", "9984.T"], "1h", "60d")
    # Returns dict[symbol, DataFrame] with OHLCV columns
"""
from __future__ import annotations

import logging
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from src.ib_live.contract_mapper import make_historical_contract, what_to_show

logger = logging.getLogger(__name__)


@dataclass
class TierStats:
    """Per-symbol data tier tracking."""
    symbol: str
    tier: str = "UNKNOWN"  # IB_REALTIME, IB_DELAYED, YAHOO_FALLBACK
    latency_ms: float = 0.0
    error: str = ""
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class CacheEntry:
    """Cached OHLCV DataFrame with expiry."""
    df: pd.DataFrame
    timestamp: float  # time.time() when cached
    tier: str = "UNKNOWN"


class IBDataFetcher:
    """3-tier OHLCV fetcher: IB Realtime → IB Delayed → Yahoo."""

    # IB duration string mapping
    _DURATION_MAP = {"5d": "5 D", "30d": "30 D", "60d": "60 D", "90d": "90 D", "180d": "180 D"}
    # IB bar size mapping
    _BAR_MAP = {"5m": "5 mins", "15m": "15 mins", "1h": "1 hour", "4h": "4 hours", "1d": "1 day"}

    def __init__(
        self,
        ib_connection: Any | None,  # ib_insync IB() instance or None
        yahoo_fetcher: Any,  # Existing HybridFetcher with fetch_batch()
        log: logging.Logger | None = None,
        cache_ttl: int = 300,
        pacing_limit: int = 55,
        ib_timeout: int = 15,
        prefer_ib: bool = True,
    ):
        self._ib = ib_connection
        self._yahoo = yahoo_fetcher
        self._log = log or logger
        self._cache: dict[tuple[str, str], CacheEntry] = {}
        self._cache_ttl = cache_ttl
        self._pacing_limit = pacing_limit
        self._ib_timeout = ib_timeout
        self._prefer_ib = prefer_ib
        self._pacing_window: deque[float] = deque()
        self._tier_stats: dict[str, TierStats] = {}
        self._cycle_count = 0

    def fetch_batch(
        self,
        symbols: list[str],
        interval: str = "1h",
        period: str = "60d",
    ) -> dict[str, pd.DataFrame]:
        """Fetch OHLCV for multiple symbols with 3-tier fallback.

        Priority: cache → IB (realtime/delayed) → Yahoo.
        """
        self._cycle_count += 1
        results: dict[str, pd.DataFrame] = {}
        ib_needed: list[str] = []
        yahoo_needed: list[str] = []

        now = time.time()

        # Phase 1: Check cache
        for sym in symbols:
            entry = self._cache.get((sym, interval))
            if entry and (now - entry.timestamp) < self._cache_ttl:
                results[sym] = entry.df
                self._record_tier(sym, f"CACHE({entry.tier})", 0)
            elif self._prefer_ib and self._ib:
                ib_needed.append(sym)
            else:
                yahoo_needed.append(sym)

        # Phase 2: Fetch from IB (with pacing)
        for sym in ib_needed:
            if not self._check_pacing():
                self._log.debug("IB pacing limit reached, falling back to Yahoo for %s", sym)
                yahoo_needed.append(sym)
                continue

            t0 = time.time()
            df = self._fetch_ib_historical(sym, interval, period)
            latency = (time.time() - t0) * 1000

            if df is not None and len(df) >= 60:
                results[sym] = df
                self._cache[(sym, interval)] = CacheEntry(
                    df=df, timestamp=time.time(),
                    tier=self._tier_stats.get(sym, TierStats(sym)).tier,
                )
            else:
                yahoo_needed.append(sym)
                self._record_tier(sym, "YAHOO_FALLBACK", latency,
                                  self._tier_stats.get(sym, TierStats(sym)).error or "IB insufficient data")

        # Phase 3: Fetch from Yahoo (fallback)
        if yahoo_needed:
            try:
                yahoo_results = self._yahoo.fetch_batch(yahoo_needed, interval=interval, period=period)
                for sym, df in yahoo_results.items():
                    if df is not None and len(df) >= 60:
                        results[sym] = df
                        self._cache[(sym, interval)] = CacheEntry(
                            df=df, timestamp=time.time(), tier="YAHOO_FALLBACK",
                        )
                        if sym not in self._tier_stats:
                            self._record_tier(sym, "YAHOO_FALLBACK", 0)
            except Exception as e:
                self._log.error("Yahoo batch fetch failed: %s", e)

        # Log cycle summary
        self._log_cycle_summary(len(symbols), len(results))

        return results

    def _fetch_ib_historical(
        self, symbol: str, interval: str, period: str
    ) -> pd.DataFrame | None:
        """Fetch historical bars from IB for one symbol."""
        if not self._ib:
            return None

        contract = make_historical_contract(symbol)
        if contract is None:
            self._record_tier(symbol, "YAHOO_FALLBACK", 0, "no contract mapping")
            return None

        duration = self._DURATION_MAP.get(period, "60 D")
        bar_size = self._BAR_MAP.get(interval, "1 hour")
        wts = what_to_show(symbol)

        try:
            self._pacing_window.append(time.time())
            bars = self._ib.reqHistoricalData(
                contract,
                endDateTime="",
                durationStr=duration,
                barSizeSetting=bar_size,
                whatToShow=wts,
                useRTH=False,
                timeout=self._ib_timeout,
            )

            if not bars:
                self._record_tier(symbol, "YAHOO_FALLBACK", 0, "empty IB response")
                return None

            # Determine tier (realtime vs delayed)
            # IB returns delayed data when no realtime subscription
            tier = "IB_REALTIME"  # Assume realtime unless we detect otherwise
            if hasattr(self._ib, 'wrapper') and hasattr(self._ib.wrapper, 'marketDataType'):
                mdt = getattr(self._ib.wrapper, '_marketDataType', 1)
                if mdt in (3, 4):  # 3=delayed, 4=delayed-frozen
                    tier = "IB_DELAYED"

            self._record_tier(symbol, tier, 0)
            return self._bars_to_df(bars)

        except Exception as e:
            error_msg = str(e)
            self._record_tier(symbol, "YAHOO_FALLBACK", 0, error_msg)
            self._log.debug("IB historical failed for %s: %s", symbol, error_msg)
            return None

    def _bars_to_df(self, bars: list) -> pd.DataFrame:
        """Convert IB BarData list to pandas DataFrame matching Yahoo format."""
        data = []
        for bar in bars:
            data.append({
                "open": float(bar.open),
                "high": float(bar.high),
                "low": float(bar.low),
                "close": float(bar.close),
                "volume": int(bar.volume) if bar.volume > 0 else 0,
            })
        df = pd.DataFrame(data)
        # Add timestamp index matching Yahoo format
        timestamps = [bar.date for bar in bars]
        df.index = pd.DatetimeIndex(timestamps)
        df.index.name = "Date"
        return df

    def _check_pacing(self) -> bool:
        """Check if we can make another IB request without pacing violation."""
        now = time.time()
        while self._pacing_window and self._pacing_window[0] < now - 600:
            self._pacing_window.popleft()
        return len(self._pacing_window) < self._pacing_limit

    def _record_tier(self, symbol: str, tier: str, latency_ms: float, error: str = "") -> None:
        self._tier_stats[symbol] = TierStats(
            symbol=symbol, tier=tier, latency_ms=latency_ms, error=error,
        )

    def _log_cycle_summary(self, total_requested: int, total_fetched: int) -> None:
        """Log per-cycle summary of tier usage."""
        tiers = {"IB_REALTIME": 0, "IB_DELAYED": 0, "YAHOO_FALLBACK": 0, "CACHE": 0}
        latencies: dict[str, list[float]] = {k: [] for k in tiers}

        for stats in self._tier_stats.values():
            tier_key = stats.tier
            if tier_key.startswith("CACHE"):
                tiers["CACHE"] += 1
            elif tier_key in tiers:
                tiers[tier_key] += 1
                if stats.latency_ms > 0:
                    latencies[tier_key].append(stats.latency_ms)

        pacing_used = len(self._pacing_window)
        errors = [s for s in self._tier_stats.values() if s.error]

        self._log.info(
            "[IB Data] Cycle #%d: Realtime=%d Delayed=%d Yahoo=%d Cache=%d | "
            "Pacing=%d/%d | Fetched=%d/%d%s",
            self._cycle_count,
            tiers["IB_REALTIME"], tiers["IB_DELAYED"],
            tiers["YAHOO_FALLBACK"], tiers["CACHE"],
            pacing_used, self._pacing_limit,
            total_fetched, total_requested,
            f" | Errors: {len(errors)}" if errors else "",
        )

    def get_tier_report(self) -> dict[str, str]:
        """Return {symbol: tier} dict for diagnostics."""
        return {s: t.tier for s, t in self._tier_stats.items()}
```

**Step 2: Add config section**

In `config.yaml`, inside `ib_live_v4:` section, add:
```yaml
  data_source:
    prefer_ib: true              # Use IB for OHLCV when available (false = Yahoo only)
    cache_ttl_seconds: 300       # OHLCV cache duration (5 min = 1 scan cycle)
    ib_timeout_seconds: 15       # Per-request timeout for reqHistoricalData
    pacing_limit: 55             # Max IB requests per 10 min window (IB limit ~60)
```

**Step 3: Run tests**

Run: `pytest tests/ -x -q`
Expected: All PASS (new module not imported yet)

**Step 4: Commit**

```bash
git add src/ib_live/ib_data_fetcher.py config.yaml
git commit -m "feat: add IBDataFetcher — 3-tier OHLCV fallback (IB realtime → delayed → Yahoo)"
```

---

### Task 12: Block A — Wire IBDataFetcher into scanner pipeline

**Files:**
- Modify: `ib_live_v4.py` (~15 LOC: init IBDataFetcher)
- Modify: `src/ib_live/scanner.py` (~30 LOC: use new fetcher)

**Step 1: Initialize IBDataFetcher in ib_live_v4.py**

In the `IBLiveTraderV4.__init__()`, after the `data_fetcher` (Yahoo HybridFetcher) is created, wrap it with IBDataFetcher:

```python
from src.ib_live.ib_data_fetcher import IBDataFetcher

# After existing yahoo fetcher init:
ds_cfg = ib_cfg.get("data_source", {})
if ds_cfg.get("prefer_ib", True) and self._connector:
    self._data_fetcher = IBDataFetcher(
        ib_connection=self._connector.ib if self._connector else None,
        yahoo_fetcher=self._data_fetcher,  # Wrap existing Yahoo fetcher
        log=_log,
        cache_ttl=ds_cfg.get("cache_ttl_seconds", 300),
        pacing_limit=ds_cfg.get("pacing_limit", 55),
        ib_timeout=ds_cfg.get("ib_timeout_seconds", 15),
        prefer_ib=True,
    )
    _log.info("IB Data Fetcher enabled (3-tier: IB realtime → delayed → Yahoo)")
```

**Step 2: Verify scanner.py already uses `data_fetcher.fetch_batch()`**

The scanner already receives `data_fetcher` as a parameter and calls `data_fetcher.fetch_batch()`.
Since `IBDataFetcher.fetch_batch()` has the same interface as `HybridFetcher.fetch_batch()`,
no changes needed in scanner.py — it's a drop-in replacement.

Verify by checking the `fetch_batch` call signature matches in both classes.

**Step 3: Test with running IB**

This requires a running IB Gateway/TWS connection. Test manually:
```bash
python ib_live_v4.py --dry-run --portfolio CARVER
```

Check logs for `[IB Data] Cycle #1:` messages showing tier distribution.

**Step 4: Commit**

```bash
git add ib_live_v4.py
git commit -m "feat: wire IBDataFetcher into IB Live scanner pipeline"
```

---

### Task 13: Final verification — full test suite

**Step 1: Run full test suite**

```bash
pytest tests/ -x -q
```
Expected: All 2900+ tests PASS

**Step 2: Verify HTML dashboard works**

```bash
python scripts/serve_dashboard.py &
curl -s http://localhost:8050/ | head -5       # Should return HTML
curl -s http://localhost:8050/api/data | python -m json.tool | head -10  # JSON
```

**Step 3: Verify no dangling imports**

```bash
python -c "import dashboard_app" 2>&1  # Should fail (deleted)
python -c "import src.dashboard" 2>&1  # Should fail (deleted)
python -c "import src.ib_live.ib_data_fetcher" # Should succeed
python -c "import src.ib_live.contract_mapper" # Should succeed
```

**Step 4: Final commit with version bump**

```bash
git add -A
git commit -m "chore: v3.57.0 — IB parity (crypto=0, MET-FUT futures), dashboard AJAX, IB data fetcher"
```

---

## Summary

| Task | Block | Description | Files | Commits |
|------|-------|-------------|-------|---------|
| 1 | B | max_crypto=0 in config | 5 files | 1 |
| 2 | B | MET-FUT → futures pool | 5 files + tests | 1 |
| 3 | C | Portfolio mismatch warning | 1 file | 1 |
| 4 | E | Delete Streamlit dashboard | 7 files deleted/modified | 1 |
| 5 | D1 | /api/data JSON endpoint | 1 file | 1 |
| 6 | D1 | AJAX refresh JS | 1 file | 1 |
| 7 | D2 | Persistent filters | 1 file | 1 |
| 8 | D3 | Candlestick z-order | 1 file | 1 |
| 9 | D4 | PnL on portfolio buttons | 1 file | 1 |
| 10 | A | Contract mapper module | 1 new file | 1 |
| 11 | A | IBDataFetcher class | 1 new file + config | 1 |
| 12 | A | Wire into scanner | 2 files | 1 |
| 13 | — | Final verification | — | 1 |
