"""
Liquidity Analyzer
==================
Analyze market liquidity and estimate execution costs.

Features:
- Bid/ask spread analysis
- Slippage estimation
- Volume profile analysis
- Market impact modeling
- Optimal execution sizing
- Liquidity scoring
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, List, Optional, Tuple
import numpy as np
from collections import deque


class LiquidityLevel(Enum):
    """Liquidity classification levels."""
    HIGHLY_LIQUID = "highly_liquid"      # Tight spreads, high volume
    LIQUID = "liquid"                     # Normal spreads, good volume
    MODERATE = "moderate"                 # Wider spreads, average volume
    ILLIQUID = "illiquid"                 # Wide spreads, low volume
    VERY_ILLIQUID = "very_illiquid"       # Very wide spreads, minimal volume


@dataclass
class Quote:
    """Market quote with bid/ask data."""
    symbol: str
    bid: float
    ask: float
    bid_size: float
    ask_size: float
    timestamp: datetime = field(default_factory=datetime.now)

    @property
    def mid_price(self) -> float:
        """Mid-point between bid and ask."""
        return (self.bid + self.ask) / 2

    @property
    def spread(self) -> float:
        """Absolute bid-ask spread."""
        return self.ask - self.bid

    @property
    def spread_bps(self) -> float:
        """Spread in basis points."""
        if self.mid_price == 0:
            return 0
        return (self.spread / self.mid_price) * 10000

    @property
    def spread_pct(self) -> float:
        """Spread as percentage."""
        if self.mid_price == 0:
            return 0
        return (self.spread / self.mid_price) * 100

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "bid": self.bid,
            "ask": self.ask,
            "bid_size": self.bid_size,
            "ask_size": self.ask_size,
            "mid_price": round(self.mid_price, 4),
            "spread": round(self.spread, 4),
            "spread_bps": round(self.spread_bps, 2),
            "timestamp": self.timestamp.isoformat()
        }


@dataclass
class OrderBookLevel:
    """Single level in order book."""
    price: float
    size: float
    order_count: int = 1


@dataclass
class OrderBook:
    """Full order book with multiple levels."""
    symbol: str
    bids: List[OrderBookLevel] = field(default_factory=list)
    asks: List[OrderBookLevel] = field(default_factory=list)
    timestamp: datetime = field(default_factory=datetime.now)

    @property
    def best_bid(self) -> Optional[float]:
        """Best bid price."""
        if not self.bids:
            return None
        return self.bids[0].price

    @property
    def best_ask(self) -> Optional[float]:
        """Best ask price."""
        if not self.asks:
            return None
        return self.asks[0].price

    @property
    def mid_price(self) -> Optional[float]:
        """Mid-point price."""
        if self.best_bid is None or self.best_ask is None:
            return None
        return (self.best_bid + self.best_ask) / 2

    @property
    def spread(self) -> Optional[float]:
        """Bid-ask spread."""
        if self.best_bid is None or self.best_ask is None:
            return None
        return self.best_ask - self.best_bid

    @property
    def total_bid_depth(self) -> float:
        """Total size on bid side."""
        return sum(level.size for level in self.bids)

    @property
    def total_ask_depth(self) -> float:
        """Total size on ask side."""
        return sum(level.size for level in self.asks)

    @property
    def imbalance(self) -> float:
        """Order book imbalance (positive = more bids)."""
        total = self.total_bid_depth + self.total_ask_depth
        if total == 0:
            return 0
        return (self.total_bid_depth - self.total_ask_depth) / total

    def depth_at_price(self, price: float, side: str = "bid") -> float:
        """Get cumulative depth at price level."""
        levels = self.bids if side == "bid" else self.asks
        depth = 0
        for level in levels:
            if side == "bid" and level.price >= price:
                depth += level.size
            elif side == "ask" and level.price <= price:
                depth += level.size
        return depth

    def vwap_for_size(self, size: float, side: str = "buy") -> Optional[float]:
        """
        Calculate VWAP to fill given size.

        Args:
            size: Order size to fill
            side: "buy" or "sell"

        Returns:
            VWAP or None if insufficient liquidity
        """
        levels = self.asks if side == "buy" else self.bids
        remaining = size
        total_value = 0.0

        for level in levels:
            fill_size = min(remaining, level.size)
            total_value += fill_size * level.price
            remaining -= fill_size
            if remaining <= 0:
                break

        if remaining > 0:
            return None  # Insufficient liquidity

        return total_value / size

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "best_bid": self.best_bid,
            "best_ask": self.best_ask,
            "mid_price": self.mid_price,
            "spread": self.spread,
            "total_bid_depth": self.total_bid_depth,
            "total_ask_depth": self.total_ask_depth,
            "imbalance": round(self.imbalance, 4),
            "bid_levels": len(self.bids),
            "ask_levels": len(self.asks),
            "timestamp": self.timestamp.isoformat()
        }


@dataclass
class SlippageEstimate:
    """Estimated slippage for an order."""
    symbol: str
    side: str  # "buy" or "sell"
    size: float
    reference_price: float  # Mid price at time of estimate
    expected_fill_price: float
    slippage_absolute: float
    slippage_bps: float
    slippage_pct: float
    market_impact: float  # Estimated permanent impact
    confidence: float  # 0-1 confidence in estimate
    method: str  # Estimation method used

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "side": self.side,
            "size": self.size,
            "reference_price": round(self.reference_price, 4),
            "expected_fill_price": round(self.expected_fill_price, 4),
            "slippage_absolute": round(self.slippage_absolute, 4),
            "slippage_bps": round(self.slippage_bps, 2),
            "slippage_pct": round(self.slippage_pct, 4),
            "market_impact": round(self.market_impact, 4),
            "confidence": round(self.confidence, 2),
            "method": self.method
        }


@dataclass
class LiquidityMetrics:
    """Comprehensive liquidity metrics for a symbol."""
    symbol: str
    spread_avg: float
    spread_bps_avg: float
    spread_std: float
    volume_avg: float
    volume_std: float
    depth_bid_avg: float
    depth_ask_avg: float
    imbalance_avg: float
    liquidity_score: float  # 0-100
    liquidity_level: LiquidityLevel
    timestamp: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "spread_avg": round(self.spread_avg, 4),
            "spread_bps_avg": round(self.spread_bps_avg, 2),
            "spread_std": round(self.spread_std, 4),
            "volume_avg": round(self.volume_avg, 2),
            "volume_std": round(self.volume_std, 2),
            "depth_bid_avg": round(self.depth_bid_avg, 2),
            "depth_ask_avg": round(self.depth_ask_avg, 2),
            "imbalance_avg": round(self.imbalance_avg, 4),
            "liquidity_score": round(self.liquidity_score, 1),
            "liquidity_level": self.liquidity_level.value,
            "timestamp": self.timestamp.isoformat()
        }


@dataclass
class VolumeProfile:
    """Volume distribution by price."""
    symbol: str
    price_levels: List[float]
    volumes: List[float]
    poc: float  # Point of control (highest volume price)
    value_area_high: float
    value_area_low: float
    total_volume: float

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "poc": round(self.poc, 4),
            "value_area_high": round(self.value_area_high, 4),
            "value_area_low": round(self.value_area_low, 4),
            "total_volume": round(self.total_volume, 2),
            "num_levels": len(self.price_levels)
        }


class LiquidityAnalyzer:
    """
    Analyze market liquidity and estimate execution costs.

    Usage:
        analyzer = LiquidityAnalyzer()

        # Add quote data
        analyzer.add_quote(Quote("AAPL", 150.00, 150.05, 100, 150))

        # Get spread analysis
        spread = analyzer.get_spread_metrics("AAPL")

        # Estimate slippage
        slippage = analyzer.estimate_slippage("AAPL", 1000, "buy")

        # Get liquidity score
        metrics = analyzer.get_liquidity_metrics("AAPL")
    """

    def __init__(
        self,
        history_size: int = 1000,
        adv_window: int = 20,
        spread_percentiles: Tuple[float, ...] = (25, 50, 75, 90, 99)
    ):
        """
        Initialize liquidity analyzer.

        Args:
            history_size: Number of quotes to keep per symbol
            adv_window: Window for ADV calculation
            spread_percentiles: Percentiles to calculate for spread
        """
        self._history_size = history_size
        self._adv_window = adv_window
        self._spread_percentiles = spread_percentiles

        # Quote history per symbol
        self._quotes: Dict[str, deque] = {}

        # Volume history per symbol
        self._volumes: Dict[str, deque] = {}

        # Order book cache
        self._order_books: Dict[str, OrderBook] = {}

        # Trade history for impact analysis
        self._trades: Dict[str, List[Dict]] = {}

    # ==================== Data Input ====================

    def add_quote(self, quote: Quote):
        """Add a quote to history."""
        symbol = quote.symbol

        if symbol not in self._quotes:
            self._quotes[symbol] = deque(maxlen=self._history_size)

        self._quotes[symbol].append(quote)

    def add_quotes(self, quotes: List[Quote]):
        """Add multiple quotes."""
        for quote in quotes:
            self.add_quote(quote)

    def add_volume(self, symbol: str, volume: float, timestamp: Optional[datetime] = None):
        """Add volume observation."""
        if symbol not in self._volumes:
            self._volumes[symbol] = deque(maxlen=self._history_size)

        self._volumes[symbol].append({
            "volume": volume,
            "timestamp": timestamp or datetime.now()
        })

    def update_order_book(self, order_book: OrderBook):
        """Update cached order book."""
        self._order_books[order_book.symbol] = order_book

    def record_trade(
        self,
        symbol: str,
        side: str,
        size: float,
        price: float,
        reference_price: float
    ):
        """Record actual trade for impact analysis."""
        if symbol not in self._trades:
            self._trades[symbol] = []

        self._trades[symbol].append({
            "side": side,
            "size": size,
            "price": price,
            "reference_price": reference_price,
            "slippage_bps": ((price - reference_price) / reference_price) * 10000
                            if side == "buy" else
                            ((reference_price - price) / reference_price) * 10000,
            "timestamp": datetime.now()
        })

        # Keep limited history
        if len(self._trades[symbol]) > self._history_size:
            self._trades[symbol] = self._trades[symbol][-self._history_size:]

    # ==================== Spread Analysis ====================

    def get_spread_metrics(self, symbol: str) -> Dict:
        """
        Get spread statistics for symbol.

        Args:
            symbol: Trading symbol

        Returns:
            Dict with spread metrics
        """
        if symbol not in self._quotes or len(self._quotes[symbol]) == 0:
            return {"symbol": symbol, "error": "No quote data"}

        quotes = list(self._quotes[symbol])
        spreads = [q.spread for q in quotes]
        spreads_bps = [q.spread_bps for q in quotes]

        result = {
            "symbol": symbol,
            "count": len(quotes),
            "spread_current": spreads[-1],
            "spread_bps_current": spreads_bps[-1],
            "spread_mean": np.mean(spreads),
            "spread_median": np.median(spreads),
            "spread_std": np.std(spreads),
            "spread_bps_mean": np.mean(spreads_bps),
            "spread_bps_median": np.median(spreads_bps),
            "spread_bps_std": np.std(spreads_bps),
        }

        # Add percentiles
        for pct in self._spread_percentiles:
            result[f"spread_p{int(pct)}"] = np.percentile(spreads, pct)
            result[f"spread_bps_p{int(pct)}"] = np.percentile(spreads_bps, pct)

        return result

    def get_spread_time_series(
        self,
        symbol: str,
        window: int = 100
    ) -> List[Dict]:
        """Get recent spread time series."""
        if symbol not in self._quotes:
            return []

        quotes = list(self._quotes[symbol])[-window:]
        return [
            {
                "timestamp": q.timestamp.isoformat(),
                "spread": q.spread,
                "spread_bps": q.spread_bps,
                "mid_price": q.mid_price
            }
            for q in quotes
        ]

    # ==================== Volume Analysis ====================

    def get_volume_metrics(self, symbol: str) -> Dict:
        """Get volume statistics for symbol."""
        if symbol not in self._volumes or len(self._volumes[symbol]) == 0:
            return {"symbol": symbol, "error": "No volume data"}

        volumes = [v["volume"] for v in self._volumes[symbol]]

        return {
            "symbol": symbol,
            "count": len(volumes),
            "volume_current": volumes[-1],
            "volume_mean": np.mean(volumes),
            "volume_median": np.median(volumes),
            "volume_std": np.std(volumes),
            "adv": np.mean(volumes[-self._adv_window:]),
            "volume_min": min(volumes),
            "volume_max": max(volumes)
        }

    def get_adv(self, symbol: str) -> float:
        """Get average daily volume."""
        if symbol not in self._volumes or len(self._volumes[symbol]) == 0:
            return 0

        volumes = [v["volume"] for v in self._volumes[symbol]]
        window = min(self._adv_window, len(volumes))
        return np.mean(volumes[-window:])

    def get_relative_volume(self, symbol: str, current_volume: float) -> float:
        """
        Get current volume relative to ADV.

        Args:
            symbol: Trading symbol
            current_volume: Current period volume

        Returns:
            Ratio of current to average volume
        """
        adv = self.get_adv(symbol)
        if adv == 0:
            return 0
        return current_volume / adv

    # ==================== Slippage Estimation ====================

    def estimate_slippage(
        self,
        symbol: str,
        size: float,
        side: str,
        method: str = "auto"
    ) -> SlippageEstimate:
        """
        Estimate slippage for a given order.

        Args:
            symbol: Trading symbol
            size: Order size
            side: "buy" or "sell"
            method: Estimation method (auto, book, historical, model)

        Returns:
            SlippageEstimate object
        """
        # Get reference price
        mid_price = self._get_mid_price(symbol)
        if mid_price is None:
            mid_price = 0

        # Auto-select method
        if method == "auto":
            if symbol in self._order_books:
                method = "book"
            elif symbol in self._trades and len(self._trades[symbol]) >= 10:
                method = "historical"
            else:
                method = "model"

        # Calculate based on method
        if method == "book":
            return self._estimate_from_book(symbol, size, side, mid_price)
        elif method == "historical":
            return self._estimate_from_history(symbol, size, side, mid_price)
        else:
            return self._estimate_from_model(symbol, size, side, mid_price)

    def _estimate_from_book(
        self,
        symbol: str,
        size: float,
        side: str,
        mid_price: float
    ) -> SlippageEstimate:
        """Estimate slippage from order book."""
        book = self._order_books.get(symbol)

        if book is None:
            return self._estimate_from_model(symbol, size, side, mid_price)

        vwap = book.vwap_for_size(size, side)

        if vwap is None:
            # Insufficient liquidity - use model with penalty
            estimate = self._estimate_from_model(symbol, size, side, mid_price)
            estimate.slippage_bps *= 2  # Double the estimate
            estimate.confidence *= 0.5
            return estimate

        slippage_abs = abs(vwap - mid_price)
        slippage_bps = (slippage_abs / mid_price) * 10000 if mid_price > 0 else 0
        slippage_pct = (slippage_abs / mid_price) * 100 if mid_price > 0 else 0

        # Estimate market impact (permanent price move)
        adv = self.get_adv(symbol) or 1000000
        participation = size / adv
        market_impact = slippage_bps * 0.3 * participation  # Rough impact estimate

        return SlippageEstimate(
            symbol=symbol,
            side=side,
            size=size,
            reference_price=mid_price,
            expected_fill_price=vwap,
            slippage_absolute=slippage_abs,
            slippage_bps=slippage_bps,
            slippage_pct=slippage_pct,
            market_impact=market_impact,
            confidence=0.8,
            method="book"
        )

    def _estimate_from_history(
        self,
        symbol: str,
        size: float,
        side: str,
        mid_price: float
    ) -> SlippageEstimate:
        """Estimate slippage from historical trades."""
        trades = self._trades.get(symbol, [])

        # Filter to same side
        same_side = [t for t in trades if t["side"] == side]

        if len(same_side) < 5:
            return self._estimate_from_model(symbol, size, side, mid_price)

        # Regression of slippage vs size
        sizes = np.array([t["size"] for t in same_side])
        slippages = np.array([t["slippage_bps"] for t in same_side])

        # Simple linear fit
        if np.std(sizes) > 0:
            slope, intercept = np.polyfit(sizes, slippages, 1)
            estimated_slippage_bps = slope * size + intercept
        else:
            estimated_slippage_bps = np.mean(slippages)

        # Ensure non-negative
        estimated_slippage_bps = max(0, estimated_slippage_bps)

        slippage_abs = (estimated_slippage_bps / 10000) * mid_price
        expected_price = mid_price + slippage_abs if side == "buy" else mid_price - slippage_abs

        return SlippageEstimate(
            symbol=symbol,
            side=side,
            size=size,
            reference_price=mid_price,
            expected_fill_price=expected_price,
            slippage_absolute=slippage_abs,
            slippage_bps=estimated_slippage_bps,
            slippage_pct=(estimated_slippage_bps / 100),
            market_impact=estimated_slippage_bps * 0.3,
            confidence=0.7,
            method="historical"
        )

    def _estimate_from_model(
        self,
        symbol: str,
        size: float,
        side: str,
        mid_price: float
    ) -> SlippageEstimate:
        """Estimate slippage using market impact model."""
        # Get spread as base
        spread_bps = self._get_spread_bps(symbol)

        # Get ADV
        adv = self.get_adv(symbol) or 1000000

        # Participation rate
        participation = size / adv

        # Square root market impact model
        # Slippage = spread/2 + impact
        # Impact proportional to sqrt(participation)
        spread_cost = spread_bps / 2
        impact_cost = 10 * np.sqrt(participation) * 10000  # 10bps per 1% participation

        estimated_slippage_bps = spread_cost + impact_cost

        slippage_abs = (estimated_slippage_bps / 10000) * mid_price
        expected_price = mid_price + slippage_abs if side == "buy" else mid_price - slippage_abs

        return SlippageEstimate(
            symbol=symbol,
            side=side,
            size=size,
            reference_price=mid_price,
            expected_fill_price=expected_price,
            slippage_absolute=slippage_abs,
            slippage_bps=estimated_slippage_bps,
            slippage_pct=(estimated_slippage_bps / 100),
            market_impact=impact_cost * 0.5,  # Half impact is permanent
            confidence=0.5,
            method="model"
        )

    # ==================== Liquidity Scoring ====================

    def get_liquidity_metrics(self, symbol: str) -> LiquidityMetrics:
        """
        Calculate comprehensive liquidity metrics.

        Args:
            symbol: Trading symbol

        Returns:
            LiquidityMetrics object
        """
        # Get spread data
        spread_metrics = self.get_spread_metrics(symbol)
        spread_avg = spread_metrics.get("spread_mean", 0.01)
        spread_bps_avg = spread_metrics.get("spread_bps_mean", 10)
        spread_std = spread_metrics.get("spread_std", 0.005)

        # Get volume data
        volume_metrics = self.get_volume_metrics(symbol)
        volume_avg = volume_metrics.get("volume_mean", 0)
        volume_std = volume_metrics.get("volume_std", 0)

        # Get depth data
        book = self._order_books.get(symbol)
        depth_bid_avg = book.total_bid_depth if book else 0
        depth_ask_avg = book.total_ask_depth if book else 0
        imbalance_avg = book.imbalance if book else 0

        # Calculate liquidity score (0-100)
        score = self._calculate_liquidity_score(
            spread_bps_avg,
            volume_avg,
            depth_bid_avg + depth_ask_avg
        )

        # Determine liquidity level
        level = self._classify_liquidity(score)

        return LiquidityMetrics(
            symbol=symbol,
            spread_avg=spread_avg,
            spread_bps_avg=spread_bps_avg,
            spread_std=spread_std,
            volume_avg=volume_avg,
            volume_std=volume_std,
            depth_bid_avg=depth_bid_avg,
            depth_ask_avg=depth_ask_avg,
            imbalance_avg=imbalance_avg,
            liquidity_score=score,
            liquidity_level=level
        )

    def _calculate_liquidity_score(
        self,
        spread_bps: float,
        volume: float,
        depth: float
    ) -> float:
        """Calculate liquidity score 0-100."""
        # Spread component (lower is better)
        if spread_bps <= 1:
            spread_score = 40
        elif spread_bps <= 5:
            spread_score = 35
        elif spread_bps <= 10:
            spread_score = 25
        elif spread_bps <= 25:
            spread_score = 15
        elif spread_bps <= 50:
            spread_score = 5
        else:
            spread_score = 0

        # Volume component
        if volume >= 10000000:
            volume_score = 35
        elif volume >= 1000000:
            volume_score = 30
        elif volume >= 100000:
            volume_score = 20
        elif volume >= 10000:
            volume_score = 10
        else:
            volume_score = 5

        # Depth component
        if depth >= 100000:
            depth_score = 25
        elif depth >= 10000:
            depth_score = 20
        elif depth >= 1000:
            depth_score = 15
        elif depth >= 100:
            depth_score = 10
        else:
            depth_score = 5

        return min(100, spread_score + volume_score + depth_score)

    def _classify_liquidity(self, score: float) -> LiquidityLevel:
        """Classify liquidity level from score."""
        if score >= 80:
            return LiquidityLevel.HIGHLY_LIQUID
        elif score >= 60:
            return LiquidityLevel.LIQUID
        elif score >= 40:
            return LiquidityLevel.MODERATE
        elif score >= 20:
            return LiquidityLevel.ILLIQUID
        else:
            return LiquidityLevel.VERY_ILLIQUID

    def compare_liquidity(self, symbols: List[str]) -> List[Dict]:
        """
        Compare liquidity across symbols.

        Args:
            symbols: List of symbols to compare

        Returns:
            List of metrics sorted by liquidity score
        """
        metrics = []
        for symbol in symbols:
            m = self.get_liquidity_metrics(symbol)
            metrics.append(m.to_dict())

        return sorted(metrics, key=lambda x: x["liquidity_score"], reverse=True)

    # ==================== Optimal Execution ====================

    def optimal_order_size(
        self,
        symbol: str,
        target_value: float,
        max_slippage_bps: float = 10,
        max_participation: float = 0.05
    ) -> Dict:
        """
        Calculate optimal order size given constraints.

        Args:
            symbol: Trading symbol
            target_value: Total value to trade
            max_slippage_bps: Maximum acceptable slippage in bps
            max_participation: Maximum participation rate (fraction of ADV)

        Returns:
            Dict with optimal sizing recommendation
        """
        mid_price = self._get_mid_price(symbol) or 100
        adv = self.get_adv(symbol) or 1000000

        # Target shares
        target_shares = target_value / mid_price

        # Constraint 1: Participation rate
        max_from_participation = adv * max_participation

        # Constraint 2: Slippage
        # Binary search for max size meeting slippage constraint
        low, high = 0, target_shares
        max_from_slippage = target_shares

        for _ in range(20):  # Binary search iterations
            test_size = (low + high) / 2
            estimate = self.estimate_slippage(symbol, test_size, "buy")

            if estimate.slippage_bps <= max_slippage_bps:
                low = test_size
            else:
                high = test_size
                max_from_slippage = test_size

        # Take minimum of constraints
        optimal_size = min(target_shares, max_from_participation, max_from_slippage)

        # Calculate number of orders needed
        num_orders = max(1, int(np.ceil(target_shares / optimal_size)))

        return {
            "symbol": symbol,
            "target_value": target_value,
            "target_shares": round(target_shares, 2),
            "optimal_size": round(optimal_size, 2),
            "num_orders": num_orders,
            "estimated_slippage_bps": self.estimate_slippage(
                symbol, optimal_size, "buy"
            ).slippage_bps,
            "participation_rate": round(optimal_size / adv * 100, 2),
            "binding_constraint": (
                "participation" if optimal_size == max_from_participation
                else "slippage" if optimal_size == max_from_slippage
                else "none"
            )
        }

    def twap_schedule(
        self,
        symbol: str,
        total_size: float,
        duration_minutes: int,
        interval_minutes: int = 5
    ) -> List[Dict]:
        """
        Generate TWAP execution schedule.

        Args:
            symbol: Trading symbol
            total_size: Total size to execute
            duration_minutes: Total execution window
            interval_minutes: Time between orders

        Returns:
            List of order schedule entries
        """
        num_intervals = duration_minutes // interval_minutes
        if num_intervals == 0:
            num_intervals = 1

        size_per_interval = total_size / num_intervals

        schedule = []
        current_time = datetime.now()

        for i in range(num_intervals):
            schedule.append({
                "interval": i + 1,
                "time": current_time.isoformat(),
                "size": round(size_per_interval, 2),
                "cumulative_size": round(size_per_interval * (i + 1), 2),
                "pct_complete": round((i + 1) / num_intervals * 100, 1)
            })
            current_time += timedelta(minutes=interval_minutes)

        return schedule

    def vwap_schedule(
        self,
        symbol: str,
        total_size: float,
        volume_profile: List[float]
    ) -> List[Dict]:
        """
        Generate VWAP execution schedule based on historical volume profile.

        Args:
            symbol: Trading symbol
            total_size: Total size to execute
            volume_profile: Historical volume by time interval

        Returns:
            List of order schedule entries
        """
        if not volume_profile:
            # Fallback to TWAP
            return self.twap_schedule(symbol, total_size, 60, 5)

        total_volume = sum(volume_profile)
        if total_volume == 0:
            return self.twap_schedule(symbol, total_size, 60, 5)

        schedule = []
        cumulative = 0

        for i, vol in enumerate(volume_profile):
            weight = vol / total_volume
            size = total_size * weight
            cumulative += size

            schedule.append({
                "interval": i + 1,
                "volume_weight": round(weight, 4),
                "size": round(size, 2),
                "cumulative_size": round(cumulative, 2),
                "pct_complete": round(cumulative / total_size * 100, 1)
            })

        return schedule

    # ==================== Volume Profile ====================

    def calculate_volume_profile(
        self,
        symbol: str,
        prices: List[float],
        volumes: List[float],
        num_bins: int = 20,
        value_area_pct: float = 0.70
    ) -> VolumeProfile:
        """
        Calculate volume profile from price/volume data.

        Args:
            symbol: Trading symbol
            prices: List of prices
            volumes: List of volumes at each price
            num_bins: Number of price bins
            value_area_pct: Percentage for value area

        Returns:
            VolumeProfile object
        """
        if len(prices) == 0 or len(volumes) == 0:
            return VolumeProfile(
                symbol=symbol,
                price_levels=[],
                volumes=[],
                poc=0,
                value_area_high=0,
                value_area_low=0,
                total_volume=0
            )

        # Create bins
        price_min = min(prices)
        price_max = max(prices)

        if price_min == price_max:
            return VolumeProfile(
                symbol=symbol,
                price_levels=[price_min],
                volumes=[sum(volumes)],
                poc=price_min,
                value_area_high=price_min,
                value_area_low=price_min,
                total_volume=sum(volumes)
            )

        bin_edges = np.linspace(price_min, price_max, num_bins + 1)
        bin_volumes = np.zeros(num_bins)

        for price, vol in zip(prices, volumes):
            bin_idx = min(
                int((price - price_min) / (price_max - price_min) * num_bins),
                num_bins - 1
            )
            bin_volumes[bin_idx] += vol

        # Point of control
        poc_idx = np.argmax(bin_volumes)
        poc = (bin_edges[poc_idx] + bin_edges[poc_idx + 1]) / 2

        # Value area
        total_vol = sum(bin_volumes)
        target_vol = total_vol * value_area_pct

        # Expand from POC
        va_low_idx = poc_idx
        va_high_idx = poc_idx
        current_vol = bin_volumes[poc_idx]

        while current_vol < target_vol and (va_low_idx > 0 or va_high_idx < num_bins - 1):
            vol_below = bin_volumes[va_low_idx - 1] if va_low_idx > 0 else 0
            vol_above = bin_volumes[va_high_idx + 1] if va_high_idx < num_bins - 1 else 0

            if vol_below >= vol_above and va_low_idx > 0:
                va_low_idx -= 1
                current_vol += bin_volumes[va_low_idx]
            elif va_high_idx < num_bins - 1:
                va_high_idx += 1
                current_vol += bin_volumes[va_high_idx]
            elif va_low_idx > 0:
                va_low_idx -= 1
                current_vol += bin_volumes[va_low_idx]
            else:
                break

        value_area_low = bin_edges[va_low_idx]
        value_area_high = bin_edges[va_high_idx + 1]

        return VolumeProfile(
            symbol=symbol,
            price_levels=[(bin_edges[i] + bin_edges[i+1])/2 for i in range(num_bins)],
            volumes=list(bin_volumes),
            poc=poc,
            value_area_high=value_area_high,
            value_area_low=value_area_low,
            total_volume=total_vol
        )

    # ==================== Helper Methods ====================

    def _get_mid_price(self, symbol: str) -> Optional[float]:
        """Get current mid price for symbol."""
        if symbol in self._order_books:
            return self._order_books[symbol].mid_price

        if symbol in self._quotes and len(self._quotes[symbol]) > 0:
            return self._quotes[symbol][-1].mid_price

        return None

    def _get_spread_bps(self, symbol: str) -> float:
        """Get current spread in bps."""
        if symbol in self._quotes and len(self._quotes[symbol]) > 0:
            return self._quotes[symbol][-1].spread_bps
        return 10  # Default assumption

    def get_symbols(self) -> List[str]:
        """Get all tracked symbols."""
        symbols = set(self._quotes.keys())
        symbols.update(self._volumes.keys())
        symbols.update(self._order_books.keys())
        symbols.update(self._trades.keys())
        return list(symbols)

    def clear(self, symbol: Optional[str] = None):
        """Clear data for symbol or all."""
        if symbol:
            self._quotes.pop(symbol, None)
            self._volumes.pop(symbol, None)
            self._order_books.pop(symbol, None)
            self._trades.pop(symbol, None)
        else:
            self._quotes.clear()
            self._volumes.clear()
            self._order_books.clear()
            self._trades.clear()

    def summary(self) -> Dict:
        """Get analyzer summary."""
        symbols = self.get_symbols()

        return {
            "symbols_tracked": len(symbols),
            "symbols": symbols[:10],  # First 10
            "total_quotes": sum(len(q) for q in self._quotes.values()),
            "total_volume_observations": sum(len(v) for v in self._volumes.values()),
            "order_books_cached": len(self._order_books),
            "trades_recorded": sum(len(t) for t in self._trades.values())
        }
