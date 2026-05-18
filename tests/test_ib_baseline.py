"""Unit tests for ``src.utils.ib_baseline``.

Auto-capture must be idempotent (subsequent reads return the first
value, never overwrite) and must reject degenerate NLV readings (zero
or negative — the IB API briefly reports 0 during reconnect).
"""

from __future__ import annotations

from pathlib import Path
from types import ModuleType

import pytest

from src.persistence.store import StateStore
from src.utils import ib_baseline


@pytest.fixture
def isolated_store(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> ModuleType:
    """Point StateStore at tmp_path so the test never touches real state.

    Rewires the module-level ``_STORE`` instance so all functions in
    ``ib_baseline`` route their reads/writes into the per-test temp dir.
    """
    test_store = StateStore(root=tmp_path)
    monkeypatch.setattr(ib_baseline, "_STORE", test_store)
    return ib_baseline


def test_get_baseline_returns_none_when_unset(isolated_store: ModuleType) -> None:
    assert isolated_store.get_baseline_nlv() is None


def test_ensure_captures_first_positive_nlv(isolated_store: ModuleType) -> None:
    assert isolated_store.ensure_baseline_captured(12500.0) == 12500.0
    assert isolated_store.get_baseline_nlv() == 12500.0


def test_ensure_is_idempotent_on_subsequent_calls(isolated_store: ModuleType) -> None:
    isolated_store.ensure_baseline_captured(10000.0)
    # Second call must NOT overwrite even with a different value.
    assert isolated_store.ensure_baseline_captured(99999.0) == 10000.0
    assert isolated_store.get_baseline_nlv() == 10000.0


def test_ensure_rejects_zero_nlv(isolated_store: ModuleType) -> None:
    # IB API returns 0 briefly during reconnect — must not be persisted.
    assert isolated_store.ensure_baseline_captured(0.0) is None
    assert isolated_store.get_baseline_nlv() is None


def test_ensure_rejects_negative_nlv(isolated_store: ModuleType) -> None:
    assert isolated_store.ensure_baseline_captured(-500.0) is None
    assert isolated_store.get_baseline_nlv() is None


def test_set_baseline_overwrites_existing(isolated_store: ModuleType) -> None:
    isolated_store.ensure_baseline_captured(10000.0)
    isolated_store.set_baseline_nlv(15000.0)
    # Manual `set_baseline_nlv` is the operator escape hatch — it DOES
    # overwrite, unlike ``ensure_baseline_captured`` which is idempotent.
    assert isolated_store.get_baseline_nlv() == 15000.0


def test_get_baseline_coerces_int_to_float(isolated_store: ModuleType) -> None:
    isolated_store.set_baseline_nlv(12345)  # type: ignore[arg-type]
    val = isolated_store.get_baseline_nlv()
    assert isinstance(val, float)
    assert val == 12345.0
