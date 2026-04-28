"""Regression tests for `_load_state_from_db` NoneType comparison crash.

Bug surfaced 2026-04-27 post-cutover: `_load_state_from_db` failed with
`'>' not supported between instances of 'NoneType' and 'int'` when a
`PositionRow` had `margin_cost=NULL` in the DB. Cause: `_position_row_to_dict`
forwarded the None to `Position.from_dict`, which bypasses the dataclass
default (0.0) when the key is explicitly present. Downstream
`_validate_portfolio_integrity` then did `pos.margin_cost > 0` -> TypeError.

After the fix, all `float | None` fields are coerced to sensible defaults
in `_position_row_to_dict` so Position.from_dict sees floats only.
"""

from __future__ import annotations

from pathlib import Path

from src.paper_trading.portfolio import Portfolio
from src.paper_trading.state_manager import StateManager
from src.persistence.trading_db import TradingDB
from src.persistence.trading_db.dtos import PositionRow, SnapshotRow


def _build_state_manager(tmp_path: Path, db: TradingDB) -> StateManager:
    return StateManager(
        state_file=tmp_path / "paper_trading_v4.json",
        heartbeat_file=tmp_path / "heartbeat.json",
        decisions_file=tmp_path / "decisions.jsonl",
        signals_file=tmp_path / "signals.json",
        trading_db=db,
    )


