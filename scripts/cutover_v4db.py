"""V4-DB cutover script.

Modes:
  --dry-run             Apply cutover to tempfile DB + reconcile. No prod write.
  --apply               Write data/trading.db with seed events + positions + snapshot.
  --verify              Run reconcile on live data/trading.db.
  --migrate-breakers    Read data/state/breakers/*.json -> breaker_events TRIPPED rows.

Run from project root. Greenfield + archive strategy (spec 6.1): does NOT
dual-write -- legacy paper_trading_v4.json is the source; DB becomes the sink
and legacy is archived in a separate script step.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.persistence.trading_db import ReconciliationError, TradingDB
from src.persistence.trading_db.dtos import PositionRow, SnapshotRow

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

_PROD_DB = Path("data/trading.db")


def _position_from_legacy(legacy: dict[str, Any], portfolio: str, now_iso: str) -> PositionRow:
    """Build PositionRow from legacy JSON position dict."""
    return PositionRow(
        portfolio=portfolio,
        symbol=legacy["symbol"],
        entry_time=legacy["entry_time"],
        direction=legacy["direction"],
        entry_price=float(legacy["entry_price"]),
        current_price=float(legacy.get("current_price") or legacy["entry_price"]),
        shares=float(legacy["shares"]),
        original_shares=float(legacy.get("original_shares", legacy["shares"])),
        stop_loss=float(legacy["stop_loss"]),
        trailing_stop=legacy.get("trailing_stop"),
        target=float(legacy["target"]),
        entry_commission=float(legacy.get("entry_commission", 0.0)),
        at_breakeven=bool(legacy.get("at_breakeven", False)),
        signal_quality=legacy.get("signal_quality"),
        signal_score=legacy.get("signal_score"),
        atr=legacy.get("atr"),
        highest_price=legacy.get("highest_price"),
        lowest_price=legacy.get("lowest_price"),
        partial_exit_done=bool(legacy.get("partial_exit_done", False)),
        mae=legacy.get("mae"),
        mfe=legacy.get("mfe"),
        trailing_resets=int(legacy.get("trailing_resets", 0)),
        multiplier=float(legacy.get("multiplier", 1.0)),
        contract_month=legacy.get("contract_month", ""),
        margin_cost=legacy.get("margin_cost"),
        ib_execution=legacy.get("ib_execution"),
        updated_at=now_iso,
    )


def _snapshot_from_legacy(legacy: dict[str, Any], name: str, now_iso: str) -> SnapshotRow:
    """Initial snapshot preserving bootstrap aggregates (spec D6)."""
    unrealized = sum(
        (p.get("current_price", p["entry_price"]) - p["entry_price"]) * p["shares"]
        for p in legacy.get("position_details", [])
    )
    realized = float(legacy.get("total_pnl", 0.0)) - unrealized
    return SnapshotRow(
        id=None,
        portfolio=name,
        ts=now_iso,
        equity=float(legacy["equity"]),
        cash=float(legacy["cash"]),
        realized_pnl=realized,
        unrealized_pnl=unrealized,
        fees_total=float(legacy.get("total_commissions", 0.0)),
        open_positions=int(legacy.get("open_positions", 0)),
        heat_pct=0.0,  # recomputed by paper_trader at next scan
        peak_equity=float(legacy.get("peak_equity", legacy["equity"])),
        drawdown_pct=0.0,
        vix=None,
        consecutive_losses=int(legacy.get("consecutive_losses", 0)),
        cooling_until=legacy.get("cooling_until"),
        total_trades=int(legacy.get("total_trades", 0)),
        wins=int(legacy.get("wins", 0)),
        losses=int(legacy.get("losses", 0)),
        total_commissions=float(legacy.get("total_commissions", 0.0)),
    )


def cutover_one_portfolio(db: TradingDB, name: str, legacy: dict[str, Any]) -> None:
    """Port one portfolio's live state. Must run inside a transaction."""
    now_iso = datetime.now(UTC).isoformat()
    with db.transaction() as txn:
        # (a) Initial capital seed event
        txn.cash_events.record(
            portfolio=name,
            delta_cash=float(legacy["initial_capital"]),
            reason="INITIAL",
            metadata={"cutover": True},
        )

        # (b) Bootstrap event absorbing all historical P&L/fees
        delta = float(legacy["cash"]) - float(legacy["initial_capital"])
        if abs(delta) > 0.01:
            txn.cash_events.record(
                portfolio=name,
                delta_cash=delta,
                reason="BOOTSTRAP",
                metadata={
                    "source": "paper_trading_v4.json",
                    "note": "aggregates all pre-cutover events",
                    "historical_trades": int(legacy.get("total_trades", 0)),
                },
            )

        # (c) Open positions + seed ENTRY events
        for pos in legacy.get("position_details", []):
            pos_row = _position_from_legacy(pos, name, now_iso)
            txn.positions.upsert(pos_row)
            txn.position_events.record(
                portfolio=name,
                symbol=pos["symbol"],
                event_type="ENTRY",
                delta_shares=float(pos["shares"]),
                price=float(pos["entry_price"]),
                metadata={"cutover_bootstrap": True},
            )

        # (d) Initial snapshot
        txn.snapshots.insert(_snapshot_from_legacy(legacy, name, now_iso))


