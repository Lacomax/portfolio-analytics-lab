"""Tests for per-portfolio pause manager."""

import json

import pytest

from src.utils.pause_manager import (
    DRAWDOWN_RE_HALT_BUFFER,
    PORTFOLIO_KEYS,
    _resolve_name,
    clear_drawdown_override,
    get_drawdown_override,
    get_paused_display,
    get_paused_portfolios,
    is_paused,
    pause_all,
    pause_portfolio,
    resume_all,
    resume_portfolio,
    set_drawdown_override,
    should_override_halt,
)


@pytest.fixture(autouse=True)
def _isolate_pause_files(tmp_path, monkeypatch):
    """Redirect pause_manager state to tmp_path for test isolation.

    StateStore is swapped in-place so every read/write lands under
    ``tmp_path/state/pause/``. Legacy paths are also redirected so the
    one-shot migration helper can be exercised without touching
    ``data/`` on the real filesystem.
    """
    from src.persistence.store import StateStore

    monkeypatch.setattr("src.utils.pause_manager._STORE", StateStore(tmp_path / "state"))
    monkeypatch.setattr(
        "src.utils.pause_manager._LEGACY_PAUSED_FILE", tmp_path / "paused_portfolios.json"
    )
    monkeypatch.setattr(
        "src.utils.pause_manager._LEGACY_OVERRIDE_FILE", tmp_path / "drawdown_overrides.json"
    )
    # Back-compat aliases still pointed at the legacy paths for tests that
    # probe them directly (migration tests).
    monkeypatch.setattr("src.utils.pause_manager.PAUSED_FILE", tmp_path / "paused_portfolios.json")
    monkeypatch.setattr(
        "src.utils.pause_manager.OVERRIDE_FILE", tmp_path / "drawdown_overrides.json"
    )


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
        # Read raw JSON from the StateStore-backed path.
        store_file = tmp_path / "state" / "pause" / "portfolios.json"
        raw = json.loads(store_file.read_text())
        assert "smart" in raw
        assert raw["smart"]["reason"] == "persist test"
        assert "time" in raw["smart"]
        assert raw["_schema_version"] == 1  # StateStore tags every payload

    def test_corrupt_store_handled(self, tmp_path):
        # Corrupt the StateStore file directly.
        store_file = tmp_path / "state" / "pause" / "portfolios.json"
        store_file.parent.mkdir(parents=True, exist_ok=True)
        store_file.write_text("not valid json")
        # Should not raise, returns empty
        assert get_paused_portfolios() == {}

    def test_missing_file_handled(self):
        # File doesn't exist yet — should return empty
        assert get_paused_portfolios() == {}

    def test_legacy_file_migrated_on_first_read(self, tmp_path):
        """Legacy data/paused_portfolios.json contents migrate into StateStore."""
        import src.utils.pause_manager as pm

        legacy = pm._LEGACY_PAUSED_FILE
        legacy.parent.mkdir(parents=True, exist_ok=True)
        legacy.write_text(json.dumps({"smart": {"reason": "legacy halt", "time": "t0"}}))
        # First read triggers migration
        data = get_paused_portfolios()
        assert data == {"smart": {"reason": "legacy halt", "time": "t0"}}
        # Legacy file is removed
        assert not legacy.exists()
        # StateStore file now has the payload
        store_file = tmp_path / "state" / "pause" / "portfolios.json"
        assert store_file.exists()


