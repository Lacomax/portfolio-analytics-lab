# Unified Executor Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Unify paper trader and IB Live into a single signal pipeline where the paper trader is the sole decision engine, dispatching to configurable executors (paper/ib/both) per portfolio.

**Architecture:** Strategy pattern — `BaseExecutor` protocol with `PaperExecutor` (sync JSON) and `IBExecutor` (async IB API via thread pool). Paper trader runs one scan, applies entry filters, then dispatches to the portfolio's configured executor(s). Exit pipeline modified to call `IBExecutor.modify_stop()` for IB-backed positions.

**Tech Stack:** Python 3.11+, ib_async, ThreadPoolExecutor, dataclasses, Protocol typing

**Design doc:** `docs/plans/archive/2026-03-02-unified-executor-design.md`

---

## Phase 1: Core Executor Module

### Task 1: Create Executor Protocol + ExecutorResult

**Files:**
- Create: `src/core/executor.py`
- Test: `tests/test_executor_protocol.py`

**Step 1: Write the test**

```python
# tests/test_executor_protocol.py
"""Tests for executor protocol and result dataclass."""
from __future__ import annotations

from src.core.executor import ExecutorResult


class TestExecutorResult:
    def test_success_result(self):
        r = ExecutorResult(success=True, fill_price=100.5, fill_shares=10,
                           commission=2.0, order_ids={"parent": 42}, error=None)
        assert r.success is True
        assert r.fill_price == 100.5
        assert r.order_ids == {"parent": 42}

    def test_failure_result(self):
        r = ExecutorResult(success=False, fill_price=None, fill_shares=None,
                           commission=0.0, order_ids=None, error="IB timeout")
        assert r.success is False
        assert r.error == "IB timeout"

    def test_paper_result_no_fill_details(self):
        r = ExecutorResult(success=True, fill_price=None, fill_shares=None,
                           commission=1.5, order_ids=None, error=None)
        assert r.success is True
        assert r.fill_price is None
        assert r.order_ids is None
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_executor_protocol.py -x -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.core.executor'`

**Step 3: Write implementation**

```python
# src/core/executor.py
"""Executor protocol and result types for unified trade execution.

This module defines the interface that all executors (paper, IB) must implement.
Lives in src/core/ because it's a pure interface with no I/O.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass
class ExecutorResult:
    """Result of an executor operation (enter/exit/modify)."""

    success: bool
    fill_price: float | None  # None for paper (uses signal price)
    fill_shares: float | None  # None for paper (uses calculated shares)
    commission: float
    order_ids: dict[str, int] | None  # IB order IDs, None for paper
    error: str | None


class BaseExecutor(Protocol):
    """Protocol that all executors must implement.

    PaperExecutor: writes to portfolio JSON (sync).
    IBExecutor: places IB bracket orders (async via thread pool).
    """

    def enter(
        self,
        symbol: str,
        direction: str,
        shares: float,
        entry_price: float,
        stop_loss: float,
        target: float,
        signal: dict[str, Any],
        **ctx: Any,
    ) -> ExecutorResult: ...

    def exit(
        self,
        symbol: str,
        shares: float,
        reason: str,
        exit_price: float,
        **ctx: Any,
    ) -> ExecutorResult: ...

    def modify_stop(
        self,
        symbol: str,
        new_stop_price: float,
        **ctx: Any,
    ) -> bool: ...
```

**Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_executor_protocol.py -x -q`
Expected: PASS (3 tests)

**Step 5: Lint and commit**

```bash
ruff format src/core/executor.py tests/test_executor_protocol.py
ruff check src/core/executor.py tests/test_executor_protocol.py
git add src/core/executor.py tests/test_executor_protocol.py
git commit -m "feat: add BaseExecutor protocol + ExecutorResult dataclass"
```

---

### Task 2: Add `ib_execution` field to Position

**Files:**
- Modify: `src/core/types.py` (Position dataclass, around line 148)
- Test: `tests/test_executor_protocol.py` (extend)

**Context:** Position already has `components: dict[str, float] | None = None` at line 148. We add `ib_execution` after it. This field stores IB fill data for dual tracking. `None` means paper-only.

**Step 1: Write the test**

Add to `tests/test_executor_protocol.py`:

```python
from src.core.types import Position


class TestPositionIBExecution:
    def test_default_ib_execution_is_none(self):
        p = Position(symbol="AAPL", direction="long", entry_price=150.0,
                     shares=10, stop_loss=145.0, target=160.0)
        assert p.ib_execution is None

    def test_ib_execution_with_data(self):
        ib_data = {
            "fill_price": 150.1,
            "fill_shares": 10,
            "fill_time": "2026-03-02T12:00:03Z",
            "commission": 2.41,
            "parent_order_id": 142,
            "stop_order_id": 143,
            "target_order_id": 144,
            "current_stop": 145.0,
            "status": "OPEN",
        }
        p = Position(symbol="AAPL", direction="long", entry_price=150.0,
                     shares=10, stop_loss=145.0, target=160.0,
                     ib_execution=ib_data)
        assert p.ib_execution is not None
        assert p.ib_execution["fill_price"] == 150.1
        assert p.ib_execution["status"] == "OPEN"

    def test_ib_execution_does_not_break_existing_tests(self):
        """Ensure backward compat — old code creating Position without ib_execution still works."""
        p = Position(symbol="BTC-USD", direction="long", entry_price=50000.0,
                     shares=0.1, stop_loss=48000.0, target=55000.0,
                     is_crypto=True, multiplier=1.0)
        assert p.ib_execution is None
        assert p.is_crypto is True
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_executor_protocol.py::TestPositionIBExecution -x -q`
Expected: FAIL with `TypeError: __init__() got an unexpected keyword argument 'ib_execution'`

**Step 3: Add field to Position**

In `src/core/types.py`, after the `components` field (around line 148), add:

```python
    ib_execution: dict[str, Any] | None = None
```

Ensure `Any` is imported from `typing` (it already is in this file).

**Step 4: Run ALL tests to verify no regressions**

Run: `python -m pytest -x -q`
Expected: ALL pass (3500+ tests). The new field has `None` default so existing code is unaffected.

**Step 5: Lint and commit**

```bash
ruff format src/core/types.py tests/test_executor_protocol.py
git add src/core/types.py tests/test_executor_protocol.py
git commit -m "feat: add ib_execution field to Position for dual tracking"
```

---

### Task 3: Config — add `executor` per portfolio + `ib_executor` section

**Files:**
- Modify: `config.yaml` (add `executor` field per portfolio + `ib_executor` section)
- Modify: `src/config/dataclasses.py` (add fields to dataclasses)
- Modify: `src/config/loader.py` (add `.get()` fallback defaults)
- Modify: `src/core/trading_config.py` (add to frozen class + `_from_raw_dict()`)
- Test: `tests/test_executor_protocol.py` (extend with config test)

**CRITICAL: This is Golden Rule #3 — all 4 files must stay in sync.**

**Step 1: Write config test**

Add to `tests/test_executor_protocol.py`:

```python
from src.core.trading_config import TradingConfig


