# Dashboard Chart & Table Fixes — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Fix 6 dashboard issues: candle currency, timezone, chart tab persistence, Y-axis scaling, MAE/MFE display, and filter/sum refresh bug.

**Architecture:** All changes are in 2 rendering files (serve_dashboard.py + script.js). No trading logic, no pytest. Candles are converted from native currency to USD at display time using an FX ratio. Timestamps are shifted by the local timezone offset so Lightweight Charts labels show CET.

**Tech Stack:** Python (serve_dashboard.py — server-side HTML generation), JavaScript (script.js — client-side AJAX refresh + table features), Lightweight Charts v4.1.3 (candlestick rendering).

**Design doc:** `docs/plans/archive/2026-02-18-dashboard-chart-table-fixes-design.md`

---

### Task 1: Fix multi-filters + sum rows disappearing after refresh

**Files:**
- Modify: `scripts/dashboard_static/script.js:30`

**Step 1: Apply the one-line fix**

In `refreshNow()`, line 30, change `restoreFilters()` to `initTableFeatures()`:

```javascript
// BEFORE (line 30):
restoreFilters()}
// AFTER:
initTableFeatures()}
```

`initTableFeatures()` (line 374) already calls `restoreFilters()` + `restoreMultiFilters()` + `addSumRow()` for all tables. The bug was that only `restoreFilters()` was called after AJAX refresh, losing multi-value filters and sum rows.

**Step 2: Commit**

```bash
git add scripts/dashboard_static/script.js
git commit -m "fix(dashboard): restore multi-filters + sum rows after AJAX refresh

refreshNow() called restoreFilters() which only handles single-select
dropdowns. Changed to initTableFeatures() which also restores multi-value
column header filters and tfoot sum rows."
```

---

### Task 2: Persist chart portfolio tab selection across refresh

**Files:**
- Modify: `scripts/serve_dashboard.py` (inline chart `<script>` block, around line 995-1006)

The portfolio pill toggle function `togglePf_{chart_id}` (line 1003-1006) needs to save state. After inline script re-execution post-refresh, it needs to restore hidden pills.

**Step 1: Add save logic to togglePf function**

In `serve_dashboard.py`, find the `togglePf` function (line 1003-1006). After toggling visibility, save the full pill state to localStorage.

Replace lines 1003-1006:
```python
# BEFORE:
window['togglePf_{chart_id}']=function(btn,pf){{
const s=pfState[pf];if(!s)return;
if(s.visible){{s.lines.forEach(l=>bg.removePriceLine(l));s.lines=[];s.visible=false;btn.classList.add('off')}}
else{{s.lines=addLines(s.data);s.visible=true;btn.classList.remove('off')}}}};
```

```python
# AFTER:
window['togglePf_{chart_id}']=function(btn,pf){{
const s=pfState[pf];if(!s)return;
if(s.visible){{s.lines.forEach(l=>bg.removePriceLine(l));s.lines=[];s.visible=false;btn.classList.add('off')}}
else{{s.lines=addLines(s.data);s.visible=true;btn.classList.remove('off')}}
/* Persist pill state to localStorage */
const hidden=[];for(const[k,v]of Object.entries(pfState)){{if(!v.visible)hidden.push(k)}}
try{{const all=JSON.parse(localStorage.getItem('df_chart_pf')||'{{}}');all['{chart_id}']=hidden;localStorage.setItem('df_chart_pf',JSON.stringify(all))}}catch(e){{}}}};
```

**Step 2: Add restore logic after pills are created**

After line 995 (`allMarkers.forEach(m=>{{pfState[m.pf]=...}})`) and before the crosshair subscribe (line 1007), add restoration code:

