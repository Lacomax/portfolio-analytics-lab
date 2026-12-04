# 02 — DB exports manifest (P2_exports)

All exports are in `C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/data/exports/`.
They were built from the read-only snapshot `data/trading.db`, opened with `?mode=ro`, plus `paper_trading_v4.json` and `v4_decisions.jsonl`.
Scripts are in `.../recon/work/P2_exports/`. Each was run as `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>` (with `PYTHONIOENCODING=utf-8` for decisions), and its log sits next to it as `<script>.log`.

| Script | Produces |
|---|---|
| `export_trades.py` (helpers in `p2_common.py`) | `trades.parquet` |
| `reconcile_window.py` | `trades_legacy.parquet`, `partial_legs.parquet`, window reconciliation |
| `export_signals.py` | `signals.parquet` |
| `export_decisions.py` | `decisions_counts.parquet`, `decisions_counts_by_pattern.parquet`, `decisions_reason_map.parquet`, `decisions_skip_daily.parquet`, `decisions_events.parquet` |
| `export_snapshots.py` | `equity_5min.parquet`, `equity_daily.parquet`, `equity_trades_daily.parquet` |
| `postfix.py` (run last) | adds `validation`/suspect flags to `partial_legs.parquet`, `n_entries_from_trades` to `decisions_skip_daily.parquet`, and aligns `trades_legacy.parquet` to the trades schema |
| `quick_checks.py`, `check_entry_shares.py`, `verify_claims.py` | data-quality checks (logs or stdout only) |
| `list_exports.py` | the file list in section 6 |

Nothing was sampled or truncated. Every table was exported in full, except `decisions`, which was aggregated in SQL as the task required; the raw SKIP rows were never loaded.

---

## 1. Read this first: four facts that change downstream numbers

1. **The `trades` table is the full-close ledger only. Partial-exit legs are missing, and the size of what's missing is uncertain.**
   - Partial exits are never written to DB `trades` (see the comment in `exit_pipeline.py` near line 462). The 2026-05-06 backfill also skipped `is_partial` rows.
   - The final-close row records only the *remaining* shares.
   - `partial_legs.parquet` rebuilds 157 partial legs from `position_events` (event_type=PARTIAL_EXIT, 2026-04-28 to 05-27):
     - Estimated gross P&L is **+1,735.66 USD**: CARVER 522.93, HYBRID 505.91, MAX 114.17, SMART 592.65, CON 0.
     - Partial-exit commissions are not included in that figure.
   - **This is an estimate, not a validated figure.** `postfix.py` writes a `validation` column (see `postfix.log`):
     - `decision_match`: 14 legs, +196.46. These are the only legs confirmed independently: they match the DB `PARTIAL_EXIT` decisions to the cent, and those decisions exist only from 05-21.
     - `unvalidated`: 141 legs, +1,539.20.
     - `manual_reconcile`: 2 legs (NUAI and MTN; no parent price, so 0).
   - The share identity (`ENTRY event shares = trade.shares + partial shares`, 150/150) **holds by construction**. `_save_state_to_db` emits PARTIAL_EXIT on *any* share decrease between saves, so the identity does not prove that a leg was a real profit-taking exit; it could also be an IB or reconcile adjustment or lot handling.
   - 6 legs are suspect, together +77.01 (`suspect_lot_or_reconcile`): five on TSE `.T` stocks with lot size 100 but 50-share legs, plus one with a RECONCILE_CLOSE parent.
   - 22 legs (+396.47) are on symbols whose FX is mis-labelled.
   - Adding the full estimate makes the equity reconciliation (1.2) **worse** for CARVER and HYBRID; it improves only MAX and SMART.
   - Other gaps exist as well:
     - 13 trades show `ENTRY shares ≈ 2 × trade.shares` with no partial event (ABBV, CTEV, F, NUAI, BBAI, MET-FUT, …; `check_entry_shares.log`).
     - Partials before 2026-04-28 are not observable. At the 04-28 bootstrap, the snapshot `total_trades` exceeds the DB full-close count by 11 for HYBRID, 31 for SMART, 26 for CARVER, 1 for MAX and 0 for CON. Those are the portfolios that take partials.
     - The cutover docstring cites a "591-trade history", but 476 rows were inserted. This is consistent with about 115 skipped partial legs, but it cannot be verified.
   - **Conclusion:** −8,132.83 net is the **full-close ledger only**. Partial-leg P&L is probably positive, of the order of +1.7K gross before partial commissions, but it is unverified. **Do not add it to the ledger.** Report edge on full closes, and treat partial legs as a sensitivity.
