# IBKR API Improvements — Design Document

**Date**: 2026-02-26
**Version**: v3.93.0 baseline
**Approach**: Incremental Layers (4 independent phases)
**Source**: Analysis of TWS IBKR API Manual (`docs/TWS_IBKR_API_MANUAL.md`) vs current codebase

---

## Summary

Improve the IB Live V4 trading interface across 4 areas, ordered by priority:

1. **Better order execution** — Adaptive algo entries + IB native trailing stops
2. **Operational robustness** — reqGlobalCancel, smart reconnection, conditional orders
3. **Real data from IB** — Commission reports + PnL streaming
4. **New signal sources** — IB Scanner as complementary candidate source

Each phase is independently deployable. A broken phase does not block others.

---

## Phase 1: Adaptive Algo Entries + reqGlobalCancel

### 1.1 Adaptive Algo Orders for Entries

**Problem**: Current MKT orders fill at whatever price IB gives. LMT orders risk non-fill. Both leave money on the table vs the bid-ask spread.

**Solution**: Use IB's `Adaptive` algo strategy. IB automatically works the spread to find the best price between bid and ask. A `lmtPrice` acts as a safety price cap.

```python
order.orderType = 'LMT'
order.lmtPrice = entry_price  # price cap
order.algoStrategy = 'Adaptive'
order.algoParams = [TagValue('adaptivePriority', 'Normal')]
```

