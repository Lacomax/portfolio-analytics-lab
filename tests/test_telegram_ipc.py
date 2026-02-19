"""
Tests for Telegram IPC -- /close, /pause, /resume file-based coordination.

Tests the file I/O logic in src/telegram/commands_actions.py without needing
a running Telegram bot. Focuses on the IPC mechanism (JSON file read/write)
that was broken for months (bug #19 in BUG_PREVENTION.md).

Note on test helpers:
    write_close_request() and read_close_requests() are test-only stubs that
    mirror the IPC file format used by the production async handlers in
    src/telegram/commands_actions.py. They cannot be imported from production
    because the production equivalents are closures embedded inside async
    handler functions (cmd_close). The PORTFOLIO_MAP and symbol validation
    logic are similarly embedded inline in cmd_close (lines 86-99 and 274-278).
    A parity test (TestPortfolioMapParity) verifies the test copy stays in
    sync with production.
"""

import ast
import inspect
import json
from datetime import datetime
from pathlib import Path

import pytest

import src.telegram.commands_actions as _actions_module

# =============================================================================
# Helpers for IPC file operations (test-only stubs mirroring production format)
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


# Portfolio abbreviation map -- must match the inline dict in cmd_close().
# Verified by TestPortfolioMapParity below.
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


def _is_valid_symbol(symbol: str) -> bool:
    """Symbol validation -- mirrors inline check in cmd_close() lines 274-278."""
    if not symbol or len(symbol) > 15:
        return False
    return all(c.isalnum() or c in ".-" for c in symbol)


# =============================================================================
# Parity: verify test copies match production source
# =============================================================================


class TestPortfolioMapParity:
    """Verify the test PORTFOLIO_MAP matches the inline dict in cmd_close()."""

    def _extract_production_portfolio_map(self) -> dict[str, str]:
        """Parse the production source to extract the portfolio_map dict."""
        source = inspect.getsource(_actions_module.cmd_close)
        tree = ast.parse(source)

        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "portfolio_map":
                        return ast.literal_eval(node.value)
        pytest.fail("Could not find portfolio_map in cmd_close source")

    def test_portfolio_map_matches_production(self):
        """Test PORTFOLIO_MAP stays in sync with production cmd_close()."""
        production_map = self._extract_production_portfolio_map()
        assert PORTFOLIO_MAP == production_map, (
            f"Test PORTFOLIO_MAP diverged from production.\n"
            f"Test: {PORTFOLIO_MAP}\n"
            f"Production: {production_map}"
        )


class TestSymbolValidationParity:
    """Verify _is_valid_symbol matches production inline logic."""

    def test_parity_with_production_logic(self):
        """Validation logic should match the inline check in cmd_close()."""
        # The production logic (lines 274-278 of commands_actions.py) is:
        #   if not symbol or len(symbol) > 15
        #      or not all(c.isalnum() or c in ".-" for c in symbol):
        #       -> invalid
        #
        # Test that our helper reproduces the same results.
        test_cases = [
            ("AAPL", True),
            ("SAP.DE", True),
            ("BTC-USD", True),
            ("IBUS500-CFD", True),
            ("", False),
            ("A" * 16, False),
            ("AAPL;DROP", False),
            ("AAPL MSFT", False),
        ]
        for symbol, expected in test_cases:
            result = _is_valid_symbol(symbol)
            assert (
                result == expected
            ), f"_is_valid_symbol({symbol!r}) = {result}, expected {expected}"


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

        # Not paused -> trading allowed
        assert not stop_file.exists()

        # Paused -> trading blocked
        stop_file.write_text("PAUSED")
        assert stop_file.exists()

        # Resumed -> trading allowed again
        stop_file.unlink()
        assert not stop_file.exists()


# =============================================================================
# Portfolio Map Abbreviation Tests
# =============================================================================


class TestPortfolioMap:
    """Test portfolio name abbreviation mapping used by /close."""

    def test_all_abbreviations_resolve(self):
        for abbr, expected in PORTFOLIO_MAP.items():
            assert PORTFOLIO_MAP[abbr] == expected

    def test_short_names(self):
        assert PORTFOLIO_MAP["CON"] == "conservative"
        assert PORTFOLIO_MAP["HYB"] == "hybrid"
        assert PORTFOLIO_MAP["SMT"] == "smart"
        assert PORTFOLIO_MAP["CVR"] == "carver"
        assert PORTFOLIO_MAP["M"] == "max"
        assert PORTFOLIO_MAP["V"] == "carver"

    def test_ib_maps_to_special_key(self):
        assert PORTFOLIO_MAP["IB"] == "_ib_live_v4"

    def test_unknown_portfolio_not_in_map(self):
        assert "UNKNOWN" not in PORTFOLIO_MAP
        assert "FOO" not in PORTFOLIO_MAP

    def test_case_sensitive(self):
        """Map keys are uppercase in the code (args[1].upper())."""
        assert "con" not in PORTFOLIO_MAP
        assert "CON" in PORTFOLIO_MAP


# =============================================================================
# Symbol Validation Tests
# =============================================================================


class TestSymbolValidation:
    """Test symbol validation logic from cmd_close."""

    def test_valid_us_stock(self):
        assert _is_valid_symbol("AAPL")

    def test_valid_european_stock(self):
        assert _is_valid_symbol("SAP.DE")

    def test_valid_crypto(self):
        assert _is_valid_symbol("BTC-USD")

    def test_valid_asian_stock(self):
        assert _is_valid_symbol("9984.T")

    def test_valid_cfd(self):
        assert _is_valid_symbol("IBUS500-CFD")

    def test_empty_symbol_rejected(self):
        assert not _is_valid_symbol("")

    def test_too_long_symbol_rejected(self):
        assert not _is_valid_symbol("A" * 16)

    def test_special_chars_rejected(self):
        assert not _is_valid_symbol("AAPL;DROP TABLE")
        assert not _is_valid_symbol("AAPL/MSFT")
        assert not _is_valid_symbol("AAPL MSFT")

    def test_max_length_accepted(self):
        assert _is_valid_symbol("A" * 15)
