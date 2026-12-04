# Verifier: R3_evidence claim "max DD < 10% forces vol 4-6% => ~4-6%/yr; 15-25%/yr incompatible"
Lens: data-integrity (re-execute, windows, label/number consistency, look-ahead). Started 2026-10-22.
Work dir: recon/work/verify/R3_evidence/maxdd/ (copies of mc_maxdd.py, mc_targets.py + orig_* outputs).

## Log
- Copied scripts (md5 identical to originals) and original outputs (orig_*).
- RE-RUN 1: `cd work/verify/R3_evidence/maxdd && C:/Users/user/anaconda3/python.exe -I mc_targets.py` (46 s)
  -> stdout BYTE-IDENTICAL to original mc_targets_stdout.txt (diff empty).
- RE-RUN 2: `... -I mc_maxdd.py --paths 10000 --seed 7 --rf 0.02 --thr 0.10` (5m13s, numpy 2.2.6 base Anaconda)
  -> all 18 stdout tables identical; CSV 270 rows, 0 duplicate keys, max |diff| = 0.0 on every numeric column.
- Variant spread (gauss/t4/t4reg) on P(mdd<10%): max 0.045 over all 90x3 cells (S1.0 vol6% 10y: 0.753/0.741/0.708);
  <= 0.023 in the cited 5y cells (S0.5-0.7, vol 4-8%). "within ~0.03" OK for cited cells, slightly loose globally.
  NOTE: all 3 variants lack persistence > 1 month (t4reg multiplier iid by month) -> agreement is not a robustness test.
- RE-RUN 3 (seed check): `seed101/mc_maxdd.py --paths 10000 --seed 101 --rf 0.02 --thr 0.10` vs seed 7: 270 cells,
  max |dP| = 0.017, max |z| = 2.73, 3.3% of cells |z|>2 (~5% expected) -> pure MC noise. Cited cells stable
  (t4 5y: S0.5 v6% 0.677/0.688; S0.7 v6/8/10% 0.768/0.776, 0.416/0.419, 0.163/0.161).

## Alternative specifications (independent code, work/verify/R3_evidence/maxdd/vmdd_alt.py)
cmd: `C:/Users/user/anaconda3/python.exe -I vmdd_alt.py --paths 10000 --seed 2026` (1.5 min, 1 process)
stdout: vmdd_alt_stdout_seed2026_final.txt ; CSV: vmdd_alt_results_seed2026.csv
(first full run lacked the -0.99 return clip -> NaN in one Block E cell (25% @ S1.0, vol 23%: a t4 draw < -100%/day);
 fixed with the same clip as mc_maxdd.py; blocks B-G unchanged.)

F. Fine vol grid (t4 iid, 5y). Vol at which P(maxDD<10%) = 0.8 / 0.7:
   S=0.5: 5.4% / 6.0%  -> arithmetic total 4.7% / 5.0%/yr
   S=0.7: 5.8% / 6.4%  -> arithmetic total 6.1% / 6.5%/yr
   => precise band: vol ~5.4-6.4%, total ~4.7-6.5%/yr (excess 2.7-4.5%). Claim's "4-6%" is rounded low;
      at vol 4% P is 0.96-0.98 (well above 0.7-0.8). Not material.
E. Independent re-implementation of mc_targets cells (seed 2026): 15%@S1.0 vol13%: P(mdd<10%,5y)=0.052 (claim 0.05),
   median mdd 15.6% (claim 15.6%), P(mdd<15%,5y)=0.45; 15%@S0.7: median mdd 24.9% (claim 25.1%); 20%@S1.0: 21.5%;
   25%@S1.0: 27.0%. CAGR check: median 5y CAGR 15.3% @S1.0 (arith drift is per-day simple => compounds to e^0.15
   minus vol drag ~= target), so NO arithmetic-vs-compound bias for the S1.0 cells; at S0.7/vol18.6% median CAGR 14.3%.
   Short windows: 15%@S1.0 P(mdd<10%) = 0.60 over 1y, 0.32 over 2y (a short paper phase can pass by luck).