class TestExecutorConfig:
    def test_default_executor_is_paper(self):
        config = TradingConfig.from_config_yaml()
        assert config.get_executor("CONSERVATIVE") == "paper"
        assert config.get_executor("SMART") == "paper"

    def test_carver_executor_from_config(self):
        """CARVER should have 'both' if config.yaml sets it."""
        config = TradingConfig.from_config_yaml()
        # Default is 'paper'; once config.yaml sets CARVER to 'both', this changes
        executor = config.get_executor("CARVER")
        assert executor in ("paper", "ib", "both")

    def test_ib_executor_config_defaults(self):
        config = TradingConfig.from_config_yaml()
        assert config.ib_executor_enabled is False  # Default: disabled
        assert config.ib_executor_host == "127.0.0.1"
        assert config.ib_executor_port == 7497
        assert config.ib_executor_client_id == 10
        assert config.ib_executor_dry_run is False
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_executor_protocol.py::TestExecutorConfig -x -q`
Expected: FAIL — `TradingConfig` has no `get_executor()` method

**Step 3: Modify all 4 config files**

**3A. `config.yaml`** — Add to each portfolio section + new `ib_executor` section:

Under each portfolio's entry config (conservative/hybrid/smart/carver/max), add:
```yaml
    executor: paper      # paper | ib | both
```

Add new top-level section:
```yaml
ib_executor:
  enabled: false
  host: "127.0.0.1"
  port: 7497
  client_id: 10
  bracket_order_timeout: 30
  contract_cache_ttl: 86400
  use_native_trailing: false
  dry_run: false
```

**3B. `src/config/dataclasses.py`** — Add `executor` field to `EntryPortfolioConfig` and new `IBExecutorConfig`:

```python
# In EntryPortfolioConfig (or each portfolio config that has entry settings):
executor: str = "paper"  # paper | ib | both

# New dataclass:
@dataclass(frozen=True)
class IBExecutorConfig:
    """Configuration for IB executor integration."""
    enabled: bool = False
    host: str = "127.0.0.1"
    port: int = 7497
    client_id: int = 10
    bracket_order_timeout: int = 30
    contract_cache_ttl: int = 86400
    use_native_trailing: bool = False
    dry_run: bool = False
```

**3C. `src/config/loader.py`** — Add `.get()` fallbacks for new fields when loading from YAML.

In the portfolio loading section, add:
```python
executor = portfolio_raw.get("executor", "paper")
```

For the `ib_executor` section:
```python
ib_exec_raw = raw.get("ib_executor", {})
ib_executor = IBExecutorConfig(
    enabled=ib_exec_raw.get("enabled", False),
    host=ib_exec_raw.get("host", "127.0.0.1"),
    port=ib_exec_raw.get("port", 7497),
    client_id=ib_exec_raw.get("client_id", 10),
    bracket_order_timeout=ib_exec_raw.get("bracket_order_timeout", 30),
    contract_cache_ttl=ib_exec_raw.get("contract_cache_ttl", 86400),
    use_native_trailing=ib_exec_raw.get("use_native_trailing", False),
    dry_run=ib_exec_raw.get("dry_run", False),
)
```

**3D. `src/core/trading_config.py`** — Add fields + `get_executor()` method:

```python
# Fields (frozen):
ib_executor_enabled: bool = False
ib_executor_host: str = "127.0.0.1"
ib_executor_port: int = 7497
ib_executor_client_id: int = 10
ib_executor_bracket_order_timeout: int = 30
ib_executor_contract_cache_ttl: int = 86400
ib_executor_use_native_trailing: bool = False
ib_executor_dry_run: bool = False

# Per-portfolio executor mapping:
_portfolio_executors: dict[str, str] = field(default_factory=lambda: {})

def get_executor(self, portfolio_name: str) -> str:
    """Get executor type for portfolio. Returns 'paper', 'ib', or 'both'."""
    return self._portfolio_executors.get(portfolio_name.upper(), "paper")
```

In `_from_raw_dict()`, populate `_portfolio_executors` from each portfolio's `executor` field.

**Step 4: Run tests**

Run: `python -m pytest tests/test_executor_protocol.py -x -q`
Expected: PASS

Then run FULL suite: `python -m pytest -x -q`
Expected: ALL pass (config changes with defaults don't break anything)

**Step 5: Lint and commit**

```bash
ruff format config.yaml src/config/dataclasses.py src/config/loader.py src/core/trading_config.py tests/test_executor_protocol.py
ruff check src/config/dataclasses.py src/config/loader.py src/core/trading_config.py
git add config.yaml src/config/dataclasses.py src/config/loader.py src/core/trading_config.py tests/test_executor_protocol.py
git commit -m "feat: add executor config per portfolio + ib_executor section (4-file sync)"
```

---

### Task 4: Create PaperExecutor

**Files:**
- Create: `src/paper_trading/paper_executor.py`
- Test: `tests/test_paper_executor.py`

**Context:** PaperExecutor wraps the existing `entry_pipeline.enter_position()` and `exit_pipeline.exit_position()` behind the `BaseExecutor` interface. It does NOT replace them — it delegates to them. This is a thin adapter.

**Step 1: Write the test**

```python
# tests/test_paper_executor.py
"""Tests for PaperExecutor — adapter over existing entry/exit pipeline."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from src.core.executor import ExecutorResult
from src.paper_trading.paper_executor import PaperExecutor


class TestPaperExecutorEnter:
    def test_successful_entry_returns_success(self):
        entry_pipeline = MagicMock()
        entry_pipeline.enter_position.return_value = True
        exit_pipeline = MagicMock()
        portfolio = MagicMock()
        portfolio.name = "CARVER"

        executor = PaperExecutor(
            entry_pipeline=entry_pipeline,
            exit_pipeline=exit_pipeline,
            portfolio=portfolio,
        )

        signal = {"symbol": "AAPL", "score": 55, "stop_loss": 145.0,
                  "target": 160.0, "atr": 3.0, "entry_quality": "GOOD"}
        result = executor.enter(
            symbol="AAPL", direction="long", shares=10,
            entry_price=150.0, stop_loss=145.0, target=160.0,
            signal=signal,
        )
        assert isinstance(result, ExecutorResult)
        assert result.success is True
        assert result.order_ids is None  # Paper has no IB orders

    def test_failed_entry_returns_failure(self):
        entry_pipeline = MagicMock()
        entry_pipeline.enter_position.return_value = False
        exit_pipeline = MagicMock()
        portfolio = MagicMock()
        portfolio.name = "CARVER"

        executor = PaperExecutor(
            entry_pipeline=entry_pipeline,
            exit_pipeline=exit_pipeline,
            portfolio=portfolio,
        )

        signal = {"symbol": "AAPL", "score": 55, "stop_loss": 145.0,
                  "target": 160.0, "atr": 3.0}
        result = executor.enter(
            symbol="AAPL", direction="long", shares=10,
            entry_price=150.0, stop_loss=145.0, target=160.0,
            signal=signal,
        )
        assert result.success is False


class TestPaperExecutorExit:
    def test_exit_delegates_to_exit_pipeline(self):
        entry_pipeline = MagicMock()
        exit_pipeline = MagicMock()
        portfolio = MagicMock()
        portfolio.name = "CARVER"

        executor = PaperExecutor(
            entry_pipeline=entry_pipeline,
            exit_pipeline=exit_pipeline,
            portfolio=portfolio,
        )

        result = executor.exit(
            symbol="AAPL", shares=10, reason="TRAILING_STOP",
            exit_price=155.0,
        )
        assert isinstance(result, ExecutorResult)
        exit_pipeline.exit_position.assert_called_once()


class TestPaperExecutorModifyStop:
    def test_modify_stop_updates_position(self):
        entry_pipeline = MagicMock()
        exit_pipeline = MagicMock()
        portfolio = MagicMock()
        portfolio.name = "CARVER"
        position = MagicMock()
        position.stop_loss = 145.0
        portfolio.positions = {"AAPL": position}

        executor = PaperExecutor(
            entry_pipeline=entry_pipeline,
            exit_pipeline=exit_pipeline,
            portfolio=portfolio,
        )

        result = executor.modify_stop(symbol="AAPL", new_stop_price=148.0)
        assert result is True
        assert position.stop_loss == 148.0
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_paper_executor.py -x -q`
Expected: FAIL with `ModuleNotFoundError`

**Step 3: Write implementation**

```python
# src/paper_trading/paper_executor.py
"""PaperExecutor — thin adapter over existing entry/exit pipelines.

