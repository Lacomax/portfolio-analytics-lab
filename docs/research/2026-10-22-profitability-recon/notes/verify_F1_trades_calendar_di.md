# verify_F1_trades_calendar_di — adversarial check of F1's forced-calendar-exit claim (data-integrity lens)

Status: FINAL. Verdict: WEAKENED. The counts, labels, timing, selection mechanism and BH exclusion all hold. Two dollar
figures are overstated by FX mislabelling, and one of them mixes two different definitions of "EU".

Claim (F1_trades): Forced calendar exits are 255 of 892 trades (28.6%, not ~23%): FRIDAY_CLOSE 173 + EOD_CLOSE 82.
- Net −4,439 = 55% of total net loss (gross −2,730, fees 1,710).
- EOD_CLOSE is outcome-selected, a loser dump: 7% win rate, 0 of 45 EU EOD exits won, mean −3.13%, EU gross −2,518.
- FRIDAY_CLOSE: gross +202, net −946 after 1,148 fees.
- The ex-post slices are descriptive and sit outside the BH family.

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F1_trades/calendar_di/
- It is my own subfolder, because another verifier already uses the work/verify/F1_trades/ root.

Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, run from that directory. The DB was opened only with ?mode=ro.

## Step 1 — re-execution as cited (done)
- Copied f1_common.py, slices.py, decomp.py and stale_entry.py from work/F1_trades; the md5 hashes are identical.
- In the f1_common.py copy, I changed ONLY `W`, pointing it at my directory.
- Ran, in order: `python -B slices.py > slices.log` (15 s), `python -B decomp.py > decomp.log` (7 s), `python -B stale_entry.py > stale_entry.log` (13 s). stderr was empty for all three.
- cmp against the originals: slices.log, slices_all.csv, decomp.log, stale_entry.log and stale_entry.csv are all BYTE-IDENTICAL.
- The cited rows reproduce:
  - FRIDAY+EOD: n=255, G_ucl 133, gross −2,729.83, fees 1,709.65, net −4,439.48, which is 54.6% of −8,132.83.
  - EOD_CLOSE: n=82, win rate 7.3% (6/82 gross; 5/82 net), net −3,493.57.
  - FRIDAY_CLOSE: n=173, gross +202.48, fees 1,148.39, net −945.91.
  - EOD_CLOSE|EU (calendar_region): n=45, G_ucl 25, 0 wins, mean −3.133%, **gross −1,771.83**.
- **"EU gross −2,518" is a different population.** It is decomp.log "by venue x exit group", venue EU, n=58: region EU −1,771.83 plus region NO −746.42 (13 trades on AUTO.OL/VAR.OL) = −2,518.25.

## Step 2 — integrity checks (v_cal.py -> v_cal.log, v_tz.py -> v_tz.log, v_unchecked.py, v_bh.log, v_share_alt.py)

**0. DB spot-check (read-only).**
- 892 rows; gross −3,903.95, fees 4,228.88, net −8,132.83.
- `LIKE '%FRIDAY%' OR '%EOD%'` gives 255 rows in 14 label variants, net −4,439.48. The ID set equals the normalised set.
- 0 duplicates on (portfolio, symbol, entry_ts, exit_ts).
- These agree with verify_B1_fidelity_calendar_di (labels, duplicates, 145/145 exit-decision cross-checks), which I did not rebuild.

**1. Timezone (independent tz map from the exchange suffix).**
- All 173 FRIDAY_CLOSE exits fall on a local Friday, at 15:30–15:41 local; Athens and Helsinki read 16:31–16:34 because the bot uses CET.
- 76 EOD exits fall Mon–Thu in their local time; the other 6 are JP on Fridays.
- EOD exits sit in the pre-close window, except:
  - 12 closes labelled "Market closed", after the close, all before fix 5a96431 (US 17:06–20:02 NY; EU 17:51–19:13).
  - 2 EUROB.AT closes at 18:17 Athens. The CET close rule fires after the ATHEX 17:20 close, but the exit price, 3.95, equals the official last close, so the P&L is not distorted.

