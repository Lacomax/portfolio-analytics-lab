# Improvement Day Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Implement 7 performance and infrastructure improvements to address the -$1,378 loss root causes from the Feb 12-20 performance analysis, plus harden CI/CD and boost test coverage.

**Architecture:** Config-driven features with 4-file sync pattern (config.yaml + dataclasses.py + loader.py + trading_config.py). New entry filters are pure functions in `src/core/entry_filters.py` that auto-apply to both paper trader and IB Live via shared `can_enter_*()` dispatch. EOD override modifies `src/paper_trading/exit_pipeline.py`.

**Tech Stack:** Python 3.11, pytest, ruff, mypy, pyright, GitHub Actions

---

## Task 1: Trailing Stop Tier Tuning (config-only)

**Files:**
- Modify: `config.yaml:162-166`
- Modify: `src/config/dataclasses.py:348-351`
- Modify: `src/config/loader.py:907-916`
- Modify: `src/core/trading_config.py:81-84,838-841`

**Context:** Current tiers tighten at +1.5%/+3.0% with multipliers 1.0x/0.75x ATR. Performance data shows avg trailing winner = $6.32 vs avg stop loss = -$49.48. We relax tiers to let winners run longer.

**Step 1: Update config.yaml global tiered defaults**

Change lines 162-166 from:
```yaml
      tier1_profit_pct: 1.5   # At +1.5% profit, use tier1 multiplier
      tier1_multiplier: 1.0   # Tighter: 1.0x ATR instead of 1.5x
      tier2_profit_pct: 3.0   # At +3% profit, use tier2 multiplier
      tier2_multiplier: 0.75  # Even tighter: 0.75x ATR to protect gains
```
To:
```yaml
      tier1_profit_pct: 2.0   # Relaxed from 1.5 (perf analysis: winners cut too early at $6.32 avg)
      tier1_multiplier: 1.2   # Relaxed from 1.0 (allow more room)
      tier2_profit_pct: 4.0   # Relaxed from 3.0 (let winners run)
      tier2_multiplier: 0.85  # Relaxed from 0.75 (less aggressive tightening)
```

**Step 2: Update dataclass defaults in `src/config/dataclasses.py:348-351`**

Change:
```python
    tier1_profit_pct: float = 1.5
    tier1_multiplier: float = 1.0
    tier2_profit_pct: float = 3.0
    tier2_multiplier: float = 0.75
```
To:
```python
    tier1_profit_pct: float = 2.0
    tier1_multiplier: float = 1.2
    tier2_profit_pct: float = 4.0
    tier2_multiplier: float = 0.85
```

**Step 3: Update loader.py fallback defaults at lines 907-916**

The loader reads MAX portfolio tiered config. Update fallback values:
- Line 907: `tier1_profit_pct` default `2.0` (was already 2.0 for MAX crypto — verify)
- Line 908: `tier1_multiplier` default `1.0` → `1.2`
- Line 909: `tier2_profit_pct` default `4.0` (was already 4.0 for MAX crypto — verify)
- Line 910: `tier2_multiplier` default `0.75` → `0.85`
- Lines 913-916: same updates for stock tiered section

**Important:** loader.py lines 907-916 are for MAX portfolio tiered overrides (per-asset-class). The global tiered defaults are loaded elsewhere — search for `tiered_raw.get("tier1_profit_pct"` in loader.py and update ALL fallback defaults.

**Step 4: Update trading_config.py frozen class defaults at lines 81-84**

Change:
```python
    tier1_profit_pct: float = 1.5
    tier1_multiplier: float = 1.0
    tier2_profit_pct: float = 3.0
    tier2_multiplier: float = 0.75
```
To:
```python
    tier1_profit_pct: float = 2.0
    tier1_multiplier: float = 1.2
    tier2_profit_pct: float = 4.0
    tier2_multiplier: float = 0.85
```

Also update `_from_raw_dict()` fallbacks at lines 838-841:
```python
            tier1_profit_pct=tiered_raw.get("tier1_profit_pct", 2.0),
            tier1_multiplier=tiered_raw.get("tier1_multiplier", 1.2),
            tier2_profit_pct=tiered_raw.get("tier2_profit_pct", 4.0),
            tier2_multiplier=tiered_raw.get("tier2_multiplier", 0.85),
```

**Step 5: Also update MAX portfolio tiered config in config.yaml**

Lines 1256-1266 (MAX tiered section) — update stock tier values to match new globals:
```yaml
    stock:
      tier1_profit_pct: 2.0         # Match relaxed global
      tier1_multiplier: 1.2         # Match relaxed global
      tier2_profit_pct: 4.0         # Match relaxed global
      tier2_multiplier: 0.85        # Match relaxed global
```
MAX crypto tiered already has `tier1_profit_pct: 1.5` and `tier2_profit_pct: 4.0` — update tier1 to 2.0 and tier1_multiplier to 1.2.

**Step 6: Run tests**

Run: `pytest tests/ -q --tb=short`
Expected: All ~3,368 tests pass (no code logic changed, only config defaults)

**Step 7: Commit**

```bash
git add config.yaml src/config/dataclasses.py src/config/loader.py src/core/trading_config.py
git commit -m "perf: relax trailing stop tiers — tier1 1.5%→2.0%, tier2 3.0%→4.0%"
```

---

## Task 2: UK Stock Exclusions (config-only)

