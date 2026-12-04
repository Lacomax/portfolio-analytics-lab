# Verify F1_trades slice claim — data-integrity lens (WIP)

Claim: 0 of 49 ex-ante slices survive BH q=0.10 for gross/net/excess > 0 (min q_BH 0.999, BY 0); smallest one-sided p 0.122 (CARVER); 20/49 positive point estimates; only credible effect negative (MAX gross q_BH 0.051, excess q_BH 0.011 / q_BY 0.048).

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F1_trades/
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, run from that dir.

## Step 1 — re-execution (done)
- Copied f1_common.py + slices.py unchanged (md5 identical), changed ONLY `W` in the copy of f1_common.py to the verify dir so the original outputs are not overwritten.
- Ran `python -B slices.py > slices.log` (15 s). `diff` vs original slices.log and slices_all.csv: byte-identical.
- v0_family.py: all cited numbers reproduce: m=49; min p_pos_gross 0.1223 (CARVER); min q_BH gross/net/excess pos = 0.9990 / 1.0000 / 0.9998; min q_BY = 1.0; 20/49 positive gross point estimates (10 excess, 3 net); 0 slices nominal p<0.10 for gross>0, excess>0 or day-clustered gross>0. MAX: p_neg_gross 0.0010 (q_BH 0.0508, q_BY 0.228); p_neg_excess 0.0002 (q_BH 0.0108, q_BY 0.0484).

## Step 2 — integrity checks (v1_integrity.py -> v1_integrity.log) (done)
- trades_f1 vs DB `trades` (opened ?mode=ro): 892/892 ids, 0 mismatches on portfolio/symbol/direction/prices/shares/pnl/fees/signal_score; sums -3,903.95 / 4,228.88 / -8,132.83.
- 0 duplicate ids, 0 duplicate (portfolio,symbol,entry_ts), 0 overlapping holds per (portfolio,symbol).
- ret_gross_pct == sign*(exit/entry-1)*100 == pnl_gross/notional*100 (max diff 1e-14); ret_net consistent; no NaN.
- Entry window 04-15 05:37 -> 05-22 17:41 UTC; exits to 05-27 04:10. No holding <= 0.
- signal_score == ENTRY-decision score on all 385 joinable trades (no score look-ahead); 0 sign/direction conflicts; no |score|<40.
- Clusters: no NaN keys (factorize -1 bug not triggered); 410 union comps, largest 23 trades (one EU scan 04-27); no giant component.
- Label issue: all 288 EU trades use Europe/Paris clock (exchange_tz in registry = Paris for all EU) -> .HE/.AT (+1h) and .LS/.IR (-1h) hour buckets off by one hour.

## Step 3 — alternative specifications (v2_altspecs.py -> v2_altspecs.log, v2_family_<variant>.csv) (done)
Command: cd work/verify/F1_trades && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B v2_altspecs.py > v2_altspecs.log  (17 s)
Harness rebuilds the 49-slice family exactly as slices.py; sanity: p-values equal the published ones to 1e-16 for gross/net/excess.

