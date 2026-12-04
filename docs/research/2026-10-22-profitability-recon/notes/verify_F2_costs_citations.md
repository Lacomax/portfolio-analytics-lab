# verify_F2_costs_citations — citation check of F2_costs research claims (2026-10-22)

Scope: 2 research claims (index 0 = IBIE commission schedule + derived RT costs; index 1 = transaction taxes,
market data, interest). Method: re-open each cited URL (Exa web_fetch; WebFetch fallback), compare to the claim.
Cached copy used by F2: work/verify/R1_reddit/coststack/ibkr_ie_stocks_page.md (Exa fetch 21:11, header URL =
https://www.interactivebrokers.ie/en/pricing/commissions-stocks.php).

## Status log
- [start] notes file created; reading cached page + F2 model (f2_common.py, f2_c_ibie_model.py, output).

## Claim 0 — source checks (Exa web_fetch, 2026-10-22)
- Cached IBIE stocks page (work/verify/R1_reddit/coststack/ibkr_ie_stocks_page.md, 1,123 lines) read directly:
  * US: Tiered <=300k sh USD 0.0035, min 0.35; Fixed USD 0.005, min 1.00; max 1% both; Tiered third-party = reg+exch+clearing+pass-through. MATCH.
  * Austria/Belgium/France/Germany/Italy/NL tables: Tiered 0.05% min EUR 1.25 max EUR 29.00; Fixed SmartRouting 0.05% min EUR 3.00;
    Fixed Direct 0.10% min EUR 4.00 (Germany SWB 0.12%/EUR 6, GETTEX 0.05%/EUR 3). Tiered third-party = exch+clearing (+reg DE/AT). MATCH.
  * EXCEPTIONS not in claim wording "EUR-venue stocks": Spain Tiered = N/A (Fixed only); Baltics Fixed 0.2% min EUR 10; Portugal differs
    (per f2_common Fixed 0.15%/EUR 6). F2 report itself notes Spain Fixed-only; the claim text generalises.
  * Bullet (Americas + Europe + Middle East disclosures): "Please note that directed API orders cannot use the Tiered fee structure.
    SmartRouted API orders can use either the Tiered or Fixed structure." Claim paraphrase "Tiered is available only to SmartRouted API
    orders" over-reads it slightly (non-API orders are not restricted by this note; Europe footnote 5 also says "View tiered - direct
    routing commission pricing on the EUIBSI exchange"). For an API bot the practical conclusion holds.
  * Europe disclosure bullet: "Commissions on Western European stocks is just £3/€3 per trade for typical trade sizes. For larger trades
    (those over £6000/€6000) the cost is .05% of trade value." -> directly supports "Fixed reaches 0.10% RT only from EUR 6,000".
- IBIE futures page https://www.interactivebrokers.ie/en/pricing/commissions-futures.php (re-fetched):
  "Spot-Quoted Futures, E-Nano Futures, E-micro Futures ... (MES, MNQ, M2K, ..., 10Y, 30Y, MCL, ..., MGC, ...)" <=1,000/mo USD 0.25
  Tiered & Fixed; "E-Micro FX Futures and 1OZ Gold Futures" USD 0.15; + "Exchange Fees Regulatory Fees" (+ "Overnight Position Fees"
  on Tiered only — not mentioned in claim). MATCH.
- IB LLC fee-recovery pages (interactivebrokers.com, non-member): CME "Micro E-Mini Futures Products MES, MNQ, M2K, VOLQ USD 0.35";
  "E-micro Forex Futures ... M6E ... USD 0.24"; regulatory (NFA) USD 0.01. COMEX "MGC USD 0.70" (member 0.20); reg 0.01.
  NYMEX "MCL USD 0.60" (Tier I); reg 0.01. CBOT "Micro Treasury Futures 2YY, 5YY, 10Y, 30Y, MWN, MTN USD 0.30"; reg 0.01. ALL MATCH.
  Caveat: these are IB LLC (.com) pages; the IBIE page links "Exchange Fees" generically — treated as applicable (same Globex non-member).
- IBIE spot FX page (re-fetched): "For currency trades executed under the auto currency conversion service, IB will typically add or
  subtract (at its discretion) 0.03% to the exchange rate ... IB does not separately charge a commission on these auto-conversion
  trades." -> "Auto FX conversion: 0.03%" MATCH (hedged "typically"). IDEALPRO: 0.20 bp, min USD 2.00/order (Tier I).
- Claim-0 derived numbers vs f2_c_ibie_model_output.txt C1/C2 (the model, not a source):
  Tiered RT EU stock 0.117% @2,500 -> 0.115% @10k; ETF 0.110%->0.108%; @1,000 ETF 0.263% / stock 0.270% ("0.26%" = ETF row).
  Fixed 0.300% @2,000, 0.100% @6,000. C2 @<=0.15% RT: Tiered ETF min EUR 1,800 / stock 1,900 -> 5 positions; Fixed min 4,000 -> 2.
  NOTE: the ~0.01-0.02 pp above the 0.10% commission floor is the ASSUMED Tiered exchange/clearing fee (f2_common TIER_TP:
  0.0072% + EUR 0.03 stock, 0.0036% + 0.03 ETF) — not on any cited page. Position count is EUR-venue only (US Tiered USD-held: 22).

## Claim 1 — source checks
- IBIE market data page https://www.interactivebrokers.ie/en/pricing/market-data-pricing.php (re-fetched, non-pro/month):
  "Spot Market Germany (Frankfurt/Xetra) (L1) | Germany | EUR 16.25"; "CBOT/CME/COMEX/NYMEX Real-Time (L1) 14 | USD 1.55" each;
  "Deutsche Boerse ETFs | Fee Waived"; "Cboe EU Equities (L1) | Fee Waived"; also "Europe Equity and Derivative Display Value
  Bundle EUR 12.50 Base Waived for Activity", "Alternative European Equities (L1) Fee Waived". ALL quoted numbers MATCH.
  Caveat: scraped footnote "14" reads "account must generate at least USD 20 in commissions per month to have the monthly fee
  waived" — but footnote numbering on the scrape is visibly misaligned elsewhere (e.g. "Cboe BZX 13" -> "Includes all options
  exchanges"), so a CME-L1 waiver is NOT established either way. Framing: Xetra L1 1.95%/yr is optional (Cboe EU L1 free covers
  EU single stocks off-primary), so it is an upper-end line item, not a requirement — the claim does list the free alternatives.
