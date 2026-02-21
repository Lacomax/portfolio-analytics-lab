# Improvement Day Design — 2026-02-21

**Context**: Market closed (Saturday). All 4 areas address findings from Performance Analysis (9 days, 356 trades, -$1,378 net).

**Scope**: Performance fixes (non-crypto, EU IBKR) + CI/CD hardening + commission-aware filter + test coverage push.

---

## Area 1: Performance Fixes

### 1A. Trailing Stop Tuning

**Problem**: Avg trailing winner = $6.32, avg stop loss = -$49.48. 8:1 negative ratio. Tiers tighten too early.

**Current** (config.yaml):
```yaml
tier1_profit_pct: 1.5   → tighten to 1.0x ATR
tier2_profit_pct: 3.0   → tighten to 0.75x ATR
```

**Proposed**:
```yaml
tier1_profit_pct: 2.0   # Let winners run longer
tier2_profit_pct: 4.0   # Same principle
tier1_multiplier: 1.2   # Slightly looser (was 1.0)
tier2_multiplier: 0.85  # Slightly looser (was 0.75)
```

**Files**: config.yaml + 4-file sync (dataclasses.py, loader.py, trading_config.py). No code changes in exit_engine.py — values read dynamically.

**Risk**: Low. Worst case = a winner that would have closed at +1.5% falls to breakeven. But data shows current tiers cut winners at $6.32 avg, so significant upside.

---

### 1B. EOD Close Override for Overnight Holding

**Problem**: 200 forced exits (56% of trades), UK -$184, Japan -$241. `overnight_holding.enabled: true` does NOT prevent EOD close — it only adds protective rules.

**Root cause**: `exit_pipeline.py` lines 422-431 treat EOD close as MANDATORY for all stocks. The overnight_holding config only controls Friday timing and protective close conditions, but never skips the EOD check.

**Solution**: Add conditional skip in `exit_pipeline.py`:

```python
# Before EOD check (line ~420)
if self._should_hold_overnight(symbol, position, snapshot):
    pass  # Skip EOD close, hold overnight
else:
    # Existing EOD close logic
```

**`_should_hold_overnight()` conditions (ALL must be true)**:
1. `overnight_holding.enabled: true`
2. Day is Mon-Thu (config: `hold_monday` through `hold_thursday`)
3. Position unrealized P&L > -2% (protective close for big losers)
4. VIX < 30 (no holding in high-vol environments)
5. Symbol is a stock (not futures/forex/CFD which have their own session logic)

**New config field**:
```yaml
overnight_holding:
  stocks:
    allow_overnight_international: true   # NEW: Skip EOD for Mon-Thu
    protective_close_loss_pct: -2.0       # NEW: Force close if loss > 2%
    protective_close_vix: 30              # NEW: Force close if VIX > 30
```

**Files**: `src/paper_trading/exit_pipeline.py` (~30 LOC), config.yaml, 4-file sync.

**Impact**: UK stocks get 16+ hours instead of ~7h. Japan stocks get full overnight. Expected to recover most of the -$425 EOD drag.

---

### 1C. Reduce SMART/CARVER Frequency

**Problem**: 97-102 trades in 9 days = 11+/day. Commission drag: $279 (SMART), $292 (CARVER).

**Solution**: Add `max_entries_per_day` per-portfolio limit.

**Implementation**:
```python
# New in entry_filters.py
def check_daily_entry_limit(
    portfolio: PortfolioSnapshot,
    config: TradingConfig,
    portfolio_name: str,
) -> tuple[bool, str]:
    """Block entries if portfolio exceeded daily limit."""
    limit = config.get_max_entries_per_day(portfolio_name)
    if limit is None:
        return True, "OK"

    today = datetime.now().date()
    today_entries = sum(
        1 for t in portfolio.trades
        if t.entry_time and t.entry_time.date() == today
    )
    # Also count open positions entered today
    today_entries += sum(
        1 for p in portfolio.positions
        if p.entry_time and p.entry_time.date() == today
    )

    if today_entries >= limit:
        return False, f"DAILY_LIMIT ({today_entries}/{limit})"
    return True, "OK"
```

