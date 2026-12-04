# verify F1_trades — statistics lens (adversarial)

Claim under test (F1_trades): 0 of 49 pre-specified ex-ante slices survive BH q=0.10 for gross/net/index-excess > 0
(min q_BH 0.999; BY 0); smallest one-sided p = 0.122 (CARVER); 20/49 positive point estimates; only credible effect
negative: MAX gross q_BH 0.051, excess q_BH 0.011 (q_BY 0.048).

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F1_trades/stats_lens
(subfolder, because another verifier already writes into verify/F1_trades/ directly)
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B

## Step 1 — exact re-run (DONE)
- Copied slices.py + f1_common.py; only change: W -> stats_lens folder (outputs written there).
- `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -B slices.py > slices.log` (15 s).
- slices.log and slices_all.csv are BYTE-IDENTICAL to the originals (diff/cmp clean). m=49, 410 union clusters,
  gross_pos/net_pos/excess_pos survivors 0, MAX gross_neg q_BH 0.051, MAX excess_neg q_BH 0.011 / q_BY 0.048.

## Step 2 — same 49-slice family, 22 alternative specs (alt_specs.py -> alt_specs.log, alt_specs_summary.csv)
Command: cd stats_lens && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B alt_specs.py > alt_specs.log  (13 s)
Family rebuilt independently; 49/49 slices match slices_all.csv n and mean exactly.
Specs: inference iid / cluster_id / union (baseline) / symbol / day / two-way ucl x day / two-way symbol x day;
outcomes gross %, net %, excess (beta=1), position-level incl. 153 partial legs (+1,664 gross; F1 decomp.py merge),
optimistic position-level net (partial commissions not deducted), winsorized gross 2.5/97.5, USD pnl_gross.

### Positive side (more liberal specs can only lower p)
- BH q=0.10 and BY survivors for "mean > 0": 0 in ALL 22 specs (gross, net, excess, partials, USD, winsorized).
- min one-sided p: baseline 0.122 (CARVER); cluster_id 0.115 (CARVER); symbol 0.130; day 0.145; two-way 0.145-0.151.
  Liberal specs: iid gross 0.068 (Friday entries); iid winsorized 0.083 (Fri); cluster_id + partials 0.091 (Fri);
  iid + partials 0.048 (Fri, the ONLY p<0.05 anywhere; Friday has only 6 entry-day clusters; q_BH 0.9997).
  Net: min p 0.40 in every spec (3-4 of 49 positive estimates). Excess: min p 0.148-0.221. USD: min p 0.169.
- => "0 survivors" robust. "Not nominally significant" holds under every clustered spec; only the (inappropriate) iid
  + partial-legs spec gives one nominal p<0.05 (Friday, 0.048).
- "min q_BH = 0.999" is mechanical: BH q-values are capped by the family's largest p (MAX p_pos 0.999).
- 20/49 positive estimates reproduced (21 with partials; 10 excess; 3 net).

### Negative side (MAX) — more conservative specs
| spec (49-slice family) | MAX p_neg | q_BH one-sided | q_BY | q_BH two-sided | q_BH combined +/- (m=98) |
|---|---|---|---|---|---|
| gross, union cl (claim) | 0.0010 | 0.051 | 0.228 | 0.102 | 0.102 |
| excess, union cl (claim) | 0.0002 | 0.011 | 0.048 | 0.022 | 0.022 (BY 0.112) |
| gross, day cl (G=22, df=21) | 0.0109 | 0.375 | 1.0 | 0.750 | 0.750 |
| excess, day cl | 0.0037 | 0.180 | 0.808 | 0.361 | 0.361 |
| gross, symbol x day | 0.0117 | 0.392 | 1.0 | 0.785 | 0.785 |
| excess, symbol x day | 0.0039 | 0.180 | 0.797 | 0.361 | 0.361 |
| pos-level gross incl partials, union | 0.0018 | 0.086 | 0.385 | 0.172 | 0.172 |
| pos-level gross incl partials, day | 0.0149 | 0.475 | 1.0 | 0.951 | 0.929 |
- Under day clustering NO slice survives BH 0.10 in either direction (gross or excess).
- Union clusters are nested in entry days (0/410 span >1 day), so two-way ucl x day == day clustering.
- port_family.py (m=5 portfolios only): MAX excess survives even with day clusters (q_BH 0.018, q_BY 0.042,
  two-sided 0.037); MAX gross day-cl q_BH 0.054 one-sided, 0.109 two-sided. So MAX-negative is credible within a
  5-portfolio question, but not as a 49-slice-family BH survivor once same-day dependence is clustered.

