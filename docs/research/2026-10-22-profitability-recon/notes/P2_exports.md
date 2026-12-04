# P2_exports — working notes (incremental)

Scripts: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/P2_exports/
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B (DB opened read-only, `?mode=ro`).

## Orientation findings (peek_trades.py, peek_legacy2.py, peek_other.py)
- trades: 892 rows, ids 953..1844 contiguous; sqlite_sequence(trades)=1844 -> ids 1..952 were inserted then deleted at some point.
- entry_ts 2026-04-15T05:37 -> 2026-05-22T17:41; exit_ts 2026-04-15T05:53 -> 2026-05-27T04:10. created_at = DB insert time:
  476 rows at 2026-05-06 17:40:12 (one-shot `scripts/cutover_v4db.py --migrate-trades` backfill, commit 64920a2 2026-05-06), rest live inserts.
- DB totals: gross -3,903.95, fees 4,228.88, net -8,132.83 (matches post-mortem).
- Legacy JSON trades_history = ~100 per portfolio (506 total): state_manager hydrates `portfolio.trades` from DB with
  `trades.get_closed(portfolio=name)` default `limit=100` (src/persistence/trading_db/repositories/trades.py:64) -> truncated recent view, not a superset.
- Partial exits are NOT written to DB trades (exit_pipeline.py ~line 462 comment; backfill also skipped is_partial rows) -> partial-leg P&L missing from DB trades.
- Final-close trade rows carry only the REMAINING shares after a partial.
- Prices/P&L/fees stored in bot "USD" = local price x registry `fallback_fx_rate` (static); entry_pipeline.py:794, exit_pipeline.py:1230.
- Registry FX anomalies (fallback_fx_rate=1.0 for non-USD): .OL NOK (AUTO, ELK, NAS, NHY, VAR), .ST SEK (ABB, SAND), .TW TWD (3),
  .HE/.LS/.AT EUR (NESTE, NOKIA, EDP, BCP, EUROB, ALPHA), FESX-FUT EUR; USD-quoted LSE ETFs at 0.0127 (CSPX.L, IWDA.L, EIMI.L).
- fees: real IB commissions when ib_execution has them, else paper estimate (`_resolve_recorded_commissions`, exit_pipeline.py:55).
- snapshots: realized_pnl/total_trades fields not cumulative (bootstrap row id 1 vs id 6); use equity only.

## Status (end of run)
- All exports written; manifest: recon/notes/02_exports_manifest.md (window reconciliation, effective N, DQ issues, file list).
- Headline: trades table = full-close ledger only (partial legs NOT in it: estimate +1,735.66 gross from position_events, only 14 legs/+196.46 cross-validated, CARVER/HYBRID equity contradicts full amount -> sensitivity only; 1 full close missing: CARVER UNH 04-28 +13.25 net);
  91 trades (7 symbols) booked native NOK/SEK/EUR as USD (28% of net loss); 609 clusters from 892 trades (N_eff ~617-634 by ICC; 461 scan batches).
- git status --porcelain on repo: empty.
