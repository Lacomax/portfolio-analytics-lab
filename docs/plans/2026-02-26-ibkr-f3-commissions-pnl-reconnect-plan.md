# Phase 3: Smart Reconnection + Commission Reports + PnL Streaming

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Wire real IB commission reports to position state, stream IB account PnL for circuit breaker validation, and enhance reconnection with data-loss-aware re-subscription.

**Architecture:** Three independent features sharing the same config sync pattern (3-file: config.yaml + dataclasses.py + loader.py). Commission reports are extracted from `trade.fills[].commissionReport` after fill confirmation. PnL streaming uses `ib.reqPnL()` for real-time account-level P&L. Reconnection enhances existing 1100/1101/1102 handling with market data re-subscription on data loss.

**Tech Stack:** ib_async (IB API), Python dataclasses, existing IBPositionBridge/IBOrderState pattern

---

## Scope Adjustment from Original Design

**3.1 Reconnection**: Original design assumed this needed building from scratch. Research shows `_on_error()` in connector.py (line 926) already handles 1100/1101/1102 with deferred `_needs_reconnect` flag. **Reduced scope**: Only add a `_data_lost` flag (1101 vs 1102 distinction) and re-verify open orders after 1101 restoration.

**3.2 Commission Reports**: `IBOrderState` already has `ib_entry_commission`/`ib_exit_commission` fields (lines 74-75) that are never populated. `get_order_status()` already extracts `fill.commissionReport.commission` from `trade.fills`. **Implementation**: Add `get_real_commission()` method + wire into entry/exit executors post-fill.

**3.3 PnL Streaming**: No existing implementation. Add `ib.reqPnL()` subscription to connector, store on TraderState, use as supplementary circuit breaker validation.

---

### Task 1: Config Fields (3-file sync)

**Files:**
- Modify: `config.yaml`
- Modify: `src/config/dataclasses.py`
- Modify: `src/config/loader.py`

**Step 1: Add 3 config fields**

In `config.yaml` (after `use_native_trailing: true`):
```yaml
use_real_commissions: true     # Use IB commission reports when available
commission_report_timeout: 2   # Seconds to wait for IB commission report after fill
ib_pnl_streaming: true         # Subscribe to IB reqPnL for account-level P&L
```

In `src/config/dataclasses.py` IBLiveV4Config (after `use_native_trailing`):
```python
use_real_commissions: bool = True
commission_report_timeout: int = 2
ib_pnl_streaming: bool = True
```

In `src/config/loader.py` (after `use_native_trailing` .get()):
```python
use_real_commissions=c.get("use_real_commissions", True),
commission_report_timeout=c.get("commission_report_timeout", 2),
ib_pnl_streaming=c.get("ib_pnl_streaming", True),
```

**Step 2: Verify**
```bash
python -c "from src.config import get_config; c = get_config(); print(c.ib_live_v4.use_real_commissions, c.ib_live_v4.commission_report_timeout, c.ib_live_v4.ib_pnl_streaming)"
```
Expected: `True 2 True`

---

### Task 2: Commission Report Extraction (`src/ibkr/orders.py`)

**Files:**
- Modify: `src/ibkr/orders.py`
- Test: `tests/test_ib_entry_executor.py`

**Context:** `get_order_status()` (line 1245) already sums `fill.commissionReport.commission` from `trade.fills`. We need a focused method that extracts commission for a specific order with a timeout (commission reports arrive 0.5-2s after fill).

**Step 1: Add `get_real_commission()` method to OrderManager**

After `wait_for_fill()` (after line 1187):