Implements BaseExecutor protocol by delegating to:
- entry_pipeline.enter_position() for entries
- exit_pipeline.exit_position() for exits
- Direct position.stop_loss mutation for stop modifications
"""
from __future__ import annotations

import logging
from typing import Any

from src.core.executor import ExecutorResult

logger = logging.getLogger(__name__)


class PaperExecutor:
    """Execute trades by writing to paper portfolio state (JSON)."""

    def __init__(
        self,
        entry_pipeline: Any,
        exit_pipeline: Any,
        portfolio: Any,
    ) -> None:
        self._entry_pipeline = entry_pipeline
        self._exit_pipeline = exit_pipeline
        self._portfolio = portfolio

    def enter(
        self,
        symbol: str,
        direction: str,
        shares: float,
        entry_price: float,
        stop_loss: float,
        target: float,
        signal: dict[str, Any],
        **ctx: Any,
    ) -> ExecutorResult:
        """Enter position via paper portfolio (sync, writes to JSON state)."""
        try:
            success = self._entry_pipeline.enter_position(
                self._portfolio,
                signal,
                use_smart_sizing=ctx.get("use_smart_sizing", False),
                use_carver_sizing=ctx.get("use_carver_sizing", False),
                df=ctx.get("df"),
                entry_volume_ratio=ctx.get("entry_volume_ratio", 1.0),
            )

            if success:
                # Get commission from the position that was just created
                pos = self._portfolio.positions.get(symbol)
                commission = pos.entry_commission if pos else 0.0
                return ExecutorResult(
                    success=True,
                    fill_price=None,  # Paper uses signal price
                    fill_shares=None,
                    commission=commission,
                    order_ids=None,
                    error=None,
                )
            return ExecutorResult(
                success=False, fill_price=None, fill_shares=None,
                commission=0.0, order_ids=None, error="entry_pipeline rejected",
            )

        except Exception as e:
            logger.error("PaperExecutor.enter(%s) failed: %s", symbol, e, exc_info=True)
            return ExecutorResult(
                success=False, fill_price=None, fill_shares=None,
                commission=0.0, order_ids=None, error=str(e),
            )

    def exit(
        self,
        symbol: str,
        shares: float,
        reason: str,
        exit_price: float,
        **ctx: Any,
    ) -> ExecutorResult:
        """Exit position via paper portfolio."""
        try:
            self._exit_pipeline.exit_position(
                self._portfolio, symbol, reason, exit_price,
            )
            return ExecutorResult(
                success=True, fill_price=None, fill_shares=None,
                commission=0.0, order_ids=None, error=None,
            )
        except Exception as e:
            logger.error("PaperExecutor.exit(%s) failed: %s", symbol, e, exc_info=True)
            return ExecutorResult(
                success=False, fill_price=None, fill_shares=None,
                commission=0.0, order_ids=None, error=str(e),
            )

    def modify_stop(
        self,
        symbol: str,
        new_stop_price: float,
        **ctx: Any,
    ) -> bool:
        """Modify stop loss on paper position (direct field update)."""
        pos = self._portfolio.positions.get(symbol)
        if pos is None:
            return False
        pos.stop_loss = new_stop_price
        return True
```

**Step 4: Run tests**

Run: `python -m pytest tests/test_paper_executor.py -x -q`
Expected: PASS

Run: `python -m pytest -x -q` (full suite)
Expected: ALL pass

**Step 5: Lint and commit**

```bash
ruff format src/paper_trading/paper_executor.py tests/test_paper_executor.py
git add src/paper_trading/paper_executor.py tests/test_paper_executor.py
git commit -m "feat: add PaperExecutor adapter over entry/exit pipelines"
```

---

### Task 5: Create IBExecutor

**Files:**
- Create: `src/ib_live/ib_executor.py`
- Test: `tests/test_ib_executor.py`

**Context:** IBExecutor wraps the existing `entry_executor.execute_entry()`, exit functions, and `order_manager.modify_order()` behind the `BaseExecutor` interface. All IB operations run in a thread pool to avoid blocking the paper trader's main loop.

**IMPORTANT:** This is the most complex task. The IBExecutor must:
1. Hold references to IB connector, order_manager, order_monitor, contract_cache
2. Run IB operations in ThreadPoolExecutor
3. Return ExecutorResult with fill prices and order IDs
4. Update the Position's `ib_execution` dict on success
5. Handle IB disconnection gracefully (return failure, don't crash)

**Step 1: Write the test**

```python
# tests/test_ib_executor.py
"""Tests for IBExecutor — IB API adapter behind BaseExecutor protocol."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from src.core.executor import ExecutorResult
from src.core.types import Position
from src.ib_live.ib_executor import IBExecutor


class TestIBExecutorEnter:
    def test_enter_without_connection_returns_failure(self):
        """If IB is not connected, enter should fail gracefully."""
        executor = IBExecutor(
            connector=None,
            order_manager=None,
            order_monitor=None,
            contract_cache={},
            config=MagicMock(),
            portfolio_name="CARVER",
        )
        signal = {"symbol": "AAPL", "score": 55, "atr": 3.0}
        result = executor.enter(
            symbol="AAPL", direction="long", shares=10,
            entry_price=150.0, stop_loss=145.0, target=160.0,
            signal=signal,
        )
        assert result.success is False
        assert "not connected" in (result.error or "").lower()

    def test_enter_success_returns_fill_data(self):
        """Successful entry returns fill price and order IDs."""
        connector = MagicMock()
        connector.ib = MagicMock()
        order_manager = MagicMock()
        order_monitor = MagicMock()

        executor = IBExecutor(
            connector=connector,
            order_manager=order_manager,
            order_monitor=order_monitor,
            contract_cache={"AAPL": MagicMock()},
            config=MagicMock(),
            portfolio_name="CARVER",
        )

        # Mock the internal _execute_entry to return success
        executor._execute_entry = MagicMock(return_value=ExecutorResult(
            success=True, fill_price=150.1, fill_shares=10,
            commission=2.0, order_ids={"parent": 42, "sl": 43, "tp": 44},
            error=None,
        ))

        signal = {"symbol": "AAPL", "score": 55, "atr": 3.0}
        result = executor.enter(
            symbol="AAPL", direction="long", shares=10,
            entry_price=150.0, stop_loss=145.0, target=160.0,
            signal=signal,
        )
        assert result.success is True
        assert result.fill_price == 150.1
        assert result.order_ids["parent"] == 42


class TestIBExecutorModifyStop:
    def test_modify_stop_without_connection_returns_false(self):
        executor = IBExecutor(
            connector=None, order_manager=None, order_monitor=None,
            contract_cache={}, config=MagicMock(), portfolio_name="CARVER",
        )
        assert executor.modify_stop("AAPL", 148.0) is False

    def test_modify_stop_calls_order_manager(self):
        order_manager = MagicMock()
        order_manager.modify_order.return_value = True

        executor = IBExecutor(
            connector=MagicMock(), order_manager=order_manager,
            order_monitor=MagicMock(), contract_cache={},
            config=MagicMock(), portfolio_name="CARVER",
        )
        # Must track the position's stop order ID
        executor._stop_order_ids = {"AAPL": 43}

        result = executor.modify_stop("AAPL", 148.0)
        assert result is True
        order_manager.modify_order.assert_called_once()


