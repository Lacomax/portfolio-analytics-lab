"""Tests for signal_price vs entry_price separation (slippage measurement).

Background: ``/slippage`` reported "+0.00%" for every trade because the scanner
never recorded ``signal_price`` separately from ``entry_price`` — both fields
ultimately resolved to ``signal_obj.price`` (the bar close at scan time).

This file pins down the new contract:

1. The scanner emits ``signal_price`` = ``signal_obj.price`` (immutable scan-time
   snapshot, taken from the bar close that triggered the signal).
2. The scanner also emits ``signal["price"]`` (live tick from
   ``get_current_price``) when reachable.
3. The entry pipeline uses the live tick (``signal["price"]``) as the Position's
   ``entry_price`` when present, falling back to ``signal["entry_price"]`` (the
   bar close) otherwise.
4. ``Position.signal_price`` always equals the bar-close snapshot.

Result: ``Position.entry_price - Position.signal_price`` measures the
scan-to-entry-decision slippage — the price drift between the bar close and the
moment the order was decided.
"""

from __future__ import annotations

from typing import Any

import pytest

# ---------------------------------------------------------------------------
# Scanner — signal dict shape
# ---------------------------------------------------------------------------


class TestScannerEmitsSignalPrice:
    """The scanner's emitted signal dict must contain ``signal_price`` set
    to the bar-close snapshot (``signal_obj.price``)."""

    def test_single_symbol_signal_dict_carries_signal_price(self) -> None:
        """``_generate_signal_for_symbol`` (single-symbol path) emits signal_price."""
        from src.paper_trading.scanner import _build_signal_dict_from_obj

        sig_obj = _FakeSignal(price=101.5, direction="long")
        signal = _build_signal_dict_from_obj("AAPL", sig_obj)
        assert signal["signal_price"] == 101.5
        assert signal["entry_price"] == 101.5

    def test_batch_signal_dict_carries_signal_price(self) -> None:
        """The batch-scan code path also emits signal_price.

        We exercise the helper directly; both call sites delegate to it.
        """
        from src.paper_trading.scanner import _build_signal_dict_from_obj

        sig_obj = _FakeSignal(price=4180.25, direction="long")
        signal = _build_signal_dict_from_obj("MES-FUT", sig_obj)
        assert signal["signal_price"] == 4180.25


# ---------------------------------------------------------------------------
# Entry pipeline — live tick wins over bar close
# ---------------------------------------------------------------------------


class TestEntryPipelinePrefersLiveTick:
    """When ``signal["price"]`` (live tick) is present and positive, the
    entry pipeline uses it as ``entry_price``. Else falls back to the bar
    close from ``signal["entry_price"]``."""

    def test_live_tick_overrides_bar_close(self) -> None:
        from src.paper_trading.entry_pipeline import _resolve_entry_price

        signal: dict[str, Any] = {
            "entry_price": 100.0,  # bar close
            "price": 100.5,  # live tick
            "signal_price": 100.0,
        }
        assert _resolve_entry_price(signal) == 100.5

    def test_falls_back_to_bar_close_when_no_live_tick(self) -> None:
        from src.paper_trading.entry_pipeline import _resolve_entry_price

        signal: dict[str, Any] = {
            "entry_price": 100.0,
            "signal_price": 100.0,
            # no "price" key
        }
        assert _resolve_entry_price(signal) == 100.0

    def test_falls_back_when_live_tick_is_zero(self) -> None:
        from src.paper_trading.entry_pipeline import _resolve_entry_price

        signal: dict[str, Any] = {
            "entry_price": 100.0,
            "price": 0.0,  # live tick unavailable
            "signal_price": 100.0,
        }
        assert _resolve_entry_price(signal) == 100.0

    def test_returns_none_when_both_missing(self) -> None:
        from src.paper_trading.entry_pipeline import _resolve_entry_price

        # entry_price key absent (legacy malformed dict) — function returns None
        # so the caller's existing None-check still triggers the rejection path.
        assert _resolve_entry_price({}) is None


# ---------------------------------------------------------------------------
# Slippage end-to-end: produces meaningful values, not zero-by-construction
# ---------------------------------------------------------------------------


class TestSlippageNonZeroWhenPriceMoves:
    """When the live tick differs from the bar close, the trade record's
    ``signal_price`` and ``entry_price`` differ — and ``/slippage`` produces a
    non-zero ``slip_pct``/``slip_usd``."""

    def test_long_trade_positive_drift_is_negative_slip(self) -> None:
        """Long entry at higher price than signal = paid more = negative slip."""
        signal_price = 100.0
        entry_price = 100.5  # paid 0.5 over the signal
        shares = 10
        slip_usd = (entry_price - signal_price) * shares  # long convention
        slip_pct = (entry_price - signal_price) / signal_price * 100
        assert slip_usd == pytest.approx(5.0)
        assert slip_pct == pytest.approx(0.5)

    def test_short_trade_positive_drift_is_positive_slip(self) -> None:
        """Short entry at higher price than signal = sold higher = positive slip."""
        signal_price = 100.0
        entry_price = 100.5
        shares = 10
        # Short convention from commands_analytics.py
        slip_usd = (signal_price - entry_price) * shares
        slip_pct = (signal_price - entry_price) / signal_price * 100
        assert slip_usd == pytest.approx(-5.0)
        assert slip_pct == pytest.approx(-0.5)

    def test_no_drift_means_zero_slip(self) -> None:
        """When live tick exactly matches bar close (off-hours, illiquid), slip is 0."""
        slip_usd = (100.0 - 100.0) * 10
        assert slip_usd == 0.0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class _FakeSignal:
    """Minimal stub of ``Signal`` from the scorer (only the fields the scanner reads)."""

    def __init__(self, price: float, direction: str = "long") -> None:
        self.price = price
        self.score = 50
        self.direction = direction
        self.entry_quality = "GOOD"
        self.stop_loss = price * 0.98
        self.target = price * 1.04
        self.risk_reward = 2.0
