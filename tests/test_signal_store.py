"""Tests for src/persistence/signal_store.py (Coverage sprint Fase 1/3).

Covers SignalStore's SQLite persistence API + validation gauntlet in
``save_signal``. All tests use ``tmp_path`` for isolated DB files.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from src.persistence.signal_store import SignalStore


def _now() -> datetime:
    return datetime.now(tz=UTC)


@dataclass
class _Sig:
    """Minimal SignalLike implementation for tests.

    Default timestamp is ``datetime.now(UTC)`` so signals fall within the
    default 24h query window used by ``get_signals`` / ``get_latest_signal``
    / ``get_actionable_signals``.
    """

    symbol: str = "AAPL"
    score: float = 60.0
    direction: str = "LONG"
    price: float = 150.0
    stop_loss: float = 145.0
    target: float = 160.0
    risk_reward: float = 2.0
    timestamp: datetime = field(default_factory=_now)
    confidence: float = 75.0
    entry_quality: str = "GOOD"
    recommendation: str = "BUY"


@pytest.fixture
def store(tmp_path: Path) -> SignalStore:
    """Fresh SignalStore backed by a tmp_path SQLite file."""
    return SignalStore(db_path=str(tmp_path / "signals.db"))


# =============================================================================
# INIT
# =============================================================================


class TestInit:
    def test_creates_db_file(self, tmp_path: Path) -> None:
        db = tmp_path / "sub" / "signals.db"
        SignalStore(db_path=str(db))
        assert db.exists()
        assert db.parent.exists()

    def test_creates_schema_idempotent(self, tmp_path: Path) -> None:
        """Two inits over the same path must not raise."""
        db = tmp_path / "signals.db"
        SignalStore(db_path=str(db))
        SignalStore(db_path=str(db))  # Second init must be idempotent


# =============================================================================
# SAVE_SIGNAL validation gauntlet
# =============================================================================


class TestSaveSignalValidation:
    def test_valid_long_signal_saves_and_returns_id(self, store: SignalStore) -> None:
        sid = store.save_signal(_Sig())
        assert sid > 0

    def test_valid_short_signal(self, store: SignalStore) -> None:
        sig = _Sig(direction="SHORT", price=100.0, stop_loss=105.0, target=90.0)
        sid = store.save_signal(sig)
        assert sid > 0

    def test_nan_score_rejected(self, store: SignalStore) -> None:
        assert store.save_signal(_Sig(score=float("nan"))) == -1

    def test_inf_score_rejected(self, store: SignalStore) -> None:
        assert store.save_signal(_Sig(score=float("inf"))) == -1

    def test_out_of_range_score_rejected(self, store: SignalStore) -> None:
        assert store.save_signal(_Sig(score=150.0)) == -1
        assert store.save_signal(_Sig(score=-150.0)) == -1

    def test_invalid_direction_rejected(self, store: SignalStore) -> None:
        assert store.save_signal(_Sig(direction="BANANA")) == -1

    def test_zero_price_rejected(self, store: SignalStore) -> None:
        assert store.save_signal(_Sig(price=0.0)) == -1

    def test_negative_stop_loss_rejected(self, store: SignalStore) -> None:
        assert store.save_signal(_Sig(stop_loss=-1.0)) == -1

    def test_zero_target_rejected(self, store: SignalStore) -> None:
        assert store.save_signal(_Sig(target=0.0)) == -1

    def test_nan_risk_reward_rejected(self, store: SignalStore) -> None:
        assert store.save_signal(_Sig(risk_reward=float("nan"))) == -1

    def test_long_with_stop_above_price_rejected(self, store: SignalStore) -> None:
        """LONG but stop >= price → nonsensical, reject."""
        assert store.save_signal(_Sig(stop_loss=160.0)) == -1  # price=150

    def test_long_with_target_below_price_rejected(self, store: SignalStore) -> None:
        assert store.save_signal(_Sig(target=140.0)) == -1  # price=150

    def test_short_with_stop_below_price_rejected(self, store: SignalStore) -> None:
        sig = _Sig(direction="SHORT", price=100.0, stop_loss=95.0, target=90.0)
        assert store.save_signal(sig) == -1

    def test_short_with_target_above_price_rejected(self, store: SignalStore) -> None:
        sig = _Sig(direction="SHORT", price=100.0, stop_loss=105.0, target=110.0)
        assert store.save_signal(sig) == -1

    def test_neutral_direction_saves(self, store: SignalStore) -> None:
        """NEUTRAL skips long/short cross-validation but still saves."""
        sig = _Sig(direction="NEUTRAL")
        sid = store.save_signal(sig)
        assert sid > 0

    def test_suspicious_rr_warns_but_saves(self, store: SignalStore) -> None:
        """R:R outside [0.5, 10] warns but doesn't reject."""
        sig = _Sig(risk_reward=12.0)
        sid = store.save_signal(sig)
        assert sid > 0


