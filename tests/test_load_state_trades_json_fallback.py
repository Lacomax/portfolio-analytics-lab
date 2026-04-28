"""Regression tests for trade-history fallback in _load_state_from_db.

Bug surfaced 2026-04-28: cutover_v4db.py --apply migrated positions, cash,
and snapshots but NOT trades_history. After the third restart of the day,
_load_state_from_db saw DB.trades=0 for all portfolios and set
portfolio.trades = []. The first save_state cycle then wrote the empty
trade list back to the JSON shadow, **wiping 363 trades** from history.
Telegram /status went from Trd: 87/39/58/127/94/45 to 1/0/0/0/1/0.

Recovered from backup. This fix adds a JSON-shadow fallback inside
_load_state_from_db: when DB.trades returns zero for a portfolio, read
trades_history from the legacy JSON shadow. Bridge until cutover migrates
trades or per-trade DB writes land.
"""

from __future__ import annotations

import json
from pathlib import Path

from src.paper_trading.portfolio import Portfolio
from src.paper_trading.state_manager import StateManager
from src.persistence.trading_db import TradingDB
from src.persistence.trading_db.dtos import SnapshotRow, TradeRow


def _build_state_manager(tmp_path: Path, db: TradingDB) -> StateManager:
    return StateManager(
        state_file=tmp_path / "paper_trading_v4.json",
        heartbeat_file=tmp_path / "heartbeat.json",
        decisions_file=tmp_path / "decisions.jsonl",
        signals_file=tmp_path / "signals.json",
        trading_db=db,
    )


