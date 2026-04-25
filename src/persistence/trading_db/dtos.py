"""Database-shape dataclasses.

These represent rows as they are stored — one field per column, JSON
columns deserialized lazily via ``from_row``. Domain types like
:class:`src.core.types.Position` are separate and can be constructed
from DTOs at the boundary. Keeping DB shape distinct from domain shape
avoids accidental coupling (e.g., a DB schema change forcing a domain
refactor).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, cast


def _opt_json(raw: str | None) -> dict[str, Any] | None:
    """Parse a nullable JSON TEXT column; treat empty string as None."""
    if not raw:
        return None
    return cast("dict[str, Any]", json.loads(raw))


@dataclass(frozen=True)
class CashEvent:
    id: int
    ts: str
    portfolio: str
    delta_cash: float
    reason: str
    source_table: str | None
    source_id: int | None
    metadata: dict[str, Any] | None

    @classmethod
    def from_row(cls, row: Any) -> CashEvent:
        return cls(
            id=row["id"],
            ts=row["ts"],
            portfolio=row["portfolio"],
            delta_cash=row["delta_cash"],
            reason=row["reason"],
            source_table=row["source_table"],
            source_id=row["source_id"],
            metadata=_opt_json(row["metadata"]),
        )


@dataclass(frozen=True)
class PositionEvent:
    id: int
    ts: str
    portfolio: str
    symbol: str
    event_type: str
    delta_shares: float
    price: float
    stop_before: float | None
    stop_after: float | None
    metadata: dict[str, Any] | None

    @classmethod
    def from_row(cls, row: Any) -> PositionEvent:
        return cls(
            id=row["id"],
            ts=row["ts"],
            portfolio=row["portfolio"],
            symbol=row["symbol"],
            event_type=row["event_type"],
            delta_shares=row["delta_shares"],
            price=row["price"],
            stop_before=row["stop_before"],
            stop_after=row["stop_after"],
            metadata=_opt_json(row["metadata"]),
        )


@dataclass(frozen=True)
class BreakerEvent:
    id: int
    ts: str
    portfolio: str
    breaker_type: str
    state: str
    reason: str
    metadata: dict[str, Any] | None

    @classmethod
    def from_row(cls, row: Any) -> BreakerEvent:
        return cls(
            id=row["id"],
            ts=row["ts"],
            portfolio=row["portfolio"],
            breaker_type=row["breaker_type"],
            state=row["state"],
            reason=row["reason"],
            metadata=_opt_json(row["metadata"]),
        )


@dataclass(frozen=True)
class DecisionRow:
    id: int
    ts: str
    portfolio: str | None
    symbol: str | None
    type: str
    subtype: str | None
    reason: str | None
    details: dict[str, Any] | None
    signal_score: float | None
    signal_quality: str | None
    threshold_value: float | None
    actual_value: float | None

    @classmethod
    def from_row(cls, row: Any) -> DecisionRow:
        return cls(
            id=row["id"],
            ts=row["ts"],
            portfolio=row["portfolio"],
            symbol=row["symbol"],
            type=row["type"],
            subtype=row["subtype"],
            reason=row["reason"],
            details=_opt_json(row["details"]),
            signal_score=row["signal_score"],
            signal_quality=row["signal_quality"],
            threshold_value=row["threshold_value"],
            actual_value=row["actual_value"],
        )


@dataclass(frozen=True)
class SnapshotRow:
    id: int | None  # None when constructing for insert; assigned by DB
    portfolio: str
    ts: str
    equity: float
    cash: float
    realized_pnl: float
    unrealized_pnl: float
    fees_total: float
    open_positions: int
    heat_pct: float
    peak_equity: float
    drawdown_pct: float
    vix: float | None
    consecutive_losses: int
    cooling_until: str | None
    total_trades: int
    wins: int
    losses: int
    total_commissions: float

    @classmethod
    def from_row(cls, row: Any) -> SnapshotRow:
        return cls(
            id=row["id"],
            portfolio=row["portfolio"],
            ts=row["ts"],
            equity=row["equity"],
            cash=row["cash"],
            realized_pnl=row["realized_pnl"],
            unrealized_pnl=row["unrealized_pnl"],
            fees_total=row["fees_total"],
            open_positions=row["open_positions"],
            heat_pct=row["heat_pct"],
            peak_equity=row["peak_equity"],
            drawdown_pct=row["drawdown_pct"],
            vix=row["vix"],
            consecutive_losses=row["consecutive_losses"],
            cooling_until=row["cooling_until"],
            total_trades=row["total_trades"],
            wins=row["wins"],
            losses=row["losses"],
            total_commissions=row["total_commissions"],
        )


@dataclass(frozen=True)
class TradeRow:
    id: int | None
    portfolio: str
    symbol: str
    direction: str
    entry_ts: str
    exit_ts: str
    duration_hours: float
    entry_price: float
    exit_price: float
    shares: float
    pnl_gross: float
    fees: float
    pnl_net: float
    exit_reason: str
    mae: float | None
    mfe: float | None
    signal_score: float | None
    signal_quality: str | None
    multiplier: float
    ib_execution: dict[str, Any] | None
    signal_id: int | None
    created_at: str | None

    @classmethod
    def from_row(cls, row: Any) -> TradeRow:
        return cls(
            id=row["id"],
            portfolio=row["portfolio"],
            symbol=row["symbol"],
            direction=row["direction"],
            entry_ts=row["entry_ts"],
            exit_ts=row["exit_ts"],
            duration_hours=row["duration_hours"],
            entry_price=row["entry_price"],
            exit_price=row["exit_price"],
            shares=row["shares"],
            pnl_gross=row["pnl_gross"],
            fees=row["fees"],
            pnl_net=row["pnl_net"],
            exit_reason=row["exit_reason"],
            mae=row["mae"],
            mfe=row["mfe"],
            signal_score=row["signal_score"],
            signal_quality=row["signal_quality"],
            multiplier=row["multiplier"],
            ib_execution=_opt_json(row["ib_execution"]),
            signal_id=row["signal_id"],
            created_at=row["created_at"],
        )


@dataclass(frozen=True)
class PositionRow:
    portfolio: str
    symbol: str
    entry_time: str
    direction: str
    entry_price: float
    current_price: float | None
    shares: float
    original_shares: float
    stop_loss: float
    trailing_stop: float | None
    target: float
    entry_commission: float
    at_breakeven: bool
    signal_quality: str | None
    signal_score: float | None
    atr: float | None
    highest_price: float | None
    lowest_price: float | None
    partial_exit_done: bool
    mae: float | None
    mfe: float | None
    trailing_resets: int
    multiplier: float
    contract_month: str | None
    margin_cost: float | None
    ib_execution: dict[str, Any] | None
    updated_at: str

    @classmethod
    def from_row(cls, row: Any) -> PositionRow:
        return cls(
            portfolio=row["portfolio"],
            symbol=row["symbol"],
            entry_time=row["entry_time"],
            direction=row["direction"],
            entry_price=row["entry_price"],
            current_price=row["current_price"],
            shares=row["shares"],
            original_shares=row["original_shares"],
            stop_loss=row["stop_loss"],
            trailing_stop=row["trailing_stop"],
            target=row["target"],
            entry_commission=row["entry_commission"],
            at_breakeven=bool(row["at_breakeven"]),
            signal_quality=row["signal_quality"],
            signal_score=row["signal_score"],
            atr=row["atr"],
            highest_price=row["highest_price"],
            lowest_price=row["lowest_price"],
            partial_exit_done=bool(row["partial_exit_done"]),
            mae=row["mae"],
            mfe=row["mfe"],
            trailing_resets=row["trailing_resets"],
            multiplier=row["multiplier"],
            contract_month=row["contract_month"],
            margin_cost=row["margin_cost"],
            ib_execution=_opt_json(row["ib_execution"]),
            updated_at=row["updated_at"],
        )


@dataclass(frozen=True)
class SignalRow:
    id: int | None
    symbol: str
    timestamp: str
    score: float
    direction: str
    confidence: float
    entry_quality: str
    price: float
    stop_loss: float
    target: float
    risk_reward: float
    recommendation: str | None
    components: dict[str, Any] | None
    status: str
    notes: str | None
    trade_result: float | None
    created_at: str | None

    @classmethod
    def from_row(cls, row: Any) -> SignalRow:
        return cls(
            id=row["id"],
            symbol=row["symbol"],
            timestamp=row["timestamp"],
            score=row["score"],
            direction=row["direction"],
            confidence=row["confidence"],
            entry_quality=row["entry_quality"],
            price=row["price"],
            stop_loss=row["stop_loss"],
            target=row["target"],
            risk_reward=row["risk_reward"],
            recommendation=row["recommendation"],
            components=_opt_json(row["components"]),
            status=row["status"],
            notes=row["notes"],
            trade_result=row["trade_result"],
            created_at=row["created_at"],
        )
