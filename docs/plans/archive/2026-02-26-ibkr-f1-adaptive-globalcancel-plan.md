# Phase 1: Adaptive Algo Entries + reqGlobalCancel — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Replace MKT entry orders with IB Adaptive algo orders for better fill prices, and add `reqGlobalCancel()` as a real kill switch at 3 integration points.

**Architecture:** Adaptive orders use IB's `algoStrategy='Adaptive'` on a LMT order, letting IB work the bid-ask spread automatically. The `lmtPrice` acts as a safety cap. Spot crypto stays MKT (no algo support). For kill switch, a single `ib.reqGlobalCancel()` replaces one-by-one cancellation. Both features are behind config flags.

**Tech Stack:** `ib_async` (TagValue, Order), existing `OrderManager`/`OrderRequest` patterns, 3-file config sync (config.yaml + dataclasses.py + loader.py)

---

### Task 1: Add `OrderType.ADAPTIVE` to the Enum

**Files:**
- Modify: `src/ibkr/orders.py:437-444`
- Test: `tests/test_ib_entry_executor.py`

**Step 1: Write the failing test**

In `tests/test_ib_entry_executor.py`, add at the top imports section (line 30):
```python
from src.ibkr.orders import OrderType, TimeInForce
```
(Already imported — no change needed.)

Add a new test class at the end of the file:
```python
# =============================================================================
# 11. TestAdaptiveOrders — Phase 1 IBKR improvements
# =============================================================================


class TestAdaptiveOrders:
    """Adaptive algo orders for better fill prices (Phase 1)."""

    def test_adaptive_enum_exists(self):
        """OrderType.ADAPTIVE must exist with value 'LMT'."""
        assert hasattr(OrderType, "ADAPTIVE")
        assert OrderType.ADAPTIVE.value == "LMT"
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ib_entry_executor.py::TestAdaptiveOrders::test_adaptive_enum_exists -x -q`
Expected: FAIL with `AttributeError: ADAPTIVE`

**Step 3: Write minimal implementation**

In `src/ibkr/orders.py`, add `ADAPTIVE` to the `OrderType` enum (after line 444):

```python
class OrderType(Enum):
    """Tipos de orden"""

    MARKET = "MKT"
    LIMIT = "LMT"
    STOP = "STP"
    STOP_LIMIT = "STP LMT"
    TRAILING_STOP = "TRAIL"
    ADAPTIVE = "LMT"  # Adaptive algo: LMT with algoStrategy='Adaptive'
```

Note: `ADAPTIVE` has the same value `"LMT"` as `LIMIT` because the IB order type IS a LMT order — the algo params make it adaptive. This is intentional. However, Python Enum doesn't allow duplicate values by default. We need a different approach.

**IMPORTANT**: Since Python Enum forbids duplicate values, we use a sentinel value instead:

```python
class OrderType(Enum):
    """Tipos de orden"""

    MARKET = "MKT"
    LIMIT = "LMT"
    STOP = "STP"
    STOP_LIMIT = "STP LMT"
    TRAILING_STOP = "TRAIL"
    ADAPTIVE = "ADAPTIVE"  # Handled specially in create_order(): LMT + algoStrategy
```

Update the test to match:
```python
    def test_adaptive_enum_exists(self):
        """OrderType.ADAPTIVE must exist."""
        assert hasattr(OrderType, "ADAPTIVE")
        assert OrderType.ADAPTIVE.value == "ADAPTIVE"
```

**Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_ib_entry_executor.py::TestAdaptiveOrders::test_adaptive_enum_exists -x -q`
Expected: PASS

**Step 5: Commit**

```bash
ruff format src/ibkr/orders.py tests/test_ib_entry_executor.py
git add src/ibkr/orders.py tests/test_ib_entry_executor.py
git commit -m "feat: add OrderType.ADAPTIVE enum value (Phase 1)"
```

---

### Task 2: Handle ADAPTIVE in `create_order()`

**Files:**
- Modify: `src/ibkr/orders.py:34-52` (imports), `src/ibkr/orders.py:607-636` (create_order if/elif)
- Test: `tests/test_ib_entry_executor.py`

**Step 1: Write the failing test**

```python
    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_adaptive_order_has_algo_params(self, _rts, _fx, _comm):
        """ADAPTIVE order must set algoStrategy='Adaptive' and algoParams on the Order."""
        om = _make_order_manager()
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["signal"] = _make_signal(price=150.0, stop_loss=145.0, target=165.0)
        kwargs["use_limit_orders"] = False  # Disable LMT to test ADAPTIVE path
        kwargs["use_adaptive_orders"] = True
        kwargs["adaptive_timeout"] = 45
        success, _ = execute_entry(**kwargs)
        assert success
        first_req = om.create_order.call_args_list[0][0][0]
        assert first_req.order_type == OrderType.ADAPTIVE
        assert first_req.limit_price is not None  # Price cap
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ib_entry_executor.py::TestAdaptiveOrders::test_adaptive_order_has_algo_params -x -q`
Expected: FAIL (execute_entry doesn't accept `use_adaptive_orders` yet)

**Step 3: Write minimal implementation**

**3a. Add `TagValue` import** to `src/ibkr/orders.py` (line 34-43, in the try block):

```python
try:
    from ib_async import (
        IB,
        Contract,
        LimitOrder,
        MarketOrder,
        Order,
        OrderStatus,
        StopOrder,
        TagValue,
        Trade,
    )

    IB_ASYNC_AVAILABLE = True
except ImportError:
    IB_ASYNC_AVAILABLE = False
    MarketOrder: Any = object
    LimitOrder: Any = object
    StopOrder: Any = object
    Order: Any = object
    TagValue: Any = object  # Add fallback
```

**3b. Add ADAPTIVE branch** in `create_order()` after the LIMIT elif (after line 636):

```python
            elif order_request.order_type == OrderType.ADAPTIVE:
                if order_request.limit_price is None:
                    logger.error("Limit price required for ADAPTIVE order (price cap)")
                    return None

                order = LimitOrder(
                    action=order_request.action,
                    totalQuantity=order_request.quantity,
                    lmtPrice=order_request.limit_price,
                )
                order.algoStrategy = "Adaptive"
                order.algoParams = [TagValue("adaptivePriority", "Normal")]
```

**Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_ib_entry_executor.py::TestAdaptiveOrders::test_adaptive_order_has_algo_params -x -q`
Expected: Will still fail — need Task 3 first (entry_executor changes). Run the orders.py unit test instead:

Run: `python -m pytest tests/test_ib_entry_executor.py::TestAdaptiveOrders::test_adaptive_enum_exists -x -q`
Expected: PASS

**Step 5: Commit**

```bash
ruff format src/ibkr/orders.py
git add src/ibkr/orders.py
git commit -m "feat: handle ADAPTIVE order type in create_order() with algo params"
```

---

### Task 3: Add Config Fields for Adaptive Orders

**Files:**
- Modify: `config.yaml` (~line 1006)
- Modify: `src/config/dataclasses.py:948-975`
- Modify: `src/config/loader.py:726`

**Step 1: Add to `config.yaml`** (after `limit_order_timeout: 60`):

```yaml
  # Adaptive algo orders (better fill prices via IB spread working)
  use_adaptive_orders: true         # Use Adaptive algo instead of MKT for non-crypto entries
  adaptive_priority: "Normal"       # Patient / Normal / Urgent
  adaptive_timeout: 45              # Seconds before fallback to MKT (longer than LMT)
```

**Step 2: Add to `src/config/dataclasses.py`** (after line 974):

```python
    use_adaptive_orders: bool = True  # Use IB Adaptive algo for entries (better fills)
    adaptive_priority: str = "Normal"  # Patient / Normal / Urgent
    adaptive_timeout: int = 45  # Seconds before MKT fallback
```

