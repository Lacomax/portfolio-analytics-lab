# verify_F1_trades_ib_di — adversarial data-integrity check of the F1 "paper vs IB" claim

Claim under test (F1_trades): paper results are optimistic versus real IB execution (CARVER only).
- 136 trades filled on both legs. IB-minus-paper gross return: mean −0.337 pp (CI −0.537 to −0.153), median −0.094 pp.
- EU −1.03 pp, or −0.80 pp excluding FX-bug rows. US about −0.05 pp.
- The largest EU gaps come from stale paper entry prices.
- 32.6% of EU and 0.8% of US paper entries lie outside the 1h range.
- 15 trades FAILED on IB (paper net −223), and 26 never had their IB exit confirmed.

Work dir: `C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F1_trades/ib_di`
- It holds copies of f1_common.py (with W re-pointed to this dir), slices.py, decomp.py, ib_compare.py, ib_verify.py and stale_entry.py.
- `orig_*.log` are F1's original logs.

Python: `C:/Users/user/anaconda3/envs/tradebot/python.exe -B <script>.py > <script>.log`, run with that dir as cwd.

## Verdict: WEAKENED

The numbers reproduce exactly, and the direction (IB worse than paper) holds under every cluster scheme. The scope is overstated:

- **(a) About 77% of the gap comes from entries before the paper-fill fix.**
  - Pre-fix: −0.549 × 64 = −35.1 pp. Post-fix: −0.149 × 72 = −10.7 pp.
  - Before commit 9977295 (2026-04-29 18:03 UTC), paper booked the scan-time bar close as the fill. After it, paper books the live tick.
  - The EU shortfall is concentrated on 2 entry days: 04-27 and 04-29 carry 84% of the EU pp-sum.
  - The attribution rests on three things:
    - the commit message;
    - the HEAD code (`entry_pipeline.py:98-119`, used at line 766);
    - the timing break: the EU booked entry equals the live tick on 0% of pre-fix trades and 95.5% of post-fix trades, and the EU outside share falls from 57.4% to 3.8%.
  - The diff itself could not be read (`git show` → "mmap failed").
- **(b) The post-fix gap is persistent and robust: keep it in the headline.**
  - −0.149 pp per trade, iid CI [−0.319, −0.009], day CI [−0.334, −0.018].
  - Moving the split to 04-30 07:00 UTC gives −0.172 pp, day CI [−0.346, −0.051].
  - Most of it is exit-side: the exit part is −0.141.
    - STOP_LOSS fills average −0.33 pp, and TRAILING_STOP −0.12 pp.
    - It includes the WKL.AS stop gap-through (−4.4 pp), which is exactly the risk being measured.
  - This haircut is about the size of F1's pooled gross CI upper bound (+0.14).
- **(c) The EU 32.6% outside-range share is 57.4% before the fix (n = 155) and 3.8% after it (n = 133).** It is not a steady-state property of the paper fill.
- **(d) Across the whole ledger, the EU stale-entry bias is positive but smaller than CARVER's, and not significant.**
  - The bar-mid proxy is +24 bps mean before the fix (median +2, day CI [−27, +66]).
  - On CARVER the proxy understated the IB-measured paper advantage (83 against 107 bps), so the ledger figure is probably a floor: about a quarter to a third of CARVER's 107 bps.
  - Among outside entries the count is 48 favourable to 46 adverse, but the signed mean is +34 bps in paper's favour.
  - By portfolio: MAX −35, SMT +5, HYB +6, CARVER +61, CON +75 bps.
  - So CARVER's EU −1.03 pp must not be extrapolated to other portfolios or to post-fix paper.
- **(e) Stale-frame SCORING persisted after the fix.** This is a separate strategy-quality issue, not paper-vs-IB fill optimism.
  - The post-fix scoring price (`c_signal_price`) is outside the current 1h bar on 53.8% of EU 4h scan rows, against 6.2% for the live tick.
  - 21 symbols kept a constant scoring price across 2 or more calendar-day boundaries. Examples: ACS.MC 04-30→05-08, QIA.DE and DTE.DE 04-30→05-11, RHM.DE 05-08→05-13.
  - IFX.DE before the fix: a 4h close from 04-23 was reused until 04-27 14:12 by 4 portfolios.