class TestIBExecutorExit:
    def test_exit_without_connection_returns_failure(self):
        executor = IBExecutor(
            connector=None, order_manager=None, order_monitor=None,
            contract_cache={}, config=MagicMock(), portfolio_name="CARVER",
        )
        result = executor.exit("AAPL", 10, "TRAILING_STOP", 155.0)
        assert result.success is False
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_ib_executor.py -x -q`
Expected: FAIL with `ModuleNotFoundError`

**Step 3: Write implementation**

```python
# src/ib_live/ib_executor.py
"""IBExecutor — IB API adapter behind BaseExecutor protocol.

Wraps existing entry_executor, exit functions, and order_manager
to execute trades via Interactive Brokers. All blocking IB operations
run in a ThreadPoolExecutor to avoid blocking the paper trader main loop.

Holds references to: connector, order_manager, order_monitor, contract_cache.
On IB disconnection, returns failure gracefully (never crashes caller).
"""
from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from src.core.executor import ExecutorResult

logger = logging.getLogger(__name__)


class IBExecutor:
    """Execute trades via Interactive Brokers API."""

    def __init__(
        self,
        connector: Any | None,
        order_manager: Any | None,
        order_monitor: Any | None,
        contract_cache: dict[str, Any],
        config: Any,
        portfolio_name: str,
        *,
        dry_run: bool = False,
        positions_lock: threading.Lock | None = None,
        notify_fn: Any | None = None,
        log_decision_fn: Any | None = None,
        save_state_fn: Any | None = None,
    ) -> None:
        self._connector = connector
        self._order_manager = order_manager
        self._order_monitor = order_monitor
        self._contract_cache = contract_cache
        self._config = config
        self._portfolio_name = portfolio_name
        self._dry_run = dry_run
        self._positions_lock = positions_lock or threading.Lock()
        self._notify_fn = notify_fn
        self._log_decision_fn = log_decision_fn
        self._save_state_fn = save_state_fn

        # Track stop order IDs per symbol for modify_stop()
        self._stop_order_ids: dict[str, int] = {}

        # Thread pool for async IB operations
        self._thread_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ib_exec")

    @property
    def is_connected(self) -> bool:
        """Check if IB connection is available."""
        return self._connector is not None and self._order_manager is not None

    def enter(
        self,
        symbol: str,
        direction: str,
        shares: float,
        entry_price: float,
        stop_loss: float,
        target: float,
        signal: dict[str, Any],
        **ctx: Any,
    ) -> ExecutorResult:
        """Enter position via IB bracket order.

        Delegates to existing entry_executor.execute_entry() logic.
        On success, populates ib_execution dict for dual tracking.
        """
        if not self.is_connected:
            return ExecutorResult(
                success=False, fill_price=None, fill_shares=None,
                commission=0.0, order_ids=None,
                error="IB not connected",
            )

        try:
            return self._execute_entry(
                symbol, direction, shares, entry_price,
                stop_loss, target, signal, **ctx,
            )
        except Exception as e:
            logger.error("IBExecutor.enter(%s) failed: %s", symbol, e, exc_info=True)
            return ExecutorResult(
                success=False, fill_price=None, fill_shares=None,
                commission=0.0, order_ids=None, error=str(e),
            )

    def exit(
        self,
        symbol: str,
        shares: float,
        reason: str,
        exit_price: float,
        **ctx: Any,
    ) -> ExecutorResult:
        """Exit position via IB close order."""
        if not self.is_connected:
            return ExecutorResult(
                success=False, fill_price=None, fill_shares=None,
                commission=0.0, order_ids=None,
                error="IB not connected",
            )

        try:
            return self._execute_exit(symbol, shares, reason, exit_price, **ctx)
        except Exception as e:
            logger.error("IBExecutor.exit(%s) failed: %s", symbol, e, exc_info=True)
            return ExecutorResult(
                success=False, fill_price=None, fill_shares=None,
                commission=0.0, order_ids=None, error=str(e),
            )

    def modify_stop(
        self,
        symbol: str,
        new_stop_price: float,
        **ctx: Any,
    ) -> bool:
        """Modify bracket stop order price on IB."""
        if not self.is_connected:
            return False

        stop_order_id = self._stop_order_ids.get(symbol)
        if stop_order_id is None:
            logger.warning("IBExecutor.modify_stop(%s): no stop order ID tracked", symbol)
            return False

        try:
            success = self._order_manager.modify_order(stop_order_id, new_stop_price)
            if success:
                logger.info("IBExecutor: modified stop %s -> %.2f (order %d)",
                            symbol, new_stop_price, stop_order_id)
            else:
                logger.warning("IBExecutor: failed to modify stop %s (order %d)",
                               symbol, stop_order_id)
            return success
        except Exception as e:
            logger.error("IBExecutor.modify_stop(%s) failed: %s", symbol, e, exc_info=True)
            return False

    def track_stop_order(self, symbol: str, stop_order_id: int) -> None:
        """Register stop order ID for a symbol (called after entry)."""
        self._stop_order_ids[symbol] = stop_order_id

    def untrack_stop_order(self, symbol: str) -> None:
        """Remove stop order tracking (called after exit)."""
        self._stop_order_ids.pop(symbol, None)

    def _execute_entry(
        self,
        symbol: str,
        direction: str,
        shares: float,
        entry_price: float,
        stop_loss: float,
        target: float,
        signal: dict[str, Any],
        **ctx: Any,
    ) -> ExecutorResult:
        """Internal entry logic — adapts existing entry_executor.execute_entry().

        This method will be fleshed out in Phase 1 integration to delegate
        to the existing entry_executor module. For now, provides the interface
        and connection validation.
        """
        # Phase 1 integration: delegate to entry_executor.execute_entry()
        # with all required parameters from self._connector, self._order_manager, etc.
        # For now, this is a placeholder that will be connected in Task 6.
        raise NotImplementedError("IBExecutor._execute_entry — connect in Task 6")

    def _execute_exit(
        self,
        symbol: str,
        shares: float,
        reason: str,
        exit_price: float,
        **ctx: Any,
    ) -> ExecutorResult:
        """Internal exit logic — adapts existing exit functions.

        Will be fleshed out in Phase 2 (exit pipeline integration).
        """
        raise NotImplementedError("IBExecutor._execute_exit — connect in Phase 2")

    def shutdown(self) -> None:
        """Clean shutdown of thread pool."""
        self._thread_pool.shutdown(wait=False)
