# verify_B1_fidelity_exitfill_empirical — adversarial check of B1 exit/fill-model claim (EMPIRICAL lens)

Claim: unified engine evaluates exits only at bar close (highs/lows never read): a 4h low through the stop that
closes above it does not exit; entries fill at close[k] of the decision bar. Live monitors at the tick every ~4-5 min;
EU entries median 50 min into the 4h bin (p75 149, p90 199; 92% >30 min) at a drifted price, stop/target anchored to
bar snapshot. Live median hold 5.7h (p25 1.8h), below one 4h bar.

Work dir (copies made unchanged from work/B1_fidelity/ before any change; md5 identical):
C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/B1_fidelity/exitfill_empirical/
(sibling verifier exitfill_code uses work/verify/B1_fidelity/exitfill_code/ — not touched)
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe"; repo HEAD 39e8faf, status clean at start.

## Log
### Step 1 — re-run as cited (unchanged copies)
- `python fixture_unified_engine.py` -> fixture_rerun.txt: CON and CARVER both: entry 100.00 @ Thu 15:00 bar (= close of
  signal bar), bar+1 low 95.0 < floor stop 95.5, close 99.8 -> NO exit; exit Monday END_OF_PERIOD @100.30. REPRODUCED.
- `python -I entry_timing_and_divergence.py` -> entry_timing_rerun.txt: EU n=249, p10 31, p25 38, median 50, p75 149,
  p90 199 min into assumed 07/11/15 UTC bin; 92.0% > 30 min. REPRODUCED. NB: script never measured price drift
  ("trades with signal_id: 0/249") -> "at a drifted price" was asserted, not measured by B1.
- `python -I q_live_trades.py` -> q_live_trades_rerun.txt: duration p10 0.72 h, p25 1.82, p50 5.67, p75 24.56 over ALL
  892 trades (5m US + 1h Asia + 4h). REPRODUCED. Wording issue: a 5.7 h median is NOT "below one 4h bar"; only <=p25 is.
- Code note (read while designing fixtures): unified_engine.py reads `highs`/`lows` nowhere except the dataclass
  fields (l.83-84); entry_price = closes[bar_idx] (l.~699); exits use closes[bar_idx] (l.~445) via production
  evaluate_exit. entry_pipeline.py l.766-806: stop floor `stop_atr_minimum` (EU = 4.5 in ALL 5 portfolios,
  config.yaml l.171/196/214/238/259) RE-ANCHORS stop and target to the LIVE entry price when the signal stop is
  tighter than 4.5 x ATR -> candidate counter-evidence to "stop/target anchored to the bar snapshot". To test in DB.