class TestDrawdownOverride:
    """Tests for the drawdown override system (v3.117.0).

    When /resume is used on a drawdown-halted portfolio, the halt should
    not re-trigger until drawdown worsens by DRAWDOWN_RE_HALT_BUFFER (5pp).
    """

    def test_buffer_constant(self):
        assert DRAWDOWN_RE_HALT_BUFFER == 5.0

    def test_set_and_get_override(self):
        set_drawdown_override("smart", 10.3)
        assert get_drawdown_override("smart") == 10.3

    def test_get_override_none_when_not_set(self):
        assert get_drawdown_override("smart") is None

    def test_clear_override(self):
        set_drawdown_override("smart", 10.3)
        clear_drawdown_override("smart")
        assert get_drawdown_override("smart") is None

    def test_clear_nonexistent_is_noop(self):
        clear_drawdown_override("smart")  # Should not raise

    def test_should_override_within_buffer(self):
        """Drawdown hasn't worsened past buffer — override active."""
        set_drawdown_override("smart", 10.3)
        # 10.3 + 5.0 = 15.3 threshold. 12.0 < 15.3 → override
        assert should_override_halt("smart", 12.0) is True

    def test_should_override_at_same_level(self):
        """Same drawdown as when resumed — override active."""
        set_drawdown_override("smart", 10.3)
        assert should_override_halt("smart", 10.3) is True

    def test_should_not_override_past_buffer(self):
        """Drawdown worsened past buffer — re-halt."""
        set_drawdown_override("smart", 10.3)
        # 10.3 + 5.0 = 15.3. 16.0 >= 15.3 → no override
        assert should_override_halt("smart", 16.0) is False

    def test_should_not_override_at_exact_buffer(self):
        """At exact buffer boundary — re-halt (not strictly less)."""
        set_drawdown_override("smart", 10.0)
        # 10.0 + 5.0 = 15.0. 15.0 is NOT < 15.0 → no override
        assert should_override_halt("smart", 15.0) is False

    def test_should_not_override_without_override_set(self):
        assert should_override_halt("smart", 10.0) is False

    def test_resume_sets_override_for_drawdown_halt(self):
        """When resuming a drawdown-halted portfolio, override is auto-set."""
        pause_portfolio("smart", "Emergency halt (drawdown 10.3% >= 10.0%)")
        resume_portfolio("smart")
        assert not is_paused("smart")
        assert get_drawdown_override("smart") == pytest.approx(10.3)

    def test_resume_does_not_set_override_for_manual_pause(self):
        """Manual pause (/pause SMT) should NOT set drawdown override."""
        pause_portfolio("smart", "Manual Telegram pause")
        resume_portfolio("smart")
        assert get_drawdown_override("smart") is None

    def test_resume_all_sets_overrides_for_drawdown_halts(self):
        """resume_all() sets overrides for all drawdown-halted portfolios."""
        pause_portfolio("smart", "Emergency halt (drawdown 10.3% >= 10.0%)")
        pause_portfolio("carver", "Emergency halt (drawdown 15.1% >= 10.0%)")
        pause_portfolio("hybrid", "Manual Telegram pause")
        resume_all()
        assert get_drawdown_override("smart") == pytest.approx(10.3)
        assert get_drawdown_override("carver") == pytest.approx(15.1)
        assert get_drawdown_override("hybrid") is None  # Manual, no override

    def test_multiple_portfolios_independent(self):
        """Overrides are per-portfolio, not global."""
        set_drawdown_override("smart", 10.3)
        set_drawdown_override("carver", 15.1)
        assert get_drawdown_override("smart") == 10.3
        assert get_drawdown_override("carver") == 15.1
        clear_drawdown_override("smart")
        assert get_drawdown_override("smart") is None
        assert get_drawdown_override("carver") == 15.1

    def test_override_persists_in_json(self, tmp_path):
        """Override data is written via StateStore."""
        set_drawdown_override("smart", 10.3)
        store_file = tmp_path / "state" / "pause" / "drawdown_overrides.json"
        raw = json.loads(store_file.read_text())
        assert raw["smart"]["acknowledged_drawdown"] == 10.3
        assert "time" in raw["smart"]
        assert raw["_schema_version"] == 1

    def test_short_name_resolution(self):
        """Override functions accept short portfolio names."""
        set_drawdown_override("SMT", 10.3)
        assert get_drawdown_override("smart") == 10.3
        assert should_override_halt("SMT", 12.0) is True