```python
def get_real_commission(self, order_id: int, timeout: float = 2.0) -> float | None:
    """Extract real commission from IB fill reports.

    After a fill, IB sends commissionReport asynchronously (typically
    0.5-2s after fill). This polls until the report arrives or timeout.

    Args:
        order_id: Parent order ID.
        timeout: Max seconds to wait for commission report.

    Returns:
        Total commission in USD, or None if no report received.
    """
    start = _time.time()
    trade = self.active_orders.get(order_id)
    if not trade:
        # Check completed orders
        for ct in self.completed_orders:
            if ct.order.orderId == order_id:
                trade = ct
                break
    if not trade:
        return None

    while _time.time() - start < timeout:
        if trade.fills:
            total = sum(
                f.commissionReport.commission
                for f in trade.fills
                if f.commissionReport and f.commissionReport.commission < 1e6
            )
            if total > 0:
                return total
        try:
            self.ib.sleep(0.3)
        except Exception:
            _time.sleep(0.3)

    # Final check after timeout
    if trade.fills:
        total = sum(
            f.commissionReport.commission
            for f in trade.fills
            if f.commissionReport and f.commissionReport.commission < 1e6
        )
        if total > 0:
            return total
    return None
```

Note: IB sends commission `1e10` (1.7976931348623157e+308) as sentinel for "not yet available". The `< 1e6` guard filters these.

**Step 2: Add 2 tests**

In `tests/test_ib_entry_executor.py`, new class `TestRealCommission`:

```python
class TestRealCommission:
    """Test OrderManager.get_real_commission()."""

    def test_real_commission_extracted(self):
        """Commission extracted from trade fills."""
        from unittest.mock import MagicMock
        from src.ibkr.orders import OrderManager

        ib = MagicMock()
        ib.sleep = MagicMock(side_effect=lambda _: None)
        om = OrderManager.__new__(OrderManager)
        om.ib = ib
        om.active_orders = {}
        om.completed_orders = []

        # Create mock trade with fill + commission report
        fill = MagicMock()
        fill.commissionReport.commission = 1.25
        trade = MagicMock()
        trade.order.orderId = 100
        trade.fills = [fill]
        om.active_orders[100] = trade

        result = om.get_real_commission(100, timeout=0.5)
        assert result == 1.25

    def test_real_commission_filters_sentinel(self):
        """IB sentinel value (1e10) is filtered out."""
        from unittest.mock import MagicMock
        from src.ibkr.orders import OrderManager

        ib = MagicMock()
        ib.sleep = MagicMock(side_effect=lambda _: None)
        om = OrderManager.__new__(OrderManager)
        om.ib = ib
        om.active_orders = {}
        om.completed_orders = []

        fill = MagicMock()
        fill.commissionReport.commission = 1.7976931348623157e+308
        trade = MagicMock()
        trade.order.orderId = 101
        trade.fills = [fill]
        om.active_orders[101] = trade

        result = om.get_real_commission(101, timeout=0.5)
        assert result is None
```

**Step 3: Run tests**
```bash
python -m pytest tests/test_ib_entry_executor.py::TestRealCommission -x -v
```

---

### Task 3: Wire Commission to Entry Executor

**Files:**
- Modify: `src/ib_live/entry_executor.py`
- Test: `tests/test_ib_entry_executor.py`

**Context:** After `wait_for_fill()` returns True, we have a ~2s window before the next operation. Use this to fetch real commission. If available, overwrite the estimated commission on the Position and store on IBOrderState.

**Step 1: Add commission extraction after fill confirmation**

In `entry_executor.py`, after the fill confirmation block (around line 908-941, after bracket IDs are obtained and before bridge creation at line 943):

```python
    # ── Real commission (overwrite estimate if available) ──────────
    if not dry_run and order_manager and use_real_commissions:
        real_comm = order_manager.get_real_commission(
            parent_order_id, timeout=commission_report_timeout
        )
        if real_comm is not None:
            logger.info(
                "[ENTRY] %s: Real commission $%.4f (est: $%.4f)",
                symbol, real_comm, commission,
            )
            commission = real_comm
            position = dataclasses.replace(position, entry_commission=real_comm)
```

**Step 2: Add parameters to `execute_entry()` signature**

Add after `use_native_trailing: bool = False`:
```python
use_real_commissions: bool = False,
commission_report_timeout: int = 2,
```

**Step 3: Store real commission on bridge**

In bridge creation (line 946), add to IBOrderState:
```python
ib_entry_commission=commission if (not dry_run and order_manager) else 0.0,
```

