"""
DeFi Protocol Integration
=========================
Tools for interacting with DeFi protocols: yield farming, staking, lending, AMMs.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, List, Optional, Any, Callable
import numpy as np


class ProtocolType(Enum):
    """Type of DeFi protocol."""
    DEX = "dex"  # Decentralized exchange (Uniswap, Curve)
    LENDING = "lending"  # Lending protocol (Aave, Compound)
    YIELD = "yield"  # Yield aggregator (Yearn, Convex)
    STAKING = "staking"  # Staking protocol
    DERIVATIVES = "derivatives"  # Derivatives (dYdX, GMX)
    BRIDGE = "bridge"  # Cross-chain bridge
    INSURANCE = "insurance"  # DeFi insurance
    OPTIONS = "options"  # Options protocols
    PERPETUALS = "perpetuals"  # Perpetual futures


class RiskLevel(Enum):
    """Risk level for DeFi positions."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    VERY_HIGH = "very_high"


@dataclass
class DeFiProtocol:
    """DeFi protocol information."""
    name: str
    protocol_type: ProtocolType
    chain: str = "ethereum"
    tvl: float = 0.0  # Total Value Locked in USD
    apy_range: tuple = (0.0, 0.0)  # (min_apy, max_apy)
    audit_score: float = 0.0  # 0-100 audit/security score
    launch_date: Optional[datetime] = None
    website: str = ""
    contract_addresses: Dict[str, str] = field(default_factory=dict)

    @property
    def age_days(self) -> int:
        """Protocol age in days."""
        if not self.launch_date:
            return 0
        return (datetime.now() - self.launch_date).days

    @property
    def risk_level(self) -> RiskLevel:
        """Assess risk level based on TVL, age, and audits."""
        score = 0

        # TVL factor (higher = safer)
        if self.tvl > 1_000_000_000:  # > $1B
            score += 30
        elif self.tvl > 100_000_000:  # > $100M
            score += 20
        elif self.tvl > 10_000_000:  # > $10M
            score += 10

        # Age factor (older = safer)
        if self.age_days > 365 * 2:  # > 2 years
            score += 25
        elif self.age_days > 365:  # > 1 year
            score += 15
        elif self.age_days > 180:  # > 6 months
            score += 10

        # Audit factor
        if self.audit_score > 90:
            score += 25
        elif self.audit_score > 70:
            score += 15
        elif self.audit_score > 50:
            score += 10

        # APY factor (higher APY = higher risk)
        max_apy = self.apy_range[1]
        if max_apy > 100:
            score -= 20
        elif max_apy > 50:
            score -= 10

        if score >= 60:
            return RiskLevel.LOW
        elif score >= 40:
            return RiskLevel.MEDIUM
        elif score >= 20:
            return RiskLevel.HIGH
        else:
            return RiskLevel.VERY_HIGH


@dataclass
class LiquidityPool:
    """Liquidity pool (AMM) information."""
    pool_id: str
    protocol: str
    token0: str
    token1: str
    reserve0: float = 0.0
    reserve1: float = 0.0
    fee_tier: float = 0.003  # 0.3% default
    tvl_usd: float = 0.0
    volume_24h: float = 0.0
    apy: float = 0.0
    chain: str = "ethereum"
    pool_type: str = "constant_product"  # constant_product, stable, concentrated

    @property
    def price(self) -> float:
        """Get spot price (token1/token0)."""
        if self.reserve0 == 0:
            return 0.0
        return self.reserve1 / self.reserve0

    @property
    def liquidity(self) -> float:
        """Get liquidity (geometric mean of reserves)."""
        return np.sqrt(self.reserve0 * self.reserve1)

    @property
    def fee_revenue_24h(self) -> float:
        """Estimated fee revenue in last 24h."""
        return self.volume_24h * self.fee_tier

    @property
    def pair_name(self) -> str:
        """Get pair name."""
        return f"{self.token0}/{self.token1}"

    def calculate_output(
        self,
        amount_in: float,
        token_in: str,
    ) -> float:
        """Calculate swap output amount."""
        if token_in == self.token0:
            reserve_in, reserve_out = self.reserve0, self.reserve1
        else:
            reserve_in, reserve_out = self.reserve1, self.reserve0

        amount_with_fee = amount_in * (1 - self.fee_tier)
        output = (amount_with_fee * reserve_out) / (reserve_in + amount_with_fee)
        return output

    def calculate_price_impact(self, amount_in: float, token_in: str) -> float:
        """Calculate price impact of a swap."""
        if token_in == self.token0:
            reserve_in, reserve_out = self.reserve0, self.reserve1
        else:
            reserve_in, reserve_out = self.reserve1, self.reserve0

        spot_price = reserve_out / reserve_in
        output = self.calculate_output(amount_in, token_in)
        effective_price = output / amount_in if amount_in > 0 else 0

        return abs(spot_price - effective_price) / spot_price * 100 if spot_price > 0 else 0


