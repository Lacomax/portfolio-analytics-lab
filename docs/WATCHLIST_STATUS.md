# Trading Bot Watchlist Status

**Last Updated**: January 26, 2026
**Last Validation**: January 26, 2026 (CPCV - Lopez de Prado)

## Quick Stats

- **Total Validated Symbols**: 78 (unique)
- **US Validation Method**: CPCV (Combinatorial Purged Cross-Validation)
- **US Pass Rate**: 4.1% (16/387 scored, Elite + Strong tiers only)
- **Status**: READY FOR TRADING

## Breakdown

### By Region
| Region | Count | Timeframe | Markets |
|--------|-------|-----------|---------|
| **US** | 16 | 5m | NYSE, NASDAQ |
| **Crypto** | 21 | 4h | 24/7 Global |
| **Europe** | 21 | 4h | LSE, XETRA, BME, EPA, MIL, SIX, AEX |
| **Asia** | 14 | 1h | TSE, SGX, HKEX, NSE, ASX, KRX |
| **Emerging** | 6 | 1h | Argentina (.BA), Chile (.SN), South Africa (.JO) |

### By Quality
| Quality | Count | Eligible Portfolios |
|---------|-------|---------------------|
| **EXCELLENT** | 3 | All (CON, HYB, SMART, CARVER) - EU/Asia only |
| **GOOD** | 75 | CON, HYB, SMART, CARVER |

### By Portfolio Eligibility
| Portfolio | Eligible Symbols | Notes |
|-----------|------------------|-------|
| **CONSERVATIVE** | 78 | All validated symbols |
| **HYBRID** | 78 | All validated symbols |
| **SMART** | 78 | All validated symbols |
| **CARVER** | 78 | All validated symbols |

## Performance Optimization

**Scan Performance** (with Batch Fetching + Streaming):
- US Market Open: ~30 seconds (16 US + 62 international)
- US Market Closed: ~15 seconds (crypto + international only)
- **Previous**: ~3-4 minutes with 387 US symbols
- **Improvement**: 6-8x faster US scan with CPCV-reduced watchlist

## Validated Symbols (78 Total)

### US Stocks - 5m Scalping (16 symbols) - CPCV Selected

**Selection**: CPCV (Lopez de Prado) on January 26, 2026.
387 US symbols evaluated with 5-fold purged cross-validation (60 days, 5m data).
Only 40 produced tradeable signals; top 16 (Elite + Strong tiers) selected.

**Elite Tier** (Composite > 0.65):
```
#1  HUHU  - Composite: 0.876 | WR: 66.0% | PF: 34.73 | Sharpe: 4.79 | 4/5 consistent
#2  CTEV  - Composite: 0.706 | WR: 54.7% | PF: 2.47  | Sharpe: 4.49 | 5/5 consistent
#3  MRNA  - Composite: 0.696 | WR: 54.6% | PF: 1.49  | Sharpe: 2.55 | 5/5 consistent
#4  NUAI  - Composite: 0.672 | WR: 50.7% | PF: 1.57  | Sharpe: 2.07 | 4/5 consistent
#5  QBTS  - Composite: 0.672 | WR: 54.3% | PF: 1.67  | Sharpe: 2.10 | 4/5 consistent
```

**Strong Tier** (Composite 0.58 - 0.65):
```
#6  LC    - LendingClub       | WR: 52.0% | PF: 1.07 | 4/5 consistent
#7  UPST  - Upstart Holdings  | WR: 54.0% | PF: 1.33 | 3/5 consistent
#8  HUBS  - HubSpot           | WR: 51.0% | PF: 1.00 | 4/5 consistent
#9  HUT   - Hut 8 Mining      | WR: 47.7% | PF: 1.06 | 3/5 consistent
#10 OSCR  - Oscar Health      | WR: 52.9% | PF: 1.17 | 3/5 consistent
#11 TZA   - Small Cap Bear 3X | WR: 53.6% | PF: 1.31 | 3/5 consistent
#12 IE    - Ivanhoe Electric   | WR: 48.0% | PF: 1.19 | 3/5 consistent
#13 RGTI  - Rigetti Computing  | WR: 45.3% | PF: 1.06 | 3/5 consistent
#14 BBAI  - BigBear.ai        | WR: 43.9% | PF: 1.03 | 3/5 consistent
#15 BA    - Boeing             | WR: 52.1% | PF: 1.29 | 3/5 consistent
#16 GE    - GE Aerospace       | WR: 52.9% | PF: 1.15 | 3/5 consistent
```

**CPCV Parameters**: N=5 folds, k=1 test fold, purge=78 bars (1 day), embargo=39 bars (half day)
**Composite Formula**: 30% Sharpe + 25% PF + 15% WR + 15% Consistency + 10% Trades + 5% Stability
**Full results**: `backtests/results/cpcv_us_top40.json`

### Crypto - 4h Swing (21 symbols)
```
Layer 1: DOT-USD, ADA-USD, ATOM-USD, AVAX-USD, SOL-USD, NEAR-USD
DeFi:    AAVE-USD, LINK-USD
Gaming:  AXS-USD, SAND-USD, MANA-USD
Legacy:  BTC-USD, LTC-USD, BCH-USD, TRX-USD
Exchange: BNB-USD, LEO-USD, CRO-USD, GT-USD
AI:      FET-USD
Meme:    SHIB-USD
```

