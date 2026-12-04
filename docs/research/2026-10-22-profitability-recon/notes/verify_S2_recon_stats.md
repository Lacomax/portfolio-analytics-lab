# verify S2_recon (statistics lens): FINAL

**Verdict: WEAKENED.** The numbers reproduce exactly, and the conclusion holds. A control group of entries made on
clean, fully completed frames backs it independently.

The verdict is "weakened" rather than "confirmed" because three parts of the claim are stated more precisely than the
evidence supports:
- "At least 38" is not a floor.
- The headline CI is the narrowest of the reasonable schemes.
- -400.26 is 85% one trade.

The 6% gate-flip figure also undercounts the forming bar's effect on entries. Adding the EU 4h partial-frame excess
brings the entry-side effect to about 13–15% of the 1h/4h loss (see the EU excess section below). That is still far
from explaining the loss.

## Claim under test
Of the 551 live entries on 1h/4h symbols, at least 38 (6.9%) would NOT have passed the score/quality gate on bars
completed at entry time. Those entries lost -400.26 net, 4.9% of the -8,132.83 ledger. The 513 entries that also
qualify on completed bars lost -6,296.77, 94% of the 1h/4h loss. Therefore incomplete-bar data cannot explain the loss.
Stated CI: [4.1, 10.2] (cluster bootstrap over 365 clusters), day CI [3.5, 10.8].

## What I ran
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/S2_recon/
It holds copies of the S2 scripts. `s2_replay.py` is byte-identical. In `s2_analyze.py` and `s2_extra.py` I changed only
the output path, to verify/S2_recon/out. Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe". cwd = work dir.

1. `-B s2_replay.py 4` took 236 s: 231 symbols, 686,267 rows, 14,695 runs, 551 trades, 17,095 scorer calls, the same
   as S2.
2. `-I s2_analyze.py > out/analyze.txt` and `-I s2_extra.py > out/extra.txt`, then a diff against S2's out/:
   - Sections A and C–G, which carry every number in the claim, are **identical**.
   - Only section B (the 20K stratified sample) differs. It depends on row order, and row order changes with the
     imap_unordered completion order. B is not part of this claim.
   - extra.txt differs only in the pandas index labels.
3. `-B v_lag.py 4` (new) recomputes S_comp(entry) for the 551 trades only, with a bar-PUBLICATION lag L in
   {0, 5, 10, 15, 30, 60} min. Bars count as available only if end_eff <= entry - L, and the window start stays at
   entry. Output: out/trades_lag.parquet. L=0 reproduces S2's s_comp_entry and q_comp_entry exactly.
4. `-I v_stats.py > out/v_stats.txt` (new) covers effective N, rate CIs under 6 schemes, P&L fragility, the noise-margin
   band, the frame-attribution check with the clean-frame control group, and the lag table. Seed 20261022, B=4000.
5. `-I v_cgm.py` (new) computes analytic one-way and two-way (Cameron–Gelbach–Miller) cluster-robust SEs.
6. Independent recount from data/exports/trades.parquet plus ohlcv/universe.parquet:
   - 892 trades = 551 (1h/4h) + 341 (5m). Ledger -8,132.83; 1h/4h -6,697.03; 5m -1,435.80.
   - The 551 1h/4h trades fall into 365 clusters, 30 days and 85 symbols.
7. The gate spec matches the code: entry_filters._common_entry_checks plus config.yaml.
   - CON/HYB/SMT/CVR require GOOD quality and |score| >= 45. MAX entry_stock requires GOOD and >= 40.
   - MET-FUT is CRYPTO_FUTURES, not CRYPTO, so MAX uses the 40 threshold for it.
   - No min_score or min_quality change between 2026-03-08 and HEAD.
   - The VIX penalty was inactive: ^VIX stayed below 25.

## Results

### Effective N
The 38 not-ok entries come from 23 clusters, 14 symbols, 13 days and 21 scan moments (15-minute chaining across
symbols). MET-FUT alone accounts for 11 of the 38.

### CI for the 6.9% rate (95%)

| Scheme | CI | Design effect | Effective N |
|---|---|---|---|
| Cluster_id bootstrap | [4.0, 10.1] | 2.1 | 262 |
| Day bootstrap | [3.6, 10.7] | 2.9 | |
| Symbol bootstrap | [3.2, 10.4] | 3.0 | |
| Analytic two-way CGM (day + symbol) | [3.0, 10.8]; t29 [2.8, 11.0] | 3.4 | |
| Pigeonhole day x symbol bootstrap (conservative) | [1.8, 13.8] | | |
| iid Wilson | [5.1, 9.3] (too narrow) | | |

S2's headline CI [4.1, 10.2] is the narrowest reasonable scheme. Its own day CI [3.5, 10.8] is close to the two-way CGM
interval, so the honest range is about [3, 11]%.

Class-level Clopper-Pearson intervals:
- EU 4h, 2/337: [0.07, 2.1]%. S2's percentile bootstrap [0.0, 1.5] is degenerate with only 2 events.
- Non-EU, 36/214: [12.1, 22.5]%.

### "At least 38" is not a strict lower bound
- 6 of the 38 flips are quality fails and 32 are score-only.
- Replication noise on complete frames: |S_live - S_rep| < 2 on 94–97% of rows, but p99 is 7–12 points. 13 of the 38
  sit within 3 points of the threshold.