```python
# Insert after line 1006 (after the togglePf function definition):
/* Restore hidden pills from localStorage */
try{{const all=JSON.parse(localStorage.getItem('df_chart_pf')||'{{}}');
const hidden=all['{chart_id}']||[];
hidden.forEach(pf=>{{const s=pfState[pf];if(s&&s.visible){{
s.lines.forEach(l=>bg.removePriceLine(l));s.lines=[];s.visible=false;
const btn=c.parentElement.querySelector('.pf-btn[data-pf="'+pf+'"]');
if(btn)btn.classList.add('off')}}}});
/* Rebuild entry arrows after hiding portfolios */
const ea2=[];allMarkers.forEach(m=>{{if(m.entry_ts>0&&pfState[m.pf]&&pfState[m.pf].visible)ea2.push({{
time:m.entry_ts,position:m.direction==='long'?'belowBar':'aboveBar',
color:m.color,shape:m.direction==='long'?'arrowUp':'arrowDown',text:m.pf}})}});
ea2.sort((a,b)=>a.time-b.time);cs.setMarkers(ea2);
}}catch(e){{}}
```

**Step 3: Commit**

```bash
git add scripts/serve_dashboard.py
git commit -m "fix(dashboard): persist chart portfolio tab selection across refresh

Save hidden pills to localStorage key 'df_chart_pf' on toggle.
Restore after AJAX refresh re-executes inline chart scripts."
```

---

### Task 3: MAE/MFE show both dollar and percentage

**Files:**
- Modify: `scripts/serve_dashboard.py:1109-1118` (Open Positions table)
- Modify: `scripts/serve_dashboard.py:1209-1210` (Trade History table)

**Step 1: Update Open Positions MAE/MFE cells**

Replace lines 1109-1118:
```python
# BEFORE:
        mae_display = (
            f"{fmt_money(abs(mae / 100 * entry * sh * mult))}"
            if mae != 0
            else "&mdash;"
        )
        mfe_display = (
            f"{fmt_money(abs(mfe / 100 * entry * sh * mult))}"
            if mfe != 0
            else "&mdash;"
        )
```

```python
# AFTER:
        mae_display = (
            f"{fmt_money(abs(mae / 100 * entry * sh * mult))} ({abs(mae):.1f}%)"
            if mae != 0
            else "&mdash;"
        )
        mfe_display = (
            f"{fmt_money(abs(mfe / 100 * entry * sh * mult))} ({abs(mfe):.1f}%)"
            if mfe != 0
            else "&mdash;"
        )
```

**Step 2: Update Trade History MAE/MFE cells**

In line 1209-1210, update the inline expressions:
```python
# BEFORE:
<td class="{"negative" if mae < 0 else "muted"}">{fmt_money(abs(mae / 100 * entry * sh)) if mae else "$0.00"}</td>
<td class="positive">{fmt_money(abs(mfe / 100 * entry * sh)) if mfe else "$0.00"}</td>
```

```python
# AFTER:
<td class="{"negative" if mae < 0 else "muted"}">{f'{fmt_money(abs(mae / 100 * entry * sh))} ({abs(mae):.1f}%)' if mae else "&mdash;"}</td>
<td class="positive">{f'{fmt_money(abs(mfe / 100 * entry * sh))} ({abs(mfe):.1f}%)' if mfe else "&mdash;"}</td>
```

**Step 3: Commit**

```bash
git add scripts/serve_dashboard.py
git commit -m "feat(dashboard): show MAE/MFE as both dollar and percentage

Open Positions and Trade History tables now display e.g. '$45.20 (3.1%)'
instead of just '$45.20'. Percentage was already stored in position data."
```

---

### Task 4: Convert candlestick chart Y-axis to USD

**Files:**
- Modify: `scripts/serve_dashboard.py:888-926` (chart data preparation)

The current flow: candles in native, markers multiplied by `fx_native`.
New flow: candles divided by `fx_native` to become USD, markers stay in USD.

**Step 1: Convert candles to USD and remove marker fx_native multiplication**

In the chart section (around line 888-926), make these changes:

A) After computing `fx_native` (line 892-894), convert the candles:
```python
# AFTER line 894 (fx_native = ...):
        # Convert candles from native currency to USD (design fix #4)
        if fx_native != 1.0 and fx_native > 0:
            candles = [
                {
                    "time": cd["time"],
                    "open": round(cd["open"] / fx_native, 6),
                    "high": round(cd["high"] / fx_native, 6),
                    "low": round(cd["low"] / fx_native, 6),
                    "close": round(cd["close"] / fx_native, 6),
                }
                for cd in candles
            ]
```

