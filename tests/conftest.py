"""
Shared test configuration, fixtures, and factory functions.

Factory functions (plain functions, not fixtures):
  - make_config()    — TradingConfig with sensible test defaults
  - make_signal()    — Signal dict with sensible test defaults
  - make_position()  — Position with sensible test defaults
  - make_snapshot()  — PortfolioSnapshot with sensible test defaults

Fixtures:
  - mock_telegram_daemon — Injects mock telegram_daemon into sys.modules
  - mock_update          — Mock Telegram Update object
  - mock_context         — Mock Telegram Context object
  - mock_bot             — Mock TradingTelegramBot with all needed methods
"""

import sys
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.trading_config import TradingConfig
from src.core.types import PortfolioSnapshot, Position

# =============================================================================
# Factory functions (plain functions, callable with overrides)
# =============================================================================


def make_config(**overrides) -> TradingConfig:
    """Create a TradingConfig with sensible test defaults. Override any field."""
    return TradingConfig.from_overrides(**overrides)


def make_signal(**overrides) -> dict:
    """Create a signal dict with sensible test defaults."""
    defaults = {
        "symbol": "SAP.DE",
        "score": 65,
        "entry_quality": "EXCELLENT",
        "risk_reward": 2.0,
        "efficiency_ratio": 0.30,
        "price": 150.0,
    }
    defaults.update(overrides)
    return defaults


def make_position(**overrides) -> Position:
    """Create a Position with sensible test defaults."""
    defaults = {
        "symbol": "AAPL",
        "direction": "long",
        "entry_price": 150.0,
        "shares": 10.0,
        "stop_loss": 145.0,
        "target": 165.0,
    }
    defaults.update(overrides)
    return Position(**defaults)


def make_snapshot(**overrides) -> PortfolioSnapshot:
    """Create a PortfolioSnapshot with sensible test defaults."""
    defaults = {
        "name": "CON",
        "equity": 10000.0,
        "cash": 8000.0,
        "num_positions": 2,
    }
    defaults.update(overrides)
    return PortfolioSnapshot(**defaults)


# =============================================================================
# Telegram daemon mock fixture
# =============================================================================


@pytest.fixture
def mock_telegram_daemon():
    """Fixture that injects a mock telegram_daemon module into sys.modules.

    Saves the original module (if any) and restores it after the test.
    This prevents cross-test contamination where the mock would replace
    the real telegram_daemon module for tests that need it (e.g.,
    test_telegram_daemon.py).

    Returns the mock async_read_json so tests can configure return values.
    """
    original = sys.modules.get("telegram_daemon")
    mock_module = MagicMock()
    mock_read_json = AsyncMock(return_value=None)
    mock_module.async_read_json = mock_read_json
    sys.modules["telegram_daemon"] = mock_module

    yield mock_read_json

    # Restore original module (or remove mock if there was none)
    if original is not None:
        sys.modules["telegram_daemon"] = original
    else:
        sys.modules.pop("telegram_daemon", None)


# =============================================================================
# Telegram shared fixtures
# =============================================================================


@pytest.fixture
def mock_update():
    """Create a mock Telegram Update object."""
    from telegram import Chat, Message, Update, User

    update = MagicMock(spec=Update)
    message = MagicMock(spec=Message)
    message.text = "/status"
    message.reply_text = AsyncMock()
    user = MagicMock(spec=User)
    user.id = 12345
    message.from_user = user
    chat = MagicMock(spec=Chat)
    chat.id = 12345
    message.chat = chat
    update.message = message
    return update


@pytest.fixture
def mock_context():
    """Create a mock Telegram Context object."""
    from telegram.ext import ContextTypes

    ctx = MagicMock(spec=ContextTypes.DEFAULT_TYPE)
    ctx.args = []
    return ctx


