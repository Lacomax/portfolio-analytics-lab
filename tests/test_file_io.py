"""
Tests for src.utils.file_io - Safe JSON read/write with file locking.

Covers:
  - safe_read_json: existing file, missing file, corrupt JSON, default values
  - safe_write_json: new file, overwrite, parent dir creation, atomic rename,
    PermissionError retry, fallback direct write
  - atomic_write_json: same as safe_write without lock
  - safe_file_lock: lock acquisition, no-filelock fallback
  - append_jsonl / read_jsonl: append to existing, create new, corrupt lines
"""

import json
import threading
from pathlib import Path
from unittest.mock import patch

import pytest

from src.utils.file_io import (
    append_jsonl,
    atomic_write_json,
    read_jsonl,
    safe_file_lock,
    safe_read_json,
    safe_write_json,
)

# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def json_file(tmp_path: Path) -> Path:
    """Create a temporary JSON file with sample data."""
    f = tmp_path / "test.json"
    f.write_text(json.dumps({"key": "value", "count": 42}), encoding="utf-8")
    return f


@pytest.fixture
def jsonl_file(tmp_path: Path) -> Path:
    """Create a temporary JSONL file with sample records."""
    f = tmp_path / "test.jsonl"
    lines = [
        json.dumps({"type": "ENTER", "symbol": "AAPL"}),
        json.dumps({"type": "EXIT", "symbol": "MSFT"}),
    ]
    f.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return f


# =============================================================================
# safe_read_json
# =============================================================================


class TestSafeReadJson:
    def test_read_existing_file(self, json_file: Path):
        """Read a valid JSON file and get its contents."""
        result = safe_read_json(json_file)
        assert result == {"key": "value", "count": 42}

    def test_read_missing_file_returns_default_none(self, tmp_path: Path):
        """Missing file returns None by default."""
        result = safe_read_json(tmp_path / "nonexistent.json")
        assert result is None

    def test_read_missing_file_returns_custom_default(self, tmp_path: Path):
        """Missing file returns the provided default value."""
        result = safe_read_json(tmp_path / "nonexistent.json", default={"empty": True})
        assert result == {"empty": True}

    def test_read_corrupt_json_returns_default(self, tmp_path: Path):
        """Corrupt JSON content returns default instead of raising."""
        f = tmp_path / "corrupt.json"
        f.write_text("{bad json content", encoding="utf-8")
        result = safe_read_json(f, default={"fallback": True})
        assert result == {"fallback": True}

    def test_read_empty_file_returns_default(self, tmp_path: Path):
        """Empty file fails JSON parse and returns default."""
        f = tmp_path / "empty.json"
        f.write_text("", encoding="utf-8")
        result = safe_read_json(f, default=[])
        assert result == []

    def test_read_string_path(self, json_file: Path):
        """Accepts string path in addition to Path object."""
        result = safe_read_json(str(json_file))
        assert result == {"key": "value", "count": 42}

    def test_read_list_json(self, tmp_path: Path):
        """Reads JSON arrays correctly."""
        f = tmp_path / "list.json"
        f.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
        result = safe_read_json(f)
        assert result == [1, 2, 3]

    def test_read_nested_json(self, tmp_path: Path):
        """Reads nested JSON objects correctly."""
        data = {"portfolios": {"con": {"equity": 10000}}, "version": "v4"}
        f = tmp_path / "nested.json"
        f.write_text(json.dumps(data), encoding="utf-8")
        result = safe_read_json(f)
        assert result == data


# =============================================================================
# safe_write_json
# =============================================================================


