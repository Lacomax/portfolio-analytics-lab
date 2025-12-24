"""
Options Chain Analyzer
======================
Analyze options chains and find optimal contracts.
"""

from dataclasses import dataclass, field
from datetime import datetime, date, timedelta
from typing import List, Dict, Optional, Tuple
from enum import Enum
import math


class OptionType(Enum):
    CALL = "CALL"
    PUT = "PUT"


@dataclass
class OptionContract:
    """Represents a single options contract"""
    symbol: str
    underlying: str
    option_type: OptionType
    strike: float
    expiration: date
    bid: float
    ask: float
    last: float
    volume: int
    open_interest: int
    implied_volatility: float
    delta: float = 0.0
    gamma: float = 0.0
    theta: float = 0.0
    vega: float = 0.0

    @property
    def mid_price(self) -> float:
        return (self.bid + self.ask) / 2

    @property
    def spread(self) -> float:
        return self.ask - self.bid

    @property
    def spread_pct(self) -> float:
        if self.mid_price == 0:
            return 0
        return self.spread / self.mid_price * 100

    @property
    def days_to_expiration(self) -> int:
        return (self.expiration - date.today()).days

    @property
    def is_liquid(self) -> bool:
        """Check if contract has good liquidity"""
        return self.open_interest >= 100 and self.volume >= 10 and self.spread_pct < 10

    def to_dict(self) -> Dict:
        """Convert to compact dict for API response"""
        return {
            "symbol": self.symbol,
            "type": self.option_type.value,
            "strike": self.strike,
            "exp": self.expiration.isoformat(),
            "dte": self.days_to_expiration,
            "bid": self.bid,
            "ask": self.ask,
            "mid": round(self.mid_price, 2),
            "iv": round(self.implied_volatility * 100, 1),
            "delta": round(self.delta, 3),
            "theta": round(self.theta, 3),
            "oi": self.open_interest,
            "vol": self.volume,
            "liquid": self.is_liquid
        }


@dataclass
class OptionsChain:
    """Represents a full options chain for an underlying"""
    underlying: str
    underlying_price: float
    expirations: List[date]
    calls: Dict[Tuple[date, float], OptionContract] = field(default_factory=dict)
    puts: Dict[Tuple[date, float], OptionContract] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)

    def get_calls_for_expiration(self, exp: date) -> List[OptionContract]:
        """Get all calls for a specific expiration"""
        return [c for (e, s), c in self.calls.items() if e == exp]

    def get_puts_for_expiration(self, exp: date) -> List[OptionContract]:
        """Get all puts for a specific expiration"""
        return [p for (e, s), p in self.puts.items() if e == exp]

    def get_atm_strike(self) -> float:
        """Get at-the-money strike"""
        if not self.calls:
            return self.underlying_price
        strikes = sorted(set(s for (e, s) in self.calls.keys()))
        return min(strikes, key=lambda x: abs(x - self.underlying_price))


