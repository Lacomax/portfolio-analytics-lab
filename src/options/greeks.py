"""
Greeks Calculator
=================
Calculate option Greeks using Black-Scholes model.
"""

from dataclasses import dataclass
from typing import Optional
import math
from enum import Enum


class OptionType(Enum):
    CALL = "CALL"
    PUT = "PUT"


@dataclass
class Greeks:
    """Option Greeks"""
    delta: float
    gamma: float
    theta: float
    vega: float
    rho: float = 0.0

    def to_dict(self) -> dict:
        return {
            "delta": round(self.delta, 4),
            "gamma": round(self.gamma, 4),
            "theta": round(self.theta, 4),
            "vega": round(self.vega, 4),
            "rho": round(self.rho, 4)
        }


class GreeksCalculator:
    """
    Calculate option Greeks using Black-Scholes model.

    Formulas:
    - Delta: Rate of change of option price with respect to underlying
    - Gamma: Rate of change of delta
    - Theta: Time decay per day
    - Vega: Sensitivity to volatility
    - Rho: Sensitivity to interest rate
    """

    def __init__(self, risk_free_rate: float = 0.05):
        """
        Initialize calculator.

        Args:
            risk_free_rate: Risk-free interest rate (default 5%)
        """
        self.risk_free_rate = risk_free_rate

    def _norm_cdf(self, x: float) -> float:
        """Standard normal cumulative distribution function"""
        return (1 + math.erf(x / math.sqrt(2))) / 2

    def _norm_pdf(self, x: float) -> float:
        """Standard normal probability density function"""
        return math.exp(-x * x / 2) / math.sqrt(2 * math.pi)

    def _d1(
        self,
        spot: float,
        strike: float,
        time_to_expiry: float,
        volatility: float
    ) -> float:
        """Calculate d1 parameter"""
        if time_to_expiry <= 0 or volatility <= 0:
            return 0

        return (
            math.log(spot / strike) +
            (self.risk_free_rate + volatility ** 2 / 2) * time_to_expiry
        ) / (volatility * math.sqrt(time_to_expiry))

    def _d2(
        self,
        spot: float,
        strike: float,
        time_to_expiry: float,
        volatility: float
    ) -> float:
        """Calculate d2 parameter"""
        if time_to_expiry <= 0:
            return 0
        return self._d1(spot, strike, time_to_expiry, volatility) - volatility * math.sqrt(time_to_expiry)

    def calculate_price(
        self,
        option_type: OptionType,
        spot: float,
        strike: float,
        time_to_expiry: float,
        volatility: float
    ) -> float:
        """
        Calculate theoretical option price using Black-Scholes.

        Args:
            option_type: CALL or PUT
            spot: Current underlying price
            strike: Strike price
            time_to_expiry: Time to expiration in years
            volatility: Implied volatility (annualized)

        Returns:
            Theoretical option price
        """
        if time_to_expiry <= 0:
            # At expiration
            if option_type == OptionType.CALL:
                return max(0, spot - strike)
            else:
                return max(0, strike - spot)

        d1 = self._d1(spot, strike, time_to_expiry, volatility)
        d2 = self._d2(spot, strike, time_to_expiry, volatility)

        discount = math.exp(-self.risk_free_rate * time_to_expiry)

        if option_type == OptionType.CALL:
            return spot * self._norm_cdf(d1) - strike * discount * self._norm_cdf(d2)
        else:
            return strike * discount * self._norm_cdf(-d2) - spot * self._norm_cdf(-d1)

    def calculate_greeks(
        self,
        option_type: OptionType,
        spot: float,
        strike: float,
        time_to_expiry: float,
        volatility: float
    ) -> Greeks:
        """
        Calculate all Greeks for an option.

        Args:
            option_type: CALL or PUT
            spot: Current underlying price
            strike: Strike price
            time_to_expiry: Time to expiration in years
            volatility: Implied volatility (annualized)

        Returns:
            Greeks object with all values
        """
        if time_to_expiry <= 0 or volatility <= 0:
            # At expiration or invalid inputs
            if option_type == OptionType.CALL:
                delta = 1.0 if spot > strike else 0.0
            else:
                delta = -1.0 if spot < strike else 0.0

            return Greeks(delta=delta, gamma=0, theta=0, vega=0, rho=0)

        d1 = self._d1(spot, strike, time_to_expiry, volatility)
        d2 = self._d2(spot, strike, time_to_expiry, volatility)

        sqrt_t = math.sqrt(time_to_expiry)
        discount = math.exp(-self.risk_free_rate * time_to_expiry)
        n_d1 = self._norm_cdf(d1)
        n_d2 = self._norm_cdf(d2)
        n_d1_pdf = self._norm_pdf(d1)

        # Delta
        if option_type == OptionType.CALL:
            delta = n_d1
        else:
            delta = n_d1 - 1

        # Gamma (same for calls and puts)
        gamma = n_d1_pdf / (spot * volatility * sqrt_t)

        # Theta
        theta_component1 = -(spot * n_d1_pdf * volatility) / (2 * sqrt_t)

        if option_type == OptionType.CALL:
            theta_component2 = -self.risk_free_rate * strike * discount * n_d2
            theta = (theta_component1 + theta_component2) / 365  # Per day
        else:
            theta_component2 = self.risk_free_rate * strike * discount * self._norm_cdf(-d2)
            theta = (theta_component1 + theta_component2) / 365  # Per day

        # Vega (same for calls and puts)
        vega = spot * sqrt_t * n_d1_pdf / 100  # Per 1% change in IV

        # Rho
        if option_type == OptionType.CALL:
            rho = strike * time_to_expiry * discount * n_d2 / 100  # Per 1% change in rate
        else:
            rho = -strike * time_to_expiry * discount * self._norm_cdf(-d2) / 100

        return Greeks(
            delta=delta,
            gamma=gamma,
            theta=theta,
            vega=vega,
            rho=rho
        )

    def calculate_implied_volatility(
        self,
        option_type: OptionType,
        market_price: float,
        spot: float,
        strike: float,
        time_to_expiry: float,
        max_iterations: int = 100,
        tolerance: float = 0.0001
    ) -> Optional[float]:
        """
        Calculate implied volatility using Newton-Raphson method.

        Args:
            option_type: CALL or PUT
            market_price: Current option market price
            spot: Current underlying price
            strike: Strike price
            time_to_expiry: Time to expiration in years
            max_iterations: Maximum iterations for convergence
            tolerance: Convergence tolerance

        Returns:
            Implied volatility or None if not converged
        """
        if time_to_expiry <= 0:
            return None

        # Initial guess
        iv = 0.2

        for _ in range(max_iterations):
            price = self.calculate_price(option_type, spot, strike, time_to_expiry, iv)
            diff = price - market_price

            if abs(diff) < tolerance:
                return iv

            # Vega for Newton-Raphson
            d1 = self._d1(spot, strike, time_to_expiry, iv)
            vega = spot * math.sqrt(time_to_expiry) * self._norm_pdf(d1)

            if vega < 0.0001:
                break

            iv = iv - diff / vega

            if iv <= 0:
                iv = 0.01

        return iv if 0.01 <= iv <= 5.0 else None

    def analyze_position_greeks(
        self,
        positions: list,
        spot: float,
        volatility: float = 0.2
    ) -> dict:
        """
        Analyze total Greeks for a portfolio of options.

        Args:
            positions: List of dicts with option details and quantity
            spot: Current underlying price
            volatility: Implied volatility

        Returns:
            Portfolio-level Greeks
        """
        total_delta = 0
        total_gamma = 0
        total_theta = 0
        total_vega = 0

        for pos in positions:
            option_type = OptionType(pos["type"])
            strike = pos["strike"]
            dte = pos["dte"]
            quantity = pos["quantity"]

            time_to_expiry = dte / 365

            greeks = self.calculate_greeks(
                option_type, spot, strike, time_to_expiry, volatility
            )

            # Multiply by quantity and contract multiplier (100 shares)
            total_delta += greeks.delta * quantity * 100
            total_gamma += greeks.gamma * quantity * 100
            total_theta += greeks.theta * quantity * 100
            total_vega += greeks.vega * quantity * 100

        return {
            "total_delta": round(total_delta, 2),
            "total_gamma": round(total_gamma, 4),
            "total_theta": round(total_theta, 2),
            "total_vega": round(total_vega, 2),
            "delta_dollars": round(total_delta * spot, 2)
        }