2. **Snapshot equity disagrees with the trade ledger**, and partials do not fully explain the gap. At 05-27 (`reconcile_window.log`, "end-of-window"):

   | Portfolio | equity − 10k | DB full-close net | partial est. | open unrealized | residual |
   |---|---|---|---|---|---|
   | CONSERVATIVE | −1,399.64 | −1,416.35 | 0 | +66.64 | −49.93 (= open-position entry fees: reconciles exactly) |
   | MAX | −1,618.41 | −1,719.29 | +114.17 | 0 | −13.29 (≈ partial-exit commissions) |
   | CARVER | −518.19 | −509.80 | +522.93 | 0 | **−531.32** |
   | HYBRID | −2,481.99 | −2,370.67 | +505.91 | +21.38 | **−638.61** |
   | SMART | −1,252.34 | −2,116.71 | +592.65 | +21.75 | **+249.98** |

   - Total equity-based P&L is −7,270.57, versus −8,132.83 in DB trades.
   - Known non-trade artifacts: entry-time cash debits larger than the position's notional on 7267.T (TSE, lot 100).
     - CARVER, 2026-05-21 00:31: equity −613 in one snapshot. The cash_event RECONCILE was −1,527 for a ~$913 position.
     - HYBRID, 2026-05-14 03:32: equity −428. The cash_event was −1,281 for ~$853.
     - See `quick_checks.log`.
   - CARVER and HYBRID equity also started at the 04-28 bootstrap above their trade-ledger level: CARVER equity 10,962.60 vs 10,000 + 644.92 DB net.
   - **Use `equity_*` for drawdown and curve shape. Use `trades` plus `partial_legs` for per-trade edge. Do not expect them to tie out.**
3. **FX: prices, P&L and fees are the bot's "USD" values after a *static* registry rate** (`entry_pipeline.py:794`, `exit_pipeline.py:1230`).
   - The rate is measured in the data: `fx_observed = entry_price / nearest prior signals.price` gives a median of 1.0800 for EUR at 1.08, 0.6500 for AUD, 0.0127 for GBp and 0.0067 for JPY. This also confirms that `signals.price` is in **local currency**.
   - Some registry rows are wrong. **91 trades** (7 symbols) were booked in native currency labelled as USD (`fx_issue = native_ccy_booked_as_usd`; `fx_observed` = 1.0 confirms it):
     - NOK at fx 1.0: AUTO.OL 21, VAR.OL 6.
     - SEK at fx 1.0: ABB.ST 3.
     - EUR at fx 1.0: NESTE.HE 27, NOKIA.HE 15, EDP.LS 10, EUROB.AT 9.
   - Those 91 rows carry gross −1,383.95, fees 907.52 and net −2,291.46, i.e. **28% of total net loss and 21% of fees**.
   - Returns as a percentage of notional (`ret_*_pct`) are FX-free and usable. The USD magnitudes are not:
     - NOK and SEK amounts are about 10× too large in USD terms.
     - EUR amounts are about 8% too small.
     - The share counts the bot "bought" are about 10× too small for NOK/SEK, and per-share fee and minimum-commission logic acts on the wrong scale.
   - `notional_usd_true` is NaN on these rows, pending historical FX from P1.
   - Registry rows that are wrong but had no trades: CSPX.L, IWDA.L and EIMI.L (USD-quoted, scaled by the pence rate 0.0127); 2337/2409/3481.TW (TWD at 1.0); ELK, NAS and NHY.OL; SAND.ST.
     - SAND.ST was an open HYBRID position at shutdown, ENTRY "long @ $387.60", which is SEK.
     - FESX-FUT is EUR at 1.0.
   - The other 355 non-USD trades use a constant rate, with no live FX: `fx_issue = static_fx_converted`.
   - I could not diff the registry history (`git log -p` / `git show` failed with "mmap failed"). Instead, the observed FX ratio confirms that the rates in force during trading equal HEAD's for every currency group with signals.
4. **Fees are a mix of real and estimated values** (`_resolve_recorded_commissions`, `exit_pipeline.py:55`):

   | `fee_basis` | trades | fees |
   |---|---|---|
   | `ib_real_both` | 136 | $574 |
   | `ib_real_entry_paper_exit` | 26 | $71 |
   | `paper_estimate` | 730 | $3,583 |

   - Median fees are about 23–24 bps of notional in every group.
   - The commission model changed mid-window: the european_stocks tier was added 2026-04-29 (8b49cc7). v3.141.0 later tightened the fee gates.