- gov.uk buy-shares-electronically: "SDRT is charged at 0.5% when you buy shares electronically." MATCH. Overview page (gov.uk/tax-buy-shares):
  scope = "existing shares in a company incorporated in the UK" + "shares in a foreign company that has a share register in the UK";
  "You do not normally have to pay Stamp Duty or SDRT if you buy foreign shares outside the UK". ETFs not mentioned explicitly ->
  "UCITS ETFs not in scope" is an inference (London-listed UCITS ETFs are mostly Irish/Lux-domiciled), plausible, not quoted.
- BOFiP ACTU-2025-00034 (dated 28/05/2025, published 2025-02-14): LF 2025 art. 98 "porte à 0,4 % le taux ... à compter du 1er avril
  2025". MATCH. Legifrance art. 235 ter ZD (version in force 22/10/2026, modified by LOI n°2026-103 du 19 février 2026, art. 17):
  "V.-Le taux de la taxe est fixé à 0,4 %." Scope (I): regulated-market equity, French registered office, mcap > EUR 1bn at 1 Dec of
  prior year, acquisition giving rise to transfer of ownership (=> intraday round trips not taxed). Rate still 0.4% after 2026 change. MATCH.
- Agenzia Entrate ITF page (last update 17 Mar 2026): shares of Italian-resident issuers "aliquota dello 0,4% ... (l'aliquota è stata
  dello 0,2% per le operazioni ... fino al 31 dicembre 2025). L'aliquota è ridotta alla metà per ... mercati regolamentati o sistemi
  multilaterali di negoziazione." => 0.2% on regulated markets/MTF from 2026-01-01 (was 0.1%). Base = net daily balance per instrument
  (intraday round trips net out); exempt if Nov avg mcap < EUR 500m. MATCH ("doubled to 0.2% on regulated markets from 2026-01-01").