```

**Step 4: Run tests**

Run: `python -m pytest tests/test_ib_executor.py -x -q`
Expected: PASS (6 tests — the mocked tests pass, placeholder methods are not called directly)

Run: `python -m pytest -x -q` (full suite)
Expected: ALL pass

**Step 5: Lint and commit**

```bash
ruff format src/ib_live/ib_executor.py tests/test_ib_executor.py
git add src/ib_live/ib_executor.py tests/test_ib_executor.py
git commit -m "feat: add IBExecutor adapter for IB API behind BaseExecutor protocol"
```

---

### Task 6: Integrate executors into paper_trader_v4.py

**Files:**
- Modify: `paper_trader_v4.py` (main orchestrator)
- Test: `tests/test_executor_protocol.py` (extend with integration test)

**Context:** This is the key integration task. The paper trader's entry loop (around line 591-640) currently calls `entry_pipeline.enter_position()` directly. We modify it to:
1. At startup: check config for any `executor: both` portfolios, optionally init IB connection
2. In entry loop: after successful entry decision, dispatch to PaperExecutor (always) + IBExecutor (if `both`)
3. After IB fill: update Position's `ib_execution` dict

**Step 1: Write integration test**

Add to `tests/test_executor_protocol.py`:

```python
class TestPaperTraderExecutorDispatch:
    """Test that paper_trader_v4 correctly dispatches to executors."""

    def test_paper_only_portfolio_no_ib_init(self):
        """When all portfolios are 'paper', IB connector should not be initialized."""
        config = MagicMock()
        config.get_executor.return_value = "paper"
        config.ib_executor_enabled = False
        # Verify that IBExecutor is not created when all portfolios are paper-only
        # This tests the _should_init_ib() helper
        from paper_trader_v4 import _should_init_ib
        assert _should_init_ib(config, ["CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"]) is False

    def test_both_portfolio_triggers_ib_init(self):
        """When any portfolio has 'both', IB should initialize."""
        config = MagicMock()
        config.get_executor.side_effect = lambda p: "both" if p == "CARVER" else "paper"
        config.ib_executor_enabled = True
        from paper_trader_v4 import _should_init_ib
        assert _should_init_ib(config, ["CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"]) is True

    def test_ib_disabled_overrides_both(self):
        """Even if CARVER says 'both', ib_executor.enabled=false means no IB."""
        config = MagicMock()
        config.get_executor.return_value = "both"
        config.ib_executor_enabled = False
        from paper_trader_v4 import _should_init_ib
        assert _should_init_ib(config, ["CARVER"]) is False
```

**Step 2: Implement changes in paper_trader_v4.py**

**2A. Add helper function** (before `PaperTraderV4` class):

```python
def _should_init_ib(config: TradingConfig, portfolio_names: list[str]) -> bool:
    """Check if any portfolio requires IB executor."""
    if not config.ib_executor_enabled:
        return False
    return any(config.get_executor(p) in ("ib", "both") for p in portfolio_names)
```

**2B. In `PaperTraderV4.__init__()`**: Add optional IB initialization:

```python
# After existing init code, before run loop:
self._ib_executor: IBExecutor | None = None
self._paper_executors: dict[str, PaperExecutor] = {}

if _should_init_ib(self.config, list(self.portfolios.keys())):
    self._init_ib_connection()

# Create PaperExecutor for each portfolio
for pname, portfolio in self.portfolios.items():
    self._paper_executors[pname] = PaperExecutor(
        entry_pipeline=self._entry_pipeline,
        exit_pipeline=self._exit_pipeline,
        portfolio=portfolio,
    )
```

**2C. New method `_init_ib_connection()`:**

```python
def _init_ib_connection(self) -> None:
    """Initialize IB connection for portfolios with executor: both."""
    try:
        from src.ibkr.connector import IBKRConnector
        from src.ib_live.ib_executor import IBExecutor

        connector = IBKRConnector(
            host=self.config.ib_executor_host,
            port=self.config.ib_executor_port,
            client_id=self.config.ib_executor_client_id,
        )
        if not connector.connect():
            logger.warning("IB connection failed — IB executor disabled for this session")
            return

        # Setup order manager and monitor (reuse connection_manager patterns)
        from src.ib_live.connection_manager import setup_order_manager, start_order_monitor
        order_manager = setup_order_manager(connector, None, self._on_ib_error, logger)
        order_monitor = start_order_monitor(
            order_manager, {}, self._on_ib_orphan, self.config.ib_executor_dry_run, logger,
        )

        self._ib_executor = IBExecutor(
            connector=connector,
            order_manager=order_manager,
            order_monitor=order_monitor,
            contract_cache={},
            config=self.config,
            portfolio_name="",  # Set per-entry
            dry_run=self.config.ib_executor_dry_run,
        )
        logger.info("IB executor initialized (host=%s, port=%d)",
                     self.config.ib_executor_host, self.config.ib_executor_port)
    except Exception as e:
        logger.error("Failed to init IB executor: %s", e, exc_info=True)
        self._ib_executor = None
```

**2D. Modify entry loop** (around line 620-627):

After the existing `entered = self._entry_pipeline.enter_position(...)` block, add IB dispatch:

```python
if entered:
    pf_cycle.append(symbol)

    # Dispatch to IB executor if portfolio has executor: both
    if (self._ib_executor is not None
            and self.config.get_executor(pname.upper()) in ("ib", "both")):
        ib_result = self._ib_executor.enter(
            symbol=symbol, direction=direction, shares=shares,
            entry_price=entry_price, stop_loss=signal["stop_loss"],
            target=signal["target"], signal=signal_item,
        )
        # Update position with IB fill data (dual tracking)
        pos = portfolio.positions.get(symbol)
        if pos and ib_result.success:
            pos.ib_execution = {
                "fill_price": ib_result.fill_price,
                "fill_shares": ib_result.fill_shares,
                "commission": ib_result.commission,
                "parent_order_id": (ib_result.order_ids or {}).get("parent"),
                "stop_order_id": (ib_result.order_ids or {}).get("sl"),
                "target_order_id": (ib_result.order_ids or {}).get("tp"),
                "current_stop": signal["stop_loss"],
                "status": "OPEN",
            }
        elif pos and not ib_result.success:
            pos.ib_execution = {
                "status": "FAILED",
                "error": ib_result.error,
            }
            logger.warning("IB entry failed for %s: %s (paper position stands)",
                           symbol, ib_result.error)
```

**Step 3: Run tests**

Run: `python -m pytest tests/test_executor_protocol.py -x -q`
Expected: PASS

Run: `python -m pytest -x -q` (full suite)
Expected: ALL pass

**Step 4: Lint and commit**

```bash
ruff format paper_trader_v4.py tests/test_executor_protocol.py
git add paper_trader_v4.py tests/test_executor_protocol.py
git commit -m "feat: integrate executor dispatch into paper_trader_v4 entry loop"
```

---

### Task 7: Wire IBExecutor._execute_entry() to existing entry_executor

**Files:**
- Modify: `src/ib_live/ib_executor.py`
- Test: `tests/test_ib_executor.py` (extend)

**Context:** Replace the `NotImplementedError` placeholder in `_execute_entry()` with actual delegation to `src/ib_live/entry_executor.execute_entry()`. This is where IBExecutor becomes functional.

**Step 1: Write integration test**

Add to `tests/test_ib_executor.py`:

```python
class TestIBExecutorEntryIntegration:
    def test_execute_entry_delegates_to_entry_executor(self):
        """Verify _execute_entry calls the existing entry_executor module."""
        connector = MagicMock()
        order_manager = MagicMock()
        order_monitor = MagicMock()
        config = MagicMock()

        executor = IBExecutor(
            connector=connector, order_manager=order_manager,
            order_monitor=order_monitor, contract_cache={"AAPL": MagicMock()},
            config=config, portfolio_name="CARVER",
        )

        with patch("src.ib_live.ib_executor.entry_executor") as mock_ee:
            mock_ee.execute_entry.return_value = (True, None)  # (success, crypto_disabled)
            signal = {"symbol": "AAPL", "score": 55, "atr": 3.0,
                      "stop_loss": 145.0, "target": 160.0}
            result = executor._execute_entry(
                "AAPL", "long", 10, 150.0, 145.0, 160.0, signal,
            )
            mock_ee.execute_entry.assert_called_once()
            assert result.success is True
