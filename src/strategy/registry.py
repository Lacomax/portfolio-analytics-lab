"""
Strategy Registry
==================
Central registry for strategy management.

Features:
- Strategy registration and discovery
- Strategy instantiation with configs
- Running multiple strategies
- Strategy performance comparison
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Type, Callable, Any
import threading
import pandas as pd

from .base import Strategy, StrategyConfig, StrategyMode, Signal


@dataclass
class StrategyInfo:
    """Information about a registered strategy."""
    name: str
    strategy_class: Type[Strategy]
    description: str = ""
    author: str = ""
    version: str = "1.0.0"
    tags: List[str] = field(default_factory=list)
    default_params: Dict = field(default_factory=dict)
    registered_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        return {
            "name": self.name,
            "description": self.description,
            "author": self.author,
            "version": self.version,
            "tags": self.tags,
            "default_params": self.default_params,
            "registered_at": self.registered_at.isoformat()
        }


@dataclass
class RunningStrategy:
    """Container for a running strategy instance."""
    id: str
    strategy: Strategy
    registered_name: str = ""  # Name used for registration lookup
    started_at: datetime = field(default_factory=datetime.now)
    is_running: bool = True
    signals_generated: int = 0
    trades_executed: int = 0

    def to_dict(self) -> Dict:
        return {
            "id": self.id,
            "name": self.strategy.name,
            "registered_name": self.registered_name,
            "mode": self.strategy.mode.value,
            "started_at": self.started_at.isoformat(),
            "is_running": self.is_running,
            "signals_generated": self.signals_generated,
            "trades_executed": self.trades_executed,
            "state": self.strategy.state.to_dict()
        }


class StrategyRegistry:
    """
    Central registry for trading strategies.

    Manages strategy registration, instantiation, and lifecycle.

    Usage:
        registry = StrategyRegistry()

        # Register a strategy
        registry.register(
            "trend_follow",
            TrendFollowingStrategy,
            description="MA crossover strategy"
        )

        # Create and run
        strategy = registry.create("trend_follow", config)
        registry.start(strategy)
    """

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        """Singleton pattern for global registry."""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return

        self._strategies: Dict[str, StrategyInfo] = {}
        self._running: Dict[str, RunningStrategy] = {}
        self._id_counter = 0
        self._callbacks: Dict[str, List[Callable]] = {
            "on_register": [],
            "on_start": [],
            "on_stop": [],
            "on_signal": []
        }
        self._initialized = True

    # ==================== Registration ====================

    def register(
        self,
        name: str,
        strategy_class: Type[Strategy],
        description: str = "",
        author: str = "",
        version: str = "1.0.0",
        tags: Optional[List[str]] = None,
        default_params: Optional[Dict] = None
    ) -> bool:
        """
        Register a strategy class.

        Args:
            name: Unique strategy name
            strategy_class: Strategy class (not instance)
            description: Strategy description
            author: Strategy author
            version: Strategy version
            tags: Categorization tags
            default_params: Default parameters

        Returns:
            True if registered successfully
        """
        if name in self._strategies:
            return False

        if not issubclass(strategy_class, Strategy):
            raise TypeError(f"{strategy_class} must be a subclass of Strategy")

        info = StrategyInfo(
            name=name,
            strategy_class=strategy_class,
            description=description,
            author=author,
            version=version,
            tags=tags or [],
            default_params=default_params or {}
        )

        self._strategies[name] = info
        self._notify("on_register", info)
        return True

    def unregister(self, name: str) -> bool:
        """Unregister a strategy."""
        if name not in self._strategies:
            return False

        # Stop any running instances
        for sid, running in list(self._running.items()):
            if running.registered_name == name:
                self.stop(sid)

        del self._strategies[name]
        return True

    def is_registered(self, name: str) -> bool:
        """Check if strategy is registered."""
        return name in self._strategies

    def get_info(self, name: str) -> Optional[StrategyInfo]:
        """Get strategy info."""
        return self._strategies.get(name)

    def list_strategies(self) -> List[str]:
        """List all registered strategy names."""
        return list(self._strategies.keys())

    def list_by_tag(self, tag: str) -> List[str]:
        """List strategies with a specific tag."""
        return [
            name for name, info in self._strategies.items()
            if tag in info.tags
        ]

    def search(self, query: str) -> List[StrategyInfo]:
        """Search strategies by name or description."""
        query = query.lower()
        results = []

        for info in self._strategies.values():
            if (query in info.name.lower() or
                query in info.description.lower() or
                any(query in tag.lower() for tag in info.tags)):
                results.append(info)

        return results

    # ==================== Instantiation ====================

    def create(
        self,
        name: str,
        config: Optional[StrategyConfig] = None,
        mode: StrategyMode = StrategyMode.BACKTEST,
        **kwargs
    ) -> Strategy:
        """
        Create a strategy instance.

        Args:
            name: Registered strategy name
            config: Strategy configuration
            mode: Execution mode
            **kwargs: Additional config overrides

        Returns:
            Strategy instance
        """
        if name not in self._strategies:
            raise KeyError(f"Strategy '{name}' not registered")

        info = self._strategies[name]

        # Merge default params with provided params
        params = {**info.default_params, **kwargs.get("parameters", {})}

        # Create default config if not provided
        if config is None:
            config = StrategyConfig(
                name=name,
                symbols=kwargs.get("symbols", []),
                parameters=params
            )
        else:
            # Update config with default params
            config.parameters = {**info.default_params, **config.parameters}

        strategy = info.strategy_class(config, mode)
        # Track the registered name for later lookups
        strategy._registered_name = name
        return strategy

    # ==================== Running Strategies ====================

    def start(self, strategy: Strategy) -> str:
        """
        Start a strategy instance.

        Args:
            strategy: Strategy instance to start

        Returns:
            Unique run ID
        """
        self._id_counter += 1
        run_id = f"{strategy.name}_{self._id_counter}"

        # Initialize strategy
        strategy.initialize()

        # Register signal callback
        def on_signal(signal: Signal):
            if run_id in self._running:
                self._running[run_id].signals_generated += 1
                self._notify("on_signal", run_id, signal)

        strategy.register_callback("on_signal", on_signal)

        # Get registered name if created via registry
        registered_name = getattr(strategy, '_registered_name', '')

        running = RunningStrategy(
            id=run_id,
            strategy=strategy,
            registered_name=registered_name
        )
        self._running[run_id] = running

        self._notify("on_start", running)
        return run_id

    def stop(self, run_id: str) -> bool:
        """
        Stop a running strategy.

        Args:
            run_id: Run ID from start()

        Returns:
            True if stopped successfully
        """
        if run_id not in self._running:
            return False

        running = self._running[run_id]
        running.strategy.shutdown()
        running.is_running = False

        self._notify("on_stop", running)
        del self._running[run_id]

        return True

    def stop_all(self):
        """Stop all running strategies."""
        for run_id in list(self._running.keys()):
            self.stop(run_id)

    def get_running(self, run_id: str) -> Optional[RunningStrategy]:
        """Get running strategy by ID."""
        return self._running.get(run_id)

    def list_running(self) -> List[str]:
        """List all running strategy IDs."""
        return list(self._running.keys())

    # ==================== Bar Dispatch ====================

    def dispatch_bar(self, symbol: str, bar: Dict):
        """
        Dispatch a bar to all running strategies.

        Args:
            symbol: Trading symbol
            bar: Bar data dict
        """
        for running in self._running.values():
            if running.is_running and symbol in running.strategy.symbols:
                running.strategy.on_bar(symbol, bar)

    def dispatch_bars(self, bars: Dict[str, Dict]):
        """
        Dispatch multiple bars to all running strategies.

        Args:
            bars: Dict mapping symbol to bar data
        """
        for symbol, bar in bars.items():
            self.dispatch_bar(symbol, bar)

    # ==================== Performance ====================

    def get_performance(self, run_id: str) -> Optional[Dict]:
        """Get performance metrics for a running strategy."""
        running = self._running.get(run_id)
        if not running:
            return None

        state = running.strategy.state
        return {
            "run_id": run_id,
            "name": running.strategy.name,
            "started_at": running.started_at.isoformat(),
            "signals_generated": running.signals_generated,
            "trades_executed": state.executed_signals,
            "win_rate": state.win_rate,
            "total_pnl": state.total_pnl,
            "winning_trades": state.winning_trades,
            "losing_trades": state.losing_trades
        }

    def compare_strategies(self, run_ids: Optional[List[str]] = None) -> pd.DataFrame:
        """
        Compare performance across multiple running strategies.

        Args:
            run_ids: Optional list of run IDs (defaults to all)

        Returns:
            DataFrame with performance comparison
        """
        if run_ids is None:
            run_ids = list(self._running.keys())

        records = []
        for run_id in run_ids:
            perf = self.get_performance(run_id)
            if perf:
                records.append(perf)

        if not records:
            return pd.DataFrame()

        return pd.DataFrame(records).set_index("run_id")

    # ==================== Callbacks ====================

    def register_callback(self, event: str, callback: Callable):
        """Register callback for registry events."""
        if event in self._callbacks:
            self._callbacks[event].append(callback)

    def _notify(self, event: str, *args, **kwargs):
        """Notify registered callbacks."""
        for callback in self._callbacks.get(event, []):
            try:
                callback(*args, **kwargs)
            except Exception:
                pass  # Silently ignore callback errors

    # ==================== Utility ====================

    def reset(self):
        """Reset the registry (for testing)."""
        self.stop_all()
        self._strategies.clear()
        self._running.clear()
        self._id_counter = 0
        # Don't clear callbacks - they're usually set up once

    def summary(self) -> Dict:
        """Get registry summary."""
        return {
            "registered_strategies": len(self._strategies),
            "running_strategies": len(self._running),
            "strategies": [info.to_dict() for info in self._strategies.values()],
            "running": [r.to_dict() for r in self._running.values()]
        }


# Decorator for easy registration
def register_strategy(
    name: str,
    description: str = "",
    author: str = "",
    version: str = "1.0.0",
    tags: Optional[List[str]] = None,
    default_params: Optional[Dict] = None
):
    """
    Decorator to register a strategy class.

    Usage:
        @register_strategy("my_strategy", description="My custom strategy")
        class MyStrategy(Strategy):
            ...
    """
    def decorator(cls: Type[Strategy]) -> Type[Strategy]:
        registry = StrategyRegistry()
        registry.register(
            name=name,
            strategy_class=cls,
            description=description,
            author=author,
            version=version,
            tags=tags,
            default_params=default_params
        )
        return cls
    return decorator