## 2. Trade window reconciliation (task item 2)

- **DB `trades` covers the full post-mortem window.** `entry_ts` runs 2026-04-15T05:37 to 2026-05-22T17:41 and `exit_ts` runs 2026-04-15T05:53 to 2026-05-27T04:10.
  - Totals: 892 trades, gross −3,903.95, fees 4,228.88, net −8,132.83, matching the post-mortem exactly.
  - `created_at` is the **insert** time, not the trade time:
    - 476 rows were inserted 2026-05-06 17:40:12–17:40:29 UTC by `scripts/cutover_v4db.py --migrate-trades` (commit 64920a2). They cover entries 04-15 to 05-06T14:33.
    - 416 rows are live inserts (entries 05-01 to 05-22).
  - Trade ids run 953–1844 contiguously, while `sqlite_sequence` is 1844, so ids 1–952 were inserted and then deleted at some point. No `cash_events` reference `source_id < 953`.
- **Legacy JSON `trades_history`** holds 506 rows, about 100 per portfolio, entries 2026-04-24 to 05-26.
  - It is a *truncated recent view*: at startup `state_manager` hydrates trades with `trades.get_closed(portfolio=…)`, whose default is `limit=100`.
  - The JSON stats (`total_trades`, wins, losses) and the snapshot `total_trades` are therefore capped at about 100 after a restart.
  - Matching on (portfolio, symbol, entry_ts, exit_ts):
    - 504/504 non-partial rows match **exactly**, with identical pnl, fees, exit_reason and shares.
    - There are 0 duplicates, and 0 DB rows inside each portfolio's JSON coverage window are missing from the JSON.
  - **The only JSON rows missing from the DB are 2 partial legs.** Both are IFX.DE PARTIAL_PROFIT on 2026-05-27, HYBRID 6 sh and SMART 9 sh: gross +71.44, fees 19.41, net +52.03. Their parent positions were still open at shutdown, so there is no DB parent trade. They are exported to `trades_legacy.parquet`, reindexed to the exact `trades.parquet` schema (113 columns; columns not applicable to legacy rows, such as `cluster_id` and `fx_observed`, are NA). Six legacy columns are added: `is_partial`, `position_id`, `legacy_match_status`, `entry_commission_json`, `exit_commission_json` and `parent_db_trade_id`, for 119 columns in total. `created_batch` is set to `legacy_json_only`.
  - `paper_trading_v4.json` therefore adds **no missing full trades**. The DB is the superset for full closes.
- **Pre-DB gap: there are no signals, decisions or snapshots before 2026-04-28 16:19–17:22.**
  - 324 of 892 trades (36%) entered before the first logged signal. For these, `in_db_signal_window = False`, and signal/decision context is unavailable.
  - Bootstrap snapshot vs DB trades closed before 04-28 16:19:

    | Portfolio | snapshot `total_trades` | DB trades |
    |---|---|---|
    | CON | 39 | 39 |
    | HYB | 58 | 47 |
    | SMT | 127 | 96 |
    | CVR | 94 | 68 |
    | MAX | 45 | 44 |

    The differences fit missing partial legs (see 1.1). No missing *full* closes are evident: CON, which takes no partials, matches exactly.
- **Decisions vs trades:**
  - **EXIT**: 599 decisions. 598 map 1:1 to DB trades (±5 s), and every DB trade with `exit_ts` ≥ 04-28 17:17 has an EXIT decision.
  - **One full close is missing from `trades`**: CARVER UNH, TARGET, exit 2026-04-28T17:17:21 (the very first decision row), gross +15.09, net +13.25. An EXIT decision, a `position_events` FULL_EXIT (−2 sh) and a cash RECONCILE (+734.07) all exist, but there is no trades row (`verify_claims.py`). This is the only gap detectable from 04-28 17:17 on. Full closes before that cannot be cross-checked against decisions.
  - **ENTRY**: 404 decisions, but they are persisted only from **2026-05-06T04:48**. The "ENTER"→"ENTRY" fix landed 2026-05-07 (53b2baf). ENTRY detail (stop/target/rr) is joined onto 385 trades as `entrydec_*`.
  - **PARTIAL_EXIT**: 17 decisions, persisted only from **2026-05-21** (v3.140.11, 6790a72). Use `partial_legs.parquet` instead.
