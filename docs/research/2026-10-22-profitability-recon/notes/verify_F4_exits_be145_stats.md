# Verify F4_exits — "v3.141.0 breakeven change targets the wrong mechanism (145 losers -> only 16 full stops)"

Verifier lens: statistics (re-run, effective N, alt specs). Started 2026-10-22 ~22:54 local.
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F4_exits/be145_stats/
Copied (unchanged except W -> verify dir in f4_common.py): f4_checks.py, f4_part1.py, f4_common.py, f4_params.py, config_window_0a877be.yaml.
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, cwd = work dir.

## Claim under test
"The v3.141.0 breakeven change targets the wrong mechanism. Its '145 losers reached +0.5-1.0% then took the full stop' are net
losers that mostly had already armed breakeven and exited on the trailing stop; only 16 took the full stop."
Evidence: net losers MFE in [0.5,1.0) n=145 net -2,666 (= CHANGELOG); exits TRAILING 91, FRIDAY 19, SL 16, EOD 12, TIME 7;
of 147 SL exits 137 < base trigger, 9 in fee-buffer zone. Window buffer 1.2 (git 0a877be).

## Progress log
- 22:56 Re-ran (copies) f4_params.py, f4_checks.py, f4_prep.py, f4_part1.py in the verify dir: all 4 logs are byte-IDENTICAL to the
  originals (diff). So 145 / net -2,666 / exits T91 F19 SL16 EOD12 TIME7, and SL 137/9/1 reproduce exactly.
- Code (git show 0a877be): exit_engine `_check_stop_hit` labels TRAILING_STOP iff `position.at_breakeven` -> a TRAILING_STOP exit
  is proof breakeven (or a post-partial BE move, exit_pipeline 865/901/944) was armed. MFE is updated inside evaluate_exit on the
  same tick/pnl formula as the BE check (types.py 251-306, exit_engine 90-186) -> tick MFE >= trigger implies armed (bar extremes
  between scans never seen by either). Trigger = max(base, min(2*calc_commission/value*100*buffer, 2.0)) (exit_engine 348-379):
  uses the commission MODEL at entry, not recorded fees (F4 uses recorded fee% as proxy -> sensitivity check below).
- Config history: breakeven_buffer_multiplier 1.2 from aedb1f8 (2026-01-14) until 5a02715 (v3.141.0, 2026-07-03); last breakeven
  edit before that 4e137c7 (2026-04-14, day before window). v3.141.0 diff vs 0a877be: buffer 1.2->1.0; CARVER european BE 1.0->0.5.
  Window EOD/FRIDAY checks run BEFORE evaluate_exit in update_position (exit_pipeline 768-800) -> calendar exits can carry
  at_breakeven=True too (label does not reveal it).
