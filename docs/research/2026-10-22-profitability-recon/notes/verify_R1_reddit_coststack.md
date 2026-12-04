# verify_R1_reddit_coststack — adversarial check of R1 "IBKR cost stack / Carver speed limit" claim

Agent: verify/R1_reddit (cost-stack claim, data-integrity lens). Started 2026-10-22. Status: COMPLETE (verdict: WEAKENED).
(NB: notes/verify_R1_reddit.md is used by a sibling verifier for the fee-provenance claim; I keep mine separate.)
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/R1_reddit/ (+ coststack/ subfolder)

Claim: "$1,234 EU order: 0.31% RT Tiered+SMART+auto-FX, 1.07% Fixed-DIRECT+manual FX, 1.48% UK incl 0.5% SDRT; with 0.10%
spread and 25% vol best setup ~0.016 SR units per RT, above Carver's 0.01 'too expensive to trade' cap; only ~6-8 RT/yr per
position at 0.10-0.13 SR speed limit."

## 1. Re-execution (done) — REPRODUCES
- Copied work/R1_reddit/eu_cost_stack.py (unchanged) to work/verify/R1_reddit/.
- Ran "C:/Users/user/anaconda3/python.exe" -I .../verify/R1_reddit/eu_cost_stack.py      -> rerun_2000.txt
- Ran "C:/Users/user/anaconda3/python.exe" -I .../verify/R1_reddit/eu_cost_stack.py 1234 -> rerun_1234.txt
- Identical to R1 output: $2,000 0.22/0.66/1.10 %RT; $1,234 0.31/1.07/1.48 %RT; best EU + 0.10% spread = 0.0163 SR/RT,
  max 8.0 RT/yr (0.13) / 6.1 (0.10).

## 2. Fee-schedule inputs (checked against official pages, fetched via Exa 2026-10-22)
- IBKR IE stocks page (saved: work/verify/R1_reddit/coststack/ibkr_ie_stocks_page.md): Germany/France/Belgium/Austria Tiered
  0.05% min EUR 1.25 max EUR 29; Fixed SMART 0.05% min EUR 3.00; Fixed Direct 0.10% min EUR 4.00 -> CONFIRMED.
  NOT modelled by R1: Spain has NO Tiered (Fixed only, EUR 3 SMART / EUR 4 direct); Portugal Fixed = 0.15% min EUR 6.00
  (worse than the "worst EU" 1.07%); UK Tiered min GBP 1.00 (R1's UK stack uses Fixed GBP 3 only); Norway/Sweden/Denmark
  Tiered min NOK/SEK/DKK 10, Switzerland CHF 1.50.
  "Directed API orders cannot use the Tiered fee structure. SmartRouted API orders can use either" -> CONFIRMED.
- Xetra (IBIS) fee page (interactivebrokers.ie/en/accounts/fees/IBIS-StkFees.php): Lean: Others 0.0072%, ETFs 0.0036%,
  DAX 0.0054%, Retail Others 0.0040%; Standard: 0.0072% min EUR 0.90 (Retail 0.0040% min EUR 0.50). Note 1: "Transaction
  fees are waived for Retail Orders executed on Xetra when Xetra is selected according to Best Execution Policy".
  => R1's "lean 0.0036%" is the ETF row, not stocks (immaterial: EUR 0.04/side). R1's "standard" row (min EUR 0.90) is the
  non-retail rate; for a retail SMART order the exchange fee is waived -> best DE case ~ R1's lean case (0.24-0.25% RT).
- FX page (interactivebrokers.com/en/pricing/commissions-spot-currencies.php): IDEALPRO 0.20 bp, min USD 2.00 per order;
  auto-conversion: "IB will typically add or subtract (at its discretion) 0.03% to the exchange rate" -> CONFIRMED.

## 3. Carver convention (the substantive problem)
- 2021-12 post (qoppac.blogspot.com/2021/12/my-trading-system.html), Carver reply 2 Dec 2021 15:08: "limit of 0.01 SR per
  trade In the book ... I suggest a maximum of 0.13 SR per year. So 13 trades a year including rolls".
- 2023-01 post: "measure trading costs per instruments as the cost per trade in SR units"; "my current global maximum for
  instrument costs, which is 0.01 SR units"; regression suggests 0.007.
- 2023-02 post: "Annual cost, SR units = (forecast turnover + rolls per year) * cost per trade"; speed limit "0.13 or 0.10".
- 2020-04 post: Eurodollar example "To trade one contract ... will cost half of the spread ... plus the commission" = one
  trade (one-way); share example "$10 per trade, 0.1% ... 0.1/20 = 0.005" per trade.
- AFTS notes (github.com/majkong14/advanced-futures-notes): "Total Cost per Trade = Spread Cost (= spread/2) + Commission per
  Contract"; "Risk Adjusted Holding Cost = cost per trade x Rolls per Year x 2" -> per-trade = ONE-WAY; a roll = 2 trades.
- Book 1 (Systematic Trading 2015, via the7circles + cxoadvisory summaries): standardised cost = ROUND TRIP; turnover = round
  trips/yr; "0.01" appears there only as a derived ceiling (0.13 / ~12.5-13 RT/yr), e.g. semi-automatic trader example.
=> The "too expensive to trade" 0.01 cap R1 cites (S14: 2023-01 post) is per ONE-WAY trade. R1's script compares a ROUND-TRIP
   cost (0.0163) to it. Same convention: best EU at $1,234 + 0.10% spread = 0.0082 SR per trade = BELOW the 0.01 cap (above
   the 0.007 alternative). Without spread: 0.0062 per trade (below both).
=> The max-RT/yr numbers (8.0 / 6.1) are convention-invariant (0.13/0.0163 RT = 0.13/0.0082 one-way trades / 2) and stand.

## 4. Data-integrity re-derivation (script work/verify/R1_reddit/coststack/verify_coststack.py, output verify_coststack_output.txt)
Run: cd .../work/verify/R1_reddit/coststack && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I verify_coststack.py
- A1 R1's $1,234.5 = median(notional_usd_true) over 197 of 288 EU ex-UK rows: 91 rows (.AT .HE .LS .OL .ST,
  fx_issue=native_ccy_booked_as_usd) are NaN and silently skipped by pandas median.