**Step 4: Wire in `ib_live_v4.py`**

In `__init__`, add:
```python
self.use_real_commissions = ib_cfg.use_real_commissions
self.commission_report_timeout = ib_cfg.commission_report_timeout
```

In execute_entry call, add:
```python
use_real_commissions=self.use_real_commissions,
commission_report_timeout=self.commission_report_timeout,
```

**Step 5: Add `import dataclasses` at top of entry_executor.py** (needed for `dataclasses.replace()`)

**Step 6: Add 2 tests**

```python
class TestRealCommissionWiring:
    """Test real commission extraction in entry executor."""

    def test_real_commission_overwrites_estimate(self):
        """When real commission available, overwrites Position.entry_commission."""
        # Setup: order_manager.get_real_commission returns 1.50
        # Verify: position.entry_commission == 1.50 (not estimated)
        # Verify: bridge.orders.ib_entry_commission == 1.50

    def test_real_commission_fallback_to_estimate(self):
        """When real commission None, keeps estimated commission."""
        # Setup: order_manager.get_real_commission returns None
        # Verify: position.entry_commission == estimated value
```

**Step 7: Run tests**
```bash
python -m pytest tests/test_ib_entry_executor.py -x -q
```

---

### Task 4: PnL Streaming (`src/ibkr/connector.py` + `src/ib_live/trader_state.py`)

**Files:**
- Modify: `src/ibkr/connector.py`
- Modify: `src/ib_live/trader_state.py`
- Modify: `src/ib_live/connection_manager.py`
- Test: `tests/test_ib_entry_executor.py` (or new test file)

**Context:** `ib.reqPnL(account, modelCode)` subscribes to real-time account PnL. IB calls back with `(reqId, dailyPnL, unrealizedPnL, realizedPnL)`. We store these on TraderState for circuit breaker validation.

**Step 1: Add PnL fields to TraderState**

In `src/ib_live/trader_state.py`, add after `day_start_date`:
```python
# IB-reported PnL (from reqPnL streaming, None = not subscribed)
ib_daily_pnl: float | None = None
ib_unrealized_pnl: float | None = None
ib_realized_pnl: float | None = None
```

**Step 2: Add PnL subscription to connector**

In `src/ibkr/connector.py`, add new methods:

```python
def subscribe_pnl(self, on_pnl_update: Callable | None = None) -> int | None:
    """Subscribe to account-level PnL streaming via reqPnL.

    Args:
        on_pnl_update: Optional callback(daily_pnl, unrealized_pnl, realized_pnl)

    Returns:
        Request ID for cancellation, or None on failure.
    """
    if not self.is_connected():
        logger.error("Cannot subscribe PnL: not connected")
        return None
    try:
        self._pnl_callback = on_pnl_update
        self._pnl_req_id = self.ib.client.getReqId()
        account = self.account_id or ""
        self.ib.reqPnL(account, "")
        self.ib.pnlEvent += self._on_pnl_update
        logger.info("PnL streaming subscribed for account %s", account)
        return self._pnl_req_id
    except Exception:
        logger.warning("Failed to subscribe PnL", exc_info=True)
        return None

def _on_pnl_update(self, entry: Any) -> None:
    """Callback for reqPnL updates."""
    try:
        daily = entry.dailyPnL if hasattr(entry, 'dailyPnL') else None
        unrealized = entry.unrealizedPnL if hasattr(entry, 'unrealizedPnL') else None
        realized = entry.realizedPnL if hasattr(entry, 'realizedPnL') else None
        if self._pnl_callback:
            self._pnl_callback(daily, unrealized, realized)
    except Exception:
        logger.debug("PnL update error", exc_info=True)
```

**Step 3: Initialize PnL attributes in `__init__`**

```python
self._pnl_callback: Callable | None = None
self._pnl_req_id: int | None = None
```

**Step 4: Wire PnL subscription in connection_manager.py**

In `setup_order_manager()` (after OrderManager creation), add PnL subscription call. Or add a new `setup_pnl_streaming()` function:

