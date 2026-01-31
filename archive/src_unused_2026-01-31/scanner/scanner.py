"""
Market Scanner for finding trading opportunities across multiple symbols.

Features:
- Multiple scan filters (price, volume, technical, pattern)
- Setup detection (breakout, pullback, reversal, etc.)
- Real-time and batch scanning
- Ranking and scoring of results
- Alert generation
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from threading import Lock

import numpy as np


class FilterType(Enum):
    """Types of scan filters."""

    PRICE_ABOVE = "price_above"
    PRICE_BELOW = "price_below"
    PRICE_RANGE = "price_range"
    VOLUME_ABOVE = "volume_above"
    VOLUME_SURGE = "volume_surge"
    RSI_OVERSOLD = "rsi_oversold"
    RSI_OVERBOUGHT = "rsi_overbought"
    MA_CROSS_UP = "ma_cross_up"
    MA_CROSS_DOWN = "ma_cross_down"
    ABOVE_MA = "above_ma"
    BELOW_MA = "below_ma"
    NEW_HIGH = "new_high"
    NEW_LOW = "new_low"
    BREAKOUT = "breakout"
    BREAKDOWN = "breakdown"
    GAP_UP = "gap_up"
    GAP_DOWN = "gap_down"
    VOLATILITY_LOW = "volatility_low"
    VOLATILITY_HIGH = "volatility_high"
    CUSTOM = "custom"


class SetupType(Enum):
    """Types of trading setups."""

    BREAKOUT = "breakout"
    BREAKDOWN = "breakdown"
    PULLBACK_LONG = "pullback_long"
    PULLBACK_SHORT = "pullback_short"
    REVERSAL_BULLISH = "reversal_bullish"
    REVERSAL_BEARISH = "reversal_bearish"
    MOMENTUM_LONG = "momentum_long"
    MOMENTUM_SHORT = "momentum_short"
    RANGE_SUPPORT = "range_support"
    RANGE_RESISTANCE = "range_resistance"
    GAP_FILL = "gap_fill"
    SQUEEZE = "squeeze"
    CUSTOM = "custom"


@dataclass
class ScanFilter:
    """A filter for scanning."""

    filter_type: FilterType
    value: float = 0.0
    value2: float | None = None  # For range filters
    period: int = 20  # Lookback period
    enabled: bool = True
    weight: float = 1.0  # Weight for scoring
    custom_func: Callable | None = None

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "filter_type": self.filter_type.value,
            "value": self.value,
            "value2": self.value2,
            "period": self.period,
            "enabled": self.enabled,
            "weight": self.weight,
        }


@dataclass
class ScanResult:
    """Result of a scan for a symbol."""

    symbol: str
    score: float  # 0-100 score
    matched_filters: list[FilterType]
    setup_type: SetupType | None = None
    current_price: float = 0.0
    volume: float = 0.0
    change_percent: float = 0.0
    details: dict = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "symbol": self.symbol,
            "score": self.score,
            "matched_filters": [f.value for f in self.matched_filters],
            "setup_type": self.setup_type.value if self.setup_type else None,
            "current_price": self.current_price,
            "volume": self.volume,
            "change_percent": self.change_percent,
            "details": self.details,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class ScannerConfig:
    """Scanner configuration."""

    # Price data
    min_price: float = 1.0
    max_price: float = 10000.0
    min_volume: float = 100000.0

    # Technical parameters
    fast_ma: int = 10
    slow_ma: int = 30
    rsi_period: int = 14
    atr_period: int = 14
    volume_ma_period: int = 20

    # Thresholds
    rsi_oversold: float = 30.0
    rsi_overbought: float = 70.0
    volume_surge_mult: float = 2.0
    breakout_threshold: float = 0.02  # 2% above high
    gap_threshold: float = 0.01  # 1% gap

    # Scoring
    min_score: float = 50.0
    max_results: int = 50


class MarketScanner:
    """
    Market Scanner for finding trading opportunities.

    Scans multiple symbols against configurable filters and
    identifies potential trading setups.
    """

    def __init__(
        self,
        config: ScannerConfig | None = None,
    ):
        """
        Initialize the scanner.

        Args:
            config: Scanner configuration
        """
        self._config = config or ScannerConfig()

        # Price data per symbol
        self._prices: dict[str, list[float]] = {}
        self._highs: dict[str, list[float]] = {}
        self._lows: dict[str, list[float]] = {}
        self._opens: dict[str, list[float]] = {}
        self._volumes: dict[str, list[float]] = {}
        self._timestamps: dict[str, list[datetime]] = {}

        # Filters
        self._filters: list[ScanFilter] = []

        # Results
        self._last_scan: dict[str, ScanResult] = {}
        self._scan_history: list[tuple[datetime, list[ScanResult]]] = []

        # Watchlist
        self._watchlist: set[str] = set()

        # Callbacks
        self._callbacks: list[Callable] = []
        self._lock = Lock()

    def add_callback(self, callback: Callable):
        """Add callback for scan results."""
        self._callbacks.append(callback)

    def remove_callback(self, callback: Callable):
        """Remove a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _notify_callbacks(self, results: list[ScanResult]):
        """Notify callbacks of scan results."""
        for callback in self._callbacks:
            try:
                callback(results)
            except Exception:
                pass

    def add_filter(self, scan_filter: ScanFilter):
        """Add a scan filter."""
        self._filters.append(scan_filter)

    def remove_filter(self, filter_type: FilterType):
        """Remove filters of a specific type."""
        self._filters = [f for f in self._filters if f.filter_type != filter_type]

    def clear_filters(self):
        """Clear all filters."""
        self._filters = []

    def get_filters(self) -> list[ScanFilter]:
        """Get current filters."""
        return self._filters.copy()

    def add_to_watchlist(self, symbol: str):
        """Add symbol to watchlist."""
        self._watchlist.add(symbol)

    def remove_from_watchlist(self, symbol: str):
        """Remove symbol from watchlist."""
        self._watchlist.discard(symbol)

    def get_watchlist(self) -> list[str]:
        """Get watchlist symbols."""
        return list(self._watchlist)

    def update(
        self,
        symbol: str,
        price: float,
        high: float | None = None,
        low: float | None = None,
        open_price: float | None = None,
        volume: float | None = None,
        timestamp: datetime | None = None,
    ):
        """
        Update price data for a symbol.

        Args:
            symbol: Trading symbol
            price: Close price
            high: High price
            low: Low price
            open_price: Open price
            volume: Trading volume
            timestamp: Data timestamp
        """
        with self._lock:
            timestamp = timestamp or datetime.now()
            high = high if high is not None else price
            low = low if low is not None else price
            open_price = open_price if open_price is not None else price
            volume = volume if volume is not None else 0.0

            # Initialize if needed
            if symbol not in self._prices:
                self._prices[symbol] = []
                self._highs[symbol] = []
                self._lows[symbol] = []
                self._opens[symbol] = []
                self._volumes[symbol] = []
                self._timestamps[symbol] = []

            # Add data
            self._prices[symbol].append(price)
            self._highs[symbol].append(high)
            self._lows[symbol].append(low)
            self._opens[symbol].append(open_price)
            self._volumes[symbol].append(volume)
            self._timestamps[symbol].append(timestamp)

            # Trim to reasonable size
            max_len = 200
            if len(self._prices[symbol]) > max_len:
                self._prices[symbol] = self._prices[symbol][-max_len:]
                self._highs[symbol] = self._highs[symbol][-max_len:]
                self._lows[symbol] = self._lows[symbol][-max_len:]
                self._opens[symbol] = self._opens[symbol][-max_len:]
                self._volumes[symbol] = self._volumes[symbol][-max_len:]
                self._timestamps[symbol] = self._timestamps[symbol][-max_len:]

    def scan(
        self,
        symbols: list[str] | None = None,
        filters: list[ScanFilter] | None = None,
    ) -> list[ScanResult]:
        """
        Scan symbols against filters.

        Args:
            symbols: Symbols to scan (defaults to all with data)
            filters: Filters to use (defaults to registered filters)

        Returns:
            List of ScanResult sorted by score
        """
        symbols = symbols or list(self._prices.keys())
        filters = filters or self._filters

        if not filters:
            # Use default filters
            filters = self._get_default_filters()

        results = []

        for symbol in symbols:
            result = self._scan_symbol(symbol, filters)
            if result and result.score >= self._config.min_score:
                results.append(result)

        # Sort by score descending
        results.sort(key=lambda r: r.score, reverse=True)

        # Limit results
        results = results[: self._config.max_results]

        # Store results
        self._last_scan = {r.symbol: r for r in results}
        self._scan_history.append((datetime.now(), results))
        if len(self._scan_history) > 100:
            self._scan_history = self._scan_history[-100:]

        # Notify callbacks
        if results:
            self._notify_callbacks(results)

        return results

    def _get_default_filters(self) -> list[ScanFilter]:
        """Get default scan filters."""
        return [
            ScanFilter(FilterType.PRICE_ABOVE, self._config.min_price),
            ScanFilter(FilterType.PRICE_BELOW, self._config.max_price),
            ScanFilter(FilterType.VOLUME_ABOVE, self._config.min_volume),
        ]

    def _scan_symbol(
        self,
        symbol: str,
        filters: list[ScanFilter],
    ) -> ScanResult | None:
        """Scan a single symbol against filters."""
        prices = self._prices.get(symbol, [])
        if len(prices) < 2:
            return None

        highs = self._highs.get(symbol, [])
        lows = self._lows.get(symbol, [])
        opens = self._opens.get(symbol, [])
        volumes = self._volumes.get(symbol, [])

        current_price = prices[-1]
        current_volume = volumes[-1] if volumes else 0

        # Calculate change
        change_percent = 0.0
        if len(prices) >= 2 and prices[-2] != 0:
            change_percent = (prices[-1] - prices[-2]) / prices[-2] * 100

        # Apply filters
        matched_filters = []
        total_weight = 0.0
        total_score = 0.0

        for f in filters:
            if not f.enabled:
                continue

            passed, score = self._apply_filter(f, prices, highs, lows, opens, volumes)

            if passed:
                matched_filters.append(f.filter_type)
                total_score += score * f.weight
            total_weight += f.weight

        if total_weight == 0:
            return None

        final_score = (total_score / total_weight) * 100

        # Detect setup type
        setup = self._detect_setup(prices, highs, lows, volumes)

        # Build details
        details = self._calculate_details(prices, highs, lows, volumes)

        return ScanResult(
            symbol=symbol,
            score=final_score,
            matched_filters=matched_filters,
            setup_type=setup,
            current_price=current_price,
            volume=current_volume,
            change_percent=change_percent,
            details=details,
        )

    def _apply_filter(
        self,
        f: ScanFilter,
        prices: list[float],
        highs: list[float],
        lows: list[float],
        opens: list[float],
        volumes: list[float],
    ) -> tuple[bool, float]:
        """
        Apply a filter to price data.

        Returns:
            Tuple of (passed, score 0-1)
        """
        current_price = prices[-1]
        current_volume = volumes[-1] if volumes else 0

        if f.filter_type == FilterType.PRICE_ABOVE:
            passed = current_price >= f.value
            score = 1.0 if passed else 0.0
            return passed, score

        elif f.filter_type == FilterType.PRICE_BELOW:
            passed = current_price <= f.value
            score = 1.0 if passed else 0.0
            return passed, score

        elif f.filter_type == FilterType.PRICE_RANGE:
            passed = f.value <= current_price <= (f.value2 or f.value * 2)
            score = 1.0 if passed else 0.0
            return passed, score

        elif f.filter_type == FilterType.VOLUME_ABOVE:
            passed = current_volume >= f.value
            score = min(1.0, current_volume / f.value) if f.value > 0 else 0
            return passed, score

        elif f.filter_type == FilterType.VOLUME_SURGE:
            period = f.period or self._config.volume_ma_period
            if len(volumes) < period:
                return False, 0.0
            vol_ma = np.mean(volumes[-period:])
            if vol_ma == 0:
                return False, 0.0
            ratio = current_volume / vol_ma
            passed = ratio >= (f.value or self._config.volume_surge_mult)
            score = min(1.0, ratio / 3) if passed else 0.0
            return passed, score

        elif f.filter_type == FilterType.RSI_OVERSOLD:
            rsi = self._calculate_rsi(prices, f.period or self._config.rsi_period)
            if rsi is None:
                return False, 0.0
            threshold = f.value or self._config.rsi_oversold
            passed = rsi <= threshold
            score = 1.0 - (rsi / threshold) if passed else 0.0
            return passed, score

        elif f.filter_type == FilterType.RSI_OVERBOUGHT:
            rsi = self._calculate_rsi(prices, f.period or self._config.rsi_period)
            if rsi is None:
                return False, 0.0
            threshold = f.value or self._config.rsi_overbought
            passed = rsi >= threshold
            score = (rsi - threshold) / (100 - threshold) if passed else 0.0
            return passed, score

        elif f.filter_type == FilterType.ABOVE_MA:
            period = int(f.value) or self._config.slow_ma
            if len(prices) < period:
                return False, 0.0
            ma = np.mean(prices[-period:])
            passed = current_price > ma
            score = min(1.0, (current_price - ma) / ma * 10) if passed else 0.0
            return passed, score

        elif f.filter_type == FilterType.BELOW_MA:
            period = int(f.value) or self._config.slow_ma
            if len(prices) < period:
                return False, 0.0
            ma = np.mean(prices[-period:])
            passed = current_price < ma
            score = min(1.0, (ma - current_price) / ma * 10) if passed else 0.0
            return passed, score

        elif f.filter_type == FilterType.MA_CROSS_UP:
            fast = int(f.value) or self._config.fast_ma
            slow = int(f.value2) if f.value2 else self._config.slow_ma
            if len(prices) < slow + 1:
                return False, 0.0
            fast_ma = np.mean(prices[-fast:])
            slow_ma = np.mean(prices[-slow:])
            prev_fast = np.mean(prices[-fast - 1 : -1])
            prev_slow = np.mean(prices[-slow - 1 : -1])
            passed = prev_fast <= prev_slow and fast_ma > slow_ma
            score = 1.0 if passed else 0.0
            return passed, score

        elif f.filter_type == FilterType.MA_CROSS_DOWN:
            fast = int(f.value) or self._config.fast_ma
            slow = int(f.value2) if f.value2 else self._config.slow_ma
            if len(prices) < slow + 1:
                return False, 0.0
            fast_ma = np.mean(prices[-fast:])
            slow_ma = np.mean(prices[-slow:])
            prev_fast = np.mean(prices[-fast - 1 : -1])
            prev_slow = np.mean(prices[-slow - 1 : -1])
            passed = prev_fast >= prev_slow and fast_ma < slow_ma
            score = 1.0 if passed else 0.0
            return passed, score

        elif f.filter_type == FilterType.NEW_HIGH:
            period = int(f.value) or 20
            if len(highs) < period:
                return False, 0.0
            period_high = (
                max(highs[-period:-1]) if len(highs) > period else max(highs[:-1])
            )
            passed = current_price > period_high
            score = (
                min(1.0, (current_price - period_high) / period_high * 20)
                if passed
                else 0.0
            )
            return passed, score

        elif f.filter_type == FilterType.NEW_LOW:
            period = int(f.value) or 20
            if len(lows) < period:
                return False, 0.0
            period_low = min(lows[-period:-1]) if len(lows) > period else min(lows[:-1])
            passed = current_price < period_low
            score = (
                min(1.0, (period_low - current_price) / period_low * 20)
                if passed
                else 0.0
            )
            return passed, score

        elif f.filter_type == FilterType.BREAKOUT:
            period = int(f.value) or 20
            if len(highs) < period + 1:
                return False, 0.0
            resistance = max(highs[-period - 1 : -1])
            threshold = resistance * (1 + self._config.breakout_threshold)
            passed = current_price > threshold
            score = (
                min(1.0, (current_price - resistance) / resistance * 10)
                if passed
                else 0.0
            )
            return passed, score

        elif f.filter_type == FilterType.BREAKDOWN:
            period = int(f.value) or 20
            if len(lows) < period + 1:
                return False, 0.0
            support = min(lows[-period - 1 : -1])
            threshold = support * (1 - self._config.breakout_threshold)
            passed = current_price < threshold
            score = (
                min(1.0, (support - current_price) / support * 10) if passed else 0.0
            )
            return passed, score

        elif f.filter_type == FilterType.GAP_UP:
            if len(prices) < 2 or len(opens) < 1:
                return False, 0.0
            prev_close = prices[-2]
            current_open = opens[-1]
            gap_pct = (current_open - prev_close) / prev_close
            passed = gap_pct >= self._config.gap_threshold
            score = min(1.0, gap_pct * 10) if passed else 0.0
            return passed, score

        elif f.filter_type == FilterType.GAP_DOWN:
            if len(prices) < 2 or len(opens) < 1:
                return False, 0.0
            prev_close = prices[-2]
            current_open = opens[-1]
            gap_pct = (prev_close - current_open) / prev_close
            passed = gap_pct >= self._config.gap_threshold
            score = min(1.0, gap_pct * 10) if passed else 0.0
            return passed, score

        elif f.filter_type == FilterType.VOLATILITY_LOW:
            atr = self._calculate_atr(prices, highs, lows, f.period or 14)
            if atr is None:
                return False, 0.0
            atr_pct = atr / current_price * 100
            passed = atr_pct <= (f.value or 1.0)  # Default 1%
            score = 1.0 - min(1.0, atr_pct) if passed else 0.0
            return passed, score

        elif f.filter_type == FilterType.VOLATILITY_HIGH:
            atr = self._calculate_atr(prices, highs, lows, f.period or 14)
            if atr is None:
                return False, 0.0
            atr_pct = atr / current_price * 100
            passed = atr_pct >= (f.value or 3.0)  # Default 3%
            score = min(1.0, atr_pct / 5) if passed else 0.0
            return passed, score

        elif f.filter_type == FilterType.CUSTOM and f.custom_func:
            try:
                passed, score = f.custom_func(prices, highs, lows, volumes)
                return passed, score
            except Exception:
                return False, 0.0

        return False, 0.0

    def _calculate_rsi(self, prices: list[float], period: int) -> float | None:
        """Calculate RSI."""
        if len(prices) < period + 1:
            return None

        deltas = np.diff(prices[-(period + 1) :])
        gains = np.where(deltas > 0, deltas, 0)
        losses = np.where(deltas < 0, -deltas, 0)

        avg_gain = np.mean(gains)
        avg_loss = np.mean(losses)

        if avg_loss == 0:
            return 100.0

        rs = avg_gain / avg_loss
        return 100 - (100 / (1 + rs))

    def _calculate_atr(
        self,
        prices: list[float],
        highs: list[float],
        lows: list[float],
        period: int,
    ) -> float | None:
        """Calculate ATR."""
        if len(prices) < period + 1:
            return None

        true_ranges = []
        for i in range(-period, 0):
            high = highs[i]
            low = lows[i]
            prev_close = prices[i - 1]
            tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
            true_ranges.append(tr)

        return float(np.mean(true_ranges))

    def _detect_setup(
        self,
        prices: list[float],
        highs: list[float],
        lows: list[float],
        volumes: list[float],
    ) -> SetupType | None:
        """Detect trading setup type."""
        if len(prices) < 21:
            return None

        current = prices[-1]
        prev = prices[-2]

        # Calculate indicators
        sma20 = np.mean(prices[-20:])
        sma50 = np.mean(prices[-50:]) if len(prices) >= 50 else sma20

        # Exclude current bar from high/low to properly detect breakouts
        high20 = max(highs[-21:-1])
        low20 = min(lows[-21:-1])

        rsi = self._calculate_rsi(prices, 14)

        # Detect setups
        # Breakout
        if current > high20 * 1.02:
            return SetupType.BREAKOUT

        # Breakdown
        if current < low20 * 0.98:
            return SetupType.BREAKDOWN

        # Pullback to moving average (long)
        if current > sma50 and abs(current - sma20) / sma20 < 0.01 and prev > current:
            # Coming down
            return SetupType.PULLBACK_LONG

        # Pullback (short)
        if current < sma50 and abs(current - sma20) / sma20 < 0.01 and prev < current:
            # Coming up
            return SetupType.PULLBACK_SHORT

        # Reversal bullish
        if rsi and rsi < 30 and current > prev:
            return SetupType.REVERSAL_BULLISH

        # Reversal bearish
        if rsi and rsi > 70 and current < prev:
            return SetupType.REVERSAL_BEARISH

        # Momentum long
        if current > sma20 > sma50 and current > prev:
            return SetupType.MOMENTUM_LONG

        # Momentum short
        if current < sma20 < sma50 and current < prev:
            return SetupType.MOMENTUM_SHORT

        return None

    def _calculate_details(
        self,
        prices: list[float],
        highs: list[float],
        lows: list[float],
        volumes: list[float],
    ) -> dict:
        """Calculate additional details for scan result."""
        details = {}

        if len(prices) >= 20:
            details["sma20"] = float(np.mean(prices[-20:]))
            details["high20"] = float(max(highs[-20:]))
            details["low20"] = float(min(lows[-20:]))

        if len(prices) >= 50:
            details["sma50"] = float(np.mean(prices[-50:]))

        rsi = self._calculate_rsi(prices, 14)
        if rsi:
            details["rsi"] = float(rsi)

        atr = self._calculate_atr(prices, highs, lows, 14)
        if atr:
            details["atr"] = float(atr)
            details["atr_pct"] = float(atr / prices[-1] * 100)

        if volumes:
            details["avg_volume"] = float(
                np.mean(volumes[-20:]) if len(volumes) >= 20 else np.mean(volumes)
            )
            details["volume_ratio"] = (
                float(volumes[-1] / details["avg_volume"])
                if details["avg_volume"] > 0
                else 0
            )

        return details

    def scan_for_setup(
        self,
        setup_type: SetupType,
        symbols: list[str] | None = None,
    ) -> list[ScanResult]:
        """
        Scan for a specific setup type.

        Args:
            setup_type: The setup to look for
            symbols: Symbols to scan

        Returns:
            List of matching results
        """
        symbols = symbols or list(self._prices.keys())
        results = []

        for symbol in symbols:
            prices = self._prices.get(symbol, [])
            highs = self._highs.get(symbol, [])
            lows = self._lows.get(symbol, [])
            volumes = self._volumes.get(symbol, [])

            if len(prices) < 21:
                continue

            detected = self._detect_setup(prices, highs, lows, volumes)
            if detected == setup_type:
                details = self._calculate_details(prices, highs, lows, volumes)
                results.append(
                    ScanResult(
                        symbol=symbol,
                        score=75.0,  # Fixed score for setup match
                        matched_filters=[],
                        setup_type=setup_type,
                        current_price=prices[-1],
                        volume=volumes[-1] if volumes else 0,
                        change_percent=(prices[-1] - prices[-2]) / prices[-2] * 100
                        if len(prices) >= 2
                        else 0,
                        details=details,
                    )
                )

        return results

    def get_last_results(self) -> dict[str, ScanResult]:
        """Get last scan results."""
        return self._last_scan.copy()

    def get_result(self, symbol: str) -> ScanResult | None:
        """Get last result for a specific symbol."""
        return self._last_scan.get(symbol)

    def get_scan_history(
        self, limit: int = 10
    ) -> list[tuple[datetime, list[ScanResult]]]:
        """Get scan history."""
        return self._scan_history[-limit:]

    def get_symbols(self) -> list[str]:
        """Get all tracked symbols."""
        return list(self._prices.keys())

    def clear_symbol(self, symbol: str):
        """Clear data for a symbol."""
        with self._lock:
            self._prices.pop(symbol, None)
            self._highs.pop(symbol, None)
            self._lows.pop(symbol, None)
            self._opens.pop(symbol, None)
            self._volumes.pop(symbol, None)
            self._timestamps.pop(symbol, None)
            self._last_scan.pop(symbol, None)

    def to_dict(self) -> dict:
        """Convert scanner state to dictionary."""
        return {
            "symbols": len(self.get_symbols()),
            "filters": [f.to_dict() for f in self._filters],
            "watchlist": list(self._watchlist),
            "last_scan_count": len(self._last_scan),
            "config": {
                "min_price": self._config.min_price,
                "max_price": self._config.max_price,
                "min_volume": self._config.min_volume,
                "min_score": self._config.min_score,
            },
        }