**Files:**
- Modify: `config.yaml:237-251`

**Context:** .L stocks have 43% WR and -$235 total in 90 trades. BP.L (-$86/3 trades), GSK.L (-$72/4), IAG.L (-$41/5), MKS.L (-$30/5), MRO.L (-$35/10) are the worst offenders.

**Step 1: Add underperforming UK stocks to excluded_symbols**

Add a new `stocks` key under `excluded_symbols` (after crypto list, around line 251):
```yaml
  # Poor performing UK stocks (perf analysis: 43% WR, -$235 total in 90 trades)
  stocks:
    - BP.L       # -$86 in 3 trades
    - GSK.L      # -$72 in 4 trades
    - IAG.L      # -$41 in 5 trades
    - MKS.L      # -$30 in 5 trades
    - MRO.L      # -$35 in 10 trades
```

**Step 2: Verify excluded_symbols loading**

Check that `config.excluded_symbols` (a frozenset) picks up the `stocks` key. Search in `src/config/loader.py` for how `excluded_symbols` is built — it likely does `quantum + crypto`. We need to add `+ stocks`.

Read `src/config/loader.py` and find the excluded_symbols building code. If it only merges `quantum` + `crypto`, add `stocks` to the merge.

**Step 3: Run tests**

Run: `pytest tests/ -q --tb=short`
Expected: All pass

**Step 4: Commit**

```bash
git add config.yaml src/config/loader.py
git commit -m "perf: exclude 5 underperforming UK stocks (BP.L, GSK.L, IAG.L, MKS.L, MRO.L)"
```

---

## Task 3: Commission-Aware Entry Filter

**Files:**
- Create: `tests/test_commission_filter.py`
- Modify: `src/core/entry_filters.py` (add `check_commission_viable`)
- Modify: `config.yaml` (add `commission_threshold_pct` under `positions`)
- Modify: `src/config/dataclasses.py` (add field to `PositionConfig`)
- Modify: `src/config/loader.py` (add fallback default)
- Modify: `src/core/trading_config.py` (add field + accessor)

**Context:** $1,170 in commissions vs $-234 gross P&L. Some small positions have round-trip commission > 1.5% of position value. Filter these out before entry.

**Step 1: Write failing tests**

Create `tests/test_commission_filter.py`:
```python
"""Tests for commission-aware entry filter."""

import pytest
from unittest.mock import MagicMock

from src.core.entry_filters import check_commission_viable


class TestCheckCommissionViable:
    """Test commission viability filter."""

    def _make_config(self, threshold_pct: float = 1.5) -> MagicMock:
        config = MagicMock()
        config.commission_threshold_pct = threshold_pct
        config.commissions = None  # Uses production defaults
        config.leveraged_etfs = frozenset()
        return config

    def test_allows_normal_stock_trade(self):
        """$1000 position in AAPL: commission ~$1 = 0.1% < 1.5%."""
        config = self._make_config()
        ok, reason = check_commission_viable(
            signal={"price": 200.0},
            position_value=1000.0,
            symbol="AAPL",
            config=config,
        )
        assert ok is True

    def test_blocks_tiny_position(self):
        """$50 position: $1 min commission = 2% > 1.5%."""
        config = self._make_config()
        ok, reason = check_commission_viable(
            signal={"price": 50.0},
            position_value=50.0,
            symbol="SMALL",
            config=config,
        )
        assert ok is False
        assert "COMMISSION_HIGH" in reason

    def test_zero_price_allows_entry(self):
        """Price=0 should not crash, just allow entry."""
        config = self._make_config()
        ok, _ = check_commission_viable(
            signal={"price": 0.0},
            position_value=1000.0,
            symbol="AAPL",
            config=config,
        )
        assert ok is True

    def test_zero_position_value_allows_entry(self):
        config = self._make_config()
        ok, _ = check_commission_viable(
            signal={"price": 100.0},
            position_value=0.0,
            symbol="AAPL",
            config=config,
        )
        assert ok is True

    def test_threshold_zero_disables_filter(self):
        """threshold=0 means disabled — always allows."""
        config = self._make_config(threshold_pct=0.0)
        ok, _ = check_commission_viable(
            signal={"price": 50.0},
            position_value=50.0,
            symbol="SMALL",
            config=config,
        )
        assert ok is True

    def test_crypto_commission(self):
        """BTC-USD $200 position: 0.14% * 2 = 0.28% < 1.5%."""
        config = self._make_config()
        ok, _ = check_commission_viable(
            signal={"price": 50000.0},
            position_value=200.0,
            symbol="BTC-USD",
            config=config,
        )
        assert ok is True

    def test_reason_includes_percentages(self):
        """Rejection reason should show actual vs threshold pct."""
        config = self._make_config(threshold_pct=0.5)
        ok, reason = check_commission_viable(
            signal={"price": 50.0},
            position_value=50.0,
            symbol="TINY",
            config=config,
        )
        assert ok is False
        assert ">" in reason

    def test_leveraged_etf(self):
        """SOXL $500 position: slightly wider spread, still OK."""
        config = self._make_config()
        config.leveraged_etfs = frozenset(["SOXL"])
        ok, _ = check_commission_viable(
            signal={"price": 25.0},
            position_value=500.0,
            symbol="SOXL",
            config=config,
        )
        assert ok is True

    def test_borderline_at_threshold(self):
        """Position where commission is exactly at threshold."""
        config = self._make_config(threshold_pct=100.0)  # Very high threshold
        ok, _ = check_commission_viable(
            signal={"price": 1.0},
            position_value=10.0,
            symbol="PENNY",
            config=config,
        )
        assert ok is True  # 100% threshold = effectively disabled

    def test_missing_price_key(self):
        """Signal without 'price' key defaults to 0 → allows entry."""
        config = self._make_config()
        ok, _ = check_commission_viable(
            signal={},
            position_value=1000.0,
            symbol="AAPL",
            config=config,
        )
        assert ok is True
```