| variant | m | min one-sided p (gross>0 or as noted) | min q_BH pos | BH q=.10 pos survivors | negative BH survivors | MAX p_neg / q_BH / q_BY |
|---|---|---|---|---|---|---|
| S0 baseline gross (ucl) | 49 | 0.122 CARVER | 0.999 | 0 | MAX | 0.0010 / 0.051 / 0.228 |
| S0 baseline excess | 49 | 0.177 CARVER\|EU | 0.9998 | 0 | MAX | 0.0002 / 0.011 / 0.048 |
| S1 iid gross (anti-conservative) | 49 | 0.068 Fri | 0.9998 | 0 | 7 (MAX, APAC, 14-15h, Tue, VIX>18.4, HYB\|EU, MAX\|APAC) | 0.0002 / 0.008 / 0.036 |
| S2 cluster_id gross / excess | 49 | 0.115 / 0.176 | 0.9998 | 0 | gross MAX; excess MAX, 14-15h, HYB\|EU, MAX\|EU | excess 0.0001 / 0.003 / 0.012 |
| S3 day clusters gross / excess | 49 | 0.145 / 0.199 | 0.989 / 0.996 | 0 | **none** | gross 0.011 / 0.375 / 1.0; excess 0.0037 / 0.180 / 0.81 |
| S4 partial legs merged gross | 49 | 0.132 Fri | 0.998 | 0 | MAX | 0.0018 / 0.086 / 0.385 |
| S4 partials net (leg fees omitted) | 49 | 0.404 | 1.0 | 0 | 28 | — |
| S4 partials excess | 49 | 0.202 | 0.9996 | 0 | MAX | 0.0004 / 0.018 / 0.080 |
| S4b partials + iid gross | 49 | **0.048 Fri** (only nominal p<.05 anywhere) | 0.9997 | 0 | 5 | 0.0003 / 0.016 / 0.070 |
| S5 EU tz-fixed hours gross | 50 | 0.122 CARVER | 0.999 | 0 | **MAX + 14-15h local (q 0.085)** | 0.0010 / 0.052 / 0.233 |
| S5 EU tz-fixed hours excess | 50 | 0.177 | 0.9998 | 0 | MAX, **14-15h (q 0.017, BY 0.077)**, MAX\|EU | 0.0002 / 0.011 / 0.050 |
| S6 stale paper entries dropped (121) gross | 46 | 0.154 CARVER\|US | 0.9985 | 0 | MAX, VIX>18.4 | 0.0022 / 0.050 / 0.223 |
| S7 USD per trade FX-corrected | 49 | 0.168 Fri | 0.9998 | 0 | 13 (MAX not among them) | 0.102 / 0.226 / 1.0 |
| S8 winsorized 1/99 gross | 49 | 0.171 CARVER\|US | 0.9989 | 0 | MAX | 0.0011 / 0.052 / 0.234 |

- Partial legs (the only integrity bias that DEPRESSES returns of potential winners): 153 legs into 153 trades (+1,664 gross; only 12 legs decision-validated). Pooled -0.115 -> -0.112. CARVER +0.261 -> +0.195 (p 0.166), HYBRID -0.324 -> -0.235. No positive survivor.
- EU tz fix: 61 EU trades re-clocked (.HE 42, .LS 10, .AT 9); 44 hour-bucket changes; >=16 bucket becomes testable (m=50).

## Step 4 — bounds and stale-entry check (v3_bounds.py -> v3_bounds.log) (done)
- BH q=0.10 with m=49 needs p_(1) <= 0.00204. CARVER would need mean >= +0.65%/trade (now +0.26, SE 0.224): +70 pp in total. Spread over the 26 unobservable pre-04-28 CARVER partial legs, that is +2.70 pp per parent position. The observed shift on CARVER positions with partials is -0.33 pp (max +1.19). SMART would need +4.6 pp and HYBRID +15.2 pp per unobserved leg. Not plausible.
- CARVER|EU's +0.57% is ALL stale-entry trades: 24 trades with paper entry outside the 1h bar range average +1.95%; 34 valid-entry trades average -0.40%. CARVER overall without stale entries: +0.014% (p 0.47).
- Negligible/not run: missing CARVER UNH TARGET close (+$15, one trade); 19 open positions at shutdown (one EU scan batch ≈ 1 cluster, unrealized +$110 vs $143 entry commissions).

## Verdict draft
- Main claim (no positive gross/net/excess slice survives BH; none nominally significant under clustered tests) CONFIRMED and robust across 15 alternative specs. The best positive candidates are partly data artifacts (stale EU paper entries).
- Refinements:
  - Effective m = 48 (MET-FUT symbol = MET_FUT venue).
  - Under iid SEs (anti-conservative), Friday entries reach nominal p 0.068, or 0.048 with partials; q_BH stays at 1.0.
  - "Only credible effect is negative: MAX" is FRAGILE:
    - MAX gross q_BY 0.228, so it is not BY-robust.
    - With day clusters, nothing negative survives (MAX excess q_BH 0.18, gross 0.375).
    - With partials, excess q_BY 0.080.
    - After the EU timezone correction, entries at 14:00-16:00 exchange-local time also survive BH (gross q 0.085, excess q 0.017), so "only MAX" holds only under the mis-clocked labels.

## Final verdict: CONFIRMED (reran = true)
- No integrity correction produces a positive survivor. The MAX negative survives every integrity correction: partials, the timezone fix, the stale-entry drop and winsorizing.
- MAX loses significance only under two statistical-spec choices, day clusters and USD terms. It is still clustering-dependent, so that point is carried in the corrected claim.
- "Only MAX" fails after the timezone fix, but in the conservative direction: the fix adds a second negative slice.
- The only DB access was the `trades` table, opened ?mode=ro, to cross-check the export.
- `git status --porcelain` on the repo returned empty.
