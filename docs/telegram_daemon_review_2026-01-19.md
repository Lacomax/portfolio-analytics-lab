# Telegram Daemon Code Review - 2026-01-19

**Reviewer:** Code Reviewer Bot
**File:** `telegram_daemon.py`
**Context:** Update from 5 portfolios (PENTA) to 6 portfolios (HEXA) with REDDIT addition
**Verdict:** **NEEDS WORK** - 14 issues identified (3 HIGH, 8 MEDIUM, 3 LOW)

---

## Executive Summary

The HEXA update (adding REDDIT as 6th portfolio) is largely complete. REDDIT has been added to all major display functions, loops, and data structures. However, several issues were identified that should be addressed:

1. **Missing button callback for REDDIT portfolio** - HIGH
2. **Inconsistent portfolio abbreviations in `/help` flags legend** - MEDIUM
3. **Missing SMART alias in `/close` portfolio_map** - MEDIUM
4. **Hardcoded `10000` default capital scattered throughout** - MEDIUM
5. **Cache invalidation not called after state writes** - MEDIUM

---

## Issues Found

### HIGH-1: Missing Button Callback for portfolio_reddit

**Location:** Lines 1895-1923 (`_process_button_action`)

**Problem:** The button callback handler handles `portfolio_aggressive`, `portfolio_conservative`, `portfolio_hybrid`, `portfolio_smart`, `portfolio_carver`, and `portfolio_all` but is **missing `portfolio_reddit`**.

**Current code:**
```python
async def _process_button_action(self, data: str) -> str:
    if data == "portfolio_aggressive":
        return await self._format_portfolio_detail("aggressive")
    elif data == "portfolio_conservative":
        return await self._format_portfolio_detail("conservative")
    elif data == "portfolio_hybrid":
        return await self._format_portfolio_detail("hybrid")
    elif data == "portfolio_smart":
        return await self._format_portfolio_detail("smart")
    elif data == "portfolio_carver":
        return await self._format_portfolio_detail("carver")
    elif data == "portfolio_all":
        return await self._format_all_portfolios()
    # ... NO portfolio_reddit handler!
```

**Fix:** Add handler between `portfolio_carver` and `portfolio_all`:
```python
    elif data == "portfolio_reddit":
        return await self._format_portfolio_detail("reddit")
```

**Impact:** If inline keyboard buttons are used to navigate to REDDIT portfolio detail, clicking will return "Accion desconocida" (unknown action).

---

### HIGH-2: Inconsistent Portfolio Abbreviation in Signals Flags Legend

**Location:** Lines 2426, 2462

**Problem:** The flags legend says `ACHSKR` but the 'K' is for CARVER and 'R' is for REDDIT. This is confusing because:
- Help text (line 917) says: `Flags: ACHSKR (A=AGG, C=CON, R=REDDIT, etc)`
- But the actual flag generation (line 2351) uses: `K` for carver_ok and `R` for reddit_ok

**Current header (line 2426):**
```python
header = "SYMBOL  DR SCR R:R ER   RG MO VOL ACHSKR\n"
```

**Current legend (line 2462):**
```python
msg += "<code>FLAGS(ACHSKR): letra=pasa filtros, -=no pasa</code>\n"
```

**Problem detail:** The abbreviations in the header `ACHSKR` don't match the mnemonic hints in help. Users might think:
- A = Aggressive (correct)
- C = Conservative (correct)
- H = Hybrid (correct)
- S = Smart (correct)
- K = ? (actually CARVER/CVR)
- R = Reddit (correct)

**Suggested fix:** Either:
1. Change header to `ACHSCR` (C for CVR would conflict with CON) - not recommended
2. Keep `ACHSKR` but update `/help` to explain K=CARVER explicitly
3. Add full legend: `A=AGG C=CON H=HYB S=SMT K=CVR R=RDT`

---

### HIGH-3: Missing 'SMT' Alias in /close Portfolio Map

**Location:** Lines 3132-3139 (`cmd_close`)

