# verify F4_exits — family-A exit replay claim (statistics lens)

Verifier: adversarial, statistics lens. Started 2026-10-22 ~22:53.
Claim under test: "No exit-rule change rescues the trades. Replayed on 1h bars, every variant of the bot's exit family changes
per-trade expectancy by at most 0.16 pp, no contrast survives BH, and every variant stays net-negative."
Work dir (copies, outputs repointed): C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F4_exits/replay_stats/
Only change to the copied scripts: f4_common.W -> the verify dir (inputs unchanged). Originals' outputs copied to orig_outputs/.

## 1. Re-run (status: in progress)
- Ran (from replay_stats/): "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B f4_prep.py > f4_prep.log; same for f4_params.py, f4_replay.py.
  Runtimes 18 s / 3 s / 30 s. Logs byte-identical to the originals (diff --strip-trailing-cr); replay_famA_summary.csv and the
  per-trade replay_famA.parquet identical to 0.0 max abs diff. => The family-A numbers in the claim REPRODUCE EXACTLY.
- Effective-N facts for family A (563 trades): 267 union clusters, 132 symbols, only 21 entry days (signals start 04-28).

## 2. Alternative inference on the SAME per-trade replay (v_stats.py -> v_stats.log, v_stats_famA_diffs.csv, v_stats_rescue.csv)
Run: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B v_stats.py > v_stats.log  (reads replay_famA.parquet of my re-run)
- Clusters in family A: ucl 267, symbol 132, entry day 21, entry ISO week 4 (98/107/165/193 trades), symbol x day 304.
- Point estimates: all 10 paired diffs within |0.155| pp (confirmed). Policies touch few trades: NO_EOD changes 19/563, NO_FRIDAY 95,
  NO_CALENDAR 114, STOPx2 106, BASE+SIGREV 92; per CHANGED trade the effects are -0.23 (NO_FRIDAY), -0.58 (NO_CALENDAR), -0.47 (SIGREV).
- CI method/cluster unit barely matters for ucl/symbol/day/CGM(symbol x day): every one-way/two-way CI of every diff straddles 0
  except BASE+SIGREV (ucl percentile only, upper -0.003; CR1-t ucl [-0.158,+0.003]). min BH q: ucl CR1 0.61, symbol 0.93, day 0.71,
  CGM 0.98, wild-cluster-bootstrap-t day 0.90, ucl 0.62 => "no contrast survives BH" holds under every method with >= 21 clusters.
  Only entry-week clustering (G=4, CR1-t with 3 df) makes NO_CALENDAR "significant" (p 0.003, q 0.03; pct-bootstrap CI [-0.143,-0.097]):
  a few-cluster artifact (G=4 cannot support CR1/percentile inference; wild bootstrap with 4 clusters has only 16 sign patterns),
  and its sign is NEGATIVE (removing calendar exits hurts), so it does not help any "rescue".
- Widths: "at most 0.16 pp" is a POINT bound. The CIs admit -0.37..-0.55 (NO_BREAKEVEN), up to +0.24 (STOPx0.5, day pct),
  and +-0.42 (ucl) to +-0.86 (symbol/CGM) for SIGREV_ONLY.
- Influence: median diff 0.000 for all; 5% trimmed mean / drop-top-3-ucl-clusters keep all within |0.17| EXCEPT SIGREV_ONLY
  (trim5 -0.19, drop-top3 -0.28: bigger NEGATIVE effect once outliers go).
- Autocorrelation: day-mean diff series (21 days) lag-1 rho in [-0.47,+0.12]; Newey-West(2) SE <= iid SE for 8/10 -> no serial
  correlation inflating significance.
- Rescue test on NET levels (v_stats.log §B): no policy has a positive NET point estimate at recorded fees, 0.25% RT or even 0.10% RT
  (max gross of any policy is +0.008, STOPx0.5). At recorded fees every upper bound < 0 under ucl/day clustering; under CGM
  (symbol x day) SIGREV_ONLY's upper bound is +0.22. At 0.25% RT the upper bounds are NOT all < 0: SIGREV_ONLY ucl +0.17; and under
  day clustering (21 days) even BASE (+0.054 CR1-t) and most variants cross 0. => "every variant stays net-negative" is a point-
  estimate statement; at 0.25% RT it is not statistically established (nor is any variant shown positive).

