"""Unit tests for ``src.utils.tws_log_reader``.

The reader must be robust to missing files, encoding errors, and
giant logs — none of those edge cases can be allowed to propagate
into the disconnect path of ``paper_trader_v4``. These tests
exercise each branch with a temporary filesystem so no real TWS
install is required.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.utils import tws_log_reader as tlr

# ---------------------------------------------------------------------------
# _read_tail_lines
# ---------------------------------------------------------------------------


def test_read_tail_returns_empty_on_missing_file(tmp_path: Path):
    assert tlr._read_tail_lines(tmp_path / "does_not_exist.log") == []


def test_read_tail_returns_last_n_lines(tmp_path: Path):
    log = tmp_path / "x.log"
    log.write_text("\n".join(f"line {i}" for i in range(50)) + "\n", encoding="utf-8")
    tail = tlr._read_tail_lines(log, max_lines=5)
    assert tail == ["line 45", "line 46", "line 47", "line 48", "line 49"]


def test_read_tail_handles_smaller_file_than_max(tmp_path: Path):
    log = tmp_path / "small.log"
    log.write_text("only one\n", encoding="utf-8")
    assert tlr._read_tail_lines(log, max_lines=10) == ["only one"]


def test_read_tail_handles_encoding_errors(tmp_path: Path):
    log = tmp_path / "binary.log"
    # Inject an invalid UTF-8 byte sequence amid valid ASCII.
    log.write_bytes(b"good line 1\n\xff\xfe broken\nlast good\n")
    tail = tlr._read_tail_lines(log, max_lines=3)
    # All lines come back; the broken byte gets replaced by U+FFFD.
    assert len(tail) == 3
    assert tail[-1] == "last good"


def test_read_tail_caps_at_max_read_bytes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(tlr, "_MAX_READ_BYTES", 100)
    log = tmp_path / "huge.log"
    # 1000 lines, each ~10 bytes → 10 KB. Cap is 100 B so we read ~10 lines.
    log.write_text("\n".join(f"L{i:04d}" for i in range(1000)) + "\n", encoding="utf-8")
    tail = tlr._read_tail_lines(log, max_lines=20)
    # Capped read may include a partial first line that gets dropped.
    assert len(tail) <= 20
    # The very last line must be present (we always read up to EOF).
    assert tail[-1] == "L0999"


# ---------------------------------------------------------------------------
# find_latest_launcher_log / find_latest_ibc_log
# ---------------------------------------------------------------------------


def test_find_launcher_returns_none_when_dir_missing(tmp_path: Path):
    assert tlr.find_latest_launcher_log(tmp_path / "no_such_dir") is None


def test_find_launcher_returns_none_when_no_log_files(tmp_path: Path):
    (tmp_path / "tws.xml").write_text("not a log")
    assert tlr.find_latest_launcher_log(tmp_path) is None


def test_find_launcher_picks_most_recent_by_mtime(tmp_path: Path):
    old = tmp_path / "launcher.20260101.log"
    new = tmp_path / "launcher.log"
    old.write_text("old")
    new.write_text("new")
    # Force a clear mtime difference so the test is deterministic.
    import os
    import time

    os.utime(old, (time.time() - 3600, time.time() - 3600))
    os.utime(new, (time.time(), time.time()))
    latest = tlr.find_latest_launcher_log(tmp_path)
    assert latest == new


def test_find_ibc_picks_most_recent_by_mtime(tmp_path: Path):
    older = tmp_path / "IBC-3.23.0_TWS-1044_.txt"
    newer = tmp_path / "IBC-3.23.0_TWS-1037_.txt"
    older.write_text("old IBC log")
    newer.write_text("new IBC log")
    import os
    import time

    os.utime(older, (time.time() - 7200, time.time() - 7200))
    os.utime(newer, (time.time(), time.time()))
    latest = tlr.find_latest_ibc_log(tmp_path)
    assert latest == newer


def test_find_ibc_skips_unrelated_files(tmp_path: Path):
    (tmp_path / "README.txt").write_text("not an IBC log")
    (tmp_path / "IBC-3.23.0_TWS-1037_.txt").write_text("real")
    latest = tlr.find_latest_ibc_log(tmp_path)
    assert latest is not None and latest.name.startswith("IBC-")


# ---------------------------------------------------------------------------
# tail_disconnect_context / format_disconnect_context
# ---------------------------------------------------------------------------


def test_tail_returns_empty_lists_when_dirs_missing(tmp_path: Path):
    ctx = tlr.tail_disconnect_context(
        tws_dir=tmp_path / "no_tws",
        ibc_dir=tmp_path / "no_ibc",
    )
    assert ctx == {"launcher": [], "ibc": []}


def test_tail_combines_both_sources(tmp_path: Path):
    tws_dir = tmp_path / "tws"
    ibc_dir = tmp_path / "ibc"
    tws_dir.mkdir()
    ibc_dir.mkdir()
    (tws_dir / "launcher.log").write_text("launcher line 1\nlauncher line 2\n")
    (ibc_dir / "IBC-3.23.0_TWS-1037_Mon.txt").write_text("ibc line 1\nibc line 2\n")
    ctx = tlr.tail_disconnect_context(tws_dir=tws_dir, ibc_dir=ibc_dir, max_lines=5)
    assert ctx["launcher"] == ["launcher line 1", "launcher line 2"]
    assert ctx["ibc"] == ["ibc line 1", "ibc line 2"]


def test_format_renders_headers_and_lines(tmp_path: Path):
    tws_dir = tmp_path / "tws"
    ibc_dir = tmp_path / "ibc"
    tws_dir.mkdir()
    ibc_dir.mkdir()
    (tws_dir / "launcher.log").write_text("startup OK\nIBC connected\n")
    # No IBC log on purpose → branch that prints "(no recent log lines available)"
    output = tlr.format_disconnect_context(
        tlr.tail_disconnect_context(tws_dir=tws_dir, ibc_dir=ibc_dir, max_lines=5)
    )
    assert "[LAUNCHER] last 2 lines:" in output
    assert "  startup OK" in output
    assert "[IBC] (no recent log lines available)" in output


def test_format_works_without_precomputed_context(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # Force the function to read defaults pointed at empty temp dirs so
    # we exercise the "context is None" path without touching real
    # C:\Jts / C:\IBC.
    monkeypatch.setattr(tlr, "_DEFAULT_TWS_LOG_DIR", tmp_path / "tws_empty")
    monkeypatch.setattr(tlr, "_DEFAULT_IBC_LOG_DIR", tmp_path / "ibc_empty")
    output = tlr.format_disconnect_context()
    assert "[LAUNCHER]" in output
    assert "[IBC]" in output
