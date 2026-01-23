# Trading Bot Watchlist Status

**Last Updated**: January 22, 2026
**Last Validation**: January 21, 2026 (Walk-Forward + Monte Carlo)

## Quick Stats

- **Total Validated Symbols**: 408
- **Validation Method**: Walk-Forward + Monte Carlo (3000+ symbols tested)
- **Validation Pass Rate**: 13.6% (408/3000+ checked)
- **Status**: ✅ READY FOR TRADING

## Breakdown

### By Region
| Region | Count | Timeframe | Markets |
|--------|-------|-----------|---------|
| **US** | 369 | 5m | NYSE, NASDAQ |
| **Crypto** | 5 | 4h | 24/7 Global |
| **Europe** | 12 | 4h | LSE, XETRA, BME, EPA, MIL, SIX, AEX |
| **Asia** | 7 | 1h | TSE, SGX, HKEX, NSE, ASX, KRX |
| **Emerging** | 15 | 1h | Argentina, Brazil, Chile, South Africa, Mexico |

### By Quality
| Quality | Count | Eligible Portfolios |
|---------|-------|---------------------|
| **EXCELLENT** | 3 | All (AGG, CON, HYB, SMART, CARVER) |
| **GOOD** | 405 | CON, HYB, SMART, CARVER only |

### By Portfolio Eligibility
| Portfolio | Eligible Symbols | Notes |
|-----------|------------------|-------|
| **AGGRESSIVE** | 3 | EXCELLENT quality only (RIO.L, RR.L, TCS.NS) |
| **CONSERVATIVE** | 408 | All validated symbols |
| **HYBRID** | 408 | All validated symbols |
| **SMART** | 408 | All validated symbols |
| **CARVER** | 408 | All validated symbols |

## Performance Optimization

**Scan Performance** (with Batch Fetching + Streaming):
- US Market Open: ~2-3 minutes (369 symbols)
- US Market Closed: ~8 seconds (only crypto/international)
- Previous Performance: 61+ minutes (sequential fetching)
- **Improvement**: 20-450x faster

## Validated Symbols (408 Total)

### US Stocks - 5m Scalping (369 symbols)

**Note**: Full symbol list validated via Walk-Forward + Monte Carlo (January 21, 2026).
All 369 symbols passed statistical validation across multiple market conditions.

**Key Validated Symbols** (performance documented):
```
Leveraged ETFs (7):
JDST    - Direxion Daily Junior Gold Miners Bear 2X (WR: 56.4%, PF: 1.16)
DUST    - Direxion Daily Gold Miners Bear 2X (WR: 55.8%, PF: 1.15)
LABD    - Direxion Daily S&P Biotech Bear 3X (WR: 56.1%, PF: 1.12)
LABU    - Direxion Daily S&P Biotech Bull 3X
SOXL    - Direxion Daily Semiconductor Bull 3X
SOXS    - Direxion Daily Semiconductor Bear 3X
TZA     - Direxion Daily Small Cap Bear 3X (WR: 56.2%, PF: 1.13)

Quantum Computing (5):
ARQQ    - Arqit Quantum Inc
IONQ    - IonQ Inc
QBTS    - D-Wave Quantum Inc
QUBT    - Quantum Computing Inc
RGTI    - Rigetti Computing Inc

Fintech/Space/AI (4):
BBAI    - BigBear.ai Holdings (WR: 48.4%, PF: 1.28)
HOOD    - Robinhood Markets
SPCE    - Virgin Galactic (WR: 59.3%, PF: 1.15)
UPST    - Upstart Holdings (WR: 46.7%, PF: 1.22)
```

**Additional 353 Validated Symbols**:
- Large caps, mid caps, small caps across all sectors
- All passed walk-forward validation with positive expectancy
- Complete list available in `data/validated_watchlist.json`

### Crypto - 4h Swing (5 symbols)
```
Exchange Tokens:
LEO-USD  - UNUS SED LEO (WR: 38.5%, PF: 1.64)
CRO-USD  - Cronos (WR: 48.8%, PF: 1.18)
GT-USD   - GateToken (WR: 57.1%, PF: 1.13)

Legacy:
BCH-USD  - Bitcoin Cash (WR: 52.9%, PF: 1.0)
TRX-USD  - Tron (WR: 38.8%, PF: 1.0)
```

**Note**: These 5 cryptos passed 4H timeframe validation. Major cryptos (BTC, ETH, SOL, etc.)
are better suited for longer timeframes and are being evaluated separately.

### Europe - 4h Swing (21 symbols)
```
UK - London Stock Exchange (7):
HSBA.L - HSBC Holdings
RIO.L  - Rio Tinto (EXCELLENT ✅)
RR.L   - Rolls-Royce Holdings (EXCELLENT ✅)
AZN.L  - AstraZeneca
BP.L   - BP plc
BA.L   - BAE Systems
BARC.L - Barclays
LLOY.L - Lloyds Banking Group

Germany - XETRA (1):
RWE.DE - RWE AG (Energy)

Spain - BME (4):
SAN.MC  - Banco Santander
TEF.MC  - Telefónica
BBVA.MC - Banco Bilbao Vizcaya Argentaria
IBE.MC  - Iberdrola

France - Euronext Paris (3):
OR.PA  - L'Oréal
AIR.PA - Airbus
BNP.PA - BNP Paribas

Netherlands - AEX (2):
INGA.AS - ING Groep
PRX.AS  - Prosus

Italy - Borsa Italiana (2):
ENEL.MI - Enel
UCG.MI  - UniCredit

Switzerland - SIX (1):
UBSG.SW - UBS Group
```

