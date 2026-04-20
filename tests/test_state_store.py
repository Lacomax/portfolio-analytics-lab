"""
Tests for src/persistence/store.py (StateStore MVP).

Task #6 foundation. Covers the API contract:
- read / write round-trip
- atomic write (tmp + os.replace)
- schema-version enforcement (mismatch → None, with log)
- transact() RMW under single lock
- list_keys / delete
- rejection of malformed namespace/key
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from src.persistence.store import StateStore


@pytest.fixture
def store(tmp_path: Path) -> StateStore:
    """Fresh StateStore rooted at a tmp directory per test."""
    return StateStore(root=tmp_path)


class TestWriteRead:
    """Basic round-trip: write then read returns what was written."""

    def test_dict_round_trip(self, store: StateStore) -> None:
        store.write(
            "heartbeat",
            "paper_v4",
            {"ts": "2026-04-20T10:00:00", "status": "ok"},
            schema_version=1,
        )
        got = store.read("heartbeat", "paper_v4", schema_version=1)
        assert got == {"ts": "2026-04-20T10:00:00", "status": "ok"}

    def test_dataclass_round_trip(self, store: StateStore) -> None:
        @dataclass
        class HB:
            ts: str
            status: str

        store.write("heartbeat", "paper_v4", HB(ts="t", status="ok"), schema_version=1)
        got = store.read("heartbeat", "paper_v4", schema_version=1)
        assert got == {"ts": "t", "status": "ok"}

    def test_read_missing_returns_none(self, store: StateStore) -> None:
        assert store.read("heartbeat", "missing", schema_version=1) is None

    def test_schema_version_mismatch_returns_none(self, store: StateStore) -> None:
        store.write("heartbeat", "x", {"a": 1}, schema_version=1)
        assert store.read("heartbeat", "x", schema_version=2) is None

    def test_write_creates_namespace_dir(self, tmp_path: Path, store: StateStore) -> None:
        assert not (tmp_path / "heartbeat").exists()
        store.write("heartbeat", "x", {"a": 1}, schema_version=1)
        assert (tmp_path / "heartbeat").is_dir()
        assert (tmp_path / "heartbeat" / "x.json").is_file()


class TestWriteAtomicity:
    """Writes are atomic: no partial content on the target file."""

    def test_write_leaves_no_tmp_files(self, tmp_path: Path, store: StateStore) -> None:
        store.write("ns", "k", {"a": 1}, schema_version=1)
        files = list((tmp_path / "ns").iterdir())
        assert any(f.name == "k.json" for f in files)
        assert not any(f.name.startswith(".k.") and ".tmp" in f.name for f in files)

    def test_write_rejects_non_dict_non_dataclass(self, store: StateStore) -> None:
        with pytest.raises(TypeError):
            store.write("ns", "k", ["not a dict"], schema_version=1)  # type: ignore[arg-type]


class TestTransact:
    """transact() is a read-then-write-under-single-lock context manager."""

    def test_transact_modifies_existing_value(self, store: StateStore) -> None:
        store.write("portfolio", "smart", {"num_positions": 3}, schema_version=1)
        with store.transact("portfolio", "smart", schema_version=1) as pf:
            pf["num_positions"] += 1
        after = store.read("portfolio", "smart", schema_version=1)
        assert after == {"num_positions": 4}

    def test_transact_on_missing_yields_empty_dict(self, store: StateStore) -> None:
        """Missing key yields a fresh mutable dict; no-mutation => no write."""
        with store.transact("portfolio", "missing", schema_version=1) as pf:
            assert pf == {}
        # Untouched: file should still not exist.
        assert store.read("portfolio", "missing", schema_version=1) is None

    def test_transact_populates_missing_key(self, store: StateStore) -> None:
        """Mutating the yielded empty dict for a missing key creates the file."""
        with store.transact("portfolio", "new", schema_version=1) as pf:
            pf["num_positions"] = 7
        assert store.read("portfolio", "new", schema_version=1) == {"num_positions": 7}


class TestListAndDelete:
    def test_list_keys_empty(self, store: StateStore) -> None:
        assert store.list_keys("heartbeat") == []

    def test_list_keys_sorted(self, store: StateStore) -> None:
        store.write("hb", "b", {}, schema_version=1)
        store.write("hb", "a", {}, schema_version=1)
        store.write("hb", "c", {}, schema_version=1)
        assert store.list_keys("hb") == ["a", "b", "c"]

    def test_delete_returns_true_when_removed(self, store: StateStore) -> None:
        store.write("ns", "k", {}, schema_version=1)
        assert store.delete("ns", "k") is True
        assert store.read("ns", "k", schema_version=1) is None

    def test_delete_returns_false_when_missing(self, store: StateStore) -> None:
        assert store.delete("ns", "missing") is False


class TestInputValidation:
    @pytest.mark.parametrize("bad_ns", ["", "../evil", "ns/with/slash"])
    def test_rejects_bad_namespace(self, store: StateStore, bad_ns: str) -> None:
        with pytest.raises(ValueError):
            store.write(bad_ns, "k", {}, schema_version=1)

    @pytest.mark.parametrize("bad_key", ["", "../evil", "key/with/slash"])
    def test_rejects_bad_key(self, store: StateStore, bad_key: str) -> None:
        with pytest.raises(ValueError):
            store.write("ns", bad_key, {}, schema_version=1)


class TestSchemaVersioning:
    """Schema version is stored alongside the payload and enforced on read."""

    def test_version_key_stripped_on_read(self, store: StateStore) -> None:
        store.write("ns", "k", {"field": "value"}, schema_version=1)
        got = store.read("ns", "k", schema_version=1)
        assert got == {"field": "value"}
        assert "_schema_version" not in (got or {})

    def test_version_key_persisted_in_file(self, tmp_path: Path, store: StateStore) -> None:
        import json

        store.write("ns", "k", {"field": "value"}, schema_version=3)
        with (tmp_path / "ns" / "k.json").open() as f:
            raw = json.load(f)
        assert raw["_schema_version"] == 3
        assert raw["field"] == "value"


class TestAtomicWriteRetry:
    """`_atomic_write` retries transient OSError (Windows cloud-sync /
    antivirus interference on `os.replace`). 3 retries, exponential backoff."""

    def test_write_retries_on_transient_oserror(self, store: StateStore, monkeypatch) -> None:
        """First two os.replace calls raise OSError; third succeeds."""
        calls = {"n": 0}
        original = Path.replace

        def flaky_replace(self_path: Path, target: Path) -> Path:
            calls["n"] += 1
            if calls["n"] <= 2:
                raise OSError(5, "Access is denied (simulated)")
            return original(self_path, target)

        monkeypatch.setattr(Path, "replace", flaky_replace)
        store.write("ns", "k", {"v": 1}, schema_version=1)
        assert calls["n"] == 3
        assert store.read("ns", "k", schema_version=1) == {"v": 1}

    def test_write_raises_after_exhausting_retries(self, store: StateStore, monkeypatch) -> None:
        """All 3 attempts fail → the last OSError propagates."""

        def always_fails(self_path: Path, target: Path) -> Path:
            raise OSError(5, "Permanent access denial")

        monkeypatch.setattr(Path, "replace", always_fails)
        with pytest.raises(OSError, match="Permanent access denial"):
            store.write("ns", "k", {"v": 1}, schema_version=1)

    def test_write_does_not_retry_non_oserror(self, store: StateStore, monkeypatch) -> None:
        """TypeError (bug, not transient) raises immediately, no retry."""
        calls = {"n": 0}
        real_dump = __import__("json").dump

        def counting_dump(obj, fp, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise TypeError("not a transient error")
            return real_dump(obj, fp, **kwargs)

        monkeypatch.setattr("src.persistence.store.json.dump", counting_dump)
        with pytest.raises(TypeError, match="not a transient"):
            store.write("ns", "k", {"v": 1}, schema_version=1)
        assert calls["n"] == 1  # No retry on non-OSError
