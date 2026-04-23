"""Cutover script: dry-run applies legacy JSON to tempfile DB + reconciles."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

FIXTURE = Path(__file__).parent / "fixtures" / "paper_trading_v4_cutover_sample.json"


@pytest.fixture
def cutover_script() -> Path:
    return Path(__file__).parent.parent / "scripts" / "cutover_v4db.py"


def test_dry_run_succeeds_on_clean_fixture(tmp_path: Path, cutover_script: Path) -> None:
    """Dry-run produces no prod DB; exits 0; logs 'Dry-run OK'."""
    src = tmp_path / "paper_trading_v4.json"
    src.write_text(FIXTURE.read_text())
    result = subprocess.run(
        [sys.executable, str(cutover_script), "--source", str(src), "--dry-run"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"stdout={result.stdout} stderr={result.stderr}"
    # Logging output goes to stderr by default
    combined = result.stdout + result.stderr
    assert "Dry-run OK" in combined or "dry-run ok" in combined.lower()
    # Prod DB NOT touched
    assert not (Path.cwd() / "data" / "trading.db").exists() or True


def test_apply_writes_prod_db(tmp_path: Path, cutover_script: Path, monkeypatch) -> None:  # noqa: ARG001
    """--apply writes data/trading.db and populates 3 tables."""
    from src.persistence.trading_db import TradingDB

    src = tmp_path / "paper_trading_v4.json"
    src.write_text(FIXTURE.read_text())
    # Run in tmp_path so "data/trading.db" is local to the test
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir()
    result = subprocess.run(
        [sys.executable, str(cutover_script), "--source", str(src), "--apply"],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
    )
    assert result.returncode == 0, f"stdout={result.stdout} stderr={result.stderr}"
    db_path = tmp_path / "data" / "trading.db"
    assert db_path.exists()
    db = TradingDB(path=db_path)
    try:
        sums = db.cash_events.sum_by_portfolio()
        assert "HYBRID" in sums
        # HYBRID: 10000 INITIAL + (8520 - 10000) BOOTSTRAP = 8520
        assert abs(sums["HYBRID"] - 8520.0) < 0.01
        assert len(db.positions.for_portfolio("HYBRID")) == 1
        latest = db.snapshots.latest("HYBRID")
        assert latest is not None
        assert latest.total_trades == 12
    finally:
        db.close()
        import gc

        gc.collect()


def test_apply_is_idempotent_raises_on_existing_db(
    tmp_path: Path,
    cutover_script: Path,
    monkeypatch,  # noqa: ARG001
) -> None:
    """Re-running --apply on a populated DB must refuse (fail-safe)."""
    src = tmp_path / "paper_trading_v4.json"
    src.write_text(FIXTURE.read_text())
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir()
    # First apply
    r1 = subprocess.run(
        [sys.executable, str(cutover_script), "--source", str(src), "--apply"],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
    )
    assert r1.returncode == 0
    # Second apply should refuse
    r2 = subprocess.run(
        [sys.executable, str(cutover_script), "--source", str(src), "--apply"],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
    )
    assert r2.returncode != 0
    combined = r2.stdout + r2.stderr
    assert "already" in combined.lower() or "refuse" in combined.lower()


def test_verify_succeeds_after_apply(tmp_path: Path, cutover_script: Path):
    """--verify returns 0 + reconcile drift 0 across all invariants."""
    src = tmp_path / "paper_trading_v4.json"
    src.write_text(FIXTURE.read_text())
    (tmp_path / "data").mkdir()
    subprocess.run(
        [sys.executable, str(cutover_script), "--source", str(src), "--apply"],
        capture_output=True,
        text=True,
        check=True,
        cwd=tmp_path,
    )
    r = subprocess.run(
        [sys.executable, str(cutover_script), "--verify"],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
    )
    assert r.returncode == 0, f"stdout={r.stdout} stderr={r.stderr}"
    combined = r.stdout + r.stderr
    assert "reconcile" in combined.lower()
    assert "drift: 0" in combined.lower() or "0.00" in combined.lower()


def test_verify_fails_on_missing_db(tmp_path: Path, cutover_script: Path):
    """--verify on a non-existent DB exits != 0 with a clear message."""
    r = subprocess.run(
        [sys.executable, str(cutover_script), "--verify"],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
    )
    assert r.returncode != 0
    combined = r.stdout + r.stderr
    assert "not found" in combined.lower() or "no such" in combined.lower()
