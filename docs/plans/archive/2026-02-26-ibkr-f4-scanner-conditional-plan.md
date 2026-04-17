# Phase 4: IB Scanner + Conditional Orders

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add IB's built-in market scanner as a complementary candidate source, and place conditional orders for valid signals whose price hasn't reached ideal entry yet.

**Architecture:** Split into **4A (IB Scanner)** and **4B (Conditional Orders)**. 4A is additive — just more candidates in the same pipeline. 4B requires a new async state tracking layer. Both are independently deployable.

**Tech Stack:** ib_async (`ScannerSubscription`, `PriceCondition`), existing scanner pipeline

---

## Phase 4A: IB Scanner — Complementary Candidate Source

### Task 1: Config Fields (3-file sync)

**Files:**
- Modify: `config.yaml`, `src/config/dataclasses.py`, `src/config/loader.py`

Add after `ib_pnl_streaming: true`:
```yaml
# Phase 4A: IB Scanner
ib_scanner_enabled: false          # Query IB scanner for intraday movers
ib_scanner_codes:                  # Scan codes to query
  - "TOP_PERC_GAIN"
  - "MOST_ACTIVE"
ib_scanner_max_candidates: 10      # Max symbols to add per scan cycle
```

In `IBLiveV4Config` dataclass:
```python
ib_scanner_enabled: bool = False
ib_scanner_codes: list[str] = field(default_factory=lambda: ["TOP_PERC_GAIN", "MOST_ACTIVE"])
ib_scanner_max_candidates: int = 10
```

In loader.py:
```python
ib_scanner_enabled=c.get("ib_scanner_enabled", False),
ib_scanner_codes=c.get("ib_scanner_codes", ["TOP_PERC_GAIN", "MOST_ACTIVE"]),
ib_scanner_max_candidates=c.get("ib_scanner_max_candidates", 10),
```

**Note**: Default `False` — opt-in. IB Scanner adds subscription load.

---

### Task 2: IB Scanner Method on Connector

**Files:**
- Modify: `src/ibkr/connector.py`

Add `query_scanner()` method (after `subscribe_pnl()`):

```python
def query_scanner(
    self,
    scan_code: str = "TOP_PERC_GAIN",
    location: str = "STK.US.MAJOR",
    instrument: str = "STK",
    above_price: float = 5.0,
    below_price: float = 500.0,
    above_volume: int = 500_000,
    max_results: int = 10,
) -> list[str]:
    """Query IB scanner for top movers.

    Returns list of symbol strings (e.g., ["AAPL", "TSLA"]).
    Empty list on failure (never raises).
    """
    if not self.is_connected():
        logger.warning("Cannot query scanner: not connected")
        return []
    try:
        from ib_async import ScannerSubscription
        sub = ScannerSubscription(
            instrument=instrument,
            locationCode=location,
            scanCode=scan_code,
        )
        sub.abovePrice = above_price
        sub.belowPrice = below_price
        sub.aboveVolume = above_volume
        sub.numberOfRows = max_results
        results = self.ib.reqScannerData(sub)  # one-shot (not subscription)
        symbols = []
        for item in results:
            if hasattr(item, 'contractDetails') and item.contractDetails:
                sym = item.contractDetails.contract.symbol
                if sym:
                    symbols.append(sym)
        logger.info("IB Scanner [%s]: %d results", scan_code, len(symbols))
        return symbols[:max_results]
    except Exception:
        logger.warning("IB Scanner query failed [%s]", scan_code, exc_info=True)
        return []
```

**Key design decisions:**
- Uses `reqScannerData()` (one-shot) NOT `reqScannerSubscription()` (streaming). One-shot is simpler, cheaper, and sufficient for 5-min cycle.
- Returns `list[str]` (symbol names only). Scanner pipeline handles qualification + OHLCV + scoring.
- Never raises — returns empty list on failure. Scanner cycle continues normally.
- Filter: $5-$500 price, 500K+ volume. Excludes penny stocks and illiquid names.

**Test:** 1 test verifying empty list on failure.

---

### Task 3: Wire Scanner Candidates into scan_and_enter()

**Files:**
- Modify: `src/ib_live/scanner.py`
- Modify: `src/ib_live/scanner.py` (ScanContext)
- Modify: `ib_live_v4.py`

**Step 1: Extend ScanContext** (after `heartbeat_fn`):
```python
# IB Scanner candidates (Phase 4A)
ib_scanner_candidates: list[str] = field(default_factory=list)
```

**Step 2: Add `_fetch_ib_scanner_candidates()` in scanner.py**

