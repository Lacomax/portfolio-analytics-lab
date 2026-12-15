# Troubleshooting Guide - Trading Bot

## V4 Quick Diagnostics (Current Production)

### Is the bot running?
```bash
python daemon_watchdog.py --status
# v3.133.0+: heartbeat moved to StateStore under data/state/heartbeat/
cat data/state/heartbeat/paper_v4.json
```

### Why no entries?
```bash
# Check positions, kill switch, regime
cat data/paper_trading_v4.json | python -m json.tool

# Check recent decisions
tail -20 data/v4_decisions.jsonl
grep '"type":"SKIP"' data/v4_decisions.jsonl | tail -5
```

### Performance check
```bash
python paper_trader_v4.py --status
# Or use Telegram: /status
```

### View decisions log
```bash
# All decisions
cat data/v4_decisions.jsonl

# Filter by type
grep '"type":"ENTER"' data/v4_decisions.jsonl
grep '"type":"SKIP"' data/v4_decisions.jsonl
grep '"type":"EXIT"' data/v4_decisions.jsonl

# Count by type
cat data/v4_decisions.jsonl | grep -o '"type":"[^"]*"' | sort | uniq -c
```

### Telegram not responding?
```bash
# Check if process exists
python daemon_watchdog.py --status

# Check logs for errors
tail -50 logs/telegram_daemon.log

# Common errors:
# - "NoneType can't be used in 'await'" → Scheduled job not async
# - "KILL SWITCH ACTIVE" → Delete STOP_TRADING file or /resume
```

### Entries blocked by new filters (v3.78.0)?
```bash
# Check which filter is blocking entries
grep '"type":"SKIP"' data/v4_decisions.jsonl | tail -20

# Commission filter blocking?
# Look for: "Commission X% > threshold Y%"
grep "Commission.*threshold" data/v4_decisions.jsonl | tail -5

# Auto-blacklist blocking?
# Look for: "auto-blacklist" or "consecutive losses"
grep "blacklist\|consecutive.losses" data/v4_decisions.jsonl | tail -5

# Check which symbols are currently blacklisted
python -c "
import json
state = json.loads(open('data/paper_trading_v4.json').read())
for pf, data in state.get('portfolios', {}).items():
    bl = data.get('auto_blacklist', {})
    if bl:
        for sym, info in bl.items():
            print(f'{pf}/{sym}: blocked until {info.get(\"blocked_until\", \"?\")} ({info.get(\"reason\", \"?\")})')
"

# Daily entry limit reached?
# Look for: "daily entry limit" or "entries today"
grep "daily.entry.limit\|entries.today" data/v4_decisions.jsonl | tail -5

# Check current config thresholds
grep -A 3 "commission_threshold_pct\|auto_blacklist\|max_entries_per_day" config.yaml
```

### Overnight hold not working / unexpected EOD close?
```bash
# Check if overnight holding is enabled
grep -A 6 "overnight_holding" config.yaml

# Look for overnight hold decisions in logs
grep "Overnight hold\|_should_hold_overnight\|hold overnight" logs/paper_trader_v4.log | tail -10

# Common reasons overnight hold is skipped:
# 1. overnight_holding.enabled = false
# 2. Day is Friday (only Mon-Thu by default)
# 3. Position loss > protective_close_loss_pct (-2%)
# 4. VIX > protective_close_vix (30)
# 5. Symbol is crypto/futures/forex (not applicable)

# Check VIX level (affects overnight hold decision)
python -c "
import yfinance as yf
vix = yf.Ticker('^VIX').info.get('regularMarketPrice', 'N/A')
print(f'Current VIX: {vix}')
"
```

### Signals stale (old scan time)?
```bash
# Check V4 logs for errors
tail -50 logs/paper_trader_v4.log

# Common causes:
# - "KILL SWITCH ACTIVE" → /resume or delete STOP_TRADING
# - "AttributeError" → Check src/config/dataclasses.py matches config.yaml
# - "CRITICAL: consecutive cycle errors" → Bot halted, needs restart
```

### IB Live stop orders missing?
```bash
# IB Live V4 has 3-layer automatic stop protection for STOCKS/ETFs + phantom defense:
# L1: Immediate recovery on modify failure (60s)
# L2: OrderMonitor background health checks (120s, max 5 retries)
# L3: IB error event callbacks (~1s)
# L4: Reconciliation auto-removes phantom positions after 3 consecutive misses
# No stock/ETF position is ever unprotected for more than 2 minutes.
#
# STOCKS/ETFs/FUTURES — NATIVE TRAILING STOPS (v3.95.0):
# - Entry creates an IB native TRAIL bracket (auxPrice = ATR × multiplier)
# - IB server tracks the trailing stop in real time (no 60s polling gap)
# - Exit engine tightens trail at profit tiers (+1.5%, +3%) via modify_trailing_amount()
# - At +1.0% if TRAIL stop is still below entry, falls back to software-managed STP
# - If modify_trailing_amount() fails, position falls back to software stops automatically
# Config: use_native_trailing: true (default)
#
# SPOT CRYPTO uses SOFTWARE-MANAGED stops (EU IB has no spot crypto — no orders placed):
# - EU IB paper accounts cannot trade spot crypto; no bracket orders are placed
# - Max crypto positions: 0 (see CLAUDE.md Trading Rules)
#
# CRYPTO FUTURES (MET-FUT) use HARDWARE STOPS (v3.43.0):
# - CME regulated futures support IB bracket orders (no Error 10292)
# - Same 3-layer stop protection as stocks/ETFs (L1/L2/L3)
# - EU clients can trade ETH exposure via CME Micro Ether with full stop protection

# Check V4 logs for stop recovery events (ib_live_v4.log is legacy — archived v3.103.0):
tail -100 logs/paper_trader_v4.log | grep "ORPHAN\|PROTECT\|SYNC\|PAPER_ONLY"

# Check native trailing stop tightening events:
tail -100 logs/paper_trader_v4.log | grep "TRAIL\|tighten\|modify_trailing"

# Manual replacement stops (use ib_async, NOT ib_insync):
python -c "
from ib_async import IB, Stock, Order
ib = IB()
ib.connect('127.0.0.1', 4002, clientId=99)  # Use clientId != 10 (V4's ID)

# Example: Native trailing stop for LONG position (v3.95.0 style)
contract = Stock('GOOGL', 'SMART', 'USD')
contract.primaryExchange = 'NASDAQ'
ib.qualifyContracts(contract)
order = Order(action='SELL', totalQuantity=6, orderType='TRAIL', auxPrice=1.50, tif='GTC')
trade = ib.placeOrder(contract, order)
print(f'Order {trade.order.orderId}: {trade.orderStatus.status}')
ib.disconnect()
"

# Order types:
# - orderType='TRAIL' + auxPrice=1.50 → Native trailing stop, $1.50 trail from price (v3.95.0 default)
# - orderType='STP' + auxPrice=340.0 → Fixed stop at $340 (fallback when native trailing fails)
# - action='SELL' for LONG positions, 'BUY' for SHORT positions
```

### IB Live V4 daemon not running / keeps dying?
```bash
# NOTE (v3.103.0): ib_live_v4.py is DEPRECATED and archived to archive/ib_live_v4.py.
# IB execution is now handled by paper_trader_v4.py with executor: both.
# IB status is in the paper_v4 heartbeat under the "ib_executor" key.

# v3.30.1 resilience: The daemon should NEVER die silently.
# - Infinite retry on IB connection failure (exponential backoff, no max attempts)
# - Connection health check every 10 cycles (configurable: connection_check_cycles)
# - OrderMonitor thread death detection + automatic restart
# - Each main loop action wrapped in individual try/except (one failure won't crash all)
# - Windows SIGBREAK support (SIGTERM does not work on Windows)
# - Heartbeat reports status: running / connecting / reconnecting / error

# Check heartbeat status (v3.133.0+: StateStore path; IB account data is in the "ib_executor" / "account" section):
cat data/state/heartbeat/paper_v4.json

# NOTE: data/heartbeat_ib_live_v4.json is a LEGACY file no longer written (archived v3.103.0).

# Check for reconnection events (logs now go to paper_trader_v4.log):
tail -200 logs/paper_trader_v4.log | grep "CONNECT\|HEALTH\|reconnect"

# Check for OrderMonitor thread restarts:
tail -200 logs/paper_trader_v4.log | grep "OrderMonitor thread died"

# Check for frozen OrderMonitor (alive but not checking):
tail -200 logs/paper_trader_v4.log | grep "MONITOR"

# IB farm status messages (2104/2106/2107/2108/2119) are now INFO, not ERROR.
tail -100 logs/paper_trader_v4.log | grep "Farm Status"

# Error 2158 (secdefil disconnected) triggers auto-recovery in v3.100.0:
# - Sets secdefil_recovered flag when received with 0 symbols
# - Main loop detects flag → reloads watchlist + re-qualifies contracts
# - See "IB Error 2158 / secdefil disconnect" section below
tail -100 logs/paper_trader_v4.log | grep "2158\|secdefil\|re-qualif"
```