- Live EURUSD at entries (6E_F daily close) median 1.171 vs bot static 1.08 -> notional_usd_true is NOT true USD.
- A2 true USD all 288 rows (live EUR/CHF FX; NOK/SEK at 10.5, insensitive 9.5-11.5): median $1,111. NOK/SEK rows (n=30):
  booked "$1,432" are NOK/SEK units, true ~$136 (sizing bug, side finding).
- A3 EUR-denominated rows n=250: median EUR ticket 1,123 (cluster-bootstrap 95% CI [921, 1218], 180 clusters) vs R1's
  EUR 1,069 (=$1,234/1.1548). A4 cluster-dedup EUR 1,140. A5 by portfolio: CARVER 827, SMART 860, HYBRID 1040, MAX 1188,
  CON 1663. A6 partial exits 46 rows; on 77 EUR rows with entry-decision shares, entry-share ticket 1,178 vs final-row 924
  (final rows understate entry ticket after partials). A7 IB-filled EUR rows (n=45) median fill notional EUR 1,550.
  => ticket input is ~5% low vs the EUR-local median: immaterial to the conclusion.
- B Realised IB adverse slippage vs paper price, EU legs: RT median 28.2 bps [95% cluster CI 6.8, 74.6], mean 102.5
  [52.9, 156.0], n=42 (entry median 10.5 n=53, exit 6.8 n=42). Claim assumes 10 bps RT spread -> OPTIMISTIC (caveat:
  slippage vs paper price includes quote staleness/latency, not pure spread).
- C Realised vol of traded EU names (252 sessions to 2026-05-27, 56/56 symbols): per-symbol median 28.2% (IQR 24.3-35.4),
  trade-weighted 33.5%. Claim's 25% is LOW -> SR cost per trade overstated by ~25% on this input.
- D Real IB commission per EU leg (paper IB account): EUR legs 78/81 = EUR 3.00, 3 = EUR 6.00 (all EDP.LS = Portugal Fixed
  min EUR 6); CHF 5.00, NOK 49, SEK 49 = Fixed minimums. 0/81 legs in Tiered range -> the account was on FIXED (SMART),
  settling R1's "Fixed vs Tiered unverified". R1's "best setup" (Tiered) was not what Tradebot paid.