B) Remove `* fx_native` from marker lines 915-918 and 921:
```python
# BEFORE:
                    "entry": round(_n(p.get("entry_price"), 0) * fx_native, 6),
                    "stop": round(_n(p.get("stop_loss"), 0) * fx_native, 6),
                    "target": round(_n(p.get("target"), 0) * fx_native, 6),
                    "trailing": round(_n(p.get("trailing_stop"), 0) * fx_native, 6),
                    ...
                    "atr": round(_n(p.get("atr"), 0) * fx_native, 6),
# AFTER:
                    "entry": round(_n(p.get("entry_price"), 0), 6),
                    "stop": round(_n(p.get("stop_loss"), 0), 6),
                    "target": round(_n(p.get("target"), 0), 6),
                    "trailing": round(_n(p.get("trailing_stop"), 0), 6),
                    ...
                    "atr": round(_n(p.get("atr"), 0), 6),
```

C) Update the comment on line 888:
```python
# BEFORE:
        # FX ratio: convert USD position prices → native currency for chart display
        # OHLCV candles are in native currency, position prices are stored in USD
# AFTER:
        # FX ratio: convert native-currency OHLCV candles → USD for chart display
        # Position prices are already stored in USD
```

**Step 2: Commit**

```bash
git add scripts/serve_dashboard.py
git commit -m "fix(dashboard): convert candlestick chart Y-axis to USD

Divide OHLCV candle values by fx_native instead of multiplying markers.
Y-axis now shows USD matching the position tables. Uses current FX rate
for all historical candles (acceptable for 5-day 15m chart)."
```

---

### Task 5: Fix X-axis timezone (show CET instead of UTC)

**Files:**
- Modify: `scripts/serve_dashboard.py:203` (candle timestamps)
- Modify: `scripts/serve_dashboard.py:907` (entry timestamps)

**Step 1: Add timezone offset constant**

Near the top of the file (after existing constants around line 40), add:
```python
# Local timezone offset in seconds for chart X-axis labels (CET = +3600)
_TZ_OFFSET = -time.timezone  # positive for east-of-UTC
```

**Step 2: Apply offset to candle timestamps**

Line 203:
```python
# BEFORE:
            ts_val = int(idx.timestamp()) if hasattr(idx, "timestamp") else 0
# AFTER:
            ts_val = (int(idx.timestamp()) + _TZ_OFFSET) if hasattr(idx, "timestamp") else 0
```

**Step 3: Apply offset to entry timestamps**

Line 907:
```python
# BEFORE:
                    entry_ts = int(datetime.fromisoformat(et).timestamp())
# AFTER:
                    entry_ts = int(datetime.fromisoformat(et).timestamp()) + _TZ_OFFSET
```

**Step 4: Commit**

```bash
git add scripts/serve_dashboard.py
git commit -m "fix(dashboard): show local timezone (CET) on chart X-axis

Added _TZ_OFFSET constant applied to both candle and entry timestamps.
Lightweight Charts now displays CET labels instead of UTC. Both
timestamps shift identically so alignment is preserved."
```

---

### Task 6: Y-axis auto-fit to candles only (remove marker-based autoscale)

**Files:**
- Modify: `scripts/serve_dashboard.py:970-982` (inline chart JS)

**Step 1: Remove the autoscaleInfoProvider and the minP/maxP computation**