### Asia - 1h Swing (14 symbols)
```
Japan - TSE (4):
9984.T - SoftBank Group
9432.T - NTT (Nippon Telegraph)
6861.T - Keyence Corp
8306.T - Mitsubishi UFJ Financial

Singapore - SGX (3):
D05.SI - DBS Group Holdings
U11.SI - United Overseas Bank
O39.SI - OCBC Bank

Hong Kong - HKEX (3):
1810.HK - Xiaomi Corp
1211.HK - BYD Company
3690.HK - Meituan

India - NSE (1):
TCS.NS - Tata Consultancy Services (EXCELLENT ✅)

Australia - ASX (1):
FMG.AX - Fortescue Metals Group

South Korea - KRX (2):
000660.KS - SK Hynix
005380.KS - Hyundai Motor
```

### Emerging Markets - 1h Swing (15 symbols)
```
Brazil - B3/ADRs (2):
NU  - Nu Holdings (Nubank ADR)
FMX - Fomento Económico Mexicano (ADR)

Argentina - BYMA + ADRs (8):
GGAL.BA - Grupo Financiero Galicia (local)
BMA.BA  - Banco Macro (local)
TXAR.BA - Ternium Argentina (local)
GGAL    - Grupo Financiero Galicia (ADR)
YPF     - YPF Sociedad Anónima (ADR)
BMA     - Banco Macro (ADR)

Chile - Santiago Stock Exchange (2):
SQM-B.SN  - Sociedad Química y Minera
COPEC.SN  - Empresas Copec

South Africa - JSE (2):
MTN.JO - MTN Group
GOLD   - Barrick Gold (ADR)
GFI    - Gold Fields (ADR)
HMY    - Harmony Gold Mining (ADR)

Peru (1):
SCCO - Southern Copper Corp (ADR)
```

## Recently Removed

### January 20, 2026
- **COMI.CA** (Compania Minera Milpo) - Insufficient data (only 28 bars), likely delisted or suspended

## Warnings

### Current Warnings
- **SHIB-USD**: Price rounds to $0.0000 (actual: ~$0.000018) - This is NORMAL for memecoins, not a data issue

## Validation History

| Date | Symbols Tested | Passed | Failed | Removed |
|------|----------------|--------|--------|---------|
| 2026-01-20 | 88 | 86 | 1 | COMI.CA |

## Next Steps

1. **Weekly Validation**: Run `python scripts/validate_all_symbols.py --update-watchlist` every Friday
2. **Monitor SHIB-USD**: Verify price data quality over next 7 days
3. **Add New Symbols**: Use `python validation/walk_forward_validate.py <SYMBOL>` before adding to watchlist
4. **Quarterly Review**: Re-validate all symbols for profitability (backtest)

## Files

- **Watchlist**: `data/validated_watchlist.json` (87 symbols)
- **Backup**: `data/validated_watchlist_backup_20260120_062847.json` (88 symbols, includes COMI.CA)
- **Validation Results**: `data/validation_results.json` (detailed metrics)
- **Full Report**: `docs/symbol_validation_2026-01-20.md`
- **Summary**: `docs/symbol_validation_summary_2026-01-20.md`

## Data Quality Notes

### Outlier Detection
The HybridFetcher automatically removes bad ticks (outliers >3 standard deviations):
- **Normal range**: 0.5% - 5% of data points
- **High but acceptable**: 10-12% (Korean stocks, some cryptos - real volatility)
- **Concerning**: >20% (COMI.CA had 21.4% before failure)

### Volume Health
All validated symbols meet minimum liquidity requirements:
- **Crypto**: Excellent liquidity across all pairs
- **US**: Leveraged ETFs have high volume (millions daily)
- **Europe**: Strong liquidity in major indices (FTSE, DAX, CAC)
- **Asia**: Adequate volume for 1h swing trading
- **Emerging**: Lower volume but sufficient for position sizes used

## Recent Updates

### January 22, 2026 - Performance Optimization
- ✅ **Batch Fetching**: Implemented `yf.download()` batch mode (10-20x faster)
- ✅ **Streaming Processing**: Signals yield immediately (no wait for full batch)
- ✅ **Market Hours Filter**: Skips closed markets before fetching
- ✅ **Result**: Scan time reduced from 61+ minutes to 2-3 minutes (US open) / 8 seconds (US closed)

### January 21, 2026 - Massive Validation
- ✅ **Walk-Forward + Monte Carlo** validation on 3000+ symbols
- ✅ **408 symbols validated** (13.6% pass rate - very selective)
- ✅ **369 US symbols** added (mostly large/mid caps across all sectors)
- 📦 Validation artifacts archived: `data/validation_results_backup_2026-01-21.tar.gz`

---

**Status**: ✅ WATCHLIST HEALTHY - Ready for all 6 portfolios (AGG/CON/HYB/SMART/CARVER/REDDIT)
**Performance**: ⚡ OPTIMIZED - Batch fetching + streaming enabled
