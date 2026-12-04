# verify F3_signals — "score behaved contrarian" claim — data-integrity lens

Verifier: verify/F3_signals/di_contrarian. Started 2026-10-22 ~22:50 local.
Work dir: recon/work/verify/F3_signals/di_contrarian/ (copies of F3 scripts; originals untouched; original logs in orig/).
Python: tradebot env, `-B`, PYTHONIOENCODING=utf-8.

## Claim under test
In this regime the score behaved contrarian: direction-signed returns fall as |score| rises (|score|>=65: 1d signed raw -0.31% [-0.53,-0.06], excess -0.22% [-0.36,-0.06]; |score|<15 +0.045%); within score<0 the 1d pooled excess IC is -0.084 [-0.131,-0.038]; STRONG_SHORT signed excess 1d -0.24%; non-overlap |score| vs signed excess 1d -0.030 [-0.079,+0.013] n.s.

## Progress log
- (in progress)
- 22:55 REPRODUCTION (full chain, re-executed, not re-read). In di_contrarian/ (copies pointed at LOCAL panel/skip files):
  1. `f3_skip_hourly.py` -> 502,238 rows, sum n 3,647,641 = DB SKIP total (read-only DB).
  2. `f3_panel.py` -> panel_hourly.parquet 66,315 x 53; `pd.testing.assert_frame_equal` vs F3's panel: IDENTICAL; log identical modulo timing.
  3. `f3_ic.py` -> f3_ic.log byte-identical to F3's (incl. §F score<0 1d IC_ex -0.0839 [-0.1308,-0.0381] n=2977; STRONG_SHORT 1d signed_ex -0.236).
  4. `f3_filters.py` -> f3_filters.log and filters_score_bands.csv byte-identical (|score|>=65 1d raw -0.314 [-0.53,-0.06], ex -0.219 [-0.36,-0.06]; [0,15) +0.045).
  => Numbers reproduce exactly. Next: data-integrity probes (dupes, futures/roll, entry-print, ts alignment, date concentration).
- 23:10 PROBES: `probe_contrarian.py > probe_contrarian.log` (di_contrarian/). Key results (1d; CIs day-block bootstrap B=2000 seed 12345; L=2 hourly sets, L=1 daily set D):
  - P0 sanity: 0 dup (symbol,ts_utc)/(symbol,hr); entry_delay_h > 0 on all 66,315 rows (no look-ahead); manifest: all ts UTC bar-start.
  - P1 band |score|>=65 vs weighting:
    - F3 exact (hourly overlapping samples): raw -0.314 [-0.531,-0.059], ex -0.219 [-0.361,-0.057]; top-bottom ex -0.238 [-0.394,-0.051].
    - + yahoo dedupe / + drop CFD: unchanged (CFD has no |score|>=65 rows).
    - equities only (drop futures+CFD): ex -0.143 [-0.318,+0.018], top-bottom ex -0.143 [-0.350,+0.064] -> n.s.
    - 1 obs per symbol-day per band: raw -0.143 [-0.342,+0.096], ex -0.082 [-0.225,+0.074]; profile non-monotonic -> n.s.
    - F3's own primary non-overlap daily set D: raw -0.304 [-0.709,+0.082], ex -0.188 [-0.471,+0.085]; bands 0-55 flat (-0.006,+0.048,+0.055,+0.031,-0.010) -> n.s., not monotone.
    - by group: EU ex -0.262 [-0.485,-0.045]; futures ex -0.484 [-0.792,-0.161]; US OPPOSITE sign ex +0.238 [-0.150,+0.552]; Asia n.s.
    - hourly weighting puts 4,929 EU rows vs 1,137 US rows in the top band (EU 4h scores frozen for hours; futures ~23h/day), vs ~900 symbol-days each.
  - P3 jackknife: band65 raw LODO [-0.354,-0.233]; dropping 2026-05-05 + 05-14 -> raw -0.184 [-0.338,+0.017] (n.s.), ex -0.132 [-0.240,-0.004].
  - P2 score<0 IC composition: pooled -0.0839 reproduced; within (date x group) bucket mean -0.059 [-0.111,-0.003] (n-wtd -0.064 [-0.102,-0.022]); re-demeaned within score<0 -0.071 [-0.113,-0.025]; per group all negative (EU -0.078, US -0.093 sig, FUT -0.080, ASIA -0.022); leave-one-group-out -0.071..-0.090 all sig; LODO [-0.093,-0.069]; drop 2 days -0.077 [-0.114,-0.040]. score>0 within-bucket +0.034 n.s.
  - P4 roll/futures: drop roll_span_1d: IC -0.083, band unchanged; drop futures: IC -0.086 (sig). 44 equity 1h moves >12% (earnings-type US opens, CTEV, NUAI, 9984.T...) - plausible real moves, winsorized 1/99.
  - P5 dividends: price-only IC -0.087, band -0.312/-0.216 -> div factor not a driver (tr-r mean 2-3 bp).
  - P6 labels: STRONG_SHORT = score <= -40, SHORT -40..-15, NEUTRAL +-15, consistent across groups; CFD scorer never emits SHORT/STRONG_SHORT in D.
  - P7 entry print: entry at CLOSE of entry bar: IC score<0 -0.077 [-0.122,-0.027]; first-hour-only IC -0.033 n.s. -> not an entry-print artifact.
  - STRONG_SHORT 1d signed excess (D): -0.236 [-0.425,-0.016] (claim gave no CI); no single group significant (EU -0.20, US -0.60, FUT -0.09, ASIA +0.22).
