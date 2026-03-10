"""Tests for src.utils.ib_status — shared IB heartbeat status reader."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from src.utils.ib_status import IbHeartbeatStatus, check_ib_heartbeat


class TestCheckIbHeartbeatMissing:
    """When heartbeat file doesn't exist or is corrupt."""

    def test_missing_file(self, tmp_path: Path) -> None:
        result = check_ib_heartbeat(tmp_path / "nonexistent.json")
        assert result == IbHeartbeatStatus()
        assert result.status == "off"
        assert not result.configured

    def test_corrupt_json(self, tmp_path: Path) -> None:
        hb = tmp_path / "heartbeat_v4.json"
        hb.write_text("{bad json", encoding="utf-8")
        result = check_ib_heartbeat(hb)
        assert result.status == "off"

    def test_no_ib_executor_section(self, tmp_path: Path) -> None:
        hb = tmp_path / "heartbeat_v4.json"
        hb.write_text(
            json.dumps({"timestamp": datetime.now(tz=UTC).isoformat(), "pid": 123}),
            encoding="utf-8",
        )
        result = check_ib_heartbeat(hb)
        assert result.status == "off"
        assert not result.configured


class TestCheckIbHeartbeatConnected:
    """When heartbeat is fresh and IB is connected."""

    def test_connected(self, tmp_path: Path) -> None:
        hb = tmp_path / "heartbeat_v4.json"
        positions = [{"symbol": "AAPL", "shares": 10, "unrealized_pnl": 5.0}]
        account = {"gross_position_value": 5000.0}
        hb.write_text(
            json.dumps(
                {
                    "timestamp": datetime.now(tz=UTC).isoformat(),
                    "ib_executor": {
                        "connected": True,
                        "dry_run": False,
                        "positions": positions,
                        "account": account,
                    },
                }
            ),
            encoding="utf-8",
        )
        result = check_ib_heartbeat(hb)
        assert result.configured is True
        assert result.connected is True
        assert result.stale is False
        assert result.status == "connected"
        assert result.dry_run is False
        assert len(result.positions) == 1
        assert result.account["gross_position_value"] == 5000.0

    def test_disconnected_no_prior_data(self, tmp_path: Path) -> None:
        """Fresh heartbeat, disconnected, no prior positions — returns empty."""
        hb = tmp_path / "heartbeat_v4.json"
        hb.write_text(
            json.dumps(
                {
                    "timestamp": datetime.now(tz=UTC).isoformat(),
                    "ib_executor": {"connected": False, "dry_run": True},
                }
            ),
            encoding="utf-8",
        )
        result = check_ib_heartbeat(hb)
        assert result.configured is True
        assert result.connected is False
        assert result.status == "disconnected"
        assert result.dry_run is True
        assert result.positions == []
        assert result.account == {}

    def test_disconnected_preserves_last_known_data(self, tmp_path: Path) -> None:
        """Fresh heartbeat, disconnected, but positions/account in heartbeat — preserved."""
        hb = tmp_path / "heartbeat_v4.json"
        positions = [{"symbol": "ES", "shares": 1, "unrealized_pnl": -50.0}]
        account = {"gross_position_value": 3200.0, "net_liquidation": 125000.0}
        hb.write_text(
            json.dumps(
                {
                    "timestamp": datetime.now(tz=UTC).isoformat(),
                    "ib_executor": {
                        "connected": False,
                        "dry_run": False,
                        "positions": positions,
                        "account": account,
                    },
                }
            ),
            encoding="utf-8",
        )
        result = check_ib_heartbeat(hb)
        assert result.configured is True
        assert result.connected is False
        assert result.status == "disconnected"
        assert result.stale is False
        assert len(result.positions) == 1
        assert result.positions[0]["symbol"] == "ES"
        assert result.account["gross_position_value"] == 3200.0


class TestCheckIbHeartbeatStale:
    """When heartbeat is too old."""

    def test_stale_heartbeat(self, tmp_path: Path) -> None:
        hb = tmp_path / "heartbeat_v4.json"
        old_ts = (datetime.now(tz=UTC) - timedelta(seconds=600)).isoformat()
        hb.write_text(
            json.dumps(
                {
                    "timestamp": old_ts,
                    "ib_executor": {
                        "connected": True,
                        "positions": [{"symbol": "AAPL"}],
                        "account": {"net_liquidation": 100000},
                    },
                }
            ),
            encoding="utf-8",
        )
        result = check_ib_heartbeat(hb)
        assert result.configured is True
        assert result.connected is False
        assert result.stale is True
        assert result.status == "stale"
        # Stale still returns last-known data for display
        assert len(result.positions) == 1
        assert result.positions[0]["symbol"] == "AAPL"
        assert result.account["net_liquidation"] == 100000

    def test_corrupt_timestamp_treated_as_stale(self, tmp_path: Path) -> None:
        hb = tmp_path / "heartbeat_v4.json"
        hb.write_text(
            json.dumps(
                {
                    "timestamp": "not-a-date",
                    "ib_executor": {"connected": True},
                }
            ),
            encoding="utf-8",
        )
        result = check_ib_heartbeat(hb)
        assert result.stale is True
        assert result.status == "stale"

    def test_dry_run_propagated(self, tmp_path: Path) -> None:
        hb = tmp_path / "heartbeat_v4.json"
        hb.write_text(
            json.dumps(
                {
                    "timestamp": datetime.now(tz=UTC).isoformat(),
                    "ib_executor": {"connected": True, "dry_run": True},
                }
            ),
            encoding="utf-8",
        )
        result = check_ib_heartbeat(hb)
        assert result.dry_run is True
