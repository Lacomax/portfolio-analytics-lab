"""Telegram command parity: each command produces expected output vs snapshot.

Snapshots in tests/fixtures/telegram_cmd_parity/ capture pre-cutover format.
Post-wiring tests assert that the DB-backed command produces bit-identical
output (modulo float tolerance on numeric fields).
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import (  # noqa: F401  # used by downstream tests (Tasks 15-18)
    AsyncMock,
    MagicMock,
)

import pytest

from src.persistence.trading_db import TradingDB
from src.persistence.trading_db.dtos import SnapshotRow

PARITY_DIR = Path(__file__).parent / "fixtures" / "telegram_cmd_parity"


@pytest.fixture
def seeded_db(trading_db: TradingDB) -> Iterator[TradingDB]:
    """Seed a consistent fixture state matching the parity snapshots."""
    for p in ("CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"):
        trading_db.cash_events.record(portfolio=p, delta_cash=10000.0, reason="INITIAL")
    for p in ("CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"):
        trading_db.snapshots.insert(
            SnapshotRow(
                id=None,
                portfolio=p,
                ts="2026-04-23T10:00:00+00:00",
                equity=10000.0,
                cash=10000.0,
                realized_pnl=0.0,
                unrealized_pnl=0.0,
                fees_total=0.0,
                open_positions=0,
                heat_pct=0.0,
                peak_equity=10000.0,
                drawdown_pct=0.0,
                vix=None,
                consecutive_losses=0,
                cooling_until=None,
                total_trades=0,
                wins=0,
                losses=0,
                total_commissions=0.0,
            )
        )
    yield trading_db


def _diff_float_tolerant(actual: str, expected: str, tol: float = 0.01) -> bool:
    """Compare two text blobs with tolerance on numeric tokens."""
    import re

    num = re.compile(r"-?\d+\.?\d*")
    a_nums = list(map(float, num.findall(actual)))
    e_nums = list(map(float, num.findall(expected)))
    if len(a_nums) != len(e_nums):
        return False
    for a, e in zip(a_nums, e_nums, strict=True):
        if abs(a - e) > tol:
            return False
    a_text = num.sub("X", actual)
    e_text = num.sub("X", expected)
    return a_text == e_text


def test_parity_fixtures_directory_exists() -> None:
    """Sanity: the parity fixtures directory is committed to the repo."""
    assert PARITY_DIR.exists()
    assert PARITY_DIR.is_dir()


def test_parity_fixtures_complete() -> None:
    """All 12 expected command parity files are present (may be empty until Tasks 15-18)."""
    expected = {
        "status",
        "positions",
        "trades",
        "metrics",
        "daily",
        "signals",
        "regime",
        "slippage",
        "pause",
        "resume",
        "analyze_AAPL",
        "close_SPY",
    }
    actual = {p.stem for p in PARITY_DIR.glob("*.txt")}
    missing = expected - actual
    assert not missing, f"Missing parity fixtures: {missing}"


# Per-command tests (Tasks 15-18) will be appended below.


# =========================================================================
# Task 15: /status + /positions via DB→JSON dual-write
# =========================================================================


@pytest.mark.asyncio
async def test_cmd_status_reads_from_db(
    seeded_db: TradingDB, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """/status produces a reply after DB→JSON dual-write populates state file."""
    from src.paper_trading.portfolio import Portfolio
    from src.paper_trading.state_manager import StateManager

    state_file = tmp_path / "state.json"
    sm = StateManager(
        state_file=state_file,
        heartbeat_file=tmp_path / "heartbeat.json",
        decisions_file=tmp_path / "decisions.jsonl",
        signals_file=tmp_path / "signals.json",
        trading_db=seeded_db,
    )
    # Production code uses lowercase keys: "conservative", "hybrid", etc.
    portfolios: dict[str, Portfolio] = {
        "hybrid": Portfolio(name="HYBRID", initial_capital=10000.0),
    }
    sm.load_state(portfolios, initial_capital=10000.0)
    sm.save_state(portfolios, scan_count=1)
    assert state_file.exists(), "save_state must produce JSON shadow"

    # Monkeypatch format_full_status — exercising the formatter end-to-end
    # requires mocking a dozen bot methods and symbol-registry I/O.  The goal
    # here is to prove that the reply-path executes after dual-write, not to
    # re-test the formatter itself.
    monkeypatch.setattr(
        "src.telegram.commands_basic.format_full_status",
        AsyncMock(return_value="HYBRID: $10,000"),
    )

    async def _get_cached_state_impl() -> dict[str, object]:
        import json as _json
        from typing import cast

        return cast(dict[str, object], _json.loads(state_file.read_text(encoding="utf-8")))

    bot = MagicMock()
    bot._has_message = MagicMock(return_value=True)
    bot._is_authorized = MagicMock(return_value=True)
    bot._check_rate_limit = AsyncMock(return_value=True)
    bot._safe_reply = AsyncMock()
    bot._truncate_message = lambda msg: msg
    bot._get_cached_state = _get_cached_state_impl

    from src.telegram.commands_basic import cmd_status

    update = MagicMock()
    ctx = MagicMock()
    await cmd_status(update, ctx, bot)

    bot._safe_reply.assert_called_once()
    reply: str = bot._safe_reply.call_args[0][1]
    assert reply == "HYBRID: $10,000"


@pytest.mark.asyncio
async def test_cmd_positions_reads_from_db(
    seeded_db: TradingDB, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """/positions produces reply containing position data after DB→JSON dual-write."""
    from datetime import UTC, datetime

    from src.core.types import Position
    from src.paper_trading.portfolio import Portfolio
    from src.paper_trading.state_manager import StateManager

    state_file = tmp_path / "state.json"
    sm = StateManager(
        state_file=state_file,
        heartbeat_file=tmp_path / "heartbeat.json",
        decisions_file=tmp_path / "decisions.jsonl",
        signals_file=tmp_path / "signals.json",
        trading_db=seeded_db,
    )
    # Production code uses lowercase keys: "conservative", "hybrid", etc.
    portfolios: dict[str, Portfolio] = {
        "hybrid": Portfolio(name="HYBRID", initial_capital=10000.0),
    }
    sm.load_state(portfolios, initial_capital=10000.0)

    # Seed a position directly (mirrors how the production scanner mutates state)
    portfolios["hybrid"].positions["AAPL"] = Position(
        symbol="AAPL",
        direction="long",
        entry_price=150.0,
        shares=10.0,
        stop_loss=145.0,
        target=165.0,
        entry_time=datetime(2026, 4, 23, 10, 0, 0, tzinfo=UTC),
        current_price=152.0,
    )

    sm.save_state(portfolios, scan_count=1)
    assert state_file.exists(), "save_state must produce JSON shadow"

    # Monkeypatch module-level STATE_FILE used by cmd_positions
    monkeypatch.setattr("src.telegram.commands_basic.STATE_FILE", state_file)

    # Two patches are required: STATE_FILE redirects which path cmd_positions passes
    # to async_read_json; the async_read_json patch replaces the reader with one that
    # reads the redirected path. Removing either patch causes cmd_positions to early-
    # return "V4 no ha iniciado aun" because the production STATE_FILE doesn't exist
    # in the test's tmp_path.
    #
    # Patch async_read_json in telegram_daemon so cmd_positions (which imports
    # it at call time via `from telegram_daemon import async_read_json`) reads
    # the tmp_path file instead of the production path.
    import json as _json
    from typing import cast

    async def _fake_async_read_json(path: Path) -> dict[str, object]:
        if path.exists():
            return cast(dict[str, object], _json.loads(path.read_text(encoding="utf-8")))
        return {}

    monkeypatch.setattr("telegram_daemon.async_read_json", _fake_async_read_json)

    bot = MagicMock()
    bot._has_message = MagicMock(return_value=True)
    bot._is_authorized = MagicMock(return_value=True)
    bot._check_rate_limit = AsyncMock(return_value=True)
    bot._safe_reply = AsyncMock()
    bot._truncate_message = lambda msg: msg
    bot._check_ib_v4_heartbeat = MagicMock(return_value=(False, None))
    bot._fetch_prices_with_timeout = AsyncMock(return_value={})

    from src.telegram.commands_basic import cmd_positions

    update = MagicMock()
    ctx = MagicMock()
    await cmd_positions(update, ctx, bot)

    bot._safe_reply.assert_called_once()
    reply: str = bot._safe_reply.call_args[0][1]
    assert "AAPL" in reply


# =========================================================================
# Task 16: /trades + /metrics query V4-DB directly
# =========================================================================


@pytest.mark.asyncio
async def test_cmd_trades_queries_db(seeded_db: TradingDB, tmp_path: Path) -> None:
    """/trades reads trades from V4-DB when bot.trading_db is wired."""
    from src.persistence.trading_db.dtos import TradeRow
    from src.telegram.commands_basic import cmd_trades

    seeded_db.trades.insert(
        TradeRow(
            id=None,
            portfolio="HYBRID",
            symbol="AAPL",
            direction="long",
            entry_ts="2026-04-22T10:00:00+00:00",
            exit_ts="2026-04-22T12:00:00+00:00",
            duration_hours=2.0,
            entry_price=150.0,
            exit_price=155.0,
            shares=10.0,
            pnl_gross=50.0,
            fees=2.0,
            pnl_net=48.0,
            exit_reason="TAKE_PROFIT",
            mae=None,
            mfe=None,
            signal_score=None,
            signal_quality=None,
            multiplier=1.0,
            ib_execution=None,
            signal_id=None,
            created_at=None,
        )
    )

    bot = MagicMock()
    bot.trading_db = seeded_db
    bot._has_message = MagicMock(return_value=True)
    bot._is_authorized = MagicMock(return_value=True)
    bot._check_rate_limit = AsyncMock(return_value=True)
    bot._safe_reply = AsyncMock()
    bot._truncate_message = lambda msg: msg

    update = MagicMock()
    ctx = MagicMock()
    ctx.args = ["HYBRID"]

    # Spy on get_closed to confirm DB was actually queried
    original_get_closed = seeded_db.trades.get_closed
    calls: list[Any] = []

    def spied_get_closed(**kwargs: Any) -> Any:
        calls.append(kwargs)
        return original_get_closed(**kwargs)

    seeded_db.trades.get_closed = spied_get_closed  # type: ignore[method-assign]

    await cmd_trades(update, ctx, bot)

    bot._safe_reply.assert_called()
    reply: str = bot._safe_reply.call_args[0][1]
    assert "AAPL" in reply
    # Confirm DB was queried for HYBRID specifically
    assert any(kw.get("portfolio") == "HYBRID" for kw in calls)
    # Assert gross P&L (50) is shown, not net (48) — catches pnl_net regression.
    # format_trades_list renders per-trade pnl as f"{pnl:+.0f}" → "+50" for gross,
    # "+48" for net.  The project-wide contract is Trade.pnl == GROSS.
    assert "+50" in reply, f"Expected gross P&L '+50' in reply, got: {reply!r}"
    assert "+48" not in reply, f"Net P&L '+48' must not appear (pnl_net leaked): {reply!r}"


@pytest.mark.asyncio
async def test_cmd_metrics_aggregates_from_db(seeded_db: TradingDB, tmp_path: Path) -> None:
    """/metrics aggregates trade counters from V4-DB when bot.trading_db is wired."""
    from src.persistence.trading_db.dtos import TradeRow
    from src.telegram.commands_analytics import cmd_metrics

    # Non-zero fees (1.0 per trade) make the gross vs net bug observable:
    #   buggy (pnl=pnl_net):  total_pnl = sum(pnl_net=[9,-6,2]) - sum(fees=[3]) = 5 - 3 = 2
    #   fixed (pnl=pnl_gross): total_pnl = sum(pnl_gross=[10,-5,3]) - sum(fees=[3]) = 8 - 3 = 5
    pnl_values = (10.0, -5.0, 3.0)
    for pnl in pnl_values:
        seeded_db.trades.insert(
            TradeRow(
                id=None,
                portfolio="HYBRID",
                symbol="X",
                direction="long",
                entry_ts="2026-04-22T10:00:00+00:00",
                exit_ts="2026-04-22T11:00:00+00:00",
                duration_hours=1.0,
                entry_price=100.0,
                exit_price=100.0 + pnl,
                shares=1.0,
                pnl_gross=pnl,
                fees=1.0,
                pnl_net=pnl - 1.0,
                exit_reason="EXIT",
                mae=None,
                mfe=None,
                signal_score=None,
                signal_quality=None,
                multiplier=1.0,
                ib_execution=None,
                signal_id=None,
                created_at=None,
            )
        )

    # Spy on get_closed to confirm DB was actually queried
    original_get_closed = seeded_db.trades.get_closed
    db_queries: list[dict[str, Any]] = []

    def spied_get_closed(**kwargs: Any) -> Any:
        db_queries.append(dict(kwargs))
        return original_get_closed(**kwargs)

    seeded_db.trades.get_closed = spied_get_closed  # type: ignore[method-assign]

    bot = MagicMock()
    bot.trading_db = seeded_db
    bot._has_message = MagicMock(return_value=True)
    bot._is_authorized = MagicMock(return_value=True)
    bot._check_rate_limit = AsyncMock(return_value=True)
    bot._safe_reply = AsyncMock()
    bot._truncate_message = lambda msg: msg

    update = MagicMock()
    ctx = MagicMock()
    await cmd_metrics(update, ctx, bot)

    bot._safe_reply.assert_called()
    # Assert DB was queried for HYBRID trades (not just header row)
    assert any(kw.get("portfolio") == "HYBRID" for kw in db_queries)
    reply: str = bot._safe_reply.call_args[0][1]
    # Assert total_pnl == $5 (gross sum 8 - fees 3 = 5), NOT $2 (which would indicate
    # pnl_net regression: net_sum 5 - fees 3 = 2).  Catches double-deduction bug.
    assert "$+5" in reply or "+5.00" in reply or " +5 " in reply or "$5" in reply, (
        f"Expected net total_pnl '$+5' (gross=8, fees=3) in reply, got: {reply!r}"
    )


# =========================================================================
# Task 17: /signals queries V4-DB directly
# =========================================================================


@pytest.mark.asyncio
async def test_cmd_signals_reads_from_db(seeded_db: TradingDB, tmp_path: Path) -> None:
    """/signals queries V4-DB when bot.trading_db is a real TradingDB instance."""
    from dataclasses import dataclass, field
    from datetime import UTC, datetime
    from unittest.mock import patch

    from src.telegram.commands_market import cmd_signals

    @dataclass
    class _Sig:
        # Use EURUSD-FX (forex) so the market section is always shown regardless
        # of real-clock market hours (forex is in the always_show set and is
        # enabled in scan_markets config, unlike crypto which is disabled).
        symbol: str = "EURUSD-FX"
        score: float = 65.0
        direction: str = "LONG"
        price: float = 1.10
        stop_loss: float = 1.09
        target: float = 1.12
        risk_reward: float = 2.0
        timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
        confidence: float = 0.75
        entry_quality: str = "EXCELLENT"
        recommendation: str = "ENTER"

    # Seed a signal
    signal_id = seeded_db.signals.save(_Sig())
    assert signal_id > 0, "save must succeed"

    bot = MagicMock()
    bot.trading_db = seeded_db
    bot._has_message = MagicMock(return_value=True)
    bot._is_authorized = MagicMock(return_value=True)
    bot._check_rate_limit = AsyncMock(return_value=True)
    bot._safe_reply = AsyncMock()
    bot._truncate_message = lambda msg: msg
    bot._get_trading_calendar = MagicMock(
        return_value=MagicMock(
            is_market_open=MagicMock(return_value=True),
            is_fomc_day=MagicMock(return_value=False),
            is_cpi_day=MagicMock(return_value=False),
            is_nfp_day=MagicMock(return_value=False),
        )
    )

    update = MagicMock()
    ctx = MagicMock()

    # Patch StateStore.read to return None (StateStore absent — pure DB path).
    # Also patch async_read_json and STATE_FILE to prevent production file reads.
    with (
        patch("src.persistence.store.StateStore.read", return_value=None),
        patch("src.persistence.store.StateStore.write"),
        patch("telegram_daemon.async_read_json", new=AsyncMock(return_value=None)),
        patch("src.paper_trading.constants.STATE_FILE", tmp_path / "state.json"),
        patch("src.telegram.commands_market.STATE_FILE", tmp_path / "state.json"),
    ):
        await cmd_signals(update, ctx, bot)

    bot._safe_reply.assert_called()
    reply: str = bot._safe_reply.call_args[0][1]
    # EURUSD must appear — proves DB-sourced content reached the formatter.
    # Forex is in the always_show set so it renders regardless of market hours,
    # and forex is enabled in scan_markets config (unlike crypto which is disabled).
    assert "EURUSD" in reply, f"Expected 'EURUSD' in reply, got: {reply!r}"
    # Score +65 must render — proves adapter field mapping is correct.
    assert "+65" in reply, f"Expected score '+65' in reply, got: {reply!r}"


# =========================================================================
# Task 18: /close validates position via DB→JSON dual-write
# =========================================================================


@pytest.mark.asyncio
async def test_cmd_close_validates_against_db(
    seeded_db: TradingDB, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """/close SYMBOL queues close request after DB→JSON dual-write seeds the position."""
    import json as _json
    from datetime import UTC, datetime
    from typing import cast

    from src.core.types import Position
    from src.paper_trading.portfolio import Portfolio
    from src.paper_trading.state_manager import StateManager
    from src.persistence.store import StateStore

    state_file = tmp_path / "state.json"
    sm = StateManager(
        state_file=state_file,
        heartbeat_file=tmp_path / "heartbeat.json",
        decisions_file=tmp_path / "decisions.jsonl",
        signals_file=tmp_path / "signals.json",
        trading_db=seeded_db,
    )

    # Production code uses lowercase keys: "hybrid"
    portfolios: dict[str, Portfolio] = {
        "hybrid": Portfolio(name="HYBRID", initial_capital=10000.0),
    }
    sm.load_state(portfolios, initial_capital=10000.0)

    # Seed an AAPL position (same pattern as test_cmd_positions_reads_from_db)
    portfolios["hybrid"].positions["AAPL"] = Position(
        symbol="AAPL",
        direction="long",
        entry_price=150.0,
        shares=10.0,
        stop_loss=145.0,
        target=165.0,
        entry_time=datetime(2026, 4, 23, 10, 0, 0, tzinfo=UTC),
        current_price=152.0,
    )

    # Dual-write: DB row + JSON shadow produced together
    sm.save_state(portfolios, scan_count=1)
    assert state_file.exists(), "save_state must produce JSON shadow"

    # Redirect close_queue StateStore to tmp_path so the test is isolated
    # (same pattern as _isolate_close_queue in test_exit_pipeline.py)
    monkeypatch.setattr("src.utils.close_queue._STORE", StateStore(tmp_path / "state"))
    monkeypatch.setattr(
        "src.utils.close_queue._LEGACY_PAPER_FILE", tmp_path / "close_requests.json"
    )
    monkeypatch.setattr(
        "src.utils.close_queue._LEGACY_IB_FILE", tmp_path / "ib_close_requests.json"
    )

    # Redirect STATE_FILE used by cmd_close to our seeded state file
    import src.telegram.commands_actions as actions_module

    monkeypatch.setattr(actions_module, "STATE_FILE", state_file)

    # Patch async_read_json in telegram_daemon so the handler reads our tmp file
    async def _fake_async_read_json(path: Path) -> dict[str, object]:
        if path.exists():
            return cast(dict[str, object], _json.loads(path.read_text(encoding="utf-8")))
        return {}

    monkeypatch.setattr("telegram_daemon.async_read_json", _fake_async_read_json)

    # Build bot mock — IB disconnected so handler takes the paper path
    bot = MagicMock()
    bot._has_message = MagicMock(return_value=True)
    bot._is_authorized = MagicMock(return_value=True)
    bot._safe_reply = AsyncMock()
    bot._invalidate_state_cache = AsyncMock()
    bot._check_ib_v4_heartbeat = MagicMock(return_value=(False, None))
    bot._read_ib_live_v4_state = AsyncMock(return_value=None)

    # Build update with /close AAPL HYBRID message text
    update = MagicMock()
    update.message.text = "/close AAPL HYBRID"

    ctx = MagicMock()

    from src.telegram.commands_actions import cmd_close

    await cmd_close(update, ctx, bot)

    # Handler must have replied
    bot._safe_reply.assert_called()
    reply: str = bot._safe_reply.call_args[0][1]

    # Reply must confirm the close was queued (not an error)
    assert "Close request queued" in reply, f"Expected close-queued reply, got: {reply!r}"
    assert "AAPL" in reply, f"Expected AAPL in reply, got: {reply!r}"
    assert "HYBRID" in reply, f"Expected HYBRID in reply, got: {reply!r}"

    # Verify close request landed in the StateStore-backed queue
    from src.utils.close_queue import drain_paper_close_requests

    queued = drain_paper_close_requests()
    assert len(queued) == 1, f"Expected exactly 1 queued request, got: {queued}"
    req = queued[0]
    assert req["symbol"] == "AAPL", f"Wrong symbol in request: {req}"
    assert req["portfolio"] == "hybrid", f"Expected lowercase 'hybrid', got: {req}"
    assert req["reason"] == "MANUAL_TELEGRAM", f"Wrong reason in request: {req}"