### Europe - 4h Swing (21 symbols)
```
UK - London Stock Exchange (8):
HSBA.L, RIO.L (EXCELLENT), RR.L (EXCELLENT), AZN.L, BP.L, BA.L, BARC.L, LLOY.L

Germany (1): RWE.DE
Spain (4):   SAN.MC, TEF.MC, BBVA.MC, IBE.MC
France (3):  OR.PA, AIR.PA, BNP.PA
Netherlands (2): INGA.AS, PRX.AS
Italy (2):   ENEL.MI, UCG.MI
Switzerland (1): UBSG.SW
```

### Asia - 1h Swing (14 symbols)
```
Japan (4):     9984.T, 9432.T, 6861.T, 8306.T
Singapore (3): D05.SI, U11.SI, O39.SI
Hong Kong (3): 1810.HK, 1211.HK, 3690.HK
India (1):     TCS.NS (EXCELLENT)
Australia (1): FMG.AX
South Korea (2): 000660.KS, 005380.KS
```

### Emerging Markets - 1h Swing (6 symbols)
```
Argentina (3): GGAL.BA, BMA.BA, TXAR.BA
Chile (2):     SQM-B.SN, COPEC.SN
South Africa (1): MTN.JO
```

## Recently Removed

### January 26, 2026 - CPCV US Reduction
- **371 US symbols removed** (387 -> 16) via CPCV validation
- 347 symbols produced 0 tradeable signals under CONSERVATIVE rules
- 24 "Viable" tier symbols (composite 0.55-0.58) removed by user decision
- Notable removals: DUST, JDST, SOXL, SOXS, LABD, LABU, HOOD, SPCE, ARQQ, IONQ, QUBT
- Full ranking preserved in `backtests/results/cpcv_us_top40.json`

### January 20, 2026
- **COMI.CA** (Compania Minera Milpo) - Insufficient data (only 28 bars), likely delisted or suspended

## Warnings

### Current Warnings
- **SHIB-USD**: Price rounds to $0.0000 (actual: ~$0.000018) - This is NORMAL for memecoins, not a data issue
- **HUHU** (#1 CPCV): Only 27 total trades across 5 folds - statistically less reliable than #2-5

## Validation History

| Date | Method | Symbols Tested | Passed | Selected | Notes |
|------|--------|----------------|--------|----------|-------|
| 2026-01-26 | CPCV (Lopez de Prado) | 387 US | 40 scored | 16 kept | Elite + Strong tiers |
| 2026-01-21 | Walk-Forward + Monte Carlo | 3000+ | 449 | 449 | All regions |
| 2026-01-20 | Manual | 88 | 86 | 86 | Removed COMI.CA |

## Next Steps

1. **Weekly CPCV**: Run `python backtests/cpcv_us_stock_selector.py` weekly to refresh US selection
2. **Monitor top 16**: Track live performance vs CPCV predictions
3. **Re-evaluate Viable tier**: If top 16 underperforms, consider adding ranks #17-40 back
4. **Regional CPCV**: Apply same method to EU/Asia/Crypto (different timeframes)

## Files

- **Watchlist**: `data/validated_watchlist.json` (78 unique symbols)
- **CPCV Results**: `backtests/results/cpcv_us_top40.json` (full ranking of 40 scored symbols)
- **CPCV Script**: `backtests/cpcv_us_stock_selector.py`
- **Validation Results**: `data/validation_results.json` (detailed metrics)

## Data Quality Notes

### Outlier Detection
The HybridFetcher automatically removes bad ticks (outliers >3 standard deviations):
- **Normal range**: 0.5% - 5% of data points
- **High but acceptable**: 10-12% (Korean stocks, some cryptos - real volatility)
- **Concerning**: >20% (COMI.CA had 21.4% before failure)

### Volume Health
All validated symbols meet minimum liquidity requirements:
- **Crypto**: Excellent liquidity across all pairs
- **US**: CPCV-selected symbols all have sufficient volume for 5m scalping
- **Europe**: Strong liquidity in major indices (FTSE, DAX, CAC)
- **Asia**: Adequate volume for 1h swing trading
- **Emerging**: Lower volume but sufficient for position sizes used

## Recent Updates

### January 26, 2026 - CPCV US Stock Selection
- CPCV (Lopez de Prado) applied to 387 US symbols
- 5-fold purged cross-validation with 60-day 5min data
- Only 40/387 produced tradeable signals (89.7% were dead weight)
- Top 16 selected (Elite + Strong tiers), Viable tier excluded
- US watchlist reduced from 387 to 16 symbols
- Total watchlist: 78 symbols (was 449)
- Scan time improvement: ~30s vs ~3-4min (6-8x faster)

### January 22, 2026 - Performance Optimization
- Batch Fetching: `yf.download()` batch mode (10-20x faster)
- Streaming Processing: Signals yield immediately
- Market Hours Filter: Skips closed markets

### January 21, 2026 - Massive Validation
- Walk-Forward + Monte Carlo on 3000+ symbols
- 449 symbols validated (13.6% pass rate)

---

**Status**: WATCHLIST HEALTHY - Ready for 4 portfolios (CON/HYB/SMART/CARVER)
**Performance**: OPTIMIZED - CPCV-reduced US watchlist + batch fetching
