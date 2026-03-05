"""Reconcile paper positions against IB positions on startup."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.core.types import Position

logger = logging.getLogger(__name__)


@dataclass
class ReconcileAction:
    symbol: str
    action: str  # SYNC | CLOSE_PAPER | ORPHAN_IB | PAPER_ONLY
    details: str = ""


def reconcile_positions(
    paper_positions: dict[str, Position],
    ib_positions: dict[str, dict[str, Any]],
) -> list[ReconcileAction]:
    """Compare paper vs IB positions, return list of actions needed."""
    actions = []
    all_symbols = set(paper_positions.keys()) | set(ib_positions.keys())

    for symbol in sorted(all_symbols):
        in_paper = symbol in paper_positions
        in_ib = symbol in ib_positions

        if in_paper and in_ib:
            actions.append(ReconcileAction(symbol, "SYNC", "Both have position"))
        elif in_paper and not in_ib:
            pos = paper_positions[symbol]
            ib_exec = getattr(pos, "ib_execution", None)
            # Only CLOSE_PAPER if IB entry was actually successful (Bug #39)
            if ib_exec is None or ib_exec.get("status") == "FAILED":
                actions.append(
                    ReconcileAction(
                        symbol,
                        "PAPER_ONLY",
                        "Position was never sent to IB (no ib_execution or FAILED)",
                    )
                )
            else:
                actions.append(
                    ReconcileAction(
                        symbol,
                        "CLOSE_PAPER",
                        "IB filled offline — close paper position",
                    )
                )
        elif not in_paper and in_ib:
            actions.append(
                ReconcileAction(
                    symbol,
                    "ORPHAN_IB",
                    f"IB has position not in paper (shares={ib_positions[symbol].get('shares')})",
                )
            )

    return actions