# =============================================================================
# GET SIGNALS (filters)
# =============================================================================


class TestGetSignals:
    def test_returns_all_by_default(self, store: SignalStore) -> None:
        store.save_signal(_Sig(symbol="AAPL"))
        store.save_signal(_Sig(symbol="MSFT"))
        results = store.get_signals(hours=24 * 365)
        assert len(results) == 2

    def test_filter_by_symbol(self, store: SignalStore) -> None:
        store.save_signal(_Sig(symbol="AAPL"))
        store.save_signal(_Sig(symbol="MSFT"))
        results = store.get_signals(symbol="AAPL", hours=24 * 365)
        assert all(r["symbol"] == "AAPL" for r in results)

    def test_filter_by_status(self, store: SignalStore) -> None:
        sid = store.save_signal(_Sig())
        store.update_status(sid, "reviewed")
        assert len(store.get_signals(status="reviewed", hours=24 * 365)) == 1
        assert len(store.get_signals(status="new", hours=24 * 365)) == 0

    def test_filter_by_min_score(self, store: SignalStore) -> None:
        store.save_signal(_Sig(score=30.0))
        store.save_signal(_Sig(score=80.0))
        results = store.get_signals(min_score=50.0, hours=24 * 365)
        assert len(results) == 1

    def test_filter_by_direction(self, store: SignalStore) -> None:
        store.save_signal(_Sig(direction="STRONG_LONG"))
        store.save_signal(_Sig(direction="SHORT", stop_loss=160, target=140))
        results = store.get_signals(direction="LONG", hours=24 * 365)
        assert len(results) == 1

    def test_limit_clamps_results(self, store: SignalStore) -> None:
        for _ in range(5):
            store.save_signal(_Sig())
        results = store.get_signals(hours=24 * 365, limit=3)
        assert len(results) == 3

    def test_hours_excludes_old(self, store: SignalStore) -> None:
        """Signals older than the cutoff must not appear."""
        old = datetime.now(tz=UTC) - timedelta(days=2)
        store.save_signal(_Sig(timestamp=old))
        # Save a fresh one
        store.save_signal(_Sig(timestamp=datetime.now(tz=UTC)))
        results = store.get_signals(hours=24)
        assert len(results) == 1


class TestGetLatestSignal:
    def test_returns_most_recent(self, store: SignalStore) -> None:
        now = _now()
        store.save_signal(_Sig(timestamp=now - timedelta(hours=2), score=50.0))
        store.save_signal(_Sig(timestamp=now - timedelta(hours=1), score=70.0))
        latest = store.get_latest_signal("AAPL")
        assert latest is not None
        assert latest["score"] == 70.0

    def test_returns_none_when_no_signals(self, store: SignalStore) -> None:
        assert store.get_latest_signal("NONEXIST") is None


# =============================================================================
# STATUS / TRADE RESULT / STATS
# =============================================================================


class TestUpdateStatus:
    def test_updates_status(self, store: SignalStore) -> None:
        sid = store.save_signal(_Sig())
        store.update_status(sid, "reviewed")
        sig = store.get_latest_signal("AAPL")
        assert sig is not None and sig["status"] == "reviewed"

    def test_updates_status_with_notes(self, store: SignalStore) -> None:
        sid = store.save_signal(_Sig())
        store.update_status(sid, "skipped", notes="low quality")
        sig = store.get_latest_signal("AAPL")
        assert sig is not None and sig["notes"] == "low quality"


class TestRecordTradeResult:
    def test_win_updates_stats(self, store: SignalStore) -> None:
        sid = store.save_signal(_Sig())
        store.record_trade_result(sid, pnl=150.0)
        stats = store.get_stats(symbol="AAPL")
        assert stats[0]["traded_count"] == 1
        assert stats[0]["win_count"] == 1
        assert stats[0]["total_pnl"] == 150.0

    def test_loss_does_not_increment_wins(self, store: SignalStore) -> None:
        sid = store.save_signal(_Sig())
        store.record_trade_result(sid, pnl=-50.0)
        stats = store.get_stats(symbol="AAPL")
        assert stats[0]["traded_count"] == 1
        assert stats[0]["win_count"] == 0

    def test_marks_signal_as_traded(self, store: SignalStore) -> None:
        sid = store.save_signal(_Sig())
        store.record_trade_result(sid, pnl=50.0, notes="scalp")
        sig = store.get_latest_signal("AAPL")
        assert sig is not None
        assert sig["status"] == "traded"
        assert sig["trade_result"] == 50.0
        assert sig["notes"] == "scalp"

    def test_unknown_signal_id_is_no_op(self, store: SignalStore) -> None:
        store.record_trade_result(signal_id=99_999, pnl=100.0)  # Must not raise