- E Recomputed stacks (per one-way trade = RT/2; cap 0.01; alt 0.007):
  * R1 inputs (EUR 1,069, Tiered retail, auto-FX, 0.10 spread, 25%): 0.40% RT, 0.0160/RT, 0.0080/trade -> BELOW 0.01,
    above 0.007; 8.1 / 6.2 RT/yr.
  * EUR account (no FX, the real IBIE target), 0.10 spread, 25%: 0.34% RT, 0.0068/trade (below both); 9.5 / 7.3 RT/yr.
  * same at measured vol 33%: 0.0051/trade; 12.8 / 9.8 RT/yr.
  * Tiered, no FX, measured IB slippage 0.28% RT, 25%: 0.52% RT, 0.0105/trade (ABOVE 0.01); 6.2 / 4.8 RT/yr.
  * As actually configured (Fixed SMART EUR3 + auto-FX), 0.10 spread, 25%: 0.72% RT, 0.0144/trade (ABOVE); 4.5 / 3.5.
  => range across plausible specs ~3.5 to ~13 RT/yr per position; claim's 6-8 sits inside it.
- UK (LSE fee page interactivebrokers.com/en/accounts/fees/LSEstkfees.php: exchange 0.0045% min GBP 0.11, retail 0;
  clearing GBP 0.06): Tiered GBP 1.00 min + fees + SDRT 0.5% + auto-FX at $1,234 = ~0.79-0.82% RT vs claim 1.48%
  (= Fixed GBP 3 + manual USD 2 FX, the worst stack). Fixed + auto-FX = 1.22%.

## 5. Context (context_turnover.py -> context_turnover_output.txt)
- EU ex-UK median holding 19.1 h (p25 5.3, p75 31.3); EU round trips annualised 433-728 per portfolio (5.3-week window)
  = ~60-100 RT/yr per international slot (7 slots) -> 5-30x above every speed-limit variant above. Practical conclusion
  (turnover far exceeds what costs allow) is robust to all the corrections.

## 6. Verdict: WEAKENED (re-ran: yes)
Holds: arithmetic reproduces exactly; IBKR IE schedule inputs (EUR 1.25 / 3 / 4 minimums, 0.03% auto-FX, USD 2 IDEALPRO
min, 0.5% SDRT) confirmed on official pages; max-RT/yr result (8.0 / 6.1) is convention-invariant and sits inside the
~3.5-13 RT/yr range of every alternative spec; Tradebot actually ran ~60-100 RT/yr per EU slot, so "costs cap viable
turnover far below what Tradebot did" is robust.
Does not hold as stated:
1. "above Carver's 0.01 'too expensive to trade' cap": the cap R1 cites (2023-01 blog; 2021-12 reply "0.01 SR per trade";
   AFTS cost per trade = half spread + commission) is per ONE-WAY trade. The claim's 0.0163 is per ROUND TRIP = 0.0082 per
   trade -> BELOW 0.01 (above only the 0.007 variant). It is above 0.01 only with measured IB slippage at 25% vol, or on
   the Fixed plan the account actually used.
2. UK 1.48% is the worst stack (Fixed GBP 3 + manual USD 2 FX); Tiered + auto-FX = ~0.8% incl. SDRT.
3. "best setup" carries an FX leg that a EUR-base IBIE account (the stated real-money target) does not pay on EUR stocks:
   best EU = ~0.25% RT commission, 0.0068 SR per trade with 0.10% spread at 25% vol.
4. $1,234 median silently drops 91/288 EU rows (FX-booking anomalies) and uses static FX 1.08 (live 1.171); EUR-local
   median ticket is EUR 1,123 (CI 921-1,218) vs EUR 1,069 used -> small effect.
5. Assumptions mis-set in opposite directions: vol 25% vs 33.5% trade-weighted realised (lowers SR cost by ~25%);
   spread 0.10% RT vs realised IB slippage median 0.28% RT (CI 0.07-0.75; raises cost).
6. Fixed vs Tiered settled from data: 78/81 EUR legs = EUR 3.00 (+3 x EUR 6.00 EDP.LS), CHF 5, NOK/SEK 49 -> IB account
   on FIXED; actual-plan EU stack ~0.66-0.72% RT (0.0132-0.0144 SR per trade at 25%), above the cap.
