"""
Options Analytics Implementation
================================
Options pricing, Greeks, and strategy analysis.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional, List, Dict, Tuple, Any
import numpy as np
from scipy.stats import norm
from scipy.optimize import brentq


class OptionType(Enum):
    """Option type"""
    CALL = "call"
    PUT = "put"


@dataclass
class OptionContract:
    """Option contract details"""
    symbol: str
    option_type: OptionType
    strike: float
    expiry: datetime
    underlying_price: float
    bid: float
    ask: float
    last: float
    volume: int
    open_interest: int
    implied_volatility: Optional[float] = None

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2

    @property
    def spread(self) -> float:
        return self.ask - self.bid

    @property
    def spread_pct(self) -> float:
        if self.mid > 0:
            return (self.spread / self.mid) * 100
        return 0.0

    @property
    def is_itm(self) -> bool:
        if self.option_type == OptionType.CALL:
            return self.underlying_price > self.strike
        return self.underlying_price < self.strike

    @property
    def moneyness(self) -> float:
        """Return moneyness (underlying/strike)"""
        return self.underlying_price / self.strike if self.strike > 0 else 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "symbol": self.symbol,
            "type": self.option_type.value,
            "strike": self.strike,
            "expiry": self.expiry.isoformat(),
            "underlying": self.underlying_price,
            "bid": self.bid,
            "ask": self.ask,
            "mid": self.mid,
            "volume": self.volume,
            "open_interest": self.open_interest,
            "iv": self.implied_volatility,
            "is_itm": self.is_itm,
        }


@dataclass
class OptionGreeks:
    """Option Greeks"""
    delta: float
    gamma: float
    theta: float
    vega: float
    rho: float

    def to_dict(self) -> Dict[str, float]:
        return {
            "delta": self.delta,
            "gamma": self.gamma,
            "theta": self.theta,
            "vega": self.vega,
            "rho": self.rho,
        }


class BlackScholes:
    """
    Black-Scholes Option Pricing Model

    Calculates option prices and Greeks.
    """

    @staticmethod
    def d1(S: float, K: float, T: float, r: float, sigma: float) -> float:
        """Calculate d1 parameter"""
        if T <= 0 or sigma <= 0:
            return 0.0
        return (np.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (sigma * np.sqrt(T))

    @staticmethod
    def d2(S: float, K: float, T: float, r: float, sigma: float) -> float:
        """Calculate d2 parameter"""
        if T <= 0 or sigma <= 0:
            return 0.0
        return BlackScholes.d1(S, K, T, r, sigma) - sigma * np.sqrt(T)

    @staticmethod
    def call_price(
        S: float,
        K: float,
        T: float,
        r: float,
        sigma: float
    ) -> float:
        """
        Calculate call option price.

        Args:
            S: Underlying price
            K: Strike price
            T: Time to expiry (years)
            r: Risk-free rate
            sigma: Volatility

        Returns:
            Call price
        """
        if T <= 0:
            return max(0, S - K)

        d1 = BlackScholes.d1(S, K, T, r, sigma)
        d2 = BlackScholes.d2(S, K, T, r, sigma)

        return S * norm.cdf(d1) - K * np.exp(-r * T) * norm.cdf(d2)

    @staticmethod
    def put_price(
        S: float,
        K: float,
        T: float,
        r: float,
        sigma: float
    ) -> float:
        """
        Calculate put option price.

        Args:
            S: Underlying price
            K: Strike price
            T: Time to expiry (years)
            r: Risk-free rate
            sigma: Volatility

        Returns:
            Put price
        """
        if T <= 0:
            return max(0, K - S)

        d1 = BlackScholes.d1(S, K, T, r, sigma)
        d2 = BlackScholes.d2(S, K, T, r, sigma)

        return K * np.exp(-r * T) * norm.cdf(-d2) - S * norm.cdf(-d1)

    @staticmethod
    def price(
        option_type: OptionType,
        S: float,
        K: float,
        T: float,
        r: float,
        sigma: float
    ) -> float:
        """Calculate option price"""
        if option_type == OptionType.CALL:
            return BlackScholes.call_price(S, K, T, r, sigma)
        return BlackScholes.put_price(S, K, T, r, sigma)

    @staticmethod
    def delta(
        option_type: OptionType,
        S: float,
        K: float,
        T: float,
        r: float,
        sigma: float
    ) -> float:
        """Calculate delta"""
        if T <= 0 or sigma <= 0:
            if option_type == OptionType.CALL:
                return 1.0 if S > K else 0.0
            return -1.0 if S < K else 0.0

        d1 = BlackScholes.d1(S, K, T, r, sigma)

        if option_type == OptionType.CALL:
            return norm.cdf(d1)
        return norm.cdf(d1) - 1

    @staticmethod
    def gamma(
        S: float,
        K: float,
        T: float,
        r: float,
        sigma: float
    ) -> float:
        """Calculate gamma (same for calls and puts)"""
        if T <= 0 or sigma <= 0:
            return 0.0

        d1 = BlackScholes.d1(S, K, T, r, sigma)
        return norm.pdf(d1) / (S * sigma * np.sqrt(T))

    @staticmethod
    def theta(
        option_type: OptionType,
        S: float,
        K: float,
        T: float,
        r: float,
        sigma: float
    ) -> float:
        """Calculate theta (daily)"""
        if T <= 0 or sigma <= 0:
            return 0.0

        d1 = BlackScholes.d1(S, K, T, r, sigma)
        d2 = BlackScholes.d2(S, K, T, r, sigma)

        first_term = -(S * norm.pdf(d1) * sigma) / (2 * np.sqrt(T))

        if option_type == OptionType.CALL:
            second_term = -r * K * np.exp(-r * T) * norm.cdf(d2)
        else:
            second_term = r * K * np.exp(-r * T) * norm.cdf(-d2)

        # Convert to daily theta
        return (first_term + second_term) / 365

    @staticmethod
    def vega(
        S: float,
        K: float,
        T: float,
        r: float,
        sigma: float
    ) -> float:
        """Calculate vega (per 1% change in volatility)"""
        if T <= 0 or sigma <= 0:
            return 0.0

        d1 = BlackScholes.d1(S, K, T, r, sigma)
        return S * norm.pdf(d1) * np.sqrt(T) / 100

    @staticmethod
    def rho(
        option_type: OptionType,
        S: float,
        K: float,
        T: float,
        r: float,
        sigma: float
    ) -> float:
        """Calculate rho (per 1% change in rate)"""
        if T <= 0 or sigma <= 0:
            return 0.0

        d2 = BlackScholes.d2(S, K, T, r, sigma)

        if option_type == OptionType.CALL:
            return K * T * np.exp(-r * T) * norm.cdf(d2) / 100
        return -K * T * np.exp(-r * T) * norm.cdf(-d2) / 100

    @staticmethod
    def greeks(
        option_type: OptionType,
        S: float,
        K: float,
        T: float,
        r: float,
        sigma: float
    ) -> OptionGreeks:
        """Calculate all Greeks"""
        return OptionGreeks(
            delta=BlackScholes.delta(option_type, S, K, T, r, sigma),
            gamma=BlackScholes.gamma(S, K, T, r, sigma),
            theta=BlackScholes.theta(option_type, S, K, T, r, sigma),
            vega=BlackScholes.vega(S, K, T, r, sigma),
            rho=BlackScholes.rho(option_type, S, K, T, r, sigma),
        )


class ImpliedVolatility:
    """
    Implied Volatility Calculator

    Solves for volatility given option price.
    """

    @staticmethod
    def solve(
        option_type: OptionType,
        market_price: float,
        S: float,
        K: float,
        T: float,
        r: float,
        tol: float = 1e-6,
        max_iter: int = 100
    ) -> Optional[float]:
        """
        Solve for implied volatility using Brent's method.

        Args:
            option_type: Call or put
            market_price: Market option price
            S: Underlying price
            K: Strike price
            T: Time to expiry
            r: Risk-free rate
            tol: Tolerance
            max_iter: Max iterations

        Returns:
            Implied volatility or None if not found
        """
        if T <= 0:
            return None

        if market_price <= 0:
            return None

        # Check intrinsic value
        if option_type == OptionType.CALL:
            intrinsic = max(0, S - K)
        else:
            intrinsic = max(0, K - S)

        if market_price < intrinsic:
            return None

        def objective(sigma: float) -> float:
            return BlackScholes.price(option_type, S, K, T, r, sigma) - market_price

        try:
            iv = brentq(objective, 0.001, 5.0, xtol=tol, maxiter=max_iter)
            return iv
        except (ValueError, RuntimeError):
            return None

    @staticmethod
    def newton_raphson(
        option_type: OptionType,
        market_price: float,
        S: float,
        K: float,
        T: float,
        r: float,
        initial_guess: float = 0.3,
        tol: float = 1e-6,
        max_iter: int = 100
    ) -> Optional[float]:
        """
        Solve for IV using Newton-Raphson method.

        Faster but may not converge for edge cases.
        """
        if T <= 0 or market_price <= 0:
            return None

        sigma = initial_guess

        for _ in range(max_iter):
            price = BlackScholes.price(option_type, S, K, T, r, sigma)
            vega = BlackScholes.vega(S, K, T, r, sigma) * 100  # Convert back

            if vega < 1e-10:
                break

            diff = market_price - price
            if abs(diff) < tol:
                return sigma

            sigma = sigma + diff / vega

            if sigma <= 0:
                sigma = 0.001

        return sigma if abs(BlackScholes.price(option_type, S, K, T, r, sigma) - market_price) < 0.01 else None


class OptionPayoff:
    """
    Option Payoff Calculator

    Calculates payoffs for options and spreads.
    """

    @staticmethod
    def single_option(
        option_type: OptionType,
        strike: float,
        premium: float,
        underlying_prices: List[float],
        is_long: bool = True
    ) -> List[float]:
        """
        Calculate payoff for single option position.

        Args:
            option_type: Call or put
            strike: Strike price
            premium: Premium paid/received
            underlying_prices: Range of underlying prices
            is_long: Long position (True) or short (False)

        Returns:
            List of payoffs at each price
        """
        payoffs = []
        multiplier = 1 if is_long else -1

        for price in underlying_prices:
            if option_type == OptionType.CALL:
                intrinsic = max(0, price - strike)
            else:
                intrinsic = max(0, strike - price)

            payoff = (intrinsic - premium) * multiplier
            payoffs.append(payoff)

        return payoffs

    @staticmethod
    def vertical_spread(
        option_type: OptionType,
        long_strike: float,
        short_strike: float,
        long_premium: float,
        short_premium: float,
        underlying_prices: List[float]
    ) -> List[float]:
        """Calculate vertical spread payoff"""
        long_payoff = OptionPayoff.single_option(
            option_type, long_strike, long_premium, underlying_prices, True
        )
        short_payoff = OptionPayoff.single_option(
            option_type, short_strike, short_premium, underlying_prices, False
        )

        return [l + s for l, s in zip(long_payoff, short_payoff)]

    @staticmethod
    def straddle(
        strike: float,
        call_premium: float,
        put_premium: float,
        underlying_prices: List[float],
        is_long: bool = True
    ) -> List[float]:
        """Calculate straddle payoff"""
        call_payoff = OptionPayoff.single_option(
            OptionType.CALL, strike, call_premium, underlying_prices, is_long
        )
        put_payoff = OptionPayoff.single_option(
            OptionType.PUT, strike, put_premium, underlying_prices, is_long
        )

        return [c + p for c, p in zip(call_payoff, put_payoff)]

    @staticmethod
    def iron_condor(
        put_long_strike: float,
        put_short_strike: float,
        call_short_strike: float,
        call_long_strike: float,
        put_long_premium: float,
        put_short_premium: float,
        call_short_premium: float,
        call_long_premium: float,
        underlying_prices: List[float]
    ) -> List[float]:
        """Calculate iron condor payoff"""
        put_spread = OptionPayoff.vertical_spread(
            OptionType.PUT,
            put_long_strike,
            put_short_strike,
            put_long_premium,
            put_short_premium,
            underlying_prices
        )
        call_spread = OptionPayoff.vertical_spread(
            OptionType.CALL,
            call_long_strike,
            call_short_strike,
            call_long_premium,
            call_short_premium,
            underlying_prices
        )

        return [p + c for p, c in zip(put_spread, call_spread)]


class OptionStrategy:
    """
    Option Strategy Analyzer

    Analyzes risk/reward of option strategies.
    """

    @staticmethod
    def max_profit(payoffs: List[float]) -> float:
        """Get maximum profit from payoff curve"""
        return max(payoffs)

    @staticmethod
    def max_loss(payoffs: List[float]) -> float:
        """Get maximum loss from payoff curve"""
        return min(payoffs)

    @staticmethod
    def breakeven_prices(
        payoffs: List[float],
        prices: List[float]
    ) -> List[float]:
        """Find breakeven prices"""
        breakevens = []

        for i in range(len(payoffs) - 1):
            if payoffs[i] * payoffs[i + 1] < 0:
                # Linear interpolation
                ratio = abs(payoffs[i]) / (abs(payoffs[i]) + abs(payoffs[i + 1]))
                be = prices[i] + ratio * (prices[i + 1] - prices[i])
                breakevens.append(be)

        return breakevens

    @staticmethod
    def probability_of_profit(
        payoffs: List[float],
        prices: List[float],
        current_price: float,
        volatility: float,
        days_to_expiry: float
    ) -> float:
        """
        Estimate probability of profit.

        Uses lognormal distribution assumption.
        """
        if volatility <= 0 or days_to_expiry <= 0:
            return 0.5

        breakevens = OptionStrategy.breakeven_prices(payoffs, prices)
        if not breakevens:
            return 1.0 if payoffs[len(payoffs)//2] > 0 else 0.0

        # For single breakeven
        if len(breakevens) == 1:
            be = breakevens[0]
            sigma_t = volatility * np.sqrt(days_to_expiry / 365)

            # Probability price > breakeven (for call-like)
            d = (np.log(current_price / be) + 0.5 * sigma_t ** 2) / sigma_t

            # Check if profitable above or below breakeven
            mid_idx = len(prices) // 2
            if payoffs[0] < 0 and payoffs[-1] > 0:  # Profitable if up
                return norm.cdf(d)
            else:  # Profitable if down
                return 1 - norm.cdf(d)

        # For two breakevens (straddle-like)
        if len(breakevens) == 2:
            lower, upper = min(breakevens), max(breakevens)
            sigma_t = volatility * np.sqrt(days_to_expiry / 365)

            d_lower = (np.log(current_price / lower) + 0.5 * sigma_t ** 2) / sigma_t
            d_upper = (np.log(current_price / upper) + 0.5 * sigma_t ** 2) / sigma_t

            # For long straddle: profit outside breakevens
            # For iron condor: profit between breakevens
            mid_payoff = payoffs[len(payoffs)//2]

            if mid_payoff > 0:  # Profit in middle (iron condor)
                return norm.cdf(d_upper) - norm.cdf(d_lower)
            else:  # Profit outside (straddle)
                return 1 - (norm.cdf(d_upper) - norm.cdf(d_lower))

        return 0.5

    @staticmethod
    def risk_reward_ratio(payoffs: List[float]) -> float:
        """Calculate risk/reward ratio"""
        max_profit = OptionStrategy.max_profit(payoffs)
        max_loss = abs(OptionStrategy.max_loss(payoffs))

        if max_profit <= 0:
            return float('inf')
        if max_loss <= 0:
            return 0.0

        return max_loss / max_profit


class OptionsAnalyzer:
    """
    Comprehensive Options Analyzer

    Combines pricing, Greeks, and strategy analysis.
    """

    def __init__(self, risk_free_rate: float = 0.05):
        """
        Args:
            risk_free_rate: Annual risk-free rate
        """
        self.risk_free_rate = risk_free_rate

    def price_option(
        self,
        contract: OptionContract,
        volatility: Optional[float] = None
    ) -> Tuple[float, OptionGreeks]:
        """
        Price an option and calculate Greeks.

        Args:
            contract: Option contract
            volatility: Volatility to use (defaults to IV)

        Returns:
            (price, greeks)
        """
        # Calculate time to expiry
        now = datetime.now()
        days_to_expiry = (contract.expiry - now).days
        T = max(days_to_expiry, 0) / 365

        # Use IV if no volatility specified
        sigma = volatility or contract.implied_volatility or 0.3

        price = BlackScholes.price(
            contract.option_type,
            contract.underlying_price,
            contract.strike,
            T,
            self.risk_free_rate,
            sigma
        )

        greeks = BlackScholes.greeks(
            contract.option_type,
            contract.underlying_price,
            contract.strike,
            T,
            self.risk_free_rate,
            sigma
        )

        return price, greeks

    def calculate_iv(
        self,
        contract: OptionContract
    ) -> Optional[float]:
        """Calculate implied volatility from market price"""
        now = datetime.now()
        days_to_expiry = (contract.expiry - now).days
        T = max(days_to_expiry, 0) / 365

        return ImpliedVolatility.solve(
            contract.option_type,
            contract.mid,
            contract.underlying_price,
            contract.strike,
            T,
            self.risk_free_rate
        )

    def analyze_strategy(
        self,
        payoffs: List[float],
        prices: List[float],
        current_price: float,
        volatility: float,
        days_to_expiry: float
    ) -> Dict[str, Any]:
        """Analyze a strategy payoff"""
        return {
            "max_profit": OptionStrategy.max_profit(payoffs),
            "max_loss": OptionStrategy.max_loss(payoffs),
            "breakevens": OptionStrategy.breakeven_prices(payoffs, prices),
            "risk_reward": OptionStrategy.risk_reward_ratio(payoffs),
            "prob_profit": OptionStrategy.probability_of_profit(
                payoffs, prices, current_price, volatility, days_to_expiry
            ),
        }

    def expected_move(
        self,
        price: float,
        volatility: float,
        days: int
    ) -> Tuple[float, float]:
        """
        Calculate expected move range.

        Args:
            price: Current price
            volatility: Annualized volatility
            days: Number of days

        Returns:
            (lower_bound, upper_bound) for 1 standard deviation
        """
        sigma_t = volatility * np.sqrt(days / 365)

        lower = price * np.exp(-sigma_t)
        upper = price * np.exp(sigma_t)

        return lower, upper

    def iv_percentile(
        self,
        current_iv: float,
        historical_iv: List[float]
    ) -> float:
        """Calculate IV percentile vs history"""
        if not historical_iv:
            return 50.0

        return sum(iv <= current_iv for iv in historical_iv) / len(historical_iv) * 100

    def skew_analysis(
        self,
        otm_put_iv: float,
        atm_iv: float,
        otm_call_iv: float
    ) -> Dict[str, Any]:
        """Analyze volatility skew"""
        put_skew = otm_put_iv - atm_iv
        call_skew = otm_call_iv - atm_iv
        total_skew = otm_put_iv - otm_call_iv

        return {
            "put_skew": put_skew,
            "call_skew": call_skew,
            "total_skew": total_skew,
            "skew_direction": "put_heavy" if total_skew > 0.02 else
                            "call_heavy" if total_skew < -0.02 else "neutral",
        }

    def term_structure(
        self,
        ivs_by_expiry: Dict[datetime, float]
    ) -> Dict[str, Any]:
        """Analyze term structure of volatility"""
        if len(ivs_by_expiry) < 2:
            return {"structure": "unknown", "slope": 0.0}

        # Sort by expiry
        sorted_ivs = sorted(ivs_by_expiry.items(), key=lambda x: x[0])
        ivs = [iv for _, iv in sorted_ivs]

        # Calculate slope
        if len(ivs) > 1:
            slope = (ivs[-1] - ivs[0]) / len(ivs)
        else:
            slope = 0.0

        if slope > 0.01:
            structure = "contango"
        elif slope < -0.01:
            structure = "backwardation"
        else:
            structure = "flat"

        return {
            "structure": structure,
            "slope": slope,
            "front_iv": ivs[0] if ivs else None,
            "back_iv": ivs[-1] if ivs else None,
        }
