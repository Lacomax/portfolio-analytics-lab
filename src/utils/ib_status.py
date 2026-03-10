"""Shared IB heartbeat status reader — single source of truth.

Centralizes the logic for reading ``data/heartbeat_v4.json`` and
determining the IB executor status. Previously duplicated in
``telegram_daemon.py`` and ``scripts/serve_dashboard.py``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from pathlib import Path

logger = logging.getLogger(__name__)

#: Heartbeat older than this is considered stale (seconds).
STALE_THRESHOLD_SECS: int = 300


@dataclass(frozen=True)
class IbHeartbeatStatus:
    """Immutable snapshot of IB executor status from heartbeat file."""

    configured: bool = False
    """True when ``ib_executor`` section exists in heartbeat."""

    connected: bool = False
    """True when configured AND fresh AND ``connected: true``."""

    stale: bool = False
    """True when configured but heartbeat age > STALE_THRESHOLD_SECS.

    When stale, ``positions`` and ``account`` still contain the **last known**
    data from the heartbeat.  Consumers should display this data with a
    staleness indicator rather than hiding it.
    """

    status: Literal["connected", "disconnected", "stale", "off"] = "off"
    """Human-readable status string for UI consumers."""

    dry_run: bool = False
    """Whether IB executor is in dry-run (paper) mode."""

    positions: list[dict[str, Any]] = field(default_factory=list)
    """IB positions — last known data.  Populated when configured, even if stale."""

    account: dict[str, Any] = field(default_factory=dict)
    """IB account summary — last known data.  Populated when configured, even if stale."""

    raw_ib_executor: dict[str, Any] = field(default_factory=dict)
    """Raw ``ib_executor`` dict from heartbeat for downstream consumers."""


def check_ib_heartbeat(
    heartbeat_path: Path,
    stale_threshold: int = STALE_THRESHOLD_SECS,
) -> IbHeartbeatStatus:
    """Read heartbeat_v4.json and determine IB status.

    Parameters
    ----------
    heartbeat_path:
        Path to ``heartbeat_v4.json``.
    stale_threshold:
        Seconds after which heartbeat is considered stale. Default 300.

    Returns
    -------
    IbHeartbeatStatus
        Immutable status snapshot.
    """
    if not heartbeat_path.exists():
        return IbHeartbeatStatus()

    try:
        from src.utils.file_io import safe_read_json

        hb_data = safe_read_json(heartbeat_path)
        if hb_data is None:
            return IbHeartbeatStatus()
    except Exception as exc:
        logger.debug("Could not read heartbeat: %s", exc)
        return IbHeartbeatStatus()

    ib_info = hb_data.get("ib_executor")
    if ib_info is None:
        return IbHeartbeatStatus()

    # Parse timestamp to determine freshness
    try:
        last_hb = datetime.fromisoformat(hb_data.get("timestamp", ""))
        if last_hb.tzinfo is None:
            last_hb = last_hb.replace(tzinfo=UTC)
        age_secs = (datetime.now(tz=UTC) - last_hb).total_seconds()
    except (ValueError, TypeError):
        # Corrupt or missing timestamp — treat as stale
        age_secs = stale_threshold + 1

    dry_run = bool(ib_info.get("dry_run", False))

    # Always preserve last-known positions and account data so consumers
    # can display them with a staleness indicator instead of hiding IB entirely.
    last_positions = ib_info.get("positions", [])
    last_account = ib_info.get("account", {})

    if age_secs < stale_threshold:
        connected = bool(ib_info.get("connected"))
        status: Literal["connected", "disconnected", "stale", "off"] = (
            "connected" if connected else "disconnected"
        )
        return IbHeartbeatStatus(
            configured=True,
            connected=connected,
            stale=False,
            status=status,
            dry_run=dry_run,
            positions=last_positions if connected else [],
            account=last_account if connected else {},
            raw_ib_executor=ib_info,
        )

    # Stale heartbeat — IB was configured but data is too old.
    # Still return last-known positions/account for display purposes.
    return IbHeartbeatStatus(
        configured=True,
        connected=False,
        stale=True,
        status="stale",
        dry_run=dry_run,
        positions=last_positions,
        account=last_account,
        raw_ib_executor=ib_info,
    )