- **(f) The CI for "EU excluding FX-bug rows" (−0.80) does not survive clustering.** Day CI [−1.73, +0.02]; symbol CI [−1.63, +0.08].
- **(g) FAILED (15, paper net −222.73) is a coverage gap, not optimism.**
  - 9 are structural: TSE Error 461 (lot size) ×4 and ASX "failed to qualify contract" ×5.
  - 6 are "no fill after 30 s".
  - Paper lost money on them.
- **(h) The 26 OPEN/PENDING trades have no IB exit recorded.**
  - Their IB entry legs average +0.11 pp, meaning IB was better than paper.
  - Restricting to CLOSED therefore slightly *overstates* the entry gap.
- **(i) The "48 mismatches, all due to partial exits" statement holds for 46 of 48.**
  - 28 have paper partials, and 18 have IB raw partials.
  - BMNR is fractional rounding.
  - NEXI.MI (198 vs 396) is unexplained.

Forward-looking paper-vs-IB haircut after the fix: about 0.15 pp per round trip including stop gaps, plus real commissions.

## Additional runs (after the advisor review)

10. **`di5b_split_fixarg.py "2026-04-30 07:00:00"` → di5b_split_0430.log**
    - Post-fix ALL: −0.172 (n = 70), day CI [−0.346, −0.051].
    - Pre-fix ALL: −0.511 (n = 66).
    - EU and US are unchanged. Any deploy time between the 04-29 EU close and the 04-30 open gives the same EU partition.
11. **di8_signals.py → di8_signals.log**
    - Covers EU 4h signals in market hours: 219,251 rows, 144 symbols.
    - `signals.price` is the LIVE TICK in both periods: 5.2% outside the bar before the fix, 6.2% after.
    - The scoring price was not logged before the fix (`c_signal_price` is null).
    - After the fix, `c_signal_price` is outside the bar on 53.8% of rows (51.9–58.4% by week).
    - Multi-day frozen runs after the fix: 1.1% of rows hold a constant price across 2 or more day boundaries, on 21 symbols.
    - Caveat: Friday→Monday runs that end around 11:00 UTC fit the normal pre-open frame plus 4h TTL. Weekday spans such as ACS.MC (8 days) do not.
12. **di9_booked.py → di9_booked.log**
    - Share of trades whose booked entry/fx equals the nearest prior live tick (`sig_price_prior`, rtol 1e-4):

      | Venue | Pre-fix | Post-fix |
      |---|---|---|
      | EU | 0.000 (n = 15) | 0.955 (n = 133) |
      | US | 0.077 (n = 13) | 1.000 (n = 224) |
      | UK | — | 1.000 |
      | APAC | — | 0.756 |

## What I ran, and the results

1. **Full F1 chain on copies:** slices.py → decomp.py → ib_compare.py → ib_verify.py → stale_entry.py.
   - All 5 logs are byte-identical to F1's (`diff -q` against `orig_*.log`).
   - Every number in the claim reproduces exactly:

     | Item | Value |
     |---|---|
     | Mean | −0.337 pp, CI [−0.537, −0.153] |
     | Median | −0.094 pp, CI [−0.181, −0.053] |
     | EU | −1.025, CI [−1.557, −0.535] |
     | EU excluding FX-bug rows | −0.803, CI [−1.497, −0.173] |
     | US | −0.052, CI [−0.200, +0.099] |
     | EU entries outside the 1h range | 32.6% (inside share 0.674) |
     | US entries outside the 1h range | 0.8% (inside share 0.992) |
     | FAILED | 15, paper net −222.73 |
     | IB exit not confirmed | OPEN 16 + PENDING_EXIT 10 |