Replace lines 970-982:
```python
# BEFORE:
/* Compute Y-axis bounds from TP/SL/entry for autoscale */
let minP=Infinity,maxP=-Infinity;
allMarkers.forEach(m=>{{
if(m.entry>0){{if(m.entry<minP)minP=m.entry;if(m.entry>maxP)maxP=m.entry}}
if(m.stop>0){{if(m.stop<minP)minP=m.stop;if(m.stop>maxP)maxP=m.stop}}
if(m.target>0){{if(m.target<minP)minP=m.target;if(m.target>maxP)maxP=m.target}}
if(m.trailing>0){{if(m.trailing<minP)minP=m.trailing;if(m.trailing>maxP)maxP=m.trailing}}
}});
function dimC(h,a){{h=h.replace('#','');if(h.length===3)h=h[0]+h[0]+h[1]+h[1]+h[2]+h[2];return'rgba('+parseInt(h.slice(0,2),16)+','+parseInt(h.slice(2,4),16)+','+parseInt(h.slice(4,6),16)+','+a+')'}}
/* bg: invisible line series — autoscaleInfoProvider ensures Y-axis includes entry/SL/TP */
const bg=chart.addLineSeries({{color:'transparent',lineWidth:0,crosshairMarkerVisible:false,lastValueVisible:false,priceLineVisible:false,
autoscaleInfoProvider:()=>isFinite(minP)&&isFinite(maxP)?{{priceRange:{{minValue:minP,maxValue:maxP}}}}:null}});
if(_cd.length>1)bg.setData([{{time:_cd[0].time,value:_cd[0].close}},{{time:_cd[_cd.length-1].time,value:_cd[_cd.length-1].close}}]);
```

```python
# AFTER:
function dimC(h,a){{h=h.replace('#','');if(h.length===3)h=h[0]+h[0]+h[1]+h[1]+h[2]+h[2];return'rgba('+parseInt(h.slice(0,2),16)+','+parseInt(h.slice(2,4),16)+','+parseInt(h.slice(4,6),16)+','+a+')'}}
/* bg: invisible line series for entry/stop/target price lines (Y-axis auto-fits to candles only) */
const bg=chart.addLineSeries({{color:'transparent',lineWidth:0,crosshairMarkerVisible:false,lastValueVisible:false,priceLineVisible:false}});
if(_cd.length>1)bg.setData([{{time:_cd[0].time,value:_cd[0].close}},{{time:_cd[_cd.length-1].time,value:_cd[_cd.length-1].close}}]);
```

Key changes:
- Removed `minP/maxP` computation block (5 lines)
- Removed `autoscaleInfoProvider` callback from `addLineSeries`
- Kept `bg` line series (still needed for `createPriceLine` calls on lines 990-993)
- Kept `dimC` helper function (used for price line colors)

**Step 2: Commit**

```bash
git add scripts/serve_dashboard.py
git commit -m "fix(dashboard): Y-axis auto-fits to candle range only

Removed autoscaleInfoProvider that forced Y-axis to include all
entry/stop/target markers. Candles are now clearly visible.
Price lines still render at correct price but may fall outside
visible range — user can scroll/zoom to see them."
```

---

### Task 7: Final verification commit

**Step 1: Start the dashboard and verify all 6 fixes**

```bash
python scripts/serve_dashboard.py
```

Open http://localhost:8050 and check:
1. Multi-value column header filters (click ▼ icon) → survive 60s refresh
2. Sum rows at bottom of tables → survive 60s refresh
3. Chart portfolio pill toggle → survives 60s refresh
4. MAE/MFE cells show `$45.20 (3.1%)` format
5. Chart Y-axis shows USD values matching tables
6. Chart X-axis timestamps match CET wall-clock time
7. Entry arrows align with correct candle
8. Y-axis is tight around candles (not stretched by distant stop/target)

**Step 2: Final commit with version bump**

Update CHANGELOG.md and version strings as per project conventions, then commit.

```bash
git add scripts/serve_dashboard.py scripts/dashboard_static/script.js docs/CHANGELOG.md
git commit -m "feat: dashboard v3.59.1 — chart USD axis, CET timestamps, filter persistence

6 fixes: (1) multi-filters+sums survive AJAX refresh, (2) chart portfolio
tabs persist via localStorage, (3) MAE/MFE show $ + %, (4) candles converted
to USD, (5) X-axis shows CET, (6) Y-axis auto-fits to candle range."
```