- Agencia Tributaria ITF page: "indirect tax on onerous acquisitions of shares in Spanish companies with a market capitalisation of more
  than 1 billion euros" — NO rate shown, exactly as the claim discloses. Statutory rate to confirm from Ley 5/2020 (BOE).
- BOE Ley 5/2020 (consolidated, last update 01/07/2022; Exa search hit boe.es/buscar/act.php?id=BOE-A-2020-12356 + consolidated PDF):
  "Artículo 7. Tipo impositivo. El impuesto se exigirá al tipo impositivo del 0,2 por ciento." -> Spain 0.2% statutory CONFIRMED
  (source not cited by the claim; claim correctly says the Agencia Tributaria page did not show it).
- IBIE interest page https://www.interactivebrokers.ie/en/accounts/fees/pricing-interest-rates.php (NOT cited by claim 1; checked):
  "EUR | 0 <= 10,000 | 0% ; > 10,000 | 1.976% (BM - 0.5%)", rates as of 18 Sep 2026; NAV < USD 100k -> proportionally lower. CONFIRMED.

## Re-fetch of the IBIE stocks page (live, Exa, 46k chars) vs cached copy
Identical on every row used (US, AT/BE/FR/DE/IT/NL, Spain Tiered N/A, Portugal Tiered 0.05%/EUR1.25 & Fixed 0.15%/EUR 6, Baltics Fixed
0.2%/EUR 10, Sweden EUR Fixed 0.10%/EUR 4, Europe disclosures incl. directed-API note, EUR 3/EUR 6,000 bullet, Euronext ETF EUR 0.75
note 3, PTM levy). Cached copy is faithful.

## Sensitivity of the derived Tiered numbers to the unsourced exchange-fee assumption
Source: IB LLC Xetra fee page https://www.interactivebrokers.com/en/accounts/fees/IBIS-StkFees.php (Exa, 2026-10-22):
  Others lean 0.0072% no min | standard 0.0072% min EUR 0.90 | retail 0.0040% (std min 0.50) | ETFs lean 0.0036% | std 0.0072% min 0.90;
  clearing EUR 0.02 + 0.0008%; regulatory EUR 0.01; "Transaction fees are waived for Retail Orders executed on Xetra when Xetra is
  selected according to Best Execution Policy".
Script: work/verify/F2_costs/citations/xetra_fee_sensitivity.py
Cmd: cd work/verify/F2_costs/citations && "C:/Users/user/anaconda3/python.exe" -I xetra_fee_sensitivity.py > xetra_fee_sensitivity_output.txt
Result (stock; RT % @ 2,500 / 5,000 / 10,000; min ticket for RT<=0.15%; positions @EUR10k):
  F2 assumption 0.117/0.116/0.115, 1,900, 5 | IBIS lean 0.118/0.117/0.117, 1,950, 5 | IBIS standard 0.176/0.139/0.120, 3,850, 2 |
  retail std 0.144/0.123/0.112, 2,400, 4 | retail waived 0.104/0.103/0.102, 1,750, 5 | Fixed 0.240/0.120/0.100, 4,000, 2.
  (ETF rows: F2 0.110/0.108/0.108 -> 5; standard identical to stock -> 2.)
=> F2's assumption == IBIS LEAN rates (within 0.002 pp). "Tiered 0.11-0.12% @>=2,500" and "4-5 positions" hold for lean/retail order
   classification; under IBIS STANDARD-order rates (EUR 0.90 min exchange fee) Tiered @2,500 = 0.18% and only 2 positions fit (= Fixed).
   Which classification IBKR SmartRouted retail orders get is NOT stated on any fetched page -> unresolved; claim text does not flag it.