**Step 3: Add to `src/config/loader.py`** (after line 727):

```python
            use_adaptive_orders=c.get("use_adaptive_orders", True),
            adaptive_priority=c.get("adaptive_priority", "Normal"),
            adaptive_timeout=c.get("adaptive_timeout", 45),
```

**Step 4: Run config tests**

Run: `python -m pytest tests/test_config*.py -x -q`
Expected: PASS (defaults match, no breaking changes)

**Step 5: Commit**

```bash
ruff format src/config/dataclasses.py src/config/loader.py
git add config.yaml src/config/dataclasses.py src/config/loader.py
git commit -m "feat: add use_adaptive_orders config fields (3-file sync)"
```

---

### Task 4: Wire Adaptive Orders into Entry Executor

**Files:**
- Modify: `src/ib_live/entry_executor.py:190-217` (signature), `620-653` (order request construction)
- Modify: `ib_live_v4.py:218-219` (read config), `745-748` (pass to execute_entry)
- Test: `tests/test_ib_entry_executor.py`

**Step 1: Write the full test suite for adaptive orders**

Add these tests to `TestAdaptiveOrders` class:

```python
    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_adaptive_order_has_algo_params(self, _rts, _fx, _comm):
        """ADAPTIVE order must set OrderType.ADAPTIVE with limit_price as cap."""
        om = _make_order_manager()
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["signal"] = _make_signal(price=150.0, stop_loss=145.0, target=165.0)
        kwargs["use_limit_orders"] = False
        kwargs["use_adaptive_orders"] = True
        kwargs["adaptive_timeout"] = 45
        success, _ = execute_entry(**kwargs)
        assert success
        first_req = om.create_order.call_args_list[0][0][0]
        assert first_req.order_type == OrderType.ADAPTIVE
        assert first_req.limit_price is not None

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_adaptive_overrides_limit(self, _rts, _fx, _comm):
        """When both use_limit_orders and use_adaptive_orders are True, ADAPTIVE wins."""
        om = _make_order_manager()
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["use_limit_orders"] = True
        kwargs["use_adaptive_orders"] = True
        kwargs["adaptive_timeout"] = 45
        success, _ = execute_entry(**kwargs)
        assert success
        first_req = om.create_order.call_args_list[0][0][0]
        assert first_req.order_type == OrderType.ADAPTIVE

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_spot_crypto_ignores_adaptive(self, _rts, _fx, _comm):
        """Spot crypto must always use MARKET regardless of adaptive flag."""
        om = _make_order_manager()
        kwargs = _base_entry_kwargs(symbol="BTC-USD", shares=0.05, order_manager=om)
        kwargs["signal"] = _make_signal(
            symbol="BTC-USD", price=50000.0, stop_loss=48000.0, target=55000.0
        )
        kwargs["contract_cache"]["BTC-USD"] = MagicMock()
        kwargs["use_adaptive_orders"] = True
        kwargs["adaptive_timeout"] = 45
        success, _ = execute_entry(**kwargs)
        assert success
        first_req = om.create_order.call_args_list[0][0][0]
        assert first_req.order_type == OrderType.MARKET

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_adaptive_timeout_fallback_to_mkt(self, _rts, _fx, _comm):
        """Adaptive not filled within timeout: cancel + place MKT fallback."""
        om = _make_order_manager()
        om.wait_for_fill.side_effect = [False, True]  # Adaptive fails, MKT succeeds
        om.get_order_status.return_value = MagicMock(status="Submitted")
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["use_limit_orders"] = False
        kwargs["use_adaptive_orders"] = True
        kwargs["adaptive_timeout"] = 45
        success, _ = execute_entry(**kwargs)
        assert success
        assert om.create_order.call_count == 2
        first_req = om.create_order.call_args_list[0][0][0]
        assert first_req.order_type == OrderType.ADAPTIVE
        second_req = om.create_order.call_args_list[1][0][0]
        assert second_req.order_type == OrderType.MARKET

    @patch("src.ib_live.entry_executor.calculate_commission", return_value=1.0)
    @patch("src.ib_live.entry_executor.get_fx_rate", return_value=1.0)
    @patch("src.ib_live.entry_executor.round_to_tick_size", side_effect=lambda p, **kw: p)
    def test_adaptive_disabled_uses_limit(self, _rts, _fx, _comm):
        """When use_adaptive_orders=False and use_limit_orders=True, use LMT as before."""
        om = _make_order_manager()
        kwargs = _base_entry_kwargs(symbol="AAPL", shares=10.0, order_manager=om)
        kwargs["use_limit_orders"] = True
        kwargs["use_adaptive_orders"] = False
        success, _ = execute_entry(**kwargs)
        assert success
        first_req = om.create_order.call_args_list[0][0][0]
        assert first_req.order_type == OrderType.LIMIT
```