class TestGetStats:
    def test_returns_all_symbols(self, store: SignalStore) -> None:
        store.save_signal(_Sig(symbol="AAPL"))
        store.save_signal(_Sig(symbol="MSFT"))
        stats = store.get_stats()
        syms = {s["symbol"] for s in stats}
        assert syms == {"AAPL", "MSFT"}

    def test_filter_by_symbol(self, store: SignalStore) -> None:
        store.save_signal(_Sig(symbol="AAPL"))
        store.save_signal(_Sig(symbol="MSFT"))
        stats = store.get_stats(symbol="AAPL")
        assert len(stats) == 1 and stats[0]["symbol"] == "AAPL"


# =============================================================================
# ACTIONABLE / EXPIRE / CLEANUP
# =============================================================================


class TestActionableSignals:
    def test_filters_by_quality_and_score(self, store: SignalStore) -> None:
        store.save_signal(_Sig(score=70.0, entry_quality="EXCELLENT"))
        store.save_signal(_Sig(score=30.0, entry_quality="GOOD"))
        store.save_signal(_Sig(score=80.0, entry_quality="FAIR"))  # Filtered out
        results = store.get_actionable_signals(min_score=40)
        assert len(results) == 1
        assert results[0]["entry_quality"] == "EXCELLENT"

    def test_orders_excellent_before_good(self, store: SignalStore) -> None:
        store.save_signal(_Sig(symbol="A", score=50.0, entry_quality="GOOD"))
        store.save_signal(_Sig(symbol="B", score=50.0, entry_quality="EXCELLENT"))
        results = store.get_actionable_signals(min_score=40)
        # EXCELLENT symbol B must come before GOOD symbol A
        assert results[0]["symbol"] == "B"


class TestExpireOldSignals:
    def test_marks_old_new_signals_as_expired(self, store: SignalStore) -> None:
        old = datetime.now(tz=UTC) - timedelta(days=2)
        store.save_signal(_Sig(timestamp=old))
        store.expire_old_signals(hours=24)
        results = store.get_signals(status="expired", hours=24 * 365)
        assert len(results) == 1

    def test_does_not_touch_traded_signals(self, store: SignalStore) -> None:
        sid = store.save_signal(_Sig(timestamp=datetime.now(tz=UTC) - timedelta(days=2)))
        store.update_status(sid, "traded")
        store.expire_old_signals(hours=24)
        results = store.get_signals(status="traded", hours=24 * 365)
        assert len(results) == 1


class TestCleanup:
    def test_deletes_old_expired_signals(self, store: SignalStore) -> None:
        sid = store.save_signal(_Sig(timestamp=datetime.now(tz=UTC) - timedelta(days=60)))
        store.update_status(sid, "expired")
        store.cleanup(days=30)
        assert store.get_signals(hours=24 * 365) == []

    def test_does_not_delete_recent(self, store: SignalStore) -> None:
        store.save_signal(_Sig())
        store.cleanup(days=30)
        assert len(store.get_signals(hours=24 * 365)) == 1


# =============================================================================
# DAEMON STATUS
# =============================================================================


class TestDaemonStatus:
    def test_update_and_get_minimal(self, store: SignalStore) -> None:
        store.update_daemon_status(is_running=True)
        status = store.get_daemon_status()
        assert status is not None
        assert status["is_running"] == 1

    def test_update_with_counts(self, store: SignalStore) -> None:
        store.update_daemon_status(is_running=True, scan_count=10, signal_count=25)
        status = store.get_daemon_status()
        assert status is not None
        assert status["scan_count"] == 10
        assert status["signal_count"] == 25

    def test_update_with_symbols_and_config(self, store: SignalStore) -> None:
        store.update_daemon_status(
            is_running=True,
            symbols=["AAPL", "MSFT"],
            config={"key": "value"},
        )
        status = store.get_daemon_status()
        assert status is not None
        assert status["symbols"] == ["AAPL", "MSFT"]
        assert status["config"] == {"key": "value"}

    def test_error_flag_increments_error_count(self, store: SignalStore) -> None:
        store.update_daemon_status(is_running=True)
        store.update_daemon_status(is_running=True, error=True)
        store.update_daemon_status(is_running=True, error=True)
        status = store.get_daemon_status()
        assert status is not None
        assert status["error_count"] == 2

    def test_get_status_returns_none_when_empty(self, tmp_path: Path) -> None:
        """Fresh DB with no daemon_status row returns None."""
        fresh = SignalStore(db_path=str(tmp_path / "fresh.db"))
        assert fresh.get_daemon_status() is None

    def test_started_at_preserved_across_updates(self, store: SignalStore) -> None:
        store.update_daemon_status(is_running=True)
        first = store.get_daemon_status()
        assert first is not None
        started = first["started_at"]
        # Second update
        store.update_daemon_status(is_running=True)
        second = store.get_daemon_status()
        assert second is not None
        assert second["started_at"] == started  # COALESCE preserved