def _seed_portfolio_db(db: TradingDB, *, portfolio: str) -> None:
    db.cash_events.record(portfolio=portfolio, delta_cash=10000.0, reason="INITIAL")
    db.snapshots.insert(
        SnapshotRow(
            id=None,
            portfolio=portfolio,
            ts="2026-04-27T05:00:00+00:00",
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


def _write_json_shadow_with_trades(state_file: Path, trades: list[dict]) -> None:
    """Build a minimal JSON shadow with trades_history for portfolio 'hybrid'."""
    payload = {
        "schema_version": 1,
        "version": "v4",
        "timestamp": "2026-04-28T17:00:00+00:00",
        "portfolios": {
            "hybrid": {
                "name": "HYBRID",
                "initial_capital": 10000.0,
                "cash": 10000.0,
                "equity": 10000.0,
                "trades_history": trades,
                "position_details": [],
            }
        },
        "metadata": {},
    }
    state_file.write_text(json.dumps(payload), encoding="utf-8")


def test_load_falls_back_to_json_when_db_trades_empty(tmp_path: Path) -> None:
    """DB has 0 trades for HYBRID; JSON shadow has 3. Load picks them up."""
    db = TradingDB(path=tmp_path / "test.db")
    try:
        _seed_portfolio_db(db, portfolio="HYBRID")

        # JSON shadow with 3 closed trades
        json_trades = [
            {
                "symbol": "AAPL",
                "direction": "long",
                "entry_price": 150.0,
                "exit_price": 155.0,
                "shares": 10.0,
                "pnl": 50.0,
                "exit_reason": "TARGET",
                "entry_time": "2026-04-27T10:00:00+00:00",
                "exit_time": "2026-04-27T12:00:00+00:00",
                "pnl_pct": 3.33,
            },
            {
                "symbol": "MSFT",
                "direction": "long",
                "entry_price": 400.0,
                "exit_price": 395.0,
                "shares": 2.0,
                "pnl": -10.0,
                "exit_reason": "STOP",
                "entry_time": "2026-04-27T14:00:00+00:00",
                "exit_time": "2026-04-27T16:00:00+00:00",
                "pnl_pct": -1.25,
            },
            {
                "symbol": "TSLA",
                "direction": "long",
                "entry_price": 200.0,
                "exit_price": 210.0,
                "shares": 5.0,
                "pnl": 50.0,
                "exit_reason": "TARGET",
                "entry_time": "2026-04-28T09:00:00+00:00",
                "exit_time": "2026-04-28T11:00:00+00:00",
                "pnl_pct": 5.0,
            },
        ]
        sm = _build_state_manager(tmp_path, db)
        _write_json_shadow_with_trades(sm.state_file, json_trades)

        portfolios = {"HYBRID": Portfolio(name="HYBRID", initial_capital=10000.0)}
        sm.load_state(portfolios, initial_capital=10000.0)

        loaded = portfolios["HYBRID"].trades
        assert len(loaded) == 3, f"expected 3 trades from JSON fallback, got {len(loaded)}"
        symbols = {t.symbol for t in loaded}
        assert symbols == {"AAPL", "MSFT", "TSLA"}
    finally:
        db.close()


def test_load_prefers_db_trades_when_present(tmp_path: Path) -> None:
    """If DB has trades, use them — DON'T trip into JSON fallback."""
    db = TradingDB(path=tmp_path / "test.db")
    try:
        _seed_portfolio_db(db, portfolio="HYBRID")

        # Insert 1 trade in DB
        db.trades.insert(
            TradeRow(
                id=None,
                portfolio="HYBRID",
                symbol="DB_TRADE",
                direction="long",
                entry_ts="2026-04-27T10:00:00+00:00",
                exit_ts="2026-04-27T12:00:00+00:00",
                duration_hours=2.0,
                entry_price=100.0,
                exit_price=105.0,
                shares=10.0,
                pnl_gross=50.0,
                fees=2.0,
                pnl_net=48.0,
                exit_reason="TARGET",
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

        # JSON shadow has DIFFERENT trades — should NOT be picked up
        json_trades = [
            {
                "symbol": "JSON_TRADE",
                "direction": "long",
                "entry_price": 999.0,
                "exit_price": 1000.0,
                "shares": 1.0,
                "pnl": 1.0,
                "exit_reason": "TARGET",
                "entry_time": "2026-04-28T09:00:00+00:00",
                "exit_time": "2026-04-28T10:00:00+00:00",
                "pnl_pct": 0.1,
            },
        ]
        sm = _build_state_manager(tmp_path, db)
        _write_json_shadow_with_trades(sm.state_file, json_trades)

        portfolios = {"HYBRID": Portfolio(name="HYBRID", initial_capital=10000.0)}
        sm.load_state(portfolios, initial_capital=10000.0)

        loaded = portfolios["HYBRID"].trades
        assert len(loaded) == 1
        assert loaded[0].symbol == "DB_TRADE", (
            "DB-sourced trade must take precedence over JSON shadow"
        )
    finally:
        db.close()


def test_load_handles_missing_json_gracefully(tmp_path: Path) -> None:
    """No JSON file -> portfolio.trades stays empty, no exception."""
    db = TradingDB(path=tmp_path / "test.db")
    try:
        _seed_portfolio_db(db, portfolio="HYBRID")
        sm = _build_state_manager(tmp_path, db)
        # Do NOT create the state_file
        portfolios = {"HYBRID": Portfolio(name="HYBRID", initial_capital=10000.0)}
        sm.load_state(portfolios, initial_capital=10000.0)
        assert portfolios["HYBRID"].trades == []
    finally:
        db.close()


def test_load_handles_malformed_json_gracefully(tmp_path: Path) -> None:
    """Malformed JSON shadow -> portfolio.trades stays empty, logged warning."""
    db = TradingDB(path=tmp_path / "test.db")
    try:
        _seed_portfolio_db(db, portfolio="HYBRID")
        sm = _build_state_manager(tmp_path, db)
        sm.state_file.write_text("not valid json {{{", encoding="utf-8")
        portfolios = {"HYBRID": Portfolio(name="HYBRID", initial_capital=10000.0)}
        sm.load_state(portfolios, initial_capital=10000.0)
        assert portfolios["HYBRID"].trades == []
    finally:
        db.close()