### IB paper account has stale positions?
```bash
# NOTE (v3.103.0): ib_live_v4.py --close-all / --reset are no longer available.
# Use paper_trader_v4.py or Telegram /close commands instead.

# Option 1: Close via Telegram (recommended)
# /close ALL IB   ← closes all open IB positions via the unified executor

# Option 2: Reset paper state only (if IB account already clean)
python paper_trader_v4.py --reset

# Option 3: IB Client Portal reset (nuclear - resets entire paper account)
# Login → Settings → Paper Trading → Reset Account
```

### IB Live phantom positions (in state but not in IB)?
```bash
# v3.39.6: Phantom paper positions are auto-detected and auto-removed.
# Reconciliation checks at startup AND every 30 min at runtime (v3.126.0):
tail -100 logs/paper_trader_v4.log | grep "RECONCILE\|phantom\|reconciliation"

# Orphan IB positions (in IB but not paper) are auto-queued for close (v3.125.0):
tail -100 logs/paper_trader_v4.log | grep "ORPHAN\|DEFERRED_ORPHAN"

# Close retry exhaustion (max 5 retries per symbol):
tail -100 logs/paper_trader_v4.log | grep "max retries"

# Check pending close requests (v3.133.0+: StateStore path):
cat data/state/ipc_queue/close_ib.json

# Manual check: compare state vs IB positions via Telegram
# /positions   ← shows both paper and IB columns

# Note: EU IB accounts cannot trade spot crypto (no bracket order support, SEBI/exchange
# restrictions). Max crypto positions = 0. Crypto futures (MET-FUT) are supported.
```

### IB column missing from /status or dashboard?
```bash
# v3.114.6+: The IB column is visible whenever IB is CONFIGURED, even if TWS is offline.
# The heartbeat writes an ib_executor section with connected: false when TWS is down,
# so historical equity/trades remain visible. You also receive Telegram alerts on
# IB disconnect/reconnect/entry failure (v3.114.8).

# Check heartbeat for IB connection state (v3.133.0+: StateStore path):
cat data/state/heartbeat/paper_v4.json | python -m json.tool | grep connected

# If "connected": false — TWS/Gateway is not running or not reachable.
# The IB column still appears with historical data (trades, equity, win rate).
# Check TWS is running on the expected port (default 7497 for paper, 7496 for live):
# The bot auto-reconnects every ~60s cycle via ensure_connected().
# Log messages to look for:
tail -50 logs/paper_trader_v4.log | grep "IB disconnected\|IB reconnected\|ensure_connected"

# If the "ib_executor" section is ENTIRELY MISSING from data/state/heartbeat/paper_v4.json,
# no portfolio has executor: ib or executor: both configured.
# Fix: in config.yaml, set executor: both (or ib) for at least one portfolio:
#   entry:
#     CONSERVATIVE:
#       executor: both
# Then restart: python daemon_watchdog.py --restart-all
```

### IB disconnect diagnostics: heartbeat fields + helper modules (v3.140.0+)
```bash
# v3.140.0 enriched data/state/heartbeat/paper_v4.json's "ib_executor" section with
# IB-stability diagnostic fields. They survive paper-only cycles so you can grep them
# without log archaeology.
cat data/state/heartbeat/paper_v4.json | python -m json.tool | grep -E "disconnects_24h|downtime_today_s|disabled_since|tws_process_alive|tws_pid|port_open|last_disconnect_at|last_reconnect_at|baseline_nlv"
# Field meanings (under "ib_executor"):
#   last_disconnect_at / last_reconnect_at — ISO-8601 timestamps of most recent transitions
#   disconnects_24h                       — count of disconnect transitions in last 24h sliding window
#   downtime_today_s                      — seconds of IB-disconnected time today (UTC day boundary)
#   tws_process_alive / tws_pid           — psutil scan of "tws.exe" (Windows) at last cycle
#   port_open                             — TCP probe of 127.0.0.1:7497 (or configured ib port) at last cycle
#   disabled_since                        — ISO timestamp the executor went None (cold-start init failed); null when healthy
#   baseline_nlv                          — first observed net_liquidation (v3.140.1, used by /status + dashboard)

# Helper modules (v3.140.0):
#   src/utils/system_probe.py     — probe_summary() returns one-liner state + categorize_failure()
#                                   mapping to PROCESS_CRASH/API_NOT_READY/UPLINK_LOSS/OK/UNKNOWN.
#                                   Used by _connect_ib_with_backoff start+abandonment and Error 1100 paths.
#   src/utils/tws_log_reader.py   — tail_disconnect_context() reads last N lines of
#                                   C:\Jts\launcher.log + latest C:\IBC\Logs\IBC-*.txt.
#                                   Output prefixed [LAUNCHER] / [IBC] for grep-ability.
#   src/utils/ib_baseline.py      — first-observed NLV anchor (StateStore namespace="ib", key="baseline").
#                                   Tot_IB = NLV_now - baseline (replaces phantom paper-style formula).

# Common patterns:
#   disabled_since non-null for > 15 min while at least one portfolio has executor: ib|both
#     → cold-start retry (Bug #217) is firing every ~10 cycles but TWS not yet reachable.
#       Check: tail -50 logs/paper_trader_v4.log | grep "IB executor disabled.*retrying init"
#   disconnects_24h > 5                            → flaky link, check IBC log + network probe categorize_failure
#   downtime_today_s > 3600 (1h)                   → file an incident, review TWS logs around last_disconnect_at
#   tws_process_alive=false but TWS GUI visible    → multi-account paper instance race; supervisor will RESTART
#   port_open=false, tws_process_alive=true        → TWS booting / login screen; wait or supervise via IBC
```

### Phantom IB close requests on startup ("IB CLOSE AAPL: FAIL" for symbols never traded)?
```bash
# Symptom: Bot logs "IB CLOSE AAPL: FAIL" (or similar) immediately after restart for symbols
# you never actually opened. This means data/ib_close_requests.json was contaminated —
# most commonly by test runs that write mock close requests to the live data file.

# Check the file (v3.133.0+: StateStore path; may contain DEFERRED_ORPHAN or DEFERRED_* entries):
cat data/state/ipc_queue/close_ib.json

# Note: since v3.125.0, legitimate DEFERRED entries appear here from:
#   - Failed close retries (DEFERRED_STOP_LOSS, DEFERRED_TRAILING_STOP, etc.)
#   - Orphan IB positions (DEFERRED_ORPHAN, auto-detected by reconciler)
#   - Exit pipeline failures during live market (v3.126.0)
# These have retry_count and requested_at fields. Don't clear these unless you're sure
# the corresponding IB positions have been manually closed.

# Fix (only if truly phantom / test contamination): clear it to an empty list
echo "[]" > data/state/ipc_queue/close_ib.json

# To avoid recurrence: ensure tests use tmp_path or mock the file path, not the real data/ file.
```

### IB Error Codes Reference (v3.94.0–v3.100.0)