```python
def setup_pnl_streaming(
    connector: IBKRConnector,
    state: TraderState,
    logger: logging.Logger,
) -> None:
    """Subscribe to IB account PnL streaming."""
    def on_pnl(daily: float | None, unrealized: float | None, realized: float | None) -> None:
        state.ib_daily_pnl = daily
        state.ib_unrealized_pnl = unrealized
        state.ib_realized_pnl = realized

    req_id = connector.subscribe_pnl(on_pnl_update=on_pnl)
    if req_id is not None:
        logger.info("PnL streaming active (reqId=%s)", req_id)
    else:
        logger.warning("PnL streaming not available — using calculated P&L only")
```

**Step 5: Call from ib_live_v4.py**

In `IBLiveTraderV4.__init__` or `run()`, after `setup_order_manager()`:
```python
if self.ib_pnl_streaming:
    setup_pnl_streaming(connector, self.state, self.logger)
```

Add to `__init__`:
```python
self.ib_pnl_streaming = ib_cfg.ib_pnl_streaming
```

**Step 6: Add 3 tests**

```python
class TestPnLStreaming:
    def test_pnl_callback_updates_state(self):
        """PnL callback writes to TraderState fields."""

    def test_pnl_subscription_failure_graceful(self):
        """Failed subscription logs warning, doesn't crash."""

    def test_pnl_fields_none_when_not_subscribed(self):
        """TraderState PnL fields are None by default."""
```

**Step 7: Run tests**
```bash
python -m pytest tests/test_ib_entry_executor.py -x -q
```

---

### Task 5: Reconnection Enhancement (1101 data-loss awareness)

**Files:**
- Modify: `src/ibkr/connector.py`
- Test: `tests/test_ib_entry_executor.py`

**Context:** The existing `_on_error()` (line 926) treats 1100 and 1101 the same (both set `_needs_reconnect`). 1102 is logged as info. The enhancement: distinguish 1101 (data lost) from 1102 (data maintained) by setting a `_data_lost_on_reconnect` flag. After reconnection in `ensure_connected()`, if data was lost, re-verify open orders.

**Step 1: Add `_data_lost_on_reconnect` flag**

In `__init__` (near `_needs_reconnect`):
```python
self._data_lost_on_reconnect: bool = False
```

**Step 2: Set flag in `_on_error()`**

In the 1100/1101 handler (line 926-933):
```python
if errorCode in critical_errors and self.auto_reconnect and not self._reconnecting:
    self._needs_reconnect = True
    self._data_lost_on_reconnect = errorCode == 1101  # 1101 = data lost
    logger.error(
        "Critical error %d detected — deferred reconnect "
        "flag set (data_lost=%s, will reconnect on next ensure_connected())",
        errorCode,
        self._data_lost_on_reconnect,
    )
```

For 1102 in the info_codes section, explicitly clear the flag:
```python
if errorCode == 1102:
    self._data_lost_on_reconnect = False  # Data maintained
```

**Step 3: Expose flag for caller**

Add a property:
```python
@property
def data_lost_on_reconnect(self) -> bool:
    """True if last reconnect was 1101 (data lost), False if 1102 (maintained)."""
    return self._data_lost_on_reconnect
```

**Step 4: Clear flag after reconnection**

In `ensure_connected()`, after successful `self.connect()` (line 508):
```python
try:
    result = self.connect()
    if result and self._data_lost_on_reconnect:
        logger.warning("[RECONNECT] Data lost (1101) — callers should re-verify orders")
    self._data_lost_on_reconnect = False  # Reset after reconnect
    return result
except IBKRConnectionError as e:
    ...
```

**Step 5: Add 2 tests**

```python
class TestReconnectionDataLoss:
    def test_1101_sets_data_lost_flag(self):
        """Error 1101 sets _data_lost_on_reconnect = True."""

    def test_1102_clears_data_lost_flag(self):
        """Error 1102 keeps _data_lost_on_reconnect = False."""
```