## Verdicts
### Claim 0 — PARTIALLY SUPPORTED
- Every raw schedule number matches the official pages re-fetched 2026-10-22: EU Tiered 0.05%/EUR 1.25/EUR 29 + exch/clearing;
  Fixed 0.05%/EUR 3 (direct 0.10%/EUR 4); US Fixed 0.005/sh min 1, Tiered 0.0035 min 0.35; micro futures USD 0.25 (E-micro FX
  0.15); exchange fees MES 0.35, MGC 0.70, MCL 0.60, M6E 0.24, 10Y 0.30; NFA 0.01; auto-FX 0.03% ("typically"). "Fixed 0.10% only
  from EUR 6,000" is backed verbatim by the IBIE bullet ("€3 per trade ... over €6000 the cost is .05%").
- Driver of "partial": "Tiered about 0.11-0.12% for tickets >= EUR 2,500" and "at most 4-5 positions on Tiered" need the exchange/
  clearing add-on, which is on no cited page. It is an ASSUMPTION in f2_common (0.0072% + EUR 0.03) that equals IBKR's Xetra LEAN
  rates. Under IBKR's Xetra STANDARD-order rates (EUR 0.90 min) Tiered = 0.176% @2,500 and 2 positions (= Fixed). Unresolved.
  Also SmartRouting can fill on Tradegate/gettex/Cboe EU, whose fees the Xetra page does not cover.
- Minor: (a) "Tiered available only to SmartRouted API orders" over-reads "directed API orders cannot use the Tiered fee structure";
  (b) "EUR-venue" overgeneralises: Spain Tiered N/A, Portugal Fixed 0.15%/EUR 6, Baltics Fixed 0.2%/EUR 10, Sweden-EUR Fixed
  0.10%/EUR 4; (c) Euronext (FR/NL/BE) ETFs carry EUR 0.75/execution on Fixed (note 3); (d) Tiered futures add "Overnight Position
  Fees"; (e) "0.26% @EUR 1,000" is the ETF row (stock 0.27%); (f) exchange-fee pages are IB LLC (.com) pages.
- Reader trap: the 0.15% threshold is commission(+fees) only, no spread. With F2's own 4 bp half-spread no EU-venue Tiered ticket
  is below 0.15% (0.195% even at EUR 10K; f2_c_ibie_model_output.txt C1). Position count is EUR-venue only (US Tiered USD-held: 22).
### Claim 1 — SUPPORTED (with caveats)
- UK SDRT 0.5% (gov.uk), FR TTF 0.4% from 2025-04-01 (BOFiP ACTU-2025-00034; Legifrance art. 235 ter ZD V, still 0.4% in the
  version in force 22/10/2026 after LOI 2026-103), IT 0.2% on regulated markets/MTF from 2026-01-01 (Agenzia Entrate, upd. 17 Mar
  2026; OTC 0.4%), ES 0.2% (BOE Ley 5/2020 art. 7; correctly disclosed as not on the Agencia Tributaria page). Market data: Xetra L1
  EUR 16.25 (=1.95%/yr), CME/CBOT/COMEX/NYMEX L1 USD 1.55 each, Deutsche Boerse ETFs + Cboe EU L1 waived — all exact.
- Caveats: 0% interest on first EUR 10K is TRUE (IBIE interest page: EUR 0<=10,000 -> 0%) but that page is not in the claim's
  evidence list. Scope omitted: FR = French registered office & mcap > EUR 1bn & ownership transfer; IT = Italian issuer, net daily
  balance, exempt < EUR 500m; ES = Spanish cos > EUR 1bn -> intraday round trips untaxed (FR/IT). "UCITS ETFs not in scope" is an
  inference, not quoted. FR ~0.60% is 0.622% in the model; FR/DE include assumed 4 bp half-spread, UK includes auto-FX but no spread
  (mixed bases, immaterial). Xetra L1 is optional (Cboe EU L1 free). CME-L1 commission waiver unresolved (scraped footnotes misaligned).

## Repo guardrail
git -C "C:/Users/user/OneDrive/Dokumente/13_Claude.ai/Personal/Tradebot" status --porcelain -> EMPTY (0 lines), 2026-10-22.