```bash
# --- Error 1100 + Bug #66 cooldown + Error 1102 (v3.137.1) ---
# Error 1100 "Connectivity between IB and TWS has been lost" engages a 5-min cooldown
# in IBKRConnector.ensure_connected() (Bug #66) to avoid rapid reconnect cycling.
# Error 1102 "Connectivity has been restored, data MAINTAINED" — when this arrives,
# v3.137.1 (Bug #210) clears _last_error_1100_time + _needs_reconnect so the cooldown
# does NOT keep blocking a healthy connection.
# Defense in depth: ensure_connected() also short-circuits if cooldown is active but
# is_connection_alive() (heartbeat round-trip) returns True.
#
# If you see clusters of "IB DISCONNECTED" Telegrams within a 5-min window with NO
# matching "IB RECONNECTED", the cooldown may not be clearing. Check log for 1100/1102
# pairs and verify v3.137.1 is deployed.

# --- Error 1101 vs 1102 (reconnect, v3.96.0) ---
# Error 1101 "Connectivity between IB and TWS has been lost" — DATA LOST on reconnect.
#   - Sets connector.data_lost_on_reconnect = True
#   - After reconnection, re-verify all open orders (they may have been cancelled by IB)
#   - Logged as WARNING: "[RECONNECT] data_lost_on_reconnect=True — re-verify orders"
# Error 1102 "Connectivity has been restored" — DATA MAINTAINED (orders preserved).
#   - connector.data_lost_on_reconnect = False
#   - v3.137.1 (Bug #210): also clears _last_error_1100_time + _needs_reconnect
#   - Normal reconnect path; order state is intact
tail -200 logs/paper_trader_v4.log | grep "1100\|1101\|1102\|data_lost\|cooldown"

# --- Error 2158 / secdefil disconnect (v3.100.0) ---
# Symptom: qualifyContracts() starts returning empty results at startup or after restart.
# Root cause: IB's security definition server (secdefil) is temporarily disconnected.
# Fix (v3.100.0): Each qualifyContracts() call uses a 10s scoped RequestTimeout.
#   - TimeoutError → warning log + skip symbol, continue with next
#   - After 10 consecutive failures → early abort (instead of blocking for 65+ min)
#   - Error 2158 received with 0 symbols → secdefil_recovered flag set → main loop
#     reloads watchlist and re-qualifies (deferred, outside event loop)
tail -100 logs/paper_trader_v4.log | grep "2158\|secdefil\|qualify.*timeout\|early abort"

# If bot shows many "qualify timeout" warnings at startup:
# - Check IB Gateway logs for secdefil connection status
# - Wait 1-2 minutes for secdefil to reconnect, bot will auto-recover
# - Or restart IB Gateway if secdefil stays disconnected

# --- Error 322 / account summary subscription leak (known issue, not yet fixed) ---
# Symptom: After repeated reconnects, IB logs "Error 322: Duplicate ticker ID"
#   when reqAccountSummary is called again with the same ticker ID.
# Impact: Account summary data may not refresh after 2nd+ reconnect.
# Workaround: Restart IB Gateway to clear subscription state.
tail -100 logs/paper_trader_v4.log | grep "Error 322\|Duplicate ticker"

# --- Event loop crash on reconnect (fixed v3.99.0) ---
# Was: "RuntimeError: This event loop is already running" on every IB reconnect.
# Root cause: qualifyContracts() called inside connectedEvent callback (loop already running).
# Fix: Deferred _needs_requalify flag; main loop runs re-qualification outside event loop.
# If you see this error on versions < v3.99.0, upgrade to resolve.
tail -100 logs/paper_trader_v4.log | grep "event loop already running\|_needs_requalify"
```

### IB Entries Failing Silently? (v3.112.0)
```bash
# Symptom: Paper positions open, but IB positions never appear (executor: both configured).
# Root cause: IB TWS drops connection during 3-10 min Yahoo scan (Error 1100 idle timeout).
# v3.112.0 fix: ensure_connected() before IB entry dispatch (auto-reconnect).
#
# Diagnostics:
tail -100 logs/paper_trader_v4.log | grep "IB disconnected at entry time\|IB not connected at entry"

# Check if positions have FAILED ib_execution:
python -c "import json; d=json.load(open('data/paper_trading_v4.json')); [print(s, p.get('ib_execution',{}).get('status','N/A')) for pf in d.get('portfolios',{}).values() for s,p in pf.get('positions',{}).items()]"

# PAPER_ONLY in reconciliation log means position was never on IB (expected and safe):
tail -100 logs/paper_trader_v4.log | grep "PAPER_ONLY"
```

### IB entries all fail with "IB not connected" but heartbeat shows connected=true? (v3.114.1)
```bash
# Symptom: data/state/heartbeat/paper_v4.json shows connected: true, but ALL IB entries fail
# with "IB not connected" or "IB not operational" errors.
#
# Root cause (pre-v3.114.1): is_operational required order_manager to be set,
# but order_manager is initialized lazily. Entries/exits were blocked even when
# connector and ib.isConnected() were both True.
#
# Diagnostics:
tail -100 logs/paper_trader_v4.log | grep "is_operational\|IB not connected\|IB not operational"

# Check if connector reports True but entries still fail:
# Look for: "connector=True, ib.isConnected=True" with subsequent entry failures
tail -200 logs/paper_trader_v4.log | grep "operational"

# v3.114.1 fix: is_operational no longer requires order_manager for enter/exit.
# Connection health is determined by connector + ib.isConnected() only.
```

### Adaptive Orders Not Filling / MKT Fallback?
```bash
# v3.94.0: Entry orders use IB Adaptive algo (algoStrategy='Adaptive') by default.
# IB works the bid-ask spread for a better fill price; lmtPrice acts as price cap.
#
# Config:
#   use_adaptive_orders: true
#   adaptive_priority: Normal   # or Urgent
#   adaptive_timeout: 45        # seconds before fallback to MKT
#
# Check if Adaptive orders are timing out and falling back to MKT:
tail -100 logs/paper_trader_v4.log | grep "ADAPTIVE\|adaptive.*timeout\|MKT fallback"

# Common causes of adaptive timeout:
# - Market closed / low liquidity → order never fills within 45s
# - lmtPrice too far from ask → Adaptive can't fill at that cap
# - Fast-moving market → price moves past lmtPrice before fill
#
# If MKT fallback is frequent, increase adaptive_timeout or lower adaptive_priority to Urgent.
grep "adaptive_timeout\|adaptive_priority" config.yaml

# To disable adaptive orders and use direct MKT:
# Set use_adaptive_orders: false in config.yaml, then restart
```

### IB PnL Divergence Warning in Logs?
```bash
# v3.96.0 added real-time PnL streaming via IB's reqPnL subscription.
# The scanner compares IB-reported P&L against the bot's internal calculation.
# If they differ by >20%, a [PNL_DIVERGENCE] warning is logged.
#
# Symptom:
# WARNING - [PNL_DIVERGENCE] IB daily PnL $X vs calculated $Y (diff Z%)
#
# Common causes:
# 1. Reconnect with data_lost (Error 1101) — IB resets daily PnL counter mid-session
# 2. Positions open before bot restart — IB has stale fills, bot recalculates from state
# 3. Real commissions differ from estimated (get_real_commission vs config estimate)
#
# This is a WARNING only — the bot continues using its internal calculated P&L.
# The IB-streamed PnL (ib_daily_pnl) is informational for cross-checking.
#
# To check current IB PnL subscription:
grep "ib_pnl_streaming\|use_real_commissions" config.yaml

# To see recent divergence events:
grep "PNL_DIVERGENCE" logs/paper_trader_v4.log | tail -10

# If divergence persists after reconnect, restart the bot to resync from state file.
```

### IB Gateway Required Settings

Configure these in Gateway UI (Edit → Configuration → API → Settings):

1. **Enable "ActiveX and Socket Clients"** — allows API connections
2. **Disable "Read-Only API"** — allows order placement
3. **Check ALL "Bypass Order Precautions for API orders"** — prevents precaution popups blocking orders
4. **Socket port**: 4002 (paper) / 4001 (live)
5. **Allocate 4000 MB memory** (Edit → Configuration → Lock and Exit → Memory Allocation)
6. **Disable "Auto-Logoff" timer** (Edit → Configuration → Lock and Exit)
7. **Optional (TWS 10.28+)**: Enable "Maintain and resubmit orders when connection is restored"

For automated TWS startup via IBC, see below.

### IBC (IB Controller) — Automated TWS Lifecycle (v3.23.0)

IBC manages TWS startup, login, 2FA, daily restarts, and dialog dismissal automatically.

