#!/usr/bin/env python3
"""
IB POSITION BRIDGE - Maps src/core Position to IB Order IDs
=============================================================

Wraps a core Position with IB-specific metadata (order IDs, state)
WITHOUT modifying src/core/types.py. This achieves backtest/production
parity while maintaining IB reliability.

Architecture:
    src/core/types.Position  — pure trading logic (entry/exit/sizing)
    IBOrderState             — IB-specific order tracking
    IBPositionBridge         — composition wrapper (Position + IBOrderState)

Usage:
    from src.ibkr.position_bridge import IBPositionBridge, IBOrderState
    from src.core.types import Position

    pos = Position(symbol="AAPL", direction="long", entry_price=150.0,
                   shares=10, stop_loss=145.0, target=160.0)
    bridge = IBPositionBridge(
        position=pos,
        orders=IBOrderState(parent_order_id=42, sl_order_id=43, tp_order_id=44),
    )

    # Pass to core functions:
    decision = evaluate_exit(bridge.position, current_price=155.0, ...)

    # Check if IB stop needs update:
    if bridge.stop_needs_update():
        order_manager.modify_order(bridge.orders.sl_order_id, ...)
"""

from __future__ import annotations

import dataclasses
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

from src.core.types import Position


@dataclass
class IBOrderState:
    """IB-specific order tracking for a single position.

    Tracks bracket order IDs and recovery state.
    Never passed to src/core functions.
    """

    parent_order_id: int = 0
    sl_order_id: int | None = None
    tp_order_id: int | None = None
    close_order_id: int | None = None  # v3.50.0: Track close order for CLOSING state

    # Position lifecycle: PENDING → OPEN → PARTIAL → CLOSING → CLOSED
    # CLOSING = close order submitted but not yet filled (market closed)
    state: str = "PENDING"

    # Software-managed stop flag (C2 fix): when IB rejects hardware stops
    # (e.g. Error 201 on certain exchanges), fall back to software-managed
    # stops like spot crypto — the exit engine polls and checks stop
    # conditions in software every cycle. Set by orphan recovery or
    # place_protective_stop() on Error 201.
    software_stop: bool = False

    # Stop order health tracking
    consecutive_failures: int = 0
    current_trail_amount: float = 0.0  # Current TRAIL auxPrice (for tier change detection)
    is_native_trailing: bool = False  # True if SL bracket child is TRAIL (not STP)
    last_stop_check: datetime | None = None

    # IB-reported commissions (may differ from estimated)
    ib_entry_commission: float = 0.0
    ib_exit_commission: float = 0.0


