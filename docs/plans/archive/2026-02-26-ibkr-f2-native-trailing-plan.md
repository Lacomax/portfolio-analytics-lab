# Phase 2: Native Trailing Stops + Tiered Modification — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Replace software-managed trailing stops (60s latency gap) with IB native `TRAIL` orders that track server-side in real-time. Exit engine only intervenes for tier changes and breakeven transitions.

**Architecture:** At entry, bracket SL child uses `TRAIL` (orderType="TRAIL", auxPrice=atr*multiplier) instead of `STP`. IB tracks highest price and maintains trail distance automatically. Exit engine runs every 60s for: (1) tier change detection → modify auxPrice, (2) breakeven → cancel TRAIL + place STP at entry, (3) failure recovery. Spot crypto stays software-managed (IB Error 10292).

**Tech Stack:** `ib_async` Order objects, existing `OrderManager.modify_order()` pattern, `evaluate_exit()` unchanged (still computes position.trailing_stop for paper trading).

---

## Current Architecture

```
evaluate_exit() [60s loop, mutates position.trailing_stop]
  ↓
sync_stop_to_ib()
  ↓
modify_order(sl_order_id, new_stop_price=X)  ← Static STP, 60s latency gap
```

## Phase 2 Architecture

```
evaluate_exit() [60s loop, still mutates position.trailing_stop for paper trading]
  ↓
IF native trailing:
  _maybe_tighten_trailing()              ← Only on tier change/breakeven
    ↓
    modify_trailing_amount(sl_order_id, new_auxPrice)  ← TRAIL order, IB handles real-time
ELSE:
  sync_stop_to_ib()  ← Existing software path (crypto, fallback)
```

---

### Task 1: Config + IBOrderState Fields

**Files:**
- Modify: `config.yaml` (~line 1012)
- Modify: `src/config/dataclasses.py` (IBLiveV4Config)
- Modify: `src/config/loader.py`
- Modify: `src/ibkr/position_bridge.py` (IBOrderState)

**Step 1: Add config field `use_native_trailing`**

config.yaml (after adaptive_timeout):
```yaml
  use_native_trailing: true         # Use IB TRAIL orders instead of software-managed STP
```

dataclasses.py (after adaptive_timeout):
```python
    use_native_trailing: bool = True  # Use IB native TRAIL orders for SL bracket child
```

loader.py (after adaptive_timeout):
```python
            use_native_trailing=c.get("use_native_trailing", True),
```

**Step 2: Add fields to IBOrderState** (position_bridge.py:44-75)

After `consecutive_failures`:
```python
    current_trail_amount: float = 0.0    # Current TRAIL auxPrice (for tier change detection)
    is_native_trailing: bool = False     # True if SL bracket child is TRAIL (not STP)
```

**Step 3: Run tests**
```bash
python -m pytest tests/test_config*.py tests/test_ib_position_bridge.py -x -q
```

**Step 4: Commit**
```bash
git commit -m "feat(P2): add use_native_trailing config + IBOrderState trailing fields"
```

---

### Task 2: TRAIL Bracket + modify_trailing_amount()

**Files:**
- Modify: `src/ibkr/orders.py` — `_create_bracket_orders()` + new method
- Test: `tests/test_ib_entry_executor.py`

**Step 1: Write failing tests**

