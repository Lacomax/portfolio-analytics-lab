#!/usr/bin/env python3
"""
Portfolio Manager v2.0
======================
Manages portfolio-level risk, correlations, and position sizing.

Key principles:
1. Never risk more than 2% per trade
2. Never have >60% capital at risk
3. Watch correlations - don't stack correlated bets
4. Reduce size during losing streaks
5. Keep minimum 20% cash always
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

import pandas as pd

logger = logging.getLogger(__name__)


@dataclass
class PositionSizeResult:
    """Result of position sizing calculation"""

    shares: float
    position_value: float
    risk_amount: float
    risk_pct: float
    size_multiplier: float
    reason: str


@dataclass
class PortfolioRisk:
    """Current portfolio risk metrics"""

    total_exposure: float
    exposure_pct: float
    total_risk: float
    risk_pct: float
    cash_pct: float
    positions_count: int
    sector_exposure: dict[str, float]
    correlation_warning: bool
    can_add_position: bool
    reason: str


class CorrelationManager:
    """Manages correlation analysis between positions."""

    # Sector mappings for major stocks
    SECTOR_MAP = {
        # Tech
        "AAPL": "tech",
        "MSFT": "tech",
        "GOOGL": "tech",
        "AMZN": "tech",
        "NVDA": "tech",
        "META": "tech",
        "TSLA": "tech",
        "AMD": "tech",
        "INTC": "tech",
        "CRM": "tech",
        "ORCL": "tech",
        "ADBE": "tech",
        # Quantum
        "IONQ": "quantum",
        "RGTI": "quantum",
        "QUBT": "quantum",
        "QBTS": "quantum",
        "ARQQ": "quantum",
        # Finance
        "JPM": "finance",
        "BAC": "finance",
        "WFC": "finance",
        "GS": "finance",
        # Healthcare
        "JNJ": "healthcare",
        "PFE": "healthcare",
        "UNH": "healthcare",
        # Energy
        "XOM": "energy",
        "CVX": "energy",
        "COP": "energy",
        # Consumer
        "WMT": "consumer",
        "HD": "consumer",
        "COST": "consumer",
        # Crypto
        "BTC-USD": "crypto",
        "ETH-USD": "crypto",
        "SOL-USD": "crypto",
        "AVAX-USD": "crypto",
        "LINK-USD": "crypto",
        "ATOM-USD": "crypto",
        "DOT-USD": "crypto",
        "NEAR-USD": "crypto",
        "AAVE-USD": "crypto",
        # Leveraged ETFs
        "SOXL": "leveraged_semi",
        "SOXS": "leveraged_semi",
        "TQQQ": "leveraged_nasdaq",
        "SQQQ": "leveraged_nasdaq",
        "TZA": "leveraged_smallcap",
        "LABD": "leveraged_bio",
    }

    def __init__(self, correlation_threshold: float = 0.7):
        self.correlation_threshold = correlation_threshold
        self.price_cache = {}
        self.cache_time = None

    def get_sector(self, symbol: str) -> str:
        """Get sector for a symbol."""
        return self.SECTOR_MAP.get(symbol, "other")

    def _fetch_prices(self, symbols: list[str], days: int = 60) -> pd.DataFrame:
        """Fetch price data for correlation calculation."""
        try:
            import yfinance as yf

            # Check cache
            cache_key = tuple(sorted(symbols))
            if (
                self.cache_time
                and datetime.now() - self.cache_time < timedelta(hours=1)
                and cache_key in self.price_cache
            ):
                return self.price_cache[cache_key]

            data = {}
            for symbol in symbols:
                try:
                    ticker = yf.Ticker(symbol)
                    df = ticker.history(period=f"{days}d")
                    if not df.empty:
                        data[symbol] = df["Close"]
                except Exception:
                    continue

            if not data:
                return pd.DataFrame()

            prices = pd.DataFrame(data)
            self.price_cache[cache_key] = prices
            self.cache_time = datetime.now()
            return prices

        except Exception as e:
            logger.error(f"Error fetching prices: {e}")
            return pd.DataFrame()

    def calculate_correlation(self, symbol1: str, symbol2: str) -> float:
        """Calculate correlation between two symbols."""
        prices = self._fetch_prices([symbol1, symbol2])
        if prices.empty or len(prices.columns) < 2:
            return 0.0

        returns = prices.pct_change().dropna()
        if len(returns) < 20:
            return 0.0

        # EC2 FIX (2026-01-20): Handle NaN correlation when std=0 (flat price)
        corr = returns[symbol1].corr(returns[symbol2])
        if pd.isna(corr):
            return 0.0
        return corr

    def calculate_portfolio_correlation(
        self, positions: list[str], new_symbol: str
    ) -> tuple[float, list[tuple[str, float]]]:
        """
        Calculate correlation of new symbol with existing positions.

        Returns:
            (max_correlation, list of (symbol, correlation) pairs)
        """
        if not positions:
            return 0.0, []

        correlations = []
        for pos in positions:
            corr = self.calculate_correlation(pos, new_symbol)
            correlations.append((pos, corr))

        max_corr = max(c[1] for c in correlations) if correlations else 0.0
        return max_corr, correlations

    def check_can_add_position(
        self, current_positions: list[str], new_symbol: str, max_correlated: int = 3
    ) -> tuple[bool, str]:
        """
        Check if we can add a new position based on correlations.

        Args:
            current_positions: List of current position symbols
            new_symbol: Symbol we want to add
            max_correlated: Max number of highly correlated positions

        Returns:
            (can_add, reason)
        """
        if not current_positions:
            return True, "No existing positions"

        # Check sector exposure
        new_sector = self.get_sector(new_symbol)
        sector_count = sum(
            1 for p in current_positions if self.get_sector(p) == new_sector
        )

        if sector_count >= max_correlated:
            return False, f"Max {max_correlated} positions in {new_sector} sector"

        # Check direct correlations
        max_corr, correlations = self.calculate_portfolio_correlation(
            current_positions, new_symbol
        )

        high_corr_count = sum(
            1 for _, c in correlations if c > self.correlation_threshold
        )
        if high_corr_count >= max_correlated:
            high_corr_symbols = [
                s for s, c in correlations if c > self.correlation_threshold
            ]
            return False, f"High correlation with: {high_corr_symbols}"

        if max_corr > 0.85:
            worst = max(correlations, key=lambda x: x[1])
            return False, f"Very high correlation ({max_corr:.2f}) with {worst[0]}"

        return True, "OK"


class DynamicPositionSizer:
    """
    Dynamic position sizing based on account performance.

    Rules:
    - Base: 2% risk per trade
    - Winning streak (3+ wins): Up to 2.5%
    - Losing streak (3+ losses): Down to 1%
    - Drawdown > 10%: Reduce to 1%
    - Drawdown > 15%: PAUSE trading
    """

    def __init__(
        self,
        base_risk_pct: float = 0.02,
        max_risk_pct: float = 0.025,
        min_risk_pct: float = 0.01,
        max_position_pct: float = 0.20,
        min_cash_pct: float = 0.20,
    ):
        self.base_risk_pct = base_risk_pct
        self.max_risk_pct = max_risk_pct
        self.min_risk_pct = min_risk_pct
        self.max_position_pct = max_position_pct
        self.min_cash_pct = min_cash_pct

    def get_risk_multiplier(
        self,
        recent_trades: list[dict],
        current_drawdown: float,
        volatility_multiplier: float = 1.0,
    ) -> tuple[float, str]:
        """
        Calculate risk multiplier based on recent performance.

        Args:
            recent_trades: List of recent trades with 'pnl' key
            current_drawdown: Current drawdown percentage
            volatility_multiplier: From regime detector (0.5-1.0)

        Returns:
            (multiplier, reason)
        """
        # Check drawdown first (highest priority)
        if current_drawdown >= 15:
            return 0.0, f"PAUSED: Drawdown {current_drawdown:.1f}% >= 15%"

        if current_drawdown >= 10:
            return (
                0.5 * volatility_multiplier,
                f"Reduced: Drawdown {current_drawdown:.1f}%",
            )

        # Check winning/losing streaks
        if len(recent_trades) >= 3:
            last_3 = recent_trades[-3:]
            wins = sum(1 for t in last_3 if t.get("pnl", 0) > 0)
            losses = sum(1 for t in last_3 if t.get("pnl", 0) <= 0)

            if losses == 3:
                return 0.5 * volatility_multiplier, "3 consecutive losses"

            if wins == 3 and current_drawdown < 5:
                return 1.25 * volatility_multiplier, "3 consecutive wins"

        return 1.0 * volatility_multiplier, "Normal sizing"

    def calculate_position_size(
        self,
        equity: float,
        cash: float,
        entry_price: float,
        stop_loss: float,
        recent_trades: list[dict],
        current_drawdown: float,
        volatility_multiplier: float = 1.0,
    ) -> PositionSizeResult:
        """
        Calculate position size with all risk factors.

        Args:
            equity: Total portfolio equity
            cash: Available cash
            entry_price: Planned entry price
            stop_loss: Planned stop loss
            recent_trades: Recent trade history
            current_drawdown: Current drawdown %
            volatility_multiplier: From regime detector

        Returns:
            PositionSizeResult with sizing details
        """
        # M2 FIX (2026-01-20): Guard against invalid entry_price at function start
        if entry_price <= 0:
            return PositionSizeResult(
                shares=0,
                position_value=0,
                risk_amount=0,
                risk_pct=0,
                size_multiplier=0,
                reason="Invalid entry price (<=0)",
            )

        # Get risk multiplier
        risk_mult, reason = self.get_risk_multiplier(
            recent_trades, current_drawdown, volatility_multiplier
        )

        if risk_mult == 0:
            return PositionSizeResult(
                shares=0,
                position_value=0,
                risk_amount=0,
                risk_pct=0,
                size_multiplier=0,
                reason=reason,
            )

        # Calculate risk per share
        risk_per_share = abs(entry_price - stop_loss)
        if risk_per_share == 0:
            return PositionSizeResult(
                shares=0,
                position_value=0,
                risk_amount=0,
                risk_pct=0,
                size_multiplier=0,
                reason="Invalid stop loss",
            )

        # Calculate risk amount
        adjusted_risk_pct = self.base_risk_pct * risk_mult
        risk_amount = equity * adjusted_risk_pct

        # Calculate shares based on risk
        shares = risk_amount / risk_per_share
        position_value = shares * entry_price

        # Apply position size cap
        max_position = equity * self.max_position_pct
        if position_value > max_position:
            position_value = max_position
            shares = position_value / entry_price
            risk_amount = shares * risk_per_share

        # Apply cash constraint (keep minimum cash)
        max_from_cash = cash - (equity * self.min_cash_pct)
        if position_value > max_from_cash:
            position_value = max(0, max_from_cash)
            shares = position_value / entry_price
            risk_amount = shares * risk_per_share
            reason += " | Limited by min cash"

        return PositionSizeResult(
            shares=round(shares, 4),
            position_value=round(position_value, 2),
            risk_amount=round(risk_amount, 2),
            risk_pct=round((risk_amount / equity) * 100, 2) if equity > 0 else 0,
            size_multiplier=risk_mult,
            reason=reason,
        )


class PortfolioManager:
    """
    Main portfolio management class combining all components.
    """

    def __init__(
        self,
        max_total_risk_pct: float = 10.0,
        max_sector_exposure_pct: float = 40.0,
        max_correlation: float = 0.7,
    ):
        self.max_total_risk_pct = max_total_risk_pct
        self.max_sector_exposure_pct = max_sector_exposure_pct

        self.correlation_mgr = CorrelationManager(correlation_threshold=max_correlation)
        self.position_sizer = DynamicPositionSizer()

    def get_portfolio_risk(
        self, positions: list[dict], equity: float, cash: float
    ) -> PortfolioRisk:
        """
        Calculate current portfolio risk metrics.

        Args:
            positions: List of position dicts with 'symbol', 'value', 'risk'
            equity: Total equity
            cash: Available cash

        Returns:
            PortfolioRisk with all metrics
        """
        if not positions:
            return PortfolioRisk(
                total_exposure=0,
                exposure_pct=0,
                total_risk=0,
                risk_pct=0,
                cash_pct=100,
                positions_count=0,
                sector_exposure={},
                correlation_warning=False,
                can_add_position=True,
                reason="No positions",
            )

        total_exposure = sum(p.get("value", 0) for p in positions)
        total_risk = sum(p.get("risk", 0) for p in positions)

        exposure_pct = (total_exposure / equity) * 100 if equity > 0 else 0
        risk_pct = (total_risk / equity) * 100 if equity > 0 else 0
        cash_pct = (cash / equity) * 100 if equity > 0 else 0

        # Calculate sector exposure
        sector_exposure = {}
        for p in positions:
            sector = self.correlation_mgr.get_sector(p.get("symbol", ""))
            value = p.get("value", 0)
            sector_exposure[sector] = sector_exposure.get(sector, 0) + value

        # Convert to percentages
        sector_exposure = {k: (v / equity) * 100 for k, v in sector_exposure.items()}

        # Check if any sector is over limit
        max_sector = max(sector_exposure.values()) if sector_exposure else 0
        sector_warning = max_sector > self.max_sector_exposure_pct

        # Check if we can add more positions
        can_add = True
        reason = "OK"

        if risk_pct >= self.max_total_risk_pct:
            can_add = False
            reason = f"Total risk {risk_pct:.1f}% >= {self.max_total_risk_pct}%"
        elif cash_pct < 20:
            can_add = False
            reason = f"Cash {cash_pct:.1f}% < 20% minimum"
        elif exposure_pct > 80:
            can_add = False
            reason = f"Exposure {exposure_pct:.1f}% > 80%"

        return PortfolioRisk(
            total_exposure=total_exposure,
            exposure_pct=exposure_pct,
            total_risk=total_risk,
            risk_pct=risk_pct,
            cash_pct=cash_pct,
            positions_count=len(positions),
            sector_exposure=sector_exposure,
            correlation_warning=sector_warning,
            can_add_position=can_add,
            reason=reason,
        )

    def can_open_position(
        self, new_symbol: str, current_positions: list[dict], equity: float, cash: float
    ) -> tuple[bool, str]:
        """
        Check if we can open a new position.

        Returns:
            (can_open, reason)
        """
        # Check portfolio risk
        risk = self.get_portfolio_risk(current_positions, equity, cash)
        if not risk.can_add_position:
            return False, risk.reason

        # Check correlations
        position_symbols = [p.get("symbol", "") for p in current_positions]
        can_add, corr_reason = self.correlation_mgr.check_can_add_position(
            position_symbols, new_symbol
        )

        if not can_add:
            return False, corr_reason

        return True, "OK"

    def calculate_position_size(
        self,
        symbol: str,
        entry_price: float,
        stop_loss: float,
        equity: float,
        cash: float,
        recent_trades: list[dict],
        current_drawdown: float,
        volatility_multiplier: float = 1.0,
    ) -> PositionSizeResult:
        """
        Calculate position size for a new trade.
        """
        return self.position_sizer.calculate_position_size(
            equity=equity,
            cash=cash,
            entry_price=entry_price,
            stop_loss=stop_loss,
            recent_trades=recent_trades,
            current_drawdown=current_drawdown,
            volatility_multiplier=volatility_multiplier,
        )


def print_portfolio_risk():
    """Print portfolio risk analysis."""
    # Demo with sample positions
    positions = [
        {"symbol": "IONQ", "value": 2000, "risk": 100},
        {"symbol": "QUBT", "value": 2000, "risk": 100},
        {"symbol": "BTC-USD", "value": 2000, "risk": 150},
    ]

    manager = PortfolioManager()
    risk = manager.get_portfolio_risk(positions, equity=10000, cash=4000)

    print("\n" + "=" * 60)
    print("PORTFOLIO RISK ANALYSIS")
    print("=" * 60)
    print(f"  Total Exposure: ${risk.total_exposure:,.0f} ({risk.exposure_pct:.1f}%)")
    print(f"  Total Risk: ${risk.total_risk:,.0f} ({risk.risk_pct:.1f}%)")
    print(f"  Cash: {risk.cash_pct:.1f}%")
    print(f"  Positions: {risk.positions_count}")
    print("\n  Sector Exposure:")
    for sector, pct in risk.sector_exposure.items():
        print(f"    {sector}: {pct:.1f}%")
    print(f"\n  Can Add Position: {risk.can_add_position}")
    print(f"  Reason: {risk.reason}")
    print("=" * 60)


if __name__ == "__main__":
    print_portfolio_risk()
