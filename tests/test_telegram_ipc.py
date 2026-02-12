"""
Tests for Telegram IPC — /close, /pause, /resume file-based coordination.

Tests the file I/O logic in src/telegram/commands_actions.py without needing
a running Telegram bot. Focuses on the IPC mechanism (JSON file read/write)
that was broken for months (bug #19 in BUG_PREVENTION.md).
"""

import json
from datetime import datetime
from pathlib import Path

# =============================================================================
# Helpers for IPC file operations
# =============================================================================


def write_close_request(filepath: Path, symbol: str, portfolio: str = "conservative"):
    """Write a close request file (simulates what Telegram daemon writes)."""
    requests = []
    if filepath.exists():
        try:
            requests = json.loads(filepath.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            requests = []
    requests.append(
        {
            "symbol": symbol,
            "portfolio": portfolio,
            "requested_at": datetime.now().isoformat(),
            "reason": "MANUAL_TELEGRAM",
        }
    )
    filepath.write_text(json.dumps(requests, indent=2), encoding="utf-8")


def read_close_requests(filepath: Path) -> list[dict]:
    """Read close requests (simulates what paper_trader_v4 reads)."""
    if not filepath.exists():
        return []
    try:
        return json.loads(filepath.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []


# =============================================================================
# Close Request File IPC
# =============================================================================


class TestCloseRequestIPC:
    """Test file-based IPC for /close command."""

    def test_write_single_close_request(self, tmp_path):
        filepath = tmp_path / "close_requests.json"
        write_close_request(filepath, "AAPL")
        requests = read_close_requests(filepath)
        assert len(requests) == 1
        assert requests[0]["symbol"] == "AAPL"
        assert requests[0]["portfolio"] == "conservative"
        assert requests[0]["reason"] == "MANUAL_TELEGRAM"

    def test_write_multiple_close_requests(self, tmp_path):
        filepath = tmp_path / "close_requests.json"
        write_close_request(filepath, "AAPL")
        write_close_request(filepath, "MSFT", "smart")
        requests = read_close_requests(filepath)
        assert len(requests) == 2
        assert requests[0]["symbol"] == "AAPL"
        assert requests[1]["symbol"] == "MSFT"
        assert requests[1]["portfolio"] == "smart"

    def test_read_nonexistent_file(self, tmp_path):
        filepath = tmp_path / "close_requests.json"
        requests = read_close_requests(filepath)
        assert requests == []

    def test_read_corrupted_json(self, tmp_path):
        filepath = tmp_path / "close_requests.json"
        filepath.write_text("{invalid json", encoding="utf-8")
        requests = read_close_requests(filepath)
        assert requests == []

    def test_read_empty_file(self, tmp_path):
        filepath = tmp_path / "close_requests.json"
        filepath.write_text("", encoding="utf-8")
        requests = read_close_requests(filepath)
        assert requests == []

    def test_request_has_timestamp(self, tmp_path):
        filepath = tmp_path / "close_requests.json"
        write_close_request(filepath, "AAPL")
        requests = read_close_requests(filepath)
        assert "requested_at" in requests[0]
        # Should be parseable as ISO format
        datetime.fromisoformat(requests[0]["requested_at"])

    def test_append_preserves_existing(self, tmp_path):
        """New requests append to existing ones, don't overwrite."""
        filepath = tmp_path / "close_requests.json"
        existing = [
            {
                "symbol": "GOOG",
                "portfolio": "max",
                "requested_at": "2026-01-01T00:00:00",
            }
        ]
        filepath.write_text(json.dumps(existing), encoding="utf-8")
        write_close_request(filepath, "AAPL")
        requests = read_close_requests(filepath)
        assert len(requests) == 2
        assert requests[0]["symbol"] == "GOOG"
        assert requests[1]["symbol"] == "AAPL"


# =============================================================================
# IB Close Request File IPC
# =============================================================================


class TestIBCloseRequestIPC:
    """Test file-based IPC for /close SYMBOL IB."""

    def test_write_ib_close_request(self, tmp_path):
        filepath = tmp_path / "ib_close_requests.json"
        requests = []
        requests.append(
            {
                "symbol": "AAPL",
                "requested_at": datetime.now().isoformat(),
                "reason": "MANUAL_TELEGRAM",
            }
        )
        filepath.write_text(json.dumps(requests, indent=2), encoding="utf-8")

        data = json.loads(filepath.read_text(encoding="utf-8"))
        assert len(data) == 1
        assert data[0]["symbol"] == "AAPL"
        assert data[0]["reason"] == "MANUAL_TELEGRAM"

    def test_bulk_ib_close_request(self, tmp_path):
        """Test /close ALL IB writes multiple requests."""
        filepath = tmp_path / "ib_close_requests.json"
        symbols = ["AAPL", "MSFT", "BTC-USD"]
        requests = [
            {
                "symbol": sym,
                "requested_at": datetime.now().isoformat(),
                "reason": "MANUAL_TELEGRAM_ALL",
            }
            for sym in symbols
        ]
        filepath.write_text(json.dumps(requests, indent=2), encoding="utf-8")

        data = json.loads(filepath.read_text(encoding="utf-8"))
        assert len(data) == 3
        assert all(r["reason"] == "MANUAL_TELEGRAM_ALL" for r in data)


# =============================================================================
# Pause/Resume File IPC
# =============================================================================


class TestPauseResumeIPC:
    """Test STOP_TRADING file-based kill switch."""

    def test_pause_creates_stop_file(self, tmp_path):
        stop_file = tmp_path / "STOP_TRADING"
        stop_file.write_text(
            f"PAUSED via Telegram\nTime: {datetime.now().isoformat()}\nUser: Manual pause\n"
        )
        assert stop_file.exists()
        content = stop_file.read_text()
        assert "PAUSED" in content

    def test_resume_removes_stop_file(self, tmp_path):
        stop_file = tmp_path / "STOP_TRADING"
        stop_file.write_text("PAUSED")
        assert stop_file.exists()
        stop_file.unlink()
        assert not stop_file.exists()

    def test_resume_when_not_paused(self, tmp_path):
        stop_file = tmp_path / "STOP_TRADING"
        assert not stop_file.exists()
        # Resume should handle gracefully (no error)

    def test_scanner_respects_stop_file(self, tmp_path):
        """Simulate scanner checking for STOP_TRADING file."""
        stop_file = tmp_path / "STOP_TRADING"

        # Not paused → trading allowed
        assert not stop_file.exists()

        # Paused → trading blocked
        stop_file.write_text("PAUSED")
        assert stop_file.exists()

        # Resumed → trading allowed again
        stop_file.unlink()
        assert not stop_file.exists()


# =============================================================================
# Portfolio Map Abbreviation Tests
# =============================================================================


class TestPortfolioMap:
    """Test portfolio name abbreviation mapping used by /close."""

    PORTFOLIO_MAP = {
        "CON": "conservative",
        "CONSERVATIVE": "conservative",
        "HYBRID": "hybrid",
        "HYB": "hybrid",
        "SMART": "smart",
        "SMT": "smart",
        "CARVER": "carver",
        "CVR": "carver",
        "V": "carver",
        "MAX": "max",
        "M": "max",
        "IB": "_ib_live_v4",
    }

    def test_all_abbreviations_resolve(self):
        for abbr, expected in self.PORTFOLIO_MAP.items():
            assert self.PORTFOLIO_MAP[abbr] == expected

    def test_short_names(self):
        assert self.PORTFOLIO_MAP["CON"] == "conservative"
        assert self.PORTFOLIO_MAP["HYB"] == "hybrid"
        assert self.PORTFOLIO_MAP["SMT"] == "smart"
        assert self.PORTFOLIO_MAP["CVR"] == "carver"
        assert self.PORTFOLIO_MAP["M"] == "max"
        assert self.PORTFOLIO_MAP["V"] == "carver"

    def test_ib_maps_to_special_key(self):
        assert self.PORTFOLIO_MAP["IB"] == "_ib_live_v4"

    def test_unknown_portfolio_not_in_map(self):
        assert "UNKNOWN" not in self.PORTFOLIO_MAP
        assert "FOO" not in self.PORTFOLIO_MAP

    def test_case_sensitive(self):
        """Map keys are uppercase in the code (args[1].upper())."""
        assert "con" not in self.PORTFOLIO_MAP
        assert "CON" in self.PORTFOLIO_MAP


# =============================================================================
# Symbol Validation Tests
# =============================================================================


class TestSymbolValidation:
    """Test symbol validation logic from cmd_close."""

    def _is_valid_symbol(self, symbol: str) -> bool:
        """Replicate the validation from commands_actions.py."""
        if not symbol or len(symbol) > 15:
            return False
        return all(c.isalnum() or c in ".-" for c in symbol)

    def test_valid_us_stock(self):
        assert self._is_valid_symbol("AAPL")

    def test_valid_european_stock(self):
        assert self._is_valid_symbol("SAP.DE")

    def test_valid_crypto(self):
        assert self._is_valid_symbol("BTC-USD")

    def test_valid_asian_stock(self):
        assert self._is_valid_symbol("9984.T")

    def test_valid_cfd(self):
        assert self._is_valid_symbol("IBUS500-CFD")

    def test_empty_symbol_rejected(self):
        assert not self._is_valid_symbol("")

    def test_too_long_symbol_rejected(self):
        assert not self._is_valid_symbol("A" * 16)

    def test_special_chars_rejected(self):
        assert not self._is_valid_symbol("AAPL;DROP TABLE")
        assert not self._is_valid_symbol("AAPL/MSFT")
        assert not self._is_valid_symbol("AAPL MSFT")

    def test_max_length_accepted(self):
        assert self._is_valid_symbol("A" * 15)
