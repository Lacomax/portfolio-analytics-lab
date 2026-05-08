"""Hybrid equity-history builder for the dashboard equity-curve renderer.

Covers ``scripts.serve_dashboard._build_equity_history_hybrid`` and its
helper ``_trade_pnl_by_date``. These build the time series the front-end
chart consumes — pre-cutover from a trades-walk anchored at
``initial_capital``, post-cutover from canonical DB snapshots.
"""

from __future__ import annotations

from typing import Any

from scripts.serve_dashboard import (
    _build_equity_history_hybrid,
    _trade_pnl_by_date,
)


def _trade(
    *,
    exit_time: str,
    pnl: float,
    entry_commission: float = 0.0,
    exit_commission: float = 0.0,
    is_partial: bool = False,
) -> dict[str, Any]:
    return {
        "exit_time": exit_time,
        "pnl": pnl,
        "entry_commission": entry_commission,
        "exit_commission": exit_commission,
        "is_partial": is_partial,
    }


# ── _trade_pnl_by_date ──────────────────────────────────────────────────


def test_trade_pnl_by_date_aggregates_per_day() -> None:
    """Multiple trades on the same day collapse to a single per-day NET sum."""
    trades = [
        _trade(exit_time="2026-04-01T10:00:00", pnl=100, exit_commission=2),
        _trade(exit_time="2026-04-01T15:00:00", pnl=50, exit_commission=1),
        _trade(exit_time="2026-04-02T10:00:00", pnl=-30, exit_commission=1),
    ]
    by_date = _trade_pnl_by_date(trades)
    assert by_date == {
        "2026-04-01": (100 - 2) + (50 - 1),  # 147
        "2026-04-02": -30 - 1,  # -31
    }


def test_trade_pnl_by_date_includes_partials() -> None:
    """Partials are real cash flow at exit time and must contribute.

    Filtering them gives the drawdown-CB metric (Portfolio.get_realized_equity),
    which is correct for that purpose but **wrong** for the equity curve —
    the curve must reflect the cash impact the partial exit actually had.
    """
    trades = [
        _trade(exit_time="2026-04-01T10:00:00", pnl=100, is_partial=False),
        _trade(exit_time="2026-04-01T11:00:00", pnl=25, is_partial=True),
    ]
    by_date = _trade_pnl_by_date(trades)
    assert by_date == {"2026-04-01": 125}


def test_trade_pnl_by_date_skips_malformed() -> None:
    """Trades with missing or short ``exit_time`` are skipped, not raised."""
    trades = [
        _trade(exit_time="2026-04-01T10:00:00", pnl=100),
        {"pnl": 50},  # no exit_time
        {"exit_time": "ab", "pnl": 30},  # too short
        "not-a-dict",  # bogus
    ]
    by_date = _trade_pnl_by_date(trades)  # type: ignore[arg-type]
    assert by_date == {"2026-04-01": 100}


def test_trade_pnl_by_date_uses_custom_fees_extractor() -> None:
    """``fees_extractor`` lets IB-side trades use ``ib_execution.commission``."""
    trades = [
        {
            "exit_time": "2026-04-01T10:00:00",
            "pnl": 200,
            "ib_execution": {"commission": 5, "exit_commission": 5},
        }
    ]
    by_date = _trade_pnl_by_date(
        trades,
        fees_extractor=lambda t: (
            t["ib_execution"]["commission"] + t["ib_execution"]["exit_commission"]
        ),
    )
    assert by_date == {"2026-04-01": 200 - 10}


# ── _build_equity_history_hybrid ────────────────────────────────────────


def test_hybrid_anchors_at_initial_capital_one_day_before_first() -> None:
    """First point of the series is ``initial_capital`` on (first_date - 1)."""
    trades = [_trade(exit_time="2026-04-01T10:00:00", pnl=100)]
    out = _build_equity_history_hybrid(trades=trades, snapshots=[], initial_capital=10000)
    assert out[0] == {"date": "2026-03-31", "equity": 10000}
    assert out[1] == {"date": "2026-04-01", "equity": 10100.0}


def test_hybrid_walks_trades_when_no_snapshots() -> None:
    """No snapshots → pure trades-walk anchored at ``initial_capital``."""
    trades = [
        _trade(exit_time="2026-04-01T10:00:00", pnl=100),
        _trade(exit_time="2026-04-02T10:00:00", pnl=-50),
        _trade(exit_time="2026-04-03T10:00:00", pnl=200),
    ]
    out = _build_equity_history_hybrid(trades=trades, snapshots=[], initial_capital=10000)
    eqs = [r["equity"] for r in out]
    assert eqs == [10000, 10100.0, 10050.0, 10250.0]


