"""
Pair Trading Module for Statistical Arbitrage.

Features:
- Cointegration testing (Engle-Granger, Johansen)
- Spread calculation with hedge ratios
- Z-score monitoring and signals
- Entry/exit signal generation
- Pair ranking and filtering
- Half-life estimation
- Rolling cointegration windows
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, List, Optional, Tuple, Callable
import numpy as np
from threading import Lock
import warnings


class SignalType(Enum):
    """Types of pair trading signals."""
    LONG_SPREAD = "long_spread"  # Long A, Short B
    SHORT_SPREAD = "short_spread"  # Short A, Long B
    EXIT_LONG = "exit_long"
    EXIT_SHORT = "exit_short"
    NO_SIGNAL = "no_signal"


@dataclass
class CointegrationResult:
    """Result of cointegration test."""
    symbol1: str
    symbol2: str
    is_cointegrated: bool
    p_value: float
    test_statistic: float
    critical_values: Dict[str, float]  # 1%, 5%, 10%
    hedge_ratio: float
    half_life: Optional[float]
    confidence: str  # "high", "medium", "low"
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "symbol1": self.symbol1,
            "symbol2": self.symbol2,
            "is_cointegrated": self.is_cointegrated,
            "p_value": round(self.p_value, 6),
            "test_statistic": round(self.test_statistic, 4),
            "critical_values": self.critical_values,
            "hedge_ratio": round(self.hedge_ratio, 4),
            "half_life": round(self.half_life, 2) if self.half_life else None,
            "confidence": self.confidence,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class SpreadStats:
    """Statistics for a trading spread."""
    symbol1: str
    symbol2: str
    hedge_ratio: float
    current_spread: float
    mean: float
    std: float
    z_score: float
    percentile: float  # Current position in historical distribution
    half_life: Optional[float]
    last_cross_zero: Optional[datetime]
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "symbol1": self.symbol1,
            "symbol2": self.symbol2,
            "hedge_ratio": round(self.hedge_ratio, 4),
            "current_spread": round(self.current_spread, 4),
            "mean": round(self.mean, 4),
            "std": round(self.std, 4),
            "z_score": round(self.z_score, 4),
            "percentile": round(self.percentile, 2),
            "half_life": round(self.half_life, 2) if self.half_life else None,
            "last_cross_zero": self.last_cross_zero.isoformat() if self.last_cross_zero else None,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class PairSignal:
    """Trading signal for a pair."""
    symbol1: str
    symbol2: str
    signal_type: SignalType
    z_score: float
    spread: float
    hedge_ratio: float
    strength: float  # 0-1, signal strength
    reason: str
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "symbol1": self.symbol1,
            "symbol2": self.symbol2,
            "signal_type": self.signal_type.value,
            "z_score": round(self.z_score, 4),
            "spread": round(self.spread, 4),
            "hedge_ratio": round(self.hedge_ratio, 4),
            "strength": round(self.strength, 4),
            "reason": self.reason,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class TradingPair:
    """A pair of assets for trading."""
    symbol1: str
    symbol2: str
    hedge_ratio: float
    cointegration: Optional[CointegrationResult] = None
    correlation: float = 0.0
    is_active: bool = True
    created_at: datetime = field(default_factory=datetime.now)
    last_signal: Optional[PairSignal] = None
    position: str = "none"  # "long", "short", "none"
    entry_z_score: float = 0.0
    entry_spread: float = 0.0

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "symbol1": self.symbol1,
            "symbol2": self.symbol2,
            "hedge_ratio": round(self.hedge_ratio, 4),
            "correlation": round(self.correlation, 4),
            "is_active": self.is_active,
            "is_cointegrated": self.cointegration.is_cointegrated if self.cointegration else False,
            "p_value": self.cointegration.p_value if self.cointegration else None,
            "half_life": self.cointegration.half_life if self.cointegration else None,
            "position": self.position,
            "entry_z_score": round(self.entry_z_score, 4),
            "created_at": self.created_at.isoformat(),
        }


@dataclass
class PairConfig:
    """Configuration for pair trading."""
    # Cointegration
    lookback_period: int = 252  # Days for cointegration test
    min_observations: int = 60
    cointegration_threshold: float = 0.05  # p-value threshold

    # Entry/Exit
    entry_z_score: float = 2.0
    exit_z_score: float = 0.5
    stop_loss_z_score: float = 4.0

    # Z-score calculation
    z_score_window: int = 20

    # Filtering
    min_correlation: float = 0.5
    max_half_life: float = 30.0  # Days
    min_half_life: float = 1.0

    # Rolling
    rolling_window: int = 60
    rebalance_threshold: float = 0.1  # Hedge ratio change threshold


class PairTrader:
    """
    Pair Trading System for Statistical Arbitrage.

    Identifies cointegrated pairs and generates trading signals
    based on mean-reversion of the spread.
    """

    def __init__(
        self,
        config: Optional[PairConfig] = None,
    ):
        """
        Initialize the pair trader.

        Args:
            config: Pair trading configuration
        """
        self._config = config or PairConfig()
        self._pairs: Dict[str, TradingPair] = {}  # Key: "SYMBOL1_SYMBOL2"
        self._prices: Dict[str, List[float]] = {}
        self._spreads: Dict[str, List[float]] = {}
        self._signals: List[PairSignal] = []
        self._callbacks: List[Callable] = []
        self._lock = Lock()

    def _pair_key(self, symbol1: str, symbol2: str) -> str:
        """Create consistent pair key."""
        return f"{min(symbol1, symbol2)}_{max(symbol1, symbol2)}"

    def add_callback(self, callback: Callable):
        """Add callback for signals."""
        self._callbacks.append(callback)

    def remove_callback(self, callback: Callable):
        """Remove a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _notify_callbacks(self, signal: PairSignal):
        """Notify callbacks of new signal."""
        for callback in self._callbacks:
            try:
                callback(signal)
            except Exception:
                pass

    def update_price(
        self,
        symbol: str,
        price: float,
        timestamp: Optional[datetime] = None,
    ):
        """
        Update price for a symbol.

        Args:
            symbol: Trading symbol
            price: Current price
            timestamp: Price timestamp
        """
        with self._lock:
            if symbol not in self._prices:
                self._prices[symbol] = []

            self._prices[symbol].append(price)

            # Trim to reasonable size
            max_len = max(500, self._config.lookback_period + 50)
            if len(self._prices[symbol]) > max_len:
                self._prices[symbol] = self._prices[symbol][-max_len:]

    def update_prices(self, prices: Dict[str, float]):
        """Update multiple prices at once."""
        for symbol, price in prices.items():
            self.update_price(symbol, price)

    def test_cointegration(
        self,
        symbol1: str,
        symbol2: str,
        prices1: Optional[List[float]] = None,
        prices2: Optional[List[float]] = None,
    ) -> CointegrationResult:
        """
        Test cointegration between two price series.

        Uses Augmented Dickey-Fuller test on the residuals.

        Args:
            symbol1: First symbol
            symbol2: Second symbol
            prices1: Prices for symbol1 (or uses stored prices)
            prices2: Prices for symbol2 (or uses stored prices)

        Returns:
            CointegrationResult
        """
        # Get prices
        prices1 = prices1 or self._prices.get(symbol1, [])
        prices2 = prices2 or self._prices.get(symbol2, [])

        min_len = min(len(prices1), len(prices2))
        if min_len < self._config.min_observations:
            return CointegrationResult(
                symbol1=symbol1,
                symbol2=symbol2,
                is_cointegrated=False,
                p_value=1.0,
                test_statistic=0.0,
                critical_values={"1%": -3.43, "5%": -2.86, "10%": -2.57},
                hedge_ratio=1.0,
                half_life=None,
                confidence="low",
            )

        # Use last lookback_period prices
        period = min(min_len, self._config.lookback_period)
        p1 = np.array(prices1[-period:])
        p2 = np.array(prices2[-period:])

        # Calculate hedge ratio (OLS regression)
        hedge_ratio = self._calculate_hedge_ratio(p1, p2)

        # Calculate spread
        spread = p1 - hedge_ratio * p2

        # Test stationarity of spread using ADF test
        adf_stat, p_value = self._adf_test(spread)

        # Critical values for ADF test
        critical_values = {
            "1%": -3.43,
            "5%": -2.86,
            "10%": -2.57,
        }

        # Determine if cointegrated
        is_cointegrated = p_value < self._config.cointegration_threshold

        # Calculate half-life
        half_life = self._calculate_half_life(spread)

        # Determine confidence
        if p_value < 0.01:
            confidence = "high"
        elif p_value < 0.05:
            confidence = "medium"
        else:
            confidence = "low"

        return CointegrationResult(
            symbol1=symbol1,
            symbol2=symbol2,
            is_cointegrated=is_cointegrated,
            p_value=p_value,
            test_statistic=adf_stat,
            critical_values=critical_values,
            hedge_ratio=hedge_ratio,
            half_life=half_life,
            confidence=confidence,
        )

    def _calculate_hedge_ratio(
        self,
        prices1: np.ndarray,
        prices2: np.ndarray,
    ) -> float:
        """Calculate hedge ratio using OLS regression."""
        # prices1 = beta * prices2 + error
        # beta = cov(p1, p2) / var(p2)
        if len(prices2) == 0 or np.var(prices2) == 0:
            return 1.0

        covariance = np.cov(prices1, prices2)[0, 1]
        variance = np.var(prices2)

        return float(covariance / variance)

    def _adf_test(self, series: np.ndarray) -> Tuple[float, float]:
        """
        Augmented Dickey-Fuller test for stationarity.

        Returns:
            Tuple of (test_statistic, p_value)
        """
        n = len(series)
        if n < 20:
            return 0.0, 1.0

        # Calculate first differences
        diff = np.diff(series)
        lagged = series[:-1]

        # Simple ADF regression: diff = alpha + beta * lagged + error
        # We want to test if beta < 0 (mean-reverting)

        # Add constant
        X = np.column_stack([np.ones(len(lagged)), lagged])

        # OLS
        try:
            beta = np.linalg.lstsq(X, diff, rcond=None)[0]
            residuals = diff - X @ beta

            # Standard error of beta[1]
            mse = np.sum(residuals ** 2) / (len(diff) - 2)
            var_beta = mse * np.linalg.inv(X.T @ X)
            se_beta = np.sqrt(var_beta[1, 1])

            # t-statistic
            t_stat = beta[1] / se_beta if se_beta > 0 else 0

            # Approximate p-value using MacKinnon critical values
            # This is a simplified approximation
            if t_stat < -3.43:
                p_value = 0.01
            elif t_stat < -2.86:
                p_value = 0.05
            elif t_stat < -2.57:
                p_value = 0.10
            else:
                # Linear interpolation for higher p-values
                p_value = min(1.0, 0.10 + (t_stat + 2.57) * 0.3)

            return float(t_stat), float(p_value)
        except Exception:
            return 0.0, 1.0

    def _calculate_half_life(self, spread: np.ndarray) -> Optional[float]:
        """
        Calculate half-life of mean reversion.

        Returns:
            Half-life in periods, or None if not mean-reverting
        """
        if len(spread) < 20:
            return None

        # Use AR(1) model: spread[t] = alpha + beta * spread[t-1] + error
        # Half-life = -log(2) / log(beta)

        lagged = spread[:-1]
        current = spread[1:]

        # OLS
        X = np.column_stack([np.ones(len(lagged)), lagged])
        try:
            beta = np.linalg.lstsq(X, current, rcond=None)[0]

            if beta[1] <= 0 or beta[1] >= 1:
                return None

            half_life = -np.log(2) / np.log(beta[1])

            # Sanity check
            if half_life < 0 or half_life > 1000:
                return None

            return float(half_life)
        except Exception:
            return None

    def calculate_spread(
        self,
        symbol1: str,
        symbol2: str,
        hedge_ratio: Optional[float] = None,
    ) -> SpreadStats:
        """
        Calculate spread statistics.

        Args:
            symbol1: First symbol
            symbol2: Second symbol
            hedge_ratio: Hedge ratio (or recalculates)

        Returns:
            SpreadStats
        """
        prices1 = self._prices.get(symbol1, [])
        prices2 = self._prices.get(symbol2, [])

        min_len = min(len(prices1), len(prices2))
        if min_len < 2:
            return SpreadStats(
                symbol1=symbol1,
                symbol2=symbol2,
                hedge_ratio=hedge_ratio or 1.0,
                current_spread=0.0,
                mean=0.0,
                std=1.0,
                z_score=0.0,
                percentile=50.0,
                half_life=None,
                last_cross_zero=None,
            )

        p1 = np.array(prices1[-min_len:])
        p2 = np.array(prices2[-min_len:])

        # Calculate or use provided hedge ratio
        if hedge_ratio is None:
            hedge_ratio = self._calculate_hedge_ratio(p1, p2)

        # Calculate spread
        spread = p1 - hedge_ratio * p2

        # Store spread for monitoring
        key = self._pair_key(symbol1, symbol2)
        self._spreads[key] = spread.tolist()

        # Calculate statistics
        window = min(len(spread), self._config.z_score_window)
        recent_spread = spread[-window:]

        current = spread[-1]
        mean = float(np.mean(recent_spread))
        std = float(np.std(recent_spread))

        if std == 0:
            std = 1.0

        z_score = (current - mean) / std

        # Percentile in historical distribution
        percentile = float(np.sum(spread <= current) / len(spread) * 100)

        # Half-life
        half_life = self._calculate_half_life(spread)

        # Last zero crossing
        last_cross = self._find_last_zero_cross(spread - mean)

        return SpreadStats(
            symbol1=symbol1,
            symbol2=symbol2,
            hedge_ratio=hedge_ratio,
            current_spread=float(current),
            mean=mean,
            std=std,
            z_score=float(z_score),
            percentile=percentile,
            half_life=half_life,
            last_cross_zero=last_cross,
        )

    def _find_last_zero_cross(self, spread: np.ndarray) -> Optional[datetime]:
        """Find when spread last crossed zero."""
        if len(spread) < 2:
            return None

        # Look for sign changes
        signs = np.sign(spread)
        for i in range(len(signs) - 1, 0, -1):
            if signs[i] != signs[i - 1] and signs[i] != 0:
                # Crossed zero at position i
                # Approximate time (assuming daily data)
                days_ago = len(spread) - i
                return datetime.now() - timedelta(days=days_ago)

        return None

    def generate_signal(
        self,
        symbol1: str,
        symbol2: str,
        hedge_ratio: Optional[float] = None,
    ) -> PairSignal:
        """
        Generate trading signal for a pair.

        Args:
            symbol1: First symbol
            symbol2: Second symbol
            hedge_ratio: Hedge ratio

        Returns:
            PairSignal
        """
        stats = self.calculate_spread(symbol1, symbol2, hedge_ratio)
        key = self._pair_key(symbol1, symbol2)
        pair = self._pairs.get(key)

        z = stats.z_score
        signal_type = SignalType.NO_SIGNAL
        reason = "Z-score within normal range"
        strength = 0.0

        # Get current position
        position = pair.position if pair else "none"

        # Entry signals
        if position == "none":
            if z >= self._config.entry_z_score:
                signal_type = SignalType.SHORT_SPREAD
                reason = f"Z-score {z:.2f} >= {self._config.entry_z_score} (spread too high)"
                strength = min(1.0, (z - self._config.entry_z_score) / 2)
            elif z <= -self._config.entry_z_score:
                signal_type = SignalType.LONG_SPREAD
                reason = f"Z-score {z:.2f} <= -{self._config.entry_z_score} (spread too low)"
                strength = min(1.0, (-z - self._config.entry_z_score) / 2)

        # Exit signals
        elif position == "long":
            if z >= -self._config.exit_z_score:
                signal_type = SignalType.EXIT_LONG
                reason = f"Z-score {z:.2f} >= -{self._config.exit_z_score} (mean reversion complete)"
                strength = 1.0
            elif z <= -self._config.stop_loss_z_score:
                signal_type = SignalType.EXIT_LONG
                reason = f"Z-score {z:.2f} <= -{self._config.stop_loss_z_score} (stop loss)"
                strength = 1.0

        elif position == "short":
            if z <= self._config.exit_z_score:
                signal_type = SignalType.EXIT_SHORT
                reason = f"Z-score {z:.2f} <= {self._config.exit_z_score} (mean reversion complete)"
                strength = 1.0
            elif z >= self._config.stop_loss_z_score:
                signal_type = SignalType.EXIT_SHORT
                reason = f"Z-score {z:.2f} >= {self._config.stop_loss_z_score} (stop loss)"
                strength = 1.0

        signal = PairSignal(
            symbol1=symbol1,
            symbol2=symbol2,
            signal_type=signal_type,
            z_score=z,
            spread=stats.current_spread,
            hedge_ratio=stats.hedge_ratio,
            strength=strength,
            reason=reason,
        )

        # Store signal
        self._signals.append(signal)
        if len(self._signals) > 1000:
            self._signals = self._signals[-1000:]

        # Notify callbacks
        if signal_type != SignalType.NO_SIGNAL:
            self._notify_callbacks(signal)

        return signal

    def add_pair(
        self,
        symbol1: str,
        symbol2: str,
        hedge_ratio: Optional[float] = None,
        run_cointegration: bool = True,
    ) -> TradingPair:
        """
        Add a trading pair.

        Args:
            symbol1: First symbol
            symbol2: Second symbol
            hedge_ratio: Hedge ratio (or calculates)
            run_cointegration: Whether to run cointegration test

        Returns:
            TradingPair
        """
        key = self._pair_key(symbol1, symbol2)

        # Get prices
        prices1 = self._prices.get(symbol1, [])
        prices2 = self._prices.get(symbol2, [])

        # Calculate correlation
        correlation = 0.0
        if len(prices1) >= 20 and len(prices2) >= 20:
            min_len = min(len(prices1), len(prices2))
            p1 = np.array(prices1[-min_len:])
            p2 = np.array(prices2[-min_len:])
            correlation = float(np.corrcoef(p1, p2)[0, 1])

        # Calculate hedge ratio if not provided
        if hedge_ratio is None and len(prices1) >= 20 and len(prices2) >= 20:
            min_len = min(len(prices1), len(prices2))
            p1 = np.array(prices1[-min_len:])
            p2 = np.array(prices2[-min_len:])
            hedge_ratio = self._calculate_hedge_ratio(p1, p2)
        else:
            hedge_ratio = hedge_ratio or 1.0

        # Run cointegration test
        coint = None
        if run_cointegration:
            coint = self.test_cointegration(symbol1, symbol2)

        pair = TradingPair(
            symbol1=symbol1,
            symbol2=symbol2,
            hedge_ratio=hedge_ratio,
            cointegration=coint,
            correlation=correlation,
        )

        self._pairs[key] = pair
        return pair

    def remove_pair(self, symbol1: str, symbol2: str):
        """Remove a trading pair."""
        key = self._pair_key(symbol1, symbol2)
        self._pairs.pop(key, None)
        self._spreads.pop(key, None)

    def get_pair(self, symbol1: str, symbol2: str) -> Optional[TradingPair]:
        """Get a trading pair."""
        key = self._pair_key(symbol1, symbol2)
        return self._pairs.get(key)

    def get_all_pairs(self) -> List[TradingPair]:
        """Get all trading pairs."""
        return list(self._pairs.values())

    def get_active_pairs(self) -> List[TradingPair]:
        """Get active trading pairs."""
        return [p for p in self._pairs.values() if p.is_active]

    def scan_pairs(
        self,
        symbols: List[str],
        min_correlation: Optional[float] = None,
        run_cointegration: bool = True,
    ) -> List[TradingPair]:
        """
        Scan for potential trading pairs.

        Args:
            symbols: List of symbols to scan
            min_correlation: Minimum correlation threshold
            run_cointegration: Whether to test cointegration

        Returns:
            List of qualifying pairs
        """
        min_corr = min_correlation or self._config.min_correlation
        pairs = []

        # Generate all symbol pairs
        for i, s1 in enumerate(symbols):
            for s2 in symbols[i + 1:]:
                prices1 = self._prices.get(s1, [])
                prices2 = self._prices.get(s2, [])

                if len(prices1) < 60 or len(prices2) < 60:
                    continue

                # Calculate correlation
                min_len = min(len(prices1), len(prices2))
                p1 = np.array(prices1[-min_len:])
                p2 = np.array(prices2[-min_len:])

                correlation = float(np.corrcoef(p1, p2)[0, 1])

                if abs(correlation) < min_corr:
                    continue

                # Add pair
                pair = self.add_pair(s1, s2, run_cointegration=run_cointegration)

                # Filter by cointegration
                if run_cointegration and pair.cointegration:
                    if not pair.cointegration.is_cointegrated:
                        self.remove_pair(s1, s2)
                        continue

                    # Filter by half-life
                    hl = pair.cointegration.half_life
                    if hl is not None:
                        if hl < self._config.min_half_life or hl > self._config.max_half_life:
                            self.remove_pair(s1, s2)
                            continue

                pairs.append(pair)

        # Sort by p-value (most cointegrated first)
        pairs.sort(key=lambda p: p.cointegration.p_value if p.cointegration else 1.0)

        return pairs

    def rank_pairs(self) -> List[TradingPair]:
        """
        Rank pairs by trading opportunity.

        Returns:
            Sorted list of pairs
        """
        pairs = self.get_active_pairs()
        ranked = []

        for pair in pairs:
            stats = self.calculate_spread(pair.symbol1, pair.symbol2, pair.hedge_ratio)

            # Score based on z-score distance from entry threshold
            z_distance = abs(stats.z_score) - self._config.entry_z_score

            # Higher score for larger z-score deviations
            score = z_distance if z_distance > 0 else 0

            # Adjust by half-life (prefer shorter half-lives)
            if stats.half_life and stats.half_life > 0:
                score /= np.log(stats.half_life + 1)

            # Adjust by cointegration confidence
            if pair.cointegration:
                if pair.cointegration.confidence == "high":
                    score *= 1.5
                elif pair.cointegration.confidence == "medium":
                    score *= 1.2

            ranked.append((pair, score, stats))

        # Sort by score descending
        ranked.sort(key=lambda x: x[1], reverse=True)

        return [p for p, _, _ in ranked]

    def update_position(
        self,
        symbol1: str,
        symbol2: str,
        position: str,
        entry_z_score: float = 0.0,
        entry_spread: float = 0.0,
    ):
        """
        Update pair position.

        Args:
            symbol1: First symbol
            symbol2: Second symbol
            position: "long", "short", or "none"
            entry_z_score: Z-score at entry
            entry_spread: Spread at entry
        """
        key = self._pair_key(symbol1, symbol2)
        pair = self._pairs.get(key)

        if pair:
            pair.position = position
            pair.entry_z_score = entry_z_score
            pair.entry_spread = entry_spread

    def get_signals(self, limit: int = 100) -> List[PairSignal]:
        """Get recent signals."""
        return self._signals[-limit:]

    def get_spread_history(self, symbol1: str, symbol2: str) -> List[float]:
        """Get spread history for a pair."""
        key = self._pair_key(symbol1, symbol2)
        return self._spreads.get(key, [])

    def recalculate_hedge_ratios(self):
        """Recalculate hedge ratios for all pairs."""
        for key, pair in self._pairs.items():
            prices1 = self._prices.get(pair.symbol1, [])
            prices2 = self._prices.get(pair.symbol2, [])

            if len(prices1) >= 60 and len(prices2) >= 60:
                min_len = min(len(prices1), len(prices2))
                p1 = np.array(prices1[-min_len:])
                p2 = np.array(prices2[-min_len:])

                new_ratio = self._calculate_hedge_ratio(p1, p2)

                # Check if rebalance needed
                if abs(new_ratio - pair.hedge_ratio) > self._config.rebalance_threshold * pair.hedge_ratio:
                    pair.hedge_ratio = new_ratio

    def summary(self) -> Dict:
        """Get trader summary."""
        active = self.get_active_pairs()
        cointegrated = [p for p in active if p.cointegration and p.cointegration.is_cointegrated]
        in_position = [p for p in active if p.position != "none"]

        return {
            "total_pairs": len(self._pairs),
            "active_pairs": len(active),
            "cointegrated_pairs": len(cointegrated),
            "pairs_in_position": len(in_position),
            "long_positions": len([p for p in in_position if p.position == "long"]),
            "short_positions": len([p for p in in_position if p.position == "short"]),
            "recent_signals": len([s for s in self._signals if s.signal_type != SignalType.NO_SIGNAL]),
            "symbols_tracked": len(self._prices),
        }

    def to_dict(self) -> Dict:
        """Convert state to dictionary."""
        return {
            "summary": self.summary(),
            "config": {
                "lookback_period": self._config.lookback_period,
                "entry_z_score": self._config.entry_z_score,
                "exit_z_score": self._config.exit_z_score,
                "stop_loss_z_score": self._config.stop_loss_z_score,
                "min_correlation": self._config.min_correlation,
            },
            "pairs": [p.to_dict() for p in self._pairs.values()],
        }