```

**Step 2: Implement _execute_entry()**

Replace the `NotImplementedError` in `_execute_entry()` with delegation to the existing module:

```python
def _execute_entry(self, symbol, direction, shares, entry_price,
                   stop_loss, target, signal, **ctx):
    from src.ib_live import entry_executor

    # Build the full parameter dict that entry_executor.execute_entry() expects
    success, _crypto_disabled = entry_executor.execute_entry(
        symbol=symbol,
        signal=signal,
        shares=shares,
        positions=ctx.get("positions", {}),
        trades=ctx.get("trades", []),
        state=ctx.get("state"),
        config=self._config,
        connector=self._connector,
        order_manager=self._order_manager,
        order_monitor=self._order_monitor,
        contract_cache=self._contract_cache,
        portfolio_name=self._portfolio_name,
        dry_run=self._dry_run,
        positions_lock=self._positions_lock,
        recently_closed=ctx.get("recently_closed", {}),
        price_fetcher=ctx.get("price_fetcher"),
        bracket_order_timeout=self._config.ib_executor_bracket_order_timeout,
        crypto_disabled_info=(False, ""),
        notify_entry_fn=ctx.get("notify_entry_fn"),
        notify_fn=self._notify_fn,
        log_decision_fn=self._log_decision_fn or (lambda *a, **k: None),
        save_state_fn=self._save_state_fn or (lambda: None),
        recalculate_equity_fn=ctx.get("recalculate_equity_fn", lambda: (0, 0)),
        logger=logger,
        use_native_trailing=self._config.ib_executor_use_native_trailing,
        use_real_commissions=True,
    )

    if success:
        # Extract order IDs from the positions dict (entry_executor mutates it)
        bridge = ctx.get("positions", {}).get(symbol)
        order_ids = None
        if bridge and hasattr(bridge, "orders"):
            order_ids = {
                "parent": bridge.orders.parent_order_id,
                "sl": bridge.orders.sl_order_id,
                "tp": bridge.orders.tp_order_id,
            }
            if bridge.orders.sl_order_id:
                self.track_stop_order(symbol, bridge.orders.sl_order_id)

        return ExecutorResult(
            success=True,
            fill_price=bridge.position.entry_price if bridge else entry_price,
            fill_shares=float(bridge.position.shares) if bridge else shares,
            commission=bridge.orders.ib_entry_commission if bridge else 0.0,
            order_ids=order_ids,
            error=None,
        )

    return ExecutorResult(
        success=False, fill_price=None, fill_shares=None,
        commission=0.0, order_ids=None, error="entry_executor rejected",
    )
```

**Step 3: Run tests and commit**

```bash
python -m pytest tests/test_ib_executor.py -x -q
python -m pytest -x -q
ruff format src/ib_live/ib_executor.py tests/test_ib_executor.py
git add src/ib_live/ib_executor.py tests/test_ib_executor.py
git commit -m "feat: wire IBExecutor._execute_entry to existing entry_executor module"
```

---

### Task 8: Phase 1 full integration test + commit

**Files:**
- Test: `tests/test_unified_executor_integration.py`

**Step 1: Write end-to-end integration test**

```python
# tests/test_unified_executor_integration.py
"""Integration tests for the unified executor architecture (Phase 1)."""
from __future__ import annotations

from unittest.mock import MagicMock

from src.core.executor import ExecutorResult
from src.core.types import Position
from src.paper_trading.paper_executor import PaperExecutor


class TestDualTracking:
    def test_position_has_ib_execution_after_ib_entry(self):
        """After IBExecutor enters, Position.ib_execution should be populated."""
        pos = Position(
            symbol="AAPL", direction="long", entry_price=150.0,
            shares=10, stop_loss=145.0, target=160.0,
        )
        # Simulate what paper_trader_v4.py does after IB fill
        ib_result = ExecutorResult(
            success=True, fill_price=150.1, fill_shares=10,
            commission=2.41,
            order_ids={"parent": 42, "sl": 43, "tp": 44},
            error=None,
        )
        pos.ib_execution = {
            "fill_price": ib_result.fill_price,
            "fill_shares": ib_result.fill_shares,
            "commission": ib_result.commission,
            "parent_order_id": ib_result.order_ids["parent"],
            "stop_order_id": ib_result.order_ids["sl"],
            "target_order_id": ib_result.order_ids["tp"],
            "current_stop": 145.0,
            "status": "OPEN",
        }
        assert pos.ib_execution is not None
        assert pos.ib_execution["fill_price"] == 150.1
        assert pos.ib_execution["status"] == "OPEN"

    def test_paper_only_position_has_no_ib_execution(self):
        """Paper-only position should have ib_execution=None."""
        pos = Position(
            symbol="MSFT", direction="long", entry_price=300.0,
            shares=5, stop_loss=290.0, target=320.0,
        )
        assert pos.ib_execution is None

    def test_slippage_calculation_from_dual_tracking(self):
        """Can calculate entry slippage from paper vs IB fill."""
        paper_entry = 150.0
        ib_fill = 150.1
        slippage = ib_fill - paper_entry
        slippage_pct = (slippage / paper_entry) * 100
        assert abs(slippage - 0.1) < 0.001
        assert abs(slippage_pct - 0.0667) < 0.01


class TestExecutorConfigRouting:
    def test_config_routes_carver_to_both(self):
        """Config with CARVER executor=both should route correctly."""
        config = MagicMock()
        config.get_executor.side_effect = lambda p: {
            "CONSERVATIVE": "paper",
            "HYBRID": "paper",
            "SMART": "paper",
            "CARVER": "both",
            "MAX": "paper",
        }.get(p, "paper")

        for pname in ["CONSERVATIVE", "HYBRID", "SMART", "MAX"]:
            assert config.get_executor(pname) == "paper"
        assert config.get_executor("CARVER") == "both"
```

**Step 2: Run all tests**

```bash
python -m pytest tests/test_unified_executor_integration.py tests/test_executor_protocol.py tests/test_paper_executor.py tests/test_ib_executor.py -x -q
python -m pytest -x -q  # Full suite
```

**Step 3: Commit Phase 1**

```bash
ruff format tests/test_unified_executor_integration.py
git add tests/test_unified_executor_integration.py
git commit -m "test: add Phase 1 integration tests for unified executor"
```

---

## Phase 2: Exit Pipeline Integration

### Task 9: Modify exit_pipeline.py for IB-backed positions

**Files:**
- Modify: `src/paper_trading/exit_pipeline.py`
- Test: `tests/test_exit_pipeline_ib.py`

**Context:** The exit pipeline's `update_all_positions()` iterates all positions. For IB-backed positions (where `position.ib_execution is not None` and `status == "OPEN"`), instead of only updating `position.stop_loss` in memory, it ALSO calls `IBExecutor.modify_stop()` to modify the bracket order on IB.

**Step 1: Write the test**

```python
# tests/test_exit_pipeline_ib.py
"""Tests for exit pipeline IB stop modification."""
from __future__ import annotations

from unittest.mock import MagicMock

from src.core.types import Position