```python
class TestNativeTrailing:
    """Native IB trailing stops (Phase 2)."""

    def test_trail_bracket_created_when_trailing_amount_set(self):
        """When OrderRequest has trailing_amount, bracket SL uses TRAIL not STP."""
        from src.ibkr.orders import OrderManager, OrderRequest, OrderType, TimeInForce
        mock_ib = MagicMock()
        mock_ib.placeOrder.return_value = MagicMock(order=MagicMock(orderId=100))
        om = OrderManager(ib=mock_ib, account_id="DU12345")
        req = OrderRequest(
            contract=MagicMock(secType="STK"),
            action="BUY", quantity=10,
            order_type=OrderType.LIMIT, limit_price=150.0,
            stop_loss=144.0, take_profit=165.0,
            trailing_amount=6.0,  # <-- This triggers TRAIL
            symbol="AAPL",
        )
        oid = om.create_order(req)
        assert oid is not None
        # Find the SL bracket order (second placeOrder call)
        calls = mock_ib.placeOrder.call_args_list
        sl_order = calls[1][0][1]  # Second call, second arg = order
        assert sl_order.orderType == "TRAIL"
        assert sl_order.auxPrice == 6.0

    def test_stp_bracket_when_no_trailing_amount(self):
        """Without trailing_amount, bracket SL uses StopOrder (existing behavior)."""
        from src.ibkr.orders import OrderManager, OrderRequest, OrderType
        mock_ib = MagicMock()
        mock_ib.placeOrder.return_value = MagicMock(order=MagicMock(orderId=100))
        om = OrderManager(ib=mock_ib, account_id="DU12345")
        req = OrderRequest(
            contract=MagicMock(secType="STK"),
            action="BUY", quantity=10,
            order_type=OrderType.LIMIT, limit_price=150.0,
            stop_loss=144.0, take_profit=165.0,
            symbol="AAPL",
        )
        oid = om.create_order(req)
        assert oid is not None
        calls = mock_ib.placeOrder.call_args_list
        sl_order = calls[1][0][1]
        assert sl_order.orderType != "TRAIL"

    def test_modify_trailing_amount(self):
        """modify_trailing_amount updates auxPrice on existing TRAIL order."""
        from src.ibkr.orders import OrderManager
        mock_ib = MagicMock()
        mock_order = MagicMock()
        mock_order.orderType = "TRAIL"
        mock_order.auxPrice = 6.0
        mock_trade = MagicMock(order=mock_order, contract=MagicMock())
        om = OrderManager(ib=mock_ib, account_id="DU12345")
        om.active_orders[100] = mock_trade
        result = om.modify_trailing_amount(100, 3.0)
        assert result is True
        assert mock_order.auxPrice == 3.0
        mock_ib.placeOrder.assert_called_once()
```

**Step 2: Implement TRAIL in `_create_bracket_orders()`** (orders.py:765-778)

Replace the SL creation block:
```python
        if order_request.stop_loss:
            if order_request.trailing_amount is not None:
                # Native IB trailing stop — auxPrice = trail distance in $
                sl_order = Order()
                sl_order.action = opposite_action
                sl_order.totalQuantity = order_request.quantity
                sl_order.orderType = "TRAIL"
                sl_order.auxPrice = order_request.trailing_amount
                sl_order.parentId = parent_order_id
                sl_order.tif = bracket_tif
                sl_order.transmit = False
                bracket_orders.append(sl_order)
            else:
                # Fixed stop order (existing behavior)
                sl_price = round_to_tick_size(order_request.stop_loss, tick_size=tick) or order_request.stop_loss
                sl_order = StopOrder(...)  # existing code
```

**Step 3: Add `modify_trailing_amount()` to OrderManager** (after modify_order)

```python
    def modify_trailing_amount(self, order_id: int, new_amount: float) -> bool:
        """Modify auxPrice on an existing TRAIL order (tier change).

        Args:
            order_id: The SL order ID (must be a TRAIL order)
            new_amount: New trailing amount in dollars

        Returns:
            True if modification submitted successfully
        """
        try:
            if order_id not in self.active_orders:
                logger.warning(f"TRAIL order {order_id} not in active orders")
                return False
            trade = self.active_orders[order_id]
            trade.order.auxPrice = new_amount
            self.ib.placeOrder(trade.contract, trade.order)
            logger.info(f"TRAIL order {order_id} auxPrice modified to ${new_amount:.2f}")
            return True
        except Exception as e:
            logger.error(f"Failed to modify TRAIL order {order_id}: {e}")
            return False
```