def run_dry_run(source: Path) -> int:
    """Apply cutover to tempfile DB + reconcile. Returns 0 on success."""
    legacy = json.loads(source.read_text())
    with tempfile.TemporaryDirectory(prefix="v4db_dryrun_") as tmp:
        db_path = Path(tmp) / "dryrun.db"
        db = TradingDB(path=db_path)
        try:
            for key, portfolio_data in legacy["portfolios"].items():
                name = portfolio_data.get("name", key.upper())
                cutover_one_portfolio(db, name, portfolio_data)
            drifts = db.reconcile.check_cash_invariant()
            db.reconcile.check_position_invariant()
            logger.info(
                "Dry-run OK. %d portfolios would reconcile. Drifts: %s",
                len(drifts),
                drifts,
            )
            return 0
        except ReconciliationError as exc:
            logger.error("Dry-run FAILED: %s", exc)
            return 1
        finally:
            db.close()
            # Force garbage collection to release SQLite handles before temp dir cleanup
            import gc

            gc.collect()


def run_apply(source: Path, db_path: Path = _PROD_DB) -> int:
    """Write production DB with cutover seed events + positions + snapshot."""
    if db_path.exists():
        existing = TradingDB(path=db_path)
        try:
            sums = existing.cash_events.sum_by_portfolio()
            if sums:
                logger.error(
                    "refuse to --apply: %s already populated (%d portfolios). "
                    "Use --verify to check reconciliation, or remove the DB first.",
                    db_path,
                    len(sums),
                )
                return 1
        finally:
            existing.close()
            # Force garbage collection to release SQLite handles
            import gc

            gc.collect()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db = TradingDB(path=db_path)
    legacy = json.loads(source.read_text())
    try:
        for key, portfolio_data in legacy["portfolios"].items():
            name = portfolio_data.get("name", key.upper())
            cutover_one_portfolio(db, name, portfolio_data)
            logger.info("Cutover applied for %s", name)
        logger.info("Apply OK. DB: %s", db_path)
        return 0
    finally:
        db.close()
        # Force garbage collection to release SQLite handles
        import gc

        gc.collect()


def run_verify(db_path: Path = _PROD_DB) -> int:
    """Run all three reconciliation checks on the live DB."""
    if not db_path.exists():
        logger.error("%s not found. Did you run --apply?", db_path)
        return 1
    db = TradingDB(path=db_path)
    try:
        drifts = db.reconcile.check_cash_invariant()
        db.reconcile.check_position_invariant()
        db.reconcile.check_trade_linkage()
        n = len(drifts) or 0
        logger.info(
            "All %d portfolios reconciled. Drift: 0.00 across cash + positions + trade-linkage.",
            n,
        )
        return 0
    except ReconciliationError as exc:
        logger.error("Verify FAILED: %s", exc)
        return 1
    finally:
        db.close()


