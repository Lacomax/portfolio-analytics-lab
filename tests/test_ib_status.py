"""Tests for src.utils.ib_status — shared IB heartbeat status reader."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from src.utils.ib_status import IbHeartbeatStatus, check_ib_heartbeat


@pytest.fixture(autouse=True)
def _isolate_heartbeats(tmp_path: Path, monkeypatch):
    """Redirect the heartbeats StateStore to tmp_path.

    Required because ``check_ib_heartbeat()`` reads via
    ``src.utils.heartbeats.read_heartbeat("paper_v4")``, which hits a
    module-level StateStore. Without isolation, tests read (and worse,
    migrate) production heartbeat data.
    """
    from src.persistence.store import StateStore
    from src.utils import heartbeats as hb_mod

    monkeypatch.setattr(hb_mod, "_STORE", StateStore(tmp_path / "state"))


def _write_hb(payload: dict) -> None:
    """Write a heartbeat payload to the (tmp-rooted) StateStore."""
    from src.utils.heartbeats import write_heartbeat

    write_heartbeat("paper_v4", payload)


class TestCheckIbHeartbeatMissing:
    """When heartbeat file doesn't exist or is corrupt."""

    def test_missing_file(self) -> None:
        result = check_ib_heartbeat()
        assert result == IbHeartbeatStatus()
        assert result.status == "off"
        assert not result.configured

    def test_corrupt_json(self, tmp_path: Path) -> None:
        # Write garbage into the StateStore-backed file path.
        store_file = tmp_path / "state" / "heartbeat" / "paper_v4.json"
        store_file.parent.mkdir(parents=True, exist_ok=True)
        store_file.write_text("{bad json", encoding="utf-8")
        result = check_ib_heartbeat()
        assert result.status == "off"

    def test_no_ib_executor_section(self) -> None:
        _write_hb({"timestamp": datetime.now(tz=UTC).isoformat(), "pid": 123})
        result = check_ib_heartbeat()
        assert result.status == "off"
        assert not result.configured


class TestCheckIbHeartbeatConnected:
    """When heartbeat is fresh and IB is connected."""

    def test_connected(self) -> None:
        positions = [{"symbol": "AAPL", "shares": 10, "unrealized_pnl": 5.0}]
        account = {"gross_position_value": 5000.0}
        _write_hb(
            {
                "timestamp": datetime.now(tz=UTC).isoformat(),
                "ib_executor": {
                    "connected": True,
                    "dry_run": False,
                    "positions": positions,
                    "account": account,
                },
            }
        )
        result = check_ib_heartbeat()
        assert result.configured is True
        assert result.connected is True
        assert result.stale is False
        assert result.status == "connected"
        assert result.dry_run is False
        assert len(result.positions) == 1
        assert result.account["gross_position_value"] == 5000.0

    def test_disconnected_no_prior_data(self) -> None:
        """Fresh heartbeat, disconnected, no prior positions — returns empty."""
        _write_hb(
            {
                "timestamp": datetime.now(tz=UTC).isoformat(),
                "ib_executor": {"connected": False, "dry_run": True},
            }
        )
        result = check_ib_heartbeat()
        assert result.configured is True
        assert result.connected is False
        assert result.status == "disconnected"
        assert result.dry_run is True
        assert result.positions == []
        assert result.account == {}

    def test_disconnected_preserves_last_known_data(self) -> None:
        """Fresh heartbeat, disconnected, but positions/account in heartbeat — preserved."""
        positions = [{"symbol": "ES", "shares": 1, "unrealized_pnl": -50.0}]
        account = {"gross_position_value": 3200.0, "net_liquidation": 125000.0}
        _write_hb(
            {
                "timestamp": datetime.now(tz=UTC).isoformat(),
                "ib_executor": {
                    "connected": False,
                    "dry_run": False,
                    "positions": positions,
                    "account": account,
                },
            }
        )
        result = check_ib_heartbeat()
        assert result.configured is True
        assert result.connected is False
        assert result.status == "disconnected"
        assert result.stale is False
        assert len(result.positions) == 1
        assert result.positions[0]["symbol"] == "ES"
        assert result.account["gross_position_value"] == 3200.0


class TestCheckIbHeartbeatStale:
    """When heartbeat is too old."""

    def test_stale_heartbeat(self) -> None:
        old_ts = (datetime.now(tz=UTC) - timedelta(seconds=600)).isoformat()
        _write_hb(
            {
                "timestamp": old_ts,
                "ib_executor": {
                    "connected": True,
                    "positions": [{"symbol": "AAPL"}],
                    "account": {"net_liquidation": 100000},
                },
            }
        )
        result = check_ib_heartbeat()
        assert result.configured is True
        assert result.connected is False
        assert result.stale is True
        assert result.status == "stale"
        # Stale still returns last-known data for display
        assert len(result.positions) == 1
        assert result.positions[0]["symbol"] == "AAPL"
        assert result.account["net_liquidation"] == 100000

    def test_corrupt_timestamp_treated_as_stale(self) -> None:
        _write_hb({"timestamp": "not-a-date", "ib_executor": {"connected": True}})
        result = check_ib_heartbeat()
        assert result.stale is True
        assert result.status == "stale"

    def test_dry_run_propagated(self) -> None:
        _write_hb(
            {
                "timestamp": datetime.now(tz=UTC).isoformat(),
                "ib_executor": {"connected": True, "dry_run": True},
            }
        )
        result = check_ib_heartbeat()
        assert result.dry_run is True