**Config**:
```yaml
portfolio_overrides:
  SMART:
    max_entries_per_day: 6
  CARVER:
    max_entries_per_day: 6
```

**Files**: entry_filters.py (~25 LOC), config.yaml, 4-file sync (add to PortfolioExitOverrides or new PortfolioEntryOverrides).

---

### 1D. UK Stock Min-Score Boost

**Problem**: .L stocks 43% WR, -$235 in 90 trades. Signal noise on UK market.

**Solution**: Per-region min_score override in config.yaml:
```yaml
region_overrides:
  uk:
    min_score: 55    # Stricter than global 45
  japan:
    min_score: 50    # Slightly stricter
```

**Alternative (simpler)**: Add worst .L performers (BP.L, GSK.L, IAG.L, MKS.L, MRO.L) to `excluded_symbols.stocks` in config.yaml. Zero code changes.

**Recommended**: Start with exclusion list (immediate, zero risk), add per-region overrides later if pattern persists.

---

## Area 2: Commission-Aware Entry Filter

**Problem**: $1,170 commissions vs $-234 gross P&L. Some trades have negative expected value after fees.

**Design**:
```python
# New in entry_filters.py
def check_commission_viable(
    signal: dict,
    position_value: float,
    symbol: str,
    config: TradingConfig,
) -> tuple[bool, str]:
    """Skip entry if round-trip commission eats too much of position value."""
    price = signal.get("price", 0)
    if price <= 0 or position_value <= 0:
        return True, "OK"

    shares = position_value / price
    from src.core.commission import calculate_commission

    entry_comm = calculate_commission(
        shares, price, symbol,
        config.commissions, config.leveraged_etfs
    )
    roundtrip = entry_comm * 2  # Approximate exit commission = entry

    threshold = config.commission_threshold_pct / 100  # Stored as 1.5 = 1.5%
    if roundtrip / position_value > threshold:
        return False, f"COMMISSION_HIGH ({roundtrip/position_value:.1%} > {threshold:.1%})"

    return True, "OK"
```

**Config**:
```yaml
limits:
  commission_threshold_pct: 1.5  # Skip if round-trip > 1.5% of position value
```

**Integration point**: Called from `_common_entry_checks()` in entry_filters.py, after position limits and before R:R check. Applies to all 5 portfolios + IB Live automatically.

**Files**: entry_filters.py (~30 LOC), commission.py (no changes, just imported), config.yaml, 4-file sync.

---

## Area 3: Per-Symbol Auto-Blacklist

**Problem**: Some symbols have structural negative edge (LEO-USD 0% WR/10 trades, CRO-USD 0%/4, BP.L -$86/3).

**Design**:
```python
# New in entry_filters.py
def check_symbol_performance(
    symbol: str,
    portfolio: PortfolioSnapshot,
    config: TradingConfig,
) -> tuple[bool, str]:
    """Auto-blacklist symbols with poor rolling performance."""
    ab = config.auto_blacklist
    if not ab.enabled:
        return True, "OK"

    # Get recent trades for this symbol
    recent = [t for t in portfolio.trades[-ab.lookback_trades:]
              if t.symbol == symbol]

    if not recent:
        return True, "OK"

    # Check consecutive losses
    consecutive = 0
    for t in reversed(recent):
        if t.pnl < 0:
            consecutive += 1
        else:
            break

    if consecutive >= ab.consecutive_losses:
        # Check cooldown: if last loss was > cooldown_hours ago, allow retry
        last_loss_time = recent[-1].exit_time
        if last_loss_time:
            hours_since = (datetime.now() - last_loss_time).total_seconds() / 3600
            if hours_since < ab.cooldown_hours:
                return False, f"AUTO_BLACKLIST ({consecutive} consecutive losses, {hours_since:.0f}h/{ab.cooldown_hours}h cooldown)"

    # Check cumulative loss
    cum_pnl = sum(t.pnl for t in recent)
    if cum_pnl < ab.loss_threshold:
        return False, f"AUTO_BLACKLIST (cum loss ${cum_pnl:.0f} < ${ab.loss_threshold})"

    return True, "OK"
```