class TestSafeWriteJson:
    def test_write_new_file(self, tmp_path: Path):
        """Write JSON to a new file."""
        f = tmp_path / "new.json"
        data = {"hello": "world"}
        result = safe_write_json(f, data)
        assert result is True
        assert f.exists()
        assert json.loads(f.read_text(encoding="utf-8")) == data

    def test_write_overwrite_existing(self, json_file: Path):
        """Overwrite an existing JSON file."""
        new_data = {"updated": True}
        result = safe_write_json(json_file, new_data)
        assert result is True
        assert json.loads(json_file.read_text(encoding="utf-8")) == new_data

    def test_write_creates_parent_dirs(self, tmp_path: Path):
        """Creates parent directories if they don't exist."""
        f = tmp_path / "subdir" / "deep" / "file.json"
        result = safe_write_json(f, {"nested": True})
        assert result is True
        assert f.exists()
        assert json.loads(f.read_text(encoding="utf-8")) == {"nested": True}

    def test_write_roundtrip(self, tmp_path: Path):
        """Write then read gives back same data."""
        f = tmp_path / "roundtrip.json"
        original = {
            "portfolios": {"con": {"equity": 9876.54}},
            "metadata": {"scan_count": 100},
        }
        safe_write_json(f, original)
        loaded = safe_read_json(f)
        assert loaded == original

    def test_write_with_custom_indent(self, tmp_path: Path):
        """Custom indent is applied to output."""
        f = tmp_path / "indented.json"
        safe_write_json(f, {"a": 1}, indent=4)
        content = f.read_text(encoding="utf-8")
        assert "    " in content  # 4-space indent

    def test_write_removes_temp_file_on_success(self, tmp_path: Path):
        """Temp file is cleaned up after successful write."""
        f = tmp_path / "clean.json"
        safe_write_json(f, {"clean": True})
        temp = f.with_suffix(".json.tmp")
        assert not temp.exists()

    def test_write_retry_on_permission_error(self, tmp_path: Path):
        """Retries on PermissionError (simulating OneDrive sync lock)."""
        f = tmp_path / "locked.json"

        call_count = 0
        original_replace = Path.replace

        def mock_replace(self_path, target):
            nonlocal call_count
            call_count += 1
            if call_count <= 2:
                raise PermissionError("File locked by OneDrive")
            return original_replace(self_path, target)

        with patch.object(Path, "replace", mock_replace):
            result = safe_write_json(f, {"retried": True}, max_retries=3)

        assert result is True
        assert call_count == 3  # Two failures + one success

    def test_write_fallback_on_all_retries_failed(self, tmp_path: Path):
        """Falls back to direct write when all atomic renames fail."""
        f = tmp_path / "fallback.json"

        def mock_replace(self_path, target):
            raise PermissionError("Always locked")

        with patch.object(Path, "replace", mock_replace):
            result = safe_write_json(f, {"fallback": True}, max_retries=2)

        assert result is True
        assert json.loads(f.read_text(encoding="utf-8")) == {"fallback": True}

    def test_write_returns_false_on_total_failure(self, tmp_path: Path):
        """Returns False when both atomic rename and fallback fail."""
        f = tmp_path / "total_fail.json"

        def mock_replace(self_path, target):
            raise PermissionError("Always locked")

        def mock_write_text(self_path, content, encoding=None):
            raise PermissionError("Also locked")

        with (
            patch.object(Path, "replace", mock_replace),
            patch.object(Path, "write_text", mock_write_text),
        ):
            result = safe_write_json(f, {"fail": True}, max_retries=1)

        assert result is False

    def test_write_with_default_serializer(self, tmp_path: Path):
        """Default serializer (str) handles non-serializable types."""
        from datetime import datetime

        f = tmp_path / "datetime.json"
        data = {"timestamp": datetime(2026, 1, 15, 10, 30)}
        result = safe_write_json(f, data)
        assert result is True
        loaded = json.loads(f.read_text(encoding="utf-8"))
        # datetime gets converted to str by default serializer
        assert "2026-01-15" in loaded["timestamp"]


# =============================================================================
# atomic_write_json
# =============================================================================


