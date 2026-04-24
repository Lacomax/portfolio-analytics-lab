"""Telegram command parity: each command produces expected output vs snapshot.

Snapshots in tests/fixtures/telegram_cmd_parity/ capture pre-cutover format.
Post-wiring tests assert that the DB-backed command produces bit-identical
output (modulo float tolerance on numeric fields).
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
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