class OptionsChainAnalyzer:
    """
    Analyze options chains and find optimal contracts.

    Supports:
    - Finding liquid contracts
    - Calculating optimal strike/expiration
    - LEAPS analysis (60-90+ DTE)
    - Scalping analysis (0-5 DTE)
    - Spread analysis
    """

    def __init__(self, broker_client=None):
        self.broker_client = broker_client
        self._chain_cache: Dict[str, OptionsChain] = {}

    async def get_chain(self, symbol: str, expiration: Optional[date] = None) -> OptionsChain:
        """
        Get options chain for a symbol.

        Args:
            symbol: Underlying symbol
            expiration: Specific expiration (None for all)

        Returns:
            OptionsChain object
        """
        if self.broker_client:
            try:
                return await self._fetch_real_chain(symbol, expiration)
            except Exception as e:
                pass

        # Generate simulated chain for testing
        return self._generate_simulated_chain(symbol)

    async def _fetch_real_chain(self, symbol: str, expiration: Optional[date]) -> OptionsChain:
        """Fetch real options chain from broker"""
        # This would integrate with IBKR or Alpaca
        raise NotImplementedError("Real broker integration required")

    def _generate_simulated_chain(self, symbol: str) -> OptionsChain:
        """Generate simulated options chain for testing"""
        import numpy as np
        np.random.seed(hash(symbol) % (2**32))

        # Base prices for common symbols
        base_prices = {
            "SPY": 480.0, "QQQ": 420.0, "IWM": 220.0,
            "AAPL": 190.0, "MSFT": 380.0, "NVDA": 500.0,
            "TSLA": 250.0, "AMD": 140.0, "META": 350.0
        }
        underlying_price = base_prices.get(symbol, 100.0)

        # Generate expirations (weekly for next 8 weeks, monthly for 6 months)
        today = date.today()
        expirations = []

        # Weekly expirations
        for i in range(1, 9):
            exp = today + timedelta(days=7*i)
            # Find next Friday
            days_until_friday = (4 - exp.weekday()) % 7
            exp = exp + timedelta(days=days_until_friday)
            if exp not in expirations:
                expirations.append(exp)

        # Monthly expirations (third Friday)
        for month_offset in range(1, 7):
            year = today.year + (today.month + month_offset - 1) // 12
            month = (today.month + month_offset - 1) % 12 + 1
            first_day = date(year, month, 1)
            # Find third Friday
            first_friday = first_day + timedelta(days=(4 - first_day.weekday()) % 7)
            third_friday = first_friday + timedelta(days=14)
            if third_friday not in expirations:
                expirations.append(third_friday)

        expirations.sort()

        # Generate strikes around current price
        atm_strike = round(underlying_price / 5) * 5  # Round to nearest $5
        strikes = [atm_strike + i * 5 for i in range(-10, 11)]

        calls = {}
        puts = {}

        for exp in expirations:
            dte = (exp - today).days
            time_factor = dte / 365

            for strike in strikes:
                moneyness = (strike - underlying_price) / underlying_price

                # Simplified Black-Scholes approximation
                base_iv = 0.20 + abs(moneyness) * 0.5 + np.random.uniform(-0.05, 0.05)

                # Call pricing
                if strike <= underlying_price:  # ITM call
                    intrinsic = underlying_price - strike
                    time_value = underlying_price * base_iv * math.sqrt(time_factor) * 0.4
                    call_price = intrinsic + time_value
                    call_delta = 0.5 + min(0.49, moneyness * -5)
                else:  # OTM call
                    call_price = underlying_price * base_iv * math.sqrt(time_factor) * math.exp(-moneyness * 5)
                    call_delta = max(0.01, 0.5 - moneyness * 5)

                # Put pricing
                if strike >= underlying_price:  # ITM put
                    intrinsic = strike - underlying_price
                    time_value = underlying_price * base_iv * math.sqrt(time_factor) * 0.4
                    put_price = intrinsic + time_value
                    put_delta = -0.5 - min(0.49, moneyness * 5)
                else:  # OTM put
                    put_price = underlying_price * base_iv * math.sqrt(time_factor) * math.exp(moneyness * 5)
                    put_delta = max(-0.49, -0.5 - moneyness * 5)

                # Add bid/ask spread
                spread_pct = 0.02 + abs(moneyness) * 0.05

                call_mid = max(0.05, call_price)
                call_bid = call_mid * (1 - spread_pct / 2)
                call_ask = call_mid * (1 + spread_pct / 2)

                put_mid = max(0.05, put_price)
                put_bid = put_mid * (1 - spread_pct / 2)
                put_ask = put_mid * (1 + spread_pct / 2)

                # Generate volume/OI
                base_oi = int(1000 * math.exp(-abs(moneyness) * 3))
                base_vol = int(base_oi * np.random.uniform(0.05, 0.3))

                # Create contracts
                calls[(exp, strike)] = OptionContract(
                    symbol=f"{symbol}{exp.strftime('%y%m%d')}C{int(strike*1000):08d}",
                    underlying=symbol,
                    option_type=OptionType.CALL,
                    strike=strike,
                    expiration=exp,
                    bid=round(call_bid, 2),
                    ask=round(call_ask, 2),
                    last=round(call_mid, 2),
                    volume=base_vol,
                    open_interest=base_oi,
                    implied_volatility=base_iv,
                    delta=round(call_delta, 3),
                    gamma=round(0.01 * math.exp(-abs(moneyness) * 2), 4),
                    theta=round(-call_mid * 0.02 / max(1, dte), 3),
                    vega=round(underlying_price * 0.01 * math.sqrt(time_factor), 2)
                )

                puts[(exp, strike)] = OptionContract(
                    symbol=f"{symbol}{exp.strftime('%y%m%d')}P{int(strike*1000):08d}",
                    underlying=symbol,
                    option_type=OptionType.PUT,
                    strike=strike,
                    expiration=exp,
                    bid=round(put_bid, 2),
                    ask=round(put_ask, 2),
                    last=round(put_mid, 2),
                    volume=base_vol,
                    open_interest=base_oi,
                    implied_volatility=base_iv,
                    delta=round(put_delta, 3),
                    gamma=round(0.01 * math.exp(-abs(moneyness) * 2), 4),
                    theta=round(-put_mid * 0.02 / max(1, dte), 3),
                    vega=round(underlying_price * 0.01 * math.sqrt(time_factor), 2)
                )

        return OptionsChain(
            underlying=symbol,
            underlying_price=underlying_price,
            expirations=expirations,
            calls=calls,
            puts=puts
        )

    def find_optimal_leaps(
        self,
        chain: OptionsChain,
        direction: str = "BULLISH",
        min_dte: int = 60,
        max_dte: int = 180,
        target_delta: float = 0.7
    ) -> List[OptionContract]:
        """
        Find optimal LEAPS contracts.

        Args:
            chain: Options chain
            direction: BULLISH or BEARISH
            min_dte: Minimum days to expiration
            max_dte: Maximum days to expiration
            target_delta: Target delta (absolute value)

        Returns:
            List of optimal contracts sorted by score
        """
        today = date.today()
        candidates = []

        contracts = chain.calls if direction == "BULLISH" else chain.puts

        for (exp, strike), contract in contracts.items():
            dte = (exp - today).days
            if min_dte <= dte <= max_dte:
                if contract.is_liquid:
                    # Score based on delta proximity and spread
                    delta_score = 1 - abs(abs(contract.delta) - target_delta) * 2
                    spread_score = max(0, 1 - contract.spread_pct / 10)
                    liquidity_score = min(1, contract.open_interest / 1000)

                    contract.score = delta_score * 0.4 + spread_score * 0.4 + liquidity_score * 0.2
                    candidates.append(contract)

        return sorted(candidates, key=lambda x: x.score, reverse=True)[:5]

    def find_scalp_contracts(
        self,
        chain: OptionsChain,
        direction: str = "BULLISH",
        max_dte: int = 5,
        max_cost: float = 500
    ) -> List[OptionContract]:
        """
        Find contracts suitable for scalping (0-5 DTE).

        Args:
            chain: Options chain
            direction: BULLISH or BEARISH
            max_dte: Maximum days to expiration
            max_cost: Maximum cost per contract

        Returns:
            List of scalping candidates
        """
        today = date.today()
        candidates = []

        contracts = chain.calls if direction == "BULLISH" else chain.puts

        for (exp, strike), contract in contracts.items():
            dte = (exp - today).days
            contract_cost = contract.ask * 100

            if dte <= max_dte and contract_cost <= max_cost:
                if contract.volume >= 50 and contract.open_interest >= 100:
                    # Score based on gamma (want high gamma for scalps)
                    gamma_score = min(1, contract.gamma * 50)
                    spread_score = max(0, 1 - contract.spread_pct / 15)

                    contract.score = gamma_score * 0.6 + spread_score * 0.4
                    candidates.append(contract)

        return sorted(candidates, key=lambda x: x.score, reverse=True)[:5]

    def analyze_spread(
        self,
        chain: OptionsChain,
        spread_type: str,
        expiration: date,
        width: float = 5.0
    ) -> List[Dict]:
        """
        Analyze vertical spreads.

        Args:
            chain: Options chain
            spread_type: BULL_CALL, BEAR_PUT, BULL_PUT, BEAR_CALL
            expiration: Expiration date
            width: Strike width

        Returns:
            List of spread opportunities
        """
        spreads = []
        atm_strike = chain.get_atm_strike()

        if spread_type == "BULL_CALL":
            # Buy lower strike call, sell higher strike call
            for strike in range(int(atm_strike - 20), int(atm_strike + 5), 5):
                long_key = (expiration, float(strike))
                short_key = (expiration, float(strike + width))

                if long_key in chain.calls and short_key in chain.calls:
                    long_call = chain.calls[long_key]
                    short_call = chain.calls[short_key]

                    debit = long_call.ask - short_call.bid
                    max_profit = width - debit
                    max_loss = debit

                    if debit > 0 and max_profit > 0:
                        spreads.append({
                            "type": "BULL_CALL",
                            "long_strike": strike,
                            "short_strike": strike + width,
                            "debit": round(debit, 2),
                            "max_profit": round(max_profit, 2),
                            "max_loss": round(max_loss, 2),
                            "risk_reward": round(max_profit / max_loss, 2) if max_loss > 0 else 0,
                            "breakeven": strike + debit
                        })

        return sorted(spreads, key=lambda x: x["risk_reward"], reverse=True)[:5]