**Installation**:
- IBC: `C:\IBC` (v3.23.0)
- TWS Offline (Stable): `C:\Jts\1037\` (build 1037, v10.37)
- Config: `%USERPROFILE%\Documents\IBC\config.ini`

**Key commands**:
```bash
C:\IBC\StartTWS.bat                          # Start TWS via IBC (auto-login + 2FA on cold start)
C:\IBC\StartTWS.bat /INLINE                  # Start via Task Scheduler
C:\IBC\Stop.bat                              # Stop TWS via IBC
C:\IBC\Restart.bat                           # Restart TWS (manual; bot can also send RESTART via port 7462)
C:\IBC\ReconnectData.bat                     # Reconnect market data feeds
```

**Restart schedule (v3.137.0)**:
- **`AutoRestartTime=` BLANK** — token-based re-login is broken on paper accounts (IbcAlpha/IBC issue #345 / Bug #209). Do NOT set this to a non-blank value. The "Unrecognized Username or Password" dialog locks TWS for 25+ minutes if it fires.
- **Daily `ColdRestartTime=10:00`** — full credential re-login. Paper accounts skip 2FA at this hour. Live accounts still require 2FA confirmation on phone.
- **Bot supervisor**: when IB has been disconnected for >5 min (and outside the 06:55-07:20 UTC IBKR auth-server reset window), `paper_trader_v4._maybe_restart_ibc_via_command_server()` sends `RESTART` to IBC's CommandServer (port 7462). 30-min cooldown between attempts. See `src/utils/ibc_command.py`. This is the runtime safety net for outages between cold restarts.
- **After power loss**: 2FA confirmation required on phone for live accounts only (paper accounts skip 2FA).

**IBC command server**: Port 7462 — accepts `STOP`, `RESTART`, `RECONNECTDATA`. The bot's supervisor uses `RESTART`.

#### TWS login error after auto-restart
```bash
# Check IBC logs for the most recent session:
type C:\IBC\Logs\ibc-3.23.0_tws-1037_*.txt

# Common causes:
# - "Unrecognized Username or Password" dialog stuck — IbcAlpha/IBC #345 (Bug #209).
#   Verify AutoRestartTime= is BLANK in %USERPROFILE%\Documents\IBC\config.ini.
#   The bot supervisor will fire RESTART via port 7462 after ~5 min if this happens.
# - 2FA not confirmed on phone (live accounts only, after power loss)
# - TWS credentials changed — update config.ini [Logon] section
# - TWS auto-update applied — IBC requires TWS Offline (Stable), not self-updating
```

#### IB stale/disconnected in Telegram but TWS should be running
```bash
# 1. Check if TWS process is running:
tasklist | findstr /i "java tws"

# 2. If not running, start via IBC:
C:\IBC\StartTWS.bat

# 3. If running but bot can't connect, check API settings in TWS:
#    - Edit → Global Configuration → API → Settings
#    - "Enable ActiveX and Socket Clients" = checked
#    - Socket port = 7497 (paper) or 7496 (live)

# 4. Force reconnect market data (if connected but data stale):
C:\IBC\ReconnectData.bat
```

#### Error 1004 / 1107 — Wrong TWS version or launcher
```bash
# Symptom: IB connection fails with Error 1004 or Error 1107 after startup.
#
# Common cause: IBC is launching the self-updating TWS instead of TWS Offline.
# The self-updating TWS (C:\Jts\) uses a different launcher and dynamic JARs
# that IBC cannot control. IBC requires TWS Offline (Stable) with static JARs.
#
# Fix: Verify IBC config.ini points to the correct TWS path:
#   [IBController]
#   TwsPath=C:\Jts\1037
#
# Also verify TWS Offline is installed at C:\Jts\1037\ (not just C:\Jts\).
# Download TWS Offline (Stable) from: https://www.interactivebrokers.com/en/trading/tws-offline-stable.php
```

#### `wmic` deprecation warning on Windows 11
```bash
# Symptom: "wmic is deprecated" warning in IBC logs on Windows 11.
# Impact: Cosmetic only — IBC still functions correctly.
# IBC uses wmic to detect Java processes. Microsoft deprecated wmic in
# Windows 11 but it still works. Future IBC versions may switch to PowerShell.
# Action: Ignore this warning.
```

### IB Historical Data Not Working (Error 162 / All symbols timeout)?

**Symptom**: Log shows `[IB Data] Cycle #N: YAHOO=80 | Errors=80` — 100% Yahoo fallback.

**Root cause**: IB API `reqHistoricalData` requires **Level 1 real-time market data subscriptions** per exchange. Delayed data (used by TWS GUI charts) does NOT work for the API.

```bash
# Quick check — are IB data requests failing?
# NOTE: logs/ib_live_v4_stderr.log is a legacy file (archived v3.103.0); use paper_trader_v4.log.
grep "Error 162\|YAHOO=" logs/paper_trader_v4.log | tail -10

# Current config — is IB data enabled?
grep "prefer_ib" config.yaml
```

**Immediate fix**: Set `prefer_ib: false` in config.yaml (Yahoo fallback for OHLCV, IB still used for orders).

**Long-term fix**: Subscribe to market data in Client Portal. See "IB Market Data Setup Guide" section below for required subscriptions.

### IB Market Data Setup Guide (for `prefer_ib: true`)

To use IB as OHLCV data source, you need Level 1 real-time subscriptions for EACH exchange in your watchlist.

**Required subscriptions** (Client Portal → User Settings → Market Data Subscriptions):

| Exchange | Symbols | Subscription | Est. Cost/mo |
|----------|---------|--------------|-------------|
| **LSE** | .L stocks (BA.L, AZN.L, SDR.L, LGEN.L...) | LSE UK (L1) | GBP 1.00 |
| **Borsa Italiana** | .MI stocks (SPM.MI, TIT.MI...) | Borsa Italiana BVME/SEDEX/IDEM (L1) | EUR 4.00 |
| **Euronext Paris** | .PA stocks | Euronext Data Bundle | EUR 24.50 |
| **Xetra** | .DE stocks | Deutsche Boerse Xetra (L1) | EUR 2.50 |
| **Madrid** | .MC stocks | BME Market Data (L1) | EUR 7.00 |
| **CME** | Futures (MES, MNQ, MGC, MCL, NG) | CME Real-Time (L1) | USD 1.00 |
| **US Stocks** | NYSE/NASDAQ/AMEX | US Securities Snapshot (L1) | Free with > $30/mo commissions |
| **Crypto** | BTC, ETH, SOL... | No subscription needed | Free |
| **Forex** | EURUSD, GBPUSD... | No subscription needed | Free |

**Important notes**:
1. Paper accounts **inherit subscriptions from the linked live account** — subscribe on the LIVE account
2. Standalone demo accounts (no live account) CANNOT subscribe to market data
3. TWS GUI charts may show data with delayed/free data — the API is stricter
4. After subscribing, **restart TWS** for changes to take effect
5. Test with one symbol first: enable `prefer_ib: true`, watch logs for that symbol

**TWS API settings** (Edit → Global Configuration → API → Settings):
- "Enable ActiveX and Socket Clients" = checked
- Socket port = 7497 (paper) / 7496 (live)