@pytest.fixture
def mock_bot():
    """Create a mock TradingTelegramBot with all needed methods.

    Includes the superset of methods used across all telegram command tests.
    Individual test files can override specific methods as needed.
    """
    bot = MagicMock()
    bot._has_message = MagicMock(return_value=True)
    bot._is_authorized = MagicMock(return_value=True)
    bot._check_rate_limit = AsyncMock(return_value=True)
    bot._safe_reply = AsyncMock(return_value=True)
    bot._truncate_message = MagicMock(side_effect=lambda x: x)
    bot._format_error = MagicMock(return_value="Error message")
    bot._invalidate_state_cache = AsyncMock()

    async def _routed_get_cached_state() -> Any:
        # PR-A1 (Phase 3a-1): _get_cached_state delegates to load_state_dict_db_or_json,
        # which prefers V4-DB and falls back to async_read_json when bot.trading_db
        # is not a real TradingDB. MagicMock bot.trading_db => fallback path =>
        # mock_telegram_daemon's mocked async_read_json is invoked, preserving the
        # historical "mock_async_read_json.return_value = SAMPLE_STATE" test idiom.
        from src.telegram._db_helpers import load_state_dict_db_or_json

        return await load_state_dict_db_or_json(bot)

    bot._get_cached_state = AsyncMock(side_effect=_routed_get_cached_state)
    bot._read_ib_live_v4_state = AsyncMock(return_value=None)
    bot._build_ib_portfolio_data = MagicMock(return_value=None)
    bot._extract_ib_positions = MagicMock(return_value=[])
    bot._fetch_prices_with_timeout = AsyncMock(return_value={})
    bot._calc_portfolio_stats = MagicMock(
        return_value={
            "equity": 10000,
            "cash": 10000,
            "realized": 0,
            "unrealized": 0,
            "fees": 0,
            "overnight": 0,
            "total": 0,
            "positions": 0,
            "trades": 0,
            "win_rate": 0,
            "heat": 0.0,
            "sharpe": 0.0,
        }
    )
    bot._calc_position_pnl = MagicMock(return_value=0.0)
    bot._get_regime_from_signals = AsyncMock(return_value=("BULL", "BULL"))
    bot._check_ib_v4_heartbeat = MagicMock(return_value=(False, None))
    bot._get_regime_detector = MagicMock(return_value=None)
    bot._get_sector_detector = MagicMock(return_value=None)

    # Calendar mock (used by commands_market)
    cal = MagicMock()
    cal.is_market_open = MagicMock(return_value=True)
    cal.is_fomc_day = MagicMock(return_value=False)
    cal.is_cpi_day = MagicMock(return_value=False)
    cal.is_nfp_day = MagicMock(return_value=False)
    bot._get_trading_calendar = MagicMock(return_value=cal)

    return bot


# =============================================================================
# V4-DB fixtures (Phase 1) — shared across test_trading_db_*.py files
# =============================================================================
from collections.abc import Iterator  # noqa: E402
from pathlib import Path as _V4DBPath  # noqa: E402

import pytest as _v4db_pytest  # noqa: E402

from src.persistence.trading_db import TradingDB as _TradingDB  # noqa: E402


@_v4db_pytest.fixture
def trading_db(tmp_path: _V4DBPath) -> Iterator[_TradingDB]:
    """Fresh V4-DB backed by a per-test SQLite file under tmp_path.

    Deliberately NOT ':memory:' — the factory-per-call pattern would
    yield a fresh empty DB on each connection. File-backed matches the
    production I/O path (WAL, filelock, pragmas) and catches locking
    bugs in tests. See spec Section 7.3.
    """
    db = _TradingDB(path=tmp_path / "test_trading.db")
    try:
        yield db
    finally:
        db.close()


@_v4db_pytest.fixture
def seeded_db(trading_db: _TradingDB) -> _TradingDB:
    """trading_db + 5 portfolios each seeded with an INITIAL $10K cash event."""
    for p in ("CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"):
        trading_db.cash_events.record(
            portfolio=p,
            delta_cash=10000.0,
            reason="INITIAL",
        )
    return trading_db