- 23:15 EXTRA `probe_vol.py > probe_vol.log`: within score<0, Spearman(score, ATR%) = -0.24 (most bearish = most volatile), but the partial IC controlling for ATR rank is -0.075 [-0.118,-0.031]; by vol tercile -0.044 (n.s.), -0.118, -0.079 -> not just a vol/beta tilt.
  Top-band composition: D (non-overlap) EU 611 / FUT 141 / ASIA 98 / US 61; hourly U EU 4,929 / FUT 2,282 / US 1,137 / ASIA 560; hourly rows per symbol-day in the band: FUT 8.0, EU 5.5, ASIA 3.4, US 1.3.

## Verdict: WEAKENED (reran: yes)
- Reproduction exact (full chain re-executed; panel assert_frame_equal; logs byte-identical). No data-integrity defect found: no dupes beyond the known yahoo-ticker pairs (removing them changes nothing), no look-ahead (entry strictly after signal on all rows), UTC throughout, labels consistent (+-15/+-40 cuts), dividend factor, futures roll windows and the entry-bar print do not drive the results.
- ROBUST part: within score<0 the 1d IC is negative under every spec tried (pooled -0.084; within date x group -0.059 [-0.111,-0.003]; re-demeaned -0.071; leave-one-group-out, LODO, roll/futures exclusion, price-only, entry-at-close, ATR-partial all ~ -0.07..-0.09 and significant). The within-bucket version is about 30% smaller with a lower bound near 0. Given 40+ exploratory tests it is only marginal.
- FRAGILE part: "direction-signed returns fall as |score| rises". The significant |score|>=65 band numbers rely on overlapping hourly-sample weighting, which gives futures about 6x and EU about 4x the per-symbol-day weight of US. With one observation per symbol-day (-0.14 raw / -0.08 excess) and on F3's own primary non-overlap daily set (-0.30 [-0.71,+0.08] / -0.19 [-0.47,+0.09]) the band is not significant and the profile is not monotone (D: bands 0-55 are flat). The effect sits in EU and futures; US stocks show the opposite sign (+0.24 excess, n.s.). Excluding futures, the excess version is n.s. Dropping 2 days (05-05, 05-14) makes the raw band n.s.
- STRONG_SHORT -0.24% reproduced, CI [-0.425,-0.016] (marginal; no single group significant).
- Conclusion "no positive edge, not a tradeable reversal" stands.
- Refinements: (1) on D the |score|>=65 point estimate holds (-0.30 raw vs F3's -0.31). Only the significance and the monotone ordering depend on the hourly-overlap weighting, so this is not an artifact claim. The symbol-day collapse (-0.14) is a sensitivity check, not a corrected estimate: a symbol-day enters the band if ANY hour reached 65, which pulls in briefly-extreme US names. (2) The US top band is an n.s. point estimate of opposite sign (+0.24 excess). D's top band has only 61 US rows vs 611 EU, so the primary sample says little about US.
- Repo hygiene: `git -C ".../Personal/Tradebot" status --porcelain` -> empty, exit 0 (23:18 local).
