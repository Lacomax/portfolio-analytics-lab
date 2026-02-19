"""IB Live V4 status printer and CLI reset/close-all helpers.

Extracted from ib_live_v4.py to keep the main trader file lean.
Pure CLI output — no daemon logic, no trading decisions.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime

from src.core.types import Trade
from src.ibkr.connector import IBKRConnector
from src.ibkr.orders import OrderManager, OrderRequest, OrderType, TimeInForce
from src.ibkr.position_bridge import IBPositionBridge
from src.utils.file_io import safe_write_json

from .constants import PROJECT_ROOT

logger = logging.getLogger("ib_live_v4.close_all")


# =============================================================================
# print_status — CLI --status output
# =============================================================================


def print_status(
    portfolio_name: str,
    equity: float,
    cash: float,
    positions: dict[str, IBPositionBridge],
    trades: list[Trade],
    total_commissions: float,
) -> None:
    """Print current IB Live V4 status summary to stdout."""
    print(f"\n{'=' * 60}")
    print(f"IB LIVE V4 — {portfolio_name} Portfolio")
    print(f"{'=' * 60}")
    print(f"  Equity:     ${equity:>10,.2f}")
    print(f"  Cash:       ${cash:>10,.2f}")
    print(f"  Positions:  {len(positions)}")
    print(f"  Trades:     {len(trades)}")
    print(f"  Commissions:${total_commissions:>10,.2f}")

    if trades:
        wins = sum(1 for t in trades if t.pnl > 0 and not t.is_partial)
        losses = sum(1 for t in trades if t.pnl <= 0 and not t.is_partial)
        total = wins + losses
        wr = (wins / total * 100) if total > 0 else 0
        total_pnl = sum(t.pnl for t in trades)
        print(f"  Win Rate:   {wr:.1f}% ({wins}W / {losses}L)")
        print(f"  Total P&L:  ${total_pnl:>+10,.2f}")

    if positions:
        print(f"\n{'─' * 60}")
        print("  Open Positions:")
        for sym, bridge in positions.items():
            pos = bridge.position
            pnl = pos.get_pnl(pos.current_price)
            pnl_pct = pos.get_pnl_pct(pos.current_price)
            sl_id = bridge.orders.sl_order_id or "NONE"
            print(
                f"    {sym:>10s}  {pos.direction:>5s}  "
                f"x{pos.shares:.4f}  "
                f"P&L: ${pnl:>+8.2f} ({pnl_pct:>+5.1f}%)  "
                f"SL: {sl_id}"
            )

    print(f"{'=' * 60}\n")


# =============================================================================
# reset_state_files — CLI --reset
# =============================================================================


def reset_state_files(portfolio_name: str, initial_capital: float) -> None:
    """Reset state file and circuit breaker to clean initial state."""
    now = datetime.now().isoformat()
    today = datetime.now().strftime("%Y-%m-%d")

    # ── Reset ib_live_v4.json ──────────────────────────────────────────
    state_file = PROJECT_ROOT / "data" / "ib_live_v4.json"
    clean_state = {
        "schema_version": 1,
        "version": "ib_live_v4",
        "portfolio": portfolio_name.upper(),
        "timestamp": now,
        "initial_capital": initial_capital,
        "equity": initial_capital,
        "cash": initial_capital,
        "total_commissions": 0.0,
        "peak_equity": initial_capital,
        "consecutive_losses": 0,
        "day_start_equity": initial_capital,
        "day_start_date": today,
        "positions": {},
        "trades": [],
        "recently_closed": {},
    }
    safe_write_json(str(state_file), clean_state)
    print(
        f"  [OK] Reset {state_file.name}: equity=${initial_capital:,.0f}, 0 positions"
    )

    # ── Reset circuit breaker ──────────────────────────────────────────
    cb_file = (
        PROJECT_ROOT / "data" / f"circuit_breaker_ib_{portfolio_name.lower()}.json"
    )
    clean_cb = {
        "day_start_equity": initial_capital,
        "week_start_equity": initial_capital,
        "peak_equity": initial_capital,
        "day_start_timestamp": now,
        "week_start_timestamp": now,
        "halted_until": None,
        "halt_reason": "",
        "halt_breaker": None,
        "trip_history": [],
        "saved_at": now,
    }
    safe_write_json(str(cb_file), clean_cb)
    print(f"  [OK] Reset {cb_file.name}: peak=${initial_capital:,.0f}, no halts")


# =============================================================================
# close_all_positions — CLI --close-all
# =============================================================================


def close_all_positions(
    connector: IBKRConnector,
    portfolio_name: str,
    initial_capital: float,
) -> None:
    """Cancel all orders, close all IB positions, then reset state files."""

    # ── Step 1: Cancel ALL open orders (including ghosts) ──────────────
    print("\n[1/4] Cancelling all open orders...")
    connector.ib.reqGlobalCancel()
    time.sleep(2)  # Let IB process cancellations
    print("  [OK] Global cancel sent")

    # ── Step 2: Get real IB positions ──────────────────────────────────
    print("\n[2/4] Fetching IB positions...")
    positions = connector.get_positions()
    # Filter out zero-quantity positions (fully closed)
    positions = [p for p in positions if p["position"] != 0]

    if not positions:
        print("  No open positions found in IB account")
        print("\n[3/4] Skipping (no positions to close)")
        print("\n[4/4] Resetting state files...")
        reset_state_files(
            portfolio_name=portfolio_name, initial_capital=initial_capital
        )
        print("\nDone! Account is clean.")
        return

    print(f"  Found {len(positions)} positions:")
    for p in positions:
        direction = "LONG" if p["position"] > 0 else "SHORT"
        print(
            f"    {p['symbol']}: {direction} {abs(p['position']):.4g} @ avg ${p['avg_cost']:.2f}"
        )

    # ── Step 3: Place market close orders ──────────────────────────────
    print(f"\n[3/4] Placing {len(positions)} market close orders...")
    order_mgr = OrderManager(ib=connector.ib, account_id=connector.account_id)  # type: ignore[arg-type]
    order_ids: list[tuple[int, str]] = []

    for p in positions:
        action = "SELL" if p["position"] > 0 else "BUY"
        qty = abs(p["position"])
        req = OrderRequest(
            contract=p["contract"],  # Already qualified by IB
            action=action,
            quantity=qty,
            order_type=OrderType.MARKET,
            time_in_force=TimeInForce.GTC,
        )
        order_id = order_mgr.create_order(req)
        if order_id is not None:
            order_ids.append((order_id, p["symbol"]))
            print(f"  Sent: {action} {qty:.4g} {p['symbol']} (order #{order_id})")
        else:
            logger.error("Failed to place close order for %s", p["symbol"])
            print(f"  FAILED: {p['symbol']} — could not place order")

    if not order_ids:
        print("\n  ERROR: No close orders placed. State NOT reset (safety).")
        return

    # ── Step 4: Wait for fills ─────────────────────────────────────────
    print(f"\n[4/4] Waiting for {len(order_ids)} fills (30s timeout)...")
    timeout = 30
    start = time.time()
    filled: set[int] = set()

    while time.time() - start < timeout and len(filled) < len(order_ids):
        # Let IB process events
        try:
            connector.ib.sleep(0.5)
        except Exception:
            time.sleep(0.5)  # Fallback when IB event loop unavailable

        for oid, sym in order_ids:
            if oid in filled:
                continue
            info = order_mgr.get_order_status(oid)
            if info and info.status == "Filled":
                filled.add(oid)
                fill_price = info.avg_fill_price or 0
                print(f"  Filled: {sym} @ ${fill_price:.2f}")

    # ── Result ─────────────────────────────────────────────────────────
    if len(filled) == len(order_ids):
        print(f"\n  All {len(filled)} positions closed!")
        print("\nResetting state files...")
        reset_state_files(
            portfolio_name=portfolio_name, initial_capital=initial_capital
        )
        print("\nDone! Account is clean.")
    else:
        unfilled = [sym for oid, sym in order_ids if oid not in filled]
        print(f"\n  WARNING: {len(unfilled)} orders not filled: {', '.join(unfilled)}")
        print("  State NOT reset (safety). Check IB Gateway manually.")
        logger.warning("Close-all incomplete: unfilled orders for %s", unfilled)
