"""
Position Sizer
===============
Calculate optimal position sizes for trading.

Methods:
- Fixed Fractional: Risk a fixed % of capital per trade
- Kelly Criterion: Mathematically optimal sizing based on edge
- Volatility Targeting: Size positions to achieve target volatility
- Risk Parity: Equal risk contribution across positions
- ATR-Based: Size based on Average True Range
- Equal Weight: Simple equal allocation
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple
import numpy as np
import pandas as pd


class SizingMethod(Enum):
    """Position sizing methods."""
    FIXED_FRACTIONAL = "fixed_fractional"
    KELLY = "kelly"
    HALF_KELLY = "half_kelly"
    VOLATILITY_TARGET = "volatility_target"
    RISK_PARITY = "risk_parity"
    ATR_BASED = "atr_based"
    EQUAL_WEIGHT = "equal_weight"
    PERCENT_OF_PORTFOLIO = "percent_of_portfolio"


@dataclass
class SizingConstraints:
    """Constraints for position sizing."""
    max_position_pct: float = 0.20  # Max 20% in single position
    min_position_pct: float = 0.01  # Min 1% position
    max_positions: int = 10  # Max concurrent positions
    max_sector_pct: float = 0.40  # Max 40% in single sector
    max_correlated_pct: float = 0.50  # Max 50% in correlated assets
    min_shares: int = 1  # Minimum shares to buy
    round_to_lots: int = 1  # Round to nearest lot size
    allow_fractional: bool = False  # Allow fractional shares

    def to_dict(self) -> Dict:
        return {
            "max_position_pct": self.max_position_pct,
            "min_position_pct": self.min_position_pct,
            "max_positions": self.max_positions,
            "max_sector_pct": self.max_sector_pct,
            "max_correlated_pct": self.max_correlated_pct,
            "min_shares": self.min_shares,
            "round_to_lots": self.round_to_lots,
            "allow_fractional": self.allow_fractional
        }


@dataclass
class PositionSize:
    """Calculated position size with metadata."""
    symbol: str
    shares: float
    value: float
    weight: float  # Percent of portfolio
    method: SizingMethod
    price: float
    stop_loss: Optional[float] = None
    risk_amount: float = 0.0  # Dollar risk
    risk_percent: float = 0.0  # Percent risk
    atr: float = 0.0
    volatility: float = 0.0
    kelly_fraction: float = 0.0
    rationale: str = ""
    timestamp: datetime = field(default_factory=datetime.now)

    @property
    def shares_rounded(self) -> int:
        """Get shares rounded to integer."""
        return int(self.shares)

    def to_dict(self) -> Dict:
        return {
            "symbol": self.symbol,
            "shares": self.shares,
            "shares_rounded": self.shares_rounded,
            "value": round(self.value, 2),
            "weight": round(self.weight * 100, 2),
            "method": self.method.value,
            "price": self.price,
            "stop_loss": self.stop_loss,
            "risk_amount": round(self.risk_amount, 2),
            "risk_percent": round(self.risk_percent * 100, 2),
            "atr": round(self.atr, 4),
            "volatility": round(self.volatility, 4),
            "kelly_fraction": round(self.kelly_fraction, 4),
            "rationale": self.rationale,
            "timestamp": self.timestamp.isoformat()
        }


@dataclass
class PortfolioAllocation:
    """Complete portfolio allocation."""
    positions: List[PositionSize]
    total_value: float
    cash_remaining: float
    total_risk: float = 0.0
    diversification_score: float = 0.0
    method: SizingMethod = SizingMethod.EQUAL_WEIGHT
    timestamp: datetime = field(default_factory=datetime.now)

    @property
    def position_count(self) -> int:
        return len(self.positions)

    @property
    def invested_value(self) -> float:
        return sum(p.value for p in self.positions)

    @property
    def invested_pct(self) -> float:
        if self.total_value == 0:
            return 0.0
        return self.invested_value / self.total_value

    def get_by_symbol(self, symbol: str) -> Optional[PositionSize]:
        """Get position by symbol."""
        for p in self.positions:
            if p.symbol == symbol:
                return p
        return None

    def to_dict(self) -> Dict:
        return {
            "position_count": self.position_count,
            "total_value": round(self.total_value, 2),
            "invested_value": round(self.invested_value, 2),
            "invested_pct": round(self.invested_pct * 100, 2),
            "cash_remaining": round(self.cash_remaining, 2),
            "total_risk": round(self.total_risk, 2),
            "diversification_score": round(self.diversification_score, 4),
            "method": self.method.value,
            "positions": [p.to_dict() for p in self.positions],
            "timestamp": self.timestamp.isoformat()
        }


class PositionSizer:
    """
    Calculate optimal position sizes.

    Supports multiple sizing methods and constraints.

    Usage:
        sizer = PositionSizer(portfolio_value=100000)

        # Fixed fractional (2% risk per trade)
        size = sizer.fixed_fractional(
            symbol="AAPL",
            price=150.0,
            stop_loss=145.0,
            risk_pct=0.02
        )

        # Kelly criterion
        size = sizer.kelly(
            symbol="AAPL",
            price=150.0,
            win_rate=0.55,
            avg_win=0.10,
            avg_loss=0.08
        )

        # Volatility targeting
        size = sizer.volatility_target(
            symbol="AAPL",
            price=150.0,
            volatility=0.25,
            target_vol=0.15
        )
    """

    def __init__(
        self,
        portfolio_value: float,
        constraints: Optional[SizingConstraints] = None
    ):
        """
        Initialize position sizer.

        Args:
            portfolio_value: Total portfolio value
            constraints: Sizing constraints
        """
        self.portfolio_value = portfolio_value
        self.constraints = constraints or SizingConstraints()
        self._current_positions: Dict[str, PositionSize] = {}

    # ==================== Core Methods ====================

    def fixed_fractional(
        self,
        symbol: str,
        price: float,
        stop_loss: float,
        risk_pct: float = 0.02
    ) -> PositionSize:
        """
        Fixed fractional position sizing.

        Risk a fixed percentage of portfolio on each trade.
        Position size = (Portfolio * Risk%) / (Entry - Stop)

        Args:
            symbol: Trading symbol
            price: Entry price
            stop_loss: Stop loss price
            risk_pct: Percentage of portfolio to risk (0.02 = 2%)

        Returns:
            PositionSize with calculated values
        """
        risk_amount = self.portfolio_value * risk_pct
        risk_per_share = abs(price - stop_loss)

        if risk_per_share == 0:
            risk_per_share = price * 0.02  # Default 2% if no stop

        shares = risk_amount / risk_per_share
        shares = self._apply_constraints(shares, price)

        value = shares * price
        weight = value / self.portfolio_value

        return PositionSize(
            symbol=symbol,
            shares=shares,
            value=value,
            weight=weight,
            method=SizingMethod.FIXED_FRACTIONAL,
            price=price,
            stop_loss=stop_loss,
            risk_amount=risk_amount,
            risk_percent=risk_pct,
            rationale=f"Risk {risk_pct*100:.1f}% = ${risk_amount:.0f}, "
                      f"risk/share=${risk_per_share:.2f}"
        )

    def kelly(
        self,
        symbol: str,
        price: float,
        win_rate: float,
        avg_win: float,
        avg_loss: float,
        fraction: float = 1.0
    ) -> PositionSize:
        """
        Kelly Criterion position sizing.

        Mathematically optimal sizing for maximum geometric growth.
        Kelly % = W - (1-W)/R where W=win rate, R=win/loss ratio

        Args:
            symbol: Trading symbol
            price: Entry price
            win_rate: Historical win rate (0-1)
            avg_win: Average win percentage (0.10 = 10%)
            avg_loss: Average loss percentage (0.08 = 8%)
            fraction: Kelly fraction (1.0=full, 0.5=half)

        Returns:
            PositionSize with Kelly-optimal size
        """
        # Win/loss ratio
        if avg_loss == 0:
            avg_loss = 0.01  # Prevent division by zero

        win_loss_ratio = avg_win / avg_loss

        # Kelly formula
        kelly_pct = win_rate - ((1 - win_rate) / win_loss_ratio)
        kelly_pct = max(0, kelly_pct)  # Can't be negative
        kelly_pct = min(kelly_pct, 0.50)  # Cap at 50%

        # Apply fraction (half-kelly is common)
        position_pct = kelly_pct * fraction

        # Calculate shares
        position_value = self.portfolio_value * position_pct
        shares = position_value / price
        shares = self._apply_constraints(shares, price)

        value = shares * price
        weight = value / self.portfolio_value

        method = SizingMethod.KELLY if fraction >= 1.0 else SizingMethod.HALF_KELLY

        return PositionSize(
            symbol=symbol,
            shares=shares,
            value=value,
            weight=weight,
            method=method,
            price=price,
            kelly_fraction=kelly_pct,
            rationale=f"Kelly={kelly_pct*100:.1f}%, "
                      f"using {fraction*100:.0f}% Kelly = {position_pct*100:.1f}%"
        )

    def volatility_target(
        self,
        symbol: str,
        price: float,
        volatility: float,
        target_vol: float = 0.15,
        leverage: float = 1.0
    ) -> PositionSize:
        """
        Volatility targeting position sizing.

        Size position to achieve target portfolio volatility.
        Weight = Target Vol / Asset Vol (with leverage adjustment)

        Args:
            symbol: Trading symbol
            price: Entry price
            volatility: Asset's annualized volatility
            target_vol: Target portfolio volatility
            leverage: Leverage multiplier

        Returns:
            PositionSize with volatility-adjusted size
        """
        if volatility == 0:
            volatility = 0.20  # Default assumption

        # Weight to achieve target vol
        weight = (target_vol / volatility) * leverage
        weight = min(weight, self.constraints.max_position_pct)
        weight = max(weight, 0)

        # Calculate shares
        position_value = self.portfolio_value * weight
        shares = position_value / price
        shares = self._apply_constraints(shares, price)

        value = shares * price
        actual_weight = value / self.portfolio_value

        return PositionSize(
            symbol=symbol,
            shares=shares,
            value=value,
            weight=actual_weight,
            method=SizingMethod.VOLATILITY_TARGET,
            price=price,
            volatility=volatility,
            rationale=f"Target vol={target_vol*100:.0f}%, "
                      f"asset vol={volatility*100:.0f}%, "
                      f"weight={actual_weight*100:.1f}%"
        )

    def atr_based(
        self,
        symbol: str,
        price: float,
        atr: float,
        atr_multiplier: float = 2.0,
        risk_pct: float = 0.02
    ) -> PositionSize:
        """
        ATR-based position sizing.

        Use Average True Range to set position size.
        Stop distance = ATR * multiplier
        Position = Risk / Stop distance

        Args:
            symbol: Trading symbol
            price: Entry price
            atr: Average True Range
            atr_multiplier: ATR multiplier for stop distance
            risk_pct: Portfolio risk percentage

        Returns:
            PositionSize with ATR-adjusted size
        """
        risk_amount = self.portfolio_value * risk_pct
        stop_distance = atr * atr_multiplier

        if stop_distance == 0:
            stop_distance = price * 0.02

        shares = risk_amount / stop_distance
        shares = self._apply_constraints(shares, price)

        value = shares * price
        weight = value / self.portfolio_value
        stop_loss = price - stop_distance  # For long position

        return PositionSize(
            symbol=symbol,
            shares=shares,
            value=value,
            weight=weight,
            method=SizingMethod.ATR_BASED,
            price=price,
            stop_loss=stop_loss,
            risk_amount=risk_amount,
            risk_percent=risk_pct,
            atr=atr,
            rationale=f"ATR={atr:.2f}, stop distance={stop_distance:.2f}, "
                      f"risk=${risk_amount:.0f}"
        )

    def percent_of_portfolio(
        self,
        symbol: str,
        price: float,
        weight: float
    ) -> PositionSize:
        """
        Simple percentage of portfolio sizing.

        Args:
            symbol: Trading symbol
            price: Entry price
            weight: Target weight (0.10 = 10%)

        Returns:
            PositionSize with specified weight
        """
        if price <= 0 or self.portfolio_value <= 0:
            return PositionSize(
                symbol=symbol,
                shares=0,
                value=0,
                weight=0,
                method=SizingMethod.PERCENT_OF_PORTFOLIO,
                price=price,
                rationale="Invalid price or portfolio value"
            )

        weight = min(weight, self.constraints.max_position_pct)
        weight = max(weight, self.constraints.min_position_pct)

        position_value = self.portfolio_value * weight
        shares = position_value / price
        shares = self._apply_constraints(shares, price)

        value = shares * price
        actual_weight = value / self.portfolio_value

        return PositionSize(
            symbol=symbol,
            shares=shares,
            value=value,
            weight=actual_weight,
            method=SizingMethod.PERCENT_OF_PORTFOLIO,
            price=price,
            rationale=f"Target weight={weight*100:.1f}%, "
                      f"actual={actual_weight*100:.1f}%"
        )

    # ==================== Portfolio Allocation ====================

    def equal_weight(
        self,
        symbols: List[str],
        prices: Dict[str, float]
    ) -> PortfolioAllocation:
        """
        Equal weight allocation across symbols.

        Args:
            symbols: List of symbols to allocate
            prices: Dict of current prices

        Returns:
            PortfolioAllocation with equal weights
        """
        n = len(symbols)
        if n == 0:
            return PortfolioAllocation(
                positions=[],
                total_value=self.portfolio_value,
                cash_remaining=self.portfolio_value,
                method=SizingMethod.EQUAL_WEIGHT
            )

        weight = 1.0 / n
        positions = []

        for symbol in symbols:
            price = prices.get(symbol, 0)
            if price > 0:
                size = self.percent_of_portfolio(symbol, price, weight)
                positions.append(size)

        invested = sum(p.value for p in positions)
        cash = self.portfolio_value - invested

        return PortfolioAllocation(
            positions=positions,
            total_value=self.portfolio_value,
            cash_remaining=cash,
            method=SizingMethod.EQUAL_WEIGHT
        )

    def risk_parity(
        self,
        symbols: List[str],
        prices: Dict[str, float],
        volatilities: Dict[str, float],
        target_risk: float = 0.10
    ) -> PortfolioAllocation:
        """
        Risk parity allocation.

        Each position contributes equal risk to portfolio.
        Weight = (1/n) * (1/volatility) / sum(1/volatilities)

        Args:
            symbols: List of symbols
            prices: Dict of prices
            volatilities: Dict of volatilities
            target_risk: Target portfolio volatility

        Returns:
            PortfolioAllocation with risk parity weights
        """
        n = len(symbols)
        if n == 0:
            return PortfolioAllocation(
                positions=[],
                total_value=self.portfolio_value,
                cash_remaining=self.portfolio_value,
                method=SizingMethod.RISK_PARITY
            )

        # Calculate inverse volatility weights
        inv_vols = {}
        for symbol in symbols:
            vol = volatilities.get(symbol, 0.20)
            if vol > 0:
                inv_vols[symbol] = 1.0 / vol
            else:
                inv_vols[symbol] = 5.0  # Default for zero vol

        total_inv_vol = sum(inv_vols.values())

        positions = []
        for symbol in symbols:
            price = prices.get(symbol, 0)
            if price <= 0:
                continue

            # Raw weight based on inverse volatility
            raw_weight = inv_vols[symbol] / total_inv_vol

            # Scale to target risk
            vol = volatilities.get(symbol, 0.20)
            if vol > 0:
                scale = target_risk / (vol * np.sqrt(n))
                weight = raw_weight * scale
            else:
                weight = raw_weight

            weight = min(weight, self.constraints.max_position_pct)

            size = self.percent_of_portfolio(symbol, price, weight)
            size.method = SizingMethod.RISK_PARITY
            size.volatility = vol
            size.rationale = f"Risk parity: vol={vol*100:.0f}%, weight={weight*100:.1f}%"
            positions.append(size)

        invested = sum(p.value for p in positions)
        cash = self.portfolio_value - invested

        # Calculate total portfolio risk (simplified)
        if positions:
            weighted_vols = [p.weight * p.volatility for p in positions]
            total_risk = np.sqrt(sum(v**2 for v in weighted_vols))
        else:
            total_risk = 0

        return PortfolioAllocation(
            positions=positions,
            total_value=self.portfolio_value,
            cash_remaining=cash,
            total_risk=total_risk,
            method=SizingMethod.RISK_PARITY
        )

    def volatility_weighted(
        self,
        symbols: List[str],
        prices: Dict[str, float],
        volatilities: Dict[str, float],
        target_vol: float = 0.15
    ) -> PortfolioAllocation:
        """
        Volatility-weighted allocation.

        Similar to risk parity but targets specific portfolio volatility.

        Args:
            symbols: List of symbols
            prices: Dict of prices
            volatilities: Dict of volatilities
            target_vol: Target portfolio volatility

        Returns:
            PortfolioAllocation with volatility-weighted sizes
        """
        positions = []

        for symbol in symbols:
            price = prices.get(symbol, 0)
            vol = volatilities.get(symbol, 0.20)

            if price > 0:
                size = self.volatility_target(symbol, price, vol, target_vol)
                positions.append(size)

        # Normalize if total exceeds 100%
        total_weight = sum(p.weight for p in positions)
        if total_weight > 1.0:
            scale = 0.95 / total_weight  # Leave 5% cash buffer
            for p in positions:
                p.shares *= scale
                p.value = p.shares * p.price
                p.weight *= scale

        invested = sum(p.value for p in positions)
        cash = self.portfolio_value - invested

        return PortfolioAllocation(
            positions=positions,
            total_value=self.portfolio_value,
            cash_remaining=cash,
            method=SizingMethod.VOLATILITY_TARGET
        )

    # ==================== Analysis ====================

    def optimal_allocation(
        self,
        symbols: List[str],
        prices: Dict[str, float],
        expected_returns: Dict[str, float],
        volatilities: Dict[str, float],
        correlations: Optional[pd.DataFrame] = None,
        risk_aversion: float = 1.0
    ) -> PortfolioAllocation:
        """
        Mean-variance optimal allocation (simplified).

        Uses Markowitz-style optimization to find optimal weights.

        Args:
            symbols: List of symbols
            prices: Dict of prices
            expected_returns: Dict of expected returns
            volatilities: Dict of volatilities
            correlations: Correlation matrix (optional)
            risk_aversion: Risk aversion parameter (higher = more conservative)

        Returns:
            PortfolioAllocation with optimized weights
        """
        n = len(symbols)
        if n == 0:
            return PortfolioAllocation(
                positions=[],
                total_value=self.portfolio_value,
                cash_remaining=self.portfolio_value
            )

        # Build return and covariance arrays
        returns = np.array([expected_returns.get(s, 0.05) for s in symbols])
        vols = np.array([volatilities.get(s, 0.20) for s in symbols])

        # Simple covariance (assume low correlation if not provided)
        if correlations is not None and len(correlations) == n:
            corr_matrix = correlations.values
        else:
            corr_matrix = np.eye(n) * 0.5 + 0.5 * np.ones((n, n)) * 0.3
            np.fill_diagonal(corr_matrix, 1.0)

        cov_matrix = np.outer(vols, vols) * corr_matrix

        # Simplified optimization: weight by Sharpe ratio
        rf = 0.04  # Assume 4% risk-free rate
        excess_returns = returns - rf
        sharpes = excess_returns / vols

        # Avoid negative weights
        sharpes = np.maximum(sharpes, 0)

        # Weight by Sharpe ratio
        if sharpes.sum() > 0:
            weights = sharpes / sharpes.sum()
        else:
            weights = np.ones(n) / n

        # Adjust for risk aversion
        weights = weights ** (1 / risk_aversion)
        weights = weights / weights.sum()

        # Apply constraints
        weights = np.minimum(weights, self.constraints.max_position_pct)
        weights = weights / weights.sum() * 0.95  # Leave cash buffer

        positions = []
        for i, symbol in enumerate(symbols):
            price = prices.get(symbol, 0)
            if price > 0 and weights[i] > self.constraints.min_position_pct:
                size = self.percent_of_portfolio(symbol, price, weights[i])
                size.volatility = vols[i]
                size.rationale = f"Optimal: return={returns[i]*100:.1f}%, " \
                               f"vol={vols[i]*100:.0f}%, weight={weights[i]*100:.1f}%"
                positions.append(size)

        invested = sum(p.value for p in positions)
        cash = self.portfolio_value - invested

        # Portfolio metrics
        port_weights = np.array([p.weight for p in positions])
        port_vols = np.array([p.volatility for p in positions])
        port_variance = np.sum((port_weights * port_vols) ** 2)
        port_risk = np.sqrt(port_variance)

        return PortfolioAllocation(
            positions=positions,
            total_value=self.portfolio_value,
            cash_remaining=cash,
            total_risk=port_risk
        )

    def calculate_portfolio_risk(
        self,
        positions: List[PositionSize],
        correlations: Optional[pd.DataFrame] = None
    ) -> Dict:
        """
        Calculate portfolio risk metrics.

        Args:
            positions: List of positions
            correlations: Correlation matrix

        Returns:
            Risk metrics dict
        """
        if not positions:
            return {"portfolio_volatility": 0, "var_95": 0, "max_drawdown_expected": 0}

        weights = np.array([p.weight for p in positions])
        vols = np.array([p.volatility if p.volatility > 0 else 0.20 for p in positions])

        n = len(positions)

        # Correlation matrix
        if correlations is not None and len(correlations) >= n:
            corr = correlations.iloc[:n, :n].values
        else:
            # Assume moderate correlation
            corr = np.eye(n) * 0.5 + 0.5 * np.ones((n, n)) * 0.3
            np.fill_diagonal(corr, 1.0)

        # Covariance matrix
        cov = np.outer(vols, vols) * corr

        # Portfolio variance and volatility
        port_variance = np.dot(weights, np.dot(cov, weights))
        port_vol = np.sqrt(port_variance)

        # Value at Risk (95%)
        var_95 = self.portfolio_value * port_vol * 1.645 / np.sqrt(252)

        # Expected max drawdown (approximation)
        expected_mdd = port_vol * np.sqrt(252) * 0.5

        return {
            "portfolio_volatility": round(port_vol, 4),
            "annualized_volatility": round(port_vol * np.sqrt(252), 4),
            "var_95_daily": round(var_95, 2),
            "max_drawdown_expected": round(expected_mdd, 4),
            "position_count": len(positions),
            "total_weight": round(sum(weights), 4)
        }

    def rebalance_weights(
        self,
        current: Dict[str, float],
        target: Dict[str, float],
        prices: Dict[str, float],
        threshold: float = 0.02
    ) -> List[Dict]:
        """
        Calculate trades needed to rebalance.

        Args:
            current: Current weights by symbol
            target: Target weights by symbol
            prices: Current prices
            threshold: Minimum deviation to trigger rebalance

        Returns:
            List of rebalance trades
        """
        trades = []

        all_symbols = set(current.keys()) | set(target.keys())

        for symbol in all_symbols:
            curr_weight = current.get(symbol, 0)
            tgt_weight = target.get(symbol, 0)
            price = prices.get(symbol, 0)

            if price == 0:
                continue

            deviation = tgt_weight - curr_weight

            if abs(deviation) >= threshold:
                trade_value = self.portfolio_value * deviation
                shares = trade_value / price

                trades.append({
                    "symbol": symbol,
                    "action": "buy" if deviation > 0 else "sell",
                    "shares": abs(shares),
                    "value": abs(trade_value),
                    "current_weight": round(curr_weight * 100, 2),
                    "target_weight": round(tgt_weight * 100, 2),
                    "deviation": round(deviation * 100, 2)
                })

        # Sort by absolute value (largest trades first)
        trades.sort(key=lambda x: x["value"], reverse=True)

        return trades

    # ==================== Utility Methods ====================

    def _apply_constraints(self, shares: float, price: float) -> float:
        """Apply sizing constraints."""
        if price <= 0:
            return 0

        value = shares * price

        # Max position
        max_value = self.portfolio_value * self.constraints.max_position_pct
        if value > max_value:
            shares = max_value / price

        # Min position value check
        min_value = self.portfolio_value * self.constraints.min_position_pct
        if value < min_value and value > 0:
            # For min position, we bump up to minimum
            shares = min_value / price

        # Round to lots (only if not allowing fractional)
        if not self.constraints.allow_fractional:
            lot_size = self.constraints.round_to_lots
            shares = int(shares / lot_size) * lot_size

            # Minimum shares check (only applies to whole shares)
            if shares < self.constraints.min_shares:
                shares = 0

        return max(0, shares)

    def max_shares(self, price: float) -> float:
        """Calculate maximum shares based on constraints."""
        max_value = self.portfolio_value * self.constraints.max_position_pct
        return max_value / price

    def min_shares(self, price: float) -> float:
        """Calculate minimum shares based on constraints."""
        min_value = self.portfolio_value * self.constraints.min_position_pct
        return min_value / price

    def update_portfolio_value(self, new_value: float):
        """Update portfolio value for sizing calculations."""
        self.portfolio_value = new_value

    def set_constraints(self, constraints: SizingConstraints):
        """Update constraints."""
        self.constraints = constraints

    # ==================== Position Tracking ====================

    def add_position(self, position: PositionSize):
        """Track an active position."""
        self._current_positions[position.symbol] = position

    def remove_position(self, symbol: str):
        """Remove a closed position."""
        if symbol in self._current_positions:
            del self._current_positions[symbol]

    def get_current_weights(self) -> Dict[str, float]:
        """Get current position weights."""
        return {symbol: pos.weight for symbol, pos in self._current_positions.items()}

    def get_remaining_capacity(self) -> Dict:
        """Calculate remaining allocation capacity."""
        current_count = len(self._current_positions)
        current_weight = sum(p.weight for p in self._current_positions.values())

        return {
            "positions_available": self.constraints.max_positions - current_count,
            "weight_available": max(0, 1.0 - current_weight),
            "max_new_position": min(
                self.constraints.max_position_pct,
                1.0 - current_weight
            ),
            "current_positions": current_count,
            "current_weight": round(current_weight, 4)
        }

    def can_add_position(self, weight: float) -> bool:
        """Check if a new position can be added."""
        capacity = self.get_remaining_capacity()
        return (capacity["positions_available"] > 0 and
                weight <= capacity["weight_available"])

    def clear_positions(self):
        """Clear all tracked positions."""
        self._current_positions.clear()

    def summary(self) -> Dict:
        """Get sizer summary."""
        return {
            "portfolio_value": self.portfolio_value,
            "constraints": self.constraints.to_dict(),
            "current_positions": len(self._current_positions),
            "current_weight": sum(p.weight for p in self._current_positions.values()),
            "remaining_capacity": self.get_remaining_capacity()
        }