**Pacing limits** (hardcoded by IB, cannot be changed):
- Max 60 `reqHistoricalData` calls per 10-minute rolling window
- Same request cannot repeat within 15 seconds
- With 80+ symbols, a full scan takes ~15 minutes at safe pacing (1 req/10s)
- Config: `pacing_limit: 55` (conservative buffer below IB's 60)

---

### FileLock CRITICAL warning at startup?
```bash
# Symptom:
# CRITICAL - filelock not installed, ALL file locking disabled
# WARNING - FileLock unavailable, falling back to no-op lock

# Cause: filelock package not installed or corrupted
pip install filelock

# Verify:
python -c "import filelock; print(f'filelock {filelock.__version__} OK')"

# If still failing after install:
pip install --force-reinstall filelock

# Why it matters: Without filelock, concurrent daemon access to state files
# (paper_trader_v4 + telegram_daemon) can corrupt JSON state.
# v3.81.0 made filelock a hard requirement — the bot will log CRITICAL
# warnings if it falls back to no-op locking.
```

### Atomic rename failures (temp file left behind)?
```bash
# Symptom:
# ERROR - Failed to rename temp file: [Errno 28] No space left on device
# Or: stale .tmp files in data/ directory

# Check for leftover temp files
ls -la data/*.tmp

# Clean up stale temp files (safe if no daemon is currently writing)
python daemon_watchdog.py --stop-all
rm data/*.tmp
python daemon_watchdog.py --restart-all

# Check disk space
df -h .

# Common causes:
# 1. Disk full — atomic write creates temp file, rename fails, temp left behind
# 2. OneDrive sync lock — OneDrive holds file handle during sync, rename blocked
# 3. Antivirus lock — real-time scanner holds file during write

# OneDrive mitigation: The bot uses retry logic on rename failures.
# If persistent, consider moving data/ to a non-synced directory.
```

### NaN in equity or P&L calculations?
```bash
# Symptom:
# Equity shows "nan" or "$nan" in /status or dashboard
# Positions show NaN P&L

# Check for NaN in state file
python -c "
import json, math
state = json.loads(open('data/paper_trading_v4.json').read())
for pf_name, pf in state.get('portfolios', {}).items():
    equity = pf.get('equity', 0)
    if isinstance(equity, float) and math.isnan(equity):
        print(f'NaN equity in {pf_name}!')
    for pos in pf.get('positions', []):
        for key in ['entry_price', 'current_price', 'stop_loss']:
            val = pos.get(key, 0)
            if isinstance(val, float) and math.isnan(val):
                print(f'NaN {key} in {pf_name}/{pos.get(\"symbol\", \"?\")}: {val}')
"

# If NaN found in state:
# 1. Stop daemons
python daemon_watchdog.py --stop-all

# 2. Restore from most recent clean backup
ls -la data/paper_trading_v4.json.bak*

# 3. Or manually fix the NaN values in the state file
# Replace NaN entry_price with a reasonable value from Yahoo

# Root cause: v3.81.0 added NaN guards at 6 layers (scorer, entry pipeline,
# fetcher, indicators, cache, live fetcher). If NaN still appears, check
# data/v4_decisions.jsonl for which symbol introduced the bad price.
```

### COOLING notification shows wrong time?

The COOLING notification (smart cooldown after 3 consecutive losses) previously displayed the `cooling_until` time in UTC, not local time. If the displayed time looks wrong (e.g., 1-2 hours behind your actual timezone):

- **Fixed in v3.100.7**: `format_notification_message()` now converts the `cooling_until` UTC datetime to `Europe/Berlin` (CET/CEST) before formatting. Example: UTC 12:30 displays as 13:30 CET or 14:30 CEST.
- **If still seeing UTC times**: Ensure you are running v3.100.7+. Check `src/utils/notification_queue.py` for the `astimezone(munich_tz)` conversion.

### /daily P&L doesn't match /status totals?

Previously, `/daily` was double-counting fees in the GROSS P&L calculation. The formula `gross_pnl = trade.pnl + total_fees` was adding fees to already-GROSS P&L (since `trade.pnl` is stored gross), inflating the displayed values.

- **Fixed in v3.100.6**: Formula corrected to `gross_pnl = trade.pnl`. Labels renamed from Real/Net to match `/status` terminology.
- **If /daily still looks wrong**: Check that `trade.pnl` in `data/paper_trading_v4.json` is stored as GROSS (before fees). The fee subtraction happens at display time, not in the stored value. (`data/ib_live_v4.json` is a legacy file, no longer actively written since v3.103.0.)

---

## V3 Legacy Troubleshooting (Historical Reference)

## 🔴 CRITICAL: Daemon Shows [STOPPED] (SOLVED v3.10.2)

### Symptoms
```bash
python daemon_watchdog.py --status
# [STOPPED] paper_trader_v3  ← Shows STOPPED repeatedly
# [OK] telegram_daemon
```

### The Problem (Now Fixed)
**Root Cause**: Heartbeat only updated AFTER scan completed, but scan takes 60+ minutes while timeout is 6 minutes.

**Definitive Fix (v3.10.2)**: Heartbeat now updates every 60s **DURING** scan:
```python
# Now in scan_for_signals() loop:
if time.time() - scan_heartbeat_time >= 60:
    write_heartbeat("scanning", ...)  # Updates during scan!
```

### Verification It's Working
```bash
# 1. Check heartbeat updates frequently
cat data/heartbeat_v3.json
# Should show recent timestamp + "status": "scanning"

# 2. Watchdog should consistently show OK
python daemon_watchdog.py --status
# [OK] paper_trader_v3 ✅
```

### If Still Shows [STOPPED] After v3.10.2

```bash
# 1. Process may have actually crashed - check logs
tail -50 logs/paper_trader_v3.log

# 2. Check heartbeat age
cat data/heartbeat_v3.json
# If timestamp >6 minutes old → process crashed

# 3. Kill zombies and restart
python daemon_watchdog.py --kill-zombies
python daemon_watchdog.py --restart paper_trader_v3
```

**Research**: See [3.10.2] in CHANGELOG.md for full technical details and sources.

---

## Quick Diagnosis

### Is the bot running?

```bash
# Check daemon status
python daemon_watchdog.py --status

# Expected output:
# [OK] paper_trader_v3: Paper Trader V3
# [OK] telegram_daemon: Telegram Bot

# If shows [DEAD]:
python daemon_watchdog.py --restart-all
```

### Why isn't it entering trades?

```bash
# Check recent skip reasons
grep '"type":"SKIP"' data/v3_decisions.jsonl | tail -20

# Common skip reasons:
# - "Max positions (5/5)" → Portfolio full
# - "Correlation with X (0.85 > 0.70)" → B1 filter
# - "Cooling period active" → B2 filter (3 losses)
# - "Sector regime veto" → Sector BEAR blocks LONG
# - "Daily loss limit" → Circuit breaker triggered
```

### Performance issues?

```bash
# Check current status
python paper_trader_v3.py --status

# Or via Telegram
/status
```

---

## Common Issues & Solutions

### Issue #1: Bot Not Entering Trades

**Symptoms**:
- Signals shown in `/signals`
- But no entries in `/positions`
- Skip reasons in decision log

**Diagnostic Flowchart**:
```
1. Check max positions → cat data/paper_trading_v3.json
   └─ 5/5 positions? → Wait for exit or close manually

2. Check correlation → grep '"type":"SKIP"' data/v3_decisions.jsonl
   └─ "Correlation with X"? → Different crypto has high correlation

3. Check cooling period → grep "cooling" data/paper_trading_v3.json
   └─ "cooling_until" timestamp? → Wait 2 hours after 3 losses

4. Check circuit breakers → /status (check circuit breaker section)
   └─ Any RED? → Daily loss, VIX halt, or portfolio heat triggered

5. Check cash → cat data/paper_trading_v3.json | grep "equity"
   └─ Equity < $2,000? → Not enough cash for 20% position

6. Check sector regime (CON only) → /regime
   └─ Global BULL, Sector BEAR? → LONG blocked by sector veto
```

**Solutions**:

**If Max Positions**:
```bash
# Close worst performer manually
/close <SYMBOL> <PORTFOLIO>

# Or wait for natural exit
```

**If Correlation Block**:
- **Crypto**: Only 1 crypto position allowed typically (0.90 threshold)
- **Stocks**: Lower threshold (0.70), can have 2-3 stocks
- **Solution**: Wait for current position to exit

**If Cooling Period**:
- Triggered after 3 consecutive losses
- Lasts 2 hours
- **Solution**: Wait or disable in config (`circuit_breakers.cooling_period_hours: 0`)

**If Circuit Breaker**:
- Daily loss (-2%), weekly loss (-5%), VIX > 35, portfolio heat > 6%
- **Solution**: Wait for reset (next day, Monday, VIX drop) or adjust thresholds

---

### Issue #2: IBKR Connection Failed

**Symptoms**:
```
ERROR - IBKR connection failed: [Errno 10061] No connection
WARNING - IBKR failed for AAPL, falling back to Yahoo
```

**Causes**:
1. IB Gateway not running
2. Wrong port in config.yaml
3. Client ID conflict
4. Network firewall blocking

**Solutions**:

**Check IB Gateway Running**:
```bash
# Windows
tasklist | findstr "ibgateway"

# If not running, start IB Gateway manually
```

**Verify Port**:
```yaml
# config.yaml
data_source:
  ibkr:
    port: 4002  # 4002=Gateway Paper, 7497=TWS Paper
```

**Check Client ID**:
- Each connection needs unique client_id (1-32)
- If you have multiple bots, use different IDs
- paper_trader_v3: client_id=1
- paper_trader_ib_live: client_id=11

**Test Connection**:
```bash
python -c "
from src.market_data.hybrid_fetcher import HybridFetcher
f = HybridFetcher()
print(f'IBKR available: {f.is_ibkr_available()}')
"
```

---

### Issue #3: Zombie Processes After Battery Loss

**Symptoms**:
- Bot says "already running" but not actually working
- Multiple Python processes in Task Manager
- Daemon won't start

**Cause**: Laptop battery died, Python processes didn't exit cleanly

**Two restart commands — choose the right one**:

| Command | Method | When to use |
|---------|--------|-------------|
| `--restart-all` | **PID-based**: reads PIDs from heartbeat files, kills only those specific processes, then restarts | Normal restarts (after code changes, config updates). Fast and targeted. |
| `--kill-zombies` | **Aggressive scan**: finds ALL python processes matching trading script names (process name matching) | After battery loss, hard crash, or when heartbeat PIDs are stale/wrong. |

**Normal restart (after code changes)**:
```bash
# PID-based: reads heartbeat files, kills only known PIDs, then restarts
python daemon_watchdog.py --restart-all
```

**After battery loss / hard crash**:
```bash
# Aggressive: scans ALL python processes matching trading script names
python daemon_watchdog.py --kill-zombies

# This finds and kills any python process running:
# - paper_trader_v4.py
# - ib_live_v4.py  (archived, but may still be running if not cleaned up)
# - telegram_daemon.py
# - Any orphaned Python trading processes
# Use this when PIDs in heartbeat files are stale or wrong.

# Then restart
python daemon_watchdog.py --restart-all
```

**Verification**:
```bash
# Check no zombies remain
python daemon_watchdog.py --status

# Should show:
# [OK] paper_trader_v4: Paper Trader V4
# [OK] telegram_daemon: Telegram Bot
```

---

### Issue #4: State File Corrupted

**Symptoms**:
```
ERROR - Failed to load state: Expecting property name
ERROR - json.decoder.JSONDecodeError: Unterminated string
```

**Cause**: Bot crashed during JSON write, file is corrupted

**Solution**:

**Option 1: Restore from Backup**
```bash
# Check if backup exists
ls -la data/paper_trading_v3.json.bak

# Restore
cp data/paper_trading_v3.json.bak data/paper_trading_v3.json

# Restart
python daemon_watchdog.py --restart paper_trader_v3
```

**Option 2: Restore from Automated Backup**
```bash
# List backups
ls -la backups/

# Restore specific backup
cp backups/v3_20260120_143000.json data/paper_trading_v3.json
```

**Option 3: Reset to Initial State**
```bash
# WARNING: Loses all trade history
python paper_trader_v3.py --reset

# Confirm with 'yes'
```

---

### Issue #5: Telegram Not Responding

**Symptoms**:
- `/status` command timeout
- No notifications received

**Diagnostic**:
```bash
# Check daemon status
python daemon_watchdog.py --status

# Check logs
tail -50 logs/telegram_daemon.log | grep ERROR

# Check heartbeat
cat data/state/heartbeat/telegram.json   # v3.133.0+ StateStore path
```

**Common Causes**:

**Daemon Crashed**:
```bash
# Restart
python daemon_watchdog.py --restart telegram_daemon

# Check logs for crash reason
tail -100 logs/telegram_daemon.log
```

**Persistent Keyboard Disappeared**:
- If the Telegram button keyboard vanishes, just send any command (e.g. `/status`, `/signals`).
- Any bot response now automatically re-sends the persistent keyboard.
- Previously this required sending `/start` specifically.

**Rate Limit Hit**:
```
WARNING - Rate limit: Please wait 2.0 seconds between commands
```
**Solution**: Wait 2 seconds between commands (configured in `telegram.command_cooldown`)

**State File Lock**:
```
WARNING - Timeout acquiring lock for data/paper_trading_v3.json
```
**Solution**: V3 daemon might be doing heavy I/O, retry in 10 seconds

---

### Issue #6: "No data" for Symbol

**Symptoms**:
```
WARNING - Failed to fetch data for AAPL: No data returned
WARNING - AAPL: Insufficient bars (got 20, need 50)
```

**Causes**:
1. Symbol delisted/invalid
2. Market closed (no recent data)
3. Data source error (IBKR/Yahoo)

**Solutions**:

**Check Symbol Validity**:
```bash
# Validate symbol
python scripts/weekly_symbol_validator.py --symbol AAPL

# Expected: "✅ AAPL: PASSED"
```

**Check Market Hours**:
```bash
/calendar

# If market closed, data might be stale
```

**Check Data Source**:
```bash
# Test Yahoo fallback
python -c "
from src.market_data.hybrid_fetcher import HybridFetcher
f = HybridFetcher()
df = f.fetch_data('AAPL', '5m', 100)
print(f'Got {len(df)} bars from {f.last_source_used}')
"
```

---

### Issue #7: High Fees Eating Profits

**Symptoms**:
- Positive unrealized P&L
- But total P&L is negative
- Fees seem too high

**Diagnostic**:
```bash
# Check fee calculation
/status

# Example:
# Realized  $   +50
# Unrealzd  $   +20
# Fees      $   -85  ← Too high?
# ─────────────────────
# Total     $   -15
```

**Causes**:
1. Too many small trades (commission > profit)
2. Wrong commission config for broker
3. Estimated exit fees included

**Solutions**:

**Check Commission Config**:
```yaml
# config.yaml
commissions:
  crypto:
    percentage: 0.0014  # 0.14% - verify with your broker
  stock:
    per_share: 0.005    # $0.005/share - IBKR Pro rate
```

**Verify Fee Calculation**:
```python
# Quick check
from src.fees import calculate_commission

# Crypto trade $2,000
fee_crypto = calculate_commission(2000, "crypto", shares=1)
print(f"Crypto fee: ${fee_crypto:.2f}")  # Should be ~$2.80

# Stock trade 100 shares @ $20 = $2,000
fee_stock = calculate_commission(2000, "stock", shares=100)
print(f"Stock fee: ${fee_stock:.2f}")  # Should be ~$1.80
```

**Understand "Total" includes estimated exit fees**:
- `Unrealized` is GROSS (price diff only)
- `Total` includes estimated exit fees for open positions
- This is intentional - shows realistic P&L if you closed now

---

### Issue #8: Position Sizes Too Small

**Symptoms**:
- Position size is 5% instead of expected 20%
- Shares calculation seems wrong

**Causes**:
1. VIX elevated → Position size reduced
2. Volatility regime → Position multiplier applied
3. CARVER portfolio → ATR risk sizing
4. Regime transition → Bull Late = 50% size

**Diagnostic**:
```bash
# Check VIX level
/regime

# Example output:
# VIX: 26.5 (ELEVATED)
# Position multiplier: 50%  ← This reduces size
```

**Solutions**:

**If VIX Elevated**:
- VIX 20-25: Normal
- VIX 25-30: 50% size (by design)
- VIX > 30: No entries

**If Not Desired**:
```yaml
# config.yaml - Disable VIX position sizing
vix_thresholds:
  elevated_position_mult: 1.0  # Was 0.50
  high_position_mult: 1.0      # Was 0.25
```

**If CARVER Portfolio**:
- CARVER uses ATR risk sizing (1% equity risk per trade)
- Lower ATR = larger position
- Higher ATR = smaller position
- This is intentional (volatility targeting)

---

### Issue #9: Trailing Stop Reset Too Often

**Symptoms**:
```
INFO - TRAILING_RESET: ETH-USD stop reset from $2,200 to $2,250
INFO - TRAILING_RESET: ETH-USD stop reset from $2,250 to $2,280
```

**Cause**: Signal-aware trailing V1 or V2 enabled for HYBRID/SMART/CARVER

**Check Current Config**:
```yaml
# config.yaml
signal_aware_trailing:
  enabled: true
  max_resets_per_position: 2   # Max 2 resets
  cooldown_minutes: 30         # Min 30 min between resets
```

**If Unwanted**:
```yaml
# Disable signal-aware trailing
signal_aware_trailing:
  enabled: false
```

**Or Tighten Reset Criteria**:
```yaml
signal_aware_trailing:
  min_score_for_reset: 35      # Higher score required (was 20)
  cooldown_minutes: 60         # Longer cooldown (was 30)
```

---

### Issue #10: JSON "Permission Denied" Error

**Symptoms**:
```
ERROR - [Errno 13] Permission denied: 'data/paper_trading_v3.json'
```

**Cause**: File lock held by another process

**Solution**:
```bash
# Kill zombies holding locks
python daemon_watchdog.py --kill-zombies

# Remove stale lock files
rm data/*.lock

# Restart
python daemon_watchdog.py --restart-all
```

**Prevention**:
- Always use `daemon_watchdog.py --stop-all` before manual restarts
- Don't kill processes with Task Manager (use watchdog)

---

### Issue #11: Decision Log Too Large

**Symptoms**:
- `data/v3_decisions.jsonl` is > 50 MB
- Git pushes are slow
- Disk space warning

**Cause**: JSONL grows ~5-10 MB/month with append-only pattern

**Solution**:

**Archive Old Decisions**:
```bash
# Create archive directory
mkdir -p archive/decisions

# Archive decisions older than 1 month
# (Manual - need to parse timestamps)
mv data/v3_decisions.jsonl archive/decisions/v3_decisions_$(date +%Y%m).jsonl

# Or compress
gzip data/v3_decisions.jsonl
mv data/v3_decisions.jsonl.gz archive/decisions/
```

**Automated Rotation** (if needed):
```bash
# Add to crontab (monthly)
0 0 1 * * cd ~/tradebot && mv data/v3_decisions.jsonl archive/decisions/v3_$(date +%Y%m).jsonl
```

---

### Issue #12: Telegram Notifications Delayed

**Symptoms**:
- Entry notification arrives 5+ minutes late
- `/status` doesn't show position immediately after "ENTRY" notification

**Cause**: Notification sent before `save_state()` completed, then scan crashed

**Diagnostic**:
```bash
# Check logs for crashes after ENTER
grep -A 5 '"type":"ENTER"' logs/paper_trader_v3.log | grep ERROR
```

**Solution**:
- **Already fixed** (Jan 19): `save_state()` called BEFORE notification
- If still happening, restart daemons:
```bash
python daemon_watchdog.py --restart-all
```

---

### Issue #13: Symbol Validation Failed

**Symptoms**:
```
❌ COMI.CA: FAILED - Only 28 bars (need 50)
⚠️ SHIB-USD: WARNING - Very low price ($0.000012)
```

**Cause**: Symbol delisted, low liquidity, or data quality issues

**Solution**:

**Remove Failed Symbol**:
```bash
# Automatically remove failed symbols
python scripts/weekly_symbol_validator.py --update-watchlist

# Or manually edit
nano data/validated_watchlist.json
# Remove symbol from appropriate list
```

**Re-validate After Removal**:
```bash
python scripts/weekly_symbol_validator.py --summary
```

---

### Issue #14: "KeyError: 'entry_price'" Crash

**Symptoms**:
```
ERROR - KeyError: 'entry_price'
Traceback: File "paper_trader_v3.py", line 2450, in _enter_position
```

**Cause**: Signal dict missing required fields

**Diagnostic**:
```bash
# Check recent signals
cat data/v3_signals.json | python -m json.tool | grep -A 10 "entry_price"
```

**Solution**:
- **Already fixed** (Jan 19): REDDIT now uses `sig.copy()` to preserve all fields
- If still happening:
```bash
# Restart with fresh signal generation
python daemon_watchdog.py --restart paper_trader_v3
```

---

### Issue #15: Config Changes Not Applied

**Symptoms**:
- Changed `config.yaml` value
- Bot still uses old value

**Cause**: Config loaded at startup only (no hot-reload for most values)

**Solution**:
```bash
# Restart daemons to reload config
python daemon_watchdog.py --restart-all

# Verify config loaded
grep "Config loaded" logs/paper_trader_v3.log | tail -1
```

**Exception**: ConfigWatcher supports hot-reload for some values
```python
# Check if hot-reload is enabled
from src.utils.automation import ConfigWatcher

watcher = ConfigWatcher()
print(f"Hot-reload enabled: {watcher.is_watching()}")
```

---

### Issue #16: Tests Failing After Code Change

**Symptoms**:
```
FAILED tests/test_reddit_strategy.py::test_orb_breakout - AssertionError
```

**Diagnostic**:
```bash
# Run failed test with verbose
pytest tests/test_reddit_strategy.py::test_orb_breakout -vvs

# Show locals on failure
pytest tests/test_reddit_strategy.py::test_orb_breakout --showlocals
```

**Common Causes**:

**Changed Default Value**:
- Test expects old default
- **Solution**: Update test to use new default

**Changed Return Type**:
- Test expects dict, now returns object
- **Solution**: Update test assertions

**Changed Logic**:
- Test is now invalid
- **Solution**: Update test logic or fix code

**Run All Tests**:
```bash
# After fix, run all tests
pytest

# Expected: ~3,778 passed in ~60s (9 slow tests deselected by default)
```

---

### Issue #16b: Pre-Commit Hook Failures (v3.79.0 Strict Linting)

**Symptoms**:
```
ruff.....................................................................Failed
mypy strict (src/)......................................................Failed
pyright strict (src/)...................................................Failed
```

**Context**: v3.79.0 added 12 pre-commit hooks with strict enforcement:
- **ruff**: 28 rule groups (E,W,F,I,UP,B,SIM,RUF,C4,PTH,DTZ,PERF,N,...)
- **mypy**: `--strict` on full `src/`
- **pyright**: strict mode on `src/`
- **pytest**: Quick subset check

**Common Fixes**:

**Ruff DTZ (datetime timezone)**:
```python
# WRONG — DTZ001: datetime.now() without tz
now = datetime.now()

# CORRECT
from datetime import UTC

now = datetime.now(tz=UTC)

# If comparing with tz-naive state file datetimes:
now = datetime.now(tz=UTC).replace(tzinfo=None)
```

**Ruff I001 (import sort)**:
```bash
# Auto-fix: ruff will sort imports automatically
ruff check --fix src/
```

**Mypy strict errors**:
```python
# WRONG — mypy strict requires explicit types
def calculate(value):
    return value * 2


# CORRECT
def calculate(value: float) -> float:
    return value * 2


# For Optional fields, check before use:
if entry.commission is not None:
    total += entry.commission
```

**Pyright strict errors**:
```python
# WRONG — pyright strict flags implicit Any
data = json.loads(text)  # type is Any

# CORRECT
data: dict[str, Any] = json.loads(text)
```

**Quick resolution**:
```bash
# Auto-fix what ruff can fix
ruff check --fix src/
ruff format src/

# Check mypy
python -m mypy src/ --strict --no-error-summary

# Check pyright
npx pyright src/

# Run all pre-commit hooks
pre-commit run --all-files

# If blocked on commit and fixes are trivial:
# (with user permission only)
git commit --no-verify -m "message"
```

**Per-file ignores**: Tests, backtests, and scripts have relaxed rules. See `pyproject.toml` `[tool.ruff.lint.per-file-ignores]` for the full list. Only `src/` enforces strict linting.

---

### Issue #17: HYBRID Equity Mismatch

**Symptoms**:
- HYBRID equity differs from expected
- HYBRID sizing behaves differently from SMART or CARVER alone

**Background (v3.127.0)**:
HYBRID uses **SMART entry filters** (A3 volume, static R:R >= 1.2) combined with **CARVER ATR+Kelly+Regime sizing**. There is no per-asset-class delegation — all instruments go through the same entry path and CARVER-based position sizer.

**Diagnostic**:
```bash
# Check HYBRID positions in V4 state
cat data/paper_trading_v4.json | python -c "
import json, sys
state = json.load(sys.stdin)
hybrid = state.get('hybrid', {}).get('positions', [])
for p in hybrid:
    print(f\"{p['symbol']:10} {p['direction']:5} shares={p['shares']:.2f}  entry={p['entry_price']:.4f}\")
"

# Check recent HYBRID decisions
grep '"portfolio":"hybrid"' data/v4_decisions.jsonl | tail -10
```

**Solution**:
- HYBRID applies SMART filters (A3 volume 1.3x, efficiency ratio 0.20) at entry
- Sizing uses `calculate_carver_size()` — ATR risk 1%, Half-Kelly after 20 trades, regime multiplier
- If HYBRID is holding fewer positions than expected, check regime multiplier (Bull Late / Bear Early = 0.5x reduces size, may fail min $200 value check)

---

### Issue #18: ORB Not Generating Signals

**Symptoms**:
- Time is 10:00 AM (within 2h window)
- Stock showing signals
- But no ORB signals for REDDIT

**Diagnostic**:
```bash
# Check recent REDDIT signals
grep '"portfolio":"reddit"' data/v3_decisions.jsonl | tail -10

# Look for "ORB" vs "SMA+MACD"
```

**Causes**:

**Outside ORB Window**:
- ORB only active first 2 hours (09:30-11:30 ET)
- After 11:30, REDDIT uses SMA10+MACD only

**No Breakout**:
- Price must break Opening Range high/low
- If price inside range, no ORB signal

**Volume Too Low**:
- Requires volume > 1.3x average
- Check: `grep "volume_confirmed" logs/paper_trader_v3.log`

**Crypto Symbol**:
- ORB disabled for crypto (no "market open")
- Crypto uses SMA10+MACD + Market Structure only

---

### Issue #19: Backtest Results Don't Match Production

**Symptoms**:
- Backtest shows +$2,000 P&L
- Live trading shows -$500 P&L
- Same portfolio, same symbols

**Causes**:
1. **Forward-looking bias** in backtest
2. **Data quality** differences (backtest vs live)
3. **Timing differences** (scan interval, fill delays)
4. **Slippage model** too optimistic

**Diagnostic**:

**Check Backtest Configuration**:
```python
# Was backtest using realistic fees?
# backtests/backtest_production_v2.py
COMMISSION_PCT = 0.0014  # Should match config.yaml
SLIPPAGE_PCT = 0.0002  # Should match config.yaml
```

**Compare Decision Logs**:
```bash
# Backtest decisions
cat backtests/output/decisions_backtest.jsonl | grep '"type":"ENTER"' | wc -l

# Live decisions
cat data/v3_decisions.jsonl | grep '"type":"ENTER"' | wc -l

# If backtest has 2x more entries → Overfitting or forward-looking bias
```

**Solution**:
- Run walk-forward validation: `python validation/walk_forward_validate.py --all`
- Check for overfitting (in-sample vs out-of-sample)
- Adjust expectations (backtests are optimistic)

---

### Issue #20: Circuit Breaker Won't Reset

**Symptoms**:
- Daily loss triggered yesterday
- New day started but still halted

**Diagnostic**:
```bash
# Check circuit breaker state
cat data/paper_trading_v3.json | python -c "
import json, sys
state = json.load(sys.stdin)
cb = state['circuit_breakers']
for key, val in cb.items():
    print(f'{key}: {val}')
"
```

**Causes**:

**Timestamp Not Updated**:
- Circuit breaker uses timestamps to check "next day"
- If system clock wrong, reset won't trigger

**Manual Reset**:
```python
# Reset circuit breaker manually
import json
from pathlib import Path

state_file = Path("data/paper_trading_v3.json")
state = json.loads(state_file.read_text())

# Reset all breakers
state["circuit_breakers"] = {
    "daily_loss": False,
    "weekly_loss": False,
    "max_drawdown": False,
    "vix_halt": False,
    "portfolio_heat": False,
}

state_file.write_text(json.dumps(state, indent=2))
```

**Verify Reset**:
```bash
python paper_trader_v3.py --status
# Should show: Circuit Breakers: ✅ All OK
```

---

## Error Message Reference

### Common ERROR Messages

| Error Message | Meaning | Solution |
|---------------|---------|----------|
| `No connection could be made (10061)` | IBKR not running | Start IB Gateway |
| `JSON decode error: Expecting property name` | Corrupted JSON | Restore from backup |
| `Permission denied` | File lock held | Kill zombies |
| `Insufficient bars (got 20, need 50)` | Not enough data | Check symbol validity |
| `Max positions (12/12)` | Portfolio full (V4: max 12) | Wait for exit or close manually |
| `Correlation with X (0.85 > 0.70)` | B1 filter triggered | Wait for position to close |
| `Cooling period active until HH:MM` | B2 filter after 3 losses | Wait or disable cooling |
| `Daily loss limit (-2.0%)` | Circuit breaker | Wait until next day |
| `VIX halt threshold (35.2 > 35)` | Market panic | Wait for VIX to drop |

### Common WARNING Messages

| Warning Message | Meaning | Action |
|-----------------|---------|--------|
| `IBKR failed for X, falling back to Yahoo` | IBKR unavailable | Normal - Yahoo used |
| `Bad tick detected: price $X` | Outlier removed | Normal - data cleaning |
| `Rate limit: wait 2.0s` | Too many Telegram commands | Wait 2 seconds |
| `Timeout acquiring lock` | File I/O contention | Retry in 10s |
| `Heartbeat age 305s (>300s)` | Daemon might be dead | Check daemon status |
| `Symbol X not in validated watchlist` | Symbol not validated | Run validator |

---

## Recovery Procedures

### Full System Recovery (After Crash/Battery Loss)

```bash
# Step 1: Kill all zombie processes (aggressive scan — needed after battery loss
# because heartbeat PIDs are stale)
python daemon_watchdog.py --kill-zombies

# Step 2: Check state file integrity
cat data/paper_trading_v4.json | python -m json.tool
# If error, restore from backup

# Step 3: Remove stale lock files
rm data/*.lock

# Step 4: Check heartbeat files
ls -la data/heartbeat*.json
# If timestamps > 5 min old, safe to restart

# Step 5: Restart all daemons (PID-based — safe now that zombies are cleared)
python daemon_watchdog.py --restart-all

# Step 6: Verify health
python daemon_watchdog.py --health-check

# Step 7: Monitor for 10 minutes
tail -f logs/paper_trader_v4.log
```

### State Corruption Recovery

```bash
# Step 1: Stop all daemons
python daemon_watchdog.py --stop-all

# Step 2: Backup current state (even if corrupted)
cp data/paper_trading_v3.json data/corrupted_$(date +%Y%m%d_%H%M%S).json

# Step 3: Try to restore from .bak
cp data/paper_trading_v3.json.bak data/paper_trading_v3.json

# Step 4: If no .bak, restore from automated backup
ls -la backups/
cp backups/v3_LATEST.json data/paper_trading_v3.json

# Step 5: If no backups, reset
python paper_trader_v3.py --reset

# Step 6: Restart
python daemon_watchdog.py --restart-all
```

---

## Diagnostic Commands Reference

### Quick Health Check

```bash
# One-liner full health check
python daemon_watchdog.py --health-check

# Checks:
# - Daemon status (running/dead)
# - Heartbeat age (<5 min)
# - Disk space (>1 GB free)
# - Memory usage (<80%)
# - Log file errors (last 100 lines)
```

### State Inspection

```bash
# View equity for all portfolios
cat data/paper_trading_v3.json | python -c "
import json, sys
state = json.load(sys.stdin)
for p in ['aggressive','conservative','hybrid','smart','carver','reddit']:
    print(f'{p:12} ${state[p][\"equity\"]:,.2f}')
"

# Count open positions
cat data/paper_trading_v3.json | python -c "
import json, sys
state = json.load(sys.stdin)
for p in ['aggressive','conservative','hybrid','smart','carver','reddit']:
    print(f'{p:12} {len(state[p][\"positions\"])} positions')
"
```

### Recent Activity

```bash
# Last 10 trades (any portfolio)
grep '"type":"EXIT"' data/v3_decisions.jsonl | tail -10 | python -m json.tool

# Last 10 entries
grep '"type":"ENTER"' data/v3_decisions.jsonl | tail -10 | python -m json.tool

# Skip reasons today
grep '"type":"SKIP"' data/v3_decisions.jsonl | grep "$(date +%Y-%m-%d)" | grep -o '"reason":"[^"]*"' | sort | uniq -c
```

---

## Performance Debugging

### Slow Scan Cycles

**Symptoms**:
```
INFO - ========== SCAN CYCLE END (45.2s) ==========
WARNING - Scan took longer than interval (45s > 30s expected)
```

**Diagnostic**:
```bash
# Profile performance
python scripts/profile_performance.py

# Shows breakdown:
# - UnifiedScorer: 15.2s (34%)
# - HybridFetcher: 25.8s (57%)
# - File I/O: 4.2s (9%)
```

**Solutions**:

**If HybridFetcher Slow**:
- Enable caching: `market_data_cache.enabled: true`
- Reduce symbols scanned
- Use Yahoo only (faster than IBKR)

**If UnifiedScorer Slow**:
- Too many indicators enabled
- Reduce indicator calculations (profile shows which)

**If File I/O Slow**:
- Decision log too large → Archive
- Too many backups → Clean old backups

---

## Related Documentation

- `docs/BUG_PREVENTION.md` - Recurring bug patterns
- `docs/configuration.md` - Config reference
- `CLAUDE.md` - Quick diagnostics commands