## 3. Heterogeneity + USD weighting (v_venue.py -> v_venue.log)
Run: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B v_venue.py > v_venue.log
- Notional weighting (notional_usd_true; 516/563 have it; CME futures notional median 23.8k USD vs ~1.1k for stocks):
  NO_BREAKEVEN w-mean diff -0.68 [-0.98,-0.37] pp (USD -7,043 on these trades), i.e. > 0.16 pp in dollar terms (driven by CME_FUT
  NO_BREAKEVEN -1.76 [-2.38,-1.13] on 18 changed trades). Direction = removing BE/trail HURTS; USD net of every policy is negative
  (fees 2,525 USD; best STOPx1.5 net -2,580; BASE -2,820). => "at most 0.16 pp" fails under dollar weighting, "no rescue" holds.
- Venue x policy (50 tested cells, ucl pct-bootstrap, BH over the 50): pooled ~0 hides large opposite-signed venue effects:
  APAC SIGREV_ONLY +1.88 [+0.72,+3.06] (q<0.001) -> APAC gross +1.54 [+0.26,+2.78], net(recorded) +1.29 [+0.00,+2.52], net 0.25% +1.29;
  UK SIGREV_ONLY -2.79 [-4.90,-1.07]; MET SIGREV_ONLY -1.41; CME SIGREV_ONLY -0.85; CME NO_BREAKEVEN -1.76; EU STOPx0.5 +0.35
  [+0.15,+0.60] (q<0.001) but EU net still -1.43 (fees 1.23%) / -0.19 at 0.25%; UK NO_CALENDAR -1.94 [-4.28,+0.02] on 16 changed.
  APAC SIGREV_ONLY is the ONLY venue x policy cell with a positive net point estimate. Investigating (beta? concentration?).

## 4. Re-simulation: tie-break + 12 extra exit-family members + APAC deep-dive (v_sim.py, v_resim.py -> v_resim.log, v_resim_contrasts.csv)
Run: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B v_resim.py > v_resim.log  (v_sim.simulate = verbatim copy of f4_replay.simulate
plus default-off knobs; sanity: reproduces all 11 F4 policies per trade with max |diff| 0.0)
- Tie-break (target first when one 1h bar spans stop and target): only 6 ties (BASE) / 6 (STOPx0.5) / max 22 (STOP+TGTx0.5);
  shifts BASE +0.026 and STOPx0.5 +0.028 pp -> STOPx0.5 gross +0.036, net 0.25% -0.21 (upper -0.02). Negligible.
- 12 extra family members (v3.141.0 breakeven [buffer 1.0, CARVER european BE 0.5; changes 185/563 triggers, median 1.44->1.20],
  NO_TARGET, TRAILx0.5/x2 (tier caps scaled), BEx0.5/x2, STOP+TGTx0.5/x2, NO_TIME, BE_NO_TRAIL, NO_TARGET_NO_CAL, STOP_TGT_ONLY_H10):
  pooled diffs -0.147..+0.060 except STOP_TGT_ONLY_H10 +0.184 [-0.37,+0.74] (extreme combo: no BE/trail/calendar/time, 10-session cap).
  V141_BE (the change actually shipped) +0.043 [-0.027,+0.109]. BH over all 22 family contrasts (10 F4 + 12 extra): min q 0.51 (ucl pct) / 0.62 (day CR1-t).
  None of the 22 variants (nor the 2 tie-break re-runs) has a positive NET point estimate at recorded fees or at 0.25% RT.
- APAC SIGREV_ONLY (the only net-positive venue cell): all 86 APAC trades are LONG (75 .AX, 11 .T); SIGREV_ONLY holds ~21 bars vs 5.
  86% of the APAC gain comes from FMG.AX/RIO.AX/BHP.AX (three iron-ore miners = one factor, 50 trades) + 7267.T; ex those 3 symbols
  +0.62; split-half: entries < 05-12 +2.95 [+1.42,+4.51] vs >= 05-12 +0.58 [-0.47,+2.17]; beta-1 index excess (ASX200/N225) does not
  remove it (+1.93 [+0.48,+3.38]) -> a sector (iron-ore) move in the first half of the window, which union clusters treat as 3+
  independent symbols. Post-hoc subgroup, one factor: not credible evidence of a rescue, but it shows the pooled ~0 averages
  venue effects of +1.9 (APAC) and -2.8 (UK), -1.4 (MET), -0.9 (CME) for the SAME policy.