class TestAtomicWriteJson:
    def test_write_new_file(self, tmp_path: Path):
        """Write JSON to a new file without locking."""
        f = tmp_path / "atomic.json"
        result = atomic_write_json(f, {"atomic": True})
        assert result is True
        assert json.loads(f.read_text(encoding="utf-8")) == {"atomic": True}

    def test_write_creates_parent_dirs(self, tmp_path: Path):
        """Creates parent directories."""
        f = tmp_path / "sub" / "atomic.json"
        result = atomic_write_json(f, [1, 2, 3])
        assert result is True
        assert json.loads(f.read_text(encoding="utf-8")) == [1, 2, 3]

    def test_write_overwrite(self, json_file: Path):
        """Overwrites existing file."""
        result = atomic_write_json(json_file, {"replaced": True})
        assert result is True
        assert json.loads(json_file.read_text(encoding="utf-8")) == {"replaced": True}

    def test_write_roundtrip_with_safe_read(self, tmp_path: Path):
        """atomic_write_json + safe_read_json roundtrip."""
        f = tmp_path / "roundtrip.json"
        data = {"positions": [{"symbol": "AAPL", "shares": 10}]}
        atomic_write_json(f, data)
        assert safe_read_json(f) == data

    def test_write_retry_on_permission_error(self, tmp_path: Path):
        """Retries on PermissionError then falls back to direct write."""
        f = tmp_path / "retry_atomic.json"

        def mock_replace(self_path, target):
            raise PermissionError("Locked")

        with patch.object(Path, "replace", mock_replace):
            result = atomic_write_json(f, {"fallback": True}, max_retries=2)

        assert result is True
        assert json.loads(f.read_text(encoding="utf-8")) == {"fallback": True}

    def test_write_returns_false_on_total_failure(self, tmp_path: Path):
        """Returns False when everything fails."""
        f = tmp_path / "fail_atomic.json"

        with patch.object(Path, "write_text", side_effect=OSError("Disk full")):
            result = atomic_write_json(f, {"fail": True})

        assert result is False


# =============================================================================
# safe_file_lock
# =============================================================================


class TestSafeFileLock:
    def test_lock_creates_lock_file(self, tmp_path: Path):
        """Lock file is created during lock acquisition."""
        f = tmp_path / "lockable.json"
        f.write_text("{}", encoding="utf-8")

        with safe_file_lock(f) as lock:
            lock_file = Path(str(f) + ".lock")
            # Lock object should not be None when filelock is available
            if lock is not None:
                assert lock_file.exists()

    def test_lock_context_manager_yields(self, tmp_path: Path):
        """Lock can be used as a context manager and yields."""
        f = tmp_path / "ctx.json"
        f.write_text("{}", encoding="utf-8")

        with safe_file_lock(f):
            # Should not raise, lock or None
            pass

    def test_lock_with_no_filelock_module(self, tmp_path: Path):
        """When filelock is not available, yields None without error."""
        f = tmp_path / "nolock.json"

        with patch("src.utils.file_io.FILE_LOCK_AVAILABLE", False):
            with safe_file_lock(f) as lock:
                assert lock is None

    def test_lock_timeout_raises(self, tmp_path: Path):
        """Timeout raises filelock.Timeout if filelock is available."""
        try:
            import filelock as fl
        except ImportError:
            pytest.skip("filelock not installed")

        f = tmp_path / "timeout.json"
        f.write_text("{}", encoding="utf-8")
        lock_path = str(f) + ".lock"

        # Acquire external lock to block the inner one
        outer_lock = fl.FileLock(lock_path, timeout=0)
        outer_lock.acquire()
        try:
            with pytest.raises(fl.Timeout):
                with safe_file_lock(f, timeout=0.1):
                    pass  # Should not reach here
        finally:
            outer_lock.release()


# =============================================================================
# append_jsonl / read_jsonl
# =============================================================================


