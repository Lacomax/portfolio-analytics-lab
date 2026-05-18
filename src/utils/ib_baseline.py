"""Persisted baseline for IB account NLV.

The paper portfolios all start from a known ``$10,000`` initial capital,
so ``Tot = Real + Unrl - Fees`` satisfies the invariant
``Eq == 10_000 + Tot``. The IB live account does *not* — its equity is
broker-sourced (NLV = funded cash + position market value, with FX
conversion + dividends + broker interest baked in) and bears no
relation to the synthetic ``$10K + paper_pnl`` arithmetic. Concretely:
on 2026-05-18 the bot reported ``Eq_IB=$12,783`` and
``Tot_IB=-$868``, implying a phantom initial of $13,651.

This module persists the **first** NLV reading captured by the bot.
After that, ``Tot_IB`` can be rendered as ``NLV_now - baseline``, which
*is* the user-observable economic delta of the broker account since
the bot took over. It's not a true P&L (it can't separate funding
events from trading P&L), but it's far less misleading than the
paper-style formula that produces ``Tot=-868`` when the account is
visibly up.

Storage layout (StateStore, namespace ``ib``, key ``baseline``)::

    {
        "nlv":           12783.4,
        "captured_at":   "2026-05-18T07:22:03+00:00",
        "_schema_version": 1
    }

Once written, ``nlv`` is treated as immutable. A future ``/baseline
reset`` Telegram command (not in this PR) can rewrite it explicitly
if the operator deposits or withdraws funds.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from src.persistence.store import StateStore

logger = logging.getLogger(__name__)

_STORE = StateStore()
_NAMESPACE = "ib"
_KEY_BASELINE = "baseline"
_SCHEMA_VERSION = 1


def get_baseline_nlv() -> float | None:
    """Return the persisted IB baseline NLV in USD, or ``None`` if unset.

    ``None`` means the bot has not yet observed a successful NLV read
    from the IB account. In that case ``/status`` falls back to the
    legacy synthetic formula so the display still works.
    """
    raw = _STORE.read(_NAMESPACE, _KEY_BASELINE, schema_version=_SCHEMA_VERSION)
    if not raw or not isinstance(raw, dict):
        return None
    nlv = raw.get("nlv")
    if nlv is None:
        return None
    try:
        return float(nlv)
    except (TypeError, ValueError):
        logger.warning("IB baseline nlv could not be coerced to float: %r", nlv)
        return None


def set_baseline_nlv(nlv: float) -> None:
    """Persist the IB baseline NLV. Overwrites any existing value.

    Call this from an explicit operator action (e.g. a future
    ``/baseline reset`` Telegram handler) — auto-capture for the
    first-seen NLV must go through ``ensure_baseline_captured``
    which is idempotent.
    """
    payload: dict[str, Any] = {
        "nlv": float(nlv),
        "captured_at": datetime.now(tz=UTC).isoformat(),
    }
    _STORE.write(_NAMESPACE, _KEY_BASELINE, payload, schema_version=_SCHEMA_VERSION)
    logger.info("IB baseline NLV set to %.2f USD", nlv)


def ensure_baseline_captured(current_nlv: float) -> float | None:
    """Capture ``current_nlv`` as the baseline if none is stored yet.

    Idempotent: returns the existing baseline unchanged on subsequent
    calls. Designed to be safe to invoke from ``paper_trader_v4``
    every cycle — the StateStore read is the only cost in the common
    case.

    Args:
        current_nlv: latest broker NLV. Must be > 0 to be considered
            valid; the IB API can briefly report 0 during reconnect.

    Returns:
        The baseline NLV (existing or newly captured), or ``None`` if
        ``current_nlv`` was non-positive and no baseline existed yet.
    """
    existing = get_baseline_nlv()
    if existing is not None:
        return existing
    if current_nlv <= 0:
        # Don't capture a degenerate snapshot during reconnect/auth
        # transitions — IB momentarily returns NLV=0 in those windows.
        return None
    set_baseline_nlv(current_nlv)
    return current_nlv