New standalone function (~30 LOC):
```python
def fetch_ib_scanner_candidates(
    connector: Any,
    scan_codes: list[str],
    max_candidates: int = 10,
    log: logging.Logger | None = None,
) -> list[str]:
    """Query IB scanner for intraday movers.

    Returns deduplicated list of symbols not exceeding max_candidates.
    """
    _log = log or logger
    seen: set[str] = set()
    result: list[str] = []
    for code in scan_codes:
        symbols = connector.query_scanner(scan_code=code, max_results=max_candidates)
        for s in symbols:
            if s not in seen and len(result) < max_candidates:
                seen.add(s)
                result.append(s)
    _log.info("[IB_SCANNER] %d candidates: %s", len(result), result[:5])
    return result
```

**Step 3: Merge IB scanner candidates in `scan_and_enter()`**

After `symbols = list(validated_symbols.keys())` (line 915), add:
```python
# Merge IB scanner candidates (Phase 4A): add to symbol list
# These pass through the SAME pipeline — qualify, fetch, score, filter, enter.
if ctx.ib_scanner_candidates:
    for ib_sym in ctx.ib_scanner_candidates:
        if ib_sym not in validated_symbols:
            validated_symbols_local[ib_sym] = "1h"  # Default timeframe
            _log.info("[IB_SCANNER] Added candidate: %s", ib_sym)
```