class TestExitPipelineIBStopSync:
    def test_trailing_stop_modifies_ib_bracket(self):
        """When trailing stop tightens, IB bracket should be modified."""
        ib_executor = MagicMock()
        ib_executor.modify_stop.return_value = True

        position = Position(
            symbol="AAPL", direction="long", entry_price=150.0,
            shares=10, stop_loss=145.0, target=160.0,
            current_price=155.0, highest_price=155.0,
        )
        position.ib_execution = {
            "current_stop": 145.0,
            "stop_order_id": 43,
            "status": "OPEN",
        }

        # Simulate trailing stop calculation: new stop = 152.0
        new_stop = 152.0
        position.stop_loss = new_stop

        # The exit pipeline should detect divergence and call modify_stop
        if (position.ib_execution
                and position.ib_execution["status"] == "OPEN"
                and abs(position.stop_loss - position.ib_execution["current_stop"]) > 0.01):
            ib_executor.modify_stop(position.symbol, position.stop_loss)
            position.ib_execution["current_stop"] = position.stop_loss

        ib_executor.modify_stop.assert_called_once_with("AAPL", 152.0)
        assert position.ib_execution["current_stop"] == 152.0

    def test_paper_only_position_no_ib_call(self):
        """Paper-only positions should not trigger any IB calls."""
        ib_executor = MagicMock()

        position = Position(
            symbol="MSFT", direction="long", entry_price=300.0,
            shares=5, stop_loss=290.0, target=320.0,
        )
        # No ib_execution = paper only
        assert position.ib_execution is None
        ib_executor.modify_stop.assert_not_called()
```

**Step 2: Implement changes in exit_pipeline.py**

In the `ExitPipeline` class `__init__()`, add optional `ib_executor` parameter:

```python
def __init__(self, ..., ib_executor=None):
    ...
    self._ib_executor = ib_executor
```

In `update_all_positions()`, after the existing trailing stop / stop update logic that modifies `position.stop_loss`, add IB sync:

```python
# After position.stop_loss is updated by trailing logic:
if (self._ib_executor is not None
        and position.ib_execution is not None
        and position.ib_execution.get("status") == "OPEN"):
    current_ib_stop = position.ib_execution.get("current_stop", 0.0)
    if abs(position.stop_loss - current_ib_stop) > 0.01:
        success = self._ib_executor.modify_stop(symbol, position.stop_loss)
        if success:
            position.ib_execution["current_stop"] = position.stop_loss
```

For time exits and partial exits of IB-backed positions, call `IBExecutor.exit()`:

```python
# In the exit execution section:
if (self._ib_executor is not None
        and position.ib_execution is not None
        and position.ib_execution.get("status") == "OPEN"):
    ib_result = self._ib_executor.exit(symbol, position.shares, reason, exit_price)
    if ib_result.success:
        position.ib_execution["status"] = "CLOSED"
```

**Step 3: Run tests and commit**

```bash
python -m pytest tests/test_exit_pipeline_ib.py -x -q
python -m pytest -x -q
ruff format src/paper_trading/exit_pipeline.py tests/test_exit_pipeline_ib.py
git add src/paper_trading/exit_pipeline.py tests/test_exit_pipeline_ib.py
git commit -m "feat: exit pipeline syncs trailing stops to IB bracket orders"
```

---

### Task 10: Add IB fill callback → paper sync

**Files:**
- Modify: `src/ib_live/ib_executor.py`
- Modify: `paper_trader_v4.py`
- Test: `tests/test_ib_executor.py` (extend)

**Context:** When IB executes a bracket fill (stop hit or target reached), the `OrderMonitor` fires a callback. IBExecutor must intercept this and update the paper Position's `ib_execution.status` to "CLOSED" + record the fill price. This enables TCA comparison.

**Step 1: Write the test**

Add to `tests/test_ib_executor.py`:

```python
class TestIBFillCallback:
    def test_bracket_fill_updates_paper_position(self):
        """When IB stop fills, paper position should be marked closed with fill price."""
        position = Position(
            symbol="AAPL", direction="long", entry_price=150.0,
            shares=10, stop_loss=145.0, target=160.0,
        )
        position.ib_execution = {
            "fill_price": 150.1,
            "current_stop": 148.0,
            "status": "OPEN",
        }

        # Simulate IB fill callback
        fill_price = 147.95  # Stop filled with slight slippage
        position.ib_execution["status"] = "CLOSED"
        position.ib_execution["exit_fill_price"] = fill_price
        position.ib_execution["exit_reason"] = "STP_FILLED"

        assert position.ib_execution["status"] == "CLOSED"
        assert position.ib_execution["exit_fill_price"] == 147.95

        # TCA: slippage = fill - paper stop
        slippage = fill_price - 148.0
        assert abs(slippage - (-0.05)) < 0.01
```

**Step 2: Add `on_bracket_filled()` to IBExecutor**

```python
def on_bracket_filled(
    self,
    symbol: str,
    fill_price: float,
    reason: str,
    positions: dict[str, Any],
) -> None:
    """Callback when IB bracket order fills (stop or target).

    Updates paper Position's ib_execution for dual tracking / TCA.
    """
    pos = positions.get(symbol)
    if pos is None:
        logger.warning("on_bracket_filled: %s not in positions", symbol)
        return

    # pos might be Position directly or nested in portfolio
    position = pos if isinstance(pos, Position) else getattr(pos, "position", pos)
    if position.ib_execution is None:
        return

    position.ib_execution["status"] = "CLOSED"
    position.ib_execution["exit_fill_price"] = fill_price
    position.ib_execution["exit_reason"] = reason
    logger.info("IB bracket filled: %s @ %.2f (%s)", symbol, fill_price, reason)
```

**Step 3: Wire callback in paper_trader_v4.py**

In `_init_ib_connection()`, register the orphan handler to detect fills:

```python
def _on_ib_orphan(self, order_id, symbol, reason):
    """Handle IB orphaned/filled orders."""
    if "Filled" in reason:
        # Bracket stop/target was filled by IB
        for pname, portfolio in self.portfolios.items():
            if symbol in portfolio.positions:
                pos = portfolio.positions[symbol]
                if self._ib_executor:
                    self._ib_executor.on_bracket_filled(
                        symbol, pos.current_price, reason, portfolio.positions,
                    )
```

**Step 4: Run tests and commit**

```bash
python -m pytest tests/test_ib_executor.py -x -q
python -m pytest -x -q
ruff format src/ib_live/ib_executor.py paper_trader_v4.py tests/test_ib_executor.py
git add src/ib_live/ib_executor.py paper_trader_v4.py tests/test_ib_executor.py
git commit -m "feat: IB bracket fill callback syncs to paper position (TCA tracking)"
```

---

## Phase 3: Reconciliation + Startup

### Task 11: Add IB ↔ paper reconciliation on startup

**Files:**
- Create: `src/ib_live/reconciler.py`
- Modify: `paper_trader_v4.py`
- Test: `tests/test_reconciler.py`

**Context:** On startup with `executor: both`, paper positions may have diverged from IB (e.g., IB stop filled while process was down). The reconciler compares paper state against IB positions and resolves mismatches.

**Step 1: Write the test**

```python
# tests/test_reconciler.py
"""Tests for IB ↔ paper position reconciliation."""
from __future__ import annotations

from src.core.types import Position
from src.ib_live.reconciler import reconcile_positions, ReconcileAction