@dataclass
class IBPositionBridge:
    """Bridge between src/core Position and IB order management.

    Composition pattern: wraps Position + IBOrderState.
    - Pass ``bridge.position`` to evaluate_exit(), can_enter_*(), etc.
    - Use ``bridge.orders`` for IB order tracking.

    Attributes:
        position: Core Position dataclass (from src/core/types)
        orders: IB-specific order state (order IDs, health tracking)
        last_ib_stop_price: Last stop price confirmed in IB (for drift detection)
    """

    position: Position
    orders: IBOrderState = field(default_factory=IBOrderState)

    # Last stop price that was successfully set in IB
    last_ib_stop_price: float = 0.0
    # Tick size for stop price comparison tolerance (0.01 for stocks, 0.05 for some futures)
    tick_size: float = 0.01

    @property
    def symbol(self) -> str:
        return self.position.symbol

    @property
    def is_open(self) -> bool:
        return self.orders.state in ("PENDING", "OPEN", "PARTIAL")

    def effective_stop(self) -> float:
        """Return the effective stop price (trailing if set, else initial stop)."""
        if self.position.trailing_stop is not None:
            return self.position.trailing_stop
        return self.position.stop_loss

    def stop_needs_update(self) -> bool:
        """Check if IB stop order diverges from core's calculated stop.

        Returns True when the core exit engine has moved the trailing stop
        but IB still has the old price.
        """
        if self.orders.sl_order_id is None:
            return True  # Missing stop → definitely needs update

        effective = self.effective_stop()
        if self.last_ib_stop_price <= 0:
            return True  # Never confirmed

        # Tolerance scales with tick size (default 1 cent for stocks)
        return abs(effective - self.last_ib_stop_price) > self.tick_size

    def stop_missing(self) -> bool:
        """Return True if position has no stop loss order ID.

        NOTE: Spot crypto uses software-managed stops (no IB bracket),
        so this always returns True for them. Callers must check
        is_spot_crypto before acting on this result.
        """
        return self.orders.sl_order_id is None

    def record_stop_failure(self) -> int:
        """Record a stop order modification failure.

        Returns the new consecutive failure count.
        """
        self.orders.consecutive_failures += 1
        return self.orders.consecutive_failures

    def reset_stop_failures(self) -> None:
        """Reset failure counter after successful stop update."""
        self.orders.consecutive_failures = 0
        self.orders.last_stop_check = datetime.now(tz=UTC)

    # =========================================================================
    # Serialization (for JSON state file)
    # =========================================================================

    def to_dict(self) -> dict[str, Any]:
        """Serialize for state file persistence.

        Converts both the core Position and IB order state to a dict
        that can be round-tripped through JSON.
        """
        pos_dict = asdict(self.position)

        # Convert datetime fields to ISO strings
        for key in ("entry_time", "last_reset_time"):
            val = pos_dict.get(key)
            if val is not None and isinstance(val, datetime):
                pos_dict[key] = val.isoformat()

        orders_dict = asdict(self.orders)
        if orders_dict.get("last_stop_check") is not None:
            orders_dict["last_stop_check"] = orders_dict["last_stop_check"].isoformat()

        return {
            "position": pos_dict,
            "orders": orders_dict,
            "last_ib_stop_price": self.last_ib_stop_price,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IBPositionBridge:
        """Deserialize from state file.

        Args:
            data: Dict with "position", "orders", "last_ib_stop_price" keys.

        Returns:
            Reconstructed IBPositionBridge instance.
        """
        pos_data = dict(data["position"])

        # Parse datetime fields (ensure tz-aware for UTC comparison)
        for key in ("entry_time", "last_reset_time"):
            val = pos_data.get(key)
            if val is not None and isinstance(val, str):
                try:
                    dt = datetime.fromisoformat(val)
                    pos_data[key] = dt if dt.tzinfo else dt.replace(tzinfo=UTC)
                except (ValueError, TypeError):
                    pos_data[key] = None

        # Remove None components dict if present (Position expects dict or None)
        if pos_data.get("components") is None:
            pos_data.pop("components", None)

        # Filter out unknown fields that don't exist in Position dataclass
        # This prevents crashes when fields are removed in newer versions
        valid_fields = {f.name for f in dataclasses.fields(Position)}
        pos_data = {k: v for k, v in pos_data.items() if k in valid_fields}

        position = Position(**pos_data)

        # Parse order state
        orders_data = dict(data.get("orders", {}))
        last_check = orders_data.get("last_stop_check")
        if last_check is not None and isinstance(last_check, str):
            try:
                dt = datetime.fromisoformat(last_check)
                orders_data["last_stop_check"] = dt if dt.tzinfo else dt.replace(tzinfo=UTC)
            except (ValueError, TypeError):
                orders_data["last_stop_check"] = None

        # Filter unknown fields for IBOrderState too
        valid_order_fields = {f.name for f in dataclasses.fields(IBOrderState)}
        orders_data = {k: v for k, v in orders_data.items() if k in valid_order_fields}

        orders = IBOrderState(**orders_data)

        return cls(
            position=position,
            orders=orders,
            last_ib_stop_price=data.get("last_ib_stop_price", 0.0),
        )