**2. FX — the main integrity problem.**
- 33 of the 255 rows are native currency booked as USD at fx 1.0 (fx_observed = 1.0; P2 flag; 255 − 222 = 33 in the drop-91 spec, same as B1):
  - NOK: 13 EOD + 6 FRIDAY;
  - SEK: 1;
  - EUR: 8 EOD + 5 FRIDAY.
- EOD NOK alone: booked net −925.89, FX-corrected −93.42.
- Using F1's own decomp FX-corrected columns, the calendar net is −3,707.64 out of −7,522.43, **49.3%** (EOD −2,889.16, FRIDAY −818.48). Gross is −2,132.41 and fees 1,575.23.
- Alternative specs (v_share_alt.log):

  | Spec | Calendar share of net loss |
  |---|---|
  | Booked | 54.6% |
  | FX-corrected | 49.3% |
  | Drop the 91 FX-bug rows (222/801 = 27.7% of trades) | 51.0% |
  | Booked + partial legs | 66.5% |
  | FX-corrected + legs | 61.9% |

  Partial legs: 10 legs on calendar parents, +138.9, 8 of them unvalidated; leg commissions are omitted.
- B1's independent FX method gave 48.8–49.5%, so two methods agree.

**3. "EU" EOD definitions (v_cal.log §2).**

| Population | n | G_ucl | Wins | Mean % | Gross booked | Gross FX-corrected |
|---|---|---|---|---|---|---|
| Region EU | 45 | 25 | 0 | −3.133 | −1,771.83 | −1,955.28 |
| Region NO | 13 | 5 | 0 | −4.338 | −746.42 | −75.37 (k ≈ 0.10) |
| Venue EU | 58 | 27 | 0 | −3.403 | −2,518.25 | −2,030.65 |
| Non-EU/NO | 24 | 19 | 6 | −1.132 | −414.05 | — |

- The claim pairs region-EU statistics (n=45) with a venue-EU dollar figure (n=58) that is inflated by about 10× NOK rows.
- Correct statements:
  - "0 of 45, −3.13%, gross −1,772 (FX-corrected −1,955)".
  - Or "0 of 58, −3.40%, gross −2,518 booked / −2,031 FX-corrected".

**4. Exit-price integrity (my re-run of F1 stale_entry.py: the 1h bar containing the timestamp, with a 5 bp tolerance).**
- EOD region EU: exits inside the bar 41/41 checked. The 4 unchecked are EUROB.AT (2), which closed after the ATHEX close at the official close, and P911.DE (2), stale "Market closed" closes at the last close of 42.39.
- Entries inside the bar: 28/45.
- Rows with both entry and exit inside the bar: n=26, 0 wins, mean −3.207%.
- Rows with the entry outside the bar: n=17, mean −3.144%.
- So the −3.13% / 0-wins result is **not** a stale-print artifact.
- Weaker approximation, re-basing on bar mids: mean −2.41%, still 0/45. Threshold-triggered exits sit near bar lows by construction, so this is not an unbiased estimate.
- EOD NO has worse price integrity as well as the FX problem: exits inside 9/13, entries inside 5/13.

**5. Selection mechanism (code plus data).**
- Code: exit_pipeline._should_hold_overnight (HEAD l.682–734). The config block (overnight_holding: Mon–Thu hold, protective_close_loss_pct −2, VIX 30) last changed on 2026-03-02, before the window.
- Data paths:

| Path | n | Wins | Mean | Net booked | Net FX-corrected |
|---|---|---|---|---|---|
| Mon–Thu, ret < −2% (protective rule) | 64 | 0 | −3.40% | −3,366.06 (96% of EOD net) | −2,754.63 |
| Stale "Market closed" (pre-fix) | 12 | 4 | −0.64% | −103.19 | — |
| JP on Friday (de facto unconditional) | 6 | 2 | +0.09% | −24.32 | — |
| Unexplained | 0 | | | | |