**Step 4: Run tests, commit**

---

### Task 3: Entry Executor Wiring

**Files:**
- Modify: `src/ib_live/entry_executor.py` — compute trailing_amount, set on OrderRequest
- Modify: `ib_live_v4.py` — pass use_native_trailing config
- Test: `tests/test_ib_entry_executor.py`

**Step 1: Add params to execute_entry** (after adaptive_timeout):
```python
    use_native_trailing: bool = False,
```

**Step 2: Compute trailing_amount** in order construction (lines 630-653)

For non-crypto, non-futures when use_native_trailing=True:
```python
        trailing_amount: float | None = None
        if use_native_trailing and not is_spot_crypto:
            atr_mult = config.get_atr_trail_multiplier(symbol)
            trailing_amount = atr * atr_mult if atr > 0 else None
```

Set on OrderRequest:
```python
        elif use_adaptive_orders:
            order_req = OrderRequest(
                ...
                trailing_amount=trailing_amount,  # ← NEW
            )
```
(Same for LMT and MKT paths)

**Step 3: Track in IBOrderState** after bridge creation (around line 840):
```python
        if trailing_amount is not None:
            bridge.orders.is_native_trailing = True
            bridge.orders.current_trail_amount = trailing_amount
```

**Step 4: Wire in ib_live_v4.py**
```python
        self.use_native_trailing = ib_cfg.use_native_trailing
        # ... pass to execute_entry:
        use_native_trailing=self.use_native_trailing,
```

**Step 5: Update `_base_entry_kwargs()`** in test file:
```python
        "use_native_trailing": False,
```

**Step 6: Write tests**
```python
    def test_native_trailing_sets_trailing_amount(self):
        """Non-crypto with use_native_trailing=True gets trailing_amount on OrderRequest."""

    def test_crypto_no_trailing_amount(self):
        """Spot crypto never gets trailing_amount regardless of config."""
```

**Step 7: Run tests, commit**

---

### Task 4: Exit Executor — Tier Management + Breakeven

**Files:**
- Modify: `src/ib_live/exit_executor.py` — new `_maybe_tighten_trailing()`, modify `update_position()`
- Test: `tests/test_ib_exit_executor.py`

**Step 1: Add `_maybe_tighten_trailing()` function**

New function (~80 LOC) in exit_executor.py:

```python
def _maybe_tighten_trailing(
    bridge: IBPositionBridge,
    current_price: float,
    *,
    config: TradingConfig,
    portfolio_name: str,
    order_manager: OrderManager | None = None,
    connector: IBKRConnector | None = None,
    contract_cache: dict[str, object] | None = None,
    dry_run: bool = False,
    log: logging.Logger | None = None,
) -> None:
    """Check if native trailing needs tier tightening or breakeven transition.

    Called every ~60s for native trailing positions. Only modifies the IB
    TRAIL order when a tier change is detected. IB handles real-time
    trailing between checks.
    """
    pos = bridge.position
    orders = bridge.orders

    if not orders.is_native_trailing or not orders.sl_order_id:
        return

    # Compute what trail amount SHOULD be right now
    atr_mult = config.get_atr_trail_multiplier(pos.symbol)
    pnl_pct = ((current_price - pos.entry_price) / pos.entry_price) * 100

    # Apply tiered multiplier (mirrors evaluate_exit logic)
    ec = config.get_exit_config(portfolio_name)
    if ec.tiered_enabled:
        tier1_pct = config.get_tier1_profit_pct(portfolio_name)
        if pnl_pct >= ec.tier2_profit_pct:
            atr_mult = min(atr_mult, ec.tier2_multiplier)
        elif pnl_pct >= tier1_pct:
            atr_mult = min(atr_mult, ec.tier1_multiplier)

    new_trail_amount = pos.atr * atr_mult if pos.atr > 0 else 0

    if new_trail_amount <= 0:
        return

    # --- Breakeven transition: TRAIL → software-managed ---
    if pos.at_breakeven and orders.is_native_trailing:
        theoretical_stop = pos.highest_price - new_trail_amount
        if theoretical_stop < pos.entry_price:
            # IB's TRAIL stop would be below entry — switch to fixed STP
            _cancel_and_replace_with_stp(bridge, pos.entry_price, ...)
            orders.is_native_trailing = False  # Fall back to software-managed
            return

    # --- Tier change detection ---
    if abs(new_trail_amount - orders.current_trail_amount) > bridge.tick_size:
        if order_manager and not dry_run:
            success = order_manager.modify_trailing_amount(
                orders.sl_order_id, new_trail_amount
            )
            if success:
                orders.current_trail_amount = new_trail_amount
            else:
                # Modification failed — fall back to software-managed
                orders.is_native_trailing = False
                orders.software_stop = True
```

