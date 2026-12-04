# verify_S1_rescore_stability_di — adversarial data-integrity check of S1 "no regime dependence / no stable sub-period edge"

Verifier lens: data-integrity. Started 2026-10-22 ~23:30 local. Timebox ~25 min.
Work dir: recon/work/verify/S1_rescore/di_stability/ (own subdir; root, di/, stats/, di_r45net/ etc. belong to other verifiers).
Python: C:/Users/user/anaconda3/envs/tradebot/python.exe -B. Inputs read-only: S1 scores (work/S1_rescore/scores/<exp>/*.parquet).

## Claim under test
(a) half-year pooled ICs flip sign (intraday 6 half-years; daily 21; e.g. 2018H2 -0.15..-0.20, 2020H2 1d +0.099);
(b) score buckets flat intraday; (c) daily 10-20d inverted: score<=-60 -> +1.95% at 20d vs +0.56% for >=60;
(d) BH q=0.10: 0/184 intraday, 0/175 daily; (e) isolated positive cells (futures 10d decile +2.7% [+0.6,+5.0],
daily US 3d decile +0.40% [+0.01,+0.78]) do not survive / not supported by pooled IC CIs.

## Log
- Copied S1 analyze.py + summarize.py (md5 identical: 551c10ff..., 6bf4ad2c...), only RES redirected to di_stability/results.
  Running: python -B analyze.py intraday && summarize.py intraday; same for daily (reads S1's cached scores read-only).
- 23:28 REPRODUCED: all 16 outputs (intraday/daily x half, bucket, decile, ic, cs_ic, rule, ts_ic, summary.txt) BYTE-IDENTICAL
  to S1's (cmp). BH lines: "0 of 184" (intraday_summary.txt:71), "0 of 175" (daily_summary.txt:94). Claimed values present:
  daily ALL 2018H2 1d/3d/5d/20d -0.151/-0.198/-0.170/-0.180 (10d -0.078); 2020H2 1d +0.099; daily ALL 20d bucket
  <=-60 +1.95% [+0.64,+3.23] n=2431 vs >=60 +0.56% [-0.41,+1.48] n=4365; intraday futures 10d decile +2.72% [+0.59,+5.00]
  p=0.012 k=34; daily US 3d decile +0.40% [+0.01,+0.78] p=0.048 k=232.
- Orientation facts (S1 CSVs):
  * Daily ALL half-year sign counts (negative/21): 1d 12, 3d 13, 5d 15, 10d 17, 20d 18 -> 1d-3d flip; 10d-20d mostly negative
    (stats verifier found the same). Intraday ALL (6 halves): every horizon has both signs.
  * BH family in summarize.py = pooled-IC cells with grp != ALL ONLY. Decile, CS-IC, bucket and half-year cells are NOT in
    the family -> "isolated decile cells do not survive multiple testing" is not what S1's BH line tested.
  * Decile family p-values (bootstrap, floor 0.001): daily Asia 20d +2.55% [+0.79,+4.26] p=0.008, futures 5d -0.65% p=0.010,
    Asia 10d +0.79% p=0.044, US 3d +0.40% p=0.048; intraday min p = futures 10d 0.012 (24 cells).
  * Daily timestamps are UTC-midnight dates (4063.T 2016-10-31 00:00+00:00) -> no tz shift at half-year boundaries.
- 23:45 di_stability.py (cmd: cd work/verify/S1_rescore/di_stability && python -B di_stability.py > di_stability.log;
  inputs = byte-identical results/<exp>_scored_with_fwd.parquet; same non-overlap logic as analyze.py + an `offset` for the
  key-grid phase; paired monthly-block bootstrap B=2000):
  * Integrity: 0 duplicate (symbol,ts) rows (117,546 intraday / 71,140 daily); intraday decisions 2024-02-20..2026-10-22
    (6 halves, first/last partial), daily 2016-10-31..2026-10-19 (21 halves; 2016H2 3 blocks, 2026H2 4 blocks).
  * BH (q=0.10), normal p from CI and bootstrap p: S1 family (pooled IC grp!=ALL) 0/184, 0/175 REPRODUCED under both p's.
    cs-IC family 0/144, 0/120; pooled IC+decile 0/208, 0/195; +cs-IC 0/352, 0/315.
    DECILE-ONLY family: intraday 0/24 (futures 10d p_norm 0.015 vs rank-1 threshold 0.0042); DAILY 1/20 (normal p:
    asian 20d +2.55% [+0.79,+4.26] p 0.0039 < 0.005) or 2/20 (bootstrap p: + futures 5d -0.65% p 0.010 = threshold).
    -> S1 never ran BH on deciles; one daily decile cell passes within its own family.
  * Decile cells are PHASE artifacts of the non-overlap grid offset (an arbitrary choice):
    intraday futures 10d (fut4h m=12): S1 offset 0 = +2.72% is the MAXIMUM of 12 offsets; median -0.33%, range -2.45..+2.72%,
    CI excludes 0 only at offset 0 (1/12). Legs = 3 names each (of ~30). LOO +2.42..+3.23% (no single name). Roll/gap:
    307/990 windows contain an inter-bar gap > max(1%, 8x median gap); dropping them +1.31% [+0.07,+2.47]; intrabar-only
    returns (no inter-bar gaps) +2.53% [+0.81,+4.36] -> rolls are not the driver; the phase is.
    daily asian 20d (m=2): offset 0 +2.55% [+0.82,+4.36] vs offset 1 +0.14% [-1.42,+1.71]; legs 3 top / 2 bottom names.
    daily us_stock 3d (m=1, phase-free): +0.40% [-0.01,+0.80] (B=2000; S1 B=1000 [+0.01,+0.78]); LOO +0.34..+0.45%;
    top contributors MARA, MSTR, CLSK (crypto miners). daily asian 10d (phase-free) +0.79% [+0.05,+1.58], LOO +0.51..+0.91.
  * Daily bucket inversion, paired diff (score<-60 minus score>=60), mean winsorized fwd:
    10d (phase-free): raw +0.51% [-0.01,+1.07] p 0.058; EXCESS vs (grp,key) mean -0.06% [-0.35,+0.24];
      2016-2020 raw -0.50% [-1.17,+0.22] (NOT inverted) vs 2021-2026 +1.14% [+0.40,+1.89] p 0.001 -> period-dependent.
    20d offset 0 (S1): raw +1.38% [+0.10,+2.76] p 0.039; excess +0.16% [-0.56,+0.88]; stocks +1.37%, futures+cfd +1.48%.
    20d offset 1: raw +0.45% [-0.73,+1.68] p 0.49; excess -0.27% [-1.00,+0.50].
    -> inversion = market-timing only (cross-sectional selection ~0), phase-dependent at 20d, marginal at 10d, and absent
       in 2016-2020 at 10d. Same in survivorship-free futures+cfd as in stocks -> not a survivorship artifact.
  * 2018H2 (-0.15..-0.20): timing IC (grp,key means) -0.255 (1d) / -0.416 (20d) vs mean CS IC -0.092 / -0.032; 20d by
    decision month: Oct score -13 fwd -3.85%, Nov -8 fwd -7.26%, Dec -37 fwd +7.63% (Q4-2018 sell-off + Jan-2019 rebound);
    20d half-year cell = k=28 (grp,key) cross-sections ~ 6 decision dates -> few-date timing noise, not a regime.
- 23:52 di_stability2.py (cmd: cd work/verify/S1_rescore/di_stability && python -B di_stability2.py > di_stability2.log):
  * Intraday buckets FLAT confirmed: paired diff (score<-60 minus >=60) at all 8 horizons ~0, every CI spans 0
    (raw 1b -0.02%, 1d -0.06%, 5d +0.08%, 20d +0.02% [-1.55,+1.69]; excess likewise ~0).
  * Daily half-year ALL IC sign counts (Spearman on within-group pct ranks = analyze.py; offset 0 reproduces S1 half.csv):
    1d 12/21 negative, 3d 13/21, 5d 15/21, 10d 17/21 (phase-free; two-sided sign test p 0.007), 20d offset 0 18/21 but
    offset 1 13/21 (p 0.38). Intraday: 2-4 of 6 halves negative at every horizon (genuine flips).
- Repo check: git -C "<repo>" status --porcelain -> 0 lines, exit 0 (clean).

## Verdict (data-integrity lens): WEAKENED
Reproduced byte-for-byte; pipeline integrity clean for these sub-claims (no duplicate rows, sensible windows, UTC-date
daily stamps, roll gaps not the driver, inversion not a survivorship artifact). Core message "no stable POSITIVE
sub-period edge" holds and is in fact stronger than stated: every positive cell the claim cites (and the daily Asia 20d
decile) is an artifact of the arbitrary non-overlap grid phase. But three sub-claims are overstated:
(1) "half-year ICs flip sign" is false for daily 10d (17/21 negative, phase-free) -> the composite is stably weakly
    contrarian there (and 20d at S1's phase); flips are real only for daily 1d-3d and intraday;
(2) the daily bucket "inversion" is pure market timing (excess vs same-date group mean ~0 at 10d/20d), is not
    significant at 10d (+0.51pp [-0.01,+1.07]), halves at the other 20d phase (+0.45pp n.s. vs +1.38pp), and is
    absent/reversed in 2016-2020 at 10d (-0.50pp) vs +1.14pp in 2021-2026 -> it DOES depend on period;
(3) BH "0/184, 0/175" covers pooled-IC cells only; deciles were never tested by S1. Within a decile-only family the daily
    Asia 20d decile (+2.55%) passes BH q=0.10 (p 0.004 < 0.005) — it then collapses at the other phase (+0.14%).
- 23:58 di_stability3.py / di_stability4.py (same dir, python -B):
  * futures 10d decile ex-energy (drop BZ, CL, HO, NG, RB): +1.68% [-0.09,+3.53] -> energy complex (CL/HO/BZ = ~1.2pp of
    the 2.72%) is effectively one correlated bet inside 3-name legs; single-name LOO understates this concentration.
  * DATA-INTEGRITY nit: GC-FUT and MGC-FUT (gold full + micro; different Yahoo tickers GC=F/MGC=F, so S1's dedupe by ticker
    kept both) are the same underlying: score corr 0.984, 10d fwd corr 0.9945; both sit in the same top leg in 4/34
    cross-sections. Dropping MGC: +2.46% [+0.33,+4.90] -> minor, does not change conclusions.
## Framing after advisor review
- BH sub-claim: CONFIRMED and stronger than stated (cited cells fail BH in every family incl. decile-only; the only
  within-family survivor, daily Asia 20d, is a phase artifact). S1's default keys[::m] phase happened to be the most
  favourable of 12 for futures 10d (luck of the default, not cherry-picking).
- The 10d IC (17/21 halves negative) and the 10d tail-bucket reversal in 2016-2020 are not contradictory: rank IC uses
  the whole distribution and is dominated by the timing component; the <-60 vs >=60 mean difference on winsorized raw
  returns hinges on a few crisis months. Treat the IC sign count as the robust result, the tail buckets as noise.
- Joins / look-ahead not re-checked here: cite verify_S1_rescore_di.md (J1 0 mismatches, entry strictly after decision,
  fwd returns exact). Not re-scored: used S1's cached scores (determinism shown by di/ and stats/ verifiers).