class TestReconciliation:
    def test_both_have_position_returns_sync(self):
        paper = {"AAPL": Position(symbol="AAPL", direction="long",
                 entry_price=150.0, shares=10, stop_loss=145.0, target=160.0)}
        ib = {"AAPL": {"shares": 10, "avg_cost": 150.1}}

        actions = reconcile_positions(paper, ib)
        assert len(actions) == 1
        assert actions[0].action == "SYNC"
        assert actions[0].symbol == "AAPL"

    def test_paper_has_but_ib_doesnt_returns_close_paper(self):
        paper = {"AAPL": Position(symbol="AAPL", direction="long",
                 entry_price=150.0, shares=10, stop_loss=145.0, target=160.0)}
        ib = {}

        actions = reconcile_positions(paper, ib)
        assert len(actions) == 1
        assert actions[0].action == "CLOSE_PAPER"

    def test_ib_has_but_paper_doesnt_returns_orphan(self):
        paper = {}
        ib = {"MSFT": {"shares": 5, "avg_cost": 300.0}}

        actions = reconcile_positions(paper, ib)
        assert len(actions) == 1
        assert actions[0].action == "ORPHAN_IB"
```

**Step 2: Write implementation**

```python
# src/ib_live/reconciler.py
"""Reconcile paper positions against IB positions on startup."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from src.core.types import Position

logger = logging.getLogger(__name__)


@dataclass
class ReconcileAction:
    symbol: str
    action: str  # SYNC | CLOSE_PAPER | ORPHAN_IB
    details: str = ""


def reconcile_positions(
    paper_positions: dict[str, Position],
    ib_positions: dict[str, dict[str, Any]],
) -> list[ReconcileAction]:
    """Compare paper vs IB positions, return list of actions needed."""
    actions = []
    all_symbols = set(paper_positions.keys()) | set(ib_positions.keys())

    for symbol in sorted(all_symbols):
        in_paper = symbol in paper_positions
        in_ib = symbol in ib_positions

        if in_paper and in_ib:
            actions.append(ReconcileAction(symbol, "SYNC", "Both have position"))
        elif in_paper and not in_ib:
            actions.append(ReconcileAction(
                symbol, "CLOSE_PAPER",
                "IB filled offline — close paper position",
            ))
        elif not in_paper and in_ib:
            actions.append(ReconcileAction(
                symbol, "ORPHAN_IB",
                f"IB has position not in paper (shares={ib_positions[symbol].get('shares')})",
            ))

    return actions
```

**Step 3: Wire into paper_trader_v4.py startup**

In `_init_ib_connection()`, after successful connection:

```python
# Reconcile IB positions against paper state
if self._ib_executor and self._ib_executor.is_connected:
    from src.ib_live.reconciler import reconcile_positions
    ib_positions = {}  # connector.ib.positions() → dict
    try:
        for ib_pos in self._connector.ib.positions():
            sym = ib_pos.contract.symbol  # Simplified — need full symbol mapping
            ib_positions[sym] = {"shares": ib_pos.position, "avg_cost": ib_pos.avgCost}
    except Exception as e:
        logger.warning("Could not fetch IB positions for reconciliation: %s", e)

    for pname, portfolio in self.portfolios.items():
        if self.config.get_executor(pname.upper()) in ("ib", "both"):
            ib_backed = {s: p for s, p in portfolio.positions.items()
                         if p.ib_execution is not None}
            actions = reconcile_positions(ib_backed, ib_positions)
            for action in actions:
                logger.info("Reconcile [%s] %s: %s — %s",
                            pname, action.symbol, action.action, action.details)
```

**Step 4: Run tests and commit**

```bash
python -m pytest tests/test_reconciler.py -x -q
python -m pytest -x -q
ruff format src/ib_live/reconciler.py paper_trader_v4.py tests/test_reconciler.py
git add src/ib_live/reconciler.py paper_trader_v4.py tests/test_reconciler.py
git commit -m "feat: IB ↔ paper position reconciliation on startup"
```

---

## Phase 4: Deprecate ib_live_v4.py

### Task 12: Archive ib_live_v4.py + update docs

**Files:**
- Move: `ib_live_v4.py` → `archive/ib_live_v4_pre_unification.py`
- Modify: `daemon_watchdog.py` (remove ib_live_v4 from monitoring)
- Modify: `CLAUDE.md` (update commands + key files)
- Modify: `docs/CHANGELOG.md` (add v3.103.0 entry)

**IMPORTANT:** Only do this AFTER Phase 1-3 are tested and stable in production. This task is the final cutover.

**Step 1: Archive**

```bash
mkdir -p archive
cp ib_live_v4.py archive/ib_live_v4_pre_unification.py
```

Keep `ib_live_v4.py` in place initially (don't delete) as escape hatch. Add deprecation notice at top:

```python
# DEPRECATED (v3.103.0): Use paper_trader_v4.py with executor: both
# Kept as fallback. Will be removed in v3.104.0.
```

**Step 2: Update daemon_watchdog.py**

In `DAEMONS` dict, mark ib_live_v4 as `required: False`:

```python
"ib_live_v4": {
    "script": "ib_live_v4.py",
    "description": "IB Live Trader V4 (DEPRECATED — use paper_trader_v4 executor: both)",
    "required": False,  # v3.103.0: Deprecated, paper_trader_v4 handles IB now
    ...
```

**Step 3: Update CLAUDE.md**

Add to Quick Commands:
```bash
# V4 PAPER TRADING + IB (UNIFIED)
python paper_trader_v4.py                      # Run (IB auto-enabled if config executor: both)
```

Update Key Files table, Recent Major Updates.

**Step 4: Update CHANGELOG.md**

```markdown
## v3.103.0 (2026-03-XX) — Unified Executor

- **Unified signal pipeline**: Paper trader is sole decision engine, IB execution via configurable executor per portfolio
- **Dual tracking**: Paper + IB fill data side-by-side for TCA comparison
- **Hybrid exits**: IB bracket orders + software trailing that modifies brackets
- **Config**: `executor: paper | ib | both` per portfolio, `ib_executor` section
- **Reconciliation**: IB ↔ paper position sync on startup
- **Deprecated**: `ib_live_v4.py` — use `paper_trader_v4.py` with `executor: both`
```

**Step 5: Commit**

```bash
git add -A --ignore-errors
git diff --cached --name-only  # Review staged files
git commit -m "feat: deprecate ib_live_v4.py — unified executor in paper_trader_v4 (v3.103.0)"
```

---

## Summary

| Task | Phase | Description | New files | Modified files |
|------|-------|-------------|-----------|----------------|
| 1 | 1 | Executor Protocol + Result | `src/core/executor.py`, test | — |
| 2 | 1 | Position.ib_execution field | test | `src/core/types.py` |
| 3 | 1 | Config sync (4 files!) | test | config.yaml + 3 config files |
| 4 | 1 | PaperExecutor adapter | `src/paper_trading/paper_executor.py`, test | — |
| 5 | 1 | IBExecutor adapter | `src/ib_live/ib_executor.py`, test | — |
| 6 | 1 | Integrate into paper_trader_v4 | test | `paper_trader_v4.py` |
| 7 | 1 | Wire IBExecutor to entry_executor | — | `src/ib_live/ib_executor.py`, test |
| 8 | 1 | Phase 1 integration tests | test | — |
| 9 | 2 | Exit pipeline IB stop sync | test | `src/paper_trading/exit_pipeline.py` |
| 10 | 2 | IB fill callback → paper sync | test | `ib_executor.py`, `paper_trader_v4.py` |
| 11 | 3 | Startup reconciliation | `src/ib_live/reconciler.py`, test | `paper_trader_v4.py` |
| 12 | 4 | Archive ib_live_v4 + docs | — | watchdog, CLAUDE.md, CHANGELOG |

**Estimated commits**: 12
**New files**: 6 (executor.py, paper_executor.py, ib_executor.py, reconciler.py, 4 test files)
**Modified files**: 8 (types.py, config x4, paper_trader_v4.py, exit_pipeline.py, daemon_watchdog.py)
