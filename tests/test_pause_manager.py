"""Tests for per-portfolio pause manager."""

import json

import pytest

from src.utils.pause_manager import (
    PORTFOLIO_KEYS,
    _resolve_name,
    get_paused_display,
    get_paused_portfolios,
    is_paused,
    pause_all,
    pause_portfolio,
    resume_all,
    resume_portfolio,
)


@pytest.fixture(autouse=True)
def _isolate_pause_files(tmp_path, monkeypatch):
    """Redirect pause_manager files to tmp_path for test isolation."""
    paused_file = tmp_path / "paused_portfolios.json"
    lock_file = tmp_path / "paused_portfolios.json.lock"
    monkeypatch.setattr("src.utils.pause_manager.PAUSED_FILE", paused_file)
    monkeypatch.setattr("src.utils.pause_manager._LOCK_FILE", lock_file)


class TestResolveNames:
    def test_short_names(self):
        assert _resolve_name("CON") == "conservative"
        assert _resolve_name("HYB") == "hybrid"
        assert _resolve_name("SMT") == "smart"
        assert _resolve_name("CVR") == "carver"
        assert _resolve_name("MAX") == "max"
        assert _resolve_name("IB") == "_ib"
        assert _resolve_name("ALL") == "ALL"

    def test_full_names(self):
        assert _resolve_name("CONSERVATIVE") == "conservative"
        assert _resolve_name("SMART") == "smart"

    def test_case_insensitive(self):
        assert _resolve_name("con") == "conservative"
        assert _resolve_name("Smt") == "smart"

    def test_unknown_lowered(self):
        assert _resolve_name("UNKNOWN") == "unknown"


class TestPauseResume:
    def test_pause_single_portfolio(self):
        key = pause_portfolio("SMT", "Emergency halt")
        assert key == "smart"
        assert is_paused("smart")
        assert is_paused("SMT")
        assert not is_paused("conservative")

    def test_pause_multiple(self):
        pause_portfolio("SMT", "reason 1")
        pause_portfolio("CVR", "reason 2")
        paused = get_paused_portfolios()
        assert "smart" in paused
        assert "carver" in paused
        assert len(paused) == 2

    def test_resume_single(self):
        pause_portfolio("SMT", "test")
        assert is_paused("smart")
        result = resume_portfolio("SMT")
        assert result is True
        assert not is_paused("smart")

    def test_resume_not_paused(self):
        result = resume_portfolio("SMT")
        assert result is False

    def test_pause_all(self):
        pause_all("Manual")
        for key in PORTFOLIO_KEYS:
            assert is_paused(key)

    def test_resume_all(self):
        pause_all("test")
        count = resume_all()
        assert count == 5
        for key in PORTFOLIO_KEYS:
            assert not is_paused(key)

    def test_resume_all_empty(self):
        count = resume_all()
        assert count == 0

    def test_pause_ib(self):
        pause_portfolio("IB", "test")
        assert is_paused("_ib")
        resume_portfolio("IB")
        assert not is_paused("_ib")


class TestPausedDisplay:
    def test_empty(self):
        assert get_paused_display() == ""

    def test_single(self):
        pause_portfolio("smart", "test")
        display = get_paused_display()
        assert "SMT" in display

    def test_multiple(self):
        pause_portfolio("smart", "test")
        pause_portfolio("carver", "test")
        display = get_paused_display()
        assert "SMT" in display
        assert "CVR" in display


class TestPersistence:
    def test_data_persists(self, tmp_path):
        pause_portfolio("SMT", "persist test")
        # Read raw JSON
        import src.utils.pause_manager as pm

        raw = json.loads(pm.PAUSED_FILE.read_text())
        assert "smart" in raw
        assert raw["smart"]["reason"] == "persist test"
        assert "time" in raw["smart"]

    def test_corrupt_file_handled(self, tmp_path):
        import src.utils.pause_manager as pm

        pm.PAUSED_FILE.write_text("not valid json")
        # Should not raise, returns empty
        assert get_paused_portfolios() == {}

    def test_missing_file_handled(self):
        # File doesn't exist yet — should return empty
        assert get_paused_portfolios() == {}
