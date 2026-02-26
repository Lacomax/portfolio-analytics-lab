"""TraderState — Mutable financial state for IB Live V4.

Replaces the error-prone mutable wrapper list pattern::

    # OLD (bug-prone: forget to read back → stale state)
    cash_w = [self.cash]
    exit_executor.update_all_positions(..., cash=cash_w, ...)
    self.cash = cash_w[0]  # easy to forget

    # NEW (single shared object, no read-back needed)
    exit_executor.update_all_positions(..., state=self.state, ...)

Thread safety: ``state.lock`` should be acquired around batch updates
that must appear atomic (e.g. save_state reads all scalars).

Created: v3.57.8 (2026-02-18)
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import datetime


@dataclass
class TraderState:
    """Mutable financial state shared between orchestrator and modules.

    Passed by reference to ``exit_executor``, ``entry_executor``, etc.
    Modules mutate ``state.cash``, ``state.equity`` directly instead of
    using the old ``cash[0]`` wrapper list pattern.
    """

    cash: float = 10_000.0
    equity: float = 10_000.0
    total_commissions: float = 0.0
    peak_equity: float = 10_000.0
    consecutive_losses: int = 0
    cooling_until: datetime | None = None
    loss_times: list[datetime] = field(default_factory=list)
    day_start_equity: float = 10_000.0
    day_start_date: str = ""

    # IB-reported PnL (from reqPnL streaming, None = not subscribed)
    ib_daily_pnl: float | None = None
    ib_unrealized_pnl: float | None = None
    ib_realized_pnl: float | None = None

    # Thread safety: acquire around batch reads (save_state) or writes
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)