@dataclass
class LPPosition:
    """Liquidity provider position."""
    pool: LiquidityPool
    lp_tokens: float
    share_pct: float
    token0_deposited: float
    token1_deposited: float
    entry_price: float
    entry_date: datetime = field(default_factory=datetime.now)
    rewards_earned: float = 0.0
    fees_earned: float = 0.0

    @property
    def current_token0(self) -> float:
        """Current token0 amount based on share."""
        return self.pool.reserve0 * self.share_pct / 100

    @property
    def current_token1(self) -> float:
        """Current token1 amount based on share."""
        return self.pool.reserve1 * self.share_pct / 100

    @property
    def impermanent_loss(self) -> float:
        """Calculate impermanent loss percentage."""
        if self.entry_price == 0:
            return 0.0

        current_price = self.pool.price
        price_ratio = current_price / self.entry_price

        # IL formula: 2 * sqrt(price_ratio) / (1 + price_ratio) - 1
        il = 2 * np.sqrt(price_ratio) / (1 + price_ratio) - 1
        return il * 100  # Return as percentage

    @property
    def total_return(self) -> float:
        """Calculate total return including fees and rewards."""
        initial_value = self.token0_deposited * self.entry_price + self.token1_deposited
        current_value = self.current_token0 * self.pool.price + self.current_token1
        total_earnings = self.fees_earned + self.rewards_earned

        return ((current_value + total_earnings - initial_value) / initial_value) * 100 if initial_value > 0 else 0


@dataclass
class YieldFarm:
    """Yield farming opportunity."""
    farm_id: str
    protocol: str
    name: str
    stake_token: str
    reward_tokens: List[str]
    apy: float
    tvl_usd: float = 0.0
    daily_emissions: float = 0.0
    lock_period_days: int = 0
    chain: str = "ethereum"
    risk_level: RiskLevel = RiskLevel.MEDIUM
    deposit_fee: float = 0.0
    withdrawal_fee: float = 0.0
    auto_compound: bool = False

    @property
    def daily_yield(self) -> float:
        """Daily yield percentage."""
        return self.apy / 365

    @property
    def weekly_yield(self) -> float:
        """Weekly yield percentage."""
        return self.apy / 52

    @property
    def monthly_yield(self) -> float:
        """Monthly yield percentage."""
        return self.apy / 12

    def calculate_rewards(self, amount: float, days: int) -> float:
        """Calculate expected rewards for a given deposit."""
        daily_rate = self.daily_yield / 100
        if self.auto_compound:
            # Compound daily
            return amount * ((1 + daily_rate) ** days - 1)
        else:
            # Simple interest
            return amount * daily_rate * days

    def net_apy_after_fees(self) -> float:
        """Calculate APY after accounting for deposit/withdrawal fees."""
        # Assume 1-year holding period
        gross_return = self.apy / 100
        net_return = gross_return - self.deposit_fee - self.withdrawal_fee
        return net_return * 100


@dataclass
class StakingPosition:
    """Staking position in a protocol."""
    protocol: str
    token: str
    staked_amount: float
    apy: float
    rewards_earned: float = 0.0
    start_date: datetime = field(default_factory=datetime.now)
    lock_until: Optional[datetime] = None
    validator: str = ""
    chain: str = "ethereum"
    auto_compound: bool = False
    slashing_risk: float = 0.0

    @property
    def is_locked(self) -> bool:
        """Check if position is still locked."""
        if not self.lock_until:
            return False
        return datetime.now() < self.lock_until

    @property
    def days_staked(self) -> int:
        """Days since staking started."""
        return (datetime.now() - self.start_date).days

    @property
    def daily_reward(self) -> float:
        """Expected daily reward amount."""
        daily_rate = self.apy / 365 / 100
        return self.staked_amount * daily_rate

    @property
    def total_value(self) -> float:
        """Total value including rewards."""
        return self.staked_amount + self.rewards_earned