- Counting Mon–Thu rows below −2% gives 68 of 76 (including 4 stale rows), which matches B1.
- So "loser dump" is right for the dollars. On the protective path the 0% win rate is **tautological**: the rule fires only below −2%. It is a mechanical consequence of the rule, not an empirical discovery. All 6 winners come from non-protective paths.

**6. FRIDAY_CLOSE fragility.**
- Gross by Friday (UTC exit date):

  | Friday | Gross |
  |---|---|
  | 04-17 | +583.9 |
  | 04-24 | +123.1 |
  | 05-01 | −152.7 |
  | 05-08 | +16.5 |
  | 05-15 | −375.8 |
  | 05-22 | +7.5 |

  One Friday exceeds the total; without 04-17 the gross is −381.5.
- Gross-positive trades: 93/173. FX-corrected: gross +324.24, net −818.48.
- Fees: 146/173 trades are paper estimates ($1,067 of $1,148; 93%). For all 255 calendar trades, paper estimates are 212 trades and $1,483 of $1,710.
- By provenance: the backfill era nets +251.5 (86 trades), live inserts −1,197.4 (87).
- Read "+202 gross" as no detectable gross loss on 6 clusters, not as gross-positive.

**7. BH exclusion.**
- Code: slices.py `fam = (family=="exante") & testable`.
- slices_all.csv: 27 expost rows, 0 non-NaN q_bh/q_by, 0 rej10. The m=49 family is unaffected. CONFIRMED.

**8. Window.** Calendar exits run 2026-04-16 17:13 → 05-22 19:38 UTC, inside the post-mortem window. 19 positions were open at shutdown; they were entered 05-26 and had passed the hold test, so they are not material.

## Corrected claim
- 255/892 trades (28.6%; the top-5 labels alone give the brief's ~23%) ended on a calendar rule: 173 FRIDAY_CLOSE and 82 EOD_CLOSE.
- Labels, duplicates, local weekday/time and exit prices check out.
- **As booked**, they lost −4,439 net (54.6%). The booked figure is inflated by 19 NOK and 1 SEK rows booked as USD at fx 1.0.
- **FX-corrected** (F1's own decomp columns): −3,708 net = **49.3%** of −7,522 (gross −2,132, fees 1,575). The range across ledger specs is 49% to 67%.
- EOD_CLOSE is rule-selected for 64–68 of 82 (protective close at < −2% on Mon–Thu), and that path carries 96% of the EOD net. Its 0% win rate is by construction.
- Region-EU EOD: 0/45 won, mean −3.13%, gross −1,772 booked / −1,955 FX-corrected. Exit prices are inside the 1h bar 41/41.
- The "−2,518" is venue-EU (n=58, including 13 NOK rows ×10) and is −2,031 FX-corrected.
- FRIDAY_CLOSE: gross +202 (FX-corrected +324), carried by one Friday (04-17, +584); fees 1,148, 93% of them paper estimates; net −946 (FX-corrected −818).
- The ex-post slices are correctly outside the BH family.

## Repo check
`git -C "<repo>" status --porcelain` at the end returned empty (0 lines).

## Files
All in work/verify/F1_trades/calendar_di/:

| Script | Output |
|---|---|
| slices.py, decomp.py, stale_entry.py, f1_common.py (copies; W repointed) | slices.log, slices_all.csv, decomp.log, trades_f1.parquet, trades_f1_fx.parquet, stale_entry.log/.csv |
| v_cal.py | v_cal.log |
| v_tz.py | v_tz.log |
| v_unchecked.py | v_unchecked.log |
| v_share_alt.py | v_share_alt.log |
| (inline check) | v_bh.log |

- Originals for the cmp: *_orig.log / *_orig.csv.
