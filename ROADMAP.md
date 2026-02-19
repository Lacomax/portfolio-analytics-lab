# Trading Bot Roadmap
**Last Updated:** 2026-02-19

---

## Current State

- **Version**: v3.61.0
- **Tests**: 3,134 passing
- **Symbols**: 154 across 8 instrument types
- **IB Live**: Running CARVER portfolio (configurable via `--portfolio`)
- **CPCV**: Last run 2026-02-15, all 5 portfolios ROBUST, OOS Sharpe positive
- **Dashboard**: `scripts/serve_dashboard.py` (port 8050)

---

## Planned (Priority Order)

### High Priority (Next 1-3 Months)

1. **IB Live: Multi-Portfolio or Best-Of Rotation**
   - Currently runs single portfolio (CARVER default)
   - Option A: Run best CPCV performer (currently MAX by OOS Sharpe)
   - Option B: Rotate based on regime (CARVER in bear, MAX in bull)
   - Requires: regime-aware portfolio selection logic

2. **IB Live: Limit Orders with Timeout**
   - Zero-slippage entry, 60s timeout, MKT fallback
   - Reduces execution cost by ~0.15% per trade

3. **CPCV Quarterly Re-run**
   - Last run: 2026-02-15 (102 symbols, 5-fold, staged engine)
   - Next due: ~2026-05-15
   - Run with `--signal-every-n 1` for maximum signal density
   - Monitor for parameter stability vs drift

4. **Async Scanner**
   - Reduce scan latency via concurrent symbol fetching
   - `asyncio.gather` for `HybridFetcher.fetch_batch`
   - ~200 LOC, 30 tests

### Medium Priority (Month 4-6)

5. **Scale Capital**
   - Start with $10K (current paper equity)
   - Validate IB Live P&L matches paper trader P&L within tolerance
   - Monitor slippage vs TCA model predictions
   - Decision point: 3 months of IB Live data

6. **Enhanced ORB + Fair Value Gap**
   - Add FVG detection to signal scoring
   - Volume profile confirmation
   - Impact: +3-5% win rate

7. **Multi-Timeframe Activation**
   - Currently disabled in config.yaml
   - Validate reduces false entries
   - Impact: -15-20% false entries

### Low Priority (Future)

8. **Dynamic Pearson Correlation in Backtest** (Layer A-1)
   - Compute actual pairwise correlation from OHLCV in unified_engine
   - Replace hardcoded CORRELATED_PAIRS with data-driven thresholds

9. **Market Hours Enforcement in Backtest** (Layer A-2)
   - Port calendar logic to unified_engine.py
   - Currently only uses `calendar_blocked` flag

10. **Order Book Depth Checks** (Crypto)
    - Pre-entry liquidity validation

11. **Pairs Trading / Cointegration**
    - Statistical arbitrage

12. **VectorBT Migration**
    - Faster backtesting (1000x speedup)

---

## Removed from Roadmap

| Item | Reason |
|------|--------|
| QuantConnect Migration | IB Live V4 is the live trading platform (direct IB API, no intermediary needed) |
| Walk-Forward Validation | CPCV with staged cross-symbol engine provides equivalent validation |
| CSCV Validation | CPCV already implements combinatorial purged cross-validation |
| Streamlit Dashboard | Deleted — replaced by static HTML dashboard with AJAX |
| VWAP/TWAP Execution | Overkill for $10K portfolio with micro positions |
| Sentiment Analysis | Low priority, edge eroded by HFT |
| Funding Rate Arbitrage | Requires separate exchange accounts (Binance/Bybit), not IB-compatible |

---

## Success Metrics

| Metric | Goal | Current | Status |
|--------|------|---------|--------|
| **Portfolios** | 5 paper + 1 IB | 5 + 1 | Done |
| **Tests Passing** | 100% | 100% (3,016) | Done |
| **Known Bugs** | 0 CRIT | 0 | Done |
| **Test Coverage** | 80%+ | ~78% | Close |
| **Type Checking** | 0 errors | ruff 0, mypy 0, pyright 0 | Done |
| **CPCV Validation** | All robust | 5/5 robust | Done |
| **OOS Sharpe** | > 0 | MAX 0.30, SMART 0.25, HYBRID 0.24 | Done |
| **IB Live Running** | Yes | CARVER active | Done |
| **Bug Patterns Documented** | 30+ | 68 | Done |

---

## Strategic Goals

### 3-Month Goal (May 2026)
- Collect 3 months of IB Live trading data
- Compare IB Live P&L vs paper trader P&L (parity validation)
- Run CPCV quarterly re-optimization
- Decide on capital scaling based on live performance

### 6-Month Goal (August 2026)
- Scale to $25K-50K if IB Live profitable
- Add second portfolio to IB Live (likely MAX or SMART)
- Implement limit order execution
- Achieve consistent monthly positive P&L

### 12-Month Goal (February 2027)
- Scale to $50K+ across 2-3 IB portfolios
- Automated regime-based portfolio rotation
- Institutional-grade metrics (Sharpe > 1.5)
- Full automation (no manual intervention)

---

## Maintenance Schedule

### Daily
- Check Telegram /status (portfolio health)
- Review logs for errors/warnings
- Verify daemon heartbeat

### Weekly
- Run /metrics (portfolio comparison, alpha decay)
- Check `data/telegram_sent.log` for anomalies

### Monthly
- Full backtest with updated data
- Config parameter review if alpha decaying
- Review and prune underperforming symbols
- Update this ROADMAP

### Quarterly
- CPCV re-run with latest data
- Performance review vs benchmarks (SPY)
- Strategy refresh based on alpha decay

---

**Next Review:** End of Month (Feb 28, 2026)