**Problem:** The portfolio map for `/close` command is missing the 'SMT' abbreviation for SMART:

```python
portfolio_map = {
    'AGG': 'aggressive', 'AGGRESSIVE': 'aggressive',
    'CON': 'conservative', 'CONSERVATIVE': 'conservative',
    'HYBRID': 'hybrid', 'HYB': 'hybrid',
    'SMART': 'smart',  # Missing 'SMT': 'smart'
    'CARVER': 'carver', 'V': 'carver',
    'REDDIT': 'reddit', 'RDT': 'reddit', 'R': 'reddit',
}
```

**Impact:** `/close AAPL SMT` would fail with "Unknown portfolio: SMT" even though SMT is used consistently elsewhere.

**Fix:** Add `'SMT': 'smart'` to the map:
```python
'SMART': 'smart', 'SMT': 'smart',
```

Also consider adding `'CVR': 'carver'` for consistency (currently only 'V' and 'CARVER' are mapped).

---

### MEDIUM-1: Hardcoded Default Capital (10000)

**Location:** Multiple locations (lines 510, 1234-1239, 1690-1695)

**Problem:** The default initial capital of `10000` is hardcoded as fallback throughout the code:
```python
initial_cap = pdata.get('initial_capital', 10000)
```

**Current situation:** While this does read from state first (which is good), the fallback value should come from `config.yaml` for consistency.

**Config has:**
```yaml
defaults:
  initial_capital: 10000
```

**Suggested fix:** Load from config at module level:
```python
DEFAULT_INITIAL_CAPITAL = _cfg._raw.get('defaults', {}).get('initial_capital', 10000)
```

Then use:
```python
initial_cap = pdata.get('initial_capital', DEFAULT_INITIAL_CAPITAL)
```

---

### MEDIUM-2: Class Docstring Still Says "Penta Portfolio"

**Location:** Lines 300-306

**Problem:** The class docstring still references "Penta Portfolio" instead of "Hexa Portfolio":
```python
class TradingTelegramBot:
    """
    Telegram bot for V3 Penta Portfolio trading system.  # <-- Should be HEXA
    ...
    """
```

**Fix:** Update to "Hexa Portfolio".

---

### MEDIUM-3: Inconsistent Portfolio Names in Winner Display

**Location:** Lines 1265, 1733

**Problem:** The winner comparison uses full names for some portfolios:
```python
pnls = [('AGG', agg_total), ('CON', con_total), ('HYBRID', hybrid_total),
        ('SMART', smart_total), ('CARVER', carver_total), ('REDDIT', reddit_total)]
```

While the column headers use abbreviations (HYB, SMT, CVR, RDT). This creates inconsistent display when showing the leader.

**Example output:**
```
Lider: HYBRID: $+150
```

Should be:
```
Lider: HYB: $+150
```

**Fix:** Change to abbreviated names:
```python
pnls = [('AGG', agg_total), ('CON', con_total), ('HYB', hybrid_total),
        ('SMT', smart_total), ('CVR', carver_total), ('RDT', reddit_total)]
```

---

### MEDIUM-4: Cache Invalidation Not Called After /close Writes

**Location:** Lines 3093-3353 (`cmd_close`)

**Problem:** The `/close` command writes to `close_requests.json` but never invalidates the state cache. While this file is different from the main state file, if the command also modified the state directly, the cache would become stale.

More importantly, after the paper_trader processes the close request and updates the state, the next Telegram command might read stale cached data.

**Current situation:** The state cache has a 5-second TTL (line 320: `STATE_CACHE_TTL = 5`), so this is partially mitigated. However, for immediate feedback after `/close`, consider adding:
```python
await self._invalidate_state_cache()
```

After the close request is written.

---

### MEDIUM-5: Missing Timeout on State File Read in cmd_close (ALL variant)

**Location:** Lines 3162-3166

**Problem:** The `/close ALL` command uses `asyncio.wait_for` with timeout, but it reads the state with a lambda that might not properly handle encoding issues:

```python
state = await asyncio.wait_for(
    asyncio.to_thread(lambda: json.loads(state_file.read_text(encoding='utf-8'))),
    timeout=self.FILE_TIMEOUT_SECONDS
)
```

**Issue:** If `read_text()` fails with a UnicodeDecodeError, it won't be caught by the generic Exception handler below (lines 3254-3259 only catch TimeoutError and json.JSONDecodeError/OSError, not UnicodeDecodeError).

**Suggested fix:** Use the existing `async_read_json()` helper which handles encoding properly:
```python
state = await asyncio.wait_for(
    async_read_json(state_file),
    timeout=self.FILE_TIMEOUT_SECONDS
)
```

---

### MEDIUM-6: Duplicate calc_portfolio_stats Functions

**Location:**
- `_calc_portfolio_stats` class method (lines 454-538)
- `calc_portfolio_stats` local function in cmd_analytics (lines 2913-2988)

**Problem:** Two implementations of portfolio stats calculation exist with slightly different logic:
1. Class method `_calc_portfolio_stats` - used for /status display
2. Local function `calc_portfolio_stats` in `cmd_analytics` - has additional fields (longs, shorts, symbols)

**Recommendation:** Refactor to use a single implementation. The analytics version has more fields; consider extending the class method and reusing it.

---

### MEDIUM-7: Missing Error Handling for alpha_decay Import

**Location:** Lines 3065-3066 (`cmd_alpha`)

**Problem:** The `/alpha` command imports `alpha_decay` module inside the function, but if the import fails, it will raise an ImportError that gets caught by the generic Exception handler, showing a vague error message.

```python
try:
    from src.analytics.alpha_decay import check_all_portfolios, format_decay_alert
    # ... rest of function
except Exception as e:
    logger.exception(f"Error in cmd_alpha: {e}")
    await update.message.reply_text(self._format_error("obtener alpha decay"))
```

**Suggested fix:** Handle ImportError specifically:
```python
try:
    from src.analytics.alpha_decay import check_all_portfolios, format_decay_alert
except ImportError:
    await update.message.reply_text("Alpha decay module not available.")
    return
```

---

### MEDIUM-8: `/regime` Note Doesn't Include REDDIT

**Location:** Line 2601

**Problem:** The note at the bottom of `/regime` output says:
```python
msg += "<code>CON/HYB/SMART/CARVER: sector filter</code>"
```

This doesn't mention REDDIT, but REDDIT also uses filters.

**Fix:** Update to include REDDIT if it uses sector filters:
```python
msg += "<code>CON/HYB/SMT/CVR/RDT: sector filter</code>"
```

---

### LOW-1: Hardcoded MAX_SIGNALS_DISPLAY Inside Function

**Location:** Line 2437

**Problem:** Inside `cmd_signals`, there's a hardcoded constant:
```python
MAX_SIGNALS_DISPLAY = 6
```

While `TG_MAX_SIGNALS_PER_MARKET` is loaded from config (line 98) with default 5, this inner constant overrides it with 6.

**Suggested fix:** Use the config value:
```python
MAX_SIGNALS_DISPLAY = TG_MAX_SIGNALS_PER_MARKET
```

Or update config default to 6 if that's the intended value.

---

### LOW-2: Unicode Emoji in Leader Display

**Location:** Line 1395

**Problem:** The leader display uses a trophy emoji that might not render correctly on all Telegram clients:
```python
leader_str = f"🏆 {winner[0]}: ${winner[1]:+,.0f}"
```

**Recommendation:** This is minor, but for consistency with the rest of the bot (which avoids emojis in data displays), consider using text like `[LEADER]` or keeping emoji only for status indicators (pause/running).

---

### LOW-3: Potential Message Width Issues with 6 Portfolios

**Location:** Multiple display functions

**Observation:** The table displays now show 6 columns. On narrow mobile devices or older Telegram clients, the monospace `<pre>` blocks might wrap incorrectly.