- **`v4_decisions.jsonl`** is a rotated log covering only 2026-05-22T13:52 to 05-27T12:04: 46,600 rows (46,521 SKIP, 38 ENTRY, 31 EXIT, 10 PARTIAL_EXIT).
  - The DB in the same window has 45,703 rows (37 ENTRY, 31 EXIT, 10 PARTIAL_EXIT).
  - Only 25 non-SKIP rows match on exact (ts, type, portfolio, symbol), because the JSONL and DB timestamps are written microseconds apart. The type counts agree except for one extra ENTRY in the JSONL.
  - It adds nothing the DB lacks.

## 3. Effective N (task item 1)

- Clustering rule: same symbol + direction, entered within 30 min of the cluster's **first** entry (anchor-based; a different portfolio is required implicitly).
- Result: **892 trades form 609 clusters**, or 1.46 trades per cluster.
  - Size distribution: 1: 417, 2: 121, 3: 55, 4: 12, 5: 4.
  - No cluster contains the same portfolio twice.
- Sensitivity to the window: 5 min gives 657 clusters, 15 min 635, 60 min 586 and 240 min 516.
  - Distinct (symbol, direction, UTC entry date) gives 483.
- Return correlation within a cluster is very high:
  - ICC(`ret_net_pct`) = 0.877, design effect 1.41, **N_eff ≈ 634**.
  - ICC(`pnl_net`) = 0.961, N_eff ≈ 617.
- Same-scan batches add cross-symbol dependence on top of this. Chaining entries of any symbol with gaps ≤ 120 s (span ≤ 10 min) gives **461 scan batches**; one example is the EU batch of 2026-05-26 08:34.
- Recommendation: use about 600 clusters for cluster-bootstrap CIs. For regime-level conclusions, treat N as closer to 460–480.
- Per portfolio, every trade is its own cluster, so within-portfolio N equals the trade count (CON 133, HYB 194, SMT 232, CVR 179, MAX 154). Within a portfolio, trades are still dependent through time and regime.

## 4. Column notes

**`trades.parquet`** (one row per DB full close)
- Contains all raw DB columns, plus:
  - **Exit reason**:
    - `exit_reason_norm` strips the `ExitReason.` prefix and collapses `FRIDAY_CLOSE (…)`, `EOD_CLOSE (…)` and `TIME_EXIT (crypto >96h)` to their base label.
    - `exit_reason_detail` holds the text in the parentheses.
    - `calendar_region` (EU/US/UK/AU/NO/SE/JP) applies to FRIDAY_CLOSE and EOD_CLOSE only.
    - `exit_reason_had_enum_prefix` records whether the prefix was present.
  - **Symbol metadata** comes from `src.core.symbol_registry` / `AssetClass` at HEAD: `asset_class`, `market_group`, `region`, `reg_currency` (IB trading currency), `quote_ccy` (currency of the raw price; GBp = pence), `market_hours`, `timeframe_reg`, `fx_registry`, `fx_issue`, `exchange_tz`.
  - **Times**:
    - `entry_ts_utc` and `exit_ts_utc` are UTC datetimes.
    - `entry_local_iso`, `entry_hour_local` and `entry_weekday_local` use the exchange timezone mapped from the registry `market_hours`. Futures and CFDs use the bot's convention: CME, CBOT_GRAIN and Forex map to America/New_York, and EU, NO and SE map to Europe/Paris. The same columns exist for exit.
    - `entry_hour_utc`, `entry_weekday_utc` (0 = Monday), `entry_date_utc`, `holding_hours`, `overnight_hold_local`.
  - **Notional**:
    - `notional_recorded` = entry_price × shares × multiplier, on the bot's USD-labelled basis. For futures this is full contract notional.
    - `notional_local` is the same value in quote currency.
    - `notional_usd_true` is NaN where the FX is known to be wrong.
  - **Returns and fees**: `ret_gross_pct` and `ret_net_pct` are relative to `notional_recorded`; also `fees_bps_of_notional` and `is_win_net`.
  - **`ib_*`**: parsed `ib_execution` fields (fill_price, entry_paper_price, fill_shares, commission, the three order ids, current_stop, status, exit_fill_price, exit_paper_price, exit_commission, exit_reason).
    - Slippage: `ib_entry_slip_bps_adverse` (n = 162, median +4.9 bps, mean +15.9) and `ib_exit_slip_bps_adverse` (n = 136, median +4.0, mean +12.9). These are in bot-USD, after static FX.
    - Also `fee_entry_real`, `fee_exit_real`, `fee_basis`, `ib_status_inconsistent`, and `ib_execution_raw`.
  - **Signal and decision linkage**:
    - `fx_observed`: entry_price ÷ the nearest prior `signals.price` within 30 min.
    - `entrydec_*`: the joined ENTRY decision.
    - `initial_risk_usd` and `r_multiple_gross`: only where the ENTRY decision's shares equal the trade's shares.
    - `had_partial_exit` and `partial_exit_sources`.
  - **Grouping and provenance**: `cluster_id`, `cluster_size`, `cluster_n_portfolios`, `scan_batch_id`, `created_batch` (backfill_2026-05-06 or live_insert), `in_db_signal_window`, `mae_0filled`, `mfe_0filled`.