def run_migrate_breakers(
    breakers_dir: Path = Path("data/state/breakers"),
    db_path: Path = _PROD_DB,
) -> int:
    """Seed breaker_events from StateStore breakers/*.json files.

    Each file represents a portfolio's breaker state. If tripped_at is set
    and reset_at is None, emit a TRIPPED event.

    Note: the current production breaker files (cb_state.json,
    circuit_breaker_state.json) use a different schema and will be
    skipped by the ``tripped_at`` guard — this is correct. The migration
    is a no-op when no active TRIPPED states exist.
    """
    if not db_path.exists():
        logger.error("%s not found. --apply first.", db_path)
        return 1
    if not breakers_dir.exists():
        logger.info("No breakers directory (%s). Nothing to migrate.", breakers_dir)
        return 0
    db = TradingDB(path=db_path)
    try:
        migrated = 0
        for p in breakers_dir.glob("*.json"):
            try:
                data = json.loads(p.read_text())
            except (json.JSONDecodeError, OSError) as exc:
                logger.warning("Skipping %s: %s", p.name, exc)
                continue
            if not isinstance(data, dict):
                continue
            if data.get("tripped_at") and not data.get("reset_at"):
                portfolio = p.stem.upper()
                try:
                    db.breaker_events.record(
                        portfolio=portfolio,
                        breaker_type=data["breaker_type"],
                        state="TRIPPED",
                        reason=data.get("reason", "cutover migration"),
                        metadata={
                            "source": "StateStore",
                            "tripped_at": data["tripped_at"],
                            "cutover": True,
                        },
                    )
                    migrated += 1
                except (ValueError, KeyError) as exc:
                    logger.warning("Skipping %s: invalid breaker data — %s", p.name, exc)
        logger.info("Migrated %d breaker records.", migrated)
        return 0
    finally:
        db.close()
        import gc

        gc.collect()