@dataclass
class LendingPosition:
    """Lending/borrowing position."""
    protocol: str
    position_type: str  # "supply" or "borrow"
    token: str
    amount: float
    apy: float
    collateral_factor: float = 0.0  # For borrowing
    liquidation_threshold: float = 0.0
    chain: str = "ethereum"
    is_collateral: bool = False
    accrued_interest: float = 0.0

    @property
    def health_factor(self) -> float:
        """Calculate health factor for borrowed positions."""
        if self.position_type != "borrow" or self.amount == 0:
            return float('inf')
        # Simplified - would need total collateral value
        return self.collateral_factor / self.liquidation_threshold if self.liquidation_threshold > 0 else float('inf')

    @property
    def is_at_risk(self) -> bool:
        """Check if position is at liquidation risk."""
        return self.health_factor < 1.2

    @property
    def daily_interest(self) -> float:
        """Daily interest amount (positive for supply, negative for borrow)."""
        daily_rate = self.apy / 365 / 100
        interest = self.amount * daily_rate
        return interest if self.position_type == "supply" else -interest


@dataclass
class DeFiPortfolio:
    """DeFi portfolio aggregating all positions."""
    lp_positions: List[LPPosition] = field(default_factory=list)
    staking_positions: List[StakingPosition] = field(default_factory=list)
    lending_positions: List[LendingPosition] = field(default_factory=list)
    farm_positions: List[tuple] = field(default_factory=list)  # (YieldFarm, amount)

    @property
    def total_lp_value(self) -> float:
        """Total value in LP positions."""
        return sum(
            pos.current_token0 * pos.pool.price + pos.current_token1
            for pos in self.lp_positions
        )

    @property
    def total_staked_value(self) -> float:
        """Total staked value."""
        return sum(pos.total_value for pos in self.staking_positions)

    @property
    def total_supplied(self) -> float:
        """Total value supplied to lending protocols."""
        return sum(
            pos.amount + pos.accrued_interest
            for pos in self.lending_positions
            if pos.position_type == "supply"
        )

    @property
    def total_borrowed(self) -> float:
        """Total value borrowed from lending protocols."""
        return sum(
            pos.amount + abs(pos.accrued_interest)
            for pos in self.lending_positions
            if pos.position_type == "borrow"
        )

    @property
    def net_position(self) -> float:
        """Net position (supplied - borrowed)."""
        return self.total_supplied - self.total_borrowed

    @property
    def total_farm_value(self) -> float:
        """Total value in yield farms."""
        return sum(amount for _, amount in self.farm_positions)

    @property
    def total_defi_value(self) -> float:
        """Total DeFi portfolio value."""
        return (
            self.total_lp_value +
            self.total_staked_value +
            self.total_supplied -
            self.total_borrowed +
            self.total_farm_value
        )

    @property
    def weighted_apy(self) -> float:
        """Calculate weighted average APY across all positions."""
        total_value = 0
        weighted_sum = 0

        for pos in self.lp_positions:
            value = pos.current_token0 * pos.pool.price + pos.current_token1
            weighted_sum += value * pos.pool.apy
            total_value += value

        for pos in self.staking_positions:
            weighted_sum += pos.staked_amount * pos.apy
            total_value += pos.staked_amount

        for pos in self.lending_positions:
            if pos.position_type == "supply":
                weighted_sum += pos.amount * pos.apy
                total_value += pos.amount

        for farm, amount in self.farm_positions:
            weighted_sum += amount * farm.apy
            total_value += amount

        return weighted_sum / total_value if total_value > 0 else 0

    @property
    def total_impermanent_loss(self) -> float:
        """Total IL across LP positions."""
        return sum(pos.impermanent_loss for pos in self.lp_positions)

    def get_positions_at_risk(self) -> List[LendingPosition]:
        """Get lending positions at liquidation risk."""
        return [pos for pos in self.lending_positions if pos.is_at_risk]

    def get_locked_positions(self) -> List[StakingPosition]:
        """Get staking positions that are still locked."""
        return [pos for pos in self.staking_positions if pos.is_locked]


