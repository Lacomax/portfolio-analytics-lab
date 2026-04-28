"""Regression test for paper_trader_v4.main() wiring TradingDB into PaperTraderV4.

Bug surfaced 2026-04-28: post-V4-DB-cutover, daemons consistently logged
"State loaded from data\\paper_trading_v4.json" instead of
"State loaded from V4-DB". Root cause: main() called
``PaperTraderV4(initial_capital=args.capital)`` without ``trading_db=``,
so ``self._db = None`` and the entire V4-DB integration sat dormant.

Fix introduces ``_open_trading_db()`` helper that opens ``data/trading.db``
when present and returns None otherwise (pre-cutover safe). main() now
calls it for both ``--status`` and the run path.
"""

from __future__ import annotations

from pathlib import Path

from src.persistence.trading_db import TradingDB


def test_open_trading_db_returns_none_when_db_missing(tmp_path: Path, monkeypatch) -> None:
    """Pre-cutover environments without data/trading.db get None (JSON fallback)."""
    import paper_trader_v4

    # Monkeypatch CWD-relative resolution: change working directory so
    # `Path("data/trading.db")` doesn't find the production file.
    monkeypatch.chdir(tmp_path)
    db_path = tmp_path / "data" / "trading.db"
    assert not db_path.exists()

    result = paper_trader_v4._open_trading_db()
    assert result is None


def test_open_trading_db_returns_instance_when_db_exists(tmp_path: Path, monkeypatch) -> None:
    """Post-cutover: returns a TradingDB instance pointing at data/trading.db."""
    import paper_trader_v4

    monkeypatch.chdir(tmp_path)
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    target = data_dir / "trading.db"
    # Seed minimal valid TradingDB at the path
    seed_db = TradingDB(path=target)
    seed_db.cash_events.record(portfolio="HYBRID", delta_cash=10000.0, reason="INITIAL")
    seed_db.close()
    assert target.exists()

    result = paper_trader_v4._open_trading_db()
    try:
        assert result is not None
        assert isinstance(result, TradingDB)
        # Sanity: can read what was seeded
        sums = result.cash_events.sum_by_portfolio()
        assert sums["HYBRID"] == 10000.0
    finally:
        if result is not None:
            result.close()


def test_main_status_path_passes_trading_db_to_paper_trader(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """main() in --status mode constructs PaperTraderV4 with trading_db set.

    Spy on the PaperTraderV4 constructor to confirm trading_db kwarg is
    populated when data/trading.db exists.
    """
    import paper_trader_v4

    monkeypatch.chdir(tmp_path)
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    target = data_dir / "trading.db"
    # Seed a TradingDB so _open_trading_db() returns a real instance
    seed_db = TradingDB(path=target)
    seed_db.cash_events.record(portfolio="HYBRID", delta_cash=10000.0, reason="INITIAL")
    seed_db.close()

    # Spy: replace PaperTraderV4 with a recorder
    captured: dict = {}

    class _SpyTrader:
        def __init__(self, **kwargs):
            captured["kwargs"] = kwargs

        def print_status(self):
            captured["called_print_status"] = True

    monkeypatch.setattr(paper_trader_v4, "PaperTraderV4", _SpyTrader)
    monkeypatch.setattr("sys.argv", ["paper_trader_v4.py", "--status"])

    paper_trader_v4.main()

    assert captured.get("called_print_status") is True
    assert "trading_db" in captured["kwargs"], "main() must pass trading_db kwarg to PaperTraderV4"
    assert captured["kwargs"]["trading_db"] is not None, (
        "trading_db must be a real TradingDB instance, not None"
    )
    assert isinstance(captured["kwargs"]["trading_db"], TradingDB)
    captured["kwargs"]["trading_db"].close()