**Config**:
```yaml
auto_blacklist:
  enabled: true
  consecutive_losses: 4
  loss_threshold: -100.0
  lookback_trades: 20
  cooldown_hours: 168       # 1 week
```

**New dataclass**: `AutoBlacklistConfig` in dataclasses.py.

**Files**: entry_filters.py (~40 LOC), config.yaml, 4-file sync.

---

## Area 4: V4-CICD Hardening

**Current state**: 3 jobs in `.github/workflows/ci.yml` (ruff, mypy src/core/, pytest).

**Additions**:

### 4A. Pyright job
```yaml
typecheck-pyright:
  name: Type Check (pyright)
  runs-on: ubuntu-latest
  steps:
    - uses: actions/checkout@v4
    - uses: actions/setup-python@v5
      with:
        python-version: "3.11"
        cache: pip
    - run: pip install -e ".[dev,backtesting]"
    - run: pip install pyright
    - run: pyright src/
```

### 4B. Coverage report
```yaml
test:
  # ... existing steps ...
  - run: python -m pytest tests/ -q --tb=short -m "not slow" --cov=src --cov-report=xml --cov-fail-under=75
  - uses: actions/upload-artifact@v4
    with:
      name: coverage-report
      path: coverage.xml
```

### 4C. README badge
```markdown
[![CI](https://github.com/USER/REPO/actions/workflows/ci.yml/badge.svg)](https://github.com/USER/REPO/actions/workflows/ci.yml)
```

---

## Area 5: Test Coverage Push (78% → 85%+)

**New tests for new features**:
- `test_commission_filter.py`: 10-15 tests (thresholds, edge cases, per-asset-class)
- `test_auto_blacklist.py`: 10-15 tests (consecutive losses, cooldown, cumulative loss)
- `test_daily_entry_limit.py`: 8-10 tests (limit reached, per-portfolio override)
- `test_overnight_holding.py`: 10-12 tests (EOD skip conditions, protective close)
- Edge cases from performance analysis

**Target**: ~45-55 new tests. Combined with existing 3,368 → ~3,415-3,425.

---

## Execution Order

1. **Trailing stop tuning** (config change only, 15 min)
2. **UK stock exclusions** (config change only, 5 min)
3. **Commission-aware filter** (new feature + config + tests, 1-2h)
4. **Per-symbol auto-blacklist** (new feature + config + tests, 1-2h)
5. **Daily entry limit** (new feature + config + tests, 45 min)
6. **EOD overnight hold override** (exit_pipeline change + config + tests, 1-2h)
7. **CI/CD hardening** (workflow changes, 30 min)
8. **Test coverage push** (remaining tests, 1h)

**Total estimated effort**: ~6-8 hours (full day session).

---

## 4-File Sync Checklist

For EVERY config change, update:
1. `config.yaml` (source of truth)
2. `src/config/dataclasses.py` (dataclass defaults)
3. `src/config/loader.py` (.get() fallback defaults)
4. `src/core/trading_config.py` (frozen class + _from_raw_dict())

## Risk Assessment

| Change | Risk | Rollback |
|--------|------|----------|
| Trailing stop tuning | Low | Revert config values |
| EOD overnight override | Medium | Config flag `allow_overnight_international: false` |
| Commission filter | Low | Config flag `commission_threshold_pct: 0` (disabled) |
| Auto-blacklist | Low | Config flag `enabled: false` |
| Daily entry limit | Low | Remove per-portfolio override (null = no limit) |
| CI/CD | None | Pipeline is additive |
| Tests | None | Additive |