**`signals.parquet`**
- Holds all 761,564 rows, 2026-04-28T17:22 to 2026-05-27T04:47, covering **344 symbols**.
- `score` is −100 to 100.
- `direction` takes STRONG_LONG, LONG, NEUTRAL, SHORT or STRONG_SHORT. The labels follow the ±15/±40 thresholds; 1 row has score 40.0 labelled LONG.
- `price`, `stop_loss` and `target` are in **local quote currency**. The bot converts at entry.
- `components` JSON is parsed into `c_*` columns: efficiency_ratio, atr, shares, regime_ok, sector_regime_ok, momentum_ok, momentum_bars_count, volume_mult (90% non-null), the per-portfolio `*_ok` flags, portfolio_flags, signal_price (96% non-null). There is also `ts_utc`, plus `asset_class`, `market_group`, `quote_ccy`, `fx_registry` and `timeframe_reg`.
- `status` is always 'new'. `notes`, `trade_result` and `signal_id` are always NULL, so there is no signal↔trade linkage key; join on symbol and time.
- `recommendation` = ENTER **only** when direction is STRONG_LONG. STRONG_SHORT is always AVOID, yet 80 short trades exist. `recommendation` is therefore *not* the entry decision.
- The scan cadence is a median of 74 rows per symbol per day. There are 20 gaps longer than 60 min, mostly weekends; the largest is 05-09 to 05-11 (44 h).

**Decisions** (aggregated)
- `decisions_counts.parquet` has (a) portfolio × type × subtype × `reason_category`, giving 247 rows.
  - `decisions_counts_by_pattern.parquet` is the finer `reason_pattern` level, with numbers and symbols masked.
  - `decisions_reason_map.parquet` maps the 9,933 raw reasons to 180 patterns and 69 categories.
  - `subtype` is NULL on every row.
  - The category is the first two ":"-separated parts after removing parentheses and masking numbers. One known quirk: "MAX: R:R …" becomes "MAX: R".
- `decisions_skip_daily.parquet` is (b): one row per (date_utc, portfolio, symbol), 31,787 rows, with `n_skips`, `n_skip_categories`, `dominant_skip_category`, `dominant_share`, `n_entries_decisions` and `n_entries_from_trades`, and that day's `signals` aggregates (`sig_score_max`, `sig_score_min`, `sig_abs_score_max`, `sig_n_enter`, `sig_n_exc_good`).
  - **`decisions.signal_score` is NULL on all 3,647,641 SKIP rows** (and on 400 of 404 ENTRY rows). The task's "max signal_score among SKIPs" is therefore taken from `signals` per (UTC date, symbol), which is portfolio-agnostic. `max_signal_score_skip_db` is left as NA.
  - `n_entries_decisions` is 0 before 2026-05-06T04:48, because ENTRY decisions were not persisted until then. Use `n_entries_from_trades`, which counts DB trades plus positions still open at shutdown by UTC entry date; it is non-zero on 554 rows (`postfix.py`).
- `decisions_events.parquet` is (c): the 1,020 full ENTRY, EXIT and PARTIAL_EXIT rows, with `details` parsed into `d_*` columns.
- SKIP mix across all portfolios:

  | Category | SKIPs |
  |---|---|
  | Circuit breaker: Portfolio heat | 894K |
  | Daily loss limit | 696K |
  | Insufficient cash | 578K |
  | High correlation | 514K |
  | Market closed | 211K |
  | Sector: SHORT blocked | 174K |
  | Quality FAIR below GOOD | 142K |

  CARVER's SKIPs are 64% "Portfolio heat". In HYBRID, MAX, SMART and CON, "Daily loss limit" makes up 17–30%.

**Equity**
- `equity_5min.parquet` holds the last snapshot in each 5-min bin per portfolio, including IB_LIVE.
  - Bins without a snapshot are NaN in the raw columns; `equity_ffill` and `has_snapshot` are provided.
  - About 66% of bins are populated for paper and 40% for IB_LIVE; the gaps are weekends and outages.