class YieldOptimizer:
    """Optimize yield farming strategies."""

    def __init__(self, risk_tolerance: RiskLevel = RiskLevel.MEDIUM):
        self.risk_tolerance = risk_tolerance
        self.farms: List[YieldFarm] = []
        self.pools: List[LiquidityPool] = []
        self.staking: List[dict] = []

    def add_farm(self, farm: YieldFarm) -> None:
        """Add a yield farm option."""
        self.farms.append(farm)

    def add_pool(self, pool: LiquidityPool) -> None:
        """Add a liquidity pool option."""
        self.pools.append(pool)

    def add_staking(self, token: str, apy: float, risk: RiskLevel) -> None:
        """Add a staking option."""
        self.staking.append({'token': token, 'apy': apy, 'risk': risk})

    def filter_by_risk(self, options: List[Any], max_risk: RiskLevel) -> List[Any]:
        """Filter options by maximum risk level."""
        risk_order = [RiskLevel.LOW, RiskLevel.MEDIUM, RiskLevel.HIGH, RiskLevel.VERY_HIGH]
        max_idx = risk_order.index(max_risk)

        filtered = []
        for opt in options:
            if hasattr(opt, 'risk_level'):
                if risk_order.index(opt.risk_level) <= max_idx:
                    filtered.append(opt)
            else:
                filtered.append(opt)
        return filtered

    def find_best_farms(
        self,
        min_tvl: float = 1_000_000,
        max_lock_days: int = 30,
        top_n: int = 10,
    ) -> List[YieldFarm]:
        """Find best yield farming opportunities."""
        eligible = [
            f for f in self.farms
            if f.tvl_usd >= min_tvl and f.lock_period_days <= max_lock_days
        ]

        # Filter by risk tolerance
        eligible = self.filter_by_risk(eligible, self.risk_tolerance)

        # Sort by net APY
        eligible.sort(key=lambda f: f.net_apy_after_fees(), reverse=True)

        return eligible[:top_n]

    def find_best_pools(
        self,
        min_tvl: float = 1_000_000,
        min_volume: float = 100_000,
        top_n: int = 10,
    ) -> List[LiquidityPool]:
        """Find best liquidity pools."""
        eligible = [
            p for p in self.pools
            if p.tvl_usd >= min_tvl and p.volume_24h >= min_volume
        ]

        # Sort by APY
        eligible.sort(key=lambda p: p.apy, reverse=True)

        return eligible[:top_n]

    def calculate_optimal_allocation(
        self,
        total_capital: float,
        max_positions: int = 5,
        min_position_pct: float = 5.0,
    ) -> List[Dict]:
        """Calculate optimal capital allocation across opportunities."""
        # Get all eligible opportunities
        farms = self.find_best_farms(top_n=max_positions)
        pools = self.find_best_pools(top_n=max_positions)

        # Combine and sort by risk-adjusted return
        opportunities = []

        for farm in farms:
            risk_factor = {
                RiskLevel.LOW: 1.0,
                RiskLevel.MEDIUM: 0.8,
                RiskLevel.HIGH: 0.6,
                RiskLevel.VERY_HIGH: 0.4,
            }.get(farm.risk_level, 0.5)

            opportunities.append({
                'type': 'farm',
                'name': farm.name,
                'apy': farm.apy,
                'risk_adjusted_apy': farm.apy * risk_factor,
                'risk': farm.risk_level.value,
                'item': farm,
            })

        for pool in pools:
            # Estimate pool risk from TVL
            if pool.tvl_usd > 100_000_000:
                risk_factor = 0.9
            elif pool.tvl_usd > 10_000_000:
                risk_factor = 0.7
            else:
                risk_factor = 0.5

            opportunities.append({
                'type': 'pool',
                'name': pool.pair_name,
                'apy': pool.apy,
                'risk_adjusted_apy': pool.apy * risk_factor,
                'risk': 'medium',
                'item': pool,
            })

        # Sort by risk-adjusted APY
        opportunities.sort(key=lambda x: x['risk_adjusted_apy'], reverse=True)

        # Allocate capital (simple equal-weight with minimums)
        selected = opportunities[:max_positions]
        if not selected:
            return []

        allocation_pct = max(100 / len(selected), min_position_pct)
        allocation_amount = total_capital * allocation_pct / 100

        result = []
        for opp in selected:
            result.append({
                'type': opp['type'],
                'name': opp['name'],
                'apy': opp['apy'],
                'risk': opp['risk'],
                'allocation_pct': allocation_pct,
                'allocation_amount': allocation_amount,
                'expected_daily_yield': allocation_amount * opp['apy'] / 365 / 100,
            })

        return result