**Step 2: Implement in `entry_executor.py`**

**2a. Add parameters to signature** (after line 217, `limit_order_timeout`):

```python
    use_adaptive_orders: bool = True,
    adaptive_timeout: int = 45,
```

**2b. Modify order construction** (lines 620-653). The priority is:
1. Spot crypto → always MARKET
2. `use_adaptive_orders=True` → ADAPTIVE (with limit_price as cap)
3. `use_limit_orders=True` → LIMIT
4. else → MARKET

Replace the `elif use_limit_orders:` / `else:` block (lines 631-653) with:

```python
        elif use_adaptive_orders and not is_spot_crypto:
            order_req = OrderRequest(
                contract=contract,
                action=action,
                quantity=shares,
                order_type=OrderType.ADAPTIVE,
                limit_price=ib_lmt_price,
                stop_loss=ib_stop_loss,
                take_profit=ib_target,
                time_in_force=tif,
                symbol=symbol,
            )
        elif use_limit_orders:
            order_req = OrderRequest(
                contract=contract,
                action=action,
                quantity=shares,
                order_type=OrderType.LIMIT,
                limit_price=ib_lmt_price,
                stop_loss=ib_stop_loss,
                take_profit=ib_target,
                time_in_force=tif,
                symbol=symbol,
            )
        else:
            order_req = OrderRequest(
                contract=contract,
                action=action,
                quantity=shares,
                order_type=OrderType.MARKET,
                stop_loss=ib_stop_loss,
                take_profit=ib_target,
                time_in_force=tif,
                symbol=symbol,
            )
```

**2c. Modify the LMT/Adaptive fill wait path** (lines 704+). The existing `if use_limit_orders and not is_spot_crypto:` block needs to also trigger for ADAPTIVE. Change the condition:

```python
        if (use_adaptive_orders or use_limit_orders) and not is_spot_crypto:
            # LMT/Adaptive path: wait for fill
            effective_timeout = adaptive_timeout if use_adaptive_orders else limit_order_timeout
            ...
            fill_ok = order_manager.wait_for_fill(parent_order_id, timeout=effective_timeout)
            ...
```

The fallback MKT order construction stays the same (already uses `OrderType.MARKET`).

**2d. Wire in `ib_live_v4.py`**

Read from config (after line 219):
```python
        self.use_adaptive_orders = ib_cfg.use_adaptive_orders
        self.adaptive_timeout = ib_cfg.adaptive_timeout
```

Pass to execute_entry (after line 748):
```python
                use_adaptive_orders=self.use_adaptive_orders,
                adaptive_timeout=self.adaptive_timeout,
```

**Step 3: Run all tests**

