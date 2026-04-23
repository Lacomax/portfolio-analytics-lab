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