**Step 2: Modify `update_position()`** (lines 874-894)

Insert native trailing path before existing sync:
```python
        # --- Native trailing: tier management (IB handles real-time trailing) ---
        if bridge.orders.is_native_trailing and not (is_spot or bridge.orders.software_stop):
            _maybe_tighten_trailing(
                bridge, current_price,
                config=config, portfolio_name=portfolio_name,
                order_manager=order_manager, connector=connector,
                contract_cache=contract_cache, dry_run=dry_run, log=log,
            )
            # Update tracking (evaluate_exit already computed trailing_stop)
            bridge.last_ib_stop_price = bridge.effective_stop()
        elif bridge.stop_needs_update():
            # Existing software-managed path
            ...
```

**Step 3: Write tests**

```python
    def test_tier_change_modifies_trail(self):
        """When profit crosses tier threshold, modify_trailing_amount is called."""

    def test_breakeven_cancels_trail_to_stp(self):
        """At breakeven, if TRAIL stop < entry, cancel TRAIL and place STP."""

    def test_no_change_when_same_tier(self):
        """Within same tier, _maybe_tighten_trailing does nothing."""

    def test_trail_modify_failure_falls_back(self):
        """If modify_trailing_amount fails, position falls back to software-managed."""
```

**Step 4: Run full tests, commit**

---

### Task 5: Documentation + Final Verification

**Files:**
- Modify: `docs/CHANGELOG.md` — v3.95.0
- Modify: `CLAUDE.md` — Recent updates
- Run: `ruff check`, `mypy --strict`, `pytest`

---

## Config Changes

```yaml
# Phase 2 (after Phase 1 adaptive fields)
use_native_trailing: true         # Use IB TRAIL orders instead of software-managed STP
```

3-file sync: config.yaml + dataclasses.py + loader.py

## Files Modified Summary

| File | Change |
|------|--------|
| `config.yaml` | +1 field |
| `src/config/dataclasses.py` | +1 field |
| `src/config/loader.py` | +1 .get() |
| `src/ibkr/position_bridge.py` | +2 fields on IBOrderState |
| `src/ibkr/orders.py` | TRAIL bracket + modify_trailing_amount() |
| `src/ib_live/entry_executor.py` | Compute trailing_amount, wire config |
| `ib_live_v4.py` | Pass use_native_trailing |
| `src/ib_live/exit_executor.py` | _maybe_tighten_trailing() + update_position() path |
| `tests/test_ib_entry_executor.py` | ~5 new tests |
| `tests/test_ib_exit_executor.py` | ~4 new tests |
| `docs/CHANGELOG.md` | v3.95.0 |
| `CLAUDE.md` | Recent updates |

## What This Does NOT Cover

- Post-breakeven TRAIL upgrade (STP → TRAIL when tier stop > entry) — follow-up
- trailingPercent alternative (we use absolute auxPrice for ATR-based trailing)
- Futures-specific trailing rules (use same ATR logic)