2. **di1_probe.py → di1_probe.log** (integrity basics):
   - `ib_present` is set only on CARVER (177 of 179); it is 0 on CON, HYB, SMT and MAX. "Only CARVER traded on IB" holds in the data.
   - There are no duplicated IB executions among the CLOSED rows.
     - Two parent_order_ids are each shared by 2 rows, but the symbols and fills differ: 45564 is M2K-FUT and SNOW, 46074 is MBG.DE and NOW. This is IB order-id reuse.
     - There are 0 duplicate (symbol, ib_fill, ib_exit_fill) combinations.
   - The paper exit_reason equals the IB exit_reason on 136 of 136 rows, after label normalisation.
   - The `ret_gross_pct` identity is exact (max error 4e-15).
   - IB/paper price ratios: the entry median is 1.0007 (only IFX.DE on 04-27 is above 5%), and exits range from 0.95 to 1.02. No unit mismatch exists between legs.

3. **di2_paired.py → di2_paired.log** (alternative specifications for the paired gap, 10k bootstrap):
   - ALL −0.337 has these CIs: iid [−0.540, −0.155], day [−0.697, −0.033], symbol [−0.610, −0.090], ucl [−0.553, −0.143]. The direction is robust.
   - EU −1.025 has a day-clustered CI of [−1.703, −0.134].
   - EU excluding FX-bug rows (−0.803) has a day CI of [−1.725, +0.017] and a symbol CI of [−1.628, +0.079]. It is not robust to clustering.
   - Concentration: the EU pp-sum is −43.03.
     - Entries on 2026-04-27 contribute −18.17 (n = 6), and entries on 04-29 contribute −17.90 (n = 9). Together that is −36.1, or 84%.
     - Excluding those two days, the EU mean is −0.258 (n = 27).
   - ALL excluding share-mismatch and partial rows: −0.125, iid CI [−0.31, +0.04] (n = 88).

4. **di3_bars.py → di3_bars.log** (market-bar integrity, 112 CLOSED stock rows):
   - The IB entry fill is inside the 1h bar at the paper timestamp for 92.9% of EU rows and 100% of APAC, UK and US rows. Timestamps and bars are aligned, and IB timing is fine.
   - The EU paper entry is outside the bar on 18 of 42 rows. Those 18 carry −32.8 of the −43.0 pp (mean −1.82 against −0.43 for rows inside).
   - Age of the most recent 1h close that equals the stale paper price:
     - 15.6–17.5 h (overnight);
     - 63–65 h (weekend);
     - IFX.DE 94.6 h and 99.2 h.

5. **di4_stale.py → di4_stale.log** (the 32.6% figure across all 808 stock rows):
   - The figure survives the tolerance and dedupe checks:

     | Tolerance | EU share outside |
     |---|---|
     | 0 bps | 34.7% |
     | 5 bps | 32.6% |
     | 20 bps | 25.0% |
     | 50 bps | 16.7% |

     - Unique events at 5 bps: 31.9%.
   - **Regime change:**
     - By entry date, the EU outside share is 40–77% from 04-17 to 04-29, and about 0 from 04-30.
     - Split exactly at the fix: 57.4% before (n = 155), 3.8% after (n = 133).
   - Direction across the 94 EU outside entries in all portfolios:
     - 48 favourable to paper, 46 adverse (37 and 32 unique events).
     - Signed distance: mean +34 bps, median +6 bps.

6. **git (read-only):** commit 9977295, 2026-04-29 20:03 CEST (18:03 UTC), "fix(slippage): separate signal_price from entry_price".
   - Before it, the paper `entry_price` was `signal_obj.price`, the bar close at scan time. After it, it is the live tick.
   - HEAD: `src/paper_trading/entry_pipeline.py:98-119` (`_resolve_entry_price`), called at line 766.