B. Vol targeting WITHOUT hindsight (GARCH(1,1) persistence 0.98 / 0.99, constant conditional Sharpe, EWMA(0.94)
   lagged one day; monthly = re-weight every 21d), nominal 6%:
   S=0.5: P(mdd<10%,5y) ideal 0.668 -> daily 0.630 -> monthly 0.587 (pers.0.98) / 0.614 (pers.0.99)
   S=0.7: ideal 0.764 -> daily 0.730 -> monthly 0.691 / 0.719 ; realised vol 6.2-6.3% (target 6.0%); pooled Sharpe -0.01
   => realistic implementation costs ~0.03-0.08 of P at 6%; nominal target must be ~0.3-0.5 pt lower. Same direction as claim.
C. Edge droughts (true Sharpe per year ~ N(S, sd)): S0.5 v6%: 0.663 (sd0) -> 0.668 (0.3) -> 0.622 (0.5);
   S0.7 v6%: 0.766 -> 0.753 -> 0.715; 15%@S1.0: 0.053 -> 0.047, median mdd 15.5% -> 16.2%. Small, same direction.
D. Drawdown-control overlay (CPPI/GZ, exposure = k*Kelly * (W-0.91*HWM)/W on a 15%-vol sleeve, cap 1x; static 0.4x = 6% vol):
   S=0.7: static P 0.770, median CAGR 6.2% | k=1: P 0.998, CAGR 5.4% | k=2: P 0.979, CAGR 6.4% (mean 6.9%) | k=4: P 0.886, 6.0%
   S=0.5: static 0.689 / 5.0% | k=1 0.9995 / 3.8% | k=2 0.993 / 4.5%
   S=1.0: static 0.871 / 8.1% | k=1 0.994 / 8.5% | k=2 0.932 / 9.7% ; P(5y CAGR>=15%) k=2: 0.003 / 0.053 / 0.216 (S .5/.7/1)
   => a DD overlay holds DD<10% with P~0.98-0.99 (vs 0.7-0.77 static) at the SAME ~4.5-6.5% median return:
      "forces a vol target" is a static-vol framing, but the RETURN ceiling conclusion is unchanged.
G. Long-run ceiling under a hard 10% DD floor (Gaussian, rf=0, 100y, 2000 paths, Kelly-on-cushion):
   sim log growth 1.34% / 2.54% / 5.16% vs theory (1-alpha)*S^2/2 = 1.25% / 2.45% / 5.00% (S .5/.7/1.0)
   => Grossman-Zhou ceiling r + 0.1*S^2/2 confirmed (within ~0.15 pt); 15%/yr long-run needs 0.1*S^2/2 >= 13% => S >= ~1.6.
- Block E numbers above came from `--blocks E` alone (RNG stream offset). Final full run (vmdd_alt_stdout_seed2026_final.txt,
  clip applied, 0 RuntimeWarnings, blocks B-G byte-identical to first run): 15%@S1.0 P(mdd<10%,5y)=0.049, median mdd 15.65%,
  P(mdd<15%)=0.44, median CAGR 15.2%; 15%@S0.7 median mdd 25.0% (CAGR 14.2%); 20%@S1.0 21.6%; 25%@S1.0 27.1%;
  15%@S1.0 P(mdd<10%) 1y 0.58 / 2y 0.32. Both streams agree with the claim within MC error.

## Input-consistency check (R3_evidence.md itself)
- Claim uses "realistic net Sharpe 0.5-0.7"; R3's own family table: family 2 (best fit) 0.4-0.6, combo A 0.35-0.6, combo C 0.4-0.6.
  At S 0.35-0.4 the same P(0.7-0.8) band gives total ~3.8-4.5%/yr -> claim's upper end (~6%) is optimistic vs R3's own inputs.

## Verdict (verifier): CONFIRMED (reran = true)
Reproduced byte-identically (both scripts) + seed 101 + independent code. No alternative spec raises the attainable return
under DD<10%: lagged vol targeting / droughts lower P by 0.03-0.08 (pushes required vol DOWN); a CPPI/GZ overlay raises P to
~0.98 but at the same ~4.5-6.5% median return; GZ long-run ceiling r + 0.1*S^2/2 confirmed by simulation (15%/yr needs S>=~1.6).
Precision fixes: vol band for P 0.7-0.8 is ~5.4-6.4% (not 4-6%), total ~4.7-6.5%/yr; "within ~0.03" holds for cited cells
(<=0.023) but global max spread is 0.045; "incompatible" is vs the 10% target (P(mdd<15%,5y) = 0.44 at 15%@S1.0).
git status --porcelain on repo: empty (clean).