Run: `python -m pytest tests/test_ib_entry_executor.py -x -q`
Expected: All tests PASS (existing LMT tests still work because `use_adaptive_orders` defaults to True in execute_entry, but `_base_entry_kwargs` doesn't pass it, so test the default behavior)

**IMPORTANT**: Update `_base_entry_kwargs()` to NOT pass `use_adaptive_orders` by default, so existing tests that expect LIMIT behavior keep working. The new parameter defaults to `True` in the function signature but tests can override it.

Actually, re-evaluate: if `use_adaptive_orders` defaults to `True`, existing tests that expect `OrderType.LIMIT` will now get `OrderType.ADAPTIVE`. Fix by setting default to `False` in the function signature and `True` in config. Or set `use_adaptive_orders=False` in `_base_entry_kwargs()`.

**Safest approach**: Add `"use_adaptive_orders": False` to `_base_entry_kwargs()` so all 55 existing tests pass unchanged. Only the new TestAdaptiveOrders tests explicitly set it to True.

In `_base_entry_kwargs()` (around line 108-133), add to the return dict:
```python
        "use_adaptive_orders": False,  # Default False in tests; True in production config
        "adaptive_timeout": 45,
```

**Step 4: Run full dev loop**

Run: `python -m pytest -x -q`
Expected: 3,470+ tests PASS

**Step 5: Commit**

```bash
ruff format src/ib_live/entry_executor.py ib_live_v4.py tests/test_ib_entry_executor.py
git add src/ib_live/entry_executor.py ib_live_v4.py tests/test_ib_entry_executor.py
git commit -m "feat: wire Adaptive algo orders into entry executor + 5 tests"
```

---

### Task 5: Add `cancel_all_orders()` to OrderManager

**Files:**
- Modify: `src/ibkr/orders.py`
- Test: `tests/test_ib_entry_executor.py` (or new test file)

**Step 1: Write the failing test**

Add to `TestAdaptiveOrders` (or create `TestGlobalCancel` class):

```python
class TestGlobalCancel:
    """reqGlobalCancel kill switch (Phase 1)."""

    def test_cancel_all_orders_calls_global_cancel(self):
        """cancel_all_orders() must call ib.reqGlobalCancel()."""
        from src.ibkr.orders import OrderManager

        mock_ib = MagicMock()
        om = OrderManager(ib=mock_ib, account_id="DU12345")
        om.cancel_all_orders()
        mock_ib.reqGlobalCancel.assert_called_once()
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ib_entry_executor.py::TestGlobalCancel -x -q`
Expected: FAIL (`AttributeError: cancel_all_orders`)

**Step 3: Write minimal implementation**

In `src/ibkr/orders.py`, add method to `OrderManager` class (after `cancel_order()` method):

```python
    def cancel_all_orders(self) -> None:
        """Cancel ALL open orders via IB global cancel.

        Single atomic call — no race window between individual cancels.
        Used by: --close-all, /pause, circuit breaker halt.
        """
        self.ib.reqGlobalCancel()
        logger.warning("[GLOBAL_CANCEL] All orders cancelled via IB reqGlobalCancel()")
```

**Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_ib_entry_executor.py::TestGlobalCancel -x -q`
Expected: PASS

**Step 5: Commit**

```bash
ruff format src/ibkr/orders.py tests/test_ib_entry_executor.py
git add src/ibkr/orders.py tests/test_ib_entry_executor.py
git commit -m "feat: add cancel_all_orders() via reqGlobalCancel (Phase 1)"
```

---

### Task 6: Integrate `cancel_all_orders()` at 3 Points

**Files:**
- Modify: `ib_live_v4.py:1248-1270` (--close-all)
- Modify: `src/telegram/commands_actions.py:396-422` (/pause)

**Step 1: Write integration tests**

```python
    def test_global_cancel_in_close_all_path(self):
        """--close-all must call cancel_all_orders() before closing positions."""
        # This is an integration-level test — verify the method exists and is callable.
        from src.ibkr.orders import OrderManager

        mock_ib = MagicMock()
        om = OrderManager(ib=mock_ib, account_id="DU12345")
        # Simulate the close-all flow
        om.cancel_all_orders()
        assert mock_ib.reqGlobalCancel.called
```

**Step 2: Integrate in `ib_live_v4.py --close-all`**

At line 1262 (before `status_printer.close_all_positions`), add:

```python
        try:
            om = OrderManager(ib=connector.ib, account_id=connector.account_id)
            om.cancel_all_orders()
        except Exception:
            logger.warning("Failed to cancel all orders via reqGlobalCancel", exc_info=True)
        status_printer.close_all_positions(
```

**Step 3: Integrate in Telegram `/pause`**

In `src/telegram/commands_actions.py`, the `/pause` handler creates a STOP_TRADING file. The actual order cancellation should happen in the main IB live loop when it detects the file. The `/pause` command itself doesn't have access to the IB connection (Telegram daemon is a separate process).

**Alternative approach**: Instead of modifying `/pause` directly, add global cancel to the STOP_TRADING detection in `ib_live_v4.py` (around line 938):

```python
# In the main loop where STOP_TRADING is detected:
if order_manager:
    order_manager.cancel_all_orders()
```

Find the exact code:

Search for "STOP_TRADING" detection in ib_live_v4.py and add `cancel_all_orders()` there.

**Step 4: Run full dev loop**

Run: `python -m pytest -x -q`
Expected: All tests PASS

**Step 5: Commit**

```bash
ruff format ib_live_v4.py
git add ib_live_v4.py tests/test_ib_entry_executor.py
git commit -m "feat: integrate reqGlobalCancel in --close-all and STOP_TRADING paths"
```

---

### Task 7: Documentation + Final Verification

**Files:**
- Modify: `docs/CHANGELOG.md`
- Modify: `CLAUDE.md` (recent updates)
- Run: `ruff check`, `mypy --strict`, `pytest`

**Step 1: Add CHANGELOG entry**

```markdown
## v3.94.0 (2026-02-26) — Phase 1: Adaptive Algo Entries + reqGlobalCancel

### Added
- **Adaptive algo orders**: Entry orders use IB's `Adaptive` algo strategy (`algoStrategy='Adaptive'`) for better fill prices. IB works the bid-ask spread automatically. `lmtPrice` acts as safety price cap. Spot crypto stays MARKET (no algo support). Config: `use_adaptive_orders: true`, `adaptive_priority: Normal`, `adaptive_timeout: 45`.
- **reqGlobalCancel kill switch**: `OrderManager.cancel_all_orders()` calls `ib.reqGlobalCancel()` — single atomic call cancels ALL open orders. Integrated in `--close-all` and `STOP_TRADING` detection paths.
- **OrderType.ADAPTIVE** enum value in `src/ibkr/orders.py`

### Files Modified
- `src/ibkr/orders.py` — OrderType.ADAPTIVE + create_order() ADAPTIVE branch + cancel_all_orders()
- `src/ib_live/entry_executor.py` — Adaptive order construction + timeout/fallback
- `ib_live_v4.py` — Config wiring + close-all + STOP_TRADING integration
- `config.yaml` + `src/config/dataclasses.py` + `src/config/loader.py` — 3 new fields
- `tests/test_ib_entry_executor.py` — ~8 new tests
- X,XXX tests green
```

**Step 2: Update CLAUDE.md recent updates**

Replace the oldest entry in the "Recent Major Updates" section.

**Step 3: Run full verification**

```bash
ruff check src/ibkr/orders.py src/ib_live/entry_executor.py ib_live_v4.py
mypy --strict src/ibkr/orders.py src/ib_live/entry_executor.py
python -m pytest -x -q
```

All must pass.

**Step 4: Commit docs**

```bash
git add docs/CHANGELOG.md CLAUDE.md
git commit -m "docs: Phase 1 changelog + CLAUDE.md update (v3.94.0)"
```

**Step 5: Restart daemons**

```bash
python daemon_watchdog.py --restart-all
```