**Files modified**:
- `src/ibkr/orders.py` — Add `OrderType.ADAPTIVE` enum value. In `create_order()`, when order type is ADAPTIVE, set `algoStrategy='Adaptive'` + `algoParams` on the Order object. Bracket children (STP/LMT) remain unchanged.
- `src/ib_live/entry_executor.py` — Use `OrderType.ADAPTIVE` instead of `OrderType.MARKET` for stocks/ETFs/futures/forex/CFDs. Spot crypto stays `MARKET` + `IOC` + `cashQty` (IB crypto doesn't support algos).
- `config.yaml` + config sync (4 files) — New field `use_adaptive_orders: true`

**Fallback**: If Adaptive order times out (45s), cancel and fall back to MARKET order. Matches existing LMT→MKT fallback pattern in `entry_executor.py`.

**Exclusions**: Spot crypto (no algo support), dry-run mode (no IB orders).

### 1.2 reqGlobalCancel — Real Kill Switch

**Problem**: Current kill switch iterates and cancels orders one by one. Race window between cancels.

**Solution**: Single `ib.reqGlobalCancel()` call cancels ALL open orders atomically.

**Files modified**:
- `src/ibkr/orders.py` — New method `OrderManager.cancel_all_orders()`
- `ib_live_v4.py` — Call in `--close-all` path before closing positions
- `src/telegram/commands_actions.py` — Call in `/pause` handler
- `src/ib_live/connection_manager.py` — Call in circuit breaker halt (daily loss -2%, drawdown -10%)

**Tests**: 4 new tests verifying `reqGlobalCancel()` is called at each integration point.

---

## Phase 2: Native Trailing Stops + Tiered Modification

### 2.1 IB Native Trailing Stops

**Problem**: Current trailing stop is software-managed — exit engine polls every ~60s, calculates new stop level, modifies the STP order in IB. 60s latency gap where the stop is stale.

**Solution**: Replace STP bracket child with `TRAIL` order type. IB adjusts the stop server-side with zero latency.

```python
sl_order.orderType = 'TRAIL'
sl_order.auxPrice = atr * 2.0  # trail amount in $
```

**Files modified**:
- `src/ibkr/orders.py` — `_create_bracket_orders()` generates `TRAIL` instead of `STP` when `trailing_amount` is set on `OrderRequest`
- `OrderRequest` dataclass — New field `trailing_amount: float | None`
- `src/ib_live/entry_executor.py` — Calculate `trailing_amount = atr * trail_multiplier` per portfolio config

### 2.2 Tiered Trailing via Order Modification

**Problem**: We have tiered trailing tiers that tighten at +1.5% and +3% profit. Native TRAIL doesn't know about our tiers.

**Solution**: Exit engine continues running every ~60s. When it detects a tier crossing, it modifies the existing TRAIL order's `auxPrice`:

| Profit Level | Trail Amount | ATR Multiplier |
|-------------|-------------|----------------|
| Default | `atr * 2.0` | 2.0x |
| >= +1.5% | `atr * 1.0` | 1.0x |
| >= +3.0% | `atr * 0.75` | 0.75x |

Modification via `ib.placeOrder(contract, order)` with same `orderId`.

**Files modified**:
- `src/ib_live/exit_executor.py` — New function `_maybe_tighten_trailing()` checks profit % vs tiers, modifies order if tier changed
- `src/ibkr/orders.py` — New method `OrderManager.modify_trailing_amount(order_id, new_amount)`
- `IBOrderState` — New field `current_trail_amount: float` to track without re-fetch

### 2.3 Breakeven Move

At +1.0% profit, the stop moves to entry price. Implementation: cancel the TRAIL order, place a fixed STP at entry price. If price continues rising past next tier threshold, the exit engine places a new TRAIL with tightened amount.

### 2.4 Exclusions & Fallback

- **Spot crypto**: Stays software-managed (IB Error 10292)
- **Modification failure** (Error 105): L2 fallback — OrderMonitor detects failure, exit engine reverts to software-managed stop for that position. Existing 3-layer protection covers this.

---

## Phase 3: Smart Reconnection + Commission Report + PnL Streaming

### 3.1 Reconnection with 1101/1102 Event Handling

**Problem**: Current reconnection is a blind retry loop. Doesn't distinguish between "data lost" and "data maintained" reconnection.

**Solution**: Handle IB error codes 1100/1101/1102 specifically:

| Code | Meaning | Action |
|------|---------|--------|
| 1100 | Connectivity lost | Set flag, log WARNING, wait for restoration |
| 1101 | Restored, data LOST | Re-subscribe market data, re-verify orders |
| 1102 | Restored, data maintained | Continue normally |

**Files modified**:
- `src/ibkr/connector.py` — Specific handlers in `_on_error()` for 1100/1101/1102. New `_resubscribe_market_data()` method.
- `src/ib_live/connection_manager.py` — Expose `on_connectivity_restored` callback for scanner

### 3.2 Commission Report — Real Commissions

**Problem**: We estimate commissions via `calculate_commission()`. Real IB commissions may differ (especially for international stocks, futures).

**Solution**: Subscribe to `commissionReportEvent`. After each fill, IB sends the exact commission.

**Files modified**:
- `src/ibkr/orders.py` — Subscribe `ib.commissionReportEvent` in `OrderManager.__init__()`. Store in `_commission_reports: dict[int, float]` keyed by orderId.
- `IBOrderState` — New field `real_commission: float | None`
- `src/ib_live/entry_executor.py` — After fill, wait up to 2s for commission report. Use real commission if available, estimated as fallback.
- Telegram notifications — Show "(commission: $1.02 real)" vs "(commission: ~$1.00 est)"

### 3.3 reqPnL Streaming

**Problem**: We calculate P&L manually. May diverge from IB's actual P&L (slippage, fees, timing).

**Solution**: Subscribe `ib.reqPnL(account_id, '')` once on connect. IB streams dailyPnL/unrealizedPnL/realizedPnL.

**Usage**:
- **Circuit breakers**: Use IB's `dailyPnL` as source of truth for daily loss -2% halt
- **Dashboard/Telegram**: Show IB P&L alongside ours for divergence monitoring
- **Does NOT replace** per-portfolio P&L (IB doesn't know our 5 portfolios)

**Files modified**:
- `src/ibkr/connector.py` — New `subscribe_pnl()` / `_on_pnl_update()` methods
- `src/ib_live/connection_manager.py` — Call `subscribe_pnl()` after connect
- `src/ib_live/trader_state.py` — New fields `ib_daily_pnl`, `ib_unrealized_pnl`, `ib_realized_pnl`
- Circuit breaker logic — Compare IB dailyPnL vs threshold

---

## Phase 4: Conditional Orders (Hybrid) + IB Scanner

### 4.1 Conditional Orders — "Last Mile" Latency Reduction

**Problem**: Scanner finds a valid signal at 10:00:05 but price is 0.5% above ideal entry. Next scan at 10:05:00 — price may have moved further away or already bounced back.

**Solution**: Hybrid approach. Scanner remains the "brain". When it finds a valid signal whose price hasn't reached the ideal entry yet, it places a conditional order in IB that triggers when price hits the target.

**Flow**:
1. Scanner evaluates signal (score, quality, filters) — all existing logic
2. If signal valid AND price > entry_price by > 0.3%:
   - Place conditional Adaptive LMT order with `PriceCondition`
   - TTL: 30 minutes
3. If signal valid AND price already in range:
   - Direct entry as current behavior

**Safety limits**:
- Max 5 conditional orders simultaneously per portfolio
- TTL 30 min (configurable via `config.yaml`)
- All entry filters (correlation, circuit breakers, cash) evaluated at placement time, not at trigger
- `reqGlobalCancel()` (Phase 1) also cancels conditional orders

**Files modified**:
- `src/ibkr/orders.py` — New `create_conditional_order()` method
- `src/ib_live/scanner.py` — New branch in `_process_signal()` for conditional placement
- `src/ib_live/entry_executor.py` — New `execute_conditional_entry()` (places but doesn't wait for fill)
- **New file**: `src/ib_live/conditional_tracker.py` (~150 LOC) — Tracks pending conditional orders, cancels expired (TTL), processes async fills via `orderStatusEvent`
- `IBOrderState` — New state `CONDITIONAL` (alongside OPEN/CLOSING/CLOSED)
- `config.yaml` + config sync — `conditional_orders_enabled: true`, `conditional_ttl_minutes: 30`, `max_conditional_per_portfolio: 5`

### 4.2 IB Scanner — Complementary Candidate Source

**Problem**: Our watchlist is static (416 symbols). We may miss intraday movers not in the list.

**Solution**: At the start of each scan cycle, query IB's built-in scanner for top movers. Merge top N into the candidate list for evaluation.

```python
sub = ScannerSubscription(
    instrument='STK',
    locationCode='STK.US.MAJOR',
    scanCode='TOP_PERC_GAIN'
)
sub.abovePrice = 5.0
sub.belowPrice = 500.0
sub.aboveVolume = 500000
results = ib.reqScannerSubscription(sub)
```

**Scan codes**:
- `TOP_PERC_GAIN` — Biggest % gainers (momentum)
- `MOST_ACTIVE` — Highest volume (liquidity)
- `HOT_BY_VOLUME` — Volume spike vs average (breakout candidates)
- `HIGH_VS_13W_HL` — Near 13-week highs (trend confirmation)

**Integration**: IB scanner candidates are ADDED to the evaluation list. They pass through the exact same pipeline: qualify contract → fetch OHLCV → score → filters → entry. No special treatment.

**Files modified**:
- `src/ib_live/scanner.py` — New `_fetch_ib_scanner_candidates()` called at start of scan cycle
- `config.yaml` + config sync — `ib_scanner_enabled: true`, `ib_scanner_codes: [TOP_PERC_GAIN, MOST_ACTIVE]`, `ib_scanner_max_candidates: 10`

---

## Config Changes Summary

All new fields in `config.yaml` with their defaults:

```yaml
# Phase 1
use_adaptive_orders: true
adaptive_priority: "Normal"      # Patient / Normal / Urgent
adaptive_timeout: 45             # seconds before MKT fallback

# Phase 2
use_native_trailing: true
trailing_tiers:                  # profit_pct: atr_multiplier
  0.0: 2.0
  1.5: 1.0
  3.0: 0.75

# Phase 3
ib_pnl_streaming: true
use_real_commissions: true
commission_report_timeout: 2     # seconds to wait for report

# Phase 4
conditional_orders_enabled: true
conditional_ttl_minutes: 30
max_conditional_per_portfolio: 5
ib_scanner_enabled: true
ib_scanner_codes: ["TOP_PERC_GAIN", "MOST_ACTIVE"]
ib_scanner_max_candidates: 10
```

**Config sync reminder**: Each field must be added to config.yaml + `src/config/dataclasses.py` + `src/config/loader.py` + `src/core/trading_config.py` (Golden Rule #3).

---

## Testing Strategy

| Phase | New Tests | Key Assertions |
|-------|-----------|----------------|
| F1 | ~8 tests | Adaptive order params correct, global cancel called at 3 integration points, fallback to MKT on timeout |
| F2 | ~10 tests | TRAIL order generated, tier modification triggers, breakeven STP placement, L2 fallback on Error 105 |
| F3 | ~8 tests | 1101 triggers re-subscribe, 1102 doesn't, commission report stored, PnL event updates state |
| F4 | ~12 tests | Conditional order placed with PriceCondition, TTL expiry cancels, max 5 limit, IB scanner merges candidates |

Total: ~38 new tests. All existing 3,464 tests must remain green.

---

## What This Design Does NOT Cover

- `orders.py:862` notional-vs-margin pre-check for CFDs (separate ticket)
- Options trading (not in scope)
- News API (requires separate IB data subscription)
- Level 2 market depth
- Multi-account FA routing
- TWAP/VWAP algos for large orders (our positions are too small)