- `equity_daily.parquet` holds per-UTC-day open, close, min, max and count, plus `fees_total_close` and `ret_close_to_close`.
- `equity_minus_baseline` is equity − 10,000 for paper. For IB_LIVE it is equity − the first raw IB_LIVE snapshot (12,656.02 at 2026-05-15T09:06:13Z), and both files use that same baseline.
  - IB_LIVE is the broker account NLV (about 12.2–12.8K). It starts **2026-05-15**, has its own cadence, and is **not comparable** to the $10K paper series.
- `equity_trades_daily.parquet` is a daily cumulative full-close `pnl_net` per portfolio from 2026-04-15, built from trades and excluding partial legs. This is the only curve covering 04-15 to 04-28.
- The snapshot fields `realized_pnl`, `total_trades`, `wins` and `losses` are not cumulative (they reset to 0 after the bootstrap row), and `total_trades` is capped at about 100. Use `equity` only.

## 5. Other data-quality issues

- **Exit-label inconsistency:**
  - The `ExitReason.` prefix appears only on **live inserts**, for STOP_LOSS 62, TARGET 61, TRAILING_STOP 163 and TIME_EXIT 5. On the backfill rows it appears only on 2 `TIME_EXIT (crypto >96h)`.
  - Cause: `str(trade.exit_reason)` on an Enum in `state_manager.persist_trade`.
  - Normalized counts: TRAILING_STOP 345, FRIDAY_CLOSE 173, STOP_LOSS 147, TARGET 99, EOD_CLOSE 82, TIME_EXIT 29, RECONCILE_CLOSE 11, ROLL 4, MANUAL_TELEGRAM 2.
- **MAE/MFE are NULL when they are 0.0**, because both the persist and backfill paths use `x or None`. 195 MAE and 132 MFE values are NULL; the `*_0filled` columns treat them as 0.
- **IB status is inconsistent on closed trades**:
  - `ib_status` is OPEN on 16 rows and PENDING_EXIT on 10. For these the IB leg was never confirmed closed, so their fee and fill fields are partly paper values.
  - 15 rows are FAILED, and some carry `error` or `partial_exits` keys.
- **No impossible values** in trades: 0 rows with holding ≤ 0, shares ≤ 0 or price ≤ 0.
  - `pnl_net = pnl_gross − fees` holds exactly.
  - `pnl_gross` recomputes from prices × shares × multiplier for all 892 rows (|diff| ≤ $0.05).
  - `duration_hours` matches the timestamps.
  - There are no duplicate keys and no overlapping holds within the same portfolio and symbol.
- **Futures notional is large relative to $10K.** For example, ZC-FUT is about $23.5K per contract at multiplier 50. `ret_*_pct` on futures is relative to full notional, not margin.
- **Timezones:** every `ts` in decisions and snapshots, every `timestamp` in signals, and every trades `entry_ts`/`exit_ts` ends in `+00:00`. Zero exceptions were found by SQL `NOT LIKE '%+00:00'`. `created_at` is naive UTC text, and the date keys in `decisions_skip_daily` are UTC dates. The DB stores no local time; the local-exchange fields are derived in this export.
- **Repo-import hygiene:** the scripts imported only `src.core.symbol_registry` and `src.core.asset_class`, under `python -B`.

## 6. File list: rows and columns (generated by `list_exports.py` after `postfix.py`)

### decisions_counts.parquet
- rows: 247; columns: 8; size: 0.0 MB
- columns: `portfolio`, `type`, `subtype`, `reason_category`, `n`, `n_raw_reasons`, `first_ts`, `last_ts`

### decisions_counts_by_pattern.parquet
- rows: 773; columns: 6; size: 0.0 MB
- columns: `portfolio`, `type`, `subtype`, `reason_category`, `reason_pattern`, `n`

### decisions_events.parquet
- rows: 1,020; columns: 27; size: 0.2 MB
- columns: `id`, `ts`, `portfolio`, `symbol`, `type`, `subtype`, `reason`, `details`, `signal_score`, `signal_quality`, `threshold_value`, `actual_value`, `d_price`, `d_pnl`, `d_pnl_pct`, `d_net_pnl`, `d_commission`, `d_hold_time`, `d_shares`, `d_stop_loss`, `d_target`, `d_score`, `d_quality`, `d_rr_ratio`, `d_shares_closed`, `d_shares_remaining`, `ts_utc`