### Effective N / autocorrelation (Part C of alt_specs.log)
- ICC of gross return by entry day = 0.122 (~30 trades/day) -> Kish deff ~4.5. N_eff (gross, ALL 892): cid 500,
  union 367, symbol 329, day 183, symbol x day 171. MAX 154 -> union 113, day 70.
- Lag-1 autocorrelation of pooled daily mean gross (30 entry days) = +0.37 (SE ~0.18); CARVER +0.35 (LB5 p 0.007),
  CON +0.35, MAX +0.03, SMART +0.04. Positive serial correlation means even day clustering overstates N for the
  pooled/CARVER/CON tests -> strengthens the positive-side null; MAX shows none, so day clustering is adequate there.

## Verdict: WEAKENED (positive half confirmed; MAX "credible negative" clause fragile)
- Confirmed and robust: 0 of 49 slices survive BH or BY at q=0.10 for gross, net or index-excess > 0 under all 22 specs.
  - No clustered spec reaches one-sided p < 0.05.
  - The smallest clustered p is 0.091 (Friday entries, cluster_id + partial legs); that slice has only 6 entry days.
  - For full-close gross, the min p ranges from 0.115 to 0.151 across cid, union, symbol, day and two-way clustering.
  - The only p < 0.05 anywhere is Friday at 0.048, under iid + partials. iid is inappropriate here (union-cluster N_eff 367 of 892).
  - The day-level autocorrelation (+0.37) makes even the clustered p-values optimistic.
- CARVER nuance: the claim's evidence says positive candidates fail robustness, which is overstated for CARVER.
  - Its point estimate stays positive in both halves (H1 0.192, H2 0.390) and after dropping the top 3 clusters (0.069).
  - CARVER|EU (0.037) and CARVER|US (0.030) also stay positive after drop-top-3.
  - CARVER fails on significance instead (p 0.115–0.18 across specs, including partials).
  - F1 also documents that its dollar gain comes from CME futures, and that its return is −0.34 pp per trade lower at real IB fills.
- CI method: the percentile cluster bootstrap matches the CR1 t (CARVER CI [−0.17, +0.70] with p = 0.12). Small-G undercoverage
  matters only for cells with G near 15, and none of those are near significance. The CI method does not drive the result.
- Fragile: "only credible effect is negative: MAX gross q_BH 0.051, excess q_BH 0.011, q_BY 0.048".
  - These hold only with one-sided union-cluster SEs.
  - With day clustering (ICC 0.12; the union clusters are nested within days), MAX gross q_BH is 0.375 and excess q_BH is 0.180. Nothing survives in either direction.
  - With two-sided testing on union clusters, MAX gross q_BH is 0.102.
  - MAX stays nominally negative (one-sided p 0.011 gross, 0.004 excess under day clustering). It is the most negative portfolio in every %-return spec (gross −0.53, excess −0.60, net −1.08, partials −0.51, winsorized −0.51). In USD per trade, HYBRID (−7.64) is worse than MAX (−5.66; iid p_neg 0.08).
  - MAX stays credibly negative in index-excess terms only within a 5-portfolio family (day clusters: q_BH 0.018, q_BY 0.042).
- Caveat no spec can fix: the data are one six-week, rising-market regime, with ~70–180 effective observations per slice.
- git status --porcelain on the repo: empty (checked after the runs).