**Important**: IB scanner candidates are NOT added to `validated_symbols` (that's the persistent registry). They're added to a local copy used only for this scan cycle. They pass through the EXACT same pipeline: qualify contract → fetch OHLCV → score → filters → entry. No special treatment.

**Step 4: Wire in `ib_live_v4.py`**

In `_scan_and_enter()`, before `scanner.scan_and_enter(ctx)`:
```python
# IB Scanner candidates (Phase 4A)
ib_candidates = []
if self.ib_scanner_enabled and self.connector and not self.dry_run:
    ib_candidates = scanner.fetch_ib_scanner_candidates(
        self.connector,
        scan_codes=self.ib_scanner_codes,
        max_candidates=self.ib_scanner_max_candidates,
        log=self.logger,
    )
```

Add to ScanContext construction: `ib_scanner_candidates=ib_candidates`

Add to `__init__`: `self.ib_scanner_enabled`, `self.ib_scanner_codes`, `self.ib_scanner_max_candidates`

**Test:** 2 tests — scanner candidates merged, empty list doesn't crash.

---

### Task 4: Tests for IB Scanner

**Files:**
- Modify: `tests/test_ib_entry_executor.py`

```python
class TestIBScanner:
    def test_query_scanner_returns_symbols(self):
        """query_scanner extracts symbols from scanner results."""

    def test_query_scanner_failure_returns_empty(self):
        """query_scanner returns [] on exception."""

    def test_fetch_ib_scanner_candidates_deduplicates(self):
        """Multiple scan codes don't produce duplicate symbols."""

    def test_scanner_candidates_added_to_scan(self):
        """IB scanner candidates are merged into the scan cycle."""
```

---

## Phase 4B: Conditional Orders — Pending Entry Tracker

### Task 5: Config Fields (3-file sync)

Add after IB Scanner config:
```yaml
# Phase 4B: Conditional Orders
conditional_orders_enabled: false   # Place conditional orders for far-from-entry signals
conditional_ttl_minutes: 30         # TTL for pending conditional orders
max_conditional_per_portfolio: 5    # Max pending conditional orders
conditional_trigger_pct: 0.3       # Price must be > 0.3% above entry to use conditional
```

---

### Task 6: ConditionalTracker — New Module

**New file:** `src/ib_live/conditional_tracker.py` (~150 LOC)

```python
@dataclass
class PendingConditional:
    """Tracks a pending conditional order."""
    symbol: str
    order_id: int
    trigger_price: float       # PriceCondition trigger level
    entry_price: float         # Intended fill price (limit)
    direction: str             # "long" or "short"
    shares: float
    stop_loss: float
    target: float
    signal: dict[str, Any]     # Original signal for bridge creation
    placed_at: float           # time.time() epoch
    expires_at: float          # placed_at + TTL seconds
    portfolio_name: str


class ConditionalTracker:
    """Manages pending conditional orders with TTL expiry.

    Lifecycle:
    1. Scanner decides signal is valid but price is far → place_conditional()
    2. Every 30s main loop calls check_and_process()
    3. If order filled → create Position + Bridge, notify
    4. If TTL expired → cancel order, remove
    """

    def __init__(self, order_manager, ttl_minutes: int = 30, max_pending: int = 5):
        self.order_manager = order_manager
        self.ttl_seconds = ttl_minutes * 60
        self.max_pending = max_pending
        self.pending: dict[str, PendingConditional] = {}  # symbol -> PendingConditional

    def can_place(self) -> bool:
        """True if under max pending limit."""
        return len(self.pending) < self.max_pending

    def place(self, conditional: PendingConditional) -> bool:
        """Place conditional order in IB and track it."""
        ...

    def check_and_process(self) -> list[PendingConditional]:
        """Check all pending orders. Return list of filled ones.

        - Filled → remove from pending, return for Position creation
        - Expired → cancel order, remove from pending
        - Still pending → keep
        """
        ...

    def cancel_all(self) -> None:
        """Cancel all pending conditional orders (for kill switch)."""
        ...
```

---

### Task 7: Conditional Order Creation in OrderManager

**Files:**
- Modify: `src/ibkr/orders.py`
- Modify: `src/ibkr/orders.py` (OrderRequest)

Add `price_condition` field to OrderRequest:
```python
price_condition: float | None = None  # Trigger price for conditional order
```

Add `create_conditional_order()` method to OrderManager:
```python
def create_conditional_order(self, order_request: OrderRequest) -> int | None:
    """Place a conditional order that triggers on PriceCondition.

    The order sits dormant in IB until the trigger price is hit,
    then executes as an Adaptive LMT order with brackets.
    """
    from ib_async import PriceCondition
    ...
```

---

### Task 8: Scanner Integration — Conditional Branch

**Files:**
- Modify: `src/ib_live/scanner.py`

In the entry decision pipeline (around line 1198-1210), add a conditional branch:

```python
# Decision: immediate entry or conditional order?
if execute_entry_fn:
    if conditional_enabled and _price_too_far(sig, trigger_pct):
        # Price is far from ideal entry — place conditional
        placed = execute_conditional_fn(sym, sig)
        if placed:
            _log.info("[CONDITIONAL] %s: pending order placed", sym)
    else:
        # Price in range — immediate entry
        success = execute_entry_fn(sym, sig)
        if success:
            cycle_entries.append(sym)
```

---

### Task 9: Main Loop Integration

**Files:**
- Modify: `ib_live_v4.py`

Add to main loop (every 30s or every scan cycle):
```python
# Check pending conditional orders
if self.conditional_tracker:
    filled = self.conditional_tracker.check_and_process()
    for cond in filled:
        # Create Position + Bridge from filled conditional
        self._finalize_conditional_entry(cond)
```

Wire `cancel_all()` into `--close-all` and STOP_TRADING paths.

---

### Task 10: Tests for Conditional Orders

**Files:**
- New: `tests/test_conditional_tracker.py`

```python
class TestConditionalTracker:
    def test_place_tracks_pending(self):
        """Placed conditional is tracked in pending dict."""

    def test_max_pending_enforced(self):
        """can_place() returns False when at limit."""

    def test_expired_orders_cancelled(self):
        """check_and_process cancels orders past TTL."""

    def test_filled_orders_returned(self):
        """check_and_process returns filled conditionals."""

    def test_cancel_all_clears_pending(self):
        """cancel_all removes all pending and cancels IB orders."""
```

---

### Task 11: Documentation + Commit

- `docs/CHANGELOG.md`: v3.97.0 entry
- `CLAUDE.md`: Update recent changes

---

## Files Modified Summary

| File | Phase | Change |
|------|-------|--------|
| `config.yaml` | 4A+4B | 7 new fields |
| `src/config/dataclasses.py` | 4A+4B | 7 new fields |
| `src/config/loader.py` | 4A+4B | 7 new .get() calls |
| `src/ibkr/connector.py` | 4A | `query_scanner()` (~30 LOC) |
| `src/ib_live/scanner.py` | 4A+4B | ScanContext field + merge + conditional branch |
| `ib_live_v4.py` | 4A+4B | Config wiring + scanner call + conditional loop |
| `src/ibkr/orders.py` | 4B | `price_condition` field + `create_conditional_order()` |
| `src/ib_live/conditional_tracker.py` | 4B | **NEW** (~150 LOC) |
| `tests/test_ib_entry_executor.py` | 4A | 4 scanner tests |
| `tests/test_conditional_tracker.py` | 4B | **NEW** (~5 tests) |
| `docs/CHANGELOG.md` | All | v3.97.0 entry |
| `CLAUDE.md` | All | Update recent changes |

## Execution Order

**4A first** (Tasks 1-4): IB Scanner. Independently useful. Low risk.
**4B second** (Tasks 5-11): Conditional Orders. More complex, builds on 4A.
Both committable independently.