class ImpermanentLossCalculator:
    """Calculate and analyze impermanent loss for LP positions."""

    @staticmethod
    def calculate_il(price_ratio: float) -> float:
        """
        Calculate impermanent loss given price ratio.

        Args:
            price_ratio: Current price / Entry price

        Returns:
            Impermanent loss as a decimal (negative = loss)
        """
        if price_ratio <= 0:
            return 0.0

        return 2 * np.sqrt(price_ratio) / (1 + price_ratio) - 1

    @staticmethod
    def calculate_il_percentage(price_ratio: float) -> float:
        """Calculate IL as percentage."""
        return ImpermanentLossCalculator.calculate_il(price_ratio) * 100

    @staticmethod
    def price_ratio_for_il(target_il: float) -> tuple:
        """
        Find price ratios that result in target IL.

        Returns:
            (lower_ratio, upper_ratio) that both produce target_il
        """
        # IL = 2*sqrt(r)/(1+r) - 1
        # Solving for r is complex, use binary search
        def find_ratio(target: float, ascending: bool) -> float:
            low, high = 0.001, 1.0 if not ascending else 1.0, 1000.0
            if ascending:
                low, high = high, low
                low, high = 1.0, 1000.0

            for _ in range(100):
                mid = (low + high) / 2
                il = ImpermanentLossCalculator.calculate_il(mid)

                if abs(il - target) < 0.0001:
                    return mid

                if ascending:
                    if il < target:
                        low = mid
                    else:
                        high = mid
                else:
                    if il > target:
                        low = mid
                    else:
                        high = mid

            return mid

        lower = find_ratio(target_il, False)
        upper = find_ratio(target_il, True)

        return (lower, upper)

    @staticmethod
    def breakeven_apy(price_ratio: float, days: int) -> float:
        """
        Calculate APY needed to break even with IL.

        Args:
            price_ratio: Expected price ratio at end
            days: Holding period in days

        Returns:
            APY percentage needed to offset IL
        """
        il = abs(ImpermanentLossCalculator.calculate_il(price_ratio))
        # Annualize the IL
        annualized_il = il * (365 / days) if days > 0 else 0
        return annualized_il * 100

    @staticmethod
    def simulate_il_scenarios(
        entry_price: float,
        price_range: tuple = (0.5, 2.0),
        steps: int = 20,
    ) -> List[Dict]:
        """Simulate IL for various price scenarios."""
        results = []
        prices = np.linspace(
            entry_price * price_range[0],
            entry_price * price_range[1],
            steps,
        )

        for price in prices:
            ratio = price / entry_price
            il = ImpermanentLossCalculator.calculate_il_percentage(ratio)

            results.append({
                'price': price,
                'price_ratio': ratio,
                'price_change_pct': (ratio - 1) * 100,
                'impermanent_loss_pct': il,
            })

        return results

    @staticmethod
    def compare_strategies(
        initial_value: float,
        final_price_ratio: float,
        pool_apy: float,
        holding_period_days: int,
    ) -> Dict:
        """Compare LP vs HODL strategy."""
        # HODL strategy (50/50 initial split)
        # Assuming token0 stays constant, token1 changes by price_ratio
        hodl_value = initial_value * (0.5 + 0.5 * final_price_ratio)

        # LP strategy
        il = ImpermanentLossCalculator.calculate_il(final_price_ratio)
        lp_value_before_fees = initial_value * (1 + il)

        # Add trading fees earned
        daily_rate = pool_apy / 365 / 100
        fees_earned = initial_value * daily_rate * holding_period_days
        lp_value_after_fees = lp_value_before_fees + fees_earned

        return {
            'initial_value': initial_value,
            'final_price_ratio': final_price_ratio,
            'holding_period_days': holding_period_days,
            'hodl_final_value': hodl_value,
            'hodl_return_pct': (hodl_value - initial_value) / initial_value * 100,
            'lp_value_before_fees': lp_value_before_fees,
            'fees_earned': fees_earned,
            'lp_final_value': lp_value_after_fees,
            'lp_return_pct': (lp_value_after_fees - initial_value) / initial_value * 100,
            'impermanent_loss_pct': il * 100,
            'lp_vs_hodl': lp_value_after_fees - hodl_value,
            'lp_outperforms': lp_value_after_fees > hodl_value,
        }
