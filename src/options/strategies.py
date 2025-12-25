"""
Options Strategies
==================
Pre-built options strategies: LEAPS, Scalping, Hedging.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import List, Dict, Optional, Tuple
from enum import Enum

from .chain_analyzer import OptionsChain, OptionContract, OptionType, OptionsChainAnalyzer
from .greeks import GreeksCalculator


class StrategyType(Enum):
    LEAPS_CALL = "LEAPS_CALL"
    LEAPS_PUT = "LEAPS_PUT"
    SCALP_CALL = "SCALP_CALL"
    SCALP_PUT = "SCALP_PUT"
    PROTECTIVE_PUT = "PROTECTIVE_PUT"
    COVERED_CALL = "COVERED_CALL"
    BULL_CALL_SPREAD = "BULL_CALL_SPREAD"
    BEAR_PUT_SPREAD = "BEAR_PUT_SPREAD"
    IRON_CONDOR = "IRON_CONDOR"
    STRADDLE = "STRADDLE"


@dataclass
class StrategyLeg:
    """A single leg of an options strategy"""
    contract: OptionContract
    quantity: int  # Positive for long, negative for short
    action: str  # BUY or SELL

    @property
    def cost(self) -> float:
        """Cost of this leg (negative for credit)"""
        if self.action == "BUY":
            return self.contract.ask * abs(self.quantity) * 100
        else:
            return -self.contract.bid * abs(self.quantity) * 100


@dataclass
class OptionsStrategy:
    """Base class for options strategies"""
    name: str
    strategy_type: StrategyType
    underlying: str
    legs: List[StrategyLeg] = field(default_factory=list)
    max_profit: Optional[float] = None
    max_loss: Optional[float] = None
    breakeven: Optional[float] = None
    probability_profit: Optional[float] = None

    @property
    def net_cost(self) -> float:
        """Net cost of the strategy (negative for credit)"""
        return sum(leg.cost for leg in self.legs)

    @property
    def net_delta(self) -> float:
        """Net delta exposure"""
        return sum(leg.contract.delta * leg.quantity * 100 for leg in self.legs)

    def to_dict(self) -> Dict:
        """Convert to dict for API response"""
        return {
            "name": self.name,
            "type": self.strategy_type.value,
            "underlying": self.underlying,
            "net_cost": round(self.net_cost, 2),
            "max_profit": round(self.max_profit, 2) if self.max_profit else None,
            "max_loss": round(self.max_loss, 2) if self.max_loss else None,
            "breakeven": round(self.breakeven, 2) if self.breakeven else None,
            "net_delta": round(self.net_delta, 2),
            "legs": [
                {
                    "action": leg.action,
                    "qty": leg.quantity,
                    "strike": leg.contract.strike,
                    "exp": leg.contract.expiration.isoformat(),
                    "type": leg.contract.option_type.value,
                    "price": leg.contract.mid_price
                }
                for leg in self.legs
            ]
        }


class LEAPS:
    """
    LEAPS (Long-Term Equity Anticipation Securities) Strategy.

    Characteristics:
    - 60-180+ DTE options
    - High delta (0.7-0.8) for stock replacement
    - Lower time decay due to long duration
    - Used for directional bets with leverage
    """

    def __init__(self, chain_analyzer: OptionsChainAnalyzer):
        self.analyzer = chain_analyzer

    async def find_optimal(
        self,
        symbol: str,
        direction: str = "BULLISH",
        max_cost: float = 10000,
        target_delta: float = 0.7
    ) -> Optional[OptionsStrategy]:
        """
        Find optimal LEAPS contract.

        Args:
            symbol: Underlying symbol
            direction: BULLISH or BEARISH
            max_cost: Maximum cost in dollars
            target_delta: Target delta (0.7-0.8 typical)

        Returns:
            OptionsStrategy or None
        """
        chain = await self.analyzer.get_chain(symbol)
        candidates = self.analyzer.find_optimal_leaps(
            chain,
            direction=direction,
            min_dte=60,
            max_dte=180,
            target_delta=target_delta
        )

        for contract in candidates:
            cost = contract.ask * 100
            if cost <= max_cost:
                strategy_type = StrategyType.LEAPS_CALL if direction == "BULLISH" else StrategyType.LEAPS_PUT

                # Calculate max loss (premium paid)
                max_loss = cost

                # Calculate breakeven
                if direction == "BULLISH":
                    breakeven = contract.strike + contract.ask
                    max_profit = None  # Unlimited for calls
                else:
                    breakeven = contract.strike - contract.ask
                    max_profit = (contract.strike - contract.ask) * 100  # Max profit for puts

                return OptionsStrategy(
                    name=f"LEAPS {direction} on {symbol}",
                    strategy_type=strategy_type,
                    underlying=symbol,
                    legs=[StrategyLeg(contract=contract, quantity=1, action="BUY")],
                    max_profit=max_profit,
                    max_loss=max_loss,
                    breakeven=breakeven
                )

        return None


class Scalp:
    """
    Scalping Strategy for short-term directional trades.

    Characteristics:
    - 0-5 DTE options
    - High gamma for quick moves
    - Small position sizes due to high theta decay
    - Quick entry and exit
    """

    def __init__(self, chain_analyzer: OptionsChainAnalyzer):
        self.analyzer = chain_analyzer

    async def find_optimal(
        self,
        symbol: str,
        direction: str = "BULLISH",
        max_cost: float = 500,
        max_contracts: int = 5
    ) -> Optional[OptionsStrategy]:
        """
        Find optimal scalping contracts.

        Args:
            symbol: Underlying symbol
            direction: BULLISH or BEARISH
            max_cost: Maximum cost per contract
            max_contracts: Maximum number of contracts

        Returns:
            OptionsStrategy or None
        """
        chain = await self.analyzer.get_chain(symbol)
        candidates = self.analyzer.find_scalp_contracts(
            chain,
            direction=direction,
            max_dte=5,
            max_cost=max_cost
        )

        if not candidates:
            return None

        contract = candidates[0]  # Best candidate
        cost_per_contract = contract.ask * 100
        quantity = min(max_contracts, int(max_cost * max_contracts / cost_per_contract))

        if quantity < 1:
            quantity = 1

        strategy_type = StrategyType.SCALP_CALL if direction == "BULLISH" else StrategyType.SCALP_PUT

        # For scalps, max loss is premium paid
        max_loss = contract.ask * quantity * 100

        # Breakeven
        if direction == "BULLISH":
            breakeven = contract.strike + contract.ask
        else:
            breakeven = contract.strike - contract.ask

        return OptionsStrategy(
            name=f"Scalp {direction} on {symbol} ({contract.days_to_expiration} DTE)",
            strategy_type=strategy_type,
            underlying=symbol,
            legs=[StrategyLeg(contract=contract, quantity=quantity, action="BUY")],
            max_profit=None,  # Unlimited
            max_loss=max_loss,
            breakeven=breakeven
        )


class ProtectivePut:
    """
    Protective Put (Married Put) Strategy.

    Characteristics:
    - Long stock + Long put
    - Limits downside while maintaining upside
    - Insurance against crash
    """

    def __init__(self, chain_analyzer: OptionsChainAnalyzer):
        self.analyzer = chain_analyzer
        self.greeks = GreeksCalculator()

    async def find_optimal(
        self,
        symbol: str,
        shares: int,
        stock_cost_basis: float,
        max_insurance_cost_pct: float = 0.05,  # Max 5% of position
        min_protection_pct: float = 0.10  # Protect against 10%+ drop
    ) -> Optional[OptionsStrategy]:
        """
        Find optimal protective put.

        Args:
            symbol: Underlying symbol
            shares: Number of shares to protect
            stock_cost_basis: Average cost per share
            max_insurance_cost_pct: Max cost as % of position
            min_protection_pct: Minimum protection level

        Returns:
            OptionsStrategy or None
        """
        chain = await self.analyzer.get_chain(symbol)
        position_value = shares * stock_cost_basis
        max_cost = position_value * max_insurance_cost_pct

        # Number of puts needed (1 put = 100 shares)
        puts_needed = shares // 100

        if puts_needed < 1:
            puts_needed = 1

        # Target strike at or below cost basis minus protection level
        target_strike = stock_cost_basis * (1 - min_protection_pct)

        # Find best put
        today = date.today()
        candidates = []

        for (exp, strike), put in chain.puts.items():
            dte = (exp - today).days
            cost = put.ask * puts_needed * 100

            # 30-90 DTE typical for protective puts
            if 30 <= dte <= 90 and strike <= target_strike and cost <= max_cost:
                if put.is_liquid:
                    # Score: balance between protection level and cost
                    protection_score = 1 - (stock_cost_basis - strike) / stock_cost_basis
                    cost_score = 1 - cost / max_cost
                    put.score = protection_score * 0.6 + cost_score * 0.4
                    candidates.append(put)

        if not candidates:
            return None

        candidates.sort(key=lambda x: x.score, reverse=True)
        best_put = candidates[0]

        max_loss = (stock_cost_basis - best_put.strike) * shares + best_put.ask * puts_needed * 100

        return OptionsStrategy(
            name=f"Protective Put on {symbol}",
            strategy_type=StrategyType.PROTECTIVE_PUT,
            underlying=symbol,
            legs=[StrategyLeg(contract=best_put, quantity=puts_needed, action="BUY")],
            max_profit=None,  # Unlimited upside
            max_loss=max_loss,
            breakeven=stock_cost_basis + best_put.ask * 100 / shares
        )


class SpreadBuilder:
    """Build vertical spreads and more complex strategies"""

    def __init__(self, chain_analyzer: OptionsChainAnalyzer):
        self.analyzer = chain_analyzer

    async def bull_call_spread(
        self,
        symbol: str,
        expiration: date,
        width: float = 5.0,
        max_risk: float = 500
    ) -> Optional[OptionsStrategy]:
        """Create a bull call spread"""
        chain = await self.analyzer.get_chain(symbol)

        if expiration not in chain.expirations:
            # Find closest expiration
            expiration = min(chain.expirations, key=lambda x: abs((x - expiration).days))

        atm_strike = chain.get_atm_strike()

        # Long call at ATM or slightly OTM
        long_strike = atm_strike
        short_strike = atm_strike + width

        long_key = (expiration, long_strike)
        short_key = (expiration, short_strike)

        if long_key not in chain.calls or short_key not in chain.calls:
            return None

        long_call = chain.calls[long_key]
        short_call = chain.calls[short_key]

        debit = long_call.ask - short_call.bid
        max_loss = debit * 100
        max_profit = (width - debit) * 100

        if max_loss > max_risk:
            return None

        return OptionsStrategy(
            name=f"Bull Call Spread on {symbol}",
            strategy_type=StrategyType.BULL_CALL_SPREAD,
            underlying=symbol,
            legs=[
                StrategyLeg(contract=long_call, quantity=1, action="BUY"),
                StrategyLeg(contract=short_call, quantity=1, action="SELL")
            ],
            max_profit=max_profit,
            max_loss=max_loss,
            breakeven=long_strike + debit
        )

    async def bear_put_spread(
        self,
        symbol: str,
        expiration: date,
        width: float = 5.0,
        max_risk: float = 500
    ) -> Optional[OptionsStrategy]:
        """Create a bear put spread"""
        chain = await self.analyzer.get_chain(symbol)

        if expiration not in chain.expirations:
            expiration = min(chain.expirations, key=lambda x: abs((x - expiration).days))

        atm_strike = chain.get_atm_strike()

        # Long put at ATM or slightly OTM
        long_strike = atm_strike
        short_strike = atm_strike - width

        long_key = (expiration, long_strike)
        short_key = (expiration, short_strike)

        if long_key not in chain.puts or short_key not in chain.puts:
            return None

        long_put = chain.puts[long_key]
        short_put = chain.puts[short_key]

        debit = long_put.ask - short_put.bid
        max_loss = debit * 100
        max_profit = (width - debit) * 100

        if max_loss > max_risk:
            return None

        return OptionsStrategy(
            name=f"Bear Put Spread on {symbol}",
            strategy_type=StrategyType.BEAR_PUT_SPREAD,
            underlying=symbol,
            legs=[
                StrategyLeg(contract=long_put, quantity=1, action="BUY"),
                StrategyLeg(contract=short_put, quantity=1, action="SELL")
            ],
            max_profit=max_profit,
            max_loss=max_loss,
            breakeven=long_strike - debit
        )