## 5. Resolution check: 5m vs 1h replay of the same US trades (v_5m.py -> v_5m.log)
Run: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B v_5m.py > v_5m.log. Data: live_snapshot/5m (bot's cached frames, the only 5m
inside the window, 05-18 13:30 -> 05-22 19:50 UTC). Sample: 81 US family-A trades entered that week (37 ucl clusters, 39 symbols, 5 days;
all exited live by Friday, so policies with the Friday rule fit inside the 5m frames; NO_FRIDAY/NO_CALENDAR cannot be run).
- Fidelity: corr(replay BASE, DB gross) 0.69 at 5m vs 0.57 at 1h; median |diff| 0.33 vs 0.63 pp (entry lag median 3 min vs ~27).
- Stop-width contrasts roughly DOUBLE at the live resolution: STOPx0.5 -0.41 [-0.68,-0.17] at 5m vs -0.21 [-0.50,+0.01] at 1h;
  STOPx2 +0.18 [-0.06,+0.46] vs +0.06; STOPx1.5 +0.12 vs +0.03; NO_BREAKEVEN flips +0.14 [-0.33,+0.70] vs -0.09 (n.s.).
  => the 1h replay attenuates stop-related contrasts for US trades (42% of family A); the 0.16 pp bound is resolution-dependent.
  Direction (tighter stops worse, wider slightly better, nothing significant positive) is the same. One week, 5 days: indicative only.
- Caveat: simulate's MAX time rule adds 1 h per bar (built for 1h bars) -> <1 h bias for MAX time exits on 5m; immaterial here.

## 6. Verdict (statistics lens): WEAKENED
- Reproduced exactly (logs and per-trade outputs identical). "No contrast survives BH" is robust (all cluster units with >= 21 clusters,
  CR1-t, CGM two-way, wild cluster bootstrap; also with 12 extra variants, 22 contrasts, min q 0.51). None of the 22 variants has a positive
  NET point estimate at recorded fees or 0.25% RT (at 0.10% RT one does: STOP_TGT_ONLY_H10 gross +0.140 -> +0.04, wide CI; the claim
  does not mention 0.10%). "No rescue" holds.
- Overstated/fragile parts: (a) "at most 0.16 pp" is a pooled, equal-weight POINT bound: CIs allow -0.37..-0.55 (NO_BREAKEVEN) and
  +-0.42..0.86 (SIGREV_ONLY); dollar-weighted NO_BREAKEVEN is -0.68 [-0.98,-0.37] pp; venue effects of the same policy run +1.9 (APAC)
  to -2.8 (UK); a stop+target-only variant gives +0.18; at 5m resolution (one US week) STOPx0.5 is -0.41. (b) "every variant stays
  net-negative": firm at recorded fees for the 10 F4 variants (all upper bounds < 0 under ucl and day clustering; SIGREV_ONLY crosses only under
  CGM, +0.22); for the 12 extra variants only ucl bounds were computed, where STOP_TGT_ONLY_H10 crosses (+0.135). At 0.25% RT net-negativity is NOT statistically established: SIGREV_ONLY ucl upper +0.17; with day clusters even BASE (CR1-t upper
  +0.054) and most variants cross 0. (c) The only net-positive cell (APAC SIGREV_ONLY +1.29 net) is a post-hoc subgroup driven by
  three iron-ore miners in the first half of the window.
- Rescue in CI terms: for 20 of 22 variants the paired-diff upper bound (<= +0.24 pp under ucl and day clustering; also symbol/CGM for the 10 F4 variants) is below the +0.29
  pp needed to reach break-even at 0.25% RT; SIGREV_ONLY (+0.42..+0.86) and STOP_TGT_ONLY_H10 (+0.74) are too noisy to rule one out.

## 7. Qualifiers after review (no new runs)
- Scope: family A = 563 of 891 trades and the BETTER subset (DB gross mean -0.004 vs -0.115 for all 892); the replay's ~0 gross is not
  representative of the whole book (direction unaffected).
- Indicative only, not proof that the 0.16 pp bound fails: (i) dollar-weighted NO_BREAKEVEN -0.68 pp rests on 23 CME trades / 20 clusters
  carrying ~half the dollar weight, on continuous =F series (NO_BREAKEVEN holds longer -> roll artefacts possible), with 47 EU trades
  lacking notional dropped; its sign is opposite to a rescue. (ii) APAC SIGREV_ONLY: its cell q<0.001 is anti-conservative (ucl treats
  FMG/RIO/BHP as independent) -> heterogeneity/scope only. (iii) 5m week (n=81, 5 days): 1h-vs-5m differences were not formally tested
  and CIs overlap; "roughly doubles" is indicative. (iv) STOP_TGT_ONLY_H10 (+0.184) is a constructed combo, 0.02 over the bound with
  CI [-0.37,+0.74].
- Robust grounds for WEAKENED: SIGREV_ONLY net(0.25% RT) upper +0.17 under the claim's own ucl clusters; BASE net(0.25% RT) day-cluster
  CR1-t upper +0.054; "<= 0.16 pp" is a pooled point bound while the claim's own CIs reach ~+-0.4-0.5 pp.
- Repo: git status --porcelain empty (checked twice, after all runs).