### decisions_reason_map.parquet
- rows: 9,933; columns: 3; size: 0.1 MB
- columns: `reason`, `reason_pattern`, `reason_category`

### decisions_skip_daily.parquet
- rows: 31,787; columns: 17; size: 0.4 MB
- columns: `date_utc`, `portfolio`, `symbol`, `n_skips`, `n_skip_categories`, `dominant_skip_category`, `dominant_n`, `dominant_share`, `sig_n`, `sig_score_max`, `sig_score_min`, `sig_abs_score_max`, `sig_n_enter`, `sig_n_exc_good`, `n_entries_decisions`, `max_signal_score_skip_db`, `n_entries_from_trades`

### equity_5min.parquet
- rows: 45,002; columns: 17; size: 0.8 MB
- columns: `bin_start_utc`, `equity`, `cash`, `unrealized_pnl`, `fees_total`, `open_positions`, `heat_pct`, `peak_equity`, `drawdown_pct`, `vix`, `n_snapshots`, `has_snapshot`, `equity_ffill`, `portfolio`, `ib_baseline`, `equity_minus_baseline`, `daily_ret_note`

### equity_daily.parquet
- rows: 163; columns: 12; size: 0.0 MB
- columns: `date_utc`, `equity_open`, `equity_close`, `equity_min`, `equity_max`, `n_snapshots`, `fees_total_close`, `open_positions_close`, `portfolio`, `ib_baseline`, `equity_minus_baseline`, `ret_close_to_close`

### equity_trades_daily.parquet
- rows: 215; columns: 9; size: 0.0 MB
- columns: `date_utc`, `pnl_gross`, `fees`, `pnl_net`, `n_trades_closed`, `cum_pnl_net`, `cum_pnl_gross`, `equity_trades_only`, `portfolio`

### partial_legs.parquet
- rows: 157; columns: 26; size: 0.0 MB
- columns: `id`, `ts`, `portfolio`, `symbol`, `delta_shares`, `price`, `metadata`, `ts_utc`, `parent`, `parent_src`, `parent_entry_price`, `direction`, `multiplier`, `shares_closed`, `est_pnl_gross`, `est_notional`, `manual_reconcile_note`, `dec_pnl`, `dec_shares_closed`, `dec_price`, `asset_class`, `fx_issue`, `lot_size`, `parent_exit_reason`, `validation`, `suspect_lot_or_reconcile`

### signals.parquet
- rows: 761,564; columns: 34; size: 13.0 MB
- columns: `id`, `symbol`, `timestamp`, `score`, `direction`, `confidence`, `entry_quality`, `price`, `stop_loss`, `target`, `risk_reward`, `recommendation`, `created_at`, `c_efficiency_ratio`, `c_atr`, `c_shares`, `c_regime_ok`, `c_sector_regime_ok`, `c_momentum_ok`, `c_momentum_bars_count`, `c_volume_mult`, `c_con_ok`, `c_hybrid_ok`, `c_smart_ok`, `c_carver_ok`, `c_max_ok`, `c_portfolio_flags`, `c_signal_price`, `ts_utc`, `asset_class`, `market_group`, `quote_ccy`, `fx_registry`, `timeframe_reg`