**Current header width calculation:**
```python
msg += f"{'':8}{'AGG':>6}{'CON':>6}{'HYB':>6}{'SMT':>6}{'CVR':>6}{'RDT':>6}\n"
# Total: 8 + 6*6 = 44 characters
```

This is within Telegram's typical mobile width (~50 chars), but values like `$+10,000` (8 chars) might cause overflow.

**Recommendation:** Monitor user feedback on mobile rendering. Consider:
1. Reducing column width from 6 to 5 for some metrics
2. Using percentage formatting more consistently
3. Adding a `/status compact` option for mobile

---

## Verified Correct

The following areas were verified to be correctly updated for HEXA:

1. **Portfolio loops** - All main loops include 'reddit':
   - `_format_status_summary` (line 1179)
   - `_format_full_status` (line 1294)
   - `_format_all_portfolios` (line 1609)
   - `_format_positions_summary` (line 1774)
   - `_format_trades_summary` (line 1829)
   - `cmd_positions` (line 1960)
   - `cmd_trades` (line 2131)
   - `cmd_analytics` (line 2910)
   - `cmd_alpha` (line 3079)
   - `cmd_close` (line 3262)

2. **Signal flags** - Line 2351 correctly includes reddit_ok:
   ```python
   flags = f"{'A' if agg_ok else '-'}{'C' if con_ok else '-'}{'H' if hybrid_ok else '-'}{'S' if smart_ok else '-'}{'K' if carver_ok else '-'}{'R' if reddit_ok else '-'}"
   ```

3. **Portfolio maps** - Abbreviation maps updated:
   - Line 1062: `pf_short` includes 'reddit': 'RDT'
   - Line 2911: `pf_names` includes 'reddit': 'RDT'

4. **HEXA branding** - Updated in:
   - Line 3: docstring
   - Line 861: `/start` message
   - Lines 1254, 1329, 1718: status headers

5. **State data extraction** - All 6 portfolios extracted from state correctly

---

## Automated Checks

### Ruff Linting
```
$ ruff check telegram_daemon.py
Found 19 errors (9 fixable)
```

**Findings:**
1. `F401` - Unused import: `html.escape` (line 14)
2. `F401` - Unused import: `typing.Tuple` (line 16)
3. `B007` - Loop control variable `line_num` not used (line 46)
4. `I001` - Import blocks un-sorted (multiple locations)
5. `SIM102` - Nested if statements can be combined with `and`

**Severity:** LOW - These are code style issues, not bugs. The `F401` unused imports should be cleaned up.

**Fix:** Run `ruff check telegram_daemon.py --fix` to auto-fix import sorting issues.

### Hardcoded Credentials Search
```
Result: No hardcoded credentials found. Environment variables used correctly:
- TELEGRAM_BOT_TOKEN
- TELEGRAM_CHAT_ID
- IB_HOST, IB_PORT (optional)
```

### Bare except: Statements
```
Result: No bare `except:` found. All exception handlers specify type or use `Exception`.
```

---

## Recommendations Summary

**Must Fix (HIGH):**
1. Add `portfolio_reddit` callback handler
2. Add `'SMT': 'smart'` and `'CVR': 'carver'` to `/close` portfolio_map
3. Update flags legend in `/help` to clarify K=CARVER

**Should Fix (MEDIUM):**
4. Update class docstring from "Penta" to "Hexa"
5. Use abbreviated names in winner display (HYB, SMT, CVR, RDT)
6. Extract hardcoded 10000 to config constant
7. Add proper ImportError handling for alpha_decay
8. Use async_read_json in `/close ALL` instead of raw lambda

**Nice to Have (LOW):**
9. Consolidate duplicate calc_portfolio_stats functions
10. Consider mobile width for 6-column displays

---

## Test Recommendations

Before deploying:
1. Test `/close AAPL SMT` command
2. Test button callback for REDDIT portfolio (if inline keyboards used)
3. Test `/alpha` command when alpha_decay module is missing
4. Test `/signals` display on mobile device
5. Test `/status` rendering with all 6 portfolios having data

---

*Review completed: 2026-01-19*