7. **di5_split.py → di5_split.log** (paired gap split at the fix, entry before or from 2026-04-29 18:03:29 UTC):

   | Slice | n | Mean (pp) | iid CI | Day CI |
   |---|---|---|---|---|
   | Pre-fix, ALL | 64 | −0.549 | [−0.924, −0.200] | [−1.167, +0.066] |
   | Post-fix, ALL | 72 | −0.149 | [−0.319, −0.009] | [−0.334, −0.018] |

   - Pre-fix the entry part is −0.415. Post-fix the entry part is −0.016 and the exit part −0.141.
   - Post-fix excluding one WKL.AS stop gap: −0.089.
   - EU: −1.323 before (n = 28), −0.428 after (n = 14). The post-fix figure is dominated by a WKL.AS STOP_LOSS of −4.40 pp.
   - US: +0.015 before, −0.101 after; both CIs span 0.
   - Exit side:
     - STOP_LOSS exit_pp mean −0.33 (worst −4.85).
     - TRAILING_STOP −0.12.
     - TARGET +0.26.
     - This is a generic, persistent stop-slippage haircut.
   - Survivorship:
     - The IB entry legs of the 26 OPEN/PENDING rows average about +0.11 pp, meaning IB was better than paper (pre-fix OPEN rows: +0.38, n = 13).
     - Excluding them therefore slightly *overstates* the entry gap.
   - FAILED: 15 trades, paper net −222.73.

     | Cause | Count | Detail |
     |---|---|---|
     | TSE Error 461 (lot size) | 4 | 7267.T ×3, 6902.T |
     | ASX "Failed to qualify contract" | 5 | on 05-07 |
     | "No fill after 30s" | 6 | EQQQ.L, ZC-FUT, NOKIA.HE, MET-FUT, SPM.MI, VIV.PA; paper net −57.9 |

     - The 9 structural failures account for −164.9.
     - Paper lost money on them, so this is a coverage gap, not paper optimism.
   - OPEN/PENDING (26): `ib_execution` holds no exit_fill_price. 12 of them were paper-closed by RECONCILE_CLOSE.
   - Share mismatch (48 rows):
     - 28 have paper partials.
     - 18 more carry `partial_exits` in the raw IB record.
     - BMNR is fractional rounding (71.13 vs 71).
     - NEXI.MI (198 vs 396) has no partial record.

8. **di6_ledger.py → di6_ledger.log** (does the stale-entry optimism generalise beyond the CARVER-IB trades?):
   - The bar-mid proxy (`entry_fav_bps` in stale_entry.csv) correlates at +0.81 with the IB-measured paper advantage on 111 CARVER rows. The log prints −0.813 because the IB column's sign is inverted.
   - EU pre-fix across the whole ledger (n = 155): proxy mean +24.4 bps, median +2.1, day CI [−27, +66].
   - EU post-fix: −4.1 bps, CI [−14, +7].
   - Pre-fix by portfolio: CARVER +61, CON +75, HYB +6, SMT +5, MAX −35 bps.
   - EU pre-fix excluding the 04-27 and 04-29 entries: −7 bps.
   - CARVER-IB EU pre-fix, measured on fills: about 107 bps. The CARVER sample sits at the extreme of the ledger.
   - The US proxy is about −40 bps in both periods. This is an intra-hour momentum confound; the IB fills show paper roughly equal to IB (−2 to −15 bps).

9. **di7_ifx.py → di7_ifx.log** (IFX.DE):
   - The stale paper price 52.13 is the close of the *native* 4h bar of 2026-04-23 07:00 UTC.
   - It was reused as the paper entry by:
     - CARVER on 04-23 at 13:13;
     - HYB and SMT on 04-24 at 07:38;
     - HYB, SMT and CON on 04-27 at 07:42–07:46;
     - CARVER on 04-27 at 09:35 and 14:12.
   - The frame stayed frozen for about 4 days, longer than any 4h TTL could explain. The "4h cache TTL" mechanism is therefore incomplete, and the stale data hit 4 portfolios.

## Repo check
- `git -C "C:/Users/user/OneDrive/Dokumente/13_Claude.ai/Personal/Tradebot" status --porcelain` returned EMPTY output (exit 0), run at the end on 2026-10-22. The repo is clean.
- Read-only git only: `git log --since/--until` and `git show --stat 9977295`. The diff body failed with "mmap failed"; the commit message was readable.
