"""Tests for ``append_ib_close_requests`` Yahoo→IB symbol normalization.

Background (incident 2026-04-29): the IB close queue accumulated duplicate
entries for the same underlying position because:

- ``exit_pipeline.exit_position`` queued the close in **Yahoo** format
  (e.g. ``"SPM.MI"``, ``"VAR.OL"``)
- the reconciler queued the orphan in **IB** format
  (e.g. ``"SPM"``, ``"VAR"``)

Both refer to the same IB contract but the dedup-by-symbol logic in
``_append`` treated them as distinct. Result: every cycle, the consumer
tried to ``flatten_position("SPM.MI")`` (fails — IB doesn't know that
suffix), retried, gave up; then ``flatten_position("SPM")`` succeeded.
Wasted retries plus noisy Telegram notifications.

This file pins the new contract: writes are normalised to IB-format at
the queue boundary so a single dedup key applies across both producers.
"""

from __future__ import annotations

import pytest


@pytest.fixture
def _isolated_queue(tmp_path, monkeypatch):
    """Point the StateStore at a temp directory so tests don't touch live state."""
    from src.persistence.store import StateStore
    from src.utils import close_queue as _cq

    fresh = StateStore(root=tmp_path)
    monkeypatch.setattr(_cq, "_STORE", fresh)
    # The legacy-file paths inside _migrate would otherwise look at the
    # production data/ folder. Point them at the temp dir too.
    monkeypatch.setattr(_cq, "_LEGACY_PAPER_FILE", tmp_path / "close_paper_legacy.json")
    monkeypatch.setattr(_cq, "_LEGACY_IB_FILE", tmp_path / "close_ib_legacy.json")
    yield


class TestQueueSymbolNormalization:
    def test_yahoo_symbol_normalised_to_ib(self, _isolated_queue):
        """``SPM.MI`` is a Yahoo ticker for the Italian stock SPM. The IB
        contract symbol is just ``SPM``. The queue must store the IB form."""
        from src.utils.close_queue import append_ib_close_requests, drain_ib_close_requests

        append_ib_close_requests(
            [{"symbol": "SPM.MI", "reason": "DEFERRED_EOD_CLOSE", "retry_count": 0}]
        )
        items = drain_ib_close_requests()
        assert len(items) == 1
        assert items[0]["symbol"] == "SPM", (
            f"Yahoo symbol should be normalised to IB symbol; got {items[0]['symbol']!r}"
        )
        # Original Yahoo symbol preserved for the consumer's market-hours check.
        assert items[0].get("yahoo_symbol") == "SPM.MI"

    def test_dedup_works_across_yahoo_and_ib_formats(self, _isolated_queue):
        """The exit_pipeline (Yahoo) and reconciler (IB) cannot produce
        duplicate queue entries for the same underlying contract."""
        from src.utils.close_queue import append_ib_close_requests, drain_ib_close_requests

        # First write from exit_pipeline path (Yahoo)
        append_ib_close_requests(
            [{"symbol": "VAR.OL", "reason": "DEFERRED_TRAILING_STOP", "retry_count": 0}]
        )
        # Second write from reconciler path (IB)
        append_ib_close_requests(
            [{"symbol": "VAR", "reason": "DEFERRED_ORPHAN", "retry_count": 0, "shares": 36}]
        )
        items = drain_ib_close_requests()
        assert len(items) == 1, (
            f"Expected dedup across Yahoo/IB formats; got {len(items)} items: {items}"
        )
        assert items[0]["symbol"] == "VAR"

    def test_us_stock_unchanged(self, _isolated_queue):
        """US stocks have IB symbol == Yahoo symbol — no normalisation should
        occur and no ``yahoo_symbol`` field should be stamped."""
        from src.utils.close_queue import append_ib_close_requests, drain_ib_close_requests

        append_ib_close_requests([{"symbol": "AAPL", "reason": "DEFERRED_STOP_LOSS"}])
        items = drain_ib_close_requests()
        assert items[0]["symbol"] == "AAPL"
        assert "yahoo_symbol" not in items[0]

    def test_already_ib_format_passes_through(self, _isolated_queue):
        """Bare IB symbols (e.g. ``SPM`` from the reconciler) are kept as-is."""
        from src.utils.close_queue import append_ib_close_requests, drain_ib_close_requests

        append_ib_close_requests([{"symbol": "SPM", "reason": "DEFERRED_ORPHAN", "shares": 130}])
        items = drain_ib_close_requests()
        assert items[0]["symbol"] == "SPM"
        # No yahoo_symbol stamped because no conversion happened.
        assert "yahoo_symbol" not in items[0]

    @pytest.mark.parametrize(
        "yahoo,ib",
        [
            ("SPM.MI", "SPM"),
            ("VAR.OL", "VAR"),
            ("NESTE.HE", "NESTE"),
            ("RWE.DE", "RWE"),
            ("EDP.LS", "EDP"),
            ("TTE.PA", "TTE"),
            ("EQQQ.L", "EQQQ"),
        ],
    )
    def test_european_suffixes_normalised(self, _isolated_queue, yahoo: str, ib: str) -> None:
        """Every European suffix observed in CARVER history must normalise."""
        from src.utils.close_queue import append_ib_close_requests, drain_ib_close_requests

        append_ib_close_requests([{"symbol": yahoo, "reason": "DEFERRED_TRAILING_STOP"}])
        items = drain_ib_close_requests()
        assert items[0]["symbol"] == ib
        assert items[0].get("yahoo_symbol") == yahoo