### Step 2 — live entry geometry (v_anchor_drift.py -> v_anchor_drift_out.txt, rows anchor_drift_rows.parquet)
Semantics check first (v_sig_semantics.py, SAP.DE 2026-05-12): signals.price = LIVE tick, updated every scan
(~4-5 min); c_signal_price / stop_loss / target / score / c_atr are frozen per cached-frame snapshot (refresh seen at
07:02, 11:05, 15:15 UTC). Scanner STALE_GEOM drop (scanner.py l.673-702) only discards a signal when the live tick is
beyond the snapshot's own stop or target: a wide band, not a drift threshold.
Join: last signals row of the same symbol <= 30 min before entry (merge_asof). EU european_stock: 175/337 have one
(signals table starts 04-28 17:22).
- Entry = live tick of that scan: |entry_local/signals.price - 1| < 1 bp for 90.3% (scan->entry lag median 10.7 s).
- **Stop/target anchoring — COUNTER-EVIDENCE.** EU trades with an ENTRY-decision stop (entries >= 05-06), n=114:
  stop = LIVE entry - 4.5 x snapshot ATR in 114/114 (FX-free k p10/p50/p90 = 4.43/4.50/4.56); stop == snapshot
  stop level in 0/114 (the signal's own stop was 1.5-2.5 ATR: k_sig p10 1.50, p50 1.50, p90 2.50); target ==
  snapshot target 0/114, live target = entry + rr*4.5 ATR (7.6-9.0 ATR). All 5 portfolios. All 4h trades: 156/156 on
  a floor (4.5: 114; 3.0/2.5/6.0 for futures/CFD), 1 coincident with the snapshot stop. => the stop_atr_minimum
  floor always binds and RE-ANCHORS stop+target to the live tick; only the ATR unit, R:R and score come from the
  snapshot. The claim's "stop and target anchored to the bar snapshot" is wrong for levels.
  Caveat: stops before 05-06 are not recorded anywhere in the DB (position_events stop_* NULL; trades_history has no
  stop) -> 223 earlier EU trades unverifiable; config floor comments date it to 2026-02-23 so same regime likely.
- **Drift (B1 never measured it)**: EU n=160 with c_signal_price: |entry - snapshot close| median 70.5 bp (p25 25.9,
  p75 135, p90 249); in snapshot ATRs median 0.46 (44% > 0.5 ATR). Signed: median 0.0, mean +13 bp adverse, 43.4%
  adverse -> large but not systematically adverse. All-4h n=222: median |drift| 48 bp / 0.33 ATR.
- Snapshot age at entry (min since the frozen run started): EU median 34.8 (p25 28.2, p75 104, p90 191), shorter
  than "minutes into bin" because the fetch lags the bin start.

### Step 3 — hold time and live exits vs 4h bars (v_exits_hold.py -> v_exits_hold_out.txt; rows exits_bar_rows_snap.parquet)
- **Hold time (holding_hours == duration_hours, max diff 0)**: ALL 892 p10 0.72 / p25 1.81 / p50 5.67 h (= B1's numbers)
  but these pool timeframes: 5m US n=341 median 1.89 h (69% < 4h); 1h n=133 median 5.07; **4h n=418 median 21.2 h
  (p25 5.8, p10 2.9; 17.7% < 4h); EU n=337 median 20.4 h (p25 5.7, p10 2.9; 18.1% < 4h)**. The claim's "median 5.7 h
  ... below one 4h bar" is wrong twice: 5.7 > 4, and it is the pooled 5m-dominated figure, not the 4h book's.
  In BAR terms (bars from the bot's cached 4h frames, 300/337 EU trades locatable): 10.3% entered and exited inside the
  same native 4h bar (impossible in the engine: min hold = 1 bar), 27.0% exited in the next bar. Native-file alt:
  11.3% / 28.9% (336 located).
- **Exit monitoring**: EU exit minute within its 4h bar p10 18 / p50 150 / p90 217 (spread over the whole bin);
  exit price inside its bar's [low, high] for 99.7% (sanity of mapping/levels). Consistent with tick checks each scan
  (exit_pipeline l.1225-1265 uses scanner.get_current_price each cycle).
- **Would a close-only engine have exited in the same bar?** EU long exits whose 4h bar CLOSED back on the no-exit side
  of the live exit price: STOP_LOSS 12/18 (66.7%; 10 distinct clusters of 14; close median +272 bp above exit, heavy
  clustering); TRAILING_STOP 60/102 (58.8%; 46 of 75 clusters; median +49 bp, p25 20, p75 100). Native-bar alt:
  12/18 and 75/127 (59.1%). Caveat: not an exact counterfactual (engine trail levels come from closes), and the
  bias sign is mixed: in ~60% live sold below the bar close (engine optimistic), in ~40% the close was lower
  (engine pessimistic). EU STOP_LOSS exits with a recorded initial stop: n=0 (cannot test fill-vs-stop on EU).

### Step 4 — engine fixtures, alternative specs (v_fixture_variants.py / v_fixture_variants_vol.py -> *_out.txt)
`python -B v_fixture_variants_vol.py` (signal-bar volume 2x so HYBRID/SMART/MAX pass volume_mult 1.3; the plain
version only traded CON/CARVER). evaluate_exit wrapped in-process to log the price the engine passes. ALL 5 portfolios:
- V0 low 95.0 < stop 95.5, close 99.8 -> no exit (price passed = 99.80 = close). V1 highs/lows = NaN and V2 highs 1e6 /
  lows 0.01 -> trade tuples IDENTICAL to V0 (5/5) => H/L never read on the simulate path.
- V3 close 95.0 < stop -> exit 95.00 (the close, not the stop). V4 gap close 90.0 -> exit 90.00 (5.5 below the stop):
  close-only is PESSIMISTIC on gaps, optimistic on recovered wicks. V6 high 130 through target 113.5, close 100.2 -> no
  exit. V5 signal close 101 / next close 103 -> entry 101.00 = close[k]; stop 96.5 = 101 - 4.5 (engine applies the same
  4.5 floor, unified_engine l.1062-1064, anchored to ITS entry = close[k]).
Standard CPCV simulator (v_cpcv_gap_fixture.py, batch_simulate_portfolio CPU path, all 5): G1 bar entirely below the
stop (H95/L94/C94.5) -> exit 98.00 exactly at stop; G2 wick L97.5/C99.8 -> exit 98.00 (reads lows, unlike the unified
engine); G3 gap-up H112/L110.5 -> exit at target 104.00. Side finding: its stop = entry - sig.stop_atr_mult*ATR
(1.5-2.5; fixture 2.0 -> 98.0); stop_atr_minimum appears nowhere in cpcv_parameter_optimizer.py, while live EU used 4.5.

### Step 5 — entry timing alternatives (v_entry_timing_alt.py -> v_entry_timing_alt_out.txt) and cadence
- S0 B1 spec with seconds: n=249 median 51, p75 149, p90 199, >30 min 95.2% (B1's 92.0% used integer minutes: boundary
  effect). S1 all 337 EU: median 51, 93.8%. S2 ACTUAL native bar start (bot cache/native file, 308 located): median 50,
  p25 37, p75 147, p90 199, 91.6%. S3 one row per cluster (216): median 54, 90.3%. Numbers ROBUST.
- But the ">30 min" is mostly a RULE: config.yaml l.900 `avoid_opening_minutes: 30`; 237/337 EU entries are in the
  07-11 UTC bin and their minimum is exactly 30.0 min (0 entries < 30); 11-15 UTC bin (n=100): 20% < 30 min.
- S4 minutes since the frozen snapshot started (n=175): median 35, p25 28, p75 104, p90 191; fetch lag after bin
  start median 5 min (p10 3, p90 10) — B1's "~3.5 min" is the right order.
- Cadence (v_scan_cadence.py): EU symbols 07:30-15:30 UTC, 212,251 signal rows: inter-scan gap median 4.30 min (p25
  3.89, p90 7.73); live tick changed on 87.2% of consecutive scans, snapshot (signal_price/score) on 2.2%. "Live
  monitors at the tick every ~4-5 min" CONFIRMED.

## Verdict: WEAKENED
Mechanism (close-only exits, H/L unread, entry at close[k], CPCV stop-fill on gaps, live tick every ~4.3 min, EU entry
timing) reproduced and extended to all 5 portfolios. Two sub-clauses fail: (i) stop/target are NOT anchored to the bar
snapshot: the 4.5 ATR floor re-anchors both to the live entry tick (114/114 recorded EU stops, 0/114 at the snapshot
levels); (ii) "median 5.7 h ... below one 4h bar" is false (5.7 > 4) and pools 5m US trades: EU median 20.4 h (4h book
21.2 h), p25 5.7 h, 18% < 4 h. Added (not in claim): 10-11% of EU trades open+close inside one 4h bar; 59% of EU
trailing exits (60/102) and 12/18 stop exits sat in a 4h bar that closed back on the no-exit side (bias sign mixed);
drift vs snapshot close median 70 bp / 0.46 ATR, not systematically adverse; the >30-min entry delay is chiefly the
avoid_opening_minutes=30 rule.

### Step 6 — bounds and coverage (v_bounds.py -> v_bounds_out.txt), after advisor review
- EXIT decisions carry no stop level (decisions_events d_stop_loss NaN on all 599 EXIT rows); trades.ib_current_stop is
  stale for trailing exits (0/18 within 5% of the exit price) -> unusable. So the exit-bar shares are UPPER BOUNDS
  (live fires at the first tick <= stop, so exit <= stop). EU long TRAILING_STOP n=102 (75 clusters): bar close >
  exit +0 bp 58.8% | +10 bp 48.0% | +25 bp 41.2% | +50 bp 27.5% (19 clusters). STOP_LOSS n=18 (14 clusters): 66.7 /
  66.7 / 55.6 / 44.4% -> too few to weigh.
- Anchoring coverage: k_sig = (c_signal_price - stop_loss)/c_atr over ALL 211,053 EU signal rows (04-28..05-27):
  min 1.50, p50 1.50, p99 2.98, max 5.37; only 0.30% >= 4.5 -> the 4.5 floor re-anchors stop+target to the live entry
  for >= 99.7% of EU signals in the whole signals window (by construction), not only the 114 recorded stops.
  Pre-04-28 entries remain unobservable (same code/config by comment dates).
- Second drift spec: live EU entry vs close of the 4h bar containing it (= what the unified engine fills at), n=308:
  |diff| median 67 bp (p75 102, p90 160); signed adverse median 9 bp, mean 19 bp, 54.2% adverse; one row per cluster
  (216) mean 10 bp, 95% bootstrap CI [-5, 25] -> large dispersion, no significant bias.
Verdict unchanged: WEAKENED.
