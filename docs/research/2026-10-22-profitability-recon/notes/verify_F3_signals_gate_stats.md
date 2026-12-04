# verify F3_signals — gate-passing signed returns vs cost (statistics lens)

Agent: verifier (statistics lens), 2026-10-22 ~22:45 local. Status: COMPLETE (verdict WEAKENED). Repo git status --porcelain: empty at end.
Work dir: `recon/work/verify/F3_signals/gate_stats/` (copies of F3's f3_ic.py / f3_common.py / f3_panel.py; F3 originals untouched).
Python: `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -B`, `PYTHONIOENCODING=utf-8`, run from that folder.

## Claim under test (F3_signals, TL;DR point 2)
For gate-passing signals (|score|>=45, EXCELLENT/GOOD) the direction-signed raw forward return, ALL markets, has its upper
95% CI bound below the cheapest stock round trip (~0.20%) at 1h, 4h, 1d; no market has a positive point estimate above its own cost.

## Step 1 — exact re-run
`cd recon/work/verify/F3_signals/gate_stats && PYTHONIOENCODING=utf-8 python -B f3_ic.py > f3_ic.log` (23 s, exit 0).
Result: whole log byte-identical to `work/F3_signals/f3_ic.log`; `gate_signed_returns.csv` byte-identical (cmp). Seeded bootstrap -> deterministic.
ALL raw signed: 1h -0.007 [-0.029,+0.017]; 4h -0.056 [-0.126,+0.035]; 1d -0.191 [-0.452,+0.078]; 3d -0.345 [-0.913,+0.202].

## Step 2 — per-market sentence vs the CSV (no compute; `gate_signed_returns.csv`)
- Cells with point estimate ABOVE own cost (both cost columns): 3d EM +1.193 (n=21, 3 sym) [-2.33,+5.39]; 5d EM +1.553 [-3.74,+7.13];
  10d US +0.737 (n=356) [-1.66,+3.07]. So "no market has a positive point estimate above its own cost" is literally FALSE at 3d+
  (3d is a horizon F3 itself calls tested). All three are noise (CIs span 0, tiny N / 2-3 independent periods).
- Within 1h/4h/1d it holds (0 cells), but the closest is AU 1d +0.192 vs recorded 0.20 (gap 0.008 pp; IBIE 0.45).
- No cell anywhere has its LOWER bound above its own cost (0 of 54, both cost columns) -> nothing refutes "no edge".

## Step 3 — alternative CI methods and specs (`gate_alt.py` -> `gate_alt.log`, `gate_alt_specs.csv`, `gate_alt_bh_cells.csv`)
Cmd: `cd recon/work/verify/F3_signals/gate_stats && PYTHONIOENCODING=utf-8 python -B gate_alt.py > gate_alt.log` (11 s).
Methods: day-block L=1/2/3/5; session-day clusters (Sundays + 05-25 folded -> G=21); two-way day x symbol pigeonhole bootstrap
(B=2000); symbol-only bootstrap; CR1 cluster-t with t(G-1); equal weight per session day + Newey-West(2) + t(G-1).
Specs: unwinsorized tr; price-only r; drop roll_span rows; |score|>=40/50/60; NET of own-market cost; long/short split; ONSET only.
- ALL, ORIGINAL sample, upper bound range over CI methods: 1h +0.014..+0.025; 4h -0.016..+0.080; 1d -0.081..+0.188
  (max = equal-weight-per-day NW HAC +0.188; two-way +0.118; CR1 t(20) +0.106; L=5 +0.142); unwinsorized two-way 1d +0.125.
  -> ORIGINAL-sample claim survives every CI method tried (all < 0.20; pool n-weighted own cost 0.224 IBIE / 0.379 recorded at 1h-4h,
  0.242 / 0.418 at 1d; futures are 23% of 1h/4h rows and 15% of 1d rows).
- Daily-mean AR(1): 1h -0.49, 4h -0.31, 1d +0.17 (eff N ~15 of 21 session days), 3d +0.43 (eff N ~8).
- NET of own-market cost, ALL: every upper bound < 0 at 1h/4h/1d/3d under all three CI methods (max: 1d -0.121 IBIE two-way; 3d -0.007).
- ONSET-only spec (first gate-pass per symbol after an off bar or a sign flip; n=3,397, 322 sym): 1h +0.021 [-0.039,+0.077];
  4h +0.103 [+0.021,+0.192] day-block / [-0.037,+0.263] two-way / [-0.002,+0.207] CR1; 1d +0.071 [-0.090,+0.247] day-block /
  [-0.180,+0.340] two-way / [-0.140,+0.282] CR1. -> under onset, the 1d upper bound EXCEEDS 0.20 under all 3 methods and 4h under 2 of 3.
- Persistent rows are worse: 1d using ALL hourly gate rows (not mid-session) = -0.231 [-0.388,-0.032].
- Long/short split (beta, NOT edge): 1d long raw +0.157 [-0.21,+0.58] but long group-excess -0.032; short raw -0.612, short excess -0.294.
- BH over 54 market x horizon raw cells: 9 cells p<0.05 (1 positive = US 4h, 8 negative); after BH (q<0.10) 5 survive, all NEGATIVE
  (EU/UK 3d-10d); US 4h q=0.25. One-sided p(mean > own IBIE cost): min 0.33 -> no cell even suggests an edge above cost.

## Step 4 — onset drill-down (`gate_onset.py` -> `gate_onset.log`, `gate_onset.csv`)
Cmd: same folder; `python -B -c "<import gate_alt with stdout suppressed>; runpy.run_path('gate_onset.py')" > gate_onset.log`.
onset_k = gate on now and off for the previous k entry bars of that symbol (k=1 also counts sign flips).
- k=1 (n=3,397; long share 0.53; US = 2,336 rows = 69%): 4h raw +0.103 [+0.021,+0.192] / excess +0.074 [+0.002,+0.145];
  1d raw +0.071, upper bound 0.247 (day) / 0.340 (two-way) / 0.282 (CR1). Pool weighted cost IBIE 0.216, recorded 0.285.
  NET of own IBIE cost: 4h -0.113 [-0.195,-0.023] day, [-0.252,+0.046] two-way; 1d -0.145 [-0.307,+0.030] day,
  [-0.397,+0.126] two-way, [-0.357,+0.067] CR1 -> under onset the NET upper bound is ABOVE 0 at 1d (and 4h two-way).
- By market (k=1): US 4h +0.185 [+0.053,+0.331] (point < US RT 0.20-0.23; upper bound above); US 1d +0.171 [-0.068,+0.406].
- Stricter onsets kill the positive: k=4 -> 4h +0.007, 1d +0.048; k=8 -> 4h +0.020, 1d -0.007. Upper bounds at 1d still
  0.20-0.31 under two-way / CR1 (n smaller). So the onset "positive" comes from flip / 1-bar re-entry events, mostly US.
- Every NET-of-cost POINT estimate is negative in every spec and horizon tried (min margin: onset 4h NET IBIE -0.113).

## Verdict: WEAKENED (directionally right; overstated in two places)
1. Supported robustly: no specification yields a point estimate above cost (pooled or per market at 1h-1d); NET-of-own-cost points
   are negative everywhere; no cell has a lower bound above its own cost; after BH only NEGATIVE cells survive.
2. Overstated (a): "no market has a positive point estimate above its own cost" is false at 3d (EM +1.19), 5d (EM +1.55), 10d (US +0.74):
   noise cells (CIs span 0), but the sentence is not scoped to 1h-1d.
3. Overstated (b): "upper CI bound below ~0.20% at 1h/4h/1d" holds for the F3 sample (all hourly / mid-session gate rows) under every
   CI method tried (max 1d upper 0.188 with equal-weight days + NW HAC + t(20)), but is SPEC-DEPENDENT: with onset entries (first
   gate-pass after an off bar or a flip — the closest to how a trader enters) the 1d upper bound is 0.25-0.34 and 4h 0.19-0.26, i.e.
   an edge of cost size cannot be excluded there. What the data support: "no evidence of an edge above costs", not "edge excluded".
4. Effective N: 21 session days in one ~4-week bull regime; daily-mean AR(1) +0.17 at 1d -> eff N ~15. Day-cluster percentile CIs
   are ~10-35% too narrow vs CR1 t(20) / NW; does not change (1) for the F3 sample.
5. Hurdle: 0.20% (US IBIE Tiered 0.10% + ~0.10% measured slippage; F2 US slippage ~8 bp in / 4 bp out) is fair and LENIENT for the
   ALL pool (n-weighted own cost 0.22-0.24 IBIE, 0.38-0.42 recorded; futures 15-23% of rows).