def run_migrate_trades(
    source: Path,
    db_path: Path = _PROD_DB,
) -> int:
    """Backfill DB ``trades`` table from JSON shadow ``trades_history``.

    Closes the gap left by v3.135.0 cutover: ``run_apply`` migrates
    positions+cash+snapshot but historical ``trades_history`` was
    never carried over (Bug #202 / PR #44 v3.135.1 added a JSON
    fallback in ``state_manager.load_state`` as a stop-gap). This
    function performs the one-shot bulk migration so DB ``trades`` is
    populated with the canonical 591-trade history.

    Behaviour:
    - Reads ``source`` (e.g. ``data/paper_trading_v4.json``).
    - For each portfolio, iterates ``trades_history``.
    - Skips ``is_partial=True`` rows (DB schema lacks an ``is_partial``
      column; partials would inflate ``aggregate_counters``).
    - Idempotent: queries DB for an existing row matching
      ``(portfolio, symbol, entry_ts, exit_ts)`` and skips on hit.
    - Inserts each missing trade via ``db.trades.insert(TradeRow(...))``.

    Per-trade contract: ``Trade.pnl == pnl_gross`` (memory:
    ``feedback_trade_pnl_contract.md``, recurred 3+ times). ``fees``
    is the sum of entry+exit commissions; ``pnl_net = pnl_gross - fees``.
    """
    from src.persistence.trading_db.dtos import TradeRow as _TradeRow

    if not source.exists():
        logger.error("%s not found.", source)
        return 1
    if not db_path.exists():
        logger.error("%s not found. --apply first.", db_path)
        return 1
    state = json.loads(source.read_text())
    portfolios = state.get("portfolios", {})
    if not portfolios:
        logger.info("No portfolios in %s. Nothing to migrate.", source)
        return 0

    db = TradingDB(path=db_path)
    try:
        # Pre-fetch existing keys once for O(1) idempotent lookup.
        # ``portfolio`` MUST be in the key — multiple paper portfolios can
        # independently hold the same symbol with overlapping timestamps.
        existing_keys: set[tuple[str, str, str, str]] = {
            (tr.portfolio, tr.symbol, tr.entry_ts, tr.exit_ts)
            for tr in db.trades.get_closed(limit=100_000)
        }
        inserted = 0
        skipped_dup = 0
        skipped_partial = 0
        skipped_invalid = 0
        for pf_key, pf_data in portfolios.items():
            portfolio = pf_key.upper()
            history = pf_data.get("trades_history", []) or []
            for t in history:
                if t.get("is_partial", False):
                    skipped_partial += 1
                    continue
                try:
                    entry_ts_raw = t.get("entry_time", "")
                    exit_ts_raw = t.get("exit_time", "")
                    if not entry_ts_raw or not exit_ts_raw:
                        skipped_invalid += 1
                        continue
                    entry_dt = datetime.fromisoformat(entry_ts_raw)
                    exit_dt = datetime.fromisoformat(exit_ts_raw)
                    entry_ts = entry_dt.isoformat()
                    exit_ts = exit_dt.isoformat()
                    duration_h = (exit_dt - entry_dt).total_seconds() / 3600.0
                    symbol = str(t.get("symbol", ""))
                    key = (portfolio, symbol, entry_ts, exit_ts)
                    if key in existing_keys:
                        skipped_dup += 1
                        continue

                    fees = float(t.get("entry_commission", 0.0) or 0.0) + float(
                        t.get("exit_commission", 0.0) or 0.0
                    )
                    pnl_gross = float(t.get("pnl", 0.0) or 0.0)
                    pnl_net = pnl_gross - fees
                    row = _TradeRow(
                        id=None,
                        portfolio=portfolio,
                        symbol=str(t.get("symbol", "")),
                        direction=str(t.get("direction", "")),
                        entry_ts=entry_ts,
                        exit_ts=exit_ts,
                        duration_hours=duration_h,
                        entry_price=float(t.get("entry_price", 0.0) or 0.0),
                        exit_price=float(t.get("exit_price", 0.0) or 0.0),
                        shares=float(t.get("shares", 0.0) or 0.0),
                        pnl_gross=pnl_gross,
                        fees=fees,
                        pnl_net=pnl_net,
                        exit_reason=str(t.get("exit_reason", "")),
                        mae=float(t["mae"]) if t.get("mae") else None,
                        mfe=float(t["mfe"]) if t.get("mfe") else None,
                        signal_score=(float(t["signal_score"]) if t.get("signal_score") else None),
                        signal_quality=(t.get("signal_quality") or None),
                        multiplier=float(t.get("multiplier", 1.0) or 1.0),
                        ib_execution=t.get("ib_execution"),
                        signal_id=None,
                        created_at=None,
                    )
                    trade_id = db.trades.insert(row)
                    # Linkage marker so ``check_trade_linkage`` invariant
                    # passes: the historical cash flow for these trades is
                    # already absorbed in the v3.135.0 cutover BOOTSTRAP
                    # cash_event (delta_cash = current_cash - initial_capital).
                    # A 0-delta EXIT_FILL marker satisfies the linkage
                    # requirement without double-counting cash sums.
                    db.cash_events.record(
                        portfolio=portfolio,
                        delta_cash=0.0,
                        reason="EXIT_FILL",
                        source_table="trades",
                        source_id=trade_id,
                        metadata={
                            "linkage_marker": True,
                            "migrated": True,
                            "note": "historical cash flow already in BOOTSTRAP",
                        },
                    )
                    existing_keys.add(key)  # avoid re-insert on duplicate JSON entries
                    inserted += 1
                except (ValueError, TypeError, KeyError) as exc:
                    logger.warning("Skipping trade in %s: %s", portfolio, exc)
                    skipped_invalid += 1
        logger.info(
            "Migrated %d trades (skipped: %d duplicates, %d partials, %d invalid)",
            inserted,
            skipped_dup,
            skipped_partial,
            skipped_invalid,
        )
        return 0
    finally:
        db.close()
        import gc

        gc.collect()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Legacy paper_trading_v4.json path")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Test cutover in tempfile DB")
    mode.add_argument("--apply", action="store_true", help="Write prod data/trading.db")
    mode.add_argument("--verify", action="store_true", help="Reconcile live prod DB")
    mode.add_argument(
        "--migrate-breakers",
        action="store_true",
        help="Port StateStore data/state/breakers/*.json -> breaker_events",
    )
    mode.add_argument(
        "--migrate-trades",
        action="store_true",
        help="Backfill DB trades table from JSON shadow trades_history (idempotent)",
    )
    args = parser.parse_args(argv)

    if args.dry_run:
        if not args.source:
            parser.error("--dry-run requires --source")
        return run_dry_run(args.source)

    if args.apply:
        if not args.source:
            parser.error("--apply requires --source")
        return run_apply(args.source)

    if args.verify:
        return run_verify()

    if args.migrate_breakers:
        return run_migrate_breakers()

    if args.migrate_trades:
        if not args.source:
            parser.error("--migrate-trades requires --source")
        return run_migrate_trades(args.source)

    # Should be unreachable — argparse requires exactly one mode flag
    parser.error("mode not yet implemented")
    return 2


if __name__ == "__main__":
    sys.exit(main())