def _seed_minimal_portfolio_in_db(
    db: TradingDB, *, portfolio: str, initial_capital: float = 10000.0
) -> None:
    """Seed cash + a snapshot for `portfolio`."""
    db.cash_events.record(portfolio=portfolio, delta_cash=initial_capital, reason="INITIAL")
    db.snapshots.insert(
        SnapshotRow(
            id=None,
            portfolio=portfolio,
            ts="2026-04-27T05:38:19+00:00",
            equity=initial_capital,
            cash=initial_capital,
            realized_pnl=0.0,
            unrealized_pnl=0.0,
            fees_total=0.0,
            open_positions=0,
            heat_pct=0.0,
            peak_equity=initial_capital,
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


def test_load_state_handles_position_with_null_margin_cost(tmp_path: Path) -> None:
    """Regression: PositionRow with margin_cost=None must not crash load_state.

    Bug repro: pre-fix, `pos.margin_cost > 0` in _validate_portfolio_integrity
    raises TypeError when the loaded margin_cost is None.
    """
    db = TradingDB(path=tmp_path / "test.db")
    try:
        _seed_minimal_portfolio_in_db(db, portfolio="HYBRID")
        # Position with explicit margin_cost=None (the production scenario:
        # cutover bootstrap inserted a stock position; cent-quoted futures
        # might have margin_cost; legacy stocks left it NULL).
        db.positions.upsert(
            PositionRow(
                portfolio="HYBRID",
                symbol="AAPL",
                entry_time="2026-04-27T05:38:19+00:00",
                direction="long",
                entry_price=150.0,
                current_price=155.0,
                shares=10.0,
                original_shares=10.0,
                stop_loss=145.0,
                trailing_stop=148.0,
                target=160.0,
                entry_commission=1.0,
                at_breakeven=False,
                signal_quality=None,
                signal_score=None,
                atr=None,
                highest_price=None,
                lowest_price=None,
                partial_exit_done=False,
                mae=None,
                mfe=None,
                trailing_resets=0,
                multiplier=1.0,
                contract_month="",
                margin_cost=None,
                ib_execution=None,
                updated_at="2026-04-27T05:38:19+00:00",
            )
        )

        sm = _build_state_manager(tmp_path, db)
        portfolios = {"HYBRID": Portfolio(name="HYBRID", initial_capital=10000.0)}

        # Pre-fix: this raises TypeError caught by load_state's broad except,
        # which logs an ERROR and proceeds with EMPTY state (silent failure).
        # Post-fix: position is loaded successfully with margin_cost=0.0.
        sm.load_state(portfolios, initial_capital=10000.0)

        assert "AAPL" in portfolios["HYBRID"].positions, (
            "Position should be loaded from DB (was silently dropped pre-fix)"
        )
        pos = portfolios["HYBRID"].positions["AAPL"]
        assert pos.margin_cost == 0.0, "margin_cost=None must coerce to 0.0"
        assert pos.shares == 10.0
        assert pos.entry_price == 150.0
    finally:
        db.close()


def test_load_state_handles_position_with_all_nullable_fields_null(tmp_path: Path) -> None:
    """All nullable numeric fields = None must not break the load path."""
    db = TradingDB(path=tmp_path / "test.db")
    try:
        _seed_minimal_portfolio_in_db(db, portfolio="HYBRID")
        db.positions.upsert(
            PositionRow(
                portfolio="HYBRID",
                symbol="MSFT",
                entry_time="2026-04-27T05:38:19+00:00",
                direction="long",
                entry_price=400.0,
                current_price=None,  # nullable
                shares=2.0,
                original_shares=2.0,
                stop_loss=380.0,
                trailing_stop=None,  # nullable
                target=420.0,
                entry_commission=1.0,
                at_breakeven=False,
                signal_quality=None,
                signal_score=None,  # nullable
                atr=None,  # nullable
                highest_price=None,  # nullable
                lowest_price=None,  # nullable
                partial_exit_done=False,
                mae=None,  # nullable
                mfe=None,  # nullable
                trailing_resets=0,
                multiplier=1.0,
                contract_month=None,
                margin_cost=None,  # nullable
                ib_execution=None,
                updated_at="2026-04-27T05:38:19+00:00",
            )
        )

        sm = _build_state_manager(tmp_path, db)
        portfolios = {"HYBRID": Portfolio(name="HYBRID", initial_capital=10000.0)}
        sm.load_state(portfolios, initial_capital=10000.0)

        assert "MSFT" in portfolios["HYBRID"].positions
        pos = portfolios["HYBRID"].positions["MSFT"]
        # Coerced defaults (no NoneType arithmetic anywhere downstream)
        assert pos.margin_cost == 0.0
        assert pos.signal_score == 0.0
        assert pos.atr == 0.0
        assert pos.mae == 0.0
        assert pos.mfe == 0.0
        # current_price=None coerced to entry_price (best estimate at load)
        assert pos.current_price == 400.0
        # highest/lowest also seeded to entry_price
        assert pos.highest_price == 400.0
        assert pos.lowest_price == 400.0
        # trailing_stop=None already handled by existing fallback (line 196-198)
        # ends up = stop_loss
        assert pos.trailing_stop == 380.0
    finally:
        db.close()


def test_load_state_with_real_margin_cost_preserved(tmp_path: Path) -> None:
    """Sanity: a non-None margin_cost (e.g., futures position) survives the load."""
    db = TradingDB(path=tmp_path / "test.db")
    try:
        _seed_minimal_portfolio_in_db(db, portfolio="MAX")
        db.positions.upsert(
            PositionRow(
                portfolio="MAX",
                symbol="MET-FUT",
                entry_time="2026-04-27T05:38:19+00:00",
                direction="long",
                entry_price=2399.5,
                current_price=2350.0,
                shares=1.0,
                original_shares=1.0,
                stop_loss=2300.0,
                trailing_stop=2320.0,
                target=2500.0,
                entry_commission=2.0,
                at_breakeven=False,
                signal_quality="EXCELLENT",
                signal_score=65.0,
                atr=15.0,
                highest_price=2410.0,
                lowest_price=2340.0,
                partial_exit_done=False,
                mae=-0.5,
                mfe=2.0,
                trailing_resets=0,
                multiplier=10.0,
                contract_month="2026-06",
                margin_cost=242.0,  # real margin (futures)
                ib_execution=None,
                updated_at="2026-04-27T05:38:19+00:00",
            )
        )

        sm = _build_state_manager(tmp_path, db)
        portfolios = {"MAX": Portfolio(name="MAX", initial_capital=10000.0)}
        sm.load_state(portfolios, initial_capital=10000.0)

        pos = portfolios["MAX"].positions["MET-FUT"]
        assert pos.margin_cost == 242.0, "Real margin_cost must NOT be coerced"
        assert pos.signal_score == 65.0
        assert pos.atr == 15.0
        assert pos.current_price == 2350.0
    finally:
        db.close()