class TestAppendJsonl:
    def test_append_to_existing(self, jsonl_file: Path):
        """Append a record to an existing JSONL file."""
        record = {"type": "SKIP", "symbol": "TSLA"}
        result = append_jsonl(jsonl_file, record)
        assert result is True

        lines = jsonl_file.read_text(encoding="utf-8").strip().split("\n")
        assert len(lines) == 3
        assert json.loads(lines[-1]) == record

    def test_append_creates_new_file(self, tmp_path: Path):
        """Append creates file if it doesn't exist."""
        f = tmp_path / "new.jsonl"
        record = {"type": "ENTER", "symbol": "BTC-USD"}
        result = append_jsonl(f, record)
        assert result is True
        assert f.exists()

        lines = f.read_text(encoding="utf-8").strip().split("\n")
        assert len(lines) == 1
        assert json.loads(lines[0]) == record

    def test_append_multiple_records(self, tmp_path: Path):
        """Multiple appends produce multiple lines."""
        f = tmp_path / "multi.jsonl"
        for i in range(5):
            append_jsonl(f, {"index": i})

        lines = f.read_text(encoding="utf-8").strip().split("\n")
        assert len(lines) == 5
        for i, line in enumerate(lines):
            assert json.loads(line)["index"] == i

    def test_append_with_datetime_default(self, tmp_path: Path):
        """Default serializer handles non-serializable types."""
        from datetime import datetime

        f = tmp_path / "dt.jsonl"
        record = {"time": datetime(2026, 1, 15)}
        result = append_jsonl(f, record)
        assert result is True


class TestReadJsonl:
    def test_read_existing(self, jsonl_file: Path):
        """Read all records from a JSONL file."""
        records = read_jsonl(jsonl_file)
        assert len(records) == 2
        assert records[0]["type"] == "ENTER"
        assert records[1]["type"] == "EXIT"

    def test_read_missing_file(self, tmp_path: Path):
        """Missing file returns empty list."""
        records = read_jsonl(tmp_path / "nonexistent.jsonl")
        assert records == []

    def test_read_with_corrupt_lines(self, tmp_path: Path):
        """Corrupt lines are skipped, valid lines are returned."""
        f = tmp_path / "mixed.jsonl"
        lines = [
            json.dumps({"valid": 1}),
            "this is not json",
            json.dumps({"valid": 2}),
        ]
        f.write_text("\n".join(lines) + "\n", encoding="utf-8")

        records = read_jsonl(f)
        assert len(records) == 2
        assert records[0]["valid"] == 1
        assert records[1]["valid"] == 2

    def test_read_empty_file(self, tmp_path: Path):
        """Empty file returns empty list."""
        f = tmp_path / "empty.jsonl"
        f.write_text("", encoding="utf-8")
        records = read_jsonl(f)
        assert records == []

    def test_read_blank_lines_skipped(self, tmp_path: Path):
        """Blank lines in JSONL are skipped."""
        f = tmp_path / "blanks.jsonl"
        content = json.dumps({"a": 1}) + "\n\n\n" + json.dumps({"b": 2}) + "\n"
        f.write_text(content, encoding="utf-8")
        records = read_jsonl(f)
        assert len(records) == 2

    def test_roundtrip_append_then_read(self, tmp_path: Path):
        """Append records then read them back."""
        f = tmp_path / "roundtrip.jsonl"
        for i in range(3):
            append_jsonl(f, {"id": i, "symbol": f"SYM{i}"})

        records = read_jsonl(f)
        assert len(records) == 3
        assert [r["id"] for r in records] == [0, 1, 2]


# =============================================================================
# Thread safety smoke test
# =============================================================================


class TestThreadSafety:
    def test_concurrent_writes_do_not_corrupt(self, tmp_path: Path):
        """Multiple threads writing should not corrupt the file."""
        f = tmp_path / "concurrent.json"
        errors = []

        def writer(thread_id):
            try:
                for i in range(10):
                    safe_write_json(f, {"thread": thread_id, "iter": i})
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=writer, args=(t,)) for t in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)

        assert len(errors) == 0
        # File should be valid JSON after all threads finish
        result = safe_read_json(f)
        assert result is not None
        assert "thread" in result

    def test_concurrent_appends_to_jsonl(self, tmp_path: Path):
        """Multiple threads appending to JSONL should not lose records."""
        f = tmp_path / "concurrent.jsonl"
        n_threads = 4
        n_records = 20
        errors = []

        def appender(thread_id):
            try:
                for i in range(n_records):
                    append_jsonl(f, {"thread": thread_id, "index": i})
            except Exception as e:
                errors.append(e)

        threads = [
            threading.Thread(target=appender, args=(t,)) for t in range(n_threads)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)

        assert len(errors) == 0
        records = read_jsonl(f)
        # All records should be present (allowing for possible line interleaving)
        assert len(records) == n_threads * n_records
