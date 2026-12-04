# Verify F4_exits — "v3.141.0 breakeven change targets the wrong mechanism" (lens: data integrity)

Verifier started 2026-10-22 ~22:55. Status: IN PROGRESS.
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F4_exits/be145_di/
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, cwd = that folder.

## Claim under test
"The v3.141.0 breakeven change targets the wrong mechanism. Its '145 losers reached +0.5-1.0% then took the full stop' are
net losers that mostly had already armed breakeven and exited on the trailing stop; only 16 took the full stop."
Supporting: 145 net losers with recorded MFE in [0.5,1.0), net -2,666 USD; exits TRAILING 91 / FRIDAY 19 / STOP_LOSS 16 /
EOD 12 / TIME 7; of 147 STOP_LOSS exits 137 MFE < base trigger, 9 in [base, fee-inflated trigger).

CHANGELOG v3.141.0 wording (docs/CHANGELOG.md:34-39): "Losers' median MFE was +0.80%: the cost-inflated dynamic trigger sat
just above the typical favorable excursion, so 145 losers reached +0.5-1.0% and then fell to the full stop (-$2,666) without
ever arming breakeven."

## Step 1 — exact re-execution (done)
Copied f4_common.py, f4_prep.py, f4_params.py, f4_part1.py, f4_checks.py, config_window_0a877be.yaml from work/F4_exits into
the verify folder; only change: f4_common.W -> verify folder (so nothing is written into F4's folder). Re-ran the full chain
prep -> params -> part1 -> checks. All four logs are BYTE-IDENTICAL to F4's originals (diff empty). config copy == `git show
0a877be:config.yaml` (diff -q empty).

## Step 2 — code facts checked (git show 0a877be)
- `src/core/exit_engine.py:_check_stop_hit` labels `TRAILING_STOP if position.at_breakeven else STOP_LOSS` (both directions).
- `at_breakeven=True` is set by (a) `_move_to_breakeven` in evaluate_exit step 6 when pnl_pct >= trigger, trigger =
  max(base_pct(pf,sym), min(RT_commission_est% * 1.2, 2.0)), RT est = 2 x calculate_commission(entry) on the position value;
  (b) the partial-exit callers in `src/paper_trading/exit_pipeline.py:865/901/944` (SMART/HYBRID, CARVER, MAX) after a partial;
  (c) state reload (cutover/legacy JSON carries at_breakeven).
- MFE (`types.py:251 update_mae_mfe`) is computed from the same tick and with the same formula as `get_pnl_pct`, inside
  evaluate_exit before the breakeven check -> without a partial, BE armed => recorded MFE >= trigger (modulo reloads).
- Breakeven config unchanged across the window (git diff 4e137c7..0a877be on config.yaml touches no breakeven key; next change
  is v3.141.0 itself). Commission model changed 04-29 (european_stocks tier, 8b49cc7) -> EU RT estimate differs before/after.
- position_events has NO stop-modification rows (event types ENTRY 618 / FULL_EXIT 599 / PARTIAL_EXIT 157; stop_before/
  stop_after all NULL); decisions EXIT details and legacy trades_history carry no at_breakeven/stop-at-exit either. So there is
  no recorded per-trade BE flag for CLOSED trades; ground truth = label semantics + MFE consistency + the 19 open positions.
- MFE zero -> NULL is real code (`state_manager.py:1396 mfe=trade.mfe or None`; backfill `cutover_v4db.py:385`), so the 132
  NULL MFEs are genuine zeros (none of them has ret_gross_pct > 0.05; MFE >= final ret on 892/892 trades).

## Step 3 — verifier scripts (all in the verify folder)
- f4v_be.py -> f4v_be.log ; f4v_be2.py -> f4v_be2.log (run: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B -u <script>).
  Engine-faithful trigger = `src.core.exit_engine._calculate_dynamic_breakeven_pct` on a Position(entry_price, shares,
  multiplier) with the window config; pre-04-29 EU trades priced with the stock tier (european_stocks tier added 8b49cc7,
  committed 2026-04-29 21:58 UTC; switch-time sensitivity 04-29 22:00 / 04-30 12:00 / 05-01 / 05-04).
  New config = `git show 5a02715:config.yaml` (v3.141.0).

## Results
A. Integrity: 892 unique ids, 0 within-portfolio duplicates, window 04-15 -> 05-27 as stated; exit-label normalisation for the
   145 is clean (TRAILING_STOP 51 + ExitReason.TRAILING_STOP 40 = 91; STOP_LOSS 11 + ExitReason.STOP_LOSS 5 = 16).
B. The 145 reproduce under every alternative spec I tried: MFE bounds [ ), [ ], ( ); pnl_net<0 strict; raw MFE with NULL dropped;
   ex RECONCILE/ROLL/MANUAL -> always n=145, net -2,666.4, TRAIL 91 / SL 16 / FRI 19 / EOD 12 / TIME 7. Gross-loser
   definition: n=89, TRAIL 42 / SL 16. No partial exits among the 145. Backfill 77 / live 68.
   Dollars by exit (net USD, share of -2,666): STOP_LOSS 16 -1,177 (44%) | TRAILING 91 -575 (22%; 49 of 91 are GROSS winners,
   median gross +0.02%, i.e. scratch trades that lost the fee) | EOD 12 -396 (15%) | FRIDAY 19 -366 (14%) | TIME 7 -153 (6%).
   One STOP_LOSS trade (MYM-FUT CONSERVATIVE, -503 USD) alone is 19% of the 145's net loss.
   Clusters: 99 union clusters (57 all-trailing, 67 any-trailing, 16 any-stop-loss). Entry-day bootstrap (28 days, B=5000):
   TRAILING count share 0.63 [0.53, 0.72]; STOP_LOSS share of net USD 0.43 [0.17, 0.68].
   Label-free check (R = gross ret / initial stop distance, 94 of the 145 with a known stop): STOP_LOSS median R -1.05,
   TRAILING 0.00, FRIDAY -0.06, TIME -0.23, EOD -0.31; full-stop-like (R <= -0.8) 15 of 94 (12 SL, 2 TRAIL, 1 EOD).
C. Label/MFE consistency: all 91 TRAILING exits in the 145 have MFE >= window trigger (0 inconsistent, fee basis and engine
   basis with the date-split commission model); none had a partial. Across all 345 TRAILING exits: 0 (fee) / 1 (engine)
   inconsistent. Applying the EU tier to pre-04-29 trades instead creates 12 inconsistencies in the 145 (all backfill), which is
   evidence the date split is right. STOP_LOSS with MFE >= trigger: 1 of 147. Open positions at shutdown (legacy JSON, 19):
   at_breakeven == (mfe >= engine trigger) on 19/19 (3 armed, 16 not; e.g. DHL.DE mfe 1.08 vs trigger 1.39-1.61 not armed).
D. STOP_LOSS split (137 MFE<base / 9 base..trigger / 1 >=trigger) is identical on F4's fee basis and on the engine basis;
   with later EU-switch times 137/7/3 (the 04-29 22:00 switch gives the fewest label contradictions).
E. Counterfactual reach of v3.141.0 (non-TRAILING trades with new_trigger <= MFE < old_trigger, i.e. did not arm in the window
   but would under 5a02715):
   - engine basis, both levers: 14 trades (all net losers, -485 USD; FRIDAY 7, STOP_LOSS 6, EOD 1), only 3 in the 145;
     like-for-like (EU tier for all): identical 14 / -485; switch-time sensitivity 11-14 trades, -335..-485 USD.
   - fee basis (F4's), both levers: 21 trades (19 net losers -717 USD; FRIDAY 12, STOP_LOSS 7, EOD 2), 9 in the 145;
     buffer lever alone 14 trades (-457); CARVER-EU base lever alone 6 trades (-169). On the engine basis the CARVER-EU base
     lever adds NOTHING (the EU fee term max(0.5, cost%) already exceeds 0.5).
   - Upper-bound recovery if every reached loser had exited at net 0: 485 USD (engine) / 717 USD (fee); at gross 0: 331 / 543.
     The CHANGELOG's own "~$580 standalone" is inside the fee-basis band but ABOVE the engine-faithful net-0 ceiling (485), so it
     is at best an optimistic upper bound; the lever is real but small. (Not modelled: the harm side, i.e. winners that would be
     stopped at BE earlier under the lower trigger; needs paths, F4 replay NO_BREAKEVEN vs BASE says BE as a whole is ~0.16 pp.)
   - Of the 145's 16 STOP_LOSS exits the new trigger reaches 2 (engine: INFY 0.52 vs 0.50, CLSK 0.97 vs 0.94) or 3 (fee: + EDP.LS);
     the other 13-14 peaked below even the new trigger (mostly US at the unchanged 0.75 base). Within the 145 the lever reaches
     (strict: MFE >= new trigger AND < old trigger, non-trailing) 3 trades / -22 USD (engine) to 9 trades / -285 USD (fee),
     i.e. <= 11% of the 145's -2,666 net. The 54 non-trailing trades of the 145 include 1 more that had already armed (calendar exit).
F. Premise "losers' median MFE was +0.80%": reproduced ONLY as the median over net losers with NON-NULL MFE (n=493, 0.798).
   NULL = 0.0 by code, so this silently drops the 132 losers that never went green. With zeros restored: net losers 0.55%,
   gross losers 0.33% (STOP_LOSS exits 0.15%). The "trigger sat just above the typical favorable excursion" premise is a
   NULL-handling artifact.

## Verdict (draft): CONFIRMED, with sharpening
- Every factual element of the claim re-executes exactly (logs byte-identical) and survives all alternative specs, both trigger
  bases, the EU-switch sensitivity, a label-free R-multiple check and the 19-position state check.
- "Mostly armed breakeven and exited on the trailing stop" holds BY COUNT (91/145 = 0.63, entry-day CI [0.53, 0.72]; 57 of 99
  clusters all-trailing), NOT by dollars: trailing exits are 22% of the 145's net loss; STOP_LOSS 44% [17, 68] (one MYM-FUT -503).
- "Wrong mechanism": the v3.141.0 lever reaches 11-21 trades of 892 (net -335..-717 USD), mostly EU/UK FRIDAY/STOP exits with
  MFE 0.9-1.9% under fee-inflated triggers; only 2-3 of the 145's 16 full stops and <= 11% of the 145's dollars. The premise
  numbers in the CHANGELOG are wrong (145 are mostly trailing scratches; the 0.80% median drops the 132 zero-MFE losers).
- Repo: `git status --porcelain` empty after all runs.
Status: COMPLETE.

## Addendum after advisor review (f4v_be3.py -> f4v_be3.log)
- Partial exits also set at_breakeven, so a reach-set calendar exit with a partial would already have been armed. Checked:
  0 of the 21 (fee) / 14 (engine) reach-set trades had a partial; the 6 (fee) / 1 (engine) reach trades entered before partial
  observability (position_events starts 04-28 16:19 UTC) all have MFE 0.70-0.93 < the >= 1.0% partial threshold, so no partial
  was possible. Reach numbers unchanged: 21 / -717 USD (fee), 14 / -485 USD (engine).
- Wording for F: the CHANGELOG's 0.80% reproduces ONLY as the median over net losers with non-NULL MFE (n=493, 0.798), which
  excludes the 132 zero-MFE losers. I have not seen the post-mortem's query, so this is the only subset found that matches,
  not proof of how it was computed.
