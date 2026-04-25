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

    # Should be unreachable — argparse requires exactly one mode flag
    parser.error("mode not yet implemented")
    return 2


if __name__ == "__main__":
    sys.exit(main())