- Robust count (|S_comp| < threshold - delta):

  | delta | Robust not-ok |
  |---|---|
  | 1 | 35 (6.4%) |
  | 2 | 33 (6.0%) |
  | 3 | 25 (4.5%) |
  | 5 | 23 (4.2%) |

- Loose count (|S_comp| < threshold + delta): delta 2 gives 46 (8.3%); delta 5 gives 75 (13.6%).
- Publication lag raises the count. L=10 (S2 itself measured a Yahoo delay of about 7 minutes) gives 50 (9.1%), and
  L=15 gives 54 (9.8%):

  | Lag L (min) | Not-ok | Rate | EU 4h not-ok |
  |---|---|---|---|
  | 0 | 38 | 6.9% | 2 |
  | 5 | 42 | 7.6% | 5 |
  | 10 | 50 | 9.1% | 11 |
  | 15 | 54 | 9.8% | 12 |
  | 30 | 58 | 10.5% | 13 |
  | 60 | 62 | 11.3% | 14 |

- A fair band is about 6–10% (33–54 entries), not "at least 6.9%".

### -400.26 (4.9% of the ledger) is fragile
- One trade, CARVER MES-FUT on 2026-04-20 at -338.74, is 85% of it. Without that trade the not-ok total is -61.52,
  which is 0.8% of the ledger.
- Per trade, not-ok entries were no worse than ok entries: mean -10.53 vs -12.27, median -0.96 vs -4.43.
- Bootstrap CI of the not-ok share of the 1h/4h loss:

  | Scheme | CI | P(share > 20%) |
  |---|---|---|
  | Cluster | [-4, 24]% | 0.05 |
  | Day | [-7, 29]% | |
  | Symbol | [-4, 47]% | 0.11 |

### The 94% is robust across specifications
The share of the 1h/4h loss coming from entries that do qualify on completed bars:

| Specification | Ok entries' share |
|---|---|
| Lag L = 0–60 min | 89.7–94.0% |
| Robust delta <= 5 | 92.4–98.3% |
| Loose delta 3 | 85.0% |
| Loose delta 5 | 84.3% |
| Loose delta 10 (extreme) | 73% |

Even if all of the 5m loss (-1,436) were blamed on forming bars, entry selection on incomplete bars would explain at
most (1,436 + 687) / 8,133 = 26% of the ledger loss (worst lag case).

### Clean-frame control group
- Frame attribution check: S2's backward 30-minute merge picks a row whose score equals the entry's signal_score in
  344 of 348 in-window entries. Score-matched re-attribution changes only 3 frames.
- CLEAN group: entries where the live frame was complete_current, so every entry input was a completed bar.
  - 171 entries in 105 clusters, 0 not-ok.
  - Net -3,425.60, which is 51% of the 1h/4h loss. Mean ret_net -1.19%, win rate 18%.
- PARTIAL group: 137 entries, mean -0.96%, net -2,030.
- By class:

  | Class | CLEAN mean ret_net (n) | PARTIAL mean ret_net (n) |
  |---|---|---|
  | EU 4h | -1.39% (117) | -2.36% (54) |
  | ASIA 1h | -0.74% (39) | -0.13% (28) |
  | EM 1h | -2.18% (7) | -0.40% (10) |
  | FUT 4h | +0.26% (8) | +0.07% (45) |

- PARTIAL minus CLEAN:
  - EU 4h: -0.98 pp, cluster CI [-2.42, +0.33], day CI [-2.22, +0.10].
  - ALL: +0.23 pp, CI [-0.62, +1.06].
  - Class-stratified: -0.19 pp.
  - Non-EU by cluster: +0.73 pp, CI [+0.02, +1.44]. This is 1 interval out of 6 and fails under day clustering, so it
    is not meaningful.
- Conclusion: the strategy loses about 1.2% per trade even when no forming bar touched the entry. In EU 4h, partial
  frames are not significantly worse.

### EU 4h partial-frame excess (`v_eu_excess.py`, output in out/v_eu_excess.txt)
- On a USD-per-trade basis (all 171 EU in-window CLEAN/PARTIAL trades), PARTIAL averages -27.75 per trade against
  -18.98 for CLEAN. The excess is -473.94 in total, or about -448 after removing the 2 EU flips' own excess.
- On a return x notional_usd_true basis, 91 EU trades drop out because notional_usd_true is NaN for them ("registry FX
  wrong"; ret_net_pct has no NaN). On the remaining 38 PARTIAL vs 89 CLEAN trades the excess is -632.56. Cluster CI
  [-1401, +32]; day CI [-1993, +194]. Not significant.
- Upper estimate of the entry-side forming-bar effect: the 38 flips plus the EU partial excess give about -850 to
  -1,033, which is **12.7–15.4% of the 1h/4h loss**.
- This is an upper bound, not a causal estimate. Partial EU frames fall at particular times of day, so the gap can
  also be a timing effect.

## Scope caveats (these do not change the verdict)
- The claim covers 1h/4h only, which is 82% of the ledger. The 5m trades (-1,436) cannot be measured.
- The 203 pre-window entries have no frame information.
- Exits and the other gates are not covered: signal-aware exits, ATR stops and targets, ER, R:R, A2/A3.
- The counterfactual earnings of a bot trading on bar close are not measured.

## Guardrails
- Final `git status --porcelain` on the repo: empty (see return).
- Nothing in the repo was touched. All outputs are in verify/S2_recon/out.