def test_hybrid_snapshot_overrides_trades_walk_at_same_date() -> None:
    """Snapshot value is canonical and wins over the trades-walk derived value.

    Models the post-cutover regime: pre-cutover the walk reconstructs
    history; from the cutover date onward, snapshots take over with their
    immutable equity values. Uses ``divergence_tolerance=inf`` so the
    intentional walk≠snapshot mismatch demonstrates the override without
    triggering the corruption guard.
    """
    trades = [
        _trade(exit_time="2026-04-01T10:00:00", pnl=100),
        _trade(exit_time="2026-04-02T10:00:00", pnl=100),
    ]
    out = _build_equity_history_hybrid(
        trades=trades,
        snapshots=[("2026-04-02", 12000.0)],  # snapshot says $12K, walk says $10,200
        initial_capital=10000,
        divergence_tolerance=float("inf"),
    )
    by_date = {r["date"]: r["equity"] for r in out}
    assert by_date["2026-04-02"] == 12000.0  # snapshot wins
    assert by_date["2026-04-01"] == 10100.0  # walk for non-snapshot day


def test_hybrid_snapshots_extend_beyond_last_trade_date() -> None:
    """Snapshot dates that have no matching trade still appear in output."""
    trades = [_trade(exit_time="2026-04-01T10:00:00", pnl=100)]
    out = _build_equity_history_hybrid(
        trades=trades,
        snapshots=[("2026-04-05", 10250.0), ("2026-04-08", 10400.0)],
        initial_capital=10000,
    )
    dates = [r["date"] for r in out]
    assert "2026-04-05" in dates
    assert "2026-04-08" in dates


def test_hybrid_empty_inputs_returns_empty_list() -> None:
    """No trades and no snapshots → empty series (chart filters this out)."""
    out = _build_equity_history_hybrid(trades=[], snapshots=[], initial_capital=10000)
    assert out == []


def test_hybrid_divergence_guard_drops_walk_when_corrupted() -> None:
    """If walk reaches snapshot date with value diverging > tolerance from
    the snapshot's own value, trades_history is treated as corrupted and
    walk-only dates are dropped (avoids fictitious pre-cutover dip followed
    by jump at cutover — v3.137.7 CARVER incident).
    """
    # 2 trades summing -$1500 net, but snapshot says equity is $11000 at the
    # cutover date — implies trades_history is missing $2500 of positive flow.
    trades = [
        _trade(exit_time="2026-04-15T10:00:00", pnl=-500),
        _trade(exit_time="2026-04-20T10:00:00", pnl=-1000),
    ]
    out = _build_equity_history_hybrid(
        trades=trades,
        snapshots=[("2026-04-25", 11000.0), ("2026-04-26", 11050.0)],
        initial_capital=10000,
        divergence_tolerance=500.0,
    )
    dates = [r["date"] for r in out]
    # Pre-snapshot walk dates (04-15, 04-20) must be DROPPED
    assert "2026-04-15" not in dates
    assert "2026-04-20" not in dates
    # Snapshot dates must be PRESENT
    assert "2026-04-25" in dates
    assert "2026-04-26" in dates
    # Anchor at $10K still visible 1 day before first snapshot
    assert out[0] == {"date": "2026-04-24", "equity": 10000}


def test_hybrid_divergence_within_tolerance_keeps_walk() -> None:
    """When walk and snapshot agree within tolerance, pre-cutover walk is
    kept (trades_history is trusted)."""
    trades = [_trade(exit_time="2026-04-20T10:00:00", pnl=200)]
    # Walk at 04-25: 10000 + 200 = 10200. Snapshot says 10250. Diff $50, well
    # within $500 default tolerance.
    out = _build_equity_history_hybrid(
        trades=trades,
        snapshots=[("2026-04-25", 10250.0)],
        initial_capital=10000,
    )
    dates = [r["date"] for r in out]
    assert "2026-04-20" in dates  # walk date kept
    assert "2026-04-25" in dates


def test_hybrid_divergence_tolerance_inf_disables_guard() -> None:
    """``divergence_tolerance=inf`` disables the guard (legacy behaviour)."""
    trades = [_trade(exit_time="2026-04-20T10:00:00", pnl=-1500)]
    out = _build_equity_history_hybrid(
        trades=trades,
        snapshots=[("2026-04-25", 11000.0)],
        initial_capital=10000,
        divergence_tolerance=float("inf"),
    )
    dates = [r["date"] for r in out]
    assert "2026-04-20" in dates  # walk kept despite divergence