**Step 6: Run tests**
```bash
python -m pytest tests/test_ib_entry_executor.py -x -q
```

---

### Task 6: PnL Divergence Logging in Scanner

**Files:**
- Modify: `src/ib_live/scanner.py`
- Test: inline verification

**Context:** When IB PnL streaming is active, log a warning if IB's daily PnL diverges from our calculated daily PnL by more than 2%. This is monitoring only — no behavior change.

**Step 1: Add divergence check in `_can_enter()`**

After the daily loss limit check (line 413), add:
```python
# Log IB PnL divergence for monitoring (no behavior change)
if hasattr(state, 'ib_daily_pnl') and state.ib_daily_pnl is not None:
    our_daily = equity - day_start_equity
    ib_daily = state.ib_daily_pnl
    if abs(our_daily) > 10 and abs(our_daily - ib_daily) / abs(our_daily) > 0.20:
        _log.warning(
            "[PNL_DIVERGENCE] Our daily=$%.2f vs IB daily=$%.2f (%.0f%% diff)",
            our_daily, ib_daily,
            abs(our_daily - ib_daily) / abs(our_daily) * 100,
        )
```

This is passive monitoring — warns when our calculated PnL vs IB's streaming PnL differ by >20%. Helps catch equity calculation bugs.

---

### Task 7: Documentation + Commit

**Files:**
- Modify: `docs/CHANGELOG.md`
- Modify: `CLAUDE.md`

**Step 1: CHANGELOG entry**

```markdown
## v3.96.0 (2026-02-26) — Phase 3: Real Commissions + PnL Streaming + Reconnect Enhancement

### Added
- **Real IB commission reports**: After fill, `get_real_commission()` extracts actual commission from `trade.fills[].commissionReport` (2s timeout). Overwrites estimated commission on Position when available. Stored on `IBOrderState.ib_entry_commission`. Config: `use_real_commissions: true`, `commission_report_timeout: 2`.
- **IB PnL streaming**: `connector.subscribe_pnl()` subscribes to `ib.reqPnL()` for real-time account-level daily/unrealized/realized P&L. Stored on TraderState. Scanner logs divergence warning when IB vs calculated PnL differ >20%. Config: `ib_pnl_streaming: true`.
- **Reconnection data-loss awareness**: Error 1101 (data lost) sets `_data_lost_on_reconnect` flag, distinguishing from 1102 (data maintained). Logged after reconnection for callers to re-verify orders.
```

**Step 2: CLAUDE.md "Recent Major Updates"**

Replace oldest entry with v3.96.0.

**Step 3: Full verification**
```bash
ruff format <files>
ruff check <files>
mypy --strict <files>
python -m pytest -x -q
```

**Step 4: Commit**
```bash
git add -A --ignore-errors
git commit -m "feat: Phase 3 — Real IB commissions + PnL streaming + reconnect enhancement (v3.96.0)"
```

---

## Files Modified Summary

| File | Change |
|------|--------|
| `config.yaml` | 3 new fields |
| `src/config/dataclasses.py` | 3 new fields |
| `src/config/loader.py` | 3 new .get() calls |
| `src/ibkr/orders.py` | `get_real_commission()` method (~35 LOC) |
| `src/ibkr/connector.py` | `subscribe_pnl()` + `_on_pnl_update()` + `_data_lost_on_reconnect` flag (~40 LOC) |
| `src/ibkr/position_bridge.py` | No change (fields already exist) |
| `src/ib_live/trader_state.py` | 3 new PnL fields |
| `src/ib_live/entry_executor.py` | Real commission extraction post-fill (~15 LOC) |
| `src/ib_live/connection_manager.py` | `setup_pnl_streaming()` function (~15 LOC) |
| `src/ib_live/scanner.py` | PnL divergence logging (~8 LOC) |
| `ib_live_v4.py` | Config wiring + PnL streaming call |
| `tests/test_ib_entry_executor.py` | ~9 new tests |
| `docs/CHANGELOG.md` | v3.96.0 entry |
| `CLAUDE.md` | Update recent changes |