**Step 2: Run tests to verify they fail**

Run: `pytest tests/test_commission_filter.py -v`
Expected: FAIL (ImportError — `check_commission_viable` doesn't exist yet)

**Step 3: Implement `check_commission_viable` in `src/core/entry_filters.py`**

Add after `check_sector_limit()` (around line 322), before the helpers section:

```python
def check_commission_viable(
    signal: dict[str, Any],
    position_value: float,
    symbol: str,
    config: TradingConfig,
) -> tuple[bool, str]:
    """Skip entry if round-trip commission exceeds threshold % of position value.

    This prevents entering trades where commission drag would eat most of
    the expected gain. Performance analysis showed $1,170 commission on
    $-234 gross P&L across 356 trades.

    Args:
        signal: Signal dict (needs 'price')
        position_value: Planned position value in USD
        symbol: Trading symbol
        config: TradingConfig with commission_threshold_pct

    Returns:
        (True, "OK") if commission is acceptable, (False, reason) if too high
    """
    threshold_pct = config.commission_threshold_pct
    if threshold_pct <= 0:
        return True, "OK"  # Disabled

    price = signal.get("price", 0)
    if price <= 0 or position_value <= 0:
        return True, "OK"  # Can't calculate, allow entry

    shares = position_value / price
    from src.core.commission import calculate_commission

    entry_comm = calculate_commission(
        shares, price, symbol, config.commissions, config.leveraged_etfs
    )
    roundtrip = entry_comm * 2  # Approximate exit commission ≈ entry

    threshold = threshold_pct / 100  # Stored as 1.5 = 1.5%
    comm_pct = roundtrip / position_value
    if comm_pct > threshold:
        return False, f"COMMISSION_HIGH ({comm_pct:.1%} > {threshold:.1%})"

    return True, "OK"
```

**Step 4: Add config field to PositionConfig in `src/config/dataclasses.py`**

Add to `PositionConfig` (after `min_position_value`):
```python
    commission_threshold_pct: float = 1.5  # Skip if round-trip > 1.5% of position value (0=disabled)
```

**Step 5: Add config.yaml field**

Under `positions:` section (after `min_position_value: 200`):
```yaml
  commission_threshold_pct: 1.5  # Skip entry if round-trip commission > 1.5% of position value (0=disabled)
```

**Step 6: Update `src/config/loader.py`**

Find where PositionConfig is built. Add:
```python
    commission_threshold_pct=pos_raw.get("commission_threshold_pct", 1.5),
```

**Step 7: Update `src/core/trading_config.py`**

Add `commission_threshold_pct` property to `TradingConfig`:
```python
    @property
    def commission_threshold_pct(self) -> float:
        return self.positions.commission_threshold_pct
```

Also update `_from_raw_dict()` where PositionConfig is created — add the field with fallback `1.5`.

**Step 8: Wire into `_common_entry_checks()` in entry_filters.py**

Add AFTER the position limits check (line ~470) and BEFORE `check_excluded`:
```python
    # Commission viability check
    if hasattr(config, 'commission_threshold_pct') and config.commission_threshold_pct > 0:
        # Estimate position value from snapshot equity and max_position_pct
        max_pct = config.positions.max_position_pct
        estimated_value = snapshot.equity * max_pct
        ok, reason = check_commission_viable(signal, estimated_value, symbol, config)
        if not ok:
            return EntryDecision(False, _fmt(label, reason))
```

**Step 9: Run tests**

Run: `pytest tests/test_commission_filter.py tests/test_entry_filters.py -v`
Expected: All pass

**Step 10: Commit**

```bash
git add -A --ignore-errors && git diff --cached --name-only
git commit -m "feat: commission-aware entry filter — skip trades where fees > 1.5% of position"
```

---

## Task 4: Per-Symbol Auto-Blacklist

**Files:**
- Create: `tests/test_auto_blacklist.py`
- Modify: `src/core/entry_filters.py` (add `check_symbol_performance`)
- Modify: `config.yaml` (add `auto_blacklist` section)
- Modify: `src/config/dataclasses.py` (add `AutoBlacklistConfig`)
- Modify: `src/config/loader.py` (load auto_blacklist)
- Modify: `src/core/trading_config.py` (add field + accessor)

**Context:** LEO-USD 0% WR in 10 trades = -$713. System doesn't learn from per-symbol failures.

**Step 1: Write failing tests**

Create `tests/test_auto_blacklist.py`:
```python
"""Tests for per-symbol auto-blacklist filter."""

from datetime import datetime, timedelta
from unittest.mock import MagicMock

from src.core.entry_filters import check_symbol_performance
from src.core.types import PortfolioSnapshot, Trade


def _make_trade(symbol: str, pnl: float, hours_ago: float = 1.0) -> Trade:
    """Create a Trade with the given P&L and exit time."""
    now = datetime.now()
    return Trade(
        symbol=symbol,
        direction="long",
        entry_price=100.0,
        exit_price=100.0 + pnl,
        shares=1.0,
        pnl=pnl,
        entry_time=now - timedelta(hours=hours_ago + 1),
        exit_time=now - timedelta(hours=hours_ago),
        exit_reason="TRAILING_STOP",
        portfolio="TEST",
        commission=1.0,
    )


def _make_config(
    enabled: bool = True,
    consecutive_losses: int = 4,
    loss_threshold: float = -100.0,
    lookback_trades: int = 20,
    cooldown_hours: float = 168.0,
) -> MagicMock:
    config = MagicMock()
    ab = MagicMock()
    ab.enabled = enabled
    ab.consecutive_losses = consecutive_losses
    ab.loss_threshold = loss_threshold
    ab.lookback_trades = lookback_trades
    ab.cooldown_hours = cooldown_hours
    config.auto_blacklist = ab
    return config


def _make_snapshot(trades: list[Trade]) -> PortfolioSnapshot:
    return PortfolioSnapshot(
        name="TEST",
        equity=10000.0,
        positions=[],
        trades=trades,
        open_symbols=[],
        num_positions=0,
        num_crypto=0,
        num_stocks=0,
        num_us_stocks=0,
        num_international=0,
        num_futures=0,
        num_forex=0,
        num_cfds=0,
    )


class TestCheckSymbolPerformance:
    def test_no_trades_allows_entry(self):
        config = _make_config()
        snapshot = _make_snapshot([])
        ok, _ = check_symbol_performance("AAPL", snapshot, config)
        assert ok is True

    def test_disabled_allows_entry(self):
        config = _make_config(enabled=False)
        trades = [_make_trade("AAPL", -50.0) for _ in range(5)]
        snapshot = _make_snapshot(trades)
        ok, _ = check_symbol_performance("AAPL", snapshot, config)
        assert ok is True

    def test_consecutive_losses_blocks(self):
        config = _make_config(consecutive_losses=4)
        trades = [_make_trade("AAPL", -10.0, hours_ago=i) for i in range(4)]
        snapshot = _make_snapshot(trades)
        ok, reason = check_symbol_performance("AAPL", snapshot, config)
        assert ok is False
        assert "AUTO_BLACKLIST" in reason
        assert "consecutive" in reason.lower()

    def test_win_breaks_consecutive_streak(self):
        config = _make_config(consecutive_losses=4)
        trades = [
            _make_trade("AAPL", -10.0, hours_ago=4),
            _make_trade("AAPL", -10.0, hours_ago=3),
            _make_trade("AAPL", 5.0, hours_ago=2),   # Win breaks streak
            _make_trade("AAPL", -10.0, hours_ago=1),
        ]
        snapshot = _make_snapshot(trades)
        ok, _ = check_symbol_performance("AAPL", snapshot, config)
        assert ok is True  # Only 1 consecutive loss, not 4

    def test_cumulative_loss_blocks(self):
        config = _make_config(loss_threshold=-100.0)
        trades = [_make_trade("AAPL", -30.0, hours_ago=i) for i in range(4)]
        # Cumulative: -120 < -100 threshold
        snapshot = _make_snapshot(trades)
        ok, reason = check_symbol_performance("AAPL", snapshot, config)
        assert ok is False
        assert "cum loss" in reason.lower()

    def test_different_symbol_not_affected(self):
        config = _make_config(consecutive_losses=4)
        trades = [_make_trade("AAPL", -10.0, hours_ago=i) for i in range(5)]
        snapshot = _make_snapshot(trades)
        ok, _ = check_symbol_performance("MSFT", snapshot, config)
        assert ok is True  # MSFT has no trades

    def test_cooldown_expiry_allows_retry(self):
        config = _make_config(consecutive_losses=4, cooldown_hours=1.0)
        # Losses from 2 hours ago (cooldown expired)
        trades = [_make_trade("AAPL", -10.0, hours_ago=2.0 + i) for i in range(4)]
        snapshot = _make_snapshot(trades)
        ok, _ = check_symbol_performance("AAPL", snapshot, config)
        assert ok is True  # Cooldown expired

    def test_cooldown_active_blocks(self):
        config = _make_config(consecutive_losses=4, cooldown_hours=24.0)
        # Losses from 1 hour ago (within 24h cooldown)
        trades = [_make_trade("AAPL", -10.0, hours_ago=1.0 + i * 0.1) for i in range(4)]
        snapshot = _make_snapshot(trades)
        ok, _ = check_symbol_performance("AAPL", snapshot, config)
        assert ok is False

    def test_lookback_window(self):
        config = _make_config(lookback_trades=5, loss_threshold=-100.0)
        # 10 trades total but only last 5 in lookback window
        old_trades = [_make_trade("AAPL", -30.0, hours_ago=100 + i) for i in range(5)]
        recent_trades = [_make_trade("AAPL", 5.0, hours_ago=i) for i in range(5)]
        snapshot = _make_snapshot(old_trades + recent_trades)
        ok, _ = check_symbol_performance("AAPL", snapshot, config)
        assert ok is True  # Only recent 5 trades in lookback, all winners

    def test_mixed_symbols_only_checks_target(self):
        config = _make_config(consecutive_losses=3)
        trades = [
            _make_trade("AAPL", -10.0, hours_ago=3),
            _make_trade("MSFT", -10.0, hours_ago=2),  # Different symbol
            _make_trade("AAPL", -10.0, hours_ago=1),
        ]
        snapshot = _make_snapshot(trades)
        ok, _ = check_symbol_performance("AAPL", snapshot, config)
        assert ok is True  # Only 2 consecutive AAPL losses, not 3
```

**Step 2: Run tests to verify they fail**

Run: `pytest tests/test_auto_blacklist.py -v`
Expected: FAIL (ImportError)

**Step 3: Add `AutoBlacklistConfig` dataclass to `src/config/dataclasses.py`**

Add after `PositionConfig`:
```python
@dataclass
class AutoBlacklistConfig:
    """Auto-blacklist symbols with poor rolling performance."""

    enabled: bool = True
    consecutive_losses: int = 4
    loss_threshold: float = -100.0
    lookback_trades: int = 20
    cooldown_hours: float = 168.0  # 1 week
```

**Step 4: Add `auto_blacklist` section to `config.yaml`**

Add after `excluded_symbols` section (after line ~251):
```yaml
# =============================================================================
# AUTO-BLACKLIST (Per-Symbol Rolling Performance Filter)
# =============================================================================
auto_blacklist:
  enabled: true
  consecutive_losses: 4       # Block after 4 consecutive losses on same symbol
  loss_threshold: -100.0      # Block if cumulative loss > $100 on symbol in lookback
  lookback_trades: 20          # Only look at last 20 trades per symbol
  cooldown_hours: 168          # Block for 1 week (168h), then retry
```

**Step 5: Implement `check_symbol_performance` in `src/core/entry_filters.py`**

Add after `check_commission_viable`:
```python
def check_symbol_performance(
    symbol: str,
    portfolio: PortfolioSnapshot,
    config: TradingConfig,
) -> tuple[bool, str]:
    """Auto-blacklist symbols with poor rolling performance.

    Checks:
    1. Consecutive losses >= threshold → block (with cooldown expiry)
    2. Cumulative P&L < loss_threshold → block

    Args:
        symbol: Symbol to check
        portfolio: Portfolio with trade history
        config: TradingConfig with auto_blacklist settings

    Returns:
        (True, "OK") if symbol is allowed, (False, reason) if blacklisted
    """
    ab = config.auto_blacklist
    if not ab.enabled:
        return True, "OK"

    # Get recent trades for this symbol within lookback window
    recent = [
        t for t in portfolio.trades[-ab.lookback_trades:]
        if t.symbol == symbol
    ]
    if not recent:
        return True, "OK"

    # Check consecutive losses (from most recent backward)
    consecutive = 0
    for t in reversed(recent):
        if t.pnl < 0:
            consecutive += 1
        else:
            break

    if consecutive >= ab.consecutive_losses:
        # Check cooldown: if last loss was > cooldown_hours ago, allow retry
        last_trade = recent[-1]
        if last_trade.exit_time:
            from datetime import datetime

            hours_since = (
                datetime.now() - last_trade.exit_time
            ).total_seconds() / 3600
            if hours_since < ab.cooldown_hours:
                return False, (
                    f"AUTO_BLACKLIST ({consecutive} consecutive losses, "
                    f"{hours_since:.0f}h/{ab.cooldown_hours:.0f}h cooldown)"
                )

    # Check cumulative loss
    cum_pnl = sum(t.pnl for t in recent)
    if cum_pnl < ab.loss_threshold:
        return False, f"AUTO_BLACKLIST (cum loss ${cum_pnl:.0f} < ${ab.loss_threshold:.0f})"

    return True, "OK"
```

**Step 6: Wire into `_common_entry_checks()` in entry_filters.py**

Add AFTER commission check, BEFORE `check_excluded`:
```python
    # Per-symbol auto-blacklist check
    if hasattr(config, 'auto_blacklist') and config.auto_blacklist.enabled:
        ok, reason = check_symbol_performance(symbol, snapshot, config)
        if not ok:
            return EntryDecision(False, _fmt(label, reason))
```

**Step 7: Add loader and trading_config support**

In `src/config/loader.py`: Build `AutoBlacklistConfig` from raw YAML.
In `src/core/trading_config.py`: Add `auto_blacklist: AutoBlacklistConfig` field + `_from_raw_dict()` builder.

**Step 8: Run tests**

Run: `pytest tests/test_auto_blacklist.py tests/test_entry_filters.py -v`
Expected: All pass

**Step 9: Commit**

```bash
git add -A --ignore-errors && git diff --cached --name-only
git commit -m "feat: per-symbol auto-blacklist — block after 4 consecutive losses or -$100 cum loss"
```

---

## Task 5: Daily Entry Limit per Portfolio

**Files:**
- Create: `tests/test_daily_entry_limit.py`
- Modify: `src/core/entry_filters.py` (add `check_daily_entry_limit`)
- Modify: `config.yaml` (add `max_entries_per_day` to portfolio overrides)
- Modify: `src/config/dataclasses.py` (add field to `PortfolioExitOverrides`)
- Modify: `src/config/loader.py` (load new field)
- Modify: `src/core/trading_config.py` (add accessor)

**Context:** SMART (97 trades/9 days = 11/day) and CARVER (102/9 = 11/day) commission drag: $279/$292. Capping at 6 entries/day halves commission.

**Step 1: Write failing tests**

Create `tests/test_daily_entry_limit.py`:
```python
"""Tests for daily entry limit per portfolio."""

from datetime import datetime, timedelta
from unittest.mock import MagicMock

from src.core.entry_filters import check_daily_entry_limit
from src.core.types import PortfolioSnapshot, Position, Trade


def _make_config(max_entries: int | None = 6) -> MagicMock:
    config = MagicMock()
    config.get_max_entries_per_day.return_value = max_entries
    return config


def _make_trade_today(symbol: str = "AAPL") -> Trade:
    now = datetime.now()
    return Trade(
        symbol=symbol,
        direction="long",
        entry_price=100.0,
        exit_price=105.0,
        shares=10.0,
        pnl=50.0,
        entry_time=now - timedelta(hours=1),
        exit_time=now,
        exit_reason="TRAILING_STOP",
        portfolio="TEST",
        commission=1.0,
    )


def _make_position_today(symbol: str = "MSFT") -> Position:
    now = datetime.now()
    return Position(
        symbol=symbol,
        direction="long",
        entry_price=300.0,
        current_price=310.0,
        shares=5.0,
        entry_time=now - timedelta(hours=2),
        stop_loss=290.0,
        target=330.0,
        trailing_stop=295.0,
        atr=5.0,
        portfolio="TEST",
    )


def _make_snapshot(
    trades: list[Trade] | None = None,
    positions: list[Position] | None = None,
) -> PortfolioSnapshot:
    t = trades or []
    p = positions or []
    return PortfolioSnapshot(
        name="TEST",
        equity=10000.0,
        positions=p,
        trades=t,
        open_symbols=[pos.symbol for pos in p],
        num_positions=len(p),
        num_crypto=0,
        num_stocks=0,
        num_us_stocks=0,
        num_international=0,
        num_futures=0,
        num_forex=0,
        num_cfds=0,
    )


class TestCheckDailyEntryLimit:
    def test_no_limit_allows_entry(self):
        config = _make_config(max_entries=None)
        snapshot = _make_snapshot()
        ok, _ = check_daily_entry_limit(snapshot, config, "SMART")
        assert ok is True

    def test_under_limit_allows_entry(self):
        config = _make_config(max_entries=6)
        trades = [_make_trade_today(f"SYM{i}") for i in range(3)]
        snapshot = _make_snapshot(trades=trades)
        ok, _ = check_daily_entry_limit(snapshot, config, "SMART")
        assert ok is True

    def test_at_limit_blocks_entry(self):
        config = _make_config(max_entries=6)
        trades = [_make_trade_today(f"SYM{i}") for i in range(6)]
        snapshot = _make_snapshot(trades=trades)
        ok, reason = check_daily_entry_limit(snapshot, config, "SMART")
        assert ok is False
        assert "DAILY_LIMIT" in reason

    def test_counts_open_positions_entered_today(self):
        config = _make_config(max_entries=6)
        trades = [_make_trade_today(f"SYM{i}") for i in range(4)]
        positions = [_make_position_today("POS1"), _make_position_today("POS2")]
        snapshot = _make_snapshot(trades=trades, positions=positions)
        ok, reason = check_daily_entry_limit(snapshot, config, "SMART")
        assert ok is False  # 4 trades + 2 positions = 6 >= limit

    def test_yesterday_trades_not_counted(self):
        config = _make_config(max_entries=6)
        yesterday = datetime.now() - timedelta(days=1)
        trades = []
        for i in range(10):
            t = _make_trade_today(f"SYM{i}")
            t.entry_time = yesterday
            trades.append(t)
        snapshot = _make_snapshot(trades=trades)
        ok, _ = check_daily_entry_limit(snapshot, config, "SMART")
        assert ok is True  # All trades are from yesterday

    def test_reason_shows_count(self):
        config = _make_config(max_entries=3)
        trades = [_make_trade_today(f"SYM{i}") for i in range(5)]
        snapshot = _make_snapshot(trades=trades)
        ok, reason = check_daily_entry_limit(snapshot, config, "SMART")
        assert "5/3" in reason
```

**Step 2: Run tests to verify they fail**

Run: `pytest tests/test_daily_entry_limit.py -v`
Expected: FAIL (ImportError)

**Step 3: Implement `check_daily_entry_limit`**

Add to `src/core/entry_filters.py`:
```python
def check_daily_entry_limit(
    portfolio: PortfolioSnapshot,
    config: TradingConfig,
    portfolio_name: str,
) -> tuple[bool, str]:
    """Block entries if portfolio exceeded daily limit.

    Counts both closed trades entered today AND open positions entered today.

    Args:
        portfolio: Portfolio with trades and positions
        config: TradingConfig with per-portfolio max_entries_per_day
        portfolio_name: Portfolio name for per-portfolio lookup

    Returns:
        (True, "OK") if under limit, (False, reason) if at/over limit
    """
    from datetime import datetime

    limit = config.get_max_entries_per_day(portfolio_name)
    if limit is None:
        return True, "OK"

    today = datetime.now().date()
    today_entries = sum(
        1 for t in portfolio.trades
        if t.entry_time and t.entry_time.date() == today
    )
    today_entries += sum(
        1 for p in portfolio.positions
        if p.entry_time and p.entry_time.date() == today
    )

    if today_entries >= limit:
        return False, f"DAILY_LIMIT ({today_entries}/{limit})"
    return True, "OK"
```

**Step 4: Add `max_entries_per_day` to `PortfolioExitOverrides`**

In `src/config/dataclasses.py`, add to `PortfolioExitOverrides`:
```python
    max_entries_per_day: int | None = None  # None = no limit
```

**Step 5: Add config values for SMART and CARVER**

In `config.yaml` under `portfolio_exit_overrides`:
```yaml
  smart:
    # ... existing fields ...
    max_entries_per_day: 6          # Perf analysis: was 11/day, $279 commission drag
  carver:
    # ... existing fields ...
    max_entries_per_day: 6          # Perf analysis: was 11/day, $292 commission drag
```

**Step 6: Add accessor to `TradingConfig`**

In `src/core/trading_config.py`:
```python
    def get_max_entries_per_day(self, portfolio_name: str = "") -> int | None:
        """Get max entries per day for portfolio. None = no limit."""
        if portfolio_name:
            overrides = self.portfolio_exit_overrides.get(portfolio_name.lower())
            if overrides and overrides.max_entries_per_day is not None:
                return overrides.max_entries_per_day
        return None  # No global default — only per-portfolio
```

**Step 7: Update loader.py**

Find where `PortfolioExitOverrides` are built and add:
```python
    max_entries_per_day=pf_raw.get("max_entries_per_day"),
```

**Step 8: Wire into `_common_entry_checks()`**

Add AFTER auto-blacklist check, BEFORE `check_excluded`:
```python
    # Daily entry limit check
    ok, reason = check_daily_entry_limit(snapshot, config, label or "")
    if not ok:
        return EntryDecision(False, _fmt(label, reason))
```

**Note on label:** The portfolio label passed varies — `can_enter_conservative` passes `""`, `can_enter_hybrid` passes `"HYBRID"`, `can_enter_max` passes `"MAX"`. The `_common_entry_checks` receives the label. We need the portfolio NAME (e.g., "SMART"), not the label. We must add `portfolio_name` parameter to `_common_entry_checks` (or infer from label). **The safest approach: add `portfolio_name: str = ""` parameter to `_common_entry_checks`** and pass it from each `can_enter_*()` function.

**Step 9: Run all tests**

Run: `pytest tests/test_daily_entry_limit.py tests/test_entry_filters.py -v`
Expected: All pass

**Step 10: Commit**

```bash
git add -A --ignore-errors && git diff --cached --name-only
git commit -m "feat: daily entry limit per portfolio — SMART/CARVER capped at 6/day"
```

---

## Task 6: EOD Overnight Hold Override

**Files:**
- Create: `tests/test_overnight_holding.py`
- Modify: `src/paper_trading/exit_pipeline.py:417-443`
- Modify: `config.yaml` (add fields to `overnight_holding.stocks`)
- Modify: `src/config/dataclasses.py` (add OvernightHoldingConfig if needed)
- Modify: `src/config/loader.py` (if needed)

**Context:** 200 forced exits (56%), UK -$184, Japan -$241. The EOD check at exit_pipeline.py:422 is mandatory and ignores `overnight_holding.enabled`. We add a conditional skip.

**Step 1: Write failing tests**

Create `tests/test_overnight_holding.py` with tests for:
- `_should_hold_overnight()` returns True when all conditions met (Mon-Thu, low loss, low VIX)
- Returns False on Friday
- Returns False when loss > 2%
- Returns False when VIX > 30
- Returns False when disabled
- Returns False for crypto/futures/forex
- EOD close is skipped when `_should_hold_overnight()` returns True

**Step 2: Implement `_should_hold_overnight` method in `ExitPipeline`**

In `src/paper_trading/exit_pipeline.py`, add method before `update_position`:
```python
    def _should_hold_overnight(
        self, symbol: str, position: Position, current_vix: float = 20.0
    ) -> bool:
        """Check if position should hold overnight instead of EOD close.

        All conditions must be true:
        1. overnight_holding.enabled = true
        2. overnight_holding.stocks.allow_overnight_international = true
        3. Day is Mon-Thu (hold_monday through hold_thursday)
        4. Position P&L > protective_close_loss_pct (default -2%)
        5. VIX < protective_close_vix (default 30)
        """
        oh_cfg = self._cfg._raw.get("overnight_holding", {})
        if not oh_cfg.get("enabled", False):
            return False

        stocks_cfg = oh_cfg.get("stocks", {})
        if not stocks_cfg.get("allow_overnight_international", False):
            return False

        # Check day of week (0=Mon, 4=Fri)
        from datetime import datetime
        weekday = datetime.now().weekday()
        day_keys = ["hold_monday", "hold_tuesday", "hold_wednesday", "hold_thursday", "hold_friday"]
        if weekday > 4 or not stocks_cfg.get(day_keys[weekday], False):
            return False

        # Protective close: loss too large
        loss_threshold = stocks_cfg.get("protective_close_loss_pct", -2.0)
        if position.entry_price > 0:
            pnl_pct = ((position.current_price - position.entry_price)
                       / position.entry_price * 100)
            if position.direction == "short":
                pnl_pct = -pnl_pct
            if pnl_pct < loss_threshold:
                return False

        # Protective close: VIX too high
        vix_threshold = stocks_cfg.get("protective_close_vix", 30.0)
        if current_vix > vix_threshold:
            return False

        return True
```

**Step 3: Modify `update_position()` EOD check (lines 422-431)**

Wrap the existing EOD check with the overnight hold condition:
```python
        if not is_crypto(symbol) and not is_futures(symbol) and not is_forex(symbol):
            # Check if we should hold overnight instead of EOD close
            should_hold = self._should_hold_overnight(
                symbol, position, current_vix=self._get_current_vix()
            )

            if not should_hold:
                try:
                    eod_minutes = self._cfg.market_hours.eod_close_minutes
                    should_close, eod_reason = self.calendar.should_close_for_eod(
                        symbol, minutes_before_close=eod_minutes
                    )
                    if should_close:
                        return f"EOD_CLOSE ({eod_reason})", price
                except Exception as e:
                    self._logger.warning(f"EOD check error for {symbol}: {e}")

            # Friday close is ALWAYS checked (never hold over weekend)
            try:
                oh_cfg = self._cfg._raw.get("overnight_holding", {})
                # ... (existing Friday close logic unchanged)
```

**Step 4: Add VIX getter helper**

The ExitPipeline needs access to current VIX. Check if `self._current_vix_getter` exists (from CRIT-4 fix in v3.77.0). If it does, use it. Otherwise add a simple fallback:
```python
    def _get_current_vix(self) -> float:
        """Get current VIX level for overnight hold decision."""
        if hasattr(self, '_current_vix_getter') and self._current_vix_getter:
            try:
                return self._current_vix_getter()
            except Exception:
                pass
        return 20.0  # Safe default
```

**Step 5: Add config.yaml fields**

Under `overnight_holding.stocks` (after line 1083):
```yaml
    allow_overnight_international: true   # Skip EOD close for Mon-Thu (let intl stocks run overnight)
    protective_close_loss_pct: -2.0       # Force close if unrealized loss > 2%
    protective_close_vix: 30              # Force close if VIX > 30
```

**Step 6: Run tests**

Run: `pytest tests/test_overnight_holding.py tests/test_exit_pipeline.py -v`
Expected: All pass

**Step 7: Commit**

```bash
git add -A --ignore-errors && git diff --cached --name-only
git commit -m "feat: EOD overnight hold override — skip same-day close for Mon-Thu international stocks"
```

---

## Task 7: CI/CD Hardening

**Files:**
- Modify: `.github/workflows/ci.yml`

**Context:** Current CI has 3 jobs (ruff, mypy src/core/, pytest). Add pyright, coverage, badge.

**Step 1: Add pyright job**

Add after `typecheck` job:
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

**Step 2: Add coverage to test job**

Modify the test job's pytest command:
```yaml
      - run: pip install pytest-cov
      - run: python -m pytest tests/ -q --tb=short -m "not slow" --cov=src --cov-report=xml --cov-fail-under=75
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: coverage-report
          path: coverage.xml
```

**Step 3: Run tests locally to verify nothing breaks**

Run: `pytest tests/ -q --tb=short`
Expected: All pass

**Step 4: Commit**

```bash
git add .github/workflows/ci.yml
git commit -m "ci: add pyright type checking + coverage reporting with 75% threshold"
```

---

## Task 8: Final Test Suite Run + Commit

**Step 1: Run full test suite**

Run: `pytest -m "" -q --tb=short`
Expected: All ~3,400+ tests pass (original 3,368 + new tests)

**Step 2: Run type checkers**

Run: `python -m ruff check src/` and `python -m ruff format --check src/`
Expected: 0 errors

**Step 3: Update docs**

- Add entry to `docs/CHANGELOG.md` for v3.78.0
- Update `ROADMAP.md` if needed
- Update `TODO.md` done section

**Step 4: Final commit**

```bash
git add -A --ignore-errors && git diff --cached --name-only
git commit -m "feat: v3.78.0 — improvement day: 6 performance fixes + CI/CD + 50+ tests"
```

---

## Dependency Graph

```
Task 1 (trailing stop)     ─── independent ───┐
Task 2 (UK exclusions)     ─── independent ───┤
Task 3 (commission filter) ─── independent ───┤──→ Task 8 (final run)
Task 4 (auto-blacklist)    ─── independent ───┤
Task 5 (daily limit)       ─── independent ───┤
Task 6 (EOD override)      ─── independent ───┤
Task 7 (CI/CD)             ─── independent ───┘
```

All 7 tasks are independent — can be parallelized with subagents or done sequentially.

---

## 4-File Sync Checklist (for Tasks 1, 3, 4, 5)

For EVERY config change:
- [ ] `config.yaml` — source of truth
- [ ] `src/config/dataclasses.py` — dataclass field defaults
- [ ] `src/config/loader.py` — `.get()` fallback defaults
- [ ] `src/core/trading_config.py` — frozen class defaults + `_from_raw_dict()`

## Risk Rollback

| Task | Rollback |
|------|----------|
| 1. Trailing stop | Revert 4 values in config.yaml |
| 2. UK exclusions | Remove from excluded_symbols |
| 3. Commission filter | Set `commission_threshold_pct: 0` |
| 4. Auto-blacklist | Set `auto_blacklist.enabled: false` |
| 5. Daily limit | Remove `max_entries_per_day` from overrides |
| 6. EOD override | Set `allow_overnight_international: false` |
| 7. CI/CD | Revert ci.yml |