### trades.parquet
- rows: 892; columns: 113; size: 0.4 MB
- columns: `id`, `portfolio`, `symbol`, `direction`, `entry_ts`, `exit_ts`, `duration_hours`, `entry_price`, `exit_price`, `shares`, `pnl_gross`, `fees`, `pnl_net`, `exit_reason`, `mae`, `mfe`, `signal_score`, `signal_quality`, `multiplier`, `signal_id`, `created_at`, `exit_reason_norm`, `exit_reason_detail`, `calendar_region`, `exit_reason_had_enum_prefix`, `in_registry`, `asset_class`, `market_group`, `region`, `reg_type`, `reg_currency`, `market_hours`, `timeframe_reg`, `exchange_suffix`, `reg_multiplier`, `fx_registry`, `quote_ccy`, `fx_issue`, `exchange_tz`, `entry_ts_utc`, `exit_ts_utc`, `holding_hours`, `duration_mismatch_h`, `entry_hour_utc`, `entry_weekday_utc`, `entry_date_utc`, `exit_hour_utc`, `exit_weekday_utc`, `entry_local_iso`, `entry_hour_local`, `entry_weekday_local`, `exit_local_iso`, `exit_hour_local`, `exit_weekday_local`, `overnight_hold_local`, `notional_recorded`, `notional_local`, `notional_usd_true`, `notional_usd_true_note`, `ret_gross_pct`, `ret_net_pct`, `fees_bps_of_notional`, `is_win_net`, `ib_fill_price`, `ib_entry_paper_price`, `ib_fill_shares`, `ib_commission`, `ib_parent_order_id`, `ib_stop_order_id`, `ib_target_order_id`, `ib_current_stop`, `ib_status`, `ib_exit_fill_price`, `ib_exit_paper_price`, `ib_exit_commission`, `ib_exit_reason`, `ib_extra_keys`, `ib_present`, `ib_entry_slip_bps_adverse`, `ib_exit_slip_bps_adverse`, `fee_entry_real`, `fee_exit_real`, `fee_basis`, `ib_status_inconsistent`, `source`, `created_batch`, `mae_0filled`, `mfe_0filled`, `in_db_signal_window`, `sig_price_prior`, `sig_ts_prior`, `sig_lag_min`, `fx_observed`, `entrydec_id`, `entrydec_ts`, `entrydec_price`, `entrydec_shares`, `entrydec_stop_loss`, `entrydec_target`, `entrydec_score`, `entrydec_quality`, `entrydec_commission`, `entrydec_rr_ratio`, `initial_risk_usd`, `r_multiple_gross`, `had_partial_exit`, `partial_exit_sources`, `cluster_id`, `cluster_size`, `cluster_n_portfolios`, `cluster_dup_portfolio`, `scan_batch_id`, `ib_execution_raw`

### trades_legacy.parquet
- rows: 2; columns: 119; size: 0.1 MB
- columns: `id`, `portfolio`, `symbol`, `direction`, `entry_ts`, `exit_ts`, `duration_hours`, `entry_price`, `exit_price`, `shares`, `pnl_gross`, `fees`, `pnl_net`, `exit_reason`, `mae`, `mfe`, `signal_score`, `signal_quality`, `multiplier`, `signal_id`, `created_at`, `exit_reason_norm`, `exit_reason_detail`, `calendar_region`, `exit_reason_had_enum_prefix`, `in_registry`, `asset_class`, `market_group`, `region`, `reg_type`, `reg_currency`, `market_hours`, `timeframe_reg`, `exchange_suffix`, `reg_multiplier`, `fx_registry`, `quote_ccy`, `fx_issue`, `exchange_tz`, `entry_ts_utc`, `exit_ts_utc`, `holding_hours`, `duration_mismatch_h`, `entry_hour_utc`, `entry_weekday_utc`, `entry_date_utc`, `exit_hour_utc`, `exit_weekday_utc`, `entry_local_iso`, `entry_hour_local`, `entry_weekday_local`, `exit_local_iso`, `exit_hour_local`, `exit_weekday_local`, `overnight_hold_local`, `notional_recorded`, `notional_local`, `notional_usd_true`, `notional_usd_true_note`, `ret_gross_pct`, `ret_net_pct`, `fees_bps_of_notional`, `is_win_net`, `ib_fill_price`, `ib_entry_paper_price`, `ib_fill_shares`, `ib_commission`, `ib_parent_order_id`, `ib_stop_order_id`, `ib_target_order_id`, `ib_current_stop`, `ib_status`, `ib_exit_fill_price`, `ib_exit_paper_price`, `ib_exit_commission`, `ib_exit_reason`, `ib_extra_keys`, `ib_present`, `ib_entry_slip_bps_adverse`, `ib_exit_slip_bps_adverse`, `fee_entry_real`, `fee_exit_real`, `fee_basis`, `ib_status_inconsistent`, `source`, `created_batch`, `mae_0filled`, `mfe_0filled`, `in_db_signal_window`, `sig_price_prior`, `sig_ts_prior`, `sig_lag_min`, `fx_observed`, `entrydec_id`, `entrydec_ts`, `entrydec_price`, `entrydec_shares`, `entrydec_stop_loss`, `entrydec_target`, `entrydec_score`, `entrydec_quality`, `entrydec_commission`, `entrydec_rr_ratio`, `initial_risk_usd`, `r_multiple_gross`, `had_partial_exit`, `partial_exit_sources`, `cluster_id`, `cluster_size`, `cluster_n_portfolios`, `cluster_dup_portfolio`, `scan_batch_id`, `ib_execution_raw`, `is_partial`, `position_id`, `legacy_match_status`, `entry_commission_json`, `exit_commission_json`, `parent_db_trade_id`