- 23:05 v_be145.py -> v_be145.log (cwd verify dir). Key results:
  * 145 decomposition reproduces. Count share TRAILING 91/145 = 0.628, union-cluster bootstrap [0.534,0.721] (G=99 clusters),
    day-cluster [0.534,0.725] (G=28); cluster-equal-weight 0.626. STOP_LOSS 16 = 0.110 [0.062,0.168]. -> "mostly" holds BY COUNT.
  * BY DOLLARS it flips: TRAILING = -575 of -2,666 net = 0.216 [0.111,0.366]; STOP_LOSS 16 = -1,177 = 0.441 [0.190,0.651].
    The 91 trailing "losers" are fee-only/near-flat: median net -1.93 USD, median gross ret +0.016%, 49/91 gross > 0.
    Never-armed 54 (SL16+FRI19+EOD12+TIME7) = -2,091 USD = 78% of the headline dollars.
  * Spec sensitivity of "mostly trailing": net<=0 0.628 | gross<=0 0.472 (42/89) | gross<0 0.453 | net<=-10 USD 0.317 (19/60) |
    net<=-0.5% 0.304 (21/69). Boundary inclusivity and strict <0: no change (145). -> fragile to the loser definition.
  * Label/trigger consistency: all 91 TRAILING have MFE >= reconstructed window trigger; 0 trailing below it; partial exits 0.
  * Code-faithful trigger (2*entrydec_commission/value, 385 trades; fee% fallback) gives the SAME SL split 137/9/1 and
    the same 145 classification (+-1 EOD).
  * What v3.141.0 actually changes (trig_new <= MFE < trig_old, scan-tick MFE): 21 trades in the whole 892 (alt: 20); 19 net
    losers, net -717 USD (alt -640) = upper bound of savings on losers; 9 of them in the 145 (alt 8); 7 are STOP_LOSS (-429).
    The fee-buffer zone [base, trig_old) holds 47 net losers (-1,227) but the 1.2->1.0 buffer only closes part of it.
  * CHANGELOG "~$580 standalone" for the BE fix is consistent with this <= $717 footprint (so the fix's SIZE was not based on 145).
  * CHANGELOG "losers' median MFE +0.80%" = net losers with non-NULL MFE (n=493, 0.798): NULL MFE means 0.0 (exports manifest:
    `x or None`), so the 0.80 drops 132 zero-MFE losers; all net losers 0.547, gross losers 0.327.
- 23:12 v_be145_extra.py -> v_be145_extra.log. Dollar map of the 145 (-2,666 net):
  armed/TRAILING 91 = -575 (21.6%) | never armed, MFE<base 31 = -1,404 (52.6%) | never armed, fee zone [base,trig_old) 22 = -660
  (24.8%) | 1 EOD with MFE>=trig_old (armed, calendar exit) -28. v3.141.0 newly arms 9 of the 145 (5 via CARVER EU base 1.0->0.5,
  4 via buffer 1.2->1.0): net -285 USD = 10.7% of the headline. Provenance: backfill 77 (51 trailing) vs live 68 (40) -> consistent.
  Per portfolio trailing share 0.44 (SMART, n=34) .. 0.74 (HYBRID, n=31).
  STOP_LOSS 147: 59 had MFE exactly 0, 90 < 0.25%; 13 of the 137 sit within 0.10pp below base (split robust to small MFE noise).
  F4's own 1h-bar MFE puts 36/130 SL exits >= trigger: "137 never got going" is a scan-tick statement, which IS the right
  measure for a trigger-level change (the bot arms on the same scan ticks; v3.141.0 does not change sampling).

## Verdict: WEAKENED (reran = yes)
Confirmed facts: 145 / -2,666 = net losers with recorded MFE in [0.5,1.0) (exact; robust to boundary inclusivity, strict <0);
exits T91/F19/SL16/EOD12/TIME7; SL split 137/9/1 (identical with a code-faithful commission-model trigger). TRAILING_STOP is
emitted only when at_breakeven is set (exit_engine 0a877be:445/454; no partials among the 145) -> 91 provably armed; the
CHANGELOG sentence "fell to the full stop without ever arming breakeven" is false for >=91 of 145 and literally true for 16.
Overstated / fragile:
1. "Mostly armed" holds by COUNT only: 0.628 [0.534,0.721] union-cluster bootstrap (G=99), day-cluster [0.534,0.725] (G=28). By
   DOLLARS of the -2,666 premise: 0.216 [0.111,0.366]; the 91 trailing exits are fee-only scratches (median net -1.93 USD, 49/91
   gross-positive). 78% of the dollars (-2,091) sit in the 54 never-armed trades (SL 16 alone -1,177 = 44% [19%,65%]).
2. Spec-dependent: gross losers -> 42/89 = 0.47 trailing; material losers (net <= -10 USD or <= -0.5%) -> ~0.30.
3. "Wrong mechanism" overstates: late (fee-buffer) arming is real (47 net losers in [base, trig_old), -1,227), but the
   1.2->1.0 + CARVER-EU change newly arms only ~20-21 trades in all 892 (19-18 net losers, at most -717/-640 USD of loser losses,
   an upper bound gross of BE-fill costs and ignoring already-profitable trades stopped earlier at BE; path-dependent, not
   computable from MFE), 9 of the 145 (-285 USD, 10.7%). The CHANGELOG's own "~$580 standalone" estimate matches that small
   footprint -> right mechanism, small footprint, premise population mis-described (inflated ~7x by count, ~9x by $ vs -285).
Side note (suggestive, not proven): CHANGELOG "losers' median MFE +0.80%" matches net losers with non-NULL MFE (n=493, 0.798);
NULL MFE = 0.0 in this DB, so it is consistent with dropping 132 zero-MFE losers (all net losers 0.547, gross losers 0.327).
- 23:14 git -C <repo> status --porcelain -> empty (clean). Done.
